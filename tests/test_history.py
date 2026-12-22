from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch

from swall import analyze, gitio, history, parser
from swall.state import Store
from swall.webui import Api
from tests.git_fixture import RepositoryFixture
from tests.test_analyze import VALID
from tests.test_scan import LETTER, ROSTER

NEW = "20261201-1010-new.md"
OLD = "20261101-1010-old.md"
READ = "20261202-1010-read.md"
OWN = "20261203-1010-own.md"
BAD = "20261204-1010-bad.md"
NEXT = "20261205-1010-next.md"
LOCAL = "20261206-1010-local.md"
SUMMARY = "## 一句话摘要\n\n**first** `line`\n\nsecond paragraph"


class SummaryTests(TestCase):
    def test_list_summary(self):
        body = "## 一句话摘要\n\n- **第一**部分\n- 第二`部分`"
        self.assertEqual(history._summary(body + "\n\n## 正文\n其他内容"), "第一部分；第二部分")
        self.assertEqual(history._summary(body + "长" * 200), "第一部分；第二部分" + "长" * 191)
        # Items that end in a full stop do not leave it in front of the separator; the last one keeps its own.
        self.assertEqual(history._summary("## 一句话摘要\n\n- 第一句。\n- 第二句；\n- 第三句。"), "第一句；第二句；第三句。")

    def test_excerpt_skips_headings_and_list_markers(self):
        self.assertEqual(history._excerpt("## 一句话摘要\n\n### 正文\n- 第一行\n第二行"), "第一行")
        self.assertEqual(history._excerpt("## 只有标题"), "")


class HistoryTests(RepositoryFixture):
    clone_names = ("writer", "reader")
    author, email = "Pal", "pal@example.invalid"

    @staticmethod
    def seed_files(root):
        bridge = root / ".bridge"
        inbox, archive = bridge / "inbox", bridge / "archive"
        inbox.mkdir(parents=True)
        archive.mkdir()
        (bridge / "contracts.md").write_text(ROSTER, encoding="utf-8")
        for path, raw in ((inbox / NEW, LETTER.replace("问题", SUMMARY)),
                          (archive / OLD, LETTER), (inbox / READ, LETTER.replace("[ ]", "[x]")),
                          (inbox / OWN, LETTER.replace("Pal", "_").replace("Me", "Pal").replace("_", "Me")),
                          (inbox / BAD, "invalid"), (inbox / "README.md", LETTER)):
            path.write_bytes(raw.encode())

    def setUp(self):
        super().setUp()
        self.writer, self.reader = self.clones
        self.repo = dict(name="chat", path=str(self.reader.repo), me="Me")
        self.sha = self.reader.pin("main")
        self.record = {"checked_sha": self.sha}

    def test_checked_commit_excludes_worktree_and_newer_tip(self):
        inbox = ".bridge/inbox"
        (self.writer.repo / inbox / NEXT).write_bytes(LETTER.encode())
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "new letter")
        self.writer.run("push", "origin", "main")
        self.reader.fetch("main")
        tip = self.reader.pin("main")
        (self.reader.repo / inbox / LOCAL).write_bytes(LETTER.encode())
        (self.reader.repo / inbox / BAD).write_bytes(b"worktree")
        record = dict(self.record, last_sha=tip, scan_incomplete=True)
        rows = history.list_letters(self.repo, record)["letters"]
        self.assertEqual([row["filename"] for row in rows], [OLD, NEW, READ, OWN, BAD])
        self.assertEqual(history.get_body(self.repo, record, "inbox", BAD)["body"], [{"type": "code", "text": "invalid"}])
        for name in (NEXT, LOCAL):
            self.assertFalse(history.get_body(self.repo, record, "inbox", name)["ok"])
        with patch.object(gitio, "Git", side_effect=AssertionError):
            empty = history.list_letters(self.repo, {"last_sha": tip, "scan_incomplete": True})
            self.assertEqual((empty["letters"], empty["reason"]), ([], "not_scanned"))
            self.assertFalse(history.get_body(self.repo, {"checked_sha": "HEAD"}, "inbox", NEW)["ok"])
        self.assertEqual(history.list_letters(self.repo, {"last_sha": tip})["letters"][-1]["filename"], NEXT)

    def test_search_only_checked_bodies_and_no_review_changes(self):
        store = Store(self.folder / "state")
        (self.writer.repo / ".bridge/inbox" / NEXT).write_bytes(LETTER.replace("问题", "Straße").encode())
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "new letter")
        self.writer.run("push", "origin", "main")
        self.reader.fetch("main")
        tip = self.reader.pin("main")
        (self.reader.repo / ".bridge/inbox" / LOCAL).write_bytes(LETTER.replace("问题", "Straße").encode())
        config = dict(repos=[self.repo, dict(self.repo, name="second", label="Garden"),
                             dict(self.repo, name="unchecked")])
        api = Api(config, store)
        with store.edit() as state:
            state["repos"].update(chat=dict(self.record, last_sha=tip, scan_incomplete=True),
                                  second=dict(checked_sha=tip), unchecked=dict(last_sha=tip, scan_incomplete=True))
        before = store.snapshot()
        search = api.client_search_messages
        with patch.object(gitio.Git, "fetch", side_effect=AssertionError):
            for query in ("STRASSE", "from: Pal", "已读确认", "invalid", "new.md"):
                self.assertEqual(search("chat", self.sha, query)["matches"], [])
            self.assertEqual(search("chat", self.sha, "ＦＩＲＳＴ")["matches"][0]["filename"], NEW)
            hits = search("chat", self.sha, "STRASSE", {}, True)["matches"]
            self.assertEqual([(r["group"], r["label"], r["commit"], r["filename"]) for r in hits],
                             [("second", "Garden", tip, NEXT)])
            with patch.object(gitio, "Git", side_effect=AssertionError):
                hits = search("chat", self.sha, "问题", {}, True)["matches"]
                self.assertEqual({r["group"] for r in hits}, {"chat", "second"})
                self.assertEqual({r["filename"] for r in hits}, {OLD, READ, OWN})
                filters = dict(sender="Pal", date_from="2026-12-02", date_to="2026-12-02", letter_type="提问")
                self.assertEqual([r["filename"] for r in search("chat", self.sha, "问题", filters)["matches"]], [READ])
                for change in (dict(sender="Me"), dict(letter_type="闲聊")):
                    self.assertEqual(search("chat", self.sha, "问题", dict(filters, **change))["matches"], [])
            self.assertFalse(search("chat", tip, "问题")["ok"])
            self.assertFalse(search("chat", self.sha, "问题", {"date_from": "bad"})["ok"])
        self.assertEqual(store.snapshot(), before)
        self.assertIsNone(api._current)
        with store.edit() as state:
            state["repos"]["second"]["scan_inputs"] = {"me": "Pal"}
        self.assertEqual(search("chat", self.sha, "Straße", {}, True)["matches"], [])
        with store.edit() as state:
            state["repos"]["second"].pop("scan_inputs")
        original = history.search_bodies

        def during_scan(*args, **kwargs):
            rows = original(*args, **kwargs)
            with store.edit() as state:
                state["repos"]["second"]["checked_sha"] = self.sha
            return rows

        with patch.object(history, "search_bodies", during_scan):
            self.assertFalse(search("chat", self.sha, "Straße", {}, True)["ok"])

    def test_archived_letters_from_before_receipts_keep_their_sender(self):
        # 协议加“## 已读确认”之前归档的旧信没有这一节：archive 里照常显示发件人、算全员已读；
        # 同样的信放在 inbox 仍是格式错误。
        legacy = "---\nfrom: Pal\nto: Me\ntype: 提问\n---\n## 一句话摘要\n旧信\n"
        early, late = "20261001-1010-legacy.md", "20261207-1010-legacy.md"
        (self.writer.repo / ".bridge/archive" / early).write_bytes(legacy.encode())
        (self.writer.repo / ".bridge/inbox" / late).write_bytes(legacy.encode())
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "legacy letters")
        self.writer.run("push", "origin", "main")
        self.reader.fetch("main")
        rows = {r["filename"]: r for r in history.list_letters(self.repo, {"checked_sha": self.reader.pin("main")})["letters"]}
        archived = rows[early]
        self.assertEqual((archived["from"], archived["to"], archived["read_by_me"], archived["unread"]),
                         ("Pal", ["Me"], True, False))
        self.assertEqual(archived["summary"], "旧信")
        self.assertNotIn("format_error", archived)
        self.assertTrue(rows[late]["format_error"])
        self.assertIsInstance(parser.parse_letter(early, legacy, {"Pal", "Me"}), parser.FormatError)
        broken = legacy.replace("type: 提问", "type: 其他")
        self.assertIsInstance(parser.parse_letter(early, broken, {"Pal", "Me"}, legacy=True), parser.FormatError)

    def test_receipts_summary_and_format_error(self):
        old, new, read, own, bad = history.list_letters(self.repo, self.record, lang="en")["letters"]
        self.assertEqual([(r["read_by_me"], r["unread"]) for r in (old, new, read, own)],
                         [(False, False), (False, True), (True, False), (None, False)])
        self.assertEqual(old["folder"], "archive")
        self.assertEqual(old["summary"], "")
        self.assertEqual(new, {"key": "chat/inbox/" + NEW, "group": "chat", "label": "chat", "filename": NEW, "folder": "inbox",
                               "time": "2026-12-01T10:10:00", "from": "Pal", "departed": False, "to": ["Me"], "type": "提问",
                               "mention": True, "reply_to": "", "read_by_me": False, "unread": True,
                               "read_by": [], "readers_total": 1, "readers": ["Me"],
                               "reply_default": ["Pal"], "reply_all_default": ["Pal"],
                               "title": "new", "summary": "first line"})
        self.assertEqual(set(bad), {"key", "group", "label", "folder", "filename", "time", "format_error", "error"})
        self.assertTrue(bad["format_error"])
        self.assertNotEqual(bad["error"], history.list_letters(self.repo, self.record)["letters"][-1]["error"])

    def test_client_members_follow_active_roster_at_checked_commit(self):
        contracts = self.writer.repo / ".bridge/contracts.md"
        contracts.write_text(ROSTER.replace("| Pal | Mac |", "| Pal | 已退出 |")
                             + "| Zebra | Linux |\n| Future | 待填 |\n| Alpha | Mac |\n", encoding="utf-8")
        self.writer.run("commit", "-am", "update roster")
        tip = self.writer.text("rev-parse", "HEAD")
        repo = dict(self.repo, path=self.writer.repo)
        store = Store(self.folder / "data")
        api = Api({"repos": [repo]}, store)
        self.assertEqual(api.client_letters("chat")["members"], [])
        for sha, members in ((self.sha, ["Me", "Pal"]), (tip, ["Me", "Zebra", "Alpha"])):
            with store.edit() as state:
                state["repos"]["chat"] = {"checked_sha": sha, "last_sha": tip}
            result = api.client_letters("chat")
            self.assertEqual(result["members"], members)
            self.assertEqual(result["letters"][0]["from"], "Pal")
            self.assertIs(result["letters"][0]["departed"], sha == tip)
            self.assertIn(dict(id="Pal", departed=sha == tip, state="departed" if sha == tip else "active"),
                          result["member_info"])
        self.assertEqual(api.set_remarks({"Pal": "old", "Alpha": "active"}, "chat")["remarks"], {"Alpha": "active"})
        self.assertEqual(api.get_settings("chat")["remarks"], {"Alpha": "active"})
        historical = next(row for row in result["letters"] if row["filename"] == OWN)
        self.assertEqual(historical["to"], ["Pal"])
        self.assertEqual((historical["readers"], historical["readers_total"]), ([], 0))

    def test_chat_stream_uses_checked_first_line_if_no_summary_heading(self):
        store = Store(self.folder / "data")
        with store.edit() as state:
            state["repos"]["chat"] = self.record
        api = Api({"repos": [self.repo]}, store)
        rows = {r["filename"]: r for r in api.chat_data("chat")["messages"]}
        self.assertEqual(rows[OLD]["summary"], "问题")
        self.assertEqual(rows[NEW]["summary"], "first line")
        self.assertEqual(rows[BAD]["summary"], "")
        self.assertIsNone(rows[BAD]["risk_level"])
        self.assertEqual((rows[READ]["read_by"], rows[READ]["readers_total"]), (["Me"], 1))
        self.assertNotIn("read_by", rows[BAD])
        self.assertNotIn("readers_total", rows[BAD])

    def test_chat_receipts_keep_checked_order_from_letter(self):
        bridge = self.writer.repo / ".bridge"
        (bridge / "contracts.md").write_text(ROSTER + "| Bo | Mac |\n| Cat | Mac |\n", encoding="utf-8")
        letter = LETTER.replace("to: Me", "to: Me, Bo, Cat").replace("- [ ] Me", "- [x] Cat\n- [ ] Me\n- [x] Bo")
        (bridge / "inbox" / NEW).write_text(letter, encoding="utf-8")
        self.writer.run("commit", "-am", "mixed receipts")
        store = Store(self.folder / "data")
        with store.edit() as state:
            state["repos"]["chat"] = {"checked_sha": self.writer.text("rev-parse", "HEAD")}
        api = Api({"repos": [dict(self.repo, path=self.writer.repo)]}, store)
        row = next(r for r in api.chat_data("chat")["messages"] if r["filename"] == NEW)
        self.assertEqual((row["read_by"], row["readers_total"]), (["Cat", "Bo"], 3))
        self.assertEqual(len(row["readers"]), 3)

    def test_malformed_queued_filename_remains_visible_and_focusable_without_path_lookup(self):
        store = Store(self.folder / "data")
        item = dict(repo="chat", filename="bad.md", fingerprint="x", pinned=self.sha, parsed=None,
                    format_error="信件文件名无效", raw="Me", blob_id="f" * 40)
        store.put(item)
        store.put(dict(item, filename="stale.md", pinned="a" * 40))
        with store.edit() as state:
            state["repos"]["chat"] = self.record
        api = Api({"repos": [self.repo]}, store)
        drawer = api.drawer_data()
        self.assertEqual(drawer["groups"][0]["pending"], 1)
        self.assertEqual([r["filename"] for r in drawer["pending"]], ["bad.md"])
        self.assertTrue(api.open_chat("chat", "bad.md")["ok"])
        self.assertEqual(api.get_state()["letter"]["body"], [{"type": "code", "text": "Me"}])
        chat = api.chat_data("chat")
        self.assertEqual(chat["focus"], "bad.md")
        row = next(r for r in chat["messages"] if r["filename"] == chat["focus"])
        self.assertTrue(row["format_error"])
        self.assertTrue(row["pending"])
        self.assertIsNone(row["risk_level"])
        self.assertFalse(api.open_chat("chat", "stale.md")["ok"])
        self.assertFalse(api.client_body("chat", "inbox", "bad.md")["ok"])

    def test_limit_shares_revision_cache_across_threads(self):
        with patch.object(gitio.Git, "run", autospec=True, side_effect=gitio.Git.run) as calls:
            def latest(limit):
                return history.list_letters(self.repo, self.record, limit=limit)
            with ThreadPoolExecutor(2) as pool:
                one, two = pool.map(latest, (1, 2))
            self.assertEqual((one["truncated"], [r["filename"] for r in one["letters"]]), (4, [BAD]))
            self.assertEqual((two["truncated"], [r["filename"] for r in two["letters"]]), (3, [OWN, BAD]))
            commands = [call.args[1:] for call in calls.call_args_list]
            self.assertNotIn("show", [args[0] for args in commands])
            self.assertEqual([args for args in commands if args[0] == "cat-file"],
                             [("cat-file", "blob", self.sha + ":.bridge/contracts.md"), ("cat-file", "--batch")])
            calls.reset_mock()
            self.assertEqual(latest(0)["letters"], [])
            calls.assert_not_called()

    def test_next_revision_batch_reads_only_new_objects(self):
        repo = dict(self.repo, path=str(self.writer.repo))
        history.list_letters(repo, self.record)
        path = self.writer.repo / ".bridge/inbox" / NEXT
        path.write_bytes(LETTER.replace("问题", "新增内容").encode())
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "one new object")
        sha = self.writer.text("rev-parse", "HEAD")
        oid = self.writer.objects(sha, ".bridge/inbox")[NEXT][2]
        with patch.object(gitio, "Git", return_value=self.writer), patch.object(
                self.writer, "blobs", wraps=self.writer.blobs) as blobs:
            rows = history.list_letters(repo, dict(checked_sha=sha), topics={NEXT})
        self.assertEqual([r["filename"] for r in rows["letters"]], [NEXT])
        self.assertEqual(rows["unread_names"], {NEW, NEXT})
        self.assertEqual(set(blobs.call_args.args[0]), {oid})

    def test_cold_group_does_not_hold_another_groups_loader(self):
        from threading import Event
        entered, resume = Event(), Event()
        original = history._load

        def load(repo, *args):
            if repo["name"] == "orchard":
                entered.set()
                if not resume.wait(10):
                    raise AssertionError("cold load blocked")
            return original(repo, *args)

        with patch.object(history, "_load", side_effect=load), ThreadPoolExecutor(2) as pool:
            slow = pool.submit(history.list_letters, dict(self.repo, name="orchard"), self.record)
            try:
                self.assertTrue(entered.wait(3))
                fast = pool.submit(history.list_letters, dict(self.repo, name="library"), self.record)
                self.assertEqual(fast.result(5)["sha"], self.sha)
            finally:
                resume.set()
            self.assertEqual(slow.result(5)["sha"], self.sha)

    def test_batch_rows_match_individual_path_reads(self):
        expected = []
        for name in (OLD, NEW, READ, OWN, BAD):
            folder = "archive" if name == OLD else "inbox"
            raw = self.reader.blob(self.sha, f".bridge/{folder}/{name}")
            letter = parser.parse_letter(name, raw.decode("utf-8"), {"Me", "Pal"})
            row = dict(key=f"chat/{folder}/{name}", group="chat", label="chat", filename=name, folder=folder,
                       time=f"{name[:4]}-{name[4:6]}-{name[6:8]}T10:10:00")
            if isinstance(letter, parser.FormatError):
                row.update(format_error=True, error=letter.reason)
            else:
                read = letter.receipts.get("Me")
                row.update({"from": letter.sender}, departed=False, to=list(letter.to), type=letter.type,
                           mention=letter.mention == "是", reply_to=letter.reply_to, title=name[14:-3],
                           summary="first line" if name == NEW else "", read_by_me=read,
                           read_by=[who for who, checked in letter.receipts.items() if checked],
                           readers_total=len(letter.receipts), readers=list(letter.receipts),
                           unread=folder == "inbox" and read is False,
                           reply_default=[letter.sender] if letter.sender != "Me" else list(letter.to),
                           reply_all_default=[letter.sender] + [n for n in letter.to if n not in ("Me", letter.sender)]
                           if letter.sender != "Me" else list(letter.to))
            expected.append(row)
        with patch.object(self.reader, "blobs", wraps=self.reader.blobs) as batch, patch.object(
                gitio, "Git", return_value=self.reader):
            result = history.list_letters(self.repo, self.record)
        batch.assert_called_once()
        self.assertEqual(result, dict(group="chat", label="chat", sha=self.sha, letters=expected,
                                      members=["Me", "Pal"], member_info=[dict(id=n, departed=False, state="active")
                                                                        for n in ("Me", "Pal")], truncated=0))

    def test_client_size_limit_skips_large_objects_and_invalidates_cached_rows(self):
        # NEW is the only unread letter and its summary makes it larger than OLD.
        inbox = self.reader.objects(self.sha, ".bridge/inbox")
        archive = self.reader.objects(self.sha, ".bridge/archive")
        limit = archive[OLD][1]
        store = Store(self.folder / "data")
        with store.edit() as state:
            state["repos"]["chat"] = self.record
        config = dict(repos=[self.repo], max_letter_bytes=inbox[NEW][1])
        api = Api(config, store)
        self.assertEqual(api.client_groups()[0]["unread"], 1)
        config["max_letter_bytes"] = limit
        with patch.object(self.reader, "run", wraps=self.reader.run) as calls, patch.object(
                gitio, "Git", return_value=self.reader):
            self.assertEqual(api.client_groups()[0]["unread"], 0)
            rows = {r["filename"]: r for r in api.client_letters("chat")["letters"]}
        batches = [c.kwargs["input"].splitlines() for c in calls.call_args_list if c.args == ("cat-file", "--batch")]
        eligible = {oid.encode("ascii") for tree in (archive, inbox) for name, (_, size, oid) in tree.items()
                    if parser.valid_filename(name) and size <= limit}
        self.assertEqual(len(batches), 1)
        self.assertCountEqual(batches[0], eligible)
        self.assertEqual(rows[NEW]["error"], f"信件超过 {limit} 字节上限")
        self.assertTrue(rows[NEW]["format_error"])
        self.assertFalse(rows[OLD]["unread"])

    def test_body_paths_and_size_limit(self):
        for folder, name in (("../archive", OLD), ("archive", NEW), ("inbox", "../" + NEW),
                             ("inbox", "/tmp/" + NEW), ("inbox", "C:\\temp\\" + NEW), ("inbox", NEW + ".txt")):
            with self.subTest(name=name, folder=folder):
                self.assertFalse(history.get_body(self.repo, self.record, folder, name)["ok"])
        raw = LETTER.replace("问题", "文" * 70000)
        (self.writer.repo / ".bridge/inbox" / NEW).write_bytes(raw.encode())
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "long body")
        sha = self.writer.text("rev-parse", "HEAD")
        result = history.get_body(dict(self.repo, path=self.writer.repo), {"checked_sha": sha}, "inbox", NEW)
        self.assertEqual((result["ok"], result["truncated"], result["commit"], result["path"]),
                         (True, True, sha, ".bridge/inbox/" + NEW))
        self.assertEqual(result["body"], [{"type": "paragraph", "inlines": [
            {"text": "文" * ((200 * 1024) // 3), "bold": False, "code": False}]}])

    def test_queue_overlay_refreshes_independently_of_git(self):
        from swall import backends
        store = Store(self.folder / "data")
        backends.update_settings(store.data, dict(ai_backend="claude", ai_config_backend=None))
        with store.edit() as state:
            state["repos"]["chat"] = self.record
        api = Api({"repos": [self.repo, dict(self.repo, name="other")]}, store)
        item = dict(repo="chat", filename=NEW, fingerprint="f", pinned=self.sha,
                    analysis_version=analyze.SCHEMA_VERSION, analysis_language="zh", analysis=VALID)
        store.put(item)
        # An incomplete scan has already queued a replacement for another filename.
        store.put(dict(item, filename=OWN, pinned="b" * 40))
        entry = dict(queue_key=store.item_key(item))
        self.assertEqual(history.pending_index(store)[("chat", NEW)], entry)
        old, new, _, own, _ = api.client_letters("chat")["letters"]
        self.assertEqual({k: new[k] for k in entry}, entry)
        self.assertTrue(new["pending"])
        self.assertEqual(new["risk_level"], VALID["risk_level"])
        for row in (old, own):
            self.assertNotIn("risk_level", row)
            self.assertNotIn("queue_key", row)
        groups = api.client_groups()
        self.assertEqual([(g["group"], g["unread"], g["pending"], g["not_scanned"]) for g in groups],
                         [("chat", 1, 1, False), ("other", 0, 0, True)])
        body = api.client_body("chat", "archive", OLD)
        self.assertEqual(body["body"], [{"type": "paragraph", "inlines": [
            {"text": "问题", "bold": False, "code": False}]}])
        self.assertFalse(api.client_body("other", "archive", OLD)["ok"])
        self.assertFalse(api.client_letters("unknown")["ok"])
        api.set_language("en")
        self.assertNotIn("risk_level", api.client_letters("chat")["letters"][1])
        store.finish(item, "ignored")
        with patch.object(gitio, "Git", side_effect=AssertionError):
            self.assertNotIn("pending", api.client_letters("chat")["letters"][1])

    def test_summary_boundary_and_missing_reply_at_checked_revision(self):
        inbox = self.writer.repo / ".bridge/inbox"
        (inbox / NEW).write_bytes(LETTER.replace("问题", "## 一句话摘要\n" + "长" * 201).encode())
        (inbox / BAD).write_bytes(LETTER.replace("type: 提问", "type: 回复\nreply_to: " + NEXT).encode())
        (inbox / NEXT).write_bytes(b"\xff")
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "long summary and invalid encoding")
        repo = dict(self.repo, path=self.writer.repo)
        sha = self.writer.text("rev-parse", "HEAD")
        rows = {row["filename"]: row for row in history.list_letters(repo, {"checked_sha": sha})["letters"]}
        self.assertEqual(rows[NEW]["summary"], "长" * 200)
        self.assertTrue(rows[NEXT]["format_error"])
        self.assertEqual(rows[BAD]["reply_to"], NEXT)
        self.writer.run("rm", ".bridge/inbox/" + NEXT)
        self.writer.run("commit", "-m", "remove reply target")
        record = {"checked_sha": self.writer.text("rev-parse", "HEAD")}
        bad = history.list_letters(repo, record)["letters"][-1]
        self.assertEqual((bad["filename"], bad["format_error"]), (BAD, True))
        self.assertEqual(history.get_body(repo, record, "inbox", BAD)["body"],
                         [{"type": "code", "text": (inbox / BAD).read_text(encoding="utf-8")}])

    def test_disk_cache_avoids_git_on_reopen_and_recovers_from_corruption(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache"
            cache_dir.mkdir()
            first = history.list_letters(self.repo, self.record, cache_dir=cache_dir)
            cache_path = history._cache_path(cache_dir, "chat")
            self.assertTrue(cache_path.is_file())
            # Simulate a new window process: clear in-memory caches; disk cache serves with 0 git calls.
            history._cache.clear()
            history._body_cache.clear()
            with patch.object(gitio.Git, "run", side_effect=AssertionError("disk cache must skip git")):
                second = history.list_letters(self.repo, self.record, cache_dir=cache_dir)
            self.assertEqual(second, first)
            # The previous cache schema has no receipt details even at the same SHA.
            legacy = json.loads(cache_path.read_text("utf-8"))
            legacy["version"] = 2
            for entry in legacy["entries"].values():
                for row in entry["rows"]:
                    row.pop("read_by", None)
                    row.pop("readers_total", None)
                    row.pop("readers", None)
            cache_path.write_text(json.dumps(legacy), "utf-8")
            history._cache.clear()
            self.assertEqual(history.list_letters(self.repo, self.record, cache_dir=cache_dir), first)
            # Corrupted disk cache silently falls back to git and repairs itself.
            history._cache.clear()
            cache_path.write_text("{broken", "utf-8")
            third = history.list_letters(self.repo, self.record, cache_dir=cache_dir)
            self.assertEqual(third, first)

    def test_get_body_uses_memory_cache_and_single_blob_read_after_disk_cache(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "body-cache"
            cache_dir.mkdir()
            history._cache.clear()
            history._body_cache.clear()
            history.list_letters(self.repo, self.record, cache_dir=cache_dir)
            # Warm in-memory body cache populated by _load -> 0 git calls.
            with patch.object(gitio.Git, "run", side_effect=AssertionError("body cache must skip git")):
                warm = history.get_body(self.repo, self.record, "inbox", NEW, cache_dir=cache_dir)
            self.assertTrue(warm["ok"])
            # Cold process with disk cache -> list_letters uses 0 git calls, first get_body uses 1 blobs() call.
            history._cache.clear()
            history._body_cache.clear()
            history.list_letters(self.repo, self.record, cache_dir=cache_dir)
            calls = []
            orig_blobs = gitio.Git.blobs
            def counted_blobs(git_self, *args, **kwargs):
                calls.append("blobs")
                return orig_blobs(git_self, *args, **kwargs)
            with patch.object(gitio.Git, "objects", side_effect=AssertionError("must reuse cached trees")), \
                    patch.object(gitio.Git, "roster", side_effect=AssertionError("must reuse cached roster")), \
                    patch.object(gitio.Git, "blobs", counted_blobs):
                cold = history.get_body(self.repo, self.record, "inbox", NEW, cache_dir=cache_dir)
            self.assertEqual(calls, ["blobs"])
            self.assertEqual(cold, warm)
            # Second get_body hits in-memory body cache -> 0 git calls.
            with patch.object(gitio.Git, "run", side_effect=AssertionError("second get_body must hit cache")):
                repeat = history.get_body(self.repo, self.record, "inbox", NEW, cache_dir=cache_dir)
            self.assertEqual(repeat, warm)
