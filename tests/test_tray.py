"""Headless tests for the tray, its scanner-facing files and its native callbacks."""
import importlib.util
from datetime import datetime
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import ANY, Mock, call, patch

import main
from swall import desktop, health, verdict, webui
from swall.state import FileLock, Store, write_json
from swall.tray import core
from tests.fakeclock import FakeClock
from tests.helpers import app, proc
from tests.helpers.scenarios import healthy


class TrayTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "data"
        self.clock = FakeClock()
        clock = patch.object(health, "now", self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        # Without a saved language the tray follows the system language; these tests read the Chinese texts.
        system = patch("swall.i18n.system_language", return_value="zh")
        system.start()
        self.addCleanup(system.stop)
        self.body = healthy(self.clock())
        self.put("health", self.body)
        self.put("setup", {"completed_at": "2026-12-01T01:00:00+00:00"})
        self.key = Store.key("chat", "one.md", "original")
        self.tray_lock = app.running(self, self.data)
        if sys.platform == "win32":
            self.enterContext(patch("swall.tray.scan_job.ScanJob"))

    def put(self, name, value):
        write_json(self.data / (name + ".json"), value)

    def queue(self, key):
        """The letter of key waits in the queue, as a scan puts it there."""
        group, filename, fingerprint = json.loads(key)
        write_json(self.data / "queue" / (group + "__" + filename + ".json"),
                   dict(repo=group, filename=filename, fingerprint=fingerprint))

    def record(self):
        return health.read(self.data / "tray.json")

    def tray(self):
        return core.Tray(self.data, 12345)

    @staticmethod
    def windows(launch):
        """What was launched apart from the scans that opening the sidebar asks for: this tray has no scheduler and
        starts them itself, as on macOS."""
        return [c for c in launch.call_args_list if c.args[:1] != ("scan",)]

    def test_open_resumes_setup_and_checks_window(self):
        for receipt in ({}, {"completed_at": "invalid"}, {"completed_at": None}):
            self.put("setup", receipt)
            self.assertFalse(desktop.setup_complete(self.data))
        with patch.object(desktop, "launch") as launch:
            launch.return_value.poll.return_value = 1
            self.assertNotEqual(main.entry(["open"], data=self.data), 0)
            launch.assert_called_once_with("setup", ready=ANY)
            def loaded(command, ready):
                (self.data / ("setup-ready-" + ready)).touch()
            launch.side_effect = loaded
            self.assertEqual(main.entry(["open"], data=self.data), 0)
            self.assertFalse(list(self.data.glob("setup-ready-*")))

    def test_open_starts_the_tray_whether_or_not_it_starts_at_sign_in(self):
        self.tray_lock.close()
        for settings in ({"tray_enabled": False}, {"tray_enabled": True}, {}):
            for platform, expected in (("win32", [call("tray-open")]),          # its process hosts the windows
                                       ("darwin", [call("tray"), call("drawer", wait=True)])):
                with self.subTest(settings=settings, platform=platform), patch.object(sys, "platform", platform), \
                        patch.object(desktop, "launch") as launch, \
                        patch.object(main, "load_config", side_effect=AssertionError):
                    self.put("settings", settings)
                    self.assertEqual(main.entry(["open"], data=self.data), 0)
                    self.assertEqual(launch.call_args_list, expected)
                    launch.reset_mock()
                    with health.hold(self.data / health.TRAY_LOCK):              # it runs: only the windows
                        self.assertEqual(main.entry(["open"], data=self.data), 0)
                        launch.assert_called_once_with("drawer", wait=True)
                    self.assertEqual(health.read(self.data / "settings.json"), settings)

    def test_open_with_windows_that_have_lost_their_tray_shows_them_and_starts_one(self):
        # They are still finishing something after Dot Bridge was quit, or the tray has crashed (macOS).
        self.tray_lock.close()
        for platform in ("win32", "darwin"):
            for shown, expected, result in (
                    (True, [call("tray")], "focused"), (False, [call("tray")], "focus_failed"),
                    (None, [call("tray-open")] if platform == "win32" else [call("tray"), call("drawer", wait=True)],
                     "queued")):                                                 # None: they are just closing
                with self.subTest(platform=platform, shown=shown), patch.object(sys, "platform", platform), \
                        FileLock(self.data / "ui.lock", None), patch.object(desktop, "launch") as launch, \
                        patch.object(desktop, "focus_review", return_value=shown) as focus:
                    desktop.open_review(self.data, "open")
                    focus.assert_called_once_with(self.data, started_ms=ANY, action="show")   # never put away
                    self.assertEqual(launch.call_args_list, expected)
                    self.assertEqual(self.opened()[-1]["result"], result)

    def test_opening_it_again_while_it_starts_does_not_put_the_sidebar_away(self):
        with FileLock(self.data / "ui.lock", None), patch.object(desktop, "launch") as launch, \
                patch.object(desktop, "focus_review", return_value=True) as focus, \
                patch.object(desktop.time, "time", side_effect=lambda: self.clock.wall):
            core.Tray(self.data, 12345)
            for seconds, again in ((0, {"action": "show"}), (desktop.STARTING - 1, {"action": "show"}), (1, {}), (-60, {})):
                self.clock.wall += seconds
                desktop.open_review(self.data, "open")
                focus.assert_called_once_with(self.data, started_ms=ANY, **({"action": "show"} if sys.platform == "win32" else again))
                focus.reset_mock()
            self.clock.wall += 60
            desktop.open_review(self.data, "click")              # on the icon itself it is a switch from the start
            focus.assert_called_once_with(self.data, started_ms=ANY)
            focus.reset_mock()
            core.Tray(self.data, 12345).act("show")               # a double click: never put away
            focus.assert_called_once_with(self.data, started_ms=ANY, action="show")
            focus.reset_mock()
            core.Tray(self.data, 12345).act("key")                # Enter on the icon: so too, and it opens Dot Bridge
            focus.assert_called_once_with(self.data, started_ms=ANY, action="show", opens=True)
            focus.reset_mock()
            desktop.open_review(self.data, "show", panel="update")  # with what it shows on top
            focus.assert_called_once_with(self.data, started_ms=ANY, action="show", panel="update")
            focus.reset_mock()
            desktop.open_review(self.data, "notice", panel="notices")   # a balloon opens Dot Bridge as well
            focus.assert_called_once_with(self.data, started_ms=ANY, action="show", panel="notices", opens=True)
            for broken in (5, {}, {"wall": "now"}):
                self.put("tray", {"anchor": broken})
                desktop.open_review(self.data, "open")
            launch.assert_not_called()

    def test_a_clicked_balloon_and_the_update_check_show_what_they_are_about(self):
        from swall import notices
        store, tray = Store(self.data), self.tray()
        with patch.object(desktop, "open_review") as opened, patch.object(tray, "refresh") as refreshed:
            tray.act("notice")                                     # no balloon yet
            opened.assert_not_called()
            for repo, kind, panel in (({"key": "o/chat", "label": "chat"}, "member_joined", "notices"),
                                      ({"key": "", "label": "Dot Bridge"}, "update", "update"),   # a new version
                                      ({"key": "o/chat", "label": "chat"}, "update", "notices")):  # a protocol update
                with self.subTest(kind=kind, panel=panel):
                    with store.edit() as state:
                        notices.add(store, state, repo, kind, "text")
                    self.assertIsNotNone(tray.group_notice())
                    tray.act("notice")
                    opened.assert_called_once_with(self.data, "notice", panel=panel)   # shown, and it opens Dot Bridge
                    refreshed.assert_called_once_with(acknowledge=True)   # in sight: it stops blinking, as on a click
                    opened.reset_mock()
                    refreshed.reset_mock()
                    tray.act("notice")                             # that balloon has gone
                    opened.assert_not_called()
                    refreshed.assert_not_called()
            (self.data.parent / "config.json").write_text("{}", "utf-8")
            with patch("swall.updates.check") as check:            # the menu's "Check for updates"
                for result in (None, OSError("offline")):
                    check.side_effect = result
                    core._check_updates(self.data)
                    check.assert_called_once_with(ANY, {}, manual=True)
                    # Open or kept open, with what it has found on top: never put away.
                    opened.assert_called_once_with(self.data, "show", panel="update")
                    check.reset_mock()
                    opened.reset_mock()

    def test_a_request_to_show_carries_its_panel(self):
        with FileLock(self.data / "ui.lock", None):
            owner = health.read(self.data / "ui.lock")
            self.assertTrue(desktop.queue_ui_request(self.data, owner, "show", panel="notices", opens=True))
            self.assertTrue(desktop.queue_ui_request(self.data, owner, "show"))
        requests = [json.loads(p.read_text("utf-8")) for p in sorted((self.data / "ui-requests").glob("*.json"))]
        self.assertEqual([(r["action"], r.get("panel"), r.get("opens")) for r in requests],
                         [("show", "notices", True), ("show", None, None)])

    def opened(self):
        return [json.loads(line) for path in sorted((self.data / "logs").glob("*.log"))
                for line in path.read_text("utf-8").splitlines() if json.loads(line)["event"] == "托盘打开"]

    def test_the_completed_wizard_shows_the_sidebar_and_starts_dot_bridge(self):
        with patch.object(desktop, "launch") as launch, patch.object(desktop, "focus_review", return_value=True) as focus:
            with FileLock(self.data / "ui.lock", None):
                desktop.open_review(self.data, "setup")
            focus.assert_called_once_with(self.data, started_ms=ANY, action="show")
            launch.assert_not_called()
            self.tray_lock.close()
            with patch.object(sys, "platform", "win32"):
                desktop.open_review(self.data, "setup")
            launch.assert_called_once_with("tray-open")

    def test_all_manual_entries_open_drawer_regardless_of_saved_mode_or_blink(self):
        tray = self.tray()
        with patch.object(desktop, "launch") as launch:
            for mode in (None, "popup", "client", "invalid"):
                with self.subTest(mode=mode):
                    self.put("settings", {"window_mode": mode} if mode is not None else {})
                    tray.act("click")
                    self.assertEqual(main.entry(["open"], data=self.data), 0)
                    self.assertEqual(self.windows(launch), [call("drawer", wait=True)] * 2)
                    launch.reset_mock()
            self.put("settings", {"window_mode": "client"})
            self.put("state", {"tray_letters": [self.key]})
            tray.refresh()
            tray.blink()
            tray.act("click")
            tray.act("open")
            self.assertEqual(self.windows(launch), [call("drawer", wait=True)] * 2)

    def test_open_log_records_each_trigger_and_outcome_without_private_details(self):
        tray = self.tray()
        self.put("settings", {"window_mode": "client"})
        self.put("state", {"tray_letters": [self.key]})
        tray.refresh()
        with patch.object(desktop, "launch") as launch:
            core.open_dotbridge(self.data)  # Desktop entry remembers the mode even while the icon blinks.
            tray.act("click")
            with FileLock(self.data / "ui.lock", None), patch.object(desktop, "focus_review", side_effect=[True, False]):
                tray.act("open")
                core.open_dotbridge(self.data)
            launch.side_effect = OSError("private path to letter")
            with self.assertRaises(OSError):
                tray.act("click")
        events = []
        for path in sorted((self.data / "logs").glob("*.log")):
            for line in path.read_text("utf-8").splitlines():
                record = json.loads(line)
                self.assertEqual(datetime.fromisoformat(record.pop("time")).date().isoformat(), path.stem)
                self.assertEqual(record.pop("event"), "托盘打开")
                self.assertEqual(set(record), {"trigger", "blinking", "mode", "result"})
                self.assertIsInstance(record["blinking"], bool)
                events.append((record["trigger"], record["blinking"], record["mode"], record["result"]))
        self.assertEqual(events, [("open", True, "drawer", "launched"), ("click", True, "drawer", "launched"),
                                  ("menu", False, "drawer", "focused"), ("open", False, "drawer", "focus_failed"),
                                  ("click", False, "drawer", "launch_failed")])

    def test_logging_failure_does_not_cancel_a_click_or_hide_a_launch_failure(self):
        tray = self.tray()
        with patch.object(Store, "log_event", side_effect=PermissionError), patch.object(desktop, "launch") as launch:
            tray.act("click")
            self.assertEqual(self.windows(launch), [call("drawer", wait=True)])
            launch.side_effect = FileNotFoundError("missing interpreter")
            with self.assertRaisesRegex(FileNotFoundError, "missing interpreter"):
                tray.act("open")

    def test_scan_passes_focus_to_new_shell_even_when_client_is_saved(self):
        from swall.scan import launch_ui
        self.put("settings", {"window_mode": "client"})
        # A scan run by hand after the tray has crashed brings it as well: on Windows its process has the windows.
        self.tray()
        for running, platform, expected in ((True, "win32", ["ui"]), (True, "darwin", ["ui"]),
                                            (False, "win32", ["tray"]), (False, "darwin", ["tray", "ui"])):
            if not running:
                self.tray_lock.close()
            with self.subTest(running=running, platform=platform), patch.object(sys, "platform", platform), \
                    patch.object(desktop, "ROOT", self.data.parent), patch.object(subprocess, "Popen") as popen:
                child = launch_ui(["chat", "new.md"])
                if platform == "win32":
                    popen.assert_not_called()
                    continue
                self.assertIs(child, popen.return_value.wait.return_value)
                self.assertEqual(json.loads(popen.call_args.kwargs["env"][desktop.SCAN_FOCUS]), ["chat", "new.md"])
                self.assertEqual([started.args[0][2:] for started in popen.call_args_list],
                                 [[str(self.data.parent / "main.py"), command] for command in expected])
                for started in popen.call_args_list:               # somebody waits for what it shows: no scan to call off
                    self.assertNotIn(desktop.UNASKED_SCAN, started.kwargs["env"])

    def test_click_menu_and_dotbridge_focus_an_existing_window_even_if_activation_is_denied(self):
        tray = self.tray()
        with FileLock(self.data / "ui.lock", None), \
                patch.object(desktop, "launch") as launch, patch.object(desktop, "focus_review") as focus:
            for success in (True, False):
                focus.return_value = success
                self.put("state", {"tray_letters": [self.key]})
                tray.refresh()
                tray.act("click")
                self.assertFalse(tray.blinking)
                tray.act("open")
                self.assertEqual(main.entry(["open"], data=self.data), 0)
                self.assertEqual(focus.call_args_list, [call(self.data, started_ms=ANY)] * 2 +
                                 [call(self.data, started_ms=ANY, **({"action": "show"} if sys.platform == "win32" else {}))])
                focus.reset_mock()
            self.assertEqual(self.windows(launch), [])

    def test_click_queues_wait_launch_when_shell_is_closing(self):
        tray = self.tray()
        with FileLock(self.data / "ui.lock", None), \
                patch.object(desktop, "launch") as launch, \
                patch.object(desktop, "focus_review", return_value=None):
            tray.act("click")
        self.assertEqual(self.windows(launch), [call("drawer", wait=True)])
        events = [json.loads(line) for p in sorted((self.data / "logs").glob("*.log"))
                  for line in p.read_text("utf-8").splitlines() if json.loads(line).get("event") == "托盘打开"]
        self.assertEqual(events[-1]["result"], "queued")

    def test_focus_validates_live_local_owner_and_unchanged_lock(self):
        lock = self.data / "ui.lock"
        record = {"pid": 1234, "token": "held"}
        for platform, native in (("win32", "_focus_windows"), ("darwin", "_focus_mac")):
            with self.subTest(platform=platform), patch.object(sys, "platform", platform), \
                    patch.object(health, "alive") as alive, patch.object(desktop, "_owns_review") as owns, \
                    patch.object(desktop, native, return_value=True) as focus:
                lock.unlink(missing_ok=True)
                self.assertFalse(desktop.focus_review(self.data))
                write_json(lock, {"pid": True})
                self.assertFalse(desktop.focus_review(self.data))
                alive.assert_not_called()
                write_json(lock, record)
                alive.return_value = False
                self.assertFalse(desktop.focus_review(self.data))
                alive.assert_called_once_with(record)
                owns.assert_not_called()
                alive.return_value = True
                owns.return_value = False
                self.assertFalse(desktop.focus_review(self.data))
                owns.assert_called_once_with(self.data.parent, 1234)
                focus.assert_not_called()
                owns.return_value = True
                self.assertIs(desktop.focus_review(self.data), True)
                focus.assert_called_once_with(1234)
                focus.reset_mock()
                # The lock changed while its process was being checked: somebody else's windows by now, or none.
                with patch.object(health, "read", side_effect=[record, dict(record, token="replaced")]):
                    self.assertIs(desktop.focus_review(self.data), False)
                for gone in (None, dict(record, closing=True)):
                    with patch.object(health, "read", side_effect=[record, gone]):
                        self.assertIsNone(desktop.focus_review(self.data))   # a new window can be opened
                focus.assert_not_called()

    def test_mac_click_reads_what_is_in_sight_before_it_activates_the_windows(self):
        write_json(self.data / "ui.lock", {"pid": 1234, "token": "held"})
        for seen in (True, False, None):
            order = []
            with self.subTest(seen=seen), patch.object(sys, "platform", "darwin"), \
                    patch.object(health, "alive", return_value=True), patch.object(desktop, "_owns_review", return_value=True), \
                    patch.object(desktop, "_mac_in_sight", side_effect=lambda pid: order.append("look") or seen), \
                    patch.object(desktop, "_focus_mac", side_effect=lambda pid: order.append("activate")):
                self.assertIs(desktop.focus_review(self.data), True)
                self.assertEqual(order, ["look", "activate"])
                path, = (self.data / "ui-requests").glob("*.json")
                self.assertIs(health.read(path).get("in_sight"), seen)
                path.unlink()

    def test_in_sight_counts_only_visible_windows_of_that_process(self):
        quartz = Mock(kCGWindowListOptionOnScreenOnly=1, kCGWindowListExcludeDesktopElements=16)
        with patch.dict(sys.modules, Quartz=quartz):
            for rows, seen in (([], False), (None, None), ([{"kCGWindowOwnerPID": 1, "kCGWindowAlpha": 1}], False),
                               ([{"kCGWindowOwnerPID": 1234, "kCGWindowAlpha": 0}], False),
                               ([{"kCGWindowOwnerPID": 1234, "kCGWindowAlpha": 1}], True)):
                quartz.CGWindowListCopyWindowInfo.return_value = rows
                self.assertIs(desktop._mac_in_sight(1234), seen)
            quartz.CGWindowListCopyWindowInfo.side_effect = RuntimeError
            self.assertIsNone(desktop._mac_in_sight(1234))

    def test_focus_uses_read_only_installer_matcher_on_each_platform(self):
        root = self.data.parent
        for system in ("win32", "darwin"):
            with self.subTest(system=system), patch.object(sys, "platform", system), \
                    patch.dict(core.os.environ, SystemRoot=str(root)), patch.object(subprocess, "run") as run:
                for code in (0, 1):
                    run.return_value.returncode = code
                    self.assertIs(desktop._owns_review(root, 1234), code == 0)
                    argv, = run.call_args.args
                    if system == "win32":
                        self.assertEqual(argv[argv.index("-File") + 1:], [str(desktop.ROOT / "swall/tray/startup_windows.ps1"),
                                         "-Operation", "owns-review", "-Root", str(root), "-ReviewPid", "1234"])
                    else:
                        self.assertEqual(argv, ["/bin/bash", str(desktop.ROOT / "install_mac.sh"),
                                                "--owns-review", str(root), "1234"])

    @unittest.skipUnless(sys.platform == "win32", "resident WebView2 host")
    def test_tray_warms_under_ui_lock_and_respects_existing_owner(self):
        from swall.tray import win
        stop_icon = Event()
        tray = self.tray()

        def shell(config, store, token, focus, resident, config_path=None):
            try:
                self.assertTrue(resident.tray.scheduler.thread.is_alive())
                # 常驻窗口要能看到命令行增删的群组，必须拿到配置文件路径。
                self.assertEqual(config_path, main.ROOT / "config.json")
                self.assertEqual(health.read(self.data / "ui.lock")["token"], token)
                self.assertEqual(store.data, self.data)
                self.assertIsNone(focus)
                self.assertFalse(resident.open_on_start)
            finally:
                stop_icon.set()

        with patch.object(win, "_run_icon", side_effect=lambda *args: stop_icon.wait(3)) as icon, \
                patch.object(desktop, "launch") as launch, patch.dict(desktop.os.environ, {desktop.TRAY_OPEN: ""}), patch.object(main, "load_config", return_value={}), \
                patch("swall.webui._run_locked", side_effect=shell) as start:
            win.run(tray, Mock())
            self.assertIsNone(tray.error)
            start.assert_called_once()
            with FileLock(self.data / "ui.lock", None), patch.object(webui, "_UI_OPEN_WAIT", 0):
                win.run(tray, Mock())
                self.assertEqual(tray.error, "ui.lock")
            icon.assert_called_once()
            start.assert_called_once()

    @unittest.skipUnless(sys.platform == "win32", "resident WebView2 host")
    def test_what_the_tray_was_started_for_is_not_handed_on(self):
        # An update in the app starts its helper from this process, and the helper starts the next tray: that one must
        # not open the sidebar or an old letter because this one did.
        from swall.tray import win
        seen, tray = [], self.tray()

        def shell(config, store, token, focus, resident, config_path=None):
            seen.append((focus, resident.open_on_start, {desktop.TRAY_OPEN, desktop.SCAN_FOCUS} & os.environ.keys()))
            over.set()

        for start, expected in (({desktop.TRAY_OPEN: "1"}, (None, True, set())),
                                ({desktop.SCAN_FOCUS: '["chat", "new.md"]'}, ('["chat", "new.md"]', False, set()))):
            over = Event()
            with patch.object(win, "_run_icon", side_effect=lambda *args: over.wait(5)), patch.object(desktop, "launch"), \
                    patch.dict(os.environ, start), patch.object(main, "load_config", return_value={}), \
                    patch("swall.webui._run_locked", side_effect=shell):
                win.run(tray, Mock())
            self.assertIsNone(tray.error)
            self.assertEqual(seen, [expected])
            seen.clear()

    @unittest.skipUnless(sys.platform == "win32", "named wake event")
    def test_published_ui_request_wakes_its_owner(self):
        from swall.tray.win_wake import listener
        with FileLock(self.data / "ui.lock", None) as lock, listener(lock.token) as wait:
            owner = health.read(lock.path)
            self.assertTrue(desktop.queue_ui_request(self.data, owner, "toggle", started_ms=123))
            self.assertEqual(wait(0), 0)
            self.assertNotEqual(wait(0), 0)
            request, = (self.data / "ui-requests").glob("*.json")
            self.assertEqual(health.read(request)["started_ms"], 123)

    @unittest.skipUnless(sys.platform == "win32", "Windows callbacks, no interactive desktop needed")
    def test_hidden_drawer_receives_hotkey_even_if_foreground_grant_is_denied(self):
        user = Mock()
        user.AllowSetForegroundWindow.return_value = False
        record = {"pid": 1234, "token": "owner"}
        write_json(self.data / "ui.lock", record)
        with patch("ctypes.WinDLL", return_value=user), patch.object(health, "alive", return_value=True), \
                patch.object(desktop, "_owns_review", return_value=True):
            self.assertTrue(desktop.focus_review(self.data))
            user.AllowSetForegroundWindow.assert_called_once_with(1234)
            user.EnumWindows.assert_not_called()
            requests = list((self.data / "ui-requests").glob("*.json"))
            self.assertEqual([health.read(p)["action"] for p in requests], ["toggle"])
            write_json(self.data / "ui.lock", dict(record, closing=True))
            self.assertIsNone(desktop.focus_review(self.data))
            self.assertEqual(list((self.data / "ui-requests").glob("*.json")), requests)

    def test_mac_focus_activates_matching_running_application(self):
        cocoa = Mock()
        app = cocoa.NSRunningApplication.runningApplicationWithProcessIdentifier_
        with patch.dict(sys.modules, AppKit=cocoa):
            app.return_value.activateWithOptions_.return_value = True
            self.assertIs(desktop._focus_mac(1234), True)
            app.assert_called_once_with(1234)
            app.return_value.activateWithOptions_.assert_called_once_with(cocoa.NSApplicationActivateIgnoringOtherApps)
            app.return_value = None
            self.assertIs(desktop._focus_mac(1234), False)

    def test_cli_uses_installed_control_script_and_quitting_keeps_startup(self):
        root = self.data.parent
        for system in ("darwin", "win32"):
            with self.subTest(system=system), patch.object(core.sys, "platform", system), \
                    patch.dict(core.os.environ, SystemRoot=str(root)), patch.object(subprocess, "run") as run, \
                    patch.object(main, "load_config", side_effect=AssertionError):
                for operation in ("enable", "disable"):
                    self.assertEqual(main.entry(["tray", "--" + operation], data=self.data), 0)
                    argv, = run.call_args.args
                    if system == "darwin":
                        self.assertEqual(argv, ["/bin/bash", str(root / "install_mac.sh"), "--tray-control", operation])
                    else:
                        self.assertEqual(argv[argv.index("-File") + 1:],
                                         [str(root / "swall/tray/startup_windows.ps1"),
                                          "-Operation", operation, "-Root", str(root)])
                    self.assertTrue(run.call_args.kwargs["check"])
        self.tray_lock.close()
        with patch.object(core, "configure_startup") as configure:
            with patch.object(core, "_platform") as native:
                self.assertEqual(main.entry(["tray"], data=self.data), 0)
                native.return_value.run.assert_called_once()
            configure.assert_not_called()
            self.tray().act("quit")
            configure.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Win32 event")
    def test_wake_previous_review_window_during_upgrade(self):
        from swall.tray import win_wake
        with patch.object(win_wake, "kernel") as kernel:
            kernel.OpenEventW.side_effect = [None, 17]
            win_wake.signal("token")
            self.assertEqual(kernel.OpenEventW.call_args_list, [
                call(2, False, "Local\\DotBridge.UI.token"), call(2, False, "Local\\Sage.UI.token")])
            kernel.SetEvent.assert_called_once_with(17)
            kernel.CloseHandle.assert_called_once_with(17)

    def test_close_manual_copy_without_a_login_item_persists_preference(self):
        self.put("settings", {"language": "ja", "tray_enabled": True})
        with patch.object(subprocess, "run", side_effect=AssertionError), \
                patch.object(subprocess, "Popen", side_effect=AssertionError):
            self.tray().act("quit")
        self.assertEqual(health.read(self.data / "settings.json"), {"language": "ja", "tray_enabled": True})

    def test_native_startup_error_reaches_caller(self):
        problem = subprocess.CalledProcessError(1, ["helper"], stderr="登录任务已被占用".encode())
        with patch.object(sys, "platform", "darwin"), patch.object(subprocess, "run", side_effect=problem):
            with self.assertRaisesRegex(RuntimeError, "登录任务已被占用"):
                core.configure_startup(self.data, "enable")

    def test_one_shot_tray_starts_installed_entry_detached(self):
        with patch.object(subprocess, "Popen") as popen:
            desktop.launch("tray")
        argv, = popen.call_args.args
        self.assertEqual(argv[1:], ["-I", str(desktop.ROOT / "main.py"), "tray"] +
                         (["--autostart"] if sys.platform == "win32" else []))
        self.assertEqual(popen.call_args.kwargs["cwd"], desktop.ROOT)
        self.assertEqual(popen.call_args.kwargs["start_new_session"], sys.platform != "win32")

    def test_fresh_tray_entry_never_imports_review_scan_or_gui_in_core(self):
        # Run real CLI dispatch with the platform adapter replaced at its import
        # boundary. unittest discovery in this process already imported the UI.
        self.tray_lock.close()
        script = """
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
before = set(sys.modules)
import main
blocked = {"swall.scan", "swall.analyze", "swall.webui", "webview",
           "swall.tray.win", "swall.tray.mac", "AppKit", "objc"}
# On a Mac the display language is asked of the system through objc, where none is saved yet: that is no part of this.
with patch("swall.i18n._mac_preferred_languages", return_value=["en"]), patch("swall.tray.core._platform") as platform:
    assert main.entry(["tray"], data=Path(sys.argv[2])) == 0
    platform.assert_called_once()
loaded = set(sys.modules) - before
assert not blocked.intersection(loaded), blocked.intersection(loaded)
"""
        log = self.data.parent / "entry.out"
        code = proc.run_bounded([*proc.PYTHON, "-c", script, desktop.ROOT, self.data], 15, log)
        self.assertEqual(code, 0, log.read_text(encoding="utf-8", errors="replace"))

    def test_icon_priority_and_tooltip_use_the_cli_verdict_including_stale_counts(self):
        self.body["notes"]["analysis_errors"] = 2
        self.put("health", self.body)
        tray = self.tray()
        self.assertEqual(tray.visible_icon, "normal")
        self.body["attention"].update(letters=1, warnings=2, run="older")
        self.put("health", self.body)
        tray.refresh()
        self.assertEqual(tray.visible_icon, "normal")
        now = self.clock()
        line = verdict.first_line(verdict.one_shot(self.data, now), now)
        self.assertEqual(tray.tooltip, line + "待审 3 封。")         # no state yet: the last scan's count
        self.put("state", {"tray_letters": [self.key]})
        self.queue(self.key)
        tray.refresh()
        tray.blink()
        self.assertEqual(tray.visible_icon, "blank")
        self.body["streak"]["failed"] = health.K_RUN
        self.body["last_end"]["result"] = "failed"
        self.put("health", self.body)
        tray.refresh()
        self.assertEqual(tray.visible_icon, "blank")   # from before this tray came: the first scan will tell
        self.body["last_end"]["at"] = self.clock()
        self.put("health", self.body)
        tray.refresh()
        tray.blink()
        self.assertEqual(tray.visible_icon, "red")
        self.assertFalse(tray.blinking)
        line = verdict.first_line(verdict.one_shot(self.data, now), now)
        self.assertEqual(tray.tooltip, line + "待审 1 封。")         # what waits now, as the state says it
        (self.data / "health.json").unlink()
        self.clock.reboot(awake=1)
        self.put("state", {})
        tray.refresh()
        self.assertIn("正在确认", tray.tooltip)
        self.assertEqual(tray.visible_icon, "normal")

    def test_tooltip_passes_the_saved_language_to_its_text(self):
        self.body["attention"].update(letters=1, warnings=2, run="older")
        self.put("health", self.body)
        self.put("settings", {"language": "ja"})
        tray = self.tray()
        now = self.clock()
        result = verdict.one_shot(self.data, now)
        with patch.object(verdict, "first_line", wraps=verdict.first_line) as first:
            tray.refresh()
            self.assertEqual(first.call_args.kwargs["lang"], "ja")
            self.assertEqual(tray.tooltip, verdict.first_line(result, now, lang="ja") + "レビュー待ち 3 件。")
            tray.refresh(lang="en")
            self.assertEqual(first.call_args.kwargs["lang"], "en")
            self.assertEqual(tray.tooltip, verdict.first_line(result, now, lang="en") + " 3 to review.")
            self.put("settings", {"language": "fr"})
            tray.refresh()
            self.assertEqual(first.call_args.kwargs["lang"], "zh")
        self.assertEqual(tray.tooltip, verdict.first_line(result, now) + "待审 3 封。")

    def test_tooltip_is_cut_only_in_the_windows_notification_area(self):
        self.body["attention"].update(letters=1, warnings=2, run="older")
        self.put("health", self.body)
        self.put("settings", {"language": "en"})
        tray = self.tray()
        line = "Safety wall: " + "x" * 200
        cut = "3 to review. " + line[:core.TOOLTIP_LIMIT - len("3 to review. ") - 1] + "…"
        with patch.object(verdict, "first_line", return_value=line):
            for platform, expected in (("darwin", line + " 3 to review."), ("win32", cut)):
                with self.subTest(platform=platform), patch.object(core, "sys", SimpleNamespace(platform=platform)):
                    tray.refresh()
                    self.assertEqual(tray.tooltip, expected)
        self.assertEqual(len(cut), core.TOOLTIP_LIMIT)
        self.assertEqual(core.tooltip(line, 3, "en", None), line + " 3 to review.")
        self.assertEqual(core.tooltip(line, 0, "en", None), line)

    def test_blinking_follows_identities_click_clear_and_restart(self):
        self.body["attention"].update(letters=1)
        self.put("health", self.body)
        self.put("state", {"tray_letters": [self.key]})
        tray = self.tray()
        self.assertTrue(tray.blinking)
        self.assertEqual(tray.visible_icon, "normal")
        tray.blink()
        self.assertEqual(tray.visible_icon, "blank")
        tray.blink()
        self.assertEqual(tray.visible_icon, "normal")
        tray.blink()
        with patch.object(desktop, "launch") as launch:
            tray.act("click")  # Even the transparent half of the blink opens review.
            self.assertEqual(self.windows(launch), [call("drawer", wait=True)])
            launch.reset_mock()
            tray.act("click")
            self.assertEqual(self.windows(launch), [call("drawer", wait=True)])
        self.assertEqual(self.record()["seen"], [self.key])
        tray.blink()
        self.assertEqual(tray.visible_icon, "normal")
        tray.act("quit")
        tray.leave()
        (self.data / "state.json").write_text("{", encoding="ascii")
        tray = self.tray()
        self.put("state", {"tray_letters": [self.key]})
        tray.refresh()
        self.assertFalse(tray.blinking)
        self.assertEqual(tray.visible_icon, "normal")
        key2 = Store.key("chat", "one.md", "updated")
        self.put("state", {"tray_letters": [key2]})
        tray.refresh()
        self.assertTrue(tray.blinking)
        with patch.object(desktop, "launch"):
            tray.act("open")
        self.assertFalse(tray.blinking)
        self.assertEqual(self.record()["seen"], [key2])
        self.put("state", {"tray_letters": [key2], "repos": {"chat": {
            "pending_warnings": ["config.ini"], "last_sha": "abc"}}})
        tray.refresh()
        self.assertTrue(tray.blinking)
        tray.blink()
        self.assertEqual(tray.visible_icon, "blank")
        self.put("state", {"tray_letters": [key2], "handled": {key2: "ignored"}})
        tray.refresh()
        self.assertFalse(tray.blinking)
        self.assertEqual(self.record()["seen"], [])
        tray.blink()
        self.assertEqual(tray.visible_icon, "normal")  # last scan's count is still positive

    def test_a_letter_unread_here_by_hand_is_counted_but_does_not_blink(self):
        self.body["attention"].update(letters=1)
        self.put("health", self.body)
        self.put("state", {"tray_letters": [self.key]})
        tray = self.tray()
        self.assertTrue(tray.blinking)                             # waiting as such
        self.put("state", {"tray_letters": [self.key],
                           "local_unread": {self.key: {"at": 1.0, "status": "marked_read"}}})
        self.queue(self.key)
        tray.refresh()
        self.assertFalse(tray.blinking)                            # the user marked it so: still counted
        self.assertIn("待审 1 封", tray.tooltip)

    def test_before_first_upgraded_scan_only_still_pending_legacy_keys_blink(self):
        old = Store.key("chat", "done.md", "done")
        retired = Store.key("warning", "chat", "old.ini", "aaa")
        current = Store.key("warning", "chat", "new.ini", "bbb")
        self.put("state", {"last_ui_launch": {"attention": [self.key, old, retired]},
                           "handled": {old: "replied"},
                           "repos": {"chat": {"pending_warnings": ["new.ini"], "last_sha": "bbb"}}})
        tray = self.tray()
        self.assertEqual(tray.current, {self.key, current})
        self.assertTrue(tray.blinking)

    def test_entry_without_config_writes_healthy_compatible_record_under_one_lock(self):
        self.tray_lock.close()
        (self.data / "tray.lock").unlink()
        (self.data / "setup.json").unlink()
        wall = self.clock.wall
        self.put("tray", {"starts": [wall - health.STARTS_WINDOW, wall - 3, wall + 1],
                          "future_schema_field": 42})
        (self.data.parent / "installed_commit.txt").write_text("abcdef0", encoding="ascii")

        def native(tray, bell):
            self.assertFalse(self.record()["icon_ok"])
            self.assertEqual(tray.port, bell.address[1])
            self.assertEqual(self.record()["port"], bell.address[1])
            self.assertGreater(tray.port, 0)
            self.assertEqual(bell.address[0], "127.0.0.1")
            tray.set_icon_ok(True)
            self.assertEqual(verdict.tray_status(self.data, self.clock()), [])
            self.clock.advance(60)
            record = self.record()
            record["another_writer"] = True
            self.put("tray", record)
            tray.refresh()
            saved = self.record()
            self.assertEqual(saved, dict(record, last_check=self.clock()))
            self.assertEqual((saved["status"], saved["code"], saved["starts"], saved["icon_ok"],
                              saved["future_schema_field"]), ("ok", "abcdef0", [wall - 3, wall], True, 42))
            self.assertIsNone(health.hold(self.data / health.TRAY_LOCK))
            before = (self.data / "tray.json").stat().st_mtime_ns
            self.assertEqual(core.run(self.data), 0)
            self.assertEqual((self.data / "tray.json").stat().st_mtime_ns, before)
            self.assertEqual(self.record(), saved)

        with patch.object(core, "_platform", return_value=Mock(run=native)), \
                patch.object(main, "load_config", side_effect=AssertionError("tray read config")):
            self.assertEqual(main.entry(["tray"], data=self.data), 0)
        self.assertFalse(health.lock_held(self.data / health.TRAY_LOCK))
        self.assertNotIn("port", self.record())
        self.assertEqual({p.name for p in self.data.iterdir()}, {"health.json", "tray.json", "tray.lock"})

    def test_import_failure_keeps_reason_and_releases_lock(self):
        self.tray_lock.close()
        with patch.object(core, "_platform", side_effect=ImportError("x" * 300)):
            self.assertNotEqual(core.run(self.data), 0)
        self.assertEqual(self.record()["status"], "import_error")
        self.assertEqual(self.record()["error"], "x" * 200)
        self.assertFalse(self.record()["icon_ok"])
        self.assertFalse(health.lock_held(self.data / health.TRAY_LOCK))

    def test_the_start_puts_the_hooks_right_beside_the_icon(self):
        # When the resident starts (Windows and macOS both come here), the working folders' hooks are put as they
        # should be (core._reform_hooks: hooks.startup, the shell Claude Code would run them in, a moved portable
        # folder), in a thread of its own: under way while the icon runs, not holding it up.
        self.tray_lock.close()
        started = Event()

        def native(tray, bell):
            self.assertTrue(started.wait(30))

        with patch.object(core, "_reform_hooks", side_effect=lambda data: started.set()) as reform, \
                patch.object(core, "_platform", return_value=Mock(run=native)):
            self.assertEqual(core.run(self.data), 0)
        reform.assert_called_once_with(self.data)

    def test_mac_blink_keeps_square_status_item_and_clears_its_image(self):
        # Exercise the native callbacks without requiring AppKit or a menu bar.
        cocoa, foundation = Mock(), Mock()
        foundation.NSObject = object
        cocoa.NSEventMaskLeftMouseUp, cocoa.NSEventMaskRightMouseUp = 1 << 4, 1 << 6
        decorators = SimpleNamespace(python_method=lambda method: method, IBAction=lambda method: method)
        spec = importlib.util.spec_from_file_location("swall.tray.mac", Path(core.__file__).with_name("mac.py"))
        mac = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, AppKit=cocoa, Foundation=foundation, objc=decorators):
            spec.loader.exec_module(mac)
        controller = mac.DotBridgeTrayController()
        controller.timer = Mock()
        bar = cocoa.NSStatusBar.systemStatusBar.return_value
        button = bar.statusItemWithLength_.return_value.button.return_value
        self.put("state", {"tray_letters": [self.key]})
        tray = self.tray()

        def blink_twice():
            controller.blink_(None)
            controller.blink_(None)
            self.assertEqual(button.setImage_.call_args_list, [call("normal"), call(None), call("normal")])
            bar.removeStatusItem_.assert_not_called()
            event = cocoa.NSApplication.sharedApplication.return_value.currentEvent.return_value
            event.type.return_value = cocoa.NSEventTypeLeftMouseUp
            event.modifierFlags.return_value = cocoa.NSEventModifierFlagControl = 0
            with patch.object(desktop, "launch") as launch:
                controller.clicked_(button)
                controller.clicked_(button)
                controller.choose_(Mock(representedObject=Mock(return_value="open")))
            self.assertEqual(self.windows(launch), [call("drawer", wait=True)] * 3)

        cocoa.NSApplication.sharedApplication.return_value.run.side_effect = blink_twice
        with patch.object(mac, "DotBridgeTrayController") as factory, patch.object(mac, "template", side_effect=str) as template:
            factory.alloc.return_value.init.return_value = controller
            with patch.object(desktop, "launch") as launch:
                mac.run(tray, Mock())
            launch.assert_called_once_with("scan", run_id=ANY)   # opened: it scans first
        self.assertCountEqual(template.call_args_list, [call("normal"), call("red")])
        bar.statusItemWithLength_.assert_called_once_with(cocoa.NSSquareStatusItemLength)
        controller.timer.assert_any_call(0.5, "blink:")

    @unittest.skipUnless(sys.platform == "win32", "uses Windows ABI, no interactive desktop needed")
    def test_win_shell_recreates_icon_rejudges_on_wake_and_ticks_blink_without_io(self):
        from swall.tray import win

        self.body["attention"].update(letters=1)
        self.put("health", self.body)
        self.put("state", {"tray_letters": [self.key]})
        tray = self.tray()
        tray.refresh = Mock(wraps=tray.refresh)
        user = Mock()
        hwnd, explorer = 123, 0xC019
        user.RegisterWindowMessageW.return_value = explorer
        user.CreateWindowExW.return_value = hwnd
        user.GetSystemMetrics.return_value = 16
        user.LoadImageW.return_value = 555
        shell_calls = []

        def notify(operation, ptr):
            shell_calls.append((operation, ptr._obj.tip))
            return len(shell_calls) > 2  # No notification area at first; Explorer's broadcast adds the icon.

        def messages(*unused):
            proc = user.RegisterClassW.call_args.args[0]._obj.proc
            self.assertFalse(self.record()["icon_ok"])
            proc(hwnd, explorer, 0, 0)
            self.assertTrue(self.record()["icon_ok"])
            self.assertEqual([op for op, _ in shell_calls],
                             [win.NIM_ADD, win.NIM_MODIFY, win.NIM_ADD, win.NIM_SETVERSION])
            proc(hwnd, win.WM_TIMER, win.BLINK, 0)
            self.assertEqual(tray.visible_icon, "blank")
            tray.refresh.assert_not_called()
            proc(hwnd, win.WM_POWERBROADCAST, 18, 0)
            self.assertEqual(proc(hwnd, win.WM_QUERYENDSESSION, 0, 0), 1)
            proc(hwnd, win.WM_ENDSESSION, 0, 0)
            self.assertIsNone(tray.left)
            proc(hwnd, win.WM_WTSSESSION_CHANGE, win.WTS_SESSION_UNLOCK, 0)
            self.assertEqual(tray.scheduler.wake.set.call_count, 2)
            proc(hwnd, win.WM_TIMER, win.CHECK, 0)
            proc(hwnd, win.WM_BELL, 0, 0)
            self.assertEqual(tray.refresh.call_count, 4)
            with patch.object(desktop, "launch") as launch, patch.object(win, "popup", return_value="open"):
                proc(hwnd, win.WM_TRAY, 0, 1 << 16 | win.NIN_SELECT)       # version 4: the icon ID in HIWORD
                proc(hwnd, win.WM_TRAY, 0, 1 << 16 | win.NIN_SELECT)
                proc(hwnd, win.WM_TRAY, 0, 1 << 16 | win.WM_RBUTTONUP)
                proc(hwnd, win.WM_TRAY, 0, 1 << 16 | win.WM_CONTEXTMENU)
                proc(hwnd, win.WM_HOTKEY, win.HOTKEY_ID, 0)
                self.assertEqual(launch.call_args_list, [call("drawer", wait=True)] * 4)
            with patch.object(core, "configure_startup") as configure, patch.object(win, "popup", return_value="quit"):
                proc(hwnd, win.WM_TRAY, 0, 1 << 16 | win.WM_CONTEXTMENU)
                configure.assert_not_called()
                proc(hwnd, win.WM_DESTROY, 0, 0)
                configure.assert_not_called()
            return 0

        user.GetMessageW.side_effect = messages
        bell = Mock()
        bell.start.side_effect = lambda wake: wake()
        tray.scheduler = Mock()
        with patch.object(win, "register_session") as register, patch.object(win, "unregister_session") as unregister, \
                patch.object(win, "user", user), patch.object(win, "notify", notify), \
                patch.object(win, "module_handle", return_value=1), patch.object(desktop, "dark_mode", return_value=True):
            win._run_icon(tray, bell)
            register.assert_called_once_with(hwnd, 0)
            unregister.assert_called_once_with(hwnd)
        self.assertEqual(shell_calls[-1][0], win.NIM_DELETE)
        user.SetTimer.assert_any_call(hwnd, win.BLINK, 500, None)
        user.SetTimer.assert_any_call(hwnd, win.CHECK, 60000, None)
        self.assertEqual([Path(c.args[1]).name for c in user.LoadImageW.call_args_list], ["normal-dark.ico", "blank.ico"])
        self.assertEqual(user.PostMessageW.call_args_list,
                         [call(hwnd, win.WM_BELL, 0, 0), call(hwnd, win.WM_CLOSE, 0, 0)])

    @unittest.skipUnless(sys.platform == "win32", "uses the Windows message loop")
    def test_taskbar_created_while_the_icon_is_still_there_keeps_it_up_to_date(self):
        # Explorer announces TaskbarCreated when it starts again, and also when the display scale changes: then the
        # icon is still there, NIM_ADD fails and NIM_MODIFY works.
        from swall.tray import win
        user, tray = Mock(), self.tray()
        hwnd, explorer = 77, 0xC019
        user.RegisterWindowMessageW.return_value = explorer
        user.CreateWindowExW.return_value = hwnd
        user.LoadImageW.side_effect = lambda _, path, *rest: {"normal.ico": 501, "red.ico": 502}.get(Path(path).name, 503)
        shown = {}

        def notify(operation, ptr):
            there = ptr._obj.id in shown
            if operation == win.NIM_SETVERSION:
                return there
            if operation == win.NIM_ADD and not there or operation == win.NIM_MODIFY and there:
                shown[ptr._obj.id] = (ptr._obj.icon, ptr._obj.tip)
                return True
            return operation == win.NIM_DELETE and shown.pop(ptr._obj.id, None) is not None

        def messages(*args):
            proc = user.RegisterClassW.call_args.args[0]._obj.proc
            self.assertTrue(self.record()["icon_ok"])
            proc(hwnd, explorer, 0, 0)          # the display scale has changed
            self.assertTrue(self.record()["icon_ok"])
            self.assertEqual([c.args[0] for c in calls.call_args_list],
                             [win.NIM_ADD, win.NIM_SETVERSION, win.NIM_ADD, win.NIM_MODIFY, win.NIM_SETVERSION])
            self.body["streak"]["failed"] = health.K_RUN      # the safety wall turns red
            self.body["last_end"].update(result="failed", at=self.clock())
            self.put("health", self.body)
            proc(hwnd, win.WM_BELL, 0, 0)
            self.assertEqual(tray.icon, "red")
            self.assertEqual(shown[1], (502, tray.tooltip))
            self.assertTrue(self.record()["icon_ok"])
            shown.clear()                         # Explorer has started again: the icon is gone
            proc(hwnd, explorer, 0, 0)
            self.assertEqual(shown[1], (502, tray.tooltip))
            proc(hwnd, win.WM_DESTROY, 0, 0)
            return 0

        user.GetMessageW.side_effect = messages
        with patch.object(win, "user", user), patch.object(win, "notify", Mock(side_effect=notify)) as calls, \
                patch.object(win, "module_handle", return_value=1), patch.object(desktop, "dark_mode", return_value=False):
            win._run_icon(tray, Mock())
        self.assertEqual(shown, {})
        self.assertEqual(calls.call_args_list[-2].args[0], win.NIM_SETVERSION)   # also after the second NIM_ADD

    @unittest.skipUnless(sys.platform == "win32", "uses the Windows message loop")
    def test_icon_input_follows_notification_icon_version_4(self):
        from swall.tray import win
        user = Mock()
        hwnd = 77
        user.CreateWindowExW.return_value = hwnd
        user.LoadImageW.return_value = 555
        user.GetDoubleClickTime.return_value = 500
        clock, added, acted, menus, refreshed = [100.0], [], [], [], []

        def run(version4, script, chosen, sidebar_open=False):
            tray, shell = self.tray(), Mock()

            def notify(operation, ptr):
                if operation == win.NIM_ADD:
                    added.append((ptr._obj.flags, ptr._obj.version))
                return version4 if operation == win.NIM_SETVERSION else True

            def popup(owner, entries, at=None):
                menus.append(at)
                return chosen.pop(0)

            def messages(*args):
                proc = user.RegisterClassW.call_args.args[0]._obj.proc

                def tell(*events, wp=0):
                    for event in events:   # version 4: the icon ID comes in HIWORD
                        proc(hwnd, win.WM_TRAY, wp, 1 << 16 | event if version4 else event)
                tell.timer = lambda which: proc(hwnd, win.WM_TIMER, which, 0)
                script(tell, shell)
                proc(hwnd, win.WM_DESTROY, 0, 0)
                return 0

            shell.side_effect = notify
            user.GetMessageW.side_effect = messages
            with patch.object(win, "user", user), patch.object(win, "notify", shell), \
                    patch.object(win, "popup", side_effect=popup), patch.object(win, "time", Mock(monotonic=lambda: clock[0])), \
                    patch.object(win, "module_handle", return_value=1), patch.object(desktop, "dark_mode", return_value=False), \
                    patch.object(tray, "act", side_effect=acted.append), \
                    patch.object(tray, "refresh", side_effect=lambda **options: refreshed.append(options)):
                win._run_icon(tray, Mock(), sidebar_open if callable(sidebar_open) else lambda: sidebar_open)

        def version_4(tell, shell):
            tell(0x201, win.WM_LBUTTONUP, win.NIN_SELECT)                     # a click: NIN_SELECT after the release
            tell(0x201, win.WM_LBUTTONUP, win.NIN_SELECT, win.WM_LBUTTONDBLCLK)
            clock[0] += 0.2
            tell(win.WM_LBUTTONUP, win.NIN_SELECT)                              # the second release of a double click
            self.assertEqual(acted, ["click", "click", "show"])
            tell(win.WM_LBUTTONDBLCLK)
            clock[0] += 0.6                                                     # later than the double click time
            tell(win.NIN_SELECT)
            tell(win.NIN_KEYSELECT, win.NIN_KEYSELECT)                          # Enter on the icon: open, and stay open
            self.assertEqual(acted[3:], ["show", "click", "key", "key"])       # a show that opens Dot Bridge
            del acted[:]
            before = shell.call_count
            tell(win.WM_CONTEXTMENU, wp=1050 << 16 | 1200)                      # Shift+F10: the menu at the icon
            self.assertEqual(menus, [(1200, 1050)])
            self.assertEqual(shell.call_args_list[before:], [call(win.NIM_SETFOCUS, ANY)])   # cancelled: focus back
            tell(win.WM_RBUTTONUP)
            tell(win.WM_CONTEXTMENU, wp=300 << 16 | (-5 & 0xFFFF))              # a right click, on a screen to the left
            self.assertEqual(menus[1], (-5, 300))
            self.assertEqual(acted, ["scan"])
            tell(win.WM_LBUTTONUP, win.WM_RBUTTONUP)                            # not actions of their own in version 4
            self.assertEqual((acted, len(menus)), (["scan"], 2))
            self.assertEqual([c.args[0] for c in shell.call_args_list].count(win.NIM_SETFOCUS), 1)
            tell(win.NIN_BALLOONUSERCLICK)                                      # its balloon: where it is about
            self.assertEqual(acted[-1], "notice")

        def older(tell, shell):
            # A shell that does not take version 4 sends the older messages; its keyboard sends right clicks.
            tell(0x201, win.WM_LBUTTONUP, win.WM_LBUTTONDBLCLK, win.WM_LBUTTONUP, win.WM_RBUTTONUP,
                 win.NIN_BALLOONUSERCLICK)
            self.assertEqual(acted, ["click", "show", "notice"])
            self.assertEqual(menus, [None])                                     # where the mouse is

        run(True, version_4, [None, "scan"])
        del acted[:], menus[:]
        run(False, older, [None])

        def open_sidebar(tell, shell):
            # The sidebar is open: a click puts it away only once the double click time has passed without a double
            # click. At once, a double click would make it slide out and come back.
            tell(0x201, win.WM_LBUTTONUP, win.NIN_SELECT)
            self.assertEqual(acted, [])
            user.SetTimer.assert_called_with(hwnd, win.CLICK, 500, None)
            tell(0x201, win.WM_LBUTTONDBLCLK)                                   # a double click: only shown
            user.KillTimer.assert_called_with(hwnd, win.CLICK)
            clock[0] += 0.2
            tell(win.WM_LBUTTONUP, win.NIN_SELECT)                              # the second release of the double click
            tell.timer(win.CLICK)                                               # a tick queued before does nothing
            self.assertEqual(acted, ["show"])
            clock[0] += 1
            tell(win.NIN_SELECT)                                                # a click of its own
            self.assertEqual(acted, ["show"])
            tell.timer(win.CLICK)                                               # the double click time has passed
            self.assertEqual(acted, ["show", "click"])
            user.KillTimer.assert_called_with(hwnd, win.CLICK)
            tell(win.NIN_SELECT)
            clock[0] += 0.3
            tell(win.NIN_SELECT)                                                # two clicks that are no double click
            tell.timer(win.CLICK)
            tell(win.NIN_KEYSELECT)                                             # the keyboard does not wait
            self.assertEqual(acted, ["show", "click", "key"])

        del acted[:], menus[:]
        run(True, open_sidebar, [], sidebar_open=True)
        self.assertEqual(menus, [])
        self.assertEqual(added, [(win.ICON_FLAGS, win.NOTIFYICON_VERSION_4)] * 3)
        self.assertTrue(win.ICON_FLAGS & win.NIF_SHOWTIP)   # version 4 shows the plain tooltip only with it
        self.assertEqual(refreshed, [])

        def tucked_meanwhile(tell, shell):
            # While the click waits, the pointer, gone to the icon, tucks a docked sidebar away at its edge: what the
            # click asked for is done. Sent now, it would bring the sidebar out again, to stay.
            out[0] = True
            tell(win.NIN_SELECT)
            out[0] = False
            tell.timer(win.CLICK)
            self.assertEqual((acted, refreshed), ([], [{"acknowledge": True}]))   # seen, as a click is
            out[0] = True
            tell(win.NIN_SELECT)
            tell.timer(win.CLICK)                                               # still out: put away
            self.assertEqual((acted, len(refreshed)), (["click"], 1))

        del acted[:]
        out = [False]
        run(True, tucked_meanwhile, [], sidebar_open=lambda: out[0])

    @unittest.skipUnless(sys.platform == "win32", "resident WebView2 host")
    def test_the_icon_asks_the_windows_in_its_process_whether_the_sidebar_is_open(self):
        # Only then does a click wait for a double click (see the test above); windows elsewhere: nobody waits.
        from swall.tray import win
        tray, asked = self.tray(), []
        over = Event()

        def icon(tray, bell, sidebar_open):
            over.wait(5)
            asked.append(sidebar_open())

        def shell(config, store, token, focus, resident, config_path=None):
            asked.append(resident.sidebar_open())
            resident.windows = SimpleNamespace(_drawer_open=True)
            over.set()

        with patch.object(win, "_run_icon", side_effect=icon), patch.object(desktop, "launch"), \
                patch.object(main, "load_config", return_value={}), patch("swall.webui._run_locked", side_effect=shell):
            win.run(tray, Mock())
        self.assertIsNone(tray.error)
        self.assertEqual(asked, [False, True])
        resident = SimpleNamespace(windows=None)
        with patch.object(webui, "_webview_backend", return_value=(Mock(), None)), \
                patch.object(webui, "_start_shell") as start:
            webui._run_locked({"repos": []}, Store(self.data), "token", None, resident=resident)
        api = start.call_args.args[1]
        self.assertIs(resident.windows, api)
        for opened in (True, False):
            api._drawer_open = opened
            self.assertIs(win.ResidentTray.sidebar_open(resident), opened)
        # Tucked away at its edge it is open but out of sight: a click brings it out at once.
        api._drawer_open, api._drawer_dock = True, [0, 0, 1280, 800]
        api._dock.opened()
        self.assertTrue(api._dock.tuck())
        self.assertIs(win.ResidentTray.sidebar_open(resident), False)
        api._dock.opened()
        self.assertIs(win.ResidentTray.sidebar_open(resident), True)

    @unittest.skipUnless(sys.platform == "win32", "uses the Windows message loop")
    def test_signing_out_is_written_down_only_once_it_is_certain(self):
        from swall.tray import win
        user, tray = Mock(), self.tray()
        hwnd = 77
        user.CreateWindowExW.return_value = hwnd
        user.LoadImageW.return_value = 555

        def messages(*args):
            proc = user.RegisterClassW.call_args.args[0]._obj.proc
            proc(hwnd, win.WM_ENDSESSION, 0, 0)        # something else has called it off
            self.assertNotIn("left", self.record())
            proc(hwnd, win.WM_ENDSESSION, 1, 0)
            self.assertEqual(self.record()["left"], "session")
            with patch.object(tray, "_save", side_effect=PermissionError):
                tray.left = None
                proc(hwnd, win.WM_ENDSESSION, 1, 0)     # a record that cannot be written does not hold it up
            return 0

        user.GetMessageW.side_effect = messages
        with patch.object(win, "user", user), patch.object(win, "notify", return_value=True), \
                patch.object(win, "module_handle", return_value=1), patch.object(desktop, "dark_mode", return_value=True):
            win._run_icon(tray, Mock())

    @unittest.skipUnless(sys.platform == "win32", "uses the Windows message loop")
    def test_global_hotkey_registration_conflict_retry_and_background_toggle(self):
        from swall.tray import win
        user, tray = Mock(), self.tray()
        hwnd = 77
        user.CreateWindowExW.return_value = hwnd
        user.LoadImageW.return_value = 555
        user.RegisterHotKey.side_effect = [False, False, True, True]
        register_default = call(hwnd, win.HOTKEY_ID, win.MOD_NOREPEAT | 1, ord("Z"))

        def messages(*args):
            proc = user.RegisterClassW.call_args.args[0]._obj.proc
            self.assertEqual(user.RegisterHotKey.call_args_list, [register_default])
            self.assertEqual(self.record()["hotkey_failed"], "Alt+Z")   # another program holds it: not offered
            proc(hwnd, win.WM_TIMER, win.CHECK, 0)
            proc(hwnd, win.WM_BELL, 0, 0)
            proc(hwnd, win.WM_BELL, 0, 0)
            self.assertEqual(user.RegisterHotKey.call_args_list, [register_default] * 3)
            self.assertNotIn("hotkey_failed", self.record())
            with patch.object(desktop, "open_review") as toggle:
                proc(hwnd, win.WM_HOTKEY, win.HOTKEY_ID, 0)
                toggle.assert_called_once_with(self.data, "hotkey", blinking=tray.blinking)
            self.put("settings", {"hotkey": ""})
            proc(hwnd, win.WM_BELL, 0, 0)
            user.UnregisterHotKey.assert_called_once_with(hwnd, win.HOTKEY_ID)
            self.assertEqual(user.RegisterHotKey.call_count, 3)
            self.put("settings", {"hotkey": "Ctrl+Shift+9"})
            proc(hwnd, win.WM_BELL, 0, 0)
            user.RegisterHotKey.assert_called_with(hwnd, win.HOTKEY_ID, win.MOD_NOREPEAT | 2 | 4, ord("9"))
            proc(hwnd, win.WM_DESTROY, 0, 0)
            return 0

        user.GetMessageW.side_effect = messages
        with patch.object(win, "user", user), patch.object(win, "notify", return_value=False), \
                patch.object(win, "module_handle", return_value=1), patch.object(win.C, "get_last_error", return_value=1409):
            win._run_icon(tray, Mock())
        failures = [json.loads(line) for path in (self.data / "logs").glob("*.log")
                    for line in path.read_text("utf8").splitlines() if json.loads(line)["event"] == "快捷键注册失败"]
        self.assertEqual([(r["hotkey"], r["winerror"]) for r in failures], [("Alt+Z", 1409)])
        self.assertEqual(user.UnregisterHotKey.call_count, 2)

    def test_real_doorbell_coalesces_arbitrary_payloads_and_ring_wakes_it_again(self):
        bell = core.Doorbell()
        self.addCleanup(bell.close)
        wake = Event()
        calls = Mock(side_effect=wake.set)
        bell.start(calls)
        self.put("tray", {"port": bell.address[1]})
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            for message in (b"scan", b"", b"\xff" * 500):
                sender.sendto(message, bell.address)
        self.assertTrue(wake.wait(4))
        wake.clear()
        self.assertFalse(wake.wait(1.1))
        health.ring(self.data)
        self.assertTrue(wake.wait(4))
        self.assertEqual(calls.call_count, 2)

    def test_ring_skips_bad_records_and_swallows_send_errors(self):
        with patch("socket.socket") as sock:
            for value in (None, "{}", "{", '{"port":true}', '{"port":65536}'):
                if value is not None:
                    (self.data / "tray.json").write_text(value, encoding="ascii")
                health.ring(self.data)
            sock.assert_not_called()
            self.put("tray", {"port": 4321})
            sender = sock.return_value.__enter__.return_value
            sender.sendto.side_effect = OSError("unavailable")
            health.ring(self.data)
            sender.settimeout.assert_called_once_with(0.2)
            (payload, address), _ = sender.sendto.call_args
            self.assertEqual((len(payload), address), (1, ("127.0.0.1", 4321)))

    def test_menu_uses_settings_and_actions_have_fixed_detached_arguments(self):
        tray = self.tray()
        # The first item does what a click on the icon does (the glossary's sidebar, three languages).
        for lang, title in (("zh", "展开或收起侧边栏"), ("en", "Show or hide sidebar"), ("ja", "サイドバーの表示を切り替え")):
            self.put("settings", {"language": lang})
            with patch.object(sys, "platform", "win32"):
                self.assertEqual(tray.menu()[0][1], title)
        # On the Mac a click on the icon is enough: its menu does not repeat it.
        for system, actions in (("win32", ["open", "scan", "update", "quit"]), ("darwin", ["scan", "update", "quit"])):
            with patch.object(sys, "platform", system):
                self.assertEqual([action for action, _ in tray.menu()], actions)
        with patch.object(subprocess, "Popen") as popen:
            for action, args in (("open", ["ui", "--wait"]), ("click", ["ui", "--wait"]), ("scan", ["scan"])):
                popen.reset_mock()
                tray.act(action)
                (argv,), options = popen.call_args_list[0]   # opening the sidebar asks for a scan as well
                exe = Path(sys.executable)
                windows = sys.platform == "win32"
                self.assertEqual(argv, [str(exe.with_name("pythonw.exe") if windows else exe), "-I",
                                        str(desktop.ROOT / "main.py"), *args])
                self.assertEqual(options["cwd"], desktop.ROOT)
                # A scan that Dot Bridge starts ends when the user quits; what it starts must not take that over.
                self.assertEqual(options["env"].get(desktop.UNASKED_SCAN), "1" if action == "scan" else None)
                self.assertEqual(options["start_new_session"], not windows)
                self.assertEqual(options["creationflags"], subprocess.DETACHED_PROCESS |
                                 subprocess.CREATE_NEW_PROCESS_GROUP if windows else 0)

    def test_parse_hotkey_canonicalizes_valid_specs_and_rejects_invalid(self):
        self.assertEqual(core.parse_hotkey("alt+z"), ("Alt+Z", ("Alt",), ord("Z")))
        self.assertEqual(core.parse_hotkey("shift+ctrl+9"), ("Ctrl+Shift+9", ("Ctrl", "Shift"), ord("9")))
        self.assertIsNone(core.parse_hotkey(""))
        self.assertIsNone(core.parse_hotkey("   "))
        for bad in ("Z", "Alt", "Ctrl+", "Alt+Ctrl", "Meta+Z", "Alt+F1", 42, None):
            with self.assertRaises(ValueError):
                core.parse_hotkey(bad)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(sys.platform == "darwin", "macOS only; the fixture creates symlinks")
class MacBundlePythonTests(unittest.TestCase):
    """审核窗口从 Dot Bridge.app 里指向本安装 venv 的 python 启动（菜单栏显示 Dot Bridge）；对不上就照旧用 venv。"""

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "wall"
        (self.root / "venv/bin").mkdir(parents=True)
        (self.root / "venv/lib").mkdir()
        (self.root / "venv/bin/python").symlink_to(sys.executable)
        self.contents = self.home / "Applications/Dot Bridge.app/Contents"
        (self.contents / "MacOS").mkdir(parents=True)
        (self.contents / "MacOS/python3").symlink_to(self.root / "venv/bin/python")
        (self.contents / "lib").symlink_to(self.root / "venv/lib")
        (self.root / "venv/pyvenv.cfg").write_text("home = /usr/bin\n", "utf-8")
        (self.contents / "pyvenv.cfg").write_text("home = /usr/bin\n", "utf-8")
        for target in (patch.object(desktop, "ROOT", self.root), patch.object(desktop.Path, "home", return_value=self.home)):
            target.start()
            self.addCleanup(target.stop)

    def test_matching_bundle_python_is_used(self):
        self.assertEqual(desktop._mac_bundle_python(), self.contents / "MacOS/python3")

    def test_bundle_for_another_install_or_incomplete_is_ignored(self):
        (self.contents / "lib").unlink()
        (self.contents / "lib").symlink_to(self.home)
        self.assertIsNone(desktop._mac_bundle_python())
        (self.contents / "lib").unlink()
        (self.contents / "lib").symlink_to(self.root / "venv/lib")
        (self.contents / "pyvenv.cfg").unlink()
        self.assertIsNone(desktop._mac_bundle_python())
        # bundle 的 pyvenv.cfg 是链接、或与本安装 venv 的不一致（venv 重建过）时也不用。
        (self.contents / "pyvenv.cfg").symlink_to(self.root / "venv/pyvenv.cfg")
        self.assertIsNone(desktop._mac_bundle_python())
        (self.contents / "pyvenv.cfg").unlink()
        (self.contents / "pyvenv.cfg").write_text("home = /opt/other\n", "utf-8")
        self.assertIsNone(desktop._mac_bundle_python())
        (self.contents / "pyvenv.cfg").write_text("home = /usr/bin\n", "utf-8")
        self.assertEqual(desktop._mac_bundle_python(), self.contents / "MacOS/python3")

    def test_only_windows_start_from_the_bundle(self):
        with patch.object(desktop.subprocess, "Popen") as popen:
            for command in ("drawer", "setup", "scan", "tray"):
                desktop.launch(command)
        bundle = str(self.contents / "MacOS/python3")
        self.assertEqual([c.args[0][0] for c in popen.call_args_list], [bundle, bundle, sys.executable, sys.executable])

    def test_setup_without_a_matching_bundle_starts_from_the_venv(self):
        (self.contents / "pyvenv.cfg").unlink()
        with patch.object(desktop.subprocess, "Popen") as popen:
            desktop.launch("setup")
        self.assertEqual(popen.call_args.args[0][0], str(self.root / "venv/bin/python"))
