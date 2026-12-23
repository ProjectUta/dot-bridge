"""Setup, AI backend, runtime, Git, migration, update and Remote Sessions texts in each interface language."""
import ast
import hashlib
import io
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import tokenize
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from swall import i18n, runtime, updates, webui
from swall.clientapi import SETUP_METHODS
from swall.state import Store, write_json
from tests import test_updates
from tests.test_i18n_static_py import _parts
from tests.test_setupapi import wait_for_job

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("apibackends", "backends", "credstore", "device_mail", "device_protocol", "device_repo", "devices",
           "ed25519", "executable", "ghauth", "gitio", "identity", "migration", "private_dir", "runtime",
           "setupapi", "toolrun", "updates")
CJK = re.compile("[\u3000-\u303f\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]")
KANJI = re.compile("[\u3400-\u9fff]")
KANA = re.compile("[\u3040-\u30ff]")
# Japanese texts with kanji and no kana that are still Japanese, not a copied Chinese text.
KANJI_ONLY_OK = {"OpenAI \u4e92\u63db API"}
MARKED = re.compile(r"#\s*i18n:\s*(cli|letter|wire|log)\b")
# One value per template field, each matching the field's pattern in i18n._FIELDS.
SAMPLE = dict(backend="Claude", number="7", field="git_path", login="octo", identity="octo", detail="x",
              name="x", tail="4321")


def module_texts(path):
    """[(line, message)]: each Chinese literal of the module that is not a docstring or on a marked line,
    with an f-string filled in through the DIAGNOSTICS template it matches."""
    source = path.read_text("utf-8")
    tree = ast.parse(source)
    marked = {token.start[0] for token in tokenize.generate_tokens(io.StringIO(source).readline)
              if token.type == tokenize.COMMENT and MARKED.search(token.string)}
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                skip.add(id(first.value))
        if isinstance(node, ast.JoinedStr):
            skip.update(id(value) for value in node.values)
    templates = {}
    for key in i18n._DIAGNOSTICS:
        if "{" in key:
            templates.setdefault(_parts(key), key)
    texts = []
    for node in ast.walk(tree):
        if id(node) in skip or not isinstance(node, (ast.Constant, ast.JoinedStr)):
            continue
        if any(line in marked for line in range(node.lineno, node.end_lineno + 1)):
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and CJK.search(node.value):
            texts.append((node.lineno, node.value))
        elif isinstance(node, ast.JoinedStr):
            parts = [""]
            for value in node.values:
                if isinstance(value, ast.Constant):
                    parts[-1] += value.value
                else:
                    parts.append("")
            if CJK.search("".join(parts)):
                key = templates.get(tuple(parts))
                texts.append((node.lineno, key.format(**SAMPLE) if key else "".join(parts)))
    return sorted(texts)


class TextTests(unittest.TestCase):
    def test_every_text_these_modules_can_show_reads_in_each_language(self):
        seen = 0
        for name in MODULES:
            for line, text in module_texts(ROOT / "swall" / f"{name}.py"):
                seen += 1
                with self.subTest(module=name, line=line, text=text):
                    self.assertEqual(i18n.diagnostic(text, "zh"), text)
                    self.assertIsNone(CJK.search(i18n.diagnostic(text, "en")))
                    japanese = i18n.diagnostic(text, "ja")
                    self.assertNotEqual(japanese, text)
                    self.assertNotIn("デバイス", japanese)
                    if japanese not in KANJI_ONLY_OK and KANJI.search(japanese):
                        self.assertRegex(japanese, KANA)   # not Chinese written into the Japanese slot
        self.assertGreater(seen, 200)   # the walk found the modules' texts

    def test_japanese_device_texts_use_the_glossary_word(self):
        checked = 0
        for key, zh in i18n.CATALOGS["zh"].items():
            if "设备" in str(zh) and key != "device_brief":   # device_brief is an instruction for the model
                checked += 1
                with self.subTest(key=key):
                    self.assertNotIn("デバイス", str(i18n.CATALOGS["ja"][key]))
                    self.assertNotIn("端末一覧", str(i18n.CATALOGS["ja"][key]))   # the client says 端末リスト
        self.assertGreater(checked, 20)
        self.assertEqual(i18n.diagnostic("尚未开启", "ja"), "「リモートセッション」が無効です。")
        self.assertEqual(i18n.diagnostic("请从“远程会话”加入", "ja"), "「リモートセッション」から参加してください。")

    def test_a_masked_key_and_a_batch_wrapper_read_the_same_as_the_client_shows_them(self):
        self.assertEqual([i18n.diagnostic("尾号 4321", lang) for lang in i18n.LANGS],
                         ["尾号 4321", "•••• 4321", "•••• 4321"])
        # The specific template gives what the general "无法启动 {backend}：{detail}" composes.
        for lang in i18n.LANGS:
            self.assertEqual(i18n.t("无法启动 {backend}：禁止使用批处理包装程序", lang, backend="Codex"),
                             i18n.t("无法启动 {backend}：{detail}", lang, backend="Codex",
                                    detail=i18n.t("禁止使用批处理包装程序", lang)))
        # The setup catalog repeats i18n.py's openai_label for the label of the API row.
        self.assertEqual([i18n.diagnostic("OpenAI 兼容 API", lang) for lang in i18n.LANGS],
                         [i18n.t("openai_label", lang) for lang in i18n.LANGS])

    def test_a_private_git_reason_with_the_dugite_advice_reads_in_each_language(self):
        # runtime.detect appends the advice to any reason a private dugite-native Git fails.
        reasons = {"找不到可用的 git"}
        for node in ast.walk(ast.parse((ROOT / "swall/runtime.py").read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "SetupError" and node.args:
                if isinstance(node.args[0], ast.Constant):
                    reasons.add(node.args[0].value)
        self.assertGreater(len(reasons), 20)
        for reason in reasons:
            whole = reason + "，请检查 dugite-native 签名、Gatekeeper 和隔离属性"
            with self.subTest(reason=reason):
                self.assertEqual(i18n.diagnostic(whole, "en"),
                                 i18n.diagnostic(reason, "en") + " Check the dugite-native signature, Gatekeeper "
                                                                 "and quarantine attributes.")
                self.assertEqual(i18n.diagnostic(whole, "ja"),
                                 i18n.diagnostic(reason, "ja") + "dugite-native の署名、Gatekeeper、隔離属性を確認してください。")


class UpdateTests(unittest.TestCase):
    # The signed-release fixture of test_updates: a release 0.10.0 over an installed 0.9.9.
    setUp = test_updates.UpdateTests.setUp
    publish = test_updates.UpdateTests.publish
    fetch = test_updates.UpdateTests.fetch

    def use(self, lang):
        write_json(self.store.data / "settings.json", {"language": lang})

    def failed(self, result, code, key, lang):
        """The result of a failed call: the code, and the sentence of the key in the reader language."""
        self.assertEqual(result, {"ok": False, "error": i18n.t(key, lang), "code": code})
        if lang == "en":
            self.assertIsNone(CJK.search(result["error"]))
        elif lang == "ja":
            self.assertNotEqual(result["error"], i18n.t(key, "zh"))

    def test_install_failures_give_a_code_and_a_sentence_in_the_reader_language(self):
        english = {"setup_update_confirm_required": "Explicit confirmation is required before installing.",
                   "安装包大小与更新清单不符": "The package size does not match the update manifest.",
                   "更新签名校验失败": "Update signature verification failed."}
        for key, text in english.items():
            self.assertEqual(i18n.t(key, "en"), text)
        for lang in i18n.LANGS:
            with self.subTest(lang=lang), patch.object(sys, "platform", "win32"):
                self.use(lang)
                self.publish()
                self._launch.reset_mock()
                self.assertEqual(self.api.client_update_check_now()["error_code"], None)
                token = self.api.client_update_preview()["preview_hash"]
                self.failed(self.api.client_update_install(token), "confirm_required",
                            "setup_update_confirm_required", lang)
                self.failed(self.api.client_update_install("stale", True), "preview_changed",
                            "setup_update_preview_changed", lang)
                for data, code, original in ((b"X", "size_mismatch", "安装包大小与更新清单不符"),
                                             (b"nope", "sha_mismatch", "安装包 SHA-256 与更新清单不符")):
                    with patch.dict(self.data, {self.exe: data}):
                        self.failed(self.api.client_update_install(token, True), code, original, lang)
                self._fetch.side_effect = OSError("offline")
                self.failed(self.api.client_update_install(token, True), "download_failed",
                            "setup_update_download_failed", lang)
                self._fetch.side_effect = self.fetch
                self._launch.side_effect = OSError
                self.failed(self.api.client_update_install(token, True), "launch_failed",
                            "setup_update_launch_failed", lang)
                self._launch.side_effect = None
                with patch.dict(self.config, update_source="not a repository"):
                    self.failed(self.api.client_update_install(token, True), "invalid",
                                "update_source 必须是 owner/name", lang)
                    self.failed(self.api.client_update_status(), "invalid", "update_source 必须是 owner/name", lang)
                self.keys.clear()
                self.failed(self.api.client_update_install(token, True), "unverified", "更新签名校验失败", lang)
                # The failed install forgot the release: a raised, coded error through the read wrapper.
                self.failed(self.api.client_update_preview(), "no_update", "没有已验证的更新", lang)
                status = self.api.client_update_status()
                self.assertEqual((status["ok"], status["error"], status["error_code"]), (True, "unverified", "unverified"))
                self.assertEqual(self._launch.call_count, 1)   # only the launch that failed got that far

    def test_a_redirect_or_an_update_folder_elsewhere_fails_the_download(self):
        def redirected(url):
            return updates._GitHubRedirect().redirect_request(updates.Request(url), None, 302, "Found", {},
                                                              "https://example.com/elsewhere")
        resolve = Path.resolve

        def through_a_link(path, *args, **kwargs):   # data/update resolves somewhere else
            real = resolve(path, *args, **kwargs)
            return real.parent / "elsewhere" if path.parts[-2:] == ("data", "update") else real

        self.api.client_update_check_now()
        for lang in i18n.LANGS:
            with self.subTest(lang=lang), patch.object(sys, "platform", "win32"):
                self.use(lang)
                token = self.api.client_update_preview()["preview_hash"]
                self._fetch.side_effect = redirected
                self.failed(self.api.client_update_install(token, True), "download_failed",
                            "下载地址或重定向不受信任", lang)
                self._fetch.side_effect = self.fetch
                with patch.object(Path, "resolve", through_a_link):
                    self.failed(self.api.client_update_install(token, True), "download_failed", "更新目录无效", lang)
        self.assertEqual(self._launch.call_count, 0)

    def test_damaged_local_files_read_in_the_reader_language_with_a_code(self):
        # A damaged ZIP for macOS, signed as the release asset.
        self.data[self.zip] = b"not a zip"
        self.manifest["assets"][self.zip] = dict(sha256=hashlib.sha256(b"not a zip").hexdigest(), size=9)
        self.publish()
        self.api.client_update_check_now()
        for lang in i18n.LANGS:
            with self.subTest(lang=lang):
                self.use(lang)
                with patch.object(sys, "platform", "darwin"):
                    token = self.api.client_update_preview()["preview_hash"]
                    self.failed(self.api.client_update_install(token, True), "invalid", "更新 ZIP 包无效", lang)
                with patch.object(sys, "platform", "win32"):
                    token = self.api.client_update_preview()["preview_hash"]
                    # Another install holds the lock: its sentence, and the code busy.
                    with updates.FileLock(self.store.data / "update.lock", stale_after=None):
                        self.assertEqual(self.api.client_update_install(token, True),
                                         {"ok": False, "error": i18n.t("已有操作正在运行", lang), "code": "busy"})
                    # An error without a code has Python's English text: a fixed sentence instead.
                    with patch.object(updates, "_installer_command", side_effect=RuntimeError("boom")):
                        self.failed(self.api.client_update_install(token, True), "invalid", "更新清单无效", lang)
        receipt = self.root / updates.RECEIPT
        receipt.write_bytes(b"{'same': 1}")
        for lang in i18n.LANGS:
            with self.subTest(lang=lang, receipt="damaged"), patch.object(sys, "platform", "win32"):
                self.use(lang)
                self.failed(self.api.client_update_preview(), "invalid", "无效的 UTF-8 JSON", lang)
                self.failed(self.api.client_update_install("any", True), "invalid", "无效的 UTF-8 JSON", lang)
        self.assertEqual(self._launch.call_count, 0)

    def test_a_manifest_python_rejects_gives_a_chinese_original_too(self):
        for change, text in ((dict(published="2026-13-01T00:00:00Z"), "更新清单的发布时间无效"),
                             (dict(extra=float("nan")), "更新清单无效")):
            with self.subTest(text=text):
                with self.assertRaises(ValueError) as caught:
                    updates._validate({**self.manifest, **change})
                self.assertEqual((str(caught.exception), caught.exception.ui_code), (text, "invalid"))

    def test_updates_raises_coded_chinese_originals_and_returns_codes(self):
        codes = {"unverified", "network", "invalid", "download_failed", "sha_mismatch", "size_mismatch",
                 "launch_failed", "preview_changed", "no_update", "confirm_required",
                 "busy"}   # the codes the sidebar's update card knows; busy: another install holds the lock
        raised = 0
        tree = ast.parse((ROOT / "swall/updates.py").read_text("utf-8"))
        success = {kw for call in ast.walk(tree) if isinstance(call, ast.Call)
                   and any(arg.arg == "ok" and ast.unparse(arg.value) == "True" for arg in call.keywords)
                   for kw in call.keywords if kw.arg == "code"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                with self.subTest(line=node.lineno):
                    self.assertEqual(ast.unparse(node.exc.func), "i18n.coded")
                    error, code = node.exc.args
                    text, = error.args
                    self.assertIn(code.value, codes)
                    self.assertRegex(text.value, CJK)
                    raised += 1
            elif (isinstance(node, ast.keyword) and node.arg in ("error", "code")
                  and isinstance(node.value, ast.Constant)):
                with self.subTest(line=node.value.lineno):
                    self.assertIn(node.value.value, {"ok", "launched"} if node in success else codes)
        self.assertGreater(raised, 25)
        # The API document explains every code a failed call can return (network is only an error_code).
        listed = (ROOT / "docs/API-client-v2.md").read_text("utf-8").split("### 失败代码", 1)[1].split("\n### ", 1)[0]
        self.assertEqual(codes - {"network"} - set(re.findall(r"(?m)^\| `(\w+)` \|", listed)), set())

    def test_status_keeps_the_check_code_and_names_it(self):
        self._fetch.side_effect = OSError("offline")
        updates.check(self.store, self.config, now=1700000000)
        status = self.api.client_update_status()
        self.assertEqual((status["error"], status["error_code"]), ("network", "network"))
        for code in ("invalid", "unverified", "an older free-form note"):
            with self.store.edit() as state:
                state["update"]["error"] = code
            status = self.api.client_update_status()
            self.assertEqual((status["error"], status["error_code"]),
                             (code, None if code == "an older free-form note" else code))

    def test_preview_gives_an_analysis_code_and_a_translated_reason(self):
        self.api.client_update_check_now()
        for lang in i18n.LANGS:
            with self.subTest(lang=lang):
                self.use(lang)
                preview = self.api.client_update_preview()   # the fixture's config does not use AI
                self.assertTrue(preview["ok"])
                self.assertEqual((preview["analysis_code"], preview["analysis_error"]), ("no_ai", i18n.t("no_ai", lang)))
                with patch.object(updates.backends, "selection", return_value=("codex", "")):
                    with patch.object(updates.analyze, "run_analysis", side_effect=OSError):
                        preview = self.api.client_update_preview()
                    self.assertEqual((preview["analysis_code"], preview["analysis_error"]),
                                     (None, i18n.t("setup_update_analysis_unavailable", lang)))
                    with patch.object(updates.analyze, "run_analysis", return_value=(None, "Codex 分析超时，进程已终止")):
                        preview = self.api.client_update_preview()
                    self.assertEqual((preview["analysis_code"], preview["analysis_error"]),
                                     (None, i18n.diagnostic("Codex 分析超时，进程已终止", lang)))
                    with patch.object(updates.analyze, "run_analysis", return_value=({"opinion": "fine"}, None)):
                        preview = self.api.client_update_preview()
                    self.assertEqual((preview["model_opinion"], preview["analysis_code"], preview["analysis_error"]),
                                     ("fine", None, None))
        self.assertEqual(i18n.t("setup_update_analysis_unavailable", "en"), "Analysis unavailable.")

    def test_the_update_notice_keeps_the_chinese_original_and_its_keys(self):
        self.use("en")
        self.api.client_update_check_now()
        row, = self.store.read()["notices"]
        self.assertEqual({k: row[k] for k in ("kind", "title", "text", "title_key", "text_key", "params")},
                         {"kind": "update", "title": "Dot Bridge", "text": "可以更新到 0.10.0",
                          "title_key": "setup_update_notice_title", "text_key": "update_available",
                          "params": {"version": "0.10.0"}})
        self.assertEqual(i18n.t(row["text_key"], "en", **row["params"]), "Update to 0.10.0 available")
        self.assertEqual(i18n.t(row["title_key"], "ja"), "Dot Bridge")


class BridgeTests(unittest.TestCase):
    """Setup and Remote Sessions calls as the windows reach them: the exposed functions."""

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "data")
        self.store.data.mkdir()
        self.api = webui.Api({"repos": []}, self.store)
        functions = []
        webui._expose(SimpleNamespace(expose=lambda *items: functions.extend(items)), self.api, SETUP_METHODS)
        self.bridge = {function.__name__: function for function in functions}

    def use(self, lang):
        write_json(self.store.data / "settings.json", {"language": lang})

    def test_a_failed_setup_install_reads_in_the_wizard_language(self):
        expected = {"zh": "下载超时，请重试", "en": "The download timed out. Try again.",
                    "ja": "ダウンロードがタイムアウトしました。再試行してください。"}
        with patch.object(runtime, "install", side_effect=runtime.SetupError("下载超时，请重试")):
            for lang, message in expected.items():
                with self.subTest(lang=lang):
                    self.use(lang)
                    job = self.bridge["client_setup_install"]("git", True)["job"]
                    state = wait_for_job(lambda: self.bridge["client_setup_install_poll"](job))
                    self.assertEqual((state["ok"], state["phase"], state["error"]), (False, "failed", message))

    def test_setup_status_rows_read_in_the_wizard_language(self):
        status = {"ok": True, "git": {"available": False, "error": "找不到可用的 git，请检查 dugite-native 签名、Gatekeeper 和隔离属性"},
                  "gh": {"available": False, "error": "gh 缺少必要选项，请安装 2.107.0"},
                  "api": [{"id": "api-openai", "label": "OpenAI 兼容 API", "configured": True, "masked_tail": "••••"},
                          {"id": "api-gemini", "label": "Gemini API", "configured": False, "masked_tail": None,
                           "error": "请先保存 API 密钥"}]}
        self.use("zh")
        self.assertEqual(webui._client_result(self.api, "client_setup_status", lambda api: status), status)
        self.use("en")
        shown = webui._client_result(self.api, "client_setup_status", lambda api: status)
        self.assertEqual(shown["git"]["error"], "No usable git found. Check the dugite-native signature, "
                                                "Gatekeeper and quarantine attributes.")
        self.assertEqual(shown["gh"]["error"], "Required gh flags missing. Install 2.107.0.")
        self.assertEqual([(row["label"], row["masked_tail"], row.get("error")) for row in shown["api"]],
                         [("OpenAI-compatible API", "••••", None), ("Gemini API", None, "Save an API key first.")])
        self.use("ja")
        shown = webui._client_result(self.api, "client_setup_status", lambda api: status)
        self.assertEqual(shown["git"]["error"],
                         "git が見つかりません。dugite-native の署名、Gatekeeper、隔離属性を確認してください。")
        self.assertEqual([(row["label"], row["masked_tail"], row.get("error")) for row in shown["api"]],
                         [("OpenAI 互換 API", "••••", None), ("Gemini API", None, "先にキーを保存してください。")])

    def test_my_devices_warnings_and_errors_read_in_the_interface_language(self):
        with self.store.edit() as state:
            state["devices"] = dict(status="alarm", warning="设备名单有无法验证的改动", pin="p",
                                    notices=["已丢弃未知设备或无法验证的消息"])
        expected = {
            "zh": ("设备名单有无法验证的改动", "已丢弃未知设备或无法验证的消息", "无效的设备操作"),
            "en": ("Unverifiable changes in the device list.", "Dropped an unknown or unverifiable device message.",
                   "Invalid device action."),
            "ja": ("端末リストに検証できない変更があります。","不明な端末または検証できないメッセージを破棄しました。",
                   "無効な端末操作です。"),
        }
        for lang, (warning, notice, invalid) in expected.items():
            with self.subTest(lang=lang):
                self.use(lang)
                status = self.bridge["client_devices_status"]()
                self.assertEqual((status["warning"], status["notices"]), (warning, [notice]))
                self.assertEqual(self.bridge["client_devices_start_preview"]("bogus", {}), {"ok": False, "error": invalid})
                self.assertEqual(self.api.client_devices_messages("1" * 32), {"ok": False, "code": "device_failed", "error": warning})


if __name__ == "__main__":
    unittest.main()
