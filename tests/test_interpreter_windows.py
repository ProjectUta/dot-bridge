"""The Windows scripts name the venv's interpreter in one function, Get-DotBridgePython (swall/tray/text_windows.ps1,
which the installer and the tray's script load, the uninstaller through the latter, and which no test replaces): it
gives what swall.locations.venv_python gives. The Inno Setup script cannot call it; its lines are checked here."""
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import tempfile
import unittest

from swall import locations

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = ("install_windows.ps1", "uninstall_windows.ps1", "swall/tray/startup_windows.ps1",
           "swall/tray/text_windows.ps1", "release/setup/DotBridge.iss")
SPELLED = re.compile(r"venv[\\/]+Scripts[\\/]+")


class WindowsScriptTests(unittest.TestCase):
    def test_the_interpreter_is_spelled_in_one_place(self):
        found = {}
        for name in SCRIPTS:
            for line in (REPO / name).read_text(encoding="utf-8-sig").splitlines():
                if SPELLED.search(line):
                    found.setdefault(name, []).append(line.strip())
        self.assertEqual(sorted(found), ["release/setup/DotBridge.iss", "swall/tray/text_windows.ps1"], found)
        self.assertEqual(found["swall/tray/text_windows.ps1"], ['return (Join-Path $Directory "venv\\Scripts\\$name")'])
        # Inno Setup's Pascal: the tray's and the scan's task run the venv's windowed Python.
        windowed = PureWindowsPath(locations.venv_python(Path("x"), windowed=True, platform="win32").relative_to("x"))
        self.assertEqual(len(found["release/setup/DotBridge.iss"]), 2)
        for line in found["release/setup/DotBridge.iss"]:
            self.assertIn(f"AddBackslash(Dir) + '{windowed}'", line)
        self.assertTrue(SPELLED.search("$python = Join-Path $dir 'venv\\Scripts\\python.exe'"))   # positive control

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_powershell_gives_what_venv_python_gives(self):
        script = ("[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
                  ". $env:DOTBRIDGE_TEST_TEXT; Get-DotBridgePython $env:DOTBRIDGE_TEST_ROOT; "
                  "Get-DotBridgePython $env:DOTBRIDGE_TEST_ROOT -Windowed")
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "Dot Bridge's copy"
            output = subprocess.run(
                [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                env=dict(os.environ, DOTBRIDGE_TEST_TEXT=str(REPO / "swall/tray/text_windows.ps1"),
                         DOTBRIDGE_TEST_ROOT=str(root), DOTBRIDGE_LANG="en"),
                capture_output=True, timeout=60, check=True, stdin=subprocess.DEVNULL).stdout.decode("utf-8")
        self.assertEqual(output.splitlines(), [str(locations.venv_python(root, platform="win32")),
                                               str(locations.venv_python(root, windowed=True, platform="win32"))])


if __name__ == "__main__":
    unittest.main()
