"""Local file triage before saving. Never execute, render or extract attachments."""
from pathlib import PurePosixPath
import zipfile

from . import analyze, backends, i18n

EXEC = set(("exe msi msp mst bat cmd ps1 psd1 psm1 vbs vbe js jse wsf wsh hta jar scr lnk app pkg dmg "
            "command sh bash zsh csh ksh fish com pif cpl dll sys ocx reg inf url website scf chm iso img "
            "desktop webloc action workflow applescript scpt osascript gadget application appx msix apk "
            "deb rpm run bin so dylib py pyw pyc rb pl mjs cjs svg html htm xhtml library-ms search-ms "
            "ps1xml psc1 psc2 wsc sct msc diagcab appinstaller msixbundle appxbundle xll xla "
            "vhd vhdx settingcontent-ms theme themepack terminal tool scptd osa jnlp").split())
MACRO = set("docm dotm xlsm xltm xlam xlsb pptm ppsm potm ppam sldm doc xls ppt dot xlt".split())
KINDS = {
    "image": "jpg jpeg png gif bmp webp heic tif tiff avif ico",
    "audio": "m4a mp3 aac flac wav ogg opus",
    "video": "mp4 webm mov avi mkv m4v",
    "document": "pdf docx odt txt md rtf epub",
    "spreadsheet": "csv tsv xlsx ods",
    "presentation": "pptx odp",
    "archive": "zip rar 7z gz tar tgz bz2 xz",
    "code": "py rb go rs cpp h java ts css json xml yaml yml toml sql c swift kt lua jsx tsx",
}
ZIP = set("zip jar docx xlsx pptx odt ods odp epub".split()) | MACRO
MAGIC = {
    b"%PDF-": "pdf", b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpg jpeg",
    b"GIF87a": "gif", b"GIF89a": "gif", b"ID3": "mp3", b"fLaC": "flac", b"OggS": "ogg opus",
    b"{\\rtf": "rtf", b"\x49\x49*\0": "tiff tif", b"MM\0*": "tiff tif",
}
DANGEROUS = (b"MZ", b"\x7fELF", b"#!", b"L\0\0\0\x01\x14\x02\0", b"\xd0\xcf\x11\xe0",
             b"\xca\xfe\xba\xbf", b"\xbf\xba\xfe\xca", b"\xbe\xba\xfe\xca",
             b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa", b"\xca\xfe\xba\xbe",
             b"xar!", b"regf", b"Windows Registry Editor", b"[InternetShortcut]")
OPAQUE = (b"\x1f\x8b", b"Rar!\x1a", b"7z\xbc\xaf\x27\x1c", b"BZh", b"\xfd7zXZ\0")
SKIPPED = "未经 AI 审核内容"
EXECUTABLE = "可执行文件或快捷方式"
MISMATCH = "文件类型与扩展名不符"
DOUBLE = "可疑的双扩展名"
ARCHIVE = "压缩包含可执行文件或无法安全检查"
OFFICE = "可能含 Office 宏"
REVIEW = "AI 发现风险或审核失败"


def extension(name):
    return name.rstrip(" .").lower().rpartition(".")[2]


def kind(name):
    ext = extension(name)
    if ext in EXEC or ext in MACRO:
        return "executable"
    return next((key for key, values in KINDS.items() if ext in values.split()), "other")


def archive_risk(path):
    try:
        # Bound the central directory before ZipFile materializes member objects.
        with path.open("rb") as raw:
            end = zipfile._EndRecData(raw)
            if not end or end[4] > 10000 or end[5] < 0 or end[5] > 8 * 1024**2:
                return ARCHIVE
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                entry = PurePosixPath(info.filename.replace("\\", "/"))
                if entry.name.lower() == "vbaproject.bin":
                    return OFFICE
                if (entry.is_absolute() or ".." in entry.parts or ":" in info.filename
                        or any(extension(part) in EXEC | MACRO for part in entry.parts)
                        or info.external_attr >> 16 & 0o170000 == 0o120000
                        or info.flag_bits & 1 or info.compress_type not in (0, 8)):
                    return ARCHIVE
                if not info.is_dir():
                    if info.create_system == 3 and info.external_attr >> 16 & 0o111:
                        return ARCHIVE
                    with archive.open(info) as member:
                        header = member.read(512)
                        if header.startswith(DANGEROUS + OPAQUE + (b"PK\x03\x04",)) or header[257:262] == b"ustar":
                            return ARCHIVE
    except Exception:
        return ARCHIVE
    return ""


def classify(path, name):
    with path.open("rb") as stream:
        head = stream.read(512)
        stream.seek(max(0, path.stat().st_size - 512))
        tail = stream.read(4)
    ext = extension(name)
    parts = [part.strip() for part in name.lower().split(".")]
    known = {v for group in KINDS.values() for v in group.split()} | EXEC | MACRO
    if any(part in EXEC | MACRO for part in parts[1:-1]) or (len(parts) > 2 and parts[-2] in known):
        return DOUBLE
    if ext in MACRO:
        return OFFICE
    if ext in EXEC or head.startswith(DANGEROUS) or tail == b"koly":
        return EXECUTABLE
    if head.startswith((b"PK\x03\x04", b"PK\x05\x06")) or zipfile.is_zipfile(path):
        return archive_risk(path) or ("" if ext in ZIP else MISMATCH)
    # Only ZIP members can be inspected here. Do not clear opaque containers.
    if ext in KINDS["archive"].split() or head[257:262] == b"ustar" or head.startswith(OPAQUE):
        return ARCHIVE
    for signature, allowed in MAGIC.items():
        if head.startswith(signature):
            return "" if ext in allowed.split() else MISMATCH
    if head[4:8] == b"ftyp":
        return "" if ext in "mp4 mov m4v m4a heic avif".split() else MISMATCH
    if head.startswith(b"RIFF"):
        return "" if ext == {b"WAVE": "wav", b"WEBP": "webp", b"AVI ": "avi"}.get(head[8:12]) else MISMATCH
    if ext in ZIP or ext in "png jpg jpeg gif pdf rar 7z flac webp wav m4a mp4".split():
        return MISMATCH
    return ""


def scan(config, store, me, path, name):
    reason = classify(path, name)
    if path.stat().st_size <= 1024**2:
        try:
            data = path.read_bytes()
            text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
        except UnicodeError:
            text = ""
        if text and "\0" not in text:
            backend, _ = backends.selection(config, store.data)
            if backend != "none":
                from .device_mail import _review_text
                body = _review_text(text)
                try:
                    report, error = analyze.analyze_letter(body, config, me=me, backend=backend, data=store.data,
                                                           lang=i18n.current(store.data), body=body)
                except Exception:
                    return reason or REVIEW, SKIPPED
                if error or not report:
                    return reason or REVIEW, SKIPPED
                if report["risk_level"] != "low" or report["suspicious_instructions"]:
                    reason = reason or REVIEW
                return reason, ""
    return reason, SKIPPED
