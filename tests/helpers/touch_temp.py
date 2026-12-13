"""测试子进程：往 $TEMP 写一个文件（FT1 的正对照：检查必须能发现它）。"""
import os
import tempfile

handle, _ = tempfile.mkstemp(prefix="footprint-")
os.close(handle)
