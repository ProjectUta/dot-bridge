"""Static i18n check for Python modules under swall/.

A string literal with Chinese or Japanese text must be one of these:
- in swall/catalog/ or swall/i18n.py;
- a docstring;
- on a line marked "# i18n: cli", "letter", "wire" or "log" (output only for the command line or
  the AI, letter format, values other code or members compare, log events); for a literal over
  several lines, the marker goes on one of its lines;
- a Chinese original in the merged DIAGNOSTICS, or a literal or f-string that fits one of its
  templates and leaves no Chinese of its own in a field ("信件分析失败：…" with a reason that is
  not in the catalogs would be half translated). diagnostic() can translate these; whether they
  pass through it on the way to the UI is for each area's own tests to show.
A MESSAGES value is not allowed: the code says t(key, lang) instead.

The suite runs the strict mode on every module. While working on one:

    python tests/test_i18n_static_py.py                    report every violation; exit 0
    python tests/test_i18n_static_py.py --strict           the same; any violation gives exit 1
    python tests/test_i18n_static_py.py --range swall/clientapi.py[:120-300] [--range ...]
                                                           strict for these files or lines; exit 1
"""
import argparse
import ast
import io
from pathlib import Path
import re
from string import Formatter
import sys
from tempfile import TemporaryDirectory
import tokenize
import unittest
from unittest.mock import patch

ROOT =Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:   # also run as a script
    sys.path.insert(0, str(ROOT))

from swall import i18n  # noqa: E402

CJK = re.compile("[\u3000-\u303f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")
MARK = re.compile(r"#\s*i18n:\s*(\w+)")
MARKS = ("cli", "letter", "wire", "log")


def modules(root):
    """Repository-relative paths of the scanned modules."""
    paths = sorted((root / "swall").rglob("*.py"))
    return [p.relative_to(root).as_posix() for p in paths
            if p.relative_to(root).as_posix() != "swall/i18n.py" and "catalog" not in p.relative_to(root).parts]


def _parts(template):
    """The literal text around each field, as scan_source() reads an f-string: one more piece than fields."""
    parts = [""]
    try:
        for literal, field, _, _ in Formatter().parse(template):
            parts[-1] += literal
            if field is not None:
                parts.append("")
    except ValueError:
        return None
    return tuple(parts)


EXACT = {key for key in i18n._DIAGNOSTICS if "{" not in key}
TEMPLATE_PARTS = {_parts(key) for key in i18n._DIAGNOSTICS if "{" in key} - {None}


def allowed_text(text, parts=None):
    """True when diagnostic() can translate all of this literal (parts: literal pieces of an f-string)."""
    if parts is not None:
        return parts in TEMPLATE_PARTS
    if text in EXACT or "{" in text and _parts(text) in TEMPLATE_PARTS:
        return True
    return (any(pattern.fullmatch(text) for pattern, _ in i18n._PATTERNS)
            and not CJK.search(i18n.diagnostic(text, "en")))


def scan_source(source, rel):
    """[(line, end_line, text)] for each literal in source that breaks the rules."""
    tree = ast.parse(source)
    marked = {}
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT:
            match = MARK.search(token.string)
            if match:
                marked[token.start[0]] = match[1]
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                skip.add(id(first.value))
        if isinstance(node, ast.JoinedStr):
            for value in node.values:
                if isinstance(value, ast.Constant):
                    skip.add(id(value))
                elif isinstance(value, ast.FormattedValue) and value.format_spec is not None:
                    skip.update(id(v) for v in ast.walk(value.format_spec))
    found = []
    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            text, parts = node.value, None
        elif isinstance(node, ast.JoinedStr):
            pieces, parts = [], [""]
            for value in node.values:
                if isinstance(value, ast.Constant):
                    pieces.append(value.value)
                    parts[-1] += value.value
                else:
                    pieces.append("{}")
                    parts.append("")
            text, parts = "".join(pieces), tuple(parts)
        else:
            continue
        if not CJK.search(text):
            continue
        lines = range(node.lineno, node.end_lineno + 1)
        if any(marked.get(line) in MARKS for line in lines):
            continue
        if allowed_text(text, parts):
            continue
        found.append((node.lineno, node.end_lineno, text))
    return sorted(found)


def scan(root, rel):
    return scan_source((root / rel).read_text(encoding="utf-8-sig"), rel)


def _range(spec, root):
    path, _, lines = spec.replace("\\", "/").partition(":")
    if path not in modules(root):
        raise SystemExit(f"{path}: not a scanned module")
    if not lines:
        return path, 1, float("inf")
    first, _, last = lines.partition("-")
    try:
        first, last = int(first), int(last or first)
    except ValueError:
        raise SystemExit(f"{spec}: lines must be FIRST-LAST, for example 120-300") from None
    if not 1 <= first <= last:
        raise SystemExit(f"{spec}: FIRST must be at least 1 and not after LAST")
    return path, first, last


def main(argv=None, root=ROOT, out=None):
    out = out or sys.stdout
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--range", action="append", default=[], metavar="FILE[:FIRST-LAST]")
    args = parser.parse_args(argv)
    if args.range:
        failed = 0
        for spec in args.range:
            path, first, last = _range(spec, root)
            hits = [hit for hit in scan(root, path) if first <= hit[0] <= last]
            for line, _, text in hits:
                print(f"{path}:{line}: {text[:80]!r}", file=out)
            print(f"{spec}: {len(hits)} violation(s)", file=out)
            failed += len(hits)
        return 1 if failed else 0
    total = 0
    for path in modules(root):
        hits = scan(root, path)
        total += len(hits)
        for line, _, text in hits:
            print(f"{path}:{line}: {text[:80]!r}", file=out)
    mode = "strict mode" if args.strict else "report mode, not a failure"
    print(f"report: {total} violation(s) in {len(modules(root))} modules ({mode})", file=out)
    return 1 if args.strict and total else 0


class PythonStaticTests(unittest.TestCase):
    def test_rules_catch_hardcoded_text_and_allow_the_documented_cases(self):
        sample = dict(backend="Claude", number="7", field="abc", login="abc", identity="abc", detail="abc", name="abc")

        def fits(key):
            return CJK.search(key) and {f for _, f, _, _ in Formatter().parse(key) if f} <= sample.keys()

        def fstring(template):   # the template written as an f-string, built without _parts()
            return "f" + repr("".join(literal.replace("{", "{{").replace("}", "}}") + ("{x}" if field is not None else "")
                                      for literal, field, _, _ in Formatter().parse(template)))

        exact = next(key for key in sorted(EXACT) if CJK.search(key))
        template = next(key for key in sorted(i18n._DIAGNOSTICS) if "{" in key and not key.endswith("}") and fits(key))
        ending = next(key for key in sorted(i18n._DIAGNOSTICS) if key.endswith("}") and fits(key))
        message = next(zh for zh, _, _ in (i18n._MESSAGES[key] for key in sorted(i18n._MESSAGES))
                       if isinstance(zh, str) and CJK.search(zh) and "{" not in zh and zh not in EXACT
                       and not any(pattern.fullmatch(zh) for pattern, _ in i18n._PATTERNS))
        filled = template.format(**sample)
        self.assertTrue(CJK.search(filled))
        source = "\n".join([
            '"""模块说明可以写中文。"""',
            'def f(x):',
            '    """函数说明。"""',
            '    a = "写死的中文"',                                   # 4: caught
            f'    b = f"写死 {{x}} 的句子"',                            # 5: caught
            '    c = "协议值"  # i18n: wire',
            '    d = "未知标记"  # i18n: misc',                        # 7: caught
            f'    e = {exact!r}',
            f'    g = {fstring(template)}',
            f'    h = {filled!r}',
            '    k = ("跨行"',
            '         "字面量")  # i18n: letter',
            '    m = ("跨行"',                                        # 13: caught
            '         "字面量")',
            '    # i18n: cli',
            '    n = f"{\'、\'.join(x)}"',                              # 16: caught
            '    p = "Plain English"',
            '    if x:',
            '        "条件里的字符串不是说明"',                          # 19: caught
            f'    r = {fstring(ending)}',                              # a template that ends with a field
            f'    s = {message!r}',                                   # 21: caught; a MESSAGES value needs t(key)
            '    t = "信件分析失败：写死的原因"',                       # 22: caught; the reason stays Chinese in English
            f'    u = "信件分析失败：{exact}"',                        # a reason that is translated too
        ])
        self.assertIn("信件分析失败：{detail}", i18n._DIAGNOSTICS)
        self.assertEqual([hit[0] for hit in scan_source(source, "swall/x.py")], [4, 5, 7, 13, 16, 19, 21, 22])
        self.assertEqual(scan_source('"""说明。"""\nclass A:\n    """类说明。"""\n', "swall/x.py"), [])
        self.assertEqual([_parts("前{a}{b}"), _parts("前{a}"), _parts("{{前}}{a}后"), _parts("前")],
                         [("前", "", ""), ("前", ""), ("{前}", "后"), ("前",)])
        adjacent = 'x = f"相邻{y}{z}"\n'
        self.assertEqual([hit[0] for hit in scan_source(adjacent, "swall/x.py")], [1])
        with patch.object(sys.modules[__name__], "TEMPLATE_PARTS", TEMPLATE_PARTS | {_parts("相邻{a}{b}")}):
            self.assertEqual(scan_source(adjacent, "swall/x.py"), [])

    def test_catalog_and_i18n_are_not_scanned(self):
        names = modules(ROOT)
        self.assertIn("swall/clientapi.py", names)
        self.assertIn("swall/tray/core.py", names)
        self.assertNotIn("swall/i18n.py", names)
        self.assertFalse([name for name in names if name.startswith("swall/catalog/")])

    def test_range_mode_is_strict_and_report_mode_is_not(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "swall").mkdir()
            (root / "swall/bad.py").write_text('"""说明。"""\n\nTEXT = "写死"\nOTHER = "ok"\n', encoding="utf-8")
            (root / "swall/bom.py").write_bytes(b"\xef\xbb\xbf" + 'TEXT = "写死"\n'.encode("utf-8"))
            sink = io.StringIO()
            self.assertEqual(main(["--range", "swall/bad.py"], root=root, out=sink), 1)
            self.assertIn("swall/bad.py:3:", sink.getvalue())
            self.assertEqual(main(["--range", "swall/bad.py:3-3"], root=root, out=sink), 1)
            self.assertEqual(main(["--range", "swall\\bad.py:3"], root=root, out=sink), 1)
            self.assertEqual(main(["--range", "swall/bad.py:4-9"], root=root, out=sink), 0)
            self.assertEqual(main(["--range", "swall/bom.py"], root=root, out=sink), 1)
            self.assertEqual(main([], root=root, out=sink), 0)
            self.assertIn("report: 2 violation(s)", sink.getvalue())
            self.assertEqual(main(["--strict"], root=root, out=sink), 1)
            for spec in ("swall/missing.py", "swall/bad.py:4-3", "swall/bad.py:0-3", "swall/bad.py:abc"):
                with self.subTest(spec=spec), self.assertRaises(SystemExit):
                    main(["--range", spec], root=root, out=sink)

    def test_report_mode_runs_on_the_repository(self):
        sink = io.StringIO()
        self.assertEqual(main([], out=sink), 0)
        for line in sink.getvalue().splitlines()[:-1]:
            path = line.split(":", 1)[0]
            self.assertIn(path, modules(ROOT))

    def test_every_module_passes_the_strict_mode(self):
        sink = io.StringIO()
        self.assertEqual(main(["--strict"], out=sink), 0, sink.getvalue())

    def test_the_strict_mode_catches_each_kind_of_mistake(self):
        # One mistake at a time in a copy of a real module. Each fails the strict run, with that one finding.
        source = (ROOT / "swall/notices.py").read_text("utf-8")
        wire = next(line for line in source.splitlines() if line.startswith("TITLES = ") and "# i18n: wire" in line)
        message = i18n.CATALOGS["zh"]["notice_title_joined_group"]
        cases = {
            "a text written into the code": (source + '\nPLANTED = "写死的中文"\n', "写死的中文"),
            "a sentence put together from pieces": (source + '\ndef planted(x):\n    return f"共 {x} 个写死的"\n', "共 {} 个写死的"),
            "a catalog message without t()": (source + f"\nPLANTED = {message!r}\n", message),
            "a reason that is not translated": (
                source + '\ndef planted():\n    raise ValueError("信件分析失败：写死的原因")\n', "信件分析失败：写死的原因"),
        }
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "swall").mkdir()

            def strict(text):
                (root / "swall/notices.py").write_text(text, encoding="utf-8")
                sink = io.StringIO()
                return main(["--strict"], root=root, out=sink), sink.getvalue().splitlines()[:-1]

            self.assertEqual(strict(source), (0, []))
            for what, (text, finding) in cases.items():
                with self.subTest(what):
                    code, found = strict(text)
                    self.assertEqual((code, len(found)), (1, 1), found)
                    self.assertIn(finding, found[0])
            # The marker is what lets a line of wire values through.
            code, found = strict(source.replace(wire, wire.replace("# i18n: wire", ""), 1))
            self.assertEqual((code, len(found)), (1, wire.count('="')), found)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
