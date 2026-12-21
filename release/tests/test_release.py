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
ZIP = f"dot-bridge-windows-{VERSION}.zip"
MAC_ZIP = f"dot-bridge-{VERSION}.zip"
GUIDE = "INSTALL-WITH-AI.md"
COMPONENTS = {f"runtime-{key}-1.0.zip" for key in release.COMPONENTS.values()}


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
        cls.mac_selected = release.selected(files, release.MAC_MANIFEST)
        for name in ({*cls.selected, *cls.mac_selected}
                     | {n for n in files if n.startswith(("release/", "docs/specs/"))}):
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
        offline = patch.object(release.windows_bundle, "bundle", autospec=True)
        def runtime(files, tree):
            for launcher in ("Dot Bridge.exe", "Uninstall.exe"):
                (tree / launcher).write_bytes(b"MZfixture")
            (tree / "installed_commit.txt").write_bytes((tree / "swall/VERSION").read_bytes())
            folder = tree / "runtime"
            versions = {}
            for key, component in release.COMPONENTS.items():
                versions[key] = "1.0"
                path = folder / (component if key == "python" else component + "-1.0")
                path.mkdir(parents=True)
                (path / "tool").write_bytes(b"fixture")
            (folder / "portable.json").write_bytes(json.dumps(versions).encode())
        cls.bundle = offline.start()
        cls.bundle.side_effect = runtime
        cls.addClassCleanup(offline.stop)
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
        self.assertEqual((self.out / MAC_ZIP).read_bytes(), (other / MAC_ZIP).read_bytes())
        with zipfile.ZipFile(self.out / ZIP) as archive:
            self.assertEqual(archive.namelist(), sorted([*self.selected, "Dot Bridge.exe", "Uninstall.exe",
                                                        "installed_commit.txt", "swall/VERSION", "swall/update_snapshot.json"]))
            for entry in archive.infolist():
                self.assertEqual(entry.date_time, (1980, 1, 1, 0, 0, 0))
            self.assertNotIn("install_mac.sh", archive.namelist())
            self.assertEqual(archive.getinfo("README.md").external_attr >> 16 & 0o111, 0)

    def test_mac_package_installs_and_updates_every_mac(self):
        # r-install M3: dot-bridge-X.zip is the macOS package again. Macs on every version (becab20's too) download
        # it by that name and run the install_mac.sh in it; it holds everything install_mac.sh installs from.
        with zipfile.ZipFile(self.out / MAC_ZIP) as archive:
            names = archive.namelist()
            self.assertEqual(names, sorted({*self.selected, *self.mac_selected, "swall/VERSION"}))
            self.assertEqual(archive.read("swall/VERSION").decode().strip(), VERSION)
        mac = (public_check.REPO / "install_mac.sh").read_text("utf-8")
        listed = re.search(r"release_files=\(([^)]*)\)", mac)[1].split()
        self.assertIn("install_mac.sh", listed)
        for name in listed:
            self.assertTrue(name in names or any(n.startswith(name + "/") for n in names), name)
        for name in ("Dot Bridge.exe", "Uninstall.exe", "runtime/portable.json", "swall/update_snapshot.json"):
            self.assertNotIn(name, names)
        manifest = json.loads((self.out / "release.json").read_bytes())
        with zipfile.ZipFile(self.out / MAC_ZIP) as archive:
            self.assertEqual(manifest["mac_files"], {n: hashlib.sha256(archive.read(n)).hexdigest() for n in names})
        self.assertEqual((self.out / (MAC_ZIP + ".sha256")).read_bytes(),
                         f"{release.file_hash(self.out / MAC_ZIP)}  {MAC_ZIP}\n".encode("ascii"))

    def test_release_checks_archived_template(self):
        prepare = release.prepare_package

        def stale(files, tree):
            prepare(files, tree)
            (tree / "bridge-template/TEMPLATE.md").write_bytes(b"changed")

        with patch.object(release, "prepare_package", stale), self.assertRaisesRegex(SystemExit, "bridge_templates"):
            release.main([self.tree, str(self.root / "stale"), "--version", VERSION])

    def test_release_attachments(self):
        self.assertEqual({p.name for p in self.out.iterdir()}, COMPONENTS | {ZIP, ZIP + ".sha256", MAC_ZIP, MAC_ZIP + ".sha256",
                                                                          GUIDE, "RELEASE-NOTES.md", "release.json"})
        self.assertEqual((self.out / (ZIP + ".sha256")).read_bytes(),
                         f"{self.digest}  {ZIP}\n".encode("ascii"))
        reused = self.root / "reused"
        release.main([self.tree, str(reused), "--version", "2.0.0",
                      "--previous-manifest", str(self.out / "release.json")])
        self.assertFalse(list(reused.glob("runtime-*.zip")))
        previous = json.loads((self.out / "release.json").read_bytes())
        current = json.loads((reused / "release.json").read_bytes())
        self.assertEqual(previous["runtime"], current["runtime"])
        for info in current["runtime"].values():
            self.assertEqual(info["release"], VERSION)
            self.assertEqual(info["sha256"], release.file_hash(self.out / info["name"]))

    def check_release_notes(self, folder, *, setup):
        notes = (folder / "RELEASE-NOTES.md").read_text("utf-8")
        self.assertEqual(re.findall(r"^## (.+)$", notes, re.M), ["中文", "English", "日本語"])
        sections = re.split(r"^## .+\n", notes, flags=re.M)[1:]
        assets = sorted(p for p in folder.iterdir() if p.name not in ("RELEASE-NOTES.md", "release.json"))
        rows = [f"| [{p.name}]({release.DOWNLOAD}/v{VERSION}/{p.name}) | "
                f"`{hashlib.sha256(p.read_bytes()).hexdigest()}` |" for p in assets]
        blocks = re.findall(r"^```.+?^```", sections[0], re.M | re.S)
        self.assertEqual(len(blocks), 1 if setup else 0)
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
        self.assertEqual(set(manifest["assets"]), COMPONENTS | {ZIP, MAC_ZIP, GUIDE})
        with zipfile.ZipFile(self.out / ZIP) as archive:
            expected = {name: hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist()}
            self.assertEqual(manifest["files"], expected)
            expected.pop("swall/update_snapshot.json")
            self.assertEqual(json.loads(archive.read("swall/update_snapshot.json")), expected)

    # A portable development TEMP can be inside the checkout. Simulate an
    # external key directory only for these disposable signing fixtures.
    def generate_fixture_key(self, key, **kwargs):
        self.assertEqual(key.parent, self.root)
        with patch.object(keys, "inside_git_checkout", return_value=False):
            keys.generate(key, **kwargs)

    def test_notes_and_key_input(self):
        with self.assertRaises(SystemExit):
            release.note_sections("## zh\n内容\n## en\nNotes")
        key = self.root / "unused.pem"
        with patch("getpass.getpass", side_effect=["one", "two"]), self.assertRaises(SystemExit):
            self.generate_fixture_key(key, passphrase=True)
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
            self.generate_fixture_key(key, passphrase=True)
            # r-install S8: a signed release is compared with the last one, unless it is the very first.
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                release.main([self.tree, str(out), "--version", "1.0.0", "--sign-key", str(key)])
            self.assertFalse(out.exists())
            release.main([self.tree, str(out), "--version", "1.0.0", "--notes-file", str(notes),
                          "--min-upgrade-from", "0.10.0", "--sign-key", str(key), "--first-release"])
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
            self.generate_fixture_key(key)
            signed = keys.sign(key, b"example")
        prompt.assert_not_called()
        self.assertTrue(key.read_bytes().startswith(b"-----BEGIN PRIVATE KEY-----"))
        public = json.loads(key.with_suffix(".pub").read_bytes())
        self.assertEqual(signed["key_id"], public["key_id"])
        with self.assertRaises(SystemExit):
            keys.generate(Path(release.__file__).parent / "inside.pem")

    def test_zip_only_notes(self):
        self.check_release_notes(self.out, setup=False)

    def test_setup_registration_upgrade_and_runtime_checks(self):
        iss = (Path(release.__file__).parent / "setup/DotBridge.iss").read_text("utf-8-sig")
        for token in ("PrivilegesRequired=lowest", "Uninstallable=no", "CreateUninstallRegKey=no",
                      "installed_commit.txt", "main.py", "EmptyFolder", "Dot Bridge", "recursesubdirs"):
            self.assertIn(token, iss)
        for token in ("[Icons]", "PowerShell", "InstallPython", "https://"):
            self.assertNotIn(token, iss)
        self.assertIn("RegQueryStringValue(HKCU, '{#AppKey}', 'InstallLocation'", iss)
        self.assertNotIn(r"Software\ProjectUta\DotBridge", iss)
        self.assertIn("and Installed(Dir)", iss)
        detection = iss.split("function Installed(", 1)[1].split("end;", 1)[0]
        self.assertIn("FileExists(AddBackslash(Dir) + 'installed_commit.txt')", detection)
        self.assertIn("FileExists(AddBackslash(Dir) + 'main.py')", detection)
        self.assertIn("ExtractFileDrive(ExpandConstant('{srcexe}'))", iss)
        self.assertIn("DisableDirPage=no", iss)
        self.assertIn("LanguageDetectionMethod=uilanguage", iss)
        self.assertIn(r'Excludes: "\runtime\*"', iss)
        self.assertIn(r"runtime\portable.json", iss)
        self.assertIn("'.legacy-uninstaller'", iss)
        for name in ("Python", "Git", "Gh"):
            self.assertIn("Check: Copy" + name, iss)
        # A same-version upgrade skips Python only when the stdlib is really there:
        # old test builds left runtime\cpython with the executables alone.
        python = iss.split("function CopyPython:", 1)[1].split("end;", 1)[0]
        self.assertIn(r"runtime\cpython\Lib\encodings\__init__.py", python)
        self.assertIn(r"runtime\cpython\DLLs", python)
        self.assertNotRegex(iss, r"RegWrite|RegDelete")
        # Before copying: turns off old tasks running from the folder (never creates or
        # deletes one) and closes programs started from it, so locked files can be replaced.
        self.assertIn("Task.Enabled := False", iss)
        self.assertIn("CloseResident(Dir)", iss)
        self.assertIn("tray-quit.json", iss)
        self.assertNotIn("Proc.Terminate()", iss)
        self.assertIn("\\Users\\", iss)
        self.assertNotRegex(iss, r"RegisterTask|DeleteTask|\.Run\(")
        # r-install S9: an upgrade looks for links only where Setup writes (the folder, its top entries, the
        # program's folders), never inside the user's folders, and says so apart from "choose an empty folder".
        prepare = iss.split("function PrepareToInstall(", 1)[1]
        self.assertIn("if not OwnTree(Dir) then", prepare)
        self.assertNotIn("PlainTree(Dir)", prepare)
        self.assertIn("CustomMessage('Linked')", prepare)
        own = iss.split("function OwnTree(", 1)[1].split("\nend;", 1)[0]
        for name in ("'runtime'", "'swall'", "'bridge-template'", "'docs'"):
            self.assertIn(name, own)
        self.assertEqual(len(re.findall(r"^(zhCN|en|ja)\.Linked=", iss, re.M)), 3)

    def test_setup_exe_uses_exact_release_zip_and_writes_checksum(self):
        out = self.root / "with setup"
        fake = self.root / "fake iscc.py"
        fake.write_text("""import sys
from pathlib import Path
version, bundle, output, name, source = sys.argv[1:]
assert version == '/DAppVersion=' + name.split('Setup-')[1]
assert Path(source).name == 'DotBridge.iss' and Path(source).exists()
assert bundle.startswith('/DPayload=') and output.startswith('/O') and name.startswith('/F')
import zipfile
payload = Path(bundle[10:])
archive, = payload.parent.glob("*.zip")
with zipfile.ZipFile(archive) as z:
    assert sorted(p.relative_to(payload).as_posix() for p in payload.rglob("*") if p.is_file() and "runtime" not in p.parts) == z.namelist()
    assert (payload / "runtime/portable.json").is_file()
    assert all((payload / n).read_bytes() == z.read(n) for n in z.namelist())
(Path(output[2:]) / (name[2:] + '.exe')).write_bytes(b'MZ' + archive.read_bytes())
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
        for text in ("SmartScreen", "unsigned", "full Setup", "portable folder", name, digest, GUIDE, self.digest,
                     "WebView2"):
            self.assertIn(text, notes)
        for path in out.iterdir():
            if path.name not in ("RELEASE-NOTES.md", "release.json"):
                self.assertIn(hashlib.sha256(path.read_bytes()).hexdigest(), notes)
        guide = (out / GUIDE).read_text("utf-8")
        self.assertEqual(guide.count(digest), 3)
        self.assertEqual(guide.count(f"{release.DOWNLOAD}/v{VERSION}/{name}"), 3)
        for path in self.out.iterdir():
            if path.name in ("RELEASE-NOTES.md", "release.json", GUIDE):
                continue
            self.assertEqual(path.read_bytes(), (out / path.name).read_bytes())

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
        self.assertFalse(any(n.startswith(("tests/", "install_windows", "install_mac", "uninstall_", "requirements-")) for n in self.selected))
        self.assertIn("install_snapshot.py", self.selected)
        readme = (tree / "README.md").read_text("utf-8").split("git clone")[0]
        self.assertIn("releases/latest/download/INSTALL-WITH-AI.md", readme)
        self.assertIn("更多信息 → 仍要运行", readme)
        self.assertLess(readme.index("DotBridge-Setup-"), readme.index("Get-FileHash"))
        portable = readme.split("### 2.", 1)[1].split("### 3.", 1)[0]
        self.assertNotIn("install_windows.ps1", portable)
        self.assertNotIn("Expand-Archive", portable)
        self.assertIn("ZIP 不能单独安装", portable)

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
