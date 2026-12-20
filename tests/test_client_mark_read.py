from unittest.mock import Mock, patch

from swall import handoff, outbox, send, webui
from swall.analyze import SCHEMA_VERSION
from swall.gitio import Git
from swall.parser import parse_letter
from swall.state import Store
from tests.git_fixture import RepositoryFixture
from tests.helpers.backend import confirm_backend
from tests.test_analyze import VALID


UNREAD = "20261211-1000-unread.md"
READ = "20261211-1001-read.md"
ARCHIVED = "20261211-1002-archive.md"
MALFORMED = "20261211-1003-invalid.md"
OTHER_RECIPIENT = "20261211-1004-other.md"
BAD_ENCODING = "20261211-1005-encoding.md"
MISSING = "20261211-1006-missing.md"
ROSTER = "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| Alice | Mac |\n| Me | Windows |\n| Bob | Mac |\n"
RAW = "---\nfrom: Alice\nto: Me, Bob\ntype: 请求\n---\n- [ ] Me\n\n## 已读确认\n- [ ] Me\n- [ ] Bob\n".encode()
MARKED = RAW.replace(b"- [ ] Me\n- [ ] Bob", b"- [x] Me\n- [ ] Bob")
SUCCESS = {"ok": True, "queued": True, "groups": ["chat"]}


def queued(result):
    """What the tests here compare: the undo window's fields (test_remedy) aside."""
    return {k: v for k, v in result.items() if k not in ("tasks", "undo_until", "archives")}


class ClientInboxFixture(RepositoryFixture):
    clone_names = ("reader", "peer")
    author, email = "Fixture", "fixture@example.invalid"

    @staticmethod
    def seed_files(root):
        inbox = root / send.INBOX
        archive = root / send.ARCHIVE
        inbox.mkdir(parents=True)
        archive.mkdir()
        (inbox.parent / "contracts.md").write_text(ROSTER, encoding="utf-8")
        (inbox / UNREAD).write_bytes(RAW)
        (inbox / READ).write_bytes(MARKED)
        (archive / ARCHIVED).write_bytes(RAW)
        (inbox / MALFORMED).write_bytes(RAW + b"invalid receipt\n")
        (inbox / BAD_ENCODING).write_bytes(b"\xff")
        (inbox / OTHER_RECIPIENT).write_bytes(RAW.replace(b"to: Me, Bob", b"to: Bob").replace(b"- [ ] Me\n", b""))

    def setUp(self):
        super().setUp()
        # Delivery itself is tested here: no undo window first (test_remedy has the window's own tests).
        self.enterContext(patch.object(outbox, "UNDO_SECONDS", 0))
        self.reader, self.peer = self.clones
        self.remote = Git(self.origin)
        self.sha = self.reader.pin("main")
        self.store = Store(self.folder / "data")
        repo = dict(name="chat", path=str(self.reader.repo), me="Me", branch="main")
        self.config = dict(repos=[repo], max_letter_bytes=65536)
        self.api = webui.Api(self.config, self.store)
        with self.store.edit() as state:
            state["repos"]["chat"] = dict(checked_sha=self.sha)
        self.item = dict(repo="chat", filename=UNREAD, pinned=self.sha, parsed=True,
                         fingerprint=parse_letter(UNREAD, RAW.decode(), {"Alice", "Bob", "Me"}).fingerprint,
                         blob_id=self.reader.objects(self.sha, send.INBOX)[UNREAD][2])


class ClientMarkSeenTests(ClientInboxFixture):
    def assert_refused(self, group, filename, error):
        with patch.object(self.store, "mark_seen") as write, patch.object(self.api, "_refresh") as refresh:
            result = self.api.client_mark_seen(group, filename)
        self.assertEqual(result, {"ok": False, "error": error})
        write.assert_not_called()
        refresh.assert_not_called()

    def test_refuses_unknown_group(self):
        for group in ("unknown", []):
            with self.subTest(group=group):
                self.assert_refused(group, UNREAD, webui.t("missing_repo", "zh"))

    def test_refuses_bad_filename(self):
        for name in ("../" + UNREAD, None):
            with self.subTest(filename=name):
                self.assert_refused("chat", name, "信件文件名不合格")

    def test_refuses_unscanned(self):
        for record in ({}, dict(last_sha=self.sha, scan_incomplete=True), dict(checked_sha="HEAD")):
            with self.subTest(record=record):
                with self.store.edit() as state:
                    state["repos"]["chat"] = record
                with patch.object(Git, "objects") as tree:
                    self.assert_refused("chat", UNREAD, webui.t("bad_sha", "zh"))
                tree.assert_not_called()

    def test_refuses_archive(self):
        self.assert_refused("chat", ARCHIVED, "原信已归档、已删除，或不是普通文件")

    def test_refuses_missing(self):
        self.assert_refused("chat", MISSING, "原信已归档、已删除，或不是普通文件")

    def test_refuses_symlink(self):
        with patch.object(Git, "objects", return_value={UNREAD: (b"120000", 10, self.item["blob_id"])}):
            self.assert_refused("chat", UNREAD, "原信已归档、已删除，或不是普通文件")

    def test_seen_persists_once_and_refreshes_both_views(self):
        drawer, chat = self.api._window, self.api._chat_window = Mock(), Mock()
        self.api._chat_open = True
        key = self.store.key("chat", UNREAD, self.item["blob_id"])
        for now in (100, 200):
            with patch("swall.state.time.time", return_value=now), patch.object(Git, "blob") as blob, \
                    patch.object(Git, "blobs") as blobs:
                with self.api._write_lock:
                    self.assertEqual(self.api.client_mark_seen("chat", UNREAD), {"ok": True})
            blob.assert_not_called()
            blobs.assert_not_called()
            self.assertEqual(drawer.run_js.call_count, 1)
            self.assertEqual(chat.run_js.call_count, 1)
        reopened = Store(self.store.data)
        self.assertEqual(reopened.read()["seen"], {key: 100})
        self.assertTrue(reopened.is_seen("chat", UNREAD, self.item["blob_id"]))
        self.assertFalse(reopened.is_seen("other", UNREAD, self.item["blob_id"]))
        self.assertFalse(reopened.is_seen("chat", READ, self.item["blob_id"]))

    def test_checked_blob_drives_new_count_chat_seen_and_pending_badge(self):
        (self.reader.repo / send.INBOX / UNREAD).write_bytes(RAW.replace(b"- [ ] Bob", b"- [x] Bob"))
        self.reader.run("commit", "-am", "Bob read the letter")
        tip = self.reader.text("rev-parse", "HEAD")
        with self.store.edit() as state:
            state["repos"]["chat"]["last_sha"] = tip
        # This unread letter counts even before it enters the queue.
        self.assertEqual(self.api.client_groups()[0]["new"], 1)
        self.store.put(self.item)

        def check_views(opened):
            data = self.api.drawer_data()
            group, = data["groups"]
            pending, = data["pending"]
            self.assertEqual((group["unread"], group["new"], group["pending"]), (1, int(not opened), 1))
            self.assertIs(pending["is_new"], not opened)
            rows = {m["filename"]: m for m in self.api.chat_data("chat")["messages"]}
            self.assertIs(rows[UNREAD]["seen"], opened)
            self.assertTrue(rows[UNREAD]["unread"])
            self.assertIs(rows[ARCHIVED]["seen"], False)

        check_views(False)
        self.assertEqual(self.api.client_mark_seen("chat", UNREAD), {"ok": True})
        check_views(True)
        with self.store.edit() as state:
            state["repos"]["chat"]["checked_sha"] = tip
        self.store.put(dict(self.item, pinned=tip, handed_off=True,
                            blob_id=self.reader.objects(tip, send.INBOX)[UNREAD][2]))
        check_views(False)

    def test_handoff_counts_as_seen(self):
        self.store.put(self.item)
        self.assertTrue(self.api.drawer_data()["pending"][0]["is_new"])
        for status in ("ignored", "marked_read"):
            with self.subTest(status=status):
                other = dict(self.item, filename=READ, blob_id="0" * 40)
                self.store.finish(other, status)
                self.assertFalse(self.store.is_seen("chat", READ, "0" * 40))
        # What handoff_confirm writes: a record, and the letter counts as seen (it stays waiting).
        handoff.add_records(self.store, [(self.store.item_key(self.item), handoff.new_record(
            "file", {"outcome": "folder"}, at=1.0))], seen=[("chat", UNREAD, self.item["blob_id"])])
        self.assertTrue(self.store.is_seen("chat", UNREAD, self.item["blob_id"]))
        self.assertEqual(self.api.client_groups()[0]["new"], 0)


class ClientMarkShownTests(ClientInboxFixture):
    def setUp(self):
        super().setUp()
        confirm_backend(self.config, self.store.data)
        self.item = dict(self.item, parsed=dict(sender="Alice", to=["Me", "Bob"], type="请求", body="- [ ] Me\n"),
                         format_error=None, analysis_version=SCHEMA_VERSION, analysis_language="zh",
                         analysis_me="Me", analysis=VALID, analysis_error=None, analysis_pending=False)
        self.store.put(self.item)
        self.key = self.store.item_key(self.item)

    def assert_refused(self, group, filename, commit, error):
        with self.store.edit() as state:
            state["shown"].clear()  # Each case alone: a wrong record must not also fail the cases after it.
        with patch.object(self.store, "mark_shown", wraps=self.store.mark_shown) as write:
            result = self.api.client_mark_shown(group, filename, commit)
        self.assertEqual(result, {"ok": False, "error": error})
        write.assert_not_called()
        self.assertEqual(self.store.read()["shown"], {})

    def test_records_the_displayed_version_once_without_refreshing(self):
        drawer, chat = self.api._window, self.api._chat_window = Mock(), Mock()
        self.api._chat_open = True
        for now in (100, 200):
            with patch("swall.state.time.time", return_value=now):
                self.assertEqual(self.api.client_mark_shown("chat", UNREAD, self.sha), {"ok": True})
        self.assertEqual((drawer.mock_calls, chat.mock_calls), ([], []))  # Nothing on screen changes.
        self.assertEqual(Store(self.store.data).read()["shown"], {self.key: 100})
        self.assertIn("client_mark_shown", webui._METHODS)
        # Not refused while another window action, such as 标为已读 pushing, holds the UI write lock.
        with self.store.edit() as state:
            state["shown"].clear()
        with self.api._write_lock:
            self.assertEqual(self.api.client_mark_shown("chat", UNREAD, self.sha), {"ok": True})
        self.assertEqual(list(self.store.read()["shown"]), [self.key])

    def test_refuses_unknown_group_and_bad_filename(self):
        for group in ("unknown", []):
            with self.subTest(group=group):
                self.assert_refused(group, UNREAD, self.sha, webui.t("missing_repo", "zh"))
        for name in ("../" + UNREAD, None):
            with self.subTest(filename=name):
                self.assert_refused("chat", name, self.sha, "信件文件名不合格")

    def test_refuses_unscanned_repository(self):
        for record in ({}, dict(last_sha=self.sha, scan_incomplete=True), dict(checked_sha="HEAD")):
            with self.subTest(record=record):
                with self.store.edit() as state:
                    state["repos"]["chat"] = record
                self.assert_refused("chat", UNREAD, self.sha, webui.t("bad_sha", "zh"))

    def test_refuses_text_from_another_commit(self):
        for commit in (None, "HEAD", "main", self.sha[:12], self.sha.upper(), "0" * 40, [self.sha]):
            with self.subTest(commit=commit):
                self.assert_refused("chat", UNREAD, commit, webui.t("stale", "zh"))

    def test_refuses_letters_that_are_not_pending_at_the_checked_commit(self):
        # Not in the queue: already read in the tree, archived, missing, never queued.
        for name in (READ, ARCHIVED, MISSING, OTHER_RECIPIENT):
            with self.subTest(filename=name):
                self.assert_refused("chat", name, self.sha, webui.t("stale", "zh"))
        # A queue entry the checked tree does not hold (here: an archived letter) is not what client_body showed.
        archived = self.reader.objects(self.sha, send.ARCHIVE)[ARCHIVED][2]
        self.store.put(dict(self.item, filename=ARCHIVED, blob_id=archived))
        self.assert_refused("chat", ARCHIVED, self.sha, webui.t("stale", "zh"))
        # Nor is one pinned at that commit whose blob is not the one client_body read there.
        other = self.reader.objects(self.sha, send.INBOX)[READ][2]
        self.store.put(dict(self.item, blob_id=other))
        self.assertEqual(len([i for i in self.store.pending() if i["filename"] == UNREAD]), 1)
        self.assert_refused("chat", UNREAD, self.sha, webui.t("stale", "zh"))
        self.store.put(self.item)  # Control.
        self.assertEqual(self.api.client_mark_shown("chat", UNREAD, self.sha), {"ok": True})

    def test_refuses_handled_letters(self):
        for status in ("marked_read", "handed_off", "ignored"):
            with self.subTest(status=status):
                self.store.put(self.item)
                if status == "handed_off":   # left by a version before the handoff redo, until it is migrated
                    with self.store.edit() as state:
                        state["handled"][self.store.item_key(self.item)] = status
                else:
                    self.store.finish(self.item, status)
                self.assert_refused("chat", UNREAD, self.sha, webui.t("stale", "zh"))
                with self.store.edit() as state:
                    state["handled"].clear()

    def test_refuses_a_version_the_checked_commit_replaced(self):
        changed = RAW.replace(b"---\n- [ ] Me\n", b"---\nEDITED\n- [ ] Me\n")
        self.assertNotEqual(changed, RAW)
        (self.peer.repo / send.INBOX / UNREAD).write_bytes(changed)
        self.peer.run("commit", "-am", "Alice edited the letter")
        self.peer.run("push", "origin", "main")
        self.reader.fetch("main")
        tip = self.remote.text("rev-parse", "main")
        with self.store.edit() as state:
            state["repos"]["chat"] = dict(checked_sha=tip)
        # The queued version was the old text; the page would show the new one at tip.
        self.assert_refused("chat", UNREAD, tip, webui.t("stale", "zh"))

    def test_refuses_format_errors(self):
        oid = self.reader.objects(self.sha, send.INBOX)[MALFORMED][2]
        self.store.put(dict(self.item, filename=MALFORMED, blob_id=oid, parsed=None, format_error="回执格式错误",
                            analysis=None))
        self.assert_refused("chat", MALFORMED, self.sha, webui.t("bad_letter", "zh"))

    def test_refuses_a_truncated_body(self):
        with patch("swall.history._BODY_BYTES", 2):
            body = self.api.client_body("chat", "inbox", UNREAD)
            self.assertTrue(body["truncated"])
            self.assert_refused("chat", UNREAD, body["commit"], webui.t("bad_letter", "zh"))

    def test_requires_a_current_successful_analysis_at_that_moment(self):
        for update in ({"analysis": None, "analysis_pending": True}, {"analysis": None, "analysis_error": "分析超时"},
                       {"analysis_pending": True}, {"analysis_version": SCHEMA_VERSION - 1},
                       {"analysis_language": "en"}, {"analysis_me": "Bob"}):
            with self.subTest(update=update):
                self.store.put(dict(self.item, **update))
                self.assert_refused("chat", UNREAD, self.sha, webui.t("pending", "zh"))
        # The analysis arriving later does not count the earlier display; showing it again does.
        self.store.put(self.item)
        self.assertEqual(self.store.read()["shown"], {})
        self.assertEqual(self.api.client_mark_shown("chat", UNREAD, self.sha), {"ok": True})
        self.assertEqual(list(self.store.read()["shown"]), [self.key])


class ClientMarkReadTests(ClientInboxFixture):
    def test_ignored_letter_pushes_only_my_receipt(self):
        self.store.put(self.item)
        self.store.finish(self.item, "ignored")
        self.store.put(dict(self.item, repo="another-group"))
        # Older pending records can match by commit alone. They still need the requested filename.
        self.store.put(dict(self.item, filename=READ, blob_id=None))
        pending = self.store.pending()
        with patch.object(self.store, "put") as enqueue, patch.object(send, "_post") as mention:
            self.assertEqual(queued(self.api.client_mark_read("chat", UNREAD)), SUCCESS)
        outbox.drain_group(self.api._config, self.api._repos["chat"], self.store)
        enqueue.assert_not_called()
        mention.assert_not_called()
        self.assertEqual(self.store.pending(), pending)
        path = f"{send.INBOX}/{UNREAD}"
        self.assertEqual(self.remote.diff_modes(self.sha, "main"), {path: (b"100644", b"100644")})
        self.assertEqual(self.remote.blob("main", path), MARKED)

    def test_matching_queue_item_uses_mark_read_path(self):
        self.store.put(self.item)
        self.assertEqual(queued(self.api.client_mark_read("chat", UNREAD)), SUCCESS)
        key = self.store.item_key(self.item)
        self.assertEqual(next(iter(self.store.read()["outbox"].values()))["queue_key"], key)
        outbox.drain_group(self.api._config, self.api._repos["chat"], self.store)
        self.assertEqual(self.store.read()["handled"][key], "marked_read")
        self.assertEqual(self.store.pending(), [])

    def test_stale_queue_blob_is_preserved(self):
        self.store.put(dict(self.item, blob_id="0" * 40))
        pending = self.store.pending()
        self.assertEqual(queued(self.api.client_mark_read("chat", UNREAD)), SUCCESS)
        outbox.drain_group(self.api._config, self.api._repos["chat"], self.store)
        self.assertEqual(self.store.pending(), pending)

    def assert_refused_before_publish(self, filename, error):
        with patch.object(send, "_publish") as publish:
            result = self.api.client_mark_read("chat", filename)
        self.assertFalse(result["ok"])
        self.assertIn(error, result["error"])
        publish.assert_not_called()

    def test_refuses_already_read(self):
        self.assert_refused_before_publish(READ, "已标记为已读")

    def test_refuses_letter_without_my_receipt(self):
        self.assert_refused_before_publish(OTHER_RECIPIENT, "不在收件人中")

    def test_refuses_archived_letter(self):
        self.assert_refused_before_publish(ARCHIVED, "已归档、已删除")

    def test_refuses_missing_letter(self):
        self.assert_refused_before_publish(MISSING, "已归档、已删除")

    def test_refuses_malformed_letter(self):
        self.assert_refused_before_publish(MALFORMED, "信件格式错误")

    def test_refuses_invalid_utf8(self):
        self.assert_refused_before_publish(BAD_ENCODING, "信件格式错误")

    def test_validates_group_and_filename(self):
        with patch.object(self.store, "snapshot") as snapshot:
            for group in ("unknown", []):
                with self.subTest(group=group):
                    result = self.api.client_mark_read(group, UNREAD)
                    self.assertEqual(result, {"ok": False, "error": "本机配置中找不到该仓库"})
            for name in ("../" + UNREAD, None):
                with self.subTest(filename=name):
                    result = self.api.client_mark_read("chat", name)
                    self.assertEqual(result, {"ok": False, "error": "信件文件名不合格"})
        snapshot.assert_not_called()

    def test_requires_checked_commit(self):
        for record in (dict(last_sha=self.sha, scan_incomplete=True), dict(checked_sha="HEAD")):
            with self.subTest(record=record):
                with self.store.edit() as state:
                    state["repos"]["chat"] = record
                self.assert_refused_before_publish(UNREAD, "仓库或完整提交号无效")

    def test_keeps_other_receipt_ticked_since_checked_commit(self):
        # Bob marking his own receipt meanwhile must not make my mark-read fail permanently.
        path = f"{send.INBOX}/{UNREAD}"
        changed = RAW.replace(b"- [ ] Bob", b"- [x] Bob")
        (self.peer.repo / path).write_bytes(changed)
        self.peer.run("commit", "-am", "Bob read the letter")
        self.peer.run("push", "origin", "main")
        new_tip = self.remote.text("rev-parse", "main")
        self.reader.fetch("main")
        with self.store.edit() as state:
            state["repos"]["chat"]["last_sha"] = new_tip
        result = self.api.client_mark_read("chat", UNREAD)
        self.assertEqual(queued(result), SUCCESS)
        outbox.drain_group(self.api._config, self.api._repos["chat"], self.store)
        self.assertEqual(self.store.read()["outbox"], {})
        tip = self.remote.text("rev-parse", "main")
        self.assertNotEqual(tip, new_tip)
        self.assertEqual(self.remote.text("rev-parse", f"{tip}^"), new_tip)
        # Everyone has read it, so it is archived. Only my receipt line flips; the body's look-alike line and Bob's tick stay as they were.
        self.assertEqual(self.remote.run("show", f"{tip}:.bridge/archive/{UNREAD}").stdout,
                         changed.replace(b"## \xe5\xb7\xb2\xe8\xaf\xbb\xe7\xa1\xae\xe8\xae\xa4\n- [ ] Me",
                                         "## 已读确认\n- [x] Me".encode()))

    def test_client_mark_read_uses_ui_write_lock(self):
        self.assertIn("client_mark_read", webui._METHODS)
        with self.api._write_lock:
            result = self.api.client_mark_read("chat", UNREAD)
        self.assertEqual(result, {"ok": False, "error": webui.t("busy", "zh")})
