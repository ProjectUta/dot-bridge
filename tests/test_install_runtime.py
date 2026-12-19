"""Windows build pins and source installer. No downloads."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import unittest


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
        # --language (Setup and the app's update pass it) comes before DOTBRIDGE_LANG; unknown ones are English.
        for language, lang, message in (("ja", "en", "不明な引数"), ("zh", "ja", "未知参数"), ("ZH_cn", "en", "未知参数"),
                                        ("en", "zh", "Unknown argument"), ("fr", "zh", "Unknown argument")):
            result = subprocess.run(["bash", "install_mac.sh", "--language", language, "--unknown"], cwd=ROOT,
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
        self.assertEqual(windows["size_bytes"], 48669030)
        self.assertEqual(windows["sha256"], "574ba73ee3938dca850fa6962721f4a4fb93b40c837c7fae8ea09e6a35598ee3")
        for asset in pin["artifacts"].values():
            self.assertTrue(asset["archive"].startswith(f"cpython-{pin['version']}+{pin['build']}-"))
            if "url" not in asset:
                continue
            self.assertEqual(asset["url"], "https://github.com/astral-sh/python-build-standalone/releases/"
                             f"download/{pin['build']}/" + asset["archive"].replace("+", "%2B"))

    def test_windows_runtime_is_build_only(self):
        installer = (ROOT / "install_windows.ps1").read_text("utf-8-sig")
        self.assertNotRegex(installer, "InstallPython|Save-DotBridgePythonArchive|Invoke-WebRequest")
        self.assertIn("Get-SafetyWallPython", installer)
        manifest = json.loads(MANIFEST.read_bytes())
        pins = json.loads((ROOT / "release/windows.json").read_bytes())
        for key, pin in pins.items():
            asset = manifest[key]["artifacts"]["windows-x86_64"]
            self.assertNotIn("url", asset)
            self.assertEqual(pin["sha256"], asset["sha256"])
