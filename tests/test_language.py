"""The language in one place (U11): i18n.effective decides it for everything this device says, i18n.system_language is
the only reading of the display language, i18n.LANGS the only list (the pages' and the scripts' copies are checked
here), and client_set_preferences the only writer."""
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import install_snapshot
from swall import health, i18n, settings
from swall.state import Store

ROOT = Path(__file__).resolve().parents[1]
# How the pages and the scripts write a list of the languages: ["zh", "en", "ja"], ('zh','en','ja'), x === "zh" ||
# x === "en" …, { zh: "…", en: "…" }, -cin 'zh','en' (PowerShell), (?:zh|en) (Perl).
_LISTS = [
    re.compile(r"""[\[(]\s*(['"])[a-zA-Z]{2,4}\1(?:\s*,\s*(['"])[a-zA-Z]{2,4}\2)+\s*[\])]"""),
    re.compile(r"""(?:\w+\s*[!=]==\s*"[a-z]{2}"\s*(?:&&|\|\|)\s*)+\w+\s*[!=]==\s*"[a-z]{2}\""""),
    re.compile(r"""\{\s*(?:[a-z]{2}\s*:\s*"[^"\n]*"\s*,?\s*)+\}"""),
    re.compile(r"""-cin\s+'[a-z]{2}'(?:\s*,\s*'[a-z]{2}')+"""),
    re.compile(r"""\(\?:[a-z]{2}(?:\|[a-z]{2})+\)"""),
]


def language_lists(sources, langs):
    """[(file, line, codes)] of every list of language codes in sources ({name: text}) that is not langs. A list of all
    but Chinese or all but English is the others than a fallback (x === "en" || x === "ja" ? x : "zh"), and is langs
    too. (All but English cannot be told from a list that lost English.)"""
    found, langs = [], set(langs)
    for name, text in sources.items():
        for pattern in _LISTS:
            for match in pattern.finditer(text):
                codes = set(re.findall(r"(?<![A-Za-z])([a-z]{2})(?![A-Za-z])", match.group(0)))
                if len(codes & ({"zh", "en", "ja"} | langs)) < 2 or codes == langs:
                    continue
                if len(codes) == len(langs) - 1 and langs in (codes | {"zh"}, codes | {"en"}):
                    continue
                found.append((name, text.count("\n", 0, match.start()) + 1, sorted(codes)))
    return found


def page_and_script_sources():
    files = [*(ROOT / "swall/web/v2").rglob("*.js"), *ROOT.glob("*.ps1"), *ROOT.glob("*.sh"),
             *(ROOT / "swall/tray").glob("*.ps1"), *(ROOT / "release/setup").glob("*.ps1")]
    return {str(f.relative_to(ROOT)): f.read_text("utf-8") for f in sorted(files)}


def setup_program_languages(text):
    """The languages of the Windows setup program (release/setup/DotBridge.iss, [Languages]): Inno Setup calls Chinese
    zhCN."""
    section = re.search(r"^\[Languages\]\s*$(.*?)(?=^\[|\Z)", text, flags=re.M | re.S)
    names = re.findall(r'^Name:\s*"(\w+)"', section[1] if section else "", flags=re.M)
    return ["zh" if name == "zhCN" else name for name in names]


class EffectiveTests(unittest.TestCase):
    def test_nothing_saved_is_the_display_language_and_unreadable_is_chinese(self):
        with patch.object(i18n, "system_language", return_value="ja"):
            for saved, expected in ((None, "ja"), ({}, "ja"), ({"theme": "dark"}, "ja"),
                                    ({"language": "en"}, "en"), ({"language": "fr"}, "zh"), ({"language": None}, "zh"),
                                    ({"language": ["en"]}, "zh"), (settings.Unreadable(), "zh"),
                                    (health.UNREADABLE, "zh"), ([], "zh")):
                with self.subTest(saved=saved):
                    self.assertEqual(i18n.effective(saved), expected)

    def test_the_backends_sentences_follow_the_same_rule(self):
        # Before: with nothing saved the backend said everything in Chinese while the windows and the tray showed the
        # display language (map-config 2.5).
        with tempfile.TemporaryDirectory() as tmp, patch.object(i18n, "system_language", return_value="ja"):
            data = Path(tmp)
            self.assertEqual(i18n.current(data), "ja")
            (data / "settings.json").write_text('{"theme": "dark"}', "utf-8")
            self.assertEqual(i18n.current(data), "ja")
            (data / "settings.json").write_text("{", "utf-8")
            self.assertEqual(i18n.current(data), "zh")
            (data / "settings.json").write_text('{"language": "en"}', "utf-8")
            self.assertEqual(i18n.current(data), "en")

    def test_the_windows_the_tray_and_the_backend_agree_while_nothing_can_be_saved(self):
        from swall import webui
        from swall.tray import core
        with tempfile.TemporaryDirectory() as tmp, patch.object(i18n, "system_language", return_value="en"), \
                patch.object(settings, "_write_locked", side_effect=OSError("disk full")):
            data = Path(tmp) / "data"
            data.mkdir()
            api = webui.Api({"repos": []}, Store(data))
            with patch.object(api, "_available_targets", return_value=[]):
                self.assertEqual(api.client_handshake(), {"ok": True, "language": "en"})
                self.assertEqual({api.drawer_data()["language"], api.client_preferences()["language"], api._lang(),
                                  i18n.current(data), core.Tray(data, None)._lang()}, {"en"})
            self.assertFalse((data / "settings.json").exists())

    def test_the_installer_reads_the_display_language_as_dot_bridge_does(self):
        with patch.object(i18n, "system_language", return_value="ja") as system:
            self.assertEqual(install_snapshot._system_language(), "ja")
        system.assert_called_once_with()


class ScriptLinesTests(unittest.TestCase):
    def test_main_pys_own_lines_follow_the_installations_language_unless_a_script_gives_one(self):
        import contextlib
        import io
        import os
        import main
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ), patch.object(main, "_note"):
            data = Path(tmp) / "data"
            data.mkdir()
            store = Store(data)
            for saved, script, expected in (("en", None, "en"), ("ja", None, "ja"), ("zh", None, "zh"),
                                            ("en", "ja", "ja")):   # the uninstall script's language first
                with self.subTest(saved=saved, script=script):
                    settings.write(data, {"language": saved})
                    os.environ.pop("DOTBRIDGE_LANG", None)
                    os.environ.update({"DOTBRIDGE_LANG": script} if script else {})
                    err = io.StringIO()
                    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                        code = main.main(["farewell", "--stay", "--dry-run", "--repo", "nobody/here"],
                                         config={"repos": []}, store=store)
                    self.assertEqual(code, 1)
                    self.assertTrue(err.getvalue().startswith(i18n.t("grp_bye_error", expected, detail="")),
                                    err.getvalue())


class OneWriterTests(unittest.TestCase):
    def test_set_language_is_client_set_preferences(self):
        from swall import webui
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            data.mkdir()
            api = webui.Api({"repos": []}, Store(data))
            with patch.object(webui.ClientApi, "client_set_preferences", autospec=True,
                              side_effect=webui.ClientApi.client_set_preferences) as write:
                self.assertTrue(api.set_language("en")["ok"])
            write.assert_called_once_with(api, {"language": "en"})
            self.assertEqual(json.loads((data / "settings.json").read_text("utf-8"))["language"], "en")


class ListTests(unittest.TestCase):
    def test_every_list_of_the_languages_is_i18n_langs(self):
        self.assertEqual(install_snapshot.LANGS, tuple(i18n.LANGS))
        script = (ROOT / "swall/web/v2/i18n.js").read_text("utf-8")
        self.assertEqual(json.loads(re.search(r"var LANGS = (\[.*?\]);", script)[1]), list(i18n.LANGS))
        sources = page_and_script_sources()
        self.assertGreater(len(sources), 20)
        self.assertEqual(language_lists(sources, tuple(i18n.LANGS)), [])

    def test_the_setup_programs_languages_are_i18n_langs(self):
        iss = (ROOT / "release/setup/DotBridge.iss").read_text("utf-8-sig")
        self.assertEqual(sorted(setup_program_languages(iss)), sorted(i18n.LANGS))
        # Positive control: one lost, and a Name: line of another section is not a language.
        lost = '[Languages]\r\nName: "en"; MessagesFile: "a"\r\nName: "zhCN"\r\n\r\n[Files]\r\nName: "ja"\r\n'
        self.assertEqual(setup_program_languages(lost), ["en", "zh"])

    def test_positive_control_a_list_that_is_not_langs_is_found(self):
        sources = page_and_script_sources()
        # A language added to i18n.LANGS: every list written elsewhere is found.
        added = language_lists(sources, (*i18n.LANGS, "ko"))
        self.assertGreaterEqual(len(added), 10)
        self.assertIn("swall/web/v2/setup.js", {name.replace("\\", "/") for name, _, _ in added})
        self.assertIn("install_mac.sh", {name for name, _, _ in added})
        # One list that lost a language, written in each way, and one that has one too many.
        for source in ('var L = ["zh", "en"];', 'if (l === "zh" || l === "en") {}', 'var m = { zh: "a", en: "b" };',
                       "$x -cin 'zh','en'", "/(?:zh|en)/", 'var L = ["zh", "en", "ja", "ko"];'):
            with self.subTest(source=source):
                self.assertEqual(len(language_lists({"x": source}, tuple(i18n.LANGS))), 1)


if __name__ == "__main__":
    unittest.main()
