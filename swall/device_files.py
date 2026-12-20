"""Local attachment lifecycle. Only verified message ids can address a transfer."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
import ctypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from . import backends, device_attachments as files, device_cloud, device_protocol as p
from . import device_repo, device_scan, device_staging, device_thumbs, i18n, private_dir, settings as prefs
from .device_paths import receive_folder
from .state import FileLock, LockBusy, safe_child

POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="device-file")
BUSY = set()
GUARD = threading.Lock()
FAILED = "文件校验失败"
DELETED = "云端已删除"
WARNING = "删除后所有设备都无法重新下载，已保存的本地文件不受影响"
STALE = "设备消息已变化，请重新同步并核对"
BAD_ACTION = "无效的设备操作"
ACTIVE = ("waiting", "downloading", "scanning")


def entries(state):
    data = state.get("devices", {})
    if data.get("status") != "active":
        return
    for item in data.get("messages", {}).values():
        for i, info in enumerate(item.get("files", [])):
            yield item["id"] + "-" + str(i), item, info


def lookup(state, key):
    for current, item, info in entries(state):
        if current == key:
            return item, info
    raise ValueError(STALE)


def record(state, key):
    return state.get("device_files", {}).get(key, {})


def remember_sources(state, task):
    # Originals are private preview sources, never actionable downloaded copies.
    mid = p.digest(p.canonical(task["envelope"]))
    for index, source in enumerate(task["sources"]):
        if device_thumbs.supported(source):
            row = state.setdefault("device_files", {}).setdefault(f"{mid}-{index}", {})
            row["source"] = source["path"]


def update(store, key, **values):
    with store.edit() as state:
        lookup(state, key)
        state.setdefault("device_files", {}).setdefault(key, {}).update(values)
    return state


def partial(store, key):
    directory = safe_child(store.data, "device-downloads")
    if not directory.exists():
        try:
            private_dir.create(directory)
        except FileExistsError:
            pass
    return safe_child(directory, key + ".part")


def mark(path):
    if os.name == "nt":
        with open(str(path) + ":Zone.Identifier", "wb") as stream:
            stream.write(b"[ZoneTransfer]\r\nZoneId=3\r\n")
    elif sys.platform == "darwin":
        quarantine = f"0083;{int(time.time()):x};Dot Bridge;".encode()
        # Python only has os.setxattr on Linux.
        setxattr = ctypes.CDLL(None, use_errno=True).setxattr
        setxattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t,
                             ctypes.c_uint32, ctypes.c_int]
        if setxattr(os.fsencode(path), b"com.apple.quarantine", quarantine, len(quarantine), 0, 0):
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), str(path))


def save(source, folder, name, info):
    p.require(files.basename(name) == name, files.INVALID)
    folder.mkdir(parents=True, exist_ok=True)
    p.require(folder.resolve() == folder, files.INVALID)
    # Stage on the target volume. Only expose the final name after verification
    # and quarantine, and never replace an existing file in a collision race.
    target = tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False)
    staged = Path(target.name)
    try:
        with target, source.open("rb") as src:
            shutil.copyfileobj(src, target, 1024**2)
        p.require(staged.stat().st_size == info["size"] and files.checksum(staged) == info["sha256"], FAILED)
        mark(staged)
        return publish(staged, folder, name)
    finally:
        staged.unlink(missing_ok=True)


def publish(staged, folder, name):
    for i in range(10000):
        suffix = Path(name).suffix
        extra = f" ({i})" if i else ""
        stem = Path(name).stem
        while stem and len((stem + extra + suffix).encode()) > 255:
            stem = stem[:-1]
        p.require(stem, files.INVALID)
        dest = safe_child(folder, files.basename(stem + extra + suffix))
        try:
            if os.name == "nt":
                staged.rename(dest)  # Windows rename fails if dest exists.
            else:
                os.link(staged, dest)
        except FileExistsError:
            continue
        return dest
    raise ValueError(files.INVALID)


def save_folder(store, value):
    if value is None:
        return receive_folder(store)
    p.require(isinstance(value, str) and value.isprintable(), files.INVALID)
    folder = Path(value)
    p.require(folder.is_absolute() and ".." not in folder.parts, files.INVALID)
    return folder.resolve()


def destination(store, data, sender, project=None):
    try:
        settings = backends.read_settings(store.data)
    except FileNotFoundError:
        settings = {}
    folder = save_folder(store, prefs.value(settings, "device_save_dir"))
    if project:
        from .projects import folder_name
        dest = safe_child(folder, folder_name(project["name"]))
        p.require(dest != store.data, files.INVALID)
        return dest
    name = next(m["name"] for m in data["members"] if m["id"] == sender)
    try:
        p.require(files.basename(name) == name and name.casefold() not in (".git", ".bridge"))
    except ValueError:
        name = sender
    dest = safe_child(folder, name)
    return safe_child(folder, sender) if dest == store.data else dest


def keep(store, key, path, *, scan_passed=False):
    state = store.read()
    item, info = lookup(state, key)
    folder = destination(store, state["devices"], item["from"], item.get("project"))
    dest = save(path, folder, info["name"], info)
    update(store, key, state="saved", path=str(dest), reason="", progress=100, scan_passed=scan_passed)
    path.unlink(missing_ok=True)


def fetch(cloud, info, path, progress):
    offset = path.stat().st_size if path.exists() else 0
    size = info["size"]
    if offset < size or not path.exists():
        try:
            response = cloud.request(f'/assets/{info["asset"]}', binary=True, offset=offset)
        except device_cloud.InvalidRange:
            return False
        with response:
            if response.status == 200:
                offset = 0
            elif (response.status != 206 or response.headers.get("Content-Range")
                  != f"bytes {offset}-{size-1}/{size}"):
                return False
            start = offset
            with path.open("ab" if offset else "wb") as stream:
                while chunk := response.read(256 * 1024):
                    offset += len(chunk)
                    if offset > size:
                        return False
                    stream.write(chunk)
                    progress(offset * 100 // max(1, size))
            # A truncated HTTP body can resume. A complete but shorter asset
            # is a verification failure, not a permanent retry loop.
            length = response.headers.get("Content-Length")
            if (length is not None and offset - start < int(length)) or (response.status == 206 and offset < size):
                raise OSError(device_cloud.OFFLINE)
    return offset == size and files.checksum(path) == info["sha256"]


def receive(config, store, key, cloud):
    from .device_mail import FIELDS, OPTIONAL
    state = store.read()
    item, info = lookup(state, key)
    data = state["devices"]
    me = data["repo"]["me"]
    # Workers can start well after collect(). Recheck the exact cached envelope
    # against the current roster before using any asset ID or partial file.
    envelope = {k: item[k] for k in FIELDS | OPTIONAL if k in item}
    members = {m["id"]: m for m in data["members"]}
    p.require(FIELDS <= envelope.keys() and p.digest(p.canonical(envelope)) == item["id"]
              and me in (item["from"], item["to"]) and item["to"] in members
              and item["from"] in members, STALE)
    p.verify(members[item["from"]]["public"], "letter", envelope)
    files.validate(item["files"])
    path = partial(store, key)
    last = 0

    def progress(value):
        nonlocal last
        if value > last:
            update(store, key, progress=value)
            last = value

    update(store, key, state="downloading", progress=0, reason="")
    if not fetch(cloud, info, path, progress):
        path.unlink(missing_ok=True)
        update(store, key, state="verify_failed", reason=FAILED, progress=0, failure=p.now())
        return
    update(store, key, state="scanning", progress=100)
    lookup(store.read(), key)
    reason, notice = device_scan.scan(config, store, me, path, info["name"])
    update(store, key, notice=notice)
    if reason:
        update(store, key, state="risky", reason=reason)
    else:
        keep(store, key, path, scan_passed=True)


@contextmanager
def slot(store):
    # CLI and desktop processes share both slots.
    for number in range(2):
        lock = FileLock(store.data / f"device-transfer-{number}.lock", stale_after=None)
        try:
            lock.__enter__()
        except LockBusy:
            continue
        try:
            yield
        finally:
            lock.__exit__(None, None, None)
        return
    raise LockBusy(device_cloud.OFFLINE)


def missing(store, key, item, info, assets):
    # A same-name replacement has a different ID. Never follow it or mistake
    # it for an intentional deletion of the signed asset.
    name = device_cloud.asset_name(item["files"].index(info) + 1, info)
    if any(a["name"] == name for a in assets):
        if record(store.read(), key).get("state") == "verify_failed":
            return
        update(store, key, state="verify_failed", reason=FAILED, progress=0, failure=p.now())
    else:
        latest = update(store, key, deleted=True)
        cleanup_thumb(store, latest, info)


def worker(config, store, key, identity):
    try:
        with FileLock(store.data / (key + ".lock"), stale_after=None), slot(store):
            state = store.read()
            item, info = lookup(state, key)
            row = record(state, key)
            if row.get("deleted") or row.get("state", "waiting") not in ACTIVE:
                return
            try:
                cloud = device_cloud.Cloud(config, state["devices"]["repo"])
                try:
                    receive(config, store, key, cloud)
                except device_cloud.Missing:
                    release = cloud.request("/" + str(info["release"]))
                    if any(a["id"] == info["asset"] for a in release["assets"]):
                        raise
                    partial(store, key).unlink(missing_ok=True)
                    missing(store, key, item, info, release["assets"])
            except Exception:
                update(store, key, state="waiting", reason=device_cloud.OFFLINE)
    except (LockBusy, ValueError):
        pass
    finally:
        with GUARD:
            BUSY.discard(identity)


def schedule(config, store, key):
    identity = (store.data, key)
    with GUARD:
        if identity not in BUSY:
            BUSY.add(identity)
            POOL.submit(worker, config, store, key, identity)


def prune_partials(store, active):
    """A removed envelope leaves no bubble through which to discard its partial."""
    directory = safe_child(store.data, "device-downloads")
    for path in directory.glob("*.part"):
        key = path.stem
        if key in active or not re.fullmatch(r"[0-9a-f]{64}-[0-9]", key):
            continue
        try:
            with FileLock(store.data / (key + ".lock"), stale_after=None):
                # A newer sync might have added the message since enumeration.
                state = store.read()
                if state.get("devices", {}).get("status") == "active" and not any(
                        current == key for current, _, _ in entries(state)):
                    safe_child(directory, path.name).unlink(missing_ok=True)
        except (LockBusy, OSError, ValueError):
            continue


def sync(config, store):
    state = store.read()
    rows = list(entries(state))
    prune_partials(store, {key for key, _, _ in rows})
    if not rows:
        return
    repo = state["devices"]["repo"]
    # Asset deletion changes no git ref. Reconcile on full sync, including saved copies.
    try:
        releases = device_cloud.Cloud(config, repo).releases()
        live = {r["id"]: r["assets"] for r in releases if r["draft"]}
    except (OSError, RuntimeError, ValueError, device_cloud.Missing):
        live = None
    for key, item, info in rows:
        local = record(state, key)
        if local.get("deleted"):
            if not local_path(local) and not local_path(local, "source"):
                cleanup_thumb(store, state, info)
            continue
        assets = live.get(info["release"], []) if live is not None else None
        if assets is not None and not any(a["id"] == info["asset"] for a in assets):
            try:
                with FileLock(store.data / (key + ".lock"), stale_after=None):
                    if record(store.read(), key).get("state") in ACTIVE + ("risky",):
                        partial(store, key).unlink(missing_ok=True)
                    missing(store, key, item, info, assets)
            except (LockBusy, ValueError):
                pass
            continue
        default = "waiting" if item["to"] == repo["me"] else "sent"
        if local.get("state", default) in ACTIVE:
            schedule(config, store, key)


def local_path(row, field="path"):
    path = Path(row[field]) if row.get(field) else None
    if path and path.is_file() and not path.is_symlink():
        return path


def cleanup_thumb(store, state, info):
    """A digest may still be in use by another message or queued original."""
    if not device_thumbs.supported(info):
        return
    digest = info["sha256"]
    try:
        cache = device_thumbs.cache_path(store, digest)
        if not cache.is_file():
            return
        for key, _, other in entries(state):
            if other["sha256"] == digest and device_thumbs.supported(other):
                row = record(state, key)
                if local_path(row) or local_path(row, "source"):
                    return
        for task in state["outbox"].values():
            if task["kind"] == "device" and any(s["sha256"] == digest and local_path(s)
                                                for s in task.get("sources", ())):
                return
        cache.unlink(missing_ok=True)
    except (ValueError, OSError):
        pass


def view(store, state, key, item, info, lang, task=None, index=0):
    row = record(state, key)
    local = local_path(row)
    sent = state["devices"]["repo"]["me"] == item["from"] != item["to"]
    status = row.get("state", "sent" if sent else "waiting")
    reason = row.get("reason", "")
    progress = row.get("progress", 100 if sent else 0)
    if task:
        current = task.get("uploading", 1)
        status = "sending" if "sig" in item or index < current else "uploading"
        progress = 100 if status == "sending" else task.get("progress", 0) if index == current else 0
        if task.get("last_error"):
            status, reason = "upload_failed", task["last_error"]
    elif row.get("deleted"):
        status, reason = "cloud_deleted", DELETED
    elif status == "saved" and not local:
        status = "local_deleted"
    thumb = None
    if device_thumbs.supported(info):
        if local and row.get("state") == "saved" and row.get("scan_passed") is True:
            thumb = device_thumbs.thumbnail(store, local, info)
        elif sent and row.get("state", "sent") == "sent":
            source = local_path(info) if task else local_path(row, "source")
            if source:
                thumb = device_thumbs.thumbnail(store, source, info, outgoing=True)
        if row.get("deleted") and not thumb:
            cleanup_thumb(store, state, info)
    return dict(id=key, name=info["name"], size=info["size"], kind=device_scan.kind(info["name"]),
                state=status, progress=progress, reason=i18n.diagnostic(reason or row.get("notice"), lang) or "",
                notice=i18n.diagnostic(row.get("notice"), lang) or "", thumb=thumb, local=bool(local))


def listing(store):
    state = store.read()
    lang = i18n.current(store.data)
    rows = []
    for key, item, info in entries(state):
        row = record(state, key)
        if row.get("deleted"):
            if not local_path(row) and not local_path(row, "source"):
                cleanup_thumb(store, state, info)
            continue
        rows.append(dict(view(store, state, key, item, info, lang), sender=item["from"], to=item["to"], at=item["at"]))
    return dict(ok=True, files=sorted(rows, key=lambda f: f["at"], reverse=True),
                total=sum(f["size"] for f in rows))


def verify_binding(config, store, repo):
    current = device_repo.binding(config, store, repo["key"])
    p.require(current | {"me": repo["me"]} == repo, device_repo.HOST_ERROR)


def delete(config, store, ids, preview_hash, confirmed):
    from . import devices
    p.require(isinstance(ids, list) and ids and all(isinstance(k, str) for k in ids)
              and len(ids) == len(set(ids)), BAD_ACTION)
    with FileLock(store.data / "devices.lock", stale_after=None):
        state = store.read()
        selected = [dict(lookup(state, key)[1], id=key) for key in ids]
        p.require(all(not record(state, key).get("deleted") for key in ids), STALE)
        repo = state["devices"]["repo"]
        plan = dict(action="delete_assets", key=repo["key"], repo_id=repo["repo_id"], me=repo["me"],
                    files=selected, warning=WARNING)
        if preview_hash is None:
            p.require(confirmed is False, BAD_ACTION)
            return devices._preview(store, plan, None)
        p.require(confirmed is True, BAD_ACTION)
        devices._preview(store, plan, preview_hash)
        snap = device_repo.current(config, store, state["devices"])
        p.require(snap.status == "active", STALE)
        from .device_mail import collect
        checked = collect(config, state["devices"], snap)
        for key in ids:
            item, _ = lookup(state, key)
            original = checked.get(item["id"])
            p.require(original and original.get("files") == item["files"], STALE)
        cloud = device_cloud.Cloud(config, repo)
        releases = {}
        for key in ids:
            item, info = lookup(state, key)
            rid = info["release"]
            if rid not in releases:
                releases[rid] = cloud.request(f"/{rid}")
            release = releases[rid]
            name = device_cloud.asset_name(item["files"].index(info) + 1, info)
            p.require(release["draft"] and release["tag_name"] == device_cloud.tag(item)
                      and any(a["id"] == info["asset"] and a["name"] == name for a in release["assets"]), STALE)
        with ExitStack() as locks:
            for key in ids:
                locks.enter_context(FileLock(store.data / (key + ".lock"), stale_after=None))
            for f in selected:
                key = f["id"]
                try:
                    cloud.request(f'/assets/{f["asset"]}', "DELETE")
                except device_cloud.Missing:
                    pass
                partial(store, key).unlink(missing_ok=True)
                latest = update(store, key, deleted=True)
                cleanup_thumb(store, latest, f)
        return dict(ok=True)


def launch(path, reveal):
    if os.name == "nt":
        if reveal:
            subprocess.Popen(["explorer.exe", "/select,", str(path)])
        else:
            os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)] if reveal else ["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent if reveal else path)])


def action(config, store, key, operation, path=None, confirmed=False):
    p.require(isinstance(key, str), BAD_ACTION)
    if operation in ("cancel", "retry"):
        with store.edit() as state:
            job = key.partition("-")[0]
            task = state["outbox"].get(job)
            data = state.get("devices", {})
            p.require(data.get("status") == "active" and task and task.get("sources") and task["kind"] == "device"
                      and task["envelope"]["from"] == data["repo"]["me"]
                      and key in {f"{job}-{i+1}" for i in range(len(task["sources"]))}, BAD_ACTION)
            if operation == "retry":
                task.update(status="pending", next_attempt=0, last_error="")
            else:
                p.require("sig" not in task["envelope"] or task["status"] == "failed", BAD_ACTION)
                del state["outbox"][job]
        if operation == "cancel":
            device_staging.cleanup(store, task["sources"])
            for source in task["sources"]:
                cleanup_thumb(store, state, source)
        return dict(ok=True, queued=operation == "retry")
    lookup(store.read(), key)
    with FileLock(store.data / (key + ".lock"), stale_after=None):
        state = store.read()
        item, info = lookup(state, key)
        row = record(state, key)
        if operation == "redownload":
            p.require(not row.get("deleted"), DELETED)
            verify_binding(config, store, state["devices"]["repo"])
            partial(store, key).unlink(missing_ok=True)
            update(store, key, state="waiting", reason="", progress=0, path=None, scan_passed=False)
        elif operation in ("keep_anyway", "discard"):
            p.require(row.get("state") == "risky" and not row.get("deleted"), BAD_ACTION)
            if operation == "keep_anyway":
                p.require(confirmed is True, BAD_ACTION)
                keep(store, key, partial(store, key))
            else:
                partial(store, key).unlink(missing_ok=True)
                latest = update(store, key, state="discarded", reason="", progress=0)
                cleanup_thumb(store, latest, info)
        else:
            local = local_path(row)
            p.require(local and row.get("state") == "saved", BAD_ACTION)
            p.require(files.checksum(local) == info["sha256"], files.CHANGED)
            if operation == "save_as":
                if path is None:
                    path = str(save_folder(store, None) / info["name"])
                p.require(isinstance(path, str) and Path(path).is_absolute()
                          and Path(path).suffix.lower() == Path(info["name"]).suffix.lower(), files.INVALID)
                folder = save_folder(store, str(Path(path).parent))
                save(local, folder, Path(path).name, info)
            else:
                p.require(operation in ("open", "reveal"), BAD_ACTION)
                launch(local, operation == "reveal")
    if operation == "redownload":
        schedule(config, store, key)
    return dict(ok=True)
