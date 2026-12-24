"""The hooks as Claude Code starts them on Windows since 2.1.139: without a shell, the Python with its arguments
(install_snapshot.hook_entry, NO_SHELL). In a shell they ran only from some terminals: a Claude Code opened from Git
Bash finds no Git Bash, and runs in PowerShell what was written for sh."""
import json
import os
import subprocess
import unittest
from io import StringIO
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import install_snapshot as installer
from swall import hooks, session_inbox
from swall.state import read_json, write_json
from tests import CLAUDE_VERSION
from tests import test_session_inbox as base
from tests.test_hooks import KEY, HookFixture
from tests.test_session_inbox import event

SAID = "[Dot Bridge] 用户刚在 Dot Bridge 里点了“转到”，有新的交接单。"
SESSION = session_inbox.session_key("9f1c2a7e-0001")   # event()'s
GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")


class RunTests(base._Shells):
    """Started as Claude Code starts them: the program and its arguments, the event on stdin."""

    def start(self, root, sub, **fields):
        entry = installer.hook_entry(root, self.work, sub, installer.NO_SHELL)
        done = subprocess.run([entry["command"], *entry["args"]], input=event(**fields), capture_output=True, timeout=120)
        return done.returncode, done.stdout.decode("utf-8").splitlines(), done.stderr.decode("utf-8").splitlines()

    def test_each_does_its_work_and_only_the_wake_hook_ends_in_2(self):
        root, data = self.install.root, self.install.data
        self.assertEqual(self.start(root, "session-start", source="startup"), (0, [], []))
        self.assertEqual([row["id"] for row in session_inbox.sessions(data, self.work)], [SESSION])
        self.assertEqual(self.start(root, "handoff-wake"), (0, [], []))   # nothing waiting
        self.assertEqual(self.start(root, "handoff-inbox"), (0, [], []))
        _, line = self.deliver(session=SESSION, wake=SAID)
        self.assertEqual(self.start(root, "handoff-wake"), (2, [], [SAID]))
        self.assertEqual(self.start(root, "handoff-inbox"), (0, [line], []))
        self.assertEqual(self.start(root, "handoff-wake"), (0, [], []))   # taken
        self.assertEqual(self.start(root, "session-end"), (0, [], []))
        self.assertEqual(session_inbox.sessions(data, self.work), [])

    def test_nothing_missing_older_or_broken_ends_in_2(self):
        # On UserPromptSubmit a 2 would block what the user says; on FileChanged it would wake the session.
        folder, venv = self.base / "no shell", self.install.root / "venv"
        old = base.Installation(folder, "old ‘main’", main_source=base.OLD_ENTRY, venv=venv).root
        broken = base.Installation(folder, "broken", main_source="raise ValueError('broken here')\n", venv=venv).root
        gone = base.Installation(folder, "no main", venv=venv).root
        (gone / "main.py").unlink()
        for root in (old, broken, gone):
            for sub in installer.HOOK_SUBCOMMANDS:
                with self.subTest(root=root.name, sub=sub):
                    self.assertEqual(self.start(root, sub)[0], 0)
        self.assertEqual(self.start(old, installer.REPORT)[1], ["[bridge] report"])
        self.assertEqual(self.start(broken, "handoff-inbox")[2], ["broken here"])
        # The positive control: Python itself ends in 2 where main.py does not know the subcommand, or is gone.
        for root in (old, gone):
            entry = installer.hook_entry(root, self.work, "handoff-inbox", installer.NO_SHELL)
            straight = [entry["command"], "-I", *entry["args"][3:]]
            self.assertEqual(subprocess.run(straight, input=event(), capture_output=True, timeout=120).returncode, 2)


class VersionTests(unittest.TestCase):
    def test_without_a_shell_on_windows_from_the_version_that_takes_arguments(self):
        for version, git_bash, form in (((2, 1, 138), GIT_BASH, "bash"), ((2, 1, 138), None, "powershell"),
                                        ((2, 1, 139), GIT_BASH, installer.NO_SHELL), ((2, 1, 139), None, installer.NO_SHELL),
                                        ((2, 1, 139), installer.NOT_SURE, installer.NO_SHELL),
                                        (None, None, installer.NO_SHELL), ((), GIT_BASH, "bash")):   # (): no answer in time
            with self.subTest(version=version, git_bash=git_bash), \
                    patch.object(installer, "claude_version", return_value=version), \
                    patch.object(installer, "git_bash", return_value=git_bash):
                root = Path(os.path.abspath("install"))
                self.assertEqual(installer.hook_shell(root), form if os.name == "nt" else "bash")
                self.assertTrue(installer.hook_shell_sure(root))
                self.assertTrue(installer.knows_file_changed(root))


class SettingsTests(HookFixture):
    """Written, known again, brought up to date and taken back, like the forms for a shell."""

    def setUp(self):
        super().setUp()
        self.add()
        self.wd = self.work.repo.resolve()
        self.path = self.wd / ".claude/settings.local.json"
        self.version = self.enterContext(patch.object(installer, "claude_version", return_value=(2, 1, 139)))
        self.enterContext(patch.object(installer, "hook_shell", side_effect=lambda root: self.shell))
        self.shell = installer.NO_SHELL

    def link(self, reminder=True, running=True):
        self.assertTrue(self.api().client_link_workdir(KEY, str(self.wd), True, reminder, running)["ok"])

    def start(self):
        self.assertTrue(hooks.startup(self.root, read_json(self.config), self.store.data))

    def entries(self):
        return [entry for event, _ in installer.HOOK_EVENTS for group in read_json(self.path)["hooks"].get(event, ())
                for entry in group["hooks"]]

    def expected(self, shell, running=True):
        return [installer.hook_entry(self.root, self.wd, sub, shell) for sub in installer.HOOK_SUBCOMMANDS
                if running or sub not in installer.RUNNING]

    def test_claude_code_is_asked_once_and_unknown_counts_as_new(self):
        from swall import backends, tools
        self.addCleanup(CLAUDE_VERSION.cache_clear)
        for said, version in (("2.1.139", (2, 1, 139)), (None, None), (OSError("not there"), None),
                              (subprocess.TimeoutExpired("claude", 3), ())):
            with self.subTest(said=said), patch.object(backends, "command_prefix", return_value=["claude"]), \
                    patch.object(tools, "version_of", side_effect=[said]) as asked:
                CLAUDE_VERSION.cache_clear()
                self.assertEqual([CLAUDE_VERSION(self.root) for _ in range(2)], [version] * 2)
                self.assertEqual(asked.call_count, 1)

    def test_starting_dot_bridge_brings_either_shells_form_up_to_date(self):
        mine = {"type": "command", "command": "python", "args": ["-I", "-c", "print(1)", "main.py"]}
        for shell in ("bash", "powershell"):
            with self.subTest(shell=shell):
                self.shell = shell
                self.link()
                self.assertEqual(self.entries(), self.expected(shell))
                settings = read_json(self.path)
                prompt = settings["hooks"]["UserPromptSubmit"][0]["hooks"]
                prompt[0]["timeout"] = 30
                prompt.append(mine)
                write_json(self.path, settings)
                self.shell = installer.NO_SHELL
                self.assertFalse(hooks.current(self.root, self.wd))
                self.start()
                now = self.expected(installer.NO_SHELL)
                place = installer.HOOK_SUBCOMMANDS.index("handoff-inbox")
                now[place] = dict(now[place], timeout=30)
                self.assertEqual(self.entries(), [*now[:place + 1], mine, *now[place + 1:]])
                self.assertTrue(hooks.takes_handoffs(self.root, self.wd))
                # From then on starting asks Claude Code nothing and writes nothing.
                before = self.path.read_bytes()
                with patch.object(installer, "hook_shell", side_effect=AssertionError), \
                        patch.object(hooks, "install", side_effect=AssertionError):
                    self.start()
                self.assertEqual(self.path.read_bytes(), before)
                self.api().client_unlink_workdir(KEY)
                self.path.unlink(missing_ok=True)

    def test_written_again_for_an_older_claude_code_no_argument_stays(self):
        self.link()
        self.assertEqual(self.entries(), self.expected(installer.NO_SHELL))
        for shell in ("bash", "powershell"):
            self.shell = shell
            hooks.sync(self.root, read_json(self.config))
            self.assertEqual(self.entries(), self.expected(shell))
        # Also where it cannot be told which shell it uses: only what is written for a shell keeps it.
        self.enterContext(patch.object(hooks, "keeps_shells", return_value=True))
        for before, after in (("bash", "bash"), (installer.NO_SHELL, "powershell")):
            with self.subTest(before=before), patch.object(hooks, "keeps_shells", return_value=False):
                self.shell = before
                hooks.sync(self.root, read_json(self.config))
            self.shell = "powershell"
            hooks.sync(self.root, read_json(self.config))
            self.assertEqual(self.entries(), self.expected(after))

    def test_taken_back_it_leaves_the_users_settings_as_they_were(self):
        self.path.parent.mkdir(exist_ok=True)
        mine = json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}},
                          ensure_ascii=False, indent=2) + "\n"
        for name, off in (("the tick", lambda: self.link(running=False)), ("the reminder", lambda: self.link(False, None)),
                          ("unlinked", lambda: self.api().client_unlink_workdir(KEY)),
                          ("uninstalled", lambda: installer.unmerge_all(self.root, False))):
            with self.subTest(name), redirect_stdout(StringIO()):
                self.path.write_text(mine, "utf-8", newline="\n")
                self.link()
                self.assertTrue(hooks.present(self.root, self.wd))
                off()
                if name == "the tick":
                    report, = self.expected(installer.NO_SHELL, running=False)
                    self.assertEqual(self.entries(), [report, {"type": "command", "command": "echo mine"}])
                    self.api().client_unlink_workdir(KEY)
                self.assertEqual(self.path.read_text("utf-8"), mine)
                self.assertFalse(hooks.present(self.root, self.wd))

    def test_with_arguments_of_the_users_after_ours_it_is_theirs(self):
        self.link(running=False)
        settings = read_json(self.path)
        settings["hooks"]["SessionStart"][0]["hooks"][0]["args"].append("--mine")
        write_json(self.path, settings)
        self.assertFalse(hooks.active(self.root, self.wd))
        self.assertTrue(hooks.present(self.root, self.wd))
        with redirect_stdout(StringIO()):
            installer.unmerge_all(self.root, False)
        self.assertEqual(read_json(self.path)["hooks"], settings["hooks"])

    def test_with_the_users_own_in_what_it_runs_it_is_theirs(self):
        def theirs(entry):
            if "args" in entry:
                entry["args"][2] += "\nprint('mine')"
            else:
                entry["command"] += " && echo mine"
        for shell in ("bash", installer.NO_SHELL):   # as it always was for a shell
            for event in ("SessionStart", "UserPromptSubmit"):
                with self.subTest(shell=shell, event=event), redirect_stdout(StringIO()):
                    self.shell = shell
                    self.link()
                    settings = read_json(self.path)
                    mine = settings["hooks"][event][0]["hooks"][0]
                    theirs(mine)
                    write_json(self.path, settings)
                    for again in (self.start, lambda: hooks.sync(self.root, read_json(self.config)), self.link):
                        again()
                        self.assertEqual(self.entries().count(mine), 1)
                    self.assertEqual(len(self.entries()), len(installer.HOOK_SUBCOMMANDS) + 1)   # ours beside it
                    self.api().client_unlink_workdir(KEY)
                    self.assertEqual(self.entries(), [mine])
                    self.path.unlink()

    def test_another_hook_that_names_our_main_is_not_ours(self):
        self.path.parent.mkdir(exist_ok=True)
        main = (self.root / "main.py").as_posix()
        for args in ([main, "health"], ["-I", "-c", "print(1)", main]):
            settings = {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "python", "args": args}]}]}}
            write_json(self.path, settings)
            self.assertFalse(hooks.present(self.root, self.wd))
            self.link()
            self.api().client_unlink_workdir(KEY)
            self.assertEqual(read_json(self.path), settings)

    def test_settings_that_cannot_be_parsed_still_say_whether_it_is_there(self):
        self.link()
        self.assertIsNotNone(installer._hook_left(self.root, self.wd, ()))
        whole = self.path.read_text("utf-8")
        beside = read_json(self.path)
        beside["hooks"]["SessionStart"].append("not a group")
        for text, there in ((whole + "}", True), (f"[{whole}]", True), (json.dumps(beside), True), ('{"hooks": {}', False)):
            self.path.write_text(text, "utf-8")
            with self.subTest(there=there):
                self.assertIs(hooks.present(self.root, self.wd), there)
                self.assertIs(installer._hook_left(self.root, self.wd, ()) is not None, there)

    def test_moving_to_the_bundled_python_changes_the_program_alone(self):
        self.link()
        settings = read_json(self.path)
        ours = settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]
        old, now = Path(ours["command"]), self.root / "runtime/cpython/python.exe"
        for theirs in (["--mine"], []):   # the user's, which sync leaves: after ours, then in what it runs
            ours["args"] = [*ours["args"][:7], *theirs]
            if not theirs:
                ours["args"][2] += "\nprint('mine')"
            write_json(self.path, settings)
            self.assertFalse(hooks._rewrite_python(self.path, self.root, [self.root / "another/python.exe"], now))
            self.assertTrue(hooks._rewrite_python(self.path, self.root, [old], now))
            self.assertEqual(read_json(self.path)["hooks"]["UserPromptSubmit"][0]["hooks"][0],
                             dict(ours, command=now.as_posix()))

    def test_a_session_that_opens_with_it_can_be_woken(self):
        self.link(running=False)
        self.assertFalse(session_inbox._bell_watched(self.store.data, self.wd))
        self.link()
        self.assertTrue(session_inbox._bell_watched(self.store.data, self.wd))
