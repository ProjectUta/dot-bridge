"""One account-bound, no-checkout special group, outside ordinary group enumeration."""
import base64
from contextlib import contextmanager
from dataclasses import dataclass, field
import json
from pathlib import Path
import tempfile
import time

from . import device_protocol as p, groupadmin, send
from .gitio import Git
from .parser import MEMBER_NAME

MARK = ".bridge/DEVICES"
MARKER = dict(kind="dot-bridge-devices", version=1)
ROOT = ".bridge/devices"
LOG = ROOT + "/log.jsonl"
REQUESTS = ROOT + "/requests"
LETTERS = ROOT + "/letters"
RECEIPTS = ROOT + "/receipts"
DEFAULT = "dot-bridge-devices"
ADD = (b"000000", b"100644")
DELETE = (b"100644", b"000000", None)
INVALID = "设备仓库缺少有效标记或版本不支持"
HOST_ERROR = "请核对 GitHub 账号、私有状态和设备仓库身份"


def marker(raw):
    def unique(pairs):
        p.require(len(dict(pairs)) == len(pairs))
        return dict(pairs)
    try:
        return p.canonical(json.loads(raw.decode(), object_pairs_hook=unique)) == p.canonical(MARKER)
    except (ValueError, RecursionError):
        return False


def account(config, runner):
    exe, gh = send.gh_command(config, runner, timeout=30)
    user = json.loads(gh([exe, "api", "user"]))
    p.require(isinstance(user, dict) and user.get("type") == "User"
              and type(user.get("id")) is int and user["id"] > 0 and isinstance(user.get("login"), str)
              and MEMBER_NAME.fullmatch(user.get("login", "")), HOST_ERROR)
    return exe, gh, user


def binding(config, store, key, runner=None):
    p.require(groupadmin.parse_link(key) == key and not groupadmin._find(config, key), HOST_ERROR)
    _, _, user = account(config, runner)
    p.require(key.split("/")[0] == user["login"], HOST_ERROR)
    actual, info, _, _ = groupadmin._lookup(config, key, runner)
    owner = info.get("owner", {})
    p.require(actual == key and info.get("private") is True and info["permissions"].get("push") is True
              and isinstance(owner, dict) and type(owner.get("id")) is int
              and owner["id"] == user["id"] and owner.get("login") == user["login"]
              and type(info.get("id")) is int and info["id"] > 0, HOST_ERROR)
    dest = groupadmin.clone_path(store, key)
    groupadmin._check_locations(store, config["repos"], dest)
    return dict(kind="devices", key=key, github=key, owner_id=user["id"], repo_id=info["id"],
                branch=info["default_branch"], scope="bridge", path=str(dest))


@contextmanager
def checkout(store, repo):
    dest = Path(repo["path"])
    p.require(not dest.parent.exists(), "专用克隆目录已存在")
    dest.parent.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent.parent) as stage:
        git = groupadmin._clone(Path(stage), repo["key"], repo["branch"])
        send.check_origin(git, repo["key"])
        yield git


def discover(config, store, runner=None):
    exe, gh, user = account(config, runner)
    page = 1
    results = []
    while True:
        rows = json.loads(gh([exe, "api", "user/repos?affiliation=owner&visibility=private&per_page=100&page=" + str(page)]))
        for row in rows:
            key = row["full_name"]
            if (not row.get("private") or key.split("/")[0] != user["login"]
                    or groupadmin._find(config, key) or groupadmin.parse_link(key) != key):
                continue
            try:
                data = json.loads(gh([exe, "api", "repos/" + key + "/contents/" + MARK]))
            except send.GitHubHttpError as error:
                if error.status == 404:
                    continue
                raise
            if (not isinstance(data, dict) or data.get("type") != "file" or data.get("size", 1025) > 1024
                    or not marker(base64.b64decode(data.get("content", "")))):
                continue
            repo = binding(config, store, key, runner)
            with checkout(store, repo) as git:
                snap = snapshot(git, repo, {})
                results.append(dict(key=key, devices=list(snap.roster.members.values()), tail=snap.roster.tail))
        if len(rows) < 100:
            return dict(ok=True, account=user["login"], repositories=results)
        page += 1


def read_file(git, entry, limit):
    p.require(entry and entry[0] == b"100644" and entry[1] <= limit, p.ALARM)
    return git.blobs([entry[2]], max_letter_bytes=limit)[entry[2]]


@dataclass
class Snapshot:
    git: Git
    pin: str
    raw: bytes
    roster: p.Roster
    requests: dict = field(default_factory=dict)
    expired: dict = field(default_factory=dict)
    notices: set = field(default_factory=set)
    status: str = "disabled"
    warning: str = ""


def snapshot(git, repo, previous):
    pin = git.pin(repo["branch"])
    entries = git.objects(pin, ".bridge")
    p.require("DEVICES" in entries and marker(read_file(git, entries["DEVICES"], 1024)), INVALID)
    p.require(set(entries) == {"DEVICES", "devices"} and entries["devices"][0] == b"040000", p.ALARM)
    files = git.objects(pin, ROOT)
    p.require(all(k == "log.jsonl" or k in ("requests", "letters", "receipts") and v[0] == b"040000"
                  for k, v in files.items()), p.ALARM)
    raw = read_file(git, files.get("log.jsonl"), 4 * 1024 * 1024)
    roster = p.fold(raw, previous.get("tail", ""))
    snap = Snapshot(git, pin, raw, roster)
    for name, entry in git.objects(pin, REQUESTS).items():
        try:
            data = read_file(git, entry, 2048)
            request = p.parse(data)
            p.require(name == request["id"] + ".json")
            age = time.time() - p.check_request(request, roster)
            p.require(age >= 0)
            if age >= 86400:
                snap.expired[REQUESTS + "/" + name] = DELETE
            else:
                snap.requests[request["id"]] = dict(request, request_hash=p.digest(data),
                                                    code=p.pairing_code(request))
        except (TypeError, ValueError, KeyError):
            snap.notices.add("已忽略无法验证的设备申请")
    if not previous:
        return snap
    me = repo["me"]
    if roster.reset != previous["epoch"]:
        snap.status = "reset"
        snap.warning = f"设备名单已被『{roster.reset_name}』重置，本机已不在名单内。如果不是你本人操作，请立即检查 GitHub 账号安全"
    elif me in roster.members:
        p.require(roster.members[me]["public"] == previous["public"]
                  and roster.requests.get(me) == previous.get("request_hash"), p.ALARM)
        snap.status = "active"
    elif me in roster.known:
        snap.status, snap.warning = "removed", "本机已被移出设备名单"
    else:
        row = snap.requests.get(me)
        if row and row["request_hash"] == previous["request_hash"]:
            snap.status = "waiting"
        elif row:
            snap.status, snap.warning = "rejected", "本机申请已被替换，请重新申请"
        elif time.time() - p.timestamp(previous["request_at"]) >= 86400:
            snap.status, snap.warning = "expired", "申请已过期，请重新申请"
        else:
            snap.status, snap.warning = "rejected", "申请已被拒绝或删除，请重新申请"
    return snap


def current(config, store, previous, runner=None):
    repo = previous["repo"]
    try:
        expected = binding(config, store, repo["key"], runner)
        p.require(expected | {"me": repo["me"]} == repo, HOST_ERROR)
        git = Git(repo["path"])
        send.check_origin(git, repo["key"])
        git.check_delivery_refs(repo["branch"])
        send.fetch_delivery(git, repo["branch"])
        snap = snapshot(git, repo, previous)
        if snap.status == "active":
            try:
                p.load_seed(store, snap.roster.members[repo["me"]])
            except OSError:
                raise ValueError("本机密钥与名单不符") from None
        return snap
    except ValueError as error:
        with store.edit() as state:
            state["devices"].update(status="alarm", warning=str(error), requests=[], messages={})
        raise


def publish(store, git, branch, base, changes):
    git.check_delivery_refs(branch)
    candidate = send._build(git, base, changes, "Sync signed device data", store.data)
    send._verify(git, base, candidate, changes)
    if not send.push_candidate(git, branch, base, candidate):
        git.fetch(branch)
        if not git.is_ancestor(candidate, git.pin(branch)):
            raise send.DeliveryOffline("未确认设备投递结果，请同步后重试")
    return candidate
