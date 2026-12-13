import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from install_snapshot import marker_text


@unittest.skipUnless(os.name == "nt", "Windows PowerShell installer and shortcut COM")
class DotBridgeDesktopTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fixture = Path(tmp.name).resolve()
        self.wall = self.fixture / "wall"
        self.source = Path(__file__).resolve().parents[1]
        self.task = self.fixture / "GroupchatSafetyWall-Tray.xml"
        self.scan = self.fixture / "GroupchatSafetyWall.xml"
        self.link = self.fixture / "Programs/Dot Bridge.lnk"
        self.settings = self.wall / "data/settings.json"
        self.wall.mkdir()
        for sub in ("venv/Scripts", "../base"):
            directory = self.wall / sub
            directory.mkdir(parents=True)
            for exe in ("python.exe", "pythonw.exe"):
                (directory / exe).touch()
        for name in ("install_windows.ps1", "uninstall_windows.ps1", "install_snapshot.py", "main.py"):
            shutil.copy(self.source / name, self.wall)
        shutil.copytree(self.source / "swall", self.wall / "swall", ignore=shutil.ignore_patterns("__pycache__"))
        helper = self.wall / "swall/tray/startup_windows.ps1"
        uninstall = self.wall / "uninstall_windows.ps1"
        uninstall.write_text(uninstall.read_text("utf-8-sig").replace(
            "    # 要不要删除本机全部文件。", "    $interactive = [bool]$RemoveFiles"), "utf-8-sig")
        contents = helper.read_text("utf-8-sig")
        self.assertIn("[Environment]::GetFolderPath('Programs')", contents)
        helper.write_text(contents.replace("[Environment]::GetFolderPath('Programs')", "$env:DOTBRIDGE_TEST_PROGRAMS"),
                          "utf-8-sig")
        (self.wall / ".safety-wall-install").write_text(marker_text(self.wall), "utf-8")
        (self.wall / "installed_commit.txt").touch()

    def invoke(self, action, *options, expected=0, lang="zh"):
        harness = Path(__file__).parent / "fixtures/dotbridge_install.ps1"
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                 "-File", str(harness), "-Fixture", str(self.fixture), "-Action", action, *options],
                                env=dict(os.environ, DOTBRIDGE_TEST_PYTHON=sys.executable, DOTBRIDGE_LANG=lang),
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45)
        output = result.stdout.decode("utf-8", errors="replace")
        self.assertEqual(result.returncode, expected, output)
        return output

    def test_fresh_install_uses_windows_ui_language(self):
        for culture, message in (("zh-CN", "跳过托盘选择"), ("zh-TW", "跳过托盘选择"),
                                 ("ja-JP", "タスクを省略"), ("en-US", "skips the shortcut"),
                                 ("fr-FR", "skips the shortcut")):
            with self.subTest(culture=culture):
                output = self.invoke("install", "-Preview", "-FileOnly", "-Fresh", "-UICulture", culture, lang="")
                self.assertIn(message, output)

    def test_install_language_precedence(self):
        self.settings.parent.mkdir()
        self.settings.write_text('{"language":"ja"}', "utf-8")
        args = ("install", "-Preview", "-FileOnly", "-UICulture", "en-US")
        self.assertIn("タスクを省略", self.invoke(*args, lang=""))
        (self.fixture / "InstallDir").write_text(str(self.wall), "utf-8")
        self.assertIn("タスクを省略", self.invoke(*args, lang=""))
        self.assertIn("跳过托盘选择", self.invoke(*args, lang="zh"))
        self.assertIn("skips the shortcut", self.invoke(*args, "-Language", "en", lang="zh"))
        self.assertEqual(json.loads(self.settings.read_text("utf-8")), {"language": "ja"})

    def test_unverifiable_scan_is_never_replaced(self):
        self.invoke("install", "-WithoutTray")
        original = self.scan.read_bytes()
        locator = self.fixture / "InstallDir"
        locator.write_text(str(self.fixture / "another"))
        settings = json.loads(self.settings.read_text("utf-8"))
        self.settings.write_text(json.dumps(dict(settings, language="ja")), "utf-8")
        conflict = self.invoke("install", "-WithoutTray", "-UICulture", "en-US", lang="", expected=1)
        self.assertIn("タスクとインストール記録が一致しません", conflict)
        self.assertIn("计划任务与安装记录不一致", self.invoke("install", "-WithoutTray", expected=1))
        self.assertEqual(self.scan.read_bytes(), original)
        locator.unlink()
        self.invoke("install", "-Preview", "-WithoutTray")
        (self.fixture / "denied").touch()
        self.assertIn("access denied", self.invoke("install", "-WithoutTray", expected=1))
        (self.fixture / "denied").unlink()
        for field in ("UserId", "Command", "Arguments", "WorkingDirectory"):
            xml = ET.fromstring(original)
            for item in xml.iter():
                if item.tag.endswith("}" + field):
                    item.text = "S-1-0-0"
            self.scan.write_bytes(ET.tostring(xml))
            before = self.scan.read_bytes()
            self.assertIn("无法核实", self.invoke("install", "-WithoutTray", expected=1))
            self.assertEqual(self.scan.read_bytes(), before)

    def test_registration_failure_rolls_back_links_and_task(self):
        output = self.invoke("install", "-WithTray", "-FailSetting", expected=1)
        self.assertIn("Rolled back", output)
        for path in (self.link, self.scan, self.task, self.fixture / "InstallDir"):
            self.assertFalse(path.exists(), path)

    def test_location_only_published_on_success_and_cleared_on_uninstall(self):
        record = self.fixture / "InstallDir"
        self.invoke("install", "-Preview", "-WithTray")
        self.assertFalse(record.exists())
        self.invoke("install", "-WithTray")
        self.assertEqual(record.read_text("utf-8"), str(self.wall))
        self.invoke("uninstall", "-Preview")
        self.assertTrue(record.exists())
        self.invoke("uninstall")
        self.assertFalse(record.exists())
        self.assertTrue(self.wall.exists())

    def test_script_clears_only_its_own_apps_entry(self):
        entry = self.fixture / "apps-entry"
        script = self.wall / "uninstall_windows.ps1"
        key = r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectUta.DotBridge_is1"
        source = script.read_text("utf-8-sig")
        self.assertIn(key, source)
        script.write_text(source.replace(key, str(entry).replace("'", "''")), "utf-8-sig")
        for root in (self.fixture / "other", self.wall):
            (self.fixture / "InstallDir").write_text(str(self.wall), "utf-8")
            entry.write_text(str(root), "utf-8")
            output = self.invoke("uninstall")
            self.assertIn("SessionStart hooks", output)
            self.assertEqual(entry.exists(), root != self.wall)
            self.assertFalse((self.fixture / "InstallDir").exists())

    def test_install_choice_preview_and_file_only(self):
        self.assertIn("-NoTray", self.invoke("install", expected=1))
        preview = self.invoke("install", "-Preview", "-WithTray")
        self.assertIn("Dot Bridge.lnk", preview)
        self.assertIn("如需更换 venv，先停止本安装的审核窗口和 WebView2", preview)
        for options in (("-Preview", "-FileOnly"), ("-FileOnly",)):
            output = self.invoke("install", *options)
            self.assertIn("跳过托盘选择", output)
            self.assertNotIn("PREFERENCE", output)
            if "-Preview" not in options:
                self.assertIn("PROVISION close_review=0", output)
        for path in (self.link, self.task, self.scan, self.settings):
            self.assertFalse(path.exists(), path)

    def test_remove_files_deletes_private_runtime_and_leaves_external_python(self):
        exe = self.wall / "runtime/pbs/python.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        private = self.wall / "data/gitconfig"
        private.parent.mkdir(exist_ok=True)
        private.touch()
        self.invoke("uninstall")
        self.assertTrue(exe.is_file())
        self.assertTrue(private.is_file())
        output = self.invoke("uninstall", "-RemoveFiles")
        self.assertIn("保留共享的 gh 登录", output)
        self.assertIn(f"--remove-api-credentials {self.wall}", output)
        self.assertFalse(self.wall.exists())
        self.assertTrue((self.fixture / "base/python.exe").is_file())

    def test_process_ownership_for_manual_trays_and_venv_children(self):
        self.assertEqual(self.invoke("processes").splitlines(), ["21", "22", "23"])

    def test_remove_stops_private_git_gh_and_children_but_not_sibling(self):
        self.assertNotIn("KILL", self.invoke("uninstall", "-RemoveFiles", "-Preview"))
        output = self.invoke("uninstall", "-RemoveFiles")
        self.assertEqual([line for line in output.splitlines() if line.startswith("KILL")],
                         ["KILL 51", "KILL 52", "KILL 53", "KILL 55", "KILL 56"])
        self.assertFalse(self.wall.exists())

    def test_stops_only_owned_review_and_its_webview_profile(self):
        self.assertEqual(sorted(map(int, self.invoke("review").splitlines())), [30, 31, 32, 40, 41, 42, 44])

    def test_focus_ownership_accepts_only_this_installations_windowed_python(self):
        for pid, result in ((30, 0), (31, 0), (32, 1), (33, 1)):
            with self.subTest(pid=pid):
                self.assertEqual(self.invoke("owns-review", "-ReviewPid", str(pid), expected=result), "")

    def test_explicit_enable_after_file_only_registers_just_tray(self):
        self.invoke("install", "-FileOnly")
        self.invoke("enable")
        self.assertTrue(self.task.exists())
        self.assertFalse(self.scan.exists())
        self.assertFalse(self.link.exists())
        self.invoke("disable")
        self.assertFalse(self.task.exists())

    def test_setting_failure_restores_previous_task_and_ownership(self):
        self.assertIn("PROVISION close_review=1", self.invoke("install", "-WithoutTray"))
        self.invoke("enable", "-FailSetting", expected=1)
        self.assertFalse(self.task.exists())
        self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], False)
        self.invoke("enable")
        original = self.task.read_bytes()
        self.invoke("disable", "-FailSetting", expected=1)
        self.assertEqual(self.task.read_bytes(), original)
        self.assertTrue(self.task.with_suffix(".xml.running").exists())
        self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], True)
        self.invoke("disable")
        self.assertFalse(self.task.exists())

    def test_update_controls_and_uninstall_keep_files(self):
        self.invoke("install", "-WithoutTray")
        self.assertTrue(self.scan.exists())
        self.assertFalse(self.task.exists())
        self.assertTrue(self.link.exists())
        self.invoke("install")
        self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], False)
        link = json.loads(self.invoke("link"))
        self.assertEqual(Path(link["exe"]), self.wall / "venv/Scripts/pythonw.exe")
        self.assertEqual(Path(link["cwd"]), self.wall)
        self.assertEqual(link["arguments"], f'-I "{self.wall / "main.py"}" open')
        self.assertEqual(Path(link["icon"].rsplit(",", 1)[0]), self.wall / "swall/web/app.ico")
        for action in ("enable", "install"):
            self.invoke(action)
            self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], True)
            self.assertTrue(self.task.with_suffix(".xml.running").exists())
            xml = ET.parse(self.task)
            def field(tag):
                return xml.findtext(".//{*}" + tag)
            self.assertEqual(field("Command"), str(self.wall / "venv/Scripts/pythonw.exe"))
            self.assertEqual(field("Arguments"), f'-I "{self.wall / "main.py"}" tray')
            self.assertEqual(field("WorkingDirectory"), str(self.wall))
            self.assertEqual(field("LogonType"), "InteractiveToken")
            self.assertEqual(xml.findtext(".//{*}LogonTrigger/{*}UserId"), xml.findtext(".//{*}Principal/{*}UserId"))
            self.assertEqual((field("ExecutionTimeLimit"), field("Interval"), field("Count")), ("PT0S", "PT1M", "3"))
        self.assertIn("STOP GroupchatSafetyWall-Tray", self.invoke("disable"))
        self.assertFalse(self.task.exists())
        self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], False)
        self.assertTrue(self.link.exists())
        self.invoke("install", "-WithTray")
        self.assertIn("Dot Bridge.lnk", self.invoke("uninstall", "-Preview"))
        self.assertTrue(self.link.exists())
        self.assertTrue(self.task.exists())
        self.assertIn("STOP GroupchatSafetyWall-Tray", self.invoke("uninstall"))
        self.assertFalse(self.link.exists())
        self.assertFalse(self.task.exists())
        self.assertFalse(self.scan.exists())
        self.assertTrue((self.wall / "main.py").exists())

    def legacy_desktop(self, *, both=False):
        self.invoke("install", "-WithTray")
        current = self.wall / "data/dotbridge-desktop.json"
        record = json.loads(current.read_text("utf-8"))
        link = self.link.with_name("Sage.lnk")
        old = current.with_name("sage-desktop.json")
        shutil.copyfile(self.link, link)
        old.write_text(json.dumps(dict(record, link=str(link))), "utf-8")
        if not both:
            self.link.unlink()
            current.unlink()
        return link, old

    def test_upgrade_replaces_only_recorded_shortcut_and_keeps_tray(self):
        link, record = self.legacy_desktop()
        self.assertIn(str(link), self.invoke("install", "-Preview"))
        self.assertTrue(link.exists() and record.exists())
        self.assertIn("STOP GroupchatSafetyWall-Tray", self.invoke("install"))
        self.assertFalse(link.exists() or record.exists())
        self.assertTrue(self.link.is_file() and self.task.is_file())
        self.assertTrue(json.loads(self.settings.read_text("utf-8"))["tray_enabled"])
        self.invoke("uninstall")
        self.assertFalse(self.link.exists() or self.task.exists())

    def test_modified_legacy_shortcut_survives_upgrade(self):
        link, _ = self.legacy_desktop()
        link.write_bytes(b"another program")
        self.invoke("install", "-WithoutTray")
        self.assertTrue(self.link.exists())
        self.assertFalse(self.task.exists())
        self.assertEqual(link.read_bytes(), b"another program")

    def test_uninstall_legacy_without_upgrade(self):
        link, record = self.legacy_desktop()
        self.invoke("uninstall")
        self.assertFalse(link.exists() or record.exists() or self.task.exists())

    def test_uninstall_both_desktop_records(self):
        link, record = self.legacy_desktop(both=True)
        self.invoke("uninstall")
        self.assertFalse(link.exists() or record.exists() or self.task.exists() or self.link.exists())

    def test_missing_main_still_removes_recorded_desktop(self):
        self.invoke("install", "-WithTray")
        (self.wall / "main.py").unlink()
        self.invoke("uninstall")
        for path in (self.task, self.link, self.scan):
            self.assertFalse(path.exists(), path)

    def test_corrupt_record_keeps_desktop_but_removes_scan_task(self):
        self.invoke("install", "-WithTray")
        (self.wall / "data/dotbridge-desktop.json").write_text("{", "ascii")
        self.assertIn("保留开始菜单入口和托盘任务", self.invoke("uninstall"))
        self.assertTrue(self.task.exists())
        self.assertTrue(self.link.exists())
        self.assertFalse(self.scan.exists())

    def test_foreign_task_and_modified_link_survive_uninstall(self):
        self.invoke("install", "-WithTray")
        self.task.write_text(self.task.read_text("utf-8").replace(' tray</Arguments>', ' scan</Arguments>'), "utf-8")
        self.link.write_bytes(b"user replacement")
        self.invoke("uninstall")
        self.assertTrue(self.task.exists())
        self.assertEqual(self.link.read_bytes(), b"user replacement")

    def test_unregistered_task_is_preserved_even_if_its_action_matches(self):
        self.invoke("install", "-WithTray")
        task = self.task.read_bytes()
        self.assertNotIn("STOP", self.invoke("quit"))
        self.assertFalse(self.task.exists())
        self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], False)
        self.task.write_bytes(task)
        self.invoke("uninstall")
        self.assertEqual(self.task.read_bytes(), task)
        self.assertFalse(self.link.exists())


@unittest.skipUnless(os.name == "nt", "Windows PowerShell uninstaller")
class UninstallTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / ".safety-wall-install").write_text(marker_text(self.root), "utf-8")
        (self.root / "installed_commit.txt").touch()
        (self.root / "config.json").write_text("{}", "ascii")
        (self.root / "main.py").write_text('add_parser("farewell")', "ascii")
        (self.root / "install_snapshot.py").write_text("# --unmerge-settings", "ascii")
        self.python = self.root / "venv/Scripts/python.exe"
        self.python.parent.mkdir(parents=True)

    def dry_run(self, mode, *, remove=False, probe=0, cleanup=0, expected=0):
        script = Path(__file__).resolve().parents[1] / "uninstall_windows.ps1"
        harness = Path(__file__).parent / "fixtures/uninstall_dry_run.ps1"
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
             "-File", str(harness)],
            env=dict(os.environ, FIXTURE=str(self.root), SCRIPT=str(script), MODE=mode,
                     REMOVE=str(int(remove)), PROBE=str(probe), CLEANUP=str(cleanup)),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
        output = result.stdout.decode("utf-8", errors="replace")
        self.assertEqual(result.returncode, expected, output)
        self.assertTrue((self.root / "main.py").exists())
        return output

    def test_remove_without_working_python_warns_and_previews_deletion(self):
        for broken_launcher in (False, True):
            with self.subTest(broken_launcher=broken_launcher):
                if broken_launcher:
                    self.python.touch()
                output = self.dry_run("NoNotify", remove=True, probe=103)
                self.assertRegex(output, r"Python\s+无法运行")
                self.assertIn("整个目录", output)
                self.assertIn("PROCESS-STUB", output)
                self.assertNotIn("--unmerge-settings", output)

    def test_desktop_record_warning_precedes_farewell(self):
        self.python.touch()
        record = self.root / "data/dotbridge-desktop.json"
        record.parent.mkdir()
        record.write_text("{}", "ascii")
        output = self.dry_run("Stay")
        self.assertLess(output.index("保留开始菜单入口和托盘任务"), output.index("farewell"))

    def test_notification_requires_working_interpreter(self):
        self.python.touch()
        for mode in ("Leave", "Stay"):
            with self.subTest(mode=mode):
                output = self.dry_run(mode, probe=103, expected=1)
                self.assertIn("Python 无法运行", output)
                self.assertNotIn("farewell", output)

    def test_default_cleanup_warns_and_uses_mode_identity_rule(self):
        self.python.touch()
        for mode in ("Leave", "Stay"):
            with self.subTest(mode=mode):
                output = self.dry_run(mode, cleanup=1)
                calls = [line for line in output.splitlines() if line.startswith("PY ")]
                self.assertTrue(any("farewell" in line and "--dry-run" in line for line in calls))
                clean, = [line for line in calls if "--unmerge-settings" in line]
                self.assertIn("--dry-run", clean)
                self.assertEqual("--drop-identity" in clean, mode == "Leave")
                self.assertIn("请手动核对", output)
