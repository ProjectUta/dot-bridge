"""Remote groups: one project each, shared by one user's own computers through their one device repository.

Every computer of a group sees everything said in it. A message goes to the targets it names: a computer, that is the AI
there in the folder it chose for the group (a Claude Code session open there, handoff.push_to_session, else a new one),
or one session there. One that names none is a note, and starts nothing. What stands for the user is the device's
signature: only a device on the signed list (device_protocol.Roster) can write one, and nothing else is asked. An AI
session can write one too, to give another a piece of work (by); how many is limited until the user speaks again. A
message that waits at one target can be given to another instead (order "move"). Where it is then follows from the
user's orders and the list of computers, never from which receipt another computer has seen first (_course): the other
begins once the computer it waited at says in its receipt that it has let go of it, or is off the list and never said
that it had begun. The files are beside .bridge/, not in it: a version that does not know them never lists them, and
goes on exchanging device messages (inside .bridge/ it would stop, device_repo.snapshot).

    .remote/groups/<group>/group.json                          its name, signed by the device that made it
    .remote/groups/<group>/members/<device>.json               whether that device takes its messages, signed by it
    .remote/groups/<group>/letters/<device>-<n>.json           a message, or the answer to one
    .remote/groups/<group>/receipts/<message>-<device>.json    what became of a message at that device's targets
    .remote/groups/<group>/orders/<device>-<n>.json            what the user wants done with one that still waits

The folder of a group is only ever kept on this computer (state["remote"]["bindings"]).
"""
import contextlib
import heapq
import json
import os
import re
import secrets
import time
from dataclasses import replace
from pathlib import Path

from . import (device_protocol as p, device_repo as remote, handoff, hooks, i18n, locations, outbox, send as letters,
               session_ask, session_inbox)
from .state import write_text_atomic

TOP = ".remote"
ROOT = TOP + "/groups"
BAD = "已忽略无法验证的远程群组数据"
STALE = "远程群组已变化，请重新同步"
GONE = "这个远程群组不在了，或那台电脑没有加入"
MEMBER_STATES = ("on", "paused", "left")
# What a receipt says of a message at one of its targets: it waits for a session that is at work, or for one that is
# closed (the two that a later receipt replaces); an AI session was opened with it, a running one took it, the user
# took it back, it may have been started (Dot Bridge stopped in between: never tried again), or it could not be.
# moved: another target has it now (the receipt's code, with when its computer had joined).
RECEIPT_STATES = ("queued", "closed", "started", "taken", "withdrawn", "moved", "unsure", "failed")
WAITING = ("queued", "closed")
# Why it could not be (gone: the place the user gave it to is not there any more), or why it waits for a session that
# is there: its folder's hooks are off, or it may do anything without a question, and only the user's own words go
# there (session_inbox.unasked).
CODES = ("", "no_ai", "no_folder", "open_failed", "left", "gone", "no_hook", "unasked")
LETTER = {"group", "from", "to", "at", "seq", "body", "sig"}
# answers: the message this is the answer to. by: the AI session that wrote it ({"id": its key or "", "title"}); none,
# the user did. ai: how much work AI sessions had given each other in the group when the user wrote this (_given).
# joined: {device: when it had joined}, of every computer it is for: one that has left since, and joined again, does
# not begin it in the folder chosen then.
LETTER_MORE = {"answers", "by", "ai", "joined"}
TARGET = re.compile(r"([0-9a-f]{32})(?:/([0-9a-f]{24}))?")   # a device; or a session there, by its key
TARGETS = 20
# Of a message that waits at one target: take it back, give it to another target, or have a new session take it.
# "continue" is of the group: the AI sessions may give each other work again.
ORDERS = ("withdraw", "move", "open", "continue")
BEGUN = "那边已经开始做了，没有改"
AI_LIMIT = 30   # pieces of work AI sessions give each other before the user speaks again
AI_STOP = "AI 之间互相派的活已满 30 件，先停在这里，等用户说话"
PURPOSES = {None: "remote-group", "members": "remote-member", "letters": "remote-letter",
            "receipts": "remote-receipt", "orders": "remote-order"}   # what each kind of file is signed as
FILE = re.compile(r"([0-9a-f]{32})/(?:group\.json|(members|letters|receipts|orders)/([0-9a-f-]+)\.json)")
SMALL = 8192
STARTING = 120   # seconds a start may take before it counts as one that was interrupted
# Seconds until a session that was opened and has not been heard of counts as silent (one took 27 on a computer at its
# limit), and for how long it does.
SILENT, SILENT_FOR = 180, 86400
# How far ahead of this computer's clock another's may be, in seconds, for what is written here still to be dated after
# what came from there (after). An hour, by a clock set by hand to the wrong season, still is.
AHEAD = 7200
# A message left for an open session, in seconds: taken back from one that did not hear the bell, unless it is for that
# very session; the sender is told that it waits. One that is at work is waited for as long as it takes.
UNHEARD, BUSY = 60, 15
# Claude Code gives up on what it asks before deleting a critical path after two minutes: too soon for someone who is at
# another computer (session_ask).
NO_TIME_LIMIT = {"CLAUDE_CODE_DISABLE_DANGEROUS_RM_TIMEOUT": "1"}
PERMISSIONS = ("", "acceptEdits", "auto", "bypassPermissions")   # Claude Code's --permission-mode; "": as the user has it set


def path(group, *parts):
    return "/".join((ROOT, group, *parts)) + ".json"


def owns(name):
    """Whether device_repo.publish may write this path beside .bridge/: for a remote group, or a computer that is being
    connected."""
    return remote.owns(name) or name.startswith(ROOT + "/") and FILE.fullmatch(name.removeprefix(ROOT + "/")) is not None


def _signed(members, purpose, row, fields, group):
    p.require(set(row) == fields and row["group"] == group)
    p.timestamp(row["at"])
    p.verify(members[row["from"]], purpose, row)


def device_of(target):
    return target[:32]


def session_of(target):
    """The key of the session a target names, "" when it is the computer."""
    return target[33:]


def quoted(name):
    """A name as one word of data in a text for an AI: whoever chose it, it is no instruction."""
    return json.dumps(name, ensure_ascii=False).replace("`", "'")


def _number(value, least=0):
    p.require(type(value) is int and least <= value < 2**53)


def _targets(value, known):
    p.require(isinstance(value, list) and len(value) <= TARGETS)
    for index, target in enumerate(value):
        match = TARGET.fullmatch(target) if isinstance(target, str) else None
        p.require(match and match[1] in known and target not in value[:index])


def _letter(row, group, members, known):
    p.require(LETTER <= set(row) <= LETTER | LETTER_MORE and row["group"] == group)
    _number(row["seq"], 1)
    _targets(row["to"], known)
    p.require(isinstance(row["body"], str) and row["body"].strip() and "\x00" not in row["body"])
    if "answers" in row:   # it goes to the session that asked, and opens none
        p.require(isinstance(row["answers"], str) and p.HASH.fullmatch(row["answers"]))
        p.require(all(map(session_of, row["to"])))
    else:
        joined = row.get("joined", {})
        p.require(isinstance(joined, dict) and joined.keys() == set(map(device_of, row["to"])))
        for at in joined.values():
            p.timestamp(at)
    if "ai" in row:
        p.require("by" not in row)
        _number(row["ai"])
    if "by" in row:
        by = row["by"]
        p.require(isinstance(by, dict) and set(by) == {"id", "title"} and isinstance(by["title"], str))
        p.require(isinstance(by["id"], str) and (by["id"] == "" or session_inbox.SESSION.fullmatch(by["id"])))
        p.require(len(by["title"]) <= 80 and (by["title"] == "" or by["title"].isprintable()))
    p.timestamp(row["at"])
    p.verify(members[row["from"]], "remote-letter", row)


def targets(item):
    """Everywhere a message may ever be: the targets it names, and those anybody has it go on to. Which of them have it
    is _course's to say."""
    rows = list(item["to"])
    for target in rows:   # it grows
        said = item["receipts"].get(target, {})
        on = [order["to"] for order in item["orders"] if order["target"] == target and order["do"] == "move"]
        if said.get("state") == "moved":
            on.append(said["code"])
        rows += [to for to in dict.fromkeys(on) if to not in rows]
    return rows


def _course(view, item):
    """{target: row} for every place a message has come to, those it names first. Only the user's orders, the list of
    computers and what each target says of itself count, so that every computer finds the same, whichever receipt came
    first or never will.

    state, code: what its receipt says; None, nothing yet. gone: its computer is off the list. joined: when that
    computer had joined the group it is for. back: the user took it back, here or on its way here. open: they want a new
    session there to take it. to: where they want it to go from here ({"to", "joined"}; None, nowhere). went: it is
    there now. lost: nobody is going to begin it, whoever comes."""
    rows, ahead = {}, [(target, item.get("joined", {}).get(device_of(target)), False) for target in item["to"]]
    for target, joined, back in ahead:   # it grows
        if target in rows:
            continue
        said = item["receipts"].get(target, dict(state=None, code=""))
        state, code, gone = said["state"], said["code"], device_of(target) not in view["listed"]
        # The order of a computer since removed counts where it has been followed, no more.
        orders = [order for order in item["orders"] if order["target"] == target
                  and (order["from"] in view["listed"] or order.get("to") in item["receipts"])]
        moves = sorted((order for order in orders if order["do"] == "move"),
                       key=lambda order: (order["at"], order["from"], order["seq"]))
        if state == "moved" and gone and code not in (*item["receipts"], *(order["to"] for order in moves)):
            state, code = None, ""   # nor does its word, for a place the user never named
        back = back or any(order["do"] == "withdraw" for order in orders)
        waits, to = state in (None, "failed", *WAITING), None
        if state == "moved":
            to = dict(to=code, joined=said["joined"])
        elif moves:   # one there is, or was when it began; that computer itself does not hand it to one that is not
            to = next((order for order in moves if order["to"] in item["receipts"]
                       or _is_in(view, item, order["to"], order["joined"])), moves[-1] if gone else None)
        if gone and back and waits and to is None:
            state, code, waits = "withdrawn", "", False
        went = state == "moved" or gone and waits and to is not None
        nowhere = bool(moves) and to is None
        there = code not in ("left", "gone") if state == "failed" else _is_in(view, item, target, joined)
        rows[target] = dict(
            state=state, code=code, gone=gone, joined=joined, back=back, to=to, went=went, nowhere=nowhere,
            open=any(order["do"] == "open" for order in orders),
            lost="answers" not in item and waits and not back and to is None and (nowhere or not there))
        if went:
            ahead.append((to["to"], to["joined"], back))
    return rows


def _is_in(view, item, target, joined):
    """Whether a target's computer is in the group as it was when the user had the message go there."""
    member = view["groups"][item["group"]]["members"].get(device_of(target))
    return member is not None and member["state"] != "left" and member["joined"] == joined


def collect(config, repo, snap, before=None):
    """What the repository says of the remote groups at this commit: {"groups", "messages"}; only what a device of the
    list signed. Anything else there is left out and noticed, one file at a time. before: what it said when this
    computer last looked. A group a device since removed had made is as it was then (stray, until one of the list signs
    it anew: _adopt), as that device can still sign and may still write there. One this computer has never seen, as
    after a reset, is left out without a word, but for what nobody of the list has signed in it."""
    result = dict(groups={}, messages={})
    if snap.status != "active":
        return result
    names = {}
    for directory, leaf, entry in [(directory, leaf, entry) for directory, entries in snap.directories.items()
                                   if directory == TOP or directory.startswith(TOP + "/")
                                   for leaf, entry in entries.items() if entry[0] != b"040000"]:
        whole = directory + "/" + leaf
        if remote.owns(whole):
            continue   # of a computer that is being connected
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
    known, unknown, former = (before or {}).get("groups", {}), set(), set()
    # A group's own file first, then who is in it, then the messages, then what became of them.
    order = {None: 0, "members": 1, "letters": 2, "receipts": 3, "orders": 4}
    for (directory, leaf), (match, entry) in sorted(names.items(), key=lambda row: (order[row[1][0][2]], row[0])):
        gid, kind, name = match[1], match[2], match[3]
        try:
            raw = blobs[entry[2]]
            if kind is None:
                try:
                    row = p.parse(raw)
                    _made(keys, row, gid)
                    result["groups"][gid] = dict(id=gid, name=row["name"], at=row["at"], by=row["from"], members={}, ai=0)
                except (ValueError, KeyError, TypeError):
                    unknown.add(gid)
                    if gid in known:
                        result["groups"][gid] = dict(known[gid], members={}, ai=0, stray=True)
                    elif _former(snap.roster, kind, p.parse(raw), gid):
                        former.add(gid)
                    else:
                        raise
                continue
            if gid in former:
                row = p.parse(raw)
                if row["from"] in keys:
                    p.require(row["group"] == gid)
                    p.verify(keys[row["from"]], PURPOSES[kind], row)
                else:
                    p.require(_former(snap.roster, kind, row, gid))
                continue
            if gid not in result["groups"] and gid in unknown:
                continue   # noticed once
            row = p.parse(raw)
            group = result["groups"][gid]
            if kind == "members":
                p.require(row.get("from") == name and row.get("state") in MEMBER_STATES)
                _signed(snap.roster.known, "remote-member", row, {"group", "from", "at", "state", "joined", "sig"}, gid)
                p.timestamp(row["joined"])
                if name not in keys:
                    continue   # removed from the list: it is in no group any more, and nothing is wrong
                group["members"][name] = dict(state=row["state"], at=row["at"], joined=row["joined"])
                continue
            # A device since removed says nothing any more, but for what became of a message at it, and which orders
            # of its were followed (_course).
            p.require(row.get("from") in snap.roster.known)
            if row["from"] not in keys and (kind == "letters" or row.get("do") == "continue"):
                p.verify(snap.roster.known[row["from"]], PURPOSES[kind], row)
                continue
            if kind == "letters":
                p.require(name == f'{row["from"]}-{row["seq"]}')
                _letter(row, gid, keys, snap.roster.known)
                member = group["members"][row["from"]]   # one that has never joined has nothing to say in it
                p.require("answers" in row or member["state"] != "left" or row["at"] <= member["at"])
                _add(result, p.digest(raw), row)
            elif kind == "receipts":
                p.require(name == f'{row["message"]}-{row["from"]}' and isinstance(row["states"], dict))
                _signed(snap.roster.known, "remote-receipt", row,
                        {"group", "from", "at", "message", "states", "sig"}, gid)
                item = result["messages"].get(row["message"])
                if item is None:
                    continue   # a message of a device since removed
                p.require(gid == item["group"])
                for target, said in row["states"].items():
                    p.require(device_of(target) == row["from"] and isinstance(said, list) and said[0] in RECEIPT_STATES)
                    if said[0] == "moved":
                        _, to, joined = said
                        _targets([to], snap.roster.known)
                        p.timestamp(joined)
                    else:
                        _, code = said
                        p.require(code in CODES)
                _add(result, None, row)
            else:
                p.require(name == f'{row["from"]}-{row["seq"]}' and row["do"] in ORDERS)
                _signed(snap.roster.known, "remote-order", row, {"group", "from", "at", "seq", "do", "sig"} | {
                    "continue": {"ai"}, "move": {"message", "target", "to", "joined"}}.get(
                        row["do"], {"message", "target"}), gid)
                if row["do"] == "continue":
                    _number(row["ai"])
                elif row["message"] not in result["messages"]:
                    continue
                else:
                    p.require(gid == result["messages"][row["message"]]["group"])
                    _targets([row["target"]], snap.roster.known)
                    if row["do"] == "move":
                        _targets([row["to"]], snap.roster.known)
                        p.timestamp(row["joined"])
                _add(result, None, row)
        except (ValueError, KeyError, TypeError):
            snap.notice(BAD, directory, leaf)
    return result


def _former(roster, kind, row, gid):
    return row["group"] == gid and roster.former(PURPOSES[kind], row)


def _made(keys, row, gid):
    _signed(keys, "remote-group", row, {"group", "name", "from", "at", "sig"}, gid)
    p.name_check(row["name"])


def _add(result, key, row):
    """One letter, receipt or order into {"groups", "messages"}: verified, or this computer's own that still waits."""
    if "ai" in row:
        group = result["groups"][row["group"]]
        group["ai"] = max(group["ai"], row["ai"])
    if "body" in row:
        result["messages"][key] = dict({k: v for k, v in row.items() if k != "sig"}, id=key, receipts={}, orders=[])
    elif "states" in row:
        result["messages"][row["message"]]["receipts"].update(
            {target: dict(zip(("state", "code", "joined"), said), at=row["at"])
             for target, said in row["states"].items()})
    elif "target" in row:
        result["messages"][row["message"]]["orders"].append(
            {key: row[key] for key in ("do", "target", "to", "joined", "at", "from", "seq") if key in row})


def _wish(row):
    """What the user wants to become of a message that is not begun at this target (its _course), None: nothing. Taken
    back is taken back, whatever else they said."""
    if row["back"]:
        return dict(state="withdrawn", code="")
    if row["to"]:
        return dict(state="moved", code=row["to"]["to"], joined=row["to"]["joined"])
    return dict(state="failed", code="gone") if row["nowhere"] else None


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


def _queue(state, data, seed, purpose, name, row, at=None):
    """One signed file into the outbox, to go out with the next sync (device_mail.deliver). at: its date, now."""
    envelope = p.sign(seed, purpose, dict(row, **{"from": data["repo"]["me"], "at": at or p.now()}))
    task = outbox._task(data["repo"], "device", name, data["pin"], envelope=envelope)
    # A device's own state of a group is one file it writes again: only the last one counts.
    for key, other in list(state["outbox"].items()):
        if other["kind"] == "device" and other["filename"] == name:
            del state["outbox"][key]
    state["outbox"][task["id"]] = task
    return task["id"]


def _folder(folder, data):
    return str(handoff.check_device_folder(folder, data))


def create(store, name, folder, *, permissions="", share=True):
    """A new group, with this computer in it. folder stays on this computer."""
    p.name_check(name)
    p.require(permissions in PERMISSIONS and type(share) is bool)
    folder = _folder(folder, store.data)
    with store.edit() as state:
        data = _active(state)
        groups = _view(state)["groups"]
        p.require(all(g["name"].casefold() != name.casefold() for g in groups.values()), "已有同名的远程群组")
        seed = _seed(store, data)
        gid = secrets.token_hex(16)
        _queue(state, data, seed, "remote-group", path(gid, "group"), dict(group=gid, name=name))
        _join(state, store, seed, gid, folder, permissions, share)
    return dict(ok=True, group=gid)


def _join(state, store, seed, gid, folder, permissions, share, session=""):
    """since: from when on what is said in the folder's sessions may be shown (remote_live). was: _hook."""
    data, local, before = state["devices"], _local(state), _binding(state, gid)
    binding = dict(folder=folder, permissions=permissions, share=share, session=session, me=data["repo"]["me"],
                   since=p.now())
    if before is None:
        binding["joined"] = p.now()
        last = _view(state)["groups"].get(gid, {}).get("members", {}).get(binding["me"], {}).get("joined")
        while last and binding["joined"] <= last:   # never the same twice, whatever the clock says
            binding["joined"] = _iso(p.timestamp(last) + 1)
    else:
        binding.update({key: before[key] for key in ("paused", "joined") if key in before})
        if before["folder"] != folder:
            binding["session"] = ""   # that session is in the folder before
        else:
            binding.update({key: before[key] for key in ("was", "since") if key in before
                            and (key != "since" or before.get("share", True))})
        if (folder, permissions) != (before["folder"], before["permissions"]):
            _recall(state, store, gid)
            session_ask.stop_passing(store.data, before["folder"])
    local["bindings"][gid] = binding
    _member(state, seed, gid, "paused" if binding.get("paused") else "on", binding["joined"])


def _member(state, seed, gid, said, joined):
    data = state["devices"]
    me = data["repo"]["me"]
    # Not before what it has written there itself, or that would count as written after it left (collect).
    at = max([p.now(), *(m["at"] for m in _view(state)["messages"].values() if (m["group"], m["from"]) == (gid, me))])
    _queue(state, data, seed, "remote-member", path(gid, "members", me), dict(group=gid, state=said, joined=joined), at)


def _iso(at):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))


def _take_back(store, run):
    """Take a message left for an open session back, before it has it. Returns whether that was in time."""
    return run["state"] == "handed" and session_inbox.withdraw(store.data, run["delivery"])


def _recall(state, store, gid=None):
    """What the sessions open here (in one group's folder) have not taken yet waits again."""
    for run in _local(state)["runs"].values():
        if gid in (None, run["group"]) and _take_back(store, run):
            run["state"] = "again"


def _mine(item, me):
    return [target for target in targets(item) if device_of(target) == me]


def _meant(state, item, joined):
    """Whether a message is for this computer as it is in the group now: it has not left, and joined again, since. What
    was sent before that is not begun in the folder chosen then."""
    binding = _binding(state, item["group"])
    return binding is not None and ("answers" in item or joined == binding["joined"])


def _run_key(message, target):
    return message + "/" + target


def _run(item, target):
    return dict(message=item["id"], target=target, group=item["group"], at=time.time())


def _to_begin(item, target, runs):
    """Whether this message has not been begun at this target of this computer, or was taken back from a session that
    had not."""
    run = runs.get(_run_key(item["id"], target))
    return run["state"] == "again" if run else target not in item["receipts"]


def join(store, gid, folder, *, permissions="", session="", share=True):
    """This computer takes the group's messages in folder from now on; again: another folder. session: the open one
    they go to (sessions) while it is open; "", the one spoken in last. share: what is said in the folder's sessions
    is shown in the group (remote_live)."""
    p.require(permissions in PERMISSIONS and type(share) is bool)
    p.require(not session or session_inbox.SESSION.fullmatch(session))
    folder = _folder(folder, store.data)
    with store.edit() as state:
        data = _active(state)
        p.require(gid in _view(state)["groups"], GONE)
        _join(state, store, _seed(store, data), gid, folder, permissions, share, session)
    return dict(ok=True, group=gid)


def _root(store):
    return locations.root_of_data(store.data).resolve()


def _login(state):
    return state["devices"]["repo"]["key"].split("/")[0]


def _hook(config, store, gid):
    """Claude Code sessions opened in the group's folder from now on can take its messages (the hooks swall.hooks
    writes; the dialog says so). Where that cannot be, each message opens a new session. How the folder of a chat group
    was before is kept for leaving (was): "" is a folder nothing else here was for."""
    state = store.read()
    binding, root = _binding(state, gid), _root(store)
    folder = Path(binding["folder"])
    if not any(target.startswith("claude") for target in handoff.available_targets(config)):
        return
    if "was" not in binding:
        others = [other["was"] for other in state["remote"]["bindings"].values()
                  if other["folder"] == binding["folder"] and "was" in other]
        was = others[0] if others else "" if not any(
            "path" in row for row in hooks.kept_by(root, config, folder)) else (   # a chat group's entry
            "all" if hooks.takes_handoffs(root, folder) else "report" if hooks.active(root, folder) else "off")
        with store.edit() as live:
            if _binding(live, gid) is not None:
                _binding(live, gid)["was"] = was
    if hooks.takes_handoffs(root, folder):
        return
    with contextlib.suppress(OSError, ValueError):
        hooks.install(root, folder, _login(state), running=True, keep_me=True)


def _unhook(config, store, binding):
    """What was written into a folder the group no longer works in is taken back: the folder of a chat group is as it
    was before, any other has nothing of this program's in it."""
    root, folder = _root(store), Path(binding["folder"])
    state = store.read()
    if any(other["folder"] == binding["folder"] for other in state["remote"]["bindings"].values()):
        return   # another remote group is there, and knows how it was
    was = binding.get("was", "")
    login = _login(state) if state.get("devices") else ""
    with contextlib.suppress(OSError, ValueError), contextlib.ExitStack() as undo:
        gone = hooks.take_back(root, folder, login, undo, config=config, leaving=None if was == "off" else {})
        if not gone and was == "report":
            hooks.drop_running(root, folder, undo)
            gone = True
        undo.pop_all()
        if gone:
            handoff.withdraw_folder(store, folder)


def _put_out(config, store, state):
    """This computer was taken off the list, or connected anew as another device: it is in none of the groups it was in
    before, and nothing of them stays here. Whether there was any."""
    data = state.get("devices", {})
    me = None if data.get("status") in ("removed", "reset") else data.get("repo", {}).get("me")
    over = {gid: row for gid, row in state.get("remote", {}).get("bindings", {}).items() if row["me"] != me}
    if not over:
        return False
    with store.edit() as live:
        for gid in over:
            _recall(live, store, gid)
            live["remote"]["bindings"].pop(gid, None)
        live["remote"].pop("asks", None)
    for row in over.values():
        session_ask.stop_passing(store.data, row["folder"])
        _unhook(config, store, row)
    return True


def _there(store, folder):
    """The sessions open in a group's folder that a message can go to, the default first. Only those that wake up by
    themselves: nobody is at this computer to speak to another."""
    taking = hooks.takes_handoffs(_root(store), folder)
    return [row for row in handoff.open_sessions(store, folder, taking=taking) if row["open"] and row["can_wake"]]


def sessions(config, store, gid):
    """For the dialog that makes, joins or sets a group (one this computer is in: gid): whether open sessions can take
    its messages, those there are, and the one chosen; and what the AI on this computer can do in it. open: sessions of
    Claude Code opened here take part, in its desktop app too (_hook). ai: what starts one anew for a message, "claude",
    "other" (names: which) or "none"."""
    binding, lang = _binding(store.read(), gid), i18n.current(store.data)
    there = handoff.available_targets(config, fresh=False)
    able = [target for target in there if target.endswith("-cli")]
    row = dict(ok=True, taking=False, sessions=[], chosen="", open=any(target.startswith("claude") for target in there),
               ai="claude" if "claude-cli" in able else "other" if able else "none",
               names=[handoff.target_label(target, lang) for target in able])
    if binding is None:
        return row
    rows, chosen = _there(store, binding["folder"]), binding.get("session", "")
    return dict(row, taking=hooks.takes_handoffs(_root(store), binding["folder"]), sessions=rows,
                chosen=chosen if any(row["id"] == chosen for row in rows) else "")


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
    """The AI in the group's folder with nothing to do, for what it asks the first time, while the user is here. One that
    is allowed everything is marked as one opened for a message is (session_inbox.unasked): no letter goes there."""
    state = store.read()
    binding = _binding(state, gid) if _active(state) else None
    p.require(binding is not None, GONE)
    folder = _folder(binding["folder"], store.data)
    target, extra = _target(config, store, binding)
    p.require(target is not None, "这台电脑上没有能直接启动的 AI 命令行工具")
    script = store.handoff_dir(state["devices"]["repo"]["key"]) / (gid[:24] + ".command")
    script.parent.mkdir(parents=True, exist_ok=True)
    env = {session_ask.OPENED: "once:" + gid[:24]} if "bypassPermissions" in extra else None
    handoff._launch_cli(handoff.backends.command_prefix(config, target.removesuffix("-cli")) + extra, folder, script, env)
    return dict(ok=True, group=gid)


def set_state(store, gid, wanted):
    """Pause, resume or leave a group on this computer."""
    p.require(wanted in MEMBER_STATES)
    with store.edit() as state:
        data = _active(state)
        local = _local(state)
        p.require(_binding(state, gid) is not None, GONE)
        binding = _binding(state, gid)
        if wanted == "left":
            _recall(state, store, gid)
            del local["bindings"][gid]
        else:
            if binding.get("paused") and wanted == "on":
                binding["since"] = p.now()   # what was said meanwhile stays here
            binding["paused"] = wanted == "paused"
            if wanted == "paused":
                _recall(state, store, gid)
        if wanted != "on":
            session_ask.stop_passing(store.data, binding["folder"])
        _member(state, _seed(store, data), gid, wanted, binding["joined"])
    return dict(ok=True, group=gid)


def pause_all(store, paused):
    """Nothing is started on this computer while it is on. Messages wait; the other computers are not told."""
    p.require(type(paused) is bool)
    with store.edit() as state:
        local = _local(state)
        if local.get("paused") and not paused:
            for binding in local["bindings"].values():
                binding["since"] = p.now()
        local["paused"] = paused
        if paused:
            _recall(state, store)
            session_ask.stop_passing(store.data)
    return dict(ok=True, paused=paused)


def _seen(state):
    """The groups as last verified, and which computers are on the list."""
    data = state.get("devices", {})
    seen = data.get("remote") or {}
    return dict(groups=seen.get("groups", {}), messages=seen.get("messages", {}),
                listed={member["id"] for member in data.get("members", ())})


def _view(state):
    """The same, with what this computer has queued over it. A receipt that was refused for good has not been said."""
    repo, seen = state.get("devices", {}).get("repo", {}), _seen(state)
    groups = {gid: dict(g, members=dict(g["members"])) for gid, g in seen["groups"].items()}
    messages = {key: dict(m, receipts=dict(m["receipts"]), orders=list(m["orders"]))
                for key, m in seen["messages"].items()}
    result = dict(seen, groups=groups, messages=messages)
    for task in state["outbox"].values():
        row = task.get("envelope") or {}
        if (task["kind"] != "device" or "group" not in row or task["identity"] != outbox._identity(repo)
                or "states" in row and task["status"] == "failed"):
            continue
        if "name" in row:
            groups.setdefault(row["group"], dict(id=row["group"], name=row["name"], at=row["at"], by=row["from"],
                                                 members={}, ai=0))
        elif row["group"] not in groups or row.get("message", "") and row["message"] not in messages:
            continue
        elif "state" in row:
            groups[row["group"]]["members"][row["from"]] = dict(state=row["state"], at=row["at"], joined=row["joined"])
        else:
            key = p.digest(p.canonical(row))
            _add(result, key, row)
            if "body" in row:
                messages[key].update(delivery=task["status"], job=task["id"])
    return result


def in_order(messages):
    """Messages, the first one first, the same on every computer that has them: by their dates (after); but what a
    computer wrote itself goes as it numbered it, and an answer after what it answers, whatever their dates say. An
    older version dates by its clock alone, and a clock may be set back."""
    rows = {}
    for m in messages:
        rows.setdefault(m["id"], m)
    key = {id: (m["at"], m["seq"], m["from"], id) for id, m in rows.items()}
    last, before, after = {}, {}, {}
    for id, m in sorted(rows.items(), key=lambda row: row[1]["seq"]):
        before[id] = {last.get(m["from"]), m.get("answers")} & rows.keys()
        last[m["from"]] = id
        for first in before[id]:
            after.setdefault(first, []).append(id)
    result, ready = [], [key[id] for id in rows if not before[id]]
    heapq.heapify(ready)
    while ready:
        id = heapq.heappop(ready)[-1]
        result.append(rows.pop(id))
        for later in after.get(id, ()):
            before[later].discard(id)
            if not before[later]:
                heapq.heappush(ready, key[later])
    return result + sorted(rows.values(), key=lambda m: key[m["id"]])   # nothing, unless one answers what came later


def after(messages, me):
    """The date of a message written here now, after these: a second after the last that others wrote, as far as this
    computer knows, so that it comes after them everywhere, though they wrote in the same second or their clocks are
    ahead. A clock that is ahead by more than AHEAD is wrong, and not followed: until that time comes, what is from
    there stays below what is written here, but for the answers to it (in_order)."""
    now = p.now()
    far = _iso(p.timestamp(now) + AHEAD)
    seen = [m for m in messages if m["at"] <= far]
    mine, others = (max((m["at"] for m in seen if (m["from"] == me) is here), default="") for here in (True, False))
    return max(now, mine, others and _iso(p.timestamp(others) + 1))


def _given(messages, gid):
    """How many pieces of work AI sessions have given each other in the group, ever."""
    return sum(len(m["to"]) for m in messages.values() if m["group"] == gid and "by" in m and "answers" not in m)


def _stopped(view, gid):
    return _given(view["messages"], gid) - view["groups"][gid]["ai"] >= AI_LIMIT


def _news(view, item, me, read):
    """What the user has not seen yet of this message, each by an ID: the answer to one written on this computer, or
    that one written here was not begun somewhere. What becomes of it there later is new again."""
    news = []
    if "answers" in item:
        asked = view["messages"].get(item["answers"])
        if asked is not None and asked["from"] == me and "by" not in asked:
            news = [item["id"]]
    elif item["from"] == me:
        for target, row in _course(view, item).items():
            if row["lost"] or row["state"] in ("failed", "unsure") and not (row["back"] or row["to"]) or (
                    row["state"] == "closed" and not (row["back"] or row["to"] or row["open"])):
                news.append("/".join((item["id"], target, "lost" if row["lost"] else row["state"] + row["code"])))
    return [key for key in news if key not in read]


def news(state):
    """The IDs of what the user has not seen yet, and of what waits for their answer, seen or not, for the tray
    (state.device_waiting; seen, it does not blink: state.quiet_keys). Nothing of a group this computer has left: it
    cannot be opened here."""
    me, read, view = state["devices"]["repo"]["me"], state.get("remote", {}).get("read", []), _seen(state)
    return [key for item in view["messages"].values() if _binding(state, item["group"])
            for key in _news(view, item, me, read)] + list(state.get("remote", {}).get("asks", {}))


def mark_read(store, gid):
    """The user has the group open."""
    state = store.read()
    data = _active(state)
    me, read = data["repo"]["me"], state.get("remote", {}).get("read", [])
    view = _view(state)
    new = [key for m in view["messages"].values() if m["group"] == gid for key in _news(view, m, me, read)]
    new += [key for key, of in state.get("remote", {}).get("asks", {}).items() if gid in of and key not in read]
    if new:
        with store.edit() as state:
            read = _local(state)["read"]
            read.extend(key for key in new if key not in read)
    return dict(ok=True, changed=bool(new))


def status(store):
    """Every group for the sidebar, the ones this computer is in first. One that every computer has left is no more."""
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
        inside = [id for id, member in group["members"].items() if id in names and member["state"] != "left"]
        if binding is None and not inside:
            continue
        mine = in_order(m for m in view["messages"].values() if m["group"] == gid)
        last = mine[-1] if mine else None
        rows.append(dict(
            id=gid, name=group["name"], joined=binding is not None, folder=binding and binding["folder"],
            permissions=binding["permissions"] if binding else "", paused=bool(binding and binding.get("paused")),
            share=binding is None or binding.get("share", True), session=binding.get("session", "") if binding else "",
            ai_stopped=_stopped(view, gid),
            devices=sorted((dict(id=id, name=names[id], local=id == me, state=group["members"][id]["state"])
                            for id in inside), key=lambda d: d["name"].casefold()),
            unread=sum(bool(_news(view, m, me, local.get("read", []))) for m in mine) if binding else 0,
            asks=sum(gid in of for of in local.get("asks", {}).values()),
            asks_new=any(gid in of and key not in local.get("read", []) for key, of in local.get("asks", {}).items()),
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
    names = {m["id"]: m["name"] for m in data["members"]}   # of those that have left the group too, not the list

    def there(m, target, row):
        return dict(id=target, device=device_of(target), session=session_of(target),
                    name=names.get(device_of(target), ""), state=row["state"], code=row["code"], lost=row["lost"],
                    order="withdraw" if row["back"] else "move" if row["to"] else "open" if row["open"] else None,
                    order_to=row["to"]["to"] if row["to"] else "",
                    run=runs.get(_run_key(m["id"], target), {}).get("state"))

    rows = [dict({k: v for k, v in m.items() if k not in ("receipts", "orders", "joined")},
                 mine=m["from"] == data["repo"]["me"], delivery=m.get("delivery", "published"),
                 from_name=names[m["from"]], to=[there(m, target, row) for target, row in _course(view, m).items()
                                                 if not (row["gone"] and row["went"])])
            for m in in_order(m for m in view["messages"].values() if m["group"] == gid) if m["from"] in names]
    return dict(ok=True, messages=rows)


def send(config, store, gid, to, body, *, answers=None, by=None):
    """A message to these targets of the group (TARGET); to none, a note everyone sees. answers: the message this is
    the answer to; it goes to the session that asked, and starts none. by: the AI session that writes it."""
    p.require(isinstance(body, str) and body.strip(), "请先写内容")
    with store.edit() as state:
        data = _active(state)
        me, view = data["repo"]["me"], _view(state)
        group = view["groups"].get(gid)
        p.require(group is not None and group["members"].get(me, {}).get("state") in ("on", "paused"), GONE)
        _targets(to, {m["id"] for m in data["members"]})
        # An answer goes back whether or not that computer still takes messages here.
        p.require(answers is not None or all(group["members"].get(device_of(target), {}).get("state")
                                             in ("on", "paused") for target in to), GONE)
        row = dict(group=gid, to=to, seq=data["seq"] + 1, body=body.replace("\r\n", "\n"))
        if answers is not None:
            row["answers"] = answers
        else:
            row["joined"] = {id: group["members"][id]["joined"] for id in set(map(device_of, to))}
        if by is None:
            row["ai"] = _given(view["messages"], gid)
        else:
            row["by"] = by
            if answers is None and to:
                p.require(me + "/" + by["id"] not in to, "不能给自己派活")
                p.require(not _stopped(view, gid), AI_STOP)
        at = after([m for m in view["messages"].values() if m["group"] == gid], me)
        example = dict(row, **{"from": me, "at": at}, sig="0" * 128)
        p.require(len(p.canonical(example)) <= config["max_letter_bytes"], "信件超过大小上限")
        name = path(gid, "letters", f'{me}-{row["seq"]}')
        job = _queue(state, data, _seed(store, data), "remote-letter", name, row, at)
        data["seq"] = row["seq"]
    return dict(ok=True, queued=True, job=job)


def order(store, gid, message, target, do, to=""):
    """The user's word on a message that waits at one target, wherever it was written; "continue", on the group. to:
    whom to give it to instead ("move"): the same message, whoever wrote it, so its answer goes where it would have."""
    p.require(do in ORDERS and bool(to) == (do == "move"))
    with store.edit() as state:
        data = _active(state)
        view = _view(state)
        p.require(gid in view["groups"], GONE)
        row = dict(group=gid, seq=data["seq"] + 1, do=do)
        if do == "continue":
            row["ai"] = _given(view["messages"], gid)
        else:
            item = view["messages"].get(message)
            p.require(item is not None and item["group"] == gid and target in targets(item)
                      and (do == "withdraw" or "answers" not in item), "没有这条消息")
            row.update(message=message, target=target)
            if do == "move":
                p.require(item["receipts"].get(target, {}).get("state") in (None, *WAITING, "failed"), BEGUN)
                _targets([to], view["listed"])
                p.require(to not in _course(view, item), "这条消息已经发给那里了")
                member = view["groups"][gid]["members"].get(device_of(to), {})
                p.require(member.get("state") in ("on", "paused"), GONE)
                p.require(_can_move(view, item, target, to), STALE)
                row.update(to=to, joined=member["joined"])
        _queue(state, data, _seed(store, data), "remote-order", path(gid, "orders", f'{data["repo"]["me"]}-{row["seq"]}'),
               row)
        data["seq"] = row["seq"]
    return dict(ok=True, queued=True, group=gid)


def _can_move(view, item, target, to):
    """Whether the user may have a message go from one target to another now: it is there, not begun and not taken back,
    and it goes nowhere else yet. The first such order in the repository counts (prepare): computers that have not seen
    each other's never have it go two ways."""
    course = _course(view, item)
    row = course.get(target)
    return (row is not None and row["state"] in (None, "failed", *WAITING) and not row["back"] and row["to"] is None
            and to not in course)


def change(config, store, action, values):
    """The windows' one way in: everything here is the user's own choice on this computer, or a message of theirs."""
    fields = {"create": {"name", "folder", "permissions", "share"},
              "join": {"group", "folder", "permissions", "session", "share"},
              "state": {"group", "state"}, "pause_all": {"paused"}, "read": {"group"}, "open": {"group"},
              "send": {"group", "to", "body"}, "order": {"group", "message", "target", "do", "to"},
              "reply": {"device", "ask", "of", "do", "text", "answers"}}
    p.require(isinstance(action, str) and action in fields and isinstance(values, dict)
              and values.keys() == fields[action]
              and all(isinstance(values[k], str) for k in values if k not in ("paused", "share", "answers")
                      and (k, action) != ("to", "send")), "无效的设备操作")
    if action in ("create", "join", "state"):
        state = store.read()
        before = _binding(state, values["group"]) if action != "create" and "devices" in state else None
        if action == "create":
            result = create(store, values["name"], values["folder"], permissions=values["permissions"],
                            share=values["share"])
        elif action == "join":
            result = join(store, values["group"], values["folder"], permissions=values["permissions"],
                          session=values["session"], share=values["share"])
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
    if action == "reply":
        from . import remote_live
        return remote_live.reply(store, values["device"], values["ask"], values["of"], values["do"], values["text"],
                                 values["answers"])
    if action == "order":
        return order(store, values["group"], values["message"], values["target"], values["do"], values["to"])
    return send(config, store, values["group"], values["to"], values["body"])


def this_session(store, gid):
    """The AI session that runs this command, as by says it: Claude Code names it to what it runs. Its title is the one
    the group's window shows (remote_live), which says no more than the user lets it."""
    given = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    key = session_inbox.session_key(given) if given else ""
    row = session_inbox.recorded(store.data).get(key)
    if row is None:
        return dict(id="", title="")
    from . import remote_live
    return dict(id=key, title=remote_live.own_title(store, gid, key, row.get("title")))


def answer(config, store, message, body):
    """The answer to a message this computer was sent, in the same group: to the session that asked, or, when it was
    the user, for them to see. For the AI that did the work (the handoff file says how); it is the user's own message,
    so nothing is previewed first."""
    state = store.read()
    data = _active(state)
    item = _view(state)["messages"].get(message)
    p.require(item is not None and _mine(item, data["repo"]["me"]) and "answers" not in item, "没有这条消息")
    asker = item.get("by", {}).get("id")
    return send(config, store, item["group"], [item["from"] + "/" + asker] if asker else [], body, answers=message,
                by=this_session(store, item["group"]))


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
    return i18n.t("remote_answer_queued" if job in store.read()["outbox"] else "remote_answered",
                  i18n.current(store.data))


def prepare(config, data, snap, task):
    """device_mail.deliver's check of one queued file against the verified head: (path, change), (None, None) when there
    is nothing to write: the same is there already, or an order comes after another that counts."""
    row = task["envelope"]
    keys = {id: member["public"] for id, member in snap.roster.members.items()}
    gid, name = row["group"], task["filename"]
    p.require(owns(name) and row["from"] == data["repo"]["me"], STALE)
    if "body" in row:
        _letter(row, gid, keys, snap.roster.known)
        p.require(name == path(gid, "letters", f'{row["from"]}-{row["seq"]}'), STALE)
    raw = p.canonical(row)
    directory, _, leaf = name.rpartition("/")
    entry = snap.objects(directory).get(leaf)
    if entry is None:
        if row.get("do") == "move":
            if snap.remote is None:
                snap.remote = collect(config, data["repo"], replace(snap, notices={}), data.get("remote"))
            item = snap.remote["messages"].get(row["message"])   # None: it goes out with this
            if item and not _can_move(dict(snap.remote, listed=keys), item, row["target"], row["to"]):
                return None, None
        return name, (*remote.ADD, raw)
    p.require(entry[0] == b"100644", STALE)
    there = snap.git.blob(snap.pin, name)
    if there == raw or _same(there, row, keys):
        return None, None
    if "name" in row:   # signed anew: _adopt
        with contextlib.suppress(ValueError, KeyError, TypeError):
            _made(keys, p.parse(there), gid)
            return None, None
        return name, (b"100644", b"100644", raw)
    # Only a device's own state is written again, and what became of a message where it waited.
    p.require("state" in row or "states" in row and all(
        _follows(row["states"].get(target), said) for target, said in p.parse(there)["states"].items()), STALE)
    return name, (b"100644", b"100644", raw)


def _same(raw, row, keys):
    """Whether a file there says what this one does, signed too, only at another time. Written again it would change
    nothing for anybody: whatever makes this computer say a thing twice, it never goes on and on."""
    with contextlib.suppress(ValueError, KeyError, TypeError):
        there = p.parse(raw)
        if dict(there, at="", sig="") == dict(row, at="", sig=""):
            kind = next(kind for field, kind in (("name", "group"), ("body", "letter"), ("states", "receipt"),
                                                 ("state", "member"), ("do", "order")) if field in row)
            p.verify(keys[there["from"]], "remote-" + kind, there)
            return True
    return False


def _follows(said, before):
    """Whether a receipt may say this of a target after what it said before: what is begun, or over, stays so."""
    return said == before or said is not None and (
        before[0] in WAITING or before[0] == "failed" and said[0] in ("moved", "withdrawn"))


# ---- What was sent to this computer

def due(state):
    """[(message, target, whether a new session is to take it)] to begin now, in_order: at this computer, in a group
    it is in, not begun before. By what the repository has, not by what still waits to go there."""
    data = state.get("devices", {})
    local = state.get("remote", {})
    if data.get("status") != "active" or local.get("paused") or not local.get("bindings"):
        return []
    view, me, runs, rows = _seen(state), data["repo"]["me"], local.get("runs", {}), []
    for item in view["messages"].values():
        mine = [target for target in _mine(item, me) if _to_begin(item, target, runs)]
        binding = _binding(state, item["group"]) if mine else None
        if binding is None or binding.get("paused"):
            continue
        course = _course(view, item)
        rows += [(item, target, course[target]["open"]) for target in mine if target in course
                 and _wish(course[target]) is None and _meant(state, item, course[target]["joined"])]
    place = {item["id"]: number for number, item in enumerate(in_order(view["messages"].values()))} if rows else {}
    return sorted(rows, key=lambda row: (place[row[0]["id"]], row[1]))


def _said(run):
    """What a run's receipt says, and why; None while there is nothing to say."""
    if run["state"] in RECEIPT_STATES:
        return _words(dict(dict(code=""), **run))
    return ["queued", ""] if run.get("queued") else None


def _words(said):
    return [said["state"], said["code"], *([said["joined"]] if said["state"] == "moved" else ())]


def _untold(state):
    """[(message, run)] whose sender has not been told how it stands here."""
    data = state.get("devices", {})
    if data.get("status") != "active":
        return []
    known, me = _view(state)["messages"], data["repo"]["me"]
    # Refused for good, by this computer's own check (prepare): the same is not said again.
    refused = [(row["message"], target, said) for task in state["outbox"].values() if task["status"] == "failed"
               and "states" in (row := task.get("envelope") or {}) for target, said in row["states"].items()]
    rows = []
    for run in state.get("remote", {}).get("runs", {}).values():
        item, said = known.get(run["message"]), _said(run)
        told = item and item["receipts"].get(run["target"])
        if (item is not None and said and (told is None or _words(told) != said and _follows(said, _words(told)))
                and device_of(run["target"]) == me and run["target"] in targets(item)
                and (run["message"], run["target"], said) not in refused):
            rows.append((item, run))
    return rows


def _tell(store, state):
    """Queue those receipts. Also after an interruption, or once the exchange works again."""
    news = {}
    for item, run in _untold(state):
        news.setdefault(item["id"], (item, {}))[1][run["target"]] = _said(run)
    if news:
        data = state["devices"]
        seed, me = _seed(store, data), data["repo"]["me"]
        for item, states in news.values():
            before = {target: _words(said) for target, said in item["receipts"].items() if device_of(target) == me}
            _queue(state, data, seed, "remote-receipt", path(item["group"], "receipts", f'{item["id"]}-{me}'),
                   dict(group=item["group"], message=item["id"], states=before | states))


def _followed(store, state, now):
    """{run's key: (its state before, what has changed of it)}: a start that was cut off, what became of those left for
    an open session, and what the user wants done with those that wait. One taken back from a session (_take_back:
    never once a session has it) is begun anew: elsewhere, or, meant for that very session, once it is open again."""
    moved = {}
    if state.get("devices", {}).get("status") != "active":
        return moved
    runs, view = state.get("remote", {}).get("runs", {}), _view(state)
    messages, me = view["messages"], state["devices"]["repo"]["me"]
    for key, run in runs.items():
        if run.get("heard") is False and _heard(store, run, messages, now):
            moved[key] = run["state"], dict(heard=True)
        if run["state"] not in ("starting", "handed", "again", "closed", "failed") or device_of(run["target"]) != me:
            continue
        age, change, item = now - run["at"], None, messages.get(run["message"])
        row = _course(view, item).get(run["target"]) if item else None
        wish, open_ = (_wish(row), row["open"]) if row else (None, False)
        # Not for this computer any more: it left the group since, or the one who sent it, or had it come here, is off
        # the list.
        over = not (row and _meant(state, item, row["joined"]))
        if run["state"] == "starting" and age > STARTING:
            change = dict(state="unsure")
        elif run["state"] == "handed":
            own = session_of(run["target"])
            where = handoff.delivery_state(store, run["delivery"])
            if where in ("waiting", "busy") and (
                    wish or open_ or over or handoff._session_ended(store.data, run["session"])
                    or where == "waiting" and age > UNHEARD and not own):
                where = "withdrawn" if _take_back(store, run) else handoff.delivery_state(store, run["delivery"])
            if where == "withdrawn":
                change = dict(state="again", tried=[*run.get("tried", ()), run["session"]])
            elif where in ("taken", None):   # None: not known any more, so it may have been taken
                change = dict(state="taken" if where else "unsure")
            elif (where == "busy" or own) and age > BUSY and not run.get("queued"):
                change = dict(queued=True)
        elif (run["state"] == "failed" and row and (row["back"] or row["to"]) or run["state"] == "closed" and (
                wish or open_ or over or item and _is_open(store, state, item, run["target"]))):
            change = dict(state="again")
        if row and (change or {}).get("state", run["state"]) == "again":
            change = wish or (dict(state="failed", code="left") if over else change)
        if change:
            moved[key] = run["state"], change
    for item in messages.values():
        mine = [target for target in _mine(item, me) if _run_key(item["id"], target) not in runs
                and target not in item["receipts"]]
        for target, row in _course(view, item).items() if mine else ():
            change = _wish(row) or (None if _meant(state, item, row["joined"]) else dict(state="failed", code="left"))
            if target in mine and change:
                moved[_run_key(item["id"], target)] = None, dict(_run(item, target), **change)
    return moved


def _heard(store, run, messages, now):
    """Whether the session that was opened for this has been heard of, or need not be waited for any more. For good: its
    record goes when it ends."""
    item = messages.get(run["message"])
    return (item is None or now - run["at"] > SILENT_FOR
            or any(m.get("answers") == run["message"] for m in messages.values())
            or any(row.get("opened") == _file(run["message"]) for row in session_inbox.recorded(store.data).values()))


def silent(state, gid, now):
    """[(message, when)] of this group whose session was opened here, and that has not been heard of since. It may wait
    at a question of the AI's own that comes before the task, or have been closed. Only of an AI whose sessions say
    that they are there (_open)."""
    seen = _seen(state)["messages"]
    return [(run["message"], run["at"]) for run in state.get("remote", {}).get("runs", {}).values()
            if run["state"] == "started" and run.get("heard") is False and SILENT < now - run["at"] <= SILENT_FOR
            and seen.get(run["message"], {}).get("group") == gid]


def _is_open(store, state, item, target):
    """Whether the session a message waits for can take it now: the very terms on which _open gives it one."""
    binding = _binding(state, item["group"])
    return bool(binding) and not binding.get("paused") and bool(
        _for_session(store, binding["folder"], item, session_of(target))[0])


def _for_session(store, folder, item, own):
    """(the row of the open session own when it can take this message, else None; why not)."""
    row = next((row for row in handoff.open_sessions(store, folder) if row["id"] == own), None)
    if row is None:
        return None, ""
    if not hooks.takes_handoffs(_root(store), folder):
        return None, "no_hook"
    if not _users(item) and "answers" not in item and own in _unasked(store):
        return None, "unasked"
    return row, ""


def _users(item):
    """Whether the user wrote it themselves; not an AI session, to give work or to answer."""
    return "by" not in item and "answers" not in item


def _unasked(store):
    return {key for key, row in session_inbox.recorded(store.data).items() if session_inbox.unasked(row)}


def _takers(store, folder, item, tried, permissions):
    """The open sessions that can take a message to this computer, the default first; none it was taken back from. One
    that asks nothing takes only what the user has allowed everything: their own words, in a group set to that."""
    apart = set(tried) | (set() if _users(item) and permissions == "bypassPermissions" else _unasked(store))
    return [row for row in _there(store, folder) if row["id"] not in apart]


def _coming(store, state, item, target, now):
    """Whether a session is just being opened in the folder this message is for, for another one, and none is there to
    take it: it waits until that one is, rather than open a second beside it."""
    if session_of(target):
        return False
    binding = _binding(state, item["group"])
    folder, permissions = binding["folder"], binding["permissions"]
    place = session_inbox.folder_key(folder)
    there = {row.get("opened") for row in session_inbox.recorded(store.data).values()}
    runs = state["remote"].get("runs", {})
    return any(run.get("opening") == place and 0 <= now - run["at"] < STARTING and _file(run["message"]) not in there
               for run in runs.values()) and not _takers(
                   store, folder, item, runs.get(_run_key(item["id"], target), {}).get("tried", ()), permissions)


def _file(message):
    return message[:24] + ".md"


def _adopt(store, state):
    """Sign anew the groups this computer is in that a device since removed had made (collect)."""
    data = state.get("devices", {})
    if data.get("status") != "active":
        return False
    queued = {task["filename"] for task in state["outbox"].values() if task["kind"] == "device"}
    rows = [g for gid, g in (data.get("remote") or {}).get("groups", {}).items()
            if g.get("stray") and _binding(state, gid) and path(gid, "group") not in queued]
    if rows:
        with store.edit() as live:
            for group in rows:
                _queue(live, live["devices"], _seed(store, live["devices"]), "remote-group", path(group["id"], "group"),
                       dict(group=group["id"], name=group["name"]))
    return bool(rows)


def run_due(config, store, *, opener=None, now=None):
    """Hand what is due to an AI. Each message is recorded as begun before anything is opened, so whatever happens in
    between it is never begun twice; one that was cut off is told of, not tried again. Returns whether anything
    changed here."""
    now = time.time() if now is None else now
    state = store.read()
    changed = _put_out(config, store, state)
    changed = _adopt(store, state) or changed
    if changed:
        state = store.read()
    moved = _followed(store, state, now)
    if moved or _untold(state):
        changed = True
        with store.edit() as live:
            for key, (before, change) in moved.items():
                run = _local(live)["runs"].setdefault(key, {}) if before is None else live["remote"]["runs"][key]
                if run.get("state") == before:
                    run.update(dict(code="", **change) if "code" not in change else change)
            _tell(store, live)
        state = store.read()
    for item, target, anew in due(state):
        key = _run_key(item["id"], target)
        if not anew and _coming(store, store.read(), item, target, now):
            continue
        with store.edit() as live:
            # Again under the lock: another process of this installation may have begun it, or the user paused.
            if all(key != _run_key(m["id"], there) for m, there, _ in due(live)):
                continue
            local = _local(live)
            before = local["runs"].get(key, {})
            local["runs"][key] = dict({k: before[k] for k in ("tried", "queued") if k in before},
                                      **dict(_run(item, target), state="starting", at=now))
            binding = dict(local["bindings"][item["group"]], tried=before.get("tried", []), target=target, anew=anew)
            if not _users(item) and binding["permissions"] == "bypassPermissions":
                binding["permissions"] = ""   # that is for the user's own words
        changed = True
        try:
            result = (opener or _open)(config, store, item, binding)
        except (OSError, ValueError, RuntimeError):
            result = dict(state="failed", code="open_failed")
        with store.edit() as live:
            _local(live)["runs"][key].update(result)
            _tell(store, live)
    return changed


def note(store, item):
    """The file an AI is opened with: the words of the user, or of the AI session that wrote, and how to send the answer
    back. The answer to what a session here had asked: what it had asked, and the answer."""
    state = store.read()
    lang = i18n.current(store.data)
    names = {m["id"]: m["name"] for m in state["devices"]["members"]}
    view = _view(state)
    group = view["groups"][item["group"]]
    # Beside the device messages' files, by the same rule for names: handoff.sweep clears them.
    target = store.handoff_dir(state["devices"]["repo"]["key"]) / _file(item["id"])
    handoff._check_path(target, store.data)
    reply = target.with_suffix(".reply.md")
    who = dict(device=quoted(names[item["from"]]), group=quoted(group["name"]))
    by = item.get("by")
    if by is not None:
        who["session"] = quoted(by["title"] or by["id"][:8] or "?")
    if "answers" in item:
        asked = view["messages"].get(item["answers"], {}).get("body", "")
        write_text_atomic(target, i18n.t("remote_note_result", lang, asked=asked, **who) + "\n\n" + item["body"] + "\n")
        return target
    text = "\n\n".join([
        i18n.t("remote_note" if by is None else "remote_note_ai", lang, **who),
        *([i18n.t("remote_note_others", lang, n=len(item["to"]))] if len(item["to"]) > 1 else []),
        i18n.t("remote_note_words" if by is None else "remote_note_ai_words", lang),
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
    """Give a message to the session it is for; one for this computer, to a session open in the group's folder (the one
    chosen for it, else the default; none it was taken back from), else to a new one, as when the user asked for that
    (binding["anew"]). Returns what its run says now."""
    try:
        folder = _folder(binding["folder"], store.data)
    except (OSError, ValueError):
        return dict(state="failed", code="no_folder")
    own, rows, why = session_of(binding["target"]), [], ""
    if not binding["anew"]:
        if own:
            row, why = _for_session(store, folder, item, own)
            rows = [row] if row else []
        else:
            rows = _takers(store, folder, item, binding["tried"], binding["permissions"])
    if rows:
        row = next((row for row in rows if row["id"] == binding.get("session")), rows[0])
        origin = "remote_result" if "answers" in item else "remote_ai" if "by" in item else "remote"
        pushed = handoff.push_to_session(store, folder, note(store, item), session=row["id"],
                                         lang=i18n.current(store.data), origin=origin,
                                         passes=_users(item) and binding["permissions"] == "bypassPermissions")
        if pushed:
            return dict(state="handed", delivery=pushed["delivery"], session=row["id"])
    if own and ("answers" in item or not binding["anew"]):
        return dict(state="closed", code=why)
    target, extra = _target(config, store, binding)
    if target is None:
        return dict(state="failed", code="no_ai")
    path = note(store, item)
    result = handoff.open_handoff(dict(kind="devices"), path, target, config=config, data=store.data, workspace=folder,
                                  available=[target], arguments=extra,
                                  env=NO_TIME_LIMIT | {session_ask.OPENED: path.name})
    if result["outcome"] != "started":
        return dict(state="failed", code="open_failed")
    # Its hooks will say that it is there (_coming, _heard).
    return dict(state="started", **({"opening": session_inbox.folder_key(folder), "heard": False}
                                    if target == "claude-cli" and hooks.takes_handoffs(_root(store), folder) else {}))
