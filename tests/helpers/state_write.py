"""测试子进程：从工具目录（或它的副本）导入 swall.state，原子写一个 JSON 文件（A3.0：health 坏了 state 照样能写）。

用法：state_write.py <工具目录> <文件>。写完打印 replace=<state 用的替换函数> 并以 0 退出。不导入 tests 包。
"""
import os
import sys
from pathlib import Path


def main(tool, target):
    sys.path.insert(0, str(tool))
    from swall import state
    state.write_json(target, {"written": True})
    used = state._replace_file
    print("replace=" + ("os.replace" if used is os.replace else f"{used.__module__}.{used.__name__}"))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
