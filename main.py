"""群聊安全墙命令行入口。"""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys

if sys.version_info < (3, 10):
    sys.exit("群聊安全墙需要 Python 3.10 或更高版本")

if sys.flags.isolated:
    # -I omits the script directory. Import the reviewed copy alongside this entry point.
    sys.path.insert(0, str(Path(__file__).resolve().parent))

# 同 swall.locations.ROOT（tests.test_locations 核对）。swall 的模块都在用到的函数里导入：哪个模块坏了，scan 也先记下
# “开始”（swall.health），会话钩子只要 main.py 和 swall/session_inbox.py。
ROOT = Path(__file__).resolve().parent
MAX_ANALYSIS_TIMEOUT = 600   # 更长的分析放不进 14 分钟的自限（swall.health.T_KILL）


def _read_config():
    from swall import locations
    return locations.read_config(locations.config_path(ROOT))


def load_config():
    config = _read_config()
    validate_config(config)
    return config


def validate_config(config):
    from swall import locations
    from swall.groups import normalize
    from swall.changes import DEFAULT_BUDGET
    from swall.updates import source
    source(config)
    if not isinstance(config.get("repos"), list):
        raise ValueError("config.json 的 repos 必须是数组")
    config.setdefault("max_change_analyses_per_scan", DEFAULT_BUDGET)
    for field, minimum in (("analysis_timeout_sec", 1), ("max_letter_bytes", 1),
                           ("max_analyses_per_scan", 0), ("max_change_analyses_per_scan", 0)):
        if type(config.get(field)) is not int or config[field] < minimum:
            raise ValueError(f"config.json 数值无效：{field}")
    if config["analysis_timeout_sec"] > MAX_ANALYSIS_TIMEOUT:
        raise ValueError("config.json 数值无效：analysis_timeout_sec（最大 600；更长的分析放不进 14 分钟的上限）")
    # Wizard-managed executables can be absent. Validate every supplied path.
    for field in ("claude_path", "codex_path", "agy_path", "gh_path", "git_path"):
        if field not in config:
            continue
        if not isinstance(config.get(field), str) or not config[field].strip():
            raise ValueError(f"config.json 缺少可执行路径：{field}")
    project = config.get("antigravity_project", "")
    if not isinstance(project, str) or len(project) > 200 or not project.isprintable():
        raise ValueError("config.json 的 antigravity_project 必须是最多 200 个可打印字符的字符串")
    names = set()
    for repo in config["repos"]:
        if not isinstance(repo, dict):
            raise ValueError("config.json 的仓库条目必须是对象")
        if not all(isinstance(repo.get(k), str) and repo[k] for k in ("path", "me", "branch")):
            raise ValueError("仓库配置不完整")
        normalize(repo)
        key = repo["key"].casefold()
        if key in names:
            raise ValueError("群组键重复")
        names.add(key)
        branch = repo["branch"]
        if (branch.startswith(("-", "/", ".")) or branch.endswith(("/", ".", ".lock"))
                or ".." in branch or "@{" in branch or "//" in branch or branch == "@"
                or re.search(r"[\x00-\x20\x7f~^:?*\[\\]", branch)):
            raise ValueError("分支名无效")
        repo["path"] = str(locations.resolve_config_value(repo["path"], ROOT))


class CommandLine(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        super().__init__(add_help=False, **kwargs)
        self._positionals.title = "参数"
        self._optionals.title = "选项"
        self.add_argument("-h", "--help", action="help", help="显示使用说明")

    def format_help(self):
        return super().format_help().replace("usage: ", "用法：", 1)

    def error(self, message):
        self.print_help(sys.stderr)
        self.exit(2, "命令或参数无效，请按上面的用法输入。\n")


def cli():
    parser = CommandLine(description="本机群聊安全墙")
    sub = parser.add_subparsers(title="命令", required=True, dest="command")
    scan = sub.add_parser("scan", help="scan --manual")
    scan.add_argument("--manual", action="store_true")
    sub.add_parser("setup", help="打开 Dot Bridge 安装引导")
    ui = sub.add_parser("ui", help="打开审核窗口")
    ui.add_argument("--stay", action="store_true", help="兼容旧命令，打开抽屉")
    ui.add_argument("--client", action="store_true", help="兼容旧命令，打开抽屉")
    ui.add_argument("--wait", action="store_true", help="上一个窗口还在关时等它关完再打开（最多 30 秒）")
    tray = sub.add_parser("tray", help="在托盘里启动 Dot Bridge，或设置登录系统时启动")
    switch = tray.add_mutually_exclusive_group()
    switch.add_argument("--autostart", action="store_true", help=argparse.SUPPRESS)
    switch.add_argument("--enable", dest="startup", action="store_const", const="enable")
    switch.add_argument("--disable", dest="startup", action="store_const", const="disable")
    sub.add_parser("open", help="打开 Dot Bridge（没在运行时连同托盘一起启动），已有窗口时将其前置")
    add = sub.add_parser("add-group", help="从 GitHub 加入群组")
    add.add_argument("link", metavar="链接或群组键")
    add.add_argument("--clone-dir", metavar="克隆目录")
    add.add_argument("--workdir", metavar="工作目录")
    add.add_argument("--me", metavar="成员名")
    add.add_argument("--branch", metavar="分支")
    add.add_argument("--group", metavar="子群名", help="加入仓库里这个文件夹名的群（不写时加入仓库的默认群）")
    add.add_argument("--dry-run", action="store_true", help="预检加入操作")
    create = sub.add_parser("create-bridge", help="预览或确认建桥")
    create.add_argument("link", metavar="链接或群组键")
    create.add_argument("--platform", metavar="平台")
    create.add_argument("--agents-line", action="store_true", default=None, help="在 AGENTS.md 追加群聊提示")
    create.add_argument("--public-ok", action="store_true", help="确认推送到公开仓库（知道全世界都能看到）")
    create.add_argument("--clone-dir", metavar="克隆目录")
    create.add_argument("--workdir", metavar="工作目录")
    create.add_argument("--branch", metavar="分支")
    create.add_argument("--name", metavar="群名", help="GROUP.md 里的群名（默认仓库名）")
    create.add_argument("--purpose", choices=("开发", "闲聊", "其他"), help="GROUP.md 里的用途（默认开发）")
    create.add_argument("--project", metavar="项目", help="GROUP.md 里对应的项目（可省略）")
    create.add_argument("--confirm", metavar="预览哈希")
    subgroup = sub.add_parser("create-subgroup", help="预览或确认在已有桥的仓库里新建一个群")
    subgroup.add_argument("link", metavar="链接或群组键")
    subgroup.add_argument("group", metavar="子群名", help="新群的文件夹名：小写字母、数字或连字符")
    subgroup.add_argument("--platform", metavar="平台")
    subgroup.add_argument("--public-ok", action="store_true", help="确认推送到公开仓库（知道全世界都能看到）")
    subgroup.add_argument("--clone-dir", metavar="克隆目录")
    subgroup.add_argument("--workdir", metavar="工作目录")
    subgroup.add_argument("--branch", metavar="分支", help="默认用本机默认群的分支")
    subgroup.add_argument("--name", metavar="群名", help="GROUP.md 里的群名（默认子群名）")
    subgroup.add_argument("--purpose", choices=("开发", "闲聊", "其他"), help="GROUP.md 里的用途（默认开发）")
    subgroup.add_argument("--project", metavar="项目", help="GROUP.md 里对应的项目（可省略）")
    subgroup.add_argument("--confirm", metavar="预览哈希")
    invite = sub.add_parser("invite", help="预览或确认邀请成员")
    invite.add_argument("key", metavar="群组键")
    invite.add_argument("login", metavar="GitHub用户名")
    invite.add_argument("--confirm", metavar="预览哈希")
    send = sub.add_parser("send", allow_abbrev=False, help="预览或确认发信")
    send.add_argument("--group", metavar="KEY")
    send.add_argument("--device")
    send.add_argument("--file", nargs="+", action="extend", default=[], metavar="PATH")
    card = sub.add_parser("handoff", allow_abbrev=False, help="预览或确认 AI 交接卡片")
    for option in ("to", "from-ai", "continues", "repo", "branch", "commit"):
        card.add_argument("--" + option)
    card.add_argument("--path")
    card.add_argument("--repo-mode", choices=("new", "shared", "existing"))
    source = card.add_mutually_exclusive_group(required=True)
    source.add_argument("--stdin", action="store_true")
    source.add_argument("--confirm", metavar="HASH")
    card.add_argument("--json", action="store_true")
    send.add_argument("--reply-to", metavar="FILENAME")
    send.add_argument("--to", metavar="NAME,NAME|all")
    send.add_argument("--type", metavar="TYPE")
    send.add_argument("--subject")
    send.add_argument("--mention", choices=("yes", "no"))
    mode = send.add_mutually_exclusive_group(required=True)
    mode.add_argument("--body-file", metavar="PATH")
    mode.add_argument("--body-stdin", action="store_true")
    mode.add_argument("--confirm", metavar="HASH")
    send.add_argument("--json", action="store_true")
    answer = sub.add_parser("remote-answer", allow_abbrev=False, help="把远程会话的结果发回")
    answer.add_argument("message", metavar="ID")
    answer.add_argument("--file", required=True, metavar="PATH")
    give = sub.add_parser("remote-send", allow_abbrev=False, help="在远程群组里给别处的 AI 会话派活")
    give.add_argument("--group", metavar="NAME")
    give.add_argument("--to", action="append", metavar="NAME[/SESSION]")
    give.add_argument("--file", metavar="PATH")
    give.add_argument("--list", action="store_true")
    status = sub.add_parser("send-status", allow_abbrev=False, help="查询发件箱任务的投递状态")
    status.add_argument("task_id", metavar="ID")
    status.add_argument("--json", action="store_true")
    upgrade = sub.add_parser("upgrade-bridge", help="预览或确认群聊协议升级")
    upgrade.add_argument("key", metavar="群组键")
    upgrade.add_argument("--confirm", metavar="预览哈希")
    upgrade.add_argument("--choose", action="append", default=[], metavar="冲突编号=group|template",
                         help="每处冲突指定一次，group 保留本群，template 用新模板")
    link = sub.add_parser("link-workdir", help="关联本地工作目录")
    link.add_argument("key", metavar="群组键")
    link.add_argument("workdir", metavar="工作目录")
    link.add_argument("--session-hooks", choices=("on", "off"),
                      help="是否在该文件夹的 Claude Code 会话开头报告群聊（写入 .claude/settings.local.json 并排除出 Git）")
    silence = sub.add_parser("mute", help="预览或确认静音本群：信照收，不提醒；别人不再默认发给你、不 @ 你、不等你")
    silence.add_argument("key", metavar="群组键")
    silence.add_argument("--off", action="store_true", help="解除静音")
    silence.add_argument("--platform", help="解除时平台一格写回什么（默认静音前的那一格）")
    silence.add_argument("--confirm", metavar="预览哈希")
    for name, help_text in (("leave-group", "退出群聊"), ("announce", "发送管理员公告")):
        command = sub.add_parser(name, help=help_text)
        command.add_argument("key", metavar="群组键")
        command.add_argument("--confirm", metavar="预览哈希")
        if name == "announce":
            command.add_argument("--file", type=Path, required=True)
    confirm = sub.add_parser("ack", help="确认已检查指定提交的仓库告警")
    confirm.add_argument("--repo", metavar="群组键", required=True)
    confirm.add_argument("--path", action="append", help="窗口显示的告警路径，可重复传入")
    confirm.add_argument("sha", metavar="完整提交SHA")
    check = sub.add_parser("selftest", help="只读检查本机配置与远端快照")
    check.add_argument("--install", action="store_true", help="检查安装环境与已配置群组的已审名单")
    status = sub.add_parser("health", help="显示安全墙状态（扫描是否按时在跑、哪里出了错）")
    status.add_argument("--json", action="store_true", help="以 JSON 输出")
    from swall.i18n import t
    backend = sub.add_parser("set-backend", allow_abbrev=False, help=t("backend_help", "zh"))
    backend.add_argument("id")
    backend.add_argument("--yes", action="store_true")
    for name, key in (("verify-handoff", "verify_help"), ("ff-reviewed", "ff_help")):
        review = sub.add_parser(name, allow_abbrev=False, help=t(key, "zh"))
        review.add_argument("--id", required=True, action="append")
        if name == "ff-reviewed":
            review.add_argument("--yes", action="store_true")
    report = sub.add_parser("session-report", help="输出会话开始报告")
    report.add_argument("--repo", metavar="仓库路径", required=True)
    mention = sub.add_parser("mention", help="为已推送的信件发送 GitHub 提醒")
    mention.add_argument("message", metavar="消息文件路径")
    mention.add_argument("--repo", metavar="群组键")
    bye = sub.add_parser("farewell", help="退出群聊并通知群里（不卸载程序）")
    kind = bye.add_mutually_exclusive_group(required=True)
    kind.add_argument("--leave", action="store_true", help="退出群聊：名单标为已退出、本人未读标已读、通知其余成员")
    # Staying in the groups while telling them is offered nowhere any more: unlisted, until its backend goes.
    kind.add_argument("--stay", action="store_true", help=argparse.SUPPRESS)
    bye.add_argument("--repo", metavar="群组键", help="只处理这个仓库；省略时处理全部已配置仓库")
    bye.add_argument("--note", metavar="附言", help="附在通知信末尾的一段话")
    bye.add_argument("--dry-run", action="store_true", help="只显示将要提交的改动和信件全文")
    bye.add_argument("--keep", metavar="信件文件名", action="append", default=[],
                     help="干跑列出的、这次不勾回执的信（可写多次；多个群时要和 --repo 一起用）")
    return parser


def mention_repo(repos, name, message):
    from swall import locations
    from swall.groups import group_key
    if name is not None:
        selected = next((r for r in repos if group_key(r) == name), None)
        if selected is None:
            raise ValueError("该仓库名称未在 config.json 中配置")
        return selected
    if len(repos) == 1:
        return repos[0]
    # Only the user-supplied path selects among trusted config entries. Never open it.
    source = Path(os.path.abspath(message))
    for location in (source, Path.cwd()):
        matches = locations.groups_holding(repos, location)
        if len(matches) == 1:
            return matches[0]
    raise ValueError("无法确定消息所属仓库，请用 --repo 指定已配置的仓库名")


def _data_folder(store=None):
    """The store's data folder, else this installation's (swall.locations.data_dir)."""
    if store is not None:
        return store.data
    from swall import locations
    return locations.data_dir(ROOT)


def _script_language(store=None):
    """The install and uninstall scripts pass their language (zh, en or ja) in DOTBRIDGE_LANG; run by hand, the
    installation's (i18n.effective: the saved one, else the display language)."""
    from swall import i18n
    lang = os.environ.get("DOTBRIDGE_LANG")
    return lang if lang in i18n.LANGS else i18n.current(_data_folder(store))


def _note(phase, value):
    """告诉 swall.health 这次 scan 在哪个阶段出了错（phase 为 "scan" 时 value 是仓库错误列表）。

    只有 scan 有当前运行时才记；这里出任何错都不影响原来的处理。"""
    try:
        from swall import health
        if phase == "scan":
            health.note_scan_errors(value)
        else:
            health.note_failure(phase, value)
    except Exception:
        pass


# 会话报告接住的异常：模块坏了时导入也可能抛 SystemExit 或 KeyboardInterrupt，钩子照样要以 0 退出。
REPORT_ERRORS = (Exception, SystemExit, KeyboardInterrupt)
# 会话报告整份最多这么多字：Claude Code 超过 10,000 字就只给 AI 一个文件路径和前 2,000 字的预览。
REPORT_MAX = 8000
REPORT_CUT = "[bridge] （会话报告太长，后面省略了 {n} 字；待审的信和告警在审核窗口里看：main.py ui）"


def _describe(error):
    """异常的类型和原文，一行。"""
    try:
        return f"{type(error).__name__}：{' '.join(str(error).split())[:300]}"
    except Exception:
        return type(error).__name__


def _report_error(error):
    """“会话报告出错：”后面的固定类别，不带原文（原文可能带本机路径、由信件标题生成的文件名、别的项目名）。
    main() 自己接住的四类（读 config.json、仓库和 data/ 出错）是“读取配置或仓库失败”；漏出 main() 的是本体自己
    坏了，按种类说，不说成配置或仓库的问题。"""
    if isinstance(error, SystemExit):
        return f"程序退出（退出码 {error.code}）" if type(error.code) is int else "程序退出"
    if isinstance(error, KeyboardInterrupt):
        return "运行被中断"
    if isinstance(error, SyntaxError):
        return "程序语法错误"
    if isinstance(error, ImportError):   # 安装坏了：模块缺了或导入不了
        return "程序导入失败"
    if isinstance(error, (OSError, RuntimeError, ValueError, subprocess.SubprocessError)):   # 同 main() 的 except
        return "读取配置或仓库失败"
    return "程序出错"


def _as_printed(text):
    """text 在 stdout 上打印出来的样子：stdout 编码不了的字符换成反斜杠转义（backslashreplace）。会话报告的预算按它
    算长度。从不抛出：stdout 的编码用不了时原样返回。"""
    try:
        encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
        return text.encode(encoding, "backslashreplace").decode(encoding)
    except Exception:
        return text


def _say(text):
    """打印到 stdout（_as_printed 的样子）并立刻刷出；打印本身出错也不抛（会话报告一律以 0 退出）。"""
    try:
        print(_as_printed(text), flush=True)
    except Exception:
        pass


def _display_name(name):
    # 即使 stdout 只能用 ASCII，一个码位转义后也最多占 10 字。
    return name if len(name) <= 60 else name[:59] + "…"


def _diagnostic(row):
    # health.json 的计数没有位数限制。只缩短长数字，保留完整的诊断类别。
    return re.sub(r"[0-9]{33,}", lambda m: m[0][:16] + "…" + m[0][-8:], row)


def _repo_arg(args):
    """--repo 的值，和 main() 用的那个相同：同一个 cli() 解析（缩写、--repo=、给了几次取最后一个都一样）。参数解析
    不了（main() 不会跑）时 None。不打印任何东西：用法和 --help 留给后面真正解析的那一次。只用标准库，从不抛出。"""
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return getattr(cli().parse_args(args), "repo", None)
    except REPORT_ERRORS:
        return None


def _report_project(path, config):
    """返回这个文件夹的全部登记项（同一个仓库的群，默认群在前）或固定错误文案。首行输出前就能确定范围：只用标准库
    （swall.locations 也是；一个文件夹有几个群时加上 swall.groups）。"""
    try:
        if path is not None:
            from swall import locations
            # 托管克隆和关联工作目录都可以启动会话，同一登记项只算一次。
            repos, why = locations.groups_for_folder(config, path, ROOT)
            if repos is not None:
                return repos, None
            if why == "ambiguous":
                return None, "该仓库路径对应多个登记项目"
    except REPORT_ERRORS:
        pass
    return None, "该仓库路径未在 config.json 中配置"


def _only_remote(path, data):
    """这个文件夹只绑了远程群组（swall.remote_groups）、没关联群聊：它的会话只收消息，开头没有要报告的。"""
    try:
        from swall import hooks
        return path is not None and any(Path(row["workdir"]).resolve() == Path(path).resolve() for row in hooks.remote(data))
    except REPORT_ERRORS:
        return False


def _setup_hint(data, config=None):
    # A broken installation must never suppress the independent health verdict.
    try:
        from swall import i18n, locations, setupapi
        if not setupapi.required_ready(locations.root_of_data(data), config):
            return i18n.t("setup_needed", i18n.current(data))
    except REPORT_ERRORS:
        pass
    return None


def health_command(as_json, data):
    """main.py health [--json]：打印安全墙状态。config.json 坏了也能用。

    退出码：没有红色 0（只有提示、正在确认、本机的钟读不出也是 0），有红色 2（health.json 没有或读不出也是），
    判定本身出错 1。是不是“正常”看 --json 的 ok。"""
    try:
        from swall import health, verdict
        now = health.now()
        result = verdict.one_shot(data, now)
        lines = verdict.cli_lines(data, now, verdict=result)
        from swall import backends, i18n, locations, toolrun
        try:
            # this installation's, as the scan sees it (backends.mode)
            config = toolrun.configuration(locations.root_of_data(data))
        except (OSError, ValueError, RecursionError):
            config = {}
        if backends.selection(config, data)[0] == "none":
            lines.append(i18n.t("no_ai", i18n.current(data)))
        hint = _setup_hint(data)
        if hint:
            lines.append(hint)
        _say(verdict.as_json(result, now, lines) if as_json else "\n".join(lines))
        return 2 if result.red else 0
    except Exception as e:
        if as_json:
            _say(json.dumps({"ok": False, "state": "error", "error": _describe(e)}, ensure_ascii=False))
        else:
            _say(f"安全墙：状态读不出（{_describe(e)}）。")
        return 1


def _unchecked_line(repo, data):
    """安全墙最近一次拉取这个仓库失败，而这台电脑（这个会话的 fetch，或用户自己的 git）已经拉到了安全墙
    还没检查过的提交时，返回要补的那一行；否则 None。

    只读：health.json、state.json 都经 health.read（不拿 Store 的锁，带 FILE_SHARE_DELETE），git 只读本地跟踪分支。
    缺记录、读不出、git 出错时都是 None，从不抛出。"""
    try:
        from swall import health
        from swall.gitio import Git, checked_sha
        from swall.groups import group_key
        name, data = group_key(repo), Path(data)
        record = health.read(data / health.HEALTH)["repos"][name]
        if not (type(record.get("fail_streak")) is int and record["fail_streak"] >= 1):
            return None
        scan = health.read(data / "state.json")["repos"][name]
        last = checked_sha(scan)
        tip = Git(repo["path"]).pin(repo["branch"], optional=True)
        if not (tip and scan.get("last_sha") and tip != last):
            return None
        error = record.get("error") if isinstance(record.get("error"), dict) else {}
        if error.get("class") == "network":
            return ("[bridge] 安全墙拉不到 GitHub，但这个会话拉到了安全墙还没检查过的新提交：两边的网络设置不同（代理？）。"
                    "修好之前，新信没有经过安全墙。")
        label = health.CLASS_TEXT.get(error.get("class"), "其他错误")
        return (f"[bridge] 安全墙最近一次拉取 {_display_name(name)} 失败（{label}，连续 {record['fail_streak']} 次），"
                "但这个会话拉到了安全墙还没检查过的新提交。"
                "修好之前，新信没有经过安全墙。")
    except Exception:
        return None


def _folder_report(config, repos, path, store, gh_runner):
    """一个文件夹挂着几个群、或挂着子群时的会话报告：各群的告警在最前（报告太长时从后面截），然后每个群
    一段（scan.group_report），一个群出错不影响别的群；各群都一样的设备交接步骤只在最后写一次。"""
    from swall import i18n
    from swall.groupadmin import borrowed
    from swall.groups import group_github
    from swall.handoff import card_instructions
    from swall.scan import group_head, group_report
    # 默认群关联的只能是本仓的克隆：它也在这里时就不是别的项目的文件夹。
    elsewhere = bool(repos[0].get("subgroup")) and borrowed(path, group_github(repos[0]))
    parts, banners = [], []
    for repo in repos:
        try:
            parts.append(group_report(config, repo, store, banners, borrowed=elsewhere, gh_runner=gh_runner))
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:   # 同 main() 的 except
            parts.append(f"{group_head(repo)} 会话报告出错：{_report_error(e)}")
            if elsewhere:
                parts.append("[bridge] " + i18n.t("session_borrowed", i18n.current(store.data)))
            if getattr(e, "warning_banner", None):
                banners.append(f"{group_head(repo)} {e.warning_banner}")
    for line in [*("[bridge] " + banner for banner in banners), *parts]:
        _say(line)
    _say("[bridge] " + card_instructions(i18n.current(store.data)))


def session_report_command(args, *, data, config=None, store=None, gh_runner=None):
    """会话开头的报告：先认出 --repo 是哪个项目（一个文件夹可以挂同一个仓库的几个群），只用 swall.health、swall.verdict
    和 data/ 算出并打印安全墙那一行（以及托盘、暂停那几行；只说这个项目和本体），再跑原来的报告，最后补充拉取失败提示。

    所有输出都在 stdout，一律以 0 退出：Claude Code 只在钩子以 0 退出时把 stdout 交给 AI，正是本体坏了的
    时候 AI 最需要看到这些。安全墙那几行一行一行先出去（首行最先：后面的行编码不了、整个进程被杀，它也已经在了）。
    整份不超过 REPORT_MAX 字（按打印出来的样子算，_as_printed）：安全墙那几行最先、拉取失败提示最后，中间放不下的
    整行省略。出错只写固定类别（_report_error），不带原文；判定出错只说状态读不出（原文多半是别的项目的事实）。"""
    from_disk = config is None
    config_error = None
    if from_disk:
        try:
            config = _read_config()
        except REPORT_ERRORS as e:
            config_error = _report_error(e)
    project = _report_project(_repo_arg(args), config)
    if project[0] is None and _only_remote(_repo_arg(args), data):
        return 0
    repos = project[0] or []
    scope = []
    if repos:
        try:
            from swall.groups import group_key, normalize
            for repo in repos:
                if from_disk:
                    normalize(repo)   # 和 validate_config 一样从 github 或旧 name 推导群键
                scope.append(group_key(repo))
        except REPORT_ERRORS as e:
            scope = []
            config_error = _report_error(e)
    try:
        from swall import health, verdict
        lines = verdict.report_lines(data, health.now(), repo=scope, display_repo=[_display_name(k) for k in scope])
        if not (isinstance(lines, list) and lines and isinstance(lines[0], str)
                and lines[0].startswith("[bridge] 安全墙")):
            raise ValueError("状态行无效")
    except REPORT_ERRORS:   # health.py、verdict.py 坏了也要有这一行
        lines = ["[bridge] 安全墙：状态读不出。"]
    first = _diagnostic(lines[0])
    _say(first)
    used = len(_as_printed(first)) + len(os.linesep)
    rest = []
    for row in lines[1:]:
        if not isinstance(row, str):
            continue
        row = _diagnostic(row)
        size = len(_as_printed(row)) + len(os.linesep)
        # fetch 之前先刷出状态；占用过半时，其余状态行等末行长度已知后再统一结算。
        if not rest and used + size <= REPORT_MAX // 2:
            _say(row)
            used += size
        else:
            rest.append(row)
    parsed = False
    try:   # 先单独解析参数：只有 argparse 的退出说成“命令或参数无效”
        help_text = io.StringIO()
        with contextlib.redirect_stdout(help_text):
            cli().parse_args(args)
        parsed = True
    except SystemExit as e:   # 用法已经打到 stderr（--help 是 0，什么都不补）
        if e.code:
            rest.append(f"[bridge] 会话报告出错：命令或参数无效（退出码 {e.code}）")
        else:
            rest.extend(help_text.getvalue().splitlines())
    except REPORT_ERRORS as e:
        rest.append(f"[bridge] 会话报告出错：{_report_error(e)}")
    checked_repos = []
    if parsed and config_error:
        rest.append(f"[bridge] 会话报告出错：{config_error}")
    elif parsed:
        out, failed = io.StringIO(), None
        try:
            with contextlib.redirect_stdout(out):   # 收下来，按行进预算
                if from_disk:
                    validate_config(config)
                checked_repos = repos
                main(args, config=config, store=store, gh_runner=gh_runner, report_project=project)
        except REPORT_ERRORS as e:   # main() 处理不了的（例如 swall/scan.py 坏了，或者导入时就退出）
            failed = f"[bridge] 会话报告出错：{_report_error(e)}"
        rest += out.getvalue().splitlines()
        if failed:
            rest.append(failed)
    last = {}   # 每个群最多一行，几个群说的是同一句时只说一次
    try:
        for repo in checked_repos:
            line = _unchecked_line(repo, data)
            if line:
                last[_diagnostic(line)] = True
    except REPORT_ERRORS:
        pass
    costs = [len(_as_printed(row)) + len(os.linesep) for row in rest]
    room = REPORT_MAX - used - sum(len(_as_printed(line)) + len(os.linesep) for line in last)
    if sum(costs) > room:
        room -= len(_as_printed(REPORT_CUT.format(n=sum(costs)))) + len(os.linesep)
        kept = 0
        while kept < len(rest) and costs[kept] <= room:
            room -= costs[kept]
            kept += 1
        rest = rest[:kept] + [REPORT_CUT.format(n=len("\n".join(rest[kept:])))]
    for row in [*rest, *last]:
        _say(row)
    return 0


def _unasked_scan():
    """这次 scan 不是有人在命令行里要的，而是系统定时或 Dot Bridge 自己起的：Dot Bridge 没在运行时它不做事。

    Dot Bridge 自己起的（desktop.launch）和 macOS 的 LaunchAgent 带着环境变量。Windows 的计划任务带不了：旧版
    安装器逐字核对它的命令行才认得自己的安装。它起的 pythonw 三个标准流都没有；在终端里、经 AI 助手或管道运行的至少有一个。"""
    if os.environ.pop("DOTBRIDGE_UNASKED_SCAN", None) == "1":
        return True
    return sys.platform == "win32" and sys.stdin is None and sys.stdout is None and sys.stderr is None


SESSION_HOOKS = ("session-start", "handoff-inbox", "session-end", "handoff-wake", "handoff-permit")


def _session_hook(args, data):
    """The Claude Code hooks of a working folder that hand letters to a running session (swall.session_inbox): taken
    here, before argparse and config.json (and, run as a script, before the portable layout is prepared), and always
    0, whatever goes wrong (an exit code 2 of the UserPromptSubmit hook would block what the user is sending), but for
    handoff-wake with a handoff for this session: 75, which its hook command turns into the 2 that wakes the session.
    Standard library only."""
    try:
        from swall import session_inbox
        code = session_inbox.run(args, data)
        return code if args[0] == session_inbox.WAKE and code == session_inbox.RUNG else 0
    except BaseException:
        return 0


def entry(argv=None, *, data=None, config=None, store=None, gh_runner=None):
    """命令行入口。scan 在导入其他 swall 模块、读 config 前记录开始，持扫描锁发布结束结果。

    health 判定独立于 config。session-report 先匹配项目，再用 health 和 verdict 生成首行，配置读不出时只报本体。
    会话钩子（SESSION_HOOKS）最先分流，不经 argparse，一律以 0 退出（只有 handoff-wake 要叫醒会话时是 75）。"""
    args = sys.argv[1:] if argv is None else list(argv)
    if data is None:
        data = store.data if store is not None else ROOT / "data"
    if args[:1] and args[0] in SESSION_HOOKS:
        return _session_hook(args, data)
    if args[:1] in (["verify-handoff"], ["ff-reviewed"], ["set-backend"], ["send"], ["handoff"], ["send-status"],
                    ["remote-answer"], ["remote-send"]):
        from swall.state import Store
        return main(args, config=config, store=store or Store(data), gh_runner=gh_runner)
    if args[:1] == ["health"]:
        try:
            options = cli().parse_args(args)
        except SystemExit as e:   # 用法不对（用法已经打到 stderr）：1，不和“有红色”的 2 混在一起；--help 是 0
            return 1 if e.code else 0
        return health_command(options.json, data)
    if args[:1] == ["session-report"]:
        return session_report_command(args, data=data, config=config, store=store, gh_runner=gh_runner)
    if sys.platform == "win32" and args[:1] == ["ui"]:
        cli().parse_args(args)
        args = ["tray"]
    if args[:1] in (["tray"], ["open"]):
        return desktop_command(cli().parse_args(args), data)
    if args[:1] != ["scan"]:
        return main(args, config=config, store=store, gh_runner=gh_runner)
    if any(arg in ("-h", "--h", "--he", "--hel", "--help") for arg in args[1:]):
        try:
            cli().parse_args(args)
        except SystemExit as e:
            return e.code
    unasked = _unasked_scan()
    rid = os.environ.pop("DOTBRIDGE_SCAN_ID", "")   # given by the tray that starts it (Windows: its scheduler)
    rid = rid if re.fullmatch("[a-f0-9]{8}", rid) else None
    if sys.platform == "win32":
        from swall import health, running, desktop
        token = os.environ.pop("DOTBRIDGE_RUN", None)
        manual = args == ["scan", "--manual"]
        if not manual and not running.authorized(data, token):
            if args == ["scan"]:
                health.write(Path(data) / "retired-scan.json", {"at": health.now(), "code": "SCAN_TOKEN_REQUIRED"})
                return 0
            return 1
        if not desktop.setup_complete(Path(data)):
            return 0
        try:
            run = health.begin(data) if manual else health.begin(data, run_id=rid)
        except Exception as error:   # health 本身坏了也照常扫描；Dot Bridge 自己起的这一次在日志里记下
            if not manual:
                _unrecorded_scan(data, rid, error)
            return main(args, config=config, store=store, gh_runner=gh_runner)
        if not manual:
            run.quit = lambda: not running.authorized(data, token)
        return _run_scan(run, health, args, config, store, gh_runner)
    try:
        from swall import health, running
        if unasked and not running.scan_may_run(data):   # Dot Bridge 没在运行：什么都不做，也不留下记录
            return 0
        run = health.begin(data, run_id=rid) if rid else health.begin(data)
        if unasked:
            run.quit = lambda: running.look(data).kind != running.RUNNING
    except Exception:   # health 本身坏了也照常扫描，只是没人记录
        return main(args, config=config, store=store, gh_runner=gh_runner)
    return _run_scan(run, health, args, config, store, gh_runner)


def _unrecorded_scan(data, rid, error):
    """health.json 记不下开始的那次扫描照常扫：在日志里留一行，说明安全墙状态这次没有记录。"""
    try:
        from swall.state import Store
        Store(Path(data)).log_event("扫描未能记下开始", run=rid, error=type(error).__name__)  # i18n: log
    except Exception:
        pass   # 日志也写不进：照样扫描


def _run_scan(run, health, args, config, store, gh_runner):
    code = error = None
    try:
        code = main(args, config=config, store=store, gh_runner=gh_runner)
    except BaseException as e:
        error = e
        raise
    finally:
        health.finish(run, code=code, exc=error, fallback=True)
    return code


def desktop_command(args, data):
    from swall.tray import core
    try:
        if args.command == "open":
            core.open_dotbridge(Path(data))
        elif args.startup:
            core.configure_startup(Path(data), args.startup)
        else:
            if sys.platform == "win32" and not args.autostart:
                os.environ[core.desktop.TRAY_OPEN] = "1"
                try:
                    return core.run(data)
                finally:
                    os.environ.pop(core.desktop.TRAY_OPEN, None)
            return core.run(data)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        _say(f"Dot Bridge：{error}")
        return 1
    return 0


def main(argv=None, *, config=None, store=None, gh_runner=None, report_project=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("verify-handoff", "ff-reviewed"):
        from swall.handoff import review_command
        from swall.state import Store
        # Keep malformed invocations on the same localized, fail-closed
        # output path as invalid IDs. Help is only valid by itself.
        if len(argv) == 2 and argv[1] in ("-h", "--help"):
            from swall import i18n
            lang = i18n.current(_data_folder(store or None))
            _say(i18n.t("ff_help" if argv[0] == "ff-reviewed" else "verify_help", lang))
            _say(f"main.py {argv[0]} --id HANDOFF_ID" + (" [--yes]" if argv[0] == "ff-reviewed" else ""))
            return 0
        try:
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                args = cli().parse_args(argv)
        except SystemExit:
            token, yes = "", False
        else:
            token = args.id[0] if len(args.id) == 1 else ""
            yes = getattr(args, "yes", False)
        return review_command(store or Store(_data_folder()), load_config if config is None else lambda: config,
                              token, fast_forward=argv[0] == "ff-reviewed", yes=yes)
    args = cli().parse_args(argv)
    if args.command == "health":
        return health_command(args.json, _data_folder(store))
    if args.command in ("tray", "open"):
        return desktop_command(args, _data_folder(store))
    phase = "config"
    try:
        from swall import locations
        config_path = locations.config_path(ROOT) if config is None else None
        if config is None:
            config = load_config()
        phase = "run"
        from swall.groups import group_key
        from swall.scan import ack, scan, selftest, session_report
        from swall.state import Store
        store = store if store is not None else Store(_data_folder())
        if args.command in ("send", "handoff", "send-status"):
            from swall import sendcli
            cwd_repo = None
            if args.command == "send" and args.group is None and args.confirm is None and args.device is None:
                here, _ = _report_project(Path.cwd(), config)
                cwd_repo = here[0] if here and len(here) == 1 else None   # 挂着几个群时由 --group 选
            return sendcli.run(args, config, store, config_path, cwd_repo, gh_runner)
        if args.command in ("remote-answer", "remote-send"):
            from swall import i18n, remote_brief, remote_groups
            try:
                _say(remote_brief.command(config, store, args, gh_runner) if args.command == "remote-send" else
                     remote_groups.answer_command(config, store, args.message, args.file, gh_runner))
            except ValueError as error:
                _say(i18n.diagnostic(str(error), i18n.current(store.data)))
                return 1
            return 0
        if args.command == "set-backend":
            from swall import backends, i18n
            lang = i18n.current(store.data)
            if args.id == "none" and not args.yes:
                _say(i18n.t("no_ai_confirm", lang))
                _say(i18n.t("backend_help", lang))
                return 1
            available, why = backends.selectable(config, args.id)   # the windows' gate too
            if not available:
                _say(i18n.diagnostic(why, lang))
                return 1
            try:
                backends.save_selection(config, store.data, args.id)
            except ValueError as error:
                _say(i18n.diagnostic(str(error), lang))
                return 1
            _say(backends.label(args.id, lang, config))
            return 0
        if args.command in ("create-bridge", "create-subgroup", "invite", "announce", "leave-group",
                            "upgrade-bridge", "mute"):
            from swall import bridgeadmin
            path = config_path or locations.config_path(locations.root_of_data(store.data))
            if args.command == "create-bridge":
                result = bridgeadmin.create_bridge(path, store, args.link, clone_dir=args.clone_dir, platform=args.platform,
                                                   agents_line=args.agents_line, workdir=args.workdir,
                                                   branch=args.branch, preview_hash=args.confirm, gh_runner=gh_runner,
                                                   public_ok=args.public_ok, name=args.name, purpose=args.purpose,
                                                   project=args.project)
            elif args.command == "create-subgroup":
                result = bridgeadmin.create_subgroup(path, store, args.link, args.group, clone_dir=args.clone_dir,
                                                     platform=args.platform, workdir=args.workdir, branch=args.branch,
                                                     preview_hash=args.confirm, gh_runner=gh_runner,
                                                     public_ok=args.public_ok, name=args.name,
                                                     purpose=args.purpose, project=args.project)
            elif args.command == "upgrade-bridge":
                from swall.bridgeupgrade import upgrade
                choices = {}
                for value in args.choose:
                    name, _, side = value.partition("=")
                    if not name or name in choices or side not in ("group", "template"):
                        raise ValueError("请为每个冲突编号指定一次 group 或 template")
                    choices[name] = side
                result = upgrade(path, store, args.key, preview_hash=args.confirm, choices=choices, gh_runner=gh_runner)
                if args.confirm is None:
                    print(result["version"], result["notes"], result["overwrite_warning"])
                    report = result["merge"]
                    print(report["summary"])
                    for kind, title in (("keep", "本群自己改过、会保留的"), ("add", "新版本带来的、会加入的"),
                                        ("conflict", "两边都改了同一处、需要你选的")):
                        print(title)
                        for item in report["groups"][kind]:
                            print(item["id"], item["path"], item["line"], item["choice"] or "")
                            print(item["group_diff"], item["template_diff"], sep="")
                    if not result["can_confirm"]:
                        print("请用 --choose 冲突编号=group 或 --choose 冲突编号=template 逐处选择。"
                              if any(not i["choice"] for i in report["groups"]["conflict"])
                              else "合并后没有变动，无需提交。")
                    for name, diff in result["diffs"].items():
                        print(name, diff or "无变化", sep="\n")
            elif args.command == "invite":
                result = bridgeadmin.invite(path, store, args.key, args.login,
                                            preview_hash=args.confirm, gh_runner=gh_runner)
                if result.get("code") == "collaborator":   # another group of a repository they can read
                    print(result["message"])
                    return 0
            elif args.command == "mute":
                # The same refusal as the sidebar's menu (bridgeadmin.can_mute), the card's lines in the script's language.
                result = bridgeadmin.mute(path, store, args.key, not args.off, args.platform,
                                          preview_hash=args.confirm, lang=_script_language(store))
            elif args.command == "announce":
                from swall.announcements import announce
                body = args.file.read_text(encoding="utf-8-sig")
                result = announce(path, store, args.key, body, preview_hash=args.confirm, gh_runner=gh_runner)
            else:
                from swall.groupadmin import leave_group
                result = leave_group(path, store, args.key, preview_hash=args.confirm, gh_runner=gh_runner)
            if args.confirm is None:
                print(result["key"], result.get("branch", ""))
                if args.command == "announce":
                    if result.get("exposure") == "public":   # a comment there: anyone can read the announcement
                        from swall import i18n
                        print(i18n.t("grp_announce_public", _script_language(store)))
                elif "exposure" in result:   # a new bridge: who can read the repository, and the tick of a public one
                    from swall import repoinfo
                    for line in repoinfo.preview_lines(result["exposure"], _script_language(store), cli=True):
                        print(line)
                if args.command == "create-subgroup":   # every member of the repository reads it; older versions
                    for line in bridgeadmin.subgroup_preview_lines(_script_language(store)):
                        print(line)
                if "description" in result:
                    print(result["description"])
                for line in result.get("lines", ()):
                    print(line)
                if result.get("workdir"):
                    print("关联工作目录", result["workdir"])
                for name, content in result.get("files", {}).items():
                    print(f"\n{name}\n{content}")
                if "github_invite_note" in result:
                    print(result["github_invite_note"])
                    print("接受邀请后将发布以下评论", result["github_invite_comment"], sep="\n")
                print("预览哈希", result["preview_hash"])
            else:
                print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.command in ("add-group", "link-workdir"):
            from swall import groupadmin
            path = config_path or locations.config_path(locations.root_of_data(store.data))
            if args.command == "add-group":
                result = groupadmin.add_group(path, store, args.link, clone_dir=args.clone_dir, workdir=args.workdir, me=args.me,
                                              branch=args.branch, dry_run=args.dry_run, gh_runner=gh_runner,
                                              group=args.group)
                if result["status"] == "no_bridge":
                    result["error"] += "。可使用 create-bridge 命令预览建桥"
                from swall import repoinfo
                said = repoinfo.preview_lines(result.get("exposure"), _script_language(store), unknown=False)
                if said:   # a public or enterprise repository, said in words next to the field
                    result["exposure_note"] = " ".join(said)
            else:
                hooks = None if args.session_hooks is None else args.session_hooks == "on"
                result = groupadmin.link_workdir(path, store, args.key, args.workdir, session_hooks=hooks)
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["ok"] else 1
        if args.command == "selftest":
            if args.install:
                from swall.scan import install_selftest
                lines, ok = install_selftest(config, store, _script_language(store))
            else:
                lines, ok = selftest(config, store.data)
            print("\n".join(lines))
            return 0 if ok else 1
        from swall.migration import migrate
        if args.command == "setup":
            from swall.webui import run_setup
            run_setup(config, store, config_path=config_path)
        elif args.command == "ui":
            from swall.webui import run_ui
            run_ui(config, store, stay=args.stay, client=args.client, wait=args.wait, config_path=config_path)
        elif args.command == "scan":
            if args.manual:
                from swall import desktop
                desktop.retry_status(store.data)
            errors = scan(config, store, gh_runner=gh_runner, config_path=config_path)
            _note("scan", errors)
            for error in errors:
                print(error, file=sys.stderr)
            with contextlib.suppress(Exception):   # 扫描已经做完，说不出这一句也不算失败
                from swall import desktop, i18n
                from swall.state import pending_keys
                if desktop.stays_closed(store.data):   # 有人手动运行的：不弹窗，也不启动 Dot Bridge，在这里说结果
                    _say(i18n.t("scan_closed", i18n.current(store.data), n=len(pending_keys(store.read()))))
            return int(bool(errors))
        elif args.command == "session-report":
            repos, error = report_project or _report_project(args.repo, config)
            if error:
                _say(f"[bridge] 会话报告出错：{error}")
                return 0
            try:
                if len(repos) == 1 and not repos[0].get("subgroup"):
                    _say(session_report(config, repos[0], store, gh_runner=gh_runner))
                else:
                    _folder_report(config, repos, args.repo, store, gh_runner)
            finally:
                hint = _setup_hint(store.data, config)
                if hint:
                    _say("[bridge] " + hint)
        elif args.command == "ack":
            if args.repo not in {group_key(r) for r in config["repos"]}:
                raise ValueError("该仓库名称未在 config.json 中配置")
            migrate(store, config["repos"], config_path)
            ack(store, args.repo, args.sha, args.path)
            print(f"[{args.repo}] 已确认 {args.sha} 的仓库告警")
        elif args.command == "mention":
            from swall.send import mention_file
            repo = mention_repo(config["repos"], args.repo, args.message)
            migrate(store, config["repos"], config_path)
            print(mention_file(config, repo, store, args.message, gh_runner=gh_runner))
        elif args.command == "farewell":
            from swall import i18n
            from swall.farewell import farewell
            lang = _script_language(store)
            repos = config["repos"] if args.repo is None else [mention_repo(config["repos"], args.repo, "")]
            if args.keep and len(repos) > 1:
                raise ValueError("--keep 要和 --repo 一起用：文件名按群算")
            if not args.dry_run:
                migrate(store, config["repos"], config_path)
            from swall.groups import write_refusal
            failed = False
            for repo in repos:
                # Every group: one that nothing can be pushed to, however often it is tried, is skipped and said, and so
                # is one whose roster does not list the user: nothing to leave there (the uninstall dialog lists them
                # first: maintenance.skipped_groups). A group named is tried.
                refusal = None if args.repo is not None else write_refusal(repo, store)
                if refusal and refusal[1]:
                    print(i18n.t("grp_bye_skipped", lang, group=group_key(repo),
                                 detail=i18n.diagnostic(refusal[0], lang)))
                    continue
                try:
                    print(farewell(config, repo, store, "leave" if args.leave else "stay",
                                   note=args.note, dry_run=args.dry_run, gh_runner=gh_runner, lang=lang,
                                   keep=args.keep))
                except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
                    if args.repo is None and getattr(e, "ui_code", None) == "not_in_roster":
                        print(i18n.t("grp_bye_not_listed", lang, group=group_key(repo),
                                     detail=i18n.diagnostic(str(e), lang)))
                        continue
                    failed = True
                    # A --keep that matches nothing is said in the dry run too: it is what to correct.
                    said = not args.dry_run or getattr(e, "ui_code", None) == "keep_unmatched"
                    detail = i18n.diagnostic(str(e), lang) if said else i18n.t("grp_bye_dry_failed", lang)
                    print(i18n.t("grp_bye_failed", lang, group=group_key(repo), detail=detail), file=sys.stderr)
            return int(failed)
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
        _note(phase, e)
        if args.command == "session-report":
            # 钩子以非 0 退出时 AI 看不到 stdout：出错也打到 stdout、以 0 退出（含 scan.py 的告警横幅）。
            _say(f"[bridge] 会话报告出错：{_report_error(e)}")
            if getattr(e, "warning_banner", None):
                _say("[bridge] " + e.warning_banner)
            return 0
        # pythonw 没有控制台，scan 已单独记录本地事件。
        if sys.stderr is not None:
            line = f"安全墙：{e}"
            if args.command == "farewell":   # config.json, the key migration or --repo: before any group
                from swall import i18n
                lang = _script_language(store)
                line = i18n.t("grp_bye_error", lang, detail=i18n.diagnostic(str(e), lang))
            print(line, file=sys.stderr)
        return 1


def utf8_stdio():
    # Piped output (SessionStart hook, commands run by an assistant) uses the ANSI code page on
    # Windows. Non-Chinese code pages such as cp932 cannot encode simplified Chinese and crash.
    # -I ignores PYTHONIOENCODING and PYTHONUTF8, so switch here. Consoles are already UTF-8.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


if __name__ == "__main__":
    utf8_stdio()
    if sys.argv[1:2] and sys.argv[1] in SESSION_HOOKS:
        # Claude Code runs these on every prompt in the folder: nothing else first (the portable layout is not needed
        # to read and rename files in the data folder), and never an exit code 2.
        raise SystemExit(_session_hook(sys.argv[1:], ROOT / "data"))
    if sys.platform == "win32" and (ROOT / "runtime/portable.json").is_file():
        from swall import portable
        portable.prepare(ROOT, sys.argv[1:])
    code = entry()
    if sys.platform == "darwin" and sys.argv[1:2] in (["ui"], ["setup"]):
        # pywebview's Cocoa evaluate_js() can leave a non-daemon bridge thread blocked on
        # its semaphore after the AppKit loop exits; ui.lock is already released here.
        if sys.stdout is not None:
            sys.stdout.flush()
        if sys.stderr is not None:
            sys.stderr.flush()
        os._exit(code)
    raise SystemExit(code)
