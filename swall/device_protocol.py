"""Signed device records. No Git, account or UI trust decisions here."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import hmac
import json
import os
import platform
import re
import secrets
import unicodedata

from . import ed25519, private_dir
from .state import safe_child

ID = re.compile("[0-9a-f]{32}")
HASH = re.compile("[0-9a-f]{64}")
PROFILE = {"id", "name", "system", "public"}
# What a request to connect says. seen: the last line of the list as that computer has read it. proof: prove.
REQUEST = PROFILE | {"nonce", "at", "v", "seen", "proof", "sig"}
BASE = {"type", "seq", "prev", "at", "by", "sig"}
ALARM = "设备名单有无法验证的改动"
PREFIX = b"dot-bridge-devices/v1/"
CODE = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"   # what a pairing code is made of: no I, L, O or U, that are read as others
WRONG_CODE = "配对码不对，请照那台电脑上显示的再输一次"


def require(ok, reason="设备数据无效"):
    if not ok:
        raise ValueError(reason)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def parse(raw):
    try:
        value = json.loads(raw.decode())
        require(isinstance(value, dict) and canonical(value) == raw)
        return value
    except RecursionError:
        raise ValueError("设备数据无效") from None


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def payload(purpose, value):
    return PREFIX + purpose.encode("ascii") + b"\n" + canonical(value)


def sign(seed, purpose, value):
    require("sig" not in value)
    return dict(value, sig=ed25519.ed25519_sign(seed, payload(purpose, value)).hex())


# A chat update rechecks the entire signed history. Memoize only small, exact
# inputs to the pure verifier, never a device's membership or a mutable record.
_verify_small = lru_cache(maxsize=2048)(ed25519.ed25519_verify)


def verify(public, purpose, value):
    unsigned = value.copy()
    signature = unsigned.pop("sig", None)
    require(isinstance(signature, str) and re.fullmatch("[0-9a-f]{128}", signature), "无法核对设备签名")
    message = payload(purpose, unsigned)
    check = _verify_small if len(message) <= 2048 else ed25519.ed25519_verify
    require(check(bytes.fromhex(public), message, bytes.fromhex(signature)), "无法核对设备签名")


def new_code():
    """What a computer that wants to connect shows, for the user to type on one that is connected. It never goes into
    the repository, and is made anew for each request: whoever can write there would have to find it among 2**40, at
    the price of one pairing_key each. One that is connected takes it for the day a request lasts. The computer that
    shows it goes by it until it asks anew, as it may be switched on again long after it was allowed."""
    return "".join(secrets.choice(CODE) for _ in range(8))


def shown_code(code):
    return code[:4] + " " + code[4:]


def typed_code(text):
    """The code as it was typed: in small letters, with or without the space, O for 0, I or L for 1, or full width."""
    require(isinstance(text, str) and len(text) <= 100, WRONG_CODE)
    code = "".join(unicodedata.normalize("NFKC", text).upper().split()).translate(str.maketrans("OIL", "011", "-"))
    require(len(code) == 8 and set(code) <= set(CODE), WRONG_CODE)
    return code


@lru_cache(maxsize=8)
def pairing_key(code, nonce):
    """What both computers can work out from the code and the request's number; slow, against guessing."""
    return hashlib.scrypt(code.encode(), salt=bytes.fromhex(nonce), n=2 ** 15, r=8, p=1, maxmem=2 ** 26, dklen=32)


def prove(key, purpose, value):
    """That who wrote this knows the code. purpose: "pair-new", the request of the computer that wants to connect;
    "pair-old", the line by which one that is connected put it on the list."""
    return hmac.new(key, payload(purpose, value), hashlib.sha256).hexdigest()


def proves(key, purpose, value, proof):
    return isinstance(proof, str) and HASH.fullmatch(proof) is not None and hmac.compare_digest(
        prove(key, purpose, value), proof)


def knows(request, code):
    """Whether a request was written by the computer that shows this code."""
    return proves(pairing_key(code, request["nonce"]), "pair-new",
                  {key: request[key] for key in REQUEST if key not in ("proof", "sig")}, request["proof"])


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def timestamp(value):
    require(isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value))
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def name_check(name, members=(), exclude=None):
    require(isinstance(name, str) and 1 <= len(name) <= 40 and name.isprintable()
            and name == name.strip(), "请填写 1 至 40 个可显示字符")
    require(all(m["id"] == exclude or m["name"].casefold() != name.casefold()
                for m in members), "名单里已有同名的电脑，请换个名字")


def profile(value):
    for key, pattern in (("id", ID), ("public", HASH)):
        require(isinstance(value[key], str) and pattern.fullmatch(value[key]))
    name_check(value["name"])
    name_check(value["system"])
    return {k: value[k] for k in PROFILE}


def new_identity(store, name):
    device = secrets.token_hex(16)
    seed, public = ed25519.ed25519_keygen()
    member = profile(dict(id=device, public=public.hex(), name=name, system=platform.system()))
    directory = safe_child(store.data, "device-key-" + device)
    private_dir.create(directory)
    with os.fdopen(os.open(directory / "seed", os.O_CREAT | os.O_EXCL | os.O_WRONLY
                           | getattr(os, "O_BINARY", 0), 0o600), "wb") as stream:
        stream.write(seed)
        stream.flush()
        os.fsync(stream)
    return member


def load_seed(store, member):
    require(ID.fullmatch(member["id"]))
    path = safe_child(store.data, "device-key-" + member["id"], "seed")
    seed = path.read_bytes()
    require(ed25519.ed25519_public(seed).hex() == member["public"], "本机密钥与名单不符")
    return seed


def check_request(request, roster):
    # One of a version before there was a code to type has none of the three. It is shown, and cannot be allowed.
    require(set(request) in (REQUEST, REQUEST - {"v", "seen", "proof"}))
    if "v" in request:
        require(type(request["v"]) is int and request["v"] == 2)
        for key in ("seen", "proof"):
            require(isinstance(request[key], str) and HASH.fullmatch(request[key]))
    member = profile(request)
    require(isinstance(request["nonce"], str) and ID.fullmatch(request["nonce"]))
    at = timestamp(request["at"])
    verify(member["public"], "request", request)
    roster.available(member)
    return at


@dataclass
class Roster:
    members: dict = field(default_factory=dict)
    known: dict = field(default_factory=dict)
    left: dict = field(default_factory=dict)    # who is off the list: (when, "remove" or "reset")
    requests: dict = field(default_factory=dict)
    lines: dict = field(default_factory=dict)   # the line that put a device on the list: its hash
    tails: set = field(default_factory=set)     # the hash of every line there is
    count: int = 0
    tail: str = ""
    reset: str = ""
    reset_name: str = ""
    activity: dict = field(default_factory=dict)

    def available(self, member):
        require(member["id"] not in self.known and member["public"] not in self.known.values())
        name_check(member["name"], self.members.values())

    def record(self, seed, signer, kind, fields):
        return sign(seed, "log", dict(type=kind, seq=self.count, prev=self.tail,
                                     by=signer, at=now(), **fields))

    def former(self, purpose, row, *others):
        """Whether this was signed by a computer of the list while it and the others it concerns were on it, and one of
        them no longer is: there is nothing wrong with it, only nobody goes by it any more. Not what such a computer
        dates later, nor what somebody else signs in its name."""
        try:
            off = [self.left[id] for id in (row["from"], *others) if id in self.left]
            verify(self.known[row["from"]], purpose, row)
            return bool(off) and all(timestamp(row["at"]) <= timestamp(at) for at, _ in off)
        except (ValueError, KeyError, TypeError):
            return False

    def append(self, line):
        row = parse(line)
        kind = row["type"]
        require(type(row["seq"]) is int and row["seq"] == self.count and row["prev"] == self.tail)
        require((self.count == 0) == (kind == "genesis"))
        timestamp(row["at"])
        if kind in ("genesis", "reset"):
            require(row["by"] == row["id"])
            signer = profile(row)
        else:
            signer = self.members[row["by"]]
        verify(signer["public"], "log", row)
        target = row["id"]
        if kind in ("genesis", "reset", "add"):
            require(set(row) == BASE | PROFILE | ({"request"} if kind == "add" else set()))
            member = profile(row)
            if kind == "add":
                require(isinstance(row["request"], str) and HASH.fullmatch(row["request"]))
            require(target not in self.known and member["public"] not in self.known.values())
            if kind == "reset":
                self.left.update(dict.fromkeys(self.members, (row["at"], kind)))
                self.members.clear()
                self.reset_name = member["name"]
                self.reset = digest(line)
            self.available(member)
            if kind == "add":
                self.requests[target] = row["request"]
            self.members[target] = member
            self.known[target] = member["public"]
        else:
            require(target in self.members)
            if kind == "rename":
                require(set(row) == BASE | {"id", "name"})
                name_check(row["name"], self.members.values(), target)
                self.members[target]["name"] = row["name"]
            else:
                require(kind == "remove" and set(row) == BASE | {"id"})
                del self.members[target]
                self.left[target] = row["at"], kind
        self.activity[row["by"]] = row["at"]
        self.tail = digest(line)
        self.tails.add(self.tail)
        if kind == "add":
            self.lines[target] = self.tail
        self.count += 1


class InvalidRoster(ValueError):
    def __init__(self, prefix):
        self.prefix = prefix
        super().__init__(ALARM)


def fold(raw, confirmed=""):
    roster = Roster()
    found = not confirmed
    try:
        for line in raw.split(b"\n")[:-1]:
            roster.append(line)
            found |= roster.tail == confirmed
        require(raw.endswith(b"\n") and roster.count and found)
    except (KeyError, ValueError, TypeError):
        # Never adopt even a valid prefix of a fork.
        raise InvalidRoster(roster if found else None) from None
    return roster
