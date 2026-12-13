import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from swall.analyze import analyze_letter
from swall.executable import resolve_executable
from tests.helpers.backend import confirm_backend


class ExecutableTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "repo"
        self.trusted = self.root / "tools"
        self.filename = "standin.exe" if os.name == "nt" else "standin"
        for folder in (self.repo, self.trusted):
            folder.mkdir()
            path = folder / self.filename
            path.touch()
            path.chmod(0o755)

    def test_no_implicit_cwd_or_relative_path_entries(self):
        original_cwd = Path.cwd()
        self.addCleanup(os.chdir, original_cwd)
        os.chdir(self.repo)
        search = os.pathsep.join(["", ".", "../repo", str(self.repo), str(self.trusted)])
        with patch.dict(os.environ, {"PATH": search}):
            self.assertEqual(resolve_executable("standin", [self.repo]),
                             str((self.trusted / self.filename).resolve()))
        with patch.dict(os.environ, {"PATH": os.pathsep.join([".", "../repo"])}):
            with self.assertRaises(FileNotFoundError):
                resolve_executable("standin")

    def test_absolute_and_tool_relative_locations(self):
        trusted = self.trusted / self.filename
        self.assertEqual(resolve_executable(trusted, [self.repo]), str(trusted.resolve()))
        with patch("swall.executable.ROOT", self.root):
            self.assertEqual(resolve_executable(trusted.relative_to(self.root), [self.repo]), str(trusted.resolve()))
        with self.assertRaises(PermissionError):
            resolve_executable(self.repo / self.filename, [self.repo])

    def test_rejects_directory_and_handles_missing_analyzer(self):
        with self.assertRaises(FileNotFoundError):
            resolve_executable(self.trusted, [self.repo])
        # 原生执行路径也必须在启动进程之前检查位置。
        config = {"claude_path": str(self.repo / self.filename), "repos": [{"path": str(self.repo)}]}
        confirm_backend(config, self.root)
        with patch("swall.backends.subprocess.run") as run:
            value, error = analyze_letter("正文", config, data=self.root)
        run.assert_not_called()
        self.assertIsNone(value)
        self.assertIn("无法启动 Claude", error)

    @unittest.skipUnless(os.name == "nt", "仅 Windows 有批处理包装程序")
    def test_windows_batch_wrappers_are_never_selected(self):
        for suffix in (".bat", ".CMD"):
            with self.subTest(suffix=suffix):
                batch = self.trusted / ("wrapper" + suffix)
                batch.touch()
                with self.assertRaises(PermissionError):
                    resolve_executable(batch)
        with patch.dict(os.environ, {"PATH": str(self.trusted), "PATHEXT": ".CMD;.BAT"}):
            with self.assertRaises(FileNotFoundError):
                resolve_executable("wrapper")
