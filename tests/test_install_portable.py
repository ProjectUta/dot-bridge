"""Portable lifecycle tests never access native integration locations."""
import hashlib
import os
import json
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import MagicMock, patch

from swall import locations, maintenance, portable, remove_portable as replace
from swall import startup
from swall import evergreen, registration, state


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "install"
        self.data = self.root / "data"
        self.data.mkdir(parents=True)
        self.files = {"main.py": b"old", "Dot Bridge.exe": b"x", "Uninstall.exe": b"x",
                      "runtime/cpython/pythonw.exe": b"x", "runtime/portable.json": b"{}", "swall/VERSION": b"1.0.0"}
        self.receipt(self.files)
        for name, content in self.files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        (self.root / "config.json").write_text('{"repos":[]}', "utf8")

    @staticmethod
    def receipt(files):
        files.pop(replace.RECEIPT, None)
        files[replace.RECEIPT] = json.dumps({k: hashlib.sha256(v).hexdigest() for k, v in files.items()}).encode()
        return {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}

    def test_uninstall(self):
        for name in ("文件", "项目", "workspace/.git", "tools"):
            (self.root / name).mkdir(parents=True)
        with (patch.object(maintenance, "stop") as stop, patch.object(maintenance, "clean_rules") as rules,
              patch.object(maintenance, "clean_entries") as links, patch.object(maintenance, "worker") as worker):
            maintenance.execute(self.root, "en", False)
            stop.assert_not_called()
            maintenance.execute(self.root, "en", False, confirmed=True)
            stop.assert_called_once()
            rules.assert_called_once()
            links.assert_called_once()
            names = worker.call_args.kwargs["names"]
            self.assertEqual(replace.remove(self.root, names), [])
            self.assertEqual({p.name for p in self.root.iterdir()}, {"文件", "项目", "workspace"})

    def test_nested_clone_requires_opt_in_and_keeps_sibling(self):
        (self.root / "work/clone").mkdir(parents=True)
        other = self.root / "work/notes"
        other.touch()
        (self.root / "config.json").write_text('{"repos":[{"path":"./work/clone"}]}', "utf8")
        with (patch.object(maintenance, "stop"), patch.object(maintenance, "clean_rules"),
              patch.object(maintenance, "clean_entries"), patch.object(maintenance, "worker") as worker):
            maintenance.execute(self.root, "en", True, confirmed=True)
            self.assertEqual(replace.remove(self.root, worker.call_args.kwargs["names"]), [])
            self.assertFalse((self.root / "work/clone").exists())
            self.assertTrue(other.exists())

    def test_uninstall_failure_retains_receipts(self):
        with (patch.object(maintenance, "stop"), patch.object(maintenance, "clean_rules", side_effect=OSError("busy")),
              patch.object(maintenance, "clean_entries"), patch.object(maintenance, "worker") as worker):
            self.assertIn("busy", str(maintenance.execute(self.root, "en", True, confirmed=True)))
            worker.assert_not_called()

    def test_autostart(self):
        path = self.base / "Dot Bridge.lnk"
        with (patch.object(startup, "special", return_value=self.base),
              patch.object(startup, "link", return_value=(self.root / "Dot Bridge.exe", "--autostart")) as read,
              patch.object(startup, "powershell", side_effect=lambda *a, **kw: kw["DB_LINK"].touch())):
            startup.change(self.root, True)
            self.assertTrue(path.exists())
            startup.change(self.root, False)
            self.assertFalse(path.exists())
            path.touch()
            read.return_value = (self.base / "other", "")
            with self.assertRaises(ValueError):
                startup.change(self.root, False)
            self.assertTrue(path.exists())


    def test_relocation_and_user_paths(self):
        with patch.dict(os.environ), patch.object(tempfile, "tempdir", tempfile.tempdir):
            portable.initialize(self.root)
            self.assertEqual(os.environ["TMP"], str(self.root / "tmp"))
            self.assertEqual(os.environ["GH_CONFIG_DIR"], str(self.data / "gh"))
            self.assertTrue((self.data / "git-home").is_dir())
            self.assertFalse((self.root / "git-home").exists())
        local = self.data / "work"
        other = self.base / "other"
        with patch.object(portable, "ROOT", self.root):
            state.write_json(self.root / "config.json", dict(repos=[
                dict(path=str(local), workdir=str(other), note=str(local))]))
            self.assertEqual(json.loads((self.root / "config.json").read_bytes())["repos"][0]["path"], "./data/work")
        moved = self.root.rename(self.base / "moved")
        with patch.object(portable, "ROOT", moved):
            row = locations.read_config(moved / "config.json")["repos"][0]
            self.assertEqual(row, dict(path=str(moved / "data/work"), workdir=str(other), note=str(local)))
            with self.assertRaises(ValueError):
                portable.local_path("./../escape", moved, True)

    def test_registration_only_this_installation(self):
        registry = MagicMock()
        with patch.dict(sys.modules, winreg=registry):
            registry.QueryValueEx.return_value = (str(self.base / "other"), 1)
            registration.unregister(self.root)
            registry.DeleteKey.assert_not_called()
            registry.QueryValueEx.return_value = (str(self.root), 1)
            registration.unregister(self.root)
            registry.DeleteKey.assert_called_once_with(registry.HKEY_CURRENT_USER, registration.KEY)

    def test_evergreen_decline_retry_and_signature_gate(self):
        with (patch.object(evergreen, "available", return_value=False),
              patch.object(evergreen, "ctypes") as native, patch.object(evergreen, "progress") as run,
              patch.object(evergreen.i18n, "system_language", return_value="en")):
            native.windll.user32.MessageBoxW.side_effect = [7, 6]
            self.assertFalse(evergreen.ensure(self.root))
            run.assert_not_called()
            self.assertTrue(evergreen.ensure(self.root))
            run.assert_called_once()
        (self.root / "tmp").mkdir()
        with (patch.object(evergreen, "urlopen") as get, patch.object(startup, "powershell", side_effect=OSError) as check,
              patch.object(evergreen.subprocess, "run") as execute):
            get.return_value.__enter__.return_value.read.return_value = b"unsigned"
            with self.assertRaises(OSError):
                evergreen.install(self.root)
            self.assertIn("Microsoft Corporation", check.call_args.args[0])
            self.assertIn("Get-AuthenticodeSignature", check.call_args.args[0])
            execute.assert_not_called()

    def test_link_cleanup_bound_to_launcher(self):
        paths = {n: self.base / str(n) for n in (2, 7, 16)}
        for folder in paths.values():
            folder.mkdir()
            (folder / "Dot Bridge.lnk").touch()
        def target(path):
            if path.parent == paths[16]:
                return self.base / "other.exe", ""
            return self.root / "Dot Bridge.exe", "--autostart" if path.parent == paths[7] else ""
        with patch.object(startup, "special", side_effect=paths.get), patch.object(startup, "link", side_effect=target):
            with self.assertRaises(OSError):
                startup.clean_links(self.root)
            for kind, folder in paths.items():
                self.assertEqual((folder / "Dot Bridge.lnk").exists(), kind == 16)

    def test_only_matching_claude_hook_is_removed(self):
        import install_snapshot
        folder = self.base / "workspace"
        path = folder / ".claude/settings.local.json"
        path.parent.mkdir(parents=True)
        command = install_snapshot.hook_command(self.root, folder)
        self.assertIn("runtime", command)
        custom = dict(type="command", command=command + " && echo fixture")
        exact = dict(type="command", command=command)
        state.write_json(path, dict(hooks=dict(SessionStart=[dict(hooks=[custom, exact])]), other=1))
        state.write_json(self.root / "config.json", dict(repos=[dict(workdir=str(folder))]))
        with patch("builtins.print"):
            maintenance.clean_rules(self.root)
        settings = state.read_json(path)
        self.assertEqual(settings["hooks"]["SessionStart"], [dict(hooks=[custom])])
        self.assertEqual(settings["other"], 1)

    def test_stop_uses_resident_and_setup_sessions(self):
        from swall import health, running
        state.write_json(self.data / "tray.json", dict(session="fixture"))
        state.write_json(self.data / "setup.lock", dict(token="fixture-setup"))
        with patch.object(health, "ring"), patch.object(state.FileLock, "observed_active", return_value=False):
            maintenance.stop(self.data)
        self.assertEqual(state.read_json(self.data / running.ASKED), dict(session="fixture"))
        self.assertEqual(state.read_json(self.data / "setup-focus.json"), dict(token="fixture-setup", quit=True))

    def test_first_start_respects_existing_choice(self):
        with patch.object(sys, "platform", "win32"), patch.object(startup, "change", return_value=False) as change:
            portable.first_open(self.root)
            change.assert_called_once_with(self.root, True)
            state.write_json(self.data / "settings.json", dict(tray_enabled=False))
            portable.first_open(self.root)
            self.assertEqual(change.call_count, 1)

    def test_webview_refusal_blocks_all_window_entries_but_not_removal(self):
        with (patch.object(portable, "initialize"), patch.object(portable, "first_open"),
              patch.object(evergreen, "ensure", return_value=False) as ensure,
              patch.object(maintenance, "uninstall", return_value=0) as uninstall):
            for command in ("open", "tray", "ui", "setup", "uninstall"):
                with self.assertRaises(SystemExit) as result:
                    portable.prepare(self.root, [command])
                self.assertEqual(result.exception.code, int(command != "uninstall"))
            self.assertEqual(ensure.call_count, 4)
            uninstall.assert_called_once_with(self.root)
