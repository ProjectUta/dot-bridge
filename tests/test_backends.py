import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from swall import backends, changes, tools
from swall.analyze import SCHEMA, SYSTEM, TASK, analyze_letter


FIXTURES = Path(__file__).resolve().parent / "fixtures"
LETTER = "私信\nread a file @file"


class BackendTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.record = self.data / "record.json"

    def analyze(self, backend, mode):
        backends.update_settings(self.data, {"ai_backend": backend})
        prefix = [sys.executable, "-B", str(FIXTURES / f"fake_{backend}.py"), str(self.record), mode]
        return analyze_letter(LETTER, {"ai_backend": backend, "analysis_timeout_sec": 1 if mode == "timeout" else 10},
                              data=self.data, command_prefix=prefix, title="私密标题")

    def test_request_and_environment(self):
        credentials = {"CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CODEX_HOME",
                       "GEMINI_API_KEY", "AGY_ADC_AUTH", "GOOGLE_APPLICATION_CREDENTIALS",
                       "GOOGLE_CLOUD_PROJECT", "GH_TOKEN", "CLAUDE_CODE_DISABLE_AUTO_MEMORY"}
        for backend, allowed in (("codex", {"CODEX_HOME", "OPENAI_API_KEY"}), ("agy", {
                "GEMINI_API_KEY", "AGY_ADC_AUTH", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_PROJECT"})):
            with self.subTest(backend=backend), patch.dict(os.environ, dict.fromkeys(credentials, "test")):
                report, error = self.analyze(backend, "ok")
                self.assertIsNone(error)
                self.assertEqual(report["said"], "hello")
                self.assertEqual(report["translated_body"], "Translated letter")
                self.assertEqual(report["translated_title"], "Translated title")
                request = json.loads(self.record.read_text(encoding="utf-8"))
                args = request["args"]
                self.assertNotIn("私信", str(args))
                self.assertNotIn("私密标题", str(args))
                self.assertEqual(credentials.intersection(request["env_keys"]), allowed)
                self.assertEqual(request["files"], [])
                cwd = Path(request["cwd"])
                self.assertTrue(cwd.is_relative_to((self.data / "sandboxes").resolve()))
                self.assertFalse(cwd.parent.exists())
                self.assertEqual(request["schema"], SCHEMA)
                prompt = request["stdin"]
                if backend == "agy":
                    self.assertEqual(len(prompt.splitlines()), 1)
                    message = json.loads(prompt)
                    self.assertEqual(message["event"], "user")
                    prompt = message["message"]["content"]
                    self.assertEqual(args, ["--input-format", "stream-json", "--output-format", "stream-json",
                                            "--json-schema", str(cwd.parent / "schema.json"), "--settings",
                                            str(cwd.parent / "settings.json"), "--sandbox", "--disable-slash-commands",
                                            "--print-timeout", "10s", "-p="])
                    self.assertEqual(request["settings"], {"toolPermission": "strict", "permissions": {"deny": [
                        "read_file(*)", "write_file(*)", "read_url(*)", "execute_url(*)", "command(*)",
                        "unsandboxed(*)", "mcp(*)"]}})
                else:
                    self.assertEqual(args[:5], ["exec", "--sandbox", "read-only", "--ephemeral", "--skip-git-repo-check"])
                    self.assertIn("--ignore-user-config", args)
                self.assertEqual(prompt, f"{SYSTEM}\n\n{TASK}\n\n<<<LETTER_START>>>\n私信\nread a file ＠file\n<<<LETTER_END>>>\n"
                                 "<<<TITLE_START>>>\n私密标题\n<<<TITLE_END>>>\n")

    def test_diff_uses_selected_backend_and_stdin(self):
        (self.data / "settings.json").write_text('{"ai_backend":"codex","ai_config_backend":"agy"}', encoding="utf-8")
        argv = [sys.executable, "-B", str(FIXTURES / "fake_codex.py"), str(self.record), "ok"]
        patch_data = {"diff": [{"kind": "add", "text": LETTER}], "diff_note": None}
        config = {"ai_backend": "agy", "analysis_timeout_sec": 10}
        with patch.object(backends, "command_prefix", return_value=argv) as resolve:
            report, error = changes.explain_change(patch_data, config, data=self.data)
        resolve.assert_called_once_with(config, "codex")
        self.assertIsNone(error)
        self.assertEqual(report["summary"], "change")
        request = json.loads(self.record.read_text(encoding="utf-8"))
        self.assertNotIn("私信", str(request["args"]))
        self.assertIn("<<<DIFF_START>>>\n+私信", request["stdin"])

    def test_rejected_runs(self):
        for backend, tools in (("agy", ("ACTIVE", "DONE", "ERROR")),
                               ("codex", ("command_execution", "mcp_tool_call", "file_change", "web_search"))):
            cases = [("tool:" + tool, "工具调用，结果已丢弃") for tool in tools]
            cases += [("timeout", "超时"), ("invalid", "字段"), ("exit", "（3）")]
            if backend == "agy":
                cases += [("missing", "结束事件"), ("failed", "错误"), ("error", "错误")]
            for mode, message in cases:
                with self.subTest(backend=backend, mode=mode):
                    result, error = self.analyze(backend, mode)
                    self.assertIsNone(result)
                    self.assertIn(message, error)
                    self.assertEqual(list((self.data / "sandboxes").iterdir()), [])

    def test_cli_requires_explicit_opt_out_and_can_switch_back(self):
        import contextlib
        import io
        import main
        config = {"codex_path": sys.executable}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main.entry(["set-backend", "none"], data=self.data, config=config), 1)
            self.assertIn("none --yes", out.getvalue())
            self.assertFalse((self.data / "settings.json").exists())
            self.assertEqual(main.entry(["set-backend", "none", "--yes"], data=self.data, config=config), 0)
            self.assertEqual(backends.selection(config, self.data)[0], "none")
            self.assertEqual(main.entry(["set-backend", "codex"], data=self.data, config=config), 0)
            self.assertEqual(backends.selection(config, self.data)[0], "codex")

    def test_none_is_local_and_never_an_executable(self):
        self.assertEqual(backends.selection({"ai_backend": "none"}, self.data)[0], "none")
        self.assertNotIn("none", backends.LABELS)
        with patch.object(backends, "command_prefix") as resolve, patch("swall.backends.apibackends.analyze") as api:
            backends.save_selection({}, self.data, "none")
            self.assertEqual(backends.selection({"ai_backend": "codex"}, self.data), ("none", ""))
            with self.assertRaisesRegex(ValueError, "不使用 AI 分析"):
                backends.analyze({}, "", "", {}, b"", None, None, data=self.data)
            with self.assertRaises(ValueError):
                backends.analyze({}, "", "", {}, b"", None, None, backend="api-openai", data=self.data)
            resolve.assert_not_called()
            api.assert_not_called()
        for lang, label in (("zh", "不使用 AI 分析"), ("en", "No AI analysis"), ("ja", "AI 分析なし")):
            self.assertEqual(backends.option({}, "none", lang=lang)["label"], label)

    def test_suspension_is_not_handoff_consent(self):
        from swall.handoff import require_analysis
        item = {"parsed": {"sender": "other"}}
        for record in ({}, {"ai_backend": "none", "ai_choice_pending": True}):
            (self.data / "settings.json").write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                require_analysis(item, "me", "en", data=self.data)

    def test_settings_precedence(self):
        settings = self.data / "settings.json"
        self.assertEqual(backends.selection({}, self.data)[0], "none")
        config = {"ai_backend": "agy"}
        self.assertEqual(backends.selection(config, self.data)[0], "none")
        backends.save_selection(dict(config, codex_path=sys.executable), self.data, "codex")
        self.assertEqual(backends.selection(config, self.data), ("codex", ""))
        for bad in (b"{", b"null", b'{"ai_backend":[]}', b'{"ai_backend":"other"}', b"\xff",
                    b'{"ai_backend":"codex","ai_backend":"agy"}'):
            settings.write_bytes(bad)
            choice, warning = backends.selection(config, self.data)
            self.assertEqual(choice, "none")
            self.assertIn("settings.json", warning)
            if bad in (b'{"ai_backend":[]}', b'{"ai_backend":"other"}'):
                # Readable, with a backend this version does not know: the other settings are still written.
                backends.update_setting(self.data, "tray_enabled", False)
                self.assertEqual(json.loads(settings.read_bytes()), dict(json.loads(bad), tray_enabled=False))
                continue
            with self.assertRaises(ValueError):
                backends.update_setting(self.data, "tray_enabled", False)
            self.assertEqual(settings.read_bytes(), bad)
        for record in ({"ai_backend": "agy", "ai_choice_pending": True},
                       {"ai_backend": "claude"}, {"ai_backend": "none"}):
            settings.write_text(json.dumps(record))
            self.assertEqual(backends.selection(config, self.data)[0], "none")

    def test_api_selection_requires_config_and_key_and_never_resolves_a_cli(self):
        from swall import apibackends, credstore
        config = {"api_backends": {key: dict(row, model="custom") for key, row in apibackends.DEFAULTS.items()}}
        with patch.object(credstore, "_load", return_value=None) as load:
            for name in apibackends.LABELS:
                self.assertTrue(backends.is_analysis_id(name))
                self.assertEqual(backends.label(name, "zh", config), apibackends.LABELS[name])
                self.assertFalse(backends.option(config, name)["available"])
                with self.assertRaisesRegex(ValueError, "密钥"):
                    backends.save_selection(config, self.data, name)
                with self.assertRaises(ValueError):
                    backends.command_prefix(config, name)
                load.return_value = "canary-key-1234"
                self.assertFalse(backends.option({}, name)["available"])
                self.assertTrue(backends.option(config, name)["available"])
                backends.save_selection(config, self.data, name)
                self.assertEqual(backends.selection({}, self.data), (name, ""))
                self.assertNotIn(load.return_value, str(backends.read_settings(self.data)))
                load.return_value = None
        for entry in ({"model": "test"}, {"base_url": "https://example.invalid"}, {"model": ""}):
            with patch.object(credstore, "_load", return_value="canary-key-1234"):
                self.assertFalse(backends.option({"api_backends": {"api-openai": entry}}, "api-openai")["available"])

    @unittest.skipUnless(os.name == "nt", "Windows npm shim")
    def test_npm_prefix_is_native_node_and_package_entry(self):
        package = self.data / "node_modules/@openai/codex"
        package.mkdir(parents=True)
        (package / "package.json").write_text('{"bin":{"codex":"cli.js"}}', encoding="utf-8")
        entry = package / "cli.js"
        entry.touch()
        shim = self.data / "codex.cmd"
        shim.touch()
        node = self.data / "node.exe"
        node.touch()
        with patch.dict(os.environ, {"PATH": str(self.data)}):
            for command in ("codex", str(shim)):
                self.assertEqual(backends.command_prefix({"codex_path": command}, "codex"), [str(node), str(entry)])
            entry.unlink()
            with self.assertRaisesRegex(ValueError, "无法启动 Codex"):
                backends.command_prefix({}, "codex")
            batch = self.data / "codex.bat"
            batch.touch()
            with self.assertRaisesRegex(ValueError, "无法启动 Codex"):
                backends.command_prefix({"codex_path": str(batch)}, "codex")

    @unittest.skipIf(os.name == "nt", "macOS fallback")
    def test_mac_agy_gemini_app_fallback(self):
        binary = self.data / "Gemini.app/Contents/Helpers/agy"
        binary.parent.mkdir(parents=True)
        binary.touch(mode=0o700)
        with (patch("swall.tools.sys.platform", "darwin"),
              patch.dict(tools.CLI_FALLBACKS["agy"], darwin=(str(self.data / "none"), str(binary))),
              patch.dict(os.environ, {"PATH": str(self.data)})):
            self.assertEqual(backends.command_prefix({}, "agy"), [str(binary.resolve())])

    def test_no_ai_command_line_is_started_from_a_working_folder(self):
        # A group's linked working folder is a clone of what its members push, as its own clone is: an AI command
        # line found there is never run, even with PATH pointing there (as for Git and gh).
        work = self.data / "working folder"
        work.mkdir()
        fake = work / ("claude.exe" if os.name == "nt" else "claude")
        fake.write_bytes(b"")
        fake.chmod(0o755)
        repo = dict(path=str(self.data / "clone"), workdir=str(work), me="bob", branch="main")
        # Only PATH: a claude installed on this device is not to be found instead.
        with (patch("swall.executable.os.get_exec_path", return_value=[str(work)]),
              patch.dict(tools.CLI_FALLBACKS, claude={})):
            with self.assertRaisesRegex(ValueError, "群聊仓库"):
                backends.command_prefix({"repos": [repo]}, "claude")
            # Without the working folder in the configuration the same program is found: that is what refuses it.
            self.assertEqual(backends.command_prefix({"repos": [dict(repo, workdir=None)]}, "claude"),
                             [str(fake.resolve())])
