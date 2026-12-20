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
    """Whether ticking me's receipt moves the letter to archive/: everyone else on it (not absent) has read it. The one
    rule for the receipt commit (send._approved), a farewell (farewell.plan) and what the pages say beforehand."""
    return all(mark for who, mark in receipts.items() if who != me and who not in absent)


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
