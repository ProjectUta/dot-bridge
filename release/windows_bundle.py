"""Assemble the x64 Windows payload only in a fresh release staging directory."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from urllib.request import urlopen
import zipfile


def fetch(pin, folder, reviews):
    name = pin["archive"]
    url = pin["url"]
    digest = pin["sha256"]
    if (not name or Path(name).name != name or not url.startswith("https://")
            or f"{digest}  release/downloads/{name}" not in reviews.splitlines()):
        raise ValueError(f"Unreviewed Windows input: {name}")
    path = folder / name
    check = hashlib.sha256()
    remaining = pin["size_bytes"]
    with urlopen(url, timeout=90) as source, path.open("xb") as out:
        while chunk := source.read(1024 * 1024):
            remaining -= len(chunk)
            if remaining < 0:
                raise ValueError(f"Oversized download: {name}")
            check.update(chunk)
            out.write(chunk)
    if remaining or check.hexdigest() != digest:
        raise ValueError(f"Size or SHA-256 mismatch: {name}")
    return path


def dependencies(tree, work, version, env):
    # Only the builder venv has absolute launchers. Ship PBS with its own
    # site-packages so the normal runtime/cpython/python.exe entry stays movable.
    base = tree / "runtime/cpython"
    python = base / "python.exe"

    def run(*args):
        subprocess.run(args, cwd=work, env=env, check=True)

    run(python, "-IB", "-m", "venv", work / "builder")
    pip = [work / "builder/Scripts/python.exe", "-IB", "-m", "pip", "--isolated",
           "--disable-pip-version-check", "--no-cache-dir", "install", "--require-hashes",
           "--no-compile", "--no-deps", "--only-binary=:all:"]
    run(*pip, "-r", work / "requirements-ui-build.txt")
    # Only proxy_tools has no wheel. Its sdist and build backend are locked.
    target = work / "site"
    run(*pip, "--no-binary=proxy_tools", "--no-build-isolation", "--target", target,
        "-r", work / "requirements-ui.txt")
    site = base / "Lib/site-packages"
    site.mkdir(parents=True, exist_ok=True)
    for item in target.iterdir():
        if item.name.lower() not in ("scripts", "bin"):
            item.rename(site / item.name)
    run(python, "-IB", "-c",
        "import ssl, sys, sysconfig, webview, clr, cffi, bottle, proxy_tools; "
        "assert sys.version.split()[0] == sys.argv[1] and sysconfig.get_platform() == 'win-amd64'", version)


def launchers(files, tree, work, env):
    compiler = Path(env["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    source = work / "Launcher.cs"
    source.write_bytes(files["release/Launcher.cs"])
    for name, symbol in (("Dot Bridge", "OPEN"), ("Uninstall", "UNINSTALL")):
        subprocess.run([compiler, "/nologo", "/target:winexe", "/optimize+", "/define:" + symbol,
                        "/win32icon:" + str(tree / "swall/web/app.ico"),
                        "/out:" + str(tree / (name + ".exe")), source], check=True, env=env)


def python_version(pin, files):
    """The python component's version in runtime/portable.json: CPython's, then a digest of all that goes into it
    (the archive, and the packages requirements-ui*.txt put in its site-packages). Installed copies compare versions
    only (Setup, the in-app update): a new build or new packages under the same CPython is a new version they take."""
    digest = hashlib.sha256(b"\0".join((pin["sha256"].encode("ascii"), files["requirements-ui.txt"],
                                        files["requirements-ui-build.txt"]))).hexdigest()[:12]
    return f"{pin['version']}+{digest}"


def bundle(files, tree):
    if sys.platform != "win32":
        raise SystemExit("Build the portable Windows release on Windows x64")
    work = tree.parent / "downloads"
    work.mkdir()
    env = dict(os.environ, TEMP=str(work), TMP=str(work), TMPDIR=str(work),
               PIP_CONFIG_FILE=os.devnull, SOURCE_DATE_EPOCH="946684800")
    launchers(files, tree, work, env)
    pins = json.loads(files["release/windows.json"])
    metadata = json.loads(files["swall/runtime_manifest.json"])
    runtime = tree / "runtime"
    runtime.mkdir()
    for key in ("python", "mingit", "gh"):
        pin = pins[key]
        entry = metadata[key]
        asset = entry["artifacts"]["windows-x86_64"]
        if entry["version"] != pin["version"] or asset["sha256"] != pin["sha256"]:
            raise ValueError(f"Stale runtime metadata: {key}")
        archive = fetch(pin, work, files["release/reviewed-binaries.txt"].decode())
        if key == "python":
            with tarfile.open(archive) as tar:
                tar.extractall(work, filter="data")
            (work / "python").rename(tree / "runtime/cpython")
        else:
            name = "git" if key == "mingit" else key
            folder = runtime / f"{name}-{pin['version']}"
            with zipfile.ZipFile(archive) as source:
                source.extractall(folder)
            if not any((folder / path).is_file() for path in (
                    ["cmd/git.exe"] if name == "git" else ["bin/gh.exe", "gh.exe"])):
                raise ValueError(f"Missing {name}.exe")
            (folder / ".dotbridge-sha256").write_bytes(pin["sha256"].encode())
    for cache in (tree / "runtime/cpython").rglob("__pycache__"):
        shutil.rmtree(cache)
    if not (tree / "runtime/cpython/pythonw.exe").is_file():
        raise ValueError("Missing pythonw.exe")
    for name in ("requirements-ui-build.txt", "requirements-ui.txt"):
        (work / name).write_bytes(files[name])
    dependencies(tree, work, pins["python"]["version"], env)
    versions = {key: pin["version"] for key, pin in pins.items()}
    versions["python"] = python_version(pins["python"], files)
    (runtime / "portable.json").write_bytes(json.dumps(versions, sort_keys=True).encode())
    (tree / "installed_commit.txt").write_bytes((tree / "swall/VERSION").read_bytes())
    for folder in [tree / "runtime/cpython/Lib/site-packages",
                   *(p for p in runtime.iterdir() if p.is_dir())]:
        size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
        print(f"{folder.name}: {size / 2**20:.1f} MiB")
