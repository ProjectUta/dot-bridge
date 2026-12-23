"""Direct handoff, working folders and note lifetime."""
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from swall import handoff, i18n, migration, send, webui
from swall.analyze import SCHEMA_VERSION
from swall.locations import reviewed_copy
from swall.state import Store
from tests.test_analyze import VALID
from tests.test_outbox import A, B, GROUP, OutboxFixture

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
        self.enterContext(patch.object(handoff, "ROOT", self.root / "install"))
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

    def test_only_antigravity_desktop_can_open_without_a_working_folder(self):
        inside = _clone(self.store.data / "groups" / "0a1b" / "repo" / "sub")
        for workspace in (None, self.store.data, inside, self.store.data / "handoff"):
            for target in AI_TARGETS:
                with self.subTest(target=target, workspace=workspace):
                    result, calls = self.open(target, workspace)
                    if target == "agy":
                        self.assertEqual(result["outcome"], "prefilled")
                        self.assertEqual(set(parse_qs(urlsplit(calls["opener"].call_args.args[0]).query)), {"prompt"})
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
        result, calls = self.open("codex", self.work)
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

    def test_a_project_in_the_installations_default_work_folder_can_be_handed_to(self):
        """Linking allows and suggests <installation>/work, so a handoff opens there; nowhere else in it."""
        root = self.root / "install"
        folders = {name: root / name for name in ("work/owner/project", "swall/project", "data/project", "workshop")}
        for folder in folders.values():
            (folder / ".git").mkdir(parents=True)
        project = folders.pop("work/owner/project").resolve()
        with patch.object(handoff, "ROOT", root):
            self.assertEqual(handoff.workspace_view(dict(self.repo, workdir=str(project)), root / "data", {}),
                             (project, "linked"))
            self.assertEqual(handoff.check_device_folder(str(project), root / "data"), project)
            for folder in (root, *folders.values()):
                with self.subTest(folder=folder):
                    self.assertEqual(handoff.workspace_view(dict(self.repo, workdir=str(folder)), root / "data", {}),
                                     (None, "invalid"))
            # Data kept inside the work folder stays out of reach.
            self.assertEqual(handoff.workspace_view(dict(self.repo, workdir=str(project)), project / "data", {}),
                             (None, "invalid"))


class NoteTests(unittest.TestCase):
    """T2: a handoff file names the reviewed copy by absolute path, never a relative .bridge/ path, and says that
    the AI asks first and writes no local path in a reply."""

    SAYS = {"zh": ("先问用户", "回信里不要写本机路径"), "en": ("First ask the user", "Do not put local paths"),
            "ja": ("最初にユーザーに", "ローカルのパス")}

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.clone = Path(temp.name) / "clones" / "team-chat"
        self.enterContext(patch.object(handoff, "ROOT", Path(temp.name) / "install"))
        self.repo = dict(github="example-org/team-chat", branch="main", me="Wren", path=str(self.clone), scope="bridge")
        self.item = dict(repo="example-org/team-chat", filename="20260101-0900-plan.md", fingerprint="f" * 64,
                         blob_id="b" * 40, pinned="a" * 40, parsed={"sender": "Fern"}, raw="See .bridge/inbox/x.md\n",
                         analysis_version=SCHEMA_VERSION, analysis=VALID)
        with self.store.edit() as state:
            state["repos"]["example-org/team-chat"] = dict(checked_sha="a" * 40, approved_sha="a" * 40)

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
                note, token = handoff.handoff_note(self.store, item, self.repo)
                key = self.store.item_key(item)
                single = note.read_text("utf-8")
                batch = handoff.write_merged_handoff(self.store, item["repo"], {key: single}, lang,
                                                       tokens={key: token}).read_text("utf-8")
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
                for text in (single, batch, device):
                    self.assertIn(i18n.t("mark_read_step", lang), text)
                    self.assertEqual(text.count("mark-read --id "), 1)

    def test_the_working_folder_caution_only_when_it_is_another_folder(self):
        i18n.save(self.store.data, "zh")
        item = dict(self.item, analysis_language="zh")
        caution = i18n.t("handoff_workdir_caution", "zh")
        self.assertIn(caution, handoff.write_handoff(self.store, item, self.repo).read_text("utf-8"))
        # An old whole-repository group working in its own clone: the letter named is in that very folder.
        _clone(self.clone)
        own = dict(self.repo, scope="repo")
        text = handoff.write_handoff(self.store, item, own).read_text("utf-8")
        self.assertIn(str(reviewed_copy(own) / "inbox" / self.item["filename"]), text)
        self.assertNotIn(caution, text)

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
        self.enterContext(patch.object(handoff, "ROOT", self.folder / "install"))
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
            raw = self.reader.blob(self.sha, f"{send.INBOX}/{item['filename']}").decode()
            self.store.put(dict(item, raw=raw))
        return key


class DirectTests(_Flow):
    def test_missing_saved_target_stops_single_and_batch(self):
        keys = [self.queue(A), self.queue(B)]
        webui.backends.update_setting(self.store.data, "handoff_target", "agy")
        for result in (self.api.handoff(keys[0]), self.api.handoff_many(keys)):
            self.assertFalse(result["ok"], result)
            self.assertEqual(result["code"], "target_missing")
        self.calls["opener"].assert_not_called()
        self.assertFalse(self.store.read()["outbox"])
        self.assertEqual(len(self.store.pending()), 2)

    def test_batch_includes_previously_handed_off_letters(self):
        a, b = self.queue(A), self.queue(B)
        with self.store.edit() as state:
            state["handoffs"] = {a: [dict(outcome="legacy", at=time.time())]}
        only = self.api.handoff_many([a])
        self.assertTrue(only["ok"])
        result = self.api.handoff_many([a, b])
        self.assertEqual((result["done"], result["failed"]), (2, []))
        self.assertEqual(self.calls["opener"].call_count, 2)
        self.assertFalse(self.store.read()["outbox"])

    def test_saved_target_can_receive_the_same_letter_again_until_confirmed(self):
        key = self.queue(B)
        self.api.set_handoff_default("claude-cli")
        result = self.api.handoff(key)
        self.assertFalse(result["queued"], result)
        self.assertEqual(self.calls["launcher"].call_args.args[1], self.work.resolve())
        self.assertTrue(self.api.handoff(key)["ok"])
        self.assertEqual(self.calls["launcher"].call_count, 2)
        self.assertEqual(len(self.store.pending()), 1)
        migration.migrate(self.store, self.config["repos"])
        self.assertNotIn("handoffs", self.message(B))
        self.assertTrue(self.message(B)["awaiting_read"])
        self.mark_sheet(key)
        self.assertTrue(self.drain())
        self.assertIn(b"- [x] Wren", self.remote.blob("main", f"{send.ARCHIVE}/{B}"))

    def test_missing_folder_and_manual_open_leave_it_available(self):
        key = self.queue(A)
        folder = self.repo["workdir"]
        self.repo["workdir"] = str(self.folder / "gone")
        self.assertFalse(self.api.handoff(key)["ok"])
        self.calls["opener"].assert_not_called()
        self.repo["workdir"] = folder
        for target in ("file", "clipboard"):
            self.api.set_handoff_default(target)
            self.assertTrue(self.api.handoff(key)["ok"])
            self.assertFalse(self.store.read()["outbox"])
        self.api.set_handoff_default(None)
        self.assertTrue(self.api.handoff(key)["ok"])
        self.assertTrue(self.calls["opener"].call_args.args[0].startswith("codex://"))

    def test_batch_queues_receipts_only_on_confirmation(self):
        keys = [self.queue(A), self.queue(B)]
        self.assertTrue(self.api.handoff_many(keys)["ok"])
        self.assertFalse(self.store.read()["outbox"])
        self.mark_sheet(keys[0])
        self.calls["opener"].assert_called_once()
        self.assertEqual(len(list(self.store.handoff_dir(GROUP).glob("batch-*.md"))), 1)
        self.assertEqual({r["queue_key"] for r in self.store.read()["outbox"].values()
                          if "undo_until" not in r}, set(keys))

    def test_failed_attempt_and_legacy_success_can_retry(self):
        key = self.queue(A)
        with self.store.edit() as state:
            state["handoffs"] = {key: [dict(id="old", outcome="legacy", at=1.0, target="codex", mode="new")]}
        self.assertTrue(self.message(A)["awaiting_read"])
        self.assertTrue(self.api.handoff(key)["ok"])
        self.calls["opener"].assert_called_once()
        with self.store.edit() as state:
            state["handoffs"][key] = [{"outcome": "failed"}]
        self.calls["opener"].side_effect = [OSError("failed"), None]
        self.assertFalse(self.api.handoff(key)["ok"])
        self.assertTrue(self.api.handoff(key)["ok"])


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
            return [self.api.client_preferences()["handoff_targets"], self.api.get_settings()["handoff_targets"],
                    self.api.get_state()["handoff_targets"],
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
                self.assertTrue(all("modes" not in o for o in view["options"]))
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
        handoff.add_records(self.store, [(self.key, dict(outcome="folder", at=old,
                                                        note=handoff.note_name(self.store, batch)))])
        self.assertEqual(handoff.sweep(self.store, now), [])
        self.assertEqual([p.exists() for p in (own, batch, loose, legacy)], [True, True, False, False])
        self.store.finish(self.item, "marked_read")
        handoff.sweep(self.store, now)
        self.assertEqual([p.exists() for p in (own, batch)], [False, False])
        self.assertNotIn(self.key, self.store.read().get("handoffs", {}))   # nothing newer for 90 days: records go
