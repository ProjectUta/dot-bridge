"""Standalone worker. Runs with an isolated copy of PBS, outside the installation."""
import ctypes
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

PROTECTED = {"data", "config.json", "文件", "项目", "tools", "tmp", "cache", ".git", ".bridge"}  # i18n: wire
RECEIPT = "swall/update_snapshot.json"


def _retry_unlink(path, error):
    """Git objects on Windows are read-only. Never chmod a link or a shared file."""
    if os.name != "nt" or not isinstance(error, PermissionError):
        raise error
    info = os.lstat(path)
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not info.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
            or Path(path).resolve(strict=True) != Path(path).absolute()):
        raise error
    os.chmod(path, stat.S_IWRITE)
    os.unlink(path)


def _retry_rmdir(path, error):
    """An empty folder can be read-only too, and Windows then refuses to delete it. Never chmod a link or junction."""
    if os.name != "nt" or not isinstance(error, PermissionError):
        raise error
    info = os.lstat(path)
    if (not stat.S_ISDIR(info.st_mode) or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not info.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
            or Path(path).resolve(strict=True) != Path(path).absolute()):
        raise error
    os.chmod(path, stat.S_IWRITE)
    os.rmdir(path)


def _redirected(path):
    # shutil skips links inside the tree, but would walk through a junction
    # in the path leading to it.
    return os.name == "nt" and path.resolve() != path.absolute()


def unlink(path, *, missing_ok=False):
    if _redirected(path.parent):
        raise OSError(path)
    try:
        path.unlink(missing_ok=missing_ok)
    except PermissionError as error:
        _retry_unlink(path, error)


def rmdir(path):
    try:
        path.rmdir()
    except PermissionError as error:
        _retry_rmdir(path, error)


def rmtree(path, *, ignore_errors=False):
    if _redirected(path):
        if ignore_errors:
            return
        raise OSError(path)

    def onexc(func, name, error):
        try:
            if func is os.unlink:
                _retry_unlink(name, error)
            elif func is os.rmdir:
                _retry_rmdir(name, error)
            else:
                raise error
        except OSError:
            if not ignore_errors:
                raise

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=onexc)
    else:
        shutil.rmtree(path, onerror=lambda func, name, exc: onexc(func, name, exc[1]))


def package_names(files):
    names = set()
    for value in files:
        path = Path(value)
        if (path.anchor or path.as_posix() != value or ".." in path.parts or not path.parts
                or any(p.endswith((" ", ".")) or ":" in p for p in path.parts)
                or any(p.casefold() in {".git", ".bridge"} for p in path.parts)
                or path.parts[0].casefold() in PROTECTED):
            raise ValueError(value)
        names.add(path.parts[0])
    return names


def remove(root, names):
    failures = []
    for name in names:
        path = root / name
        try:
            relative = Path(name)
            if (relative.anchor or not relative.parts or ".." in relative.parts
                    or relative.parts[0].casefold() in (".git", ".bridge")
                    or path.resolve() != path or not path.is_relative_to(root)):
                raise ValueError(path)
            if path.is_dir():
                rmtree(path)
            else:
                unlink(path, missing_ok=True)
            if os.path.lexists(path):
                raise OSError(path)
        except (OSError, ValueError) as e:
            # The plan puts mutable trees first. Keep the launcher, runtime,
            # configuration and receipt for another uninstall if one is busy,
            # and the settings, which say what that one keeps.
            return [str(e)]
    parents = {parent for n in names for parent in Path(n).parents if parent.parts}
    for parent in sorted(parents, key=lambda p: -len(p.parts)):
        path = root / parent
        if not parent.anchor and ".." not in parent.parts and path.resolve() == path:
            try:
                rmdir(path)
            except OSError as error:
                if path.exists() and not any(path.iterdir()):
                    failures.append(str(error))
    try:
        if not any(root.iterdir()):
            rmdir(root)
    except OSError as e:
        failures.append(str(e))
    return failures


def left(root, job):
    """After the deleting stopped: a part is gone, and how to go on while all that Uninstall.exe runs is still there
    (its entry in the Windows apps is not: maintenance.clean_entries)."""
    whole = all((root / name).exists() for name in ("Uninstall.exe", "runtime", "main.py", "config.json", RECEIPT))
    return [job["partly"], *([job["again"]] if whole else [])]


def retire(work, manual):
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    subprocess.Popen([shell, "-NoProfile", "-NonInteractive", "-Command",
                      "Wait-Process -Id $env:DB_PID -ErrorAction SilentlyContinue;"
                      "try {Remove-Item -Recurse -Force -LiteralPath $env:DB_WORK -ErrorAction Stop} "
                      "catch {Add-Type -AssemblyName System.Windows.Forms;"
                      "[Windows.Forms.MessageBox]::Show($env:DB_MANUAL+' '+$env:DB_WORK,'Dot Bridge')}"],
                     cwd=work.parent, env=dict(os.environ, DB_PID=str(os.getpid()), DB_WORK=str(work), DB_MANUAL=manual),
                     creationflags=subprocess.CREATE_NO_WINDOW)


def main():
    work = Path(__file__).resolve().parent
    job = json.loads((work / "job.json").read_bytes())
    root = Path(job["root"])
    lines = job["lines"]
    if "stage" not in job:
        failure = job["label"] + " — " + job["manual"] + " "
    deleting = False
    try:
        import _winapi
        (work / "ready").touch()
        for pid in dict.fromkeys([job["pid"], *job.get("windows", [])]):
            try:
                handle = _winapi.OpenProcess(0x100000, False, pid)
            except OSError as error:
                if error.winerror != 87:
                    raise
                continue
            try:
                if _winapi.WaitForSingleObject(handle, 60000):
                    raise TimeoutError(root)
            finally:
                _winapi.CloseHandle(handle)
        # Where maintenance.worker_home put this copy: an update's in data/update, an uninstall's beside the folder.
        home = root / "data/update" if "stage" in job else root.parent
        if root.resolve() != root or work.parent != home or not (root / RECEIPT).is_file():
            raise ValueError(root)
        if "stage" in job:
            import runpy
            replace = runpy.run_path(str(work / "replace_portable.py"), init_globals={
                "package_names": package_names, "RECEIPT": RECEIPT, "rmtree": rmtree,
            })
            replace["apply"](root, Path(job["stage"]))
            lines.append(job["success"])
            return
        deleting = True
        errors = remove(root, job["names"])
        lines.extend([*(failure + e for e in errors), *left(root, job)] if errors else ["✓ " + str(root)])
    except Exception as error:
        if "stage" in job:
            lines.extend([job["failure"], str(job["stage"])])
        else:
            lines.extend([failure + str(error), *(left(root, job) if deleting else job["closed"])])
    finally:
        if lines:
            ctypes.windll.user32.MessageBoxW(None, "\n".join(lines), "Dot Bridge", 0)
        try:
            retire(work, job["manual"])
        except OSError as error:
            ctypes.windll.user32.MessageBoxW(None, f'{job["manual"]} {work}\n{error}', "Dot Bridge", 16)


def utf8_stdio():
    # The detached worker cannot import helpers from the installation it replaces.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


if __name__ == "__main__":
    utf8_stdio()
    main()
