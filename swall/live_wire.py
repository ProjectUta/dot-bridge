"""The live channel between a user's own computers: one small file of each, in their private device repository, always
replaced as a whole. It is pushed and read in this process, over HTTPS: a git or gh process for each of the thousands of
updates a day would cost far more than the update.

A computer's file is the only one of a commit without a parent, under a ref of its own outside refs/heads/: replacing it
makes no history, moves no branch and shows nowhere on the repository's page. What it says counts only by its signature
(remote_live), never by where it was read.
"""
import base64
from http.client import HTTPException
import hashlib
import json
import re
import struct
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, build_opener
import zlib

from . import device_cloud, device_protocol as p, send

REFS = "refs/dotbridge/live/"
FILE = "live.json"
NONE = "0" * 40
SHA = re.compile(r"[0-9a-f]{40}")
MAX_BYTES = 512 * 1024
OFFLINE = "实时动态没有同步成功，请稍后重试"


class Moved(Exception):
    """The ref is not where this computer left it."""


class Slow(send.DeliveryOffline):
    """GitHub wants fewer requests, or lets this login write no more for now. wait: seconds to leave it alone."""

    def __init__(self, wait):
        super().__init__(OFFLINE)
        self.wait = wait


def _object(kind, body):
    return hashlib.sha1(b"%s %d\0" % (kind, len(body)) + body, usedforsecurity=False).hexdigest()


def _entry(number, body):
    """One object of a pack: its type and size, then the body, compressed."""
    size, head = len(body) >> 4, [number << 4 | len(body) & 15]
    while size:
        head[-1] |= 128
        head.append(size & 127)
        size >>= 7
    return bytes(head) + zlib.compress(body)


def packed(data, at):
    """(commit ID, pack) of a commit without a parent whose only file is data. at: seconds since 1970."""
    blob = _object(b"blob", data)
    tree = b"100644 " + FILE.encode("ascii") + b"\0" + bytes.fromhex(blob)
    who = f"Dot Bridge <dot-bridge@localhost> {int(at)} +0000"
    commit = f"tree {_object(b'tree', tree)}\nauthor {who}\ncommitter {who}\n\nLive\n".encode("ascii")
    pack = struct.pack(">4sII", b"PACK", 2, 3) + _entry(1, commit) + _entry(2, tree) + _entry(3, data)
    return _object(b"commit", commit), pack + hashlib.sha1(pack, usedforsecurity=False).digest()


def _line(text):
    return b"%04x" % (len(text) + 4) + text


class Wire:
    def __init__(self, config, key):
        self.config, self.key = config, key
        self.opener = build_opener(device_cloud.SecureRedirect())
        self.token = self.etag = None
        self.seen = {}

    def _open(self, url, headers, body=None):
        if self.token is None:
            self.token = send.github_token(self.config)
        api = url.startswith("https://api.github.com/")
        request = Request(url, body, dict(headers, **{"User-Agent": "dot-bridge" if api else "git/2.0 dot-bridge"}))
        basic = base64.b64encode(b"x-access-token:" + self.token.encode("ascii")).decode("ascii")
        request.add_unredirected_header("Authorization", "Bearer " + self.token if api else "Basic " + basic)
        try:
            with self.opener.open(request, timeout=20) as response:
                return response.read(2 * MAX_BYTES), response.headers
        except HTTPError as error:
            error.close()
            if error.code == 401:
                self.token = None   # signed in again since, perhaps
            if error.code in (304, 404):
                return None, error.headers
            if error.code in (403, 429):
                after = str((error.headers or {}).get("Retry-After") or "")
                raise Slow(max(600, min(int(after), 7200) if after.isdigit() else 0)) from None
            raise send.DeliveryOffline(OFFLINE) from None
        except (OSError, RuntimeError, HTTPException, subprocess.SubprocessError, ValueError):
            raise send.DeliveryOffline(OFFLINE) from None

    def push(self, device, data, before, at):
        """Put data in place of what this computer said last (before: the commit push returned then, or NONE). Returns
        the new commit. Moved: something else is there."""
        p.require(p.ID.fullmatch(device) and SHA.fullmatch(before) and len(data) <= MAX_BYTES)
        commit, pack = packed(data, at)
        command = f"{before} {commit} {REFS}{device}\0report-status".encode("ascii")
        said, _ = self._open(f"https://github.com/{self.key}.git/git-receive-pack",
                             {"Content-Type": "application/x-git-receive-pack-request",
                              "Accept": "application/x-git-receive-pack-result"}, _line(command) + b"0000" + pack)
        if said is None:
            raise send.DeliveryOffline(OFFLINE)
        if b"ok " + (REFS + device).encode("ascii") not in said:
            raise Moved(said[:200].decode("ascii", "replace"))
        return commit

    def heads(self):
        """{device: commit} of every computer with a live file, from one conditional request."""
        raw, headers = self._open(f"https://api.github.com/repos/{self.key}/git/matching-refs/{REFS[5:]}",
                                  {"Accept": "application/vnd.github+json",
                                   **({"If-None-Match": self.etag} if self.etag else {})})
        if raw is not None:
            rows = json.loads(raw)
            p.require(isinstance(rows, list))
            self.seen = {row["ref"][len(REFS):]: row["object"]["sha"] for row in rows
                         if row["ref"].startswith(REFS) and p.ID.fullmatch(row["ref"][len(REFS):])
                         and SHA.fullmatch(row["object"]["sha"])}
            self.etag = headers.get("ETag")
        return dict(self.seen)

    def read(self, commit):
        """What is in that commit's file, or None: it is gone."""
        p.require(SHA.fullmatch(commit))
        raw, _ = self._open(f"https://api.github.com/repos/{self.key}/contents/{FILE}?ref={commit}",
                            {"Accept": "application/vnd.github.raw+json"})
        return raw if raw is None or len(raw) <= MAX_BYTES else None
