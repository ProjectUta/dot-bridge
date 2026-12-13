"""测试子进程：连续做 N 次真的 health.begin/finish（H11：两个进程并发写同一个 health.json）。

用法：beat.py <data 目录> <次数> <就绪文件>。首轮在 begin 后和 finish 后等待父进程放行。
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from swall import health  # noqa: E402


def wait_for(path):
    deadline = time.monotonic() + 60
    while not path.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError(path)
        time.sleep(0.02)


def main(data, count, ready):
    for index in range(count):
        run = health.begin(data, signals=False)
        if index == 0:
            tmp = ready.with_suffix(".tmp")
            tmp.write_text(run.id, encoding="ascii")
            tmp.replace(ready)
            wait_for(ready.with_suffix(".go"))
        health.finish(run, code=0)
        if index == 0:
            ready.with_suffix(".done").touch()
            wait_for(ready.with_suffix(".continue"))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])))
