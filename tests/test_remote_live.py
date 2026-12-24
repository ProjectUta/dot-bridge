"""What goes on in the sessions of a remote group, and what they ask, between two computers of one user: real stores,
transcripts, signatures and hooks; only the way over GitHub (live_wire.Wire) is a dictionary."""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import main
from swall import (device_protocol as p, i18n, live_wire, remote_brief, remote_groups as groups, remote_live, send, session_ask,
                   session_brief, session_inbox)
from tests.test_remote_groups import RemoteGroupsFixture


class Post:
    """What the computers have pushed: live_wire.Wire without GitHub."""

    def __init__(self):
        self.files, self.refs, self.pushes, self.down = {}, {}, 0, False

    def wire(self, key):
        return _Wire(self, key)


class _Wire:
    def __init__(self, post, key):
        self.post, self.key = post, key

    def heads(self):
        if self.post.down:
            raise send.DeliveryOffline(live_wire.OFFLINE)
        return dict(self.post.refs)

    def push(self, device, data, before, at):
        if self.post.down:
            raise send.DeliveryOffline(live_wire.OFFLINE)
        if self.post.refs.get(device, live_wire.NONE) != before:
            raise live_wire.Moved()
        commit, _ = live_wire.packed(data, at)
        self.post.files[commit], self.post.refs[device] = data, commit
        self.post.pushes += 1
        return commit

    def read(self, commit):
        return self.post.files.get(commit)


def said(kind, text, **more):
    message = dict(role=kind, content=text if kind == "user" else [dict(type="text", text=text)])
    if kind == "assistant":
        message["stop_reason"] = more.pop("stop", "end_turn")
    else:
        more.setdefault("origin", dict(kind="human"))
    return dict(dict(type=kind, message=message, isSidechain=False, timestamp="2026-12-24T14:00:00.123Z"), **more)


def used(id, name, **given):
    return dict(type="assistant", isSidechain=False, timestamp="2026-12-24T14:00:01.000Z", message=dict(
        role="assistant", stop_reason="tool_use", content=[dict(type="tool_use", id=id, name=name, input=given)]))


def result(id, text):
    return dict(type="user", isSidechain=False, timestamp="2026-12-24T14:00:02.000Z", message=dict(
        role="user", content=[dict(type="tool_result", tool_use_id=id, content=text)]))


class RemoteLiveTests(RemoteGroupsFixture):
    def setUp(self):
        super().setUp()
        # No settings of whoever runs this: what they want to be asked would count (session_ask._guarded).
        self.home = self.folder / "home"
        settings = patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.home), "ProgramFiles": str(self.home)})
        settings.start()
        self.addCleanup(settings.stop)
        self.post, self.now = Post(), time.time()
        key = self.a._store.read()["devices"]["repo"]["key"]
        self.lives = {api: remote_live.Live(self.config, api._store, self.post.wire(key)) for api in (self.a, self.b)}
        self.hooked()
        self.transcript = self.folder / "Work.jsonl"
        self.transcript.write_text("", "utf-8")
        self.key = self.session("Work", transcript=str(self.transcript))

    def wrote(self, *rows):
        with open(self.transcript, "a", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")

    def pass_time(self, seconds=60):
        """Each computer's turn, b's first, that long after the last."""
        self.now += seconds
        return [self.lives[api].turn(now=self.now) for api in (self.b, self.a)]

    def seen(self, api=None):
        return remote_live.view((api or self.a)._store, self.gid, self.now)

    # ---- What is said

    def test_what_is_said_in_a_session_shows_on_the_other_computer(self):
        token = "ghp_" + "a1B2" * 9
        self.wrote(said("user", "Water the plants"), used("t1", "Bash", command="cat secret.txt"),
                   result("t1", "the contents of a file"), dict(said("user", "meta"), isMeta=True),
                   said("user", "<task-notification>x</task-notification>", origin=dict(kind="task-notification")),
                   said("user", "<command-name>/clear</command-name>"),
                   dict(said("assistant", "A helper's words"), isSidechain=True))
        self.pass_time()
        row, = self.seen()["sessions"]
        self.assertEqual((row["name"], row["title"], row["state"], row["local"], row["target"]),
                         ("Notebook", "Work", "busy", False, f"{self.peer}/{self.key}"))
        self.assertEqual(row["said"], [["user", "2026-12-24T14:00:00Z", "Water the plants"]])
        self.wrote(said("assistant", "Done. The key is " + token))
        self.pass_time()
        row, = self.seen()["sessions"]
        self.assertEqual((row["state"], [text for *_, text in row["said"]]),
                         ("idle", ["Water the plants", "Done. The key is […]"]))
        self.assertEqual(self.seen(self.b)["sessions"][0]["said"], row["said"])   # its own window says the same
        everything = b"".join(self.post.files.values())
        for text in (token, "contents of a file", "secret.txt", "A helper", str(self.folders["notebook"]), "Work.jsonl"):
            self.assertNotIn(text.encode(), everything)
        # Nothing new: nothing more is pushed, but for the word that it is still there.
        before = self.post.pushes
        self.pass_time(10)
        self.assertEqual(self.post.pushes, before)
        self.pass_time(remote_live.AGAIN)
        self.assertEqual(self.post.pushes, before + 1)
        # A computer that says nothing any more is away, and its session is not shown as if it were at work.
        self.now += remote_live.AWAY + 1
        self.assertEqual(self.seen()["sessions"][0]["state"], "away")

    def test_where_the_folder_is_stays_here(self):
        here, data = str(self.folders["notebook"]), str(self.b._store.data)
        for lang in ("zh", "en", "ja"):
            self.wrote(said("user", i18n.t("handoff_prompt", lang, path=os.path.join(data, "handoff", "x.md"))))
        self.wrote(said("assistant", f"I read {data.upper()}\\handoff\\x.md and changed {here}\\src\\a.py, "
                                     + here.replace("\\", "/") + "/b.py and " + json.dumps(here)))
        self.pass_time()
        row, = self.seen()["sessions"]
        self.assertEqual([[who, text] for who, _, text in row["said"]],
                         [["ai", r'I read …\handoff\x.md and changed …\src\a.py, …/b.py and "…"']])
        everything = b"".join(self.post.files.values()).lower()
        self.assertNotIn(json.dumps(here)[1:-1].lower().encode(), everything)

    def test_what_is_said_stays_here_when_the_user_wants_that(self):
        self.choose(share=False)
        self.wrote(said("user", "Between us"))
        self.pass_time()
        row, = self.seen()["sessions"]
        self.assertEqual((row["title"], row["said"]), ("Work", []))
        # Nor does the name of a session nobody named say it: Claude Code makes one of what was said.
        self.wrote(dict(type="ai-title", aiTitle="A secret plan", sessionId="Work"))
        self.key = self.session("Work", title=None, transcript=str(self.transcript))
        self.pass_time()
        self.assertEqual(self.seen()["sessions"][0]["title"], "Work")   # the start of its ID
        self.choose(share=True)
        self.pass_time()
        self.assertEqual(self.seen()["sessions"][0]["title"], "A secret plan")
        self.act(self.b, "state", group=self.gid, state="left")
        self.sync(self.b)
        self.sync(self.a)
        self.pass_time()
        self.assertEqual(self.seen()["sessions"], [])

    def test_a_long_session_is_cut_to_the_last_of_it(self):
        self.wrote(*[said("user" if n % 2 else "assistant", f"{n} " + "x" * 3000) for n in range(50)])
        self.wrote(said("user", "y" * 9000))
        self.pass_time()
        rows = self.seen()["sessions"][0]["said"]
        self.assertLess(sum(len(text) for *_, text in rows), remote_live.SAID_BYTES)
        self.assertEqual((rows[-1][2], rows[-2][2][:3]), ("y" * remote_live.TEXT + "…", "49 "))

    def test_an_exchange_that_was_down_goes_on(self):
        self.post.down = True
        self.wrote(said("user", "While it was down"))
        wait, _ = self.pass_time()[0]
        self.assertGreater(wait, 0)
        self.assertEqual(self.seen()["sessions"], [])
        self.post.down = False
        self.pass_time(1)                                    # not at once
        self.assertEqual(self.post.pushes, 0)
        self.pass_time(120)
        self.assertEqual(len(self.seen()["sessions"]), 1)
        # Another start of the same installation goes on from what is there; so does one whose push was lost.
        key = self.a._store.read()["devices"]["repo"]["key"]
        self.lives[self.b] = remote_live.Live(self.config, self.b._store, self.post.wire(key))
        self.wrote(said("user", "Again"))
        self.pass_time()
        self.assertEqual(self.seen()["sessions"][0]["said"][-1][2], "Again")
        self.lives[self.b].known = live_wire.NONE
        self.wrote(said("user", "And again"))
        self.pass_time()
        self.pass_time(120)
        self.assertEqual(self.seen()["sessions"][0]["said"][-1][2], "And again")
        self.lives[self.b].close()
        self.lives[self.a].turn(now=self.now + 120)
        self.assertEqual(self.seen()["sessions"], [])

    def test_only_what_a_listed_computer_signed_counts(self):
        self.wrote(said("user", "Real"))
        self.pass_time()
        real = p.parse(self.post.files[self.post.refs[self.peer]])
        number = real["n"]
        body = {k: v for k, v in real.items() if k != "sig"}
        mine, stranger = self.key_of(self.b), b"\x07" * 32
        body["groups"][self.gid][0]["title"] = "Forged"
        forged = {
            "another key": p.sign(stranger, "remote-live", dict(body, n=number + 1)),
            "changed under the signature": dict(real, n=number + 1),
            "signed for something else": p.sign(mine, "letter", dict(body, n=number + 1)),
            "said before": p.sign(mine, "remote-live", dict(body, n=number)),
            "another computer's": p.sign(self.key_of(self.a), "remote-live", dict(body, **{"from": self.me, "n": number + 1})),
            "not the form": p.sign(mine, "remote-live", dict(body, n=number + 1, more=1)),
        }
        for what, row in forged.items():
            with self.subTest(what):
                commit, _ = live_wire.packed(p.canonical(row), self.now)
                self.post.files[commit], self.post.refs[self.peer] = p.canonical(row), commit
                self.now += 60
                self.lives[self.a].turn(now=self.now)
                self.assertEqual(self.seen()["sessions"][0]["title"], "Work")
        good = p.canonical(p.sign(mine, "remote-live", dict(body, n=number + 1)))   # the checks do not refuse everything
        commit, _ = live_wire.packed(good, self.now)
        self.post.files[commit], self.post.refs[self.peer] = good, commit
        self.now += 60
        self.lives[self.a].turn(now=self.now)
        self.assertEqual(self.seen()["sessions"][0]["title"], "Forged")

    # ---- What is asked

    def ask(self, tool, **given):
        """Claude Code asks: its hook runs, in a thread. Returns the thread; what it printed is in .said then."""
        event = dict(session_id="Work", hook_event_name="PermissionRequest", tool_name=tool, tool_input=given,
                     prompt_id="p1", transcript_path=str(self.transcript))
        out = io.StringIO()

        def hook():
            session_inbox.run(["handoff-permit", "--repo", str(self.folders["notebook"])], self.b._store.data,
                              stdin=io.StringIO(json.dumps(event)), stdout=out)
            thread.said = json.loads(out.getvalue())["hookSpecificOutput"]["decision"] if out.getvalue() else None
        thread = Thread(target=hook, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        limit = time.time() + 20
        while thread.is_alive() and not session_ask.waiting(self.b._store.data) and time.time() < limit:
            time.sleep(0.02)
        return thread

    def answered(self, thread):
        thread.join(20)
        self.assertFalse(thread.is_alive())
        self.assertEqual(os.listdir(session_ask.asks_dir(self.b._store.data)), [])
        return thread.said

    def reply(self, api, do, text="", answers=None, **changed):
        asked, = self.seen(api)["asks"]
        return dict(dict(device=asked["device"], ask=asked["id"], of=asked["of"], do=do, text=text,
                         answers=answers or {}), **changed)

    def test_a_question_is_answered_from_the_other_computer(self):
        self.pass_time()
        thread = self.ask("Bash", command="make install", description="Install it")
        self.lives[self.b].turn(now=time.time())              # whoever sits there may be answering it
        self.assertEqual(self.lives[self.b].pushed["asks"], [])
        self.pass_time()
        asked, = self.seen()["asks"]
        self.assertEqual((asked["tool"], asked["text"], asked["cut"], asked["name"], asked["title"], asked["answered"]),
                         ("Bash", "make install", 0, "Notebook", "Work", None))
        self.assertEqual((self.seen()["sessions"][0]["state"], self.group(self.a)["asks"], self.group(self.a)["unread"]),
                         ("asking", 1, 0))
        self.assertEqual(groups.news(self.a._store.read()), [asked["id"]])   # the tray says so, once
        self.act(self.a, "read", group=self.gid)
        self.assertEqual(groups.news(self.a._store.read()), [])
        self.assertTrue(thread.is_alive())
        self.act(self.a, "reply", **self.reply(self.a, "allow"))
        self.assertEqual(self.seen()["asks"][0]["answered"], "allow")
        self.lives[self.a].turn(now=self.now + 1)             # an answer does not wait for its turn
        self.pass_time()
        self.assertEqual(self.answered(thread), {"behavior": "allow"})
        self.pass_time()
        self.pass_time()
        self.assertEqual((self.seen()["asks"], self.group(self.a)["asks"], self.lives[self.a].pushed["replies"]), ([], 0, []))

    def test_refusing_choosing_and_a_plan(self):
        self.pass_time()
        question = dict(question="Dinner?", header="Food", multiSelect=False,
                        options=[dict(label="Rice", description="With fish"), dict(label="Noodles", description="")])
        for tool, given, values, expected in (
                ("Write", dict(file_path="a.txt", content="Hello"), dict(do="deny", text="Call it b.txt"),
                 {"behavior": "deny", "message": "用户在自己的另一台电脑上拒绝了这一步，并说：Call it b.txt"}),
                ("AskUserQuestion", dict(questions=[question]), dict(do="allow", answers={"Dinner?": "Rice"}),
                 {"behavior": "allow", "updatedInput": dict(questions=[question], answers={"Dinner?": "Rice"})}),
                ("ExitPlanMode", dict(plan="1. Cook", planFilePath="x"), dict(do="allow"),
                 {"behavior": "allow", "updatedInput": dict(plan="1. Cook", planFilePath="x")})):
            with self.subTest(tool):
                thread = self.ask(tool, **given)
                self.pass_time()
                asked, = self.seen()["asks"]
                if tool == "AskUserQuestion":
                    self.assertEqual([o["label"] for o in asked["questions"][0]["options"]], ["Rice", "Noodles"])
                    # Without a choice for each question it is no answer.
                    self.assertFalse(remote_live._obey(self.b._store, self.b._store.read(), {
                        "ask": asked["id"], "of": asked["of"], "to": self.peer, "do": "allow", "text": "", "answers": {}}))
                else:
                    self.assertIn({"Write": "a.txt\ncontent: Hello", "ExitPlanMode": "1. Cook"}[tool], asked["text"])
                self.act(self.a, "reply", **self.reply(self.a, **values))
                self.pass_time()
                self.pass_time()
                self.assertEqual(self.answered(thread), expected)
                self.pass_time()

    def test_an_answer_at_the_computer_itself_comes_first(self):
        self.pass_time()
        self.wrote(used("t0", "Bash", command="make install"), result("t0", "An earlier one"))
        self.wrote(used("t1", "Bash", command="make install"))
        thread = self.ask("Bash", command="make install")
        self.pass_time()
        reply = self.reply(self.a, "allow")
        time.sleep(1)
        self.assertTrue(thread.is_alive())
        self.wrote(dict(type="call-started", toolUseId="t1", name="Bash"))
        self.assertIsNone(self.answered(thread))
        self.pass_time()
        self.assertEqual(self.seen()["asks"], [])
        self.assertEqual(self.refused(self.a, "reply", **reply), "这个问题已经有回答了")
        # The user may also answer in the window of that computer.
        self.wrote(used("t2", "Bash", command="make clean"))
        thread = self.ask("Bash", command="make clean")
        self.act(self.b, "reply", **self.reply(self.b, "allow"))
        self.assertEqual(self.answered(thread), {"behavior": "allow"})
        # The session is gone.
        thread = self.ask("Bash", command="make all")
        session_inbox.forget(self.b._store.data, "Work")
        self.assertEqual(session_ask.waiting(self.b._store.data), [])
        self.assertIsNone(self.answered(thread))

    def test_an_answer_counts_only_for_what_was_shown(self):
        self.pass_time()
        thread = self.ask("Bash", command="make install")
        self.pass_time()
        good = self.reply(self.a, "allow")
        for changed in (dict(of="0" * 64), dict(ask="0" * 32), dict(do="maybe"), dict(device="x"), dict(answers=[1])):
            with self.subTest(changed):
                self.refused(self.a, "reply", **dict(good, **changed))
        obey = lambda **changed: remote_live._obey(self.b._store, self.b._store.read(), dict(
            {k: good[k] for k in ("ask", "of", "do", "text", "answers")}, to=self.peer, **changed))
        self.assertFalse(obey(of="0" * 64))
        self.assertTrue(thread.is_alive())
        self.assertTrue(obey())
        self.assertFalse(obey())
        self.assertEqual(self.answered(thread), {"behavior": "allow"})

    def test_nothing_waits_where_nobody_could_answer(self):
        with patch.object(session_ask.time, "time", return_value=time.time() + 3600):   # Dot Bridge is not running
            self.assertIsNone(session_ask.wait(self.b._store.data, self.folders["notebook"], dict(
                session_id="Work", tool_name="Bash", tool_input=dict(command="ls"))))
        self.pass_time()
        thread = self.ask("Bash", command="ls")
        self.assertTrue(thread.is_alive())
        self.act(self.b, "reply", **self.reply(self.b, "deny"))
        self.assertEqual(self.answered(thread)["behavior"], "deny")
        self.act(self.a, "state", group=self.gid, state="left")   # nobody else is in the group
        self.sync(self.a)
        self.sync(self.b)
        self.pass_time()
        self.assertIsNone(self.answered(self.ask("Bash", command="ls")))

    def test_a_message_may_be_allowed_everything_for_the_turn_it_starts(self):
        self.choose(permissions="bypassPermissions")
        self.say("Do it")
        self.begin()

        def prompt(id, text):
            out = io.StringIO()
            event = dict(session_id="Work", hook_event_name="UserPromptSubmit", prompt=text, prompt_id=id)
            session_inbox.run(["handoff-inbox", "--repo", str(self.folders["notebook"])], self.b._store.data,
                              stdin=io.StringIO(json.dumps(event)), stdout=out)
            return out.getvalue()

        def allowed(id, tool="Bash", **given):
            return session_ask.passes(self.b._store.data, dict(session_id="Work", prompt_id=id, tool_name=tool,
                                                               tool_input=given), str(self.folders["notebook"]))
        self.assertIn("直接照做", prompt("p1", "<task-notification>woken</task-notification>"))
        for command in ("make install", "git log --format=%H", "npm run format", "echo charm", "ls model"):
            self.assertTrue(allowed("p1", command=command), command)
        self.assertTrue(allowed("p1", "Write", file_path="a", content="rm it"))
        for command in ("rm -rf build", "cd x && rm a", "Remove-Item x", "find . -delete", "sudo /bin/rm a", "del a"):
            self.assertFalse(allowed("p1", command=command), command)
        self.assertFalse(allowed("p1", "AskUserQuestion", questions=[]) or allowed("p1", "ExitPlanMode", plan="x"))
        self.assertFalse(allowed("p2", command="make install"))
        # One the user typed, with the message in it: they are there to be asked.
        self.say("Another")
        self.begin()
        self.assertIn("直接照做", prompt("p3", "And mine"))
        self.assertFalse(allowed("p3", command="make install"))
        # As usual when the group is set so.
        self.choose(permissions="")
        self.say("A third")
        self.begin()
        prompt("p4", "<task-notification>woken</task-notification>")
        self.assertFalse(allowed("p4", command="make install"))

    def set_up(self, path, **settings):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings), "utf-8")

    def test_what_the_user_wants_to_be_asked_is_never_answered_for_them(self):
        self.choose(permissions="bypassPermissions")
        self.say("Do it")
        self.begin()
        self.hook("handoff-inbox", prompt="<task-notification>woken</task-notification>", prompt_id="p1")
        folder = self.folders["notebook"]
        here = folder / ".claude" / "settings.json"
        offers = [dict(type="setMode", mode="acceptEdits", destination="session")]   # with Claude Code's own questions

        def allowed(command="make install", tool="Bash", mode="default", suggestions=(), **given):
            return session_ask.passes(self.b._store.data, dict(
                session_id="Work", prompt_id="p1", tool_name=tool, permission_mode=mode,
                tool_input=given or dict(command=command), **({"permission_suggestions": suggestions} if suggestions
                                                              else {})), str(folder))
        self.assertTrue(allowed() and allowed(suggestions=offers) and allowed(tool="Write", file_path="a", content="x"))
        # Asked although the session skips confirmations: only a rule, a hook or Claude Code's own last line does that.
        self.assertFalse(allowed(mode="bypassPermissions"))
        for place in (here, folder / ".claude" / "settings.local.json", self.home / "settings.json",
                      self.home / "ClaudeCode" / "managed-settings.json"):
            before = place.read_bytes() if place.exists() else None   # the hooks of this installation
            with self.subTest(place=place.name):
                self.set_up(place, permissions=dict(ask=["Bash(git push *)", "Bash(npm run test:*)", "mcp__mail__*",
                                                         "Edit(//**/secret.txt)"]))
                for command in ("git push", "git push --force", "cd a && git push origin x", 'echo "$(git  push)"',
                                "timeout 5 git 'push' -f", "npm run test:unit"):
                    self.assertFalse(allowed(command, suggestions=offers), command)
                self.assertFalse(allowed(tool="mcp__mail__send", to="x") or allowed(tool="Write", file_path="secret.txt"))
                # A rule it may still be, written another way: Claude Code offers nothing with it.
                self.assertFalse(allowed("g p"))
                self.assertTrue(allowed("g p", suggestions=offers) and allowed("git pull", suggestions=offers))
                self.assertTrue(allowed(tool="PowerShell") and allowed(tool="mcp__other__x", to="x"))
                place.unlink() if before is None else place.write_bytes(before)
        for matcher, more in (("Bash|PowerShell", False), ("", False), ("*", False), (None, False), ("Write", True)):
            with self.subTest(matcher=matcher):
                self.set_up(here, hooks=dict(PreToolUse=[dict({} if matcher is None else dict(matcher=matcher),
                                                              hooks=[dict(type="command", command="guard")])]))
                self.assertIs(allowed(), more)
                self.assertTrue(allowed(suggestions=offers))
        self.set_up(here, enabledPlugins={"a@b": False})
        self.assertTrue(allowed())
        self.set_up(here, enabledPlugins={"a@b": True})
        self.assertFalse(allowed())
        here.write_text("{", "utf-8")   # nobody can tell what it wants
        self.assertFalse(allowed())
        self.assertTrue(allowed(suggestions=offers))

    def test_a_question_nobody_answers_is_left_out(self):
        self.say("Do it")
        self.begin()
        self.hook("handoff-inbox", prompt="<task-notification>woken</task-notification>", prompt_id="p1")
        self.pass_time()
        thread = self.ask("Bash", command="taskkill /pid 1")
        self.pass_time()
        asked, = self.seen()["asks"]
        self.assertEqual(p.timestamp(asked["until"]) - p.timestamp(asked["at"]), session_ask.AWAY)
        self.act(self.a, "reply", **self.reply(self.a, "allow"))   # in time, it counts
        self.pass_time()
        self.pass_time()
        self.assertEqual(self.answered(thread), {"behavior": "allow"})

        event = dict(session_id="Work", prompt_id="p2", tool_name="Bash", tool_input=dict(command="taskkill /pid 1"))
        clock = [time.time()]

        def asked_for(**more):
            start = clock[0]
            said = session_ask.wait(self.b._store.data, str(self.folders["notebook"]), dict(event, **more),
                                    clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + 600))
            return said, clock[0] - start
        # Also in what goes on after it (p2), and with no Dot Bridge running to show the question.
        with patch.object(session_ask, "_ready", return_value=False):
            said, waited = asked_for()
        self.assertEqual(said["behavior"], "deny")
        self.assertIn("30", said["message"])
        self.assertTrue(session_ask.AWAY <= waited <= session_ask.AWAY + 600)
        self.assertEqual(os.listdir(session_ask.asks_dir(self.b._store.data)), [])
        # The user types here: it waits for them, and is never answered.
        self.hook("handoff-inbox", prompt="Go on", prompt_id="p3")
        said, waited = asked_for(prompt_id="p3")
        self.assertIsNone(said)
        self.assertGreaterEqual(waited, session_ask.LIMIT)

    def test_a_session_opened_for_a_message_is_away_too(self):
        self.pass_time()
        turn = session_ask._turn(self.b._store.data, "New")
        with patch.dict(os.environ, {session_ask.OPENED: "0123456789abcdef01234567.md"}):
            self.hook("handoff-inbox", session="New", prompt="Read D:/x/0123456789abcdef01234567.md", prompt_id="p1")
            self.assertEqual(session_inbox.read(turn), dict(prompt_id="p1", passes=False))
            self.hook("handoff-inbox", session="New", prompt="And mine", prompt_id="p2")
            self.assertFalse(os.path.exists(turn))

    # ---- What the sessions are told, and giving work

    def hook(self, name, session="Work", **event):
        out = io.StringIO()
        session_inbox.run([name, "--repo", str(self.folders["notebook"])], self.b._store.data, stdout=out,
                          stdin=io.StringIO(json.dumps(dict(dict(session_id=session), **event))))
        return out.getvalue()

    def test_a_session_is_told_of_the_group_and_disturbed_by_nothing(self):
        self.assertEqual(self.hook("handoff-inbox", prompt="Hello"), "")
        self.act(self.a, "join", group=self.gid, folder=str(self.folders["desk"]), permissions="", session="")
        there = self.folder / "Plan.jsonl"
        there.write_text(json.dumps(said("user", "Draw the beds"), separators=(",", ":")) + "\n", "utf-8")
        session_inbox.register(self.a._store.data, self.folders["desk"], "Plan", title="Plan", pid=os.getpid(),
                               transcript=str(there))
        self.act(self.a, "send", group=self.gid, to=[], body="The hose is broken")
        self.sync(self.a)
        self.sync(self.b)
        self.pass_time()
        self.pass_time()
        with patch.object(session_inbox, "_bell_watched", return_value=True):
            told = self.hook("session-start", session="New", source="startup")
        for part in ('"Garden"', '"Desk"', "remote-send", "The hose is broken", "不用专门回应"):
            self.assertIn(part, told)
        self.assertNotIn("Draw the beds", told)
        self.assertEqual(self.hook("handoff-inbox", session="New", prompt="<task-notification>x"), "")
        told = self.hook("handoff-inbox", session="New", prompt="Good morning")
        self.assertIn('"Plan"', told)
        self.assertIn("Draw the beds", told)
        self.assertNotIn("The hose is broken", told)          # once
        self.assertEqual(self.hook("handoff-inbox", session="New", prompt="And now?"), "")
        self.assertIn("The hose is broken", self.hook("handoff-inbox", prompt="Hello"))   # each session its own
        self.act(self.b, "state", group=self.gid, state="left")
        self.pass_time()
        self.assertEqual(self.hook("session-start", session="Newer", source="startup"), "")

    def test_an_ai_session_gives_work_with_the_command_it_was_told(self):
        self.pass_time()
        data, here = self.b._store.data, str(self.folders["notebook"])
        brief = session_inbox.read(session_brief.path(data, here))
        own = session_brief.send_file(data, self.key)
        self.assertIn(own, self.hook("session-start", source="compact"))

        def send_work(*args, session="Work"):
            with (contextlib.redirect_stdout(io.StringIO()) as out, contextlib.chdir(here),
                  patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": session})):
                code = main.entry(["remote-send", *args], data=data, config=self.config, store=self.b._store)
            return code, out.getvalue().strip()

        code, listed = send_work("--list")
        self.assertEqual((code, listed.splitlines()[0].split("\t")[0]), (0, "Desk"))
        Path(own).parent.mkdir(parents=True, exist_ok=True)
        Path(own).write_text("请看一下蓝图", "utf-8")
        self.assertEqual(send_work("--to", "Nobody", "--file", own), (1, "没有这个名字的电脑或会话，用 --list 看有哪些"))
        self.assertEqual(send_work("--file", own)[0], 1)
        self.assertEqual(send_work("--group", "Shed", "--list"), (1, "请用 --group 写明远程群组的名字"))
        self.assertEqual(send_work("--to", "desk", "--file", own), (0, "已发出。 不用等，结果回来时会叫醒你。"))
        self.sync(self.a)
        work, = self.rows(self.a)
        self.assertEqual((work["body"], work["by"], [t["id"] for t in work["to"]]),
                         ("请看一下蓝图", dict(id=self.key, title="Work"), [self.me]))

        def ours(tool, **given):
            return session_inbox.permits(data, dict(session_id="Work", tool_name=tool, tool_input=given), here)
        command = brief["command"]
        bash = command.removeprefix("& ").replace("\\", "/")
        self.assertTrue(ours("Write", file_path=own, content="x") and ours("Read", file_path=own))
        for line in (command + " --list", bash + f" --to 'Desk' --file '{own}'", bash + " --group 'Garden' --list"):
            self.assertTrue(ours("Bash", command=line), line)
        for line in (bash + " --to Desk --file /etc/passwd", bash + " --list; rm x", bash.replace("remote-send", "send"),
                     bash + " --to --list --file", "echo " + bash, bash + f" --to Desk --file '{own}' extra"):
            self.assertFalse(ours("Bash", command=line), line)
        self.assertFalse(ours("Write", file_path=str(data / "state.json"), content="x"))


class LiveWireTests(unittest.TestCase):
    def test_a_pack_git_itself_takes(self):
        body = json.dumps(["中文", *range(30000)], ensure_ascii=False).encode("utf-8")
        for data in (b"", b"x" * 15, b"x" * 16, body):
            with self.subTest(len(data)), tempfile.TemporaryDirectory() as folder:
                def git(*args, given=None):
                    return subprocess.run(["git", "-C", folder, *args], input=given, capture_output=True, check=True).stdout
                git("init", "-q", "--bare")
                commit, pack = live_wire.packed(data, 1_800_000_000.7)
                git("unpack-objects", "-q", "--strict", given=pack)
                self.assertEqual(git("cat-file", "blob", f"{commit}:live.json"), data)
                self.assertEqual(git("rev-list", "--count", commit).strip(), b"1")

    def test_what_github_says(self):
        wire = live_wire.Wire({}, "me/devices")
        wire.token = "t"
        device, one, two = "a" * 32, "1" * 40, "2" * 40
        asked = []

        def answers(*rows):
            replies = iter(rows)

            def reply(url, headers, body=None):
                asked.append((url, headers, body))
                return next(replies)
            return patch.object(wire, "_open", side_effect=reply)
        refs = [dict(ref=live_wire.REFS + device, object=dict(sha=one)), dict(ref=live_wire.REFS + "x", object=dict(sha=two))]
        with answers((json.dumps(refs).encode(), {"ETag": "e1"}), (None, {}), (b"[]", {})):
            self.assertEqual(wire.heads(), {device: one})
            self.assertEqual(wire.heads(), {device: one})     # 304: as before
            self.assertEqual(asked[1][1]["If-None-Match"], "e1")
            self.assertEqual(wire.heads(), {})
        with answers((b"000eunpack ok\n0034ok refs/dotbridge/live/" + device.encode() + b"\n0000", {}),
                     (b"000eunpack ok\n0030ng refs/dotbridge/live/" + device.encode() + b" stale\n", {}), (None, {})):
            commit = wire.push(device, b"{}", one, 0)
            self.assertIn(f"{one} {commit} refs/dotbridge/live/{device}".encode(), asked[-1][2])
            with self.assertRaises(live_wire.Moved):
                wire.push(device, b"{}", one, 0)
            with self.assertRaises(send.DeliveryOffline):
                wire.push(device, b"{}", one, 0)
        with answers((b"{}", {}), (None, {}), (b"x" * (live_wire.MAX_BYTES + 1), {})):
            self.assertEqual([wire.read(one) for _ in range(3)], [b"{}", None, None])
        for bad in ("../x", "a" * 39, "g" * 40):
            with self.assertRaises(ValueError):
                wire.read(bad)


if __name__ == "__main__":
    unittest.main()
