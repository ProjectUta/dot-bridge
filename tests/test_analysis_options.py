"""Which analysis backends the settings list (the user's rule): only what this device has. A command line not detected
or an API not set up is not listed, greyed out or suggested; one detected that cannot be used (signed out) is greyed out
with why; the backend in use is always listed."""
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

    def test_only_what_this_device_has_is_listed(self):
        clis = [row("claude"), row("codex", installed=False), row("agy", logged_in=None)]
        apis = [api("api-anthropic"), api("api-openai", configured=True), api("api-gemini")]
        listed = self.options(clis, apis)
        self.assertEqual([o[0] for o in listed], ["claude", "agy", "api-openai", "none"])
        self.assertEqual(listed[1], ("agy", True, backends.LOGIN_UNKNOWN))

    def test_one_detected_that_cannot_be_used_is_greyed_out_with_why(self):
        listed = self.options([row("claude", logged_in=False), row("codex", installed=False),
                               row("agy", installed=False)], [api(name) for name in backends.apibackends.LABELS])
        self.assertEqual(listed[:-1], [("claude", False, "请先确认 CLI 登录状态")])

    def test_the_backend_in_use_is_listed_even_when_it_cannot_be_used(self):
        clis = [row("claude", installed=False), row("codex", installed=False), row("agy", installed=False)]
        apis = [api(name) for name in backends.apibackends.LABELS]
        with patch.object(backends, "command_prefix", return_value=["codex"]):   # saving it needs it there
            backends.save_selection({}, self.data, "codex")
        self.assertEqual([o[:2] for o in self.options(clis, apis)], [("codex", False), ("none", True)])
        backends.update_settings(self.data, {"ai_backend": "api-gemini"})
        self.assertEqual([o[:2] for o in self.options(clis, apis)], [("api-gemini", False), ("none", True)])

    def test_positive_control_nothing_installed_lists_only_none(self):
        clis = [row(name, installed=False) for name in backends.LABELS]
        self.assertEqual(self.options(clis, [api(name) for name in backends.apibackends.LABELS]),
                         [("none", True, backends.option({}, "none", lang="zh")["detail"])])


if __name__ == "__main__":
    unittest.main()
