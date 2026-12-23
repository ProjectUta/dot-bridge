"""Settings list added AIs and explain a broken current choice."""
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
        self.apps = set()
        self.enterContext(patch("swall.tools.app_installed", side_effect=self.apps.__contains__))

    def options(self, clis, apis):
        status = dict(cli=clis, api=apis)
        return [(o["id"], o["available"], o["detail"])
                for o in backends.analysis_options({}, self.data, status=status)["options"]]

    def test_installed_tools_and_all_saved_entries_are_listed(self):
        clis = [row("claude"), row("codex", installed=False), row("agy", logged_in=None)]
        apis = [api("api-anthropic"), api("api-openai", configured=True), api("api-gemini")]
        self.assertEqual(self.options(clis, apis)[:-1], [
            ("claude", True, "2.1.3"), ("agy", True, backends.LOGIN_UNKNOWN),
            ("api-anthropic", False, "未设置"), ("api-openai", True, "model"), ("api-gemini", False, "未设置")])

    def test_desktop_only_and_signed_out_tools_explain_why_they_cannot_analyse(self):
        self.apps.update(("claude", "codex"))
        backends.update_settings(self.data, {"language": "en"})
        clis = [row("claude", logged_in=False), row("codex", installed=False)]
        self.assertEqual(self.options(clis, [])[:-1], [
            ("claude", False, "未登录"), ("codex", False, i18n.t("health_cli_missing", "en", label="Codex"))])

    def test_missing_current_choice_is_kept_until_the_user_switches(self):
        clis = [row(name, installed=False) for name in backends.LABELS]
        for selected, detail in (("codex", "未安装"), ("api-gemini", "未设置")):
            apis = [api(selected)] if selected.startswith("api-") else []
            backends.update_settings(self.data, {"ai_backend": selected, "ai_config_backend": None})
            self.assertEqual(self.options(clis, apis)[:-1], [(selected, False, detail)])
        backends.update_settings(self.data, {"ai_backend": "none"})
        self.assertEqual([o[:2] for o in self.options(clis, [])], [("none", True)])

    def test_provider_editor_and_setup_wizard_can_still_add_a_new_backend(self):
        status = dict(cli=[row("agy", installed=False)], api=[api("api-gemini")])
        result = backends.analysis_options({}, self.data, status=status)
        self.assertEqual(result["providers"], status["api"])
        self.assertEqual([o["id"] for o in result["options"]], ["api-gemini", "none"])
        wizard = backends.analysis_options({}, self.data, status=status, include_all=True)
        self.assertEqual([o["id"] for o in wizard["options"]], ["agy", "api-gemini", "none"])


if __name__ == "__main__":
    unittest.main()
