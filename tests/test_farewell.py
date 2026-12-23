import contextlib
from datetime import datetime, timedelta
import io
import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from tests.git_fixture import RepositoryFixture
import main
from swall.farewell import farewell, mark_departed
from swall.gitio import Git, GitError
from swall.parser import Letter, parse_departed, parse_letter, parse_roster
from swall.send import _digest
from swall.state import FileLock, LockBusy, Store


INBOX, ARCHIVE = ".bridge/inbox", ".bridge/archive"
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
        os.environ.pop("DOTBRIDGE_LANG", None)   # main.py farewell then prints Chinese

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
        self.assertEqual(out, f"[demo/group] 已推送 {sha[:12]}：Me 退出群聊\n已向收件人发送 @")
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

    def test_dry_run_names_each_letter_it_ticks_without_their_content(self):
        before = self.remote()
        out = self.run_farewell("leave", dry_run=True)
        self.assertEqual(self.remote(), before)
        self.assertEqual(self.calls, [])
        self.assertNotIn("farewells", self.store.read())
        for expected in (before, "勾选本人回执 2 封，其中归档 1 封", "将通知 2 位收件人", "具体内容请在审核窗口查看",
                         "  - 勾选并归档：20261201-1000-都读完只差我.md", "  - 勾选：20261201-1100-还有人没读.md",
                         "--keep"):
            self.assertIn(expected, out)
        for detail in ("## 已读确认", "Alice", "Bob", "20261201-1200-我发的.md", "20261201-1400-我已读.md"):
            self.assertNotIn(detail, out)

    def test_a_letter_left_out_of_the_preview_stays_unread(self):
        keep = "20261201-1000-都读完只差我.md"
        dry = farewell(self.config, self.repo, self.store, "leave", gh_runner=self.calls.append, now=STAMP,
                       dry_run=True, keep=[keep])
        self.assertIn("  - 不勾（--keep）：" + keep, dry)
        self.assertIn("勾选本人回执 1 封，其中归档 0 封", dry)
        farewell(self.config, self.repo, self.store, "leave", gh_runner=self.calls.append, now=STAMP, keep=[keep])
        sha = self.remote()
        self.assertIn(b"- [ ] Me", self.git.blob(sha, f"{INBOX}/{keep}"))   # left unread, and not archived
        self.assertIn(b"- [x] Me", self.git.blob(sha, f"{INBOX}/20261201-1100-还有人没读.md"))

    def test_a_keep_that_matches_no_letter_to_tick_is_refused_before_anything_is_pushed(self):
        # Mistyped (the case of .md), or a letter that would not be ticked anyway: the letter meant would go.
        before = self.remote()
        for keep in (["20261201-1000-都读完只差我.MD"], ["20261201-1000-都读完只差我.md", "20261201-1400-我已读.md"]):
            for dry_run in (True, False):
                with self.subTest(keep=keep, dry_run=dry_run), self.assertRaises(ValueError) as caught:
                    farewell(self.config, self.repo, self.store, "leave", gh_runner=self.calls.append, now=STAMP,
                             dry_run=dry_run, keep=keep)
                self.assertEqual(str(caught.exception), "--keep 没对上要勾选的信：" + keep[-1])
        self.assertEqual((self.remote(), self.calls), (before, []))
        code, out, err = self.farewell_cli("en", "--leave", "--dry-run", "--keep", "x.md")
        self.assertEqual((code, out, err), (1, "", "[demo/group] Notice failed: --keep matches no letter that would "
                                                   "be marked as read: x.md"))
        # File names are per group: with several groups, --keep needs --repo.
        self.config["repos"].append(dict(self.repo, name="other", github="demo/other"))
        code, out, err = self.farewell_cli("en", "--leave", "--dry-run", "--keep", "20261201-1000-都读完只差我.md")
        self.assertEqual((code, out, err), (1, "", "Safety wall: --keep needs --repo: file names are per group."))
        self.assertEqual(self.remote(), before)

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
        self.assertIn("  - 勾选：20261207-0950-旧版发的.md", dry)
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

    def farewell_cli(self, lang, *argv):
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, {"DOTBRIDGE_LANG": lang}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = main.main(["farewell", *argv], config=self.config, store=self.store, gh_runner=self.calls.append)
        return code, out.getvalue().strip(), err.getvalue().strip()

    def test_console_lines_follow_the_uninstall_language_and_the_letter_does_not(self):
        # The uninstall scripts pass their language in DOTBRIDGE_LANG; the letter stays Chinese.
        from swall import i18n
        cjk = re.compile("[぀-ヿ㐀-鿿＀-￯]")
        base = self.remote()
        lines = {lang: self.farewell_cli(lang, "--leave", "--dry-run") for lang in ("zh", "en", "ja", "fr")}
        self.assertEqual(lines["zh"], (0, "\n".join([
            f"[demo/group] 干跑，以 {base} 为基准将提交：", "修改成员名单中的本人退出状态",
            "勾选本人回执 2 封，其中归档 1 封", "  - 勾选并归档：20261201-1000-都读完只差我.md",
            "  - 勾选：20261201-1100-还有人没读.md",
            "直接运行 main.py farewell 时，加 --keep <文件名> 可以剔除其中某封（可写多次）；卸载时不能剔除。",
            "无法勾选（格式错误或过大）1 封", "将通知 2 位收件人", "具体内容请在审核窗口查看。"]), ""))
        self.assertEqual(lines["fr"], lines["zh"])   # not a language of the scripts: Chinese, as run by hand
        self.assertEqual(lines["en"], (0, "\n".join([
            f"[demo/group] Dry run. Based on {base}, this would be committed:", "Mark yourself as left in the member list",
            "Mark your read receipts in 2 letters (archived: 1)",
            "  - Mark as read and archive: 20261201-1000-都读完只差我.md", "  - Mark as read: 20261201-1100-还有人没读.md",
            "Running main.py farewell yourself, add --keep <file name> to leave a letter out (as many times as "
            "needed); uninstalling cannot leave any out.",
            "Cannot mark (malformed or too large): 1 letter",
            "Notify 2 recipients", "See the details in the review window."]), ""))
        self.assertIn("自分の既読欄にチェック：2 通（うちアーカイブ 1 通）", lines["ja"][1])
        self.assertEqual(self.remote(), base)
        code, out, err = self.farewell_cli("ja", "--leave")
        sha = self.remote()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"[demo/group] {sha[:12]} をプッシュしました：Me がグループチャットを退出\n"
                              + i18n.diagnostic("已向收件人发送 @", "ja"))
        self.assertEqual(self.git.text("show", "-s", "--format=%s", sha), "Me 退出群聊")
        name = self.store.read()["farewells"]["demo/group"]["letter"]   # the command line runs at the real time
        self.assertTrue(name.endswith("-Me退出群聊.md"), name)
        letter_text = self.git.blob(sha, f"{INBOX}/{name}").decode()
        self.assertIn("并未阅读和处理", letter_text)   # the letter is the same in every language
        self.assertEqual(self.calls[0][-1], f"body=@Alice @Bob 有新信，请在 Dot Bridge 查看。提交 {sha}")
        self.assertEqual(self.farewell_cli("en", "--leave"),
                         (0, f"[demo/group] Already notified ({sha[:12]}); no second letter is sent", ""))
        with patch.object(Git, "fetch", side_effect=GitError("network down")):
            code, out, _ = self.farewell_cli("en", "--leave")
        self.assertEqual(out, f"[demo/group] Already notified ({sha[:12]}); no second letter is sent; could not "
                              "connect, so letters that arrived after you left were not checked (network down)")
        self.repo["me"] = "Nobody"
        for lang, wanted in (("zh", "[demo/group] 通知失败：Nobody 不在成员名单里"),
                             ("en", "[demo/group] Notice failed: Nobody is not on the member list."),
                             ("ja", "[demo/group] 通知できませんでした：Nobody はメンバーリストにいません。")):
            self.assertEqual(self.farewell_cli(lang, "--leave", "--repo", "demo/group")[::2], (1, wanted))
        self.assertEqual(self.farewell_cli("en", "--leave", "--dry-run", "--repo", "demo/group")[::2],
                         (1, "[demo/group] Notice failed: The dry run did not finish. "
                             "See the details in the review window."))
        for lang in ("en", "ja"):
            for text in (self.farewell_cli(lang, "--stay")[2], *[i18n.diagnostic(m, lang) for m in (
                    "附言最多 2000 字符", "附言不能以 --- 开头，也不能包含单独一行的已读确认标题", "Me 已是“已退出”，不能再以成员身份通知",
                    "通知信格式自检失败：to 中的每个名字都必须在成员名单内", "通知信超过信件大小上限", "远端已变化，请重新预览退出群聊",
                    "推送失败（远端一直在变或网络不通），什么都没有删除，请稍后重试", "已发过 @，跳过重复提醒", "没有在群的提醒对象")]):
                with self.subTest(lang=lang, text=text):
                    self.assertNotIn("名单", text)
                    if lang == "en":
                        self.assertIsNone(cjk.search(text.replace("“", "").replace("”", "")), text)

    # What farewell printed before it had languages.
    CONSOLE = {
        "grp_bye_owed": "[{group}] 已通知过（{sha}），不重复发信",
        "grp_bye_owed_mention": "[{group}] 已通知过（{sha}）；@ 仍未发出：{detail}",
        "grp_bye_offline": "；联网失败，没能检查退出后新到的信（{detail}）",
        "grp_bye_dry_notified": "[{group}] 干跑：已通知过（{sha}），具体内容请在审核窗口查看。",
        "grp_bye_dry_found": "[{group}] 干跑：远端已有本人的通知（{sha}），具体内容请在审核窗口查看。",
        "grp_bye_dry_nothing_new": "[{group}] 干跑：已通知过（{sha}），也没有新的未读。具体内容请在审核窗口查看。",
        "grp_bye_departed": "[{group}] {me} 已是“已退出”，也没有未读，不再通知",
        "grp_bye_pushed_leave": "[{group}] 已推送 {sha}：{me} 退出群聊",
        "grp_bye_pushed_stay": "[{group}] 已推送 {sha}：{me} 卸载了安全墙",
        "grp_bye_pushed_ticked": "[{group}] 已推送 {sha}：{me} 退出后补勾 {n} 封",
        "grp_bye_mention_failed": "警告：@ 提醒没有发出（{detail}）。信已在 inbox，大家开会话或扫描时会看到；"
                                  "也可以稍后在仓库里运行 main.py mention {path}",
    }

    def check_console_exits(self, lang):
        """Every line farewell can end with, in lang, through one uninstall that keeps failing half way."""
        from swall import i18n
        refused, timeout = "GitHub 提醒请求失败，请检查 gh 登录状态和网络", "Git 操作超时（fetch，60 秒）"
        sent = i18n.diagnostic("已向收件人发送 @", lang)
        shown = []

        def gh_fails(argv):
            raise RuntimeError(refused)

        def gh_works(argv):   # a retry first asks for the comments of the commit: none yet
            self.calls.append(argv)
            return "[]"

        def run(kind, now=STAMP, **kwargs):
            kwargs.setdefault("gh_runner", gh_works)
            shown.append(farewell(self.config, self.repo, self.store, kind, now=now, lang=lang, **kwargs))
            return shown[-1]

        def line(key, sha="", **fields):
            if lang == "zh":
                return self.CONSOLE[key].format(group="demo/group", sha=sha, **fields)
            return i18n.tn(key, fields.pop("n", 0), lang, group="demo/group", sha=sha, **fields)

        def closed(text):   # in brackets, or before more text: no full stop of its own in English and Japanese
            text = i18n.diagnostic(text, lang)
            if lang != "zh":
                self.assertIn(text[-1], ".。")
            return text if lang == "zh" else text[:-1]

        def offline(kind, **kwargs):
            with patch.object(Git, "fetch", side_effect=GitError(timeout)):
                return run(kind, **kwargs)

        failed = i18n.diagnostic(refused, lang)
        out = run("stay", gh_runner=gh_fails)
        sha = self.remote()
        self.assertEqual(out.split("\n"), [
            line("grp_bye_pushed_stay", sha[:12], me="Me"),
            line("grp_bye_mention_failed", detail=closed(refused), path=f"{INBOX}/20261207-0905-Me卸载了安全墙.md")])
        self.assertEqual(run("stay", gh_runner=gh_fails), line("grp_bye_owed_mention", sha[:12], detail=failed))
        self.assertEqual(run("stay", dry_run=True), line("grp_bye_dry_notified", sha))
        self.forget_local_record()
        self.assertEqual(run("stay", dry_run=True), line("grp_bye_dry_found", sha))
        self.assertEqual(run("stay"), line("grp_bye_owed", sha[:12]))

        self.repo["me"] = "Bob"
        self.forget_local_record()
        out = run("leave", gh_runner=gh_fails)
        sha = self.remote()
        self.assertEqual(out.split("\n"), [
            line("grp_bye_pushed_leave", sha[:12], me="Bob"),
            line("grp_bye_mention_failed", detail=closed(refused), path=f"{INBOX}/20261207-0905-Bob退出群聊.md")])
        lost = line("grp_bye_offline", detail=closed(timeout))
        owed = line("grp_bye_owed_mention", sha[:12], detail=closed(refused))
        self.assertEqual(offline("leave", gh_runner=gh_fails), owed + lost)
        self.assertEqual(offline("leave"), line("grp_bye_owed", sha[:12]) + lost)
        self.assertEqual(run("leave", dry_run=True), line("grp_bye_dry_nothing_new", sha))
        self.bob_sends("20261207-0950-旧版发的.md", letter("Alice", ["Bob", "Me"], {}))
        out = run("leave", now=STAMP + timedelta(hours=1))
        self.assertEqual(out.split("\n"), [line("grp_bye_owed", sha[:12]),
                                           line("grp_bye_pushed_ticked", self.remote()[:12], me="Bob", n=1), sent])

        self.repo["me"] = "Gone"
        self.forget_local_record()
        self.assertEqual(run("leave"), line("grp_bye_departed", me="Gone"))
        for text in shown:
            with self.subTest(text=text):
                self.assertNotRegex(text, r"[.。][)）;；。]|\.\.")
                if lang == "en":   # only the file names of the letters are Chinese
                    self.assertNotRegex(re.sub(r"\S+\.md", "", text), "[぀-ヿ㐀-鿿＀-￯]")

    def test_every_console_exit_in_chinese(self):
        self.check_console_exits("zh")

    def test_every_console_exit_in_english(self):
        self.check_console_exits("en")

    def test_every_console_exit_in_japanese(self):
        self.check_console_exits("ja")

    def test_errors_before_the_group_loop_follow_the_uninstall_language(self):
        # The last except of main() prints them: the key migration, an unknown --repo and a broken config.json.
        from swall import i18n
        missing, repeated = "该仓库名称未在 config.json 中配置", "群键迁移失败：群组键重复"
        broken = "config.json 的 repos 必须是数组"
        prefix = {"zh": "安全墙：", "en": "Safety wall: ", "ja": "安全ウォール："}
        for lang in ("zh", "en", "ja", "fr"):
            shown = lang if lang in prefix else "zh"
            with self.subTest(lang=lang):
                def expected(text):
                    return 1, "", prefix[shown] + i18n.diagnostic(text, shown)
                self.assertEqual(self.farewell_cli(lang, "--leave", "--repo", "nope"), expected(missing))
                with patch("swall.migration.migrate", side_effect=ValueError(repeated)):
                    self.assertEqual(self.farewell_cli(lang, "--leave"), expected(repeated))
                with patch.object(self, "config", None), patch.object(main, "_read_config", return_value={"repos": 1}):
                    self.assertEqual(self.farewell_cli(lang, "--stay"), expected(broken))
        self.assertEqual(i18n.diagnostic(repeated, "en"), "Group key migration failed: Duplicate group keys.")
        self.assertEqual(self.calls, [])
        # Every other command is for the AI and the command line: Chinese, whatever DOTBRIDGE_LANG says.
        with patch.dict(os.environ, {"DOTBRIDGE_LANG": "en"}), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main.main(["ack", "--repo", "nope", "a" * 40], config=self.config, store=self.store), 1)
        self.assertEqual(err.getvalue(), f"安全墙：{missing}\n")

    def test_every_error_in_config_json_reads_in_each_language(self):
        from swall import i18n
        good = {"repos": [], "analysis_timeout_sec": 180, "max_letter_bytes": 65536, "max_analyses_per_scan": 5}
        main.validate_config(dict(good))
        repo = {"path": ".", "me": "Me", "branch": "main", "github": "demo/group"}
        errors = set()
        for change in ({"repos": {}}, {"max_letter_bytes": 0}, {"analysis_timeout_sec": 601}, {"git_path": " "},
                       {"antigravity_project": 5}, {"repos": ["x"]}, {"repos": [{"me": "Me"}]},
                       {"repos": [dict(repo), dict(repo)]}, {"repos": [dict(repo, branch="-x")]},
                       {"repos": [dict(repo, github="x")]}, {"update_source": "x"}):
            with self.subTest(change=change), self.assertRaises(ValueError) as caught:
                main.validate_config({**good, **change})
            errors.add(str(caught.exception))
        self.assertEqual(len(errors), 11)
        for text in errors:
            with self.subTest(text=text):
                self.assertEqual(i18n.diagnostic(text, "zh"), text)
                self.assertNotRegex(i18n.diagnostic(text, "en"), "[぀-ヿ㐀-鿿＀-￯]")
                self.assertRegex(i18n.diagnostic(text, "ja"), "[぀-ヿ]")

    def test_command_line_reports_per_repo_failures(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = main.main(["farewell", "--stay", "--dry-run"], config=self.config, store=self.store,
                             gh_runner=self.calls.append)
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("干跑", out.getvalue())
        self.repo["me"] = "Nobody"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            code = main.main(["farewell", "--leave", "--repo", "demo/group"], config=self.config, store=self.store)
        self.assertEqual(code, 1)
        self.assertIn("不在成员名单里", err.getvalue())

    def test_leaving_every_group_skips_one_whose_member_list_does_not_have_the_user(self):
        # Nothing to leave there, however often it is tried: said and skipped, for real and in a dry run, and the
        # uninstall dialog lists it first. Positive control: the same group with the user in the list is left.
        from swall import i18n, maintenance
        before = self.remote()
        self.repo["me"] = "Nobody"
        config = self.folder / "config.json"
        config.write_text(json.dumps(dict(self.config, repos=[self.repo])), encoding="utf-8")
        for lang, wanted in (("zh", "[demo/group] 不用退出，跳过、不通知：Nobody 不在成员名单里"),
                             ("en", "[demo/group] Skipped without a notice, as there is nothing to leave: Nobody is not on the member list.")):
            for more in ((), ("--dry-run",)):
                self.assertEqual(self.farewell_cli(lang, "--leave", *more), (0, wanted, ""))
        self.assertEqual(self.remote(), before)
        line = i18n.t("remove_leave_skipped", "en", group="demo/group", detail=i18n.diagnostic("Nobody 不在成员名单里", "en"))
        self.assertEqual(maintenance.skipped_groups(self.folder, "en"), [line])
        said = maintenance.group_lines(self.folder, "en", [wanted])
        self.assertEqual(len(said), 1)
        self.assertIn("Nobody is not on the member list", said[0])
        self.repo["me"] = "Me"
        config.write_text(json.dumps(dict(self.config, repos=[self.repo])), encoding="utf-8")
        self.assertEqual(maintenance.skipped_groups(self.folder, "en"), [])
        self.assertEqual(self.farewell_cli("en", "--leave")[0], 0)
        self.assertNotEqual(self.remote(), before)

    def test_leaving_every_group_skips_those_nothing_can_be_pushed_to(self):
        # A read-only group, one on a protocol this version only reads and a bridge not confirmed yet: no retry
        # pushes there, so leaving every group (the uninstallers) skips them, says which and why, and leaves the
        # rest. A group whose settings changed since the last scan still fails (the next scan mends it), and a group
        # named with --repo is tried as asked.
        from swall import i18n
        from swall.groups import group_key
        entry = dict(path=self.repo["path"], me="Me", branch="main")
        skipped = {"demo/readonly": ("该群为只读，无法发信", dict(entry, github="demo/readonly", readonly=True)),
                   "demo/old": ("该群协议版本不受支持，只读，请更新 Dot Bridge", dict(entry, github="demo/old")),
                   "demo/bridge": ("首次加入，请先确认整份 .bridge/", dict(entry, github="demo/bridge", scope="bridge"))}
        changed = dict(entry, github="demo/changed", scope="bridge")
        self.config["repos"] = [skipped["demo/readonly"][1], self.repo, skipped["demo/old"][1],
                                skipped["demo/bridge"][1], changed]
        with self.store.edit() as state:
            state["repos"].update({"demo/old": {"protocol_readonly": True},
                                   "demo/changed": {"approved_sha": "a" * 40, "scan_inputs": {"me": "Other"}}})

        def said(lang, key):
            return i18n.t("grp_bye_skipped", lang, group=key, detail=i18n.diagnostic(skipped[key][0], lang))

        for lang in ("zh", "en", "ja"):
            with self.subTest(lang=lang):
                code, out, err = self.farewell_cli(lang, "--leave", "--dry-run")
                lines = out.split("\n")
                self.assertEqual([lines[0], *lines[-2:]],
                                 [said(lang, "demo/readonly"), said(lang, "demo/old"), said(lang, "demo/bridge")])
                self.assertTrue(lines[1].startswith("[demo/group] "), lines)   # the dry run of the group left
                self.assertEqual((code, err), (1, i18n.t("grp_bye_failed", lang, group="demo/changed",
                                                         detail=i18n.t("grp_bye_dry_failed", lang))))
        self.assertEqual(i18n.t("grp_bye_skipped", "zh", group="demo/readonly", detail="该群为只读，无法发信"),
                         "[demo/readonly] 推送不了，跳过、不通知：该群为只读，无法发信")
        code, out, err = self.farewell_cli("zh", "--leave")
        sha = self.remote()
        self.assertEqual((code, err), (1, "[demo/changed] 通知失败：群组配置已变化，请重新打开群组"))
        self.assertEqual(out.split("\n"), [said("zh", "demo/readonly"), f"[demo/group] 已推送 {sha[:12]}：Me 退出群聊",
                                           "已向收件人发送 @", said("zh", "demo/old"), said("zh", "demo/bridge")])
        self.assertEqual(set(self.store.read()["farewells"]), {"demo/group"})   # nothing tried for the others
        # Named, a group is tried: it fails as it always did.
        for key, (why, repo) in skipped.items():
            with self.subTest(key=key):
                self.assertEqual(self.farewell_cli("zh", "--leave", "--repo", key),
                                 (1, "", f"[{group_key(repo)}] 通知失败：{why}"))

    def test_the_uninstall_dialog_says_whether_one_is_still_a_member(self):
        # maintenance.group_lines, on the real clone and its roster.
        from swall import locations, maintenance
        root = self.folder / "install"
        root.mkdir()
        locations.config_path(root).write_text(json.dumps(self.config), "utf-8")

        def lines(said=None):
            return maintenance.group_lines(root, "zh", said)
        for me, listed in (("Me", "member"), ("Gone", "left"), ("Nobody", "")):
            self.assertEqual(maintenance._membership(root, self.config, dict(self.repo, me=me)), listed, me)
        self.assertIsNone(maintenance._membership(root, self.config, dict(self.repo, branch="other")))
        self.assertIsNone(maintenance._membership(root, self.config, dict(self.repo, path=str(self.folder / "none"))))
        self.assertEqual(lines(), ["你仍是群 demo/group 的成员"])       # only reinstalling
        self.assertEqual(lines([]), ["没有退出群 demo/group，你仍是成员"])
        said = self.run_farewell("leave").splitlines()
        self.assertEqual(lines(said), ["已退出群 demo/group", "已向收件人发送 @"])
        self.remote()
        self.assertEqual(lines(), [])   # no longer a member


class HelpTests(unittest.TestCase):
    def test_it_offers_leaving_only(self):
        # Staying in the groups while telling them is offered nowhere any more, as no uninstaller asks it.
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            main.cli().parse_args(["farewell", "-h"])
        self.assertIn("--leave", out.getvalue())
        self.assertNotRegex(out.getvalue(), "--stay|留在群里|只卸载安全墙")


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
