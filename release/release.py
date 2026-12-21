"""Build offline Release attachments from a manifest-checked Git snapshot.

python release/release.py <commit> <output-dir> --version 1.2.3 [--setup-exe ISCC.exe]
The optional Windows build uses Inno Setup 6.7.4 and its Japanese language file.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

import public_check
import windows_bundle
from bridge_catalog import catalog


GUIDE = "INSTALL-WITH-AI.md"
DOWNLOAD = "https://github.com/ProjectUta/dot-bridge/releases/download"

# Numeric prerelease identifiers, unlike build identifiers, forbid leading zeros.
NUMBER = r"(?:0|[1-9][0-9]*)"
PRERELEASE = rf"(?:{NUMBER}|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
SEMVER = re.compile(
    rf"{NUMBER}\.{NUMBER}\.{NUMBER}"
    rf"(?:-{PRERELEASE}(?:\.{PRERELEASE})*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


MANIFEST = "release/package-manifest.txt"
# What the macOS package adds to MANIFEST: the scripts install_mac.sh installs with (its release_files).
MAC_MANIFEST = "release/package-manifest-mac.txt"
SETUP_FILES = ("DotBridge.iss", "ChineseSimplified.isl")


def code_package(version):
    """The portable Windows app's in-app update: its code and launchers (swall.updates._asset_name)."""
    return f"dot-bridge-windows-{version}.zip"


def mac_package(version):
    """The macOS package, to install with and for the in-app update of every Mac, older ones included (they take
    this name and run the install_mac.sh in it)."""
    return f"dot-bridge-{version}.zip"


def snapshot(revision):
    tree, files = public_check.read_tree(revision)
    # Runtime-only snapshots predate the release directory. Supply just the
    # build inputs for those revisions, never program files from the checkout.
    inputs = {}
    if not any(name.startswith("release/") for name in files):
        paths = [MANIFEST, MAC_MANIFEST, public_check.REVIEWS, *("release/setup/" + n for n in SETUP_FILES)]
        inputs = {name: (public_check.REPO / name).read_bytes() for name in paths}
    elif MANIFEST not in files or MAC_MANIFEST not in files or public_check.REVIEWS not in files:
        raise SystemExit("Missing package manifest or binary reviews in the selected revision")
    reviews = (inputs or files)[public_check.REVIEWS]
    require_clean(public_check.check_files(files | inputs, reviews))
    # Use the selected tree's attributes, including the platform script EOLs.
    archive = public_check.git("archive", "--format=tar", tree)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        package = {m.name: tar.extractfile(m).read() for m in tar if m.isfile()}
    if package.keys() != files.keys():
        raise SystemExit("Archive paths differ from tracked files")
    require_clean(public_check.check_files(package, reviews))
    return package | inputs


def selected(files, manifest=MANIFEST):
    entries = files[manifest].decode("utf-8").splitlines()
    chosen = set()
    for entry in map(str.strip, entries):
        if not entry or entry.startswith("#"):
            continue
        matches = {name for name in files if name == entry or (entry.endswith("/") and name.startswith(entry))}
        if not matches:
            raise SystemExit(f"Missing package manifest entry: {entry}")
        chosen.update(matches)
    return sorted(chosen)


def require_clean(hits):
    if hits:
        raise SystemExit("Public deny scan failed:\n" + "\n".join(hits))


def prepare_package(files, tree, manifest=MANIFEST):
    for name in selected(files, manifest):
        dest = tree / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(files[name])


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_zip(tree, archive):
    names = sorted(p.relative_to(tree).as_posix() for p in tree.rglob("*") if p.is_file())
    with zipfile.ZipFile(archive, "x") as bundle:
        for name in names:
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            with (tree / name).open("rb") as source, bundle.open(entry, "w") as dest:
                shutil.copyfileobj(source, dest)


def render(template, version, filename, digest, mac_digest):
    values = {"VERSION": version, "URL": f"{DOWNLOAD}/v{version}/{filename}", "SHA256": digest,
              "MAC_URL": f"{DOWNLOAD}/v{version}/{mac_package(version)}", "MAC_SHA256": mac_digest}
    for key, value in values.items():
        marker = "{{" + key + "}}"
        if marker not in template:
            raise SystemExit(f"Missing template marker {marker}")
        template = template.replace(marker, value)
    if "{{" in template or "}}" in template:
        raise SystemExit("Unresolved template marker")
    return template


def build_setup(compiler, archive, version, attachments, files):
    payload = archive.parent / "package"
    folder = archive.parent / "setup"
    folder.mkdir()
    for filename in SETUP_FILES:
        (folder / filename).write_bytes(files["release/setup/" + filename])
    setup = folder / "DotBridge.iss"
    # The versions as the payload's runtime/portable.json has them (Python's names its packages too): Setup
    # copies a component only when the installed one is another version.
    versions = json.loads((payload / "runtime/portable.json").read_bytes())
    defines = "".join(f'#define {key}Version "{version}"\n' for key, version in versions.items())
    setup.write_bytes((defines + setup.read_text("utf-8-sig")).encode("utf-8-sig"))
    name = f"DotBridge-Setup-{version}"
    subprocess.run([str(compiler.resolve()), f"/DAppVersion={version}", f"/DPayload={payload}",
                    f"/O{attachments}", f"/F{name}", str(setup)], check=True)
    exe = attachments / (name + ".exe")
    if not exe.is_file() or not exe.stat().st_size:
        raise SystemExit(f"ISCC did not produce {exe.name}")
    digest = file_hash(exe)
    (attachments / (exe.name + ".sha256")).write_bytes(f"{digest}  {exe.name}\n".encode("ascii"))
    print(f"{digest}  {exe.name}")


COMPONENTS = {"python": "cpython", "mingit": "git", "gh": "gh"}


def runtime_assets(runtime, attachments, version, previous):
    result = {}
    versions = json.loads((runtime / "portable.json").read_bytes())
    if not isinstance(versions, dict) or versions.keys() != COMPONENTS.keys():
        raise SystemExit("Unexpected portable runtime inventory")
    for key, component in COMPONENTS.items():
        pin = versions[key]
        folder = component if key == "python" else f"{component}-{pin}"
        name = f"runtime-{component}-{pin}.zip"
        asset = attachments / name
        write_zip(runtime / folder, asset)
        info = dict(name=name, version=pin, release=version,
                    size=asset.stat().st_size, sha256=file_hash(asset))
        prior = previous.get(key)
        if prior and prior["version"] == pin:
            info["release"] = prior["release"]
            if info != prior or not SEMVER.fullmatch(info["release"]):
                raise SystemExit(f"Component changed without a version bump: {key}")
            asset.unlink()
        result[key] = info
    return result


def release_notes(tree, attachments, version, digest):
    base = f"{DOWNLOAD}/v{version}"
    guide = f"{base}/{GUIDE}"
    hashes = {path.name: file_hash(path)
              for path in sorted(attachments.iterdir())}
    rows = "\n".join(f"| [{name}]({base}/{name}) | `{value}` |" for name, value in hashes.items())
    exe = next(attachments.glob("*.exe"), None)
    verify = ""
    if exe:
        verify = (f"\n\n```powershell\nif ((Get-FileHash -LiteralPath './{exe.name}' -Algorithm SHA256).Hash "
                  f"-ne '{hashes[exe.name]}') {{ throw 'SHA-256 mismatch' }}\n```")

    def section(language, install, systems, asset, warning, zip_only, integrity, upgrade, help_text):
        return "\n\n".join([
            f"## {language}", f"**[{install}]({guide})**", systems,
            f"| {asset} | SHA-256 |\n| --- | --- |\n{rows}",
            warning + verify if exe else zip_only, integrity, upgrade, help_text,
        ])

    return "\n".join([
        f"# Dot Bridge {version}\n",
        section("中文", "让 AI 帮你安装",
                "Windows x64 或支持 x64 模拟的 Windows 11 ARM64，需 .NET 4.8，使用系统 WebView2，"
                f"{code_package(version)} 仅用于更新。macOS 用 {mac_package(version)} 安装和更新。",
                "文件",
                "Windows 安装程序未签名，SmartScreen 可能会提醒你。打开前请先用 PowerShell 校验。",
                "此版本不含 Windows 安装程序。",
                "同一发布页的哈希只能核对文件完整性，不能证明发布者身份。校验不符、来源不明或组织策略阻止时请停止。",
                "可在应用内更新，或用完整 Setup 在原目录升级。要移动便携安装，请先退出，再移动整个文件夹。",
                "若安装引导提前关闭，请重新打开 Dot Bridge。安装失败时，保存终端输出或安装日志，按提示补齐所需组件后重试。"),
        section("English", "Install with AI",
                "Windows x64 or Windows 11 ARM64 with x64 emulation requires .NET 4.8. Uses system WebView2. "
                f"{code_package(version)} is an update asset only. macOS installs and updates with {mac_package(version)}.",
                "File",
                "The Windows installer is unsigned. SmartScreen may show a warning. "
                "Verify the file in PowerShell before opening it.",
                "This release has no Windows installer.",
                "Hashes on this page check file integrity but cannot verify the publisher. "
                "Stop if a hash differs, the source is unclear or your organization blocks the installation.",
                "Update in the app or run full Setup in the same folder. Quit before moving the entire portable folder.",
                "If setup closes early, reopen Dot Bridge. If installation fails, save the terminal output "
                "or setup log, fix the problem it reports and try again."),
        section("日本語", "AI にインストールを手伝ってもらう",
                "Windows x64 または x64 エミュレーション対応の Windows 11 ARM64 では、.NET 4.8 が必要です。システムの WebView2 を使用します。"
                f"{code_package(version)} は更新専用です。macOS は {mac_package(version)} でインストール・更新します。",
                "ファイル",
                "Windows インストーラーは未署名のため、SmartScreen の警告が出ることがあります。開く前に PowerShell で検証してください。",
                "このリリースには Windows インストーラーがありません。",
                "このページのハッシュ値でファイルの破損は確認できますが、発行元は確認できません。"
                "値が一致しない場合、入手元が不明な場合、組織のポリシーで禁止されている場合は中止してください。",
                "アプリ内で更新するか、完全版 Setup で同じ場所に更新します。移動時は終了後にフォルダー全体を移してください。",
                "セットアップが途中で閉じたら、Dot Bridge を開き直してください。インストールに失敗したら、"
                "ターミナルの出力かインストールログを保存し、表示された問題を解決してからやり直してください。"),
    ])


def note_sections(text):
    labels = {"中文": "zh", "English": "en", "日本語": "ja", "zh": "zh", "en": "en", "ja": "ja"}
    parts = re.split(r"(?m)^#{1,2}[ \t]+(zh|en|ja|中文|English|日本語)[ \t]*$", text)
    result = {labels[key]: value.strip() for key, value in zip(parts[1::2], parts[2::2])}
    if len(parts) != 7 or len(result) != 3 or not all(result.values()):
        raise SystemExit("Expected three nonempty Markdown sections ## zh, ## en, ## ja")
    return result


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def write_manifest(args, attachments, notes, hashes, reviews, runtime, mac_hashes):
    assets = {p.name: dict(sha256=file_hash(p), size=p.stat().st_size)
              for p in attachments.iterdir() if p.suffix != ".sha256"}
    # files: the Windows code package, which the portable app replaces itself with; mac_files: the macOS package,
    # for a Mac's update preview (older Macs ignore it and compare with files).
    manifest = dict(version=args.version, min_upgrade_from=args.min_upgrade_from,
                    published=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    notes=note_sections((args.notes_file or notes).read_text("utf-8-sig")),
                    assets=assets, files=hashes, mac_files=mac_hashes, runtime=runtime)
    if not args.sign_key:
        manifest["unsigned"] = True
        print("WARNING: UNSIGNED RELEASE. Clients will reject this update!", file=sys.stderr)
    raw = json_bytes(manifest)
    if len(raw) > 8 * 2**20:
        raise SystemExit("release.json exceeds the 8 MiB client limit")
    require_clean(public_check.check_files({"release.json": raw}, reviews))
    (attachments / "release.json").write_bytes(raw)
    if args.sign_key:
        from keys import sign
        signature = json_bytes(sign(args.sign_key, raw))
        require_clean(public_check.check_files({"release.json.sig": signature}, reviews))
        (attachments / "release.json.sig").write_bytes(signature)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit")
    parser.add_argument("output", type=Path, help="new or empty directory")
    parser.add_argument("--version", required=True, help="SemVer without the v prefix")
    parser.add_argument("--setup-exe", type=Path, metavar="ISCC", help="also build Windows setup with ISCC.exe")
    parser.add_argument("--sign-key", type=Path, help="Ed25519 private key (PKCS8 PEM, optionally encrypted)")
    parser.add_argument("--notes-file", type=Path, help="Markdown with ## zh, ## en, ## ja sections")
    parser.add_argument("--min-upgrade-from", help="oldest compatible installed SemVer")
    parser.add_argument("--previous-manifest", type=Path,
                        help="previous published release.json to reuse unchanged component assets")
    parser.add_argument("--first-release", action="store_true",
                        help="sign a release with no earlier release.json to compare its runtime components with")
    args = parser.parse_args(argv)
    # A signed release is published: compare it with the last one, so that a component changed under the same
    # version stops it (runtime_assets) instead of reaching nobody.
    if args.sign_key and not args.previous_manifest and not args.first_release:
        parser.error("a signed release needs --previous-manifest (or --first-release for the very first one)")
    if args.previous_manifest and args.first_release:
        parser.error("--previous-manifest and --first-release exclude each other")
    if args.min_upgrade_from is not None and not SEMVER.fullmatch(args.min_upgrade_from):
        parser.error("expected a SemVer for --min-upgrade-from")
    version = args.version
    if not SEMVER.fullmatch(version):
        parser.error("expected a SemVer version such as 1.2.3 or 1.2.3-rc.1")
    if args.output.exists() and (not args.output.is_dir() or any(args.output.iterdir())):
        parser.error("output must be a new or empty directory")

    require_clean(public_check.scan_worktree())
    files = snapshot(args.commit)
    if "release/windows.json" not in files:
        raise SystemExit("Choose a committed revision containing release/windows.json")
    args.output = args.output.resolve()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        tree = Path(tmp) / "package"
        prepare_package(files, tree)
        catalog(tree)

        archive = Path(tmp) / code_package(version)
        template = (tree / GUIDE).read_text("utf-8")
        (tree / GUIDE).write_text(f"[Download the rendered installation guide for v{version}]"
                                  f"({DOWNLOAD}/v{version}/{GUIDE})\n", encoding="utf-8", newline="\n")
        (tree / "swall/VERSION").write_bytes((version + "\n").encode("ascii"))
        # macOS: the same program with the scripts install_mac.sh installs it with (no launchers, no runtime: it
        # fetches its Python itself). Built apart, so that only the Windows package is beside Setup's payload.
        mac = Path(tmp) / "mac"
        shutil.copytree(tree, mac / "package")
        prepare_package(files, mac / "package", MAC_MANIFEST)
        mac_archive = mac / mac_package(version)
        mac_hashes = {p.relative_to(mac / "package").as_posix(): file_hash(p)
                      for p in (mac / "package").rglob("*") if p.is_file()}
        write_zip(mac / "package", mac_archive)
        mac_digest = file_hash(mac_archive)
        windows_bundle.bundle(files, tree)
        # Keep runtime out of the code receipt and update ZIP.
        runtime = Path(tmp) / "runtime"
        (tree / "runtime").rename(runtime)
        # First-run cleanup and signed updates share this exact file inventory.
        # The receipt excludes itself. Only the external signature covers its digest.
        hashes = {p.relative_to(tree).as_posix(): file_hash(p)
                  for p in tree.rglob("*") if p.is_file()}
        receipt = "swall/update_snapshot.json"
        (tree / receipt).write_bytes(json_bytes(hashes))
        hashes[receipt] = hashlib.sha256((tree / receipt).read_bytes()).hexdigest()
        write_zip(tree, archive)
        digest = file_hash(archive)

        # A ZIP cannot contain its own digest. Include a pinned link inside.
        attachments = Path(tmp) / "attachments"
        attachments.mkdir()
        previous = json.loads(args.previous_manifest.read_bytes()) if args.previous_manifest else {}
        components = runtime_assets(runtime, attachments, version, previous.get("runtime", {}))
        runtime.rename(tree / "runtime")
        if args.setup_exe:
            build_setup(args.setup_exe, archive, version, attachments, files)
        installer = attachments / f"DotBridge-Setup-{version}.exe"
        guide = (render(template, version, installer.name, file_hash(installer), mac_digest) if args.setup_exe else
                 "Update assets only. Use a full Setup release for installation.\n")
        (attachments / GUIDE).write_bytes(guide.encode("utf-8"))
        (attachments / (archive.name + ".sha256")).write_bytes(f"{digest}  {archive.name}\n".encode("ascii"))
        (attachments / (mac_archive.name + ".sha256")).write_bytes(
            f"{mac_digest}  {mac_archive.name}\n".encode("ascii"))
        reviews = files[public_check.REVIEWS]
        generated = {p.name: p.read_bytes() for p in attachments.iterdir() if p.suffix in (".md", ".sha256")}
        generated[GUIDE + ".link"] = (tree / GUIDE).read_bytes()
        generated["swall/VERSION"] = (tree / "swall/VERSION").read_bytes()
        hits = public_check.check_files(generated, reviews)
        if hits:
            raise SystemExit("Release attachments failed the deny scan:\n" + "\n".join(hits))

        archive.rename(attachments / archive.name)
        mac_archive.rename(attachments / mac_archive.name)
        notes = Path(tmp) / "RELEASE-NOTES.md"
        notes.write_bytes(release_notes(tree, attachments, version, digest).encode("utf-8"))
        require_clean(public_check.check_files({notes.name: notes.read_bytes()}, reviews))
        write_manifest(args, attachments, notes, hashes, reviews, components, mac_hashes)
        shutil.copytree(attachments, args.output, dirs_exist_ok=True)
        shutil.copyfile(notes, args.output / notes.name)
        print(f"{digest}  {archive.name}")
        print(f"{mac_digest}  {mac_archive.name}")


if __name__ == "__main__":
    main()
