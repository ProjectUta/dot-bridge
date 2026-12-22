import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import shutil
import stat
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from install_snapshot import marker_text
from swall import health, running
from swall.state import write_json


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
        self.desktop = self.fixture / "Desktop/Dot Bridge.lnk"
        self.record = self.wall / "data/dotbridge-desktop.json"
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
        # Never touch the real Start menu or Desktop: the copy reads both folders from the fixture.
        helper = self.wall / "swall/tray/startup_windows.ps1"
        uninstall = self.wall / "uninstall_windows.ps1"
        uninstall.write_text(uninstall.read_text("utf-8-sig").replace(
            "    # 要不要删除本机全部文件。", "    $interactive = [bool]$RemoveFiles"), "utf-8-sig")
        contents = helper.read_text("utf-8-sig")
        self.startup = self.fixture / "Startup/Dot Bridge.lnk"
        for folder in ("Programs", "Desktop", "Startup"):
            call = f"[Environment]::GetFolderPath('{folder}')"
            self.assertIn(call, contents)
            contents = contents.replace(call, f"$env:DOTBRIDGE_TEST_{folder.upper()}")
        # Independent fixture installs must not contend with each other or a real user installation.
        contents = contents.replace("GroupchatSafetyWall-DotBridge-$sid", f"DotBridge-Test-{self.fixture.name}-$sid")
        helper.write_text(contents, "utf-8-sig")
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

    def test_tray_script_gives_each_message_in_chinese_english_and_japanese(self):
        # Through Get-DotBridgeText, which shows one of them. Windows PowerShell reads a script without a BOM as ANSI.
        lister = r"""
$tokens = $errors = $null
$tree = [Management.Automation.Language.Parser]::ParseFile($env:DOTBRIDGE_TEST_SCRIPT, [ref]$tokens, [ref]$errors)
if ($errors) { throw ($errors -join '; ') }
$found = $tree.FindAll({ param($n) $n -is [Management.Automation.Language.StringConstantExpressionAst] -or
                                   $n -is [Management.Automation.Language.ExpandableStringExpressionAst] }, $true)
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
ConvertTo-Json -Compress @(foreach ($s in $found) {
    $call = $s.Parent
    $text = $call -is [Management.Automation.Language.CommandAst] -and $call.GetCommandName() -eq 'Get-DotBridgeText'
    @{value=$s.Value; line=$s.Extent.StartLineNumber; call=$(if ($text) { $call.Extent.StartOffset } else { -1 })
      at=$(if ($text) { $call.CommandElements.IndexOf($s) } else { -1 }); of=$(if ($text) { $call.CommandElements.Count })}
})
"""
        cjk, kana = "[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]", "[\u3040-\u30ff]"
        for name in ("startup_windows.ps1", "text_windows.ps1", "uninstall_windows.ps1"):
            path = self.source / ("" if name == "uninstall_windows.ps1" else "swall/tray") / name
            self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"), name)
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", lister],
                                    env=dict(os.environ, DOTBRIDGE_TEST_SCRIPT=str(path)), stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
            calls = {}
            for string in json.loads(result.stdout.decode("utf-8")):
                if string["call"] < 0:
                    self.assertNotRegex(string["value"], cjk, f"{name}:{string['line']}")
                elif string["at"] > 0:
                    self.assertEqual(string["of"], 4, f"{name}:{string['line']}")
                    calls.setdefault(string["call"], {})[string["at"]] = string
            self.assertGreaterEqual(len(calls), {"startup_windows.ps1": 30, "uninstall_windows.ps1": 50}.get(name, 0))
            formats = []
            for found in calls.values():
                where = f"{name}:{min(string['line'] for string in found.values())}"
                self.assertEqual(sorted(found), [1, 2, 3], where)
                chinese, english, japanese = (found[at]["value"] for at in (1, 2, 3))
                self.assertRegex(chinese, cjk, where)
                self.assertNotRegex(chinese, kana, where)
                self.assertNotRegex(english, cjk, where)
                self.assertNotEqual(japanese, chinese, where)
                if japanese == english:
                    formats.append(english)
                else:  # Japanese always has kana, so an English or Chinese text in its place shows.
                    self.assertRegex(japanese, kana, where)
            # Only a bare status line, with no words to translate, reads the same in English and Japanese.
            self.assertEqual(formats, ["$($Paths.Name) desktop_shortcut=$value · $plan"]
                             if name == "startup_windows.ps1" else [])

    def test_tray_script_speaks_the_language_of_whoever_runs_it(self):
        # Installing: the installer's language.
        output = self.invoke("install", "-WithoutTray", lang="en")
        self.assertIn(f"desktop_shortcut=true · Creating a desktop shortcut {self.desktop}", output)
        self.assertNotIn("桌面", output)
        output = self.invoke("install", "-WithoutTray", "-UICulture", "en-US", lang="ja")
        self.assertIn(f"デスクトップのショートカットを更新します {self.desktop}", output)
        self.assertIn(f"desktop_shortcut=true；刷新桌面快捷方式 {self.desktop}", self.invoke("install", "-WithoutTray"))
        # Uninstalling: the uninstaller's -Language, which Setup passes and the harness sets to zhCN.
        preview = self.invoke("uninstall", "-Preview", "-UICulture", "en-US", lang="en")
        self.assertIn(f"和桌面快捷方式 {self.desktop}", preview)
        preview = self.invoke("uninstall", "-Preview", "-Language", "en", "-UICulture", "ja-JP", lang="zh")
        self.assertIn(f"and desktop shortcut {self.desktop}", preview)
        self.assertNotRegex(preview, "[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]")
        # But first the language the app shows, saved in the installation.
        saved = json.loads(self.settings.read_text("utf-8"))
        self.settings.write_text(json.dumps(dict(saved, language="ja")), "utf-8")
        preview = self.invoke("uninstall", "-Preview", "-Language", "en", lang="zh")
        self.assertIn(f"デスクトップのショートカット {self.desktop} を削除します", preview)
        self.assertTrue(self.calls(preview, "--unmerge-settings"))
        self.settings.write_text(json.dumps(saved), "utf-8")
        # On its own, as from the tray menu: DOTBRIDGE_LANG, which the installer sets for its helpers, or else Windows'.
        self.invoke("uninstall")
        (self.wall / ".safety-wall-install").write_text(marker_text(self.fixture / "elsewhere"), "utf-8")
        for lang, culture, message in (("en", "ja-JP", "Cannot verify the installation folder."),
                                       ("ja", "en-US", "インストール先を確認できません。"),
                                       ("zh", "en-US", "无法确认安装目录。"),
                                       ("", "ja-JP", "インストール先を確認できません。"),
                                       ("", "zh-CN", "无法确认安装目录。"),
                                       ("", "fr-FR", "Cannot verify the installation folder.")):
            with self.subTest(lang=lang, culture=culture):
                self.assertIn(message, self.invoke("enable", "-UICulture", culture, lang=lang, expected=1))
        # Switching the tray on or off in the app: the language the app shows comes first.
        for language, message in (("ja", "インストール先を確認できません。"), ("en", "Cannot verify the installation folder."),
                                  ("zh", "无法确认安装目录。")):
            with self.subTest(saved=language):
                self.settings.write_text(json.dumps(dict(saved, language=language)), "utf-8")
                output = self.invoke("enable", "-UICulture", "fr-FR", lang="zh" if language != "zh" else "en", expected=1)
                self.assertIn(message, output)
        self.assertFalse(self.task.exists())

    def old_task(self, command):
        sid = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command",
                                       "[Security.Principal.WindowsIdentity]::GetCurrent().User.Value"]).decode().strip()
        xml = ET.Element("Task", xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task")
        principal = ET.SubElement(ET.SubElement(xml, "Principals"), "Principal")
        ET.SubElement(principal, "UserId").text = sid
        action = ET.SubElement(ET.SubElement(xml, "Actions"), "Exec")
        ET.SubElement(action, "Command").text = str(self.wall / "venv/Scripts/pythonw.exe")
        ET.SubElement(action, "Arguments").text = f'-I "{self.wall / "main.py"}" {command}'
        ET.SubElement(action, "WorkingDirectory").text = str(self.wall)
        path = self.task if command == "tray" else self.scan
        path.write_bytes(ET.tostring(xml))
        if command == "tray":
            self.record.write_text(json.dumps(dict(json.loads(self.record.read_text("utf-8")), registered=True)), "utf-8")

    def test_migration_and_deleted_or_foreign_startup(self):
        self.invoke("install", "-WithTray")
        self.old_task("scan")
        self.old_task("tray")
        self.invoke("install")
        self.assertFalse(self.task.exists() or self.scan.exists())
        self.assertTrue((self.wall / 'data/startup-migrated').exists())
        self.startup.unlink()
        self.invoke("install")
        self.assertFalse(self.startup.exists() or self.saved("tray_enabled"))
        self.startup.write_bytes(b"changed")
        self.invoke("enable", expected=1)
        self.invoke("uninstall")
        self.assertEqual(self.startup.read_bytes(), b"changed")

    def test_unverifiable_scan_is_never_replaced(self):
        self.invoke("install", "-WithoutTray")
        self.old_task("scan")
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
        for path in (self.link, self.desktop, self.scan, self.task, self.fixture / "InstallDir"):
            self.assertFalse(path.exists(), path)

    def test_failed_update_puts_back_the_replaced_entry_with_its_record(self):
        from swall.webui import _APP_ID
        self.invoke("install", "-WithoutTray")
        self.invoke("old-links")  # Entries without the AppUserModelID: the update replaces them.
        before = [path.read_bytes() for path in (self.link, self.desktop, self.record)]
        self.assertIn("Rolled back", self.invoke("install", "-WithTray", "-FailSetting", expected=1))
        self.assertEqual([path.read_bytes() for path in (self.link, self.desktop, self.record)], before)
        # Still this installation's: the next update replaces both instead of stopping at a mismatch.
        self.invoke("install", "-WithoutTray")
        for path in (self.link, self.desktop):
            self.assertEqual(self.read_link(path)["id"], _APP_ID)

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
            self.assertTrue(self.calls(output, "--unmerge-settings"))   # from the Apps entry too (-NoNotify)
            self.assertEqual(entry.exists(), root != self.wall)
            self.assertFalse((self.fixture / "InstallDir").exists())

    def read_link(self, path):
        self.assertTrue(path.exists(), path)
        return json.loads(self.invoke("link", "-Link", str(path)))

    def ran(self, left=None):
        """What the tray of this sign-in has left: it has gone without a word, or why it went."""
        write_json(self.wall / "data/tray.json", dict({"left": left} if left else {}, port=1, last_check=health.now(),
                                                      sign_in=running.sign_in()))

    def started(self, output):
        """How the installer has started Dot Bridge: through the sign-in task, or the tray on its own."""
        own = f'START {self.wall / "venv/Scripts/pythonw.exe"} -I "{self.wall / "main.py"}" tray --autostart in {self.wall}'
        marker = self.task.with_suffix(".xml.running")
        found = ["task"] * marker.exists() + ["tray"] * output.splitlines().count(own)
        self.assertEqual(output.count("START "), found.count("tray"), output)
        marker.unlink(missing_ok=True)
        return found

    def test_dot_bridge_runs_after_an_upgrade_if_it_ran_before(self):
        self.from_source()
        self.assertEqual(self.started(self.invoke("install", "-FromSource", "-WithoutTray")), [])   # a first install
        for tray, how in (("-WithTray", "tray"), ("-WithoutTray", "tray")):
            for before, again in (("running", True), ("crash", True), ("update", True), ("quit", False),
                                  ("session", False), ("never", False), ("older version", True)):
                with self.subTest(tray=tray, before=before):
                    lock, module = None, self.wall / "swall/running.py"
                    self.ran(None if before in ("running", "crash") else before)
                    if before in ("never", "older version"):
                        (self.wall / "data/tray.json").unlink()
                    if before == "older version":                # it scanned whether or not the tray was there
                        module.rename(self.fixture / "kept.py")
                    if before == "running":
                        lock = health.hold(self.wall / "data" / health.TRAY_LOCK)
                    try:
                        output = self.invoke("install", "-FromSource", tray)
                    finally:
                        if lock:
                            lock.close()
                        if before == "older version":
                            (self.fixture / "kept.py").rename(module)
                    self.assertEqual(self.started(output), [how] * again)
                    self.assertEqual(self.startup.exists(), tray == "-WithTray")
        self.invoke("uninstall")
        self.ran("quit")                                         # installed anew over the kept files: as a first time
        self.assertEqual(self.started(self.invoke("install", "-FromSource", "-WithTray")), ["tray"])

    def test_a_failed_upgrade_starts_again_what_it_has_stopped(self):
        for tray, how in (("-WithTray", "tray"), ("-WithoutTray", "tray")):
            self.invoke("install", tray)
            self.started("")
            for before, again in ((None, True), ("quit", False)):
                with self.subTest(tray=tray, before=before):
                    self.ran(before)
                    output = self.invoke("install", "-FailSetting", expected=1)
                    self.assertIn("已回滚", output)
                    self.assertEqual(self.started(output), [how] * again)

    def test_the_scans_end_before_the_tray_does(self):
        # Otherwise the next scheduled scan could take the tray for crashed and start it again.
        self.invoke("install", "-WithTray")
        self.old_task("scan")
        self.old_task("tray")
        self.task.with_suffix(".xml.running").touch()
        output = self.invoke("uninstall")
        self.assertLess(output.index("删除计划任务 GroupchatSafetyWall。"), output.index("STOP GroupchatSafetyWall-Tray"))

    def saved(self, key):
        return json.loads(self.settings.read_text("utf-8")).get(key)

    def from_source(self):
        """Turn the copy into the program's source in src (no marker, no installed commit, no venv). Installing with
        -FromSource then goes through the snapshot into wall, as every fresh install and every update does."""
        self.src = self.fixture / "src"
        self.wall.rename(self.src)
        for name in (".safety-wall-install", "installed_commit.txt"):
            (self.src / name).unlink()
        shutil.rmtree(self.src / "venv")

    def calls(self, output, option):
        """Recorded calls of install_snapshot.py given this option: the interpreter, then its arguments."""
        return [call for call in (json.loads(line[4:]) for line in output.splitlines() if line.startswith("RAN "))
                if option in call]

    def assert_folder(self, output, options, folder):
        for option in options:
            call, = self.calls(output, option)
            self.assertEqual(call[call.index(option) + 1], str(folder), option)

    def test_install_choice_preview_and_file_only(self):
        self.assertIn("-NoTray", self.invoke("install", expected=1))
        self.assertIn("只能选一个", self.invoke("install", "-WithoutTray", "-DesktopShortcut", "-NoDesktopShortcut",
                                           expected=1))
        preview = self.invoke("install", "-Preview", "-WithTray")
        self.assertIn("Dot Bridge.lnk", preview)
        self.assertIn(f"desktop_shortcut=true；在桌面建快捷方式 {self.desktop}", preview)
        self.assertIn("如需更换 venv，先停止本安装的审核窗口和 WebView2", preview)
        for options in (("-Preview", "-FileOnly"), ("-FileOnly",), ("-FileOnly", "-DesktopShortcut")):
            output = self.invoke("install", *options)
            self.assertIn("跳过托盘选择", output)
            self.assertNotIn("PREFERENCE", output)
            if "-Preview" not in options:
                self.assertIn("PROVISION close_review=0", output)
        for path in (self.link, self.desktop, self.task, self.scan, self.settings):
            self.assertFalse(path.exists(), path)

    def test_desktop_shortcut_matches_start_menu_and_follows_saved_choice(self):
        from swall.webui import _APP_ID
        self.invoke("install", "-WithoutTray")
        self.assertIs(self.saved("desktop_shortcut"), True)
        start = self.read_link(self.link)
        self.assertEqual(self.read_link(self.desktop), start)
        self.assertEqual(Path(start["exe"]), self.wall / "venv/Scripts/pythonw.exe")
        self.assertEqual(start["id"], _APP_ID)
        # Links written by an older installer carry no AppUserModelID; an update replaces them.
        self.invoke("old-links")
        for path in (self.link, self.desktop):
            self.assertIsNone(self.read_link(path)["id"])
        self.assertIn(f"刷新桌面快捷方式 {self.desktop}", self.invoke("install"))
        for path in (self.link, self.desktop):
            self.assertEqual(self.read_link(path), start)
        self.assertIs(self.saved("desktop_shortcut"), True)
        # The user deleted it: later updates leave it deleted until asked again.
        self.desktop.unlink()
        for _ in range(2):
            self.invoke("install")
            self.assertFalse(self.desktop.exists())
            self.assertIs(self.saved("desktop_shortcut"), False)
        self.invoke("install", "-DesktopShortcut")
        self.assertEqual(self.read_link(self.desktop), start)
        self.assertIs(self.saved("desktop_shortcut"), True)
        self.invoke("install", "-NoDesktopShortcut")
        self.assertFalse(self.desktop.exists())
        self.assertIs(self.saved("desktop_shortcut"), False)
        self.assertEqual(self.read_link(self.link), start)
        self.assertIs(self.saved("tray_enabled"), False)

    def test_update_from_an_installer_without_desktop_shortcuts_places_one(self):
        from swall.webui import _APP_ID
        self.invoke("install", "-WithoutTray")
        self.invoke("old-links")
        # What installers from before desktop shortcuts leave: no desktop shortcut, no shortcut_sha256 in the record, no saved choice.
        self.desktop.unlink()
        record = json.loads(self.record.read_text("utf-8"))
        del record["shortcut_sha256"]
        self.record.write_text(json.dumps(record), "utf-8")
        settings = json.loads(self.settings.read_text("utf-8"))
        del settings["desktop_shortcut"]
        self.settings.write_text(json.dumps(settings), "utf-8")
        self.assertIsNone(self.read_link(self.link)["id"])
        self.assertIn(f"在桌面建快捷方式 {self.desktop}", self.invoke("install"))
        for path in (self.link, self.desktop):
            self.assertEqual(self.read_link(path)["id"], _APP_ID)
        digest = json.loads(self.record.read_text("utf-8"))["shortcut_sha256"]
        self.assertEqual(digest.lower(), hashlib.sha256(self.desktop.read_bytes()).hexdigest())
        self.assertIs(self.saved("desktop_shortcut"), True)
        self.invoke("uninstall")
        for path in (self.link, self.desktop, self.record):
            self.assertFalse(path.exists(), path)

    def detect(self, *options):
        return json.loads(self.invoke("detect", *options))["desktop_shortcut"]

    def test_setup_keeps_the_desktop_choice_and_never_adds_or_removes_one_unasked(self):
        # Setup preselects what -Detect reports and passes that on as -DesktopShortcut or -NoDesktopShortcut. A silent
        # in-app update shows no pages, so it passes exactly this.
        self.invoke("install", "-WithoutTray")
        self.assertEqual(json.loads(self.invoke("detect"))["dir"], str(self.wall))
        self.assertIs(self.detect(), True)
        # Unreadable: its owner cannot be checked, so the saved choice stands and the update leaves it alone.
        self.assertIs(self.detect("-HoldDesktop", "None"), True)
        # Changed or deleted by the user: no longer chosen, so nothing is put back.
        self.desktop.write_bytes(b"user edited")
        self.assertIs(self.detect(), False)
        self.desktop.unlink()
        self.assertIs(self.detect(), False)
        self.invoke("install", "-NoDesktopShortcut")
        self.assertFalse(self.desktop.exists())
        self.assertIs(self.saved("desktop_shortcut"), False)
        self.assertIs(self.detect(), False)
        # Checking the box again places it.
        self.invoke("install", "-DesktopShortcut")
        self.assertTrue(self.desktop.exists())
        self.assertIs(self.detect(), True)
        # No saved choice (as when it could not be written) while this installation's shortcut is still there: it
        # counts as chosen, so an update does not remove it either. Changed, it is no longer this installation's.
        settings = json.loads(self.settings.read_text("utf-8"))
        del settings["desktop_shortcut"]
        self.settings.write_text(json.dumps(settings), "utf-8")
        self.assertIs(self.detect(), True)
        original = self.desktop.read_bytes()
        self.desktop.write_bytes(b"user edited")
        self.assertIs(self.detect(), False)
        self.desktop.write_bytes(original)
        # An installation from before the option: no saved choice, no desktop shortcut, no digest in the record. It
        # counts as not chosen, so an update does not place one (the command line without options still does).
        record = json.loads(self.record.read_text("utf-8"))
        del record["shortcut_sha256"]
        self.record.write_text(json.dumps(record), "utf-8")
        self.assertIs(self.detect(), False)
        self.desktop.unlink()
        self.assertIs(self.detect(), False)
        self.assertIn("desktop_shortcut=false；不建桌面快捷方式", self.invoke("install", "-NoDesktopShortcut"))
        self.assertFalse(self.desktop.exists())
        self.assertIs(self.saved("desktop_shortcut"), False)
        # Uninstalled with the files kept: the choice stays, but -Detect finds no installation, so Setup asks again
        # as for a new one, checked. The command line keeps the saved choice.
        self.invoke("uninstall")
        self.assertIs(self.saved("desktop_shortcut"), False)
        info = json.loads(self.invoke("detect"))
        self.assertEqual((info["installed"], info["desktop_shortcut"]), (False, False))
        self.invoke("install")
        self.assertFalse(self.desktop.exists())
        self.assertIs(self.saved("desktop_shortcut"), False)

    def test_changed_or_restored_desktop_shortcut_is_the_users(self):
        self.invoke("install", "-WithoutTray")
        original = self.desktop.read_bytes()
        foreign = f"桌面上的 {self.desktop} 不属于本安装，不改动它"
        # Changed by the user: no longer this installation's, and counted as removed.
        self.desktop.write_bytes(b"user edited")
        self.assertIn(foreign, self.invoke("install"))
        self.assertEqual(self.desktop.read_bytes(), b"user edited")
        self.assertIs(self.saved("desktop_shortcut"), False)
        # Deleted, then restored from the Recycle Bin after an update: the same bytes, but the user's now.
        self.desktop.unlink()
        self.invoke("install")
        self.desktop.write_bytes(original)
        for options in ((), ("-NoDesktopShortcut",)):
            self.assertIn(foreign, self.invoke("install", *options))
            self.assertEqual(self.desktop.read_bytes(), original)
        self.invoke("uninstall")
        self.assertEqual(self.desktop.read_bytes(), original)

    def test_unusable_desktop_folder_does_not_fail_install(self):
        (self.fixture / "Desktop").write_bytes(b"not a folder")
        output = self.invoke("install", "-WithoutTray")
        self.assertIn("桌面快捷方式没有设好，安装照常继续", output)
        self.assertNotIn('"Delete"', output)  # The warning gives the real cause, not the temporary file's cleanup.
        for path in (self.link,):
            self.assertTrue(path.exists(), path)
        self.assertIs(self.saved("tray_enabled"), False)

    def test_unreadable_or_undeletable_desktop_shortcut_fails_nothing(self):
        self.invoke("install", "-WithoutTray")
        shortcut = self.desktop.read_bytes()
        digest = json.loads(self.record.read_text("utf-8"))["shortcut_sha256"]
        # Held open without sharing (or a cloud file offline): its owner cannot be checked, so it is left alone.
        for options in (("-Preview",), (), ("-NoDesktopShortcut",)):
            self.assertIn("读不了桌面上的", self.invoke("install", "-HoldDesktop", "None", *options))
        for action in ("enable", "disable"):
            self.invoke(action, "-HoldDesktop", "None")
        self.assertEqual(self.desktop.read_bytes(), shortcut)
        self.assertEqual(json.loads(self.record.read_text("utf-8"))["shortcut_sha256"], digest)
        self.assertIs(self.saved("desktop_shortcut"), True)
        self.assertIn("读不了桌面快捷方式", self.invoke("uninstall", "-HoldDesktop", "None"))
        for path in (self.link, self.task, self.scan):
            self.assertFalse(path.exists(), path)
        self.assertEqual(self.desktop.read_bytes(), shortcut)
        # The record keeps just this shortcut: uninstalling again removes it once it can be deleted.
        self.assertIn("没能删除桌面快捷方式", self.invoke("uninstall", "-HoldDesktop", "Read"))
        self.assertEqual(self.desktop.read_bytes(), shortcut)
        self.invoke("uninstall")
        self.assertFalse(self.desktop.exists())
        self.assertFalse(self.record.exists())

    def test_file_only_and_preview_leave_desktop_shortcut_and_choice_alone(self):
        self.invoke("install", "-WithoutTray")
        before = [path.read_bytes() for path in (self.desktop, self.record, self.settings)]
        self.assertIn(f"删除本安装的桌面快捷方式 {self.desktop}", self.invoke("install", "-Preview", "-NoDesktopShortcut"))
        file_only = (("-FileOnly", "-NoDesktopShortcut"), ("-FileOnly", "-DesktopShortcut", "-NoDesktopShortcut"))
        self.old_task("scan")
        # -NoTask refuses to update an installation that has a scan task; without one it installs the files.
        for options in file_only:
            self.assertIn("已有扫描任务", self.invoke("install", *options, expected=1))
        self.scan.unlink()
        for options in file_only:
            self.invoke("install", *options)
        self.assertEqual([path.read_bytes() for path in (self.desktop, self.record, self.settings)], before)
        self.desktop.unlink()
        self.assertIn("desktop_shortcut=false；不建桌面快捷方式", self.invoke("install", "-Preview"))
        self.invoke("install", "-FileOnly")
        self.assertFalse(self.desktop.exists())
        self.assertEqual([path.read_bytes() for path in (self.record, self.settings)], before[1:])

    def test_foreign_desktop_shortcut_is_left_alone_and_install_succeeds(self):
        self.desktop.parent.mkdir()
        self.desktop.write_bytes(b"someone else's shortcut")
        # Not recorded as this installation's, so it is not even read: an unreadable one changes nothing.
        for options in ((), ("-DesktopShortcut",), ("-NoDesktopShortcut",), ("-HoldDesktop", "None")):
            output = self.invoke("install", "-WithoutTray", *options)
            self.assertIn(f"桌面上的 {self.desktop} 不属于本安装，不改动它", output)
            self.assertEqual(self.desktop.read_bytes(), b"someone else's shortcut")
            self.assertTrue(self.link.exists())
        self.assertIn("保留不属于本安装或内容已改的桌面快捷方式", self.invoke("uninstall"))  # Warnings wrap.
        self.assertEqual(self.desktop.read_bytes(), b"someone else's shortcut")
        self.assertFalse(self.link.exists())

    def test_install_from_source_chooses_and_places_everything_in_the_install_dir(self):
        from swall.webui import _APP_ID
        self.from_source()
        output = self.invoke("install", "-FromSource", "-WithTray")
        snapshot, = self.calls(output, "--desktop")
        self.assertEqual(snapshot[-2:], [str(self.wall), "HEAD"])
        # Asked, saved and finished in the installation, never in the program's source.
        self.assert_folder(output, ("--tray-choice", "--shortcut-choice", "--shortcut-setting", "--tray-setting",
                                    "--finish"), self.wall)
        self.assertFalse((self.src / "data").exists())
        self.assertEqual((self.saved("tray_enabled"), self.saved("desktop_shortcut")), (True, True))
        # The snapshot stops this installation's tray under its lock: the script itself stops nothing.
        self.assertNotIn("停止本安装的托盘", output)
        self.assertNotIn("STOP ", output)
        start = self.read_link(self.link)
        self.assertEqual(self.read_link(self.desktop), start)
        self.assertEqual((Path(start["exe"]), start["id"]), (self.wall / "venv/Scripts/pythonw.exe", _APP_ID))
        digest = json.loads(self.record.read_text("utf-8"))["shortcut_sha256"]
        self.assertEqual(digest.lower(), hashlib.sha256(self.desktop.read_bytes()).hexdigest())
        self.assertTrue(self.startup.exists())
        self.assertFalse(self.scan.exists() or self.task.exists())

    def test_update_from_source_keeps_the_choices_saved_in_the_install_dir(self):
        self.from_source()
        self.invoke("install", "-FromSource", "-WithoutTray", "-NoDesktopShortcut")
        self.assertEqual((self.saved("tray_enabled"), self.saved("desktop_shortcut")), (False, False))
        # The source holds the opposite choices: an update has to go by the installation's.
        decoy = self.src / "data/settings.json"
        decoy.parent.mkdir()
        decoy.write_text(json.dumps({"tray_enabled": True, "desktop_shortcut": True}), "utf-8")
        output = self.invoke("install", "-FromSource")
        self.assertIn(f"SNAPSHOT {self.wall}", output)
        self.assert_folder(output, ("--tray-choice", "--shortcut-choice"), self.wall)
        self.assertIn("tray_enabled=off", output)
        self.assertFalse(self.desktop.exists())
        self.assertFalse(self.task.exists())
        self.assertTrue(self.link.exists())
        self.assertEqual((self.saved("tray_enabled"), self.saved("desktop_shortcut")), (False, False))
        self.assertEqual(json.loads(decoy.read_text("utf-8")), {"tray_enabled": True, "desktop_shortcut": True})

    def test_dry_run_from_source_previews_the_desktop_and_changes_nothing(self):
        self.from_source()
        output = self.invoke("install", "-FromSource", "-Preview", "-WithTray")
        self.assertIn(f"desktop_shortcut=true；在桌面建快捷方式 {self.desktop}",
                      output)
        # Stopping this installation's tray is only previewed.
        self.assertIn(f"停止本安装的托盘：{self.wall}", output)
        self.assertNotIn("STOP ", output)
        # The hint about replacing the venv is for an in-place re-registration, which this is not.
        self.assertNotIn("如需更换 venv", output)
        snapshot, = self.calls(output, "--dry-run")
        self.assertEqual(snapshot[-2:], [str(self.wall), "HEAD"])
        for option in ("--shortcut-setting", "--tray-setting", "--finish"):
            self.assertEqual(self.calls(output, option), [], option)
        for path in (self.wall, self.link, self.desktop, self.task, self.scan, self.src / "data"):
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

    def test_display_name_is_defined_once_for_both_shortcuts(self):
        helper = self.wall / "swall/tray/startup_windows.ps1"
        contents = helper.read_text("utf-8-sig")
        self.assertEqual(contents.count("'Dot Bridge'"), 1)
        helper.write_text(contents.replace("'Dot Bridge'", "'Renamed App'"), "utf-8-sig")
        self.invoke("install", "-WithoutTray")
        for folder in ("Programs", "Desktop"):
            self.assertEqual([path.name for path in (self.fixture / folder).iterdir()], ["Renamed App.lnk"])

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
        self.assertTrue(self.startup.exists())
        self.assertFalse(self.scan.exists())
        self.assertFalse(self.link.exists())
        self.invoke("disable")
        self.assertFalse(self.startup.exists())

    def test_setting_failure_restores_previous_task_and_ownership(self):
        self.assertIn("PROVISION close_review=1", self.invoke("install", "-WithoutTray"))
        self.invoke("enable", "-FailSetting", expected=1)
        self.assertFalse(self.startup.exists())
        self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], False)
        self.invoke("enable")
        original = self.startup.read_bytes()
        self.invoke("disable", "-FailSetting", expected=1)
        self.assertEqual(self.startup.read_bytes(), original)
        self.assertFalse(self.startup.with_suffix(".xml.running").exists())
        self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], True)
        self.invoke("disable")
        self.assertFalse(self.startup.exists())
        # Rolling the record back kept the desktop shortcut this installation's.
        self.invoke("uninstall")
        self.assertFalse(self.desktop.exists())

    def test_update_controls_and_uninstall_keep_files(self):
        self.invoke("install", "-WithoutTray")
        self.assertFalse(self.scan.exists())
        self.assertFalse(self.startup.exists())
        self.assertTrue(self.link.exists())
        self.invoke("install")
        self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], False)
        link = json.loads(self.invoke("link"))
        self.assertEqual(Path(link["exe"]), self.wall / "venv/Scripts/pythonw.exe")
        self.assertEqual(Path(link["cwd"]), self.wall)
        self.assertEqual(link["arguments"], f'-I "{self.wall / "main.py"}" open')
        self.assertEqual(Path(link["icon"].rsplit(",", 1)[0]), self.wall / "swall/web/app.ico")
        for action in ("enable", "install"):
            self.assertEqual(self.started(self.invoke(action)), [])      # only from the next sign-in on
            self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], True)
            shortcut = self.read_link(self.startup)
            self.assertEqual(shortcut["arguments"], f'-I "{self.wall / "main.py"}" tray --autostart')
            self.assertEqual(Path(shortcut["exe"]), self.wall / "venv/Scripts/pythonw.exe")
            self.assertEqual((self.wall / "data/startup.sha256").read_text().lower(),
                             hashlib.sha256(self.startup.read_bytes()).hexdigest())
            self.assertFalse(self.task.exists() or self.scan.exists())
        self.assertNotIn("STOP", self.invoke("disable"))                 # the tray that runs stays
        self.assertFalse(self.startup.exists())
        self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], False)
        self.assertTrue(self.link.exists())
        self.invoke("install", "-WithTray")
        preview = self.invoke("uninstall", "-Preview")
        self.assertIn("Dot Bridge.lnk", preview)
        self.assertIn(f"桌面快捷方式 {self.desktop}", preview)
        self.assertTrue(self.link.exists())
        self.assertTrue(self.desktop.exists())
        self.assertTrue(self.startup.exists())
        self.assertNotIn("STOP GroupchatSafetyWall-Tray", self.invoke("uninstall"))
        self.assertFalse(self.link.exists())
        self.assertFalse(self.desktop.exists())
        self.assertFalse(self.startup.exists())
        self.assertFalse(self.scan.exists())
        self.assertTrue((self.wall / "main.py").exists())
        # Files and the saved choice stay, so a reinstall brings the shortcut back.
        self.assertIs(self.saved("desktop_shortcut"), True)
        self.invoke("install")
        self.assertTrue(self.desktop.exists())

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
        self.assertNotIn("STOP GroupchatSafetyWall-Tray", self.invoke("install"))
        self.assertFalse(link.exists() or record.exists())
        self.assertTrue(self.link.is_file() and self.startup.is_file())
        self.assertTrue(json.loads(self.settings.read_text("utf-8"))["tray_enabled"])
        self.invoke("uninstall")
        self.assertFalse(self.link.exists() or self.startup.exists())

    def test_modified_legacy_shortcut_survives_upgrade(self):
        link, _ = self.legacy_desktop()
        link.write_bytes(b"another program")
        self.invoke("install", "-WithoutTray")
        self.assertTrue(self.link.exists())
        self.assertFalse(self.startup.exists())
        self.assertEqual(link.read_bytes(), b"another program")

    def test_uninstall_legacy_without_upgrade(self):
        link, record = self.legacy_desktop()
        self.invoke("uninstall")
        self.assertFalse(link.exists() or record.exists() or self.startup.exists())

    def test_uninstall_both_desktop_records(self):
        link, record = self.legacy_desktop(both=True)
        self.invoke("uninstall")
        self.assertFalse(link.exists() or record.exists() or self.startup.exists() or self.link.exists())

    def test_legacy_record_never_owns_the_desktop_shortcut(self):
        # A record under the previous name vouches only for its own entries. Even with the digest of the desktop
        # shortcut in it, neither uninstalling nor the upgrade (nor their previews) refreshes, deletes or counts
        # that shortcut as gone, and the upgrade does not carry the digest into the new record.
        _, record = self.legacy_desktop()
        self.assertRegex(json.loads(record.read_text("utf-8"))["shortcut_sha256"], "^[0-9A-Fa-f]{64}$")
        before = self.desktop.read_bytes()
        self.assertIn("保留不属于本安装或内容已改的桌面快捷方式", self.invoke("uninstall", "-Preview"))
        foreign = f"桌面上的 {self.desktop} 不属于本安装，不改动它"
        self.assertIn(foreign, self.invoke("install", "-Preview"))
        self.assertIn(foreign, self.invoke("install"))
        self.assertEqual(self.desktop.read_bytes(), before)
        self.assertEqual(json.loads(self.record.read_text("utf-8"))["shortcut_sha256"], "-")
        self.assertIs(self.saved("desktop_shortcut"), True)
        self.assertIn("保留不属于本安装或内容已改的桌面快捷方式", self.invoke("uninstall"))
        self.assertEqual(self.desktop.read_bytes(), before)

    def test_missing_main_still_removes_recorded_desktop(self):
        self.invoke("install", "-WithTray")
        (self.wall / "main.py").unlink()
        self.invoke("uninstall")
        for path in (self.task, self.link, self.desktop, self.scan):
            self.assertFalse(path.exists(), path)

    def test_corrupt_record_keeps_desktop_but_removes_scan_task(self):
        self.invoke("install", "-WithTray")
        (self.wall / "data/dotbridge-desktop.json").write_text("{", "ascii")
        self.assertIn("保留开始菜单入口、桌面快捷方式和托盘任务", self.invoke("uninstall"))
        self.assertTrue(self.startup.exists())
        self.assertTrue(self.link.exists())
        self.assertTrue(self.desktop.exists())
        self.assertFalse(self.scan.exists())

    def test_malformed_shortcut_digest_is_a_corrupt_record(self):
        self.invoke("install", "-WithoutTray")
        record = json.loads(self.record.read_text("utf-8"))
        self.record.write_text(json.dumps(dict(record, shortcut_sha256="not a digest")), "utf-8")
        self.assertIn("保留开始菜单入口、桌面快捷方式和托盘任务", self.invoke("uninstall"))
        self.assertTrue(self.link.exists())
        self.assertTrue(self.desktop.exists())

    def test_failed_refresh_keeps_previous_shortcuts_owned(self):
        self.invoke("install", "-WithoutTray")
        before = [path.read_bytes() for path in (self.link, self.desktop)]
        for path in (self.link, self.desktop):
            path.chmod(stat.S_IREAD)  # File.Replace refuses a read-only target.
        self.assertIn("没能换新", self.invoke("install"))
        self.assertEqual([path.read_bytes() for path in (self.link, self.desktop)], before)
        self.invoke("uninstall")
        self.assertFalse(self.link.exists())
        self.assertFalse(self.desktop.exists())

    def test_foreign_task_and_modified_link_survive_uninstall(self):
        self.invoke("install", "-WithTray")
        self.old_task("tray")
        self.task.write_text(self.task.read_text("utf-8").replace(' tray</Arguments>', ' scan</Arguments>'), "utf-8")
        self.link.write_bytes(b"user replacement")
        self.desktop.write_bytes(b"user replacement")
        self.invoke("uninstall")
        self.assertTrue(self.task.exists())
        self.assertEqual(self.link.read_bytes(), b"user replacement")
        self.assertEqual(self.desktop.read_bytes(), b"user replacement")

    def test_unregistered_task_is_preserved_even_if_its_action_matches(self):
        self.invoke("install", "-WithTray")
        self.old_task("tray")
        task = self.task.read_bytes()
        self.assertNotIn("STOP", self.invoke("disable"))
        self.assertFalse(self.task.exists())
        self.assertIs(json.loads(self.settings.read_text("utf-8"))["tray_enabled"], False)
        self.task.write_bytes(task)
        self.invoke("uninstall")
        self.assertEqual(self.task.read_bytes(), task)
        self.assertFalse(self.link.exists())
        self.assertFalse(self.desktop.exists())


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

    def sandbox_script(self, interactive=False):
        source = Path(__file__).resolve().parents[1]
        script = self.root / "uninstall_windows.ps1"
        # Sandbox accounts need not have shell folders. Always preview against fictional ones.
        shutil.copyfile(source / script.name, script)
        if interactive:   # as if run in a terminal: the prompts are answered by the harness (ANSWERS)
            script.write_text(script.read_text("utf-8-sig").replace(
                "    function Get-FullPath([string]$Path) {",
                "    $interactive = $true\n    function Get-FullPath([string]$Path) {", 1), "utf-8-sig")
        helper = self.root / "swall/tray/startup_windows.ps1"
        helper.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / "swall/tray/text_windows.ps1", helper.with_name("text_windows.ps1"))
        contents = (source / "swall/tray/startup_windows.ps1").read_text("utf-8-sig")
        for folder in ("Programs", "Desktop", "Startup"):
            contents = contents.replace(f"[Environment]::GetFolderPath('{folder}')",
                                        f"(Join-Path $env:FIXTURE '{folder}')")
        helper.write_text(contents, "utf-8-sig")
        return script

    def dry_run(self, mode, *, remove=False, probe=0, cleanup=0, expected=0, lang="zh", language="", culture="",
                script=None, answers="", fails=0):
        script = script or self.sandbox_script(interactive=bool(answers))
        harness = Path(__file__).parent / "fixtures/uninstall_dry_run.ps1"
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
             "-File", str(harness)],
            env=dict(os.environ, FIXTURE=str(self.root), SCRIPT=str(script), MODE=mode,
                     REMOVE=str(int(remove)), PROBE=str(probe), CLEANUP=str(cleanup),
                     DOTBRIDGE_LANG=lang, LANGUAGE_ARG=language, UICULTURE=culture, ANSWERS=answers,
                     FAREWELL_FAILS=str(fails)),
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
        output = self.dry_run("Leave")
        self.assertLess(output.index("保留开始菜单入口、桌面快捷方式和托盘任务"), output.index("farewell"))

    def test_notification_requires_working_interpreter(self):
        self.python.touch()
        output = self.dry_run("Leave", probe=103, expected=1)
        self.assertIn("Python 无法运行", output)
        self.assertNotIn("farewell", output)

    def test_one_question_with_two_answers_and_leaving_that_fails_asks_again(self):
        # In a terminal: leaving the group chats, or only reinstalling or moving (staying in the groups and telling
        # them is no answer any more). Leaving that cannot be pushed: try again, or uninstall without notifying;
        # anything else stops with nothing removed. Without a terminal it stops, as before.
        self.python.touch()

        def farewells(output):
            return [line for line in output.splitlines() if line.startswith("PY ") and " farewell --leave" in line]

        output = self.dry_run("", answers="2")
        self.assertIn("ASK 请输入 1 或 2", output)
        self.assertIn("只是重装或换电脑", output)
        self.assertNotIn("留在群里", output)
        self.assertIn("不通知群里。", output)
        self.assertEqual(farewells(output), [])
        self.assertIn("无效选择", self.dry_run("", answers="3", expected=1))
        self.assertEqual(len(farewells(self.dry_run("", answers="1"))), 1)
        for answers, fails, expected, calls in (("1", 1, 0, 2), ("1,2", 2, 0, 2), ("2", 5, 0, 1), ("x", 1, 1, 1)):
            with self.subTest(answers=answers, fails=fails):
                output = self.dry_run("Leave", answers=answers, fails=fails, expected=expected)
                self.assertEqual(len(farewells(output)), calls)
                self.assertEqual(output.count("退出群聊没有推送出去"), len(answers.split(",")))
                self.assertEqual("--unmerge-settings" in output, expected == 0)
                if expected:
                    self.assertIn("已取消，什么都没有删除", output)
        output = self.dry_run("Leave", fails=1, expected=1)
        self.assertIn("通知群里失败", output)
        self.assertNotIn("ASK", output)
        self.assertEqual(len(farewells(output)), 1)
        self.assertIn("非交互卸载请指定 -Leave（退出群聊）或 -NoNotify", self.dry_run("Stay", expected=1))   # no such switch

    def test_every_mode_cleans_up_the_settings_with_one_identity_rule(self):
        # Leaving and not notifying (the Apps entry) alike: the hooks go and BRIDGE_ME goes back as recorded, with no
        # option that changes it. A failure is a warning when the files stay.
        self.python.touch()
        for mode in ("Leave", "NoNotify"):
            with self.subTest(mode=mode):
                output = self.dry_run(mode, cleanup=1)
                calls = [line for line in output.splitlines() if line.startswith("PY ")]
                self.assertEqual(any("farewell" in line and "--dry-run" in line for line in calls), mode != "NoNotify")
                clean, = [line for line in calls if "--unmerge-settings" in line]
                self.assertIn("--dry-run", clean)
                self.assertNotIn("--drop-identity", clean)
                self.assertIn("请手动核对", output)
                self.assertNotIn("BRIDGE_ME", output)

    def test_settings_are_taken_back_before_the_folder_with_their_record_goes(self):
        # The record of BRIDGE_ME lives in data\: the cleanup runs first, and when it fails nothing is deleted.
        self.python.touch()
        output = self.dry_run("NoNotify", remove=True)
        self.assertLess(output.index("--unmerge-settings"), output.index("整个目录"))
        output = self.dry_run("NoNotify", remove=True, cleanup=1, expected=1)
        self.assertIn("没有删除安装目录", output)
        self.assertNotIn("整个目录", output)

    def test_without_python_the_record_of_bridge_me_is_shown_before_the_folder_goes(self):
        # The cleanup cannot run, so BRIDGE_ME is not taken back either: the warning says where its record is and what
        # to do, and prints it, since -RemoveFiles deletes it with the data folder. No record, nothing to say.
        record = self.root / "data/claude-identity.json"
        record.parent.mkdir()
        record.write_text(json.dumps({"folders": [{"folder": "work/chat", "before": "absent", "me": "bob"}]}), "utf-8")
        output = self.dry_run("NoNotify", remove=True, probe=103)
        self.assertIn("BRIDGE_ME 也没有收回", output)
        self.assertLess(output.index('"before": "absent"'), output.index("整个目录"))
        record.unlink()
        self.assertNotIn("BRIDGE_ME", self.dry_run("NoNotify", remove=True, probe=103))

    def test_a_folder_that_is_not_an_installation_has_no_settings_to_clean(self):
        # Only -NoNotify gets this far without an installation: no cleanup runs, and no warning about its Python.
        self.python.touch()
        self.assertIn("--unmerge-settings", self.dry_run("NoNotify"))
        (self.root / "installed_commit.txt").unlink()
        output = self.dry_run("NoNotify")
        self.assertIn("不是安装目录", output)
        self.assertNotIn("--unmerge-settings", output)
        self.assertNotRegex(output, r"Python\s+无法运行")

    def test_an_older_installed_helper_gives_way_to_the_one_beside_the_script(self):
        # The installed helper here only knows --unmerge-settings (no record of BRIDGE_ME): the newer one beside
        # this script cleans up instead; an installed one that keeps records is used as it is.
        # The script runs from a checkout of the source, next to its own (newer) helper, not from the install folder.
        self.python.touch()
        checkout = self.root.parent / (self.root.name + " checkout")
        checkout.mkdir()
        self.addCleanup(shutil.rmtree, checkout, True)
        script = checkout / "uninstall_windows.ps1"
        shutil.copyfile(self.sandbox_script(), script)
        shutil.copytree(self.root / "swall", checkout / "swall")
        source = Path(__file__).resolve().parents[1]
        shutil.copyfile(source / "install_snapshot.py", checkout / "install_snapshot.py")
        for installed, used in (("# --unmerge-settings", checkout / "install_snapshot.py"),
                                ("# --unmerge-settings claude-identity.json", self.root / "install_snapshot.py")):
            with self.subTest(installed=installed):
                (self.root / "install_snapshot.py").write_text(installed, "ascii")
                clean, = [line for line in self.dry_run("NoNotify", script=script).splitlines()
                          if "--unmerge-settings" in line]
                self.assertIn(f" {used} --unmerge-settings ", clean)

    def test_language_saved_in_the_install_comes_first_then_setup_then_windows(self):
        # The language the app shows (data\settings.json), then -Language (Setup passes its own), then DOTBRIDGE_LANG,
        # then the Windows display language, else English. The helpers it runs get the same one.
        self.python.touch()
        settings = self.root / "data/settings.json"
        settings.parent.mkdir()
        deleting = {"zh": "整个目录和本安装的 API 密钥", "en": "Deleting the whole", "ja": "フォルダー全体と"}
        for saved, language, lang, culture, chosen in (
                ('{"language": "ja"}', "zhCN", "en", "zh-CN", "ja"),
                ('\ufeff{"language": "en"}', "ja", "zh", "ja-JP", "en"),
                ('{"language": "zh"}', "", "", "en-US", "zh"),
                ('{"language": "fr"}', "ja", "zh", "en-US", "ja"),
                ('{"language": ["ja"]}', "en", "zh", "zh-CN", "en"),
                ("{", "zhCN", "en", "ja-JP", "zh"),
                ("{}", "", "ja", "en-US", "ja"),
                ("{}", "", "", "ja-JP", "ja"),
                ("{}", "", "", "zh-TW", "zh"),
                ("{}", "", "fr", "zh-CN", "en"),
                ("{}", "", "", "fr-FR", "en")):
            with self.subTest(saved=saved, language=language, lang=lang, culture=culture):
                settings.write_text(saved, "utf-8")
                output = self.dry_run("Leave", remove=True, lang=lang, language=language, culture=culture)
                self.assertIn(deleting[chosen], output)
                helpers = [line for line in output.splitlines() if line.startswith("PYLANG")]
                self.assertEqual(helpers, [f"PYLANG {chosen}"] * 3)  # the probe, farewell and the settings cleanup

    def test_dry_run_in_each_language_keeps_to_it(self):
        self.python.touch()
        cjk, kana = "[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]", "[\u3040-\u30ff]"
        for language in ("zhCN", "en", "ja"):
            for mode, remove, cleanup in (("Leave", True, 0), ("Leave", False, 1), ("NoNotify", True, 0)):
                with self.subTest(language=language, mode=mode):
                    output = self.dry_run(mode, remove=remove, cleanup=cleanup, lang="", language=language)
                    lines = [line for line in output.splitlines() if re.search(cjk, line)]
                    self.assertGreaterEqual(len(lines), 0 if language == "en" else 3, output)
                    if language == "en":
                        self.assertEqual(lines, [], output)
                        self.assertIn("Dry run", output)
                    for line in lines:
                        self.assertEqual(bool(re.search(kana, line)), language == "ja", line)

    def test_a_linked_data_folder_is_not_read_for_the_language(self):
        # The saved language comes from a plain data folder only: the same settings are read from a plain folder
        # (the control) but not through a junction.
        self.python.touch()
        deleting = {"zh": "整个目录和本安装的 API 密钥", "ja": "フォルダー全体と"}
        target = self.root / "elsewhere"
        target.mkdir()
        (target / "settings.json").write_text('{"language": "ja"}', "utf-8")
        shutil.copytree(target, self.root / "data")
        self.assertIn(deleting["ja"], self.dry_run("Leave", remove=True, lang="zh"))
        shutil.rmtree(self.root / "data")
        subprocess.run(["cmd", "/c", "mklink", "/J", str(self.root / "data"), str(target)], check=True,
                       capture_output=True)
        self.addCleanup(os.rmdir, self.root / "data")
        output = self.dry_run("Leave", remove=True, lang="zh")
        self.assertIn(deleting["zh"], output)
        self.assertNotIn(deleting["ja"], output)
