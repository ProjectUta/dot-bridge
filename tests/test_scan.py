import contextlib
import io
import json
import os
import runpy
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests.git_fixture import RepositoryFixture
from tests.helpers import app
from tests.helpers.backend import confirm_backend
from tests.test_analyze import VALID
from main import main, validate_config
from swall import handoff, i18n, outbox, verdict, webui
from swall.analyze import SCHEMA_VERSION, cached_analysis, own_letters
from swall.gitio import Git, GitError, ROOT
from swall.handoff import write_handoff
from swall.invites import query_slot
from swall.parser import parse_letter
from swall.scan import Snapshot, fetch_with_retry, scan, selftest, session_report
from swall.state import FileLock, LockBusy, Store, pending_keys


ROSTER = "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| Me | PC |\n| Pal | Mac |\n"
LETTER = "---\nfrom: Pal\nto: Me\ntype: 提问\n---\n问题\n## 已读确认\n- [ ] Me\n"
ONE = "20260101-0001-一.md"
TWO = "20260101-0002-二.md"
BROKEN = "20260101-0003-错误.md"
FIRST_SCAN = "首次运行，请确认整个仓库"


class ScanTests(RepositoryFixture):
    clone_names = ("writer", "reader")
    author, email = "测试", "test@example.invalid"

    @staticmethod
    def seed_files(root):
        inbox = root / ".bridge" / "inbox"
        inbox.mkdir(parents=True)
        (inbox.parent / "contracts.md").write_text(ROSTER, encoding="utf-8")
        for filename, body in ((ONE, LETTER), (TWO, LETTER), (BROKEN, "格式错误 Me")):
            (inbox / filename).write_bytes(body.encode())

    def setUp(self):
        super().setUp()
        # Keep exercising the independent macOS window and reminder path.
        self.enterContext(patch("swall.scan.resident_notifications", return_value=False))
        # Delivery itself is tested here: no undo window first (test_remedy has the window's own tests).
        self.enterContext(patch.object(outbox, "UNDO_SECONDS", 0))
        self.store = Store(self.folder / "data")
        self.writer, self.reader = self.clones
        self.inbox = self.writer.repo / ".bridge" / "inbox"
        self.repo = dict(name="group", branch="main", github="local/chat",
                         me="Me", path=str(self.reader.repo))
        self.config = dict(repos=[self.repo], max_letter_bytes=512, max_analyses_per_scan=1,
                           claude_path=sys.executable, gh_path="unused")
        confirm_backend(self.config, self.store.data)
        self.analyzer = Mock(return_value=(VALID, None))
        self.change_analyzer = Mock(return_value=({"summary": "改动", "detail": "解读"}, None))
        self.status_analyzer = Mock(return_value=(
            {"safe": True, "risk_level": "low", "summary": "正常状态更新", "reason": "无异常"}, None))
        webview = patch.dict(sys.modules, {"webview": Mock()})
        webview.start()
        self.addCleanup(webview.stop)
        self.launch = Mock()

    def publish(self):
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "update")
        self.writer.run("push", "origin", "main")

    def send(self, name, text, *, ours=True, kind="提问"):
        """Push one letter, from this member (or to them); returns its commit."""
        letter = LETTER.replace("问题", text).replace("提问", kind)
        if ours:
            letter = letter.replace("from: Pal\nto: Me", "from: Me\nto: Pal").replace("- [ ] Me", "- [ ] Pal")
        self.assertEqual(parse_letter(name, letter, {"Me", "Pal"}).sender, "Me" if ours else "Pal")
        (self.inbox / name).write_bytes(letter.encode())
        self.publish()
        return self.writer.text("rev-parse", "HEAD")

    def own(self, commits, limit=512):
        return own_letters(self.reader, commits, "Me", roster={"Me", "Pal"}, max_letter_bytes=limit)

    def check_scan(self, gh_runner=None):
        self.assertEqual(scan(self.config, self.store, analyzer=self.analyzer, change_analyzer=self.change_analyzer,
                              status_analyzer=self.status_analyzer, launch=self.launch,
                              sleep=lambda _: None, gh_runner=gh_runner), [])

    def test_invitation_error_preserves_inbox_scan(self):
        with self.store.edit() as state:
            state["pending_invites"] = {"local/chat": {"nova": dict(login="Nova", stage="invited", invited_at=time.time())}}
        with patch.object(self.store, "log", wraps=self.store.log) as log:
            self.check_scan(gh_runner=Mock(side_effect=RuntimeError("offline")))
        self.assertTrue(any("群组查询失败" in call.args[0] and call.args[1] == "local/chat"
                            for call in log.call_args_list))
        self.assertIn(ONE, {item["filename"] for item in self.store.pending()})

    def test_membership_notifications_only_on_review(self):
        from swall import notices
        self.check_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        changed = ROSTER.replace("Pal | Mac", "Pal | 已退出（2026-12-01）") + "| Ash | Linux |\n"
        contracts = self.inbox.parent / "contracts.md"
        contracts.write_text(changed, encoding="utf-8")
        self.publish()
        self.check_scan()
        self.assertFalse(self.store.read().get("notices"))
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        self.check_scan()
        rows = self.store.read()["notices"]
        self.assertEqual([(r["kind"], r["text"]) for r in rows],
                         [("member_left", "Pal 于 2026-12-01 退出群聊"), ("member_joined", "Ash 已加入群 group")])
        with self.store.edit() as state:
            notices.joined(self.store, state, self.repo, "Ash")
        self.assertEqual(len(self.store.read()["notices"]), 2)
        for content in (changed.replace("已退出（2026-12-01）", "Mac"), changed):
            contracts.write_text(content, encoding="utf-8")
            self.publish()
            self.check_scan()
            self.assertEqual(self.ack(self.reader.pin("main")), 0)
        self.assertEqual(sum(r["kind"] == "member_left" for r in self.store.read()["notices"]), 1)

    def test_departed_reader_has_no_unread_or_pending(self):
        self.check_scan()
        (self.inbox.parent / "contracts.md").write_text(ROSTER.replace("Me | PC", "Me | 已退出（2026-12-01）"),
                                                       encoding="utf-8")
        self.publish()
        self.check_scan()
        self.assertFalse(self.store.pending())
        self.assertIn("0 条未读", self.report())

    def test_resident_scan_queues_balloons_without_opening_the_windows(self):
        app.running(self, self.store.data)
        with patch("swall.scan.resident_notifications", return_value=True):
            self.check_scan()
            state = self.store.read()
            self.assertTrue(state["scan_alerts"])
            self.assertTrue(state["scan_mail"])
            self.assertEqual(set(state["scan_alerts"] + state["scan_mail"]), pending_keys(state))
            with self.store.edit() as saved:
                saved.pop("scan_mail")
                saved.pop("scan_alerts")
            self.check_scan()
            self.assertFalse(self.store.read()["scan_mail"])
            self.assertFalse(self.store.read()["scan_alerts"])
        self.launch.assert_not_called()
        self.assertFalse(list((self.store.data / "ui-requests").glob("*.json")))

    def test_tray_gets_the_same_pending_keys_even_while_review_is_open(self):
        app.running(self, self.store.data)
        with FileLock(self.store.data / "ui.lock", None):
            self.check_scan()
        self.launch.assert_not_called()
        state = self.store.read()
        requests = list((self.store.data / "ui-requests").glob("*.json"))
        self.assertEqual(len(requests), 1)
        import json
        request = json.loads(requests[0].read_text("utf8"))
        self.assertEqual((request["action"], request["focus"]), ("scan", ["local/chat", BROKEN]))
        keys = {self.store.item_key(i) for i in self.store.pending()}
        sha = state["repos"]["local/chat"]["last_sha"]
        keys.add(self.store.key("warning", "local/chat", FIRST_SCAN, sha))
        self.assertEqual(pending_keys(state), keys)
        self.check_scan()
        self.launch.assert_not_called()
        self.assertEqual(self.store.read()["last_ui_launch"]["attention"], sorted(keys))

    def ack(self, sha, repo="local/chat"):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return main(["ack", "--repo", repo, sha], config=self.config, store=self.store)

    def report(self):
        return session_report(self.config, self.repo, self.store)

    def simulate_slow_network_call(self):
        lock = self.store.data / "scan.lock"
        self.assertLess(time.time() - lock.stat().st_mtime, 60)
        os.utime(lock, (time.time() - 300,) * 2)

    def test_none_ingests_checks_and_resumes_without_a_new_commit(self):
        from swall import backends
        backends.save_selection(self.config, self.store.data, "none")
        (self.inbox / BROKEN).unlink()
        status = self.inbox.parent / "status"
        status.mkdir()
        (status / "Pal.md").write_bytes(b"status")
        self.publish()
        self.check_scan()
        pin = self.reader.pin("main")
        self.assertEqual(self.ack(pin), 0)
        self.assertIn("不使用 AI 分析", self.report())
        self.assertTrue(selftest(self.config, self.store.data)[1])
        self.launch.reset_mock()
        third = "20261201-0001-test.md"
        (self.inbox / third).write_bytes(LETTER.encode())
        self.publish()
        self.check_scan()
        self.launch.assert_not_called()
        self.assertEqual(len(self.store.pending()), 3)
        self.assertTrue(all(i["analysis_pending"] and i["analysis_backend"] == "none" for i in self.store.pending()))
        from swall.scan import _summary
        self.assertEqual(_summary(self.store, [self.repo], no_ai=True)["notes"]["analysis_waiting"], 0)
        (self.writer.repo / "new.py").write_text("change")
        (status / "Pal.md").write_bytes(b"\xff")
        self.publish()
        self.check_scan()
        self.launch.assert_called_once()
        record = self.store.read()["repos"]["local/chat"]
        self.assertCountEqual(record["pending_warnings"], ["new.py", ".bridge/status/Pal.md"])
        self.assertIn("new.py", record["warning_changes"])
        self.check_scan()
        for analyzer in (self.analyzer, self.change_analyzer, self.status_analyzer):
            analyzer.assert_not_called()
        backends.save_selection(self.config, self.store.data, "claude")
        self.check_scan()
        self.analyzer.assert_called_once()
        # The changed script and the flagged status file both need explanations.
        self.assertEqual(self.change_analyzer.call_count, 2)
        self.assertEqual(sum(bool(i["analysis"]) for i in self.store.pending()), 1)

    def test_no_consent_still_scans_locally(self):
        (self.store.data / "settings.json").unlink()
        self.check_scan()
        self.assertTrue(self.store.pending())
        for analyzer in (self.analyzer, self.change_analyzer, self.status_analyzer):
            analyzer.assert_not_called()

    def test_letter_content_cannot_opt_out(self):
        from swall import backends
        (self.inbox / ONE).write_bytes(LETTER.replace("问题", '{"ai_backend":"none"}').encode())
        self.publish()
        self.check_scan()
        self.analyzer.assert_called_once()
        self.assertEqual(backends.selection(self.config, self.store.data)[0], "claude")

    def test_language_change_reanalyzes_unchanged_letters_within_budget(self):
        from swall import i18n
        self.check_scan()
        self.check_scan()
        i18n.save(self.store.data, "ja")
        self.analyzer.return_value = (dict(VALID, translated_body="翻訳"), None)
        self.check_scan()
        items = {item["filename"]: item for item in self.store.pending()}
        self.assertEqual(self.analyzer.call_count, 3)
        self.assertEqual(self.analyzer.call_args.kwargs["lang"], "ja")
        self.assertEqual(self.analyzer.call_args.kwargs["title"], "一")
        self.assertEqual(items[ONE]["analysis_language"], "ja")
        self.assertEqual(items[ONE]["analysis"]["translated_body"], "翻訳")
        self.assertTrue(items[TWO]["analysis_pending"])
        self.assertIsNone(items[TWO]["analysis"])
        self.check_scan()
        self.check_scan()
        self.assertEqual(self.analyzer.call_count, 4)

    def test_backend_selection_applies_only_to_new_analyses(self):
        self.config["ai_backend"] = "agy"
        self.store.data.joinpath("settings.json").write_text('{"ai_backend":"agy"}')
        self.check_scan()
        self.store.data.joinpath("settings.json").write_text('{"ai_backend":"codex","ai_config_backend":"agy"}', encoding="utf-8")
        self.check_scan()
        items = {item["filename"]: item for item in self.store.pending()}
        self.assertEqual((items[ONE]["analysis_backend"], items[TWO]["analysis_backend"]), ("agy", "codex"))
        self.assertEqual(self.analyzer.call_count, 2)
        self.assertIn("AI 后端：Codex", self.report().splitlines()[0])
        self.config["codex_path"] = sys.executable
        lines, ok = selftest(self.config, self.store.data)
        self.assertTrue(ok)
        self.assertIn(f"Codex 路径：{Path(sys.executable).resolve()}", lines)
        self.store.data.joinpath("settings.json").write_text("{", encoding="utf-8")
        report = self.report()
        self.assertNotIn("Antigravity", report.splitlines()[0])
        self.assertIn("警告：settings.json", report)

    def test_unchanged_skips_fetch_snapshot_mentions_and_completion_log(self):
        self.config["max_analyses_per_scan"] = 2
        self.store.put(dict(repo="other", filename=ONE, fingerprint="older", analysis_pending=True))
        self.check_scan()
        with patch.object(Git, "fetch") as fetch, patch("swall.scan.Snapshot") as snapshot, \
                patch("swall.scan.retry_mentions") as retry, patch.object(self.store, "log") as log:
            self.check_scan()
        fetch.assert_not_called()
        snapshot.assert_not_called()
        retry.assert_not_called()
        log.assert_not_called()
        self.launch.assert_called_once()

    def test_unchanged_repo_drains_deferred_analyses_within_each_scan_budget(self):
        third = "20260101-0004-三.md"
        (self.inbox / third).write_bytes(LETTER.encode())
        self.publish()
        for count, waiting in enumerate(([TWO, third], [third], [], []), 1):
            self.check_scan()
            self.assertEqual(self.analyzer.call_count, min(count, 3))
            self.assertEqual([i["filename"] for i in self.store.pending() if i["analysis_pending"]], waiting)
        self.launch.assert_called_once()

    def test_unchanged_skips_pending_without_remaining_budget(self):
        self.config["repos"].append(dict(self.repo, name="other", github="", path=str(self.writer.repo)))
        self.config["max_analyses_per_scan"] = 0
        self.check_scan()
        with patch.object(Git, "fetch") as fetch:
            self.check_scan()
        fetch.assert_not_called()

        self.config["max_analyses_per_scan"] = 1
        with patch("swall.scan.Snapshot", wraps=Snapshot) as snapshots:
            self.check_scan()
        self.assertEqual([call.args[0].repo for call in snapshots.call_args_list], [self.reader.repo])
        self.analyzer.assert_called_once()

    def test_scan_inputs_reconcile_an_unchanged_commit(self):
        self.config["max_analyses_per_scan"] = 0
        self.check_scan()
        self.writer.run("push", "origin", "HEAD:refs/heads/alternate")
        for settings, key, value, expected in [
            (self.repo, "github", "local/other", [ONE, TWO, BROKEN]),
            (self.repo, "path", str(self.writer.repo), [ONE, TWO, BROKEN]),
            (self.repo, "branch", "alternate", [ONE, TWO, BROKEN]),
            (self.config, "max_letter_bytes", 24, [BROKEN]),
            (self.config, "max_letter_bytes", 512, [ONE, TWO, BROKEN]),
            (self.repo, "me", "Pal", []),
        ]:
            with self.subTest(key=key, value=value), patch.object(Git, "remote_sha") as remote:
                settings[key] = value
                self.check_scan()
                remote.assert_not_called()
                self.assertEqual([i["filename"] for i in self.store.pending()
                                  if i["repo"] == self.repo["github"]], expected)
                self.assertEqual(self.store.read()["repos"][self.repo["github"]]["scan_inputs"][key], value)

    def test_ui_first_launch_and_reminder_at_thirty_minutes(self):
        with patch("swall.scan.time") as clock:
            clock.time.return_value = 10000
            self.check_scan()
            self.launch.assert_called_once()

            clock.time.return_value += 1799
            self.check_scan()
            self.launch.assert_called_once()

            clock.time.return_value += 1
            with FileLock(self.store.data / "ui.lock", stale_after=None):
                self.check_scan()
            self.launch.assert_called_once()
            self.check_scan()
            self.assertEqual(self.launch.call_count, 2)
            clock.time.return_value += 60
            self.check_scan()
            self.assertEqual(self.launch.call_count, 2)

    def test_something_new_opens_a_window_even_while_the_old_ones_are_closing(self):
        from swall import health
        app.running(self, self.store.data)
        self.check_scan()
        self.launch.assert_called_once()
        lock = self.store.data / "ui.lock"
        requests = self.store.data / "ui-requests"
        for number, closing in ((2, False), (3, True)):
            (self.writer.repo / "notes.txt").write_bytes(str(number).encode())
            self.publish()
            with FileLock(lock, stale_after=None):
                if closing:   # takes no more requests: a process of its own waits until it has gone
                    health.write(lock, dict(health.read(lock), closing=True))
                self.check_scan()
                self.assertEqual((self.launch.call_count, len(list(requests.glob("*.json")))), (1 + closing, 1))

    def test_running_tray_replaces_the_thirty_minute_reminder(self):
        from swall import health
        with patch("swall.scan.time") as clock:
            clock.time.return_value = 10000
            self.check_scan()
            self.launch.assert_called_once()
            tray = health.hold(self.store.data / health.TRAY_LOCK)
            self.addCleanup(tray.close)
            clock.time.return_value += 3 * 3600
            self.check_scan()
            self.launch.assert_called_once()   # closed popup stays closed; the tray blinks instead
            path = self.inbox / "20260101-0005-新来信.md"
            path.write_bytes(LETTER.encode())
            self.publish()
            self.check_scan()
            self.assertEqual(self.launch.call_count, 2)   # a new letter still opens it
            tray.close()
            clock.time.return_value += 1800
            self.check_scan()
            self.assertEqual(self.launch.call_count, 3)   # without the tray the reminder is back

    def test_ui_relaunches_for_new_letter_and_new_version(self):
        self.check_scan()
        path = self.inbox / "20260101-0004-来信.md"
        for count, body in ((2, LETTER), (3, LETTER.replace("问题", "新问题"))):
            path.write_bytes(body.encode())
            self.publish()
            self.check_scan()
            self.assertEqual(self.launch.call_count, count)

    def test_ui_relaunches_for_new_repo_warning_with_letters_pending(self):
        from swall import webui
        api = webui.Api(self.config, self.store)
        api._chat_window, api._slide_drawer = Mock(), Mock()
        self.check_scan()
        for count in (2, 3):
            (self.writer.repo / "notes.txt").write_bytes(str(count).encode())
            self.publish()
            self.check_scan()
            self.assertEqual(self.launch.call_count, count)
            sha = self.reader.pin("main")
            focus = self.launch.call_args.args[0]
            self.assertEqual(focus, ["local/chat", "warning:" + sha])
            self.assertTrue(webui._scan_open(api, focus)["ok"])
            api._slide_drawer.assert_not_called()
            self.assertEqual(api.chat_data("local/chat")["focus"], "warning:" + sha)
        self.assertEqual(api._chat_window.show.call_count, 2)
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        webui._scan_open(api, focus)  # A queued request can arrive after acknowledgement.
        self.assertEqual(api._chat_window.show.call_count, 2)
        self.assertIsNone(self.store.read().get("last_ui_launch"))
        self.check_scan()
        self.assertEqual(self.launch.call_count, 4)

    def test_new_warning_after_ack_takes_focus_over_previously_presented_letters(self):
        from swall import webui
        api = webui.Api(self.config, self.store)
        self.check_scan()
        self.assertTrue(api.ack("local/chat", self.reader.pin("main"))["ok"])
        (self.writer.repo / "notes.txt").write_bytes(b"new contents\n")
        self.publish()
        self.check_scan()
        sha = self.reader.pin("main")
        focus = ["local/chat", "warning:" + sha]
        self.launch.assert_called_with(focus)
        self.assertTrue(webui._scan_open(api, focus)["ok"])
        chat = api.chat_data("local/chat")
        self.assertEqual(chat["focus"], focus[1])
        committer = {"name": self.author, "git": f"{self.author} <{self.email}>", "login": None, "member": None}
        self.assertEqual(chat["warnings"][0]["files"], [{"path": "notes.txt", "status": "A", "committers": [committer]}])
        self.assertEqual(chat["warnings"][0]["committers"], [committer])
        self.assertIn("解读", chat["warnings"][0]["detail"])
        self.assertIn({"kind": "add", "text": "new contents"}, api.get_change("local/chat", sha, "notes.txt")["diff"])

    def test_first_scan_fetches_even_with_current_tracking_branch(self):
        with patch("swall.scan.Git", return_value=self.reader), \
                patch.object(self.reader, "remote_sha") as remote, \
                patch.object(self.reader, "fetch", wraps=self.reader.fetch) as fetch:
            self.check_scan()
        remote.assert_not_called()
        fetch.assert_called_once_with("main")
        self.assertEqual(len(self.store.pending()), 3)

    def test_remote_change_triggers_full_scan(self):
        self.config["max_analyses_per_scan"] = 0
        self.check_scan()
        (self.inbox / TWO).unlink()
        self.publish()
        with patch("swall.scan.Git", return_value=self.reader), \
                patch.object(self.reader, "fetch", wraps=self.reader.fetch) as fetch:
            self.check_scan()
        fetch.assert_called_once_with("main")
        self.assertEqual([item["filename"] for item in self.store.pending()], [ONE, BROKEN])

    def test_missing_tracking_ref_is_refetched(self):
        self.config["max_analyses_per_scan"] = 0
        self.check_scan()
        pin = self.reader.pin("main")
        self.reader.run("update-ref", "-d", "refs/remotes/origin/main")
        self.check_scan()
        self.assertEqual(self.reader.pin("main"), pin)

    def test_ls_remote_failure_falls_back_to_fetch(self):
        self.config["max_analyses_per_scan"] = 0
        self.check_scan()
        with patch("swall.scan.Git", return_value=self.reader), \
                patch.object(self.reader, "remote_sha", side_effect=GitError("ls-remote 超时")), \
                patch.object(self.reader, "fetch", wraps=self.reader.fetch) as fetch, \
                patch.object(self.store, "log") as log:
            self.check_scan()
        fetch.assert_called_once_with("main")
        log.assert_any_call("扫描完成", "local/chat")

    def test_search_keeps_previous_limit_until_scan_completes(self):
        self.config["max_letter_bytes"] = 24
        self.check_scan()
        self.config["max_letter_bytes"] = 512
        api = webui.Api(self.config, self.store)
        sha = self.reader.pin("main")
        during = []

        def snapshot(*args, **kwargs):
            during.append(api.client_search_messages("local/chat", sha, "问题"))
            return Snapshot(*args, **kwargs)

        with patch("swall.scan.Snapshot", side_effect=snapshot):
            self.check_scan()
        self.assertEqual([result["matches"] for result in during], [[]])
        self.assertEqual(len(api.client_search_messages("local/chat", sha, "问题")["matches"]), 2)

    def test_client_pending_matches_checked_inbox_oid_during_scan(self):
        from swall.webui import Api
        (self.inbox / "bad.md").write_bytes(b"Me")
        self.publish()
        self.check_scan()
        items = {item["filename"]: item for item in self.store.pending()}
        for name in (ONE, TWO, "bad.md"):
            item = dict(items[name], pinned="b" * 40)
            if name == TWO:
                item["blob_id"] = "c" * 40
            self.store.put(item)
        api = Api(self.config, self.store)
        listed = {row["filename"]: row for row in api.client_letters("local/chat")["letters"]}
        self.assertTrue(listed[ONE]["pending"])
        self.assertFalse(listed[TWO].get("pending"))
        self.assertEqual(api.client_groups()[0]["pending"], 3)  # ONE, BROKEN and bad.md
        self.assertTrue(api.client_open_review(self.store.item_key(items[ONE]))["ok"])
        self.assertFalse(api.client_open_review(self.store.item_key(items[TWO]))["ok"])

    def test_skipped_repo_retries_only_owed_mentions(self):
        self.config["max_analyses_per_scan"] = 2
        self.check_scan()
        pin = self.reader.pin("main")
        from swall.repoinfo import remember_repo
        with self.store.edit() as state:
            state["query_dates"] = {"local/chat": query_slot()}
            remember_repo(state, "local/chat", {"private": True})   # its visibility is known too
            state["plans"][self.store.key("local/chat", ONE, "source")] = {
                "mention": True, "filename": ONE, "candidate": pin, "to": ["Pal"]}
            state["mention_retries"][self.store.key("local/chat", TWO, pin)] = ["Pal"]
            state["mentions"][self.store.key("local/chat", TWO, pin)] = "pending"
            state["mention_retries"][self.store.key("other", TWO, pin)] = ["Pal"]

        def github_call(argv):
            self.simulate_slow_network_call()
            return b"[]"

        gh = Mock(side_effect=github_call)
        with patch.object(Git, "fetch") as fetch:
            self.assertEqual(scan(self.config, self.store, launch=self.launch, gh_runner=gh), [])
            with patch("swall.scan.retry_mentions") as retry:
                self.check_scan()
        fetch.assert_not_called()
        retry.assert_not_called()
        self.assertEqual(gh.call_count, 3)
        self.assertEqual(self.store.read()["mentions"], {
            self.store.key("local/chat", name, pin): "sent" for name in (ONE, TWO)})

    def test_empty_inbox_warns_and_ack_requires_shown_full_sha_and_scan_lock(self):
        self.config["repos"].append(dict(self.repo, name="other", github="", path=str(self.writer.repo)))
        for path in self.inbox.iterdir():
            path.unlink()
        self.publish()
        self.check_scan()
        self.assertEqual(self.store.pending(), [])
        self.assertIn(FIRST_SCAN, self.store.read()["repos"]["other"]["pending_warnings"])
        self.launch.assert_called_once()
        with FileLock(self.store.data / "ui.lock", stale_after=None):
            self.check_scan()
        self.launch.assert_called_once()
        shown = self.writer.text("rev-parse", "HEAD")
        self.assertIn(FIRST_SCAN, self.report())
        self.assertIn(shown, self.report())
        for wrong in ("0" * len(shown), shown[:12]):
            self.assertNotEqual(self.ack(wrong), 0)
        self.assertNotEqual(self.ack(shown, "unknown"), 0)
        # Ack succeeds immediately even while scan.lock is held.
        with FileLock(self.store.data / "scan.lock"), patch("swall.state.time.sleep") as sleep:
            self.assertEqual(self.ack(shown), 0)
            sleep.assert_not_called()
        self.assertNotIn(FIRST_SCAN, self.report())
        self.assertEqual(self.ack(shown, "other"), 0)
        records = [json.loads(line) for log in (self.store.data / "logs").glob("*.log")
                   for line in log.read_text("utf-8").splitlines()]
        self.assertEqual([(r["repo"], r["event"]) for r in records if "已确认仓库告警" in r["event"]],
                         [(name, f"已确认仓库告警 {shown[:12]}") for name in ("local/chat", "other")])
        self.check_scan()
        self.assertNotIn(FIRST_SCAN, self.report())
        self.launch.assert_called_once()
        self.analyzer.assert_not_called()

    def test_warnings_survive_empty_queue_safe_letters_and_reverts(self):
        self.check_scan()
        initial = self.writer.text("rev-parse", "HEAD")
        self.assertEqual(self.ack(initial), 0)
        danger = self.writer.repo / "notes.txt"
        danger.write_bytes(b"new")
        for path in self.inbox.iterdir():
            path.unlink()
        self.publish()
        self.check_scan()
        self.assertEqual(self.store.pending(), [])
        self.assertIn("其他 1 个", self.report())
        warned = self.writer.text("rev-parse", "HEAD")
        danger.unlink()
        self.publish()
        between_scans = self.report()
        self.assertIn(warned, between_scans)
        self.assertEqual(self.store.read()["repos"]["local/chat"]["last_sha"], warned)
        self.check_scan()
        (self.inbox / ONE).write_bytes(LETTER.encode())
        self.publish()
        self.check_scan()
        self.assertEqual([i["filename"] for i in self.store.pending()], [ONE])
        self.assertIn("其他 1 个", self.report())
        self.assertNotEqual(self.ack(warned), 0)
        self.assertIn("其他 1 个", self.report())
        self.assertEqual(self.ack(self.writer.text("rev-parse", "HEAD")), 0)
        self.assertNotIn("其他 1 个", self.report())

    def test_change_reverted_between_scans_still_warns(self):
        self.check_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        path = self.writer.repo / ".gitattributes"
        path.write_bytes(b"# changed")
        self.publish()
        path.unlink()
        self.publish()
        self.check_scan()
        self.assertIn("其他 1 个", self.report())
        record = self.store.read()["repos"]["local/chat"]
        self.assertEqual(record["warning_changes"][".gitattributes"]["diff_note"], "改动已被撤销（两端内容相同）")
        self.change_analyzer.assert_not_called()

    def test_warning_base_cache_and_scan_wide_independent_budgets(self):
        from swall import changes
        self.config["repos"].append(dict(self.repo, name="other", github=""))
        self.config["max_change_analyses_per_scan"] = 1
        self.check_scan()
        initial = self.reader.pin("main")
        for group in ("local/chat", "other"):
            self.assertEqual(self.ack(initial, group), 0)
        self.assertEqual(self.analyzer.call_count, 1)
        path = self.writer.repo / "notes.txt"
        path.write_bytes(b"first\n")
        (self.writer.repo / "binary.dat").write_bytes(b"\0\1")
        self.publish()
        observed = []
        def explain(diff, config):
            groups = self.store.read()["repos"]
            observed.append(any(r["warning_changes"].get("notes.txt", {}).get("explain_status") == "pending"
                                for r in groups.values()))
            return {"summary": "增加说明", "detail": "第一行"}, None
        self.change_analyzer.side_effect = explain
        self.check_scan()
        self.assertEqual((self.analyzer.call_count, self.change_analyzer.call_count), (2, 1))
        records = self.store.read()["repos"]
        self.assertEqual(records["local/chat"]["warning_base"], initial)
        self.assertEqual(records["other"]["warning_changes"]["notes.txt"]["explain_status"], "pending")
        self.assertEqual(changes.file_detail(self.store, "local/chat", records["local/chat"], "binary.dat")["diff_note"],
                         "二进制文件")
        self.check_scan()
        self.assertEqual(self.change_analyzer.call_count, 2)
        # A new pin with identical blob endpoints reuses the same file analysis.
        (self.inbox / ONE).write_bytes(LETTER.replace("问题", "改信").encode())
        self.publish()
        self.check_scan()
        self.assertEqual(self.change_analyzer.call_count, 2)
        self.assertEqual(observed, [True, True])
        records = self.store.read()["repos"]
        self.assertEqual(records["local/chat"]["warning_base"], initial)
        cached = changes.file_detail(self.store, "local/chat", records["local/chat"], "notes.txt")
        self.assertEqual(cached["detail"], "第一行")
        self.assertIn({"kind": "add", "text": "first"}, cached["diff"])
        self.assertEqual(len(list((self.store.data / "changes").iterdir())), 2)
        self.assertEqual(self.ack(records["local/chat"]["last_sha"]), 0)
        self.assertIsNone(self.store.read()["repos"]["local/chat"]["warning_base"])
        self.assertEqual(len(list((self.store.data / "changes").iterdir())), 1)
        self.assertEqual(changes.file_detail(self.store, "other", records["other"], "notes.txt"), cached)

    def test_default_change_budget_and_later_scan_without_refetch(self):
        self.config["max_analyses_per_scan"] = 0
        self.check_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        for i in range(6):
            (self.writer.repo / f"file{i}.txt").write_bytes(b"shared contents")
        self.publish()
        self.change_analyzer.return_value = (None, "解读超时")
        self.check_scan()
        self.assertEqual(self.change_analyzer.call_count, 5)
        with patch.object(Git, "fetch") as fetch:
            self.check_scan()
            self.check_scan()
        fetch.assert_not_called()
        self.assertEqual(self.change_analyzer.call_count, 6)
        from swall.changes import file_detail
        record = self.store.read()["repos"]["local/chat"]
        detail = file_detail(self.store, "local/chat", record, "file0.txt")
        self.assertEqual((detail["explain_status"], detail["detail"]), ("error", "解读超时"))
        self.assertTrue(detail["diff"])
        self.analyzer.assert_not_called()

    def test_warning_authors_merge_skip_and_ack(self):
        base = self.reader.pin("main")
        from swall.repoinfo import remember_repo
        with self.store.edit() as state:
            state["query_dates"] = {"local/chat": query_slot()}
            remember_repo(state, "local/chat", {"private": True})   # its visibility is known too
            state["repos"]["local/chat"] = {"last_sha": base, "pending_warnings": ["legacy.ini"]}
        self.assertIn("其他 1 个", self.report())
        gh = Mock()
        path = self.writer.repo / ".bridge" / "contracts.md"
        path.write_text(ROSTER + "\n", encoding="utf-8")
        (self.writer.repo / "notes.txt").write_bytes(b"one")
        self.publish()
        first = self.writer.text("rev-parse", "HEAD")
        mapped = "mapped-user（Git：测试 <test@example.invalid>）"
        report = session_report(self.config, self.repo, self.store, gh_runner=gh)
        self.assertIn("成员约定 1 个", report)
        self.assertNotIn("test@example.invalid", report)
        gh.assert_not_called()

        def compare(argv):
            self.assertEqual(argv[2], f"repos/local/chat/compare/{base}...{first}?per_page=100")
            self.assertIn("--paginate", argv)
            self.assertIn(ONE, [item["filename"] for item in self.store.pending()])
            saved = self.store.read()["repos"]["local/chat"]
            self.assertEqual(saved["warning_commits"]["notes.txt"], [[first, "测试 <test@example.invalid>（未核实）"]])
            return f"{first}\tmapped-user\n".encode()

        gh.side_effect = compare
        self.check_scan(gh)
        self.check_scan(gh)
        gh.assert_called_once()

        self.writer.run("config", "user.name", "Second")
        self.writer.run("config", "user.email", "second@example.invalid")
        path.write_text(ROSTER, encoding="utf-8")
        self.publish()
        second = self.writer.text("rev-parse", "HEAD")
        self.writer.run("config", "user.name", "Third")
        self.writer.run("config", "user.email", "third@example.invalid")
        path.write_text(ROSTER + "\n", encoding="utf-8")
        self.publish()
        latest = self.writer.text("rev-parse", "HEAD")

        def offline_lookup(argv):
            self.simulate_slow_network_call()
            if gh.call_count == 2:
                return b"null\n"
            raise OSError("offline")

        gh.side_effect = offline_lookup
        self.check_scan(gh)
        third = "Third <third@example.invalid>（未核实）"
        fallback = "Second <second@example.invalid>（未核实）"
        record = self.store.read()["repos"]["local/chat"]
        # Oldest commit first, also across scans.
        self.assertEqual(record["warning_authors"], {".bridge/contracts.md": [mapped, fallback, third],
                                                     "notes.txt": [mapped]})
        self.assertEqual(record["warning_commits"], {
            ".bridge/contracts.md": [[first, mapped], [second, fallback], [latest, third]],
            "notes.txt": [[first, mapped]]})
        report = self.report()
        for detail in (mapped, "mapped-user", "second@example.invalid", "legacy.ini", "notes.txt"):
            self.assertNotIn(detail, report)
        self.assertCountEqual(record["pending_warnings"], ["legacy.ini", ".bridge/contracts.md", "notes.txt"])
        self.assertEqual(self.ack(record["last_sha"]), 0)
        cleared = self.store.read()["repos"]["local/chat"]
        self.assertEqual(cleared["warning_authors"], {})
        self.assertEqual(cleared["warning_commits"], {})
        self.assertEqual(cleared["pending_warnings"], [])

    def test_merge_counts_only_content_the_scan_has_not_seen(self):
        self.check_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        root = self.writer.repo
        (root / "kept.txt").write_bytes(b"v1")
        self.publish()
        self.writer.run("branch", "side")
        (root / "kept.txt").write_bytes(b"v2")
        (root / "main.txt").write_bytes(b"main only")
        self.publish()
        self.check_scan()
        seen = self.reader.pin("main")
        self.assertEqual(self.ack(seen), 0)

        self.writer.run("checkout", "-q", "side")
        self.writer.run("config", "user.name", "Side")
        (root / "notes.txt").write_bytes(b"from side")
        self.writer.run("add", "--all")
        self.writer.run("commit", "-q", "-m", "side")
        side = self.writer.text("rev-parse", "HEAD")
        self.writer.run("checkout", "-q", "main")
        self.writer.run("config", "user.name", "Merger")
        self.writer.run("merge", "-q", "--no-ff", "--no-commit", "side")
        # The merger brings kept.txt back to v1 from before the scanned commit and adds a file of its own.
        self.writer.run("checkout", "side", "--", "kept.txt")
        (root / "evil.txt").write_bytes(b"merge only")
        self.writer.run("add", "--all")
        self.writer.run("commit", "-q", "-m", "merge")
        merge = self.writer.text("rev-parse", "HEAD")
        self.writer.run("push", "-q", "origin", "main")
        self.check_scan()

        record = self.store.read()["repos"]["local/chat"]
        # Against the side tip the merge also differs in main.txt, which the scan had already seen at `seen`;
        # notes.txt is reported by the side commit that wrote it, not by whoever merged it.
        self.assertCountEqual(record["pending_warnings"], ["notes.txt", "kept.txt", "evil.txt"])
        side_author, merger = (f"{name} <test@example.invalid>（未核实）" for name in ("Side", "Merger"))
        self.assertEqual(record["warning_commits"], {"notes.txt": [[side, side_author]],
                                                     "kept.txt": [[merge, merger]], "evil.txt": [[merge, merger]]})
        self.assertEqual(record["warning_authors"]["notes.txt"], [side_author])
        report = self.report()
        self.assertIn(f"拉取前请先看这些改动（{seen} 之后到 {merge} 的累计改动）：", report)
        self.assertIn("其他 3 个", report)
        for private in ("notes.txt", "kept.txt", "Side", "Merger", "test@example.invalid"):
            self.assertNotIn(private, report)
        self.assertEqual(self.ack(merge), 0)
        self.assertEqual(self.store.read()["repos"]["local/chat"]["warning_commits"], {})

    def test_merge_is_judged_by_its_own_roster_for_status_files_it_carries(self):
        self.check_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        contracts = self.inbox.parent / "contracts.md"
        self.writer.run("checkout", "-q", "-b", "side")
        self.writer.run("config", "user.name", "Side")
        contracts.write_text(ROSTER + "| Mallory | PC |\n", encoding="utf-8")
        self.writer.run("commit", "-q", "-am", "add Mallory")
        status = self.inbox.parent / "status"
        status.mkdir()
        (status / "Mallory.md").write_bytes(b"allowed on the side branch")
        self.writer.run("add", "--all")
        self.writer.run("commit", "-q", "-m", "Mallory status")
        self.writer.run("checkout", "-q", "main")
        self.writer.run("config", "user.name", "Merger")
        self.writer.run("merge", "-q", "--no-ff", "--no-commit", "side")
        # The merge keeps the status file but takes the roster without Mallory.
        self.writer.run("checkout", "HEAD", "--", ".bridge/contracts.md")
        self.writer.run("commit", "-q", "-m", "merge")
        merge = self.writer.text("rev-parse", "HEAD")
        self.writer.run("push", "-q", "origin", "main")
        self.check_scan()
        record = self.store.read()["repos"]["local/chat"]
        self.assertCountEqual(record["pending_warnings"], [".bridge/contracts.md", ".bridge/status/Mallory.md"])
        merger = "Merger <test@example.invalid>（未核实）"
        self.assertEqual(record["warning_commits"][".bridge/status/Mallory.md"], [[merge, merger]])
        self.assertEqual([author for _, author in record["warning_commits"][".bridge/contracts.md"]],
                         ["Side <test@example.invalid>（未核实）"])

    def test_sync_read_archived_deleted_and_expired_handoffs(self):
        self.check_scan()
        items = self.store.pending()
        folder = self.store.data / "handoff"
        for item in items:
            self.store.handoff_path(item).parent.mkdir(parents=True, exist_ok=True)
            self.store.handoff_path(item).write_bytes(b"handoff")
        key = self.store.item_key(items[0])
        with self.store.edit() as state:
            state["plans"][key] = {"candidate": self.reader.pin("main")}
        (self.inbox / ONE).write_bytes(LETTER.replace("[ ]", "[x]").encode())
        archive = self.inbox.parent / "archive"
        archive.mkdir()
        (self.inbox / TWO).rename(archive / TWO)
        (self.inbox / BROKEN).unlink()
        self.publish()
        recent, expired = (folder / (digit * 24 + ".md") for digit in "12")
        unrelated = [folder / "notes.md", folder / ("A" * 24 + ".md")]
        for path, age in ((recent, 6), (expired, 8), (expired.with_suffix(".json"), 8),
                          *((p, 8) for p in unrelated)):
            path.write_bytes(b"other handoff")
            os.utime(path, (time.time() - age * 86400,) * 2)
        self.check_scan()
        self.assertEqual(self.store.pending(), [])
        self.assertEqual(self.store.read()["handled"], {self.store.item_key(i): "read_elsewhere" for i in items})
        # The group's own handoff folder stays (empty: read elsewhere took each letter's file with it).
        self.assertCountEqual(folder.iterdir(), [recent, *unrelated, self.store.handoff_dir("local/chat")])
        self.assertEqual(list(self.store.handoff_dir("local/chat").iterdir()), [])

    def legacy_handed_off(self, item, *, at=None):
        """The state the version before the handoff redo left: handed_off, a time, and the queue file gone."""
        key = self.store.item_key(item)
        with self.store.edit() as state:
            state["handled"][key] = "handed_off"
            if at is not None:
                state["handed_off_at"][key] = at
        self.store.remove_stale(item)
        return key

    def test_a_handed_off_letter_waits_until_its_remote_receipt_is_checked(self):
        self.check_scan()
        item = next(i for i in self.store.pending() if i["filename"] == ONE)
        key = self.store.item_key(item)
        path = write_handoff(self.store, item, self.repo)
        handoff.add_records(self.store, [(key, handoff.new_record("file", {"outcome": "folder"}, at=time.time(),
                                                                  note=handoff.note_name(self.store, path)))])
        (self.inbox / TWO).write_bytes(LETTER.replace("[ ]", "[x]").encode())
        self.publish()
        self.check_scan()
        self.assertIn(ONE, [i["filename"] for i in self.store.pending()])   # opening the folder is not a read
        self.assertNotIn(key, self.store.read()["handled"])
        self.assertTrue(path.is_file())
        (self.inbox / ONE).write_bytes(LETTER.replace("[ ]", "[x]").encode())
        self.publish()
        self.check_scan()
        self.assertNotIn(ONE, [i["filename"] for i in self.store.pending()])
        self.assertEqual(self.store.read()["handled"][key], "read_elsewhere")
        self.assertEqual(len(self.store.read()["handoffs"][key]), 1)   # its record stays: it can go again
        self.assertTrue(path.is_file())   # and its file: an AI may be working from it

    def test_a_day_after_a_handoff_one_notice_and_the_letter_keeps_waiting(self):
        self.check_scan()
        item = next(i for i in self.store.pending() if i["filename"] == ONE)
        key = self.store.item_key(item)
        handoff.add_records(self.store, [(key, handoff.new_record("codex", {"outcome": "prefilled"},
                                                                  at=time.time() - 24 * 3600 - 1))])
        self.check_scan()
        self.check_scan()
        notices = [n for n in self.store.read()["notices"] if n["kind"] == "handoff"]
        self.assertEqual([(n["text_key"], n["params"]) for n in notices], [("notice_handoff_unread", {"filename": ONE})])
        self.assertIn(key, [self.store.item_key(i) for i in self.store.pending()])
        self.assertNotIn(key, self.store.read()["handled"])

    def test_old_handoffs_move_to_records_and_never_come_back_as_read(self):
        self.check_scan()
        first, second, broken = self.store.pending()
        self.store.finish(broken, "ignored")
        keys = [self.legacy_handed_off(item, at=1000.0) for item in (first, second)]
        (self.inbox / ONE).write_bytes(LETTER.replace("[ ]", "[x]").encode())
        archive = self.inbox.parent / "archive"
        archive.mkdir()
        (self.inbox / TWO).rename(archive / TWO)
        self.publish()
        with patch("swall.state.time.time", return_value=time.time() + 25 * 3600):
            self.check_scan()
            with patch.object(Git, "fetch") as fetch:
                self.check_scan()
            fetch.assert_not_called()
        self.assertEqual(self.store.pending(), [])
        state = self.store.read()
        # No queued task: the remote decides. One checked there, one archived: neither is back, each keeps a
        # legacy record, and neither is taken as read here.
        self.assertEqual([key in state["handled"] for key in keys], [False, False])
        self.assertEqual([state["handoffs"][key][0]["outcome"] for key in keys], ["legacy", "legacy"])
        self.assertEqual(state["handed_off_at"], {})

    def test_an_old_handoff_with_no_receipt_left_and_unread_on_the_remote_comes_back(self):
        # The old version kept "handed_off" when queuing the receipt failed, or the failed task was discarded.
        self.check_scan()
        item = next(i for i in self.store.pending() if i["filename"] == ONE)
        key = self.legacy_handed_off(item, at=time.time() - 3600)
        self.assertEqual(self.store.read()["outbox"], {})
        self.check_scan()
        self.check_scan()
        state = self.store.read()
        remote = self.reader.blob(self.reader.pin("main"), ".bridge/inbox/" + ONE).decode("utf-8")
        self.assertIn("- [ ] Me", remote)   # still unread there
        self.assertIn(key, [self.store.item_key(i) for i in self.store.pending()])
        self.assertNotIn(key, state["handled"])
        self.assertEqual(state["handoffs"][key][0]["outcome"], "legacy")
        self.assertEqual(state["outbox"], {})

    def test_a_damaged_state_file_says_what_to_do_without_a_backup_wherever_it_is_said(self):
        self.store.data.mkdir(parents=True, exist_ok=True)
        self.store.path.write_bytes(b"")
        with self.assertRaises(ValueError) as caught:
            self.store.read()
        for lang, word in (("zh", "改名"), ("en", "rename"), ("ja", "ファイル名を変えて")):
            said = i18n.diagnostic(str(caught.exception), lang)
            self.assertIn(word, said)
            self.assertEqual(said, i18n.t("vd_state_damaged", lang))
        self.assertEqual(str(caught.exception), verdict._ZH["vd_state_damaged"])

    def test_an_old_receipt_that_was_refused_stays_and_the_letter_is_back(self):
        self.check_scan()
        item = next(i for i in self.store.pending() if i["filename"] == ONE)
        key = self.legacy_handed_off(item, at=1000.0)
        with self.store.edit() as state:
            state["outbox"]["t"] = dict(id="t", group="local/chat", kind="read", status="failed", filename=ONE,
                                        queue_key=key, handoff=True)
        self.check_scan()
        self.check_scan()
        state = self.store.read()
        self.assertEqual({id: task["status"] for id, task in state["outbox"].items()}, {"t": "failed"})
        self.assertNotIn(key, state["handled"])
        self.assertIn(key, [self.store.item_key(i) for i in self.store.pending()])
        self.assertEqual(state.get("notices", []), [])   # nothing goes out by itself: nothing to say

    def test_rescan_keeps_the_handoff_file_only_for_the_same_letter(self):
        self.check_scan()
        original = self.store.pending()[0]
        path = self.store.handoff_path(original)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"handoff")
        self.check_scan()
        self.assertTrue(path.exists())
        (self.inbox / ONE).write_bytes(LETTER.replace("问题", "改稿").encode())
        (self.inbox / TWO).write_bytes(b"x" * 513)
        self.publish()
        self.check_scan()
        replacement = self.store.pending()[0]
        self.assertNotEqual(replacement["fingerprint"], original["fingerprint"])
        self.assertFalse(path.exists())
        self.assertEqual(self.store.read()["handled"], {})

    def test_cleanup_skips_symlink_to_expired_regular_file(self):
        folder = self.store.data / "handoff"
        folder.mkdir(parents=True)
        link = folder / ("a" * 24 + ".md")
        target = self.folder / "expired.md"
        target.write_bytes(b"old")
        os.utime(target, (time.time() - 8 * 86400,) * 2)
        try:
            link.symlink_to(target)
        except OSError:
            # Windows may deny symlink creation. Model both stat results in that case.
            os.link(target, link)
            real_lstat = Path.lstat

            def lstat(path):
                if path == link:
                    return Mock(st_mode=stat.S_IFLNK, st_mtime=target.stat().st_mtime)
                return real_lstat(path)

            with patch.object(Path, "lstat", lstat):
                self.check_scan()
        else:
            self.check_scan()
        self.assertTrue(link.exists())
        self.assertEqual(target.read_bytes(), b"old")

    def test_migration_rebuilds_old_queue_before_enabling_fast_path(self):
        self.config["max_analyses_per_scan"] = 0
        self.check_scan()
        for item in self.store.pending():
            del item["blob_id"]
            self.store.put(item)
        with self.store.edit() as state:
            del state["version"]
            record = state["repos"]["local/chat"]
            record["warnings"] = record.pop("pending_warnings") + ["legacy.cmd"]
        with patch.object(Git, "contracts", return_value=b"invalid roster"):
            self.assertTrue(scan(self.config, self.store, launch=self.launch))
        self.assertNotIn("version", self.store.read())
        with patch.object(Git, "remote_sha") as remote:
            self.check_scan()
        remote.assert_not_called()
        state = self.store.read()
        self.assertEqual(state["version"], 2)
        record = state["repos"]["local/chat"]
        self.assertNotIn("warnings", record)
        self.assertCountEqual(record["pending_warnings"], [FIRST_SCAN, "legacy.cmd"])
        objects = self.reader.objects(record["last_sha"], ".bridge/inbox")
        self.assertEqual({i["filename"]: i["blob_id"] for i in self.store.pending()},
                         {name: entry[2] for name, entry in objects.items()})
        self.assertEqual(self.ack(record["last_sha"]), 0)
        with patch.object(Git, "fetch") as fetch:
            self.check_scan()
        fetch.assert_not_called()
        self.assertEqual(self.store.read()["repos"]["local/chat"]["pending_warnings"], [])

    def test_legacy_state_and_corrupt_roster(self):
        other = dict(self.repo, name="other", github="")
        self.config["repos"].append(other)
        with self.store.edit() as state:
            state["repos"]["local/chat"] = {"last_sha": self.reader.pin("main"), "warnings": ["legacy.cmd"]}
            state["repos"]["other"] = {"last_sha": self.reader.pin("main")}
        self.check_scan()
        self.assertIn(FIRST_SCAN, self.report())
        self.assertIn("脚本 1 个", self.report())
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        other_report = session_report(self.config, other, self.store)
        self.assertIn(FIRST_SCAN, other_report)
        self.assertNotIn("脚本 1 个", other_report)
        self.config["repos"].remove(other)
        (self.inbox.parent / "contracts.md").write_bytes(b"broken")
        status = self.inbox.parent / "status" / "Me.md"
        status.parent.mkdir()
        status.write_bytes(b"update")
        self.publish()
        self.assertTrue(scan(self.config, self.store, analyzer=self.analyzer, launch=self.launch))
        failed_sha = self.reader.pin("main")
        self.assertEqual(self.store.read()["repos"]["local/chat"]["last_sha"], failed_sha)
        self.assertIn(".bridge/status/Me.md", self.store.read()["repos"]["local/chat"]["pending_warnings"])
        with self.assertRaisesRegex(ValueError, "成员约定 1 个"):
            self.report()
        # Repair the roster in a later commit. Its earlier warning is still outstanding.
        (self.inbox.parent / "contracts.md").write_text(ROSTER, encoding="utf-8")
        self.publish()
        self.check_scan()
        self.assertIn("成员约定 1 个", self.report())
        self.assertNotEqual(self.ack(failed_sha), 0)

    def test_member_status_name_and_both_modes(self):
        status = self.inbox.parent / "status"
        status.mkdir()
        (self.inbox.parent / "contracts.md").write_text(
            ROSTER + "| CLAUDE | PC |\n| AGENTS | PC |\n| Mixed | PC |\n", encoding="utf-8")
        for member in ("Me", "Pal"):
            (status / f"{member}.md").write_bytes(b"original")
        self.publish()
        self.check_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)

        (status / "Me.md").write_bytes(b"edited")
        (status / "nested").mkdir()
        unexpected = ("CLAUDE.md", "AGENTS.md", "Guest.md", "mixed.md", "nested/Pal.md")
        for name in unexpected:
            (status / name).write_bytes(b"update")
        self.publish()
        self.check_scan()
        self.assertCountEqual(self.store.read()["repos"]["local/chat"]["pending_warnings"],
                              [f".bridge/status/{name}" for name in unexpected])

        for modes in (("100755", "120000"), ("100644", "100644")):
            self.assertEqual(self.ack(self.reader.pin("main")), 0)
            paths = (".bridge/status/Me.md", ".bridge/status/Pal.md")
            for path, mode in zip(paths, modes):
                oid = self.writer.text("rev-parse", "HEAD:" + path)
                self.writer.run("update-index", "--cacheinfo", mode, oid, path)
            self.writer.run("commit", "-m", "status modes")
            self.writer.run("push", "origin", "main")
            self.check_scan()
            self.assertCountEqual(self.store.read()["repos"]["local/chat"]["pending_warnings"], paths)

    def test_status_uses_new_roster_of_each_commit_between_scans(self):
        self.check_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        status = self.inbox.parent / "status"
        status.mkdir()
        for member in ("New", "Later"):
            (status / f"{member}.md").write_bytes(b"update")
        contracts = self.inbox.parent / "contracts.md"
        contracts.write_text(ROSTER + "| New | PC |\n", encoding="utf-8")
        self.publish()
        self.writer.run("config", "user.name", "Later editor")
        contracts.write_text(ROSTER + "| Later | PC |\n", encoding="utf-8")
        (status / "Later.md").write_bytes(b"allowed edit")
        self.publish()
        self.check_scan()
        self.assertCountEqual(self.store.read()["repos"]["local/chat"]["pending_warnings"],
                              [".bridge/contracts.md", ".bridge/status/Later.md"])
        authors = self.store.read()["repos"]["local/chat"]["warning_authors"]
        self.assertEqual(authors[".bridge/status/Later.md"], ["测试 <test@example.invalid>（未核实）"])

    def test_archive_requires_deleted_inbox_blob_in_range(self):
        # Archival provenance is independent of the analysis size limit.
        self.config["max_letter_bytes"] = 32
        self.check_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        archive = self.inbox.parent / "archive"
        archive.mkdir()
        # 删除和写入可以分属本次扫描区间内的两个提交。
        original = (self.inbox / ONE).read_bytes()
        copied = (self.inbox / BROKEN).read_bytes()
        (self.inbox / ONE).unlink()
        (self.inbox / BROKEN).unlink()
        self.publish()
        (self.inbox / BROKEN).write_bytes(copied)
        (archive / ONE).write_bytes(original.replace(b'- [ ] Me', b'- [x] Me'))
        (self.inbox / TWO).unlink()
        (archive / TWO).write_bytes(original + b"changed")
        (archive / BROKEN).write_bytes((self.inbox / BROKEN).read_bytes())
        self.publish()
        self.check_scan()
        self.assertCountEqual(self.store.read()["repos"]["local/chat"]["pending_warnings"],
                              [f".bridge/archive/{TWO}", f".bridge/archive/{BROKEN}"])
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        (archive / ONE).write_bytes(original + b"changed later")
        self.publish()
        self.check_scan()
        self.assertEqual(self.store.read()["repos"]["local/chat"]["pending_warnings"], [f".bridge/archive/{ONE}"])

    def test_raw_allowlist_checks_renames_directory_filenames_and_both_modes(self):
        archive = self.inbox.parent / "archive"
        archive.mkdir()
        (archive / ONE).write_bytes(LETTER.encode())
        (self.writer.repo / "incoming.txt").write_bytes(b"outside")
        self.publish()
        self.check_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        (self.writer.repo / "incoming.txt").rename(archive / TWO)
        (self.inbox / ONE).rename(self.writer.repo / "outgoing.txt")
        (self.inbox / TWO).write_bytes(LETTER.replace("问题", "更新").encode())
        (self.inbox / BROKEN).unlink()
        (self.inbox / "sub").mkdir()
        (self.inbox / "sub" / ONE).write_bytes(b"nested")
        (archive / "invalid.md").write_bytes(b"bad name")
        self.publish()
        self.check_scan()
        report = self.report()
        flagged = self.store.read()["repos"]["local/chat"]["pending_warnings"]
        self.assertCountEqual(flagged, ["incoming.txt", "outgoing.txt", f".bridge/inbox/sub/{ONE}",
                                       ".bridge/archive/invalid.md", f".bridge/archive/{TWO}"])
        self.assertIn("归档 2 个", report)
        for path in flagged:
            self.assertNotIn(path, report)
        self.assertNotIn(FIRST_SCAN, report)

        for mode in ("100755", "100644", "120000", "100644"):
            with self.subTest(new_mode=mode):
                self.assertEqual(self.ack(self.reader.pin("main")), 0)
                path = f".bridge/archive/{ONE}"
                oid = self.writer.text("rev-parse", "HEAD:" + path)
                self.writer.run("update-index", "--cacheinfo", mode, oid, path)
                self.writer.run("commit", "-m", "mode change")
                self.writer.run("push", "origin", "main")
                self.check_scan()
                self.assertIn(path, self.store.read()["repos"]["local/chat"]["pending_warnings"])

    def test_budget_ignore_references_warning_and_local_tree_untouched(self):
        local = self.reader.repo / ".bridge" / "inbox" / ONE
        local.write_bytes(b"dirty local contents")
        self.check_scan()
        first, second, bad = self.store.pending()
        self.assertEqual(first["raw"], LETTER)
        self.assertTrue(first["analysis"])
        self.assertTrue(second["analysis_pending"])
        self.assertTrue(bad["format_error"])
        self.assertEqual(self.analyzer.call_count, 1)
        self.store.finish(first, "ignored")
        self.store.finish(bad, "ignored")
        self.check_scan()
        self.assertEqual(self.analyzer.call_count, 2)
        (self.inbox / BROKEN).unlink()
        self.publish()
        self.check_scan()
        self.assertEqual(self.analyzer.call_count, 2)
        (self.inbox / ONE).write_bytes(LETTER.replace("问题", "新问题").encode())
        (self.inbox / TWO).write_bytes(LETTER.replace("[ ]", "[x]").encode())
        (self.writer.repo / "changed.ps1").write_bytes(b"# inert fixture")
        (self.inbox / BROKEN).write_bytes(
            LETTER.replace("type: 提问", "type: 回复\nreply_to: 20000101-0000-不存在.md").encode())
        self.publish()
        with FileLock(self.store.data / "ui.lock", stale_after=None):
            self.check_scan()
        self.assertEqual(self.launch.call_count, 2)
        changed, broken = self.store.pending()
        self.assertEqual(changed["filename"], ONE)
        self.assertIn("reply_to", broken["format_error"])
        self.assertEqual(self.analyzer.call_count, 3)
        self.assertEqual(local.read_bytes(), b"dirty local contents")
        self.assertNotEqual(self.reader.text("rev-parse", "HEAD"), changed["pinned"])
        output = session_report(self.config, self.repo, self.store)
        self.assertIn("1 条未读消息（另有 1 封格式错误）", output)
        self.assertIn("脚本 1 个", output)
        self.assertNotIn("changed.ps1", output)
        self.check_scan()
        self.assertEqual(self.analyzer.call_count, 3)
        log = next((self.store.data / "logs").glob("*.log")).read_text("utf-8")
        self.assertNotIn("新问题", log)

    def test_size_utf8_links_and_archived_reference(self):
        parent = self.inbox.parent / "archive"
        parent.mkdir()
        (parent / TWO).write_bytes((self.inbox / TWO).read_bytes())
        (self.inbox / TWO).unlink()
        reply = LETTER.replace("type: 提问", f"type: 回复\nreply_to: {TWO}").encode()
        (self.inbox / ONE).write_bytes(reply)
        self.config["max_letter_bytes"] = len(reply)
        (self.inbox / BROKEN).write_bytes(b"o" * 550 + b"Me")
        (self.inbox / "bad.md").write_bytes(b"Me\xff")
        (self.inbox / "skip.md").write_bytes(b"x" * 550)
        # A link blob can be created directly in Git even without Windows symlink privileges.
        self.writer.run("add", "--all")
        oid = self.writer.run("hash-object", "-w", "--stdin", input=b"Me-link").stdout.strip().decode()
        self.writer.run("update-index", "--add", "--cacheinfo", "120000", oid, ".bridge/inbox/link.md")
        self.writer.run("commit", "-m", "objects")
        self.writer.run("push", "origin", "main")
        fingerprint = parse_letter(TWO, LETTER, {"Me", "Pal"}).fingerprint
        with self.store.edit() as state:  # Handled here before it was archived, so it is background for ONE.
            state["handled"][Store.key("local/chat", TWO, fingerprint)] = "marked_read"
            state["shown"][Store.key("local/chat", TWO, fingerprint)] = 1
        with patch("swall.scan.Git", return_value=self.reader), patch.object(
                self.reader, "run", wraps=self.reader.run) as git_run:
            self.check_scan()
            report = session_report(self.config, self.repo, self.store)
        items = {i["filename"]: i for i in self.store.pending()}
        self.assertEqual(set(items), {ONE, "bad.md", "link.md"})
        self.assertIsNone(items[ONE]["format_error"])
        self.assertIn("UTF-8", items["bad.md"]["format_error"])
        oid = items["bad.md"]["blob_id"]
        self.assertEqual(oid, self.reader.text("rev-parse", "origin/main:.bridge/inbox/bad.md"))
        with self.assertRaisesRegex(ValueError, "分析完成后"):
            write_handoff(self.store, items["bad.md"], self.repo)
        self.assertIn("符号链接", items["link.md"]["format_error"])
        self.assertEqual(self.analyzer.call_count, 1)
        history = self.analyzer.call_args.kwargs["context"][1]
        self.assertEqual(len(history), 1)
        self.assertTrue(history[0].startswith(TWO + "\nfrom: Pal\n"))
        # Both over-limit blobs count, even when they do not contain the user's name.
        self.assertIn("1 条未读消息（另有 4 封格式错误）", report)
        commands = [call.args for call in git_run.call_args_list]
        self.assertNotIn("grep", [args[0] for args in commands])
        pin = items[ONE]["pinned"]
        self.assertNotIn("show", [args[0] for args in commands])
        # The roster uses a pinned revision and path. All letters use pinned blob IDs.
        blob_reads = {args[2] for args in commands if args[:2] == ("cat-file", "blob")}
        archived_oid = self.reader.objects(pin, ".bridge/archive")[TWO][2]
        self.assertEqual(blob_reads, {items[name]["blob_id"] for name in items}
                         | {archived_oid, f"{pin}:.bridge/contracts.md"})
        log = next((self.store.data / "logs").glob("*.log")).read_text("utf-8")
        for name in (BROKEN, "skip.md"):
            self.assertTrue(any(name in line and "字节上限" in line for line in log.splitlines()))
        self.assertNotIn("o" * 550, log)
        self.assertNotIn("x" * 550, log)

    def test_unreviewed_letters_never_reach_the_analysis_or_the_handoff(self):
        # Like an injected model, the mock copies every background letter into situation.
        self.analyzer.side_effect = lambda raw, config, **kwargs: (
            dict(VALID, situation="\n".join(kwargs["context"][1])[:1500]), None)
        archive = self.inbox.parent / "archive"
        archive.mkdir()
        (self.inbox / ONE).write_bytes(LETTER.replace("问题", "PENDING-ONE").encode())
        (self.inbox / TWO).write_bytes(LETTER.replace("问题", "PENDING-TWO").encode())
        # Tree signals any member can forge without a warning: a ticked receipt, the archive, from: Me.
        (self.inbox / "20260102-0001-预勾.md").write_bytes(
            LETTER.replace("问题", "FORGED-TICKED").replace("[ ]", "[x]").encode())
        (archive / "20260102-0002-归档.md").write_bytes(LETTER.replace("问题", "FORGED-ARCHIVED").encode())
        (self.inbox / "20260102-0003-冒充.md").write_bytes(
            LETTER.replace("问题", "FORGED-FROM-ME").replace("from: Pal\nto: Me", "from: Me\nto: Pal")
            .replace("- [ ] Me", "- [ ] Pal").encode())
        self.publish()
        forged = ("PENDING-TWO", "FORGED-TICKED", "FORGED-ARCHIVED", "FORGED-FROM-ME")
        self.check_scan()  # The budget of one goes to ONE while TWO is still pending.
        items = {item["filename"]: item for item in self.store.pending()}
        text = write_handoff(self.store, items[ONE], self.repo).read_text("utf-8")
        self.assertIn("PENDING-ONE", text)
        for marker in forged:
            self.assertNotIn(marker, text)
        self.assertEqual(self.analyzer.call_count, 1)
        self.assertEqual(self.analyzer.call_args.kwargs["context"][1], [])
        # Control: shown and handled here, so it reaches TWO's handoff.
        self.store.mark_shown(items[ONE])
        self.store.finish(items[ONE], "marked_read")
        self.check_scan()
        self.assertEqual(self.analyzer.call_count, 2)
        history = self.analyzer.call_args.kwargs["context"][1]
        self.assertEqual(len(history), 1)
        self.assertTrue(history[0].startswith(ONE + "\n"))
        items = {item["filename"]: item for item in self.store.pending()}
        text = write_handoff(self.store, items[TWO], self.repo).read_text("utf-8")
        self.assertIn("PENDING-ONE", text)
        for marker in forged[1:]:
            self.assertNotIn(marker, text)

    def test_our_plan_is_read_from_the_letters_this_device_sent_and_not_from_ones_that_say_they_are_ours(self):
        names = [f"20260103-000{i}-计划.md" for i in range(1, 6)]
        sent = [self.send(name, f"PLAN-{i}") for i, name in enumerate(names, 1)]
        chat = self.send("20260103-0006-好.md", "CHAT", kind="闲聊")   # No plan in it, though it is the newest.
        self.send("20260104-0001-冒充.md", "FORGED-PLAN")   # From me, says the tree; not sent from here.
        other = self.send("20260104-0002-别人.md", "PAL-WROTE", ours=False)
        (self.inbox / names[4]).write_bytes((self.inbox / names[4]).read_bytes().replace(b"PLAN-5", b"REWRITTEN"))
        self.publish()   # Changed after it was sent: what was sent counts, even with this commit among them.
        commits = [*sent, chat, other, self.writer.text("rev-parse", "HEAD")]
        with self.store.edit() as state:
            state["send_receipts"] = {"local/chat": {str(i): sha for i, sha in enumerate(commits)},
                                      "other/group": {"x": self.writer.text("rev-parse", "HEAD")}}
        self.check_scan()
        own = self.analyzer.call_args.kwargs["own"]
        self.assertEqual([letter.split("\n", 1)[0] for letter in own], [names[4], names[3], names[2]])
        self.assertIn("PLAN-5", own[0])
        for marker in ("CHAT", "FORGED-PLAN", "PAL-WROTE", "REWRITTEN"):
            self.assertNotIn(marker, str(own))
        with patch("swall.analyze.OWN_WINDOW", 5):   # The last commits, not the first: two plans among these five.
            self.assertEqual([letter.split("\n", 1)[0] for letter in self.own(commits)], [names[4], names[3]])
        self.assertEqual(self.own(commits[-1:]), [])   # It changed a letter and added none.

    def test_a_letter_is_analysed_without_our_plan_when_the_sent_commits_cannot_be_read(self):
        plan = self.send("20260103-0001-计划.md", "PLAN")
        with self.store.edit() as state:   # One is gone, and a damaged file gives neither an option nor an error.
            state["send_receipts"] = {"local/chat": {"gone": "d" * 40, "plan": plan, "none": None, "n": 7, "o": "--all"}}
        self.check_scan()
        own, = self.analyzer.call_args.kwargs["own"]
        self.assertIn("PLAN", own)
        items = {item["filename"]: item for item in self.store.pending()}
        self.assertEqual(items[ONE]["analysis"], VALID)
        self.assertEqual(self.own(["d" * 40]), [])
        self.assertEqual(self.own([plan], limit=1), [])   # A letter that cannot be read: none, and no error.

    def test_a_letter_unread_here_and_archived_is_analysed_again_after_an_upgrade_and_keeps_a_current_analysis(self):
        self.config["max_analyses_per_scan"] = 9
        self.check_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        items = {item["filename"]: item for item in self.store.pending()}
        old = {k: v for k, v in VALID.items() if k != "differs"} | {"risk_level": "high"}
        self.store.put(dict(items[TWO], analysis_version=SCHEMA_VERSION - 1, analysis=old))
        self.store.put(dict(items[ONE], analysis=dict(VALID, said="KEPT")))
        with self.store.edit() as state:
            state["local_unread"] = {self.store.item_key(items[n]): dict(at=1.0, status="marked_read") for n in (ONE, TWO)}
        archive = self.inbox.parent / "archive"
        archive.mkdir()
        for name in (ONE, TWO):
            (archive / name).write_bytes((self.inbox / name).read_bytes().replace(b"[ ]", b"[x]"))
            (self.inbox / name).unlink()
        self.publish()
        found = lambda: {i["filename"]: (i["analysis"] and i["analysis"]["said"], i["analysis_pending"], i.get("prior_risk"))
                         for i in self.store.items() if i["filename"] in (ONE, TWO)}
        risk = {"risk_level": "high", "suspicious_instructions": []}
        self.analyzer.reset_mock()
        with patch.dict(self.config, max_analyses_per_scan=0):   # No turn yet: it waits, its risk still known.
            self.check_scan()
        self.assertEqual(found(), {ONE: ("KEPT", False, None), TWO: (None, True, risk)})
        self.check_scan()
        self.assertEqual(found(), {ONE: ("KEPT", False, None), TWO: (VALID["said"], False, None)})
        self.check_scan()
        self.assertEqual(self.analyzer.call_count, 1)

    def test_analyses_from_before_the_background_fix_are_hidden_and_redone(self):
        self.check_scan()
        item = dict(self.store.pending()[0], analysis=dict(VALID, situation="QUOTED-PENDING-LETTER"))
        self.store.put(item)
        text = write_handoff(self.store, self.store.pending()[0], self.repo).read_text("utf-8")
        self.assertIn("QUOTED-PENDING-LETTER", text)  # Control: a current analysis reaches the handoff.
        # Version 7 could include unopened letters and unchecked status text.
        self.store.put(dict(item, analysis_version=7))
        # Only a current, successful analysis can be handed off.
        with self.assertRaisesRegex(ValueError, "分析完成后"):
            write_handoff(self.store, self.store.pending()[0], self.repo)
        self.check_scan()
        redone = self.store.pending()[0]
        self.assertEqual((redone["analysis"], redone["analysis_version"]), (VALID, SCHEMA_VERSION))
        self.assertEqual(self.analyzer.call_count, 2)

    def test_upgrade_preserves_risk_until_successful_replacement(self):
        from swall.history import pending_index
        self.check_scan()
        one = next(i for i in self.store.pending() if i["filename"] == ONE)
        risk = dict(risk_level="high", suspicious_instructions=["索取密钥"])
        self.store.put(dict(one, analysis_version=7, analysis=dict(VALID, **risk)))
        self.config["max_analyses_per_scan"] = 0
        self.check_scan()
        # A v7 item already awaiting reanalysis carries only the risk from the previous upgrade.
        pending = next(i for i in self.store.pending() if i["filename"] == ONE)
        self.assertEqual(pending["prior_risk"], risk)
        self.store.put(dict(pending, analysis_version=7))
        self.check_scan()
        self.config["max_analyses_per_scan"] = 2
        for failed in (False, True):
            if failed:
                self.analyzer.return_value = (None, "offline")
                self.check_scan()
            item = next(i for i in self.store.pending() if i["filename"] == ONE)
            visible = pending_index(self.store, [item], reader="Me")["local/chat", ONE]
            self.assertEqual(visible["risk_level"], "high")
            self.assertEqual(visible["suspicious_instructions"], ["索取密钥"])
            with self.assertRaisesRegex(ValueError, "索取密钥"):
                write_handoff(self.store, item, self.repo)
        self.analyzer.return_value = (VALID, None)
        self.check_scan()
        visible = pending_index(self.store, reader="Me")["local/chat", ONE]
        self.assertEqual(visible["risk_level"], "low")
        self.assertNotIn("prior_risk", next(i for i in self.store.pending() if i["filename"] == ONE))

    def test_upgrade_drops_queued_handoffs_written_from_old_analyses(self):
        self.config["max_analyses_per_scan"] = 2
        self.check_scan()
        one, two = (i for i in self.store.pending() if not i["format_error"])
        old = dict(one, analysis_version=7, analysis=dict(VALID, situation="旧版背景"))
        self.store.put(old)
        self.assertEqual(cached_analysis(old, "Me"), (None, None))
        with self.assertRaisesRegex(ValueError, "分析完成后"):
            write_handoff(self.store, old, self.repo)
        stale, kept = self.store.handoff_path(one), self.store.handoff_path(two)
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.write_text("旧版背景", encoding="utf-8")
        kept.write_text("当前版本", encoding="utf-8")
        # A format error carries no analysis, so its handoff stays even with an old version number.
        broken = next(i for i in self.store.pending() if i["format_error"])
        self.store.put(dict(broken, analysis_version=7))
        broken_handoff = self.store.handoff_path(broken)
        broken_handoff.write_text("格式错误项", encoding="utf-8")
        self.check_scan()
        self.assertFalse(stale.exists())
        self.assertEqual(kept.read_text("utf-8"), "当前版本")
        self.assertEqual(broken_handoff.read_text("utf-8"), "格式错误项")
        current = next(i for i in self.store.pending() if i["filename"] == ONE)
        self.assertEqual((current["analysis_version"], current["analysis"]), (SCHEMA_VERSION, VALID))

    def test_ignored_letters_are_not_background(self):
        # Ignoring is how the window keeps a letter out, so an ignored letter never counts as reviewed.
        self.analyzer.side_effect = lambda raw, config, **kwargs: (
            dict(VALID, situation="\n".join(kwargs["context"][1])[:1500]), None)
        (self.inbox / ONE).write_bytes(LETTER.replace("问题", "IGNORED-ONE").encode())
        self.publish()
        self.check_scan()  # The budget of one goes to ONE.
        self.store.finish(next(i for i in self.store.pending() if i["filename"] == ONE), "ignored")
        self.check_scan()
        self.assertEqual(self.analyzer.call_count, 2)
        self.assertEqual(self.analyzer.call_args.kwargs["context"][1], [])
        two = next(i for i in self.store.pending() if i["filename"] == TWO)
        self.assertNotIn("IGNORED-ONE", write_handoff(self.store, two, self.repo).read_text("utf-8"))

    def background_of_two(self, review, *, one_fails=False, one_body="UNSEEN-ONE"):
        """ONE is analysed first (or its analysis fails), review(api) handles it in the window, then TWO is analysed.

        Returns TWO's background letters and its handoff. The analyser copies the background into situation."""
        def analyse(raw, config, **kwargs):
            if one_fails and "UNSEEN-ONE" in raw:
                return None, "分析超时"
            return dict(VALID, situation="\n".join(kwargs["context"][1])[:4000]), None
        self.analyzer.side_effect = analyse
        (self.inbox / ONE).write_bytes(LETTER.replace("问题", one_body).encode())
        self.publish()
        self.check_scan()  # A budget of one goes to ONE.
        api = webui.Api(self.config, self.store)
        refresh = patch.object(api, "_refresh")
        refresh.start()
        self.addCleanup(refresh.stop)
        review(api)
        calls = self.analyzer.call_count
        self.check_scan()
        self.assertEqual(self.analyzer.call_count, calls + 1)  # TWO, analysed after the review.
        self.assertNotIn("UNSEEN-ONE", self.analyzer.call_args.args[0])
        two = next(i for i in self.store.pending() if i["filename"] == TWO)
        self.assertIsNotNone(two["analysis"])
        return self.analyzer.call_args.kwargs["context"][1], write_handoff(self.store, two, self.repo).read_text("utf-8")

    def queue_key(self, api, name):
        row = next(r for r in api.chat_data("local/chat")["messages"] if r["filename"] == name)
        self.assertTrue(row["pending"])
        return row["queue_key"]

    def show_full_text(self, api, name):
        """What chat.js does when 查看全文 draws a pending letter: client_body, then client_mark_shown."""
        body = api.client_body("local/chat", "inbox", name)
        self.assertTrue(body["ok"], body)
        return api.client_mark_shown("local/chat", name, body["commit"])

    def mark_read(self, api, name):
        """The 标为已读 button on the card needs neither the full text nor the analysis."""
        result = api.mark_read(self.queue_key(api, name))
        self.assertTrue(result.get("queued"), result)
        outbox.drain_group(self.config, self.repo, self.store)
        self.assertEqual(self.store.read()["outbox"], {})

    def hand_off(self, api, name):
        self.queue_key(api, name)
        preview = api.handoff_preview([{"group": "local/chat", "filename": name, "blob": None}])
        with patch.object(handoff, "_open_target"):
            result = api.handoff_confirm(preview["token"], "file")
        self.assertTrue(result["ok"], result)

    def assert_not_background(self, context, handoff):
        self.assertEqual(context, [])
        self.assertNotIn("UNSEEN-ONE", handoff)

    def assert_background(self, context, handoff):
        self.assertEqual(len(context), 1)
        self.assertTrue(context[0].startswith(ONE + "\n") and "UNSEEN-ONE" in context[0])
        lines = [line for line in handoff.splitlines() if "UNSEEN-ONE" in line]
        self.assertTrue(lines)
        self.assertTrue(all(line.startswith("> ") for line in lines))  # Quoted model output.

    def test_marking_read_without_the_full_text_keeps_a_letter_out_of_background(self):
        self.assert_not_background(*self.background_of_two(lambda api: self.mark_read(api, ONE)))
        self.assertEqual(list(self.store.read()["handled"].values()), ["marked_read"])
        self.assertEqual(self.store.read()["shown"], {})

    def test_marking_read_after_the_full_text_was_shown_makes_it_background(self):
        def review(api):
            self.assertEqual(self.show_full_text(api, ONE), {"ok": True})
            self.mark_read(api, ONE)
        self.assert_background(*self.background_of_two(review))

    def test_full_text_shown_before_the_analysis_was_ready_does_not_count(self):
        self.config["max_analyses_per_scan"] = 0

        def review(api):
            self.assertEqual(self.show_full_text(api, ONE), {"ok": False, "error": "尚未分析"})
            self.config["max_analyses_per_scan"] = 1
            self.check_scan()  # Now ONE has its analysis, but its full text has not been on screen since.
            self.assertIsNotNone(next(i for i in self.store.pending() if i["filename"] == ONE)["analysis"])
            self.mark_read(api, ONE)
        self.assert_not_background(*self.background_of_two(review))

    def test_full_text_shown_again_once_the_analysis_is_ready_counts(self):
        self.config["max_analyses_per_scan"] = 0

        def review(api):
            self.assertEqual(self.show_full_text(api, ONE), {"ok": False, "error": "尚未分析"})
            self.config["max_analyses_per_scan"] = 1
            self.check_scan()
            self.assertEqual(self.store.read()["shown"], {})  # The analysis arriving does not count the display.
            self.assertEqual(self.show_full_text(api, ONE), {"ok": True})  # Showing it again does.
            self.mark_read(api, ONE)
        self.assert_background(*self.background_of_two(review))

    def test_full_text_shown_after_a_failed_analysis_does_not_count(self):
        def review(api):
            one = next(i for i in self.store.pending() if i["filename"] == ONE)
            self.assertEqual((one["analysis"], one["analysis_error"]), (None, "分析超时"))
            self.assertEqual(self.show_full_text(api, ONE), {"ok": False, "error": "尚未分析"})
            self.mark_read(api, ONE)  # Still allowed after a failed analysis.
        self.assert_not_background(*self.background_of_two(review, one_fails=True))
        self.assertEqual(self.store.read()["shown"], {})

    def test_handing_off_without_the_full_text_keeps_a_letter_out_of_background(self):
        self.assert_not_background(*self.background_of_two(lambda api: self.hand_off(api, ONE)))
        self.assertEqual(self.store.read()["handled"], {})

    def test_handing_off_is_not_reading_so_even_a_shown_letter_is_not_background(self):
        def review(api):
            self.assertEqual(self.show_full_text(api, ONE), {"ok": True})
            self.hand_off(api, ONE)
        self.assert_not_background(*self.background_of_two(review))

    def test_full_text_shown_before_the_letter_changed_does_not_count(self):
        def review(api):
            self.assertEqual(self.show_full_text(api, ONE), {"ok": True})
            # Pal edits the letter: a new fingerprint, queued and analysed again, then marked read unseen.
            (self.inbox / ONE).write_bytes(LETTER.replace("问题", "UNSEEN-ONE, EDITED").encode())
            self.publish()
            self.check_scan()
            one = next(i for i in self.store.pending() if i["filename"] == ONE)
            self.assertEqual(len(self.store.read()["shown"]), 1)  # The version shown before the edit.
            self.assertNotIn(self.store.item_key(one), self.store.read()["shown"])
            self.mark_read(api, ONE)
        self.assert_not_background(*self.background_of_two(review))

    def test_letters_handled_before_the_shown_record_existed_are_not_background(self):
        def review(api):
            self.assertEqual(self.show_full_text(api, ONE), {"ok": True})
            self.mark_read(api, ONE)
            # A state.json written before this version: the same handled record, no "shown" field at all.
            path = self.store.path
            state = json.loads(path.read_text("utf-8"))
            shown = state.pop("shown")
            self.assertEqual((len(shown), list(state["handled"].values())), (1, ["marked_read"]))
            path.write_text(json.dumps(state, ensure_ascii=False), "utf-8")
            self.assertEqual(self.store.read()["shown"], {})
        self.assert_not_background(*self.background_of_two(review))
        self.assertEqual(self.store.read()["shown"], {})  # Nothing is inferred for it later either.

    def test_background_holds_only_the_text_the_window_draws(self):
        tags = "".join(chr(0xE0000 + ord(c)) for c in "TAG-HIDDEN")  # Tag characters: nothing on screen.
        body = f"UNSEEN-ONE\n```FENCE-INFO-HIDDEN\nVISIBLE-CODE\n```\nZERO\u200bWIDTH {tags}END"

        def review(api):
            drawn = json.dumps(api.client_body("local/chat", "inbox", ONE)["body"], ensure_ascii=False)
            self.assertIn("VISIBLE-CODE", drawn)
            self.assertNotIn("FENCE-INFO-HIDDEN", drawn)  # The card has no place for a fence's info string.
            self.assertEqual(self.show_full_text(api, ONE), {"ok": True})
            self.mark_read(api, ONE)
        context, handoff = self.background_of_two(review, one_body=body)
        self.assert_background(context, handoff)
        self.assertIn("VISIBLE-CODE", context[0])
        self.assertIn("ZEROWIDTH END", context[0])
        for text in (context[0], handoff):
            self.assertNotIn("FENCE-INFO-HIDDEN", text)
            self.assertFalse(set(tags + "\u200b") & set(text))

    def test_upgrade_drops_old_handoffs_offline_and_without_analysing(self):
        self.check_scan()
        one = next(i for i in self.store.pending() if i["filename"] == ONE)
        self.store.put(dict(one, analysis_version=7, analysis=dict(VALID, situation="旧版背景")))
        stale = self.store.handoff_path(one)
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.write_text("旧版背景", encoding="utf-8")
        self.config["max_analyses_per_scan"] = 0
        self.reader.run("remote", "set-url", "origin", str(self.folder / "offline.git"))
        calls = self.analyzer.call_count
        scan(self.config, self.store, analyzer=self.analyzer, change_analyzer=self.change_analyzer,
             launch=self.launch, sleep=lambda _: None)
        self.assertFalse(stale.exists())
        self.assertEqual(self.analyzer.call_count, calls)
        item = next(i for i in self.store.pending() if i["filename"] == ONE)
        self.assertEqual((item["analysis_version"], item["analysis"], item["analysis_pending"]),
                         (SCHEMA_VERSION, None, True))
        # A handoff written after that cannot carry the old analysis, so later scans keep it. (v2 refuses
        # to write one until the analysis is redone, so the file stands in for one written then.)
        with self.assertRaisesRegex(ValueError, "分析完成后"):
            write_handoff(self.store, item, self.repo)
        fresh = self.store.handoff_path(item)
        fresh.parent.mkdir(parents=True, exist_ok=True)
        fresh.write_text("当前版本", encoding="utf-8")
        scan(self.config, self.store, analyzer=self.analyzer, change_analyzer=self.change_analyzer,
             launch=self.launch, sleep=lambda _: None)
        self.assertTrue(fresh.exists())

    def test_session_fallback_and_read_only_selftest(self):
        # Dry-run fetch tests connectivity without advancing the local tracking branch.
        before = self.reader.pin("main")
        (self.inbox / "20260101-0004-其他.md").write_bytes(b"to: Pal\n")
        self.publish()
        lines, ok = selftest(self.config, self.store.data)
        self.assertTrue(ok)
        self.assertIn("通过", lines[0])
        self.assertIn("合格 2 封，格式错误 1 封", lines[1])
        self.assertEqual(self.reader.pin("main"), before)
        self.reader.fetch("main")
        lines, ok = selftest(self.config, self.store.data)
        self.assertTrue(ok)
        self.assertIn("合格 2 封，格式错误 2 封", lines[1])
        self.assertNotIn("20260101-0004-其他.md", "\n".join(lines))
        self.assertNotIn(BROKEN, "\n".join(lines))
        self.reader.run("remote", "set-url", "origin", str(self.folder / "offline.git"))
        lines, ok = selftest(self.config, self.store.data)
        self.assertFalse(ok)
        self.assertIn("fetch 连通性：失败", lines[0])
        report = session_report(self.config, self.repo, self.store)
        self.assertIn("2 条未读消息（另有 1 封格式错误）", report)
        self.assertIn("本次未能核对远端", report)
        self.assertNotIn("git merge", report)
        self.assertFalse((self.store.data / "state.json").exists())

    def test_selftest_checks_optional_local_identity(self):
        settings = self.reader.repo / ".claude" / "settings.local.json"
        settings.parent.mkdir()
        for contents, warn in [('{}', False), ('{"env": {"BRIDGE_ME": "Me"}}', False),
                               ('{"env": {"BRIDGE_ME": "Pal"}}', True)]:
            with self.subTest(contents=contents):
                settings.write_text(contents, encoding="utf-8-sig")
                lines, ok = selftest(self.config, self.store.data)
                self.assertTrue(ok)
                self.assertEqual(any("警告" in line and "BRIDGE_ME" in line for line in lines), warn)

        settings.write_text("{", encoding="utf-8")
        lines, ok = selftest(self.config, self.store.data)
        self.assertFalse(ok)
        self.assertTrue(any("settings.local.json" in line and "失败" in line for line in lines))

    def test_selftest_fails_for_unknown_member(self):
        self.repo["me"] = "Unknown"
        lines, ok = selftest(self.config, self.store.data)
        self.assertFalse(ok)
        self.assertTrue(any("本机用户不在成员名单" in line for line in lines))

    def test_selftest_requires_webview_without_opening_a_window(self):
        with patch.dict(sys.modules, {"webview": None}):
            lines, ok = selftest(self.config, self.store.data)
        self.assertFalse(ok)
        self.assertTrue(any("pywebview 导入失败" in line for line in lines))

    def test_unversioned_analysis_requeued_even_when_tip_unchanged(self):
        self.config["max_analyses_per_scan"] = 2
        self.check_scan()
        item = self.store.pending()[0]
        item.pop("analysis_version")
        item.update(analysis={"summary": "旧版", "sender_intent": "旧版"}, analysis_pending=False)
        self.store.put(item)
        self.config["max_analyses_per_scan"] = 0
        self.check_scan()
        pending = self.store.pending()[0]
        self.assertTrue(pending["analysis_pending"])
        self.assertIsNone(pending["analysis"])
        self.config["max_analyses_per_scan"] = 1
        self.check_scan()
        self.assertEqual(self.store.pending()[0]["analysis"], VALID)
        self.assertEqual(self.analyzer.call_count, 3)

    def test_an_unchanged_letter_is_analyzed_for_the_new_local_reader(self):
        contracts = self.inbox.parent / "contracts.md"
        contracts.write_text(ROSTER + "| Bo | PC |\n", encoding="utf-8")
        shared = LETTER.replace("to: Me", "to: Me, Bo") + "- [ ] Bo\n"
        (self.inbox / ONE).write_text(shared, encoding="utf-8")
        self.publish()
        self.check_scan()
        shown = self.store.pending()[0]
        self.assertEqual(shown["analysis_me"], "Me")
        self.repo["me"] = "Bo"
        self.check_scan()
        updated = self.store.pending()[0]
        self.assertEqual(updated["fingerprint"], shown["fingerprint"])
        self.assertEqual(updated["analysis_me"], "Bo")
        self.assertEqual(self.analyzer.call_args.kwargs["me"], "Bo")

    def test_a_new_letter_is_dated_when_a_scan_first_sees_it(self):
        # activity_at (the order of the group list, design 5.4): the time a scan here first saw a letter that the inbox
        # and the archive did not have at the commit checked before; never the time its sender wrote in its name.
        def scanned():
            before = time.time()
            self.check_scan()
            return before, time.time(), self.store.read().get("activity_at", {})

        before, after, seen = scanned()
        self.assertEqual(list(seen), ["local/chat"])            # the first check: the group is new here
        first = seen["local/chat"]
        self.assertTrue(before <= first <= after)
        checked = self.store.read()["repos"]["local/chat"]["checked_sha"]
        archive = self.inbox.parent / "archive"
        archive.mkdir()
        (self.inbox / TWO).rename(archive / TWO)                 # a letter moved to the archive is not new
        self.publish()
        self.assertEqual(scanned()[2], {"local/chat": first})
        self.assertNotEqual(self.store.read()["repos"]["local/chat"]["checked_sha"], checked)   # it was checked
        (archive / TWO).rename(self.inbox / TWO)                 # nor one back from it
        self.publish()
        self.assertEqual(scanned()[2], {"local/chat": first})
        (self.inbox / "20990101-0000-未来.md").write_text(LETTER, encoding="utf-8")
        self.publish()
        before, after, seen = scanned()
        self.assertTrue(first <= before <= seen["local/chat"] <= after)   # when it came, not 2099


class StateTests(unittest.TestCase):
    def test_finishing_with_another_status_clears_handoff_time(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            item = dict(repo="group", filename=ONE, fingerprint="a")
            key = store.item_key(item)
            with self.assertRaises(ValueError):   # a handoff is a record now, never a handled status
                store.finish(item, "handed_off")
            with store.edit() as state:
                state["handled"][key] = "handed_off"
                state["handed_off_at"][key] = 1.0
            store.finish(item, "ignored")
            self.assertNotIn(key, store.read()["handed_off_at"])

    def test_optional_antigravity_project(self):
        config = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(config.pop("antigravity_project"), "")
        validate_config(config)
        for value in ("", "项目 &?#", "项" * 200):
            with self.subTest(value=value):
                validate_config(dict(config, antigravity_project=value))
        for value in (None, False, 1, [], "项" * 201, "a\nb", "a\x00b"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "antigravity_project"):
                validate_config(dict(config, antigravity_project=value))

    def test_change_analysis_budget_defaults_to_five_and_accepts_zero(self):
        config = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8-sig"))
        del config["max_change_analyses_per_scan"]
        validate_config(config)
        self.assertEqual(config["max_change_analyses_per_scan"], 5)
        config["max_change_analyses_per_scan"] = 0
        validate_config(config)
        for value in (-1, True, "5", 2.5):
            config["max_change_analyses_per_scan"] = value
            with self.assertRaisesRegex(ValueError, "max_change_analyses_per_scan"):
                validate_config(config)

    def test_cli_requires_python_310(self):
        with patch.object(sys, "version_info", (3, 9)), self.assertRaisesRegex(SystemExit, "Python 3.10"):
            runpy.run_path(str(ROOT / "main.py"))

    def test_lock_expiry_and_owner_token(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "scan.lock"
            with FileLock(p) as old:
                with self.assertRaises(LockBusy), FileLock(p):
                    self.fail("重复持锁")
                os.utime(p, (time.time() - 601,) * 2)
                with FileLock(p):
                    with self.assertRaises(LockBusy):
                        old.refresh()
                    old.__exit__(None, None, None)
                    self.assertTrue(p.exists())
            self.assertFalse(p.exists())

    def test_lock_acquired_after_release_within_wait(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as holder:
            path = Path(directory) / "scan.lock"
            holder.enter_context(FileLock(path))
            release = threading.Timer(0.1, holder.close)
            release.start()
            try:
                with FileLock(path, wait=2) as acquired:
                    acquired.refresh()  # verifies ownership
            finally:
                release.join()

    def test_lock_still_busy_after_wait(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scan.lock"
            with FileLock(path):
                start = time.monotonic()
                with self.assertRaisesRegex(LockBusy, "已有操作正在运行"), FileLock(path, wait=0.5):
                    self.fail("重复持锁")
                self.assertGreaterEqual(time.monotonic() - start, 0.49)

    def test_lock_default_and_zero_wait_do_not_sleep(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scan.lock"
            with FileLock(path), patch("swall.state.time.sleep") as sleep:
                with self.assertRaises(LockBusy), FileLock(path):
                    self.fail("重复持锁")
                with self.assertRaises(LockBusy), FileLock(path, wait=0):
                    self.fail("重复持锁")
                sleep.assert_not_called()

    def test_fetch_retry_intervals(self):
        git, sleeper = Mock(), Mock()
        git.fetch.side_effect = [GitError("失败")] * 3 + [None]
        fetch_with_retry(git, "main", sleeper)
        self.assertEqual(git.fetch.call_count, 4)
        self.assertEqual([x.args for x in sleeper.call_args_list], [(20,)] * 3)

    def test_queue_replacement_and_isolation(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory))
            original = dict(repo="one", filename="invalid:<a>.md", fingerprint="a")
            newer = dict(original, fingerprint="b")
            other = dict(original, repo="two")
            store.put(original)
            store.put(newer)
            store.put(other)
            store.finish(original, "ignored")
            store.finish(original, "read_elsewhere")  # A concurrent scan keeps the locally recorded action.
            store.put(original)
            self.assertEqual(store.pending(), [newer, other])
            self.assertEqual(store.read()["handled"][store.item_key(original)], "ignored")
