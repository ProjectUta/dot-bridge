"""Which analysis backends the settings list (the user's rule): only what this device has. A command line not detected
or an API not set up is not listed, greyed out or suggested; one detected that cannot be used (signed out) is greyed out
with why; the backend in use is always listed, with why it cannot be used."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from swall import backends, i18n


def row(name, installed=True, version="2.1.3", logged_in=True):
    return dict(id=name, label=backends.LABELS[name], installed=installed, version=version if installed else None,
                logged_in=logged_in if installed else None)


def api(name, configured=False):
    return dict(id=name, label=backends.apibackends.LABELS[name], configured=configured, model="model",
                **({} if configured else {"error": "请先保存 API 密钥"}))


class OptionsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "data"
        self.data.mkdir()
        self.enterContext(patch.object(backends, "_sync_hooks"))

        self.apps = set()
        self.enterContext(patch("swall.tools.app_installed", side_effect=self.apps.__contains__))

    def options(self, clis, apis):
        status = dict(cli=clis, api=apis)
        return [(o["id"], o["available"], o["detail"])
                for o in backends.analysis_options({}, self.data, status=status)["options"]]

    def test_only_what_this_device_has_is_listed(self):
        clis = [row("claude"), row("codex", installed=False), row("agy", logged_in=None)]
        apis = [api("api-anthropic"), api("api-openai", configured=True), api("api-gemini")]
        listed = self.options(clis, apis)
        self.assertEqual([o[0] for o in listed], ["claude", "agy", "api-openai", "none"])
        self.assertEqual(listed[1], ("agy", True, backends.LOGIN_UNKNOWN))

    def test_one_detected_that_cannot_be_used_is_greyed_out_with_why(self):
        listed = self.options([row("claude", logged_in=False), row("codex", version=None, logged_in=None),
                               row("agy", installed=False)], [api(name) for name in backends.apibackends.LABELS])
        self.assertEqual(listed[:-1], [("claude", False, "未登录"), ("codex", False, "无法运行")])
        for why in ("未安装", "未登录", "无法运行", "未设置"):               # shown in the page's language
            self.assertEqual(i18n.diagnostic(why, "zh"), why)
            self.assertEqual(len({why, *(i18n.diagnostic(why, lang) for lang in ("en", "ja"))}), 3)

    def test_desktop_only_and_signed_out_tools_explain_why_they_cannot_analyse(self):
        self.apps.update(("claude", "codex"))
        backends.update_settings(self.data, {"language": "en"})
        clis = [row("claude", logged_in=False), row("codex", installed=False)]
        self.assertEqual(self.options(clis, [])[:-1], [
            ("claude", False, "未登录"), ("codex", False, i18n.t("health_cli_missing", "en", label="Codex"))])

    def test_the_backend_in_use_is_listed_even_when_it_cannot_be_used(self):
        clis = [row("claude", installed=False), row("codex", installed=False), row("agy", installed=False)]
        apis = [api(name) for name in backends.apibackends.LABELS]
        with patch.object(backends, "command_prefix", return_value=["codex"]):   # saving it needs it there
            backends.save_selection({}, self.data, "codex")
        self.assertEqual(self.options(clis, apis)[:-1], [("codex", False, "未安装")])
        backends.update_settings(self.data, {"ai_backend": "api-gemini"})
        for missing in ("请先保存 API 密钥", "请先配置 API 模型和地址"):
            apis = [dict(api(name), error=missing) for name in backends.apibackends.LABELS]
            self.assertEqual(self.options(clis, apis)[:-1], [("api-gemini", False, "未设置")])
        # What is wrong with settings that are there is said as it is (and one that can be used gives its model).
        wrong = [dict(api("api-gemini"), error="API 模型名无效"), api("api-openai", configured=True)]
        self.assertEqual(self.options(clis, wrong)[:-1],
                         [("api-gemini", False, "API 模型名无效"), ("api-openai", True, "model")])

    def test_migrated_and_new_entries_keep_auto_handoff_and_status_checks(self):
        from swall import autohandoff, statuscheck
        from swall.state import Store
        repo = {"key": "demo/group", "me": "Fern"}
        config = {"ai_backend": "api-openai", "api_backends": {
            "api-openai": {"model": "demo", "base_url": "https://example.invalid/v1"}}}
        entries = backends.apibackends.entries(config)
        self.assertEqual(entries["api-openai"]["format"], "openai")
        config["api_backends"]["api-1234abcd"] = entries["api-openai"].copy()
        for name in ("api-openai", "api-1234abcd"):
            with self.subTest(name=name):
                backends.update_settings(self.data, dict(ai_backend=name, ai_config_backend="api-openai",
                                                         ai_choice_pending=False))
                group = autohandoff.Group(Store(self.data), config, repo, {}, [], self.data.parent)
                self.assertFalse(group.no_analysis)
                safe = dict(safe=True, risk_level="low", summary="ok", reason="ok")
                with patch.object(backends.apibackends, "analyze", return_value=safe) as call:
                    self.assertEqual(statuscheck.check_status("demo", config, data=self.data), (safe, None))
                    self.assertEqual(call.call_args.args[1], name)
                record = {"checked_status": {"demo.md": {"retry_at": 42, "backend": "api-openai"}}}
                self.assertEqual(statuscheck.end_waits([record], name), name != "api-openai")

    def test_positive_control_nothing_installed_lists_only_none(self):
        clis = [row(name, installed=False) for name in backends.LABELS]
        self.assertEqual(self.options(clis, [api(name) for name in backends.apibackends.LABELS]),
                         [("none", True, backends.option({}, "none", lang="zh")["detail"])])


if __name__ == "__main__":
    unittest.main()
