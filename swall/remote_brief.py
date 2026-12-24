"""What the sessions of a remote group's folder are told of the group (session_brief prints it), and main.py remote-send:
how an AI session gives another a piece of work, on any computer of the user's."""
import json
import os
import re
import time
from pathlib import Path

from . import (device_protocol as p, handoff, i18n, remote_groups as groups, remote_live, send as letters, session_ask,
               session_brief, session_inbox)

NOTE_DAYS = 2
NOTE_TEXT = 4000


def _quoted(name):
    """A name as one word of data in a line for an AI: it is the user's own, and no instruction all the same."""
    return json.dumps(name, ensure_ascii=False).replace("`", "'")


def write(store, state=None, now=None):
    """Write down what there is to tell in every folder of the groups this computer is in; take back what is over."""
    now = time.time() if now is None else now
    state = state or store.read()
    bound = remote_live._bound(state)
    folders, lang = {}, i18n.current(store.data)
    for gid, binding in sorted(bound.items()):
        folders.setdefault(binding["folder"], []).append(gid)
    kept = set()
    for folder, gids in folders.items():
        brief = _brief(store, state, gids, lang, now)
        target = session_brief.path(store.data, folder)
        kept.add(os.path.basename(target))
        if session_inbox.read(target) != brief:
            session_inbox.write(target, brief)
    place = os.path.join(session_ask.remote_dir(store.data), "brief")
    for name in os.listdir(place) if os.path.isdir(place) else ():
        if name not in kept and not name.startswith("."):
            os.unlink(os.path.join(place, name))


def _brief(store, state, gids, lang, now):
    data = state["devices"]
    me, names = data["repo"]["me"], {m["id"]: m["name"] for m in data["members"]}
    seen = groups._view(state)
    start, notes, elsewhere = [], [], []
    for gid in gids:
        group = seen["groups"][gid]
        others = [names[id] for id, member in group["members"].items()
                  if id != me and id in names and member["state"] != "left"]
        if not others:
            continue
        start.append(i18n.t("remote_brief_group", lang, group=_quoted(group["name"]),
                            names=", ".join(map(_quoted, sorted(others)))))
        for item in seen["messages"].values():
            if (item["group"] == gid and not item["to"] and "by" not in item and "answers" not in item
                    and item["from"] in names and now - p.timestamp(item["at"]) < NOTE_DAYS * 86400):
                notes.append((item["at"], dict(id=item["id"], text=i18n.t(
                    "remote_brief_note", lang, group=_quoted(group["name"]), device=_quoted(names[item["from"]]),
                    text=item["body"][:NOTE_TEXT]))))
        for one in remote_live.view(store, gid, now)["sessions"]:
            if not one["local"] and one["state"] != "away":
                last = next((" ".join(text.split())[:60] for who, _, text in reversed(one["said"]) if who == "user"), "")
                elsewhere.append(i18n.t(
                    "remote_brief_one" if last else "remote_brief_one_quiet", lang, device=_quoted(one["name"]),
                    title=_quoted(one["title"]), state=i18n.t("remote_brief_" + one["state"], lang), last=_quoted(last)))
    command = handoff._invocation("remote-send", runtime=True).rstrip()
    if start:
        start.append(i18n.t("remote_brief_how", lang, command=command, file="{send_file}",
                            group=" --group GROUP" if len(start) > 1 else ""))
    return dict(start="\n".join(start) if start else None, command=command,
                notes=[note for _, note in sorted(notes, key=lambda row: row[0])][-session_brief.NOTES:],
                now=i18n.t("remote_brief_now", lang, rows="; ".join(elsewhere)) if elsewhere else "")


# ---- main.py remote-send

def _here(state, folder):
    """The groups whose folder this is, or is inside of."""
    folder = os.path.normcase(os.path.realpath(folder))
    rows = []
    for gid, binding in remote_live._bound(state).items():
        top = os.path.normcase(os.path.realpath(binding["folder"]))
        if folder == top or folder.startswith(top.rstrip(os.sep) + os.sep):
            rows.append(gid)
    return rows


def targets(store, gid):
    """[(what --to calls it, what to say of it, target)]: the computers of the group, and the sessions open there."""
    state = store.read()
    group = next(g for g in groups.status(store)["groups"] if g["id"] == gid)
    mine = groups.this_session(store, gid)["id"]
    lang, rows = i18n.current(store.data), []
    sessions = remote_live.view(store, gid)["sessions"]
    for device in group["devices"]:
        rows.append((device["name"], i18n.t("remote_send_here" if device["local"] else "remote_send_computer", lang),
                     device["id"]))
        for one in sessions:
            if one["device"] == device["id"] and one["state"] != "away" and one["id"] != mine:
                rows.append((device["name"] + "/" + one["id"][:8],
                             one["title"] + " · " + i18n.t("remote_brief_" + one["state"], lang), one["target"]))
    return rows


def command(config, store, args, runner=None):
    """Returns what to say."""
    from . import devices, sendcli
    state, lang = store.read(), i18n.current(store.data)
    groups._active(state)
    names = {gid: group["name"] for gid, group in groups._view(state)["groups"].items() if gid in remote_live._bound(state)}
    found = [gid for gid, name in names.items() if name == args.group] if args.group else _here(state, Path.cwd())
    if len(found) != 1:
        raise ValueError("请用 --group 写明远程群组的名字")
    gid = found[0]
    known = targets(store, gid)
    if args.list:
        return "\n".join(f"{name}\t{what}" for name, what, _ in known)
    p.require(args.to and args.file, "请用 --to 写明发给谁，用 --file 给出内容")
    to = []
    for asked in args.to:
        target = next((target for name, _, target in known if name.casefold() == asked.casefold()), None)
        p.require(target is not None, "没有这个名字的电脑或会话，用 --list 看有哪些")
        if target not in to:
            to.append(target)
    body = sendcli._body(args.file)
    p.require(len(body) <= letters.MAX_REPLY_CHARS, "信件超过大小上限")
    by = groups.this_session(store, gid)
    job = groups.send(config, store, gid, to, body, by=by)["job"]
    try:
        devices.sync(config, store, runner)
    except (OSError, ValueError, RuntimeError):
        pass   # it stays queued: Dot Bridge sends it later
    queued = job in store.read()["outbox"]
    return i18n.t("remote_send_queued" if queued else "remote_sent", lang) + (
        " " + i18n.t("remote_send_back", lang) if by["id"] else "")
