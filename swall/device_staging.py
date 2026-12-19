"""Private, bounded browser attachment copies. The outbox owns queued files."""
import base64
from contextlib import suppress
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
from threading import Lock
import time
import uuid

from . import device_attachments as files, private_dir
from .device_paths import staging_folder
from .device_protocol import require
from .state import _plain_directory, safe_child

CHUNK = 4 * 1024**2
STAGE_ID = re.compile("[0-9a-f]{32}")


def cleanup(store, sources):
    # Only unlink individual files in our own per-stage directories.
    for source in sources:
        path = Path(source["path"])
        with suppress(OSError, ValueError):
            if (STAGE_ID.fullmatch(path.parent.name) and path.parent.parent == staging_folder(store)
                    and _plain_directory(path.parent)):
                path.unlink(missing_ok=True)
                path.parent.rmdir()


def prune(store):
    with suppress(OSError, ValueError):
        root = staging_folder(store)
        if not _plain_directory(root):
            return
        protected = {Path(s["path"]).parent for task in store.read()["outbox"].values()
                     if "sig" not in task.get("envelope", {}) for s in task.get("sources", [])}
        cutoff = time.time() - 86400
        for directory in root.iterdir():
            if (directory in protected or not STAGE_ID.fullmatch(directory.name)
                    or not _plain_directory(directory)):
                continue
            with suppress(OSError):
                paths = list(directory.iterdir())
                if max(p.lstat().st_mtime for p in [directory, *paths]) < cutoff:
                    for path in paths:
                        path.unlink()
                    directory.rmdir()


@dataclass
class Stage:
    path: Path
    size: int
    offset: int = 0
    digest: object = field(default_factory=hashlib.sha256)
    finished: bool = False


class Staging:
    def __init__(self, store):
        self.store = store
        self.lock = Lock()
        self.pending = {}
        prune(store)

    def begin(self, name, size):
        name = files.basename(name)
        require(type(size) is int and 0 <= size <= files.LIMIT, files.SIZE)
        with self.lock:
            self.store.data.mkdir(parents=True, exist_ok=True)
            root = staging_folder(self.store)
            if not root.exists():
                private_dir.create(root)
            require(_plain_directory(root), files.INVALID)
            key = uuid.uuid4().hex
            directory = root / key
            private_dir.create(directory)
            try:
                path = safe_child(directory, name)
                path.touch(exist_ok=False)
            except Exception:
                directory.rmdir()
                raise
            self.pending[key] = Stage(path, size)
            return dict(ok=True, stage_id=key)

    def _active(self, key):
        require(isinstance(key, str), files.INVALID)
        stage = self.pending.get(key)
        require(stage and not stage.finished, files.CHANGED)
        require(staging_folder(self.store, key, stage.path.name) == stage.path, files.INVALID)
        return stage

    def chunk(self, key, offset, data):
        with self.lock:
            stage = self._active(key)
            require(type(offset) is int and offset == stage.offset, files.CHANGED)
            require(isinstance(data, str) and 0 < len(data) <= 4 * ((CHUNK + 2) // 3), files.SIZE)
            raw = base64.b64decode(data, validate=True)
            require(0 < len(raw) <= min(CHUNK, stage.size - offset), files.SIZE)
            with stage.path.open("r+b") as stream:
                require(stream.seek(0, 2) == offset, files.CHANGED)
                stream.write(raw)
            stage.digest.update(raw)
            stage.offset += len(raw)
            return dict(ok=True)

    def finish(self, key, sha256):
        with self.lock:
            stage = self._active(key)
            require(stage.offset == stage.size == stage.path.stat().st_size, files.CHANGED)
            require(sha256 is None or sha256 == stage.digest.hexdigest(), files.CHANGED)
            stage.finished = True
            return dict(ok=True, path=str(stage.path))

    def cancel(self, key):
        require(isinstance(key, str), files.INVALID)
        with self.lock:
            stage = self.pending.pop(key, None)
            if stage:
                cleanup(self.store, [dict(path=stage.path)])
            return dict(ok=True)

    def queued(self, paths):
        with self.lock:
            for key, stage in list(self.pending.items()):
                if str(stage.path) in paths:
                    del self.pending[key]
