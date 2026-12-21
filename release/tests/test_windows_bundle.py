"""Hermetic Windows build tests with tiny PBS, MinGit, and gh stand-ins."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "release"))
import windows_bundle as build


class BundleTests(unittest.TestCase):
    def test_reviewed_pins(self):
        reviews = (ROOT / "release/reviewed-binaries.txt").read_text().splitlines()
        pins = json.loads((ROOT / "release/windows.json").read_bytes())
        self.assertEqual(set(pins), {"python", "mingit", "gh"})
        for pin in pins.values():
            self.assertRegex(pin["sha256"], "^[a-f0-9]{64}$")
            self.assertIn(f"{pin['sha256']}  release/downloads/{pin['archive']}", reviews)
            self.assertTrue(pin["url"].startswith("https://"))
            self.assertGreater(pin["size_bytes"], 0)

    def test_reject_before_unpack(self):
        pin = dict(archive="a.zip", url="https://example.invalid/a.zip",
                   size_bytes=3, sha256=hashlib.sha256(b"abc").hexdigest())
        with patch.object(build, "urlopen") as fetch:
            with self.assertRaises(ValueError):
                build.fetch(pin, ROOT, "")
            fetch.assert_not_called()
            for data in (b"ab", b"abcd", b"xyz"):
                with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
                    fetch.return_value = io.BytesIO(data)
                    build.fetch(pin, Path(tmp), pin["sha256"] + "  release/downloads/a.zip")

    def test_gui_launchers(self):
        import os
        compiler = Path(os.environ.get("WINDIR", "")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        if not compiler.is_file():
            self.skipTest("Framework compiler unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            icon = work / "swall/web/app.ico"
            icon.parent.mkdir(parents=True)
            icon.write_bytes((ROOT / "swall/web/app.ico").read_bytes())
            name = "release/Launcher.cs"
            build.launchers({name: (ROOT / name).read_bytes()}, work, work, dict(os.environ, TEMP=tmp, TMP=tmp))
            for name in ("Dot Bridge.exe", "Uninstall.exe"):
                pe = (work / name).read_bytes()
                offset = int.from_bytes(pe[60:64], "little") + 24 + 68
                self.assertEqual(int.from_bytes(pe[offset:offset+2], "little"), 2)

    def test_package(self):
        files = {name: (ROOT / name).read_bytes() for name in (
            "swall/runtime_manifest.json", "requirements-ui-build.txt", "requirements-ui.txt")}
        metadata = json.loads(files["swall/runtime_manifest.json"])
        pins = json.loads((ROOT / "release/windows.json").read_bytes())
        downloads, reviews = {}, []
        for key, pin in pins.items():
            data = io.BytesIO()
            if key == "python":
                with tarfile.open(fileobj=data, mode="w:gz") as tar:
                    for name in ("python.exe", "pythonw.exe"):
                        tar.addfile(tarfile.TarInfo("python/" + name))
            else:
                with zipfile.ZipFile(data, "w") as z:
                    z.writestr("cmd/git.exe" if key == "mingit" else "bin/gh.exe", b"tool")
            raw = downloads[pin["url"]] = data.getvalue()
            pin.update(sha256=hashlib.sha256(raw).hexdigest(), size_bytes=len(raw))
            reviews.append(f"{pin['sha256']}  release/downloads/{pin['archive']}")
            if key in metadata:
                metadata[key]["artifacts"]["windows-x86_64"]["sha256"] = pin["sha256"]
        files["release/windows.json"] = json.dumps(pins).encode()
        files["swall/runtime_manifest.json"] = json.dumps(metadata).encode()
        files["release/reviewed-binaries.txt"] = "\n".join(reviews).encode()

        def run(args, **kwargs):
            if "--target" in args:
                site = args[args.index("--target") + 1]
                site.mkdir()
                (site / "webview.py").touch()
                (kwargs["cwd"].parent / "package/runtime/cpython/Lib/site-packages").mkdir(parents=True)

        with (tempfile.TemporaryDirectory() as tmp, patch.object(build.sys, "platform", "win32"),
              patch.dict(build.os.environ, SystemRoot=tmp), patch.object(build, "launchers"),
              patch.object(build, "urlopen", side_effect=lambda url, timeout: io.BytesIO(downloads[url])),
              patch.object(build.subprocess, "run", side_effect=run) as calls):
            tree = Path(tmp) / "package"
            (tree / "swall").mkdir(parents=True)
            (tree / "swall/VERSION").write_bytes(b"0.12.0")
            build.bundle(files, tree)
            for path in ("runtime/cpython/python.exe", "runtime/cpython/Lib/site-packages/webview.py",
                         "runtime/portable.json",
                         "runtime/git-" + pins["mingit"]["version"] + "/cmd/git.exe",
                         "runtime/gh-" + pins["gh"]["version"] + "/bin/gh.exe"):
                self.assertTrue((tree / path).is_file(), path)
            self.assertEqual(json.loads((tree / "runtime/portable.json").read_bytes()),
                             {**{name: pin["version"] for name, pin in pins.items()},
                              "python": build.python_version(pins["python"], files)})
            # r-install S8: new packages, or another build of the same CPython, are another version.
            version = build.python_version(pins["python"], files)
            self.assertRegex(version, r"^" + pins["python"]["version"].replace(".", r"\.") + r"\+[0-9a-f]{12}$")
            for name in ("requirements-ui.txt", "requirements-ui-build.txt"):
                self.assertNotEqual(build.python_version(pins["python"], dict(files, **{name: files[name] + b"x"})),
                                    version)
            self.assertNotEqual(build.python_version(dict(pins["python"], sha256="0" * 64), files), version)
            from swall.replace_portable import component_dir
            self.assertEqual(component_dir("python", version), "runtime/cpython")
            self.assertFalse((tree / "runtime/webview2").exists())
            pip = [c.args for c in calls.call_args_list if "pip" in c.args[0]]
            self.assertEqual(len(pip), 2)
            for args, in pip:
                self.assertIn("--require-hashes", args)
                self.assertIn("--only-binary=:all:", args)
            self.assertIn("--no-build-isolation", pip[-1][0])
