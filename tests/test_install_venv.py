import contextlib
import io
from pathlib import Path
import json
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import install_venv


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.release = self.root / "release"
        self.release.mkdir()
        self.runtime = self.release / "requirements-ui.txt"
        self.build = self.release / "requirements-ui-build.txt"
        for path in self.runtime, self.build:
            path.write_text("lock A\n", "ascii")
        self.env = self.root / "venv"
        self.python = self.env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        # The interpreter the simulated venv reports underneath it.
        self.base = install_venv.interpreter_identity()

    def simulate(self, argv, *, check, **kwargs):
        self.assertTrue(check)
        if "venv" in argv:
            self.python.parent.mkdir(parents=True)
            self.python.touch()
            (self.env / "pyvenv.cfg").touch()
        if argv[-1] == install_venv.IDENTITY:
            self.assertEqual(kwargs, {"capture_output": True})
            return subprocess.CompletedProcess(argv, 0, json.dumps(self.base).encode("ascii") + b"\n", b"")
        self.assertEqual(kwargs, {})

    def test_requires_hashes_in_venv_and_skips_unchanged_locks(self):
        with patch.object(install_venv.subprocess, "run", side_effect=self.simulate) as run:
            install_venv.prepare(self.root, self.release, self.root / "backup-a")
            self.assertEqual(run.call_count, 4)
            for call, path in zip(run.call_args_list[1:3], (self.build, self.runtime)):
                argv = call.args[0]
                self.assertEqual(argv[:4], [str(self.python), "-I", "-m", "pip"])
                for flag in ("--require-hashes", "--no-deps"):
                    self.assertIn(flag, argv)
                self.assertEqual(argv[-2:], ["-r", str(path)])
            self.assertIn("--no-build-isolation", run.call_args_list[2].args[0])
            self.assertEqual(run.call_args.args[0], [str(self.python), "-I", "-c", "import webview"])
            install_venv.prepare(self.root, self.release, self.root / "backup-b")
            self.assertEqual(run.call_count, 5)
            self.assertEqual(run.call_args.args[0], [str(self.python), "-ISB", "-c", install_venv.IDENTITY])
            (self.env / "old-install").touch()
            self.build.write_text("lock B\n", "ascii")
            backup = self.root / "backup-c"
            install_venv.prepare(self.root, self.release, backup)
            self.assertEqual(run.call_count, 9)
            self.assertTrue((backup / "previous" / "old-install").is_file())
            install_venv.restore(self.root, backup)
            self.assertTrue((self.env / "old-install").is_file())

    def test_matching_lock_rebuilds_venv_whose_launcher_fails(self):
        def missing_base(argv, *, check, **kwargs):
            if argv[-1] == install_venv.IDENTITY:
                raise subprocess.CalledProcessError(103, argv)
            return self.simulate(argv, check=check, **kwargs)

        with patch.object(install_venv.subprocess, "run", side_effect=missing_base):
            install_venv.prepare(self.root, self.release, self.root / "backup-a")
            (self.env / "old-install").touch()
            backup = self.root / "backup-b"
            install_venv.prepare(self.root, self.release, backup)
        self.assertTrue((backup / "previous" / "old-install").is_file())
        self.assertFalse((self.env / "old-install").exists())
        self.assertTrue((self.env / ".safety-wall-requirements").is_file())

    def test_matching_lock_rebuilds_venv_built_on_another_interpreter(self):
        # After the pinned runtime changes, a venv on the old Python must not be reused.
        with patch.object(install_venv.subprocess, "run", side_effect=self.simulate) as run:
            install_venv.prepare(self.root, self.release, self.root / "backup-a")
            (self.env / "old-install").touch()
            self.base = os.path.normcase(str(self.root / "runtime/old/bin/python3.13"))
            backup = self.root / "backup-b"
            install_venv.prepare(self.root, self.release, backup)
            self.assertEqual(run.call_count, 9)
        self.assertTrue((backup / "previous" / "old-install").is_file())
        self.assertFalse((self.env / "old-install").exists())

    @unittest.skipUnless(os.name == "nt", "Windows venv launcher")
    def test_private_upgrade_never_probes_system_venv(self):
        self.base = str(self.root.resolve() / "runtime/pbs/python.exe")
        with patch.object(install_venv, "interpreter_identity", return_value=self.base), \
                patch.object(install_venv.subprocess, "run", side_effect=self.simulate) as run:
            install_venv.prepare(self.root, self.release, self.root / "initial")
            cfg = self.env / "pyvenv.cfg"
            cfg.write_text(f"home = {self.root / 'external'}\n", "utf-8")
            run.reset_mock()
            install_venv.prepare(self.root, self.release, self.root / "migration")
            self.assertEqual(run.call_count, 4)
            self.assertIn("venv", run.call_args_list[0].args[0])
            cfg.write_text(f"home = {Path(self.base).parent}\n", "utf-8")
            run.reset_mock()
            install_venv.prepare(self.root, self.release, self.root / "reuse")
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][-1], install_venv.IDENTITY)

    def test_identity_probe_survives_narrow_pipe_encoding(self):
        # A real child whose stdout cannot encode the path, as on Windows with an ANSI code page.
        env = dict(os.environ, PYTHONIOENCODING="ascii:strict")
        script = ("import os, sys; sys._base_executable = os.path.join(sys.argv[1], 'Pythón', 'python'); "
                  "exec(sys.argv[2])")
        output = subprocess.run([sys.executable, "-SB", "-c", script, str(self.root), install_venv.IDENTITY],
                                check=True, capture_output=True, env=env).stdout
        expected = os.path.normcase(os.path.realpath(os.path.join(self.root, "Pythón", "python")))
        self.assertEqual(json.loads(output.decode("ascii")), expected)

    def test_closes_review_before_rename_only_when_rebuilding_existing_venv(self):
        stops = []

        def simulate(argv, *, check, **kwargs):
            if "--close-review" in argv or "close-review" in argv:
                self.assertTrue(check)
                self.assertTrue((self.env / "old-install").is_file())
                self.assertEqual(argv[-1], str(self.root))
                if os.name == "nt":
                    self.assertEqual(argv[argv.index("-File") + 1:],
                                     [str(self.release / "swall/tray/startup_windows.ps1"), "-Operation",
                                      "close-review", "-Root", str(self.root)])
                else:
                    self.assertEqual(argv[:3], ["/bin/bash", str(self.release / "install_mac.sh"), "--close-review"])
                stops.append(argv)
            else:
                return self.simulate(argv, check=check, **kwargs)

        platform = "win32" if os.name == "nt" else "darwin"
        with patch.object(install_venv.sys, "platform", platform), \
                patch.object(install_venv.subprocess, "run", side_effect=simulate):
            install_venv.prepare(self.root, self.release, self.root / "initial", close_review=True)
            (self.env / "old-install").touch()
            install_venv.prepare(self.root, self.release, self.root / "reuse", close_review=True)
            self.assertEqual(stops, [])
            self.runtime.write_bytes(b"updated lock")
            install_venv.prepare(self.root, self.release, self.root / "update", close_review=True)
        self.assertEqual(len(stops), 1)
        self.assertTrue((self.root / "update/previous/old-install").is_file())

    def test_messages_follow_the_language_of_the_install_scripts(self):
        other = "[\u3040-\u30ff\u4e00-\u9fff]"   # kana or Chinese characters
        for lang, closing, plain in (
                ("zh", "停止本安装的审核窗口", "需要安装目录内的普通 venv"),
                ("en", "Stopping this installation's review window", "must be an ordinary virtual environment"),
                ("ja", "確認画面を終了します", "通常の仮想環境にしてください"),
                (None, "Stopping this installation's review window", "must be an ordinary virtual environment")):
            with self.subTest(lang=lang), patch.dict(os.environ, {"DOTBRIDGE_LANG": lang or ""}):
                if lang is None:
                    del os.environ["DOTBRIDGE_LANG"]
                said = io.StringIO()
                with contextlib.redirect_stdout(said), patch.object(install_venv.subprocess, "run"):
                    install_venv.close_review_windows(Path("<folder>"), self.release)
                self.env.mkdir(exist_ok=True)   # no pyvenv.cfg in it
                with self.assertRaises(ValueError) as refused:
                    install_venv.prepare(self.root, self.release, self.root / "backup")
                refusal = str(refused.exception)
                for shown, wanted, value in ((said.getvalue(), closing, "<folder>"), (refusal, plain, str(self.env))):
                    self.assertIn(wanted, shown)
                    self.assertIn(value, shown)
                    if lang in ("en", None):
                        self.assertNotRegex(shown.replace(value, ""), other)
                self.assertFalse((self.root / "backup").exists())

    def test_partial_dependency_failure_restores_previous_environment(self):
        with patch.object(install_venv.subprocess, "run", side_effect=self.simulate):
            install_venv.prepare(self.root, self.release, self.root / "backup-a")
        stamp = (self.env / ".safety-wall-requirements").read_bytes()
        self.runtime.write_text("lock B\n", "ascii")
        def interrupted(argv, *, check, **kwargs):
            result = self.simulate(argv, check=check, **kwargs)
            if str(self.runtime) in argv:
                raise subprocess.CalledProcessError(1, argv)
            return result
        with patch.object(install_venv.subprocess, "run", side_effect=interrupted), \
                self.assertRaises(subprocess.CalledProcessError):
            install_venv.prepare(self.root, self.release, self.root / "backup-b")
        self.assertEqual((self.env / ".safety-wall-requirements").read_bytes(), stamp)
        self.assertTrue(self.python.is_file())
