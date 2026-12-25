"""One account-bound, no-checkout special group, outside ordinary group enumeration."""
import base64
from contextlib import contextmanager
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import quote

from . import bridgeroot, device_protocol as p, groupadmin, send
from .bridgeroot import DEFAULT_ROOT
from .gitio import Git
from .groups import groups_of_repo
from .parser import MEMBER_NAME

MARK = ".bridge/DEVICES"
MARKER = dict(kind="dot-bridge-devices", version=1)
ROOT = ".bridge/devices"
LOG = ROOT + "/log.jsonl"
REQUESTS = ROOT + "/requests"
LETTERS = ROOT + "/letters"
RECEIPTS = ROOT + "/receipts"
# PAIR/<device>.json: what proves to a new computer that the one its pairing code was typed on put it on this list. It
# is not in the line itself, nor in .bridge/: versions before would raise the alarm.
PAIR = ".remote/pair"
DEFAULT = "dot-bridge-remote-control"   # MARKER keeps its first name: it is what is looked for
ADD = (b"000000", b"100644")
DELETE = (b"100644", b"000000", None)
INVALID = "设备仓库缺少有效标记或版本不支持"
HOST_ERROR = "请核对 GitHub 账号、私有状态和设备仓库身份"
UNPROVED = "无法确认这份设备名单是真的，仓库可能被人改过。请重新连接，还是这样就检查一下 GitHub 账号的安全"
BEFORE = "这份连接申请是更新前发出的，不能再用，请重新连接"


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
    p.require(groupadmin.parse_link(key) == key and not groups_of_repo(config, key), HOST_ERROR)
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
                    or groups_of_repo(config, key) or groupadmin.parse_link(key) != key):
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
    notices: dict = field(default_factory=dict)
    status: str = "disabled"
    warning: str = ""
    directories: dict = field(default_factory=dict)
    remote: dict | None = None   # remote_groups.collect, once read

    def objects(self, directory):
        return self.directories.get(directory, {})

    def notice(self, text, directory, name):
        mode, _, oid = self.objects(directory)[name]
        self.notices.setdefault(text, []).append((directory, name, mode.decode("ascii"), oid))

    def notice_ids(self):
        # Bind each dismissal to the rejected entries, independent of unrelated commits.
        # ASCII JSON also handles Git names decoded with surrogateescape.
        return {text: p.digest(json.dumps([text, sorted(entries)]).encode("ascii"))
                for text, entries in self.notices.items()}


def snapshot(git, repo, previous):
    pin = git.pin(repo["branch"])
    # On Windows, starting a separate Git process per folder costs more than
    # reading the device tree. Keep each listing bound to this immutable pin.
    directories = {}
    for path, entry in git.listing(pin, ".bridge", ".remote").items():   # .remote: remote_groups
        directory, _, name = path.rpartition("/")
        directories.setdefault(directory, {})[name] = entry
    entries = directories.get(".bridge", {})
    mark = entries.get("DEVICES")
    p.require(mark and mark[0] == b"100644" and mark[1] <= 1024, INVALID)
    p.require(set(entries) == {"DEVICES", "devices"} and entries["devices"][0] == b"040000", p.ALARM)
    files = directories.get(ROOT, {})
    p.require(all(k == "log.jsonl" or k in ("requests", "letters", "receipts") and v[0] == b"040000"
                  for k, v in files.items()), p.ALARM)
    log = files.get("log.jsonl")
    p.require(log and log[0] == b"100644" and log[1] <= 4 * 1024 * 1024, p.ALARM)
    blobs = git.blobs([mark[2], log[2]], max_letter_bytes=max(mark[1], log[1]))
    p.require(marker(blobs[mark[2]]), INVALID)
    raw = blobs[log[2]]
    # What a computer has read before it was connected is nothing to hold the list to: only to be found in it still.
    roster = p.fold(raw, "" if "pair" in previous else previous.get("tail", ""))
    snap = Snapshot(git, pin, raw, roster, directories=directories)
    for name, entry in snap.objects(REQUESTS).items():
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
                                                    listed=request.get("seen") in roster.tails)
        except (TypeError, ValueError, KeyError):
            snap.notice("已忽略无法验证的连接请求", REQUESTS, name)
    if not previous:
        return snap
    me = repo["me"]
    if "pair" in previous and (not previous["pair"] or previous["tail"] not in roster.tails):
        snap.status, snap.warning = "rejected", UNPROVED
    elif (roster.reset != previous["epoch"] and "pair" not in previous   # one that waits may be let in after a reset
          or roster.left.get(me, ("", ""))[1] == "reset"):
        snap.status = "reset"
        snap.warning = f"设备名单已被『{roster.reset_name}』重置，本机已不在名单内。如果不是你本人操作，请立即检查 GitHub 账号安全"
    elif me in roster.members:
        p.require(roster.members[me]["public"] == previous["public"]
                  and roster.requests.get(me) == previous.get("request_hash"), p.ALARM)
        snap.status = "active"
        if not _proved(snap, previous):
            snap.status, snap.warning = "rejected", UNPROVED if "pair" in previous else BEFORE
    elif me in roster.known:
        snap.status, snap.warning = "removed", "本机已断开连接，已停止收发消息"
    else:
        row = snap.requests.get(me)
        if row and row["request_hash"] == previous["request_hash"]:
            snap.status = "waiting"
        elif row:
            snap.status, snap.warning = "rejected", "连接请求已被替换，请重新连接"
        elif time.time() - p.timestamp(previous["request_at"]) >= 86400:
            snap.status, snap.warning = "expired", "连接请求已过期，请重新连接"
        else:
            snap.status, snap.warning = "rejected", "连接请求已被拒绝或删除，请重新连接"
    for name, entry in snap.objects(PAIR).items():
        # It stays until who it is for has read it and has written that down (devices.remember), however long that
        # computer was off; or until that computer is off the list.
        if owns(PAIR + "/" + name) and entry[0] == b"100644" and (
                name[:-5] not in roster.members or name[:-5] == me and "pair" not in previous):
            snap.expired[PAIR + "/" + name] = DELETE
    return snap


def owns(name):
    return re.fullmatch(re.escape(PAIR) + r"/[0-9a-f]{32}\.json", name) is not None


def _proved(snap, previous):
    """Whether this list is one to believe in, by which this computer is connected: so it was when it last looked, or
    the computer that added it knows the code shown here (none is known for a request of a version before there was
    one). Whoever can write to the repository could have put another list there before this computer had seen any."""
    me = previous["repo"]["me"]
    if "request_hash" not in previous or "pair" not in previous and (
            previous.get("status") == "active" or any(m.get("local") for m in previous.get("members", ()))):
        return True
    entry = snap.objects(PAIR).get(me + ".json")
    if "pair" not in previous or not entry or entry[0] != b"100644" or entry[1] > 1024:
        return False
    try:
        said = p.parse(snap.git.blobs([entry[2]], max_letter_bytes=1024)[entry[2]])
    except ValueError:
        return False
    return p.proves(bytes.fromhex(previous["pair"]["key"]), "pair-old", snap.roster.lines[me], said.get("proof"))


def changed(config, previous, runner=None):
    """Read a single ref as a wake-up hint. Never trust it for delivery or enrolment."""
    repo = previous["repo"]
    key, branch = repo["key"], repo["branch"]
    p.require(groupadmin.parse_link(key) == key, HOST_ERROR)
    # On a busy computer gh alone takes 7 to 18 s: cut off sooner, nothing would arrive for as long as it is busy.
    exe, gh = send.gh_command(config, runner, timeout=30)
    route = "repos/" + key + "/git/ref/heads/" + quote(branch, safe="/")
    ref = json.loads(gh([exe, "api", route]))
    p.require(isinstance(ref, dict) and ref.get("ref") == "refs/heads/" + branch
              and isinstance(ref.get("object"), dict) and ref["object"].get("type") == "commit"
              and isinstance(ref["object"].get("sha"), str), HOST_ERROR)
    return ref["object"]["sha"] != previous["pin"]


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
            state["devices"].update(status="alarm", warning=str(error), requests=[], messages={}, remote={})
        raise


class HeadChanged(send.DeliveryOffline):
    """Another device published between fetch and the guarded push."""


def publish(store, git, branch, base, changes):
    git.check_delivery_refs(branch)
    candidate = send._build(git, base, changes, "Sync signed device data", store.data)
    # The device repository's files are under .bridge/devices, which the default group's root owns; those of PAIR and
    # of the remote groups are beside it.
    from . import remote_groups
    send._verify(git, base, candidate, changes, root=DEFAULT_ROOT, also=remote_groups.owns)
    if not send.push_candidate(git, branch, base, candidate):
        git.fetch(branch)
        tip = git.pin(branch)
        if not git.is_ancestor(candidate, tip):
            if tip != base:
                raise HeadChanged("设备仓库有更新，请同步后重试")
            raise send.DeliveryOffline("未确认设备投递结果，请同步后重试")
    return candidate
