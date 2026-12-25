"""Several computers of one user in one process, for tests of what the remote groups do together. The list of computers
is a real signed log, read by the real device_repo.snapshot; what is exchanged goes through the real devices.sync, and a
push onto an old head is refused, as GitHub does. Only Git and GitHub are replaced by a tree in memory (Hub), and the
terminals an AI would be opened in by a note of it."""
import contextlib
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from swall import (device_files, device_protocol as p, device_repo, devices, handoff, hooks, remote_groups as groups,
                   session_inbox)
from swall.state import Store

NOTE = re.compile(r"([0-9a-f]{24})\.md")


class Hub:
    """The repository: the whole tree of every commit."""

    def __init__(self):
        self.head, self.count, self.blobs = "0" * 40, 0, {}
        self.trees = {self.head: {}}

    def commit(self, changes):
        tree = dict(self.trees[self.head])
        for name, raw in changes.items():
            if raw is None:
                tree.pop(name, None)
            else:
                tree[name] = raw
                self.blobs[hashlib.sha1(raw).hexdigest()] = raw
        self.count += 1
        self.head = f"{self.count:040d}"
        self.trees[self.head] = tree
        return self.head


class Clone:
    repo = Path("nowhere")

    def __init__(self, hub):
        self.hub, self.at = hub, hub.head

    def pin(self, branch):
        return self.at

    def listing(self, pin, *directories):
        rows = {}
        for name, raw in self.hub.trees[pin].items():
            if name.startswith(tuple(one + "/" for one in directories)):
                rows[name] = b"100644", len(raw), hashlib.sha1(raw).hexdigest()
                parts = name.split("/")
                rows.update({"/".join(parts[:n]): (b"040000", 0, "") for n in range(2, len(parts))})
        return rows

    def blobs(self, oids, max_letter_bytes=0):
        return {oid: self.hub.blobs[oid] for oid in oids}

    def blob(self, pin, name):
        return self.hub.trees[pin][name]


class World:
    """names: the computers, all on the list and, after together(), in one group. fail: called at every push with the
    computer's store, before it: it may raise, or let another computer go first; lost: whether the answer to this push
    is lost (it went out, and this computer does not know)."""

    def __init__(self, test, names):
        self.config = dict(repos=[], max_letter_bytes=65536, max_analyses_per_scan=5)
        self.hub, self.begun, self.gid, self.ahead = Hub(), [], "", 0
        self.fail, self.lost = lambda store: None, lambda: False
        self.work = Path(tempfile.mkdtemp())
        test.addCleanup(shutil.rmtree, self.work, True)
        (self.work / "home").mkdir()
        for target, name, new in (
                (device_repo, "publish", self._publish), (device_repo, "current", self._current),
                (device_repo, "changed", lambda config, before, runner=None: self.hub.head != before["pin"]),
                (device_files, "sync", lambda *_, **__: None), (hooks, "reconcile", lambda *_, **__: None),
                (hooks, "takes_handoffs", lambda *_: True), (hooks, "install", lambda *_, **__: None),
                (groups, "_hook", lambda *_: None), (groups, "_unhook", lambda *_: None),
                (groups, "_asks_first", lambda *_: False), (groups, "_target", lambda *_: ("claude-cli", [])),
                (session_inbox, "bell_made", lambda *_: None), (handoff, "open_handoff", self._opened)):
            test.enterContext(patch.object(target, name, new))
        test.enterContext(patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.work / "home")}))
        self.box, self.roster, self.log = {}, p.Roster(), b""
        for name in names:
            store = Store(self.work / name / "data")
            store.data.mkdir(parents=True)
            (store.data / "settings.json").write_text(json.dumps(dict(ai_backend="none", language="zh")), "utf-8")
            member = p.new_identity(store, name)
            one = self.box[name] = SimpleNamespace(name=name, id=member["id"], store=store, sessions={},
                                                   seed=p.load_seed(store, member))
            asked = {} if len(self.box) == 1 else dict(request=hashlib.sha256(name.encode()).hexdigest())
            self._record(names[0], "add" if asked else "genesis", dict(member, **asked))
            repo = dict(kind="devices", key="u/devices", github="u/devices", me=one.id, owner_id=1, repo_id=2,
                        branch="main", scope="bridge", path=str(self.work / name / "clone"))
            with store.edit() as state:
                state["devices"] = dict(status="active", repo=repo, public=member["public"],
                                        request_hash=asked.get("request"),
                                        pin="0" * 40, tail="", epoch="", seq=0, members=[], messages={}, requests=[],
                                        remote={}, synced_at=p.now(), limit=65536, local_name=name)
        self.hub.commit({device_repo.MARK: p.canonical(device_repo.MARKER), device_repo.LOG: self.log})
        self.sync(*names)

    def _publish(self, store, git, branch, base, changes):
        self.fail(store)
        if self.hub.head != base:
            raise device_repo.HeadChanged("moved")
        git.at = self.hub.commit({name: row[2] for name, row in changes.items()})
        if self.lost():
            raise RuntimeError("the answer was lost")

    def _current(self, config, store, before, runner=None):
        return device_repo.snapshot(Clone(self.hub), before["repo"], before)

    def _opened(self, repo, path, target, *, data, **_):
        name = next(name for name, one in self.box.items() if one.store.data == data)
        self.begun.append((NOTE.search(path.name)[1], name, ""))
        return dict(outcome="started")

    def _record(self, by, kind, fields):
        line = p.canonical(self.roster.record(self.box[by].seed, self.box[by].id, kind, fields))
        self.roster.append(line)
        self.log += line + b"\n"

    # ---- What happens

    def remove(self, by, name):
        """Taken off the list, signed by another."""
        self._record(by, "remove", dict(id=self.box[name].id))
        self.hub.commit({device_repo.LOG: self.log})

    def rename(self, by, name, title):
        self._record(by, "rename", dict(id=self.box[name].id, name=title))
        self.hub.commit({device_repo.LOG: self.log})

    def sync(self, *names):
        for name in names:
            devices.sync(self.config, self.box[name].store)

    def step(self, *names):
        """What webui._watch_devices does in one turn, on each."""
        for name in names:
            self.exchange(name)
            self.begin(name)

    def exchange(self, name):
        """What is new is read, and what waits goes out. Time that a retry waits for has passed."""
        store = self.box[name].store
        with store.edit() as state:
            for task in state["outbox"].values():
                task.pop("next_attempt", None)
        with contextlib.suppress(RuntimeError, OSError):
            if not devices.drain(self.config, store):
                devices.poll(self.config, store, store.read()["devices"])

    def begin(self, name):
        """What is due there is begun; nobody else knows of it yet."""
        groups.run_due(self.config, self.box[name].store, now=time.time() + self.ahead)

    def rounds(self, count, *names):
        """The commits these computers make in so many turns when nobody does anything."""
        before = self.hub.count
        for _ in range(count):
            self.step(*names)
        return self.hub.count - before

    def change(self, who, action, **values):
        if action in ("create", "join"):
            values = dict(dict(share=True, permissions=""), **values)
        if action == "join":
            values.setdefault("session", "")
        if action in ("create", "join") and "folder" not in values:
            values["folder"] = tempfile.mkdtemp(prefix=who + "-", dir=self.work)
        if action == "order":
            values.setdefault("to", "")
        return groups.change(self.config, self.box[who].store, action, values)

    def together(self, **options):
        first, *others = self.box
        self.gid = self.change(first, "create", name="Garden", **options)["group"]
        self.sync(first)
        for name in others:
            self.sync(name)
            self.change(name, "join", group=self.gid, **options)
            self.sync(name)
        self.sync(*self.box)

    def binding(self, who):
        return self.box[who].store.read()["remote"]["bindings"].get(self.gid)

    def session(self, who, title, **options):
        """A session open in the group's folder there; its key. Two on one computer: they are this process and the one
        that started it."""
        one = self.box[who]
        pid = one.sessions.setdefault(title, os.getppid() if one.sessions else os.getpid())
        session_inbox.register(one.store.data, self.binding(who)["folder"], title,
                               **dict(dict(title=title, pid=pid, can_wake=True, mode="default"), **options))
        return one.id + "/" + session_inbox.session_key(title)

    def close(self, who, title):
        session_inbox.forget(self.box[who].store.data, title)

    def take(self, who, title):
        """The session is spoken in, or has heard the bell: it takes what is for it."""
        for given in session_inbox.claim(self.box[who].store.data, self.binding(who)["folder"], title):
            self.begun.append((NOTE.search(json.dumps(given))[1], who, title))

    def say(self, who, to, body="Work"):
        before = {row["id"] for row in self.shown(who)}   # not the last one: another may be of the same second
        self.change(who, "send", group=self.gid, to=list(to), body=body)
        new, = {row["id"] for row in self.shown(who)} - before
        return new

    def order(self, who, message, target, do, to=""):
        """None, or why not."""
        try:
            self.change(who, "order", group=self.gid, message=message, target=target, do=do, to=to)
        except ValueError as error:
            return str(error)

    # ---- What it looks like

    def shown(self, who, message=None):
        rows = groups.messages(self.box[who].store, self.gid)["messages"]
        return next(row for row in rows if row["id"] == message) if message else rows

    def states(self, who, message):
        """[(target, state, code, order, lost)] as the window has it."""
        return [(self.name(to["id"]), to["state"], self.name(to["code"]) if to["state"] == "moved" else to["code"],
                 to["order"], to["lost"]) for to in self.shown(who, message)["to"]]

    def name(self, target):
        name = next((one.name for one in self.box.values() if one.id == target[:32]), target[:32])
        title = next((title for one in self.box.values() for title in one.sessions
                      if session_inbox.session_key(title) == target[33:]), target[33:])
        return name + ("/" + title if title else "")

    def news(self, who):
        return groups.news(self.box[who].store.read())

    def times(self, message):
        """How often this message was begun."""
        return sum(id == message[:24] for id, *_ in self.begun)

    def warned(self, who):
        return self.box[who].store.read()["devices"].get("notices", [])
