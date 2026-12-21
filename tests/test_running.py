"""Whether Dot Bridge is running (swall/running.py): the tray's lock says so, its last record says why it is not.

Closed by the user it checks, sends and shows nothing; gone without being told to, the next scheduled scan starts it
again. The scans here are the scheduled ones unless it says otherwise."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from types import SimpleNamespace
import unittest
from unittest.mock import ANY, Mock, call, patch

import main
from swall import desktop, health, running, verdict
from swall.state import Store, write_json
from swall.tray import core
from tests.fakeclock import FakeClock
from tests.helpers import proc
from tests.helpers.scenarios import healthy


SIGN_IN = running.sign_in


class RunningCase(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "data"
        self.clock = FakeClock()
        for target, name, value in ((health, "now", self.clock), (running, "sign_in", lambda: 1)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        write_json(self.data / "health.json", healthy(self.clock()))
        self.launch = self.enterContext(patch.object(desktop, "launch"))

    def settings(self, **values):
        write_json(self.data / "settings.json", {"language": "zh", **values})

    @contextlib.contextmanager
    def tray(self):
        """A tray process: it holds the lock until it is gone, however it goes."""
        with health.hold(self.data / health.TRAY_LOCK) as self.lock:
            yield core.Tray(self.data, 12345)

    def open_and(self, how):
        """Dot Bridge was opened and went: "crash", or a reason the tray writes down."""
        with self.tray() as tray:
            if how != "crash":
                tray.leave(how)

    def kind(self):
        return running.look(self.data).kind

    def line(self):
        now = self.clock()
        return verdict.report_lines(self.data, now)[0]

    def scan(self, **env):
        """A scheduled scan. Gives what it ran."""
        ran = Mock(return_value=0)
        with patch.object(main, "main", ran), patch.dict(os.environ, {desktop.UNASKED_SCAN: "1", **env}), \
                patch.object(health, "begin", wraps=health.begin) as begin, \
                patch.object(health, "_arm"), patch.object(health, "_disarm"), patch.object(health, "_install_sigterm"):
            self.assertEqual(main.entry(["scan"], data=self.data), 0)
            self.assertNotIn(desktop.UNASKED_SCAN, os.environ)   # what the scan starts is not a scheduled scan
        self.assertEqual(begin.call_count, ran.call_count)
        return ran.call_count

    def events(self, name="托盘重新启动"):
        return [record for path in sorted((self.data / "logs").glob("*.log"))
                for record in map(json.loads, path.read_text("utf-8").splitlines()) if record["event"] == name]


class LookTests(RunningCase):
    @patch.object(sys, "platform", "darwin")
    def test_the_lock_says_that_it_runs_and_the_record_why_it_does_not(self):
        self.assertEqual(running.look(self.data), running.State(running.CLOSED))     # never opened
        with self.tray():
            self.assertEqual(self.kind(), running.RUNNING)
        for how, kind in (("crash", running.CRASHED), ("quit", running.QUIT), ("session", running.CLOSED),
                          ("update", running.UPDATING), ("error", running.CRASHED)):
            with self.subTest(how=how):
                self.open_and(how)
                at = self.clock.wall
                self.clock.advance(60)
                self.assertEqual(running.look(self.data)[:3], (kind, at, 60))
                with self.tray():                                                    # opened again
                    self.assertEqual(self.kind(), running.RUNNING)

    def test_a_lock_that_cannot_be_asked_does_not_stop_the_scans(self):
        for how, kind in (("crash", running.RUNNING), ("quit", running.QUIT)):       # but quit is quit
            self.open_and(how)
            with patch.object(health, "lock_held", return_value=None):
                self.assertEqual(self.kind(), kind)

    @patch.object(sys, "platform", "darwin")
    def test_after_the_next_sign_in_it_has_simply_not_been_opened(self):
        for how in ("crash", "quit", "update", "session"):
            for reboot in (True, False):
                with self.subTest(how=how, reboot=reboot):
                    self.clock.advance(600)
                    self.open_and(how)
                    if reboot:
                        self.clock.reboot()
                    with patch.object(running, "sign_in", lambda: 1 if reboot else 2):
                        self.assertEqual(running.look(self.data), running.State(running.CLOSED, ANY))

    @patch.object(sys, "platform", "darwin")
    def test_setting_the_clock_is_no_sign_in(self):
        # Nor is the drift of weeks: Dot Bridge must not open by itself after the user has quit it.
        self.settings(tray_enabled=True)
        for how, kind, starts in (("quit", running.QUIT, 0), ("update", running.UPDATING, 0), ("crash", running.CRASHED, 1)):
            for seconds in (-86400, -180, 180, 86400):
                with self.subTest(how=how, seconds=seconds):
                    self.clock.advance(600)
                    self.open_and(how)
                    self.clock.advance(60)
                    self.clock.shift_wall(seconds)
                    self.assertEqual(self.kind(), kind)
                    self.launch.reset_mock()
                    self.assertEqual(self.scan(), 0)
                    self.assertEqual(self.launch.call_count, starts)
                    with patch.object(running, "sign_in", lambda: None):     # unless the system cannot tell them apart
                        self.assertEqual(self.kind(), running.CLOSED)
        self.open_and("quit")
        self.clock.reboot(awake=self.clock.awake + 60)                       # up for longer than the last time
        with patch.object(running, "sign_in", lambda: 2):
            self.assertEqual(self.kind(), running.CLOSED)

    @patch.object(sys, "platform", "darwin")
    def test_an_update_that_never_ends_counts_as_a_crash(self):
        self.open_and("update")
        self.clock.advance(running.UPDATE_TIME - 1)
        self.assertEqual(self.kind(), running.UPDATING)
        self.clock.advance(1)
        self.assertEqual(self.kind(), running.CRASHED)

    @patch.object(sys, "platform", "darwin")
    def test_records_of_earlier_versions(self):
        last = self.clock()
        for record, kind in (({"session": "s", "last_check": last}, running.CLOSED),                 # quit in its menu
                             ({"session": "s", "last_check": last, "port": 1}, running.CRASHED)):
            write_json(self.data / "tray.json", record)
            with patch.object(running, "sign_in", lambda: None):                                      # macOS
                self.assertEqual(self.kind(), kind)
            self.assertEqual(self.kind(), running.CLOSED)                                             # Windows
        for broken in ("{", "[]", '{"last_check": 5, "starts": 7, "port": 1}'):
            (self.data / "tray.json").write_text(broken, encoding="utf-8")
            self.assertEqual(running.look(self.data), running.State(running.CLOSED))

    @unittest.skipUnless(sys.platform == "win32", "Windows sessions")
    def test_windows_says_which_sign_in_this_is(self):
        found = set()
        for number in range(2):                                              # the same in every process
            out = self.data.parent / f"session{number}.out"
            code = proc.run_bounded([*proc.PYTHON, "-c", "import sys; sys.path.insert(0, sys.argv[1])\n"
                                     "from swall import running; print(running.sign_in())", desktop.ROOT], 20, out)
            self.assertEqual(code, 0)
            found.add(out.read_text("utf-8").strip())
        self.assertEqual(len(found), 1)
        self.assertRegex(found.pop(), r"^[0-9]+:[0-9]{17,19}$")               # session and time (FILETIME)

    def test_a_mac_says_which_start_of_the_computer_this_is(self):
        def sysctl(name, value, size, new, new_size):
            self.assertEqual((name, new, new_size.value), (b"kern.bootsessionuuid", None, 0))
            value.value = said
            return failed

        library = SimpleNamespace(sysctlbyname=sysctl)
        for said, failed, expected in ((b"0A1B-2C", 0, "0A1B-2C"), (b"", 0, None), (b"", -1, None)):
            with patch.object(sys, "platform", "darwin"), patch("ctypes.CDLL", return_value=library):
                self.assertEqual(SIGN_IN(), expected)
        with patch.object(sys, "platform", "darwin"), patch("ctypes.CDLL", side_effect=OSError):
            self.assertIsNone(SIGN_IN())
        with patch.object(sys, "platform", "linux"):
            self.assertIsNone(SIGN_IN())

    def test_the_windows_ask_the_tray_to_go_and_it_counts_as_gone_from_then_on(self):
        with self.tray() as tray, patch.object(health, "ring") as ring:
            desktop.quit_tray(self.data)
            ring.assert_called_once_with(self.data)
            self.assertEqual(self.kind(), running.QUIT)          # a scan that starts in this second does nothing
            self.assertEqual(self.scan(), 0)
            self.assertFalse(tray.exit_asked)
            tray.refresh()                                       # its doorbell
            self.assertTrue(tray.exit_asked)
            tray.refresh()
            self.assertTrue(tray.exit_asked)
            tray.leave()
            self.assertFalse((self.data / running.ASKED).exists())
        self.assertEqual(self.kind(), running.QUIT)
        with self.tray() as tray:                                # the request was for that one only
            write_json(self.data / running.ASKED, {"session": "another"})
            tray.refresh()
            self.assertFalse(tray.exit_asked)
            self.assertEqual(self.kind(), running.RUNNING)

    def test_quitting_in_windows_whose_tray_has_crashed_does_not_bring_it_back(self):
        self.open_and("crash")
        self.assertEqual(self.kind(), running.CRASHED)
        desktop.quit_tray(self.data)
        self.assertEqual(self.kind(), running.QUIT)

    def test_why_the_tray_goes(self):
        for update, asked, error, left in ((False, False, None, "error"), (True, False, None, "update"),
                                           (True, True, None, "quit"), (False, True, "broken", "quit"),
                                           (False, False, "broken", "error"), (True, False, "broken", "update")):
            with self.subTest(update=update, asked=asked, error=error), self.tray() as tray:
                tray.exit_for_update, tray.exit_asked, tray.error = update, asked, error
                tray.leave()
                tray.leave("session")                            # the first reason stands
                record = health.read(self.data / "tray.json")
                self.assertEqual((record["left"], record.get("port"), record["icon_ok"]), (left, None, False))
        with self.tray():
            self.assertNotIn("left", health.read(self.data / "tray.json"))


class ScheduledScanTests(RunningCase):
    """The LaunchAgent still schedules macOS scans."""
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(sys, "platform", "darwin"))

    def everything(self):
        return {path.relative_to(self.data): path.read_bytes() for path in self.data.rglob("*") if path.is_file()
                and path.name != health.TRAY_LOCK}

    def test_it_runs_while_dot_bridge_does(self):
        with self.tray():
            self.assertEqual(self.scan(), 1)
        self.launch.assert_not_called()

    def test_a_scan_under_way_notices_that_the_user_quits_unless_somebody_asked_for_it(self):
        for env, stops in (({desktop.UNASKED_SCAN: "1"}, True), ({}, False)):
            seen = []
            with self.tray() as tray:
                def scanning(*args, **kwargs):
                    seen.append(health.quitting())
                    tray.leave("quit")            # its lock may still be held for a moment
                    seen.append(health.quitting())
                    return 0

                with patch.object(main, "main", scanning), patch.dict(os.environ, env), patch.object(health, "_arm"), \
                        patch.object(health, "_disarm"), patch.object(health, "_install_sigterm"):
                    self.assertEqual(main.entry(["scan"], data=self.data), 0)
            self.assertEqual(seen, [False, stops])

    def test_after_quitting_it_ends_at_once_and_leaves_nothing(self):
        for settings in ({}, {"tray_enabled": False}, {"tray_enabled": True}):     # quit is quit until the next sign-in
            self.settings(**settings)
            self.open_and("quit")
            before = self.everything()
            for minute in range(3):
                self.clock.advance(60)
                self.assertEqual(self.scan(), 0)
            self.assertEqual(self.everything(), before)
            self.launch.assert_not_called()

    def test_not_opened_since_the_sign_in_it_stays_closed_unless_it_starts_then(self):
        for settings in (None, {}, {"tray_enabled": False}):
            (self.data / "settings.json").unlink(missing_ok=True)
            if settings is not None:
                self.settings(**settings)
            self.clock.advance(600)
            self.open_and("crash")
            self.clock.reboot()
            self.assertEqual(self.scan(), 0)
            self.launch.assert_not_called()
        self.settings(tray_enabled=True)                         # but the system did not start it
        self.assertEqual(self.scan(), 0)
        self.launch.assert_called_once_with("tray")
        self.assertEqual([(e["reason"], e["result"]) for e in self.events()], [("closed", "launched")])

    def test_after_a_crash_it_starts_the_tray_again_and_leaves_the_scan_to_it(self):
        self.open_and("crash")
        self.assertEqual(self.scan(), 0)
        self.launch.assert_called_once_with("tray")
        self.launch.side_effect = OSError("no interpreter")
        self.assertEqual(self.scan(), 0)
        self.assertEqual([(e["reason"], e["starts"], e["result"]) for e in self.events()],
                         [("crashed", 1, "launched"), ("crashed", 1, "launch_failed")])
        with patch.object(Store, "log_event", side_effect=PermissionError):
            self.assertEqual(self.scan(), 0)
        self.assertEqual(self.launch.call_count, 3)

    def test_during_an_update_it_stays_quiet(self):
        self.open_and("update")
        self.assertEqual(self.scan(), 0)
        self.launch.assert_not_called()

    def test_a_scan_that_somebody_asks_for_runs_in_any_case(self):
        self.open_and("quit")
        ran = Mock(return_value=0)
        with patch.object(main, "main", ran), patch.object(health, "_arm"), patch.object(health, "_disarm"), \
                patch.object(health, "_install_sigterm"):
            self.assertEqual(main.entry(["scan"], data=self.data), 0)
        ran.assert_called_once()
        self.launch.assert_not_called()

    def test_what_a_scan_by_hand_finds_stays_in_the_command_line_while_dot_bridge_is_closed(self):
        # An assistant runs one when the report of its session says so: nothing opens behind the back of the user.
        focus = ["chat", "new.md"]
        for how, tray_enabled, closed in (("quit", False, True), ("quit", True, True), ("update", True, True),
                                          ("session", False, True), ("crash", False, False), ("session", True, False)):
            self.settings(tray_enabled=tray_enabled)
            self.open_and(how)
            self.assertIs(desktop.stays_closed(self.data), closed)
            for platform, started in (("darwin", [call("tray"), call("review", focus=focus)]),):
                with self.subTest(how=how, tray_enabled=tray_enabled, platform=platform), \
                        patch.object(sys, "platform", platform), patch.object(desktop, "ROOT", self.data.parent):
                    self.launch.reset_mock()
                    child = desktop.launch_review(focus)
                    self.assertEqual(self.launch.call_args_list, [] if closed else started)
                    self.assertIs(child, None if closed else self.launch.return_value)
            write_json(self.data / "state.json", {"tray_letters": ["one", "two"]})
            for lang, words in (("zh", "待审 2 封"), ("en", "To review: 2"), ("ja", "レビュー待ち 2 件")):
                self.settings(tray_enabled=tray_enabled, language=lang)
                for errors in ([], ["chat：broken"]):
                    out, err = io.StringIO(), io.StringIO()
                    with patch("swall.scan.scan", return_value=errors), contextlib.redirect_stdout(out), \
                            contextlib.redirect_stderr(err):
                        code = main.main(["scan"], config={"repos": []}, store=Store(self.data))
                    self.assertEqual((code, err.getvalue()), (len(errors), "".join(f"{e}\n" for e in errors)))
                    self.assertEqual(out.getvalue().count(words), int(closed), out.getvalue())
        with self.tray():
            self.assertFalse(desktop.stays_closed(self.data))

    def test_who_started_a_scan(self):
        with patch.dict(os.environ, clear=False):
            os.environ.pop(desktop.UNASKED_SCAN, None)
            for platform, streams, unasked in (
                    ("win32", (None, None, None), True),          # the scheduled task: pythonw.exe without any
                    ("win32", (None, sys.stdout, None), False), ("win32", (sys.stdin, None, None), False),
                    ("darwin", (None, None, None), False)):       # there the LaunchAgent sets the variable
                with self.subTest(platform=platform, streams=streams), patch.object(sys, "platform", platform), \
                        patch.object(sys, "stdin", streams[0]), patch.object(sys, "stdout", streams[1]), \
                        patch.object(sys, "stderr", streams[2]):
                    self.assertIs(main._unasked_scan(), unasked)

    def test_the_mac_job_marks_its_scans(self):
        script = (desktop.ROOT / "install_mac.sh").read_text("utf-8")
        self.assertIn(f'["EnvironmentVariables"]["{desktop.UNASKED_SCAN}"] = "1"', script)
        self.assertIn(f'environ.pop("{desktop.UNASKED_SCAN}"', (desktop.ROOT / "main.py").read_text("utf-8"))

    def test_a_broken_module_does_not_stop_the_scans(self):
        self.open_and("quit")
        with patch.object(running, "look", side_effect=RuntimeError("broken")):
            ran = Mock(return_value=0)
            with patch.object(main, "main", ran), patch.dict(os.environ, {desktop.UNASKED_SCAN: "1"}):
                self.assertEqual(main.entry(["scan"], data=self.data), 0)
            ran.assert_called_once()


class ReportTests(RunningCase):
    def codes(self):
        v = verdict.one_shot(self.data, self.clock())
        return v.codes(), [f.code for f in v.hints], v.ok

    @patch.object(sys, "platform", "darwin")
    def test_not_running_is_a_hint_and_comes_first(self):
        self.assertEqual(self.codes(), ([], ["CLOSED"], False))
        self.assertIn("Dot Bridge 未运行（还没有打开过），新信和仓库改动没有经过检查", self.line())
        for how, code, said in (("quit", "QUIT", "Dot Bridge 未运行（"), ("update", "UPDATING", "正在更新"),
                                ("crash", "CRASHED", "意外停止了")):
            with self.subTest(how=how):
                self.open_and(how)
                self.clock.advance(60)
                self.assertEqual(self.codes(), ([], [code], False))
                line = self.line()
                self.assertTrue(line.startswith("[bridge] 安全墙：Dot Bridge "), line)
                self.assertIn(said, line)
                self.assertIn("没有经过检查", line)
                if how == "quit":
                    self.assertIn(" 退出），之后的新信", line)
                    self.assertIn("请打开 Dot Bridge（", line)
                    self.assertIn("main.py open", line)
        self.open_and("quit")
        self.clock.reboot()
        self.assertIn("这次登录后还没打开，上次运行到", self.line())

    def test_however_long_ago_it_was_quit_nothing_is_red(self):
        body = healthy(self.clock())
        body["streak"]["failed"] = 9
        body["last_end"]["result"] = "failed"
        write_json(self.data / "health.json", body)
        self.open_and("quit")
        for seconds in (0, 600, 7200, 200000):
            self.clock.advance(seconds)
            self.assertEqual(self.codes(), ([], ["QUIT"], False))
            code, out = self.health()
            self.assertEqual(code, 0)
            self.assertEqual(out.count("未运行"), 1, out)         # said once
        (self.data / "health.json").unlink()
        self.assertEqual(self.codes(), ([], ["QUIT"], False))
        with patch.object(health, "now", lambda: {"wall": self.clock.wall, "awake": None, "cont": None}):
            self.assertIn("Dot Bridge 未运行", verdict.report_lines(self.data, health.now())[0])

    def health(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main.entry(["health", *args], data=self.data)
        return code, out.getvalue()

    def test_a_scan_that_hangs_is_still_reported(self):
        body = healthy(self.clock(), start=health.T_HANG + 60, end=health.T_HANG + 120, running=True)
        write_json(self.data / "health.json", body)
        self.open_and("quit")
        v = verdict.one_shot(self.data, self.clock(), alive=lambda entry: True)
        self.assertEqual((v.codes(), [f.code for f in v.hints]), (["HUNG"], ["QUIT"]))
        with patch.object(health, "alive", return_value=True):
            lines = verdict.report_lines(self.data, self.clock())
        self.assertIn("未运行", lines[0])
        self.assertTrue(lines[1].startswith("[bridge] 安全墙还有：一次扫描从"), lines)

    @patch.object(sys, "platform", "darwin")
    def test_a_crash_is_red_once_nobody_starts_it_again_or_it_does_not_help(self):
        self.open_and("crash")
        self.clock.advance(health.T_STALE - 1)
        self.assertEqual(self.codes(), ([], ["CRASHED"], False))
        self.clock.sleep(5000)                                   # asleep, nobody could have
        self.assertEqual(self.codes(), ([], ["CRASHED"], False))
        self.clock.advance(1)
        self.assertEqual(self.codes(), (["CRASHED"], [], False))
        self.assertIn("没有自动重新打开", self.line())
        code, out = self.health()
        self.assertEqual(code, 2)
        self.assertIn("main.py open", out)
        for start in range(running.STARTS):                      # started again and again
            self.open_and("crash")
        self.assertEqual(self.codes(), (["CRASHED"], [], False))
        self.assertIn(f"1 小时内启动了 {running.STARTS} 次，都意外停止了", self.line())
        with self.tray():                                        # and stays this time: only a hint that it restarts
            self.assertNotIn("CRASHED", self.codes()[0] + self.codes()[1])
            self.assertEqual([f.code for f in verdict.tray_status(self.data, self.clock())], ["NO_ICON", "RESTARTS"])
        self.open_and("quit")                                    # an orderly end: opening it again is no restart
        for _ in range(running.STARTS + 1):
            self.open_and("quit")
        with self.tray():
            self.assertNotIn("RESTARTS", [f.code for f in verdict.tray_status(self.data, self.clock())])

    def test_opened_after_a_long_time_the_old_results_are_not_held_against_it(self):
        self.settings()
        self.open_and("quit")
        self.clock.advance(9000)
        with self.tray() as tray:
            self.assertEqual((tray.icon, self.codes()[0]), ("normal", []))
            self.assertIn("正在确认", tray.tooltip)
            self.clock.advance(health.T_STALE)                   # but no scan has come since
            tray.refresh()
            self.assertEqual((tray.icon, self.codes()[0]), ("red", ["STOPPED"]))

    def test_the_tray_that_comes_up_never_shows_the_old_state(self):
        self.open_and("quit")
        self.clock.advance(9000)
        seen = []
        with patch.object(verdict, "one_shot", wraps=verdict.one_shot) as look:
            with self.tray():
                seen = [call.args for call in look.call_args_list]
        self.assertEqual(len(seen), 1)                           # judged once, after its record was written
        self.assertEqual(self.kind(), running.CRASHED)

    @patch.object(sys, "platform", "darwin")
    def test_the_footer_of_windows_without_their_tray(self):
        from swall import webui
        from swall.i18n import LANGS
        self.open_and("crash")
        api = webui.Api({"repos": []}, Store(self.data))
        for lang in LANGS:
            self.settings(language=lang)
            status = api.client_status()
            self.assertEqual((status["level"], status["line"]),
                             ("amber", verdict.first_line(verdict.one_shot(self.data, self.clock()), self.clock(), lang=lang)))
            self.assertFalse([text for text in status["extra"] if "Dot Bridge" in text], status)   # said once
        self.clock.advance(health.T_STALE)
        self.assertEqual(api.client_status()["level"], "red")


class TrayStartTests(RunningCase):
    def test_a_second_tray_hands_on_what_it_was_started_for(self):
        with self.tray(), patch.object(desktop, "show_running") as show, \
                patch.object(core, "_platform", side_effect=AssertionError):
            for env, calls in (({}, []), ({desktop.TRAY_OPEN: "1"}, [call(self.data, None)]),
                               ({desktop.SCAN_FOCUS: '["a", "b"]'}, [call(self.data, ["a", "b"])])):
                with patch.dict(os.environ, env):
                    self.assertEqual(core.run(self.data), 0)
                self.assertEqual(show.call_args_list, calls)
                show.reset_mock()

    def test_what_is_handed_on_waits_for_the_windows(self):
        with patch.object(desktop.time, "sleep"):
            with patch.object(desktop, "focus_review", side_effect=[None, None, True]) as focus:
                self.assertTrue(desktop.show_running(self.data))
                focus.assert_called_with(self.data, action="show")
                self.assertEqual(focus.call_count, 3)
            with patch.object(desktop, "focus_review", return_value=False) as focus:   # there, but out of reach
                desktop.show_running(self.data)
                focus.assert_called_once()
            with patch.object(desktop, "queue_ui_request", side_effect=[False, True]) as queue:
                self.assertTrue(desktop.show_running(self.data, ["a", "b"]))
                queue.assert_called_with(self.data, None, "scan", ["a", "b"])
            with patch.object(desktop, "focus_review", return_value=None):
                self.assertFalse(desktop.show_running(self.data, seconds=0))

    def test_opened_while_the_old_tray_is_still_going(self):
        native = Mock()
        with self.tray() as tray, patch.object(health, "ring"), patch.object(core, "_platform", return_value=native):
            self.assertEqual(core.run(self.data), 0)                                   # runs: nothing to do
            native.run.assert_not_called()
            desktop.quit_tray(self.data)
            again = Thread(target=core.run, args=(self.data,), daemon=True)
            again.start()
            time.sleep(.3)
            tray.leave()
            time.sleep(.3)                                                             # gone, but still there
            native.run.assert_not_called()
            self.lock.close()
            again.join(10)
            native.run.assert_called_once()

    def test_the_menu_quits_windows_in_another_process_too(self):
        with self.tray() as tray, patch.object(desktop, "queue_ui_request") as queue:
            tray.act("quit")
            queue.assert_not_called()                                                  # no windows
            write_json(self.data / "ui.lock", {"pid": os.getpid(), "token": "t"})
            tray.act("quit")
            queue.assert_not_called()                                                  # they see the icon go
            owner = {"pid": os.getpid() + 1, "token": "t"}
            write_json(self.data / "ui.lock", owner)
            tray.act("quit")
            queue.assert_called_once_with(self.data, owner, "quit")
            queue.side_effect = TimeoutError
            tray.act("quit")                                                           # the icon goes all the same

    def test_without_a_scheduler_only_the_user_quitting_closes_the_wizard(self):
        """macOS: from the menu, or asked by the windows (desktop.quit_tray)."""
        request = self.data / "setup-focus.json"
        write_json(self.data / "setup.lock", {"pid": os.getpid() + 1, "token": "wizard"})
        for why in ("menu", "windows", "session", "update", "crash"):
            with self.subTest(why=why), self.tray() as tray:
                request.unlink(missing_ok=True)
                if why == "menu":
                    tray.act("quit")
                elif why == "windows":
                    desktop.quit_tray(self.data)
                    tray.refresh()
                elif why == "update":
                    tray.exit_for_update = True
                tray.leave("session" if why == "session" else None)
                self.assertEqual(health.read(request),
                                 {"token": "wizard", "quit": True} if why in ("menu", "windows") else None)



@patch.object(sys, "platform", "win32")
class ResidentTests(RunningCase):
    def setUp(self):
        super().setUp()
        write_json(self.data / "setup.json", {"completed_at": "2026-01-01T00:00:00"})

    def test_platform_failure_does_not_record_a_user_quit(self):
        platform = Mock()
        platform.run.side_effect = RuntimeError("unexpected")
        with patch.object(core, "_platform", return_value=platform), self.assertRaises(RuntimeError):
            core.run(self.data)
        self.assertEqual(self.kind(), running.CRASHED)
        self.assertEqual(health.read(self.data / "tray.json")["left"], "error")
        self.launch.assert_not_called()

    def test_manual_token_and_retired_task(self):
        with patch.object(main, "main", return_value=0) as scan, patch.object(health, "_arm"), \
                patch.object(health, "_disarm"), patch.object(health, "_install_sigterm"), self.tray() as tray:
            for token in ("", "old", tray.session):
                with patch.dict(os.environ, DOTBRIDGE_RUN=token):
                    self.assertEqual(main.entry(["scan"], data=self.data), 0)
            scan.assert_called_once()
            self.assertEqual(main.entry(["scan", "--manual"], data=self.data), 0)
            self.assertEqual(scan.call_count, 2)
            self.launch.assert_not_called()
            (self.data / "setup.json").unlink()
            main.entry(["scan", "--manual"], data=self.data)
            self.assertEqual(scan.call_count, 2)

    def test_exit_reasons_and_crash_only_on_next_open(self):
        for why, code in (("quit", "QUIT"), ("session", "SYSTEM_QUIT"), ("update", "UPDATING")):
            self.open_and(why)
            self.assertEqual(verdict.one_shot(self.data, self.clock()).app.code, code)
            self.assertIn("Dot Bridge 未运行", self.line())
        for enabled in (True, False):
            self.settings(tray_enabled=enabled)
            with self.tray() as tray:
                tray.leave()
            v = verdict.one_shot(self.data, self.clock())
            self.assertEqual(v.app.code, "APP_CRASHED")
            self.assertEqual(bool(v.red), enabled)
            self.assertIn("Dot Bridge 未运行", self.line())
            with self.tray() as tray:
                self.assertEqual(tray.icon == "red", enabled)
                self.assertEqual("restart" in dict(tray.menu()), enabled)
                self.assertNotIn("uninstall", dict(tray.menu()))
                tray.act("quit")
                tray.leave()
            with self.tray() as tray:
                self.assertNotEqual(tray.icon, "red")
                tray.leave("quit")

    @unittest.skipUnless(os.name == "nt", "Windows Job object")
    def test_job_terminates_scan_and_its_descendant(self):
        import _winapi
        import time
        from swall.tray.scan_job import ScanJob
        root = self.data.parent
        (root / "main.py").write_text("""
import os, sys, subprocess, time
from pathlib import Path
p = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(60)"])
Path("pids").write_text(str(os.getpid()) + " " + str(p.pid))
time.sleep(60)
""", "ascii")
        # Use only the suite's console interpreter for the dummy job.
        with patch.object(Path, "with_name", return_value=Path(sys.executable)):
            job = ScanJob(root, "session", "01234567")
        handles = []
        try:
            try:
                deadline = time.monotonic() + 15
                while not (root / "pids").exists() and not job.done(0.05) and time.monotonic() < deadline:
                    pass
                for pid in (root / "pids").read_text().split():
                    handles.append(_winapi.OpenProcess(0x100000, False, int(pid)))
                self.assertEqual(len(handles), 2)
                for handle in handles:
                    self.assertNotEqual(_winapi.WaitForSingleObject(handle, 0), 0)
            finally:
                job.close()
            for handle in handles:
                self.assertEqual(_winapi.WaitForSingleObject(handle, 5000), 0)
        finally:
            for handle in handles:
                _winapi.CloseHandle(handle)

    def test_beats_wake_lock_focus_setup_and_hang(self):
        from swall.tray.scheduler import Scheduler
        from swall.state import FileLock
        job = Mock()
        job.done.return_value = False
        launch = Mock(return_value=job)
        scheduler = Scheduler(self.data, "token", launch)
        scheduler.tick(0)
        scheduler.tick(60)
        launch.assert_called_once()
        job.done.return_value = True
        scheduler.tick(61)
        launch.assert_called_once()
        scheduler.tick(62, force=True)
        self.assertEqual(launch.call_count, 2)
        self.settings(reminder_mode="focus")
        with FileLock(self.data / "scan.lock"):
            scheduler.tick(72)
        scheduler.tick(81)
        self.assertEqual(launch.call_count, 2)
        scheduler.tick(82)
        self.assertEqual(launch.call_count, 3)
        job.done.return_value = False
        scheduler.tick(82 + health.T_HANG)
        self.assertIsNone(scheduler.child)
        self.assertEqual(health.read(self.data / health.HEALTH)["last_end"]["reason"], "hang")
        (self.data / "setup.json").unlink()
        scheduler.tick(5000, force=True)
        self.assertEqual(launch.call_count, 3)

    def test_quit_cancels_wizard_and_kills_hung_job(self):
        from swall.tray.scheduler import Scheduler
        with self.tray() as tray:
            write_json(self.data / "setup.lock", dict(token="wizard"))
            job = Mock()
            job.done.return_value = False
            scheduler = tray.scheduler = Scheduler(self.data, tray.session, Mock(return_value=job))
            scheduler.tick(0)
            self.assertTrue(running.authorized(self.data, tray.session))
            tray.act("quit")
            self.assertFalse(running.authorized(self.data, tray.session))
            self.assertEqual(health.read(self.data / "setup-focus.json"), dict(token="wizard", quit=True))
            scheduler.run()
            self.assertTrue(4 <= job.done.call_args.args[0] <= 5)
            job.close.assert_called_once()
            self.assertEqual(health.read(self.data / health.HEALTH)["last_end"]["reason"], "quit")

    def test_with_a_scheduler_only_the_user_quitting_closes_the_wizard(self):
        """Windows: request_exit, also for signing out, shutting down and updating, which leave the wizard open."""
        request = self.data / "setup-focus.json"
        write_json(self.data / "setup.lock", {"pid": os.getpid() + 1, "token": "wizard"})
        for reason in ("quit", "session", "update"):
            with self.subTest(reason=reason), self.tray() as tray:
                request.unlink(missing_ok=True)
                tray.scheduler = Mock()
                tray.request_exit(reason)
                self.assertEqual(health.read(request), {"token": "wizard", "quit": True} if reason == "quit" else None)

    def test_security_bypasses_dnd_and_mail_never_opens_a_window(self):
        from swall.scan import maybe_launch_ui
        store = Store(self.data)
        with self.tray() as tray:
            tray.scheduler = Mock()
            self.settings(reminder_mode="dnd")
            with store.edit() as state:
                state["repos"]["local/chat"] = dict(pending_warnings=["file"], last_sha="a" * 40)
            repos = [dict(github="local/chat", name="chat")]
            maybe_launch_ui(store, repos, self.launch)
            self.assertIn("安全告警", tray.group_notice("zh")[1])
            maybe_launch_ui(store, repos, self.launch)
            self.assertFalse(store.read()["scan_alerts"])
            self.settings(reminder_mode="daily")
            store.put(dict(repo="local/chat", filename="one.md", pinned="a" * 40, fingerprint="b" * 64,
                           parsed={"sender": "member", "body": "private text"}))
            maybe_launch_ui(store, repos, self.launch)
            message = tray.group_notice("zh")[1]
            self.assertIn("新信", message)
            self.assertIn("member", message)
            self.assertNotIn("private text", message)
            self.launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
