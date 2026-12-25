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

from swall import device_protocol as p, device_repo as remote, devices
from swall.state import Store

from .remote_world import Clone, World
from .test_i18n_page_states import node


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

    def not_believed(self):
        """The new computer is not connected, says why, and never is by that request."""
        for _ in range(2):
            status = self.sync(self.b)
            self.assertEqual((status["status"], status["warning"], status["devices"], status["code"]),
                             ("rejected", remote.UNPROVED, [], None))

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
        self.not_believed()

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
