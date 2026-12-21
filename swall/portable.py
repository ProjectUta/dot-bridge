"""Windows portable layout. Configure only this process and its descendants."""
import json
import os
from pathlib import Path
import tempfile

from .executable import ROOT


def bundled(root):
    return (root / "runtime/portable.json").is_file()


def environment(root):
    cache = root / "cache"
    tmp = str(root / "tmp")
    return dict(TMP=tmp, TEMP=tmp, TMPDIR=tmp, PIP_CACHE_DIR=str(cache / "pip"),
                GH_CONFIG_DIR=str(root / "data/gh"), GH_CACHE_DIR=str(cache / "gh"),
                GH_STATE_DIR=str(root / "data/gh"), XDG_CACHE_HOME=str(cache),
                GIT_CONFIG_GLOBAL=str(root / "data/gitconfig"), GIT_CONFIG_NOSYSTEM="1")


def initialize(root):
    from . import private_dir
    from .state import _mutex, write_json

    for name in ("tmp", "cache", "data", "data/git-home", "data/gh", "cache/gh", "cache/pip"):
        path = root / name
        if not path.exists():
            try:
                private_dir.create(path)
            except FileExistsError:
                pass
        if not path.is_dir() or path.resolve() != path:
            raise ValueError(f"Invalid portable directory: {name}")
    os.environ.update(environment(root))
    tempfile.tempdir = str(root / "tmp")
    # Use each window's own storage_path, never a parent process's override.
    os.environ.pop("WEBVIEW2_USER_DATA_FOLDER", None)
    os.environ.pop("WEBVIEW2_BROWSER_EXECUTABLE_FOLDER", None)
    with _mutex(root / "data/.portable.guard"):
        config = root / "config.json"
        if not config.exists():
            defaults = json.loads((root / "config.example.json").read_bytes())
            defaults.update(repos=[], ai_backend="none")
            settings = root / "data/settings.json"
            if not settings.exists():
                write_json(settings, dict(ai_choice_pending=True))
            write_json(config, defaults)


# Only local path fields are portable. Never rewrite messages, repository-relative
# filenames, URLs or secrets that happen to contain the install path.
_FIELDS = {"path", "workdir", "folder", "workspace", "default_workdir", "device_save_dir",
           "clone_dir", "exclude", "git_path", "gh_path", "claude_path", "codex_path", "agy_path",
           "antigravity_project"}


def local_path(value, root, loading):
    if not isinstance(value, str):
        return value
    if loading:
        if value.startswith("./"):
            relative = Path(value[2:])
            if relative.anchor or ".." in relative.parts:
                raise ValueError("Invalid portable path")
            return str(root / relative)
    else:
        path = Path(value)
        if path.is_relative_to(root) and ".." not in path.parts:
            return "./" + path.relative_to(root).as_posix()
    return value


def paths(file, value, *, loading):
    file = Path(file)
    if not (file == ROOT / "config.json" or file.is_relative_to(ROOT / "data")) or not bundled(ROOT):
        return value

    def convert(obj, field=None):
        if isinstance(obj, dict):
            if field in ("card_workspaces", "created"):
                return {k: local_path(v, ROOT, loading) for k, v in obj.items()}
            return {k: convert(v, k) for k, v in obj.items()}
        if isinstance(obj, list):
            return [convert(v, field) for v in obj]
        return local_path(obj, ROOT, loading) if field in _FIELDS else obj

    if file.name in ("device_rules.json", "global_rules.json") and isinstance(value, dict):
        return {local_path(k, ROOT, loading): convert(v) for k, v in value.items()}
    return convert(value)


def config_at(path):
    return paths(path, json.loads(path.read_text("utf-8-sig")), loading=True)


def first_open(root):
    """Only new installs opt in. Preserve explicit choices and externally removed shortcuts."""
    from .state import _mutex, read_json
    from .tray.core import configure_startup

    data = root / "data"
    with _mutex(data / ".portable.guard"):
        saved = read_json(data / "settings.json", {})
        if "tray_enabled" not in saved:
            configure_startup(data, "enable")
        elif saved["tray_enabled"] and (data / "startup.sha256").is_file():
            from . import startup
            if (startup.special(7) / "Dot Bridge.lnk").is_file():
                startup.change(root, True)


def in_old_environment(root):
    """Whether this process runs on the venv of the install this one was upgraded from (an older version's updater
    starts the new code with it, and its tasks too, until the first start's migration removes them)."""
    import sys
    old = (root / "venv").resolve()
    return any(Path(p).resolve().is_relative_to(old) for p in (sys.executable, sys.prefix))


def prepare(root, args):
    """Gate all window entry points, including direct tray and wizard launches."""
    import ctypes
    import subprocess
    from . import evergreen, ghauth, i18n

    window = args[:1] in (["open"], ["tray"], ["ui"], ["setup"])
    removing = args == ["uninstall"]
    bundled_python = root / "runtime/cpython/pythonw.exe"
    if window and in_old_environment(root) and bundled_python.is_file():
        # The same command, on the bundled Python, so that the first start's migration can delete the
        # venv (it refuses to while running on it) and its summary does not open on a failure.
        subprocess.Popen([str(bundled_python), "-IB", "main.py", *args], cwd=root)
        raise SystemExit(0)
    try:
        initialize(root)
        if removing:
            from .maintenance import uninstall
            raise SystemExit(uninstall(root))
        if window:
            from .migration_portable import first_start
            ghauth.cleanup_login(root)
            first_start(root)
            if args[0] == "open":
                try:
                    first_open(root)
                except (OSError, ValueError, subprocess.SubprocessError):
                    message = i18n.t("portable_start_failed", i18n.system_language())
                    ctypes.windll.user32.MessageBoxW(None, message, "Dot Bridge", 48)
            if not evergreen.ensure(root):
                raise SystemExit(1)
    except Exception as error:
        if not (window or removing):
            raise
        message = i18n.t("remove_manual" if removing else "portable_open_failed", i18n.system_language())
        ctypes.windll.user32.MessageBoxW(None, f"{message}\n{error}", "Dot Bridge", 16)
        raise SystemExit(1) from error
