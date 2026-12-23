"""scan 里的事实（A2）：仓库结果、时间预算、锁、摘要、错误类别和 LC_ALL=C。

像 main.entry 那样用 health.begin/finish 包住 scan()，注入假的自限、门铃和时钟（signals=False）。"""
import contextlib
import errno
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import swall
from main import main
from swall import changes, desktop, gitio, handoff, health, running, verdict
from swall import scan as scanner
from swall.gitio import Git, GitError
from swall.scan import fetch_with_retry, scan
from swall.state import FileLock, LockBusy, Store, read_json, write_json
from tests.git_fixture import RepositoryFixture
from tests.helpers import app
from tests.helpers.backend import confirm_backend
from tests.test_analyze import VALID
from tests.test_health import shifted, stamp
from tests.test_scan import BROKEN, LETTER, ONE, ROSTER, TWO

THREE = "20260101-0004-三.md"
CHINESE = "20260101-0005-中文名的信.md"
DOC = "文档/中文说明.md"
OFFLINE = ("Git 操作失败（fetch）：fatal: unable to access 'https://github.com/local/chat.git/': "
           "Could not resolve host: github.com")


def subcommand(command):
    """gitio 拼出的命令行里的 git 子命令（跳过 -C 目录和成对的 -c 选项）；不是 gitio 的命令时 None。"""
    if list(command[1:2]) != ["-C"]:
        return None
    index = 3
    while command[index] == "-c":
        index += 2
    return command[index]


class HookCase(unittest.TestCase):
    """不需要仓库的钩子测试：临时 data 目录和假时钟。"""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "data"
        self.clock = stamp()
        self.addCleanup(setattr, health, "_current", None)

    def begin(self, repos=None):
        if repos is not None:
            self.data.mkdir(parents=True, exist_ok=True)
            self.assertTrue(health.write(self.data / "health.json", {"schema": 1, "repos": repos}))
        run = health.begin(self.data, arm=Mock(), disarm=Mock(), signals=False, clock=lambda: dict(self.clock))
        self.addCleanup(health._drop_hang, run)
        return run

    def finish(self, run, **kwargs):
        health.finish(run, ring_fn=Mock(), clock=lambda: dict(self.clock), **kwargs)

    def tick(self, seconds):
        self.clock = shifted(self.clock, seconds, seconds, seconds)

    def health(self):
        return json.loads((self.data / "health.json").read_text("utf-8"))


class ClassifyTests(unittest.TestCase):
    def test_sh1_classify(self):
        cases = {
            "network": [
                OFFLINE,
                "SSL certificate problem", "OpenSSL SSL_connect", "Recv failure: Connection was reset",
                "Connection reset by peer",
                "Git 操作失败（fetch）：ssh: Could not resolve hostname github.com: Name or service not known\n"
                "fatal: Could not read from remote repository.",
                "Git 操作失败（fetch）：fatal: unable to access 'https://github.com/o/r.git/': "
                "Failed to connect to github.com port 443 after 21 ms: Couldn't connect to server",
                "Git 操作失败（ls-remote）：fatal: unable to access 'https://github.com/o/r.git/': "
                "Failed to connect to github.com port 443 after 75003 ms: Connection timed out",
                "Git 操作失败（fetch）：ssh: connect to host github.com port 22: Operation timed out",
                "Git 操作失败（fetch）：ssh: connect to host github.com port 22: Network is unreachable",
                "Git 操作失败（fetch）：ssh: connect to host github.com port 22: Connection refused",
                "Git 操作失败（fetch）：curl: (7) Couldn't connect to server",
                "Git 操作失败（fetch）：fatal: unable to access '…': could not resolve host: github.com",   # 大小写
                "Git 操作超时（fetch，180 秒）", "Git 操作超时（ls-remote，120 秒）",
            ],
            "auth": [
                # The address names the repository: one called ssl is not a network problem.
                "Git 操作失败（fetch）：remote: Repository not found.\n"
                "fatal: repository 'https://github.com/example-org/ssl-tools/' not found",
                "Git 操作失败（fetch）：fatal: unable to access 'https://github.com/example-org/ssl/': "
                "The requested URL returned error: 403",
                "请先登录 GitHub", "missing credentials", "could not read Password", "not logged into GitHub",
                "无法解密凭据，请重新输入密钥或重新登录",
                "Git 操作失败（fetch）：remote: Invalid username or password.\n"
                "fatal: Authentication failed for 'https://github.com/o/r.git/'",
                "Git 操作失败（fetch）：fatal: could not read Username for 'https://github.com': "
                "terminal prompts disabled",
                "Git 操作失败（fetch）：git@github.com: Permission denied (publickey).\n"
                "fatal: Could not read from remote repository.",
                "Git 操作失败（fetch）：remote: Repository not found.\n"
                "fatal: repository 'https://github.com/o/r.git/' not found",
                "Git 操作失败（fetch）：fatal: unable to access '…': The requested URL returned error: 401",
                "Git 操作失败（fetch）：fatal: unable to access '…': The requested URL returned error: 403",
            ],
            "other": [
                "Git 操作失败（fetch）：error: RPC failed; HTTP 503 curl 22 The requested URL returned error: 503",
                "Git 操作失败（fetch）：error: RPC failed; curl 92 HTTP/2 stream 5 was not closed cleanly",
                "Git 操作失败（fetch）：fatal: early EOF",
                "Git 操作失败（fetch）：fatal: the remote end hung up unexpectedly",
                "Git 操作失败（fetch）：error: cannot open .git/FETCH_HEAD: Permission denied",
                "Git 操作超时（rev-parse，120 秒）",
                "Git 操作失败（fetch）：fatal: 'origin' does not appear to be a git repository",
            ],
        }
        for expected, texts in cases.items():
            for text in texts:
                with self.subTest(text=text):
                    self.assertEqual(health.classify(GitError(text)), expected)
        self.assertEqual(health.classify(ValueError("配置中的本机用户不在成员名单")), "roster")
        for error, expected in ((OSError(errno.ENOSPC, "No space left on device"), "disk"),
                                (PermissionError(errno.EACCES, "Permission denied"), "disk"),
                                (OSError(errno.EROFS, "Read-only file system"), "disk"),
                                (FileNotFoundError(errno.ENOENT, "No such file"), "other"),
                                (OSError("没有 errno"), "other")):
            with self.subTest(error=error):
                self.assertEqual(health.classify(error), expected)


class NoRunTests(HookCase):
    """没有当前运行（测试、别的命令）时，每个钩子都什么也不做，扫描照旧（A2 要求 2）。"""

    def test_hooks_are_no_ops_without_a_run(self):
        self.assertIsNone(health.current())
        repos = [{"name": "b"}, {"name": "a"}]
        self.assertIs(health.order_repos(repos), repos)
        self.assertIs(scanner._hook("order_repos", repos, default=[]), repos)
        self.assertTrue(health.allows("fetch", network=True))
        self.assertTrue(health.allows("analysis", 10 ** 6))
        self.assertEqual(health.slots("changes", 5, 10 ** 6), 5)
        self.assertTrue(health.repo_begin("a"))
        behind, summary = Mock(), Mock()
        for call in (lambda: health.note_repos(repos), lambda: health.note_locked(), lambda: health.note_busy(),
                     lambda: health.repo_error("a", OSError(errno.ENOSPC, "满"), behind=behind),
                     lambda: health.note_summary(summary), lambda: health.hook_failed("x"),
                     lambda: health.note_cut("analysis_count"), lambda: health.repos_done()):
            self.assertIsNone(call())
        behind.assert_not_called()   # 不多跑一次 git
        summary.assert_not_called()  # 不多读一次 state.json
        sleep, refresh = Mock(), Mock()
        self.assertIs(scanner._refreshing(sleep, refresh), sleep)
        items = [("信", "sha", ["Pal"])] * 9
        self.assertEqual(list(scanner._budgeted("mention", items)), items)
        self.assertTrue(scanner._may("analysis", 10 ** 6))
        # 分析次数还有剩余才分析，用完或设为 0 就跳过
        self.assertTrue(scanner._may_analyze(1, {"max_analyses_per_scan": 5, "analysis_timeout_sec": 10 ** 6}))
        self.assertFalse(scanner._may_analyze(0, {"max_analyses_per_scan": 5}))
        self.assertFalse(scanner._may_analyze(0, {"max_analyses_per_scan": 0}))
        with patch("swall.changes.analyze_pending", return_value=2) as pending:
            record = {"warning_changes": {"a": {"explain_status": "pending"}}}
            self.assertEqual(scanner._analyze_changes("store", "g", record, {}, 5, "an", "re"), 2)
        pending.assert_called_once_with("store", "g", record, {}, 5, "an", "re")
        self.assertFalse(self.data.exists())

    def test_scan_side_survives_a_missing_or_broken_health(self):
        with patch.object(scanner, "health", None):
            self.assertTrue(scanner._may("fetch", network=True))
            self.assertEqual(scanner._hook("order_repos", [1], default=[1]), [1])
            self.assertTrue(scanner._hook("repo_begin", "g", default=True))
            self.assertIsNone(scanner._hook("note_busy"))
            self.assertEqual(list(scanner._budgeted("mention", [1, 2])), [1, 2])
            self.assertFalse(scanner._may_analyze(0, {"max_analyses_per_scan": 5}))
        run = self.begin()
        # 钩子返回的类型不对、钩子不存在：用默认值，记下钩子名
        with patch.object(health, "order_repos", return_value=("a", "b")), patch.object(health, "allows", None):
            self.assertEqual(scanner._hook("order_repos", ["x"], default=["x"]), ["x"])
            self.assertTrue(scanner._may("fetch"))
        self.assertEqual(run.hook_errors, ["order_repos", "allows"])


class BudgetHookTests(HookCase):
    def test_sh6_allows_and_slots(self):
        run = self.begin()
        self.tick(700)
        self.assertTrue(health.allows("repo", network=True))   # 第一步联网总是放行
        self.assertFalse(run.budget_cut)
        self.assertFalse(health.allows("repo", network=True))  # 第二步联网照常算预算
        self.assertTrue(run.budget_cut)
        run = self.begin()
        health.note_repos([])   # 走到了仓库循环：notes.budget_cut 由这次运行改写
        self.assertEqual(health.slots("changes", 3, 200), 3)
        self.assertEqual(health.slots("changes", 0, 200), 0)
        self.assertTrue(health.allows("analysis", 780))
        self.assertFalse(run.budget_cut)
        self.tick(500)
        self.assertEqual(health.slots("changes", 3, 200), 1)   # (780 - 500) // 200
        self.assertTrue(run.budget_cut)
        self.assertEqual(health.slots("mention", 2), 1)        # MENTION_STEP 180
        self.assertTrue(health.allows("fetch"))                # 500 + 200 ≤ 780
        self.assertTrue(health.allows("analysis", 280))        # 正好 780
        self.assertFalse(health.allows("analysis", 281))
        self.finish(run, code=0)
        self.assertTrue(self.health()["notes"]["budget_cut"])
        self.assertEqual(health.slots("changes", 3, 200), 3)   # 没有当前运行：原样

    def test_sh6_awake_clock_missing_falls_back_to_monotonic(self):
        self.clock = {"wall": self.clock["wall"], "awake": None, "cont": None}
        run = self.begin()
        self.assertTrue(health.allows("repo", network=True))
        self.assertTrue(health.allows("fetch"))   # monotonic：刚开始
        run.t0 -= 700
        self.assertFalse(health.allows("fetch"))
        self.finish(run, code=0)

    def test_sh6_awake_clock_going_back_falls_back_to_monotonic(self):
        run = self.begin()
        self.assertTrue(health.allows("repo", network=True))
        self.clock = dict(self.clock, awake=self.clock["awake"] - 1000)   # 醒着时间倒退：不当作负的已用时间
        run.t0 -= 700
        self.assertFalse(health.allows("fetch"))   # monotonic：700 + 200 > 780
        run.t0 += 700
        self.assertTrue(health.allows("fetch"))
        self.finish(run, code=0)

    def test_sh6_budgeted_checks_the_time_before_each_item(self):
        run = self.begin()
        health.note_repos([{"name": "g"}])
        self.assertTrue(health.repo_begin("g"))
        taken = []
        for item in scanner._budgeted("mention", range(10)):
            taken.append(item)
            if item >= 4:   # 前 4 个立刻跳过（提交不在分支上），不占时间；之后每个用 200 秒
                self.tick(200)
        # 0、200、400、600 秒时 + 180 都放得下；800 秒时放不下。按条数先分名额的话只有 780 // 180 = 4 个。
        self.assertEqual(taken, list(range(8)))
        self.assertTrue(run.budget_cut)
        self.assertEqual(run.repos["g"]["cut"], ["mention"])
        self.finish(run, code=0)

    def test_sh6_a_count_cut_marks_the_repo_partial_without_budget_cut(self):
        run = self.begin()
        health.note_repos([{"name": "g"}, {"name": "h"}])
        self.assertTrue(health.repo_begin("g"))
        self.assertFalse(scanner._may_analyze(0, {"max_analyses_per_scan": 0}))   # 设为 0：暂停分析，不记
        self.assertTrue(health.repo_begin("h"))
        self.assertFalse(scanner._may_analyze(0, {"max_analyses_per_scan": 5}))   # 次数用完：记在 h 上
        health.repos_done()
        self.finish(run, code=0)
        record = self.health()
        g, h = record["repos"]["g"], record["repos"]["h"]
        self.assertEqual((g["status"], g["last_ok"]), ("ok", self.clock))
        self.assertEqual((h["status"], h["cut"]), ("partial", ["analysis_count"]))
        self.assertNotIn("last_ok", h)
        # partial 也拉到了、信都进了队列：last_seen 照样更新（A3 的仓库判定看它，积压只是提示）
        self.assertEqual((g["last_seen"], h["last_seen"]), (self.clock, self.clock))
        self.assertFalse(record["notes"]["budget_cut"])   # 次数上限不是时间预算
        self.assertEqual(record["last_end"]["result"], "ok")


class OrderHookTests(HookCase):
    def test_interrupted_before_finish_rotates_repos(self):
        repos = [{"name": "a"}, {"name": "b"}]
        first = self.begin()
        health.note_repos(repos)
        self.assertTrue(health.repo_begin("a"))
        health.ended_by_parent(self.data, first.id, self.clock, "hang")
        self.tick(60)
        self.begin()
        self.assertEqual(health.order_repos(repos), repos[::-1])

    def test_health_preserves_only_unambiguous_legacy_group_records(self):
        stamp = shifted(self.clock, -100, -100, -100)
        run = self.begin({"archive": {"last_ok": stamp}, "chat": {"last_ok": stamp}})
        repos = [{"name": "archive", "key": "demo/archive"}, {"name": "chat", "key": "acme/chat"},
                 {"name": "chat", "key": "demo/chat"}]
        health.note_repos(repos)
        self.assertEqual([r["key"] for r in health.order_repos(repos)], ["acme/chat", "demo/chat", "demo/archive"])
        self.finish(run, code=0)
        facts = run.data / health.HEALTH
        records = health.read(facts)["repos"]
        self.assertEqual(records["demo/archive"]["last_ok"], stamp)
        self.assertTrue(all(records[k].get("last_ok") is None for k in ("acme/chat", "demo/chat")))

    def test_sh8_order_repos(self):
        names = ("a", "b", "c", "d", "e", "f", "g", "h", "i")
        repos = [{"name": n} for n in names]
        self.assertIs(health.order_repos(repos), repos)   # 没有当前运行：原样（CN-3）
        now = self.clock
        run = self.begin({
            "a": {"last_ok": shifted(now, -100, -100, -100)},
            "c": {"last_ok": dict(now, awake=now["awake"] + 500)},   # 别的开机（醒着时间比现在还大）
            "d": {"last_ok": shifted(now, -900, -900, -900)},
            "e": {"fail_streak": 2},                                 # 有记录，从没扫过
            "f": {"last_ok": shifted(now, -100, -100, -100)},
            "g": {"last_try": dict(now, awake=now["awake"] + 300)},  # 也是别的开机：和 c 不比较，按 config 的顺序
            "h": {"last_try": shifted(now, -50, -50, -50), "last_ok": shifted(now, -1000, -1000, -1000)},
            "i": {"last_try": shifted(now, -950, -950, -950), "last_ok": shifted(now, -930, -930, -930)},
        })
        ordered = health.order_repos(repos)
        # 按最近一次开始扫的时间（last_try，没有时 last_ok）：一直失败的 h 刚试过，排到最后
        self.assertEqual([r["name"] for r in ordered], ["b", "e", "c", "g", "i", "d", "a", "f", "h"])
        self.assertEqual([r["name"] for r in repos], list(names))   # 不改原列表
        self.assertEqual(run.hook_errors, [])
        self.finish(run, code=0)


class RefreshTests(HookCase):
    def test_sh9_fetch_retries_refresh_the_lock_around_each_wait(self):
        sleep, refresh, git = Mock(), Mock(), Mock()
        self.assertIs(scanner._refreshing(sleep, refresh), sleep)   # 没有当前运行：扫描照旧
        run = self.begin()
        events = []
        sleep.side_effect = lambda seconds: events.append(("sleep", seconds))
        refresh.side_effect = lambda: events.append("refresh")
        git.fetch.side_effect = [GitError("x")] * 3 + [None]
        fetch_with_retry(git, "main", scanner._refreshing(sleep, refresh))
        self.assertEqual(git.fetch.call_count, 4)
        self.assertEqual(refresh.call_count, 6)
        self.assertEqual(events, ["refresh", ("sleep", 20), "refresh"] * 3)
        refresh.side_effect = LockBusy("锁已过期，请重新运行")
        git.fetch.side_effect = GitError("x")
        with self.assertRaises(LockBusy):
            fetch_with_retry(git, "main", scanner._refreshing(sleep, refresh))
        self.finish(run, code=0)


class ScanHealthCase(RepositoryFixture):
    """ScanTests 的仓库夹具（复制，不继承）。"""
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
        self.data = self.folder / "data"
        self.store = Store(self.data)
        self.writer, self.reader = self.clones
        self.inbox = self.writer.repo / ".bridge" / "inbox"
        self.repo = dict(name="group", branch="main", github="local/chat", me="Me", path=str(self.reader.repo))
        self.config = dict(repos=[self.repo], max_letter_bytes=512, max_analyses_per_scan=2,
                           analysis_timeout_sec=180, claude_path=sys.executable, gh_path="unused")
        confirm_backend(self.config, self.store.data)
        self.analyzer = Mock(return_value=(VALID, None))
        self.change_analyzer = Mock(return_value=({"summary": "改动", "detail": "解读"}, None))
        # patch.dict(sys.modules) 停止时会移出测试里第一次导入的模块，health._K32 却留着那时的 ctypes 类型，
        # 之后的 byref() 就会失败（now() 丢了醒着时间、替换退回 os.replace）。先把 ctypes 导入好。
        import ctypes  # noqa: F401
        if os.name == "nt":
            from ctypes import wintypes  # noqa: F401
        webview = patch.dict(sys.modules, {"webview": Mock()})
        webview.start()
        self.addCleanup(webview.stop)
        self.launch = Mock()
        self.clock = stamp()
        self.arm, self.disarm, self.ring = Mock(), Mock(), Mock()
        self.addCleanup(setattr, health, "_current", None)

    def tick(self, seconds):
        """假时钟往前走（醒着）。"""
        self.clock = shifted(self.clock, seconds, seconds, seconds)

    def begin(self):
        run = health.begin(self.data, arm=self.arm, disarm=self.disarm, signals=False,
                           clock=lambda: dict(self.clock))
        self.addCleanup(health._drop_hang, run)
        return run

    def finish(self, run, code=None, exc=None):
        health.finish(run, code=code, exc=exc, ring_fn=self.ring, clock=lambda: dict(self.clock))

    def scan(self, config=None, store=None):
        return scan(config or self.config, store or self.store, analyzer=self.analyzer,
                    change_analyzer=self.change_analyzer, launch=self.launch, sleep=lambda _: None)

    def run_scan(self, *, started=None):
        """像 main.entry 和 main() 的 scan 分支：begin → scan → note_scan_errors → finish。

        started 在 begin 之后、scan 之前调用（例如把假时钟拨到预算之外）。返回 (scan 的返回值, health.json)。"""
        run = self.begin()
        if started:
            started()
        errors = code = exc = None
        try:
            errors = self.scan()
            health.note_scan_errors(errors)
            code = int(bool(errors))
        except BaseException as e:
            exc = e
            raise
        finally:
            self.finish(run, code=code, exc=exc)
        return errors, self.health()

    def health(self):
        return json.loads((self.data / "health.json").read_text("utf-8"))

    def publish(self):
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "update")
        self.writer.run("push", "origin", "main")

    def ack(self, sha, repo="local/chat"):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return main(["ack", "--repo", repo, sha], config=self.config, store=self.store)

    def pending(self, store=None):
        return {item["filename"]: item for item in (store or self.store).pending()}


class RepoFactTests(ScanHealthCase):
    def test_failure_log(self):
        message = "Connection reset\n" + "ghp_" + "x" * 32 + " https://u:secret@example.invalid " + "a" * 300
        with patch.object(Git, "fetch", side_effect=GitError(message)):
            self.run_scan()
            self.run_scan()
        self.assertNotRegex(json.dumps(self.health()), r"secret|xxx")
        # Even after the provisional scan record replaces the previous one.
        self.repo["me"] = "Absent"
        for _ in range(2):
            errors, _ = self.run_scan()
            self.assertIn("成员名单", errors[0])
        rows = [json.loads(line) for path in (self.data / "logs").glob("*.log")
                for line in path.read_text("utf-8").splitlines() if line.startswith("{")]
        reasons = [row for row in rows if row["event"] == "扫描失败" and row.get("reason")]
        self.assertCountEqual([row["category"] for row in reasons], ["network", "roster"])
        network = next(row for row in reasons if row["category"] == "network")
        self.assertEqual(len(network["reason"]), 200)
        self.assertNotRegex(network["reason"], r"secret|xxx|\n")

    def test_corrupt_state(self):
        self.data.mkdir(exist_ok=True)
        for data in (b"", bytes(64), b"{", b"[]", b'{"repos":[]}', b"\xff"):
            self.store.path.write_bytes(data)
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, "state.json.*备份"):
                self.run_scan()
            self.assertEqual(self.store.path.read_bytes(), data)
        with patch.object(running, "look", return_value=Mock(kind=running.RUNNING)):
            line = verdict.first_line(verdict.one_shot(self.data, self.clock), self.clock)
        self.assertIn("state.json", line)
        self.assertIn("备份", line)

    def test_fetch_lock(self):
        (self.inbox / THREE).write_bytes(LETTER.encode())
        self.publish()
        lock = self.reader.repo / ".git/refs/remotes/origin/main.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        index = self.reader.repo / ".git/index.lock"
        for path in (index, lock):
            path.touch()
        with self.assertRaisesRegex(GitError, "main.lock.*Git"):
            self.reader.fetch("main")
        os.utime(lock, (time.time() - 901,) * 2)
        with patch.object(gitio, "_git_running", side_effect=OSError), self.assertRaises(GitError):
            self.reader.fetch("main")
        with gitio.toolrun._Tree([self.reader.program, "-C", str(self.reader.repo), "hash-object", "--stdin"],
                                 env=self.reader.tools.environment(), stdin=subprocess.PIPE,
                                 stdout=subprocess.DEVNULL) as active:
            try:
                self.assertTrue(gitio._git_running())
                with self.assertRaises(GitError):
                    self.reader.fetch("main")
            finally:
                active.kill()
        with lock.open("rb") as held:
            if os.name != "nt":
                import fcntl
                fcntl.flock(held, fcntl.LOCK_EX)
            with self.assertRaises(GitError):
                self.reader.fetch("main")
        self.assertTrue(lock.exists())
        with patch.object(gitio, "_git_running", return_value=False), \
                patch.object(self.reader, "run", wraps=self.reader.run) as run:
            fetch_with_retry(self.reader, "main", self.fail)
        self.assertEqual(sum(call.args[0] == "fetch" for call in run.call_args_list), 2)
        self.assertFalse(lock.exists())
        self.assertTrue(index.exists())
        self.assertEqual(self.reader.pin("main"), self.writer.text("rev-parse", "HEAD"))

    def test_successful_device_only_scan_clears_stale_health(self):
        self.config["repos"] = []
        with self.store.edit() as state:
            state["devices"] = dict(status="active", repo=dict(me="1"*32))
        with patch("swall.devices.sync", side_effect=[RuntimeError("offline")] * health.K_RUN + [0, LockBusy()]):
            for _ in range(health.K_RUN):
                errors, report = self.run_scan()
                self.assertTrue(errors)
                self.tick(60)
            self.assertIn("FAILING", verdict.evaluate(report, self.clock, 0, alive=Mock()).codes())
            errors, report = self.run_scan()
            self.assertFalse(errors)
            self.assertFalse(report["repos"])
            self.assertIs(report["last_end"]["devices_synced"], True)
            self.assertTrue(verdict.evaluate(report, self.clock, 0, alive=Mock()).ok)
            self.tick(60)
            _, busy = self.run_scan()
            self.assertNotIn("devices_synced", busy["last_end"])
            self.assertFalse(verdict.evaluate(busy, self.clock, 0, alive=Mock()).ok)

    def test_sh2_full_scan_and_fast_path_are_ok(self):
        begun = dict(self.clock)
        self.analyzer.side_effect = lambda *args, **kwargs: (self.tick(10), (VALID, None))[1]
        errors, record = self.run_scan()
        self.assertEqual(errors, [])
        first = record["last_end"]["at"]
        self.assertEqual(record["last_end"]["result"], "ok")
        # last_try 是开始扫这个仓库的时间，last_ok、last_seen 是这次结束的时间；run 是写下这条的运行
        self.assertEqual(record["repos"]["local/chat"], {"last_ok": first, "last_seen": first, "last_try": begun,
                                                    "fail_streak": 0, "behind_streak": 0, "status": "ok",
                                                    "run": record["last_end"]["run"]})
        self.assertEqual(first, shifted(begun, 20, 20, 20))
        self.assertFalse(record["notes"]["budget_cut"])
        self.tick(60)
        with patch.object(Git, "fetch") as fetch:
            errors, record = self.run_scan()
        fetch.assert_not_called()   # 快速路径：只有 ls-remote，也算成功
        self.assertEqual((errors, record["last_end"]["result"]), ([], "ok"))
        self.assertEqual(record["repos"]["local/chat"]["last_ok"], self.clock)
        self.assertNotEqual(self.clock, first)

    def test_sh3_offline_fetch_is_a_network_repo_error_not_a_failed_run(self):
        with patch.object(Git, "fetch", side_effect=GitError(OFFLINE)) as fetch:
            for count in (1, 2):
                errors, record = self.run_scan()
                self.assertEqual(errors, [f"local/chat：{OFFLINE}"])
                self.assertEqual((record["last_end"]["result"], record["last_end"]["error"]["text"]),
                                 ("repo_errors", f"local/chat：{OFFLINE}"))
                self.assertEqual(record["streak"]["failed"], 0)
                repo = record["repos"]["local/chat"]
                self.assertEqual((repo["status"], repo["fail_streak"]), ("error", count))
                self.assertEqual(repo["error"], {"class": "network", "text": OFFLINE, "at": self.clock})
                self.assertNotIn("last_ok", repo)
                self.assertNotIn("last_seen", repo)
                self.tick(60)
        self.assertEqual(fetch.call_count, 8)   # 预算没碰到：每次照常试 4 次

    def test_sh4_behind_streak(self):
        with patch.object(Git, "fetch", side_effect=GitError(OFFLINE)):
            _, record = self.run_scan()
        self.assertEqual(record["repos"]["local/chat"]["behind_streak"], 0)   # 第一次运行：没有 last_sha
        _, record = self.run_scan()
        self.assertEqual(record["repos"]["local/chat"]["status"], "ok")
        (self.inbox / THREE).write_bytes(LETTER.encode())
        self.publish()
        with patch.object(Git, "fetch", side_effect=GitError(OFFLINE)):
            _, record = self.run_scan()
        # 负对照：拉取失败，但本机的跟踪分支还是安全墙扫过的提交：不算 behind。
        self.assertEqual((record["repos"]["local/chat"]["fail_streak"], record["repos"]["local/chat"]["behind_streak"]), (1, 0))
        self.reader.fetch("main")   # 用户自己的 git（或会话开头的报告）把新提交拉到了本机
        with patch.object(Git, "fetch", side_effect=GitError(OFFLINE)):
            for count in (1, 2):
                _, record = self.run_scan()
                self.assertEqual(record["repos"]["local/chat"]["behind_streak"], count)
        self.assertEqual(record["repos"]["local/chat"]["fail_streak"], 3)
        # 本机的跟踪分支回到安全墙扫过的提交：之后普通的拉取失败把 behind 清零，fail_streak 照常加
        self.reader.run("update-ref", "refs/remotes/origin/main", self.store.read()["repos"]["local/chat"]["last_sha"])
        with patch.object(Git, "fetch", side_effect=GitError(OFFLINE)):
            _, record = self.run_scan()
        repo = record["repos"]["local/chat"]
        self.assertEqual((repo["fail_streak"], repo["behind_streak"]), (4, 0))
        # _behind 自己读跟踪分支出错：当作不 behind，不往 repo_error 钩子里抛（不算钩子出错）
        with patch.object(Git, "fetch", side_effect=GitError(OFFLINE)), \
                patch.object(Git, "pin", side_effect=GitError("Git 操作失败（rev-parse）")) as pin:
            _, record = self.run_scan()
        pin.assert_called_with("main", optional=True)
        repo = record["repos"]["local/chat"]
        self.assertEqual((repo["status"], repo["fail_streak"], repo["behind_streak"]), ("error", 5, 0))
        self.assertEqual((record["last_end"]["result"], record["notes"]["hook_errors"]), ("repo_errors", []))
        _, record = self.run_scan()
        repo = record["repos"]["local/chat"]
        self.assertEqual((repo["status"], repo["fail_streak"], repo["behind_streak"]), ("ok", 0, 0))
        self.assertNotIn("error", repo)   # 恢复了：旧的失败不留在记录里
        self.assertIn(THREE, self.pending())

    def test_sh5_busy_and_lock_lost(self):
        _, record = self.run_scan()
        first_ok, first_run = record["repos"]["local/chat"]["last_ok"], record["last_end"]["run"]
        self.tick(60)
        with FileLock(self.data / "scan.lock"):
            errors, record = self.run_scan()
        self.assertEqual(errors, [])
        self.assertEqual((record["last_end"]["result"], record["last_end"]["error"]), ("busy", None))
        self.assertEqual(record["repos"]["local/chat"]["last_ok"], first_ok)   # 一个仓库都没扫，仓库记录原样
        self.assertEqual(record["repos"]["local/chat"]["run"], first_run)      # 读者看得出 status 是上一次运行的
        self.assertNotEqual(record["last_end"]["run"], first_run)
        self.assertEqual(record["streak"]["failed"], 0)

        (self.inbox / THREE).write_bytes(LETTER.encode())
        self.publish()

        def steal(*args, **kwargs):   # 分析期间 scan.lock 被别的扫描接走（例如它判定锁过期）
            write_json(self.data / "scan.lock", {"pid": os.getpid(), "token": "别人"})
            return VALID, None

        self.analyzer.side_effect = steal
        self.tick(60)
        errors, record = self.run_scan()
        self.assertEqual(errors, [])
        self.assertEqual(record["last_end"]["result"], "lock_lost")
        repo = record["repos"]["local/chat"]
        self.assertEqual((repo["status"], repo["last_ok"], repo["fail_streak"]), ("ok", first_ok, 0))
        self.assertEqual(repo["run"], first_run)  # 丢锁后不能再写仓库事实
        self.assertNotIn(THREE, self.pending())   # 这封信这次没进队列……
        (self.data / "scan.lock").unlink()
        self.analyzer.side_effect = None
        self.tick(60)
        _, record = self.run_scan()
        self.assertEqual((record["last_end"]["result"], record["repos"]["local/chat"]["status"]), ("ok", "ok"))
        self.assertIn(THREE, self.pending())      # ……下一次扫描照常送到

    def main_scan(self):
        """像 main.entry：begin → main(["scan"]) → finish，所以 main() 的处理分支接住的异常也照样记下。"""
        run = self.begin()
        code = exc = None
        try:
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()), \
                    patch("swall.scan.maybe_launch_ui"):
                code = main(["scan"], config=self.config, store=self.store)
        except BaseException as e:
            exc = e
            raise
        finally:
            self.finish(run, code=code, exc=exc)
        return code, self.health()

    def test_timeout_is_a_repo_error_and_process_exit_is_unfinished(self):
        """单群超时可以继续扫描，进程退出则保留未完成记录。"""
        _, record = self.run_scan()
        first_ok = record["repos"]["local/chat"]["last_ok"]
        (self.inbox / THREE).write_bytes(LETTER.encode())
        self.publish()
        for raised in (subprocess.TimeoutExpired(["claude"], 180), SystemExit(1)):
            with self.subTest(raised=type(raised).__name__):
                self.tick(60)
                with patch.object(scanner.Snapshot, "analyze", side_effect=raised):
                    if isinstance(raised, SystemExit):
                        with self.assertRaises(SystemExit):
                            self.main_scan()
                        record = self.health()
                    else:
                        code, record = self.main_scan()
                        self.assertEqual(code, 1)
                exited = isinstance(raised, SystemExit)
                self.assertEqual(record["last_end"]["result"], "failed" if exited else "repo_errors")
                repo = record["repos"]["local/chat"]
                self.assertEqual((repo["status"], repo["last_ok"]), ("unfinished" if exited else "error", first_ok))
                self.assertNotIn(THREE, self.pending())   # 这封信这次确实没送到
                self.assertTrue(self.store.read()["repos"]["local/chat"]["scan_incomplete"])
        # 正对照：循环走完以后才结束（例如 SIGTERM）的运行，照实记这个仓库 ok
        self.tick(60)
        with patch("swall.scan.maybe_launch_ui", side_effect=SystemExit(143)), self.assertRaises(SystemExit):
            self.run_scan()
        record = self.health()
        self.assertEqual(record["last_end"]["result"], "terminated")
        repo = record["repos"]["local/chat"]
        self.assertEqual((repo["status"], repo["last_ok"]), ("ok", self.clock))
        self.assertIn(THREE, self.pending())

    def test_sh11_repo_removed_from_config_disappears(self):
        self.config["repos"].append(dict(self.repo, name="other", github="", path=str(self.writer.repo)))
        _, record = self.run_scan()
        self.assertEqual(set(record["repos"]), {"local/chat", "other"})
        self.config["repos"].pop()
        _, record = self.run_scan()
        self.assertEqual(set(record["repos"]), {"local/chat"})
        # 没走到仓库循环的运行（config 读不了）不动仓库记录
        run = self.begin()
        health.note_failure("config", ValueError("config.json 至少需要一个仓库"))
        self.finish(run, code=1)
        record = self.health()
        self.assertEqual((record["last_end"]["result"], set(record["repos"])), ("config", {"local/chat"}))


class BudgetTests(ScanHealthCase):
    def test_sh6_slow_analyses_leave_later_letters_pending_for_the_next_scan(self):
        (self.inbox / THREE).write_bytes(LETTER.encode())
        self.publish()
        self.config.update(max_analyses_per_scan=5, analysis_timeout_sec=400)

        def slow(*args, **kwargs):
            self.tick(300)
            return VALID, None

        self.analyzer.side_effect = slow
        errors, record = self.run_scan()
        self.assertEqual(errors, [])
        self.assertEqual(self.analyzer.call_count, 2)   # 0+400、300+400 放得下；600+400 > 780
        items = self.pending()
        self.assertEqual([items[n]["analysis_pending"] for n in (ONE, TWO, THREE)], [False, False, True])
        self.assertIsNone(items[THREE]["analysis"])   # 送进了队列、没分析，也没标成已处理
        self.assertEqual(record["last_end"]["result"], "ok")
        self.assertEqual((record["notes"]["budget_cut"], record["notes"]["analysis_waiting"]), (True, 1))
        repo = record["repos"]["local/chat"]
        self.assertEqual((repo["status"], repo["cut"]), ("partial", ["analysis"]))
        self.assertNotIn("last_ok", repo)   # 留了活的仓库不是干净的 ok
        self.assertEqual(repo["last_seen"], record["last_end"]["at"])   # 但信都进了队列：不会变成 NO_SUCCESS
        with FileLock(self.data / "scan.lock"):   # 没走到仓库循环的运行不改仓库，也不改 budget_cut
            _, record = self.run_scan()
        self.assertEqual(record["last_end"]["result"], "busy")
        self.assertEqual((record["repos"]["local/chat"]["status"], record["notes"]["budget_cut"]), ("partial", True))
        errors, record = self.run_scan()    # 下一次扫描预算重新算，接着分析
        self.assertEqual((errors, self.analyzer.call_count), ([], 3))
        self.assertFalse(self.pending()[THREE]["analysis_pending"])
        repo = record["repos"]["local/chat"]
        self.assertEqual((repo["status"], repo["last_ok"]), ("ok", self.clock))
        self.assertNotIn("cut", repo)
        self.assertFalse(record["notes"]["budget_cut"])

    def test_fast_repo_with_pending_analysis_after_count_exhausted(self):
        self.config["repos"].append(dict(self.repo, name="other", github="", path=str(self.writer.repo)))
        self.config["max_analyses_per_scan"] = 0
        self.run_scan()
        self.config["max_analyses_per_scan"] = 1
        with patch.object(Git, "fetch", autospec=True, side_effect=Git.fetch) as calls:
            _, record = self.run_scan()
        self.assertEqual([call.args[0].repo for call in calls.call_args_list], [self.reader.repo])
        other = record["repos"]["other"]
        self.assertEqual((other["status"], other["cut"]), ("partial", ["analysis_count"]))
        self.assertFalse(record["notes"]["budget_cut"])

    def test_author_lookup_deferred_and_resumed_on_fast_path(self):
        self.config["max_analyses_per_scan"] = 0
        self.run_scan()
        base = self.reader.pin("main")
        self.assertEqual(self.ack(base), 0)
        (self.inbox / THREE).write_bytes(LETTER.encode())
        (self.writer.repo / "code.txt").write_bytes(b"x")
        self.publish()
        pin = self.writer.text("rev-parse", "HEAD")
        runner = Mock(return_value=f"{pin}\tPal\n")
        with patch("swall.scan.gh_command", return_value=("gh", runner)):
            _, deferred = self.run_scan(started=lambda: self.tick(health.BUDGET))
            self.assertTrue(deferred["notes"]["budget_cut"])
            self.assertIn("authors", deferred["repos"]["local/chat"]["cut"])
            runner.assert_not_called()
            self.assertIn(THREE, self.pending())
            self.assertTrue(self.store.read()["repos"]["local/chat"]["warning_commits"]["code.txt"][0][1].endswith("（未核实）"))
            with patch.object(Git, "fetch", side_effect=AssertionError("应走快速路径")):
                _, finished = self.run_scan()
        runner.assert_called_once()
        self.assertIn(f"/compare/{base}...{pin}", runner.call_args.args[0][2])
        self.assertEqual(finished["repos"]["local/chat"]["status"], "ok")
        self.assertEqual(self.store.read()["repos"]["local/chat"]["warning_authors"]["code.txt"],
                         ["Pal（Git：测试 <test@example.invalid>）"])

    def test_compare_failure_checks_budget_before_each_commit_fallback(self):
        self.config.update(max_analyses_per_scan=0, max_change_analyses_per_scan=0)
        self.run_scan()
        base = self.reader.pin("main")
        self.assertEqual(self.ack(base), 0)
        shas = []
        for version in (b"one", b"two"):
            (self.writer.repo / "code.txt").write_bytes(version)
            self.publish()
            shas.append(self.writer.text("rev-parse", "HEAD"))

        def lookup(argv):
            if "/compare/" in argv[2]:
                self.tick(health.BUDGET - 5)
                raise OSError("离线")
            self.tick(5)
            return b"Pal"

        runner = Mock(side_effect=lookup)
        with patch("swall.scan.gh_command", return_value=("gh", runner)):
            _, report = self.run_scan()
        self.assertEqual([c.args[0][2] for c in runner.call_args_list],
                         [f"repos/local/chat/compare/{base}...{shas[1]}?per_page=100", f"repos/local/chat/commits/{shas[0]}"])
        pairs = self.store.read()["repos"]["local/chat"]["warning_commits"]["code.txt"]
        self.assertEqual(pairs, [[shas[0], "Pal（Git：测试 <test@example.invalid>）"],
                                 [shas[1], "测试 <test@example.invalid>（未核实）"]])
        self.assertEqual(report["repos"]["local/chat"]["cut"], ["authors"])
        self.assertTrue(report["notes"]["budget_cut"])

    def test_sh6_change_analyses_beyond_the_budget_wait_for_the_next_scan(self):
        self.config.update(max_analyses_per_scan=0, analysis_timeout_sec=400)
        self.run_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        for name in ("a.txt", "b.txt"):
            (self.writer.repo / name).write_bytes(name.encode())
        self.publish()

        def slow(patch_, config):
            self.tick(300)
            return {"summary": "改动", "detail": "解读"}, None

        self.change_analyzer.side_effect = slow
        _, record = self.run_scan()
        self.assertEqual(self.change_analyzer.call_count, 1)   # 780 // 400 = 1
        entries = self.store.read()["repos"]["local/chat"]["warning_changes"]
        self.assertEqual(sorted(e["explain_status"] for e in entries.values()), ["done", "pending"])
        repo = record["repos"]["local/chat"]
        self.assertEqual((repo["status"], repo["cut"]), ("partial", ["changes"]))
        with patch.object(Git, "fetch") as fetch:
            _, record = self.run_scan()   # 快速路径接着解读剩下的那个
        fetch.assert_not_called()
        self.assertEqual(self.change_analyzer.call_count, 2)
        self.assertEqual(record["repos"]["local/chat"]["status"], "ok")

    def test_sh6_mention_retries_beyond_the_budget_wait_for_the_next_scan(self):
        self.run_scan()
        pin = self.reader.pin("main")
        key = self.store.key("local/chat", TWO, pin)
        with self.store.edit() as state:
            state["mention_retries"][key] = ["Pal"]
            state["mentions"][key] = "pending"
        real = Git.remote_sha

        def slow_ls_remote(git, branch):   # 快速路径的 ls-remote 用掉 700 秒
            self.tick(700)
            return real(git, branch)

        with patch.object(Git, "remote_sha", slow_ls_remote), patch("swall.send._post") as post:
            _, record = self.run_scan()
        post.assert_not_called()
        self.assertEqual(self.store.read()["mention_retries"], {key: ["Pal"]})   # 还欠着，下次再发
        repo = record["repos"]["local/chat"]
        self.assertEqual((repo["status"], repo["cut"]), ("partial", ["mention"]))
        self.assertEqual(record["notes"]["mention_failures"], 1)
        with patch("swall.send._post", return_value="已发送") as post:
            _, record = self.run_scan()
        post.assert_called_once()
        self.assertEqual(post.call_args.args[3:6], (pin, TWO, ["Pal"]))
        self.assertEqual(record["repos"]["local/chat"]["status"], "ok")

    def test_sh6_mentions_skipped_at_once_take_no_budget(self):
        """提交不在分支上的 @ 提醒（例如放弃了的发送计划）立刻跳过，不占预算：排在它们后面的真提醒照样重试。"""
        self.run_scan()
        pin = self.reader.pin("main")
        with self.store.edit() as state:
            for index in range(6):
                stale = self.store.key("local/chat", f"20260101-01{index:02d}-旧.md", f"{index + 1:040x}")
                state["mention_retries"][stale] = ["Pal"]
            state["mention_retries"][self.store.key("local/chat", TWO, pin)] = ["Pal"]
        for path in ("fast", "full"):
            with self.subTest(path=path):
                if path == "full":
                    (self.writer.repo / f"{path}.txt").write_bytes(b"x")
                    self.publish()
                with patch("swall.send._post", return_value="已发送") as post:
                    # 已用 300 秒：按条数先分名额只有 (780 - 300) // 180 = 2 个，全给了排在前面的旧提醒
                    _, record = self.run_scan(started=lambda: self.tick(300))
                self.assertEqual([c.args[3:5] for c in post.call_args_list], [(pin, TWO)])
                moved = self.store.read()["repos"]["local/chat"]["last_sha"] != pin   # 快速路径不动 last_sha
                self.assertEqual(moved, path == "full")
                repo = record["repos"]["local/chat"]
                self.assertEqual((repo["status"], record["notes"]["budget_cut"]), ("ok", False))

    def test_sh7_over_budget_from_the_start_scans_the_first_repo_and_skips_the_rest(self):
        self.config["repos"].append(dict(self.repo, name="other", github="", path=str(self.writer.repo)))
        self.config.update(max_analyses_per_scan=5)   # 两个仓库共 4 封要分析：次数够用，第一次两个都是 ok
        _, record = self.run_scan()
        before = record["repos"]["other"]["last_ok"]
        self.tick(60)
        _, record = self.run_scan(started=lambda: self.tick(800))
        self.assertEqual(record["last_end"]["result"], "ok")
        self.assertTrue(record["notes"]["budget_cut"])
        group, other = record["repos"]["local/chat"], record["repos"]["other"]
        self.assertEqual((group["status"], group["last_ok"]), ("ok", self.clock))   # 第一步联网总是做
        self.assertEqual((other["status"], other["last_ok"], other["fail_streak"]), ("skipped", before, 0))

    def test_sh7_fetch_retries_stop_when_the_budget_runs_out(self):
        def offline(branch):
            self.tick(300)
            raise GitError(OFFLINE)

        with patch.object(Git, "fetch", side_effect=offline) as fetch:
            errors, record = self.run_scan()
        self.assertEqual(fetch.call_count, 2)   # 300+200 放得下；600+200 > 780，不再重试
        self.assertEqual(errors, [f"local/chat：{OFFLINE}"])
        self.assertEqual(record["last_end"]["result"], "repo_errors")
        self.assertTrue(record["notes"]["budget_cut"])
        self.assertEqual((record["repos"]["local/chat"]["status"], record["repos"]["local/chat"]["error"]["class"]),
                         ("error", "network"))

    def test_sh6_letters_left_by_the_analysis_count_make_the_repo_partial(self):
        """max_analyses_per_scan 用完、还有信没分析：这个仓库不是干净的 ok（设为 0 暂停分析时不算）。"""
        (self.inbox / THREE).write_bytes(LETTER.encode())
        self.publish()
        self.config.update(max_analyses_per_scan=0)
        _, record = self.run_scan()
        self.assertEqual(self.analyzer.call_count, 0)
        self.assertEqual((record["repos"]["local/chat"]["status"], record["notes"]["analysis_waiting"]), ("ok", 3))
        paused_ok = record["repos"]["local/chat"]["last_ok"]
        self.config.update(max_analyses_per_scan=2)
        self.tick(60)
        with patch.object(Git, "fetch", side_effect=GitError(OFFLINE)):
            _, record = self.run_scan()   # 先失败一次：之后的 partial 不再带着这次的 error
        self.assertEqual(record["repos"]["local/chat"]["error"]["class"], "network")
        self.tick(60)
        _, record = self.run_scan()
        self.assertEqual(self.analyzer.call_count, 2)
        self.assertEqual([n for n, i in sorted(self.pending().items()) if i["analysis_pending"]], [THREE])
        repo = record["repos"]["local/chat"]
        self.assertEqual((repo["status"], repo["cut"], repo["last_ok"]), ("partial", ["analysis_count"], paused_ok))
        self.assertNotIn("error", repo)
        self.assertEqual((record["last_end"]["result"], record["notes"]["budget_cut"]), ("ok", False))
        self.tick(60)
        _, record = self.run_scan()   # 下一次扫描接着分析剩下的那封
        self.assertEqual(self.analyzer.call_count, 3)
        self.assertEqual((record["repos"]["local/chat"]["status"], record["repos"]["local/chat"]["last_ok"]), ("ok", self.clock))

    def test_sh8_repos_are_scanned_least_recently_tried_first(self):
        self.config["repos"].append(dict(self.repo, name="other", github="", path=str(self.writer.repo)))
        self.run_scan()
        self.tick(60)
        self.run_scan(started=lambda: self.tick(800))   # other 被跳过，last_try 留在上一次
        self.tick(60)
        with patch("swall.scan.Git", wraps=Git) as made:
            _, record = self.run_scan()
        self.assertEqual([Path(c.args[0]).name for c in made.call_args_list], ["writer", "reader"])
        self.assertEqual({g: r["status"] for g, r in record["repos"].items()}, {"local/chat": "ok", "other": "ok"})
        with patch("swall.scan.Git", wraps=Git) as made:
            self.scan()   # 没有当前运行：按 config 的顺序（CN-3）
        self.assertEqual([Path(c.args[0]).name for c in made.call_args_list], ["reader", "writer"])

    def test_sh8_a_slowly_failing_repo_does_not_starve_the_others(self):
        """即使第一个群超时，另一个群也应在同一轮得到扫描机会。"""
        self.config["repos"].insert(0, dict(self.repo, name="other", github="", path=str(self.writer.repo)))
        real_fetch, real_ls_remote = Git.fetch, Git.remote_sha

        def fetch(git, branch, **kwargs):
            if git.repo.name == "writer":
                self.tick(180)
                raise GitError("Git 操作超时（fetch，180 秒）")
            self.tick(3)
            return real_fetch(git, branch, **kwargs)

        def ls_remote(git, branch):
            self.tick(2)
            return real_ls_remote(git, branch)

        runs = []
        with patch.object(Git, "fetch", fetch), patch.object(Git, "remote_sha", ls_remote):
            for index in range(4):
                if index == 2:   # group 扫过之后来了一封新信
                    (self.inbox / THREE).write_bytes(LETTER.encode())
                    self.publish()
                self.tick(60)
                with patch("swall.scan.Git", wraps=Git) as made:
                    _, record = self.run_scan()
                runs.append(([Path(c.args[0]).name for c in made.call_args_list],
                             {g: r["status"] for g, r in record["repos"].items()}))
        for order, statuses in runs:
            self.assertEqual((order, statuses), (["writer", "reader"], {"other": "error", "local/chat": "ok"}))
        self.assertIn(THREE, self.pending())
        self.assertFalse(record["notes"]["budget_cut"])


class SummaryTests(ScanHealthCase):
    def test_sh10_summary_counts_and_a_failing_summary(self):
        self.analyzer.side_effect = [(VALID, None), (None, "信件分析失败：超时")]
        _, record = self.run_scan()
        self.assertEqual(record["attention"], {"letters": 3, "warnings": 1, "handed_off": 0,
                                               "run": record["last_end"]["run"]})
        self.assertEqual(record["notes"], {"analysis_errors": 1, "analysis_error_text": "信件分析失败：超时",
                                           "analysis_waiting": 0, "explain_errors": 0, "status_errors": 0,
                                           "mention_failures": 0, "budget_cut": False, "hook_errors": []})
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        # Handed off to an AI and not marked as read: still waiting, and counted as such.
        one = self.store.item_key(self.pending()[ONE])
        handoff.add_records(self.store, [(one, handoff.new_record("codex", {"outcome": "prefilled"}, at=time.time()))])
        (self.writer.repo / "notes.txt").write_bytes(b"new")
        self.publish()
        self.change_analyzer.return_value = (None, "解读失败")
        pin = self.reader.pin("main")
        with self.store.edit() as state:
            state["mention_retries"][self.store.key("local/chat", TWO, pin)] = ["Pal"]
        with patch("swall.scan.retry_mentions"):
            _, record = self.run_scan()
        attention, notes = record["attention"], record["notes"]
        self.assertEqual(attention, {"letters": 3, "warnings": 1, "handed_off": 1, "run": record["last_end"]["run"]})
        self.assertEqual((notes["analysis_errors"], notes["explain_errors"], notes["mention_failures"]), (1, 1, 1))
        # 摘要出错：结果和扫描交付的东西不变，保留上次的摘要。
        for name in (ONE, TWO):
            self.store.finish(self.pending()[name], "marked_read")
        with patch("swall.scan._summary", side_effect=RuntimeError("摘要坏了")), patch("swall.scan.retry_mentions"):
            errors, record = self.run_scan()
        self.assertEqual((errors, record["last_end"]["result"]), ([], "ok"))
        self.assertEqual((record["attention"], record["notes"]), (attention, notes))
        self.assertNotEqual(record["attention"]["run"], record["last_end"]["run"])   # 读者看得出数字是旧的
        self.assertEqual(sorted(self.pending()), [BROKEN])
        self.assertIsNone(scanner._summary(Mock(snapshot=Mock(side_effect=OSError("state.json 坏了"))), []))


class ResultRuleTests(ScanHealthCase):
    def stale_handoff(self):
        """一张 8 天前的交接单，删除时被拒（交接单清理失败，scan.py 的循环之外）。"""
        handoff = self.data / "handoff"
        handoff.mkdir(parents=True)
        path = handoff / ("0" * 24 + ".md")
        path.write_text("旧交接单", encoding="utf-8")
        old = time.time() - 8 * 24 * 3600
        os.utime(path, (old, old))
        real = Path.unlink

        def unlink(self_, missing_ok=False):
            if self_.name == path.name:
                raise PermissionError(errno.EACCES, "拒绝访问")
            return real(self_, missing_ok=missing_ok)

        return patch.object(Path, "unlink", unlink)

    def test_finish_before_unlock_and_delayed_cleanup_preserves_new_failure(self):
        for write_ok in (True, False):
            with self.subTest(write_ok=write_ok):
                old = self.begin()
                observed = []
                release = FileLock.__exit__

                def unlock(lock, *args):
                    if lock.path == self.data.resolve() / "scan.lock":
                        observed.append(self.health().get("last_end", {}).get("run"))
                    return release(lock, *args)

                with patch.object(FileLock, "__exit__", unlock), contextlib.ExitStack() as patches:
                    if not write_ok:
                        patches.enter_context(patch.object(health, "write", return_value=False))
                    self.assertEqual(self.scan(), [])
                self.assertEqual(len(observed), 1)
                self.assertEqual(observed[0] == old.id, write_ok)
                self.tick(60)
                with patch.object(Git, "remote_sha", side_effect=GitError(OFFLINE)), \
                        patch.object(Git, "fetch", side_effect=GitError(OFFLINE)):
                    errors, newer = self.run_scan()
                self.assertTrue(errors)
                self.finish(old, code=0)
                saved = self.health()
                self.assertNotIn(old.id, saved["open"])
                for field in ("last_end", "repos", "streak", "notes", "attention"):
                    self.assertEqual(saved[field], newer[field])
                self.assertGreaterEqual(saved["repos"]["local/chat"]["fail_streak"], 1)

    def test_checked_sha_advances_only_after_letters_are_queued(self):
        self.run_scan()
        checked = self.reader.pin("main")
        (self.inbox / THREE).write_bytes(LETTER.encode())
        self.publish()
        with patch.object(self.store, "put", side_effect=OSError("写入失败")):
            errors, record = self.run_scan()
        self.assertTrue(errors)
        saved = self.store.read()["repos"]["local/chat"]
        self.assertTrue(saved["scan_incomplete"])
        self.assertEqual((saved["last_sha"], saved["checked_sha"]), (self.reader.pin("main"), checked))
        self.assertNotEqual(saved["last_sha"], checked)
        self.assertEqual(record["repos"]["local/chat"]["behind_streak"], 1)
        self.run_scan()
        saved = self.store.read()["repos"]["local/chat"]
        self.assertEqual(saved["checked_sha"], saved["last_sha"])
        self.assertNotIn("scan_incomplete", saved)
        self.assertIn(THREE, self.pending())

    def test_ui_child_crash_is_reported_and_retried(self):
        from swall import verdict
        child = Mock()
        child.wait.side_effect = [1, subprocess.TimeoutExpired("ui", 1)]

        def launch(focus):
            with patch.object(desktop, "launch_review", return_value=child):
                return scanner.launch_ui(focus)

        self.launch = launch
        _, first = self.run_scan()
        self.assertIn("UI_BROKEN", verdict.evaluate(first, self.clock, 0, alive=lambda _: False).codes())
        self.assertNotIn("last_ui_launch", self.store.read())
        _, second = self.run_scan()
        self.assertEqual(child.wait.call_count, 2)
        self.assertNotIn("UI_BROKEN", verdict.evaluate(second, self.clock, 0, alive=lambda _: False).codes())
        self.assertIn("last_ui_launch", self.store.read())

    @patch("sys.platform", "darwin")
    def test_a_scan_by_hand_shows_nothing_while_dot_bridge_is_closed_and_the_next_start_does(self):
        self.launch = scanner.launch_ui
        write_json(self.store.data / "tray.json", dict(session="s", last_check=health.now(), sign_in=running.sign_in(), left="quit"))
        with patch.object(desktop, "ROOT", self.store.data.parent), patch.object(desktop, "launch") as started:
            for window in (contextlib.nullcontext(), FileLock(self.store.data / "ui.lock", None)):   # quit, still finishing
                with window:
                    errors, record = self.run_scan()
                self.assertEqual(errors, [])
                self.assertEqual(record["last_end"]["result"], "ok")
                self.assertIn(ONE, self.pending())
                started.assert_not_called()
                self.assertFalse((self.store.data / "ui-requests").exists())
                self.assertNotIn("last_ui_launch", self.store.read())
            app.running(self, self.store.data)                   # opened again
            (self.store.data / "tray.json").unlink()
            started.return_value.wait.return_value = 0
            self.run_scan()
            started.assert_called_once()
            self.assertIn("last_ui_launch", self.store.read())

    def test_quitting_during_a_scan_leaves_the_rest_for_the_next_start(self):
        self.config.update(max_analyses_per_scan=5)
        self.config["repos"].append(dict(self.repo, name="second", github="local/second"))
        quit_ = []

        def analyzed(*args, **kwargs):
            quit_.append(True)                                   # the user quits during the first analysis
            return VALID, None

        self.analyzer.side_effect = analyzed
        with patch("swall.bridgeupgrade.auto_upgrade") as upgrade, patch("swall.updates.check") as check, \
                patch("swall.invites.follow_up") as follow_up, patch("swall.outbox.drain_group") as drain, \
                patch("swall.scan.retry_mentions", side_effect=lambda *a, refresh=None: list(a[6])) as mentions:
            begin = self.begin
            with patch.object(self, "begin", side_effect=lambda: self.quits(begin(), quit_)):
                errors, record = self.run_scan()
            self.assertEqual(errors, [])
            self.assertEqual(self.analyzer.call_count, 1)        # what was being done is finished
            for never in (upgrade, check, follow_up, drain, self.launch):
                never.assert_not_called()
            if sys.platform == "win32":
                self.assertEqual(record["last_end"]["result"], "terminated")
                self.assertEqual(record["last_end"]["reason"], "quit")
            else:
                self.assertEqual(record["last_end"]["result"], "ok")
            self.assertFalse(record["notes"]["budget_cut"])
            self.assertEqual([record["repos"][name]["status"] for name in ("local/chat", "local/second")],
                             ["partial", "skipped"])
            self.assertEqual(self.pending()[TWO]["analysis_pending"], True)
            self.assertNotIn("last_ui_launch", self.store.read())
            self.analyzer.side_effect = None
            self.tick(60)
            errors, record = self.run_scan()                     # opened again
            self.assertEqual(errors, [])
            self.assertGreater(self.analyzer.call_count, 1)
            self.launch.assert_called_once()                     # now it is shown
            for now in (upgrade, check, follow_up):
                now.assert_called()
            self.assertFalse(self.pending()[TWO].get("analysis_pending"))

    @staticmethod
    def quits(run, quit_):
        run.quit = lambda: bool(quit_)
        return run

    def test_a_scan_run_by_hand_is_not_cut_short(self):
        self.assertIsNone(self.begin().quit)
        self.assertIs(health.quitting(), False)
        self.assertTrue(scanner._may("analysis", 1))
        self.assertIs(scanner._quitting(), False)

    def test_sh13_handoff_cleanup_failure_with_every_repo_ok_is_a_failed_run(self):
        with self.stale_handoff():
            errors, record = self.run_scan()
        self.assertEqual(len(errors), 1)
        self.assertIn("清理交接单", errors[0])
        self.assertEqual(record["last_end"]["result"], "failed")
        self.assertIn("清理交接单", record["last_end"]["error"]["text"])
        self.assertEqual(record["streak"]["failed"], 1)
        self.assertEqual(record["repos"]["local/chat"]["status"], "ok")   # 仓库本身没问题

    def test_sh14_handoff_cleanup_failure_and_a_failed_repo_is_still_a_failed_run(self):
        self.config["repos"].append(dict(self.repo, name="gone", github="", path=str(self.folder / "missing")))
        errors, record = self.run_scan()   # 正对照：只有仓库失败 → repo_errors
        self.assertEqual((len(errors), record["last_end"]["result"]), (1, "repo_errors"))
        with self.stale_handoff():
            errors, record = self.run_scan()
        self.assertEqual((len(errors), record["last_end"]["result"]), (2, "failed"))
        repos = record["repos"]
        self.assertEqual(repos["local/chat"]["status"], "ok")
        gone = repos["gone"]
        self.assertEqual((gone["status"], gone["error"]["class"], gone["fail_streak"]), ("error", "other", 2))

    def test_sh15_repo_error_from_a_full_disk_is_class_disk(self):
        with patch("swall.scan.Git", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            errors, record = self.run_scan()
        self.assertEqual(len(errors), 1)
        self.assertEqual(record["last_end"]["result"], "repo_errors")
        repo = record["repos"]["local/chat"]
        self.assertEqual((repo["status"], repo["error"]["class"], repo["behind_streak"]), ("error", "disk", 0))


class HookFailureTests(ScanHealthCase):
    """钩子出错绝不往扫描里抛，也不改变扫描交付的东西；这次的结果不算 ok（A2 要求 1、3）。"""

    def twin(self):
        """同一个种子的另一份副本：对照组。"""
        folder = self.folder / "twin"
        shutil.copytree(self.seed, folder)
        for name in self.clone_names:
            Git(folder / name).run("remote", "set-url", "origin", str(folder / "origin.git"))
        repos = [dict(r, path=str(folder / Path(r["path"]).name)) for r in self.config["repos"]]
        config, store = dict(self.config, repos=repos), Store(folder / "data")
        confirm_backend(config, store.data)
        return config, store

    def delivered(self, store):
        state, pending = store.snapshot()
        items = [(i["repo"], i["filename"], i["analysis"], i["analysis_pending"], i["format_error"], i["pinned"])
                 for i in pending]
        return items, {g: r.get("pending_warnings", []) for g, r in state["repos"].items()}

    def test_order_hook_must_return_each_configured_repo_once(self):
        self.config["repos"].append(dict(self.repo, name="other", github="", path=str(self.writer.repo)))
        for indices in ([], [1], [1, 1]):
            with self.subTest(indices=indices), \
                    patch.object(health, "order_repos", side_effect=lambda repos: [repos[i] for i in indices]), \
                    patch.object(health, "repo_begin", wraps=health.repo_begin) as begin:
                errors, record = self.run_scan()
                self.assertEqual(errors, [])
                self.assertEqual([call.args[0] for call in begin.call_args_list], ["local/chat", "other"])
                self.assertIn("order_repos", record["notes"]["hook_errors"])

    def test_failing_hooks_change_nothing_the_scan_delivers(self):
        self.config["repos"].append(dict(self.repo, name="other", github="", path=str(self.writer.repo)))
        real_fetch = Git.fetch

        def fetch(git, branch, **kwargs):   # other 断网，group 照常
            if git.repo.name == "writer":
                raise GitError(OFFLINE)
            return real_fetch(git, branch, **kwargs)

        broken = RuntimeError("钩子坏了")
        pin = self.reader.pin("main")
        key = self.store.key("local/chat", TWO, pin)
        gh = Mock(return_value=b"{}")
        with patch.object(Git, "fetch", fetch), patch("swall.send.gh_command", return_value=("gh", gh)):
            config, store = self.twin()
            for target in (store, self.store):
                with target.edit() as state:
                    state["mention_retries"][key] = ["Pal"]
            expected = self.scan(config, store)   # 对照：没有当前运行
            gh.assert_called_once()
            expected_call = gh.call_args
            gh.reset_mock()
            launched = self.launch.call_count
            with patch.object(health, "_elapsed", side_effect=broken), \
                    patch.object(health, "_order_key", side_effect=broken), \
                    patch.object(health, "classify", side_effect=broken), \
                    patch.object(health, "note_locked", side_effect=broken):
                errors, record = self.run_scan()
        self.assertEqual(errors, expected)
        self.assertEqual(expected, [f"other：{OFFLINE}"])
        self.assertEqual(self.delivered(self.store), self.delivered(store))
        self.assertEqual(self.launch.call_count, 2 * launched)
        gh.assert_called_once()
        self.assertEqual(gh.call_args, expected_call)
        command = gh.call_args.args[0]
        self.assertEqual(command[:4], ["gh", "api", f"repos/local/chat/commits/{pin}/comments", "-f"])
        recipients = [word for word in command[4].removeprefix("body=").split() if word.startswith("@")]
        self.assertEqual(recipients, ["@Pal"])
        for target in (store, self.store):
            state = target.read()
            self.assertEqual(state["mentions"][key], "sent")
            self.assertNotIn(key, state["mention_retries"])
        # repo_error 没记下 other 的失败：scan 报的错比记下的多 → failed（COV-5），钩子名记在 notes 里。
        self.assertEqual(record["last_end"]["result"], "failed")
        self.assertLessEqual({"allows", "order_repos", "repo_error", "note_locked"},
                             set(record["notes"]["hook_errors"]))
        self.assertEqual({g: r["status"] for g, r in record["repos"].items()},
                         {"local/chat": "unknown", "other": "unknown"})
        self.assertFalse(any("last_ok" in r for r in record["repos"].values()))

    def test_scan_without_a_run_does_no_extra_work(self):
        self.config["repos"].append(dict(self.repo, name="gone", github="", path=str(self.folder / "missing")))
        with patch("swall.scan._behind") as behind, patch("swall.scan._summary") as summary:
            errors = self.scan()
        self.assertEqual(len(errors), 1)
        behind.assert_not_called()    # 没有当前运行：不为 behind 多跑 git
        summary.assert_not_called()   # 也不为摘要多读 state.json
        run = self.begin()   # 正对照：有当前运行时两者都用上
        with patch("swall.scan._behind", return_value=False) as behind, \
                patch("swall.scan._summary", return_value=None) as summary:
            self.scan()
        behind.assert_called_once()
        summary.assert_called_once()
        self.finish(run, code=1)

    def test_scan_py_still_imports_and_scans_when_health_cannot_be_imported(self):
        saved = swall.health
        del swall.health   # 否则 from . import health 直接拿包上的属性，不经过 sys.modules
        try:
            with patch.dict(sys.modules, {"swall.health": None}):
                spec = importlib.util.spec_from_file_location("swall._scan_without_health", scanner.__file__)
                probe = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(probe)
        finally:
            swall.health = saved
        self.assertIsNone(probe.health)
        config, store = self.twin()
        expected = self.scan(config, store)
        run = self.begin()   # 即使 health 那边有当前运行，扫描也看不到它
        errors = probe.scan(self.config, self.store, analyzer=self.analyzer, change_analyzer=self.change_analyzer,
                            launch=self.launch, sleep=lambda _: None)
        self.assertEqual(errors, expected)
        self.assertEqual(self.delivered(self.store), self.delivered(store))
        self.assertEqual((run.repos, run.configured, run.locked, run.loop_done, run.hook_errors),
                         ({}, None, None, False, []))
        self.finish(run, code=0)


class FinishRuleTests(HookCase):
    def test_a_hook_failure_means_the_run_is_not_ok(self):
        for broken in (True, False):
            with self.subTest(broken=broken):
                run = self.begin()
                health.note_repos([{"name": "g"}])
                self.assertTrue(health.repo_begin("g"))
                if broken:
                    with patch.object(health, "_elapsed", side_effect=RuntimeError("坏了")):
                        self.assertTrue(health.allows("analysis", 10))   # 出错时放行，扫描照旧
                else:
                    self.assertTrue(health.allows("analysis", 10))
                health.repos_done()
                self.finish(run, code=0)
                record = self.health()
                end, repo = record["last_end"], record["repos"]["g"]
                if broken:
                    self.assertEqual(end["result"], "failed")
                    self.assertIn("安全墙状态记录出错（allows）", end["error"]["text"])
                    self.assertEqual(record["notes"]["hook_errors"], ["allows"])
                    self.assertEqual(repo["status"], "unknown")
                    self.assertNotIn("last_ok", repo)
                else:   # 正对照
                    self.assertEqual((end["result"], repo["status"], repo["last_ok"]), ("ok", "ok", self.clock))
                self.tick(60)

    def test_a_merge_failure_keeps_the_previous_repos(self):
        run = self.begin()
        health.note_repos([{"name": "g"}])
        health.repo_begin("g")
        self.finish(run, code=0)
        before = self.health()["repos"]
        self.tick(60)
        run = self.begin()
        health.note_repos([{"name": "g"}])
        health.repo_begin("g")
        with patch.object(health, "_facts", side_effect=RuntimeError("合并坏了")):
            self.finish(run, code=0)
        record = self.health()
        self.assertEqual(record["repos"], before)
        self.assertEqual(record["last_end"]["result"], "failed")
        self.assertIn("finish", record["last_end"]["error"]["text"])
        self.assertEqual(record["open"], {})

    def test_sh5_abnormal_end_leaves_the_last_started_repo_unfinished(self):
        """仓库循环没走完（没调到 repos_done）时最后开始的仓库是 unfinished，不管结果是什么；走完了就照实记。"""
        timeout = subprocess.TimeoutExpired(["claude"], 180)
        cases = [(dict(exc=KeyError("k")), False, "crash"), (dict(exc=SystemExit(143)), False, "terminated"),
                 (dict(exc=SystemExit(2)), False, "failed"), (dict(code=0, busy=True), False, "lock_lost"),
                 (dict(code=1, failure=timeout), False, "failed"),   # main() 的处理分支接住的异常
                 (dict(exc=SystemExit(1)), False, "failed"), (dict(code=0), False, "ok"),
                 (dict(code=0), True, "ok"), (dict(exc=SystemExit(143)), True, "terminated")]
        for kwargs, done, result in cases:
            with self.subTest(kwargs=kwargs, done=done):
                busy, failure = kwargs.pop("busy", False), kwargs.pop("failure", None)
                run = self.begin()
                health.note_locked()
                health.note_repos([{"name": n} for n in ("a", "b", "c")])
                health.repo_begin("a")
                health.repo_begin("b")
                if busy:
                    health.note_busy()
                if failure:
                    health.note_failure("run", failure)
                if done:
                    health.repos_done()
                self.finish(run, **kwargs)
                record = self.health()
                self.assertEqual(record["last_end"]["result"], result)
                statuses = {g: r["status"] for g, r in record["repos"].items()}
                self.assertEqual(statuses, {"a": "ok", "b": "ok" if done else "unfinished", "c": "not_run"})
                self.assertEqual("last_ok" in record["repos"]["b"], done)
                self.tick(60)
                (self.data / "health.json").unlink()


class LocaleTests(ScanHealthCase):
    def test_sh12_fetch_ls_remote_and_diff_run_in_the_c_locale(self):
        seen = []
        real = gitio.toolrun._run_tree

        def spy(command, *args, **kwargs):
            seen.append((subcommand(command), (kwargs.get("env") or {}).get("LC_ALL")))
            return real(command, *args, **kwargs)

        with patch.dict(os.environ, {"LC_ALL": "zh_CN.UTF-8"}), patch("swall.toolrun._run_tree", spy):
            self.reader.fetch("main")
            self.reader.remote_sha("main")
            pin = self.reader.pin("main")
            self.reader.diff_modes(pin, pin)
            self.reader.run("push", "--dry-run", "origin", f"{pin}:refs/heads/main")
        locales = dict(seen)
        self.assertEqual({k: locales[k] for k in ("fetch", "ls-remote", "push", "diff", "rev-parse")},
                         {"fetch": "C", "ls-remote": "C", "push": "C", "diff": "C", "rev-parse": "zh_CN.UTF-8"})

    def chinese_scenario(self, env):
        """第一次扫描并确认后，再推一个提交，然后改写历史（强推）：一封中文名的信和一个中文名的普通文件。

        changes_since 因此走 git diff --raw -z（两端不是祖先关系），changes.prepare 也对这个中文路径取 diff。"""
        self.run_scan()
        self.assertEqual(self.ack(self.reader.pin("main")), 0)
        (self.inbox / THREE).write_bytes(LETTER.encode())
        self.publish()
        self.run_scan()
        self.writer.run("reset", "--hard", "HEAD~1")
        (self.inbox / CHINESE).write_bytes(LETTER.encode())
        doc = self.writer.repo / DOC
        doc.parent.mkdir()
        doc.write_bytes("中文内容\n".encode())
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "改写")
        self.writer.run("push", "--force", "origin", "main")
        seen = []
        real_run, real_prefix = gitio.toolrun._run_tree, gitio._read_prefix

        def spy_run(command, *args, **kwargs):
            seen.append((subcommand(command), (kwargs.get("env") or {}).get("LC_ALL"), command))
            return real_run(command, *args, **kwargs)

        def spy_prefix(command, env_, limit, timeout):
            seen.append((subcommand(command), env_.get("LC_ALL"), command))
            return real_prefix(command, env_, limit, timeout)

        with patch.dict(os.environ, env), patch("swall.toolrun._run_tree", spy_run), \
                patch("swall.gitio._read_prefix", spy_prefix):
            errors, record = self.run_scan()
        self.assertEqual(errors, [])
        self.assertEqual((record["last_end"]["result"], record["repos"]["local/chat"]["status"]), ("ok", "ok"))
        item = self.pending()[CHINESE]
        self.assertEqual((item["raw"], item["format_error"]), (LETTER, None))
        self.assertNotIn(THREE, self.pending())
        state = self.store.read()["repos"]["local/chat"]
        self.assertEqual(state["pending_warnings"], [DOC])
        entry = state["warning_changes"][DOC]
        diff = read_json(self.data / "changes" / changes._digest("local/chat") / entry["diff_id"])
        self.assertIsNone(diff["diff_note"])
        self.assertIn(f"diff --git a/{DOC} b/{DOC}", [row["text"] for row in diff["diff"]])
        self.assertIn({"kind": "add", "text": "中文内容"}, diff["diff"])
        for name in ("fetch", "ls-remote", "diff"):
            with self.subTest(command=name):
                runs = [(locale, command) for sub, locale, command in seen if sub == name]
                self.assertTrue(runs)
                self.assertTrue(all(locale == "C" for locale, _ in runs))
        diffs = [command for sub, _, command in seen if sub == "diff"]
        self.assertTrue(any("--raw" in command for command in diffs))   # changes_since 的 diff -z
        self.assertTrue(any(DOC in command for command in diffs))       # collect_diff 的参数里就是中文路径

    def test_sh16_chinese_names_survive_lc_all_c_on_diff_fetch_and_ls_remote(self):
        self.chinese_scenario({})

    def test_sh16_chinese_names_with_every_git_command_in_the_c_locale(self):
        self.chinese_scenario({"LC_ALL": "C", "LANG": "C"})


if __name__ == "__main__":
    unittest.main()
