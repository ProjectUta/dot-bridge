"""What the user does with a letter shows on the tray at once: every operation that changes what waits rings its
doorbell (Store.save, the one place), its tooltip counts what waits then, and what the user has put back by hand does
not blink again."""
import ast
from contextlib import contextmanager, nullcontext
import importlib.util
from pathlib import Path
import re
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import ANY, Mock, call, patch

from swall import desktop, health, scan, send
from swall.gitio import Git, GitError
from swall.handoff import add_records, new_record, settle_sessions
from swall.state import Store, known_keys, pending_keys, read_json, write_json
from swall.tray import core
from tests.helpers import app
from tests.helpers.scenarios import healthy
from tests.test_outbox import A, B, GROUP
from tests.test_remedy import RemedyFixture


class Waiting(RemedyFixture):
    """Letters A and B wait, listed for the tray as a scan does."""

    def setUp(self):
        super().setUp()
        self.a, self.b = self.queue_key(A), self.queue_key(B)
        self.listed()

    def listed(self):
        self.store.snapshot(tray_repos=[GROUP])

    def news(self):
        """What the tray blinks for, of a state it reads now."""
        return pending_keys(self.store.read())

    def item(self, key):
        return next(i for i in self.store.pending() if self.store.item_key(i) == key)

    def told(self):
        """What a scan now leaves for the balloon on Windows (the tray shows it and clears it): letters, alerts."""
        with patch("swall.scan.resident_notifications", return_value=True), \
                patch("swall.scan.desktop.is_running", return_value=True):
            scan.maybe_launch_ui(self.store, [self.repo], Mock())
        with self.store.edit() as state:
            return state.pop("scan_mail", []), state.pop("scan_alerts", [])

    def warn(self):
        """A warning of the group waits; its key."""
        with self.store.edit() as state:
            state["repos"][GROUP].update(last_sha=self.sha, pending_warnings=["config.ini"], first_run=False)
        return Store.key("warning", GROUP, "config.ini", self.sha)


class DoorbellTests(Waiting):
    """Whichever window method or command it is, the tray's doorbell rings (a real socket stands for it)."""

    def setUp(self):
        super().setUp()
        self.bell = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(self.bell.close)
        self.bell.bind(("127.0.0.1", 0))
        write_json(self.store.data / "tray.json", {"port": self.bell.getsockname()[1]})

    def rung(self, wait):
        self.bell.settimeout(wait)
        count = 0
        try:
            while True:
                self.bell.recvfrom(16)
                count += 1
                self.bell.settimeout(0.05)
        except socket.timeout:
            return count

    @contextmanager
    def rings(self, *news):
        """The block rings the doorbell, and leaves these keys to blink for."""
        self.rung(0.05)
        yield
        self.assertGreater(self.rung(2), 0)
        self.assertEqual(self.news(), set(news))

    @contextmanager
    def silent(self):
        self.rung(0.05)
        yield
        self.assertEqual(self.rung(0.2), 0)

    def test_marking_as_read_and_taking_it_back(self):
        self.assertEqual(self.news(), {self.a, self.b})
        with self.rings(self.b):
            task = self.mark(A)                                   # its receipt still to go out: read, for the user
        with self.rings(self.b):
            self.assertTrue(self.api.client_cancel_outbox([task["id"]])["ok"])
        with self.rings(self.b):
            queued = self.api.mark_read(self.a)                   # from the review window
        with self.rings(self.b):
            self.api.client_cancel_outbox([t["id"] for t in queued["tasks"]])
        with self.rings():
            queued = self.api.mark_read_many([self.a, self.b])
            self.assertEqual(queued["done"], 2)
        with self.rings():
            self.api.client_cancel_outbox([t["id"] for t in queued["tasks"]])

    def test_ignoring_and_back(self):
        with self.rings(self.b):
            self.assertTrue(self.api.ignore(self.a)["ok"])
        self.listed()                                             # a scan meanwhile
        with self.rings(self.b):
            self.assertTrue(self.api.client_unignore(GROUP, A)["ok"])
        self.listed()
        self.assertIn(self.a, self.store.read()["tray_letters"])
        self.assertEqual(self.news(), {self.b})

    def test_unread_here_and_read_here_again(self):
        self.push(A)
        with self.rings(self.b):
            self.assertTrue(self.api.client_mark_unread(GROUP, A)["ok"])
        with self.rings(self.b):
            self.assertTrue(self.api.client_mark_read(GROUP, A)["local"])
        self.api.client_mark_unread(GROUP, A)
        with self.rings(self.b):
            self.assertEqual(self.api.mark_read_many([self.a])["done"], 1)

    def test_handing_off_and_replying(self):
        with self.rings(self.b):
            self.handoff(A)
        with self.rings():
            self.store.finish(self.item(self.b), "replied", require_pending=True)   # what send.deliver writes

    def test_ignoring_a_letter_handed_off_rings_although_it_did_not_blink(self):
        self.handoff(A)
        with self.rings(self.b):
            self.assertTrue(self.api.ignore(self.a)["ok"])        # the tooltip counts it no more

    def test_confirming_a_warning(self):
        self.assertIn(self.warn(), self.news())
        with self.rings(self.a, self.b):
            result = self.api.ack(GROUP, self.sha, ["config.ini"])
            self.assertTrue(result["ok"], result)

    def test_what_does_not_change_what_waits_is_silent(self):
        blob = self.item(self.a)["blob_id"]
        with self.silent():
            self.assertTrue(self.api.client_mark_seen(GROUP, A, blob)["ok"])
            self.assertTrue(self.api.client_mark_unseen(GROUP, A, blob)["ok"])
            with self.store.edit() as state:
                state["activity_at"] = {GROUP: 1.0}

    def test_no_tray_or_a_dead_port_neither_fails_nor_holds_up_the_operation(self):
        self.bell.close()                                         # its port is free now: nobody listens there
        started = time.monotonic()
        self.mark(A)
        (self.store.data / "tray.json").unlink()
        self.mark(B)
        with patch.object(health, "ring", side_effect=OSError("no socket")):
            self.api.client_cancel_outbox([t for t in self.store.read()["outbox"]])
        self.assertLess(time.monotonic() - started, 20)           # Git runs here as well: no wait on the tray
        self.assertEqual(self.store.read()["outbox"], {})
        for tray in (None, {"port": self.bell_port()}):
            if tray is not None:
                write_json(self.store.data / "tray.json", tray)
            started = time.monotonic()
            health.ring(self.store.data)
            self.assertLess(time.monotonic() - started, 0.5)

    @staticmethod
    def bell_port():
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as free:
            free.bind(("127.0.0.1", 0))
            return free.getsockname()[1]


class KnownTests(Waiting):
    """The rule (state.quiet_keys): what the user put back by hand is known; what comes back otherwise is news."""

    def test_taken_back_and_done_again_and_refused(self):
        task = self.mark(A)
        self.api.client_cancel_outbox([task["id"]])
        self.assertEqual(self.news(), {self.b})                   # put back: known
        self.assertEqual(set(self.store.read()["known"]), {self.a})
        task = self.mark(A)
        self.assertEqual(self.store.read()["known"], {})
        with patch.object(send, "push_candidate", side_effect=ValueError("no")):
            self.drain()
        self.assertEqual(self.store.read()["outbox"][task["id"]]["status"], "failed")
        self.assertEqual(self.news(), {self.a, self.b})           # its receipt was refused: that is news
        self.api.client_cancel_outbox([task["id"]])
        self.assertEqual(self.news(), {self.b})                   # taken back by hand: known again

    def test_waiting_offline_it_stays_quiet(self):
        self.mark(A)
        with patch.object(Git, "fetch", side_effect=GitError("offline")):
            self.drain()
        row, = self.store.read()["outbox"].values()
        self.assertEqual((row["status"], row["attempts"]), ("pending", 1))
        self.assertEqual(self.news(), {self.b})

    def test_another_version_is_news_and_the_old_one_is_forgotten(self):
        self.full_scan()
        self.api.client_cancel_outbox([self.mark(A)["id"]])
        self.edit_on_the_remote(A)
        self.full_scan()
        newer = self.waiting()[A]
        self.assertNotEqual(newer, self.a)
        self.assertIn(newer, self.news())
        self.assertEqual(self.store.read()["known"], {})

    def test_unread_again_on_the_remote_is_news(self):
        item = self.item(self.a)
        self.api.client_cancel_outbox([self.mark(A)["id"]])
        self.store.finish(item, "read_elsewhere")                 # a scan found it read on another device
        self.assertEqual(self.store.read()["known"], {})
        self.store.put(item)                                      # and unread there again
        self.listed()
        self.assertEqual(self.news(), {self.a, self.b})

    def test_a_handoff_nobody_took_is_news_although_the_letter_was_put_back_before(self):
        self.api.client_cancel_outbox([self.mark(A)["id"]])
        record = new_record("claude-cli", {"outcome": "queued_for_session"}, at=time.time(), mode="running",
                            delivery="1-any-0a1b2c3d.json")
        add_records(self.store, [(self.a, record)])
        self.assertEqual((self.news(), self.store.read()["known"]), ({self.b}, {}))
        with self.store.edit() as state:                          # as settle_sessions writes it a day later
            state["handoffs"][self.a][0].update(outcome="unclaimed", code="expired")
        self.assertEqual(self.news(), {self.a, self.b})
        self.assertFalse(settle_sessions(self.store, self.config))

    def test_unignored_although_it_was_not_found_and_a_scan_finds_it_after_all(self):
        item = self.item(self.a)
        self.store.finish(item, "ignored")
        self.store.remove_stale(item)                             # an older version did not keep it
        with patch("swall.clientapi.history.reviewed_item", return_value=(None, None)):
            self.assertTrue(self.api.client_unignore(GROUP, A)["ok"])
        self.store.put(item)
        self.listed()
        self.assertEqual(self.news(), {self.b})

    def test_put_back_it_is_still_counted_but_no_scan_brings_it_up(self):
        broken = dict(self.item(self.b), format_error="no header", parsed=None)
        self.store.put(broken)
        self.assertEqual(self.told(), ([self.a], [self.b]))       # one new letter, one that is malformed
        for key in (self.a, self.b):
            self.store.finish(self.item(key), "ignored")
        self.assertEqual(self.told(), ([], []))
        for name in (A, B):
            self.assertTrue(self.api.client_unignore(GROUP, name)["ok"])
        self.assertEqual(self.told(), ([], []))                   # Windows: no balloon says them again
        with self.store.edit() as state:
            state.pop("last_ui_launch", None)
        launch = Mock(return_value=0)
        with patch("swall.scan.resident_notifications", return_value=False):
            scan.maybe_launch_ui(self.store, [self.repo], launch)
        launch.assert_not_called()                                # macOS: the window does not come up
        self.assertEqual(scan._summary(self.store, [self.repo])["attention"]["letters"], 2)
        self.assertEqual(known_keys(self.store.read()), {self.a, self.b})

    def test_what_was_put_back_and_then_read_or_handed_off_is_not_said_as_new(self):
        def silent(step):
            step()
            self.assertEqual(self.told(), ([], []))               # a scan after each step

        self.assertEqual(self.told(), (sorted([self.a, self.b]), []))
        silent(lambda: self.mark(A))
        silent(lambda: self.api.client_cancel_outbox(list(self.store.read()["outbox"])))
        silent(lambda: self.mark(A))                              # known no more, its receipt still to go out
        silent(lambda: self.api.ignore(self.b))
        silent(lambda: self.api.client_unignore(GROUP, B))
        silent(lambda: self.handoff(B))
        self.assertEqual((self.news(), self.store.read()["known"]), (set(), {}))
        with self.store.edit() as state:                          # the receipt refused, the handoff not taken
            for task in state["outbox"].values():
                task["status"] = "failed"
            state["handoffs"][self.b][-1].update(outcome="unclaimed", code="expired")
        silent(lambda: self.assertEqual(self.news(), {self.a, self.b}))   # both blink, each with a notice of its own

    def test_read_before_the_scan_that_brought_it_has_ended_it_is_not_said(self):
        self.mark(A)                                              # the windows list it once it is in the queue
        self.assertEqual(self.told(), ([self.b], []))
        self.api.client_cancel_outbox(list(self.store.read()["outbox"]))
        self.assertEqual(self.told(), ([], []))

    def test_confirming_a_warning_does_not_make_the_letters_new(self):
        self.assertEqual(self.told(), (sorted([self.a, self.b]), []))
        warning = self.warn()
        self.assertEqual(self.told(), ([], [warning]))
        self.assertTrue(self.api.ack(GROUP, self.sha, ["config.ini"])["ok"])
        self.assertEqual(self.told(), ([], []))
        newer = dict(self.item(self.a), filename="20261210-1002-plums.md", fingerprint="e" * 64)
        self.store.put(newer)
        self.assertEqual(self.told(), ([self.store.item_key(newer)], []))   # what came since is

    def test_a_scan_counts_what_the_windows_list(self):
        # health.json's count (the command line's "health", and the tooltip while the state cannot be read):
        # handed off is still waiting; marked as read is not, its receipt still to go out; taken back, it is again.
        def counted():
            return scan._summary(self.store, [self.repo])["attention"]

        self.assertEqual(counted(), dict(letters=2, warnings=0, handed_off=0))
        self.handoff(A)
        self.assertEqual(counted(), dict(letters=2, warnings=0, handed_off=1))
        task = self.mark(A)
        self.assertEqual((counted(), len(self.waiting())), (dict(letters=1, warnings=0, handed_off=0), 1))
        self.api.client_cancel_outbox([task["id"]])
        self.assertEqual(counted(), dict(letters=2, warnings=0, handed_off=1))
        self.warn()
        self.assertEqual(counted()["warnings"], 1)

    def test_marked_as_read_while_the_scan_has_queued_the_next_commits_copy(self):
        # Another reader ticked it: the same letter in another blob, whose commit is not the reviewed one yet.
        self.store.put(dict(self.item(self.a), blob_id="c" * 40, pinned="d" * 40))
        self.listed()
        self.assertEqual(self.news(), {self.a, self.b})
        task = self.mark(A)
        self.assertIsNone(self.store.read()["outbox"][task["id"]]["queue_key"])
        self.assertEqual(self.news(), {self.b})
        self.api.client_cancel_outbox([task["id"]])
        self.assertEqual((self.news(), set(self.store.read()["known"])), ({self.b}, {self.a}))


class FollowsTests(Waiting):
    """The running tray itself, with its real doorbell: it stops blinking when the letter is marked as read."""

    def setUp(self):
        super().setUp()
        self.data = self.store.data
        self.enterContext(patch("swall.i18n.system_language", return_value="zh"))
        if sys.platform == "win32":
            self.enterContext(patch("swall.tray.scan_job.ScanJob"))
        app.running(self, self.data)
        write_json(self.data / "health.json", healthy(health.now()))
        write_json(self.data / "setup.json", {"completed_at": "2026-12-01T01:00:00+00:00"})
        self.bell = core.Doorbell()
        self.addCleanup(self.bell.close)
        self.tray = core.Tray(self.data, self.bell.address[1])
        self.assertTrue(self.tray.blinking)

    def answer(self):
        """The tray answers its doorbell from now on, as its platform's loop does."""
        self.refreshed = Event()

        def wake():
            self.tray.refresh()
            self.refreshed.set()

        self.bell.start(wake)

    @contextmanager
    def at_once(self):
        self.refreshed.clear()
        yield
        self.assertTrue(self.refreshed.wait(30))                  # long before its own check (CHECK_SECONDS)

    def test_it_stops_when_the_last_letter_is_read_and_does_not_start_again_when_that_is_undone(self):
        self.answer()
        with self.at_once():
            self.mark(B)
        self.assertTrue(self.tray.blinking)                       # A still waits
        with self.at_once():
            task = self.mark(A)
        self.assertFalse(self.tray.blinking)
        self.assertEqual(health.read(self.data / "tray.json")["blinking"], False)
        with self.at_once():
            self.assertEqual(self.api.client_cancel_outbox([task["id"]])["results"][0]["outcome"], "cancelled")
        self.assertEqual(self.waiting(), {A: self.a})             # it waits again
        self.assertFalse(self.tray.blinking)
        self.tray.seen.clear()                                    # nor in a tray started since
        self.tray.refresh()
        self.assertFalse(self.tray.blinking)
        with self.at_once():                                      # but another letter does
            self.store.put(dict(self.item(self.a), filename="20261210-1002-plums.md", fingerprint="e" * 64))
            self.listed()
        self.assertTrue(self.tray.blinking)

    def test_its_tooltip_counts_what_waits_at_once(self):
        # What waits counts at once, whatever the user does and wherever: no scan in between.
        def counted():
            found = re.search(r"待审 (\d+) 封", self.tray.tooltip)
            return int(found[1]) if found else 0

        self.answer()
        self.tray.refresh()
        self.assertEqual(counted(), 2)
        with self.at_once():
            task = self.mark(A)
        self.assertEqual(counted(), 1)                            # its receipt still to go out: read, for the user
        with self.at_once():
            self.api.client_cancel_outbox([task["id"]])
        self.assertEqual(counted(), 2)                            # taken back: it waits again, quiet and counted
        with self.at_once():
            self.assertTrue(self.api.ignore(self.b)["ok"])
        self.assertEqual(counted(), 1)
        with self.at_once():
            self.assertTrue(self.api.client_unignore(GROUP, B)["ok"])
        self.assertEqual(counted(), 2)
        with self.at_once():
            self.warn()
        self.assertEqual(counted(), 3)
        with self.at_once():
            self.assertTrue(self.api.ack(GROUP, self.sha, ["config.ini"])["ok"])
        self.assertEqual(counted(), 2)
        with self.at_once():
            self.handoff(A)
        self.assertEqual(counted(), 2)                            # handed off is not read: it still waits
        with self.at_once():
            self.assertTrue(self.api.ignore(self.a)["ok"])        # it did not blink before either
        self.assertEqual(counted(), 1)
        with self.at_once():
            self.api.mark_read_many([self.b])
        self.assertEqual(counted(), 0)
        self.assertNotIn("待审", self.tray.tooltip)
        self.assertEqual(scan._summary(self.store, [self.repo])["attention"],
                         dict(letters=0, warnings=0, handed_off=0))   # and so a scan counts it now

    def test_read_and_undone_before_the_tray_looked(self):
        # The tray answers only now, as if all that came within the second that the doorbell gathers rings: it sees
        # only that the letter waits.
        self.mark(B)
        self.api.client_cancel_outbox([self.mark(A)["id"]])
        self.answer()
        self.assertTrue(self.refreshed.wait(30))
        self.assertEqual(self.waiting(), {A: self.a})
        self.assertFalse(self.tray.blinking)

    def test_positive_control_without_the_doorbell_it_blinks_on(self):
        self.answer()
        with patch.object(health, "ring"):
            self.mark(A)
            self.mark(B)
        self.assertFalse(self.refreshed.wait(1.5))
        self.assertTrue(self.tray.blinking)

    @unittest.skipUnless(sys.platform == "win32", "uses the Windows message loop")
    def test_the_windows_icon_stops_blinking(self):
        from swall.tray import win
        user, hwnd, icons = Mock(), 77, []
        user.CreateWindowExW.return_value = hwnd
        user.LoadImageW.side_effect = lambda _, path, *rest: {"normal.ico": 501, "blank.ico": 503}[Path(path).name]
        asked = Event()
        user.PostMessageW.side_effect = lambda window, message, *rest: message == win.WM_BELL and asked.set()

        def notify(operation, ptr):
            icons.append(ptr._obj.icon)
            return True

        def messages(*args):
            proc = user.RegisterClassW.call_args.args[0]._obj.proc
            user.SetTimer.assert_any_call(hwnd, win.BLINK, 500, None)
            proc(hwnd, win.WM_TIMER, win.BLINK, 0)
            self.assertEqual(icons[-1], 503)                      # blinking: its blank half
            self.api.mark_read_many([self.a, self.b])
            self.assertTrue(asked.wait(5))                        # the doorbell posts WM_BELL to its window
            user.KillTimer.assert_not_called()
            proc(hwnd, win.WM_BELL, 0, 0)
            user.KillTimer.assert_called_once_with(hwnd, win.BLINK)
            self.assertEqual(icons[-1], 501)                      # and shown whole, not left blank
            proc(hwnd, win.WM_DESTROY, 0, 0)
            return 0

        user.GetMessageW.side_effect = messages
        with patch.object(win, "user", user), patch.object(win, "notify", notify), \
                patch.object(win, "module_handle", return_value=1), \
                patch.object(desktop, "dark_mode", return_value=False):
            win._run_icon(self.tray, self.bell)
        self.assertFalse(self.tray.blinking)

    def test_the_mac_status_item_stops_blinking(self):
        # The native callbacks, without AppKit or a menu bar (as tests.test_tray).
        cocoa, foundation = Mock(), Mock()
        foundation.NSObject = object
        cocoa.NSEventMaskLeftMouseUp, cocoa.NSEventMaskRightMouseUp = 1 << 4, 1 << 6
        native = SimpleNamespace(python_method=lambda method: method, IBAction=lambda method: method,
                                 autorelease_pool=nullcontext)
        spec = importlib.util.spec_from_file_location("swall.tray.mac", Path(core.__file__).with_name("mac.py"))
        mac = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, AppKit=cocoa, Foundation=foundation, objc=native):
            spec.loader.exec_module(mac)
        controller, timers, asked = mac.DotBridgeTrayController(), {}, Event()
        controller.timer = lambda seconds, selector: timers.setdefault(selector, Mock())
        controller.performSelectorOnMainThread_withObject_waitUntilDone_ = Mock(side_effect=lambda *args: asked.set())
        button = cocoa.NSStatusBar.systemStatusBar.return_value.statusItemWithLength_.return_value.button.return_value

        def loop():
            controller.blink_(None)
            self.assertEqual(button.setImage_.call_args, call(None))    # blinking: its blank half
            self.api.mark_read_many([self.a, self.b])
            self.assertTrue(asked.wait(5))
            controller.performSelectorOnMainThread_withObject_waitUntilDone_.assert_called_with("refresh:", None, False)
            timers["blink:"].invalidate.assert_not_called()
            controller.refresh_(None)
            timers["blink:"].invalidate.assert_called_once_with()
            self.assertIsNone(controller.flash)
            self.assertEqual(button.setImage_.call_args, call("normal"))

        cocoa.NSApplication.sharedApplication.return_value.run.side_effect = loop
        with patch.object(mac, "DotBridgeTrayController") as factory, \
                patch.object(mac, "template", side_effect=str), patch.object(desktop, "launch") as launch:
            factory.alloc.return_value.init.return_value = controller
            mac.run(self.tray, self.bell)
        launch.assert_called_once_with("scan", run_id=ANY)
        self.assertFalse(self.tray.blinking)


class SaveTests(unittest.TestCase):
    """Store.save, where every change of state.json goes through."""

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.key = Store.key(GROUP, A, "f" * 64)

    def test_no_other_code_writes_the_state(self):
        # A write past Store.save would leave the tray blinking until its own check. It is known by the path it
        # names; one given its path in a variable (migration._publish, groupadmin._restore) is not found.
        def writes(tree, *paths):
            found = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute)):
                    method = isinstance(node.func, ast.Attribute)
                    name = node.func.attr if method else node.func.id
                    target = (node.func.value if method and name in ("write_text", "write_bytes")
                              else node.args[0] if name.startswith("write") and node.args else None)
                    if target is not None and ast.unparse(target).endswith(paths):
                        found.append(ast.unparse(node))
            return found

        outside = ("store.path", "'state.json'")
        for code in ("write_json(\n    store.path,\n    state)", "state.write_text_atomic(self._store.path, text)",
                     "(data / 'state.json').write_text(text)"):
            self.assertEqual(len(writes(ast.parse(code), *outside)), 1, code)   # what it would find
        self.assertEqual(writes(ast.parse("write_text_atomic(backup, store.path.read_bytes())"), *outside), [])
        root = Path(core.__file__).resolve().parents[1]
        trees = {path.relative_to(root).as_posix(): ast.parse(path.read_text("utf-8")) for path in root.rglob("*.py")}
        self.assertEqual({name: found for name, tree in trees.items() if (found := writes(tree, *outside))}, {})
        store, = (node for node in trees["state.py"].body if isinstance(node, ast.ClassDef) and node.name == "Store")
        self.assertEqual({node.name: found for node in store.body if (found := writes(node, "self.path"))},
                         {"save": ["write_json(self.path, state)"]})

    def test_the_doorbell_rings_once_the_state_is_written(self):
        # The tray may read it at once.
        there = []
        with patch.object(health, "ring", side_effect=lambda data: there.append(read_json(self.store.path))):
            with self.store.edit() as state:
                state["tray_letters"] = [self.key]
        self.assertEqual([state["tray_letters"] for state in there], [[self.key]])

    def test_a_damaged_task_in_the_outbox_neither_stops_a_write_nor_hides_a_letter(self):
        with self.store.edit() as state:
            state.update(tray_letters=[self.key], known={Store.key(GROUP, B, "e" * 64): 1.0})
            state["outbox"] = {"a": "text", "b": dict(kind="read", status="pending"),
                               "c": dict(kind="device", status="pending"),
                               "d": dict(kind="device", status="pending", envelope=[])}
        with self.store.edit() as state:
            state["shown"] = {self.key: 1.0}
        state = self.store.read()
        self.assertEqual((state["shown"], len(state["known"])), ({self.key: 1.0}, 1))
        self.assertEqual(pending_keys(state), {self.key})

    def test_a_state_the_tray_cannot_read_is_written_all_the_same(self):
        with self.store.edit() as state:
            state["tray_letters"] = [self.key]
        with patch.object(health, "ring") as ring:
            with self.store.edit() as state:
                state["tray_letters"] = {"not": "a list"}
            with self.store.edit() as state:
                state["shown"] = {self.key: 1.0}
            self.assertEqual(ring.call_count, 1)                  # once: it changed, then no more
        self.assertEqual(self.store.read()["shown"], {self.key: 1.0})

    def test_a_state_read_elsewhere_is_compared_with_what_was_there(self):
        # groupadmin and the migration change a copy they read themselves.
        with self.store.edit() as state:
            state["tray_letters"] = [self.key]
        copy = dict(self.store.read(), tray_letters=[])
        with patch.object(health, "ring") as ring:
            self.store.save(copy)
            ring.assert_called_once_with(self.store.data)
            self.store.save(copy)
            ring.assert_called_once()

    def test_put_back_is_kept_while_the_devices_are_not_in_use(self):
        letter, message = self.key, Store.key("devices", "m1")
        with self.store.edit() as state:
            state["known"] = {letter: 1.0, message: 1.0}
            state["devices"] = {"status": "waiting"}
        self.store.snapshot(tray_repos=[GROUP])                   # the letter is not in the queue
        self.assertEqual(set(self.store.read()["known"]), {message})
        with self.store.edit() as state:
            state["devices"] = {"status": "active", "messages": {}, "repo": {"me": "me"}}
        self.store.snapshot(tray_repos=[GROUP])
        self.assertEqual(self.store.read()["known"], {})


if __name__ == "__main__":
    unittest.main()
