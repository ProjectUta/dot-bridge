import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import Mock, patch

from swall import ghauth, i18n, identity, runtime, setupapi, toolrun
from swall.state import _alive


def status(**updates):
    account = dict(active=True, login="sample-account", state="success", tokenSource="keyring")
    account.update(updates)
    return json.dumps({"hosts": {"github.com": [account]}}).encode()


class LoginTests(unittest.TestCase):
    def test_status_parses_json_even_on_zero_exit_for_auth_failure(self):
        self.assertEqual(ghauth.parse_status(status()), "sample-account")
        for raw in [b"", b"{}", b'{"hosts":{}}', status(state="error"), status(active=False),
                    status(login=""), status(active="true"), status(login="ghp_sampletoken")]:
            with self.subTest(raw=raw):
                self.assertIsNone(ghauth.parse_status(raw))
        tools = Mock()
        tools.run.return_value = subprocess.CompletedProcess([], 0, status(state="error"), b"")
        with patch.object(ghauth, "plaintext", return_value=False):
            self.assertFalse(ghauth.status(tools)["logged_in"])
        self.assertEqual(tools.run.call_args.args, ("gh", ["auth", "status", "--active",
                                                          "--hostname", "github.com", "--json", "hosts"]))

    def test_json_plaintext_source_cannot_pass_as_secure_storage(self):
        tools = Mock()
        raw = status(tokenSource="hosts.yml")
        tools.run.return_value = subprocess.CompletedProcess([], 0, raw, b"")
        with patch.object(ghauth, "plaintext", return_value=False):
            self.assertTrue(ghauth.status(tools)["plaintext"])

    def test_hosts_file_and_shared_plaintext_warning(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_CONFIG_HOME=tmp, GH_CONFIG_DIR="ignored"):
            hosts = Path(tmp) / "gh/hosts.yml"
            hosts.parent.mkdir()
            self.assertFalse(ghauth.plaintext())
            hosts.write_bytes(b"github.com:\n    user: sample\n")
            self.assertFalse(ghauth.plaintext())
            hosts.write_bytes(b"github.com:\n    users:\n        sample-account:\n            oauth_token: ghp_dummy\n")
            self.assertTrue(ghauth.plaintext())
            tools = Mock()
            tools.run.return_value = subprocess.CompletedProcess([], 0, status(), b"")
            result = ghauth.login(tools, Mock())
            self.assertIn("hosts.yml", result["error"])
            self.assertNotIn("dummy", str(result))
            tools.login.assert_not_called()

    def test_only_device_fields_surface_and_status_is_rechecked(self):
        browser_patch = patch.object(ghauth.webbrowser, "open")
        browser = browser_patch.start()
        self.addCleanup(browser_patch.stop)
        with TemporaryDirectory() as tmp, patch.object(ghauth, "plaintext", return_value=False):
            tools = Mock(root=Path(tmp))
            tools.run.side_effect = [subprocess.CompletedProcess([], 1, b"", b"not logged in"),
                                     subprocess.CompletedProcess([], 0, status(), b"")]
            child = Mock(stdout=io.BytesIO(b"token: ghp_dummy\n! First copy your one-time code: ABCD-1234\n"
                                           b"Bearer github_pat_fake https://example.invalid/path\n"))
            tools.login.return_value = unittest.mock.MagicMock()
            tools.login.return_value.__enter__.return_value = child
            report = Mock()
            result = ghauth.login(tools, report)
            self.assertEqual(result["login"], "sample-account")
            self.assertEqual(tools.run.call_count, 2)
            wait_until(lambda: browser.called, "the browser was not opened")   # in a thread of its own
            browser.assert_called_once_with("https://github.com/login/device")
            report.assert_any_call(phase="device", code="ABCD-1234", url="https://github.com/login/device")
            self.assertIsNone(report.call_args.kwargs["code"])
            self.assertNotRegex(str([report.call_args_list, result]), r"dummy|fake|example.invalid")
            self.assertIsNone(ghauth.device_code(b"one-time code: ghp_1234-ABCD"))
            # gh 2.106+ prints the code in parentheses and copies it to the clipboard.
            self.assertEqual(ghauth.device_code(b"! One-time code (WXYZ-9876) copied to clipboard\n"), "WXYZ-9876")
            self.assertIsNone(ghauth.device_code(b"! One-time code (ghp_1234-ABCD) copied to clipboard\n"))
            self.assertIsNone(ghauth.device_code(b"one-time code ABCD-1234"))

    def test_login_timeouts_release_job_and_clear_one_time_code(self):
        api = setupapi.SetupApi()
        api._config = {}
        code_line = b"! One-time code (ABCD-1234) copied to clipboard\n"
        with TemporaryDirectory() as tmp, patch.object(runtime, "detect", return_value={"available": True}), \
                patch.object(toolrun.Tools, "run", return_value=subprocess.CompletedProcess([], 1, b"", b"not logged in")), \
                patch.object(ghauth, "plaintext", return_value=False), patch.object(ghauth.webbrowser, "open") as browser:
            api._group_config_path = lambda: Path(tmp) / "config.json"
            # Retry in the same wizard. Repeated output must not renew the authorization deadline.
            for lines, deadlines, message in [([], [60], "验证码超时"), ([code_line] * 2, [60, 90], "授权超时")]:
                timers = [Mock() for _ in deadlines]
                with self.subTest(message=message), patch.object(ghauth, "Timer", side_effect=timers) as timer, \
                        patch.object(toolrun.Tools, "login") as login:
                    child = login.return_value.__enter__.return_value
                    child.poll.side_effect = [None, 1]

                    def read(size):
                        if lines:
                            return lines.pop()
                        timer.call_args.args[1]()  # Fire while readline is waiting.
                        return b""

                    child.stdout.readline.side_effect = read
                    job = api.client_setup_gh_login(True)["job"]
                    result = wait_for_job(lambda: api.client_setup_gh_poll(job))
                    self.assertFalse(result["ok"])
                    self.assertIn(message, result["error"])
                    for lang in ("en", "ja"):
                        self.assertNotEqual(i18n.diagnostic(result["error"], lang), result["error"])
                    self.assertIsNone(result["code"])
                    self.assertIsNone(result["url"])
                    self.assertNotIn("ABCD", str(result))
                    self.assertEqual([call.args[0] for call in timer.call_args_list], deadlines)
                    for deadline in timers:
                        deadline.cancel.assert_called_once()
                        deadline.join.assert_called_once()
                    child.kill.assert_called_once()
                    child.wait.assert_called_once()
                    self.assertFalse(list((Path(tmp) / "data").iterdir()))
            wait_until(lambda: browser.called, "the browser was not opened")
            browser.assert_called_once_with(ghauth.DEVICE_URL)

    def test_offline_and_unrelated_credentials(self):
        tools = Mock()
        with TemporaryDirectory() as folder, patch.dict(os.environ, XDG_CONFIG_HOME=folder):
            hosts = Path(folder) / "gh/hosts.yml"
            hosts.parent.mkdir()
            hosts.write_bytes(b"other.example:\n  oauth_token: dummy\ngithub.com:\n  users:\n    other:\n      oauth_token: dummy\n")
            tools.run.return_value = subprocess.CompletedProcess([], 0, status(), b"")
            self.assertFalse(ghauth.status(tools)["plaintext"])
            tools.run.return_value = subprocess.CompletedProcess([], 0, status(tokenSource="unknown"), b"")
            self.assertIsNone(ghauth.status(tools)["plaintext"])
            hosts.unlink()
            for code, raw, err, offline in [(1, b"", b"timeout", True),
                                             (0, status(state="error", error="connection refused"), b"", True),
                                             (0, b'{"hosts":{}}', b"", False),
                                             (1, b"", b"You are not logged in", False)]:
                tools.run.return_value = subprocess.CompletedProcess([], code, raw, err)
                self.assertIs(ghauth.status(tools)["offline"], offline)
                if offline:
                    self.assertFalse(ghauth.login(tools, Mock())["logged_in"])
                    tools.login.assert_not_called()

    def test_worker_does_not_leak_subprocess_errors(self):
        job = setupapi.Job("login")
        def fail(task):
            task.report(code="ABCD-1234")
            raise RuntimeError("gho_secret")
        job.start(fail)
        result = wait_for_job(job.poll)
        self.assertFalse(result["ok"])
        self.assertNotRegex(str(result), "secret|ABCD")


# Stands in for gh: signed in when "account" exists. A login prints a code and waits for "authorized", as gh
# waits for the browser; with "lingers" it then stays, as gh does between saving the login and ending.
FAKE_GH = r"""
import json, os, sys, time
from pathlib import Path
here = Path(__file__).parent
if sys.argv[1:3] == ["auth", "status"]:
    if not (here / "account").exists():
        sys.exit("You are not logged into any GitHub hosts")
    print(json.dumps({"hosts": {"github.com": [
        {"active": True, "login": "sample-account", "state": "success", "tokenSource": "keyring"}]}}))
else:
    with (here / "pids").open("a") as pids:
        print(os.getpid(), file=pids)
    print("! First copy your one-time code: ABCD-1234", flush=True)
    while not (here / "authorized").exists():
        time.sleep(0.01)
    (here / "account").touch()
    while (here / "lingers").exists():
        time.sleep(0.01)
"""


def fake_gh(folder):
    """The path of a launcher that runs FAKE_GH as a second process, as a package manager's gh may do."""
    folder.mkdir()
    (folder / "gh.py").write_text(FAKE_GH, "utf-8")
    if os.name == "nt":
        launcher = folder / "gh.bat"
        launcher.write_text(f'@"{sys.executable}" -I "%~dp0gh.py" %*\n', "mbcs")
    else:
        launcher = folder / "gh"
        launcher.write_text(f'#!/bin/sh\n"{sys.executable}" -I "{folder / "gh.py"}" "$@"\nexit $?\n', "utf-8")
        launcher.chmod(0o755)
    return launcher


BUSY = 60   # seconds: the fake gh alone took more than ten to start on a computer at its limit


def wait_until(condition, message):
    end = time.monotonic() + BUSY
    while True:
        if condition():
            return
        if time.monotonic() > end:
            raise AssertionError(message)
        time.sleep(.01)


class CancelSignInTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.gh = fake_gh(self.root / "gh")
        self.api = setupapi.SetupApi()
        self.api._config = {}
        self.api._group_config_path = lambda: self.root / "config.json"
        self.started = []
        login = toolrun.Tools.login

        def watched(tools, cwd):
            self.started.append(login(tools, cwd))
            return self.started[-1]

        for target, name, value in (
                (toolrun.Tools, "path", lambda tools, name: str(self.gh)),
                (toolrun.Tools, "login", watched),
                (runtime, "detect", Mock(return_value={"available": True})),
                (ghauth, "plaintext", Mock(return_value=False)),
                (identity, "ensure", Mock(return_value={"source": "github"}))):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        browser = patch.object(ghauth.webbrowser, "open")
        self.browser = browser.start()
        self.addCleanup(browser.stop)
        self.addCleanup(self.finish)

    def finish(self):
        self.api.client_setup_gh_cancel()
        if self.api._setup_job:
            wait_for_job(self.api._setup_job.poll)   # its last look at the account uses the folder too

    def sign_in(self):
        """Starts a sign-in and returns its poll once gh waits for the browser."""
        job = self.api.client_setup_gh_login(True)["job"]

        def poll():
            return self.api.client_setup_gh_poll(job)

        wait_until(lambda: poll()["phase"] == "device", "no device code")
        self.assertEqual(poll()["code"], "ABCD-1234")
        return poll

    def gone(self):
        """No process of any sign-in is left, neither the launcher nor what it started, and no folder."""
        pids = [int(line) for line in (self.root / "gh/pids").read_text().split()]
        self.assertEqual(len(pids), len(self.started))
        self.assertTrue(all(child.returncode is not None for child in self.started))
        wait_until(lambda: not any(map(_alive, pids)), "a gh process is left")
        self.assertEqual([path.name for path in (self.root / "data").iterdir()], ["git-home"])

    def test_cancel_ends_only_its_own_gh_and_a_new_sign_in_can_start(self):
        other = fake_gh(self.root / "other")
        bystander = toolrun._Tree([str(other), "auth", "login"], stdout=subprocess.PIPE)
        with bystander:
            try:
                bystander.stdout.readline()
                poll = self.sign_in()
                asked = time.monotonic()
                with patch.object(ghauth, "STOP_TIMEOUT", BUSY):
                    self.assertEqual(self.api.client_setup_gh_cancel(), {"ok": True, "running": True})
                self.assertLess(time.monotonic() - asked, BUSY)   # did not wait in vain
                self.assertIsNone(poll()["code"])
                self.assertIsNone(poll()["url"])
                self.gone()
                result = wait_for_job(poll)
                self.assertEqual((result["ok"], result["phase"]), (False, "cancelled"))
                self.assertNotIn("error", result)
                self.assertNotIn("ABCD", str(result))
                self.assertIsNone(bystander.poll())
                self.assertTrue(_alive(int((self.root / "other/pids").read_text())))
            finally:
                bystander.kill()
        # Nothing to cancel is not an error, however often it is asked.
        for _ in range(2):
            self.assertEqual(self.api.client_setup_gh_cancel(), {"ok": True, "running": False})
        poll = self.sign_in()
        (self.root / "gh/authorized").touch()
        result = wait_for_job(poll)
        self.assertEqual((result["ok"], result["phase"], result["github"]["login"]), (True, "done", "sample-account"))
        self.gone()
        self.assertEqual(self.api.client_setup_gh_cancel(), {"ok": True, "running": False})
        self.assertEqual(poll(), result)
        self.assertEqual(len(self.started), 2)

    @unittest.skipUnless(os.name == "nt", "Windows job objects")
    def test_a_launcher_starts_nothing_before_it_can_be_ended_with_it(self):
        hold = toolrun._own_job

        def late(process):
            time.sleep(1)   # longer than the launcher needs to start the second process
            return hold(process)

        with patch.object(toolrun, "_own_job", late):
            poll = self.sign_in()
        self.api.client_setup_gh_cancel()
        self.gone()
        self.assertEqual(wait_for_job(poll)["phase"], "cancelled")

    @unittest.skipUnless(os.name == "nt", "Windows job objects")
    def test_a_sign_in_that_cannot_be_started_leaves_no_process(self):
        launched, resume = [], toolrun._resume

        def refuse(child):
            if "login" not in child.args:   # the sign-in only, not the status asked before it
                return resume(child)
            launched.append(child.pid)
            raise OSError("NtResumeProcess")

        with patch.object(toolrun, "_resume", refuse):
            job = self.api.client_setup_gh_login(True)["job"]
            result = wait_for_job(lambda: self.api.client_setup_gh_poll(job))
        self.assertEqual((result["ok"], result["phase"]), (False, "failed"))
        self.assertEqual([_alive(pid) for pid in launched], [False])
        self.assertEqual([path.name for path in (self.root / "data").iterdir()], ["git-home"])

    def test_cancel_just_after_the_browser_authorized_leaves_the_account_signed_in(self):
        (self.root / "gh/lingers").touch()
        poll = self.sign_in()
        (self.root / "gh/authorized").touch()
        wait_until((self.root / "gh/account").exists, "gh did not save the login")
        self.assertTrue(self.api.client_setup_gh_cancel()["running"])
        self.gone()
        result = wait_for_job(poll)
        self.assertEqual((result["ok"], result["phase"], result["github"]["login"]), (True, "done", "sample-account"))
        identity.ensure.assert_called_once_with(unittest.mock.ANY, "sample-account")

    def test_cancel_returns_once_nothing_of_the_sign_in_is_left(self):
        self.sign_in()
        self.api.client_setup_gh_cancel()
        self.assertEqual([child.returncode is None for child in self.started], [False])
        self.assertEqual([path.name for path in (self.root / "data").iterdir()], ["git-home"])

    def test_a_browser_that_is_slow_to_open_holds_nothing_up(self):
        opening, opened = Event(), Event()
        self.addCleanup(opened.set)
        self.browser.side_effect = lambda url: (opening.set(), opened.wait(5 * BUSY))
        for closing in (False, True):
            with self.subTest(closing=closing):
                opening.clear()
                poll = self.sign_in()
                self.assertTrue(opening.wait(BUSY))
                asked = time.monotonic()
                if closing:   # nobody is left to see how it ended, so the account is not looked up again
                    with patch.object(ghauth, "status") as look_up:
                        self.assertTrue(self.api._stop_sign_in(closing=True))
                        self.assertEqual(wait_for_job(poll)["phase"], "cancelled")
                        look_up.assert_not_called()
                else:         # a new sign-in can start at once
                    with patch.object(ghauth, "STOP_TIMEOUT", BUSY):
                        self.api.client_setup_gh_cancel()
                    self.assertEqual(wait_for_job(poll)["phase"], "cancelled")
                self.assertLess(time.monotonic() - asked, BUSY)
                self.assertFalse(opened.is_set())
                self.gone()

    @unittest.skipUnless(os.name == "nt", "Windows job objects")
    def test_cancel_waits_until_everything_gh_started_has_ended(self):
        running, answers = toolrun._job_running, []

        def slow(kernel, job):
            answers.append(running(kernel, job) or len(answers) < 2)
            return answers[-1]

        with patch.object(toolrun, "_job_running", slow):
            self.sign_in()
            self.api.client_setup_gh_cancel()
        self.assertEqual(answers[:2], [True, True])
        self.assertFalse(answers[-1])

    def test_cancel_before_gh_runs_keeps_it_from_starting(self):
        checking, go_on = Event(), Event()
        signed_out = dict(logged_in=False, login=None, plaintext=False, offline=False)

        def check(tools):
            checking.set()
            go_on.wait(BUSY)
            return signed_out

        with patch.object(ghauth, "status", side_effect=check):
            job = self.api.client_setup_gh_login(True)["job"]
            self.assertTrue(checking.wait(BUSY))
            self.assertEqual(self.api.client_setup_gh_cancel(), {"ok": True, "running": True})
            go_on.set()
            result = wait_for_job(lambda: self.api.client_setup_gh_poll(job))
        self.assertEqual((result["ok"], result["phase"]), (False, "cancelled"))
        self.assertEqual(self.started, [])
        self.browser.assert_not_called()

    def test_cancel_while_gh_starts_stops_it(self):
        starting, go_on = Event(), Event()
        login = toolrun.Tools.login

        def slow(tools, cwd):
            starting.set()
            go_on.wait(BUSY)
            return login(tools, cwd)

        with patch.object(toolrun.Tools, "login", slow), patch.object(ghauth, "STOP_TIMEOUT", .05):
            job = self.api.client_setup_gh_login(True)["job"]
            self.assertTrue(starting.wait(BUSY))
            self.api.client_setup_gh_cancel()
            go_on.set()
            result = wait_for_job(lambda: self.api.client_setup_gh_poll(job))
        self.assertEqual(result["phase"], "cancelled")
        self.assertEqual([child.poll() is None for child in self.started], [False])
        self.browser.assert_not_called()

    def test_cancel_as_the_code_arrives_or_time_runs_out_is_a_cancel(self):
        for expired in (False, True):
            sign_in, timers = ghauth.SignIn(), []

            def timer(seconds, expire):
                timers.append(expire)
                return Mock()

            def report(**values):
                if values["phase"] == "device":
                    if expired:
                        timers[-1]()
                    sign_in.cancel()

            with self.subTest(expired=expired), patch.object(ghauth, "STOP_TIMEOUT", .05), \
                    patch.object(ghauth, "Timer", side_effect=timer):
                with self.assertRaises(runtime.Cancelled):
                    ghauth.login(toolrun.Tools({}, root=self.root), report, sign_in)
                self.gone()
                self.browser.assert_not_called()

    def test_after_cancel_an_account_that_cannot_be_checked_is_reported(self):
        poll = self.sign_in()
        unknown = dict(logged_in=False, login=None, plaintext=False, offline=True,
                       error="无法验证 GitHub 登录，请检查网络后重新检测")
        with patch.object(ghauth, "status", return_value=unknown):
            self.api.client_setup_gh_cancel()
            result = wait_for_job(poll)
        self.assertEqual((result["ok"], result["error"], result["github"]), (False, unknown["error"], unknown))

    def test_code_read_during_cancel_is_not_shown(self):
        job = setupapi.Job("login")
        job.report(phase="device", code="ABCD-1234", url=ghauth.DEVICE_URL)
        job.stop_sign_in()
        self.assertEqual((job.poll()["code"], job.poll()["url"]), (None, None))
        job.report(phase="device", code="WXYZ-9876", url=ghauth.DEVICE_URL)
        self.assertEqual((job.poll()["code"], job.poll()["url"]), (None, None))

    @unittest.skipUnless(os.name == "nt", "only Windows ends the processes of a process that was killed")
    def test_sign_in_ends_with_the_process_that_started_it(self):
        owner = ("import sys, time\n"
                 "sys.path.insert(0, sys.argv[1])\n"
                 "from swall import toolrun\n"
                 "child = toolrun._Tree(sys.argv[2:], stdout=-1)\n"
                 "child.stdout.readline()\n"
                 "print('waiting', flush=True)\n"
                 "time.sleep(60)\n")
        with subprocess.Popen([sys.executable, "-I", "-B", "-c", owner, str(toolrun.ROOT), str(self.gh), "auth", "login"],
                              stdout=subprocess.PIPE, creationflags=toolrun.NO_WINDOW) as wizard:
            self.assertEqual(wizard.stdout.readline().strip(), b"waiting")
            pid = int((self.root / "gh/pids").read_text())
            self.assertTrue(_alive(pid))
            wizard.kill()
            wait_until(lambda: not _alive(pid), "gh outlived the wizard")


def wait_for_job(poll):
    end = time.monotonic() + BUSY
    while time.monotonic() < end:
        state = poll()
        if state.get("done"):
            return state
        time.sleep(.01)
    raise AssertionError("job did not finish")


class SetupTests(unittest.TestCase):
    def test_settings_github_states_and_no_shared_logout(self):
        api = setupapi.SetupApi()
        api._config = {}
        api._lang = lambda: "en"
        with (TemporaryDirectory() as tmp, patch.object(toolrun.Tools, "path") as path,
              patch.object(toolrun.Tools, "run") as run, patch.object(ghauth, "plaintext", return_value=False),
              patch.object(ghauth.credstore, "_access") as access):
            api._group_config_path = lambda: Path(tmp) / "config.json"
            self.assertFalse(api.client_settings_gh_logout(True)["ok"])
            run.assert_not_called()
            access.assert_not_called()
            for raw, expected, account in [
                (status(), "signed_in", "sample-account"),
                (b'{"hosts":{}}', "signed_out", None),
                (status(state="error", error="The token is invalid."), "invalid", "sample-account"),
                (status(state="error", error="Expired token", login="ghp_dummy"), "invalid", None),
                (status(state="error", error="connection refused"), "offline", None),
            ]:
                run.return_value = subprocess.CompletedProcess([], 0, raw, b"")
                self.assertEqual(api.client_settings_gh_status(),
                                 dict(ok=True, state=expected, login=account, can_logout=False))
                self.assertEqual(run.call_args.args, ("gh", ghauth.STATUS))
                self.assertEqual(run.call_args.kwargs["timeout"], 2)
            run.return_value = subprocess.CompletedProcess([], 0, status(tokenSource="hosts.yml"), b"")
            result = api.client_settings_gh_status()
            self.assertEqual(result["state"], "insecure")
            self.assertIn("hosts.yml", result["detail"])
            path.side_effect = FileNotFoundError
            run.reset_mock()
            self.assertEqual(api.client_settings_gh_status()["state"], "missing")
            run.assert_not_called()

    def test_settings_reauthenticate_starts_device_login_despite_valid_account(self):
        api = setupapi.SetupApi()
        api._config = {}
        with (TemporaryDirectory() as tmp, patch.object(runtime, "detect", return_value={"available": True}),
              patch.object(ghauth, "plaintext", return_value=False), patch.object(identity, "ensure"),
              patch.object(toolrun.Tools, "login") as launch,
              patch.object(toolrun.Tools, "run", return_value=subprocess.CompletedProcess([], 0, status(), b""))):
            api._group_config_path = lambda: Path(tmp) / "config.json"
            job = api.client_setup_gh_login(True)["job"]
            self.assertTrue(wait_for_job(lambda: api.client_setup_gh_poll(job))["ok"])
            launch.assert_not_called()
            child = launch.return_value.__enter__.return_value
            child.stdout = io.BytesIO()
            child.wait.return_value = 0
            api._health_cache = object()
            job = api.client_setup_gh_login(True, True)["job"]
            self.assertTrue(wait_for_job(lambda: api.client_setup_gh_poll(job))["ok"])
            launch.assert_called_once()
            self.assertIsNone(api._health_cache)

    def test_required_checks_are_read_only_and_skip_optional_backends(self):
        with TemporaryDirectory() as tmp, patch.object(runtime, "detect") as detect, \
                patch.object(runtime, "python_status", return_value={"available": True}) as python, \
                patch.object(ghauth, "status") as login, patch.object(identity, "ensure") as initialize, \
                patch.object(setupapi, "cli_status") as cli, patch.object(setupapi.apibackends, "status") as api, \
                patch.object(toolrun.Tools, "run") as run:
            root = Path(tmp).resolve()
            self.assertFalse(setupapi.required_ready(root))
            self.assertFalse((root / "data").exists())
            (root / "data").mkdir()
            (root / "data/gitconfig").touch()
            (root / "config.json").write_text('{"repos": []}', "utf-8")
            valid = b"user.name\nTest\0user.email\nuser@example.org\0"
            for missing in (None, "python", "git", "gh", "login", "identity", "unreadable", "plaintext"):
                with self.subTest(missing=missing):
                    python.return_value = {"available": missing != "python"}
                    detect.side_effect = lambda root, config, name: {"available": name != missing}
                    login.return_value = dict(logged_in=missing != "login", login="sample",
                                              plaintext=missing == "plaintext")
                    run.return_value = Mock(returncode=128 if missing == "unreadable" else 0,
                                            stdout=b"user.name\nTest\0" if missing == "identity" else valid)
                    self.assertEqual(setupapi.required_ready(root), missing is None)
                    self.assertEqual(setupapi.unfinished(root), missing is not None)
            initialize.assert_not_called()
            cli.assert_not_called()
            api.assert_not_called()
            self.assertEqual(list((root / "data").iterdir()), [root / "data/gitconfig"])

    def test_download_page_is_selected_locally_by_product_id(self):
        api = setupapi.SetupApi()
        with patch.object(setupapi.webbrowser, "open", return_value=True) as launch:
            for invalid in ("https://example.invalid", "custom", None, []):
                self.assertFalse(api.client_setup_open_desktop(invalid)["ok"])
            launch.assert_not_called()
            for name, url in setupapi.DESKTOP_DOWNLOADS.items():
                self.assertTrue(api.client_setup_open_desktop(name)["ok"])
                launch.assert_called_with(url)

    def test_what_does_not_answer_is_not_told_of_as_unfinished_and_still_blocks_completion(self):
        late = subprocess.TimeoutExpired("gh", 1)
        answers = {"--version": b"%s version 2.107.0", "--help": b" ".join(f.encode() for flags in runtime.GH_FLAGS.values()
                                                                          for f in flags),
                   "config": b"user.name\nTest\0user.email\nuser@example.org\0"}
        signed_in = b'{"hosts": {"github.com": [{"state": "success", "active": true, "login": "sample", "tokenSource": "keyring"}]}}'
        failed = b'{"hosts": {"github.com": [{"state": "error", "active": true, "login": "sample", "error": "%s"}]}}'
        with TemporaryDirectory() as tmp, patch.object(ghauth, "hosts_file", return_value=Path(tmp) / "hosts.yml"), \
                patch.object(toolrun.Tools, "path", lambda self, name: str(Path(tmp) / name)), \
                patch.object(toolrun.Tools, "run", autospec=True) as run:
            root = Path(tmp).resolve()
            (root / "data").mkdir()
            (root / "data/gitconfig").touch()
            (root / "config.json").write_text('{"repos": []}', "utf-8")
            for wrong, unfinished in ((None, False), ("git --version", False), ("gh --version", False), ("gh --help", False),
                                      ("git config", False), ("gh status", False),
                                      ("no network", False), ("signed out", True), ("bad token", True), ("no name", True),
                                      ("no gh", True), ("old git", True)):
                def answer(tools, name, args, **kwargs):
                    kind = next((k for k in ("--version", "--help", "config") if k in args), "status")
                    if wrong == f"{name} {kind}":
                        raise late
                    if wrong == "no gh" and name == "gh":
                        raise FileNotFoundError(name)
                    out, err = answers.get(kind, signed_in), b""
                    if kind == "--version":
                        out = b"git version 1.0.0" if wrong == "old git" and name == "git" else out % name.encode()
                    elif kind == "config" and wrong == "no name":
                        out = b""
                    elif kind == "status" and wrong in ("no network", "bad token"):
                        out = failed % (b"dial tcp: lookup api.github.com" if wrong == "no network" else b"HTTP 401: Bad credentials")
                    elif kind == "status" and wrong == "signed out":
                        out, err = b"", b"You are not logged into any GitHub hosts."
                    return Mock(returncode=int(bool(err)), stdout=out, stderr=err)
                run.side_effect = answer
                with self.subTest(wrong=wrong):
                    self.assertEqual(setupapi.unfinished(root), unfinished)
                    self.assertEqual(setupapi.required_ready(root), wrong is None)

    def test_status_only_required_tools_and_secure_login_block_completion(self):
        with patch.object(runtime, "detect", return_value={"available": True}), \
                patch.object(runtime, "python_status", return_value={"available": True}), \
                patch.object(ghauth, "status") as login, \
                patch.object(identity, "ensure", return_value={"source": "imported"}) as author, \
                patch.object(setupapi, "cli_status", return_value={"installed": False}), \
                patch.object(setupapi.apibackends, "status", return_value={"configured": False}):
            for active, plain, expected in [(True, False, True), (False, False, False),
                                            (True, True, False), (True, None, False)]:
                login.return_value = dict(logged_in=active, plaintext=plain, login="sample-account")
                result = setupapi.summary(toolrun.ROOT, {})
                self.assertEqual(result["ready"], expected)
                self.assertEqual(result["api"], [])
                self.assertEqual(result["catalog"], setupapi.apibackends.CATALOG)
                self.assertEqual(len(result["cli"]), 3)
            login.return_value = dict(logged_in=True, plaintext=False, login="sample-account")
            author.return_value = identity.MISSING.copy()
            result = setupapi.summary(toolrun.ROOT, {})
            self.assertFalse(result["ready"])
            self.assertEqual(result["identity"]["source"], "missing")
            author.return_value = {"source": "github"}
            self.assertEqual(setupapi.summary(toolrun.ROOT, {})["identity"]["source"], "github")
            author.assert_called_with(unittest.mock.ANY, "sample-account")
            with patch.object(runtime, "detect", return_value={"available": False}):
                self.assertFalse(setupapi.summary(toolrun.ROOT, {})["ready"])

    def test_missing_git_blocks_login(self):
        api = setupapi.SetupApi()
        api._config = {}
        api._group_config_path = lambda: toolrun.ROOT / "config.json"
        with patch.object(runtime, "detect", side_effect=lambda r, c, name: dict(available=name == "gh")), \
                patch.object(ghauth, "login") as login:
            job = api.client_setup_gh_login(True)["job"]
            self.assertFalse(wait_for_job(lambda: api.client_setup_gh_poll(job))["ok"])
            login.assert_not_called()

    def test_cli_requires_verified_login_and_exact_preview(self):
        api = setupapi.SetupApi()
        prefix = ["/trusted tools/node", "/trusted tools/codex.js"]
        with patch.object(setupapi.backends, "command_prefix", return_value=prefix), \
                patch.object(setupapi.shutil, "which", return_value=None), \
                patch.object(subprocess, "run") as run, patch.object(subprocess, "Popen") as launch:
            run.return_value = subprocess.CompletedProcess([], 1, b"not logged in")
            self.assertFalse(setupapi.backend_ready({}, "codex"))
            run.return_value = subprocess.CompletedProcess([], 0, b"tool 2.0.0")
            # Antigravity cannot be asked whether it is signed in: it can be chosen, said so (backends.selectable).
            self.assertTrue(setupapi.backend_ready({}, "agy"))
            self.assertEqual(setupapi.backends.selectable({}, "agy"), (True, "登录状态未知"))
            row = setupapi.cli_status({}, "codex")
            self.assertTrue(row["ready"])
            self.assertIn("npm", row["missing"])
            self.assertIn("/trusted tools/codex.js", row["login_command"])
            self.assertTrue(row["guide"].startswith("https://"))
            run.reset_mock()
            self.assertFalse(api.client_setup_open_cli("codex", "install", True, row["install_command"])["ok"])
            self.assertFalse(api.client_setup_open_cli("codex", "login", True, "codex")["ok"])
            launch.assert_not_called()
            run.assert_not_called()
            if os.name == "nt" or setupapi.sys.platform == "darwin":
                self.assertTrue(api.client_setup_open_cli("codex", "login", True, row["login_command"])["ok"])
                self.assertEqual((launch if os.name == "nt" else run).call_args.args[0][-1], row["login_command"])

    def test_approved_commands_only(self):
        dependencies = patch.object(setupapi, "prerequisites", return_value=[])
        dependencies.start()
        self.addCleanup(dependencies.stop)
        api = setupapi.SetupApi()
        with patch.object(subprocess, "Popen") as launch, patch.object(subprocess, "run") as run:
            for args in [("codex", "install", 1), ("claude", "login", False),
                         ("codex && whoami", "login", True), ("agy", "other", True)]:
                self.assertFalse(api.client_setup_open_cli(*args)["ok"])
            launch.assert_not_called()
            run.assert_not_called()
            if os.name == "nt" or setupapi.sys.platform == "darwin":
                api.client_setup_open_cli("codex", "install", True, setupapi.install_command("codex"))
                call = (launch if os.name == "nt" else run).call_args
                self.assertEqual(call.args[0][-1], "npm i -g @openai/codex")
                if os.name == "nt":
                    self.assertEqual(call.kwargs["creationflags"], subprocess.CREATE_NEW_CONSOLE)
        self.assertFalse(api.client_setup_install("git")["ok"])
        self.assertFalse(api.client_setup_install("python", True)["ok"])
        self.assertFalse(api.client_setup_gh_login()["ok"])

    def test_login_job_initializes_commit_identity(self):
        api = setupapi.SetupApi()
        api._config = {}
        api._group_config_path = lambda: toolrun.ROOT / "config.json"
        account = dict(logged_in=True, login="sample-account", plaintext=False)
        detection = patch.object(runtime, "detect", return_value={"available": True})
        detection.start()
        self.addCleanup(detection.stop)
        with patch.object(ghauth, "login", return_value=account), \
                patch.object(identity, "ensure", return_value=dict(source="github")) as ensure:
            job = api.client_setup_gh_login(True)["job"]
            result = wait_for_job(lambda: api.client_setup_gh_poll(job))
            ensure.assert_called_once_with(unittest.mock.ANY, "sample-account")
            self.assertEqual(result["identity"]["source"], "github")

    def test_install_poll_and_cancel(self):
        api = setupapi.SetupApi()
        api._config = {}
        api._group_config_path = lambda: toolrun.ROOT / "config.json"
        def install(root, tool, *, report, cancelled, guard):
            report(phase="download", received=12)
            for _ in range(200):
                if cancelled():
                    raise runtime.Cancelled()
                time.sleep(.01)
            raise AssertionError()
        with patch.object(runtime, "install", install):
            key = api.client_setup_install("git", True)["job"]
            self.assertFalse(api.client_setup_gh_login(True)["ok"])
            self.assertFalse(api.client_setup_gh_poll(key)["ok"])
            api.client_setup_install_poll(key, True)
            state = wait_for_job(lambda: api.client_setup_install_poll(key))
            self.assertEqual(state["phase"], "cancelled")
            self.assertEqual(state["received"], 12)

    def test_cli_probe_does_not_inherit_git_context(self):
        with patch.object(setupapi.backends, "option", return_value=dict(label="Codex", available=True)), \
                patch.object(setupapi.backends, "command_prefix", return_value=["test-command"]), \
                patch.dict(os.environ, GIT_CONFIG_GLOBAL="bad", GH_TOKEN="bad"), \
                patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"tool 1.2.3")) as run:
            row = setupapi.cli_status({}, "codex")
            self.assertEqual(row["version"], "1.2.3")
            for call in run.call_args_list:
                self.assertFalse({"GH_TOKEN", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM"} & call.kwargs["env"].keys())
