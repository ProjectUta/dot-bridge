"""main.py session-report：最前面是安全墙那一行，出什么错都打到 stdout、以 0 退出（A3；M3、F27、W4、COV-1）。

Claude Code 只在钩子以 0 退出时把 stdout 交给 AI：本体坏了、config.json 坏了、别的模块坏了的时候，AI 最需要看到
这些。测试用的仓库都在本机（git_fixture），不联网。

0b（SC1–SC26；SC25、SC26 在 ReportTests）：只报 --repo 那个项目，别的项目一个字都不提；会话里只有固定类别、时间和
次数，不带任何原文（原文在 main.py health）；认不出项目时不说“正常”；整份报告不超过 main.REPORT_MAX（按打印出来的
样子算）（MP C.3、C.3a）。"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import main as tool
from swall import handoff, health, i18n, scan, verdict
from swall.state import Store
from tests.git_fixture import RepositoryFixture
from tests.helpers import app, proc
from tests.helpers.scenarios import NETWORK_TEXT, REPO, _repo_error, ago, healthy

ROSTER = "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| Me | PC |\n| Pal | Mac |\n"
LETTER = "---\nfrom: Pal\nto: Me\ntype: 提问\n---\n问题\n## 已读确认\n- [ ] Me\n"
ONE = "20260101-0001-一.md"
TWO = "20260101-0002-二.md"
NETWORK_LINE = ("[bridge] 安全墙拉不到 GitHub，但这个会话拉到了安全墙还没检查过的新提交：两边的网络设置不同（代理？）。"
                "修好之前，新信没有经过安全墙。")
EOF_TEXT = "Git 操作失败（fetch）：fatal: early EOF"
UNCHECKED = ("安全墙拉不到 GitHub", "但这个会话拉到了安全墙还没检查过的新提交")
HM = r"(\d\d-\d\d )?\d\d:\d\d"   # 本地时间；不是今天时带日期
# 认不出这个文件夹是哪个登记项目（没登记、没给 --repo、config.json 读不出）：本体没有红色时也不说“正常”（0b）
UNSCOPED = "[bridge] 安全墙：本体在正常运行；没认出这个文件夹是哪个登记项目"
UNSCOPED_LINE = UNSCOPED + "（或 config.json 读不出），项目的状态运行 main.py health 查看。"
ALPHA, BRAVO = "Alpha", "Bravocanary"   # 0b 的两个登记项目：报告给 Alpha，Bravocanary 是别的项目
PATH_TEXT = "X:\\Users\\canary x\\data"   # 带空格的假本机路径：标志词 canary 在会话里一个字都不该出现
SPACED = "X:\\Users\\x canary\\data"   # 同上，标志词在空格后
MAIL = "canary@example.invalid"


def run_entry(args, **kwargs):
    """在进程里跑 main.entry；返回 (退出码, stdout 的行, stderr)。"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = tool.entry(args, **kwargs)
    return code, out.getvalue().splitlines(), err.getvalue()


class ReportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.tray_lock = app.running(self, self.data)
        self.checkout = self.root / "checkout"
        self.checkout.mkdir()
        self.elsewhere = self.root / "elsewhere"
        self.config = dict(repos=[dict(name=REPO, branch="main", github="", me="Me", path=str(self.checkout))],
                           max_letter_bytes=512, max_analyses_per_scan=1, analysis_timeout_sec=60,
                           claude_path=sys.executable, gh_path="unused")

    def put(self, name, value):
        self.assertTrue(health.write(self.data / name, value))

    def report(self, *args, **kwargs):
        return run_entry(["session-report", *args], data=self.data, **kwargs)

    def test_sr1_broken_config_prints_the_safety_wall_line_first_and_exits_0(self):
        config = self.root / "config.json"
        for label, text, body in (("坏的 JSON", "{", healthy(health.now())), ("没有 config.json", None, healthy(health.now())),
                                  ("本体停了", "{", healthy(health.now(), start=health.T_STALE + 100, end=health.T_STALE + 95))):
            with self.subTest(label):
                self.put(health.HEALTH, body)
                if text is None:
                    config.unlink(missing_ok=True)
                else:
                    config.write_text(text, encoding="utf-8")
                with patch.object(tool, "ROOT", self.root):   # load_config 读这里的 config.json
                    code, lines, err = self.report("--repo", str(self.checkout))
                self.assertEqual(code, 0)
                first = "[bridge] 安全墙异常：" if label == "本体停了" else UNSCOPED   # config 读不出：认不出项目
                self.assertTrue(lines[0].startswith(first), lines)
                self.assertEqual(len(lines), 2, lines)
                self.assertTrue(lines[1].startswith("[bridge] 会话报告出错："), lines)
                self.assertEqual(err, "")

    def test_sr2_repo_not_configured_or_argument_missing(self):
        self.put(health.HEALTH, healthy(health.now()))
        code, lines, err = self.report("--repo", str(self.elsewhere), config=self.config, store=Store(self.data))
        self.assertEqual(code, 0)
        self.assertTrue(lines[0].startswith(UNSCOPED), lines)
        self.assertEqual(lines[1:], ["[bridge] 会话报告出错：该仓库路径未在 config.json 中配置"])
        self.assertEqual(err, "")
        code, lines, err = self.report(config=self.config, store=Store(self.data))   # 少了 --repo
        self.assertEqual(code, 0)
        self.assertTrue(lines[0].startswith(UNSCOPED), lines)
        self.assertEqual(lines[1:], ["[bridge] 会话报告出错：命令或参数无效（退出码 2）"])
        self.assertIn("用法", err)
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), [health.HEALTH, health.TRAY_LOCK])   # 什么都没写

    def test_sr3_verdict_failing_says_cannot_read_and_the_rest_still_runs(self):
        self.put(health.HEALTH, healthy(health.now()))
        for target, name in ((verdict, "report_lines"), (health, "now"), (verdict, "one_shot")):
            with self.subTest(name=name), patch.object(target, name, side_effect=RuntimeError("判定坏了")):
                code, lines, _ = self.report("--repo", str(self.elsewhere), config=self.config, store=Store(self.data))
                self.assertEqual(code, 0)
                self.assertEqual(lines, ["[bridge] 安全墙：状态读不出。",
                                         "[bridge] 会话报告出错：该仓库路径未在 config.json 中配置"])
        # 托盘那几行出错：安全墙那一行照样在最前（会话里不带原文；没登记的目录：认不出项目，不说正常）
        with patch.object(verdict, "tray_status", side_effect=RuntimeError("托盘坏了")):
            code, lines, _ = self.report("--repo", str(self.elsewhere), config=self.config, store=Store(self.data))
        self.assertEqual(code, 0)
        self.assertTrue(lines[0].startswith(UNSCOPED), lines)
        self.assertEqual(lines[1], "[bridge] 托盘状态读不出。")
        # 判定给出的行不对（None、空、不是字符串、第一行不是安全墙那一行）：同样说状态读不出
        for value in (None, [], [1], ["[bridge] 别的", "[bridge] 安全墙：正常"]):
            with self.subTest(value=value), patch.object(verdict, "report_lines", return_value=value):
                code, lines, _ = self.report("--repo", str(self.elsewhere), config=self.config, store=Store(self.data))
                self.assertEqual(code, 0)
                self.assertEqual(lines[0], "[bridge] 安全墙：状态读不出。")
                self.assertEqual(lines[1:], ["[bridge] 会话报告出错：该仓库路径未在 config.json 中配置"])

    def test_first_line_is_flushed_before_unencodable_details(self):
        data = io.BytesIO()
        stream = io.TextIOWrapper(data, encoding="utf-8", errors="strict")
        first = "[bridge] 安全墙：正常。"
        with patch.object(verdict, "report_lines", return_value=[first, "详情\ud800"]), \
                patch.object(tool, "main", return_value=0), contextlib.redirect_stdout(stream), \
                patch.object(tool, "_say", wraps=tool._say) as say:
            code = tool.entry(["session-report", "--repo", str(self.checkout)], data=self.data, config=self.config)
        self.assertEqual(code, 0)
        self.assertEqual(say.call_args_list[0].args, (first,))
        self.assertEqual(data.getvalue().decode().splitlines(), [first, r"详情\ud800"])

    def test_sr3_a_bad_later_line_does_not_cost_the_first_line(self):
        # 只验首行；后面某一行坏了（不是字符串）只丢那一行，已经算好的首行和暂停行照样打印
        first, pause = "[bridge] 安全墙：正常，上次扫描 15:42。", "[bridge] 提醒暂停到 18:00（托盘里设的）。"
        with patch.object(verdict, "report_lines", return_value=[first, None, pause]):
            code, lines, _ = self.report("--repo", str(self.elsewhere), config=self.config, store=Store(self.data))
        self.assertEqual(code, 0)
        self.assertEqual(lines, [first, pause, "[bridge] 会话报告出错：该仓库路径未在 config.json 中配置"])

    def test_utf8_stdio_switches_strict_utf8_streams_and_skips_odd_ones(self):
        # 已经是 UTF-8 但 errors=strict 的管道（Mac，或 Windows 用 UTF-8 代码页）也要换成 backslashreplace；
        # 没有 reconfigure 的流跳过，不在 entry() 之前就抛出（那样 SessionStart 钩子一行都没有）
        class Odd:   # 有编码名、没有 reconfigure
            encoding = "cp932"

            def write(self, text):
                return len(text)

            def flush(self):
                pass

        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
        err = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
        with patch.object(sys, "stdout", out), patch.object(sys, "stderr", err):
            tool.utf8_stdio()
        self.assertEqual((out.encoding, out.errors, err.errors), ("utf-8", "backslashreplace", "backslashreplace"))
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
        with patch.object(sys, "stdout", out), patch.object(sys, "stderr", Odd()):
            tool.utf8_stdio()
        self.assertEqual(out.errors, "backslashreplace")
        with patch.object(sys, "stdout", None), patch.object(sys, "stderr", None):   # pythonw：没有控制台
            tool.utf8_stdio()

    def caught_report(self):
        """没配置的仓库的报告；SystemExit、KeyboardInterrupt 漏出来时算这个测试失败，不停掉整个测试。"""
        try:
            return self.report("--repo", str(self.elsewhere), config=self.config, store=Store(self.data))
        except (SystemExit, KeyboardInterrupt) as e:
            self.fail(f"{type(e).__name__} 漏出来了")

    def test_sr3_system_exit_and_keyboard_interrupt_are_caught_too(self):
        # 模块坏了时导入也可能抛 SystemExit 或 KeyboardInterrupt：钩子照样以 0 退出，安全墙那一行照样在最前
        self.put(health.HEALTH, healthy(health.now()))
        for error, text in ((SystemExit(4), "程序退出（退出码 4）"), (KeyboardInterrupt(), "运行被中断")):
            with self.subTest(error=type(error).__name__):
                with patch.object(verdict, "report_lines", side_effect=error):
                    code, lines, _ = self.caught_report()
                self.assertEqual(code, 0)
                self.assertEqual(lines, ["[bridge] 安全墙：状态读不出。",
                                         "[bridge] 会话报告出错：该仓库路径未在 config.json 中配置"])
                # 参数是对的、main() 里才退出：照原样说，不说“命令或参数无效”
                with patch.object(tool, "main", side_effect=error):
                    code, lines, _ = self.caught_report()
                self.assertEqual(code, 0)
                self.assertTrue(lines[0].startswith(UNSCOPED), lines)
                self.assertEqual(lines[1:], [f"[bridge] 会话报告出错：{text}"])

    def test_first_line_when_closed_for_both_repository_scopes(self):
        self.tray_lock.close()
        self.put("tray.json", {"left": "quit", "last_check": health.now()})
        for scope in ("bridge", "whole"):
            with self.subTest(scope=scope), patch.object(tool, "main", return_value=0):
                repo = self.config["repos"][0]
                if scope == "bridge":
                    repo["scope"] = scope
                else:
                    repo.pop("scope", None)
                code, lines, _ = self.report("--repo", str(self.checkout), config=self.config, store=Store(self.data))
                self.assertEqual(code, 0)
                self.assertIn("Dot Bridge 未运行", lines[0])

    def test_sr4_pause_line_and_not_running_first_line(self):
        now = health.now()
        self.put(health.HEALTH, healthy(now))
        until = now["wall"] + 3600
        self.put("tray.json", {"schema": 1, "pause_until_wall": until, "last_check": ago(now, 1200),
                               "anchor": ago(now, 5000)})
        code, lines, _ = self.report("--repo", str(self.elsewhere), config=self.config, store=Store(self.data))
        self.assertEqual(code, 0)
        pause = f"[bridge] 提醒暂停到 {verdict._hm(until, now)}（托盘里设的）。"
        error = "[bridge] 会话报告出错：该仓库路径未在 config.json 中配置"
        self.assertTrue(lines[0].startswith(UNSCOPED), lines)
        self.assertEqual(lines[1:], [verdict.tray_text(verdict.Finding("STUCK", "hint")).join(("[bridge] ", "。")),
                                     pause, error])
        self.tray_lock.close()   # 没在运行：首行说这件事和怎么打开，别的不变
        code, lines, _ = self.report("--repo", str(self.elsewhere), config=self.config, store=Store(self.data))
        self.assertEqual((code, lines[1:]), (0, [pause, error]))
        self.assertTrue(lines[0].startswith("[bridge] 安全墙：Dot Bridge 未运行（"), lines)
        self.assertIn("新信和仓库改动没有经过检查", lines[0])
        self.assertIn("打开 Dot Bridge", lines[0])

    def copy_tool(self):
        """main.py 和 swall/ 的副本，带有效的 config.json 和新鲜的 data/health.json。"""
        copy = self.root / "tool"
        shutil.copytree(health.ROOT / "swall", copy / "swall", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(health.ROOT / "main.py", copy / "main.py")
        config = json.loads((health.ROOT / "config.example.json").read_text(encoding="utf-8-sig"))
        (copy / "config.json").write_text(json.dumps(config), encoding="utf-8")
        (copy / "data").mkdir()
        app.running(self, copy / "data")
        self.assertTrue(health.write(copy / "data" / health.HEALTH, healthy(health.now())))
        return copy

    def run_copy(self, copy, name):
        out = self.root / f"{name}.out"
        code = proc.run_bounded([*proc.PYTHON, copy / "main.py", "session-report", "--repo", self.checkout], 60, out,
                                cwd=self.root)
        text = out.read_text(encoding="utf-8", errors="replace")
        return code, text.splitlines(), text

    def test_sr5_broken_modules_in_a_copy_still_give_the_line_and_exit_0(self):
        # 示例配置没有登记 self.checkout，报告应提示认不出项目。
        copy = self.copy_tool()
        code, lines, text = self.run_copy(copy, "control")   # 正对照：副本本身是好的
        self.assertEqual(code, 0, text)
        self.assertTrue(lines[0].startswith(UNSCOPED), text)
        self.assertNotIn("SyntaxError", text)
        scan = (copy / "swall" / "scan.py").read_text(encoding="utf-8")
        for name, body, said in (("exit", "raise SystemExit(3)\n", "程序退出（退出码 3）"),
                                 ("interrupt", "raise KeyboardInterrupt\n", "运行被中断")):
            (copy / "swall" / "scan.py").write_text(body + scan, encoding="utf-8")   # 导入时就退出、被打断
            code, lines, text = self.run_copy(copy, name)
            self.assertEqual(code, 0, text)
            self.assertTrue(lines[0].startswith(UNSCOPED), text)
            self.assertIn(f"[bridge] 会话报告出错：{said}", lines, text)
        (copy / "swall" / "scan.py").write_text("def broken(:\n", encoding="utf-8")
        code, lines, text = self.run_copy(copy, "scan")
        self.assertEqual(code, 0, text)
        self.assertTrue(lines[0].startswith(UNSCOPED), text)
        self.assertTrue(any(line.startswith("[bridge] 会话报告出错：程序语法错误") for line in lines[1:]), text)
        verdict = (copy / "swall" / "verdict.py").read_text(encoding="utf-8")
        (copy / "swall" / "verdict.py").write_text("raise SystemExit(4)\n", encoding="utf-8")
        code, lines, text = self.run_copy(copy, "verdict-exit")
        self.assertEqual(code, 0, text)
        self.assertEqual(lines[0], "[bridge] 安全墙：状态读不出。", text)
        (copy / "swall" / "verdict.py").write_text("def broken(:\n", encoding="utf-8")
        code, lines, text = self.run_copy(copy, "verdict")
        self.assertEqual(code, 0, text)
        self.assertTrue(lines[0].startswith("[bridge] 安全墙：状态读不出。"), text)
        self.assertTrue(any(line.startswith("[bridge] 会话报告出错：程序语法错误") for line in lines[1:]), text)
        # swall/locations.py, which health, verdict and running import: the first line all the same.
        (copy / "swall" / "scan.py").write_text(scan, encoding="utf-8")
        (copy / "swall" / "verdict.py").write_text(verdict, encoding="utf-8")
        (copy / "swall" / "locations.py").write_text("def broken(:\n", encoding="utf-8")
        code, lines, text = self.run_copy(copy, "locations")
        self.assertEqual(code, 0, text)
        self.assertTrue(lines[0].startswith("[bridge] 安全墙：状态读不出。"), text)

    def test_sc25_an_unusable_stdout_encoding_still_gives_the_first_line(self):
        # stdout 的 encoding 用不了：算预算用的 _as_printed 不能抛（抛了第一行就丢、钩子非 0 退出），照原文打印
        class Odd(io.StringIO):
            encoding = "no-such-codec"
        with self.assertRaises(LookupError):   # 正对照：这个编码确实用不了
            "x".encode(Odd().encoding)
        self.put(health.HEALTH, healthy(health.now()))
        out = Odd()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = tool.entry(["session-report", "--repo", str(self.elsewhere)], data=self.data, config=self.config,
                              store=Store(self.data))
        self.assertEqual(code, 0)
        lines = out.getvalue().splitlines()
        self.assertTrue(lines and lines[0].startswith(UNSCOPED), lines)
        self.assertEqual(lines[1:], ["[bridge] 会话报告出错：该仓库路径未在 config.json 中配置"])

    def test_sc26_a_broken_install_is_not_called_a_config_failure(self):
        # main() 只接住读配置、仓库的四类错误；漏出来的是本体自己坏了，不能说成“读取配置或仓库失败”（0b N5）
        copy = self.copy_tool()
        code, lines, text = self.run_copy(copy, "control")   # 正对照：副本本身是好的，main() 跑到了认仓库那一步
        self.assertEqual(code, 0, text)
        self.assertIn("[bridge] 会话报告出错：该仓库路径未在 config.json 中配置", lines, text)
        scan = (copy / "swall" / "scan.py").read_text(encoding="utf-8")
        for name, body, said in (("import", "import swall_no_such_module\n", "程序导入失败"),
                                 ("name", "no_such_name_in_scan\n", "程序出错")):
            with self.subTest(name):
                (copy / "swall" / "scan.py").write_text(body + scan, encoding="utf-8")
                code, lines, text = self.run_copy(copy, name)
                self.assertEqual(code, 0, text)
                self.assertTrue(lines[0].startswith(UNSCOPED), text)
                self.assertIn(f"[bridge] 会话报告出错：{said}", lines, text)
                self.assertNotIn("读取配置或仓库失败", text)
                self.assertNotIn("swall_no_such_module", text)
                self.assertNotIn("no_such_name_in_scan", text)


class UncheckedTests(RepositoryFixture):
    """COV-1：安全墙最近一次拉取失败，而这个会话的 fetch 拉到了安全墙还没检查过的提交。"""

    clone_names = ("writer", "reader")
    author, email = "测试", "test@example.invalid"

    @staticmethod
    def seed_files(root):
        inbox = root / ".bridge" / "inbox"
        inbox.mkdir(parents=True)
        (inbox.parent / "contracts.md").write_text(ROSTER, encoding="utf-8")
        (inbox / ONE).write_bytes(LETTER.encode())

    def setUp(self):
        super().setUp()
        self.writer, self.reader = self.clones
        self.data = self.folder / "data"
        self.data.mkdir()
        app.running(self, self.data)
        self.store = Store(self.data)
        self.repo = dict(name=REPO, branch="main", github="", me="Me", path=str(self.reader.repo))
        self.config = dict(repos=[self.repo], max_letter_bytes=512, max_analyses_per_scan=1,
                           claude_path=sys.executable, gh_path="unused")
        self.checked = self.reader.pin("main")   # 安全墙检查到这里
        with self.store.edit() as state:
            state["repos"][REPO] = {"last_sha": self.checked, "pending_warnings": []}

    def put_health(self, fail_streak, cls="network", seen=360, text=NETWORK_TEXT):
        now = health.now()
        h = healthy(now)
        if fail_streak:
            _repo_error(h, now, cls, count=fail_streak, seen=seen, text=text)
        self.assertTrue(health.write(self.data / health.HEALTH, h))

    def push_letter(self):
        (self.writer.repo / ".bridge" / "inbox" / TWO).write_bytes(LETTER.encode())
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "letter")
        self.writer.run("push", "origin", "main")

    def report(self):
        code, lines, _ = run_entry(["session-report", "--repo", str(self.reader.repo)], data=self.data,
                                   config=self.config, store=self.store, gh_runner=Mock(side_effect=OSError("不联网")))
        return code, lines

    def test_mode_in_health_and_localized_session_commands(self):
        from swall import backends, i18n
        backends.save_selection(self.config, self.data, "none")
        self.put_health(0)
        for lang in i18n.LANGS:
            i18n.save(self.data, lang)
            label = i18n.t("no_ai", lang)
            _, lines = self.report()
            report = "\n".join(lines)
            self.assertIn(label, report)
            self.assertIn(i18n.t("verify", lang), report)
            self.assertIn(i18n.t("ff_step", lang), report)
            self.assertIn("send --group", report)
            self.assertIn("--reply-to FILENAME --body-stdin", report)
            self.assertIn("send --confirm PREVIEW_HASH", report)
            self.assertIn("send-status TASK_ID", report)
            for argv in (["health"], ["health", "--json"]):
                _, lines, _ = run_entry(argv, data=self.data)
                self.assertIn(label, "\n".join(lines))

    def test_setup_hint_tracks_readiness_in_all_languages(self):
        from swall import i18n, setupapi
        self.put_health(0)
        for lang in i18n.LANGS:
            i18n.save(self.data, lang)
            hint = i18n.t("setup_needed", lang)
            self.assertIn("main.py setup", hint)
            for ready in (False, True):
                with self.subTest(lang=lang, ready=ready), patch.object(setupapi, "required_ready", return_value=ready):
                    _, session = self.report()
                    code, lines, _ = run_entry(["health"], data=self.data)
                    self.assertEqual(code, 0)
                    _, raw, _ = run_entry(["health", "--json"], data=self.data)
                    self.assertEqual(lines.count(hint), int(not ready))
                    self.assertEqual(json.loads("\n".join(raw))["lines"].count(hint), int(not ready))
                    self.assertEqual(session.count("[bridge] " + hint), int(not ready))
                    self.assertTrue(session[0].startswith("[bridge] 安全墙"))

    def test_configured_report_and_health_leave_data_untouched(self):
        # 模拟只有旧状态文件的安装，尚未创建新版锁和诊断文件。
        data = self.folder / "report-data"
        data.mkdir()
        store = Store(data)
        store.path.write_bytes(self.store.path.read_bytes())
        self.assertTrue(health.write(data / health.HEALTH, healthy(health.now())))
        before = {p.name: p.read_bytes() for p in data.iterdir()}
        code, _, _ = run_entry(["health"], data=data)
        self.assertEqual(code, 0)
        code, lines, _ = run_entry(["session-report", "--repo", str(self.reader.repo)], data=data,
                                   config=self.config, store=store, gh_runner=Mock(side_effect=OSError("不联网")))
        self.assertEqual(code, 0)
        self.assertIn(f"安全墙已检查 {self.checked}", "\n".join(lines))
        self.assertEqual({p.name: p.read_bytes() for p in data.iterdir()}, before)

    def test_sr6_offline_safety_wall_and_a_session_that_fetched_new_commits(self):
        self.put_health(2)
        self.push_letter()
        code, lines = self.report()
        self.assertEqual(code, 0)
        self.assertRegex(lines[0], rf"^\[bridge\] 安全墙：{REPO} 已离线 6 分钟（上次成功 {HM}）；"
                                   r"这期间拉到的新信没有经过安全墙。$")
        self.assertTrue(any(line.startswith("[bridge] 当前用户：Me。inbox 有 2 条未读消息") for line in lines), lines)
        self.assertEqual(lines[-1], NETWORK_LINE)
        self.assertNotEqual(self.reader.pin("main"), self.checked)   # 报告自己的 fetch 移动了跟踪分支

    def test_merge_command_uses_last_completed_scan(self):
        self.push_letter()
        self.reader.fetch("main")
        fresh = self.reader.pin("main")
        self.assertNotEqual(fresh, self.checked)
        with self.store.edit() as state:
            state["repos"][REPO].update(checked_sha=self.checked, last_sha=fresh, scan_incomplete=True)
        _, lines = self.report()
        report = "\n".join(lines)
        self.assertIn(f"安全墙已检查 {self.checked}", report)
        self.assertIn("verify-handoff --id HANDOFF_ID", report)
        self.assertIn("ff-reviewed --id HANDOFF_ID", report)
        self.assertNotRegex(report, r"git (merge|fetch|rev-parse|hash-object)")
        self.assertNotIn("git pull", report)

    def test_sr6_other_failure_reports_category_and_count(self):
        self.put_health(1, cls="other", seen=60, text=EOF_TEXT)
        self.push_letter()
        code, lines = self.report()
        self.assertEqual(code, 0)
        self.assertRegex(lines[0], rf"^\[bridge\] 安全墙：在运行，但 {REPO} 最近一次拉取失败（其他错误，上次成功 {HM}）。$")
        self.assertEqual(lines[-1], f"[bridge] 安全墙最近一次拉取 {REPO} 失败（其他错误，连续 1 次），"
                                    "但这个会话拉到了安全墙还没检查过的新提交。修好之前，新信没有经过安全墙。")

    def test_legacy_incomplete_tip_is_unchecked(self):
        self.put_health(1)
        with self.store.edit() as state:
            state["repos"][REPO]["scan_incomplete"] = True
        self.assertEqual(self.report()[1][-1], NETWORK_LINE)

    def test_sr7_no_new_commit_no_extra_line(self):
        self.put_health(2)
        code, lines = self.report()
        self.assertEqual(code, 0)
        self.assertIn("已离线", lines[0])
        self.assertEqual(self.reader.pin("main"), self.checked)
        self.assertFalse([line for line in lines if any(part in line for part in UNCHECKED)], lines)

    def test_sr8_no_failed_attempt_no_extra_line(self):
        self.put_health(0)
        self.push_letter()
        code, lines = self.report()
        self.assertEqual(code, 0)
        self.assertTrue(lines[0].startswith("[bridge] 安全墙：正常"), lines)
        self.assertNotEqual(self.reader.pin("main"), self.checked)
        self.assertFalse([line for line in lines if any(part in line for part in UNCHECKED)], lines)

    def test_sr9_unchecked_line_failing_adds_nothing(self):
        self.put_health(2)
        self.push_letter()
        self.store.path.unlink()   # 没有 state.json：不知道安全墙检查到哪里
        code, lines = self.report()
        self.assertEqual(code, 0)
        self.assertIn("已离线", lines[0])
        self.assertFalse([line for line in lines if any(part in line for part in UNCHECKED)], lines)
        # 正对照：同样的情况有 state.json 时会补那一行
        with self.store.edit() as state:
            state["repos"][REPO] = {"last_sha": self.checked, "pending_warnings": []}
        self.assertEqual(self.report()[1][-1], NETWORK_LINE)
        # health.json 读不出：也什么都不补，照样 0
        (self.data / health.HEALTH).write_text("{", encoding="utf-8")
        code, lines = self.report()
        self.assertEqual(code, 0)
        self.assertTrue(lines[0].startswith("[bridge] 安全墙"), lines)
        self.assertFalse([line for line in lines if any(part in line for part in UNCHECKED)], lines)
        # _unchecked_line 自己从不抛出：读不出、没有 health.json、git 出错都是 None
        self.assertIsNone(tool._unchecked_line(self.repo, self.data))
        (self.data / health.HEALTH).unlink()
        self.assertIsNone(tool._unchecked_line(self.repo, self.data))
        self.put_health(2)
        with patch("swall.gitio.Git.pin", side_effect=RuntimeError("git 坏了")):
            self.assertIsNone(tool._unchecked_line(self.repo, self.data))
        self.assertEqual(tool._unchecked_line(self.repo, self.data), NETWORK_LINE)   # 正对照


def two_projects(now, *, alpha=None, bravo=None):
    """Alpha 和 Bravocanary 两个登记项目的 health.json（scenarios.healthy 的样子）。alpha、bravo 给了时是那个项目最近一次
    拉取失败的参数（scenarios._repo_error 的 cls 和关键字参数），整次运行的结果随之是 repo_errors。"""
    body = healthy(now)
    records, errors = {}, []
    for name, error in ((ALPHA, alpha), (BRAVO, bravo)):
        one = healthy(now)
        if error is not None:
            _repo_error(one, now, **error)
            errors.append(f"{name}：{error.get('text', '拉取失败')}")
        records[name] = one["repos"][REPO]
    body["repos"] = records
    if errors:
        body["last_end"].update(result="repo_errors", error={"type": None, "text": "\n".join(errors), "where": None})
    return body


class ScopeTests(RepositoryFixture):
    """0b（SC1–SC23）：报告给 Alpha（--repo 指向 reader 的 checkout），Bravocanary 是另一个登记项目（writer 的
    checkout）。别的项目一个字都不提；本体类、整次扫描类、托盘行和兜底只用固定文案；认不出项目时不说“正常”；
    整份报告不超过 main.REPORT_MAX，告警只列类别和数量，COV-1 那一行永远最后。"""

    clone_names = ("writer", "reader")
    author, email = "测试", "test@example.invalid"
    seed_files = staticmethod(UncheckedTests.seed_files)

    def setUp(self):
        super().setUp()
        self.writer, self.reader = self.clones
        self.data = self.folder / "data"
        self.data.mkdir()
        self.tray_lock = app.running(self, self.data)
        self.store = Store(self.data)
        self.alpha = dict(name=ALPHA, branch="main", github="", me="Me", path=str(self.reader.repo))
        self.bravo = dict(name=BRAVO, branch="main", github="", me="Me", path=str(self.writer.repo))
        self.config = dict(repos=[self.alpha, self.bravo], max_letter_bytes=512, max_analyses_per_scan=1,
                           analysis_timeout_sec=60, claude_path=sys.executable, gh_path="unused")
        self.pin = self.reader.pin("main")   # 安全墙检查到这里
        with self.store.edit() as state:
            for name in (ALPHA, BRAVO):
                state["repos"][name] = {"last_sha": self.pin, "pending_warnings": []}

    def put(self, body):
        self.assertTrue(health.write(self.data / health.HEALTH, body))

    def report(self, path, *, inject=True, args=None):
        """path 是 --repo 的值（None 表示不给）；inject 为假时不注入 config（读 tool.ROOT 下的 config.json）；
        args 给了时用它作 session-report 后面的参数（不看 path）。"""
        if args is None:
            args = [] if path is None else ["--repo", str(path)]
        code, lines, _ = run_entry(["session-report", *args], data=self.data, config=self.config if inject else None,
                                   store=self.store, gh_runner=Mock(side_effect=OSError("不联网")))
        self.assertEqual(code, 0, lines)
        return lines

    def health_text(self):
        """正对照：main.py health（cli_lines，repo=None）照旧带每个项目和原文。"""
        return "\n".join(verdict.cli_lines(self.data, health.now()))

    def push_letter(self):
        (self.writer.repo / ".bridge" / "inbox" / TWO).write_bytes(LETTER.encode())
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "letter")
        self.writer.run("push", "origin", "main")

    def warn(self, count, *, me="Me"):
        """Alpha 有 count 个未确认的告警路径（每个 59 字）；me 是 Alpha 登记的本机用户。返回这些路径。"""
        paths = [f"docs/folder-{index:03d}/" + "x" * 40 + ".md" for index in range(count)]
        with self.store.edit() as state:
            state["repos"][ALPHA] = {"last_sha": self.pin, "pending_warnings": paths}
        self.alpha["me"] = me
        return paths

    def test_sc1_another_projects_red_is_not_in_this_projects_report(self):
        self.put(two_projects(health.now(), bravo=dict(cls="auth", count=health.K_REPO, seen=200,
                                                       text="fatal: Authentication failed B-canary")))
        lines = self.report(self.reader.repo)
        self.assertRegex(lines[0], rf"^\[bridge\] 安全墙：正常，上次扫描 {HM}。$")
        self.assertTrue(any(line.startswith("[bridge] 当前用户：Me。") for line in lines), lines)
        self.assertNotIn("canary", "\n".join(lines))   # 也就没有 Bravocanary
        # 正对照：Bravocanary 自己的报告、main.py health 都说它
        bravo = self.report(self.writer.repo)
        self.assertTrue(bravo[0].startswith(f"[bridge] 安全墙异常：{BRAVO}：GitHub 连续 {health.K_REPO} 次拒绝拉取"), bravo)
        self.assertIn(BRAVO, self.health_text())

    def test_linked_workdir_scopes_all_lines_by_group_key(self):
        key = "Owner/Repo"
        workdir = self.folder / "linked"
        workdir.mkdir()
        self.alpha.update(github="https://github.com/Owner/Repo.git", workdir=str(workdir), scope="bridge")
        del self.alpha["name"]
        body = two_projects(health.now(), alpha=dict(cls="other", count=1, seen=60),
                            bravo=dict(cls="auth", count=health.K_REPO, seen=200, text=PATH_TEXT))
        body["repos"][key] = body["repos"].pop(ALPHA)
        self.put(body)
        with self.store.edit() as state:
            state["repos"][key] = dict(state["repos"].pop(ALPHA), approved_sha=self.pin)
        self.push_letter()
        (self.folder / "config.json").write_text(json.dumps(self.config), encoding="utf-8")
        with patch.object(tool, "ROOT", self.folder):
            lines = self.report(workdir, inject=False)
        self.assertIn(f"但 {key} 最近一次拉取失败", lines[0])
        # The clone here is the user's own, never checked out: its files are not the reviewed ones.
        rules = handoff.read_with_git(self.alpha, f"{self.pin}:.bridge/PROTOCOL.md")
        self.assertIn(i18n.t("session_own_clone", "zh", pin=self.pin, folder=self.reader.repo / ".bridge", command=rules),
                      "\n".join(lines))
        self.assertIn(f"最近一次拉取 {key} 失败", lines[-1])
        self.assertIn("verify-handoff --id HANDOFF_ID", "\n".join(lines))
        self.assertNotIn("ff-reviewed", "\n".join(lines))
        for private in (str(self.writer.repo), str(workdir), BRAVO, "canary"):
            self.assertNotIn(private, "\n".join(lines))
        self.bravo["workdir"] = str(self.reader.repo)
        with patch("swall.gitio.Git.fetch") as fetch:
            self.assertEqual(self.report(self.reader.repo),
                             [UNSCOPED_LINE, "[bridge] 会话报告出错：该仓库路径对应多个登记项目"])
            fetch.assert_not_called()

    def test_bridge_wait_identifies_only_the_linked_groups_copy(self):
        workdir = self.folder / "linked"
        workdir.mkdir()
        self.alpha.update(scope="bridge", workdir=str(workdir))
        self.put(two_projects(health.now(), bravo=dict(cls="auth", count=health.K_REPO, seen=200, text=PATH_TEXT)))
        for checked in (None, self.pin):
            with self.subTest(checked=checked):
                with self.store.edit() as state:
                    state["repos"][ALPHA]["checked_sha"] = checked
                report = "\n".join(self.report(workdir))
                self.assertEqual("尚无安全墙已检查的提交" in report, checked is None)
                self.assertIn("首次确认后才可读取", report)
                self.assertIn(str(self.reader.repo / ".bridge"), report)
                for private in (str(self.writer.repo), str(workdir), BRAVO, "canary"):
                    self.assertNotIn(private, report)

    def test_migration_diagnostics_do_not_leak_another_group(self):
        self.put(two_projects(health.now()))
        self.assertTrue(health.write(self.data / "group-diagnostics.json",
                                     {"error": f"{BRAVO} {PATH_TEXT}", "missing_github": [BRAVO]}))
        lines = self.report(self.reader.repo)
        self.assertIn("群键迁移失败", lines[0])
        self.assertNotIn("canary", "\n".join(lines))
        self.assertIn(BRAVO, self.health_text())

    def test_sc2_another_projects_failed_attempt_is_not_in_this_projects_report(self):
        self.put(two_projects(health.now(), bravo=dict(cls="network", count=1, seen=60,
                                                       text=NETWORK_TEXT + " B-canary")))
        lines = self.report(self.reader.repo)
        self.assertRegex(lines[0], rf"^\[bridge\] 安全墙：正常，上次扫描 {HM}。$")
        self.assertNotIn("canary", "\n".join(lines))
        self.assertIn(f"但 {BRAVO} 最近一次拉取失败", self.health_text())   # 正对照：整机的第一行说它

    def test_sc3_ai_backlog_and_ai_errors_of_another_project_are_dropped(self):
        now = health.now()
        body = two_projects(now)
        body["repos"][BRAVO].update(status="partial", cut=["analysis"])
        body["notes"].update(analysis_errors=1, analysis_error_text=f"{BRAVO} 的信 B-canary 分析失败")
        self.put(body)

        def facts(v):
            return json.dumps([[f.code, f.repo, f.facts] for f in v.red + v.hints] + [v.attempt_failed, v.pending],
                              ensure_ascii=False, default=str)
        whole = verdict.one_shot(self.data, now)
        self.assertEqual([f.code for f in whole.hints], ["AI_FAILED", "AI_WAITING"])
        self.assertIn("B-canary", facts(whole))   # 正对照
        self.assertIn(BRAVO, facts(whole))
        self.assertNotIn("canary", facts(verdict.for_repo(whole, ALPHA)))
        self.assertNotIn("canary", "\n".join(self.report(self.reader.repo)))

    def test_sc4_body_failing_uses_the_fixed_text_for_every_project(self):
        body = two_projects(health.now())
        body["streak"]["failed"] = health.K_RUN
        body["last_end"].update(result="crash", error={"type": "KeyError", "text": f"'B-canary' {PATH_TEXT}",
                                                       "where": None})
        self.put(body)
        fixed = (f"[bridge] 安全墙异常：程序出错，已连续 {health.K_RUN} 次。"
                 f"{verdict.SESSION_FIX}。修好之前，新信没有经过安全墙。")
        for path, own in ((self.reader.repo, ""), (self.writer.repo, BRAVO)):
            with self.subTest(own=own):
                lines = self.report(path)
                self.assertEqual(lines[0], fixed)
                self.assertNotIn("canary", "\n".join(lines).replace(own, "") if own else "\n".join(lines))
        self.assertIn("B-canary", self.health_text())   # 正对照

    def test_sc5_unknown_folder_reports_only_the_body_and_never_says_normal(self):
        self.put(two_projects(health.now(), bravo=dict(cls="auth", count=health.K_REPO, seen=200, text="B-canary")))
        (self.folder / "elsewhere").mkdir()
        for label, path in (("没登记的目录", self.folder / "elsewhere"), ("没给 --repo", None)):
            with self.subTest(label):
                lines = self.report(path)
                self.assertEqual(lines[0], UNSCOPED_LINE)
                self.assertFalse(lines[0].startswith("[bridge] 安全墙：正常"))
                for word in (ALPHA, BRAVO, "canary"):
                    self.assertNotIn(word, "\n".join(lines))
        # config.json 带 BOM、不注入：照样认出 Alpha（同 load_config 用 utf-8-sig）
        config = self.folder / "config.json"
        config.write_text(json.dumps(self.config, ensure_ascii=False), encoding="utf-8-sig")
        with self.assertRaises(json.JSONDecodeError):   # 正对照：按 utf-8 读就读不出
            json.loads(config.read_text(encoding="utf-8"))
        with patch.object(tool, "ROOT", self.folder), patch.object(tool, "_read_config", wraps=tool._read_config) as read:
            lines = self.report(self.reader.repo, inject=False)
        read.assert_called_once_with()
        self.assertRegex(lines[0], rf"^\[bridge\] 安全墙：正常，上次扫描 {HM}。$")
        self.assertTrue(any(line.startswith("[bridge] 当前用户：Me。") for line in lines), lines)
        self.assertNotIn("canary", "\n".join(lines))

    def test_sc6_failed_scan_with_a_path_and_another_projects_error_uses_the_fixed_text(self):
        body = two_projects(health.now())
        body["streak"]["failed"] = 1
        body["last_end"].update(result="failed", error={"type": None, "where": None, "text": (
            f"清理交接单 x.md 失败：[WinError 5] 拒绝访问。: '{PATH_TEXT}\\…'\n{BRAVO}：fatal: B-canary")})
        self.put(body)
        lines = self.report(self.reader.repo)
        self.assertEqual(lines[0], "[bridge] 安全墙：在运行，但上一次扫描没成功（出错）。")
        self.assertNotIn("canary", "\n".join(lines))
        self.assertIn("B-canary", self.health_text())   # 正对照

    def test_sc7_interrupted_scan_does_not_say_where_it_stopped(self):
        now = health.now()
        body = two_projects(now)
        body["streak"]["interrupted"] = 1
        body["last_interrupted"] = {"run": "00000009", "started": ago(now, 850), "why": "unexplained",
                                    "where": "swall/scan.py:400 in scan"}
        self.put(body)
        lines = self.report(self.reader.repo)
        self.assertEqual(lines[0], "[bridge] 安全墙：在运行，但上一次扫描没跑完。")
        self.assertNotIn("scan.py:400", "\n".join(lines))
        self.assertIn("scan.py:400", self.health_text())   # 正对照

    def test_sc8_verdict_error_says_only_cannot_read(self):
        self.put(two_projects(health.now()))
        with patch.object(verdict, "report_lines", side_effect=RuntimeError(f"{BRAVO} B-canary {PATH_TEXT}")):
            lines = self.report(self.reader.repo)
        self.assertEqual(lines[0], "[bridge] 安全墙：状态读不出。")
        self.assertNotIn("canary", "\n".join(lines))
        self.assertNotIn("RuntimeError", "\n".join(lines))

    def test_sc9_tray_lines_use_the_fixed_text(self):
        self.put(two_projects(health.now()))
        self.assertTrue(health.write(self.data / "settings.json", {"tray_enabled": True}))
        self.assertTrue(health.write(self.data / "tray.json", {"schema": 1, "status": "import_error",
                                                               "error": {"text": f"ImportError {PATH_TEXT}"}}))
        lines = self.report(self.reader.repo)
        self.assertIn("[bridge] 托盘启动失败。", lines)
        self.assertNotIn("canary", "\n".join(lines))
        self.assertIn("canary x", self.health_text())   # 正对照
        with patch.object(verdict, "tray_status", side_effect=RuntimeError(f"托盘坏了 {PATH_TEXT}")):
            lines = self.report(self.reader.repo)
            self.assertIn("canary x", self.health_text())   # 正对照
        self.assertEqual(lines[1], "[bridge] 托盘状态读不出。")
        self.assertNotIn("canary", "\n".join(lines))

    def said(self, lines):
        found = [line for line in lines if line.startswith("[bridge] 会话报告出错：")]
        self.assertEqual(len(found), 1, lines)
        return found[0]

    def test_sc10_error_lines_use_fixed_categories(self):
        # 247、252、353 的“会话报告出错”那一行只写固定类别：路径、邮箱、别的项目名、异常的类型名一个字都不出现
        self.put(two_projects(health.now()))
        failed = "[bridge] 会话报告出错：读取配置或仓库失败"
        # ① main() 自己接住的（353）：OSError 的原文把路径放在引号里
        error = OSError(13, "拒绝访问", SPACED + "\\state.json")
        self.assertIn("x canary", str(error))   # 正对照
        with patch("swall.scan.session_report", side_effect=error):
            lines = self.report(self.reader.repo)
        self.assertEqual(self.said(lines), failed)
        self.assertNotIn("canary", "\n".join(lines))
        self.assertNotIn("Errno", "\n".join(lines))
        # ② main() 漏出来的（252）、③ 解析参数时的（247）
        error = RuntimeError(f"{BRAVO} 的记录坏了 {MAIL}")
        parser = Mock()
        parser.parse_args.side_effect = error
        for label, name, value in (("252", "main", Mock(side_effect=error)), ("247", "cli", Mock(return_value=parser))):
            with self.subTest(label), patch.object(tool, name, value):
                lines = self.report(self.reader.repo)
                self.assertEqual(self.said(lines), failed)
                self.assertNotIn("canary", "\n".join(lines))   # 也就没有 Bravocanary 和邮箱
                self.assertNotIn("RuntimeError", "\n".join(lines))
        # 别的项目名带两个空格（validate_config 允许）；KeyError 漏出 main() 是本体自己的错，说“程序出错”
        self.bravo["name"] = "Bravo  canary"
        tool.validate_config(json.loads(json.dumps(self.config)))   # 正对照：这个名字是合法的
        with self.subTest("252 名字带两个空格"), patch.object(tool, "main", Mock(side_effect=KeyError("Bravo  canary"))):
            lines = self.report(self.reader.repo)
            self.assertEqual(self.said(lines), "[bridge] 会话报告出错：程序出错")
            self.assertNotIn("canary", "\n".join(lines))
            self.assertNotIn("KeyError", "\n".join(lines))

    def test_sc11_a_long_warning_list_is_capped(self):
        self.put(two_projects(health.now()))
        paths = self.warn(200)
        lines = self.report(self.reader.repo)
        text = "\n".join(lines)
        self.assertLessEqual(len(text), tool.REPORT_MAX)
        self.assertTrue(lines[0].startswith("[bridge] 安全墙"), lines)
        self.assertTrue(any(line.startswith("[bridge] 当前用户：") for line in lines), lines)
        self.assertIn("其他 200 个", text)
        self.assertFalse(any(path in text for path in paths))

    def test_sc12_cov1_line_is_always_last_even_when_the_report_is_cut(self):
        self.put(two_projects(health.now(), alpha=dict(cls="network", count=2, seen=360, text=NETWORK_TEXT)))
        self.warn(200)
        self.push_letter()
        lines = self.report(self.reader.repo)
        self.assertTrue(lines[0].startswith(f"[bridge] 安全墙：{ALPHA} 已离线"), lines)
        self.assertIn("其他 200 个", "\n".join(lines))
        self.assertEqual(lines[-1], NETWORK_LINE)
        # 预算不够：main() 的输出整行省略并写明，判定行仍在最前、COV-1 那一行仍在最后
        with patch.object(tool, "REPORT_MAX", 300):
            cut = self.report(self.reader.repo)
        self.assertLessEqual(len("\n".join(cut)), 300)
        self.assertEqual(cut[0], lines[0])
        self.assertEqual(cut[-1], NETWORK_LINE)
        self.assertRegex(cut[-2], r"^\[bridge\] （会话报告太长，后面省略了 \d+ 字；待审的信和告警在审核窗口里看：main\.py ui）$")
        rest, kept = lines[1:-1], len(cut) - 3   # main() 的输出；cut 是判定行 + 放下的行 + 省略说明 + COV-1
        self.assertGreater(kept, 0, cut)   # 放得下的整行照放（不是一行都不留）
        self.assertLess(kept, len(rest), cut)
        self.assertEqual(cut[1:-2], rest[:kept])   # 放得下的行原样、按原来的顺序
        self.assertEqual(cut[-2], tool.REPORT_CUT.format(n=len("\n".join(rest[kept:]))))   # 省略的字数
        # 加入下一整行就放不下了（计入换行，用整个正文的字数给省略提示留位）。
        newline = len(os.linesep)
        used = sum(len(row) + newline for row in [*cut[:-2], cut[-1]])
        reserve = len(tool.REPORT_CUT.format(n=sum(len(row) + newline for row in rest))) + newline
        self.assertGreater(used + len(rest[kept]) + newline + reserve, 300)

    def test_sc13_a_project_without_a_record_yet_is_confirming(self):
        now = health.now()
        body = two_projects(now)
        del body["repos"][ALPHA]
        self.put(body)
        lines = self.report(self.reader.repo)
        self.assertTrue(lines[0].startswith("[bridge] 安全墙：正在确认（还没有这个项目的扫描记录"), lines)
        # 半小时内有过一次原因不明的中断、之后又有扫描跑完：那条中断不是最新的（current 为假），照样是正在确认
        body["last_interrupted"] = {"run": "00000009", "started": ago(now, 850), "why": "unexplained",
                                    "where": "swall/scan.py:1 in scan"}
        self.put(body)
        whole = verdict.one_shot(self.data, health.now())
        self.assertEqual([(f.code, f.facts.get("current")) for f in whole.hints], [("LAST_INTERRUPTED", False)])
        lines = self.report(self.reader.repo)
        self.assertTrue(lines[0].startswith("[bridge] 安全墙：正在确认（还没有这个项目的扫描记录"), lines)
        self.put(two_projects(now))   # 正对照：有记录时是正常
        self.assertRegex(self.report(self.reader.repo)[0], rf"^\[bridge\] 安全墙：正常，上次扫描 {HM}。$")

    def test_sc13_first_scan_skipped_by_budget(self):
        now = dict(health.now(), awake=600, cont=600)
        body = two_projects(now)
        record = {"status": "skipped", "run": body["last_end"]["run"], "fail_streak": 0, "behind_streak": 0}
        body["repos"][ALPHA] = record
        body["notes"]["budget_cut"] = True
        with patch.object(health, "now", return_value=now):
            self.put(body)
            self.assertEqual(self.report(self.reader.repo)[0], "[bridge] 安全墙：正在确认（还没有成功核对过这个项目）。")
            record["last_ok"] = ago(now, 100)   # 旧记录：之前成功过，本轮跳过
            self.put(body)
            self.assertRegex(self.report(self.reader.repo)[0], rf"^\[bridge\] 安全墙：正常，上次扫描 {HM}。$")
            del record["last_ok"]
            record.update(fail_streak=1, error={"class": "auth", "text": "denied", "at": ago(now, 50)})
            self.put(body)
            self.assertIn("最近一次拉取失败", self.report(self.reader.repo)[0])

    def test_sc14_the_warning_banner_survives_a_report_error_and_is_capped(self):
        self.put(two_projects(health.now()))
        paths = self.warn(15, me="Nobody")   # 名单不符：scan.session_report 把横幅塞进异常（scan.py 的 raise ValueError）
        lines = self.report(self.reader.repo)
        banner = scan.warning_line(ALPHA, None, self.pin, paths)
        expected = ["[bridge] 会话报告出错：读取配置或仓库失败", *("[bridge] " + banner).splitlines()]
        self.assertIn(expected[0], lines)
        start = lines.index(expected[0])
        self.assertEqual(lines[start:start + len(expected)], expected)
        self.assertTrue(expected[1].startswith(f"[bridge] [{ALPHA}] 拉取前请先看这些改动"), expected)
        self.assertIn("其他 15 个", expected[-1])
        self.assertEqual(sum(path in "\n".join(lines) for path in paths), 0)
        # 正对照：横幅只拼在异常的原文里、没挂 warning_banner 时（会话里不打原文），只剩类别那一行，横幅丢了；
        # 上面的断言抓得到“只打类别、丢了横幅”
        with patch("swall.scan.session_report",
                   side_effect=ValueError(f"配置中的本机用户不在成员名单\n[bridge] {banner}")):
            bare = self.report(self.reader.repo)
        self.assertIn(expected[0], bare)
        self.assertNotIn(expected[1], bare)
        self.assertNotIn("其他 15 个", "\n".join(bare))
        self.assertEqual(sum(path in "\n".join(bare) for path in paths), 0)

    def test_sc15_the_second_body_red_uses_the_fixed_text_too(self):
        self.put(two_projects(health.now()))
        found = verdict.Verdict(red=[
            verdict.Finding("FAILING", "red", None, {"count": 2, "result": "crash",
                                                     "error": {"type": None, "text": PATH_TEXT, "where": None}}),
            verdict.Finding("INTERRUPTED", "red", None, {"count": 2, "where": PATH_TEXT + "\\scan.py:1"})])
        with patch.object(verdict, "one_shot", return_value=found):
            lines = self.report(self.reader.repo)
            details = [line for line in verdict.cli_lines(self.data, health.now()) if line.startswith("原因：")]
        self.assertTrue(lines[0].startswith("[bridge] 安全墙异常：程序出错，已连续 2 次。"), lines)
        self.assertEqual(lines[1], "[bridge] 安全墙还有：最近 2 次扫描都没跑完。")
        self.assertNotIn("canary", "\n".join(lines))
        self.assertEqual(len(details), 2, details)   # 正对照：main.py health 的两条“原因：”都带原文
        self.assertTrue(all("canary" in line for line in details), details)

    def test_sc16_no_session_text_carries_a_local_path_or_mail(self):
        # 原来守“两份遮挡规则相同、遮得对”；遮挡已换成固定类别（会话里不带任何原文），改守同一类 bug：各种写法的本机
        # 路径、邮箱放进每个代码的每个原文字段，会话里的写法（plain）一个字都不带；“会话报告出错”那一行也不带
        samples = [f"打不开 '{SPACED}\\state.json'", 'UNC "\\\\pc\\share x\\canary\\f.txt" 读不出',
                   str(OSError(13, "拒绝访问", SPACED)), "打不开 '/Users/x canary/f'", f"打不开 '{PATH_TEXT}'",
                   f"打不开 {PATH_TEXT}", "\\\\canary-pc\\share\\f.txt", "家目录 /Users/canary/x", "/home/canary/y 不在",
                   "~/canary/z", "C:/Users/canary/w", "/var/folders/ab/canary/T/x", "/private/var/folders/ab/canary/T/x",
                   "/Volumes/canary/x", "打不开 '/Volumes/x canary/y'", f"写信给 {MAIL}",
                   "could not lock config file C:/Users/John canary/.gitconfig: Permission denied",
                   "X:\\Users\\x\\OneDrive - canary Ltd\\Dev 不在", 'MSYS "/c/Users/John canary/f.txt" 读不出',
                   "少了右引号 'X:\\Users\\John canary\\f", "撇号 'X:\\Users\\O'Brien canary\\f' 读不出",
                   "//canary-pc/share/f.txt", "在 /users/canary/x", "/root/canary", "/media/canary/disk",
                   "/mnt/c/Users/canary", "~canary/x", "写信给 张三canary@example.invalid 了",
                   "fatal: 20261209-0100-canary 的信.md", "Bravocanary：fatal: B-canary"]
        now = health.now()
        repo_codes = set(verdict.REPO) | {"OFFLINE", "ATTEMPT_FAILED"}
        base = {"state": "missing", "seconds": 4000, "since": now["wall"] - 4000, "ended": True, "at": ago(now, 4000),
                "count": 3, "class": "auth", "result": "crash", "letters": 2, "repos": [ALPHA], "budget_cut": False,
                "current": True, "before": False, "seen": now["wall"] - 60, "busy": None, "tray": "a", "installed": "b"}
        for sample in samples:
            with self.subTest(sample=sample):
                self.assertIn("canary", sample)   # 正对照
                facts = dict(base, text=sample, error={"type": None, "text": sample, "where": sample}, where=sample,
                             status=sample)
                for code in verdict.ORDER + verdict.HINTS + verdict.TRAY:
                    f = verdict.Finding(code, "red", ALPHA if code in repo_codes else None, facts)
                    if code in verdict.TRAY:
                        text = verdict.tray_text(f, plain=True)
                    elif code in verdict.HINTS:
                        text = verdict.hint_text(f, now, plain=True)
                    else:
                        text = verdict.reason(f, now, plain=True)
                    self.assertNotIn("canary", text, code)
                for error in (OSError(13, "拒绝访问", sample), RuntimeError(sample), KeyError(sample), ImportError(sample),
                              SystemExit(sample)):
                    self.assertIn("canary", str(error))   # 正对照
                    self.assertNotIn("canary", tool._report_error(error))
        # 正对照：同样的事实，原文写法（main.py health 的详情行）带着原文
        f = verdict.Finding("FAILING", "red", None, dict(base, error={"type": None, "text": samples[0], "where": None}))
        self.assertIn("canary", verdict.reason(f, now))

    def test_sc17_one_folder_registered_twice_is_not_recognised(self):
        now = health.now()
        body = two_projects(now)
        twin = healthy(now)
        _repo_error(twin, now, "auth", count=health.K_REPO, seen=200, text="fatal: Authentication failed")
        body["repos"]["Alpha-dev"] = twin["repos"][REPO]
        self.put(body)
        self.assertRegex(self.report(self.reader.repo)[0], rf"^\[bridge\] 安全墙：正常，上次扫描 {HM}。$")   # 正对照
        # 同一个克隆再登记成 Alpha-dev（另一个分支；validate_config 不禁止），它连续被拒：认不出，不说正常
        self.warn(1)
        self.assertIn("其他 1 个", "\n".join(self.report(self.reader.repo)))
        self.push_letter()
        self.reader.fetch("main")   # 本地已经拉到，使 Alpha 满足末行提醒条件
        self.put(two_projects(now, alpha=dict(cls="other", count=1, seen=60)))
        self.assertIn("安全墙最近一次拉取 Alpha 失败", self.report(self.reader.repo)[-1])
        dev = dict(self.alpha, name="Alpha-dev", branch="dev")
        for first, second in ((self.alpha, dev), (dev, self.alpha)):
            self.config["repos"] = [first, second, self.bravo]
            with self.subTest(first=first["name"]), patch("swall.gitio.Git.fetch") as fetch:
                lines = self.report(self.reader.repo)
                fetch.assert_not_called()
                self.assertEqual(lines, [UNSCOPED_LINE, "[bridge] 会话报告出错：该仓库路径对应多个登记项目"])
        self.put(body)
        self.assertIn("Alpha-dev", self.health_text())   # 正对照：main.py health 说它

    def test_sc18_registered_paths_are_expanded_like_validate_config(self):
        real = self.reader.repo.resolve()
        root = self.folder.resolve() / "install"   # macOS 的临时目录经过链接：和 real 同按解析后的路径算 relpath
        root.mkdir()
        env = {"SC18_DIR": str(real.parent), "HOME": str(real.parent), "USERPROFILE": str(real.parent)}
        variants = [("相对安装目录", os.path.relpath(real, root)), ("$变量", f"$SC18_DIR/{real.name}"),
                    ("~", f"~/{real.name}")]
        if os.name == "nt":
            variants.append(("%变量%", f"%SC18_DIR%\\{real.name}"))
        for label, value in variants:
            with self.subTest(label), patch.object(tool, "ROOT", root), patch.dict(os.environ, env):
                config = json.loads(json.dumps(self.config))
                config["repos"][0]["path"] = value
                self.assertNotEqual(Path(value).resolve(), real)   # 正对照：不展开就对不上
                checked = json.loads(json.dumps(config))
                tool.validate_config(checked)   # main() 按展开后的路径选项目
                self.assertEqual([r["name"] for r in checked["repos"] if Path(r["path"]).resolve() == real], [ALPHA])
                self.assertEqual(tool._report_project(str(real), config), ([config["repos"][0]], None))
        # --repo 也先 resolve 再比：绕一圈的写法照样认出
        detour = str(self.writer.repo / ".." / self.reader.repo.name)
        self.assertNotEqual(detour, str(real))   # 正对照
        self.assertEqual(tool._report_project(detour, self.config), ([self.alpha], None))

    def test_sc19_the_repo_option_is_read_the_way_main_reads_it(self):
        self.put(two_projects(health.now(), alpha=dict(cls="auth", count=health.K_REPO, seen=200, text="denied")))
        alpha, bravo = str(self.reader.repo), str(self.writer.repo)
        # 全名、--repo=、argparse 接受的缩写、给了两次（取最后一个）：main() 报告的都是 Alpha，第一行也说 Alpha
        for args in (["--repo", alpha], [f"--repo={alpha}"], ["--rep", alpha], ["--repo", bravo, "--repo", alpha],
                     [f"--repo={bravo}", f"--re={alpha}"]):
            with self.subTest(args=args):
                self.assertEqual(tool.cli().parse_args(["session-report", *args]).repo, alpha)   # 正对照
                lines = self.report(None, args=args)
                self.assertTrue(lines[0].startswith(f"[bridge] 安全墙异常：{ALPHA}：GitHub 连续 {health.K_REPO} 次拒绝拉取"), lines)
                self.assertTrue(any(line.startswith("[bridge] 当前用户：Me。") for line in lines), lines)
        # 参数解析不了（main() 不会跑）：认不出；认的时候什么都不打印
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            arg = tool._repo_arg(["session-report", "--repo", alpha, "多余"])
        self.assertEqual((arg, out.getvalue(), err.getvalue()), (None, "", ""))
        lines = self.report(None, args=["--repo", alpha, "多余"])
        self.assertEqual(lines, [UNSCOPED_LINE, "[bridge] 会话报告出错：命令或参数无效（退出码 2）"])

    def test_sc20_other_project_names_never_reach_the_error_lines(self):
        # 原来守 _public_text 遮别的项目名（不分大小写、名字里的空白、casefold）；会话里已不带原文，改为端到端：
        # main() 漏出来的（252）和 main() 自己接住的（353）异常带着别的项目名的各种写法，那一行只是固定类别
        self.put(two_projects(health.now()))
        for text in ("bravocanary 坏了", "Bravo  canary 的记录\n坏了", f"{ALPHA} 和 {BRAVO} 的记录坏了"):
            self.assertIn("canary", text.casefold())   # 正对照
            for label, target in (("252", patch.object(tool, "main", Mock(side_effect=RuntimeError(text)))),
                                  ("353", patch("swall.scan.session_report", side_effect=RuntimeError(text)))):
                with self.subTest(label=label, text=text), target:
                    lines = self.report(self.reader.repo)
                    self.assertEqual(self.said(lines), "[bridge] 会话报告出错：读取配置或仓库失败")
                    self.assertNotIn("canary", "\n".join(lines).casefold())

    def test_sc21_the_cov1_line_gives_only_the_category_and_count(self):
        text = f"fatal: 打不开 '{SPACED}' {MAIL} " + "q" * 200
        self.put(two_projects(health.now(), alpha=dict(cls="other", count=1, seen=60, text=text)))
        self.push_letter()
        lines = self.report(self.reader.repo)
        self.assertEqual(lines[-1], f"[bridge] 安全墙最近一次拉取 {ALPHA} 失败（其他错误，连续 1 次），"
                                    "但这个会话拉到了安全墙还没检查过的新提交。修好之前，新信没有经过安全墙。")
        self.assertNotIn("canary", "\n".join(lines))
        self.assertNotIn("q" * 10, "\n".join(lines))
        self.assertIn("x canary", self.health_text())   # 正对照：main.py health 照旧给原文

    def test_sc22_warnings_seen_by_this_fetch_are_capped_too(self):
        self.put(two_projects(health.now()))
        paths = [f"docs/new-{index:02d}.md" for index in range(15)]
        (self.writer.repo / "docs").mkdir()
        for path in paths:
            (self.writer.repo / path).write_text("x\n", encoding="utf-8")
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "docs")
        self.writer.run("push", "origin", "main")
        lines = self.report(self.reader.repo)   # 没有已扫描的告警：这一段全是这次 fetch 看到的
        self.assertNotEqual(self.reader.pin("main"), self.pin)   # 正对照：报告自己的 fetch 拉到了新提交
        self.assertFalse(any(path in "\n".join(lines) for path in paths))
        self.assertIn("其他 15 个。具体内容请在审核窗口查看。（确认前请打开 Dot Bridge，或在托盘菜单点“立即扫描”）", "\n".join(lines))

    def test_sc23_long_warning_paths_and_authors_stay_in_review(self):
        self.put(two_projects(health.now()))
        long, short = "docs/" + "z" * 295, "docs/b.md"
        with self.store.edit() as state:
            state["repos"][ALPHA] = {"last_sha": self.pin, "pending_warnings": [long, short],
                                     "warning_authors": {short: ["m" * 250]}}
        text = "\n".join(self.report(self.reader.repo))
        self.assertIn("其他 2 个", text)
        self.assertNotIn("docs/", text)
        self.assertNotIn("m" * 10, text)

    def test_sc24_long_project_name_in_first_and_last_lines(self):
        name = "项目" * 4100
        self.alpha["name"] = name
        tool.validate_config(self.config)
        body = two_projects(health.now(), alpha=dict(cls="other", count=2, behind=2, seen=60))
        body["repos"][name] = body["repos"].pop(ALPHA)
        self.put(body)
        with self.store.edit() as state:
            state["repos"][name] = state["repos"].pop(ALPHA)
        self.push_letter()
        for encoding in ("utf-8", "ascii"):
            raw = io.BytesIO()
            stream = io.TextIOWrapper(raw, encoding=encoding, newline="\r\n")
            with self.subTest(encoding=encoding), contextlib.redirect_stdout(stream):
                code = tool.entry(["session-report", "--repo", str(self.reader.repo)], config=self.config,
                                  store=self.store, gh_runner=Mock(side_effect=OSError("不联网")))
                stream.flush()
                stdout = raw.getvalue().decode(encoding)
                self.assertEqual(code, 0)
                self.assertTrue(stdout.endswith("\r\n"))
                self.assertLessEqual(len(stdout), 8000)
                first, last = stdout.splitlines()[0], stdout.splitlines()[-1]
                for row, diagnosis in ((first, "本机拉到了安全墙还没检查过的提交（其他错误，连续 2 次）"),
                                       (last, "失败（其他错误，连续 2 次），但这个会话拉到了安全墙还没检查过的新提交")):
                    self.assertIn("项目".encode(encoding, "backslashreplace").decode(encoding), row)
                    self.assertIn(diagnosis.encode(encoding, "backslashreplace").decode(encoding), row)

    def test_sc24_the_budget_counts_what_is_printed(self):
        # stdout 编码不了中文时 _say 把它转义成 \uXXXX（一个字变六个）：预算按打印出来的样子算，
        # 整份照样不超过 REPORT_MAX，第一行照样最先、COV-1 那一行照样最后（0b）
        self.put(two_projects(health.now(), alpha=dict(cls="network", count=2, seen=360, text=NETWORK_TEXT)))
        self.warn(200)
        self.push_letter()

        def escaped(text):
            return text.encode("ascii", "backslashreplace").decode("ascii")
        # Installed command paths vary. Include enough room for the unescaped report.
        limit = sum(len(line) + 2 for line in self.report(self.reader.repo)) + 100
        with patch.object(tool, "REPORT_MAX", limit):   # 正对照：UTF-8 的 stdout 上整份放得下，转义之后就放不下了
            whole = self.report(self.reader.repo)
        self.assertFalse([line for line in whole if line.startswith("[bridge] （会话报告太长")], whole)
        self.assertGreater(sum(len(escaped(line)) + 1 for line in whole), limit)
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="ascii", errors="strict", newline="\n")
        with patch.object(tool, "REPORT_MAX", limit), contextlib.redirect_stdout(stream), \
                contextlib.redirect_stderr(io.StringIO()):
            code = tool.entry(["session-report", "--repo", str(self.reader.repo)], data=self.data, config=self.config,
                              store=self.store, gh_runner=Mock(side_effect=OSError("不联网")))
        stream.flush()
        text = raw.getvalue().decode("ascii")
        lines = text.splitlines()
        self.assertEqual(code, 0)
        self.assertLessEqual(len(text), limit)
        self.assertTrue(lines[0].startswith(escaped(f"[bridge] 安全墙：{ALPHA} 已离线")), lines[0])
        self.assertEqual(lines[-1], escaped(NETWORK_LINE))
        self.assertTrue(lines[-2].startswith(escaped("[bridge] （会话报告太长，后面省略了 ")), lines[-2])
        self.assertTrue(any(line.startswith(escaped("[bridge] 当前用户：Me。")) for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
