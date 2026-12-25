"""The user's own words that go along with a handoff, by kind of session (the settings' handoff_words_new and
handoff_words_running). Fictional groups, members and sessions only."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from swall import handoff, i18n, session_inbox
from swall.state import read_json
from tests.test_outbox import A
from tests.test_session_inbox import _On

HARD = 'say "hi" \'there\' \\ C:\\x\\ & echo no > gone.txt | more; $(whoami) `id` %PATH% $env:X ^ !! --flag\nsecond  line\\'


class _Words(_On):
    def words(self, **values):
        result = self.api.client_set_preferences({"handoff_words": values})
        self.assertTrue(result["ok"], result)

    def saved(self):
        return {key: value for key, value in read_json(self.store.data / "settings.json", {}).items()
                if key.startswith("handoff_words")}

    def opened(self):
        """What the last session was opened with."""
        return self.calls["launcher"].call_args.args[0]


class WordsTests(_Words):
    def test_a_new_session_is_told_to_pick_up_where_the_project_is_and_who_sent_it(self):
        for lang in i18n.LANGS:
            with self.subTest(lang=lang):
                self.assertTrue(self.api.client_set_preferences({"language": lang})["ok"])
                self.assertTrue(self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "new")["ok"])
                note = str(handoff.note_path(self.store, self.records()[-1]["note"]))
                self.assertEqual(self.opened(), ["/opt/ai/claude", i18n.t("handoff_inbox_line", lang, path=note, words=i18n.t(
                    "handoff_words", lang, words=i18n.t("handoff_words_new", lang)))])

    def test_each_kind_of_session_has_its_own_words_and_the_fixed_ones_stay(self):
        self.words(new="for the new one", running="for the open one")
        self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "new")
        self.api.handoff_confirm(self.preview(A)["token"], "clipboard")
        self.running(A)
        said = dict(new=self.opened()[-1], copied=self.calls["copier"].call_args.args[0], open=self.prompt("one"))
        for where, text in said.items():
            with self.subTest(where=where):
                own, other = ("for the new one", "for the open one")[::1 if where == "new" else -1]
                self.assertIn(own, text)
                self.assertNotIn(other, text)
                self.assertIn(str(handoff.note_path(self.store, self.records()[0]["note"])), text)
                self.assertIn("改文件、回信之前先等用户点头", text)

    def test_cleared_nothing_is_added_and_the_default_is_no_text_of_the_users(self):
        self.words(new="", running="  \n ")
        self.assertEqual(self.saved(), {"handoff_words_new": ""})   # the open ones' default is empty already
        self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "new")
        note = str(handoff.note_path(self.store, self.records()[-1]["note"]))
        self.assertEqual(self.opened()[-1], handoff.t("handoff_inbox_line", "zh", path=note, words=""))
        self.words(new=i18n.t("handoff_words_new", "zh"))   # as it was: it follows the display language again
        self.assertEqual(self.saved(), {})
        self.api.client_set_preferences({"language": "en"})
        shown = self.api.client_preferences()["handoff_words"]
        self.assertEqual(shown["text"], dict(new=i18n.t("handoff_words_new", "en"), running=""))
        self.assertEqual(shown["text"], shown["default"])

    def test_the_card_shows_what_is_said(self):
        self.words(new="read me first")
        shown = self.api.client_preferences()["handoff_words"]
        self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "new")
        note = str(handoff.note_path(self.store, self.records()[-1]["note"]))
        self.assertEqual(shown["line"]["new"].replace("{words}", shown["wrap"].replace("{words}", shown["text"]["new"]))
                         .replace("{path}", note), self.opened()[-1])
        self.running(A)
        self.assertEqual(shown["line"]["running"].replace("{words}", "").replace("{path}", note) + "\n", self.prompt("one"))

    def test_what_is_not_such_words_is_refused_and_changes_nothing(self):
        self.words(new="mine")
        for bad in ({}, [], "x", None, {"new": 1}, {"new": None}, {"later": "x"}, {"new": "x" * (handoff.WORDS_MAX + 1)}):
            with self.subTest(bad=str(bad)[:20]):
                self.assertFalse(self.api.client_set_preferences({"handoff_words": bad}).get("ok"))
        self.assertEqual(self.saved(), {"handoff_words_new": "mine"})
        self.words(new=" " + "x" * handoff.WORDS_MAX + "\n")   # what is around it does not count

    def test_only_what_the_user_hands_over_comes_with_them(self):
        self.words(new="MINE", running="MINE")
        note = self.store.data / "handoff" / ("0" * 24 + ".md")
        note.parent.mkdir(exist_ok=True)
        note.write_text("x", "utf-8")
        for origin in handoff.TOLD:
            with self.subTest(origin=origin):
                name = handoff.queue_for_session(self.store, self.work, note, session="a" * 24, origin=origin)
                line = session_inbox.read(os.path.join(session_inbox.inbox_dir(self.store.data), name))["line"]
                self.assertEqual("MINE" in line, origin in ("clicked", "device"))
                self.assertNotIn("{words}", line)
        # Nor does one opened for a message to a remote group: it says nothing of where it comes from (origin).
        handoff.open_handoff(self.repo, note, "claude-cli", data=self.store.data, workspace=self.work, available=["claude-cli"])
        self.assertEqual(self.opened()[-1], i18n.t("handoff_prompt", "zh", path=note.resolve()))

    def test_an_open_session_gets_them_on_one_line(self):
        self.words(running="first\nsecond")
        self.running(A)
        self.assertIn("“first second”", self.prompt("one"))

    def test_control_characters_are_no_words(self):
        self.assertEqual(handoff.clean_words(" a\x1b[31m\x00b\u2028c\r\nd\te \n"), "a[31mbc\nd e")


class LinkTests(_Words):
    def link(self, target="codex"):
        result = self.api.handoff_confirm(self.preview(A)["token"], target, "new")
        self.assertEqual(result["results"][0]["outcome"], "prefilled", result)
        url = self.calls["opener"].call_args.args[0]
        self.assertLessEqual(len(url), handoff.LINK_MAX)
        return parse_qs(urlsplit(url).query)["prompt"][0]

    def test_words_with_no_room_in_a_link_go_by_a_file(self):
        self.words(new="short")
        self.assertIn("“short”", self.link())
        there = self.store.data / "handoff" / handoff.WORDS_FILE
        self.assertFalse(there.exists())
        self.words(new="长" * 900 + "END")
        said = self.link()
        self.assertEqual(there.read_text("utf-8"), "长" * 900 + "END\n")
        self.assertIn(str(there.resolve()), said)
        self.assertIn(str(handoff.note_path(self.store, self.records()[-1]["note"])), said)
        self.assertNotIn("长长", said)

    def test_a_link_with_less_room_says_it_in_short_and_the_fixed_ones_stay(self):
        self.words(new="长" * 1000)
        for lang, wait in (("zh", "先等用户点头"), ("en", "Wait for the user to agree"), ("ja", "了承を得てから")):
            self.assertTrue(self.api.client_set_preferences({"language": lang})["ok"])
            room, told = handoff.LINK_MAX, []
            while len(told) < 4:
                with patch.object(handoff, "LINK_MAX", room):
                    self.api.handoff_confirm(self.preview(A)["token"], "codex", "new")
                url = self.calls["opener"].call_args.args[0]
                said = parse_qs(urlsplit(url).query)["prompt"][0]
                note = str(handoff.note_path(self.store, self.records()[-1]["note"]))
                with self.subTest(lang=lang, room=room):
                    self.assertIn(note, said)
                    if len(told) < 3:
                        self.assertLessEqual(len(url), room)
                        self.assertIn(wait, said)
                        self.assertEqual(handoff.WORDS_FILE in said, len(told) < 2)
                    else:   # no room at all: what the file itself says
                        self.assertEqual(said, i18n.t("handoff_prompt", lang, path=note))
                told.append(said)
                room = len(url) - 1
            self.assertEqual([len(one) for one in told], sorted(map(len, told), reverse=True))

    def test_the_words_as_they_come_leave_the_fixed_ones_their_room(self):
        # In every language, where the folders' names take nine times their length.
        long = self.store.data / "handoff" / ("g-" + "0" * 16) / ("0" * 24 + ".md")
        with patch.object(handoff, "handoff_dir", side_effect=lambda data: Path("D:/マイドキュメント/仕事のツール/共有フォルダ/data/handoff")), \
                patch.object(handoff, "_check_path", side_effect=lambda path, data: path), patch.object(handoff, "write_text_atomic"):
            path = Path("D:/マイドキュメント/仕事のツール/共有フォルダ/data/handoff") / long.relative_to(self.store.data / "handoff")
            for lang in i18n.LANGS:
                for origin in ("clicked", "device"):
                    lengths = [len(handoff._link("claude", text, "D:/マイドキュメント/仕事のツール/プロジェクト", None))
                               for text in handoff._shorter(self.store.data, path, lang, origin=origin, count=3)]
                    with self.subTest(lang=lang, origin=origin):
                        self.assertLessEqual(lengths[1], handoff.LINK_MAX)   # in short, with the user's words by a file


@unittest.skipUnless(sys.platform == "win32", "Windows starts it with no shell; elsewhere test_handoff has the script")
class ArgumentTests(unittest.TestCase):
    def test_whatever_is_written_reaches_the_program_as_one_argument(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            (tmp / "echo.py").write_text("import json, sys\nopen(sys.argv[1], 'w', encoding='utf-8').write("
                                         "json.dumps(sys.argv[2:]))\n", "utf-8")
            started = []
            real = subprocess.Popen
            with (patch.object(handoff, "CREATE_NEW_CONSOLE", 0x08000000),   # CREATE_NO_WINDOW
                  patch.object(subprocess, "Popen", side_effect=lambda *a, **k: started.append(real(*a, **k)))):
                texts = [HARD, "先读这个：\n“引号” \"x\"\\", "x" * 8000, "--resume", "\\\\\"", "a\n\n\nb"]
                for number, text in enumerate(texts):
                    handoff._launch_cli([sys.executable, "-I", str(tmp / "echo.py"), str(tmp / f"{number}.json"),
                                         *handoff._cli_arguments("codex", handoff.clean_words(text))], tmp, None)
            for process in started:
                self.assertEqual(process.wait(60), 0)
            for number, text in enumerate(texts):
                with self.subTest(text=text[:20]):
                    self.assertEqual(json.loads((tmp / f"{number}.json").read_text("utf-8")), [handoff.clean_words(text)])
            self.assertEqual(sorted(p.suffix for p in tmp.iterdir()), [".json"] * len(texts) + [".py"])   # no gone.txt


if __name__ == "__main__":
    unittest.main()
