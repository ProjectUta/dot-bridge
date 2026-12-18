"""What the client API, the letter paths and the native windows show, in each language.

zh must stay as it was; en and ja carry no Chinese beyond names and wire values; codes come with the message.
"""
import errno
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, Mock, patch

from swall import announcements, changes, i18n, notices, outbox, state, statuscheck, webui
from swall.catalog import api as catalog
from swall.state import FileLock, Store
import tests.test_bridgeupgrade as upgrade_tests
from tests.test_outbox import A, GROUP, OutboxFixture

LANGS = ("zh", "en", "ja")
HAN = re.compile("[㐀-鿿]")   # Han, as in the catalog checks of test_i18n


def exposed(api):
    """The functions the page calls, with the same wrappers as a real window."""
    window = Mock()
    webui._expose(window, api)
    return {f.__name__: f for f in window.expose.call_args.args}


class ReadsIn:
    def assert_reads_in(self, lang, text, zh):
        """zh is the sentence as before; en has no Chinese left; ja is Japanese (it has kana)."""
        if lang == "zh":
            self.assertEqual(text, zh)
        elif lang == "en":
            self.assertNotRegex(text, HAN)
        else:
            self.assertRegex(text, "[ぁ-ヿ]")


class ClientExitTests(ReadsIn, unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root / "data")
        self.config = {"repos": [{"name": "chat", "me": "Me", "path": temp.name}]}
        self.api = webui.Api(self.config, self.store)
        self.group, = self.api._repos

    def each_language(self):
        for lang in LANGS:
            i18n.save(self.store.data, lang)
            yield lang

    def test_stale_mark_read_answers_in_the_reader_language(self):
        repo = self.config["repos"][0]
        with patch.object(self.api, "_inbox_repo", return_value=repo), \
                patch("swall.clientapi.history.checked_commit", return_value="a" * 40), \
                patch("swall.clientapi.send.inbox_read_item", return_value={"blob_id": "b" * 40}):
            for lang in self.each_language():
                result = self.api.client_mark_read(self.group, A, "c" * 40)
                self.assertEqual(result, {"ok": False, "stale": True,
                                          "error": i18n.diagnostic("原信版本已变化", lang)})
                self.assert_reads_in(lang, result["error"], "原信版本已变化")

    def test_announcement_rows_and_the_changed_preview_code(self):
        methods = exposed(self.api)
        with patch("swall.announcements.announce", side_effect=ValueError("群组配置已变化")):
            for lang in self.each_language():
                result = methods["announce_preview"]([self.group], "Hello")
                self.assertEqual(result["ok"], False)
                self.assert_reads_in(lang, result["error"], f"{self.group}：群组配置已变化")
                self.assertEqual(result["error"], i18n.t("api_group_error", lang, group=self.group,
                                                         detail=i18n.diagnostic("群组配置已变化", lang)))
        with patch("swall.announcements.saved_hash", return_value="h"):
            for lang in self.each_language():
                # A coded raise, through the same wrappers as a page call: the code and the reader's language.
                result = methods["announce_send"]([self.group], "Hello", "stale")
                self.assertEqual(result, {"ok": False, "code": "preview_changed",
                                          "error": i18n.diagnostic("公告预览已变化，请重新预览", lang)})
                self.assert_reads_in(lang, result["error"], "公告预览已变化，请重新预览")
            good = announcements.combined_hash({self.group: "h"})
            failures = (i18n.coded(ValueError("推送失败，请稍后重试"), "push_failed"), ValueError("群组配置已变化"))
            with patch("swall.announcements.announce", side_effect=failures * 3):
                for lang in self.each_language():
                    for error, code in zip(failures, ("push_failed", None)):
                        row, = methods["announce_send"]([self.group], "Hello", good)["results"]
                        self.assertEqual(row.get("code"), code)
                        self.assertEqual(row["error"], i18n.diagnostic(str(error), lang))
                        self.assert_reads_in(lang, row["error"], str(error))

    def test_cached_admin_errors_show_in_the_current_language(self):
        i18n.save(self.store.data, "zh")
        with patch("swall.announcements.is_admin", side_effect=ValueError("没有推送权限")):
            self.assertEqual(self.api.admin_groups(True)["groups"][0]["error"], "没有推送权限")
        self.assertEqual(self.store.read()["admin_groups"][self.group]["error"], "没有推送权限")  # cached as raised
        for lang in self.each_language():
            row, = self.api.admin_groups()["groups"]
            self.assertEqual(row["error"], i18n.diagnostic("没有推送权限", lang))
            self.assert_reads_in(lang, row["error"], "没有推送权限")

    def test_read_only_reasons_are_wire_values_the_pages_translate(self):
        # readonly_reason is a wire value in every language; the pages show it in their own (wire()).
        path = str(self.root)
        config = {"repos": [{"name": "push", "me": "Me", "path": path, "readonly": True, "readonly_reason": "没有推送权限"},
                            {"name": "plain", "me": "Me", "path": path, "readonly": True},
                            {"name": "proto", "me": "Me", "path": path}]}
        api = webui.Api(config, self.store)
        with self.store.edit() as data:
            data["repos"]["proto"] = {"protocol_readonly": True}   # a protocol this version does not support
        for lang in self.each_language():
            reasons = {g["label"]: g["readonly_reason"] for g in api.client_groups()}
            self.assertEqual(reasons, {"push": "没有推送权限", "plain": "该群为只读",
                                       "proto": "该群协议版本不受支持，请更新 Dot Bridge"})
        self.assertEqual(config["repos"][0]["readonly_reason"], "没有推送权限")  # the saved value is not translated

    def test_join_calls_mark_the_fallback_sentence_in_every_language(self):
        raw = "克隆时出现了没有收录的错误"
        known = "没有推送权限"
        templated = "GitHub 请求失败（HTTP 502）"   # known through a template, not word for word
        # Known only through a template with no Chinese words around its values; in zh only the English probe sees it.
        prefixed = "garden/orchard：推送失败，请稍后重试"

        def call(name, result):
            return webui._client_result(self.api, name, lambda api: dict(result))

        for lang in self.each_language():
            result = call("client_add_group", {"ok": False, "error": raw})
            # zh keeps the original sentence; only the code says that no catalog knows it.
            self.assertEqual(result, {"ok": False, "code": "join_failed",
                                      "error": raw if lang == "zh" else i18n.t("join_failed", lang)})
            result = call("client_create_bridge_confirm", {"ok": False, "error": raw, "code": "no_bridge"})
            self.assertEqual(result["code"], "no_bridge")   # a code from the backend stays
            # A sentence a catalog knows gets no code: word for word, by template, or a message filled in.
            filled = i18n.t("handed_off", lang, label="Codex")
            for message in (known, i18n.t("busy", lang), templated, prefixed, filled):
                result = call("client_write_request", {"ok": False, "error": message})
                self.assertEqual(result, {"ok": False, "error": i18n.diagnostic(message, lang)})
            self.assertNotIn("code", call("get_settings", {"ok": False, "error": raw}))   # not a joining call
            self.assertNotIn("code", call("client_add_group", {"ok": True}))

    def test_first_handshake_saves_the_display_language(self):
        for lang in ("en", "ja"):
            with TemporaryDirectory() as tmp, self.subTest(lang=lang):
                store = Store(Path(tmp) / "data")
                api = webui.Api(self.config, store)
                with patch.object(i18n, "system_language", return_value=lang), patch("swall.health.ring") as ring:
                    self.assertEqual(exposed(api)["client_handshake"](), {"ok": True, "language": lang})
                ring.assert_called_once_with(store.data)
                self.assertEqual(i18n.current(store.data), lang)
                self.assertEqual(api.get_state()["language"], lang)
                self.assertEqual(api.client_set_backend("none")["error"], i18n.t("no_ai_confirm", lang))
                with patch.object(i18n, "system_language", side_effect=AssertionError("asked again")):
                    i18n.save(store.data, "zh")   # a saved language always wins
                    self.assertEqual(api.client_handshake(), {"ok": True, "language": "zh"})
                settings = store.data / "settings.json"
                settings.write_bytes(b"{")    # unreadable settings are never replaced
                with patch.object(i18n, "system_language", return_value=lang), patch("swall.health.ring") as ring:
                    # The pages then stay in the language the backend answers in.
                    self.assertEqual(api.client_handshake(), {"ok": True, "language": "zh"})
                    self.assertEqual(api.client_set_backend("none")["error"], i18n.t("no_ai_confirm", "zh"))
                ring.assert_not_called()
                self.assertEqual(settings.read_bytes(), b"{")

    def test_lock_timeouts_and_status_findings_read_in_each_language(self):
        for wait in (state.MUTEX_WAIT, 0.5):   # how state.py words the timeout, whole and fractional seconds
            error = TimeoutError(errno.ETIMEDOUT, f"等了 {wait:g} 秒仍拿不到锁：.settings.guard")
            for lang in LANGS:
                message = webui._write_error(error, lang)
                if lang == "zh":
                    self.assertEqual(message, str(error))
                else:
                    self.assertIn(".settings.guard", message)
                    self.assertIn(f"{wait:g} ", message)
                    self.assertNotIn("拿不到锁", message)
                    self.assertNotRegex(message, HAN if lang == "en" else "^\\[Errno")
        sha, status = "a" * 40, ".bridge/status/Fern.md"
        record = dict(last_sha=sha, checked_sha=sha, pending_warnings=[changes.FIRST_BRIDGE, status],
                      first_members=["Fern", "Wren"], status_warnings={status: statuscheck.oversize_result(4096)})
        for lang in LANGS:
            row, = changes.warning_rows(self.store, "garden/orchard", record, lang, with_detail=True)
            members, finding = row["detail"].split("\n\n")
            self.assertEqual(members, i18n.t("api_members_label", lang) + "Fern, Wren")
            self.assertIn(i18n.diagnostic("状态文件超过 4096 字节上限", lang), finding)
            self.assertIn(i18n.diagnostic("超过检查上限", lang), finding)
            if lang == "en":
                self.assertNotRegex(row["detail"], HAN)
            if lang == "ja":
                self.assertNotIn("成员名单", members)

    def test_status_findings_translate_the_checker_and_keep_the_model_words(self):
        status = ".bridge/status/Fern.md"
        # A model may well write a sentence that a catalog also knows; it is still the model's text.
        model = {"safe": False, "summary": "Wren 已退出群聊", "reason": "第 3 行信头格式无效"}
        self.assertNotEqual(i18n.diagnostic(model["summary"], "en"), model["summary"])
        self.assertNotEqual(i18n.diagnostic(model["reason"], "en"), model["reason"])
        unreadable = {"safe": False, "risk_level": "high", "summary": statuscheck.NOT_UTF8}
        for lang in LANGS:
            shown = changes.file_state({"status_warnings": {status: model}}, status, lang)
            self.assertEqual(shown["summary"], model["summary"])
            self.assertEqual(shown["detail"].split("\n")[1:], [model["summary"], model["reason"]])
            shown = changes.file_state({"status_warnings": {status: unreadable}}, status, lang)
            self.assertEqual(shown["summary"], i18n.diagnostic(statuscheck.NOT_UTF8, lang))
            self.assert_reads_in(lang, shown["summary"], "状态文件不是有效的 UTF-8")

    def test_a_compare_note_in_the_file_list_is_labelled_in_each_language(self):
        sha = "a" * 40
        unreadable = {"summary": "", "explain_status": "error", "detail": "fatal: bad object",
                      "diff_note": "无法读取该路径的 diff"}
        plain = {"status": "M", "summary": "", "explain_status": "none", "diff_note": None}
        record = dict(last_sha=sha, checked_sha=sha, warning_base="b" * 40,
                      pending_warnings=[changes.COMPARE_ERROR, "src/app.py"],
                      warning_changes={changes.COMPARE_ERROR: unreadable, "src/app.py": plain})
        for lang in LANGS:
            row, = changes.warning_rows(self.store, "garden/orchard", record, lang, with_detail=True)
            note, other = row["files"]
            self.assertEqual(note["path"], changes.COMPARE_ERROR)   # the key the page sends back stays
            self.assertEqual(note["label"], i18n.diagnostic(changes.COMPARE_ERROR, lang))
            self.assert_reads_in(lang, note["label"], changes.COMPARE_ERROR)
            self.assertNotIn("label", other)   # a real file shows its path
            self.assertTrue(row["detail"].startswith(note["label"] + "\n"), row["detail"])
            if lang == "en":
                self.assertNotRegex(row["detail"], HAN)

    def test_a_scan_failure_line_reads_in_each_language(self):
        line = "garden/orchard：推送失败，请稍后重试"   # scan(): f"{group}：{error}", one line in health.json
        for lang in LANGS:
            shown = i18n.diagnostic(line, lang)
            self.assert_reads_in(lang, shown, line)
            self.assertTrue(shown.startswith("garden/orchard"), shown)
        legacy = "旧群：推送失败，请稍后重试"   # only GitHub owner/name keys: no other sentence is taken over
        self.assertEqual(i18n.diagnostic(legacy, "en"), legacy)
        query = "garden/orchard：群组查询失败：boom；日志写入失败：disk full"   # the specific template still wins
        self.assertEqual(i18n.diagnostic(query, "en"),
                         "garden/orchard: checking the group failed (boom), and writing the log failed too (disk full)")

    def test_every_catalog_sentence_is_reachable(self):
        samples = {"number": "7", "errno": "138", "log_error": "disk full", "lock_wait": "0.5"}
        for original, (en, ja) in catalog.DIAGNOSTICS.items():
            fields = {name: samples.get(name, "x/y") for name in re.findall(r"\{(\w+)\}", original)}
            for lang, value in (("zh", original), ("en", en), ("ja", ja)):
                with self.subTest(original=original, lang=lang):
                    self.assertEqual(i18n.diagnostic(original.format(**fields), lang), value.format(**fields))

    def test_glossary_wording_for_the_handoff_file(self):
        self.assertIn("Handoff file", i18n.t("manual_open", "en"))
        self.assertIn("引き継ぎファイル", i18n.t("manual_open", "ja"))
        self.assertEqual(i18n.diagnostic("交接单路径无效", "en"), "Invalid handoff file path.")
        self.assertEqual(i18n.diagnostic("交接单路径无效", "ja"), "引き継ぎファイルのパスが無効です。")
        self.assertNotIn("Safety-wall", i18n.t("handoff_prompt", "en", path="x"))


class FakeForms:
    """System.Windows.Forms and System.Drawing as far as _windows_surface uses them."""

    def __init__(self):
        self.system = MagicMock()
        self.forms = self.system.Windows.Forms
        self.modules = {"System": self.system, "System.Windows": self.system.Windows,
                        "System.Windows.Forms": self.forms, "System.Drawing": self.system.Drawing}


class WindowTitleTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root / "data")
        self.config = {"repos": [{"name": "chat", "me": "Me", "path": temp.name}]}
        self.api = webui.Api(self.config, self.store)

    def test_setup_window_title_follows_the_language(self):
        (self.root / "installed_commit.txt").write_text("36fdf14", "utf-8")
        binding = MagicMock(screens=[])
        window = binding.create_window.return_value

        class Idle:   # no background work in this test
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                pass

        with patch.object(webui, "_webview_backend", return_value=(binding, None)), \
                patch.dict(sys.modules, {"webview": binding}), patch.object(webui, "Thread", Idle), \
                patch.object(webui, "_work_area", return_value=(0, 0, 1280, 752)), \
                patch.object(sys, "platform", "linux"), patch.object(i18n, "system_language", return_value="ja"):
            def start(worker, **options):   # while the window is there
                methods = exposed_window(window)
                for lang in ("en", "zh", "ja"):
                    self.assertTrue(methods["client_set_preferences"]({"language": lang})["ok"])
                    window.set_title.assert_called_with(webui._setup_title(lang, "36fdf14"))
                # A window that cannot take its new title (it is closing) does not undo the saved language.
                window.set_title.side_effect = RuntimeError("closing")
                self.assertTrue(methods["client_set_preferences"]({"language": "en"})["ok"])

            binding.start.side_effect = start
            webui.run_setup(self.config, self.store)
        binding.start.assert_called_once()
        self.assertEqual(binding.create_window.call_args.args[0], "Dot Bridge · セットアップ · 36fdf14")
        self.assertEqual(webui._setup_title("en", "0123456789" * 4), "Dot Bridge · Setup · 0123456")  # a whole commit id
        self.assertEqual(webui._setup_title("en", "0.11.0"), "Dot Bridge · Setup · 0.11.0")
        self.assertEqual([webui._setup_title(lang, None) for lang in LANGS],
                         ["Dot Bridge · 安装引导", "Dot Bridge · Setup", "Dot Bridge · セットアップ"])
        self.assertEqual(i18n.current(self.store.data), "en")

    def test_shell_titles_and_language_changes(self):
        binding = Mock(screens=[])
        drawer, chat = MagicMock(), MagicMock()
        binding.create_window.side_effect = [drawer, chat]
        i18n.save(self.store.data, "en")

        def start(worker, **options):   # while the windows are there
            for lang in ("ja", "zh"):
                self.assertTrue(self.api.set_language(lang)["ok"])
                drawer.set_title.assert_called_with(i18n.t("window_title", lang))
                self.assertTrue(self.api.client_set_preferences({"language": "en"})["ok"])
                drawer.set_title.assert_called_with(i18n.t("window_title", "en"))

        binding.start.side_effect = start
        with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                patch.object(webui, "_monitors", return_value=[((0, 0, 1280, 800), (0, 0, 1280, 752))]):
            webui._start_shell(binding, self.api, lock.token, None, "[]")
        binding.start.assert_called_once()
        titles = [call.args[0] for call in binding.create_window.call_args_list]
        self.assertEqual(titles, ["Dot Bridge", "Dot Bridge · Group chat"])

    def surface(self, card=None, *, then=None):
        """The placeholder texts in order: opening, painting failed (cards only), loading failed.
        then: a language saved after the window opened, before anything goes wrong."""
        fake = FakeForms()
        window = MagicMock(initial_x=0, initial_y=0, initial_width=100, initial_height=100)
        completed = window.native.webview.NavigationCompleted
        windll = MagicMock()
        windll.user32.GetDpiForWindow.return_value = 96
        with patch.dict(sys.modules, fake.modules), patch("ctypes.windll", windll, create=True), \
                patch.object(webui, "_surface"), patch.object(webui, "_enable_chat_resize"), \
                patch.object(webui, "_watch_drawer_drop"), patch.object(webui, "_prime_windows"), \
                patch.dict(sys.modules, {"swall.win_card_motion": Mock()}):
            webui._windows_surface(window, self.api, card)
            label = fake.forms.Label.return_value
            texts = [label.Text]
            if then:
                i18n.save(self.store.data, then)
            if card:
                card.paint_error(True)
                fake.system.Action.call_args.args[0]()   # what form.Invoke runs on the window thread
                texts.append(label.Text)
            navigation = completed.__iadd__.call_args.args[0]
            navigation(None, Mock(IsSuccess=False))
            texts.append(label.Text)
        return texts

    def test_native_placeholder_texts_follow_the_language(self):
        keys = ["api_window_opening", "api_window_paint_failed", "api_window_load_failed"]
        for lang in LANGS:
            i18n.save(self.store.data, lang)
            self.assertEqual(self.surface(Mock(name="drawer")), [i18n.t(key, lang) for key in keys])
            self.assertEqual(self.surface(), [i18n.t(keys[0], lang), i18n.t(keys[2], lang)])
        # A failure after a language change reads in the new language.
        i18n.save(self.store.data, "zh")
        self.assertEqual(self.surface(Mock(name="drawer"), then="en"),
                         [i18n.t(keys[0], "zh"), i18n.t(keys[1], "en"), i18n.t(keys[2], "en")])
        (self.store.data / "settings.json").unlink()   # nothing saved: the display language, as the pages
        with patch.object(i18n, "system_language", return_value="ja"):
            self.assertEqual(self.surface()[0], "Dot Bridge · 開いています…")


def exposed_window(window):
    return {f.__name__: f for f in window.expose.call_args.args}


class LetterPathTests(ReadsIn, OutboxFixture):
    def test_failed_delivery_notices_keep_chinese_and_carry_keys(self):
        i18n.save(self.store.data, "en")   # what is stored does not depend on the reader
        self.assertTrue(self.api.client_mark_read(GROUP, A)["queued"])
        self.repo["readonly"] = True
        self.drain()
        notice, = self.store.read()["notices"]
        error = "该群为只读，无法发信"
        self.assertEqual({k: notice.get(k) for k in ("title", "text", "title_key", "text_key", "params")},
                         dict(title="已读未同步", text=f"{A}：{error}", title_key="api_notice_read_unsynced",
                              text_key="api_notice_delivery_failed", params=dict(filename=A, detail=error)))
        for lang in LANGS:
            i18n.save(self.store.data, lang)
            self.assertEqual(self.message(A)["last_error"], i18n.diagnostic(error, lang))

    def test_failed_delivery_notices_read_in_each_language(self):
        """The whole notice, its error included: notices.render shows keyed rows in the reader's language.
        The error is a stored Chinese parameter: render translates it too."""
        self.assertTrue(self.api.client_mark_read(GROUP, A)["queued"])
        self.repo["readonly"] = True
        self.drain()
        stored, = self.store.read()["notices"]
        self.assertNotEqual(notices.render(stored, "en").get("title"), stored["title"])
        for lang in LANGS:
            i18n.save(self.store.data, lang)
            shown, = [row for row in self.api.client_notices()["notices"] if row["id"] == stored["id"]]
            self.assert_reads_in(lang, shown["title"], stored["title"])
            self.assert_reads_in(lang, shown["text"], stored["text"])

    def test_handoff_that_cannot_queue_its_receipt_leaves_a_chinese_notice(self):
        i18n.save(self.store.data, "en")
        refused = "该信已有投递任务，请先处理"
        with patch.object(outbox, "enqueue_task", side_effect=ValueError(refused)):
            self.handoff(A)
        notice, = self.store.read()["notices"]
        self.assertEqual({k: notice.get(k) for k in ("title", "text", "title_key", "text_key", "params")},
                         dict(title="已读未同步", text=f"{A}：{refused}", title_key="api_notice_read_unsynced",
                              text_key="api_notice_delivery_failed", params=dict(filename=A, detail=refused)))


class ProtocolNoticeTests(upgrade_tests.UpgradeTests):
    def test_protocol_update_notice_keeps_chinese_and_carries_its_key(self):
        target = self.release()
        self.push = False
        (self.writer.repo / ".bridge/TEMPLATE.md").write_bytes(target["TEMPLATE.md"])
        self.publish(".bridge/PROTOCOL.md", target["PROTOCOL.md"])
        i18n.save(self.store.data, "en")
        self.run_scan()
        notice, = self.store.read()["notices"]
        self.assertEqual(notice["text_key"], "api_notice_protocol_updated")
        self.assertEqual(notice["params"]["label"], "星图")
        self.assertIn("1.2", notice["params"]["version"])
        self.assertEqual(notice["text"], i18n.t("api_notice_protocol_updated", "zh", **notice["params"]))
        self.assertIn("自带模板一致", notice["text"])


# Only the test above runs here; the inherited ones run in test_bridgeupgrade.
for _name in unittest.TestLoader().getTestCaseNames(upgrade_tests.UpgradeTests):
    setattr(ProtocolNoticeTests, _name, None)
