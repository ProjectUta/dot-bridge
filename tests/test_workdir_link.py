"""A group's working folder linked, changed and unlinked after joining (the sidebar's working folder card).

Offline, on the group administration fixture: the folders are local clones whose origin names the group's
repository. Linking merges the Claude settings into .claude/settings.local.json and backs up what was there;
unlinking takes out what this installation merged, as uninstalling does when the groups are kept (BRIDGE_ME stays).
A failure changes neither the configuration nor the settings and says why in the interface language, with a code.
"""
import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import install_snapshot as installer
import main
from swall import groupadmin as admin, i18n, webui
from swall.gitio import Git
from swall.state import read_json, write_json
from tests.test_groupadmin import KEY, GroupAdminFixture

CJK = re.compile("[\u3000-\u303f\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]")
KANA = re.compile("[\u3040-\u30ff]")


def link_folder(directory, target):
    """directory becomes a link to target: a junction on Windows, a symbolic link elsewhere."""
    if sys.platform == "win32":
        from _winapi import CreateJunction
        CreateJunction(str(target), str(directory))
    else:
        directory.symlink_to(target, target_is_directory=True)


class WorkdirFixture(GroupAdminFixture):
    def setUp(self):
        super().setUp()
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))

    def api(self):
        return webui.Api(read_json(self.config), self.store, config_path=self.config)

    def clone(self, name, origin="https://github.com/Acme/chat.git"):
        """Another local folder whose origin names a repository: all a working folder is checked for."""
        folder = self.folder / name
        folder.mkdir()
        git = Git(folder, create_hooks=False)
        git.run("init", "-q")
        git.run("remote", "add", "origin", origin)
        return folder.resolve()

    def language(self, lang):
        path = self.store.data / "settings.json"
        write_json(path, dict(read_json(path, {}), language=lang))

    @staticmethod
    def hooks(settings):
        return [h["command"] for group in settings.get("hooks", {}).get("SessionStart", []) for h in group["hooks"]]

    def ours(self, folder):
        return installer.hook_command(self.config.parent.resolve(), folder)

    def entry(self):
        return next(r for r in read_json(self.config)["repos"] if r["key"] == KEY)


class LinkChangeUnlinkTests(WorkdirFixture):
    def test_modified_hook_and_backup_are_kept(self):
        self.add()
        work = self.work.repo.resolve()
        path = work / ".claude/settings.local.json"
        path.parent.mkdir()
        write_json(path, {"permissions": {"allow": ["Read"]}})
        admin.link_workdir(self.config, self.store, KEY, work)
        merged = read_json(path)
        merged["hooks"]["SessionStart"][0]["hooks"][0]["timeout"] = 90
        write_json(path, merged)
        backup = path.with_suffix(".json.bak")
        before = path.read_bytes(), backup.read_bytes()
        admin.unlink_workdir(self.config, self.store, KEY)
        self.assertEqual((path.read_bytes(), backup.read_bytes()), before)

    def test_link_change_and_unlink_write_and_take_back_the_settings(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        settings = work / ".claude/settings.local.json"
        settings.parent.mkdir()
        write_json(settings, {"permissions": {"allow": ["Read"]}})
        original = settings.read_bytes()
        self.assertNotIn("workdir", api.drawer_data()["groups"][0])

        # Link: the account and the session hook are merged in, the file as it was is the backup.
        result = api.client_link_workdir(KEY, "  " + str(work) + "  ")
        self.assertEqual((result["ok"], result["group"], result["workdir"], result["code"]),
                         (True, KEY, str(work), "linked"))
        self.assertEqual(result["project_folder"]["path"], str(work))
        merged = read_json(settings)
        self.assertEqual(merged["env"]["BRIDGE_ME"], "bob")
        self.assertEqual(self.hooks(merged), [self.ours(work)])
        self.assertEqual(merged["permissions"], {"allow": ["Read"]})
        self.assertEqual(settings.with_name("settings.local.json.bak").read_bytes(), original)
        self.assertEqual(self.entry()["workdir"], str(work))
        self.assertEqual(api.drawer_data()["groups"][0]["workdir"], str(work))
        self.assertEqual(api.client_groups()[0]["workdir"], str(work))

        # Change: the old folder loses the hook (BRIDGE_ME stays, the backup holding nothing else goes), the new one
        # gets both; it had no settings, so it has no backup.
        other = self.clone("second")
        self.assertEqual(api.client_link_workdir(KEY, str(other))["workdir"], str(other))
        self.assertEqual(read_json(settings), {"permissions": {"allow": ["Read"]}, "env": {"BRIDGE_ME": "bob"}})
        self.assertFalse(settings.with_name("settings.local.json.bak").exists())
        moved = other / ".claude/settings.local.json"
        self.assertEqual(self.hooks(read_json(moved)), [self.ours(other)])
        self.assertEqual(read_json(moved)["env"], {"BRIDGE_ME": "bob"})
        self.assertFalse(moved.with_name("settings.local.json.bak").exists())
        self.assertEqual(api.drawer_data()["groups"][0]["workdir"], str(other))

        # Unlink: the hook goes, BRIDGE_ME stays; the group has no working folder, in the window too.
        self.assertEqual({k: v for k, v in api.client_unlink_workdir(KEY).items() if k in ("ok", "code", "group", "workdir")},
                         dict(ok=True, code="unlinked", group=KEY, workdir=None))
        self.assertEqual(read_json(moved), {"env": {"BRIDGE_ME": "bob"}})
        self.assertIsNone(self.entry()["workdir"])
        self.assertNotIn("workdir", api.drawer_data()["groups"][0])
        self.assertEqual(read_json(settings), {"permissions": {"allow": ["Read"]}, "env": {"BRIDGE_ME": "bob"}})
        # Nothing linked: unlinking again changes nothing and succeeds.
        before = self.config.read_bytes()
        self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
        self.assertEqual(self.config.read_bytes(), before)

    def test_unlink_keeps_a_backup_with_more_than_our_items_and_hooks_of_the_user(self):
        self.add()
        work = self.work.repo.resolve()
        settings = work / ".claude/settings.local.json"
        admin.link_workdir(self.config, self.store, KEY, work)
        backup = settings.with_name("settings.local.json.bak")
        mine = {"type": "command", "command": "echo mine"}
        current = read_json(settings)
        current["hooks"]["SessionStart"].append({"hooks": [mine]})
        write_json(settings, current)
        backup.write_bytes(b'{"user": "older"}\n')
        self.assertEqual(admin.unlink_workdir(self.config, self.store, KEY)["workdir"], None)
        self.assertEqual(read_json(settings),
                         {"env": {"BRIDGE_ME": "bob"}, "hooks": {"SessionStart": [{"hooks": [mine]}]}})
        self.assertEqual(backup.read_bytes(), b'{"user": "older"}\n')

    def test_without_claude_only_the_configuration_changes(self):
        write_json(self.store.data / "settings.json", dict(ai_backend="none", ai_config_backend=None))
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        self.assertTrue(api.client_link_workdir(KEY, str(work))["ok"])
        self.assertFalse((work / ".claude").exists())
        self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
        self.assertFalse((work / ".claude").exists())
        self.assertIsNone(self.entry()["workdir"])

    def test_a_read_only_group_links_and_unlinks_too(self):
        self.push = False
        self.assertEqual(self.add()["status"], "只读加入")
        api = self.api()
        work = self.work.repo.resolve()
        self.assertEqual(api.client_link_workdir(KEY, str(work))["workdir"], str(work))
        row = api.drawer_data()["groups"][0]
        self.assertEqual((row["readonly"], row["workdir"]), (True, str(work)))
        self.assertTrue(read_json(work / ".claude/settings.local.json")["env"]["BRIDGE_ME"])
        self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
        self.assertNotIn("workdir", api.drawer_data()["groups"][0])

    def test_a_folder_that_is_gone_is_unlinked_from_the_configuration(self):
        self.add()
        other = self.clone("second")
        admin.link_workdir(self.config, self.store, KEY, other)
        other.rename(self.folder / "moved")
        self.assertTrue(self.api().client_unlink_workdir(KEY)["ok"])
        self.assertIsNone(self.entry()["workdir"])
        self.assertTrue((self.folder / "moved/.claude/settings.local.json").exists())

    def test_the_command_line_change_unlinks_the_old_folder_as_the_window_does(self):
        self.add()
        work = self.work.repo.resolve()
        other = self.clone("second")
        with patch.object(main, "ROOT", self.config.parent):
            for folder in (work, other):
                self.assertEqual(main.main(["link-workdir", KEY, str(folder)]), 0)
        self.assertEqual(read_json(work / ".claude/settings.local.json"), {"env": {"BRIDGE_ME": "bob"}})
        self.assertEqual(self.entry()["workdir"], str(other))


class FailureTests(WorkdirFixture):
    def assert_failed(self, result, code, zh):
        self.assertIs(result["ok"], False, result)
        self.assertEqual(result.get("code"), code, result)
        self.assertEqual(result["error"], zh)

    def test_each_reason_has_its_code_and_changes_nothing(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        (work / "sub").mkdir()
        mismatch = self.clone("other-repo", "https://github.com/demo/proj.git")
        install = self.config.parent
        Git(install, create_hooks=False).run("init", "-q")
        Git(install, create_hooks=False).run("remote", "add", "origin", "https://github.com/acme/chat")
        cases = [
            (str(self.folder / "missing"), "workdir_invalid", "找不到该文件夹"),
            (str(work / "project.txt"), "workdir_invalid", "找不到该文件夹"),
            (str(work / "sub"), "workdir_invalid", "请选择 Git 工作树根目录"),
            (work.anchor, "workdir_invalid", "工作目录不能是用户主目录或磁盘根目录"),
            (str(admin.ROOT / "docs"), "workdir_overlap", "工作目录不能与 Dot Bridge 安装目录重叠"),
            (str(install), "workdir_overlap", "工作目录不能与 Dot Bridge 数据目录重叠"),
            (str(mismatch), "workdir_mismatch", "工作目录的 origin 与群组不符"),
        ]
        before = self.config.read_bytes()
        for folder, code, zh in cases:
            with self.subTest(folder=folder):
                self.assert_failed(api.client_link_workdir(KEY, folder), code, zh)
        with patch.object(Path, "home", return_value=work):
            self.assert_failed(api.client_link_workdir(KEY, str(work)), "workdir_invalid", "工作目录不能是用户主目录或磁盘根目录")
        for folder in ("", "relative/folder", None, 3, str(work) + "\x07"):
            with self.subTest(folder=folder):
                self.assert_failed(api.client_link_workdir(KEY, folder), "workdir_invalid",
                                   i18n.t("workdir_invalid", "zh"))
        for group in ("demo/none", None):
            result = api.client_link_workdir(group, str(work))
            self.assertEqual((result["ok"], result["error"]), (False, i18n.t("missing_repo", "zh")))
            self.assertEqual(api.client_unlink_workdir(group)["error"], i18n.t("missing_repo", "zh"))
        self.assertEqual(self.config.read_bytes(), before)
        self.assertFalse((work / ".claude").exists())

    def test_another_groups_folder_overlaps(self):
        self.add()
        config = read_json(self.config)
        other = self.clone("second")
        config["repos"].append(dict(key="demo/proj", github="demo/proj", path=str(self.folder / "elsewhere"),
                                    workdir=str(other), me="alice", branch="main", scope="bridge"))
        write_json(self.config, config)
        api = self.api()
        nested = self.clone("second/inner")
        for folder in (other, nested):
            self.assert_failed(api.client_link_workdir(KEY, str(folder)), "workdir_overlap", "路径与其他群组的目录重叠")
        # Joining checks the same rules (one set of rules for a working folder).
        with self.assertRaises(ValueError) as caught:
            admin._check_locations(self.store, config["repos"], admin.clone_path(self.store, KEY), other,
                                   current=config["repos"][0])
        self.assertEqual(caught.exception.ui_code, "workdir_overlap")

    def test_settings_that_cannot_be_read_stop_link_and_unlink_while_they_hold_our_hook(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        settings = work / ".claude/settings.local.json"
        settings.parent.mkdir()
        settings.write_bytes(b"{bad")
        before = self.config.read_bytes()
        self.assert_failed(api.client_link_workdir(KEY, str(work)), "workdir_settings",
                           "Claude 设置无法自动合并，请检查 settings.local.json")
        self.assertEqual((settings.read_bytes(), self.config.read_bytes()), (b"{bad", before))
        self.assertFalse(settings.with_name("settings.local.json.bak").exists())

        settings.unlink()
        self.assertTrue(api.client_link_workdir(KEY, str(work))["ok"])
        linked, merged = self.config.read_bytes(), settings.read_bytes()
        self.assertIn(self.ours(work).encode(), merged)
        # Our hook is still in them: cut short, not an object, a number JSON does not have, cut short with "\/".
        for bad in (merged[:-4], b"[" + merged + b"]", merged.replace(b'"env"', b'"n": NaN, "env"', 1),
                    merged.replace(b"/", b"\\/")[:-4]):
            with self.subTest(bad=bad[-12:]):
                settings.write_bytes(bad)
                self.assert_failed(api.client_unlink_workdir(KEY), "workdir_settings",
                                   "Claude 设置无法自动清理，请检查 settings.local.json")
                self.assertEqual((settings.read_bytes(), self.config.read_bytes()), (bad, linked))
        # Nor to another folder: the old one cannot be cleaned up, so nothing changes.
        other = self.clone("second")
        self.assert_failed(api.client_link_workdir(KEY, str(other)), "workdir_settings",
                           "Claude 设置无法自动清理，请检查 settings.local.json")
        self.assertFalse((other / ".claude").exists())
        self.assertEqual(self.config.read_bytes(), linked)

    def test_settings_without_our_hook_never_stop_unlink_or_change(self):
        # Nothing of ours was written there (no Claude when it was linked), or it is gone: whatever the user keeps in
        # .claude, a file that does not parse or a link, unlinking and changing go ahead and leave it byte for byte.
        write_json(self.store.data / "settings.json", dict(ai_backend="none", ai_config_backend=None))
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        other = self.clone("second")
        claude = work / ".claude"
        settings = claude / "settings.local.json"
        backup = claude / "settings.local.json.bak"
        claude.mkdir()
        same = b'{"permissions": {}}\n'
        # The second: a backup the same as the settings is the user's here, not one the installer left; it stays.
        for files in ({settings: b"{users own, broken"}, {settings: same, backup: same}):
            with self.subTest(files=sorted(path.name for path in files)):
                for path, content in files.items():
                    path.write_bytes(content)
                self.assertTrue(api.client_link_workdir(KEY, str(work))["ok"])
                self.assertEqual({k: v for k, v in api.client_unlink_workdir(KEY).items() if k in ("ok", "code", "group", "workdir")},
                         dict(ok=True, code="unlinked", group=KEY, workdir=None))
                self.assertIsNone(self.entry()["workdir"])
                self.assertTrue(api.client_link_workdir(KEY, str(work))["ok"])
                self.assertEqual(api.client_link_workdir(KEY, str(other))["workdir"], str(other))
                self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
                self.assertEqual({path: path.read_bytes() for path in claude.iterdir()}, files)
                for path in files:
                    path.unlink()

        # .claude a link to settings kept elsewhere: not ours, so it stays as it is; holding our hook, it stops both.
        claude.rmdir()
        shared = self.folder / "shared-claude"
        shared.mkdir()
        (shared / "settings.local.json").write_bytes(same)
        link_folder(claude, shared)
        try:
            self.assertTrue(api.client_link_workdir(KEY, str(work))["ok"])
            self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
            self.assertTrue(api.client_link_workdir(KEY, str(work))["ok"])
            self.assertEqual(api.client_link_workdir(KEY, str(other))["workdir"], str(other))
            self.assertEqual([(path.name, path.read_bytes()) for path in shared.iterdir()],
                             [("settings.local.json", same)])
            self.assertTrue(api.client_link_workdir(KEY, str(work))["ok"])
            hook = {"type": "command", "command": self.ours(work)}
            write_json(shared / "settings.local.json", {"hooks": {"SessionStart": [{"hooks": [hook]}]}})
            ours, linked = (shared / "settings.local.json").read_bytes(), self.config.read_bytes()
            for result in (api.client_unlink_workdir(KEY), api.client_link_workdir(KEY, str(other))):
                self.assert_failed(result, "workdir_settings", "Claude 设置无法自动清理，请检查 settings.local.json")
            self.assertEqual(((shared / "settings.local.json").read_bytes(), self.config.read_bytes()), (ours, linked))
        finally:
            claude.unlink() if claude.is_symlink() else os.rmdir(claude)

        # With Claude: our hook went in, then the user wrote over the file; nothing of ours is left to take out.
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
        self.assertTrue(api.client_link_workdir(KEY, str(work))["ok"])
        self.assertIn(self.ours(work).encode(), settings.read_bytes())
        settings.write_bytes(b"{bad")
        self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
        self.assertEqual((settings.read_bytes(), backup.exists()), (b"{bad", False))

    def test_a_failed_write_puts_the_settings_back(self):
        self.add()
        work = self.work.repo.resolve()
        settings = work / ".claude/settings.local.json"
        settings.parent.mkdir()
        write_json(settings, {"user": "keep"})
        original = settings.read_bytes()
        with patch.object(admin, "write_json", side_effect=PermissionError), self.assertRaises(PermissionError):
            admin.link_workdir(self.config, self.store, KEY, work)
        self.assertEqual(settings.read_bytes(), original)
        self.assertFalse(settings.with_name("settings.local.json.bak").exists())
        admin.link_workdir(self.config, self.store, KEY, work)
        linked, backup = settings.read_bytes(), settings.with_name("settings.local.json.bak").read_bytes()
        with patch.object(admin, "write_json", side_effect=PermissionError), self.assertRaises(PermissionError):
            admin.unlink_workdir(self.config, self.store, KEY)
        self.assertEqual(settings.read_bytes(), linked)
        self.assertEqual(settings.with_name("settings.local.json.bak").read_bytes(), backup)
        self.assertEqual(self.entry()["workdir"], str(work))

    def test_the_reasons_in_english_and_japanese(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        mismatch = self.clone("other-repo", "https://github.com/demo/proj.git")
        settings = work / ".claude/settings.local.json"
        for lang in ("en", "ja"):
            self.language(lang)
            rows = [api.client_link_workdir(KEY, str(self.folder / "missing")),
                    api.client_link_workdir(KEY, work.anchor),
                    api.client_link_workdir(KEY, str(work / ".git")),
                    api.client_link_workdir(KEY, str(admin.ROOT / "docs")),
                    api.client_link_workdir(KEY, str(mismatch)),
                    api.client_link_workdir(KEY, "relative"),
                    api.client_link_workdir("demo/none", str(work))]
            settings.parent.mkdir(exist_ok=True)
            settings.write_bytes(b"{bad")
            rows.append(api.client_link_workdir(KEY, str(work)))
            settings.unlink()
            self.assertTrue(api.client_link_workdir(KEY, str(work))["ok"])
            settings.write_bytes(settings.read_bytes()[:-4])   # our hook still in it, no longer JSON
            rows.append(api.client_unlink_workdir(KEY))
            settings.unlink()
            self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
            for row in rows:
                with self.subTest(lang=lang, error=row.get("error")):
                    self.assertIs(row["ok"], False)
                    self.assertIsNone(CJK.search(row["error"]) if lang == "en" else None, row["error"])
                    if lang == "ja":
                        self.assertRegex(row["error"], KANA)
            self.assertEqual([row.get("code") for row in rows],
                             ["workdir_invalid", "workdir_invalid", "workdir_invalid", "workdir_overlap",
                              "workdir_mismatch", "workdir_invalid", None, "workdir_settings", "workdir_settings"])


class ChooseFolderTests(WorkdirFixture):
    def test_the_picker_opens_where_the_field_points_and_only_returns_a_folder(self):
        binding = MagicMock()
        api = self.api()
        api._window = Mock()
        dialog = api._window.create_file_dialog
        work = self.work.repo.resolve()
        before = self.config.read_bytes()
        with patch.dict(sys.modules, {"webview": binding}):
            dialog.return_value = None
            self.assertEqual(api.client_choose_workdir(str(work)), {"path": None})
            dialog.assert_called_once_with(binding.FileDialog.FOLDER, directory=str(work))
            for start in (None, "", "relative", str(self.folder / "missing"), str(work / "project.txt"), 3):
                with self.subTest(start=start):
                    api.client_choose_workdir(start)
                    dialog.assert_called_with(binding.FileDialog.FOLDER, directory=str(self.config.parent.resolve()))
            write_json(self.store.data / "settings.json",
                       dict(read_json(self.store.data / "settings.json"), default_workdir=str(self.folder)))
            api.client_choose_workdir()
            dialog.assert_called_with(binding.FileDialog.FOLDER, directory=str(self.folder))
            dialog.return_value = (str(work),)
            self.assertEqual(api.client_choose_workdir(), {"path": str(work)})
            picks = ((".",), (str(self.folder / "missing"),), (str(work / "project.txt"),), (str(work), str(work)))
            for picked in picks:
                with self.subTest(picked=picked):
                    dialog.return_value = picked
                    self.assertIs(api.client_choose_workdir()["ok"], False)
            # A picker that cannot open: none of its own words (a .NET or Cocoa message); the card has its sentence.
            dialog.side_effect = RuntimeError("System.Runtime.InteropServices.COMException")
            for lang in ("zh", "en"):
                self.language(lang)
                self.assertEqual(api.client_choose_workdir(), {"ok": False})
            # The setup wizard's picker raises it as before.
            with self.assertRaisesRegex(RuntimeError, "COMException"):
                webui._choose_folder(api)
        self.assertEqual(self.config.read_bytes(), before)
        self.assertFalse((work / ".claude").exists())

    def test_the_methods_are_exposed_to_the_sidebar(self):
        for name in ("client_link_workdir", "client_unlink_workdir", "client_choose_workdir"):
            self.assertIn(name, webui._METHODS)
        self.assertEqual(webui._METHODS.count("client_choose_workdir"), 1)


def load_tests(loader, standard_tests, pattern):
    """Only the tests defined in this module, not the ones its fixture classes inherit."""
    suite = unittest.TestSuite()
    for case in (LinkChangeUnlinkTests, FailureTests, ChooseFolderTests):
        suite.addTests(case(name) for name in sorted(vars(case)) if name.startswith("test_"))
    return suite
