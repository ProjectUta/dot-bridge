import contextlib
from datetime import datetime, timedelta
import io
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.git_fixture import RepositoryFixture
import main
from swall.farewell import farewell, mark_departed
from swall.gitio import Git, GitError
from swall.parser import Letter, parse_departed, parse_letter, parse_roster
from swall.send import ARCHIVE, INBOX
from swall.send import _digest
from swall.state import FileLock, LockBusy, Store


ROSTER = ("# 约定\r\n\r\n## 成员名单（2026-12-04）\r\n| GitHub 用户名 | 平台 |\r\n| --- | --- |\r\n"
          "| Alice | Mac |\r\n| Me | Windows |\r\n| Bob | Mac |\r\n| Gone | 已退出（2026-12-01） |\r\n"
          "| Newbie | 待填 |\r\n\r\n"
          "- 加人：在表里加一行。\r\n\r\n## 其他\r\n| Me | 不是名单 |\r\n")
STAMP = datetime(2026, 12, 7, 9, 5)


def letter(sender, to, ticks, body="正文"):
    head = f"---\nfrom: {sender}\nto: {', '.join(to)}\nmention: 是\ntype: 交接\nreply_to: \n---\n"
    rows = "".join(f"- [{'x' if ticks.get(n) else ' '}] {n}\n" for n in to)
    return (head + body + "\n\n## 已读确认\n" + rows).encode()


LETTERS = {
    "20261201-1000-都读完只差我.md": letter("Alice", ["Me", "Bob"], {"Bob": True}),
    "20261201-1100-还有人没读.md": letter("Alice", ["Me", "Bob"], {}),
    "20261201-1200-我发的.md": letter("Me", ["Alice"], {}),
    "20261201-1300-与我无关.md": letter("Bob", ["Alice"], {}),
    "20261201-1400-我已读.md": letter("Bob", ["Me", "Alice"], {"Me": True}),
    "20261201-1500-格式错误.md": b"---\nfrom: Alice\nto: Me\nbad: 1\n---\nMe\n\n## \xe5\xb7\xb2\xe8\xaf\xbb\xe7\xa1\xae\xe8\xae\xa4\n- [ ] Me\n",
}


class FarewellTests(RepositoryFixture):
    clone_names = ("me", "bob")
    author, email = "Fixture", "fixture@example.invalid"

    @staticmethod
    def seed_files(root):
        (root / INBOX).mkdir(parents=True)
        (root / ARCHIVE).mkdir(parents=True)
        (root / ARCHIVE / ".gitkeep").write_bytes(b"")
        (root / ".bridge" / "contracts.md").write_bytes(ROSTER.encode())
        for name, data in LETTERS.items():
            (root / INBOX / name).write_bytes(data)

    def setUp(self):
        super().setUp()
        self.repo = {"name": "chat", "path": str(self.folder / "me"), "me": "Me",
                     "branch": "main", "github": "demo/group"}
        self.config = {"repos": [self.repo], "max_letter_bytes": 65536, "gh_path": "GH_STAND_IN"}
        self.store = Store(self.folder / "data")
        self.git, self.other = self.clones
        self.calls = []
        # 本人的 Claude 会话里通常设着 BRIDGE_ME；测试里的成员名是 Me，不能让它参与核对。
        environ = patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("BRIDGE_ME", None)

    def run_farewell(self, kind, **kwargs):
        return farewell(self.config, self.repo, self.store, kind, gh_runner=self.calls.append,
                        now=STAMP, **kwargs)

    def remote(self):
        self.git.fetch("main")
        return self.git.pin("main")

    def test_leave_marks_roster_ticks_receipts_archives_and_notifies(self):
        before = self.remote()
        out = self.run_farewell("leave", note="谢谢大家")
        sha = self.remote()
        self.assertIn("已推送", out)
        self.assertEqual(self.git.text("show", "-s", "--format=%P", sha), before)
        self.assertEqual(self.git.text("show", "-s", "--format=%s", sha), "Me 退出群聊")
        # 名单：只改本人那一格，其余字节不动；“其他”一节里的同名表格不受影响。
        contracts = self.git.blob(sha, ".bridge/contracts.md")
        self.assertEqual(contracts, ROSTER.replace("| Me | Windows |", "| Me | 已退出（2026-12-07） |").encode())
        self.assertEqual(parse_departed(contracts.decode()), {"Me", "Gone"})
        inbox, archive = self.git.tree(sha, INBOX), self.git.tree(sha, ARCHIVE)
        # 全员已读的一封归档；还有人没读的只勾本人；无关的、已读的、格式错误的原样不动。
        self.assertNotIn("20261201-1000-都读完只差我.md", inbox)
        self.assertEqual(self.git.blob(sha, f"{ARCHIVE}/20261201-1000-都读完只差我.md"),
                         LETTERS["20261201-1000-都读完只差我.md"].replace(b"- [ ] Me", b"- [x] Me"))
        self.assertEqual(self.git.blob(sha, f"{INBOX}/20261201-1100-还有人没读.md"),
                         LETTERS["20261201-1100-还有人没读.md"].replace(b"- [ ] Me", b"- [x] Me"))
        for name in ("20261201-1200-我发的.md", "20261201-1300-与我无关.md", "20261201-1400-我已读.md",
                     "20261201-1500-格式错误.md"):
            self.assertEqual(self.git.blob(sha, f"{INBOX}/{name}"), LETTERS[name])
        # 通知信：发给在群里的其余成员（不含已退出的 Gone、还没入群的 Newbie），格式合格，列出被统一标已读和无法勾选的信。
        name = "20261207-0905-Me退出群聊.md"
        text = self.git.blob(sha, f"{INBOX}/{name}").decode()
        parsed = parse_letter(name, text, parse_roster(contracts.decode()))
        self.assertIsInstance(parsed, Letter)
        self.assertEqual((parsed.sender, list(parsed.to), parsed.mention, parsed.type),
                         ("Me", ["Alice", "Bob"], "是", "交接"))
        self.assertEqual(parsed.receipts, {"Alice": False, "Bob": False})
        for expected in ("20261201-1000-都读完只差我.md", "20261201-1100-还有人没读.md",
                         "20261201-1500-格式错误.md", "并未阅读和处理", "谢谢大家"):
            self.assertIn(expected, parsed.body)
        self.assertNotIn("20261201-1400-我已读.md", parsed.body)
        # 推送后 @ 其余成员一次，并记下已通知。
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][:3], ["GH_STAND_IN", "api", f"repos/demo/group/commits/{sha}/comments"])
        self.assertEqual(self.calls[0][-1], f"body=@Alice @Bob 有新信，请在 Dot Bridge 查看。提交 {sha}")
        self.assertEqual(self.store.read()["farewells"]["demo/group"],
                         {"kind": "leave", "sha": sha, "letter": name, "to": ["Alice", "Bob"],
                          "at": "2026-12-07T09:05:00"})
        # 重跑（例如卸载中途失败）不重复发信，也不重复 @。
        self.assertIn("已通知过", self.run_farewell("leave"))
        self.assertEqual(self.remote(), sha)
        self.assertEqual(len(self.calls), 1)

    def test_dry_run_shows_counts_without_letter_content(self):
        before = self.remote()
        out = self.run_farewell("leave", dry_run=True)
        self.assertEqual(self.remote(), before)
        self.assertEqual(self.calls, [])
        self.assertNotIn("farewells", self.store.read())
        for expected in (before, "勾选本人回执 2 封，其中归档 1 封", "将通知 2 位收件人", "具体内容请在审核窗口查看"):
            self.assertIn(expected, out)
        for detail in (*LETTERS, "## 已读确认", "Alice", "Bob"):
            self.assertNotIn(detail, out)

    def test_concurrent_run_is_refused(self):
        self.store.data.mkdir(parents=True, exist_ok=True)
        before = self.remote()
        with FileLock(self.store.data / ("farewell-" + _digest(b"demo/group") + ".lock"), stale_after=None):
            with self.assertRaises(LockBusy):
                self.run_farewell("stay")
        self.assertEqual(self.remote(), before)
        self.assertEqual(list(self.store.data.glob("farewell-*.lock")), [])

    def test_stay_only_sends_a_notice(self):
        before = self.remote()
        self.run_farewell("stay")
        sha = self.remote()
        changed = self.git.text("diff", "--name-only", before, sha).splitlines()
        self.assertEqual(changed, [f"{INBOX}/20261207-0905-Me卸载了安全墙.md"])
        text = self.git.blob(sha, f"{INBOX}/20261207-0905-Me卸载了安全墙.md").decode()
        parsed = parse_letter("20261207-0905-Me卸载了安全墙.md", text, parse_roster(ROSTER))
        self.assertEqual(list(parsed.to), ["Alice", "Bob"])
        self.assertIn("仍在群里", parsed.body)
        # 一天内重跑（卸载中途失败）不重发；保留 data/ 重装后很久再卸载，要重新通知。
        self.assertIn("已通知过", self.run_farewell("stay"))
        self.assertEqual(self.remote(), sha)
        later = farewell(self.config, self.repo, self.store, "stay", gh_runner=self.calls.append,
                         now=STAMP + timedelta(days=30))
        self.assertIn("已推送", later)
        self.assertIn(f"{INBOX}/20270106-0905-Me卸载了安全墙.md",
                      self.git.text("diff", "--name-only", sha, self.remote()).splitlines())

    def bob_sends(self, name, data):
        self.other.run("pull", "--ff-only", "origin", "main")
        (self.other.repo / INBOX / name).write_bytes(data)
        self.other.run("add", "--all")
        self.other.run("commit", "-m", "Bob sends")
        self.other.run("push", "origin", "main")

    def forget_local_record(self):
        # 推送成功了，本地记录和 @ 还没写上，进程就断了。
        with self.store.edit() as state:
            state.pop("farewells", None)
            state["mentions"] = {}

    def test_lost_record_after_push_is_recovered_from_the_remote(self):
        for kind, name in (("stay", "20261207-0905-Me卸载了安全墙.md"), ("leave", "20261207-0905-Me退出群聊.md")):
            with self.subTest(kind=kind):
                if kind == "leave":
                    self.repo["me"] = "Bob"  # 换一个人，免得撞上 Me 刚发的 stay 通知
                    name = name.replace("Me", "Bob")
                self.run_farewell(kind)
                sha = self.remote()
                self.forget_local_record()
                calls = len(self.calls)
                out = self.run_farewell(kind)
                self.assertIn("已通知过", out)
                self.assertEqual(self.remote(), sha)  # 没有第二封信
                record = self.store.read()["farewells"]["demo/group"]
                self.assertEqual((record["kind"], record["sha"], record["letter"]), (kind, sha, name))
                self.assertEqual(len(self.calls), calls + 1)  # 欠下的 @ 补上一次
                self.assertIn("已通知过", self.run_farewell(kind))
                self.assertEqual(len(self.calls), calls + 1)

    def test_old_notice_outside_the_window_is_not_taken_for_this_one(self):
        self.run_farewell("stay")
        sha = self.remote()
        self.forget_local_record()
        out = farewell(self.config, self.repo, self.store, "stay", gh_runner=self.calls.append,
                       now=STAMP + timedelta(days=2))
        self.assertIn("已推送", out)
        self.assertNotEqual(self.remote(), sha)

    def test_leave_rerun_ticks_letters_that_arrived_after_leaving(self):
        self.run_farewell("leave")
        first = self.remote()
        # 旧版安全墙还按旧名单发信，Me 又收到一封。
        self.bob_sends("20261207-0950-旧版发的.md", letter("Bob", ["Me", "Alice"], {}))
        later = STAMP + timedelta(hours=1)
        dry = farewell(self.config, self.repo, self.store, "leave", gh_runner=self.calls.append, now=later,
                       dry_run=True)
        self.assertIn("勾选本人回执 1 封", dry)
        self.assertNotIn("旧版发的", dry)
        self.assertNotIn("修改 .bridge/contracts.md", dry)
        out = farewell(self.config, self.repo, self.store, "leave", gh_runner=self.calls.append, now=later)
        sha = self.remote()
        self.assertIn("已通知过", out)
        self.assertEqual(self.git.text("show", "-s", "--format=%s", sha), "Me 退出后补勾 1 封")
        self.assertEqual(self.git.blob(sha, ".bridge/contracts.md"), self.git.blob(first, ".bridge/contracts.md"))
        self.assertEqual(self.git.blob(sha, f"{INBOX}/20261207-0950-旧版发的.md"),
                         letter("Bob", ["Me", "Alice"], {"Me": True}))
        name = "20261207-1005-Me退出群聊.md"
        parsed = parse_letter(name, self.git.blob(sha, f"{INBOX}/{name}").decode(),
                              parse_roster(self.git.blob(sha, ".bridge/contracts.md").decode()))
        self.assertIsInstance(parsed, Letter)
        self.assertEqual(list(parsed.to), ["Alice", "Bob"])
        for expected in ("已经退出群聊", "这次没有改名单", "20261207-0950-旧版发的.md", "并未阅读和处理"):
            self.assertIn(expected, parsed.body)
        self.assertNotIn("20261201-1100-还有人没读.md", parsed.body)
        self.assertEqual(self.store.read()["farewells"]["demo/group"]["sha"], sha)
        # 再重跑：没有新的未读，不再提交。
        self.assertIn("已通知过", farewell(self.config, self.repo, self.store, "leave",
                                         gh_runner=self.calls.append, now=later))
        self.assertEqual(self.remote(), sha)

    def test_leave_rerun_offline_lets_the_uninstall_continue(self):
        self.run_farewell("leave")
        sha = self.remote()
        with patch.object(Git, "fetch", side_effect=GitError("network down")):
            out = self.run_farewell("leave")
            with self.assertRaises(GitError):
                self.run_farewell("stay")  # 没有记录的通知联网失败照常报错
        self.assertIn("已通知过", out)
        self.assertIn("联网失败", out)
        self.assertEqual(self.remote(), sha)

    def test_identity_must_match_bridge_me(self):
        before = self.remote()
        with self.assertRaisesRegex(ValueError, "身份不一致：config.json 的 me 是 Me，环境变量 BRIDGE_ME 是 Bob"):
            self.run_farewell("leave", environ={"BRIDGE_ME": "Bob"})
        settings = Path(self.repo["path"]) / ".claude" / "settings.local.json"
        settings.parent.mkdir(exist_ok=True)
        settings.write_text('{"env": {"BRIDGE_ME": "Alice"}}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "settings.local.json 的 BRIDGE_ME 是 Alice"):
            self.run_farewell("stay", environ={})
        settings.write_text('{"env": {"BRIDGE_ME": "me"}}', encoding="utf-8")  # GitHub 用户名不分大小写
        self.assertIn("干跑", self.run_farewell("stay", dry_run=True, environ={"BRIDGE_ME": "ME"}))
        settings.write_text("not json", encoding="utf-8")  # 读不出就只核环境变量
        self.assertIn("干跑", self.run_farewell("stay", dry_run=True, environ={}))
        self.assertEqual(self.remote(), before)
        self.assertEqual(self.calls, [])

    def test_departed_member_cannot_stay_and_leave_again_is_a_no_op(self):
        self.repo["me"] = "Gone"
        with self.assertRaisesRegex(ValueError, "已是“已退出”"):
            self.run_farewell("stay")
        before = self.remote()
        self.assertIn("不再通知", self.run_farewell("leave"))
        self.assertEqual(self.remote(), before)

    def test_racing_push_is_rebased_on_the_new_tip(self):
        def bob_reads():
            path = self.other.repo / INBOX / "20261201-1000-都读完只差我.md"
            self.other.run("pull", "--ff-only", "origin", "main")
            path.write_bytes(path.read_bytes() + b"\n")
            self.other.run("commit", "-am", "Bob edits")
            self.other.run("push", "origin", "main")

        run, attempts = Git.run, []

        def race(git, *args, **kwargs):
            if git.repo == self.git.repo and args[0] == "push":
                attempts.append(args)
                if len(attempts) == 1:
                    bob_reads()
            return run(git, *args, **kwargs)

        with patch.object(Git, "run", race):
            self.run_farewell("leave")
        self.assertEqual(len(attempts), 2)
        sha = self.remote()
        self.assertEqual(self.git.text("show", "-s", "--format=%an", f"{sha}^"), "Fixture")
        self.assertEqual(self.git.text("show", "-s", "--format=%s", f"{sha}^"), "Bob edits")

    def test_last_member_leaves_without_a_letter(self):
        roster = ROSTER.replace("| Alice | Mac |\r\n", "").replace("| Bob | Mac |\r\n", "")
        (self.other.repo / ".bridge" / "contracts.md").write_bytes(roster.encode())
        for name in LETTERS:
            (self.other.repo / INBOX / name).unlink()
        self.other.run("add", "--all")
        self.other.run("commit", "-m", "alone")
        self.other.run("push", "origin", "main")
        out = self.run_farewell("leave", dry_run=True)
        self.assertIn("不发通知信", out)
        self.run_farewell("leave")
        sha = self.remote()
        self.assertEqual(parse_departed(self.git.blob(sha, ".bridge/contracts.md").decode()), {"Me", "Gone"})
        self.assertEqual(self.git.tree(sha, INBOX), {})
        self.assertEqual(self.calls, [])

    def test_command_line_reports_per_repo_failures(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = main.main(["farewell", "--stay", "--dry-run"], config=self.config, store=self.store,
                             gh_runner=self.calls.append)
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("干跑", out.getvalue())
        self.repo["me"] = "Nobody"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            code = main.main(["farewell", "--leave"], config=self.config, store=self.store)
        self.assertEqual(code, 1)
        self.assertIn("不在成员名单里", err.getvalue())


class MarkDepartedTests(unittest.TestCase):
    def test_only_the_platform_cell_changes(self):
        raw = ROSTER.encode()
        self.assertEqual(mark_departed(raw, "Bob", "2026-12-07"),
                         raw.replace(b"| Bob | Mac |", "| Bob | 已退出（2026-12-07） |".encode()))

    def test_rejects_missing_or_ambiguous_rows(self):
        with self.assertRaisesRegex(ValueError, "唯一"):
            mark_departed(ROSTER.encode(), "Nobody", "2026-12-07")
        with self.assertRaisesRegex(ValueError, "重复"):
            mark_departed(ROSTER.replace("| Alice | Mac |", "| Me | Mac |").encode(), "Me", "2026-12-07")


if __name__ == "__main__":
    unittest.main()
