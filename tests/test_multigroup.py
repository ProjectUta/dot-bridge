"""多群隔离和旧群键迁移的回归测试，只用临时本地仓库。"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from main import validate_config
from swall import changes, health, history, migration, verdict
from swall.analyze import reviewed_letters
from swall.gitio import Git, GitError
from swall.groups import group_label, normalize
from swall.handoff import write_handoff
from swall.parser import parse_letter
from swall.scan import ack, scan
from swall.state import Store, read_json, write_json
from swall.webui import Api
from tests.git_fixture import RepositoryFixture
from tests.helpers.backend import confirm_backend
from tests.test_analyze import VALID


NAME = "20261201-1200-消息.md"
LEFT, RIGHT = "acme/chat", "demo/chat"


class GroupMigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name))
        self.config = self.store.data / "config.json"
        self.settings = self.store.data / "settings.json"
        self.repo = dict(name="chat", github="git@github.com:acme/chat.git")
        write_json(self.config, {"repos": [self.repo], "other": True})
        normalize(self.repo)
        self.old = dict(repo="chat", filename=NAME, fingerprint="digest")
        self.new = dict(self.old, repo=LEFT)
        self.store.put(self.old)
        self.old_id = self.store.item_key(self.old)
        self.new_id = self.store.item_key(self.new)
        with self.store.edit() as state:
            state.update(repos={"chat": {"last_sha": "a" * 40}}, farewells={"chat": {"sha": "f" * 40}},
                         activity_at={"chat": 12.5},
                         seen={self.old_id: 12}, shown={self.old_id: 13}, tray_repos=["chat"], tray_letters=[self.old_id],
                         last_ui_launch={"attention": [self.store.key("warning", "chat", "a.md", "b" * 40)]})
        write_json(self.settings, {"remarks": {"alice": "小艾"}, "starred": {"chat": [NAME]}, "language": "en"})

    def test_membership_migration_keeps_notice_identity_and_enrollment_work(self):
        cfg = read_json(self.config)
        cfg["repos"][0]["needs_roster"] = True
        write_json(self.config, cfg)
        with self.store.edit() as state:
            state["member_events"] = {LEFT: [
                dict(id="n1", key=LEFT, label="chat", at=10, text="邀请已接受", kind="accepted", notified=True),
                dict(id="n2", key=LEFT, label="chat", at=20, text="写权限", kind="write_granted", notified=False),
            ]}
        for _ in range(2):
            migration.migrate(self.store, [self.repo], self.config)
        state = read_json(self.store.path)
        self.assertNotIn("needs_roster", read_json(self.config)["repos"][0])
        self.assertEqual(state["roster_retry"], {LEFT: True})
        self.assertNotIn("member_events", state)
        self.assertEqual([(n["id"], n["kind"], n["read"]) for n in state["notices"]],
                         [("n1", "invite_accepted", False), ("n2", "write_granted", False)])
        self.assertEqual(state["notice_tray"], ["n2"])

    def test_legacy_migration_is_atomic_and_idempotent(self):
        cache = changes._directory(self.store, "chat")
        write_json(cache / "diff.json", {"text": "旧缓存"})
        migration.migrate(self.store, [self.repo], self.config)
        config = read_json(self.config)
        self.assertTrue(config["other"])
        self.assertEqual(config["repos"][0], dict(name="chat", key=LEFT, github=LEFT, scope="repo"))
        state = self.store.read()
        self.assertEqual(list(state["repos"]), [LEFT])
        self.assertEqual(state["seen"], {self.new_id: 12})
        self.assertEqual(state["shown"], {self.new_id: 13})
        self.assertEqual(list(state["farewells"]), [LEFT])
        self.assertEqual(state["activity_at"], {LEFT: 12.5})
        self.assertEqual(state["tray_letters"], [self.new_id])
        self.assertEqual(state["tray_repos"], [LEFT])
        self.assertEqual(json.loads(state["last_ui_launch"]["attention"][0])[1], LEFT)
        self.assertEqual(self.store.pending(), [self.new])
        self.assertEqual(read_json(changes._directory(self.store, LEFT) / "diff.json"), {"text": "旧缓存"})
        self.assertEqual(read_json(self.settings), {"remarks": {LEFT: {"alice": "小艾"}},
                                                   "starred": {LEFT: [NAME]}, "language": "en"})
        with patch.object(migration, "write_json", side_effect=AssertionError("重复写入")):
            migration.migrate(self.store, [self.repo], self.config)

    def test_every_per_group_setting_moves_with_its_group_key(self):
        # swall.settings.PER_GROUP: a group's reminder mode is kept by its key like its stars and remarks.
        write_json(self.settings, {"starred": {"chat": [NAME]}, "remarks": {"chat": {"alice": "小艾"}},
                                   "group_reminder_modes": {"chat": "focus"}, "reminder_mode": "dnd"})
        migration.migrate(self.store, [self.repo], self.config)
        self.assertEqual(read_json(self.settings), {"starred": {LEFT: [NAME]}, "remarks": {LEFT: {"alice": "小艾"}},
                                                   "group_reminder_modes": {LEFT: "focus"}, "reminder_mode": "dnd"})

    def test_conflict_and_write_failure_preserve_original_bytes(self):
        files = [self.config, self.settings, self.store.path, *self.store.queue.glob("*.json")]
        originals = {p: p.read_bytes() for p in files}
        other = dict(self.repo, github=RIGHT)
        normalize(other)
        with self.assertRaisesRegex(ValueError, "多个群"):
            migration.migrate(self.store, [self.repo, other])
        self.assertEqual(originals, {p: p.read_bytes() for p in files})

        def fail_settings(path, value):
            if path == self.settings:
                raise PermissionError("无法替换设置")
            write_json(path, value)

        with patch.object(migration, "write_json", side_effect=fail_settings), self.assertRaisesRegex(ValueError, "无法替换"):
            migration.migrate(self.store, [self.repo], self.config)
        self.assertEqual(originals, {p: p.read_bytes() for p in files})
        self.assertIn("GROUP_MIGRATION", verdict.one_shot(self.store.data, health.now()).codes())
        migration.migrate(self.store, [self.repo], self.config)
        self.assertNotIn("GROUP_MIGRATION", verdict.one_shot(self.store.data, health.now()).codes())

    def test_missing_github_preserves_name_and_reports_health_hint(self):
        repo = {"name": "chat"}
        normalize(repo)
        self.assertEqual((repo["key"], group_label(repo), repo["scope"]), ("chat", "chat", "repo"))
        self.assertNotIn("label", repo)
        migration.migrate(self.store, [repo])
        self.assertIn(("MISSING_GITHUB", "chat"), [(f.code, f.repo) for f in
                      verdict.one_shot(self.store.data, health.now()).hints])


class GroupScanTests(RepositoryFixture):
    clone_names = ("writer", "reader")
    author, email = "alice", "alice@example.invalid"

    @staticmethod
    def seed_files(root):
        (root / ".bridge").mkdir()
        (root / ".bridge/contracts.md").write_text(
            "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| alice | PC |\n| bob | PC |\n", encoding="utf-8")

    def setUp(self):
        super().setUp()
        self.store = Store(self.folder / "data")
        self.writers = []
        repos = []
        for i, key in enumerate((LEFT, RIGHT)):
            origin = self.folder / f"origin{i}.git"
            shutil.copytree(self.origin, origin)
            writer, reader = self.clones
            if i:
                for clone in self.clones:
                    shutil.copytree(clone.repo, self.folder / (clone.repo.name + "2"))
                writer, reader = (Git(self.folder / (g.repo.name + "2")) for g in self.clones)
            for clone in (writer, reader):
                clone.run("remote", "set-url", "origin", str(origin))
            self.writers.append(writer)
            repos.append(dict(name="chat", github=key, label="讨论", me="bob", branch="main", path=str(reader.repo)))
        self.config = dict(repos=repos, max_letter_bytes=65536, max_analyses_per_scan=8, analysis_timeout_sec=5,
                           claude_path=sys.executable, gh_path="unused")
        confirm_backend(self.config, self.store.data)
        validate_config(self.config)
        # Give each installation its own instruction files, including across API restarts.
        home = self.folder / "home"
        (home / ".claude").mkdir(parents=True, exist_ok=True)
        self.enterContext(patch.dict(os.environ, HOME=str(home), USERPROFILE=str(home),
                                     CLAUDE_CONFIG_DIR=str(home / ".claude"), CODEX_HOME=str(home / ".codex")))
        self.api = Api(self.config, self.store)

    def publish(self, i, files):
        writer = self.writers[i]
        for path, value in files.items():
            target = writer.repo / path
            target.parent.mkdir(parents=True, exist_ok=True)
            # 固定 Git blob 的字节，Windows 的换行转换会改变信件指纹。
            target.write_bytes(value.encode("utf-8"))
        writer.run("add", "--all")
        writer.run("commit", "-m", "更新")
        writer.run("push", "origin", "main")

    def scan(self, **kwargs):
        kwargs.setdefault("status_analyzer", lambda *_: ({"safe": True, "risk_level": "low"}, None))
        return scan(self.config, self.store, launch=Mock(), gh_runner=lambda _: "", sleep=lambda _: None, **kwargs)

    def test_window_reads_defer_migration_until_first_persistent_write(self):
        repo = self.config["repos"][0]
        config = dict(self.config, repos=[repo])
        config_path = self.folder / "config.json"
        write_json(config_path, dict(config, repos=[{k: v for k, v in repo.items() if k != "key"}]))
        sha = self.writers[0].text("rev-parse", "HEAD")
        write_json(self.store.path, {"repos": {LEFT: {"last_sha": sha}}})
        settings_path = self.store.data / "settings.json"
        write_json(settings_path, {"starred": {"chat": [NAME]}})
        before = {p: p.read_bytes() for p in (config_path, *self.store.data.iterdir())}
        api = Api(config, self.store, config_path=config_path)
        self.assertEqual(api.client_groups()[0]["group"], LEFT)
        self.assertTrue(api.drawer_data()["ok"])
        self.assertEqual(api.chat_data(LEFT)["sha"], sha)
        self.assertTrue(api.open_chat(LEFT)["ok"])
        self.assertEqual({p: p.read_bytes() for p in (config_path, *self.store.data.iterdir())}, before)
        self.assertTrue(api.set_remarks({"alice": "备注"}, LEFT)["ok"])
        self.assertEqual(read_json(config_path)["repos"][0]["key"], LEFT)
        self.assertEqual(read_json(settings_path), {"starred": {LEFT: [NAME]}, "remarks": {LEFT: {"alice": "备注"}}})

    def test_same_name_keys_labels_settings_and_letter_prompts(self):
        for i, key in enumerate((LEFT, RIGHT)):
            self.publish(i, {".bridge/status/bob.md": f"背景 {key}"})
        self.assertEqual(self.scan(), [])  # Check each status blob before analysing the new letters.
        for i, key in enumerate((LEFT, RIGHT)):
            raw = f"---\nfrom: alice\nto: bob\ntype: 提问\n---\n信件 {key}\n## 已读确认\n- [ ] bob\n"
            self.publish(i, {f".bridge/inbox/{NAME}": raw})
        with patch("swall.analyze.run_analysis", return_value=(VALID, None)) as ai:
            self.assertEqual(self.scan(), [])
        self.assertEqual(ai.call_count, 2)
        items = {item["repo"]: item for item in self.store.pending()}
        for call, key, other in zip(ai.call_args_list, (LEFT, RIGHT), (RIGHT, LEFT)):
            prompt = call.args[4].decode()
            self.assertIn("信件 " + key, prompt)
            self.assertIn("背景 " + key, prompt)
            self.assertNotIn(other, prompt)
            note = write_handoff(self.store, items[key], self.api._repos[key]).read_text("utf-8")
            self.assertIn("信件 " + key, note)
            self.assertNotIn(other, note)
            with self.assertRaisesRegex(ValueError, "目标群组"):
                write_handoff(self.store, items[key], self.api._repos[other])
        # The two names alike are told apart by the key (shown_name); the order is the group list's (group_order).
        self.assertEqual(sorted((r["group"], r["label"], r["shown_name"]) for r in self.api.client_groups()),
                         [(LEFT, "讨论", "讨论 · " + LEFT), (RIGHT, "讨论", "讨论 · " + RIGHT)])
        with patch("swall.announcements.is_admin", return_value=True):   # so are the announcement's groups
            self.assertEqual(sorted((r["group"], r["label"]) for r in self.api.admin_groups()["groups"]),
                             [(LEFT, "讨论 · " + LEFT), (RIGHT, "讨论 · " + RIGHT)])
        self.assertTrue(self.api.set_remarks({"alice": "左群"}, LEFT)["ok"])
        self.assertTrue(self.api.star_topic(LEFT, NAME, True)["ok"])
        self.assertTrue(self.api.client_mark_seen(LEFT, NAME)["ok"])
        drawer = self.api.drawer_data()
        self.assertEqual([(s["group"], s["label"]) for s in drawer["starred"]], [(LEFT, "讨论 · " + LEFT)])
        self.assertEqual({(p["group"], p["label"]) for p in drawer["pending"]},
                         {(LEFT, "讨论 · " + LEFT), (RIGHT, "讨论 · " + RIGHT)})
        for key, display, selected in ((LEFT, "左群", True), (RIGHT, "alice", False)):
            chat = self.api.chat_data(key)
            self.assertEqual((chat["group"], chat["label"], chat["shown_name"]), (key, "讨论", "讨论 · " + key))
            row, = chat["messages"]
            self.assertEqual((row["group"], row["display_name"], row["seen"], row["starred"]),
                             (key, display, selected, selected))

    def test_same_status_blob_requires_a_successful_check_in_each_group(self):
        for i in range(2):
            self.publish(i, {".bridge/status/bob.md": "SAME-STATUS"})
        checks = Mock(side_effect=[({"safe": True, "risk_level": "low"}, None), (None, "offline")])
        self.assertEqual(self.scan(status_analyzer=checks), [])
        records = self.store.read()["repos"]
        self.assertTrue(records[LEFT]["checked_status"]["bob.md"]["safe"])
        self.assertTrue(records[RIGHT]["checked_status"]["bob.md"]["error"])
        for i, key in enumerate((LEFT, RIGHT)):
            raw = f"---\nfrom: alice\nto: bob\ntype: 提问\n---\n{key}\n## 已读确认\n- [ ] bob\n"
            self.publish(i, {f".bridge/inbox/{NAME}": raw})
        analyzer = Mock(return_value=(VALID, None))
        self.assertEqual(self.scan(analyzer=analyzer), [])
        self.assertEqual([call.kwargs["context"][0] for call in analyzer.call_args_list], ["SAME-STATUS", ""])

    def test_identical_blobs_share_no_review_history_or_cache(self):
        archived = "20261101-0900-已审.md"
        raw = "---\nfrom: alice\nto: bob\ntype: 提问\n---\n仅左群已审\n## 已读确认\n- [ ] bob\n"
        reply = f"---\nfrom: alice\nto: bob\ntype: 回复\nreply_to: {archived}\n---\n当前问题\n## 已读确认\n- [ ] bob\n"
        digest = parse_letter(archived, raw, {"alice", "bob"}).fingerprint
        for i in range(2):
            self.publish(i, {f".bridge/archive/{archived}": raw, f".bridge/inbox/{NAME}": reply})
        with self.store.edit() as state:
            for key in (LEFT, RIGHT):
                state["handled"][self.store.key(key, archived, digest)] = "marked_read"
            state["shown"][self.store.key(LEFT, archived, digest)] = 1
        shown = self.store.read()["shown"]
        handled = self.store.read()["handled"]
        self.assertEqual(reviewed_letters(handled, LEFT, shown), {(archived, digest)})
        self.assertEqual(reviewed_letters(handled, RIGHT, shown), set())
        with patch("swall.analyze.run_analysis", return_value=(VALID, None)) as ai:
            self.assertEqual(self.scan(), [])
        self.assertEqual(ai.call_count, 2)
        self.assertIn("仅左群已审", ai.call_args_list[0].args[4].decode())
        self.assertNotIn("仅左群已审", ai.call_args_list[1].args[4].decode())
        items = self.store.pending()
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["blob_id"], items[1]["blob_id"])
        self.assertNotEqual(self.store.handoff_path(items[0]), self.store.handoff_path(items[1]))
        body = self.api.client_body(RIGHT, "inbox", NAME)
        self.assertTrue(self.api.client_mark_shown(RIGHT, NAME, body["commit"])["ok"])
        for item in items:
            self.assertEqual(self.store.item_key(item) in self.store.read()["shown"], item["repo"] == RIGHT)
        self.assertTrue(self.api.client_mark_seen(LEFT, NAME)["ok"])
        for group in (LEFT, RIGHT):
            row = next(r for r in self.api.chat_data(group)["messages"] if r["filename"] == NAME)
            self.assertEqual(row["seen"], group == LEFT)
        paths = [history._cache_path(self.store.data, key) for key in (LEFT, RIGHT)]
        self.assertNotEqual(*paths)
        self.assertFalse(any(path.exists() for path in paths))
        history.flush_disk_cache(self.store.data, self.api._history_to_save)
        for group, path in zip((LEFT, RIGHT), paths):
            entries = read_json(path)["entries"]
            entry, = entries.values()
            self.assertEqual({row["group"] for row in entry["rows"]}, {group})

    def test_bridge_scope_excludes_project_changes_from_warnings_diffs_and_ai(self):
        self.config["repos"][0]["scope"] = "bridge"
        self.assertEqual(self.scan(), [])
        for key, marker in ((LEFT, changes.FIRST_BRIDGE), (RIGHT, changes.FIRST_RUN)):
            record = self.store.read()["repos"][key]
            self.assertEqual(record["pending_warnings"], [marker])
            self.assertEqual(self.api.chat_data(key)["warnings"][0]["title"], marker)
            if key == LEFT:
                titles = [changes.first_title(record, lang) for lang in ("zh", "en", "ja")]
                self.assertEqual(len(set(titles)), 3)
                self.assertTrue(all(".bridge/" in title for title in titles))
            ack(self.store, key, record["last_sha"])
        self.publish(0, {"code.py": "OUTSIDE"})
        with patch("swall.changes.run_analysis") as ai:
            self.assertEqual(self.scan(), [])
            self.assertEqual(self.api.chat_data(LEFT)["warnings"], [])
            ai.assert_not_called()
        self.publish(0, {".bridge/rules.md": "LEFT_ONLY", "project.md": "OUTSIDE"})
        self.publish(1, {"project.md": "RIGHT_ONLY"})
        with patch("swall.changes.run_analysis", return_value=({"summary": "改动", "detail": "已读"}, None)) as ai:
            self.assertEqual(self.scan(), [])
        self.assertEqual(ai.call_count, 2)
        left, right = [call.args[4].decode() for call in ai.call_args_list]
        self.assertIn("LEFT_ONLY", left)
        self.assertNotIn("RIGHT_ONLY", left)
        self.assertNotIn("OUTSIDE", left)
        self.assertIn("RIGHT_ONLY", right)
        self.assertNotIn("LEFT_ONLY", right)
        warning, = self.api.chat_data(LEFT)["warnings"]
        self.assertEqual([f["path"] for f in warning["files"]], [".bridge/rules.md"])
        self.assertFalse(self.api.get_change(LEFT, warning["sha"], "project.md")["ok"])

    def test_fetch_and_parser_failures_do_not_skip_next_group(self):
        fetch = Git.fetch
        reader = Path(self.config["repos"][0]["path"])

        def offline(git, *args):
            if git.repo == reader:
                raise GitError("群组离线")
            return fetch(git, *args)

        with patch.object(Git, "fetch", offline):
            failures = self.scan()
        self.assertEqual(failures, [LEFT + "：群组离线"])
        self.assertTrue(self.store.read()["repos"][RIGHT]["checked_sha"])
        self.assertTrue({r["group"]: r for r in self.api.client_groups()}[LEFT]["error"])

        contracts = Git.contracts

        def damaged(git, *args):
            if git.repo == reader:
                raise KeyError("成员数据不完整")
            return contracts(git, *args)

        self.publish(1, {"notes.txt": "继续扫描"})
        with patch.object(Git, "contracts", damaged):
            self.assertEqual(len(self.scan()), 1)
        records = self.store.read()["repos"]
        self.assertIn("成员数据不完整", records[LEFT]["scan_error"])
        self.assertEqual(records[RIGHT]["checked_sha"], self.writers[1].text("rev-parse", "HEAD"))
        self.assertEqual(self.scan(), [])
        self.assertNotIn("scan_error", self.store.read()["repos"][LEFT])

