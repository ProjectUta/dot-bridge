"""Handing a letter to an open Claude Code session at once: the folder's bell and the hook that wakes a session for it
(swall.session_inbox), how that hook is written into a working folder (install_snapshot, swall.hooks), and which
session a letter goes to and what became of it (swall.handoff, the window's API).

The hook commands run in the real shells of this platform, on the minimal installation of tests.test_session_inbox;
the processes sessions are recorded with are real ones. No Claude Code is started. Fictional groups, members and
sessions only."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import install_snapshot as installer
from swall import handoff, health, hooks, session_inbox, webui
from swall.state import read_json, write_json
from tests import test_session_inbox as base
from tests.test_groupadmin import KEY
from tests.test_hooks import HookFixture
from tests.test_outbox import A, B, GROUP
from tests.test_session_inbox import event, redirect
from tests.test_workdir_link import link_folder

SESSION = "9f1c2a7e-0001"   # event()'s
SAID = "[Dot Bridge] 用户刚在 Dot Bridge 里点了“转到”，有新的交接单。"
BELL_MADE = session_inbox.bell_made   # the real one: _Open's tests replace it
FORMS = {"powershell": installer._ps_command, "bash": installer._sh_command, "sh": installer._sh_command}


def key(session_id):
    return session_inbox.session_key(session_id)


def run(data, folder, sub, session_id, *, pid=None, **fields):
    """One hook in this process: (what it returned, printed, printed on stderr). pid: CLAUDE_PID, unset without."""
    out, err = io.StringIO(), io.StringIO()
    stdin = io.TextIOWrapper(io.BytesIO(event(session_id, **fields)), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PID"}
    with patch.dict(os.environ, env if pid is None else dict(env, CLAUDE_PID=str(pid)), clear=True):
        code = session_inbox.run([sub, "--repo", str(folder)], data, stdin=stdin, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


class CommandTests(base._Shells):
    """The command as written into the settings, in each shell a hook can run in here: 2, which wakes the session, for
    a handoff to this very session and for nothing else, whatever is missing or older."""

    def setUp(self):
        super().setUp()
        for name in os.listdir(session_inbox.rung_dir(self.install.data)) if self.receipts() else ():
            session_inbox.drop_receipt(self.install.data, name)
        self.shells = base.shells()
        if not self.shells:
            self.skipTest("no shell to run a hook in")

    def receipts(self):
        folder = Path(session_inbox.rung_dir(self.install.data))
        return sorted(os.listdir(folder)) if folder.is_dir() else []

    def test_it_wakes_for_a_handoff_to_this_session_and_for_nothing_else(self):
        for name, argv in self.shells.items():
            self.setUp()
            command = FORMS[name](self.install.root, self.work, installer.WAKE)
            with self.subTest(shell=name):
                def ran():
                    done = base.run_shell(argv, command, event(hook_event_name="FileChanged"))
                    return done.returncode, done.stdout, done.stderr.decode("utf-8").splitlines()

                self.assertEqual(ran(), (0, b"", []))   # nothing waiting
                self.deliver(wake=SAID)                                     # for whoever speaks next
                self.deliver(session=key("another-session"), wake=SAID)
                self.deliver(folder=self.base / "elsewhere", session=key(SESSION), wake=SAID)
                self.deliver(session=key(SESSION))                          # an older version's: it says nothing
                self.assertEqual(ran(), (0, b"", []))
                self.assertEqual(self.receipts(), [])
                mine, _ = self.deliver(session=key(SESSION), wake=SAID)     # the positive control of all of those
                before = self.waiting()
                self.assertEqual(ran(), (2, b"", [SAID]))
                self.assertEqual((self.waiting(), self.receipts()), (before, [mine]))   # it takes nothing in
                rung = session_inbox.rung_at(self.install.data, mine)
                self.assertEqual(ran()[0], 2)   # rung again before it was taken: awake again, the first receipt stays
                self.assertEqual(session_inbox.rung_at(self.install.data, mine), rung)

    def test_nothing_missing_or_older_wakes_a_session(self):
        folder = self.base / "states"
        old = base.Installation(folder, "old ‘main’", main_source=base.OLD_ENTRY, venv=self.install.root / "venv")
        gone = base.Installation(folder, "no main", venv=self.install.root / "venv")
        (gone.root / "main.py").unlink()
        for name, argv in self.shells.items():
            for root in (old.root, gone.root, folder / "deleted ‘install’"):
                command = FORMS[name](root, self.work, installer.WAKE)
                with self.subTest(shell=name, root=root.name):
                    self.assertEqual(base.run_shell(argv, command, event()).returncode, 0)
            # Positive control: Python's own 2 (no such subcommand, no such file) gets through where 75 is not told
            # from it, and wakes the session.
            tail = (installer._PS_RUNG + "; exit 0", "; exit $LASTEXITCODE") if name == "powershell" else (
                installer._SH_RUNG, "")
            for root in (old.root, gone.root):
                command = FORMS[name](root, self.work, installer.WAKE)
                with self.subTest(control=name, root=root.name):
                    self.assertIn(tail[0], command)
                    self.assertEqual(base.run_shell(argv, base.unguarded(command.replace(*tail)), event()).returncode, 2)

    def test_written_for_powershell_it_never_wakes_in_bash(self):
        if os.name != "nt" or "bash" not in self.shells:
            self.skipTest("Windows with Git Bash")
        self.deliver(session=key(SESSION), wake=SAID)
        command = installer._ps_command(self.install.root, self.work, installer.WAKE)
        self.assertEqual(base.run_shell(self.shells["bash"], command, event()).returncode, 0)
        # Positive control: the test written out, not quoted, is a syntax error to bash, which exits 2 on it.
        bare = command.replace("Invoke-Expression 'if ($LASTEXITCODE -eq 75) { exit 2 }'",
                               "if ($LASTEXITCODE -eq 75) { exit 2 }")
        self.assertNotEqual(bare, command)
        self.assertEqual(base.run_shell(self.shells["bash"], bare, event()).returncode, 2)

    def test_only_the_wake_hook_may_return_anything_but_0(self):
        import main
        self.assertEqual(main.SESSION_HOOKS, session_inbox.HOOKS)
        self.assertEqual(sorted(installer.RUNNING), sorted(session_inbox.HOOKS))
        for tail in (installer._SH_RUNG, installer._PS_RUNG):
            self.assertIn(f"-eq {session_inbox.RUNG}", tail)
        with patch.object(session_inbox, "run", return_value=session_inbox.RUNG):
            codes = {sub: main.entry([sub, "--repo", str(self.work)], data=self.install.data)
                     for sub in main.SESSION_HOOKS}
        self.assertEqual(codes, {sub: 75 if sub == "handoff-wake" else 0 for sub in main.SESSION_HOOKS})
        with patch.object(session_inbox, "run", return_value=2):
            self.assertEqual(main.entry(["handoff-wake"], data=self.install.data), 0)


class RecordTests(unittest.TestCase):
    """What a session is recorded with: its process, whether it can be woken, when the user last spoke in it."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data, self.work = Path(temp.name) / "install/data", Path(temp.name) / "work"
        self.data.parent.mkdir(parents=True)
        self.work.mkdir()

    def write(self, **groups):
        path = self.work / ".claude/settings.local.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"hooks": groups}), encoding="utf-8")

    def row(self, session_id="one"):
        return next(r for r in session_inbox.sessions(self.data, self.work) if r["short"] == session_id[:8])

    def start(self, source, session_id="one", pid=None):
        run(self.data, self.work, "session-start", session_id, pid=pid, source=source, hook_event_name="SessionStart")
        return self.row(session_id)

    def test_it_can_be_woken_where_the_settings_had_the_wake_hook_as_it_started(self):
        ours = installer.hook_groups(self.data.parent, self.work)["FileChanged"]
        self.assertEqual(self.start("startup")["can_wake"], False)   # no settings
        self.write(FileChanged=ours)
        self.assertEqual(self.start("compact")["can_wake"], False)   # the same session: as it started
        # The settings are left from before the data folder was cleared: nothing made there now is heard by this
        # session (real Claude Code, 2.1.357), and its folder is there for the next one.
        self.assertFalse(Path(session_inbox.bell_path(self.data, self.work)).parent.exists())
        self.assertEqual(self.start("clear")["can_wake"], False)
        self.assertEqual(self.start("clear")["can_wake"], True)
        self.write()
        self.assertEqual(self.start("compact")["can_wake"], True)
        self.assertEqual(self.start("resume")["can_wake"], False)
        for name, groups in (("another installation's", installer.hook_groups(self.data.parent.parent / "other",
                                                                              self.work)["FileChanged"]),
                             ("the user's own", [{"matcher": ".env", "hooks": [{"type": "command", "command": "x"}]}]),
                             ("the bell without its hook", [dict(ours[0], hooks=[{"type": "command", "command": "exit 0"}])]),
                             ("not what it should be", {"matcher": 1})):
            with self.subTest(name):
                self.write(FileChanged=groups)
                self.assertEqual(self.start("startup")["can_wake"], False)
        with patch.object(installer, "_bell", return_value=str(self.data.as_posix()) + "/C++/dot-bridge.bell"), \
                patch.object(session_inbox, "bell_path", return_value=str(self.data / "C++/dot-bridge.bell")):
            two = installer.hook_groups(self.data.parent, self.work)["FileChanged"]
            self.write(FileChanged=two)
            (self.data / "C++").mkdir()
            self.assertEqual((len(two), self.start("startup")["can_wake"]), (2, True))   # two groups (C++)

    def test_the_process_is_recorded_and_filled_in(self):
        self.assertEqual(self.start("startup", pid=4321)["pid"], 4321)
        self.assertEqual(self.start("compact")["pid"], 4321)
        self.assertIsNone(self.start("startup", "two")["pid"])
        run(self.data, self.work, "handoff-inbox", "two", pid=99)   # a prompt fills it in
        self.assertEqual((self.row("two")["pid"], self.row("two")["source"]), (99, "startup"))
        run(self.data, self.work, "handoff-inbox", "three", pid=7)   # open since before the hooks: recorded now
        self.assertEqual((self.row("three")["pid"], self.row("three")["can_wake"]), (7, False))
        for value in ("0", "-1", "x", "1" * 30):
            with self.subTest(value=value):
                self.assertIsNone(self.start("startup", pid=value)["pid"])

    def test_where_nobody_reads_nothing_is_recorded_or_taken_in(self):
        """claude -p and the Agent SDK run the folder's hooks too; those the user looks at name other ways in."""
        for how, there in (("sdk-cli", False), ("sdk-py", False), ("cli", True), ("claude-vscode", True), ("", True)):
            with self.subTest(how=how), patch.dict(os.environ, CLAUDE_CODE_ENTRYPOINT=how):
                session_inbox.deliver(self.data, self.work, SAID)   # for whoever speaks next
                self.assertEqual(run(self.data, self.work, "session-start", "seen", source="startup")[0], 0)
                said = run(self.data, self.work, "handoff-inbox", "seen")
                self.assertEqual((said, session_inbox.any_recorded(self.data)),
                                 ((0, SAID + "\n" if there else "", ""), there))
                session_inbox.claim(self.data, self.work, "another")
                session_inbox.forget(self.data, "seen")

    def test_a_turn_it_was_woken_for_is_not_the_user_speaking(self):
        self.start("startup")
        path = Path(session_inbox.sessions_dir(self.data)) / (key("one") + ".json")
        for prompt, pid, spoke in (("<task-notification>\n<task-id>x</task-id>", None, False),
                                   ("<task-notification>", 12, False),   # the process is filled in all the same
                                   ("看看 <task-notification>", None, True), ("继续", 13, True)):
            with self.subTest(prompt=prompt):
                os.utime(path, (1000, 1000))
                run(self.data, self.work, "handoff-inbox", "one", pid=pid, prompt=prompt)
                self.assertEqual(self.row()["last_active"] > 1000, spoke)
                if pid:
                    self.assertEqual(self.row()["pid"], pid)
        run(self.data, self.work, "handoff-inbox", "new", prompt="<task-notification>")
        self.assertTrue(self.row("new"))   # one not recorded before is recorded

    def test_compacting_is_not_the_user_speaking_either(self):
        self.start("startup")
        path = Path(session_inbox.sessions_dir(self.data)) / (key("one") + ".json")
        os.utime(path, (1000, 1000))
        row = self.start("compact", pid=14)
        self.assertEqual((row["last_active"], row["pid"], row["source"]), (1000, 14, "startup"))
        self.assertGreater(self.start("resume")["last_active"], 1000)   # the positive control

    def test_the_bell_is_one_new_file_renamed_into_place(self):
        self.assertTrue(session_inbox.ring(self.data, self.work))
        bell = Path(session_inbox.bell_path(self.data, self.work))
        self.assertEqual(os.listdir(bell.parent), ["dot-bridge.bell"])
        first = bell.stat()
        self.assertTrue(session_inbox.ring(self.data, self.work))
        self.assertEqual(os.listdir(bell.parent), ["dot-bridge.bell"])
        self.assertNotEqual((bell.stat().st_ino, bell.stat().st_mtime_ns), (first.st_ino, first.st_mtime_ns))
        with patch.object(session_inbox, "write", side_effect=PermissionError):
            self.assertFalse(session_inbox.ring(self.data, self.work))   # it says so, and raises nothing


class WriteTests(unittest.TestCase):
    """How the wake hook goes into a folder's settings and comes out again, by the installer's merge alone."""
    MINE = [{"matcher": ".envrc|.env", "hooks": [{"type": "command", "command": "exit 0"}]},
            {"hooks": [{"type": "command", "command": "echo changed", "timeout": 5}]}]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.work = self.base / "work 日本 & 'w'"
        self.path = self.work / ".claude/settings.local.json"
        self.path.parent.mkdir(parents=True)

    def install(self, name):
        root = self.base / name
        root.mkdir()
        (root / "main.py").write_text("", encoding="utf-8")
        (root / "config.json").write_text(json.dumps({"repos": [{"workdir": str(self.work), "me": "Wren"}]}),
                                          encoding="utf-8")
        return root

    def merge(self, root, running=True, **how):
        with redirect():
            installer.merge_settings(root, self.work, "Wren", False, running=running, **how)
        return self.groups()

    def groups(self):
        return read_json(self.path)["hooks"].get("FileChanged") if self.path.exists() else None

    def bell(self, root):
        return Path(session_inbox.bell_path(root / "data", self.work)).as_posix()

    def test_in_and_out_again_with_any_path_the_users_own_untouched(self):
        # The user's own FileChanged hooks, one that does nothing too, before ours and after.
        mine = json.dumps({"hooks": {"FileChanged": self.MINE}}, ensure_ascii=False, indent=2) + "\n"
        for name, two in (("Dot Bridge", False), ("点桥 & 'q'", False), ("C++ (x86) [1]", True)):
            with self.subTest(name=name):
                self.path.write_text(mine, encoding="utf-8", newline="\n")
                root = self.install(name)
                entry = installer.hook_entry(root, self.work, installer.WAKE)
                self.assertIs(entry["asyncRewake"], True)
                bell = self.bell(root)
                ours = ([{"matcher": bell, "hooks": [{"type": "command", "command": "exit 0"}]}, {"hooks": [entry]}]
                        if two else [{"matcher": bell + "|dot-bridge.bell", "hooks": [entry]}])
                self.assertEqual(self.merge(root), self.MINE + ours)
                self.assertTrue(Path(bell).parent.is_dir())   # there for the sessions that open next
                self.assertEqual(self.merge(root), self.MINE + ours)   # again: nothing doubled, nothing moved
                with redirect():
                    installer.unmerge_all(root, False)
                self.assertEqual(self.path.read_text("utf-8"), mine)
                self.assertFalse(Path(bell).parent.exists())

    def test_a_path_that_cannot_be_named_gets_every_hook_but_that(self):
        root = self.install("Dot Bridge")
        self.path.write_text("{}", encoding="utf-8")
        with patch.object(installer, "_bell", return_value="/Users/x/a|b/data/handoff/bells/0/dot-bridge.bell"):
            self.assertIsNone(self.merge(root))
        self.assertEqual(sorted(read_json(self.path)["hooks"]),
                         ["PermissionRequest", "SessionEnd", "SessionStart", "UserPromptSubmit"])
        self.assertEqual(len(self.merge(root)), 1)   # the positive control: a path that can be

    def test_one_form_follows_the_other_and_a_hook_of_the_users_stays_in_the_group(self):
        root = self.install("Dot Bridge")
        self.path.write_text("{}", encoding="utf-8")
        one = self.merge(root)
        two = [{"matcher": self.bell(root), "hooks": [{"type": "command", "command": "exit 0"}]},
               {"hooks": one[0]["hooks"]}]
        mine = {"type": "command", "command": "echo mine"}
        settings = read_json(self.path)
        settings["hooks"]["FileChanged"] = [self.MINE[0], two[0], dict(two[1], hooks=[*two[1]["hooks"], mine])]
        write_json(self.path, settings)
        self.assertEqual(self.merge(root), [self.MINE[0], *one, {"hooks": [mine]}])
        # What the user set on ours stays (a timeout); a matcher they changed stays theirs, ours is written beside it.
        settings = read_json(self.path)
        theirs = one[0]["matcher"] + "|.env"
        settings["hooks"]["FileChanged"] = [
            {"matcher": theirs, "hooks": [dict(one[0]["hooks"][0], timeout=30), mine]}]
        write_json(self.path, settings)
        self.assertEqual(self.merge(root), [dict(one[0], hooks=[dict(one[0]["hooks"][0], timeout=30)]),
                                            {"matcher": theirs, "hooks": [mine]}])

    def test_where_the_shell_cannot_be_told_it_keeps_its_own(self):
        root = self.install("Dot Bridge")
        self.path.write_text("{}", encoding="utf-8")
        with patch.object(installer, "hook_shell", return_value="bash"):
            was = self.merge(root)
        with patch.object(installer, "hook_shell", return_value="powershell"):
            self.assertEqual(self.merge(root, None, keep_shells=True), was)
            (entry,), = [group["hooks"] for group in self.merge(root, None)]   # the positive control: it can be told
        self.assertEqual((entry["shell"], "shell" in was[0]["hooks"][0]), ("powershell", False))

    def test_another_installations_stays_while_it_is_there(self):
        other, root = self.install("C++ other"), self.install("Dot Bridge")
        self.path.write_text("{}", encoding="utf-8")
        theirs = self.merge(other)
        self.assertEqual(len(theirs), 2)
        self.assertEqual(self.merge(root)[:2], theirs)
        with redirect():
            installer.unmerge_all(root, False)
        self.assertEqual(self.groups(), theirs)
        # Gone, its hooks are stale: both of its groups go with the next merge, as its other hooks do.
        (other / "main.py").unlink()
        after = self.merge(root)
        self.assertEqual([group["matcher"] for group in after], [self.bell(root) + "|dot-bridge.bell"])


class FolderTests(HookFixture):
    """The wake hook goes with the others for running sessions: where the user ticked them, and nowhere else."""

    def setUp(self):
        super().setUp()
        self.add()
        (self.root / "main.py").write_text("", "utf-8")
        self.wd = self.work.repo.resolve()
        self.path = self.wd / ".claude/settings.local.json"
        self.app = self.api()

    def link(self, reminder, running):
        self.assertTrue(self.app.client_link_workdir(KEY, str(self.wd), True, reminder, running)["ok"])

    def start(self):
        self.assertTrue(hooks.startup(self.root, read_json(self.config), self.store.data))

    def test_a_folder_with_the_three_gets_the_fourth_and_no_other_does(self):
        self.link(None, True)
        now = read_json(self.path)
        for how in (self.start, lambda: hooks.sync(self.root, read_json(self.config))):
            older = read_json(self.path)
            del older["hooks"]["FileChanged"], older["hooks"]["PermissionRequest"]   # as an earlier version wrote them
            write_json(self.path, older)
            how()
            self.assertEqual(read_json(self.path), now)
        # A Claude Code that does not know such an event would ignore the whole file, the user's permission rules with it.
        with patch.object(installer, "hook_shell", return_value="bash"):   # as for one that old
            hooks.sync(self.root, read_json(self.config))
            all_five, older = read_json(self.path), read_json(self.path)
            del older["hooks"]["FileChanged"], older["hooks"]["PermissionRequest"]
            for version, there in (((2, 1, 82), False), ((2, 1, 83), True), (None, True)):
                with self.subTest(version=version), patch.object(installer, "claude_version", return_value=version):
                    write_json(self.path, older)
                    self.start()
                    self.assertEqual(read_json(self.path), all_five if there else older)
                    self.assertTrue(hooks.current(self.root, self.wd))   # nothing is written again at each start
                    self.assertTrue(hooks.takes_handoffs(self.root, self.wd))
        write_json(self.path, now)
        with patch.object(installer, "claude_version", side_effect=AssertionError):   # there already: nobody asks
            self.start()
        self.assertEqual(read_json(self.path), now)
        # Not ticked: neither starting nor upgrading adds it.
        self.link(None, False)
        self.start()
        hooks.sync(self.root, read_json(self.config))
        self.assertEqual(sorted(read_json(self.path)["hooks"]), ["SessionStart"])

    def test_turned_off_unlinked_or_the_reminder_off_nothing_of_it_stays(self):
        mine = json.dumps({"hooks": {"FileChanged": WriteTests.MINE}}, ensure_ascii=False, indent=2) + "\n"
        bell = Path(session_inbox.bell_path(self.store.data, self.wd))
        waits = lambda: session_inbox.deliver(self.store.data, self.wd, "x", session=key("one"), wake=SAID)
        for name, off in (("the tick", lambda: self.link(None, False)), ("the reminder", lambda: self.link(False, None)),
                          ("unlinked", lambda: self.assertTrue(self.app.client_unlink_workdir(KEY)["ok"]))):
            with self.subTest(name):
                self.path.parent.mkdir(exist_ok=True)
                self.path.write_text(mine, encoding="utf-8", newline="\n")
                self.link(None, True)
                self.assertEqual(len(read_json(self.path)["hooks"]["FileChanged"]), 3)
                self.assertTrue(session_inbox.ring(self.store.data, self.wd))
                delivery = waits()
                self.assertEqual(run(self.store.data, self.wd, "handoff-wake", "one")[0], 75)
                self.assertTrue(session_inbox.rung_at(self.store.data, delivery))
                off()
                self.assertFalse(bell.parent.exists())
                self.assertIsNone(session_inbox.rung_at(self.store.data, delivery))
                self.assertEqual(read_json(self.path)["hooks"]["FileChanged"], WriteTests.MINE)
                if name != "the tick":   # nothing of ours left: the user's file as it was
                    self.assertEqual(self.path.read_text("utf-8"), mine)
                for file in hooks.FILES:
                    (self.wd / file).unlink(missing_ok=True)

    def test_a_portable_folder_moved_its_bell_follows(self):
        self.link(False, None)
        before = self.folder / "C++ before"   # then a path of the other form
        link_folder(before, self.root)
        hooks.install(before, self.wd, "bob", group=KEY, running=True)
        self.assertEqual(len(read_json(self.path)["hooks"]["FileChanged"]), 2)
        os.rmdir(before) if os.name == "nt" else before.unlink()   # moved: the old place is gone
        self.start()
        self.assertEqual(read_json(self.path)["hooks"]["FileChanged"],
                         installer.hook_groups(self.root, self.wd)["FileChanged"])
        self.assertEqual(len(read_json(self.path)["hooks"]["FileChanged"]), 1)

    def test_a_group_that_only_names_the_bell_is_ours_wherever_it_is_left(self):
        self.link(None, True)
        settings = read_json(self.path)
        bell = settings["hooks"]["FileChanged"][0]["matcher"].split("|")[0]
        nothing = {"type": "command", "command": "exit 0"}
        left = {"hooks": {"FileChanged": [{"matcher": bell, "hooks": [nothing]}, *WriteTests.MINE]}}
        write_json(self.path, left)
        self.assertTrue(hooks.present(self.root, self.wd))
        self.assertEqual(installer.strip_settings(left, (), False, roots=(self.root,)),
                         ({"hooks": {"FileChanged": WriteTests.MINE}}, True))
        # Positive control: a user's own hook that does nothing, under another matcher, is not.
        write_json(self.path, {"hooks": {"FileChanged": WriteTests.MINE}})
        self.assertFalse(hooks.present(self.root, self.wd))


class ProcessTests(unittest.TestCase):
    """health.still_running: a session's process, without starting a program to ask."""

    def test_there_gone_or_another_one_with_its_number(self):
        if sys.platform not in ("win32", "darwin"):
            self.skipTest("Windows and macOS")
        now = time.time()
        born = health.started(os.getpid())
        self.assertTrue(now - 86400 < born <= now, born)
        self.assertIs(health.still_running(os.getpid(), now), True)
        self.assertIs(health.still_running(os.getpid(), born - 30), True)   # the clock set back a little meanwhile
        self.assertIs(health.still_running(os.getpid(), born - 90), False)   # its number, seen before it started
        with subprocess.Popen([sys.executable, "-I", "-c", ""]) as child:
            child.wait()
            pid = child.pid
        self.assertIs(health.still_running(pid, now), False)
        for pid in (None, "x"):
            with self.subTest(pid=pid):
                self.assertIsNone(health.still_running(pid, now))   # recorded without one: it cannot be told


class _Open(base._On):
    """A folder with the hooks on, letter A waiting, and sessions recorded with a real process."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if sys.platform not in ("win32", "darwin"):
            raise unittest.SkipTest("whether a process is there: Windows and macOS")
        cls.children = []
        cls.process(0)
        cls.child, = cls.children
        cls.ended = subprocess.Popen([sys.executable, "-I", "-c", ""])   # kept: Windows gives its number to no other
        cls.ended.wait()
        cls.gone = cls.ended.pid

    @classmethod
    def process(cls, number):
        """The number-th of the processes these tests record sessions with: each session has one of its own."""
        while len(cls.children) <= number:
            child = subprocess.Popen([sys.executable, "-I", "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
            cls.addClassCleanup(child.wait)
            cls.addClassCleanup(child.stdin.close)
            cls.children.append(child)
        return cls.children[number].pid

    def setUp(self):
        super().setUp()
        self.data, self.own = self.store.data, {}
        # The one process of these tests is older than each test's bell (test_open_since_before_the_bell).
        self.made = self.enterContext(patch.object(session_inbox, "bell_made", return_value=None))

    def session(self, session_id, *, pid="", ago=0, can_wake=True, **fields):
        session_inbox.register(self.data, self.work, session_id, source="startup", started=time.time(),
                               pid=self.process(self.own.setdefault(session_id, len(self.own))) if pid == "" else pid,
                               can_wake=can_wake, **fields)
        path = Path(session_inbox.sessions_dir(self.data)) / (key(session_id) + ".json")
        os.utime(path, (time.time() - ago,) * 2)
        return path

    def rows(self):
        return [(r["short"], r["open"], r["can_wake"], r["default"]) for r in handoff.open_sessions(self.store, self.work)]

    def wakes(self, session_id):
        return run(self.data, self.work, "handoff-wake", session_id)

    def hand(self, mode=None, session=None, target="claude-cli", names=(A,)):
        return self.api.handoff_confirm(self.preview(*names)["token"], target, mode, session)


class ChooseTests(_Open):
    """Which sessions are listed, and which one a letter goes to unless the user chooses."""

    def test_the_one_spoken_in_last_of_those_that_are_open(self):
        self.session("older-session", ago=60, title="草稿")
        self.session("newer-session", ago=30)
        self.assertEqual(self.rows(), [("newer-se", True, True, True), ("older-se", True, True, False)])
        # The turn a session was woken for is not the user speaking; a prompt is (the positive control).
        run(self.data, self.work, "handoff-inbox", "older-session", prompt="<task-notification>")
        self.assertEqual(self.rows()[0][0], "newer-se")
        run(self.data, self.work, "session-start", "older-session", pid=self.child.pid, source="compact")   # in it
        self.assertEqual(self.rows()[0][0], "newer-se")
        run(self.data, self.work, "handoff-inbox", "older-session")
        self.assertEqual(self.rows()[0][0], "older-se")
        # One that can be woken before one that cannot, however long ago.
        self.session("asleep-session", can_wake=False)
        self.assertEqual([r[0] for r in self.rows()], ["older-se", "asleep-s", "newer-se"])

    def test_closed_without_its_hook_or_its_number_anothers_it_is_not_listed(self):
        self.session("gone-session", pid=self.gone)
        reused = self.session("reused-session")
        self.assertEqual([r[0] for r in self.rows()], ["reused-s"])   # the positive control: its own process
        row = read_json(reused)
        row["pid_at"] = health.started(self.child.pid) - 3600   # seen before the process with that number started
        write_json(reused, row)
        self.assertEqual(self.rows(), [])

    def test_recorded_without_a_process_it_is_listed_and_never_the_default(self):
        self.session("old-session", pid=None)
        self.assertEqual(self.rows(), [("old-sess", None, True, False)])
        self.session("open-session", ago=600, can_wake=False)
        self.assertEqual(self.rows(), [("open-ses", True, False, True), ("old-sess", None, True, False)])

    def test_one_its_process_has_left_for_another_is_not_listed(self):
        # /clear or /resume, and the hook that forgets the first was cut off.
        pid = self.child.pid

        def listed(*step, **fields):
            for path in Path(session_inbox.sessions_dir(self.data)).iterdir():   # a second later
                row, at = read_json(path), path.stat().st_mtime - 1
                write_json(path, dict(row, pid_at=row["pid_at"] - 1))
                os.utime(path, (at, at))
            if step:
                run(self.data, *step, pid=pid, **fields)
            return sorted(row[0] for row in self.rows())

        self.session("first-session")
        self.session("other-session", ago=60)
        self.assertEqual(listed(), ["first-se", "other-se"])
        # The other has a process of its own: the positive control of all of these.
        elsewhere = self.folder / "elsewhere"
        self.assertEqual(listed(elsewhere, "session-start", "second-session", source="resume"), ["other-se"])
        # Back in the first: recorded anew, or by its next prompt should that hook have been cut off too.
        self.assertEqual(listed(self.work, "session-start", "first-session", source="resume"), ["first-se", "other-se"])
        self.assertEqual(listed(self.work, "session-start", "second-session", source="clear"), ["other-se", "second-s"])
        self.assertEqual(listed(self.work, "handoff-inbox", "first-session"), ["first-se", "other-se"])

    def test_open_since_before_the_bell_it_cannot_be_woken(self):
        # /clear records the session anew once the hooks are in the settings; it watches no bell all the same.
        self.session("open-session")
        self.made.return_value = health.started(self.child.pid) - 60
        self.assertEqual(self.rows(), [("open-ses", True, True, True)])
        self.made.return_value = health.started(self.child.pid) + 60
        self.assertEqual(self.rows(), [("open-ses", True, False, True)])

    def test_when_the_bell_was_made(self):
        self.assertIsNone(BELL_MADE(self.data, self.work))
        session_inbox.ring(self.data, self.work)
        self.assertAlmostEqual(BELL_MADE(self.data, self.work), time.time(), delta=60)

    def test_the_menu_and_the_preview_say_the_same(self):
        self.session("open-session", title="草稿")
        menu = self.api.handoff_sessions(GROUP)
        self.assertEqual((menu["ok"], menu["running_hooks"]), (True, True))
        self.assertEqual(menu["sessions"], self.preview(A)["sessions"])
        row, = menu["sessions"]
        self.assertEqual(sorted(row), sorted(("id", "short", "title", "folder", "group", "tool", "source", "started_at",
                                              "last_active", "can_wake", "open", "default")))
        self.assertEqual((row["id"], row["title"], row["folder"], row["group"], row["tool"]),
                         (key("open-session"), "草稿", str(self.work), GROUP, "claude-code"))
        self.assertEqual((row["can_wake"], row["default"]), (True, True))
        (self.work / ".claude/settings.local.json").unlink()   # the hooks off
        self.assertEqual(self.api.handoff_sessions(GROUP), {"ok": True, "running_hooks": False, "sessions": []})
        # The preview lists it for the tick that turns them on; as they are, it cannot be woken, and none is chosen.
        self.assertEqual(self.preview(A)["sessions"], [dict(row, can_wake=False, default=False)])
        self.api._repos[GROUP].pop("workdir")
        self.assertEqual(self.api.handoff_sessions(GROUP)["sessions"], [])
        self.assertFalse(self.api.handoff_sessions("example-org/none")["ok"])


class SendTests(_Open):
    """A letter to an open session: only that one gets it, and the card follows."""

    def test_without_a_choice_it_goes_to_the_default_session(self):
        self.session("open-session", title="草稿")
        self.session("other-session", ago=60)
        result = self.hand()
        self.assertTrue(result["ok"], result)
        self.assertEqual((result["mode"], [(r["outcome"], r["mode"], r["session"]) for r in result["results"]]),
                         ("running", [("queued_for_session", "running", {"short": "open-ses", "title": "草稿"})]))
        self.calls["launcher"].assert_not_called()
        self.assertTrue(os.path.exists(session_inbox.bell_path(self.data, self.work)))   # rung
        view, = self.message(A)["handoffs"]
        self.assertEqual((view["session"], view["can_wake"], view["rung_at"]),
                         ({"short": "open-ses", "title": "草稿"}, True, None))
        # Woken: that one only, and only it takes the letter in.
        self.assertEqual(self.wakes("other-session"), (0, "", ""))
        self.assertEqual(self.wakes("open-session"), (75, "", SAID + "\n"))
        self.assertEqual(self.prompt("other-session"), "")
        self.assertIn("把一封群友的信交给你", self.prompt("open-session"))

    def test_nobody_there_or_a_new_one_asked_for_it_opens_one(self):
        self.session("gone-session", pid=self.gone)
        self.session("old-session", pid=None)
        result = self.hand()
        self.assertEqual((result["mode"], [(r["outcome"], r["mode"], r["session"]) for r in result["results"]]),
                         ("new", [("started", "new", None)]))
        self.session("open-session")
        self.queue(B)
        self.assertEqual(self.hand("new", names=(B,))["mode"], "new")
        self.assertEqual(self.calls["launcher"].call_count, 2)
        self.assertEqual(self.files(session_inbox.inbox_dir), [])
        # The hooks off: a new one, though a session is open there (asked for, it says so instead).
        (self.work / ".claude/settings.local.json").unlink()
        self.assertEqual(self.hand()["mode"], "new")
        self.assertEqual(self.hand("running")["code"], "session_hooks_off")

    def test_from_the_desktop_app_too(self):
        self.session("open-session")
        with patch.object(webui, "available_targets", return_value=["claude", "codex"]):
            modes = {o["id"]: o["modes"] for o in self.preview(A)["targets"]["options"]}
            self.assertEqual((modes["claude"], modes["codex"]), (["new", "running"], ["new"]))
            self.assertEqual(self.hand(target="claude")["mode"], "running")

    def test_the_next_to_speak_wakes_nobody(self):
        self.session("open-session")
        result = self.hand("running")
        self.assertEqual((result["mode"], result["results"][0]["session"]), ("running", None))
        self.assertFalse(os.path.exists(session_inbox.bell_path(self.data, self.work)))
        self.assertEqual(self.wakes("open-session")[0], 0)
        self.assertIn("[Dot Bridge]", self.prompt("open-session"))

    def test_sent_to_another_the_first_cannot_take_it(self):
        for second in ("other-session", None):   # another session, then a new one
            with self.subTest(second=second):
                name = A if second else B
                self.queue(name)
                self.session("first-session")
                self.session("other-session", ago=60)
                self.assertTrue(self.hand("running", key("first-session"), names=(name,))["ok"])
                self.assertEqual(self.wakes("first-session")[0], 75)   # the positive control: it was for this one
                seen = []
                self.calls["launcher"].side_effect = lambda *_, **__: seen.append(self.files(session_inbox.inbox_dir))
                self.assertTrue(self.hand(*(("running", key(second)) if second else ("new",)), names=(name,))["ok"])
                self.assertEqual(seen, [] if second else [[]])   # out of the inbox as the new one opens
                self.assertEqual((self.wakes("first-session")[0], self.prompt("first-session")), (0, ""))
                self.assertEqual("[Dot Bridge]" in self.prompt("other-session"), bool(second))
                self.assertEqual(self.outcomes(name)[0], ("unclaimed", "withdrawn"))

    def test_a_new_one_that_did_not_open_leaves_it_waiting(self):
        self.session("first-session")
        self.hand("running", key("first-session"))
        bell = Path(session_inbox.bell_path(self.data, self.work))
        bell.unlink()
        old = time.time() - 700   # it has waited a while: held counts from now (test_a_handoff_cut_off_halfway)
        os.utime(os.path.join(session_inbox.inbox_dir(self.data), self.records()[0]["delivery"]), (old, old))

        def fails(*_args, **_kwargs):
            # A scan meanwhile takes what is held for neither taken back nor waiting.
            self.assertFalse(handoff.settle_sessions(self.store, self.config))
            raise OSError("no")

        self.calls["launcher"].side_effect = fails
        self.assertFalse(self.hand("new")["ok"])
        self.assertEqual([o for o, _ in self.outcomes()], ["queued_for_session", "failed"])
        self.assertTrue(bell.exists())   # rung again
        self.assertEqual(self.wakes("first-session")[0], 75)
        self.assertIn("[Dot Bridge]", self.prompt("first-session"))

    def test_a_handoff_cut_off_halfway_is_taken_back_in_the_end(self):
        self.session("first-session")
        self.hand("running", key("first-session"))
        name, = handoff.hold(self.store, {self.key})
        self.assertFalse(handoff.settle_sessions(self.store, self.config))
        old = time.time() - 700
        os.utime(session_inbox.left(self.data, name, "held"), (old, old))
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.outcomes(), [("unclaimed", "withdrawn")])

    def test_taken_in_before_its_record_was_written_the_card_says_so_at_once(self):
        # Several groups at a time: a session has it while the next group's AI is being opened. No folder changes again
        # after that, so nothing but handing it off settles it before the next scan.
        self.session("open-session")
        self.queue(B)
        real = handoff.add_records

        def add(*args, **kwargs):
            self.assertEqual(self.wakes("open-session")[0], 75)
            self.assertIn("[Dot Bridge]", self.prompt("open-session"))
            return real(*args, **kwargs)

        with patch.object(handoff, "add_records", add):
            self.assertTrue(self.hand()["ok"])
            record, = self.records()
            self.assertEqual((record["outcome"], bool(record["rung_at"])), ("claimed", True))
            self.assertEqual([row["queue_key"] for row in self.store.read()["outbox"].values()], [self.key])
            # The positive control, and whatever goes wrong with that: handed off all the same, the next scan has it.
            with patch.object(handoff, "settle_sessions", side_effect=RuntimeError("fixture")):
                self.assertTrue(self.hand(names=(B,))["ok"])
        self.assertEqual(self.outcomes(B), [("queued_for_session", None)])
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.outcomes(B), [("claimed", None)])

    def test_several_letters_in_one_file_and_a_device_message_say_so(self):
        self.session("open-session")
        self.queue(B)
        self.assertEqual(self.hand(names=(A, B))["mode"], "running")
        self.assertIn("把 2 封群友的信交给你", self.prompt("open-session"))
        note = self.data / "handoff" / "note.md"
        sent = handoff.push_to_session(self.store, self.work, note, lang="en", origin="device")
        self.assertEqual(sent["session"]["short"], "open-ses")
        self.assertIn("The user just clicked", self.wakes("open-session")[2])
        self.assertIn("another device of their own", self.prompt("open-session"))
        self.assertIsNone(handoff.push_to_session(self.store, self.work, note, session=key("never-there")))
        self.assertIsNone(handoff.push_to_session(self.store, self.folder / "elsewhere", note))


class FollowTests(_Open):
    """What became of it: rung, taken, given up; in the records, on the card."""

    def test_rung_then_taken(self):
        self.session("open-session")
        self.hand()
        delivery = self.records()[0]["delivery"]
        state = lambda: handoff.delivery_state(self.store, delivery)
        self.assertEqual(state(), "waiting")
        self.assertFalse(handoff.settle_sessions(self.store, self.config))   # nothing to say yet
        before = time.time()
        self.wakes("open-session")
        self.assertEqual(state(), "busy")
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        view, = self.message(A)["handoffs"]
        self.assertAlmostEqual(view["rung_at"], before, delta=60)
        self.assertEqual((view["outcome"], state()), ("queued_for_session", "busy"))
        self.assertFalse(handoff.settle_sessions(self.store, self.config))   # said once
        self.prompt("open-session")
        self.assertEqual(state(), "taken")
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual((self.outcomes(), state(), self.files(session_inbox.rung_dir)), ([("claimed", None)], "taken", []))

    def test_left_anew_it_rings_again_and_nobody_has_heard_it_yet(self):
        # Two letters in one file, heard by a busy session; one is marked as read, the other left for it anew.
        self.session("open-session")
        self.queue(B)
        self.hand(names=(A, B))
        first = self.records()[0]["delivery"]
        self.wakes("open-session")
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertTrue(self.records()[0]["rung_at"])
        bell = Path(session_inbox.bell_path(self.data, self.work))
        bell.unlink()
        self.assertTrue(self.api.client_mark_read(GROUP, B)["ok"])
        record, = self.records()
        self.assertNotEqual(record["delivery"], first)
        self.assertTrue(bell.exists())
        self.assertEqual((record.get("rung_at"), handoff.delivery_state(self.store, record["delivery"])), (None, "waiting"))
        self.assertEqual(self.wakes("open-session")[0], 75)
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertTrue(self.records()[0]["rung_at"])

    def test_taken_back_or_never_known(self):
        self.session("open-session")
        self.hand()
        delivery = self.records()[0]["delivery"]
        self.assertTrue(self.api.client_mark_read(GROUP, A)["ok"])
        self.assertEqual(handoff.delivery_state(self.store, delivery), "withdrawn")
        os.unlink(session_inbox.left(self.data, delivery))
        self.assertEqual(handoff.delivery_state(self.store, delivery), "withdrawn")   # by its record
        for name in (None, "x", delivery.replace(delivery[-13:-5], "0" * 8)):
            with self.subTest(name=name):
                self.assertIsNone(handoff.delivery_state(self.store, name))

    def test_a_chosen_session_whose_process_is_gone_has_ended(self):
        path = self.session("open-session")
        self.hand("running", key("open-session"))
        self.assertFalse(handoff.settle_sessions(self.store, self.config))   # the positive control: it is there
        write_json(path, dict(read_json(path), pid=self.gone))
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.outcomes(), [("unclaimed", "session_ended")])
        self.assertEqual([n["text_key"] for n in self.handoff_notices()], ["notice_handoff_session_ended"])

    def test_a_chosen_session_its_process_has_left_has_ended(self):
        self.session("open-session")
        self.hand("running", key("open-session"))
        self.session("other-session")
        self.assertFalse(handoff.settle_sessions(self.store, self.config))   # the positive control: another process
        self.session("later-session", pid=self.child.pid)
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.outcomes(), [("unclaimed", "session_ended")])
        self.assertEqual(self.hand("running", key("open-session"))["code"], "session_gone")

    def test_a_device_messages_record_is_settled_without_a_notice(self):
        self.session("open-session")
        for ends in ("taken", "late"):
            with self.subTest(ends):
                sent = handoff.push_to_session(self.store, self.work, self.data / "handoff" / "note.md", origin="device")
                message = self.store.key("devices", "0123" + ends)
                handoff.add_records(self.store, [(message, handoff.new_record(
                    "claude", {"outcome": "queued_for_session"}, at=time.time(), mode="running",
                    session=sent["session"]["id"], delivery=sent["delivery"], to=sent["session"]))])
                if ends == "taken":
                    self.wakes("open-session")
                    self.prompt("open-session")
                later = time.time() + (handoff.UNCLAIMED_SECONDS + 60 if ends == "late" else 0)
                self.assertTrue(handoff.settle_sessions(self.store, self.config, now=later))
                record, = self.store.read()["handoffs"][message]
                self.assertEqual((record["outcome"], bool(record.get("rung_at"))),
                                 ("claimed", True) if ends == "taken" else ("unclaimed", False))
        self.assertEqual((self.handoff_notices(), self.store.read()["outbox"]), ([], {}))

    def test_open_for_over_a_week_with_nobody_speaking_a_session_stays(self):
        for name, pid in (("open-session", ""), ("gone-session", self.gone), ("old-session", None)):
            self.session(name, pid=pid, ago=(handoff.SESSION_DAYS + 1) * 86400)
        self.hand("running", key("open-session"))
        handoff.sweep(self.store)
        self.assertEqual([r["short"] for r in session_inbox.sessions(self.data, self.work)], ["open-ses"])
        self.assertFalse(handoff.settle_sessions(self.store, self.config))
        self.assertEqual((self.outcomes(), self.handoff_notices()), ([("queued_for_session", None)], []))

    def test_what_a_remote_group_kept_of_a_session_goes_with_it(self):
        self.session("open-session")
        self.session("gone-session", pid=self.gone)
        remote = self.data / "remote"
        for folder, end in (("told", ".json"), ("turns", ".json"), ("send", ".md")):
            (remote / folder).mkdir(parents=True)
            for name in ("open-session", "gone-session"):
                (remote / folder / (key(name) + end)).write_text("{}", "utf-8")
        (remote / "send/notes.md").write_text("not ours", "utf-8")
        names = lambda: sorted(p.relative_to(remote).as_posix() for p in remote.rglob("*.*") if p.is_file())
        before = names()
        handoff.sweep(self.store)
        self.assertEqual(names(), before)   # not a week old
        handoff.sweep(self.store, now=time.time() + (handoff.SESSION_DAYS + 1) * 86400)
        self.assertEqual(names(), sorted(["send/notes.md", "send/" + key("open-session") + ".md",
                                          *(f"{f}/{key('open-session')}.json" for f in ("told", "turns"))]))

    def test_receipts_and_bells_nobody_needs_go(self):
        self.session("open-session")
        used, unused = self.work, self.folder / "unlinked"
        write_json(hooks.registry(self.root), {"folders": [{"folder": str(used), "roots": [str(self.root)], "lines": [],
                                                            "on": True, "merged": True}]})
        self.assertEqual(len(hooks.load(self.root)), 1)
        for folder in (used, unused):
            session_inbox.ring(self.data, folder)
            old = time.time() - 8 * 86400
            os.utime(os.path.dirname(session_inbox.bell_path(self.data, folder)), (old, old))
        delivery = session_inbox.deliver(self.data, self.work, "x", session=key("open-session"), wake=SAID)
        self.wakes("open-session")
        handoff.sweep(self.store)
        self.assertTrue(session_inbox.rung_at(self.data, delivery))   # not a week old
        self.assertEqual([os.path.exists(session_inbox.bell_path(self.data, f)) for f in (used, unused)], [True, False])
        handoff.sweep(self.store, now=time.time() + (handoff.SESSION_DAYS + 1) * 86400)
        self.assertIsNone(session_inbox.rung_at(self.data, delivery))

    def test_the_window_follows_the_receipt_at_once(self):
        self.session("open-session")
        self.hand()
        looks = []
        real = handoff.settle_sessions

        def settle(*args, **kwargs):
            looks.append(self.message(A)["handoffs"][0]["rung_at"])
            return real(*args, **kwargs)

        def ticks():
            yield False
            yield False   # nothing changed since
            self.assertEqual((len(looks), refresh.call_count), (1, 1))
            self.assertEqual(self.wakes("open-session")[0], 75)
            yield False   # rung: settled, and drawn again
            yield True

        stop = Mock()
        stop.wait.side_effect = ticks()
        # The window's own checks of the theme and the screens are left out. For the rest a Mac stays one: its platform
        # is part of how session_inbox.folder_key names the folder.
        with patch.object(webui, "sys", Mock(wraps=sys, platform="linux")), \
                patch.object(handoff, "settle_sessions", settle), \
                patch.object(self.api, "_refresh") as refresh:
            webui._watch_ui(self.api, "token", stop)
        self.assertEqual((looks, refresh.call_count), ([None, None], 2))
        self.assertTrue(self.records()[0]["rung_at"])


if __name__ == "__main__":
    unittest.main()
