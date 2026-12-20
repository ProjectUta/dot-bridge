"""Windows upgrade simulations. Redirect every external integration to fixtures."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from swall import credstore, ghauth, migration_portable as migration, registration, startup, updates
from swall import remove_portable as replace


@unittest.skipUnless(sys.platform == "win32", "Windows migration")
class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.home / "Example Install"
        self.enterContext(patch.dict(migration.os.environ, {key: str(self.home) for key in
                          ("HOME", "USERPROFILE", "CODEX_HOME", "CLAUDE_CONFIG_DIR", "APPDATA", "LOCALAPPDATA")}))
        self.registry = MagicMock()
        self.enterContext(patch.dict(sys.modules, winreg=self.registry))
        self.values = {"DotBridgeRoot": str(self.root)}
        self.registry.QueryValueEx.side_effect = lambda key, name: (self.values.get(name, ""), 1)
        self.registry.SetValueEx.side_effect = lambda key, name, flags, kind, value: self.values.update({name: value})
        self.registry.DeleteValue.side_effect = lambda key, name: self.values.pop(name, None)
        self.run_shell = startup.powershell
        self.shell = self.enterContext(patch.object(startup, "powershell"))
        self.enterContext(patch.object(startup, "special", side_effect=lambda kind: self.home / str(kind)))
        self.native = self.enterContext(patch.object(credstore, "_windows", return_value=None))
        self.enterContext(patch.object(credstore, "_dpapi", side_effect=lambda data, encrypt: data))
        self.import_login = ghauth.import_windows_login
        self.login = self.enterContext(patch.object(ghauth, "import_windows_login"))
        self.change = self.enterContext(patch.object(startup, "change"))
        self.files = ["main.py", "Dot Bridge.exe", "Uninstall.exe", "installed_commit.txt", "install_snapshot.py", "runtime/portable.json", "runtime/cpython/pythonw.exe",
                      "runtime/cpython/python.exe", "swall/VERSION"]
        self.old = ["runtime/webview2/old.exe", "data/setup-webview/profile", "venv/Scripts/python.exe", ".safety-wall-install", "__pycache__/old.pyc",
                    "swall/retired.py", "tests/nested/test.py", "install_mac.sh"]
        self.user = ["data/mine", "cache/mine", "tmp/mine", "runtime/keep", "user.txt",
                     "workspace/file.py", "swall/project/mine"]
        for name in self.files + self.old + self.user:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        (self.root / replace.RECEIPT).write_text(json.dumps(dict.fromkeys(self.files, "hash")))
        (self.root / "config.json").write_text('{"repos":[{"path":"swall/project"}]}')

    def check_scan(self):
        from swall.scan import scan
        from swall.state import Store
        config = dict(repos=[], ai_backend="none", max_analyses_per_scan=0)
        with patch.object(updates, "check"):
            self.assertEqual(scan(config, Store(self.root / "data"), launch=Mock(), gh_runner=Mock()), [])

    def test_old_portable_code_only_receipt(self):
        (self.root / ".safety-wall-install").unlink()
        (self.root / "venv/python.exe").touch()
        (self.root / "data/portable-upgrade.json").write_text('{"finished":true,"version":"test.6"}')
        codes = [n for n in self.files if not n.startswith("runtime/")]
        (self.root / replace.RECEIPT).write_text(json.dumps(dict.fromkeys(codes, "hash")))
        report = migration.upgrade(self.root)
        self.assertFalse(report["pending"], report)
        for folder in ("runtime/webview2", "venv", "data/setup-webview"):
            self.assertFalse((self.root / folder).exists())
        self.check_scan()

    def test_auto_cleanup_and_one_time_result(self):
        (self.root / "runtime/webview2/old.exe").unlink()
        (self.root / "runtime/webview2").rmdir()
        (self.root / "installed_commit.txt").write_text("0.10.2")
        self.addCleanup(self.check_scan)
        folder = self.home / "ProjectUta" / "DotBridge" / "Uninstall"
        folder.mkdir(parents=True)
        (folder / "unins000.exe").touch()
        (folder / "unins000.dat").touch()
        self.values["UninstallString"] = str(folder / "unins000.exe")
        (self.root / "data/settings.json").write_text('{"tray_enabled":false}')
        report = migration.upgrade(self.root)
        self.assertFalse(report["pending"], report)
        self.assertIsNone(migration.upgrade(self.root))
        self.shell.assert_called_once_with(migration._WINDOWS, DB_ROOT=self.root)
        self.login.assert_called_once()
        self.change.assert_called_once_with(self.root, False)
        self.assertFalse(folder.exists())
        self.assertNotIn("DotBridgeRoot", self.values)
        self.assertEqual(self.values["UninstallString"], f'"{self.root / "Uninstall.exe"}"')
        for name in self.old:
            self.assertFalse((self.root / name).exists(), name)
        for name in self.files + self.user:
            self.assertTrue((self.root / name).exists(), name)

    def test_preserved_uninstall_command_and_once_only_summary(self):
        folder = self.home / "ProjectUta" / "DotBridge" / "Uninstall"
        folder.mkdir(parents=True)
        (folder / "unins001.exe").touch()
        (self.root / ".legacy-uninstaller").write_text("unins001.exe")
        self.values.clear()
        with patch.object(migration.ctypes, "windll") as native:
            migration.first_start(self.root)
            migration.first_start(self.root)
            native.user32.MessageBoxW.assert_called_once()
        self.assertFalse(folder.exists())
        self.assertEqual(self.values["InstallLocation"], str(self.root))
        self.change.assert_called_once_with(self.root, True)

    def test_registration_undo_and_foreign_files(self):
        folder = self.home / "ProjectUta" / "DotBridge" / "Uninstall"
        folder.mkdir(parents=True)
        (folder / "unins000.exe").touch()
        (folder / "keep").touch()
        self.values.update(UninstallString=str(folder / "unins000.exe"), InstallLocation=str(self.home))
        with self.assertRaises(ValueError):
            registration.register(self.root)
        self.values["InstallLocation"] = str(self.root)
        registration.register(self.root)
        self.assertTrue((folder / "unins000.exe").exists())
        (self.root / "swall/VERSION").write_text("1.2.3")
        restore = registration.update_version(self.root)
        self.assertEqual(self.values["DisplayVersion"], "1.2.3")
        restore()
        self.assertEqual(self.values["DisplayVersion"], "")

    def test_verified_credential_only_and_retry(self):
        key = credstore._target(credstore.PROVIDERS[0], root=self.root)
        source = {key: b"fixture"}
        def native(action, name, blob):
            if action == "delete":
                return source.pop(name)
            return source.get(name)
        self.native.side_effect = native
        with patch.object(credstore, "_read", return_value=b"different"):
            self.assertEqual(migration.upgrade(self.root)["pending"], ["keys"])
        self.assertIn(key, source)
        self.assertIsNone(migration.upgrade(self.root))
        self.assertFalse(source)
        self.login.assert_called_once()
        self.assertEqual(credstore._local_access(credstore.PROVIDERS[0], "load", root=self.root), b"fixture")

    def test_only_login_retries(self):
        self.login.side_effect = ValueError("sensitive output")
        self.assertEqual(migration.upgrade(self.root)["pending"], ["github"])
        self.assertNotIn(b"sensitive output", (self.root / migration._REPORT).read_bytes())
        self.login.side_effect = None
        self.assertIsNone(migration.upgrade(self.root))
        self.assertEqual(self.login.call_count, 2)
        self.change.assert_called_once()

    def test_preserve_foreign_block_and_custom_hook(self):
        import install_snapshot as installer
        from swall import hooks
        old = self.root / "venv/Scripts/python.exe"
        current = self.root / "runtime/cpython/python.exe"
        block = "user\n" + hooks.BEGIN + "\n& '" + str(old) + "' -I 'main.py'\n" + hooks.END + "\n"
        targets = hooks.targets()
        for path in targets.values():
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(block.encode())
        # Another installation's section (not in this one's records) is left alone.
        foreign = targets["Codex CLI"]
        other = block.replace(str(self.root), str(self.home))
        foreign.write_bytes(other.encode())
        # The sections an older version of this installation wrote, as it recorded them.
        (self.root / "data/global_rules.json").write_text(json.dumps(
            {str(path): {"created": False, "separator": ""} for tool, path in targets.items() if tool != "Codex CLI"}))
        cmd = installer.hook_command(self.root, self.home).replace(current.as_posix(), old.as_posix())
        settings = self.home / "settings.json"
        settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [
            {"command": cmd}, {"command": cmd + " && custom"}]}]}}))
        result = migration.upgrade(self.root)
        self.assertFalse(result["pending"], result)
        self.assertEqual(foreign.read_bytes(), other.encode())
        # The global files are written only once the user turns them on in this version: the older version's
        # sections come out, the user's own text stays, and its records are folded into this one's.
        for tool in ("Claude Code", "Antigravity"):
            self.assertEqual(targets[tool].read_bytes(), b"user\n")
        self.assertFalse((self.root / "data/global_rules.json").exists())
        entries = json.loads(settings.read_bytes())["hooks"]["SessionStart"][0]["hooks"]
        self.assertEqual(entries[0]["command"], installer.hook_command(self.root, self.home))
        self.assertEqual(entries[1]["command"], cmd + " && custom")

    def test_bad_manifest_and_in_use_interpreter_block_cleanup(self):
        with patch.object(migration.sys, "executable", str(self.root / "venv/Scripts/python.exe")):
            self.assertIn("files", migration.upgrade(self.root)["pending"])
        (self.root / replace.RECEIPT).write_text("{}")
        with self.assertRaises(ValueError):
            migration.prune(self.root)
        self.assertTrue((self.root / "venv/Scripts/python.exe").exists())

    def test_shell_ownership_and_action_filter_with_task_and_registry_doubles(self):
        script = r"""
function Test-Path($LiteralPath) { return $true }
function Get-ItemProperty($LiteralPath) {
    return @{InstallDir=$env:EXAMPLE;InstallLocation=$env:OTHER}
}
function Get-ScheduledTask($TaskName, $TaskPath) {
    $owner = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $action = @{WorkingDirectory=$env:EXAMPLE; Execute="$env:EXAMPLE\venv\Scripts\pythonw.exe";
                Arguments=('-I "{0}\main.py" scan' -f $env:EXAMPLE)}
    return @{Principal=@{UserId=$owner};Actions=@($action)}
}
function Unregister-ScheduledTask($TaskName,$TaskPath,[switch]$Confirm) { "mock $TaskName" }
function Remove-Item($LiteralPath,[switch]$Force,[switch]$Confirm) { "mock $LiteralPath" }
""" + migration._WINDOWS.replace("HKCU:", "fixture:")
        output = self.run_shell(script, EXAMPLE=self.root, OTHER=self.home, DB_ROOT=self.root)
        self.assertIn("mock GroupchatSafetyWall", output)
        self.assertNotIn("mock GroupchatSafetyWall-Tray", output)
        self.assertIn("mock fixture:", output)
        self.assertFalse(self.run_shell(script, EXAMPLE=self.root, OTHER=self.home, DB_ROOT=self.home))

    def test_import_uses_stdin_and_removes_gh_output(self):
        from swall.toolrun import Tools
        hosts = self.root / "data/gh/hosts.yml"
        def run(command, **kwargs):
            self.assertNotIn("example_value", str(command) + str(kwargs["env"]))
            if "--with-token" in command:
                self.assertEqual(kwargs["input"], b"example_value\n")
                hosts.write_bytes(b"github.com:\n    oauth_token: example_value\n")
            return Mock(returncode=0, stdout=b"example_value\n")
        with (patch.object(Tools, "environment", return_value={}),
              patch.object(Tools, "path", return_value="fixture"),
              patch.object(ghauth.subprocess, "run", side_effect=run)):
            self.import_login(self.root)
        self.assertFalse(hosts.exists())
        self.assertEqual(credstore._local_access("github", "load", root=self.root), b"example_value")

    def test_shortcut_targets(self):
        desktop = self.home / "16/Dot Bridge.lnk"
        foreign = self.home / "2/Dot Bridge.lnk"
        for path in (desktop, foreign):
            path.parent.mkdir()
            path.touch()
        old = self.root / "venv/Scripts/pythonw.exe"
        cmd = f'-I "{self.root / "main.py"}" open'
        with patch.object(startup, "link", side_effect=[(old, cmd + " extra"), (old, cmd),
                                                        (self.root / "Dot Bridge.exe", "")]):
            migration.shortcuts(self.root, False)
        self.shell.assert_called_once()
        self.assertEqual(self.shell.call_args.kwargs["DB_LINK"], desktop)
        self.change.assert_called_once_with(self.root, False)
