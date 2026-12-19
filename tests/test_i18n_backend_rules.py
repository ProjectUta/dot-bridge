"""Backend integration of the interface languages: one language rule for the tray and the windows, the first
saved language, the update's language, warning titles, errors set inside other sentences and the catalogs' terms."""
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from swall import backends, i18n, webui
from swall.state import Store
from swall.tray import core

LANGS = ("zh", "en", "ja")


class LanguageRuleTests(unittest.TestCase):
    """Before a language is saved, the tray and the first window show the same one."""

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "data"
        self.data.mkdir()
        self.store = Store(self.data)
        self.config = {"repos": []}
        self.settings = self.data / "settings.json"
        ring = patch("swall.health.ring")
        ring.start()
        self.addCleanup(ring.stop)

    def shown(self, api):
        """The languages of the tray, the window title, the setup pages and the handshake, in that order."""
        with patch.object(api, "_available_targets", return_value=[]):   # no AI CLI detection
            preferences = api.client_preferences()["language"]
        return (core.Tray(self.data, None)._lang(), webui._window_language(api), preferences,
                api.client_handshake()["language"])

    def test_nothing_saved_shows_the_display_language_everywhere_and_saves_it(self):
        for system in LANGS:
            for before in (None, b'{"theme": "dark"}'):
                with self.subTest(system=system, before=before), \
                        patch.object(i18n, "system_language", return_value=system):
                    self.settings.unlink(missing_ok=True)
                    if before:
                        self.settings.write_bytes(before)
                    for api in (webui.Api(self.config, self.store), webui._Wizard(self.config, self.store)):
                        self.assertEqual(self.shown(api), (system,) * 4)
                        self.assertEqual(backends.read_settings(self.data)["language"], system)
                        self.settings.write_bytes(before or b"{}")

    def test_unreadable_or_unknown_settings_read_chinese_everywhere_and_stay(self):
        for raw in (b"{", b"[]", b'{"language": "fr"}'):
            for api in (webui.Api(self.config, self.store), webui._Wizard(self.config, self.store)):
                with self.subTest(raw=raw, api=type(api).__name__), \
                        patch.object(i18n, "system_language", return_value="ja"):
                    self.settings.write_bytes(raw)
                    self.assertEqual(self.shown(api), ("zh",) * 4)
                    self.assertEqual(self.settings.read_bytes(), raw)   # never replaced

    def test_pages_keep_one_language_when_settings_cannot_be_written(self):
        # With nothing saved the backend answers in Chinese. Pages started in the display language would turn
        # Chinese at their first refresh, so the handshake, the preferences and the window say Chinese too.
        for api in (webui.Api(self.config, self.store), webui._Wizard(self.config, self.store)):
            with self.subTest(api=type(api).__name__), patch.object(i18n, "system_language", return_value="en"), \
                    patch.object(api, "_available_targets", return_value=[]), \
                    patch("swall.clientapi.updates.install", return_value={"ok": True}) as install:
                self.settings.unlink(missing_ok=True)

                def pages():
                    api.client_update_install("hash", True)
                    return [api.client_handshake()["language"], api.drawer_data()["language"],
                            api.get_settings()["language"], api.get_state()["language"],
                            api.client_preferences()["language"], webui._window_language(api),
                            install.call_args.args[2]]
                with patch.object(backends, "_update_settings_locked", side_effect=OSError("disk full")):
                    self.assertEqual(api.client_handshake(), {"ok": True, "language": "zh"})
                    self.assertEqual(pages(), ["zh"] * 7)
                    self.assertEqual(api.client_set_backend("none")["error"], i18n.t("no_ai_confirm", "zh"))
                    # The tray is another process: it cannot know, and goes on with the display language.
                    self.assertEqual(core.Tray(self.data, None)._lang(), "en")
                self.assertFalse(self.settings.exists())
                self.assertEqual(api.client_handshake(), {"ok": True, "language": "en"})   # saved at the next try
                self.assertEqual(pages(), ["en"] * 7)

    def test_the_window_reads_a_busy_settings_file_again_as_the_tray_does(self):
        # Another process replaces settings.json: one refused read must not show the window in Chinese.
        from swall import health
        i18n.save(self.data, "en")
        api = webui.Api(self.config, self.store)
        real, refused = health._open_shared, []

        def busy_once(path):
            if not refused:
                refused.append(path)
                raise PermissionError(13, "sharing violation")
            return real(path)
        with patch.object(health, "_open_shared", busy_once), patch.object(health, "READ_GAP", 0):
            self.assertEqual(webui._window_language(api), "en")
        self.assertEqual(refused, [self.settings])

    def test_a_language_chosen_meanwhile_is_not_overwritten(self):
        # The handshake read no language, then the setup wizard saved ja before the handshake wrote.
        for api in (webui.Api(self.config, self.store), webui._Wizard(self.config, self.store)):
            with self.subTest(api=type(api).__name__), patch.object(i18n, "system_language", return_value="en"), \
                    patch.object(api, "_settings", return_value={}):
                self.settings.unlink(missing_ok=True)
                i18n.save(self.data, "ja")
                self.assertEqual(api.client_handshake(), {"ok": True, "language": "ja"})
                self.assertEqual(backends.read_settings(self.data)["language"], "ja")

    def test_setdefault_setting_writes_only_a_missing_key_under_the_lock(self):
        self.assertEqual(backends.setdefault_setting(self.data, "language", "en"), "en")
        self.assertEqual(backends.setdefault_setting(self.data, "language", "ja"), "en")
        backends.update_setting(self.data, "theme", "dark")
        self.assertEqual(backends.read_settings(self.data), {"language": "en", "theme": "dark"})
        self.settings.write_bytes(b"{")
        with self.assertRaises(ValueError):
            backends.setdefault_setting(self.data, "language", "ja")
        self.assertEqual(self.settings.read_bytes(), b"{")

    def test_an_update_installs_with_the_language_the_window_shows(self):
        # The installer's prompts follow the window, also before a language is saved.
        api = webui.Api(self.config, self.store)
        with patch("swall.clientapi.updates.install", return_value={"ok": True}) as install, \
                patch.object(i18n, "system_language", return_value="ja"):
            for raw, shown in ((None, "ja"), (b'{"language": "en"}', "en"), (b"{", "zh")):
                with self.subTest(raw=raw):
                    self.settings.unlink(missing_ok=True)
                    if raw:
                        self.settings.write_bytes(raw)
                    api.client_update_install("hash", True)
                    self.assertEqual(install.call_args.args[2:], (shown, "hash", True))
                    self.assertEqual(api.client_handshake()["language"], shown)
                    api.client_update_install("hash", True)
                    self.assertEqual(install.call_args.args[2], shown)


class PlatformWordTests(unittest.TestCase):
    def test_macos_says_login_where_windows_says_sign_in(self):
        # Dot Bridge starts at the next sign-in (Windows) or login (macOS); the Chinese is one sentence. It is opened
        # from different places, and each is told only its own.
        from swall import health, verdict
        now = health.now()
        closed = verdict.Verdict(hints=[verdict.Finding("CLOSED", "hint", None, {"at": now["wall"] - 60, "starts": 0})])
        shown = {}
        for platform in ("win32", "darwin"):
            with patch.object(sys, "platform", platform):
                shown[platform] = {lang: (verdict.first_line(closed, now, lang=lang),
                                          verdict._confirm_text({"why": "no_end"}, lang=lang),
                                          verdict._confirm_text({"why": "quiet", "seconds": 600}, lang=lang))
                                   for lang in (None, *LANGS)}
        for platform, en, ja in (("win32", "sign-in", "サインイン"), ("darwin", "login", "ログイン")):
            for lang, word, other in (("en", en, "sign-in" if en == "login" else "login"),
                                      ("ja", ja, "サインイン" if ja == "ログイン" else "ログイン")):
                line = shown[platform][lang][0]
                with self.subTest(platform=platform, text=line):
                    self.assertEqual(("signed in" in line, "logged in" in line) if lang == "en" else
                                     ("サインイン" in line, "ログイン" in line), (platform == "win32", platform == "darwin"))
                for text in shown[platform][lang][1:]:
                    with self.subTest(platform=platform, lang=lang, text=text):
                        self.assertIn(word, text)
                        self.assertNotIn(other, text)
        self.assertEqual(shown["win32"]["zh"][1:], shown["darwin"]["zh"][1:])
        places = {"win32": ("开始菜单或桌面", "Start menu", "スタートメニュー"), "darwin": ("应用程序", "Applications", "アプリケーション")}
        for platform, other in (("win32", "darwin"), ("darwin", "win32")):
            self.assertEqual(shown[platform]["zh"], shown[platform][None])
            with patch.object(sys, "platform", platform):
                for code, at in (("QUIT", now["wall"] - 60), ("CLOSED", now["wall"] - 60), ("CLOSED", None)):
                    v = verdict.Verdict(hints=[verdict.Finding(code, "hint", None, {"at": at, "starts": 0})])
                    for lang, place, wrong in zip(("zh", "en", "ja", None), (*places[platform], places[platform][0]),
                                                  (*places[other], places[other][0])):
                        line = verdict.first_line(v, now, lang=lang)
                        with self.subTest(platform=platform, code=code, lang=lang, line=line):
                            self.assertIn(place, line)
                            self.assertNotIn(wrong, line)

    def test_the_installers_use_the_word_of_their_platform(self):
        root = Path(i18n.__file__).resolve().parents[1]
        for name, marks, word, others in (
                ("install_mac.sh", ("--tray / --no-tray sets", "--tray / --no-tray で"), ("login", "ログイン"),
                 ("sign-in", "サインイン")),
                ("install_snapshot.py", ("en", "ja"), ("sign-in", "サインイン"),
                 ("login", "ログイン"))):
            lines = (root / name).read_text(encoding="utf-8-sig").splitlines()
            for mark, wanted, other in zip(marks, word, others):
                with self.subTest(file=name, mark=mark):
                    if name == "install_snapshot.py":
                        import install_snapshot
                        from io import StringIO
                        with TemporaryDirectory() as root_dir, patch("builtins.input", return_value=""), \
                                patch.object(install_snapshot, "_installer_language", return_value=mark), \
                                patch("sys.stderr", new_callable=StringIO) as output:
                            install_snapshot.tray_choice(Path(root_dir), "ask", True)
                            line = output.getvalue()
                    else:
                        line, = [row for row in lines if row.startswith(mark)]
                    self.assertIn(wanted, line)
                    self.assertNotIn(other, line)


class CatalogTests(unittest.TestCase):
    def test_the_warning_title_counts_files_and_stays_short(self):
        self.assertEqual([i18n.tn("warning_file_count", n, "zh") for n in (1, 2)], ["仓库改动：1 个文件", "仓库改动：2 个文件"])
        self.assertEqual([i18n.tn("warning_file_count", n, "en") for n in (1, 2)],
                         ["Repo change (1)", "Repo changes (2)"])
        self.assertEqual(i18n.tn("warning_file_count", 2, "ja"), "リポジトリの変更（2）")

        def width(text):   # full-width characters take two columns
            return sum(2 if re.match("[　-ヿ一-鿿＀-￯]", c) else 1 for c in text)
        # The old title was cut off at this point in the 320px sidebar.
        for n in (1, 60, 999):
            self.assertLess(width(i18n.tn("warning_file_count", n, "ja")), width("リポジトリの変更（2 ファ"))

    def test_warning_rows_count_the_files_of_the_warning(self):
        from swall import changes
        sha = "a" * 40
        with TemporaryDirectory() as tmp:
            store = Store(Path(tmp))
            for paths in (["a.py"], ["a.py", "b.py"]):
                record = dict(last_sha=sha, checked_sha=sha, pending_warnings=paths,
                              warning_changes={path: dict(status="M", explain_status="none") for path in paths})
                for lang in LANGS:
                    with self.subTest(files=len(paths), lang=lang):
                        row, = changes.warning_rows(store, "chat", record, lang)
                        self.assertEqual(row["title"], i18n.tn("warning_file_count", len(paths), lang))
            self.assertEqual(row["title"], "リポジトリの変更（2）")

    def test_messages_inside_scan_errors_are_translated_without_doubled_stops(self):
        lock = "等了 30 秒仍拿不到锁：scan.lock"
        line = f"acme/one：群组查询失败：Git 操作超时（fetch，60 秒）；日志写入失败：{lock}"
        self.assertEqual(i18n.diagnostic(line, "zh"), line)
        self.assertEqual(i18n.diagnostic(line, "ja"),
                         "acme/one：グループの確認に失敗しました（" + i18n.diagnostic("Git 操作超时（fetch，60 秒）", "ja")[:-1]
                         + "）。ログの書き込みにも失敗しました（" + i18n.diagnostic(lock, "ja")[:-1] + "）")
        # A sentence followed by more text keeps its stop: only one set in brackets loses it.
        inner = "Git 操作超时（fetch，60 秒）"
        message = inner + "，请检查 dugite-native 签名、Gatekeeper 和隔离属性"
        self.assertTrue(i18n.diagnostic(message, "en").startswith(i18n.diagnostic(inner, "en") + " Check the dugite"))
        self.assertTrue(i18n.diagnostic(inner, "en").endswith("."))

    def test_an_error_in_brackets_has_no_stop_of_its_own(self):
        from swall import verdict
        now = {"wall": 1_900_000_000.0, "awake": 10_000.0}
        text = "Git 操作超时（fetch，60 秒）"
        found = ((verdict.reason, verdict.Finding("BEHIND", "red", "a/b", {"class": "other", "text": text})),
                 (verdict.reason, verdict.Finding("NO_SUCCESS", "red", "a/b", {"seconds": 7200, "text": text})),
                 (verdict.hint_text, verdict.Finding("AI_FAILED", "hint", None, {"count": 2, "text": text})))
        for say, finding in found:
            with self.subTest(code=finding.code):
                self.assertTrue(say(finding, now, lang="zh").endswith(f"{text}）"))
                self.assertEqual(say(finding, now, lang="zh"), say(finding, now))
                for lang, end in (("en", ")"), ("ja", "）")):
                    inner = i18n.diagnostic(text, lang)
                    self.assertIn(inner[-1], ".。")
                    self.assertTrue(say(finding, now, lang=lang).endswith(inner[:-1] + end), say(finding, now, lang=lang))
        for kept, lang in (("已登录。", "zh"), ("Loading...", "en"), ("network down", "en"), ("", "ja")):
            self.assertEqual(i18n.clause(kept, lang), kept)

    def test_backend_catalogs_follow_the_glossary(self):
        # list / リスト, not roster / 名簿; 本机 is this device / この端末; 终端 is a terminal; a device is 端末 (GitHub's
        # device flow is デバイス認証); Git worktree / Git ワークツリー; 升级 is 更新 in Japanese; read access; clone
        # folder; a handoff file is 引き継ぎファイル.
        for_ai = {"device_brief", "batch_handoff_header", "handoff_meta", "handoff_id_hint"}   # only the AI reads these
        self.assertEqual(for_ai - i18n.CATALOGS["zh"].keys(), set())
        problems = []
        for key in i18n.CATALOGS["zh"]:
            zh, en, ja = (i18n.CATALOGS[lang][key] for lang in LANGS)
            if not all(isinstance(value, str) for value in (zh, en, ja)):
                zh, en, ja = (str(value) for value in (zh, en, ja))
            if re.search("roster", en, re.I) or "名簿" in ja:
                problems.append(key)
            if "本机" in zh and "电脑" not in zh and ("computer" in en or "PC" in ja):
                problems.append(key)
            if "终端" in zh and "端末" in ja:
                problems.append(key)
            if "工作树" in zh and ("working tree" in en or "作業ツリー" in ja):
                problems.append(key)
            if "升级" in zh and "アップグレード" in ja:   # a protocol upgrade is プロトコル更新
                problems.append(key)
            if re.search("read permission|clone root", en, re.I):
                problems.append(key)
            if key not in for_ai and ("デバイス" in ja.replace("デバイス認証", "") or "引き継ぎメモ" in ja):
                problems.append(key)
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
