"""Visual literals only. Text is covered by test_i18n_static and test_i18n_static_py."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import ui_hardcode_check as check


class VisualLiteralTests(unittest.TestCase):
    def test_css_values_and_exemptions(self):
        source = """
        :root { --title: 2rem; --ink: #454545; --shadow: 0 2px 4px rgb(1 2 3); }
        #abc { padding: 0 4px -1.5em; width: 50%; border: 1px solid var(--ink); }
        /* a { color: #fff } */
        @media (max-width: 720px) {
          a { color: #fff; box-shadow: 0 2px 4px rgba(0,0,0,.2); z-index: 3; }
        }
        @media (max-width: 721px) { b { font-size: 1rem } }
        """
        self.assertEqual(check.scan_file(".css", source), dict(color=2, size=7, style=0))

    def test_markup_including_embedded_css_and_scripts(self):
        source = """
        <style>a { margin: 2px }</style><path fill="#123456"/>
        <div style="padding: 4px"></div>
        <script>el.style.color = "#abc";</script>
        """
        self.assertEqual(check.scan_file(".html", source), dict(color=2, size=2, style=2))

    def test_js_measurements_are_allowed_but_literals_and_direct_writes_count(self):
        source = """
        // el.style.color = "#abc";
        el.style.setProperty("--menu-x", x + "px");
        el.style.setProperty("--bad", "4px");
        el.style.setProperty("color", "#123");
        el.style.zIndex = 4;
        el["style"].display = "none";
        Object.assign(el.style, {color: "oklch(0.5 0.1 90)"});
        el.setAttribute("style", "display:none");
        el.innerHTML = '<div style="top:2px"></div>';
        document.querySelector("#abc");
        """
        self.assertEqual(check.scan_file(".js", source), dict(color=2, size=3, style=6))

    def test_web_baseline(self):
        baseline = json.loads(check.BASELINE.read_text("utf-8"))
        higher = check.increases(check.scan(), baseline)
        self.assertFalse(higher, "\n".join(higher))
        self.assertFalse(any(n for row in baseline.values() for n in row.values()))

    def test_reductions_do_not_offset_growth(self):
        old = {"a": {"size": 4, "color": 1}}
        new = {"a": {"size": 0, "color": 2}, "b": {"size": 1}}
        self.assertEqual(check.increases(new, old), ["a color: 1 -> 2", "b size: 0 -> 1"])

    def test_update_only_ratchets_down(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "baseline.json"
            path.write_text('{"a":{"size":1}}', encoding="utf-8")
            with (patch.object(check, "BASELINE", path), patch("sys.argv", ["check", "--update-baseline", "--json"]),
                  patch.object(check, "scan") as scan, redirect_stdout(StringIO()), redirect_stderr(StringIO())):
                scan.return_value = {"a": {"size": 0}}
                self.assertEqual(check.main(), 0)
                saved = path.read_bytes()
                self.assertEqual(json.loads(saved), scan.return_value)
                scan.return_value = {"a": {"size": 1}}
                self.assertEqual(check.main(), 1)
                self.assertEqual(path.read_bytes(), saved)
