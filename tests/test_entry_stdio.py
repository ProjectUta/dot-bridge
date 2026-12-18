"""Entry scripts write UTF-8 even where their output cannot encode Chinese.

The installers, the uninstallers and the SessionStart hook run these scripts with -I and often with
redirected output. A pipe on a Windows whose ANSI code page lacks simplified Chinese (cp932, cp950, cp1252,
...), or output under a non-UTF-8 macOS locale such as SJIS, cannot encode the Chinese messages, and -I
ignores PYTHONIOENCODING and PYTHONUTF8. So each entry switches stdout and stderr to UTF-8 first.
Here the child runs without -I, and PYTHONIOENCODING=ascii:strict stands in for such an encoding on any machine.
"""
import ast
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from zipfile import ZipInfo

from install_snapshot import release_entries

ROOT = Path(__file__).resolve().parents[1]
ENTRIES = {"main.py", "install_snapshot.py", "install_venv.py"}
WIDE = "\u5b89\u88c5"   # Not ASCII: arguments and paths that the scripts echo
# Run install_venv.py as __main__ but refuse its first command (closing review windows or building the venv).
STOP_AT_FIRST_COMMAND = (
    "import os, runpy, subprocess, sys\n"
    "def refuse(argv, *args, **kwargs):\n"
    "    raise subprocess.CalledProcessError(9, argv)\n"
    "subprocess.run = subprocess.Popen = os.system = refuse\n"
    "sys.argv = sys.argv[1:]\n"
    "runpy.run_path(sys.argv[0], run_name='__main__')\n"
)


def run_narrow(argv, cwd, **env):
    return subprocess.run([sys.executable, "-B", *argv], cwd=cwd, capture_output=True, timeout=120,
                          env=dict(os.environ, PYTHONIOENCODING="ascii:strict", **env))


def main_block(tree):
    for node in tree.body:
        test = node.test if isinstance(node, ast.If) else None
        if (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id == "__name__"
                and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)
                and isinstance(test.comparators[0], ast.Constant) and test.comparators[0].value == "__main__"):
            return node
    return None


def switches_first(source):
    """True when the first statement under `if __name__ == "__main__":` is a bare utf8_stdio() call."""
    block = main_block(ast.parse(source))
    first = block.body[0] if block else None
    return (isinstance(first, ast.Expr) and isinstance(first.value, ast.Call) and not first.value.args
            and isinstance(first.value.func, ast.Name) and first.value.func.id == "utf8_stdio")


def shipped_scripts(root=ROOT):
    """Shipped scripts that can be run: .py and .pyw files that mention __main__, and any __main__.py.
    The installer's release_entries() picks the shipped files, so tests/, docs/ (its icon generators), data/
    and a local venv/ do not count, and a new top-level directory does."""
    paths = {path.relative_to(root).as_posix(): path for path in root.rglob("*.py*")
             if path.suffix.lower() in (".py", ".pyw") and path.is_file()}
    files, _ = release_entries(SimpleNamespace(infolist=lambda: [ZipInfo(name) for name in paths]), ".")
    sources = {path.as_posix(): paths[path.as_posix()].read_text("utf-8-sig") for path in files}
    return {name: source for name, source in sorted(sources.items())
            if "__main__" in source or name.rpartition("/")[2] == "__main__.py"}


class EntryStdioTests(unittest.TestCase):
    def assert_utf8_stdout(self, proc, code=0):
        errors = proc.stderr.decode("utf-8", "backslashreplace")
        self.assertNotIn("UnicodeEncodeError", errors)
        self.assertEqual(proc.returncode, code, errors)
        text = proc.stdout.decode("utf-8")
        self.assertTrue(any(ord(char) > 127 for char in text), text)   # Chinese, not escapes
        return text

    def test_main_help_is_utf8(self):
        self.assert_utf8_stdout(run_narrow([str(ROOT / "main.py"), "--help"], ROOT))

    def test_install_snapshot_help_is_utf8(self):
        # The installer's help follows DOTBRIDGE_LANG; Chinese is what an ASCII console cannot print.
        self.assert_utf8_stdout(run_narrow([str(ROOT / "install_snapshot.py"), "--help"], ROOT, DOTBRIDGE_LANG="zh"))

    def test_usage_errors_are_utf8(self):
        # Usage errors go to stderr, which escapes Chinese instead of failing when left unswitched.
        for script, argv in (("main.py", [WIDE]), ("install_snapshot.py", ["--backend", WIDE])):
            with self.subTest(script):
                proc = run_narrow([str(ROOT / script), *argv], ROOT)
                errors = proc.stderr.decode("utf-8")
                self.assertEqual(proc.returncode, 2, errors)
                self.assertTrue(any(ord(char) > 127 for char in errors), errors)

    def test_install_venv_announces_closing_review_in_utf8(self):
        # An update rebuilds the existing venv and first says it closes this install's review windows.
        with TemporaryDirectory() as tmp:
            destination = Path(tmp) / WIDE
            (destination / "venv").mkdir(parents=True)
            (destination / "venv/pyvenv.cfg").touch()
            proc = run_narrow(["-c", STOP_AT_FIRST_COMMAND, str(ROOT / "install_venv.py"), str(destination),
                               "--backup", str(destination / "backup")], destination, SAFETY_WALL_CLOSE_REVIEW="1",
                              DOTBRIDGE_LANG="zh")
            text = self.assert_utf8_stdout(proc, code=1)
            self.assertIn("venv", text)
            self.assertIn(str(destination), text)
            errors = proc.stderr.decode("utf-8")
            self.assertIn("CalledProcessError", errors)
            self.assertIn(WIDE, errors)   # The refused command names the destination.
            self.assertTrue((destination / "venv/pyvenv.cfg").is_file())

    def test_every_shipped_entry_switches_stdio_first(self):
        scripts = shipped_scripts()
        self.assertLessEqual(ENTRIES, set(scripts))
        for name, source in scripts.items():
            with self.subTest(name):
                self.assertTrue(switches_first(source),
                                f'{name}: the first statement under if __name__ == "__main__": must be utf8_stdio()')
        # Controls for the checker itself.
        guard = 'if __name__ == "__main__":\n'
        self.assertTrue(switches_first(guard + "    utf8_stdio()\n    main()\n"))
        self.assertFalse(switches_first(guard + "    main()\n    utf8_stdio()\n"))
        self.assertFalse(switches_first(guard + "    sys.stdout.reconfigure()\n"))
        self.assertFalse(switches_first('if "__main__" == __name__:\n    utf8_stdio()\n'))
        self.assertFalse(switches_first("print()\n"))   # A __main__.py without the guard

    def test_shipped_scripts_are_what_the_installer_ships(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("main.py", "hooks/notify.py", "tray.pyw", "swall/__main__.py", "swall/util.py",
                         "tests/test_x.py", "docs/icon/make.py", "data/x.py", "venv/Lib/pip/__main__.py"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("" if name.startswith("swall/") else 'if __name__ == "__main__":\n    pass\n', "utf-8")
            self.assertEqual(set(shipped_scripts(root)),
                             {"main.py", "hooks/notify.py", "tray.pyw", "swall/__main__.py"})


@unittest.skipUnless(os.name == "nt", "Windows PowerShell installer")
class WindowsPythonProbeTests(unittest.TestCase):
    """install_windows.ps1 asks Python for its base interpreter. Python writes in the ANSI code page while the
    installer reads [Console]::OutputEncoding: UTF-8 when its output is redirected, the OEM code page otherwise.
    Where the two differ, a non-ASCII path came back garbled and the Python was rejected."""

    def test_installer_accepts_python_under_a_non_ascii_path(self):
        if not (3, 11) <= sys.version_info[:2] <= (3, 14):
            self.skipTest("the installer's probe accepts Python 3.11 to 3.14")
        # 0: UTF-8, as the installer sets it when redirected. 437: a console's OEM code page that no Windows uses
        # as its ANSI code page. So on any machine at least one of the two differs from the ANSI code page.
        for code_page in (0, 437):
            with self.subTest(code_page=code_page), TemporaryDirectory() as tmp:
                base = Path(tmp).resolve() / "caf\u00e9-\u30c6\u30b9\u30c8" / "python.exe"
                base.parent.mkdir()
                for name in ("python.exe", "pythonw.exe"):
                    (base.parent / name).touch()
                found = Path(tmp) / "found.txt"
                proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                       "-File", str(ROOT / "tests/fixtures/python_probe.ps1"), "-Script",
                                       str(ROOT / "install_windows.ps1"), "-Base", str(base), "-Result", str(found),
                                       "-CodePage", str(code_page)],
                                      env=dict(os.environ, DOTBRIDGE_TEST_PYTHON=sys.executable), cwd=tmp,
                                      stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
                                      # A console of its own: setting the code page there leaves ours alone.
                                      creationflags=subprocess.CREATE_NO_WINDOW)
                self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
                self.assertEqual(found.read_text("utf-8"), str(base))

    def test_installer_rejects_a_probe_answering_with_an_array(self):
        # Two missing paths in one JSON array: Test-Path answers [False, False], which PowerShell counts as true,
        # so the installer used to return the array instead of rejecting the candidate.
        with TemporaryDirectory() as tmp:
            base = Path(tmp).resolve() / "python.exe"
            for name in ("python.exe", "pythonw.exe"):
                (base.parent / name).touch()
            found = Path(tmp) / "found.txt"
            missing = [str(Path(tmp) / "nope" / "a.exe"), str(Path(tmp) / "nope" / "b.exe")]
            proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                   "-File", str(ROOT / "tests/fixtures/python_probe.ps1"), "-Script",
                                   str(ROOT / "install_windows.ps1"), "-Base", str(base), "-Result", str(found)],
                                  env=dict(os.environ, DOTBRIDGE_TEST_PYTHON=sys.executable,
                                           DOTBRIDGE_TEST_PROBE_OUTPUT=json.dumps(missing)),
                                  cwd=tmp, stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(found.exists())


if __name__ == "__main__":
    unittest.main()
