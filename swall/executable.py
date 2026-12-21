"""从本机配置或 PATH 选择外部程序，始终向 subprocess 传递绝对路径。"""

import os
from pathlib import Path

from .locations import ROOT   # this installation's folder, worked out in swall.locations (also imported from here)


def _resolve(command, repo_paths, extensions, *, literal=False):
    """显式相对路径以工具目录为基准；裸命令只查询 PATH 中的绝对目录。"""
    name = os.fspath(command) if literal else os.path.expandvars(os.path.expanduser(os.fspath(command)))
    if not name or "\0" in name:
        raise FileNotFoundError("外部程序名称为空或无效")
    path = Path(name)
    repos = tuple(Path(repo).resolve() for repo in repo_paths)
    if path.is_absolute():
        candidates = [path]
    elif path.drive or path.root:
        raise FileNotFoundError(f"外部程序路径缺少完整盘符或根目录：{name}")
    elif os.path.dirname(name):
        candidates = [ROOT / path]
    else:
        # Windows 的 CreateProcess / which 会隐式查询父进程当前目录；
        # SessionStart 时那里可能正是共享仓库。
        directories = (Path(entry.strip('"')) for entry in os.get_exec_path())
        candidates = [directory / path for directory in directories if directory.is_absolute()]

    if os.name == "nt":
        suffix = path.suffix.lower()
        if suffix in {".bat", ".cmd"} and suffix not in extensions:
            raise PermissionError("请配置原生可执行文件，不能使用批处理包装程序")
        if suffix not in extensions:
            candidates = [Path(str(p) + ext) for p in candidates for ext in extensions]

    refused = False
    for candidate in candidates:
        try:
            # 连同符号链接或目录联接一起解析，防止 PATH 指向群聊工作树。
            location = candidate.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if any(candidate.is_relative_to(repo) or location.is_relative_to(repo) for repo in repos):
            refused = True
            continue
        if os.name == "nt" and location.suffix.lower() not in extensions:
            refused = True
            continue
        if location.is_file() and os.access(location, os.X_OK):
            return str(location)
    if refused:
        raise PermissionError(f"外部程序位于群聊仓库中或不是受支持的可执行文件：{name}")
    raise FileNotFoundError(f"找不到可执行文件：{name}")


def resolve_executable(command, repo_paths=(), *, literal=False) -> str:
    return _resolve(command, repo_paths, (".exe", ".com"), literal=literal)


def locate_codex_shim(command, repo_paths):
    """Locate npm metadata next to the shim. This file must never be launched."""
    return Path(_resolve(command, repo_paths, (".cmd",)))
