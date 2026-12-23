"""Portable lifecycle tests never access native integration locations."""
import hashlib
import os
import json
from pathlib import Path
import stat
import tempfile
import sys
import unittest
from unittest.mock import MagicMock, patch

from swall import locations, maintenance, portable, remove_portable as replace
from swall import startup
from swall import evergreen, i18n, registration, state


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

    def test_remove_readonly_tree_and_file_without_following_links(self):
        self.readonly_clone(self.data / "groups/example/repo")
        os.chmod(self.root / "config.json", stat.S_IREAD)
        outside = self.base / "outside"
        sentinel = self.readonly_clone(outside)
        link = self.data / "nested"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside), str(link))
            with self.assertRaises(OSError):
                replace.rmtree(link / ".git")
            with self.assertRaises(OSError):
                replace.unlink(link / sentinel.relative_to(outside))
        else:
            link.symlink_to(outside, target_is_directory=True)
        self.assertTrue(replace.remove(self.root, ["data/nested/.git"]))
        self.assertEqual(replace.remove(self.root, ["data", "config.json"]), [])
        self.assertFalse(self.data.exists())
        self.assertFalse((self.root / "config.json").exists())
        self.assertEqual(sentinel.read_bytes(), b"object")
        self.assertFalse(sentinel.stat().st_mode & stat.S_IWRITE)

    @unittest.skipUnless(os.name == "nt", "Windows read-only attributes")
    def test_readonly_hard_link_does_not_change_outside_file(self):
        outside = self.readonly_clone(self.base / "outside")
        alias = self.data / "alias"
        alias.hardlink_to(outside)
        self.assertTrue(replace.remove(self.root, ["data"]))
        self.assertFalse(outside.stat().st_mode & stat.S_IWRITE)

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

    def test_leave_choices_before_any_cleanup(self):
        repos = [dict(github="demo/" + name, path="./" + name, me="Me", branch="main")
                 for name in ("one", "two", "three", "read", "old", "protocol", "gone")]
        repos[3]["readonly"] = True
        state.write_json(self.root / "config.json", dict(repos=repos))
        state.write_json(self.data / "state.json", dict(repos={
            "demo/old": dict(scan_inputs=dict(readonly=True)), "demo/protocol": dict(protocol_readonly=True)}))
        events = []

        def leave(config, repo, store, kind, **kwargs):
            events.append((repo["github"], kind))
            if repo["github"] == "demo/two" and events.count(("demo/two", kind)) == 1:
                raise RuntimeError("offline")
            return "@ failed"

        for choice in ("cancel", "retry", "skip", None):
            events.clear()
            def ask(errors):
                events.append("ask")
                self.assertIn("demo/two", str(errors))
                self.assertIn("offline", str(errors))
                return choice

            with (self.subTest(choice=choice), patch("swall.gitio.Git") as git,
                  patch("subprocess.run") as launch,
                  patch("swall.farewell.farewell", side_effect=leave),
                  patch.object(maintenance, "stop", lambda data: events.append("stop")),
                  patch.object(maintenance, "clean_rules", lambda root: events.append("rules")),
                  patch.object(maintenance, "clean_entries", lambda root: events.append("links") or []),
                  patch.object(maintenance, "worker", side_effect=lambda *a, **kw: events.append("worker")) as worker):
                def contracts(folder):
                    platform = "已退出（2026-01-01）" if Path(folder).name == "gone" else "Mac"
                    return f"## 成员名单\n| GitHub 用户名 | 平台 |\n| --- | --- |\n| Me | {platform} |\n".encode()
                git.side_effect = lambda folder, **kw: MagicMock(**{"contracts.return_value": contracts(folder)})
                lines = maintenance.execute(self.root, "en", True, confirmed=True, leave=choice is not None, ask=ask)
                expected = ["stop"]
                if choice:
                    expected += [("demo/one", "leave"), ("demo/two", "leave"), ("demo/three", "leave"), "ask"]
                if choice == "retry":
                    expected.append(("demo/two", "leave"))
                if choice == "cancel":
                    self.assertIn("Left group demo/one", lines)
                    self.assertIn("Left group demo/three", lines)
                    self.assertNotIn("Left group demo/two", lines)
                    self.assertIn("cancel", str(lines).lower())
                    launch.assert_called_once()
                    self.assertEqual(launch.call_args.args[0][0], self.root / "Dot Bridge.exe")
                    self.assertEqual(launch.call_args.args[0][1], "--updated")
                    self.assertRegex(launch.call_args.args[0][2], "^[0-9a-f]{32}$")
                    self.assertEqual(launch.call_args.kwargs["cwd"], self.root)
                    self.assertTrue(launch.call_args.kwargs["check"])
                    self.assertNotIn("closed", str(lines))
                else:
                    launch.assert_not_called()
                    summary = worker.call_args.kwargs["lines"]
                    self.assertEqual("Still a member of demo/two" in summary, choice == "skip")
                    expected += ["rules", "links", "worker"]
                    self.assertEqual(lines, [])
                self.assertEqual(events, expected)

    def test_cancel_when_restart_fails_and_worker_start_failure(self):
        with (patch.object(maintenance, "stop"), patch.object(maintenance, "clean_rules"),
              patch.object(maintenance, "clean_entries"), patch.object(maintenance, "worker", side_effect=OSError("busy")),
              patch.object(maintenance, "_leave_before_cleanup", return_value=False),
              patch("subprocess.run", side_effect=OSError("missing")) as launch):
            for leave in (True, False):
                with self.subTest(leave=leave):
                    lines = maintenance.execute(self.root, "zh", False, confirmed=True, leave=leave)
                    self.assertIn("Dot Bridge 已关闭，请重新打开", str(lines))
                    if not leave:
                        self.assertIn(i18n.t("remove_app", "zh") + " — " + i18n.t("remove_cleanup", "zh") + " busy", lines)
            launch.assert_called_once()

    def test_skip_button_explains_membership(self):
        for lang, member, uninstall in (("zh", "成员", "卸载"), ("en", "member", "uninstall"),
                                        ("ja", "メンバー", "アンインストール")):
            label = i18n.t("remove_skip", lang).lower()
            self.assertIn(member, label)
            self.assertIn(uninstall, label)

    def test_leave_checkbox_uses_only_eligible_groups_and_starts_unchecked(self):
        forms = MagicMock()
        forms.Form.return_value.ShowDialog.return_value = forms.DialogResult.Cancel
        with patch.dict(sys.modules, {"clr": MagicMock(), "System.Windows.Forms": forms}):
            for readonly in (True, False):
                repo = dict(github="demo/chat", path="./missing", me="Me", branch="main", readonly=readonly)
                state.write_json(self.root / "config.json", dict(repos=[repo]))
                boxes = [MagicMock(), MagicMock()]
                forms.CheckBox.side_effect = list(boxes)
                with (patch("swall.gitio.Git", side_effect=OSError("missing")),
                      patch.object(i18n, "current", return_value="zh")):
                    self.assertEqual(maintenance.uninstall(self.root), 0)
                box, = [b for b in boxes if b.Text == "同时退出所有群，并通知群友"]
                self.assertIs(box.Enabled, not readonly)
                self.assertIs(box.Checked, False)

    def test_leave_failure_dialog_choices(self):
        forms = MagicMock()
        form = forms.Form.return_value
        form.Width = form.ClientSize.Width = 400
        forms.FlowLayoutPanel.return_value.PreferredSize.Width = 300
        boxes = [MagicMock(), MagicMock()]
        forms.CheckBox.side_effect = list(boxes)
        results = iter((forms.DialogResult.Retry, forms.DialogResult.Ignore, forms.DialogResult.Cancel))

        def show():
            if not boxes[0].Checked:
                boxes[0].Checked = True
                return forms.DialogResult.OK
            return next(results)

        form.ShowDialog.side_effect = show
        with (patch.dict(sys.modules, {"clr": MagicMock(), "System.Windows.Forms": forms}),
              patch.object(maintenance, "ctypes"), patch.object(maintenance, "can_leave", return_value=True),
              patch.object(i18n, "current", return_value="zh"),
              patch.object(maintenance, "execute", return_value=[]) as execute):
            self.assertEqual(maintenance.uninstall(self.root), 0)
            self.assertIs(execute.call_args.kwargs["leave"], True)
            ask = execute.call_args.kwargs["ask"]
            for expected in ("retry", "skip", "cancel"):
                self.assertEqual(ask(["demo/chat — offline"]), expected)
                self.assertEqual(forms.TextBox.return_value.Text, "demo/chat — offline")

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
            lines = maintenance.execute(self.root, "en", True, confirmed=True)
            self.assertIn("busy", str(lines))
            self.assertIn("Dot Bridge is closed", str(lines))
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
            locked = OSError("locked")
            locked.kept = [r"X:\Start Menu\Dot Bridge.lnk"]
            maintenance.clean_entries.side_effect = locked
            lines = maintenance.execute(self.root, "en", False, confirmed=True)
            self.assertEqual(worker.call_count, 1)
            self.assertEqual(lines[-1], i18n.t("remove_again", "en"))
            self.assertIn("✓ " + i18n.t("remove_hooks", "en"), lines)
            self.assertIn(i18n.t("remove_kept_link", "en", path=r"X:\Start Menu\Dot Bridge.lnk"), lines)

    def test_dialog_says_what_uninstalling_does(self):
        # r-install S3: no group is told by default; the temporary copy's place (S10); letters not pushed yet go with data/.
        lines = maintenance.dialog_lines(self.root, "en", ["example/group"])
        self.assertIn(i18n.t("remove_no_notice", "en"), lines)
        self.assertIn(i18n.t("remove_worker", "en", folder=self.base), lines)
        self.assertIn("example/group", lines)
        self.assertFalse(any("pushed" in line for line in lines))
        # The step that removes the entries says it clears the old keys in the Credential Manager too (clean_vault);
        # leaving a group is said as the glossary says it.
        for language, vault in (("zh", "凭据管理器"), ("en", "Credential Manager"), ("ja", "資格情報マネージャー")):
            self.assertIn(vault, i18n.t("remove_links", language))
        self.assertIn("退出群", i18n.t("remove_no_notice", "zh"))
        # Letters: the compose tasks; read receipts and device messages wait in the outbox too, not as letters.
        state.write_json(self.data / "state.json", dict(outbox={
            "a": dict(kind="compose"), "b": dict(kind="compose", status="failed"), "c": dict(kind="read"),
            "d": dict(kind="device")}))
        self.assertEqual(maintenance.dialog_lines(self.root, "en", [])[-1], i18n.tn("remove_outbox", 2, "en"))
        state.write_json(self.data / "state.json", dict(outbox={"c": dict(kind="read")}))
        self.assertFalse(any("pushed" in line for line in maintenance.dialog_lines(self.root, "en", [])))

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
        os.chmod(self.root / "main.py", stat.S_IREAD)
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
            maintenance.worker(self.root, "en", lines=[], names=["../outside"])
            failure = boxes.pop()
            self.assertIn("Dot Bridge is closed", failure)
            self.assertIn(i18n.t("remove_app", "en") + " — " + i18n.t("remove_cleanup", "en"), failure)
            retired.pop()
            self.readonly_clone(self.data / "groups/example/repo")
            os.chmod(self.root / "config.json", stat.S_IREAD)
            maintenance.worker(self.root, "en", lines=[], names=names)
        self.assertEqual(boxes, ["updated", "✓ " + str(self.root)])
        self.assertFalse(self.root.exists())
        self.assertEqual([p.parent for p in retired], [self.data / "update", self.base])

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
