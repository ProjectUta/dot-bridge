"""Device files and CLI with in-memory GitHub responses and temporary local repositories."""
from contextlib import redirect_stdout
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch
import zipfile

import main
import install_snapshot
from tests.helpers.backend import confirm_backend
from tests.test_analyze import VALID
from swall import device_paths, hooks, webui, projects, project_archive, sendcli, send, toolrun
from swall import device_files as transfers
from swall import device_thumbs as thumbs
from swall import device_attachments as files, device_cloud as cloud, device_mail as mail
from swall import device_project as project, device_protocol as p, device_scan, devices, handoff
from swall.analyze import SCHEMA_VERSION
from swall.gitio import Git
from swall.state import Store, read_json, write_json


PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


class Drafts:
    def __init__(self):
        self.drafts = {}
        self.deleted = []
        self.calls = []

    def releases(self):
        return iter(self.drafts.values())

    def request(self, route, method="GET", body=None):
        if method == "POST":
            rid = len(self.drafts) + 42
            self.drafts[rid] = dict(body, id=rid, assets=[], created_at="2020-01-01T00:00:00Z")
            return self.drafts[rid]
        rid = int(route[1:])
        if method == "DELETE":
            self.deleted.append(self.drafts.pop(rid)["tag_name"])
        else:
            return self.drafts[rid]

    def upload(self, rid, name, source, progress):
        self.calls.append(name)
        if len(self.calls) == 2:
            raise OSError
        progress(source["size"])
        row = dict(name=name, state="uploaded", id=100 + len(self.calls), size=source["size"])
        self.drafts[rid]["assets"].append(row)
        return row


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.codex = self.root / "custom codex" / "AGENTS.md"
        self.claude = self.home / "custom claude/CLAUDE.md"
        self.gemini = self.home / ".gemini" / "GEMINI.md"
        self.enterContext(patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                                     CLAUDE_CONFIG_DIR=str(self.claude.parent), CODEX_HOME=str(self.codex.parent)))
        self.store = Store(self.root / "data")
        self.store.data.mkdir()
        write_json(self.store.data / "settings.json", dict(language="en", ai_backend="none"))
        self.me, self.peer = [p.new_identity(self.store, name) for name in ("Desk", "Notebook")]
        self.config = dict(repos=[], max_letter_bytes=65536)
        self.repo = dict(key="Fern/devices", me=self.me["id"], branch="main", path=str(self.root), repo_id=11)
        members = {m["id"]: m for m in (self.me, self.peer)}
        self.snap = SimpleNamespace(status="active", warning="", pin="a"*40, remote=None, roster=SimpleNamespace(
            former=lambda *_: False, members=members, tail="b"*64))
        self.values = dict(me=self.me["id"], to=self.peer["id"], tail=self.snap.roster.tail, body="")
        with self.store.edit() as state:
            state["devices"] = dict(repo=self.repo, members=list(members.values()), status="active",
                                    pin=self.snap.pin, tail=self.snap.roster.tail, seq=0, public=self.me["public"])
        self.source = self.root / "note.txt"
        self.source.write_bytes(b"hello")
        self.project = dict(repo="Fern/sample", branch="feature/work", commit="c"*40)
        self.sections = dict(done=["check tests"], unfinished=[], next=["review"], notes=[])
        self.card = dict(self.project, **self.sections, from_ai="AI")

    def turn_on(self, *, globals_=False, project=False, folders=()):
        """The user turning one of the two switches on, or both, and the other off, as the window does."""
        switches = {"global_instructions": globals_, "project_instructions": project}
        write_json(self.store.data / "settings.json", dict(read_json(self.store.data / "settings.json"), **switches))
        return hooks.reconcile(self.root, self.config, self.store.data, add=folders,
                               turned_on=[key for key, on in switches.items() if on])

    def test_global_rules_startup_roster_and_cleanup(self):
        originals = {self.claude: b"my rules", self.codex: "个人说明\r\nkeep".encode(), self.gemini: b"\xef\xbb\xbfnotes\n"}
        (self.home / ".codex").mkdir()
        for path, original in originals.items():
            path.parent.mkdir()
            path.write_bytes(original)
        # Starting writes nothing into the global files while the user has them turned off.
        self.turn_on()
        self.assertTrue(hooks.startup(self.root, self.config, self.store.data))
        api = webui.Api(self.config, self.store)
        for path, original in originals.items():
            self.assertEqual(path.read_bytes(), original)
        self.assertEqual(api.client_preferences()["project_instructions_files"], [])
        shown = api.client_preferences()["global_instructions_preview"]
        self.assertEqual(shown["files"], sorted(map(str, originals), key=list(map(str, originals)).index))
        self.assertTrue(api.client_set_preferences({"global_instructions": True, "global_confirm": shown["confirm"]})["ok"])
        expected = sorted(map(str, originals))
        self.assertEqual(api.client_preferences()["project_instructions_files"], expected)
        self.assertEqual(api.client_devices_status()["project_instructions_files"], expected)
        self.assertFalse((self.home / ".codex/AGENTS.md").exists())
        with patch.object(hooks, "_write_target", side_effect=AssertionError):
            self.assertTrue(hooks.startup(self.root, self.config, self.store.data))
        for path, original in originals.items():
            data = path.read_bytes()
            self.assertTrue(data.startswith(original))
            self.assertIn(b"handoff --to DEVICE --stdin", data)
            self.assertIn(b"Notebook", data)
            if path == self.codex:
                self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
            else:
                self.assertNotIn(b"\r", data)
            path.write_bytes(data + b"user suffix\n")
        self.assertTrue(hooks.startup(self.root, self.config, self.store.data))
        self.snap.roster.activity = {}
        self.snap.requests = {}
        self.snap.notice_ids = dict
        self.snap.roster.members[self.peer["id"]] = dict(self.peer, name="Laptop")
        self.snap.roster.tail = "c"*64
        devices.remember(self.store, self.store.read()["devices"], self.snap)
        for path in originals:
            data = path.read_bytes()
            self.assertEqual(data.count(hooks.BEGIN.encode()), 1)
            self.assertIn(b"Laptop", data)
            self.assertNotIn(b"Notebook", data)
        del self.snap.roster.members[self.peer["id"]]
        self.snap.roster.tail = "d"*64
        devices.remember(self.store, self.store.read()["devices"], self.snap)
        for path, original in originals.items():
            # The line break added before the section stays with the user's own text after it (their two lines).
            joint = {self.claude: b"\n", self.codex: b"\r\n", self.gemini: b""}[path]
            self.assertEqual(path.read_bytes(), original + joint + b"user suffix\n")
        self.assertEqual(api.client_devices_status()["project_instructions_files"], [])
        # A section the user took out by hand stays out; the other files keep theirs.
        self.snap.roster.members[self.peer["id"]] = dict(self.peer, name="Laptop")
        self.snap.roster.tail = "e"*64
        devices.remember(self.store, self.store.read()["devices"], self.snap)
        self.claude.write_bytes(b"my rules")
        self.snap.roster.members[self.peer["id"]] = dict(self.peer, name="Tablet")
        self.snap.roster.tail = "f"*64
        devices.remember(self.store, self.store.read()["devices"], self.snap)
        self.assertEqual(self.claude.read_bytes(), b"my rules")
        self.assertIn(b"Tablet", self.gemini.read_bytes())

    def test_global_rules_install_toggle_and_uninstall(self):
        os.environ.pop("CODEX_HOME")
        self.turn_on()
        api = webui.Api(self.config, self.store)
        codex = self.home / ".codex/AGENTS.md"
        for path in (codex, self.gemini):
            self.assertFalse(path.parent.exists())
        shown = api.client_preferences()["global_instructions_preview"]
        self.assertEqual(shown["files"], [])
        self.assertTrue(api.client_set_preferences({"global_instructions": True, "global_confirm": shown["confirm"]})["ok"])
        prefs = api.client_preferences()
        said = prefs["project_instructions_status"] + json.dumps(prefs["global_instructions_preview"])
        for tool in ("Claude Code", "Codex CLI", "Antigravity"):   # none is installed: none is named
            self.assertNotIn(tool, said)
        for path in (codex, self.gemini):
            path.parent.mkdir()
        # Installed after the user turned it on: written from the next start or change on.
        self.assertTrue(hooks.reconcile(self.root, self.config, self.store.data))
        self.assertTrue(codex.exists() and self.gemini.exists())
        self.assertTrue(api.client_set_preferences({"global_instructions": False})["ok"])
        shown = api.client_preferences()["global_instructions_preview"]
        self.assertEqual(shown["files"], [str(codex), str(self.gemini)])
        self.assertTrue(api.client_set_preferences({"global_instructions": True, "global_confirm": shown["confirm"]})["ok"])
        self.assertTrue(codex.exists() and self.gemini.exists())
        self.assertTrue(api.client_set_preferences({"global_instructions": False})["ok"])
        self.assertFalse(codex.exists() or self.gemini.exists())
        shown = api.client_preferences()["global_instructions_preview"]
        self.assertTrue(api.client_set_preferences({"global_instructions": True, "global_confirm": shown["confirm"]})["ok"])
        self.assertTrue(codex.exists() and self.gemini.exists())
        # CODEX_HOME points elsewhere now: the old file is no longer Codex's and loses the section, the new one gets it.
        self.codex.parent.mkdir()
        os.environ["CODEX_HOME"] = str(self.codex.parent)
        self.assertTrue(hooks.startup(self.root, self.config, self.store.data))
        self.assertFalse(codex.exists())
        self.assertTrue(self.codex.exists() and self.gemini.exists())
        write_json(self.root / "config.json", self.config)
        with redirect_stdout(io.StringIO()):
            install_snapshot.unmerge_all(self.root, True)
        self.assertTrue(self.codex.exists() and self.gemini.exists())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(install_snapshot.unmerge_all(self.root, False), [])
        self.assertFalse(self.codex.exists() or self.gemini.exists())

    def test_global_rules_refuse_partial_block_and_invalid_utf8(self):
        for path, data in ((self.codex, hooks.BEGIN.encode()), (self.gemini, b"\xff")):
            path.parent.mkdir()
            path.write_bytes(data)
        self.assertFalse(self.turn_on(globals_=True))
        self.assertEqual(self.codex.read_bytes(), hooks.BEGIN.encode())
        self.assertEqual(self.gemini.read_bytes(), b"\xff")
        self.assertEqual(devices.status(self.store)["project_instructions_files"], [])

    def test_local_rules_block_exclusion_and_roster_refresh(self):
        self.codex.parent.mkdir()
        self.gemini.parent.mkdir()
        folder = self.root / "project"
        folder.mkdir()
        git = Git(folder, create_hooks=False)
        git.run("init")
        target = folder / hooks.RULES
        exclude = folder / ".git/info/exclude"
        exclude.parent.mkdir(exist_ok=True)   # the bundled Git for macOS does not find its templates
        exclude.write_bytes(b"# original")
        original = "个人说明\r\nkeep this".encode()
        target.write_bytes(original)
        for name in ("CLAUDE.md", "AGENTS.md", "GEMINI.md"):
            (folder / name).write_bytes(b"shared")
        with self.store.edit() as state:
            state["card_workspaces"] = {"fern/sample": str(folder)}
        self.assertTrue(self.turn_on(globals_=True, project=True, folders=[folder]))
        first = target.read_bytes()
        self.assertIn(b"Notebook", first)
        self.assertNotIn(b"Desk", first)
        self.assertTrue(hooks.reconcile(self.root, self.config, self.store.data, add=[folder]))
        self.assertEqual(target.read_bytes(), first)
        self.assertEqual(exclude.read_bytes().count(b"CLAUDE.local.md"), 1)
        self.assertFalse(git.text("ls-files", "--others", "--exclude-standard", "--", target.name))
        target.write_bytes(first + b"\nuser suffix\r\n")
        self.snap.roster.activity = {}
        self.snap.requests = {}
        self.snap.notice_ids = dict
        for index, name in enumerate(("Laptop", None, "Tablet")):
            if name:
                self.snap.roster.members[self.peer["id"]] = dict(self.peer, name=name)
            else:
                del self.snap.roster.members[self.peer["id"]]
            self.snap.roster.tail = str(index)*64
            devices.remember(self.store, self.store.read()["devices"], self.snap)
            text = target.read_text(encoding="utf8")
            self.assertEqual(text.count(hooks.BEGIN), 1)
            self.assertNotIn("Notebook", text)
            if name:
                self.assertIn(name, text)
            else:
                self.assertNotIn(self.peer["id"], text)
        self.assertEqual(devices.status(self.store)["project_instructions_files"],
                         sorted(map(str, (target, exclude, self.codex, self.gemini))))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(hooks.clear(self.root), [])
        self.assertFalse(self.codex.exists() or self.gemini.exists())
        self.assertEqual(target.read_bytes(), original + b"\nuser suffix\r\n")
        # The user's own CLAUDE.local.md (there before the section): with the section out, the line that kept it out
        # of Git goes too, and Git sees the file as it did before.
        self.assertEqual(hooks.left_in_git(self.root), [])
        self.assertEqual(exclude.read_bytes(), b"# original")
        self.assertTrue(git.text("ls-files", "--others", "--exclude-standard", "--", target.name))
        target.unlink()
        with self.store.edit() as state:
            state["card_workspaces"] = {}
        self.assertTrue(hooks.reconcile(self.root, self.config, self.store.data))
        self.assertEqual(exclude.read_bytes(), b"# original")
        for name in ("CLAUDE.md", "AGENTS.md", "GEMINI.md"):
            self.assertEqual((folder / name).read_bytes(), b"shared")

    def test_rules_skip_ambiguous_markers_and_respect_unlinked_continue_folder(self):
        folder = self.root / "project"
        folder.mkdir()
        Git(folder, create_hooks=False).run("init")
        target = folder / hooks.RULES
        partial = hooks.BEGIN + "\nuser notes"
        target.write_text(partial, encoding="utf8")
        with self.store.edit() as state:
            state["card_workspaces"] = {"fern/sample": str(folder)}
        self.assertFalse(self.turn_on(project=True, folders=[folder]))
        self.assertEqual(target.read_text(encoding="utf8"), partial)
        target.unlink()
        self.assertTrue(hooks.reconcile(self.root, self.config, self.store.data))
        self.assertTrue(target.exists())
        with self.store.edit() as state:
            state["card_workspaces"] = {}
        self.assertTrue(hooks.reconcile(self.root, self.config, self.store.data))
        self.assertFalse(target.exists())

    def test_rules_refuse_tracked_or_unignored_and_keep_existing_exclusion(self):
        git = Git(self.root, create_hooks=False)
        git.run("init")
        exclude = self.root / ".git/info/exclude"
        target = self.root / hooks.RULES
        original = b"CLAUDE.local.md\r\n# personal\r\n"
        exclude.parent.mkdir(exist_ok=True)
        exclude.write_bytes(original)
        with self.store.edit() as state:
            state["card_workspaces"] = {"fern/sample": str(self.root)}
        self.assertTrue(self.turn_on(project=True, folders=[self.root]))
        self.assertTrue(target.exists())
        with self.store.edit() as state:
            state["card_workspaces"] = {}
        self.assertTrue(hooks.reconcile(self.root, self.config, self.store.data))
        self.assertFalse(target.exists())
        self.assertEqual(exclude.read_bytes(), original)
        with self.store.edit() as state:
            state["card_workspaces"] = {"fern/sample": str(self.root)}
        (self.root / ".gitignore").write_bytes(b"!CLAUDE.local.md\n")
        self.assertFalse(hooks.reconcile(self.root, self.config, self.store.data, add=[self.root]))
        self.assertFalse(target.exists())
        self.assertEqual(exclude.read_bytes(), original)
        (self.root / ".gitignore").unlink()
        target.write_bytes(b"tracked")
        oid = git.text("hash-object", "-w", target.name)
        git.run("update-index", "--add", "--cacheinfo", "100644", oid, target.name)
        self.assertFalse(hooks.reconcile(self.root, self.config, self.store.data, add=[self.root]))
        self.assertEqual(target.read_bytes(), b"tracked")
        self.assertEqual(exclude.read_bytes(), original)
        status = devices.status(self.store)["project_instructions_status"]
        for label in ("CLAUDE.local.md", "Git tracks CLAUDE.local.md in " + str(self.root)):
            self.assertIn(label, status)

    def test_browser_stage_validation_and_removal(self):
        api = webui.Api(self.config, self.store)
        begin, chunk = api.client_device_stage_begin, api.client_device_stage_chunk
        finish, cancel = api.client_device_stage_finish, api.client_device_stage_cancel
        for name, size in [("x", -1), ("x", True), ("x", files.LIMIT + 1), ("CON.txt", 1), ("..", 0)]:
            self.assertFalse(begin(name, size)["ok"])
        key = begin("big", files.LIMIT)["stage_id"]
        self.assertTrue(cancel(key)["ok"])
        key = begin(r"../folder\hello.txt", 5)["stage_id"]
        self.assertFalse(chunk(key, 1, "aGU=")["ok"])
        self.assertFalse(chunk(key, 0, "!!!!")["ok"])
        self.assertTrue(chunk(key, 0, "aGU=")["ok"])
        self.assertFalse(chunk(key, 0, "aGU=")["ok"])
        self.assertFalse(finish(key)["ok"])
        self.assertFalse(chunk(key, 2, "bGxvIQ==")["ok"])
        self.assertTrue(chunk(key, 2, "bGxv")["ok"])
        self.assertFalse(finish(key, "0"*64)["ok"])
        path = Path(finish(key, hashlib.sha256(b"hello").hexdigest())["path"])
        self.assertEqual(path, device_paths.staging_folder(self.store) / key / "hello.txt")
        self.assertEqual(path.read_bytes(), b"hello")
        self.assertFalse(chunk(key, 5, "YQ==")["ok"])
        self.assertTrue(cancel(key)["ok"])
        self.assertFalse(path.parent.exists())
        cancel(str(self.source))
        self.assertTrue(self.source.exists())

    def test_browser_stage_restart_upload_and_cancel(self):
        api = webui.Api(self.config, self.store)

        def stage():
            key = api.client_device_stage_begin("note.txt", 0)["stage_id"]
            return key, Path(api.client_device_stage_finish(key)["path"])

        def queue(path):
            result = api.client_devices_send(dict(self.values, files=[str(path), str(self.source)]))
            return result["job"]

        _, stale = stage()
        _, recent = stage()
        key, pending = stage()
        job = queue(pending)
        api.client_device_stage_cancel(key)
        for path in (stale, pending):
            os.utime(path, (1, 1))
            os.utime(path.parent, (1, 1))
        api = webui.Api(self.config, self.store)
        self.assertFalse(stale.parent.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(pending.exists())
        drafts = Drafts()
        with self.assertRaises(OSError):
            cloud.upload(drafts, self.store, self.store.read()["outbox"][job], self.me)
        self.assertTrue(pending.exists())
        cloud.upload(drafts, self.store, self.store.read()["outbox"][job], self.me)
        self.assertFalse(pending.parent.exists())
        _, removed = stage()
        transfers.action(self.config, self.store, queue(removed) + "-1", "cancel")
        self.assertFalse(removed.parent.exists())
        self.assertEqual(self.source.read_bytes(), b"hello")

    def test_native_drop_returns_paths_for_matching_ticket(self):
        window = Mock()
        dom = Mock()
        with patch.dict(sys.modules, {"webview.dom": dom}):
            webui._register_chat_drop(window)
        window.dom.document.on.assert_called_once_with("drop", dom.DOMEventHandler.return_value)
        self.assertEqual(dom.DOMEventHandler.call_args.kwargs, dict(prevent_default=True, stop_propagation=False))
        callback = dom.DOMEventHandler.call_args.args[0]
        callback(dict(dotBridgeDropId="42", dataTransfer=dict(files=[
            dict(name=self.source.name, size=5, pywebviewFullPath=str(self.source)), dict(name="clipboard.png")])))
        self.assertIn(json.dumps(dict(ticket="42", paths=[str(self.source), None])), window.run_js.call_args.args[0])

    def test_names_and_limits(self):
        self.assertEqual(files.basename(r"folder\name.txt"), "name.txt")
        for name in ("../..", "x..y", "nul.txt", "COM1", "LPT2 .log", "bad:", "x\n", "x.", "a"*256, "x\u202ey"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                files.basename(name)
        for paths in ([str(self.root)], [str(self.source)]*11):
            with self.assertRaises(ValueError):
                files.manifest(paths)
        entry = files.metadata(files.manifest([str(self.source)]))[0]
        files.validate([dict(entry, size=files.LIMIT)])
        for extra in (dict(size=True), dict(size=files.LIMIT+1), dict(name="../ok"), dict(other=True)):
            with self.assertRaises(ValueError):
                files.validate([entry | extra])

    def test_resume_sign_verify_and_prune(self):
        drafts = Drafts()
        values = dict(self.values, files=[str(self.source)]*2)
        with patch.object(project, "check"):
            job = mail.enqueue(self.config, self.store, values)["job"]
        task = self.store.read()["outbox"][job]
        with self.assertRaises(OSError):
            cloud.upload(drafts, self.store, task, self.me)
        task = self.store.read()["outbox"][job]
        self.assertNotIn("sig", task["envelope"])
        self.assertEqual(task["release"], 42)
        cloud.upload(drafts, self.store, task, self.me)
        row = task["envelope"]
        self.assertEqual([x[:2] for x in drafts.calls], ["1-", "2-", "2-"])
        self.assertNotIn("path", row["files"][0])

        def read(letter):
            return mail.original(self.config, self.repo, self.snap, mail.filename(letter),
                                 (None, None, "d"*40), p.canonical(letter))

        self.assertEqual(read(row)["body"], "")
        for updates in (dict(card=self.card), dict(files=row["files"][:1])):
            with self.assertRaises(ValueError):
                read(row | updates)
        for updates in (dict(extra=True), dict(task=False), dict(directory=""), dict(handoff=self.project), dict(files=[])):
            with self.assertRaises(ValueError):
                read(p.sign(p.load_seed(self.store, self.me), "letter",
                            {k: v for k, v in row.items() if k != "sig"} | updates))
        orphan = cloud.tag(dict(row, seq=2))
        for label in (orphan, "dbf-" + self.peer["id"] + "-2", "another"):
            drafts.request("", "POST", dict(tag_name=label, draft=True))
        now = p.timestamp("2020-01-02T00:00:00Z")
        owned = self.store.read()["device_drafts"]
        self.assertEqual(owned, {"42": cloud.tag(row)})
        owned.update({str(rid): r["tag_name"] for rid, r in drafts.drafts.items()})
        drafts.request("", "POST", dict(tag_name=orphan, draft=True))  # unrelated duplicate
        cloud.cleanup(drafts, row["from"], {cloud.tag(row)}, owned, now)
        cloud.cleanup(drafts, row["from"], {42, 43}, owned, now+1)
        self.assertFalse(drafts.deleted)
        cloud.cleanup(drafts, row["from"], {cloud.tag(row)}, owned, now+1)
        self.assertEqual(drafts.deleted, [orphan])

    def test_failed_signed_retry_keeps_release_and_exact_envelope(self):
        drafts = Drafts()
        job = mail.enqueue(self.config, self.store, dict(self.values, files=[str(self.source)]))["job"]
        task = self.store.read()["outbox"][job]
        cloud.upload(drafts, self.store, task, self.me)
        before = p.canonical(task["envelope"])
        mail.outbox._error(self.store, self.repo, [task], ValueError("failed"))
        data = self.store.read()["devices"]
        snap = Mock(status="active", pin=self.snap.pin, roster=self.snap.roster)
        snap.objects.return_value = {}
        snap.expired = {}
        with patch.object(devices, "delivery_guard"), patch.object(devices, "_exchange", return_value=(snap, {}, [])), \
                patch.object(devices, "remember"), patch.object(cloud, "Cloud", return_value=drafts):
            devices.sync(self.config, self.store)
        self.assertFalse(drafts.deleted)
        transfers.action(self.config, self.store, job + "-1", "retry")
        with patch.object(cloud, "upload") as upload, patch.object(mail.remote, "publish") as publish:
            pending = self.store.read()["outbox"][job]
            self.assertEqual(mail.deliver(self.config, self.store, data, snap, [pending], {}), [job])
            upload.assert_not_called()
            self.assertEqual(publish.call_args.args[-1][task["filename"]][-1], before)

    def test_classification_and_review(self):
        for name, data in (("a.txt", b"MZ"), ("a.jpg", b"%PDF-"), ("a.pdf.exe", b"x"),
                           ("a.xlsm", b"x"), ("a.lnk", b"x"), ("a.txt", b"#!"),
                           ("a.py", b"print(1)"), ("a.xll", b"x"), ("a.exe .txt", b"x"), ("a.exe.foo.txt", b"x"),
                           ("a.tar.gz", b"\x1f\x8b"), ("a.txt", b"\xca\xfe\xba\xbf")):
            self.source.write_bytes(data)
            self.assertTrue(device_scan.classify(self.source, name))
        for name, data in (("sub/a.bat", b"x"), ("a.txt", b"MZ"), ("inner.zip", b"PK\x03\x04")):
            with zipfile.ZipFile(self.source, "w") as archive:
                archive.writestr(name, data)
            self.assertTrue(device_scan.classify(self.source, "files.zip"))
        executable = zipfile.ZipInfo("tool")
        executable.create_system = 3
        executable.external_attr = 0o100755 << 16
        with zipfile.ZipFile(self.source, "w") as archive:
            archive.writestr(executable, b"opaque")
        self.assertTrue(device_scan.classify(self.source, "files.zip"))
        self.source.write_bytes(b"hello")
        args = self.config, self.store, self.repo["me"], self.source, "sample.md"
        self.assertEqual(device_scan.scan(*args), ("", device_scan.SKIPPED))
        with patch.object(device_scan.backends, "selection", return_value=("claude", "")), \
                patch.object(device_scan.analyze, "analyze_letter", return_value=({"risk_level": "high"}, None)) as ai:
            self.assertTrue(device_scan.scan(*args)[0])
            self.assertEqual(ai.call_args.kwargs["body"], "hello")
            self.source.write_bytes(b"x" * (1024**2+1))
            self.assertEqual(device_scan.scan(*args), ("", device_scan.SKIPPED))
            ai.assert_called_once()

    def incoming(self, name="note.txt", data=b"hello", *, memo=False, tag=None):
        manifest = [dict(name=name, size=len(data), sha256=p.digest(data), asset=9, release=42)]
        sender = self.me if memo else self.peer
        row = {"from": sender["id"], "to": self.me["id"], "at": p.now(), "seq": 1, "body": "", "files": manifest}
        if tag is not None:
            row["project"] = tag
        raw = p.canonical(p.sign(p.load_seed(self.store, sender), "letter", row))
        item = mail.original(self.config, self.repo, self.snap, mail.filename(p.parse(raw)), (0, 0, "a"*40), raw)
        with self.store.edit() as state:
            state["devices"]["messages"] = {item["id"]: item}
        return item["id"] + "-0"

    def download(self, key, data, offset=0):
        stream = io.BytesIO(data[offset:])
        stream.status = 206 if offset else 200
        stream.headers = {"Content-Range": f"bytes {offset}-{len(data)-1}/{len(data)}"}
        server = Mock()
        server.request.return_value = stream
        transfers.receive(self.config, self.store, key, server)
        server.request.assert_called_once_with("/assets/9", binary=True, offset=offset)
        return transfers.record(self.store.read(), key)

    def test_thumbnail_dimensions_and_limits(self):
        self.assertEqual(thumbs.dimensions(960, 480), (240, 120))
        self.assertEqual(thumbs.dimensions(100, 400), (60, 240))
        self.assertEqual(thumbs.dimensions(1, 8000), (1, 240))
        self.assertEqual(thumbs.dimensions(120, 90), (120, 90))
        for dims in ((8000, 5001), (0, 1)):
            with self.assertRaises(ValueError):
                thumbs.dimensions(*dims)
        self.source.write_bytes(PIXEL)
        info = dict(name="test.PNG", size=len(PIXEL), sha256=p.digest(PIXEL))
        with patch.object(thumbs, "_decode") as decode:
            with patch.object(thumbs, "MAX_BYTES", len(PIXEL)-1):
                self.assertIsNone(thumbs.thumbnail(self.store, self.source, info))
            self.assertIsNone(thumbs.thumbnail(self.store, self.source, dict(info, name="test.svg")))
            self.source.write_bytes(PIXEL[:-1] + b"x")
            self.assertIsNone(thumbs.thumbnail(self.store, self.source, info))
            decode.assert_not_called()

    @unittest.skipUnless((sys.platform == "win32" and ("clr" in sys.modules or importlib.util.find_spec("clr"))) or
                         (sys.platform == "darwin" and importlib.util.find_spec("Quartz")), "no UI codec")
    def test_native_thumbnail(self):
        pixels = bytes(480 * 120 * 3)
        bmp = struct.pack("<2sIHHIIiiHHIIiiII", b"BM", 54+len(pixels), 0, 0, 54, 40,
                          480, 120, 1, 24, 0, 0, 0, 0, 0, 0) + pixels
        key = self.incoming("picture.bmp", bmp)
        self.download(key, bmp)
        url = transfers.listing(self.store)["files"][0]["thumb"]
        prefix, encoded = url.split(",")
        self.assertEqual(prefix, "data:image/png;base64")
        self.assertEqual(struct.unpack_from(">II", base64.b64decode(encoded), 16), (240, 60))
        with patch.object(thumbs, "MAX_PIXELS", 100):
            thumbs.cache_path(self.store, p.digest(bmp)).unlink()
            self.assertIsNone(transfers.listing(self.store)["files"][0]["thumb"])
        gif = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAkQBADs=")
        animated = gif[:-1] + gif[19:].replace(b"\x44\x01", b"\x4c\x01")
        self.assertEqual(thumbs._decode(animated), thumbs._decode(gif))
        self.assertTrue(thumbs._valid(thumbs._decode(PIXEL)))
        broken = thumbs.PNG + b"invalid"
        self.download(self.incoming("bad.png", broken), broken)
        self.assertIsNone(transfers.listing(self.store)["files"][0]["thumb"])

    def test_thumbnail_cache_and_cloud_cleanup(self):
        key = self.incoming("picture.png", PIXEL)
        path = Path(self.download(key, PIXEL)["path"])
        cache = self.store.data / "device-thumbnails" / (p.digest(PIXEL) + ".png")
        url = "data:image/png;base64," + base64.b64encode(PIXEL).decode()

        def message():
            return mail.messages(self.store, self.peer["id"])["messages"][0]["files"][0]

        with patch.object(thumbs, "_decode", side_effect=[RuntimeError(), PIXEL, PIXEL]) as decode:
            self.assertIsNone(message()["thumb"])
            self.assertFalse(cache.exists())
            self.assertEqual(message()["thumb"], url)
            self.assertEqual(cache.read_bytes(), PIXEL)
            self.assertEqual(webui.Api(self.config, self.store).client_device_files_list()["files"][0]["thumb"], url)
            self.assertEqual(decode.call_count, 2)
            cache.unlink()
            self.assertEqual(message()["thumb"], url)
            self.assertEqual(decode.call_count, 3)
        with patch.object(cloud, "Cloud") as server:
            server.return_value.releases.return_value = []
            transfers.sync(self.config, self.store)
        self.assertEqual(message()["state"], "cloud_deleted")
        self.assertEqual(message()["thumb"], url)
        path.unlink()
        self.assertIsNone(message()["thumb"])
        self.assertFalse(cache.exists())

    def test_risky_and_unscanned_never_use_thumbnails(self):
        key = self.incoming("unsafe.png", PIXEL)
        with patch.object(device_scan, "scan", return_value=(device_scan.REVIEW, "")):
            self.download(key, PIXEL)
        args = self.config, self.store, key
        cache = thumbs.cache_path(self.store, p.digest(PIXEL))
        cache.parent.mkdir()
        cache.write_bytes(PIXEL)
        with patch.object(thumbs, "_decode") as decode:
            self.assertIsNone(transfers.listing(self.store)["files"][0]["thumb"])
            transfers.action(*args, "discard")
            self.assertFalse(cache.exists())
            with patch.object(device_scan, "scan", return_value=(device_scan.REVIEW, "")):
                self.download(key, PIXEL)
            transfers.action(*args, "keep_anyway", confirmed=True)
            self.assertIsNone(transfers.listing(self.store)["files"][0]["thumb"])
            with self.store.edit() as state:
                transfers.record(state, key).pop("scan_passed")
            self.assertIsNone(transfers.listing(self.store)["files"][0]["thumb"])
            decode.assert_not_called()

    def test_outgoing_thumbnail_survives_delivery_without_exposing_path(self):
        source = self.root / "local.png"
        source.write_bytes(PIXEL)
        job = mail.enqueue(self.config, self.store, dict(self.values, files=[str(source)]))["job"]
        task = self.store.read()["outbox"][job]
        with patch.object(thumbs, "_decode", return_value=PIXEL) as decode:
            queued = mail.messages(self.store, self.peer["id"])["messages"][0]["files"][0]
            self.assertTrue(queued["thumb"])
            self.assertNotIn("path", queued)
            cloud.upload(Drafts(), self.store, task, self.me)
            raw = p.canonical(task["envelope"])
            item = mail.original(self.config, self.repo, self.snap, mail.filename(task["envelope"]),
                                 (0, 0, "a"*40), raw)
            self.snap.roster.activity = {}
            self.snap.notice_ids = dict
            self.snap.warning, self.snap.requests = "", {}
            devices.remember(self.store, self.store.read()["devices"], self.snap, {item["id"]: item}, [job])
            thumbs.cache_path(self.store, p.digest(PIXEL)).unlink()
            sent = transfers.listing(self.store)["files"][0]
            self.assertEqual(sent["state"], "sent")
            self.assertEqual(sent["thumb"], queued["thumb"])
            self.assertNotIn("source", sent)
            self.assertNotIn("path", sent)
            self.assertEqual(decode.call_count, 2)
            source.unlink()
            self.assertIsNone(transfers.listing(self.store)["files"][0]["thumb"])

    def test_shared_thumbnail_survives_until_last_copy_is_gone(self):
        key = self.incoming("received.png", PIXEL)
        path = Path(self.download(key, PIXEL)["path"])
        original = self.root / "outgoing.png"
        original.write_bytes(PIXEL)
        job = mail.enqueue(self.config, self.store, dict(self.values, files=[str(original)]))["job"]
        cache = thumbs.cache_path(self.store, p.digest(PIXEL))
        with patch.object(thumbs, "_decode", return_value=PIXEL) as decode:
            mail.messages(self.store, self.peer["id"])
            decode.assert_called_once_with(PIXEL)
        transfers.action(self.config, self.store, job + "-1", "cancel")
        self.assertTrue(cache.is_file())
        path.unlink()
        with patch.object(cloud, "Cloud") as server:
            server.return_value.releases.return_value = []
            transfers.sync(self.config, self.store)
        self.assertFalse(cache.exists())

    def test_resume_save_dedup_and_cloud_delete(self):
        key = self.incoming()
        transfers.partial(self.store, key).write_bytes(b"he")
        path = self.root / "文件" / "Notebook" / "note.txt"
        self.assertEqual(self.download(key, b"hello", 2)["path"], str(path))
        self.assertEqual(path.read_bytes(), b"hello")
        if os.name == "nt":
            self.assertIn(b"ZoneId=3", Path(str(path) + ":Zone.Identifier").read_bytes())
        elif sys.platform == "darwin":
            mark = subprocess.run(["/usr/bin/xattr", "-p", "com.apple.quarantine", str(path)],
                                  capture_output=True, text=True, check=True).stdout
            self.assertRegex(mark, r"^0083;[0-9a-f]+;Dot Bridge;$")
        self.assertEqual(self.download(key, b"hello")["path"], str(path.with_name("note (1).txt")))
        self.assertEqual(transfers.listing(self.store)["total"], 5)
        args = self.config, self.store, [key]
        token = transfers.delete(*args, None, False)["preview_hash"]
        with self.assertRaises(ValueError):
            transfers.delete(*args, token, False)
        with self.assertRaises(ValueError):
            transfers.delete(*args, None, True)
        with self.assertRaises(ValueError):
            transfers.delete(*args, "0"*64, True)
        checked = self.store.read()["devices"]["messages"]
        with patch.object(mail.remote, "current", return_value=self.snap), patch.object(mail, "collect", return_value=checked), \
                patch.object(cloud, "Cloud") as server:
            item, = checked.values()
            server.return_value.request.return_value = dict(draft=True, tag_name=cloud.tag(item),
                assets=[dict(id=9, name=cloud.asset_name(1, item["files"][0]))])
            with transfers.FileLock(self.store.data / (key + ".lock"), stale_after=None), \
                    self.assertRaises(transfers.LockBusy):
                transfers.delete(*args, token, True)
            server.return_value.request.assert_called_once_with("/42")
            token = transfers.delete(*args, None, False)["preview_hash"]
            transfers.delete(*args, token, True)
            server.return_value.request.assert_called_with("/assets/9", "DELETE")
        self.assertEqual(transfers.listing(self.store)["total"], 0)
        view = mail.messages(self.store, self.peer["id"])["messages"][0]["files"][0]
        self.assertEqual(view["state"], "cloud_deleted")
        self.assertTrue(view["local"])

    def test_sender_redownload_settings_and_local_actions(self):
        key = self.incoming()
        with self.store.edit() as state:
            state["devices"]["repo"]["me"] = self.peer["id"]
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        folder = Path(outside.name).resolve()
        api = webui.Api(self.config, self.store)
        self.assertTrue(api.client_set_preferences(dict(device_save_dir=str(folder)))["ok"])
        args = self.config, self.store, key
        self.assertEqual(transfers.listing(self.store)["files"][0]["state"], "sent")
        with patch.object(transfers, "verify_binding"), patch.object(transfers, "schedule") as schedule:
            transfers.action(*args, "redownload")
            schedule.assert_called_once_with(*args)
        path = Path(self.download(key, b"hello")["path"])
        self.assertEqual(path, folder / "Notebook" / "note.txt")
        with patch.object(transfers, "launch") as launch:
            for action in ("open", "reveal"):
                transfers.action(*args, action)
                launch.assert_called_with(path, action == "reveal")
        copy = folder / "copy.txt"
        transfers.action(*args, "save_as", str(copy))
        self.assertEqual(copy.read_bytes(), b"hello")
        transfers.action(*args, "save_as")
        self.assertEqual((self.root / "文件" / "note.txt").read_bytes(), b"hello")
        for invalid in ("relative.txt", str(folder / ".." / "escape.txt"), str(folder / "bad.exe")):
            with self.assertRaises(ValueError):
                transfers.action(*args, "save_as", invalid)
        path.unlink()
        self.assertEqual(transfers.listing(self.store)["files"][0]["state"], "local_deleted")
        self.assertTrue(api.client_set_preferences(dict(device_save_dir=None))["ok"])
        self.assertEqual(transfers.destination(self.store, self.store.read()["devices"], self.peer["id"]),
                         self.root / "文件" / "Notebook")

    def test_save_never_exposes_unverified_or_unmarked_file(self):
        data = self.store.read()["devices"]
        for name in ("../other", r"..\other", "nul", "D:escape"):
            data["members"] = [dict(self.peer, name=name)]
            self.assertEqual(transfers.destination(self.store, data, self.peer["id"]),
                             self.root / "文件" / self.peer["id"])
        folder = self.root / "copies"
        info = dict(size=5, sha256=p.digest(b"hello"))
        for name in ("../x.txt", r"..\x.txt", "aux.txt", "name:stream"):
            with self.assertRaises(ValueError):
                transfers.save(self.source, folder, name, info)
        for invalid in (dict(info, size=4), dict(info, sha256="0"*64)):
            with self.assertRaises(ValueError):
                transfers.save(self.source, folder, "copy.txt", invalid)
            self.assertFalse(list(folder.iterdir()))

        def fail_mark(path):
            self.assertFalse((folder / "copy.txt").exists())
            raise OSError

        with patch.object(transfers, "mark", fail_mark), self.assertRaises(OSError):
            transfers.save(self.source, folder, "copy.txt", info)
        self.assertFalse(list(folder.iterdir()))

    def test_cached_signature_and_two_slots(self):
        key = self.incoming()
        with self.store.edit() as state:
            item, info = transfers.lookup(state, key)
            info["asset"] += 1
            item["id"] = p.digest(p.canonical({k: v for k, v in item.items() if k in mail.FIELDS | mail.OPTIONAL}))
        server = Mock()
        with self.assertRaises(ValueError):
            transfers.receive(self.config, self.store, item["id"] + "-0", server)
        server.request.assert_not_called()
        with transfers.slot(self.store), transfers.slot(self.store):
            with self.assertRaises(transfers.LockBusy), transfers.slot(self.store):
                self.fail("third transfer acquired a slot")

    def test_resume_truncated_invalid_and_ignored_range(self):
        key = self.incoming()
        part = transfers.partial(self.store, key)
        part.write_bytes(b"h")
        server = Mock()
        short = io.BytesIO(b"el")
        short.status = 206
        short.headers = {"Content-Range": "bytes 1-4/5"}
        server.request.return_value = short
        with self.assertRaises(OSError):
            transfers.receive(self.config, self.store, key, server)
        self.assertEqual(part.read_bytes(), b"hel")
        server.request.side_effect = cloud.InvalidRange()
        transfers.receive(self.config, self.store, key, server)
        self.assertFalse(part.exists())
        self.assertEqual(transfers.record(self.store.read(), key)["state"], "verify_failed")
        part.write_bytes(b"old")
        full = io.BytesIO(b"hello")
        full.status, full.headers = 200, {}
        server.request.side_effect = None
        server.request.return_value = full
        transfers.receive(self.config, self.store, key, server)
        self.assertEqual(transfers.record(self.store.read(), key)["state"], "saved")
        self.assertFalse(part.exists())

    def test_cloud_deletion_removes_quarantine(self):
        key = self.incoming("script.cmd")
        self.assertEqual(self.download(key, b"hello")["state"], "risky")
        with patch.object(cloud, "Cloud") as server:
            server.return_value.releases.return_value = [dict(id=42, draft=True, assets=[])]
            transfers.sync(self.config, self.store)
        self.assertFalse(transfers.partial(self.store, key).exists())
        with self.assertRaises(ValueError):
            transfers.action(self.config, self.store, key, "keep_anyway", confirmed=True)

    def test_removed_envelope_prunes_only_its_unlocked_partial(self):
        key = self.incoming()
        path = transfers.partial(self.store, key)
        path.write_bytes(b"he")
        other = path.with_name("other.part")
        other.write_bytes(b"other")
        with self.store.edit() as state:
            state["devices"]["messages"] = {}
        with transfers.FileLock(self.store.data / (key + ".lock"), stale_after=None):
            transfers.sync(self.config, self.store)
            self.assertTrue(path.exists())
        transfers.sync(self.config, self.store)
        self.assertFalse(path.exists())
        self.assertTrue(other.exists())

    def test_existing_worktree_requires_matching_origin(self):
        path = self.root / "sample"
        path.mkdir()
        with patch.object(project.groupadmin, "Git") as git, patch.object(project, "Git") as effective:
            effective.return_value.text.return_value = "git@github.com:Fern/sample.git"
            git.return_value.text.return_value = str(path)
            git.return_value.run.return_value.stdout = b"https://github.com/Fern/other.git"
            with self.assertRaises(ValueError):
                project.workspace({}, self.store, self.project, str(path))
            git.return_value.run.return_value.stdout = b"git@github.com:Fern/sample.git"
            self.assertEqual(project.workspace({}, self.store, self.project, str(path)), str(path))

    def test_handoff_rechecks_project_before_preview_and_clone(self):
        key = self.incoming()
        data = self.store.read()["devices"]
        item = data["messages"][key[:-2]]
        snap = mail.remote.Snapshot(Mock(), self.snap.pin, b"", self.snap.roster, status="active")
        row = {k: item[k] for k in (mail.FIELDS | mail.OPTIONAL) - {"sig"} if k in item}
        row.pop("files")
        row.update(card=self.card)
        raw = p.canonical(p.sign(p.load_seed(self.store, self.peer), "letter", row))
        entry = (b"100644", len(raw), "a"*40)
        item = mail.original(self.config, self.repo, snap, mail.filename(row), entry, raw)
        data["messages"] = {item["id"]: item}
        snap.directories[mail.remote.LETTERS] = {mail.filename(row): entry}
        args = self.config, self.store, data, snap
        values = dict(id=item["id"], target="file")
        with patch.object(mail.remote, "read_file", return_value=raw), \
                patch.object(project, "check", side_effect=[ValueError(project.UNPUSHED), self.project,
                                                            ValueError(project.UNPUSHED)]) as check, \
                patch.object(mail, "check_handoff"), patch.object(project, "Tools") as tools:
            with self.assertRaisesRegex(ValueError, project.UNPUSHED):
                mail.plan(*args, "continue", values)
            plan, original = mail.plan(*args, "continue", values)
            self.assertEqual(Path(plan["workspace"]), self.root / "项目" / "sample")
            with self.assertRaisesRegex(ValueError, project.UNPUSHED):
                mail.confirm(*args, plan, original)
            self.assertEqual(check.call_count, 3)
            tools.assert_not_called()

    def test_unsigned_optional_field_cannot_be_added_to_cache(self):
        key = self.incoming()
        data = self.store.read()["devices"]
        item = data["messages"][key[:-2]]
        raw = p.canonical({k: item[k] for k in mail.FIELDS | mail.OPTIONAL if k in item})
        item["card"] = self.card
        snap = mail.remote.Snapshot(Mock(), self.snap.pin, b"", self.snap.roster, status="active")
        snap.directories[mail.remote.LETTERS] = {mail.filename(item): (b"100644", len(raw), item["blob_id"])}
        with patch.object(mail.remote, "read_file", return_value=raw), self.assertRaises(ValueError):
            mail.check_original(self.config, data, snap, item)

    def test_forged_envelope_stops_before_scheduling(self):
        key = self.incoming()
        item, _ = transfers.lookup(self.store.read(), key)
        signed = {k: v for k, v in item.items() if k in mail.FIELDS | mail.OPTIONAL}
        signed["files"][0]["asset"] += 1
        raw = p.canonical(signed)
        snap = mail.remote.Snapshot(Mock(), self.snap.pin, b"", self.snap.roster, status="active")
        snap.git.blobs.return_value = {"oid": raw}
        snap.directories[mail.remote.LETTERS] = {mail.filename(signed): (b"100644", len(raw), "oid")}
        data = self.store.read()["devices"]
        with patch.object(transfers, "schedule") as schedule, patch.object(cloud, "Cloud") as server:
            messages = mail.collect(self.config, data, snap)
            self.assertEqual(messages, {})
            self.assertIn(mail.BAD, snap.notices)
            snap.roster.activity = {}
            devices.remember(self.store, data, snap, messages)
            transfers.sync(self.config, self.store)
            schedule.assert_not_called()
            server.assert_not_called()

    def test_replaced_asset_never_downloaded(self):
        key = self.incoming()
        _, info = transfers.lookup(self.store.read(), key)
        replaced = dict(id=10, name=cloud.asset_name(1, info))
        with patch.object(cloud, "Cloud") as server, patch.object(transfers, "schedule") as schedule:
            server.return_value.releases.return_value = [dict(draft=True, id=42, assets=[replaced])]
            transfers.sync(self.config, self.store)
            schedule.assert_not_called()
            self.assertEqual(transfers.record(self.store.read(), key)["state"], "verify_failed")
            self.assertTrue(devices.status(self.store)["notices"])

    def test_token_only_on_first_request(self):
        run = Mock(return_value=b"example-credential\n")
        client = cloud.Cloud({}, self.repo)
        with patch.object(cloud.send, "gh_command", return_value=("gh", run)), patch.object(client.opener, "open") as get:
            client.request("/assets/9", binary=True, offset=2)
        request = get.call_args.args[0]
        self.assertNotIn("example-credential", str(run.call_args))
        self.assertNotIn("example-credential", request.full_url)
        self.assertEqual(request.get_header("Authorization"), "Bearer example-credential")
        self.assertEqual(request.get_header("Accept"), "application/octet-stream")
        redirect = cloud.SecureRedirect().redirect_request(request, None, 302, "", {}, "https://files.invalid/asset")
        self.assertIsNone(redirect.get_header("Authorization"))
        self.assertEqual(redirect.get_header("Range"), "bytes=2-")
        with self.assertRaises(OSError):
            cloud.SecureRedirect().redirect_request(request, None, 302, "", {}, "http://files.invalid/asset")
        with patch.object(client.opener, "open", side_effect=OSError("example-credential")), \
                self.assertRaises(cloud.send.DeliveryOffline) as failure:
            client.request("/assets/9", binary=True)
        self.assertNotIn("example-credential", str(failure.exception))

    def test_verify_failure_and_risk_actions(self):
        key = self.incoming()
        self.assertEqual(self.download(key, b"wrong")["state"], "verify_failed")
        self.assertFalse(transfers.partial(self.store, key).exists())
        notice, = devices.status(self.store)["notice_ids"]
        devices.dismiss_notice(self.store, notice)
        self.assertFalse(devices.status(self.store)["notices"])
        key = self.incoming("report.pdf.exe", b"MZ")
        self.assertEqual(self.download(key, b"MZ")["state"], "risky")
        args = self.config, self.store, key
        for op in ("open", "keep_anyway"):
            with self.assertRaises(ValueError):
                transfers.action(*args, op)
        transfers.action(*args, "discard")
        self.assertFalse(transfers.partial(self.store, key).exists())
        self.download(key, b"MZ")
        transfers.action(*args, "keep_anyway", confirmed=True)
        self.assertEqual(transfers.record(self.store.read(), key)["state"], "saved")

    def test_signed_project_files_and_self_delivery(self):
        for memo, tag, expected in ((False, {"name": "Orchard", "repo": "Fern/orchard"}, "Orchard"),
                                    (True, None, "Desk"), (True, {"name": "A/B", "repo": None}, "A_B")):
            key = self.incoming(memo=memo, tag=tag)
            path = Path(self.download(key, b"hello")["path"])
            self.assertEqual(path.parent, self.root / "文件" / expected)
            peer = (self.me if memo else self.peer)["id"]
            rows = mail.messages(self.store, peer, tag["name"] if tag else "none")["messages"]
            self.assertEqual(rows[0].get("project"), tag)
            self.assertEqual(rows[0]["read"], memo)
        with self.assertRaises(ValueError):
            self.incoming(tag={"repo": None, "name": "X", "extra": 2})

    def test_group_global_language_and_verified_uninstall(self):
        folder = self.root / "garden"
        folder.mkdir()
        Git(folder, create_hooks=False).run("init")
        entry = dict(key="Fern/garden", workdir=str(folder), scope="bridge")
        self.config["repos"].append(entry)
        write_json(self.root / "config.json", self.config)
        for path in (self.codex, self.gemini, self.claude):
            path.parent.mkdir()
        self.turn_on()
        hooks.startup(self.root, self.config, self.store.data)   # Dot Bridge's start (the resident's thread)
        api = webui.Api(self.config, self.store)
        self.assertEqual(api.client_projects_list()["projects"][0]["added_by"], "group")
        for path in (self.codex, self.gemini, self.claude):
            self.assertFalse(path.exists())   # turned off
        self.assertTrue(self.turn_on(globals_=True, project=True, folders=[folder]))
        for path in (self.codex, self.gemini, self.claude):
            text = path.read_text("utf8")
            for phrase in ("Fern/garden", "send --group KEY --body-stdin", "--reply-to", "--repo-mode shared",
                           "Never commit .bridge/", "needs_choice", "never decide"):
                self.assertIn(phrase, text)
        self.assertTrue(api.client_set_preferences({"language": "zh"})["ok"])
        self.assertIn("禁止提交", self.claude.read_text("utf8"))
        settings = folder / ".claude/settings.local.json"
        settings.parent.mkdir()
        original = b'{ "user": "original" }\r\n'
        settings.write_bytes(original)
        install_snapshot.merge_settings(self.root, folder, "demo", False)
        self.codex.write_text(hooks.BEGIN, encoding="utf8")
        with redirect_stdout(io.StringIO()) as said:
            residue = install_snapshot.unmerge_all(self.root, False)
        self.assertEqual(residue, [])   # the user's now: said, and the uninstall goes on
        self.assertIn(str(self.codex), said.getvalue())
        self.assertEqual(self.codex.read_text("utf8"), hooks.BEGIN)
        self.assertEqual(read_json(settings), {"user": "original"})
        self.assertFalse(settings.with_suffix(".json.bak").exists())
        self.assertFalse(self.claude.exists() or self.gemini.exists() or (folder / hooks.RULES).exists())
        self.assertNotIn("Dot Bridge", (folder / ".git/info/exclude").read_text())

    def test_uninstall_kept_repos_and_shortcut_ownership(self):
        self.enterContext(patch.dict(os.environ, APPDATA=str(self.home)))
        write_json(self.root / "config.json", self.config)
        write_json(self.store.data / "projects.json", {"created": {"Fern/garden": "garden"}})
        link = self.home / "Microsoft/Windows/Start Menu/Programs/Startup/Dot Bridge.lnk"
        if os.name == "nt":
            link.parent.mkdir(parents=True)
            link.write_bytes(b"fixture")
            command = self.enterContext(patch.object(install_snapshot.subprocess, "run"))
            command.return_value.stdout = json.dumps(["other.exe", "tray"]).encode()
            residue = install_snapshot.unmerge_all(self.root, False)
            self.assertEqual(residue[0]["path"], str(link))
            self.assertTrue(link.exists())
            command.return_value.stdout = json.dumps([str(self.root / "Dot Bridge.exe"), "tray"]).encode()
        with (redirect_stdout(io.StringIO()) as report,
              patch.object(install_snapshot, "_installer_language", return_value="en")):
            self.assertEqual(install_snapshot.unmerge_all(self.root, False), [])
        self.assertIn("Fern/garden", report.getvalue())
        self.assertIn("(kept)", report.getvalue())
        self.assertFalse(link.exists())

    def test_order_bidirectional_and_empty_threads(self):
        me, peer = self.me["id"], self.peer["id"]
        with self.store.edit() as state:
            data = state["devices"]
            data["members"].extend([dict(name="Zen", id="a"*32), dict(name="Ash", id="b"*32)])
            data["messages"] = {str(i): {"from": sender, "to": recipient, "body": str(i),
                                        "seq": i, "at": f"2026-01-01T00:00:0{i}Z", "read": False}
                                for i, (sender, recipient) in enumerate([(peer, me), (me, me), (me, peer)])}
        rows = devices.status(self.store)["devices"]
        self.assertEqual([r["name"] for r in rows], ["Notebook", "Desk", "Ash", "Zen"])
        self.assertEqual([r["unread"] for r in rows], [1, 0, 0, 0])
        self.assertEqual(rows[0]["last_preview"], "2")

    def test_shared_clone_and_registered_choice(self):
        target = dict(self.project, branch="projects/fruit", repo=self.repo["key"])
        folder = self.root / "项目/fruit"
        self.assertEqual(project.suggest(self.config, self.store, target), str(folder))
        with patch.object(project, "Tools") as tools:
            tools.return_value.credentials.return_value = []
            tools.return_value.run.return_value.returncode = 1
            with self.assertRaises(ValueError):
                project.workspace(self.config, self.store, target, confirm=True)
            argv = tools.return_value.run.call_args.args[1]
            self.assertIn("--single-branch", argv)
            self.assertEqual(argv[argv.index("--branch")+1], "projects/fruit")
        renamed = self.root / "renamed"
        renamed.mkdir()
        git = project.Git(renamed, create_hooks=False)
        git.run("init")
        git.run("remote", "add", "origin", "https://github.com/Fern/devices.git")
        projects.register(self.store, renamed, "continue", target["repo"], branch=target["branch"])
        self.assertEqual(project.suggest(self.config, self.store, target), str(renamed))
        other = dict(target, branch="projects/other")
        self.assertNotEqual(project.suggest(self.config, self.store, other), str(renamed))

    def archive_fixture(self):
        self.enterContext(patch.object(toolrun, "ROOT", self.root))
        (self.store.data / "gitconfig").write_text("[user]\nname=Demo\nemail=demo@example.invalid\n")
        self.folder = self.root / "garden"
        self.folder.mkdir()
        (self.folder / "tree.txt").write_text("green")
        self.git = project.Git(self.folder, create_hooks=False)
        self.calls = []
        self.tips = {}
        self.created = []
        self.private = True

        def gh(args):
            route = args[2]
            self.calls.append(route)
            if route == "user":
                return json.dumps(dict(login="Fern", id=3, type="User"))
            if route == "user/repos":
                self.assertIn("private=true", args)
                key = "Fern/" + args[args.index("-f")+1].split("=")[1]
                self.created.append(key)
                return json.dumps(dict(full_name=key, private=True))
            if "/git/ref/heads/" in route:
                branch = route.split("/heads/")[1]
                if branch in self.tips:
                    return json.dumps(dict(ref="refs/heads/" + branch, object=dict(sha=self.tips[branch], type="commit")))
            elif route[6:] in self.created or route in ("repos/Fern/devices", "repos/Fern/library", "repos/Fern/garden"):
                return json.dumps(dict(full_name=route[6:], private=self.private, id=11, permissions=dict(push=True)))
            raise send.GitHubHttpError(404)

        def push(git, plan, sha):
            self.tips[plan["branch"]] = sha

        self.gh = gh
        self.push = self.enterContext(patch.object(project_archive, "_push", side_effect=push))
        self.enterContext(patch.object(mail.remote, "current", return_value=self.snap))
        self.enterContext(patch.object(devices, "sync"))

    def preview_folder(self, mode=None, repo=None):
        return sendcli.card_preview(self.config, self.store, "Notebook", dict(self.sections, from_ai="AI"),
                                    self.gh, path=str(self.folder), repo_mode=mode, repo=repo)

    def confirm_folder(self, plan):
        return sendcli.card_confirm(self.config, self.store, plan["preview_hash"], self.gh)

    def test_folder_cli_choice_and_confirm(self):
        self.archive_fixture()
        def run(*args):
            output = io.StringIO()
            with redirect_stdout(output), patch("sys.stdin", io.StringIO(json.dumps(self.sections))):
                main.main(["handoff", "--json", *args], config=self.config, store=self.store, gh_runner=self.gh)
            return json.loads(output.getvalue())
        args = ["--path", str(self.folder), "--to", "Notebook", "--stdin"]
        self.assertTrue(run(*args)["needs_choice"])
        self.assertFalse(self.calls)
        preview = run(*args, "--repo-mode", "existing", "--repo", "Fern/library")
        self.assertEqual(preview["branch"], "dotbridge/garden")
        self.assertFalse((self.folder / ".git").exists())
        self.assertTrue(run("--confirm", preview["preview_hash"])["ok"])
        self.assertFalse(run("--confirm", preview["preview_hash"])["ok"])
        self.assertEqual(self.git.text("rev-parse", "--abbrev-ref", "@{upstream}"), "origin/dotbridge/garden")
        task, = self.store.read()["outbox"].values()
        self.assertEqual(task["envelope"]["project"], dict(name="garden", repo="Fern/library"))
        self.assertEqual(task["envelope"]["card"]["commit"], self.git.text("rev-parse", "HEAD"))

    def test_a_project_with_its_own_origin_keeps_it_and_its_upstream(self):
        self.archive_fixture()
        self.git.run("init", "-b", "main")
        self.git.run("add", ".")
        self.git.run("commit", "-m", "initial")
        own = "https://git.example.invalid/fern/garden.git"
        self.git.run("remote", "add", "origin", own)
        self.git.run("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git.run("branch", "--set-upstream-to", "origin/main")
        plan = self.preview_folder("new")
        self.assertEqual(plan["remote"], "dotbridge")
        self.assertNotIn("backup", plan)
        self.assertFalse(plan["track"])
        self.assertIn("Add remote dotbridge: " + plan["repo"], plan["steps"])   # as shown, in the settings' language
        self.assertFalse(any("origin" in step for step in plan["steps"]))
        with patch.object(project_archive, "_push", side_effect=RuntimeError):
            with self.assertRaisesRegex(ValueError, "推送失败"):
                self.confirm_folder(plan)
        for _ in range(2):
            self.assertEqual(self.git.text("remote", "get-url", "origin"), own)
            self.assertEqual(self.git.text("remote", "get-url", "dotbridge"), "https://github.com/" + plan["repo"] + ".git")
            self.assertEqual(self.git.text("rev-parse", "--abbrev-ref", "@{upstream}"), "origin/main")
            retry = self.preview_folder()
            self.assertEqual((retry["remote"], retry["repo"], retry["track"]), ("dotbridge", plan["repo"], False))
            self.confirm_folder(retry)
        self.assertEqual(self.created, [plan["repo"]])
        # Its card coming back to this device is continued in this folder, from Dot Bridge's remote.
        target = dict(repo=plan["repo"], branch="main", commit=self.git.text("rev-parse", "HEAD"))
        self.assertEqual(project.remote_of(self.folder, plan["repo"]), ("dotbridge", plan["repo"]))
        self.assertEqual(project.workspace(self.config, self.store, target, str(self.folder)), str(self.folder))
        self.assertEqual(project.suggest(self.config, self.store, target), str(self.folder))
        self.assertEqual(projects.origin(self.folder), plan["repo"])
        # Positive control: the same folder without that remote is no clone of the card's repository.
        self.git.run("remote", "remove", "dotbridge")
        self.assertEqual(project.remote_of(self.folder, plan["repo"]), (None, None))
        with self.assertRaisesRegex(ValueError, "origin"):
            project.workspace(self.config, self.store, target, str(self.folder))

    def test_a_project_with_no_remote_gets_origin_and_takes_its_card_back(self):
        self.archive_fixture()
        self.git.run("init", "-b", "main")
        self.git.run("add", ".")
        self.git.run("commit", "-m", "initial")
        plan = self.preview_folder("new")
        self.assertEqual(plan["remote"], "origin")     # there is no origin of the user's to keep
        self.assertIn("Add remote origin: " + plan["repo"], plan["steps"])
        self.confirm_folder(plan)
        self.assertEqual(self.git.text("remote").split(), ["origin"])
        self.assertEqual(self.git.text("rev-parse", "--abbrev-ref", "@{upstream}"), "origin/main")
        target = dict(repo=plan["repo"], branch="main", commit=self.git.text("rev-parse", "HEAD"))
        self.assertEqual(project.workspace(self.config, self.store, target, str(self.folder)), str(self.folder))
        self.assertEqual(project.suggest(self.config, self.store, target), str(self.folder))
        self.assertEqual(projects.origin(self.folder), plan["repo"])

    def test_forced_secret_and_size_scan(self):
        self.archive_fixture()
        self.git.run("init", "-b", "main")
        (self.folder / ".gitignore").write_text(".env\n")
        (self.folder / ".env").write_text("private")
        self.git.run("add", "-f", ".env")
        (self.folder / "tree.txt").write_text("-----BEGIN PRIVATE KEY-----")
        hits = self.preview_folder("new")["scan"]["hits"]
        self.assertTrue(any(".env" in h for h in hits))
        self.assertTrue(any("tree.txt" in h for h in hits))
        with patch.object(project_archive, "FILE_LIMIT", 3), patch.object(project_archive, "TOTAL_LIMIT", 10):
            hits = self.preview_folder("new")["scan"]["hits"]
            self.assertTrue(any("50 MiB" in h for h in hits))
            self.assertTrue(any("1 GiB" in h for h in hits))
        self.assertEqual(self.git.text("ls-files"), ".env")
        self.push.assert_not_called()

    def test_folder_choice_new_retry_and_dirty(self):
        self.archive_fixture()
        before = self.store.read()
        api = webui.Api(self.config, self.store)
        choice = api.client_device_card_preview("Notebook", self.sections, str(self.folder))
        self.assertEqual(choice["options"], ["new", "shared", "existing"])
        self.assertTrue(choice["needs_choice"])
        self.assertEqual(choice["code"], "needs_choice")
        self.assertEqual(self.store.read(), before)
        self.assertFalse(self.calls)
        self.assertEqual([f.name for f in self.folder.iterdir()], ["tree.txt"])
        (self.folder / ".env.local").write_text("secret")
        plan = self.preview_folder("new")
        self.assertEqual(plan["repo"], "Fern/garden-2")
        self.assertTrue(plan["init"] and plan["private"] and plan["ignore"])
        self.assertFalse((self.folder / ".git").exists())
        self.assertEqual(plan["files_count"], 2)
        with patch.object(project_archive, "_push", side_effect=RuntimeError):
            with self.assertRaisesRegex(ValueError, "推送失败"):
                self.confirm_folder(plan)
        retry = self.preview_folder()
        self.assertFalse(retry["init"] or retry["commit_message"])
        self.confirm_folder(retry)
        self.assertEqual(self.created, ["Fern/garden-2"])
        self.assertNotIn(".env", self.git.text("ls-files"))
        self.assertEqual(projects.listing(self.store)[0]["added_by"], "handoff")
        self.assertFalse(self.preview_folder()["push"])
        (self.folder / "more.txt").write_text("new")
        dirty = self.preview_folder()
        self.assertTrue(dirty["commit_message"])
        self.confirm_folder(dirty)
        self.assertEqual(self.git.text("status", "--porcelain"), "")
        self.git.run("checkout", "--detach")
        detached = self.preview_folder()
        self.assertTrue(detached["branch"].startswith("handoff/"))
        self.confirm_folder(detached)
        self.assertEqual(self.git.text("branch", "--show-current"), detached["branch"])

    def test_folder_orphan_modes_and_isolation(self):
        self.archive_fixture()
        for mode, repo, branch in [("shared", None, "projects/garden"),
                                   ("existing", "Fern/library", "dotbridge/garden")]:
            with self.subTest(mode=mode):
                self.folder = self.root / mode / "garden"
                self.folder.mkdir(parents=True)
                git = project.Git(self.folder, create_hooks=False)
                git.run("init", "-b", "main")
                (self.folder / "doc").write_text("initial")
                git.run("add", ".")
                git.run("commit", "-m", "initial")
                initial = git.text("rev-parse", "HEAD")
                self.assertTrue(self.preview_folder()["needs_choice"])
                self.private = False
                with self.assertRaises(ValueError):
                    self.preview_folder(mode, repo)
                self.private = True
                self.tips[branch] = initial
                plan = self.preview_folder(mode, repo)
                self.assertEqual(plan["branch"], branch + "-2")
                self.confirm_folder(plan)
                self.assertEqual(git.text("rev-parse", "main"), initial)
                self.assertEqual(len(git.text("rev-list", "HEAD").splitlines()), 1)
                self.assertEqual(self.tips[branch + "-2"], git.text("rev-parse", "HEAD"))
                self.assertFalse(self.created)
        with patch.object(git, "run") as run:
            send.fetch_delivery(git, "main")
            run.assert_called_once_with("fetch", "--refmap=", "origin", "+refs/heads/main:refs/remotes/origin/main")

    def test_folder_scan_stale_and_history(self):
        self.archive_fixture()
        (self.folder / ".gitignore").write_text("mine\n")
        plan = self.preview_folder("new")
        (self.folder / ".env").write_text("private")
        with self.assertRaises(ValueError):
            self.confirm_folder(plan)
        blocked = self.preview_folder("new")
        self.assertTrue(blocked["blocked"])
        self.assertEqual(blocked["code"], "scan_blocked")
        self.assertFalse((self.folder / ".git").exists())
        self.assertFalse(self.created)
        self.git.run("init", "-b", "main")
        self.git.run("add", ".")
        self.git.run("commit", "-m", "initial")
        self.git.run("rm", ".env")
        self.git.run("commit", "-m", "remove")
        self.assertTrue(self.preview_folder("new")["blocked"])
        self.push.assert_not_called()

    def test_memo_project_registry_and_sidebar(self):
        api = webui.Api(self.config, self.store)
        folder = self.root / "Garden"
        folder.mkdir()
        plan = api.client_project_add(str(folder))
        row = api.client_project_add(str(folder), plan["preview_hash"], True)["project"]
        me = self.me["id"]
        self.assertTrue(api.open_device_chat(me)["ok"])
        self.assertTrue(api.client_devices_send(dict(self.values, to=me, body="memo", project_id=row["id"]))["ok"])
        self.assertTrue(api.client_devices_send(dict(self.values, to=me, files=[str(self.source)], project_id=row["id"]))["ok"])
        self.assertEqual(api.client_device_project_get(me)["project_id"], row["id"])
        self.assertEqual(len(api.client_devices_messages(me, "Garden")["messages"]), 2)
        self.assertEqual(api.client_devices_messages(me, "none")["messages"], [])
        self.assertEqual(api.client_devices_messages(self.peer["id"])["messages"], [])
        first = api.client_devices_status()["devices"][0]
        self.assertEqual((first["id"], first["last_preview"], first["unread"]), (me, self.source.name, 0))
        self.assertEqual(transfers.destination(self.store, self.store.read()["devices"], me, projects.tag(row)),
                         self.root / "文件/Garden")
        for bad in (dict(name="x", repo=None, other=True), dict(name="x"*101, repo=None), dict(name="x", repo="../a")):
            with self.assertRaises(ValueError):
                projects.validate(bad)
        self.assertTrue(api.client_project_remove(row["id"])["ok"])
        self.assertTrue(folder.is_dir())
        self.assertIsNone(api.client_device_project_get(me)["project_id"])

    def test_cli_rechecks_and_sheet(self):
        head = "e"*40
        runs = []

        def gh(args):
            runs.append(args[2])
            if "/compare/" in args[2]:
                return json.dumps(dict(status="ahead", merge_base_commit=dict(sha=self.project["commit"])))
            return json.dumps(dict(ref="refs/heads/feature/work", object=dict(type="commit", sha=head)))

        def cli(*args):
            output = io.StringIO()
            with redirect_stdout(output), patch("sys.stdin", io.StringIO(json.dumps(self.sections))), \
                    patch.object(mail.remote, "current", return_value=self.snap), patch.object(devices, "sync"):
                main.main([*args, "--json"], config=self.config, store=self.store, gh_runner=gh)
            return json.loads(output.getvalue())

        args = ["send", "--device", "Notebook", "--body-stdin", "--file", str(self.source)]
        self.assertFalse(cli(*args[:2], "unknown", *args[3:])["ok"])
        preview = cli(*args)
        self.assertEqual(preview["files"][0]["size"], 5)
        self.source.write_bytes(b"other")
        self.assertFalse(cli("send", "--confirm", preview["preview_hash"])["ok"])
        rejected = cli("handoff", "--to", "Notebook", "--stdin", "--repo", "Fern/sample",
                       "--branch", "feature/work", "--commit", "f"*40)
        self.assertIn("Push it first", rejected["error"])
        preview = cli("handoff", "--to", "Notebook", "--stdin", "--repo", "Fern/sample",
                      "--branch", "feature/work", "--commit", "c"*40)
        self.assertEqual(preview["card"], self.card)
        confirm = ["handoff", "--confirm", preview["preview_hash"]]
        self.assertFalse(cli("send", *confirm[1:])["ok"])
        with patch.object(project, "check", side_effect=ValueError(project.UNPUSHED)):
            self.assertFalse(cli(*confirm)["ok"])
        result = cli(*confirm)
        self.assertEqual(cli("send-status", result["task_id"])["status"], "queued")
        self.assertFalse(cli(*confirm)["ok"])
        self.assertGreaterEqual(sum("/compare/" in r for r in runs), 3)
        self.assertEqual(project.check({}, "Fern/sample", "feature/work", head, gh)["commit"], head)
        with self.assertRaisesRegex(ValueError, project.UNPUSHED):
            project.check({}, "Fern/sample", "feature/work", "f"*40, gh)
        folder = project.workspace({}, self.store, self.project)
        self.assertEqual(Path(folder), self.root / "项目" / "sample")
        item = dict(repo=self.repo["key"], filename="note.md", fingerprint="abc", raw="check tests",
                    parsed={"body": "check tests"},
                    pinned=self.snap.pin, id="d"*64, card=self.card, to=self.repo["me"])
        plan = dict(language="en", me=item["to"], raw=item["raw"], analysis=None, id=item["id"],
                    pin=item["pinned"], card=self.card, workspace=folder)
        sheet = handoff.write_device_handoff(self.store, item, plan).read_text(encoding="utf-8")
        for part in (folder, "Continue from here", "handoff --to DEVICE --stdin --continues " + item["id"],
                     "handoff --confirm", "send-status", "c"*40):
            self.assertIn(part, sheet)

    def test_card_schema_and_paste(self):
        api = webui.Api(self.config, self.store)
        for change in (dict(extra=True), dict(done="no"), dict(notes=[False]), dict(from_ai="x"*101),
                       dict(next=[" "]), dict(done=["x"]*21), dict(notes=["x"*501]), dict(continues="e"*63),
                       dict(done=["a"*500]*20, notes=["b"*500]*5), dict(commit="a"*7), dict(branch="bad..ref")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                project.parse_card(dict(self.card, **change))
        for key in self.card.keys() - {"from_ai"}:
            with self.assertRaises(ValueError):
                project.parse_card({k: v for k, v in self.card.items() if k != key})
        self.assertFalse(api.client_device_card_preview("Notebook", dict(self.sections, unknown=True))["ok"])
        with patch.object(project, "check") as check, patch.object(devices, "sync"), \
                patch.object(mail.remote, "current", return_value=self.snap):
            preview = api.client_device_card_preview(self.peer["id"], json.dumps(self.card))
            self.assertEqual(preview["card"], self.card)
            token = preview["preview_hash"]
            self.assertFalse(api.client_device_card_confirm("0"*64)["ok"])
            result = api.client_device_card_confirm(token)
            self.assertEqual(check.call_count, 2)
            self.assertFalse(api.client_device_card_confirm(token)["ok"])
            envelope = self.store.read()["outbox"][result["task_id"]]["envelope"]
            p.verify(self.me["public"], "letter", envelope)
            with self.assertRaises(ValueError):
                p.verify(self.me["public"], "letter", dict(envelope, card=dict(self.card, from_ai="Other")))
        self.assertFalse(hasattr(api, "client_device_handoff_instructions"))
        text = handoff.card_instructions("en", self.store.read()["devices"])
        for part in (sys.executable, str(Path(main.__file__).resolve()), "Notebook", "handoff --to DEVICE --stdin",
                     "handoff --confirm", "send-status", *self.sections):
            self.assertIn(part, text)

    def test_card_continues_again_with_a_record_each_time_and_no_receipt(self):
        api = webui.Api(self.config, self.store)
        messages = {}
        for index, (sender, recipient) in enumerate([(self.peer, self.me), (self.me, self.peer), (self.peer, self.me)]):
            card = dict(self.card, from_ai="AI" + str(index))
            if index:
                card["continues"] = item["id"]
            row = {"from": sender["id"], "to": recipient["id"], "seq": index+1, "at": p.now(), "body": "", "card": card}
            raw = p.canonical(p.sign(p.load_seed(self.store, sender), "letter", row))
            item = mail.original(self.config, self.repo, self.snap, mail.filename(row), (0, 0, "a"*40), raw)
            messages[item["id"]] = item
        with self.store.edit() as state:
            state["devices"]["messages"] = messages
            state["devices"]["limit"] = self.config["max_letter_bytes"]
        rows = mail.messages(self.store, self.peer["id"])["messages"]
        self.assertEqual([r["card_state"] for r in rows], ["pending", "sent", "pending"])
        self.assertEqual([(r["device"], r["from_ai"]) for r in rows[2]["chain"]],
                         [("Notebook", "AI0"), ("Desk", "AI1")])
        folder = self.root / "linked" / "renamed"
        self.config["repos"].append(dict(workdir=str(folder), scope="bridge"))
        folder.mkdir(parents=True)
        with patch.object(project, "Git") as git, \
                patch.object(handoff, "available_targets", return_value=["codex"]), \
                patch.object(api, "_available_targets", return_value=["codex"]), \
                patch.object(project.groupadmin, "check_workdir", return_value=folder) as match, \
                patch.object(mail.remote, "current", return_value=self.snap), patch.object(mail, "check_original"), \
                patch.object(hooks, "reconcile") as update_rules, \
                patch.object(project, "check"), patch.object(project, "checkout") as checkout, \
                patch.object(mail, "check_handoff"), patch.object(handoff, "_open_target") as opened:
            git.return_value.text.return_value = "https://github.com/Fern/wrong.git"
            self.assertEqual(api.client_device_card_continue_options(item["id"])["workspace"],
                             str(self.root / "项目" / "sample"))
            git.return_value.text.return_value = "https://github.com/Fern/sample.git"
            options = api.client_device_card_continue_options(item["id"])
            self.assertEqual(options["workspace"], str(folder))
            match.assert_called_with(folder, "Fern/sample", remote="origin")
            # The TargetView of every handoff: no API is set up here, and "manual" is gone.
            self.assertEqual([o["id"] for o in options["targets"]["options"]], ["codex", "file", "clipboard"])
            key = self.store.key("devices", item["id"])
            for count, target in enumerate(("file", "codex"), 1):
                args = item["id"], target, str(folder)
                preview = api.client_device_card_continue(*args)
                self.assertTrue(preview["ok"], preview)
                self.assertEqual(checkout.call_count, count - 1)
                self.assertFalse(api.client_device_card_continue(*args, preview["preview_hash"], False)["ok"])
                result = api.client_device_card_continue(*args, preview["preview_hash"], True)
                self.assertTrue(result["ok"], result)
                # Continuing is not reading, with an AI opened either: no receipt is queued, the card stays unread.
                self.assertFalse(result["queued"] or result["read"])
                self.assertEqual(self.store.read()["outbox"], {})
                self.assertFalse(self.store.read()["devices"]["messages"][item["id"]]["read"])
                records = self.store.read()["handoffs"][key]
                self.assertEqual(len(records), count)
                self.assertEqual((records[-1]["target"], records[-1]["workspace"]), (target, str(folder)))
                last = mail.messages(self.store, self.peer["id"])["messages"][-1]
                self.assertEqual((last["card_state"], last["continued_by"]), ("continued", target))
                self.assertTrue(last["continued_at"] and last["handoff_ready"])
                self.assertEqual(len(last["handoffs"]), count)
                # Still offered: it can be continued again, elsewhere.
                self.assertTrue(api.client_device_card_continue_options(item["id"])["ok"])
            note = handoff.note_path(self.store, records[-1]["note"]).read_text(encoding="utf-8")
            self.assertIn("--continues " + item["id"], note)
            self.assertIn("check tests", note)
            self.assertRegex(note.partition("\n\n")[0], handoff._HANDED_BEFORE)   # continued before: it says so first
            self.assertIn(handoff.target_label("file", "en"), note.partition("\n\n")[0])
            self.assertEqual(update_rules.call_count, 2)
            # Its CLAUDE.local.md (when the user has turned it on) is the hooks module's: the folder may get one now.
            update_rules.assert_called_with(self.store.data.parent, self.config, self.store.data, add=[str(folder)])
            checkout.assert_called_with(self.config, str(folder), self.project)
            first, second = opened.call_args_list
            self.assertEqual(first.args, (str(handoff.note_path(self.store, records[0]["note"]).parent),))
            self.assertTrue(second.args[0].startswith("codex://new?") and "&path=" in second.args[0])

    def test_dirty_stop_and_exact_checkout(self):
        with patch.object(project, "Git") as constructor, \
                patch.object(project, "remote_of", return_value=("origin", "Fern/sample")) as remote:
            git = constructor.return_value
            git.text.side_effect = ["main", "?? untracked"]
            with self.assertRaisesRegex(ValueError, "未提交"):
                project.checkout(self.config, self.root, self.project)
            git.fetch.assert_not_called()
            git.run.assert_not_called()
            git.text.side_effect = ["main", "", "", "c"*40, "handoff-ccccccc"]
            git.run.return_value.returncode = 1
            project.checkout(self.config, self.root, self.project)
            remote.assert_called_once_with(self.root, "Fern/sample")
            git.fetch.assert_called_once_with("feature/work")
            git.is_ancestor.assert_called_once_with("c"*40, "refs/remotes/origin/feature/work")
            git.run.assert_called_with("checkout", "--no-overwrite-ignore", "-b", "handoff-ccccccc", "c"*40)

    def test_a_card_continued_in_a_folder_before_goes_again_there_with_the_work_on_it(self):
        self.archive_fixture()
        self.git.run("init", "-b", "main")
        self.git.run("add", ".")
        self.git.run("commit", "-m", "initial")
        sha = self.git.text("rev-parse", "HEAD")
        card = dict(repo="Fern/garden", branch="main", commit=sha)
        self.git.run("checkout", "-b", "handoff-" + sha[:7])
        # What the AI it went to did: a change not committed, a new file, then a commit on the card's branch.
        (self.folder / "tree.txt").write_text("pruned")
        (self.folder / "notes.txt").write_text("next")
        before = self.git.text("status", "--porcelain", "--untracked-files=all")
        project.checkout(self.config, self.folder, card)        # no remote here: nothing is fetched
        self.assertEqual(self.git.text("status", "--porcelain", "--untracked-files=all"), before)
        self.git.run("add", ".")
        self.git.run("commit", "-m", "pruned")
        project.checkout(self.config, self.folder, card)
        self.assertEqual(self.git.text("branch", "--show-current"), "handoff-" + sha[:7])
        self.assertEqual(self.git.text("rev-parse", "HEAD~1"), sha)
        # Positive control: the same work on another branch is checked as any folder, and a change stops it.
        self.git.run("checkout", "-b", "elsewhere")
        (self.folder / "tree.txt").write_text("cut")
        with self.assertRaisesRegex(ValueError, "未提交"):
            project.checkout(self.config, self.folder, card)

    def test_a_card_is_fetched_from_dot_bridges_own_remote_beside_the_users_origin(self):
        with patch.object(project, "Git") as constructor, \
                patch.object(project, "remote_of", return_value=("dotbridge", "Fern/sample")):
            git = constructor.return_value
            git.text.side_effect = ["main", "", "", "c"*40, "handoff-ccccccc"]
            git.run.return_value.returncode = 1
            project.checkout(self.config, self.root, self.project)
            git.fetch.assert_not_called()     # Git.fetch is origin's
            self.assertIn(call("fetch", "--refmap=", "https://github.com/Fern/sample.git",
                               "+refs/heads/feature/work:refs/remotes/dotbridge/feature/work"), git.run.call_args_list)
            git.is_ancestor.assert_called_once_with("c"*40, "refs/remotes/dotbridge/feature/work")
        with patch.object(project, "Git") as constructor, patch.object(project, "remote_of", return_value=(None, None)):
            constructor.return_value.text.side_effect = ["main", ""]
            with self.assertRaisesRegex(ValueError, "origin"):
                project.checkout(self.config, self.root, self.project)
            constructor.return_value.fetch.assert_not_called()

    def card_item(self):
        row = {"from": self.peer["id"], "to": self.me["id"], "seq": 1, "at": p.now(), "body": "", "card": self.card}
        raw = p.canonical(p.sign(p.load_seed(self.store, self.peer), "letter", row))
        item = mail.original(self.config, self.repo, self.snap, mail.filename(row), (0, 0, "a"*40), raw)
        with self.store.edit() as state:
            state["devices"]["messages"] = {item["id"]: item}
            state["devices"]["limit"] = self.config["max_letter_bytes"]
        return item

    def test_an_api_is_listed_for_cards_only_and_only_advises_without_local_paths(self):
        provider = "api-00112233"
        self.config["api_backends"] = {provider: dict(label="Review", provider="custom", format="openai",
                                                     model="m", models=["m"], base_url="https://api.example.invalid/v1")}
        host = dict(base_url="https://api.example.invalid/v1")
        self.enterContext(patch.object(handoff, "available_targets", return_value=["codex-cli"]))
        self.enterContext(patch.object(handoff.backends, "option", side_effect=lambda _, key: dict(available=key == provider)))
        self.enterContext(patch.object(handoff.apibackends, "status", return_value=host))
        view = handoff.targets(self.config, self.store.data, devices=True, cards=True)
        self.assertEqual([o["id"] for o in view["options"]], ["codex-cli", "file", "clipboard", provider])
        self.assertEqual({k: view["options"][-1][k] for k in ("kind", "folder", "host")},
                         dict(kind="api", folder="no", host="api.example.invalid"))
        self.assertEqual(view["options"][-1]["label"], "Review")
        self.assertNotEqual(view["suggested"], provider)
        for plain in (handoff.targets(self.config, self.store.data, devices=True),
                      handoff.targets(self.config, self.store.data)):
            self.assertNotIn(provider, [o["id"] for o in plain["options"]])
        item = self.card_item()
        api = webui.Api(self.config, self.store)
        with patch.object(mail.remote, "current", return_value=self.snap), patch.object(mail, "check_original"), \
                patch.object(mail, "check_handoff"), patch.object(project, "check") as check, \
                patch.object(project, "checkout") as checkout, patch.object(handoff, "_open_target") as opened, \
                patch.object(handoff.apibackends, "analyze", return_value={"response": "Review changes"}) as request:
            preview = api.client_device_card_continue(item["id"], provider, None)
            self.assertTrue(preview["ok"], preview)
            self.assertEqual((preview["host"], preview["workspace"]), ("api.example.invalid", None))
            result = api.client_device_card_continue(item["id"], provider, None, preview["preview_hash"], True)
            self.assertTrue(result["ok"], result)
            self.assertEqual((result["outcome"], result["response"], result["queued"]), ("advised", "Review changes", False))
            # Nothing is checked, checked out or opened for an API, and it is sent nothing local.
            check.assert_not_called()
            checkout.assert_not_called()
            opened.assert_not_called()
            sent = request.call_args.args[-1].decode("utf-8")
            self.assertIn("check tests", sent)
            # It is asked for next steps, as its prompt says, not for a summary.
            self.assertIn(handoff.t("device_plan", "en"), sent)
            self.assertNotIn(handoff.t("device_brief", "en"), sent)
            for local in (sys.executable, str(Path(main.__file__).resolve()), str(self.root), "handoff --to DEVICE"):
                self.assertNotIn(local, sent)
        record, = self.store.read()["handoffs"][self.store.key("devices", item["id"])]
        self.assertEqual((record["target"], record["outcome"], record["mode"]), (provider, "advised", "advice"))
        reply = handoff.note_path(self.store, record["note"]).read_text(encoding="utf-8")
        self.assertTrue(reply.startswith("# Advice from ") and "Review changes" in reply and "check tests" in reply)
        row, = mail.messages(self.store, self.peer["id"])["messages"]
        self.assertEqual(api.client_devices_messages(self.peer["id"])["messages"][0]["handoffs"][0]["label"], "Review")
        # Advice does not continue the card; it is still unread and can be continued.
        self.assertEqual((row["card_state"], row["read"], row["handoffs"][0]["outcome"]), ("pending", False, "advised"))
        self.assertEqual(self.store.read()["outbox"], {})

    def test_a_card_goes_to_an_api_an_ai_and_again_after_it_is_marked_as_read(self):
        provider = "api-1234abcd"
        self.config["api_backends"] = {provider: dict(label="Advice", provider="custom", format="openai",
                                                     model="m", models=["m"], base_url="https://api.example.invalid/v1")}
        item = self.card_item()
        key = self.store.key("devices", item["id"])
        api = webui.Api(self.config, self.store)
        folder = self.root / "linked" / "sample"
        folder.mkdir(parents=True)
        data = lambda: self.store.read()["devices"]
        state = lambda: mail.messages(self.store, self.peer["id"])["messages"][0]["card_state"]
        with patch.object(handoff, "available_targets", return_value=["codex"]), \
                patch.object(api, "_available_targets", return_value=["codex"]), \
                patch.object(handoff.backends, "option", side_effect=lambda _, k: dict(available=k == provider)), \
                patch.object(handoff.apibackends, "status", return_value=dict(base_url="https://api.example.invalid/v1")), \
                patch.object(handoff.apibackends, "analyze", return_value={"response": "Advice"}), \
                patch.object(project, "Git") as git, patch.object(project.groupadmin, "check_workdir", return_value=folder), \
                patch.object(mail.remote, "current", return_value=self.snap), patch.object(mail, "check_original"), \
                patch.object(hooks, "reconcile"), patch.object(project, "check"), \
                patch.object(project, "checkout") as checkout, patch.object(mail, "check_handoff"), \
                patch.object(handoff, "_open_target") as opened, patch.object(handoff, "_copy_text") as copied:
            git.return_value.text.return_value = "https://github.com/Fern/sample.git"

            def go(target):
                ws = None if target == provider else str(folder)
                preview = api.client_device_card_continue(item["id"], target, ws)
                self.assertTrue(preview["ok"], preview)
                result = api.client_device_card_continue(item["id"], target, ws, preview["preview_hash"], True)
                return result["outcome"], state()
            steps = [go(provider), go("codex")]
            self.assertTrue(mail.queue_receipt(self.store, item["id"])["queued"])
            steps.append(go("file"))                                 # its receipt is on its way
            with self.store.edit() as saved:                         # the receipt went out
                saved["outbox"] = {}
                saved["devices"]["messages"][item["id"]]["read"] = True
            self.assertTrue(mail.messages(self.store, self.peer["id"])["messages"][0]["handoff_ready"])
            steps.append(go("clipboard"))
            self.assertEqual(steps, [("advised", "pending"), ("prefilled", "continued"), ("folder", "continued"),
                                     ("clipboard", "continued")])
            self.assertEqual(checkout.call_count, 3)                  # not for the API
            self.assertEqual(copied.call_count, 1)
            self.assertEqual([r["outcome"] for r in self.store.read()["handoffs"][key]],
                             ["advised", "prefilled", "folder", "clipboard"])
            ai, opened_folder = [c.args[0] for c in opened.call_args_list]
            self.assertTrue(ai.startswith("codex://new?") and handoff.quote(str(folder), safe="") in ai)
            self.assertTrue(opened_folder.startswith(str(self.store.data / "handoff")))   # file: its own folder
            self.assertEqual(self.store.read()["outbox"], {})

    def test_a_card_continued_by_the_previous_version_is_still_continued_and_can_go_again(self):
        from swall import migration
        item = self.card_item()
        asked = "e" * 64
        with self.store.edit() as state:
            state["card_history"] = {item["id"]: dict(card_state="continued", continued_at="2026-01-02T03:04:05Z",
                                                      continued_by="codex"),
                                     asked: dict(card_state="continued", continued_by="api-openai")}
            state["last_card_target"] = "codex"
        migration.migrate_handoffs(self.store, [])
        state = self.store.read()
        self.assertNotIn("card_history", state)
        self.assertNotIn("last_card_target", state)
        record, = state["handoffs"][self.store.key("devices", item["id"])]
        self.assertEqual((record["outcome"], record["target"], record["at"]),
                         ("legacy", "codex", p.timestamp("2026-01-02T03:04:05Z")))
        # One an API answered was not continued by it: advice, as an API gives now.
        record, = state["handoffs"][self.store.key("devices", asked)]
        self.assertEqual((record["outcome"], record["mode"], record["target"]), ("advised", "advice", "api-openai"))
        before = self.store.path.read_bytes()
        migration.migrate_handoffs(self.store, [])
        self.assertEqual(self.store.path.read_bytes(), before)
        row, = mail.messages(self.store, self.peer["id"])["messages"]
        self.assertEqual((row["card_state"], row["continued_by"], row["handoff_ready"]), ("continued", "codex", True))
        self.assertEqual(row["handoffs"][0]["label"], handoff.target_label("codex"))

    def test_a_read_device_message_can_be_handed_off_before_or_never(self):
        message = self.incoming()[:-2]
        with self.store.edit() as state:
            state["devices"]["messages"][message]["read"] = True
            state["devices"]["limit"] = self.config["max_letter_bytes"]
        row, = mail.messages(self.store, self.peer["id"])["messages"]
        self.assertTrue(row["handoff_ready"])                # read and never handed off: marked by mistake, perhaps
        with self.store.edit() as state:
            state["handoffs"] = {self.store.key("devices", message): [dict(
                id="r", at=1.0, target="file", mode="folder", workspace=None, note=None, token=None, outcome="folder",
                session=None, claimed_at=None)]}
        row, = mail.messages(self.store, self.peer["id"])["messages"]
        self.assertTrue(row["handoff_ready"])
        data = self.store.read()["devices"]
        with patch.object(mail, "check_original"):
            plan, _ = mail.plan(self.config, self.store, data, self.snap, "handoff", dict(id=message, target="file"))
            self.assertEqual((plan["target"], plan["workspace_state"]), ("file", "missing"))
            with self.assertRaises(ValueError):                # marking it as read again is refused
                mail.queue_receipt(self.store, message)

    def test_after_an_upgrade_a_read_message_handed_off_before_is_analysed_again_and_one_only_read_is_not(self):
        self.config.update(max_analyses_per_scan=5, claude_path=sys.executable)
        confirm_backend(self.config, self.store.data)
        old = {k: v for k, v in VALID.items() if k != "differs"}
        # The order they came in; the unread one is the newest.
        rows = {"current": (SCHEMA_VERSION, VALID, True), "handed": (SCHEMA_VERSION - 1, old, True),
                "read": (SCHEMA_VERSION - 1, old, True), "unread": (SCHEMA_VERSION - 1, old, False)}
        fresh, saved = {}, {}
        for seq, (name, (version, report, read)) in enumerate(rows.items(), 1):
            fresh[name] = {"id": name, "from": self.peer["id"], "to": self.me["id"], "at": p.now(), "seq": seq, "body": name,
                           "raw": "Notebook → Desk\n\n" + name, "parsed": {"body": name}, "read": read}
            saved[name] = dict(fresh[name], analysis_version=version, analysis_language="en", analysis_me=self.me["id"],
                               analysis_backend="claude", analysis=report, analysis_error=None, analysis_pending=False)
        with self.store.edit() as state:
            state["devices"]["messages"] = saved
            state["handoffs"] = {self.store.key("devices", name): [dict(
                id="r", at=1.0, target="codex", mode="new", workspace=None, note=None, token=None, outcome="prefilled",
                session=None, claimed_at=None)] for name in ("current", "handed")}
        analyzer = Mock(return_value=(VALID, None))

        def sync(budget):
            messages = {name: dict(item) for name, item in fresh.items()}
            left = mail.review(self.config, self.store, self.store.read()["devices"], messages, analyzer, budget, lambda: None)
            with self.store.edit() as state:
                state["devices"]["messages"] = messages
            return left, {m["id"]: (m["analysis_state"], m["handoff_ready"])
                          for m in mail.messages(self.store, self.peer["id"])["messages"]}
        done = {"current": ("ready", True), "read": (None, False), "unread": ("ready", True)}
        self.assertEqual(sync(1), (0, dict(done, handed=("pending", False))))   # What waits to be read comes first.
        self.assertEqual([c.args[0] for c in analyzer.call_args_list], [fresh["unread"]["raw"]])
        self.assertEqual(sync(5), (4, dict(done, handed=("ready", True))))
        self.assertEqual(sync(5), (5, dict(done, handed=("ready", True))))      # Once each.
        self.assertEqual(analyzer.call_count, 2)

    def test_a_device_message_handed_off_goes_again_while_its_receipt_is_on_its_way(self):
        message = self.incoming()[:-2]
        with self.store.edit() as state:
            state["devices"]["limit"] = self.config["max_letter_bytes"]
        key = self.store.key("devices", message)
        args = lambda: (self.config, self.store, self.store.read()["devices"], self.snap)
        row = lambda: mail.messages(self.store, self.peer["id"])["messages"][0]

        def go(action, **values):
            plan, item = mail.plan(*args(), action, dict(values, id=message), preview=False)
            return mail.confirm(*args(), plan, item)
        with patch.object(mail, "check_original"), patch.object(mail, "check_handoff"), \
                patch.object(handoff, "_open_target") as opened:
            self.assertTrue(go("handoff", target="file")["ok"])
            self.assertEqual(self.store.read()["outbox"], {})
            # Handed off, then marked as read: while the receipt is on its way (or kept after a failure) it goes again.
            self.assertTrue(mail.queue_receipt(self.store, message)["queued"])
            for status in ("pending", "failed"):
                with self.store.edit() as state:
                    task, = state["outbox"].values()
                    task["status"] = status
                self.assertEqual((row()["receipt"], row()["handoff_ready"]), (status, True))
                result = go("handoff", target="file")
                self.assertTrue(result["ok"] and not result["queued"], result)
            self.assertEqual(len(self.store.read()["handoffs"][key]), 3)
            self.assertEqual(len(self.store.read()["outbox"]), 1)    # still only the one receipt
            self.assertEqual(opened.call_count, 3)
            with self.assertRaisesRegex(ValueError, "回执已在队列"):  # marking it as read again is what waits
                mail.queue_receipt(self.store, message)

    def test_a_device_messages_records_stay_while_the_message_does(self):
        item = self.card_item()
        old = dict(id="r", at=1.0, target="codex", mode="new", workspace=None, note=None, token=None,
                   outcome="prefilled", session=None, claimed_at=None)
        (self.store.data / "handoff").mkdir()
        with self.store.edit() as state:
            state["handoffs"] = {self.store.key("devices", item["id"]): [old], self.store.key("devices", "f" * 64): [old]}
        handoff.sweep(self.store)
        self.assertEqual(list(self.store.read()["handoffs"]), [self.store.key("devices", item["id"])])
        self.assertEqual(mail.messages(self.store, self.peer["id"])["messages"][0]["card_state"], "continued")

    def test_a_device_message_opens_in_its_tagged_project_never_in_the_data_folder(self):
        folder = self.root / "work" / "sample"
        folder.mkdir(parents=True)
        projects.register(self.store, folder, "user", "Fern/sample")
        inside = self.store.data / "inside"
        inside.mkdir()
        projects.register(self.store, inside, "user", "Fern/inside")
        key = self.incoming(tag=dict(name="sample", repo="Fern/sample"))
        item = self.store.read()["devices"]["messages"][key[:-2]]
        self.assertEqual(handoff.device_folder(self.store, item), (folder, "linked"))
        untagged = {k: v for k, v in item.items() if k != "project"}
        self.assertEqual(handoff.device_folder(self.store, untagged), (None, "missing"))
        self.assertEqual(handoff.device_folder(self.store, dict(item, project=dict(name="inside", repo="Fern/inside"))),
                         (None, "missing"))
        chosen = self.root / "chosen"
        chosen.mkdir()
        settings = dict(device_handoff_folder=str(chosen))
        self.assertEqual(handoff.device_folder(self.store, untagged, settings), (chosen, "linked"))
        self.assertEqual(handoff.device_folder(self.store, item, settings), (folder, "linked"))
        note = self.store.handoff_path(dict(item, repo="Fern/devices"))
        note.parent.mkdir(parents=True)
        note.write_text("note", encoding="utf-8")
        opener = Mock()
        for workspace in (None, self.store.data, inside):
            outcome = handoff.open_handoff(dict(kind="devices"), note, "codex", data=self.store.data,
                                           workspace=workspace, available=["codex"], opener=opener)
            self.assertEqual(outcome["code"], "no_workspace")
        opener.assert_not_called()

    def test_send_steps_name_the_card_command(self):
        for lang in ("zh", "en", "ja"):
            hint = handoff.send_steps(self.repo, lang)
            for part in ("handoff --to DEVICE --stdin", *self.sections):
                self.assertIn(part, hint)
