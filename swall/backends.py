"""本机 AI 后端选择、启动参数与只读分析协议。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from . import apibackends
from .executable import ROOT, locate_codex_shim, resolve_executable
from .state import _mutex, write_json


class _AppLabels(dict):
    # Legacy callers enumerate these as launchable desktop/CLI handoff
    # targets, but also look up labels for any recorded analysis backend.
    def __missing__(self, backend):
        return apibackends.LABELS[backend]

    def get(self, backend, default=None):
        return super().get(backend, apibackends.LABELS.get(backend, default))


LABELS = _AppLabels(claude="Claude", codex="Codex", agy="Antigravity")
ANALYSIS_LABELS = {**LABELS, **apibackends.LABELS}
REMINDER_MODES = ("focus", "normal", "dnd")
MAC_AGY_FALLBACK = Path("/Applications/Gemini.app/Contents/Helpers/agy")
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


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("JSON 对象包含重复字段")
        obj[key] = value
    return obj


def _reject_constant(_value):
    raise ValueError("JSON 含非标准数值")


def _json(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except (ValueError, RecursionError) as error:
        raise ValueError("无效的 UTF-8 JSON") from error


def read_settings(data=None):
    directory = ROOT / "data" if data is None else data
    from .portable import paths
    path = directory / "settings.json"
    settings = paths(path, _json(path.read_bytes()), loading=True)
    if not isinstance(settings, dict):
        raise ValueError("settings.json")
    return settings


def update_setting(data, key, value):
    update_settings(data, {key: value})


def update_settings(data, values):
    with _mutex(data / ".settings.guard"):
        _update_settings_locked(data, values)


def remove_setting(data, key):
    """Drop one key, so that its default applies again. A missing file or key is left as it is."""
    with _mutex(data / ".settings.guard"):
        try:
            settings = read_settings(data)
        except FileNotFoundError:
            return
        if key in settings:
            del settings[key]
            write_json(data / "settings.json", settings)


def setdefault_setting(data, key, value):
    """在同一设置锁中：已有 key 时不动，返回已存的值；没有时写入 value 并返回它。"""
    with _mutex(data / ".settings.guard"):
        try:
            settings = read_settings(data)
        except FileNotFoundError:
            settings = {}
        if key in settings:
            return settings[key]
        _update_settings_locked(data, {key: value})
        return value


def _update_settings_locked(data, values):
    try:
        settings = read_settings(data)
    except FileNotFoundError:
        settings = {}
    if ("ai_backend" in settings and (not isinstance(settings["ai_backend"], str)
            or settings["ai_backend"] not in (*ANALYSIS_LABELS, "none"))):
        raise ValueError("settings.json ai_backend 无效，请备份后修复")
    settings.update(values)
    write_json(data / "settings.json", settings)


def update_group_setting(data, field, group, update):
    """在同一设置锁中读改写；回调返回 None 时删除该群的条目。"""
    with _mutex(data / ".settings.guard"):
        try:
            settings = read_settings(data)
        except FileNotFoundError:
            settings = {}
        groups = settings.setdefault(field, {})
        value = update(groups.get(group))
        if value is None:
            groups.pop(group, None)
        else:
            groups[group] = value
        write_json(data / "settings.json", settings)
        return settings


def reminder_setting(settings, group=None):
    """返回生效的提醒模式，以及该群是否跟随全局。"""
    overrides = settings.get("group_reminder_modes")
    if group is not None and isinstance(overrides, dict) and overrides.get(group) in REMINDER_MODES:
        return overrides[group], False
    mode = settings.get("reminder_mode")
    return mode if mode in REMINDER_MODES else "normal", True


def label(backend, lang):
    if backend in ("none", "api-openai"):
        from .i18n import t
        return t("no_ai" if backend == "none" else "openai_label", lang)
    return LABELS.get(backend, LABELS["claude"])


def selection(config, data=None, *, settings=None):
    """Return the effective id and a one-line diagnostic for an invalid setting."""
    # Only local consent enables analysis. A wizard override is bound to the
    # install default it replaced, so a later config change cannot revive it.
    try:
        if settings is None:
            settings = read_settings(data)
        value = settings.get("ai_backend")
        if value == "none":
            return "none", ""
        if (isinstance(value, str) and value in ANALYSIS_LABELS
                and settings.get("ai_choice_pending", False) is False
                and settings.get("ai_config_backend", value) == config.get("ai_backend")
                and config.get("ai_backend") in (None, "none", *ANALYSIS_LABELS)):
            return value, ""
    except (OSError, ValueError, AttributeError):
        pass
    return "none", "警告：settings.json 与配置不一致或尚未确认，已暂停 AI 分析。"  # i18n: cli


def confirmed_skip(data):
    """Suspension alone cannot authorize handoff without an analysis."""
    try:
        settings = read_settings(data)
        return settings.get("ai_backend") == "none" and settings.get("ai_choice_pending", False) is False
    except (OSError, ValueError):
        return False


def save_selection(config, data, backend):
    with _mutex(data / ".settings.guard"):
        # Serialize the final availability check with active-key deletion.
        if isinstance(backend, str) and backend in apibackends.LABELS:
            choice = option(config, backend)
            if not choice["available"]:
                raise ValueError(choice["detail"])
        elif backend != "none":
            command_prefix(config, backend)
        _update_settings_locked(data, {"ai_backend": backend, "ai_choice_pending": False,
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
            sync(data.parent, config, as_is=True)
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
        except (FileNotFoundError, PermissionError):
            if sys.platform == "darwin" and backend == "agy" and command == "agy":
                return [resolve_executable(MAC_AGY_FALLBACK, repos)]
            if os.name != "nt":
                raise
            if backend == "codex" and Path(command).suffix.lower() in ("", ".cmd"):
                return _npm_prefix(command, repos)
            if backend == "agy" and command == "agy" and os.environ.get("LOCALAPPDATA"):
                fallback = Path(os.environ["LOCALAPPDATA"]) / "agy" / "bin" / "agy.exe"
                return [resolve_executable(fallback, repos)]
            raise
    except (OSError, RuntimeError, ValueError) as error:
        raise ValueError(f"无法启动 {LABELS[backend]}：{error}") from error


def _api_option(row):
    return dict(id=row["id"], label=row["label"], available=row["configured"],
                detail=row.get("error", row["model"]))


def analysis_options(config, data, *, status=None):
    """All selectable analysis engines, independently of handoff targets."""
    backend, _ = selection(config, data)
    if status is None:
        from .setupapi import cli_status
        providers = [apibackends.status(config, name) for name in apibackends.LABELS]
        clients = [cli_status(config, name) for name in LABELS]
    else:
        providers, clients = status["api"], status["cli"]
    options = []
    for cli in clients:
        options.append(dict(id=cli["id"], label=cli["label"], available=cli["ready"],
                            detail=cli["version"] if cli["ready"] else "请先确认 CLI 登录状态"))
    options.extend(_api_option(row) for row in providers)
    from . import i18n
    options.append(option(config, "none", lang=i18n.current(data)))
    return dict(backend=backend, providers=providers,
                options=[row for row in options if row["available"] or row["id"] == backend])


def option(config, backend, *, lang="zh"):
    if backend == "none":
        from .i18n import t
        return dict(id=backend, label=label(backend, lang), available=True, detail=t("no_ai_confirm", lang))
    if backend in apibackends.LABELS:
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
    if backend in apibackends.LABELS:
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
        temp_root = (data or ROOT / "data") / "sandboxes"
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
