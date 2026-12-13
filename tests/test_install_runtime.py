"""Exercise the Windows bootstrap with a local archive, system tar, and no network or desktop."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest

from install_snapshot import marker_text


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "swall/runtime_manifest.json"


class ManifestTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("bash"), "requires Bash")
    def test_mac_installer_languages(self):
        for lang, message in (("zh", "未知参数"), ("en", "Unknown argument"), ("ja", "不明な引数")):
            result = subprocess.run(["bash", "install_mac.sh", "--unknown"], cwd=ROOT,
                                    env=dict(os.environ, DOTBRIDGE_LANG=lang),
                                    capture_output=True, encoding="utf-8", timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertIn(message, result.stderr)


    def test_pbs_pins_match_mac_installer(self):
        pin = json.loads(MANIFEST.read_text("utf-8"))["python"]
        mac = (ROOT / "install_mac.sh").read_text("utf-8")
        constants = dict(re.findall(r"^mac_python_(\w+)=(\S+)$", mac, re.M))
        self.assertEqual(pin["version"], constants["version"])
        self.assertEqual(pin["build"], constants["release"])
        self.assertEqual(pin["release_date"].replace("-", ""), pin["build"])
        for arch in ("aarch64", "x86_64"):
            asset = pin["artifacts"]["macos-" + arch]
            self.assertEqual(asset["sha256"], constants["sha256_" + arch])
            self.assertIn(f"-{arch}-apple-darwin-install_only.tar.gz", asset["archive"])
        windows = pin["artifacts"]["windows-x86_64"]
        self.assertEqual(windows["sha256"], "574ba73ee3938dca850fa6962721f4a4fb93b40c837c7fae8ea09e6a35598ee3")
        for asset in pin["artifacts"].values():
            self.assertTrue(asset["archive"].startswith(f"cpython-{pin['version']}+{pin['build']}-"))
            self.assertEqual(asset["url"], "https://github.com/astral-sh/python-build-standalone/releases/"
                             f"download/{pin['build']}/" + asset["archive"].replace("+", "%2B"))


@unittest.skipUnless(os.name == "nt", "Windows PowerShell installer")
class WindowsPythonTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.dest = self.root / "Dot Bridge test"
        self.release = self.root / "release"
        tray = self.release / "swall/tray"
        tray.mkdir(parents=True)
        shutil.copyfile(ROOT / "tests/fixtures/python_runtime.ps1", tray / "startup_windows.ps1")
        self.script = self.release / "install_windows.ps1"
        shutil.copyfile(ROOT / self.script.name, self.script)
        self.manifest = self.release / "swall/runtime_manifest.json"
        self.data = json.loads(MANIFEST.read_text("utf-8"))
        self.asset = self.data["python"]["artifacts"]["windows-x86_64"]
        self.package = self.dest / "runtime" / self.asset["archive"].removesuffix("-install_only.tar.gz")
        self.archive = self.root / "local.tar.gz"
        self.make_archive()
        self.system = self.root / "bin/python.exe"
        self.system.parent.mkdir()
        self.system.touch()
        self.system.with_name("pythonw.exe").touch()
        self.scratch = self.root / "temp"
        self.scratch.mkdir()

    def make_archive(self, files=("python.exe", "pythonw.exe")):
        with tarfile.open(self.archive, "w:gz") as archive:
            for name in files:
                member = tarfile.TarInfo("python/" + name)
                member.size = 4
                archive.addfile(member, io.BytesIO(b"fake"))
        self.asset["sha256"] = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.manifest.write_text(json.dumps(self.data), "ascii")

    def installed(self):
        self.dest.mkdir(exist_ok=True)
        (self.dest / ".safety-wall-install").write_text(marker_text(self.dest), "utf-8")
        (self.dest / "installed_commit.txt").touch()
        (self.dest / "main.py").write_bytes(b"original")

    def invoke(self, *args, error=None, **updates):
        machine = r"HKLM:\SOFTWARE" + (r"\WOW6432Node" if struct.calcsize("P") == 8 else "")
        env = dict(os.environ, DOTBRIDGE_LANG="zh", TEMP=str(self.scratch), TMP=str(self.scratch), SAFETY_WALL_PYTHON="",
                   PATH=str(self.system.parent) + os.pathsep + os.environ["PATH"],
                   TEST_ARCH="AMD64", TEST_NATIVE="",
                   TEST_ARCHIVE=str(self.archive), TEST_PRIVATE=str(self.package / "python.exe"),
                   TEST_PYTHON=sys.executable, TEST_SYSTEM=str(self.system), TEST_NET="528040",
                   TEST_EDGE="120.1.2.3", TEST_EDGE_ROOT=machine, TEST_BUILD="22621",
                   TEST_VERSION=self.data["python"]["version"], TEST_PLATFORM="win-amd64")
        env.update(updates)
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(self.script), "-InstallDir", str(self.dest), "-Backend", "codex", "-NoTask", *args],
            env=env, cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", timeout=45)
        self.assertEqual(result.returncode, 1 if error else 0, result.stdout)
        if error:
            self.assertIn(error, result.stdout)
        self.assertEqual(list(self.scratch.glob(".install-staging-*")), [])
        self.assertEqual(list(self.dest.glob(".install-staging-*")), [])
        return result.stdout

    def test_localized_missing_python(self):
        for lang, message in (("zh", "缺少 Dot Bridge 私有 Python"), ("en", "Private Python missing"),
                              ("ja", "専用 Python がありません")):
            self.invoke(error=message, DOTBRIDGE_LANG=lang)

    def test_path_ignored_unless_explicit(self):
        output = self.invoke(error="-InstallPython")
        self.assertNotIn("SYSTEM", output)
        self.assertNotIn("FETCH", output)
        self.assertFalse(self.dest.exists())
        self.assertIn("SYSTEM", self.invoke("-Python", "python.exe"))
        self.assertIn("SYSTEM", self.invoke(SAFETY_WALL_PYTHON=str(self.system)))

    def test_foreign_runtime_and_lone_venv_do_not_establish_ownership(self):
        cfg = self.dest / "venv/pyvenv.cfg"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(f"home = {self.system.parent}\n", "utf-8")
        self.assertNotIn("SYSTEM", self.invoke(error="-InstallPython"))
        self.package.mkdir(parents=True)
        foreign = self.package / "python.exe"
        foreign.write_bytes(b"unrelated")
        output = self.invoke("-InstallPython", error="安装目录归属")
        self.assertNotIn("PROBE", output)
        self.assertNotIn("FETCH", output)
        self.assertEqual(foreign.read_bytes(), b"unrelated")

    def test_cancel_before_fetch(self):
        # Exercise the dialog branch with a negative answer even on the headless test runner.
        script = self.script.read_text("utf-8-sig").replace(
            "Resolve-DotBridgePython $workingDir $interactive", "Resolve-DotBridgePython $workingDir $true")
        self.script.write_text(script, "utf-8-sig")
        output = self.invoke(error="已取消")
        self.assertIn("CANCEL", output)
        self.assertNotIn("FETCH", output)
        self.assertFalse(self.dest.exists())

    def test_hash_mismatch_and_failed_transfer_leave_nothing(self):
        self.archive.write_bytes(b"corrupt")
        for options, error in (((), "SHA-256 校验不符"), (("-DryRun",), "SHA-256 校验不符")):
            output = self.invoke("-InstallPython", *options, error=error)
            self.assertIn("FETCH " + self.asset["url"], output)
            self.assertNotIn("解压", output)
            self.assertFalse(self.dest.exists())
        self.invoke("-InstallPython", TEST_CURL_EXIT="7", error="下载 Python 失败")
        self.assertFalse(self.dest.exists())

    def test_dry_run_only_downloads_and_checks(self):
        output = self.invoke("-InstallPython", "-DryRun")
        self.assertIn("FETCH " + self.asset["url"], output)
        self.assertIn("归档校验通过", output)
        self.assertNotIn("PROBE", output)
        self.assertNotIn("RUN ", output)
        self.assertFalse(self.dest.exists())

    def test_install_then_reinstall_prefers_checked_package(self):
        output = self.invoke("-InstallPython")
        self.assertEqual(output.count("PROBE "), 2, output)
        self.assertIn(f"RUN {self.package / 'python.exe'} ", output)
        self.assertTrue((self.package / "pythonw.exe").is_file())
        self.installed()
        cfg = self.dest / "venv/pyvenv.cfg"
        cfg.parent.mkdir()
        cfg.write_text(f"home = {self.package}\n", "utf-8")
        output = self.invoke()
        self.assertNotIn("FETCH", output)
        self.assertNotIn("SYSTEM", output)
        self.assertIn(f"PROBE {self.package / 'python.exe'}", output)
        self.assertIn(f"RUN {self.package / 'python.exe'} ", output)
        (self.package / "python.exe").write_bytes(b"changed")
        output = self.invoke(error="校验不符")
        self.assertNotIn("PROBE", output)

    def test_stale_legacy_python_can_use_verified_repair(self):
        self.installed()
        cfg = self.dest / "venv/pyvenv.cfg"
        cfg.parent.mkdir()
        cfg.write_text(f"home = {self.root / 'missing'}\n")
        self.assertNotIn("FETCH", self.invoke(error="-InstallPython"))
        output = self.invoke("-InstallPython")
        self.assertIn("旧解释器不可用", output)
        self.assertIn("PROBE", output)
        self.assertIn("SHA-256", output)

    def test_bad_packages_never_published(self):
        for fields in (dict(TEST_VERSION="3.12.0"), dict(TEST_PLATFORM="win-arm64")):
            self.invoke("-InstallPython", error="版本、架构或模块检查失败", **fields)
            self.assertFalse(self.dest.exists())
        self.make_archive(("python.exe",))
        self.invoke("-InstallPython", error="pythonw.exe")
        self.assertFalse(self.dest.exists())

    def test_snapshot_failure_rolls_back_new_package_only(self):
        self.installed()
        old = self.dest / "runtime/old/python.exe"
        old.parent.mkdir(parents=True)
        old.write_bytes(b"old")
        self.invoke("-InstallPython", TEST_SNAPSHOT_EXIT="1", error="安装快照失败")
        self.assertEqual(old.read_bytes(), b"old")
        self.assertEqual((self.dest / "main.py").read_bytes(), b"original")
        self.assertEqual(list(old.parent.parent.iterdir()), [old.parent])

    def test_final_check_runs_before_starting_dotbridge(self):
        output = self.invoke("-InstallPython", TEST_LOSE_NET="1", error=".NET Framework")
        self.assertIn("install_snapshot.py --backend", output)
        self.assertNotIn("--finish", output)
        self.assertFalse(self.package.exists())  # rolled back before activation

    def test_architecture_decisions(self):
        output = self.invoke("-InstallPython", "-DryRun", TEST_BUILD="19045")
        self.assertNotIn("仿真", output)
        for arch in (dict(TEST_ARCH="ARM64"), dict(TEST_NATIVE="ARM64")):
            output = self.invoke("-InstallPython", "-DryRun", TEST_BUILD="21999", error="Windows 10 ARM64", **arch)
            self.assertNotIn("FETCH", output)
            output = self.invoke("-InstallPython", "-DryRun", TEST_BUILD="22000", **arch)
            self.assertIn("仿真运行 x64", output)
            self.assertIn("FETCH " + self.asset["url"], output)

    def test_registry_thresholds_and_retry_before_download(self):
        for release, edge, link in (("528039", "120.0.0.1", "https://dotnet.microsoft.com/"),
                                    ("528040", "0.0.0.0", "https://developer.microsoft.com/"),
                                    ("528040", "", "https://developer.microsoft.com/")):
            output = self.invoke("-InstallPython", TEST_NET=release, TEST_EDGE=edge, error=link)
            self.assertIn("重新检测", output)
            self.assertNotIn("FETCH", output)
            self.assertFalse(self.dest.exists())
        self.invoke("-InstallPython", "-DryRun", TEST_EDGE_ROOT=r"HKCU:\SOFTWARE")
