"""判定的场景：每个场景在 clock() 这一刻的 data/ 文件（test_verdict；手测托盘时也可以写进一个开发用的 data 目录）。

build(name, clock) 返回 {"health", "tray", "settings", "anchor"}：
- health、tray、settings 是要写的内容：dict 写成 JSON，str 原样写（读不出的文件），None 表示没有这个文件；
- anchor 是判定用的锚点（醒着秒数；0 = 开机，和一次性读者一样）。
open 条目的进程活不活看 pid（alive()）：LIVE 活着，UNKNOWN 查不了，其他都不在了。

每个红色场景都有一个“刚好不红”的孪生场景（名字加 -just-false）：只差一秒或一次（V18）。
"""
import copy
import json

from swall import health

LIVE, DEAD, UNKNOWN = 4242, 4343, 4545
CREATED = 133800000000000000
REPO = "cloud-atlas"
JUST = "-just-false"

# 每个红色代码的一对场景（V18；TRAY_SELF 的一对在托盘的测试里）。
PAIRS = {
    "NO_FILE": "missing", "STOPPED": "stopped", "HUNG": "hung", "FAILING": "failing-config",
    "INTERRUPTED": "interrupted", "BEHIND": "behind", "REPO_FAIL": "repo-auth", "UI_BROKEN": "ui-error",
    "NO_SUCCESS": "no-success-other",
}
# 红色场景 → 它的代码（都有孪生场景）。
RED = {
    "missing": "NO_FILE", "unreadable": "NO_FILE", "schema2": "NO_FILE", "incomplete": "NO_FILE",
    "stopped": "STOPPED", "paused-stopped": "STOPPED", "hung": "HUNG",
    "failing-config": "FAILING", "failing-crash": "FAILING", "interrupted": "INTERRUPTED", "behind": "BEHIND",
    "repo-auth": "REPO_FAIL", "repo-roster": "REPO_FAIL", "repo-disk": "REPO_FAIL",
    "no-success-other": "NO_SUCCESS", "no-success-busy": "NO_SUCCESS", "no-success-skipped": "NO_SUCCESS",
    "ui-error": "UI_BROKEN", "ui-crashed": "UI_BROKEN",
}
# 不红的场景 → 期望的提示（confirming 表示“正在确认”）。
CALM = {
    "ok": (), "running": (), "pending": (), "paused": (), "offline": ("OFFLINE",),
    "attempt-failed": ("ATTEMPT_FAILED",), "skipped-failing": ("ATTEMPT_FAILED", "AI_WAITING"),
    "partial-backlog": ("AI_WAITING",), "first-run": ("confirming",),
}


def alive(entry):
    pid = entry.get("pid") if isinstance(entry, dict) else None
    if pid == LIVE:
        return True
    if pid == UNKNOWN:
        return None
    return False


def ago(now, seconds):
    """now 之前 seconds 个醒着秒的时间戳（中间没睡过）。"""
    return {"wall": now["wall"] - seconds, "awake": now["awake"] - seconds, "cont": now["cont"] - seconds}


def healthy(now, *, start=10, end=5, running=False):
    """健康的 health.json：start 秒前开始的运行 end 秒前以 ok 结束。running 时它还在跑（end > start，是上一次运行的结束）。"""
    started = ago(now, start)
    previous = "0000000a" if running else "0000000b"
    body = {
        "schema": 1, "code": None,
        "last_start": {"run": "0000000b", "pid": LIVE if running else DEAD, "created": CREATED, "at": started},
        "open": {},
        "last_end": {"run": previous, "started": ago(now, end + 50) if running else started, "at": ago(now, end),
                     "result": "ok", "error": None},
        "streak": {"failed": 0, "interrupted": 0},
        "repos": {REPO: {"status": "ok", "run": previous, "last_try": ago(now, end + 3), "last_ok": ago(now, end),
                         "last_seen": ago(now, end), "fail_streak": 0, "behind_streak": 0}},
        "attention": {"letters": 0, "warnings": 0, "handed_off": 0, "run": previous},
        "notes": {"analysis_errors": 0, "analysis_error_text": None, "analysis_waiting": 0, "explain_errors": 0,
                  "mention_failures": 0, "budget_cut": False, "hook_errors": []},
    }
    if running:
        body["open"]["0000000b"] = {"pid": LIVE, "created": CREATED, "at": started}
    return body


def _repo_error(body, now, cls, *, count, seen, text="拉取失败", behind=0):
    """仓库最近一次拉取失败：类别 cls，连续 count 次；seen 秒前最后一次拉到（None 表示从没拉到过）。"""
    record = body["repos"][REPO]
    record.update(status="error", fail_streak=count, behind_streak=behind,
                  error={"class": cls, "text": text, "at": ago(now, 5)})
    for key in ("last_ok", "last_seen"):
        if seen is None:
            record.pop(key, None)
        else:
            record[key] = ago(now, seen)
    body["last_end"]["result"] = "repo_errors"
    body["last_end"]["error"] = {"type": None, "text": f"{REPO}：{text}", "where": None}


def _stale_repo(body, now, seen):
    record = body["repos"][REPO]
    record["last_seen"] = record["last_ok"] = ago(now, seen)
    record["last_try"] = ago(now, seen + 3)


NETWORK_TEXT = "Git 操作失败（fetch）：fatal: unable to access '…': Could not resolve host: github.com"


def _build(base, sc, now, just):
    """把场景 base 写进 sc；just 时是刚好不红的孪生场景。"""
    one = 1 if just else 0
    if base in ("ok", "paused"):
        sc["health"] = healthy(now)
    elif base == "running":
        sc["health"] = healthy(now, start=20, end=40, running=True)
    elif base == "pending":
        sc["health"] = healthy(now)
        sc["health"]["attention"].update(letters=2, warnings=1)
    elif base == "first-run":
        body = healthy(now, start=20, end=40, running=True)
        del body["last_end"], body["repos"]
        sc["health"] = body
    elif base in ("missing", "unreadable", "schema2", "incomplete"):
        sc["health"] = {"missing": None, "unreadable": '{"schema": 1, "last_st',
                        "schema2": dict(healthy(now), schema=2)}.get(base)
        if base == "incomplete":
            body = healthy(now)
            del body["last_start"]["pid"]
            sc["health"] = body
        if just:
            sc["anchor"] = now["awake"] - (health.T_STALE - 1)   # 锚点之后还不到 T_STALE：正在确认
    elif base in ("stopped", "paused-stopped"):   # 多久没有运行从最后一次开始或结束（较晚的）算起
        sc["health"] = healthy(now, start=health.T_STALE + 5 - one, end=health.T_STALE - one)
    elif base == "hung":
        sc["health"] = healthy(now, start=health.T_HANG - one, end=health.T_HANG + 30, running=True)
    elif base in ("failing-config", "failing-crash"):
        body = healthy(now, start=10, end=5)
        _stale_repo(body, now, 70)   # 没走到仓库循环：仓库记录是上一次的
        body["streak"]["failed"] = health.K_RUN - one
        if base == "failing-config":
            body["last_end"].update(result="config", error={"type": None, "text": "config.json 数值无效：max_letter_bytes",
                                                            "where": None})
        else:
            body["last_end"].update(result="crash", error={"type": "KeyError", "text": "'repo'",
                                                           "where": "swall/state.py:190"})
        sc["health"] = body
    elif base == "interrupted":
        body = healthy(now, start=10, end=1700, running=True)
        body["streak"]["interrupted"] = health.K_RUN - one
        body["last_interrupted"] = {"run": "00000009", "started": ago(now, 850), "why": "unexplained",
                                    "where": "swall/backends.py:258"}
        sc["health"] = body
    elif base == "behind":
        body = healthy(now)
        _repo_error(body, now, "network", count=2, seen=180, text=NETWORK_TEXT, behind=health.K_BEHIND - one)
        sc["health"] = body
    elif base in ("repo-auth", "repo-roster", "repo-disk"):
        body = healthy(now)
        cls = base.split("-")[1]
        text = {"auth": "Git 操作失败（fetch）：fatal: Authentication failed for 'https://github.com/o/r.git/'",
                "roster": "配置中的本机用户不在成员名单", "disk": "[Errno 28] No space left on device"}[cls]
        _repo_error(body, now, cls, count=health.K_REPO - one, seen=200, text=text)
        sc["health"] = body
    elif base == "no-success-other":
        body = healthy(now)
        _repo_error(body, now, "other", count=30, seen=health.T_OK - one,
                    text="Git 操作失败（fetch）：fatal: the remote end hung up unexpectedly")
        sc["health"] = body
    elif base == "no-success-busy":
        body = healthy(now)
        _stale_repo(body, now, health.T_OK - one)
        body["last_end"]["result"] = "busy"
        sc["health"] = body
    elif base == "no-success-skipped":
        body = healthy(now)
        _stale_repo(body, now, health.T_OK - one)
        body["repos"][REPO]["status"] = "skipped"
        body["notes"]["budget_cut"] = True
        sc["health"] = body
    elif base in ("ui-error", "ui-crashed"):
        body = healthy(now)
        body["attention"]["letters"] = 0 if just else 2
        result = base.split("-")[1]
        body["ui"] = {"result": result, "at": ago(now, 30),
                      "error": "需要 Microsoft Edge WebView2 运行时" if result == "error" else None}
        sc["health"] = body
    elif base == "offline":
        body = healthy(now)
        _repo_error(body, now, "network", count=40, seen=2400, text=NETWORK_TEXT)
        sc["health"] = body
    elif base == "attempt-failed":
        body = healthy(now)
        _repo_error(body, now, "other", count=1, seen=60, text="Git 操作失败（fetch）：fatal: early EOF")
        sc["health"] = body
    elif base == "skipped-failing":   # 上一次拉取失败了，这一次被时间预算跳过：失败还没恢复
        body = healthy(now)
        _repo_error(body, now, "other", count=2, seen=300, text="Git 操作失败（fetch）：fatal: early EOF")
        body["repos"][REPO]["status"] = "skipped"
        body["last_end"].update(result="ok", error=None)
        body["notes"]["budget_cut"] = True
        sc["health"] = body
    elif base == "partial-backlog":
        body = healthy(now)
        record = body["repos"][REPO]
        record.update(status="partial", cut=["analysis_count"], last_ok=ago(now, 2400))
        body["notes"]["analysis_waiting"] = 3
        body["attention"]["letters"] = 5
        sc["health"] = body
    else:
        raise KeyError(base)
    if base in ("paused", "paused-stopped"):
        sc["tray"] = {"schema": 1, "pause_until_wall": now["wall"] + 3600}


NAMES = sorted([*RED, *(name + JUST for name in RED), *CALM])


def build(name, clock):
    now = clock()
    just = name.endswith(JUST)
    base = name[:-len(JUST)] if just else name
    if just and base not in RED:
        raise KeyError(name)
    sc = {"health": None, "tray": None, "settings": None, "anchor": 0.0}
    _build(base, sc, now, just)
    return copy.deepcopy(sc)


def health_value(scenario):
    """health.read 读这个场景的 health.json 会得到什么。"""
    value = scenario["health"]
    if value is None:
        return None
    if isinstance(value, str):
        return health.UNREADABLE
    return json.loads(json.dumps(value))


def write(data, scenario):
    """把场景写进 data 目录（没有的文件删掉）。"""
    data.mkdir(parents=True, exist_ok=True)
    for key, name in (("health", health.HEALTH), ("tray", "tray.json"), ("settings", "settings.json")):
        value, path = scenario[key], data / name
        if value is None:
            path.unlink(missing_ok=True)
        elif isinstance(value, str):
            path.write_text(value, encoding="utf-8")
        elif not health.write(path, value):
            raise OSError(f"写不进 {path}")
