"""Remote groups: one project each, shared by one user's own computers through their one device repository.

A message to a computer goes straight to the AI there, in the folder that computer chose for the group: to a Claude
Code session open there (handoff.push_to_session), else to a new one. What stands for the user is the device's
signature: only a device on the signed list (device_protocol.Roster) can write one, and nothing else is asked. The files
are beside .bridge/, not in it: a version that does not know them never lists them, and goes on exchanging device
messages (inside .bridge/ it would stop, device_repo.snapshot).

    .remote/groups/<group>/group.json                 its name, signed by the device that made it
    .remote/groups/<group>/members/<device>.json      whether that device takes its messages, signed by it
    .remote/groups/<group>/letters/<device>-<n>.json  a message to one device, or the answer to one
    .remote/groups/<group>/receipts/<message>.json    what became of a message, signed by the device it was to

The folder of a group is only ever kept on this computer (state["remote"]["bindings"]).
"""
import contextlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from . import (device_protocol as p, device_repo as remote, handoff, hooks, i18n, locations, outbox, send as letters,
               session_inbox)
from .state import write_text_atomic

TOP = ".remote"
ROOT = TOP + "/groups"
BAD = "已忽略无法验证的远程群组数据"
STALE = "远程群组已变化，请重新同步"
GONE = "这个远程群组不在了，或那台电脑没有加入"
MEMBER_STATES = ("on", "paused", "left")
# What a receipt says of a message: it waits for a session that is at work (the one thing a later receipt replaces), an
# AI session was opened with it, a running one took it, it may have been started (Dot Bridge stopped in between: never
# tried again), or it could not be.
RECEIPT_STATES = ("queued", "started", "taken", "unsure", "failed")
CODES = ("", "no_ai", "no_folder", "open_failed", "left")
LETTER = {"group", "from", "to", "at", "seq", "body", "sig"}
FILE = re.compile(r"([0-9a-f]{32})/(?:group\.json|(members|letters|receipts)/([0-9a-f-]+)\.json)")
SMALL = 1024
STARTING = 120   # seconds a start may take before it counts as one that was interrupted
# A message left for an open session, in seconds: taken back from one that did not hear the bell; the sender is told
# that the session is at work; taken back from it all the same (it is most likely asking someone who is not there).
UNHEARD, BUSY, STUCK = 60, 15, 900
PERMISSIONS = ("", "acceptEdits", "auto", "bypassPermissions")   # Claude Code's --permission-mode; "": as the user has it set


def path(group, *parts):
    return "/".join((ROOT, group, *parts)) + ".json"


def owns(name):
    """Whether device_repo.publish may write this path for a remote group."""
    return name.startswith(ROOT + "/") and FILE.fullmatch(name.removeprefix(ROOT + "/")) is not None


def _signed(members, purpose, row, fields, group):
    p.require(set(row) == fields and row["group"] == group)
    p.timestamp(row["at"])
    p.verify(members[row["from"]], purpose, row)


def _letter(row, group, members):
    p.require(LETTER <= set(row) <= LETTER | {"answers"} and row["group"] == group and row["from"] != row["to"])
    p.require(type(row["seq"]) is int and 0 < row["seq"] < 2**53 and row["to"] in members)
    p.require(isinstance(row["body"], str) and row["body"].strip() and "\x00" not in row["body"])
    p.require("answers" not in row or isinstance(row["answers"], str) and p.HASH.fullmatch(row["answers"]))
    p.timestamp(row["at"])
    p.verify(members[row["from"]], "remote-letter", row)


def collect(config, repo, snap):
    """What the repository says of the remote groups at this commit: {"groups", "messages"}; only what a device of the
    list signed. Anything else there is left out and noticed, one file at a time."""
    result = dict(groups={}, messages={})
    if snap.status != "active":
        return result
    names = {}
    for directory, leaf, entry in [(directory, leaf, entry) for directory, entries in snap.directories.items()
                                   if directory == TOP or directory.startswith(TOP + "/")
                                   for leaf, entry in entries.items() if entry[0] != b"040000"]:
        whole = directory + "/" + leaf
        match = FILE.fullmatch(whole.removeprefix(ROOT + "/")) if whole.startswith(ROOT + "/") else None
        limit = config["max_letter_bytes"] if match and match[2] == "letters" else SMALL
        if match is None or entry[0] != b"100644" or entry[1] > limit:
            snap.notice(BAD, directory, leaf)
        else:
            names[directory, leaf] = match, entry
    if not names:
        return result
    blobs = {}
    batch, size = [], 0
    ids = sorted({entry[2]: entry[1] for _, entry in names.values()}.items())
    for index, (oid, length) in enumerate(ids):   # few Git processes, each with a bounded answer
        batch.append(oid)
        size += length
        if size > 2 * 1024 * 1024 or len(batch) == 512 or index == len(ids) - 1:
            blobs.update(snap.git.blobs(batch, max_letter_bytes=max(SMALL, config["max_letter_bytes"])))
            batch, size = [], 0
    keys = {id: member["public"] for id, member in snap.roster.members.items()}
    me = repo["me"]
    # A group's own file first, then who is in it, then the messages, then what became of them.
    order = {None: 0, "members": 1, "letters": 2, "receipts": 3}
    for (directory, leaf), (match, entry) in sorted(names.items(), key=lambda row: (order[row[1][0][2]], row[0])):
        gid, kind, name = match[1], match[2], match[3]
        try:
            raw = blobs[entry[2]]
            row = p.parse(raw)
            if kind is None:
                # The device that made it may have been removed since: the group stays the user's.
                _signed(snap.roster.known, "remote-group", row, {"group", "name", "from", "at", "sig"}, gid)
                p.name_check(row["name"])
                result["groups"][gid] = dict(id=gid, name=row["name"], at=row["at"], by=row["from"], members={})
                continue
            group = result["groups"][gid]
            if kind == "members":
                p.require(row.get("from") == name and row.get("state") in MEMBER_STATES)
                if name in snap.roster.known and name not in keys:
                    continue   # removed from the list: it is in no group any more, and nothing is wrong
                _signed(keys, "remote-member", row, {"group", "from", "at", "state", "sig"}, gid)
                group["members"][name] = dict(state=row["state"], at=row["at"])
            elif kind == "letters":
                if row.get("from") not in keys or row.get("to") not in keys:
                    p.require(row.get("from") in snap.roster.known and row.get("to") in snap.roster.known)
                    continue
                p.require(name == f'{row["from"]}-{row["seq"]}')
                _letter(row, gid, keys)
                if me in (row["from"], row["to"]):
                    key = p.digest(raw)
                    result["messages"][key] = dict({k: v for k, v in row.items() if k != "sig"}, id=key)
            else:
                p.require(row.get("message") == name and row.get("state") in RECEIPT_STATES and row.get("code") in CODES)
                if row.get("from") not in keys or name not in result["messages"]:
                    continue   # of a device since removed, or between two others
                item = result["messages"][name]
                _signed(keys, "remote-receipt", row,
                        {"group", "from", "to", "at", "message", "state", "code", "sig"}, gid)
                p.require(row["from"] == item["to"] and row["to"] == item["from"] and gid == item["group"])
                item["receipt"] = dict(state=row["state"], code=row["code"], at=row["at"])
        except (ValueError, KeyError, TypeError):
            snap.notice(BAD, directory, leaf)
    return result


# ---- This computer's own part

def _local(state):
    local = state.setdefault("remote", {})
    local.setdefault("bindings", {})
    local.setdefault("runs", {})
    local.setdefault("read", [])
    return local


def _binding(state, gid):
    """What this computer chose for the group, None when it is not in it. One made under a former device ID (the device
    was removed and connected again) no longer counts."""
    binding = state.get("remote", {}).get("bindings", {}).get(gid)
    return binding if binding and binding["me"] == state["devices"]["repo"]["me"] else None


def _active(state):
    data = state.get("devices", {})
    p.require(data.get("status") == "active", data.get("warning") or STALE)
    return data


def _seed(store, data):
    me = data["repo"]["me"]
    member = next((m for m in data["members"] if m["id"] == me), None)
    p.require(member is not None, STALE)
    return p.load_seed(store, member)


def _queue(state, data, seed, purpose, name, row):
    """One signed file into the outbox, to go out with the next sync (device_mail.deliver)."""
    envelope = p.sign(seed, purpose, dict(row, **{"from": data["repo"]["me"], "at": p.now()}))
    task = outbox._task(data["repo"], "device", name, data["pin"], envelope=envelope)
    # A device's own state of a group is one file it writes again: only the last one counts.
    for key, other in list(state["outbox"].items()):
        if other["kind"] == "device" and other["filename"] == name:
            del state["outbox"][key]
    state["outbox"][task["id"]] = task
    return task["id"]


def _folder(folder, data):
    return str(handoff.check_device_folder(folder, data))


def create(store, name, folder, *, permissions=""):
    """A new group, with this computer in it. folder stays on this computer."""
    p.name_check(name)
    p.require(permissions in PERMISSIONS)
    folder = _folder(folder, store.data)
    with store.edit() as state:
        data = _active(state)
        groups = _view(state)["groups"]
        p.require(all(g["name"].casefold() != name.casefold() for g in groups.values()), "已有同名的远程群组")
        seed = _seed(store, data)
        gid = secrets.token_hex(16)
        _queue(state, data, seed, "remote-group", path(gid, "group"), dict(group=gid, name=name))
        _join(state, store, seed, gid, folder, permissions)
    return dict(ok=True, group=gid)


def _join(state, store, seed, gid, folder, permissions, session=""):
    data, local, before = state["devices"], _local(state), _binding(state, gid)
    binding = dict(folder=folder, permissions=permissions, session=session, me=data["repo"]["me"])
    if before is None:
        _close(state, store, gid)
    elif before["folder"] != folder:
        binding.update(session="", paused=before.get("paused", False))   # that session is in the folder before
        _recall(state, store, gid)
    else:
        binding.update({key: before[key] for key in ("paused", "added") if key in before})
    local["bindings"][gid] = binding
    _queue(state, data, seed, "remote-member", path(gid, "members", data["repo"]["me"]),
           dict(group=gid, state="paused" if binding.get("paused") else "on"))


def _take_back(store, run):
    """Take a message left for an open session back, before it has it. Returns whether that was in time."""
    return run["state"] == "handed" and session_inbox.withdraw(store.data, run["delivery"])


def _recall(state, store, gid=None):
    """What the sessions open here (in one group's folder) have not taken yet waits again."""
    for run in _local(state)["runs"].values():
        if gid in (None, run["group"]) and _take_back(store, run):
            run["state"] = "again"


def _close(state, store, gid):
    """What was sent here while this computer was in the group, and was not begun, is not begun in another folder
    after it left or joined again."""
    data = state["devices"]
    runs = _local(state)["runs"]
    _recall(state, store, gid)
    for item in (data.get("remote") or {}).get("messages", {}).values():
        if item["group"] == gid and item["to"] == data["repo"]["me"] and _to_begin(item, runs):
            runs[item["id"]] = dict(state="failed", code="left", at=time.time(), group=gid)


def _to_begin(item, runs):
    """Whether this message to this computer has not been begun, or was taken back from a session that had not."""
    run = runs.get(item["id"])
    return "answers" not in item and (run["state"] == "again" if run else "receipt" not in item)


def join(store, gid, folder, *, permissions="", session=""):
    """This computer takes the group's messages in folder from now on; again: another folder. session: the open one
    they go to (sessions) while it is open; "", the one spoken in last."""
    p.require(permissions in PERMISSIONS and (not session or session_inbox.SESSION.fullmatch(session)))
    folder = _folder(folder, store.data)
    with store.edit() as state:
        data = _active(state)
        p.require(gid in _view(state)["groups"], GONE)
        _join(state, store, _seed(store, data), gid, folder, permissions, session)
    return dict(ok=True, group=gid)


def _root(store):
    return locations.root_of_data(store.data).resolve()


def _login(state):
    return state["devices"]["repo"]["key"].split("/")[0]


def _hook(config, store, gid):
    """Claude Code sessions opened in the group's folder from now on can take its messages (the hooks swall.hooks
    writes; the dialog says so). Where that cannot be, each message opens a new session."""
    state = store.read()
    folder, root = Path(_binding(state, gid)["folder"]), _root(store)
    if (not any(target.startswith("claude") for target in handoff.available_targets(config))
            or hooks.takes_handoffs(root, folder)):
        return
    reminded = hooks.active(root, folder)   # the folder of a chat group too, whose user did not tick these
    with contextlib.suppress(OSError, ValueError):
        hooks.install(root, folder, _login(state), running=True, keep_me=True)
        with store.edit() as state:
            binding = _binding(state, gid)
            if reminded and binding is not None:
                binding["added"] = True


def _unhook(config, store, binding):
    """What was written into a folder the group no longer works in is taken back, as far as nothing else there is
    for it."""
    root, folder = _root(store), Path(binding["folder"])
    state = store.read()
    shared = any(other["folder"] == binding["folder"] for other in state["remote"]["bindings"].values())
    with contextlib.suppress(OSError, ValueError), contextlib.ExitStack() as undo:
        gone = hooks.take_back(root, folder, _login(state), undo, config=config, leaving={})
        if not gone and binding.get("added") and not shared:
            hooks.drop_running(root, folder, undo)
            gone = True
        undo.pop_all()
        if gone:
            handoff.withdraw_folder(store, folder)


def _there(store, folder):
    """The sessions open in a group's folder that a message can go to, the default first. Only those that wake up by
    themselves: nobody is at this computer to speak to another."""
    taking = hooks.takes_handoffs(_root(store), folder)
    return [row for row in handoff.open_sessions(store, folder, taking=taking) if row["open"] and row["can_wake"]]


def sessions(store, gid):
    """For the group's settings: whether open sessions can take its messages, those there are, and the one chosen."""
    binding = _binding(store.read(), gid)
    p.require(binding is not None, GONE)
    rows, chosen = _there(store, binding["folder"]), binding.get("session", "")
    return dict(ok=True, taking=hooks.takes_handoffs(_root(store), binding["folder"]),
                sessions=rows, chosen=chosen if any(row["id"] == chosen for row in rows) else "")


def _asks_first(config, store, gid):
    """Whether the first session in the group's folder may wait at a question of the AI's own, with nobody at this
    computer to answer it. Only Claude Code's own notes say that it will not: it trusts the folder, and the user has
    agreed to its mode without confirmations when that is the one chosen."""
    binding = store.read()["remote"]["bindings"][gid]
    target, _ = _target(config, store, binding)
    if target != "claude-cli":
        return target is not None
    from . import hooks
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home())
    try:
        projects = json.loads((home / ".claude.json").read_text("utf-8"))["projects"]
        wanted = os.path.normcase(binding["folder"])
        trusted = any(os.path.normcase(name) == wanted and row.get("hasTrustDialogAccepted") is True
                      for name, row in projects.items())
        if trusted and binding["permissions"] == "bypassPermissions":
            theirs = hooks.targets()["Claude Code"].with_name("settings.json")
            return json.loads(theirs.read_text("utf-8")).get("skipDangerousModePermissionPrompt") is not True
        return not trusted
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return True


def open_once(config, store, gid):
    """The AI in the group's folder with nothing to do, for what it asks the first time, while the user is here."""
    state = store.read()
    binding = _binding(state, gid) if _active(state) else None
    p.require(binding is not None, GONE)
    folder = _folder(binding["folder"], store.data)
    target, extra = _target(config, store, binding)
    p.require(target is not None, "这台电脑上没有能直接启动的 AI 命令行工具")
    script = store.handoff_dir(state["devices"]["repo"]["key"]) / (gid[:24] + ".command")
    script.parent.mkdir(parents=True, exist_ok=True)
    handoff._launch_cli(handoff.backends.command_prefix(config, target.removesuffix("-cli")) + extra, folder, script)
    return dict(ok=True, group=gid)


def set_state(store, gid, wanted):
    """Pause, resume or leave a group on this computer."""
    p.require(wanted in MEMBER_STATES)
    with store.edit() as state:
        data = _active(state)
        local = _local(state)
        p.require(_binding(state, gid) is not None, GONE)
        if wanted == "left":
            _close(state, store, gid)
            del local["bindings"][gid]
        else:
            local["bindings"][gid]["paused"] = wanted == "paused"
            if wanted == "paused":
                _recall(state, store, gid)
        _queue(state, data, _seed(store, data), "remote-member", path(gid, "members", data["repo"]["me"]),
               dict(group=gid, state=wanted))
    return dict(ok=True, group=gid)


def pause_all(store, paused):
    """Nothing is started on this computer while it is on. Messages wait; the other computers are not told."""
    p.require(type(paused) is bool)
    with store.edit() as state:
        _local(state)["paused"] = paused
        if paused:
            _recall(state, store)
    return dict(ok=True, paused=paused)


def _view(state):
    """The groups as last verified, with what this computer has queued over them."""
    data = state.get("devices", {})
    seen = data.get("remote") or {}
    groups = {gid: dict(g, members=dict(g["members"])) for gid, g in seen.get("groups", {}).items()}
    messages = dict(seen.get("messages", {}))
    repo = data.get("repo", {})
    for task in state["outbox"].values():
        row = task.get("envelope") or {}
        if task["kind"] != "device" or "group" not in row or task["identity"] != outbox._identity(repo):
            continue
        if "name" in row:
            groups.setdefault(row["group"], dict(id=row["group"], name=row["name"], at=row["at"], by=row["from"],
                                                 members={}))
        elif "message" in row:
            if row["message"] in messages:
                item = messages[row["message"]]
                messages[row["message"]] = dict(item, receipt=dict(state=row["state"], code=row["code"], at=row["at"]))
        elif "body" in row:
            key = p.digest(p.canonical(row))
            messages[key] = dict({k: v for k, v in row.items() if k != "sig"}, id=key, delivery=task["status"],
                                 job=task["id"])
        elif row["group"] in groups:
            groups[row["group"]]["members"][row["from"]] = dict(state=row["state"], at=row["at"])
    return dict(groups=groups, messages=messages)


def _news(item, me, read):
    """Whether the user has something new to see in this message: an answer, or one of theirs that was not begun."""
    if item["id"] in read:
        return False
    if "answers" in item:
        return item["to"] == me
    return item["from"] == me and item.get("receipt", {}).get("state") in ("failed", "unsure")


def news(state):
    """The IDs of what the user has not seen yet, for the tray (state.device_waiting)."""
    data = state["devices"]
    me, read = data["repo"]["me"], state.get("remote", {}).get("read", [])
    return [key for key, item in (data.get("remote") or {}).get("messages", {}).items() if _news(item, me, read)]


def mark_read(store, gid):
    """The user has the group open."""
    state = store.read()
    data = _active(state)
    me, read = data["repo"]["me"], state.get("remote", {}).get("read", [])
    new = [key for key, m in _view(state)["messages"].items() if m["group"] == gid and _news(m, me, read)]
    if new:
        with store.edit() as state:
            read = _local(state)["read"]
            read.extend(key for key in new if key not in read)
    return dict(ok=True, changed=bool(new))


def status(store):
    """Every group for the sidebar, the ones this computer is in first."""
    state = store.read()
    data = state.get("devices", {})
    local = state.get("remote", {})
    if data.get("status") != "active":
        return dict(ok=True, groups=[], paused=bool(local.get("paused")))
    me = data["repo"]["me"]
    view = _view(state)
    names = {m["id"]: m["name"] for m in data["members"]}
    rows = []
    for gid, group in view["groups"].items():
        binding = _binding(state, gid)
        mine = [m for m in view["messages"].values() if m["group"] == gid]
        last = max(mine, key=lambda m: (m["at"], m["seq"]), default=None)
        rows.append(dict(
            id=gid, name=group["name"], joined=binding is not None, folder=binding and binding["folder"],
            permissions=binding["permissions"] if binding else "", paused=bool(binding and binding.get("paused")),
            devices=sorted((dict(id=id, name=names[id], local=id == me, state=member["state"])
                            for id, member in group["members"].items() if id in names and member["state"] != "left"),
                           key=lambda d: d["name"].casefold()),
            unread=sum(_news(m, me, local.get("read", [])) for m in mine),
            last_at=last and last["at"], last_preview=" ".join(last["body"].split())[:100] if last else ""))
    rows.sort(key=lambda r: r["name"].casefold())
    rows.sort(key=lambda r: (r["joined"], r["last_at"] or ""), reverse=True)
    return dict(ok=True, groups=rows, paused=bool(local.get("paused")))


def messages(store, gid):
    state = store.read()
    data = _active(state)
    view = _view(state)
    p.require(gid in view["groups"], GONE)
    runs = state.get("remote", {}).get("runs", {})
    names = {m["id"]: m["name"] for m in data["members"]}   # of those that have left the group too
    rows = [dict(m, mine=m["from"] == data["repo"]["me"], delivery=m.get("delivery", "published"),
                 from_name=names[m["from"]], to_name=names[m["to"]], run=runs.get(m["id"], {}).get("state"))
            for m in view["messages"].values() if m["group"] == gid and {m["from"], m["to"]} <= names.keys()]
    return dict(ok=True, messages=sorted(rows, key=lambda m: (m["at"], m["seq"])))


def send(config, store, gid, to, body, *, answers=None):
    """A message to one computer of the group. answers: the message this is the answer to; an answer is shown there and
    never starts anything."""
    p.require(isinstance(body, str) and body.strip(), "请先写内容")
    with store.edit() as state:
        data = _active(state)
        me = data["repo"]["me"]
        group = _view(state)["groups"].get(gid)
        p.require(group is not None and to != me and to in {m["id"] for m in data["members"]}, GONE)
        # An answer goes back whether or not that computer still takes messages here.
        p.require(answers is not None or group["members"].get(to, {}).get("state") in ("on", "paused"), GONE)
        row = dict(group=gid, to=to, seq=data["seq"] + 1, body=body.replace("\r\n", "\n"))
        if answers is not None:
            row["answers"] = answers
        example = dict(row, **{"from": me, "at": p.now()}, sig="0" * 128)
        p.require(len(p.canonical(example)) <= config["max_letter_bytes"], "信件超过大小上限")
        job = _queue(state, data, _seed(store, data), "remote-letter", path(gid, "letters", f'{me}-{row["seq"]}'), row)
        data["seq"] = row["seq"]
    return dict(ok=True, queued=True, job=job)


def change(config, store, action, values):
    """The windows' one way in: everything here is the user's own choice on this computer, or a message of theirs."""
    fields = {"create": {"name", "folder", "permissions"}, "join": {"group", "folder", "permissions", "session"},
              "state": {"group", "state"}, "pause_all": {"paused"}, "read": {"group"}, "open": {"group"},
              "send": {"group", "to", "body"}}
    p.require(isinstance(action, str) and action in fields and isinstance(values, dict)
              and values.keys() == fields[action] and all(isinstance(values[k], str) for k in values if k != "paused"),
              "无效的设备操作")
    if action in ("create", "join", "state"):
        state = store.read()
        before = _binding(state, values["group"]) if action != "create" and "devices" in state else None
        if action == "create":
            result = create(store, values["name"], values["folder"], permissions=values["permissions"])
        elif action == "join":
            result = join(store, values["group"], values["folder"], permissions=values["permissions"],
                          session=values["session"])
        else:
            result = set_state(store, values["group"], values["state"])
        now = _binding(store.read(), result["group"])
        if before and (now is None or now["folder"] != before["folder"]):
            _unhook(config, store, before)
        if action == "state":
            return result
        _hook(config, store, result["group"])
        return dict(result, open_once=_asks_first(config, store, result["group"]))
    if action == "pause_all":
        return pause_all(store, values["paused"])
    if action == "read":
        return mark_read(store, values["group"])
    if action == "open":
        return open_once(config, store, values["group"])
    return send(config, store, values["group"], values["to"], values["body"])


def answer(config, store, message, body):
    """The answer to a message this computer was sent: back to the computer it came from, in the same group. For the AI
    that did the work (the handoff file says how); it is the user's own message, so nothing is previewed first."""
    state = store.read()
    data = _active(state)
    item = _view(state)["messages"].get(message)
    p.require(item is not None and item["to"] == data["repo"]["me"] and "answers" not in item, "没有这条消息")
    return send(config, store, item["group"], item["from"], body, answers=message)


def answer_command(config, store, message, file, runner=None):
    """main.py remote-answer: queue the answer in this file and try to send it at once. Returns what to say."""
    from . import devices, sendcli
    body = sendcli._body(file)
    p.require(len(body) <= letters.MAX_REPLY_CHARS, "信件超过大小上限")
    job = answer(config, store, message, body)["job"]
    try:
        devices.sync(config, store, runner)
    except (OSError, ValueError, RuntimeError):
        pass   # it stays queued: Dot Bridge sends it later
    state = store.read()
    item = state["devices"].get("remote", {}).get("messages", {}).get(message, {})
    name = next((m["name"] for m in state["devices"]["members"] if m["id"] == item.get("from")), "")
    return i18n.t("remote_answer_queued" if job in state["outbox"] else "remote_answered", i18n.current(store.data),
                  device=name)


def prepare(config, data, snap, task):
    """device_mail.deliver's check of one queued file against the verified head: (path, change), (None, None) when it is
    there already."""
    row = task["envelope"]
    keys = {id: member["public"] for id, member in snap.roster.members.items()}
    gid, name = row["group"], task["filename"]
    p.require(owns(name) and row["from"] == data["repo"]["me"], STALE)
    if "body" in row:
        _letter(row, gid, keys)
        p.require(name == path(gid, "letters", f'{row["from"]}-{row["seq"]}'), STALE)
    raw = p.canonical(row)
    directory, _, leaf = name.rpartition("/")
    entry = snap.objects(directory).get(leaf)
    if entry is None:
        return name, (*remote.ADD, raw)
    p.require(entry[0] == b"100644", STALE)
    there = snap.git.blob(snap.pin, name)
    if there == raw:
        return None, None
    # Only a device's own state is written again, and what became of a message that waited for a session.
    p.require("state" in row and ("message" not in row or p.parse(there)["state"] == "queued"), STALE)
    return name, (b"100644", b"100644", raw)


# ---- What was sent to this computer

def due(state):
    """The messages to start now, oldest first: to this computer, in a group it is in, not started before."""
    data = state.get("devices", {})
    local = state.get("remote", {})
    if data.get("status") != "active" or local.get("paused") or not local.get("bindings"):
        return []
    me = data["repo"]["me"]
    seen = data.get("remote") or {}
    runs = local.get("runs", {})
    rows = [m for m in seen.get("messages", {}).values()
            if m["to"] == me and _to_begin(m, runs) and m["group"] in seen.get("groups", {})
            and (binding := _binding(state, m["group"])) and not binding.get("paused")]
    return sorted(rows, key=lambda m: (m["at"], m["from"], m["seq"]))


def _said(run):
    """What a run's receipt says; None while there is nothing to say."""
    return run["state"] if run["state"] in RECEIPT_STATES else "queued" if run.get("queued") else None


def _untold(state):
    """[(message, run)] whose sender has not been told how it stands here."""
    data = state.get("devices", {})
    if data.get("status") != "active":
        return []
    known = _view(state)["messages"]
    told = {key: item.get("receipt", {}).get("state") for key, item in known.items()}
    return [(known[key], run) for key, run in state.get("remote", {}).get("runs", {}).items()
            if key in known and told[key] in (None, "queued") and _said(run) not in (None, told[key])]


def _tell(store, state):
    """Queue those receipts. Also after an interruption, or once the exchange works again."""
    rows = _untold(state)
    if rows:
        data = state["devices"]
        seed = _seed(store, data)
        for item, run in rows:
            _queue(state, data, seed, "remote-receipt", path(item["group"], "receipts", item["id"]),
                   dict(group=item["group"], to=item["from"], message=item["id"], state=_said(run),
                        code=run.get("code", "")))


def _followed(store, state, now):
    """{message: (its run's state, what has changed of the run)}: a start that was cut off, and what became of those left
    for an open session. One taken back from it (_take_back: never once a session has it) is begun anew elsewhere."""
    moved = {}
    for key, run in state.get("remote", {}).get("runs", {}).items():
        age, change = now - run["at"], None
        if run["state"] == "starting" and age > STARTING:
            change = dict(state="unsure")
        elif run["state"] == "handed":
            where = handoff.delivery_state(store, run["delivery"])
            limit = {"waiting": UNHEARD, "busy": STUCK}.get(where)
            if limit and age > limit and _take_back(store, run):
                where = "withdrawn"
            if where == "withdrawn":
                change = dict(state="again", tried=[*run.get("tried", ()), run["session"]])
            elif where in ("taken", None):   # None: not known any more, so it may have been taken
                change = dict(state="taken" if where else "unsure")
            elif where == "busy" and age > BUSY and not run.get("queued"):
                change = dict(queued=True)
        if change:
            moved[key] = run["state"], change
    return moved


def run_due(config, store, *, opener=None, now=None):
    """Hand what is due to an AI. Each message is recorded as begun before anything is opened, so whatever happens in
    between it is never begun twice; one that was cut off is told of, not tried again. Returns whether anything
    changed here."""
    now = time.time() if now is None else now
    state = store.read()
    moved = _followed(store, state, now)
    changed = bool(moved or _untold(state))
    if changed:
        with store.edit() as live:
            for key, (before, change) in moved.items():
                run = live["remote"]["runs"][key]
                if run["state"] == before:
                    run.update(change)
            _tell(store, live)
        state = store.read()
    for item in due(state):
        with store.edit() as live:
            # Again under the lock: another process of this installation may have begun it, or the user paused.
            if all(m["id"] != item["id"] for m in due(live)):
                continue
            local = _local(live)
            before = local["runs"].get(item["id"], {})
            local["runs"][item["id"]] = dict({key: before[key] for key in ("tried", "queued") if key in before},
                                             state="starting", at=now, group=item["group"])
            binding = dict(local["bindings"][item["group"]], tried=before.get("tried", []))
        changed = True
        try:
            result = (opener or _open)(config, store, item, binding)
        except (OSError, ValueError, RuntimeError):
            result = dict(state="failed", code="open_failed")
        with store.edit() as live:
            _local(live)["runs"][item["id"]].update(result)
            _tell(store, live)
    return changed


def note(store, item):
    """The file an AI is opened with: the user's own words, and how to send the answer back."""
    state = store.read()
    lang = i18n.current(store.data)
    names = {m["id"]: m["name"] for m in state["devices"]["members"]}
    group = _view(state)["groups"][item["group"]]
    # Beside the device messages' files, by the same rule for names: handoff.sweep clears them.
    target = store.handoff_dir(state["devices"]["repo"]["key"]) / (item["id"][:24] + ".md")
    handoff._check_path(target, store.data)
    reply = target.with_suffix(".reply.md")
    text = "\n\n".join([
        i18n.t("remote_note", lang, device=names[item["from"]], group=group["name"]),
        item["body"],
        i18n.t("remote_note_answer", lang, file=reply),
        "    " + handoff._invocation("remote-answer", item["id"], "--file", str(reply), runtime=True)])
    write_text_atomic(target, text + "\n")
    return target


def _target(config, store, binding):
    """(the command-line AI that can start by itself on this computer, its arguments): the one the user hands off to
    when it is one of these, else the first there is, or None."""
    available = [t for t in handoff.available_targets(config) if t.endswith("-cli")]
    default = handoff.targets(config, store.data, available=available).get("default")
    target = default if default in available else available[0] if available else None
    asked = binding["permissions"] and target == "claude-cli"
    return target, ["--permission-mode", binding["permissions"]] if asked else []


def _open(config, store, item, binding):
    """Give a message to a session open in the group's folder (the one chosen for it, else the default; none it was
    taken back from), else to a new one. Returns what its run says now."""
    try:
        folder = _folder(binding["folder"], store.data)
    except (OSError, ValueError):
        return dict(state="failed", code="no_folder")
    rows = [row for row in _there(store, folder) if row["id"] not in binding["tried"]]
    if rows:
        row = next((row for row in rows if row["id"] == binding.get("session")), rows[0])
        pushed = handoff.push_to_session(store, folder, note(store, item), session=row["id"],
                                         lang=i18n.current(store.data), origin="remote")
        if pushed:
            return dict(state="handed", delivery=pushed["delivery"], session=row["id"])
    target, extra = _target(config, store, binding)
    if target is None:
        return dict(state="failed", code="no_ai")
    result = handoff.open_handoff(dict(kind="devices"), note(store, item), target, config=config, data=store.data,
                                  workspace=folder, available=[target], arguments=extra)
    return dict(state="started") if result["outcome"] == "started" else dict(state="failed", code="open_failed")
