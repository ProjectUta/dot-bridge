"""Connecting a computer while somebody else can write to the device repository: what they put there never connects it
to theirs, nor lets theirs in. Only the code shown on the new computer does, typed on one that is connected. The
repository is in memory (remote_world.Hub); one connected by the real Git: test_devices."""
import contextlib
import json
import shutil
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from swall import device_mail, device_protocol as p, device_repo as remote, devices, remote_groups as groups
from swall.state import Store

from tests.remote_world import Clone, World
from tests.test_i18n_page_states import node


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.world = World(self, ["Desk"])
        self.hub, self.a = self.world.hub, self.world.box["Desk"].store
        self.b = self.store("Notebook")
        for name, new in (("binding", self.binding), ("checkout", self.checkout), ("current", self.current)):
            self.enterContext(patch.object(remote, name, new))

    def store(self, name):
        store = Store(self.world.work / name / "data")
        store.data.mkdir(parents=True)
        (store.data / "settings.json").write_text(json.dumps(dict(ai_backend="none", language="zh")), "utf-8")
        return store

    def binding(self, config, store, key, runner=None):
        return dict({name: value for name, value in self.a.read()["devices"]["repo"].items() if name != "me"},
                    path=str(store.data.parent / "clone"))

    def clone(self, repo):
        clone = Clone(self.hub)
        clone.repo = Path(repo["path"])
        return clone

    @contextlib.contextmanager
    def checkout(self, store, repo):
        yield self.clone(repo)

    def current(self, config, store, before, runner=None):
        return remote.snapshot(self.clone(before["repo"]), before["repo"], before)

    # ---- What the user does

    def do(self, store, action, **values):
        """After its preview, as every change is made."""
        preview = devices.change(self.world.config, store, action, values)
        return devices.change(self.world.config, store, action, values, preview["preview_hash"])

    def sync(self, store):
        devices.sync(self.world.config, store)
        return devices.status(store)

    def ask(self):
        """The new computer reads the list there is, and wants to connect: the code it shows."""
        waiting = self.do(self.b, "join", name="Notebook", key="u/devices", tail=p.fold(self.log()).tail)
        self.assertEqual(waiting["status"], "waiting")
        return waiting["code"]

    def request_shown(self):
        """What the user sees of the one request there is, on the computer that is connected."""
        request, = self.sync(self.a)["requests"]
        self.assertNotIn("code", request)
        return dict(id=request["id"], request_hash=request["request_hash"])

    def allow(self, code):
        self.do(self.a, "approve", **self.request_shown(), code=code)

    def refused(self, code, why):
        """Neither looked at nor let in, by that code."""
        request, log = self.request_shown(), self.log()
        with self.assertRaises(ValueError) as error:
            self.do(self.a, "approve", **request, code=code)
        self.assertEqual((str(error.exception), self.log()), (why, log))

    def reject(self):
        self.do(self.a, "reject", **self.request_shown())

    # ---- What anybody can do who can write to the repository

    def put(self, name, value):
        self.hub.commit({name: value if value is None or type(value) is bytes else p.canonical(value)})

    def files(self, directory):
        return {name.rpartition("/")[2]: raw for name, raw in self.hub.trees[self.hub.head].items()
                if name.startswith(directory + "/")}

    def log(self):
        return self.hub.trees[self.hub.head][remote.LOG]

    def me(self, store):
        return store.read()["devices"]["repo"]["me"]

    def seed(self, store):
        """What only that computer has."""
        data = store.read()["devices"]
        return p.load_seed(store, dict(id=self.me(store), public=data["public"]))

    def stranger(self, name="Desk"):
        store = self.store("stranger-" + name)
        member = p.new_identity(store, name)
        return member, p.load_seed(store, member)

    def line(self, log, seed, by, kind, fields):
        """The list with one more line."""
        roster = p.fold(log) if log else p.Roster()
        return log + p.canonical(roster.record(seed, by, kind, fields)) + b"\n"

    def other_list(self, name="Desk"):
        """(a list of somebody else's, its computer, what that signs with)"""
        other, seed = self.stranger(name)
        return self.line(b"", seed, other["id"], "genesis", other), other["id"], seed

    def request(self):
        """The new computer's own, as it is in the repository."""
        return p.parse(self.files(remote.REQUESTS)[self.me(self.b) + ".json"])

    def added(self, log, by, seed, request=None):
        """The list on which this one has put the new computer."""
        request = request or self.request()
        return self.line(log, seed, by, "add", dict(p.profile(request), request=p.digest(p.canonical(request))))

    # ---- What must hold

    def not_believed(self, why=remote.UNPROVED):
        """The new computer is not connected, says why, and never is by that request."""
        for _ in range(2):
            status = self.sync(self.b)
            self.assertEqual((status["status"], status["warning"], status["devices"], status["code"]),
                             ("rejected", why, [], None))

    def connected(self, *names):
        for store in (self.a, self.b):
            status = self.sync(store)
            self.assertEqual((status["status"], {row["name"] for row in status["devices"]}, status["notices"]),
                             ("active", {*names}, []))

    def connects_after_all(self, log):
        """With the true list there again, a new request connects it."""
        self.put(remote.LOG, log)
        self.not_believed()
        if self.files(remote.REQUESTS):
            self.reject()
        self.allow(self.ask())
        self.connected("Desk", "Notebook")

    def test_the_code_connects_them(self):
        code = self.ask()
        self.assertRegex(code, f"^[{p.CODE}]{{4}} [{p.CODE}]{{4}}$")
        self.assertEqual(devices.status(self.b)["code"], code)
        other = code[:-1] + ("0" if code[-1] != "0" else "2")
        for wrong in (None, "", code[:-1], other, code + "0", "U" * 8, 12345678):
            with self.subTest(wrong=wrong):
                self.refused(wrong, p.WRONG_CODE)
        with self.assertRaisesRegex(ValueError, p.WRONG_CODE):
            self.do(self.a, "approve", **self.request_shown())
        self.assertEqual(self.sync(self.b)["status"], "waiting")   # a wrong one does not end it
        self.allow(code.lower().replace(" ", ""))
        self.connected("Desk", "Notebook")
        self.assertIsNone(devices.status(self.b)["code"])
        self.assertNotIn("pair", self.b.read()["devices"])

    def test_the_code_is_never_in_the_repository(self):
        code = self.ask()
        key = self.b.read()["devices"]["pair"]["key"]
        self.assertEqual(key, p.pairing_key(p.typed_code(code), self.request()["nonce"]).hex())
        self.allow(code)
        blobs = b"\n".join(self.hub.blobs.values())
        self.assertEqual(blobs.count(b'"proof"'), 2)
        for said in (code, code.replace(" ", ""), key):
            self.assertNotIn(said.encode(), blobs)
            self.assertNotIn(said, json.dumps(self.a.read()))

    def test_a_list_that_was_there_before_it_first_looked(self):
        true = self.log()
        false, other, seed = self.other_list()
        self.put(remote.LOG, false)
        code = self.ask()
        path, state = remote.PAIR + "/" + self.me(self.b) + ".json", self.b.read()["devices"]
        false = self.added(false, other, seed)
        last, key = p.fold(false).tail, bytes.fromhex(state["pair"]["key"])
        guess = p.pairing_key("0" * 8, self.request()["nonce"])
        self.put(remote.LOG, false)
        self.not_believed()
        for proof in (self.request()["proof"], p.prove(guess, "pair-old", last), p.prove(key, "pair-new", last),
                      p.prove(key, "pair-old", p.fold(true).tail), "0" * 64, "", None, 1, [], {}):
            with self.subTest(proof=proof):
                with self.b.edit() as live:   # as it was before it saw this
                    live["devices"] = json.loads(json.dumps(state))
                self.put(path, dict(proof=proof))
                self.not_believed()
        self.put(path, dict(proof=p.prove(key, "pair-old", last)))
        self.not_believed()                    # it comes too late: what has failed is not believed any more
        with self.b.edit() as live:
            live["devices"] = json.loads(json.dumps(state))
        self.assertEqual(self.sync(self.b)["status"], "active")   # and that was the right one
        with self.b.edit() as live:
            live["devices"] = json.loads(json.dumps(state))
        self.put(path, None)
        self.not_believed()
        # The request is of no use at the true computer either, with the right code.
        self.put(remote.LOG, true)
        self.refused(code, devices.OTHER_LIST)
        self.connects_after_all(true)

    def test_a_proof_file_that_is_none(self):
        false, other, seed = self.other_list()
        self.put(remote.LOG, false)
        self.ask()
        self.put(remote.LOG, self.added(false, other, seed))
        state = self.b.read()["devices"]
        for raw in (b"", b"{", b"[]", b"null", b'{"proof": "x"}', b"{}", b"\xff", b'{"proof":["x"]}', b"0" * 2000,
                    b"[" * 1000):
            with self.subTest(raw[:20]):
                self.put(remote.PAIR + "/" + self.me(self.b) + ".json", raw)
                with self.b.edit() as live:
                    live["devices"] = json.loads(json.dumps(state))
                self.not_believed()

    def test_another_list_after_it_has_asked(self):
        true = self.log()
        self.ask()
        self.put(remote.LOG, self.other_list()[0])
        self.not_believed()
        self.connects_after_all(true)

    def test_another_list_after_it_was_allowed(self):
        code = self.ask()
        false, other, seed = self.other_list()
        false = self.added(false, other, seed)
        self.allow(code)
        true = self.log()
        self.put(remote.LOG, false)     # the proof of the true list is there: it is not of this one
        self.not_believed()
        self.put(remote.LOG, true)      # it is on the true list, and asks anew once it was taken off
        self.not_believed()
        self.sync(self.a)
        self.do(self.a, "remove", id=self.me(self.b))
        self.allow(self.ask())
        self.connected("Desk", "Notebook")

    def older(self):
        """A list as it once was, on which a computer since taken off can still sign: (that list, the list as it is,
        that computer, what it signs with)."""
        gone, theirs = self.stranger("Old")
        once = self.line(self.log(), self.seed(self.a), self.me(self.a), "add", dict(gone, request="1" * 64))
        now = self.line(once, self.seed(self.a), self.me(self.a), "remove", dict(id=gone["id"]))
        self.put(remote.LOG, now)
        self.assertEqual(len(self.sync(self.a)["devices"]), 1)
        self.put(remote.LOG, once)
        return once, now, gone["id"], theirs

    def test_an_older_list_connects_nothing(self):
        once, now, gone, theirs = self.older()
        self.ask()
        self.assertEqual(self.sync(self.b)["status"], "waiting")
        self.put(remote.LOG, self.added(once, gone, theirs))
        self.not_believed()
        self.connects_after_all(now)

    def test_an_older_list_does_no_harm_once_it_is_whole_again(self):
        _, now, *_ = self.older()
        code = self.ask()
        self.put(remote.LOG, now)
        self.assertEqual(self.sync(self.b)["status"], "waiting")
        self.allow(code)
        self.connected("Desk", "Notebook")

    def test_the_list_may_go_on_before_it_is_allowed(self):
        code = self.ask()
        self.sync(self.a)
        self.do(self.a, "rename", id=self.me(self.a), name="Room")
        self.allow(code)
        self.do(self.a, "rename", id=self.me(self.a), name="Study")
        self.connected("Study", "Notebook")

    def reset(self, store, name):
        self.sync(store)
        self.do(store, "reset", name=name, tail=p.fold(self.log()).tail)

    def test_the_list_may_be_reset_before_it_is_allowed(self):
        code = self.ask()
        self.reset(self.a, "Study")
        self.assertEqual((self.sync(self.b)["status"], devices.status(self.b)["code"]), ("waiting", code))
        self.allow(code)
        self.connected("Study", "Notebook")
        self.connected("Study", "Notebook")       # and it stays so
        self.reset(self.a, "Room")                # one that comes later is told of
        status = self.sync(self.b)
        self.assertEqual(status["status"], "reset")
        self.assertIn("『Room』", status["warning"])
        self.allow(self.ask())                    # and it can connect again
        self.connected("Room", "Notebook")

    def test_a_reset_by_somebody_else_while_it_waits(self):
        self.ask()
        other, seed = self.stranger()
        false = self.line(self.log(), seed, other["id"], "reset", other)
        self.put(remote.LOG, false)
        self.assertEqual(self.sync(self.b)["status"], "waiting")
        self.put(remote.LOG, self.added(false, other["id"], seed))
        self.not_believed()

    def test_the_code_of_the_last_request_is_taken_on_either_card(self):
        for last in (False, True):
            with self.subTest(last=last):
                first = self.ask()
                self.b = self.store(f"Notebook again {last}")     # its data is gone: it does not know that it has asked
                code, me = self.ask(), self.me(self.b)
                cards = {row["id"]: dict(id=row["id"], request_hash=row["request_hash"])
                         for row in self.sync(self.a)["requests"]}
                self.assertEqual(len(cards), 2)
                card, = [card for id, card in cards.items() if (id == me) == last]
                self.assertNotEqual(first, code)
                self.do(self.a, "approve", **card, code=code)
                self.assertFalse(self.files(remote.REQUESTS))     # no other of that name can be allowed any more
                self.connected("Desk", "Notebook")
                self.do(self.a, "remove", id=me)
                self.b = self.store(f"Notebook new {last}")
        self.ask()
        self.request_shown()
        first, self.b = self.me(self.b), self.store("Notebook at last")
        code = self.ask()
        card, = [row for row in self.sync(self.a)["requests"] if row["id"] == first]
        self.do(self.a, "reject", id=first, request_hash=card["request_hash"])   # that one alone
        self.allow(code)
        self.connected("Desk", "Notebook")

    def test_how_many_requests_a_code_is_tried_on(self):
        self.ask()
        card = self.request_shown()
        for number in range(9):
            other, seed = self.stranger(f"Notebook {number}")
            row = dict(self.request(), **dict(other, name="Notebook 9" if number == 8 else "Notebook"))
            del row["sig"]
            if number == 7:
                row = {key: value for key, value in row.items() if key not in ("v", "seen", "proof")}
            self.put(remote.REQUESTS + "/" + row["id"] + ".json", p.sign(seed, "request", row))
        self.assertEqual(len(self.sync(self.a)["requests"]), 10)
        with self.a.edit() as state:
            late = next(row for row in state["devices"]["requests"] if row["id"] != card["id"] and "proof" in row)
            late["at"] = "2026-01-02T12:00:00Z"
            state["devices"]["requests"].sort(   # those that it is not to be tried on, first
                key=lambda row: row["id"] not in (card["id"], late["id"]) and row["name"] == "Notebook" and "proof" in row)
        tried = []
        with patch.object(p, "knows", lambda request, code: tried.append(request)):
            with self.assertRaisesRegex(ValueError, p.WRONG_CODE):
                devices.change(self.world.config, self.a, "approve", dict(card, code="0" * 8))
        self.assertEqual((len(tried), tried[0]["id"], {row["name"] for row in tried}), (5, card["id"], {"Notebook"}))
        self.assertTrue(all("proof" in row and row["id"] != late["id"] for row in tried))
        self.assertEqual(len({row["id"] for row in tried}), 5)

    def test_a_reset_after_it_was_allowed_and_before_it_looks(self):
        self.allow(self.ask())
        self.reset(self.a, "Study")
        for _ in range(2):
            status = self.sync(self.b)
            self.assertEqual((status["status"], status["code"]), ("reset", None))
            self.assertIn("『Study』", status["warning"])
        self.allow(self.ask())
        self.connected("Study", "Notebook")

    def test_a_reset_is_not_said_where_it_was_removed(self):
        code = self.ask()
        self.reset(self.a, "Study")
        self.allow(code)
        self.do(self.a, "remove", id=self.me(self.b))
        self.assertEqual(self.sync(self.b)["status"], "removed")

    def between(self, at):
        """What two computers that are on the list have written to each other, all of it: {path: (signed as, row)}."""
        a, b, gid = self.me(self.a), self.me(self.b), "e" * 32
        seeds, there = {a: self.seed(self.a), b: self.seed(self.b)}, {}

        def file(path, purpose, by, **fields):
            row = p.sign(seeds[by], purpose, {"from": by, "at": at, **fields})
            there[path] = purpose, row
            return p.digest(p.canonical(row))
        for by, to in ((a, b), (b, a)):
            id = file(f"{remote.LETTERS}/{by}-7.json", "letter", by, to=to, seq=7, body="A letter")
            file(f"{remote.RECEIPTS}/{id}.json", "receipt", to, to=by, message=id)
        file(groups.path(gid, "group"), "remote-group", a, group=gid, name="Garden")
        for by in (a, b):
            file(groups.path(gid, "members", by), "remote-member", by, group=gid, state="on", joined=at)
        file(groups.path(gid, "letters", b + "-7"), "remote-letter", b, group=gid, to=[a], seq=7, body="Other work", joined={a: at})
        id = file(groups.path(gid, "letters", a + "-7"), "remote-letter", a, group=gid, to=[b], seq=7, body="Work", joined={b: at})
        file(groups.path(gid, "receipts", f"{id}-{b}"), "remote-receipt", b, group=gid, message=id, states={b: ["queued", ""]})
        file(groups.path(gid, "orders", a + "-8"), "remote-order", a, group=gid, seq=8, do="withdraw", message=id, target=b)
        return there

    def test_what_is_from_before_a_reset(self):
        self.allow(self.ask())
        self.connected("Desk", "Notebook")
        before = self.between(p.now())
        for name, (_, row) in before.items():
            self.put(name, row)
        self.connected("Desk", "Notebook")   # nothing is wrong with any of it, and all of it is seen
        a, b = self.a.read()["devices"], self.b.read()["devices"]
        self.assertEqual([sorted(m["read"] for m in d["messages"].values()) for d in (a, b)], [[True, True]] * 2)
        item, _ = sorted(b["remote"]["messages"].values(), key=lambda m: m["from"] != self.me(self.a))
        self.assertEqual((len(b["remote"]["groups"]["e" * 32]["members"]), len(item["receipts"]), len(item["orders"])), (2, 1, 1))
        there = {name: self.hub.trees[self.hub.head][name] for name in before}
        odd = {"from": self.me(self.a), "to": self.me(self.b), "seq": 9, "body": "A letter", "at": p.now(), "more": 1}
        self.put(remote.LETTERS + "/" + device_mail.filename(odd), p.sign(self.seed(self.a), "letter", odd))
        self.assertEqual(self.sync(self.b)["notices"], [device_mail.BAD])   # both are on the list: it is wrong
        self.put(remote.LETTERS + "/" + device_mail.filename(odd), None)
        off = {self.me(self.a): self.a, self.me(self.b): self.b}
        self.reset(self.a, "Study")
        self.assertEqual(devices.status(self.a)["notices"], [])
        self.assertEqual(self.sync(self.b)["status"], "reset")
        self.allow(self.ask())
        self.connected("Study", "Notebook")   # nor now
        for store in (self.a, self.b):
            data = store.read()["devices"]
            self.assertEqual((data["messages"], data["remote"]["groups"]), ({}, {}))
        self.assertEqual({name: self.hub.trees[self.hub.head][name] for name in before}, there)   # as the question says

        # A computer that is on the list may still have been in such a group.
        _, stranger = self.stranger("Another")
        now = groups.path("e" * 32, "members", self.me(self.a))
        for seed, gid, wrong in ((self.seed(self.a), "e", 0), (self.seed(self.a), "f", 1), (stranger, "e", 1)):
            self.put(now, p.sign(seed, "remote-member", {"group": gid * 32, "from": self.me(self.a), "at": p.now(),
                                                        "state": "on", "joined": p.now()}))
            self.assertEqual(len(self.sync(self.b)["notices"]), wrong)
        self.put(now, None)

        # Whatever else is put there is told of: it is not what they had written.
        unlisted, theirs = self.stranger("Unlisted")
        keys = {id: p.load_seed(store, dict(id=id, public=p.fold(self.log()).known[id])) for id, store in off.items()}
        late = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(p.timestamp(p.fold(self.log()).left[next(iter(off))][0]) + 1))
        for name, (purpose, row) in before.items():
            bare = {key: value for key, value in row.items() if key != "sig"}
            for what, other in dict(
                    signed_by_another=p.sign(stranger, purpose, bare), not_signed=bare, changed=dict(row, at="2026-01-02T12:00:00Z"),
                    never_listed=p.sign(theirs, purpose, {**bare, "from": unlisted["id"]}),
                    later=p.sign(keys[row["from"]], purpose, dict(bare, at=late)), nothing=dict()).items():
                with self.subTest(name=name.replace("e" * 32, "…"), what=what):
                    self.put(name, other)
                    self.assertEqual(len(self.sync(self.a)["notices"]), 1)
            self.put(name, row)
        self.connected("Study", "Notebook")
        for name in before:   # nor is it where it was
            other = name.replace("-7.json", "-9.json").replace("-8.json", "-9.json").replace("e" * 32, "f" * 32)
            if name.startswith(remote.RECEIPTS):
                other = remote.RECEIPTS + "/" + "0" * 64 + ".json"
            with self.subTest(other=other):
                self.put(other, before[name][1])
                self.assertEqual(len(self.sync(self.a)["notices"]), 1)
                self.put(other, None)

    def test_what_a_removed_computer_had_written(self):
        self.allow(self.ask())
        self.connected("Desk", "Notebook")
        before = self.between(p.now())
        for name, (_, row) in before.items():
            self.put(name, row)
        self.connected("Desk", "Notebook")
        gone, key = self.me(self.b), self.seed(self.b)
        self.do(self.a, "remove", id=gone)
        self.assertEqual(self.sync(self.a)["notices"], [])
        self.assertEqual(self.a.read()["devices"]["messages"], {})
        self.assertEqual(len(self.a.read()["devices"]["remote"]["groups"]), 1)
        _, stranger = self.stranger("Another")
        for name, (purpose, row) in before.items():
            if row["from"] != gone:
                continue
            with self.subTest(name=name.replace("e" * 32, "…")):
                self.put(name, p.sign(stranger, purpose, {key: value for key, value in row.items() if key != "sig"}))
                self.assertEqual(len(self.sync(self.a)["notices"]), 1)
                self.put(name, row)
        self.assertEqual(self.sync(self.a)["notices"], [])
        self.put(f"{remote.LETTERS}/{gone}-9.json", p.sign(key, "letter", {
            "from": gone, "to": self.me(self.a), "seq": 9, "body": "Still here",
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 5))}))
        self.assertEqual(self.sync(self.a)["notices"], [device_mail.BAD])

    def test_a_request_that_is_not_from_where_the_code_is_shown(self):
        code = self.ask()
        true = self.request()
        other, seed = self.stranger("Notebook 2")
        bare = {key: value for key, value in true.items() if key not in ("sig", "proof")}
        theirs = dict(bare, **dict(other, name="Notebook"))
        renewed = dict(theirs, nonce="0" * 32)

        def guessed(row):
            return p.prove(p.pairing_key("0" * 8, row["nonce"]), "pair-new", row)
        for row in (dict(bare, public=other["public"], proof=true["proof"]), dict(theirs, proof=true["proof"]),
                    dict(theirs, proof=guessed(theirs)), dict(renewed, proof=guessed(renewed)),
                    dict(renewed, proof=true["proof"])):
            with self.subTest(row=row):
                self.put(remote.REQUESTS + "/" + true["id"] + ".json", None)
                self.put(remote.REQUESTS + "/" + row["id"] + ".json", p.sign(seed, "request", row))
                self.refused(code, p.WRONG_CODE)
                self.reject()
        self.put(remote.REQUESTS + "/" + true["id"] + ".json", true)
        self.allow(code)
        self.connected("Desk", "Notebook")

    def test_a_request_that_was_changed(self):
        code = self.ask()
        true, seed = self.request(), self.seed(self.b)
        path = remote.REQUESTS + "/" + true["id"] + ".json"
        bare = {key: value for key, value in true.items() if key != "sig"}
        earlier = "2026-01-02T12:00:00Z"
        with patch.object(p, "timestamp", lambda at, real=p.timestamp: real(true["at"] if at == earlier else at)):
            for change in (dict(name="Desk 2"), dict(system="Another"), dict(at=earlier), dict(seen="1" * 64),
                           dict(nonce="1" * 32), dict(proof="1" * 64)):
                with self.subTest(change):
                    self.put(path, p.sign(seed, "request", bare | change))
                    self.refused(code, p.WRONG_CODE)
        for change in (dict(v=3), dict(v=True), dict(v="2"), dict(seen=1), dict(proof=None), dict(more=1)):
            with self.subTest(change):
                self.put(path, p.sign(seed, "request", bare | change))
                status = self.sync(self.a)
                self.assertEqual((status["requests"], len(status["notices"])), ([], 1))
        self.put(path, true)                                  # as it was written, it is taken
        self.allow(code)
        self.connected("Desk", "Notebook")

    def test_each_request_has_its_own_code(self):
        first, before = self.ask(), self.request()
        self.reject()
        self.assertEqual(self.sync(self.b)["status"], "rejected")
        self.assertIsNone(devices.status(self.b)["code"])
        second = self.ask()
        self.assertNotEqual(first, second)
        self.assertNotEqual(before["nonce"], self.request()["nonce"])
        self.refused(first, p.WRONG_CODE)
        self.allow(second)
        self.connected("Desk", "Notebook")

    def test_the_proof_waits_for_the_computer_it_is_for(self):
        self.allow(self.ask())
        me = self.me(self.b)
        long = p.timestamp(p.now()) + 90 * 86400
        with patch.object(time, "time", return_value=long):
            for name in ("Room", "Study"):
                self.do(self.a, "rename", id=self.me(self.a), name=name)   # what this writes clears away the useless
                self.assertEqual(set(self.files(remote.PAIR)), {me + ".json"})
            before = self.b.read()["devices"]
            self.assertEqual(self.sync(self.b)["status"], "active")
            with self.b.edit() as state:   # it was cut off before it had written that down
                state["devices"] = before
            looks = []
            with patch.object(remote, "snapshot", lambda *args, real=remote.snapshot: looks.append(real(*args)) or looks[-1]):
                self.assertEqual(self.sync(self.b)["status"], "active")
            self.assertEqual((looks[0].status, looks[0].expired), ("active", {}))   # nothing to clear away before that
            self.connected("Study", "Notebook")
        self.assertEqual(set(self.files(remote.PAIR)), {me + ".json"})
        self.do(self.b, "rename", id=me, name="Laptop")
        self.assertFalse(self.files(remote.PAIR))
        self.connected("Study", "Laptop")

    def test_the_proof_goes_with_its_computer(self):
        self.allow(self.ask())
        self.do(self.a, "remove", id=self.me(self.b))
        self.assertEqual(self.sync(self.b)["status"], "removed")
        self.put(remote.PAIR + "/notes.json", b"{}")   # not one of these: left alone, and told of
        self.do(self.a, "rename", id=self.me(self.a), name="Room")
        self.assertEqual(set(self.files(remote.PAIR)), {"notes.json"})
        self.assertEqual(len(self.sync(self.a)["notices"]), 1)

    def test_what_a_version_before_has_sent(self):
        code = self.ask()
        old = p.sign(self.seed(self.b), "request", {key: value for key, value in self.request().items()
                                                    if key not in ("v", "seen", "proof", "sig")})
        self.put(remote.REQUESTS + "/" + old["id"] + ".json", old)
        self.refused(code, devices.OLD_REQUEST)
        # One that was asked for before this computer was updated, and is allowed by a computer that was not.
        with self.b.edit() as state:
            data = state["devices"]
            del data["pair"]
            data.update(code="482 913", request_hash=p.digest(p.canonical(old)))
        self.assertEqual((self.sync(self.b)["status"], devices.status(self.b)["code"]), ("waiting", None))
        self.put(remote.LOG, self.added(self.log(), self.me(self.a), self.seed(self.a)))
        self.put(remote.REQUESTS + "/" + old["id"] + ".json", None)
        self.not_believed(remote.BEFORE)
        # It is on the list by that, under its name.
        tail = p.fold(self.log()).tail
        with self.assertRaisesRegex(ValueError, "请换个名字"):
            self.do(self.b, "join", name="notebook", key="u/devices", tail=tail)
        self.allow(self.do(self.b, "join", name="Laptop", key="u/devices", tail=tail)["code"])
        self.connected("Desk", "Notebook", "Laptop")

    def test_those_connected_before_stay_connected(self):
        self.allow(self.ask())
        self.connected("Desk", "Notebook")
        for status in ("active", "alarm"):
            with self.b.edit() as state:   # as a version before has left it
                state["devices"].update(status=status, code="482 913")
                self.assertNotIn("pair", state["devices"])
            self.put(remote.PAIR + "/" + self.me(self.b) + ".json", None)
            self.connected("Desk", "Notebook")
            self.assertIsNone(devices.status(self.b)["code"])


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class NotConnectedTests(unittest.TestCase):
    def test_what_is_offered_after_a_reset(self):
        node(self, r"""
for (const [status, offered] of [["reset", true], ["removed", true], ["alarm", false]]) {
  const asked = [];
  const page = openPage("drawer.html", {api: {
    client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: null}),
    drawer_data: () => ({ok: true, language: "en", groups: [{group: "o/a"}], pending: [], starred: [], status: {}}),
    client_devices_preview: (action, values) => { asked.push([action, values]); return {ok: false, error: "Offline"}; },
    client_devices_status: () => ({ok: true, status, warning: "Check your account", key: "o/d", tail: "t", me: "a",
      default_name: "Laptop", devices: [{id: "b", name: "Desk"}], requests: []})}});
  await page.ready;
  const box = document.querySelector(".device-banner");
  assert.ok(box.textContent.includes("Check your account"));
  assert.deepEqual(box.querySelectorAll("button").map(b => b.textContent), offered ? ["Reconnect", "Old devices unavailable? Reset device list"] : [], status);
  if (!offered) continue;
  page.fire(button(box, "Reconnect"), "click");
  page.fire(document.querySelector(".device-modal-confirm"), "click");
  await page.settle();
  assert.deepEqual(asked, [["join", {name: "Laptop", key: "o/d", tail: "t"}]], status);
}
""")

    def test_what_removing_a_computer_does_not_do(self):
        node(self, r"""
for (const [id, says] of [["b", true], ["a", false]]) {
  const page = openPage("drawer.html", {api: {
    client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: null}),
    drawer_data: () => ({ok: true, language: "en", groups: [{group: "o/a"}], pending: [], starred: [], status: {}}),
    client_devices_preview: (action, values) => ({ok: true, preview_hash: "h", target: {id: values.id, name: "It"}}),
    client_devices_status: () => ({ok: true, status: "active", key: "o/d", tail: "t", me: "a", requests: [],
      devices: [{id: "a", name: "Here", local: true}, {id: "b", name: "Desk"}]})}});
  await page.ready;
  page.fire(document.querySelector(".devices-menu-btn"), "click");
  page.fire(button(document.body, "Manage devices"), "click");
  const row = document.querySelectorAll(".device-manage-row").find(row => row.textContent.includes(id === "a" ? "Here" : "Desk"));
  page.fire(button(row, "Remove"), "click");
  await page.settle();
  const body = document.querySelector(".device-modal-body").textContent;
  assert.equal(body.includes("github.com/settings/applications") && body.includes("GitHub CLI"), says, id);
}
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class RequestCardTests(unittest.TestCase):
    def test_the_code_is_typed_where_it_is_allowed(self):
        node(self, r"""
let requests = [{id: "r", name: "Laptop", proof: "p", request_hash: "q"}], outcome = {ok: false, error: "Offline"};
const looked = [], sent = [];
const status = () => ({ok: true, status: "active", key: "o/d", me: "a", devices: [{id: "a", name: "Here", local: true}], requests});
const page = openPage("drawer.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: null}),
  drawer_data: () => ({ok: true, language: "en", groups: [{group: "o/a"}], pending: [], starred: [], status: {}}),
  client_devices_status: status,
  client_devices_preview: (action, values) => new Promise(done => looked.push({action, values, done})),
  client_devices_confirm: (...args) => { sent.push(args); return outcome; }}});
await page.ready;
const card = document.querySelector(".device-request-card");
const input = card.querySelector("input"), hint = card.querySelector(".device-request-hint");
const allow = card.querySelector(".device-btn-approve"), reject = card.querySelector(".device-btn-reject");
const type = (text, more) => { input.value = text; input.selectionStart = text.length; page.fire(input, "input", more); };
const advice = hint.textContent;
const now = () => [input.value, looked.length, allow.disabled, hint.textContent, hint.classList.contains("is-error")];
assert.deepEqual(now(), ["", 0, true, advice, false]);
for (const [typed, shown] of [["7k3", "7K3"], ["7k3m", "7K3M"], ["7k3mq", "7K3M Q"], ["7K3M ", "7K3M"], ["o\uff2bil- \u4e00", "0K11"]]) {
  type(typed);
  assert.deepEqual(now(), [shown, 0, true, advice, false], typed);
}
type("abc\u4e00", {isComposing: true});                 // left to the input method until it is done
assert.equal(input.value, "abc\u4e00");
type("ok3mi9tl77");
await page.settle();
assert.deepEqual(now(), ["0K3M 19T1", 1, true, advice, false]);
assert.deepEqual([looked[0].action, looked[0].values], ["approve", {id: "r", request_hash: "q", code: "0K3M19T1"}]);
type("0K3M 19T1");                                       // the same again is not asked again
type("0K3M 19T");
type("0K3M 19TX");
await page.settle();
looked[0].done({ok: true, preview_hash: "of the one before"});
await page.settle();
assert.deepEqual(now(), ["0K3M 19TX", 2, true, advice, false]);
looked[1].done({ok: false, error: "Wrong"});
await page.settle();
assert.deepEqual(now(), ["0K3M 19TX", 2, true, "Wrong", true]);
assert.equal(document.querySelector(".device-request-card"), card);   // what was typed is not lost to a refresh
type("0K3M 19T");
assert.deepEqual(now(), ["0K3M 19T", 2, true, advice, false]);
type("0K3M 19T2");
await page.settle();
looked[2].done({ok: true, preview_hash: "x"});
await page.settle();
assert.deepEqual(now(), ["0K3M 19T2", 3, false, advice, false]);
for (const last of [false, true]) {
  if (last) outcome = {...status(), requests: []};
  page.fire(allow, "click");
  assert.deepEqual([input.disabled, allow.disabled, reject.disabled], [true, true, true]);
  await page.settle();
  looked.at(-1).done({ok: true, preview_hash: "h" + last});
  if (last) requests = [];
  await page.settle();
  assert.deepEqual(sent.pop(), ["approve", {id: "r", request_hash: "q", code: "0K3M19T2"}, "h" + last, true]);
  if (!last) assert.deepEqual([now(), input.disabled, reject.disabled], [["0K3M 19T2", 4, false, "Offline", true], false, false]);
}
assert.equal(document.querySelector(".device-request-card"), null);
""")

    def test_a_computer_with_a_version_before_cannot_be_allowed(self):
        node(self, r"""
const page = openPage("drawer.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: null}),
  drawer_data: () => ({ok: true, language: "en", groups: [{group: "o/a"}], pending: [], starred: [], status: {}}),
  client_devices_status: () => ({ok: true, status: "active", key: "o/d", me: "a", devices: [{id: "a", name: "Here", local: true}],
    requests: [{id: "r", name: "Laptop", request_hash: "q"}]})}});
await page.ready;
const card = document.querySelector(".device-request-card");
assert.equal(card.querySelector("input"), null);
assert.deepEqual(card.querySelectorAll("button").map(b => b.textContent), ["Reject"]);
assert.ok(card.textContent.includes("too old"), card.textContent);
""")
