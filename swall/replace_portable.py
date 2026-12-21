"""Staging and detached replacement. The worker supplies receipt helpers when isolated."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import time
import uuid
import zipfile

if __package__:
    from .remove_portable import RECEIPT, package_names


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def prepare(asset, files):
    names = package_names(files)
    if not {"main.py", "Dot Bridge.exe", "Uninstall.exe", "swall"} <= names or "runtime" in {n.casefold() for n in names}:
        raise ValueError("Incomplete code release")
    stage = asset.parent / "new"
    stage.mkdir()
    with zipfile.ZipFile(asset) as z:
        if sorted(z.namelist()) != sorted(files) or len(set(n.casefold() for n in files)) != len(files):
            raise ValueError("Package contents differ from signed manifest")
        for name, expected in files.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with z.open(name) as src, path.open("xb") as out:
                shutil.copyfileobj(src, out)
            if digest(path) != expected:
                raise ValueError(name)
    if json.loads((stage / RECEIPT).read_bytes()) != {n: h for n, h in files.items() if n != RECEIPT}:
        raise ValueError(RECEIPT)
    return stage


COMPONENTS = {"python": "cpython", "mingit": "git", "gh": "gh"}
VERSIONS = "runtime/portable.json"


def component_dir(key, version):
    if not isinstance(version, str) or not re.fullmatch(r"[0-9][A-Za-z0-9.+_-]*[A-Za-z0-9]", version):
        raise ValueError("Invalid runtime version")
    return "runtime/" + (COMPONENTS[key] if key == "python" else f"{COMPONENTS[key]}-{version}")


def extract_component(asset, stage, key, version):
    folder = stage / component_dir(key, version)
    with zipfile.ZipFile(asset) as z:
        # These paths are relative to one component, where names such as
        # Tools are legitimate. Check traversal under a synthetic prefix.
        for name in z.namelist():
            if Path(name).anchor:
                raise ValueError(name)
            package_names(["component/" + name])
        for name in z.namelist():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with z.open(name) as source, path.open("xb") as output:
                shutil.copyfileobj(source, output)
    required = {"python": ("python.exe", "pythonw.exe"), "mingit": ("cmd/git.exe",), "gh": ("bin/gh.exe",)}
    if key == "gh" and (folder / "gh.exe").is_file():
        return
    if not all((folder / f).is_file() for f in required[key]):
        raise ValueError("Incomplete runtime component")


def swap(root, stage, restart):
    def inventory(base):
        files = json.loads((base / RECEIPT).read_bytes())
        if not isinstance(files, dict):
            raise ValueError(RECEIPT)
        package_names(files)
        return {f for f in files if f.split("/")[0].casefold() != "runtime"} | {RECEIPT}

    old, new = inventory(root), inventory(stage)
    if (stage / VERSIONS).is_file():
        before = json.loads((root / VERSIONS).read_bytes())
        after = json.loads((stage / VERSIONS).read_bytes())
        old.add(VERSIONS)
        new.add(VERSIONS)
        for key in COMPONENTS:
            if before.get(key) != after[key]:
                if key in before:
                    old.add(component_dir(key, before[key]))
                new.add(component_dir(key, after[key]))
    backup = stage.parent / "old"
    backup.mkdir()
    moved, placed, created = [], [], []
    try:
        for name in sorted(old | new):
            target = root / name
            if target.resolve() != target or (target.is_dir() and not name.startswith("runtime/")):
                raise ValueError(name)
            if os.path.lexists(target):
                if name not in old or (target / ".git").exists():
                    raise FileExistsError(target)
                saved = backup / name
                saved.parent.mkdir(parents=True, exist_ok=True)
                target.rename(saved)
                moved.append(name)
            if name in new:
                source = stage / name
                if source.resolve() != source or (source.is_dir() and not name.startswith("runtime/")):
                    raise ValueError(name)
                for parent in reversed(target.parents):
                    if parent.is_relative_to(root) and not parent.exists():
                        parent.mkdir()
                        created.append(parent)
                source.rename(target)
                placed.append(name)
        restart(root)
    except BaseException:
        # A second locked file must not prevent the rest from being restored.
        # Never discard the backup if any undo operation could not complete.
        errors = []
        for names, src, dest in ((placed, root, stage), (moved, backup, root)):
            for name in reversed(names):
                try:
                    (src / name).rename(dest / name)
                except OSError as error:
                    errors.append(error)
        for parent in reversed(created):
            try:
                parent.rmdir()
            except OSError as error:
                errors.append(error)
        if errors:
            raise OSError(backup) from errors[0]
        shutil.rmtree(backup)
        raise


def restart(root):
    registration = runpy.run_path(str(Path(__file__).with_name("registration.py")))
    launcher = root / "Dot Bridge.exe"
    subprocess.run([root / "runtime/cpython/python.exe", "-IB", "main.py", "--help"],
                   cwd=root, check=True, capture_output=True, timeout=25,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    # Best effort: a moved folder or an entry another Setup rewrote never rolls the update back.
    restore = registration["update_version"](root)
    try:
        subprocess.run([launcher, "--updated", uuid.uuid4().hex], cwd=root, check=True)
    except BaseException:
        restore()
        raise


def apply(root, stage):
    if (stage.resolve() != stage or stage.parent.parent != root / "data/update/stage"
            or stage.name != "new" or (root / ".git").exists()):
        raise ValueError(stage)
    # An update may have been requested by a separate window. Wait for
    # the resident's entire shutdown (including the scheduler grace period).
    import msvcrt
    for _ in range(150):
        try:
            lock = root / "data/tray.lock"
            if lock.exists():
                with lock.open("rb") as handle:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            break
        except OSError:
            time.sleep(.2)
    else:
        raise TimeoutError(root)
    try:
        swap(root, stage, restart)
    except Exception:
        if not (stage.parent / "old").exists():
            subprocess.Popen([root / "Dot Bridge.exe"], cwd=root)
        raise
    shutil.rmtree(stage.parent, ignore_errors=True)
