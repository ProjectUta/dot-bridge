"""What this installation writes into a working folder for Claude Code (swall.hooks), on real Git repositories.

The settings file and its backup never show in `git status` (the repository's own exclude file, also for a linked
worktree), a file Git tracks is never written into, and linking, turning the reminder off and on, changing the
folder, leaving the group, upgrading, switching the analysis backend and uninstalling all go through one record
(data/hook_folders.json): nothing is left behind, nothing is doubled, nothing new is written without the user, and a
hook written with another spelling of the install folder is still taken back. The hook does nothing and succeeds
once its installation is gone. The readers of BRIDGE_ME read the file it is written to.
"""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import install_snapshot as installer
from swall import backends, farewell, hooks
from swall.gitio import Git
from swall.scan import _local_identity_warning
from swall.state import read_json, write_json
from tests.test_groupadmin import KEY
from tests.test_workdir_link import WorkdirFixture, link_folder

OURS = ["/.claude/settings.local.json", "/.claude/settings.local.json.bak"]


class HookFixture(WorkdirFixture):
    def setUp(self):
        super().setUp()
        self.root = self.config.parent.resolve()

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


class LifecycleTests(HookFixture):
    def test_link_off_on_leave_never_show_in_git_and_leave_nothing(self):
        self.push = False   # leaving only removes the group from this device
        self.add()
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
                    self.assertNotIn(OURS[0], out.getvalue())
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
        data["hooks"]["SessionStart"][0]["hooks"][0]["command"] += " && echo mine"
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
        # An older version wrote its section into the user's own CLAUDE.local.md, and its exclude block, without
        # asking; with the setting off, starting takes the section out, and the block with it.
        self.add()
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
        rules.write_bytes(b"my own notes\r\n\r\n" + hooks.BEGIN.encode() + b"\r\nold text\r\n" + hooks.END.encode()
                          + b"\r\n")
        exclude.write_bytes(b"# user\n*.tmp\n# BEGIN Dot Bridge\n/CLAUDE.local.md\n# END Dot Bridge\n")
        write_json(self.store.data / "device_rules.json", {str(work): dict(
            separator="\r\n", created=False, exclude=str(exclude), join="\n")})
        self.assertEqual(self.status(work), "")
        self.assertTrue(hooks.startup(self.root, read_json(self.config), self.store.data))
        self.assertEqual(rules.read_bytes(), b"my own notes\r\n")
        self.assertEqual((self.status(work), exclude.read_bytes()), before)
        self.assertFalse((self.store.data / "device_rules.json").exists())
        self.assertEqual(self.rows(), [])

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
        left = [line for line in out.getvalue().splitlines() if OURS[0] in line]
        self.assertEqual(len(left), 1)
        self.assertIn(str(work), left[0])
        self.assertIn("git status", left[0])
        settings.unlink()
        with redirect_stdout(StringIO()) as out:
            installer.unmerge_all(self.root, False)
        self.assertNotIn(OURS[0], out.getvalue() + self.exclude(work).decode())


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
        data["hooks"]["SessionStart"][0]["hooks"][0]["command"] += " && echo mine"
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
    """The hook command does nothing and succeeds once its installation is gone (deleted by hand)."""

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
            command = installer.hook_command(root, folder)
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
        for command in (installer.hook_command(root, folder), installer._unguarded_command(root, folder)):
            self.assertEqual(hooks.parse(command, (root,)), (root, False))
            self.assertEqual(hooks.parse(command + " && echo mine", (root,)), (root, True))
        other = installer.hook_command(root.parent / "other", folder)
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
        entry = data["hooks"]["SessionStart"][0]["hooks"][0]
        entry.update(command=installer._unguarded_command(self.root, work), timeout=30)
        data["env"]["BRIDGE_ME"] = "bob-laptop"
        write_json(settings, data)
        self.assertTrue(hooks.startup(self.root, read_json(self.config), self.store.data))
        data = read_json(settings)
        self.assertEqual(data["hooks"]["SessionStart"], [{"hooks": [
            {"type": "command", "command": self.ours(work), "timeout": 30}]}])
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
    def test_a_group_added_while_the_handoff_instructions_are_on_gets_them_in_its_folder(self):
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None,
                                                           project_instructions=True))
        work = self.work.repo.resolve()
        self.add(workdir=work)
        self.assertIn(hooks.BEGIN, (work / hooks.RULES).read_text("utf-8"))
        self.assertEqual(self.status(work), "")

    def test_the_leave_preview_says_the_handoff_section_goes_too(self):
        self.push = False
        self.add()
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


if __name__ == "__main__":
    unittest.main()
