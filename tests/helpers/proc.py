"""测试用子进程：输出写进文件（不用 PIPE），超时就连同子孙进程一起结束（TST-7、WIN-7）。"""
import contextlib
import os
import signal
import subprocess
import sys
from pathlib import Path

HELPERS = Path(__file__).resolve().parent
PYTHON = (sys.executable, "-I", "-B")


def _system_dir():
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = (wintypes.LPWSTR, wintypes.UINT)
    kernel.GetSystemDirectoryW.restype = wintypes.UINT
    buffer = ctypes.create_unicode_buffer(32768)
    size = kernel.GetSystemDirectoryW(buffer, len(buffer))
    if not size or size >= len(buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    return Path(buffer.value)


def spawn(argv, out_path, *, env=None, cwd=None):
    """后台启动，stdout 和 stderr 都追加到 out_path。用完交给 wait_bounded 或 kill_tree。"""
    extra = {} if os.name == "nt" else {"start_new_session": True}
    with open(out_path, "ab") as out:
        return subprocess.Popen([str(a) for a in argv], stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, env=env, cwd=cwd, **extra)


def kill_tree(proc):
    """连同子孙进程一起结束：Windows 用系统目录里的 taskkill /T /F，POSIX 用 killpg。"""
    if os.name == "nt":
        if proc.poll() is None:
            subprocess.run([str(_system_dir() / "taskkill.exe"), "/T", "/F", "/PID", str(proc.pid)],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=30)
    else:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(10)


def wait_bounded(proc, timeout):
    """等子进程结束并返回退出码；超时就结束整棵进程树并抛 TimeoutError。"""
    try:
        return proc.wait(timeout)
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        raise TimeoutError(f"子进程 {timeout} 秒没结束，已连同子孙进程结束") from None


def run_bounded(argv, timeout, out_path, **kwargs):
    """运行到结束，输出写进 out_path；超时结束整棵进程树并抛 TimeoutError。"""
    return wait_bounded(spawn(argv, out_path, **kwargs), timeout)
