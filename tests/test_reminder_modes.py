"""The reminder mode in one place (U12): backends.reminder_setting (a group's own setting comes before the global one)
decides muting, popups and the focus scans, on Windows and on macOS alike."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from swall import backends, desktop, notices
from swall.state import FileLock, write_json
from swall.tray import core, scheduler

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {"repos": [{"key": "acme/one"}, {"key": "acme/two"}]}


class RuleTests(unittest.TestCase):
    def test_a_groups_own_mode_comes_before_the_global_one_for_notices_too(self):
        settings = {"reminder_mode": "dnd", "group_reminder_modes": {"acme/one": "normal"}}
        self.assertEqual(backends.reminder_setting(settings, "acme/one"), ("normal", False))
        # notices._quiet (_muted before L4: it is do not disturb, not muting a group) used to let a global dnd win
        # over the group's own normal (map-config 2.6).
        self.assertFalse(notices._quiet(settings, "acme/one"))
        self.assertTrue(notices._quiet(settings, "acme/two"))
        self.assertTrue(notices._quiet({"group_reminder_modes": {"acme/one": "dnd"}}, "acme/one"))
        self.assertFalse(notices._quiet({}, "acme/one"))

    def test_focus_is_wanted_while_any_group_is_in_focus_mode(self):
        for saved, wanted in (({}, False), ({"reminder_mode": "focus"}, True),
                              ({"group_reminder_modes": {"acme/two": "focus"}}, True),   # the tray used to miss it
                              ({"reminder_mode": "focus",
                                "group_reminder_modes": {"acme/one": "normal", "acme/two": "dnd"}}, False),
                              ({"group_reminder_modes": {"gone/group": "focus"}}, False),
                              ({"reminder_mode": "loud"}, False)):
            with self.subTest(saved=saved):
                self.assertIs(backends.focus_wanted(saved, GROUPS), wanted)
        # config.json unreadable: any focus counts.
        for config in (None, ["x"], {"repos": [None]}):
            with self.subTest(config=config):
                self.assertTrue(backends.focus_wanted({"group_reminder_modes": {"gone/group": "focus"}}, config))
                self.assertFalse(backends.focus_wanted({}, config))


class TrayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "data"
        self.data.mkdir()
        write_json(self.data.parent / "config.json", GROUPS)

    def test_the_windows_scheduler_scans_every_few_seconds_for_a_groups_focus(self):
        write_json(self.data / "settings.json", {"group_reminder_modes": {"acme/one": "focus"}})
        self.assertTrue(scheduler.focus_wanted(self.data))
        write_json(self.data / "settings.json", {"reminder_mode": "focus", "group_reminder_modes":
                                                 {"acme/one": "normal", "acme/two": "normal"}})
        self.assertFalse(scheduler.focus_wanted(self.data))

    def test_the_windows_scheduler_ticks_at_the_focus_interval_for_one_group(self):
        # It used to look at the global mode only: one group in focus mode kept the minute.
        write_json(self.data / "settings.json", {"group_reminder_modes": {"acme/one": "focus"}})
        write_json(self.data / "setup.json", {"completed_at": "2026-12-01T01:00:00+00:00"})
        job = Mock()
        job.done.return_value = True
        launch = Mock(return_value=job)
        with patch.object(desktop, "note_scan"), patch.object(desktop, "scan_answered"):
            ticks = scheduler.Scheduler(self.data, "token", launch)
            ticks.tick(1000)
            ticks.tick(1000 + scheduler.FOCUS)
            self.assertEqual(launch.call_count, 2)
            write_json(self.data / "settings.json", {})
            ticks.tick(1000 + 2 * scheduler.FOCUS)
            self.assertEqual(launch.call_count, 2)   # back to every minute

    def test_the_mac_tray_starts_a_scan_for_focus_mode_when_none_runs(self):
        tray = Mock(data=self.data, scheduler=None, exit_asked=False, exit_for_update=False, scan_child=None,
                    focus_child=None)
        child = Mock()
        child.poll.return_value = None
        with patch.object(desktop, "launch", return_value=child) as launch, \
                patch.object(desktop, "setup_complete", return_value=True):
            core.Tray.focus_scan(tray)
            launch.assert_not_called()   # no group in focus mode
            write_json(self.data / "settings.json", {"group_reminder_modes": {"acme/two": "focus"}})
            core.Tray.focus_scan(tray)
            launch.assert_called_once_with("scan")
            self.assertIs(tray.focus_child, child)
            core.Tray.focus_scan(tray)   # it still runs
            child.poll.return_value = 0
            with FileLock(self.data / "scan.lock"):   # the system's scan holds the lock
                core.Tray.focus_scan(tray)
            self.assertEqual(launch.call_count, 1)
            core.Tray.focus_scan(tray)
            self.assertEqual(launch.call_count, 2)
            tray.scheduler = Mock()   # Windows: its scheduler does it
            child.poll.return_value = 0
            core.Tray.focus_scan(tray)
            self.assertEqual(launch.call_count, 2)

    def test_the_mac_tray_waits_for_the_setup_wizard_and_for_a_scan_asked_for(self):
        write_json(self.data / "settings.json", {"group_reminder_modes": {"acme/two": "focus"}})
        tray = Mock(data=self.data, scheduler=None, exit_asked=False, exit_for_update=False, scan_child=None,
                    focus_child=None)
        with patch.object(desktop, "launch") as launch:
            with patch.object(desktop, "setup_complete", return_value=False):
                core.Tray.focus_scan(tray)   # the setup wizard has not finished
            with patch.object(desktop, "setup_complete", return_value=True):
                tray.scan_child = Mock()      # Scan now: that scan still runs
                core.Tray.focus_scan(tray)
                launch.assert_not_called()
                tray.scan_child = None        # positive control: then one starts
                core.Tray.focus_scan(tray)
            launch.assert_called_once_with("scan")

    def test_the_mac_tray_asks_every_focus_interval(self):
        source = (ROOT / "swall/tray/mac.py").read_text("utf-8")
        self.assertIn('controller.timer(FOCUS, "focus:")', source)
        self.assertIn("self.tray.focus_scan()", source)
        # What the reminder menu says of focus mode, in each language: true on both systems now.
        shell = (ROOT / "swall/web/v2/i18n/shell.js").read_text("utf-8")
        lines = [line for line in shell.splitlines() if '"remind_focus_desc"' in line]
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(f"{scheduler.FOCUS} " in line for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
