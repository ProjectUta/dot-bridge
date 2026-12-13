"""测试子进程：像 main.entry 那样 begin、卡住、finally 里 finish。

用法：hang_scan.py <data 目录> <自限秒数> [--term <就绪文件>]。
- 默认：真的 faulthandler 自限到点，把调用栈写进 data/logs，进程以非零退出（H22）。
- --term：自限设长，装 SIGTERM 处理（只在 POSIX），进了 try 才写就绪文件，等父进程发 SIGTERM（H26）。
不导入 tests 包，所以用真的自限函数。
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from swall import health  # noqa: E402


def stuck(seconds):
    time.sleep(seconds)  # 卡在这里


def main(data, seconds, ready):
    run = health.begin(data, kill_after=seconds, signals=ready is not None)
    error = None
    try:
        if ready is not None:
            ready.write_text("ready", encoding="utf-8")
        stuck(120)
    except BaseException as e:
        error = e
        raise
    finally:
        health.finish(run, code=None if error else 0, exc=error)
    return 0


if __name__ == "__main__":
    term = sys.argv[3:4] == ["--term"]
    sys.exit(main(Path(sys.argv[1]), float(sys.argv[2]), Path(sys.argv[4]) if term else None))
