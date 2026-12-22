import os
from pathlib import Path
import subprocess
import unittest

from install_snapshot import marker_text
from tests import test_uninstall_windows


@unittest.skipUnless(os.name == "nt", "Windows PowerShell uninstaller")
class UninstallGuardTests(unittest.TestCase):
    setUp = test_uninstall_windows.UninstallTests.setUp
    sandbox_script = test_uninstall_windows.UninstallTests.sandbox_script

    def uninstall(self, mode, *, preview=False, remove=True, farewell=0, cleanup=0,
                  task="own", link_marker=False, expected=0):
        tests = Path(__file__).resolve().parent
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
             "-File", str(tests / "fixtures/uninstall_windows.ps1")],
            env=dict(os.environ, FIXTURE=str(self.root), SCRIPT=str(self.sandbox_script()),
                     MODE=mode, REMOVE=str(int(remove)), PROBE="0", CLEANUP=str(cleanup),
                     PREVIEW=str(int(preview)), FAREWELL=str(farewell), TASK_OWNER=task,
                     LINK_MARKER=str(int(link_marker)), DOTBRIDGE_LANG="zh"), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
        output = result.stdout.decode("utf-8", errors="replace")
        self.assertEqual(result.returncode, expected, output)
        self.assertTrue((self.root / "main.py").exists())
        return output

    def test_failed_farewell_stops_before_task_and_cleanup(self):
        self.python.touch()
        # Asked in a terminal here (deleting needs one), what to do when leaving could not be pushed: no answer
        # that goes on (this harness types the folder's path), so it stops.
        output = self.uninstall("Leave", farewell=2, expected=1)
        self.assertIn("farewell --leave", output)
        self.assertIn("退出群聊没有推送出去", output)
        self.assertIn("已取消，什么都没有删除", output)
        for operation in ("UNREGISTER-STUB", "--unmerge-settings", "PROCESS-STUB", "REMOVE-STUB"):
            self.assertNotIn(operation, output)

    def test_failed_cleanup_stops_removal_after_unregister(self):
        self.python.touch()
        output = self.uninstall("Leave", cleanup=3, expected=1)
        self.assertLess(output.index("farewell --leave"), output.index("UNREGISTER-STUB"))
        self.assertLess(output.index("UNREGISTER-STUB"), output.index("--unmerge-settings"))
        self.assertIn("Claude 设置清理失败", output)
        self.assertNotIn("PROCESS-STUB", output)
        self.assertNotIn("REMOVE-STUB", output)

    def test_remove_requires_matching_marker_or_own_task(self):
        marker = self.root / ".safety-wall-install"
        valid = marker_text(self.root)
        for task, contents, link in (("other", None, False), ("none", None, False),
                                     ("none", valid.splitlines()[0], False),
                                     ("none", valid.replace("GroupchatSafetyWall", "Other"), False),
                                     ("other", marker_text(self.root / "elsewhere"), False),
                                     ("none", valid, True)):
            with self.subTest(task=task, contents=contents, link=link):
                marker.unlink(missing_ok=True)
                if contents is not None:
                    marker.write_text(contents, "utf-8")
                output = self.uninstall("NoNotify", task=task, link_marker=link, expected=1)
                self.assertIn("确认不了这是安全墙的安装目录", output)
                for operation in ("UNREGISTER-STUB", "--unmerge-settings", "PROCESS-STUB", "REMOVE-STUB"):
                    self.assertNotIn(operation, output)

    def test_legacy_task_or_marker_alone_allows_remove(self):
        for task in ("other", "none", "own"):
            with self.subTest(task=task):
                if task == "own":
                    (self.root / ".safety-wall-install").unlink()
                output = self.uninstall("NoNotify", preview=True, task=task)
                self.assertIn("整个目录", output)
                self.assertNotIn("UNREGISTER-STUB", output)
                output = self.uninstall("NoNotify", remove=False, task=task)
                self.assertEqual("UNREGISTER-STUB" in output, task == "own")
