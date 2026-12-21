"""Install the reviewed UI lock files into the deployment's venv."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile


def _locations():
    """swall.locations beside this file (run as a script with -I, its folder is not on sys.path)."""
    if str(Path(__file__).resolve().parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    from swall import locations
    return locations


# The real path of the interpreter a venv was built on. Run inside the venv and by this script.
# Printed as ASCII-escaped JSON: a pipe on Windows uses the ANSI code page, which may not
# encode the path, and a failed probe would rebuild a healthy venv on every install.
IDENTITY = ("import json, os, sys; print(json.dumps(os.path.normcase(os.path.realpath("
            "getattr(sys, '_base_executable', sys.executable)))))")


def text(zh, en, ja):
    """One of the three, by the language the installer passes in DOTBRIDGE_LANG; English without one."""
    return {"zh": zh, "ja": ja}.get(os.environ.get("DOTBRIDGE_LANG"), en)


def interpreter_identity():
    return os.path.normcase(os.path.realpath(getattr(sys, "_base_executable", sys.executable)))


def can_probe_venv(destination, env):
    # A Windows venv launcher starts the interpreter named in pyvenv.cfg.
    # During migration, do not run an external (or missing) base even for a probe.
    if os.name != "nt":
        return True
    base = Path(interpreter_identity())
    if not base.is_relative_to(_locations().runtime_dir(destination.resolve())):
        return True
    for line in (env / "pyvenv.cfg").read_text("utf-8", errors="replace").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip().lower() == "home":
            return Path(value.strip()) == base.parent
    return False


def restore(destination, backup):
    if (backup / "changed").exists() or (backup / "previous").exists():
        env = _locations().venv_dir(destination)
        if env.exists():
            env.rename(backup / "incomplete")
        if (backup / "previous").exists():
            (backup / "previous").rename(env)
        (backup / "changed").unlink(missing_ok=True)


def close_review_windows(destination, release):
    print(text(f"更换 venv 前停止本安装的审核窗口：{destination}",
               f"Stopping this installation's review window before replacing venv: {destination}",
               f"venv を置き換える前に、このインストールの確認画面を終了します：{destination}"), flush=True)
    if os.name == "nt":
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        command = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                   str(release / "swall/tray/startup_windows.ps1"), "-Operation", "close-review", "-Root"]
    elif sys.platform == "darwin":
        command = ["/bin/bash", str(release / "install_mac.sh"), "--close-review"]
    else:
        return
    subprocess.run([*command, str(destination)], check=True)


def prepare(destination, release, backup, *, close_review=False):
    env = _locations().venv_dir(destination)
    python = _locations().venv_python(destination)
    locks = [release / name for name in ("requirements-ui-build.txt", "requirements-ui.txt")]
    digest = hashlib.sha256(b"\0".join(p.read_bytes() for p in locks)).hexdigest()
    stamp = env / ".safety-wall-requirements"
    if os.path.lexists(env):
        info = env.lstat()
        linked = os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        if not stat.S_ISDIR(info.st_mode) or linked or not (env / "pyvenv.cfg").is_file():
            raise ValueError(text(f"需要安装目录内的普通 venv：{env}",
                                  f"venv must be an ordinary virtual environment in the installation folder: {env}",
                                  f"venv はインストール先フォルダー内の通常の仮想環境にしてください：{env}"))
        if (python.is_file() and stamp.is_file() and stamp.read_text("ascii").strip() == digest
                and can_probe_venv(destination, env)):
            # Reuse only a venv built on the interpreter running this script: after the pinned
            # runtime changes, the old venv still works but would keep the old Python underneath.
            try:
                found = json.loads(subprocess.run([str(python), "-ISB", "-c", IDENTITY],
                                                  check=True, capture_output=True).stdout.decode("ascii"))
            except (OSError, subprocess.CalledProcessError, ValueError):
                found = None  # The launcher may outlive its base interpreter.
            if found == interpreter_identity():
                return
    backup.mkdir(exist_ok=True)
    if env.exists():
        if close_review:
            close_review_windows(destination, release)
        env.rename(backup / "previous")
    try:
        (backup / "changed").touch()
        # Build at the final path. Generated scripts can contain absolute interpreter paths.
        subprocess.run([sys.executable, "-I", "-m", "venv", str(env)], check=True)
        # --isolated ignores PIP_NO_CACHE_DIR, so pip would otherwise cache wheels in the user's
        # profile, outside the install directory, where uninstall cannot tell them apart.
        pip = [str(python), "-I", "-m", "pip", "--isolated", "--disable-pip-version-check",
               "--no-cache-dir", "install", "--require-hashes", "--no-deps"]
        subprocess.run([*pip, "--only-binary=:all:", "-r", str(locks[0])], check=True)
        subprocess.run([*pip, "--no-build-isolation", "-r", str(locks[1])], check=True)
        subprocess.run([str(python), "-I", "-c", "import webview"], check=True)
        stamp.write_text(digest + "\n", encoding="ascii")
    except BaseException:
        restore(destination, backup)
        raise


def utf8_stdio():
    # See main.utf8_stdio: piped output on a Windows whose ANSI code page lacks simplified Chinese (cp932,
    # cp950, cp1252, ...), or output under a non-UTF-8 macOS locale such as SJIS, would crash on the messages.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and stream.encoding.lower().replace("-", "") != "utf8":
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


if __name__ == "__main__":
    utf8_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--restore", action="store_true")
    args = parser.parse_args()
    release = Path(__file__).resolve().parent
    close_review = os.environ.get("SAFETY_WALL_CLOSE_REVIEW") == "1"
    if args.restore:
        restore(args.destination, args.backup)
    elif args.backup:
        prepare(args.destination, release, args.backup, close_review=close_review)
    else:
        with tempfile.TemporaryDirectory(dir=args.destination) as temporary:
            prepare(args.destination, release, Path(temporary), close_review=close_review)
