"""Scan writes only under data, readers write nothing and the installer creates no scan task."""
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from swall import health
from tests.helpers import proc

ROOT = health.ROOT
SANDBOXED = ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR")
FORBIDDEN = ("tempfile", "Path.home(", "expanduser(", "winreg", "APPDATA", "LOCALAPPDATA", "print(")
DATA_FILES = {"data/health.json", "data/.health.guard", "data/logs"}


def forbidden(source):
    return [word for word in FORBIDDEN if word in source]


def tree(top):
    return {p.relative_to(top).as_posix() for p in top.rglob("*")}


class FootprintTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sandbox = self.root / "sandbox"
        self.env = dict(os.environ)
        for name in SANDBOXED:
            (self.sandbox / name.lower()).mkdir(parents=True)
            self.env[name] = str(self.sandbox / name.lower())

    def leftovers(self):
        return sorted(p for p in tree(self.sandbox) if "/" in p)

    def run_child(self, argv, name):
        code = proc.run_bounded([*proc.PYTHON, *argv], 60, self.root / f"{name}.out", env=self.env, cwd=self.root)
        return code, (self.root / f"{name}.out").read_text(encoding="utf-8", errors="replace")

    def test_ft1_scan_writes_only_inside_data(self):
        # 正对照：往 $TEMP 写一个文件的子进程必须被发现。
        code, output = self.run_child([proc.HELPERS / "touch_temp.py"], "control")
        self.assertEqual(code, 0, output)
        found = self.leftovers()
        self.assertEqual(len(found), 1, found)
        self.assertRegex(found[0], r"^(temp|tmp|tmpdir)/footprint-")   # tempfile 先看 TMPDIR
        (self.sandbox / found[0]).unlink()
        self.assertEqual(self.leftovers(), [])

        copy = self.root / "tool"
        shutil.copytree(ROOT / "swall", copy / "swall", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(ROOT / "main.py", copy / "main.py")
        (copy / "config.json").write_text("{", encoding="utf-8")
        (copy / "data").mkdir()
        (copy / "data/setup.json").write_text('{"completed_at":"2026-01-01T00:00:00"}', encoding="utf-8")
        before = tree(copy)
        code, output = self.run_child([copy / "main.py", "scan", "--manual"], "scan")
        self.assertEqual(code, 1, output)
        self.assertEqual(self.leftovers(), [])
        after = tree(copy)
        self.assertLessEqual(before, after)
        added = {p for p in after - before if not re.fullmatch(r"data/logs/scan-hang\.[0-9a-f]{8}\.tmp|data/logs/scan-hang\.log", p)}
        self.assertEqual(added, DATA_FILES)
        self.assertEqual(json.loads((copy / "data" / "health.json").read_text(encoding="utf-8"))["last_end"]["result"],
                         "config")
        # 一次性读者（A3）：main.py health 和 session-report 只读，副本里、副本外都不多任何东西（config.json 坏着也一样）。
        before = tree(copy)
        code, output = self.run_child([copy / "main.py", "health"], "health")
        self.assertEqual(code, 0, output)
        self.assertTrue(output.startswith("安全墙："), output)
        code, output = self.run_child([copy / "main.py", "session-report", "--repo", self.root], "report")
        self.assertEqual(code, 0, output)
        self.assertTrue(output.startswith("[bridge] 安全墙："), output)
        self.assertIn("[bridge] 会话报告出错：", output)
        self.assertEqual(self.leftovers(), [])
        self.assertEqual(tree(copy), before)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         ["control.out", "health.out", "report.out", "sandbox", "scan.out", "tool"])

    def test_ft2_health_source_never_reaches_outside_data(self):
        source = Path(health.__file__).read_text(encoding="utf-8")
        self.assertEqual(forbidden(source), [])
        sample = ("import tempfile\nPath.home()\nos.path.expanduser('~')\nimport winreg\n"
                  "os.environ['LOCALAPPDATA']\nprint('x')\n")
        self.assertEqual(forbidden(sample), list(FORBIDDEN))   # 正对照

    def test_ft3_installer_only_restores_a_previous_task(self):
        text = (ROOT / "install_windows.ps1").read_text(encoding="utf-8-sig")
        self.assertNotIn("<StartBoundary>", text)
        registrations = re.findall(r"(?im)^\s*Register-ScheduledTask\b(.*)$", text)
        self.assertEqual(len(registrations), 1)
        self.assertIn("-Xml $oldXml", registrations[0])
        self.assertIn("$oldXml = Export-ScheduledTask", text)


if __name__ == "__main__":
    unittest.main()
