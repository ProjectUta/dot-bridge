import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tarfile
import threading
import time
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from swall import runtime


def tar_members(*members):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as out:
        for name, kind, target in members:
            item = tarfile.TarInfo(name)
            item.type, item.linkname, item.mode = kind, target, 0o755
            out.addfile(item)
    return data.getvalue()


def archive(name, *, link=False, tar=False):
    data = io.BytesIO()
    if tar:
        with tarfile.open(fileobj=data, mode="w:gz") as out:
            item = tarfile.TarInfo(name)
            if link:
                item.type = tarfile.SYMTYPE
                item.linkname = "target"
            out.addfile(item)
    else:
        with zipfile.ZipFile(data, "w") as out:
            item = zipfile.ZipInfo(name)
            item.create_system = 3
            item.external_attr = ((stat.S_IFLNK if link else stat.S_IFREG) | 0o755) << 16
            out.writestr(item, b"target")
    return data.getvalue()


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.config = self.root / "config.json"
        self.config.write_bytes(b'{"repos":[],"other":3}')

    def attempt(self, content, *, name="gh", bad_hash=False, version=None,
                length=None, expected=None, **kwargs):
        # Only the Mac installer still downloads archives (Git tar and gh ZIP).
        target = "macos-aarch64"
        with patch.object(runtime, "host", return_value=target):
            pin = runtime.package(name)
        if not bad_hash:
            pin["sha256"] = hashlib.sha256(content).hexdigest()
        pin["size_bytes"] = len(content) if expected is None else expected
        response = io.BytesIO(content)
        response.headers = {} if length is None else {"Content-Length": str(length)}
        with patch.object(subprocess, "Popen", side_effect=AssertionError("must not run fixture bytes")), \
                patch.object(runtime, "package", return_value=pin), patch.object(runtime, "build_opener") as opener, \
                patch.object(runtime, "version", return_value=version or pin["version"]) as check:
            opener.return_value.open.return_value = response
            result = runtime.install(self.root, name, **kwargs)
            opener.return_value.open.assert_called_once_with(pin["url"], timeout=30)
            check.assert_called_once()
            return result

    def clean(self):
        self.assertEqual(list(self.root.iterdir()), [self.config])
        self.assertEqual(self.config.read_bytes(), b'{"repos":[],"other":3}')

    def test_manifest_uses_research_digests(self):
        fixtures = Path(__file__).resolve().parent / "fixtures"
        research = (fixtures / "runtime-digests.txt").read_text("utf-8")
        internal = fixtures.parents[1] / "docs/research-setup-runtime.md"
        if internal.exists():
            for line in research.splitlines():
                self.assertIn(line, internal.read_text("utf-8"))
        for source, count, date in (("mingit", 2, "2026-11-30"), ("dugite-native", 2, "2026-11-10"),
                                    ("gh", 4, "2026-12-10")):
            pin = runtime.MANIFEST[source]
            self.assertEqual(pin["release_date"], date)
            self.assertEqual(len(pin["artifacts"]), count)
            for target, asset in pin["artifacts"].items():
                self.assertTrue(0 < asset["size_bytes"] <= runtime.MAX_DOWNLOAD)
                line, = [line for line in research.splitlines() if "[" + asset["archive"] + "](" in line]
                self.assertIn(asset["sha256"], line)
                if target.startswith("windows"):
                    self.assertNotIn("url", asset)
                else:
                    self.assertIn("](" + asset["url"] + ")", line)
                    self.assertTrue(asset["url"].endswith("/" + asset["archive"]))
                self.assertNotIn("verified", asset)

    def test_windows_requires_complete_bundle(self):
        with patch.object(runtime, "build_opener", side_effect=AssertionError("offline")):
            for target in ("windows-x86_64", "windows-aarch64"):
                for name in ("git", "gh"):
                    with self.subTest(target=target, name=name), patch.object(runtime, "host", return_value=target):
                        with self.assertRaisesRegex(runtime.SetupError, "完整的 Dot Bridge 便携包"):
                            runtime.install(self.root, name)
                        self.clean()

    def test_hash_before_extraction(self):
        with patch.object(runtime, "_extract", side_effect=AssertionError), \
                self.assertRaisesRegex(runtime.SetupError, "SHA-256"):
            self.attempt(archive("bin/gh"), bad_hash=True)
        self.clean()

    def test_verified_archive_cannot_be_swapped_on_disk(self):
        def swap(**state):
            if state["phase"] == "verify":
                tmp, = self.root.glob(".setup-*")
                self.assertFalse(list(tmp.iterdir()))
                (tmp / runtime.package("gh")["archive"]).write_bytes(b"swapped")
        result = self.attempt(archive("bin/gh"), report=swap)
        self.assertEqual(Path(result["gh_path"]).read_bytes(), b"target")

    def test_truncation_precedes_hash_with_or_without_content_length(self):
        for length in (None, 3, 8):
            with self.subTest(length=length), self.assertRaisesRegex(runtime.SetupError, "download truncated"):
                self.attempt(b"abc", expected=8, length=length, bad_hash=True)
            self.clean()

    def test_stalled_and_trickling_server_time_out(self):
        stop = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "100")
                self.end_headers()
                while not stop.wait(0.02 if self.path == "/slow" else 5):
                    try:
                        self.wfile.write(b"x")
                    except OSError:
                        return

        for path in ("stalled", "slow"):
            stop.clear()
            with HTTPServer(("127.0.0.1", 0), Handler) as server, self.subTest(path=path), \
                    patch.object(runtime, "_https"), patch.object(runtime, "READ_TIMEOUT", 0.35), \
                    patch.object(runtime, "SPEED_WINDOW", 0.15), patch.dict(os.environ, no_proxy="127.0.0.1"):
                thread = threading.Thread(target=server.handle_request, daemon=True)
                thread.start()
                pin = dict(size_bytes=100, url=f"http://127.0.0.1:{server.server_port}/{path}")
                start = time.monotonic()
                try:
                    with self.assertRaisesRegex(runtime.SetupError, "下载超时"):
                        runtime._download(pin, lambda *args, **kwargs: None)
                    self.assertLess(time.monotonic() - start, 2)
                finally:
                    stop.set()
                    thread.join(2)

    def test_git_minimum_supports_private_global_config(self):
        tools = runtime.toolrun.Tools({}, root=self.root)
        with patch.object(tools, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, b"git version 2.31.9")
            with self.assertRaisesRegex(runtime.SetupError, "版本太旧"):
                runtime.version(tools, "git")
            run.return_value = subprocess.CompletedProcess([], 0, b"git version 2.32.0")
            self.assertEqual(runtime.version(tools, "git"), "2.32.0")

    def test_https_including_redirects(self):
        for url in ("http://github.com/file", "https://github.com.example.invalid/", "file:///bad"):
            with self.assertRaises(runtime.SetupError):
                runtime._Delivery().redirect_request(None, None, 302, "", {}, url)

    def test_traversal_and_links_rejected_even_with_correct_hash(self):
        for tar in (True, False):
            for name, link in [("../escape", False), ("..\\escape", False), ("/absolute", False),
                               ("C:/escape", False), ("link", True)]:
                with self.subTest(tar=tar, name=name), self.assertRaisesRegex(
                        runtime.SetupError, "链接" if link else "路径"):
                    self.attempt(archive(name, tar=tar, link=link), name="git" if tar else "gh")
                self.clean()

    def test_dugite_internal_relative_link_and_hardlink(self):
        data = tar_members(("libexec/git-core/git-remote-https", tarfile.SYMTYPE, "../../bin/git-http"),
                           ("bin/git-http", tarfile.LNKTYPE, "./bin/git"),
                           ("bin/git", tarfile.REGTYPE, ""))
        symlink = Path.symlink_to
        def create(path, target):
            try:
                symlink(path, target)
            except OSError as exc:
                if getattr(exc, "winerror", None) != 1314:
                    raise
                # Unprivileged Windows builders cannot create real macOS symlinks.
                os.link(path.parent / target, path)
        with patch.object(Path, "symlink_to", autospec=True, side_effect=create) as link:
            result = self.attempt(data, name="git")
        link.assert_called_once()
        git = Path(result["git_path"])
        remote = git.parents[1] / "libexec/git-core/git-remote-https"
        self.assertTrue(remote.samefile(git))
        if os.name != "nt":
            self.assertTrue(remote.is_symlink())

    def test_reject_tar_link_escapes_and_special_files(self):
        for kind, target in ((tarfile.SYMTYPE, "/absolute"), (tarfile.SYMTYPE, "C:/absolute"),
                             (tarfile.SYMTYPE, "../../outside"), (tarfile.LNKTYPE, "../outside"),
                             (tarfile.LNKTYPE, "/absolute"), (tarfile.CHRTYPE, ""),
                             (tarfile.BLKTYPE, ""), (tarfile.FIFOTYPE, "")):
            with self.subTest(kind=kind, target=target), self.assertRaisesRegex(runtime.SetupError, "链接"), \
                    patch.object(Path, "symlink_to", side_effect=AssertionError), \
                    patch.object(os, "link", side_effect=AssertionError):
                self.attempt(tar_members(("bin/other", kind, target)), name="git")
            self.clean()

    def test_tar_link_rechecked_after_all_links_exist(self):
        # Lexically internal until pivot resolves one directory closer to the root.
        data = tar_members(("deep/ref", tarfile.SYMTYPE, "sub/pivot/../../outside"),
                           ("deep/sub/pivot", tarfile.SYMTYPE, ".."))
        stage = self.root / "stage"
        stage.mkdir()
        (self.root / "outside").touch()
        with self.assertRaisesRegex(runtime.SetupError, "链接"):
            runtime._extract(io.BytesIO(data), stage, lambda *_: None, zipped=False)

    def test_tar_never_writes_through_link(self):
        data = tar_members(("alias", tarfile.SYMTYPE, "bin"), ("alias/file", tarfile.REGTYPE, ""),
                           ("bin/git", tarfile.REGTYPE, ""))
        with self.assertRaisesRegex(runtime.SetupError, "链接"):
            self.attempt(data, name="git")
        self.clean()

    def test_cancel_each_phase(self):
        for phase in ("download", "verify", "extract", "check", "publish"):
            seen = []
            with self.subTest(phase=phase), self.assertRaises(runtime.Cancelled):
                self.attempt(archive("bin/gh"), report=lambda **state: seen.append(state["phase"]),
                             cancelled=lambda: phase in seen)
            self.clean()

    def test_entry_version_and_publication_failures(self):
        with self.assertRaisesRegex(runtime.SetupError, "入口"):
            self.attempt(archive("other"))
        self.clean()
        with self.assertRaisesRegex(runtime.SetupError, "版本"):
            self.attempt(archive("bin/gh"), version="2.106.0")
        self.clean()
        with patch.object(runtime, "write_json", side_effect=OSError), self.assertRaises(OSError):
            self.attempt(archive("bin/gh"))
        self.clean()
        with self.assertRaisesRegex(runtime.SetupError, "Gatekeeper"):
            self.attempt(archive("bin/git", tar=True), name="git", version="2.55.0")
        self.clean()

    def test_publish_both_and_preserve_config(self):
        self.attempt(tar_members(("bin/git", tarfile.REGTYPE, ""),
                                  ("libexec/git-core/git-remote-https", tarfile.REGTYPE, "")), name="git")
        config = self.attempt(archive("bin/gh"))
        self.assertEqual(config["other"], 3)
        self.assertEqual(config, json.loads(self.config.read_text("utf-8")))
        for name, source in (("git", "dugite-native"), ("gh", "gh")):
            pin = runtime.MANIFEST[source]
            path = Path(config[name + "_path"])
            self.assertTrue(path.is_file())
            self.assertTrue(path.is_relative_to(self.root / "runtime" / f"{name}-{pin['version']}"))
            self.assertEqual(config["runtime_versions"][name]["release_date"], pin["release_date"])
        self.assertEqual(set(self.root.iterdir()), {self.config, self.root / "runtime"})

    def test_gh_requires_status_login_and_logout_flags(self):
        from unittest.mock import Mock
        tools = Mock(root=self.root)
        version = subprocess.CompletedProcess([], 0, b"gh version 2.107.0")
        flags = b"--hostname --web --git-protocol --json --active --user"
        for missing in (b"--active", b"--json", b"--web", b"--user", None):
            help_text = subprocess.CompletedProcess([], 0, flags.replace(missing, b"") if missing else flags)
            tools.run.side_effect = [version, help_text, help_text, help_text]
            if missing:
                with self.assertRaisesRegex(runtime.SetupError, "2.107.0"):
                    runtime.version(tools, "gh")
            else:
                self.assertEqual(runtime.version(tools, "gh"), "2.107.0")

    def bundled_git(self):
        pin = runtime.package("git")
        folder = self.root / "runtime" / ("git-" + pin["version"])
        (folder / "cmd").mkdir(parents=True)
        (folder / "cmd/git.exe").touch(0o755)
        (folder / ".dotbridge-sha256").write_text(pin["sha256"], "ascii")
        return pin, folder

    def test_detect_private_before_path_and_never_bypass_failed_check(self):
        with patch.object(runtime, "host", return_value="windows-x86_64"), \
                patch.object(runtime.toolrun.Tools, "run") as run:
            pin, folder = self.bundled_git()
            self.assertEqual(runtime.toolrun.Tools({}, root=self.root).path("git"), str(folder / "cmd/git.exe"))
            run.return_value = subprocess.CompletedProcess([], 0, b"git version 2.56.1.windows.2\n")
            row = runtime.detect(self.root, {}, "git")
            self.assertTrue(row["available"])
            self.assertTrue(row["private"])
            self.assertIsNone(row["download"])
            self.assertEqual(row["release_date"], pin["release_date"])
            self.assertEqual(run.call_args.args, ("git", ["--version"]))
            run.return_value = subprocess.CompletedProcess([], 0, b"git version 2.56.1.windows.1\n")
            self.assertFalse(runtime.detect(self.root, {}, "git")["available"])
            (folder / ".dotbridge-sha256").unlink()
            run.reset_mock()
            self.assertFalse(runtime.detect(self.root, {}, "git")["available"])
            run.assert_not_called()

    def test_previous_receipt_still_works_but_cannot_override_a_new_one(self):
        with patch.object(runtime, "host", return_value="windows-x86_64"):
            _, folder = self.bundled_git()
            receipt = folder / ".dotbridge-sha256"
            self.assertTrue(receipt.is_file())
            receipt.rename(folder / ".sage-sha256")
            self.assertEqual(runtime.private_entry(self.root, "git"), str(folder / "cmd/git.exe"))
            receipt.write_text("invalid", "ascii")
            with self.assertRaises(runtime.SetupError):
                runtime.private_entry(self.root, "git")

    def test_age_boundary(self):
        from datetime import date, timedelta
        for days in (89, 90):
            release = (date.today() - timedelta(days=days)).isoformat()
            self.assertEqual(runtime.age(release)["update_recommended"], days == 90)
