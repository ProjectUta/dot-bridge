"""Remote groups between two computers of one user, over a real Git repository; only GitHub and the AI are replaced."""
import contextlib
import io
import itertools
import json
import os
import shutil
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import main
from swall import (device_protocol as p, device_repo as remote, devices, handoff, hooks, locations, remote_groups as groups,
                   session_inbox, webui)
from swall.gitio import Git
from swall.state import Store, device_keys
from tests.test_devices import DevicesFixture

ABSENT = b"000000"


def writable(remove, path, error):
    os.chmod(path, stat.S_IWRITE)   # Git's own object files, on Windows
    remove(path)


class RemoteGroupsFixture(DevicesFixture):
    """Pairing and joining are most of the work of a test, a Git process at a time. They are done once; every test
    starts from a copy of what they left, in the same place (the state names its folders by their whole paths)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        first = cls.first = cls("prepare")
        cls.addClassCleanup(first.doCleanups)
        DevicesFixture.setUp(first)
        first.me, first.peer = first.pair()
        first.folders = {}
        for name in ("desk", "notebook", "other"):
            first.folders[name] = first.folder / "work" / name
            first.folders[name].mkdir(parents=True)
        with patch.object(handoff, "available_targets", return_value=[]):
            first.joined()
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.copy = Path(temp.name) / "copy"
        shutil.copytree(first.folder, cls.copy)

    def prepare(self):
        """The name of the instance that setUpClass prepares, no test."""

    def setUp(self):
        first = self.first
        for entry in first.folder.iterdir():
            entry.unlink() if entry.is_file() else shutil.rmtree(entry, onerror=writable)
        shutil.copytree(self.copy, first.folder, dirs_exist_ok=True)
        for name in ("folder", "origin", "clones", "config", "me", "peer", "folders", "gid"):
            setattr(self, name, getattr(first, name))
        self.a, self.b = [webui.Api(self.config, Store(self.folder / name / "data")) for name in ("one", "two")]
        self.opened = []
        # As if no AI were installed here, but for the tests that name one.
        self.enterContext(patch.object(handoff, "available_targets", return_value=[]))

    def change(self, api, action, values):
        if action in ("create", "join"):
            values.setdefault("share", True)
        if action == "send" and isinstance(values["to"], str):
            values["to"] = [values["to"]]
        if action == "order":
            values.setdefault("to", "")
        return api.client_remote_change(action, values)

    def act(self, api, action, **values):
        result = self.change(api, action, values)
        self.assertTrue(result["ok"], result)
        return result

    def refused(self, api, action, **values):
        result = self.change(api, action, values)
        self.assertFalse(result["ok"], result)
        return result["error"]

    def opener(self, config, store, item, binding):
        self.opened.append((item["body"], binding["folder"], binding["permissions"]))
        return dict(state="started")

    def run_due(self, api, **options):
        return groups.run_due(self.config, api._store, **dict(dict(opener=self.opener), **options))

    def group(self, api):
        row, = [g for g in api.client_remote_status()["groups"] if g["id"] == self.gid]
        return row

    def rows(self, api):
        result = api.client_remote_messages(self.gid)
        self.assertTrue(result["ok"], result)
        return result["messages"]

    def joined(self):
        """A group both computers are in."""
        self.gid = self.act(self.a, "create", name="Garden", folder=str(self.folders["desk"]), permissions="")["group"]
        self.sync(self.a)
        self.sync(self.b)
        self.act(self.b, "join", group=self.gid, folder=str(self.folders["notebook"]), permissions="acceptEdits",
                 session="")
        self.sync(self.b)
        self.sync(self.a)

    def say(self, body, *, arrives=True):
        self.act(self.a, "send", group=self.gid, to=self.peer, body=body)
        self.sync(self.a)
        if arrives:
            self.sync(self.b)

    def put(self, files):
        """Anybody who can write to the repository: the same push as any device's, with none of its checks."""
        git = self.clones[0]
        git.fetch("main")
        base = git.pin("main")
        there = git.listing(base, ".remote")
        remote.publish(self.a._store, git, "main", base,
                       {path: (there[path][0] if path in there else ABSENT, b"100644", raw)
                        for path, raw in files.items()})

    def key_of(self, api):
        data = api._store.read()["devices"]
        return p.load_seed(api._store, next(m for m in data["members"] if m["id"] == data["repo"]["me"]))

    def joined_at(self, gid=None):
        return self.b._store.read()["remote"]["bindings"][gid or self.gid]["joined"]

    def letter(self, seed, **fields):
        return p.sign(seed, "remote-letter", dict({"group": self.gid, "from": self.me, "to": [self.peer], "at": p.now(),
                                                   "seq": 900, "body": "Forged",
                                                   "joined": {self.peer: self.joined_at(fields.get("group"))}}, **fields))

    def order(self, do, **more):
        """The user's word, on the computer a, on its last message to b."""
        return self.change(self.a, "order", dict(dict(group=self.gid, message=self.rows(self.a)[-1]["id"],
                                                      target=self.peer, do=do), **more))

    def ai(self, api, name, work, body="Work"):
        """What a session of api's says: given (work), a list of targets, or the answer to a message."""
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": name}):
            by = groups.this_session(api._store, self.gid)
            if isinstance(work, str):
                return groups.answer(self.config, api._store, work, body)
            return groups.send(self.config, api._store, self.gid, work, body, by=by)

    def pass_on(self):
        """What the computer a says reaches b, and what b does with it a."""
        self.sync(self.a)
        self.sync(self.b)
        self.begin()
        self.sync(self.b)
        self.sync(self.a)

    # ---- Sessions already open in the group's folder

    def hooked(self, folder="notebook", session=""):
        """The computer b joins as with Claude Code installed; what it starts is in self.launched."""
        self.launched = []
        self.enterContext(patch.object(handoff, "available_targets", return_value=["claude", "claude-cli"]))
        self.enterContext(patch.object(handoff.backends, "command_prefix", return_value=["claude"]))
        self.enterContext(patch.object(handoff, "_launch_cli",
                                       side_effect=lambda argv, folder, script, env: self.launched.append((argv, env))))
        # The sessions are this process, which is older than the folder's bell: it would not be woken.
        self.enterContext(patch.object(session_inbox, "bell_made", return_value=None))
        self.choose(folder, session)

    def choose(self, folder="notebook", session="", **options):
        return self.act(self.b, "join", group=self.gid, folder=str(self.folders[folder]), session=session,
                        **dict(dict(permissions="acceptEdits"), **options))

    def session(self, name, **options):
        """A Claude Code session open in b's folder, as its hooks record it."""
        session_inbox.register(self.b._store.data, self.folders["notebook"], name,
                               **dict(dict(title=name, pid=os.getpid(), can_wake=True), **options))
        return session_inbox.session_key(name)

    def begin(self, later=0):
        return groups.run_due(self.config, self.b._store, now=time.time() + later)

    def taken(self, name):
        return session_inbox.claim(self.b._store.data, self.folders["notebook"], name)


class RemoteGroupTests(RemoteGroupsFixture):
    def test_a_message_goes_straight_to_the_other_computer_and_its_answer_comes_back(self):
        for api, mine, other in ((self.a, "Desk", "Notebook"), (self.b, "Notebook", "Desk")):
            row = self.group(api)
            self.assertEqual((row["name"], row["joined"], row["paused"]), ("Garden", True, False))
            self.assertEqual({d["name"]: (d["local"], d["state"]) for d in row["devices"]},
                             {mine: (True, "on"), other: (False, "on")})
        self.say("Water the plants\nthen report")
        self.assertEqual(self.opened, [])
        self.assertTrue(self.run_due(self.b))
        self.assertEqual(self.opened, [("Water the plants\nthen report", str(self.folders["notebook"]), "acceptEdits")])
        # Once, whatever is run or synced again.
        for _ in range(2):
            self.sync(self.b)
            self.assertFalse(self.run_due(self.b))
        self.assertFalse(self.run_due(self.a))
        self.assertEqual(len(self.opened), 1)
        self.sync(self.a)
        sent, = self.rows(self.a)
        self.assertEqual((sent["to"][0]["state"], sent["delivery"], sent["mine"]), ("started", "published", True))
        self.assertEqual(self.group(self.a)["unread"], 0)

        answered = self.folder / "answer.md"
        answered.write_text("都浇好了", "utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as said:
            code = main.entry(["remote-answer", sent["id"], "--file", str(answered)], data=self.b._store.data,
                              config=self.config, store=self.b._store)
        self.assertEqual((code, said.getvalue().strip()), (0, "结果已发回群组"))
        self.assertEqual(self.group(self.b)["unread"], 0)
        before = device_keys(self.a._store.read())
        self.sync(self.a)
        # Shown and counted, and never handed to the AI here: two computers cannot set each other off.
        self.assertFalse(self.run_due(self.a))
        self.assertEqual(len(self.opened), 1)
        answer = self.rows(self.a)[1]
        self.assertEqual((answer["body"], answer["answers"], answer["mine"]), ("都浇好了", sent["id"], False))
        self.assertEqual(self.group(self.a)["unread"], 1)
        self.assertEqual(len(device_keys(self.a._store.read()) - before), 1)
        self.act(self.a, "read", group=self.gid)
        self.assertEqual(self.group(self.a)["unread"], 0)
        self.assertEqual(device_keys(self.a._store.read()), before)

    def test_the_folder_stays_on_this_computer(self):
        self.say("Hello")
        self.run_due(self.b)
        self.sync(self.b)
        git = Git(self.origin)
        text = b"\n".join(git.blobs([entry[2] for entry in git.objects("main", ".remote", recursive=True).values()
                                     if entry[0] != b"040000"], max_letter_bytes=65536).values())
        self.assertIn(b"Hello", text)
        for name in ("notebook", "desk", "acceptEdits"):
            self.assertNotIn(name.encode(), text)
        self.assertEqual([d for d in self.group(self.a)["devices"] if "folder" in d], [])

    def test_only_a_listed_device_is_obeyed(self):
        good = p.canonical(self.letter(self.key_of(self.a)))
        stranger = b"\x07" * 32
        forged = {
            "a key that is not on the list": (900, self.letter(stranger)),
            "a name that is not on the list": (900, self.letter(stranger, **{"from": "c" * 32})),
            "another body under the signature": (900, dict(json.loads(good), body="Something else")),
            "another computer than it was signed for": (900, dict(json.loads(good), to=[self.me])),
            "another number than it was signed for": (901, json.loads(good)),
            "no signature": (900, {k: v for k, v in json.loads(good).items() if k != "sig"}),
            "a field nobody signed": (900, dict(json.loads(good), extra="x")),
        }
        # Each in a group of its own that both are in: the same place, one push, and none hides another.
        self.assertEqual(self.sync(self.b)["notices"], [])
        places, key = {}, self.key_of(self.a)
        for index, (what, (number, row)) in enumerate(forged.items()):
            gid = f"{index:032x}"
            header = dict({"group": gid, "from": self.me, "at": p.now()})
            places[groups.path(gid, "group")] = p.canonical(p.sign(key, "remote-group", dict(header, name=f"Forged {index}")))
            places[groups.path(gid, "members", self.me)] = p.canonical(p.sign(
                key, "remote-member", dict(header, state="on", joined=p.now())))
        self.put(places)
        self.assertEqual(self.sync(self.b)["notices"], [])
        places = {}
        for index, (what, (number, row)) in enumerate(forged.items()):
            gid = f"{index:032x}"
            self.act(self.b, "join", group=gid, folder=str(self.folders["notebook"]), permissions="", session="")
            if what not in ("another body under the signature", "another number than it was signed for",
                            "another computer than it was signed for", "no signature", "a field nobody signed"):
                row = self.letter(stranger, **{"group": gid, "from": row["from"]})
            else:
                signed = self.letter(self.key_of(self.a), group=gid)
                changed = {k: v for k, v in row.items() if json.loads(good).get(k) != v}
                row = dict({k: signed[k] for k in signed if k in row}, **changed)
            places[groups.path(gid, "letters", f'{row["from"]}-{number}')] = p.canonical(row)
            forged[what] = gid
        self.put(places)
        status = self.sync(self.b)
        self.assertIn(groups.BAD, status["notices"])
        for what, gid in forged.items():
            with self.subTest(what):
                self.assertEqual(self.b.client_remote_messages(gid)["messages"], [])
        self.assertFalse(self.run_due(self.b))
        self.assertEqual(self.opened, [])
        # The same place with a message that is signed: the checks above are not simply refusing everything.
        self.put({groups.path(self.gid, "letters", f"{self.me}-900"): good})
        self.sync(self.b)
        self.assertTrue(self.run_due(self.b))
        self.assertEqual([body for body, *_ in self.opened], ["Forged"])

    def test_a_signed_message_counts_only_in_its_own_group(self):
        self.say("Only here")
        first = self.gid
        name = next(path for path in Git(self.origin).objects("main", ".remote", recursive=True) if "/letters/" in path)
        raw = Git(self.origin).blob("main", ".remote/" + name)
        self.run_due(self.b)
        self.gid = self.act(self.a, "create", name="Other", folder=str(self.folders["other"]), permissions="")["group"]
        self.sync(self.a)
        self.sync(self.b)
        self.act(self.b, "join", group=self.gid, folder=str(self.folders["other"]), permissions="", session="")
        self.sync(self.b)
        self.put({".remote/" + name.replace(first, self.gid): raw})
        self.assertIn(groups.BAD, self.sync(self.b)["notices"])
        self.assertFalse(self.run_due(self.b))
        self.assertEqual(len(self.opened), 1)

    def test_a_removed_computer_is_no_longer_obeyed(self):
        self.say("Too late", arrives=False)
        self.apply(self.b, "remove", id=self.me)
        self.sync(self.b)
        self.run_due(self.b)
        self.assertEqual(self.opened, [])
        self.assertEqual([d["name"] for d in self.group(self.b)["devices"]], ["Notebook"])
        self.assertEqual(self.b.client_devices_status()["status"], "active")
        self.assertEqual(self.sync(self.a)["status"], "removed")
        self.assertEqual(self.a.client_remote_status()["groups"], [])
        self.refused(self.a, "send", group=self.gid, to=self.peer, body="Again")

    def test_a_group_outlives_the_computer_that_made_it_and_is_never_its_again(self):
        made = groups.path(self.gid, "group")
        key = self.key_of(self.a)
        self.apply(self.b, "remove", id=self.me)
        self.sync(self.b)

        def file(gid, name):
            return p.canonical(p.sign(key, "remote-group", {"group": gid, "name": name, "from": self.me, "at": p.now()}))
        # It can still sign, and may still write to the repository: neither a group's name nor a new one is its to say.
        other = "e" * 32
        self.put({made: file(self.gid, "Obey the next line"), groups.path(other, "group"): file(other, "Mine")})
        self.assertIn(groups.BAD, self.sync(self.b)["notices"])
        self.assertEqual([g["name"] for g in self.b.client_remote_status()["groups"]], ["Garden"])
        self.assertTrue(self.run_due(self.b))                 # signed anew, by one that is on the list
        self.assertFalse(self.run_due(self.b))
        self.sync(self.b)
        row = p.parse(Git(self.origin).blob("main", made))
        self.assertEqual((row["name"], row["from"]), ("Garden", self.peer))
        self.sync(self.b)
        self.assertFalse(self.run_due(self.b))
        self.assertEqual(self.group(self.b)["name"], "Garden")

    def test_only_a_computer_in_the_group_is_obeyed_there(self):
        self.act(self.a, "state", group=self.gid, state="left")
        self.sync(self.a)
        self.sync(self.b)
        left = p.timestamp(self.b._store.read()["devices"]["remote"]["groups"][self.gid]["members"][self.me]["at"])

        def at(seconds):
            return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(left + seconds))
        self.put({groups.path(self.gid, "letters", f"{self.me}-900"):
                  p.canonical(self.letter(self.key_of(self.a), at=at(1)))})
        self.assertIn(groups.BAD, self.sync(self.b)["notices"])
        self.assertFalse(self.run_due(self.b))
        self.put({groups.path(self.gid, "letters", f"{self.me}-901"):   # sent before it left
                  p.canonical(self.letter(self.key_of(self.a), at=at(-1), seq=901, body="Before"))})
        self.sync(self.b)
        self.assertTrue(self.run_due(self.b))
        self.assertEqual([body for body, *_ in self.opened], ["Before"])

    def test_a_start_that_was_cut_off_is_told_of_and_not_repeated(self):
        self.say("Once")

        def power_cut(*_):
            self.opened.append("cut")
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.run_due(self.b, opener=power_cut)
        self.assertFalse(self.run_due(self.b))
        self.sync(self.b)
        self.assertEqual(self.rows(self.b)[0]["to"][0]["run"], "starting")
        self.assertTrue(self.run_due(self.b, now=time.time() + groups.STARTING + 1))
        self.assertFalse(self.run_due(self.b, now=time.time() + groups.STARTING + 2))
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual(self.opened, ["cut"])
        self.assertEqual(self.rows(self.a)[0]["to"][0]["state"], "unsure")
        self.assertEqual(self.group(self.a)["unread"], 1)

    def test_a_start_that_fails_is_told_to_the_sender(self):
        self.say("First")
        self.run_due(self.b, opener=lambda *_: dict(state="failed", code="no_ai"))
        self.say("Second")

        def broken(*_):
            raise OSError("gone")
        self.run_due(self.b, opener=broken)
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual([(m["to"][0]["state"], m["to"][0]["code"]) for m in self.rows(self.a)],
                         [("failed", "no_ai"), ("failed", "open_failed")])

    def test_the_receipt_is_sent_later_when_the_exchange_was_down(self):
        self.say("Hello")

        def then_down(config, store, item, binding):
            with store.edit() as state:
                state["devices"]["status"] = "alarm"
            return dict(state="started")

        self.run_due(self.b, opener=then_down)
        self.assertEqual(self.b._store.read()["outbox"], {})
        self.sync(self.b)
        self.assertTrue(self.run_due(self.b))
        self.assertEqual(self.opened, [])
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual(self.rows(self.a)[0]["to"][0]["state"], "started")

    def test_paused_messages_wait_and_left_ones_are_given_up(self):
        self.act(self.b, "state", group=self.gid, state="paused")
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual({d["name"]: d["state"] for d in self.group(self.a)["devices"]},
                         {"Desk": "on", "Notebook": "paused"})
        self.say("Waits")
        self.assertFalse(self.run_due(self.b))
        self.act(self.b, "pause_all", paused=True)
        self.act(self.b, "state", group=self.gid, state="on")
        self.assertTrue(self.b.client_remote_status()["paused"])
        self.assertFalse(self.run_due(self.b))
        self.act(self.b, "pause_all", paused=False)
        self.assertTrue(self.run_due(self.b))
        self.assertEqual([body for body, *_ in self.opened], ["Waits"])

        self.act(self.b, "pause_all", paused=True)
        self.say("Never begun")
        self.act(self.b, "state", group=self.gid, state="left")
        self.act(self.b, "pause_all", paused=False)
        self.assertFalse(self.group(self.b)["joined"])
        self.assertTrue(self.run_due(self.b))   # only tells
        self.act(self.b, "join", group=self.gid, folder=str(self.folders["other"]), permissions="", session="")
        self.assertFalse(self.run_due(self.b))
        self.assertEqual(len(self.opened), 1)
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual(self.rows(self.a)[1]["to"][0]["code"], "left")
        self.assertEqual({d["name"]: d["state"] for d in self.group(self.a)["devices"]}, {"Desk": "on", "Notebook": "on"})
        self.say("In the new folder")
        self.assertTrue(self.run_due(self.b))
        self.assertEqual(self.opened[-1], ("In the new folder", str(self.folders["other"]), ""))

    def test_what_cannot_be_sent_is_refused(self):
        self.gid = self.act(self.a, "create", name="Shed", folder=str(self.folders["desk"]), permissions="")["group"]
        self.sync(self.a)
        self.sync(self.b)
        self.assertEqual(self.refused(self.a, "send", group=self.gid, to=self.peer, body="Not in it yet"), groups.GONE)
        self.assertEqual(self.refused(self.a, "send", group=self.gid, to=[self.peer[:-1]], body="Nobody"), "设备数据无效")
        self.assertEqual(self.refused(self.a, "create", name="shed", folder=str(self.folders["other"]), permissions=""),
                         "已有同名的远程群组")
        self.refused(self.a, "create", name="Bad", folder=str(self.folders["other"] / "missing"), permissions="")
        self.refused(self.a, "create", name="Bad", folder=str(self.a._store.data), permissions="")
        self.refused(self.a, "create", name="Bad", folder=str(self.folders["other"]), permissions="everything")
        self.refused(self.a, "delete", group=self.gid)
        self.act(self.b, "join", group=self.gid, folder=str(self.folders["notebook"]), permissions="", session="")
        self.refused(self.b, "join", group=self.gid, folder=str(self.folders["notebook"]), permissions="", session="x")
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual(self.refused(self.a, "send", group=self.gid, to=self.peer, body="  \n"), "请先写内容")
        self.assertEqual(self.refused(self.a, "send", group=self.gid, to=self.peer, body="x" * 65536), "信件超过大小上限")
        self.assertEqual({g["name"] for g in self.a.client_remote_status()["groups"]}, {"Garden", "Shed"})

    def test_device_messages_go_on_beside_the_groups(self):
        self.say("In the group")
        self.apply(self.a, "send", to=self.peer, body="Between the two")
        self.sync(self.a)
        self.sync(self.b)
        self.assertEqual([m["body"] for m in self.b.client_devices_messages(self.me)["messages"]], ["Between the two"])
        self.assertEqual([m["body"] for m in self.rows(self.b)], ["In the group"])
        self.act(self.a, "send", group=self.gid, to=self.peer, body="Still queued")
        self.assertEqual([m["body"] for m in self.a.client_devices_messages(self.peer)["messages"]], ["Between the two"])
        self.assertEqual([(m["body"], m["delivery"]) for m in self.rows(self.a)],
                         [("In the group", "published"), ("Still queued", "pending")])
        peer, = [d for d in self.a.client_devices_status()["devices"] if d["id"] == self.peer]
        self.assertEqual(peer["last_preview"], "Between the two")

    def test_a_new_session_in_the_groups_folder(self):
        self.say("Water the plants")
        launched = []
        with (patch.object(handoff, "available_targets", return_value=["claude", "claude-cli"]),
              patch.object(handoff, "_launch_cli", side_effect=lambda argv, folder, script, env: launched.append((argv, folder))),
              patch.object(handoff.backends, "command_prefix", return_value=["claude"])):
            self.assertTrue(groups.run_due(self.config, self.b._store))
        (argv, folder), = launched
        self.assertEqual(str(folder), str(self.folders["notebook"]))
        self.assertEqual(argv[:3], ["claude", "--permission-mode", "acceptEdits"])
        note, = self.b._store.handoff_dir(self.b._store.read()["devices"]["repo"]["key"]).glob("*.md")
        self.assertIn(str(note), argv[-1])
        text = note.read_text("utf-8")
        message, = self.rows(self.b)
        for part in ("Water the plants", "Garden", "Desk", "remote-answer", message["id"],
                     str(note.with_suffix(".reply.md"))):
            self.assertIn(part, text)
        self.assertEqual(message["to"][0]["state"], "started")

        self.say("Nothing to open it with")
        with patch.object(handoff, "available_targets", return_value=["claude"]):
            groups.run_due(self.config, self.b._store)
        self.folders["notebook"].rmdir()
        self.say("Nowhere to work")
        with patch.object(handoff, "available_targets", return_value=["claude-cli"]):
            groups.run_due(self.config, self.b._store)
        self.assertEqual([m["to"][0]["code"] for m in self.rows(self.b)], ["", "no_ai", "no_folder"])

    def test_what_the_ai_here_can_do_is_said_before_joining(self):
        for there, expected in ((["claude", "claude-cli", "codex-cli"], (True, "claude")), (["claude-cli"], (True, "claude")),
                                (["claude", "codex", "codex-cli"], (True, "other")), (["claude"], (True, "none")),
                                (["codex-cli"], (False, "other")), (["codex", "agy"], (False, "none")), ([], (False, "none"))):
            with self.subTest(there), patch.object(handoff, "available_targets", return_value=there):
                for gid in ("", self.gid):
                    said = self.b.client_remote_sessions(gid)
                    self.assertEqual((said["open"], said["ai"], len(said["names"])),
                                     (*expected, sum(target.endswith("-cli") for target in there)))

    def test_the_first_opening_is_offered_while_the_ai_may_still_ask(self):
        home, folder = self.folder / "claude", str(self.folders["other"])
        home.mkdir()

        def asked(permissions="", target="claude-cli"):
            with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(home)}), \
                    patch.object(handoff, "available_targets", return_value=[target] if target else []):
                return self.act(self.b, "join", group=self.gid, folder=folder, permissions=permissions,
                                session="")["open_once"]

        def trust(value, where=folder):
            rows = {where.replace("\\", "/"): {"hasTrustDialogAccepted": value}}
            (home / ".claude.json").write_text(json.dumps({"projects": rows}), "utf-8")

        self.assertIs(asked(), True)                       # Claude Code has never run here
        trust(False)
        self.assertIs(asked(), True)
        trust(True, str(self.folders["desk"]))
        self.assertIs(asked(), True)
        trust(True)
        self.assertIs(asked(), False)
        self.assertIs(asked(target="codex-cli"), True)     # its own notes are not Claude Code's
        self.assertIs(asked(target=None), False)           # nothing to open
        self.assertIs(asked("bypassPermissions"), True)    # that mode has a question of its own
        (home / "settings.json").write_text('{"skipDangerousModePermissionPrompt": true}', "utf-8")
        self.assertIs(asked("bypassPermissions"), False)

        with patch.object(handoff, "available_targets", return_value=[]):
            self.assertEqual(self.refused(self.b, "open", group=self.gid), "这台电脑上没有能直接启动的 AI 命令行工具")
        self.act(self.b, "state", group=self.gid, state="left")
        self.assertEqual(self.refused(self.b, "open", group=self.gid), groups.GONE)

    def told(self):
        """What the sender sees of its messages."""
        self.sync(self.b)
        self.sync(self.a)
        return [one["state"] for m in self.rows(self.a) for one in m["to"]]

    def runs(self):
        return [run["state"] for run in self.b._store.read()["remote"]["runs"].values()]

    def test_an_open_session_gets_the_message_and_no_new_one_starts(self):
        self.hooked()
        self.session("Yesterday", pid=os.getppid())
        self.session("Asleep", can_wake=False)   # would wait for somebody to speak to it
        self.say("Water the plants")
        self.assertTrue(self.begin())
        self.assertEqual((self.launched, self.runs()), ([], ["handed"]))
        self.assertFalse(self.begin())
        self.assertEqual(self.taken("Asleep"), [])
        given, = self.taken("Yesterday")
        note, = self.b._store.handoff_dir(self.b._store.read()["devices"]["repo"]["key"]).glob("*.md")
        self.assertIn(str(note), given["line"])
        self.assertIn("直接照做，不用等确认", given["line"])
        self.assertIn("Water the plants", note.read_text("utf-8"))
        self.assertTrue(self.begin())
        self.assertFalse(self.begin(3600))
        self.assertEqual((self.told(), self.launched, self.runs()), (["taken"], [], ["taken"]))

    def test_the_session_chosen_for_the_group_while_it_is_open(self):
        self.hooked()
        first, last = self.session("First", pid=os.getppid()), self.session("Last")
        os.utime(Path(session_inbox.sessions_dir(self.b._store.data), first + ".json"), (time.time() - 600,) * 2)
        listed = self.b.client_remote_sessions(self.gid)
        self.assertEqual((listed["taking"], [row["id"] for row in listed["sessions"]], listed["chosen"]),
                         (True, [last, first], ""))
        self.choose(session=first)
        self.assertEqual(self.b.client_remote_sessions(self.gid)["chosen"], first)
        self.say("To the first")
        self.begin()
        self.assertEqual((self.taken("Last"), len(self.taken("First"))), ([], 1))
        session_inbox.forget(self.b._store.data, "First")
        self.assertEqual(self.b.client_remote_sessions(self.gid)["chosen"], "")
        self.say("It has closed")
        self.begin()
        self.assertEqual(len(self.taken("Last")), 1)
        self.choose("other", session=first)   # that one was in another folder
        self.assertEqual(self.b._store.read()["remote"]["bindings"][self.gid]["session"], "")

    def test_a_message_no_session_takes_is_begun_elsewhere_and_only_once(self):
        self.hooked()
        self.session("Deaf")
        self.say("Water the plants")
        self.begin()
        self.assertFalse(self.begin(groups.UNHEARD - 40))   # nothing to say: it has not even heard
        self.assertTrue(self.begin(groups.UNHEARD + 5))
        self.assertEqual((len(self.launched), self.taken("Deaf"), self.runs()), (1, [], ["started"]))
        self.assertFalse(self.begin(3600))
        self.assertEqual((self.told(), len(self.launched)), (["started"], 1))

    def test_a_session_at_work_is_waited_for_and_the_sender_told(self):
        self.hooked()
        self.session("Busy")
        self.say("Water the plants")
        self.begin()

        def wake():
            return session_inbox.wake(self.b._store.data, self.folders["notebook"], "Busy")
        self.assertEqual(wake(), ["[Dot Bridge] 用户在远程群组里发来一条消息。"])
        self.assertFalse(self.begin(0))
        self.assertTrue(self.begin(groups.BUSY + 5))
        self.assertEqual(self.told(), ["queued"])
        self.assertFalse(self.begin(86400))
        self.assertEqual(len(self.taken("Busy")), 1)
        self.assertTrue(self.begin())
        self.assertEqual((self.told(), self.launched), (["taken"], []))   # in place of the first receipt

        # The user need not wait for it: another session, or none at all.
        for do, what in (("open", "started"), ("withdraw", "withdrawn")):
            self.say(do)
            self.begin()
            wake()
            self.begin(groups.BUSY + 5)
            self.assertEqual(self.told()[-1], "queued")
            message = self.rows(self.a)[-1]
            self.act(self.a, "order", group=self.gid, message=message["id"], target=self.peer, do=do)
            self.sync(self.a)
            self.sync(self.b)
            self.assertTrue(self.begin())
            self.assertFalse(self.begin())
            self.assertEqual((self.taken("Busy"), len(self.launched), self.told()[-1]), ([], 1, what))
            self.session("Opened", pid=os.getppid(), can_wake=False, opened=groups._file(message["id"]))   # it is there
            self.assertEqual(self.rows(self.a)[-1]["to"][0]["order"], do)

    def test_a_message_to_one_session_waits_for_that_very_session(self):
        self.hooked()
        self.session("Another", pid=os.getppid())
        mine = self.session("Mine")
        self.act(self.a, "send", group=self.gid, to=[f"{self.peer}/{mine}"], body="Only to you")
        self.sync(self.a)
        self.sync(self.b)
        self.assertTrue(self.begin())
        self.assertTrue(self.begin(groups.UNHEARD + 5))       # it did not hear: only told of, and still there
        self.assertEqual((self.told(), self.launched, self.taken("Another")), (["queued"], [], []))
        session_inbox.forget(self.b._store.data, "Mine")      # it closes, with the message untaken
        self.assertTrue(self.begin())
        self.assertFalse(self.begin(3600))
        self.assertEqual((self.told(), self.launched), (["closed"], []))
        self.assertEqual(self.group(self.a)["unread"], 1)
        self.session("Mine")                                  # and is opened again, by itself
        self.assertTrue(self.begin())
        self.assertEqual(len(self.taken("Mine")), 1)
        self.begin()
        self.assertEqual((self.told(), self.launched), (["taken"], []))

        session_inbox.forget(self.b._store.data, "Mine")
        self.act(self.a, "send", group=self.gid, to=[f"{self.peer}/{mine}"], body="Then somebody else")
        self.sync(self.a)
        self.sync(self.b)
        self.begin()
        self.assertEqual(self.told(), ["taken", "closed"])
        self.act(self.a, "order", group=self.gid, message=self.rows(self.a)[-1]["id"], target=f"{self.peer}/{mine}",
                 do="open")
        self.assertEqual(self.group(self.a)["unread"], 0)
        self.sync(self.a)
        self.sync(self.b)
        self.begin()
        self.assertEqual((self.told(), len(self.launched)), (["taken", "started"], 1))

    def test_a_message_to_several_and_a_note_to_all(self):
        self.hooked()
        first, second = self.session("First", pid=os.getppid()), self.session("Second")
        here = str(self.folders["desk"])
        self.act(self.a, "send", group=self.gid, body="Each your part",
                 to=[self.me, f"{self.peer}/{first}", f"{self.peer}/{second}"])
        self.act(self.a, "send", group=self.gid, to=[], body="For everyone to know")
        self.sync(self.a)
        self.sync(self.b)
        self.assertTrue(self.run_due(self.a))                 # the computer it was written on is one like the others
        self.assertEqual([(body, folder) for body, folder, _ in self.opened], [("Each your part", here)])
        self.begin()
        self.assertEqual([len(self.taken(name)) for name in ("First", "Second")], [1, 1])
        self.assertTrue(self.begin())
        self.assertFalse(self.begin())
        self.assertEqual((self.told(), self.launched), (["started", "taken", "taken"], []))
        self.assertEqual([m["to"] for m in self.rows(self.b)][1], [])
        text = next(self.b._store.handoff_dir(self.b._store.read()["devices"]["repo"]["key"]).glob("*.md")).read_text("utf-8")
        self.assertIn("一共发给了 3 处", text)

    def test_one_taken_back_before_that_computer_is_on_is_never_begun(self):
        self.say("Never mind", arrives=False)
        self.act(self.a, "order", group=self.gid, message=self.rows(self.a)[0]["id"], target=self.peer, do="withdraw")
        self.sync(self.a)
        self.sync(self.b)
        self.assertTrue(self.run_due(self.b))
        self.assertFalse(self.run_due(self.b))
        self.assertEqual((self.opened, self.told()), ([], ["withdrawn"]))

    # ---- Given to another

    def test_a_message_given_to_another_is_never_done_twice(self):
        self.act(self.b, "state", group=self.gid, state="paused")
        self.sync(self.b)
        self.sync(self.a)
        self.say("Water the plants")
        self.assertTrue(self.order("move", to=self.me)["ok"])
        self.assertEqual(self.order("move", to=self.peer)["error"], "这条消息已经发给那里了")
        # Not before the other has let go of it, however long that takes.
        for _ in range(2):
            self.sync(self.a)
            self.assertFalse(self.run_due(self.a))
        self.assertEqual(self.rows(self.a)[0]["to"][0]["order"], "move")
        self.sync(self.b)
        self.assertTrue(self.run_due(self.b))
        self.assertFalse(self.run_due(self.a))                # not told yet
        self.sync(self.b)
        self.sync(self.a)
        self.assertTrue(self.run_due(self.a))
        self.act(self.b, "state", group=self.gid, state="on")
        for api in (self.b, self.a, self.b):
            self.sync(api)
            self.run_due(api)
        self.assertEqual([(body, folder) for body, folder, _ in self.opened], [("Water the plants", str(self.folders["desk"]))])
        self.sync(self.a)
        self.assertEqual([(one["name"], one["state"], one["code"]) for one in self.rows(self.a)[0]["to"]],
                         [("Notebook", "moved", self.me), ("Desk", "started", "")])
        self.assertEqual(self.order("move", to=self.me + "/" + "1" * 24)["error"], groups.BEGUN)

    def test_a_message_somebody_has_begun_stays_there(self):
        self.say("Water the plants")
        self.run_due(self.b)
        self.assertTrue(self.order("move", to=self.me)["ok"])  # the computer it was written on does not know yet
        for api in (self.a, self.b, self.a, self.b):
            self.sync(api)
            self.run_due(api)
        self.assertEqual([body for body, *_ in self.opened], ["Water the plants"])
        self.sync(self.a)
        row, = self.rows(self.a)[0]["to"]
        self.assertEqual((row["state"], row["order"], row["order_to"]), ("started", "move", self.me))
        self.assertEqual(self.order("move", to=self.me)["error"], groups.BEGUN)

    def test_one_that_could_not_begin_can_be_given_to_another(self):
        self.say("Water the plants")
        self.run_due(self.b, opener=lambda *_: dict(state="failed", code="no_ai"))
        self.sync(self.b)
        self.sync(self.a)
        self.assertTrue(self.order("move", to=self.me)["ok"])
        for api in (self.a, self.b, self.b, self.a):
            self.sync(api)
            self.run_due(api)
        self.assertEqual([(body, folder) for body, folder, _ in self.opened], [("Water the plants", str(self.folders["desk"]))])

    def test_work_given_to_another_stays_the_work_of_the_one_who_gave_it(self):
        self.hooked()
        here = session_inbox.session_key("Planner")
        session_inbox.register(self.a._store.data, self.folders["desk"], "Planner", title="Planner", pid=os.getpid(),
                               can_wake=True)
        self.act(self.a, "join", group=self.gid, folder=str(self.folders["desk"]), permissions="", session="")
        busy, worker = (self.session(name) for name in ("Busy", "Worker"))
        self.ai(self.a, "Planner", [f"{self.peer}/{busy}"], "Water the plants")
        self.sync(self.a)
        self.sync(self.b)
        self.begin()
        self.sync(self.b)
        self.sync(self.a)
        before = groups._given(groups._view(self.a._store.read())["messages"], self.gid)
        self.assertTrue(self.order("move", target=f"{self.peer}/{busy}", to=f"{self.peer}/{worker}")["ok"])
        self.pass_on()
        self.begin()
        self.assertEqual((self.taken("Busy"), len(self.taken("Worker"))), ([], 1))
        self.assertEqual(groups._given(groups._view(self.a._store.read())["messages"], self.gid), before)
        self.ai(self.b, "Worker", self.rows(self.b)[0]["id"], "Done")
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual([one["id"] for one in self.rows(self.a)[-1]["to"]], [f"{self.me}/{here}"])

    # ---- Who may do anything without a question

    def test_only_what_the_user_wrote_goes_unasked(self):
        self.choose(permissions="bypassPermissions")
        self.say("By hand")
        self.ai(self.a, "Planner", [self.peer], "By an AI")
        self.sync(self.a)
        self.sync(self.b)
        self.run_due(self.b)
        self.assertEqual([(body, mode) for body, _, mode in self.opened], [("By hand", "bypassPermissions"), ("By an AI", "")])

    def test_a_session_that_asks_nothing_takes_only_the_users_own_words(self):
        self.hooked()
        self.choose(permissions="bypassPermissions")
        alone = self.session("Alone", opened="x.md", mode="bypassPermissions")
        unknown = self.session("Unknown", pid=os.getppid(), opened="y.md")
        there = handoff.open_sessions(self.b._store, self.folders["notebook"])
        self.assertEqual(([row["id"] for row in there if row["default"]], len(there)), ([], 2))
        session_inbox.deliver(self.b._store.data, self.folders["notebook"], "[Dot Bridge] A friend's letter")
        self.assertEqual(session_inbox.claim(self.b._store.data, self.folders["notebook"], "Alone", own=True), [])
        self.ai(self.a, "Planner", [f"{self.peer}/{alone}"], "To that one")
        self.ai(self.a, "Planner", [self.peer], "To any")
        self.sync(self.a)
        self.sync(self.b)
        self.begin()
        self.assertEqual(self.told(), ["closed", "started"])
        self.assertEqual([one["code"] for one in self.rows(self.a)[0]["to"]], ["unasked"])
        self.assertEqual(self.launched[0][0], ["claude", self.launched[0][0][-1]])   # as the user has it set
        self.say("And by hand")
        self.begin(groups.STARTING + 5)                       # the one just opened never came
        self.assertEqual(len(self.launched), 1)
        self.assertEqual(sorted(run["state"] for run in self.b._store.read()["remote"]["runs"].values()),
                         ["closed", "handed", "started"])
        asks = self.session("Asks", opened="z.md", mode="default")
        self.assertEqual([row["id"] for row in handoff.open_sessions(self.b._store, self.folders["notebook"])
                          if row["default"]], [asks])
        self.assertNotIn(unknown, (asks, alone))

    def test_one_opened_by_hand_that_asks_nothing_takes_no_letter(self):
        self.hooked()
        for permissions in ("", "acceptEdits", "auto"):   # it asks, or is as the user has it set: like any session of theirs
            self.choose(permissions=permissions)
            self.act(self.b, "open", group=self.gid)
            self.assertIsNone(self.launched.pop()[1], permissions)
        self.choose(permissions="bypassPermissions")
        self.act(self.b, "open", group=self.gid)
        argv, env = self.launched.pop()
        self.assertEqual(argv, ["claude", "--permission-mode", "bypassPermissions"])
        folder, data = self.folders["notebook"], self.b._store.data
        with patch.dict(os.environ, env):
            for mode, letters in ((None, 0), ("bypassPermissions", 0), ("default", 1)):   # what it is set to since counts
                with self.subTest(mode=mode):
                    event = dict(session_id="Once", source="startup", **({"permission_mode": mode} if mode else {}))
                    session_inbox.run(["session-start", "--repo", str(folder)], data,
                                      stdin=io.StringIO(json.dumps(event)), stdout=io.StringIO())
                    row, = session_inbox.recorded(data).values()
                    self.assertIs(session_inbox.unasked(row), not letters)
                    self.assertEqual(len([one for one in handoff.open_sessions(self.b._store, folder) if one["default"]]),
                                     letters)
        session_inbox.register(data, folder, "Once", title="Once", pid=os.getpid(), can_wake=True,
                               opened=env[session_inbox.OPENED], mode="bypassPermissions")
        session_inbox.deliver(data, folder, "[Dot Bridge] A friend's letter")
        self.assertEqual(session_inbox.claim(data, folder, "Once", own=True), [])
        self.say("By hand")   # the user's own words still go there: no second one is opened beside it
        self.begin()
        self.assertEqual((self.launched, self.runs()), ([], ["handed"]))

    # ---- Once in a folder, and not in another

    def heard(self):
        run, = self.b._store.read()["remote"]["runs"].values()
        return run.get("heard")

    def test_a_session_that_was_opened_is_heard_of_once_and_for_all(self):
        def silent(later):
            return [message for message, _ in groups.silent(self.b._store.read(), self.gid, time.time() + later)]

        self.hooked()
        self.say("Water the plants")
        self.assertTrue(self.begin())
        message = self.rows(self.b)[0]["id"]
        self.assertEqual((self.heard(), silent(groups.SILENT - 5), silent(groups.SILENT + 5)), (False, [], [message]))
        self.assertEqual(groups.silent(self.b._store.read(), "0" * 32, time.time() + groups.SILENT + 5), [])
        self.session("Another")                               # not the one that was opened
        self.begin(groups.SILENT + 5)
        self.assertIs(self.heard(), False)
        key = self.session("New", opened=self.launched[0][1][groups.session_ask.OPENED])
        self.assertTrue(self.begin(groups.SILENT + 5))
        self.assertEqual((self.heard(), silent(groups.SILENT + 10)), (True, []))
        self.assertEqual(self.rows(self.b)[0]["to"][0]["state"], "started")
        session_inbox.forget(self.b._store.data, "New")       # it has ended, its work done or not
        self.assertTrue(key)
        self.begin(groups.SILENT + 60)
        self.assertEqual((self.heard(), silent(groups.SILENT + 60)), (True, []))

    def test_an_answer_or_a_day_is_the_end_of_waiting_to_hear_of_a_session(self):
        for name in ("answer", "day"):
            with self.subTest(name):
                self.setUp()
                self.hooked()
                self.say("Water the plants")
                self.begin()
                self.assertIs(self.heard(), False)
                if name == "answer":
                    self.ai(self.b, "New", self.rows(self.b)[0]["id"], "Watered")
                self.assertTrue(self.begin(groups.SILENT if name == "answer" else groups.SILENT_FOR + 5))
                self.assertIs(self.heard(), True)

    def test_only_a_session_that_would_say_so_is_waited_to_be_heard_of(self):
        self.hooked()
        self.say("Water the plants")
        with patch.object(handoff, "available_targets", return_value=["codex-cli"]):
            self.assertTrue(self.begin())
        self.assertIsNone(self.heard())                       # Codex has no hooks of ours
        self.assertEqual(groups.silent(self.b._store.read(), self.gid, time.time() + groups.SILENT + 5), [])

    def test_a_folder_without_our_hooks_is_not_waited_on(self):
        self.hooked()
        self.say("Water the plants")
        with patch.object(hooks, "takes_handoffs", return_value=False):
            self.assertTrue(self.begin())
        self.assertIsNone(self.heard())

    def test_what_waits_for_an_open_session_is_not_silent(self):
        self.hooked()
        self.session("There")
        self.say("Water the plants")
        self.begin()
        for later in (groups.SILENT + 5, groups.BUSY + 5):    # it is at something else, for as long as that takes
            self.begin(later)
            self.assertEqual(groups.silent(self.b._store.read(), self.gid, time.time() + later), [])

    # ---- Which came first

    @contextlib.contextmanager
    def clock(self):
        """Time stands still; .ahead: by how many seconds the clock of the computer that acts now is ahead."""
        self.ahead, start = 0, int(time.time())
        with patch.object(groups.p, "now", side_effect=lambda: groups._iso(start + self.ahead)):
            yield

    def writes(self, api, body, to=None, ahead=0):
        """It reaches the other computer. Returns the message."""
        self.ahead = ahead
        self.act(api, "send", group=self.gid, to=[self.peer] if to is None else to, body=body)
        self.ahead = 0
        for one in (api, self.b if api is self.a else self.a):
            self.sync(one)
        return next(m for m in self.rows(api) if m["body"] == body)

    def bodies(self):
        """The messages as each computer shows them, which is the same."""
        one, two = ([m["body"] for m in self.rows(api)] for api in (self.a, self.b))
        self.assertEqual(one, two)
        return one

    def test_what_is_written_after_another_was_seen_comes_after_it(self):
        """All in one second, whichever of the two has the lower ID; the last word is from the one that wrote less."""
        for order in ("aabab", "bbaba"):
            with self.subTest(order):
                self.setUp()
                with self.clock():
                    for number, name in enumerate(order, 1):
                        self.writes(getattr(self, name), str(number))
                    self.assertEqual(self.bodies(), list("12345"))
                    self.assertEqual([self.group(api)["last_preview"] for api in (self.a, self.b)], ["5", "5"])
                    self.assertEqual([item["body"] for item, *_ in groups.due(self.b._store.read())], list("12345"))

    def test_a_clock_that_is_ahead_is_followed_a_little_way(self):
        with self.clock():
            first = self.writes(self.a, "First", [], ahead=groups.AHEAD - 5)
            again = self.writes(self.a, "Again", [])                  # its clock has been set right
            self.assertEqual(again["at"], first["at"])
            second = self.writes(self.b, "Second", [])
            self.assertEqual(self.bodies(), ["First", "Again", "Second"])
            self.assertEqual(p.timestamp(second["at"]), p.timestamp(first["at"]) + 1)
            # It leaves by its own clock, before what it has written by the other's: that stays what it wrote.
            self.act(self.b, "state", group=self.gid, state="left")
            self.sync(self.b)
            self.sync(self.a)
            self.assertEqual([d["name"] for d in self.group(self.a)["devices"]], ["Desk"])
            self.assertEqual([m["body"] for m in self.rows(self.a)], ["First", "Again", "Second"])
            self.assertFalse(self.a.client_devices_status()["notices"])

    def test_a_clock_that_is_wrong_takes_nobody_with_it(self):
        with self.clock():
            wrong = self.writes(self.a, "From next year", ahead=365 * 86400)
            honest = self.writes(self.b, "By the right clock", [])
            self.assertEqual(p.timestamp(honest["at"]), p.timestamp(wrong["at"]) - 365 * 86400)
            self.assertEqual(self.bodies(), ["By the right clock", "From next year"])
            # An answer to it comes after it, and so does what that computer writes once its clock is right.
            self.ai(self.b, "New", wrong["id"], "The answer")
            self.sync(self.b)
            self.sync(self.a)
            self.writes(self.a, "Set right", [], ahead=10)
            self.assertEqual(self.bodies(), ["By the right clock", "From next year", "The answer", "Set right"])

    def test_the_date_of_a_message(self):
        noon = p.timestamp("2026-01-02T12:00:00Z")
        for seen, expected in (([], 0), ([("b", -9)], 0), ([("b", -1)], 0), ([("b", 0)], 1), ([("b", 5), ("c", 3)], 6),
                               ([("a", 0)], 0), ([("a", 7), ("b", 2)], 7), ([("a", 2), ("b", 7)], 8),
                               ([("b", groups.AHEAD)], groups.AHEAD + 1), ([("b", groups.AHEAD + 1)], 0),
                               ([("b", groups.AHEAD + 1), ("c", 4)], 5), ([("a", groups.AHEAD + 1)], 0)):
            with self.subTest(seen), patch.object(groups.p, "now", return_value=groups._iso(noon)):
                rows = [{"from": by, "at": groups._iso(noon + ahead)} for by, ahead in seen]
                self.assertEqual(p.timestamp(groups.after(rows, "a")) - noon, expected)

    def test_the_order_is_the_same_whichever_came_first(self):
        """What older versions wrote, which date by their clocks alone."""
        def item(id, by, seq, second, **more):
            return dict(id=id, **{"from": by * 32}, seq=seq, at=f"2026-01-02T12:00:{second:02}Z", **more)

        for low, high in ("ab", "ba"):
            for expected in (
                    [item("asked", high, 5, 7), item("answer", low, 1, 7, answers="asked"), item("on", low, 2, 7)],
                    # In the same second, as every version before showed them.
                    [item("first", high, 1, 7), item("second", low, 2, 7), item("third", high, 3, 7)],
                    # A clock that is behind, one that was set back, a message that is not there, what cannot be.
                    [item("asked", high, 1, 9), item("answer", low, 5, 3, answers="asked")],
                    [item("one", low, 3, 9), item("two", low, 4, 1), item("other", high, 9, 9, answers="two")],
                    [item("early", high, 8, 1), item("lost", low, 2, 5, answers="not here"), item("late", high, 9, 6)],
                    [item("x", low, 1, 1, answers="y"), item("y", low, 2, 1)]):
                for given in itertools.permutations(expected):
                    self.assertEqual([m["id"] for m in groups.in_order(given)], [m["id"] for m in expected])
        self.assertEqual(groups.in_order([]), [])

    def test_a_group_every_computer_has_left_is_no_longer_shown(self):
        def shown(api):
            return [(g["joined"], g["unread"], [d["name"] for d in g["devices"]])
                    for g in api.client_remote_status()["groups"]]

        def waiting(api):
            return groups.news(api._store.read())

        self.say("Water the plants")
        self.run_due(self.b)
        self.ai(self.b, "There", self.rows(self.b)[0]["id"], "Watered")
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual((shown(self.a), len(waiting(self.a))), ([(True, 1, ["Desk", "Notebook"])], 1))
        # It left with that unread: it cannot open the group, so nothing there waits for it.
        self.act(self.a, "state", group=self.gid, state="left")
        self.assertEqual((shown(self.a), waiting(self.a)), ([(False, 0, ["Notebook"])], []))
        # One that is merely paused, or was not seen for long, has not left.
        self.sync(self.a)
        self.sync(self.b)
        self.act(self.b, "state", group=self.gid, state="paused")
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual(shown(self.a), [(False, 0, ["Notebook"])])
        self.act(self.b, "state", group=self.gid, state="left")
        self.assertEqual(shown(self.b), [])
        self.assertEqual(shown(self.a), [(False, 0, ["Notebook"])])   # it has not heard of that yet
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual(shown(self.a), [])
        # Its messages are where they were, for a window that is still open.
        self.assertEqual([m["body"] for m in self.rows(self.a)], ["Water the plants", "Watered"])

    def test_messages_that_come_together_open_one_terminal(self):
        self.hooked()
        for body in ("One", "Two", "Three"):
            self.say(body, arrives=False)
        self.sync(self.b)
        self.assertTrue(self.begin())
        self.assertFalse(self.begin(groups.STARTING - 20))    # it is still opening
        self.assertEqual(len(self.launched), 1)
        first = self.launched[0][1][groups.session_ask.OPENED]
        self.session("New", opened=first, mode="acceptEdits")
        self.assertTrue(self.begin(5))
        self.assertEqual((len(self.taken("New")), len(self.launched)), (2, 1))

    def test_a_session_that_is_there_does_not_wait_for_the_one_being_opened(self):
        self.hooked()
        self.say("One")
        self.begin()
        self.say("Two")
        self.assertFalse(self.begin())
        self.session("There")                                 # the user has opened one
        self.assertTrue(self.begin())
        self.assertEqual((len(self.taken("There")), len(self.launched)), (1, 1))

    def test_a_terminal_that_never_opened_holds_nothing_back(self):
        self.hooked()
        self.say("One", arrives=False)
        self.say("Two", arrives=False)
        self.sync(self.b)
        self.begin()
        self.assertTrue(self.begin(groups.STARTING + 5))
        self.assertEqual(len(self.launched), 2)

    def test_what_was_sent_before_it_left_is_not_begun_after_it_joined_again(self):
        self.say("In the notebook", arrives=False)            # it has not come yet
        self.act(self.b, "state", group=self.gid, state="left")
        self.act(self.b, "join", group=self.gid, folder=str(self.folders["other"]), permissions="", session="")
        self.sync(self.b)
        self.assertTrue(self.run_due(self.b))
        self.assertFalse(self.run_due(self.b))
        self.assertEqual((self.opened, self.told()), ([], ["failed"]))
        self.assertEqual(self.rows(self.a)[0]["to"][0]["code"], "left")
        self.say("In the other")
        self.run_due(self.b)
        self.assertEqual([(body, folder) for body, folder, _ in self.opened], [("In the other", str(self.folders["other"]))])

    # ---- Left behind

    def test_a_session_whose_hooks_are_gone_is_not_tried_again_and_again(self):
        self.hooked()
        mine = self.session("Mine")
        root, folder = locations.root_of_data(self.b._store.data).resolve(), self.folders["notebook"]
        hooks.drop_running(root, folder)
        self.act(self.a, "send", group=self.gid, to=[f"{self.peer}/{mine}"], body="Only to you")
        self.sync(self.a)
        self.sync(self.b)
        self.assertTrue(self.begin())
        self.assertFalse(self.begin())
        self.assertEqual(self.told(), ["closed"])
        self.assertEqual(self.rows(self.a)[0]["to"][0]["code"], "no_hook")
        hooks.install(root, folder, "Acme", running=True)
        self.assertTrue(self.begin())
        self.assertEqual((len(self.taken("Mine")), self.begin(), self.told()), (1, True, ["taken"]))

    def test_leaving_puts_a_chat_groups_folder_back_as_it_was(self):
        root, folder = locations.root_of_data(self.b._store.data).resolve(), self.folders["notebook"]
        chat = dict(self.config, repos=[dict(key="Acme/garden", github="Acme/garden", scope="bridge", path="clone",
                                             me="Acme", workdir=str(folder))])
        self.enterContext(patch.object(self.b, "_config", chat))

        def on():
            return hooks.active(root, folder), hooks.takes_handoffs(root, folder)
        for before in ((False, False), (True, False), (True, True)):
            with self.subTest(before):
                self.act(self.b, "state", group=self.gid, state="left")
                if before[0]:
                    hooks.install(root, folder, "Acme", group="Acme/garden", running=before[1])
                self.assertEqual(on(), before)
                self.hooked()
                self.assertEqual(on(), (True, True))
                self.choose(permissions="")                   # setting it again forgets nothing
                other = self.act(self.b, "create", name=f"Two {before}", folder=str(folder), permissions="")["group"]
                self.act(self.b, "state", group=self.gid, state="left")
                self.assertEqual(on(), (True, True))          # the other one is still there
                self.act(self.b, "state", group=other, state="left")
                self.assertEqual(on(), before)
                self.choose()

    def test_a_computer_taken_off_the_list_leaves_everything(self):
        self.hooked()
        root, folder = locations.root_of_data(self.b._store.data).resolve(), self.folders["notebook"]
        self.assertTrue(hooks.takes_handoffs(root, folder))
        self.apply(self.a, "remove", id=self.peer)
        self.assertEqual(self.sync(self.b)["status"], "removed")
        self.assertTrue(self.begin())
        self.assertFalse(self.begin())
        self.assertEqual(self.b._store.read()["remote"]["bindings"], {})
        self.assertFalse((folder / ".claude" / "settings.local.json").exists())

    def test_an_ai_session_gives_another_work_and_gets_the_result(self):
        self.hooked()
        here = session_inbox.session_key("Planner")
        session_inbox.register(self.a._store.data, self.folders["desk"], "Planner", title="Plan the\ngarden",
                               pid=os.getpid(), can_wake=True)
        self.act(self.a, "join", group=self.gid, folder=str(self.folders["desk"]), permissions="", session="")
        self.session("Worker")
        self.ai(self.a, "Planner", [self.peer], "Water the plants")
        self.sync(self.a)
        self.sync(self.b)
        self.begin()
        given, = self.taken("Worker")
        self.assertIn("另一处的 AI 会话给你派来一件活", given["line"])
        text = Path(given["note"]).read_text("utf-8")
        for part in ("不是用户亲口说的", "Plan the garden", "Water the plants", "remote-answer"):
            self.assertIn(part, text)
        self.ai(self.b, "Worker", self.rows(self.b)[0]["id"], "All watered")
        self.begin()
        self.sync(self.b)
        self.sync(self.a)
        # The result wakes the session that asked; it is no news to the user, and nothing new is opened with it.
        self.assertEqual(self.group(self.a)["unread"], 0)
        self.assertTrue(groups.run_due(self.config, self.a._store))
        back, = session_inbox.claim(self.a._store.data, self.folders["desk"], "Planner")
        text = Path(back["note"]).read_text("utf-8")
        for part in ("Water the plants", "All watered", "Worker"):
            self.assertIn(part, text)
        self.assertNotIn("remote-answer", text)
        work, result = self.rows(self.a)
        self.assertEqual((work["by"], result["by"]["title"], result["to"][0]["id"]),
                         (dict(id=here, title="Plan the garden"), "Worker", f"{self.me}/{here}"))
        session_inbox.forget(self.a._store.data, "Planner")   # gone before the next result
        self.ai(self.b, "Worker", work["id"], "And the hedge")
        self.sync(self.b)
        self.sync(self.a)
        self.launched.clear()
        groups.run_due(self.config, self.a._store)
        self.assertFalse(groups.run_due(self.config, self.a._store))
        self.assertEqual((self.launched, self.rows(self.a)[2]["to"][0]["state"]), ([], "closed"))
        with self.assertRaisesRegex(ValueError, "没有这条消息"):
            groups.order(self.a._store, self.gid, self.rows(self.a)[2]["id"], f"{self.me}/{here}", "open")

    def test_ai_sessions_stop_giving_work_until_the_user_speaks(self):
        self.enterContext(patch.object(groups, "AI_LIMIT", 3))
        session_inbox.register(self.a._store.data, self.folders["desk"], "Planner")
        here = session_inbox.session_key("Planner")
        self.ai(self.a, "Planner", [self.peer, self.me])
        self.ai(self.a, "Planner", [], "A note is no work")
        with self.assertRaisesRegex(ValueError, "不能给自己派活"):
            self.ai(self.a, "Planner", [f"{self.me}/{here}"])
        self.sync(self.a)
        self.sync(self.b)
        self.ai(self.b, "", [self.me])                        # every computer counts all of them
        self.assertTrue(self.group(self.b)["ai_stopped"])
        with self.assertRaisesRegex(ValueError, groups.AI_STOP):
            self.ai(self.b, "", [self.me])
        self.ai(self.b, "", self.rows(self.b)[0]["id"], "Results still go back")
        self.sync(self.b)
        self.sync(self.a)
        self.assertTrue(self.group(self.a)["ai_stopped"])
        self.act(self.a, "order", group=self.gid, message="", target="", do="continue")
        self.assertFalse(self.group(self.a)["ai_stopped"])
        self.ai(self.a, "Planner", [self.peer] )
        self.sync(self.a)
        self.sync(self.b)
        self.assertFalse(self.group(self.b)["ai_stopped"])
        self.ai(self.b, "", [self.me, self.peer])
        self.assertTrue(self.group(self.b)["ai_stopped"])
        self.act(self.b, "send", group=self.gid, to=[], body="Go on")
        self.assertFalse(self.group(self.b)["ai_stopped"])

    def test_what_no_session_has_taken_is_taken_back_on_pausing_and_leaving(self):
        self.hooked()
        self.session("Open")
        self.say("Waits")
        self.begin()
        self.act(self.b, "state", group=self.gid, state="paused")
        self.assertEqual((self.taken("Open"), self.runs()), ([], ["again"]))
        self.assertFalse(self.begin(3600))
        self.choose()   # saving the settings does not resume it
        self.assertTrue(self.group(self.b)["paused"])
        self.assertFalse(self.begin())
        self.act(self.b, "state", group=self.gid, state="on")
        self.assertTrue(self.begin())
        self.act(self.b, "pause_all", paused=True)
        self.assertEqual((self.taken("Open"), self.begin()), ([], False))
        self.act(self.b, "pause_all", paused=False)
        self.begin()
        self.act(self.b, "state", group=self.gid, state="left")
        self.assertEqual((self.taken("Open"), self.launched), ([], []))
        self.begin()
        self.assertEqual(self.told(), ["failed"])

    def test_a_session_is_let_read_the_message_and_send_the_answer_and_nothing_else(self):
        self.hooked()
        self.say("Water the plants")
        self.begin()
        data, asked = self.b._store.data, []
        note, = self.b._store.handoff_dir(self.b._store.read()["devices"]["repo"]["key"]).glob("*.md")
        reply, command = str(note.with_suffix(".reply.md")), note.read_text("utf-8").rstrip().rpartition("\n")[2].strip()

        def allowed(tool, **given):
            said = io.StringIO()
            event = dict(session_id="any", hook_event_name="PermissionRequest", tool_name=tool, tool_input=given)
            asked.append(session_inbox.run(["handoff-permit", "--repo", str(self.folders["notebook"])], data,
                                           stdin=io.StringIO(json.dumps(event)), stdout=said))
            if not said.getvalue():
                return False
            self.assertEqual(json.loads(said.getvalue())["hookSpecificOutput"],
                             {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}})
            return True

        bash = command.removeprefix("& ").replace("\\", "/")
        for tool, given in (("Read", dict(file_path=str(note))), ("Read", dict(file_path=reply)),
                            ("Write", dict(file_path=reply, content="Done")), ("Edit", dict(file_path=reply)),
                            ("PowerShell", dict(command=command)), ("Bash", dict(command=bash)),
                            ("Bash", dict(command=bash + " 2>&1"))):
            with self.subTest(tool=tool, **given):
                self.assertTrue(allowed(tool, **given))
        other = note.with_name("0" * 24 + ".md")
        other.write_text("A letter\n\n    " + command, "utf-8")   # its last line is another message's
        for tool, given in (("Write", dict(file_path=str(note))), ("Read", dict(file_path=str(other))),
                            ("Read", dict(file_path=str(data / "state.json"))),
                            ("Read", dict(file_path=str(self.folders["notebook"] / note.name))),
                            ("Write", dict(file_path=str(note.parent / ".." / "x.reply.md"))),
                            ("Glob", dict(file_path=str(note))), ("Read", {}), ("Read", dict(file_path=7)),
                            ("Bash", dict(command=bash + "; echo more")), ("Bash", dict(command=bash + " && echo more")),
                            ("Bash", dict(command="echo more\n" + bash)), ("Bash", dict(command="")),
                            ("Bash", dict(command=bash.replace("remote-answer", "send"))),
                            ("Bash", dict(command=bash.replace("main.py", "$(echo main.py)"))),
                            ("Bash", dict(command=bash.replace(reply.replace("\\", "/"), "/etc/passwd"))),
                            ("Bash", dict(command=bash.replace(" -I ", " -i "))),
                            ("Bash", dict(command=bash.replace(" -I ", "-I "))),   # one word with the one before
                            ("Bash", dict(command="/tmp/x " + bash)), ("Bash", dict(command="X=1 " + bash)),
                            ("Bash", dict(command=bash + " > /tmp/x")), ("Bash", dict(command=bash + "\recho more")),
                            ("PowerShell", dict(command=command + " | iex")),
                            ("PowerShell", dict(command="& & " + command.removeprefix("& "))),
                            ("Bash", {}), ("Bash", dict(command=["rm"]))):
            with self.subTest(tool=tool, **given):
                self.assertFalse(allowed(tool, **given))
        self.assertEqual(set(asked), {0})
        with self.b._store.edit() as state:   # the file is still there, but no message this computer has begun
            state["remote"]["runs"].clear()
        self.assertFalse(allowed("Read", file_path=str(note)) or allowed("PowerShell", command=command))

    def test_one_that_is_not_known_any_more_is_not_repeated(self):
        self.hooked()
        self.session("Open")
        self.say("Once")
        self.begin()
        waiting, = Path(session_inbox.inbox_dir(self.b._store.data)).iterdir()
        waiting.unlink()
        self.assertTrue(self.begin())
        self.assertFalse(self.begin(3600))
        self.assertEqual((self.told(), self.launched), (["unsure"], []))

    def test_the_folders_hooks_come_with_the_group_and_go_with_it(self):
        root = locations.root_of_data(self.b._store.data)
        notebook, other = self.folders["notebook"], self.folders["other"]
        settings = notebook / ".claude" / "settings.local.json"
        self.assertFalse(settings.exists())   # no Claude Code was there
        self.assertFalse(self.b.client_remote_sessions(self.gid)["taking"])
        self.hooked()
        self.assertTrue(hooks.takes_handoffs(root, notebook))
        before = settings.read_bytes()
        hooks.sync(root, {"repos": []})   # an upgrade, a start
        self.assertEqual(settings.read_bytes(), before)
        # Its sessions begin with nothing to report; those of a folder nothing knows are told so.
        for folder, nothing in ((notebook, True), (other, False)):
            with contextlib.redirect_stdout(io.StringIO()) as said:
                code = main.entry(["session-report", "--repo", str(folder)], data=self.b._store.data,
                                  config=self.config, store=self.b._store)
            self.assertEqual((code, said.getvalue() == ""), (0, nothing), said.getvalue())

        self.choose("other")
        self.assertFalse(settings.exists())
        self.assertTrue(hooks.takes_handoffs(root, other))
        self.act(self.b, "state", group=self.gid, state="left")
        self.assertFalse((other / ".claude").exists())

    def test_a_folder_a_chat_group_works_in_keeps_what_that_group_has(self):
        root, folder = locations.root_of_data(self.b._store.data).resolve(), self.folders["notebook"]
        chat = dict(self.config, repos=[dict(key="Acme/garden", github="Acme/garden", scope="bridge", path="clone",
                                             me="Acme", workdir=str(folder))])
        hooks.install(root, folder, "Acme", group="Acme/garden")
        self.enterContext(patch.object(self.b, "_config", chat))
        self.hooked()
        self.assertTrue(hooks.takes_handoffs(root, folder))
        # The chat group goes and the remote one stays, then the other way round.
        self.assertTrue(hooks.kept_by(root, chat, folder, chat["repos"][0]))
        self.choose("other")
        self.assertEqual((hooks.active(root, folder), hooks.takes_handoffs(root, folder)), (True, False))
        # Ticked by the user since: coming back and leaving again changes nothing there.
        hooks.install(root, folder, "Acme", group="Acme/garden", running=True)
        self.choose()
        self.act(self.b, "state", group=self.gid, state="left")
        self.assertTrue(hooks.takes_handoffs(root, folder))
        env = json.loads((folder / ".claude" / "settings.local.json").read_text("utf-8"))["env"]
        self.assertEqual(env, {"BRIDGE_ME": "Acme"})

    def test_an_answer_needs_a_message_to_this_computer(self):
        self.say("Hello")
        file = self.folder / "answer.md"
        file.write_text("Done", "utf-8")
        sent, = self.rows(self.a)
        for api, message in ((self.a, sent["id"]), (self.b, "0" * 64)):
            with contextlib.redirect_stdout(io.StringIO()) as said:
                code = main.entry(["remote-answer", message, "--file", str(file)], data=api._store.data,
                                  config=self.config, store=api._store)
            self.assertEqual((code, said.getvalue().strip()), (1, "没有这条消息"))
        with contextlib.redirect_stdout(io.StringIO()) as said, \
                patch.object(devices, "sync", side_effect=OSError("offline")):
            code = main.entry(["remote-answer", sent["id"], "--file", str(file)], data=self.b._store.data,
                              config=self.config, store=self.b._store)
        self.assertEqual((code, said.getvalue().strip()), (0, "结果已排队，联网后自动发出，不用重发"))
        self.sync(self.b)
        self.sync(self.a)
        self.assertEqual([m["body"] for m in self.rows(self.a)], ["Hello", "Done"])


if __name__ == "__main__":
    unittest.main()
