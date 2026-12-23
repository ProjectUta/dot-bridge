"""Every step that used to be one way has a way back (design §4.8, §5 rows 5-12, 18): a letter sent from the window
waits an undo window (a read receipt goes out at once), what has not gone out can be taken back, a letter read on the
remote can be unread here, ignoring and seeing can be undone, a notification can be unread again. Real Git remotes,
fictional members only."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from swall import groups, outbox, scan, send
from swall.gitio import Git, GitError
from swall.state import Store, pending_keys, write_json
from tests.test_outbox import A, ARCHIVE, B, GROUP, INBOX, OutboxFixture


class RemedyFixture(OutboxFixture):
    def setUp(self):
        super().setUp()
        # OutboxFixture turns the undo window off for the delivery tests; these are about the window itself.
        self.enterContext(patch.object(outbox, "UNDO_SECONDS", 10))
        self.config.update(max_analyses_per_scan=0, max_change_analyses_per_scan=0)

    def tip(self):
        return self.remote.text("rev-parse", "main")

    def later(self, seconds):
        """outbox's clock, seconds from now (the undo window, the waits between tries)."""
        return patch("swall.outbox.time.time", return_value=time.time() + seconds)

    def mark(self, name):
        result = self.api.client_mark_read(GROUP, name)
        self.assertTrue(result["queued"], result)
        task, = result["tasks"]
        return task

    def push(self, name):
        """Marked as read and pushed."""
        task = self.mark(name)
        self.assertTrue(self.drain())
        self.assertNotIn(task["id"], self.store.read()["outbox"])
        return task

    def full_scan(self):
        with self.store.edit() as state:
            state["repos"][GROUP]["scan_incomplete"] = True
        with patch("swall.invites.follow_up"):
            failures = scan.scan(self.config, Store(self.store.data), launch=Mock(), gh_runner=Mock(return_value="[]"))
        self.assertEqual(failures, [])

    def waiting(self):
        """What waits to be reviewed, as the window lists it (not what has a receipt queued, nor what is handled)."""
        return {i["filename"]: self.store.item_key(i) for i in self.api._checked_queue()[1]}

    def receipt(self, name, folder=INBOX):
        return self.remote.blob("main", f"{folder}/{name}")

    def edit_on_the_remote(self, name):
        """The sender changes the letter: a new version, my receipt unticked again on the remote."""
        self.peer.run("pull", "--ff-only", "origin", "main")
        letter = self.peer.repo / INBOX / name
        letter.write_bytes(letter.read_bytes().replace(b"Fruit", b"Fruit, edited").replace(b"- [x] Wren", b"- [ ] Wren"))
        self.peer.run("commit", "-am", "edited")
        self.peer.run("push", "origin", "main")


class OutgoingTests(RemedyFixture):
    """T5: a read receipt goes out at once, a letter sent from the window after its undo window; what has not gone out
    is taken back, and nothing is pushed."""

    def test_a_read_receipt_goes_out_at_once(self):
        key = self.queue_key(A)
        self.api._outbox_wake.clear()
        result = self.api.client_mark_read(GROUP, A)
        task, = result["tasks"]
        self.assertEqual(sorted(task), ["filename", "group", "id", "kind"])
        self.assertNotIn("undo_until", result)
        row = self.store.read()["outbox"][task["id"]]
        self.assertFalse({"undo_until", "next_attempt"} & set(row))
        self.assertTrue(self.api._outbox_wake.is_set())   # the worker sends it now
        self.assertEqual(outbox.wait_seconds(self.store.read(), 5), 5)   # nothing to wait for after that
        self.assertEqual(self.waiting(), {})
        message = self.message(A)
        self.assertEqual((message["read_pending"], message["outbox_id"], message["attempts"]), (True, task["id"], 0))
        self.assertNotIn("undo_until", message)
        self.assertTrue(self.drain())
        self.assertIn(b"- [x] Wren", self.receipt(A))
        self.assertEqual(self.store.read()["handled"][key], "marked_read")

    def test_closed_before_it_went_out_it_goes_out_the_next_time(self):
        self.queue_key(A)
        self.mark(A)   # the window closes here: its worker sends nothing any more
        self.assertIn(b"- [ ] Wren", self.receipt(A))
        again = Store(self.store.data)
        self.assertTrue(outbox.drain_group(self.config, self.repo, again))
        self.assertIn(b"- [x] Wren", self.receipt(A))
        self.assertEqual(again.read()["outbox"], {})

    def test_one_queued_with_a_window_by_an_older_version_still_goes_out(self):
        self.queue_key(A)
        task = self.mark(A)
        due = time.time() + 10
        with self.store.edit() as state:   # as the version before queued it
            state["outbox"][task["id"]].update(undo_until=due, next_attempt=due)
        self.assertNotIn("undo_until", self.message(A))   # the page counts nothing down
        self.assertFalse(self.drain())
        with self.later(11):
            self.assertTrue(self.drain())
        self.assertIn(b"- [x] Wren", self.receipt(A))
        self.assertEqual(self.store.read()["outbox"], {})

    def test_taken_back_before_it_went_out_nothing_is_pushed_and_the_letter_waits_again(self):
        key = self.queue_key(A)
        before = self.tip()
        task = self.mark(A)
        result = self.api.client_cancel_outbox([task["id"]])
        self.assertEqual(result["results"][0]["outcome"], "cancelled")
        self.assertEqual(result["groups"], [GROUP])
        self.assertEqual(self.store.read()["outbox"], {})
        self.assertEqual(self.waiting(), {A: key})
        self.assertTrue(self.message(A)["pending"])
        with self.later(60):
            self.assertFalse(self.drain())
        self.assertEqual(self.tip(), before)
        self.assertIn(b"- [ ] Wren", self.receipt(A))

    def test_the_worker_sleeps_until_the_next_one_is_due(self):
        now = time.time()
        state = dict(outbox={"r": dict(status="pending", kind="compose", next_attempt=now + 3),
                             "d": dict(status="pending", kind="device", next_attempt=now + 1),
                             "f": dict(status="failed", kind="read", next_attempt=now + 1)})
        self.assertAlmostEqual(outbox.wait_seconds(state, 5, now), 3)
        self.assertEqual(outbox.wait_seconds(dict(outbox={}), 5, now), 5)
        self.assertEqual(outbox.wait_seconds(state, 2, now), 2)

    def test_being_the_last_to_read_is_said_before_it_is_marked(self):
        self.queue_key(A)
        self.queue_key(B)
        self.assertNotIn("archives", self.message(A))   # Moss has not read A: only said when so
        self.assertTrue(self.message(B)["archives"])    # B is to Wren only
        rows = {row["filename"]: row for row in self.api.drawer_data()["pending"] if row["kind"] == "letter"}
        self.assertEqual((rows[A].get("archives"), rows[B].get("archives")), (None, True))
        result = self.api.client_mark_read(GROUP, B)
        self.assertTrue(result["archives"])
        self.drain()
        self.assertIn(b"- [x] Wren", self.receipt(B, ARCHIVE))

    def test_several_marked_at_once_come_back_each_or_go_out_at_once(self):
        keys = [self.queue_key(A), self.queue_key(B)]
        for taken_back in (True, False):
            result = self.api.mark_read_many(keys)
            self.assertTrue(result["queued"])
            self.assertNotIn("undo_until", result)
            ids = [task["id"] for task in result["tasks"] if "undo_until" not in task]
            self.assertEqual(len(ids), 2)
            if taken_back:
                result = self.api.client_cancel_outbox(ids)
                self.assertEqual([row["outcome"] for row in result["results"]], ["cancelled", "cancelled"])
                self.assertEqual(sorted(self.waiting()), sorted([A, B]))
        self.assertTrue(self.drain())
        self.assertEqual((self.store.read()["outbox"], self.waiting()), ({}, {}))
        self.assertIn(b"- [x] Wren", self.receipt(A))
        self.assertIn(b"- [x] Wren", self.receipt(B, ARCHIVE))

    def test_a_letter_sent_from_the_window_waits_its_window_and_its_draft_comes_back(self):
        before = self.tip()
        args = (GROUP, ["Fern"], "闲聊", "pears", "Review the pear harvest.", False)
        preview = self.api.client_compose_preview(*args)
        result = self.api.client_compose_send(*args, preview["filename"], preview["sha256"], None,
                                              preview["status_sha256"])
        task, = result["tasks"]
        self.assertTrue(task["undo_until"])
        message = self.message(preview["filename"])
        self.assertTrue(message["send_pending"])
        self.assertEqual(message["undo_until"], task["undo_until"])
        with self.later(1):
            self.assertFalse(self.drain())
        result = self.api.client_cancel_outbox([task["id"]])
        row, = result["results"]
        self.assertEqual(row["outcome"], "cancelled")
        self.assertEqual((row["draft"]["body"], row["draft"]["to"], row["draft"]["subject"]),
                         ("Review the pear harvest.", ["Fern"], "pears"))
        self.assertEqual(self.store.read()["outbox"], {})
        with self.later(60):
            self.drain()
        self.assertEqual(self.tip(), before)


class CancelRaceTests(RemedyFixture):
    """T6: what is being pushed is not taken from under the push; what went out is finished as delivered."""

    def lost_push(self, name):
        """A push whose answer was lost: its commit is on the remote, the task still waits with its candidate."""
        task = self.mark(name)
        push = send.push_candidate

        def lost_response(*args):
            self.assertTrue(push(*args))
            return False

        with patch.object(send, "push_candidate", side_effect=lost_response):
            self.drain()
        row = self.store.read()["outbox"][task["id"]]
        self.assertTrue(row["plan"]["candidate"])
        self.assertEqual(row["attempts"], 1)
        return row

    def test_a_task_being_pushed_is_busy_and_stays(self):
        self.queue_key(A)
        task = self.mark(A)
        with groups.delivery_guard(self.repo, self.store):
            result = self.api.client_cancel_outbox([task["id"]])
        self.assertFalse(result["ok"])
        self.assertEqual((result["code"], result["results"][0]["outcome"]), ("busy", "busy"))
        self.assertIn(task["id"], self.store.read()["outbox"])

    def test_one_already_on_the_remote_is_finished_as_delivered(self):
        key = self.queue_key(A)
        row = self.lost_push(A)
        result = self.api.client_cancel_outbox([row["id"]])
        self.assertEqual(result["results"][0]["outcome"], "already_delivered")
        state = self.store.read()
        self.assertEqual(state["outbox"], {})
        self.assertEqual(state["handled"][key], "marked_read")
        self.assertEqual(self.waiting(), {})

    def test_unchecked_for_want_of_network_it_goes_and_the_next_scan_settles_it(self):
        key = self.queue_key(A)
        row = self.lost_push(A)
        with patch.object(Git, "fetch", side_effect=GitError("offline")):
            result = self.api.client_cancel_outbox([row["id"]])
        self.assertEqual(result["results"][0]["outcome"], "maybe_delivered")
        self.assertEqual(self.store.read()["outbox"], {})
        self.assertEqual(self.waiting(), {A: key})   # waits again, as far as this device knows
        self.full_scan()   # it did go out: the remote says read
        self.assertEqual(self.store.read()["handled"][key], "read_elsewhere")
        self.assertNotIn(A, self.waiting())

    def test_a_letter_that_maybe_went_still_owes_its_mention(self):
        args = (GROUP, ["Fern"], "闲聊", "pears", "Review the pear harvest.", True)
        preview = self.api.client_compose_preview(*args)
        task, = self.api.client_compose_send(*args, preview["filename"], preview["sha256"], None,
                                             preview["status_sha256"])["tasks"]
        push = send.push_candidate
        with self.later(outbox.UNDO_SECONDS + 1), \
                patch.object(send, "push_candidate", side_effect=lambda *a: push(*a) and False):
            self.drain()
        row = self.store.read()["outbox"][task["id"]]
        with patch.object(Git, "fetch", side_effect=GitError("offline")):
            result = self.api.client_cancel_outbox([task["id"]])
        entry, = result["results"]
        self.assertEqual(entry["outcome"], "maybe_delivered")
        self.assertEqual(entry["draft"]["body"], "Review the pear harvest.")
        retries = self.store.read()["mention_retries"]
        self.assertEqual(retries, {self.store.key(GROUP, preview["filename"], row["plan"]["candidate"]): ["Fern"]})

    def test_an_older_versions_plan_counts_as_the_candidate(self):
        state = dict(plans={"k": dict(candidate="c" * 40)}, outbox={})
        row = dict(kind="read", queue_key="k", group=GROUP, filename=A, pinned="p", blob="b")
        self.assertEqual(outbox._candidate(self.store, state, row), "c" * 40)
        self.assertEqual(outbox._candidate(self.store, state, dict(row, plan=dict(candidate="d" * 40))), "d" * 40)
        state["plans"]["k"]["filename"] = "reply.md"   # an old reply's plan: not this receipt's
        self.assertIsNone(outbox._candidate(self.store, state, row))

    def test_gone_meanwhile_is_said(self):
        self.queue_key(A)
        task = self.push(A)
        result = self.api.client_cancel_outbox([task["id"], "f" * 32])
        self.assertEqual([r["outcome"] for r in result["results"]], ["already_delivered", "gone"])
        self.assertFalse(self.api.client_cancel_outbox("not a list")["ok"])


class StuckTests(RemedyFixture):
    """Syncing for a long time (offline): the card says why, how often and when next; retry now, or cancel."""

    def offline(self, seconds):
        with self.later(seconds), patch.object(Git, "fetch", side_effect=GitError("offline")):
            self.drain()

    def test_offline_it_shows_the_error_and_can_be_retried_now_or_cancelled(self):
        key = self.queue_key(A)
        task = self.mark(A)
        self.assertFalse(self.api.client_retry_outbox(task["id"])["ok"])   # not tried yet: nothing to hurry
        self.offline(1)
        message = self.message(A)
        self.assertTrue(message["read_pending"])
        self.assertEqual(message["attempts"], 1)
        self.assertTrue(message["last_error"])
        self.assertGreater(message["next_attempt"], time.time())
        self.assertTrue(self.api.client_retry_outbox(task["id"])["queued"])
        self.assertEqual(self.store.read()["outbox"][task["id"]]["next_attempt"], 0)
        self.assertEqual(self.api.client_cancel_outbox([task["id"]])["results"][0]["outcome"], "cancelled")
        self.assertEqual(self.waiting(), {A: key})

    def test_after_six_tries_one_notice_and_it_still_goes_by_itself(self):
        self.queue_key(A)
        task = self.mark(A)
        for attempt in range(1, 9):
            row = self.store.read()["outbox"][task["id"]]
            self.offline(max(0, row.get("next_attempt", 0) - time.time()) + 1)   # each when it is due
            notices = [n for n in self.store.read()["notices"] if n.get("text_key") == "notice_delivery_stuck"]
            self.assertEqual(len(notices), int(attempt > outbox.STUCK_ATTEMPTS), attempt)
        # The tries made, as the card says them (it said "tries: 7" when the notice came).
        self.assertEqual(notices[0]["params"]["n"], outbox.STUCK_ATTEMPTS + 1)
        row = self.store.read()["outbox"][task["id"]]
        self.assertEqual(row["status"], "pending")
        with self.later(row["next_attempt"] - time.time() + 1):
            self.assertTrue(self.drain())
        self.assertIn(b"- [x] Wren", self.receipt(A))


class UnreadHereTests(RemedyFixture):
    """T7: unread here after the receipt went out; a full scan keeps it; read here again pushes nothing."""

    def test_unread_here_survives_a_full_scan_and_reading_it_again_pushes_nothing(self):
        key = self.queue_key(A)
        self.push(A)
        self.assertEqual(self.store.read()["handled"][key], "marked_read")
        result = self.api.client_mark_unread(GROUP, A)
        self.assertEqual(result["key"], key)
        state = self.store.read()
        self.assertNotIn(key, state["handled"])
        self.assertEqual(state["local_unread"][key]["status"], "marked_read")
        self.assertEqual(self.waiting(), {A: key})
        self.full_scan()
        self.assertEqual(self.waiting().get(A), key)
        message = self.message(A)
        self.assertTrue(message["pending"])
        self.assertTrue(message["local_unread"])
        self.assertFalse(message["unread"])   # the remote is read
        # Counted as waiting, but the user marked it so: it makes the tray blink and the window come up no more.
        self.assertNotIn(key, pending_keys(self.store.read()))
        self.assertIn(key, {self.store.item_key(i) for i in self.store.pending()})
        tip = self.tip()
        result = self.api.client_mark_read(GROUP, A)
        self.assertTrue(result["local"])
        self.assertNotIn("queued", result)
        state = self.store.read()
        self.assertEqual(state["outbox"], {})
        self.assertEqual(state["handled"][key], "marked_read")
        self.assertNotIn(key, state["local_unread"])
        self.assertNotIn(A, self.waiting())
        with self.later(60):
            self.assertFalse(self.drain())
        self.full_scan()
        self.assertEqual(self.tip(), tip)
        self.assertNotIn(A, self.waiting())

    def test_the_last_reader_unread_here_stays_although_the_letter_is_in_archive(self):
        key = self.queue_key(B)
        self.push(B)
        self.assertIn(b"- [x] Wren", self.receipt(B, ARCHIVE))
        self.api.client_mark_unread(GROUP, B)
        self.full_scan()   # B is not in inbox any more at this commit
        self.assertEqual(self.waiting().get(B), key)
        message = self.message(B)
        self.assertEqual(message["folder"], "archive")
        self.assertTrue(message["local_unread"] and message["pending"])
        self.full_scan()
        self.assertEqual(self.waiting().get(B), key)
        tip = self.tip()
        self.assertTrue(self.api.mark_read(key)["local"])
        self.assertEqual(self.store.read()["outbox"], {})
        self.assertNotIn(B, self.waiting())
        self.assertEqual(self.tip(), tip)

    def test_unread_here_after_the_scan_too_rebuilt_from_the_archive(self):
        key = self.queue_key(B)
        self.push(B)
        self.full_scan()
        self.assertNotIn(B, self.waiting())
        self.api.client_mark_unread(GROUP, B)
        self.assertEqual(self.waiting().get(B), key)
        self.full_scan()
        self.assertEqual(self.waiting().get(B), key)

    def test_unread_here_in_archive_waits_on_the_card_before_any_scan(self):
        self.queue_key(B)
        self.push(B)
        self.full_scan()
        self.api.client_mark_unread(GROUP, B)
        message = self.message(B)
        self.assertEqual(message["folder"], "archive")
        self.assertTrue(message.get("pending") and message.get("local_unread"), message)

    def test_ignored_and_unignored_it_is_unread_here_again_through_full_scans(self):
        key = self.queue_key(A)
        self.push(A)
        self.full_scan()   # as it goes: the scan after the push sees it read, then it is unread here
        self.api.client_mark_unread(GROUP, A)
        self.api.ignore(key)
        self.assertIn(key, self.store.read()["local_unread"])   # underneath the ignore
        message = self.message(A)
        self.assertEqual(message["handled"]["status"], "ignored")
        self.assertNotIn("local_unread", message)               # the card says ignored, only that
        self.full_scan()
        self.assertEqual(self.store.read()["handled"][key], "ignored")
        self.assertNotIn(A, self.waiting())
        self.api.client_unignore(GROUP, A)
        self.assertIn(key, self.store.read()["local_unread"])
        self.assertEqual(self.waiting().get(A), key)
        self.full_scan()   # not taken as read elsewhere: unread here, as before the ignore
        self.assertEqual(self.waiting().get(A), key)
        self.assertTrue(self.message(A)["local_unread"])
        tip = self.tip()
        self.assertTrue(self.api.mark_read(key)["local"])
        self.assertEqual(self.store.read()["outbox"], {})
        with self.later(60):
            self.assertFalse(self.drain())
        self.assertEqual(self.tip(), tip)

    def test_a_new_version_after_unread_here_waits_unread_on_the_remote_and_is_pushed_when_read(self):
        key = self.queue_key(A)
        self.push(A)
        self.api.client_mark_unread(GROUP, A)
        self.full_scan()
        self.edit_on_the_remote(A)
        self.full_scan()
        new_key = self.waiting().get(A)
        self.assertNotIn(new_key, (None, key))
        state = self.store.read()
        self.assertNotIn(key, state["local_unread"])          # the old version is read here again
        self.assertIn(new_key, pending_keys(state))           # the new one is news: it blinks again
        self.assertEqual(state["handled"][key], "marked_read")
        message = self.message(A)
        self.assertTrue(message["unread"] and message["pending"])
        self.assertNotIn("local_unread", message)
        rows = {row["filename"]: row for row in self.api.drawer_data()["pending"] if row["kind"] == "letter"}
        self.assertNotIn("local_unread", rows[A])
        # Left over all the same (a scan that stopped half way): only the waiting version's counts.
        with self.store.edit() as live:
            live["local_unread"][key] = dict(at=time.time(), status="marked_read")
        self.assertNotIn("local_unread", self.message(A))
        rows = {row["filename"]: row for row in self.api.drawer_data()["pending"] if row["kind"] == "letter"}
        self.assertNotIn("local_unread", rows[A])
        result = self.api.client_mark_read(GROUP, A)
        self.assertTrue(result.get("queued"), result)
        self.assertNotIn("local", result)

    def test_only_a_letter_read_on_the_remote_is_unread_here(self):
        self.queue_key(A)
        self.assertEqual(self.api.client_mark_unread(GROUP, A)["code"], "not_read")   # waiting, unread
        task = self.mark(A)
        self.assertEqual(self.api.client_mark_unread(GROUP, A)["code"], "queued")   # take that back instead
        self.api.client_cancel_outbox([task["id"]])
        self.api.ignore(self.store.item_key(self.store.pending()[0]))
        self.assertEqual(self.api.client_mark_unread(GROUP, A)["code"], "ignored")


class UnreadHereQuietTests(unittest.TestCase):
    """Unread here by the user's own hand: it waits and is counted, but neither makes the tray blink nor brings the
    window up at a scan (the user knows of it). Another version of the letter is news again."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.repo = dict(key=GROUP, me="Wren", branch="main", path=temp.name)
        self.item = dict(repo=GROUP, filename=A, fingerprint="f" * 64, blob_id="b" * 40, pinned="a" * 40)
        self.store.put(self.item)
        # A device that analyses: without a choice made, unanalysed mail never brings the window up (backends.mode).
        scan.backends.update_settings(self.store.data, {"ai_backend": "claude", "ai_config_backend": None})
        self.key = self.store.item_key(self.item)

    def comes_up(self):
        """Whether a scan's reminder would bring the window up now, as if nothing had been shown before (the path
        without a resident app: macOS)."""
        with self.store.edit() as state:
            state.pop("last_ui_launch", None)
        launch = Mock(return_value=0)
        with patch("swall.scan.resident_notifications", return_value=False):
            scan.maybe_launch_ui(self.store, [self.repo], launch)
        return launch.called

    def told(self):
        """What a scan leaves for the resident app on Windows to say as new mail (scan_mail; it shows and clears it)."""
        with patch("swall.scan.resident_notifications", return_value=True), \
                patch("swall.scan.desktop.is_running", return_value=True):
            scan.maybe_launch_ui(self.store, [self.repo], Mock())
        with self.store.edit() as state:
            return state.pop("scan_mail", [])

    def test_on_windows_no_new_mail_is_said_for_it(self):
        self.assertEqual(self.told(), [self.key])                  # waiting as such: said once
        self.assertEqual(self.told(), [])
        self.store.finish(self.item, "marked_read")
        self.assertEqual(self.told(), [])
        self.assertTrue(self.store.mark_unread_here(self.item))
        self.assertEqual(self.told(), [])                          # the user marked it so
        self.assertEqual(scan._summary(self.store, [self.repo])["attention"]["letters"], 1)   # still counted
        newer = dict(self.item, fingerprint="e" * 64, blob_id="c" * 40)
        self.store.put(newer)
        self.assertEqual(self.told(), [self.store.item_key(newer)])   # another version is news again

    def test_counted_without_a_blink_or_the_window_coming_up(self):
        # comes_up() lists the letters for the tray as a scan does (tray_letters); pending_keys reads that list.
        self.assertTrue(self.comes_up())                           # waiting as such: the window comes up
        self.assertIn(self.key, pending_keys(self.store.read()))   # and the tray blinks
        self.store.finish(self.item, "marked_read")
        self.assertTrue(self.store.mark_unread_here(self.item))
        self.assertFalse(self.comes_up())
        self.assertNotIn(self.key, pending_keys(self.store.read()))
        self.assertEqual(self.store.read()["tray_letters"], [self.key])
        self.assertEqual([self.store.item_key(i) for i in self.store.pending()], [self.key])
        self.assertEqual(scan._summary(self.store, [self.repo])["attention"]["letters"], 1)   # the tray's count
        newer = dict(self.item, fingerprint="e" * 64, blob_id="c" * 40)
        self.store.put(newer)
        self.assertTrue(self.comes_up())
        self.assertIn(self.store.item_key(newer), pending_keys(self.store.read()))


class IgnoreTests(RemedyFixture):
    """T8: an ignored letter keeps its queue item through full scans, and unignored it waits again."""

    def test_ignored_through_a_full_scan_and_back(self):
        key = self.queue_key(A)
        self.api.ignore(key)
        self.assertEqual(self.waiting(), {})
        self.assertEqual([self.store.item_key(i) for i in self.store.kept_items(GROUP)], [key])
        self.assertEqual(self.message(A)["handled"]["status"], "ignored")
        self.assertTrue(self.message(A)["handled"]["at"])
        self.full_scan()
        self.assertEqual(self.store.read()["handled"][key], "ignored")
        self.assertEqual([self.store.item_key(i) for i in self.store.kept_items(GROUP)], [key])
        self.assertEqual(self.api.client_unignore(GROUP, A)["groups"], [GROUP])
        self.assertNotIn(key, self.store.read()["handled"])
        self.assertEqual(self.waiting().get(A), key)
        self.assertTrue(self.message(A)["pending"])
        self.assertEqual(self.api.client_unignore(GROUP, A)["code"], "not_ignored")

    def test_unignore_after_another_recipient_ticks(self):
        key = self.queue_key(A)
        self.api.ignore(key)
        letter = self.peer.repo / ".bridge/inbox" / A
        letter.write_bytes(letter.read_bytes().replace(b"- [ ] Moss", b"- [x] Moss"))
        self.peer.run("commit", "-am", "Moss read it")
        self.peer.run("push", "origin", "main")
        self.full_scan()
        self.assertNotIn(A, self.waiting())
        kept, = self.store.kept_items(GROUP)
        self.assertEqual(self.store.read()["handled"][key], "ignored")
        self.api.client_unignore(GROUP, A)
        self.assertEqual(self.waiting().get(A), key)
        self.assertTrue(self.message(A)["pending"])
        self.assertEqual(kept["pinned"], self.tip())
        self.assertEqual(kept["blob_id"], self.remote.objects("main", ".bridge/inbox")[A][2])
        self.assertIn("- [x] Moss", kept["raw"])

    def test_ignored_and_read_elsewhere_meanwhile_leaves_the_queue(self):
        key = self.queue_key(A)
        self.api.ignore(key)
        letter = self.peer.repo / INBOX / A
        letter.write_bytes(letter.read_bytes().replace(b"- [ ] Wren", b"- [x] Wren"))
        self.peer.run("commit", "-am", "read elsewhere")
        self.peer.run("push", "origin", "main")
        self.full_scan()
        self.assertEqual(self.store.read()["handled"][key], "ignored")
        self.assertEqual(self.store.kept_items(GROUP), [])
        self.api.client_unignore(GROUP, A)   # read since: only not ignored any more
        self.assertNotIn(key, self.store.read()["handled"])
        self.assertNotIn(A, self.waiting())

    def test_an_older_version_left_in_the_queue_is_settled_once_the_new_one_is_handled(self):
        # The pop before the handled check (critic M5) gives an older version back to be settled as before.
        old_key = self.queue_key(A)
        old = self.store.pending()[0]
        self.edit_on_the_remote(A)
        self.full_scan()
        new_key = self.waiting().get(A)
        self.assertNotIn(new_key, (None, old_key))
        with self.store.edit() as state:
            state["handled"][new_key] = "marked_read"   # its receipt queued or pushed, the remote not seen yet
        write_json(self.store._queue_path(GROUP, A)[0], old)
        def queued():   # B waits too, after a full scan
            return [self.store.item_key(i) for i in self.store.pending() if i["filename"] == A]

        self.assertEqual(queued(), [old_key])
        self.full_scan()
        self.assertEqual(queued(), [])
        self.assertEqual(self.store.read()["handled"][old_key], "read_elsewhere")

    def test_ignored_by_an_older_version_is_rebuilt_from_the_reviewed_copy(self):
        key = self.queue_key(A)
        with self.store.edit() as state:
            state["handled"][key] = "ignored"
        self.store._discard(dict(repo=GROUP, filename=A, fingerprint=json.loads(key)[2]))   # not kept then
        self.assertEqual(self.waiting(), {})
        self.api.client_unignore(GROUP, A)
        self.assertEqual(self.waiting(), {A: key})
        self.assertTrue(self.store.pending()[0]["analysis_pending"])


class SeenAndNoticeTests(RemedyFixture):
    def test_seen_can_be_new_again(self):
        self.queue_key(A)
        blob = self.message(A)["blob"]
        self.assertTrue(self.api.client_mark_seen(GROUP, A, blob)["ok"])
        self.assertTrue(self.message(A)["seen"])
        self.assertTrue(self.api.client_mark_unseen(GROUP, A, blob)["ok"])
        self.assertFalse(self.message(A)["seen"])
        self.assertEqual(self.api.drawer_data()["groups"][0]["new"], 2)

    def test_a_notification_can_be_unread_again(self):
        with self.store.edit() as state:
            state["notices"] = [dict(id="n1", key=GROUP, label="orchard", kind="update", title="更新", text="x",
                                     at=time.time(), read=False)]
        self.api.client_mark_notices_read(["n1"])
        self.assertEqual(self.api.client_notices()["unread"], 0)
        self.assertTrue(self.api.client_mark_notices_unread(["n1"])["ok"])
        self.assertEqual(self.api.client_notices()["unread"], 1)
        self.assertNotIn("n1", self.store.read().get("notice_tray", []))   # not on the tray again
        self.assertFalse(self.api.client_mark_notices_unread("n1")["ok"])
