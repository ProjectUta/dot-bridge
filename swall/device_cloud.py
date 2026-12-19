"""Private draft releases. Only the original GitHub request gets a credential."""
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, HTTPRedirectHandler, build_opener

from . import device_attachments as files, device_protocol as p, device_staging, send

OFFLINE = "文件传输失败，请重试"


class Missing(Exception):
    pass


class InvalidRange(Exception):
    pass


class SecureRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.get_method() != "GET" or not newurl.startswith("https://"):
            raise OSError(OFFLINE)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Cloud:
    def __init__(self, config, repo):
        self.config = config
        self.base = "/repos/" + repo["key"] + "/releases"
        self.opener = build_opener(SecureRedirect())
        self.token = None

    def request(self, suffix, method="GET", body=None, *, size=None, offset=0, binary=False):
        try:
            if self.token is None:
                exe, gh = send.gh_command(self.config, None, timeout=20)
                self.token = gh([exe, "auth", "token", "--hostname", "github.com"]).decode().strip()
            host = "uploads" if size is not None else "api"
            headers = {"Accept": "application/octet-stream" if binary else "application/vnd.github+json"}
            if offset:
                headers["Range"] = f"bytes={offset}-"
            if size is not None:
                headers.update({"Content-Length": str(size), "Content-Type": "application/octet-stream"})
            elif body is not None:
                body = p.canonical(body)
                headers["Content-Type"] = "application/json"
            req = Request(f"https://{host}.github.com{self.base}{suffix}", body, headers, method=method)
            req.add_unredirected_header("Authorization", "Bearer " + self.token)
            response = self.opener.open(req, timeout=90)
            if binary:
                return response
            with response:
                return json.loads(response.read() or b"null")
        except HTTPError as exc:
            exc.close()
            if exc.code == 404:
                raise Missing from None
            if binary and exc.code == 416:
                raise InvalidRange from None
        except (OSError, RuntimeError, HTTPException, subprocess.SubprocessError, ValueError):
            pass
        raise send.DeliveryOffline(OFFLINE) from None

    def releases(self):
        page = 1
        while True:
            batch = self.request(f"?per_page=100&page={page}")
            yield from batch
            if len(batch) < 100:
                break
            page += 1

    def upload(self, rid, name, source, progress):
        digest = hashlib.sha256()

        def chunks():
            with Path(source["path"]).open("rb") as stream:
                total = 0
                while chunk := stream.read(1024**2):
                    total += len(chunk)
                    p.require(total <= source["size"], files.CHANGED)
                    digest.update(chunk)
                    yield chunk
                    progress(total)
                p.require(total == source["size"], files.CHANGED)

        # A cancelled progress callback must release the Windows file handle
        # before the outbox retries cleanup.
        stream = chunks()
        try:
            asset = self.request(f"/{rid}/assets?name={name}", "POST", stream, size=source["size"])
        finally:
            stream.close()
        p.require(digest.hexdigest() == source["sha256"], files.CHANGED)
        return asset


def asset_name(index, info):
    return f'{index}-{info["sha256"][:16]}'


def tag(row):
    return f'dbf-{row["from"]}-{row["seq"]}'


def checkpoint(store, task, **values):
    with store.edit() as state:
        live = state["outbox"].get(task["id"])
        p.require(live and live["status"] == "pending", OFFLINE)
        live.update(values)
        task.update(values)


def upload(cloud, store, task, member):
    """Called under devices.lock after the private binding and recipient checks."""
    row = task["envelope"]
    label = tag(row)
    sources = task["sources"]
    release = None
    if task.get("release"):
        try:
            release = cloud.request("/" + str(task["release"]))
        except Missing:
            pass
    if not release:
        # Reconcile even a crash between POST and recording the new id.
        release = next((r for r in cloud.releases() if r["tag_name"] == label and r["draft"]), None)
    if not release:
        release = cloud.request("", "POST", dict(tag_name=label, name=label, draft=True, body=""))
        # Record ownership separately from the job. Cancellation can race
        # the POST, and another draft can have the same tag.
        p.require(type(release["id"]) is int and release["id"] > 0)
        with store.edit() as state:
            state.setdefault("device_drafts", {})[str(release["id"])] = label
    rid = release["id"]
    p.require(type(rid) is int and rid > 0 and release["draft"] and release["tag_name"] == label)
    checkpoint(store, task, release=rid, last_error="")
    assets = {a["name"]: a for a in release["assets"]}
    metadata = files.metadata(sources, rid)
    for i, (source, f) in enumerate(zip(sources, metadata), 1):
        name = asset_name(i, source)
        asset = assets.get(name)
        if asset and asset["state"] == "starter":
            cloud.request(f'/assets/{int(asset["id"])}', "DELETE")
            asset = None
        if not asset:
            p.require(files.manifest([source["path"]]) == [source], files.CHANGED)
            checkpoint(store, task, uploading=i, progress=0)

            def progress(count):
                percent = count * 100 // max(1, source["size"])
                if percent != task["progress"]:
                    checkpoint(store, task, progress=percent)

            try:
                asset = cloud.upload(rid, name, source, progress)
            finally:
                if task["id"] not in store.read()["outbox"]:
                    device_staging.cleanup(store, sources)
        p.require(asset["name"] == name and type(asset["size"]) is int
                  and asset["size"] == source["size"] and asset["state"] == "uploaded"
                  and (not asset.get("digest") or asset["digest"] == "sha256:" + source["sha256"]), files.CHANGED)
        f["asset"] = asset["id"]
    files.validate(metadata)
    signed = p.sign(p.load_seed(store, member), "letter", dict(row, files=metadata))
    checkpoint(store, task, envelope=signed, progress=100)
    device_staging.cleanup(store, sources)


def cleanup(cloud, me, protected, owned, now=None):
    cutoff = (time.time() if now is None else now) - 86400
    removed = []
    for r in list(cloud.releases()):
        name = r["tag_name"]
        rid = r["id"]
        if (r["draft"] is True and type(rid) is int and owned.get(str(rid)) == name
                and re.fullmatch(rf"dbf-{re.escape(me)}-[1-9][0-9]*", name)
                and name not in protected and rid not in protected and p.timestamp(r["created_at"]) < cutoff):
            cloud.request(f"/{rid}", "DELETE")
            removed.append(str(rid))
    return removed
