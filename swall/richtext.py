"""把审核正文转换为纯数据。解析器不解释 HTML、URL 或文件路径。"""
import itertools
import re
import unicodedata


_HEADING = re.compile(r"^(#{1,3})[ \t]+(.*)$")
_LIST = re.compile(r"^([ \t]*)(?:[-+*]|([0-9]{1,9})[.)])[ \t]+(.*)$")
_LEVELS = 3  # how deep a list is drawn inside others; deeper ones are drawn at this level
_FENCE = re.compile(r"^(`{3,}|~{3,})[^`]*$")
_RULE = re.compile(r"^(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})$")
_INLINE = re.compile(
    r"`(?P<code>[^`\n]+)`"
    r"|\*\*(?P<bold>[^*\n]+)\*\*"
    r"|(?<!\w)__(?P<strong>[^_\n]+)__(?!\w)"
    r"|(?<!!)\[(?P<label>[^\[\]\n]+)\]\((?P<url>(?:[^()\s]|\([^()\s]*\))+)\)"
)
# 除 Cf 类（零宽、双向控制、标签字符等）以外，其余 Default_Ignorable_Code_Point：浏览器同样画不出东西。
_IGNORABLE = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2065\u3164\ufe00-\ufe0f\uffa0\ufff0-\ufff8"  # i18n: wire
                        "\U000e0000-\U000e0fff]")


def _inlines(text, bold=False):
    spans = []
    end = 0

    def append(value, is_code=False):
        if value:
            spans.append({"text": value, "bold": bold, "code": is_code})

    for match in _INLINE.finditer(text):
        append(text[end:match.start()])
        if match["code"] is not None:
            append(match["code"], True)
        elif match["bold"] is not None or match["strong"] is not None:
            spans.extend(_inlines(match["bold"] or match["strong"], True))
        else:
            append(f'{match["label"]} ({match["url"]})')
        end = match.end()
    append(text[end:])
    return spans


def _bullet(line, parents):
    """(indent, first number or None, text) of a line that is a list item, or None. Four columns in and more, only
    inside a list (parents: the indents of the items around it)."""
    match = None if _RULE.fullmatch(line) else _LIST.fullmatch(line)
    if not match:
        return None
    indent = len(match[1].expandtabs(4))
    return (indent, match[2] and int(match[2]), match[3]) if indent < 4 or parents else None


def parse(markdown):
    """The blocks of the text. A list has "level" (1 to _LEVELS) when it is inside another one, and "start" when its
    numbers do not begin at 1: an indented or blank line in between ends a list block, the next one goes on from it."""
    lines = markdown.replace("\r\n", "\n").split("\n")
    blocks = []
    paragraph = []
    parents = []

    def flush():
        if paragraph:
            blocks.append({"type": "paragraph", "inlines": _inlines("\n".join(paragraph))})
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        fence = _FENCE.fullmatch(line)
        heading = _HEADING.fullmatch(line)
        bullet = _bullet(line, parents)
        if line.strip() and not line[0].isspace() and not bullet:
            parents.clear()
        if not line.strip():
            flush()
        elif fence:
            flush()
            delimiter = fence[1]
            code = []
            while i < len(lines):
                content = lines[i]
                i += 1
                close = content.rstrip(" \t")
                if len(close) >= len(delimiter) and close.strip(delimiter[0]) == "":
                    break
                code.append(content)
            blocks.append({"type": "code", "text": "\n".join(code)})
        elif heading:
            flush()
            blocks.append({"type": "heading", "level": len(heading[1]), "inlines": _inlines(heading[2])})
        elif _RULE.fullmatch(line):
            flush()
            blocks.append({"type": "rule"})
        elif bullet:
            flush()
            indent, start, text = bullet
            while parents and parents[-1] >= indent:
                parents.pop()
            level = min(len(parents), _LEVELS)
            parents.append(indent)
            ordered = start is not None
            items = [_inlines(text)]
            while i < len(lines):
                following = _bullet(lines[i], parents)
                if not following or following[0] != indent or (following[1] is not None) != ordered:
                    break
                items.append(_inlines(following[2]))
                i += 1
            blocks.append({"type": "list", "ordered": ordered, "items": items,
                           **({"level": level} if level else {}), **({"start": start} if ordered and start != 1 else {})})
        elif line.startswith(">"):
            flush()
            quoted = [line[1:].removeprefix(" ")]
            while i < len(lines) and lines[i].startswith(">"):
                quoted.append(lines[i][1:].removeprefix(" "))
                i += 1
            blocks.append({"type": "quote", "inlines": _inlines("\n".join(quoted))})
        else:
            paragraph.append(line)
    flush()
    return blocks


def _plain(spans):
    return "".join(span["text"] for span in spans)


def visible(text):
    """去掉画出来什么都看不见的字符：Cf 类（零宽、双向控制、标签字符等）、制表和换行以外的控制字符，
    以及其余默认可忽略字符。"""
    return "".join(c for c in _IGNORABLE.sub("", text) if c in "\t\n" or unicodedata.category(c) not in ("Cf", "Cc"))


def drawn_text(markdown):
    """审核窗口画出来的正文（parse 的块，由 chat.js renderSafeBlocks 显示）拼回的纯文本。
    parse 不留的不收，例如代码围栏开头那行的信息串。看不见的字符另用 visible 去掉。"""
    parts = []
    for block in parse(markdown):
        kind = block["type"]
        if kind == "code":
            parts.append(block["text"])
        elif kind == "rule":
            parts.append("---")
        elif kind == "list":
            margin = "  " * block.get("level", 0)
            marks = (f"{n}." if block["ordered"] else "-" for n in itertools.count(block.get("start", 1)))
            parts.append("\n".join(f"{margin}{mark} {_plain(item)}" for mark, item in zip(marks, block["items"])))
        elif kind == "quote":
            parts.append("\n".join("> " + line for line in _plain(block["inlines"]).split("\n")))
        else:
            parts.append(_plain(block["inlines"]))
    return "\n\n".join(parts)
