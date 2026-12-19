"""Pure validation of signed attachment metadata and local send manifests."""
import hashlib
from pathlib import Path
import re

from .device_protocol import HASH, require

LIMIT = 2 * 1024**3
INVALID = "文件名无效"
SIZE = "最多选择 10 个普通文件，每个不超过 2 GiB，请先压缩文件夹"
CHANGED = "文件已变化，请重新选择"


def basename(name):
    require(isinstance(name, str), INVALID)
    name = name.replace("\\", "/").split("/")[-1]
    require(0 < len(name) <= 255 and name.isprintable() and ".." not in name
            and not name.endswith((" ", ".")) and not re.search(r'[<>:"|?*]', name)
            and not re.fullmatch(r"CON|PRN|AUX|NUL|CLOCK\$|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]",
                                 name.split(".")[0].strip(), re.I), INVALID)
    return name


def validate(files):
    require(isinstance(files, list) and 1 <= len(files) <= 10, SIZE)
    seen = set()
    for f in files:
        require(isinstance(f, dict) and set(f) == {"name", "size", "sha256", "release", "asset"})
        require(basename(f["name"]) == f["name"], INVALID)
        require(type(f["size"]) is int and 0 <= f["size"] <= LIMIT, SIZE)
        require(isinstance(f["sha256"], str) and HASH.fullmatch(f["sha256"]))
        require(all(type(f[k]) is int and 0 < f[k] < 2**63 for k in ("asset", "release")))
        require(f["release"] == files[0]["release"] and f["asset"] not in seen)
        seen.add(f["asset"])


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024**2), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest(paths):
    require(isinstance(paths, list) and len(paths) <= 10, SIZE)
    result = []
    for value in paths:
        require(isinstance(value, str) and value, SIZE)
        path = Path(value).absolute()
        require(path.is_file() and not path.is_symlink(), SIZE)
        size = path.stat().st_size
        require(size <= LIMIT, SIZE)
        result.append(dict(path=str(path), name=basename(path.name), size=size, sha256=checksum(path)))
    return result


def metadata(sources, release=1):
    # Provisional IDs only for preflight size and schema checks. Never signed.
    return [dict(name=s["name"], size=s["size"], sha256=s["sha256"], release=release, asset=i)
            for i, s in enumerate(sources, 1)]
