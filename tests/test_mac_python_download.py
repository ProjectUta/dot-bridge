"""install_mac.sh：找不到 Python 时下载固定版本，核对 SHA-256，放进安装目录的 runtime/。"""
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import tarfile
from tempfile import TemporaryDirectory
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "install_mac.sh"


def fake_archive(path):
    # 和真实 install_only 包一样，python/bin/python3.13 是普通文件（当前解释器的副本），复用时能通过链接检查。
    # lib/ 下的 libpython 和标准库链到当前解释器的，省得每个测试打包几十 MB；安装器只核对 runtime 到 bin 这几级。
    executable = Path(sys._base_executable).resolve()
    stdlib = Path(sysconfig.get_path("stdlib"))
    with tarfile.open(path, "w:gz") as archive:
        for name in ("python", "python/bin", "python/lib"):
            info = tarfile.TarInfo(name)
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            archive.addfile(info)
        archive.add(executable, "python/bin/python3.13", recursive=False)
        links = [(stdlib, stdlib.name),
                 *((dylib, dylib.name) for dylib in stdlib.parent.glob(f"lib{stdlib.name}*.dylib"))]
        for target, name in links:
            info = tarfile.TarInfo(f"python/lib/{name}")
            info.type = tarfile.SYMTYPE
            info.linkname = str(target)
            archive.addfile(info)
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(sys.platform == "darwin", "macOS installer")
@unittest.skipUnless((3, 10) <= sys.version_info[:2] <= (3, 14), "installer accepts Python 3.10 to 3.14")
class MacPythonDownloadTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.install = self.home / "wall"
        self.install.mkdir()
        self.tmp = self.root / "tmp"
        self.tmp.mkdir()
        self.archive = self.root / "python.tar.gz"
        self.digest = fake_archive(self.archive)

    def run_steps(self, steps, digest=None, marker=None):
        # marker：None 不登记；"owned" 写出与目录身份、Label 一致的标记和安装记录；"stale" 只有一个对不上的标记。
        agents = self.home / "Library/LaunchAgents"
        agents.mkdir(parents=True, exist_ok=True)
        register = ""
        if marker == "owned":
            register = ('installation_identity > "$marker"; '
                        '{ /bin/cat "$marker"; printf \'%064d\\n\' 0; } > "$record"')
        elif marker == "stale":
            (self.install / ".safety-wall-install").write_text("x\n", "utf-8")
        # 把 framework 搜索限制在临时 HOME，保留 find_python 的搜索顺序和实际探测。
        script = self.root / "install_mac.sh"
        script.write_text(SCRIPT.read_text("utf-8").replace(
            "/Library/Frameworks/Python.framework/Versions/",
            "$TEST_HOME/Library/Frameworks/Python.framework/Versions/",
        ), "utf-8")
        runner = self.root / "runner.sh"
        runner.write_text(f"""source "$1"
home_dir=$TEST_HOME install_dir=$TEST_INSTALL marker=$TEST_INSTALL/.safety-wall-install label=test.pyboot
record=$TEST_HOME/Library/LaunchAgents/.safety-wall-test.pyboot.record
plist_path=$TEST_HOME/Library/LaunchAgents/test.pyboot.plist owned=0
account=$(/usr/bin/id -un) agent_path=/usr/bin:/bin search_path='' explicit_python=0 python_choice=''
python_path='' python_download='' runtime_added=''
action=安装
mac_python_sha256_aarch64=$TEST_DIGEST mac_python_sha256_x86_64=$TEST_DIGEST
fetch_python_archive() {{ /bin/cp -- "$TEST_ARCHIVE" "$2" && printf 'URL %s\\n' "$1"; }}
trap '[[ -z $python_download ]] || /bin/rm -rf -- "$python_download"' EXIT
{register}
{steps}
printf 'PYTHON %s\\n' "$python_path"
printf 'DOWNLOAD %s\\n' "$python_download"
""", "utf-8")
        env = {"DOTBRIDGE_LANG": "zh", "PATH": "/usr/bin:/bin", "HOME": str(self.home), "TMPDIR": str(self.tmp),
               "TEST_HOME": str(self.home), "TEST_INSTALL": str(self.install),
               "TEST_ARCHIVE": str(self.archive), "TEST_DIGEST": digest or self.digest}
        return subprocess.run(["/bin/bash", str(runner), str(script)], env=env, capture_output=True,
                              text=True, timeout=60)

    def name(self):
        arch = subprocess.run(["/usr/sbin/sysctl", "-n", "hw.optional.arm64"], capture_output=True, text=True)
        arch = "aarch64" if arch.stdout.strip() == "1" else "x86_64"
        source = SCRIPT.read_text("utf-8")
        version = source.split("mac_python_version=", 1)[1].split("\n", 1)[0]
        release = source.split("mac_python_release=", 1)[1].split("\n", 1)[0]
        return f"cpython-{version}+{release}-{arch}-apple-darwin"

    def test_pins_both_architectures(self):
        source = SCRIPT.read_text("utf-8")
        for arch in ("aarch64", "x86_64"):
            value = source.split(f"mac_python_sha256_{arch}=", 1)[1].split("\n", 1)[0]
            self.assertRegex(value, r"^[0-9a-f]{64}$")

    def test_downloads_verifies_and_selects(self):
        result = self.run_steps("download_python")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("URL https://github.com/astral-sh/python-build-standalone/releases/download/", result.stdout)
        self.assertIn("%2B", result.stdout)
        self.assertIn("-install_only.tar.gz", result.stdout)
        self.assertIn("校验通过", result.stderr)
        python = result.stdout.split("PYTHON ", 1)[1].split("\n", 1)[0]
        self.assertTrue(python.startswith(str(self.tmp) + "/safety-wall-python."), python)
        self.assertTrue(python.endswith(f"/{self.name()}/bin/python3.13"), python)
        # 正常结束（例如干跑）时由 trap 删掉临时目录。
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_rejects_wrong_digest(self):
        result = self.run_steps("download_python", digest="0" * 64)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("校验值不符", result.stderr)
        self.assertIn(self.digest, result.stderr)
        self.assertNotIn("PYTHON", result.stdout)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_failed_download_cleans_up(self):
        self.archive.unlink()
        result = self.run_steps("download_python")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("下载 Python 失败", result.stderr)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_places_into_install_directory(self):
        result = self.run_steps("download_python; place_python; printf 'ADDED %s\\n' \"$runtime_added\"")
        self.assertEqual(result.returncode, 0, result.stderr)
        runtime = self.install / "runtime" / self.name()
        self.assertIn(f"PYTHON {runtime}/bin/python3.13\n", result.stdout)
        self.assertIn(f"ADDED {runtime}\n", result.stdout)
        self.assertIn("DOWNLOAD \n", result.stdout)
        self.assertFalse((runtime / "bin/python3.13").is_symlink())
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_place_refuses_existing_runtime(self):
        (self.install / "runtime" / self.name()).mkdir(parents=True)
        result = self.run_steps("download_python; place_python")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("不能用，请删除", result.stderr)
        self.assertEqual(list((self.install / "runtime" / self.name()).iterdir()), [])
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_place_without_download_is_noop(self):
        result = self.run_steps("python_path=/kept; place_python")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PYTHON /kept\n", result.stdout)
        self.assertFalse((self.install / "runtime").exists())

    def test_owned_install_reuses_its_runtime_first(self):
        runtime = self.install / "runtime" / self.name()
        python = runtime / "bin/python3.13"
        python.parent.mkdir(parents=True)
        shutil.copy2(Path(sys._base_executable).resolve(), python)
        # 独立版 Python 通过相对路径加载标准库和 libpython。
        stdlib = Path(sysconfig.get_path("stdlib"))
        lib_dir = runtime / "lib"
        shutil.copytree(stdlib, lib_dir / stdlib.name,
                        ignore=shutil.ignore_patterns("site-packages", "__pycache__"))
        for dylib in stdlib.parent.glob(f"lib{stdlib.name}*.dylib"):
            shutil.copy2(dylib, lib_dir)
        self.assertFalse(python.is_symlink())

        on_path = self.home / "path"
        on_path.mkdir()
        (on_path / "python3.14").symlink_to(sys.executable)
        result = self.run_steps('search_path="$TEST_HOME/path"\nfind_python', marker="owned")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"PYTHON {python}\n", result.stdout)
        self.assertNotIn("URL", result.stdout)

    def test_stale_marker_stops_before_running_runtime(self):
        # 标记对不上安装记录：不执行 runtime 里的任何东西，直接按归属错误停下。
        bin_dir = self.install / "runtime" / self.name() / "bin"
        bin_dir.mkdir(parents=True)
        ran = self.root / "ran"
        (bin_dir / "python3.13").write_text(f"#!/bin/sh\n/usr/bin/touch {ran}\n", "utf-8")
        (bin_dir / "python3.13").chmod(0o755)
        result = self.run_steps("find_python", marker="stale")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("无法确认归属", result.stderr)
        self.assertFalse(ran.exists())
        self.assertNotIn("URL", result.stdout)

    def test_owned_runtime_behind_symlink_stops(self):
        # runtime 在但 bin 是符号链接：报错停下，不改用 PATH 上的 Python，也不下载。
        elsewhere = self.root / "elsewhere" / "bin"
        elsewhere.mkdir(parents=True)
        (elsewhere / "python3.13").symlink_to(sys.executable)
        runtime = self.install / "runtime" / self.name()
        runtime.mkdir(parents=True)
        (runtime / "bin").symlink_to(elsewhere)
        result = self.run_steps(f"search_path={elsewhere}\nfind_python", marker="owned")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("安装目录里的 Python 存在但不能用", result.stderr)
        self.assertNotIn("PYTHON", result.stdout)
        self.assertNotIn("URL", result.stdout)

    def test_owned_runtime_python_symlink_stops_without_running_target(self):
        # 三级目录都是普通目录，但 bin/python3.13 本身是指向外部的链接：探测前就停下，链接目标不被执行。
        ran = self.root / "ran"
        target = self.root / "elsewhere" / "python3.13"
        target.parent.mkdir(parents=True)
        target.write_text(f"#!/bin/sh\n/usr/bin/touch '{ran}'\nexec '{sys.executable}' \"$@\"\n", "utf-8")
        target.chmod(0o755)
        bin_dir = self.install / "runtime" / self.name() / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "python3.13").symlink_to(target)
        on_path = self.root / "path"
        on_path.mkdir()
        (on_path / "python3.13").symlink_to(sys.executable)
        result = self.run_steps(f"search_path='{on_path}'\nfind_python", marker="owned")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("安装目录里的 Python 存在但不能用", result.stderr)
        self.assertFalse(ran.exists())
        self.assertNotIn("PYTHON", result.stdout)
        self.assertNotIn("URL", result.stdout)

    def test_owned_runtime_failing_probe_stops(self):
        # runtime 在但解释器探测失败：同样报错停下，PATH 上有可用的 Python 也不用。
        bin_dir = self.install / "runtime" / self.name() / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "python3.13").write_text("#!/bin/sh\nexit 1\n", "utf-8")
        (bin_dir / "python3.13").chmod(0o755)
        on_path = self.root / "path"
        on_path.mkdir()
        (on_path / "python3.13").symlink_to(sys.executable)
        result = self.run_steps(f"search_path={on_path}\nfind_python", marker="owned")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("安装目录里的 Python 存在但不能用", result.stderr)
        self.assertNotIn("PYTHON", result.stdout)
        self.assertNotIn("URL", result.stdout)

    def test_owned_install_without_runtime_searches_path(self):
        # 没有本版本的 runtime（从未下载过，或固定版本已更换）：照常在 PATH 上找。
        (self.install / "runtime" / "cpython-old").mkdir(parents=True)
        on_path = self.root / "path"
        on_path.mkdir()
        (on_path / "python3.13").symlink_to(sys.executable)
        result = self.run_steps(f"search_path={on_path}\nfind_python", marker="owned")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"PYTHON {on_path}/python3.13\n", result.stdout)
        self.assertNotIn("URL", result.stdout)

    def test_curl_ignores_user_config(self):
        # -q 只有作为第一个参数时才让 curl 不读 ~/.curlrc。
        source = SCRIPT.read_text("utf-8")
        self.assertIn("    /usr/bin/curl -q --proto '=https' ", source)

    def test_dry_run_downloads_then_cleans_up_and_succeeds(self):
        # 整个 install_main 空跑：下载、核对，结束时删掉临时目录，退出码为 0（trap 不能读已消失的局部变量）。
        release = self.root / "release"
        release.mkdir()
        script = SCRIPT.read_text("utf-8").replace("/bin/launchctl ", '"$TEST_LAUNCHCTL" ')
        (release / "install_mac.sh").write_text(script, "utf-8")
        (release / "install_snapshot.py").write_text(
            "import sys\nif '--tray-choice' in sys.argv: print('off')\n", "utf-8")
        (release / "config.example.json").write_text("{}", "utf-8")
        launchctl = self.root / "launchctl"
        launchctl.write_text("#!/bin/bash\n[[ $1 == print ]] && exit 113\nexit 2\n", "utf-8")
        launchctl.chmod(0o700)
        runner = self.root / "dry-run.sh"
        runner.write_text("""source "$1"; shift
mac_python_sha256_aarch64=$TEST_DIGEST mac_python_sha256_x86_64=$TEST_DIGEST
fetch_python_archive() { /bin/cp -- "$TEST_ARCHIVE" "$2"; }
find_python() { download_python; }
install_main "$@"
""", "utf-8")
        target = self.home / "dry"
        env = {"DOTBRIDGE_LANG": "zh", "PATH": "/usr/bin:/bin", "HOME": str(self.home), "TMPDIR": str(self.tmp),
               "TEST_ARCHIVE": str(self.archive), "TEST_DIGEST": self.digest, "TEST_LAUNCHCTL": str(launchctl)}
        result = subprocess.run(["/bin/bash", str(runner), str(release / "install_mac.sh"), "--backend", "claude",
                                 "--no-tray", "--dry-run", "--install-dir", str(target), "--label", "test.dry"],
                                env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"实际安装时把下载的 Python 放进 {target}/runtime/{self.name()}", result.stdout)
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertFalse(target.exists())

    def test_unowned_directory_runtime_is_ignored(self):
        bin_dir = self.install / "runtime" / self.name() / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "python3.13").symlink_to(sys.executable)
        result = self.run_steps("find_python")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(f"PYTHON {bin_dir}/python3.13\n", result.stdout)
        self.assertIn("URL https://", result.stdout)


if __name__ == "__main__":
    unittest.main()
