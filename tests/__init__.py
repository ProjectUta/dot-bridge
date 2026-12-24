"""本机群聊安全墙的标准库测试。"""
import os
import sys
import tempfile
import subprocess

if sys.platform == "darwin":
    # 用例里的 patch.dict(sys.modules) 会把期间新导入的 PyObjC 模块删掉，PyObjC 不能再导入第二次
    # （RuntimeError: Reload of objc._objc）。先在这里导入一次，之后的 patch.dict 就不会动它们。
    try:
        import AppKit  # noqa: F401
    except ImportError:
        pass

import install_snapshot
from swall import desktop, health, i18n, toolrun
from swall.tray import core

# With no language saved, everything Dot Bridge says is in the display language of the computer (i18n.effective). The
# suite is written for one that shows Chinese: what this computer shows must not change what a test sees. The tests of
# system_language patch what it reads again; WINDOWS_UI_LANGUAGE is the real reading.
WINDOWS_UI_LANGUAGE = i18n._windows_ui_language
i18n._windows_ui_language = lambda: 0x0804            # Chinese (Simplified)
i18n._mac_preferred_languages = lambda: ["zh-Hans"]

# Nor must the Claude Code installed here: its version says how the hooks are written (install_snapshot.hook_shell). None
# counts as new. CLAUDE_VERSION is the real question (tests.test_hooks_no_shell).
CLAUDE_VERSION = install_snapshot.claude_version
install_snapshot.claude_version = lambda root: None

# On a Mac the temporary folder is under a link (/var, really /private/var). What is made in it goes by its real path,
# as the folders Dot Bridge records do.
tempfile.tempdir = os.path.realpath(tempfile.gettempdir())

# Device enrollment and UI startup may refresh global AI instructions.
_home = tempfile.TemporaryDirectory()
os.environ.pop("CLAUDE_CONFIG_DIR", None)
os.environ.update(HOME=_home.name, USERPROFILE=_home.name, CODEX_HOME=os.path.join(_home.name, ".codex"))
if os.name == "nt":
    # Without it Windows has no LocalApplicationData for this home, and a PowerShell that runs long enough writes its
    # module cache to Microsoft/ in the folder the tests run in.
    os.makedirs(os.path.join(_home.name, "AppData", "Local"))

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
