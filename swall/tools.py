"""Which AI tools this device has (U9): worked out here, nowhere else.

Six tools: the desktop apps of Claude, Codex and Antigravity (kind "app": a program is registered for the app's link
scheme) and their command lines (kind "cli": the command config.json names, else the bare name on PATH, else where the
tool's own installer puts it, CLI_FALLBACKS; never one inside a group's folders, backends.command_prefix). detect
lists all six with what is known of each without asking them anything; cli(probed=True) also asks a command line for
its version and whether it is signed in (None: it cannot be asked, as Antigravity's cannot, or it did not say).
Everything that offers an AI (the analysis backends, the handoff targets, the installer's list) takes it from here,
and offers only what is detected. NAMES is the one list of the supported AIs by product name; the setup wizard shows
all of it, and only while none of the six is detected.

Standard library at import: the installer looks in CLI_FALLBACKS before Dot Bridge's own environment exists.
"""
from collections import namedtuple
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

# folder_param: whether the tool opens in the working folder it is given: "yes", "no" or "unverified".
Tool = namedtuple("Tool", "id kind installed version logged_in folder_param")
URL_SCHEMES = {"claude": "claude", "codex": "codex", "agy": "antigravity"}
IDS = tuple(URL_SCHEMES)   # each has a desktop app and a command line
# Each one's product name, in the order it is listed (tests/test_ai_list.py names what else to change for a new one).
NAMES = {"claude": "Claude Code", "codex": "Codex", "agy": "Antigravity"}
# Whether a desktop app opens in the working folder: Codex documents path=; Claude's folder= is not in its
# documentation; Antigravity's link has no folder at all.
APP_FOLDER = {"claude": "unverified", "codex": "yes", "agy": "no"}
# Antigravity 的 macOS 应用包名两种都见过（CLI 的后备路径在 Gemini.app 里）。
MAC_APPS = {"claude": ("Claude.app",), "codex": ("Codex.app",), "agy": ("Antigravity.app", "Gemini.app")}
# Where a command line's own installer puts it, by system, in the order to try when the bare name is not on PATH (a
# program started from the Dock, the tray or a scheduled task may not have that folder in its PATH): "~/" is the home
# folder, "%NAME%/" an environment variable (left out while it is not set). Codex comes with npm (backends._npm_prefix).
CLI_FALLBACKS = {
    "claude": {"win32": ("~/.local/bin/claude.exe",), "darwin": ("~/.local/bin/claude",),
               "linux": ("~/.local/bin/claude",)},
    "agy": {"win32": ("%LOCALAPPDATA%/agy/bin/agy.exe",),
            "darwin": ("~/.local/bin/agy", "/Applications/Gemini.app/Contents/Helpers/agy"),
            "linux": ("~/.local/bin/agy",)},
}
CACHE_SECONDS = 60   # detect without fresh: what was found this recently (probing every tool on each refresh is slow)
PROBE_SECONDS = 3
_cache = {}          # id(config) → (config, when, tools)


def _system():
    return sys.platform if sys.platform in ("win32", "darwin") else "linux"


def cli_fallbacks(backend):
    """The places backend's own installer puts its command line on this system, absolute, in the order to try."""
    found = []
    for place in CLI_FALLBACKS.get(backend, {}).get(_system(), ()):
        head, _, below = place.partition("/")
        if head == "~":
            root = Path.home()
        elif re.fullmatch(r"%\w+%", head):
            if not os.environ.get(head[1:-1]):
                continue
            root = Path(os.environ[head[1:-1]])
        else:
            found.append(Path(place))
            continue
        found.append(root / below)
    return tuple(found)


def app_installed(backend):
    """桌面应用装没装：看系统里有没有登记打开它的 URL 协议（claude://、codex://、antigravity://）的程序。
    Windows 查注册表；macOS 问 LaunchServices（pyobjc 随 pywebview 装好），导入不了时退而找应用包。"""
    if backend not in URL_SCHEMES:
        return False
    if sys.platform == "win32":
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, "Software\\Classes\\" + URL_SCHEMES[backend]) as key:
                    winreg.QueryValueEx(key, "URL Protocol")
                    return True
            except OSError:
                continue
        return False
    if sys.platform == "darwin":
        try:
            from AppKit import NSWorkspace
            from Foundation import NSURL
        except ImportError:
            folders = (Path("/Applications"), Path.home() / "Applications")
            return any((folder / name).is_dir() for folder in folders for name in MAC_APPS[backend])
        url = NSURL.URLWithString_(URL_SCHEMES[backend] + "://")
        return NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(url) is not None
    return False


def app(backend):
    return Tool(backend, "app", app_installed(backend), None, None, APP_FOLDER[backend])


def version_of(run):
    """What a command line answers to --version (run: probe's), or None."""
    result = run("--version")
    match = re.search(rb"\b\d+\.\d+\.\d+\b", result.stdout or b"")
    return match[0].decode("ascii") if not result.returncode and match else None


def runner(backend, prefix):
    """Runs the command line at prefix with some arguments: nothing of the environment but what it needs."""
    from . import backends, toolrun
    env = {k: os.environ[k] for k in backends.COMMON_ENV | backends.AUTH_ENV[backend] if k in os.environ}
    return lambda *args: subprocess.run([*prefix, *args], cwd=toolrun.ROOT, env=env, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=PROBE_SECONDS,
                                        creationflags=toolrun.NO_WINDOW)


def probe(backend, prefix):
    """(version, signed in) of the command line at prefix (backends.command_prefix): its --version, and for Claude
    and Codex what they say of their sign-in; None for what it does not say (Antigravity has nothing to ask)."""
    run = runner(backend, prefix)
    version = logged_in = None
    try:
        version = version_of(run)
        if backend == "claude":
            status = run("auth", "status", "--json")
            auth = json.loads(status.stdout) if status.returncode == 0 else {}
            if isinstance(auth, dict) and isinstance(auth.get("loggedIn"), bool):
                logged_in = auth["loggedIn"]
        elif backend == "codex":
            status = run("login", "status")
            if status.returncode in (0, 1):
                logged_in = status.returncode == 0
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return version, logged_in


def cli(config, backend, *, probed=False):
    """The command line of backend: installed when its command resolves; probed: with its version and sign-in."""
    from . import backends
    try:
        prefix = backends.command_prefix(config, backend)
    except ValueError:
        return Tool(backend, "cli", False, None, None, "yes")
    version, logged_in = probe(backend, prefix) if probed else (None, None)
    return Tool(backend, "cli", True, version, logged_in, "yes")


def detect(config, *, fresh=False):
    """The six tools, the apps first, in IDS order, not probed (no version or sign-in). Without fresh, what this
    config found within CACHE_SECONDS; fresh looks again (before a handoff, in the settings)."""
    now = time.monotonic()
    for key, (_, when, _) in list(_cache.items()):
        if now - when > CACHE_SECONDS:
            _cache.pop(key, None)   # another thread may have taken it out meanwhile
    kept = _cache.get(id(config))
    if not fresh and kept is not None and kept[0] is config:
        return kept[2]
    tools = [*(app(backend) for backend in IDS), *(cli(config, backend) for backend in IDS)]
    _cache[id(config)] = (config, now, tools)   # the config is kept with it: its id is not reused meanwhile
    return tools
