"""Handing a letter off to an AI: where it opens, what the handoff file says, that the AI having it marks it as read,
that it can go again (and then says so), the one view of targets, and the migration of the old state. Fictional
groups and members only."""
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from main import entry
from swall import groupadmin, handoff, i18n, migration, outbox, scan, send, session_inbox, state as state_module, webui
from swall.analyze import SCHEMA_VERSION
from swall.groups import delivery_guard, group_key
from swall.locations import reviewed_copy
from swall.state import Store, pending_keys
from tests.test_analyze import VALID
from tests.test_outbox import A, ARCHIVE, B, GROUP, INBOX, OutboxFixture

RELATIVE_BRIDGE = re.compile(r"(?<![\w/\\:])\.bridge/")
AI_TARGETS = ("claude", "codex", "agy", "claude-cli", "codex-cli", "agy-cli")


def _clone(path):
    """A folder that looks like a working folder (a Git clone): it has a .git entry."""
    path.mkdir(parents=True, exist_ok=True)
    (path / ".git").mkdir(exist_ok=True)
    return path


class WorkspaceTests(unittest.TestCase):
    """T1: an AI session starts in the group's working folder or nowhere, never in Dot Bridge's data folder."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root / "install" / "data")
        self.work = _clone(self.root / "work" / "team chat & #")
        self.clone = self.store.data / "groups" / "0a1b" / "repo"
        self.clone.mkdir(parents=True)
        self.repo = dict(github="example-org/team-chat", key="example-org/team-chat", branch="main", me="Wren",
                         path=str(self.clone), scope="bridge")
        self.item = dict(repo="example-org/team-chat", filename="20260101-0900-plan.md", fingerprint="f" * 64,
                         blob_id="b" * 40, pinned="a" * 40, parsed={"sender": "Fern"}, raw="Plan\n",
                         analysis_version=SCHEMA_VERSION, analysis_language="zh", analysis=VALID)
        with self.store.edit() as state:
            state["repos"]["example-org/team-chat"] = dict(checked_sha="a" * 40, approved_sha="a" * 40)
        self.note = handoff.write_handoff(self.store, self.item, self.repo)

    def open(self, target, workspace, **kwargs):
        calls = dict(opener=Mock(), launcher=Mock(), copier=Mock())
        with patch("swall.backends.command_prefix", return_value=["/opt/ai/bin"]):
            result = handoff.open_handoff(self.repo, self.note, target, config={}, data=self.store.data,
                                          workspace=workspace, available=list(AI_TARGETS), **calls, **kwargs)
        return result, calls

    def test_every_ai_target_opens_in_the_working_folder_and_nowhere_else(self):
        for target in AI_TARGETS:
            with self.subTest(target=target):
                result, calls = self.open(target, self.work)
                if target.endswith("-cli"):
                    self.assertEqual(result, {"outcome": "started"})
                    argv, cwd, script = calls["launcher"].call_args.args
                    self.assertEqual(cwd, self.work)
                    self.assertTrue(script.is_relative_to(self.store.data / "handoff"))
                    calls["opener"].assert_not_called()
                else:
                    self.assertEqual(result, {"outcome": "prefilled"})
                    url = calls["opener"].call_args.args[0]
                    query = parse_qs(urlsplit(url).query)
                    folder = query.get("folder", query.get("path"))
                    if target == "agy":
                        self.assertIsNone(folder)   # its link has no folder: TargetView says folder "no"
                    else:
                        self.assertEqual(folder, [str(self.work)])
                    calls["launcher"].assert_not_called()
                calls["copier"].assert_not_called()

    def test_without_a_working_folder_no_ai_is_opened_at_all(self):
        inside = _clone(self.store.data / "groups" / "0a1b" / "repo" / "sub")
        for workspace in (None, self.store.data, inside, self.store.data / "handoff"):
            for target in AI_TARGETS:
                with self.subTest(target=target, workspace=workspace):
                    result, calls = self.open(target, workspace)
                    if target == "agy":
                        # Its link takes no folder: it needs none, and gets none, whatever was linked.
                        self.assertEqual(result, {"outcome": "prefilled"})
                        query = parse_qs(urlsplit(calls["opener"].call_args.args[0]).query)
                        self.assertEqual(sorted(query), ["prompt"])   # no folder, path or project
                        continue
                    self.assertEqual((result["outcome"], result["code"]), ("failed", "no_workspace"))
                    self.assertTrue(result["error"])
                    for call in calls.values():
                        call.assert_not_called()

    def test_file_and_clipboard_need_no_folder_and_stay_with_the_handoff_file(self):
        result, calls = self.open("file", None)
        self.assertEqual(result, {"outcome": "folder"})
        folder = Path(calls["opener"].call_args.args[0])
        self.assertEqual(folder, self.note.parent)
        self.assertEqual(folder.parent, (self.store.data / "handoff").resolve())   # the group's own folder
        result, calls = self.open("clipboard", None)
        self.assertEqual(result, {"outcome": "clipboard"})
        self.assertIn(str(self.note), calls["copier"].call_args.args[0])
        calls["opener"].assert_not_called()

    def test_a_target_this_device_lost_or_an_open_failure_is_reported_and_nothing_else_opens(self):
        result, calls = self.open("codex", self.work, )
        self.assertEqual(result["outcome"], "prefilled")
        calls = dict(opener=Mock(side_effect=OSError("no handler")), launcher=Mock(), copier=Mock())
        result = handoff.open_handoff(self.repo, self.note, "codex", config={}, data=self.store.data,
                                      workspace=self.work, available=["codex"], **calls)
        self.assertEqual((result["outcome"], result["code"]), ("failed", "open_failed"))
        calls["opener"].assert_called_once()   # the app link only: no folder instead
        result = handoff.open_handoff(self.repo, self.note, "codex", config={}, data=self.store.data,
                                      workspace=self.work, available=["claude"], opener=Mock())
        self.assertEqual(result["code"], "target_missing")

    def test_workspace_comes_from_the_linked_working_folder_only(self):
        data = self.store.data
        cases = (
            (self.repo, (None, "missing")),
            (dict(self.repo, workdir=str(self.work)), (self.work.resolve(), "linked")),
            (dict(self.repo, workdir=str(self.root / "gone")), (None, "invalid")),
            (dict(self.repo, workdir=str(self.root / "work")), (None, "invalid")),     # not a clone
            (dict(self.repo, workdir=str(self.clone)), (None, "invalid")),           # under the data folder
            (dict(self.repo, scope="repo"), (None, "invalid")),                      # an old clone in the data folder
            (dict(self.repo, scope="repo", path=str(self.work)), (self.work.resolve(), "linked")),
            (dict(self.repo, workdir=str(handoff.ROOT)), (None, "invalid")),         # the installation
            (dict(self.repo, workdir=str(Path.home())), (None, "invalid")),
            (dict(kind="devices", key="devices"), (None, "missing")),
        )
        for repo, expected in cases:
            with self.subTest(repo=repo):
                folder, status = handoff.workspace_view(repo, data, {})
                self.assertEqual((folder, status), expected)
                if folder is not None:
                    self.assertFalse(folder.is_relative_to(data.resolve()))
        devices = dict(kind="devices", key="devices")
        self.assertEqual(handoff.workspace_view(devices, data, {"device_handoff_folder": str(self.work)}),
                         (self.work.resolve(), "linked"))
        self.assertEqual(handoff.workspace_view(devices, data, {"device_handoff_folder": str(data)}), (None, "invalid"))
        with self.assertRaises(ValueError):
            handoff.check_device_folder(str(data / "handoff"), data)
        self.assertEqual(handoff.check_device_folder(str(self.work), data), self.work.resolve())


class NoteTests(unittest.TestCase):
    """T2: a handoff file names the reviewed copy by absolute path, never a relative .bridge/ path, and says that
    the AI checks no receipt and writes no local path in a reply."""

    SAYS = {"zh": ("不要勾选回执", "回信里不要写本机路径"), "en": ("does not check receipts", "Do not put local paths"),
            "ja": ("チェックを入れたり", "ローカルのパス")}

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.clone = Path(temp.name) / "clones" / "team-chat"
        self.repo = dict(github="example-org/team-chat", branch="main", me="Wren", path=str(self.clone), scope="bridge")
        self.item = dict(repo="example-org/team-chat", filename="20260101-0900-plan.md", fingerprint="f" * 64,
                         blob_id="b" * 40, pinned="a" * 40, parsed={"sender": "Fern"}, raw="See .bridge/inbox/x.md\n",
                         analysis_version=SCHEMA_VERSION, analysis=VALID)
        _clone(self.clone)
        with self.store.edit() as state:
            state["repos"]["example-org/team-chat"] = dict(checked_sha="a" * 40, approved_sha="c" * 40)
            state["managed_clones"] = {"example-org/team-chat": groupadmin._clone_identity(self.clone)}

    def fixed_part(self, text):
        # The letter's own text (quoted at the end) is the sender's: only what Dot Bridge wrote is checked.
        return text.split("<<<LETTER_START>>>")[0]

    def test_single_batch_and_device_files(self):
        copy = reviewed_copy(self.repo)
        self.assertTrue(copy.is_absolute())
        for lang in ("zh", "en", "ja"):
            with self.subTest(lang=lang):
                i18n.save(self.store.data, lang)
                item = dict(self.item, analysis_language=lang)
                note = handoff.write_handoff(self.store, item, self.repo)
                single = note.read_text("utf-8")
                batch = handoff.write_merged_handoff(self.store, item["repo"], {"k": single}, lang).read_text("utf-8")
                for text in (single, batch):
                    self.assertEqual(RELATIVE_BRIDGE.findall(self.fixed_part(text)), [])
                    self.assertIn(str(copy / "inbox" / item["filename"]), text)
                    self.assertIn(str(copy / "PROTOCOL.md"), text)
                    for words in self.SAYS[lang]:
                        self.assertIn(words, text)
                self.assertEqual(note.parent, self.store.handoff_dir(item["repo"]).resolve())
                device_item = dict(id="d" * 64, repo="devices", filename="x", fingerprint="d" * 64, pinned="c" * 40,
                                   raw="Body", to="Wren", task=True, analysis_language=lang, analysis_version=SCHEMA_VERSION,
                                   analysis=VALID, analysis_me="Wren")
                plan = dict(language=lang, raw="Body", analysis=handoff.require_analysis(device_item, "Wren", lang),
                            id=device_item["id"], pin=device_item["pinned"], me="Wren")
                device = handoff.write_device_handoff(self.store, device_item, plan).read_text("utf-8")
                self.assertEqual(RELATIVE_BRIDGE.findall(device), [])
                self.assertIn(i18n.t("device_local_paths", lang), device)

    def test_a_clone_of_the_users_own_is_read_with_git(self):
        # Dot Bridge never checks it out, so its files may not have been reviewed: one chosen when joining, and that
        # of an old whole-repository group. The protocol is the reviewed one, the letter goes by its object ID: its
        # name is the sender's. Control: Dot Bridge's own clone is read by path (test_single_batch_and_device_files).
        name = "20260101-0900-$(echo x).md"
        for lang in ("zh", "en", "ja"):
            i18n.save(self.store.data, lang)
            item = dict(self.item, analysis_language=lang, filename=name)
            managed = handoff.write_handoff(self.store, item, self.repo).read_text("utf-8")
            self.assertNotIn("git -C", managed)
            with self.store.edit() as state:
                known = state.pop("managed_clones")
            for own in (self.repo, dict(self.repo, scope="repo")):
                with self.subTest(lang=lang, scope=own["scope"]):
                    text = self.fixed_part(handoff.write_handoff(self.store, item, own).read_text("utf-8"))
                    commands = [line.partition("git -C ")[2] for line in text.splitlines() if "git -C " in line]
                    self.assertEqual(len(commands), 2, text)
                    self.assertIn("b" * 40, commands[0])
                    self.assertIn("c" * 40 + ":.bridge/PROTOCOL.md", commands[1])
                    self.assertNotIn("$(", "".join(commands))
                    self.assertNotIn(str(reviewed_copy(own)), text)
                    self.assertIn(i18n.t("handoff_workdir_caution", lang), text)
            with self.store.edit() as state:
                state["managed_clones"] = known

    def test_the_check_reports_a_relative_path(self):
        # Positive control: the pattern catches what the old file said ("信件路径：.bridge/inbox/…").
        self.assertTrue(RELATIVE_BRIDGE.search("信件路径：.bridge/inbox/x.md"))
        self.assertTrue(RELATIVE_BRIDGE.search("Follow .bridge/PROTOCOL.md."))
        self.assertFalse(RELATIVE_BRIDGE.search(str(Path("/a/b/.bridge/inbox/x.md"))))

    def test_reply_check_now_sees_drive_paths_with_forward_slashes(self):
        found = send.compose_warnings("见 D:/Work/team/notes.md 与 https://example.org/x")
        kinds = {w["kind"]: w["matches"] for w in found}
        self.assertEqual(kinds.get("local_path"), ["D:/Work/team/notes.md"])


class _Flow(OutboxFixture):
    """A group with two waiting letters, a linked working folder and recorders for everything a handoff opens."""

    def setUp(self):
        super().setUp()
        # The temporary repository can itself be under the checkout. Give the fixture its own install root.
        self.enterContext(patch.object(handoff, "ROOT", self.folder / "install"))
        self.work = _clone(self.folder / "work")
        self.repo["workdir"] = str(self.work)
        self.api = webui.Api(self.config, self.store)
        webui.backends.save_selection(self.config, self.store.data, "none")
        self.calls = dict(opener=Mock(), launcher=Mock(), copier=Mock())
        for name, target in (("_open_target", "opener"), ("_launch_cli", "launcher"), ("_copy_text", "copier")):
            patcher = patch.object(handoff, name, self.calls[target])
            patcher.start()
            self.addCleanup(patcher.stop)
        for patcher in (patch.object(webui, "available_targets", return_value=["codex", "claude-cli"]),
                        patch("swall.backends.command_prefix", return_value=["/opt/ai/claude"])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def queue(self, name):
        key = self.queue_key(name)
        for item in self.store.pending():
            raw = self.reader.blob(self.sha, f"{INBOX}/{item['filename']}").decode()
            self.store.put(dict(item, raw=raw))
        return key

    def hand(self, names, target):
        preview = self.api.handoff_preview([{"group": GROUP, "filename": name, "blob": None} for name in names])
        self.assertTrue(preview["ok"], preview)
        return preview, self.api.handoff_confirm(preview["token"], target)

    def push_letter(self, name):
        """The sender pushes one more letter."""
        (self.peer.repo / INBOX / name).write_bytes((self.peer.repo / INBOX / B).read_bytes())
        self.peer.run("add", "--all")
        self.peer.run("commit", "-m", "another letter")
        self.peer.run("push", "origin", "main")

    def follow(self):
        """A scan has checked what the remote has now (its commit is returned)."""
        self.reader.fetch("main")
        tip = self.reader.pin("main")
        with self.store.edit() as state:
            state["repos"][GROUP].update(checked_sha=tip, approved_sha=tip)
        return tip


class HandoffFlowTests(_Flow):
    """T3, T4: an AI that got the letter marks it as read, as the button does; opening the folder or copying the prompt
    does not. The same letter can go again, elsewhere."""

    def test_the_folder_and_the_clipboard_leave_the_letter_to_review(self):
        key = self.queue(A)
        before = self.store.read()
        unread = self.api.drawer_data()["groups"][0]["unread"]
        outcomes = []
        for target, outcome in (("file", "folder"), ("clipboard", "clipboard")):
            with self.subTest(target=target):
                preview, result = self.hand([A], target)
                self.assertTrue(result["ok"], result)
                self.assertEqual([(r["outcome"], r["read"]) for r in result["results"]], [(outcome, False)])
                self.assertEqual((result["tasks"], result.get("queued")), ([], None))
                outcomes.append(outcome)
                state = self.store.read()
                self.assertEqual(state["outbox"], {})
                self.assertEqual(state["handled"], before["handled"])
                self.assertIn(key, {self.store.item_key(i) for i in self.store.pending()})
                self.assertEqual(self.api.drawer_data()["groups"][0]["unread"], unread)
                message = self.message(A)
                self.assertTrue(message["pending"])
                self.assertEqual([r["outcome"] for r in message["handoffs"]], outcomes)
        self.assertFalse(self.api._outbox_wake.is_set())
        self.assertEqual(len(self.store.read()["handoffs"][key]), 2)

    def test_an_ai_that_got_the_letter_marks_it_as_read(self):
        for name, target, outcome in ((A, "codex", "prefilled"), (B, "claude-cli", "started")):
            with self.subTest(target=target):
                key = self.queue(name)
                self.api._outbox_wake.clear()
                preview, result = self.hand([name], target)
                self.assertEqual([(r["outcome"], r["read"]) for r in result["results"]], [(outcome, True)])
                task, = self.store.read()["outbox"].values()
                self.assertEqual((task["kind"], task["queue_key"], task["status"]), ("read", key, "pending"))
                self.assertEqual([(row["id"], row["filename"], row["kind"]) for row in result["tasks"]],
                                 [(task["id"], name, "read")])
                self.assertTrue(result["queued"])
                self.assertTrue(self.api._outbox_wake.is_set())
                message = self.message(name)
                self.assertTrue(message["read_pending"])
                self.assertEqual([r["outcome"] for r in message["handoffs"]], [outcome])
                # It can go again at once, and later: no second receipt.
                again = self.hand([name], target)[1]
                self.assertEqual([(r["outcome"], r["read"]) for r in again["results"]], [(outcome, False)])
                self.assertEqual((again["tasks"], list(self.store.read()["outbox"])), ([], [task["id"]]))
                self.assertTrue(self.drain())
                self.assertEqual(self.store.read()["handled"][key], "marked_read")
                self.hand([name], target)
                self.assertEqual(self.store.read()["outbox"], {})
        self.assertEqual(self.calls["launcher"].call_args.args[1], self.work)
        for name, folder in ((A, INBOX), (B, ARCHIVE)):   # only this member's tick; the last one archives it
            original = self.reader.blob(self.sha, f"{INBOX}/{name}")
            self.assertEqual(self.remote.blob("main", f"{folder}/{name}"), original.replace(b"- [ ] Wren", b"- [x] Wren"))

    def test_the_record_is_there_before_the_receipt(self):
        key = self.queue(A)
        real, recorded = webui.outbox.enqueue, []

        def enqueue(store, tasks, **kwargs):
            recorded.append([r["outcome"] for r in store.read().get("handoffs", {}).get(key, [])])
            return real(store, tasks, **kwargs)

        with patch.object(webui.outbox, "enqueue", enqueue):
            self.assertTrue(self.hand([A], "codex")[1]["results"][0]["read"])
        self.assertEqual(recorded, [["prefilled"]])

    def test_its_receipt_taken_back_it_waits_again_quietly_and_can_go_again(self):
        key = self.queue(A)
        self.store.snapshot(tray_repos=[GROUP])
        self.assertEqual(pending_keys(self.store.read()), {key})   # it does blink before
        with patch("swall.outbox.UNDO_SECONDS", 10):   # a letter's window (OutboxFixture turns it off): not a receipt's
            result = self.hand([A], "codex")[1]
        self.assertEqual((result["queued"], "undo_until" in result), (True, False))
        self.assertFalse({"undo_until", "next_attempt"} & set(self.store.read()["outbox"][result["tasks"][0]["id"]]))
        self.assertTrue(self.api.client_cancel_outbox([result["tasks"][0]["id"]])["ok"])
        state = self.store.read()
        self.assertEqual((state["outbox"], pending_keys(state)), ({}, set()))   # nothing new: it does not blink
        message = self.message(A)
        self.assertEqual((message["pending"], [r["outcome"] for r in message["handoffs"]]), (True, ["prefilled"]))
        preview, result = self.hand([A], "codex")
        self.assertEqual((preview["letters"][0]["source"], result["results"][0]["read"]), ("pending", True))
        # Taken back again, the day after it is reminded of; not while its receipt waits to go out (no network).
        later = time.time() + handoff.REMIND_SECONDS + 60
        self.assertEqual(handoff.remind(self.store, [self.repo], later), 0)
        self.assertTrue(self.api.client_cancel_outbox([result["tasks"][0]["id"]])["ok"])
        self.assertEqual(handoff.remind(self.store, [self.repo], later), 1)

    def test_one_that_cannot_be_marked_is_handed_off_all_the_same(self):
        keys = {name: self.queue(name) for name in (A, B)}
        real = webui.outbox.read_task

        def refusing(config, repo, store, item, *args, **kwargs):
            if item["filename"] == A:
                raise RuntimeError("fixture: refused \udc80")   # the log cannot take this text either
            return real(config, repo, store, item, *args, **kwargs)

        with patch.object(webui.outbox, "read_task", refusing):
            result = self.hand([A, B], "codex")[1]
        self.assertTrue(result["ok"], result)
        self.assertEqual({r["filename"]: (r["outcome"], r["read"]) for r in result["results"]},
                         {A: ("prefilled", False), B: ("prefilled", True)})
        state = self.store.read()
        self.assertEqual([row["queue_key"] for row in state["outbox"].values()], [keys[B]])
        for key in keys.values():
            self.assertEqual([r["outcome"] for r in state["handoffs"][key]], ["prefilled"])
        self.assertTrue(self.message(A)["pending"])
        # Nothing can be written after the AI was opened: still a handoff, with its record.
        self.assertTrue(self.api.client_cancel_outbox([result["tasks"][0]["id"]])["ok"])
        with patch.object(webui.outbox, "enqueue", side_effect=OSError("fixture: disk full")), \
                patch.object(self.store, "log_event", side_effect=OSError("fixture: disk full")):
            result = self.hand([A, B], "codex")[1]
        self.assertEqual((result["ok"], [r["read"] for r in result["results"]], result["tasks"]),
                         (True, [False, False], []))
        self.assertEqual([len(self.store.read()["handoffs"][key]) for key in keys.values()], [2, 2])

    def test_a_scan_that_ends_while_the_ai_opens_does_not_stop_the_receipt(self):
        key = self.queue(A)
        self.push_letter("20260102-0900-other.md")
        self.calls["opener"].side_effect = lambda *args, **kwargs: self.follow()
        self.assertTrue(self.hand([A], "codex")[1]["results"][0]["read"])
        task, = self.store.read()["outbox"].values()
        self.assertNotEqual(task["pinned"], self.sha)
        self.assertTrue(self.drain())
        self.assertEqual(self.store.read()["handled"][key], "marked_read")

    def test_two_groups_of_one_repository_each_get_their_own_receipt(self):
        root = self.peer.repo / ".bridge"
        (root / "groups/chat/inbox").mkdir(parents=True)
        for name in ("contracts.md", f"inbox/{B}"):
            (root / "groups/chat" / name).write_bytes((root / name).read_bytes())
        self.peer.run("add", "--all")
        self.peer.run("commit", "-m", "a second group")
        self.peer.run("push", "origin", "main")
        self.reader.fetch("main")
        self.sha = self.reader.pin("main")
        second = dict(self.repo, subgroup="chat", workdir=str(_clone(self.folder / "work-chat")))
        group = group_key(second)
        self.config["repos"].append(second)
        self.api = webui.Api(self.config, self.store)
        with self.store.edit() as state:
            for name in (GROUP, group):
                state["repos"][name] = dict(checked_sha=self.sha, approved_sha=self.sha)
        self.queue(A)
        item = send.inbox_read_item(self.config, second, self.sha, B, state=None)
        self.store.put(dict(item, parsed={"sender": "Fern", "to": ["Wren"]}, raw="Fruit"))
        refs = [{"group": GROUP, "filename": A, "blob": None}, {"group": group, "filename": B, "blob": None}]
        self.calls["opener"].side_effect = [OSError("fixture: not opened"), None]
        result = self.api.handoff_confirm(self.api.handoff_preview(refs)["token"], "codex")
        self.assertEqual([(r["group"], r["outcome"], r["read"]) for r in result["results"]],
                         [(GROUP, "failed", False), (group, "prefilled", True)])   # each its own
        tasks = result["tasks"]
        self.calls["opener"].side_effect = None
        result = self.api.handoff_confirm(self.api.handoff_preview(refs[:1])["token"], "codex")
        self.assertEqual([(r["group"], r["outcome"], r["read"]) for r in result["results"]], [(GROUP, "prefilled", True)])
        self.assertEqual([row["group"] for row in tasks + result["tasks"]], [group, GROUP])
        self.assertTrue(self.drain())
        self.assertTrue(webui.outbox.drain_group(self.config, second, self.store))
        self.assertIn(b"- [x] Wren", self.remote.blob("main", f"{INBOX}/{A}"))
        self.assertIn(b"- [x] Wren", self.remote.blob("main", f".bridge/groups/chat/archive/{B}"))
        self.assertIn(b"- [ ] Wren", self.remote.blob("main", f"{INBOX}/{B}"))   # the other group's of that name

    def test_unread_here_only_is_read_here_again_and_nothing_is_pushed(self):
        key = self.queue(A)
        self.assertTrue(self.api.client_mark_read(GROUP, A)["ok"])
        self.assertTrue(self.drain())
        tip = self.follow()
        self.assertTrue(self.api.client_mark_unread(GROUP, A)["ok"])
        self.assertIn(key, self.store.read()["local_unread"])
        result = self.hand([A], "codex")[1]
        self.assertEqual((result["results"][0]["read"], result["tasks"]), (True, []))
        state = self.store.read()
        self.assertEqual((state["local_unread"], state["outbox"], state["handled"][key]), ({}, {}, "marked_read"))
        self.assertFalse(self.drain())
        self.assertEqual(self.remote.text("rev-parse", "main"), tip)

    def test_a_failed_handoff_is_recorded_and_opens_nothing(self):
        key = self.queue(A)
        self.repo.pop("workdir")
        self.repo["scope"] = "bridge"   # its clone is no working folder: nothing is linked
        self.api = webui.Api(self.config, self.store)
        preview, result = self.hand([A], "codex")
        self.assertEqual(preview["groups"][0]["workspace_state"], "missing")
        self.assertEqual((result["ok"], result["code"]), (False, "no_workspace"))
        for call in self.calls.values():
            call.assert_not_called()
        self.assertEqual(self.store.read()["handoffs"][key][-1]["outcome"], "failed")
        # The same preview, another target: nothing that needs the folder.
        result = self.api.handoff_confirm(preview["token"], "file")
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.store.read()["outbox"], {})

    def test_an_old_groups_clone_that_is_no_working_folder_offers_the_tick_of_the_one_to_link(self):
        # On where linking writes the reminder. Where the clone is the working folder, the tick is that folder's: no
        # hook there.
        self.queue(A)
        self.repo.pop("workdir")
        self.repo["scope"] = "repo"
        api = webui.Api(self.config, self.store)
        for view, tick in (((self.work, "linked"), False), ((None, "invalid"), True)):
            with (self.subTest(view[1]), patch.object(handoff, "workspace_view", return_value=view),
                  patch("swall.hooks.wanted", return_value=True)):
                group, = api.handoff_preview([{"group": GROUP, "filename": A, "blob": None}])["groups"]
                self.assertEqual((group["workspace_state"], group["session_hooks"], group["legacy_hooks"]),
                                 (view[1], tick, view[0] is not None))   # the ticks change that clone, linking nothing

    def test_preview_token_binds_the_letters_and_targets(self):
        self.queue(A)
        preview = self.api.handoff_preview([{"group": GROUP, "filename": A, "blob": None}])
        self.assertEqual(self.api.handoff_confirm("0" * 32, "file")["code"], "preview_changed")
        self.assertEqual(self.api.handoff_confirm(preview["token"], "agy")["code"], "target_missing")
        with patch.object(webui, "available_targets", return_value=["codex"]):
            self.assertEqual(self.api.handoff_confirm(preview["token"], "codex")["code"], "preview_changed")
        result = self.api.handoff_confirm(preview["token"], "codex")
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.api.handoff_confirm(preview["token"], "codex")["code"], "preview_changed")   # used up

    def test_batch_goes_in_one_file_per_group_and_receipts_wait_for_mark_read(self):
        keys = [self.queue(A), self.queue(B)]
        preview, result = self.hand([A, B], "file")
        self.assertTrue(result["ok"], result)
        note = Path(result["note_path"])
        self.assertTrue(note.name.startswith("batch-"))
        self.assertEqual(note.parent, self.store.handoff_dir(GROUP).resolve())
        self.assertEqual(self.calls["opener"].call_args.args[0], str(note.parent))
        self.assertEqual(self.store.read()["outbox"], {})
        for name in (A, B):
            self.assertTrue(self.api.client_mark_read(GROUP, name)["ok"])
        self.assertTrue(self.drain())
        self.assertEqual({k: self.store.read()["handoffs"][k][-1]["outcome"] for k in keys}, dict.fromkeys(keys, "folder"))
        for name, folder in ((A, INBOX), (B, ARCHIVE)):
            original = self.reader.blob(self.sha, f"{INBOX}/{name}")
            self.assertEqual(self.remote.blob("main", f"{folder}/{name}"), original.replace(b"- [ ] Wren", b"- [x] Wren"))

    def test_a_letter_read_since_goes_again_from_its_record_even_from_the_archive(self):
        key = self.queue(B)
        self.hand([B], "file")
        self.assertTrue(self.api.client_mark_read(GROUP, B)["ok"])
        self.assertTrue(self.drain())
        self.assertNotIn(key, {self.store.item_key(i) for i in self.store.pending()})
        # Kept note: it goes again as it is.
        preview, result = self.hand([B], "clipboard")
        self.assertEqual(preview["letters"][0]["source"], "note")
        self.assertTrue(result["ok"], result)
        # Note gone, and the letter now only in the archive of the checked commit: made again from there.
        self.reader.fetch("main")
        tip = self.reader.pin("main")
        with self.store.edit() as state:
            state["repos"][GROUP].update(checked_sha=tip, approved_sha=tip)
        parts = json.loads(key)
        self.store.handoff_path(dict(repo=parts[0], filename=parts[1], fingerprint=parts[2])).unlink()
        preview, result = self.hand([B], "file")
        self.assertEqual(preview["letters"][0]["source"], "rebuild")
        self.assertTrue(result["ok"], result)
        text = Path(result["note_path"]).read_text("utf-8")
        self.assertEqual(text.split("\n\n")[1], i18n.t("handoff_rebuilt_notice", "zh"))   # after "handed off before"
        self.assertIn("Fruit", text)
        self.assertEqual(self.store.read()["outbox"], {})
        # Never handed off: nothing to go again from.
        preview = self.api.handoff_preview([{"group": GROUP, "filename": A, "blob": None}])
        self.assertEqual((preview["letters"], preview["blocked"][0]["code"]), ([], "blocked"))

    def unread_from_the_archive(self, name):
        """Marked as read, archived (its last reader), then unread again on this device only."""
        self.assertTrue(self.api.client_mark_read(GROUP, name)["ok"])
        self.assertTrue(self.drain())
        self.follow()
        self.assertTrue(self.api.client_mark_unread(GROUP, name)["ok"])
        item = next(i for i in self.store.pending() if i["filename"] == name)
        self.assertIsNone(item["blob_id"])

    def test_a_letter_unread_here_and_archived_goes_again_from_its_record(self):
        key = self.queue(B)
        note = Path(self.hand([B], "file")[1]["note_path"])
        self.unread_from_the_archive(B)
        preview, result = self.hand([B], "codex")
        self.assertEqual((preview["blocked"], preview["letters"][0]["source"]), ([], "note"))
        self.assertEqual((result["results"][0]["outcome"], result["results"][0]["read"], result["tasks"]),
                         ("prefilled", True, []))   # an AI has it: read here again, nothing to push
        state = self.store.read()
        self.assertEqual((state["local_unread"], state["handled"][key]), ({}, "marked_read"))
        # Its handoff file gone, it is made again; with only the folder opened the letter stays unread here.
        self.assertTrue(self.api.client_mark_unread(GROUP, B)["ok"])
        note.unlink()
        preview, result = self.hand([B], "file")
        self.assertEqual((preview["letters"][0]["source"], result["results"][0]["read"]), ("rebuild", False))
        self.assertIn("Fruit", Path(result["note_path"]).read_text("utf-8"))
        self.assertIn(key, self.store.read()["local_unread"])

    def test_an_archived_letter_never_handed_off_says_that_it_cannot_be(self):
        self.queue(A)
        self.queue(B)
        self.unread_from_the_archive(B)
        preview = self.api.handoff_preview([{"group": GROUP, "filename": name, "blob": None} for name in (A, B)])
        self.assertEqual([row["filename"] for row in preview["letters"]], [A])   # control: one waiting goes
        self.assertEqual([(row["filename"], row["error"]) for row in preview["blocked"]],
                         [(B, i18n.t("handoff_archived", "zh"))])

    def test_another_waiting_version_is_never_replaced_by_the_one_handed_off(self):
        old = self.queue(A)
        self.hand([A], "file")
        # The sender changed it: another version is queued, not yet checked (no Git blob at the checked commit).
        item = next(i for i in self.store.pending() if i["filename"] == A)
        self.store.put(dict(item, fingerprint="0" * 64, blob_id=None, pinned="1" * 40))
        self.assertNotIn(old, {self.store.item_key(i) for i in self.store.pending()})
        preview = self.api.handoff_preview([{"group": GROUP, "filename": A, "blob": None}])
        self.assertEqual((preview["letters"], preview["blocked"][0]["code"]), ([], "blocked"))

    def test_a_new_version_waits_without_the_old_versions_records(self):
        old = self.queue(A)
        self.hand([A], "codex")
        self.assertEqual([r["outcome"] for r in self.message(A)["handoffs"]], ["prefilled"])
        path = self.peer.repo / INBOX / A
        path.write_bytes(path.read_bytes().replace(b"Fruit", b"Changed"))
        self.peer.run("commit", "-am", "changed content")
        self.peer.run("push", "origin", "main")
        self.reader.fetch("main")
        tip = self.reader.pin("main")
        with self.store.edit() as state:
            state["repos"][GROUP].update(checked_sha=tip, approved_sha=tip)
        item = send.inbox_read_item(self.config, self.repo, tip, A, state=None)
        self.store.put(dict(item, parsed={"sender": "Fern", "to": ["Wren", "Moss"]}))
        self.assertNotEqual(self.store.item_key(item), old)
        message = self.message(A)
        self.assertTrue(message["pending"])
        self.assertNotIn("handoffs", message)   # the version handed off was the old one
        self.assertIn(old, self.store.read()["handoffs"])

    def test_opening_a_records_handoff_file(self):
        key = self.queue(A)
        self.hand([A], "file")
        record = self.store.read()["handoffs"][key][-1]
        self.calls["opener"].reset_mock()
        self.assertEqual(self.api.client_open_handoff_note(record["id"]), {"ok": True})
        self.assertTrue(self.calls["opener"].call_args.args[0].endswith(".md"))
        handoff.note_path(self.store, record["note"]).unlink()
        self.assertEqual(self.api.client_open_handoff_note(record["id"])["code"], "note_missing")
        self.assertEqual(self.api.client_open_handoff_note("f" * 32)["code"], "note_missing")

    def test_a_record_without_an_id_does_not_stop_the_groups_card(self):
        # A test version left such a record for the letters that stayed when another one left their handoff file.
        key = self.queue(A)
        self.hand([A], "file")
        view, = self.message(A)["handoffs"]
        self.assertEqual((bool(view["id"]), view["mode"], view["note"]), (True, "folder", True))   # control
        with self.store.edit() as state:
            for field in ("id", "mode"):
                del state["handoffs"][key][-1][field]
        view, = self.message(A)["handoffs"]   # its handoff file is there, but only an id opens it from the card
        self.assertEqual((view["id"], view["mode"], view["note"], view["outcome"]), (None, None, False, "folder"))
        self.assertTrue(self.hand([A], "file")[1]["ok"])


class HandedBeforeTests(_Flow):
    """A letter that reached a target before: its handoff file starts by saying so, once, with the latest time and
    target; the letter's own words are never touched."""

    AT = 1_790_000_000.0

    def said(self, target, lang="zh", at=AT):
        return i18n.t("handoff_before", lang, at=time.strftime("%Y-%m-%d %H:%M", time.localtime(at)),
                      label=handoff.target_label(target, lang)) + "\n\n"

    def hand_at(self, names, target, at=AT):
        with patch.object(webui.time, "time", return_value=at):
            result = self.hand(names, target)[1]
        self.assertTrue(result["ok"], result)
        return Path(result["note_path"]).read_bytes().decode("utf-8")

    def test_the_latest_one_only_waiting_kept_and_made_again(self):
        key = self.queue(A)
        # The sender wrote the same words: they stay as they are.
        item = next(i for i in self.store.pending() if i["filename"] == A)
        own = self.said("codex")
        self.store.put(dict(item, raw=item["raw"] + "\n" + own))
        plain = self.hand_at([A], "file")
        self.assertTrue(plain.startswith(i18n.t("no_ai_notice", "zh")))   # the first time: nothing to say
        self.assertEqual(plain.count(own), 1)
        second = self.hand_at([A], "codex", self.AT + 3600)
        self.assertEqual(second, self.said("file") + plain)
        self.assertIsNotNone(handoff._HANDED_BEFORE.fullmatch(second.partition("\n\n")[0]))
        # Marked as read by that: the same file goes again, in the language used now.
        i18n.save(self.store.data, "en")
        third = self.hand_at([A], "clipboard", self.AT + 7200)
        self.assertEqual(third, self.said("codex", "en", self.AT + 3600) + plain)
        i18n.save(self.store.data, "ja")
        self.assertEqual(self.hand_at([A], "file"), self.said("clipboard", "ja", self.AT + 7200) + plain)
        # Its file gone: made again, and says it too.
        parts = json.loads(key)
        self.store.handoff_path(dict(repo=parts[0], filename=parts[1], fingerprint=parts[2])).unlink()
        again = self.hand_at([A], "file")
        self.assertTrue(again.startswith(self.said("file", "ja") + i18n.t("handoff_rebuilt_notice", "ja")), again[:400])

    def test_a_file_that_does_not_say_it_yet_keeps_every_word(self):
        self.queue(A)
        first = self.hand_at([A], "codex")   # and marked as read by that: next time the file kept goes
        self.assertTrue(first.startswith(i18n.t("no_ai_notice", "zh") + "\n\n# "), first[:200])
        self.assertEqual(self.hand_at([A], "file", self.AT + 60), self.said("codex") + first)

    def test_what_reached_nothing_does_not_count_and_an_unknown_target_is_not_named(self):
        key = self.queue(A)
        unknown = i18n.t("handoff_before_unknown", "zh")
        rows = {"none": ([], None), "failed": ([("codex", "failed")], None), "unclaimed": ([("codex", "unclaimed")], None),
                "waiting": ([("claude-cli", "queued_for_session")], None), "legacy": ([(None, "legacy")], unknown),
                "claimed": ([("claude-cli", "claimed"), ("codex", "failed")], self.said("claude-cli").strip()),
                "known": ([("codex", "started"), (None, "legacy")], self.said("codex").strip()),
                "advised": ([("api-openai", "advised")], self.said("api-openai").strip())}
        for name, (records, expected) in rows.items():
            with self.subTest(name=name):
                with self.store.edit() as state:
                    state["handoffs"] = {key: [handoff.new_record(target, {"outcome": outcome}, at=self.AT)
                                               for target, outcome in records]}
                self.assertEqual(handoff._handed_before(self.store, key, "zh"), [] if expected is None else [expected])

    def test_in_one_file_for_several_letters_each_says_its_own(self):
        self.queue(A)
        self.queue(B)
        self.hand_at([A], "file")
        text = self.hand_at([A, B], "file", self.AT + 60)
        notice = i18n.t("no_ai_notice", "zh")
        self.assertTrue(text.startswith("\n\n".join([notice, i18n.t("batch_handoff_header", "zh", count=2),
                                                    self.said("file") + notice, "# "])), text[:600])
        self.assertEqual(text.count(self.said("file")), 1)
        # Both say it: the file still starts with the notice.
        text = self.hand_at([A, B], "file", self.AT + 120)
        self.assertTrue(text.startswith(notice))
        self.assertEqual(text.count(self.said("file", at=self.AT + 60)), 2)


class ArchivedTests(_Flow):
    """The last reader's tick moves the letter to archive/ while its AI works: what the handoff file says still finds
    it, with real Git and a scan."""

    def scan(self):
        with patch("swall.updates.check"), patch("swall.invites.follow_up"):
            self.assertEqual(scan.scan(self.config, self.store, launch=Mock(), gh_runner=Mock(side_effect=OSError)), [])

    def verify(self, text):
        token = re.search(r"verify-handoff --id ([0-9a-f]{24})", text)[1]
        with contextlib.redirect_stdout(io.StringIO()):
            return entry(["verify-handoff", "--id", token], store=self.store, config=self.config)

    def test_the_file_the_check_and_a_reply_still_find_it(self):
        self.repo.update(scope="bridge", key=GROUP)
        self.config.update(max_analyses_per_scan=0)
        with self.store.edit() as state:
            state["managed_clones"] = {GROUP: groupadmin._clone_identity(self.reader.repo)}
        self.api = webui.Api(self.config, self.store)
        self.scan()
        with contextlib.redirect_stdout(io.StringIO()):
            scan.ack(self.store, GROUP, self.sha)   # what the first scan shows; the copy follows by itself after it
        original = self.reader.blob(self.sha, f"{INBOX}/{B}")
        result = self.hand([B], "codex")[1]
        self.assertTrue(result["results"][0]["read"], result)
        text = Path(result["note_path"]).read_text("utf-8")
        copy = reviewed_copy(self.repo)
        inbox, archive = copy / "inbox" / B, copy / "archive" / B
        self.assertIn(i18n.t("handoff_letter_path", "zh", inbox=inbox, archive=archive), text)
        self.assertEqual((inbox.read_bytes(), archive.exists(), self.verify(text)), (original, False, 0))
        self.assertTrue(self.drain())
        self.assertEqual(self.verify(text), 1)   # pushed and archived there; this copy follows at the next scan
        self.scan()
        self.assertFalse(inbox.exists())
        self.assertEqual(archive.read_bytes(), original.replace(b"- [ ] Wren", b"- [x] Wren"))
        self.assertEqual(self.verify(text), 1)
        draft = send.compose_preview(self.config, self.repo, self.store, ["Fern"], "回复", "", "Done.", reply_to=B)
        self.assertIn(f"reply_to: {B}\n", draft["text"])
        # Made again from there after its file has gone: the check knows that version.
        Path(result["note_path"]).unlink()
        preview, again = self.hand([B], "file")
        self.assertEqual(preview["letters"][0]["source"], "rebuild")
        text = Path(again["note_path"]).read_text("utf-8")
        self.assertNotIn("None", text.split("<<<LETTER_START>>>")[0])
        self.assertEqual(self.verify(text), 0)

    def test_the_check_lasts_as_long_as_the_file_that_goes_again(self):
        day = 86400
        self.queue(A)
        note = Path(self.hand([A], "codex")[1]["note_path"])
        self.assertTrue(self.drain())
        self.follow()
        token = re.search(r"verify-handoff --id ([0-9a-f]{24})", note.read_text("utf-8"))[1]
        record, now = note.parent.parent / (token + ".json"), time.time()

        def kept():
            return note.is_file(), record.is_file()

        for path in (note, record):
            os.utime(path, (now - 10 * day, now - 10 * day))
        preview, _ = self.hand([A], "file")   # again, ten days later
        self.assertEqual(preview["letters"][0]["source"], "note")
        handoff.sweep(self.store, now=now + 25 * day)   # 35 days after the first time, 25 after this one
        self.assertEqual(kept(), (True, True))
        self.assertEqual(self.verify(note.read_text("utf-8")), 1)
        # The record of its ID gone, the file still there: made again, and the check knows it.
        record.unlink()
        preview, result = self.hand([A], "file")
        self.assertEqual(preview["letters"][0]["source"], "rebuild")
        self.assertEqual(self.verify(Path(result["note_path"]).read_text("utf-8")), 0)
        # Not handed off again, both go (the control: that sweep does remove them).
        handoff.sweep(self.store, now=time.time() + 31 * day)
        self.assertEqual(kept(), (False, False))

    def test_read_on_another_device_the_file_an_ai_has_stays(self):
        for name, target in ((A, "file"), (B, None)):   # B, never handed off, is the control
            key = self.queue(name)
            item = next(i for i in self.store.pending() if self.store.item_key(i) == key)
            path = handoff.write_handoff(self.store, item, self.repo)
            if target:
                self.hand([name], target)
            self.store.finish(item, "read_elsewhere")
            self.assertEqual(path.exists(), bool(target))


class TwoGroupTests(_Flow):
    """A batch over two groups: each group's AI works in that group's folder, and the clipboard gets one prompt for
    each repository (T43)."""

    SECOND = "example-org/second-chat"

    def hand_both(self, target, second=SECOND, repos=(None,), hooks_on=False):
        work = {GROUP: self.work, second: _clone(self.folder / "work-second")}
        # A group beside the default one of GROUP's repository, or the default group of another repository.
        inside = dict(github=GROUP, subgroup="chat") if second == GROUP + "/chat" else dict(github=second)
        self.api._repos[second] = dict(inside, branch="main", me="Wren", workdir=str(work[second]),
                                       path=str(self.folder / "second"), scope="bridge")
        self.api._repos[GROUP] = dict(self.api._repos[GROUP], github=GROUP)
        letters, groups, notes = [], [], {}
        for digit, group in (("1", GROUP), ("2", second)):
            folder = self.store.handoff_dir(group)
            folder.mkdir(parents=True, exist_ok=True)
            notes[group] = folder / (digit * 24 + ".md")
            notes[group].write_text("note of " + group, encoding="utf-8")
            letters.append(dict(ref={"group": group, "filename": A, "blob": None},
                                key=self.store.key(group, A, digit * 64), source="note"))
            groups.append(dict(group=group, label=group, workspace=str(work[group].resolve()),
                               workspace_state="linked", reviewed_copy=str(self.folder), running_hooks=hooks_on))
        plan = (letters, [], groups, self.api._target_view())
        with patch.object(webui.Api, "_handoff_plan", return_value=plan), \
                patch.object(webui.Api, "_handoff_file", lambda api, repo, entry: (notes[entry["ref"]["group"]], None)):
            self.preview = self.api.handoff_preview([letter["ref"] for letter in letters])
            results = [self.api.handoff_confirm(self.preview["token"], target, *(() if repo is None else (None, None, repo)))
                       for repo in repos]
        return (results[0] if len(results) == 1 else results), work, notes

    def test_each_group_works_in_its_own_folder(self):
        result, work, _ = self.hand_both("claude-cli")
        self.assertTrue(result["ok"], result)
        cwds = [call.args[1] for call in self.calls["launcher"].call_args_list]
        self.assertEqual(cwds, [work[GROUP].resolve(), work[self.SECOND].resolve()])
        self.assertEqual([r["outcome"] for r in result["results"]], ["started", "started"])

    def test_each_group_goes_to_the_session_open_in_its_folder_or_to_a_new_one(self):
        there = str(self.work.resolve())
        row = dict(id="0" * 24, short="open-ses", title=None, can_wake=True, default=True)
        with patch.object(handoff, "open_sessions", side_effect=lambda store, folder, **_: (
                [dict(row)] if str(folder) == there else [])):
            result, work, _ = self.hand_both("claude-cli", hooks_on=True)
        self.assertEqual((result["mode"], [(r["outcome"], r["mode"], r["session"]) for r in result["results"]]),
                         (None, [("queued_for_session", "running", {"short": "open-ses", "title": None}),
                                 ("started", "new", None)]))
        self.assertEqual([call.args[1] for call in self.calls["launcher"].call_args_list], [work[self.SECOND].resolve()])

    def test_the_groups_of_one_repository_go_on_the_clipboard_in_one_prompt(self):
        # Control for the next test: the default group and another group of its repository. The words are as ever.
        second = GROUP + "/chat"
        result, _, notes = self.hand_both("clipboard", second)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.preview["clipboard"], [dict(repo=GROUP, groups=[GROUP, second])])
        prompt, = [call.args[0] for call in self.calls["copier"].call_args_list]   # one copy: none replaced
        self.assertEqual(prompt, i18n.t("handoff_prompt_many", "zh", n=2, words="", paths="\n".join(
            "- " + str(note.resolve()) for note in notes.values())))
        self.assertEqual([r["outcome"] for r in result["results"]], ["clipboard", "clipboard"])
        self.assertEqual({r["outcome"] for rows in self.store.read()["handoffs"].values() for r in rows}, {"clipboard"})
        self.assertEqual(self.api.handoff_confirm(self.preview["token"], "clipboard")["code"], "preview_changed")

    def test_two_repositories_go_on_the_clipboard_one_at_a_time(self):
        results, _, notes = self.hand_both("clipboard", repos=(None, "example-org/none", self.SECOND, GROUP))
        self.assertEqual(self.preview["clipboard"], [dict(repo=GROUP, groups=[GROUP]),
                                                     dict(repo=self.SECOND, groups=[self.SECOND])])
        # Which one has to be said: nothing is copied, or recorded, for both at once or for one that is not there.
        for refused in results[:2]:
            self.assertEqual((refused["ok"], refused["error"]), (False, i18n.t("arg_invalid", "zh")))
        copied = [call.args[0] for call in self.calls["copier"].call_args_list]
        self.assertEqual(copied, [handoff.said(self.store.data, notes[group].resolve(), "zh", kind="running")
                                  for group in (self.SECOND, GROUP)])
        for group, result in zip((self.SECOND, GROUP), results[2:]):
            self.assertEqual((result["ok"], [r["group"] for r in result["results"]], result["groups"]),
                             (True, [group], [group]))
        self.assertEqual([len(rows) for rows in self.store.read()["handoffs"].values()], [1, 1])

    def test_a_repository_is_named_for_the_clipboard_only(self):
        result, _, _ = self.hand_both("claude-cli", repos=(GROUP,))
        self.assertEqual((result["ok"], result["error"]), (False, i18n.t("arg_invalid", "zh")))
        self.calls["launcher"].assert_not_called()


def shape(value):
    """The keys of a result at every level (lists by their first row), without the values."""
    if isinstance(value, dict):
        return {key: shape(item) for key, item in value.items()}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    return None


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class ShapeTests(_Flow):
    """T11 (handoff part): the backend, the preview's mock and the API document give the same keys."""

    METHODS = ("handoff_preview", "handoff_confirm", "set_handoff_default", "client_preferences")

    def mock(self):
        web = Path(__file__).resolve().parents[1] / "swall/web/v2"
        script = r"""
const {openPage, run} = require("../../../tests/fake_dom.js");
run(async () => {
  const page = openPage("drawer.html", {search: "?preview=1&lang=zh", hash: ""});
  await page.ready;
  const D = window.DotBridgeData;
  const preview = await D.handoffPreview([{group: "moonfen/field-notes", filename: "m1", blob: null}]);
  const out = {handoff_preview: preview, handoff_confirm: await D.handoffConfirm(preview.token, "file"),
               set_handoff_default: await D.setHandoffDefault("file"), client_preferences: await D.preferences()};
  process.stdout.write(JSON.stringify(out));
  await page.settle();
});
"""
        result = subprocess.run(["node", "-e", script], cwd=web, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])
        return json.loads(result.stdout[result.stdout.index("{"):])

    def document(self):
        text = (Path(__file__).resolve().parents[1] / "docs/API-client-v2.md").read_text("utf8")
        found = {}
        for part in re.split(r"(?m)^#{3,4} (?=`\w+\()", text)[1:]:
            name = part[1:part.index("(")]
            if name in self.METHODS:
                found[name] = json.loads(part.split("```json", 1)[1].split("```", 1)[0])["result"]
        return found

    def test_backend_mock_and_document_agree(self):
        self.queue(A)
        # A Claude Code session recorded in the working folder: the preview lists it (a row of every shape).
        session_inbox.register(self.store.data, self.work, "shape-session", source="startup", started=time.time())
        preview = self.api.handoff_preview([{"group": GROUP, "filename": A, "blob": None}])
        self.assertTrue(preview["sessions"])
        real = {"handoff_preview": preview, "handoff_confirm": self.api.handoff_confirm(preview["token"], "file"),
                "set_handoff_default": self.api.set_handoff_default("file"),
                "client_preferences": self.api.client_preferences()}
        # The document's example went to an AI: marked as read, with its receipt (the other keys are the same).
        opened = dict(real, handoff_confirm=self.hand([A], "codex")[1])
        self.assertTrue(opened["handoff_confirm"]["tasks"])
        mock, document = self.mock(), self.document()
        # client_preferences: its handoff part (the other keys are the wizard's and the devices', checked there).
        part = {"client_preferences": lambda result: result["handoff_targets"]}
        for name in self.METHODS:
            pick = part.get(name, lambda result: result)
            with self.subTest(name=name, other="mock"):
                self.assertEqual(shape(pick(mock[name])), shape(pick(real[name])), name + ": mock")
            with self.subTest(name=name, other="document"):
                self.assertEqual(shape(pick(document[name])), shape(pick(opened[name])), name + ": document")
        # The check sees a key the mock forgot (positive control).
        broken = json.loads(json.dumps(mock["handoff_preview"]))
        del broken["targets"]["options"][0]["folder"]
        self.assertNotEqual(shape(broken), shape(real["handoff_preview"]))


class TargetViewTests(unittest.TestCase):
    """T9: every reader gives the same TargetView; a saved target that has gone is never replaced."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.repo = dict(github="example-org/team-chat", me="Wren", branch="main", path=temp.name, scope="bridge")
        self.config = {"repos": [self.repo]}
        webui.backends.update_settings(self.store.data, {"ai_backend": "claude", "ai_config_backend": None,
                                                         "ai_choice_pending": False})
        self.api = webui.Api(self.config, self.store)

    def views(self, available):
        with patch.object(webui, "available_targets", return_value=available):
            self.api._targets = None
            refs = [{"group": "example-org/team-chat", "filename": "20260101-0900-plan.md", "blob": None}]
            return [self.api.client_preferences()["handoff_targets"], self.api.get_settings()["handoff_targets"],
                    self.api.get_state()["handoff_targets"], self.api.handoff_preview(refs)["targets"],
                    handoff.targets(self.config, self.store.data, available=available)]

    def test_four_settings_give_one_view(self):
        for saved, available, default, missing, suggested in (
                (None, ["codex", "claude-cli"], None, None, "claude-cli"),
                ("file", ["codex", "claude-cli"], "file", None, "claude-cli"),
                ("agy-cli", ["codex", "claude-cli"], None, "agy-cli", "claude-cli"),
                (None, [], None, None, "file")):
            with self.subTest(saved=saved, available=available):
                if saved is None:
                    webui.backends.remove_setting(self.store.data, "handoff_target")
                else:
                    webui.backends.update_setting(self.store.data, "handoff_target", saved)
                views = self.views(available)
                for view in views[1:]:
                    self.assertEqual(view, views[0])
                view = views[0]
                self.assertEqual([o["id"] for o in view["options"]], [*available, "file", "clipboard"])
                self.assertEqual((view["default"], view["default_missing"], view["suggested"]), (default, missing, suggested))
                if missing:
                    self.assertEqual(view["default_missing_label"], "Antigravity CLI")

    def test_the_only_writer_takes_file_and_clipboard_and_none_removes_the_key(self):
        with patch.object(webui, "available_targets", return_value=["codex"]):
            self.assertFalse(self.api.set_handoff_default("agy")["ok"])
            for target in ("file", "clipboard", "codex"):
                result = self.api.set_handoff_default(target)
                self.assertEqual(result["targets"]["default"], target)
            self.assertIsNone(self.api.set_handoff_default(None)["targets"]["default"])
        self.assertNotIn("handoff_target", webui.backends.read_settings(self.store.data))
        self.assertFalse(self.api.client_set_preferences({"handoff_target": "codex"})["ok"])   # one writer only
        self.assertEqual(handoff.target_label("bogus", "en"), "Unknown target")

    def test_an_antigravity_project_in_the_config_is_said_where_it_is_used(self):
        config = dict(self.config, antigravity_project="moon-garden-7")
        view = handoff.targets(config, self.store.data, available=["agy", "codex"])
        agy, codex = view["options"][:2]
        self.assertEqual((agy.get("project"), "project" in codex), ("moon-garden-7", False))
        self.assertNotIn("project", handoff.targets(config, self.store.data, available=["agy"], devices=True)["options"][0])
        self.assertNotIn("project", handoff.targets(self.config, self.store.data, available=["agy"])["options"][0])
        note = self.store.handoff_dir("example-org/team-chat") / ("1" * 24 + ".md")
        note.parent.mkdir(parents=True)
        note.write_text("x", encoding="utf-8")
        work = _clone(self.store.data.parent / "work")
        for repo, project in ((self.repo, ["moon-garden-7"]), (dict(kind="devices", key="devices"), None)):
            opener = Mock()
            handoff.open_handoff(repo, note, "agy", config=config, data=self.store.data, workspace=work,
                                 available=["agy"], opener=opener)
            self.assertEqual(parse_qs(urlsplit(opener.call_args.args[0]).query).get("project"), project)


class ReminderTests(unittest.TestCase):
    """critic S12: a handed-off letter stays counted, makes no blink or pop-up for a day, then one notice."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.repo = dict(github="example-org/team-chat", me="Wren", branch="main", path=temp.name)
        self.item = dict(repo="example-org/team-chat", filename="20260101-0900-plan.md", fingerprint="f" * 64,
                         blob_id="b" * 40, pinned="a" * 40)
        self.store.put(self.item)
        self.key = self.store.item_key(self.item)
        self.store.snapshot(tray_repos=["example-org/team-chat"])

    def record(self, outcome, at):
        handoff.add_records(self.store, [(self.key, handoff.new_record("codex", {"outcome": outcome}, at=at))])

    def test_no_blink_for_a_day_then_one_notice(self):
        now = time.time()
        self.assertIn(self.key, pending_keys(self.store.read(), now))
        self.record("failed", now)
        self.assertIn(self.key, pending_keys(self.store.read(), now))   # a failed attempt counts for nothing
        self.record("prefilled", now)
        self.assertNotIn(self.key, pending_keys(self.store.read(), now))
        self.assertEqual(len(self.store.pending()), 1)   # still waiting and counted
        # Quiet until it is marked as read, a day later too: only the one notice says so.
        self.assertNotIn(self.key, pending_keys(self.store.read(), now + 3 * handoff.REMIND_SECONDS))
        self.assertEqual(handoff.remind(self.store, [self.repo], now + 60), 0)
        self.assertEqual(handoff.remind(self.store, [self.repo], now + handoff.REMIND_SECONDS), 1)
        self.assertEqual(handoff.remind(self.store, [self.repo], now + 2 * handoff.REMIND_SECONDS), 0)
        notice, = self.store.read()["notices"]
        self.assertEqual((notice["kind"], notice["text_key"]), ("handoff", "notice_handoff_unread"))
        self.store.finish(self.item, "marked_read")
        self.record("started", now)
        self.assertEqual(handoff.remind(self.store, [self.repo], now + 3 * handoff.REMIND_SECONDS), 0)

    def test_sweep_keeps_what_records_name_while_the_letter_waits(self):
        now = time.time()
        folder = self.store.handoff_dir(self.item["repo"])
        folder.mkdir(parents=True)
        own = self.store.handoff_path(self.item)
        batch = folder / ("batch-" + "1" * 24 + ".md")
        loose = folder / ("2" * 24 + ".md")
        legacy = self.store.data / "handoff" / ("3" * 24 + ".md")
        old = now - 100 * 86400
        for path in (own, batch, loose, legacy):
            path.write_text("x", encoding="utf-8")
            os.utime(path, (old, old))
        handoff.add_records(self.store, [(self.key, handoff.new_record(
            "file", {"outcome": "folder"}, at=old, note=handoff.note_name(self.store, batch)))])
        self.assertEqual(handoff.sweep(self.store, now), [])
        self.assertEqual([p.exists() for p in (own, batch, loose, legacy)], [True, True, False, False])
        self.store.finish(self.item, "marked_read")
        handoff.sweep(self.store, now)
        self.assertEqual([p.exists() for p in (own, batch)], [False, False])
        self.assertNotIn(self.key, self.store.read().get("handoffs", {}))   # nothing newer for 90 days: records go


class OldReceiptTests(_Flow):
    """What an older version (v0.11.0) queued when it handed a letter off, over the update to the end, with real Git."""

    def test_it_goes_out_after_the_update_and_a_refused_one_can_be_marked_again(self):
        keys = {name: self.queue(name) for name in (A, B)}
        for item in self.store.pending():
            name = item["filename"]
            task = outbox.read_task(self.config, self.repo, self.store, item, keys[name])
            task["handoff"] = True
            if name == B:
                task.update(status="failed", last_error="refused")
            with self.store.edit() as state:
                state["outbox"][task["id"]] = task
                state["handled"][keys[name]] = "handed_off"
                state.setdefault("handed_off_at", {})[keys[name]] = time.time() - 60
                state.setdefault("handoff_backends", {})[keys[name]] = "claude"
            self.store.remove_stale(item)   # handed off, it left the queue
        migration.migrate_handoffs(self.store, [self.repo])
        notice, = self.store.read()["notices"]
        self.assertEqual((notice["text_key"], notice["params"]), ("notice_handoff_legacy", {"n": 1}))
        waiting, refused = self.message(A), self.message(B)
        self.assertEqual((waiting["read_pending"], waiting["unread"]), (True, False))
        self.assertEqual((refused["delivery_failed"], refused["unread"], refused["receipt_replaceable"]),
                         ("read", True, True))
        self.assertTrue(self.drain())
        self.assertIn(b"- [x] Wren", self.remote.blob("main", f"{INBOX}/{A}"))
        self.assertIn(b"- [ ] Wren", self.remote.blob("main", f"{INBOX}/{B}"))
        state = self.store.read()
        self.assertEqual(state["handled"], {keys[A]: "marked_read"})
        self.assertEqual([task["filename"] for task in state["outbox"].values()], [B])
        self.assertTrue(self.api.client_mark_read(GROUP, B)["queued"])
        self.assertTrue(self.drain())
        self.assertIn(b"- [x] Wren", self.remote.blob("main", f"{ARCHIVE}/{B}"))
        self.assertEqual(self.store.read()["outbox"], {})


class MigrationTests(unittest.TestCase):
    """T21: the old "handed_off" state, moved once and only once."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.repo = dict(github="example-org/team-chat", key="example-org/team-chat", me="Wren", branch="main",
                         path=temp.name)
        self.keys = {}
        for label in ("pushed", "pending", "failed", "maybe"):
            item = dict(repo="example-org/team-chat", filename=f"20260101-090{len(self.keys)}-{label}.md",
                        fingerprint=label[0] * 64, blob_id="b" * 40, pinned="a" * 40)
            self.keys[label] = self.store.item_key(item)
        old = self.store.data / "handoff" / (hashlib.sha256(
            self.keys["pushed"].encode()).hexdigest()[:24] + ".md")
        old.parent.mkdir(parents=True)
        old.write_text("old note", encoding="utf-8")
        with self.store.edit() as state:
            state["handled"] = dict.fromkeys(self.keys.values(), "handed_off")
            state["handed_off_at"] = dict.fromkeys(self.keys.values(), 1000.0)
            state["handoff_backends"] = {self.keys["pushed"]: "codex-cli", self.keys["pending"]: "claude"}
            for label, status, plan in (("pending", "pending", {}), ("failed", "failed", {}),
                                        ("maybe", "pending", {"candidate": "c" * 40})):
                state["outbox"][label] = dict(id=label, group="example-org/team-chat", kind="read", status=status,
                                              filename="x", queue_key=self.keys[label], handoff=True, plan=plan)
        queued = dict(repo="example-org/team-chat", filename="20260101-1000-back.md", fingerprint="e" * 64,
                      handed_off=True, handoff_backend="claude", handed_off_at=5.0)
        self.store.put(queued)
        webui.backends.update_setting(self.store.data, "handoff_target", None)

    def test_moves_once_and_twice_is_the_same(self):
        migration.migrate_handoffs(self.store, [self.repo])
        state = self.store.read()
        handled = state["handled"]
        # Read or not is for the remote to say (the scan), once the receipts still queued are out: none is taken back,
        # nor one that may have gone out already.
        self.assertEqual(set(handled.values()), set())
        self.assertEqual({id: task["status"] for id, task in state["outbox"].items()},
                         {"pending": "pending", "failed": "failed", "maybe": "pending"})
        self.assertTrue(state["repos"]["example-org/team-chat"]["scan_incomplete"])
        self.assertEqual(state["handoffs"][self.keys["pushed"]][0]["target"], "codex-cli")
        self.assertIsNone(state["handoffs"][self.keys["failed"]][0]["target"])   # unknown, never taken for Claude
        self.assertEqual({r[0]["outcome"] for r in state["handoffs"].values()}, {"legacy"})
        note = handoff.note_path(self.store, state["handoffs"][self.keys["pushed"]][0]["note"])
        self.assertEqual(note.read_text("utf-8"), "old note")
        notice, = state["notices"]
        self.assertEqual((notice["kind"], notice["params"]), ("handoff", {"n": 2}))   # the two that still go out
        self.assertEqual(state["handed_off_at"], {})
        back, = self.store.pending()
        self.assertNotIn("handed_off", back)
        self.assertEqual(state["handoffs"][self.store.item_key(back)][0]["outcome"], "legacy")   # its old handoff
        self.assertNotIn("handoff_target", webui.backends.read_settings(self.store.data))
        backup = self.store.data / migration.HANDOFF_BACKUP
        first = backup.read_bytes()
        self.assertIn(b'"handed_off"', first)
        after = self.store.path.read_bytes()
        migration.migrate_handoffs(self.store, [self.repo])
        self.assertEqual(self.store.path.read_bytes(), after)
        self.assertEqual(backup.read_bytes(), first)

    def test_a_group_whose_receipts_are_being_pushed_waits_for_the_next_run(self):
        with delivery_guard(self.repo, self.store):
            migration.migrate_handoffs(self.store, [self.repo])
            state = self.store.read()
            self.assertEqual(set(state["outbox"]), {"pending", "failed", "maybe"})
            self.assertEqual(state["handled"][self.keys["pending"]], "handed_off")
        migration.migrate_handoffs(self.store, [self.repo])
        state = self.store.read()
        self.assertEqual((set(state["outbox"]), state["handled"]), ({"pending", "failed", "maybe"}, {}))

    def test_it_settles_and_writes_nothing_once_done(self):
        # A group no longer configured: its old key without a receipt goes; one with a receipt queued stays as it is.
        gone = self.store.key("example-org/gone", "20260101-0900-x.md", "f" * 64)
        stuck = self.store.key("example-org/gone", "20260101-0901-y.md", "e" * 64)
        with self.store.edit() as state:
            state["handled"].update({gone: "handed_off", stuck: "handed_off"})
            state["handed_off_at"].update({gone: 1000.0, stuck: 1000.0})
            state["outbox"]["stuck"] = dict(id="stuck", group="example-org/gone", kind="read", status="failed",
                                            filename="y", queue_key=stuck, handoff=True, plan={})
        writes = []
        real = state_module.write_json

        def counting(path, value):
            if path == self.store.path:
                writes.append(1)
            return real(path, value)

        with patch.object(state_module, "write_json", counting):   # Store.save writes the state
            for _ in range(3):
                migration.migrate_handoffs(self.store, [self.repo])
        state = self.store.read()
        self.assertNotIn(gone, state["handled"])
        self.assertNotIn(gone, state["handed_off_at"])
        self.assertEqual(state["handled"][stuck], "handed_off")
        self.assertIn("stuck", state["outbox"])
        self.assertEqual(len(writes), 1)   # the first run only: nothing changed after it


if __name__ == "__main__":
    unittest.main()
