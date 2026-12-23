"""Handing letters to a Claude Code session already running in a group's working folder (swall.session_inbox and the
hooks swall.hooks writes; design T23, critic M1, S1, S2, S6).

The hook commands run in the real shells of this platform (Windows PowerShell and Git Bash on Windows, sh elsewhere)
on a minimal installation in a temporary folder (main.py and swall/session_inbox.py only, with a venv of its own):
they never exit 2, whatever is missing or older; one session takes each delivery; nothing waiting, or input that is
not what Claude Code sends, prints nothing; the input is read as UTF-8 and the folder comes from the command. Then the
app's side: delivery to any running session, read only on a request for new letters, expiry and withdrawal.
Fictional groups, members and sessions only."""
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
import time
import unittest
from unittest.mock import Mock, patch

import install_snapshot as installer
from swall import handoff, hooks, i18n, scan, send, session_inbox, webui
from swall.state import handed_keys
from swall.state import read_json, write_json
from tests.test_groupadmin import KEY, LETTER
from tests.test_handoff_redo import _Flow
from tests.test_hooks import HookFixture
from tests.test_outbox import A, B, GROUP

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


def run_shell(argv, command, stdin=b""):
    env = {k: v for k, v in os.environ.items() if not k.startswith("MSYS")}   # as Claude Code starts it
    return subprocess.run(argv + [command], input=stdin, capture_output=True, env=env, timeout=120)


def event(session_id="9f1c2a7e-0001", **fields):
    """A hook input as Claude Code sends it (UTF-8 JSON)."""
    value = dict(session_id=session_id, hook_event_name="UserPromptSubmit", prompt="看新信")
    value.update(fields)
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def unguarded(command):
    """A hook command without what makes it exit 0 (the positive control of M1)."""
    command = command.removesuffix(" || exit 0").removesuffix("; exit 0")
    return re.sub(r"^\[ -f .*? \] \|\| exit 0; ", "", command)


def imported(stderr):
    """The modules a -X importtime run imported that are not the standard library (nor main.py's own module, nor the
    hook site imports for the interpreter's own installation, sitecustomize and usercustomize, when there is one)."""
    names = re.findall(r"^import time:\s+\d+ \|\s+\d+ \|\s*(\S+)\s*$", stderr, re.M)
    return sorted({n for n in names if n.split(".")[0] not in sys.stdlib_module_names
                   and n not in ("swall", "swall.session_inbox", "sitecustomize", "usercustomize")})


class Installation:
    """A minimal installation in a folder whose name has spaces, quotes and non-ASCII text: its own venv, and of
    Dot Bridge only main.py and swall/session_inbox.py (all the hooks for running sessions need)."""

    def __init__(self, base, name="inst ‘q’ 'x' é 日本", *, inbox_source=None, main_source=None, venv=None):
        self.root = base / name
        (self.root / "swall").mkdir(parents=True)
        (self.root / "main.py").write_text(main_source if main_source is not None
                                           else (ROOT / "main.py").read_text("utf-8"), encoding="utf-8")
        (self.root / "swall/__init__.py").write_text("", encoding="utf-8")
        (self.root / "swall/session_inbox.py").write_text(
            inbox_source if inbox_source is not None else (ROOT / "swall/session_inbox.py").read_text("utf-8"),
            encoding="utf-8")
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
    """r-map step 8: main.py takes the three hooks first, before argparse and config.json (entry) and, run as a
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
            with self.subTest(git_bash=found), patch.object(installer, "git_bash", return_value=found):
                entries = installer.hook_entries(self.install.root, self.work)
                self.assertEqual(list(entries), ["SessionStart", "UserPromptSubmit", "SessionEnd"])
                powershell = os.name == "nt" and found is None
                for event_name, rows in entries.items():
                    for row in rows:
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
                         ("for payload in claim(data, folder, session_id):",
                          "for payload in claim(data, event.get('cwd') or folder, session_id):")):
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
    path.write_text(json.dumps({"hooks": {event: [{"hooks": rows}]
                                          for event, rows in installer.hook_entries(root, folder).items()}}),
                    encoding="utf-8")


class _Running(_Flow):
    def setUp(self):
        super().setUp()
        self.root = self.api._group_config_path().parent.resolve()
        self.work = self.work.resolve()

    def prompt(self, session_id, folder=None, prompt="看新信"):
        """What the UserPromptSubmit hook prints for one prompt in that session."""
        out = io.StringIO()
        stdin = io.TextIOWrapper(io.BytesIO(event(session_id, prompt=prompt)), encoding="utf-8")
        self.assertEqual(session_inbox.run(["handoff-inbox", "--repo", str(folder or self.work)], self.store.data,
                                           stdin=stdin, stdout=out), 0)
        return out.getvalue()

    def records(self, name=A):
        return [r for key, rows in self.store.read().get("handoffs", {}).items() if json.loads(key)[1] == name
                for r in rows]


class _On(_Running):
    """A working folder with the reminder on (its hooks), letter A waiting."""

    def setUp(self):
        super().setUp()
        _hooks_on(self.root, self.work)
        self.key = self.queue(A)

        self.api.set_handoff_default("claude-cli")

    def running(self, *names):
        session_inbox.register(self.store.data, self.work, "live")
        keys = [next(self.store.item_key(i) for i in self.store.pending() if i["filename"] == name) for name in (names or (A,))]
        result = self.api.handoff_many(keys)
        self.assertTrue(result["ok"], result)
        return result

    def outcomes(self, name=A):
        return [(r["outcome"], r.get("code")) for r in self.records(name)]

    def files(self, folder):
        path = Path(folder(self.store.data))
        return sorted(os.listdir(path)) if path.is_dir() else []

    def handoff_notices(self):
        return [n for n in self.store.read().get("notices", []) if n.get("kind") == "handoff"]


class RequestTests(unittest.TestCase):
    def test_requests_inside_clauses(self):
        for prompt in ("看下新信，讲讲说了什么", "有没有新信", "有新的信吗", "来新信了吗", "新信看一下",
                       "你先看一下群里的新信再继续", "继续做，顺便看下新信", "帮我收下新来的信", "新信到了没",
                       "不用等，读下新的信", "Please check for new letters and summarize them.",
                       "Could you read the new letter now?", "続ける前に新しい手紙を見てください", "ところで新着の手紙ある？",
                       "啊" * 3997 + "看新信"):
            self.assertTrue(session_inbox._asks_for_mail(prompt), prompt)

    def test_exclusions_and_limits(self):
        self.assertTrue(session_inbox._asks_for_mail("先别处理新信，等一下再看新信"))
        for prompt in ("看新信息", "有新信号吗", "查新信用", "读新信任", "看新信封", "查新信箱",
                       "先别看新信", "不要看新信", "不用再查新信", "先不处理新信", "勿收新信", "没必要读新信",
                       "新信先别看", "新信没必要看", "看新信的功能", "查新信的按钮", "查看新信的钩子", "看新信的提示", "读新信的时候",
                       "看一下，新信", "新信。继续看", "看" + "啊" * 100 + "新信", "啊" * 3998 + "看新信",
                       "please don't check new letters", "do not read the new letter", "no need to check new letters",
                       "check new letterbox", "新しい手紙を見てはいけない"):
            self.assertFalse(session_inbox._asks_for_mail(prompt), prompt)


class DeliveryTests(_On):
    def assert_unread(self, result, *keys):
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["queued"])
        self.assertFalse(self.store.read()["outbox"])
        self.assertEqual({self.store.item_key(i) for i in self.store.pending()}, set(keys or (self.key,)))

    def test_desktop_uses_the_inbox_and_keeps_the_original_target(self):
        with patch.object(webui, "available_targets", return_value=["claude", "claude-cli"]):
            self.assertTrue(self.api.set_handoff_default("claude")["ok"])
            self.assertIn("看新信", self.running()["message"])
            self.calls["opener"].assert_not_called()
            self.api.set_handoff_default("claude-cli")
        self.assertTrue(self.prompt("desktop", prompt="继续做，顺便看下新信"))
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.records()[0]["target"], "claude")

    def test_inactive_session_opens_new(self):
        session_inbox.register(self.store.data, self.work, "live")
        row, = Path(session_inbox.sessions_dir(self.store.data)).glob("*.json")
        old = time.time() - 12 * 3600 - 1
        os.utime(row, (old, old))
        self.assert_unread(self.api.handoff(self.key))
        self.calls["launcher"].assert_called_once()

    def test_second_click_opens_new_once(self):
        self.running()
        self.assert_unread(self.api.handoff(self.key))
        self.assertIn(("unclaimed", "withdrawn"), self.outcomes())
        self.assertEqual(self.prompt("live"), "")
        self.calls["launcher"].assert_called_once()
        # A new click can offer the same letter to the running session again.
        self.assert_unread(self.api.handoff(self.key))
        self.assertIn("[Dot Bridge]", self.prompt("live"))

    def test_second_batch_click_withdraws_one_merged_delivery(self):
        keys = [self.key, self.queue(B)]
        self.running(A, B)
        self.assert_unread(self.api.handoff_many(keys), *keys)
        self.calls["launcher"].assert_called_once()
        self.assertEqual(self.prompt("live"), "")

    def test_claim_does_not_block_second_click(self):
        self.running()
        self.assertTrue(self.prompt("live"))
        self.assert_unread(self.api.handoff(self.key))
        self.calls["launcher"].assert_called_once()
        self.assertIn(("claimed", None), self.outcomes())

    def test_second_click_during_claim_leaves_the_hook_its_input(self):
        self.running()
        delivery = self.records()[0]["delivery"]
        taking = (Path(session_inbox.claimed_dir(self.store.data)) / delivery).with_suffix(".taking")
        taking.parent.mkdir(parents=True, exist_ok=True)
        os.replace(Path(session_inbox.inbox_dir(self.store.data)) / delivery, taking)
        self.assert_unread(self.api.handoff(self.key))
        self.calls["launcher"].assert_called_once()
        self.assertTrue(taking.is_file())
        self.assertIn(("claimed", None), self.outcomes())

    def test_without_live_session_opens_new(self):
        self.assert_unread(self.api.handoff(self.key))
        self.calls["launcher"].assert_called_once()

    def test_without_hooks_opens_new(self):
        session_inbox.register(self.store.data, self.work, "live")
        (self.work / ".claude/settings.local.json").unlink()
        self.assert_unread(self.api.handoff(self.key))
        self.calls["launcher"].assert_called_once()

    def test_expires_once_and_can_retry(self):
        self.assertIn("看新信", self.running()["message"])
        later = time.time() + 86401
        self.assertTrue(handoff.settle_sessions(self.store, self.config, now=later))
        self.assertFalse(handoff.settle_sessions(self.store, self.config, now=later))
        self.assertEqual(len(self.handoff_notices()), 1)
        self.assertFalse(self.store.read()["outbox"])
        self.running()
        self.assertTrue(self.prompt("next"))

    def test_only_explicit_requests_take_mail(self):
        data = self.store.data
        session_inbox.deliver(data, self.work, "waiting")
        for prompt in ("继续", "新信息", "看新信号", "查新信用卡", "读新信任", "先别看新信", "不要看新信",
                       "don't check new letters", "do not read the new letter", "check new letterbox", None):
            self.assertEqual(self.prompt("quiet", prompt=prompt), "", prompt)
        self.assertTrue(any(row["short"] == "quiet" for row in session_inbox.sessions(data, self.work)))
        for raw in (event()[:-1], event() + b" " * session_inbox.INPUT_MAX, event() + b"\xff"):
            out = io.StringIO()
            session_inbox.run(["handoff-inbox", "--repo", str(self.work)], data,
                              stdin=io.TextIOWrapper(io.BytesIO(raw)), stdout=out)
            self.assertEqual(out.getvalue(), "")
        self.assertFalse(self.store.read()["outbox"])
        self.assertEqual(self.prompt("quiet", prompt="看新信"), "waiting\n")
        for prompt in ("看下新信", "看一下新信", "看看新信", "查一下有没有新信", "有新信吗", "读新来的信", "处理下新信",
                       "check new letters", "any new letters?", "read the new letter", "新しい手紙を見て", "新着の手紙ある？"):
            session_inbox.deliver(data, self.work, "ok")
            self.assertEqual(self.prompt("quiet", prompt=prompt), "ok\n", prompt)

    def test_claim_delivers_the_same_ask_first_sheet_once_and_keeps_the_letter_pending(self):
        before = self.store.read()
        item, = self.store.pending()
        direct, token = handoff.handoff_note(self.store, item, self.repo)
        expected = direct.read_text("utf-8")
        self.running()
        self.assertTrue(self.message(A)["handoff_ready"])
        record, = self.records()
        self.assertEqual(record["outcome"], "queued_for_session")
        self.assertIn("-any-", record["delivery"])
        self.assertTrue(record["delivery"])
        # Not a read, nothing opened: T3 for this outcome too.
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
        tag = record["delivery"].split("-")[-1][:8]
        self.assertEqual(said, i18n.t("handoff_inbox_line", "zh", path=note, id=tag) + "\n")
        self.assertIn("先问用户", said)
        self.assertIn("mark-read", said)
        sheet = note.read_text("utf-8")
        self.assertEqual(sheet, expected)
        command = "mark-read --id " + token
        self.assertLess(sheet.index(i18n.t("mark_read_step", "zh")), sheet.index(command))
        self.assertLess(sheet.index(command), sheet.index("verify-handoff --id "))
        self.assertEqual(self.prompt("this-session"), "")
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        record, = self.records()
        self.assertEqual((record["outcome"], record["claimed_by"]), ("claimed", session_inbox.session_key("this-session")))
        self.assertAlmostEqual(record["claimed_at"], time.time(), delta=60)
        self.assertEqual(os.listdir(session_inbox.claimed_dir(self.store.data)), [])
        self.assertEqual([self.store.item_key(i) for i in self.store.pending()], [self.key])
        self.assertFalse(self.store.read()["outbox"])
        self.assertTrue(self.message(A)["awaiting_read"])
        self.assertTrue(self.message(A)["handoff_ready"])
        self.assertEqual(record["target"], "claude-cli")
        self.assertFalse(handoff.settle_sessions(self.store, self.config))   # nothing more to settle

    def test_a_portable_folder_moved_while_it_waited_the_line_names_where_the_file_is_now(self):
        # Review N1 (round 4): the handoff file goes with the data folder of a portable install folder moved since;
        # the hook, run from where the folder is now, names it there. Not moved: the line as it was written.
        self.running()
        tag = self.records()[0]["delivery"].split("-")[-1][:8]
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
        self.assertEqual(out.getvalue(), i18n.t("handoff_inbox_line", "zh", path=there, id=tag) + "\n")
        self.assertEqual(self.prompt("this-session"), i18n.t("handoff_inbox_line", "zh", path=note, id=tag) + "\n")

class WithdrawTests(_On):
    def test_marking_it_read_takes_it_back_at_once(self):
        self.running()
        self.assertTrue(self.api.client_mark_read(GROUP, A)["ok"])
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

    def test_changed_letter_withdraws_the_old_delivery(self):
        old, = self.store.pending()
        self.store.put(dict(old, analysis_version=scan.SCHEMA_VERSION))
        self.running()
        letter = self.peer.repo / send.INBOX / A
        letter.write_bytes(letter.read_bytes().replace(b"Fruit", b"Fruit, edited"))
        self.peer.run("commit", "-am", "edited")
        self.peer.run("push", "origin", "main")
        self.config.update(max_analyses_per_scan=0, max_change_analyses_per_scan=0)
        with patch("swall.invites.follow_up"):
            self.assertEqual(scan.scan(self.config, self.store, launch=Mock(), gh_runner=Mock(return_value="[]")), [])
        self.assertFalse(self.store.handoff_path(old).exists())
        self.assertEqual(self.prompt("later-session"), "")
        self.assertEqual(self.outcomes(), [("unclaimed", "withdrawn")])
        current = next(i for i in self.store.pending() if i["filename"] == A)
        self.assertNotEqual(self.store.item_key(current), self.key)
        self.assertIn("Fruit, edited", current["raw"])
        self.assertTrue(self.api.handoff(self.store.item_key(current))["ok"])

    def test_reading_one_leaves_the_other_for_the_session(self):
        key = self.queue(B)
        self.running(A, B)
        self.assertTrue(self.api.mark_read_many([self.key])["ok"])
        self.assertEqual(self.outcomes(), [("unclaimed", "withdrawn")])
        self.assertIn(key, handed_keys(self.store.read()))
        note = self.store.handoff_path(next(i for i in self.store.pending() if i["filename"] == B))
        self.assertIn(str(note), self.prompt("later-session"))
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        self.assertEqual(self.outcomes(B)[-1][0], "claimed")
        self.assertEqual(self.handoff_notices(), [])

    def test_ignore_rebuilds_a_batch_without_the_ignored_letter(self):
        self.queue(B)
        third = "20261210-1002-plums.md"
        self.store.put(dict(self.store.pending()[0], filename=third))
        self.running(A, B, third)
        self.assertTrue(self.api.ignore(self.key)["ok"])
        record = self.records(B)[-1]
        self.assertEqual(record["delivery"], self.records(third)[-1]["delivery"])
        note = self.store.handoff_dir(GROUP) / Path(record["note"]).name
        self.assertIn(str(note), self.prompt("later-session"))
        text = note.read_text(encoding="utf-8")
        self.assertEqual(text.count(i18n.t("mark_read_step", "zh")), 1)
        self.assertEqual(text.count("mark-read --id "), 1)
        self.assertNotIn(A, text)
        self.assertIn(B, text)
        self.assertIn(third, text)

    def test_ignore_warns_if_the_remaining_note_is_missing(self):
        self.queue(B)
        self.running(A, B)
        self.store.handoff_path(next(i for i in self.store.pending() if i["filename"] == B)).unlink()
        self.assertTrue(self.api.ignore(self.key)["ok"])
        self.assertEqual(self.prompt("later-session"), "")
        notice, = self.handoff_notices()
        self.assertIn(B, notice["text"])
        self.assertEqual(self.outcomes(B), [("unclaimed", "withdrawn_other")])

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
            self.running()
        self.assertTrue(handoff.settle_sessions(self.store, self.config))
        record, = self.records()
        self.assertEqual((record["outcome"], record["claimed_by"]), ("claimed", session_inbox.session_key("fast-session")))
        self.assertEqual(self.files(session_inbox.claimed_dir), [])
        # One no record ever names goes after a week (sweep).
        session_inbox.deliver(self.store.data, self.work, "[Dot Bridge] x")
        self.assertIn("[Dot Bridge] x", self.prompt("fast-session"))
        handoff.settle_sessions(self.store, self.config)
        self.assertEqual(len(self.files(session_inbox.claimed_dir)), 1)
        handoff.sweep(self.store, now=time.time() + handoff.SESSION_DAYS * 86400 + 60)
        self.assertEqual(self.files(session_inbox.claimed_dir), [])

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


class WindowTests(_On):
    """Review S2 (round 4): the window settles what a session took as soon as it is taken (webui._watch_ui watches
    data/handoff/claimed and data/sessions) and draws the card again at once, not after the next scan; while those
    stay as they are it does not look again."""

    def test_the_window_settles_the_claim_immediately(self):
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
        with patch.object(sys, "platform", "linux"), patch.object(handoff, "settle_sessions", settle), \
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
            self.assertEqual([h["command"] for g in merged["hooks"]["UserPromptSubmit"] for h in g["hooks"]],
                             ["echo mine", installer.hook_command(root, work, "handoff-inbox")])
            self.assertEqual([h["command"] for h in merged["hooks"]["SessionEnd"][0]["hooks"]],
                             [installer.hook_command(root, work, "session-end")])
            # Positive control: taking back only the session report's event, as before, leaves the others running.
            with patch.object(installer, "HOOK_EVENTS", installer.HOOK_EVENTS[:1]):
                partial, _ = installer.strip_settings(merged, installer._hook_commands(root, work), False)
            self.assertEqual(sorted(partial["hooks"]), ["SessionEnd", "UserPromptSubmit"])
            with redirect():
                installer.unmerge_all(root, False)
            self.assertEqual(json.loads(settings.read_text("utf-8")),
                             {"hooks": {"UserPromptSubmit": [{"hooks": [mine]}]}})


class FolderWithdrawTests(HookFixture):
    """B5b: what waits for a running session in a working folder is taken back at once once the folder no longer
    takes handoffs in: unlinked, changed, the reminder or the hooks for running sessions turned off, the group left or
    removed, Dot Bridge uninstalled. No session there takes it after that (not even with the hooks back); the card
    says so (withdrawn_folder), and no notice comes a day later. Linking the folder again as it is leaves it waiting."""

    def setUp(self):
        super().setUp()
        self.enterContext(patch("swall.groupadmin.ROOT", self.folder / "install"))
        self.push = False   # leaving only removes the group from this device
        self.add()
        self.wd = self.work.repo.resolve()
        self.app = self.api()
        self.assertTrue(self.app.client_link_workdir(KEY, str(self.wd), True, None, True)["running_hooks"])
        self.key = self.store.key(KEY, LETTER, "f" * 40)
        self.name = handoff.queue_for_session(self.store, self.wd, self.store.data / "handoff" / "note.md")
        handoff.add_records(self.store, [(self.key, dict(outcome="queued_for_session", at=time.time(),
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
        # Installing over the kept files later: nothing waits there any more.
        hooks.sync(self.root, read_json(self.config))
        self.assertEqual(self.prompt(), "")


def redirect():
    from contextlib import redirect_stdout
    return redirect_stdout(io.StringIO())


if __name__ == "__main__":
    unittest.main()
