"""Resolve the theme in both modes without requiring a browser or a Git checkout."""
import re
import unittest

from tests.ui_css import DARK, DEFINITION, WEB, resolve_scale, rules, theme
from tools.ui_hardcode_check import BREAKPOINTS


class TokenResolutionTests(unittest.TestCase):
    def test_every_reference_has_a_definition_or_runtime_value(self):
        required = set()
        defined = set()
        for path in WEB.rglob("*"):
            if path.suffix not in (".css", ".js", ".html"):
                continue
            source = path.read_text("utf-8")
            required.update(re.findall(r"var\(\s*(--[\w-]+)\s*\)", source))
            required.update(re.findall(r'\.themePx\("(--[\w-]+)"', source))
            defined.update(re.findall(r'\.style\.setProperty\("(--[\w-]+)"', source))
            if path.suffix == ".css":
                for selector, body in rules(source):
                    if selector != DARK:
                        defined.update(key for key, _ in DEFINITION.findall(body))
            for dark in (False, True):
                resolve_scale(source, dark)
        self.assertFalse(required - defined, sorted(required - defined))

    def test_breakpoints_match_the_scale_in_both_modes(self):
        for query in BREAKPOINTS:
            size = re.search(r"(\d+)px", query)[1]
            for dark in (False, True):
                self.assertEqual(theme(dark)["--df-size-" + size], size + "px")

    def test_resolved_component_values(self):
        # Values before tokenization. Exercise actual selectors, including dark overrides.
        styles = {}
        for name in ("dotbridge.css", "setup.css"):
            styles.update(rules((WEB / name).read_text("utf-8")))
        for dark in (False, True):
            def component(selector):
                key = DARK + " " + selector
                return resolve_scale(styles[key if dark and key in styles else selector], dark)

            self.assertIn("gap: 2px;", component(".window-controls"))
            self.assertIn("border-radius: 999px;", component(".window-btn"))
            self.assertIn("min-height: var(--meta-height, 24px);", component(".msg-meta"))
            self.assertIn("z-index: 201;", component(".setup-head .setup-window-controls"))
            self.assertIn("fill: #C3D1B3;" if dark else "fill: #2F3B2A;", component(".setup-brand-outline"))
            badge = component(".group-badge.device-head-badge")
            self.assertIn("#0F766E, #0369A1" if dark else "#0D9488, #0284C7", badge)
            self.assertIn("color: #0B1215;" if dark else "color: #FFFFFF;", component(".device-handoff-btn"))
