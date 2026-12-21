"""The macOS scripts name the venv's interpreter in one function, dotbridge_python (install_mac.sh, which
uninstall_mac.sh sources): it gives what swall.locations.venv_python gives."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from swall import locations

REPO = Path(__file__).resolve().parents[1]
SPELLED = re.compile(r"venv/bin/python")


def _bash():
    """A bash to source the script with: macOS's; elsewhere one on PATH, never Windows' own (it starts WSL)."""
    if sys.platform == "darwin":
        return "/bin/bash"
    found = shutil.which("bash")
    system = os.environ.get("SystemRoot")
    if found and system and Path(found).resolve().is_relative_to(Path(system).resolve()):
        return None
    return found


class MacScriptTests(unittest.TestCase):
    def test_the_interpreter_is_spelled_in_one_place(self):
        found = {}
        for name in ("install_mac.sh", "uninstall_mac.sh"):
            for line in (REPO / name).read_text(encoding="utf-8").splitlines():
                if SPELLED.search(line):
                    found.setdefault(name, []).append(line.strip())
        self.assertEqual(found, {"install_mac.sh": ["printf '%s\\n' \"$1/venv/bin/python\""]})
        self.assertTrue(SPELLED.search('python_path="$install_dir/venv/bin/python"'))   # positive control

    @unittest.skipUnless(_bash(), "no bash to source install_mac.sh with")
    def test_the_shell_gives_what_venv_python_gives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "Dot Bridge's copy"
            output = subprocess.run(
                [_bash(), "-c", 'source "$1"; dotbridge_python "$2"', "bash", (REPO / "install_mac.sh").as_posix(),
                 root.as_posix()], capture_output=True, timeout=60, check=True, stdin=subprocess.DEVNULL).stdout
        lines = output.decode("utf-8").splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertEqual(Path(lines[0]), locations.venv_python(root, platform="darwin"))


if __name__ == "__main__":
    unittest.main()
