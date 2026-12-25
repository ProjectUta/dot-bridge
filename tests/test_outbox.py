"""Outbox integration with private local origins and fictional members."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from threading import Event
import time
from unittest.mock import Mock, patch

from main import entry
from swall import outbox, scan, send, webui
from swall.gitio import Git, GitError
from swall.state import Store
from tests.git_fixture import RepositoryFixture


GROUP = "garden/orchard"
OTHER = "garden/library"
A = "20261210-1000-pears.md"
B = "20261210-1001-apples.md"
INBOX, ARCHIVE = ".bridge/inbox", ".bridge/archive"
ROSTER = "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| Fern | PC |\n| Wren | PC |\n| Moss | PC |\n"


class OutboxFixture(RepositoryFixture):
    clone_names = ("writer", "reader")
    author, email = "Fixture", "fixture@example.invalid"

    @staticmethod
    def seed_files(root):
        inbox = root / INBOX
        inbox.mkdir(parents=True)
        (inbox.parent / "contracts.md").write_text(ROSTER, encoding="utf8")
        for name, to, receipts in ((A, "Wren, Moss", "- [ ] Moss\n"), (B, "Wren", "")):
            text = f"---\nfrom: Fern\nto: {to}\ntype: 请求\n---\nFruit\n## 已读确认\n- [ ] Wren\n{receipts}"
            (inbox / name).write_bytes(text.encode())

    def setUp(self):
        super().setUp()
        # Delivery itself is tested here: no undo window first (test_remedy has the window's own tests).
        self.enterContext(patch.object(outbox, "UNDO_SECONDS", 0))
        self.peer, self.reader = self.clones
        self.remote = Git(self.origin)
        self.sha = self.reader.pin("main")
        self.store = Store(self.folder / "state")
        self.repo = dict(github=GROUP, branch="main", me="Wren", path=str(self.reader.repo))
        self.config = dict(repos=[self.repo], max_letter_bytes=65536, gh_path="fixture-gh")
        self.api = webui.Api(self.config, self.store)
        with self.store.edit() as state:
            state["repos"][GROUP] = dict(checked_sha=self.sha, approved_sha=self.sha)

    def queue_key(self, name):
        item = send.inbox_read_item(self.config, self.repo, self.sha, name, state=None)
        self.store.put(dict(item, parsed={"sender": "Fern", "to": ["Wren", "Moss"] if name == A else ["Wren"]}))
        return self.store.item_key(item)

    def message(self, name):
        return next(m for m in self.api.chat_data(GROUP)["messages"] if m["filename"] == name)

    def drain(self):
        return outbox.drain_group(self.config, self.repo, self.store)

    def handoff(self, *names):
        webui.backends.save_selection(self.config, self.store.data, "none")
        keys = [self.queue_key(name) for name in names]
        for item in self.store.pending():
            raw = self.reader.blob(self.sha, f"{INBOX}/{item['filename']}").decode()
            self.store.put(dict(item, raw=raw))
        preview = self.api.handoff_preview([{"group": GROUP, "filename": name, "blob": None} for name in names])
        with patch("swall.handoff._open_target"), \
                patch.object(Git, "fetch", side_effect=AssertionError("network at handoff")):
            result = self.api.handoff_confirm(preview["token"], "file")
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.store.read()["handled"], {})   # opening the folder is not a read
        return keys


class OutboxTests(OutboxFixture):
    def test_handoff_queues_no_receipt_and_the_group_stays_unread(self):
        self.assertEqual(self.api.drawer_data()["groups"][0]["unread"], 2)
        key, = self.handoff(A)
        self.assertEqual(Store(self.store.data).read()["outbox"], {})
        self.assertFalse(self.api._outbox_wake.is_set())
        self.assertEqual(self.api.drawer_data()["groups"][0]["unread"], 2)
        self.assertFalse(self.message(A).get("read_pending"))
        self.assertEqual([self.store.item_key(i) for i in self.store.pending()], [key])
        self.assertEqual(self.store.read()["handoffs"][key][-1]["outcome"], "folder")

    def test_batch_handoff_then_mark_read_delivers_only_own_ticks_and_keeps_cli_review(self):
        keys = self.handoff(A, B)
        self.assertEqual(self.store.read()["outbox"], {})
        before = self.store.read()["handoffs"]
        for name in (A, B):
            self.assertTrue(self.api.client_mark_read(GROUP, name)["queued"])
        self.assertEqual(self.api.client_groups()[0]["unread"], 0)
        self.assertTrue(self.drain())
        state = self.store.read()
        self.assertEqual(state["outbox"], {})
        self.assertEqual(state["handoffs"], before)
        self.assertEqual([state["handled"][key] for key in keys], ["marked_read", "marked_read"])
        self.assertEqual(self.api.client_groups()[0]["unread"], 0)
        self.assertNotIn(B, self.remote.objects("main", INBOX))
        for name, folder in ((A, INBOX), (B, ARCHIVE)):
            original = self.reader.blob(self.sha, f"{INBOX}/{name}")
            self.assertEqual(self.remote.blob("main", f"{folder}/{name}"),
                             original.replace(b"- [ ] Wren", b"- [x] Wren"))
        records = list((self.store.data / "handoff").glob("*.json"))
        self.assertEqual(len(records), 2)
        for record in records:
            for cmd, flags, expected in (("verify-handoff", [], 1), ("ff-reviewed", ["--yes"], 0)):
                self.assertEqual(entry([cmd, "--id", record.stem, *flags], store=self.store, config=self.config),
                                 expected)
        self.assertEqual(self.reader.text("rev-parse", "HEAD"), self.sha)

    def test_marking_read_after_a_handoff_survives_offline_rejection_and_retry(self):
        key, = self.handoff(A)
        self.assertTrue(self.api.client_mark_read(GROUP, A)["queued"])
        with patch.object(Git, "fetch", side_effect=GitError("offline")):
            self.drain()
        row, = self.store.read()["outbox"].values()
        self.assertEqual(row["status"], "pending")
        self.assertGreater(row["next_attempt"], 0)
        with self.store.edit() as state:
            state["outbox"][row["id"]]["next_attempt"] = 0
        with patch.object(send, "push_candidate", side_effect=ValueError("rejected")):
            self.drain()
        state = self.store.read()
        self.assertEqual(state["outbox"][row["id"]]["status"], "failed")
        self.assertEqual(state["notices"][0]["kind"], "delivery_failed")
        self.assertTrue(self.message(A)["unread"])
        self.assertNotIn(key, state["handled"])
        self.assertTrue(self.api.client_retry_outbox(row["id"])["queued"])
        self.drain()
        state = self.store.read()
        self.assertFalse(state["outbox"])
        self.assertEqual(self.store.pending(), [])
        self.assertEqual(state["handled"][key], "marked_read")
        self.assertEqual(len(state["handoffs"][key]), 1)

    def compose(self, *, mention=False, kind="闲聊", subject="pears"):
        args = (GROUP, ["Fern"], kind, subject, "Review the pear harvest.", mention)
        preview = self.api.client_compose_preview(*args)
        self.assertTrue(preview["ok"], preview)
        with patch.object(Git, "fetch", side_effect=AssertionError("network at confirmation")):
            result = self.api.client_compose_send(*args, preview["filename"], preview["sha256"],
                                                  None, preview["status_sha256"])
        self.assertTrue(result.get("queued"), result)
        return result["filename"]

    def test_a_letter_goes_out_on_a_later_day_than_it_was_written(self):
        for written, sent in ((datetime(2026, 12, 25, 23, 59), datetime(2026, 12, 26, 0, 0)),     # at midnight
                              (datetime(2026, 12, 30, 9, 0), datetime(2027, 1, 2, 9, 0))):        # days offline
            with self.subTest(written=written), patch.object(send, "datetime", Mock(wraps=datetime)) as clock:
                clock.now.return_value = written
                name = self.compose(kind="请求", subject=f"pears {written:%d}")
                clock.now.return_value = sent
                self.drain()
                self.assertEqual(self.store.read()["outbox"], {})
                self.assertIn(b"Review the pear harvest.", self.remote.blob("main", f"{INBOX}/{name}"))
                status = self.remote.blob("main", ".bridge/status/Wren.md").decode()
                self.assertIn(f"更新于 {written:%Y-%m-%d}", status)
                self.assertIn(f"| {written:%m-%d} | Fern |", status)
                self.reader.fetch("main")
                self.sha = self.reader.pin("main")       # reviewed, so that the next one can be written
                with self.store.edit() as state:
                    state["repos"][GROUP] = dict(checked_sha=self.sha, approved_sha=self.sha)

    def test_batch_persists_optimism_then_one_candidate_and_push(self):
        keys = [self.queue_key(name) for name in (A, B)]
        with patch.object(Git, "fetch", side_effect=AssertionError("network at click")):
            result = self.api.mark_read_many(keys)
        self.assertTrue(result["queued"])
        self.assertEqual(result["done"], 2)
        state = Store(self.store.data).read()
        self.assertEqual(len(state["outbox"]), 2)
        self.assertEqual(state["handled"], {})
        self.assertEqual(self.api.drawer_data()["pending"], [])
        for name in (A, B):
            self.assertTrue(self.message(name)["read_pending"])
            self.assertFalse(self.message(name)["unread"])
        with patch.object(send, "push_candidate", wraps=send.push_candidate) as push:
            self.drain()
            push.assert_called_once()
        state = self.store.read()
        self.assertEqual(state["outbox"], {})
        self.assertEqual(state["handled"], dict.fromkeys(keys, "marked_read"))
        self.assertEqual(state["repos"][GROUP], dict(checked_sha=self.sha, approved_sha=self.sha))
        self.assertEqual(self.remote.text("rev-parse", "main^"), self.sha)
        self.assertEqual(set(self.remote.diff_modes(self.sha, "main")),
                         {f"{INBOX}/{A}", f"{INBOX}/{B}", f"{ARCHIVE}/{B}"})

    def test_cross_group_separate_pushes_and_incremental_view(self):
        self.peer.run("push", "origin", "HEAD:refs/heads/library")
        repo = dict(self.repo, github=OTHER, branch="library")
        self.config["repos"].append(repo)
        self.api = webui.Api(self.config, self.store)
        with self.store.edit() as state:
            state["repos"][OTHER] = dict(checked_sha=self.sha)
        other = send.inbox_read_item(self.config, repo, self.sha, B, state=None)
        self.store.put(dict(other, parsed={"sender": "Fern", "to": ["Wren"]}))
        self.api.drawer_data()
        with patch.object(self.api, "_history", wraps=self.api._history) as listing:
            self.api.drawer_data(groups=[OTHER])
            self.assertEqual([call.args[0] for call in listing.call_args_list], [OTHER])
        with patch.object(self.api, "_refresh") as refresh:
            result = self.api.mark_read_many([self.queue_key(A), self.store.item_key(other)])
        self.assertTrue(result["queued"], result)
        refresh.assert_called_once_with(groups=sorted([GROUP, OTHER]), kinds=["pending", "history"])
        with patch.object(send, "push_candidate", wraps=send.push_candidate) as pushes:
            self.drain()
            outbox.drain_group(self.config, repo, self.store)
        self.assertEqual([call.args[1] for call in pushes.call_args_list], ["main", "library"])

    def test_renderers_share_one_snapshot_per_event(self):
        self.api._refresh(groups=[GROUP], kinds=["history", "pending"])
        version = self.api._refresh_version
        with patch.object(self.store, "snapshot", wraps=self.store.snapshot) as snapshot, \
                patch.object(self.api, "_read_settings", wraps=self.api._read_settings) as settings:
            self.assertTrue(self.api.drawer_data([GROUP], version)["ok"])
            self.assertTrue(self.api.chat_data(GROUP, [GROUP], version)["ok"])
            self.assertIn("letters", self.api.get_state(version))
        snapshot.assert_called_once()
        settings.assert_called_once()

    def test_read_survives_another_recipient_ticking(self):
        key = self.queue_key(A)
        self.assertTrue(self.api.mark_read_many([key])["queued"])
        path = self.peer.repo / INBOX / A
        path.write_bytes(path.read_bytes().replace(b"- [ ] Moss", b"- [x] Moss"))
        self.peer.run("commit", "-am", "receipt")
        self.peer.run("push", "origin", "main")
        self.drain()
        self.assertEqual(self.store.read()["handled"][key], "marked_read")
        archived = self.remote.blob("main", f"{ARCHIVE}/{A}")
        self.assertIn(b"- [x] Moss", archived)
        self.assertIn(b"- [x] Wren", archived)

    def test_read_accepts_ticks_since_bridge_approval_and_rejects_undo(self):
        repo = dict(self.repo, scope="bridge")
        path = self.peer.repo / INBOX / A
        original = path.read_bytes()
        approved = self.sha
        for raw, allowed in ((original.replace(b"- [ ] Moss", b"- [x] Moss"), True), (original, False)):
            path.write_bytes(raw)
            self.peer.run("commit", "-am", "receipt change")
            self.peer.run("push", "origin", "main")
            self.reader.fetch("main")
            checked = self.reader.pin("main")
            item = send.inbox_read_item(self.config, repo, checked, A, state=None)
            record = dict(approved_sha=approved, checked_sha=checked)
            if allowed:
                task = outbox.read_task(self.config, repo, self.store, item, record=record)
                self.assertEqual(task["blob"], item["blob_id"])
            else:
                with self.assertRaises(send.PreviewExpired):
                    outbox.read_task(self.config, repo, self.store, item, record=record)
            approved = checked

    def test_changed_letter_does_not_block_other_read(self):
        keys = [self.queue_key(name) for name in (A, B)]
        self.assertTrue(self.api.mark_read_many(keys)["queued"])
        path = self.peer.repo / INBOX / A
        path.write_bytes(path.read_bytes().replace(b"Fruit", b"Changed"))
        self.peer.run("commit", "-am", "changed content")
        self.peer.run("push", "origin", "main")
        with patch.object(send, "push_candidate", wraps=send.push_candidate) as push:
            self.drain()
            push.assert_called_once()
        state = self.store.read()
        self.assertEqual(state["handled"], {keys[1]: "marked_read"})
        failed, = state["outbox"].values()
        self.assertEqual((failed["filename"], failed["status"]), (A, "failed"))
        self.assertIn(A, state["notices"][0]["text"])
        self.assertTrue(self.message(A)["unread"])

    def change_letter(self):
        """The sender changes letter A."""
        path = self.peer.repo / INBOX / A
        path.write_bytes(path.read_bytes().replace(b"Fruit", b"Changed"))
        self.peer.run("commit", "-am", "changed content")
        self.peer.run("push", "origin", "main")

    def follow(self):
        """A scan has checked what the remote has now."""
        self.reader.fetch("main")
        tip = self.reader.pin("main")
        with self.store.edit() as state:
            state["repos"][GROUP].update(checked_sha=tip, approved_sha=tip)

    def test_a_failed_receipt_of_an_earlier_version_does_not_stop_the_new_one(self):
        self.assertTrue(self.api.client_mark_read(GROUP, A)["queued"])
        self.change_letter()
        self.drain()
        failed, = self.store.read()["outbox"].values()
        self.assertEqual(failed["status"], "failed")
        # Control: the version it was for is still the one shown. It is retried or discarded, not queued twice.
        row = self.message(A)
        self.assertEqual((row["delivery_failed"], row.get("receipt_replaceable")), ("read", None))
        self.assertFalse(self.api.client_mark_read(GROUP, A)["ok"])
        self.assertEqual(list(self.store.read()["outbox"]), [failed["id"]])
        self.follow()
        row = self.message(A)
        self.assertEqual((row["delivery_failed"], row["receipt_replaceable"], row["unread"]), ("read", True, True))
        self.assertTrue(self.api.client_mark_read(GROUP, A)["queued"])
        task, = self.store.read()["outbox"].values()
        self.assertEqual((task["status"], task["id"] == failed["id"]), ("pending", False))
        self.assertTrue(self.drain())
        self.assertEqual(self.store.read()["outbox"], {})
        raw = self.remote.blob("main", f"{INBOX}/{A}")
        self.assertIn(b"Changed", raw)
        self.assertIn(b"- [x] Wren", raw)

    def test_a_waiting_receipt_of_an_earlier_version_makes_way_unless_it_may_have_gone_out(self):
        self.assertTrue(self.api.client_mark_read(GROUP, A)["queued"])
        old, = self.store.read()["outbox"].values()
        self.change_letter()
        self.follow()
        with self.store.edit() as state:
            state["outbox"][old["id"]]["plan"] = dict(candidate="c" * 40)   # pushed maybe, the answer lost
        self.assertFalse(self.api.client_mark_read(GROUP, A)["ok"])
        with self.store.edit() as state:
            state["outbox"][old["id"]].pop("plan")
        self.assertTrue(self.api.client_mark_read(GROUP, A)["queued"])
        task, = self.store.read()["outbox"].values()
        self.assertNotEqual(task["id"], old["id"])
        self.assertTrue(self.drain())
        self.assertIn(b"- [x] Wren", self.remote.blob("main", f"{INBOX}/{A}"))

    def test_a_receipt_replaced_while_its_push_is_prepared_holds_the_others_back_one_round_only(self):
        keyb = self.queue_key(B)
        for name in (A, B):
            self.assertTrue(self.api.client_mark_read(GROUP, name)["queued"])
        old = next(task for task in self.store.read()["outbox"].values() if task["filename"] == A)
        build, built = send._build, []

        def replaced(*args):
            if not built:
                with self.store.edit() as state:   # as enqueue_task does for a new version of A, marked as read
                    del state["outbox"][old["id"]]
                    state["outbox"]["new"] = dict(old, id="new", blob="e" * 40, fingerprint="f" * 64,
                                                  next_attempt=time.time() + 600)
            built.append(1)
            return build(*args)

        with patch.object(send, "_build", replaced):
            self.drain()
            self.assertEqual(self.remote.text("rev-parse", "main"), self.sha)   # what was built had both: not pushed
            waiting = {task["filename"]: (task["status"], task.get("plan")) for task in
                       self.store.read()["outbox"].values()}
            self.assertEqual(waiting, {A: ("pending", None), B: ("pending", None)})
            self.drain()
        self.assertEqual(len(built), 2)
        state = self.store.read()
        self.assertEqual((list(state["outbox"]), state["handled"]), (["new"], {keyb: "marked_read"}))
        self.assertIn(b"- [ ] Wren", self.remote.blob("main", f"{INBOX}/{A}"))

    def test_network_backoff_and_readonly_rejects_even_deferred(self):
        self.assertTrue(self.api.client_mark_read(GROUP, A)["queued"])
        with patch("swall.outbox.time.time", return_value=100), patch.object(Git, "fetch", side_effect=GitError("offline")) as fetch:
            self.drain()
            self.drain()
            fetch.assert_called_once()
        row, = self.store.read()["outbox"].values()
        self.assertEqual((row["attempts"], row["next_attempt"], row["status"]), (1, 130, "pending"))
        with patch("swall.outbox.time.time", return_value=130), patch.object(Git, "fetch", side_effect=GitError("offline")):
            self.drain()
        self.assertEqual(self.store.read()["outbox"][row["id"]]["next_attempt"], 190)
        self.repo["readonly"] = True
        self.drain()
        self.drain()
        self.assertTrue(self.message(A)["unread"])
        state = self.store.read()
        notice, = state["notices"]
        self.assertEqual((notice["kind"], notice["title"]), ("delivery_failed", "已读未同步"))
        self.assertIn(A, notice["text"])
        self.assertEqual(state["outbox"][row["id"]]["status"], "failed")
        self.repo["readonly"] = False
        self.assertTrue(self.api.client_retry_outbox(row["id"])["queued"])
        self.drain()
        self.assertFalse(self.store.read()["outbox"])

    def test_unsupported_remote_version_blocks_queued_delivery(self):
        self.assertTrue(self.api.client_mark_read(GROUP, A)["queued"])
        compose = self.compose()
        (self.peer.repo / ".bridge/VERSION").write_text("2\n", encoding="utf8")
        self.peer.run("add", ".bridge/VERSION")
        self.peer.run("commit", "-m", "bump protocol")
        self.peer.run("push", "origin", "main")
        tip = self.remote.text("rev-parse", "main")
        with patch.object(send, "push_candidate", side_effect=AssertionError("pushed onto unsupported version")):
            self.drain()
        self.assertEqual(self.remote.text("rev-parse", "main"), tip)
        rows = {r["kind"]: r for r in self.store.read()["outbox"].values()}
        self.assertEqual(set(rows), {"read", "compose"})
        self.assertTrue(all(r["status"] == "failed" and "协议版本" in r["last_error"] for r in rows.values()))
        self.assertEqual(rows["compose"]["filename"], compose)

    def test_delivery_origin_checks_all_urls_and_github_identity(self):
        https = "https://github.com/garden/orchard.git"
        for push in ("git@github.com:garden/orchard", "ssh://git@github.com/Garden/Orchard.git"):
            self.reader.run("config", "remote.origin.url", https)
            self.reader.run("config", "remote.origin.pushurl", push)
            send.check_delivery_target(self.reader, self.repo, self.sha)
        for field in ("url", "pushurl"):
            self.reader.run("config", "--add", "remote.origin." + field, https)
            with self.assertRaises(ValueError):
                send.check_delivery_target(self.reader, self.repo, self.sha)
            self.reader.run("config", "--replace-all", "remote.origin." + field, https)
        for field in ("url", "pushurl"):
            self.reader.run("config", "--add", "remote.origin." + field, https)
        with self.assertRaises(ValueError):
            send.check_delivery_target(self.reader, self.repo, self.sha)
        for field in ("url", "pushurl"):
            self.reader.run("config", "--replace-all", "remote.origin." + field, "git@work-alias:garden/orchard")
        send.check_delivery_target(self.reader, self.repo, self.sha)
        for field in ("url", "pushurl"):
            self.reader.run("config", "remote.origin." + field, https + "other")
        with self.assertRaises(ValueError):
            send.check_delivery_target(self.reader, self.repo, self.sha)

    def test_diverging_push_url_blocks_delivery(self):
        self.assertTrue(self.api.client_mark_read(GROUP, A)["queued"])
        elsewhere = self.folder / "elsewhere.git"
        Git(self.folder).run("init", "--bare", "-q", str(elsewhere))
        self.reader.run("remote", "set-url", "--push", "origin", str(elsewhere))
        tip = self.remote.text("rev-parse", "main")
        self.drain()
        self.assertEqual(self.remote.text("rev-parse", "main"), tip)
        row, = self.store.read()["outbox"].values()
        self.assertEqual(row["status"], "failed")
        self.assertIn("推送地址", row["last_error"])
        self.assertFalse(Git(elsewhere).text("for-each-ref"))

    def test_process_loss_after_push_recovers_batch_without_build_or_push(self):
        self.api.mark_read_many([self.queue_key(A), self.queue_key(B)])
        with patch.object(outbox, "_finish", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.drain()
        self.store = Store(self.store.data)
        tip = self.remote.text("rev-parse", "main")
        with patch.object(send, "_build", side_effect=AssertionError), patch.object(send, "push_candidate", side_effect=AssertionError):
            self.drain()
        self.assertTrue(all(r["candidate"] == tip for r in self.store.read()["published"][GROUP].values()))
        self.assertEqual(self.store.read()["outbox"], {})

    def test_compose_published_before_scan_and_mention_retries(self):
        name = self.compose(mention=True)
        self.assertTrue(self.message(name)["send_pending"])
        with patch.object(send, "_post", side_effect=AssertionError("mention in publication")):
            self.drain()
        self.assertFalse(self.message(name)["send_pending"])
        self.assertTrue(self.message(name)["mention_pending"])
        key, = self.store.read()["mention_retries"]
        sha = json.loads(key)[2]
        self.assertEqual(self.remote.text("rev-parse", "main"), sha)
        outbox.deliver_mentions(self.config, self.repo, self.store, Mock(side_effect=OSError("offline")))
        self.assertTrue(self.message(name)["mention_pending"])
        outbox.deliver_mentions(self.config, self.repo, self.store, Mock(return_value="[]"))
        self.assertFalse(self.message(name).get("mention_pending"))
        self.assertEqual(self.store.read()["mention_retries"], {})

    def test_quitting_finishes_the_letter_on_its_way_and_keeps_the_others(self):
        # Letters to the same group go out one push at a time. The user quits during the first push.
        names = [self.compose(subject=f"pears {number}") for number in range(3)]
        self.assertTrue(self.api.client_mark_read(GROUP, B)["queued"])
        quit_, push = [], send.push_candidate

        def pushed(*args):
            quit_.append(True)
            return push(*args)

        def quitting():
            return bool(quit_)

        def waiting():
            return sorted(row["filename"] for row in self.store.read()["outbox"].values()
                          if (row["status"], row["attempts"]) == ("pending", 0))

        self.config.update(max_analyses_per_scan=0, max_change_analyses_per_scan=0)
        for by_scan in (False, True):                                 # the windows' worker, then a scan
            with self.subTest(by_scan=by_scan), patch.object(send, "push_candidate", side_effect=pushed) as pushes:
                before = waiting()
                if by_scan:
                    with patch.object(scan, "_quitting", quitting), patch("swall.scan.maybe_launch_ui") as show:
                        self.assertEqual(scan.scan(self.config, self.store, gh_runner=Mock(return_value="[]")), [])
                    show.assert_not_called()
                else:
                    self.assertTrue(outbox.drain_group(self.config, self.repo, self.store, quitting=quitting))
                pushes.assert_called_once()
                self.assertEqual(len(waiting()), len(before) - 1)
                outbox.drain_group(self.config, self.repo, self.store, quitting=quitting)
                pushes.assert_called_once()                           # asked before the first one, too
                quit_.clear()
        left = waiting()
        with patch.object(send, "push_candidate", side_effect=pushed) as pushes:
            self.drain()                                              # opened again; main.py send never asks
            self.assertEqual(pushes.call_count, len(left))
        self.assertEqual(waiting(), [])
        sent = self.remote.objects("main", INBOX)
        self.assertTrue(all(name in sent for name in names))

    def test_quitting_stops_before_the_next_mention(self):
        for number in range(2):
            self.compose(mention=True, subject=f"pears {number}")
        self.drain()
        self.assertEqual(len(self.store.read()["mention_retries"]), 2)
        runner = Mock(return_value="[]")
        for left in (1, 0):
            before = runner.call_count
            outbox.deliver_mentions(self.config, self.repo, self.store, runner,
                                    quitting=lambda: runner.call_count > before)
            self.assertEqual(len(self.store.read()["mention_retries"]), left)

    def test_scan_resumes_queued_work_and_retires_local_history(self):
        name = self.compose()
        self.assertTrue(self.api.client_mark_read(GROUP, B)["queued"])
        self.config.update(max_analyses_per_scan=0, max_change_analyses_per_scan=0)
        with patch("swall.invites.follow_up"):
            failures = scan.scan(self.config, Store(self.store.data), launch=Mock(), gh_runner=Mock(return_value="[]"))
        self.assertEqual(failures, [])
        state = self.store.read()
        self.assertFalse(state["outbox"])
        self.assertFalse(state["published"].get(GROUP))
        self.assertNotIn(B, state["repos"][GROUP]["inbox_oids"])
        self.assertEqual(state["repos"][GROUP]["checked_sha"], self.remote.text("rev-parse", "main"))
        self.assertEqual(self.message(name)["filename"], name)

    def test_lost_compose_response_recovers_and_schedules_one_mention(self):
        name = self.compose(mention=True)
        push = send.push_candidate
        def lost_response(*args):
            self.assertTrue(push(*args))
            return False
        with patch.object(send, "push_candidate", side_effect=lost_response):
            self.drain()
        self.store = Store(self.store.data)
        row, = self.store.read()["outbox"].values()
        with patch("swall.outbox.time.time", return_value=row["next_attempt"] + 1), \
                patch.object(send, "_build", side_effect=AssertionError), \
                patch.object(send, "push_candidate", side_effect=AssertionError):
            self.drain()
        state = self.store.read()
        self.assertEqual(state["outbox"], {})
        self.assertEqual(list(state["mention_retries"]), [self.store.key(GROUP, name, row["plan"]["candidate"])])
        self.assertEqual(self.remote.text("rev-parse", "main^"), self.sha)

    def test_readonly_after_lost_response_reconciles_with_read_access(self):
        name = self.compose()
        with patch.object(outbox, "_finish", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.drain()
        self.repo["readonly"] = True
        with patch.object(Git, "fetch", side_effect=GitError("offline")):
            self.drain()
        task, = self.store.read()["outbox"].values()
        self.assertEqual(task["status"], "pending")
        with patch.object(Git, "fetch", side_effect=AssertionError):
            self.assertFalse(self.drain())
        with patch("swall.outbox.time.time", return_value=task["next_attempt"]), \
                patch.object(send, "push_candidate", side_effect=AssertionError):
            self.drain()
        state = self.store.read()
        self.assertEqual(state["outbox"], {})
        self.assertEqual(state["published"][GROUP][name]["candidate"], self.remote.text("rev-parse", "main"))

    def test_compose_hash_refused_and_original_draft_available(self):
        name = self.compose(kind="提问")
        path = self.peer.repo / ".bridge/status/Wren.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text("local profile\n## 聊天记忆\n| 日期 | 和谁 | 项目 | 聊了什么 | 状态 | 来源 |\n"
                        "| --- | --- | --- | --- | --- | --- |\n", encoding="utf8")
        self.peer.run("add", ".bridge/status/Wren.md")
        self.peer.run("commit", "-m", "profile changed")
        self.peer.run("push", "origin", "main")
        with patch.object(send, "push_candidate", side_effect=AssertionError):
            self.drain()
            self.drain()
        row = self.message(name)
        self.assertEqual(row["delivery_failed"], "compose")
        self.assertEqual(self.store.read()["notices"][0]["title"], "信件未发出")
        draft = self.api.client_outbox_draft(row["outbox_id"])
        self.assertEqual((draft["body"], draft["recipients"]), ("Review the pear harvest.", ["Fern"]))
        self.assertFalse(self.api.client_retry_outbox(row["outbox_id"])["ok"])
        result = self.api.client_cancel_outbox([row["outbox_id"]])
        self.assertEqual(result["results"][0]["outcome"], "cancelled")
        self.assertEqual(result["results"][0]["draft"]["body"], "Review the pear harvest.")
        self.assertEqual(self.store.read()["outbox"], {})

    def test_seen_during_delivery_and_stale_version(self):
        self.api.client_mark_read(GROUP, B)
        blob = self.message(A)["blob"]
        entered, release = Event(), Event()
        real_fetch = Git.fetch
        def wait_fetch(git, branch):
            entered.set()
            if not release.wait(30):
                raise AssertionError("unreleased delivery")
            return real_fetch(git, branch)
        with patch.object(Git, "fetch", wait_fetch), ThreadPoolExecutor(max_workers=1) as pool:
            worker = pool.submit(self.drain)
            try:
                self.assertTrue(entered.wait(30))
                with self.api._write_lock, patch.object(Git, "objects", side_effect=AssertionError):
                    self.assertEqual(self.api.client_mark_seen(GROUP, A, blob), {"ok": True})
                    self.assertEqual(self.api.client_mark_seen(GROUP, A, "0" * 40), {"ok": False, "stale": True})
            finally:
                release.set()
            worker.result(60)
