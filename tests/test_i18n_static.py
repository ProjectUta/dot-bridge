"""Static checks for the v2 interface languages (sidebar, chat card, setup).

Two kinds of findings:
- errors: a catalog or a named table that is not complete in zh/en/ja, a key that is used but missing or built
  by joining strings, HTML whose default text differs from the catalog's zh value, a page that does not load
  every catalog, an exemption marker that is unknown or not paired. Always fail.
- violations: CJK text in page scripts or HTML outside the catalogs, the named tables, wire values and marked
  exemptions. The suite holds the whole tree to the strict mode: there are none.

Run as a script while working on a part:
  python tests/test_i18n_static.py                       list every violation, exit 0 unless there are errors
  python tests/test_i18n_static.py --range drawer.js:"/* ====== 邀请成员面板"..."/* ====== 退出群二次确认卡"
  python tests/test_i18n_static.py --range chat.js:120-480 --range chat.html:1-200
  python tests/test_i18n_static.py --strict              every violation fails
A range is FILE:START..END, START and END each a line number or text found on a line: START's line is in the
range, END's line is not (END may be EOF). FILE:START-END takes two line numbers and includes both lines.

Exemptions in page scripts, read from comments only:
- a line with the comment "// i18n: <reason>": "preview" (sample content of the browser preview) and "model"
  (model output or a prompt) let the whole line through; "wire" lets through only the wire values of i18n.js's
  WIRE table and "lang-name" only the names 中文 and 日本語, so other text on the same line is still reported;
- a block between "/* i18n-exempt-begin: <reason> ... */" and "/* i18n-exempt-end */", with the same reasons;
  it lets all of its text through, whatever the reason.
  A begin without its end, an end without a begin, a begin inside a block or an unknown reason is an error.
In HTML: data-i18n, data-i18n-attr, data-i18n-js (the page script rewrites the element) or
data-i18n-exempt="<reason>" (the element itself, not its children; a reason lets through what it does on a line
of a script, and an unknown or missing one is an error).
"""
import ast
import contextlib
import html.parser
import io
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "swall" / "web" / "v2"
CATALOG_DIR = WEB / "i18n"
PAGES = ("drawer.html", "chat.html", "setup.html")
SCRIPTS = ("drawer.js", "chat.js", "mock.js", "setup.js", "devices.js", "i18n.js", "handoff_dialog.js",
           "group_tags.js", "workdir_field.js", "discovered.js", "rules_dialog.js", "remote.js")
LANGS = ("zh", "en", "ja")
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]")
KANA_HAN = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN = re.compile(r"[A-Za-z]")
PLACEHOLDER = re.compile(r"\{([a-zA-Z0-9_]+)\}")
KEY_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
REASONS = ("wire", "lang-name", "preview", "model")
LINE_MARK = re.compile(r"//\s*i18n:\s*([\w-]*)")
BLOCK_BEGIN = re.compile(r"/\*\s*i18n-exempt-begin\b:?\s*([\w-]*)")
BLOCK_END = re.compile(r"/\*\s*i18n-exempt-end\b")
LANG_NAMES = frozenset({"中文", "日本語"})
# A string that names a catalog key ("shell.settings_title"), or starts one and is joined to more text.
KEY_LITERAL = re.compile(r"^([a-z][a-z0-9_]*)\.([a-z][a-z0-9_]*)$")
KEY_START = re.compile(r"^([a-z][a-z0-9_]*)\.([a-z0-9_]*)$")
FILE_SUFFIXES = {"js", "html", "css", "json", "md", "png", "svg", "ico", "txt", "py"}
# Tables that already carry zh/en/ja (kept in place, and checked like the catalogs: check_tables).
NAMED_TABLES = {
    "drawer.js": ("var UPGRADE_STRINGS = {", "var APP_UPDATE_STRINGS = {", "var PIN_STRINGS = {",
                  "var WINDOW_STRINGS = {"),
    "chat.js": ("var WINDOW_STRINGS = {",),
    "setup.js": ("var STRINGS = {",),
    "devices.js": ("var STRINGS = {",),
    "mock.js": ("var dict = {",),
}
# Texts of these tables that are right in two languages: Japanese like the Chinese, or like the English.
TABLE_SAME_OK = frozenset({"更新", "更新中…", "（空）", "保存中…",
                           "v{version}", "Git", "GitHub CLI (gh)"})
TABLE_TOKEN = re.compile(r"""\s+|//[^\n]*|/\*.*?\*/|(?P<text>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')"""
                         r"""|(?P<name>[A-Za-z_$][\w$]*)|(?P<mark>.)""", re.DOTALL)
JS_ESCAPE = re.compile(r"\\(?:u\{([0-9a-fA-F]{1,6})\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|.)", re.DOTALL)
KEY_CALL = re.compile(r"""\b(?:T|TN|parts|has)\(\s*["']([a-z][a-z0-9_]*\.[a-z][a-z0-9_]*)["']"""
                      r"""|\bfill\([^,()]+,\s*["']([a-z][a-z0-9_]*\.[a-z][a-z0-9_]*)["']""")
TEXT_ATTRS = ("title", "aria-label", "placeholder", "alt", "label", "aria-description", "aria-roledescription",
              "aria-placeholder", "aria-valuetext")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
KEYWORDS_BEFORE_REGEX = {"return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void", "throw",
                         "instanceof", "yield", "await"}


# ---------------------------------------------------------------- JS


def js_tokens(src):
    """Yields (kind, text, line, end_line, start, end) for strings, templates, regexes and comments. A template's
    text is its literal parts; the code inside its ${...} is tokenized too, right after the template."""
    i, n, line = 0, len(src), 1
    prev = ""  # last significant token: "id", "num", ")", "]", "}" or "op"
    while i < n:
        c = src[i]
        if c == "\n":
            line += 1
            i += 1
            continue
        if c in " \t\r":
            i += 1
            continue
        if src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j == -1 else j
            yield "comment", src[i:j], line, line, i, j
            i = j
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j == -1 else j + 2
            text = src[i:j]
            yield "comment", text, line, line + text.count("\n"), i, j
            line += text.count("\n")
            i = j
            continue
        if c in "'\"":
            j, start = i + 1, line
            while j < n and src[j] != c:
                if src[j] == "\\":
                    j += 1
                elif src[j] == "\n":
                    break
                j += 1
            yield "string", src[i + 1:j], start, line, i, j + 1
            i = j + 1
            prev = "id"
            continue
        if c == "`":
            j, start = i + 1, line
            parts, exprs = [], []
            seg = j
            while j < n:
                ch = src[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "`":
                    break
                if src.startswith("${", j):
                    parts.append(src[seg:j])
                    try:
                        close = balanced_end(src, j + 1)
                    except ValueError:
                        close = n
                    exprs.append((j + 2, close - 1))
                    j = seg = close
                    continue
                j += 1
            parts.append(src[seg:j])
            line = start + src.count("\n", i, min(j, n))
            yield "template", "".join(parts), start, line, i, j + 1
            for a, b in exprs:
                shift = start + src.count("\n", i, a) - 1
                for kind, text, first, last, s, e in js_tokens(src[a:b]):
                    yield kind, text, first + shift, last + shift, s + a, e + a
            i = j + 1
            prev = "id"
            continue
        if c == "/":
            if prev in ("", "op"):
                j, in_class = i + 1, False
                while j < n and src[j] != "\n":
                    if src[j] == "\\":
                        j += 2
                        continue
                    if src[j] == "[":
                        in_class = True
                    elif src[j] == "]":
                        in_class = False
                    elif src[j] == "/" and not in_class:
                        break
                    j += 1
                yield "regex", src[i + 1:j], line, line, i, j + 1
                j += 1
                while j < n and (src[j].isalnum() or src[j] == "_"):
                    j += 1
                i = j
                prev = "id"
                continue
            i += 1
            prev = "op"
            continue
        m = re.compile(r"[A-Za-z_$][\w$]*").match(src, i)
        if m:
            word = m.group(0)
            prev = "op" if word in KEYWORDS_BEFORE_REGEX else "id"
            i = m.end()
            continue
        if c.isdigit():
            m = re.compile(r"[\d.xXa-fA-F_eEn]+").match(src, i)
            i = m.end()
            prev = "num"
            continue
        prev = c if c in ")]}" else "op"
        i += 1


def balanced_end(src, start):
    """Index just after the object literal that opens at src[start] == '{' (strings and comments skipped)."""
    depth = 0
    i, n = start, len(src)
    while i < n:
        c = src[i]
        if c in "'\"`":
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == "\\" else 1
            i = j + 1
            continue
        if src.startswith("//", i):
            i = src.find("\n", i)
            if i == -1:
                break
            continue
        if src.startswith("/*", i):
            i = src.find("*/", i)
            if i == -1:
                break
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unbalanced object literal")


def unescaped(text):
    """The text of a string or template with its \\u and \\x escapes read; other escapes stay as written."""
    return JS_ESCAPE.sub(lambda m: chr(int(m[m.lastindex], 16)) if m.lastindex else m[0], text)


def line_spans(src, markers):
    """(first, last) line numbers of each named table."""
    spans = []
    for marker in markers:
        at = src.find(marker)
        if at == -1:
            continue
        brace = src.index("{", at)
        end = balanced_end(src, brace)
        spans.append((src.count("\n", 0, at) + 1, src.count("\n", 0, end) + 1))
    return spans


def exemptions(src):
    """(lines inside exemption blocks, {line: reason} of line markers, errors [(line, message)]), read from the
    script's comments only: a marker inside a string is text like any other."""
    blocks, marks, errors = set(), {}, []
    opened = None
    for kind, text, start, end, _a, _b in js_tokens(src):
        if kind != "comment":
            continue
        begin, close, mark = BLOCK_BEGIN.match(text), BLOCK_END.match(text), LINE_MARK.match(text)
        if begin:
            if begin.group(1) not in REASONS:
                errors.append((start, f"exemption reason {begin.group(1)!r} is not one of {', '.join(REASONS)}"))
            if opened is not None:
                errors.append((start, f"i18n-exempt-begin inside the block begun on line {opened}"))
            else:
                opened = start
        elif close:
            if opened is None:
                errors.append((start, "i18n-exempt-end without an i18n-exempt-begin"))
            else:
                blocks.update(range(opened, end + 1))
                opened = None
        elif mark:
            if mark.group(1) in REASONS:
                marks[start] = mark.group(1)
            else:
                errors.append((start, f"i18n marker reason {mark.group(1)!r} is not one of {', '.join(REASONS)}"))
    if opened is not None:
        errors.append((opened, "i18n-exempt-begin without an i18n-exempt-end; nothing after it is exempt"))
    return blocks, marks, errors


def lets_through(reason, text, wire):
    """True when a marker with this reason covers the text."""
    if reason == "wire":
        return text in wire
    if reason == "lang-name":
        return text in LANG_NAMES
    return reason in REASONS


def wire_values(src=None):
    """The wire values the WIRE table of i18n.js knows: the only text "// i18n: wire" lets through."""
    src = (WEB / "i18n.js").read_text("utf-8") if src is None else src
    at = src.find("var WIRE = {")
    if at == -1:
        return frozenset()
    brace = src.index("{", at)
    table = src[brace:balanced_end(src, brace)]
    return frozenset(text for kind, text, *_ in js_tokens(table) if kind == "string" and not KEY_LITERAL.match(text))


def scan_js(name, src, wire=None):
    """Violations of one page script: [(line, kind, text)]. wire: the known wire values (default: i18n.js's)."""
    wire = wire_values() if wire is None else wire
    tables = line_spans(src, NAMED_TABLES.get(name, ()))
    blocks, marks, _errors = exemptions(src)
    found = []
    for kind, text, start, end, _a, _b in js_tokens(src):
        if kind in ("string", "template"):
            text = unescaped(text)
        if kind == "comment" or not CJK.search(text):
            continue
        if any(a <= start and end <= b for a, b in tables):
            continue
        lines = range(start, end + 1)
        if any(number in blocks for number in lines):
            continue
        # wire and lang-name cover a whole string, not a template or a regex
        value = text if kind == "string" else None
        if any(lets_through(marks[number], value, wire) for number in lines if number in marks):
            continue
        found.append((start, kind, text))
    return found


def used_keys_js(src, namespaces=()):
    """Catalog keys the script names: in T("ns.key"), TN, parts, has and fill calls outside comments, and any
    string that is exactly "<namespace>.<key>" for a namespace in namespaces (keys kept in constants and state)."""
    code = list(src)
    keys = set()
    for kind, text, _line, _end_line, start, end in js_tokens(src):
        if kind == "comment":
            code[start:end] = " " * (end - start)
            continue
        literal = KEY_LITERAL.match(text) if kind in ("string", "template") else None
        if literal and literal.group(1) in namespaces and literal.group(2) not in FILE_SUFFIXES:
            if kind == "string" or "${" not in src[start:end]:
                keys.add(text)
    return keys | {m.group(1) or m.group(2) for m in KEY_CALL.finditer("".join(code))}


def joined_keys(src, namespaces):
    """[(line, text)] of strings that start a catalog key and are joined to more text ("common.risk_" + level, or
    a template with ${...}): keys are written in full, so that every key the code can use is checked."""
    found = []
    for kind, text, line, _end_line, start, end in js_tokens(src):
        head = KEY_START.match(text) if kind in ("string", "template") else None
        if not head or head.group(1) not in namespaces:
            continue
        joined = src[end:end + 200].lstrip().startswith("+") or src[max(0, start - 200):start].rstrip().endswith("+")
        if joined or (kind == "template" and "${" in src[start:end]):
            found.append((line, text))
    return found


# ---------------------------------------------------------------- HTML


class _Element:
    def __init__(self, tag, attrs, line, parent):
        self.tag, self.attrs, self.line, self.parent = tag, dict(attrs), line, parent
        self.children, self.texts = [], []


class _PageParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Element("#root", [], 0, None)
        self.current = self.root
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        el = _Element(tag, attrs, self.getpos()[0], self.current)
        self.current.children.append(el)
        if tag == "script" and el.attrs.get("src"):
            self.scripts.append(el.attrs["src"])
        if tag not in VOID:
            self.current = el

    def handle_startendtag(self, tag, attrs):
        el = _Element(tag, attrs, self.getpos()[0], self.current)
        self.current.children.append(el)

    def handle_endtag(self, tag):
        node = self.current
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.current = node.parent

    def handle_data(self, data):
        if data.strip():
            self.current.texts.append((self.getpos()[0], data))


def parse_page(src):
    parser = _PageParser()
    parser.feed(src)
    parser.close()
    return parser


def _walk(el):
    for child in el.children:
        yield child
        yield from _walk(child)


def _attr_keys(spec):
    out = {}
    for pair in (spec or "").split(";"):
        if ":" in pair:
            attr, key = pair.split(":", 1)
            if attr.strip() and key.strip():
                out[attr.strip()] = key.strip()
    return out


def scan_html(name, src, catalogs, wire=None):
    """(violations, errors, used keys, scripts) of one page. wire: as in scan_js."""
    wire = wire_values() if wire is None else wire
    page = parse_page(src)
    violations, errors, used = [], [], set()
    for el in _walk(page.root):
        if el.tag in ("script", "style"):
            continue
        owned = "data-i18n-js" in el.attrs
        reason = el.attrs.get("data-i18n-exempt") or ""
        if "data-i18n-exempt" in el.attrs and reason not in REASONS:
            errors.append((el.line, f"data-i18n-exempt reason {reason!r} is not one of {', '.join(REASONS)}"))
        key = el.attrs.get("data-i18n")
        attr_keys = _attr_keys(el.attrs.get("data-i18n-attr"))
        if owned and (key or attr_keys):
            errors.append((el.line, f"<{el.tag}> has data-i18n-js together with data-i18n or data-i18n-attr"))
        text = " ".join(t.strip() for _, t in el.texts).strip()
        if key:
            used.add(key)
            if el.children:
                errors.append((el.line, f"<{el.tag} data-i18n=\"{key}\"> has child elements; apply() would drop them"))
            zh = zh_value(catalogs, key)
            if zh is None:
                errors.append((el.line, f"data-i18n key {key} is not in the catalogs"))
            elif text != zh:
                errors.append((el.line, f"default text {text!r} differs from {key} zh {zh!r}"))
        elif text and CJK.search(text) and not owned and not lets_through(reason, text, wire):
            violations.append((el.texts[0][0], "text", text))
        for attr, attr_key in attr_keys.items():
            used.add(attr_key)
            zh = zh_value(catalogs, attr_key)
            if zh is None:
                errors.append((el.line, f"data-i18n-attr key {attr_key} is not in the catalogs"))
            elif el.attrs.get(attr) != zh:
                errors.append((el.line, f"{attr}={el.attrs.get(attr)!r} differs from {attr_key} zh {zh!r}"))
        shown_value = el.tag == "input" and (el.attrs.get("type") or "text").lower() != "hidden"
        for attr in TEXT_ATTRS + (("value",) if shown_value else ()):
            value = el.attrs.get(attr) or ""
            if CJK.search(value) and attr not in attr_keys and not owned and not lets_through(reason, value, wire):
                violations.append((el.line, attr, value))
    return violations, errors, used, page.scripts


# ---------------------------------------------------------------- catalogs


def load_catalog_text(ns, text):
    """The JSON object of one catalog file, after checking the one-statement form."""
    stripped = text.strip()
    head = f'DotBridgeI18n.add("{ns}", '
    if not stripped.startswith(head) or not stripped.endswith(");"):
        raise ValueError(f"i18n/{ns}.js must be one statement: {head}{{...}});")
    return json.loads(stripped[len(head):-2])


def zh_value(catalogs, key):
    ns, _, name = key.partition(".")
    value = catalogs.get(ns, {}).get("zh", {}).get(name)
    if isinstance(value, dict):
        value = value.get("other")
    return value


def _forms(value):
    return list(value.values()) if isinstance(value, dict) else [value]


def check_catalog(ns, data):
    """Errors of one parsed catalog."""
    errors = []
    extra = set(data) - set(LANGS) - {"same_ok"}
    if extra or any(lang not in data for lang in LANGS):
        return [f"{ns}: top-level keys must be zh, en, ja (and same_ok), found {sorted(data)}"]
    same_ok = set(data.get("same_ok", []))
    zh_keys = set(data["zh"])
    for lang in LANGS:
        if set(data[lang]) != zh_keys:
            missing, surplus = sorted(zh_keys - set(data[lang])), sorted(set(data[lang]) - zh_keys)
            errors.append(f"{ns}.{lang}: missing {missing} surplus {surplus}")
    for key in sorted(zh_keys):
        if not KEY_NAME.match(key):
            errors.append(f"{ns}.{key}: keys are snake_case")
        fields = None
        for lang in LANGS:
            value = data[lang].get(key)
            if value is None:
                continue
            if isinstance(value, dict):
                if not set(value) <= {"one", "other"} or "other" not in value:
                    errors.append(f"{ns}.{key} {lang}: a plural value has \"one\" and \"other\" only")
                    continue
            forms = _forms(value)
            if not all(isinstance(v, str) and v.strip() for v in forms):
                errors.append(f"{ns}.{key} {lang}: empty or not text")
                continue
            for form in forms:
                found = set(PLACEHOLDER.findall(form))
                if fields is None:
                    fields = found
                elif found != fields:
                    errors.append(f"{ns}.{key} {lang}: placeholders {sorted(found)} differ from {sorted(fields)}")
            if lang == "en" and any(CJK.search(v) for v in forms):
                errors.append(f"{ns}.{key} en: contains Chinese or Japanese characters or full-width punctuation")
        ja = data["ja"].get(key)
        if ja is None:   # missing, as said above
            continue
        ja_text = " ".join(str(v) for v in _forms(ja))
        if ja == data["zh"].get(key) and key not in same_ok and KANA_HAN.search(ja_text):
            errors.append(f"{ns}.{key}: ja equals zh; list the key in same_ok if that is right")
        if ja == data["en"].get(key) and key not in same_ok and LATIN.search(PLACEHOLDER.sub("", ja_text)):
            errors.append(f"{ns}.{key}: ja equals en; list the key in same_ok if that is right")
    for key in sorted(same_ok - zh_keys):
        errors.append(f"{ns}: same_ok lists unknown key {key}")
    return errors


def read_catalogs(texts=None):
    """{ns: data} and errors; texts maps ns to file text (default: the files in i18n/)."""
    if texts is None:
        texts = {p.stem: p.read_text("utf-8") for p in sorted(CATALOG_DIR.glob("*.js"))}
    catalogs, errors = {}, []
    for ns, text in texts.items():
        try:
            data = load_catalog_text(ns, text)
        except ValueError as error:
            errors.append(f"{ns}: {error}")
            continue
        errors.extend(check_catalog(ns, data))
        catalogs[ns] = data
    return catalogs, errors


def read_table(src, marker):
    """{language: {key: text}} of a named table. The entries of a list are key_0, key_1 and so on, and a name that
    is joined into a text reads as {name}. ValueError or IndexError when the table is written in another way."""
    start = src.index("{", src.index(marker))
    tokens = [(m.lastgroup, m.group()) for m in TABLE_TOKEN.finditer(src[start:balanced_end(src, start)]) if m.lastgroup]
    at = 0

    def mark(*marks):
        return tokens[at][0] == "mark" and tokens[at][1] in marks

    def value():
        nonlocal at
        if not mark("{", "["):
            text = ""
            while not mark(",", "}", "]"):
                kind, token = tokens[at]
                if kind == "mark" and token not in "+()|":
                    raise ValueError(f"{token!r} in a value")
                text += unescaped(token[1:-1]) if kind == "text" else "{" + token + "}" if kind == "name" else ""
                at += 1
            return text
        closing, named, entries = "}" if mark("{") else "]", mark("{"), {}
        at += 1
        while not mark(closing):
            key = str(len(entries))
            if named:
                key, colon = tokens[at][1].strip("\"'"), tokens[at + 1]
                if colon != ("mark", ":"):
                    raise ValueError(f"no value for {key!r}")
                at += 2
            entries[key] = value()
            if mark(","):
                at += 1
        at += 1
        return entries

    def flat(entries, prefix=""):
        texts = {}
        for key, entry in entries.items():
            texts.update(flat(entry, f"{prefix}{key}_") if isinstance(entry, dict) else {prefix + key: entry})
        return texts

    return {lang: flat(texts) for lang, texts in value().items()}


def check_tables(name, src):
    """Errors of the named tables of one page script: the rules of check_catalog."""
    errors = []
    for marker in NAMED_TABLES.get(name, ()):
        label = f"{name} {marker.split()[1]}"
        try:
            table = read_table(src, marker)
        except (ValueError, IndexError, AttributeError) as error:
            errors.append(f"{label}: cannot be read: {error}")
            continue
        table["same_ok"] = [key for key, text in table.get("zh", {}).items()
                            if table.get("ja", {}).get(key) in TABLE_SAME_OK]
        errors.extend(error.replace("list the key in same_ok", "add the text to TABLE_SAME_OK")
                      for error in check_catalog(label, table))
    return errors


# ---------------------------------------------------------------- whole tree


def page_script_errors(name, scripts, namespaces):
    """Every page loads i18n.js and every catalog before mock.js."""
    errors = []
    want = ["i18n.js"] + [f"i18n/{ns}.js" for ns in namespaces]
    if "mock.js" not in scripts:
        return [f"{name}: no mock.js"]
    before = scripts[:scripts.index("mock.js")]
    if [s for s in before if s in want] != want:
        errors.append(f"{name}: load {want} in this order before mock.js, found {before}")
    return errors


def run(sources=None):
    """Scans the tree, with sources {file name: text} in place of those files; returns (violations {file: [...]},
    errors [...], catalogs)."""
    sources = dict(sources or {})
    def text(name):
        return sources[name] if name in sources else (WEB / name).read_text("utf-8")
    catalogs, errors = read_catalogs({p.stem: text(f"i18n/{p.name}") for p in sorted(CATALOG_DIR.glob("*.js"))})
    namespaces = set(catalogs)
    wire = wire_values(text("i18n.js"))
    violations, used = {}, set()
    for name in SCRIPTS:
        src = text(name)
        violations[name] = scan_js(name, src, wire)
        errors.extend(check_tables(name, src))
        errors.extend(f"{name}:{line}: {message}" for line, message in exemptions(src)[2])
        joined = joined_keys(src, namespaces)
        errors.extend(f"{name}:{line}: catalog key {key!r} is joined to more text; write every key in full"
                      for line, key in joined)
        used |= used_keys_js(src, namespaces) - {key for _line, key in joined}
    for name in PAGES:
        found, page_errors, page_used, scripts = scan_html(name, text(name), catalogs, wire)
        violations[name] = found
        errors.extend(f"{name}:{line}: {message}" for line, message in page_errors)
        errors.extend(page_script_errors(name, scripts, sorted(catalogs)))
        used |= page_used
    for key in sorted(used):
        ns, _, name = key.partition(".")
        if name not in catalogs.get(ns, {}).get("zh", {}):
            errors.append(f"key {key} is used but not in the catalogs")
    return violations, errors, catalogs


def parse_range(spec, sources=None):
    """FILE:A..B or FILE:A-B to (file, first line, last line), both included. In A..B, B's line is not in the
    range, whether B is a line number or an anchor; A-B takes two line numbers and includes both."""
    name, _, rest = spec.partition(":")
    src = (sources or {}).get(name) or (WEB / name).read_text("utf-8")
    lines = src.split("\n")
    if ".." in rest:
        start, end = rest.split("..", 1)
    elif re.fullmatch(r"\d+-\d+", rest):
        a, b = rest.split("-")
        return name, int(a), int(b)
    else:
        start, _, end = rest.partition("-")

    def locate(anchor, after, default):
        if anchor.isdigit():
            return int(anchor)
        if anchor in ("", "EOF"):
            return default
        for number in range(after, len(lines) + 1):
            if anchor in lines[number - 1]:
                return number
        raise ValueError(f"{name}: anchor {anchor!r} not found after line {after}")

    first = locate(start, 1, 1)
    last = locate(end, first + 1, len(lines) + 1) - 1
    return name, first, last


def main(argv, sources=None):
    ranges = [argv[i + 1] for i, arg in enumerate(argv) if arg == "--range"]
    strict = "--strict" in argv
    violations, errors, _ = run(sources)
    out = []
    selected = []
    if ranges:
        for spec in ranges:
            name, first, last = parse_range(spec, sources)
            hits = [v for v in violations.get(name, []) if first <= v[0] <= last]
            out.append(f"== {name}:{first}-{last}  {len(hits)} violations")
            out.extend(f"{name}:{line}: {kind}: {text}" for line, kind, text in hits)
            selected.extend(hits)
    else:
        for name, hits in violations.items():
            out.append(f"== {name}  {len(hits)} violations")
            out.extend(f"{name}:{line}: {kind}: {text}" for line, kind, text in hits)
            selected.extend(hits)
    out.append(f"== errors {len(errors)}")
    out.extend(errors)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(out))
    if errors or ((ranges or strict) and selected):
        return 1
    return 0


# ---------------------------------------------------------------- tests


class CatalogTests(unittest.TestCase):
    def test_catalogs_are_complete_in_three_languages(self):
        _catalogs, errors = read_catalogs()
        self.assertEqual(errors, [])

    def test_pages_load_every_catalog_and_used_keys_exist(self):
        _violations, errors, catalogs = run()
        self.assertIn("common", catalogs)
        self.assertEqual(errors, [])

    def test_the_whole_front_end_passes_the_strict_mode(self):
        violations, errors, _catalogs = run()
        self.assertEqual({name: hits for name, hits in violations.items() if hits}, {})
        self.assertEqual(errors, [])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--strict"]), 0)

    def test_the_strict_mode_catches_each_kind_of_mistake(self):
        # One mistake at a time in the real files. Each fails the strict run, with that one finding.
        def strict(name, old, new):
            source = (WEB / name).read_text("utf-8")
            self.assertEqual(source.count(old), 1, old)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = main(["--strict"], {name: source.replace(old, new)})
            return code, [line for line in out.getvalue().splitlines() if not line.startswith("== ")]

        common = load_catalog_text("common", (CATALOG_DIR / "common.js").read_text("utf-8"))
        close = f'"close": {json.dumps(common["ja"]["close"], ensure_ascii=False)},'
        title = '<span data-i18n="shell.groups_title">'
        cases = {
            "a text written into a script": (
                ("chat.js", "  function memberRoster() {", '  function memberRoster() {  var planted = "写死";'),
                "string: 写死"),
            "a text written as escapes": (
                ("chat.js", "  function memberRoster() {",
                 '  function memberRoster() {  var planted = "\\u5199\\u6b7b";'), "string: 写死"),
            "a key with no Japanese text": (
                ("i18n/common.js", close, ""), "common.ja: missing ['close'] surplus []"),
            "a key with no English text in a named table": (
                ("devices.js", '      section_title: "Remote Sessions",\n', ""),
                "devices.js STRINGS.en: missing ['section_title'] surplus []"),
            "HTML text other than the catalog's": (
                ("drawer.html", title, title + "旧"), "differs from shell.groups_title zh"),
        }
        for what, (change, finding) in cases.items():
            with self.subTest(what):
                code, found = strict(*change)
                self.assertEqual((code, len(found)), (1, 1), found)
                self.assertIn(finding, found[0])
        self.assertEqual(strict("chat.js", "  function memberRoster() {", "  function  memberRoster() {"), (0, []))

    def test_report_mode_lists_violations_without_failing(self):
        violations, _errors, _catalogs = run()
        self.assertEqual(set(violations), set(SCRIPTS) | set(PAGES))
        self.assertEqual(violations["i18n.js"], [])

    def test_every_page_and_page_script_is_scanned(self):
        # A page or script added later must be added to PAGES or SCRIPTS (catalog files live in i18n/).
        self.assertEqual(sorted(p.name for p in WEB.glob("*.js")), sorted(SCRIPTS))
        self.assertEqual(sorted(p.name for p in WEB.glob("*.html")), sorted(PAGES))
        self.assertIn("提问", wire_values())

    def test_scanner_sees_every_cjk_line_of_the_page_scripts(self):
        # Every source line with CJK is a comment, a scanned literal (kept or reported), or exempt.
        for name in SCRIPTS:
            src = (WEB / name).read_text("utf-8")
            seen = set()
            for kind, text, start, end, _a, _b in js_tokens(src):
                if CJK.search(text):
                    seen.update(range(start, end + 1))
            for number, line in enumerate(src.split("\n"), 1):
                with self.subTest(file=name, line=number):
                    if CJK.search(line):
                        self.assertIn(number, seen, line)


class PositiveControls(unittest.TestCase):
    """Each rule is shown to catch the mistake it is there for."""

    def test_a_hardcoded_chinese_literal_is_reported_and_fails_its_range(self):
        src = (WEB / "chat.js").read_text("utf-8")
        marker = "  function memberRoster() {"
        self.assertIn(marker, src)
        planted = src.replace(marker, marker + '\n    var plantedLabel = "写死的中文";', 1)
        line = planted.split("\n").index('    var plantedLabel = "写死的中文";') + 1
        before = {v for v in scan_js("chat.js", src)}
        after = scan_js("chat.js", planted)
        self.assertIn((line, "string", "写死的中文"), after)
        self.assertEqual(len(after), len(before) + 1)
        name, first, last = parse_range("chat.js:function memberRoster..function renderMemberLine",
                                        {"chat.js": planted})
        self.assertTrue(first <= line <= last)
        # the same literal with a wire-value comment, or inside an exemption block, is not reported
        self.assertEqual(scan_js("x.js", 'if (s === "将加入") go();  // i18n: wire\n'), [])
        self.assertEqual(scan_js("x.js", '/* i18n-exempt-begin: preview data */\nvar a = "演示";\n/* i18n-exempt-end */\n'), [])
        self.assertEqual(scan_js("x.js", 'var a = "演示";  // i18n: because\n'), [(1, "string", "演示")])
        self.assertEqual(scan_js("x.js", "var r = /^(做了什么)[：:]/;\n"), [(1, "regex", "^(做了什么)[：:]")])
        self.assertEqual(scan_js("x.js", "var t = `共 ${n} 个`;\n"), [(1, "template", "共  个")])

    def test_line_markers_let_through_only_what_they_name(self):
        # wire: only the wire values of i18n.js; lang-name: only 中文 and 日本語; the rest of the line is checked
        self.assertEqual(scan_js("x.js", 'if (s === "将加入") showToast("加入失败");  // i18n: wire\n'),
                         [(1, "string", "加入失败")])
        self.assertEqual(scan_js("x.js", 'if (s === "将加入") go();  // i18n: wire\n'), [])
        self.assertEqual(scan_js("x.js", 'var m = {zh: "中文", ja: "日本語", x: "简体"};  // i18n: lang-name\n'),
                         [(1, "string", "简体")])
        self.assertEqual(scan_js("x.js", 'var m = "示例" + "样本";  // i18n: preview\n'), [])
        # a marker counts only in a comment, never inside a string
        self.assertEqual(scan_js("x.js", 'var u = "x // i18n: preview"; var b = "设置失败";\n'),
                         [(1, "string", "设置失败")])
        # a multi-line literal ending on the marked line
        self.assertEqual(scan_js("x.js", 'var t = `第一行\n第二行`; // i18n: model\n'), [])

    def test_escaped_text_is_read(self):
        self.assertEqual(scan_js("x.js", r'var a = "\u5199\u6b7b";' + "\n"), [(1, "string", "写死")])
        self.assertEqual(scan_js("x.js", r"var a = `${n} \u{5C01}`;" + "\n"), [(1, "template", " 封")])
        self.assertEqual(scan_js("x.js", r'if (s === "\u63d0\u95ee") go();  // i18n: wire' + "\n"), [])
        # a backslash of its own, an escape that is not CJK, and a regex, which is not shown
        self.assertEqual(scan_js("x.js", r'var a = "\\u5199 \u00e9 \xe9", r = /[\u3002.]+$/;' + "\n"), [])

    def test_named_tables_are_checked_like_the_catalogs(self):
        def plant(src, marker, **texts):   # one row more in each language given
            for lang, text in texts.items():
                row = re.compile(rf"\b{lang}: \{{").search(src, src.index(marker)).end()
                src = f"{src[:row]} planted: {json.dumps(text, ensure_ascii=False)},{src[row:]}"
            return src

        good = dict(zh="写了 {n} 句", en="Wrote {n}", ja="{n} 文を書きました")
        cases = [(good, []),
                 (dict(zh="写死"), ["en: missing ['planted'] surplus []", "ja: missing ['planted'] surplus []"]),
                 (dict(good, en="写了 {n} 句"),
                  ["planted en: contains Chinese or Japanese characters or full-width punctuation"]),
                 (dict(good, ja="{count} 文を書きました"), ["planted ja: placeholders ['count'] differ from ['n']"]),
                 (dict(good, ja=good["zh"]), ["planted: ja equals zh; add the text to TABLE_SAME_OK if that is right"]),
                 (dict(good, ja=good["en"]), ["planted: ja equals en; add the text to TABLE_SAME_OK if that is right"])]
        for name, markers in NAMED_TABLES.items():
            src = (WEB / name).read_text("utf-8")
            self.assertEqual(check_tables(name, src), [])
            for marker in markers:
                for texts, want in cases:
                    with self.subTest(file=name, table=marker, texts=texts):
                        self.assertEqual(check_tables(name, plant(src, marker, **texts)),
                                         [f"{name} {marker.split()[1]}.{error}" for error in want])
        # an entry of a list
        steps = (WEB / "setup.js").read_text("utf-8")
        self.assertEqual(steps.count('"AI backend", "Finish"]'), 1)
        self.assertEqual(check_tables("setup.js", steps.replace('"AI backend", "Finish"]', '"AI backend"]')),
                         ["setup.js STRINGS.en: missing ['step_names_4'] surplus []"])
        # how the values are read; a table that is gone or written in another way is an error, not a pass
        marker = NAMED_TABLES["mock.js"][0]
        table = ('var dict = {\n zh: {a: "\\u4e00", /* "b" */ b: ["x", \'y\'], // "c"\n'
                 '      c: "切换到 " + (extra || "") + "。"}};')
        self.assertEqual(read_table(table, marker), {"zh": {"a": "一", "b_0": "x", "b_1": "y", "c": "切换到 {extra}。"}})
        for broken in ("", 'var dict = {zh: {a: n ? "x" : "y"}};', 'var dict = {zh: {a: f("x", "y")}};', "var dict = {zh};"):
            with self.subTest(broken=broken):
                errors = check_tables("mock.js", broken)
                self.assertEqual(len(errors), 1)
                self.assertIn("mock.js dict: cannot be read", errors[0])

    def test_chinese_inside_a_template_expression_is_reported(self):
        self.assertEqual(scan_js("x.js", 'var t = `${a ? "已加入" : "x"}`;\n'), [(1, "string", "已加入")])
        self.assertEqual(scan_js("x.js", 'var t = `a\n${b(\n  "第二个")}` + "c";\n'), [(3, "string", "第二个")])
        self.assertEqual(scan_js("x.js", 'var t = `${a ? `内 ${"深"}` : ""}外`;\n'),
                         [(1, "template", "外"), (1, "template", "内 "), (1, "string", "深")])

    def test_exemption_blocks_must_be_paired_and_give_a_known_reason(self):
        body = 'var a = "样例";\nvar b = "设置失败";\n'
        cases = {
            "/* i18n-exempt-begin: preview user content */\n" + body:
                [(1, "i18n-exempt-begin without an i18n-exempt-end; nothing after it is exempt")],
            body + "/* i18n-exempt-end */\n": [(3, "i18n-exempt-end without an i18n-exempt-begin")],
            "/* i18n-exempt-begin: preview */\n/* i18n-exempt-begin: preview */\n" + body + "/* i18n-exempt-end */\n":
                [(2, "i18n-exempt-begin inside the block begun on line 1")],
            "/* i18n-exempt-begin: because */\n" + body + "/* i18n-exempt-end */\n":
                [(1, "exemption reason 'because' is not one of wire, lang-name, preview, model")],
            'var a = "样例";  // i18n: preveiw\n': [(1, "i18n marker reason 'preveiw' is not one of wire, lang-name, preview, model")],
        }
        for src, want in cases.items():
            with self.subTest(src=src):
                self.assertEqual(exemptions(src)[2], want)
        # an unclosed block exempts nothing, so its text is still reported (and the run has an error)
        unclosed = "/* i18n-exempt-begin: preview user content */\n" + body
        self.assertEqual(scan_js("x.js", unclosed), [(2, "string", "样例"), (3, "string", "设置失败")])
        src = (WEB / "mock.js").read_text("utf-8")
        # at the end, after the blocks mock.js has (a block there would close one planted before it)
        planted = src + "/* i18n-exempt-begin: preview user content */\n"
        _violations, errors, _catalogs = run({"mock.js": planted})
        self.assertTrue(any(e.startswith("mock.js:") and "without an i18n-exempt-end" in e for e in errors), errors)
        report = io.StringIO()
        with contextlib.redirect_stdout(report):
            self.assertEqual(main([], {"mock.js": planted}), 1)       # the report mode fails too
        self.assertIn("without an i18n-exempt-end", report.getvalue())

    def test_keys_kept_in_constants_must_exist_and_keys_are_not_joined(self):
        namespaces = {"common", "shell"}
        self.assertEqual(used_keys_js('var LABELS = {focus: "shell.remind_focsu", f: "chat.html"};\n', namespaces),
                         {"shell.remind_focsu"})
        self.assertEqual(used_keys_js('el.textContent = T(`common.nope`);\n', namespaces), {"common.nope"})
        self.assertEqual(joined_keys('el.textContent = T("common.risk_" + level);\n', namespaces),
                         [(1, "common.risk_")])
        self.assertEqual(joined_keys('var k = prefix + "shell.";\nvar t = `common.risk_${x}`;\n', namespaces),
                         [(1, "shell."), (2, "common.risk_")])
        self.assertEqual(joined_keys('T("common.close") + "x";\n', {"chat"}), [])
        src = (WEB / "chat.js").read_text("utf-8")
        marker = "  function memberRoster() {"
        planted = src.replace(marker, marker + '\n    var KEYS = {a: "common.clsoe", b: "common.risk_" + lvl};', 1)
        _violations, errors, _catalogs = run({"chat.js": planted})
        self.assertIn("key common.clsoe is used but not in the catalogs", errors)
        self.assertTrue(any("'common.risk_' is joined to more text" in e for e in errors), errors)
        self.assertNotIn("key common.risk_ is used but not in the catalogs", errors)

    def test_a_range_ends_before_its_end_line(self):
        srcs = {"chat.js": "\n".join(f"line{i}" for i in range(1, 40))}
        self.assertEqual(parse_range("chat.js:10..20", srcs), ("chat.js", 10, 19))
        self.assertEqual(parse_range("chat.js:line10..line20", srcs), ("chat.js", 10, 19))
        self.assertEqual(parse_range("chat.js:10-20", srcs), ("chat.js", 10, 20))
        self.assertEqual(parse_range("chat.js:line30..EOF", srcs), ("chat.js", 30, 39))

    def test_a_catalog_key_missing_in_ja_is_an_error(self):
        text = (CATALOG_DIR / "common.js").read_text("utf-8")
        data = load_catalog_text("common", text)
        self.assertEqual(check_catalog("common", data), [])
        del data["ja"]["close"]
        self.assertIn("common.ja: missing ['close'] surplus []", check_catalog("common", data))
        data = load_catalog_text("common", text)
        data["en"]["close"] = "閉じる"
        self.assertIn("common.close en: contains Chinese or Japanese characters or full-width punctuation",
                      check_catalog("common", data))
        data = load_catalog_text("common", text)
        data["ja"]["time_min_ago"] = "{count}分前"
        self.assertTrue(any("placeholders" in e for e in check_catalog("common", data)))
        data = load_catalog_text("common", text)
        data["ja"]["close"] = data["zh"]["close"]
        self.assertIn("common.close: ja equals zh; list the key in same_ok if that is right", check_catalog("common", data))
        self.assertIn("risk_high", data["same_ok"])
        data = load_catalog_text("common", text)
        data["en"]["close"] = "Close："                     # full-width punctuation in en
        self.assertIn("common.close en: contains Chinese or Japanese characters or full-width punctuation",
                      check_catalog("common", data))
        data = load_catalog_text("common", text)
        data["ja"]["cancel"] = "Cancel"                     # ja copied from en
        self.assertEqual(check_catalog("common", data), ["common.cancel: ja equals en; list the key in same_ok if that is right"])
        self.assertIn("ok", data["same_ok"])                # "OK" is the same in en and ja on purpose
        data["same_ok"].remove("ok")
        self.assertIn("common.ok: ja equals en; list the key in same_ok if that is right", check_catalog("common", data))
        data = load_catalog_text("common", text)
        data["en"]["time_min_ago"] = data["ja"]["time_min_ago"] = "{n}"   # placeholders alone are not text
        self.assertNotIn("common.time_min_ago: ja equals en; list the key in same_ok if that is right",
                         check_catalog("common", data))

    def test_html_default_text_must_match_the_catalog(self):
        catalogs, _ = read_catalogs()
        good = '<button data-i18n="common.close">关闭</button><span title="关闭" data-i18n-attr="title:common.close"></span>'
        self.assertEqual(scan_html("x.html", good, catalogs)[:3], ([], [], {"common.close"}))
        stale = '<span title="关上" data-i18n-attr="title:common.close"></span>'
        self.assertEqual(scan_html("x.html", stale, catalogs)[1],
                         [(1, "title='关上' differs from common.close zh '关闭'")])
        bad = '<button data-i18n="common.close">关掉</button>'
        _violations, errors, _used, _scripts = scan_html("x.html", bad, catalogs)
        self.assertEqual(errors, [(1, "default text '关掉' differs from common.close zh '关闭'")])
        unmarked = '<p>群组</p><b title="关闭"></b><i data-i18n-js>当前模式</i>'
        violations, errors, _used, _scripts = scan_html("x.html", unmarked, catalogs)
        self.assertEqual(violations, [(1, "text", "群组"), (1, "title", "关闭")])
        self.assertEqual(errors, [])
        mixed = '<i data-i18n-js data-i18n="common.close">关闭</i>'
        self.assertEqual(len(scan_html("x.html", mixed, catalogs)[1]), 1)
        wrapped = '<button data-i18n="common.close">关闭<svg></svg></button>'
        self.assertIn("has child elements", scan_html("x.html", wrapped, catalogs)[1][0][1])
        shown = ('<input type="button" value="发送"><input type="hidden" value="隐藏"><option label="选项"></option>'
                 '<div aria-description="说明"></div><input value="关闭" data-i18n-attr="value:common.close">')
        self.assertEqual(scan_html("x.html", shown, catalogs)[:2],
                         ([(1, "value", "发送"), (1, "label", "选项"), (1, "aria-description", "说明")], []))
        # data-i18n-exempt covers the element itself, not its children
        self.assertEqual(scan_html("x.html", '<div data-i18n-exempt="lang-name">中文<span>中文</span></div>', catalogs)[0],
                         [(1, "text", "中文")])
        # and only what its reason names, like the markers in a script
        reasons = ('<i data-i18n-exempt="lang-name">写死</i><i data-i18n-exempt="wire" title="写死">提问</i>'
                   '<i data-i18n-exempt="preview" title="样例">样例</i>')
        self.assertEqual(scan_html("x.html", reasons, catalogs)[:2], ([(1, "text", "写死"), (1, "title", "写死")], []))
        for reason in ("data-i18n-exempt", 'data-i18n-exempt="becuase"'):
            with self.subTest(reason):
                violations, errors, _used, _scripts = scan_html("x.html", f"<i {reason}>写死</i>", catalogs)
                self.assertEqual(violations, [(1, "text", "写死")])
                self.assertEqual(len(errors), 1)
                self.assertIn("is not one of wire, lang-name, preview, model", errors[0][1])

    def test_a_page_that_skips_a_catalog_is_an_error(self):
        page = (WEB / "chat.html").read_text("utf-8")
        self.assertIn('<script src="i18n/common.js"></script>', page)
        trimmed = page.replace('<script src="i18n/common.js"></script>', "", 1)
        _violations, errors, _catalogs = run({"chat.html": trimmed})
        self.assertTrue(any(e.startswith("chat.html: load ") for e in errors), errors)


def node_calls(source):
    """[(line, has a timeout)] of the calls in a test module that are given a command line starting with node. The
    command must be a list written in the call itself, as in every test here: one kept in a name first is not seen."""
    found = []
    for call in ast.walk(ast.parse(source)):
        if not isinstance(call, ast.Call):
            continue
        commands = [arg for arg in call.args + [k.value for k in call.keywords] if isinstance(arg, (ast.List, ast.Tuple))]
        if any(command.elts and any(isinstance(part, ast.Constant) and part.value == "node"
                                    for part in ast.walk(command.elts[0])) for command in commands):
            limit = next((k.value for k in call.keywords if k.arg == "timeout"), None)
            found.append((call.lineno, limit is not None and not (isinstance(limit, ast.Constant) and limit.value is None)))
    return sorted(found)


class NodeTests(unittest.TestCase):
    def test_every_node_a_test_starts_has_a_timeout(self):
        # A page script that never stops (a redraw that asks for another one) would otherwise run on and grow.
        found = {f"{path.name}:{line}": limited for path in sorted((ROOT / "tests").rglob("*.py"))
                 for line, limited in node_calls(path.read_text("utf-8-sig"))}
        self.assertGreater(len(found), 20)
        self.assertEqual([where for where, limited in found.items() if not limited], [])
        planted = ('subprocess.run(["node", "-e", script], cwd=WEB)\n'
                   'subprocess.run(["node", "-e", script], timeout=None)\n'
                   'subprocess.Popen(args=[shutil.which("node"), "-e", script])\n'
                   'subprocess.run(["node", "-e", script], timeout=60)\n'
                   'shutil.which("node")\n')
        self.assertEqual(node_calls(planted), [(1, False), (2, False), (3, False), (4, True)])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
