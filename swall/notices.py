"""本机通知信箱。调用者在 state 事务内发布或消费通知。"""
import re
from string import Formatter
import time
import uuid

from . import backends, groupinfo, i18n, settings as prefs
from .groups import full_name, group_github, group_key, group_label, shown_names
from .parser import MUTED, Membership, muted_here, roster_table

LIFETIME = 30 * 86400
# 存进行里的中文标题（旧版本也读）；显示时 render() 按 kind 换成读者的语言。
TITLES = dict(invite_accepted="邀请已接受", invite_declined="邀请已结束", member_joined="成员加入",  # i18n: wire
              member_left="成员退出", write_granted="已获得写权限", joined_group="已加入群组",  # i18n: wire
              announcement="管理员公告", update="更新", delivery_failed="投递失败",  # i18n: wire
              handoff="转交后还没标为已读", repo_public="仓库已变为公开",  # i18n: wire
              member_muted="成员静音", member_unmuted="成员解除静音",  # i18n: wire
              instructions="全局 AI 说明")  # i18n: wire
TITLE_KEYS = dict(invite_accepted="notice_title_invite_accepted", invite_declined="notice_title_invite_declined",
                  member_joined="notice_title_member_joined", member_left="notice_title_member_left",
                  write_granted="notice_title_write_granted", joined_group="notice_title_joined_group",
                  announcement="notice_title_announcement", update="notice_title_update",
                  delivery_failed="notice_title_delivery_failed", handoff="notice_title_handoff",
                  repo_public="notice_title_repo_public", member_muted="notice_title_member_muted",
                  member_unmuted="notice_title_member_unmuted", instructions="notice_title_instructions")
# Kinds of the security kind (reminds): neither do-not-disturb nor muting holds them back, what can no longer be taken
# back is said at once (a repository that has turned public shows its letters to anyone).
ALWAYS = frozenset({"repo_public"})
# Kinds of the own kind (reminds): what came of the user's own doing (their letter or receipt that could not be
# pushed), not the group's goings-on: muting does not hold them back, do not disturb holds their balloon back.
OWN_KINDS = frozenset({"delivery_failed"})
# 写入方自己定的标题（没有 title_key 的旧行）：中文原文 → 键。
OTHER_TITLES = ("notice_title_read_unsynced", "notice_title_letter_unsent")
# 没有 text_key 的旧行：按 kind 只试这几句的中文模板，认出来就按键显示；公告的正文是用户内容，从不翻。
# update_available 的旧行按当时的语言存，三种语言都认。
OLD_TEXTS = dict(invite_accepted=("notice_invite_accepted",),
                 invite_declined=("notice_invite_not_found", "notice_invite_not_accepted", "notice_invite_access_lost",
                                  "notice_invite_expired"),
                 member_joined=("notice_member_joined",), member_left=("notice_member_left",),
                 write_granted=("notice_write_granted",), joined_group=("notice_joined_group",),
                 update=("notice_protocol_auto_updated", "notice_protocol_updated", "update_available"),
                 delivery_failed=("notice_delivery_failed",))
OLD_IN_ANY_LANGUAGE = ("update_available",)
# 公告的固定摘要（没用 AI、分析失败）：旧行按当时的语言存，三种语言都认。
SUMMARY_KEYS = ("no_ai_notice", "announcement_unanalyzed")


def _settings(store):
    try:
        return backends.read_settings(store.data)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return {"reminder_mode": "dnd"}


def _quiet(settings, key):
    """The group's reminder mode is dnd (backends.reminder_setting: its own setting comes before the global one)."""
    return backends.reminder_setting(settings, key)[0] == "dnd"


SECURITY, OWN, LETTER, NOTICE = "security", "own", "letter", "notice"


def reminds(settings, state, key, kind, me=None):
    """Whether something of the group key reminds this device's user of it: a balloon, the tray blinking, the window
    coming up, the bell's count. The one rule for the scan (scan.maybe_launch_ui, both ways it reminds), the notices
    (add, pop_notice) and so the tray (design §4.4):
    - kind SECURITY (a warning to review, a malformed letter, a repository turned public: ALWAYS): always, muted or
      not, do not disturb or not, on Windows and elsewhere alike;
    - OWN (what came of the user's own doing: OWN_KINDS): muted or not, but not in do not disturb;
    - LETTER, NOTICE: not when the user has muted the group (parser.muted_here; me: the group's me, else the one its
      last scan read for), nor in do not disturb (the group's own mode, else the global one)."""
    if kind == SECURITY:
        return True
    return (kind == OWN or not muted_here(state, key, me)) and not _quiet(settings, key)


def popup_allowed(settings, state, item, me):
    group = item["repo"]
    return (prefs.value(settings, "auto_popup").get(group) is True
            and backends.reminder_setting(settings)[0] != "dnd"
            and reminds(settings, state, group, LETTER, me)
            and not item.get("format_error") and not state["repos"].get(group, {}).get("pending_warnings"))


def mail_group(state, repos, queued):
    """Latest group in snapshot order. Only group metadata crosses into the balloon."""
    if not queued:
        return None
    group = queued[-1]["repo"]
    entries = {group_key(r): r for r in repos}
    shown = shown_names({key: _label(state, r) for key, r in entries.items()})
    repo = entries[group]
    github = group_github(repo)
    label = next((shown[k] for k, r in entries.items() if not r.get("subgroup")
                  and group_github(r).lower() == github.lower()), github.partition("/")[2])
    info = groupinfo.of(state, group) or {}
    name = full_name(label, shown[group], repo.get("subgroup"), repo.get("label") or info.get("name"))
    if repo.get("subgroup") and len(name) > groupinfo.NAME_MAX:
        suffix = name[len(label):]
        subgroup = suffix.removeprefix(" · ")
        room = groupinfo.NAME_MAX - len(suffix)
        if room > 0:
            name = label[:room - 1] + "…" + suffix
        elif len(subgroup) <= groupinfo.NAME_MAX:
            name = subgroup
        elif len(label) > groupinfo.NAME_MAX // 3:
            # Even the subgroup alone overflows (e.g. a disambiguating key). Keep both names visible.
            name = label[:groupinfo.NAME_MAX // 3] + "…" + suffix
    clean = " ".join("".join(c if c.isprintable() else " " for c in name).split())
    return dict(key=group, name=clean[:groupinfo.NAME_MAX], count=len({i["repo"] for i in queued}))


def _kind(kind):
    """The notice kind's kind for reminds."""
    return SECURITY if kind in ALWAYS else OWN if kind in OWN_KINDS else NOTICE


def _label(state, repo):
    """The group's name as the user reads it (groups.group_label with its reviewed GROUP.md)."""
    return group_label(repo, groupinfo.of(state, group_key(repo)))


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
        title_key=None, text_key=None, params=None, summary_key=None):
    """text and title stay the Chinese originals for older readers; title_key, text_key and params, when
    given, are stored with them so that render() can show the notice in the reader's language. A param
    named detail holds a Chinese message that render() passes through i18n.diagnostic(). summary_key
    does the same for a fixed summary (the summary itself stays the Chinese original).
    In a group the user has muted, one of the group's goings-on (NOTICE: not of the security kind, nor of the user's
    own doing) is kept as read: in the list, with no balloon and not in the bell's count (design §4.4). Do not disturb
    only holds the balloon back (reminds)."""
    key = group_key(repo)
    if not read and _kind(kind) == NOTICE and muted_here(state, key, repo.get("me")):
        read = True
    row = dict(id=uuid.uuid4().hex, key=key, label=_label(state, repo), kind=kind, title=title or TITLES[kind],
               text=text, at=time.time() if at is None else at, read=read)
    if sender is not None:
        row["sender"] = sender
    fields = dict(risk=risk, summary=summary, suspicious=suspicious, analysis_error=analysis_error, warn=warn,
                  title_key=title_key, text_key=text_key, params=None if params is None else dict(params),
                  summary_key=summary_key)
    row.update((k, v) for k, v in fields.items() if v is not None)
    state.setdefault("notices", []).append(row)
    if not read and reminds(_settings(store), state, key, _kind(kind), repo.get("me")):
        state.setdefault("notice_tray", []).append(row["id"])
    _retain(state)


def _text(key, lang, params):
    """t()/tn() with the row's params; a detail param is a Chinese message translated at this boundary."""
    if not isinstance(params, dict) or not all(isinstance(name, str) for name in params):
        raise ValueError("params")
    values = dict(params)
    if isinstance(values.get("detail"), str):
        values["detail"] = i18n.diagnostic(values["detail"], lang)
    if isinstance(i18n.CATALOGS[lang][key], dict):
        return i18n.tn(key, values.pop("n"), lang, **values)
    return i18n.t(key, lang, **values)


_PATTERNS = {}


def _pattern(template):
    """The stored Chinese template as a regex; each field matches any text (the shortest that fits)."""
    if template not in _PATTERNS:
        _PATTERNS[template] = re.compile("".join(re.escape(literal) + (f"(?P<{name}>.+?)" if name else "")
                                                 for literal, name, _, _ in Formatter().parse(template)), re.DOTALL)
    return _PATTERNS[template]


def _old_text(row, lang):
    """The text of a row written without text_key, in lang when it fits a known template of its kind."""
    text = row["text"]
    for key in OLD_TEXTS.get(row["kind"], ()):
        for source in (i18n.LANGS if key in OLD_IN_ANY_LANGUAGE else ("zh",)):
            match = _pattern(i18n.CATALOGS[source][key]).fullmatch(text)
            if match:
                return _text(key, lang, match.groupdict())
    return text


def _title(row, lang):
    if "title_key" in row:
        return _text(row["title_key"], lang, row.get("params", {}))
    title = row.get("title")
    if row["kind"] in TITLES and title == TITLES[row["kind"]]:
        return i18n.t(TITLE_KEYS[row["kind"]], lang)
    for key in OTHER_TITLES:
        if title == i18n.CATALOGS["zh"][key]:
            return i18n.t(key, lang)
    return title


def _summary(row, lang):
    summary = row.get("summary")
    if "summary_key" in row:
        return i18n.t(row["summary_key"], lang)
    if row["kind"] == "announcement" and isinstance(summary, str):
        for key in SUMMARY_KEYS:
            if any(summary == i18n.CATALOGS[source][key] for source in i18n.LANGS):
                return i18n.t(key, lang)
    return summary


def render(row, lang):
    """The row as shown in lang. Returns a new dict when it changes anything; never edits the stored row.

    text: text_key with params when the row has them, else an old Chinese text of a known kind, else as
    stored (an announcement's text is the admin's own words and never changes). title: title_key, else the
    kind's title when the stored one is the standard Chinese, else as stored. summary: summary_key, else a
    fixed announcement summary in any language. Never raises: a row it cannot read (unknown key, bad or
    missing params, old data without fields) comes back as stored."""
    try:
        shown = {"title": _title(row, lang),
                 "text": _text(row["text_key"], lang, row.get("params", {})) if "text_key" in row
                 else _old_text(row, lang)}
        if "summary" in row or "summary_key" in row:
            shown["summary"] = _summary(row, lang)
        if isinstance(row.get("analysis_error"), str):
            shown["analysis_error"] = i18n.diagnostic(row["analysis_error"], lang)
        changed = {k: v for k, v in shown.items() if row.get(k) != v}
    except Exception:   # 托盘气泡和通知中心都靠它：坏行原样显示，绝不抛出
        return row
    return dict(row, **changed) if changed else row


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
            if (row["id"] not in pending or row["read"] or row["at"] < cutoff
                    or not reminds(settings, state, row["key"], _kind(row["kind"]))):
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
        params = dict(name=name, label=_label(state, repo))
        add(store, state, repo, "member_joined", i18n.t("notice_member_joined", "zh", **params),
            text_key="notice_member_joined", params=params)


def reviewed(store, state, repo, before, after):
    key = group_key(repo)
    previous, current = roster_table(before), roster_table(after)
    old = {n.casefold() for n in Membership(before).active}
    active = {n.casefold() for n in Membership(after).active}
    names = state.get("joined_members", {}).get(key, [])
    removed = old - active
    names[:] = [n for n in names if n not in removed]
    for name, cells in current.items():
        if name.casefold() == repo["me"].casefold():
            continue
        if name.casefold() in active - old:
            joined(store, state, repo, name)
        match = re.fullmatch(r"已退出[（(](\d{4}-\d{2}-\d{2})[）)]", cells[0])  # i18n: wire
        if match and previous.get(name, ("",))[0] != cells[0]:
            if name.casefold() in names:
                names.remove(name.casefold())
            token = [name.casefold(), match[1]]
            seen = state.setdefault("departures", {}).setdefault(key, [])
            if token not in seen:
                seen.append(token)
                params = dict(name=name, date=match[1])
                add(store, state, repo, "member_left", i18n.t("notice_member_left", "zh", **params),
                    text_key="notice_member_left", params=params)
        # Muting or unmuting, as reviewed now: another member's own platform cell into or out of "已静音".
        was, now = previous.get(name, ("",))[0].startswith(MUTED), cells[0].startswith(MUTED)
        if was != now and name.casefold() in active:
            kind, text = (("member_muted", "notice_member_muted") if now
                          else ("member_unmuted", "notice_member_unmuted"))
            params = dict(name=name, label=_label(state, repo))
            add(store, state, repo, kind, i18n.t(text, "zh", **params), text_key=text, params=params)
