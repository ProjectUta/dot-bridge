"""What this installation writes into a working folder for Claude Code (swall.hooks), on real Git repositories.

The settings file and its backup never show in `git status` (the repository's own exclude file, also for a linked
worktree), a file Git tracks is never written into, and linking, turning the reminder off and on, changing the
folder, leaving the group, upgrading, switching the analysis backend and uninstalling all go through one record
(data/hook_folders.json): nothing is left behind, nothing is doubled, no hook is added without the user, and a
hook written with another spelling of the install folder is still taken back. The hook does nothing and succeeds
once its installation is gone. The readers of BRIDGE_ME read the file it is written to.
"""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import install_snapshot as installer
from swall import backends, farewell, hooks
from swall.gitio import Git
from swall.scan import _local_identity_warning
from swall.state import read_json, write_json
from tests.test_groupadmin import KEY, add_command
from tests.test_workdir_link import WorkdirFixture, link_folder

OURS = ["/.claude/settings.local.json", "/.claude/settings.local.json.bak"]
# The first of them named by itself in what a program says: off Windows the path of the settings file ends in it too.
OUR_LINE = re.compile(r"(?<![^\s(（])" + re.escape(OURS[0]))


class HookFixture(WorkdirFixture):
    def setUp(self):
        super().setUp()
        self.root = self.config.parent.resolve()
        # The temporary workspace can be inside the source tree, alongside the fixture's installation.
        self.enterContext(patch("swall.groupadmin.ROOT", self.root))
        # Uninstall checks for a legacy startup shortcut under the test user's profile.
        self.enterContext(patch.dict(os.environ, APPDATA=str(self.folder / "home/AppData/Roaming")))

    def status(self, folder):
        """What `git status` shows of folder, with no global or system configuration (Dot Bridge's own Git
        environment), so that a global ignore of this computer cannot hide anything."""
        return Git(folder, create_hooks=False).text("status", "--porcelain", "--untracked-files=all")

    @staticmethod
    def exclude_file(folder):
        path = Path(Git(folder, create_hooks=False).text("rev-parse", "--git-path", "info/exclude"))
        return path if path.is_absolute() else folder / path

    def exclude(self, folder):
        path = self.exclude_file(folder)
        return path.read_bytes() if path.is_file() else None

    def commands(self, folder):
        settings = folder / ".claude/settings.local.json"
        return self.hooks(read_json(settings)) if settings.exists() else []

    def rows(self):
        return read_json(hooks.registry(self.root), {"folders": []})["folders"]

    @staticmethod
    def written(folder):
        """Whether anything of the settings is in folder (an empty .claude folder left behind is not)."""
        return any((folder / name).exists() for name in hooks.FILES)


class LegacySwitchTests(HookFixture):
    def setUp(self):
        super().setUp()
        self.wd = self.work.repo.resolve()
        config = read_json(self.config)
        config["repos"] = [dict(key=KEY, github=KEY, name="chat", scope="repo", path=str(self.wd),
                                me="bob", branch="main")]
        write_json(self.config, config)
        self.original = self.config.read_bytes()
        # Restoring the installation brought back the registry but not the working folder's settings.
        self.settings.parent.mkdir()
        write_json(self.settings, {})
        hooks.install(self.root, self.wd, "bob", group=KEY)
        self.settings.unlink()
        self.settings.with_suffix(".json.bak").unlink(missing_ok=True)
        self.assertIn(OURS[0], self.rows()[0]["existed"])
        self.client = self.api()

    def switch(self, on):
        group = self.client.drawer_data()["groups"][0]
        self.assertNotIn("workdir", group)
        self.assertEqual(group["legacy_hook_folder"], str(self.wd))
        return self.client.client_link_workdir(KEY, group["legacy_hook_folder"], True, on, None, True)

    def test_legacy_clone_rebind_takes_back_hooks_and_delivery(self):
        self.assertTrue(self.switch(True)["session_hooks"])
        other = self.clone("second")
        with patch("swall.handoff.withdraw_folder") as withdraw:
            result = self.client.client_link_workdir(KEY, str(other), True, True)
        self.assertTrue(result["ok"], result)
        self.assertFalse(self.commands(self.wd))
        withdraw.assert_any_call(self.store, self.wd, group=None)

    def test_only_explicit_on_restores_missing_file_or_entry(self):
        hooks.startup(self.root, read_json(self.config), self.store.data)
        self.assertFalse(self.settings.exists())
        self.assertFalse(self.client.client_workdir_candidates(KEY)["session_hooks"])
        self.assertTrue(self.switch(True)["session_hooks"])
        self.assertEqual(self.commands(self.wd), [self.ours(self.wd)])
        row, = self.rows()
        self.assertTrue(row["on"] and row["merged"])
        self.assertNotIn(OURS[0], row.get("existed", []))
        write_json(self.settings, {"permissions": {"allow": ["Read"]}})
        hooks.startup(self.root, read_json(self.config), self.store.data)
        self.assertFalse(self.commands(self.wd))
        self.assertTrue(self.switch(True)["session_hooks"])
        self.assertEqual(self.commands(self.wd), [self.ours(self.wd)])
        self.assertEqual(read_json(self.settings)["permissions"], {"allow": ["Read"]})
        self.assertEqual(self.config.read_bytes(), self.original)

    def test_off_with_no_file_clears_record_and_can_be_turned_back_on(self):
        self.assertIs(self.switch(False)["session_hooks"], False)
        self.assertFalse(self.settings.exists())
        self.assertFalse(any(row.get("on") or row.get("merged") for row in self.rows()))
        self.assertTrue(self.switch(True)["session_hooks"])
        self.assertTrue(self.client.client_workdir_candidates(KEY)["session_hooks"])
        self.assertEqual(self.config.read_bytes(), self.original)

    def test_the_wizard_offers_the_tick_of_a_folder_to_link_not_the_clones(self):
        # The card is about the clone, which has no hook now; the wizard's row, about another folder to link: on, as
        # the analysis backend is Claude.
        self.assertFalse(self.client.client_workdir_candidates(KEY)["session_hooks"])
        row, = self.client.client_group_project_folders()
        self.assertEqual((row["linked"], row["session_hooks"]), (False, True))

    def test_write_failure_returns_message_and_rolls_back(self):
        self.language("en")
        before = self.rows()
        write = installer.write_settings_file

        def fail(path, content):
            if path == self.settings:
                raise PermissionError("private detail")
            return write(path, content)

        with patch.object(installer, "write_settings_file", fail):
            result = self.switch(True)
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "workdir_settings")
        self.assertIn("write permissions", result["error"])
        self.assertNotIn("private detail", result["error"])
        self.assertFalse(self.settings.exists())
        self.assertEqual(self.rows(), before)

    def test_unreadable_registry_cannot_silently_lose_a_switch_change(self):
        hooks.registry(self.root).write_bytes(b"{")
        for on in (True, False):
            result = self.switch(on)
            self.assertFalse(result["ok"])
            self.assertIn("hook_folders.json", result["error"])
        self.assertFalse(self.settings.exists())

    def test_legacy_switch_cannot_link_a_folder_or_override_explicit_unlink(self):
        self.assertFalse(self.client.client_link_workdir(KEY, str(self.wd), True, True)["ok"])
        other = self.clone("other")
        self.assertFalse(self.client.client_link_workdir(KEY, str(other), True, True, None, True)["ok"])
        config = read_json(self.config)
        config["repos"][0]["workdir"] = None
        write_json(self.config, config)
        self.assertFalse(self.client.client_link_workdir(KEY, str(self.wd), True, True, None, True)["ok"])
        self.assertNotIn("legacy_hook_folder", self.api().drawer_data()["groups"][0])
        self.assertFalse(self.settings.exists())
        self.assertFalse(self.written(other))


class LifecycleTests(HookFixture):
    def test_link_off_on_leave_never_show_in_git_and_leave_nothing(self):
        self.push = False   # leaving only removes the group from this device
        self.add()
        write_json(self.store.data / "settings.json", dict(project_instructions=False))   # the hook alone
        api = self.api()
        work = self.work.repo.resolve()
        self.assertEqual(self.status(work), "")
        excluded = self.exclude(work)

        # Linked with the reminder: the hook and BRIDGE_ME are in, Git ignores both files, the folder is recorded.
        result = api.client_link_workdir(KEY, str(work), True, True)
        self.assertEqual({k: result[k] for k in ("ok", "group", "workdir", "session_hooks")},
                         dict(ok=True, group=KEY, workdir=str(work), session_hooks=True))
        self.assertEqual(self.commands(work), [self.ours(work)])
        self.assertEqual(read_json(work / ".claude/settings.local.json")["env"], {"BRIDGE_ME": "bob"})
        self.assertEqual(self.status(work), "")
        lines = self.exclude(work).decode().splitlines()
        self.assertEqual(lines[-3:], [hooks.COMMENT, *OURS])
        self.assertEqual(self.exclude(work)[:len(excluded or b"")], excluded or b"")
        self.assertEqual([r["folder"] for r in self.rows()], [str(work)])
        self.assertIs(api.client_workdir_candidates(KEY)["session_hooks"], True)

        # Off: all of it goes, the exclude file is as it was, nothing is recorded.
        self.assertIs(api.client_link_workdir(KEY, str(work), True, False)["session_hooks"], False)
        self.assertFalse(self.written(work))
        self.assertEqual(self.exclude(work), excluded)
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.status(work), "")
        self.assertIs(api.client_workdir_candidates(KEY)["session_hooks"], False)

        # On, twice: one hook, the exclude lines once.
        for _ in range(2):
            self.assertIs(api.client_link_workdir(KEY, str(work), True, True)["session_hooks"], True)
        self.assertEqual(self.commands(work), [self.ours(work)])
        self.assertEqual(self.exclude(work).decode().splitlines().count(OURS[0]), 1)
        # Linking it again without saying keeps what it has.
        self.assertIs(api.client_link_workdir(KEY, str(work))["session_hooks"], True)

        # Leaving the group says so and takes it all back, as unlinking does.
        preview = api.client_leave_group_preview(KEY)
        self.assertIn(str(work), preview["description"])
        self.assertIn("信件提醒", preview["description"])
        self.assertTrue(api.client_leave_group_confirm(KEY, preview["preview_hash"])["ok"])
        self.assertFalse(self.written(work))
        self.assertEqual(self.exclude(work), excluded)
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.status(work), "")
        self.assertEqual(self.records(), [])

    def test_the_leave_preview_says_what_leaving_takes_back(self):
        self.push = False
        self.add()
        write_json(self.store.data / "settings.json", dict(project_instructions=False))   # the hook alone
        api = self.api()
        work = self.work.repo.resolve()
        api.client_link_workdir(KEY, str(work), True, True)
        write_json(work / ".claude/settings.local.json", {"env": {"BRIDGE_ME": "bob"}})   # the hook taken out
        text = api.client_leave_group_preview(KEY)["description"]
        self.assertIn(str(work), text)
        self.assertIn("账号", text)
        self.assertNotIn("信件提醒", text)
        self.language("en")
        self.assertIn(f"The account in {work} also goes", api.client_leave_group_preview(KEY)["description"])
        # Nothing of this installation's left there: nothing said.
        api.client_link_workdir(KEY, str(work), True, False)
        self.assertFalse(self.written(work))
        self.assertNotIn(str(work), api.client_leave_group_preview(KEY)["description"])

    def test_without_the_exclude_lines_git_would_show_the_settings(self):
        # The check above sees what it is meant to: without the exclude step, asking Git whether it now ignores the
        # settings stops the link (nothing written); without that question too, the settings show in git status.
        self.add()
        work = self.work.repo.resolve()
        with patch.object(hooks, "_add_lines", return_value=([], False)):
            result = self.api().client_link_workdir(KEY, str(work), True, True)
        self.assertEqual((result["ok"], result["code"]), (False, "workdir_tracked"))
        self.assertFalse(self.written(work))
        self.assertEqual(self.status(work), "")
        with patch.object(hooks, "_add_lines", return_value=([], False)), patch.object(hooks, "_ignored", return_value=True):
            self.api().client_link_workdir(KEY, str(work), True, True)
        self.assertIn(".claude/", self.status(work))

    def test_a_folder_that_is_changed_loses_it_all(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        excluded = self.exclude(work)
        api.client_link_workdir(KEY, str(work), True, True)
        other = self.clone("second")
        self.assertIs(api.client_link_workdir(KEY, str(other))["session_hooks"], True)
        self.assertFalse(self.written(work))
        self.assertEqual(self.exclude(work), excluded)
        self.assertEqual(self.commands(other), [self.ours(other)])
        self.assertEqual(self.status(other), "")
        self.assertEqual([r["folder"] for r in self.rows()], [str(other)])

    def test_settings_made_here_that_the_user_added_to_stay_ignored_until_they_are_gone(self):
        # A file this installation made, with something of the user's in it now: after taking back it stays, and so
        # does the line that keeps it out of Git (with its record, for a later uninstall).
        self.add()
        work = self.work.repo.resolve()
        settings = work / ".claude/settings.local.json"
        api = self.api()
        api.client_link_workdir(KEY, str(work), True, True)
        write_json(settings, dict(read_json(settings), permissions={"allow": ["Read"]}))   # Claude Code adds one
        self.assertEqual(self.status(work), "")
        api.client_unlink_workdir(KEY)
        self.assertEqual(read_json(settings), {"permissions": {"allow": ["Read"]}})
        self.assertEqual(self.status(work), "")
        row, = self.rows()
        self.assertEqual((row["lines"], row["on"]), ([hooks.COMMENT, OURS[0]], False))
        # Installing again has nothing to take back there and says nothing about it.
        self.assertEqual(hooks.sync(self.root, read_json(self.config)), [])
        self.assertEqual(len(self.rows()), 1)
        settings.unlink()
        installer.unmerge_all(self.root, False)
        self.assertEqual(self.rows(), [])
        self.assertNotIn(OURS[0], self.exclude(work).decode())

    def test_the_users_own_settings_show_in_git_status_again_as_before(self):
        # A file the folder had before linking is the user's: once what this installation wrote is out of it, the
        # line goes too, and git status shows it as it did before (unlinking, uninstalling while linked).
        self.add()
        work = self.work.repo.resolve()
        settings = work / ".claude/settings.local.json"
        settings.parent.mkdir()
        write_json(settings, {"permissions": {"allow": ["Read"]}})
        before = self.status(work), self.exclude(work)
        self.assertEqual(before[0], "?? .claude/settings.local.json")
        api = self.api()
        for take_back in ("unlink", "uninstall"):
            with self.subTest(take_back=take_back):
                api.client_link_workdir(KEY, str(work), True, True)
                self.assertEqual(self.status(work), "")
                if take_back == "unlink":
                    api.client_unlink_workdir(KEY)
                else:
                    with redirect_stdout(StringIO()) as out:
                        self.assertEqual(installer.unmerge_all(self.root, False), [])
                    self.assertNotRegex(out.getvalue(), OUR_LINE)
                    self.assertEqual((self.status(work), self.exclude(work)), before)
                    api.client_unlink_workdir(KEY)   # the group is still linked there (the data was kept)
                self.assertEqual(read_json(settings), {"permissions": {"allow": ["Read"]}})
                self.assertEqual((self.status(work), self.exclude(work)), before)
                self.assertEqual(self.rows(), [])

    def test_the_users_own_settings_with_a_hook_they_made_theirs_stay_ignored(self):
        # Something of this installation's is still in it (the user added a command to the hook: it is theirs, and
        # names this installation's folder): the line stays.
        self.add()
        work = self.work.repo.resolve()
        settings = work / ".claude/settings.local.json"
        settings.parent.mkdir()
        write_json(settings, {"permissions": {"allow": ["Read"]}})
        api = self.api()
        api.client_link_workdir(KEY, str(work), True, True)
        data = read_json(settings)
        add_command(data["hooks"]["SessionStart"][0]["hooks"][0])
        write_json(settings, data)
        api.client_unlink_workdir(KEY)
        self.assertEqual(len(self.commands(work)), 1)
        self.assertEqual(self.status(work), "")
        self.assertIn(OURS[0], self.exclude(work).decode())

    def test_the_users_own_claude_local_md_shows_again_once_the_section_is_out(self):
        self.add()
        work = self.work.repo.resolve()
        rules = work / hooks.RULES
        rules.write_bytes(b"my own notes\r\n")
        before = self.status(work), self.exclude(work)
        api = self.api()
        api.client_link_workdir(KEY, str(work), True, False)
        self.assertTrue(api.client_set_preferences(dict(project_instructions=True))["ok"])
        self.assertIn(hooks.BEGIN, rules.read_text("utf-8"))
        self.assertEqual(self.status(work), "")
        self.assertTrue(api.client_set_preferences(dict(project_instructions=False))["ok"])
        self.assertEqual(rules.read_bytes(), b"my own notes\r\n")
        self.assertEqual((self.status(work), self.exclude(work)), before)

    def test_upgrading_from_a_version_that_wrote_the_section_by_default_gives_the_users_file_back(self):
        # An older version wrote its section into the user's own CLAUDE.local.md, and its exclude block; with the
        # setting off, starting takes the section out, and the block with it.
        self.add()
        write_json(self.store.data / "settings.json", dict(project_instructions=False))
        work = self.work.repo.resolve()
        config = read_json(self.config)
        config["repos"][0]["workdir"] = str(work)
        write_json(self.config, config)
        rules = work / hooks.RULES
        rules.write_bytes(b"my own notes\r\n")
        exclude = self.exclude_file(work)
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_bytes(b"# user\n*.tmp")
        before = self.status(work), exclude.read_bytes()
        rules.write_bytes(b"my own notes\r\n\r\n" + hooks.render({}, "en").replace("\n", "\r\n").encode())
        exclude.write_bytes(b"# user\n*.tmp\n# BEGIN Dot Bridge\n/CLAUDE.local.md\n# END Dot Bridge\n")
        write_json(self.store.data / "device_rules.json", {str(work): dict(
            separator="\r\n", created=False, exclude=str(exclude), join="\n")})
        self.assertEqual(self.status(work), "")
        self.assertTrue(hooks.startup(self.root, read_json(self.config), self.store.data))
        self.assertEqual(rules.read_bytes(), b"my own notes\r\n")
        self.assertEqual((self.status(work), exclude.read_bytes()), before)
        self.assertFalse((self.store.data / "device_rules.json").exists())
        self.assertEqual(self.rows(), [])

    def test_legacy_local_section_backups_are_per_folder_and_only_on_change(self):
        body = hooks.render({}, "en")
        backups = self.store.data / hooks.BACKUPS
        originals = set()
        for folder in (self.work.repo, self.clone("second")):
            path = folder / hooks.RULES
            path.write_bytes(body.encode())
            hooks._section(path, body, dict(written=True), folder, self.root)
            self.assertEqual(len(list(backups.glob("*"))), len(originals))
            old = body.replace(body.splitlines()[1], f"note {folder.name}").encode()
            originals.add(old)
            path.write_bytes(old)
            hooks._section(path, body, dict(written=True), folder, self.root)
            self.assertEqual(path.read_bytes(), body.encode())
            self.assertEqual({p.read_bytes() for p in backups.glob("*")}, originals)

    def test_the_exclude_file_is_put_back_byte_for_byte(self):
        # The user's own lines, the last one without a line break: the one added before our lines goes with them.
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        path = self.exclude_file(work)
        path.write_bytes((path.read_bytes() if path.exists() else b"") + b"mine/\n*.log")
        before = path.read_bytes()
        api.client_link_workdir(KEY, str(work), True, True)
        self.assertTrue(path.read_bytes().startswith(before + b"\n" + hooks.COMMENT.encode()))
        api.client_unlink_workdir(KEY)
        self.assertEqual(path.read_bytes(), before)

    def test_uninstalling_says_which_exclude_lines_it_leaves_and_why(self):
        self.add()
        work = self.work.repo.resolve()
        settings = work / ".claude/settings.local.json"
        self.api().client_link_workdir(KEY, str(work), True, True)
        write_json(settings, dict(read_json(settings), permissions={"allow": ["Read"]}))   # the user's, added since
        with redirect_stdout(StringIO()) as out:
            installer.unmerge_all(self.root, False)
        self.assertIn(OURS[0], self.exclude(work).decode())
        left = [line for line in out.getvalue().splitlines() if OUR_LINE.search(line)]
        self.assertEqual(len(left), 1)
        self.assertIn(str(work), left[0])
        self.assertIn("git status", left[0])
        settings.unlink()
        with redirect_stdout(StringIO()) as out:
            installer.unmerge_all(self.root, False)
        self.assertNotRegex(out.getvalue() + self.exclude(work).decode(), OUR_LINE)


class SharedExcludeTests(HookFixture):
    """The worktrees of one repository read one exclude file, with the same lines in it: a line goes only once no
    recorded folder reading that file still has a file the line keeps out of Git."""

    def worktree(self, name="linked tree"):
        tree = self.folder / name
        self.work.run("worktree", "add", "-q", "--detach", str(tree))
        return tree.resolve()

    @staticmethod
    def own(folder):
        settings = folder / ".claude/settings.local.json"
        settings.parent.mkdir()
        write_json(settings, {"permissions": {"allow": ["Read"]}})   # the user's own, as Claude Code writes them
        return settings

    def test_a_worktree_removed_after_changing_to_the_main_clone_leaves_its_settings_ignored(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        excluded = self.exclude(work)
        tree = self.worktree()
        self.own(tree)
        self.assertTrue(api.client_link_workdir(KEY, str(tree), True, True)["ok"])
        self.assertTrue(api.client_link_workdir(KEY, str(work), True, True)["ok"])
        self.assertEqual(self.status(work), "")
        self.work.run("worktree", "remove", "--force", str(tree))
        backends.save_selection(read_json(self.config), self.store.data, "none")   # any sync
        self.assertEqual(self.status(work), "")
        self.assertEqual([r["folder"] for r in self.rows()], [str(work)])
        # Unlinked, the lines go with the last file they kept out.
        self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
        self.assertFalse(self.written(work))
        self.assertEqual(self.exclude(work), excluded)
        self.assertEqual(self.rows(), [])

    def test_the_users_own_settings_left_in_the_main_clone_going_leave_the_worktrees_ignored(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        excluded = self.exclude(work)
        own = self.own(work)
        self.assertTrue(api.client_link_workdir(KEY, str(work), True, True)["ok"])
        tree = self.worktree()
        self.assertTrue(api.client_link_workdir(KEY, str(tree), True, True)["ok"])
        self.assertEqual((self.status(work), self.status(tree)), ("", ""))
        own.unlink()   # the user tidies the main clone up
        backends.save_selection(read_json(self.config), self.store.data, "none")
        self.assertEqual(self.status(tree), "")
        self.assertEqual([r["folder"] for r in self.rows()], [str(tree)])
        self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
        self.assertFalse(self.written(tree))
        self.assertEqual(self.exclude(work), excluded)
        self.assertEqual(self.rows(), [])

    def test_a_folder_whose_lines_another_folder_added_keeps_them_while_its_own_settings_are_there(self):
        # Two recorded worktrees: the main clone added the lines, the other only needs them for its settings (made
        # here, with something of the user's in them since).
        work = self.work.repo.resolve()
        excluded = self.exclude(work)
        tree = self.worktree()
        hooks.install(self.root, work, "bob", group="acme/one")
        hooks.install(self.root, tree, "bob", group="acme/two")
        own = tree / ".claude/settings.local.json"
        write_json(own, dict(read_json(own), permissions={"allow": ["Read"]}))
        hooks.take_back(self.root, tree, "bob", None)   # the user's part stays
        hooks.take_back(self.root, work, "bob", None)
        self.assertEqual(self.status(tree), "")
        self.assertEqual([r["folder"] for r in self.rows()], [str(tree)])
        own.unlink()
        hooks.sync(self.root, read_json(self.config))
        self.assertEqual(self.exclude(work), excluded)
        self.assertEqual(self.rows(), [])

    def test_a_recorded_worktree_that_is_gone_takes_its_lines_out_of_the_shared_file(self):
        self.add()
        work = self.work.repo.resolve()
        excluded = self.exclude(work)
        tree = self.worktree()
        hooks.install(self.root, tree, "bob", group="gone/group")   # recorded, no group links it
        self.assertNotEqual(self.exclude(work), excluded)
        self.work.run("worktree", "remove", "--force", str(tree))
        self.assertEqual(hooks.sync(self.root, read_json(self.config)), [])
        self.assertEqual(self.exclude(work), excluded)
        self.assertEqual(self.rows(), [])


class RollbackTests(HookFixture):
    def test_a_failed_link_unlink_change_or_turning_off_puts_the_exclude_files_and_the_records_back(self):
        from swall import groupadmin as admin
        self.add()
        work = self.work.repo.resolve()
        other = self.clone("second")
        registry = hooks.registry(self.root)

        def state():
            return self.exclude(work), self.exclude(other), registry.read_bytes() if registry.exists() else None

        def failing(step):
            before = state()
            with patch.object(admin, "write_json", side_effect=PermissionError), self.assertRaises(PermissionError):
                step()
            self.assertEqual(state(), before)

        failing(lambda: admin.link_workdir(self.config, self.store, KEY, work, session_hooks=True))
        self.assertFalse(registry.exists())
        admin.link_workdir(self.config, self.store, KEY, work, session_hooks=True)
        self.assertTrue(registry.exists())
        failing(lambda: admin.unlink_workdir(self.config, self.store, KEY))
        failing(lambda: admin.link_workdir(self.config, self.store, KEY, other, session_hooks=True))
        failing(lambda: admin.link_workdir(self.config, self.store, KEY, work, session_hooks=False))
        self.assertEqual(self.commands(work), [self.ours(work)])

    def test_leaving_goes_on_when_the_settings_cannot_be_written_and_leaves_them_whole(self):
        self.push = False
        self.add()
        write_json(self.store.data / "settings.json", dict(project_instructions=False))   # the hook alone
        api = self.api()
        work = self.work.repo.resolve()
        api.client_link_workdir(KEY, str(work), True, True)
        settings = work / ".claude/settings.local.json"
        linked = settings.read_bytes(), self.exclude(work), hooks.registry(self.root).read_bytes()
        preview = api.client_leave_group_preview(KEY)
        with patch.object(hooks, "_drop_lines", side_effect=PermissionError("held by another program")):
            self.assertTrue(api.client_leave_group_confirm(KEY, preview["preview_hash"])["ok"])
        self.assertEqual(read_json(self.config)["repos"], [])
        # What taking back had changed is as it was, still recorded: uninstalling takes it back.
        self.assertEqual((settings.read_bytes(), self.exclude(work), hooks.registry(self.root).read_bytes()), linked)
        with redirect_stdout(StringIO()):
            installer.unmerge_all(self.root, False)
        self.assertFalse(self.written(work))
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.status(work), "")


class TrackedAndWorktreeTests(HookFixture):
    def track(self, folder, content=b"{}\n", name=".claude/settings.local.json"):
        settings = folder / name
        settings.parent.mkdir(exist_ok=True)
        settings.write_bytes(content)
        git = Git(folder, create_hooks=False)
        git.run("add", "-f", "--", name)
        git.run("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-q", "-m", "settings")
        return settings

    def test_the_handoff_dialogs_tick_on_tracked_settings_says_why(self):
        # The dialog's tick (the hooks for running sessions) is the user asking for them too: it fails, coded
        # workdir_tracked, and says why (linked without them, the tick would show off again with nothing said).
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        self.assertTrue(api.client_link_workdir(KEY, str(work), True, False)["ok"])
        settings = self.track(work)
        result = api.client_link_workdir(KEY, str(work), True, None, True)
        self.assertEqual((result["ok"], result.get("code")), (False, "workdir_tracked"))
        self.assertEqual(settings.read_bytes(), b"{}\n")

    def test_adding_a_group_whose_folder_tracks_the_settings_says_why(self):
        # Adding a group links its folder without the user saying so (the analysis backend is Claude here): Git
        # tracks the settings, so the group is added without the reminder, and the result says why, for the window
        # to say once. Positive control: an untracked folder gets the reminder and nothing is said.
        work = self.work.repo.resolve()
        settings = self.track(work)
        result = self.add(workdir=str(work))
        self.assertEqual((result["ok"], result["session_hooks"], result.get("session_hooks_skipped")),
                         (True, False, "workdir_tracked"))
        self.assertEqual(settings.read_bytes(), b"{}\n")
        self.assertEqual(self.status(work), "")

    def test_a_tracked_backup_alone_stops_writing_too(self):
        self.add()
        work = self.work.repo.resolve()
        backup = self.track(work, b'{"mine": 1}\n', ".claude/settings.local.json.bak")
        result = self.api().client_link_workdir(KEY, str(work), True, True)
        self.assertEqual((result["ok"], result["code"]), (False, "workdir_tracked"))
        self.assertFalse((work / ".claude/settings.local.json").exists())
        self.assertEqual(backup.read_bytes(), b'{"mine": 1}\n')
        self.assertEqual(self.status(work), "")

    def test_a_settings_file_tracked_in_another_letter_case_is_not_written_either(self):
        # Where letter case does not count (Windows, macOS) it is the same file: Git compares the names so too.
        self.add()
        work = self.work.repo.resolve()
        tracked = self.track(work, name=".Claude/Settings.local.json")
        result = self.api().client_link_workdir(KEY, str(work), True, True)
        self.assertEqual(tracked.read_bytes(), b"{}\n")
        self.assertEqual(self.status(work), "")
        if os.name == "nt" or sys.platform == "darwin":
            self.assertEqual((result["ok"], result["code"]), (False, "workdir_tracked"))

    def test_the_installations_own_git_checks_the_folder(self):
        # The installer runs swall from the folder it installs from: the Git that checks is the installation's.
        self.add()
        work = self.work.repo.resolve()
        config = read_json(self.config)
        write_json(self.config, dict(config, git_path=str(self.folder / "no git here" / "git.exe")))
        with self.assertRaises(OSError):
            hooks.install(self.root, work, "bob", group=KEY)
        self.assertFalse(self.written(work))
        write_json(self.config, dict(config, git_path=Git(work, create_hooks=False).program))
        hooks.install(self.root, work, "bob", group=KEY)
        self.assertEqual(self.commands(work), [self.ours(work)])
        self.assertEqual(self.status(work), "")

    def test_a_tracked_settings_file_is_never_written_and_says_why(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        settings = self.track(work)
        before = self.config.read_bytes(), self.exclude(work)
        result = api.client_link_workdir(KEY, str(work), True, True)
        self.assertEqual((result["ok"], result["code"]), (False, "workdir_tracked"))
        self.assertIn("git rm --cached", result["error"])
        self.assertEqual(settings.read_bytes(), b"{}\n")
        self.assertEqual((self.config.read_bytes(), self.exclude(work)), before)
        self.assertEqual(self.status(work), "")
        # In English and Japanese too; the command line the same way.
        self.language("en")
        self.assertIn("Git tracks", api.client_link_workdir(KEY, str(work), True, True)["error"])
        self.language("ja")
        self.assertIn("Git で管理", api.client_link_workdir(KEY, str(work), True, True)["error"])
        # Without the reminder the folder links, the file as it is.
        self.assertEqual(api.client_link_workdir(KEY, str(work), True, False)["session_hooks"], False)
        self.assertEqual(self.entry()["workdir"], str(work))
        self.assertEqual(settings.read_bytes(), b"{}\n")
        # Linked anew without saying (the command line, adding a group), where Claude Code would get the hook: linked
        # without it.
        self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
        result = api.client_link_workdir(KEY, str(work))
        self.assertEqual((result["ok"], result["session_hooks"]), (True, False))
        self.assertEqual(self.entry()["workdir"], str(work))
        self.assertEqual(settings.read_bytes(), b"{}\n")
        self.assertEqual(self.status(work), "")

    def test_without_the_tracking_check_the_exclude_lines_would_not_help(self):
        self.add()
        work = self.work.repo.resolve()
        self.track(work)
        real = hooks.repository
        with patch.object(hooks, "repository", lambda folder, root=None: (*real(folder, root)[:2], set())):
            self.api().client_link_workdir(KEY, str(work), True, True)
        self.assertIn("M .claude/settings.local.json", self.status(work))

    def worktree(self):
        work = self.work.repo.resolve()
        tree = self.folder / "linked tree"
        self.work.run("worktree", "add", "-q", "--detach", str(tree))
        return work, tree.resolve()

    def test_a_linked_worktree_uses_the_exclude_file_git_reads_for_it(self):
        self.add()
        work, tree = self.worktree()
        self.assertTrue((tree / ".git").is_file())
        api = self.api()
        self.assertIs(api.client_link_workdir(KEY, str(tree), True, True)["session_hooks"], True)
        self.assertEqual(self.commands(tree), [self.ours(tree)])
        self.assertEqual(self.status(tree), "")
        self.assertIn(OURS[0], (work / ".git/info/exclude").read_text("utf-8"))
        api.client_unlink_workdir(KEY)
        self.assertNotIn(OURS[0], (work / ".git/info/exclude").read_text("utf-8"))
        self.assertEqual(self.status(tree), "")

    def test_a_folder_inside_a_repository_gets_lines_for_its_own_place(self):
        # An older installation wrote into a group's own clone, which may be a folder inside a repository: the lines
        # name the file at its place in the work tree (special characters escaped), and go again when taken back.
        work = self.work.repo.resolve()
        inside = work / "nested [x] #1"
        inside.mkdir()
        excluded = self.exclude(work)
        hooks.install(self.root, inside, "bob", group=KEY)
        self.assertIn("/nested \\[x] \\#1/.claude/settings.local.json", self.exclude(work).decode())
        self.assertEqual(self.status(work), "")
        hooks.remove(self.root, inside, "bob")
        self.assertFalse(self.written(inside))
        self.assertEqual(self.exclude(work), excluded)

    def test_with_the_exclude_file_written_where_a_plain_clone_has_it_a_worktree_fails(self):
        self.add()
        _, tree = self.worktree()
        real = hooks.repository
        with patch.object(hooks, "repository",
                          lambda folder, root=None: (folder / ".git/info/exclude", *real(folder, root)[1:])):
            result = self.api().client_link_workdir(KEY, str(tree), True, True)
        self.assertIs(result["ok"], False)
        self.assertFalse(self.written(tree))


class AliasAndUninstallTests(HookFixture):
    def written_through_an_alias(self):
        # The Windows installer writes the install folder as it was given (a junction, subst), the app resolves it.
        self.add()
        work = self.work.repo.resolve()
        alias = self.folder / "install alias"
        link_folder(alias, self.root)
        hooks.install(alias, work, "bob", group=KEY)
        command = installer.hook_command(alias, work)
        self.assertEqual(self.commands(work), [command])
        self.assertNotIn(command, installer._hook_commands(self.root, work))
        config = read_json(self.config)
        config["repos"][0]["workdir"] = str(work)
        write_json(self.config, config)
        return work, command

    def test_a_hook_written_through_another_spelling_of_the_install_folder_is_taken_back(self):
        work, _ = self.written_through_an_alias()
        self.assertTrue(self.api().client_unlink_workdir(KEY)["ok"])
        self.assertFalse(self.written(work))
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.status(work), "")

    def test_the_hooks_for_running_sessions_written_through_another_spelling_are_taken_back_too(self):
        self.add()
        work = self.work.repo.resolve()
        alias = self.folder / "install alias"
        link_folder(alias, self.root)
        hooks.install(alias, work, "bob", group=KEY, running=True)   # all of them, as the dialog's tick writes them
        commands = [installer.hook_command(alias, work, sub) for sub in installer.HOOK_SUBCOMMANDS]
        self.assertEqual(self.commands(work), commands)
        self.assertFalse(set(commands) & installer._hook_commands(self.root, work))
        config = read_json(self.config)
        config["repos"][0]["workdir"] = str(work)
        write_json(self.config, config)
        self.assertTrue(hooks.active(self.root, work, installer.HANDOFF))
        self.assertTrue(self.api().client_unlink_workdir(KEY)["ok"])
        self.assertFalse(self.written(work))
        self.assertEqual(self.status(work), "")

    def test_without_the_spelling_recorded_the_app_would_not_recognise_it(self):
        work, command = self.written_through_an_alias()
        with patch.object(hooks, "aliases", return_value=()):
            self.assertTrue(self.api().client_unlink_workdir(KEY)["ok"])
        self.assertEqual(self.commands(work), [command])

    def test_uninstalling_reaches_a_folder_no_longer_linked(self):
        self.add()
        work = self.work.repo.resolve()
        excluded = self.exclude(work)
        self.api().client_link_workdir(KEY, str(work), True, True)
        config = read_json(self.config)
        config["repos"] = []   # the group went without taking back (an older version, a failure)
        write_json(self.config, config)
        installer.unmerge_all(self.root, True)
        self.assertEqual(self.commands(work), [self.ours(work)])
        installer.unmerge_all(self.root, False)
        self.assertFalse(self.written(work))
        self.assertEqual(self.exclude(work), excluded)
        self.assertEqual(self.rows(), [])

    def test_leaving_with_settings_it_cannot_clean_keeps_them_for_the_uninstaller(self):
        self.push = False
        self.add()
        work = self.work.repo.resolve()
        api = self.api()
        api.client_link_workdir(KEY, str(work), True, True)
        hooks.registry(self.root).unlink()   # as an older version left it: nothing recorded
        settings = work / ".claude/settings.local.json"
        settings.write_text(settings.read_text("utf-8") + "{", "utf-8")   # no longer parses, still names our hook
        preview = api.client_leave_group_preview(KEY)
        self.assertTrue(api.client_leave_group_confirm(KEY, preview["preview_hash"])["ok"])
        self.assertEqual([r["folder"] for r in self.rows()], [str(work)])
        with redirect_stdout(StringIO()) as out:
            installer.unmerge_all(self.root, False)
        self.assertIn("无法解析", out.getvalue())

    def test_installing_over_kept_files_writes_it_back_and_leaves_out_what_the_user_took_out(self):
        self.add()
        work = self.work.repo.resolve()
        other = self.clone("second")
        api = self.api()
        api.client_link_workdir(KEY, str(work), True, True)
        config = read_json(self.config)
        config["repos"].append(dict(config["repos"][0], key="acme/second", github="acme/second", label="second",
                                    path=str(self.folder / "second-clone"), workdir=str(other)))
        write_json(self.config, config)
        hooks.install(self.root, other, "bob", group="acme/second")
        # The user takes the hook out of the second folder by hand.
        (other / ".claude/settings.local.json").write_text('{"env": {"BRIDGE_ME": "bob"}}', "utf-8")
        installer.unmerge_all(self.root, False)   # uninstalling, the files kept
        self.assertFalse(self.written(work))
        with patch("install_snapshot.subprocess.run", return_value=subprocess.CompletedProcess([], 0)):
            installer.report_setup(self.root, dict(read_json(self.config), ai_backend="claude"), preview=False)
        self.assertEqual(self.commands(work), [self.ours(work)])
        self.assertEqual(self.status(work), "")
        self.assertEqual(self.commands(other), [])


class KeepWhatIsThereTests(HookFixture):
    def finish(self):
        with patch("install_snapshot.subprocess.run", return_value=subprocess.CompletedProcess([], 0)):
            installer.report_setup(self.root, dict(read_json(self.config), ai_backend="claude"), preview=False)

    def linked_without(self, **settings):
        self.add()
        work = self.work.repo.resolve()
        config = read_json(self.config)
        config["repos"][0]["workdir"] = str(work)
        write_json(self.config, config)
        if settings:
            path = work / ".claude/settings.local.json"
            path.parent.mkdir()
            write_json(path, settings)
        return work

    def test_upgrading_writes_nothing_where_there_was_no_hook(self):
        for backend in ("claude", "codex"):
            with self.subTest(backend=backend):
                write_json(self.store.data / "settings.json", dict(ai_backend=backend, ai_config_backend=backend))
                work = self.linked_without() if backend == "claude" else self.work.repo.resolve()
                self.finish()
                self.assertFalse(self.written(work))
                self.assertEqual(self.status(work), "")

    def test_upgrading_rewrites_a_hook_that_is_there_keeps_its_backup_and_keeps_it_out_of_git(self):
        work = self.linked_without()
        settings = work / ".claude/settings.local.json"
        settings.parent.mkdir()
        old = installer._unguarded_command(self.root, work)
        write_json(settings, {"env": {"BRIDGE_ME": "bob"}, "hooks": {"SessionStart": [
            {"hooks": [{"type": "command", "command": old}]}]}})
        backup = settings.with_name("settings.local.json.bak")
        backup.write_bytes(b'{"before": "dot bridge"}')
        self.assertIn(".claude/", self.status(work))
        self.finish()
        self.assertEqual(self.commands(work), [self.ours(work)])
        self.assertEqual(backup.read_bytes(), b'{"before": "dot bridge"}')
        self.assertEqual(self.status(work), "")
        self.assertEqual([r["folder"] for r in self.rows()], [str(work)])

    def test_a_hook_written_by_hand_for_this_installation_counts_as_there(self):
        # As older instructions had it: python main.py session-report, this installation's main.py. Merging takes it
        # for this installation's hook, so the upgrade writes it again in the current form.
        work = self.linked_without()
        script = (self.root / "main.py").as_posix()
        hand = {"type": "command", "command": f'python "{script}" session-report --repo "$CLAUDE_PROJECT_DIR"'}
        write_json(work / ".claude/settings.local.json", {"hooks": {"SessionStart": [{"hooks": [hand]}]}})
        self.finish()
        self.assertEqual(self.commands(work), [self.ours(work)])
        self.assertEqual(self.status(work), "")

    def test_a_hook_the_user_took_out_stays_out(self):
        self.add()
        work = self.work.repo.resolve()
        self.api().client_link_workdir(KEY, str(work), True, True)
        settings = work / ".claude/settings.local.json"
        write_json(settings, {"env": {"BRIDGE_ME": "bob"}})
        taken_out = settings.read_bytes()
        self.finish()
        self.assertEqual(self.commands(work), [])
        # Linking it again without saying keeps it as it is (BRIDGE_ME too); only turning it off takes that back.
        self.assertIs(self.api().client_link_workdir(KEY, str(work))["session_hooks"], False)
        self.assertEqual(settings.read_bytes(), taken_out)
        with patch.object(hooks, "repository", side_effect=AssertionError("nothing to write")):
            backends.save_selection(read_json(self.config), self.store.data, "none")
        self.assertEqual(self.commands(work), [])

    def test_a_hook_the_user_added_commands_to_is_theirs_and_stays_off(self):
        # Turning the reminder off leaves such a hook (taking back keeps it): it is the user's from then on, and
        # neither the card, nor upgrading, switching the backend or linking again without saying turn it back on.
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        api.client_link_workdir(KEY, str(work), True, True)
        settings = work / ".claude/settings.local.json"
        data = read_json(settings)
        add_command(data["hooks"]["SessionStart"][0]["hooks"][0])
        write_json(settings, data)
        self.assertIs(api.client_workdir_candidates(KEY)["session_hooks"], False)
        self.assertIs(api.client_link_workdir(KEY, str(work), True, False)["session_hooks"], False)
        kept = settings.read_bytes()
        self.assertNotIn(b"BRIDGE_ME", kept)
        self.assertEqual(len(self.commands(work)), 1)
        backends.save_selection(read_json(self.config), self.store.data, "none")
        self.finish()
        self.assertIs(api.client_link_workdir(KEY, str(work))["session_hooks"], False)
        self.assertEqual(settings.read_bytes(), kept)
        self.assertIs(api.client_workdir_candidates(KEY)["session_hooks"], False)
        self.assertEqual(self.status(work), "")

    def test_upgrading_rewrites_the_hook_an_older_version_wrote_into_a_whole_repository_groups_own_clone(self):
        # A group from before working folders (no workdir key): older versions wrote the hook into its folder.
        work = self.work.repo.resolve()
        other = self.clone("second")
        config = read_json(self.config)
        config["repos"] += [dict(name="legacy", path=str(work), me="bob", branch="main"),
                            dict(name="legacy 2", path=str(other), me="bob", branch="main")]
        write_json(self.config, config)
        settings = work / ".claude/settings.local.json"
        settings.parent.mkdir()
        write_json(settings, {"env": {"BRIDGE_ME": "bob"}, "hooks": {"SessionStart": [
            {"hooks": [{"type": "command", "command": installer._unguarded_command(self.root, work)}]}]}})
        self.assertIn(".claude/", self.status(work))
        self.finish()
        self.assertEqual(self.commands(work), [self.ours(work)])
        self.assertEqual(self.status(work), "")
        self.assertEqual([r["folder"] for r in self.rows()], [str(work)])
        self.assertFalse(self.written(other))   # one without the hook stays without

    def test_switching_the_backend_keeps_each_folder_as_it_is_and_takes_back_a_folder_no_longer_linked(self):
        self.add()
        work = self.work.repo.resolve()
        other = self.clone("second")
        api = self.api()
        api.client_link_workdir(KEY, str(work), True, True)
        hooks.install(self.root, other, "bob", group="gone/group")   # recorded, no group links it
        for backend in ("none", "claude"):
            backends.save_selection(read_json(self.config), self.store.data, backend)
            self.assertEqual(self.commands(work), [self.ours(work)])
            self.assertFalse(self.written(other))
        self.assertEqual([r["folder"] for r in self.rows()], [str(work)])

    def test_switching_while_a_scan_holds_the_lock_leaves_it_for_later(self):
        from swall.state import FileLock
        self.add()
        other = self.clone("second")
        hooks.install(self.root, other, "bob", group="gone/group")
        with FileLock(self.store.data / "scan.lock"):
            backends.save_selection(read_json(self.config), self.store.data, "none")
        self.assertEqual(self.commands(other), [self.ours(other)])


class GuardTests(unittest.TestCase):
    """The hook command does nothing and succeeds once its installation is gone (deleted by hand). The sh form, as
    macOS and Git Bash run it (here in bash); the PowerShell form of Windows: tests.test_session_inbox."""

    @staticmethod
    def bash():
        if os.name != "nt":
            return shutil.which("bash")
        git = Path(Git(Path.cwd(), create_hooks=False).program)
        for bundle in git.parents:
            for candidate in (bundle / "bin/bash.exe", bundle / "usr/bin/bash.exe"):
                if candidate.is_file():
                    return str(candidate)
        return None

    def test_a_deleted_installation_runs_nothing_and_succeeds(self):
        bash = self.bash()
        if bash is None:
            self.skipTest("no bash")
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root, folder = Path(tmp) / "gone install", Path(tmp) / "work"
            command = installer._sh_command(root, folder)
            ran = subprocess.run([bash, "-c", command], capture_output=True, timeout=30)
            self.assertEqual((ran.returncode, ran.stdout, ran.stderr), (0, b"", b""))
            # Without the guard the same hook fails; with the installation there it runs the report.
            unguarded = subprocess.run([bash, "-c", installer._unguarded_command(root, folder)], capture_output=True,
                                       timeout=30)
            self.assertNotEqual(unguarded.returncode, 0)
            root.mkdir()
            (root / "main.py").write_text("", "utf-8")
            self.assertNotEqual(subprocess.run([bash, "-c", command], capture_output=True, timeout=30).returncode, 0)

    def test_the_guarded_and_the_older_form_are_both_this_installations(self):
        root, folder = Path(os.path.abspath("install")), Path(os.path.abspath("work"))
        # The PowerShell form (Windows without Git Bash), the sh form with the guard and the older one.
        for command in (installer._ps_command(root, folder), installer._sh_command(root, folder),
                        installer._unguarded_command(root, folder)):
            self.assertEqual(hooks.parse(command, (root,)), (root, False))
            self.assertEqual(hooks.parse(command + " && echo mine", (root,)), (root, True))
        other = installer._sh_command(root.parent / "other", folder)
        self.assertEqual(hooks.parse(other, (root,))[0], root.parent / "other")
        mixed = other.replace(installer._unguarded_command(root.parent / "other", folder),
                              installer._unguarded_command(root, folder))
        self.assertEqual(hooks.parse(mixed, (root,)), (None, False))   # guards another installation's script


class IdentityReadersTests(HookFixture):
    def test_the_readers_of_bridge_me_read_the_file_it_is_written_to(self):
        self.add()
        work = self.work.repo.resolve()
        self.api().client_link_workdir(KEY, str(work), True, True)
        entry = self.entry()
        settings = hooks.settings_path(entry)
        self.assertEqual(settings, work / ".claude/settings.local.json")
        self.assertFalse((Path(entry["path"]) / ".claude").exists())   # not the group's own clone
        farewell.check_identity(entry, environ={})
        self.assertIsNone(_local_identity_warning(settings, "BOB"))
        write_json(settings, dict(read_json(settings), env={"BRIDGE_ME": "carol"}))
        with self.assertRaisesRegex(ValueError, "settings.local.json 的 BRIDGE_ME 是 carol"):
            farewell.check_identity(entry, environ={})
        self.assertIn("不一致", _local_identity_warning(settings, "bob"))
        self.assertIsNone(_local_identity_warning(hooks.settings_path(dict(entry, workdir=None)), "bob"))


class WhatTheUserSetTests(HookFixture):
    """Starting and switching the backend never undo what the user set on this installation's hook (a key on its
    entry, a matcher on its group) or their BRIDGE_ME; a hook in an older form is written again with them. Installing
    again brings BRIDGE_ME in line with the configuration, as it always has, and keeps the keys on the entry."""

    finish = KeepWhatIsThereTests.finish

    def linked(self):
        self.add()
        work = self.work.repo.resolve()
        self.api().client_link_workdir(KEY, str(work), True, True)
        return work, work / ".claude/settings.local.json"

    def test_a_hook_as_written_now_is_left_byte_for_byte(self):
        work, settings = self.linked()
        data = read_json(settings)
        group = data["hooks"]["SessionStart"][0]
        group["matcher"] = "startup"
        group["hooks"][0]["timeout"] = 30
        data["env"]["BRIDGE_ME"] = "bob-laptop"
        write_json(settings, data)
        before = settings.read_bytes(), self.exclude(work), hooks.registry(self.root).read_bytes()
        self.assertTrue(hooks.startup(self.root, read_json(self.config), self.store.data))
        self.assertEqual(self.api().client_workdir_candidates(KEY)["session_hooks"], True)   # starting the window
        backends.save_selection(read_json(self.config), self.store.data, "none")
        self.assertEqual((settings.read_bytes(), self.exclude(work), hooks.registry(self.root).read_bytes()), before)
        self.assertEqual(self.status(work), "")
        # Installing again: the member's account, the key on the entry kept.
        self.finish()
        data = read_json(settings)
        self.assertEqual((data["env"]["BRIDGE_ME"], data["hooks"]["SessionStart"][-1]["hooks"][0].get("timeout")),
                         ("bob", 30))
        self.assertEqual(self.status(work), "")

    def test_a_hook_in_an_older_form_is_written_again_with_the_users_key_and_bridge_me(self):
        work, settings = self.linked()
        data = read_json(settings)
        data["hooks"]["SessionStart"][0]["hooks"][0] = {
            "type": "command", "command": installer._unguarded_command(self.root, work), "timeout": 30}
        data["env"]["BRIDGE_ME"] = "bob-laptop"
        write_json(settings, data)
        self.assertTrue(hooks.startup(self.root, read_json(self.config), self.store.data))
        data = read_json(settings)
        self.assertEqual(data["hooks"]["SessionStart"], [{"hooks": [
            dict(installer.hook_entry(self.root, work), timeout=30)]}])
        self.assertEqual(data["env"]["BRIDGE_ME"], "bob-laptop")
        self.assertEqual(self.status(work), "")
        # Linking it again on purpose writes it as the card says (the account of this device's member).
        self.api().client_link_workdir(KEY, str(work), True, True)
        self.assertEqual(read_json(settings)["env"]["BRIDGE_ME"], "bob")

    def test_without_the_check_starting_would_write_the_file_again(self):
        # The check above sees what it is meant to: taken for one in an older form, the hook is merged again (and the
        # file written again whenever merging changes anything in it).
        work, settings = self.linked()
        with patch.object(hooks, "current", return_value=False), patch.object(hooks, "install", wraps=hooks.install) as merge:
            hooks.startup(self.root, read_json(self.config), self.store.data)
        self.assertEqual(merge.call_count, 1)


class GitIgnoreBackupTests(HookFixture):
    def test_a_gitignore_that_brings_back_the_backup_stops_linking(self):
        # The backup holds the settings as they were (an older hook, a BRIDGE_ME): it never shows in git status.
        self.add()
        work = self.work.repo.resolve()
        settings = work / ".claude/settings.local.json"
        settings.parent.mkdir()
        write_json(settings, {"permissions": {"allow": ["Read"]}})
        (work / ".gitignore").write_bytes(b"!*.bak\n")
        before = settings.read_bytes(), self.exclude(work), self.status(work)
        result = self.api().client_link_workdir(KEY, str(work), True, True)
        self.assertEqual((result["ok"], result["code"]), (False, "workdir_tracked"))
        self.assertFalse(settings.with_name("settings.local.json.bak").exists())
        self.assertEqual((settings.read_bytes(), self.exclude(work), self.status(work)), before)
        # Without that line in .gitignore: linked, and nothing shows.
        (work / ".gitignore").write_bytes(b"*.log\n")
        self.assertTrue(self.api().client_link_workdir(KEY, str(work), True, True)["ok"])
        self.assertEqual(self.status(work), "?? .gitignore")


class ClaudeFolderTests(HookFixture):
    """A .claude folder made for the settings goes with them; one the folder had stays, empty or not."""

    def test_unlinking_and_uninstalling_leave_no_empty_claude_folder(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        api.client_link_workdir(KEY, str(work), True, True)
        self.assertTrue((work / ".claude").is_dir())
        api.client_link_workdir(KEY, str(work), True, False)   # the tick off
        self.assertFalse((work / ".claude").exists())
        api.client_link_workdir(KEY, str(work), True, True)
        api.client_unlink_workdir(KEY)
        self.assertFalse((work / ".claude").exists())
        api.client_link_workdir(KEY, str(work), True, True)
        with redirect_stdout(StringIO()):
            self.assertEqual(installer.unmerge_all(self.root, False, portable=True), [])
        self.assertFalse((work / ".claude").exists())
        self.assertEqual(self.status(work), "")

    def test_a_claude_folder_of_the_users_stays(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        (work / ".claude").mkdir()
        api.client_link_workdir(KEY, str(work), True, True)
        api.client_unlink_workdir(KEY)
        self.assertEqual(list((work / ".claude").iterdir()), [])
        # Made for the settings, then given a file of the user's: it stays, with the file.
        shutil.rmtree(work / ".claude")
        api.client_link_workdir(KEY, str(work), True, True)
        (work / ".claude/commands").mkdir()
        api.client_unlink_workdir(KEY)
        self.assertEqual([p.name for p in (work / ".claude").iterdir()], ["commands"])


class SectionTests(HookFixture):
    def test_a_group_added_gets_the_handoff_instructions_in_its_folder_unless_they_are_off(self):
        work = self.work.repo.resolve()
        for off in (dict(project_instructions=False), {}):
            write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None, **off))
            self.add(workdir=work)
            self.assertEqual((work / hooks.RULES).exists(), not off)
            self.assertEqual(self.status(work), "")
            if off:
                self.push = False
                api = self.api()
                preview = api.client_leave_group_preview(KEY)
                self.assertTrue(api.client_leave_group_confirm(KEY, preview["preview_hash"])["ok"])
                self.push = True
        self.assertIn(hooks.BEGIN, (work / hooks.RULES).read_text("utf-8"))

    def test_the_leave_preview_says_the_handoff_section_goes_too(self):
        self.push = False
        self.add()
        write_json(self.store.data / "settings.json", dict(project_instructions=False))
        api = self.api()
        work = self.work.repo.resolve()
        api.client_link_workdir(KEY, str(work), True, False)
        self.assertNotIn("CLAUDE.local.md", api.client_leave_group_preview(KEY)["description"])
        self.assertTrue(api.client_set_preferences(dict(project_instructions=True))["ok"])
        self.assertIn(hooks.BEGIN, (work / hooks.RULES).read_text("utf-8"))
        text = api.client_leave_group_preview(KEY)["description"]
        self.assertIn(f"{work} 里 CLAUDE.local.md 中 Dot Bridge 写的交接说明也会删掉", text)
        self.language("en")
        self.assertIn(f"CLAUDE.local.md in {work} also goes", api.client_leave_group_preview(KEY)["description"])


def _outdated(root, config):
    """The linked folders Dot Bridge's start writes again (hooks.startup: the reminder on, active, and not each of
    this installation's hooks there in the current form, current), as upgrading would; the folder of an older
    whole-repository group without the workdir key is its own clone, as for sync."""
    found = []
    for entry in config.get("repos", ()):
        folder = installer.hook_folder(root, entry) or installer.hook_folder(root, entry, uninstall=True)
        if folder and folder.is_dir() and hooks.active(root, folder) and not hooks.current(root, folder):
            found.append(folder)
    return found


class RunningHooksTests(HookFixture):
    """Critic S4, B5 review S1: the letter reminder is the session report; the hooks for running sessions go in only
    with the user's tick in the handoff dialog (the card has the same tick, to turn them off), never by linking,
    upgrading, installing over kept files, starting or switching the backend; turning the reminder off takes all of
    them."""

    def events(self, folder):
        path = folder / ".claude/settings.local.json"
        return sorted(read_json(path).get("hooks", {})) if path.exists() else []

    def finish(self):
        with patch("install_snapshot.subprocess.run", return_value=subprocess.CompletedProcess([], 0)):
            installer.report_setup(self.root, dict(read_json(self.config), ai_backend="claude"), preview=False)

    def test_only_the_dialogs_tick_writes_them_and_the_reminder_takes_them_back(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        mine = {"permissions": {"allow": ["Read"]}}   # the user's own settings, backed up when first written to
        write_json(work / ".claude/settings.local.json", mine)
        # The reminder: the session report and BRIDGE_ME, nothing for running sessions.
        result = api.client_link_workdir(KEY, str(work), True, True)
        self.assertEqual((result["session_hooks"], result["running_hooks"]), (True, False))
        self.assertEqual((self.commands(work), self.events(work)), (self.all_ours(work), ["SessionStart"]))
        self.assertIs(api.client_workdir_candidates(KEY)["running_hooks"], False)
        # Positive control: one switch for all of them (as an older build had it) writes the others as well.
        with patch.object(installer, "RUNNING", ()):
            api.client_link_workdir(KEY, str(work), True, True)
        self.assertEqual(self.commands(work), self.all_ours(work, running=True))
        api.client_link_workdir(KEY, str(work), True, None, False)
        self.assertEqual(self.commands(work), self.all_ours(work))
        # The dialog's tick: the four in too; the card's tick off: only they go, the reminder and BRIDGE_ME stay.
        result = api.client_link_workdir(KEY, str(work), True, None, True)
        self.assertEqual((result["session_hooks"], result["running_hooks"]), (True, True))
        self.assertEqual(self.commands(work), self.all_ours(work, running=True))
        self.assertEqual(self.events(work), ["FileChanged", "PermissionRequest", "SessionEnd", "SessionStart",
                                              "UserPromptSubmit"])
        self.assertIs(api.client_workdir_candidates(KEY)["running_hooks"], True)
        self.assertEqual(self.status(work), "")
        result = api.client_link_workdir(KEY, str(work), True, None, False)
        self.assertEqual((result["session_hooks"], result["running_hooks"]), (True, False))
        self.assertEqual((self.commands(work), self.events(work)), (self.all_ours(work), ["SessionStart"]))
        self.assertEqual(read_json(work / ".claude/settings.local.json")["env"], {"BRIDGE_ME": "bob"})
        # The report never left: the backup is still the user's file from before Dot Bridge wrote anything.
        self.assertEqual(read_json(work / ".claude/settings.local.json.bak"), mine)
        # The reminder off takes all of them.
        api.client_link_workdir(KEY, str(work), True, None, True)
        self.assertIs(api.client_link_workdir(KEY, str(work), True, False)["running_hooks"], False)
        self.assertEqual(read_json(work / ".claude/settings.local.json"), mine)
        (work / ".claude/settings.local.json").unlink()
        self.assertFalse(self.written(work))
        # With the reminder off, the dialog's tick turns both on; ticked off again (reminder false) both go.
        result = api.client_link_workdir(KEY, str(work), True, None, True)
        self.assertEqual((result["session_hooks"], result["running_hooks"]), (True, True))
        self.assertEqual(self.commands(work), self.all_ours(work, running=True))
        self.assertIs(api.client_link_workdir(KEY, str(work), True, False, False)["session_hooks"], False)
        self.assertFalse(self.written(work))
        self.assertEqual(self.status(work), "")
        # Not both: the reminder off and the hooks for running sessions on.
        self.assertIs(api.client_link_workdir(KEY, str(work), True, False, True)["ok"], False)
        self.assertFalse(self.written(work))

    def test_upgrading_never_adds_them_and_writes_them_again_where_they_are(self):
        self.add()
        api = self.api()
        work = self.work.repo.resolve()
        api.client_link_workdir(KEY, str(work), True, True)
        self.finish()
        self.assertEqual(self.commands(work), self.all_ours(work))
        backends.save_selection(read_json(self.config), self.store.data, "none")
        self.assertTrue(hooks.startup(self.root, read_json(self.config), self.store.data))
        self.assertEqual(self.commands(work), self.all_ours(work))
        # Positive control: the upgrade of the older logic (one switch) added them to every folder with the reminder.
        with patch.object(installer, "RUNNING", ()):
            self.finish()
        self.assertEqual(self.commands(work), self.all_ours(work, running=True))
        # Where they are, in an older form (the PowerShell form where Git Bash is now, the unguarded sh form): written
        # again in the current one, all of them (and only once).
        path = work / ".claude/settings.local.json"
        settings = read_json(path)
        old = {sub: {"type": "command", "command": installer._unguarded_command(self.root, work, sub)}
               for sub in installer.RUNNING}
        old["handoff-inbox"] = {"type": "command", "shell": "powershell",
                                "command": installer._ps_command(self.root, work, "handoff-inbox")}
        settings["hooks"]["SessionStart"][0]["hooks"][1] = old["session-start"]
        settings["hooks"]["UserPromptSubmit"] = [{"hooks": [old["handoff-inbox"]]}]
        settings["hooks"]["SessionEnd"] = [{"hooks": [old["session-end"]]}]
        write_json(path, settings)
        with patch.object(installer, "git_bash", return_value=Path("C:/Program Files/Git/bin/bash.exe")):
            self.finish()
            self.assertEqual(self.commands(work), self.all_ours(work, running=True))
            self.assertEqual(read_json(path)["hooks"]["UserPromptSubmit"],
                             [{"hooks": [installer.hook_entry(self.root, work, "handoff-inbox")]}])
            self.assertNotIn("shell", read_json(path)["hooks"]["UserPromptSubmit"][0]["hooks"][0])
        # The one taking handoffs in with the user's command after it is theirs: the others are not put back.
        settings = read_json(path)
        mine = add_command(dict(settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]))
        settings["hooks"]["UserPromptSubmit"] = [{"hooks": [mine]}]
        del settings["hooks"]["SessionEnd"]
        write_json(path, settings)
        self.finish()
        self.assertEqual(read_json(path)["hooks"]["UserPromptSubmit"], [{"hooks": [mine]}])
        self.assertNotIn("SessionEnd", read_json(path)["hooks"])
        self.assertIs(api.client_workdir_candidates(KEY)["running_hooks"], False)
        # Uninstalling with the files kept, then installing over them: the reminder comes back, they do not.
        api.client_link_workdir(KEY, str(work), True, False)
        for file in hooks.FILES:   # what the user's own hook kept there
            (work / file).unlink(missing_ok=True)
        api.client_link_workdir(KEY, str(work), True, None, True)
        with redirect_stdout(StringIO()):
            installer.unmerge_all(self.root, False)
        self.assertFalse(self.written(work))
        self.finish()
        self.assertEqual(self.commands(work), self.all_ours(work))


class GitBashTests(unittest.TestCase):
    """Git Bash found as Claude Code finds it (its install troubleshooting page): CLAUDE_CODE_GIT_BASH_PATH when it
    names a bash or sh that is there, by an absolute path; Git for Windows' default folders; the bin/bash.exe of the
    Git installation of the first git on PATH (in its cmd/ or bin/). MinGit (Dot Bridge's own Git is one) has no Git
    Bash, nor is another bash on PATH one; where it is not sure, there is none."""

    def setUp(self):
        temp = __import__("tempfile").TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        for rel in ("Git/cmd/git.exe", "Git/mingw64/bin/git.exe", "Git/bin/bash.exe", "MinGit/cmd/git.exe",
                    "MinGit/mingw64/bin/git.exe", "MinGit/usr/bin/sh.exe", "System32/bash.exe", "named/bash.exe",
                    "named/git-bash.exe", "Program Files/Git/bin/bash.exe"):
            (self.base / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.base / rel).write_bytes(b"")
        self.enterContext(patch.object(installer, "GIT_FOLDERS", ()))

    def find(self, *path, named=None):
        environ = {"PATH": os.pathsep.join(str(self.base / p) for p in path)}
        if named is not None:
            environ["CLAUDE_CODE_GIT_BASH_PATH"] = str(self.base / named)
        found = installer.git_bash(environ)
        return found if not found else found.relative_to(self.base).as_posix()

    def test_it_is_found_where_claude_code_looks(self):
        self.assertEqual(self.find("Git/cmd"), "Git/bin/bash.exe")
        self.assertEqual(self.find("System32", "Git/cmd"), "Git/bin/bash.exe")
        self.assertEqual(self.find(named="named/bash.exe"), "named/bash.exe")
        # Claude Code ignores a variable naming another file, or none that is there, and looks on.
        self.assertEqual(self.find("Git/cmd", named="named/git-bash.exe"), "Git/bin/bash.exe")
        self.assertEqual(self.find("Git/cmd", named="named/missing/bash.exe"), "Git/bin/bash.exe")
        with patch.object(installer, "GIT_FOLDERS", (str(self.base / "Program Files/Git"),)):
            self.assertEqual(self.find("MinGit/cmd"), "Program Files/Git/bin/bash.exe")

    def test_mingit_or_another_bash_is_not_git_bash(self):
        # The positive control: MinGit's git first on PATH, a real Git for Windows after it. Claude Code takes the
        # bash of the Git of the git on PATH: MinGit has none, so there is no Git Bash (looking on, or taking any
        # bash or sh under it, would say there is one, and the hooks would be written for a shell that never runs
        # them).
        self.assertIsNone(self.find("MinGit/cmd", "Git/cmd"))
        self.assertIsNone(self.find("MinGit/mingw64/bin"))
        self.assertIsNone(self.find("System32"))            # WSL's bash, never Git Bash
        self.assertIsNone(self.find())
        self.assertIsNone(self.find(named="named/missing/bash.exe"))
        self.assertEqual(self.find("Git/cmd", "MinGit/cmd"), "Git/bin/bash.exe")

    def test_where_it_is_not_sure_there_is_none(self):
        # Claude Code may not go up from the git of mingw64/bin (first on a Git Bash terminal's PATH) to its Git: a
        # new hook written for sh would then run nowhere, one written for PowerShell names its shell (NOT_SURE, false
        # as none; a hook already there keeps its shell: FormFollowsShellTests). The positive control: the same Git's
        # cmd/ first. MinGit's mingw64/bin is sure: no bin/bash.exe to go up to.
        self.assertIs(self.find("Git/mingw64/bin", "Git/cmd"), installer.NOT_SURE)
        self.assertFalse(installer.NOT_SURE)
        self.assertIsNone(self.find("MinGit/mingw64/bin", "Git/cmd"))
        self.assertEqual(self.find("Git/cmd", "Git/mingw64/bin"), "Git/bin/bash.exe")
        # Claude Code takes the variable only as "a fixed absolute path" (its own message): a relative one, read
        # against wherever Dot Bridge runs, is not its Git Bash.
        try:
            relative = os.path.relpath(self.base / "named/bash.exe")
        except ValueError:
            self.skipTest("another drive")
        self.assertTrue(Path(relative).is_file())
        self.assertIsNone(installer.git_bash({"PATH": "", "CLAUDE_CODE_GIT_BASH_PATH": relative}))
        self.assertEqual(self.find(named="named/bash.exe"), "named/bash.exe")   # the same file, absolute

    def test_the_form_follows_what_is_found(self):
        root, folder = Path(os.path.abspath("install")), Path(os.path.abspath("work"))
        for found in (Path("C:/Program Files/Git/bin/bash.exe"), None):
            with self.subTest(git_bash=found), patch.object(installer, "git_bash", return_value=found), \
                    patch.object(installer, "claude_version", return_value=(2, 1, 138)):   # one that needs a shell
                entry = installer.hook_entry(root, folder, "handoff-inbox")
                if os.name == "nt" and found is None:
                    self.assertEqual(entry, {"type": "command", "shell": "powershell",
                                             "command": installer._ps_command(root, folder, "handoff-inbox")})
                else:
                    self.assertEqual(entry, {"type": "command",
                                             "command": installer._sh_command(root, folder, "handoff-inbox")})
                # Either form is this installation's (merging, taking back and the dialog know both).
                for command in (installer._ps_command(root, folder, "handoff-inbox"),
                                installer._sh_command(root, folder, "handoff-inbox")):
                    self.assertEqual(installer._hook_call(command, (root,)), (root, "handoff-inbox", False))

    def test_a_portable_install_runs_its_own_python(self):
        # r-map step 8: the hooks of a portable installation run its bundled Python (runtime/cpython), in both forms,
        # and are its own; a script installation's run its venv's. Positive control: without the layout file, venv.
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            root, folder = Path(temp) / "Dot Bridge", Path(temp) / "work"
            (root / "runtime").mkdir(parents=True)
            self.assertIn("venv", installer._sh_command(root, folder, "handoff-inbox"))
            (root / "runtime/portable.json").write_text("{}", "utf-8")
            bundled = (root / "runtime/cpython/python.exe").as_posix()
            for command in (installer._ps_command(root, folder, "handoff-inbox"),
                            installer._sh_command(root, folder, "handoff-inbox")):
                with self.subTest(command=command[:12]):
                    self.assertIn(bundled, command.replace("\\", "/"))
                    self.assertNotIn("venv", command)
                    self.assertEqual(installer._hook_call(command, (root,)), (root, "handoff-inbox", False))


class FormFollowsShellTests(HookFixture):
    """When what a Claude Code that needs a shell for its hooks would run them in changes (Git Bash installed or
    removed), installing, upgrading, syncing and Dot Bridge's start write this installation's hooks again in the form
    for it, and nothing else."""

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(installer, "claude_version", return_value=(2, 1, 138)))

    def test_a_hook_is_for_the_shell_it_names_or_its_form_says(self):
        # installer.entry_shell: the shell a hook already there keeps where Git Bash cannot be told.
        folder = self.folder / "work"
        ps = installer.hook_entry(self.root, folder, installer.REPORT, "powershell")
        sh = installer.hook_entry(self.root, folder, installer.REPORT, "bash")
        self.assertEqual(installer.entry_shell(ps), "powershell")
        self.assertEqual(installer.entry_shell({k: v for k, v in ps.items() if k != "shell"}), "powershell")
        self.assertEqual(installer.entry_shell(sh), "bash")
        self.assertEqual(installer.entry_shell(dict(sh, shell="powershell")), "powershell")

    def test_the_hooks_are_written_again_for_the_shell_found_and_only_they(self):
        if os.name != "nt":
            self.skipTest("one form outside Windows")
        from swall.tray import core
        self.add()
        work = self.work.repo.resolve()
        path = work / ".claude/settings.local.json"
        mine = {"type": "command", "command": "echo mine"}
        (self.folder / "other install").mkdir()
        (self.folder / "other install/main.py").write_text("", "utf-8")   # another installation, still there
        other = {"type": "command", "command": installer._sh_command(self.folder / "other install", work)}
        with patch.object(installer, "git_bash", return_value=None):
            self.api().client_link_workdir(KEY, str(work), True, None, True)
            settings = read_json(path)
            settings["hooks"]["SessionStart"].append({"matcher": "resume", "hooks": [other]})
            settings["hooks"]["UserPromptSubmit"][0]["hooks"].append(mine)
            write_json(path, settings)
            self.assertEqual(_outdated(self.root, read_json(self.config)), [])
            with patch.object(hooks, "install", side_effect=AssertionError("nothing to write")):
                self.assertTrue(hooks.startup(self.root, read_json(self.config), self.store.data))
        before = read_json(path)
        ours = [h for event in before["hooks"].values() for g in event for h in g["hooks"] if h.get("shell")]
        self.assertEqual(len(ours), len(installer.HOOK_SUBCOMMANDS))   # the PowerShell form, naming its shell
        with patch.object(installer, "git_bash", return_value=Path("C:/Program Files/Git/bin/bash.exe")):
            self.assertEqual(_outdated(self.root, read_json(self.config)), [work])
            core._reform_hooks(self.store.data)   # Dot Bridge starts
            after = read_json(path)
            self.assertEqual(_outdated(self.root, read_json(self.config)), [])
        self.assertEqual([h for event in after["hooks"].values() for g in event for h in g["hooks"]
                          if installer._hook_call(installer._command_text(h), (self.root,))[0] == self.root],
                         [installer.hook_entry(self.root, work, sub, "bash") for sub in installer.HOOK_SUBCOMMANDS])
        self.assertFalse([h for event in after["hooks"].values() for g in event for h in g["hooks"] if h.get("shell")])
        # The user's own hook and another installation's are as they were, where they were.
        self.assertEqual(after["hooks"]["SessionStart"][1], {"matcher": "resume", "hooks": [other]})
        self.assertEqual(after["hooks"]["UserPromptSubmit"][0]["hooks"][-1], mine)
        self.assertEqual(after["env"], before["env"])
        self.assertEqual(self.status(work), "")
        # Git Bash gone again: back to the PowerShell form, at the next sync too.
        with patch.object(installer, "git_bash", return_value=None):
            hooks.sync(self.root, read_json(self.config))
        self.assertEqual(read_json(path), before)

    def test_where_git_bash_cannot_be_told_the_hooks_there_keep_their_shell(self):
        # A Git Bash terminal puts its mingw64/bin first on PATH, from where Claude Code may not go up to Git Bash
        # (install_snapshot.NOT_SURE). The hooks already there keep the shell they were written for, written again
        # only for the install folder as it is now and the current form; one added now follows what is found
        # (PowerShell). The positive control: none found for sure writes them all for PowerShell.
        if os.name != "nt":
            self.skipTest("one form outside Windows")
        from swall.tray import core
        self.add()
        work = self.work.repo.resolve()
        path = work / ".claude/settings.local.json"

        def ours():
            calls = [(installer._hook_call(installer._command_text(h), (self.root,)), h)
                     for event in read_json(path)["hooks"].values() for g in event for h in g["hooks"]]
            return {call[1]: h for call, h in calls if call[0] == self.root}

        with patch.object(installer, "git_bash", return_value=Path("C:/Program Files/Git/bin/bash.exe")):
            self.api().client_link_workdir(KEY, str(work), True, True)   # the reminder, for sh
        settings = read_json(path)
        for group in settings["hooks"]["SessionStart"]:   # in the older form, before the guard
            group["hooks"] = [dict(h, command=installer._unguarded_command(self.root, work, installer.REPORT))
                              for h in group["hooks"]]
        write_json(path, settings)
        self.assertEqual(list(ours()), [installer.REPORT])
        with patch.object(installer, "git_bash", return_value=installer.NOT_SURE):
            self.assertTrue(hooks.keeps_shells(self.root))
            self.assertEqual(_outdated(self.root, read_json(self.config)), [work])   # the older form
            core._reform_hooks(self.store.data)   # Dot Bridge starts
            self.assertEqual(_outdated(self.root, read_json(self.config)), [])
            report = installer.hook_entry(self.root, work, installer.REPORT, "bash")
            self.assertEqual(ours(), {installer.REPORT: report})
            # The handoff dialog's tick adds the hooks for running sessions: those follow what is found.
            self.api().client_link_workdir(KEY, str(work), True, None, True)
            found = ours()
            self.assertEqual(found.pop(installer.REPORT), report)
            self.assertEqual(found, {sub: installer.hook_entry(self.root, work, sub, "powershell")
                                     for sub in installer.RUNNING})
            self.assertEqual(_outdated(self.root, read_json(self.config)), [])
        with patch.object(installer, "git_bash", return_value=None):   # none, for sure
            self.assertFalse(hooks.keeps_shells(self.root))
            self.assertEqual(_outdated(self.root, read_json(self.config)), [work])
            core._reform_hooks(self.store.data)
            self.assertEqual(ours(), {sub: installer.hook_entry(self.root, work, sub, "powershell")
                                      for sub in installer.HOOK_SUBCOMMANDS})


class InstalledVersionTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = base / "install"
        self.data = self.root / "data"
        self.version = self.root / "swall/VERSION"
        self.version.parent.mkdir(parents=True)
        self.groups = []
        self.globals = {name: base / "home" / name for name in hooks.GLOBAL_NAMES}
        (base / "home").mkdir()
        # Global instructions must stay untracked even when TEMP is inside a Git checkout.
        Git(base / "home", create_hooks=False).run("init", "-q")
        (base / "home/.gitignore").write_text("*\n", "ascii")
        self.enterContext(patch.object(hooks, "targets", return_value=self.globals))

    def link(self, name, *, legacy=False):
        folder = self.root.parent / name
        folder.mkdir()
        Git(folder, create_hooks=False).run("init", "-q")
        key = "Acme/" + name
        entry = dict(key=key, github=key, me="bob", path=str(folder), scope="repo")
        if not legacy:
            entry.update(path=str(self.root / name), workdir=str(folder))
        self.groups.append(entry)
        write_json(self.root / "config.json", dict(repos=self.groups, ai_backend="none"))
        hooks.install(self.root, folder, "bob", group=key)
        return folder / hooks.FILES[0]

    def start(self, version):
        from swall.tray import core
        if version:
            self.version.write_text(version, "ascii")
        core._reform_hooks(self.data)

    def events(self):
        return [row for path in sorted((self.data / "logs").glob("*.log"))
                for row in map(json.loads, path.read_text("utf-8").splitlines())
                if row["event"].startswith("hook_restore")]

    def test_upgrade_restores_only_enabled_reminder_once_and_respects_removed_sections(self):
        enabled = self.link("enabled")
        disabled = self.link("disabled")
        self.start("1.0.0")
        hooks.take_back(self.root, disabled.parent.parent, "bob", None)
        enabled.unlink()
        for path in self.globals.values():
            self.assertIn(hooks.BEGIN, path.read_text("utf-8"))
            path.write_text("Personal instructions", "utf-8")
        self.start("1.1.0")
        self.assertTrue(hooks.current(self.root, enabled.parent.parent))
        self.assertFalse(hooks.view_running(self.root, self.groups[0]))
        self.assertFalse(disabled.exists())
        for path in self.globals.values():
            self.assertEqual(path.read_text("utf-8"), "Personal instructions")
        event, = self.events()
        self.assertEqual((event["event"], event["folder"], event["version"]),
                         ("hook_restored", str(enabled.parent.parent), "1.1.0"))
        enabled.unlink()
        self.start("1.1.0")
        self.assertFalse(enabled.exists())
        self.assertEqual(self.events(), [event])

    def test_first_version_merges_legacy_reminder_after_a_failed_folder(self):
        broken = self.link("broken")
        legacy = self.link("legacy", legacy=True)
        broken.write_text("{", "utf-8")
        write_json(legacy, {"permissions": {"allow": ["Read"]}})
        self.start(None)
        self.assertNotIn("hooks", read_json(legacy))
        self.start("2.0.0")
        self.assertEqual(broken.read_text("utf-8"), "{")
        self.assertTrue(hooks.current(self.root, legacy.parent.parent))
        self.assertEqual(read_json(legacy)["permissions"], {"allow": ["Read"]})
        self.assertEqual([(e["event"], e["repo"]) for e in self.events()],
                         [("hook_restore_failed", "Acme/broken"), ("hook_restored", "Acme/legacy")])
        broken.unlink()
        self.start("2.0.0")
        self.assertFalse(broken.exists())
        self.assertEqual(len(self.events()), 2)

    def test_upgrade_keeps_what_the_user_made_theirs(self):
        theirs, named, plain = (self.link(name) for name in ("theirs", "named", "plain"))
        self.start("1.0.0")
        rules = plain.parent.parent / hooks.RULES
        self.assertIn(hooks.BEGIN, rules.read_text("utf-8"))
        rules.unlink()
        # The report with a command of the user's after it: one more beside it would say the report twice.
        settings = read_json(theirs)
        add_command(settings["hooks"]["SessionStart"][0]["hooks"][0])
        write_json(theirs, settings)
        extended = theirs.read_bytes()
        # The hook gone, and a name the user set since.
        settings = read_json(named)
        del settings["hooks"]
        settings["env"]["BRIDGE_ME"] = "robert"
        write_json(named, settings)
        plain.unlink()
        self.start("1.1.0")
        self.assertEqual(theirs.read_bytes(), extended)
        self.assertEqual(read_json(named)["env"]["BRIDGE_ME"], "robert")
        self.assertEqual(read_json(plain)["env"]["BRIDGE_ME"], "bob")
        for path in (named, plain):
            self.assertTrue(hooks.current(self.root, path.parent.parent))
        self.assertFalse(rules.exists())
        self.assertEqual([(e["event"], e["repo"]) for e in self.events()],
                         [("hook_restored", "Acme/named"), ("hook_restored", "Acme/plain")])

    def test_upgrade_leaves_a_reminder_switched_off_over_settings_nobody_can_read(self):
        # Switching off finds no hook of ours and cannot take BRIDGE_ME back: the record stays, as switched off.
        path = self.link("legacy", legacy=True)
        folder = path.parent.parent
        self.start("1.0.0")
        path.write_text("{", "utf-8")
        hooks.take_back(self.root, folder, "bob", None)
        rec, = hooks.load(self.root)
        self.assertIs(rec["on"], False)
        write_json(path, {"permissions": {}})
        self.start("1.1.0")
        self.assertEqual(read_json(path), {"permissions": {}})
        self.assertEqual(self.events(), [])


class StartTests(HookFixture):
    """Dot Bridge's start (the resident's thread: tray core._reform_hooks, hooks.startup) writes this installation's
    hooks again only where upgrading would (the reminder on), the same ones and no more: never the reminder the user
    took out by hand, nor the hooks for running sessions where they are not; a hook written through another spelling
    of the install folder (recorded: a link, a portable folder before it moved) is replaced, not doubled; a stray hook
    for running sessions, which merging leaves as it is, does not make the folder outdated."""

    def setUp(self):
        super().setUp()
        self.add()
        self.wd = self.work.repo.resolve()
        self.path = self.wd / ".claude/settings.local.json"
        # Found: the sh form, on any platform.
        self.enterContext(patch.object(installer, "git_bash", return_value=Path("C:/Program Files/Git/bin/bash.exe")))

    def own(self, roots=None):
        """(event, subcommand, command) of each hook in the folder's settings one of roots wrote."""
        roots = roots or (self.root,)
        rows = []
        for name, groups in read_json(self.path).get("hooks", {}).items():
            for group in groups:
                for entry in group["hooks"]:
                    target, sub, extended = installer._hook_call(installer._command_text(entry), tuple(roots))
                    if target in roots and not extended:
                        rows.append((name, sub, installer._command_text(entry)))
        return rows

    def subs(self, roots=None):
        return [sub for _, sub, _ in self.own(roots)]

    def start(self):
        from swall.tray import core
        core._reform_hooks(self.store.data)   # Dot Bridge starts

    def outdated(self):
        return _outdated(self.root, read_json(self.config))

    def older(self, keep=lambda event, sub: True):
        """This installation's hooks in the folder written again in the older unguarded form (outdated now), the ones
        keep refuses taken out."""
        settings = read_json(self.path)
        for name, groups in settings["hooks"].items():
            for group in groups:
                rows = []
                for entry in group["hooks"]:
                    target, sub, _ = installer._hook_call(installer._command_text(entry), (self.root,))
                    if target == self.root and not keep(name, sub):
                        continue
                    if target == self.root:
                        entry = dict(entry, command=installer._unguarded_command(self.root, self.wd, sub))
                        entry.pop("args", None)
                    rows.append(entry)
                group["hooks"] = rows
        write_json(self.path, settings)

    def test_the_start_runs_beside_the_icon_under_the_scan_lock(self):
        # The resident's thread: hooks.startup with the configuration as Dot Bridge reads it, holding the scan lock;
        # one it cannot have in a minute leaves it to the next start.
        from swall.tray import core
        from swall.state import FileLock, LockBusy
        held = []
        with patch.object(hooks, "startup", side_effect=lambda *args: held.append(
                (self.store.data / "scan.lock").is_file()) or True) as startup:
            self.start()
        startup.assert_called_once_with(self.store.data.parent, read_json(self.config), self.store.data)
        self.assertEqual(held, [True])   # under the scan lock
        with patch.object(hooks, "startup") as startup, patch.object(FileLock, "__enter__", side_effect=LockBusy):
            core._reform_hooks(self.store.data)
        startup.assert_not_called()

    def test_a_window_leaves_it_to_the_resident(self):
        # The start does it once, in the resident's thread (Windows and macOS alike): opening a window (webui.Api,
        # in the resident on Windows, a process of its own on macOS) does not do it again.
        with patch.object(hooks, "startup") as startup:
            self.api()
        startup.assert_not_called()

    def test_the_reminder_taken_out_by_hand_is_not_put_back(self):
        # The session report taken out by hand, the hooks for running sessions kept, in an older form. Upgrading
        # leaves the folder as it is; so does the start.
        self.assertTrue(self.api().client_link_workdir(KEY, str(self.wd), True, None, True)["running_hooks"])
        self.older(keep=lambda event, sub: sub != installer.REPORT)
        hooks.sync(self.root, read_json(self.config))
        self.assertNotIn(installer.REPORT, self.subs())   # upgrading: out
        self.assertEqual(self.outdated(), [])
        before = self.path.read_bytes()
        self.start()
        self.assertEqual(self.path.read_bytes(), before)
        # The positive control: with the report there (in the older form too) the start writes them all again.
        self.api().client_link_workdir(KEY, str(self.wd), True, True)
        self.older()
        self.assertEqual(self.outdated(), [self.wd])
        self.start()
        self.assertEqual(sorted(self.own()), sorted((event, sub, installer.hook_command(self.root, self.wd, sub))
                                                    for event, subs in installer.HOOK_EVENTS for sub in subs))

    def test_without_the_report_the_others_count_as_off_and_the_tick_writes_them_again(self):
        # Review S1 (round 4): the report taken out by hand, then the portable folder moved. The start leaves the
        # others calling the old place (as above), so the working folder card and the handoff dialog say they are off
        # (positive control: the one taking handoffs in is still known as this installation's, all they looked at
        # before), and the dialog's tick writes them all for where the folder is now, in place, none doubled.
        (self.root / "main.py").write_text("", "utf-8")
        api = self.api()
        self.assertTrue(api.client_link_workdir(KEY, str(self.wd), True, False)["ok"])
        before = self.folder / "Dot Bridge before"
        link_folder(before, self.root)
        hooks.install(before, self.wd, "bob", group=KEY, running=True)
        settings = read_json(self.path)
        settings["hooks"]["SessionStart"][0]["hooks"] = [
            entry for entry in settings["hooks"]["SessionStart"][0]["hooks"]
            if installer._hook_call(installer._command_text(entry), (before,))[1] != installer.REPORT]   # taken out by hand
        write_json(self.path, settings)
        os.rmdir(before) if os.name == "nt" else before.unlink()   # moved: the old place is gone
        self.start()
        self.assertEqual(sorted(self.subs((before,))), sorted(installer.RUNNING))   # left as they were
        self.assertTrue(hooks.active(self.root, self.wd, installer.HANDOFF))
        self.assertIs(api.client_workdir_candidates(KEY)["running_hooks"], False)
        result = api.client_link_workdir(KEY, str(self.wd), True, None, True)   # the handoff dialog's tick
        self.assertEqual((result["session_hooks"], result["running_hooks"]), (True, True))
        self.assertEqual(sorted(self.own((self.root, before))),
                         sorted((event, sub, installer.hook_command(self.root, self.wd, sub))
                                for event, subs in installer.HOOK_EVENTS for sub in subs))
        self.assertIs(api.client_workdir_candidates(KEY)["running_hooks"], True)
        self.assertEqual(self.outdated(), [])

    def test_written_through_a_link_it_is_not_doubled(self):
        # The installer wrote the hooks through another spelling of the install folder (a link; recorded, so taking
        # back and the start know it as this installation's). The start (the resolved folder) leaves one of each,
        # in its own spelling, and finds the folder outdated no more.
        (self.root / "main.py").write_text("", "utf-8")   # an installation has one (else the link's hook is stale)
        self.assertTrue(self.api().client_link_workdir(KEY, str(self.wd), True, False)["ok"])   # linked, no hooks yet
        alias = self.folder / "install alias"
        link_folder(alias, self.root)
        hooks.install(alias, self.wd, "bob", group=KEY, running=True)   # the installer's sync, run through the link
        roots = (self.root, alias)
        self.assertEqual(sorted(self.own(roots)), sorted((event, sub, installer.hook_command(alias, self.wd, sub))
                                                         for event, subs in installer.HOOK_EVENTS for sub in subs))
        self.assertEqual(self.outdated(), [self.wd])
        self.start()
        self.assertEqual(sorted(self.own(roots)), sorted((event, sub, installer.hook_command(self.root, self.wd, sub))
                                                         for event, subs in installer.HOOK_EVENTS for sub in subs))
        self.assertEqual(self.outdated(), [])
        self.assertEqual(self.status(self.wd), "")

    def test_a_portable_folder_moved_since_has_its_hooks_follow_it(self):
        # r-map should-2: the hooks were written from where the installation was (recorded as a spelling of it);
        # the folder moved, the old one is gone. The start writes each of them again for where it is now, the hooks
        # for running sessions with them, none doubled, BRIDGE_ME as it was. Positive control: without the old
        # spelling recorded, the old hooks are not this installation's (another one's, gone: dropped as stale and
        # written again at the end of the list instead of in place).
        (self.root / "main.py").write_text("", "utf-8")
        self.assertTrue(self.api().client_link_workdir(KEY, str(self.wd), True, False)["ok"])
        before = self.folder / "Dot Bridge before"
        link_folder(before, self.root)
        hooks.install(before, self.wd, "bob", group=KEY, running=True)
        settings = read_json(self.path)
        settings["env"]["BRIDGE_ME"] = "bob (mine)"   # the user's own value since
        settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["timeout"] = 30
        write_json(self.path, settings)
        os.rmdir(before) if os.name == "nt" else before.unlink()   # moved: the old place is gone (the link only)
        self.assertFalse(before.exists())
        with patch.object(hooks, "aliases", return_value=()):
            self.assertFalse(hooks.active(self.root, self.wd, installer.HANDOFF))   # control: not known as ours
        self.assertTrue(hooks.active(self.root, self.wd, installer.HANDOFF))
        self.start()
        after = read_json(self.path)
        self.assertEqual(sorted(self.own((self.root, before))),
                         sorted((event, sub, installer.hook_command(self.root, self.wd, sub))
                                for event, subs in installer.HOOK_EVENTS for sub in subs))
        self.assertEqual(after["hooks"]["UserPromptSubmit"][0]["hooks"][0].get("timeout"), 30)
        self.assertEqual(after["env"]["BRIDGE_ME"], "bob (mine)")
        self.assertEqual(self.outdated(), [])

    def test_an_older_whole_repository_groups_own_clone_is_written_again_too(self):
        # A group from before working folders (no workdir key): older versions wrote the hook into its own clone. The
        # start writes it again there, as upgrading does; a clone without one stays without.
        other = self.clone("second")
        config = read_json(self.config)
        config["repos"] += [dict(name="legacy", path=str(self.wd), me="bob", branch="main"),
                            dict(name="legacy 2", path=str(other), me="bob", branch="main")]
        write_json(self.config, config)
        self.path.parent.mkdir()
        write_json(self.path, {"env": {"BRIDGE_ME": "bob"}, "hooks": {"SessionStart": [
            {"hooks": [{"type": "command", "command": installer._unguarded_command(self.root, self.wd)}]}]}})
        self.assertEqual(self.outdated(), [self.wd])
        self.start()
        self.assertEqual(self.own(), [("SessionStart", installer.REPORT, installer.hook_command(self.root, self.wd))])
        self.assertEqual(self.status(self.wd), "")
        self.assertFalse(self.written(other))

    def test_the_hooks_for_running_sessions_are_never_added(self):
        # The reminder only, in an older form: the start writes the report again, and nothing for running sessions.
        self.api().client_link_workdir(KEY, str(self.wd), True, True)
        self.older()
        self.assertTrue(self.outdated())
        self.start()
        self.assertEqual(self.own(), [("SessionStart", installer.REPORT, installer.hook_command(self.root, self.wd))])
        self.assertEqual(sorted(read_json(self.path)["hooks"]), ["SessionStart"])

    def test_a_missing_one_of_them_is_written_back_where_the_one_taking_handoffs_in_is(self):
        # The SessionEnd hook taken out by hand, the one taking handoffs in kept: not as merging writes them (it
        # puts the four back together), so the start writes them again, as upgrading would.
        self.api().client_link_workdir(KEY, str(self.wd), True, None, True)
        settings = read_json(self.path)
        del settings["hooks"]["SessionEnd"]
        write_json(self.path, settings)
        self.assertEqual(self.outdated(), [self.wd])
        self.start()
        self.assertEqual(sorted(read_json(self.path)["hooks"]),
                         ["FileChanged", "PermissionRequest", "SessionEnd", "SessionStart",
                                              "UserPromptSubmit"])
        self.assertEqual(self.outdated(), [])

    def test_a_stray_hook_for_running_sessions_does_not_make_the_folder_outdated(self):
        # UserPromptSubmit taken out by hand, the session-start hook left there in an older form: merging leaves it
        # as it is, so it is not outdated (else every start would write again).
        self.api().client_link_workdir(KEY, str(self.wd), True, None, True)
        settings = read_json(self.path)
        del settings["hooks"]["UserPromptSubmit"]
        write_json(self.path, settings)
        self.older(keep=lambda event, sub: sub != installer.REPORT)
        settings = read_json(self.path)
        settings["hooks"]["SessionStart"][0]["hooks"].insert(0, installer.hook_entry(self.root, self.wd))
        write_json(self.path, settings)   # the report in the current form
        self.assertEqual(self.outdated(), [])
        # A key the user added to this installation's hook (a timeout) is no reason to write it again either.
        settings["hooks"]["SessionStart"][0]["hooks"][0]["timeout"] = 30
        write_json(self.path, settings)
        self.assertEqual(self.outdated(), [])


if __name__ == "__main__":
    unittest.main()
