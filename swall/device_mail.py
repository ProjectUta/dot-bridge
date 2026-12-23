"""Signed immutable envelopes and recipient-only detached read receipts."""
import time

from . import analyze, backends, device_protocol as p, device_repo as remote
from . import device_attachments as attachments, device_cloud, device_project, projects, handoff, i18n, outbox, send
from .gitio import Git
from . import device_files, locations
from .groups import delivery_guard
from .state import LockBusy, put_back, queued_reads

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


def collect(config, data, snap):
    messages = {}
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
            snap.notice("已忽略无法核对的回执", remote.RECEIPTS, name)
    return messages


def reviewable(item):
    # A read receipt acknowledges delivery, not acceptance of the project.
    return not item["read"] or "card" in item


def review(config, store, data, messages, analyzer, budget, refresh):
    from .scan import _may_analyze
    me = data["repo"]["me"]
    lang = i18n.current(store.data)
    backend = None
    for item in messages.values():
        if item["to"] != me or item["from"] == me:
            continue
        old = data.get("messages", {}).get(item["id"], {})
        if (old.get("raw") == item["raw"] and analyze.analysis_cache_matches(old, me, lang)
                and not old.get("analysis_pending") and old.get("analysis_backend") != "none"):
            item.update({k: v for k, v in old.items() if k.startswith("analysis") or k == "prior_risk"})
            continue
        # A fast sync only labels mail. Read settings once per batch, but
        # continue to recheck the user's selection before any actual analysis.
        if backend is None or (analyzer and budget):
            backend, _ = backends.selection(config, store.data)
        item.update(analysis_version=analyze.SCHEMA_VERSION, analysis_language=lang, analysis_me=me,
                    analysis_backend=backend, analysis_pending=True, analysis=None, analysis_error=None)
        risk = analyze.prior_risk(old, me)
        if risk:
            item["prior_risk"] = risk
        if reviewable(item) and backend != "none" and analyzer and _may_analyze(budget, config):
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
        if (item.get("analysis_pending") is not False or not current or not reviewable(current)
                or not current.get("analysis_pending") or current["raw"] != item["raw"]
                or any(current.get(k) != item.get(k) for k in ("analysis_backend", "analysis_language",
                                                              "analysis_version", "analysis_me"))):
            continue
        current.pop("prior_risk", None)
        current.update({k: v for k, v in item.items() if k.startswith("analysis") or k == "prior_risk"})


def completed(store, state, item, *, queued=None):
    """Only a read card can be finished. An unread one can go to another session."""
    key = store.key("devices", item["id"])
    if not item["read"] and key not in (queued_reads(state) if queued is None else queued):
        return None
    history = state.get("card_history", {}).get(item["id"])
    if history and not handoff.apibackends.is_entry_id(history.get("continued_by")):
        return history
    records = state.get("handoffs", {}).get(key, [])
    for record in reversed(records):
        if record.get("outcome") in ("prefilled", "started", "legacy", "claimed") or (
                "card" in item and record.get("outcome") in ("folder", "clipboard")):
            at = record.get("at")
            return dict(card_state="continued", continued_by=record.get("target"),
                        continued_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at)) if at else None)
    return None


def messages(store, peer, project="all"):
    state = store.read()
    data = state.get("devices", {})
    p.require(data.get("status") == "active", data.get("warning") or STALE)
    repo = data["repo"]
    me = repo["me"]
    p.require(any(m["id"] == peer for m in data["members"]))
    rows = []
    lang = i18n.current(store.data)
    manual = backends.confirmed_skip(store.data)
    queued = queued_reads(state)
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
            key = store.key("devices", item["id"])
            if not item["read"] and handoff.was_sent(state, key, item):
                view["awaiting_read"] = True
            view.update(analysis=None if manual else report, analysis_error=None if manual else i18n.diagnostic(error, lang),
                        analysis_notice=i18n.t("no_ai_notice", lang) if manual else None,
                        analysis_state="none" if manual else "error" if error else "ready" if report else "pending",
                        prior_risk=analyze.prior_risk(item, me),
                        handoff_ready=reviewable(item) and not completed(store, state, item, queued=queued)
                        and (manual or bool(report and not error)))
        rows.append(view)
    for task in state["outbox"].values():
        if (task["group"] != repo["key"] or task["kind"] != "device" or task["identity"] != outbox._identity(repo)):
            continue
        row = task["envelope"]
        if row["to"] != peer:
            continue
        if "message" in row:
            for view in rows:
                if view["id"] == row["message"]:
                    view.pop("awaiting_read", None)
                    view["receipt"] = task["status"]
                    view.update(outbox_id=task["id"], attempts=task.get("attempts", 0))
                    if "card" not in view:
                        view["handoff_ready"] = False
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
            history = completed(store, state, row, queued=queued)
            if history:
                row.update(history)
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
    return dict(ok=True, messages=sorted(rows, key=lambda r: (r["at"], r["seq"])))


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
    row = dict(envelope, at=p.now())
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
    p.require(action in ("read", "handoff", "continue"))
    item = data.get("messages", {}).get(values["id"])
    p.require(item and item["pinned"] == snap.pin and data["pin"] == snap.pin, STALE)
    check_original(config, data, snap, item)
    base.update(id=item["id"], pin=snap.pin)
    p.require(item["to"] == me and (not item["read"] or action == "continue"), STALE)
    base.update(sender=members[item["from"]], raw=item["raw"])
    if action in ("handoff", "continue"):
        state = store.read()
        p.require(not completed(store, state, item), STALE)
        available = handoff.available_targets(config)
        if action == "handoff":
            p.require(not any(t["group"] == repo["key"] and t["filename"] == remote.RECEIPTS + "/" + item["id"] + ".json"
                              for t in state["outbox"].values()), STALE)
            target, _ = handoff.handoff_target(store.data, backends.selection(config, store.data)[0],
                                                available)
        else:
            target = values["target"]
        lang = i18n.current(store.data)
        report = handoff.require_analysis(item, me, lang, data=store.data)
        # The one TargetView of every handoff; a card's also lists the APIs, for advice only.
        view = handoff.targets(config, store.data, available=available, devices=True, cards=action == "continue")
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
            needs_folder = option["folder"] != "no"
            folder, status = handoff.device_folder(store, item) if needs_folder else (None, "none")
            base.update(workspace=None if folder is None else str(folder), workspace_state=status,
                        label=option["label"], needs_folder=needs_folder)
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
    repo, me = data["repo"], plan["me"]
    action = plan["action"]
    if action == "send":
        with store.edit() as state:
            return _queue_letter(config, store, state, snap.roster.members, plan["envelope"], snap.pin)
    p.require(action in ("read", "handoff", "continue"))
    path = remote.RECEIPTS + "/" + item["id"] + ".json"
    pending = any(t["group"] == repo["key"] and t["filename"] == path for t in store.read()["outbox"].values())
    p.require(not pending or action == "continue", "回执已在队列")
    if action == "read":
        seed = p.load_seed(store, snap.roster.members[me])
        row = p.sign(seed, "receipt", {"from": me, "to": item["from"], "at": p.now(), "message": item["id"]})
        task = outbox._task(repo, "device", path, snap.pin, envelope=row)
        with store.edit() as state:
            state["outbox"][task["id"]] = task
        return dict(ok=True, launched=False, queued=True, groups=[], job=task["id"])

    p.require(not completed(store, store.read(), item), STALE)
    result = _hand_off(config, store, repo, plan, item)
    if result["ok"] and result["outcome"] != "advised":
        key = store.key("devices", item["id"])
        record = dict(at=time.time(), outcome=result["outcome"], target=plan["target"],
                      token=handoff.device_token(item), note=handoff.note_name(store, store.handoff_path(item)))
        with store.edit() as state:
            state.setdefault("handoffs", {})[key] = [record]
            if action == "continue":
                state.setdefault("card_history", {})[item["id"]] = dict(
                    card_state="continued", continued_at=p.now(), continued_by=plan["target"])
    return result


def mark_read(config, store, record):
    """Queue the recipient's signed receipt for the exact envelope reviewed on this device."""
    repo = store.read().get("devices", {}).get("repo")
    p.require(repo and repo["key"] == record["repo"] and repo["me"] == record["me"], STALE)
    with delivery_guard(repo, store):
        state = store.read()
        data = state.get("devices", {})
        item = data.get("messages", {}).get(record["id"])
        p.require(data.get("repo") == repo and data.get("status") == "active" and item
                  and item["id"] == record["id"] and item["to"] == repo["me"] != item["from"]
                  and item["fingerprint"] == record["fingerprint"], STALE)
        if item["read"]:
            return False
        for task in state["outbox"].values():
            if (task["group"] == repo["key"] and task["kind"] == "device"
                    and task["identity"] == outbox._identity(repo) and task["envelope"].get("message") == item["id"]):
                p.require(task["status"] == "pending", STALE)
                return False
        # Other deliveries can advance the pin without changing this immutable envelope.
        snap = remote.snapshot(Git(repo["path"]), repo, data)
        p.require(snap.status == "active" and snap.pin == data["pin"] == item["pinned"], STALE)
        check_original(config, data, snap, item)
        return confirm(config, store, data, snap, dict(action="read", me=repo["me"]), item)["queued"]


def cancel(store, id):
    """Take back the read receipt of a device message that has not gone out, as outbox.cancel does a letter's: the
    message is unread again. Returns (outcome, row) with outcome one of outbox.CANCELLED: busy: the device repository
    is being synced right now (its delivery guard is held), nothing changed; cancelled: it is gone and never went
    out; maybe_delivered: it is gone, but it had been tried, so it may have gone out: the next sync tells (the
    message is read then)."""
    state = store.read()
    data, row = state.get("devices", {}), state["outbox"].get(id)
    repo = data.get("repo")
    p.require(row is not None and row["kind"] == "device" and "message" in row["envelope"] and isinstance(repo, dict)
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
    """Check out a card before opening it. An API receives only the reviewed payload."""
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
        from . import hooks   # its CLAUDE.local.md, when the user has turned it on
        hooks.reconcile(locations.root_of_data(store.data), config, store.data, add=[folder])
    if "host" in plan:
        outcome = handoff.ask_api(config, store, item, target, handoff.api_payload(store, item, plan))
    else:
        note = handoff.write_device_handoff(store, item, plan)
        outcome = handoff.open_handoff(dict(repo, kind="devices"), note, target, config=config, data=store.data,
                                       workspace=None if handoff.APP_FOLDER.get(target) == "no" else workspace)
    result = dict(ok=outcome["outcome"] != "failed", outcome=outcome["outcome"],
                  launched=outcome["outcome"] in ("prefilled", "started"), queued=False, groups=[])
    result.update((k, outcome[k]) for k in ("code", "error", "response") if outcome.get(k))
    return result


def _prepare(config, data, snap, task, items):
    repo = data["repo"]
    row = task["envelope"]
    p.require(task["identity"] == outbox._identity(repo) and snap.status == "active"
              and row["from"] == repo["me"] and row["to"] in snap.roster.members, STALE)
    raw = p.canonical(row)
    if "message" in row:
        name = row["message"] + ".json"
        _receipt(row, snap, name)
        message = items.get(row["message"])
        p.require(message and message["to"] == row["from"] and message["from"] == row["to"], STALE)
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
            outbox._error(store, repo, ready, error)
            return []
        except remote.HeadChanged:
            raise
        except (RuntimeError, OSError):
            outbox._error(store, repo, ready, send.DeliveryOffline("设备投递待重试"))
            return []
    return [task["id"] for task in ready]
