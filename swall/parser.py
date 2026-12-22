"""解析同一提交中的成员名单和信件。所有行号均从零起算。"""

from dataclasses import dataclass
import hashlib
import re
import unicodedata


@dataclass(frozen=True)
class FormatError:
    reason: str


@dataclass(frozen=True)
class Letter:
    sender: str
    to: tuple[str, ...]
    mention: str
    type: str
    reply_to: str
    body: str
    receipts: dict[str, bool]
    receipt_lines: dict[str, int]
    fingerprint: str


def valid_filename(name: str) -> bool:
    return bool(re.fullmatch(r"\d{8}-\d{4}-[^/\\]+\.md", name)) and not any(
        unicodedata.category(c) in {"Cc", "Cs"} for c in name
    )


def _cells(row: str) -> list[str]:
    row = row.strip()
    if not row.startswith("|") or not row.endswith("|"):
        return []
    return [cell.strip() for cell in row[1:-1].split("|")]


DEPARTED = "已退出"  # i18n: wire
NOT_JOINED = "待填"  # i18n: wire
# A member who muted the group: "已静音（YYYY-MM-DD）" in their own platform cell (set_member_cell). Still a member, who
# gets and sends letters; not one others write to by default, @mention or wait for once it is in effect (Membership).
MUTED = "已静音"  # i18n: wire
MEMBER_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def parse_roster(text: str) -> set[str]:
    return set(roster_table(text))


def parse_departed(text: str) -> set[str]:
    """平台一格以“已退出”开头的成员。他们仍是合法名字，旧信照常解析。"""
    return {name for name, cells in roster_table(text).items() if cells[0].startswith(DEPARTED)}


def parse_absent(text: str) -> set[str]:
    """不在群里的成员：已退出的，和平台还是“待填”（还没入群、没装安全墙）的。
    他们不是默认收件人：发给他们的信没人勾回执，永远归档不了。"""
    return {name for name, cells in roster_table(text).items() if cells[0].startswith((DEPARTED, NOT_JOINED))}


def last_to_read(receipts, me, absent=()):
    """Whether ticking me's receipt moves the letter to archive/: everyone else on it has read it, but those not waited
    for (Membership.skip: not in the group, or muted). The one rule for the receipt commit (send._approved), a farewell
    (farewell.plan) and what the pages say beforehand."""
    return all(mark for who, mark in receipts.items() if who != me and who not in absent)


class Membership:
    """Who is in a group, from one reading of its roster (contracts.md), for every place that asks (send, sendcli, the
    scan, history, the windows, farewell, invitations): one rule, not one in each.

    - roster: the names, in the roster's order (names); departed: "已退出"; not_joined: "待填"; absent: both of them.
    - muted: listed as "已静音" and in effect (muted, the group's state.muted, refresh_muted): one that another member
      put in is not, until this device has reviewed it.
    - active: in the group (roster - absent), the muted ones too: they get letters, send them, are written to when
      chosen, and a reply to one of theirs goes to them.
    - skip: absent and muted: not a default recipient (a new letter, "everyone", the others of a reply to all), not
      @mentioned, not waited for (a letter's read receipts, archiving).
    state(name): "active", "muted", "not_joined" or "departed" (None for a name not on the roster)."""

    def __init__(self, text, muted=()):
        table = roster_table(text)
        self.names = list(table)
        self.roster = set(table)
        self.departed = {name for name, cells in table.items() if cells[0].startswith(DEPARTED)}
        self.not_joined = {name for name, cells in table.items() if cells[0].startswith(NOT_JOINED)}
        self.absent = self.departed | self.not_joined
        self.listed_muted = {name for name, cells in table.items() if cells[0].startswith(MUTED)}
        self.muted = self.listed_muted & set(muted or ())
        self.active = self.roster - self.absent
        self.skip = self.absent | self.muted

    def state(self, name):
        if name not in self.roster:
            return None
        return ("departed" if name in self.departed else "not_joined" if name in self.not_joined
                else "muted" if name in self.muted else "active")

    def everyone(self, me):
        """A new letter's default recipients, and what "everyone" (全体) is: the others in the group, in the roster's
        order, but those in skip."""
        return [name for name in self.names if name != me and name not in self.skip]


def membership(state, key, text):
    """Membership of the group key's roster text, with the group's muted members in effect (state.muted[key])."""
    table = (state or {}).get("muted")
    names = table.get(key) if isinstance(table, dict) else None
    return Membership(text, muted=names if isinstance(names, list) else ())


def effective_muted(text, before, pending):
    """What refresh_muted writes, worked out without writing it (the scan needs it before its letters, and writes it
    when it is through): before, the names in effect so far."""
    try:
        listed = Membership(text).listed_muted
    except ValueError:
        listed = set()
    return sorted(listed.intersection(before if isinstance(before, list) else ()) if pending else listed)


def refresh_muted(state, key, text, pending):
    """The one writer of state.muted[key]: who has muted the group, in effect on this device (design §4.3). text: the
    group's roster as last checked; pending: that roster has a change still to be reviewed (a warning on contracts.md,
    or the whole first review). Not pending: everyone listed as muted. Pending: only those muted already and still
    listed. A mute that someone pushed takes effect once this device has reviewed it (another member's mute, forged,
    never stops this device writing to them or waiting for them unseen), an unmute at once (written to and waited for
    again: no harm). The roster unreadable, nobody is. Called when a scan has checked a commit, after a warning is
    acknowledged (scan.ack), and after this device pushed its own mute or unmute (bridgeadmin.mute). Returns the names."""
    table = state.get("muted") if isinstance(state.get("muted"), dict) else None
    names = effective_muted(text, table.get(key) if table is not None else None, pending)
    if names:
        if table is None:
            table = state["muted"] = {}
        table[key] = names
    elif table is not None:   # nobody muted: no table made for nothing
        table.pop(key, None)
    return names


def muted_here(state, key, me=None):
    """Whether this device's user (me; else the one the group's last scan read for: scan_inputs) has muted the group
    key, in effect (refresh_muted): letters still come, but nothing reminds of them or waits for them here."""
    if me is None:
        record = ((state or {}).get("repos") or {}).get(key)
        me = record.get("scan_inputs", {}).get("me") if isinstance(record, dict) else None
    table = (state or {}).get("muted")
    names = table.get(key) if isinstance(table, dict) else None
    return isinstance(me, str) and isinstance(names, list) and me in names


def reply_defaults(letter, me, members):
    """Who a reply to letter goes to by default, as me, the group's Membership: (reply_default, reply_all_default).
    The one rule for the history rows the windows read, the review window (send.make_preview) and the command line
    (sendcli). No other fallback: when the sender has left (or never joined) there is no plain reply, only to all.

    - reply_default: the sender, muted or not (a reply to a muted member's letter goes to them); [] when absent.
    - reply_all_default: that, and the letter's other recipients but me and those in skip.
    A letter of me's own, for both: its recipients but those in skip (the others of a reply to all, as on anyone's
    letter: one who has muted the group since is not written to by default, design §4.3); when that leaves nobody
    (it went to muted members only), its recipients still in the group, as a reply to a muted member's letter goes to
    them."""
    if letter.sender == me:
        mine = [name for name in letter.to if name != me and name not in members.absent]
        mine = [name for name in mine if name not in members.skip] or mine
        return mine, list(mine)
    first = [] if letter.sender in members.absent else [letter.sender]
    return first, first + [name for name in letter.to if name != me and name not in members.skip and name not in first]


def roster_table(text: str) -> dict[str, tuple[str, ...]]:
    """按名单顺序返回 名字 -> 其余各格（第一格是平台）。"""
    return _roster_rows(text)[0]


def _roster_rows(text):
    lines = text.removeprefix("\ufeff").splitlines()
    headings = [i for i, line in enumerate(lines)
                if re.fullmatch(r"##\s+成员名单(?:\s*[（(].*?[)）])?\s*", line)]  # i18n: letter
    if len(headings) != 1:
        raise ValueError("contracts.md 需要唯一的“成员名单”章节")
    start = headings[0] + 1
    end = next((i for i in range(start, len(lines)) if re.match(r"^#{1,2}\s", lines[i])),
               len(lines))
    for index in range(start, end - 1):
        header = _cells(lines[index])
        if len(header) < 2 or header[0] not in {"名字", "用户名", "GitHub 用户名"} or header[1] != "平台":  # i18n: wire
            continue
        separators = _cells(lines[index + 1])
        if len(separators) != len(header) or not all(re.fullmatch(r":?-+:?", s) for s in separators):
            raise ValueError("成员名单表格的分隔行无效")
        names = {}
        for line in lines[index + 2:end]:
            if not line.lstrip().startswith("|"):
                break
            row = _cells(line)
            if len(row) != len(header) or not row[0] or row[0] in names:
                raise ValueError("成员名单表格含无效或重复的名字")
            # 名字会用于 GitHub @ 评论；一格只能表示一个账号。
            if not MEMBER_NAME.fullmatch(row[0]):
                raise ValueError("成员名单含无效的 GitHub 用户名")
            names[row[0]] = tuple(row[1:])
        if names:
            return names, index + 2 + len(names)
        break
    raise ValueError("成员名单表格不存在或为空")


def invite_row(raw, login, *, allow_existing=False, platform=NOT_JOINED):
    """沿用解析器定位名单，保留换行、BOM、附加列及名单以外的字节。"""
    if not isinstance(login, str) or not MEMBER_NAME.fullmatch(login):
        raise ValueError("无效的 GitHub 用户名")
    text = raw.decode("utf-8")
    names, end = _roster_rows(text)
    if not platform or not platform.isprintable() or "|" in platform:
        raise ValueError("平台无效")
    lines = text.splitlines(keepends=True)
    matches = [i for i, name in enumerate(names) if name.casefold() == login.casefold()]
    if len(matches) > 1:
        raise ValueError("成员名单存在大小写重复的身份")
    if matches:
        index = end - len(names) + matches[0]
        if platform != NOT_JOINED and _cells(lines[index])[1].startswith((DEPARTED, NOT_JOINED)):
            cells = lines[index].split("|")
            cells[2] = f" {platform} "
            lines[index] = "|".join(cells)
            return "".join(lines).encode("utf-8")
        if allow_existing:
            return raw
        raise ValueError("成员已在名单中")
    last = lines[end - 1]
    ending = last[len(last.splitlines()[0]):]
    columns = [login, platform] + [""] * (len(next(iter(names.values()))) - 1)
    row = "| " + " | ".join(columns) + " |"
    if ending:
        lines.insert(end, row + ending)
    else:
        previous = lines[end - 2]
        lines.insert(end, previous[len(previous.splitlines()[0]):] + row)
    return "".join(lines).encode("utf-8")


def set_member_cell(raw, me, cell):
    """The roster (contracts.md, bytes) with only me's platform cell written as cell: muting, unmuting, leaving
    (farewell.mark_departed). Every other byte stays (line endings, a BOM, other columns, the rest of the file); read
    again afterwards: the same names, the same other rows, me's cell as given, else ValueError. invite_row adds a row
    or fills one that waits (待填) or has left (已退出); this rewrites one that is there."""
    if not isinstance(cell, str) or not cell.strip() or not cell.isprintable() or "|" in cell:
        raise ValueError("平台无效")
    cell = cell.strip()
    text = raw.decode("utf-8")
    before = roster_table(text)
    if me not in before:
        raise ValueError("在 contracts.md 里找不到唯一的本人名单行")
    rows = text.split("\n")
    # Only in the roster section (found as roster_table finds it): a row of the same name elsewhere is not it.
    heads = [i for i, row in enumerate(rows)
             if re.fullmatch(r"##\s+成员名单(?:\s*[（(].*?[)）])?\s*", row.rstrip("\r").removeprefix("\ufeff"))]  # i18n: letter
    if len(heads) != 1:
        raise ValueError("contracts.md 需要唯一的“成员名单”章节")
    end = next((i for i in range(heads[0] + 1, len(rows)) if re.match(r"^#{1,2}\s", rows[i])), len(rows))
    pattern = re.compile(r"^(\s*\|\s*" + re.escape(me) + r"\s*\|)([^|]*)(\|.*)$")
    hits = [i for i in range(heads[0] + 1, end) if pattern.match(rows[i].rstrip("\r"))]
    if len(hits) != 1:
        raise ValueError("在 contracts.md 里找不到唯一的本人名单行")
    index = hits[0]
    ending = "\r" if rows[index].endswith("\r") else ""
    head, _, tail = pattern.match(rows[index].rstrip("\r")).groups()
    rows[index] = f"{head} {cell} {tail}{ending}"
    result = "\n".join(rows)
    after = roster_table(result)
    if (after.keys() != before.keys() or after[me][0] != cell or after[me][1:] != before[me][1:]
            or any(after[name] != cells for name, cells in before.items() if name != me)):
        raise ValueError("修改名单后核对失败，已取消")
    return result.encode("utf-8")


def parse_header(lines, roster, *, memo=False):
    """信头验证也用于匹配往来信；正文和回执里的名字不参与匹配。"""
    if lines[0] != "---":
        return FormatError("第一行必须为 ---")
    try:
        end_header = lines.index("---", 1)
    except ValueError:
        return FormatError("信头缺少结束行 ---")
    fields = {}
    for i in range(1, end_header):
        field = re.fullmatch(r"([a-z_]+):(?:[ \t]+(.*)|)", lines[i])
        if field is None:
            return FormatError(f"第 {i + 1} 行信头格式无效")
        key, value = field.groups()
        if key not in {"from", "to", "mention", "type", "reply_to"}:
            return FormatError(f"第 {i + 1} 行含未知信头字段")
        if key in fields:
            return FormatError(f"信头字段 {key} 重复")
        fields[key] = (value or "").strip(" \t")

    sender = fields.get("from", "")
    if not sender or sender not in roster:
        return FormatError("from 必须是成员名单中的一个名字")
    recipients = tuple(s.strip(" \t") for s in fields.get("to", "").split(","))
    if any(not name or name not in roster for name in recipients):
        return FormatError("to 中的每个名字都必须在成员名单内")
    if (sender in recipients and not memo) or len(set(recipients)) != len(recipients):
        return FormatError("to 不得包含发件人或重复名字")
    mention = fields.get("mention", "是")  # i18n: wire
    if mention not in {"是", "否"}:  # i18n: wire
        return FormatError("mention 只允许“是”或“否”")
    kind = fields.get("type", "")
    if kind not in {"交接", "提问", "回复", "请求", "闲聊"}:  # i18n: wire
        return FormatError("type 只允许交接、提问、回复、请求、闲聊")
    reply_to = fields.get("reply_to", "")
    if (kind == "回复" or reply_to) and not valid_filename(reply_to):  # i18n: wire
        return FormatError("reply_to 需要一个合法信件文件名")
    return end_header, fields, recipients


_RECEIPT_HEADING = re.compile(rb"^" + "## 已读确认".encode() + rb"[ \t\r]*$", re.MULTILINE)  # i18n: letter
_UNCHECKED_LINE = re.compile(rb"^- \[ \] [A-Za-z0-9][A-Za-z0-9_-]*[ \t\r]*$", re.MULTILINE)


def same_except_ticks(old, new) -> bool:
    """Compare bytes or mapped blobs without copying the letter body."""
    with memoryview(old) as before, memoryview(new) as after:
        if len(before) != len(after):
            return False
        headings = _RECEIPT_HEADING.finditer(old)
        heading = next(headings, None)
        if heading is None or next(headings, None) is not None:
            return before == after
        start = 0
        for line in _UNCHECKED_LINE.finditer(old, heading.end()):
            mark = line.start() + 3
            if after[mark] == ord("x"):
                if before[start:mark] != after[start:mark]:
                    return False
                start = mark + 1
        return before[start:] == after[start:]


def parse_letter(filename: str, text: str, roster: set[str], *, legacy: bool = False, memo=False) -> Letter | FormatError:
    """legacy=True 只给 history 显示 archive/ 里的信用：协议加“## 已读确认”之前归档的旧信
    完全没有这一节，按全员已读处理，其余格式要求不变。扫描、发送、交接都不用它。"""
    if not valid_filename(filename):
        return FormatError("信件文件名无效")
    text = text.removeprefix("\ufeff")
    if "\r" in text.replace("\r\n", ""):
        return FormatError("换行只允许 LF 或 CRLF")
    # 只按 LF 切行，保留原始 CR，用于正文、指纹及精确修改回执。
    raw = text.split("\n")
    lines = [line.removesuffix("\r") for line in raw]
    header = parse_header(lines, roster, memo=memo)
    if isinstance(header, FormatError):
        return header
    end_header, fields, recipients = header

    headings = [i for i, line in enumerate(lines) if line.rstrip() == "## 已读确认"]  # i18n: letter
    if legacy and not headings:
        body = "\n".join(raw[end_header + 1:])
        digest = hashlib.sha256((filename + text).encode("utf-8")).hexdigest()
        return Letter(fields["from"], recipients, fields.get("mention", "是"), fields["type"],  # i18n: wire
                      fields.get("reply_to", ""), body, {name: True for name in recipients}, {}, digest)
    if len(headings) != 1 or headings[0] <= end_header:
        return FormatError("信头之后需要唯一的“## 已读确认”")
    heading = headings[0]
    receipts = {}
    receipt_lines = {}
    for i in range(heading + 1, len(lines)):
        line = lines[i].rstrip()
        if not line:
            continue
        receipt = re.fullmatch(r"- \[([ x])\] (.+)", line)
        if receipt is None:
            return FormatError(f"第 {i + 1} 行无效，已读确认后只允许空行和回执")
        mark, name = receipt.groups()
        if name in receipts or name not in recipients:
            return FormatError(f"第 {i + 1} 行回执重复或不属于收件人")
        receipts[name] = mark == "x"
        receipt_lines[name] = i
    if receipts.keys() != set(recipients):
        return FormatError("回执名单必须与 to 完全相同")

    body = "".join(line + "\n" for line in raw[end_header + 1:heading])
    prefix = "".join(line + "\n" for line in raw[:heading])
    digest = hashlib.sha256((filename + prefix).encode("utf-8")).hexdigest()
    return Letter(fields["from"], recipients, fields.get("mention", "是"), fields["type"],  # i18n: wire
                  fields.get("reply_to", ""), body, receipts, receipt_lines, digest)
