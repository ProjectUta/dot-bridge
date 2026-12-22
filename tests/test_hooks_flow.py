"""The whole life of what Dot Bridge writes into the user's folders and global AI files (swall.hooks, one place), on
real Git repositories: linking, upgrading, switching the analysis backend, turning the global instructions on and
off, unlinking, linking again (a linked worktree, a submodule), leaving, every kind of uninstall, and an install
folder deleted by hand. After each step: nothing shows in `git status`, the exclude files hold only the lines still
needed, and what the user wrote (their settings, a command they added to the hook, their backup, their exclude
lines, their text in the global files) is as they left it; instructions are on by default, and an
uninstall never stops for the user's own files.
"""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import install_snapshot as installer
from swall import backends, hooks, maintenance
from swall.gitio import Git
from swall.state import read_json, write_json
from tests.test_groupadmin import KEY
from tests.test_hooks import HookFixture

WALL = Path(installer.__file__).resolve().parent
USER = {"permissions": {"allow": ["Read"]}}


class FlowTests(HookFixture):
    def setUp(self):
        super().setUp()
        self.push = False   # leaving only removes the group from this device
        self.global_file = hooks.targets()["Claude Code"]
        self.global_file.parent.mkdir(parents=True)
        self.global_file.write_bytes(b"# my own rules\r\n")
        self.work_dir = self.work.repo.resolve()
        exclude = self.exclude_file(self.work_dir)
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_bytes((exclude.read_bytes() if exclude.exists() else b"") + b"*.log\n")   # the user's own line
        self.excluded = exclude.read_bytes()
        self.settings_file = self.work_dir / ".claude/settings.local.json"
        self.settings_file.parent.mkdir()
        write_json(self.settings_file, USER)   # the user's own, as Claude Code writes them
        self.original = self.settings_file.read_bytes()

    def clean(self, *folders):
        for folder in folders:
            self.assertEqual(self.status(folder), "", folder)

    def turn_global(self, api, on):
        self.assertTrue(api.client_set_preferences(dict(global_instructions=on))["ok"])

    def uninstall(self, kind):
        """Each way of uninstalling takes back through install_snapshot.unmerge_all: the portable app's step, and the
        command the Windows and macOS scripts run (the same command line, as they run it)."""
        if kind == "portable":
            return maintenance.clean_rules(self.root)
        done = subprocess.run([sys.executable, "-I", "-B", str(WALL / "install_snapshot.py"), "--unmerge-settings",
                               str(self.root)], capture_output=True,
                              # Not this computer's Startup folder: a shortcut there is not the fixture's to look at.
                              env=dict(os.environ, DOTBRIDGE_LANG="en", APPDATA=str(self.folder / "appdata")))
        self.assertEqual(done.returncode, 0, done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace"))
        return done.stdout.decode("utf-8").splitlines()

    def submodule(self):
        """A superproject with the group's repository as a submodule: its own exclude file is under the
        superproject's .git/modules."""
        top = self.folder / "super"
        top.mkdir()
        git = Git(top, create_hooks=False)
        git.run("init", "-q")
        git.run("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(self.origin), "chat")
        sub = (top / "chat").resolve()
        Git(sub, create_hooks=False).run("remote", "set-url", "origin", "https://github.com/acme/chat.git")
        git.run("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "sub")
        return top, sub

    def test_link_upgrade_switch_global_unlink_relink_leave_and_uninstall(self):
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        self.add()
        api = self.api()

        # Linking (Claude is the analysis backend: the hook by default): the user's settings keep what they had,
        # Git shows nothing; CLAUDE.local.md and the global file get the handoff section.
        self.assertIs(api.client_link_workdir(KEY, str(self.work_dir))["session_hooks"], True)
        merged = read_json(self.settings_file)
        self.assertEqual((merged["permissions"], merged["env"]), (USER["permissions"], {"BRIDGE_ME": "bob"}))
        self.assertEqual(self.settings_file.with_name("settings.local.json.bak").read_bytes(), self.original)
        self.assertTrue((self.work_dir / hooks.RULES).exists())
        self.assertIn(hooks.BEGIN.encode(), self.global_file.read_bytes())
        self.assertTrue(self.exclude(self.work_dir).startswith(self.excluded))
        self.clean(self.work_dir)
        linked = self.settings_file.read_bytes(), self.exclude(self.work_dir)

        # The user adds a command of their own after the hook (then it is theirs) in a hook of their own.
        settings = read_json(self.settings_file)
        mine = dict(type="command", command=self.ours(self.work_dir) + " && echo mine")
        settings["hooks"]["SessionStart"].append({"hooks": [mine]})
        write_json(self.settings_file, settings)
        linked = self.settings_file.read_bytes(), linked[1]

        # Upgrading and switching the analysis backend keep what is there, byte for byte.
        with redirect_stdout(StringIO()):
            installer.report_setup(self.root, dict(read_json(self.config), ai_backend="claude"), preview=False,
                                   check=False)
        backends.save_selection(read_json(self.config), self.store.data, "none")
        self.assertTrue(hooks.startup(self.root, read_json(self.config)))
        self.assertEqual((self.settings_file.read_bytes(), self.exclude(self.work_dir)), linked)
        self.clean(self.work_dir)

        # The global instructions on: the section after the user's own text; off: the user's text as it was.
        self.turn_global(api, True)
        self.assertTrue(self.global_file.read_bytes().startswith(b"# my own rules\r\n" + hooks.BEGIN.encode()))
        self.assertIn(str(self.work_dir).encode(), self.global_file.read_bytes().replace(b"\\\\", b"\\"))
        self.assertTrue(api.client_set_preferences(dict(project_instructions=True))["ok"])
        self.assertIn(hooks.BEGIN, (self.work_dir / hooks.RULES).read_text("utf8"))
        self.clean(self.work_dir)
        self.turn_global(api, False)
        self.assertEqual(self.global_file.read_bytes(), b"# my own rules\r\n")
        self.turn_global(api, True)

        # Unlinking: the hook and BRIDGE_ME go, the user's command stays (theirs), so do their settings.
        self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
        self.assertEqual(read_json(self.settings_file), dict(USER, hooks={"SessionStart": [{"hooks": [mine]}]}))
        self.assertFalse((self.work_dir / hooks.RULES).exists())
        self.assertTrue(self.exclude(self.work_dir).startswith(self.excluded))
        self.clean(self.work_dir)

        # Linking again, a linked worktree of the same repository: it reads the main clone's exclude file.
        tree = self.folder / "linked tree"
        self.work.run("worktree", "add", "-q", "--detach", str(tree))
        tree = tree.resolve()
        self.assertTrue(api.client_link_workdir(KEY, str(tree), True, True)["ok"])
        self.assertTrue((tree / hooks.RULES).exists())
        self.clean(self.work_dir, tree)
        # The user changes their settings there (Claude Code adds a permission): the backup now differs.
        settings = read_json(tree / ".claude/settings.local.json")
        settings["permissions"] = {"allow": ["Write"]}
        write_json(tree / ".claude/settings.local.json", settings)

        # Leaving: taken back as unlinking does; the backup that differs is the user's and stays, the lines that
        # keep it (and the user's settings) out of Git stay too.
        preview = api.client_leave_group_preview(KEY)
        self.assertIn(str(tree), preview["description"])
        self.assertTrue(api.client_leave_group_confirm(KEY, preview["preview_hash"])["ok"])
        self.assertEqual(read_json(tree / ".claude/settings.local.json"), {"permissions": {"allow": ["Write"]}})
        self.assertFalse((tree / hooks.RULES).exists())
        self.clean(self.work_dir, tree)
        # No group left, no other device: the global section has nothing to say and goes.
        self.assertEqual(self.global_file.read_bytes(), b"# my own rules\r\n")

        # Uninstalling does not stop for the user's backup; it says what it keeps.
        said = self.uninstall("portable")
        self.assertTrue(any("settings.local.json.bak" in line for line in said), said)
        self.assertTrue(any("ignore rules" in line or "忽略规则" in line or "除外ルール" in line for line in said), said)
        self.assertEqual(read_json(tree / ".claude/settings.local.json"), {"permissions": {"allow": ["Write"]}})
        self.assertEqual(read_json(self.settings_file), dict(USER, hooks={"SessionStart": [{"hooks": [mine]}]}))
        self.clean(self.work_dir, tree)
        self.assertEqual(self.global_file.read_bytes(), b"# my own rules\r\n")
        # Once the user's files there are gone, so are the lines (any later uninstall or sync).
        shutil.rmtree(tree / ".claude")
        shutil.rmtree(self.work_dir / ".claude")
        self.uninstall("script")
        self.assertEqual(self.exclude(self.work_dir), self.excluded)
        self.assertEqual(self.rows(), [])

    def test_each_uninstall_takes_back_everything_and_a_deleted_installation_runs_nothing(self):
        top, sub = self.submodule()
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        self.add()
        api = self.api()
        self.assertTrue(api.client_set_preferences(dict(project_instructions=True))["ok"])
        self.turn_global(api, True)
        for kind, folder in (("portable", sub), ("script", sub), ("portable", self.work_dir), ("script", self.work_dir)):
            with self.subTest(kind=kind, folder=str(folder)):
                excluded, shown = self.exclude(folder), self.status(folder)
                self.assertTrue(api.client_link_workdir(KEY, str(folder), True, True)["ok"])
                self.assertTrue((folder / hooks.RULES).exists())
                self.assertIn(hooks.BEGIN.encode(), self.global_file.read_bytes())
                self.clean(folder, top)
                command = self.ours(folder)
                self.uninstall(kind)
                settings = folder / ".claude/settings.local.json"
                if folder == sub:
                    # Nothing of the user's there: all of it goes, the exclude file as it was.
                    self.assertFalse(settings.exists())
                    self.assertEqual(self.exclude(folder), excluded)
                else:
                    # The user's own settings stay as they were, and show in git status as they did before linking.
                    self.assertEqual(settings.read_bytes(), self.original)
                    self.assertEqual(self.exclude(folder), excluded)
                self.assertFalse((folder / hooks.RULES).exists())
                self.assertEqual(self.global_file.read_bytes(), b"# my own rules\r\n")
                self.assertEqual(self.status(folder), shown)
                self.clean(top)
                # As after an uninstall that kept the files and the data: the group is still linked there.
                api = self.api()
                self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
        # The install folder deleted by hand: the hook a folder still has runs nothing and succeeds.
        if shutil.which("bash"):
            done = subprocess.run(["bash", "-c", command.replace(str(self.root.as_posix()),
                                                                 (self.folder / "gone").as_posix())],
                                  capture_output=True)
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_file_of_the_users_named_as_the_backup_is_never_overwritten(self):
        # The user's own settings.local.json.bak (another tool's, or a copy they made) is theirs: linking, the tick
        # off and on, upgrading and uninstalling leave it byte for byte.
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        backup = self.settings_file.with_name("settings.local.json.bak")
        backup.write_bytes(b'{"mine": "before Dot Bridge"}\n')
        shown = self.status(self.work_dir)
        self.add()
        api = self.api()
        self.assertTrue(api.client_link_workdir(KEY, str(self.work_dir), True, True)["ok"])
        self.assertTrue(api.client_link_workdir(KEY, str(self.work_dir), True, False)["ok"])
        self.assertTrue(api.client_link_workdir(KEY, str(self.work_dir), True, True)["ok"])
        with redirect_stdout(StringIO()):
            installer.report_setup(self.root, dict(read_json(self.config), ai_backend="claude"), preview=False,
                                   check=False)
        self.uninstall("portable")
        self.assertEqual(backup.read_bytes(), b'{"mine": "before Dot Bridge"}\n')
        self.assertEqual(self.settings_file.read_bytes(), self.original)
        self.assertEqual(self.status(self.work_dir), shown)   # both the user's: as git status showed them before

    def test_startup_discovers_tools_and_respects_saved_off(self):
        self.add(workdir=self.work_dir)
        api = self.api()
        codex = hooks.targets()["Codex CLI"]
        codex.parent.mkdir()
        self.assertTrue(hooks.startup(self.root, read_json(self.config)))
        self.assertTrue(codex.exists())
        self.assertIn(hooks.BEGIN.encode(), codex.read_bytes())
        self.turn_global(api, False)
        self.assertTrue(api.client_set_preferences(dict(project_instructions=False))["ok"])
        self.assertTrue(hooks.startup(self.root, read_json(self.config)))
        self.assertFalse(codex.exists() or (self.work_dir / hooks.RULES).exists())
        self.assertEqual(self.global_file.read_bytes(), b"# my own rules\r\n")
        self.turn_global(api, True)
        self.assertTrue(codex.exists())

    def test_startup_remembers_manual_removal_in_both_files(self):
        self.add(workdir=self.work_dir)
        local = self.work_dir / hooks.RULES
        self.assertTrue(local.exists())
        self.assertIn(hooks.BEGIN.encode(), self.global_file.read_bytes())
        local.unlink()
        self.global_file.write_bytes(b"mine")
        for _ in range(2):
            self.assertTrue(hooks.startup(self.root, read_json(self.config)))
            self.assertFalse(local.exists())
            self.assertEqual(self.global_file.read_bytes(), b"mine")
        api = self.api()
        self.turn_global(api, False)
        self.turn_global(api, True)
        self.assertTrue(self.global_file.read_bytes().startswith(b"mine\n" + hooks.BEGIN.encode()))
        self.assertFalse(local.exists())
        for on in (False, True):
            self.assertTrue(api.client_set_preferences(dict(project_instructions=on))["ok"])
        self.assertIn(hooks.BEGIN.encode(), local.read_bytes())
        self.clean(self.work_dir)

    def test_relink_restores_only_the_local_section(self):
        self.add(workdir=self.work_dir)
        api = self.api()
        self.global_file.write_bytes(b"mine")
        local = self.work_dir / hooks.RULES
        local.write_bytes(b"local")
        self.assertTrue(api.client_unlink_workdir(KEY)["ok"])
        self.assertTrue(api.client_link_workdir(KEY, str(self.work_dir))["ok"])
        self.assertTrue(local.read_bytes().startswith(b"local\n" + hooks.BEGIN.encode()))
        self.assertEqual(self.global_file.read_bytes(), b"mine")
        self.clean(self.work_dir)

    def test_explicit_relink_before_refresh_and_hook_changes(self):
        before = self.status(self.work_dir)   # the user's settings reappear when the reminder is off
        self.add(workdir=self.work_dir)
        api = self.api()
        local = self.work_dir / hooks.RULES
        local.unlink()
        result = api.client_link_workdir(KEY, str(self.work_dir))
        self.assertTrue(result["ok"])
        self.assertTrue(local.exists())
        local.unlink()
        # The card sends the opposite value for a toggle, the current value for Link.
        on = not result["session_hooks"]
        self.assertTrue(api.client_link_workdir(KEY, str(self.work_dir), session_hooks=on)["ok"])
        self.assertFalse(local.exists())
        self.assertTrue(api.client_link_workdir(KEY, str(self.work_dir), session_hooks=on)["ok"])
        self.assertTrue(local.exists())
        self.assertEqual(self.status(self.work_dir), "" if on else before)

    def test_truncated_codex_section_names_its_file(self):
        codex = hooks.targets()["Codex CLI"]
        codex.parent.mkdir()
        self.add(workdir=self.work_dir)
        codex.write_text(hooks.BEGIN, encoding="utf8")
        with redirect_stdout(StringIO()):
            residue, = hooks.clear(self.root)
        self.assertIn("AGENTS.md", residue["reason"])
        self.assertNotIn(hooks.RULES, residue["reason"])
        self.assertEqual(codex.read_text("utf8"), hooks.BEGIN)

    def test_edited_sections_survive_refresh_switch_off_and_uninstall(self):
        self.add(workdir=self.work_dir)
        paths = [self.global_file, self.work_dir / hooks.RULES]
        for path in paths:
            self.assertTrue(path.exists())
            path.write_bytes(path.read_bytes().replace(hooks.END.encode(), b"my note\n" + hooks.END.encode()))
        before = [path.read_bytes() for path in paths]
        self.assertFalse(hooks.startup(self.root, read_json(self.config)))
        api = self.api()
        self.assertTrue(api.client_set_preferences(dict(project_instructions=False, global_instructions=False))["ok"])
        with redirect_stdout(StringIO()):
            self.assertEqual({r["path"] for r in hooks.clear(self.root)}, set(map(str, paths)))
        self.assertEqual([path.read_bytes() for path in paths], before)


class PortableMoveTests(unittest.TestCase):
    """A portable install folder moved elsewhere (README: quit, then move the whole folder): the records keep the
    folders inside it relative to it (portable.paths), and starting writes the hooks again for the new place, the
    old spelling recognised as this installation's because nothing is installed there any more."""

    def setUp(self):
        import tempfile
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.old = self.base / "Dot Bridge"
        for name in ("main.py", "runtime/portable.json", "config.json"):
            (self.old / name).parent.mkdir(parents=True, exist_ok=True)
            (self.old / name).write_text("{}" if name.endswith(".json") else "", encoding="utf-8")
        (self.old / "data").mkdir()

    @staticmethod
    def repo(folder):
        folder.mkdir(parents=True)
        git = Git(folder, create_hooks=False)
        git.run("init", "-q")
        git.run("remote", "add", "origin", "https://github.com/acme/chat.git")
        return folder.resolve()

    def test_moving_the_folder_moves_the_records_and_starting_writes_the_hooks_for_it(self):
        from unittest.mock import patch
        # The fixture has no bundled Git: the one on PATH checks the folders (what is tested is where things are).
        self.enterContext(patch("swall.toolrun.bundled", return_value=False))
        outside = self.repo(self.base / "projects" / "chat")
        inside = self.repo(self.old / "work" / "chat")
        with patch("swall.portable.ROOT", self.old):
            for folder in (outside, inside):
                hooks.install(self.old, folder, "bob", group="acme/chat")
            saved = hooks.registry(self.old).read_text("utf-8")
        self.assertIn('"./work/chat"', saved)
        self.assertIn(str(outside).replace("\\", "\\\\"), saved)
        self.assertIn('"./work/chat"', installer.identity_records(self.old).read_text("utf-8"))
        new = self.base / "moved" / "Dot Bridge"
        new.parent.mkdir()
        self.old.rename(new)
        inside = new / "work" / "chat"
        config = dict(repos=[dict(key="acme/chat", workdir=str(outside), me="bob"),
                             dict(key="acme/other", workdir="./work/chat", me="bob")])
        with patch("swall.portable.ROOT", new):
            self.assertEqual(hooks.folders(new), [outside, inside])
            self.assertTrue(hooks.startup(new, config))
            for folder in (outside, inside):
                settings = read_json(folder / ".claude/settings.local.json")
                commands = [h["command"] for g in settings["hooks"]["SessionStart"] for h in g["hooks"]]
                self.assertEqual(commands, [installer.hook_command(new, folder)])
                self.assertEqual(Git(folder, create_hooks=False).text("status", "--porcelain"), "")
            self.assertEqual(hooks.folders(new), [outside, inside])
            # And it all still comes back out by the records, as uninstalling does.
            with redirect_stdout(StringIO()):
                self.assertEqual(installer.unmerge_all(new, False, portable=True), [])
        for folder in (outside, inside):
            self.assertFalse((folder / ".claude/settings.local.json").exists())

if __name__ == "__main__":
    unittest.main()
