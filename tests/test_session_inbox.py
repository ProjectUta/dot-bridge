"""Handing letters to a Claude Code session already running in a group's working folder (swall.session_inbox and the
hooks swall.hooks writes; design T23, critic M1, S1, S2, S6).

The hook commands run in the real shells of this platform (Windows PowerShell and Git Bash on Windows, sh elsewhere)
on a minimal installation in a temporary folder (main.py and HOOK_MODULES only, with a venv of its own):
they never exit 2, whatever is missing or older; one session takes each delivery; nothing waiting, or input that is
not what Claude Code sends, prints nothing; the input is read as UTF-8 and the folder comes from the command. Then the
app's side: the dialog lists the sessions of the working folder, a handoff waits for the next one or for the chosen
one, and the card follows what became of it: taken back when the letter goes elsewhere or is no longer
waiting. Fictional groups, members and sessions only."""
import io
import json
import locale
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

import install_snapshot as installer
from swall import handoff, hooks, outbox, scan as scanning, session_inbox, webui
from swall.analyze import SCHEMA_VERSION
from swall.state import Store, handed_keys, pending_keys
from swall.state import read_json, write_json
from tests.test_groupadmin import KEY, LETTER, add_command
from tests.test_handoff_redo import _Flow
from tests.test_hooks import HookFixture
from tests.test_outbox import A, B, GROUP, INBOX

ROOT = Path(__file__).resolve().parents[1]
OLD_ENTRY = '''import argparse
parser = argparse.ArgumentParser()
commands = parser.add_subparsers(dest="command", required=True)
commands.add_parser("session-report").add_argument("--repo")
parser.parse_args()
print("[bridge] report")
'''


def _git_bash():
    """Git for Windows' bash, as Claude Code runs a hook in it (never the WSL one in System32)."""
    named = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    if named and Path(named).is_file():
        return named
    git = shutil.which("git")
    if git:
        base = Path(git).resolve().parent
        for up in (base.parent, base.parent.parent):
            for rel in ("bin/bash.exe", "usr/bin/bash.exe"):
                if (up / rel).is_file():
                    return str(up / rel)
    return None


def shells():
    """{name: argv before the command} of the shells a hook may run in here."""
    if os.name != "nt":
        return {"sh": ["/bin/sh", "-c"]}
    found = {}
    powershell = shutil.which("powershell")
    if powershell:
        found["powershell"] = [powershell, "-NoProfile", "-NonInteractive", "-Command"]
    bash = _git_bash()
    if bash:
        found["bash"] = [bash, "-c"]
    return found


os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)   # the hooks run as in a session of the user's, also under claude -p


def run_shell(argv, command, stdin=b""):
    env = {k: v for k, v in os.environ.items() if not k.startswith("MSYS")}   # as Claude Code starts it
    return subprocess.run(argv + [command], input=stdin, capture_output=True, env=env, timeout=120)


def event(session_id="9f1c2a7e-0001", **fields):
    """A hook's input as Claude Code sends it (UTF-8 JSON). The prompt has text no ANSI code page here decodes as
    it is sent (à ends in a byte cp932 has no character for)."""
    value = dict(session_id=session_id, hook_event_name="UserPromptSubmit", prompt="继续 よろしく voilà")
    value.update(fields)
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def unguarded(command):
    """A hook command without what makes it exit 0 (the positive control of M1)."""
    command = command.removesuffix(" || exit 0").removesuffix("; exit 0")
    return re.sub(r"^\[ -f .*? \] \|\| exit 0; ", "", command)


# What the hooks for running sessions need, each of the standard library only.
HOOK_MODULES = ("swall.session_inbox", "swall.session_ask", "swall.session_brief")


def imported(stderr):
    """The modules a -X importtime run imported that are not the standard library (nor main.py's own module, nor the
    hook site imports for the interpreter's own installation, sitecustomize and usercustomize, when there is one)."""
    names = re.findall(r"^import time:\s+\d+ \|\s+\d+ \|\s*(\S+)\s*$", stderr, re.M)
    return sorted({n for n in names if n.split(".")[0] not in sys.stdlib_module_names
                   and n not in ("swall", *HOOK_MODULES, "sitecustomize", "usercustomize")})


class Installation:
    """A minimal installation in a folder whose name has spaces, quotes and non-ASCII text: its own venv, and of
    Dot Bridge only main.py and HOOK_MODULES (all the hooks for running sessions need)."""

    def __init__(self, base, name="inst ‘q’ 'x' é 日本", *, inbox_source=None, main_source=None, venv=None):
        self.root = base / name
        (self.root / "swall").mkdir(parents=True)
        (self.root / "main.py").write_text(main_source if main_source is not None
                                           else (ROOT / "main.py").read_text("utf-8"), encoding="utf-8")
        (self.root / "swall/__init__.py").write_text("", encoding="utf-8")
        (self.root / "swall/session_inbox.py").write_text(
            inbox_source if inbox_source is not None else (ROOT / "swall/session_inbox.py").read_text("utf-8"),
            encoding="utf-8")
        for module in HOOK_MODULES[1:]:
            shutil.copy(ROOT / (module.replace(".", "/") + ".py"), self.root / "swall")
        if venv is None:
            subprocess.run([sys.executable, "-I", "-m", "venv", "--without-pip", str(self.root / "venv")],
                           check=True, capture_output=True, timeout=300)
        else:
            shutil.copytree(venv, self.root / "venv", symlinks=True)
        self.data = self.root / "data"
        self.data.mkdir()

    def command(self, folder, sub="handoff-inbox", shell=None):
        return installer.hook_command(self.root, folder, sub, shell)

    def python(self, folder, sub, stdin, *extra):
        """The hook's subcommand run directly (no shell), for what does not depend on the shell."""
        return subprocess.Popen([str(installer.venv_python(self.root)), "-I", *extra, str(self.root / "main.py"), sub,
                                 "--repo", str(folder)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)


class _Shells(unittest.TestCase):
    """One installation for the whole class (a venv takes a while), a working folder with a hard name."""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name)
        cls.install = Installation(cls.base)
        cls.work = cls.base / "work 日本 'w' ‘s’"
        (cls.work / "子 folder").mkdir(parents=True)

    def setUp(self):
        for folder in (session_inbox.inbox_dir(self.install.data), session_inbox.claimed_dir(self.install.data),
                       session_inbox.sessions_dir(self.install.data)):
            shutil.rmtree(folder, ignore_errors=True)

    def deliver(self, folder=None, **kwargs):
        note = self.base / "handoff ‘n’ 日本.md"
        line = f"[Dot Bridge] 新交接单：请读 {note}（编号 0a1b2c3d）"
        return session_inbox.deliver(self.install.data, folder or self.work, line, **kwargs), line

    def waiting(self):
        folder = Path(session_inbox.inbox_dir(self.install.data))
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


class ClaimTests(_Shells):
    """T23: one session takes each delivery; nothing else is printed, ever; the standard library only."""

    def race(self, install):
        name, line = self.deliver()
        procs = [install.python(self.work, "handoff-inbox", None) for _ in range(2)]
        outs = [p.communicate(event(f"session-{i}"), timeout=120) for i, p in enumerate(procs)]
        return name, line, [p.returncode for p in procs], [out.decode("utf-8") for out, _ in outs]

    def test_two_sessions_at_once_one_takes_it(self):
        name, line, codes, outs = self.race(self.install)
        self.assertEqual(codes, [0, 0])
        self.assertEqual(sorted(out.replace("\r\n", "\n") for out in outs), ["", line + "\n"])
        self.assertEqual(self.waiting(), [])
        claimed = session_inbox.read(os.path.join(session_inbox.claimed_dir(self.install.data), name))
        winner = outs.index(next(o for o in outs if o))
        self.assertEqual(claimed["claimed_by"], session_inbox.session_key(f"session-{winner}"))
        # Positive control: taken by reading instead of renaming it away, both sessions get it.
        source = (ROOT / "swall/session_inbox.py").read_text("utf-8")
        self.assertIn("os.replace(os.path.join(inbox, name), taking)", source)
        copied = Installation(self.base / "copying", inbox_source=source.replace(
            "os.replace(os.path.join(inbox, name), taking)", "__import__('shutil').copyfile(os.path.join(inbox, name), taking)"),
            venv=self.install.root / "venv")
        self.install, kept = copied, self.install
        try:
            _, _, codes, outs = self.race(copied)
        finally:
            self.install = kept
        self.assertEqual(codes, [0, 0])
        self.assertTrue(all(outs), outs)

    def test_nothing_waiting_prints_nothing(self):
        self.deliver(folder=self.base / "another folder")
        proc = self.install.python(self.work, "handoff-inbox", None)
        out, err = proc.communicate(event(), timeout=120)
        self.assertEqual((proc.returncode, out), (0, b""))
        self.assertEqual(len(self.waiting()), 1)   # another folder's: not taken

    def test_input_that_is_not_what_claude_code_sends_prints_nothing_and_takes_nothing(self):
        self.deliver()
        for stdin in (b"", b"not json", b"[]", b"null", b'{"cwd": "x"}', b'{"session_id": 5}', b'{"session_id": ""}',
                      b"\xff\xfe{", b'{"session_id": "' + b"a" * 300 + b'"}'):
            with self.subTest(stdin=stdin[:20]):
                proc = self.install.python(self.work, "handoff-inbox", None)
                out, _ = proc.communicate(stdin, timeout=120)
                self.assertEqual((proc.returncode, out), (0, b""))
        for args in ([], ["--repo"], ["--bogus", "x"]):
            with self.subTest(args=args):
                done = subprocess.run([str(installer.venv_python(self.install.root)), "-I",
                                       str(self.install.root / "main.py"), "handoff-inbox", *args],
                                      input=event(), capture_output=True, timeout=120)
                self.assertEqual((done.returncode, done.stdout), (0, b""))
        self.assertEqual(len(self.waiting()), 1)

    def test_only_the_standard_library_is_imported(self):
        self.deliver()
        proc = self.install.python(self.work, "handoff-inbox", None, "-X", "importtime")
        out, err = proc.communicate(event(), timeout=120)
        self.assertEqual(proc.returncode, 0)
        self.assertTrue(out)
        self.assertIn("swall.session_inbox", err.decode("utf-8", "replace"))
        self.assertEqual(imported(err.decode("utf-8", "replace")), [])
        # Positive control: a module of Dot Bridge's own (or anything else) is seen.
        self.assertEqual(imported("import time:       120 |        340 |   swall.state\n"
                                  "import time:        80 |         80 | webview\n"), ["swall.state", "webview"])

    def test_the_session_is_recorded_and_forgotten(self):
        start = event(source="resume", session_title="草稿 ‘a’", hook_event_name="SessionStart")
        for sub, stdin in (("session-start", start), ("handoff-inbox", event())):
            proc = self.install.python(self.work, sub, None)
            self.assertEqual(proc.communicate(stdin, timeout=120)[0], b"")
        rows = session_inbox.sessions(self.install.data, self.work)
        self.assertEqual([(r["short"], r["source"], r["title"]) for r in rows], [("9f1c2a7e", "resume", "草稿 ‘a’")])
        self.assertEqual(session_inbox.sessions(self.install.data, self.work / "子 folder"), [])
        proc = self.install.python(self.work, "session-end", None)
        self.assertEqual(proc.communicate(event(hook_event_name="SessionEnd"), timeout=120), (b"", b""))
        self.assertEqual(session_inbox.sessions(self.install.data, self.work), [])


class EntryTests(_Shells):
    """r-map step 8: main.py takes the five hooks first, before argparse and config.json (entry) and, run as a
    script, before the portable layout is prepared (portable.prepare makes folders, sets the environment, takes a lock
    and may write config.json: nothing a prompt should wait for or fail on)."""

    def test_entry_takes_them_before_argparse(self):
        # entry() itself, for whoever calls it (main.py run as a script takes them even earlier): what argparse does
        # not know (an older version's main would exit 2 on it) never reaches it.
        import main
        from contextlib import redirect_stdout
        session_inbox.deliver(self.install.data, self.work, "[Dot Bridge] entry")
        for args, stdin, said in ((["handoff-inbox", "--repo", str(self.work)], event(), "[Dot Bridge] entry"),
                                  (["session-end", "--bogus"], b"not json", ""),
                                  (["handoff-inbox"], event(), "")):
            with self.subTest(args=args), redirect_stdout(io.StringIO()) as out, \
                    patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin), encoding="utf-8")):
                self.assertEqual(main.entry(args, data=self.install.data), 0)
                self.assertEqual(out.getvalue().strip(), said)

    def test_a_portable_installation_prepares_nothing_on_a_prompt(self):
        if sys.platform != "win32":
            self.skipTest("the portable layout is Windows only")
        source = (ROOT / "main.py").read_text("utf-8")
        early = re.compile(r"    if sys\.argv\[1:2\] and sys\.argv\[1\] in SESSION_HOOKS:\n(?:        .*\n)+")
        control = early.sub("", source)
        self.assertNotEqual(control, source)
        said = {}
        for name, main in (("portable", source), ("prepared first", control)):
            install = Installation(self.base / name, main_source=main, venv=self.install.root / "venv")
            (install.root / "runtime").mkdir()
            (install.root / "runtime/portable.json").write_text("{}", encoding="utf-8")
            session_inbox.deliver(install.data, self.work, "[Dot Bridge] " + name)
            # The bundled Python is not in this minimal installation: its venv's runs main.py as the hook would.
            done = subprocess.run([str(install.root / "venv/Scripts/python.exe"), "-I", str(install.root / "main.py"),
                                   "handoff-inbox", "--repo", str(self.work)], input=event(), capture_output=True,
                                  timeout=120)
            said[name] = (done.returncode, done.stdout.decode("utf-8").strip(), (install.root / "tmp").exists())
        self.assertEqual(said["portable"], (0, "[Dot Bridge] portable", False))
        # Positive control: without the early dispatch the preparation runs first (this installation has no swall of
        # its own beyond the inbox, so it fails there): the prompt's hook takes nothing.
        self.assertNotEqual(said["prepared first"][:2], (0, "[Dot Bridge] prepared first"))


class ShellTests(_Shells):
    """Critic M1 and S2: the commands as written into the settings, run in each shell a hook can run in here."""

    def setUp(self):
        super().setUp()
        self.shells = shells()
        if not self.shells:
            self.skipTest("no shell to run a hook in")

    def test_the_entry_names_the_shell_its_command_is_written_for(self):
        """B5b: on Windows the sh form, naming no shell, where Claude Code finds Git Bash (it runs such a hook
        there; "shell": "powershell" started PowerShell 7 only before Claude Code 2.1.310); the PowerShell form,
        naming it, where it finds none. Elsewhere always sh."""
        bash = Path("C:/Program Files/Git/bin/bash.exe")
        for found in (bash, None):
            with self.subTest(git_bash=found), patch.object(installer, "git_bash", return_value=found), \
                    patch.object(installer, "claude_version", return_value=(2, 1, 138)):   # one that needs a shell
                entries = installer.hook_groups(self.install.root, self.work)
                self.assertEqual(list(entries), ["SessionStart", "UserPromptSubmit", "SessionEnd", "FileChanged",
                                                 "PermissionRequest"])
                # The one that could stand in the way of what the user does there: its failure decides nothing.
                self.assertEqual({row["command"].split(" --repo ")[0].rpartition(" ")[2]: row["onFailure"]
                                  for groups in entries.values() for group in groups for row in group["hooks"]
                                  if "onFailure" in row}, {"handoff-permit": "continue"})
                powershell = os.name == "nt" and found is None
                for groups in entries.values():
                    for row in groups[0]["hooks"]:
                        self.assertEqual(row.get("shell"), "powershell" if powershell else None)
                        self.assertEqual(row["command"].startswith("Set-Alias "), powershell)
                        self.assertEqual(installer._hook_call(row["command"], (self.install.root,))[0],
                                         self.install.root)

    def test_it_takes_the_delivery_in_its_own_shell_with_non_ascii_folders(self):
        """S1: the folder of the command, not the input's cwd (here a subfolder), read as UTF-8 whatever the console
        code page; the line comes out as UTF-8. Each form in the shell it is written for (on Windows both: the sh
        form in Git Bash, the PowerShell form in PowerShell)."""
        forms = {"powershell": "powershell", "bash": "bash", "sh": "bash"}
        for name in [n for n in self.shells if os.name == "nt" or n == "sh"] or self.skipTest("no shell here"):
            with self.subTest(shell=name):
                _, line = self.deliver()
                command = self.install.command(self.work, shell=forms[name])
                done = run_shell(self.shells[name], command, event(cwd=str(self.work / "子 folder")))
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
                self.assertEqual(done.stdout.decode("utf-8").splitlines(), [line])
                self.assertEqual(self.waiting(), [])
                again = run_shell(self.shells[name], command, event())
                self.assertEqual((again.returncode, again.stdout), (0, b""))

    def test_the_cwd_read_in_the_console_code_page_would_miss_the_folder(self):
        """S1's positive control: reading the input as text (the console code page) and taking its cwd for the
        folder, as the critic found, never matches a folder with Japanese in its name."""
        # The hook's own interpreter reads text in the locale's encoding (this process may run in UTF-8 mode: -X utf8).
        if locale.getencoding().replace("-", "").lower() in ("utf8", "cp65001"):
            self.skipTest("the console code page here is UTF-8")
        source = (ROOT / "swall/session_inbox.py").read_text("utf-8")
        for old, new in (('raw = stream.buffer.read(INPUT_MAX + 1) if hasattr(stream, "buffer") else '
                          'stream.read().encode("utf-8")', 'raw = stream.read().encode("utf-8")'),
                         ("given = claim(data, folder, session_id, own=unasked(dict(opened=opened, mode=mode)))",
                          "given = claim(data, event.get('cwd') or folder, session_id)")):
            self.assertIn(old, source)
            source = source.replace(old, new)
        mutant = Installation(self.base / "text input", inbox_source=source, venv=self.install.root / "venv")
        session_inbox.deliver(mutant.data, self.work, "[Dot Bridge] x")
        proc = mutant.python(self.work, "handoff-inbox", None)
        out, _ = proc.communicate(event(cwd=str(self.work)), timeout=120)
        self.assertEqual((proc.returncode, out), (0, b""))
        # The same input to the real one: taken.
        session_inbox.deliver(self.install.data, self.work, "[Dot Bridge] y")
        proc = self.install.python(self.work, "handoff-inbox", None)
        self.assertEqual(proc.communicate(event(cwd=str(self.work)), timeout=120)[0].strip(), b"[Dot Bridge] y")

    def test_no_shell_and_no_installation_state_makes_it_exit_2(self):
        """M1: with this installation's main.py gone, with an older main.py that knows only the session report,
        with a venv whose Python no longer starts, with the whole installation gone, every hook in every shell exits 0
        and prints nothing but a report. Without the guards (positive control) sh and Git Bash give 2, which blocks a
        prompt."""
        base = self.base / "m1"
        old = Installation(base, "old ‘main’", main_source=OLD_ENTRY, venv=self.install.root / "venv")
        gone = Installation(base, "no main", venv=self.install.root / "venv")
        (gone.root / "main.py").unlink()
        broken = Installation(base, "broken venv", venv=self.install.root / "venv")
        config = broken.root / "venv/pyvenv.cfg"
        config.write_text(re.sub(r"(?m)^home = .*$", lambda _: "home = " + str(base / "no python here"),
                                 config.read_text("utf-8")), encoding="utf-8")
        deleted = base / "deleted ‘install’"   # never there: the folder was deleted by hand
        forms = {"powershell": installer._ps_command, "bash": installer._sh_command, "sh": installer._sh_command}
        controls = {}
        for shell, argv in self.shells.items():
            for root in (old.root, gone.root, broken.root, deleted):
                # Every hook with the older main.py; the one that blocks a prompt with the others.
                for sub in installer.HOOK_SUBCOMMANDS if root == old.root else ("handoff-inbox",):
                    command = forms[shell](root, self.work, sub)
                    with self.subTest(shell=shell, root=root.name, sub=sub):
                        done = run_shell(argv, command, event())
                        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-400:])
                        if sub != installer.REPORT:
                            self.assertEqual(done.stdout, b"")
                    if sub == "handoff-inbox" and root in (old.root, gone.root):
                        controls[shell, root.name] = run_shell(argv, unguarded(command), event()).returncode
        for (shell, name), code in controls.items():
            with self.subTest(control=shell, root=name):
                # PowerShell itself turns a failing program's 2 into 1 (no block, but an error on every prompt).
                self.assertEqual(code, 1 if shell == "powershell" else 2)

    def test_written_for_powershell_it_does_nothing_in_bash(self):
        """S2: a Claude Code that ran it in Git Bash after all (one older than the shell field): bash parses it and
        exits 0 without running anything. A command with PowerShell's call operator instead would exit 2 there."""
        if os.name != "nt" or "bash" not in self.shells:
            self.skipTest("Windows with Git Bash")
        self.deliver()
        for sub in installer.HOOK_SUBCOMMANDS:
            with self.subTest(sub=sub):
                done = run_shell(self.shells["bash"], installer._ps_command(self.install.root, self.work, sub), event())
                self.assertEqual((done.returncode, done.stdout), (0, b""))
        self.assertEqual(len(self.waiting()), 1)
        call = f"& {installer._ps_quote(str(installer.venv_python(self.install.root)))} -V; exit 0"
        self.assertEqual(run_shell(self.shells["bash"], call).returncode, 2)


def _hooks_on(root, folder):
    """The folder's settings with this installation's hooks, as linking with the reminder writes them."""
    path = folder / ".claude/settings.local.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"hooks": installer.hook_groups(root, folder)}), encoding="utf-8")


class _Running(_Flow):
    def setUp(self):
        super().setUp()
        self.root = self.api._group_config_path().parent.resolve()
        self.work = self.work.resolve()
        env = patch.dict(os.environ)   # the tests may run in a Claude Code themselves: no session here is that one
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_PID", None)

    def preview(self, *names):
        preview = self.api.handoff_preview([{"group": GROUP, "filename": name, "blob": None} for name in names])
        self.assertTrue(preview["ok"], preview)
        return preview

    def prompt(self, session_id, folder=None):
        """What the UserPromptSubmit hook prints for one prompt in that session."""
        out = io.StringIO()
        stdin = io.TextIOWrapper(io.BytesIO(event(session_id)), encoding="utf-8")
        self.assertEqual(session_inbox.run(["handoff-inbox", "--repo", str(folder or self.work)], self.store.data,
                                           stdin=stdin, stdout=out), 0)
        return out.getvalue()

    def line(self, note, delivery):
        """What the hook says as a session takes one letter's handoff file in."""
        return handoff.said(self.store.data, note, "zh", kind="running") + "\n"

    def records(self, name=A):
        return [r for key, rows in self.store.read().get("handoffs", {}).items() if json.loads(key)[1] == name
                for r in rows]


class DialogTests(_Running):
    def test_the_dialog_lists_the_sessions_of_the_working_folder(self):
        self.queue(A)
        session_inbox.register(self.store.data, self.work, "first-session", source="startup", started=time.time() - 60)
        session_inbox.register(self.store.data, self.work, "second-session", source="resume", started=time.time())
        session_inbox.register(self.store.data, self.folder / "elsewhere", "third-session")
        os.utime(Path(session_inbox.sessions_dir(self.store.data)) / (session_inbox.session_key("first-session") + ".json"),
                 (time.time() + 5, time.time() + 5))
        preview = self.preview(A)
        self.assertEqual([(s["short"], s["source"], s["group"], s["tool"]) for s in preview["sessions"]],
                         [("first-se", "startup", GROUP, "claude-code"), ("second-s", "resume", GROUP, "claude-code")])
        self.assertNotIn("session_id", json.dumps(preview))   # only its key, never the session's own ID
        self.assertFalse(preview["groups"][0]["running_hooks"])
        modes = {o["id"]: o["modes"] for o in preview["targets"]["options"]}
        self.assertEqual((modes["claude-cli"], modes["codex"]), (["new", "running"], ["new"]))
        _hooks_on(self.root, self.work)
        self.assertTrue(self.preview(A)["groups"][0]["running_hooks"])

    def test_without_the_hooks_nothing_waits_for_a_session(self):
        self.queue(A)
        result = self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "running")
        self.assertEqual((result["ok"], result["code"]), (False, "session_hooks_off"))
        self.assertEqual([r["outcome"] for r in self.records()], ["failed"])
        self.assertFalse(Path(session_inbox.inbox_dir(self.store.data)).exists())
        self.calls["launcher"].assert_not_called()
        # Not a target that can go to a running session.
        self.assertFalse(self.api.handoff_confirm(self.preview(A)["token"], "codex", "running")["ok"])


class DeliveryTests(_Running):
    def setUp(self):
        super().setUp()
        _hooks_on(self.root, self.work)
        self.key = self.queue(A)

    def test_the_next_session_to_speak_takes_it_and_the_card_says_so(self):
        before = self.store.read()
        result = self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "running")
        self.assertTrue(result["ok"], result)
        self.assertEqual((result["mode"], result["results"][0]["outcome"]), ("running", "queued_for_session"))
        record, = self.records()
        self.assertEqual((record["mode"], record["session"], record["outcome"]), ("running", None, "queued_for_session"))
        self.assertTrue(record["delivery"])
        self.assertEqual((result["results"][0]["read"], result["tasks"]), (False, []))
        # No session has it yet: not a read, nothing opened.
        state = self.store.read()
        self.assertEqual((state["outbox"], state["handled"]), (before["outbox"], before["handled"]))
        self.assertIn(self.key, {self.store.item_key(i) for i in self.store.pending()})
        for call in self.calls.values():
            call.assert_not_called()
        self.assertIn(self.key, handed_keys(state))   # waiting for a session: no blinking meanwhile
        # A session in another folder takes nothing; the next prompt here takes it, once.
        self.assertEqual(self.prompt("other-session", self.folder / "elsewhere"), "")
        said = self.prompt("this-session")
        note = self.store.handoff_path(next(i for i in self.store.pending() if i["filename"] == A))
        self.assertEqual(said, self.line(note, record["delivery"]))
        self.assertEqual(self.prompt("this-session"), "")
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        record, = self.records()
        self.assertEqual((record["outcome"], record["claimed_by"]), ("claimed", session_inbox.session_key("this-session")))
        self.assertAlmostEqual(record["claimed_at"], time.time(), delta=60)
        self.assertEqual(os.listdir(session_inbox.claimed_dir(self.store.data)), [])
        message = self.message(A)
        self.assertEqual([(h["outcome"], bool(h["claimed_at"])) for h in message["handoffs"]], [("claimed", True)])
        self.assertTrue(message["read_pending"])   # the session has it: marked as read, as the button does
        task, = self.store.read()["outbox"].values()
        self.assertEqual((task["kind"], task["queue_key"], task["status"]), ("read", self.key, "pending"))
        self.assertFalse(handoff.settle_sessions(self.store, self.config))   # nothing more to settle
        self.assertTrue(self.drain())
        self.assertEqual(self.store.read()["handled"][self.key], "marked_read")

    def test_a_portable_folder_moved_while_it_waited_the_line_names_where_the_file_is_now(self):
        # Review N1 (round 4): the handoff file goes with the data folder of a portable install folder moved since;
        # the hook, run from where the folder is now, names it there. Not moved: the line as it was written.
        self.assertTrue(self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "running")["ok"])
        delivery = self.records()[0]["delivery"]
        note = self.store.handoff_path(next(i for i in self.store.pending() if i["filename"] == A))
        moved = self.folder / "moved" / "data"
        shutil.copytree(self.store.data / "handoff", moved / "handoff")
        gone = note.with_name(note.name + ".gone")
        os.replace(note, gone)   # the old place no longer has it
        try:
            out = io.StringIO()
            stdin = io.TextIOWrapper(io.BytesIO(event("moved-session")), encoding="utf-8")
            self.assertEqual(session_inbox.run(["handoff-inbox", "--repo", str(self.work)], moved, stdin=stdin,
                                               stdout=out), 0)
        finally:
            os.replace(gone, note)
        there = moved / note.relative_to(self.store.data)
        self.assertEqual(out.getvalue(), self.line(there, delivery))
        self.assertEqual(self.prompt("this-session"), self.line(note, delivery))

    def test_a_chosen_session_only(self):
        session_inbox.register(self.store.data, self.work, "chosen-session")
        session_inbox.register(self.store.data, self.work, "other-session")
        chosen = session_inbox.session_key("chosen-session")
        result = self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "running", chosen)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.records()[0]["session"], chosen)
        self.assertEqual(self.prompt("other-session"), "")
        self.assertIn("[Dot Bridge]", self.prompt("chosen-session"))
        # One no longer there cannot be chosen; a session is only for a running session, of one group.
        session_inbox.forget(self.store.data, "other-session")
        gone = self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "running",
                                        session_inbox.session_key("other-session"))
        self.assertEqual((gone["ok"], gone["code"]), (False, "session_gone"))
        for args in (("claude-cli", None, chosen), ("claude-cli", "running", "not a key")):
            with self.subTest(args=args):
                self.assertFalse(self.api.handoff_confirm(self.preview(A)["token"], *args)["ok"])

    def test_no_session_in_a_day_or_the_chosen_one_ended_says_so_once(self):
        session_inbox.register(self.store.data, self.work, "ending-session")
        self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "running")
        self.queue(B)
        self.api.handoff_confirm(self.preview(B)["token"], "claude-cli", "running",
                                 session_inbox.session_key("ending-session"))
        session_inbox.forget(self.store.data, "ending-session")   # its SessionEnd hook
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual([(r["outcome"], r["code"]) for r in self.records(B)], [("unclaimed", "session_ended")])
        self.assertEqual(self.records(A)[0]["outcome"], "queued_for_session")
        later = time.time() + handoff.UNCLAIMED_SECONDS + 60
        # A day on, still waiting for a session: no "handed off a day ago, not marked as read" for it.
        self.assertEqual(handoff.remind(self.store, self.config["repos"], now=later), 0)
        self.assertTrue(handoff.settle_sessions(self.store, self.config, now=later))
        written = self.store.path.read_bytes()
        os.utime(self.store.path, (1, 1))
        self.assertFalse(handoff.settle_sessions(self.store, self.config, now=later))
        # Nothing more to settle: state.json is not even written again (the windows would refresh for nothing).
        self.assertEqual((self.store.path.stat().st_mtime, self.store.path.read_bytes()), (1, written))
        self.assertEqual([(r["outcome"], r["code"]) for r in self.records(A)], [("unclaimed", "expired")])
        state = self.store.read()
        said = [(n["kind"], n["title_key"], n["text_key"], n["params"]["filename"]) for n in state["notices"]]
        self.assertEqual(sorted(said), [("handoff", "notice_title_handoff_unclaimed", "notice_handoff_expired", A),
                                        ("handoff", "notice_title_handoff_unclaimed", "notice_handoff_session_ended", B)])
        # Out of the inbox: no session takes it any more; the letter is not handed off (it blinks again).
        self.assertEqual(self.prompt("late-session"), "")
        self.assertNotIn(self.key, handed_keys(state))
        self.assertIn(self.key, pending_keys(dict(state, tray_letters=[self.key])))
        self.assertEqual(handoff.remind(self.store, self.config["repos"], now=later), 0)
        # A week later the expired deliveries and the sessions with no prompt go.
        session_inbox.register(self.store.data, self.work, "quiet-session")
        week = later + handoff.SESSION_DAYS * 86400 + 60
        handoff.sweep(self.store, now=week)
        self.assertEqual(os.listdir(session_inbox.expired_dir(self.store.data)), [])
        self.assertEqual(os.listdir(session_inbox.sessions_dir(self.store.data)), [])


class _On(_Running):
    """A working folder with the reminder on (its hooks), letter A waiting."""

    def setUp(self):
        super().setUp()
        _hooks_on(self.root, self.work)
        self.key = self.queue(A)

    def running(self, *names, session=None):
        args = ("claude-cli", "running") + ((session,) if session else ())
        result = self.api.handoff_confirm(self.preview(*(names or (A,)))["token"], *args)
        self.assertTrue(result["ok"], result)
        return result

    def outcomes(self, name=A):
        return [(r["outcome"], r.get("code")) for r in self.records(name)]

    def files(self, folder):
        path = Path(folder(self.store.data))
        return sorted(os.listdir(path)) if path.is_dir() else []

    def handoff_notices(self):
        return [n for n in self.store.read().get("notices", []) if n.get("kind") == "handoff"]


class WithdrawTests(_On):
    """Review R1: a delivery still waiting for a session is taken back when its letter goes elsewhere or is no longer
    waiting (read, replied to, ignored): no session takes it in after that, and two sessions never both get it. A
    session that took it first keeps it; a failed try elsewhere leaves it waiting."""

    def test_handing_it_elsewhere_takes_it_back(self):
        self.running()
        delivery = self.records()[0]["delivery"]
        self.assertTrue(self.api.handoff_confirm(self.preview(A)["token"], "file")["ok"])
        self.assertEqual(self.prompt("later-session"), "")   # it went to the folder target, not to a session too
        self.assertEqual(self.outcomes(), [("unclaimed", "withdrawn"), ("folder", None)])
        self.assertEqual((self.files(session_inbox.inbox_dir), self.files(session_inbox.expired_dir)),
                         ([], [delivery[:-5] + ".withdrawn.json"]))
        self.assertIn(self.key, handed_keys(self.store.read()))   # handed off: to the folder
        self.assertFalse(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.handoff_notices(), [])   # the user's own doing: no notice
        self.assertEqual([h["code"] for h in self.message(A)["handoffs"]], ["withdrawn", None])

    def test_handed_again_to_a_running_session_two_sessions_never_both_get_it(self):
        session_inbox.register(self.store.data, self.work, "chosen-session")
        self.running()                                                  # the next session to speak here
        self.running(session=session_inbox.session_key("chosen-session"))   # then, again, the chosen one
        said = [self.prompt("other-session"), self.prompt("chosen-session")]
        self.assertEqual([("[Dot Bridge]" in s) for s in said], [False, True], said)
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.outcomes(), [("unclaimed", "withdrawn"), ("claimed", None)])

    def test_handed_again_the_old_one_goes_before_the_new_one_comes(self):
        # Between the new delivery and taking back the old one a prompt could take both, or one each in two sessions:
        # the old one is out of the inbox before the new one is in.
        self.running()
        old = self.records()[0]["delivery"]
        seen = []
        real = session_inbox.deliver

        def deliver(*args, **kwargs):
            seen.append(self.files(session_inbox.inbox_dir))
            return real(*args, **kwargs)

        with patch.object(session_inbox, "deliver", deliver):
            self.running()
        self.assertEqual(seen, [[]])
        self.assertEqual(self.outcomes(), [("unclaimed", "withdrawn"), ("queued_for_session", None)])
        self.assertEqual(self.files(session_inbox.expired_dir), [old[:-5] + ".withdrawn.json"])

    def test_a_failed_try_leaves_it_waiting(self):
        self.running()
        gone = self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "running",
                                        session_inbox.session_key("never-there"))
        self.assertEqual((gone["ok"], gone["code"]), (False, "session_gone"))
        self.assertEqual(self.outcomes(), [("queued_for_session", None), ("failed", "session_gone")])
        self.assertIn("[Dot Bridge]", self.prompt("later-session"))

    def test_marking_it_read_takes_it_back_at_once(self):
        self.running()
        self.assertTrue(self.api.client_mark_read(GROUP, A)["ok"])   # the receipt only queued
        self.assertEqual(self.prompt("later-session"), "")
        self.assertEqual(self.outcomes(), [("unclaimed", "withdrawn")])
        # Read here again (unread here only before): taken back as well.
        self.queue(B)
        item = next(i for i in self.store.pending() if i["filename"] == B)
        self.assertTrue(self.store.mark_unread_here(item))
        self.running(B)
        self.assertTrue(self.api.client_mark_read(GROUP, B)["local"])
        self.assertEqual(self.prompt("later-session"), "")
        self.assertEqual(self.outcomes(B), [("unclaimed", "withdrawn")])

    def test_ignoring_or_replying_takes_it_back(self):
        self.running()
        self.api.ignore(self.key)
        self.queue(B)
        self.running(B)
        self.store.finish(next(i for i in self.store.pending() if i["filename"] == B), "replied")   # a reply went out
        self.assertEqual(self.prompt("later-session"), "")
        self.assertEqual((self.outcomes(A), self.outcomes(B)), ([("unclaimed", "withdrawn")], [("unclaimed", "withdrawn")]))

    def note(self, name):
        """The letter's own handoff file."""
        return self.store.handoff_path(next(i for i in self.store.pending() if i["filename"] == name))

    def test_one_leaves_a_handoff_file_for_two_and_the_other_goes_to_a_session_all_the_same(self):
        keys = [self.key, self.queue(B)]
        self.running(A, B)   # one merged handoff file, one delivery
        first, = {r["delivery"] for n in (A, B) for r in self.records(n)}
        self.assertTrue(self.api.mark_read_many([keys[0]])["ok"])
        self.assertEqual((self.outcomes(A), self.outcomes(B)),
                         ([("unclaimed", "withdrawn")], [("queued_for_session", None)]))
        record, = self.records(B)
        self.assertNotEqual(record["delivery"], first)
        self.assertEqual((self.files(session_inbox.inbox_dir), self.files(session_inbox.expired_dir)),
                         ([record["delivery"]], [first[:-5] + ".withdrawn.json"]))
        # Nothing changed for the user: still handed off, no notice, nothing put back.
        state = self.store.read()
        self.assertIn(keys[1], handed_keys(state))
        self.assertEqual((state.get("known", {}), self.handoff_notices()), ({}, []))
        # A session is given its own handoff file, once, without the letter that left.
        own = self.note(B)
        said = self.prompt("later-session")
        self.assertIn(str(own), said)
        self.assertNotIn(A, own.read_text("utf-8"))
        self.assertEqual(self.prompt("another-session"), "")
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.outcomes(B), [("claimed", None)])

    def test_two_left_of_three_share_a_new_handoff_file_for_the_chosen_session(self):
        third = "20261210-1002-plums.md"
        self.push_letter(third)
        self.sha = self.follow()
        for name in (B, third):
            self.queue(name)
        session_inbox.register(self.store.data, self.work, "chosen-session")
        self.running(A, B, third, session=session_inbox.session_key("chosen-session"))
        self.api.ignore(self.key)
        self.assertEqual(self.outcomes(A), [("unclaimed", "withdrawn")])
        (one,), (two,) = self.records(B), self.records(third)
        self.assertEqual((one["outcome"], one["delivery"], one["note"]), (two["outcome"], two["delivery"], two["note"]))
        self.assertEqual(self.prompt("other-session"), "")
        note = handoff.note_path(self.store, one["note"])
        self.assertIn(str(note), self.prompt("chosen-session"))
        text = note.read_text("utf-8")
        self.assertEqual([name in text for name in (A, B, third)], [False, True, True])

    def test_all_that_leave_at_once_are_left_for_no_session(self):
        keys = [self.key, self.queue(B)]
        self.running(A, B)
        self.assertTrue(self.api.mark_read_many(keys)["ok"])
        self.assertEqual((self.outcomes(A), self.outcomes(B)), ([("unclaimed", "withdrawn")], [("unclaimed", "withdrawn")]))
        # Only the one delivery there ever was: the other was not left anew in between.
        self.assertEqual((self.files(session_inbox.inbox_dir), len(self.files(session_inbox.expired_dir))), ([], 1))

    def test_the_other_waits_to_go_again_where_its_handoff_file_has_gone(self):
        keys = [self.key, self.queue(B)]
        self.running(A, B)
        self.note(B).unlink()
        self.assertTrue(self.api.mark_read_many([keys[0]])["ok"])
        self.assertEqual(self.prompt("later-session"), "")
        self.assertEqual((self.outcomes(A), self.outcomes(B)),
                         ([("unclaimed", "withdrawn")], [("unclaimed", "withdrawn_other")]))
        # One notice says so; the user handed it off, so it does not blink (put back).
        state = self.store.read()
        self.assertNotIn(keys[1], handed_keys(state))
        self.assertEqual(set(state["known"]), {keys[1]})
        self.assertEqual(pending_keys(dict(state, tray_letters=keys)), set())
        notice, = self.handoff_notices()
        self.assertEqual((notice["text_key"], notice["params"]), ("notice_handoff_batch_withdrawn", {"filename": B}))
        # Handed off again, it is known no more: should that one go unclaimed, it blinks, as any would.
        self.running(B)
        self.assertEqual(self.store.read()["known"], {})

    def test_what_makes_the_handoff_file_go_takes_the_delivery_back_first(self):
        # A session must never be sent to a handoff file that is gone: the letter changed by its sender, or its
        # analysis redone by a newer version of Dot Bridge. The control: a scan with nothing new leaves it waiting.
        self.config.update(max_analyses_per_scan=0)

        def scan():
            with patch("swall.updates.check"), patch("swall.invites.follow_up"):
                self.assertEqual(scanning.scan(self.config, self.store, launch=Mock(),
                                               gh_runner=Mock(side_effect=OSError)), [])

        scan()
        scanning.ack(self.store, GROUP, self.sha)
        self.queue(B)
        scan()
        for change in (None, "analysis", "letter"):
            with self.subTest(change=change):
                self.running(A, B)
                notes = [self.note(A), self.note(B)]
                if change == "analysis":
                    for item in self.store.pending():
                        self.store.put(dict(item, analysis_version=SCHEMA_VERSION - 1))
                elif change == "letter":
                    path = self.peer.repo / INBOX / A
                    path.write_bytes(path.read_bytes().replace(b"Fruit", b"Changed"))
                    self.peer.run("commit", "-am", "changed content")
                    self.peer.run("push", "origin", "main")
                scan()
                waiting = self.files(session_inbox.inbox_dir)
                last = [self.records(name)[-1] for name in (A, B)]
                if change is None:
                    self.assertEqual([r["outcome"] for r in last], ["queued_for_session"] * 2)
                    self.assertEqual([len(waiting), notes[0].exists()], [1, True])
                elif change == "analysis":
                    self.assertEqual([(r["outcome"], r["code"]) for r in last], [("unclaimed", "withdrawn")] * 2)
                    self.assertEqual((waiting, [n.exists() for n in notes]), ([], [False, False]))
                    self.assertEqual(self.prompt("later-session"), "")
                else:
                    self.assertEqual([(r["outcome"], r.get("code")) for r in last],
                                     [("unclaimed", "withdrawn"), ("queued_for_session", None)])
                    self.assertEqual((waiting, notes[0].exists()), ([last[1]["delivery"]], False))
                    self.assertIn(str(notes[1]), self.prompt("last-session"))   # the other one's own

    def taken_between_two_changes(self):
        """The sender changed both letters of one handoff file, and a scan puts the new versions in one by one: with A's
        in, B waits on its own again, and a session takes it before B's is in. Returns (B as it was, its file, a
        function that puts B's new version in)."""
        self.queue(B)
        self.running(A, B)
        old = {item["filename"]: item for item in self.store.pending()}
        notes = {name: self.note(name) for name in old}

        def change(name):
            self.store.put(dict(old[name], fingerprint="0" * 64))

        change(A)
        self.assertFalse(notes[A].exists())   # control: no session has this one, and it goes
        self.assertIn(str(notes[B]), self.prompt("fast-session"))
        return old[B], notes[B], lambda: change(B)

    def test_the_handoff_file_a_session_has_just_taken_stays_for_it(self):
        _, note, change = self.taken_between_two_changes()
        change()
        self.assertTrue(note.exists())
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.outcomes(B), [("claimed", None)])

    def test_nor_does_it_go_once_the_window_has_noted_the_claim(self):
        item, note, change = self.taken_between_two_changes()
        self.assertTrue(handoff.settle_sessions(self.store, self.config))   # the window does so at once
        change()
        self.assertTrue(note.exists())
        # Control: taken a while ago, it was read long since, and goes with its version as any does.
        with self.store.edit() as state:
            state["handoffs"][self.store.item_key(item)][-1]["claimed_at"] -= 3600
        self.store.drop_handoff(item)
        self.assertFalse(note.exists())

    def test_a_letter_a_scan_takes_out_of_the_queue_takes_its_delivery_along(self):
        # Store.remove_stale: gone from the inbox, or its group muted on another device (drop_quiet mutes it here).
        self.queue(B)
        self.running(A, B)
        items = {item["filename"]: item for item in self.store.pending()}
        notes = {name: self.note(name) for name in items}
        self.store.remove_stale(items[A])
        record, = self.records(B)
        self.assertEqual((self.outcomes(A), record["outcome"]), ([("unclaimed", "withdrawn")], "queued_for_session"))
        self.assertEqual(self.files(session_inbox.inbox_dir), [record["delivery"]])   # control: the other one waits on
        self.assertEqual([notes[name].exists() for name in (A, B)], [False, True])
        self.store.remove_stale(items[B])
        self.assertEqual((self.outcomes(B), self.files(session_inbox.inbox_dir)), ([("unclaimed", "withdrawn")], []))
        self.assertEqual((notes[B].exists(), self.prompt("later-session")), (False, ""))

    def test_a_session_that_took_it_first_keeps_it(self):
        self.running()
        self.assertIn("[Dot Bridge]", self.prompt("fast-session"))
        self.assertTrue(self.api.handoff_confirm(self.preview(A)["token"], "file")["ok"])   # handed again after that
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.outcomes(), [("claimed", None), ("folder", None)])

    def test_taken_back_before_its_record_was_written_it_is_settled_all_the_same(self):
        # The rename done, the state write after it lost (another task of the same batch failed, the app ended).
        self.running()
        delivery = self.records()[0]["delivery"]
        self.assertTrue(session_inbox.withdraw(self.store.data, delivery))
        self.assertEqual(self.prompt("later-session"), "")
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.outcomes(), [("unclaimed", "withdrawn")])
        self.assertEqual(self.handoff_notices(), [])


class SettleTests(_On):
    """Review R2 and MU5: what a session took is settled whenever its record comes, and a hook that stopped half way
    took it all the same."""

    def test_a_delivery_taken_before_its_record_is_written_is_still_settled(self):
        original = handoff.add_records

        def racing(store, records, **kwargs):
            self.assertIn("[Dot Bridge]", self.prompt("fast-session"))   # the session took it at once
            handoff.settle_sessions(self.store, self.config)   # the scan or the window settles meanwhile
            self.assertEqual(len(self.files(session_inbox.claimed_dir)), 1)   # kept for its record
            return original(store, records, **kwargs)

        with patch.object(handoff, "add_records", racing):
            self.running()   # which settles it itself once its record is there
        record, = self.records()
        self.assertEqual((record["outcome"], record["claimed_by"]), ("claimed", session_inbox.session_key("fast-session")))
        self.assertFalse(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.files(session_inbox.claimed_dir), [])
        # One no record ever names goes after a week (sweep).
        session_inbox.deliver(self.store.data, self.work, "[Dot Bridge] x")
        self.assertIn("[Dot Bridge] x", self.prompt("fast-session"))
        handoff.settle_sessions(self.store, self.config)
        self.assertEqual(len(self.files(session_inbox.claimed_dir)), 1)
        handoff.sweep(self.store, now=time.time() + handoff.SESSION_DAYS * 86400 + 60)
        self.assertEqual(self.files(session_inbox.claimed_dir), [])

    def reads(self):
        return [row["queue_key"] for row in self.store.read()["outbox"].values() if row["kind"] == "read"]

    def test_the_scan_and_the_window_settling_at_once_mark_it_once(self):
        self.running()
        self.assertIn("[Dot Bridge]", self.prompt("fast-session"))
        marked = []
        real = handoff.finish_handoff

        def finish(*args):
            marked.append(args[-1])
            real(*args)

        gate = threading.Barrier(4)

        def settle():
            store = Store(self.store.data)   # as another process has it
            gate.wait()
            handoff.settle_sessions(store, self.config)

        with patch.object(handoff, "finish_handoff", finish):
            threads = [threading.Thread(target=settle) for _ in range(4)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(60)
        self.assertEqual((marked, self.reads(), self.outcomes()), ([self.key], [self.key], [("claimed", None)]))
        # Undone by the user: a later scan does not mark it again.
        task, = self.store.read()["outbox"]
        self.assertTrue(self.api.client_cancel_outbox([task])["ok"])
        handoff.settle_sessions(self.store, self.config)
        self.assertEqual((self.reads(), self.outcomes()), ([], [("claimed", None)]))
        self.assertTrue(self.message(A)["pending"])

    def test_a_file_that_is_being_read_this_moment_stops_no_letter_from_being_marked(self):
        # The scan and the window settle at once: on Windows one cannot delete what the other is reading.
        self.running()
        self.assertIn("[Dot Bridge]", self.prompt("fast-session"))
        claimed, real = Path(session_inbox.claimed_dir(self.store.data)), Path.unlink

        def unlink(path, missing_ok=False):
            if path.parent == claimed:
                raise PermissionError(13, "in use", str(path))
            real(path, missing_ok=missing_ok)

        with patch.object(Path, "unlink", unlink):
            self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual((self.reads(), self.outcomes()), ([self.key], [("claimed", None)]))
        self.assertEqual(len(list(claimed.iterdir())), 1)
        self.assertFalse(handoff.settle_sessions(self.store, self.config))   # the next one removes it, and marks nothing
        self.assertEqual((self.reads(), list(claimed.iterdir())), ([self.key], []))

    def test_each_letter_a_session_took_is_marked_unless_it_is_not_waiting_any_more(self):
        other = self.queue(B)
        self.running(A, B)   # one handoff file
        self.assertIn("[Dot Bridge]", self.prompt("fast-session"))
        self.api.ignore(other)   # after the session took it
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual((self.reads(), self.store.read()["handled"]), ([self.key], {other: "ignored"}))
        self.assertEqual((self.outcomes(A), self.outcomes(B)), ([("claimed", None)], [("claimed", None)]))

    def test_one_that_cannot_be_marked_stays_to_review_and_is_claimed(self):
        self.running()
        self.assertIn("[Dot Bridge]", self.prompt("fast-session"))
        with patch("swall.outbox.read_task", side_effect=ValueError("fixture: refused")):
            self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual((self.reads(), self.outcomes()), ([], [("claimed", None)]))
        self.assertTrue(self.message(A)["pending"])

    def test_whatever_goes_wrong_with_one_the_next_of_the_same_file_is_marked(self):
        other = self.queue(B)
        self.running(A, B)
        self.assertIn("[Dot Bridge]", self.prompt("fast-session"))
        real = outbox.read_task

        def refusing(config, repo, store, item, *args, **kwargs):
            if item["filename"] == A:
                raise AttributeError("fixture: refused \udc80")   # the log cannot take this text either
            return real(config, repo, store, item, *args, **kwargs)

        with patch.object(outbox, "read_task", refusing):
            self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual((self.reads(), self.outcomes(A), self.outcomes(B)),
                         ([other], [("claimed", None)], [("claimed", None)]))

    def test_marked_at_the_commit_checked_when_it_is_settled(self):
        self.running()
        self.assertIn("[Dot Bridge]", self.prompt("fast-session"))
        self.push_letter("20260102-0900-other.md")   # and a scan checked it: the letter waiting is of the commit before
        tip = self.follow()
        self.assertNotEqual(tip, self.sha)
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual([(row["queue_key"], row["pinned"]) for row in self.store.read()["outbox"].values()],
                         [(self.key, tip)])

    def test_one_unread_here_only_is_read_here_again(self):
        item = next(i for i in self.store.pending() if i["filename"] == A)
        self.assertTrue(self.store.mark_unread_here(item))
        self.running()
        self.assertIn("[Dot Bridge]", self.prompt("fast-session"))
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        state = self.store.read()
        self.assertEqual((state["outbox"], state["local_unread"], self.store.pending()), ({}, {}, []))

    def test_a_hook_that_stopped_after_its_rename_took_it(self):
        self.running()
        delivery = self.records()[0]["delivery"]
        claimed = Path(session_inbox.claimed_dir(self.store.data))
        claimed.mkdir(parents=True, exist_ok=True)
        os.replace(Path(session_inbox.inbox_dir(self.store.data)) / delivery, claimed / (delivery[:-5] + ".taking"))
        self.assertEqual(self.prompt("later-session"), "")
        self.assertFalse(handoff.settle_sessions(self.store, self.config))   # it may still be writing it
        old = time.time() - 700
        os.utime(claimed / (delivery[:-5] + ".taking"), (old, old))
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        record, = self.records()
        self.assertEqual((record["outcome"], record["claimed_by"]), ("claimed", None))
        self.assertEqual(self.files(session_inbox.claimed_dir), [])


class GateTests(_On):
    """Review R3: the dialog offers a running session where the folder's UserPromptSubmit hook is, not where the
    report alone is (the card's tick)."""

    def test_without_the_prompt_hook_no_running_session_takes_it(self):
        path = self.work / ".claude/settings.local.json"
        settings = json.loads(path.read_text("utf-8"))
        entry = settings["hooks"].pop("UserPromptSubmit")[0]["hooks"][0]   # taken out by hand
        path.write_text(json.dumps(settings), encoding="utf-8")
        self.assertTrue(hooks.active(self.root, self.work))   # the card: the reminder is on
        self.assertTrue(self.preview(A)["groups"][0]["session_hooks"])
        self.assertFalse(self.preview(A)["groups"][0]["running_hooks"])
        result = self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "running")
        self.assertEqual((result["ok"], result["code"]), (False, "session_hooks_off"))
        # With commands of the user's after it, it is theirs: as not there.
        settings["hooks"]["UserPromptSubmit"] = [{"hooks": [add_command(entry)]}]
        path.write_text(json.dumps(settings), encoding="utf-8")
        self.assertFalse(self.preview(A)["groups"][0]["running_hooks"])
        _hooks_on(self.root, self.work)   # what the tick writes
        self.assertTrue(self.preview(A)["groups"][0]["running_hooks"])

    def test_without_the_session_report_or_in_settings_that_do_not_parse_they_are_off(self):
        # Review S1 (round 4): the four go only with the reminder, and starting writes them again only where the
        # session report is (Git Bash installed or removed, a portable install folder moved): with the report taken
        # out by hand they may run nothing, so the dialog offers the tick again (it writes them all). Settings Claude
        # Code cannot parse run no hook. Positive control: the one taking handoffs in is there all the same (all the
        # gate looked at before).
        path = self.work / ".claude/settings.local.json"
        settings = json.loads(path.read_text("utf-8"))
        settings["hooks"]["SessionStart"][0]["hooks"] = [
            entry for entry in settings["hooks"]["SessionStart"][0]["hooks"]
            if installer._hook_call(installer._command_text(entry), (self.root,))[1] != installer.REPORT]   # taken out by hand
        path.write_text(json.dumps(settings), encoding="utf-8")
        self.assertTrue(hooks.active(self.root, self.work, installer.HANDOFF))
        group = self.preview(A)["groups"][0]
        self.assertEqual((group["session_hooks"], group["running_hooks"]), (False, False))
        result = self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "running")
        self.assertEqual((result["ok"], result["code"]), (False, "session_hooks_off"))
        # Settings that do not parse, with this installation's commands in them: the report as there (taking back
        # looks there), the hooks for running sessions off.
        _hooks_on(self.root, self.work)
        path.write_text(path.read_text("utf-8") + ", oops", encoding="utf-8")
        self.assertEqual((hooks.active(self.root, self.work), hooks.active(self.root, self.work, installer.HANDOFF)),
                         (True, False))
        self.assertFalse(self.preview(A)["groups"][0]["running_hooks"])


class WindowTests(_On):
    """Review S2 (round 4): the window settles what a session took as soon as it is taken (webui._watch_ui watches
    data/handoff/claimed and data/sessions) and draws the card again at once, not after the next scan; while those
    stay as they are it does not look again."""

    def test_the_card_says_claimed_as_soon_as_a_session_takes_it(self):
        self.running()
        looks = []
        real = handoff.settle_sessions

        def settle(*args, **kwargs):
            looks.append(self.outcomes())
            return real(*args, **kwargs)

        def ticks():
            yield False                                            # the first look: nothing taken yet
            yield False                                            # nothing changed since
            self.assertEqual((len(looks), refresh.call_count), (1, 1))
            self.assertIn("[Dot Bridge]", self.prompt("later-session"))
            yield False                                            # taken: settled, and drawn again
            yield True
        stop = Mock()
        stop.wait.side_effect = ticks()
        # The window's own checks of the theme and the screens are left out. For the rest a Mac stays one: its platform
        # is part of how session_inbox.folder_key names the folder.
        with patch.object(webui, "sys", Mock(wraps=sys, platform="linux")), \
                patch.object(handoff, "settle_sessions", settle), \
                patch.object(self.api, "_refresh") as refresh:
            webui._watch_ui(self.api, "token", stop)
        self.assertEqual((looks, refresh.call_count), ([[("queued_for_session", None)]] * 2, 2))
        record, = self.records()
        self.assertEqual((record["outcome"], record["claimed_by"]),
                         ("claimed", session_inbox.session_key("later-session")))


class SessionRecordTests(_On):
    """Review R4, MU1, MU2 and N4: the sessions recorded, with no handoff ever made too; the day before the reminder
    counts from when a session took the letter."""

    def start(self, session_id, source):
        stdin = io.TextIOWrapper(io.BytesIO(event(session_id, source=source, hook_event_name="SessionStart")),
                                 encoding="utf-8")
        self.assertEqual(session_inbox.run(["session-start", "--repo", str(self.work)], self.store.data, stdin=stdin,
                                           stdout=io.StringIO()), 0)

    def row(self, session_id):
        return Path(session_inbox.sessions_dir(self.store.data)) / (session_inbox.session_key(session_id) + ".json")

    def test_a_week_without_a_prompt_the_session_goes_also_before_any_handoff(self):
        session_inbox.register(self.store.data, self.work, "quiet-session")
        session_inbox.register(self.store.data, self.work, "busy-session")
        old = time.time() - 8 * 86400
        for name in ("quiet-session", "busy-session"):
            os.utime(self.row(name), (old, old))
        self.assertFalse((self.store.data / "handoff").exists())
        self.prompt("busy-session")   # a prompt: active again
        handoff.sweep(self.store)
        self.assertEqual([s["short"] for s in session_inbox.sessions(self.store.data, self.work)], ["busy-ses"])

    def test_the_reminder_day_counts_from_the_claim(self):
        self.running()
        self.prompt("taking-session")
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        with self.store.edit() as live:
            record, = live["handoffs"][self.key]
            record["at"] = record["claimed_at"] - 20 * 3600   # handed 20 hours before a session took it
            claimed = record["claimed_at"]
        # Marked as read by that, it is not reminded of, sent or not; undone by the user, it is.
        self.assertEqual(handoff.remind(self.store, self.config["repos"], now=claimed + 25 * 3600), 0)
        self.assertTrue(self.api.client_cancel_outbox(list(self.store.read()["outbox"]))["ok"])
        self.assertEqual(handoff.remind(self.store, self.config["repos"], now=claimed + 5 * 3600), 0)
        self.assertEqual(handoff.remind(self.store, self.config["repos"], now=claimed + 25 * 3600), 1)

    def test_compacting_keeps_when_and_how_the_session_started(self):
        self.start("long-session", "resume")
        started = session_inbox.read(str(self.row("long-session")))["started_at"]
        with patch.object(time, "time", return_value=started + 3600):
            self.start("long-session", "compact")
            self.start("fresh-session", "compact")   # none recorded before: as it says
        rows = {s["short"]: (s["source"], s["started_at"]) for s in session_inbox.sessions(self.store.data, self.work)}
        self.assertEqual(rows, {"long-ses": ("resume", started), "fresh-se": ("compact", started + 3600)})


class ReminderSwitchTests(unittest.TestCase):
    """Brief 6: without the user saying so, a folder gets the hooks only while the analysis backend is Claude (as
    before the hooks were gathered in swall.hooks), not because this computer has Claude Code."""

    def test_wanted_follows_the_analysis_backend_only(self):
        with patch("swall.backends.selection", return_value=("none", None)), \
                patch("swall.backends.option", return_value={"available": True}), \
                patch("swall.tools.app_installed", return_value=True):
            self.assertFalse(hooks.wanted({}, Path("unused")))
        with patch("swall.backends.selection", return_value=("claude", None)):
            self.assertTrue(hooks.wanted({}, Path("unused")))


class UninstallTests(unittest.TestCase):
    """Brief 7: uninstalling, keeping the files or not, takes every hook of this installation out (none keeps running
    a Python of an uninstalled Dot Bridge on each prompt) and only those; BRIDGE_ME goes back by its record."""

    def test_every_hook_goes_and_only_those(self):
        with tempfile.TemporaryDirectory() as temp:
            root, work = Path(temp) / "install", Path(temp) / "work 日本"
            root.mkdir()
            work.mkdir()
            (root / "main.py").write_text("", encoding="utf-8")
            (root / "config.json").write_text(json.dumps({"repos": [{"workdir": str(work), "me": "Wren"}]}),
                                              encoding="utf-8")
            settings = work / ".claude/settings.local.json"
            settings.parent.mkdir()
            mine = {"type": "command", "command": "echo mine"}
            settings.write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [mine]}]}}), encoding="utf-8")
            with redirect():
                installer.merge_settings(root, work, "Wren", False, running=True)   # the user ticked them
            merged = json.loads(settings.read_text("utf-8"))
            self.assertEqual([installer._command_text(h) for g in merged["hooks"]["UserPromptSubmit"] for h in g["hooks"]],
                             ["echo mine", installer.hook_command(root, work, "handoff-inbox")])
            self.assertEqual([installer._command_text(h) for h in merged["hooks"]["SessionEnd"][0]["hooks"]],
                             [installer.hook_command(root, work, "session-end")])
            # Positive control: taking back only the session report's event, as before, leaves the others running.
            with patch.object(installer, "HOOK_EVENTS", installer.HOOK_EVENTS[:1]):
                partial, _ = installer.strip_settings(merged, installer._hook_commands(root, work), False)
            self.assertEqual(sorted(partial["hooks"]), ["FileChanged", "PermissionRequest", "SessionEnd", "UserPromptSubmit"])
            with redirect():
                installer.unmerge_all(root, False)
            self.assertEqual(json.loads(settings.read_text("utf-8")),
                             {"hooks": {"UserPromptSubmit": [{"hooks": [mine]}]}})


class FolderWithdrawTests(HookFixture):
    """B5b: what waits for a running session in a working folder is taken back at once once the folder no longer
    takes handoffs in: unlinked, changed, the reminder or the hooks for running sessions turned off, the group left or
    removed, Dot Bridge uninstalled. No session there takes it after that (not even with the hooks back); the card
    says so (withdrawn_folder), and no notice comes a day later. Done in Dot Bridge, the letter is put back: it does
    not blink. Linking the folder again as it is leaves it waiting."""

    def setUp(self):
        super().setUp()
        self.push = False   # leaving only removes the group from this device
        self.add()
        self.wd = self.work.repo.resolve()
        self.app = self.api()
        self.assertTrue(self.app.client_link_workdir(KEY, str(self.wd), True, None, True)["running_hooks"])
        self.key = self.store.key(KEY, LETTER, "f" * 40)
        self.name = handoff.queue_for_session(self.store, self.wd, self.store.data / "handoff" / "note.md")
        handoff.add_records(self.store, [(self.key, handoff.new_record(
            "claude-cli", {"outcome": "queued_for_session"}, at=time.time(), workspace=self.wd, mode="running",
            delivery=self.name))])
        # Another folder's: never taken back with this one (uninstalling takes back every folder's).
        self.other = session_inbox.deliver(self.store.data, self.folder / "elsewhere", "[Dot Bridge] elsewhere")

    def prompt(self):
        out = io.StringIO()
        stdin = io.TextIOWrapper(io.BytesIO(event("later-session")), encoding="utf-8")
        session_inbox.run(["handoff-inbox", "--repo", str(self.wd)], self.store.data, stdin=stdin, stdout=out)
        return out.getvalue()

    def records(self):
        return [(r["outcome"], r.get("code")) for r in self.store.read().get("handoffs", {}).get(self.key, [])]

    def waiting(self):
        """The deliveries in the inbox, this folder's and the other one's in that order (none taken back)."""
        inbox = Path(session_inbox.inbox_dir(self.store.data))
        return sorted(os.listdir(inbox), key=lambda name: (name != self.name, name)) if inbox.is_dir() else []

    def taken_back(self, recorded=True, every=False):
        self.assertEqual(self.prompt(), "")
        inbox, expired = (Path(f(self.store.data)) for f in (session_inbox.inbox_dir, session_inbox.expired_dir))
        gone = sorted(name[:-5] + ".off.json" for name in (self.name, self.other)[:2 if every else 1])
        self.assertEqual((sorted(os.listdir(inbox)), sorted(os.listdir(expired))), ([] if every else [self.other], gone))
        if recorded:
            self.assertEqual(self.records(), [("unclaimed", "withdrawn_folder")])
            # The user's own doing in Dot Bridge: the letter is put back, waiting and quiet, as it was handed off.
            state = self.store.read()
            self.assertEqual(set(state.get("known", {})), {self.key})
            self.assertEqual(pending_keys(dict(state, tray_letters=[self.key])), set())
        handoff.settle_sessions(self.store, read_json(self.config),
                                now=time.time() + handoff.UNCLAIMED_SECONDS + 60)
        self.assertEqual([n for n in self.store.read().get("notices", []) if n.get("kind") == "handoff"], [])

    def test_linking_it_again_as_it_is_leaves_it_waiting(self):
        # The positive control of the others: nothing changed for the folder, so a session there takes it.
        self.app.client_link_workdir(KEY, str(self.wd))
        self.app.client_link_workdir(KEY, str(self.wd), True, True)
        self.assertEqual(self.records(), [("queued_for_session", None)])
        self.assertIn("[Dot Bridge]", self.prompt())

    def test_unlinking(self):
        self.assertTrue(self.app.client_unlink_workdir(KEY)["ok"])
        self.taken_back()

    def test_changing_the_folder(self):
        self.assertTrue(self.app.client_link_workdir(KEY, str(self.clone("second")))["ok"])
        self.taken_back()

    def test_turning_the_reminder_off(self):
        self.assertIs(self.app.client_link_workdir(KEY, str(self.wd), True, False)["session_hooks"], False)
        self.taken_back()

    def test_turning_the_hooks_for_running_sessions_off(self):
        result = self.app.client_link_workdir(KEY, str(self.wd), True, None, False)
        self.assertEqual((result["session_hooks"], result["running_hooks"]), (True, False))
        self.taken_back()
        # On again: what was taken back stays so (no session takes it in with the hooks back).
        self.app.client_link_workdir(KEY, str(self.wd), True, None, True)
        self.assertEqual(self.prompt(), "")

    def test_leaving_the_group(self):
        preview = self.app.client_leave_group_preview(KEY)
        self.assertTrue(self.app.client_leave_group_confirm(KEY, preview["preview_hash"])["ok"])
        self.taken_back(recorded=False)   # the group's records went with it
        self.assertEqual(self.records(), [])

    def test_removing_the_group(self):
        from swall import groupadmin
        self.assertTrue(groupadmin.remove_group(self.config, self.store, KEY)["ok"])
        self.taken_back(recorded=False)

    def test_a_folder_no_longer_linked_is_taken_back_at_the_next_sync(self):
        # The configuration changed outside the window (an older version, an edit by hand): the next sync (starting,
        # installing) takes the folder back as no longer linked, and what waited there with it.
        config = read_json(self.config)
        config["repos"][0]["workdir"] = None
        write_json(self.config, config)
        # Review N6 (round 4): what installing would do, only said (its preview), takes nothing back.
        hooks.sync(self.root, read_json(self.config), preview=True)
        self.assertEqual(self.waiting(), [self.name, self.other])
        hooks.sync(self.root, read_json(self.config))
        self.assertFalse((self.wd / ".claude/settings.local.json").exists())
        self.taken_back(recorded=False)
        self.assertEqual(self.records(), [("unclaimed", "withdrawn_folder")])   # settled as taken back, no notice
        self.assertIn(self.key, pending_keys(dict(self.store.read(), tray_letters=[self.key])))   # not put back

    def test_uninstalling(self):
        # Review N6 (round 4): the uninstaller's preview (a dry run) takes nothing back.
        with redirect():
            installer.unmerge_all(self.root, True)
        self.assertEqual(self.waiting(), [self.name, self.other])
        with redirect() as out:
            installer.unmerge_all(self.root, False)
        self.assertIn("撤回了 2 份还没被会话领取的交接单", out.getvalue())
        self.assertEqual(self.records(), [("queued_for_session", None)])   # the uninstaller writes no state
        self.taken_back(recorded=False, every=True)
        self.assertEqual(self.records(), [("unclaimed", "withdrawn_folder")])   # settled as taken back, no notice
        self.assertIn(self.key, pending_keys(dict(self.store.read(), tray_letters=[self.key])))   # not put back
        # Installing over the kept files later: nothing waits there any more.
        hooks.sync(self.root, read_json(self.config))
        self.assertEqual(self.prompt(), "")


def redirect():
    from contextlib import redirect_stdout
    return redirect_stdout(io.StringIO())


if __name__ == "__main__":
    unittest.main()
