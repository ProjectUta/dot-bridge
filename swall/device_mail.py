"""Signed immutable envelopes and recipient-only detached read receipts."""

from . import analyze, backends, device_protocol as p, device_repo as remote
from . import handoff, i18n, outbox, send
from .gitio import Git

BAD = "已丢弃未知设备或无法验证的消息"
STALE = "设备消息已变化，请重新同步并核对"
FIELDS = {"from", "to", "at", "seq", "body", "task", "directory", "sig"}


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
    p.require(sender in members and to in members and sender != to)
    p.require(type(seq) is int and 0 < seq < 2**53 and type(row["task"]) is bool)
    p.timestamp(row["at"])
    kind = "交接" if row["task"] else "闲聊"  # i18n: wire
    note = row["directory"]
    p.require(isinstance(note, str) and len(note) <= 1000 and (not note or row["task"]))
    body = row["body"]
    send._validate_compose_inputs([to], kind, body, False, None)
    if note:
        body += "\n\n工作目录说明（不授予访问权限）\n" + note  # i18n: letter
        send._validate_compose_inputs([to], kind, body, False, None)
    p.require("\x00" not in body)
    stamp = row["at"][:16].replace("-", "").replace(":", "").replace("T", "-")
    name = f"{stamp}-{sender}-{seq}.md"
    # Retain the format and size checks, but keep group headers and receipts out of the review.
    _, _, parsed = send.render_letter(config, name, members, sender, [to], kind, body, False, None)
    header = _review_text(f"{members[sender]['name']} → {members[to]['name']}")
    body = _review_text(body)
    raw = header + "\n\n" + body
    p.require(len(raw.encode("utf-8")) <= config["max_letter_bytes"], "信件超过大小上限")
    fingerprint = p.digest(p.canonical([parsed.fingerprint, raw]))
    return name, raw, fingerprint, dict(sender=sender, to=[to], type=kind, body=body)


def original(config, repo, snap, name, entry, raw):
    row = p.parse(raw)
    members = snap.roster.members
    p.require(set(row) == FIELDS and name == filename(row))
    p.verify(members[row["from"]]["public"], "letter", row)
    title, text, fingerprint, parsed = project(config, members, row)
    if repo["me"] not in (row["to"], row["from"]):
        return None
    return dict(row, repo=repo["key"], id=p.digest(raw), pinned=snap.pin, blob_id=entry[2],
                filename=title, raw=text, parsed=parsed, fingerprint=fingerprint, read=False)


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


def review(config, store, data, messages, analyzer, budget, refresh):
    from .scan import _may_analyze
    me = data["repo"]["me"]
    lang = i18n.current(store.data)
    backend = None
    for item in messages.values():
        if item["to"] != me:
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
        if not item["read"] and backend != "none" and analyzer and _may_analyze(budget, config):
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
        if (item.get("analysis_pending") is not False or not current or current["read"]
                or not current.get("analysis_pending") or current["raw"] != item["raw"]
                or any(current.get(k) != item.get(k) for k in ("analysis_backend", "analysis_language",
                                                              "analysis_version", "analysis_me"))):
            continue
        current.pop("prior_risk", None)
        current.update({k: v for k, v in item.items() if k.startswith("analysis") or k == "prior_risk"})


def messages(store, peer):
    state = store.read()
    data = state.get("devices", {})
    p.require(data.get("status") == "active", data.get("warning") or STALE)
    repo = data["repo"]
    me = repo["me"]
    p.require(any(m["id"] == peer and peer != me for m in data["members"]))
    rows = []
    lang = i18n.current(store.data)
    manual = backends.confirmed_skip(store.data)
    for item in data.get("messages", {}).values():
        if peer not in (item["to"], item["from"]):
            continue
        view = {k: item[k] for k in FIELDS - {"sig"}}
        view.update(id=item["id"], read=item["read"], handoff_ready=False, delivery="published")
        if item["to"] == me:
            report, error = analyze.cached_analysis(item, me, lang)
            view.update(analysis=None if manual else report, analysis_error=None if manual else i18n.diagnostic(error, lang),
                        analysis_notice=i18n.t("no_ai_notice", lang) if manual else None,
                        analysis_state="none" if manual else "error" if error else "ready" if report else "pending",
                        prior_risk=analyze.prior_risk(item, me),
                        handoff_ready=not item["read"] and (manual or bool(report and not error)))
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
                    view.update(receipt=task["status"], handoff_ready=False)
        else:
            rows.append(dict({k: row[k] for k in FIELDS - {"sig"}}, delivery=task["status"],
                             id=p.digest(p.canonical(row)), read=False, handoff_ready=False))
    return dict(ok=True, messages=sorted(rows, key=lambda r: (r["at"], r["seq"])))


def _compose(config, data, members, values):
    me = data["repo"]["me"]
    row = {"from": me, "to": values.get("to"), "seq": data["seq"] + 1, "body": values.get("body"),
           "task": values.get("task", False), "directory": values.get("directory", "")}
    p.require(isinstance(row["to"], str) and isinstance(row["body"], str), STALE)
    example = dict(row, at=p.now())
    project(config, members, example)
    p.require(len(p.canonical(dict(example, sig="0" * 128))) <= config["max_letter_bytes"], "信件超过大小上限")
    return row


def _queue_letter(config, store, state, members, envelope, pin):
    data = state["devices"]
    repo = data["repo"]
    me = repo["me"]
    p.require(data["status"] == "active" and me == envelope["from"] and me in members
              and data["public"] == members[me]["public"] and envelope["seq"] == data["seq"] + 1, STALE)
    seed = p.load_seed(store, members[me])
    row = p.sign(seed, "letter", dict(envelope, at=p.now()))
    p.require(len(p.canonical(row)) <= config["max_letter_bytes"], "信件超过大小上限")
    path = remote.LETTERS + "/" + filename(row)
    task = outbox._task(repo, "device", path, pin, envelope=row, recipient=p.profile(members[row["to"]]))
    state["outbox"][task["id"]] = task
    data["seq"] = row["seq"]
    return dict(ok=True, queued=True, job=task["id"], launched=False, groups=[])


def enqueue(config, store, values):
    """One local transaction, independent of any in-flight network or AI work."""
    p.require(isinstance(values, dict) and values.keys() <= {"me", "tail", "to", "body", "task", "directory"}, STALE)
    with store.edit() as state:
        data = state.get("devices", {})
        p.require(data.get("status") == "active" and values.get("me") == data["repo"]["me"]
                  and values.get("tail") == data["tail"], STALE)
        members = {m["id"]: m for m in data["members"]}
        row = _compose(config, data, members, values)
        return _queue_letter(config, store, state, members, row, data["pin"])


def plan(config, store, data, snap, action, values):
    repo = data["repo"]
    me = repo["me"]
    members = snap.roster.members
    p.require(snap.status == "active", snap.warning or STALE)
    base = dict(action=action, key=repo["key"], me=me, tail=snap.roster.tail)
    if action == "send":
        row = _compose(config, data, members, values)
        warnings = send.compose_warnings(row["body"] + "\n" + row["directory"])
        return dict(base, envelope=row, recipient=members[row["to"]], warnings=warnings), None
    p.require(action in ("read", "handoff"))
    item = data.get("messages", {}).get(values["id"])
    p.require(item and item["pinned"] == snap.pin and data["pin"] == snap.pin, STALE)
    check_original(config, data, snap, item)
    base.update(id=item["id"], pin=snap.pin)
    p.require(item["to"] == me and not item["read"], STALE)
    base.update(sender=members[item["from"]], raw=item["raw"])
    if action == "handoff":
        target = values["target"]
        p.require(target == "file" or target in handoff.available_targets(config), "无效的 AI 后端")
        lang = i18n.current(store.data)
        report = handoff.require_analysis(item, me, lang, data=store.data)
        base.update(target=target, analysis=report, language=lang, prior_risk=analyze.prior_risk(item, me),
                    goal="plan" if item["task"] else "brief")
    return base, item


def check_original(config, data, snap, item):
    name = filename(item)
    entry = snap.objects(remote.LETTERS).get(name)
    raw = remote.read_file(snap.git, entry, config["max_letter_bytes"])
    checked = original(config, data["repo"], snap, name, entry, raw)
    p.require(checked and all(item[k] == v for k, v in checked.items() if k != "read"), STALE)
    if not item["read"]:
        p.require(item["id"] + ".json" not in snap.objects(remote.RECEIPTS), STALE)


def check_handoff(store, repo, item):
    data = store.read()["devices"]
    p.require(data["repo"] == repo and data["status"] == "active" and data["pin"] == item["pinned"]
              and data["messages"].get(item["id"]) == item and not item["read"] and item["to"] == repo["me"], STALE)
    snap = remote.snapshot(Git(repo["path"]), repo, data)
    p.require(snap.status == "active" and snap.pin == item["pinned"], STALE)
    check_original(dict(max_letter_bytes=data["limit"]), data, snap, item)


def confirm(config, store, data, snap, plan, item):
    repo, me = data["repo"], plan["me"]
    action = plan["action"]
    if action == "send":
        with store.edit() as state:
            return _queue_letter(config, store, state, snap.roster.members, plan["envelope"], snap.pin)
    p.require(action in ("read", "handoff"))
    seed = p.load_seed(store, snap.roster.members[me])
    path = remote.RECEIPTS + "/" + item["id"] + ".json"
    p.require(not any(t["group"] == repo["key"] and t["filename"] == path
                      for t in store.read()["outbox"].values()), "回执已在队列")
    if action == "handoff":
        check_handoff(store, repo, item)
        note = handoff.write_device_handoff(store, item, plan)
        if not handoff.open_handoff(repo, note, plan["target"], config=config, data=store.data):
            return dict(ok=True, launched=False, queued=False)
    row = p.sign(seed, "receipt", {"from": me, "to": item["from"], "at": p.now(), "message": item["id"]})
    task = outbox._task(repo, "device", path, snap.pin, envelope=row)
    with store.edit() as state:
        state["outbox"][task["id"]] = task
    return dict(ok=True, queued=True, job=task["id"], launched=action == "handoff", groups=[])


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
        p.require(set(row) == FIELDS, STALE)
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
            path, change = _prepare(config, data, snap, task, items)
            if path:
                p.require(path not in changes or changes[path] == change, STALE)
                changes[path] = change
            ready.append(task)
        except ValueError as error:
            outbox._error(store, repo, [task], error)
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
