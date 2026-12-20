import ast
import importlib.util
import json
from pathlib import Path
import re
from string import Formatter
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from swall import backends, i18n

CATALOG_DIR = Path(i18n.__file__).with_name("catalog")
# Chinese wire values that English values in i18n.py quote on purpose. A catalog module lists its own in EN_CJK_OK.
I18N_EN_CJK_OK = {
    "announcement_system": ("\u4f4e", "\u4e2d", "\u9ad8"),
    "analysis_system": ("\uff20",),
    "mention \u53ea\u5141\u8bb8\u201c\u662f\u201d\u6216\u201c\u5426\u201d": ("\u662f", "\u5426"),
    "type \u53ea\u5141\u8bb8\u4ea4\u63a5\u3001\u63d0\u95ee\u3001\u56de\u590d\u3001\u8bf7\u6c42\u3001\u95f2\u804a": ("\u4ea4\u63a5", "\u63d0\u95ee", "\u56de\u590d", "\u8bf7\u6c42", "\u95f2\u804a"),
    "type \u53ea\u5141\u8bb8\u4ea4\u63a5\u3001\u63d0\u95ee\u3001\u56de\u590d\u3001\u8bf7\u6c42": ("\u4ea4\u63a5", "\u63d0\u95ee", "\u56de\u590d", "\u8bf7\u6c42"),
    "\u4fe1\u5934\u4e4b\u540e\u9700\u8981\u552f\u4e00\u7684\u201c## \u5df2\u8bfb\u786e\u8ba4\u201d": ("\u5df2\u8bfb\u786e\u8ba4",),
    "contracts.md \u9700\u8981\u552f\u4e00\u7684\u201c\u6210\u5458\u540d\u5355\u201d\u7ae0\u8282": ("\u6210\u5458\u540d\u5355",),
}


def _forms(value):
    return list(value.values()) if isinstance(value, dict) else [value]


def _fields(value):
    return {field for form in _forms(value) for _, field, _, _ in Formatter().parse(form) if field}


def _bad_fields(values):
    """True unless each value has the fields of zh (values[0]) and each plural form has them all but {n}."""
    fields = _fields(values[0])
    return any(_fields(value) != fields or any(fields - {"n"} - _fields(form) for form in _forms(value))
               for value in values)


def _stray_cjk(en, zh, allowed=()):
    """Chinese or Japanese runs in an English value, except wire values listed for the key that zh has too."""
    en, zh = " ".join(_forms(en)), " ".join(_forms(zh))
    runs = re.findall("[\u3000-\u303f\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]+", en)
    return [run for run in runs if run not in allowed or run not in zh]


def _catalog_problems(module):
    """[(problem, key)] for one catalog module (see swall/catalog and i18n._merge)."""
    problems = []
    rows = []
    for key, values in getattr(module, "MESSAGES", {}).items():
        if not re.fullmatch("[a-z][a-z0-9_]*", key):
            problems.append(("key", key))
        if not isinstance(values, tuple) or len(values) != 3:
            problems.append(("shape", key))
            continue
        rows.append((key, values))
    for key, values in getattr(module, "DIAGNOSTICS", {}).items():
        if not isinstance(values, tuple) or len(values) != 2 or not all(isinstance(v, str) for v in values):
            problems.append(("shape", key))
            continue
        rows.append((key, (key, *values)))
    same_ok = set(getattr(module, "SAME_OK", ()))
    en_ok = getattr(module, "EN_CJK_OK", {})
    for key, (zh, en, ja) in rows:
        values = (zh, en, ja)
        if any(isinstance(v, dict) and set(v) != {"one", "other"} for v in values):
            problems.append(("plural", key))
        elif not all(form.strip() for v in values for form in _forms(v)):
            problems.append(("empty", key))
        elif _bad_fields(values):
            problems.append(("fields", key))
        # Chinese left in English must be a wire value listed on purpose in EN_CJK_OK.
        elif _stray_cjk(en, zh, en_ok.get(key, ())):
            problems.append(("en", key))
        # A Japanese value that copies Chinese text must be listed on purpose in SAME_OK.
        elif ja == zh and re.search("[\u3400-\u9fff]", " ".join(_forms(zh))) and key not in same_ok:
            problems.append(("same", key))
    known = {key for key, _ in rows}
    problems += [("same_ok", key) for key in sorted(same_ok - known)]
    problems += [("en_ok", key) for key in sorted(set(en_ok) - known)]
    return problems


def _catalog_module(name, **tables):
    module = ModuleType(f"swall.catalog.{name}")
    module.__dict__.update(tables)
    return module


def _fresh_i18n(modules):
    """Run swall/i18n.py again as a new module whose catalog modules are the given ones; swall.i18n is untouched."""
    spec = importlib.util.spec_from_file_location("swall._i18n_copy", i18n.__file__)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {f"swall.catalog.{name}": given for name, given in modules.items()}):
        spec.loader.exec_module(module)
    return module


class LanguageTests(unittest.TestCase):
    def test_catalogs_have_identical_keys_and_substitutions(self):
        catalogs = i18n.CATALOGS
        self.assertEqual(set(catalogs), {"zh", "en", "ja"})
        self.assertLessEqual(I18N_EN_CJK_OK.keys(), catalogs["zh"].keys())
        en_ok = dict(I18N_EN_CJK_OK)
        for name in i18n._CATALOG_MODULES:
            en_ok.update(getattr(importlib.import_module(f"swall.catalog.{name}"), "EN_CJK_OK", {}))
        for lang, catalog in catalogs.items():
            self.assertEqual(catalog.keys(), catalogs["zh"].keys())
            for key, source in catalogs["zh"].items():
                with self.subTest(lang=lang, key=key):
                    for value in (source, catalog[key]):
                        if isinstance(value, dict):
                            self.assertEqual(set(value), {"one", "other"})
                    fields = _fields(source)
                    self.assertEqual(_fields(catalog[key]), fields)
                    for form in _forms(catalog[key]):
                        self.assertTrue(form.strip())
                        self.assertLessEqual(fields - {"n"}, _fields(form))   # a plural form may only drop {n}
                        self.assertTrue(form.format(**dict.fromkeys(fields, "test")))
                    if lang == "en":
                        self.assertEqual(_stray_cjk(catalog[key], source, en_ok.get(key, ())), [])

    def test_module_catalogs_are_pure_data_with_the_documented_shapes(self):
        names = sorted(path.stem for path in CATALOG_DIR.glob("*.py") if path.stem != "__init__")
        self.assertEqual(names, sorted(i18n._CATALOG_MODULES))
        self.assertEqual((CATALOG_DIR / "__init__.py").read_bytes().strip(), b"")
        for name in names:
            with self.subTest(name=name):
                tree = ast.parse((CATALOG_DIR / f"{name}.py").read_text("utf-8"))
                self.assertTrue(ast.get_docstring(tree))   # a docstring first, then only the tables
                for node in tree.body[1:]:
                    self.assertIsInstance(node, ast.Assign)   # no imports, calls or functions
                    self.assertIn(node.targets[0].id, ("MESSAGES", "DIAGNOSTICS", "FIELDS", "SAME_OK", "EN_CJK_OK"))
                    ast.literal_eval(node.value)
                module = importlib.import_module(f"swall.catalog.{name}")
                self.assertEqual(_catalog_problems(module), [])
                for key, values in module.MESSAGES.items():
                    self.assertEqual([i18n.CATALOGS[lang][key] for lang in i18n.LANGS], list(values))
                for key, values in module.DIAGNOSTICS.items():
                    self.assertEqual([i18n.CATALOGS[lang][key] for lang in i18n.LANGS], [key, *values])

    def test_import_merges_every_module_catalog(self):
        modules = {name: _catalog_module(name, MESSAGES={f"probe_{name}": (f"\u63a2\u9488 {name}", f"Probe {name}",
                                                                     f"\u30d7\u30ed\u30fc\u30d6 {name}")})
                 for name in i18n._CATALOG_MODULES}
        modules["api"].DIAGNOSTICS = {"\u63a2\u9488 {label} \u574f\u4e86": ("Probe {label} is broken.", "\u30d7\u30ed\u30fc\u30d6 {label} \u304c\u58ca\u308c\u3066\u3044\u307e\u3059\u3002")}
        modules["api"].FIELDS = {"label": "[a-z]+"}
        copy = _fresh_i18n(modules)
        for name in i18n._CATALOG_MODULES:
            self.assertEqual([copy.t(f"probe_{name}", lang) for lang in copy.LANGS],
                             [f"\u63a2\u9488 {name}", f"Probe {name}", f"\u30d7\u30ed\u30fc\u30d6 {name}"])
        self.assertEqual(copy.diagnostic("\u63a2\u9488 abc \u574f\u4e86", "en"), "Probe abc is broken.")
        self.assertEqual(copy.diagnostic("\u63a2\u9488 abc \u574f\u4e86", "ja"), "\u30d7\u30ed\u30fc\u30d6 abc \u304c\u58ca\u308c\u3066\u3044\u307e\u3059\u3002")
        self.assertEqual(copy.diagnostic("\u63a2\u9488 ABC \u574f\u4e86", "en"), "\u63a2\u9488 ABC \u574f\u4e86")   # the module's field pattern
        self.assertNotIn("probe_api", i18n.CATALOGS["zh"])
        modules["api"].MESSAGES = {"no_ai": ("\u4e2d", "en", "\u65e5")}
        with self.assertRaisesRegex(ValueError, "'no_ai' is defined in both i18n and api"):
            _fresh_i18n(modules)
        modules["api"].MESSAGES = {"probe_groups": ("\u4e2d", "en", "\u65e5")}
        with self.assertRaisesRegex(ValueError, "'probe_groups' is defined in both groups and api"):
            _fresh_i18n(modules)

    def test_module_catalog_checks_catch_bad_entries(self):
        good = SimpleNamespace(MESSAGES={"group_joined": ("\u5df2\u52a0\u5165", "Joined", "\u53c2\u52a0\u3057\u307e\u3057\u305f"),
                                         "letters_n": ("{n} \u5c01", {"one": "One letter", "other": "{n} letters"}, "{n} \u901a"),
                                         "risk_high": ("\u9ad8", "High", "\u9ad8"),
                                         "risk_levels": ("\u98ce\u9669\uff1a\u4f4e\u3001\u4e2d\u6216\u9ad8", "Risk: \u4f4e, \u4e2d or \u9ad8", "\u30ea\u30b9\u30af\uff1a\u4f4e\u30fb\u4e2d\u30fb\u9ad8")},
                               DIAGNOSTICS={"\u8be5\u7fa4\u4e3a\u53ea\u8bfb": ("This group is read-only.", "\u8aad\u307f\u53d6\u308a\u5c02\u7528\u306e\u30b0\u30eb\u30fc\u30d7\u3067\u3059\u3002")},
                               SAME_OK=("risk_high",), EN_CJK_OK={"risk_levels": ("\u4f4e", "\u4e2d", "\u9ad8")})
        self.assertEqual(_catalog_problems(good), [])
        for bad, problem in ((dict(MESSAGES={"Bad Key": ("\u4e2d", "en", "\u65e5")}), "key"),
                             (dict(MESSAGES={"two": ("\u4e2d", "en")}), "shape"),
                             (dict(MESSAGES={"empty": ("\u4e2d", " ", "\u65e5")}), "empty"),
                             (dict(MESSAGES={"plural": ("\u4e2d", {"one": "a"}, "\u65e5")}), "plural"),
                             (dict(MESSAGES={"fields": ("{n} \u4e2d", "{count} en", "{n} \u65e5")}), "fields"),
                             (dict(MESSAGES={"letters_in": ("{group} \u91cc {n} \u5c01", {"one": "1 letter", "other": "{n} letters in {group}"},
                                                            "{group} \u306b {n} \u901a")}), "fields"),
                             (dict(MESSAGES={"left": ("\u539f\u4fe1\u7248\u672c\u5df2\u53d8\u5316", "Failed: \u539f\u4fe1\u7248\u672c\u5df2\u53d8\u5316", "\u5931\u6557")}), "en"),
                             (dict(MESSAGES={"short": ("\u8be5\u7fa4\u4e3a\u53ea\u8bfb", "This group is \u53ea\u8bfb", "\u8aad\u307f\u53d6\u308a\u5c02\u7528\u3067\u3059")}), "en"),
                             (dict(DIAGNOSTICS={"\u9080\u8bf7\u5df2\u53d1\u9001\u7ed9 {name}": ("Invite sent to {name} \u5df2\u53d1\u9001", "{name} \u306b\u62db\u5f85\u3092\u9001\u308a\u307e\u3057\u305f")}), "en"),
                             (dict(MESSAGES={"risk": ("\u98ce\u9669", "Risk: \u4f4e", "\u30ea\u30b9\u30af")}, EN_CJK_OK={"risk": ("\u4f4e",)}), "en"),
                             (dict(MESSAGES={"copy": ("\u539f\u4fe1\u7248\u672c\u5df2\u53d8\u5316", "Changed.", "\u539f\u4fe1\u7248\u672c\u5df2\u53d8\u5316")}), "same"),
                             (dict(DIAGNOSTICS={"\u8be5\u7fa4\u4e3a\u53ea\u8bfb": ("Read-only.",)}), "shape"),
                             (dict(SAME_OK=("missing",)), "same_ok"),
                             (dict(EN_CJK_OK={"missing": ("\u4f4e",)}), "en_ok")):
            with self.subTest(problem=problem, bad=bad):
                problems = _catalog_problems(SimpleNamespace(**bad))
                self.assertEqual([p[0] for p in problems], [problem])

    def test_merge_refuses_any_key_with_two_sources(self):
        def merged(*modules, messages=None, diagnostics=None, fields=None):
            tables = (dict(messages or {"base_key": ("中", "en", "日")}),
                      dict(diagnostics or {"基础原文": ("Base.", "基本。")}), dict(fields or {"name": ".+"}))
            i18n._merge([(f"m{i}", module) for i, module in enumerate(modules)], *tables)
            return tables

        one = SimpleNamespace(MESSAGES={"new_key": ("新", "New", "新しい")},
                              DIAGNOSTICS={"新原文 {label}": ("New {label}.", "新しい {label}。")},
                              FIELDS={"label": "[^ ]+"})
        messages, diagnostics, fields = merged(one, SimpleNamespace(DIAGNOSTICS={"另一句": ("Other.", "他。")}))
        self.assertEqual(set(messages), {"base_key", "new_key"})
        self.assertEqual(set(diagnostics), {"基础原文", "新原文 {label}", "另一句"})
        self.assertEqual(fields, {"name": ".+", "label": "[^ ]+"})
        merged(one, SimpleNamespace(FIELDS={"label": "[^ ]+"}))   # the same pattern twice is fine
        for clash in (SimpleNamespace(MESSAGES={"base_key": ("a", "b", "c")}),
                      SimpleNamespace(DIAGNOSTICS={"基础原文": ("a", "b")}),
                      SimpleNamespace(DIAGNOSTICS={"new_key": ("a", "b")}),
                      SimpleNamespace(MESSAGES={"新原文 {label}": ("a", "b", "c")}),
                      SimpleNamespace(FIELDS={"name": "[a-z]+"}),
                      SimpleNamespace(FIELDS={"label": ".+"})):
            with self.subTest(clash=clash), self.assertRaises(ValueError):
                merged(one, clash)
        self.assertFalse(i18n._MESSAGES.keys() & i18n._DIAGNOSTICS.keys())

    def test_unit_templates_translate_at_the_boundary(self):
        template = "{name} 已加入群 {label}"
        with patch.dict(i18n._FIELDS, label=".+?"), \
                patch.dict(i18n.CATALOGS["en"], {template: "{name} joined {label}"}), \
                patch.dict(i18n.CATALOGS["ja"], {template: "{name} が {label} に参加しました"}), \
                patch.dict(i18n.CATALOGS["zh"], {template: template}), \
                patch.object(i18n, "_PATTERNS", [*i18n._PATTERNS, (i18n._pattern(template), template)]):
            self.assertEqual(i18n.diagnostic("Nova 已加入群 星图", "en"), "Nova joined 星图")
            self.assertEqual(i18n.diagnostic("Nova 已加入群 星图", "ja"), "Nova が 星图 に参加しました")
            self.assertEqual(i18n.diagnostic("Nova 已加入群 星图", "zh"), "Nova 已加入群 星图")

    def test_tn_picks_the_english_plural_form(self):
        value = {"zh": "{n} 封信", "en": {"one": "{n} letter in {group}", "other": "{n} letters in {group}"},
                 "ja": "{n} 通"}
        with patch.dict(i18n.CATALOGS["zh"], letters=value["zh"]), \
                patch.dict(i18n.CATALOGS["en"], letters=value["en"]), \
                patch.dict(i18n.CATALOGS["ja"], letters=value["ja"]):
            self.assertEqual(i18n.tn("letters", 1, "en", group="sky"), "1 letter in sky")
            for n in (0, 2, 21):
                self.assertEqual(i18n.tn("letters", n, "en", group="sky"), f"{n} letters in sky")
            self.assertEqual(i18n.tn("letters", 1, "zh"), "1 封信")
            self.assertEqual(i18n.tn("letters", 3, "ja"), "3 通")
        self.assertEqual(i18n.tn("format_error", 2, "en", detail="x"), i18n.t("format_error", "en", detail="x"))

    def test_system_language_reads_the_display_language_and_defaults_to_english(self):
        locale_names = (("Chinese (Simplified)_China", "zh"), ("zh_CN", "zh"), ("Japanese_Japan", "ja"),
                        ("ja_JP", "ja"), ("English_United States", "en"), ("French_France", "en"),
                        ("fr_FR", "en"), (None, "en"), ("", "en"))
        with patch.object(i18n.sys, "platform", "win32"):
            for langid, expected in ((0x0804, "zh"), (0x0404, "zh"), (0x0409, "en"), (0x0809, "en"),
                                     (0x0411, "ja"), (0x040C, "en"), (0x0412, "en"),
                                     (0x0511, "en")):   # primary ID 0x111: the whole 10-bit field counts
                with self.subTest(langid=hex(langid)), patch.object(i18n, "_windows_ui_language", return_value=langid), \
                        patch("swall.i18n.locale.getlocale", return_value=("Chinese (Simplified)_China", "936")):
                    self.assertEqual(i18n.system_language(), expected)
            for failure in (dict(return_value=0), dict(side_effect=OSError), dict(side_effect=AttributeError)):
                for name, expected in locale_names:
                    with self.subTest(failure=failure, name=name), \
                            patch.object(i18n, "_windows_ui_language", **failure), \
                            patch("swall.i18n.locale.getlocale", return_value=(name, None)):
                        self.assertEqual(i18n.system_language(), expected)
        with patch.object(i18n.sys, "platform", "darwin"):
            for tags, expected in ((["ja-JP", "en-US"], "ja"), (["zh-Hans-CN"], "zh"), (["zh-Hant-TW"], "zh"),
                                   (["fr-FR", "zh-Hans"], "zh"), (["en_GB"], "en"), (["fr-FR", "de-DE"], "en")):
                with self.subTest(tags=tags), patch.object(i18n, "_mac_preferred_languages", return_value=tags), \
                        patch("swall.i18n.locale.getlocale", return_value=("ja_JP", "UTF-8")):
                    self.assertEqual(i18n.system_language(), expected)
            for failure in (dict(return_value=[]), dict(side_effect=ImportError), dict(side_effect=RuntimeError)):
                with self.subTest(failure=failure), patch.object(i18n, "_mac_preferred_languages", **failure), \
                        patch("swall.i18n.locale.getlocale", return_value=("ja_JP", "UTF-8")):
                    self.assertEqual(i18n.system_language(), "ja")
        with patch.object(i18n.sys, "platform", "linux"), patch("swall.i18n.locale.getlocale", side_effect=ValueError):
            self.assertEqual(i18n.system_language(), "en")

    @unittest.skipUnless(sys.platform == "win32", "Windows API")
    def test_windows_ui_language_calls_the_api_with_a_full_signature(self):
        from tests import WINDOWS_UI_LANGUAGE   # the real one (the suite shows Chinese otherwise)
        langid = WINDOWS_UI_LANGUAGE()
        self.assertIsInstance(langid, int)
        self.assertTrue(0 < langid <= 0xFFFF)
        self.assertEqual(i18n._ui_language.argtypes, ())
        self.assertEqual(i18n._ui_language.restype.__name__, "c_ushort")
        with patch.object(i18n, "_windows_ui_language", WINDOWS_UI_LANGUAGE):
            self.assertIn(i18n.system_language(), i18n.LANGS)

    def test_wizard_saves_the_detected_language_only_when_none_is_saved(self):
        from swall import webui
        from swall.state import Store
        with TemporaryDirectory() as tmp:
            wizard = webui._Wizard({"repos": []}, Store(Path(tmp)))
            with patch.object(i18n, "system_language", return_value="ja") as detect:
                self.assertEqual(wizard.client_handshake()["language"], "ja")
                i18n.save(Path(tmp), "en")
                self.assertEqual(wizard.client_handshake()["language"], "en")
            detect.assert_called_once_with()
            self.assertEqual(i18n.current(Path(tmp)), "en")

    def test_saved_device_notices_use_connection_wording_after_upgrade(self):
        for old, new in (("本机已被移出设备名单", "本机已断开连接，已停止收发消息"),
                         ("申请已过期，请重新申请", "连接请求已过期，请重新连接"),
                         ("申请已被拒绝或删除，请重新申请", "连接请求已被拒绝或删除，请重新连接"),
                         ("本机申请已被替换，请重新申请", "连接请求已被替换，请重新连接")):
            for lang in ("zh", "en", "ja"):
                self.assertEqual(i18n.diagnostic(old, lang), i18n.t(new, lang))

    def test_default_and_independent_settings(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            settings = data / "settings.json"
            self.assertEqual(i18n.current(data), "zh")
            for raw in ('null', '{', '{"language":[]}', '{"language":"fr"}',
                        '{"language":"ja","language":"en"}'):
                settings.write_text(raw, encoding="utf-8")
                self.assertEqual(i18n.current(data), "zh")
            settings.write_text('{"extra":42}', encoding="utf-8")
            i18n.save(data, "en")
            # Without a local, confirmed choice, a config default never enables analysis.
            self.assertEqual(backends.selection({"ai_backend": "agy"}, data)[0], "none")
            backends.save_selection({"codex_path": sys.executable}, data, "codex")
            self.assertEqual(i18n.current(data), "en")
            i18n.save(data, "ja")
            self.assertEqual(json.loads(settings.read_text("utf-8")),
                             {"language": "ja", "ai_backend": "codex", "ai_choice_pending": False,
                              "ai_config_backend": None, "extra": 42})
