"""Two installations and an untrusted local bare origin. No network."""
import base64
import json
import threading
import time
from unittest.mock import Mock, patch

from tests.helpers.backend import confirm_backend
from tests.test_analyze import VALID

from swall import device_mail, device_protocol as p, device_repo as remote, devices, groupadmin, handoff, outbox
from swall import scan, send, webui
from swall.groups import delivery_guard
from swall.gitio import Git
from swall.state import FileLock, Store, device_keys, device_waiting, write_json
from tests.git_fixture import RepositoryFixture


KEY = "Fern/dot-bridge-remote-control"


class DevicesFixture(RepositoryFixture):
    """Two computers of one user, each with its own store, and the device repository between them."""
    clone_names = ("editor",)
    author, email = "Fixture", "fixture@example.invalid"

    @staticmethod
    def seed_files(root):
        (root / "README.md").write_bytes(b"fixture")

    def setUp(self):
        super().setUp()
        self.user = dict(login="Fern", id=7, type="User")
        self.info = dict(full_name=KEY, private=True, id=8, owner=self.user,
                         permissions=dict(push=True), default_branch="main")
        self.exists = False
        self.config = dict(repos=[], max_letter_bytes=65536, max_analyses_per_scan=5)
        self.a, self.b = [webui.Api(self.config, Store(self.folder / name / "data")) for name in ("one", "two")]
        for api in (self.a, self.b):
            write_json(api._store.data.parent / "config.json", self.config)
            write_json(api._store.data / "settings.json", dict(ai_backend="none"))
        for mock in (patch.object(send, "gh_command", return_value=("gh", self.gh)),
                     patch.object(groupadmin, "gh_command", return_value=("gh", self.gh)),
                     patch.object(send, "check_origin"), patch.object(groupadmin, "_clone", self.checkout)):
            mock.start()
            self.addCleanup(mock.stop)

    def gh(self, args):
        route = args[2]
        if route == "user":
            return json.dumps(self.user)
        if route == "user/repos":
            self.assertIn("private=true", args)
            self.assertFalse(self.exists)
            self.exists = True
            return json.dumps(self.info)
        if route.startswith("user/repos?"):
            return json.dumps([self.info] if self.exists else [])
        if route == "repos/" + KEY + "/git/ref/heads/main":
            head = Git(self.origin).text("rev-parse", "refs/heads/main")
            return json.dumps(dict(ref="refs/heads/main", object=dict(type="commit", sha=head)))
        if route.endswith("/contents/" + remote.MARK):
            raw = Git(self.origin).blob("main", remote.MARK)
            return json.dumps(dict(type="file", size=len(raw), content=base64.b64encode(raw).decode()))
        self.assertEqual(route, "repos/" + KEY)
        if not self.exists:
            raise send.GitHubHttpError(404)
        return json.dumps(self.info)

    def checkout(self, stage, key, branch):
        self.assertEqual((key, branch), (KEY, "main"))
        Git(stage).run("clone", "--no-checkout", str(self.origin), "repo")
        return Git(stage / "repo")

    def apply(self, api, action, **args):
        preview = api.client_devices_preview(action, args)
        self.assertTrue(preview["ok"], preview)
        result = api.client_devices_confirm(action, args, preview["preview_hash"], True)
        self.assertTrue(result["ok"], result)
        return result

    def mark(self, api, id):
        result = api.client_devices_mark_read(id)
        self.assertTrue(result["ok"], result)
        return result

    def sync(self, api):
        devices.sync(self.config, api._store)
        return api.client_devices_status()

    def start(self):
        self.assertEqual(self.a.client_devices_status()["status"], "disabled")
        initial = self.apply(self.a, "enable", name="Desk")
        self.assertEqual(initial["status"], "active")
        found = self.b.client_devices_discover()
        self.assertTrue(found["ok"], found)
        repo, = found["repositories"]
        self.assertEqual(repo["devices"][0]["name"], "Desk")
        return self.join(repo)

    def join(self, repo):
        waiting = self.apply(self.b, "join", name="Notebook", key=KEY, tail=repo["tail"])
        self.assertEqual(waiting["status"], "waiting")
        self.assertFalse(self.b.client_devices_messages(repo["devices"][0]["id"])["ok"])
        request, = self.sync(self.a)["requests"]
        self.assertEqual(len(device_keys(self.a._store.read())), 1)
        return dict(id=request["id"], request_hash=request["request_hash"], code=waiting["code"])

    def pair(self):
        self.apply(self.a, "approve", **self.start())
        self.assertEqual(self.sync(self.b)["status"], "active")
        return self.a.client_devices_status()["me"], self.b.client_devices_status()["me"]

    def edit(self, path, raw):
        git = self.clones[0]
        git.fetch("main")
        base = git.pin("main")
        before = git.objects(base, path.rsplit("/", 1)[0]).get(path.split("/")[-1])
        remote.publish(self.a._store, git, "main", base, {path: (before[0] if before else b"000000", b"100644", raw)})


class DevicesTests(DevicesFixture):
    def test_device_chat_without_groups_revalidates_on_restore(self):
        me, peer = self.pair()
        api = self.a
        self.assertEqual(api.client_groups(), [])
        api._chat_window = Mock()
        target = dict(device=peer, label="Notebook")
        version = api.client_chat_target(True)["version"]
        with patch.object(api, "_refresh") as refresh:
            self.assertEqual(api.open_device_chat(peer), dict(ok=True, **target))
            refresh.assert_called_once_with(drawer_only=True, groups=[], kinds=["focus"])
        api._chat_window.set_title.assert_called_once_with("Dot Bridge · Notebook")
        api._chat_window.show.assert_called_once_with()
        for invalid in ("0" * 32, KEY, None, []):
            self.assertFalse(api.open_device_chat(invalid)["ok"])
        self.assertEqual(api.client_chat_target(True), dict(chat_open=True, version=version, **target))
        api._present_chat = Mock()
        api.toggle_drawer(False)
        self.assertFalse(api.client_chat_target()["chat_open"])
        with patch.object(api, "_refresh") as refresh:
            self.apply(api, "rename", id=peer, name="Room")
            refresh.assert_called_with(groups=[], kinds=["devices"])
        api.toggle_drawer(True)
        target["label"] = "Room"
        self.assertEqual(api._present_chat.call_args.args[:2], (True, target))
        self.assertEqual(api.client_chat_target(), dict(chat_open=True, **target))
        api.toggle_drawer(False)
        api._present_chat.reset_mock()
        self.apply(api, "remove", id=peer)
        api.toggle_drawer(True)
        self.assertFalse(api.open_device_chat(peer)["ok"])
        self.assertFalse(api.client_chat_target()["chat_open"])
        api._present_chat.assert_not_called()

    def test_a_computer_is_connected_whatever_is_in_the_place_of_its_proof(self):
        request = self.start()
        path = remote.PAIR + "/" + request["id"] + ".json"
        self.edit(path, b"{}")
        self.sync(self.a)
        self.apply(self.a, "approve", **request)
        self.assertNotEqual(Git(self.origin).blob("main", path), b"{}")
        self.assertEqual(self.sync(self.b)["status"], "active")

    def test_remove_rejoin_reset(self):
        a, b = self.pair()
        self.assertFalse(self.a.client_devices_preview("rename", dict(id=b, name="DESK"))["ok"])
        self.apply(self.a, "rename", id=b, name="Room")
        pending = self.apply(self.b, "send", to=a, body="Before removal")
        with self.b._store.edit() as state:
            # Simulate a client upgraded while the other computer was removing it.
            self.assertEqual(state["devices"].pop("local_name"), "Room")
        self.apply(self.a, "remove", id=b)
        removed = self.sync(self.b)
        self.assertEqual(removed["status"], "removed")
        self.assertEqual(removed["default_name"], "Room")
        self.assertEqual(self.b._store.read()["outbox"][pending["job"]]["status"], "failed")
        self.assertFalse(Git(self.origin).objects("main", remote.LETTERS))
        self.assertFalse(self.b.client_devices_messages(a)["ok"])
        self.assertFalse(self.b.client_devices_preview("send", dict(to=a, body="hi"))["ok"])
        again = self.join(removed)
        self.assertNotEqual(again["id"], b)
        self.apply(self.a, "approve", **again)
        active = self.sync(self.b)
        self.assertEqual(active["status"], "active")
        self.apply(self.b, "reset", name="New", tail=active["tail"])
        reset = self.sync(self.a)
        self.assertEqual(reset["status"], "reset")
        self.assertIn("GitHub", reset["warning"])
        self.assertFalse(self.a.client_devices_preview("send", dict(to=active["me"], body="hi"))["ok"])
        self.assertFalse(self.a.client_devices_messages(active["me"])["ok"])

    def test_dismiss_removed_device_mail_until_rejected_entries_change(self):
        a, b = self.pair()
        self.assertEqual(set(Git(self.origin).objects("main", remote.PAIR)), {b + ".json"})
        self.apply(self.b, "send", to=a, body="Before removal")
        self.sync(self.b)
        self.assertFalse(Git(self.origin).objects("main", remote.PAIR))   # read, and of no use any more
        path = remote.LETTERS + "/" + b + "-1.json"
        self.apply(self.a, "remove", id=b)
        self.assertEqual(self.sync(self.a)["notices"], [])   # what it had written is no fault
        self.edit(path, b"[]")
        removed = self.sync(self.a)
        notice, = removed["notices"]
        first, = removed["notice_ids"]
        self.assertTrue(self.a.client_devices_dismiss_notice(first)["ok"])
        self.assertFalse(self.sync(self.a)["notices"])
        self.apply(self.a, "rename", id=a, name="Room")
        self.assertFalse(devices.status(Store(self.a._store.data))["notices"])
        self.edit(path, b"{}")
        changed = self.sync(self.a)
        self.assertEqual(changed["notices"], [notice])
        second, = changed["notice_ids"]
        self.assertNotEqual(first, second)
        self.a.client_devices_dismiss_notice(first)
        self.assertEqual(self.a.client_devices_status()["notice_ids"], [second])

        # A user upgrading from a text-only cache can dismiss before the first scan.
        with self.a._store.edit() as state:
            del state["devices"]["notice_ids"]
        legacy, = self.a.client_devices_status()["notice_ids"]
        self.a.client_devices_dismiss_notice(legacy)
        self.assertFalse(self.sync(self.a)["notices"])

    def test_substitution(self):
        request = self.start()
        tail = self.a.client_devices_status()["tail"]
        preview = self.a.client_devices_preview("approve", request)
        path = remote.REQUESTS + "/" + request["id"] + ".json"
        original = p.parse(Git(self.origin).blob("main", path))
        del original["sig"]
        seed, key = p.ed25519.ed25519_keygen()
        forged = p.sign(seed, "request", dict(original, public=key.hex()))
        self.edit(path, p.canonical(forged))
        self.assertFalse(self.a.client_devices_confirm("approve", request, preview["preview_hash"], True)["ok"])
        new, = self.sync(self.a)["requests"]
        refused = self.a.client_devices_preview("approve", dict(request, request_hash=new["request_hash"]))
        self.assertEqual((refused["ok"], refused["error"]), (False, p.WRONG_CODE))
        self.apply(self.a, "reject", id=new["id"], request_hash=new["request_hash"])
        self.assertEqual(self.a.client_devices_status()["tail"], tail)
        self.assertEqual(self.sync(self.b)["status"], "rejected")

    def test_alarm(self):
        self.pair()
        log = Git(self.origin).blob("main", remote.LOG)
        roster = p.fold(log)
        fake = dict(type="add", seq=roster.count, prev=roster.tail, at=p.now(), by=self.a.client_devices_status()["me"],
                    id="0"*32, public="1"*64, name="Unknown", system="Linux", request="2"*64)
        for raw in (log + p.canonical(fake) + b"\n", log.split(b"\n")[0] + b"\n"):
            self.edit(remote.LOG, raw)
            for api in (self.a, self.b):
                tail = api.client_devices_status()["tail"]
                with self.assertRaises(p.InvalidRoster):
                    self.sync(api)
                self.assertEqual(api.client_devices_status()["status"], "alarm")
                self.assertEqual(api.client_devices_status()["tail"], tail)
                self.assertEqual(len(api.client_devices_status()["devices"]), 2)
                peer = next(m["id"] for m in api.client_devices_status()["devices"] if not m["local"])
                self.assertFalse(api.open_device_chat(peer)["ok"])

        self.edit(remote.LOG, log)
        for api in (self.a, self.b):
            self.assertEqual(self.sync(api)["status"], "active")

    def test_start_requires_preview_bound_to_account(self):
        values = dict(name="Desk")
        preview = self.a.client_devices_start_preview("enable", values)
        self.assertTrue(preview["private"])
        self.assertEqual(preview["key"], KEY)
        token = preview["preview_hash"]
        self.assertFalse(self.a.client_devices_start_confirm("enable", values, token, 1)["ok"])
        with patch.dict(self.user, id=42):
            self.assertFalse(self.a.client_devices_start_confirm("enable", values, token, True)["ok"])
        self.assertFalse(self.exists)
        result = self.a.client_devices_start_confirm("enable", values, token, True)
        self.assertEqual(result["status"], "active")
        with patch.dict(self.info, private=False):
            with self.assertRaisesRegex(ValueError, remote.HOST_ERROR):
                self.sync(self.a)
        self.assertEqual(self.a.client_devices_status()["status"], "alarm")

    def test_existing(self):
        self.exists = True
        self.assertFalse(self.a.client_devices_preview("enable", dict(name="Desk"))["ok"])
        self.assertFalse(self.a.client_devices_preview("join", dict(key=KEY, name="Desk"))["ok"])
        self.assertNotIn("devices", self.a._store.read())

    def test_local_send_and_device_poll_without_a_group_scan(self):
        request = self.start()
        self.apply(self.a, "approve", **request)
        waiting = self.b._store.read()["devices"]
        self.assertTrue(devices.poll(self.config, self.b._store, waiting))
        self.assertEqual(self.b.client_devices_status()["status"], "active")
        sender = self.a._store.read()["devices"]
        peer = waiting["repo"]["me"]
        me = sender["repo"]["me"]
        draft = dict(to=peer, me=me, tail=sender["tail"], body="First")
        self.a._device_wake.clear()
        with patch.object(remote, "current", side_effect=AssertionError("no fetch during enqueue")), \
                patch.object(remote, "publish", side_effect=AssertionError("no push during enqueue")), \
                FileLock(self.a._store.data / "devices.lock", stale_after=None):
            self.assertFalse(devices.poll(self.config, self.a._store, sender))
            for bad in (dict(me=peer), dict(tail="0"*64), dict(to="0"*32),
                        dict(to=[]), dict(body="  "), dict(extra=True), dict(directory="not a task"),
                        dict(task=True, directory="x"*1001)):
                self.assertFalse(self.a.client_devices_send(draft | bad)["ok"], bad)
            self.assertFalse(self.a._store.read()["outbox"])
            self.assertTrue(self.a.client_devices_send(draft)["queued"])
            self.assertTrue(self.a._device_wake.is_set())
            self.assertTrue(self.a.client_devices_send(dict(draft, body="Second"))["queued"])
        # A background fetch based on the old snapshot cannot reuse a sequence number.
        snap = remote.snapshot(Git(sender["repo"]["path"]), sender["repo"], sender)
        devices.remember(self.a._store, sender, snap)
        self.assertTrue(self.a.client_devices_send(dict(draft, body="Third"))["queued"])
        pending = self.a.client_devices_messages(peer)["messages"]
        self.assertEqual([m["seq"] for m in pending], [1, 2, 3])
        self.assertEqual([m["delivery"] for m in pending], ["pending"] * 3)
        with patch.object(remote, "publish", wraps=remote.publish) as publish:
            self.assertTrue(devices.drain(self.config, self.a._store))
            self.assertEqual(publish.call_count, 1)
        self.assertTrue(devices.poll(self.config, self.b._store, self.b._store.read()["devices"]))
        self.assertFalse(devices.poll(self.config, self.b._store, self.b._store.read()["devices"]))
        received = self.b.client_devices_messages(me)["messages"]
        self.assertEqual([m["body"] for m in received], ["First", "Second", "Third"])
        self.assertEqual(received[1]["body"], "Second")
        self.assertTrue(self.a.client_devices_send(dict(draft, to=me, body="Memo"))["queued"])
        self.assertTrue(devices.drain(self.config, self.a._store))
        memo, = self.a.client_devices_messages(me)["messages"]
        self.assertEqual((memo["body"], memo["delivery"], memo["read"]), ("Memo", "published", True))
        self.assertEqual(self.a.client_devices_status()["devices"][0]["id"], me)
        self.assertFalse(self.a._store.read()["outbox"])

    def test_a_preview_that_finds_a_newer_list_keeps_the_messages(self):
        me, peer = self.pair()
        self.apply(self.a, "send", to=peer, body="First")
        self.sync(self.a)
        self.sync(self.b)
        self.apply(self.a, "send", to=peer, body="Second")
        self.sync(self.a)
        self.apply(self.a, "rename", id=me, name="Laptop")
        self.assertTrue(self.b.client_devices_preview("rename", dict(id=me, name="Other"))["ok"])   # and closed again
        self.assertEqual([row["body"] for row in self.b.client_devices_messages(me)["messages"]], ["First", "Second"])
        self.assertFalse(devices.poll(self.config, self.b._store, self.b._store.read()["devices"]))

    def test_simultaneous_messages_retry_once_without_waiting_or_duplicates(self):
        a, b = self.pair()
        tail = self.a.client_devices_status()["tail"]
        for sender, me, to, body in ((self.a, a, b, "First"), (self.b, b, a, "Second")):
            self.assertTrue(sender.client_devices_send(dict(me=me, to=to, tail=tail, body=body))["queued"])
        original = send.push_candidate
        pushes = []

        def interleave(git, branch, base, candidate):
            pushes.append(base)
            if len(pushes) == 1:
                # Before the first push reaches the server, B wins the lease.
                self.assertTrue(devices.drain(self.config, self.b._store))
            return original(git, branch, base, candidate)

        with patch.object(send, "push_candidate", side_effect=interleave):
            self.assertTrue(devices.drain(self.config, self.a._store))
        self.assertEqual(len(pushes), 3)
        self.assertEqual(pushes[0], pushes[1])
        self.assertNotEqual(pushes[2], pushes[1])
        self.sync(self.b)
        for api, peer in ((self.a, b), (self.b, a)):
            self.assertFalse(api._store.read()["outbox"])
            self.assertCountEqual([m["body"] for m in api.client_devices_messages(peer)["messages"]],
                                  ["First", "Second"])

    def test_direct_send_rechecks_recipient_and_keeps_the_next_message(self):
        a, b = self.pair()
        state = self.a.client_devices_status()
        draft = dict(me=a, to=b, tail=state["tail"], body="Before the rename")
        self.apply(self.b, "rename", id=b, name="New name")
        job = self.a.client_devices_send(draft)["job"]
        self.assertTrue(devices.drain(self.config, self.a._store))
        self.assertEqual(self.a._store.read()["outbox"][job]["status"], "failed")
        self.assertFalse(Git(self.origin).objects("main", remote.LETTERS))
        self.assertFalse(self.a.client_devices_send(draft)["ok"])
        draft.update(tail=self.a.client_devices_status()["tail"], body="After the rename")
        self.assertTrue(self.a.client_devices_send(draft)["queued"])
        self.assertTrue(devices.drain(self.config, self.a._store))
        self.sync(self.b)
        received, = self.b.client_devices_messages(a)["messages"]
        self.assertEqual(received["body"], draft["body"])

    def test_incoming_visible_and_queue_free_during_analysis(self):
        a, b = self.pair()
        confirm_backend(self.config, self.b._store.data)
        tail = self.a.client_devices_status()["tail"]
        self.assertTrue(self.a.client_devices_send(dict(me=a, to=b, tail=tail, body="Incoming"))["queued"])
        devices.drain(self.config, self.a._store)

        def analyze(*args, **kwargs):
            message, = self.b.client_devices_messages(a)["messages"]
            self.assertEqual(message["analysis_state"], "pending")
            self.assertFalse(message["handoff_ready"])
            reply = dict(me=b, to=a, tail=tail, body="Reply")
            self.assertTrue(self.b.client_devices_send(reply)["queued"])
            self.assertTrue(devices.drain(self.config, self.b._store))
            return VALID, None

        self.assertEqual(devices.sync(self.config, self.b._store, analyzer=analyze, budget=1), 0)
        messages = self.b.client_devices_messages(a)["messages"]
        self.assertEqual(len(messages), 2)
        self.assertEqual(next(m for m in messages if m["to"] == b)["analysis"], VALID)
        self.assertEqual(self.b._store.read()["devices"]["seq"], 1)
        self.assertFalse(self.b._store.read()["outbox"])

    def test_what_is_written_after_another_was_seen_comes_after_it(self):
        """All in one second, whichever of the two has the lower ID; the last word is from the one that wrote less."""
        for order in ("aabab", "bbaba"):
            with self.subTest(order):
                self.setUp()
                a, b = self.pair()
                with patch.object(p, "now", return_value=p.now()):
                    for number, name in enumerate(order, 1):
                        api, me, peer = (self.a, a, b) if name == "a" else (self.b, b, a)
                        draft = dict(me=me, to=peer, tail=api._store.read()["devices"]["tail"], body=str(number))
                        self.assertTrue(api.client_devices_send(draft)["ok"])
                        self.assertTrue(devices.drain(self.config, api._store))
                        self.sync(self.a)
                        self.sync(self.b)
                for api, peer in ((self.a, b), (self.b, a)):
                    self.assertEqual([m["body"] for m in api.client_devices_messages(peer)["messages"]], list("12345"))
                    self.assertEqual([d["last_preview"] for d in api.client_devices_status()["devices"]
                                      if d["id"] == peer], ["5"])

    def test_conversations(self):
        a, b = self.pair()
        for source, target, sender, peer in [(self.a, self.b, a, b), (self.b, self.a, b, a)]:
            draft = dict(to=peer, body="Hello")
            self.assertFalse(source.client_devices_preview("send", dict(draft, unknown=True))["ok"])
            preview = source.client_devices_preview("send", draft)
            self.assertTrue(preview["ok"], preview)
            self.assertEqual(set(preview["envelope"]), {"from", "to", "body", "seq"})
            self.assertFalse(source.client_devices_confirm("send", draft, preview["preview_hash"])["ok"])
            self.assertFalse(source.client_devices_confirm("send", dict(draft, body="changed"),
                                                           preview["preview_hash"], True)["ok"])
            with patch.object(source, "_refresh") as refresh:
                result = self.apply(source, "send", **draft)
                refresh.assert_called_with(groups=[], kinds=["devices"])
            self.assertTrue(source._device_wake.is_set())
            self.assertTrue(result["queued"])
            self.assertTrue(devices.drain(self.config, source._store))
            confirm_backend(self.config, target._store.data)
            analyzer = Mock(return_value=(VALID, None))
            devices.sync(self.config, target._store, analyzer=analyzer, budget=1)
            analyzer.assert_called_once()
            raw = analyzer.call_args.args[0]
            names = "Desk → Notebook" if source is self.a else "Notebook → Desk"
            self.assertEqual(raw, names + "\n\nHello")
            listed = target.client_devices_messages(sender)
            self.assertTrue(listed["ok"], listed)
            message, = [m for m in listed["messages"] if m["from"] == sender]
            self.assertEqual(message["body"], "Hello")
            self.assertNotIn("task", message)
            self.assertEqual(message["analysis"], VALID)
            self.assertEqual(len(device_keys(target._store.read())), 1)
            review = target.client_devices_preview("handoff", dict(id=message["id"], target="file"))
            self.assertEqual(review["raw"], raw)
            queued = self.mark(target, message["id"])
            # As a letter's: the receipt goes out with the next sync, with no time to take it back first.
            waiting, = [m for m in target.client_devices_messages(sender)["messages"] if m["id"] == message["id"]]
            self.assertEqual([waiting[k] for k in ("receipt", "outbox_id", "attempts", "read")],
                             ["pending", queued["job"], 0, False])
            self.assertFalse([name for row in (queued, waiting) for name in row if name == "undo_until"])
            self.assertNotIn(message["id"] + ".json", Git(self.origin).objects("main", remote.RECEIPTS))
            delivered = self.sync(target)
            self.assertFalse(target._store.read()["outbox"], target._store.read()["outbox"])
            self.assertFalse(delivered["notices"])
            self.assertTrue(Git(self.origin).objects("main", remote.RECEIPTS))
            self.assertFalse(self.sync(source)["notices"])
            rows = source.client_devices_messages(peer)["messages"]
            self.assertTrue(next(m for m in rows if m["id"] == message["id"])["read"])

    def test_a_read_receipt_that_has_not_gone_out_is_taken_back_as_a_letters_is(self):
        a, b = self.pair()
        tail = self.a.client_devices_status()["tail"]
        self.assertTrue(self.a.client_devices_send(dict(me=a, to=b, tail=tail, body="Hello"))["queued"])
        self.assertTrue(devices.drain(self.config, self.a._store))
        self.sync(self.b)
        store = self.b._store
        message, = self.b.client_devices_messages(a)["messages"]

        def read_on(side, peer):
            return next(m for m in side.client_devices_messages(peer)["messages"] if m["id"] == message["id"])

        # It blinks on the tray until it is marked as read, and is counted until then: both change at once (its
        # doorbell rings), the receipt still to go out.
        self.assertEqual(device_keys(store.read()), {store.key("devices", message["id"])})
        with patch("swall.health.ring") as ring:
            job = self.mark(self.b, message["id"])["job"]
        ring.assert_called_with(store.data)
        self.assertEqual((device_keys(store.read()), len(device_waiting(store.read()))), (set(), 1))
        self.assertEqual(scan._summary(store, [])["attention"]["letters"], 0)
        with delivery_guard(store.read()["devices"]["repo"], store):   # being synced right now: nothing changes
            result = self.b.client_cancel_outbox([job])
        self.assertEqual((result["ok"], result["code"], result["results"][0]["outcome"]), (False, "busy", "busy"))
        self.assertIn(job, store.read()["outbox"])
        with patch("swall.health.ring") as ring:
            result = self.b.client_cancel_outbox([job])
        self.assertEqual(result, dict(ok=True, groups=[], results=[dict(id=job, outcome="cancelled", kind="device",
                                                                       message=message["id"])]))
        ring.assert_called_once_with(store.data)
        self.assertEqual(device_keys(store.read()), set())      # taken back by hand: it waits, but does not blink
        self.assertEqual(scan._summary(store, [])["attention"]["letters"], 1)
        store.snapshot(tray_repos=[])                           # nor after a scan, which forgets what waits no more
        self.assertEqual((device_keys(store.read()), len(device_waiting(store.read()))), (set(), 1))
        self.assertEqual(store.read()["outbox"], {})
        again = read_on(self.b, a)
        self.assertFalse(again["read"])
        self.assertNotIn("receipt", again)
        self.assertEqual(self.b.client_cancel_outbox([job])["results"][0]["outcome"], "gone")
        self.sync(self.b)
        self.sync(self.a)
        self.assertNotIn(message["id"] + ".json", Git(self.origin).objects("main", remote.RECEIPTS))
        self.assertFalse(read_on(self.a, b)["read"])
        # One that has been tried may have gone out: taken back all the same, and said so.
        job = self.mark(self.b, message["id"])["job"]
        with store.edit() as state:
            state["outbox"][job]["attempts"] = 1
        self.assertEqual(device_mail.cancel(store, job)[0], "maybe_delivered")
        # Read again and left alone: it goes out. One an older version queued with an undo window waits that out, and
        # the page is not told of it.
        job = self.mark(self.b, message["id"])["job"]
        due = time.time() + 10
        with store.edit() as state:
            state["outbox"][job].update(undo_until=due, next_attempt=due)
        self.assertNotIn("undo_until", read_on(self.b, a))
        self.assertAlmostEqual(outbox.wait_seconds(store.read(), 60, due - 4, device=True), 4, 3)
        self.assertEqual(outbox.wait_seconds(store.read(), 60, due - 4), 60)   # not the groups'
        self.sync(self.b)
        self.assertIn(job, store.read()["outbox"])
        with patch("swall.devices.time.time", return_value=due + 1):
            self.sync(self.b)
            self.sync(self.a)
        self.assertTrue(read_on(self.a, b)["read"])
        self.assertTrue(read_on(self.b, a)["read"])

    def test_a_failed_read_receipt_is_discarded_and_the_message_can_be_read_again(self):
        # A receipt that failed is not tried again, and marking the message as read again is refused while it is
        # queued: discarded (client_cancel_outbox), the message is unread and its next receipt goes out.
        a, b = self.pair()
        tail = self.a.client_devices_status()["tail"]
        self.assertTrue(self.a.client_devices_send(dict(me=a, to=b, tail=tail, body="Hello"))["queued"])
        self.assertTrue(devices.drain(self.config, self.a._store))
        self.sync(self.b)
        store = self.b._store
        message, = self.b.client_devices_messages(a)["messages"]

        def read_on(side, peer):
            return next(m for m in side.client_devices_messages(peer)["messages"] if m["id"] == message["id"])

        job = self.mark(self.b, message["id"])["job"]
        with patch("swall.device_mail._prepare", side_effect=ValueError("refused")):
            self.sync(self.b)
        self.assertEqual(store.read()["outbox"][job]["status"], "failed")
        self.assertEqual([read_on(self.b, a)[k] for k in ("receipt", "outbox_id", "read")], ["failed", job, False])
        with patch("swall.devices.time.time", return_value=time.time() + 60):
            self.sync(self.b)                                      # not tried again
        self.assertEqual(store.read()["outbox"][job]["attempts"], 1)
        refused = self.b.client_devices_mark_read(message["id"])
        self.assertFalse(refused["ok"], refused)
        self.assertEqual(list(store.read()["outbox"]), [job])
        result = self.b.client_cancel_outbox([job])
        self.assertEqual(result, dict(ok=True, groups=[], results=[dict(id=job, outcome="maybe_delivered", kind="device",
                                                                       message=message["id"])]))
        self.assertEqual(store.read()["outbox"], {})
        self.assertNotIn("receipt", read_on(self.b, a))
        self.mark(self.b, message["id"])
        self.sync(self.b)
        self.sync(self.a)
        self.assertTrue(read_on(self.a, b)["read"])
        self.assertTrue(read_on(self.b, a)["read"])

    def unread(self, *bodies):
        """The devices a and b, and what a has sent b: body -> id."""
        a, b = self.pair()
        self.write(a, b, *bodies)
        self.sync(self.b)
        return a, b, {m["body"]: m["id"] for m in self.b.client_devices_messages(a)["messages"]}

    def write(self, a, b, *bodies):
        for body in bodies:
            tail = self.a.client_devices_status()["tail"]
            self.assertTrue(self.a.client_devices_send(dict(me=a, to=b, tail=tail, body=body))["queued"])
        self.assertTrue(devices.drain(self.config, self.a._store))

    def was_read(self, api, peer):
        return {m["body"]: m["read"] for m in api.client_devices_messages(peer)["messages"]}

    def test_marking_as_read_waits_for_nothing(self):
        # Nothing is fetched, a push under way is not waited for, and what the sender has sent meanwhile is no obstacle:
        # the receipt is signed from what the last sync verified, and goes out on the remote as it is by then.
        a, b, ids = self.unread("First", "Second")
        store = self.b._store
        args = dict(id=ids["First"], target="file")
        with patch.object(remote, "current", side_effect=OSError("offline")):
            self.assertFalse(self.b.client_devices_preview("handoff", args)["ok"])      # the control: this one fetches
            self.mark(self.b, ids["First"])
        started, go = threading.Event(), threading.Event()
        publish = remote.publish

        def slow(*args, **kwargs):
            started.set()
            self.assertTrue(go.wait(30))
            return publish(*args, **kwargs)

        with patch.object(remote, "publish", side_effect=slow):
            push = threading.Thread(target=devices.drain, args=(self.config, store))
            push.start()
            try:
                self.assertTrue(started.wait(30))
                self.assertTrue(FileLock(store.data / "devices.lock", stale_after=None).observed_active())
                self.mark(self.b, ids["Second"])
            finally:
                go.set()
                push.join(30)
        self.assertEqual(self.was_read(self.b, a), {"First": True, "Second": False})
        self.write(a, b, "Third")                                       # b has not seen it: its pin is behind
        self.assertNotEqual(store.read()["devices"]["pin"], Git(self.origin).text("rev-parse", "refs/heads/main"))
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual(store.read()["outbox"], {})
        for api, peer in ((self.a, b), (self.b, a)):
            self.assertEqual(self.was_read(api, peer), {"First": True, "Second": True, "Third": False})

    def test_only_an_unread_message_for_this_device_is_marked_as_read(self):
        a, b, ids = self.unread("Hello")
        for api, id in ((self.a, ids["Hello"]), (self.b, "f" * 64), (self.b, None), (self.b, ["x"])):
            self.assertFalse(api.client_devices_mark_read(id)["ok"], id)
            self.assertEqual(api._store.read()["outbox"], {})
        for change in (dict(status="alarm"), dict(public="0" * 64)):
            before = self.b._store.read()["devices"]
            with self.b._store.edit() as state:
                state["devices"].update(change)
            self.assertFalse(self.b.client_devices_mark_read(ids["Hello"])["ok"], change)
            with self.b._store.edit() as state:
                state["devices"] = before
        self.mark(self.b, ids["Hello"])                                 # the control
        self.assertFalse(self.b.client_devices_mark_read(ids["Hello"])["ok"])            # queued already
        self.sync(self.b)
        self.assertEqual(self.was_read(self.b, a), {"Hello": True})
        self.assertFalse(self.b.client_devices_mark_read(ids["Hello"])["ok"])            # read already

    def test_a_receipt_is_checked_again_as_it_is_pushed(self):
        # Marked as read without a look at the remote: what has changed there since is seen by the push.
        a, b, ids = self.unread("Kept", "Changed")
        store = self.b._store
        jobs = {body: self.mark(self.b, id)["job"] for body, id in ids.items()}
        self.edit(remote.LETTERS + "/" + a + "-2.json", b"{}")
        self.sync(self.b)
        self.assertEqual([(id, t["status"]) for id, t in store.read()["outbox"].items()], [(jobs["Changed"], "failed")])
        self.assertEqual(set(Git(self.origin).objects("main", remote.RECEIPTS)), {ids["Kept"] + ".json"})

    def test_no_receipt_goes_out_to_a_device_taken_off_the_list(self):
        a, b, ids = self.unread("Hello")
        job = self.mark(self.b, ids["Hello"])["job"]
        self.apply(self.b, "remove", id=a)                              # its sender
        self.assertEqual(list(self.b._store.read()["outbox"]), [job])
        self.sync(self.b)
        self.assertEqual(self.b._store.read()["outbox"][job]["status"], "failed")
        self.assertEqual(Git(self.origin).objects("main", remote.RECEIPTS), {})

    def test_no_receipt_goes_out_from_a_device_taken_off_the_list(self):
        a, b, ids = self.unread("Hello")
        self.mark(self.b, ids["Hello"])
        self.apply(self.a, "remove", id=b)
        self.assertEqual(self.sync(self.b)["status"], "removed")
        self.assertEqual(Git(self.origin).objects("main", remote.RECEIPTS), {})

    def test_a_receipt_that_had_gone_out_after_all_is_not_sent_again(self):
        # The answer to the push was lost: tried, it can be taken back ("maybe delivered"). Marked as read once more, the
        # new receipt finds the first one on the remote: read is read, and nothing is left to fail.
        a, b, ids = self.unread("Hello")
        store, publish = self.b._store, remote.publish

        def lost(*args, **kwargs):
            publish(*args, **kwargs)
            raise OSError("fixture: no answer")

        job = self.mark(self.b, ids["Hello"])["job"]
        with patch.object(remote, "publish", side_effect=lost):
            self.sync(self.b)
        self.assertEqual(store.read()["outbox"][job]["attempts"], 1)
        self.assertEqual(self.b.client_cancel_outbox([job])["results"][0]["outcome"], "maybe_delivered")
        first = Git(self.origin).objects("main", remote.RECEIPTS)
        self.assertEqual(set(first), {ids["Hello"] + ".json"})
        with patch.object(p, "now", return_value="2099-01-01T00:00:00Z"):
            self.assertNotEqual(self.mark(self.b, ids["Hello"])["job"], job)
        self.sync(self.b)
        self.assertEqual(store.read()["outbox"], {})
        self.assertEqual(Git(self.origin).objects("main", remote.RECEIPTS), first)
        self.assertEqual(self.was_read(self.b, a), {"Hello": True})

    def test_a_message_marked_as_read_can_still_be_handed_off(self):
        # By mistake, or while its analysis was under way: only whether there is one counts (or that there is no AI).
        # "Early" is marked and its receipt pushed before its analysis, "Going" during it, "Queued" is marked with its
        # receipt waiting.
        a, b, ids = self.unread("Early", "Going", "Queued")
        store = self.b._store
        row = lambda body: next(m for m in self.b.client_devices_messages(a)["messages"] if m["body"] == body)
        args = lambda body: dict(id=ids[body], target="codex")
        confirm_backend(self.config, store.data)
        self.sync(self.b)
        self.assertFalse(row("Going")["handoff_ready"])
        self.assertFalse(self.b.client_devices_preview("handoff", args("Going"))["ok"])  # the control: not analyzed yet
        self.mark(self.b, ids["Early"])
        self.sync(self.b)
        self.assertEqual([row("Early")[k] for k in ("read", "handoff_ready", "analysis_state")], [True, False, "pending"])

        def analyzer(raw, *_args, **_kwargs):
            if "Going" in raw:
                self.mark(self.b, ids["Going"])
                self.sync(self.b)
                self.assertEqual((row("Going")["read"], row("Going")["handoff_ready"]), (True, False))
            return VALID, None

        devices.sync(self.config, store, analyzer=analyzer, budget=3)
        job = self.mark(self.b, ids["Queued"])["job"]
        self.assertEqual([(row(body)["read"], row(body).get("receipt"), row(body)["handoff_ready"], row(body)["analysis"])
                          for body in ids], [(True, None, True, VALID)] * 2 + [(False, "pending", True, VALID)])
        with patch("swall.handoff.available_targets", return_value=["codex"]), \
                patch("swall.handoff.open_handoff", return_value={"outcome": "started"}) as launch:
            for body in ids:
                result = self.apply(self.b, "handoff", **args(body))
                self.assertEqual((result["outcome"], result["read"], list(store.read()["outbox"])),
                                 ("started", False, [job]))             # no second receipt
        self.assertEqual(launch.call_count, 3)

    def test_a_message_being_sent_is_not_taken_back_as_a_receipt_is(self):
        # client_cancel_outbox takes back the read receipts of device messages only, not a message on its way.
        a, b = self.pair()
        tail = self.a.client_devices_status()["tail"]
        job = self.a.client_devices_send(dict(me=a, to=b, tail=tail, body="Hello"))["job"]
        self.assertIn(job, self.a._store.read()["outbox"])
        self.assertEqual(self.a.client_cancel_outbox([job])["results"][0]["outcome"], "gone")
        self.assertIn(job, self.a._store.read()["outbox"])

    def test_message_and_forgery(self):
        a, b = self.pair()
        self.apply(self.a, "send", to=b, body="Plan")
        self.sync(self.a)
        path = remote.LETTERS + "/" + a + "-1.json"
        row = p.parse(Git(self.origin).blob("main", path))
        self.edit(remote.LETTERS + "/" + a + "-2.json", p.canonical(dict(row, seq=2, body="fake")))
        open_target = handoff.open_handoff
        with patch("swall.handoff.open_handoff", return_value={"outcome": "prefilled"}) as launch, \
                patch("swall.handoff.available_targets", return_value=["codex"]):
            with patch("swall.updates.check"):
                popup = Mock()
                self.assertEqual(scan.scan(self.config, self.b._store, launch=popup), [])
                popup.assert_not_called()
            self.assertTrue(self.b.client_devices_status()["notices"])
            item, = self.b.client_devices_messages(a)["messages"]
            self.assertTrue(item["handoff_ready"])
            args = dict(id=item["id"], target="codex")
            preview = self.b.client_devices_preview("handoff", args)
            self.assertTrue(preview["ok"], preview)
            self.assertEqual(preview["raw"], "Desk → Notebook\n\nPlan")
            self.assertEqual(preview["goal"], "brief")
            with patch.dict(args, target="file"):
                self.assertFalse(self.b.client_devices_confirm("handoff", args, preview["preview_hash"], True)["ok"])
            self.assertFalse(self.b.client_devices_confirm("handoff", args, "a"*64, True)["ok"])
            launch.assert_not_called()
            queued = self.apply(self.b, "handoff", **args)
            self.assertTrue(queued["launched"])
            launch.assert_called_once()
            note = launch.call_args.args[1].read_text("utf8")
            self.assertIn(f"{handoff.START}\n{preview['raw']}\n{handoff.END}", note)
            self.assertNotIn(a, note)
            self.assertNotIn(b, note)
            self.assertNotIn("fake", note)
            self.assertNotIn("main.py", note)
            opened = Mock()
            repo, path, target = launch.call_args.args
            # No folder chosen for device messages: no AI is opened anywhere (never in the data folder).
            self.assertIsNone(launch.call_args.kwargs["workspace"])
            result = open_target(repo, path, target, data=self.b._store.data, opener=opened, workspace=None,
                                 available=["codex"])
            self.assertEqual(result["code"], "no_workspace")
            opened.assert_not_called()
            # The AI has it: its read receipt is queued as "Mark as read" does it; it can go again.
            state = self.b._store.read()
            key = self.b._store.key("devices", item["id"])
            task, = state["outbox"].values()
            self.assertEqual((task["kind"], task["envelope"]["message"], queued["job"]),
                             ("device", item["id"], task["id"]))
            self.assertFalse({"undo_until", "next_attempt"} & (set(task) | set(queued)))
            self.assertTrue(queued["read"] and queued["queued"])
            self.assertEqual(state["handoffs"][key][-1]["outcome"], "prefilled")
            again, = self.b.client_devices_messages(a)["messages"]
            self.assertEqual((again["handoff_ready"], again["read"], again["receipt"], again["outbox_id"]),
                             (True, False, "pending", task["id"]))
            self.assertEqual([r["outcome"] for r in again["handoffs"]], ["prefilled"])
            # Again while it waits: no second receipt, and the file starts by saying that it went before.
            second = self.apply(self.b, "handoff", **args)
            self.assertEqual((second["read"], list(self.b._store.read()["outbox"])), (False, [task["id"]]))
            head, _, rest = launch.call_args.args[1].read_text("utf8").partition("\n\n")
            self.assertRegex(head, handoff._HANDED_BEFORE)
            self.assertEqual(rest, note)
            # Taken back, and only the folder opened: it stays unread.
            self.assertTrue(self.b.client_cancel_outbox([task["id"]])["ok"])
            launch.return_value = {"outcome": "folder"}
            self.assertFalse(self.apply(self.b, "handoff", **args)["read"])
            self.assertEqual(self.b._store.read()["outbox"], {})
            # The receipt cannot be queued: the AI was opened all the same, and the record is there.
            launch.return_value = {"outcome": "started"}
            with patch("swall.outbox._task", side_effect=OSError("fixture: refused")):
                third = self.apply(self.b, "handoff", **args)
            self.assertEqual((third["outcome"], third["read"], third["queued"]), ("started", False, False))
            self.assertEqual([r["outcome"] for r in self.b._store.read()["handoffs"][key]],
                             ["prefilled", "prefilled", "folder", "started"])
            # It goes out like any other: read on both devices.
            self.apply(self.b, "handoff", **args)
            self.sync(self.b)
            self.sync(self.a)
            for side, peer in ((self.a, b), (self.b, a)):
                self.assertTrue(side.client_devices_messages(peer)["messages"][0]["read"])
            # Read by now: it can go again, and nothing is queued.
            self.assertFalse(self.apply(self.b, "handoff", **args)["read"])
            self.assertEqual(self.b._store.read()["outbox"], {})

    def test_rename_requires_fresh_analysis_and_review_of_the_same_envelope(self):
        a, b = self.pair()
        body = "Plan\r\n" + handoff.END
        self.apply(self.a, "send", to=b, body=body)
        self.sync(self.a)
        store = self.b._store
        confirm_backend(self.config, store.data)
        analyzer = Mock(return_value=(VALID, None))
        devices.sync(self.config, store, analyzer=analyzer, budget=1)
        message, = self.b.client_devices_messages(a)["messages"]
        self.assertEqual(message["body"], body)
        args = dict(id=message["id"], target="file")
        old = self.b.client_devices_preview("handoff", args)
        before = store.read()["devices"]["messages"][message["id"]]
        self.assertEqual(old["raw"], analyzer.call_args.args[0])

        self.apply(self.a, "rename", id=b, name="书房电脑")
        self.sync(self.b)
        self.assertFalse(self.b.client_devices_preview("handoff", args)["ok"])
        devices.sync(self.config, store, analyzer=analyzer, budget=1)
        self.assertEqual(analyzer.call_count, 2)
        after = store.read()["devices"]["messages"][message["id"]]
        self.assertEqual(before["blob_id"], after["blob_id"])
        self.assertNotEqual(before["fingerprint"], after["fingerprint"])
        self.assertFalse(self.b.client_devices_confirm("handoff", args, old["preview_hash"], True)["ok"])

        preview = self.b.client_devices_preview("handoff", args)
        raw = preview["raw"]
        self.assertEqual(raw, analyzer.call_args.args[0])
        self.assertEqual(raw, old["raw"].replace("Notebook", "书房电脑"))
        self.assertIn("Desk → 书房电脑", raw)
        self.assertNotIn(handoff.END, raw)
        with patch("swall.handoff.open_handoff", return_value={"outcome": "folder"}) as launch:
            result = self.b.client_devices_confirm("handoff", args, preview["preview_hash"], True)
            self.assertTrue(result["ok"], result)
            note = launch.call_args.args[1].read_bytes().decode("utf-8")
        self.assertEqual(note.count(handoff.END), 1)
        self.assertIn(f"{handoff.START}\n{raw}\n{handoff.END}", note)

    def test_message_requires_review_and_unchanged_original(self):
        a, b = self.pair()
        self.apply(self.a, "send", to=b, body="Plan")
        self.sync(self.a)
        confirm_backend(self.config, self.b._store.data)
        self.sync(self.b)
        item, = self.b.client_devices_messages(a)["messages"]
        args = dict(id=item["id"], target="file")
        self.assertFalse(item["handoff_ready"])
        self.assertFalse(self.b.client_devices_preview("handoff", args)["ok"])
        with patch("swall.handoff.open_handoff") as launch:
            analyzer = Mock(return_value=(dict(VALID, risk_level="high"), None))
            devices.sync(self.config, self.b._store, analyzer=analyzer, budget=1)
            preview = self.b.client_devices_preview("handoff", args)
            self.assertEqual(preview["analysis"]["risk_level"], "high")
            self.edit(remote.LETTERS + "/" + a + "-1.json", b"{}")
            self.assertFalse(self.b.client_devices_confirm("handoff", args, preview["preview_hash"], True)["ok"])
            launch.assert_not_called()
        self.assertTrue(self.sync(self.b)["notices"])
        self.assertEqual(self.b.client_devices_messages(a)["messages"], [])

    def test_isolation(self):
        self.apply(self.a, "enable", name="Desk")
        self.assertEqual(self.a._store.read()["devices"]["repo"]["kind"], "devices")
        self.assertEqual(self.a.client_groups(), [])
        with self.assertRaisesRegex(ValueError, "远程会话"):
            groupadmin.add_group(self.b._store.data.parent / "config.json", self.b._store, KEY, dry_run=True)
        self.assertFalse(groupadmin._find(self.config, KEY))
        self.assertFalse(self.a.client_devices_start_preview("send", {})["ok"])
        self.assertEqual(self.a.admin_groups()["groups"], [])
        self.assertEqual(self.a.client_pending_invites(), [])
        for method, args in [(self.a.client_leave_group_preview, [KEY]), (self.a.client_invite_preview, [KEY, "Moss"]),
                             (self.a.announce_preview, [[KEY], "fixture"]), (self.a.client_upgrade_bridge_status, [KEY])]:
            self.assertFalse(method(*args)["ok"])

    def test_expiry(self):
        request = self.start()
        with patch("swall.device_repo.time.time", return_value=p.timestamp(p.now()) + 86405):
            self.assertEqual(self.sync(self.a)["requests"], [])
            self.assertEqual(self.sync(self.b)["status"], "expired")
            self.assertFalse(self.a.client_devices_preview("approve", request)["ok"])
            self.apply(self.a, "rename", id=self.a.client_devices_status()["me"], name="Updated")
            self.assertFalse(Git(self.origin).objects("main", remote.REQUESTS))
