"""swall.tools: which AI tools this device has, worked out in one place (U9)."""
import contextlib
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import install_snapshot
from swall import backends, handoff, setupapi, tools

ROOT = Path(__file__).resolve().parents[1]


class FallbackTests(unittest.TestCase):
    """CLI_FALLBACKS is the one table of where a command line's own installer puts it: Dot Bridge and its installer
    look in the same places."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "home"
        self.empty = Path(temp.name) / "no tools here"
        self.empty.mkdir()
        self.binary = self.home / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")
        self.binary.parent.mkdir(parents=True)
        self.binary.write_bytes(b"")
        self.binary.chmod(0o700)
        for patcher in (patch.object(Path, "home", return_value=self.home),
                        patch.dict(os.environ, PATH=str(self.empty))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_claude_installed_by_its_own_installer_is_found_outside_path(self):
        # A Dock or tray start may not have ~/.local/bin in PATH: the installer found Claude there, so does the app.
        self.assertEqual(tools.cli_fallbacks("claude"), (self.binary,))
        self.assertEqual(backends.command_prefix({}, "claude"), [str(self.binary.resolve())])
        self.assertTrue(tools.cli({}, "claude").installed)
        config = {}
        with contextlib.redirect_stderr(io.StringIO()) as error:
            install_snapshot.warn_if_missing(config, "claude", self.home, str(self.empty))
        self.assertEqual((config, error.getvalue()), ({"claude_path": str(self.binary)}, ""))
        # Only for the bare name: a path config.json names is the one used, there or not.
        with self.assertRaises(ValueError):
            backends.command_prefix({"claude_path": str(self.empty / "claude")}, "claude")
        # Never from inside a group's folders (backends.command_prefix refuses them, the fallbacks too).
        with self.assertRaises(ValueError):
            backends.command_prefix({"repos": [{"path": str(self.home)}]}, "claude")

    def test_every_system_has_its_places_and_an_unset_variable_gives_none(self):
        for system in ("win32", "darwin", "linux"):
            for backend in ("claude", "agy"):
                with self.subTest(system=system, backend=backend):
                    self.assertTrue(tools.CLI_FALLBACKS[backend][system])
        with patch.object(sys, "platform", "win32"):
            with patch.dict(os.environ, LOCALAPPDATA=str(self.home)):
                self.assertEqual(tools.cli_fallbacks("agy"), (self.home / "agy/bin/agy.exe",))
            with patch.dict(os.environ, clear=True):
                self.assertEqual(tools.cli_fallbacks("agy"), ())
        with patch.object(sys, "platform", "darwin"):
            self.assertEqual(tools.cli_fallbacks("agy"),
                             (self.home / ".local/bin/agy", Path("/Applications/Gemini.app/Contents/Helpers/agy")))
            self.assertEqual(install_snapshot._mac_claude(), "~/.local/bin/claude")
        self.assertEqual(tools.cli_fallbacks("codex"), ())   # npm's (backends._npm_prefix)

    def test_the_table_is_written_once(self):
        # Where a tool's installer puts it is said in swall/tools.py only: not again in the installer or backends.
        files = [ROOT / "install_snapshot.py", ROOT / "main.py", *(ROOT / "swall").rglob("*.py")]
        sources = {str(f.relative_to(ROOT)): f.read_text("utf-8") for f in files if f.name != "tools.py"}
        self.assertGreater(len(sources), 50)
        self.assertEqual(sources_with_fallbacks(sources), [])

    def test_positive_control_a_second_table_is_found(self):
        source = 'fallback = Path.home() / ".local/bin/claude"\nGEMINI = Path("/Applications/Gemini.app/x/agy")\n'
        self.assertEqual(sources_with_fallbacks({"x.py": source}), [("x.py", ".local/bin"), ("x.py", "Gemini.app")])


def sources_with_fallbacks(sources):
    return [(name, word) for name, source in sources.items() for word in (".local/bin", "Gemini.app", "agy/bin")
            if word in source]


class DetectTests(unittest.TestCase):
    def test_detect_lists_six_tools_and_keeps_what_it_found_for_a_minute(self):
        config = {}
        with patch.object(tools, "app_installed", side_effect=lambda backend: backend == "codex") as apps, \
                patch.object(backends, "command_prefix", side_effect=ValueError("找不到")):
            found = tools.detect(config)
            self.assertEqual([(t.id, t.kind, t.installed) for t in found],
                             [("claude", "app", False), ("codex", "app", True), ("agy", "app", False),
                              ("claude", "cli", False), ("codex", "cli", False), ("agy", "cli", False)])
            self.assertEqual([t.folder_param for t in found], ["unverified", "yes", "no", "yes", "yes", "yes"])
            self.assertIs(tools.detect(config), found)
            self.assertEqual(apps.call_count, 3)
            self.assertEqual(handoff.available_targets(config, fresh=False), ["codex"])
            self.assertEqual(apps.call_count, 3)
            tools.detect(config, fresh=True)
            self.assertEqual(apps.call_count, 6)
            tools.detect({})   # another config.json: looked at on its own
            self.assertEqual(apps.call_count, 9)
            with patch.object(tools, "CACHE_SECONDS", -1):
                tools.detect(config)
            self.assertEqual(apps.call_count, 12)
            self.assertEqual(handoff.available_targets(config), ["codex"])   # fresh unless asked otherwise
            self.assertEqual(apps.call_count, 15)

    def test_the_ids_are_the_backends(self):
        self.assertEqual(tools.IDS, tuple(backends.LABELS))
        self.assertEqual(tools.IDS, tuple(handoff.CLI_LABELS))
        self.assertEqual(set(tools.APP_FOLDER), set(tools.IDS))
        self.assertEqual(set(tools.MAC_APPS), set(tools.IDS))
        self.assertIs(handoff.URL_SCHEMES, tools.URL_SCHEMES)
        self.assertIs(handoff.APP_FOLDER, tools.APP_FOLDER)

    def test_a_probe_asks_version_and_sign_in_and_says_none_for_what_it_cannot_ask(self):
        answers = {("--version",): (0, b"claude 2.1.3"), ("auth", "status", "--json"): (0, b'{"loggedIn": false}'),
                   ("login", "status"): (1, b"")}

        def run(argv, **kwargs):
            code, out = answers.get(tuple(argv[1:]), (2, b""))
            return subprocess.CompletedProcess(argv, code, out)
        with patch.object(tools.subprocess, "run", side_effect=run):
            self.assertEqual(tools.probe("claude", ["claude"]), ("2.1.3", False))
            self.assertEqual(tools.probe("codex", ["codex"]), ("2.1.3", False))
            self.assertEqual(tools.probe("agy", ["agy"]), ("2.1.3", None))
            with patch.object(backends, "command_prefix", return_value=["agy"]):
                row = setupapi.cli_status({}, "agy")
            self.assertEqual((row["installed"], row["version"], row["logged_in"]), (True, "2.1.3", None))
        with patch.object(tools.subprocess, "run", side_effect=OSError("gone")):
            self.assertEqual(tools.probe("claude", ["claude"]), (None, None))


if __name__ == "__main__":
    unittest.main()
