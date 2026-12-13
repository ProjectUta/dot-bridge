"""用本地裸仓库和分页 GitHub 替身验证跨扫描的邀请状态。"""
import json
from unittest.mock import Mock, patch

from swall import bridgeadmin, invites, notices, send
from swall.state import read_json
from swall.webui import Api
from tests.test_groupadmin import GroupAdminFixture, KEY


class FollowupTests(GroupAdminFixture):
    def setUp(self):
        super().setUp()
        self.add()
        self.cfg = read_json(self.config)
        self.repo, = self.cfg["repos"]
        self.open_invites = []
        self.collaborators = set()
        self.comments = []
        self.posted = []
        self.grants = []

    def pending(self, login="Nova", stage="invited", at=100):
        with self.store.edit() as state:
            group = state.setdefault("pending_invites", {}).setdefault(KEY, {})
            group[login.casefold()] = dict(login=login, invited_at=at, stage=stage)

    def github(self, argv):
        if argv[1:] == ["api", "repos/" + KEY]:
            return json.dumps(dict(full_name=KEY, permissions=dict(push=True)))
        if argv[-2:] == ["--paginate", "--slurp"]:
            if argv[2].endswith("/invitations"):
                return json.dumps([[], [dict(invitee=dict(login=n)) for n in self.open_invites]])
            self.assertEqual(argv[2], f"repos/{KEY}/comments")
            return json.dumps([[], self.comments])
        if argv[2:4] == ["-X", "PUT"]:
            self.assertEqual(argv[-2:], ["-f", "permission=push"])
            self.grants.append(argv[4])
        elif argv[-1].startswith("body="):
            self.posted.append(argv[-1][5:])
        elif argv[2].rsplit("/", 1)[-1] not in self.collaborators:
            raise send.GitHubHttpError(404)
        return b""

    def poll(self, now, runner=None):
        invites.follow_up(self.config, self.cfg, self.repo, self.store, runner or self.github, now=now)

    def test_preview_matches_welcome_for_both_owner_types(self):
        self.assertEqual(invites.INSTALL_URL, "https://github.com/ProjectUta/dot-bridge")
        with self.store.edit() as state:
            state["repos"].setdefault(KEY, {})["approved_sha"] = self.tip

        def github(argv):
            if argv[2] == "repos/" + KEY:
                return json.dumps(dict(full_name=KEY, permissions=dict(push=True, admin=True),
                                       owner=dict(type=owner)))
            if argv[2] == "users/" + login:
                return json.dumps(dict(login=login))
            if argv[2:4] == ["-X", "PUT"]:
                return b""
            return self.github(argv)

        for owner, login, now in (("Organization", "Nova", 100), ("User", "Sky", 1900)):
            with self.subTest(owner=owner), patch.object(invites, "INSTALL_URL", "https://example.invalid/dotbridge"):
                args = self.config, self.store, KEY, login
                preview = bridgeadmin.invite(*args, gh_runner=github)
                comment = preview["github_invite_comment"]
                self.assertTrue(comment.startswith(f"@{login} 你已加入群聊仓库 {KEY}。请安装 Dot Bridge："))
                zh, en = comment.split("\n\n")
                for section in (zh, en):
                    latest = invites.INSTALL_URL + "/releases/latest"
                    self.assertIn(f"]({latest})", section)
                    self.assertIn(f"[INSTALL-WITH-AI.md]({latest}/download/INSTALL-WITH-AI.md)", section)
                    self.assertIn("Dot Bridge → 添加群组", section)
                    self.assertIn(f"https://github.com/{KEY}", section)
                self.assertIn("Windows 安装程序", zh)
                self.assertIn("AI 助手", zh)
                self.assertIn("Windows installer", en)
                self.assertIn("AI assistant", en)
                self.assertEqual("自动获得写权限" in comment, owner == "Organization")
                bridgeadmin.invite(*args, preview_hash=preview["preview_hash"], gh_runner=github)
                self.collaborators.add(login)
                self.poll(now)
                self.assertEqual(self.posted.pop(), comment)

    def test_wait_accept_and_promote_only_current_matching_author(self):
        self.pending()
        self.open_invites = ["NOVA"]
        self.poll(100)
        self.assertEqual(self.store.read()["pending_invites"][KEY]["nova"]["stage"], "invited")
        self.open_invites = []
        self.collaborators.add("Nova")
        self.poll(1899, Mock(side_effect=AssertionError("30 分钟内重复查询")))
        self.poll(1900)
        self.assertEqual(self.store.read()["pending_invites"][KEY]["nova"]["stage"], "accepted")
        self.assertEqual(len(self.posted), 1)
        self.assertIn(invites.INSTALL_URL, self.posted[0])
        self.assertIn("@Nova", self.posted[0])
        body = f"sage-join-request v1\n{KEY}\n我已安装 Dot Bridge，请求写权限"
        for login, text in (("other", body), ("Nova", " " + body), ("Nova", body.replace(KEY, KEY.lower())),
                            ("Nova", body.replace("v1", "v10")), ("Nova", body.replace(KEY, KEY + " "))):
            self.comments.append(dict(user=dict(login=login), body=text, created_at="1970-01-02T00:00:00Z"))
        self.comments.append(dict(user=dict(login="Nova"), body=body, created_at="1970-01-01T00:00:01Z"))
        self.poll(3700)
        self.assertFalse(self.grants)
        self.comments.append(dict(user=dict(login="nOvA"), body=body, created_at="1970-01-01T00:21:40Z"))
        self.poll(5500)
        self.poll(7300)
        self.assertEqual(self.grants, [f"repos/{KEY}/collaborators/Nova"])
        self.assertEqual(len(self.posted), 1)
        self.assertFalse(self.store.read()["pending_invites"])
        self.assertEqual(notices.pop_notice(self.store), "Nova 已接受邀请")
        self.assertEqual(notices.pop_notice(self.store), "Nova 已加入群 chat")
        self.assertIsNone(notices.pop_notice(self.store))

    def test_join_request_header_aliases_are_exact(self):
        for header in ("dotbridge-join-request v1", "dot-bridge-join-request v1"):
            row = dict(user=dict(login="Nova"), body=f"{header}\r\n{KEY}\r\nrequest",
                       created_at="1970-01-01T00:00:01Z")
            self.assertEqual(invites._requested_accounts([row], KEY, {"nova"}), {"nova": 1})
            row["body"] = " " + row["body"]
            self.assertFalse(invites._requested_accounts([row], KEY, {"nova"}))

    def test_removed_after_accepting_is_not_promoted(self):
        self.pending(stage="accepted")
        body = f"sage-join-request v1\n{KEY}\n我已安装 Dot Bridge，请求写权限"
        self.comments.append(dict(user=dict(login="Nova"), body=body, created_at="1970-01-01T00:21:40Z"))
        self.poll(1900)  # 管理员已把 Nova 移出仓库：协作者查询返回 404
        self.assertFalse(self.grants)
        self.assertFalse(self.store.read()["pending_invites"])
        self.assertEqual(notices.pop_notice(self.store), "Nova 已不能访问仓库，不再升为写权限")
        self.assertIsNone(notices.pop_notice(self.store))

    def test_announcement_filter_permissions_age_and_id(self):
        from datetime import datetime, timezone
        from swall import backends
        backends.update_settings(self.store.data, dict(ai_backend="claude", ai_config_backend=None))
        start = datetime(2026, 12, 10, tzinfo=timezone.utc).timestamp()
        header = f"sage-notice v1\n{KEY}\n\n"
        def comment(i, body, login="Skye", age=0):
            created = datetime.fromtimestamp(start - age, timezone.utc).isoformat()
            return dict(id=i, user=dict(login=login), body=body, created_at=created)
        self.comments = [comment(1, header + "<b>纯文本</b>"), comment(2, header + "假公告", "Echo"),
                         comment(3, " " + header + "x"), comment(4, header + "旧", age=notices.LIFETIME + 1),
                         comment(5, header.replace(KEY, KEY.lower()) + "x"), comment(6, header[:-1] + "x")]
        checked = []
        def runner(argv):
            if argv[2].endswith("/permission"):
                name = argv[2].split("/")[-2]
                checked.append(name)
                return json.dumps(dict(permission="admin" if name == "Skye" else "write"))
            if argv[1:] == ["api", "user", "--jq", ".login"]:
                return b"Bob"
            return self.github(argv)
        with patch("swall.backends.analyze", return_value=dict(risk="低", summary="会议通知", suspicious=[])) as backend:
            self.poll(start, runner)
            self.poll(start + 86400, runner)
        backend.assert_called_once()
        self.assertEqual(backend.call_args.args[0], self.cfg)
        self.assertEqual(checked, ["Skye", "Echo"])
        row, = self.store.read()["notices"]
        self.assertEqual((row["risk"], row["warn"]), ("低", False))
        self.assertEqual((row["sender"], row["kind"], row["text"], row["read"]),
                         ("Skye", "announcement", "<b>纯文本</b>", False))

    def test_daily_poll_catches_up_and_retries_failure(self):
        from datetime import datetime
        start = datetime(2026, 1, 1, 23, 55).timestamp()
        self.poll(start)
        self.poll(start + 60, Mock(side_effect=AssertionError("同日重复查询")))
        stale = self.store.read()["query_dates"][KEY]
        resume = start + 2 * 86400
        with self.assertRaises(ValueError):
            self.poll(resume, Mock(side_effect=OSError("离线")))
        self.assertEqual(self.store.read()["query_dates"][KEY], stale)
        # 失败后不每分钟重试，隔 INTERVAL 才再查。
        self.poll(resume + 15, Mock(side_effect=AssertionError("失败后立即重试")))
        self.assertEqual(self.store.read()["query_dates"][KEY], stale)
        self.poll(resume + invites.INTERVAL)
        self.assertEqual(self.store.read()["query_dates"][KEY], invites.query_slot(resume + invites.INTERVAL))

    def test_poll_twice_daily_at_midnight_and_noon(self):
        from datetime import datetime
        morning = datetime(2026, 1, 2, 11, 0).timestamp()
        # 旧版只记日期：升级后当天的时段晚于它，照常补查。
        with self.store.edit() as state:
            state.setdefault("query_dates", {})[KEY] = "2026-01-02"
        self.poll(morning)
        self.assertEqual(self.store.read()["query_dates"][KEY], "2026-01-02T00")
        self.poll(morning + 3500, Mock(side_effect=AssertionError("上午重复查询")))
        noon = datetime(2026, 1, 2, 12, 1).timestamp()
        self.poll(noon)
        self.assertEqual(self.store.read()["query_dates"][KEY], "2026-01-02T12")
        self.poll(datetime(2026, 1, 2, 23, 59).timestamp(), Mock(side_effect=AssertionError("下午重复查询")))
        self.poll(datetime(2026, 1, 3, 0, 1).timestamp())
        self.assertEqual(self.store.read()["query_dates"][KEY], "2026-01-03T00")

    def test_personal_invite_finishes_at_welcome(self):
        self.pending(stage="accepted_write")
        self.open_invites = ["nova"]
        self.poll(100)
        self.assertFalse(self.posted)
        self.open_invites.clear()
        self.collaborators.add("Nova")
        self.poll(1900)
        self.poll(3700, Mock(side_effect=AssertionError("个人仓库不等待加入请求")))
        self.assertFalse(self.grants or self.store.read()["pending_invites"])
        body, = self.posted
        self.assertIn("@Nova", body)
        self.assertIn(invites.INSTALL_URL, body)
        self.assertNotIn("自动获得写权限", body)
        self.assertEqual(notices.pop_notice(self.store), "Nova 已接受邀请")
        self.assertIsNone(notices.pop_notice(self.store))

    def test_welcome_response_lost_recovers_without_reposting(self):
        self.pending()
        self.collaborators.add("Nova")

        def uncertain(argv):
            if argv[1:] == ["api", "user", "--jq", ".login"]:
                return b"team-admin"
            if "/commits/" in argv[2] and argv[-2:] == ["--paginate", "--slurp"]:
                return json.dumps([[dict(user=dict(login="Team-Admin"), body=self.posted[0])]])
            result = self.github(argv)
            if argv[-1].startswith("body="):
                raise OSError("评论响应丢失")
            return result
        with self.assertRaises(OSError):
            self.poll(100, uncertain)
        self.assertIn("请安装 Dot Bridge", self.posted[0])
        self.posted[0] = self.posted[0].replace("请安装 Dot Bridge", "请安装 Sage")
        self.poll(1900, uncertain)
        self.assertEqual(len(self.posted), 1)
        self.assertEqual(self.store.read()["pending_invites"][KEY]["nova"]["stage"], "accepted")
        self.assertEqual(notices.pop_notice(self.store), "Nova 已接受邀请")
        self.assertIsNone(notices.pop_notice(self.store))

    def test_retry_recognizes_previous_dot_bridge_and_sage_welcomes(self):
        self.pending("Nova")
        self.pending("Sky", stage="accepted_write")
        self.collaborators.update(("Nova", "Sky"))
        with self.store.edit() as state:
            for item in state["pending_invites"][KEY].values():
                item["comment_sha"] = self.tip

        def retry(argv):
            if argv[1:] == ["api", "user", "--jq", ".login"]:
                return b"team-admin"
            if "/commits/" in argv[2] and argv[-2:] == ["--paginate", "--slurp"]:
                rows = []
                for login, name in (("Nova", "Dot Bridge"), ("Sky", "Sage")):
                    body = (f"@{login} 你已加入群聊仓库 {KEY}。请安装 {name}：{invites.INSTALL_URL}\n"
                            '装好后在侧边栏“＋ 添加群组”粘贴本仓库链接加入。')
                    if login == "Nova":
                        body += "加入后会自动获得写权限。"
                    rows.append(dict(user=dict(login="team-admin"), body=body))
                return json.dumps([rows])
            return self.github(argv)

        self.poll(100, retry)
        self.assertFalse(self.posted)
        pending = self.store.read()["pending_invites"][KEY]
        self.assertEqual(pending["nova"]["stage"], "accepted")
        self.assertNotIn("sky", pending)

    def test_declined_and_expired(self):
        self.pending("Sky")
        self.pending("Nova", stage="accepted", at=100 - invites.LIFETIME)
        self.poll(100)
        self.assertFalse(self.store.read()["pending_invites"])
        self.assertFalse(self.posted or self.grants)
        self.assertEqual({notices.pop_notice(self.store), notices.pop_notice(self.store)},
                         {"Sky 没有接受邀请", "Nova 的邀请已过期"})
        self.assertIsNone(notices.pop_notice(self.store))


class JoinRequestTests(GroupAdminFixture):
    def test_readonly_posts_once_then_observes_write(self):
        self.push = False
        self.login = "Nova"
        self.assertFalse(self.add(me="Nova", dry_run=True)["awaiting_write"])
        self.assertFalse(self.add(me="Nova")["awaiting_write"])
        self.assertFalse(self.store.read().get("join_requests"))
        self.assertFalse(any(c.args[0][-1].startswith("body=") for c in self.gh.call_args_list))
        self.add(me="Nova")
        cfg = read_json(self.config)
        repo, = cfg["repos"]
        api = Api(cfg, self.store, config_path=self.config)
        preview = api.client_write_request(KEY)["preview"]
        self.assertEqual(preview["login"], "Nova")
        self.assertFalse(api.client_write_request(KEY, dict(preview, body="changed"), True)["ok"])
        self.assertTrue(api.client_write_request(KEY, preview, True)["sent"])
        self.assertTrue(api.client_groups()[0]["awaiting_write"])
        with self.store.edit() as state:   # 首次加入的整份 .bridge 已由用户审过；未审时不自动登记
            state["repos"].setdefault(invites.group_key(repo), {}).update(approved_sha=self.tip, last_sha=self.tip, pending_warnings=[])
        request = self.store.read()["join_requests"][KEY]
        now = request["requested_at"]
        invites.follow_up(self.config, cfg, repo, self.store, None, now=now)
        self.push = True
        invites.follow_up(self.config, cfg, repo, self.store, None, now=now + 600)
        invites.follow_up(self.config, cfg, repo, self.store, None, now=now + 1800)
        posted = [call.args[0][-1] for call in self.gh.call_args_list if call.args[0][-1].startswith("body=")]
        self.assertEqual(posted, [f"body=sage-join-request v1\n{KEY}\n我已安装 Dot Bridge，请求写权限"])
        self.assertFalse(self.store.read()["join_requests"])
        row = Api(read_json(self.config), self.store, config_path=self.config).client_groups()[0]
        self.assertFalse(row["awaiting_write"] or row.get("readonly"))
        self.assertEqual(notices.pop_notice(self.store), "你已获得 chat 的写权限")
        self.assertEqual(notices.pop_notice(self.store), "你已正式加入群 chat")
        self.assertIsNone(notices.pop_notice(self.store))

    def test_failed_request_never_retries_in_background(self):
        self.push = False
        self.add()
        cfg = read_json(self.config)
        repo, = cfg["repos"]
        api = Api(cfg, self.store, config_path=self.config)
        preview = api.client_write_request(KEY)["preview"]
        with patch.object(invites, "_comment", side_effect=RuntimeError("delivery failed")) as post:
            self.assertFalse(api.client_write_request(KEY, preview, True)["ok"])
            self.assertEqual(post.call_count, 1)
            invites.follow_up(self.config, cfg, repo, self.store, None)
            self.assertEqual(post.call_count, 1)

    def test_request_poll_stops_after_thirty_days(self):
        self.push = False
        self.add()
        cfg = read_json(self.config)
        repo, = cfg["repos"]
        preview = invites.request_access(cfg, repo, self.store)["preview"]
        invites.request_access(cfg, repo, self.store, preview, True)
        start = self.store.read()["join_requests"][KEY]["requested_at"]
        invites.follow_up(self.config, cfg, repo, self.store, None,
                          now=start + invites.LIFETIME)
        self.assertFalse(self.store.read()["join_requests"])
