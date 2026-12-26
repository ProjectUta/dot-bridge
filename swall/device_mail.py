"""Signed immutable envelopes and recipient-only detached read receipts."""
from contextlib import suppress
import time

from . import analyze, backends, device_protocol as p, device_repo as remote
from . import device_attachments as attachments, device_cloud, device_project, projects, handoff, i18n, outbox, send
from .gitio import Git
from . import device_files, locations, remote_groups
from .groups import delivery_guard
from .state import LockBusy, put_back

BAD = "已丢弃未知设备或无法验证的消息"
STALE = "设备消息已变化，请重新同步并核对"
FIELDS = {"from", "to", "at", "seq", "body", "sig"}
OPTIONAL = {"files", "card", "project"}


def filename(row):
    return f'{row["from"]}-{row["seq"]}.json'


def _review_text(text):
    # Escape reserved delimiters before analysis so handoff never strips reviewed text.
    if "<<<" in text:
        for marker in analyze.MARKERS:
            text = text.replace(marker, "\\u003c" + marker[1:])
    return text.replace("\r\n", "\n")


def project(config, members, row):
    sender, to, seq = row["from"], row["to"], row["seq"]
    p.require(sender in members and to in members and (sender != to or "card" not in row))
    p.require(type(seq) is int and 0 < seq < 2**53)
    p.timestamp(row["at"])
    kind = "交接" if "card" in row else "闲聊"  # i18n: wire
    if "project" in row:
        projects.validate(row["project"])
    body = row["body"]
    if "card" in row:
        p.require(body == "" and "files" not in row)
        card = row["card"]
        device_project.validate_card(card)
        if "project" in row:
            p.require(row["project"]["repo"] == card["repo"])
        body = "\n".join([f"from_ai: {card['from_ai']}"] + [
            key + ":\n" + "\n".join("• " + line for line in card[key]) for key in device_project.SECTIONS])
        if "continues" in card:
            body += "\ncontinues: " + card["continues"]
    if "files" in row:
        attachments.validate(row["files"])
        if body == "":
            body = "\n".join("• " + f["name"] for f in row["files"])
    send._validate_compose_inputs([to], kind, body, False, None)
    p.require("\x00" not in body)
    stamp = row["at"][:16].replace("-", "").replace(":", "").replace("T", "-")
    name = f"{stamp}-{sender}-{seq}.md"
    # Retain the format and size checks, but keep group headers and receipts out of the review.
    _, _, parsed = send.render_letter(config, name, members, sender, [to], kind, body, False, None, memo=sender == to)
    header = _review_text(f"{members[sender]['name']} → {members[to]['name']}")
    if "card" in row:
        # Review the remote-supplied branch as data, never as checkout syntax.
        project_info = row["card"]
        header += "\n" + _review_text(f'{project_info["repo"]} @ {project_info["branch"]} ({project_info["commit"]})')
    body = _review_text(body)
    raw = header + "\n\n" + body
    p.require(len(raw.encode("utf-8")) <= config["max_letter_bytes"], "信件超过大小上限")
    fingerprint = p.digest(p.canonical([parsed.fingerprint, raw]))
    return name, raw, fingerprint, dict(sender=sender, to=[to], type=kind, body=body)


def original(config, repo, snap, name, entry, raw):
    row = p.parse(raw)
    members = snap.roster.members
    p.require(FIELDS <= row.keys() <= FIELDS | OPTIONAL and name == filename(row))
    p.verify(members[row["from"]]["public"], "letter", row)
    title, text, fingerprint, parsed = project(config, members, row)
    if repo["me"] not in (row["to"], row["from"]):
        return None
    return dict(row, repo=repo["key"], id=p.digest(raw), pinned=snap.pin, blob_id=entry[2],
                filename=title, raw=text, parsed=parsed, fingerprint=fingerprint, read=row["from"] == row["to"])


def _batch(snap, directory, limit):
    entries = snap.objects(directory)
    valid = {k: v for k, v in entries.items() if v[0] == b"100644" and v[1] <= limit}
    if len(valid) != len(entries):
        for name in entries.keys() - valid.keys():
            snap.notice(BAD, directory, name)
    names = list(valid)
    for offset in range(0, len(names), 64):
        batch = names[offset:offset + 64]
        blobs = snap.git.blobs([valid[k][2] for k in batch], max_letter_bytes=limit)
        for k in batch:
            yield k, valid[k], blobs[valid[k][2]]


def _receipt(row, snap, name):
    p.require(set(row) == {"from", "to", "at", "message", "sig"} and name == row["message"] + ".json")
    p.require(p.HASH.fullmatch(row["message"]) and row["to"] in snap.roster.members and row["to"] != row["from"])
    p.timestamp(row["at"])
    p.verify(snap.roster.members[row["from"]]["public"], "receipt", row)


def _former(snap, purpose, name, raw):
    """A letter or a receipt between two computers that were on the list, of which one no longer is."""
    try:
        row = p.parse(raw)
        named = filename(row) if purpose == "letter" else row["message"] + ".json"
        return name == named and snap.roster.former(purpose, row, row["to"])
    except (ValueError, KeyError, TypeError):
        return False


def collect(config, data, snap):
    messages = {}
    snap.remote = remote_groups.collect(config, data["repo"], snap, data.get("remote"))
    if snap.status != "active":
        return messages
    for name, entry, raw in _batch(snap, remote.LETTERS, config["max_letter_bytes"]):
        try:
            item = original(config, data["repo"], snap, name, entry, raw)
            if item:
                messages[item["id"]] = item
                activity = snap.roster.activity
                activity[item["from"]] = max(activity.get(item["from"], ""), item["at"])
        except (ValueError, KeyError, TypeError):
            if not _former(snap, "letter", name, raw):
                snap.notice(BAD, remote.LETTERS, name)
    for name, _, raw in _batch(snap, remote.RECEIPTS, 1024):
        try:
            row = p.parse(raw)
            _receipt(row, snap, name)
            if data["repo"]["me"] in (row["from"], row["to"]):
                item = messages[row["message"]]
                p.require(row["from"] == item["to"] and row["to"] == item["from"])
                item["read"] = True
                activity = snap.roster.activity
                activity[row["from"]] = max(activity.get(row["from"], ""), row["at"])
        except (ValueError, KeyError, TypeError):
            if not _former(snap, "receipt", name, raw):
                snap.notice("已忽略无法核对的回执", remote.RECEIPTS, name)
    return messages


def reviewable(item):
    # A read receipt acknowledges delivery, not acceptance of the project.
    return not item["read"] or "card" in item


def handoff_records(store, state, ids):
    """The handoff records of each of these messages (state: state.json as read), and the ids handed off before."""
    records = {}
    for key in ids:
        rows = state.get("handoffs", {}).get(store.key("devices", key))
        records[key] = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    return records, {key for key, rows in records.items() if any(map(handoff.handed, rows))}


def _analyzed(item, old, handed, me, lang):
    """Whether it is to have an analysis: what waits to be read, a card, a message handed off before (it can go again)
    and one marked as read while it waited for its analysis, by mistake perhaps (old: what was saved of it). One only
    read is not analysed again when a new version or another language makes its analysis void."""
    return (reviewable(item) or item["id"] in handed or bool(old.get("analysis_pending"))
            and old.get("raw") == item["raw"] and analyze.analysis_cache_matches(old, me, lang))


def review(config, store, data, messages, analyzer, budget, refresh):
    from .scan import _may_analyze
    me = data["repo"]["me"]
    lang = i18n.current(store.data)
    backend = None
    _, handed = handoff_records(store, store.read(), messages)
    # What waits to be read comes before a read message whose analysis is to be redone.
    for item in sorted(messages.values(), key=lambda item: not reviewable(item)):
        if item["to"] != me or item["from"] == me:
            continue
        old = data.get("messages", {}).get(item["id"], {})
        due = _analyzed(item, old, handed, me, lang)
        if (old.get("raw") == item["raw"] and analyze.analysis_cache_matches(old, me, lang)
                and not old.get("analysis_pending") and old.get("analysis_backend") != "none"
                and (old.get("analysis") or old.get("analysis_error") or not due)):
            item.update({k: v for k, v in old.items() if k.startswith("analysis") or k == "prior_risk"})
            continue
        # A fast sync only labels mail. Read settings once per batch, but
        # continue to recheck the user's selection before any actual analysis.
        if backend is None or (analyzer and budget):
            backend, _ = backends.selection(config, store.data)
        item.update(analysis_version=analyze.SCHEMA_VERSION, analysis_language=lang, analysis_me=me,
                    analysis_backend=backend, analysis_pending=due, analysis=None, analysis_error=None)
        risk = analyze.prior_risk(old, me)
        if risk:
            item["prior_risk"] = risk
        if due and backend != "none" and analyzer and _may_analyze(budget, config):
            refresh()
            budget -= 1
            try:
                item["analysis"], item["analysis_error"] = analyzer(
                    item["raw"], config, me=me, backend=backend, data=store.data, lang=lang,
                    body=item["parsed"]["body"])
            except (OSError, ValueError) as error:
                item["analysis_error"] = f"信件分析失败：{error}"
            if item["analysis"]:
                item.pop("prior_risk", None)
            item["analysis_pending"] = False
            refresh()
    return budget


def merge_reviews(store, repo, messages):
    """Keep any simultaneous receipts, roster changes and newly arrived messages."""
    with store.edit() as state:
        live = state.get("devices", {})
        if live.get("status") != "active" or live.get("repo") != repo:
            return
        copy_reviews(live["messages"], messages)


def copy_reviews(destination, source):
    for key, item in source.items():
        current = destination.get(key)
        if (item.get("analysis_pending") is not False or not (item.get("analysis") or item.get("analysis_error"))
                or not current or not current.get("analysis_pending") or current["raw"] != item["raw"]
                or any(current.get(k) != item.get(k) for k in ("analysis_backend", "analysis_language",
                                                              "analysis_version", "analysis_me"))):
            continue
        current.pop("prior_risk", None)
        current.update({k: v for k, v in item.items() if k.startswith("analysis") or k == "prior_risk"})


def messages(store, peer, project="all", *, config=None):
    state = store.read()
    data = state.get("devices", {})
    p.require(data.get("status") == "active", data.get("warning") or STALE)
    repo = data["repo"]
    me = repo["me"]
    p.require(any(m["id"] == peer for m in data["members"]))
    rows = []
    lang = i18n.current(store.data)
    manual = backends.confirmed_skip(store.data)
    records, handed = handoff_records(store, state, data.get("messages", {}))
    for item in data.get("messages", {}).values():
        if peer != (item["to"] if item["from"] == me else item["from"]):
            continue
        view = {k: item[k] for k in (FIELDS | OPTIONAL) - {"sig"} if k in item}
        view.update(id=item["id"], read=item["read"], handoff_ready=False, delivery="published")
        if "files" in item:
            view["files"] = [device_files.view(store, state, f'{item["id"]}-{i}', item, f, lang)
                             for i, f in enumerate(item["files"])]
        if item["to"] == me != item["from"]:
            report, error = analyze.cached_analysis(item, me, lang)
            waiting = "pending" if _analyzed(item, item, handed, me, lang) else None
            view.update(analysis=None if manual else report, analysis_error=None if manual else i18n.diagnostic(error, lang),
                        analysis_notice=i18n.t("no_ai_notice", lang) if manual else None,
                        analysis_state="none" if manual else "error" if error else "ready" if report else waiting,
                        prior_risk=analyze.prior_risk(item, me),
                        # Read or not: marked as read by mistake, it can still go to an AI.
                        handoff_ready=manual or bool(report and not error))
            if records[item["id"]]:
                view["handoffs"] = [handoff.record_view(store, r, lang, config) for r in records[item["id"]]]
        rows.append(view)
    for task in state["outbox"].values():
        if (task["group"] != repo["key"] or task["kind"] != "device" or task["identity"] != outbox._identity(repo)):
            continue
        row = task["envelope"]
        if "group" in row or row["to"] != peer:
            continue
        if "message" in row:
            for view in rows:
                if view["id"] == row["message"]:
                    view["receipt"] = task["status"]
                    view.update(outbox_id=task["id"], attempts=task.get("attempts", 0))   # not gone out yet: cancel()
        else:
            rows.append(dict({k: row[k] for k in (FIELDS | OPTIONAL) - {"sig"} if k in row}, delivery=task["status"],
                             id=p.digest(p.canonical(row)), read=row["to"] == me, handoff_ready=False))
            if task.get("sources"):
                rows[-1]["files"] = [device_files.view(store, state, f'{task["id"]}-{i}', row, f, lang, task, i)
                                     for i, f in enumerate(task["sources"], 1)]
    names = {m["id"]: m["name"] for m in data["members"]}
    for row in rows:
        if "card" not in row:
            continue
        row["chain"] = chain(data["messages"], names, row)
        row["card_state"] = "sent" if row["from"] == me else "pending"
        if row["to"] == me:
            # Continued: the last record that opened it on this device (or the previous version's). It can be
            # continued again, elsewhere.
            done = [r for r in records.get(row["id"], ()) if r.get("outcome") in (*handoff.CONTINUED, "legacy")]
            if done:
                at = done[-1].get("at")
                row.update(card_state="continued", continued_by=done[-1].get("target"),
                           continued_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at)) if at else None)
    if project == "none":
        rows = [r for r in rows if "project" not in r]
    elif project != "all":
        p.require(isinstance(project, str) and project)
        selected = next((r for r in projects.listing(store) if r["id"] == project), None)
        isolated = selected and selected["id"] in projects.branches(store)
        def matches(tag):
            if isolated and tag.get("name") != selected["name"]:
                return False
            if selected and selected["repo"] and tag.get("repo"):
                return tag["repo"].casefold() == selected["repo"].casefold()
            return tag.get("name") == (selected["name"] if selected else project)
        rows = [r for r in rows if matches(r.get("project", {}))]
    return dict(ok=True, messages=remote_groups.in_order(rows))


def chain(messages, names, row):
    result = []
    seen = {row["id"]}
    while (key := row["card"].get("continues")) and key not in seen:
        previous = messages.get(key)
        if not previous or "card" not in previous or previous["to"] != row["from"]:
            break
        seen.add(key)
        result.append(dict(id=key, device=names.get(previous["from"], previous["from"]),
                           from_ai=previous["card"]["from_ai"]))
        row = previous
    return result[::-1]


def _compose(config, data, members, values):
    me = data["repo"]["me"]
    row = {"from": me, "to": values.get("to"), "seq": data["seq"] + 1, "body": values.get("body")}
    p.require(isinstance(row["to"], str) and isinstance(row["body"], str), STALE)
    if "project" in values:
        row["project"] = values["project"]
    if "card" in values:
        row["card"] = values["card"]
    example = dict(row, at=p.now())
    if values.get("sources"):
        # Budget for the largest valid IDs before beginning a multi-GiB upload.
        example["files"] = [dict(f, asset=2**63-i) for i, f in enumerate(
            attachments.metadata(values["sources"], 2**63-1), 1)]
    project(config, members, example)
    p.require(len(p.canonical(dict(example, sig="0" * 128))) <= config["max_letter_bytes"], "信件超过大小上限")
    return row


def _queue_letter(config, store, state, members, envelope, pin, sources=None):
    data = state["devices"]
    repo = data["repo"]
    me = repo["me"]
    p.require(data["status"] == "active" and me == envelope["from"] and me in members
              and data["public"] == members[me]["public"] and envelope["seq"] == data["seq"] + 1, STALE)
    seed = p.load_seed(store, members[me])
    row = dict(envelope, at=remote_groups.after(
        [m for m in data.get("messages", {}).values() if {m["from"], m["to"]} == {me, envelope["to"]}], me))
    if not sources:
        row = p.sign(seed, "letter", row)
    p.require(len(p.canonical(row)) <= config["max_letter_bytes"], "信件超过大小上限")
    path = remote.LETTERS + "/" + filename(row)
    task = outbox._task(repo, "device", path, pin, envelope=row, recipient=p.profile(members[row["to"]]))
    if sources:
        task.update(sources=sources)
    state["outbox"][task["id"]] = task
    data["seq"] = row["seq"]
    return dict(ok=True, queued=True, job=task["id"], launched=False, groups=[])


def enqueue(config, store, values):
    """Preflight outside the state lock, then reserve sequence and job atomically."""
    allowed = {"me", "tail", "to", "body", "files", "project_id"}
    p.require(isinstance(values, dict) and values.keys() <= allowed, STALE)
    values = dict(values, sources=attachments.manifest(values.get("files", [])))
    if values.get("project_id") is not None:
        values["project"] = projects.tag(projects.lookup(store, values["project_id"]))
    with store.edit() as state:
        data = state.get("devices", {})
        p.require(data.get("status") == "active" and values.get("me") == data["repo"]["me"]
                  and values.get("tail") == data["tail"], STALE)
        members = {m["id"]: m for m in data["members"]}
        row = _compose(config, data, members, values)
        result = _queue_letter(config, store, state, members, row, data["pin"], values["sources"])
    if "project_id" in values:
        try:
            projects.choose(store, row["to"], values["project_id"])
        except (OSError, ValueError):
            # The signed message is already durable. A preference failure must not prompt a resend.
            result["project_saved"] = False
    return result


def plan(config, store, data, snap, action, values, *, preview=True):
    repo = data["repo"]
    me = repo["me"]
    members = snap.roster.members
    p.require(snap.status == "active", snap.warning or STALE)
    base = dict(action=action, key=repo["key"], me=me, tail=snap.roster.tail)
    if action == "send":
        row = _compose(config, data, members, values)
        warnings = send.compose_warnings(row["body"])
        return dict(base, envelope=row, recipient=members[row["to"]], warnings=warnings), None
    p.require(action in ("handoff", "continue"))
    item = data.get("messages", {}).get(values["id"])
    p.require(item and item["pinned"] == snap.pin and data["pin"] == snap.pin, STALE)
    check_original(config, data, snap, item)
    base.update(id=item["id"], pin=snap.pin)
    # Handing off (or continuing a card) is never refused for being read: the handoff itself marks it so.
    p.require(item["to"] == me, STALE)
    base.update(sender=members[item["from"]], raw=item["raw"])
    target = values["target"]
    lang = i18n.current(store.data)
    report = handoff.require_analysis(item, me, lang, data=store.data)
    # The one TargetView of every handoff; a card's also lists the APIs, for advice only.
    view = handoff.targets(config, store.data, devices=True, cards=action == "continue")
    option = next((o for o in view["options"] if o["id"] == target), None)
    p.require(option is not None and (action == "continue") == ("card" in item), "无效的 AI 后端")
    if action == "continue" and option["kind"] == "api":
        # Nothing is checked out or opened: the API is sent the review below (no local paths) and answers.
        base.update(card=item["card"], workspace=None, workspace_state="none", host=option["host"])
    elif action == "continue":
        project = device_project.coordinates(item["card"])
        if preview:
            device_project.check(config, **project)
        folder = values.get("workspace")
        base.update(card=item["card"], workspace=device_project.workspace(config, store, project, folder),
                    workspace_state="linked")
    else:
        # The registered project the message is tagged with, else the folder chosen for device messages; never
        # Dot Bridge's own data folder.
        folder, status = handoff.device_folder(store, item)
        base.update(workspace=None if folder is None else str(folder), workspace_state=status)
    base.update(target=target, analysis=report, language=lang, prior_risk=analyze.prior_risk(item, me),
                goal="continue" if "card" in item else "brief", targets=view)
    return base, item


def check_original(config, data, snap, item):
    name = filename(item)
    entry = snap.objects(remote.LETTERS).get(name)
    raw = remote.read_file(snap.git, entry, config["max_letter_bytes"])
    checked = original(config, data["repo"], snap, name, entry, raw)
    p.require(checked and OPTIONAL.intersection(item) == OPTIONAL.intersection(checked)
              and all(item[k] == v for k, v in checked.items() if k != "read"), STALE)
    if not item["read"]:
        p.require(item["id"] + ".json" not in snap.objects(remote.RECEIPTS), STALE)


def check_handoff(store, repo, item):
    data = store.read()["devices"]
    p.require(data["repo"] == repo and data["status"] == "active" and data["pin"] == item["pinned"]
              and data["messages"].get(item["id"]) == item and item["to"] == repo["me"], STALE)
    snap = remote.snapshot(Git(repo["path"]), repo, data)
    p.require(snap.status == "active" and snap.pin == item["pinned"], STALE)
    check_original(dict(max_letter_bytes=data["limit"]), data, snap, item)


def confirm(config, store, data, snap, plan, item):
    repo = data["repo"]
    action = plan["action"]
    if action == "send":
        with store.edit() as state:
            return _queue_letter(config, store, state, snap.roster.members, plan["envelope"], snap.pin)
    p.require(action in ("handoff", "continue"))
    # A receipt on its way (or failed and kept for a retry) stops another read, never a handoff.
    pending = _receipt_queued(store.read(), repo, item["id"])
    result = dict(_hand_off(config, store, repo, plan, item), read=False)
    # A message an AI was opened with is marked as read, as a letter is. A card is not: the user says when its work
    # is done.
    if action == "handoff" and result["outcome"] in handoff.OPENED and not item["read"] and not pending:
        try:
            receipt = queue_receipt(store, item["id"])
            result.update(read=True, **{k: receipt[k] for k in ("queued", "job")})
        except Exception as error:   # the AI has it whatever goes wrong here: it only stays unread
            handoff.log_unread(store, repo["key"], error)
    return result


def _receipt_path(id):
    return remote.RECEIPTS + "/" + id + ".json"


def _receipt_queued(state, repo, id):
    return any(t["group"] == repo["key"] and t["filename"] == _receipt_path(id) for t in state["outbox"].values())


def queue_receipt(store, id):
    """A message from another device marked as read (by the user, or handed to an AI): its receipt is signed and queued
    here, from what the last sync verified. Nothing is fetched and no device lock is taken, so it is done at once,
    offline too. The push checks it again on the remote as it is by then (_prepare): the message is there unchanged, and
    its sender and this device are still on the list."""
    p.require(isinstance(id, str), STALE)
    with store.edit() as state:
        data = state.get("devices", {})
        p.require(data.get("status") == "active", STALE)
        repo, item = data["repo"], data.get("messages", {}).get(id)
        me = repo["me"]
        member = next((m for m in data["members"] if m["id"] == me), None)
        p.require(item and item["to"] == me and member and member["public"] == data["public"], STALE)
        p.require(not _receipt_queued(state, repo, id), "回执已在队列")
        p.require(not item["read"], STALE)
        row = p.sign(p.load_seed(store, member), "receipt",
                     {"from": me, "to": item["from"], "at": p.now(), "message": id})
        task = outbox._task(repo, "device", _receipt_path(id), data["pin"], envelope=row)
        state["outbox"][task["id"]] = task
    return dict(ok=True, queued=True, job=task["id"], launched=False, groups=[])


def cancel(store, id):
    """Take back the read receipt of a device message that has not gone out, as outbox.cancel does a letter's: the
    message is unread again. Returns (outcome, row) with outcome one of outbox.CANCELLED: busy: the device repository
    is being synced right now (its delivery guard is held), nothing changed; cancelled: it is gone and never went
    out; maybe_delivered: it is gone, but it had been tried, so it may have gone out: the next sync tells (the
    message is read then)."""
    state = store.read()
    data, row = state.get("devices", {}), state["outbox"].get(id)
    repo = data.get("repo")
    p.require(row is not None and row["kind"] == "device" and "message" in row["envelope"]
              and "group" not in row["envelope"] and isinstance(repo, dict)
              and row["group"] == repo.get("key"), STALE)
    lock = delivery_guard(repo, store)
    try:
        lock.__enter__()
    except LockBusy:
        return "busy", row
    try:
        with store.edit() as live:
            row = live["outbox"].pop(id, None)
            p.require(row is not None, STALE)
            put_back(live, store.key("devices", row["envelope"]["message"]))
        outcome = "maybe_delivered" if row.get("attempts") else "cancelled"
        store.log("outbox_" + outcome, row["group"], row["filename"])
        return outcome, row
    finally:
        lock.__exit__(None, None, None)


def _hand_off(config, store, repo, plan, item):
    """A device message handed off, or a card continued: one record (confirm then marks a message as read), and never
    refused for having been done before. A card is checked out in its project folder first; an API is only sent the
    review (api_payload) and its answer is kept (handoff.ask_api)."""
    check_handoff(store, repo, item)
    target, workspace = plan["target"], plan["workspace"]
    if plan["action"] == "continue" and "host" not in plan:
        project = device_project.coordinates(item["card"])
        device_project.check(config, **project)
        folder = device_project.workspace(config, store, project, workspace, confirm=True)
        p.require(folder == workspace, STALE)
        device_project.checkout(config, folder, project)
        check_handoff(store, repo, item)
        projects.register(store, folder, "continue", project["repo"], branch=project["branch"],
                          name=item.get("project", {}).get("name"))
        projects.follow(store, item["from"], folder=folder)
        with store.edit() as state:
            state.setdefault("card_workspaces", {})[project["repo"].casefold()] = folder
        from . import hooks   # its CLAUDE.local.md, unless the user turned it off
        hooks.reconcile(locations.root_of_data(store.data), config, store.data, add=[folder])
    now = time.time()   # before a session opens with it
    if "host" in plan:
        outcome = handoff.ask_api(config, store, item, target, handoff.api_payload(store, item, plan))
        note = outcome.get("reply")
    else:
        note = handoff.write_device_handoff(store, item, plan)
        outcome = handoff.open_handoff(dict(repo, kind="devices"), note, target, config=config, data=store.data,
                                       workspace=workspace, origin="device")
    record = handoff.new_record(target, outcome, at=now, workspace=workspace,
                                note=handoff.note_name(store, note) if note else None)
    key = store.key("devices", item["id"])
    handoff.add_records(store, [(key, record)])
    if outcome["outcome"] in handoff.OPENED:
        with suppress(Exception):   # it is open all the same
            handoff.tell_moved(store, {key}, target, since=now)
    result = dict(ok=outcome["outcome"] != "failed", outcome=outcome["outcome"],
                  launched=outcome["outcome"] in handoff.OPENED, queued=False, groups=[], record=record["id"])
    result.update((k, outcome[k]) for k in ("code", "error", "response") if outcome.get(k))
    return result


def _prepare(config, data, snap, task, items):
    repo = data["repo"]
    row = task["envelope"]
    if "group" in row:
        p.require(task["identity"] == outbox._identity(repo) and snap.status == "active", STALE)
        return remote_groups.prepare(config, data, snap, task)
    p.require(task["identity"] == outbox._identity(repo) and snap.status == "active"
              and row["from"] == repo["me"] and row["to"] in snap.roster.members, STALE)
    raw = p.canonical(row)
    if "message" in row:
        name = row["message"] + ".json"
        _receipt(row, snap, name)
        message = items.get(row["message"])
        p.require(message and message["to"] == row["from"] and message["from"] == row["to"], STALE)
        if message["read"]:
            # Its receipt is there already (collect verified it): one taken back once it had been tried, and queued
            # again before a sync told that it had gone out. There is nothing left to send.
            return None, None
        directory = remote.RECEIPTS
    else:
        p.require(FIELDS <= row.keys() <= FIELDS | OPTIONAL, STALE)
        name = filename(row)
        directory = remote.LETTERS
        p.verify(data["public"], "letter", row)
        project(config, snap.roster.members, row)
        p.require(len(raw) <= config["max_letter_bytes"], STALE)
    existing = snap.objects(directory).get(name)
    if existing:
        p.require(remote.read_file(snap.git, existing, len(raw)) == raw, STALE)
        return None, None
    if "recipient" in task:
        p.require(task["recipient"] == snap.roster.members[row["to"]], STALE)
    return directory + "/" + name, (*remote.ADD, raw)


def deliver(config, store, data, snap, pending, items):
    """Publish a burst against one verified head. A bad envelope only fails its own job."""
    changes, ready = {}, []
    repo = data["repo"]
    for task in pending:
        try:
            row = task["envelope"]
            if task.get("sources") and "sig" not in row:
                members = snap.roster.members
                p.require(snap.status == "active" and task["identity"] == outbox._identity(repo)
                          and row["from"] == repo["me"] and task["recipient"] == members.get(row["to"])
                          and filename(row) not in snap.objects(remote.LETTERS), STALE)
                device_cloud.upload(device_cloud.Cloud(config, repo), store, task, members[repo["me"]])
            path, change = _prepare(config, data, snap, task, items)
            if path:
                p.require(path not in changes or changes[path] == change, STALE)
                changes[path] = change
            ready.append(task)
        except ValueError as error:
            outbox._error(store, repo, [task], error)
        except (device_cloud.Missing, OSError, RuntimeError, KeyError, TypeError):
            outbox._error(store, repo, [task], send.DeliveryOffline(device_cloud.OFFLINE))
    if changes:
        try:
            remote.publish(store, snap.git, repo["branch"], snap.pin, snap.expired | changes)
        except ValueError as error:
            # Refused by GitHub. What a computer says of itself in a remote group, or the user of a message there, has
            # no button to send it again: it is tried again by itself, ever more seldom.
            later = [task for task in ready if "group" in task["envelope"] and "body" not in task["envelope"]]
            outbox._error(store, repo, later, send.DeliveryOffline(str(error)))
            outbox._error(store, repo, [task for task in ready if task not in later], error)
            return []
        except remote.HeadChanged:
            raise
        except (RuntimeError, OSError):
            outbox._error(store, repo, ready, send.DeliveryOffline("设备投递待重试"))
            return []
    return [task["id"] for task in ready]
