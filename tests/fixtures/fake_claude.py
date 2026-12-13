"""记录真实调用的参数、输入和环境，然后等待分析器超时终止进程。"""

import json
import os
from pathlib import Path
import sys
import time

root = Path(sys.argv[1])
record = {
    "args": sys.argv[2:],
    "stdin": sys.stdin.buffer.read().decode("utf-8"),
    "cwd": os.getcwd(),
    "files": os.listdir(),
    "env_keys": sorted(os.environ),
}
(root / "record.json").write_text(json.dumps(record), encoding="utf-8")
time.sleep(60)
