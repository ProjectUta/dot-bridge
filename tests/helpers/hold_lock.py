"""测试子进程：用和 health.guard 一样的锁法持有锁文件的第 0 字节，直到 <就绪文件>.stop 出现或到时。

用法：hold_lock.py <锁文件> <就绪文件> <最多秒数>。拿到锁后才写就绪文件；拿不到就以非零退出。
"""
import os
import sys
import time
from pathlib import Path


def lock(f):
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)


def main(path, ready, seconds):
    stop = ready.with_name(ready.name + ".stop")
    with open(path, "a+b") as f:
        lock(f)
        ready.write_text(str(os.getpid()), encoding="utf-8")
        deadline = time.monotonic() + seconds
        while not stop.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2]), float(sys.argv[3])))
