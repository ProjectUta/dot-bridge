"""本机群聊安全墙的标准库测试。"""
import subprocess

from swall import desktop, health
from swall.tray import core

# 测试进程里不许真的设 faulthandler 自限或 SIGTERM 处理；忘了注入的测试会抛 ForbiddenInTests（TST-2）。
health.TEST_MODE = True


class _Popen(subprocess.Popen):
    """没替换 desktop.launch 的测试会在这台电脑上真的启动 Dot Bridge（托盘图标、扫描）：不许。"""
    def __init__(self, args, *rest, _root=desktop.ROOT, **options):
        if options.get("cwd") == _root and {"start_new_session", "creationflags"} <= options.keys():
            raise health.ForbiddenInTests("desktop.launch：" + " ".join(args[3:]))
        super().__init__(args, *rest, **options)


subprocess.Popen = _Popen


def _platform():
    """没替换 core._platform 的测试会在任务栏上放一个真的托盘图标：不许。"""
    raise health.ForbiddenInTests("core._platform")


core._platform = _platform
