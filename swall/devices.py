"""Device enrolment, approval receipts and synchronization transactions."""
from contextlib import nullcontext
from pathlib import Path
import json
import platform
import re
import secrets
import time

from . import device_cloud, device_mail, device_protocol as p, device_repo as remote, groupadmin, i18n, outbox, send
from .groups import delivery_guard, groups_of_repo
from .state import FileLock
from . import device_files, hooks, locations, remote_groups

STALE = "设备预览已过期或内容已变化，请重新预览"
START = ("enable", "join", "reset")
OLD_REQUEST = "那台电脑的 Dot Bridge 版本太旧，请先更新，再在那边重新连接"
OTHER_LIST = "配对码是对的，但那台电脑看到的设备名单和这台的不一样，仓库可能被人改过。请拒绝，并检查 GitHub 账号的安全"
LOGIN_NEEDED = "请先登录 GitHub"
RESYNC = "请重新同步设备"


def _signed_in(root):
    from . import credstore
    try:
        return bool(credstore._access("github", "load", root=Path(root)))
    except Exception:
        return False


def _notice_ids(data):
    if "notice_ids" in data:
        return data["notice_ids"]
    # Older installations cached only the text and the last verified revision.
    return {text: p.digest(p.canonical([text, data.get("pin")])) for text in data.get("notices", [])}


def dismiss_notice(store, notice_id):
    with store.edit() as state:
        if notice_id == _failure_id(state):
            state["dismissed_file_failure"] = notice_id
        data = state.get("devices", {})
        for text, current in _notice_ids(data).items():
            if current == notice_id:
                data.setdefault("dismissed_notices", {})[text] = current
                break
    return {"ok": True}


def _failure_id(state):
    failures = [(k, device_files.record(state, k).get("failure")) for k, _, _ in device_files.entries(state)
                if device_files.record(state, k).get("state") == "verify_failed"]
    return p.digest(p.canonical(sorted(failures))) if failures else None


def sidebar(state, data):
    repo = data.get("repo", {})
    me = repo.get("me")
    rows = {m["id"]: dict(m, local=m["id"] == me, last_preview="", last_at=None, unread=0)
            for m in data.get("members", [])}
    written, latest = {}, {}
    def include(id, item, files):
        peer = item["to"] if item["from"] == me else item["from"]
        if peer not in rows:
            return
        if item["to"] == me != peer and not item.get("read"):
            rows[peer]["unread"] += 1
        written.setdefault(peer, []).append(dict(item, id=id, files=files))
    for id, item in data.get("messages", {}).items():
        if {"from", "to", "at", "seq"} <= item.keys():
            include(id, item, item.get("files"))
    for task in state["outbox"].values():
        if (task["kind"] == "device" and task["group"] == repo.get("key")
                and task["identity"] == outbox._identity(repo) and not {"message", "group"} & task["envelope"].keys()):
            include(task["id"], task["envelope"], task.get("sources"))
    for peer, items in written.items():
        item = remote_groups.in_order(items)[-1]
        latest[peer], files = (item["at"], item["seq"]), item["files"]
        title = item.get("card", {}).get("repo") or item.get("body") or (files[0]["name"] if files else "")
        rows[peer].update(last_at=item["at"], last_preview=" ".join(title.split())[:100])
    ordered = sorted(rows.values(), key=lambda r: r["name"].casefold())
    return sorted(ordered, key=lambda r: latest.get(r["id"], ("", 0)), reverse=True)


def status(store, config=None, root=None):
    state = store.read()
    data = state.get("devices", {})
    ids = dict(_notice_ids(data))
    failure = _failure_id(state)
    if failure and state.get("dismissed_file_failure") != failure:
        ids[device_files.FAILED] = failure
    visible = [text for text in sorted(ids) if data.get("dismissed_notices", {}).get(text) != ids[text]]
    result = dict(ok=True, status=data.get("status", "disabled"), key=data.get("repo", {}).get("key"),
                  me=data.get("repo", {}).get("me"), warning=data.get("warning", ""),
                  notice_ids=[ids[text] for text in visible], devices=sidebar(state, data),
                  tail=data.get("tail"), synced_at=data.get("synced_at"),
                  code=p.shown_code(data["pair"]["code"]) if data.get("pair") else None,
                  default_name=data.get("local_name") or platform.node()[:40].strip(),
                  default_repository=remote.DEFAULT)
    result["requests"] = [r for r in data.get("requests", []) if 0 <= time.time() - p.timestamp(r["at"]) < 86400]
    if result["status"] == "waiting" and time.time() - p.timestamp(data["request_at"]) >= 86400:
        result.update(status="expired", warning="连接请求已过期，请重新连接")
    if result["status"] != "waiting":
        result["code"] = None
    root = root or locations.root_of_data(store.data)
    if result["status"] == "alarm" and result["warning"] == LOGIN_NEEDED and _signed_in(root):
        # The login came back (migration import, sign-in) after this alarm was stored.
        # Messaging stays paused until a verified sync; only the stale advice changes.
        result["warning"] = RESYNC
    lang = i18n.current(store.data)
    result["warning"] = i18n.diagnostic(result["warning"], lang)
    result["project_instructions_status"] = hooks.status(root, store.data, lang)
    result["project_instructions_files"] = hooks.files(root, config or {})
    result["notices"] = [i18n.diagnostic(note, lang) for note in visible]
    return result


def _keep_sequence(state, data):
    # A local send can finish while a slower network operation owns devices.lock.
    live = state.get("devices", {})
    if live.get("repo") == data["repo"]:
        return dict(data, seq=max(live["seq"], data["seq"]))
    return data


def remember(store, data, snap, messages=None, delivered=(), *, config=None):
    active = snap.status == "active"
    unproved = snap.warning in (remote.UNPROVED, remote.BEFORE)
    if "pair" in data and active:
        # The list as it is now is the one it is held to, though it was reset while this computer waited.
        data = {key: value for key, value in data.items() if key != "pair"} | dict(epoch=snap.roster.reset)
    elif "pair" in data and unproved:
        data = dict(data, pair={})   # for good: that request is not believed any more, whatever comes
    roster_only = active and messages is None
    if messages is None:
        messages = data.get("messages", {}) if data.get("pin") == snap.pin else {}
    groups = snap.remote if snap.remote is not None else data.get("remote", {}) if data.get("pin") == snap.pin else {}
    if not active:
        messages, groups = {}, {}
    # Before local_name was stored, the last active roster held the nickname.
    # Keep it even if the first sync after an upgrade discovers a removal.
    if not active and not data.get("local_name"):
        saved = next((m["name"] for m in data.get("members", []) if m.get("local")), None)
        if saved:
            data = dict(data, local_name=saved)
    members = []
    for row in () if unproved else snap.roster.members.values():
        unread = sum(1 for m in messages.values() if m["from"] == row["id"]
                     and m["to"] == data["repo"]["me"] and not m["read"])
        local = row["id"] == data["repo"]["me"]
        if local:
            data = dict(data, local_name=row["name"])
        members.append(dict(row, local=local, unread=unread,
                            last_activity=p.now() if local else snap.roster.activity.get(row["id"])))
    ids = snap.notice_ids()
    with store.edit() as state:
        for job in delivered:
            sent = state["outbox"].pop(job, None)
            if sent and "message" not in sent["envelope"]:
                state.setdefault("send_receipts", {}).setdefault(sent["group"], {})[job] = snap.pin
                if sent.get("sources"):
                    device_files.remember_sources(state, sent)
                if sent.get("release"):
                    state.get("device_drafts", {}).pop(str(sent["release"]), None)
        data = _keep_sequence(state, data)
        live = state.get("devices", {})
        changed = live.get("tail") != snap.roster.tail or live.get("status") != snap.status
        dismissed = {}
        if live.get("repo") == data["repo"]:
            # An analysis may have finished while this fetch was in flight.
            device_mail.copy_reviews(messages, live.get("messages", {}))
            # A click may race the fetch. A roster-only preview hasn't checked mail yet.
            legacy = "notice_ids" not in live and live.get("pin") == snap.pin
            for text, old in live.get("dismissed_notices", {}).items():
                if text in ids and (ids[text] == old or legacy):
                    dismissed[text] = ids[text]
                elif roster_only and text not in ids:
                    dismissed[text] = old
        state["devices"] = dict(data, pin=snap.pin, tail=snap.roster.tail, members=members,
                                status=snap.status, warning=snap.warning, synced_at=p.now(),
                                requests=list(snap.requests.values()) if active else [],
                                notices=sorted(ids), notice_ids=ids, dismissed_notices=dismissed, messages=messages,
                                remote=groups)
    if changed:
        hooks.reconcile(locations.root_of_data(store.data), config or {}, store.data)   # the sections name the devices


def discover(config, store, runner=None):
    if store.read().get("devices"):
        return status(store) | {"repositories": []}
    return remote.discover(config, store, runner)


def _preview(store, plan, token):
    # Translate presentation fields before binding them to the user's review.
    for key in ("warning", "visibility"):
        if key in plan:
            plan[key] = i18n.diagnostic(plan[key], i18n.current(store.data))
    with store.edit() as state:
        if token is None:
            receipt = dict(created=time.time(), salt=secrets.token_hex(16))
            state["device_preview"] = receipt
        else:
            receipt = state.pop("device_preview", None)
            p.require(receipt and 0 <= time.time() - receipt["created"] < 900, STALE)
        expected = p.digest(p.payload("preview", [receipt, plan]))
        if token is not None:
            p.require(isinstance(token, str) and p.HASH.fullmatch(token)
                      and secrets.compare_digest(token, expected), STALE)
    return dict(ok=True, preview_hash=expected, **plan)


def _enable(config, store, values, token, runner):
    name = values.get("name", platform.node()[:40].strip())
    p.name_check(name)
    repository = values.get("repository", remote.DEFAULT)
    p.require(isinstance(repository, str) and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", repository),
              "仓库名请用 1 至 80 个英文字母、数字、短横线或下划线，以字母或数字开头")
    exe, gh, user = remote.account(config, runner)
    key = user["login"] + "/" + repository
    p.require(not groups_of_repo(config, key), remote.HOST_ERROR)
    dest = groupadmin.clone_path(store, key)
    groupadmin._check_locations(store, config["repos"], dest)
    p.require(not dest.parent.exists(), "专用克隆目录已存在")
    try:
        gh([exe, "api", "repos/" + key])
    except send.GitHubHttpError as error:
        if error.status != 404:
            raise
    else:
        raise ValueError("仓库已存在，不会覆盖。请检查设备标记后连接或更换仓库名")
    plan = dict(action="enable", key=key, owner_id=user["id"], name=name,
                private=True, visibility="仅本人及仓库协作者可见", files=[remote.MARK, remote.LOG])
    preview = _preview(store, plan, token)
    if token is None:
        return preview
    # Spend the preview before POST. Never adopt a pre-existing repository on retry.
    created = json.loads(gh([exe, "api", "user/repos", "--method", "POST", "-f", "name=" + repository,
                             "-F", "private=true", "-F", "auto_init=true"]))
    p.require(isinstance(created, dict) and created.get("full_name") == key and created.get("private") is True
              and type(created.get("id")) is int and isinstance(created.get("owner"), dict)
              and type(created["owner"].get("id")) is int
              and created["owner"]["id"] == user["id"] and created["owner"]["login"] == user["login"],
              remote.HOST_ERROR)
    repo = remote.binding(config, store, key, runner)
    p.require(repo["owner_id"] == user["id"] and created["id"] == repo["repo_id"]
              and created["default_branch"] == repo["branch"], remote.HOST_ERROR)
    with delivery_guard(repo, store), remote.checkout(store, repo) as git:
        base = git.pin(repo["branch"])
        send.require_new_bridge(git, base)
        return _write(store, {}, repo, remote.Snapshot(git, base, b"", p.Roster()), plan, config)


def _base_plan(action, repo, tail):
    return dict(action=action, key=repo["key"], repo_id=repo["repo_id"], owner_id=repo["owner_id"],
                branch=repo["branch"], tail=tail, me=repo.get("me"))


def _decision(plan, values, request, requests=()):
    p.require(request and request["request_hash"] == values.get("request_hash")
              and 0 <= time.time() - p.timestamp(request["at"]) < 86400, STALE)
    if plan["action"] == "reject":
        return dict(plan, request=request)
    p.require("proof" in request, OLD_REQUEST)
    code = p.typed_code(values.get("code"))
    if not p.knows(request, code):   # a computer that had to ask twice shows the code of the last only
        others = [r for r in requests if r["name"] == request["name"] and r["id"] != request["id"] and "proof" in r
                  and 0 <= time.time() - p.timestamp(r["at"]) < 86400]
        request = next((r for r in others[:4] if p.knows(r, code)), None)
        p.require(request, p.WRONG_CODE)
    p.require(request["listed"], OTHER_LIST)
    return dict(plan, request=request, code=code)


def _plan(action, values, repo, snap):
    roster = snap.roster
    plan = _base_plan(action, repo, roster.tail)
    if action in ("join", "reset"):
        name = values.get("name", platform.node()[:40].strip())
        p.require(values.get("tail") == roster.tail, STALE)
        if action == "join":
            p.require(snap.status not in ("active", "waiting"), "已加入或正在等待")
            p.name_check(name, roster.members.values())
        else:
            p.name_check(name)
            plan["warning"] = "所有旧设备都会失效。以前的消息和远程群组不再显示，它们在仓库里的文件不会删除"
        return dict(plan, name=name, devices=list(roster.members.values()))
    p.require(snap.status == "active", snap.warning or "本机尚未加入")
    target = values.get("id")
    p.require(isinstance(target, str) and p.ID.fullmatch(target))
    if action in ("approve", "reject"):
        return _decision(plan, values, snap.requests.get(target), snap.requests.values())
    p.require(action in ("remove", "rename") and target in roster.members)
    if action == "rename":
        p.name_check(values.get("name"), roster.members.values(), target)
        plan["name"] = values["name"]
    return dict(plan, target=roster.members[target])


def _write(store, data, repo, snap, plan, config):
    action = plan["action"]
    changes = snap.expired.copy()
    roster = snap.roster
    kind = action
    fields = {}
    if action in START:
        member = p.new_identity(store, plan["name"])
        repo = dict(repo, me=member["id"])
        data = dict(repo=repo, public=member["public"], local_name=member["name"], epoch=roster.reset, seq=0)
        fields = member
    else:
        member = roster.members[repo["me"]]
    seed = p.load_seed(store, member)
    if action == "enable":
        kind = "genesis"
        changes[remote.MARK] = (*remote.ADD, p.canonical(remote.MARKER))
    elif action == "join":
        request = dict(member, nonce=secrets.token_hex(16), at=p.now(), v=2, seen=roster.tail)
        code = p.new_code()
        key = p.pairing_key(code, request["nonce"])
        request = p.sign(seed, "request", dict(request, proof=p.prove(key, "pair-new", request)))
        raw = p.canonical(request)
        changes[remote.REQUESTS + "/" + member["id"] + ".json"] = (*remote.ADD, raw)
        data.update(request_hash=p.digest(raw), pair=dict(code=code, key=key.hex()), request_at=request["at"])
    elif action in ("approve", "reject"):
        request = plan["request"]
        p.require(0 <= time.time() - p.timestamp(request["at"]) < 86400, STALE)
        # With one let in, the others of its name cannot be any more: the name is taken.
        done = [r["id"] for r in snap.requests.values() if action == "approve" and
                r["name"].casefold() == request["name"].casefold()]
        changes |= {remote.REQUESTS + "/" + id + ".json": remote.DELETE for id in (request["id"], *done)}
        fields = dict(p.profile(request), request=request["request_hash"])
        kind = "add"
    elif action in ("remove", "rename"):
        fields = dict(id=plan["target"]["id"])
        if action == "rename":
            fields["name"] = plan["name"]
    if action not in ("join", "reject"):
        record = roster.record(seed, member["id"], kind, fields)
        raw = snap.raw + p.canonical(record) + b"\n"
        p.require(len(raw) <= 4 * 1024 * 1024, "设备名单过长")
        roster.append(p.canonical(record))
        changes[remote.LOG] = (b"100644" if snap.raw else b"000000", b"100644", raw)
        if action == "approve":   # in the same commit: the new computer believes in the list by this alone
            proof = p.prove(p.pairing_key(plan["code"], request["nonce"]), "pair-old", roster.tail)
            name = request["id"] + ".json"
            before = snap.objects(remote.PAIR).get(name, remote.ADD)[0]   # whatever somebody has put there
            changes[remote.PAIR + "/" + name] = (before, b"100644", p.canonical(dict(proof=proof)))
        if action == "reset":
            data["epoch"] = roster.reset
    git = snap.git
    remote.publish(store, git, repo["branch"], snap.pin, changes)
    if git.repo != Path(repo["path"]):
        dest = Path(repo["path"])
        dest.parent.mkdir()
        git.repo.rename(dest)
        git.repo = dest
    # The just-signed tail is a trust anchor even if a new push immediately follows.
    data = dict(data, tail=roster.tail)
    with store.edit() as state:
        state["devices"] = dict(_keep_sequence(state, data), status="alarm", warning=RESYNC,
                                messages={}, remote={}, requests=[])
    current = remote.snapshot(git, repo, data)
    messages = device_mail.collect(config, data, current)
    device_mail.review(config, store, data, messages, None, 0, None)
    remember(store, dict(data, limit=config["max_letter_bytes"]), current, messages, config=config)
    return status(store)


def _due(state):
    return [task for task in state["outbox"].values() if task["kind"] == "device"
            and task["status"] == "pending" and task.get("next_attempt", 0) <= time.time()]


def drain(config, store, state=None):
    if _due(state if state is not None else store.read()):
        sync(config, store)
        return True
    return False


def poll(config, store, data, runner=None):
    """A ref probe holds no device locks. Only a change warrants a verified fetch."""
    if data.get("status") not in ("active", "waiting"):
        return False
    if not remote.changed(config, data, runner):
        from .remote_live import note_checked
        note_checked(store, data["pin"])
        return False
    live = store.read().get("devices", {})
    if (live.get("repo") != data["repo"] or live.get("pin") != data["pin"]
            or live.get("status") != data["status"]):
        return False
    sync(config, store, runner)
    return True


def _exchange(config, store, data, runner):
    repo = data["repo"]
    for attempt in range(2):
        try:
            snap = remote.current(config, store, data, runner)
        except (RuntimeError, OSError, ValueError):
            pending = _due(store.read())
            if pending:
                outbox._error(store, repo, pending, send.DeliveryOffline("设备暂时无法同步"))
            raise
        # Include messages queued during the fetch. Only receipts need the original
        # mail before publishing. A normal burst reads history once after the push.
        pending = _due(store.read())
        receipts = any("message" in task["envelope"] and "group" not in task["envelope"] for task in pending)
        messages = device_mail.collect(config, data, snap) if receipts else None
        try:
            delivered = device_mail.deliver(config, store, data, snap, pending, messages) if pending else []
        except remote.HeadChanged as error:
            if not attempt:
                # Revalidate membership and rebuild on the new head. Keep the
                # same signed envelopes so a lost response cannot duplicate mail.
                data = dict(data, tail=snap.roster.tail)
                continue
            outbox._error(store, repo, pending, error)
            raise
        if delivered:
            snap = remote.snapshot(snap.git, repo, data)
        if delivered or messages is None:
            messages = device_mail.collect(config, data, snap)
        return snap, messages, delivered


def sync(config, store, runner=None, *, analyzer=None, budget=0, refresh=lambda: None):
    with FileLock(store.data / "devices.lock", stale_after=None):
        data = store.read().get("devices")
        if not data:
            return budget
        repo = data["repo"]
        with delivery_guard(repo, store):
            snap, messages, delivered = _exchange(config, store, data, runner)
            # Make the verified mail and delivery state visible before slow analysis.
            device_mail.review(config, store, data, messages, None, 0, None)
            remember(store, dict(data, limit=config["max_letter_bytes"]), snap, messages, delivered, config=config)
            state = store.read()
            owned = state.get("device_drafts", {})
            if snap.status == "active" and owned:
                # Also protect envelopes hidden after removal of a former peer.
                protected = {"dbf-" + name[:-5] for name in snap.objects(remote.LETTERS) if name.endswith(".json")}
                # Signed local envelopes also reference immutable asset IDs. A
                # lost push response must never turn them into orphan drafts.
                protected.update(f["release"] for item in messages.values() for f in item.get("files", ()))
                for job in state["outbox"].values():
                    if job.get("sources") and "sig" in job["envelope"]:
                        protected.add(device_cloud.tag(job["envelope"]))
                        protected.update(f["release"] for f in job["envelope"]["files"])
                try:
                    removed = device_cloud.cleanup(device_cloud.Cloud(config, repo), repo["me"], protected, owned)
                    if removed:
                        with store.edit() as live:
                            for rid in removed:
                                live["device_drafts"].pop(rid, None)
                except (OSError, RuntimeError, ValueError, device_cloud.Missing):
                    pass  # Maintenance retries on the next verified exchange.

    if snap.status == "active":
        device_files.sync(config, store)
    if analyzer and budget and any(m.get("analysis_pending") for m in messages.values()):
        left = device_mail.review(config, store, data, messages, analyzer, budget, refresh)
        if left != budget:
            device_mail.merge_reviews(store, repo, messages)
        return left
    return budget


def change(config, store, action, values, token=None, runner=None):
    p.require(isinstance(values, dict) and isinstance(action, str))
    allowed = {"enable": {"name", "repository"}, "join": {"key", "name", "tail"},
               "reset": {"key", "name", "tail"}, "approve": {"id", "request_hash", "code"},
               "reject": {"id", "request_hash"}, "rename": {"id", "name"}, "remove": {"id"},
               "send": {"to", "body"}, "handoff": {"id", "target"},
               "continue": {"id", "target", "workspace"}}
    p.require(action in allowed and values.keys() <= allowed[action], "无效的设备操作")
    if token is None and action in ("approve", "reject"):
        # Preview the card on screen. Confirmation still fetches and checks the
        # exact request and current roster before making a change.
        data = store.read().get("devices", {})
        p.require(data.get("status") == "active", STALE)
        request = next((r for r in data["requests"] if r["id"] == values.get("id")), None)
        plan = _base_plan(action, data["repo"], data["tail"])
        return _preview(store, _decision(plan, values, request, data["requests"]), None)
    with FileLock(store.data / "devices.lock", stale_after=None, wait=3):
        data = store.read().get("devices", {})
        if action == "enable":
            p.require(not data, "设备仓库已登记")
            return _enable(config, store, values, token, runner)
        if data:
            repo = data["repo"]
        else:
            p.require(action in ("join", "reset"), "尚未开启")
            repo = remote.binding(config, store, values.get("key"), runner)
        p.require(values.get("key", repo["key"]) == repo["key"], STALE)
        with delivery_guard(repo, store), (nullcontext() if data else remote.checkout(store, repo)) as git:
            snap = remote.current(config, store, data, runner) if data else remote.snapshot(git, repo, {})
            if data and (snap.status != "active" or snap.roster.tail != data["tail"]):
                # Persist every verified advance, including a removal seen during a preview; and what was sent by then,
                # as this commit counts as read from here on (poll).
                messages = device_mail.collect(config, data, snap)
                device_mail.review(config, store, data, messages, None, 0, None)
                remember(store, data, snap, messages, config=config)
                data = store.read()["devices"]
            if action in ("send", "handoff", "continue"):
                p.require(data.get("status") == "active", STALE)
                plan, item = device_mail.plan(config, store, data, snap, action, values, preview=token is None)
                preview = _preview(store, plan, token)
                if token is None:
                    return preview
                return device_mail.confirm(config, store, data, snap, plan, item)
            plan = _plan(action, values, repo, snap)
            preview = _preview(store, plan, token)
            if token is None:
                return preview
            return _write(store, data, repo, snap, plan, config)
