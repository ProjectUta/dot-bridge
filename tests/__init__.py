"""本机群聊安全墙的标准库测试。"""
import os
import tempfile
import subprocess

from swall import desktop, health, i18n, toolrun
from swall.tray import core

# With no language saved, everything Dot Bridge says is in the display language of the computer (i18n.effective). The
# suite is written for one that shows Chinese: what this computer shows must not change what a test sees. The tests of
# system_language patch what it reads again; WINDOWS_UI_LANGUAGE is the real reading.
WINDOWS_UI_LANGUAGE = i18n._windows_ui_language
i18n._windows_ui_language = lambda: 0x0804            # Chinese (Simplified)
i18n._mac_preferred_languages = lambda: ["zh-Hans"]

# Device enrollment and UI startup may refresh global AI instructions.
_home = tempfile.TemporaryDirectory()
os.environ.pop("CLAUDE_CONFIG_DIR", None)
os.environ.update(HOME=_home.name, USERPROFILE=_home.name, CODEX_HOME=os.path.join(_home.name, ".codex"))

# Every private Git home a test makes would run the Mac's `security` four times. MAC_KEYCHAINS is the real step
# (tests.test_toolrun).
MAC_KEYCHAINS = toolrun._mac_keychains
toolrun._mac_keychains = lambda home: None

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
