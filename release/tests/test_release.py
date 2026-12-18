"""From the repo root: python -m unittest discover -s release/tests -v"""
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import keys
import public_check
import release
from bridge_catalog import catalog


VERSION = "1.2.3-rc.1+build.07"
ZIP = f"dot-bridge-{VERSION}.zip"
GUIDE = "INSTALL-WITH-AI.md"


def scan(tree):
    files = {p.relative_to(tree).as_posix(): p.read_bytes() for p in tree.rglob("*") if p.is_file()}
    return public_check.check_files(files, (public_check.REPO / public_check.REVIEWS).read_bytes())


class PublicCheckTests(unittest.TestCase):
    def test_working_tree_is_public(self):
        self.assertEqual(public_check.scan_worktree(), [])

    def test_cli_rejects_a_tracked_leak_but_skips_untracked_files(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(public_check, "REPO", Path(folder)):
            repo = Path(folder)
            reviews = repo / public_check.REVIEWS
            reviews.parent.mkdir()
            reviews.touch()
            public_check.git("init", "-q")
            public_check.git("add", public_check.REVIEWS)
            (repo / "new.md").write_bytes(b"AI" b"-GC")
            self.assertEqual(public_check.scan_worktree(), [])
            self.assertEqual(len(public_check.scan_worktree(include_untracked=True)), 1)
            public_check.git("add", "new.md")
            with patch.object(sys, "argv", ["public_check.py"]), patch("builtins.print"):
                self.assertEqual(public_check.main(), 1)

    def test_review_requires_exact_digest_and_path(self):
        data = b"\xff\x01"
        reviews = (hashlib.sha256(data).hexdigest() + "  dir/icon.ico\n").encode()
        files = {"dir/icon.ico": data, "icon.ico": data}
        self.assertEqual(public_check.check_files(files, reviews), ["icon.ico: unreviewed binary"])
        self.assertTrue(public_check.check_files({"dir/icon.ico": data + b"x"}, reviews))

    def test_filename_and_same_line_as_allowed_sample(self):
        denied = "AI" "-gc"
        files = {denied + ".md": b"", "tests/test_toolrun.py": (public_check.SAMPLE_EMAIL + " " + denied).encode()}
        self.assertEqual(len(public_check.check_files(files, b"")), 2)


class BridgeCatalogTests(unittest.TestCase):
    def test_append_check_and_rollover(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            template = root / "bridge-template"
            path = root / "swall/bridge_templates.json"
            template.mkdir()
            path.parent.mkdir()
            (template / "TEMPLATE.md").write_bytes(b"example")
            for major, minor in ((1, 0), (1, 1), (2, 0), (2, 1), (3, 0)):
                (template / "VERSION").write_bytes(f"{major}\n".encode())
                data = f"release {major}.{minor}\n".encode()
                (template / "PROTOCOL.md").write_bytes(data)
                with self.assertRaises(SystemExit):
                    catalog(root)
                catalog(root, "notes")
                catalog(root)
                rows = json.loads(path.read_bytes())
                self.assertEqual(rows[-1], dict(major=major, minor=minor, notes="notes", sha256={
                    "PROTOCOL.md": hashlib.sha256(data).hexdigest(),
                    "TEMPLATE.md": hashlib.sha256(b"example").hexdigest()}))
            self.assertEqual([(r["major"], r["minor"]) for r in rows], [(2, 0), (2, 1), (3, 0)])


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        repo = cls.root / "fixture"
        repo.mkdir()

        # Build a temporary Git tree, including new development files before staging.
        files = public_check.working_files(include_untracked=True)
        cls.selected = release.selected(files)
        for name in set(cls.selected) | {n for n in files if n.startswith(("release/", "docs/specs/"))}:
            dest = repo / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(files[name])
        (repo / "development.md").write_bytes(b"excluded")

        def git(*args):
            return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.PIPE).strip()

        git("init", "-q")
        git("add", "-f", "--", ".")
        cls.tree = git("write-tree").decode("ascii")
        fixture = patch.object(public_check, "REPO", repo)
        fixture.start()
        cls.addClassCleanup(fixture.stop)
        cls.out = cls.root / "first"
        with redirect_stderr(io.StringIO()) as warnings:
            release.main([cls.tree, str(cls.out), "--version", VERSION])
        cls.warnings = warnings.getvalue()
        cls.data = (cls.out / ZIP).read_bytes()
        cls.digest = hashlib.sha256(cls.data).hexdigest()

    def test_reproducible_archive_and_unix_modes(self):
        other = self.root / "second"
        release.main([self.tree, str(other), "--version", VERSION])
        self.assertEqual(self.data, (other / ZIP).read_bytes())
        with zipfile.ZipFile(self.out / ZIP) as archive:
            self.assertEqual(archive.namelist(), sorted([*self.selected, "swall/VERSION", "swall/update_snapshot.json"]))
            for entry in archive.infolist():
                self.assertEqual(entry.date_time, (1980, 1, 1, 0, 0, 0))
            for name in ("install_mac.sh", "uninstall_mac.sh"):
                entry = archive.getinfo(name)
                self.assertEqual(entry.create_system, 3)
                self.assertEqual(stat.S_IMODE(entry.external_attr >> 16), 0o755)
            self.assertEqual(archive.getinfo("README.md").external_attr >> 16 & 0o111, 0)

    def test_release_checks_archived_template(self):
        prepare = release.prepare_package

        def stale(files, tree):
            prepare(files, tree)
            (tree / "bridge-template/TEMPLATE.md").write_bytes(b"changed")

        with patch.object(release, "prepare_package", stale), self.assertRaisesRegex(SystemExit, "bridge_templates"):
            release.main([self.tree, str(self.root / "stale"), "--version", VERSION])

    def test_release_attachments(self):
        self.assertEqual({p.name for p in self.out.iterdir()}, {ZIP, ZIP + ".sha256", GUIDE, "RELEASE-NOTES.md", "release.json"})
        self.assertEqual((self.out / (ZIP + ".sha256")).read_bytes(),
                         f"{self.digest}  {ZIP}\n".encode("ascii"))
        guide = (self.out / GUIDE).read_text("utf-8")
        self.assertNotRegex(guide, r"\{\{|\}\}")
        self.assertEqual(guide.count("```text"), 3)
        for lang in ("zh", "en", "ja"):
            with self.subTest(lang=lang):
                block = guide.split(f"## {lang}\n")[1].split("```text\n")[1].split("```")[0]
                self.assertIn(f"https://github.com/ProjectUta/dot-bridge/releases/download/v{VERSION}/{ZIP}", block)
                self.assertEqual(block.count(self.digest), 2)
                self.assertIn("Get-FileHash", block)
                self.assertIn("shasum -a 256 -c -", block)
                self.assertIn(r"powershell -ExecutionPolicy Bypass -File .\install_windows.ps1", block)
                self.assertIn("bash install_mac.sh", block)

                self.assertEqual(re.findall(r"^(\d)\. ", block, re.M), list("1234567"))
                for token in ("-Detect", "--detect", "commit", "%LOCALAPPDATA%", "~/groupchat-safety-wall",
                              "(claude)", "(codex)", "(agy)", "(none)", "-InstallDir", "--install-dir",
                              "-Backend", "--backend", "-Tray", "-NoTray", "--tray", "--no-tray",
                              "-InstallPython", "-NonInteractive", "-OpenWizard", "--open-wizard", "PATH", "exe", "SAFETY_WALL_PYTHON", "api-openai", "api-anthropic", "api-gemini"):
                    self.assertIn(token, block)
                steps = re.split(r"(?m)^\d\. ", block)
                for step, token in enumerate({
                    "zh": ["每次只问一个问题", "核对", "在原位置升级", "先跳过", "登录时", "明确确认", "立即停止", "安装引导窗口"],
                    "en": ["one question at a time", "verify", "Upgrade in place", "skip for now", "sign-in",
                           "explicit confirmation", "stop immediately", "setup wizard"],
                    "ja": ["一度に一つだけ", "照合", "同じ場所で", "スキップ", "ログイン時", "承認", "中止", "ウィザード"],
                }[lang]):
                    self.assertIn(token, steps[step])

    def check_release_notes(self, folder, *, setup):
        notes = (folder / "RELEASE-NOTES.md").read_text("utf-8")
        self.assertEqual(re.findall(r"^## (.+)$", notes, re.M), ["中文", "English", "日本語"])
        sections = re.split(r"^## .+\n", notes, flags=re.M)[1:]
        assets = sorted(p for p in folder.iterdir() if p.name not in ("RELEASE-NOTES.md", "release.json"))
        rows = [f"| [{p.name}]({release.DOWNLOAD}/v{VERSION}/{p.name}) | "
                f"`{hashlib.sha256(p.read_bytes()).hexdigest()}` |" for p in assets]
        blocks = re.findall(r"^```.+?^```", sections[0], re.M | re.S)
        self.assertEqual(len(blocks), 3 if setup else 2)
        for section in sections:
            self.assertEqual(re.findall(r"^\| \[.+$", section, re.M), rows)
            self.assertEqual(re.findall(r"^```.+?^```", section, re.M | re.S), blocks)
            self.assertEqual("SmartScreen" in section, setup)
            self.assertIn(f"]({release.DOWNLOAD}/v{VERSION}/{GUIDE})", section)
            self.assertNotIn("latest", section)

    def test_unsigned_manifest(self):
        self.assertIn("UNSIGNED", self.warnings)
        manifest = json.loads((self.out / "release.json").read_bytes())
        self.assertTrue(manifest["unsigned"])
        self.assertEqual(manifest["version"], VERSION)
        self.assertIsNone(manifest["min_upgrade_from"])
        self.assertRegex(manifest["published"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(set(manifest["notes"]), {"zh", "en", "ja"})
        self.assertEqual(set(manifest["assets"]), {ZIP, GUIDE})
        with zipfile.ZipFile(self.out / ZIP) as archive:
            expected = {name: hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist()}
            self.assertEqual(manifest["files"], expected)
            expected.pop("swall/update_snapshot.json")
            self.assertEqual(json.loads(archive.read("swall/update_snapshot.json")), expected)

    def test_notes_and_key_input(self):
        with self.assertRaises(SystemExit):
            release.note_sections("## zh\n内容\n## en\nNotes")
        key = self.root / "unused.pem"
        with patch("getpass.getpass", side_effect=["one", "two"]), self.assertRaises(SystemExit):
            keys.generate(key, passphrase=True)
        self.assertFalse(key.exists())
        key.write_bytes(b"invalid")
        with patch("getpass.getpass") as prompt, self.assertRaises(SystemExit):
            keys.sign(key, b"example")
        prompt.assert_not_called()

    def test_signed_release(self):
        from swall.updates import verify_manifest
        key = self.root / "throwaway.pem"
        notes = self.root / "custom.md"
        notes.write_bytes("## zh\n你好\n## en\nHi\n## ja\nこんにちは\n".encode())
        out = self.root / "signed"
        with patch("getpass.getpass", return_value=os.urandom(16).hex()) as prompt, redirect_stdout(io.StringIO()):
            keys.generate(key, passphrase=True)
            release.main([self.tree, str(out), "--version", "1.0.0", "--notes-file", str(notes),
                          "--min-upgrade-from", "0.10.0", "--sign-key", str(key)])
        self.assertEqual(prompt.call_count, 3)
        self.assertIn(b"ENCRYPTED PRIVATE KEY", key.read_bytes())
        public = json.loads(key.with_suffix(".pub").read_bytes())
        raw = (out / "release.json").read_bytes()
        sig = (out / "release.json.sig").read_bytes()
        result = verify_manifest(raw, sig, [public])
        self.assertEqual(result["notes"], dict(zh="你好", en="Hi", ja="こんにちは"))
        self.assertEqual(result["min_upgrade_from"], "0.10.0")
        with self.assertRaises(ValueError):
            verify_manifest(raw + b" ", sig, [public])

    def test_unencrypted_key_signs_without_prompt(self):
        from swall.updates import verify_manifest
        key = self.root / "plain.pem"
        with patch("getpass.getpass") as prompt, redirect_stdout(io.StringIO()):
            keys.generate(key)
            signed = keys.sign(key, b"example")
        prompt.assert_not_called()
        self.assertTrue(key.read_bytes().startswith(b"-----BEGIN PRIVATE KEY-----"))
        public = json.loads(key.with_suffix(".pub").read_bytes())
        self.assertEqual(signed["key_id"], public["key_id"])
        with self.assertRaises(SystemExit):
            keys.generate(Path(release.__file__).parent / "inside.pem")

    def test_zip_only_notes(self):
        self.check_release_notes(self.out, setup=False)

    def test_setup_is_per_user_and_delegates_install_and_removal(self):
        setup = Path(release.__file__).parent / "setup"
        iss = (setup / "DotBridge.iss").read_text("utf-8-sig")
        wrapper = (setup / "run-setup.ps1").read_text("utf-8-sig")
        for token in ("PrivilegesRequired=lowest", "ChineseSimplified.isl", "Default.isl", "Japanese.isl",
                      "UninstallDisplayName=Dot Bridge", "uninstall_windows.ps1", "MB_DEFBUTTON2", "-RemoveFiles",
                      "-Detect", "-InstallDir", "-Backend", "-Tray", "-NoTray", "SW_HIDE", "LogFile",
                      "ReadOnly := True", "启动 Dot Bridge", "--launch", "DotBridgeRoot", "CompareText(Current, Root)", "Open log",
                      "Retry", "ExecAndLogOutput", "Progress.SetText", "AllowDowngrade", "{#Bundle}"):
            self.assertIn(token, iss)
        self.assertIn("{param:UPDATEFROM|}", iss)
        self.assertIn("CompareText(ExpectedRoot, Lines[1])", iss)
        self.assertIn("AfterInstall: InstallPayload", iss)
        self.assertLess(iss.index("procedure InstallPayload;"), iss.index("RunInstaller(Args, Lines)"))
        self.assertIn("CompareText(Bound, InstallPath(''))", iss)
        self.assertIn("PayloadInstalled and not Finished", iss)
        self.assertIn("Backend := Lines[2];", iss)
        # Setup's language reaches the installer both when detecting and when installing.
        self.assertIn("RunInstaller('-Detect -Language ' + ActiveLanguage, Lines)", iss)
        self.assertIn("Args := '-InstallDir \"' + InstallPath('') + '\" -Language ' + ActiveLanguage;", iss)
        self.assertRegex(iss, r"if \(not Upgrade\) or \(\(Backend <> ''\) and \(Backend <> 'none'\)\) then begin\s+"
                              r"Args := Args \+ ' -Backend ' \+ Backend;\s+"
                              r"if PendingChoice then Args := Args \+ ' -PendingChoice';\s+end;")
        for token in ("install_windows.ps1", "-Detect", "-InstallDir", "-Backend", "-Tray", "-NoTray",
                      "-InstallPython", "-NonInteractive", "StandardOutput", "StandardError", "-Language",
                      "$child.ExitCode -eq 3"):
            self.assertIn(token, wrapper)
        # The self-test failure is recognised by its exit code, not by text that changes with the language.
        self.assertIsNone(re.search(r"[\u4e00-\u9fff]", wrapper))
        # The desktop shortcut option: checked for a new installation, otherwise what -Detect reports. A silent
        # in-app update shows no pages and passes these initial values, so it never adds one unasked.
        self.assertIn("Options.Add(CustomMessage('DesktopShortcut'));", iss)
        self.assertIn("if GetArrayLength(Lines) < 9 then", iss)
        self.assertIn("Options.Values[1] := (not Upgrade) or (Lines[8] = '1');", iss)
        self.assertIn("if Options.Values[1] then Args := Args + ' -DesktopShortcut' else "
                      "Args := Args + ' -NoDesktopShortcut';", iss)
        # English comes first: Setup uses the first language when the system's matches none, and a new
        # installation saves Setup's language for the app, so the fallback is English as in the app.
        languages = iss.split("[Languages]", 1)[1].split("\n[", 1)[0]
        self.assertEqual(re.findall(r'^Name: "(\w+)"', languages, re.M), ["en", "zhCN", "ja"])
        # Every option and message has its Chinese, English and Japanese text.
        messages = iss.split("[CustomMessages]", 1)[1].split("\n[", 1)[0]
        names = {}
        for language, name in re.findall(r"^(\w+)\.(\w+)=.+$", messages, re.M):
            names.setdefault(language, set()).add(name)
        self.assertEqual(sorted(names), ["en", "ja", "zhCN"])
        self.assertEqual(names["en"], names["zhCN"])
        self.assertEqual(names["en"], names["ja"])
        self.assertIn("DesktopShortcut", names["en"])
        self.assertIn("SPDX-License-Identifier", (setup / "ChineseSimplified.isl").read_text("utf-8-sig"))
        self.assertFalse(any(p.endswith((".isl", ".iss", "run-setup.ps1")) for p in self.selected))

    def test_setup_exe_uses_exact_release_zip_and_writes_checksum(self):
        out = self.root / "with setup"
        fake = self.root / "fake iscc.py"
        fake.write_text("""import sys
from pathlib import Path
version, bundle, output, name, source = sys.argv[1:]
assert version == '/DAppVersion=' + name.split('Setup-')[1]
assert Path(source).name == 'DotBridge.iss' and Path(source).exists()
assert bundle.startswith('/DBundle=') and output.startswith('/O') and name.startswith('/F')
(Path(output[2:]) / (name[2:] + '.exe')).write_bytes(b'MZ' + Path(bundle[9:]).read_bytes())
""", "utf-8")
        if os.name == "nt":
            compiler = self.root / "ISCC.cmd"
            compiler.write_text(f'@"{sys.executable}" "{fake}" %*\n', "utf-8")
        else:
            compiler = self.root / "ISCC"
            compiler.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake}" "$@"\n', "utf-8")
            compiler.chmod(0o755)
        release.main([self.tree, str(out), "--version", VERSION, "--setup-exe", str(compiler)])
        self.check_release_notes(out, setup=True)
        name = f"DotBridge-Setup-{VERSION}.exe"
        self.assertEqual((out / name).read_bytes(), b"MZ" + self.data)
        digest = hashlib.sha256(b"MZ" + self.data).hexdigest()
        self.assertEqual((out / (name + ".sha256")).read_bytes(), f"{digest}  {name}\n".encode())
        manifest = json.loads((out / "release.json").read_bytes())
        self.assertEqual(manifest["assets"][name], dict(sha256=digest, size=(out / name).stat().st_size))
        notes = (out / "RELEASE-NOTES.md").read_text("utf-8")
        self.assertNotIn("latest", notes)
        for text in ("SmartScreen", "unsigned", "Sage", name, digest, GUIDE, self.digest,
                     f"tag=v{VERSION}", f"$tag = 'v{VERSION}'", "install_windows.ps1", "install_mac.sh"):
            self.assertIn(text, notes)
        for path in out.iterdir():
            if path.name not in ("RELEASE-NOTES.md", "release.json"):
                self.assertIn(hashlib.sha256(path.read_bytes()).hexdigest(), notes)
        for path in self.out.iterdir():
            if path.name in ("RELEASE-NOTES.md", "release.json"):
                continue
            self.assertEqual(path.read_bytes(), (out / path.name).read_bytes())

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_hidden_runner_detection_arguments_and_failure_log(self):
        folder = self.root / "setup tmp"
        folder.mkdir()
        wrapper = Path(release.__file__).parent / "setup/run-setup.ps1"
        shutil.copy(wrapper, folder)
        target = folder / "目录 with spaces & punctuation"
        log = folder / "output.log"
        reply = folder / "result.txt"
        with zipfile.ZipFile(folder / "release.zip", "w") as bundle:
            bundle.writestr("swall/VERSION", "1.9.0")
            bundle.writestr("swall/runtime_manifest.json", (public_check.REPO / "swall/runtime_manifest.json").read_bytes())
            bundle.writestr("install_windows.ps1", r"""
param([switch]$Detect, $InstallDir, $Backend, [switch]$Tray, [switch]$NoTray, [switch]$DesktopShortcut,
      [switch]$NoDesktopShortcut, [switch]$InstallPython, [switch]$PendingChoice, [string]$Language)
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
if ($Detect) {
    $info = @{version="1.10.0";installed=($env:TEST_FRESH -ne '1');dir='C:\中文 folder';commit='';
              backend=$env:TEST_BACKEND;pending=(!$env:TEST_BACKEND);tray=$false}
    if ($env:TEST_DESKTOP) { $info.desktop_shortcut = $env:TEST_DESKTOP -eq '1' }
    if ($Language) { [Console]::Error.WriteLine("Language=[$Language]") }
    $info | ConvertTo-Json -Compress
    exit 0
}
Write-Output "$InstallDir $Backend $Tray $NoTray $InstallPython"
Write-Output "Bound=$($PSBoundParameters.ContainsKey('Backend')) Backend=[$Backend] Pending=$PendingChoice"
Write-Output "Desktop=$DesktopShortcut NoDesktop=$NoDesktopShortcut"
Write-Output "Language=[$Language] LanguageBound=$($PSBoundParameters.ContainsKey('Language'))"
if ($env:TEST_EXIT) {
    1..20 | ForEach-Object { Write-Output ('check {0:D2}' -f $_) }
    [Console]::Error.WriteLine($env:TEST_REASON)
    exit ([int]$env:TEST_EXIT)
}
if ($NoTray) { [Console]::Error.WriteLine('测试失败'); [Console]::Error.WriteLine('https://example.invalid/help'); exit 9 }
""".encode("utf-8-sig"))

        def run(*args, backend="none", fresh=False, desktop="0", **extra):
            return subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                                   "Bypass", "-File", str(folder / wrapper.name), "-LogFile", str(log), *args],
                                  env=dict(os.environ, TEST_BACKEND=backend, TEST_FRESH=str(int(fresh)),
                                           TEST_DESKTOP=desktop, **extra),
                                  capture_output=True, timeout=30).returncode

        self.assertEqual(run("-Detect"), 0)
        self.assertEqual(run("-Detect"), 0)  # Retry reuses a complete payload.
        self.assertIn("1.10.0 -> 1.9.0", reply.read_text("utf-8-sig"))
        self.assertIn("github.com/astral-sh/python-build-standalone", reply.read_text("utf-8-sig"))
        self.assertEqual(reply.read_text("utf-8-sig").splitlines()[:4], ["1", r"C:\中文 folder", "none", "0"])
        # The desktop shortcut choice comes last, after the downgrade line, which may be empty.
        for desktop in ("1", "0"):
            self.assertEqual(run("-Detect", desktop=desktop), 0)
            self.assertEqual(reply.read_text("utf-8-sig").splitlines()[7:], ["1.10.0 -> 1.9.0", desktop])
        version = folder / "payload/swall/VERSION"
        version.write_text("1.10.0", "ascii")
        self.assertEqual(run("-Detect", desktop="1"), 0)
        self.assertEqual(reply.read_text("utf-8-sig").splitlines()[7:], ["", "1"])
        version.write_text("1.9.0", "ascii")
        self.assertEqual(run("-Detect", desktop=""), 1)  # A -Detect without the choice is from another build.
        self.assertIn("Invalid -Detect result", reply.read_text("utf-8-sig"))
        for fresh, backend, reported, flags, expected in (
                (False, "claude", "claude", ["-Backend", "claude"], "Bound=True Backend=[claude] Pending=False"),
                (False, "", "", [], "Bound=False Backend=[] Pending=False"),
                (True, "", "none", ["-Backend", "none", "-PendingChoice"], "Bound=True Backend=[none] Pending=True")):
            with self.subTest(fresh=fresh, backend=backend):
                self.assertEqual(run("-Detect", backend=backend, fresh=fresh), 0)
                lines = reply.read_text("utf-8-sig").splitlines()
                self.assertEqual((lines[0], lines[2], lines[6]), (str(int(not fresh)), reported, str(int(not backend))))
                self.assertEqual(run("-InstallDir", str(target), *flags, "-Tray", "-DesktopShortcut"), 0)
                self.assertIn(expected, log.read_text("utf-8-sig"))
        args = ["-InstallDir", str(target), "-Backend", "none"]
        self.assertEqual(run(*args, "-Tray", "-NoDesktopShortcut"), 0)
        self.assertIn("Desktop=False NoDesktop=True", log.read_text("utf-8-sig"))
        self.assertEqual(run(*args, "-Tray", "-DesktopShortcut"), 0)
        self.assertIn("Desktop=True NoDesktop=False", log.read_text("utf-8-sig"))
        # Setup always states the desktop choice, exactly once, like the tray choice.
        for flags in ((), ("-DesktopShortcut", "-NoDesktopShortcut")):
            started = log.read_text("utf-8-sig").count("Desktop=")
            self.assertEqual(run(*args, "-Tray", *flags), 1)
            self.assertIn("Invalid installer arguments", reply.read_text("utf-8-sig"))
            self.assertEqual(log.read_text("utf-8-sig").count("Desktop="), started)
        self.assertEqual(run(*args, "-NoTray", "-NoDesktopShortcut"), 1)
        self.assertIn("测试失败", reply.read_text("utf-8-sig"))
        self.assertIn("https://example.invalid/help", reply.read_text("utf-8-sig"))
        output = log.read_text("utf-8-sig")
        self.assertIn(f"{target} none True False True", output)
        self.assertIn(f"{target} none False True True", output)
        self.assertIn("测试失败", output)
        self.assertIn("Language=[] LanguageBound=False", output)

        # Setup's language is passed on as given, when detecting and when installing; anything but letters is refused.
        for language in ("zhCN", "en", "ja"):
            with self.subTest(language=language):
                self.assertEqual(run("-Detect", "-Language", language), 0)
                self.assertEqual(reply.read_text("utf-8-sig").splitlines()[4], f"Language=[{language}]")
                self.assertEqual(run(*args, "-Tray", "-DesktopShortcut", "-Language", language), 0)
                self.assertIn(f"Language=[{language}] LanguageBound=True", log.read_text("utf-8-sig"))
        self.assertEqual(run("-Detect"), 0)
        self.assertEqual(reply.read_text("utf-8-sig").splitlines()[4], "")
        for language in ("en -Backend codex", 'ja"', "zh-CN"):
            with self.subTest(language=language):
                started = log.read_text("utf-8-sig").count("LanguageBound=")
                self.assertEqual(run(*args, "-Tray", "-DesktopShortcut", "-Language", language), 1)
                self.assertIn("Invalid installer arguments", reply.read_text("utf-8-sig"))
                self.assertEqual(log.read_text("utf-8-sig").count("LanguageBound="), started)

        # Exit code 3 (the self-test failed) adds the last lines the self-test printed, whatever the language of
        # the message; any other failure gives the message alone, even one that mentions the self-test.
        for code, reason, shown in (
                ("3", "Self-test failed (exit 1). See above.", True),
                ("3", "自己テスト失敗（終了コード 1）。上の出力を確認してください。", True),
                ("3", "安装自检失败，请查看上方输出（退出码 1）。", True),
                ("9", "安装自检失败，请查看上方输出（退出码 1）。", False),
                ("1", "Self-test failed (exit 1). See above.", False)):
            with self.subTest(code=code, reason=reason):
                self.assertEqual(run(*args, "-Tray", "-DesktopShortcut", TEST_EXIT=code, TEST_REASON=reason), 1)
                text = reply.read_text("utf-8-sig")
                self.assertTrue(text.startswith(f"[{code}] "))
                self.assertIn(reason, text)
                self.assertEqual("check 10" in text and "check 20" in text, shown)
                self.assertNotIn("check 09", text)

    def test_package_is_clean_and_readme_starts_with_release(self):
        tree = self.root / "extracted"
        with zipfile.ZipFile(self.out / ZIP) as archive:
            archive.extractall(tree)
        self.assertEqual(scan(tree), [])
        for name in ("README.md", "README.en.md", "README.ja.md"):
            self.assertTrue((tree / name).is_file(), name)
        self.assertIn("swall/web/v2/dotbridge.css", self.selected)
        self.assertIn("docs/icon/dotbridge-vase.json", self.selected)
        self.assertFalse(any(n.startswith(("release/", "docs/specs/")) for n in self.selected))
        self.assertTrue(set(self.selected).isdisjoint({"development.md", "AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md"}))
        self.assertNotIn("{{", (tree / GUIDE).read_text("utf-8"))
        self.assertIn(f"/v{VERSION}/{GUIDE}", (tree / GUIDE).read_text("utf-8"))
        self.assertEqual((tree / "swall/VERSION").read_text().strip(), VERSION)
        self.assertIn("tests/fixtures/runtime-digests.txt", self.selected)
        readme = (tree / "README.md").read_text("utf-8").split("git clone")[0]
        self.assertIn("releases/latest/download/INSTALL-WITH-AI.md", readme)
        self.assertIn("更多信息 → 仍要运行", readme)
        self.assertLess(readme.index("DotBridge-Setup-"), readme.index("Get-FileHash"))
        self.assertLess(readme.index("bash install_mac.sh"), readme.index(GUIDE))
        for check, extract, install in (("Get-FileHash", "Expand-Archive", "install_windows.ps1"),
                                        ("shasum -a 256 -c", "unzip", "bash install_mac.sh")):
            self.assertLess(readme.index(check), readme.index(extract))
            self.assertLess(readme.index(extract), readme.index(install))

    def test_invalid_versions_never_build(self):
        with patch.object(release, "snapshot") as build, redirect_stderr(io.StringIO()):
            for version in ("", "v1.2.3", "1.2", "01.2.3", "1.2.3-01", "1.2.3+a..b", "1.2.3/dir"):
                with self.subTest(version=version), self.assertRaises(SystemExit):
                    release.main([self.tree, str(self.root / "invalid"), "--version", version])
            build.assert_not_called()

    def test_bundle_allowance_is_limited_to_the_release_identifier(self):
        tree = self.root / "bundle-ids"
        tree.mkdir()
        base = "com.rabbi" "tdobi.groupchatsafetywall"
        (tree / "identifiers.txt").write_text(
            f"{base}\n{base}.dotbridge\n{base}.other\n{base}.dotbridge.extra\n", encoding="utf-8")
        self.assertEqual([hit.split(":")[1] for hit in scan(tree)], ["3", "4"])

    def test_noreply_exceptions_are_exact_and_path_specific(self):
        tree = self.root / "addresses"
        tree.mkdir()
        sample = public_check.SAMPLE_EMAIL
        (tree / "other.md").write_text(sample, encoding="utf-8")
        for name, literal in public_check.REVIEWED_NOREPLY.items():
            path = tree / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(f'{literal} {sample.replace("42+", "43+")}\n', encoding="utf-8")
        hits = scan(tree)
        self.assertEqual({hit.split(":")[0] for hit in hits},
                         {"other.md", "swall/identity.py", "docs/API-client-v2.md", "tests/test_toolrun.py"})

    def test_leak_outside_manifest_in_selected_tree_blocks_release(self):
        path = public_check.REPO / "development.md"
        path.write_bytes(b"AI" b"-GC")
        try:
            public_check.git("add", path.name)
            tree = public_check.git("write-tree").decode().strip()
        finally:
            path.write_bytes(b"excluded")
            public_check.git("add", path.name)
        out = self.root / "blocked-tree"
        with self.assertRaisesRegex(SystemExit, "development.md"):
            release.main([tree, str(out), "--version", VERSION])
        self.assertFalse(out.exists())

    def test_dirty_files_cannot_change_the_release(self):
        readme = public_check.REPO / "README.md"
        manifest = public_check.REPO / release.MANIFEST
        original = readme.read_bytes(), manifest.read_bytes()
        try:
            readme.write_bytes(b"unstaged")
            manifest.write_bytes(b"development.md")
            out = self.root / "dirty"
            release.main([self.tree, str(out), "--version", VERSION])
            self.assertEqual((out / ZIP).read_bytes(), self.data)
        finally:
            readme.write_bytes(original[0])
            manifest.write_bytes(original[1])

    def test_scan_failure_stops_publication(self):
        out = self.root / "blocked"
        with patch.object(public_check, "scan_worktree", return_value=["hit"]), self.assertRaisesRegex(SystemExit, "deny scan"):
            release.main([self.tree, str(out), "--version", "1.2.3"])
        self.assertFalse(out.exists())
        with self.assertRaisesRegex(SystemExit, "attachments failed"):
            release.main([self.tree, str(out), "--version", "1.2.3-AI" "-GC"])
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
