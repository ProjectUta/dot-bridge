"""安全墙的判定：托盘、会话开头的报告和 main.py health 共用。

只用标准库和 swall.health，不导入别的 swall 模块，别的模块坏了，会话开头那一行照样算得出来。只读文件：
health.json、tray.json、settings.json 都经 health.read 读（带 FILE_SHARE_DELETE，不挡写者），锁只用
health.lock_held 试探。命令行和会话报告的文字只有中文（lang=None，用本模块的 _ZH，不碰 i18n）；界面（侧边栏底栏、
托盘）传 lang 时才载入 i18n（它会带进 backends、state；这些调用方自己早已载入它），按同一个键取那种语言的整句。

拿不准的时候说拿不准（正在确认、状态读不出），绝不说“正常”：只有本体按时在跑、跑完了、仓库都没到门槛时才正常。

会话开头的报告给了项目（report_lines 的 repo）时只说这个项目和本体（for_repo），别的项目一个字都不提。会话里的
文字（plain）只用固定类别、时间和次数，不带任何原文（git 的错误、文件名、本机路径），原文只在 main.py health 的
详情行里。认不出这个文件夹是哪个项目（repo 是 ""）时只说本体，本体没有红色也不说“正常”。
"""
import copy
import dataclasses
from dataclasses import replace as _copied   # 复制 Finding 换显示名；别名免得只读检查当成写文件
import importlib
import json
import sys
import time
from pathlib import Path

from . import health, locations, running

# 红色代码，按严重程度排；图标和会话那一行显示最严重的一条。TRAY_SELF 由托盘自己判断。
ORDER = ("NO_FILE", "STOPPED", "HUNG", "FAILING", "INTERRUPTED", "BEHIND", "REPO_FAIL", "UI_BROKEN", "NO_SUCCESS",
         "TRAY_SELF")
BODY = ("NO_FILE", "STOPPED", "HUNG", "FAILING", "INTERRUPTED")   # 本体类：恢复要看 body_recovered
REPO = ("BEHIND", "REPO_FAIL", "NO_SUCCESS")                       # 仓库类：恢复要看 repo_recovered
NOTIFY = tuple(code for code in ORDER[:9] if code != "NO_SUCCESS")  # 发系统通知的代码
HINTS = ("OFFLINE", "ATTEMPT_FAILED", "AI_FAILED", "AI_WAITING", "STATUS_FAILED", "EXPLAIN_FAILED", "MENTION_FAILED",
         "LAST_INTERRUPTED", "LAST_FAILED")
# Dot Bridge 没在运行（swall.running，one_shot 加的，evaluate 不管）：使用者退出、这次登录后还没打开、正在更新、意外停止。
# 只是提示，首行照说没有检查；意外停止而没人重新打开它，或者反复停止时，CRASHED 是红色，排在最前。
APP = ("QUIT", "CLOSED", "UPDATING", "CRASHED", "APP_CRASHED", "SYSTEM_QUIT")
TRAY = ("STUCK", "IMPORT_ERROR", "NO_ICON", "OLD_VERSION", "RESTARTS")

CLASS_TEXT = health.CLASS_TEXT
# 以下中文是命令行和会话报告（lang=None）的写法；界面按 _ZH 的键从 i18n 目录取字。
RESULT_TEXT = {"ok": "正常", "repo_errors": "有仓库失败", "failed": "出错", "config": "config.json 有错",  # i18n: cli
               "crash": "程序出错", "busy": "scan.lock 被占，没扫", "lock_lost": "中途丢了 scan.lock",  # i18n: cli
               "terminated": "被结束"}  # i18n: cli
DONE = ("ok", "repo_errors")      # 整次跑完了（仓库失败只记在仓库上）
SKIPPED = ("busy", "lock_lost")   # 没拿到或丢了 scan.lock：别的扫描在跑，这一次不算成败
STATUS_TEXT = {"ok": "正常", "partial": "做了一部分", "error": "拉取失败", "skipped": "被时间预算跳过",  # i18n: cli
               "unfinished": "没扫完", "not_run": "没轮到", "unknown": "记录不可信"}  # i18n: cli
CUT_TEXT = {"analysis": "AI 预检", "analysis_count": "AI 预检", "changes": "改动解读",  # i18n: cli
            "mention": "@ 提醒重试", "authors": "核实修改人"}  # i18n: cli
# 会话那一行的修法（E 之前统一这一句：原因探查、修法按钮在 E）。
SESSION_FIX = "运行 main.py health 查看原因；常见修法是重新运行安装命令"  # i18n: cli
FIXES = {
    "APP_CRASHED": "打开 Dot Bridge，或在托盘菜单点“重启 Dot Bridge”",  # i18n: cli
    "CRASHED": "运行 main.py open 重新打开；反复停止时重新运行安装命令，仍不行把 data/logs 里的日志发到群里（发之前删掉里面的"  # i18n: cli
               "本机路径和用户名）",
    "NO_FILE": "重新运行安装命令（README 里那一行）",  # i18n: cli
    "STOPPED": "在托盘菜单点“立即扫描”，仍未恢复时点“重启 Dot Bridge”",  # i18n: cli
    "HUNG": "在托盘菜单点“重启 Dot Bridge”以结束卡住的扫描，再点“立即扫描”",  # i18n: cli
    "FAILING": "按上面的原文修好；config.json 有错时改正它或重新运行安装命令，程序出错时把这段话发到群里（发之前删掉"  # i18n: cli
               "里面的本机路径和用户名）",
    "INTERRUPTED": "打开 data/logs，把这段话和 scan-hang.log 发到群里（发之前删掉里面的本机路径和用户名）",  # i18n: cli
    "BEHIND": "看错误原因；常见的是安全墙运行时没有你终端里的代理设置",  # i18n: cli
    "REPO_FAIL": "auth：在终端运行 git fetch，看是否要重新登录；roster：检查 config.json 的 me；disk：腾出空间或检查权限",  # i18n: cli
    "UI_BROKEN": "在托盘菜单点“重启 Dot Bridge”，若图标消失请重新打开 Dot Bridge",  # i18n: cli
    "NO_SUCCESS": "打开 data/logs 看最近的错误",  # i18n: cli
}
STALE_SPLIT = 120 * 60   # 不到这么久用“N 分钟”，再久用“N 小时”
# 认不出这个文件夹是哪个登记项目时，会话那一行在说“正常”的地方说这句（verdict 不知道是哪个项目，不能说正常）。
UNSCOPED_TEXT = ("安全墙：本体在正常运行；没认出这个文件夹是哪个登记项目（或 config.json 读不出），"  # i18n: cli
                 "项目的状态运行 main.py health 查看。")


@dataclasses.dataclass
class Finding:
    """一条判定：code，level（red 或 hint），repo（仓库类才有），facts（写文字用的事实）。"""
    code: str
    level: str
    repo: str = None
    facts: dict = dataclasses.field(default_factory=dict)

    @property
    def key(self):
        return self.code if self.repo is None else f"{self.code}:{self.repo}"


@dataclasses.dataclass
class Verdict:
    """state：health.json 本身 ok | missing | unreadable | schema | incomplete，或 clock（本机的钟读不出）。
    confirming：拿不准时 {"why", "seconds"}。pending：待审数（不知道时 None）。last：last_end。alive_run：活着的
    运行（最新的那条 open 条目）。due：下一次截止时刻（醒着秒数）。attempt_failed：最近一次拉取失败的仓库。
    unscoped：会话报告认不出是哪个项目（for_repo(v, "")），会话那一行不说“正常”。"""
    state: str = "ok"
    red: list = dataclasses.field(default_factory=list)
    hints: list = dataclasses.field(default_factory=list)
    confirming: dict = None
    pending: int = None
    last: dict = None
    alive_run: dict = None
    due: float = None
    attempt_failed: list = dataclasses.field(default_factory=list)
    anchor: float = 0.0
    source: dict = None       # 读到的 health.json（dict 时）
    unscoped: bool = False

    @property
    def calm(self):
        """图标可以是正常的样子：文件好好的、没有红、不在确认（提示只在面板里）。"""
        return self.state == "ok" and not self.red and not self.confirming

    @property
    def ok(self):
        """会话那一行可以说“正常”：calm，而且最近一次运行、每个仓库最近一次拉取都没出错。"""
        return self.calm and not self.attempt_failed and not any(f.facts.get("current") for f in self.hints)

    def codes(self):
        return [f.code for f in self.red]

    @property
    def app(self):
        """Dot Bridge 没在运行时说这件事的那条提示（首行就是它），否则 None。"""
        return next((f for f in self.hints + self.red if f.code in APP and not f.facts.get("previous")
                     and (f.level == "hint" or f.code == "APP_CRASHED")), None)

    @property
    def more(self):
        """首行没说到的红色。"""
        return [f for f in self.red if f is not self.app] if self.app else self.red[1:]


# ---- 时间 ----

def _number(value):
    return type(value) in (int, float)


def _clock_ok(now):
    return isinstance(now, dict) and all(_number(now.get(k)) for k in ("wall", "awake", "cont"))


def fresh(s, now, anchor):
    """s 是锚点之后的时间戳（同一次开机，醒着时间不早于锚点）。只有新鲜的结果能报出来。"""
    return health.same_boot(s, now) and s["awake"] >= anchor


def age(s, now, anchor):
    """醒着的秒数：同一次开机时从 max(s, 锚点) 算起；缺失、别的开机、钟取不到时从锚点算起（当作很旧，m11）。"""
    if health.same_boot(s, now):
        return now["awake"] - max(s["awake"], anchor)
    return now["awake"] - anchor


def _monotonic(s, now):
    """同一次开机，之间改过时钟也成立。"""
    return health.same_boot(s, now, wall=False)


def _wall_changed(s, now):
    """s 和 now 的两个单调钟像同一次开机（same_boot 第 1–3 条成立），只有墙钟对不上：之间改过时钟。"""
    return _monotonic(s, now) and not health.same_boot(s, now)


def _slept(s, now):
    """两个时间戳之间睡了多久（秒），之间改过时钟也算；不是同一次开机时 None。"""
    if not _monotonic(s, now):
        return None
    return (now["cont"] - s["cont"]) - (now["awake"] - s["awake"])


# ---- health.json 的结构 ----

def _stamp(value):
    """时间戳：三个键都在；wall 是数，awake、cont 是数或 None（取不到的钟，读者当作很旧）。"""
    return (isinstance(value, dict) and all(k in value for k in ("wall", "awake", "cont")) and _number(value["wall"])
            and all(value[k] is None or _number(value[k]) for k in ("awake", "cont")))


def _int(value):
    return type(value) is int


def _created(entry):
    return "created" in entry and (entry["created"] is None or _int(entry["created"]))


def _valid(h):
    """必需的字段和类型都对吗（schema 已经是 1）。缺字段一律当作不知道：不对就是 incomplete，和没有文件一样判。
    repos 里只查判定要用的；last_ok、last_try 在的话也得是时间戳。"""
    try:
        start = h["last_start"]
        if not (isinstance(start, dict) and isinstance(start["run"], str) and _int(start["pid"]) and _created(start)
                and _stamp(start["at"])):
            return False
        if not isinstance(h["open"], dict):
            return False
        for entry in h["open"].values():
            if not (isinstance(entry, dict) and _int(entry["pid"]) and _created(entry) and _stamp(entry["at"])):
                return False
        streak = h["streak"]
        if not (isinstance(streak, dict) and _int(streak["failed"]) and _int(streak["interrupted"])):
            return False
        if "last_end" in h:
            end = h["last_end"]
            if not (isinstance(end, dict) and isinstance(end["run"], str) and _stamp(end["started"])
                    and _stamp(end["at"]) and isinstance(end["result"], str) and "error" in end
                    and (end["error"] is None or isinstance(end["error"], dict))):
                return False
        repos = h.get("repos", {})
        if not isinstance(repos, dict):
            return False
        for record in repos.values():
            if not (isinstance(record, dict) and isinstance(record["status"], str) and _int(record["fail_streak"])
                    and _int(record["behind_streak"])):
                return False
            if any(key in record and not _stamp(record[key]) for key in ("last_try", "last_ok", "last_seen")):
                return False
            if record["status"] == "error" or record["fail_streak"] >= 1:   # 失败之后还没成功过：error 还在
                error = record["error"]
                if not (isinstance(error, dict) and isinstance(error["class"], str) and "text" in error
                        and _stamp(error["at"])):
                    return False
            if record["status"] == "partial" and not isinstance(record["cut"], list):
                return False
        return True
    except (KeyError, TypeError, AttributeError):
        return False


def _state(h):
    if h is None:
        return "missing"
    if not isinstance(h, dict):
        return "unreadable"
    if not _int(h.get("schema")):   # 没有或不是整数（true == 1 也不算）
        return "incomplete"
    if h["schema"] != health.SCHEMA:
        return "schema"
    return "ok" if _valid(h) else "incomplete"


def _count(mapping, key):
    value = mapping.get(key) if isinstance(mapping, dict) else None
    return value if _int(value) and value > 0 else 0


def _text(value):
    """错误原文（字符串，或 {text} 这样的 dict）；没有时 None。"""
    if isinstance(value, dict):
        value = value.get("text")
    return value if isinstance(value, str) and value.strip() else None


# ---- 判定 ----

def evaluate(h, now, anchor, *, alive):
    """此刻成立的判定（design 判定规则表）。

    h 是 health.read 的结果；now 是 health.now() 那样的时间戳；anchor 是锚点的醒着秒数（0 = 开机）；alive(entry) 返回
    True、False 或 None（查不了）。只说现在成立的：确认期、G0、迟滞和屏幕规则是托盘的事，一次性读者的两级说法
    在 one_shot。"""
    v = Verdict(anchor=anchor)
    if not _clock_ok(now):
        v.state = "clock"   # 自己的钟读不出：没法判断“多久了”，不说正常
        return v
    deadlines = []

    def deadline(seconds_left):
        if seconds_left > 0:
            deadlines.append(now["awake"] + seconds_left)

    def confirm(why, seconds):
        if v.confirming is None:
            v.confirming = {"why": why, "seconds": seconds}

    since = now["awake"] - anchor
    v.state = _state(h)
    if v.state != "ok":
        if since >= health.T_STALE:
            v.red.append(Finding("NO_FILE", "red", None, {"state": v.state}))
        else:
            confirm("file", since)
            deadline(health.T_STALE - since)
        v.due = min(deadlines, default=None)
        return v
    v.source = h
    start, end, streak = h["last_start"], h.get("last_end"), h["streak"]
    v.last = end

    # 本体：停了、卡住
    living, unknown = [], []
    for rid, entry in h["open"].items():
        state = health.process_state(entry, now, alive)
        latest_unfinished = rid == start["run"] and (end is None or rid != end["run"])
        if not _clock_ok(entry["at"]):
            confirm("unfinished" if latest_unfinished and state is False else "run_clock", since)
            if state is True:
                v.alive_run = entry   # 已知活着；缺少单调钟，无法判定是否已运行满 T_HANG
                continue
        entry_age = health.run_age(entry["at"], now)
        if entry_age is None:
            entry_age = age(entry["at"], now, 0)
        if latest_unfinished and state is not True:
            confirm("unfinished" if state is False else "liveness", entry_age)
        if state is True:
            living.append((entry_age, entry))
        elif state is None and entry_age < health.T_HANG:
            unknown.append(entry)   # 查不了：不到 T_HANG 当作可能还在跑（同 health.begin），绝不因此变红
            deadline(health.T_HANG - entry_age)
    start_age = age(start["at"], now, anchor)
    # 多久没有运行：从最后一次开始或结束算起，取较晚的。一次长的扫描（AI 预检、改动解读，最长约 13 分钟）跑着时
    # 调度器跳过这一拍，下一次最晚在它结束后一分钟开始。
    quiet, last, ended = start_age, start["at"], False
    if end is not None:
        end_age = age(end["at"], now, anchor)
        if end_age < quiet:
            quiet, last, ended = end_age, end["at"], True
    if living:
        living.sort(key=lambda item: item[0])
        v.alive_run = living[0][1]
        oldest_age, oldest = living[-1]
        if oldest_age >= health.T_HANG:
            v.red.append(Finding("HUNG", "red", None, {"seconds": oldest_age, "since": oldest["at"]["wall"]}))
        else:
            deadline(health.T_HANG - oldest_age)
    elif quiet >= health.T_STALE and v.alive_run is None:
        if unknown:
            confirm("liveness", quiet)
        else:
            v.red.append(Finding("STOPPED", "red", None, {"seconds": quiet, "since": last["wall"], "ended": ended,
                                                          "at": last}))
    else:
        deadline(health.T_STALE - quiet)

    # 整次失败、总是没跑完：只看锚点之后的结果
    end_fresh = end is not None and fresh(end["at"], now, anchor)
    result = end["result"] if end is not None else None
    if end_fresh and streak["failed"] >= health.K_RUN:
        v.red.append(Finding("FAILING", "red", None, {"count": streak["failed"], "result": result,
                                                      "error": end["error"]}))
    elif end_fresh and (result not in DONE + SKIPPED or (result in SKIPPED and streak["failed"] >= 1)):
        # 最新的结果不是跑完了：整次失败、被结束、不认识的结果；或者 scan.lock 被占，而再上一次失败了。
        # current：这是最新的结果，会话那一行不说“正常”
        v.hints.append(Finding("LAST_FAILED", "hint", None, {"result": result, "error": end["error"], "current": True,
                                                             "before": result in SKIPPED}))
    interrupted = h.get("last_interrupted") if isinstance(h.get("last_interrupted"), dict) else {}
    started = interrupted.get("started") if _stamp(interrupted.get("started")) else None
    current = fresh(start["at"], now, anchor) and streak["interrupted"] >= 1   # 死掉之后还没有一次跑完
    if current and streak["interrupted"] >= health.K_RUN:
        v.red.append(Finding("INTERRUPTED", "red", None, {"count": streak["interrupted"],
                                                          "where": interrupted.get("where")}))
    elif current or (interrupted.get("why") == "unexplained" and fresh(started, now, anchor)
                     and age(started, now, anchor) < health.T_OK):
        v.hints.append(Finding("LAST_INTERRUPTED", "hint", None, {
            "where": interrupted.get("where"), "since": started["wall"] if started else None, "current": current}))

    # 仓库
    repos = h.get("repos", {})
    busy = result if result in SKIPPED else None
    waiting_repos, mention_repos = [], []
    for name, record in repos.items():
        status = record["status"]
        # 最近一次真正拉取的错误：status 是 error 时是这一次的；被跳过、没轮到、没扫完时是之前留下的（fail_streak ≥ 1：
        # 之后还没有拉到过），一样算数。最近一次拉取失败的仓库绝不说“正常”。
        error = record.get("error") if status == "error" or record["fail_streak"] >= 1 else None
        cls = error["class"] if error else None
        seen = record.get("last_seen") or record.get("last_ok")     # 缺 last_seen 时退回更早的 last_ok：只会更严
        seen_age = age(seen, now, anchor)
        seen_wall = seen.get("wall") if isinstance(seen, dict) else None
        flagged = False
        if end_fresh and record["behind_streak"] >= health.K_BEHIND:
            v.red.append(Finding("BEHIND", "red", name, {"count": record["behind_streak"], "class": cls,
                                                         "text": _text(error)}))
            flagged = True
        if end_fresh and cls in ("auth", "roster", "disk") and record["fail_streak"] >= health.K_REPO:
            v.red.append(Finding("REPO_FAIL", "red", name, {"class": cls, "count": record["fail_streak"],
                                                            "text": _text(error)}))
            flagged = True
        if cls == "network":
            # Count awake time only. A failure before sleep cannot turn the icon red upon wake.
            offline = age(seen or record.get("first_failure") or error["at"], now, anchor)
            slept = health.slept(error["at"], now)
            if offline < health.T_OFFLINE:
                deadline(health.T_OFFLINE - offline)
            elif not flagged and slept is not None and slept <= health.SLEPT_MIN and fresh(error["at"], now, anchor):
                v.red.append(Finding("NO_SUCCESS", "red", name, {
                    "seconds": offline, "class": cls, "status": status, "seen": seen_wall}))
                flagged = True
        else:
            if seen_age >= health.T_OK:
                v.red.append(Finding("NO_SUCCESS", "red", name, {
                    "seconds": seen_age, "class": cls or "other", "status": status, "text": _text(error),
                    "busy": busy, "seen": seen_wall}))
                flagged = True
            else:
                deadline(health.T_OK - seen_age)
        strange = status not in STATUS_TEXT   # 不认识的状态（更新的版本写的？）：当作这次没拉到，不说正常
        if error is not None or strange:
            v.attempt_failed.append(name)
            if not flagged:
                facts = {"class": cls, "count": record["fail_streak"], "seconds": seen_age, "seen": seen_wall,
                         "text": _text(error), "status": status if strange else None}
                code = "OFFLINE" if cls == "network" and seen_age >= health.T_STALE else "ATTEMPT_FAILED"
                v.hints.append(Finding(code, "hint", name, facts))
        if status == "partial":
            cut = record.get("cut") or []
            if any(step in cut for step in ("analysis", "analysis_count", "changes")):
                waiting_repos.append(name)
            if "mention" in cut:
                mention_repos.append(name)

    # 审核窗口和提示
    attention = h.get("attention") if isinstance(h.get("attention"), dict) else {}
    counts = [n for n in (attention.get("letters"), attention.get("warnings")) if _int(n) and n >= 0]
    if len(counts) == 2 or any(counts):   # 只知道一个数时，它大于 0 才知道有待审
        v.pending = sum(counts)
    # attention.run 不是 last_end.run：这次的摘要出错或没走到，数字是旧的，不能据此说“没有待审”
    counted = end is not None and isinstance(attention.get("run"), str) and attention["run"] == end["run"]
    ui = h.get("ui") if isinstance(h.get("ui"), dict) else {}
    if end_fresh and ui.get("result") in ("error", "crashed") and (v.pending != 0 or not counted):
        v.red.append(Finding("UI_BROKEN", "red", None, {"result": ui["result"], "text": _text(ui.get("error")),
                                                        "letters": v.pending if counted else None}))
    notes = h.get("notes") if isinstance(h.get("notes"), dict) else {}
    if _count(notes, "analysis_errors"):
        v.hints.append(Finding("AI_FAILED", "hint", None, {"count": notes["analysis_errors"],
                                                           "text": _text(notes.get("analysis_error_text"))}))
    if _count(notes, "analysis_waiting") or notes.get("budget_cut") is True or waiting_repos:
        v.hints.append(Finding("AI_WAITING", "hint", None, {"count": _count(notes, "analysis_waiting"),
                                                            "repos": waiting_repos,
                                                            "budget_cut": notes.get("budget_cut") is True}))
    if _count(notes, "status_errors"):
        v.hints.append(Finding("STATUS_FAILED", "hint", None, {"count": notes["status_errors"]}))
    if _count(notes, "explain_errors"):
        v.hints.append(Finding("EXPLAIN_FAILED", "hint", None, {"count": notes["explain_errors"]}))
    if _count(notes, "mention_failures") or mention_repos:
        v.hints.append(Finding("MENTION_FAILED", "hint", None, {"count": _count(notes, "mention_failures"),
                                                                "repos": mention_repos}))

    # 拿不准：第一次运行还没结束、锚点之后还没有结束记录、还没有仓库记录
    if not end_fresh:
        confirm("no_end", start_age)
        deadline(health.T_STALE - since)
    elif not repos and not (result == "ok" and end.get("devices_synced") is True):
        confirm("no_repos", start_age)
    v.red.sort(key=lambda f: ORDER.index(f.code))
    v.due = min(deadlines, default=None)
    return v


def for_repo(v, repo):
    """会话报告用的副本：只留本体类、项目 repo 自己的和整次扫描的判定，v 本身不动（托盘、main.py health
    照旧用它）。repo 是一个群键，或一个文件夹挂着的几个群的键（列表或元组，同一个仓库）；是 ""、空的
    （认不出这个文件夹是哪个项目）时什么项目都不匹配，unscoped 为真。

    整次扫描的 LAST_FAILED、LAST_INTERRUPTED 不属于任何项目，但要留着：丢了会话那一行会说“正常”。
    AI_FAILED、STATUS_FAILED、EXPLAIN_FAILED 是整机的，去掉；AI_WAITING、MENTION_FAILED 只在含这个项目时留一条只有它的。
    pending 是整机的待审数，不用。health.json 里还没有这个项目（刚加入，还没扫过）时正在确认，不说正常。"""
    keys = _keys(repo)
    scoped = copy.copy(v)
    scoped.red = [f for f in v.red if f.repo is None or f.repo in keys]
    hints = []
    for f in v.hints:
        if f.code in ("AI_WAITING", "MENTION_FAILED"):
            own = [key for key in keys if key in (f.facts.get("repos") or ())]
            if own:
                hints.append(Finding(f.code, f.level, None, dict(f.facts, repos=own, count=None)))
        elif f.code in ("LAST_FAILED", "LAST_INTERRUPTED", "OLD_SCAN_TASK", *APP) or (f.repo is not None and f.repo in keys):
            hints.append(f)
    scoped.hints = hints
    scoped.attempt_failed = [name for name in v.attempt_failed if name in keys]
    scoped.pending = None
    scoped.unscoped = not keys
    if keys and isinstance(v.source, dict) and scoped.ok:
        records = [v.source.get("repos", {}).get(key) for key in keys]
        if any(record is None for record in records):
            scoped.confirming = {"why": "no_repo_record"}
        elif not all(record.get("last_seen") or record.get("last_ok") for record in records):
            scoped.confirming = {"why": "no_repo_success"}
    return scoped


def _keys(repo):
    """会话所在的群键：一个，或一个文件夹挂着的几个；去掉空的（认不出）。"""
    return [key for key in ([repo] if isinstance(repo, str) else repo) if key]


def _after(s, opened):
    """s 在 opened 之后：同一次开机（只看两个单调钟：事件开着时改了时钟也照样能关），醒着时间更晚。"""
    return _monotonic(opened, s) and s["awake"] > opened["awake"]


def body_recovered(h, opened):
    """本体类事件可以关了吗：有一次在事件开启（opened）之后才开始的运行以 ok 或 repo_errors 结束。"""
    try:
        end = h["last_end"]
        return end["result"] in ("ok", "repo_errors") and _after(end["started"], opened)
    except Exception:
        return False


def repo_recovered(h, repo, opened):
    """仓库类事件可以关了吗：这个仓库在事件开启之后拉到过（last_seen；partial 也算）。"""
    try:
        record = h["repos"][repo]
        return _after(record.get("last_seen") or record.get("last_ok"), opened)
    except Exception:
        return False


# ---- 一次性读者 ----

def _borrowed_anchor(data, now):
    """托盘在跑（tray.lock 有人持有）且 tray.json 的 last_check 是这次开机、不到 TRAY_WRITE_EVERY + CAP 秒：
    用托盘的锚点（托盘知道唤醒、屏幕亮起、改时钟）。否则 None。"""
    try:
        if health.lock_held(data / health.TRAY_LOCK) is not True:
            return None
        tray = health.read(data / "tray.json")
        last, anchor = tray["last_check"], tray["anchor"]
        if not health.same_boot(last, now) or now["awake"] - last["awake"] >= health.TRAY_WRITE_EVERY + health.CAP:
            return None
        return anchor["awake"] if health.same_boot(anchor, now) else None
    except Exception:
        return None


def _stamps(h):
    """一次性读者起算用的时间戳：上次开始、上次结束、每个仓库最后拉到的时间（缺的跳过）。"""
    found = []
    if not isinstance(h, dict):
        return found
    for key in ("last_start", "last_end"):
        if isinstance(h.get(key), dict):
            found.append(h[key].get("at"))
    if isinstance(h.get("repos"), dict):
        for record in h["repos"].values():
            if isinstance(record, dict):
                found.append(record.get("last_seen") or record.get("last_ok"))
    return found


def _changed_anchor(h, now):
    """只有墙钟对不上的时间戳（记下之后改过时钟）里最晚的醒着时间；没有时 0。一次性读者不知道什么时候改的时钟，
    就从这些记录起算（design 用例 4），不把它们当成上一次开机的、从开机算起。"""
    return max((s["awake"] for s in _stamps(h) if _wall_changed(s, now)), default=0.0)


def _late_start(h, now, alive):
    """最新的一次运行隔了很久才开始（之前的结束记录是 T_STALE 以前的、别的开机的，或者没有：刚登录、注销后又登录、
    之前停了很久），而且它还在跑（查不了也算），别的运行都不在：返回它开始的醒着时间，否则 None。

    从它开始算起：它跑完之前不拿它开始前的记录判断仓库多久没拉到（刚登录时第一次扫描期间不误报 NO_SUCCESS），
    会话那一行说“正在确认”。它自己的 HUNG 照样按真正的年龄算；它死了就不再借。"""
    try:
        start = h["last_start"]
        at, entries = start["at"], h["open"]
        if (not _monotonic(at, now) or start["run"] not in entries
                or health.process_state(entries[start["run"]], now, alive) is False):
            return None
        if any(health.process_state(entry, now, alive) is True for run, entry in entries.items() if run != start["run"]):
            return None
        end = h.get("last_end")
        if end is not None and _monotonic(end["at"], at) and at["awake"] - end["at"]["awake"] < health.T_STALE:
            return None
        return at["awake"]
    except Exception:
        return None


def _crash(data, at, previous=False):
    settings = health.read(locations.settings_file(data))
    enabled = not isinstance(settings, dict) or settings.get("tray_enabled", True)
    return Finding("APP_CRASHED", "red" if running.autostart(data, enabled) else "hint",
                   facts=dict(at=at, starts=0, previous=previous, current=True))


def _not_running(v, app, data):
    """Dot Bridge 没在运行时本来就不扫描：“多久没扫描”和退出前的结果都不算问题，只说它没在运行、没有检查。卡住的扫描
    进程可能比它活得久，照报。"""
    lost = app.kind == running.CRASHED and (app.starts >= running.STARTS or (app.idle or 0) >= health.T_STALE)
    found = Finding({running.QUIT: "QUIT", running.UPDATING: "UPDATING", running.CRASHED: "CRASHED"}.get(app.kind, "CLOSED"),
                    "red" if lost else "hint", None, {"at": app.at, "starts": app.starts, "current": True})
    if sys.platform == "win32":
        if app.kind == running.CRASHED:
            found = _crash(data, app.at)
        elif app.kind == running.SYSTEM_QUIT:
            found.code = "SYSTEM_QUIT"
        lost = found.level == "red"
    v.red = [found] * lost + [f for f in v.red if f.code == "HUNG"]
    v.hints = [] if lost else [found]
    v.confirming, v.attempt_failed = None, []


_UNREAD = object()


def one_shot(data, now, *, alive=None, report=_UNREAD):
    """一次性读者（会话开头的报告、main.py health）的判定。

    锚点是开机（醒着时间 0），能借就借托盘的；记下之后改过时钟的记录从它们起算（design 用例 4）；最新的一次运行隔了
    很久才开始、还在跑时从它开始算起（_late_start）。STOPPED 分两级：没到门槛只说“正在确认”，到了才红；门槛平时是
    T_STALE，最后一次运行之后睡过是 T_STALE_WAKE（开盖后马上开的会话不误报）。其他红色直接报。"""
    data = Path(data)
    alive = alive or health.alive
    h = health.read(data / health.HEALTH) if report is _UNREAD else report
    anchor = max(_borrowed_anchor(data, now) or 0.0, _changed_anchor(h, now))
    late = _late_start(h, now, alive)
    if late is not None:
        anchor = max(anchor, late)
    v = evaluate(h, now, anchor, alive=alive)
    stopped = next((f for f in v.red if f.code == "STOPPED"), None)
    if stopped is not None:
        slept = _slept(stopped.facts["at"], now)
        threshold = health.T_STALE_WAKE if slept is not None and slept > health.SLEPT_MIN else health.T_STALE
        if stopped.facts["seconds"] < threshold:
            v.red.remove(stopped)
            v.confirming = {"why": "wake", "seconds": stopped.facts["seconds"]}
    app = running.look(data, now)
    if app.kind != running.RUNNING:
        _not_running(v, app, data)
    elif sys.platform == "win32":
        tray = health.read(data / "tray.json")
        previous = tray.get("previous_crash") if isinstance(tray, dict) else None
        if isinstance(previous, dict) and _number(previous.get("wall")):
            crash = _crash(data, previous["wall"], previous=True)
            (v.red if crash.level == "red" else v.hints).insert(0, crash)
        if v.last and fresh(v.last["at"], now, anchor):
            ended = v.last.get("reason")
            if ended in ("hang", "launch"):
                v.red.insert(0, Finding("SCAN_ENDED", "red", facts={"reason": ended}))
            elif v.last["result"] in ("failed", "crash", "config") and "FAILING" not in v.codes():
                v.red.append(Finding("FAILING", "red", facts=dict(count=max(1, h["streak"]["failed"]),
                                     result=v.last["result"], error=v.last["error"])))
            if ended in ("quit", "hang", "launch") or "FAILING" in v.codes():
                v.hints = [finding for finding in v.hints if finding.code != "LAST_FAILED"]
    if sys.platform == "win32":
        retired = health.read(data / "retired-scan.json")
        if isinstance(retired, dict) and retired.get("code") == "SCAN_TOKEN_REQUIRED":
            at = retired.get("at")
            if isinstance(at, dict) and _number(at.get("wall")) and 0 <= now["wall"] - at["wall"] < health.T_STALE:
                v.hints.append(Finding("OLD_SCAN_TASK", "hint"))
    state = health.read(data / "state.json")
    update = state.get("update") if isinstance(state, dict) else None
    if isinstance(update, dict) and update.get("verification_failed"):
        v.hints.append(Finding("UPDATE_UNVERIFIED", "hint"))
    diagnostics = health.read(data / "group-diagnostics.json")
    if isinstance(diagnostics, dict):
        if diagnostics.get("error"):
            if diagnostics.get("state_damaged"):
                v.red.insert(0, Finding("GROUP_MIGRATION", "red", facts={"damaged": True}))
            else:
                v.red.append(Finding("GROUP_MIGRATION", "red", facts={"text": diagnostics["error"]}))
        v.hints.extend(Finding("MISSING_GITHUB", "hint", name)
                       for name in diagnostics.get("missing_github", []) if isinstance(name, str))
    return v


# ---- 托盘和暂停 ----

def _tray_error(tray):
    text = _text(tray.get("error"))
    errors = tray.get("errors")
    if text is None and isinstance(errors, list) and errors:
        text = _text(errors[-1])
    return text


def tray_status(data, now):
    """读者眼里托盘的状态：Finding 的列表（hint）。它没在运行由 one_shot 说。"""
    data = Path(data)
    tray = health.read(data / "tray.json")
    tray = tray if isinstance(tray, dict) else {}
    held = health.lock_held(data / health.TRAY_LOCK)
    last = tray.get("last_check")
    same = health.same_boot(last, now)
    last_age = now["awake"] - last["awake"] if same else None
    found = []
    broken = tray.get("status") == "import_error"
    if broken and (held is not False or tray.get("left") not in ("quit", "session")):
        found.append(Finding("IMPORT_ERROR", "hint", None, {"text": _tray_error(tray)}))
    if held is False:
        return found
    if held is True and not broken:
        if same:
            slept = health.slept(last, now)
            limit = health.T_TRAY_STUCK + (600 if slept is not None and slept > health.SLEPT_MIN else 0)
            if last_age >= limit:
                found.append(Finding("STUCK", "hint", None, {"seconds": last_age}))
        if tray.get("icon_ok") is False:
            found.append(Finding("NO_ICON", "hint", None, {}))
        installed = health.install_code(locations.root_of_data(data))
        if isinstance(tray.get("code"), str) and installed and tray["code"] != installed:
            found.append(Finding("OLD_VERSION", "hint", None, {"tray": tray["code"], "installed": installed}))
    starts = tray.get("starts") if isinstance(tray.get("starts"), list) else []
    recent = [t for t in starts if _number(t) and 0 <= now["wall"] - t < health.STARTS_WINDOW]
    if len(recent) >= 3:
        found.append(Finding("RESTARTS", "hint", None, {"count": len(recent), "text": _tray_error(tray)}))
    return found


def pause_until(data, now):
    """提醒暂停到的墙钟时间（tray.json 的 pause_until_wall）；没暂停、已到期、读不出时 None。比 now + PAUSE_MAX 还晚的
    当作已到期（时钟被往回拨了）。"""
    tray = health.read(Path(data) / "tray.json")
    until = tray.get("pause_until_wall") if isinstance(tray, dict) else None
    if _number(until) and now["wall"] < until <= now["wall"] + health.PAUSE_MAX:
        return until
    return None


# ---- 文字 ----
#
# 每句话一个键、整句一个模板。lang=None（会话报告、main.py health）用下面的 _ZH，输出和以前逐字相同，也不载入 i18n；
# 界面传 zh/en/ja，按同一个键从 i18n 目录（swall/catalog/verdict.py）取那种语言的整句。两边的中文必须逐字相同
# （tests/test_i18n_status.py 核对）。

RESIDENT_FIXES = {"STOPPED": "vd_fix_stopped", "HUNG": "vd_fix_hung", "UI_BROKEN": "vd_fix_ui",
                  "APP_CRASHED": "vd_fix_crash", "SCAN_ENDED": "vd_fix_stopped"}

_ZH = {
    **{key: FIXES[code] for code, key in RESIDENT_FIXES.items() if code in FIXES},
    "vd_old_scan": "旧扫描任务可能仍在运行。请按 README 清理旧任务，手动检查请用 main.py scan --manual",  # i18n: cli
    "vd_scan_launch": "无法启动扫描，请重启 Dot Bridge",  # i18n: cli
    "vd_scan_hang": "已结束卡住的扫描，下一轮会重试",  # i18n: cli
    "vd_system": "安全墙：Dot Bridge 未运行，已随系统退出。请打开 Dot Bridge 开始检查。",  # i18n: cli
    "vd_app_off": "安全墙：Dot Bridge 未运行，上次意外停止。请重新打开以继续检查。",  # i18n: cli
    "vd_previous": "安全墙：Dot Bridge 上次意外停止，现已重新打开。",  # i18n: cli
    "vd_tray_stuck": "托盘没有响应，请结束 main.py tray 进程并重新打开 Dot Bridge",  # i18n: cli
    "vd_time_unknown": "时间不明",  # i18n: cli
    "vd_dur_under_minute": "不到 1 分钟",  # i18n: cli
    "vd_dur_minutes": "{n} 分钟",  # i18n: cli
    "vd_dur_hours": "{n} 小时",  # i18n: cli
    "vd_original_missing": "原文没有记下",  # i18n: cli
    "vd_not_recorded": "没有记下",  # i18n: cli
    "vd_where_unknown": "位置不明",  # i18n: cli
    "vd_error_where": "{text}（{where}）",  # i18n: cli
    "vd_scoped_error": "{group}：{text}",  # i18n: cli
    "vd_last_success": "上次成功 {hm}",  # i18n: cli
    "vd_never_succeeded": "还没有成功过",  # i18n: cli
    "vd_list_sep": "、",  # i18n: cli
    "vd_claude_signed_out": "Claude 没登录？",  # i18n: cli
    "vd_class_network": "网络问题，请检查连接、代理和证书",  # i18n: cli
    "vd_class_auth": "登录被拒，请重新登录 GitHub 并确认仓库权限",  # i18n: cli
    "vd_class_roster": CLASS_TEXT["roster"],
    "vd_class_disk": CLASS_TEXT["disk"],
    "vd_class_other": CLASS_TEXT["other"],
    "vd_result_ok": RESULT_TEXT["ok"],
    "vd_result_repo_errors": RESULT_TEXT["repo_errors"],
    "vd_result_failed": RESULT_TEXT["failed"],
    "vd_result_config": RESULT_TEXT["config"],
    "vd_result_crash": RESULT_TEXT["crash"],
    "vd_result_busy": RESULT_TEXT["busy"],
    "vd_result_lock_lost": RESULT_TEXT["lock_lost"],
    "vd_result_terminated": RESULT_TEXT["terminated"],
    "vd_result_unknown": "未知结果",  # i18n: cli
    "vd_result_unrecognized": "不认识的结果 {result}",  # i18n: cli
    "vd_status_ok": STATUS_TEXT["ok"],
    "vd_status_partial": STATUS_TEXT["partial"],
    "vd_status_error": STATUS_TEXT["error"],
    "vd_status_skipped": STATUS_TEXT["skipped"],
    "vd_status_unfinished": STATUS_TEXT["unfinished"],
    "vd_status_not_run": STATUS_TEXT["not_run"],
    "vd_status_unknown": STATUS_TEXT["unknown"],
    "vd_app_crashed": "Dot Bridge 意外停止了（约 {hm}），没有自动重新打开",  # i18n: cli
    "vd_app_crashed_often": "Dot Bridge 1 小时内启动了 {n} 次，都意外停止了（最后一次约 {hm}）",  # i18n: cli
    "vd_state_damaged": "本机扫描记录 state.json 为空或已损坏，扫描已停止。请退出 Dot Bridge，保留原文件并从备份恢复。没有备份时，把它改名后重新打开：各群要重新确认一次，还没发出的信和转交记录会丢失",  # i18n: cli
    "vd_group_migration_plain": "群键迁移失败，请查看 health 详情",  # i18n: cli
    "vd_group_migration": "群键迁移失败：{text}",  # i18n: cli
    "vd_no_file_missing": "还没有任何扫描记录（data/health.json 不存在）：安装后的第一次扫描还没跑，或者扫描一开始就失败了",  # i18n: cli
    "vd_no_file_unreadable": "状态文件 data/health.json 读不出",  # i18n: cli
    "vd_no_file_schema": "状态文件 data/health.json 版本不一致，请重新运行安装命令",  # i18n: cli
    "vd_no_file_incomplete": "状态文件 data/health.json 内容不完整",  # i18n: cli
    "vd_no_file_other": "状态文件读不出",  # i18n: cli
    "vd_stopped_after_end": "扫描已经 {dur}没有运行（上次结束 {hm}）",  # i18n: cli
    "vd_stopped_after_start": "扫描已经 {dur}没有运行（上次开始 {hm}）",  # i18n: cli
    "vd_hung": "一次扫描从 {hm} 开始，已经 {dur}还没结束，它自己的 14 分钟上限也没生效（进程可能被挂起了）",  # i18n: cli
    "vd_failing_config_plain": "config.json 有错，已连续 {n} 次",  # i18n: cli
    "vd_failing_crash_plain": "程序出错，已连续 {n} 次",  # i18n: cli
    "vd_failing_scan_plain": "扫描出错，已连续 {n} 次",  # i18n: cli
    "vd_failing_config": "config.json 有错，已连续 {n} 次：{error}",  # i18n: cli
    "vd_failing_crash": "程序出错，已连续 {n} 次：{error}",  # i18n: cli
    "vd_failing_scan": "扫描出错，已连续 {n} 次：{error}",  # i18n: cli
    "vd_interrupted_plain": "最近 {n} 次扫描都没跑完",  # i18n: cli
    "vd_interrupted": "最近 {n} 次扫描都没跑完，最后停在：{where}",  # i18n: cli
    "vd_behind_plain": "{repo}：本机拉到了安全墙还没检查过的提交（{cls}，连续 {n} 次）",  # i18n: cli
    "vd_behind": "{repo}：这台电脑已经拉到了新提交（可能有新信），但安全墙拉不到，没法检查它们（安全墙这边的错误：{text}）",  # i18n: cli
    "vd_repo_fail_auth": "{repo}：GitHub 连续 {n} 次拒绝拉取，请重新登录并确认仓库权限",  # i18n: cli
    "vd_repo_fail_roster": "{repo}：config 里的你（me）不在成员名单里",  # i18n: cli
    "vd_repo_fail_disk": "{repo}：写不进磁盘（满了或没有权限）",  # i18n: cli
    "vd_ui_crashed_plain": "审核窗口刚打开就退出了",  # i18n: cli
    "vd_ui_broken_plain": "审核窗口打不开",  # i18n: cli
    "vd_ui_crashed": "有 {n} 封待审，审核窗口刚打开就退出了",  # i18n: cli
    "vd_ui_crashed_unknown": "可能有待审（待审数不明），审核窗口刚打开就退出了",  # i18n: cli
    "vd_ui_broken": "有 {n} 封待审，但审核窗口打不开：{text}",  # i18n: cli
    "vd_ui_broken_unknown": "可能有待审（待审数不明），但审核窗口打不开：{text}",  # i18n: cli
    "vd_no_success_busy": "扫描一直被别的操作占着（scan.lock），{repo} 已经 {dur}没有扫描成功",  # i18n: cli
    "vd_no_success_skipped": "{repo}：已经 {dur}没有扫描成功（时间预算一直没轮到它）",  # i18n: cli
    "vd_no_success_class": "{repo}：已经 {dur}没有扫描成功（{cls}）",  # i18n: cli
    "vd_no_success_plain": "{repo}：已经 {dur}没有扫描成功",  # i18n: cli
    "vd_no_success_error": "{repo}：已经 {dur}没有扫描成功（最近的错误：{text}）",  # i18n: cli
    "vd_no_success_status": "{repo}：已经 {dur}没有扫描成功（上次的状态：{status}）",  # i18n: cli
    "vd_update_unverified": "Dot Bridge 更新签名验证失败，已忽略此版本",  # i18n: cli
    "vd_missing_github": "{repo} 缺少 github，请在配置中补全所有者/仓库名",  # i18n: cli
    "vd_long_offline": "{repo} 已 {n} 小时没扫描，连不上 GitHub。请检查网络、代理和证书",  # i18n: cli
    "vd_offline": "{repo} 离线 {dur}（{seen}；联网后自动恢复）",  # i18n: cli
    "vd_fetch_status_unreadable": "{repo} 的仓库状态读不出",  # i18n: cli
    "vd_fetch_failed_plain": "{repo} 最近一次拉取失败（{cls}，{seen}）",  # i18n: cli
    "vd_record_unreadable": "{repo} 的记录看不懂（状态 {status}；{seen}）",  # i18n: cli
    "vd_fetch_failed": "{repo} 最近一次拉取失败（{cls}，已连续 {n} 次，{seen}）：{text}",  # i18n: cli
    "vd_ai_failed_plain": "AI 预检有失败的信",  # i18n: cli
    "vd_ai_failed": "AI 预检失败 {n} 封（{text}）",  # i18n: cli
    "vd_ai_waiting_count": "还有 {n} 封信在等 AI 预检（每次扫描只做一部分）",  # i18n: cli
    "vd_ai_waiting_repos": "{repos} 的 AI 预检或改动解读留给了下一次扫描（每次扫描只做一部分）",  # i18n: cli
    "vd_ai_waiting_budget": "上一次扫描因为时间预算把一部分活留给了下一次",  # i18n: cli
    "vd_status_failed": "状态文件检查失败，先不要读（{n} 个）",  # i18n: cli
    "vd_explain_failed": "改动说明生成失败 {n} 处",  # i18n: cli
    "vd_mention_failed_count": "@ 提醒发不出去 {n} 条（gh 没登录？）",  # i18n: cli
    "vd_mention_retry": "@ 提醒重试留给了下一次扫描",  # i18n: cli
    "vd_interrupted_last_plain": "上一次扫描没跑完",  # i18n: cli
    "vd_interrupted_last": "上一次扫描没跑完（{when}，停在：{where}）",  # i18n: cli
    "vd_last_failed": "上一次扫描没成功（{result}）",  # i18n: cli
    "vd_last_failed_before": "上一次扫描没成功（{result}；再上一次出错）",  # i18n: cli
    "vd_last_failed_error": "上一次扫描没成功（{result}）：{error}",  # i18n: cli
    "vd_tray_start_failed_plain": "托盘启动失败",  # i18n: cli
    "vd_tray_start_failed": "托盘启动失败：{text}",  # i18n: cli
    "vd_tray_no_icon": "托盘在运行，但图标没显示（被拖出菜单栏 / 没能加到通知区域）",  # i18n: cli
    "vd_tray_old_version": "托盘还是旧版本，正在等它重启",  # i18n: cli
    "vd_tray_restarts_plain": "托盘 1 小时内重启了 {n} 次",  # i18n: cli
    "vd_tray_restarts": "托盘 1 小时内重启了 {n} 次，最后的错误：{text}",  # i18n: cli
    "vd_confirm_no_end": "还没有看到新的扫描跑完；刚打开 Dot Bridge、刚登录或刚唤醒时会这样",  # i18n: cli
    "vd_confirm_no_end_mac": "还没有看到新的扫描跑完；刚打开 Dot Bridge、刚登录或刚唤醒时会这样",  # i18n: cli
    "vd_confirm_no_repos": "还没有仓库的扫描记录",  # i18n: cli
    "vd_confirm_unfinished": "上次扫描没跑完",  # i18n: cli
    "vd_confirm_run_clock": "扫描开始时的计时记录不完整，运行时长无法确认",  # i18n: cli
    "vd_confirm_no_repo_record": "还没有这个项目的扫描记录（刚加入时会这样）",  # i18n: cli
    "vd_confirm_no_repo_success": "还没有成功核对过这个项目",  # i18n: cli
    "vd_confirm_liveness": "一次扫描已经 {dur}没有新记录，查不到它的进程还在不在",  # i18n: cli
    "vd_confirm_liveness_brief": "一次扫描不到 1 分钟前还有新记录，但查不到它的进程还在不在",  # i18n: cli
    "vd_confirm_quiet": "已经 {dur}没有扫描记录；刚打开 Dot Bridge、刚开机、刚登录或刚唤醒时会这样",  # i18n: cli
    "vd_confirm_quiet_mac": "已经 {dur}没有扫描记录；刚打开 Dot Bridge、刚开机、刚登录或刚唤醒时会这样",  # i18n: cli
    "vd_confirm_quiet_brief": "还没有扫描记录；刚打开 Dot Bridge、刚开机、刚登录或刚唤醒时会这样",  # i18n: cli
    "vd_confirm_quiet_brief_mac": "还没有扫描记录；刚打开 Dot Bridge、刚开机、刚登录或刚唤醒时会这样",  # i18n: cli
    "vd_line_quit": "安全墙：Dot Bridge 未运行（{hm} 退出），之后的新信和仓库改动没有经过检查。"  # i18n: cli
                    "要恢复检查，请打开 Dot Bridge（开始菜单或桌面，或运行 main.py open）。",
    "vd_line_quit_mac": "安全墙：Dot Bridge 未运行（{hm} 退出），之后的新信和仓库改动没有经过检查。"  # i18n: cli
                        "要恢复检查，请打开 Dot Bridge（“应用程序”里，或运行 main.py open）。",
    "vd_line_closed": "安全墙：Dot Bridge 未运行（这次登录后还没打开，上次运行到 {hm}），之后的新信和仓库改动没有经过检查。"  # i18n: cli
                      "要恢复检查，请打开 Dot Bridge（开始菜单或桌面，或运行 main.py open）。",
    "vd_line_closed_mac": "安全墙：Dot Bridge 未运行（这次登录后还没打开，上次运行到 {hm}），之后的新信和仓库改动没有经过检查。"  # i18n: cli
                          "要恢复检查，请打开 Dot Bridge（“应用程序”里，或运行 main.py open）。",
    "vd_line_never": "安全墙：Dot Bridge 未运行（还没有打开过），新信和仓库改动没有经过检查。"  # i18n: cli
                     "要开始检查，请打开 Dot Bridge（开始菜单或桌面，或运行 main.py open）。",
    "vd_line_never_mac": "安全墙：Dot Bridge 未运行（还没有打开过），新信和仓库改动没有经过检查。"  # i18n: cli
                         "要开始检查，请打开 Dot Bridge（“应用程序”里，或运行 main.py open）。",
    "vd_line_updating": "安全墙：Dot Bridge 未运行，正在更新。更新完会重新打开，这期间新信和仓库改动没有经过检查。",  # i18n: cli
    "vd_line_crashed": "安全墙：Dot Bridge 意外停止了（约 {hm}），一分钟内会自动重新打开；在那之前新信和仓库改动没有经过检查。",  # i18n: cli
    "vd_line_clock": "安全墙：状态读不出（本机的时钟读不出，没法判断扫描是否按时）。",  # i18n: cli
    "vd_line_red": "安全墙异常：{reason}。运行 main.py health 查看原因；常见修法是重新运行安装命令。修好之前，新信没有经过安全墙。",  # i18n: cli
    "vd_line_checking": "安全墙：正在确认（{why}）。",  # i18n: cli
    "vd_line_offline": "安全墙：{repo} 已离线 {dur}（{seen}）；这期间拉到的新信没有经过安全墙。",  # i18n: cli
    "vd_line_last_failed": "安全墙：在运行，但上一次扫描没成功（{result}）。",  # i18n: cli
    "vd_line_last_failed_before": "安全墙：在运行，但上一次扫描没成功（{result}；再上一次出错）。",  # i18n: cli
    "vd_line_interrupted": "安全墙：在运行，但上一次扫描没跑完。",  # i18n: cli
    "vd_line_repo_unreadable": "安全墙：在运行，但 {repo} 的仓库状态读不出。",  # i18n: cli
    "vd_line_fetch_failed": "安全墙：在运行，但 {repo} 最近一次拉取失败（{cls}，{seen}）。",  # i18n: cli
    "vd_line_incomplete": "安全墙：状态读不出（判定不完整）。",  # i18n: cli
    "vd_line_unscoped": UNSCOPED_TEXT,
    "vd_line_ok": "安全墙：正常，上次扫描 {hm}。",  # i18n: cli
    "vd_line_ok_slept": "安全墙：正常，上次扫描 {hm}（睡眠前）。",  # i18n: cli
    "vd_line_ok_running": "安全墙：正常，上次扫描 {hm}；这一次扫描已经进行了 {dur}。",  # i18n: cli
    "vd_line_ok_slept_running": "安全墙：正常，上次扫描 {hm}（睡眠前）；这一次扫描已经进行了 {dur}。",  # i18n: cli
}

_CLASS_KEYS = {"network": "vd_class_network", "auth": "vd_class_auth", "roster": "vd_class_roster",
               "disk": "vd_class_disk", "other": "vd_class_other"}
_RESULT_KEYS = {"ok": "vd_result_ok", "repo_errors": "vd_result_repo_errors", "failed": "vd_result_failed",
                "config": "vd_result_config", "crash": "vd_result_crash", "busy": "vd_result_busy",
                "lock_lost": "vd_result_lock_lost", "terminated": "vd_result_terminated"}
_STATUS_KEYS = {"ok": "vd_status_ok", "partial": "vd_status_partial", "error": "vd_status_error",
                "skipped": "vd_status_skipped", "unfinished": "vd_status_unfinished", "not_run": "vd_status_not_run",
                "unknown": "vd_status_unknown"}


def _i18n():
    """界面要按语言出字时才载入 i18n。调用方（clientapi、托盘）自己早已载入它；会话和命令行（lang=None）从不走到这里。"""
    return importlib.import_module(__package__ + ".i18n")


def _say(lang, key, n=None, **fields):
    """整句：lang=None 时是会话和命令行的中文（_ZH），否则是目录里那种语言的写法。n 是要按单复数选句的数。"""
    # 有 _mac 版的键在 macOS 上用它：Windows 说 sign-in / サインイン，macOS 说 login / ログイン，打开程序的地方也不同
    if sys.platform == "darwin" and key + "_mac" in _ZH:
        key += "_mac"
    if lang is None:
        return _ZH[key].format(**fields) if n is None else _ZH[key].format(n=n, **fields)
    i18n = _i18n()
    return i18n.t(key, lang, **fields) if n is None else i18n.tn(key, n, lang, **fields)


def _orig(text, lang):
    """记下的原文（health.json 的 error.text 等）：界面按语言翻目录认得的中文，别的原样；lang=None 原样。

    整次扫描失败时，原文是几条错误用换行接起来的（health._result），每条前面可能带“群键：”（scan.py）：
    en/ja 逐行翻，群键原样留着、冒号按那种语言写。"""
    if lang is None or not isinstance(text, str):
        return text
    i18n = _i18n()
    if lang == "zh":
        return i18n.diagnostic(text, lang)
    return "\n".join(_orig_line(i18n, line, lang) for line in text.split("\n"))


# 原文里的两个标点，是存进 health.json 的中文原文的一部分：scan.py 写在群键后的冒号、health.py 连钩子名的顿号
_STORED_COLON, _STORED_SEP = "：", "、"  # i18n: wire


def _orig_line(i18n, line, lang):
    """一条原文。整句认不出、但“前缀：其余”里的其余认得出时，前缀（群键，不带空白）原样；认不出的原样。
    翻出来的句子里还留着的顿号是原文里的列表（几个钩子名），按那种语言的分隔符写。"""
    shown, prefix = i18n.diagnostic(line, lang), None
    if shown == line:
        prefix, colon, rest = line.partition(_STORED_COLON)
        if not colon or not prefix or not rest or any(c.isspace() for c in prefix):
            return line
        shown = i18n.diagnostic(rest, lang)
        if shown == rest:
            return line
    shown = _say(lang, "vd_list_sep").join(shown.split(_STORED_SEP))
    return shown if prefix is None else _say(lang, "vd_scoped_error", group=prefix, text=shown)


def _class(cls, lang):
    return _say(lang, _CLASS_KEYS.get(cls, "vd_class_other"))


def _result(result, lang, missing):
    """结果词；不认识的结果用 missing（一个键）。"""
    return _say(lang, _RESULT_KEYS[result] if result in _RESULT_KEYS else missing)


def _hm(wall, now, localtime=time.localtime, lang=None):
    """本地时间 15:42；不是今天时 12-06 15:42。"""
    try:
        moment, today = localtime(wall), localtime(now["wall"])
        return time.strftime("%H:%M" if moment[:3] == today[:3] else "%m-%d %H:%M", moment)
    except Exception:
        return _say(lang, "vd_time_unknown")


def _dur(seconds, lang=None):
    if not _number(seconds) or seconds < 60:
        return _say(lang, "vd_dur_under_minute")
    if seconds < STALE_SPLIT:
        return _say(lang, "vd_dur_minutes", int(seconds // 60))
    return _say(lang, "vd_dur_hours", int(seconds // 3600))


def _clip(text, limit=200):
    """一行：空白合成一个空格，最多 limit 字。"""
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _error_text(error, lang=None):
    if not isinstance(error, dict):
        return _clip(_orig(error, lang)) if _text(error) else _say(lang, "vd_original_missing")
    text = _orig(_text(error), lang) or _say(lang, "vd_original_missing")
    if error.get("type"):
        text = f"{error['type']} {text}"
    if error.get("where"):
        text = _say(lang, "vd_error_where", text=text, where=error["where"])
    return _clip(text)


def _seen(facts, now, localtime, lang=None):
    seen = facts.get("seen")
    if _number(seen):
        return _say(lang, "vd_last_success", hm=_hm(seen, now, localtime, lang))
    return _say(lang, "vd_never_succeeded")


def _detail(text, lang, limit, missing="vd_original_missing", closed=False):
    """原文（界面里翻成那种语言），截到 limit 字；没有时用 missing 那句。closed：放进括号，en/ja 去掉它自己的句号。"""
    shown = _orig(text, lang) or _say(lang, missing)
    if closed and lang is not None:
        shown = _i18n().clause(shown, lang)
    return _clip(shown, limit)


def reason(f, now, *, localtime=time.localtime, plain=False, lang=None):
    """红色代码的原因（不带句号）。plain：会话里的写法，只有固定类别、时间和次数，不带原文（原文在 main.py health）。"""
    x = f.facts
    if f.code == "SCAN_ENDED":
        return _say(lang, "vd_scan_" + x["reason"])
    if f.code == "APP_CRASHED" and x.get("previous"):
        return _say(lang, "vd_previous")[:-1]
    if f.code in ("CRASHED", "APP_CRASHED"):
        hm = _hm(x["at"], now, localtime, lang)
        if x["starts"] >= running.STARTS:
            return _say(lang, "vd_app_crashed_often", x["starts"], hm=hm)
        return _say(lang, "vd_app_crashed", hm=hm)
    if f.code == "GROUP_MIGRATION":
        if x.get("damaged"):
            return _say(lang, "vd_state_damaged")
        if plain:
            return _say(lang, "vd_group_migration_plain")
        return _say(lang, "vd_group_migration", text=_clip(_orig(x.get("text"), lang), 300))
    if f.code == "NO_FILE":
        return _say(lang, {"missing": "vd_no_file_missing", "unreadable": "vd_no_file_unreadable",
                           "schema": "vd_no_file_schema",
                           "incomplete": "vd_no_file_incomplete"}.get(x.get("state"), "vd_no_file_other"))
    if f.code == "STOPPED":
        return _say(lang, "vd_stopped_after_end" if x.get("ended") else "vd_stopped_after_start",
                    dur=_dur(x["seconds"], lang), hm=_hm(x["since"], now, localtime, lang))
    if f.code == "HUNG":
        return _say(lang, "vd_hung", hm=_hm(x["since"], now, localtime, lang), dur=_dur(x["seconds"], lang))
    if f.code == "FAILING":
        # 次数是连续整次失败的次数；最近一次可能只是 scan.lock 被占（busy）或被结束，不拿它的结果词配这个次数
        plain_key, key = {"config": ("vd_failing_config_plain", "vd_failing_config"),
                          "crash": ("vd_failing_crash_plain", "vd_failing_crash")}.get(
            x.get("result"), ("vd_failing_scan_plain", "vd_failing_scan"))
        if plain:
            return _say(lang, plain_key, x["count"])
        return _say(lang, key, x["count"], error=_error_text(x.get("error"), lang))
    if f.code == "INTERRUPTED":
        if plain:
            return _say(lang, "vd_interrupted_plain", x["count"])
        return _say(lang, "vd_interrupted", x["count"], where=x.get("where") or _say(lang, "vd_where_unknown"))
    if f.code == "BEHIND":
        if plain:
            return _say(lang, "vd_behind_plain", x["count"], repo=f.repo, cls=_class(x.get("class"), lang))
        return _say(lang, "vd_behind", repo=f.repo,
                    text=_detail(x.get("text"), lang, 120, "vd_not_recorded", closed=True))
    if f.code == "REPO_FAIL":
        key = {"auth": "vd_repo_fail_auth", "roster": "vd_repo_fail_roster", "disk": "vd_repo_fail_disk"}[x["class"]]
        return _say(lang, key, x["count"], repo=f.repo)
    if f.code == "UI_BROKEN":
        crashed = x.get("result") == "crashed"
        if plain:   # 原文是整机的；letters 也是整机的待审数
            return _say(lang, "vd_ui_crashed_plain" if crashed else "vd_ui_broken_plain")
        letters = x["letters"] if _int(x.get("letters")) else None
        if crashed:
            return _say(lang, "vd_ui_crashed" if letters is not None else "vd_ui_crashed_unknown", letters)
        return _say(lang, "vd_ui_broken" if letters is not None else "vd_ui_broken_unknown", letters,
                    text=_detail(x.get("text"), lang, 120))
    if f.code == "NO_SUCCESS":
        if x.get("class") == "network" and (x.get("seconds") or 0) >= health.T_OFFLINE:
            return _say(lang, "vd_long_offline", int(x["seconds"] // 3600), repo=f.repo)
        dur = _dur(x["seconds"], lang)
        # 一直被占、一直没轮到：这两句本来就只有固定原因，会话里也照说（不然两种情况说法完全一样）
        if x.get("busy"):
            return _say(lang, "vd_no_success_busy", repo=f.repo, dur=dur)
        if x.get("status") == "skipped":
            return _say(lang, "vd_no_success_skipped", repo=f.repo, dur=dur)
        if plain:
            if x.get("text"):
                return _say(lang, "vd_no_success_class", repo=f.repo, dur=dur, cls=_class(x.get("class"), lang))
            return _say(lang, "vd_no_success_plain", repo=f.repo, dur=dur)
        if x.get("text"):
            return _say(lang, "vd_no_success_error", repo=f.repo, dur=dur,
                        text=_detail(x["text"], lang, 120, closed=True))
        status = x.get("status")
        return _say(lang, "vd_no_success_status", repo=f.repo, dur=dur,
                    status=_say(lang, _STATUS_KEYS[status]) if status in _STATUS_KEYS else status)
    return f.code


def hint_text(f, now, *, localtime=time.localtime, plain=False, lang=None):
    """提示的文字（不带句号）。plain：会话里的写法，只有固定类别、时间和次数，不带原文（原文在 main.py health）。"""
    x = f.facts
    if f.code in APP:
        return _app_line(f, now, localtime, lang)[:-1]
    if f.code == "OLD_SCAN_TASK":
        return _say(lang, "vd_old_scan")
    if f.code == "UPDATE_UNVERIFIED":
        return _say(lang, "vd_update_unverified")
    if f.code == "MISSING_GITHUB":
        return _say(lang, "vd_missing_github", repo=f.repo)
    if f.code == "OFFLINE":
        return _say(lang, "vd_offline", repo=f.repo, dur=_dur(x["seconds"], lang), seen=_seen(x, now, localtime, lang))
    if f.code == "ATTEMPT_FAILED":
        cls = _class(x.get("class"), lang)
        seen = _seen(x, now, localtime, lang)
        if plain:   # first_line 用的就是这两句（facts 可以是空的：只知道 attempt_failed 里有这个仓库）
            if x.get("status"):
                return _say(lang, "vd_fetch_status_unreadable", repo=f.repo)
            return _say(lang, "vd_fetch_failed_plain", repo=f.repo, cls=cls, seen=seen)
        if x.get("status"):
            return _say(lang, "vd_record_unreadable", repo=f.repo, status=_clip(x["status"], 40), seen=seen)
        return _say(lang, "vd_fetch_failed", x["count"], repo=f.repo, cls=cls, seen=seen,
                    text=_detail(x.get("text"), lang, 120))
    if f.code == "AI_FAILED":
        if plain:   # 原文是别的项目的信的分析错误（for_repo 已经去掉这条；防以后有人直接打印）
            return _say(lang, "vd_ai_failed_plain")
        return _say(lang, "vd_ai_failed", x["count"],
                    text=_detail(x.get("text"), lang, 80, "vd_claude_signed_out", closed=True))
    if f.code == "AI_WAITING":
        if x.get("count"):
            return _say(lang, "vd_ai_waiting_count", x["count"])
        if x.get("repos"):
            return _say(lang, "vd_ai_waiting_repos", repos=_say(lang, "vd_list_sep").join(x["repos"]))
        return _say(lang, "vd_ai_waiting_budget")
    if f.code == "STATUS_FAILED":
        return _say(lang, "vd_status_failed", x["count"])
    if f.code == "EXPLAIN_FAILED":
        return _say(lang, "vd_explain_failed", x["count"])
    if f.code == "MENTION_FAILED":
        if x.get("count"):
            return _say(lang, "vd_mention_failed_count", x["count"])
        return _say(lang, "vd_mention_retry")
    if f.code == "LAST_INTERRUPTED":
        since = x.get("since")
        if plain:   # 停在哪里是整机的（可能带别的项目和本机路径）
            return _say(lang, "vd_interrupted_last_plain")
        when = _hm(since, now, localtime, lang) if _number(since) else _say(lang, "vd_time_unknown")
        return _say(lang, "vd_interrupted_last", when=when, where=x.get("where") or _say(lang, "vd_where_unknown"))
    if f.code == "LAST_FAILED":
        result = x.get("result")
        if plain:   # 原文是整次扫描的所有错误拼起来的，带别的项目和本机路径；结果不认识时也不给原词
            label = _result(result, lang, "vd_result_unknown")
            return _say(lang, "vd_last_failed_before" if x.get("before") else "vd_last_failed", result=label)
        if result in _RESULT_KEYS:
            label = _result(result, lang, "vd_result_failed")
        elif isinstance(result, str):
            label = _say(lang, "vd_result_unrecognized", result=_clip(result, 40))
        else:
            label = _say(lang, "vd_result_failed")
        if x.get("before"):   # scan.lock 被占的那一次没有原文；再上一次失败了
            return _say(lang, "vd_last_failed_before", result=label)
        if x.get("error") is None and x.get("result") == "terminated":
            return _say(lang, "vd_last_failed", result=label)
        return _say(lang, "vd_last_failed_error", result=label, error=_error_text(x.get("error"), lang))
    return f.code


def tray_text(f, plain=False, *, lang=None):
    """托盘那几行（不带句号）。plain：会话里的写法，托盘进程的原文换成固定文案（原文在 main.py health）。"""
    x = f.facts
    if f.code == "STUCK":
        return _say(lang, "vd_tray_stuck")
    if f.code == "IMPORT_ERROR":
        if plain:
            return _say(lang, "vd_tray_start_failed_plain")
        return _say(lang, "vd_tray_start_failed", text=_detail(x.get("text"), lang, 120))
    if f.code == "NO_ICON":
        return _say(lang, "vd_tray_no_icon")
    if f.code == "OLD_VERSION":
        return _say(lang, "vd_tray_old_version")
    if f.code == "RESTARTS":
        if plain:
            return _say(lang, "vd_tray_restarts_plain", x["count"])
        return _say(lang, "vd_tray_restarts", x["count"], text=_detail(x.get("text"), lang, 120, "vd_not_recorded"))
    return f.code


def _confirm_text(confirming, *, lang=None):
    why, seconds = confirming.get("why"), confirming.get("seconds")
    if why == "no_end":
        return _say(lang, "vd_confirm_no_end")
    if why == "no_repos":
        return _say(lang, "vd_confirm_no_repos")
    if why == "unfinished":
        return _say(lang, "vd_confirm_unfinished")
    if why == "run_clock":
        return _say(lang, "vd_confirm_run_clock")
    if why == "no_repo_record":   # for_repo：health.json 里还没有这个项目
        return _say(lang, "vd_confirm_no_repo_record")
    if why == "no_repo_success":
        return _say(lang, "vd_confirm_no_repo_success")
    # Under a minute the sentence is another one, not the same with "less than a minute" in it.
    brief = not _number(seconds) or seconds < 60
    if why == "liveness":
        return _say(lang, "vd_confirm_liveness_brief") if brief else _say(lang, "vd_confirm_liveness",
                                                                          dur=_dur(seconds, lang))
    return _say(lang, "vd_confirm_quiet_brief") if brief else _say(lang, "vd_confirm_quiet", dur=_dur(seconds, lang))


def _app_line(f, now, localtime, lang):
    at = f.facts["at"]
    if f.code == "APP_CRASHED":
        return _say(lang, "vd_previous" if f.facts.get("previous") else "vd_app_off")
    if f.code == "SYSTEM_QUIT":
        return _say(lang, "vd_system")
    if f.code == "CLOSED" and at is None:
        return _say(lang, "vd_line_never")
    if f.code == "UPDATING":
        return _say(lang, "vd_line_updating")
    key = {"QUIT": "vd_line_quit", "CLOSED": "vd_line_closed", "CRASHED": "vd_line_crashed"}[f.code]
    return _say(lang, key, hm=_hm(at, now, localtime, lang))


def first_line(v, now, *, localtime=time.localtime, lang=None):
    """会话那一行的正文（不带 [bridge] 前缀）：异常、正在确认、离线、在运行但拉取失败、正常，只有一种。原因都是
    会话里的写法（plain：固定类别、时间和次数，原文在 main.py health 的详情行）；v.unscoped 时不说“正常”。
    Dot Bridge 没在运行时首先说这件事。"""
    if v.red and v.red[0].facts.get("previous"):
        return _app_line(v.red[0], now, localtime, lang)
    if v.app:
        return _app_line(v.app, now, localtime, lang)
    if v.hints and v.hints[0].facts.get("previous") and not v.red:
        return _app_line(v.hints[0], now, localtime, lang)
    if v.state == "clock" and "CRASHED" not in v.codes():
        return _say(lang, "vd_line_clock")
    if v.red:
        # Keep the existing, non-diagnostic session line for a single failed check.
        first = v.red[0]
        if first.code == "GROUP_MIGRATION" and first.facts.get("damaged"):
            return reason(first, now, lang=lang)
        if first.code == "FAILING" and first.facts["count"] == 1:
            return _say(lang, "vd_line_last_failed", result=_result(first.facts["result"], lang, "vd_result_unknown"))
        return _say(lang, "vd_line_red", reason=reason(first, now, localtime=localtime, plain=True, lang=lang))
    if v.confirming:
        return _say(lang, "vd_line_checking", why=_confirm_text(v.confirming, lang=lang))
    hint = {f.code: f for f in reversed(v.hints)}   # 每种取第一条
    offline = hint.get("OFFLINE")
    if offline is not None:
        return _say(lang, "vd_line_offline", repo=offline.repo, dur=_dur(offline.facts["seconds"], lang),
                    seen=_seen(offline.facts, now, localtime, lang))
    # 最近一次运行或拉取没成功：绝不说“正常”（和 hint_text 的会话写法同一句，只是整句写在一个模板里）
    if "LAST_FAILED" in hint:
        x = hint["LAST_FAILED"].facts
        return _say(lang, "vd_line_last_failed_before" if x.get("before") else "vd_line_last_failed",
                    result=_result(x.get("result"), lang, "vd_result_unknown"))
    interrupted = hint.get("LAST_INTERRUPTED")
    if interrupted is not None and interrupted.facts.get("current"):
        return _say(lang, "vd_line_interrupted")
    failed = hint.get("ATTEMPT_FAILED")
    if failed is None and v.attempt_failed:   # 只知道这个仓库最近一次拉取失败，没有提示：事实是空的
        failed = Finding("ATTEMPT_FAILED", "hint", v.attempt_failed[0])
    if failed is not None:
        x = failed.facts
        if x.get("status"):
            return _say(lang, "vd_line_repo_unreadable", repo=failed.repo)
        return _say(lang, "vd_line_fetch_failed", repo=failed.repo, cls=_class(x.get("class"), lang),
                    seen=_seen(x, now, localtime, lang))
    if not v.ok or not isinstance(v.last, dict):
        return _say(lang, "vd_line_incomplete")
    if v.unscoped:   # 本体好好的，但不知道是哪个项目：项目的状态没看，不能说正常
        return _say(lang, "vd_line_unscoped")
    at = v.last["at"]
    slept = health.slept(at, now)
    before_sleep = slept is not None and slept > health.SLEPT_MIN
    hm = _hm(at["wall"], now, localtime, lang)
    if v.alive_run is not None:
        seconds = health.run_age(v.alive_run["at"], now) or 0
        if seconds >= health.T_STALE:
            return _say(lang, "vd_line_ok_slept_running" if before_sleep else "vd_line_ok_running", hm=hm,
                        dur=_dur(seconds, lang))
    return _say(lang, "vd_line_ok_slept" if before_sleep else "vd_line_ok", hm=hm)


def _extras(data, now, localtime, *, plain=False):
    """托盘那几行和暂停那一行。plain：会话里的写法（tray_text）。"""
    lines = []
    for f in tray_status(data, now):
        lines.append(tray_text(f, plain) + "。")  # i18n: cli
    until = pause_until(data, now)
    if until is not None:
        lines.append(f"提醒暂停到 {_hm(until, now, localtime)}（托盘里设的）。")  # i18n: cli
    return lines


def report_lines(data, now, *, repo=None, display_repo=None, localtime=time.localtime):
    """会话开头的报告最前面的几行：安全墙那一行，其他红色各一行，托盘、暂停各一行。

    文字一律是会话里的写法（plain：固定类别、时间和次数，原文只在 main.py health 的详情行）。repo 是会话所在的
    项目名（"" 表示认不出；一个文件夹挂着几个群时是它们的键）时只说这个项目和本体（for_repo）；None 时不分
    项目。display_repo：显示名，给了几个键时按同样的次序给几个。"""
    data = Path(data)
    v = one_shot(data, now)
    if repo is not None:
        v = for_repo(v, repo)
        if display_repo is not None and display_repo != repo:
            # 用全名做判定，只在生成会话文字的副本中换成显示名。
            shown = {repo: display_repo} if isinstance(repo, str) else dict(zip(repo, display_repo))
            v.red = [_copied(f, repo=shown[f.repo]) if f.repo in shown else f for f in v.red]
            v.hints = [_copied(f, repo=shown[f.repo]) if f.repo in shown else f for f in v.hints]
            v.attempt_failed = [shown.get(name, name) for name in v.attempt_failed]
    lines = [first_line(v, now, localtime=localtime)]
    lines.extend(_say(None, "vd_old_scan") for f in v.hints if f.code == "OLD_SCAN_TASK")
    lines += [f"安全墙还有：{reason(f, now, localtime=localtime, plain=True)}。" for f in v.more]  # i18n: cli
    try:
        lines += _extras(data, now, localtime, plain=True)
    except Exception:   # 那一行已经算出来了，别因为托盘那几行丢掉它
        lines.append("托盘状态读不出。")  # i18n: cli
    return ["[bridge] " + line for line in lines]


def cli_lines(data, now, *, verdict=None, localtime=time.localtime):
    """main.py health 打印的几行：判定、上次扫描、每个仓库、原因和修法、提示、待审、托盘和暂停。"""
    data = Path(data)
    v = verdict or one_shot(data, now)
    lines = [first_line(v, now, localtime=localtime)]
    h = v.source if isinstance(v.source, dict) else None
    if h is not None:
        start, end = h["last_start"], h.get("last_end")
        text = f"扫描：上次开始 {_hm(start['at']['wall'], now, localtime)}"  # i18n: cli
        if end is not None:
            text += (f"，上次结束 {_hm(end['at']['wall'], now, localtime)}，"  # i18n: cli
                     f"结果：{RESULT_TEXT.get(end['result'], end['result'])}")  # i18n: cli
        lines.append(text + ("，正在运行" if v.alive_run else "") + "。")  # i18n: cli
        for name, record in h.get("repos", {}).items():
            status = record["status"]
            seen = record.get("last_seen") or record.get("last_ok")
            facts = {"seen": seen.get("wall") if isinstance(seen, dict) else None}
            text = STATUS_TEXT.get(status, f"状态 {status}")  # i18n: cli
            if status == "error":
                text = f"{CLASS_TEXT.get(record['error']['class'], '其他错误')}，已连续 {record['fail_streak']} 次"  # i18n: cli
            elif status == "partial":
                left = "、".join(dict.fromkeys(CUT_TEXT.get(c, c) for c in record.get("cut") or []))  # i18n: cli
                text = f"做了一部分（{left}留给下一次）"  # i18n: cli
            elif record["fail_streak"] >= 1:   # 被跳过、没轮到、没扫完：之前的拉取失败还没恢复
                text += (f"；之前的拉取失败还没恢复（{CLASS_TEXT.get(record['error']['class'], '其他错误')}，"  # i18n: cli
                         f"已连续 {record['fail_streak']} 次）")  # i18n: cli
            lines.append(f"仓库 {name}：{text}（{_seen(facts, now, localtime)}）。")  # i18n: cli
    for f in v.red:
        lines.append(f"原因：{reason(f, now, localtime=localtime)}。修法：{FIXES.get(f.code, SESSION_FIX)}。")  # i18n: cli
    lines += [f"提示：{hint_text(f, now, localtime=localtime)}。" for f in v.hints if f.code not in APP]  # i18n: cli
    if h is not None and isinstance(h.get("attention"), dict) and v.pending is not None:
        handed = h["attention"].get("handed_off")
        lines.append(f"待审 {v.pending} 封（含告警）" + (f"，其中已转交、还没标为已读 {handed} 封" if _int(handed) and handed  # i18n: cli
                                                     else "") + "。")  # i18n: cli
    try:
        lines += _extras(data, now, localtime)
    except Exception as e:
        lines.append(f"托盘状态读不出（{type(e).__name__}：{_clip(e, 120)}）。")  # i18n: cli
    return lines


def as_json(v, now, lines):
    """main.py health --json 的内容。"""
    def finding(f):
        return {"code": f.code, "level": f.level, "repo": f.repo, "facts": f.facts}
    due_in = v.due - now["awake"] if v.due is not None and _clock_ok(now) else None
    return json.dumps({"ok": v.ok, "state": v.state, "red": [finding(f) for f in v.red],
                       "hints": [finding(f) for f in v.hints], "confirming": v.confirming, "pending": v.pending,
                       "anchor": v.anchor, "due_in": due_in, "attempt_failed": v.attempt_failed, "lines": lines},
                      ensure_ascii=False, indent=2, default=str)
