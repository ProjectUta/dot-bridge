"""Device enrolment, approval receipts and synchronization transactions."""
from contextlib import nullcontext
from pathlib import Path
import json
import platform
import re
import secrets
import time

from . import device_mail, device_protocol as p, device_repo as remote, groupadmin, i18n, outbox, send
from .groups import delivery_guard
from .state import FileLock

STALE = "设备预览已过期或内容已变化，请重新预览"
START = ("enable", "join", "reset")


def status(store):
    data = store.read().get("devices", {})
    result = dict(ok=True, status=data.get("status", "disabled"), key=data.get("repo", {}).get("key"),
                  me=data.get("repo", {}).get("me"), warning=data.get("warning", ""),
                  notices=data.get("notices", []), devices=data.get("members", []),
                  tail=data.get("tail"), code=data.get("code"), synced_at=data.get("synced_at"),
                  default_name=platform.node()[:40].strip(), default_repository=remote.DEFAULT)
    result["requests"] = [r for r in data.get("requests", []) if 0 <= time.time() - p.timestamp(r["at"]) < 86400]
    if result["status"] == "waiting" and time.time() - p.timestamp(data["request_at"]) >= 86400:
        result.update(status="expired", warning="申请已过期，请重新申请")
    if result["status"] != "waiting":
        result["code"] = None
    lang = i18n.current(store.data)
    result["warning"] = i18n.diagnostic(result["warning"], lang)
    result["notices"] = [i18n.diagnostic(note, lang) for note in result["notices"]]
    return result


def remember(store, data, snap, messages=None):
    active = snap.status == "active"
    if messages is None:
        messages = data.get("messages", {}) if data.get("pin") == snap.pin else {}
    if not active:
        messages = {}
    members = []
    for row in snap.roster.members.values():
        unread = sum(1 for m in messages.values() if m["from"] == row["id"]
                     and m["to"] == data["repo"]["me"] and not m["read"])
        local = row["id"] == data["repo"]["me"]
        members.append(dict(row, local=local, unread=unread,
                            last_activity=p.now() if local else snap.roster.activity.get(row["id"])))
    with store.edit() as state:
        state["devices"] = dict(data, pin=snap.pin, tail=snap.roster.tail, members=members,
                                status=snap.status, warning=snap.warning, synced_at=p.now(),
                                requests=list(snap.requests.values()) if active else [],
                                notices=sorted(snap.notices), messages=messages)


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
    p.require(not groupadmin._find(config, key), remote.HOST_ERROR)
    dest = groupadmin.clone_path(store, key)
    groupadmin._check_locations(store, config["repos"], dest)
    p.require(not dest.parent.exists(), "专用克隆目录已存在")
    try:
        gh([exe, "api", "repos/" + key])
    except send.GitHubHttpError as error:
        if error.status != 404:
            raise
    else:
        raise ValueError("仓库已存在，不会覆盖。请检查设备标记后申请加入或更换仓库名")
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


def _plan(action, values, repo, snap):
    roster = snap.roster
    plan = dict(action=action, key=repo["key"], repo_id=repo["repo_id"], owner_id=repo["owner_id"],
                branch=repo["branch"], tail=roster.tail, me=repo.get("me"))
    if action in ("join", "reset"):
        name = values.get("name", platform.node()[:40].strip())
        p.require(values.get("tail") == roster.tail, STALE)
        if action == "join":
            p.require(snap.status not in ("active", "waiting"), "已加入或正在等待")
            p.name_check(name, roster.members.values())
        else:
            p.name_check(name)
            plan["warning"] = "所有旧设备都会失效"
        return dict(plan, name=name, devices=list(roster.members.values()))
    p.require(snap.status == "active", snap.warning or "本机尚未加入")
    target = values.get("id")
    p.require(isinstance(target, str) and p.ID.fullmatch(target))
    if action in ("approve", "reject"):
        request = snap.requests.get(target)
        p.require(request and request["request_hash"] == values.get("request_hash"), STALE)
        return dict(plan, request=request, warning="两台电脑上的码一致再点允许")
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
        data = dict(repo=repo, public=member["public"], epoch=roster.reset, seq=0)
        fields = member
    else:
        member = roster.members[repo["me"]]
    seed = p.load_seed(store, member)
    if action == "enable":
        kind = "genesis"
        changes[remote.MARK] = (*remote.ADD, p.canonical(remote.MARKER))
    elif action == "join":
        request = p.sign(seed, "request", dict(member, nonce=secrets.token_hex(16), at=p.now()))
        raw = p.canonical(request)
        changes[remote.REQUESTS + "/" + member["id"] + ".json"] = (*remote.ADD, raw)
        data.update(request_hash=p.digest(raw), code=p.pairing_code(request), request_at=request["at"])
    elif action in ("approve", "reject"):
        request = plan["request"]
        p.require(0 <= time.time() - p.timestamp(request["at"]) < 86400, STALE)
        changes[remote.REQUESTS + "/" + request["id"] + ".json"] = remote.DELETE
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
        state["devices"] = dict(data, status="alarm", warning="请重新同步设备", messages={}, requests=[])
    current = remote.snapshot(git, repo, data)
    messages = device_mail.collect(config, data, current)
    device_mail.review(config, store, data, messages, None, 0, None)
    remember(store, dict(data, limit=config["max_letter_bytes"]), current, messages)
    return status(store)


def _due(state):
    return [task for task in state["outbox"].values() if task["kind"] == "device"
            and task["status"] == "pending" and task.get("next_attempt", 0) <= time.time()]


def drain(config, store):
    if _due(store.read()):
        sync(config, store)
        return True
    return False


def sync(config, store, runner=None, *, analyzer=None, budget=0, refresh=lambda: None):
    with FileLock(store.data / "devices.lock", stale_after=None):
        state = store.read()
        data = state.get("devices")
        if not data:
            return budget
        repo = data["repo"]
        pending = _due(state)
        with delivery_guard(repo, store):
            try:
                snap = remote.current(config, store, data, runner)
            except (RuntimeError, OSError, ValueError):
                if pending:
                    outbox._error(store, repo, pending, send.DeliveryOffline("设备暂时无法同步"))
                raise
            messages = device_mail.collect(config, data, snap)
            for task in pending:
                try:
                    device_mail.deliver(config, store, data, snap, task, messages)
                except ValueError as error:
                    outbox._error(store, repo, [task], error)
                except (RuntimeError, OSError):
                    outbox._error(store, repo, [task], send.DeliveryOffline("设备投递待重试"))
                    break
                snap = remote.snapshot(snap.git, repo, data)
                messages = device_mail.collect(config, data, snap)
            budget = device_mail.review(config, store, data, messages, analyzer, budget, refresh)
            remember(store, dict(data, limit=config["max_letter_bytes"]), snap, messages)
            return budget


def change(config, store, action, values, token=None, runner=None):
    p.require(isinstance(values, dict) and isinstance(action, str))
    allowed = {"enable": {"name", "repository"}, "join": {"key", "name", "tail"},
               "reset": {"key", "name", "tail"}, "approve": {"id", "request_hash"},
               "reject": {"id", "request_hash"}, "rename": {"id", "name"}, "remove": {"id"},
               "send": {"to", "body", "task", "directory"}, "read": {"id"}, "handoff": {"id", "target"}}
    p.require(action in allowed and values.keys() <= allowed[action], "无效的设备操作")
    with FileLock(store.data / "devices.lock", stale_after=None):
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
                # Persist every verified advance, including a removal seen during a preview.
                remember(store, data, snap)
                data = store.read()["devices"]
            if action in ("send", "read", "handoff"):
                p.require(data.get("status") == "active", STALE)
                plan, item = device_mail.plan(config, store, data, snap, action, values)
                preview = _preview(store, plan, token)
                if token is None:
                    return preview
                return device_mail.confirm(config, store, data, snap, plan, item)
            plan = _plan(action, values, repo, snap)
            preview = _preview(store, plan, token)
            if token is None:
                return preview
            return _write(store, data, repo, snap, plan, config)
