"""Portable lifecycle tests never access native integration locations."""
import hashlib
import os
import json
from pathlib import Path
import stat
import subprocess
import tempfile
import sys
import threading
import types
import unittest
from unittest.mock import MagicMock, call, patch

from swall import locations, maintenance, portable, remove_portable as replace
from swall import startup
from swall import evergreen, i18n, registration, state
from swall.groups import group_key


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

    @staticmethod
    def readonly_clone(folder):
        obj = folder / ".git/objects/05/fixture"
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b"object")
        os.chmod(obj, stat.S_IREAD)
        return obj

    @staticmethod
    def everything(folder):
        """Each file and folder there: its bytes, and what a program that changed or touched it would change."""
        rows = {}
        for path in sorted([folder, *folder.rglob("*")]):
            info = path.stat()
            rows[str(path)] = (path.read_bytes() if path.is_file() else None, info.st_mode, info.st_mtime_ns,
                               getattr(info, "st_file_attributes", 0), info.st_nlink)
        return rows

    def test_remove_readonly_tree_and_file_without_following_links(self):
        self.readonly_clone(self.data / "groups/example/repo")
        os.chmod(self.root / "config.json", stat.S_IREAD)
        outside = self.base / "outside"
        sentinel = self.readonly_clone(outside)
        plain = outside / "notes.txt"
        plain.write_bytes(b"mine")
        (outside / ".git/config").write_bytes(b"mine")   # not read-only: only rmtree's own check keeps it
        before = self.everything(outside)
        link = self.data / "nested"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside), str(link))
            with self.assertRaises(OSError):
                replace.rmtree(link / ".git")
            with self.assertRaises(OSError):
                replace.rmtree(link)
            for path in (sentinel, plain):
                with self.assertRaises(OSError):
                    replace.unlink(link / path.relative_to(outside))
            replace.rmtree(link / ".git", ignore_errors=True)
        else:
            link.symlink_to(outside, target_is_directory=True)
        self.assertTrue(replace.remove(self.root, ["data/nested/.git"]))
        self.assertEqual(self.everything(outside), before)
        self.assertEqual(replace.remove(self.root, ["data", "config.json"]), [])
        self.assertFalse(self.data.exists())
        self.assertFalse((self.root / "config.json").exists())
        self.assertEqual(self.everything(outside), before)
        # Positive control: a file whose read-only bit alone was cleared would show.
        os.chmod(sentinel, stat.S_IREAD | stat.S_IWRITE)
        self.assertNotEqual(self.everything(outside), before)

    @unittest.skipUnless(os.name == "nt", "Windows read-only attributes")
    def test_readonly_hard_link_does_not_change_outside_file(self):
        outside = self.readonly_clone(self.base / "outside")
        alias = self.data / "alias"
        alias.hardlink_to(outside)
        self.assertTrue(replace.remove(self.root, ["data"]))
        self.assertFalse(outside.stat().st_mode & stat.S_IWRITE)
        self.assertEqual(outside.read_bytes(), b"object")

    @unittest.skipUnless(os.name == "nt", "Windows read-only attributes")
    def test_remove_readonly_folders_but_not_one_outside(self):
        import _winapi
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "notes.txt").write_bytes(b"mine")
        inner = self.data / "groups/example"
        inner.mkdir(parents=True)
        _winapi.CreateJunction(str(outside), str(inner / "link"))
        for folder in (outside, inner, inner.parent, self.data, self.root):
            os.chmod(folder, stat.S_IREAD)
            self.assertTrue(folder.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
        with self.assertRaises(PermissionError):   # Positive control: Windows refuses to delete one, empty or not.
            inner.rmdir()
        before = self.everything(outside)
        self.assertEqual(replace.remove(self.root, maintenance.plan(self.root)[0]), [])
        self.assertFalse(self.root.exists())
        self.assertEqual(self.everything(outside), before)
        os.chmod(outside, stat.S_IWRITE)
        self.assertNotEqual(self.everything(outside), before)

    def test_readonly_staging_and_change_cache(self):
        from swall import changes, private_dir
        with private_dir.staging(self.root, "stage-") as stage:
            self.readonly_clone(stage)
        self.assertFalse(stage.exists())
        store = state.Store(self.data)
        directory = changes._directory(store, "example")
        self.readonly_clone(directory)
        changes.clear_cache(store, "example")
        self.assertFalse(directory.exists())

    @unittest.skipUnless(os.name == "nt", "Windows file sharing")
    def test_uninstall_again_after_busy_clone(self):
        import install_snapshot
        folder = self.base / "workspace"
        hook = folder / ".claude/settings.local.json"
        entry = dict(type="command", command=install_snapshot.hook_command(self.root, folder))
        state.write_json(hook, dict(hooks=dict(SessionStart=[dict(hooks=[entry])])))
        state.write_json(self.root / "config.json", dict(repos=[dict(workdir=str(folder))]))
        registry = self.registry(dict(InstallLocation=str(self.root)))
        obj = self.readonly_clone(self.data / "groups/example/repo")
        (self.root / "cache").mkdir()
        results = []

        def worker(root, lang, *, lines, names):
            results.append(replace.remove(root, names))

        with (patch.object(maintenance, "stop"), patch.object(maintenance, "worker", worker),
              patch.object(maintenance, "clean_vault"), patch.object(startup, "special", return_value=self.base),
              patch.dict(sys.modules, winreg=registry)):
            with obj.open("rb"):
                self.assertEqual(maintenance.execute(self.root, "en", False, confirmed=True), [])
            self.assertIn(repr(str(obj)), results[0][0])
            self.assertFalse(hook.exists())
            registry.DeleteKey.assert_called_once()
            self.assertFalse((self.root / "cache").exists())
            for name in ("Uninstall.exe", "main.py", "runtime/cpython/pythonw.exe", replace.RECEIPT, "config.json"):
                self.assertTrue((self.root / name).is_file(), name)
            registry.OpenKey.side_effect = FileNotFoundError
            self.assertEqual(maintenance.execute(self.root, "en", False, confirmed=True), [])
        self.assertEqual(results[1], [])
        self.assertFalse(self.root.exists())

    @unittest.skipUnless(os.name == "nt", "Windows file sharing")
    def test_kept_folders_are_still_known_after_a_busy_file(self):
        # A folder the user chose in the settings, in data/: the settings that say so go after all else in data/, so
        # that an uninstall that stopped keeps it the next time too. Deleting the files the user ticked comes first.
        kept = self.data / "received"
        kept.mkdir()
        (kept / "letter.txt").write_bytes(b"mine")
        (self.root / "文件").mkdir()
        settings = state.read_json(self.data / "settings.json", {})
        state.write_json(self.data / "settings.json", dict(settings, device_save_dir=str(kept)))
        for name in ("state.json", "zz.json"):
            (self.data / name).write_bytes(b"{}")
        names, keep, _ = maintenance.plan(self.root)
        self.assertEqual(sorted(keep), sorted([str(Path("data/received")), "文件"]))
        with (self.data / "zz.json").open("rb"):
            self.assertEqual(len(replace.remove(self.root, names)), 1)
        self.assertFalse((self.data / "state.json").exists())
        self.assertTrue((self.root / "Uninstall.exe").exists())
        self.assertEqual(maintenance.plan(self.root)[1], keep)
        self.assertEqual(replace.remove(self.root, maintenance.plan(self.root)[0]), [])
        self.assertEqual((kept / "letter.txt").read_bytes(), b"mine")
        self.assertEqual({p.name for p in self.root.iterdir()}, {"data", "文件"})

        self.data.joinpath("settings.json").write_bytes(b"{}")
        with (patch.object(maintenance, "stop"), patch.object(maintenance, "clean_rules"),
              patch.object(maintenance, "clean_entries", return_value=[]),
              patch.object(maintenance, "worker") as worker,
              patch.object(maintenance, "plan", return_value=(["cache", "main.py"], ["文件"], []))):
            maintenance.execute(self.root, "en", True, confirmed=True)
        self.assertEqual(worker.call_args.kwargs["names"], ["文件", "cache", "main.py"])

    @unittest.skipUnless(os.name == "nt", "Windows file sharing")
    def test_the_users_folders_among_the_programs_are_kept_the_next_time_too(self):
        # Nothing to keep in data/, which goes whole: what names these folders (the settings, the projects) must still
        # be there after any file that stops the deleting while Uninstall.exe is: one in data/ that sorts after them,
        # or one of the program.
        for busy in ("data/tray.lock", "Dot Bridge.exe"):
            with self.subTest(busy=busy):
                self.setUp()
                kept = [self.root / "cache/project", self.root / "tools/received"]
                for folder in kept:
                    folder.mkdir(parents=True)
                    (folder / "letter.txt").write_bytes(b"mine")
                state.write_json(self.data / "projects.json", dict(created=dict(demo=str(kept[0]))))
                state.write_json(self.data / "settings.json", dict(device_save_dir=str(kept[1])))
                (self.data / "tray.lock").write_bytes(b"x")
                names, keep, _ = maintenance.plan(self.root)
                self.assertEqual(keep, [str(folder.relative_to(self.root)) for folder in kept])
                with (self.root / busy).open("rb"):
                    self.assertEqual(len(replace.remove(self.root, names)), 1)
                self.assertTrue((self.root / "Uninstall.exe").exists())
                names, again, _ = maintenance.plan(self.root)
                self.assertEqual(again, keep)
                self.assertEqual(replace.remove(self.root, names), [])
                self.assertEqual([(folder / "letter.txt").read_bytes() for folder in kept], [b"mine", b"mine"])
                self.assertEqual({p.name for p in self.root.iterdir()}, {"cache", "tools"})

    def test_what_uninstalling_did_outside_its_folder_is_said_in_the_windows_language(self):
        # install_snapshot's own lines and swall.hooks' (they share its words), and why one is left to do by hand.
        # Everyone else who calls it as a library still gets Chinese (groupadmin compares what it returns).
        import install_snapshot
        folder = self.base / "workspace"
        path = folder / ".claude/settings.local.json"
        path.parent.mkdir(parents=True)
        command = install_snapshot.hook_command(self.root, folder)
        entry = dict(type="command", command=command)
        state.write_json(self.root / "config.json", dict(repos=[dict(workdir=str(folder))]))
        backup = path.with_name("settings.local.json.bak")
        said = {"zh": ("从 ", "保留 "), "en": ("Removing ", "Keeping "), "ja": (f"{path} から", f"{backup} を残します")}
        remains = {"zh": "本安装的钩子仍在", "en": "This installation's hooks remain", "ja": "このインストールのフックが残っています"}
        with (patch.object(maintenance, "stop"), patch.object(maintenance, "clean_entries", return_value=[]),
              patch.object(maintenance, "worker") as worker):
            for lang in ("en", "ja", "zh"):
                with self.subTest(lang=lang):
                    state.write_json(path, dict(hooks=dict(SessionStart=[dict(hooks=[entry])]), permissions={}))
                    backup.write_text('{"permissions": {"allow": []}}', "utf-8")
                    self.assertEqual(maintenance.execute(self.root, lang, False, confirmed=True), [])
                    text = "\n".join(worker.call_args.kwargs["lines"])
                    for start in said[lang]:
                        self.assertIn(start, text)
                    self.assertEqual(any(word in text for word in said["zh"]), lang == "zh")
                    worker.reset_mock()
                    # Settings that name the hook but do not parse: left as they are, the uninstall stops there.
                    path.write_text("{" + json.dumps(command), "utf-8")
                    lines = maintenance.execute(self.root, lang, False, confirmed=True)
                    worker.assert_not_called()
                    self.assertIn(remains[lang], "\n".join(lines))
                    self.assertEqual(install_snapshot._installer_text("中", "en", "ja"), "中")
        with self.assertRaises(RuntimeError), install_snapshot.speaking("en"):
            raise RuntimeError
        self.assertEqual(install_snapshot._installer_text("中", "en", "ja"), "中")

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

    def test_shortcuts_left_by_an_installation_gone_follow_this_one(self):
        # Installed again elsewhere after the folder was deleted by hand: its shortcuts point into a folder with no
        # installation left in it. As with the apps entry, they are this installation's to take over: start at
        # sign-in is set up, not refused, and uninstalling leaves no dead shortcut. Another installation's, still
        # there, stays its own.
        gone, other = self.base / "deleted by hand", self.base / "other"
        for name in ("installed_commit.txt", "main.py"):
            (other / name).parent.mkdir(exist_ok=True)
            (other / name).touch()
        paths = {kind: self.base / "shell" / str(kind) / "Dot Bridge.lnk" for kind in (2, 7, 16)}
        for path in paths.values():
            path.parent.mkdir(parents=True)
        targets = {}

        def shortcut(kind, target, args):
            paths[kind].touch()
            targets[paths[kind]] = (target, args)

        def saved(script, **values):   # WScript saves the shortcut with its target and arguments
            values["DB_LINK"].touch()
            targets[values["DB_LINK"]] = (values["DB_TARGET"], "--autostart")

        with (patch.object(startup, "special", side_effect=lambda kind: paths[kind].parent),
              patch.object(startup, "link", side_effect=lambda path: targets[path]),
              patch.object(startup, "powershell", side_effect=saved)):
            shortcut(7, gone / "Dot Bridge.exe", "--autostart")
            self.assertTrue(startup.change(self.root, True))
            self.assertEqual(targets[paths[7]], (self.root / "Dot Bridge.exe", "--autostart"))
            shortcut(2, other / "Dot Bridge.exe", "")
            shortcut(16, gone / "Dot Bridge.exe", "")
            self.assertEqual(startup.clean_links(self.root), [str(paths[2])])
            self.assertEqual({kind: path.exists() for kind, path in paths.items()}, {2: True, 7: False, 16: False})
            # Found only at uninstalling, the one at sign-in goes too.
            shortcut(7, gone / "Dot Bridge.exe", "--autostart")
            self.assertEqual(startup.clean_links(self.root), [str(paths[2])])
            self.assertFalse(paths[7].exists())
            shortcut(7, other / "Dot Bridge.exe", "--autostart")
            with self.assertRaises(startup.Foreign):
                startup.change(self.root, True)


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
        other = self.base / "other"
        for name in ("installed_commit.txt", "main.py"):   # another installation, still there
            (other / name).parent.mkdir(exist_ok=True)
            (other / name).touch()
        with patch.dict(sys.modules, winreg=registry):
            registry.QueryValueEx.return_value = (str(other), 1)
            registration.unregister(self.root)
            registry.DeleteKey.assert_not_called()
            registry.QueryValueEx.return_value = (str(self.root), 1)
            registration.unregister(self.root)
            registry.DeleteKey.assert_called_once_with(registry.HKEY_CURRENT_USER, registration.KEY)
            # Left at the folder this one was moved from (nothing installed there now): it goes too.
            registry.QueryValueEx.return_value = (str(self.base / "moved from"), 1)
            registration.unregister(self.root)
            self.assertEqual(registry.DeleteKey.call_count, 2)
            # An older Setup named the folder by DotBridgeRoot only: another installation's entry still stays.
            registry.QueryValueEx.side_effect = lambda key, name: (str(other) if name == "DotBridgeRoot" else "", 1)
            registration.unregister(self.root)
            self.assertEqual(registry.DeleteKey.call_count, 2)

    def registry(self, values):
        registry = MagicMock()
        registry.QueryValueEx.side_effect = lambda key, name: (values.get(name, ""), 1)
        registry.SetValueEx.side_effect = lambda key, name, flags, kind, value: values.update({name: value})
        registry.DeleteValue.side_effect = lambda key, name: values.pop(name, None)
        return registry

    def test_update_follows_a_moved_folder_and_never_fails_on_the_entry(self):
        # r-install M2: the apps entry is only what Windows shows. Moved, missing or rewritten, the update stands.
        (self.root / "installed_commit.txt").write_bytes(b"1.0.0")
        (self.root / "swall/VERSION").write_bytes(b"1.1.0")
        other = self.base / "other"
        for name in ("installed_commit.txt", "main.py"):
            (other / name).parent.mkdir(exist_ok=True)
            (other / name).touch()
        for case, values in (("moved", dict(InstallLocation=str(self.base / "moved from"), DisplayVersion="1.0.0")),
                             ("missing", {}),
                             ("other", dict(InstallLocation=str(other), DisplayVersion="0.9.0")),
                             ("this", dict(InstallLocation=str(self.root), DisplayVersion="1.0.0"))):
            with self.subTest(case=case), patch.dict(sys.modules, winreg=self.registry(values)):
                restore = registration.update_version(self.root)
                if case == "other":
                    self.assertEqual(values, dict(InstallLocation=str(other), DisplayVersion="0.9.0"))
                else:
                    self.assertEqual((values["InstallLocation"], values["DisplayVersion"]), (str(self.root), "1.1.0"))
                    self.assertEqual(values["UninstallString"] if case != "this" else "",
                                     f'"{self.root / "Uninstall.exe"}"' if case != "this" else "")
                restore()
                self.assertEqual(values.get("DisplayVersion"), "1.0.0" if case == "this" else
                                 "0.9.0" if case == "other" else "1.1.0")
        # The registry refusing to write: still no reason to roll back.
        registry = self.registry(dict(InstallLocation=str(self.root)))
        registry.SetValueEx.side_effect = PermissionError("denied")
        with patch.dict(sys.modules, winreg=registry):
            registration.update_version(self.root)()
        registry.OpenKey.side_effect = registry.CreateKeyEx.side_effect = FileNotFoundError("no key")
        with patch.dict(sys.modules, winreg=registry):
            registration.update_version(self.root)()

    def test_restart_after_a_move_keeps_the_update(self):
        from swall import replace_portable
        (self.root / "installed_commit.txt").write_bytes(b"1.0.0")
        values = dict(InstallLocation=str(self.base / "moved from"), DisplayVersion="1.0.0")
        with (patch.dict(sys.modules, winreg=self.registry(values)),
              patch.object(replace_portable.subprocess, "CREATE_NO_WINDOW", 0, create=True),
              patch.object(replace_portable.subprocess, "run") as run):
            replace_portable.restart(self.root)
        self.assertEqual(run.call_args.args[0][0], self.root / "Dot Bridge.exe")
        self.assertEqual(values["InstallLocation"], str(self.root))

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
            # r-install S2: another installation's shortcut (or one the user changed) is kept and said, not a
            # failure that leaves the uninstall half done.
            self.assertEqual(startup.clean_links(self.root), [str(paths[16] / "Dot Bridge.lnk")])
            for kind, folder in paths.items():
                self.assertEqual((folder / "Dot Bridge.lnk").exists(), kind == 16)
            (paths[7] / "Dot Bridge.lnk").touch()
            with patch.object(startup, "link", side_effect=lambda path: (self.base / "other.exe", "--autostart")):
                self.assertEqual(sorted(startup.clean_links(self.root)),
                                 sorted(str(paths[k] / "Dot Bridge.lnk") for k in (7, 16)))
            self.assertTrue((paths[7] / "Dot Bridge.lnk").exists())
            # One it cannot check is still a failure, after trying the others; what it kept is said all the same.
            with patch.object(startup, "link", side_effect=OSError("cannot read")), self.assertRaises(OSError):
                startup.clean_links(self.root)
            def unreadable(path):
                if path.parent == paths[16]:
                    raise OSError("cannot read")
                return self.base / "other.exe", "--autostart"
            with patch.object(startup, "link", side_effect=unreadable), self.assertRaises(OSError) as failed:
                startup.clean_links(self.root)
            self.assertEqual(failed.exception.kept, [str(paths[7] / "Dot Bridge.lnk")])

    def test_entries_each_tried_and_old_credentials_cleared(self):
        from swall import credstore
        entries = {"api-abcdef12": {}, "api-12345678": {}}
        locations.config_path(self.root).write_text(json.dumps({"api_backends": entries}), encoding="utf8")
        deleted = []
        with (patch.object(startup, "clean_links", return_value=["kept.lnk"]),
              patch.object(registration, "unregister", side_effect=OSError("registry busy")) as unregister,
              patch.object(credstore, "_windows", side_effect=lambda action, target, blob: deleted.append(
                  (action, target)))):
            with self.assertRaisesRegex(OSError, "registry busy"):
                maintenance.clean_entries(self.root)
            unregister.side_effect = None
            self.assertEqual(maintenance.clean_entries(self.root), ["kept.lnk"])
        # r-install S4: both brands' keys of this folder, each provider, every time.
        expected = [("delete", credstore._target(p, b, root=self.root))
                    for p in sorted((*credstore.PROVIDERS, *entries)) for b in (credstore._BRAND, credstore._LEGACY)]
        self.assertEqual(deleted, expected * 2)
        # A shortcut left to do: the apps entry stays, as its Uninstall is how one goes on; the old keys still go,
        # and the shortcuts kept as another's are still said.
        left = OSError("in use")
        left.kept = ["kept.lnk"]
        deleted.clear()
        with (patch.object(startup, "clean_links", side_effect=left),
              patch.object(registration, "unregister") as unregister,
              patch.object(credstore, "_windows", side_effect=lambda action, target, blob: deleted.append(
                  (action, target)))):
            with self.assertRaisesRegex(OSError, "in use") as failed:
                maintenance.clean_entries(self.root)
        unregister.assert_not_called()
        self.assertEqual(failed.exception.kept, ["kept.lnk"])
        self.assertEqual(deleted, expected)

    def test_execute_says_what_it_kept_and_how_to_go_on(self):
        with (patch.object(maintenance, "stop"), patch.object(maintenance, "clean_rules", return_value=[]),
              patch.object(maintenance, "clean_entries", return_value=[r"X:\Desktop\Dot Bridge.lnk"]),
              patch.object(maintenance, "worker") as worker):
            self.assertEqual(maintenance.execute(self.root, "en", False, confirmed=True), [])
            self.assertIn(i18n.t("remove_kept_link", "en", path=r"X:\Desktop\Dot Bridge.lnk"),
                          worker.call_args.kwargs["lines"])
            # What leaving the groups said before (leave_groups) is said first at the end.
            maintenance.execute(self.root, "en", False, confirmed=True, leaving=["[demo/a] left", "[demo/b] left"])
            self.assertEqual(worker.call_args.kwargs["lines"][:3],
                             ["[demo/a] left", "[demo/b] left", i18n.t("remove_keep", "en")])
            worker.reset_mock()
            locked = OSError("locked")
            locked.kept = [r"X:\Start Menu\Dot Bridge.lnk"]
            maintenance.clean_entries.side_effect = locked
            lines = maintenance.execute(self.root, "en", False, confirmed=True)
            self.assertEqual(worker.call_count, 0)
            self.assertEqual(lines[-1], i18n.t("remove_again", "en"))
            self.assertIn("✓ " + i18n.t("remove_hooks", "en"), lines)
            self.assertIn(i18n.t("remove_kept_link", "en", path=r"X:\Start Menu\Dot Bridge.lnk"), lines)

    def test_a_step_that_fails_with_the_program_closed_says_how_to_open_it_again(self):
        # Any step after closing it: the content written outside, the entries, a folder that appeared meanwhile, the
        # worker. Positive control: the program could not be closed, so nothing says that it is.
        closed = [f"Dot Bridge is closed. To open it again, double-click {self.root / 'Dot Bridge.exe'}",
                  i18n.t("remove_again", "en")]
        manual, cleanup = i18n.t("remove_manual", "en"), i18n.t("remove_cleanup", "en")
        plans = maintenance.plan(self.root)
        for name, step, tail in (("stop", "remove_stop", closed[1:]), ("clean_rules", "remove_hooks", closed),
                                 ("clean_entries", "remove_links", closed), ("plan", "remove_app", closed),
                                 ("worker", "remove_app", closed)):
            with (self.subTest(name), patch.object(maintenance, "stop"),
                  patch.object(maintenance, "clean_rules", return_value=[]),
                  patch.object(maintenance, "clean_entries", return_value=[]), patch.object(maintenance, "worker"),
                  patch.object(maintenance, "plan", return_value=plans)):
                getattr(maintenance, name).side_effect = ([plans, OSError("broken")] if name == "plan"
                                                          else OSError("broken"))
                lines = maintenance.execute(self.root, "en", False, confirmed=True)
                failed = f"{i18n.t(step, 'en')} — {manual if name == 'stop' else cleanup} broken"
                self.assertEqual(lines[-1 - len(tail):], [failed, *tail])
                self.assertEqual([line for line in lines if line == closed[0]], tail[:-1])

    def test_at_the_end_each_group_is_named_as_left_or_not_with_why(self):
        # What main.py farewell said, group by group, as a line for each: left, not left (with why) and still a
        # member, where the roster says so. What else it said of a group stays with it; the rest comes first.
        entry = dict(path="clones/x", me="Me", branch="main")
        groups = ["demo/a", "demo/b", "demo/c", "demo/d", "demo/e", "demo/f"]
        repos = [dict(entry, github=name) for name in groups] + [dict(entry, github="demo/a", subgroup="tea", scope="bridge")]
        (self.root / "config.json").write_text(json.dumps(dict(repos=repos)), "utf8")
        roster = {"demo/a": "member", "demo/b": "member", "demo/c": None, "demo/d": "member", "demo/e": "", "demo/f": "left",
                  "demo/a/tea": "member"}
        for lang in ("zh", "en", "ja"):
            with (self.subTest(lang=lang),
                  patch.object(maintenance, "_membership", side_effect=lambda _r, _c, repo: roster[group_key(repo)])):
                def said(key, group, **values):
                    return i18n.t(key, lang, group=group, **values)

                def why(key, group, detail):
                    return i18n.t("remove_not_left_why", lang, text=said(key, group), detail=detail)
                lines = ["Loading", said("grp_bye_pushed_leave", "demo/a", sha="1234", me="Me"), "@ not sent (offline)",
                         said("grp_bye_skipped", "demo/c", detail="read-only"),
                         said("grp_bye_failed", "demo/b", detail="push refused"), "  by the remote",
                         said("grp_bye_skipped", "demo/f", detail="read-only")]
                self.assertEqual(maintenance.group_lines(self.root, lang, lines), [
                    "Loading", said("remove_left", "demo/a"), "@ not sent (offline)",
                    why("remove_still_member", "demo/b", "push refused"), "  by the remote",
                    why("remove_not_left", "demo/c", "read-only"), said("remove_still_member", "demo/d"),
                    said("remove_left", "demo/f"), lines[-1], said("remove_still_member", "demo/a/tea")])
                # Left before: what it says then is no failure either.
                lines = [said("grp_bye_owed", "demo/a", sha="1234"), said("grp_bye_departed", "demo/b", me="Me"),
                         said("grp_bye_owed_mention", "demo/c", sha="1234", detail="offline")]
                self.assertEqual(maintenance.group_lines(self.root, lang, lines)[:4],
                                 [*(said("remove_left", name) for name in groups[:3]), lines[2]])
                # Only reinstalling: a member where the roster says so, without a word of not having left; one that lists
                # the user no more is not named.
                self.assertEqual(maintenance.group_lines(self.root, lang), [
                    said("remove_member", "demo/a"), said("remove_member", "demo/b"), said("remove_not_left", "demo/c"),
                    said("remove_member", "demo/d"), said("remove_member", "demo/a/tea")])
        # config.json unreadable: what leaving said, as it is.
        (self.root / "config.json").write_text("{", "utf8")
        self.assertEqual(maintenance.group_lines(self.root, "en", ["said"]), ["said"])

    def test_the_uninstall_says_at_the_end_what_became_of_the_groups(self):
        # Whichever button was clicked; also when it fails before its first step.
        entry = dict(path="clones/x", me="Me", branch="main")
        (self.root / "config.json").write_text(json.dumps(dict(repos=[dict(entry, github="demo/a")])), "utf8")
        failed = i18n.t("grp_bye_failed", "zh", group="demo/a", detail="push refused")
        for click, expected in (("No", "你仍是群 demo/a 的成员"), ("Yes", "没有退出群 demo/a，你仍是成员。原因：push refused")):
            with self.subTest(click=click):
                self.native_dialog([click], False)
                with (patch.object(maintenance, "leave_groups", return_value=[failed]),
                      patch.object(maintenance, "_membership", return_value="member"),
                      patch.object(maintenance, "execute", side_effect=OSError("busy")) as execute,
                      patch.object(maintenance, "ctypes") as native):
                    self.assertEqual(maintenance.uninstall(self.root), 1)
                self.assertEqual(execute.call_args.kwargs["leaving"], [expected])
                native.windll.user32.MessageBoxW.assert_called_once_with(
                    None, "\n".join([expected, i18n.t("remove_manual", "zh"), "busy"]), "Dot Bridge", 16)

    def test_dialog_says_what_uninstalling_does(self):
        # The temporary copy's place (r-install S10); letters not pushed yet go with data/; last, its one question,
        # with what each answer does.
        question = [i18n.t(key, "en") for key in ("remove_ask", "remove_leave_info", "remove_reinstall_info")]
        lines = maintenance.dialog_lines(self.root, "en", ["example/group"])
        self.assertEqual(lines[-3:], question)
        self.assertIn(i18n.t("remove_worker", "en", folder=self.base), lines)
        self.assertIn("example/group", lines)
        self.assertFalse(any("pushed" in line for line in lines))
        # The step that removes the entries says it clears the old keys in the Credential Manager too (clean_vault);
        # leaving a group is said as the glossary says it.
        for language, vault in (("zh", "凭据管理器"), ("en", "Credential Manager"), ("ja", "資格情報マネージャー")):
            self.assertIn(vault, i18n.t("remove_links", language))
        for language, leave in (("zh", "退出群"), ("en", "Leave"), ("ja", "退出")):
            self.assertIn(leave, i18n.t("remove_leave", language))
            self.assertIn(i18n.t("remove_leave", language), i18n.t("remove_leave_info", language))
            self.assertIn(i18n.t("remove_reinstall", language), i18n.t("remove_reinstall_info", language))
        # Letters: the compose tasks; read receipts and device messages wait in the outbox too, not as letters.
        state.write_json(self.data / "state.json", dict(outbox={
            "a": dict(kind="compose"), "b": dict(kind="compose", status="failed"), "c": dict(kind="read"),
            "d": dict(kind="device")}))
        self.assertEqual(maintenance.dialog_lines(self.root, "en", [])[-4:], [i18n.tn("remove_outbox", 2, "en"), *question])
        state.write_json(self.data / "state.json", dict(outbox={"c": dict(kind="read")}))
        self.assertFalse(any("pushed" in line for line in maintenance.dialog_lines(self.root, "en", [])))

    def test_the_dialog_names_the_groups_leaving_skips_and_why(self):
        # Those main.py farewell skips when it leaves every group (groups.write_refusal: no retry pushes there), right
        # after what leaving does; not one that can be written to, nor one whose settings changed since the last scan.
        entry = dict(path="clones/x", me="Me", branch="main")
        repos = [dict(entry, github="demo/readonly", readonly=True), dict(entry, github="demo/open"),
                 dict(entry, github="demo/old"), dict(entry, github="demo/bridge", scope="bridge"),
                 dict(entry, github="demo/changed", scope="bridge"),
                 dict(entry, github="demo/approved", scope="bridge")]
        (self.root / "config.json").write_text(json.dumps(dict(repos=repos)), "utf8")
        folder = str((self.root / "clones/x").resolve())   # as main.validate_config has it, and a scan compares
        state.write_json(self.data / "state.json", dict(repos={
            "demo/old": dict(protocol_readonly=True), "demo/bridge": dict(scan_inputs=dict(path=folder)),
            "demo/changed": dict(approved_sha="a" * 40, scan_inputs=dict(path=folder, me="Other")),
            "demo/approved": dict(approved_sha="a" * 40, scan_inputs=dict(path=folder))}))
        why = {"demo/readonly": "该群为只读，无法发信", "demo/old": "该群协议版本不受支持，只读，请更新 Dot Bridge",
               "demo/bridge": "首次加入，请先确认整份 .bridge/"}
        for lang in ("zh", "en", "ja"):
            with self.subTest(lang=lang):
                lines = maintenance.dialog_lines(self.root, lang, [])
                question = [i18n.t(key, lang) for key in ("remove_ask", "remove_leave_info", "remove_reinstall_info")]
                self.assertEqual(lines[-6:], [*question[:2], *(
                    i18n.t("remove_leave_skipped", lang, group=key, detail=i18n.diagnostic(text, lang))
                    for key, text in why.items()), question[2]])
        self.assertEqual(lines[-4], "退出するとき demo/readonly は通知せずにスキップします：読み取り専用のため送信できません。")
        # None to skip, or config.json unreadable: the question only (farewell then says what it says).
        question = [i18n.t(key, "en") for key in ("remove_ask", "remove_leave_info", "remove_reinstall_info")]
        for config in ('{"repos":[]}', "{"):
            (self.root / "config.json").write_text(config, "utf8")
            self.assertEqual(maintenance.dialog_lines(self.root, "en", [])[-3:], question)

    def test_leaving_runs_what_the_uninstall_scripts_run_and_a_failure_asks_what_next(self):
        # main.py farewell --leave on the installation's own Python, in the dialog's language. One that could not
        # push asks: try again, go on without telling the rest, or stop (closed: nothing removed).
        def ran(code, out=b"", err=b""):
            return subprocess.CompletedProcess([], code, out, err)

        argv = [locations.bundled_python(self.root), "-IB", self.root / "main.py", "farewell", "--leave"]
        failure = ran(1, "[demo/a] 已推送 1234：退出\n".encode(), b"[demo/b] push refused\r\n")
        cases = (([ran(0, b"[demo/a] pushed\n\n")], [], ["[demo/a] pushed"]),
                 ([failure, ran(0, b"[demo/a] done\n[demo/b] pushed\n")], [True], ["[demo/a] done", "[demo/b] pushed"]),
                 ([failure], [False], ["[demo/a] 已推送 1234：退出", "[demo/b] push refused"]),
                 ([failure], [None], None),
                 ([OSError("no python"), failure, failure], [True, True, None], None))
        for runs, answers, result in cases:
            with self.subTest(answers=answers), patch.object(maintenance.subprocess, "run", side_effect=runs) as run:
                ask = MagicMock(side_effect=answers)
                self.assertEqual(maintenance.leave_groups(self.root, "ja", ask), result)
                self.assertEqual(run.call_count, len(runs))
                for made in run.call_args_list:
                    self.assertEqual(made.args, (argv,))
                    self.assertEqual((made.kwargs["cwd"], made.kwargs["env"]["DOTBRIDGE_LANG"]), (self.root, "ja"))
                    # No console window comes up, and a network that hangs does not hold the uninstall for good.
                    self.assertEqual((made.kwargs["creationflags"], made.kwargs["timeout"]),
                                     (getattr(subprocess, "CREATE_NO_WINDOW", 0), 600))
                head = i18n.t("remove_leave_failed", "ja")
                self.assertEqual([c.args[0][0] for c in ask.call_args_list], [head] * len(answers))
                if answers and isinstance(runs[0], OSError):
                    self.assertEqual(ask.call_args_list[0], call([head, "no python"]))
                elif answers:
                    self.assertEqual(ask.call_args_list[0], call([head, "[demo/a] 已推送 1234：退出", "[demo/b] push refused"]))

    def test_the_dialog_asks_once_and_leaves_before_anything_is_removed(self):
        # Uninstall.exe and the apps entry: its native dialog, with stand-ins for Windows Forms.
        for clicks, leaving, delete, reached in (
                (["Cancel"], None, False, False),                         # closed: nothing at all
                (["No"], None, True, True),                                # only reinstalling: nobody is told
                (["Yes"], [["[demo/a] pushed"]], False, True),             # leaving first, said at the end
                (["Yes", "Retry", "Ignore"], [None, None], False, True),   # could not push: once more, then go on
                (["Yes", "Cancel"], [None], False, False)):                # could not push, closed: nothing removed
            with self.subTest(clicks=clicks):
                forms, order = self.native_dialog(clicks, delete)
                answers = iter(leaving or ())

                def leave(root, lang, ask):
                    order.append("leave")
                    while True:
                        said = next(answers)
                        if said is not None:
                            return said
                        again = ask(["failed"])
                        if again is not True:
                            return None if again is None else ["told nobody"]

                with (patch.object(maintenance, "plan", return_value=([], ["文件"], ["demo/a"])),
                      patch.object(maintenance, "leave_groups", side_effect=leave),
                      patch.object(maintenance, "execute", side_effect=lambda *a, **k: order.append(("execute", a, k)) or [])
                      as execute, patch.object(maintenance, "ctypes") as native):
                    self.assertEqual(maintenance.uninstall(self.root), 0)
                native.windll.user32.MessageBoxW.assert_not_called()
                self.assertEqual(len(forms), len(clicks))
                main = forms[0]
                self.assertEqual(main.labels[-3:], [i18n.t(k, "zh") for k in ("remove_ask", "remove_leave_info",
                                                                             "remove_reinstall_info")])
                buttons = [(b.Text, b.DialogResult, b.TabIndex) for b in main.buttons]
                self.assertEqual(buttons, [(i18n.t("remove_leave", "zh"), "Yes", 1001),
                                           (i18n.t("remove_reinstall", "zh"), "No", 1000)])   # Enter: not leaving
                # The line that says leaving waits: last, below the buttons, not shown at first.
                self.assertEqual((type(main.items[0].items[-1]).__name__, main.shown[-1]), ("Label", False))
                for retry in forms[1:]:
                    self.assertEqual(retry.labels, ["failed"])
                    self.assertEqual([(b.Text, b.DialogResult) for b in retry.buttons],
                                     [(i18n.t("remove_retry", "zh"), "Retry"), (i18n.t("remove_skip_notice", "zh"), "Ignore")])
                    self.assertFalse(retry.under)   # it waits for the user: the line that says it waits is not up
                self.assertTrue(all(form.disposed for form in forms))
                self.assertEqual([step for step in order if step == "leave"], ["leave"] if clicks[0] == "Yes" else [])
                self.assertEqual(order.index("leave") if "leave" in order else 0, 0)   # before anything else
                if reached:
                    _, args, kwargs = order[-1]
                    self.assertEqual(args, (self.root, "zh", delete))
                    said = leaving[-1] if leaving and leaving[-1] else ["told nobody"] if leaving else []
                    self.assertEqual(kwargs, dict(confirmed=True, shown=["文件"], leaving=said))
                else:
                    execute.assert_not_called()

    def test_leaving_says_in_the_dialog_that_it_waits_and_then_what_it_said(self):
        # No window comes up for it: the uninstall dialog stays while leaving runs, handling its messages from the
        # start, its buttons off and closing it refused, and once it takes longer than a moment, the line below the
        # buttons says that the members are being told; then it says what leaving said (said again at the end, as
        # before). A moment: no line at all. Asked what next (a group could not be left), it waits for the user, not
        # for the members: no line while that is up; after "Retry", leaving again, the line comes as before.
        waited = "正在通知群友，可能要一分钟"
        self.assertEqual(i18n.t("remove_leave_waiting", "zh"), waited)
        for case in ("moment", "slow", "asked"):
            with self.subTest(case=case):
                seen, release = [], threading.Event()

                def pump(form):   # each time the dialog handles its messages while leaving runs
                    panel, = form.items
                    tried = types.SimpleNamespace(Cancel=False)
                    for handler in form.FormClosing:
                        handler(form, tried)
                    if tried.Cancel:   # as Windows Forms does with a close refused
                        form.DialogResult = None
                    seen.append((panel.items[-1].Visible, getattr(panel.items[-1], "Text", ""), tried.Cancel,
                                 [c.Enabled for c in panel.items if type(c).__name__ in ("Button", "CheckBox")]))
                    if case == "moment" or panel.items[-1].Visible:
                        release.set()   # leaving goes on once the line has been seen (a moment: at once)

                def leave(root, lang, ask):
                    if case == "moment":
                        release.wait(.2)   # a moment, shorter than WAIT_SHOWN
                    else:
                        self.assertTrue(release.wait(10))
                        if case == "asked":   # the line is up, then a group could not be left: "Retry"
                            self.assertIs(ask(["failed"]), True)
                            release.clear()
                            self.assertTrue(release.wait(10))
                    return ["[demo/a] pushed", "[demo/b] pushed"]

                forms, order = self.native_dialog(["Yes", "Retry"] if case == "asked" else ["Yes"], False, pump)
                with (patch.object(maintenance, "plan", return_value=([], ["文件"], [])),
                      patch.object(maintenance, "WAIT_SHOWN", 5 if case == "moment" else 0),
                      patch.object(maintenance, "leave_groups", side_effect=leave),
                      patch.object(maintenance, "execute", return_value=[]) as execute,
                      patch.object(maintenance, "ctypes") as native):
                    self.assertEqual(maintenance.uninstall(self.root), 0)
                native.windll.user32.MessageBoxW.assert_not_called()
                self.assertEqual(execute.call_args.kwargs["leaving"], ["[demo/a] pushed", "[demo/b] pushed"])
                line = forms[0].items[0].items[-1]
                self.assertTrue(seen)   # answering all along, a moment too
                if case == "moment":
                    self.assertEqual([row for row in seen if row[0]], [])
                    self.assertEqual((seen[0][2:], line.Visible), ((True, [False, False, False]), False))
                else:
                    self.assertEqual(seen[-1], (True, waited, True, [False, False, False]))
                    self.assertEqual((line.Visible, line.Text), (True, "[demo/a] pushed\n[demo/b] pushed"))
                self.assertEqual([retry.under for retry in forms[1:]], [False] if case == "asked" else [])
                self.assertEqual(forms[0].DialogResult, "Yes")
                tried = types.SimpleNamespace(Cancel=False)   # done: closing is the dialog's own again
                forms[0].FormClosing[0](forms[0], tried)
                self.assertFalse(tried.Cancel)
        # What goes wrong in leaving is said, and nothing is removed.
        forms, _ = self.native_dialog(["Yes"], False)
        with (patch.object(maintenance, "plan", return_value=([], ["文件"], [])),
              patch.object(maintenance, "leave_groups", side_effect=RuntimeError("broken")),
              patch.object(maintenance, "execute") as execute, patch.object(maintenance, "ctypes") as native):
            self.assertEqual(maintenance.uninstall(self.root), 1)
        execute.assert_not_called()
        native.windll.user32.MessageBoxW.assert_called_once_with(
            None, i18n.t("remove_manual", "zh") + "\nbroken", "Dot Bridge", 16)

    def native_dialog(self, clicks, delete, pump=None):
        """sys.modules gets clr and System.Windows.Forms stand-ins; each dialog shown answers the next of clicks (a
        DialogResult's name), with the box to delete the files ticked or not. One that a button of the dialog gives is
        a click on it, as Windows Forms makes it: the button's DialogResult becomes the dialog's, its Click handlers
        run, and the dialog closes with its DialogResult then. pump(the first dialog) runs at each
        Application.DoEvents. Returns the dialogs shown, as they are made (under: whether the first one's last line was
        up as this one came on top of it), and a list for the order of what happens."""
        clicks, forms = iter(clicks), []

        class Event(list):
            def __iadd__(self, handler):
                self.append(handler)
                return self

        class Control:
            def __init__(self):
                self.Controls = types.SimpleNamespace(Add=lambda item: self.items.append(item))
                self.items = []
                self.Visible = self.Enabled = True
                self.Click, self.FormClosing = Event(), Event()

        class Form(Control):
            disposed = False
            DialogResult = None

            def ShowDialog(self):
                # On top of the first dialog: whether the line below its buttons is up meanwhile.
                self.under = forms[0].items[0].items[-1].Visible if forms else None
                forms.append(self)
                panel, = self.items
                self.labels = [c.Text for c in panel.items if isinstance(c, Label) and c.Visible]
                self.shown = [c.Visible for c in panel.items]
                self.buttons = [c for c in panel.items if isinstance(c, Button)]
                for box in panel.items:
                    if isinstance(box, CheckBox):
                        box.Checked = delete
                click = next(clicks)
                for button in self.buttons:
                    if button.DialogResult == click:
                        self.DialogResult = click
                        for handler in button.Click:
                            handler(button, None)
                        return self.DialogResult
                return click

            def Dispose(self):
                self.disposed = True

        Label, Button, CheckBox = (type(name, (Control,), {}) for name in ("Label", "Button", "CheckBox"))
        names = types.SimpleNamespace(GrowAndShrink="grow", TopDown="down", Fill="fill")
        results = types.SimpleNamespace(**{name: name for name in ("OK", "Cancel", "Yes", "No", "Retry", "Ignore")})
        application = types.SimpleNamespace(DoEvents=lambda: pump and pump(forms[0]))
        forms_module = types.ModuleType("System.Windows.Forms")
        forms_module.__dict__.update(Form=Form, FlowLayoutPanel=Control, FlowDirection=names, Label=Label, Button=Button,
                                     CheckBox=CheckBox, DialogResult=results, DockStyle=names, AutoSizeMode=names,
                                     Application=application)
        system = types.ModuleType("System")
        system.Windows = types.ModuleType("System.Windows")
        system.Windows.Forms = forms_module
        self.enterContext(patch.dict(sys.modules, {"clr": MagicMock(), "System": system, "System.Windows": system.Windows,
                                                   "System.Windows.Forms": forms_module}))
        self.enterContext(patch.object(i18n, "current", return_value="zh"))
        return forms, []

    def test_worker_copies_go_where_they_are_allowed(self):
        # r-install S10: an update's copy stays in data/update; an uninstall's goes beside the folder it deletes.
        places = []

        def popen(args, cwd, env):
            places.append(Path(cwd))
            (Path(cwd) / "ready").touch()
            return MagicMock(**{"poll.return_value": None})

        with (patch.object(maintenance.shutil, "copytree"), patch.object(maintenance.shutil, "copyfile"),
              patch.object(maintenance.subprocess, "Popen", side_effect=popen)):
            maintenance.worker(self.root, "en", lines=[], names=[])
            maintenance.worker(self.root, "en", lines=[], stage="stage", success="")
        self.assertEqual([p.parent for p in places], [self.base, self.data / "update"])
        self.assertEqual([p.parent for p in places], [maintenance.worker_home(self.root, u) for u in (False, True)])

    @unittest.skipUnless(sys.platform == "win32", "the worker runs on Windows")
    def test_the_worker_goes_on_where_it_was_put(self):
        # The worker checks its own place by the rule maintenance.worker_home put it by (its own copy of the rule: it
        # cannot import swall). The copy maintenance.worker makes runs here as the detached pythonw would, once the
        # process that asked has ended: an update replaces the code and the apps entry shows it, an uninstall
        # deletes the program; each then hands its copy to be deleted.
        import _winapi
        import ctypes
        import runpy
        boxes, retired = [], []

        def popen(args, cwd=None, env=None, **kwargs):
            if Path(args[0]).name == "pythonw.exe":
                runpy.run_path(str(args[-1]), run_name="worker")["main"]()
            else:
                retired.append(Path(env["DB_WORK"]))   # remove_portable.retire
            return MagicMock(**{"poll.return_value": None})

        new = {name: content for name, content in self.files.items() if not name.startswith("runtime/")}
        new.update({"main.py": b"new", "swall/VERSION": b"1.1.0"})
        self.receipt(new)
        stage = self.data / "update/stage/x/new"
        for name, content in new.items():
            (stage / name).parent.mkdir(parents=True, exist_ok=True)
            (stage / name).write_bytes(content)
        values = dict(InstallLocation=str(self.root), DisplayVersion="1.0.0")
        os.chmod(self.root / "main.py", stat.S_IREAD)   # the update moves it aside, then deletes it
        with (patch("subprocess.Popen", side_effect=popen), patch("subprocess.run"),
              patch.object(_winapi, "OpenProcess", side_effect=OSError(0, "ended", None, 87)),
              patch.object(ctypes.windll.user32, "MessageBoxW",
                           side_effect=lambda window, text, title, flags: boxes.append(text) or 1),
              patch.dict(sys.modules, winreg=self.registry(values))):
            maintenance.worker(self.root, "en", lines=[], stage=str(stage), success="updated")
            self.assertEqual(boxes, ["updated"])
            self.assertFalse(stage.parent.exists())
            self.assertEqual(((self.root / "main.py").read_bytes(), values["DisplayVersion"]), (b"new", "1.1.0"))
            names, _, _ = maintenance.plan(self.root)
            self.readonly_clone(self.data / "groups/example/repo")
            os.chmod(self.root / "config.json", stat.S_IREAD)
            maintenance.worker(self.root, "en", lines=[], names=names)
        self.assertEqual(boxes, ["updated", "✓ " + str(self.root)])
        self.assertFalse(self.root.exists())
        self.assertEqual([p.parent for p in retired], [self.data / "update", self.base])

    @unittest.skipUnless(sys.platform == "win32", "the worker runs on Windows")
    def test_a_worker_that_fails_says_what_is_left_of_the_program(self):
        # Before it deletes anything: closed, and how to open it again. Once a part is deleted, opening it is no way
        # on: install it again; or finish the uninstall, while Uninstall.exe and all it runs are still there. The line
        # with the error names its step.
        import _winapi
        import ctypes
        import runpy
        boxes = []

        def popen(args, cwd=None, env=None, **kwargs):
            if Path(args[0]).name == "pythonw.exe":
                runpy.run_path(str(args[-1]), run_name="worker")["main"]()
            return MagicMock(**{"poll.return_value": None})

        cleanup = i18n.t("remove_app", "en") + " — " + i18n.t("remove_cleanup", "en")
        partly = i18n.t("remove_partly", "en")
        again = i18n.t("remove_again_here", "en", path=self.root / "Uninstall.exe")
        closed = "\n".join(maintenance.closed_lines(self.root, "en"))
        self.assertIn(str(self.root / "Dot Bridge.exe"), closed)
        outside = self.root / "../x"
        with self.assertRaises(TypeError) as broken:
            self.root / None   # a name that breaks off the deleting itself
        for refused, names, said, kept in (
                (OSError(0, "refused", None, 5), ["main.py"], f"{cleanup} [WinError 5] refused\n{closed}", True),
                (OSError(0, "ended", None, 87), ["../x", "main.py"], f"{cleanup} {outside}\n{partly}\n{again}", True),
                (OSError(0, "ended", None, 87), ["main.py", "../x"], f"{cleanup} {outside}\n{partly}", False),
                (OSError(0, "ended", None, 87), ["main.py", None], f"{cleanup} {broken.exception}\n{partly}", False)):
            (self.root / "main.py").write_bytes(b"old")
            with (self.subTest(names=names), patch("subprocess.Popen", side_effect=popen),
                  patch.object(_winapi, "OpenProcess", side_effect=refused),
                  patch.object(ctypes.windll.user32, "MessageBoxW",
                               side_effect=lambda window, text, title, flags: boxes.append(text) or 1)):
                maintenance.worker(self.root, "en", lines=["before"], names=names)
                self.assertEqual(boxes.pop(), "before\n" + said)
                self.assertEqual((self.root / "main.py").exists(), kept)
        self.assertEqual(boxes, [])

    def test_kept_backup_and_user_keys_never_stop_the_uninstall(self):
        # r-install M1 and S1 (taken back by the hooks line): a backup that differs from the settings is kept and
        # said; this installation's hook with a key the user added (a timeout) is taken back; the worker is reached.
        import install_snapshot
        folder = self.base / "workspace"
        path = folder / ".claude/settings.local.json"
        path.parent.mkdir(parents=True)
        entry = dict(type="command", command=install_snapshot.hook_command(self.root, folder), timeout=30)
        state.write_json(path, dict(hooks=dict(SessionStart=[dict(hooks=[entry])]),
                                    permissions=dict(allow=["Bash(ls)"])))
        backup = path.with_name("settings.local.json.bak")
        backup.write_text('{"permissions": {"allow": []}}', "utf-8")
        state.write_json(self.root / "config.json", dict(repos=[dict(workdir=str(folder))]))
        with (patch.object(maintenance, "stop"), patch.object(maintenance, "clean_entries", return_value=[]),
              patch.object(maintenance, "worker") as worker):
            self.assertEqual(maintenance.execute(self.root, "en", False, confirmed=True), [])
        worker.assert_called_once()
        self.assertEqual(state.read_json(path), dict(permissions=dict(allow=["Bash(ls)"])))
        self.assertTrue(backup.exists())
        self.assertTrue(any(str(backup) in line for line in worker.call_args.kwargs["lines"]))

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

    def test_started_on_the_old_venv_goes_on_with_the_bundled_python(self):
        # r-install S7: an older version's updater starts the new code with its venv; the first start must not run
        # there (its migration cannot delete the venv it runs on, and would show that as a failure).
        venv = self.root / "venv"
        (venv / "Scripts").mkdir(parents=True)
        # Should it go on here after all (the fix missing), nothing native is reached: the start-up steps are doubles.
        with (patch.object(sys, "prefix", str(venv)), patch.object(portable, "initialize") as initialize,
              patch.object(portable, "first_open"), patch.object(evergreen, "ensure", return_value=True),
              patch("swall.ghauth.cleanup_login"), patch("swall.migration_portable.first_start"),
              patch("subprocess.Popen") as popen):
            for args in (["open"], ["tray", "--autostart"]):
                with self.assertRaises(SystemExit) as done:
                    portable.prepare(self.root, args)
                self.assertEqual(done.exception.code, 0)
                self.assertEqual(popen.call_args.args[0],
                                 [str(self.root / "runtime/cpython/pythonw.exe"), "-IB", "main.py", *args])
                self.assertEqual(popen.call_args.kwargs["cwd"], self.root)
            initialize.assert_not_called()
        self.assertTrue(portable.in_old_environment(self.root) is False)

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
