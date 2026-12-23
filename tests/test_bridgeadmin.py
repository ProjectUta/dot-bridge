"""建桥与邀请的离线预览、确认及回滚测试。"""
import json
import time
import unittest
from contextlib import redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

import main
from swall import bridgeadmin as bridge, bridgetemplate, groupadmin, invites, notices, parser, send
from swall.gitio import Git
from swall.state import read_json, write_json
from swall.webui import Api
from tests.test_groupadmin import GroupAdminFixture, KEY

CONTRACTS = ".bridge/contracts.md"


class TemplateTests(unittest.TestCase):
    def test_collaborator_lookup_only_treats_http_404_as_absent(self):
        endpoint = "repos/fiction/studio/collaborators/nova"
        for code in (404, 403, 500):
            process = Mock(returncode=1, stdout=b"", stderr=f"gh: request failed (HTTP {code})\n".encode())
            with patch("swall.toolrun._run_tree", return_value=process):
                def run(args):
                    return send._gh(args, timeout=20)

                if code == 404:
                    self.assertFalse(invites.collaborator("gh", run, endpoint))
                else:
                    with self.assertRaises(send.GitHubHttpError):
                        invites.collaborator("gh", run, endpoint)

    def test_render_and_example(self):
        files = bridge.render_template("alice", "Linux")
        self.assertEqual(set(files), {".bridge/" + name for name in (
            "PROTOCOL.md", "TEMPLATE.md", "contracts.md", "README.md", "VERSION",
            "archive/.gitkeep", "inbox/.gitkeep", "status/.gitkeep")})
        self.assertTrue(all(data == b"" for path, data in files.items() if path.endswith(".gitkeep")))
        self.assertFalse(any(b"{{" in data for data in files.values()))
        self.assertEqual(parser.roster_table(files[CONTRACTS].decode()), {"alice": ("Linux",)})
        self.assertEqual(files[".bridge/VERSION"].strip(), b"1")
        letter = parser.parse_letter("20000101-1200-示例.md", files[".bridge/TEMPLATE.md"].decode(),
                                     {"sender", "recipient"})
        self.assertIsInstance(letter, parser.Letter)
        self.assertEqual(letter.mention, "是")
        profile = bridgetemplate.render_status("alice", date(2030, 1, 2))
        self.assertNotIn("{{", profile)
        self.assertIn("# alice 的个人档案", profile)
        self.assertIn("## 当前状态（更新于 2030-01-02）", profile)
        for title in ("正在做", "下一步", "卡住", "等待对方", "别碰"):
            self.assertIn("### " + title, profile)
        header = "| 日期 | 和谁 | 项目 | 聊了什么 / 结论 | 状态 | 来源 |"
        self.assertIn(header, files[CONTRACTS].decode())
        self.assertIn(header, profile)

    def test_templates_are_group_independent(self):
        first = bridge.render_template("MistQuill", "CloudOS")
        second = bridge.render_template("FernKite", "ReefOS")
        row = b"| MistQuill | CloudOS |"
        self.assertEqual(first[CONTRACTS].count(row), 1)
        expected = first.copy()
        expected[CONTRACTS] = first[CONTRACTS].replace(row, b"| FernKite | ReefOS |")
        self.assertEqual(second, expected)

        day = date(2042, 4, 3)
        profile = bridgetemplate.render_status("MistQuill", day)
        self.assertEqual(profile.count("MistQuill"), 1)
        self.assertEqual(bridgetemplate.render_status("FernKite", day), profile.replace("MistQuill", "FernKite"))

    def test_insert_preserves_bom_crlf_and_columns(self):
        text = "\ufeff## 成员名单\r\n| 用户名 | 平台 | 说明 |\r\n|---|---|---|\r\n| alice | PC |  |"
        for tail in ("", "\r\n\r\n## 其他\r\n原文"):
            self.assertEqual(parser.invite_row((text + tail).encode(), "bob").decode(),
                             text + "\r\n| bob | 待填 |  |" + tail)

    def test_send_rejects_escape(self):
        for path in ("AGENTS.md", "project.txt", ".bridge/../outside", ".bridge/a\\..\\b"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "路径"):
                send._verify(None, None, None, {path: (None, None, None)})


class BridgeAdminTests(GroupAdminFixture):
    @staticmethod
    def seed_files(root):
        (root / "project.txt").write_bytes(b"project")

    def setUp(self):
        super().setUp()
        github = self.gh.side_effect
        self.admin = True
        self.owner_type = "Organization"
        self.collaborator = False
        self.put_error = None
        self.puts = []

        def gh(argv, *, timeout, tools=None):
            if argv[1:] == ["api", "user", "--jq", ".login"]:
                return b"alice"
            if argv[1:] in (["api", "users/bob"], ["api", "users/Bob"]):
                return '{"login":"bob"}'
            endpoint = f"repos/{KEY}/collaborators/bob"
            if argv[1] == "api" and argv[2].casefold() == endpoint.casefold():
                if self.collaborator:
                    return b""
                raise send.GitHubHttpError(404)
            if argv[1:4] == ["api", "-X", "PUT"]:
                self.assertEqual(argv[4].casefold(), endpoint.casefold())
                self.assertEqual(argv[5:], [] if self.owner_type == "User" else ["-f", "permission=pull"])
                self.puts.append(argv[4])
                if self.put_error:
                    raise self.put_error
                return b'{"id":17}'
            if argv[1:3] == ["api", "repos/" + KEY]:
                return json.dumps(dict(full_name=KEY, owner=dict(type=self.owner_type), permissions=dict(push=self.push, admin=self.admin)))
            return github(argv, timeout=timeout, tools=tools)

        self.gh.side_effect = gh
        original = Git.run
        self.reject_push = False

        def transport(git, *args, **kw):
            if args[0] == "push" and self.reject_push:
                return Mock(returncode=1)
            if args[0] == "push" and git.repo != self.writer.repo:
                candidate, ref = args[-1].split(":")
                base = git.pin(ref.removeprefix("refs/heads/"))
                self.assertIn(f"--force-with-lease={ref}:{base}", args)
                self.assertEqual(git.text("rev-parse", candidate + "^"), base)
            if args[:3] == ("config", "protocol.allow", "never"):
                original(git, "config", "user.name", "alice")
                original(git, "config", "user.email", "alice@example.invalid")
            return original(git, *args, **kw)

        local = patch.object(Git, "run", transport)
        local.start()
        self.addCleanup(local.stop)

    def create(self, **kw):
        return bridge.create_bridge(self.config, self.store, KEY, **kw)

    def invite(self, login="bob", **kw):
        return bridge.invite(self.config, self.store, KEY, login, **kw)

    def created(self, **kw):
        preview = self.create(**kw)
        return preview, self.create(preview_hash=preview["preview_hash"])["sha"]

    def reviewed_tip(self, sha):
        """为单个事务测试准备已审快照，扫描与告警确认由群管理测试覆盖。"""
        repo, = read_json(self.config)["repos"]
        Git(repo["path"]).fetch(repo["branch"])
        with self.store.edit() as state:
            state["repos"][KEY].update(last_sha=sha, checked_sha=sha, approved_sha=sha)

    def assert_no_group(self):
        self.assertEqual(self.config.read_bytes(), self.before)
        self.assertFalse(groupadmin.clone_path(self.store, KEY).parent.exists())
        self.assertNotIn(KEY, self.store.read()["repos"])

    def test_a_bridge_just_created_is_on_top_of_the_group_list(self):
        # A group created here is new: register_clone dates it (activity_at), as its first scan does not (its checked
        # commit is the one created), so the group list has it in the active band, not in the quiet fold.
        before = time.time()
        self.created()
        seen = self.store.read()["activity_at"][KEY]
        self.assertTrue(before <= seen <= time.time())
        bands = lambda: [(g["group"], g["band"]) for g in Api(read_json(self.config), self.store).client_groups()]
        self.assertEqual(bands(), [(KEY, "active")])
        self.scan(Mock(side_effect=AssertionError("建桥不需分析")))
        self.assertEqual(bands(), [(KEY, "active")])
        self.assertEqual(self.store.read()["activity_at"], {KEY: seen})   # nothing new since: when it was made
        # Control: without that time the same group, checked and with nothing to read, is quiet.
        with self.store.edit() as state:
            del state["activity_at"]
        self.assertEqual(bands(), [(KEY, "quiet")])

    def test_hash_mismatch_and_changed_content(self):
        preview = self.create(platform="Linux")
        with self.assertRaisesRegex(ValueError, "哈希"):
            self.create(preview_hash="0" * 64)
        with self.assertRaisesRegex(ValueError, "哈希"):
            self.create(preview_hash=preview["preview_hash"], platform="其他平台")
        self.assert_no_group()

    def test_remote_bridge_created_then_removed(self):
        preview = self.create()
        (self.writer.repo / ".bridge").mkdir()
        for value in (b"other", None):
            self.publish(".bridge/PROTOCOL.md", value)
            with self.assertRaisesRegex(ValueError, "add-group"):
                self.create(preview_hash=preview["preview_hash"])
        self.assert_no_group()

    def test_create_rejects_a_name_a_checkout_takes_for_the_bridge(self):
        from tests.test_bridgeroot import commit_files
        remote, start = Git(self.origin), self.tip
        for name in (".brıdge", ".bri\u200cdge", ".BRIDGE"):
            with self.subTest(name=ascii(name)):
                remote.run("update-ref", "refs/heads/main", start)
                commit_files(remote, {f"{name}/PROTOCOL.md": b"other"}, self.folder)
                with self.assertRaisesRegex(ValueError, "add-group"):
                    self.create()
        # Positive control: a name that is only close to it.
        remote.run("update-ref", "refs/heads/main", start)
        commit_files(remote, {".bridges/PROTOCOL.md": b"other"}, self.folder)
        self.assertTrue(self.create()["preview_hash"])

    def test_send_limits_create_exception(self):
        git = Git(self.origin)
        changes = {p: (b"000000", b"100644", data) for p, data in bridge.render_template("alice", "Linux").items()}
        changes["AGENTS.md"] = (b"000000", b"100644", b"unexpected")
        with self.assertRaisesRegex(ValueError, "只能追加"):
            send._verify(git, self.tip, None, changes, create_bridge=True)
        changes["AGENTS.md"] = send.agents_append(git, self.tip)
        changes[".bridge/extra"] = (b"000000", b"100644", b"extra")
        with self.assertRaisesRegex(ValueError, "文件集合"):
            send._verify(git, self.tip, None, changes, create_bridge=True)
        (self.writer.repo / ".bridge").mkdir()
        self.publish(".bridge/partial", b"other")
        with self.assertRaisesRegex(ValueError, "add-group"):
            self.create()

    def test_permission_rechecked(self):
        preview = self.create()
        self.push = False
        with self.assertRaisesRegex(ValueError, "推送权限"):
            self.create(preview_hash=preview["preview_hash"])
        self.assert_no_group()

    def test_exact_files_and_reviewed_baseline(self):
        preview, sha = self.created()
        git = Git(groupadmin.clone_path(self.store, KEY))
        self.assertEqual(set(git.diff_modes(sha + "^", sha)), set(preview["files"]))
        self.assertNotIn("AGENTS.md", preview["files"])
        for name, content in preview["files"].items():
            self.assertEqual(git.blob(sha, name), content.encode())
        self.assertEqual(git.text("rev-parse", "HEAD"), sha)
        self.scan(Mock(side_effect=AssertionError("建桥不需分析")))
        record = self.store.read()["repos"][KEY]
        self.assertEqual(record["approved_sha"], sha)
        self.assertEqual(record["pending_warnings"], [])

    def test_agents_line_and_latest_parent(self):
        self.publish("AGENTS.md", b"original")
        preview = self.create(agents_line=True)
        parent = self.publish("project.txt", b"new")
        sha = self.create(preview_hash=preview["preview_hash"])["sha"]
        git = Git(self.origin)
        self.assertEqual(git.text("rev-parse", sha + "^"), parent)
        self.assertEqual(set(git.diff_modes(parent, sha)), set(preview["files"]))
        self.assertEqual(git.blob(sha, "AGENTS.md"),
                         "original\n本仓库的 AI 群聊见 .bridge/PROTOCOL.md，按其中规则办。\n".encode())

    def test_push_failure_leaves_no_group(self):
        preview = self.create()
        self.reject_push = True
        with self.assertRaisesRegex(RuntimeError, "推送失败"):
            self.create(preview_hash=preview["preview_hash"])
        self.assert_no_group()

    def test_local_publish_failure_preserves_remote(self):
        preview = self.create(workdir=self.work.repo)

        def fail_config(path, value):
            if path == self.config:
                raise OSError("配置写入失败")
            write_json(path, value)

        with patch.object(groupadmin, "write_json", side_effect=fail_config), self.assertRaisesRegex(RuntimeError, "add-group"):
            self.create(preview_hash=preview["preview_hash"])
        self.assert_no_group()
        self.assertFalse(self.settings.exists())
        self.assertTrue(Git(self.origin).entries("main", ".bridge"))

    def test_custom_branch(self):
        self.writer.run("push", "origin", "HEAD:refs/heads/bridge")
        _, sha = self.created(branch="bridge")
        git = Git(self.origin)
        self.assertEqual(git.text("rev-parse", "main"), self.tip)
        self.assertEqual(git.text("rev-parse", "bridge"), sha)
        self.assertEqual(read_json(self.config)["repos"][0]["branch"], "bridge")

    def test_first_letter_creates_previewed_profile(self):
        self.created()
        self.writer.run("pull", "--ff-only")
        raw = self.writer.contracts("HEAD")
        roster = parser.invite_row(raw, "bob").replace("| bob | 待填 |".encode(), b"| bob | Linux |")
        reviewed = self.publish(CONTRACTS, roster)
        cfg = read_json(self.config)
        repo, = cfg["repos"]
        git = Git(repo["path"])
        self.reviewed_tip(reviewed)
        self.assertEqual(set(git.tree(reviewed, ".bridge/status")), {".gitkeep"})
        args = (cfg, repo, self.store, ["bob"], "提问", "进度", "何时验收？", False)
        preview = send.compose_preview(*args)
        target = ".bridge/status/alice.md"
        self.assertEqual(preview["status_path"], target)
        self.assertIn(preview["status_line"], preview["status_new_text"])
        self.assertNotIn("{{", preview["status_new_text"])
        with self.assertRaises(send.PreviewExpired):
            send.deliver_compose(*args, preview["filename"], preview["sha256"], expected_status_sha256="0" * 64)
        send.deliver_compose(*args, preview["filename"], preview["sha256"], expected_status_sha256=preview["status_sha256"])
        tip = git.pin("main")
        self.assertEqual(git.diff_modes(reviewed, tip), {
            target: (b"000000", b"100644"), ".bridge/inbox/" + preview["filename"]: (b"000000", b"100644")})
        self.assertEqual(git.blob(tip, target), preview["status_new_text"].encode())

    def test_invite_sends_pull_only_and_records_pending(self):
        _, tip = self.created()
        api = Api(read_json(self.config), self.store, config_path=self.config)
        preview = api.client_invite_preview(KEY, "Bob")
        self.assertEqual(preview["files"], {})
        self.assertIn("只读", preview["github_invite_note"])
        self.assertFalse(api.client_invite_confirm(KEY, "Bob", preview["preview_hash"], False)["ok"])
        self.assertEqual(self.puts, [])
        self.reject_push = True
        self.assertTrue(api.client_invite_confirm(KEY, "Bob", preview["preview_hash"])["ok"])
        self.assertEqual(len(self.puts), 1)
        self.assertEqual(Git(self.origin).text("rev-parse", "main"), tip)
        record = self.store.read()["pending_invites"][KEY]["bob"]
        self.assertEqual((record["login"], record["stage"]), ("Bob", "invited"))
        self.assertGreater(record["invited_at"], 0)

    def test_personal_invitation_hash_and_permissions(self):
        _, tip = self.created()
        org = self.invite()
        self.owner_type = "User"
        with self.assertRaisesRegex(ValueError, "重新预览"):
            self.invite(preview_hash=org["preview_hash"])
        self.assertEqual(self.puts, [])
        preview = self.invite()
        self.assertEqual(preview["owner_type"], "User")
        self.assertIn("个人仓库在 GitHub 上只能给写权限，对方接受后直接能写", preview["github_invite_note"])
        self.invite(preview_hash=preview["preview_hash"])
        self.assertEqual(len(self.puts), 1)
        self.assertEqual(self.store.read()["pending_invites"][KEY]["bob"]["stage"], "accepted_write")
        self.assertEqual(Git(self.origin).text("rev-parse", "main"), tip)

    def test_invite_rechecks_admin_collaborator_and_roster(self):
        self.created()
        preview = self.invite()
        self.admin = False
        with self.assertRaisesRegex(ValueError, "你没有这个仓库的管理员权限，请让仓库管理员邀请"):
            self.invite(preview_hash=preview["preview_hash"])
        self.admin = self.collaborator = True
        with self.assertRaisesRegex(ValueError, "他已经能访问这个仓库"):
            self.invite()
        self.assertEqual(self.puts, [])

    def test_invite_distinguishes_active_and_departed_member(self):
        self.created()
        self.writer.run("pull", "--ff-only")
        roster = parser.invite_row(self.writer.contracts("HEAD"), "bob", platform="Linux")
        self.reviewed_tip(self.publish(CONTRACTS, roster))
        with self.assertRaisesRegex(ValueError, "已经在群里"):
            self.invite("Bob")
        from swall.farewell import mark_departed
        self.reviewed_tip(self.publish(CONTRACTS, mark_departed(roster, "bob", "2026-12-01")))
        preview = self.invite("Bob")
        self.assertTrue(preview["ok"])
        self.assertEqual(preview["files"], {})
        self.assertFalse(self.puts)

    def test_lost_invitation_response_reconciles_outstanding_invite(self):
        _, tip = self.created()
        self.put_error = RuntimeError("请求超时")
        with self.assertRaisesRegex(RuntimeError, "请求超时"):
            self.invite(preview_hash=self.invite()["preview_hash"])
        pending = self.store.read()["pending_invites"][KEY]
        self.assertTrue(pending["bob"]["unconfirmed"])
        repo, = read_json(self.config)["repos"]
        runner = Mock(return_value='[[{"invitee":{"login":"Bob"}}]]')
        invites._inviter(read_json(self.config), repo, self.store, pending, runner, [])
        row = self.store.read()["pending_invites"][KEY]["bob"]
        self.assertNotIn("unconfirmed", row)
        self.assertEqual(row["stage"], "invited")
        self.assertEqual(len(self.puts), 1)
        self.assertEqual(Git(self.origin).text("rev-parse", "main"), tip)

    def test_announcement_requires_admin_and_recovers_lost_response(self):
        from swall.announcements import announce
        self.created()
        file = self.folder / "notice.txt"
        body = "请查看 <会议>。"
        file.write_text(body, encoding="utf-8-sig")
        self.admin = False
        with self.assertRaisesRegex(ValueError, "只有仓库管理员能发通知"):
            announce(self.config, self.store, KEY, body)
        self.admin = True
        output = StringIO()
        args = ["announce", KEY, "--file", str(file)]
        with redirect_stdout(output):
            self.assertEqual(main.main(args, config=read_json(self.config), store=self.store), 0)
        preview_hash = output.getvalue().splitlines()[-1].split()[-1]
        posted = []
        def runner(argv):
            if argv[-1].startswith("body="):
                posted.append(dict(id=15, user=dict(login="alice"), body=argv[-1][5:],
                                   created_at="2026-12-01T12:00:00Z"))
                raise OSError("响应丢失")
            if argv[-2:] == ["--paginate", "--slurp"]:
                return json.dumps([posted])
            return self.gh(argv, timeout=20)
        params = dict(preview_hash=preview_hash, gh_runner=runner)
        with self.assertRaises(OSError):
            announce(self.config, self.store, KEY, body, **params)
        with redirect_stdout(output):
            self.assertEqual(main.main(args + ["--confirm", preview_hash], config=read_json(self.config),
                                       store=self.store, gh_runner=runner), 0)
        announce(self.config, self.store, KEY, body, **params)
        comment, = posted
        self.assertEqual(comment["body"], f"sage-notice v1\n{KEY}\n\n请查看 <会议>。")
        row, = self.store.read()["notices"]
        self.assertEqual((row["kind"], row["sender"], row["text"], row["read"]),
                         ("announcement", "alice", "请查看 <会议>。", True))

    def test_failed_enrollment_retries_using_latest_remote(self):
        self.created()
        self.writer.run("pull", "--ff-only")
        original = self.writer.contracts("HEAD").replace(b"| alice |", b"| sky |")
        start = self.publish(CONTRACTS, original)
        self.reviewed_tip(start)
        cfg = read_json(self.config)
        repo, = cfg["repos"]
        with self.store.edit() as state:
            state["roster_retry"] = {KEY: True}
        self.reject_push = True
        with self.assertRaises(RuntimeError):
            invites.follow_up(self.config, cfg, repo, self.store, None, now=100)
        self.assertTrue(self.store.read()["roster_retry"][KEY])
        self.assertEqual(Git(self.origin).text("rev-parse", "main"), start)
        self.reject_push = False
        with patch.object(bridge.host, "system", return_value="Linux"):
            invites.follow_up(self.config, cfg, repo, self.store, None, now=1900)
        self.assertFalse(self.store.read()["roster_retry"])
        git = Git(self.origin)
        self.assertEqual(set(git.diff_modes(start, "main")), {CONTRACTS})
        self.assertEqual(git.contracts("main"), parser.invite_row(original, "alice", platform="Linux"))

    def test_already_departed_leave_only_cleans_local_group(self):
        self.created()
        self.writer.run("pull", "--ff-only")
        from swall.farewell import mark_departed
        tip = self.publish(CONTRACTS, mark_departed(self.writer.contracts("HEAD"), "alice", "2026-11-30"))
        with self.store.edit() as state:
            notices.add(self.store, state, dict(key=KEY, label="chat"), "invite_accepted", "Nova 已接受邀请")
            state["pending_invites"] = {KEY: {"nova": dict(login="Nova", stage="invited", invited_at=10)}}
        preview = groupadmin.leave_group(self.config, self.store, KEY)
        self.assertTrue(preview["local_only"])
        result = groupadmin.leave_group(self.config, self.store, KEY, preview_hash=preview["preview_hash"])
        self.assertTrue(result["local_only"])
        self.assertEqual(Git(self.origin).text("rev-parse", "main"), tip)
        self.assertFalse(groupadmin.clone_path(self.store, KEY).parent.exists())
        self.assertFalse(self.store.read()["notices"])
        for field in ("pending_invites", "repos"):
            self.assertNotIn(KEY, self.store.read().get(field, {}))

    def test_join_roster_restores_departed_row_only(self):
        self.created()
        self.writer.run("pull", "--ff-only")
        raw = self.writer.contracts("HEAD")
        from swall.farewell import mark_departed
        updated = mark_departed(raw, "alice", "2026-12-01")
        start = self.publish(CONTRACTS, updated)
        self.reviewed_tip(start)
        cfg = read_json(self.config)
        repo, = cfg["repos"]
        with self.store.edit() as state:
            state["roster_retry"] = {KEY: True}
        with patch.object(bridge.host, "system", return_value="Linux"):
            invites.follow_up(self.config, cfg, repo, self.store, None, now=100)
        remote = Git(self.origin)
        self.assertEqual(set(remote.diff_modes(start, "main")), {CONTRACTS})
        self.assertEqual(remote.contracts("main"), parser.invite_row(updated, "alice", platform="Linux"))

    def test_join_roster_waits_for_reviewed_contracts(self):
        self.created()
        self.writer.run("pull", "--ff-only")
        reviewed = self.writer.contracts("HEAD").replace(b"| alice |", b"| sky |")
        self.reviewed_tip(self.publish(CONTRACTS, reviewed))
        unreviewed = parser.invite_row(reviewed, "mallory", platform="Linux")
        start = self.publish(CONTRACTS, unreviewed)   # 别人又改了名单，本机还没审
        cfg = read_json(self.config)
        repo, = cfg["repos"]
        with self.store.edit() as state:
            state["roster_retry"] = {KEY: True}
        with patch.object(bridge.host, "system", return_value="Linux"):
            invites.follow_up(self.config, cfg, repo, self.store, None, now=100)
        remote = Git(self.origin)
        self.assertEqual(remote.text("rev-parse", "main"), start)
        self.assertTrue(self.store.read()["roster_retry"].get(KEY))
        self.reviewed_tip(start)
        with patch.object(bridge.host, "system", return_value="Linux"):
            invites.follow_up(self.config, cfg, repo, self.store, None, now=100 + 2 * 86400)
        self.assertEqual(set(remote.diff_modes(start, "main")), {CONTRACTS})
        self.assertEqual(remote.contracts("main"), parser.invite_row(unreviewed, "alice", platform="Linux",
                                                                     allow_existing=True))
        self.assertFalse(self.store.read().get("roster_retry", {}).get(KEY))

    def test_leave_notifies_marks_and_takes_back_what_it_wrote_into_the_workdir(self):
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        self.created(workdir=self.work.repo)
        self.writer.run("pull", "--ff-only")
        raw = parser.invite_row(self.writer.contracts("HEAD"), "bob", platform="Linux")
        self.reviewed_tip(self.publish(CONTRACTS, raw))
        entry, = read_json(self.config)["repos"]
        self.assertEqual(read_json(self.settings)["env"]["BRIDGE_ME"], "alice")
        personal = self.work.repo / "personal.txt"
        personal.write_bytes(b"keep")
        with patch.dict("os.environ", BRIDGE_ME="alice"):
            preview = groupadmin.leave_group(self.config, self.store, KEY)
            self.assertFalse(preview["local_only"])
            result = groupadmin.leave_group(self.config, self.store, KEY, preview_hash=preview["preview_hash"],
                                           gh_runner=self.leave_runner)
        self.assertTrue(result["ok"])
        remote = Git(self.origin)
        self.assertIn("alice", parser.parse_departed(remote.contracts("main").decode()))
        self.assertEqual(set(remote.diff_modes("main^", "main")), {CONTRACTS})
        # As unlinking: the hook and BRIDGE_ME this installation wrote go (here all the settings held, so the file
        # goes), the folder and what else is in it stay, and nothing is left recorded.
        self.assertFalse(self.settings.exists())
        self.assertEqual(personal.read_bytes(), b"keep")
        self.assertFalse((self.config.parent / "data/hook_folders.json").exists())
        self.assertFalse(Path(entry["path"]).parent.exists())
        self.assertFalse(read_json(self.config)["repos"])

    def leave_runner(self, argv):
        if argv[-1].startswith("body="):
            return b"{}"
        return self.gh(argv, timeout=20)

    def test_invite_changed_remote_or_readonly(self):
        self.created()
        preview = self.invite()
        self.writer.run("pull", "--ff-only")
        self.publish(CONTRACTS, Git(self.origin).contracts("main") + b"\n")
        with self.assertRaisesRegex(ValueError, "名单已变化"):
            self.invite(preview_hash=preview["preview_hash"])
        self.admin = False
        with self.assertRaisesRegex(ValueError, "管理员权限"):
            self.invite()
        self.admin = True
        cfg = read_json(self.config)
        cfg["repos"][0]["readonly"] = True
        write_json(self.config, cfg)
        with self.assertRaisesRegex(ValueError, "只读"):
            self.invite()

    def test_invite_rejects_invalid_user_and_new_version(self):
        self.created()
        with self.assertRaisesRegex(ValueError, "用户名"):
            self.invite("bob/extra")
        with patch.object(send, "_gh", side_effect=[b'{"full_name":"acme/chat","owner":{"type":"Organization"},"permissions":{"push":true,"admin":true}}',
                                                   RuntimeError("找不到用户")]):
            with self.assertRaisesRegex(ValueError, "无法验证 GitHub 用户"):
                self.invite()
        preview = self.invite()
        self.writer.run("pull", "--ff-only")
        self.publish(".bridge/VERSION", b"9")
        with self.assertRaisesRegex(ValueError, "只读"):
            self.invite(preview_hash=preview["preview_hash"])

    def test_workdir_hook_and_existing_agent_edits(self):
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        preview = self.create(agents_line=True, workdir=self.work.repo)
        self.publish("AGENTS.md", b"new text\n")
        with self.assertRaisesRegex(ValueError, "哈希"):
            self.create(preview_hash=preview["preview_hash"])
        self.assertFalse(self.settings.exists())
        self.created(workdir=self.work.repo)
        entry, = read_json(self.config)["repos"]
        self.assertEqual(Path(entry["workdir"]), self.work.repo)
        self.assertEqual(read_json(self.settings)["env"]["BRIDGE_ME"], "alice")
        self.assertEqual(self.work.text("rev-parse", "HEAD"), self.tip)

    def test_cli_preview_window_confirm(self):
        out = StringIO()
        with patch.object(main, "ROOT", self.config.parent), redirect_stdout(out):
            self.assertEqual(main.main(["create-bridge", KEY, "--platform", "Linux", "--agents-line"]), 0)
        self.assertIn("AGENTS.md", out.getvalue())
        digest = out.getvalue().split()[-1]
        api = Api(read_json(self.config), self.store, config_path=self.config)
        self.assertFalse(api.client_create_bridge_confirm(KEY, digest, 1)["ok"])
        result = api.client_create_bridge_confirm(KEY, digest)
        self.assertTrue(result["ok"], result)
        self.assertIn(KEY, api._repos)
