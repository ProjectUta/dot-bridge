"""本机通知信箱。调用者在 state 事务内发布或消费通知。"""
import re
import time
import uuid

from . import backends
from .groups import group_key, group_label
from .parser import parse_absent, roster_table

LIFETIME = 30 * 86400
TITLES = dict(invite_accepted="邀请已接受", invite_declined="邀请已结束", member_joined="成员加入",
              member_left="成员退出", write_granted="已获得写权限", joined_group="已加入群组",
              announcement="管理员公告", update="更新", delivery_failed="投递失败")


def _settings(store):
    try:
        return backends.read_settings(store.data)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return {"reminder_mode": "dnd"}


def _muted(settings, key):
    return settings.get("reminder_mode") == "dnd" or backends.reminder_setting(settings, key)[0] == "dnd"


def _retain(state):
    rows = state["notices"]
    rows.sort(key=lambda row: row["at"])
    del rows[:-500]
    pending = set(state.get("notice_tray", []))
    state["notice_tray"] = [row["id"] for row in rows if row["id"] in pending]


def migrate(state):
    kinds = dict(accepted="invite_accepted", declined="invite_declined", expired="invite_declined",
                 joined="member_joined", write_granted="write_granted")
    for events in state.pop("member_events", {}).values():
        for event in events:
            kind = kinds.get(event["kind"])
            if kind:
                row = {k: event[k] for k in ("id", "key", "label", "at", "text")}
                state.setdefault("notices", []).append(dict(row, kind=kind, title=TITLES[kind], read=False))
                if not event.get("notified"):
                    state.setdefault("notice_tray", []).append(row["id"])
    if "notices" in state:
        _retain(state)


def add(store, state, repo, kind, text, *, at=None, read=False, sender=None, title=None,
        risk=None, summary=None, suspicious=None, analysis_error=None, warn=None,
        title_key=None, text_key=None, params=None):
    """text and title stay the Chinese originals for older readers; title_key, text_key and params, when
    given, are stored with them so that render() can show the notice in the reader's language."""
    key = group_key(repo)
    row = dict(id=uuid.uuid4().hex, key=key, label=group_label(repo), kind=kind, title=title or TITLES[kind],
               text=text, at=time.time() if at is None else at, read=read)
    if sender is not None:
        row["sender"] = sender
    fields = dict(risk=risk, summary=summary, suspicious=suspicious, analysis_error=analysis_error, warn=warn,
                  title_key=title_key, text_key=text_key, params=None if params is None else dict(params))
    row.update((k, v) for k, v in fields.items() if v is not None)
    state.setdefault("notices", []).append(row)
    if not read and not _muted(_settings(store), key):
        state.setdefault("notice_tray", []).append(row["id"])
    _retain(state)


def render(row, lang):
    """The row as shown in lang. Returns a new dict when it changes anything; never edits the stored row.

    Never raises: a row it cannot read (old data, missing fields) comes back as stored."""
    return row


def pop_notice(store, *, full=False):
    """Text of the next notice for the tray balloon, or its whole row when full."""
    if not store.read().get("notice_tray"):
        return None
    settings = _settings(store)
    cutoff = time.time() - LIFETIME
    with store.edit() as state:
        pending = set(state.get("notice_tray", []))
        waiting = []
        message = None
        for row in state.get("notices", []):
            if row["id"] not in pending or row["read"] or row["at"] < cutoff or _muted(settings, row["key"]):
                continue
            if message is None:
                message = row if full else row["text"]
            else:
                waiting.append(row["id"])
        state["notice_tray"] = waiting
        return message


def joined(store, state, repo, name):
    names = state.setdefault("joined_members", {}).setdefault(group_key(repo), [])
    if name.casefold() not in names:
        names.append(name.casefold())
        add(store, state, repo, "member_joined", f"{name} 已加入群 {group_label(repo)}")


def reviewed(store, state, repo, before, after):
    key = group_key(repo)
    previous, current = roster_table(before), roster_table(after)
    old = {n.casefold() for n in previous.keys() - parse_absent(before)}
    active = {n.casefold() for n in current.keys() - parse_absent(after)}
    names = state.get("joined_members", {}).get(key, [])
    removed = old - active
    names[:] = [n for n in names if n not in removed]
    for name, cells in current.items():
        if name.casefold() == repo["me"].casefold():
            continue
        if name.casefold() in active - old:
            joined(store, state, repo, name)
        match = re.fullmatch(r"已退出[（(](\d{4}-\d{2}-\d{2})[）)]", cells[0])
        if match and previous.get(name, ("",))[0] != cells[0]:
            if name.casefold() in names:
                names.remove(name.casefold())
            token = [name.casefold(), match[1]]
            seen = state.setdefault("departures", {}).setdefault(key, [])
            if token not in seen:
                seen.append(token)
                add(store, state, repo, "member_left", f"{name} 于 {match[1]} 退出群聊")
