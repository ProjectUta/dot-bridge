"""Analysis lists every supported backend, including those unavailable here."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from swall import backends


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

    def options(self, clis, apis):
        status = dict(cli=clis, api=apis)
        return [(o["id"], o["available"], o["detail"])
                for o in backends.analysis_options({}, self.data, status=status)["options"]]

    def test_every_backend_is_listed_with_the_reason_when_unavailable(self):
        clis = [row("claude"), row("codex", installed=False), row("agy", logged_in=None)]
        apis = [api("api-anthropic"), api("api-openai", configured=True), api("api-gemini")]
        self.assertEqual(self.options(clis, apis)[:-1], [
            ("claude", True, "2.1.3"), ("codex", False, "未安装"), ("agy", True, backends.LOGIN_UNKNOWN),
            ("api-anthropic", False, "未设置"), ("api-openai", True, "model"), ("api-gemini", False, "未设置")])

    def test_no_api_settings_yet(self):
        apis = [backends.apibackends.status({}, name) for name in backends.apibackends.LABELS]
        self.assertEqual(self.options([], apis)[:-1], [(p["id"], False, "未设置") for p in apis])

    def test_signed_out_and_missing_backends_stay_disabled_even_when_selected(self):
        clis = [row("claude", logged_in=False), row("codex", installed=False), row("agy", installed=False)]
        apis = [api(name) for name in backends.apibackends.LABELS]
        for selected in ("claude", "codex", "api-gemini"):
            backends.update_settings(self.data, {"ai_backend": selected})
            listed = self.options(clis, apis)
            self.assertEqual([o[0] for o in listed], [*backends.LABELS, *backends.apibackends.LABELS, "none"])
            self.assertEqual([o[0] for o in listed if o[1]], ["none"])
            self.assertEqual(listed[0][2], "未登录")


if __name__ == "__main__":
    unittest.main()
