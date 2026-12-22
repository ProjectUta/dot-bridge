"""swall/verdict.py：判定、截止时刻、一次性读者、托盘状态和文字。

时间一律用像真的一样走的假时钟（tests/fakeclock.py），场景在 tests/helpers/scenarios.py。只有 V29 用真的时钟。"""
import ast
import contextlib
import copy
import dataclasses
import errno
import io
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import main as tool
from swall import health, verdict
from swall.state import Store
from tests.fakeclock import FakeClock
from tests.helpers import scenarios
from tests.helpers.scenarios import JUST, NETWORK_TEXT, REPO, UNKNOWN, _repo_error, ago, alive, healthy
from tests.test_footprint import forbidden

SOURCE = Path(verdict.__file__).resolve()
RUN = "0000000b"   # scenarios.healthy 里正在跑的那次运行
BAD = re.compile(r"None|\{|\}")   # 没填上的模板、漏出来的 None


def judge(h, now, anchor=0.0, alive_fn=alive):
    return verdict.evaluate(h, now, anchor, alive=alive_fn)


def scenario(name, clock=None):
    """场景 name 在 clock 这一刻的判定和场景本身。"""
    clock = clock or FakeClock()
    sc = scenarios.build(name, clock)
    return judge(scenarios.health_value(sc), clock(), sc["anchor"]), sc


def utc(hours):
    """固定时区的 localtime（时区在测试里注入，不碰本机设置）。"""
    return lambda wall: time.gmtime(wall + hours * 3600)


def hints(v):
    return [f.code for f in v.hints]


class DataCase(unittest.TestCase):
    """临时 data 目录（旁边可以放 installed_commit.txt）；begin/finish 注入假的自限、门铃和假时钟。"""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.clock = FakeClock()
        self.addCleanup(setattr, health, "_current", None)

    def put(self, name, value):
        if isinstance(value, str):
            (self.data / name).write_text(value, encoding="utf-8")
        else:
            self.assertTrue(health.write(self.data / name, value))

    def begin(self, **kwargs):
        options = dict(arm=Mock(), disarm=Mock(), signals=False, clock=self.clock, alive_fn=lambda entry: False)
        run = health.begin(self.data, **(options | kwargs))
        self.addCleanup(health._drop_hang, run)   # 先于删临时目录（Windows 上开着的文件删不掉）
        return run

    def finish(self, run, **kwargs):
        health.finish(run, **(dict(ring_fn=Mock(), clock=self.clock) | kwargs))

    def scan_round(self, error=None, *, behind=False):
        """一次像 scan 那样经钩子记下仓库的运行：error 是这个仓库的拉取错误（None 表示成功）。"""
        run = self.begin()
        health.note_repos([{"name": REPO}])
        self.assertTrue(health.repo_begin(REPO))
        if error is not None:
            health.repo_error(REPO, error, behind=behind)
            health.note_scan_errors([f"[{REPO}] {error}"])
        health.repos_done()
        self.finish(run, code=0 if error is None else 1)
        return self.record()

    def config_round(self):
        run = self.begin()
        health.note_failure("config", ValueError("config.json 数值无效：max_letter_bytes"))
        self.finish(run, code=1)
        return self.record()

    def record(self):
        return health.read(self.data / health.HEALTH)

    def lock(self):
        held = health.hold(self.data / health.TRAY_LOCK)
        self.assertIsNotNone(held)
        self.addCleanup(held.close)
        return held

    def one_shot(self, now=None):
        return verdict.one_shot(self.data, now or self.clock(), alive=alive)


class FakeClockTests(unittest.TestCase):
    def test_v0_fake_clock_moves_like_the_real_clocks(self):
        clock = FakeClock()
        start = clock()
        self.assertEqual(clock.advance(10), {k: v + 10 for k, v in start.items()})
        self.assertTrue(health.same_boot(start, clock()))
        self.assertEqual(health.slept(start, clock()), 0)
        # 睡眠：墙钟和连续时间走，醒着时间不走
        before = clock()
        after = clock.sleep(3600)
        self.assertEqual([after[k] - before[k] for k in ("wall", "awake", "cont")], [3600, 0, 3600])
        self.assertTrue(health.same_boot(before, after))
        self.assertEqual(health.slept(before, after), 3600)
        # 改时钟、换时区：只动墙钟；差得多了就不像同一次开机
        before = clock()
        after = clock.shift_wall(-3 * 3600)
        self.assertEqual((after["awake"], after["cont"]), (before["awake"], before["cont"]))
        self.assertFalse(health.same_boot(before, after))
        self.assertTrue(health.same_boot(before, clock.shift_wall(3 * 3600 + 60)))   # 净差 60 秒 < WALL_SLACK
        self.assertEqual(clock.set_wall(1_700_000_000), dict(clock(), wall=1_700_000_000.0))
        self.assertEqual((clock.awake, clock.cont), (before["awake"], before["cont"]))
        # 重启：醒着时间和连续时间从头开始，墙钟照走
        before = clock()
        after = clock.reboot(down=60, awake=30)
        self.assertEqual(after, {"wall": before["wall"] + 60, "awake": 30.0, "cont": 30.0})
        self.assertFalse(health.same_boot(before, after))
        self.assertEqual(clock.reboot(awake=10, cont=50)["cont"], 50.0)
        # ago：同一次开机、中间没睡过
        earlier = clock.ago(100)
        self.assertEqual(earlier, {k: v - 100 for k, v in clock().items()})
        self.assertEqual(health.slept(earlier, clock()), 0)


class EvaluateTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()

    def test_v1_fresh_run_is_ok_and_due_t_stale_after_it(self):
        h = healthy(self.clock())
        v = judge(h, self.clock())
        self.assertTrue(v.ok)
        self.assertEqual((v.state, v.red, v.hints, v.confirming, v.attempt_failed), ("ok", [], [], None, []))
        # 从最后一次开始或结束（较晚的）算起：这里是 5 秒前的结束
        self.assertEqual(v.due, h["last_end"]["at"]["awake"] + health.T_STALE)
        self.assertEqual((v.pending, v.last), (0, h["last_end"]))
        self.assertTrue(verdict.first_line(v, self.clock()).startswith("安全墙：正常，上次扫描 "))

    def test_v2_stopped_exactly_t_stale_after_the_last_run(self):
        h = healthy(self.clock(), start=10, end=5)
        self.clock.advance(health.T_STALE - 5 - 1)
        v = judge(h, self.clock())
        self.assertEqual(v.codes(), [])
        self.assertTrue(v.ok)
        self.assertEqual(v.due, self.clock()["awake"] + 1)
        self.clock.advance(1)
        v = judge(h, self.clock())
        self.assertEqual(v.codes(), ["STOPPED"])
        self.assertEqual(v.red[0].facts["seconds"], health.T_STALE)
        self.assertIn("没有运行（上次结束 ", verdict.reason(v.red[0], self.clock()))
        # 一次 800 秒的扫描刚结束：它跑着时计划任务不开新的（IgnoreNew），从它结束算起，不从它开始算起
        clock = FakeClock()
        h = healthy(clock(), start=800, end=10)
        self.assertGreaterEqual(verdict.age(h["last_start"]["at"], clock(), 0.0), health.T_STALE)
        self.assertTrue(judge(h, clock()).ok)
        clock.advance(health.T_STALE - 10 - 1)
        self.assertEqual(judge(h, clock()).codes(), [])
        clock.advance(1)
        self.assertEqual(judge(h, clock()).codes(), ["STOPPED"])
        # 结束记录是更早那次的，最新的一次开始之后死了：从这次开始算起
        clock = FakeClock()
        h = healthy(clock(), start=10, end=5)
        h["last_start"].update(run="0000000c", at=clock.ago(2))
        clock.advance(health.T_STALE - 2 - 1)
        self.assertEqual(judge(h, clock()).codes(), [])
        clock.advance(1)
        v = judge(h, clock())
        self.assertEqual(v.codes(), ["STOPPED"])
        self.assertIn("没有运行（上次开始 ", verdict.reason(v.red[0], clock()))

    def test_v3_sleep_is_not_red_and_stopped_comes_t_stale_after_waking(self):
        h = healthy(self.clock())
        self.clock.sleep(2 * 3600)
        wake = self.clock()["awake"]   # 托盘在唤醒时重新起算（锚点）
        for anchor in (0.0, wake):
            self.assertEqual(judge(h, self.clock(), anchor).codes(), [], anchor)
        self.assertEqual(judge(h, self.clock(), wake).confirming["why"], "no_end")   # 唤醒后还没见到运行
        self.clock.advance(health.T_STALE - 1)
        self.assertEqual(judge(h, self.clock(), wake).codes(), [])
        self.clock.advance(1)
        self.assertEqual(judge(h, self.clock(), wake).codes(), ["STOPPED"])
        self.assertEqual(self.clock()["awake"] - wake, health.T_STALE)

    def test_v4_clock_change_restarts_the_count_and_the_next_run_is_ok(self):
        for shift in (-3 * 3600, 3 * 3600):
            with self.subTest(shift=shift):
                clock = FakeClock()
                h = healthy(clock())
                clock.advance(100)
                clock.shift_wall(shift)
                changed = clock()["awake"]   # 托盘看到改时钟，重新起算
                v = judge(h, clock(), changed)
                self.assertEqual(v.codes(), [])
                self.assertFalse(v.ok)   # 改时钟之后还没见到运行：正在确认，不说正常
                self.assertEqual(v.confirming["why"], "no_end")
                clock.advance(health.T_STALE - 1)
                self.assertEqual(judge(h, clock(), changed).codes(), [])
                clock.advance(1)
                self.assertEqual(judge(h, clock(), changed).codes(), ["STOPPED"])   # 真停了照样红
                self.assertTrue(judge(healthy(clock()), clock(), changed).ok)    # 改时钟之后来了一次运行

    def test_v5_small_stamps_from_the_previous_boot_are_not_fresh(self):
        h = healthy(self.clock())
        h["last_end"].update(result="config", error={"type": None, "text": "坏了", "where": None})
        h["streak"]["failed"] = 5
        at = h["last_end"]["at"]
        self.assertTrue(verdict.fresh(at, self.clock(), 0.0))   # 正对照：这次开机里是新鲜的
        self.assertEqual(judge(h, self.clock()).codes(), ["FAILING"])
        now = self.clock.reboot(down=3600, awake=6000, cont=7000)
        self.assertTrue(at["awake"] <= now["awake"] and at["cont"] <= now["cont"])   # 两个读数都没有倒退
        self.assertTrue(now["cont"] - at["cont"] >= now["awake"] - at["awake"] - 2)
        self.assertFalse(health.same_boot(at, now))
        self.assertFalse(verdict.fresh(at, now, 0.0))
        v = judge(h, now)
        self.assertEqual(v.codes(), ["STOPPED", "NO_SUCCESS"])   # 这次开机 6000 秒都没有扫描：红，但不是 FAILING
        self.assertNotIn("LAST_FAILED", hints(v))

    def test_v6_hung_at_t_hang_and_a_reused_pid_is_not_alive(self):
        h = healthy(self.clock(), start=health.T_HANG - 1, end=health.T_HANG + 30, running=True)
        v = judge(h, self.clock())
        self.assertEqual(v.codes(), [])
        self.assertTrue(v.ok)
        self.assertEqual(v.alive_run, h["open"][RUN])
        self.assertEqual(v.due, self.clock()["awake"] + 1)
        self.clock.advance(1)
        self.assertEqual(judge(h, self.clock()).codes(), ["HUNG"])
        # created 两边都是 None（macOS 在 F 之前）：只看 pid。本进程活着 → HUNG。
        mine = copy.deepcopy(h)
        mine["last_start"].update(pid=os.getpid(), created=None)
        mine["open"][RUN].update(pid=os.getpid(), created=None)
        self.assertIs(health.alive(mine["open"][RUN]), True)
        self.assertEqual(judge(mine, self.clock(), alive_fn=health.alive).codes(), ["HUNG"])
        # pid 活着但 created 不同（pid 被复用）：不算活着，走 STOPPED（只有 Windows 记 created）
        if sys.platform == "win32":
            reused = copy.deepcopy(mine)
            reused["open"][RUN]["created"] = health.created(os.getpid()) + 10 ** 9
            self.assertIs(health.alive(reused["open"][RUN]), False)
            self.assertEqual(judge(reused, self.clock(), alive_fn=health.alive).codes(), ["STOPPED"])
        # 查不了（None）：绝不因此 HUNG；不到 T_HANG 只说正在确认，到了按停了算
        unknown = copy.deepcopy(h)
        unknown["open"][RUN]["pid"] = UNKNOWN
        self.clock.advance(-1)   # 回到 959 秒（假时钟只在测试里倒着走）
        v = judge(unknown, self.clock())
        self.assertEqual((v.codes(), v.confirming["why"]), ([], "liveness"))
        self.assertEqual(v.due, self.clock()["awake"] + 1)   # 到 T_HANG 时再看一次（它那时按停了算）
        self.clock.advance(1)
        self.assertEqual(judge(unknown, self.clock()).codes(), ["STOPPED"])
        # 两次活着的运行：看最老的那次，较新的那次不挡住 HUNG；会话那一行说的“这一次”是较新的
        clock = FakeClock()
        two = healthy(clock(), start=health.T_HANG, end=health.T_HANG + 30, running=True)
        two["open"]["0000000c"] = {"pid": scenarios.LIVE, "created": scenarios.CREATED, "at": clock.ago(10)}
        two["last_start"].update(run="0000000c", at=clock.ago(10))
        v = judge(two, clock())
        self.assertEqual((v.codes(), v.red[0].facts["seconds"]), (["HUNG"], health.T_HANG))
        self.assertEqual(v.alive_run["at"], clock.ago(10))

    def test_recent_unfinished_scan_cannot_inherit_previous_ok(self):
        h = healthy(self.clock(), start=5, end=10, running=True)
        for state, why in ((False, "unfinished"), (None, "liveness")):
            with self.subTest(state=state):
                v = judge(h, self.clock(), alive_fn=lambda entry: state)
                self.assertFalse(v.ok)
                self.assertEqual(v.confirming["why"], why)
                self.assertIn("正在确认", verdict.first_line(v, self.clock()))

    def test_live_open_with_missing_clock_cannot_report_normal_or_infer_hung_from_wall(self):
        now = self.clock()
        for key in ("awake", "cont"):
            for seconds in (20, health.T_HANG + 1):
                with self.subTest(key=key, seconds=seconds):
                    h = healthy(now, start=seconds, end=seconds + 10, running=True)
                    entry = h["open"][RUN]
                    entry["at"] = dict(entry["at"], **{key: None})
                    v = judge(h, now)
                    self.assertFalse(v.calm)
                    self.assertEqual(v.codes(), [])
                    self.assertEqual(v.alive_run, entry)
                    self.assertIn("正在确认", verdict.first_line(v, now))

    def test_hung_uses_start_before_anchor_and_ignores_previous_boot_pid(self):
        now = self.clock()
        h = healthy(now, start=1000, end=1005, running=True)
        anchor = now["awake"] - 100
        v = judge(h, now, anchor, alive_fn=lambda entry: True)
        self.assertEqual((v.codes(), v.red[0].facts["seconds"]), (["HUNG"], 1000))
        entry = h["open"][RUN]
        entry.update(created=None, at=dict(entry["at"], cont=now["cont"] + 100))
        probe = Mock(return_value=True)
        self.assertNotIn("HUNG", judge(h, now, anchor, alive_fn=probe).codes())
        probe.assert_not_called()

    def test_running_minutes_in_the_first_line_use_the_real_start(self):
        # 会话那一行的“这一次扫描已经进行了 N 分钟”和 HUNG 一样按真实开始时间算（health.run_age）。
        # 活着的那次在 600 秒前开始，之后墙钟被往回拨了 1 小时；另一次在 150 秒前正常结束。按锚点算会说 83 分钟。
        now = self.clock()
        h = healthy(now, start=200, end=150)
        started = ago(now, 600)
        started["wall"] -= 3600
        h["open"]["000000aa"] = {"pid": scenarios.LIVE, "created": scenarios.CREATED, "at": started}
        v = judge(h, now, alive_fn=lambda entry: True)
        self.assertEqual((v.codes(), v.ok, v.alive_run), ([], True, h["open"]["000000aa"]))
        self.assertEqual(health.run_age(started, now), 600)
        line = verdict.first_line(v, now)
        self.assertTrue(line.startswith("安全墙：正常，上次扫描 "), line)
        self.assertTrue(line.endswith("；这一次扫描已经进行了 10 分钟。"), line)

    def test_v7_interrupted_needs_a_fresh_start(self):
        v, _ = scenario("interrupted")
        self.assertEqual(v.codes(), ["INTERRUPTED"])
        self.assertEqual(v.red[0].facts["where"], "swall/backends.py:258")
        v, _ = scenario("interrupted" + JUST)
        self.assertEqual((v.codes(), hints(v)), ([], ["LAST_INTERRUPTED"]))
        self.assertTrue(v.hints[0].facts["current"])
        self.assertFalse(v.ok)
        # 上一次开机留下的 interrupted = 5：开机后什么都不说
        clock = FakeClock()
        sc = scenarios.build("interrupted", clock)
        h = scenarios.health_value(sc)
        h["streak"]["interrupted"] = 5
        clock.reboot(awake=100)
        v = judge(h, clock())
        self.assertNotIn("INTERRUPTED", v.codes())
        self.assertNotIn("LAST_INTERRUPTED", hints(v))

    def test_v8_config_once_is_a_hint_twice_failing(self):
        v, _ = scenario("failing-config" + JUST)
        self.assertEqual((v.codes(), hints(v)), ([], ["LAST_FAILED"]))
        self.assertTrue(v.hints[0].facts["current"])
        v, _ = scenario("failing-config")
        self.assertEqual(v.codes(), ["FAILING"])
        self.assertIn("config.json 数值无效：max_letter_bytes", verdict.reason(v.red[0], FakeClock()()))

    def test_v9_behind_needs_a_fresh_end(self):
        clock = FakeClock()
        sc = scenarios.build("behind", clock)
        h = scenarios.health_value(sc)
        self.assertEqual(judge(h, clock()).codes(), ["BEHIND"])
        clock.advance(1)
        self.assertEqual(judge(h, clock(), clock()["awake"]).codes(), [])   # 锚点之后还没有结束记录

    def test_v10_no_success_at_t_ok_without_notification_and_repo_fail_after_k_repo(self):
        v, _ = scenario("no-success-other" + JUST)
        self.assertEqual((v.codes(), hints(v)), ([], ["ATTEMPT_FAILED"]))
        v, _ = scenario("no-success-other")
        self.assertEqual(v.codes(), ["NO_SUCCESS"])
        self.assertEqual(v.red[0].facts["seconds"], health.T_OK)
        self.assertNotIn("NO_SUCCESS", verdict.NOTIFY)
        self.assertEqual(set(verdict.NOTIFY), set(verdict.ORDER[:9]) - {"NO_SUCCESS"})
        for name in ("repo-auth", "repo-roster", "repo-disk"):
            with self.subTest(name=name):
                v, _ = scenario(name)
                self.assertEqual((v.codes(), v.red[0].facts["count"]), (["REPO_FAIL"], health.K_REPO))
                v, _ = scenario(name + JUST)
                self.assertEqual((v.codes(), hints(v)), ([], ["ATTEMPT_FAILED"]))

    def test_v12_failed_streak_from_before_shutdown_waits_for_a_fresh_end(self):
        clock = FakeClock()
        h = scenarios.health_value(scenarios.build("failing-config", clock))
        h["streak"]["failed"] = 5
        clock.advance(10)
        tray_start = clock()["awake"]
        self.assertNotIn("FAILING", judge(h, clock(), tray_start).codes())   # 同一次开机，托盘刚启动
        clock.reboot(awake=60)
        for anchor in (0.0, clock()["awake"]):   # 一次性读者、托盘
            v = judge(h, clock(), anchor)
            self.assertNotIn("FAILING", v.codes())
            self.assertNotIn("LAST_FAILED", hints(v))
            self.assertEqual(v.confirming["why"], "no_end")

    def test_v13_no_success_when_busy_lock_lost_or_skipped(self):
        v, _ = scenario("no-success-busy")
        self.assertEqual(v.codes(), ["NO_SUCCESS"])
        self.assertEqual(v.red[0].facts["busy"], "busy")
        self.assertIn("scan.lock", verdict.reason(v.red[0], FakeClock()()))
        clock = FakeClock()
        h = scenarios.health_value(scenarios.build("no-success-busy", clock))
        h["last_end"]["result"] = "lock_lost"
        v = judge(h, clock())
        self.assertEqual((v.codes(), v.red[0].facts["busy"]), (["NO_SUCCESS"], "lock_lost"))
        v, _ = scenario("no-success-skipped")
        self.assertEqual(v.codes(), ["NO_SUCCESS"])
        self.assertIn("时间预算", verdict.reason(v.red[0], FakeClock()()))
        # 被跳过的仓库还带着上次的网络错误（fail_streak ≥ 1）：离线，不红（下一次它排在最前，第一步联网总是做）
        clock = FakeClock()
        h = scenarios.health_value(scenarios.build("no-success-skipped", clock))
        h["repos"][REPO].update(fail_streak=1, error={"class": "network", "text": NETWORK_TEXT, "at": clock.ago(1900)})
        v = judge(h, clock())
        self.assertEqual((v.codes(), hints(v)), ([], ["OFFLINE", "AI_WAITING"]))
        h["repos"][REPO]["error"]["class"] = "other"   # 正对照
        self.assertEqual(judge(h, clock()).codes(), ["NO_SUCCESS"])

    def test_v13_partial_for_40_minutes_is_only_a_hint(self):
        clock = FakeClock()
        h = healthy(clock())
        record = h["repos"][REPO]
        record.update(status="partial", cut=["analysis_count"], last_ok=clock.ago(2400))   # last_seen 是 5 秒前
        h["notes"]["analysis_waiting"] = 3
        v = judge(h, clock())
        self.assertEqual((v.codes(), hints(v)), ([], ["AI_WAITING"]))
        self.assertTrue(v.ok)
        self.assertEqual(v.hints[0].facts["count"], 3)
        self.assertTrue(verdict.first_line(v, clock()).startswith("安全墙：正常"))
        # 正对照：A2 时代的记录没有 last_seen，退回 last_ok，只会更严
        del record["last_seen"]
        self.assertEqual(judge(h, clock()).codes(), ["NO_SUCCESS"])
        # 次数上限、改动解读、@ 提醒留给下一次：都只是提示
        for cut, code in ((["analysis"], "AI_WAITING"), (["changes"], "AI_WAITING"), (["mention"], "MENTION_FAILED")):
            with self.subTest(cut=cut):
                h = healthy(clock())
                h["repos"][REPO].update(status="partial", cut=cut, last_ok=clock.ago(2400))
                v = judge(h, clock())
                self.assertEqual((v.codes(), hints(v)), ([], [code]))
                self.assertEqual(v.hints[0].facts["repos"], [REPO])

    def test_v14_repo_errors_does_not_suppress_repo_fail_or_behind(self):
        clock = FakeClock()
        h = healthy(clock())
        _repo_error(h, clock(), "auth", count=health.K_REPO, seen=200,
                    text="Git 操作失败（fetch）：fatal: Authentication failed", behind=health.K_BEHIND)
        self.assertEqual(h["last_end"]["result"], "repo_errors")
        v = judge(h, clock())
        self.assertEqual(v.codes(), ["BEHIND", "REPO_FAIL"])
        self.assertEqual({f.repo for f in v.red}, {REPO})
        self.assertEqual(v.attempt_failed, [REPO])

    def test_v15_no_file_states_and_the_t_stale_edge(self):
        clock = FakeClock()
        for state, value in (("missing", None), ("unreadable", health.UNREADABLE), ("schema", dict(healthy(clock()), schema=2)),
                             ("incomplete", {"schema": 1}), ("unreadable", ["schema", 1])):
            with self.subTest(state=state):
                anchor = clock()["awake"] - (health.T_STALE - 1)
                v = judge(value, clock(), anchor)
                self.assertEqual((v.state, v.codes(), v.confirming["why"]), (state, [], "file"))
                self.assertEqual(v.due, clock()["awake"] + 1)
                v = judge(value, clock(), anchor - 1)
                self.assertEqual((v.codes(), v.red[0].facts["state"]), (["NO_FILE"], state))
        v = judge(dict(healthy(clock()), schema=2), clock())
        self.assertIn("版本不一致", verdict.reason(v.red[0], clock()))

    def test_v16_ui_broken_needs_letters_and_a_fresh_end(self):
        for name, result in (("ui-error", "error"), ("ui-crashed", "crashed")):
            with self.subTest(name=name):
                v, _ = scenario(name)
                self.assertEqual((v.codes(), v.red[0].facts["result"]), (["UI_BROKEN"], result))
                v, _ = scenario(name + JUST)   # 没有待审
                self.assertEqual(v.codes(), [])
                clock = FakeClock()
                h = scenarios.health_value(scenarios.build(name, clock))
                clock.advance(1)
                self.assertNotIn("UI_BROKEN", judge(h, clock(), clock()["awake"]).codes())
        v, _ = scenario("ui-error")
        self.assertIn("WebView2", verdict.reason(v.red[0], FakeClock()()))
        v, _ = scenario("ui-crashed")
        self.assertIn("刚打开就退出", verdict.reason(v.red[0], FakeClock()()))
        # 只知道一个数：它大于 0 就够了
        clock = FakeClock()
        h = healthy(clock())
        h["ui"] = {"result": "error", "error": "需要 WebView2", "at": clock.ago(30)}
        self.assertEqual(judge(h, clock()).codes(), [])   # 正对照：这次的摘要说没有待审
        h["attention"] = {"letters": 3, "run": h["last_end"]["run"]}
        v = judge(h, clock())
        self.assertEqual((v.codes(), v.red[0].facts["letters"], v.pending), (["UI_BROKEN"], 3, 3))
        # 摘要是旧的（attention.run 不是 last_end.run）或者没有：不能据此说没有待审
        h["attention"] = {"letters": 0, "warnings": 0, "handed_off": 0, "run": "00000001"}
        v = judge(h, clock())
        self.assertEqual((v.codes(), v.red[0].facts["letters"]), (["UI_BROKEN"], None))
        self.assertIn("待审数不明", verdict.reason(v.red[0], clock()))
        del h["attention"]
        self.assertEqual(judge(h, clock()).codes(), ["UI_BROKEN"])
        del h["ui"]   # 审核窗口没出过错：缺 attention 照样正常（V17 的允许清单）
        self.assertTrue(judge(h, clock()).ok)


# V17：可以缺、可以是 null 而判定仍然正常的字段（其余字段缺了或是 null 都不许正常，F45、F66）。路径里仓库名和运行号写成 *。
OPTIONAL = re.compile(r"code|notes(\..+)?|attention(\..+)?|repos\.\*\.(run|last_try|last_ok)(\..+)?")
DELETE_OK = re.compile(
    r"repos\.\*\.last_seen"   # 退回 last_ok（只会更严）；两个都缺时另测
    r"|open\.\*")             # open 里的一条不是字段：没有它就是没在跑，下一次开始会把它算作死掉
NULL_OK = re.compile(
    r"last_start\.created|open\.\*\.created"   # created 取不到时写 null（macOS 在 F 之前）
    r"|last_end\.error"                       # 正常结束时就是 null
    r"|last_end\.started\.(awake|cont)")      # 只有 body_recovered 用它，缺钟时当作很旧
# 有活着的 open 条目时看它的时间；同一次运行已经结束时多久没有运行从结束算起（较晚的那个）。都不看 last_start 的钟，
# 缺了照样正常；结束记录是更早那次的时另测（不正常）。
START_NULL_OK = re.compile(r"last_start\.at\.(awake|cont)")


def key_paths(value, prefix=()):
    if isinstance(value, dict):
        for key, item in value.items():
            yield prefix + (key,)
            yield from key_paths(item, prefix + (key,))


def dotted(path):
    parts = list(path)
    if len(parts) > 1 and parts[0] in ("repos", "open"):
        parts[1] = "*"
    return ".".join(parts)


def mutated(h, path, how):
    h = copy.deepcopy(h)
    target = h
    for key in path[:-1]:
        target = target[key]
    if how == "delete":
        del target[path[-1]]
    else:
        target[path[-1]] = None
    return h


class MutationTests(unittest.TestCase):
    def calm_mutations(self, h, now, extra_null=None, only=None):
        """删掉或置空每一个键（不在允许清单里的；only 给出时只试这些）之后仍然 calm 的 (路径, 做法)；以及试了多少个。"""
        calm, tried = [], 0
        for path in key_paths(h):
            name = dotted(path)
            if only is not None and name not in only:
                continue
            for how in ("delete", "null"):
                allowed = OPTIONAL.fullmatch(name) or (DELETE_OK if how == "delete" else NULL_OK).fullmatch(name)
                if how == "null" and extra_null is not None and extra_null.fullmatch(name):
                    allowed = True
                if allowed:
                    continue
                tried += 1
                if judge(mutated(h, path, how), now).calm:
                    calm.append((name, how))
        return calm, tried

    def test_v17_a_missing_or_null_field_is_never_normal(self):
        clock = FakeClock()
        idle, running = healthy(clock()), healthy(clock(), start=20, end=40, running=True)
        for label, h in (("idle", idle), ("running", running)):
            with self.subTest(fixture=label):
                self.assertTrue(judge(h, clock()).ok)   # 正对照：没改过的记录是正常的
                calm, tried = self.calm_mutations(h, clock(), START_NULL_OK)
                self.assertEqual(calm, [])
                self.assertGreater(tried, 50)
        # last_seen 和 last_ok 都缺：从锚点算起，很旧
        both = copy.deepcopy(idle)
        del both["repos"][REPO]["last_seen"], both["repos"][REPO]["last_ok"]
        self.assertEqual(judge(both, clock()).codes(), ["NO_SUCCESS"])
        # last_start 的钟缺了，而结束记录是更早那次运行的（最新的一次开始后死了）：从那次结束算起，照样停了
        died = copy.deepcopy(idle)
        died["last_start"].update(run="0000000c")
        died["last_start"]["at"]["awake"] = None
        died["last_end"]["at"] = clock.ago(health.T_STALE)
        self.assertEqual(judge(died, clock()).codes(), ["STOPPED"])
        # 允许清单里的确实还是正常的（清单没写多）
        for path, how in ((("repos", REPO, "last_seen"), "delete"), (("last_end", "error"), "null"),
                          (("notes",), "delete"), (("attention",), "null"), (("code",), "delete")):
            with self.subTest(path=path, how=how):
                self.assertTrue(judge(mutated(idle, path, how), clock()).calm)
        # 正对照：放宽 _valid 之后，判定用不到的 last_start.pid 缺了、空了都被报出来
        with patch.object(verdict, "_valid", return_value=True):
            calm, tried = self.calm_mutations(idle, clock(), only={"last_start.pid"})
        self.assertEqual((calm, tried), ([("last_start.pid", "delete"), ("last_start.pid", "null")], 2))


class MetaTests(unittest.TestCase):
    @staticmethod
    def pair_problems(pairs, codes):
        """每个红色代码都要有一对场景：刚好红（有这个代码）和刚好不红（一个红都没有）。"""
        problems = []
        for code in codes:
            name = pairs.get(code)
            if name is None:
                problems.append(f"{code}：没有场景")
                continue
            try:
                v, _ = scenario(name)
                twin, _ = scenario(name + JUST)
            except KeyError as e:
                problems.append(f"{code}：{e}")
                continue
            if code not in v.codes():
                problems.append(f"{name} 没有 {code}")
            if twin.red:
                problems.append(f"{name}{JUST} 也红：{twin.codes()}")
        return problems

    def test_v18_every_red_code_has_a_just_true_and_just_false_scenario(self):
        codes = [code for code in verdict.ORDER if code != "TRAY_SELF"]   # TRAY_SELF 的一对在托盘的测试里
        self.assertEqual(self.pair_problems(scenarios.PAIRS, codes), [])
        # 正对照：少一对、配错一对都会被发现
        reduced = {code: name for code, name in scenarios.PAIRS.items() if code != "HUNG"}
        self.assertEqual(self.pair_problems(reduced, codes), ["HUNG：没有场景"])
        self.assertEqual(len(self.pair_problems(dict(scenarios.PAIRS, HUNG="stopped"), codes)), 1)
        for name, code in scenarios.RED.items():
            with self.subTest(name=name):
                v, _ = scenario(name)
                self.assertIn(code, v.codes())
                twin, _ = scenario(name + JUST)
                self.assertEqual(twin.codes(), [])
        for name, expected in scenarios.CALM.items():
            with self.subTest(name=name):
                v, _ = scenario(name)
                self.assertEqual(v.codes(), [])
                if expected == ("confirming",):
                    self.assertIsNotNone(v.confirming)
                else:
                    self.assertEqual((tuple(hints(v)), v.confirming), (expected, None))


class RecoveredTests(unittest.TestCase):
    def test_v19_body_recovered(self):
        clock = FakeClock()
        opened = clock()
        clock.advance(100)
        h = healthy(clock(), start=50, end=10)   # 事件开启之后才开始的运行
        self.assertTrue(verdict.body_recovered(h, opened))
        for result, expected in (("ok", True), ("repo_errors", True), ("failed", False), ("config", False),
                                 ("crash", False), ("busy", False), ("lock_lost", False), ("terminated", False)):
            with self.subTest(result=result):
                h["last_end"]["result"] = result
                self.assertIs(verdict.body_recovered(h, opened), expected)
        h["last_end"]["result"] = "ok"
        h["last_end"]["started"] = ago(opened, 1)   # 开启之前就开始了
        self.assertFalse(verdict.body_recovered(h, opened))
        # 事件开着时改了时钟：之后开始的运行照样能关掉它
        for shift in (-3 * 3600, 3 * 3600):
            h["last_end"]["started"] = dict(clock(), wall=clock()["wall"] + shift)
            self.assertTrue(verdict.body_recovered(h, opened), shift)
        # 不是同一次开机：重启之后醒着时间比 opened 还多，但连续时间对不上（重启后从 0 开始）
        other = FakeClock(wall=clock()["wall"], awake=opened["awake"] + 500, cont=opened["awake"] + 500)
        self.assertGreater(other()["awake"], opened["awake"])
        h["last_end"]["started"] = other()
        self.assertFalse(verdict.body_recovered(h, opened))
        for broken in (None, health.UNREADABLE, {}, {"last_end": None}):
            self.assertFalse(verdict.body_recovered(broken, opened))

    def test_v20_repo_recovered(self):
        clock = FakeClock()
        opened = clock()
        clock.advance(100)
        h = healthy(clock())
        self.assertTrue(verdict.repo_recovered(h, REPO, opened))
        record = h["repos"][REPO]
        record.update(status="partial", cut=["analysis"], last_ok=ago(opened, 60))   # partial 也算拉到了
        self.assertTrue(verdict.repo_recovered(h, REPO, opened))
        record["last_seen"] = ago(opened, 1)
        self.assertFalse(verdict.repo_recovered(h, REPO, opened))
        del record["last_seen"]
        record["last_ok"] = clock()   # A2 时代的记录：退回 last_ok
        self.assertTrue(verdict.repo_recovered(h, REPO, opened))
        del record["last_ok"]
        self.assertFalse(verdict.repo_recovered(h, REPO, opened))
        self.assertFalse(verdict.repo_recovered(h, "别的仓库", opened))
        self.assertFalse(verdict.repo_recovered(None, REPO, opened))
        record["last_seen"] = dict(clock(), wall=clock()["wall"] - 3 * 3600)   # 事件开着时墙钟往回拨了 3 小时
        self.assertTrue(verdict.repo_recovered(h, REPO, opened))


class RunTests(DataCase):
    """用 health 的 begin/finish 和扫描钩子写出来的真记录判（V7、V8、V9、V10、V11、V12 的另一半）。"""

    def test_first_failure_starts_offline_clock_and_reboot_resets_it(self):
        error = RuntimeError(NETWORK_TEXT)
        self.clock.advance(7 * 3600)
        self.assertFalse(judge(self.scan_round(error), self.clock()).red)
        self.clock.advance(7 * 3600)
        self.assertEqual(judge(self.scan_round(error), self.clock()).codes(), ["NO_SUCCESS"])
        self.clock.reboot(down=8 * 3600, awake=60)
        self.assertFalse(judge(self.scan_round(error), self.clock()).red)

    def test_long_offline_and_wake(self):
        error = RuntimeError(NETWORK_TEXT)
        self.scan_round()
        self.clock.advance(6 * 3600 - 1)
        self.assertFalse(judge(self.scan_round(error), self.clock()).red)
        self.clock.advance(2)
        report = self.scan_round(error)
        v = judge(report, self.clock())
        self.assertEqual(v.codes(), ["NO_SUCCESS"])
        self.assertIn("已 6 小时没扫描，连不上 GitHub", verdict.first_line(v, self.clock()))
        self.clock.sleep(8 * 3600)
        self.assertFalse(judge(report, self.clock()).red)
        self.assertEqual(judge(self.scan_round(error), self.clock()).codes(), ["NO_SUCCESS"])
        self.assertFalse(judge(self.scan_round(), self.clock()).red)

    def test_v7_two_unexplained_deaths_recorded_by_begin_turn_interrupted(self):
        for _ in range(2):
            health._drop_hang(self.begin())   # 进程死了：没有结束，自限文件是空的
            self.clock.advance(60)
        run = self.begin()
        record = self.record()
        self.assertEqual(record["streak"]["interrupted"], 2)
        v = judge(record, self.clock(), alive_fn=lambda entry: entry is record["open"].get(run.id))
        self.assertEqual(v.codes(), ["INTERRUPTED"])
        self.assertIn("位置不明", verdict.reason(v.red[0], self.clock()))
        self.finish(run, code=0)   # 跑完一次就清零
        self.assertNotIn("INTERRUPTED", judge(self.record(), self.clock()).codes())

    def test_v8_repo_errors_twenty_times_never_failing(self):
        self.scan_round()
        for _ in range(20):
            self.clock.advance(60)
            record = self.scan_round(RuntimeError("Git 操作失败（fetch）：fatal: early EOF"))
        self.assertEqual((record["last_end"]["result"], record["streak"]["failed"]), ("repo_errors", 0))
        v = judge(record, self.clock())
        self.assertNotIn("FAILING", v.codes())
        self.assertEqual(v.codes(), [])   # 20 分钟：还不到 T_OK
        self.assertEqual(hints(v), ["ATTEMPT_FAILED"])
        # 整次失败两次才红
        self.clock.advance(60)
        self.assertEqual(judge(self.config_round(), self.clock()).codes(), [])
        self.clock.advance(60)
        v = judge(self.config_round(), self.clock())
        self.assertEqual(v.codes(), ["FAILING"])
        self.assertIn("config.json 数值无效：max_letter_bytes", verdict.reason(v.red[0], self.clock()))

    def test_v9_network_twenty_times_is_a_hint_and_behind_twice_is_red(self):
        self.scan_round()
        for _ in range(20):
            self.clock.advance(60)
            record = self.scan_round(RuntimeError(NETWORK_TEXT))
        self.assertEqual((record["repos"][REPO]["error"]["class"], record["repos"][REPO]["fail_streak"]), ("network", 20))
        v = judge(record, self.clock())
        self.assertEqual((v.codes(), hints(v)), ([], ["OFFLINE"]))
        for _ in range(60):   # 再离线一小时也不红
            self.clock.advance(60)
            self.assertEqual(judge(self.scan_round(RuntimeError(NETWORK_TEXT)), self.clock()).codes(), [])
        self.clock.advance(60)
        self.scan_round(RuntimeError(NETWORK_TEXT), behind=True)
        self.assertEqual(judge(self.record(), self.clock()).codes(), [])
        self.clock.advance(60)
        v = judge(self.scan_round(RuntimeError(NETWORK_TEXT), behind=True), self.clock())
        self.assertEqual(v.codes(), ["BEHIND"])
        self.assertIn("Could not resolve host", verdict.reason(v.red[0], self.clock()))

    def test_v10_auth_roster_disk_three_times_is_repo_fail(self):
        errors = {"auth": RuntimeError("Git 操作失败（fetch）：fatal: Authentication failed for 'https://github.com/o/r.git/'"),
                  "roster": ValueError(health.ROSTER),
                  "disk": OSError(errno.ENOSPC, "No space left on device")}
        for cls, error in errors.items():
            with self.subTest(cls=cls):
                (self.data / health.HEALTH).unlink(missing_ok=True)
                self.scan_round()
                for count in range(1, health.K_REPO + 1):
                    self.clock.advance(60)
                    v = judge(self.scan_round(error), self.clock())
                    self.assertEqual(v.codes(), [] if count < health.K_REPO else ["REPO_FAIL"], count)
                self.assertEqual(v.red[0].facts["class"], cls)

    def test_v11_two_hours_of_quick_scans_are_never_red(self):
        for _ in range(120):
            record = self.scan_round()
            self.assertTrue(judge(record, self.clock()).ok)
            self.clock.advance(60)
        self.assertTrue(judge(self.scan_round(), self.clock()).ok)

    def test_v12_failed_five_times_before_shutdown_then_a_fresh_failure(self):
        for _ in range(5):
            record = self.config_round()
            self.clock.advance(60)
        self.assertEqual(record["streak"]["failed"], 5)
        self.clock.reboot(awake=60)
        for anchor in (0.0, self.clock()["awake"]):
            self.assertNotIn("FAILING", judge(record, self.clock(), anchor).codes())
        v = judge(self.config_round(), self.clock(), self.clock()["awake"])
        self.assertEqual(v.codes(), ["FAILING"])


class OneShotTests(DataCase):
    def setUp(self):
        super().setUp()
        self.tray_lock = self.lock()   # Dot Bridge 在运行；没在运行时的说法见 tests/test_running.py

    def test_v21_after_boot_confirming_until_t_stale(self):
        self.put(health.HEALTH, healthy(self.clock()))
        self.clock.reboot(awake=health.T_STALE - 1)
        v = self.one_shot()
        self.assertEqual((v.codes(), v.confirming["why"], v.anchor), ([], "no_end", 0.0))
        self.assertIn("正在确认", verdict.first_line(v, self.clock()))
        self.clock.advance(1)
        self.assertEqual(self.one_shot().codes(), ["STOPPED"])
        # 没有 health.json：同样两级
        (self.data / health.HEALTH).unlink()
        clock = FakeClock(awake=health.T_STALE - 1)
        v = self.one_shot(clock())
        self.assertEqual((v.codes(), v.confirming["why"]), ([], "file"))
        self.assertEqual(self.one_shot(clock.advance(1)).codes(), ["NO_FILE"])

    def test_v21_after_sleep_confirming_until_t_stale_wake(self):
        h = healthy(self.clock(), start=10, end=5)
        self.put(health.HEALTH, h)
        self.clock.sleep(3600)
        self.clock.advance(health.T_STALE_WAKE - 5 - 1)   # 从最后一次运行（5 秒前结束）算起
        self.assertEqual(judge(h, self.clock()).codes(), ["STOPPED"])   # evaluate 只说现在成立的
        v = self.one_shot()
        self.assertEqual((v.codes(), v.confirming["why"]), ([], "wake"))
        self.assertIn("正在确认", verdict.first_line(v, self.clock()))
        self.clock.advance(1)
        self.assertEqual(self.one_shot().codes(), ["STOPPED"])
        # 睡得不到 SLEPT_MIN：门槛还是 T_STALE
        clock = FakeClock()
        self.put(health.HEALTH, healthy(clock(), start=10, end=5))
        clock.sleep(health.SLEPT_MIN)
        clock.advance(health.T_STALE - 5)
        self.assertEqual(self.one_shot(clock()).codes(), ["STOPPED"])
        # 睡过之后又改了时钟：照样按睡过算（只看两个单调钟）
        clock = FakeClock()
        self.put(health.HEALTH, healthy(clock(), start=10, end=5))
        clock.sleep(3600)
        clock.shift_wall(-3 * 3600)
        clock.advance(health.T_STALE_WAKE - 5 - 1)
        v = self.one_shot(clock())
        self.assertEqual((v.codes(), v.confirming["why"]), ([], "wake"))

    def test_v21_first_scan_after_a_late_login_is_confirming_not_red(self):
        # 开机后在登录界面等了 6 小时（夜里更新重启），或者注销了 2 小时：登录触发的第一次扫描正在跑
        for label in ("reboot", "logoff"):
            with self.subTest(label):
                clock = FakeClock()
                h = healthy(clock())
                if label == "reboot":
                    clock.reboot(down=600, awake=6 * 3600)
                else:
                    clock.advance(2 * 3600)
                start = clock.ago(30)
                h["last_start"] = {"run": "0000000c", "pid": scenarios.LIVE, "created": scenarios.CREATED, "at": start}
                h["open"] = {"0000000c": {"pid": scenarios.LIVE, "created": scenarios.CREATED, "at": start}}
                self.put(health.HEALTH, h)
                v = self.one_shot(clock())
                self.assertEqual((v.codes(), v.confirming["why"], v.anchor), ([], "no_end", start["awake"]))
                self.assertTrue(verdict.first_line(v, clock()).startswith("安全墙：正在确认"))
                self.assertEqual(judge(h, clock()).codes(), ["NO_SUCCESS"])   # 负对照：从开机算起就误报了
                # 它跑满 T_HANG 还没结束：照样 HUNG（按它真正的年龄）
                clock.advance(health.T_HANG - 30 - 1)
                self.assertEqual(self.one_shot(clock()).codes(), [])
                clock.advance(1)
                self.assertEqual(self.one_shot(clock()).codes(), ["HUNG"])
                # 它死了：不再从它开始算，仓库多久没拉到照样红
                h["open"]["0000000c"]["pid"] = scenarios.DEAD
                self.put(health.HEALTH, h)
                v = self.one_shot(clock())
                self.assertEqual(v.anchor, 0.0)
                self.assertIn("NO_SUCCESS", v.codes())
        # 平常（上一次结束不到 T_STALE 之前）不挪锚点；别的活着的运行在时也不挪（它的 HUNG 照样报）
        clock = FakeClock()
        h = healthy(clock(), start=20, end=40, running=True)
        self.put(health.HEALTH, h)
        self.assertEqual(self.one_shot(clock()).anchor, 0.0)
        h["last_end"]["at"] = clock.ago(20 + health.T_STALE - 1)
        self.put(health.HEALTH, h)
        self.assertEqual(self.one_shot(clock()).anchor, 0.0)
        h["last_end"]["at"] = clock.ago(20 + health.T_STALE)
        self.put(health.HEALTH, h)
        self.assertEqual(self.one_shot(clock()).anchor, h["last_start"]["at"]["awake"])
        h["open"]["00000001"] = {"pid": scenarios.LIVE, "created": scenarios.CREATED, "at": clock.ago(health.T_HANG)}
        self.put(health.HEALTH, h)
        v = self.one_shot(clock())
        self.assertEqual((v.anchor, v.codes()), (0.0, ["HUNG"]))
        # 查不了（None）的新运行也算在跑；查不了的旧条目不挡
        h["open"] = {"0000000b": dict(h["open"]["0000000b"], pid=UNKNOWN),
                     "00000001": dict(h["open"]["00000001"], pid=UNKNOWN)}
        self.put(health.HEALTH, h)
        self.assertEqual(self.one_shot(clock()).anchor, h["last_start"]["at"]["awake"])

    def test_v4_one_shot_after_a_clock_change_counts_from_the_newest_changed_record(self):
        for shift in (-3 * 3600, 3 * 3600):
            with self.subTest(shift=shift):
                clock = FakeClock()
                h = healthy(clock(), start=10, end=5)
                self.put(health.HEALTH, h)
                clock.advance(100)
                clock.shift_wall(shift)
                v = self.one_shot(clock())
                self.assertEqual(v.codes(), [])
                self.assertEqual(v.anchor, h["last_end"]["at"]["awake"])   # 改时钟之前最晚的记录
                clock.advance(health.T_STALE - 105 - 1)
                self.assertEqual(self.one_shot(clock()).codes(), [])
                clock.advance(1)
                self.assertEqual(self.one_shot(clock()).codes(), ["STOPPED"])   # 停了照样红
        # 改时钟之后的第一次运行 scan.lock 被占（或者跳过了这个仓库）：仓库是 70 秒前拉到的，不是从开机算起
        for result, status in (("busy", "ok"), ("ok", "skipped")):
            with self.subTest(result=result, status=status):
                clock = FakeClock()
                h = healthy(clock(), start=10, end=5)
                clock.advance(60)
                clock.shift_wall(-3 * 3600)
                h["last_start"] = {"run": "0000000c", "pid": scenarios.DEAD, "created": scenarios.CREATED,
                                   "at": clock.ago(5)}
                h["last_end"] = {"run": "0000000c", "started": clock.ago(5), "at": clock.ago(4), "result": result,
                                 "error": None}
                h["repos"][REPO]["status"] = status
                self.put(health.HEALTH, h)
                self.assertGreaterEqual(clock()["awake"], health.T_OK)   # 从开机算起就够 NO_SUCCESS 了
                v = self.one_shot(clock())
                self.assertEqual(v.codes(), [])
                self.assertEqual(v.anchor, h["repos"][REPO]["last_seen"]["awake"])
                self.assertEqual(verdict.age(h["repos"][REPO]["last_seen"], clock(), v.anchor), 65)

    def test_v22_anchor_is_borrowed_from_a_living_tray(self):
        h = healthy(self.clock(), start=health.T_STALE + 100, end=health.T_STALE + 95)   # 400 秒没有开始
        self.put(health.HEALTH, h)
        wake = self.clock.ago(100)   # 托盘 100 秒前重新起算（例如屏幕亮起）
        self.assertEqual(self.one_shot().codes(), ["STOPPED"])
        self.put("tray.json", {"schema": 1, "last_check": self.clock.ago(health.TRAY_WRITE_EVERY + health.CAP - 1),
                               "anchor": wake})
        v = self.one_shot()
        self.assertEqual((v.anchor, v.codes()), (wake["awake"], []))
        with patch.object(health, "lock_held", return_value=None):   # 查不了锁：不知道托盘在不在跑，不借
            self.assertEqual(self.one_shot().codes(), ["STOPPED"])
        self.put("tray.json", {"schema": 1, "last_check": self.clock.ago(health.TRAY_WRITE_EVERY + health.CAP + 1),
                               "anchor": wake})
        self.assertEqual(self.one_shot().anchor, 0.0)   # 托盘太久没写：不借
        self.put("tray.json", {"schema": 1, "last_check": self.clock.ago(10), "anchor": dict(wake, wall=0)})
        self.assertEqual(self.one_shot().anchor, 0.0)   # 锚点不是这次开机的
        self.put("tray.json", {"schema": 1, "last_check": self.clock.ago(10), "anchor": wake})
        self.assertEqual(self.one_shot().anchor, wake["awake"])
        self.tray_lock.close()
        self.assertEqual(self.one_shot().anchor, 0.0)   # 锁没人持有：托盘没在跑
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), sorted([health.HEALTH, health.TRAY_LOCK, "tray.json"]))

    def test_v23_clocks_that_cannot_be_read(self):
        broken = lambda: {"wall": self.clock()["wall"], "awake": None, "cont": None}   # noqa: E731
        run = self.begin(clock=broken)
        self.finish(run, code=0, clock=broken)
        record = self.record()
        self.assertEqual(record["last_end"]["result"], "ok")
        self.assertEqual(record["open"], {})
        self.assertIsNone(record["last_start"]["at"]["awake"])
        # 记录里的钟是 None：当作很旧，不说正常
        v = self.one_shot()
        self.assertFalse(v.ok)
        self.assertNotIn("正常", verdict.first_line(v, self.clock()))
        # 读者自己的钟读不出
        for now in (broken(), {"wall": None, "awake": 1.0, "cont": 1.0}, None):
            with self.subTest(now=now):
                v = self.one_shot(now) if now is not None else judge(record, None)
                self.assertEqual(v.state, "clock")
                self.assertFalse(v.ok or v.calm)
                self.assertIn("时钟读不出", verdict.first_line(v, now))
        with patch.object(health, "_awake", side_effect=OSError("坏了")), \
                patch.object(health, "_cont", side_effect=OSError("坏了")):
            stamp = health.now()
        self.assertEqual((stamp["awake"], stamp["cont"]), (None, None))
        self.assertIsInstance(stamp["wall"], float)
        lines = verdict.report_lines(self.data, stamp)
        self.assertEqual(lines[0], "[bridge] 安全墙：状态读不出（本机的时钟读不出，没法判断扫描是否按时）。")

    def test_v25_tray_status(self):
        def codes(tray):
            if tray is None:
                (self.data / "tray.json").unlink(missing_ok=True)
            else:
                self.put("tray.json", dict(tray, schema=1))
            return [f.code for f in verdict.tray_status(self.data, self.clock())]

        # 没人持有 tray.lock：没在运行由首行说，这里只说它为什么起不来；使用者退出之后不再提
        self.tray_lock.close()
        failed = {"status": "import_error", "error": "No module named 'x'", "last_check": self.clock.ago(30)}
        self.assertEqual(codes({"last_check": self.clock.ago(2000), "icon_ok": False}), [])
        self.assertEqual(codes(None), [])
        self.assertEqual(codes(failed), ["IMPORT_ERROR"])
        self.assertEqual(codes(dict(failed, left="error")), ["IMPORT_ERROR"])
        self.assertEqual(codes(dict(failed, left="quit")), [])
        held = self.lock()
        self.assertEqual(codes(dict(failed, left="quit")), ["IMPORT_ERROR"])
        # 持有着：卡住、图标、版本
        self.assertEqual(codes({"last_check": self.clock.ago(health.T_TRAY_STUCK - 1)}), [])
        self.assertEqual(codes({"last_check": self.clock.ago(health.T_TRAY_STUCK)}), ["STUCK"])
        for seconds, expected in ((health.T_TRAY_STUCK, []), (health.T_TRAY_STUCK + 599, []),
                                  (health.T_TRAY_STUCK + 600, ["STUCK"])):
            slept = self.clock.ago(seconds)
            slept["cont"] -= health.SLEPT_MIN + 1   # 之间睡过：多给 10 分钟，不多不少
            self.assertEqual(codes({"last_check": slept}), expected, seconds)
        self.assertEqual(codes({"last_check": self.clock.ago(10), "icon_ok": False}), ["NO_ICON"])
        self.assertEqual(codes({"last_check": self.clock.ago(10), "icon_ok": True, "code": "abc1234"}), [])
        (self.root / "installed_commit.txt").write_text("def5678\n", encoding="utf-8")
        self.assertEqual(codes({"last_check": self.clock.ago(10), "code": "abc1234"}), ["OLD_VERSION"])
        self.assertEqual(codes({"last_check": self.clock.ago(10), "code": "def5678"}), [])
        self.assertEqual(codes({"status": "import_error", "error": "坏了", "last_check": self.clock.ago(2000)}),
                         ["IMPORT_ERROR"])   # 启动失败的托盘不再算卡住
        # 一小时内启动了几次
        wall = self.clock()["wall"]
        restarts = {"last_check": self.clock.ago(10), "errors": ["旧的", "最后的错误"]}
        self.assertEqual(codes(dict(restarts, starts=[wall - 10, wall - 20, wall - 30])), ["RESTARTS"])
        self.assertIn("最后的错误", verdict.tray_text(verdict.tray_status(self.data, self.clock())[0]))
        self.assertEqual(codes(dict(restarts, starts=[wall - 10, wall - 20, wall - health.STARTS_WINDOW])), [])
        self.assertEqual(codes(dict(restarts, starts=[wall - 10, wall - 20, wall + 30, "x"])), [])
        held.close()
        # 锁查不了：不说托盘在不在跑
        with patch.object(health, "lock_held", return_value=None):
            self.assertEqual(codes({"last_check": self.clock.ago(5000)}), [])

    def test_v26_pause_is_capped_and_never_hides_red(self):
        now = self.clock()
        self.assertIsNone(verdict.pause_until(self.data, now))   # 没有 tray.json
        wall = now["wall"]
        for until, shown in ((wall + 3600, True), (wall + health.PAUSE_MAX, True), (wall + health.PAUSE_MAX + 1, False),
                             (wall, False), (wall - 60, False), ("明天", False), (None, False), (True, False)):
            with self.subTest(until=until):
                self.put("tray.json", {"schema": 1, "pause_until_wall": until})
                self.assertEqual(verdict.pause_until(self.data, now), until if shown else None)
        self.put("tray.json", "{坏")
        self.assertIsNone(verdict.pause_until(self.data, now))
        # 暂停 + 停了：照样红，暂停那一行在后面
        sc = scenarios.build("paused-stopped", self.clock)
        scenarios.write(self.data, sc)
        lines = verdict.report_lines(self.data, self.clock())
        self.assertTrue(lines[0].startswith("[bridge] 安全墙异常：扫描已经"), lines)
        self.assertRegex(lines[-1], r"^\[bridge\] 提醒暂停到 .+（托盘里设的）。$")

    def test_session_omits_error_text_that_health_details_retain(self):
        now = self.clock()
        h = healthy(now)
        raw = "fatal: 20261209-0100-信件标题.md"
        _repo_error(h, now, "other", count=2, seen=1800, behind=2, text=raw)
        h["streak"]["failed"] = 2
        h["last_end"].update(result="failed", error={"text": raw})
        self.put(health.HEALTH, h)
        self.assertNotIn(raw, "\n".join(verdict.report_lines(self.data, now)))
        self.assertIn(raw, "\n".join(verdict.cli_lines(self.data, now)))

    def test_status_checker_error_has_a_separate_hint(self):
        now = self.clock()
        record = healthy(now)
        record["notes"]["status_errors"] = 1
        finding, = [f for f in judge(record, now).hints if f.code == "STATUS_FAILED"]
        self.assertIn("状态文件检查失败，先不要读（1 个）", verdict.hint_text(finding, now))

    def test_v27_every_template_fills(self):
        seen = set()
        for name in scenarios.NAMES:
            with self.subTest(name=name):
                clock = FakeClock()
                sc = scenarios.build(name, clock)
                now = clock()
                v = judge(scenarios.health_value(sc), now, sc["anchor"])
                scenarios.write(self.data, sc)
                texts = [verdict.first_line(v, now), *(verdict.reason(f, now) for f in v.red),
                         *(verdict.hint_text(f, now) for f in v.hints), *verdict.cli_lines(self.data, now, verdict=v),
                         *verdict.report_lines(self.data, now)]
                for text in texts:
                    self.assertIsNone(BAD.search(text), text)
                    self.assertNotIn("  ", text)
                for line in verdict.cli_lines(self.data, now, verdict=v):
                    self.assertTrue(line.endswith("。"), line)
                seen |= {f.code for f in v.red + v.hints}
        self.assertEqual(seen & set(verdict.ORDER), set(verdict.ORDER) - {"TRAY_SELF"})
        # 场景里没有的提示、各种正在确认、睡眠前、正在跑的那一次、托盘的每一种
        now = self.clock()
        extra = [verdict.Finding("AI_FAILED", "hint", None, {"count": 2, "text": None}),
                 verdict.Finding("AI_FAILED", "hint", None, {"count": 1, "text": "Claude 没登录"}),
                 verdict.Finding("AI_WAITING", "hint", None, {"count": 0, "repos": [REPO], "budget_cut": False}),
                 verdict.Finding("AI_WAITING", "hint", None, {"count": 0, "repos": [], "budget_cut": True}),
                 verdict.Finding("STATUS_FAILED", "hint", None, {"count": 1}),
                 verdict.Finding("EXPLAIN_FAILED", "hint", None, {"count": 1}),
                 verdict.Finding("MENTION_FAILED", "hint", None, {"count": 1, "repos": []}),
                 verdict.Finding("MENTION_FAILED", "hint", None, {"count": 0, "repos": [REPO]}),
                 verdict.Finding("LAST_INTERRUPTED", "hint", None, {"where": None, "since": None, "current": False}),
                 verdict.Finding("LAST_FAILED", "hint", None, {"result": "failed", "error": None, "current": True}),
                 verdict.Finding("OFFLINE", "hint", REPO, {"class": "network", "count": 3, "seconds": 9000,
                                                           "seen": None, "text": None})]
        texts = [verdict.hint_text(f, now) for f in extra]
        self.assertEqual({f.code for f in extra} | seen, seen | set(verdict.HINTS))
        tray = {"STUCK": {"seconds": 1000}, "IMPORT_ERROR": {"text": None}, "NO_ICON": {}, "OLD_VERSION": {"tray": "a", "installed": "b"},
                "RESTARTS": {"count": 3, "text": None}}
        self.assertEqual(set(tray), set(verdict.TRAY))
        texts += [verdict.tray_text(verdict.Finding(code, "hint", None, facts)) for code, facts in tray.items()]
        for why in ("file", "no_end", "no_repos", "liveness", "wake"):
            texts.append(verdict.first_line(verdict.Verdict(confirming={"why": why, "seconds": 400}), now))
        h = healthy(self.clock(), start=health.T_STALE + 60, end=health.T_STALE + 100, running=True)
        at = h["last_end"]["at"]
        h["last_end"]["at"] = dict(at, wall=at["wall"] - 600, cont=at["cont"] - 600)   # 之后睡了 10 分钟
        v = judge(h, now)
        running = verdict.first_line(v, now, localtime=utc(0))
        self.assertRegex(running, r"^安全墙：正常，上次扫描 \d\d:\d\d（睡眠前）；这一次扫描已经进行了 6 分钟。$")
        texts.append(running)
        for text in texts:
            self.assertIsNone(BAD.search(text), text)
            self.assertNotIn(text, verdict.ORDER + verdict.HINTS + verdict.TRAY)


class TextTests(unittest.TestCase):
    def test_v24_timezone_and_dst_change_only_the_displayed_time(self):
        clock = FakeClock()
        h = healthy(clock())
        with patch.object(time, "localtime", side_effect=AssertionError("判定不该看本地时间")), \
                patch.object(time, "mktime", side_effect=AssertionError("判定不该看本地时间")):
            v = judge(h, clock())
        self.assertTrue(v.ok)
        lines = {hours: verdict.first_line(v, clock(), localtime=utc(hours)) for hours in (-5, 0, 1, 2, 9)}
        self.assertEqual(len(set(lines.values())), 5)
        self.assertEqual({re.sub(r"\d\d:\d\d", "hh:mm", line) for line in lines.values()},
                         {"安全墙：正常，上次扫描 hh:mm。"})
        self.assertIn("07:59", lines[0])   # FakeClock 的墙钟是 2027-01-15 08:00:00 UTC；end 是 5 秒前
        # 夏令时在两者之间切换：各按各自那一刻的偏移显示
        switch = clock()["wall"] - 2

        def dst(wall):
            return time.gmtime(wall + (3600 if wall < switch else 7200))
        self.assertEqual(verdict._hm(h["last_end"]["at"]["wall"], clock(), dst), "08:59")
        # 不是今天：带上日期
        self.assertEqual(verdict._hm(clock()["wall"] - 9 * 3600, clock(), utc(0)), "01-14 23:00")

    def test_v28_first_line_never_normal_while_a_repo_attempt_failed(self):
        clock = FakeClock()
        now = clock()
        h = healthy(now)
        _repo_error(h, now, "network", count=2, seen=360, text=NETWORK_TEXT)
        line = verdict.first_line(judge(h, now), now, localtime=utc(0))
        self.assertEqual(line, f"安全墙：{REPO} 已离线 6 分钟（上次成功 07:54）；这期间拉到的新信没有经过安全墙。")
        for cls, label in (("other", "其他错误"), ("network", "网络问题，请检查连接、代理和证书")):
            h = healthy(now)
            _repo_error(h, now, cls, count=1, seen=60, text="Git 操作失败（fetch）：fatal: early EOF")
            line = verdict.first_line(judge(h, now), now, localtime=utc(0))
            self.assertEqual(line, f"安全墙：在运行，但 {REPO} 最近一次拉取失败（{label}，上次成功 07:59）。")
        for cls in verdict.CLASS_TEXT:
            for count in (1, 2, 3, 4):
                for seen in (0, 60, 299, 300, 360, 1799, 1800, 7200, None):
                    for behind in (0, 1, 2):
                        h = healthy(now)
                        _repo_error(h, now, cls, count=count, seen=seen, behind=behind)
                        v = judge(h, now)
                        line = verdict.first_line(v, now)
                        self.assertFalse(line.startswith("安全墙：正常"), (cls, count, seen, behind, line))
                        self.assertFalse(v.ok)
        # 被跳过、没轮到、没扫完、记录不可信：仓库还带着之前没恢复的拉取失败（fail_streak ≥ 1），照样不说正常，
        # 类别照样算（auth 连续 5 次照样 REPO_FAIL，network 照样只是离线）
        expected = {"network": ([], ["OFFLINE"]), "auth": (["REPO_FAIL"], []), "other": ([], ["ATTEMPT_FAILED"])}
        for status in ("skipped", "not_run", "unfinished", "unknown"):
            for cls, count, seen in (("network", 40, 2400), ("auth", 5, 600), ("other", 3, 1200), ("other", 1, 60)):
                with self.subTest(status=status, cls=cls, count=count):
                    h = healthy(now)
                    _repo_error(h, now, cls, count=count, seen=seen)
                    h["repos"][REPO]["status"] = status
                    h["last_end"].update(result="ok", error=None)
                    v = judge(h, now)
                    self.assertEqual((v.codes(), hints(v)), expected[cls])
                    self.assertEqual(v.attempt_failed, [REPO])
                    self.assertFalse(v.ok)
                    self.assertFalse(verdict.first_line(v, now).startswith("安全墙：正常"))
        h = healthy(now)
        h["repos"][REPO]["status"] = "skipped"
        self.assertTrue(judge(h, now).ok)   # 正对照：没失败过的仓库被跳过一次是正常的
        h["repos"][REPO]["fail_streak"] = 1
        self.assertEqual(judge(h, now).state, "incomplete")   # 失败过却没有 error：记录不完整
        # 最近一次运行没成功、这一次死掉了：也不说正常
        v, _ = scenario("failing-crash" + JUST)
        self.assertEqual(verdict.first_line(v, now), "安全墙：在运行，但上一次扫描没成功（程序出错）。")
        v, _ = scenario("interrupted" + JUST)
        self.assertEqual(verdict.first_line(v, now), "安全墙：在运行，但上一次扫描没跑完。")
        # 判定不完整（没有结束记录却什么都没说）：状态读不出
        self.assertEqual(verdict.first_line(verdict.Verdict(), now), "安全墙：状态读不出（判定不完整）。")

    def test_v28_unknown_values_and_partial_records_are_never_normal(self):
        clock = FakeClock()
        now = clock()
        h = healthy(now)
        h["schema"] = True   # == 1，但不是整数
        self.assertEqual((judge(h, now).state, judge(h, now).codes()), ("incomplete", ["NO_FILE"]))
        # 不认识的结果、被结束：上一次扫描没成功
        for result, label in (("weird", "未知结果"), ("terminated", "被结束")):
            with self.subTest(result=result):
                h = healthy(now)
                h["last_end"]["result"] = result
                v = judge(h, now)
                self.assertEqual((v.codes(), hints(v), v.ok), ([], ["LAST_FAILED"], False))
                self.assertTrue(verdict.first_line(v, now).startswith(f"安全墙：在运行，但上一次扫描没成功（{label}）"))
        # scan.lock 被占：平常是正常的；再上一次失败了就不是
        h = healthy(now)
        h["last_end"]["result"] = "busy"
        self.assertTrue(judge(h, now).ok)
        h["streak"]["failed"] = 1
        v = judge(h, now)
        self.assertEqual((v.codes(), hints(v), v.ok), ([], ["LAST_FAILED"], False))
        self.assertEqual(verdict.first_line(v, now), "安全墙：在运行，但上一次扫描没成功（scan.lock 被占，没扫；再上一次出错）。")
        # 不认识的仓库状态（更新的版本写的？）
        h = healthy(now)
        h["repos"][REPO]["status"] = "weird"
        v = judge(h, now)
        self.assertEqual((v.codes(), hints(v), v.attempt_failed, v.ok), ([], ["ATTEMPT_FAILED"], [REPO], False))
        self.assertEqual(verdict.first_line(v, now), f"安全墙：在运行，但 {REPO} 的仓库状态读不出。")
        # last_interrupted.started 缺字段：不抛异常，照样说上一次没跑完
        h = healthy(now)
        h["streak"]["interrupted"] = 1
        h["last_interrupted"] = {"run": "00000009", "started": {"awake": 1.0}, "why": "unexplained", "where": None}
        v = judge(h, now)
        self.assertEqual((hints(v), v.hints[0].facts["since"], v.ok), (["LAST_INTERRUPTED"], None, False))
        self.assertIsNone(BAD.search(verdict.first_line(v, now)))

    def test_confirming_line_names_its_reason(self):
        # 最新一次扫描死了、开始时缺钟时，“正在确认”说的是这个原因，不退回“没有扫描记录”那句（其余原因同样逐字核对）
        now = FakeClock()()
        expected = {
            "unfinished": "上次扫描没跑完",
            "run_clock": "扫描开始时的计时记录不完整，运行时长无法确认",
            "liveness": "一次扫描已经 6 分钟没有新记录，查不到它的进程还在不在",
            "no_end": "还没有看到新的扫描跑完；刚打开 Dot Bridge、刚登录或刚唤醒时会这样",
            "no_repos": "还没有仓库的扫描记录",
            "no_repo_record": "还没有这个项目的扫描记录（刚加入时会这样）",
            "no_repo_success": "还没有成功核对过这个项目",
            "file": "已经 6 分钟没有扫描记录；刚打开 Dot Bridge、刚开机、刚登录或刚唤醒时会这样",
            "wake": "已经 6 分钟没有扫描记录；刚打开 Dot Bridge、刚开机、刚登录或刚唤醒时会这样",
        }
        for why, text in expected.items():
            with self.subTest(why=why):
                v = verdict.Verdict(confirming={"why": why, "seconds": 400})
                self.assertEqual(verdict.first_line(v, now), f"安全墙：正在确认（{text}）。")
        # Under a minute the sentence is another one: not "已经 不到 1 分钟".
        for why, text in (("file", "还没有扫描记录；刚打开 Dot Bridge、刚开机、刚登录或刚唤醒时会这样"),
                          ("liveness", "一次扫描不到 1 分钟前还有新记录，但查不到它的进程还在不在")):
            for seconds in (59, None):
                with self.subTest(why=why, seconds=seconds):
                    v = verdict.Verdict(confirming={"why": why, "seconds": seconds})
                    self.assertEqual(verdict.first_line(v, now), f"安全墙：正在确认（{text}）。")


# 会话报告中各状态码的 plain 模式显示规则。键必须恰好是 ORDER + HINTS + TRAY：以后加了代码不在这里归类，V32 就失败。
#   不变：本来就没有原文（只有状态词、时间、次数、本项目名），plain 与否文字相同；
#   固定：原文写法带着原文（错误、停在哪里、状态、托盘进程的错误），plain 时只有固定类别、时间和次数，原文只在
#         main.py health 的详情行里。
SESSION_RULES = {
    "NO_FILE": "不变", "STOPPED": "不变", "HUNG": "不变",
    "FAILING": "固定", "INTERRUPTED": "固定", "UI_BROKEN": "固定",
    "BEHIND": "固定", "NO_SUCCESS": "固定",
    "REPO_FAIL": "不变",
    "TRAY_SELF": "不变",          # 托盘自己判断（B1），不进会话；reason 返回代码本身
    "OFFLINE": "不变",
    "ATTEMPT_FAILED": "固定",
    "AI_FAILED": "固定",          # 整机的分析错误（别的项目的），for_repo 去掉；hint_text plain 时也是固定文案
    "STATUS_FAILED": "不变",
    "EXPLAIN_FAILED": "不变",     # 整机，for_repo 去掉；本来就没有原文
    "AI_WAITING": "不变", "MENTION_FAILED": "不变",   # for_repo 只在含本项目时留一条 repos=[本项目]
    "LAST_INTERRUPTED": "固定", "LAST_FAILED": "固定",
    "STUCK": "不变", "NO_ICON": "不变", "OLD_VERSION": "不变",
    "IMPORT_ERROR": "固定", "RESTARTS": "固定",
}
# 本项目的词 + 带空格的假本机路径 + 引号里带空格的假本机路径 + 假邮箱：会话里的写法一个字都不该带
DIRTY = "own-word X:\\Users\\canary x\\y 'X:\\Users\\x canary\\z' canary@example.invalid"
ALPHA = "Alpha"


class SessionScopeTests(unittest.TestCase):
    """0b：会话报告只报本项目（for_repo）、plain 时的文字（V31–V33）。"""

    def test_v31_for_repo_keeps_the_body_this_project_and_the_whole_scan(self):
        F = verdict.Finding
        clock = FakeClock()
        now = clock()
        v = verdict.Verdict(
            red=[F("FAILING", "red", None, {"count": 2, "result": "crash", "error": None}),
                 F("REPO_FAIL", "red", ALPHA, {"class": "auth", "count": 3, "text": None}),
                 F("BEHIND", "red", "Bravo", {"count": 2, "class": "network", "text": None}),
                 F("UI_BROKEN", "red", None, {"result": "error", "text": None, "letters": 4})],
            hints=[F("OFFLINE", "hint", "Bravo", {"seconds": 900, "seen": None}),
                   F("ATTEMPT_FAILED", "hint", ALPHA, {"class": "other", "count": 1, "seen": None, "text": None}),
                   F("AI_FAILED", "hint", None, {"count": 1, "text": "Bravo 的分析错误"}),
                   F("AI_WAITING", "hint", None, {"count": 3, "repos": [ALPHA, "Bravo"], "budget_cut": False}),
                   F("EXPLAIN_FAILED", "hint", None, {"count": 1}),
                   F("MENTION_FAILED", "hint", None, {"count": 2, "repos": ["Bravo"]}),
                   F("LAST_INTERRUPTED", "hint", None, {"where": None, "since": None, "current": False}),
                   F("LAST_FAILED", "hint", None, {"result": "failed", "error": None, "current": True})],
            attempt_failed=[ALPHA, "Bravo"], pending=5, source={"repos": {ALPHA: {}, "Bravo": {}}})
        before = copy.deepcopy(v)

        def keys(found):
            return [f.key for f in found]
        alpha = verdict.for_repo(v, ALPHA)
        self.assertEqual(keys(alpha.red), ["FAILING", f"REPO_FAIL:{ALPHA}", "UI_BROKEN"])
        self.assertEqual(keys(alpha.hints),
                         [f"ATTEMPT_FAILED:{ALPHA}", "AI_WAITING", "LAST_INTERRUPTED", "LAST_FAILED"])
        waiting = alpha.hints[1]
        self.assertEqual((waiting.facts["repos"], waiting.facts["count"]), ([ALPHA], None))
        self.assertIn(ALPHA, verdict.hint_text(waiting, now))
        self.assertNotIn("Bravo", verdict.hint_text(waiting, now))
        self.assertEqual((alpha.attempt_failed, alpha.pending, alpha.unscoped, alpha.confirming),
                         ([ALPHA], None, False, None))
        bravo = verdict.for_repo(v, "Bravo")
        self.assertEqual(keys(bravo.red), ["FAILING", "BEHIND:Bravo", "UI_BROKEN"])
        self.assertEqual(keys(bravo.hints), ["OFFLINE:Bravo", "AI_WAITING", "MENTION_FAILED", "LAST_INTERRUPTED",
                                             "LAST_FAILED"])
        self.assertEqual([(f.facts["repos"], f.facts["count"]) for f in bravo.hints[1:3]], [(["Bravo"], None)] * 2)
        self.assertEqual(bravo.attempt_failed, ["Bravo"])
        # 认不出项目（""）：什么项目都不匹配，只剩本体类和整次扫描类
        nobody = verdict.for_repo(v, "")
        self.assertEqual(keys(nobody.red), ["FAILING", "UI_BROKEN"])
        self.assertEqual(keys(nobody.hints), ["LAST_INTERRUPTED", "LAST_FAILED"])
        self.assertEqual((nobody.attempt_failed, nobody.pending, nobody.unscoped), ([], None, True))
        # 一个文件夹挂着几个群：给几个键，每个都算本项目；一个键的列表和单给它一样（对照）
        both = verdict.for_repo(v, (ALPHA, "Bravo"))
        self.assertEqual((keys(both.red), keys(both.hints)), (keys(v.red), [k for k in keys(v.hints)
                                                                            if k not in ("AI_FAILED", "EXPLAIN_FAILED")]))
        self.assertEqual([f.facts["repos"] for f in both.hints if "repos" in f.facts], [[ALPHA, "Bravo"], ["Bravo"]])
        self.assertEqual((both.attempt_failed, both.unscoped), ([ALPHA, "Bravo"], False))
        self.assertEqual((verdict.for_repo(v, [ALPHA]), verdict.for_repo(v, [])), (alpha, nobody))
        self.assertEqual(v, before)   # 原来的判定没被改动（托盘、main.py health 还在用它）
        self.assertFalse(v.unscoped)
        # 这个项目在 health.json 里还没有记录（刚加入）：正在确认，不说正常
        quiet = verdict.Verdict(source={"repos": {"Bravo": {"last_seen": now}}}, last={"at": now})
        self.assertTrue(quiet.ok)   # 正对照：整机是正常的
        self.assertEqual(verdict.for_repo(quiet, ALPHA).confirming, {"why": "no_repo_record"})
        self.assertEqual(verdict.for_repo(quiet, ("Bravo", ALPHA)).confirming, {"why": "no_repo_record"})
        self.assertIsNone(verdict.for_repo(quiet, "Bravo").confirming)
        self.assertIsNone(verdict.for_repo(quiet, "").confirming)   # 认不出项目时是 unscoped 那句
        # 更该说的在前：本体红色、原来就在确认、上一次扫描没成功或没跑完（current）
        failed = F("LAST_FAILED", "hint", None, {"result": "failed", "error": None, "current": True})
        interrupted = F("LAST_INTERRUPTED", "hint", None, {"where": None, "since": None, "current": True})
        for other in (dict(red=[F("STOPPED", "red", None, {"seconds": 400, "since": 0, "ended": True, "at": now})]),
                      dict(confirming={"why": "no_end", "seconds": 30}), dict(hints=[failed]), dict(hints=[interrupted])):
            with self.subTest(other=other):
                scoped = verdict.for_repo(dataclasses.replace(quiet, **other), ALPHA)
                self.assertNotEqual(scoped.confirming, {"why": "no_repo_record"})
        # 不是最新的那次中断（current 为假：之后又有扫描跑完，first_line 不说它）不算“更该说的”：照样正在确认，不说正常
        old = dataclasses.replace(interrupted, facts=dict(interrupted.facts, current=False))
        scoped = verdict.for_repo(dataclasses.replace(quiet, hints=[old]), ALPHA)
        self.assertEqual(scoped.confirming, {"why": "no_repo_record"})
        self.assertFalse(verdict.first_line(scoped, now).startswith("安全墙：正常"))
        line = verdict.first_line(verdict.for_repo(quiet, ALPHA), now)
        self.assertEqual(line, "安全墙：正在确认（还没有这个项目的扫描记录（刚加入时会这样））。")

    def test_v32_session_text_follows_the_rule_table_for_every_code(self):
        self.assertEqual(set(SESSION_RULES), set(verdict.ORDER + verdict.HINTS + verdict.TRAY))
        self.assertEqual(len(SESSION_RULES), len(verdict.ORDER + verdict.HINTS + verdict.TRAY))   # 没有重复的代码
        self.assertLessEqual(set(SESSION_RULES.values()), {"不变", "固定"})
        clock = FakeClock()
        now = clock()
        base = {"state": "missing", "seconds": 4000, "since": now["wall"] - 4000, "ended": True, "at": ago(now, 4000),
                "count": 3, "class": "auth", "result": "crash", "text": DIRTY,
                "error": {"type": None, "text": DIRTY, "where": DIRTY}, "where": DIRTY, "status": DIRTY,
                "letters": 2, "repos": [ALPHA], "budget_cut": False, "current": True, "before": False,
                "seen": now["wall"] - 60, "busy": None, "tray": "a", "installed": "b"}
        # 同一个代码有几支写法的，每支有原文的都走一遍
        variants = {"ATTEMPT_FAILED": [{}, {"status": None}], "NO_SUCCESS": [{}, {"text": None}],
                    "LAST_FAILED": [{}, {"result": "failed"}, {"result": "weird"}], "AI_WAITING": [{}, {"count": 0}],
                    "MENTION_FAILED": [{}, {"count": 0}]}
        repo_codes = set(verdict.REPO) | {"OFFLINE", "ATTEMPT_FAILED"}
        for code, rule in SESSION_RULES.items():
            for extra in variants.get(code, [{}]):
                with self.subTest(code=code, extra=extra):
                    f = verdict.Finding(code, "red", ALPHA if code in repo_codes else None, dict(base, **extra))
                    if code in verdict.TRAY:
                        texts = [verdict.tray_text(f, plain=plain) for plain in (True, False)]
                    elif code in verdict.HINTS:
                        texts = [verdict.hint_text(f, now, plain=plain) for plain in (True, False)]
                    else:
                        texts = [verdict.reason(f, now, plain=plain) for plain in (True, False)]
                    plain, raw = texts
                    self.assertIsNone(BAD.search(plain), plain)
                    if rule == "不变":
                        self.assertEqual(plain, raw)
                        self.assertNotIn("canary", raw)
                    else:
                        self.assertNotIn("canary", plain)
                        self.assertNotIn("own-word", plain)
                        self.assertIn("canary", raw)   # 正对照：原文在 main.py health 里
        # 没有原文的那几支（LAST_FAILED 的 scan.lock 被占、被结束）plain 与否相同
        for facts in ({"result": "busy", "error": None, "current": True, "before": True},
                      {"result": "terminated", "error": None, "current": True, "before": False}):
            f = verdict.Finding("LAST_FAILED", "hint", None, facts)
            self.assertEqual(verdict.hint_text(f, now, plain=True), verdict.hint_text(f, now))

    def test_v33_session_first_line_never_says_normal_while_unsure(self):
        clock = FakeClock()
        now = clock()
        failed = healthy(now)
        failed["streak"]["failed"] = 1
        failed["last_end"].update(result="failed", error={"type": None, "text": DIRTY, "where": None})
        interrupted = healthy(now)
        interrupted["streak"]["interrupted"] = 1
        interrupted["last_interrupted"] = {"run": "00000009", "started": ago(now, 850), "why": "unexplained",
                                           "where": DIRTY}
        for label, h in (("LAST_FAILED", failed), ("LAST_INTERRUPTED", interrupted)):
            v = judge(h, now)
            self.assertEqual(hints(v), [label])
            for repo in (REPO, "", "Bravo"):
                with self.subTest(label=label, repo=repo):
                    line = verdict.first_line(verdict.for_repo(v, repo), now)
                    self.assertTrue(line.startswith("安全墙：在运行，但上一次扫描"), line)
                    self.assertNotIn("canary", line)
        # 认不出项目：本体好好的也不说正常
        v = judge(healthy(now), now)
        unscoped = verdict.first_line(verdict.for_repo(v, ""), now)
        self.assertEqual(unscoped, "安全墙：本体在正常运行；没认出这个文件夹是哪个登记项目（或 config.json 读不出），"
                                   "项目的状态运行 main.py health 查看。")
        self.assertTrue(verdict.first_line(verdict.for_repo(v, REPO), now).startswith("安全墙：正常"))   # 正对照
        self.assertTrue(verdict.first_line(v, now).startswith("安全墙：正常"))
        # 本项目的记录看不懂（状态是原文）：第一行只说读不出，状态原文只在 main.py health 的提示行
        f = verdict.Finding("ATTEMPT_FAILED", "hint", ALPHA, {"status": DIRTY, "seen": None})
        self.assertIn("canary", verdict.hint_text(f, now))   # 正对照：提示行带原文
        self.assertEqual(verdict.first_line(verdict.Verdict(hints=[f]), now), f"安全墙：在运行，但 {ALPHA} 的仓库状态读不出。")

    def test_v34_failing_and_no_success_session_text_name_the_cause(self):
        """FAILING 的会话写法用 reason() 的固定标签配连续整次失败的次数，最近一次只是
        scan.lock 被占（或被结束）时，不说成“被占，已连续 N 次”；NO_SUCCESS 一直被占和时间预算一直没轮到，
        会话里说法不同。"""
        clock = FakeClock()
        now = clock()
        F = verdict.Finding
        error = {"type": None, "text": DIRTY, "where": None}
        for result, label in (("busy", "扫描出错"), ("lock_lost", "扫描出错"), ("terminated", "扫描出错"),
                              ("failed", "扫描出错"), ("weird", "扫描出错"), (None, "扫描出错"),
                              ("config", "config.json 有错"), ("crash", "程序出错")):
            with self.subTest(result=result):
                f = F("FAILING", "red", None, {"count": 2, "result": result, "error": error})
                self.assertEqual(verdict.reason(f, now, plain=True), f"{label}，已连续 2 次")
                self.assertTrue(verdict.reason(f, now).startswith(f"{label}，已连续 2 次："))   # 和详情同一个标签
        # 端到端：连续失败 2 次、最近一次是 scan.lock 被占
        h = healthy(now)
        h["streak"]["failed"] = 2
        h["last_end"].update(result="busy", error=None)
        v = judge(h, now)
        self.assertEqual(v.codes(), ["FAILING"])
        self.assertTrue(verdict.first_line(v, now).startswith("安全墙异常：扫描出错，已连续 2 次。"),
                        verdict.first_line(v, now))
        # NO_SUCCESS：一直被占、一直没轮到、拉取失败，三种会话写法各不相同，都不带原文
        base = {"seconds": 4000, "class": "other", "status": "error", "text": DIRTY, "busy": None,
                "seen": now["wall"] - 4000}
        texts = {}
        for name, extra in (("busy", {"busy": "busy"}), ("lock_lost", {"busy": "lock_lost"}),
                            ("skipped", {"status": "skipped"}), ("error", {})):
            with self.subTest(no_success=name):
                f = F("NO_SUCCESS", "red", ALPHA, dict(base, **extra))
                texts[name] = verdict.reason(f, now, plain=True)
                self.assertNotIn("canary", texts[name])
                self.assertIsNone(BAD.search(texts[name]), texts[name])
        self.assertIn("scan.lock", texts["busy"])
        self.assertEqual(texts["busy"], texts["lock_lost"])
        self.assertIn("时间预算", texts["skipped"])
        self.assertEqual(len({texts["busy"], texts["skipped"], texts["error"]}), 3)


class HealthCommandTests(DataCase):
    """V29：main.py health（真的时钟；config.json 坏了也照常）。"""

    def setUp(self):
        super().setUp()
        self.lock()

    def run_health(self, *args, entry=True):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(tool, "load_config", side_effect=AssertionError("不该读")):
            if entry:
                code = tool.entry(["health", *args], data=self.data)
            else:
                code = tool.main(["health", *args], store=Store(self.data))
        return code, out.getvalue()

    def test_v29_exit_codes_and_json(self):
        now = health.now()
        self.put(health.HEALTH, healthy(now))
        code, text = self.run_health()
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("安全墙：正常，上次扫描 "), text)
        self.assertIn(f"仓库 {REPO}：正常（上次成功 ", text)
        code, text = self.run_health("--json")
        self.assertEqual(code, 0, text)
        report = json.loads(text)
        self.assertEqual((report["ok"], report["state"], report["red"], report["confirming"]), (True, "ok", [], None))
        self.assertTrue(report["lines"][0].startswith("安全墙：正常"), report)
        self.assertGreater(report["due_in"], 0)
        # 400 秒没有开始：红，退出码 2
        self.put(health.HEALTH, healthy(now, start=health.T_STALE + 100, end=health.T_STALE + 95))
        code, text = self.run_health()
        self.assertEqual(code, 2, text)
        self.assertTrue(text.startswith("安全墙异常：扫描已经 6 分钟没有运行"), text)
        self.assertIn("原因：扫描已经", text)
        self.assertIn("修法：在托盘菜单点“立即扫描”", text)
        code, text = self.run_health("--json")
        report = json.loads(text)
        self.assertEqual((code, report["ok"], [f["code"] for f in report["red"]]), (2, False, ["STOPPED"]))
        self.assertEqual(self.run_health(entry=False)[0], 2)   # main() 也分派到这里
        # 判定本身出错：1，说状态读不出；--json 时也是 JSON
        with patch.object(verdict, "one_shot", side_effect=RuntimeError("判定坏了")):
            code, text = self.run_health()
            self.assertEqual((code, text), (1, "安全墙：状态读不出（RuntimeError：判定坏了）。\n"))
            code, text = self.run_health("--json")
        self.assertEqual((code, json.loads(text)), (1, {"ok": False, "state": "error", "error": "RuntimeError：判定坏了"}))
        # 参数不对：1（不和“有红色”的 2 混），用法打到 stderr；--help 是 0
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, text = self.run_health("--nope")
        self.assertEqual((code, text), (1, ""))
        self.assertIn("用法", err.getvalue())
        code, text = self.run_health("--help")
        self.assertEqual(code, 0)
        self.assertIn("--json", text)
        # 钟读不出：不红，也不说正常
        with patch.object(health, "_awake", side_effect=OSError("坏了")):
            code, text = self.run_health()
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("安全墙：状态读不出（本机的时钟读不出"), text)

    def test_partial_repo_line_names_the_unfinished_work_in_words(self):
        # 核实修改人没做完时扫描把 authors 记进 cut，仓库是 partial；仓库行写中文，不露内部名。
        # 能让仓库成为 partial 的步骤都在这里（fetch 不放行是拉取失败，repo 不放行是跳过，都不是 partial）
        now = health.now()
        for step, label in (("authors", "核实修改人"), ("analysis", "AI 预检"), ("analysis_count", "AI 预检"),
                            ("changes", "改动解读"), ("mention", "@ 提醒重试")):
            with self.subTest(step=step):
                h = healthy(now)
                h["repos"][REPO].update(status="partial", cut=[step])
                self.put(health.HEALTH, h)
                code, text = self.run_health()
                self.assertEqual(code, 0, text)
                line = next((x for x in text.splitlines() if x.startswith(f"仓库 {REPO}：")), text)
                self.assertIn(f"仓库 {REPO}：做了一部分（{label}留给下一次）", line)
                self.assertNotIn(step, line)


class SourceTests(unittest.TestCase):
    @staticmethod
    def import_violations(source):
        """不是标准库、也不是 from . import health（或 running，它自己也守这条；或 locations，只用标准库，
        tests.test_health H2 守着）的 import。"""
        found = []
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                found += [a.name for a in node.names if a.name.split(".")[0] not in sys.stdlib_module_names]
            elif isinstance(node, ast.ImportFrom):
                names = [a.name for a in node.names]
                if node.level == 1 and node.module is None and names in (
                        ["health"], ["health", "running"], ["health", "locations"], ["health", "locations", "running"]):
                    continue
                if node.level or (node.module or "").split(".")[0] not in sys.stdlib_module_names:
                    found.append("." * node.level + (node.module or "") + ":" + ",".join(names))
        return found

    @staticmethod
    def calls(source):
        names = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Call):
                func = node.func
                names.add(func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None))
        return names

    WRITERS = {"write", "write_text", "write_bytes", "unlink", "mkdir", "rmdir", "rename", "replace", "replace_file",
               "hold", "begin", "finish", "open", "touch", "write_json", "ring", "rmtree"}

    def test_v30_verdict_imports_only_the_standard_library_and_health(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertEqual(self.import_violations(source), [])
        # 重新启动托盘、写日志时才用到别的模块
        self.assertEqual(self.import_violations(SOURCE.with_name("running.py").read_text(encoding="utf-8")),
                         [".desktop:launch", ".state:Store"])
        sample = ("from . import health\nfrom . import state\nfrom .gitio import Git\nimport requests\n"
                  "from swall import scan\nimport json\nfrom pathlib import Path\n")
        self.assertEqual(self.import_violations(sample), [".:state", ".gitio:Git", "requests", "swall:scan"])

    def test_v30_verdict_only_reads(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertEqual(self.calls(source) & self.WRITERS, set())
        self.assertEqual(forbidden(source), [])
        sample = "health.write(p, x)\nPath(p).unlink()\nopen(p, 'w')\nhealth.read(p)\n"
        self.assertEqual(self.calls(sample) & self.WRITERS, {"write", "unlink", "open"})   # 正对照


if __name__ == "__main__":
    unittest.main()
