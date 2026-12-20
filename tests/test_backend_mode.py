"""backends.mode: “use AI or not” in one place (U7, T18), and backends.selectable: the one gate for choosing an
analysis backend (the windows, main.py set-backend)."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import main
from swall import backends, i18n, settings, setupapi
from swall.backends import LOGIN_UNKNOWN, PAUSED, Mode, mode

CLAUDE = {"ai_backend": "claude"}
# (config, settings, expected Mode): the truth table. A missing ai_config_backend is the same as ai_backend.
TABLE = [
    # Nothing to go by: no file (None), an unreadable one, not an object.
    (CLAUDE, None, Mode("none", True, False, PAUSED)),
    (CLAUDE, settings.Unreadable(), Mode("none", True, False, PAUSED)),
    (CLAUDE, ["claude"], Mode("none", True, False, PAUSED)),
    # Nothing chosen yet.
    (CLAUDE, {}, Mode("none", True, False, PAUSED)),
    # Going without AI: confirmed, or still pending (the installer found nothing: no warning, the wizard asks).
    (CLAUDE, {"ai_backend": "none"}, Mode("none", False, True, None)),
    (CLAUDE, {"ai_backend": "none", "ai_choice_pending": False}, Mode("none", False, True, None)),
    (CLAUDE, {"ai_backend": "none", "ai_choice_pending": True}, Mode("none", True, False, None)),
    (CLAUDE, {"ai_backend": "none", "ai_choice_pending": "yes"}, Mode("none", True, False, None)),
    # A backend chosen under this config.json's ai_backend.
    (CLAUDE, {"ai_backend": "claude", "ai_config_backend": "claude"}, Mode("claude", False, False, None)),
    (CLAUDE, {"ai_backend": "claude"}, Mode("claude", False, False, None)),
    (CLAUDE, {"ai_backend": "codex", "ai_config_backend": "claude"}, Mode("codex", False, False, None)),
    ({}, {"ai_backend": "codex", "ai_config_backend": None}, Mode("codex", False, False, None)),
    ({"ai_backend": "none"}, {"ai_backend": "api-openai", "ai_config_backend": "none"},
     Mode("api-openai", False, False, None)),
    # Pending: the installer's choice, not yet confirmed by the user.
    (CLAUDE, {"ai_backend": "claude", "ai_choice_pending": True}, Mode("none", True, False, PAUSED)),
    # config.json inconsistent: changed since the choice, unknown, or not given at all (main.py health used to pass {}).
    ({"ai_backend": "codex"}, {"ai_backend": "claude", "ai_config_backend": "claude"}, Mode("none", True, False, PAUSED)),
    ({"ai_backend": "future-ai"}, {"ai_backend": "claude", "ai_config_backend": "future-ai"},
     Mode("none", True, False, PAUSED)),
    ({}, {"ai_backend": "claude", "ai_config_backend": "claude"}, Mode("none", True, False, PAUSED)),
    (None, {"ai_backend": "claude", "ai_config_backend": "claude"}, Mode("none", True, False, PAUSED)),
    (None, {"ai_backend": "none"}, Mode("none", False, True, None)),   # going without AI needs no config.json
    # A backend this version does not know (saved by a newer one).
    (CLAUDE, {"ai_backend": "future-ai", "ai_config_backend": "claude"}, Mode("none", True, False, PAUSED)),
]


class ModeTests(unittest.TestCase):
    def test_t18_the_truth_table(self):
        for config, saved, expected in TABLE:
            with self.subTest(config=config, saved=saved):
                self.assertEqual(mode(config, saved), expected)
                self.assertEqual(mode(config, saved).chosen, None if expected.paused else expected.backend)

    def test_t18_selection_and_confirmed_skip_are_mode(self):
        # The older names give what mode gives, read from the file (none: as unreadable).
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            for config, saved, expected in TABLE:
                if not isinstance(saved, dict) or isinstance(saved, settings.Unreadable) or config is None:
                    continue
                with self.subTest(config=config, saved=saved):
                    (data / "settings.json").write_text(json.dumps(saved), "utf-8")
                    self.assertEqual(backends.selection(config, data), (expected.backend, expected.warning or ""))
                    self.assertEqual(backends.selection(config, settings=saved), (expected.backend, expected.warning or ""))
                    self.assertEqual(backends.confirmed_skip(data), expected.skip_confirmed)
            (data / "settings.json").write_text("{", "utf-8")
            self.assertEqual(backends.selection(CLAUDE, data), ("none", PAUSED))
            self.assertFalse(backends.confirmed_skip(data))
            (data / "settings.json").unlink()
            self.assertEqual(backends.selection(CLAUDE, data), ("none", PAUSED))

    def test_t18_health_says_no_ai_only_when_so(self):
        # An installed copy always has ai_config_backend: judged against {} it was paused, and main.py health said
        # "no AI analysis" for every installation (map-config 2.2).
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            data.mkdir()
            (root / "config.json").write_text(json.dumps({"repos": [], "ai_backend": "claude"}), "utf-8")
            backends.update_settings(data, {"ai_backend": "claude", "ai_config_backend": "claude",
                                            "ai_choice_pending": False, "language": "en"})
            no_ai = i18n.t("no_ai", "en")
            self.assertEqual(backends.selection({}, data)[0], "none")   # what health asked before (positive control)
            self.assertNotIn(no_ai, health(data))
            backends.update_settings(data, {"ai_backend": "none"})
            self.assertIn(no_ai, health(data))
            (root / "config.json").write_text("{", "utf-8")   # unreadable: judged without it, as before
            backends.update_settings(data, {"ai_backend": "claude"})
            self.assertIn(no_ai, health(data))


def health(data):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        main.health_command(False, data)
    return out.getvalue()


def answers(version=b"agy 1.2.3", login=None):
    """subprocess.run for a command line's probes: --version gives version; the sign-in question gives login
    (returncode, stdout), or nothing to go by."""
    def run(argv, **kwargs):
        if argv[1:] == ["--version"]:
            return subprocess.CompletedProcess(argv, 0, version)
        code, out = login or (2, b"")
        return subprocess.CompletedProcess(argv, code, out)
    return run


class SelectableTests(unittest.TestCase):
    def test_a_command_line_that_cannot_say_whether_it_is_signed_in_can_be_chosen(self):
        with patch.object(backends, "command_prefix", return_value=["agy"]), \
                patch.object(subprocess, "run", side_effect=answers()):
            self.assertEqual(backends.selectable({}, "agy"), (True, LOGIN_UNKNOWN))
            self.assertTrue(setupapi.backend_ready({}, "agy"))
            options = {o["id"]: o for o in backends.analysis_options({}, Path(tempfile.gettempdir()) / "no-data")["options"]}
            self.assertEqual((options["agy"]["available"], options["agy"]["detail"]), (True, LOGIN_UNKNOWN))
        self.assertEqual(i18n.diagnostic(LOGIN_UNKNOWN, "en"), "Sign-in status unknown.")
        self.assertEqual(i18n.diagnostic(LOGIN_UNKNOWN, "ja"), "ログイン状態は不明です。")

    def test_signed_out_missing_or_broken_cannot_be_chosen_and_signed_in_can(self):
        signed_out = (0, b'{"loggedIn": false}')
        signed_in = (0, b'{"loggedIn": true}')
        with patch.object(backends, "command_prefix", return_value=["claude"]):
            with patch.object(subprocess, "run", side_effect=answers(b"claude 2.1.0", signed_out)):
                self.assertEqual(backends.selectable({}, "claude"), (False, "请先确认 CLI 登录状态"))
            with patch.object(subprocess, "run", side_effect=answers(b"no version", signed_in)):
                self.assertFalse(backends.selectable({}, "claude")[0])
            with patch.object(subprocess, "run", side_effect=answers(b"claude 2.1.0", signed_in)):
                self.assertEqual(backends.selectable({}, "claude"), (True, None))
        with patch.object(backends, "command_prefix", side_effect=ValueError("找不到")):
            self.assertFalse(backends.selectable({}, "codex")[0])
        self.assertEqual(backends.selectable({}, "none"), (True, None))
        self.assertEqual(backends.selectable({}, "future-ai"), (False, "无效的 AI 后端"))
        self.assertFalse(backends.selectable({}, "api-gemini")[0])   # no key saved

    def test_the_windows_and_set_backend_use_the_same_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            data.mkdir()
            from swall.state import Store
            store = Store(data)
            config = {"repos": [], "agy_path": "agy"}
            with patch.object(backends, "command_prefix", return_value=["agy"]), \
                    patch.object(subprocess, "run", side_effect=answers()), \
                    patch.object(backends, "_sync_hooks"):
                from swall import webui
                api = webui.Api(config, store)
                self.assertTrue(api.set_backend("agy")["ok"])      # it used to be refused for ever (map-config 2.2)
                self.assertEqual(backends.selection(config, data)[0], "agy")
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = main.entry(["set-backend", "agy"], data=data, config=config, store=store)
                self.assertEqual(code, 0, out.getvalue())
            with patch.object(backends, "command_prefix", return_value=["claude"]), \
                    patch.object(subprocess, "run", side_effect=answers(b"claude 2.1.0", (0, b'{"loggedIn": false}'))), \
                    patch.object(backends, "_sync_hooks"):
                self.assertFalse(api.set_backend("claude")["ok"])
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = main.entry(["set-backend", "claude"], data=data, config=config, store=store)
                self.assertEqual(code, 1)
                self.assertIn(i18n.diagnostic("请先确认 CLI 登录状态", i18n.current(data)), out.getvalue())
            self.assertEqual(backends.selection(config, data)[0], "agy")   # neither changed it

    def test_the_setup_pages_count_as_ready_what_can_be_chosen(self):
        # cli_status "ready" (the wizard's "1 ready") wanted a sign-in: with only Antigravity it said "None ready"
        # while the card below offered Antigravity to choose.
        signed_in, signed_out = (0, b'{"loggedIn": true}'), (0, b'{"loggedIn": false}')
        cases = (("agy", answers(), True), ("claude", answers(b"claude 2.1.0", signed_in), True),
                 ("claude", answers(b"claude 2.1.0"), True), ("claude", answers(b"claude 2.1.0", signed_out), False),
                 ("codex", answers(b"no version", (0, b"")), False))
        for name, run, ready in cases:
            with self.subTest(name=name, ready=ready), patch.object(backends, "command_prefix", return_value=[name]), \
                    patch.object(subprocess, "run", side_effect=run):
                row = setupapi.cli_status({}, name)
                self.assertIs(row["ready"], ready)
                self.assertIs(backends.selectable({}, name)[0], ready)
                self.assertIs(backends.selectable({}, name, status=dict(cli=[row], api=[]))[0], ready)


class ChosenTests(unittest.TestCase):
    def test_the_settings_show_no_choice_while_it_is_open(self):
        # The sidebar's settings show as chosen what mode gives: nothing while the choice is open (pending, made under
        # another config.json), and going without AI only once it was confirmed.
        from swall import tools, webui
        from swall.state import Store
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(backends, "command_prefix", side_effect=ValueError("找不到")), \
                patch.object(tools, "app_installed", return_value=False):
            data = Path(tmp) / "data"
            data.mkdir()
            store = Store(data)
            rows = [(config, saved, expected) for config, saved, expected in TABLE
                    if type(saved) is dict and isinstance(config, dict)]
            self.assertIn(({"ai_backend": "none", "ai_choice_pending": True}, None),
                          [(saved, expected.chosen) for _, saved, expected in rows])
            for config, saved, expected in rows:
                with self.subTest(config=config, saved=saved):
                    (data / "settings.json").write_text(json.dumps(saved), "utf-8")
                    api = webui.Api(dict(config, repos=[]), store)
                    self.assertEqual(api.get_settings()["backend"], expected.chosen)


class ScanPopupTests(unittest.TestCase):
    @patch("swall.scan.resident_notifications", lambda: False)
    def test_a_popup_without_the_scans_config_judges_by_this_installations(self):
        # Judged against no config.json, an installed copy (ai_config_backend saved) counted as paused, and
        # unanalysed mail never came up.
        from swall import scan
        from swall.state import Store
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root / "data")
            store.data.mkdir()
            (store.data.parent / "config.json").write_text(json.dumps({"repos": [], "ai_backend": "claude"}), "utf-8")
            backends.update_settings(store.data, {"ai_backend": "claude", "ai_config_backend": "claude",
                                                  "ai_choice_pending": False})
            repos = [dict(github="acme/chat", me="Me", path=".")]
            sha, name = "a" * 40, "20261202-0930-提问.md"
            with store.edit() as state:
                state["repos"] = {"acme/chat": dict(checked_sha=sha)}
            store.put(dict(repo="acme/chat", filename=name, fingerprint="abc", pinned=sha))
            self.assertEqual(mode({"repos": repos}, settings.load(store.data)).backend, "none")   # what it was
            popup = Mock()
            scan.maybe_launch_ui(store, repos, popup)
            popup.assert_called_once_with(["acme/chat", name])


if __name__ == "__main__":
    unittest.main()
