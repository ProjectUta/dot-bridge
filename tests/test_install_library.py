"""install_snapshot as a library of the app (merging Claude settings when a group is added, Setup's install
commands) speaks Chinese like the app's other modules; only the command line follows the installer's language."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import install_snapshot
from swall import groupadmin as admin
from swall.state import write_json
from tests.test_groupadmin import KEY, GroupAdminFixture

ROOT = Path(__file__).resolve().parents[1]


class InstallerAsLibraryTests(GroupAdminFixture):
    def test_unmergeable_claude_settings_stop_adding_a_group_in_any_language(self):
        # groupadmin compares merge_settings' result with its Chinese text. An installer sets DOTBRIDGE_LANG and
        # the app it starts inherits it; neither that nor the system's language may change the result.
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        self.settings.parent.mkdir()
        self.settings.write_bytes(b"{bad")
        for lang in ("en", "ja", None):
            with self.subTest(lang=lang), patch.dict(os.environ), redirect_stdout(StringIO()) as printed, \
                    patch.object(install_snapshot, "_system_language", return_value="en_US"):
                os.environ.pop("DOTBRIDGE_LANG", None)
                if lang:
                    os.environ["DOTBRIDGE_LANG"] = lang
                with self.assertRaisesRegex(ValueError, "Claude") as caught:
                    self.add(workdir=self.work.repo)
                # What to merge by hand travels with the error (the command line prints JSON on stdout).
                self.assertIn("无法自动合并", "\n".join(getattr(caught.exception, "notes", [])))
                self.assertEqual(printed.getvalue(), "")
                self.assertEqual(self.settings.read_bytes(), b"{bad")
                self.assertFalse(self.settings.with_suffix(".json.bak").exists())
                self.assertEqual(self.before, self.config.read_bytes())
                self.assertFalse(admin.clone_path(self.store, KEY).parent.exists())


class InstallerLanguageTests(unittest.TestCase):
    def test_calls_from_the_app_are_chinese_and_the_command_line_follows_the_language(self):
        texts = {"zh": "非交互安装请让使用者选择", "en": "Choose -Tray or -NoTray", "ja": "-Tray か -NoTray を指定してください"}
        with TemporaryDirectory() as folder:
            for lang in ("zh", "en", "ja"):
                with self.subTest(lang=lang), patch.dict(os.environ, DOTBRIDGE_LANG=lang):
                    with self.assertRaisesRegex(ValueError, "^JSON 含无效的数值：NaN$"):
                        install_snapshot.invalid_constant("NaN")
                    with self.assertRaisesRegex(ValueError, "^无效的 AI 后端$"):
                        install_snapshot.install_command("unknown")
                    with self.assertRaisesRegex(ValueError, texts["zh"]):
                        install_snapshot.tray_choice(Path(folder), "ask", False)
                    result = subprocess.run(
                        [sys.executable, "-I", "-B", str(ROOT / "install_snapshot.py"), "--tray-choice", folder, "ask",
                         "--non-interactive"], stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                        errors="replace", timeout=60)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(texts[lang], result.stderr)
