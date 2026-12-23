"""Install-local project catalogue. No project files are needed for registration."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
from subprocess import SubprocessError

from . import device_protocol as p
from .device_attachments import basename
from .state import _mutex, read_json, write_json


@contextmanager
def edit(store):
    path = store.data / "projects.json"
    with _mutex(store.data / ".projects.guard"):
        db = read_json(path, {})
        db.setdefault("projects", {})
        db.setdefault("choices", {})
        yield db
        write_json(path, db)


def identifier(path):
    from .locations import bundled
    from .portable import ROOT, local_path
    if bundled(ROOT):
        path = local_path(str(path), ROOT, False)
    return hashlib.sha256(os.fsencode(os.path.normcase(str(path)))).hexdigest()[:32]


def folder_name(name):
    clean = re.sub(r'[<>:"/\\|?*]|\.\.+', "_", name)[:60].strip(" .")
    try:
        p.require(clean.casefold() not in ("git", "bridge") or not name.startswith("."))
        return basename(clean)
    except ValueError:
        return "project-" + identifier(name)[:10]


def validate(tag):
    from .device_project import validate as coordinates
    p.require(isinstance(tag, dict) and set(tag) == {"name", "repo"})
    name = tag["name"]
    p.require(isinstance(name, str) and 0 < len(name) <= 100 and name.isprintable() and name == name.strip())
    if tag["repo"] is not None:
        coordinates(dict(repo=tag["repo"], branch="main", commit="0"*40))


def tag(row):
    value = dict(name=row["name"], repo=row["repo"])
    validate(value)
    return value


def origin(folder):
    """The GitHub repository of a project folder: its origin's, or Dot Bridge's own remote's (device_project)."""
    from .device_project import remote_of
    if (folder / ".git").exists():
        try:
            return remote_of(folder)[1]
        except (ValueError, RuntimeError, OSError, SubprocessError):
            pass


def entry(folder, source, repo):
    row = dict(id=identifier(folder), name=folder.name[:100].strip(), path=str(folder),
               added_by=source, repo=repo)
    tag(row)
    return row


def register(store, folder, source, repo=None, *, branch=None, name=None):
    row = entry(Path(folder).resolve(), source, repo)
    with edit(store) as db:
        old = db["projects"].get(row["id"])
        row.update(last_used=p.now(), added_by=old["added_by"] if old else source)
        if branch and branch.startswith(("projects/", "dotbridge/")):
            db.setdefault("branches", {})[row["id"]] = branch
        if name:
            row["name"] = name
            tag(row)
        db["projects"][row["id"]] = row
    return row


def groups(store, config):
    from .groups import group_github
    linked = {}
    for item in config.get("repos", []):
        if item.get("workdir"):
            folder = Path(item["workdir"]).resolve()
            # A default group's working folder is its repository's clone; another group's may be any project's.
            repo = None if item.get("subgroup") else group_github(item)
            if repo or identifier(folder) not in linked:
                linked[identifier(folder)] = entry(folder, "group", repo or origin(folder))
    if not linked and not (store.data / "projects.json").exists():
        return
    with edit(store) as db:
        rows = db["projects"]
        for key in db.get("linked", []):
            if key not in linked and rows.get(key, {}).get("added_by") == "group":
                forget(db, key)
        for key, row in linked.items():
            if key not in db.get("linked", []) or key in rows:
                rows.setdefault(key, dict(row, last_used=p.now()))
                if row["repo"]:
                    rows[key]["repo"] = row["repo"]
        db["linked"] = list(linked)


def forget(db, key):
    db["projects"].pop(key, None)
    db.get("branches", {}).pop(key, None)
    db["choices"] = {k: v for k, v in db["choices"].items() if v != key}


def branches(store):
    return read_json(store.data / "projects.json", {}).get("branches", {})


def lookup(store, key):
    rows = read_json(store.data / "projects.json", {}).get("projects", {})
    p.require(isinstance(key, str) and key in rows, "项目不存在")
    return rows[key]


def listing(store):
    rows = read_json(store.data / "projects.json", {}).get("projects", {})
    return sorted(rows.values(), key=lambda r: r["last_used"], reverse=True)


def add(store, path, preview_hash, confirmed):
    from .groupadmin import _overlap
    p.require(isinstance(path, str) and Path(path).is_absolute() and Path(path).is_dir(), "请选择项目目录")
    folder = Path(path).resolve()
    p.require(not _overlap(folder, store.data), "项目与数据目录重叠")
    row = entry(folder, "user", origin(folder))
    digest = p.digest(p.canonical(row))
    if preview_hash is None and not confirmed:
        return dict(ok=True, project=row, preview_hash=digest)
    p.require(confirmed is True and digest == preview_hash, "请重新预览")
    return dict(ok=True, project=register(store, folder, "user", row["repo"]))


def choose(store, peer, key):
    members = store.read().get("devices", {}).get("members", [])
    p.require(any(m["id"] == peer for m in members))
    with edit(store) as db:
        if key is not None:
            p.require(isinstance(key, str) and key in db["projects"], "项目不存在")
            db["projects"][key]["last_used"] = p.now()
        db["choices"][peer] = key
    return dict(ok=True, project_id=key)


def follow(store, peer, *, repo=None, folder=None):
    """Point the device chat's project picker at the project a card was sent from or continued in."""
    folder = str(Path(folder).resolve()) if folder else None
    for row in listing(store):
        if (folder and row["path"] == folder) or (not folder and repo and row.get("repo") == repo):
            try:
                choose(store, peer, row["id"])
            except Exception:
                pass
            return row["id"]
    return None

