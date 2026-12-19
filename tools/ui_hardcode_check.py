"""Check visual literals in web UI sources, independently of the i18n checks.

Counts are per literal or style write. Zero, fluid layout units, and 1px
hairlines are primitives. Custom properties own palette and scale values.
JS may set named CSS variables for runtime measurements. This is a static
heuristic for source files, not a CSS or JavaScript parser.
"""

import argparse
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "release/ui-hardcode-baseline.json"
CATEGORIES = ("color", "size", "style")
COLOR = re.compile(r"(?<![\w-])(?:#(?:[\da-f]{3,4}|[\da-f]{6}|[\da-f]{8})\b|(?:rgba?|hsla?|hwb|(?:ok)?l(?:ab|ch))\()", re.I)
LENGTH = re.compile(r"(?<![\w.])(-?(?:\d*\.)?\d+)(px|rem|em)\b", re.I)
RESOURCE = re.compile(r"url\([^)]*\)", re.I)
CUSTOM = re.compile(r"(?<![\w-])--[\w-]+\s*:[^;}]*")
# var() cannot supply query thresholds. These mirror the shared size tokens.
BREAKPOINTS = {
    "@media (max-width: 380px)", "@media (max-width: 560px)", "@media (max-width: 720px)",
    "@media (min-width: 640px)", "@container (min-width: 540px)", "@container (max-width: 539px)",
}
HAIRLINE = re.compile(
    r"\s*(?:border(?:-(?:left|right|top|bottom|inline|block))?|outline|column-rule)"
    r"(?:-width)?\s*:", re.I)


def css(source, counts):
    source = re.sub(r"/\*.*?\*/", " ", source, flags=re.S)
    source = CUSTOM.sub("", RESOURCE.sub("", source))
    source = re.sub(r"#[\da-f]+\b(?=[^;{}]*\{)", "", source, flags=re.I)
    counts["color"] += len(COLOR.findall(source))
    for part in re.split(r"[;{}]", source):
        if part.strip() in BREAKPOINTS:
            continue
        hairline = HAIRLINE.match(part)
        for number, unit in LENGTH.findall(part):
            if float(number) and not (hairline and float(number) == 1 and unit.lower() == "px"):
                counts["size"] += 1
        if re.match(r"\s*z-index\s*:\s*-?[1-9]\d*\b", part, re.I):
            counts["size"] += 1


class Markup(HTMLParser):
    def __init__(self, counts):
        super().__init__()
        self.counts = counts
        self.embedded = None

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.embedded = tag
        for name, value in attrs:
            if not value:
                continue
            if name == "style":
                self.counts["style"] += 1
                css(value, self.counts)
            elif name in ("fill", "stroke", "bgcolor", "color"):
                self.counts["color"] += len(COLOR.findall(value))

    def handle_endtag(self, tag):
        if tag == self.embedded:
            self.embedded = None

    def handle_data(self, data):
        if self.embedded == "style":
            css(data, self.counts)
        elif self.embedded == "script":
            javascript(data, self.counts)


# Mask strings, comments and common regex literals before checking JS writes.
TOKEN = re.compile(
    r"""//[^\n]*|/\*[\s\S]*?\*/|(?P<quote>['"\x60])(?:\\[\s\S]|(?!(?P=quote))[^\\])*(?P=quote)"""
    r"""|(?:(?<=[=(,:!|&?])|(?<=return))\s*/(?![/*])(?:\\.|\[(?:\\.|[^\]\\])*\]|[^/\\\n[])+/[a-z]*""")
WRITE = re.compile(
    r"""(?:\.style|\[\s*['"]style['"]\s*\])\s*(?:(?:\.\w+|\[[^\]]+\])?\s*[+*/-]?=(?!=)"""
    r"""|\.setProperty\s*\((?!\s*['"\x60]--)|\.removeProperty\s*\()"""
    r"""|\.setAttribute\s*\(\s*['"]style['"]\s*,|Object\.assign\(\s*[\w.]+\.style\s*,""")
SELECTOR = re.compile(r"\.(?:querySelector(?:All)?|closest|matches)\s*\(\s*$")
INLINE = re.compile(
    r"\s*(?:color|background|display|position|width|height|margin|padding|border|font|"
    r"z-index|opacity|transform|box-shadow|text-shadow|left|top|right|bottom)(?:-[\w-]+)?\s*:", re.I)
STYLE_VALUE = re.compile(
    r"""(?:\.style(?:\.cssText)?\s*=|\.setAttribute\s*\(\s*['"]style['"]\s*,)\s*$""")


def js_literal(value, before, counts):
    if SELECTOR.search(before):
        return
    static = re.sub(r"\$\{[^}]*\}", "", value)
    if re.search(r"<[a-zA-Z][\w-]*\b[^>]*>", static):
        parser = Markup(counts)
        parser.feed(static)
        parser.close()
        return
    if INLINE.match(static) and not STYLE_VALUE.search(before):
        counts["style"] += 1
    if re.search(r"\.style\.zIndex\s*=\s*$", before) and re.fullmatch(r"-?[1-9]\d*", static):
        counts["size"] += 1
    css(static, counts)


def javascript(source, counts):
    code = []
    before = ""
    last = 0
    for match in TOKEN.finditer(source):
        start = match.start()
        code.append(source[last:start])
        before = (before + code[-1])[-160:]
        last = match.end()
        token = match[0]
        if match["quote"]:
            value = token[1:-1]
            # Preserve simple keys and method arguments in the masked code.
            code.append(token if re.fullmatch(r"[\w-]+", value) else '""')
            js_literal(value, before, counts)
        else:
            code.append(" ")
        before = (before + code[-1])[-160:]
    code.append(source[last:])
    masked = "".join(code)
    counts["style"] += len(WRITE.findall(masked))
    counts["size"] += len(re.findall(r"\.style\.zIndex\s*=\s*-?[1-9]\d*\b", masked))


def scan_file(suffix, source):
    counts = Counter(dict.fromkeys(CATEGORIES, 0))
    if suffix == ".html":
        parser = Markup(counts)
        parser.feed(source)
        parser.close()
    elif suffix == ".js":
        javascript(source, counts)
    else:
        css(source, counts)
    return dict(counts)


def scan(root=ROOT):
    return {path.relative_to(root).as_posix(): scan_file(path.suffix, path.read_text(encoding="utf-8"))
            for path in sorted((root / "swall/web").rglob("*"))
            if path.suffix in (".js", ".html", ".css") and path.is_file()}


def increases(actual, baseline):
    return [f"{name} {category}: {old} -> {count}"
            for name, row in actual.items() for category, count in row.items()
            if count > (old := baseline.get(name, {}).get(category, 0))]


def table(rows):
    width = max([5, *map(len, rows)])
    totals = Counter()
    print(f"{'file':<{width}}", *(f"{key:>6}" for key in (*CATEGORIES, "total")))
    for name, row in rows.items():
        totals.update(row)
        print(f"{name:<{width}}", *(f"{row[key]:6}" for key in CATEGORIES), f"{sum(row.values()):6}")
    print(f"{'total':<{width}}", *(f"{totals[key]:6}" for key in CATEGORIES), f"{totals.total():6}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--update-baseline", action="store_true")
    args = parser.parse_args()
    rows = scan()
    serialized = json.dumps(rows, indent=2, sort_keys=True) + "\n"
    old = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else {}
    higher = increases(rows, old)
    if args.update_baseline:
        if higher:
            print("Refusing baseline increase:\n" + "\n".join(higher), file=sys.stderr)
            return 1
        BASELINE.write_text(serialized, encoding="utf-8", newline="\n")
    if args.json:
        print(serialized, end="")
    else:
        table(rows)
    if higher:
        print("\n".join(higher), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
