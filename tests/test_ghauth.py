"""Portable login with a fake gh device flow and a reversible test double for DPAPI."""
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

from swall import credstore, device_cloud, ghauth, portable, runtime, send, toolrun


@unittest.skipUnless(os.name == "nt", "Windows runtime")
class PortableAuthTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "runtime").mkdir()
        (self.root / "runtime/portable.json").write_bytes(b"{}")
        self.folder = self.root / "data/gh"
        self.folder.mkdir(parents=True)
        self.hosts = self.folder / "hosts.yml"
        for name in ("git", "gh"):
            pin = runtime.package(name)
            folder = self.root / "runtime" / (name + "-" + pin["version"])
            path = folder / ("cmd/git.exe" if name == "git" else "bin/gh.exe")
            path.parent.mkdir(parents=True)
            path.touch()
            (folder / ".dotbridge-sha256").write_text(pin["sha256"], "ascii")
        self.tools = toolrun.Tools({"git_path": "bad", "gh_path": "bad"}, root=self.root)
        for mocked in (patch.object(credstore, "_dpapi", side_effect=lambda value, encrypt: value[::-1]),
                       patch.object(credstore, "ROOT", self.root), patch.object(portable, "ROOT", self.root)):
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_private_environment(self):
        with patch.dict(os.environ, GH_TOKEN="foreign", GIT_CONFIG_COUNT="9", GITHUB_TOKEN="foreign"):
            env = self.tools.environment()
        self.assertEqual(env["GH_CONFIG_DIR"], str(self.folder))
        self.assertEqual(env["GIT_CONFIG_VALUE_0"], "")
        self.assertEqual(env["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertNotIn("GH_TOKEN", env)
        self.assertNotIn("GITHUB_TOKEN", env)
        for name in ("git", "gh"):
            self.assertTrue(Path(self.tools.path(name)).is_relative_to(self.root / "runtime"))
        Path(self.tools.path("gh")).unlink()
        with self.assertRaises(runtime.SetupError):
            toolrun.Tools(root=self.root).path("gh")

    def test_separate_credentials_and_binding(self):
        key = "fixture-only"
        credstore.save("api-openai", key)
        self.assertNotIn(key.encode(), (self.root / "data/api-openai.enc").read_bytes())
        self.assertEqual(credstore._load("api-openai"), key)
        with self.assertRaises(ValueError):
            credstore._load("api-openai", "https://example.invalid")
        (self.root / "data/github.enc").write_bytes((self.root / "data/api-openai.enc").read_bytes())
        with self.assertRaises(credstore.Unreadable):
            credstore._access("github", "load")
        credstore.delete("api-openai")
        self.assertIsNone(credstore.load("api-openai"))

    def test_device_login_isolated_and_sealed(self):
        child = MagicMock()
        child.__enter__.return_value = child
        child.stdout = io.BytesIO(b"! First copy your one-time code: ABCD-1234\n")
        def finish():
            self.hosts.write_bytes(b"github.com:\n    oauth_token: fixture_token\n")
            return 0
        child.wait.side_effect = finish
        response = dict(hosts={"github.com": [dict(login="fixture", active=True, state="success")]})
        report = Mock()
        with (patch.object(toolrun, "_Tree", return_value=child) as launch,
              patch.object(ghauth.webbrowser, "open"),
              patch.object(toolrun, "_run_tree", return_value=subprocess.CompletedProcess([], 0, json.dumps(response).encode(), b"")) as check):
            result = ghauth.login(self.tools, report)
        self.assertIn("--insecure-storage", launch.call_args.args[0])
        self.assertEqual(check.call_args.kwargs["env"]["GH_TOKEN"], "fixture_token")
        self.assertNotIn("fixture_token", str(report.mock_calls))
        self.assertTrue(result["logged_in"])
        self.assertFalse(result["plaintext"])
        self.assertFalse(self.hosts.exists())
        self.assertNotIn(b"fixture_token", (self.root / "data/github.enc").read_bytes())
        env = self.tools.environment()
        helper = self.tools.credentials("https://github.com/example/sample.git", env=env)
        self.assertEqual(env["GH_TOKEN"], "fixture_token")
        self.assertNotIn("fixture_token", str(helper))

    def test_device_files_get_the_token_itself(self):
        """In a portable install gh auth token says [redacted]; that was sent to GitHub, and no file went through."""
        tools = self.tools
        said = toolrun.subprocess.CompletedProcess([], 0, b"fixture_token\n", b"")
        with patch.object(send, "Tools", return_value=tools), patch.object(tools, "path", return_value="gh"), \
                patch.object(credstore, "_access", return_value=b"fixture_token"), \
                patch.object(toolrun, "_run_tree", return_value=said):
            exe, gh = send.gh_command({}, None, timeout=5)
            self.assertEqual(gh([exe, "auth", "token"]), b"[redacted]\n")
            self.assertEqual(send.github_token({}), "fixture_token")
            cloud = device_cloud.Cloud({}, dict(key="sample/devices"))
            with patch.object(cloud.opener, "open") as get:
                cloud.request("/assets/9", binary=True)
            self.assertEqual(get.call_args.args[0].get_header("Authorization"), "Bearer fixture_token")

    def test_failure_drops_stale_and_partial_output(self):
        self.hosts.write_bytes(b"stale")
        with ghauth._capture_login(self.tools, ghauth.SignIn()):
            self.assertFalse(self.hosts.exists())
            self.hosts.write_bytes(b"    oauth_token: partial\n")
        self.assertFalse(self.hosts.exists())
        self.assertFalse(ghauth.status(self.tools)["logged_in"])
