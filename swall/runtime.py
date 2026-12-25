"""Private Git and GitHub CLI packages for setup."""
from contextlib import nullcontext
from datetime import date
from functools import lru_cache
import hashlib
from http.client import IncompleteRead
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler
import zipfile

from . import locations, private_dir, toolrun
from .state import write_json

MANIFEST = json.loads(Path(__file__).with_name("runtime_manifest.json").read_text("utf-8"))
MINIMUM = {"git": (2, 32)}
# The effective gh minimum is the first build supporting all of these flags.
# Probe local help so backports and stripped builds are classified correctly.
GH_FLAGS = {"status": ("--active", "--hostname", "--json"),
            "login": ("--hostname", "--git-protocol", "--web"),
            "logout": ("--hostname", "--user")}
MAX_DOWNLOAD = 128 * 1024**2
READ_TIMEOUT = 30
SPEED_WINDOW = 60
MAX_EXPANDED = 1024**3


class Cancelled(Exception):
    pass


class SetupError(RuntimeError):
    """Only fixed, public diagnostics may cross the setup API."""


@lru_cache(maxsize=1)
def host():
    if os.name == "nt":
        import ctypes
        process, native = ctypes.c_ushort(), ctypes.c_ushort()
        kernel = ctypes.windll.kernel32
        if not kernel.IsWow64Process2(ctypes.c_void_p(-1), ctypes.byref(process), ctypes.byref(native)):
            raise SetupError("无法确定 Windows 架构")
        return {0x8664: "windows-x86_64", 0xAA64: "windows-aarch64"}.get(native.value)
    if sys.platform == "darwin":
        arm = subprocess.run(["/usr/sbin/sysctl", "-n", "hw.optional.arm64"], capture_output=True,
                             timeout=5).stdout.strip() == b"1"
        return "macos-aarch64" if arm else "macos-x86_64"
    return None


def package(name):
    if name not in ("git", "gh"):
        raise SetupError("只能安装 git 或 gh")
    target = host()
    if not target:
        return None
    if target.startswith("windows"):
        target = "windows-x86_64"  # Also under Windows 11 x64 emulation.
    source = "gh" if name == "gh" else "mingit" if target.startswith("windows") else "dugite-native"
    pin = MANIFEST[source]
    return dict(pin["artifacts"][target], source=source, version=pin["version"],
                release_date=pin["release_date"], target=target)


def age(release):
    days = (date.today() - date.fromisoformat(release)).days if release else None
    return dict(release_date=release, age_days=days, update_recommended=days is not None and days >= 90)


def python_status(root):
    # W1 records the PBS build date in the base interpreter directory on both platforms.
    base = Path(sys.base_prefix).resolve()
    release = None
    if base == locations.bundled_python_dir(root):
        release = MANIFEST["python"]["release_date"]
    elif base.is_relative_to(locations.runtime_dir(root)):
        match = re.search(r"cpython-[\d.]+\+(\d{4})(\d\d)(\d\d)-", str(base))
        if match:
            release = "-".join(match.groups())
    minimum = (3, 11) if os.name == "nt" else (3, 10)
    return dict(available=minimum <= sys.version_info[:2] <= (3, 14),
                version=platform.python_version(), **age(release))


def _https(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in {
            "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}:
        raise SetupError("下载地址或重定向不受信任")


class _Delivery(HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(pin, progress):
    _https(pin["url"])
    total = pin["size_bytes"]
    if not 0 < total <= MAX_DOWNLOAD:
        raise SetupError("下载超出大小限制")
    archive = io.BytesIO()
    truncated = "下载不完整（download truncated），请重试"
    try:
        with build_opener(_Delivery()).open(pin["url"], timeout=READ_TIMEOUT) as response:
            length = response.headers.get("Content-Length")
            if length is not None:
                if not re.fullmatch(r"[0-9]{1,10}", length.strip()) or int(length) > total:
                    raise SetupError("下载大小与清单不符")
                if int(length) < total:
                    raise SetupError(truncated)
            start, previous = time.monotonic(), 0
            # read1 returns after one socket read, even if the peer trickles bytes.
            while chunk := response.read1(256 * 1024):
                size = archive.tell() + len(chunk)
                if size > total:
                    raise SetupError("下载超出大小限制")
                archive.write(chunk)
                progress("download", received=size, total=total)
                elapsed = time.monotonic() - start
                if elapsed >= SPEED_WINDOW:
                    if size - previous < 1024 * elapsed:
                        raise TimeoutError
                    start, previous = time.monotonic(), size
    except (IncompleteRead, ConnectionResetError) as error:
        raise SetupError(truncated) from error
    except (TimeoutError, URLError) as error:
        if isinstance(error, URLError) and not isinstance(error.reason, TimeoutError):
            raise
        raise SetupError("下载超时，请重试") from error
    if archive.tell() != total:
        raise SetupError(truncated)
    progress("verify")
    if hashlib.sha256(archive.getbuffer()).hexdigest() != pin["sha256"]:
        raise SetupError("SHA-256 校验失败，请重试或更新 Dot Bridge")
    archive.seek(0)
    return archive


def _tar_links(stage, links):
    # All directories and regular files are complete before any link exists.
    # Hardlinks are archive-root relative. Symlinks are relative to the link.
    try:
        for path, target, symbolic in links:
            base = path.parent if symbolic else stage
            if (not target or target.startswith("/") or "\\" in target or ":" in target
                    or not (base / target).resolve().is_relative_to(stage)
                    or os.path.lexists(path)):
                raise SetupError("归档链接越界或与文件冲突")
            if not symbolic:
                source = (stage / target).resolve(strict=True)
                if not source.is_file():
                    raise SetupError("归档硬链接目标无效")
                os.link(source, path)
        for path, target, symbolic in links:
            if symbolic:
                path.symlink_to(target)
        # A later symlink can change the meaning of an earlier link's '..'.
        for path, _, _ in links:
            if not path.resolve(strict=True).is_relative_to(stage):
                raise SetupError("归档链接最终指向包外")
    except (OSError, RuntimeError) as error:
        raise SetupError("归档链接无效或越界") from error


def _extract(archive, stage, progress, *, zipped):
    seen = set()
    links = []
    expanded = 0
    with (zipfile.ZipFile(archive) if zipped else tarfile.open(fileobj=archive, mode="r:gz")) as src:
        for item in (src.infolist() if zipped else src):
            progress("extract")
            if zipped:
                name, size, mode = item.orig_filename, item.file_size, item.external_attr >> 16
                directory = item.is_dir()
                allowed = (stat.S_IFMT(mode) in (0, stat.S_IFREG, stat.S_IFDIR)
                           and not item.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            else:
                name, size, mode = item.name, item.size, item.mode
                directory = item.isdir()
                allowed = directory or item.isreg() or item.issym() or item.islnk()
            if not allowed:
                raise SetupError("归档包含链接或特殊文件，已拒绝安装")
            if directory and name in (".", "./"):
                continue
            parts = name.removeprefix("./").removesuffix("/").split("/")
            if any(not part or part.endswith((".", " ")) or re.search(r'[\\:<>"|?*\x00-\x1f]', part)
                   or re.match(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)", part) for part in parts):
                raise SetupError("归档含不安全路径")
            key = "/".join(parts).casefold()
            if key in seen:
                raise SetupError("归档路径重复")
            seen.add(key)
            expanded += size
            if size < 0 or expanded > MAX_EXPANDED or len(seen) > 50000:
                raise SetupError("归档展开超出限制")
            path = stage.joinpath(*parts)
            if directory:
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if not zipped and (item.issym() or item.islnk()):
                links.append((path, item.linkname, item.issym()))
                continue
            with (src.open(item) if zipped else src.extractfile(item)) as data, path.open("xb") as out:
                shutil.copyfileobj(data, out)
            path.chmod(0o755 if mode & 0o111 else 0o644)
    if links:
        _tar_links(stage, links)


def _entry(folder, name, pin):
    if pin["target"].startswith("windows"):
        paths = ["cmd/git.exe"] if name == "git" else ["bin/gh.exe", "gh.exe"]
    else:
        paths = ["bin/git"] if name == "git" else [pin["archive"][:-4] + "/bin/gh", "bin/gh"]
    for relative in paths:
        entry = folder / relative
        if entry.is_file() and (entry.resolve() == entry or (
                pin["source"] == "dugite-native" and entry.resolve().is_relative_to(folder))):
            return entry
    raise SetupError("归档缺少程序入口")


def version(tools, name):
    result = tools.run(name, ["--version"], timeout=10, cwd=tools.root)
    match = re.match(rf"{name} version (\d+\.\d+\.\d+(?:\.windows\.\d+)?)(?:\s|$)",
                     result.stdout.decode("utf-8", "replace"))
    if result.returncode or not match or tuple(map(int, match[1].split(".")[:2])) < MINIMUM.get(name, (0, 0)):
        raise SetupError(f"{name} 无法运行或版本太旧")
    if name == "gh":
        for action, required in GH_FLAGS.items():
            help_text = tools.run("gh", ["auth", action, "--help"], timeout=10, cwd=tools.root)
            flags = set(re.findall(rb"--[a-z-]+", help_text.stdout))
            if help_text.returncode or any(flag.encode() not in flags for flag in required):
                raise SetupError("gh 缺少必要选项，请安装 2.107.0")
    return match[1]


def _check(root, name, pin, folder):
    try:
        entry = _entry(folder, name, pin)
        tools = toolrun.Tools({name + "_path": str(entry)}, root=root)
        if version(tools, name) != pin["version"]:
            raise SetupError("程序版本与清单不匹配")
        if pin["source"] == "dugite-native":
            remote = folder / "libexec/git-core/git-remote-https"
            if not remote.is_file() or not os.access(remote, os.X_OK):
                raise SetupError("缺少 git-remote-https")
    except (OSError, subprocess.SubprocessError, SetupError, ValueError) as error:
        if pin["source"] == "dugite-native":
            raise SetupError("dugite-native Git 自检失败，请检查签名、Gatekeeper、隔离属性和 HTTPS 组件") from error
        raise
    return entry


def _folder(root, name, pin):
    return locations.runtime_dir(root) / f"{name}-{pin['version']}"


def _receipt(folder):
    path = folder / ".dotbridge-sha256"
    if not os.path.lexists(path):
        path = folder / ".sage-sha256"
    if path.resolve() != path or not path.is_file():
        raise SetupError("本地运行时缺少匹配的安装记录")
    return path.read_text("ascii")


def private_entry(root, name):
    pin = package(name)
    if not pin:
        return None
    folder = _folder(root, name, pin)
    if not os.path.lexists(folder):
        return None
    if folder.resolve() != folder or _receipt(folder) != pin["sha256"]:
        raise SetupError("本地运行时缺少匹配的安装记录")
    return str(_entry(folder, name, pin))


def detect(root, config, name):
    pin = package(name)
    result = dict(available=False, download=pin if pin and "url" in pin else None, version=None, **age(None))
    try:
        folder = _folder(root, name, pin) if pin else None
        tools = toolrun.Tools(config, root=root)
        path = Path(tools.path(name))
        result["found"] = True  # there is a program; without "available" it cannot be used as it is
        private = path.is_relative_to(locations.runtime_dir(root))
        actual = version(tools, name)
        release = None
        if private:
            if folder and path.is_relative_to(folder):
                if actual != pin["version"]:
                    raise SetupError("私有程序版本不匹配")
                release = pin["release_date"]
            else:
                record = config.get("runtime_versions", {}).get(name, {})
                if record.get("version") == actual:
                    release = record.get("release_date")
        result.update(available=True, version=actual, private=private, **age(release))
    except (OSError, ValueError, subprocess.SubprocessError, SetupError) as error:
        result["error"] = str(error) if isinstance(error, SetupError) else f"找不到可用的 {name}"
        if isinstance(error, subprocess.TimeoutExpired):
            result["late"] = True   # it is there and did not answer in time: not known to be unusable
        if pin and pin["source"] == "dugite-native" and folder.exists():
            result["found"] = True
            result["error"] += "，请检查 dugite-native 签名、Gatekeeper 和隔离属性"
    return result


def install(root, name, *, report=lambda **kw: None, cancelled=lambda: False, guard=nullcontext):
    pin = package(name)
    if not pin:
        raise SetupError("暂不支持此平台")
    if pin["target"].startswith("windows") or "url" not in pin:
        raise SetupError("请重新解压完整的 Dot Bridge 便携包")
    root = root.resolve()
    dest = _folder(root, name, pin)
    runtime = dest.parent
    if runtime.resolve() != runtime or dest.resolve() != dest:
        raise SetupError("运行时目录不允许链接")

    def progress(phase, **fields):
        report(phase=phase, **fields)
        if cancelled():
            raise Cancelled()

    with private_dir.staging(root, ".setup-") as tmp:
        stage = tmp / "package"
        reuse = dest.exists()
        if reuse:
            if _receipt(dest) != pin["sha256"]:
                raise SetupError("目标目录已有其他文件")
            stage = dest
        else:
            progress("download")
            with _download(pin, progress) as archive:
                stage.mkdir(mode=0o700)
                _extract(archive, stage, progress, zipped=pin["archive"].endswith(".zip"))
            with (stage / ".dotbridge-sha256").open("x", encoding="ascii") as receipt:
                receipt.write(pin["sha256"])
        progress("check")
        relative = _check(root, name, pin, stage).relative_to(stage)
        with guard():
            if locations.config_path(root).exists():
                config = toolrun.configuration(root)
            else:
                template = toolrun.ROOT / "config.example.json"
                config = dict(json.loads(template.read_text("utf-8-sig")), repos=[])
            config[name + "_path"] = str(dest / relative)
            config.setdefault("runtime_versions", {})[name] = {
                key: pin[key] for key in ("version", "release_date", "source")}
            progress("publish")
            created = moved = False
            try:
                if not reuse:
                    if not runtime.exists():
                        private_dir.create(runtime)
                        created = True
                    if runtime.resolve() != runtime or os.path.lexists(dest):
                        raise SetupError("目标目录已变化")
                    stage.rename(dest)
                    moved = True
                write_json(locations.config_path(root), config)
            except BaseException:
                if moved:
                    dest.rename(stage)
                if created:
                    runtime.rmdir()
                raise
        return config
