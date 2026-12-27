"""本机 AI 后端选择、启动参数与只读分析协议。"""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import tempfile
from typing import NamedTuple

from . import apibackends, locations, settings as prefs
from .executable import ROOT, locate_codex_shim, resolve_executable
from .settings import REMINDER_MODES, _json
from .state import _mutex


LABELS = dict(claude="Claude", codex="Codex", agy="Antigravity")
COMMON_ENV = {
    "SYSTEMROOT", "WINDIR", "PATH", "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA",
    "PIP_CACHE_DIR", "TEMP", "TMP", "TMPDIR", "USERNAME", "USER", "LOGNAME", "COMSPEC", "PATHEXT", "LANG",
}
AUTH_ENV = {
    "claude": {"CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"},
    "codex": {"CODEX_HOME", "OPENAI_API_KEY"},
    "agy": {"GEMINI_API_KEY", "AGY_ADC_AUTH", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_PROJECT"},
}
AGY_SETTINGS = {"toolPermission": "strict", "permissions": {"deny": [
    "read_file(*)", "write_file(*)", "read_url(*)", "execute_url(*)", "command(*)",
    "unsandboxed(*)", "mcp(*)",
]}}


# settings.json is read and written in swall.settings only; these are its old names, kept for their callers.
read_settings = prefs.read
update_settings = prefs.write
update_setting = prefs.write_one
remove_setting = prefs.remove
setdefault_setting = prefs.setdefault
update_group_setting = prefs.update_group


def reminder_setting(settings, group=None):
    """返回生效的提醒模式，以及该群是否跟随全局：群上的单独设置优先于全局（提醒模式只在这里算）。"""
    override = prefs.value(settings, "group_reminder_modes").get(group) if group is not None else None
    if override in REMINDER_MODES:
        return override, False
    return prefs.value(settings, "reminder_mode"), True


def focus_wanted(settings, config):
    """Whether any group is in focus mode (reminder_setting): the tray then scans every few seconds, on Windows (its
    scheduler) and on macOS alike. config: config.json as read; when it cannot be read (not a dict), any group's own
    focus or a global one counts."""
    from .groups import group_key
    try:
        keys = [group_key(repo) for repo in config["repos"]]
    except (KeyError, TypeError, ValueError):
        overrides = prefs.value(settings, "group_reminder_modes").values()
        return "focus" in overrides or reminder_setting(settings)[0] == "focus"
    return any(reminder_setting(settings, key)[0] == "focus" for key in keys)


def is_analysis_id(value):
    return isinstance(value, str) and (value in LABELS or apibackends.is_entry_id(value))


def entry_label(backend, name, lang):
    # Only the original, unchanged migration label is translatable. Display user names verbatim.
    from .i18n import diagnostic
    return diagnostic(name, lang) if apibackends.LABELS.get(backend) == name else name


def label(backend, lang, config=None):
    from .i18n import t
    if backend == "none":
        return t("no_ai", lang)
    if apibackends.is_entry_id(backend):
        row = apibackends.entries(config or {}).get(backend, {})
        name = row.get("label")
        if not isinstance(name, str) or not name.strip() or not name.isprintable():
            name = apibackends.LABELS.get(backend, backend)
        return entry_label(backend, name, lang)
    return LABELS.get(backend, LABELS["claude"])


PAUSED = "警告：settings.json 与配置不一致或尚未确认，已暂停 AI 分析。"  # i18n: cli
LOGIN_UNKNOWN = "登录状态未知"   # a command line that cannot be asked whether it is signed in (Antigravity's)


class Mode(NamedTuple):
    """Whether this device analyses letters with AI, and with which backend (mode)."""
    backend: str            # the backend in use: a CLI or API entry id, or "none" (no analysis)
    paused: bool            # the user has yet to choose, or to choose again: nothing is analysed meanwhile
    skip_confirmed: bool    # the user chose to go without AI (a letter can be handed off without an analysis)
    warning: str | None     # why the analysis is paused although a backend is saved

    @property
    def chosen(self):
        """The choice the pages show as made: the backend or "none"; None while the user has to choose."""
        return None if self.paused else self.backend


def pending(settings):
    """Whether the installer left the choice of the analysis backend to the user (ai_choice_pending): anything but a
    saved false is pending."""
    return settings.get("ai_choice_pending", prefs.default("ai_choice_pending")) is not False


def mode(config, settings):
    """“Use AI or not”, worked out here and nowhere else (T18). settings: settings.json as read (a dict; anything else,
    as an unreadable one, pauses). Only a choice made on this device enables analysis: one the installer left open
    (pending) waits for the user, and one made under another config.json ai_backend than this one is paused: an
    install's default replaced in the setup wizard cannot come back by a later change of config.json. "none" saved
    and confirmed is going without AI; "none" still pending is waiting for the choice, without a warning."""
    if not isinstance(settings, dict) or isinstance(settings, prefs.Unreadable):
        return Mode("none", True, False, PAUSED)
    value = settings.get("ai_backend")
    if value == "none":
        return Mode("none", pending(settings), not pending(settings), None)
    configured = config.get("ai_backend") if isinstance(config, dict) else object()   # nothing to compare with
    if (is_analysis_id(value) and not pending(settings)
            and settings.get("ai_config_backend", value) == configured
            and (configured in (None, "none") or is_analysis_id(configured))):
        return Mode(value, False, False, None)
    return Mode("none", True, False, PAUSED)


def selection(config, data=None, *, settings=None):
    """(the backend in use, a one-line warning or ""): mode, read from data when settings is not given."""
    if settings is None:
        try:
            settings = read_settings(data)
        except (OSError, ValueError):
            settings = None
    chosen = mode(config, settings)
    return chosen.backend, chosen.warning or ""


def confirmed_skip(data):
    """Suspension alone cannot authorize handoff without an analysis (mode)."""
    try:
        return mode({}, read_settings(data)).skip_confirmed
    except (OSError, ValueError):
        return False


def selectable(config, backend, *, status=None):
    """Whether backend can be chosen for analysis on this device, the one gate of the windows and main.py set-backend:
    (True, None), (True, LOGIN_UNKNOWN) for a command line that is there and cannot say whether it is signed in
    (Antigravity), or (False, why). A command line needs to run (a version) and not to be signed out; an API needs
    its key. status: a setupapi.summary already made (its "cli" and "api" rows), else it is asked now."""
    if backend == "none":
        return True, None
    if not is_analysis_id(backend):
        return False, "无效的 AI 后端"
    if apibackends.is_entry_id(backend):
        rows = status["api"] if status else [apibackends.status(config, backend)]
        row = next((r for r in rows if r["id"] == backend), None)
        if row is None:
            return False, "无效的 AI 后端"
        return (True, None) if row["configured"] else (False, row.get("error", row["model"]))
    if status:
        row = next(r for r in status["cli"] if r["id"] == backend)
    else:
        from .setupapi import cli_status
        row = cli_status(config, backend)
    return cli_usable(row)


def cli_usable(row):
    """Whether a command line, as setupapi.cli_status reports it, can analyse: (True, None), (True, LOGIN_UNKNOWN)
    when it runs and cannot say whether it is signed in, or (False, why) when it is missing, does not run or is signed
    out. Choosing it (selectable) and the setup pages' count of ready command lines (cli_status "ready") ask this."""
    if not row["installed"] or not row["version"] or row["logged_in"] is False:
        return False, "请先确认 CLI 登录状态"
    return True, None if row["logged_in"] else LOGIN_UNKNOWN


def save_selection(config, data, backend):
    with _mutex(data / prefs.GUARD):
        # Serialize the final availability check with active-key deletion.
        if apibackends.is_entry_id(backend):
            choice = option(config, backend)
            if not choice["available"]:
                raise ValueError(choice["detail"])
        elif backend != "none":
            command_prefix(config, backend)
        prefs._write_locked(data, {"ai_backend": backend, "ai_choice_pending": False,
                                       "ai_config_backend": config.get("ai_backend")})
    _sync_hooks(config, data)


def _sync_hooks(config, data):
    """After switching the backend each working folder keeps what it has (hooks.sync): the session hook, kept out
    of Git, where it is; none where there is none. Whether it is there is the user's choice in the working folder
    card, not the backend's. A scan or a change of groups holding the lock leaves it to the next switch or install."""
    from .hooks import sync
    from .state import FileLock, LockBusy
    try:
        with FileLock(data / "scan.lock"):
            sync(locations.root_of_data(data), config, as_is=True)
    except (LockBusy, OSError, RuntimeError, ValueError):
        pass


def _npm_prefix(command, repos):
    # Launch the declared JS bin with Node. Never read or execute shim instructions.
    shim = locate_codex_shim(command, repos)
    package = (shim.parent / "node_modules" / "@openai" / "codex").resolve(strict=True)
    manifest = (package / "package.json").resolve(strict=True)
    if not manifest.is_relative_to(package) or any(manifest.is_relative_to(repo) for repo in repos):
        raise ValueError("npm 包路径无效")
    metadata = _json(manifest.read_bytes())
    bins = metadata.get("bin") if isinstance(metadata, dict) else None
    entry = bins.get("codex") if isinstance(bins, dict) else bins
    if not isinstance(entry, str) or Path(entry).is_absolute():
        raise ValueError("npm 包缺少 codex 入口")
    js = (package / entry).resolve(strict=True)
    if (not js.is_relative_to(package) or any(js.is_relative_to(repo) for repo in repos)
            or not js.is_file() or js.suffix.lower() not in (".js", ".mjs", ".cjs")):
        raise ValueError("npm 包入口无效")
    return [resolve_executable("node.exe", repos), str(js)]


def command_prefix(config, backend):
    if not isinstance(backend, str) or backend not in LABELS:
        raise ValueError("无效的 AI 后端")
    command = config.get(backend + "_path", backend)
    from .locations import group_folders
    repos = group_folders(config, ROOT)   # the working folders too, as for Git and gh (toolrun.Tools)
    try:
        if not isinstance(command, str) or not command.strip():
            raise ValueError("可执行路径无效")
        try:
            return [resolve_executable(command, repos)]
        except (FileNotFoundError, PermissionError) as missing:
            if command == backend:   # the bare name: where the tool's own installer puts it (tools.CLI_FALLBACKS)
                from .tools import cli_fallbacks
                for fallback in cli_fallbacks(backend):
                    try:
                        return [resolve_executable(fallback, repos)]
                    except (FileNotFoundError, PermissionError):
                        continue
            if os.name == "nt" and backend == "codex" and Path(command).suffix.lower() in ("", ".cmd"):
                return _npm_prefix(command, repos)
            raise missing
    except (OSError, RuntimeError, ValueError) as error:
        raise ValueError(f"无法启动 {LABELS[backend]}：{error}") from error


def _why_not(row):
    """The few words shown for a listed command line or API that cannot be used (from upstream's 5641bdf). None for an
    API whose settings are wrong in another way: its own error says how."""
    if "configured" in row:
        return "未设置" if row.get("error") in (None, "请先保存 API 密钥", "请先配置 API 模型和地址") else None
    if not row["installed"]:
        return "未安装"
    return "未登录" if row["logged_in"] is False else "无法运行"


def _api_option(row):
    return dict(id=row["id"], label=row["label"], available=row["configured"],
                detail=row.get("error", row["model"]))


def analysis_options(config, data, *, status=None, apps=None):
    """The analysis engines this device has, independently of handoff targets: the command lines detected here (one
    that cannot be used, as one signed out, greyed out with why) and the APIs set up here. One not installed or not set
    up is not listed at all: nothing here suggests installing an AI. The backend in use is listed even when it cannot
    be used (greyed out, with why: _why_not)."""
    backend, _ = selection(config, data)
    if status is None:
        from .setupapi import cli_status
        providers = [apibackends.status(config, name) for name in apibackends.entries(config)]
        clients = [cli_status(config, name) for name in LABELS]
    else:
        providers, clients = status["api"], status["cli"]
    from . import i18n, tools
    lang = i18n.current(data)
    options = []
    for cli in clients:
        available, why = selectable(config, cli["id"], status=dict(cli=clients, api=providers))
        desktop_only = not cli["installed"] and (
            cli["id"] in apps if apps is not None else
            cli["desktop_installed"] if "desktop_installed" in cli else tools.app_installed(cli["id"]))
        if desktop_only:
            why = i18n.t("health_cli_missing", lang, label=cli["label"])
        if cli["installed"] or desktop_only or cli["id"] == backend:
            options.append(dict(id=cli["id"], label=cli["label"], available=available,
                                detail=(why if available or desktop_only else _why_not(cli)) or cli["version"]))
    if apibackends.is_entry_id(backend) and not any(row["id"] == backend for row in providers):
        providers = [*providers, apibackends.status(config, backend)]
    labels = Counter(entry_label(row["id"], row["label"], lang) for row in providers)
    for row in providers:
        if row["configured"] or row["id"] == backend:
            entry = _api_option(row)
            entry["label"] = entry_label(row["id"], row["label"], lang)
            if labels[entry["label"]] > 1 and row.get("model"):
                entry["label"] += " · " + row["model"]
            options.append(entry if row["configured"] else dict(entry, detail=_why_not(row) or entry["detail"]))
    options.append(option(config, "none", lang=lang))
    return dict(backend=backend, providers=providers, options=options)


def option(config, backend, *, lang="zh"):
    if backend == "none":
        from .i18n import t
        return dict(id=backend, label=label(backend, lang), available=True, detail=t("no_ai_confirm", lang))
    if apibackends.is_entry_id(backend):
        return _api_option(apibackends.status(config, backend))
    try:
        detail = " + ".join(command_prefix(config, backend))
        available = True
    except ValueError as error:
        detail = str(error)
        available = False
    return dict(id=backend, label=LABELS[backend], available=available, detail=detail)


def _invocation(backend, task, system, schema, payload, directory, timeout):
    schema_json = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
    if backend == "claude":
        return (["-p", task, "--system-prompt", system, "--tools=", "--strict-mcp-config",
                 "--setting-sources=", "--no-session-persistence", "--max-turns", "2",
                 "--output-format", "json", "--json-schema", schema_json], payload)
    schema_path = directory / "schema.json"
    schema_path.write_text(schema_json, encoding="utf-8")
    prompt = f"{system}\n\n{task}\n\n".encode() + payload
    if backend == "codex":
        return (["exec", "--sandbox", "read-only", "--ephemeral", "--skip-git-repo-check",
                 "--ignore-user-config", "--ignore-rules", "--disable", "apps", "--disable", "plugins",
                 "--disable", "hooks", "--disable", "shell_tool", "--json", "--output-schema",
                 str(schema_path), "-o", str(directory / "out.json")], prompt)
    # agy still discovers global rules/extensions and retains local conversation history.
    settings = directory / "settings.json"
    settings.write_text(json.dumps(AGY_SETTINGS), encoding="utf-8")
    args = ["--input-format", "stream-json", "--output-format", "stream-json",
            "--json-schema", str(schema_path), "--settings", str(settings), "--sandbox",
            "--disable-slash-commands", "--print-timeout", f"{timeout}s", "-p="]
    message = {"event": "user", "message": {"content": prompt.decode("utf-8")}}
    return args, (json.dumps(message) + "\n").encode()


def _claude_result(stdout):
    envelope = _json(stdout)
    if not isinstance(envelope, dict) or envelope.get("is_error") is not False:
        raise ValueError("Claude 返回错误或缺少成功标志")
    return envelope.get("structured_output")


def _events(stdout):
    for line in stdout.splitlines():
        if line.strip():
            event = _json(line)
            if not isinstance(event, dict):
                raise ValueError("分析事件无效")
            yield event


class _ToolCall(ValueError):
    pass


def _codex_result(stdout, directory):
    completed = False
    for event in _events(stdout):
        kind = event.get("type")
        if kind in ("item.started", "item.updated", "item.completed"):
            item = event.get("item")
            if not isinstance(item, dict) or not item.get("type") or item["type"] == "error":
                raise ValueError("Codex 分析事件异常")
            # Accept only passive items. New action types must also discard the output.
            if item["type"] not in ("agent_message", "reasoning"):
                raise _ToolCall("Codex 分析中出现了工具调用，结果已丢弃")
        elif kind == "turn.completed":
            completed = True
        elif kind not in ("thread.started", "turn.started"):
            raise ValueError("Codex 分析事件异常")
    if not completed:
        raise ValueError("Codex 缺少结束事件")
    return _json((directory / "out.json").read_bytes())


def _agy_result(stdout):
    final = None
    for event in _events(stdout):
        kind = event.get("event")
        if kind == "step_update":
            step = event.get("step_update")
            if not isinstance(step, dict) or not isinstance(step.get("step_type"), str):
                raise ValueError("Antigravity 分析事件无效")
            if step["step_type"] == "tool":
                raise _ToolCall("Antigravity 分析中出现了工具调用，结果已丢弃")
        elif kind == "result":
            result = event.get("result")
            if (final is not None or not isinstance(result, dict) or result.get("status") != "SUCCESS"
                    or result.get("error") is not None):
                raise ValueError("Antigravity 返回错误或缺少成功标志")
            final = result
        elif kind != "init":
            raise ValueError("Antigravity 分析事件异常")
        if event.get("error") is not None:
            raise ValueError("Antigravity 返回错误")
    if final is None:
        raise ValueError("Antigravity 缺少结束事件")
    return final.get("structured_output")


def analyze(config, task, system, schema, payload, prefix, temp_root, backend=None, data=None):
    # A scan may have selected a real backend just before the user opted out.
    selected, _ = selection(config, data)
    if backend is None:
        backend = selected
    if selected == "none" or backend != selected:
        from .i18n import current, t
        raise ValueError(t("no_ai", current(data)))
    if apibackends.is_entry_id(backend):
        return apibackends.analyze(config, backend, task, system, schema, payload)
    label = LABELS[backend]
    if prefix is None:
        prefix = command_prefix(config, backend)
    if os.name == "nt" and Path(prefix[0]).suffix.lower() in (".cmd", ".bat"):
        raise ValueError(f"无法启动 {label}：禁止使用批处理包装程序")
    env = {key: os.environ[key] for key in COMMON_ENV | AUTH_ENV[backend] if key in os.environ}
    if backend == "claude":
        env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    if temp_root is None:
        temp_root = (data or locations.data_dir(ROOT)) / "sandboxes"
    try:
        timeout = config["analysis_timeout_sec"]
        Path(temp_root).mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as tmp:
            directory = Path(tmp).resolve()
            cwd = directory / "work"
            cwd.mkdir()
            args, stdin = _invocation(backend, task, system, schema, payload, directory, timeout)
            proc = subprocess.run([*prefix, *args], input=stdin, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, cwd=cwd, env=env, timeout=timeout,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                if backend == "claude":
                    record = _claude_result(proc.stdout)
                elif backend == "codex":
                    record = _codex_result(proc.stdout, directory)
                else:
                    record = _agy_result(proc.stdout)
            except _ToolCall:
                raise
            except (OSError, ValueError) as error:
                if not proc.returncode:
                    raise ValueError(f"{label} 输出无效：{error}") from error
            if proc.returncode:
                raise ValueError(f"{label} 分析进程退出异常（{proc.returncode}）")
            return record
    except subprocess.TimeoutExpired as error:
        raise ValueError(f"{label} 分析超时，进程已终止") from error
    except OSError as error:
        raise ValueError(f"{label} 分析进程或临时文件访问失败：{error}") from error
