"""Windows upgrade simulations. Redirect every external integration to fixtures."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from swall import credstore, ghauth, hooks, migration_portable as migration, registration, runtime, startup, updates  # noqa: F401 (hooks: loaded before sys.modules is patched)
from swall import remove_portable as replace

# A group with a working folder, as config.json has it (the hooks step finds its group by github).
GROUP = dict(path="swall/project", github="example/group", me="Alice")


@unittest.skipUnless(sys.platform == "win32", "Windows migration")
class UpgradeTests(unittest.TestCase):
    def setUp(self):
        runtime.host()   # what it finds is kept: not first asked while a test has ctypes.windll replaced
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

    def test_moved_folder_takes_the_apps_entry_along(self):
        # r-install M2: moved after the entry was written (README lets one move the folder), the entry follows at
        # the next start; one for another installation still there is left alone.
        self.values.clear()
        self.values.update(InstallLocation=str(self.home / "moved from"), DisplayVersion="0.1.0")
        (self.root / "swall/VERSION").write_text("1.2.3")
        result = migration.upgrade(self.root)
        self.assertNotIn("apps", result["pending"])
        self.assertEqual((self.values["InstallLocation"], self.values["DisplayVersion"]), (str(self.root), "1.2.3"))
        other = self.home / "other"
        for name in ("installed_commit.txt", "main.py"):
            (other / name).parent.mkdir(exist_ok=True)
            (other / name).touch()
        self.values.update(InstallLocation=str(other), DisplayVersion="0.9.0")
        self.assertIsNone(migration.upgrade(self.root))
        self.assertEqual((self.values["InstallLocation"], self.values["DisplayVersion"]), (str(other), "0.9.0"))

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

    def test_both_brands_move_once_and_leave_nothing_behind(self):
        # r-install S4: with the newer and the older brand's key both there, the newer moves and the older goes;
        # a key saved locally since is the one in use, and the Credential Manager's copy goes.
        provider = credstore.PROVIDERS[0]
        newer, older = (credstore._target(provider, brand, root=self.root) for brand in (credstore._BRAND,
                                                                                           credstore._LEGACY))
        source = {newer: b"new", older: b"old"}
        self.native.side_effect = lambda action, name, blob: source.pop(name) if action == "delete" else source.get(name)
        self.assertFalse(migration.upgrade(self.root)["pending"])
        self.assertEqual(source, {})
        self.assertEqual(credstore._local_access(provider, "load", root=self.root), b"new")
        source.update({older: b"older still"})
        migration.credentials(self.root)
        self.assertEqual(source, {})
        self.assertEqual(credstore._local_access(provider, "load", root=self.root), b"new")

    def test_only_login_retries(self):
        self.login.side_effect = ValueError("sensitive output")
        self.assertEqual(migration.upgrade(self.root)["pending"], ["github"])
        self.assertNotIn(b"sensitive output", migration._report(self.root).read_bytes())
        self.login.side_effect = None
        self.assertIsNone(migration.upgrade(self.root))
        self.assertEqual(self.login.call_count, 2)
        self.change.assert_called_once()

    def test_preserve_foreign_block_and_custom_hook(self):
        import install_snapshot as installer
        from swall import hooks
        old = self.root / "venv/Scripts/python.exe"
        current = self.root / "runtime/cpython/python.exe"

        def block(root):
            # A section as the older version wrote it, its commands with the venv's Python of the installation at root.
            text = hooks.render({}, "en")
            python, script = re.search(r"& '([^']+)' -I '([^']+)' ", text).groups()
            return "user\n" + text.replace(script, str(root / "main.py")).replace(python, str(root / "venv/Scripts/python.exe"))

        targets = hooks.targets()
        for path in targets.values():
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(block(self.root).encode())
        # The section of another installation, still there, is left alone.
        (self.root / "config.json").write_text(json.dumps({"repos": [GROUP]}))   # something to say
        elsewhere = self.home / "Other Install"
        elsewhere.mkdir()
        (elsewhere / "main.py").touch()
        foreign = targets["Codex CLI"]
        other = block(elsewhere)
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
        # The older version's own sections are written again to run the bundled Python, the user's own text stays,
        # and its records are folded into this one's.
        for tool in ("Claude Code", "Antigravity"):
            text = targets[tool].read_bytes().decode()
            self.assertTrue(text.startswith("user\n" + hooks.BEGIN), text)
            self.assertEqual(text.count(hooks.BEGIN), 1)
            self.assertNotIn(str(old), text)
        self.assertFalse((self.root / "data/global_rules.json").exists())
        entries = json.loads(settings.read_bytes())["hooks"]["SessionStart"][0]["hooks"]
        self.assertEqual(entries[0]["command"], installer.hook_command(self.root, self.home))
        # r-install S5: the one the user added a command to keeps it and runs the bundled Python, as the venv goes.
        self.assertEqual(entries[1]["command"], installer.hook_command(self.root, self.home) + " && custom")
        self.assertFalse((self.root / "venv").exists())

    def test_user_extended_hook_in_a_working_folder_follows_the_bundled_python(self):
        # r-install S5: sync leaves a hook the user added commands to (theirs); migrating rewrites only its
        # interpreter, so it still runs once the venv is deleted, and the summary is right to say done.
        import install_snapshot as installer
        work = self.home / "work"
        old = self.root / "venv/Scripts/python.exe"
        current = self.root / "runtime/cpython/python.exe"
        cmd = installer.hook_command(self.root, work).replace(current.as_posix(), old.as_posix())
        settings = work / ".claude/settings.local.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [{"command": cmd + " && echo mine"}]}]}}))
        (self.root / "config.json").write_text(json.dumps({"repos": [dict(GROUP, workdir=str(work))]}))
        result = migration.upgrade(self.root)
        self.assertEqual(result["results"].get("files"), True, result)
        commands = [e["command"] for g in json.loads(settings.read_bytes())["hooks"]["SessionStart"] for e in g["hooks"]]
        self.assertIn(installer.hook_command(self.root, work) + " && echo mine", commands)
        self.assertFalse(any(old.as_posix().casefold() in c.casefold() for c in commands))
        self.assertFalse((self.root / "venv").exists())

    def test_user_command_naming_the_old_python_keeps_it(self):
        # Something of the user's own that names the old Python by itself (not a hook of this installation's):
        # the venv stays, and the summary says the cleanup is still to do, until they change it.
        old = self.root / "venv/Scripts/python.exe"
        work = self.home / "work"
        settings = work / ".claude/settings.local.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"command": f'"{old}" mine.py'}]}]}}))
        (self.root / "config.json").write_text(json.dumps({"repos": [dict(GROUP, workdir=str(work))]}))
        result = migration.upgrade(self.root)
        self.assertEqual(result["pending"], ["files", "hooks"], result)
        self.assertEqual(result["old_python"], [str(settings)])   # for the summary to name
        self.assertTrue(old.exists())
        # That mention was all that held it: changed by the user, the next start finishes the cleanup.
        settings.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"command": "mine.py"}]}]}}))
        migration.upgrade(self.root)
        report = json.loads(migration._report(self.root).read_text("utf-8"))
        self.assertEqual((report["pending"], report["results"]["hooks"], report["results"]["files"]), ([], True, True))
        self.assertNotIn("old_python", report)
        self.assertFalse(old.exists())

    def test_user_command_naming_the_old_python_in_a_non_ascii_folder_keeps_it(self):
        # Settings hold other characters as they are (Claude Code and Dot Bridge write them so), not escaped: an
        # install folder named in Chinese or Japanese (a user name often is) is told in them all the same.
        self.root = self.root.rename(self.home / "張三 ドット")
        old = self.root / "venv/Scripts/python.exe"
        work = self.home / "work"
        settings = work / ".claude/settings.local.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"command": f'"{old}" mine.py'}]}]}},
                                       ensure_ascii=False), "utf-8")
        (self.root / "config.json").write_text(json.dumps({"repos": [dict(GROUP, workdir=str(work))]}))
        result = migration.upgrade(self.root)
        self.assertEqual(result["pending"], ["files", "hooks"], result)
        self.assertTrue(old.exists())

    def recorded(self, folder):
        """folder as a group's working folder this installation wrote its hook into (the hooks registry), the group
        since left: no longer in config.json."""
        (self.root / "data/hook_folders.json").write_text(json.dumps({"folders": [dict(
            folder=str(folder), group="example/left", roots=[str(self.root)], exclude=None, lines=[], needs=[],
            on=True, merged=True)], "globals": []}))

    def extended(self, folder):
        """In folder's settings, this installation's hook as the venv install wrote it, with a command of the user's
        added. Returns the settings and the command it must have once moved to the bundled Python."""
        import install_snapshot as installer
        old = self.root / "venv/Scripts/python.exe"
        current = self.root / "runtime/cpython/python.exe"
        settings = folder / ".claude/settings.local.json"
        settings.parent.mkdir(parents=True)
        command = installer.hook_command(self.root, folder)
        settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [
            {"command": command.replace(current.as_posix(), old.as_posix()) + " && echo mine"}]}]}}))
        return settings, command + " && echo mine"

    @staticmethod
    def commands(settings):
        return [e["command"] for g in json.loads(settings.read_bytes())["hooks"]["SessionStart"] for e in g["hooks"]]

    def test_user_extended_hook_in_a_folder_no_longer_linked_follows_the_bundled_python(self):
        # A working folder recorded but no longer linked (its group was left): the hook the user added commands to
        # stays there as theirs, and runs the bundled Python too once the venv is deleted.
        settings, expected = self.extended(self.home / "left")
        self.recorded(self.home / "left")
        result = migration.upgrade(self.root)
        self.assertEqual(result["results"].get("files"), True, result)
        self.assertEqual(self.commands(settings), [expected])
        self.assertFalse((self.root / "venv").exists())

    def test_every_folder_written_and_the_summary_names_what_keeps_the_old_python(self):
        # One folder's settings still naming the old Python (the user's own command) neither stops the others being
        # written, nor goes unsaid: the summary names the file, for the user to change it.
        old = self.root / "venv/Scripts/python.exe"
        mine = self.home / "work"
        own = mine / ".claude/settings.local.json"
        own.parent.mkdir(parents=True)
        own.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"command": f'"{old}" mine.py'}]}]}}))
        (self.root / "config.json").write_text(json.dumps({"repos": [dict(GROUP, workdir=str(mine))]}))
        settings, expected = self.extended(self.home / "left")
        self.recorded(self.home / "left")
        with patch.object(migration.ctypes, "windll") as native:
            migration.first_start(self.root)
        self.assertEqual(self.commands(settings), [expected])
        self.assertTrue(old.exists())
        text = native.user32.MessageBoxW.call_args.args[1]
        lang = migration.i18n.current(self.root / "data")
        self.assertIn(migration.i18n.t("upgrade_old_python", lang, paths=str(own)), text)
        self.assertNotIn(str(settings), text)

    def test_old_private_python_goes_with_the_venv(self):
        # r-install S6: the older installer's private Python (runtime\cpython-<version>+<build>-...) the venv ran
        # on goes too, when its receipt still names its executables; anything else in runtime\ stays.
        import hashlib
        folders = {}
        for name, intact in (("cpython-3.13.18+20261210-x86_64-pc-windows-msvc", True),
                             ("cpython-3.13.9+20261001-x86_64-pc-windows-msvc", False)):
            folder = folders[name] = self.root / "runtime" / name
            (folder / "Lib").mkdir(parents=True)
            (folder / "Lib/os.py").write_bytes(b"stdlib")
            hashes = ["0" * 64]
            for exe in ("python.exe", "pythonw.exe"):
                (folder / exe).write_bytes(name.encode() + exe.encode())
                hashes.append(hashlib.sha256(name.encode() + exe.encode()).hexdigest().upper())
            if not intact:
                (folder / "python.exe").write_bytes(b"changed since")
            (folder / ".pbs-sha256").write_text("\n".join(hashes))
        self.assertFalse(migration.upgrade(self.root)["pending"])
        self.assertEqual({name: folder.exists() for name, folder in folders.items()},
                         {"cpython-3.13.18+20261210-x86_64-pc-windows-msvc": False,
                          "cpython-3.13.9+20261001-x86_64-pc-windows-msvc": True})
        self.assertTrue((self.root / "runtime/keep").exists())
        self.assertTrue((self.root / "runtime/cpython/python.exe").exists())

    def test_old_private_python_deleted_half_way_is_finished_next_time(self):
        # A file in use stops the deletion: what tells the folder as the older installer's goes last, so the next
        # start still finds it (by the executable left) and finishes; nothing of it is left for good.
        import hashlib
        folder = self.root / "runtime/cpython-3.13.18+20261210-x86_64-pc-windows-msvc"
        (folder / "Lib").mkdir(parents=True)
        (folder / "Lib/os.py").write_bytes(b"stdlib")
        (folder / "python313.dll").write_bytes(b"library")
        hashes = ["0" * 64]
        for exe in ("python.exe", "pythonw.exe"):
            (folder / exe).write_bytes(exe.encode())
            hashes.append(hashlib.sha256(exe.encode()).hexdigest())
        (folder / ".pbs-sha256").write_text("\n".join(hashes))
        unlink = Path.unlink

        def in_use(path, *args, **kwargs):
            if path.name == "pythonw.exe" and path.parent == folder:
                raise PermissionError("in use")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", in_use):
            self.assertIn("files", migration.upgrade(self.root)["pending"])
        self.assertEqual(sorted(p.name for p in folder.iterdir()), [".pbs-sha256", "pythonw.exe"])
        self.assertEqual(migration._old_pythons(self.root), [folder])
        migration.upgrade(self.root)
        self.assertFalse(folder.exists())
        self.assertEqual(json.loads(migration._report(self.root).read_text("utf-8"))["pending"], [])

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
