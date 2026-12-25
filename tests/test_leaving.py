"""Closing the three windows: they go at once, what is running is finished first, and asking for them brings them back.

A window process is a thread here, with a window host of its own (tests/window_host.py), the real lock file and the
real requests between processes."""
from contextlib import contextmanager
import json
import os
import random
import sys
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Thread, enumerate as threads, local
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, call, patch
# Load before tests fake sys.platform; on Windows a "darwin" import pulls in macOS-only _scproxy.
import urllib.request  # noqa: F401

from swall import desktop, health, leaving, outbox, running, webui
from swall.state import FileLock, Store, _mutex, read_json, write_json
from tests.test_i18n_page_states import node
from tests.window_host import Host


API = webui.Api   # the tests put something else in its place


def wait_until(check, message="", seconds=15):
    deadline = time.monotonic() + seconds
    while not (value := check()):
        if time.monotonic() > deadline:
            raise AssertionError(message or "timed out")
        time.sleep(0.005)
    return value


class Work:
    """A backend operation that runs until it is told to end."""
    def __init__(self, result):
        self.result, self.ended = result, 0
        self.running, self.go_on = Event(), Event()

    def __call__(self, *args, **kwargs):
        self.running.set()
        if not self.go_on.wait(30):
            raise AssertionError("never told to end")
        self.ended += 1
        return self.result


class LeavingTests(unittest.TestCase):
    def setUp(self):
        for name, value in (("STEP", .005), ("SETTLED", .03)):
            patcher = patch.object(leaving, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.calls, self.asked = [], False
        self.leaving = leaving.Leaving()
        self.leaving.bind(last=self.last, hide=lambda: self.calls.append("hide"), end=lambda: self.calls.append("end"),
                          log=lambda action, **fields: self.calls.append((action, *fields.values())))

    def last(self, force):
        if self.asked and not force:
            return False
        self.calls.append("forced" if force else "last")
        return True

    def test_with_nothing_running_the_windows_go_and_nothing_new_starts(self):
        self.assertTrue(self.leaving.close())
        self.assertTrue(self.leaving.close())
        self.assertEqual(self.calls, ["last"])
        self.assertIsNone(self.leaving.begin("late"))
        with self.leaving.work("late") as running:
            self.assertFalse(running)
        self.assertFalse(self.leaving.reopen())

    def test_work_is_finished_before_the_end(self):
        first = self.leaving.begin("first")
        self.assertFalse(self.leaving.close())
        self.assertFalse(self.leaving.close())                 # a second click changes nothing
        wait_until(lambda: len(self.calls) == 2)
        self.assertCountEqual(self.calls, ["hide", ("finishing", ["first"])])
        with self.leaving.work("second") as running:           # an answer led the page to its next request
            self.assertTrue(running)
            self.leaving.finish(first)
            time.sleep(.1)
            self.assertFalse(self.leaving.over)
        wait_until(lambda: self.calls[2:] == [("finished", "first"), ("finished", "second"), "last", "end"])
        self.assertTrue(self.leaving.over)

    def test_the_end_leaves_the_page_time_for_its_next_request(self):
        with patch.object(leaving, "SETTLED", .5):
            first = self.leaving.begin("first")
            self.leaving.close()
            self.leaving.finish(first)
            time.sleep(.1)
            second = self.leaving.begin("second")
            self.assertIsNotNone(second)
            time.sleep(.6)
            self.assertFalse(self.leaving.over)
            self.leaving.finish(second)
            wait_until(lambda: self.leaving.over)

    def test_reopening_calls_the_end_off_and_closing_again_starts_anew(self):
        work = self.leaving.begin("work")
        self.leaving.close()
        self.assertTrue(self.leaving.reopen())
        self.assertFalse(self.leaving.reopen())
        wait_until(lambda: ("reopened",) in self.calls)
        self.leaving.finish(work)
        time.sleep(.1)
        self.assertFalse(self.leaving.over or self.leaving.hidden)
        self.assertNotIn("last", self.calls)
        self.assertTrue(self.leaving.close())

    def test_a_request_for_the_windows_keeps_the_process_unless_nobody_answers_it(self):
        self.asked = True
        self.assertFalse(self.leaving.close())                 # nothing runs, but somebody wants the windows
        time.sleep(.1)
        self.assertFalse(self.leaving.over)
        self.assertTrue(self.leaving.reopen())
        with patch.object(leaving, "UNANSWERED", .05):
            self.leaving.close()
            wait_until(lambda: self.calls[-2:] == ["forced", "end"])

    def test_how_the_work_ended_is_logged_once_nobody_sees_it(self):
        self.leaving.finish(self.leaving.begin("seen"), ok=True)
        self.assertEqual(self.calls, [])
        first, second = self.leaving.begin("first"), self.leaving.begin("second")
        self.leaving.close()
        wait_until(lambda: ("finishing", ["first", "second"]) in self.calls)
        self.leaving.finish(first, ok=False)
        self.leaving.finish(second)
        self.assertEqual(self.calls[2:4], [("finished", "first", False), ("finished", "second")])
        wait_until(lambda: self.leaving.over)

    def test_windows_that_went_another_way_wait_for_the_work(self):
        work, drained = self.leaving.begin("work"), Event()
        Thread(target=lambda: (self.leaving.drain(), drained.set()), daemon=True).start()
        wait_until(lambda: self.calls)
        self.assertEqual((self.calls, self.leaving.over), (["forced"], True))
        self.assertFalse(drained.wait(.05))
        self.assertIsNone(self.leaving.begin("late"))
        self.leaving.finish(work)
        self.assertTrue(drained.wait(5))


@contextmanager
def held(path):
    """Somebody else has the guard."""
    taken, let_go = Event(), Event()

    def hold():
        with _mutex(path):
            taken.set()
            let_go.wait(30)

    holder = Thread(target=hold, daemon=True)
    holder.start()
    try:
        assert taken.wait(10)
        yield
    finally:
        let_go.set()
        holder.join(10)


class Process:
    def __init__(self, case, run):
        self.host = self.api = self.error = None

        def main():
            case.current.process = self
            try:
                run()
            except BaseException as error:  # noqa: BLE001 - shown by the test that started it
                self.error = error

        self.thread = Thread(target=main, daemon=True)
        case.processes.append(self)
        self.thread.start()

    @property
    def alive(self):
        return self.thread.is_alive()

    @property
    def open(self):
        return bool(self.alive and self.host and self.host.windows and self.host.windows[0].visible)

    def window(self, number=0):
        wait_until(lambda: self.error or (self.host and self.host.ready.is_set()), "no window")
        if self.error:
            raise self.error
        return self.host.windows[number]

    def joined(self, seconds=15):
        self.thread.join(seconds)
        if self.error:
            raise self.error
        return not self.alive


class WindowTests(unittest.TestCase):
    blocking = False

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.store = Store(self.root / "data")
        # Closing quits here, so that the window process ends. With the tray (tray()) it puts the windows away.
        webui.backends.update_settings(self.store.data, {"language": "zh", "close_action": "quit"})
        write_json(self.store.data / "setup.json", {"completed_at": "2026-12-01T01:00:00+00:00"})
        self.config = {"repos": [dict(name="chat", me="Me", path=str(self.root), branch="main", github="org/chat")]}
        self.processes, self.launched, self.trays, self.current, self.before = [], [], [], local(), set(threads())
        # "linux": windows without the native extras of Windows and macOS.
        for target, name, value in (
                (sys, "platform", "linux"), (leaving, "STEP", .01), (leaving, "SETTLED", .05),
                (webui, "_register_chat_drop", lambda window: None),
                (webui, "_webview_backend", self.backend), (webui, "Api", self.remember(webui.Api)),
                (webui, "_Wizard", self.remember(webui._Wizard)), (desktop, "launch", self.launch)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.end_all)

    def end_all(self):
        for process in self.processes:
            while process.alive:
                for window in process.host.windows if process.host else ():
                    process.host.post(window.go)
                process.thread.join(.2)
        wait_until(lambda: not set(threads()) - self.before, "a thread is left")   # it may still use the folder

    def backend(self):
        self.current.process.host = host = Host(self.blocking)
        return host, None

    def remember(self, kind):
        def make(*args, **kwargs):
            self.current.process.api = api = kind(*args, **kwargs)
            return api
        return make

    def launch(self, command, **options):
        if command == "tray":
            self.trays.append(options)   # an icon in a process of its own, not followed here
            return None
        self.launched.append((command, options))
        return Process(self, lambda: webui.run_ui(self.config, self.store, **options))

    def running(self, window, method, *args, target, result):
        """The page starts method, which runs until go_on is set."""
        work = Work(result)
        patcher = patch(target, work)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(work.go_on.set)
        work.caller, work.answer = window.call(method, *args)
        self.assertTrue(work.running.wait(10), method)
        return work

    def events(self, action):
        return [record for path in sorted((self.store.data / "logs").glob("*.log"))
                for record in map(json.loads, path.read_text("utf-8").splitlines())
                if record["event"] == "审核窗口" and record["action"] == action]

    def lock(self, name="ui.lock"):
        return read_json(self.store.data / name)

    def told(self, window):
        """The page was told that its window has been closed (webui._dismiss)."""
        wait_until(lambda: any("dismiss()" in script for script in window.scripts), "the page was not told")

    def only_one_open(self, message):
        """One window process is left, and its window is open."""
        wait_until(lambda: any(process.open for process in self.processes), "no window: " + message)
        time.sleep(.2)                                              # long enough for one that is still to end
        alive = [process for process in self.processes if process.alive]
        self.assertEqual([process.open for process in alive], [True], message)
        return alive[0]


class ShellTests(WindowTests):
    def sidebar(self, resident=None, chat=True):
        """A window process with the sidebar and the chat card open; resident: the tray process hosts them."""
        def run():
            if resident is None:
                return webui.run_ui(self.config, self.store)
            with FileLock(self.store.data / "ui.lock", None) as lock:
                webui._run_locked(self.config, self.store, lock.token, None, resident=resident)

        process = Process(self, run)
        wait_until(lambda: process.window().visible, "the sidebar did not open")
        if chat:
            caller, answer = process.window().call("open_chat", "org/chat")
            caller.join(5)
            self.assertTrue(answer[0]["ok"])
            wait_until(lambda: process.window(1).visible, "the chat card did not open")
        return process

    def download(self, process):
        return self.running(process.window(), "client_update_install", "hash", True,
                            target="swall.clientapi.updates.install", result={"ok": True, "result": "launched"})

    def close(self, process, window, way):
        """Close the sidebar (0) or the chat card (1) and return how the page was answered."""
        if way == "system":
            process.window(window).user_closes()
            return None
        started = time.monotonic()
        caller, answer = process.window(window).call(("client_drawer_close", "close_chat")[window])
        caller.join(10)
        self.assertLess(time.monotonic() - started, 2)
        return answer[0]

    def put_away(self, process):
        wait_until(lambda: not process.window(0).visible and not process.window(1).visible, "still there")

    def tray(self):
        """The tray runs, and its process hosts the windows."""
        lock = health.hold(self.store.data / health.TRAY_LOCK)
        self.addCleanup(lock.close)
        webui.backends.update_setting(self.store.data, "close_action", "tray")
        resident = Mock(stopped=Event(), detached=False, open_on_start=True)
        resident.quit = lambda: (lock.close(), resident.stopped.set())   # what the menu's last item does
        return resident

    def letter(self):
        """A letter for a scan to show."""
        focus = ["org/chat", "20260102-1024-问候.md"]
        for name, value in (("_checked_queue", lambda api: ({}, [dict(repo=focus[0], filename=focus[1])])),
                            ("_group_chat_target", lambda api, group, name: dict(group=group, label="chat", filename=name))):
            patcher = patch.object(API, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return focus

    def shown_by_a_scan(self, focus, resident=None):
        """A scan has opened the chat card alone."""
        if resident is None:
            with patch.dict(os.environ, {desktop.SCAN_FOCUS: json.dumps(focus)}):
                process = Process(self, lambda: webui.run_ui(self.config, self.store))
                wait_until(lambda: process.window(1).visible, "the chat card did not open")
                self.assertNotIn(desktop.SCAN_FOCUS, os.environ)       # not handed on to what an update starts
        else:
            process = self.sidebar(resident, chat=False)
            self.close(process, 0, "button")
            wait_until(lambda: not process.window(0).visible, "still there")
            self.assertTrue(desktop.queue_ui_request(self.store.data, self.lock(), "scan", focus))
            wait_until(lambda: process.window(1).visible, "the chat card did not open")
        self.assertFalse(process.window(0).visible)
        return process

    def test_every_way_of_closing_each_window_with_and_without_the_tray_and_a_download(self):
        for tray in (False, True):
            for busy in (False, True):
                for window in (0, 1):
                    for way in ("button", "system"):
                        with self.subTest(tray=tray, busy=busy, window=window, way=way):
                            webui.backends.update_setting(self.store.data, "close_action", "quit")
                            resident = self.tray() if tray else None
                            process = self.sidebar(resident)
                            work = self.download(process) if busy else None
                            answer = self.close(process, window, way)
                            wait_until(lambda: not process.window(window).visible, "still there")
                            if tray or busy or window == 1:          # it may come back
                                if (window, way) != (1, "button"):   # there the page does it itself
                                    self.told(process.window(window))
                                self.assertFalse(process.window(window).gone)
                            if work:
                                self.assertEqual(work.ended, 0)      # it went before the download was done
                            if window == 1:                          # only the chat card
                                if answer:
                                    self.assertEqual(answer, {"ok": True, "chat_open": False})
                                self.assertTrue(process.window(0).visible)
                                self.assertFalse(process.window(1).gone)
                                self.close(process, 0, "system")
                            elif answer:
                                self.assertEqual(answer, {"ok": True, "action": "tray" if tray else "quit"})
                            self.put_away(process)
                            if busy and not tray:
                                self.assertTrue(process.alive)
                                self.assertNotIn("closing", self.lock())   # it can still be asked for
                                wait_until(lambda: self.events("finishing"))
                                self.assertEqual([(e["mode"], e["work"]) for e in self.events("finishing")][-1],
                                                 ("drawer", ["client_update_install"]))
                            if work:
                                work.go_on.set()
                                work.caller.join(10)
                                self.assertEqual((work.ended, work.answer), (1, [work.result]))
                            if tray:
                                time.sleep(.2)
                                self.assertTrue(process.alive)
                                self.assertFalse(process.window(0).gone or process.window(1).gone)
                                resident.quit()                      # it ends the process
                            self.assertTrue(process.joined(), "the process is still there")
                            self.assertIsNone(self.lock())
                            self.assertTrue(process.window(0).gone and process.window(1).gone)

    def saved(self):
        return webui.backends.read_settings(self.store.data).get("close_action")

    def unasked(self):
        """The user has not chosen yet what closing the window does."""
        write_json(self.store.data / "settings.json", {"language": "zh"})

    def asked(self, process):
        return sum("askClose()" in script for script in process.window().scripts)

    def back(self, process):
        desktop.open_review(self.store.data, "click")
        wait_until(lambda: process.window(0).visible and process.window(1).visible, "not back")

    def test_the_first_close_asks_and_the_answer_is_kept(self):
        for way in ("button", "system"):
            for action in ("tray", "quit"):
                with self.subTest(way=way, action=action):
                    resident = self.tray()
                    self.unasked()
                    process = self.sidebar(resident)
                    for times in (1, 2):                             # cancelled (the page keeps that to itself), again
                        answer = self.close(process, 0, way)
                        if way == "button":
                            self.assertEqual(answer, {"ok": True, "action": "ask"})
                        else:
                            wait_until(lambda: self.asked(process) >= times, "the page was not told to ask")
                        time.sleep(.15)
                        self.assertTrue(process.window(0).visible and process.window(1).visible)
                    self.assertEqual(self.asked(process), 0 if way == "button" else 2)
                    self.assertIsNone(self.saved())
                    self.assertNotIn("closing", self.lock())
                    caller, answer = process.window().call("client_drawer_close", action)
                    caller.join(10)
                    self.assertEqual(answer, [{"ok": True, "action": action}])
                    self.put_away(process)
                    self.assertEqual(self.saved(), action)
                    if action == "tray":
                        self.back(process)                           # as they were
                        before = self.asked(process)
                        self.close(process, 0, way)                  # from now on without asking
                        self.put_away(process)
                        self.assertEqual(self.asked(process), before)
                        self.assertTrue(process.alive)
                        self.assertFalse(resident.stopped.is_set())
                        resident.quit()
                    self.assertTrue(resident.stopped.wait(5))        # the icon goes, too
                    self.assertTrue(process.joined())
                    self.assertEqual((self.trays, self.launched), ([], []))

    def test_a_page_that_cannot_ask_puts_the_windows_away(self):
        for name, asked in (("no backend", lambda: False), ("hangs", lambda: Event().wait(5)),
                            ("broken", Mock(side_effect=RuntimeError)), ("not loaded", None)):
            with self.subTest(name), patch.object(webui, "_ASK_WAIT", .1):
                resident = self.tray()
                self.unasked()
                process = self.sidebar(resident)
                evaluate = process.window().evaluate_js
                if asked:
                    process.window().evaluate_js = lambda script, callback=None: (
                        asked() if "askClose()" in script else evaluate(script, callback))
                else:
                    process.window().events.loaded.happened.clear()
                self.close(process, 0, "system")
                self.put_away(process)
                self.assertTrue(process.alive)
                self.assertIsNone(self.saved())                      # nobody has chosen: it asks next time
                resident.quit()
                self.assertTrue(process.joined())

    def test_asked_from_the_taskbar_a_sidebar_out_of_sight_comes_forward(self):
        resident = self.tray()
        self.unasked()
        process = self.sidebar(resident)
        for buried in (False, True):
            with patch.object(webui, "_drawer_buried", return_value=buried), \
                    patch.object(process.api._drawer_card, "request") as request:
                before = self.asked(process)
                self.close(process, 0, "system")
                wait_until(lambda: self.asked(process) == before + 1)
                time.sleep(.1)
                self.assertEqual(request.call_args_list, [call(True)] if buried else [])
        resident.quit()
        self.assertTrue(process.joined())

    def test_put_away_without_a_tray_starts_one_or_the_windows_stay(self):
        webui.backends.update_setting(self.store.data, "close_action", "tray")
        process = self.sidebar()                                     # the tray has crashed (macOS)
        self.assertEqual(self.trays, [{}])                           # started with the windows
        with patch.object(desktop, "launch", side_effect=OSError("no interpreter")):
            self.assertFalse(self.close(process, 0, "button")["ok"])
            self.close(process, 0, "system")
            wait_until(lambda: self.events("close_failed"))
            self.assertTrue(process.window(0).visible and process.window(1).visible)
        self.assertEqual(self.close(process, 0, "button"), {"ok": True, "action": "tray"})
        self.put_away(process)
        self.assertEqual(self.trays, [{}, {}])
        time.sleep(.2)
        self.assertTrue(process.alive)
        self.back(process)
        self.close(process, 0, "system")
        self.put_away(process)
        self.assertTrue(process.alive)
        self.assertEqual(process.api.client_drawer_close("quit")["action"], "quit")
        self.assertTrue(process.joined())

    def test_an_answer_that_cannot_be_kept_is_done_all_the_same(self):
        resident = self.tray()
        self.unasked()
        process = self.sidebar(resident)
        for invalid in ("", "close", 1, ["quit"]):
            self.assertFalse(process.api.client_drawer_close(invalid)["ok"])
        self.assertTrue(process.window().visible)
        with patch.object(webui.backends, "update_setting", side_effect=PermissionError):
            self.assertEqual(process.api.client_drawer_close("tray"), {"ok": True, "action": "tray"})
        self.put_away(process)
        self.assertIsNone(self.saved())
        resident.quit()
        self.assertTrue(process.joined())

    def test_quitting_windows_in_a_process_of_their_own_takes_the_tray_along(self):
        now = dict(wall=time.time(), awake=100.0, cont=100.0)
        self.enterContext(patch.object(health, "now", return_value=now))
        write_json(self.store.data / "tray.json", dict(session="s", last_check=now, sign_in=None))
        tray = health.hold(self.store.data / health.TRAY_LOCK)
        self.addCleanup(tray.close)
        process = self.sidebar()
        work = self.download(process)
        self.close(process, 0, "button")                             # close_action is "quit"
        self.put_away(process)
        self.assertEqual(running.look(self.store.data).kind, running.QUIT)   # at once, whatever is still to do
        self.assertEqual(self.trays, [])
        work.go_on.set()
        self.assertTrue(process.joined())
        self.assertEqual(work.ended, 1)

    def test_the_trays_quit_reaches_windows_in_a_process_of_their_own(self):
        for busy in (False, True):
            with self.subTest(busy=busy):
                webui.backends.update_setting(self.store.data, "close_action", "tray")
                process = self.sidebar()
                work = self.download(process) if busy else None
                self.assertTrue(desktop.queue_ui_request(self.store.data, self.lock(), "quit"))
                self.put_away(process)
                if busy:
                    time.sleep(.2)
                    self.assertEqual((process.alive, work.ended), (True, 0))
                    work.go_on.set()
                self.assertTrue(process.joined())                    # the request itself does not keep it

    def test_quitting_the_application_on_a_mac_does_not_ask(self):
        resident = self.tray()                                       # close_action is "tray"
        process = self.sidebar(resident)
        with patch.object(webui, "_app_quits", return_value=True):
            process.window().user_closes()
            self.put_away(process)
        self.assertTrue(resident.stopped.wait(5))
        self.assertTrue(process.joined())

    def test_two_closes_at_once_and_one_while_it_quits(self):
        for action in (None, "tray", "quit"):
            with self.subTest(action=action):
                resident = self.tray()
                self.unasked()
                if action:
                    webui.backends.update_setting(self.store.data, "close_action", action)
                process = self.sidebar(resident)
                callers = [process.window().call("client_drawer_close") for _ in range(2)]
                process.window().user_closes()
                process.window().user_closes()
                for caller, answer in callers:
                    caller.join(10)
                    self.assertEqual(answer, [{"ok": True, "action": action or "ask"}])
                if action is None:
                    time.sleep(.2)
                    self.assertTrue(process.window().visible)
                else:
                    self.put_away(process)
                if action != "quit":
                    self.assertTrue(process.alive)
                    resident.quit()
                self.assertTrue(process.joined())

    def test_opened_again_just_after_quitting_there_is_always_one_window_and_a_tray(self):
        seed = random.randrange(10 ** 6)
        pick = random.Random(seed)
        for number in range(20):
            message = f"round {number}, seed {seed}"
            resident = self.tray()
            webui.backends.update_setting(self.store.data, "close_action", "quit")
            process = self.sidebar(resident, chat=False)
            work = self.download(process) if number % 2 else None
            self.trays.clear()
            self.close(process, 0, pick.choice(("button", "system")))
            wait_until(resident.stopped.is_set)
            time.sleep(pick.uniform(0, .15))
            desktop.open_review(self.store.data, "open")
            if work:
                work.go_on.set()
            left = self.only_one_open(message)
            self.assertTrue(self.trays, message)
            self.close(left, 0, "system")
            self.assertTrue(left.joined(), message)

    def test_the_trays_quit_hides_the_windows_and_finishes_the_download(self):
        resident = self.tray()
        process = self.sidebar(resident)
        work = self.download(process)
        resident.quit()
        self.put_away(process)
        self.assertTrue(process.alive)
        self.assertEqual(self.trays, [])
        desktop.open_review(self.store.data, "open")                 # opened again: they live on, with a new tray
        wait_until(lambda: process.window(0).visible and process.window(1).visible)
        self.assertEqual((self.trays, self.launched), ([{}], []))
        work.go_on.set()
        time.sleep(.2)
        self.assertTrue(process.open)
        webui.backends.update_setting(self.store.data, "close_action", "quit")
        self.close(process, 0, "button")
        self.assertTrue(process.joined())
        self.assertEqual(work.ended, 1)

    def test_asking_for_the_windows_while_a_download_goes_on_brings_them_back_as_they_were(self):
        for trigger, chat in (("click", True), ("click", False), ("menu", True), ("open", True), ("hotkey", True),
                              ("hotkey", False), ("ui", True), ("show", True), ("show", False)):
            with self.subTest(trigger=trigger, chat=chat):
                # Opening a group saves it for the next launch. Start each scenario independently.
                webui.backends.update_setting(self.store.data, "last_chat_group", None)
                process = self.sidebar(chat=chat)
                work = self.download(process)
                self.close(process, 0, "button")
                self.put_away(process)
                if trigger == "ui":                                  # main.py ui
                    second = Process(self, lambda: webui.run_ui(self.config, self.store))
                    self.assertTrue(second.joined())
                    self.assertIsNone(second.host)
                elif trigger == "show":                              # the setup wizard, when it is done
                    self.assertTrue(desktop.focus_review(self.store.data, action="show"))
                else:
                    desktop.open_review(self.store.data, trigger)
                wait_until(lambda: process.window(0).visible and process.window(1).visible == chat, "not back")
                self.assertEqual(work.ended, 0)                      # it goes on, and its answer still comes
                self.assertEqual(process.api.client_chat_target()["chat_open"], chat)
                work.go_on.set()
                work.caller.join(10)
                self.assertEqual(work.answer, [work.result])
                time.sleep(.2)
                self.assertTrue(process.open)
                self.assertEqual(process.window(1).visible, chat)
                self.assertEqual(self.launched, [])
                self.assertTrue(self.events("reopened"))
                self.close(process, 0, "system")
                self.assertTrue(process.joined())

    def test_a_scan_with_something_to_show_brings_the_chat_card(self):
        process = self.sidebar()
        work = self.download(process)
        self.close(process, 0, "button")
        self.put_away(process)
        focus = ["org/chat", "20260102-1024-问候.md"]
        with patch.object(process.api, "_checked_queue", return_value=({}, [dict(repo=focus[0], filename=focus[1])])), \
                patch.object(process.api, "_group_chat_target",
                             side_effect=lambda group, name: dict(group=group, label="chat", filename=name)):
            self.assertTrue(desktop.queue_ui_request(self.store.data, self.lock(), "scan", focus))
            wait_until(lambda: process.window(1).visible, "the letter did not open")
        self.assertEqual(process.api.client_chat_target()["filename"], focus[1])
        self.assertFalse(process.window(0).visible)
        work.go_on.set()
        time.sleep(.2)
        self.assertTrue(process.alive and process.window(1).visible)
        # What it was to show is gone: no window comes back, and the process ends as it was going to.
        work = self.download(process)
        self.close(process, 0, "system")
        self.put_away(process)
        self.assertTrue(desktop.queue_ui_request(self.store.data, self.lock(), "scan", ["org/chat", "gone.md"]))
        work.go_on.set()
        self.assertTrue(process.joined())

    def test_a_group_that_was_added_after_the_sidebar_was_closed_opens_no_window(self):
        for tray in (False, True):
            for back in (False, True):
                with self.subTest(tray=tray, back=back), patch.object(API, "_reload_groups", lambda api: None):
                    resident = self.tray() if tray else None
                    process = self.sidebar(resident, chat=False)
                    work = self.running(process.window(), "client_add_group", "org/chat", None, True,
                                        target="swall.groupadmin.add_group", result={"ok": True, "key": "org/chat"})
                    self.close(process, 0, "button")
                    self.put_away(process)
                    work.go_on.set()
                    work.caller.join(10)
                    self.assertTrue(work.answer[0]["ok"])
                    if not back:
                        # drawer.js, selectAndOpenNewGroup. Not yet the end: the process gives the page time for this.
                        answer = process.api.open_chat("org/chat")
                        self.assertEqual((answer["ok"], answer["group"]), (True, "org/chat"))
                    else:
                        with patch.object(leaving, "SETTLED", 5):
                            self.assertTrue(process.api.open_chat("org/chat")["ok"])
                            time.sleep(.1)
                            self.assertFalse(process.window(0).visible or process.window(1).visible)
                            desktop.open_review(self.store.data, "click")
                            wait_until(lambda: process.window(0).visible and process.window(1).visible, "not back")
                        self.assertEqual(process.api.client_chat_target()["group"], "org/chat")
                        self.close(process, 0, "system")
                        self.put_away(process)
                    if tray:
                        time.sleep(.2)
                        self.assertTrue(process.alive)
                        self.assertFalse(process.window(0).visible or process.window(1).visible)
                        resident.quit()
                    self.assertTrue(process.joined(), "the process is still there")
                    self.assertEqual(self.launched, [])
                    webui.backends.update_setting(self.store.data, "close_action", "quit")

    def test_a_chat_card_that_a_scan_brought_takes_its_process_along_unless_the_tray_hosts_it(self):
        focus = self.letter()
        for tray in (False, True):
            for way in ("button", "system"):
                with self.subTest(tray=tray, way=way):
                    resident = self.tray() if tray else None
                    process = self.shown_by_a_scan(focus, resident)
                    with patch.object(process.api, "toggle_drawer") as moved:
                        self.close(process, 1, way)
                        self.put_away(process)
                        time.sleep(.1)
                    moved.assert_not_called()                         # late, it would put away a sidebar just opened
                    if tray:
                        time.sleep(.2)
                        self.assertTrue(process.alive)
                        self.assertFalse(process.api._leaving.over or process.window(1).gone)
                        resident.quit()
                    self.assertTrue(process.joined(), "the process is still there")
                    self.assertIsNone(self.lock())

    def test_a_card_that_a_scan_brought_while_the_closed_windows_were_finishing_closes_like_them(self):
        focus = self.letter()
        process = self.sidebar()
        work = self.download(process)
        self.close(process, 0, "button")
        self.put_away(process)
        self.assertTrue(desktop.queue_ui_request(self.store.data, self.lock(), "scan", focus))
        wait_until(lambda: process.window(1).visible, "the letter did not open")
        self.close(process, 1, "button")
        self.put_away(process)
        time.sleep(.2)
        self.assertEqual((process.alive, work.ended), (True, 0))      # it still waits for the download
        work.go_on.set()
        self.assertTrue(process.joined(), "the process is still there")
        self.assertEqual(work.ended, 1)

    def test_a_reply_on_its_way_is_sent_before_the_process_ends(self):
        process = self.shown_by_a_scan(self.letter())
        work = Work(True)
        row = dict(id="1", kind="compose", group="org/chat", status="pending")
        state = dict(process.api._store.read(), outbox={"1": row})
        with patch("swall.webui.outbox.drain_group", work), patch("swall.webui.outbox.deliver_mentions", return_value=False), \
                patch.object(process.api._store, "read", return_value=state):
            process.api._outbox_wake.set()
            self.assertTrue(work.running.wait(10))
            self.close(process, 1, "button")
            self.put_away(process)
            self.assertFalse(process.joined(.2))
            self.assertEqual(self.events("finishing")[-1]["work"], ["outbox"])
            work.go_on.set()
            self.assertTrue(process.joined())
        self.assertEqual(work.ended, 1)

    def test_quitting_while_letters_wait_sends_only_the_one_on_its_way(self):
        repo = self.config["repos"][0]
        rows = [dict(id=str(number), kind="compose", group="org/chat", filename=f"20261201-000{number}-hi.md", pinned="a" * 40,
                     identity=outbox._identity(repo), created_at=number, attempts=0, status="pending", to=["Pal"],
                     draft=dict(mention=number == 0, reply_to=None)) for number in range(3)]
        with self.store.edit() as state:
            state["outbox"] = {row["id"]: row for row in rows}
        work = Work("b" * 40)                                          # one push; the rest is the real worker and store
        self.addCleanup(work.go_on.set)
        with patch("swall.send._deliver_compose", work), \
                patch("swall.webui.outbox.deliver_mentions", return_value=False) as mentions:
            process = self.sidebar()
            self.assertTrue(work.running.wait(10))
            self.close(process, 0, "button")                           # close_action is "quit"
            self.put_away(process)
            mentions.reset_mock()
            work.go_on.set()
            self.assertTrue(process.joined())
            self.assertEqual(work.ended, 1)
            mentions.assert_not_called()
            self.assertEqual(sorted(self.store.read()["outbox"]), ["1", "2"])
            process = self.sidebar()                                   # opened again: now they go
            wait_until(lambda: not self.store.read()["outbox"], "the others were not sent")
            wait_until(lambda: mentions.called)
            self.close(process, 0, "button")
            self.assertTrue(process.joined())

    def test_two_requests_to_quit_end_the_process_at_once(self):
        process = self.sidebar()
        token = self.lock()["token"]
        (self.store.data / "ui-requests").mkdir(exist_ok=True)
        with process.api._window_lock:                                 # both are there before the first is acted on
            for _ in range(2):
                self.assertTrue(desktop.queue_ui_request(self.store.data, self.lock(), "quit"))
            self.assertEqual(self.lock()["token"], token)
            time.sleep(.3)
        self.assertTrue(process.joined())
        self.assertEqual(self.events("finishing"), [])                 # the second one does not ask for the windows

    def test_while_a_process_that_was_quit_finishes_something_nothing_new_is_sent_or_fetched(self):
        process = self.sidebar()
        api, work = process.api, self.download(process)
        row = dict(id="1", kind="compose", group="org/chat", status="pending")
        state = dict(api._store.read(), outbox={}, devices={"status": "active"})
        with patch("swall.webui.outbox.drain_group", return_value=False) as letters, \
                patch("swall.webui.outbox.deliver_mentions", return_value=False) as mentions, \
                patch("swall.devices.drain", return_value=False) as devices, \
                patch("swall.devices.poll", return_value=False) as fetched, \
                patch.object(api._store, "read", side_effect=lambda: dict(state)):

            def rounds():
                api._outbox_wake.set()
                api._device_wake.set()
                return [mock.call_count for mock in (letters, devices, fetched, mentions)]

            wait_until(lambda: rounds()[2], "the devices were never asked")
            self.close(process, 0, "button")
            self.put_away(process)
            time.sleep(.2)                                            # a round that was under way ends
            state["outbox"] = {"1": row}
            before = rounds()
            for _ in range(15):
                time.sleep(.1)
                self.assertEqual(rounds(), before)
            desktop.open_review(self.store.data, "open")              # opened again, it goes on
            wait_until(lambda: all(now > then for now, then in zip(rounds()[:3], before)), "nothing is sent or fetched")
            state["outbox"] = {}
            work.go_on.set()
            self.close(process, 0, "button")
            self.assertTrue(process.joined())

    def test_what_became_of_the_work_is_in_the_log(self):
        process = self.sidebar()
        work = self.running(process.window(), "client_update_install", "hash", True,
                            target="swall.clientapi.updates.install", result={"ok": False, "error": "no"})
        self.close(process, 0, "button")
        self.put_away(process)
        work.go_on.set()
        self.assertTrue(process.joined())
        self.assertEqual([(e["work"], e["ok"]) for e in self.events("finished")], [("client_update_install", False)])

    def test_put_away_again_while_it_comes_back_the_sidebar_remembers_the_card(self):
        process = self.sidebar(chat=False)
        api, target, again = process.api, dict(device="d" * 32, label="Desk"), []

        def roster(peer):   # looking the device up takes a moment, and the sidebar is put away meanwhile
            if again:
                again.pop()
                api.toggle_drawer(False)
            return target

        with patch.object(api, "_device_chat_target", side_effect=roster):
            api.toggle_drawer(False)
            self.assertTrue(api.open_device_chat("d" * 32)["ok"])     # the page was slower than that
            time.sleep(.1)
            self.assertFalse(process.window(0).visible or process.window(1).visible)
            api.toggle_drawer(True)
            wait_until(lambda: process.window(0).visible and process.window(1).visible)
            api.toggle_drawer(False)
            self.put_away(process)
            again.append(True)
            api.toggle_drawer(True)
            self.assertEqual((again, api._drawer_open, api._chat_open), ([], False, False))
            api.toggle_drawer(True)
            wait_until(lambda: process.window(0).visible and process.window(1).visible, "the card was forgotten")

    def test_a_window_process_that_waited_shows_the_windows_that_are_there(self):
        process = self.sidebar()
        second = Process(self, lambda: webui.run_ui(self.config, self.store, wait=True))
        self.assertTrue(second.joined())
        self.assertIsNone(second.host)
        wait_until(lambda: not list((self.store.data / "ui-requests").glob("*.json")))
        time.sleep(.1)
        self.assertTrue(process.window(0).visible and process.window(1).visible, "they were put away")

    def test_the_windows_go_at_once_while_somebody_holds_the_guard(self):
        process = self.sidebar()
        with held(self.store.data / ".locks.guard"):
            started = time.monotonic()
            self.close(process, 0, "system")
            self.put_away(process)
            self.assertLess(time.monotonic() - started, 2)
            time.sleep(.2)
            self.assertFalse(process.api._leaving.over)               # no telling yet whether they are asked for
            click = Thread(target=desktop.open_review, args=(self.store.data, "click"))
            click.start()
            time.sleep(.2)
        click.join(10)
        # Either may have the guard first: the click, and these windows come back, or the process that ends, and new ones
        # open. The click is never lost.
        wait_until(lambda: [each.open for each in self.processes if each.alive] == [True], "the click was lost")
        left, = (each for each in self.processes if each.alive)
        self.assertEqual([command for command, _ in self.launched], [] if left is process else ["drawer"])
        if left is process:
            wait_until(lambda: process.window(1).visible, "the chat card did not come back")
        process = left
        with held(self.store.data / ".locks.guard"), patch.object(leaving, "UNANSWERED", .2):
            self.close(process, 0, "button")                          # held for ever: the process ends all the same
            wait_until(lambda: process.api._leaving.over)
            self.assertIs(self.lock()["closing"], True)
        self.assertTrue(process.joined())

    def test_the_windows_close_although_the_data_folder_cannot_be_written(self):
        process = self.sidebar()
        with patch.object(webui, "_mutex", side_effect=FileNotFoundError("gone")):
            self.close(process, 0, "system")
            self.assertTrue(process.joined(), "the process is still there")

    def test_when_the_session_is_about_to_end_the_windows_do_not_keep_it_and_stay_as_they_are(self):
        for tray in (False, True):
            for busy in (False, True):
                with self.subTest(tray=tray, busy=busy):
                    resident = self.tray() if tray else None
                    process = self.sidebar(resident)
                    work = self.download(process) if busy else None
                    asked = Event()
                    with patch.object(webui, "_session_ending", return_value=True), \
                            patch.object(process.window(0), "go"), patch.object(process.window(1), "go") as go:
                        for window in process.host.windows:
                            window.user_closes()
                        process.host.post(asked.set)
                        self.assertTrue(asked.wait(10))
                        self.assertEqual((process.window(0).go.call_count, go.call_count), (1, 1))   # it may end
                    time.sleep(.1)                                    # but something else called it off
                    self.assertTrue(process.window(0).visible and process.window(1).visible)
                    self.assertFalse(process.api._leaving.over or process.api._leaving.hidden)
                    self.assertNotIn("closing", self.lock())
                    if work:
                        work.go_on.set()
                        work.caller.join(10)
                    again = self.download(process)                    # the next operation starts as usual
                    again.go_on.set()
                    again.caller.join(10)
                    self.assertEqual(again.answer, [again.result])
                    if tray:
                        resident.quit()
                    else:
                        self.close(process, 0, "system")
                    self.assertTrue(process.joined())

    def test_a_click_just_as_the_process_ends_always_opens_the_windows(self):
        seed = random.randrange(10 ** 6)
        pick = random.Random(seed)
        for number in range(30):
            message = f"round {number}, seed {seed}"
            process = self.sidebar()
            work = self.download(process) if number % 5 else None
            self.close(process, 0, pick.choice(("button", "system")))
            together = Barrier(2)

            def end(delay=pick.uniform(0, .1)):
                together.wait()
                time.sleep(delay)
                if work:
                    work.go_on.set()

            ending = Thread(target=end)
            ending.start()
            if not work:   # a click before the sidebar is closed puts it away: not what this is about
                wait_until(lambda: not process.window().visible)
            together.wait()
            time.sleep(pick.uniform(0, .25))
            desktop.open_review(self.store.data, pick.choice(("click", "menu", "open")))
            ending.join()
            left = self.only_one_open(message)
            if work:
                self.assertEqual(work.ended, 1, message)
            self.close(left, 0, "system")
            self.assertTrue(left.joined(), message)

    def test_requests_and_the_end_exclude_each_other(self):
        data = self.store.data
        with FileLock(data / "ui.lock", None) as lock:
            owner = self.lock()
            look = webui._last_look(lock.path, lock.token, lambda: any((data / "ui-requests").glob("*.json")))
            self.assertTrue(desktop.queue_ui_request(data, owner, "toggle"))
            self.assertFalse(look(False))                             # asked for: no end
            self.assertEqual(self.lock(), owner)
            for path in (data / "ui-requests").glob("*.json"):
                path.unlink()
            asked = []
            click = Thread(target=lambda: asked.append(desktop.queue_ui_request(data, owner, "toggle")))
            with held(data / ".locks.guard"):                         # while it is held, neither goes ahead
                click.start()
                self.assertFalse(look(False))
                time.sleep(.2)
                self.assertEqual((asked, list((data / "ui-requests").glob("*.json"))), ([], []))
                self.assertEqual(self.lock(), owner)
            click.join(10)
            self.assertEqual(asked, [True])
            for path in (data / "ui-requests").glob("*.json"):
                path.unlink()
            self.assertTrue(look(False))
            self.assertIs(self.lock()["closing"], True)
            for record in (owner, self.lock()):                       # read before or after the end was marked
                self.assertFalse(desktop.queue_ui_request(data, record, "toggle"))
            self.assertEqual(list((data / "ui-requests").glob("*.json")), [])
            self.assertIsNone(desktop.focus_review(data))             # so a new window is opened
        self.assertIsNone(desktop.focus_review(data))                 # and when the old one has gone in between

    def test_a_write_that_comes_too_late_does_not_start(self):
        process = self.sidebar()
        with patch("swall.clientapi.updates.install") as install, patch.object(process.host, "post"):
            self.assertEqual(process.api._close_shell(), "quit")      # ending, its windows not gone yet
            self.assertFalse(process.api.client_update_install("hash", True)["ok"])
            install.assert_not_called()

    def test_windows_that_go_without_being_closed_wait_for_the_download(self):
        process = self.sidebar()
        work = self.download(process)
        for window in process.host.windows:                           # the window loop ends by itself
            process.host.post(window.go)
        wait_until(lambda: (self.lock() or {}).get("closing"))
        self.assertFalse(process.joined(.2))
        desktop.open_review(self.store.data, "click")                 # waits for its turn
        work.go_on.set()
        self.assertTrue(process.joined())
        self.assertEqual(work.ended, 1)
        self.assertIsNot(self.only_one_open("after the old process"), process)


class WizardTests(WindowTests):
    def wizard(self):
        (self.store.data / "setup.json").unlink(missing_ok=True)
        process = Process(self, lambda: webui.run_setup(self.config, self.store))
        process.window()
        return process

    def again(self):
        """main.py setup, while another one runs."""
        second = Process(self, lambda: webui.run_setup(self.config, self.store))
        self.assertTrue(second.joined())
        self.assertIsNone(second.host)

    def close(self, process, way):
        if way == "system":
            process.window().user_closes()
            return
        caller, answer = process.window().call("setup_later")
        caller.join(10)
        self.assertEqual(answer, [{"ok": True}])

    def install(self, process):
        return self.running(process.window(), "client_setup_install", "git", True,
                            target="swall.setupapi.runtime.install", result={"git_path": "git", "runtime_versions": {}})

    def connect(self, process):
        return self.running(process.window(), "client_devices_start_confirm", "join", {}, "hash", True,
                            target="swall.clientapi.devices.change", result={"ok": True})

    def finishing(self, process, ready=True):
        choice = patch("swall.webui.setupapi.choice_ready", return_value=True)
        choice.start()
        self.addCleanup(choice.stop)
        return self.running(process.window(), "setup_finish", target="swall.webui.setupapi.required_ready", result=ready)

    def test_every_way_of_closing_it_with_and_without_something_running(self):
        for way in ("button", "system"):
            for start in (None, self.install, self.connect):
                with self.subTest(way=way, start=start and start.__name__):
                    process = self.wizard()
                    work = start(process) if start else None
                    self.close(process, way)
                    wait_until(lambda: not process.window().visible, "still there")
                    if work:
                        self.told(process.window())
                        time.sleep(.1)
                        self.assertEqual((work.ended, process.alive, process.window().gone), (0, True, False))
                        self.assertNotIn("closing", self.lock("setup.lock"))
                        work.go_on.set()
                    self.assertTrue(process.joined(), "the process is still there")
                    if work:
                        self.assertEqual(work.ended, 1)
                        self.assertEqual(self.events("finishing")[-1]["mode"], "setup")
                    self.assertIsNone(self.lock("setup.lock"))
                    self.assertFalse((self.store.data / "setup.json").exists())
                    self.assertEqual(self.launched, [])

    def test_tray_quit_closes_the_separate_wizard_and_cancels_sign_in(self):
        process = self.wizard()
        with patch.object(process.api, "_stop_sign_in") as cancel:
            write_json(self.store.data / "setup-focus.json", dict(token=self.lock("setup.lock")["token"], quit=True))
            self.assertTrue(process.joined())
            cancel.assert_any_call(closing=True)
        self.assertIsNone(self.lock("setup.lock"))
        self.assertFalse(self.launched)

    def test_running_setup_again_while_a_download_goes_on_brings_it_back(self):
        process = self.wizard()
        work = self.install(process)
        self.close(process, "button")
        wait_until(lambda: not process.window().visible)
        self.again()
        wait_until(lambda: process.window().visible, "not back")
        caller, answer = process.window().call("client_setup_install_poll", work.answer[0]["job"])
        caller.join(5)
        self.assertEqual((work.ended, answer[0]["done"]), (0, False))   # its progress is still there to see
        work.go_on.set()
        time.sleep(.2)
        self.assertTrue(process.open)
        self.close(process, "system")
        self.assertTrue(process.joined())

    def test_closed_during_the_final_check_setup_is_recorded_and_no_sidebar_opens(self):
        for ready in (True, False):
            with self.subTest(ready=ready):
                process = self.wizard()
                work = self.finishing(process, ready)
                self.close(process, "system")
                wait_until(lambda: not process.window().visible)
                work.go_on.set()
                self.assertTrue(process.joined())
                self.assertEqual(desktop.setup_complete(self.store.data), ready)
                self.assertEqual(self.launched, [])

    def test_back_before_the_final_check_is_done_it_opens_the_sidebar_as_usual(self):
        process = self.wizard()
        work = self.finishing(process)
        self.close(process, "system")
        wait_until(lambda: not process.window().visible)
        self.again()
        wait_until(lambda: process.window().visible)
        work.go_on.set()
        self.assertTrue(process.joined())
        self.assertTrue(desktop.setup_complete(self.store.data))
        self.assertEqual([command for command, _ in self.launched], ["drawer"])
        self.only_one_open("the sidebar")

    def test_the_entry_that_waited_for_a_completed_wizard_opens_the_sidebar(self):
        process = self.wizard()
        self.assertTrue(process.api._leaving.close())                  # ending, its window not gone yet
        token = "a" * 32
        write_json(self.store.data / "setup.json", {"completed_at": "2026-12-01T01:00:00+00:00"})
        with patch.dict(webui.os.environ, DOTBRIDGE_SETUP_READY=token):
            entry = Process(self, lambda: webui.run_setup(self.config, self.store))
            wait_until(lambda: "DOTBRIDGE_SETUP_READY" not in webui.os.environ)
        time.sleep(.2)
        self.assertTrue(entry.alive)
        process.window().destroy()
        self.assertTrue(entry.joined())
        self.assertIsNone(entry.host)
        self.assertTrue((self.store.data / ("setup-ready-" + token)).exists())
        self.assertEqual([command for command, _ in self.launched], ["drawer"])

    def test_the_entry_that_comes_after_the_wizard_has_completed_setup_shows_the_sidebar(self):
        # The click was made while setup was incomplete. The wizard has opened the sidebar meanwhile, or not.
        for there in (False, True):
            with self.subTest(there=there):
                self.launched.clear()
                first = Process(self, lambda: webui.run_ui(self.config, self.store)) if there else None
                if first:
                    wait_until(lambda: first.open)
                with patch.dict(webui.os.environ, DOTBRIDGE_SETUP_READY="b" * 32):
                    entry = Process(self, lambda: webui.run_setup(self.config, self.store))
                    self.assertTrue(entry.joined())
                self.assertIsNone(entry.host)
                self.assertTrue((self.store.data / ("setup-ready-" + "b" * 32)).exists())
                left = self.only_one_open("the sidebar")
                self.assertEqual(self.launched, [] if there else [("drawer", {"wait": True})])
                self.close_sidebar(left)

    def close_sidebar(self, process):
        process.window().user_closes()
        self.assertTrue(process.joined())

    def test_an_installation_or_a_login_that_comes_too_late_does_not_start(self):
        process = self.wizard()
        with patch.object(process.host, "post"), patch("swall.setupapi.runtime.install") as install, \
                patch("swall.setupapi.open_cli") as terminal:
            self.assertTrue(process.api._close())                      # ending, its window not gone yet
            self.assertFalse(process.api.client_setup_install("git", True)["ok"])
            self.assertFalse(process.api.client_setup_open_cli("claude", "login", True)["ok"])
            install.assert_not_called()
            terminal.assert_not_called()
        process.window().destroy()
        self.assertTrue(process.joined())

    def test_when_the_session_is_about_to_end_the_wizard_stays_as_it_is(self):
        for start in (None, self.install):
            with self.subTest(start=start and start.__name__):
                process = self.wizard()
                work = start(process) if start else None
                asked = Event()
                with patch.object(webui, "_session_ending", return_value=True), patch.object(process.window(), "go") as go:
                    process.window().user_closes()
                    process.host.post(asked.set)
                    self.assertTrue(asked.wait(10))
                    self.assertEqual(go.call_count, 1)                 # the session may end
                time.sleep(.1)
                self.assertTrue(process.open)                          # it did not: nothing has changed
                if work:
                    work.go_on.set()
                    work.caller.join(10)
                caller, answer = process.window().call("client_set_preferences", {"language": "zh"})
                caller.join(10)
                self.assertTrue(answer[0]["ok"], answer)
                self.close(process, "system")
                self.assertTrue(process.joined())

    def test_running_setup_again_just_as_it_ends_always_opens_it(self):
        seed = random.randrange(10 ** 6)
        pick = random.Random(seed)
        for number in range(15):
            message = f"round {number}, seed {seed}"
            process = self.wizard()
            work = self.install(process)
            self.close(process, pick.choice(("button", "system")))
            wait_until(lambda: not process.window().visible)

            def end(delay=pick.uniform(0, .1)):
                time.sleep(delay)
                work.go_on.set()

            ending = Thread(target=end)
            ending.start()
            time.sleep(pick.uniform(0, .3))
            Process(self, lambda: webui.run_setup(self.config, self.store))
            ending.join()
            left = self.only_one_open(message)
            self.assertEqual(work.ended, 1, message)
            self.close(left, "system")
            self.assertTrue(left.joined(), message)

    def test_closing_twice_at_the_same_time_does_not_hang(self):
        # On Windows hiding a window waits for its thread, and that thread may be asking whether the window may go.
        self.blocking = True
        with patch.dict(sys.modules, {"System": SimpleNamespace(Action=lambda action: action)}), \
                patch.object(sys, "platform", "win32"), patch.object(webui, "_window_icons", return_value=(None, None)), \
                patch.object(desktop, "_canonical_windows_owner", return_value=False), \
                patch.object(webui, "_dark", return_value=False), \
                patch.object(webui, "_work_area", return_value=(0, 0, 1280, 752)):
            process = self.wizard()
            work = self.install(process)
            held, let_go = Event(), Event()
            self.addCleanup(let_go.set)
            process.host.post(lambda: (held.set(), let_go.wait(20)))
            self.assertTrue(held.wait(5))
            self.close(process, "button")                              # answered while the window's thread is held up
            process.window().user_closes()
            let_go.set()
            wait_until(lambda: not process.window().visible)
            work.go_on.set()
            self.assertTrue(process.joined())
            for number in range(20):
                process = self.wizard()
                work = self.install(process)
                process.window().user_closes()
                caller, answer = process.window().call("setup_later")
                if number % 2:
                    process.window().user_closes()
                caller.join(10)
                self.assertEqual(answer, [{"ok": True}])
                wait_until(lambda: not process.window().visible)
                self.again()
                wait_until(lambda: process.window().visible)
                self.close(process, "button")
                work.go_on.set()
                self.assertTrue(process.joined())


class SessionTests(unittest.TestCase):
    def test_a_window_that_closes_is_told_whether_the_whole_application_quits(self):
        close = Mock(return_value=False)
        _, asked = self.closing("linux", close)

        def windowShouldClose_():                                      # Cmd+W
            return asked()

        def applicationShouldTerminate_():                             # pywebview: Cmd+Q, the Dock
            return windowShouldClose_()

        windowShouldClose_()
        applicationShouldTerminate_()
        self.assertEqual(close.call_args_list, [call(False), call(True)])

    def closing(self, platform, close):
        window = MagicMock()
        raised, asked = window.native.Closing, window.events.closing   # "+=" replaces them
        attach = window.events.before_show
        with patch.object(sys, "platform", platform):
            webui._on_closing(window, close)
        if platform == "win32":
            attach.__iadd__.call_args.args[0]()
        else:
            attach.__iadd__.assert_not_called()
        return (raised.__iadd__.call_args.args[0] if platform == "win32" else None), asked.__iadd__.call_args.args[0]

    def test_windows_says_why_a_window_closes_right_before_it_asks(self):
        reason = SimpleNamespace(WindowsShutDown=1, UserClosing=3, NONE=0)
        close = Mock(return_value=False)
        with patch.dict(sys.modules, {"System": Mock(), "System.Windows": Mock(),
                                      "System.Windows.Forms": SimpleNamespace(CloseReason=reason)}):
            raised, asked = self.closing("win32", close)
            raised(None, SimpleNamespace(CloseReason=reason.WindowsShutDown))
            self.assertIsNone(asked())
            close.assert_not_called()
            for why in (reason.UserClosing, reason.NONE):              # called off; now the user closes it
                raised(None, SimpleNamespace(CloseReason=why))
                self.assertIs(asked(), False)
            self.assertEqual(close.call_count, 2)
            close.return_value = True
            self.assertIsNone(asked())

    def test_macos_says_why_the_application_is_to_quit_in_the_quit_event(self):
        foundation, close = Mock(), Mock(return_value=False)
        event = foundation.NSAppleEventManager.sharedAppleEventManager.return_value.currentAppleEvent
        why = event.return_value.attributeDescriptorForKeyword_
        with patch.dict(sys.modules, {"Foundation": foundation}), patch.object(sys, "platform", "darwin"):
            _, asked = self.closing("darwin", close)
            for code in (b"shut", b"rest", b"rlgo"):
                why.return_value.typeCodeValue.return_value = int.from_bytes(code, "big")
                self.assertIsNone(asked())
            why.assert_called_with(int.from_bytes(b"why?", "big"))
            close.assert_not_called()
            why.return_value.typeCodeValue.return_value = 0
            self.assertIs(asked(), False)
            why.return_value = None                                    # the user quits: no reason given
            self.assertIs(asked(), False)
            event.return_value = None                                  # or closes the window: no event
            self.assertIs(asked(), False)
            event.side_effect = ValueError
            self.assertIs(asked(), False)
            self.assertEqual(close.call_count, 4)


class MacPageCloseTests(unittest.TestCase):
    def test_a_page_that_closes_its_window_is_asked_like_the_user(self):
        # Windows: tests/test_ui.py, WindowCloseRequested.
        objc, cocoa = Mock(), Mock()
        objc.selector.side_effect = lambda function, **options: (function, options)
        with patch.dict(sys.modules, {"objc": objc, "webview": Mock(), "webview.platforms": Mock(),
                                      "webview.platforms.cocoa": cocoa}):
            webui._answer_mac_page_close()
            delegate, ((answer, options),) = objc.classAddMethods.call_args.args
            self.assertIs(delegate, cocoa.BrowserView.BrowserDelegate)
            self.assertEqual(options["selector"], b"webViewDidClose:")
            window = cocoa.BrowserView.get_instance.return_value.window
            for may_go in (False, True):
                cocoa.BrowserView.should_close.return_value = may_go
                answer(None, "page")
                self.assertEqual(window.close.call_count, may_go)
            cocoa.BrowserView.get_instance.assert_called_with("webview", "page")
            cocoa.BrowserView.get_instance.return_value = None   # it has gone already
            answer(None, "page")
            objc.classAddMethods.side_effect = ValueError           # must not keep the windows from opening
            webui._answer_mac_page_close()


class MacDockClickTests(unittest.TestCase):
    def test_a_click_on_the_dock_icon_asks_its_own_windows_to_show(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        api = SimpleNamespace(_store=SimpleNamespace(data=data))
        objc, cocoa = Mock(_C_NSBOOL=b"Z"), Mock()
        objc.selector.side_effect = lambda function, **options: (function, options)
        with patch.dict(sys.modules, {"objc": objc, "webview": Mock(), "webview.platforms": Mock(),
                                      "webview.platforms.cocoa": cocoa}), \
                patch.object(webui, "Thread", side_effect=lambda target, args, **options: Mock(
                    start=lambda: target(*args))), patch.object(webui, "_log_window") as log:
            webui._answer_mac_dock_click(api, "mine")
            delegate, ((answer, options),) = objc.classAddMethods.call_args.args
            self.assertIs(delegate, cocoa.BrowserView.AppDelegate)
            self.assertEqual(options, dict(selector=b"applicationShouldHandleReopen:hasVisibleWindows:",
                                           signature=b"Z@:@Z"))
            requests = lambda: [read_json(path) for path in sorted((data / "ui-requests").glob("*.json"))]
            for owner in (None, {"token": "another"}, {"token": "mine", "closing": True}):
                if owner:
                    write_json(data / "ui.lock", owner)
                self.assertIs(answer(None, "app", False), True)     # AppKit goes on: a minimized window comes back
                self.assertEqual(requests(), [])
            write_json(data / "ui.lock", {"token": "mine"})
            for visible in (False, True):                           # the tab at the edge counts as a window, too
                self.assertIs(answer(None, "app", visible), True)
            self.assertEqual([(r["token"], r["action"], r["opens"], type(r["started_ms"])) for r in requests()],
                             [("mine", "show", True, int)] * 2)
            log.assert_not_called()
            with patch.object(webui.desktop, "queue_ui_request", side_effect=OSError):
                self.assertIs(answer(None, "app", False), True)
            log.assert_called_once_with(api._store, "dock_click_failed", "drawer")
            objc.classAddMethods.side_effect = ValueError           # must not keep the windows from opening
            webui._answer_mac_dock_click(api, "mine")

    @unittest.skipUnless(sys.platform == "darwin", "AppKit")
    def test_appkit_finds_the_answer(self):
        script = ("import sys\nfrom types import SimpleNamespace as NS\nsys.path.insert(0, sys.argv[1])\n"
                  "from pathlib import Path\nfrom swall import webui\n"
                  "from webview.platforms.cocoa import BrowserView\n"
                  "webui._answer_mac_dock_click(NS(_store=NS(data=Path(sys.argv[2]))), 'mine')\n"
                  "delegate = BrowserView.AppDelegate.alloc().init()\n"
                  "assert delegate.respondsToSelector_(b'applicationShouldHandleReopen:hasVisibleWindows:')\n"
                  "assert delegate.applicationShouldHandleReopen_hasVisibleWindows_(BrowserView.app, False) is True\n")
        with TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, "-c", script, str(Path(__file__).resolve().parents[1]), folder],
                                    capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class PageTests(unittest.TestCase):
    """What the backend tells a page whose window was closed, however that happened (webui._dismiss)."""

    def test_an_open_question_is_answered_no_and_a_confirmed_action_goes_on(self):
        node(self, r"""
const shut = id => $(id).getAttribute("aria-hidden") === "true";
for (const [search, confirm, start] of [
    ["&open=update&update=available", "app-update-confirm", "updateInstall"], ["&open=upgrade", "upgrade-confirm", "upgradeBridgeConfirm"]]) {
  const page = openPage("drawer.html", {search: "?preview=1&lang=en" + search, hash: ""});
  await page.ready;
  await page.settle();
  let started = 0;
  assert.equal(typeof window.DotBridgeData[start], "function");
  window.DotBridgeData[start] = () => { started += 1; return new Promise(() => {}); };
  page.fire($(confirm + "-open-btn"), "click");
  assert.equal(shut(confirm + "-backdrop"), false);
  window.DotBridgeV2.dismiss();
  await page.settle();
  page.runTimers();
  await page.settle();
  assert.deepEqual([shut(confirm + "-backdrop"), started], [true, 0], confirm);
  page.fire($(confirm + "-open-btn"), "click");
  page.fire($(confirm + "-yes-btn"), "click");
  window.DotBridgeV2.dismiss();
  for (let i = 0; i < 4; i += 1) { await page.settle(); page.runTimers(); }
  assert.equal(started, 1, confirm);
  assert.equal(shut(confirm.replace("-confirm", "-modal") + "-backdrop"), false);   // its progress stays to be seen
}
""")

    def test_the_question_whether_to_leave_a_group_is_closed_too(self):
        node(self, r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=en", hash: ""});
await page.ready;
await page.settle();
const open = () => $("leave-group-card").classList.contains("is-open");
const ask = async () => {
  page.fire(document.querySelector(".group-more-btn"), "click");
  page.fire(document.querySelector("#group-context-menu .is-danger"), "click");
  await page.settle();
};
let left = 0;
window.DotBridgeData.leaveGroupConfirm = () => { left += 1; return new Promise(() => {}); };
await ask();
assert.deepEqual([open(), $("confirm-leave-group-btn").disabled], [true, false]);
window.DotBridgeV2.dismiss();
page.fire($("confirm-leave-group-btn"), "click");
await page.settle();
assert.deepEqual([open(), left], [false, 0]);
await ask();
page.fire($("confirm-leave-group-btn"), "click");
await page.settle();
window.DotBridgeV2.dismiss();
assert.deepEqual([open(), left], [true, 1]);                    // under way: its result is shown here
""")

    def test_the_dialogs_of_my_devices_are_closed_too(self):
        node(self, r"""
const open = () => document.querySelectorAll(".device-modal").length;
let page = openPage("drawer.html", {search: "?preview=1&lang=en&devices=active", hash: ""});
await page.ready;
await page.settle();
page.fire(document.querySelector(".devices-menu-btn"), "click");
page.fire(document.querySelector(".devices-menu-item"), "click");
assert.equal(open(), 1);
window.DotBridgeV2.dismiss();
assert.equal(open(), 0);
page = openPage("chat.html", {search: "?preview=1&lang=en&devices=active", hash: ""});
await page.ready;
await page.settle();
const peer = (await window.DotBridgeData.devicesStatus()).devices.find(device => !device.local);
await window.DotBridgeV2.prepare({device: peer.id, label: peer.name});
await page.settle();
let answer, confirmed = 0;
window.DotBridgeData.devicesConfirm = () => { confirmed += 1; return new Promise(resolve => { answer = resolve; }); };
const handOff = async () => { page.fire(button($("chat-feed"), "Hand off to AI…"), "click"); await page.settle(); };
await handOff();
assert.equal(open(), 1);
window.DotBridgeV2.dismiss();
assert.deepEqual([open(), confirmed], [0, 0]);
await handOff();
page.fire($("close-chat-btn"), "click");                         // the card's own close button
assert.deepEqual([open(), confirmed], [0, 0]);
await handOff();
page.fire(document.querySelector(".device-modal-confirm"), "click");
window.DotBridgeV2.dismiss();
assert.deepEqual([open(), confirmed], [1, 1]);                  // under way: it stays until the answer is there
answer({ok: true, outcome: "folder"});
await page.settle();
assert.equal(open(), 0);
""")


if __name__ == "__main__":
    unittest.main()
