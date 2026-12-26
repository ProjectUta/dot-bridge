from concurrent.futures import ThreadPoolExecutor
from datetime import date
from inspect import getfullargspec
from html.parser import HTMLParser
from urllib.parse import urlsplit
import re
import shutil
import subprocess
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import ANY, Mock, patch
# Load before tests fake sys.platform; on Windows a "darwin" import pulls in macOS-only _scproxy.
import urllib.request  # noqa: F401

from swall import health, verdict, webui
from swall.analyze import END, SCHEMA_VERSION, START
from swall.send import Preview, PreviewExpired
from swall.state import FileLock, Store
from tests.ui_css import sheet
from tests.i18n_node import page_element, prelude as i18n_prelude
from tests.test_analyze import VALID


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name))
        apps = patch("swall.tools.app_installed", side_effect=lambda backend: backend in self.apps)
        webui.backends.update_settings(self.store.data, {"ai_backend": "claude", "ai_config_backend": None})
        self.apps = {"claude", "codex", "agy"}
        def fake_cli(config, name):
            option = webui.backends.option(config, name)
            return dict(id=name, label=option["label"], ready=option["available"], version="1.0.0",
                        installed=option["available"], logged_in=option["available"])
        cli = patch.object(webui.setupapi, "cli_status", side_effect=fake_cli)
        cli.start()
        self.addCleanup(cli.stop)
        apps.start()
        self.addCleanup(apps.stop)
        self.repo = dict(name="chat", me="Me", path=tmp.name, branch="main", github="org/chat")
        self.config = {"repos": [self.repo, dict(self.repo, name="other", github="", me="Other")]}
        self.api = webui.Api(self.config, self.store)
        self.item = dict(repo="org/chat", filename="20260102-1024-问候.md", pinned="a" * 40,
                         fingerprint="f" * 64, blob_id="1" * 40, format_error=None,
                         analysis_version=SCHEMA_VERSION, analysis_language="zh", analysis=VALID, analysis_error=None,
                         raw="---\nfrom: Pal\nto: Me, Bo\ntype: 请求\n---\n正文\n## 已读确认\n- [ ] Me\n- [ ] Bo\n",
                         parsed={"sender": "Pal", "to": ["Me", "Bo"], "type": "请求"})
        self.key = self.store.item_key(self.item)
        self.store.put(self.item)
        with self.store.edit() as state:
            state["repos"] = {(r.get("github") or r["name"]): {"checked_sha": self.item["pinned"]} for r in self.config["repos"]}
            state["repos"][self.item["repo"]].update(
                scan_inputs={"me": "Me"}, inbox_oids={self.item["filename"]: self.item["blob_id"]})
        self.public_analysis = {k: v for k, v in VALID.items() if k not in ("translated_title", "translated_body")}

    def warning(self, group="org/chat", path="config.ini", sha=None, **fields):
        with self.store.edit() as state:
            state["repos"][group] = dict(last_sha=sha or "b" * 40, pending_warnings=[path],
                                         warning_authors={path: ["Git <git@local>"]}, **fields)

    def test_state_shape_body_selection_time_and_legacy_report(self):
        second = dict(self.item, filename="20260101-2359-昨天.md")
        older = dict(self.item, repo="other", filename="20251220-2222-过去.md")
        self.store.put(second)
        self.store.put(older)
        self.assertEqual(self.api.select(self.key), {"ok": True})
        with patch("swall.webui.date", wraps=date) as clock:
            clock.today.return_value = date(2026, 1, 2)
            state = self.api.get_state()
        self.assertEqual(set(state), {"me", "letter", "letters", "current", "warnings", "busy", "backend", "language",
                                      "handoff_targets", "mode"})
        self.assertEqual(state["current"], self.key)
        self.assertEqual(state["me"], "Me")
        self.assertFalse(state["busy"])
        self.assertEqual(state["warnings"], [])
        self.assertEqual([r["time"] for r in state["letters"]], ["12-20", "昨天", "10:24"])
        caption = state["letters"][-1]
        self.assertEqual(caption, {"key": self.key, "group": "org/chat", "label": "chat", "sender": "Pal", "title": "问候", "type": "请求",
                                   "time": "10:24", "departed": False, "format_error": None, "translated_title": None})
        self.assertEqual(state["letter"], {
            **{k: v for k, v in caption.items() if k != "time"},
            "repo": "org/chat", "filename": self.item["filename"], "commit": self.item["pinned"],
            "body": [{"type": "paragraph", "inlines": [{"text": "正文", "bold": False, "code": False}]}],
            "translated_body": None, "translation_status": "same", "translation_error": None,
            "can_reply_all": True, "analysis": self.public_analysis, "analysis_error": None, "analysis_backend_label": "Claude"})
        old = dict(self.item, analysis={"summary": "旧缓存"}, analysis_version=1)
        self.store.put(old)
        self.assertIsNone(self.api.get_state()["letter"]["analysis"])
        self.assertEqual(self.api.get_state()["letter"]["analysis_error"], "尚未分析")
        self.api.select(self.store.item_key(older))
        self.assertEqual(self.api.get_state()["me"], "Other")

    def test_language_settings_hide_old_analysis_and_localize_operations(self):
        self.assertEqual(self.api.get_settings()["languages"],
                         [{"id": "zh", "label": "中文"}, {"id": "en", "label": "English"},
                          {"id": "ja", "label": "日本語"}])
        for lang, label, notice, pending, invalid in (
                ("en", "English", "next scan", "Not yet analyzed", "Invalid interface language."),
                ("ja", "日本語", "次回のスキャン", "未分析", "表示言語が無効です。")):
            result = self.api.set_language(lang)
            self.assertTrue(result["ok"])
            self.assertIn(label, result["message"])
            self.assertIn(notice, result["message"])
            self.assertEqual(self.api.get_settings()["language"], lang)
            self.assertEqual(self.api.set_language([]), {"ok": False, "error": invalid})
            self.assertFalse(self.api.set_language("xx")["ok"])
            with self.api._write_lock:
                self.assertFalse(self.api.set_language("zh")["ok"])
            state = self.api.get_state()
            self.assertEqual(state["language"], lang)
            letter = state["letter"]
            self.assertIsNone(letter["analysis"])
            self.assertEqual(letter["analysis_error"], pending)
            self.assertEqual(letter["translation_status"], "pending")
            self.assertIsNone(letter["translation_error"])
            self.assertIsNone(letter["translated_body"])
            self.assertIsNone(letter["translated_title"])
            self.assertIsNone(state["letters"][0]["translated_title"])

    def test_translation_states_preserve_original_and_render_only_blocks(self):
        self.api.set_language("en")
        source = "原文"
        unsafe = "<script>example</script>"
        report = dict(VALID, translated_body="## Hello\n\n" + unsafe, translated_title=unsafe)
        item = dict(self.item, analysis_language="en", parsed=dict(self.item["parsed"], body=source))
        for fields, status in [
                ({"analysis": report}, "done"),
                ({"analysis": dict(report, translated_title="")}, "done"),
                ({"analysis": dict(report, translated_body="")}, "same"),
                ({"analysis": report, "analysis_language": "ja"}, "pending"),
                ({"analysis": None, "analysis_error": "Codex 分析超时，进程已终止"}, "error"),
                ({"analysis": report, "parsed": dict(item["parsed"], body="字" * 30001)}, "too_long"),
                ({"format_error": "第一行必须为 ---", "parsed": None}, "none")]:
            with self.subTest(status=status):
                self.store.put(dict(item, **fields))
                state = self.api.get_state()
                letter = state["letter"]
                title = (fields["analysis"]["translated_title"] or None) if status == "done" else None
                for caption in (letter, state["letters"][0]):
                    self.assertEqual(caption["title"], "问候")
                    self.assertEqual(caption["translated_title"], title)
                self.assertEqual(letter["translation_status"], status)
                if status == "done":
                    self.assertEqual(letter["body"], webui.richtext.parse(source))
                    self.assertEqual(letter["translated_body"], webui.richtext.parse(report["translated_body"]))
                    self.assertNotIn("translated_body", letter["analysis"])
                    self.assertNotIn("translated_title", letter["analysis"])
                else:
                    self.assertIsNone(letter["translated_body"])
                if status == "error":
                    self.assertIn("timed out", letter["translation_error"])
                    self.assertEqual(letter["analysis_error"], letter["translation_error"])
                else:
                    self.assertIsNone(letter["translation_error"])

    def test_unselected_titles_use_each_repository_reader_and_cache_version(self):
        self.api.set_language("en")
        self.api.select(self.key)
        for minute, reader, version in (("1025", "Other", SCHEMA_VERSION), ("1026", "Me", SCHEMA_VERSION),
                                        ("1027", "Other", SCHEMA_VERSION - 1)):
            self.store.put(dict(self.item, repo="other", filename=f"20260102-{minute}-回复-问候.md",
                                analysis=dict(VALID, translated_title="Greetings", translated_body="Hello"),
                                analysis_me=reader, analysis_version=version, analysis_language="en"))
        state = self.api.get_state()
        self.assertEqual(state["current"], self.key)
        self.assertEqual([row["translated_title"] for row in state["letters"]], [None, "Greetings", None, None])
        self.assertTrue(all(row["title"] == "问候" for row in state["letters"]))

    def test_key_validation_and_stale_queue(self):
        self.store.finish(self.item, "read_elsewhere")
        for key in (self.key, "", None, ["org/chat"], "../../state.json", "x" * 65537):
            for method in ("send", "mark_read", "ignore", "select", "open_letter"):
                with self.subTest(method=method, key_type=type(key)), patch.object(webui, "deliver") as deliver:
                    args = (key, "回复", False, True) if method == "send" else (key,)
                    self.assertFalse(getattr(self.api, method)(*args)["ok"])
                    deliver.assert_not_called()
        self.assertIsNone(self.api.get_state()["letter"])
        self.assertFalse(self.store.handoff_path(self.item).exists())

    def test_send_validates_inputs_without_constructing_a_preview(self):
        with patch.object(webui, "make_preview") as preview:
            for body, all_, mention in (("", False, True), (" \t\n", False, True), (True, False, True),
                                        ("a" * 20001, False, True), ("好", 1, True), ("好", False, "是")):
                self.assertFalse(self.api.send(self.key, body, all_, mention)["ok"])
            self.item["parsed"]["to"] = ["Me"]
            self.store.put(self.item)
            self.assertFalse(self.api.get_state()["letter"]["can_reply_all"])
            self.assertFalse(self.api.send(self.key, "正文", True, True)["ok"])
            preview.assert_not_called()

    def test_send_one_click_and_mark_read_message(self):
        preview = Preview("draft.md", "reply")
        with patch.object(webui, "make_preview", return_value=preview) as make, \
                patch.object(webui, "deliver", return_value="已发送给 Pal") as deliver:
            self.assertEqual(self.api.send(self.key, "正文", True, False), {"ok": True, "message": "已发送给 Pal"})
            make.assert_called_once_with(self.repo, self.item, "正文", True, False, store=self.store)
            deliver.assert_called_once_with(self.config, self.repo, self.store, self.item, preview, lang="zh")
            with patch.object(webui.outbox, "read_task", wraps=self.read_task):
                self.assertTrue(self.api.mark_read(self.key)["queued"])
            self.assertEqual(deliver.call_count, 1)

    def read_task(self, config, repo, store, item, key):
        return webui.outbox._task(repo, "read", item["filename"], item["pinned"], blob=item["blob_id"],
                                  fingerprint=item["fingerprint"], queue_key=key)

    def test_batch_rejects_invalid_lists_before_processing_any_key(self):
        invalid = (None, self.key, (self.key,), [], [self.key, ""], [self.key, []],
                   [self.key, self.key], [self.key, *map(str, range(50))])
        with patch.object(self.api, "_repo_item") as lookup:
            for keys in invalid:
                with self.subTest(keys=keys):
                    self.assertEqual(self.api.mark_read_many(keys), {"ok": False, "error": webui.t("bad_args", "zh")})
            lookup.assert_not_called()
        ref = {"group": "org/chat", "filename": self.item["filename"], "blob": None}
        with patch.object(self.api, "_handoff_plan") as plan:
            for refs in (None, ref, [], [ref, ref], [dict(ref, blob=1)], [dict(ref, extra=1)], [{"group": "org/chat"}],
                         [dict(ref, filename="x" * 1025)], [dict(ref, filename=str(i)) for i in range(51)]):
                with self.subTest(refs=refs):
                    self.assertEqual(self.api.handoff_preview(refs), {"ok": False, "error": webui.t("bad_args", "zh")})
            plan.assert_not_called()

    def hand(self, refs=None, target="file"):
        """The handoff dialog: preview, then confirm with target. Nothing is really opened."""
        refs = refs or [{"group": "org/chat", "filename": self.item["filename"], "blob": None}]
        preview = self.api.handoff_preview(refs)
        self.assertTrue(preview["ok"], preview)
        with patch.object(webui.handoff, "_open_target") as opener, \
                patch.object(webui.handoff, "_launch_cli") as launcher, patch.object(webui.handoff, "_copy_text"):
            result = self.api.handoff_confirm(preview["token"], target)
        return preview, result, opener, launcher

    def link_work(self):
        """A working folder for the group (outside the data folder, where its clone is in these tests)."""
        # The test's temp directory may itself be inside the source installation.
        self.enterContext(patch("swall.groupadmin.ROOT", self.store.data.resolve()))
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        folder = Path(work.name) / "chat"
        (folder / ".git").mkdir(parents=True)
        self.repo["workdir"] = str(folder)
        self.api = webui.Api(self.config, self.store)
        return folder.resolve()

    def same_letter_in_another_group(self):
        repo = dict(self.repo, github="another/chat", path=str(self.store.data / "another"))
        self.config["repos"].append(repo)
        self.api = webui.Api(self.config, self.store)
        other = dict(self.item, repo=webui.group_key(repo))
        self.store.put(other)
        with self.store.edit() as state:
            state["repos"][other["repo"]] = dict(checked_sha=other["pinned"], scan_inputs={"me": repo["me"]},
                                                 inbox_oids={other["filename"]: other["blob_id"]})
        return repo, other

    def test_mark_read_many_accepts_fifty_and_continues_after_delivery_error(self):
        other_repo, second = self.same_letter_in_another_group()
        self.api.set_language("en")
        missing = list(map(str, range(48)))
        with patch.object(webui.outbox, "read_task", side_effect=[OSError("disk busy"),
                self.read_task(self.config, other_repo, self.store, second, self.store.item_key(second))]) as prepare, \
                patch.object(self.api, "_refresh") as refresh:
            result = self.api.mark_read_many([self.key, *missing, self.store.item_key(second)])
        self.assertTrue(result["ok"])
        self.assertEqual(result["done"], 1)
        self.assertEqual(result["failed"], [
            {"key": self.key, "error": webui.t("technical_error", "en", detail="disk busy")},
            *({"key": key, "error": webui.t("stale", "en")} for key in missing)])
        self.assertEqual(result["message"], webui.t("batch_read_summary", "en", done=1, failed=49))
        self.assertEqual([c.args[-1] for c in prepare.call_args_list], [self.key, self.store.item_key(second)])
        refresh.assert_called_once_with(groups=[second["repo"]], kinds=["pending", "history"])

    def test_handoff_merges_complete_notes_in_request_order(self):
        second = dict(self.item, filename="20260102-1100-second.md", raw=self.item["raw"].replace("正文", "第二封"))
        self.store.put(second)
        refs = [{"group": "org/chat", "filename": item["filename"], "blob": None} for item in (second, self.item)]
        preview, result, opener, _ = self.hand(refs)
        self.assertTrue(result["ok"], result)
        path = Path(result["note_path"])
        self.assertEqual(path.parent, self.store.handoff_dir("org/chat").resolve())
        self.assertRegex(path.name, r"^batch-[0-9a-f]{24}\.md$")
        opener.assert_called_once_with(str(path.parent))
        merged = path.read_text("utf-8")
        self.assertTrue(merged.startswith(webui.t("batch_handoff_header", "zh", count=2)))
        self.assertEqual((merged.count(START), merged.count(END)), (2, 2))
        notes = [self.store.handoff_path(item).read_text("utf-8") for item in (second, self.item)]
        self.assertLess(merged.index(notes[0]), merged.index(notes[1]))
        state = self.store.read()
        keys = [self.store.item_key(item) for item in (second, self.item)]
        self.assertEqual((state["handled"], state["outbox"]), ({}, {}))   # not a read
        self.assertEqual({key: state["handoffs"][key][-1]["note"] for key in keys},
                         dict.fromkeys(keys, webui.handoff.note_name(self.store, path)))
        self.assertEqual({self.store.item_key(i) for i in self.store.pending()}, set(keys))

    def test_handoff_opens_each_group_once_and_isolates_open_failures(self):
        other_repo, other = self.same_letter_in_another_group()
        other_key = self.store.item_key(other)
        refs = [{"group": "org/chat", "filename": self.item["filename"], "blob": None},
                {"group": other["repo"], "filename": other["filename"], "blob": None}]
        preview = self.api.handoff_preview(refs)
        with patch.object(webui.handoff, "_open_target", side_effect=[OSError("open failed"), None]) as opener:
            result = self.api.handoff_confirm(preview["token"], "file")
        self.assertTrue(result["ok"], result)
        self.assertEqual([(r["outcome"], r.get("code")) for r in result["results"]],
                         [("failed", "open_failed"), ("folder", None)])
        folders = [Path(c.args[0]) for c in opener.call_args_list]
        self.assertEqual(folders, [self.store.handoff_dir(g).resolve() for g in ("org/chat", other["repo"])])
        state = self.store.read()
        self.assertEqual(state["handled"], {})
        self.assertEqual([state["handoffs"][k][-1]["outcome"] for k in (self.key, other_key)], ["failed", "folder"])

    def test_handoff_skips_unanalyzed_and_missing_blob_before_writing(self):
        pending = dict(self.item, filename="20260102-1100-pending.md", analysis=None)
        missing = dict(self.item, filename="20260102-1200-missing.md", blob_id=None)
        for item in (pending, missing):
            self.store.put(item)
        refs = [{"group": "org/chat", "filename": i["filename"], "blob": None} for i in (pending, missing, self.item)]
        with patch.object(webui.handoff, "handoff_note", wraps=webui.handoff.handoff_note) as write:
            preview, result, opener, _ = self.hand(refs)
        self.assertEqual([(b["filename"], b["error"]) for b in preview["blocked"]],
                         [(pending["filename"], webui.t("handoff_requires_analysis", "zh")),
                          (missing["filename"], webui.t("missing_oid", "zh"))])
        write.assert_called_once()
        self.assertEqual(write.call_args.args[1]["filename"], self.item["filename"])
        opener.assert_called_once()
        self.assertEqual([r["filename"] for r in result["results"]], [self.item["filename"]])
        self.assertEqual(len(self.store.pending()), 3)

    def test_restore_compares_body_and_both_switches_then_sends_exact_candidate(self):
        saved = Preview("saved.md", "上次的提交", ("原稿", True, False))
        with patch.object(webui, "make_preview", return_value=saved), patch.object(webui, "deliver") as deliver:
            for values in (("新稿", True, False), ("原稿", False, False), ("原稿", True, True)):
                result = self.api.send(self.key, *values)
                self.assertFalse(result["ok"])
                self.assertIn("已恢复到编辑框", result["error"])
                self.assertEqual(result["restored"], {"body": "原稿", "reply_all": True, "mention": False})
            deliver.assert_not_called()
            deliver.return_value = "已推送"
            self.assertTrue(self.api.send(self.key, *saved.restored_inputs)["ok"])
            deliver.assert_called_once_with(self.config, self.repo, self.store, self.item, saved, lang="zh")

    def test_expired_preview_or_delivery_error_is_returned_verbatim(self):
        for failure in ("make_preview", "deliver"):
            with self.subTest(failure=failure), patch.object(webui, "make_preview",
                    return_value=Preview("n", "t")) as make, patch.object(webui, "deliver") as deliver:
                (make if failure == "make_preview" else deliver).side_effect = PreviewExpired("原信有变化")
                self.assertEqual(self.api.send(self.key, "正文", False, True), {"ok": False, "error": "原信有变化"})
                if failure == "make_preview":
                    deliver.assert_not_called()
                self.assertEqual(self.store.pending(), [self.item])
                self.assertFalse(self.api.get_state()["busy"])

    def test_concurrent_writes_are_refused_while_polling_works(self):
        entered, resume = Event(), Event()
        def prepare(*args):
            entered.set()
            resume.wait(5)
            return self.read_task(*args)
        with patch.object(webui.outbox, "read_task", side_effect=prepare), ThreadPoolExecutor(max_workers=1) as pool:
            active = pool.submit(self.api.mark_read, self.key)
            try:
                self.assertTrue(entered.wait(3))
                self.assertTrue(self.api.get_state()["busy"])
                operations = ((self.api.send, (self.key, "正文", False, True)), (self.api.ack, ("org/chat", "b" * 40)),
                              (self.api.handoff_confirm, ("0" * 32, "file")), (self.api.set_handoff_default, ("file",)),
                              *((getattr(self.api, m), (self.key,)) for m in
                                ("ignore", "select", "mark_read", "open_letter")))
                for operation, args in operations:
                    self.assertEqual(operation(*args), {"ok": False, "error": "正在处理上一个操作"})
                self.assertEqual(self.api.close(), {"ok": True, "drawer_open": False})  # the windows do not wait
            finally:
                resume.set()
            self.assertTrue(active.result(timeout=3)["ok"])

    def test_ack_validates_live_full_sha_and_only_clears_the_requested_group(self):
        self.warning()
        self.warning("other")
        sha = "b" * 40
        for group, pin in (("unknown", sha), ("org/chat", sha[:12]), ("org/chat", "c" * 40), ("org/chat", None),
                           (["org/chat"], sha), ("g" * 32769, sha)):
            self.assertFalse(self.api.ack(group, pin)["ok"])
        state = self.api.get_state()
        self.assertEqual(state["warnings"][0]["files"], [{"path": "config.ini", "authors": ["Git <git@local>"],
                                                          "commits": [], "summary": "", "explain_status": "none"}])
        new_sha = sha[:12] + "c" * 28
        self.warning(sha=new_sha)
        self.assertFalse(self.api.ack("org/chat", sha)["ok"])
        # Ack must succeed immediately even while scan.lock is held.
        with FileLock(self.store.data / "scan.lock"):
            self.assertTrue(self.api.ack("org/chat", new_sha)["ok"])
        self.assertFalse(self.api.ack("org/chat", new_sha)["ok"])
        self.assertEqual([w["group"] for w in self.api.get_state()["warnings"]], ["other"])
        self.assertIsNone(self.api.get_state()["current"])  # queue item belongs to an earlier scan

    def test_lazy_detail_requires_current_repo_pin_and_exact_known_path(self):
        self.warning(path="--odd/path")
        args = ("org/chat", "b" * 40, "--odd/path")
        with patch.object(webui.changes, "file_detail", wraps=webui.changes.file_detail) as load:
            self.api.get_state()
            for bad in (("org/chat", args[1], "../../other"), ("other", args[1], args[2]),
                        ("org/chat", "c" * 40, args[2]), ("org/chat", args[1], []), ("org/chat", args[1], "a"*65537)):
                self.assertFalse(self.api.get_change(*bad)["ok"])
            load.assert_not_called()
            self.assertEqual(self.api.get_change(*args), {"explain_status": "none", "diff": None, "detail": "",
                                                          "diff_note": "旧版本告警，无法显示改动内容"})
        self.warning(path=webui.changes.FIRST_RUN)
        self.assertTrue(self.api.get_state()["warnings"][0]["first_run"])
        self.assertEqual(self.api.get_state()["warnings"][0]["files"], [])

    def test_warning_shows_its_range_and_each_files_commits(self):
        self.warning(warning_base="a" * 40,
                     warning_commits={"config.ini": [["c" * 40, "Git <git@local>"], ["d" * 40, None]]})
        warning = self.api.get_state()["warnings"][0]
        self.assertEqual((warning["base"], warning["sha"]), ("a" * 40, "b" * 40))
        self.assertEqual(warning["files"][0]["commits"], [{"sha": "c" * 40, "author": "Git <git@local>"},
                                                          {"sha": "d" * 40, "author": None}])
        self.warning(path=webui.changes.FIRST_RUN, warning_base="a" * 40)
        self.assertIsNone(self.api.get_state()["warnings"][0]["base"])

    def test_format_error_and_open_letter_only_uses_configured_github_url(self):
        self.assertFalse(self.api.open_letter(self.key)["ok"])
        broken = dict(self.item, format_error="信头错误", parsed=None, raw="<script>bad</script>", analysis=None)
        self.store.put(broken)
        self.assertEqual(self.api.get_state()["letter"]["body"], [{"type": "code", "text": broken["raw"]}])
        self.assertFalse(self.api.send(self.key, "回复", False, True)["ok"])
        self.assertFalse(self.api.mark_read(self.key)["ok"])
        with patch.object(webui.webbrowser, "open", return_value=True) as opener:
            self.assertTrue(self.api.open_letter(self.key)["ok"])
            opener.assert_called_once_with("https://github.com/org/chat/blob/main/.bridge/inbox/"
                                           "20260102-1024-%E9%97%AE%E5%80%99.md")
        self.assertFalse(self.hand()[1]["ok"])
        self.assertFalse(self.store.handoff_path(broken).exists())
        self.assertTrue(self.api.close()["ok"])
        self.assertEqual(len(self.store.pending()), 1)

    def test_only_local_none_allows_handoff_without_analysis(self):
        (self.store.data / "settings.json").unlink()
        item = dict(self.item, analysis=None, analysis_pending=True, analysis_backend="none", ai_backend="none")
        self.store.put(item)
        self.assertFalse(self.hand()[1]["ok"])
        webui.backends.update_settings(self.store.data, dict(ai_backend="none", ai_choice_pending=True))
        self.assertFalse(self.api.get_state()["letter"]["handoff_ready"])
        self.assertFalse(self.hand()[1]["ok"])
        self.assertTrue(self.api.client_set_backend("none", True)["ok"])
        for lang in ("zh", "en", "ja"):
            self.assertEqual(self.api.set_language(lang)["message"],
                             webui.t("language_saved", lang, label=webui.i18n.LANGS[lang]))
            notice = webui.t("no_ai_notice", lang)
            state = self.api.get_state()
            self.assertEqual(state["backend"]["label"], webui.t("no_ai", lang))
            self.assertEqual(state["letter"]["analysis_notice"], notice)
            self.assertIsNone(state["letter"]["analysis"])
            self.assertTrue(state["letter"]["handoff_ready"])
            _, result, _, _ = self.hand()
            self.assertTrue(result["ok"], result)
            text = Path(result["note_path"]).read_text("utf8")
            self.assertIn(notice, text.split("\n\n", 2)[:2])
            self.assertIn("verify-handoff --id ", text)
            self.assertNotIn(webui.t("analysis_title", lang), text)
        self.store.put(dict(item, format_error="bad"))
        self.assertFalse(self.hand()[1]["ok"])
        self.store.put(item)
        self.api._repos["org/chat"]["readonly"] = True
        self.assertFalse(self.hand()[1]["ok"])
        self.api._repos["org/chat"].pop("readonly")
        self.config["claude_path"] = sys.executable
        self.assertTrue(self.api.set_backend("claude")["ok"])
        self.assertFalse(self.hand()[1]["ok"])

    def test_handoff_requires_success_before_write_or_open(self):
        with patch.object(webui.handoff, "handoff_note") as write, patch.object(webui, "open_handoff") as launch:
            for lang in ("zh", "en", "ja"):
                webui.i18n.save(self.store.data, lang)
                for fields in ({"analysis": None, "analysis_pending": True}, {"analysis_error": "timeout"},
                               {"analysis_version": 1}, {"format_error": "broken"}):
                    with self.subTest(lang=lang, fields=fields):
                        self.store.put(dict(self.item, analysis_language=lang) | fields)
                        preview, result, _, _ = self.hand()
                        self.assertEqual(preview["blocked"][0]["error"], webui.t("handoff_requires_analysis", lang))
                        self.assertEqual((result["ok"], result["code"]), (False, "blocked"))
            write.assert_not_called()
            launch.assert_not_called()
        self.assertEqual(len(self.store.pending()), 1)

    def test_handoff_queues_no_receipt_even_with_a_reply_waiting(self):
        with self.store.edit() as state:
            state["plans"][self.key] = {"filename": "reply.md"}
        _, result, _, _ = self.hand()
        self.assertTrue(result["ok"], result)
        self.assertNotIn("queued", result)
        state = self.store.read()
        self.assertEqual((state["handled"], state["outbox"], state["notices"]), ({}, {}, []))

    def test_handoff_works_while_a_scan_runs_and_leaves_the_letter_where_it_was(self):
        # Handoff must succeed immediately even while scan.lock is held.
        with FileLock(self.store.data / "scan.lock"), patch.object(webui, "deliver") as mark:
            _, result, _, _ = self.hand()
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["results"][0]["outcome"], "folder")
            self.assertFalse(self.store.read()["outbox"])
            mark.assert_not_called()
        self.assertTrue(self.store.handoff_path(self.item).is_file())
        self.assertNotIn("handoff", self.api.get_state()["letter"])
        next_item = dict(self.item, filename="20260102-1200-信.md")
        self.store.put(next_item)
        self.assertEqual(self.api.get_state()["current"], self.key)   # still waiting: nothing moves on
        _, again, _, _ = self.hand(target="clipboard")
        self.assertTrue(again["ok"], again)
        self.assertEqual([r["outcome"] for r in self.store.read()["handoffs"][self.key]], ["folder", "clipboard"])
        self.assertEqual(len(self.api.get_state()["letters"]), 2)

    def test_switch_backend_keeps_cached_analysis_and_handoff_source(self):
        from urllib.parse import quote
        (self.store.data / "settings.json").unlink()
        self.config.update(codex_path=sys.executable, agy_path=str(self.store.data / "missing-agy"),
                           claude_path=str(self.store.data / "missing-claude"))
        self.assertFalse(self.api.set_backend([])["ok"])
        self.assertFalse(self.api.set_backend("agy")["ok"])
        self.assertFalse((self.store.data / "settings.json").exists())
        with self.api._write_lock:
            self.assertIn("上一个操作", self.api.set_backend("codex")["error"])
        self.assertEqual(self.api.set_backend("codex"), {"ok": True, "message": "已切换到 Codex，之后的分析都用它"})
        with patch.object(webui.backends, "command_prefix", wraps=webui.backends.command_prefix) as resolve:
            settings = webui.Api(self.config, self.store).get_settings()
            self.assertEqual({call.args[1] for call in resolve.call_args_list}, set(webui.backends.LABELS))
        self.assertEqual(settings["backend"], "codex")
        # Desktop-only tools explain why they cannot analyse. Only Codex and skipping are selectable.
        self.assertEqual([o["id"] for o in settings["options"] if o["available"]], ["codex", "none"])
        self.assertEqual([o["id"] for o in settings["options"] if not o["available"]], ["claude", "agy"])
        targets = settings["handoff_targets"]
        self.assertEqual(targets["suggested"], "codex")
        self.assertEqual([o["id"] for o in targets["options"]], ["claude", "codex", "agy", "codex-cli", "file", "clipboard"])
        state = self.api.get_state()
        self.assertEqual(state["backend"], {"id": "codex", "label": "Codex"})
        self.assertEqual(state["letter"]["analysis_backend_label"], "Claude")
        self.assertEqual(state["letter"]["analysis"], self.public_analysis)
        updated = dict(self.item, analysis_backend="agy")
        self.store.put(updated)
        work = self.link_work()
        self.assertEqual(self.api.get_state()["letter"]["analysis_backend_label"], "Antigravity")
        _, result, opener, _ = self.hand(target="codex")
        self.assertEqual(result["results"][0]["outcome"], "prefilled")
        self.assertIn("path=" + quote(str(work), safe=""), opener.call_args.args[0])
        self.assertEqual(self.store.read()["handoffs"][self.key][-1]["target"], "codex")

    def test_suggestion_follows_the_backend_until_a_default_is_saved(self):
        self.apps = {"codex"}
        self.config.update(claude_path=sys.executable, codex_path=sys.executable)

        def check(default, suggested, missing=None):
            view = self.api.get_settings()["handoff_targets"]
            self.assertEqual((view["default"], view["suggested"], view["default_missing"]), (default, suggested, missing))
            self.assertEqual(self.api.get_state()["handoff_targets"], view)

        check(None, "claude-cli")
        self.assertTrue(self.api.set_backend("codex")["ok"])
        check(None, "codex")
        self.assertTrue(self.api.set_handoff_default("codex")["ok"])
        self.assertTrue(self.api.set_backend("claude")["ok"])
        self.api = webui.Api(self.config, self.store)
        check("codex", "claude-cli")
        self.apps.clear()
        check(None, "claude-cli", "codex")   # gone from this device: said, never replaced by another

    def test_handoff_offers_what_this_device_has_and_never_replaces_a_lost_choice(self):
        self.apps = set()
        self.config.update(claude_path=sys.executable, codex_path=str(self.store.data / "missing-codex"),
                           agy_path=str(self.store.data / "missing-agy"))
        view = self.api.get_settings()["handoff_targets"]
        self.assertEqual([o["id"] for o in view["options"]], ["claude-cli", "file", "clipboard"])
        self.assertEqual(view["suggested"], "claude-cli")   # no desktop app: the CLI of the same AI
        self.assertEqual(self.api.get_state()["handoff_targets"], view)
        self.assertFalse(self.api.set_handoff_default("codex-cli")["ok"])
        self.assertFalse(self.api.set_handoff_default(["file"])["ok"])
        work = self.link_work()
        _, result, _, launcher = self.hand(target="claude-cli")
        self.assertEqual(result["results"][0]["outcome"], "started")
        self.assertEqual(launcher.call_args.args[1], work)
        self.config["claude_path"] = str(self.store.data / "missing-claude")
        view = self.api.get_settings()["handoff_targets"]
        self.assertEqual([o["id"] for o in view["options"]], ["file", "clipboard"])
        self.assertEqual(view["suggested"], "file")
        self.assertEqual(self.hand(target="claude-cli")[1]["code"], "target_missing")
        self.assertEqual(len(self.store.pending()), 1)
        # The saved choice no longer exists (an app was uninstalled): said, never replaced.
        webui.backends.update_setting(self.store.data, "handoff_target", "codex")
        self.config["claude_path"] = sys.executable
        view = self.api.get_settings()["handoff_targets"]
        self.assertEqual((view["default"], view["default_missing"], view["suggested"]), (None, "codex", "claude-cli"))

    def test_state_does_not_probe_installed_ais_on_every_poll(self):
        from swall import tools
        self.apps = {"codex"}
        with patch.object(tools, "app_installed", side_effect=lambda backend: backend in self.apps) as probe, \
                patch.object(webui.backends, "command_prefix", side_effect=ValueError("找不到")):
            for _ in range(3):
                self.assertEqual(self.api.get_state()["handoff_targets"]["suggested"], "codex")
            self.assertEqual(probe.call_count, 3)   # each app once: the next ones take what was found (swall.tools)
            self.api.get_settings()
            self.assertEqual(probe.call_count, 6)   # the settings look again

    def test_ignore_advances_to_next_in_chronological_order(self):
        for hour in ("0800", "1200"):
            self.store.put(dict(self.item, filename=f"20260102-{hour}-信.md"))
        self.api.select(self.key)
        self.api.get_state()
        self.assertTrue(self.api.ignore(self.key)["ok"])
        state = self.api.get_state()
        self.assertEqual(state["letter"]["filename"], "20260102-1200-信.md")
        self.assertEqual(self.store.read()["handled"][self.key], "ignored")

    def test_caption_drops_stacked_reply_prefixes(self):
        from datetime import date
        item = {"filename": "20261206-1201-回复-回复-回复-cloud-kite-parade路线图.md", "parsed": {}}
        self.assertEqual(webui._caption(item, "k", date(2026, 12, 6))["title"], "cloud-kite-parade路线图")
        item["filename"] = "20261206-1201-回复-.md"
        self.assertEqual(webui._caption(item, "k", date(2026, 12, 6))["title"], "回复-")

    def test_windows_requires_webview2_before_it_exposes_the_bridge(self):
        binding = Mock()
        platforms = Mock()
        platforms.winforms.renderer = "mshtml"
        with patch.object(sys, "platform", "win32"), health.hold(self.store.data / health.TRAY_LOCK), \
                patch.dict(sys.modules, {"webview": binding, "webview.platforms": platforms}):
            with self.assertRaisesRegex(RuntimeError, "WebView2"):
                webui.run_ui(self.config, self.store)
        binding.create_window.assert_not_called()
        binding.start.assert_not_called()

    def test_webview_storage_uses_unique_dir_cleans_stale_and_never_follows_links(self):
        root = self.store.data / "webview"
        stale = root / "s-000000000000"
        (stale / "nested").mkdir(parents=True)
        (stale / "nested" / "old.txt").write_text("old", "utf-8")
        (root / "stray.tmp").write_text("tmp", "utf-8")
        outside = self.store.data / "keep-me"
        outside.mkdir()
        sentinel = outside / "safe.txt"
        sentinel.write_text("safe", "utf-8")
        link = root / "s-link"
        link_created = False
        try:
            link.symlink_to(outside, target_is_directory=True)
            link_created = True
        except OSError:
            pass
        first = webui._webview_storage(self.store.data)
        second = webui._webview_storage(self.store.data)
        self.assertEqual(first.parent, root)
        self.assertEqual(second.parent, root)
        self.assertNotEqual(first, second)
        self.assertFalse(stale.exists())
        self.assertFalse((root / "stray.tmp").exists())
        if link_created:
            self.assertFalse(link.exists() or link.is_symlink())
        self.assertTrue(sentinel.is_file())

    def test_setup_window_bridge_and_finish(self):
        from datetime import datetime
        from unittest.mock import MagicMock
        import main
        root = self.store.data
        store = Store(root / "data")
        (root / "installed_commit.txt").write_text("36fdf14", "utf-8")
        binding, platforms = MagicMock(screens=[]), Mock()
        platforms.winforms.renderer = "edgechromium"
        window = binding.create_window.return_value
        expected = {
            "client_handshake", "client_preferences", "client_set_preferences", "client_set_backend",
            "set_handoff_default", "client_setup_status", "client_setup_install", "client_setup_install_poll",
            "client_setup_gh_login", "client_setup_gh_poll", "client_setup_gh_cancel", "client_setup_open_cli",
            "client_setup_open_desktop", "client_api_list", "client_api_fetch_models", "client_api_save", "client_api_delete", "client_api_test",
            "client_devices_status", "client_devices_discover", "client_devices_start_preview", "client_devices_start_confirm",
            "setup_choose_folder", "setup_finish", "setup_later", "setup_minimize",
            "client_group_project_folders", "client_open_project_folder", "client_link_workdir",
        }

        def start(worker, **options):
            self.assertTrue(FileLock(store.data / "setup.lock", None).active())
            self.assertFalse(options["debug"])
            self.assertEqual(Path(options["storage_path"]).parent, store.data / "setup-webview")
            methods = {f.__name__: f for f in window.expose.call_args.args}
            self.assertEqual(set(methods), expected)
            self.assertEqual(getfullargspec(methods["setup_choose_folder"]).args, [])
            self.assertEqual(getfullargspec(methods["client_setup_install"]).args, ["tool", "confirmed"])
            marker = store.data / "setup.json"
            self.assertFalse(methods["setup_finish"](True)["ok"])
            self.assertFalse(methods["setup_finish"]()["ok"])
            self.assertFalse(marker.exists())
            window.destroy.assert_not_called()
            self.assertFalse(methods["setup_finish"]()["ok"])
            self.assertFalse(marker.exists())
            self.assertTrue(methods["client_handshake"]()["ok"])
            self.assertIn("language", webui.backends.read_settings(store.data))
            self.assertTrue(methods["client_set_backend"]("none", True)["ok"])
            with patch.object(webui.desktop, "focus_review", return_value=False) as focus, patch.object(webui.desktop, "launch") as launch:
                result = methods["setup_finish"]()
                self.assertTrue(result["ok"])
                self.assertEqual(result["project_folders"], methods["client_group_project_folders"]())
                focus.assert_called_once_with(store.data, started_ms=ANY, action="show")
                launch.assert_called_once_with("tray")   # it was not running: its icon comes with the sidebar
            record = webui.read_json(marker)
            self.assertEqual(record["version"], "36fdf14")
            self.assertIsNotNone(datetime.fromisoformat(record["completed_at"]).tzinfo)
            window.destroy.assert_called_once_with()

        binding.start.side_effect = start
        with patch.dict(sys.modules, {"webview": binding, "webview.platforms": platforms}), \
                patch.object(webui, "_work_area", return_value=(0, 0, 1280, 752)), \
                patch.object(webui.setupapi, "required_ready", side_effect=[False, True, True]), \
                FileLock(store.data / "ui.lock", None):
            self.assertEqual(main.main(["setup"], config=self.config, store=store), 0)
        binding.create_window.assert_called_once()
        args, kw = binding.create_window.call_args
        self.assertTrue(args[1].startswith("file:") and args[1].endswith("/v2/setup.html#setup-window"))
        self.assertEqual((kw["width"], kw["height"]), (880, 640))
        self.assertTrue(kw["resizable"] and kw["frameless"])
        self.assertFalse(kw["easy_drag"])
        self.assertEqual(kw["transparent"], kw["vibrancy"])
        self.assertEqual(dir(kw["js_api"]), [])
        self.assertFalse(hasattr(kw["js_api"], "__class__"))
        self.assertFalse((store.data / "setup.lock").exists())

    def test_device_dialogs(self):
        root = self.store.data
        self.api._window = Mock()
        self.api._chat_open = True
        self.api._chat_window = Mock()
        dialog = self.api._chat_window.create_file_dialog
        binding = Mock()
        with patch.dict(sys.modules, {"webview": binding}):
            dialog.return_value = (str(root / "a.txt"), str(root / "b.png"))
            self.assertEqual(self.api.client_device_pick_files(), {"ok": True, "code": "ok", "files": list(dialog.return_value)})
            dialog.assert_called_with(binding.FileDialog.OPEN, allow_multiple=True)
            dialog.return_value = (str(root),)
            self.assertEqual(self.api.client_devices_choose_folder(str(root)), {"code": "ok", "path": str(root)})
            dialog.assert_called_with(binding.FileDialog.FOLDER, directory=str(root))
            webui.backends.update_setting(root, "device_save_dir", str(root))
            self.assertEqual(self.api.client_preferences()["device_save_path"], str(root))
            dest = str(root / "copy.txt")
            for selected in (dest, (dest,)):
                dialog.return_value = selected
                self.assertEqual(self.api.client_device_choose_save_path("a.txt"), {"code": "ok", "path": dest})
                dialog.assert_called_with(binding.FileDialog.SAVE, directory=str(root), save_filename="a.txt")
            dialog.return_value = None
            self.assertEqual(self.api.client_device_choose_save_path(), {"code": "cancelled", "path": None})
            self.assertEqual(self.api.client_devices_choose_folder(), {"code": "cancelled", "path": None})
            self.assertEqual(self.api.client_device_pick_files(), {"ok": True, "code": "ok", "files": []})
            dialog.reset_mock()
            self.assertFalse(self.api.client_device_choose_save_path("../a.txt")["ok"])
            dialog.assert_not_called()

    def test_device_screenshot_paths_are_private_and_independent(self):
        import base64
        save = self.api.client_device_save_screenshot
        prefix = "data:image/png;base64,"
        for invalid in ("", prefix + "!!!", prefix + "dGV4dA=="):
            self.assertFalse(save("s.png", invalid)["ok"])
        data = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
        paths = [Path(save("../override.png", prefix + data)["path"]) for _ in range(2)]
        self.assertNotEqual(*paths)
        for path in paths:
            self.assertEqual(path.parent.parent, self.store.data)
            self.assertRegex(path.name, r"^截图_\d{8}_\d{6}\.png$")
            self.assertEqual(path.read_bytes(), base64.b64decode(data))

    def test_setup_choose_folder(self):
        (self.store.data / "settings.json").unlink()
        import stat
        from unittest.mock import MagicMock
        binding = MagicMock(screens=[])
        window = binding.create_window.return_value
        dialog = window.create_file_dialog
        root = self.store.data
        folder = root / "工作 目录"
        folder.mkdir()
        settings = root / "settings.json"
        with patch.object(webui, "_webview_backend", return_value=(binding, None)), \
                patch.dict(sys.modules, {"webview": binding}):
            webui.run_setup(self.config, self.store)
            choose = {f.__name__: f for f in window.expose.call_args.args}["setup_choose_folder"]
            self.assertFalse(choose(str(root))["ok"])
            dialog.assert_not_called()
            dialog.return_value = None
            self.assertEqual(choose(), {"path": None})
            dialog.assert_called_once_with(binding.FileDialog.FOLDER, directory=str(root.parent))
            self.assertFalse(settings.exists())

            webui.backends.update_setting(root, "default_workdir", str(root))
            original = settings.read_bytes()
            dialog.return_value = (str(folder),)
            self.assertEqual(choose(), {"path": str(folder)})
            dialog.assert_called_with(binding.FileDialog.FOLDER, directory=str(root))
            self.assertEqual(settings.read_bytes(), original)

            missing = root / "missing"
            webui.backends.update_setting(root, "default_workdir", str(missing))
            dialog.return_value = ()
            self.assertEqual(choose(), {"path": None})
            dialog.assert_called_with(binding.FileDialog.FOLDER, directory=str(root.parent))
            for result in [(".",), (str(missing),), (str(settings),), (None,), str(root), (str(root), str(folder))]:
                with self.subTest(result=result):
                    dialog.return_value = result
                    self.assertFalse(choose()["ok"])
            self.assertFalse(missing.exists())

            dialog.return_value = (str(folder),)
            with patch.object(Path, "lstat", return_value=Mock(st_mode=stat.S_IFLNK, st_file_attributes=0)):
                self.assertFalse(choose()["ok"])
            if sys.platform == "win32":
                junction = Mock(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
                with patch.object(Path, "lstat", return_value=junction):
                    self.assertFalse(choose()["ok"])

    def test_setup_later_closes_the_wizard_and_does_not_interrupt_a_download(self):
        # “稍后再说”和右上角的关闭键：窗口马上关。下载、写操作进行中时只藏起来，做完再退出（tests/test_leaving.py）。
        wizard = webui._Wizard(self.config, self.store)
        wizard._window, hide = Mock(), Mock()
        wizard._leaving.bind(last=lambda force: True, hide=hide, end=Mock(), log=Mock())
        self.assertFalse(wizard.setup_later(True)["ok"])
        hide.assert_not_called()
        go_on = Event()
        with patch.object(webui.setupapi.runtime, "install", side_effect=lambda *args, **kwargs: go_on.wait(10)), \
                wizard._write_lock:
            job = wizard.client_setup_install("git", True)["job"]
            self.assertEqual(wizard.setup_later(), {"ok": True})
            hide.assert_called_once_with()
            wizard._window.destroy.assert_not_called()
            self.assertFalse(wizard.client_setup_install_poll(job)["done"])
            self.assertFalse(wizard._setup_job.cancel.is_set())
            self.assertTrue(wizard._leaving.reopen())
            go_on.set()
            while not wizard.client_setup_install_poll(job)["done"] or wizard._leaving._work:
                Event().wait(.01)
        self.assertEqual(wizard.setup_later(), {"ok": True})
        wizard._window.destroy.assert_called_once_with()
        self.assertFalse((self.store.data / "setup.json").exists())

    def test_setup_window_takes_a_waiting_sign_in_with_it(self):
        # 等 GitHub 网页授权时也能关窗：先停掉登录，再关。用别的办法关掉（任务栏、Alt+F4、macOS 的退出）时，
        # 窗口的 closing 事件也停掉登录；窗口循环结束时再停一次。closing 的处理函数不能返回 False，否则窗口关不掉；
        # 它占着界面线程，登录线程收尾慢时也不能等，等收尾的是窗口循环结束后的那一次。
        from unittest.mock import MagicMock
        class Closing(list):
            def __iadd__(self, handler):
                self.append(handler)
                return self
        for way in ("later", "closing", "ended"):
            with self.subTest(way=way):
                binding, seen, waiting, gone = MagicMock(screens=[]), [], Event(), Event()
                window = binding.create_window.return_value
                window.events.closing = Closing()

                def login(tools, report, sign_in):
                    report(phase="device", code="ABCD-1234", url="https://github.com/login/device")
                    with sign_in:
                        waiting.set()
                        seen.append("stopped" if sign_in.cancelled.wait(10) else "left")
                        gone.wait(2)   # slow to clean up
                        seen.append("over")
                    raise webui.setupapi.runtime.Cancelled

                def closed():
                    seen.append("closed")
                    gone.set()

                def start(worker, **options):
                    methods = {f.__name__: f for f in window.expose.call_args.args}
                    self.assertTrue(methods["client_setup_gh_login"](True)["ok"])
                    self.assertTrue(waiting.wait(10))
                    if way == "later":
                        window.destroy.side_effect = closed
                        self.assertEqual(methods["setup_later"](), {"ok": True})
                    elif way == "closing":
                        self.assertEqual([handler() for handler in window.events.closing], [None])
                        closed()

                binding.start.side_effect = start
                with patch.object(webui, "_webview_backend", return_value=(binding, None)), \
                        patch.object(webui.setupapi.runtime, "detect", return_value={"available": True}), \
                        patch.object(webui.setupapi.ghauth, "login", login):
                    webui.run_setup(self.config, self.store)
                self.assertEqual(seen, ["stopped", "over"] if way == "ended" else ["stopped", "closed", "over"])

    def test_setup_minimize_runs_on_the_window_thread_and_leaves_tasks_running(self):
        # 引导右上角的“—”：Windows 在窗体的界面线程设 WindowState，任务栏按钮保留；macOS 在主线程收进程序坞。
        # 不占写锁、不看任务：下载进行中或等待登录时也能最小化，任务照常进行。
        from types import SimpleNamespace as NS
        wizard = webui._Wizard(self.config, self.store)
        self.assertFalse(wizard.setup_minimize(True)["ok"])
        seen = []
        form = Mock(WindowState="Normal")
        form.Invoke.side_effect = lambda action: seen.append((form.WindowState, action(), form.WindowState))
        wizard._window = Mock(native=form)
        wizard._setup_job = Mock()
        wizard._setup_job.poll.return_value = {"done": False}  # a download or a sign-in is running
        winforms = NS(FormWindowState=NS(Minimized="Minimized"))
        with patch.object(sys, "platform", "win32"), wizard._write_lock, \
                patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn), "System.Windows.Forms": winforms}):
            self.assertEqual(wizard.setup_minimize(), {"ok": True, "minimizing": True})
        self.assertEqual(seen, [("Normal", None, "Minimized")])  # set by the action run on the UI thread
        self.assertEqual(wizard._setup_job.method_calls, [])     # the task is not looked at, let alone stopped
        wizard._window.destroy.assert_not_called()
        native, queued = Mock(), []
        native.isMiniaturized.return_value = False
        wizard._window = Mock(native=native)
        helper = NS(callAfter=queued.append)
        with patch.object(sys, "platform", "darwin"), \
                patch.dict(sys.modules, {"PyObjCTools": NS(AppHelper=helper), "PyObjCTools.AppHelper": helper}):
            self.assertEqual(wizard.setup_minimize(), {"ok": True, "minimizing": True})
            native.miniaturize_.assert_not_called()             # nothing on the bridge thread
            queued.pop()()                                      # the main thread runs it
            native.miniaturize_.assert_called_once_with(None)
            native.isMiniaturized.return_value = True
            self.assertTrue(wizard.setup_minimize()["minimizing"])
            queued.pop()()                                      # already in the Dock: nothing more
            native.miniaturize_.assert_called_once_with(None)
        self.assertEqual(queued, [])
        with patch.object(sys, "platform", "linux"):
            wizard._window = Mock()
            self.assertEqual(wizard.setup_minimize(), {"ok": True, "minimizing": False})
            self.assertEqual(wizard._window.mock_calls, [])

    def test_setup_window_buttons_look_like_the_sidebar_and_stay_in_reach(self):
        # 无边框的引导窗口没有系统标题栏：“—”“✕”在整窗右上角、“重新检测”的右边，样式、尺寸、悬停与焦点效果和离窗口
        # 边缘的距离照侧边栏顶栏的 .window-controls / .window-btn（另起名字，两页的规则互不影响；合入侧边栏那条线后
        # 逐条比对两边相同）。标题行和窄窗口时移到上方的左栏第一行给它们留出位置。标题区和左栏顶部的标识区是 pywebview
        # 的拖动区，里面的文字不能选中。
        page = (WEB / "v2/setup.html").read_text("utf-8")
        head = page[page.index("<header class=\"setup-head"):page.index("</header>")]
        self.assertTrue(head.startswith('<header class="setup-head pywebview-drag-region" id="setup-head">'))
        self.assertIn('<div class="setup-brand pywebview-drag-region" id="setup-brand">', page)
        self.assertEqual(re.findall(r'<button[^>]* id="([^"]+)"', head),
                         ["recheck-btn", "setup-minimize-btn", "setup-close-btn"])
        self.assertIn('<div class="setup-window-controls">', head)
        for button, label in (("setup-minimize-btn", "最小化安装引导"), ("setup-close-btn", "关闭安装引导，稍后再继续")):
            tag, attrs = page_element(head, button)
            self.assertEqual((tag, attrs.get("type"), attrs.get("aria-label"), attrs.get("title")),
                             ("button", "button", label, label))
        self.assertIn('<path d="M6 12h12"/></svg>', head)       # the sidebar's glyphs
        self.assertIn('<path d="M7 7l10 10M17 7L7 17"/></svg>', head)
        css = sheet("setup.css")
        shared = sheet("dotbridge.css")

        def block(sheet, selector):
            found = re.search(r"\n" + re.escape(selector) + r" \{\n([^}]*)\}", sheet)
            return found and [line.strip() for line in found.group(1).strip().splitlines()]

        sidebar = {  # the sidebar's rules (dotbridge.css on the branch that added its window buttons)
            ".window-controls": ["display: inline-flex;", "align-items: center;", "gap: 2px;", "margin-right: -10px;",
                                 "flex-shrink: 0;"],
            ".window-btn": ["display: inline-flex;", "align-items: center;", "justify-content: center;", "width: 28px;",
                            "height: 28px;", "border-radius: 999px;", "color: var(--ink-muted);", "flex-shrink: 0;",
                            "transition: background-color 0.15s ease, color 0.15s ease, transform 0.12s ease;"],
            ".window-btn:hover": ["background: var(--surface-hover);", "color: var(--ink);"],
            ".window-btn:active": ["transform: scale(0.94);"],
            ".window-btn:focus-visible": ["outline: none;",
                                          "box-shadow: 0 0 0 2px var(--surface-solid), 0 0 0 4px var(--blue);"],
        }
        for selector, rules in sidebar.items():
            own = ".setup-" + selector[1:]
            self.assertEqual(block(css, own), rules, own)
            if block(shared, selector) is not None:              # merged with the sidebar's buttons: still alike
                self.assertEqual(block(css, own), block(shared, selector), own)
        self.assertIn("opacity: 0.48;", block(css, ".setup-window-btn:disabled"))  # disabled like Later
        # In the window's top right corner (the shell), 16 px from the top and the right like the sidebar's: 26 px
        # less the 10 px the buttons reach out. The pair is 58 px wide, so the title row keeps 16 + 58 + 16 px on
        # its right, and on narrow windows, where the rail is on top, the brand row keeps 16 + 58 + 8 less its own
        # 16 px. The same place in both layouts.
        self.assertEqual(block(css, ".setup-head .setup-window-controls"),
                         ["position: absolute;", "top: 16px;", "right: 26px;", "z-index: 201;"])
        # Above a dialog's backdrop, which covers the rest of the page (Later and the drag areas too), so the window
        # can be minimized and closed while a dialog is open (tests/setup_preview.js). That holds only
        # while no box around them is a stacking context of its own, or their z-index would stay inside it.
        self.assertEqual(block(css, ".setup-dialog-backdrop")[:3], ["position: fixed;", "inset: 0;", "z-index: 200;"])
        layers = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        around = [(rule.strip(), body) for rule, body in re.findall(r"([^{}]+)\{([^{}]*)\}", layers)
                  if re.search(r"\.setup-(?:stage|shell|main|head)(?:\s*,|\s*$)", rule.strip())]
        self.assertGreaterEqual(len(around), 8)
        own_context = (r"(?:^|\s)(?:z-index|transform|filter|backdrop-filter|opacity|isolation|will-change|contain|"
                       r"perspective|clip-path|mask|mix-blend-mode):|position: (?:fixed|sticky)")
        for rule, body in around:
            self.assertNotRegex(body, own_context, rule)
        self.assertEqual(block(css, ".setup-shell")[0], "position: relative;")
        self.assertRegex(css, r"\n\.setup-head \{\n  padding: 22px 90px 16px 28px;")
        narrow = css[css.index("@media (max-width: 720px) {"):]
        self.assertRegex(narrow, r"\n  \.setup-brand \{\n    padding-right: 66px;\n  \}")
        self.assertNotIn("setup-window", narrow)
        self.assertNotRegex(css + shared, r"\.setup-window-(?:btn|controls)\b[^{]*\{[^}]*\bdisplay: none")
        # Neither drag area selects text, and nothing inside them selects it again. pywebview's own rule for that is
        # an inline style, which the page's content security policy blocks. A press on selected text (a double-click
        # on the title selects a word) would start a text drag; the page would not see the button come up, and
        # pywebview's listener would keep moving the window with the mouse until the next click.
        self.assertEqual(block(css, ".setup-head,\n.setup-brand"), ["-webkit-user-select: none;", "user-select: none;"])
        bare = re.sub(r"/\*.*?\*/", "", css + shared, flags=re.S)
        selecting = [rule.strip() for rule, body in re.findall(r"([^{}]+)\{([^{}]*)\}", bare) if "user-select" in body]
        self.assertEqual([rule for rule in selecting if re.search(r"setup-(?:head|brand|title|desc|window)", rule)],
                         [".setup-head,\n.setup-brand"])

    def test_second_setup_invocation_restores_the_existing_window(self):
        from unittest.mock import MagicMock
        from types import SimpleNamespace
        import os
        binding = MagicMock(screens=[])
        window = binding.create_window.return_value
        stop = Mock()
        stop.wait.side_effect = [False, True]

        def start(worker, **options):
            webui.run_setup(self.config, self.store)
            worker()

        binding.start.side_effect = start
        window.native.BeginInvoke.side_effect = lambda fn: fn()
        with patch.object(webui, "_webview_backend", return_value=(binding, None)), \
                patch.dict(os.environ, DOTBRIDGE_SETUP_STEP="tools"), \
                patch.object(webui, "Event", return_value=stop), \
                patch.dict(sys.modules, {"System": SimpleNamespace(Action=lambda fn: fn)}), \
                patch.object(webui.desktop, "_canonical_windows_owner", return_value=True) as owns, \
                patch.object(webui.desktop, "_focus_windows") as allow, patch.object(webui.desktop, "_focus_mac") as mac:
            webui.run_setup(self.config, self.store)
        if sys.platform == "win32":
            owns.assert_called_once_with(self.store.data.parent, os.getpid(), setup=True)
            allow.assert_called_once_with(os.getpid())
            window.native.Activate.assert_called_once_with()
        elif sys.platform == "darwin":
            mac.assert_called_once_with(os.getpid())
        binding.create_window.assert_called_once()
        self.assertTrue(binding.create_window.call_args.args[1].endswith("#setup-window?step=tools"))
        window.restore.assert_called_once_with()
        window.show.assert_called_once_with()
        # A wizard minimized with its button is shown, brought back and brought to the front. In this order: one that
        # was closed while minimized is hidden as well, and WinForms only notes a new state for a hidden window.
        order = [name for name, _, _ in window.mock_calls if name in ("restore", "show", "native.Activate")]
        self.assertEqual(order, ["show", "restore"] + (["native.Activate"] if sys.platform == "win32" else []))

    @unittest.skipUnless(sys.platform == "win32", "Windows foreground permission")
    def test_windows_setup_owner_is_distinct_from_review_owner(self):
        import subprocess
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if not pythonw.exists():
            self.skipTest("No windowed interpreter")
        root = self.store.data / "Dot Bridge Install"
        root.mkdir()
        entry = root / "main.py"
        entry.write_text("import time; time.sleep(15)", "utf-8")
        with subprocess.Popen([str(pythonw), "-I", str(entry), "setup"], cwd=root) as process:
            try:
                self.assertTrue(webui.desktop._canonical_windows_owner(root, process.pid, setup=True))
                self.assertFalse(webui.desktop._canonical_windows_owner(root, process.pid))
                self.assertFalse(webui.desktop._canonical_windows_owner(root.parent, process.pid, setup=True))
            finally:
                process.terminate()
        # Dot Bridge starts its windows with --wait. They are found at once, too, not only by the slow installer script.
        with subprocess.Popen([str(pythonw), "-I", str(entry), "ui", "--wait"], cwd=root) as process:
            try:
                self.assertTrue(webui.desktop._canonical_windows_owner(root, process.pid))
                self.assertFalse(webui.desktop._canonical_windows_owner(root, process.pid, setup=True))
            finally:
                process.terminate()

    def test_reopen_setup_uses_installed_interpreter_without_shell_or_wait(self):
        import os
        import subprocess
        root = self.store.data / "Dot Bridge Install"
        with patch.object(webui.desktop, "ROOT", root), patch.object(subprocess, "Popen") as spawn:
            self.assertEqual(self.api.open_setup_wizard(), {"ok": True, "code": "ok"})
        spawn.assert_called_once()
        args, kwargs = spawn.call_args
        exe = root / ("venv/Scripts/pythonw.exe" if os.name == "nt" else "venv/bin/python")
        self.assertEqual(args[0], [str(exe), "-I", str(root / "main.py"), "setup"])
        self.assertEqual(kwargs["cwd"], root)
        self.assertFalse(kwargs.get("shell"))
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        if os.name == "nt":
            self.assertTrue(kwargs["creationflags"] & subprocess.DETACHED_PROCESS)
        else:
            self.assertTrue(kwargs["start_new_session"])
        spawn.return_value.wait.assert_not_called()
        spawn.return_value.communicate.assert_not_called()

    def test_reopen_setup_on_a_portable_install_uses_its_bundled_python(self):
        # A portable install has no venv: Setup starts with runtime\cpython. Merging the macOS change to the same
        # lines (Setup from Dot Bridge.app) must keep this.
        import subprocess
        import sys
        if sys.platform == "darwin":
            self.skipTest("macOS starts Setup from Dot Bridge.app when it can")
        root = self.store.data / "Dot Bridge Portable"
        (root / "runtime").mkdir(parents=True)
        (root / "runtime/portable.json").write_text("{}", "utf-8")
        with patch.object(webui.desktop, "ROOT", root), patch.object(subprocess, "Popen") as spawn:
            self.assertEqual(self.api.open_setup_wizard(), {"ok": True, "code": "ok"})
        spawn.assert_called_once()
        self.assertEqual(spawn.call_args.args[0],
                         [str(root / "runtime/cpython/pythonw.exe"), "-I", str(root / "main.py"), "setup"])

    def test_setup_step_is_validated_and_forwarded_to_existing_window(self):
        with patch.object(webui.desktop, "launch") as launch:
            self.assertFalse(self.api.open_setup_wizard("ai&preview=1")["ok"])
            self.assertTrue(self.api.open_setup_wizard("github")["ok"])
            launch.assert_called_once_with("setup", step="github")
        request = self.store.data / "setup-focus.json"
        webui.write_json(request, dict(token="owner", step="github"))
        window, stop = Mock(), Mock()
        stop.wait.side_effect = [False, True]
        with patch.object(sys, "platform", "test"):
            webui._watch_setup(self.api, window, request, "owner", stop)
        self.assertIn('detail:"github"', window.run_js.call_args.args[0])

    def test_entry_aliases_create_two_shared_lock_windows_with_only_allowlisted_methods(self):
        from unittest.mock import MagicMock
        import main
        binding = Mock(screens=[])  # macOS 分支读 webview.screens，替身要像真的一样是列表
        platforms = Mock()
        platforms.winforms.renderer = "edgechromium"
        expected = {"select", "get_state", "send", "mark_read", "handoff_preview", "handoff_confirm", "handoff_sessions",
                    "client_open_handoff_note", "client_set_device_handoff_folder", "set_handoff_default", "ignore",
                    "open_letter", "ack",
                    "mark_read_many", "client_retry_outbox", "client_cancel_outbox", "client_outbox_draft",
                    "client_mark_unread", "client_unignore", "client_mark_unseen", "client_mark_notices_unread",
                    "close", "get_change", "get_settings", "set_backend", "set_language",
                    "client_handshake", "client_preferences", "client_set_preferences", "client_set_backend", "open_setup_wizard",
                    "client_settings_gh_status", "client_settings_gh_logout",
                    "client_setup_health", "client_group_project_folders", "client_open_project_folder", "client_link_workdir",
                    "client_add_group_check", "client_add_group", "client_write_request", "client_leave_group_preview", "client_leave_group_confirm",
                    "client_discovered", "client_discovery_ignore",
                    "client_group_info_preview", "client_group_info_confirm", "client_mute_preview", "client_mute_confirm",
                    "client_setup_status", "client_setup_install", "client_setup_install_poll",
                    "client_setup_gh_login", "client_setup_gh_poll", "client_setup_gh_cancel", "client_setup_open_cli",
                    "client_setup_open_desktop", "client_api_list", "client_api_fetch_models", "client_api_save", "client_api_delete", "client_api_test",
                    "client_notices", "client_mark_notices_read", "client_notice_history", "client_pending_invites",
                    "client_devices_status", "client_devices_discover", "client_devices_start_preview", "client_devices_start_confirm",
                    "client_devices_messages", "client_devices_preview", "client_devices_confirm", "open_device_chat",
                    "client_devices_send", "client_devices_mark_read", "client_devices_dismiss_notice",
                    "client_remote_status", "client_remote_messages", "client_remote_sessions",
                    "client_remote_change",
                    "client_device_file_action", "client_device_files_list", "client_device_files_delete",
                    "client_device_pick_files", "client_devices_choose_folder", "client_device_choose_save_path",
                    "client_device_save_screenshot",
                    "client_device_stage_begin", "client_device_stage_chunk",
                    "client_device_stage_finish", "client_device_stage_cancel",
                    "client_projects_list", "client_project_add", "client_project_remove", "client_project_open",
                    "client_device_project_get", "client_device_project_set", "client_device_card_preview",
                    "client_device_card_confirm",
                    "client_device_card_continue_options",
                    "client_device_card_continue",
                    "client_create_bridge_preview", "client_create_bridge_confirm",
                    "client_create_subgroup_preview", "client_create_subgroup_confirm",
                    "client_update_status", "client_update_preview", "client_update_install", "client_update_check_now",
                    "client_upgrade_bridge_status", "client_upgrade_bridge_preview", "client_upgrade_bridge_confirm",
                    "client_invite_preview", "client_invite_confirm",
                    "admin_groups", "announce_preview", "announce_send",
                    "client_groups", "client_letters", "client_body", "client_search_messages", "client_status", "client_theme",
                    "set_theme", "set_tray_enabled", "client_uninstall", "set_close_action", "set_hotkey", "set_remarks", "set_reminder_mode",
                    "client_set_auto_popup", "set_group_label",
                    "client_auto_handoff", "client_set_auto_handoff",
                    "client_link_workdir", "client_unlink_workdir", "client_choose_workdir", "client_workdir_candidates",
                    "client_scan_now", "client_open_group", "client_chat_target", "client_chat_focus", "client_open_review",
                    "client_mark_seen", "client_mark_shown", "client_mark_read", "client_compose_preview", "client_compose_send",
                    "drawer_data", "chat_data", "open_chat", "close_chat", "toggle_drawer", "star_topic",
                    "client_window_drag", "client_window_moved", "client_drawer_pinned", "set_drawer_pinned",
                    "client_drawer_minimize", "client_drawer_close", "client_chat_minimize", "client_drawer_hold"}

        def start(worker, **options):
            self.assertTrue(FileLock(self.store.data / "ui.lock", None).active())
            self.assertEqual(Path(options["storage_path"]).parent, self.store.data / "webview")
            self.assertFalse(options["debug"])

        webui.backends.update_settings(self.store.data, {"chat_size": [810, 654], "drawer_docked": False,
                                                          "drawer_bounds": [-900, 200, 320, 700]})
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752)), ((-1920, -100, 0, 980), (-1920, -100, -60, 980))]

        binding.start.side_effect = start
        with patch.dict(sys.modules, {"webview": binding, "webview.platforms": platforms}), \
                patch.object(webui, "_monitors", return_value=displays), \
                health.hold(self.store.data / health.TRAY_LOCK), \
                patch.object(webui, "_chat_reveal", wraps=webui._chat_reveal) as reveal:
            for flag in ([], ["--stay"], ["--client"]):
                drawer, chat = MagicMock(), MagicMock()
                binding.create_window.side_effect = [drawer, chat]
                binding.create_window.reset_mock()
                self.assertEqual(main.main(["ui", *flag], config=self.config, store=self.store), 0)
                self.assertIs(reveal.call_args.args[0], chat)  # shown by the step that undoes a minimize
                for (args, kw), name, window in zip(binding.create_window.call_args_list,
                                                    ("drawer", "chat"), (drawer, chat), strict=True):
                    self.assertTrue(args[1].startswith("file:") and args[1].split("#")[0].endswith("/v2/" + name + ".html"))
                    self.assertTrue(kw["frameless"])
                    self.assertEqual(kw["transparent"], kw["vibrancy"])
                    if name == "drawer":  # floating where it was left, on the display to the left; on top as before
                        self.assertEqual((kw["x"], kw["y"], kw["width"], kw["height"]), (-900, 200, 320, 700))
                    else:  # beside it, in the size kept before positions were
                        self.assertEqual((kw["x"], kw["y"], kw["width"], kw["height"], kw["min_size"]),
                                         (-1822, 113, 810, 654, (480, 520)))
                    if sys.platform == "win32":
                        self.assertEqual(args[1].split("#")[1], "chat-window" if name == "chat" else "drawer")
                        self.assertFalse(kw["shadow"])
                        if name == "drawer":
                            self.assertEqual((kw["width"], kw["min_size"]), (320, (1, 1)))
                    self.assertEqual(kw["vibrancy"], sys.platform == "darwin" and webui._mac_vibrancy())
                    self.assertFalse(kw["easy_drag"])
                    self.assertEqual((kw["resizable"], kw["hidden"], kw["on_top"]),
                                     (name == "chat", True, name == "drawer"))
                    self.assertEqual(dir(kw["js_api"]), [])
                    self.assertFalse(hasattr(kw["js_api"], "_store"))
                    methods = {f.__name__: getfullargspec(f).args for f in window.expose.call_args.args}
                    self.assertEqual(set(methods), expected)
                    self.assertEqual(methods["send"], ["key", "body", "reply_all", "mention"])
            self.assertIs(webui.backends.read_settings(self.store.data)["drawer_pinned"], True)   # it was so: kept
            webui.backends.update_setting(self.store.data, "drawer_pinned", False)  # unpinned last time
            binding.create_window.side_effect = [MagicMock(), MagicMock()]
            binding.create_window.reset_mock()
            self.assertEqual(main.main(["ui"], config=self.config, store=self.store), 0)
            self.assertEqual([kw["on_top"] for _, kw in binding.create_window.call_args_list], [False, False])
            self.assertEqual(binding.start.call_count, 4)

    def test_wait_launch_uses_one_lock_and_logs_lifecycle(self):
        import json
        from threading import Timer
        from unittest.mock import MagicMock
        binding, platforms = Mock(screens=[]), Mock()  # macOS 分支读 webview.screens
        platforms.winforms.renderer = "edgechromium"
        binding.create_window.side_effect = [MagicMock(), MagicMock()]
        old = FileLock(self.store.data / "ui.lock", None)
        old.__enter__()
        webui.write_json(old.path, dict(webui.read_json(old.path), closing=True))  # its windows have been closed
        release = Timer(0.1, old.__exit__, (None, None, None))
        def start(worker, **kwargs):
            self.assertTrue(FileLock(old.path, None).active())
            self.assertNotEqual(json.loads(old.path.read_text("utf8"))["token"], old.token)
        binding.start.side_effect = start
        release.start()
        try:
            with patch.dict(sys.modules, {"webview": binding, "webview.platforms": platforms}), \
                    patch.object(webui, "_monitors", return_value=[((0, 0, 1200, 800), (0, 0, 1200, 800))]), \
                    patch.object(webui.desktop, "launch") as launch:
                webui.run_ui(self.config, self.store, wait=True)
            launch.assert_called_once_with("tray")          # no windows without the icon
        finally:
            release.join()
        binding.start.assert_called_once()
        events = [json.loads(line) for log in (self.store.data / "logs").glob("*.log")
                  for line in log.read_text("utf8").splitlines()]
        self.assertEqual([(e["action"], e["mode"]) for e in events if e.get("event") == "审核窗口"],
                         [("open", "drawer"), ("closed", "drawer")])
        self.assertFalse(old.path.exists())

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_device_preview_states_and_confirmation(self):
        script = r"""
const assert = require("node:assert/strict");
(async function () {
  for (const status of ["disabled", "waiting", "removed", "reset", "alarm", "rejected", "expired", "active"]) {
    global.window = {location: {protocol: "file:", search: "?preview=1&devices=" + status, hash: ""}, addEventListener() {}};
    require("./i18n.js");
    for (const file of require("fs").readdirSync("./i18n")) require("./i18n/" + file);
    delete require.cache[require.resolve("./mock.js")];
    require("./mock.js");
    const api = window.DotBridgeData;
    const data = await api.devicesStatus();
    assert.equal(data.status, status);
    if (status !== "active") {
      assert.equal((await api.openDeviceChat("1".repeat(32))).ok, false);
      continue;
    }
    const {id: peer, name: label} = data.devices.find(d => !d.local);
    assert.equal((await api.openDeviceChat(data.me)).ok, true);
    assert.ok(data.devices.every(d => "last_at" in d && "last_preview" in d));
    assert.equal((await api.projectsList()).projects.length, 5);
    const draft = {done: ["demo"], next: [], notes: [], unfinished: []};
    const choice = await api.deviceCardPreview(peer, draft, "/demo/new");
    assert.equal(choice.needs_choice, true);
    assert.equal(choice.code, "needs_choice");
    for (const mode of ["new", "shared", "existing"]) {
      const p = await api.deviceCardPreview(peer, draft, "/demo/new", mode, "Fern/sample");
      assert.ok(p.preview_hash && p.scan.ok && p.steps.length);
    }
    const blocked = await api.deviceCardPreview(peer, draft, "/demo/blocked", "new");
    assert.ok(blocked.blocked);
    assert.equal(blocked.code, "scan_blocked");
    assert.deepEqual(await api.openDeviceChat(peer), {ok: true, device: peer, label});
    assert.deepEqual(await api.chatTarget(), {chat_open: true, device: peer, label});
    await api.openChat("moonfen/field-notes", null);
    assert.equal((await api.chatTarget()).device, undefined);
    assert.ok(data.requests.length && data.notices.length);
    assert.equal(data.notices.length, data.notice_ids.length);
    assert.equal((await api.devicesDismissNotice(data.notice_ids[0])).ok, true);
    assert.deepEqual((await api.devicesStatus()).notices, []);
    const rows = (await api.devicesMessages(peer)).messages;
    const files = rows.flatMap(m => m.files || []);
    for (const state of ["uploading", "sending", "sent", "upload_failed", "waiting", "downloading",
                         "scanning", "saved", "risky", "verify_failed", "cloud_deleted", "local_deleted"]) {
      const file = files.find(f => f.state === state);
      assert.ok(file && file.id && file.kind && file.name && file.size);
      assert.equal(typeof file.local, "boolean");
      assert.ok("thumb" in file && "reason" in file && "progress" in file);
    }
    const ids = [files.find(f => f.state === "saved").id];
    const before = await api.deviceFilesList();
    const deletion = await api.deviceFilesDelete(ids);
    assert.equal((await api.deviceFilesDelete(ids, deletion.preview_hash, false)).ok, false);
    assert.equal((await api.deviceFilesDelete(ids, deletion.preview_hash, true)).ok, true);
    assert.ok((await api.deviceFilesList()).total < before.total);
    const pending = rows.find(m => m.card_state === "pending");
    assert.equal(pending.card.commit.length, 40);
    assert.ok(pending.handoff_ready && pending.chain.length === 2);
    assert.ok(rows.some(m => m.card_state === "continued" && m.continued_at));
    assert.ok(rows.some(m => m.card_state === "sent" && m.from === data.me));
    assert.equal(api.deviceHandoffInstructions, undefined);
    assert.ok(data.project_instructions_status.includes("CLAUDE.local.md"));
    for (const tool of ["Claude Code", "Codex", "Antigravity"]) assert.ok(!data.project_instructions_status.includes(tool), tool);
    // Both on until the user turns them off; turning the global files on again needs what the window showed.
    assert.equal((await api.preferences()).project_instructions, true);
    assert.equal((await api.preferences()).global_instructions, true);
    assert.equal((await api.setPreferences({project_instructions: false, global_instructions: false})).ok, true);
    assert.equal((await api.preferences()).project_instructions, false);
    assert.equal((await api.setPreferences({project_instructions: true})).ok, true);
    assert.equal((await api.preferences()).project_instructions, true);
    const shownGlobal = (await api.preferences()).global_instructions_preview;
    assert.equal((await api.preferences()).global_instructions, false);
    assert.equal((await api.setPreferences({global_instructions: true})).ok, false);
    assert.equal((await api.setPreferences({global_instructions: true, global_confirm: "stale"})).code, "preview_changed");
    assert.equal((await api.setPreferences({global_instructions: true, global_confirm: shownGlobal.confirm})).ok, true);
    assert.equal((await api.preferences()).global_instructions, true);
    assert.equal((await api.setPreferences({project_instructions: false, global_instructions: false})).ok, true);
    const options = await api.deviceCardContinueOptions(pending.id);
    assert.deepEqual(options.targets.options.map(o => o.kind).slice(-2), ["file", "clipboard"]);
    assert.ok(!options.targets.options.some(o => o.kind === "api"));
    const saved = await api.apiSave({format: "openai", provider: "custom", model: "demo",
      models: ["demo"], base_url: "https://example.invalid/v1"}, "canary-demo");
    assert.equal(saved.ok, true);
    const configured = await api.deviceCardContinueOptions(pending.id);
    assert.deepEqual(configured.targets.options.filter(o => o.kind === "api").map(o => o.id), [saved.id]);
    for (const [target, outcome, records] of [["file", "folder", 1], ["file", "folder", 2], [saved.id, "advised", 3]]) {
      const args = [pending.id, target, target === saved.id ? null : options.workspace];
      const plan = await api.deviceCardContinue(...args);
      const done = await api.deviceCardContinue(...args, plan.preview_hash, true);
      assert.deepEqual([done.ok, done.outcome, done.queued], [true, outcome, false]);
      const row = (await api.devicesMessages(peer)).messages.find(m => m.id === pending.id);
      assert.deepEqual([row.handoffs.length, row.card_state, row.read], [records, "continued", false]);
    }
    // Marked as read: at once, with nothing waiting to go out, and the card can still be continued.
    assert.equal((await api.devicesMarkRead(pending.id)).queued, true);
    assert.equal((await api.devicesMarkRead(pending.id)).ok, false);
    assert.equal((await api.devicesPreview("read", {id: pending.id})).ok, false);
    const marked = (await api.devicesMessages(peer)).messages.find(m => m.id === pending.id);
    assert.deepEqual([marked.receipt, marked.outbox_id, marked.read, marked.handoff_ready], [undefined, undefined, true, true]);
    assert.equal((await api.cancelOutbox(["any"])).results[0].outcome, "gone");
    const paste = await api.deviceCardPreview(peer, JSON.stringify(pending.card));
    assert.ok((await api.deviceCardConfirm(paste.preview_hash)).ok);
    assert.ok(rows.some(m => m.read));
    const values = {to: peer, body: "hello"};
    const direct = {...values, me: data.me, tail: data.tail};
    assert.equal((await api.devicesSend({...direct, to: data.me, project_id: "project-3"})).ok, true);
    assert.equal((await api.devicesMessages(data.me, "garden")).messages.at(-1).body, "hello");
    assert.equal((await api.devicesSend({...direct, tail: ""})).ok, false);
    assert.equal((await api.devicesSend(direct)).queued, true);
    assert.equal((await api.devicesMessages(peer)).messages.at(-1).body, values.body);
    const preview = await api.devicesPreview("send", values);
    assert.equal((await api.devicesConfirm("send", values, preview.preview_hash, false)).ok, false);
    assert.equal((await api.devicesConfirm("send", values, preview.preview_hash, true)).queued, true);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", check=True, timeout=10)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_native_device_target_ignores_preview_storage(self):
        script = r"""
const assert = require("node:assert/strict");
const device = "1".repeat(32);
const storage = [];
let ready, target = {group: "test", chat_open: true};
global.window = {
  location: {protocol: "file:", search: "", hash: "#chat-window"},
  addEventListener(name, fn) { if (name === "pywebviewready") ready = fn; },
  localStorage: {
    getItem(key) { storage.push(key); return JSON.stringify({peer: "stale"}); },
    setItem(key) { storage.push(key); },
    removeItem(key) { storage.push(key); }
  },
  pywebview: {api: {
    client_handshake() { return {ok: true, language: "en"}; },
    client_chat_target(version) { return {...target, version: version ? 9 : null}; },
    open_device_chat(peer) {
      target = {device: peer, label: "Desk", chat_open: true};
      return {ok: true, device: peer, label: "Desk"};
    }
  }}
};
require("./mock.js");
(async function () {
  ready();
  const api = window.DotBridgeData;
  assert.deepEqual(await api.chatTarget(), {group: "test", chat_open: true, version: 9});
  assert.deepEqual(await api.openDeviceChat(device), {ok: true, device, label: "Desk"});
  assert.deepEqual(await api.chatTarget(), {device, label: "Desk", chat_open: true, version: 9});
  const refreshed = [];
  const element = {addEventListener() {}, getAttribute() {}, setAttribute() {}, classList: {toggle() {}}};
  global.document = {documentElement: element, getElementById: id => id === "chip-type-group" ? null : element,
    querySelectorAll: () => [], addEventListener() {}};
  window.DotBridgeDevices = {createChatController: () => ({
    isActive: () => refreshed.length > 0,
    activePeerId: () => refreshed.at(-1),
    refresh: async peer => refreshed.push(peer)
  })};
  api.startCard = () => Promise.resolve(true);
  require("./handoff_dialog.js"); require("./chat.js");
  const chat = window.DotBridgeV2;
  assert.equal(await chat.prepare(target), true);
  assert.deepEqual(refreshed, [device]);
  await chat.refresh({groups: [], kinds: ["pending", "history"], version: 1});
  assert.deepEqual(refreshed, [device]);
  await chat.refresh({groups: [], kinds: ["devices"], version: 2});
  assert.deepEqual(refreshed, [device, device]);
  await chat.refresh({groups: ["test"], kinds: ["history"], version: 4});
  assert.deepEqual(refreshed, [device, device, device]);
  assert.ok(!storage.includes("dotbridge_v2_device_target"));
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", check=True, timeout=10)

    def test_api_document_has_json_call_and_result_for_each_exposed_method(self):
        import json
        from inspect import signature
        docs = Path(__file__).resolve().parents[1] / "docs"
        doc = "\n".join((docs / name).read_text("utf8") for name in ("API-client-v2.md", "multigroup.md"))
        wizard = webui._Wizard(self.config, self.store)
        wizard_only = {"setup_choose_folder", "setup_finish", "setup_later", "setup_minimize"}
        self.assertTrue(wizard_only.isdisjoint(webui._METHODS))
        methods = {}
        for part in re.split(r"(?m)^#{3,4} (?=`\w+\()", doc)[1:]:
            name = part[1:part.index("(")]
            payload = json.loads(part.split("```json", 1)[1].split("```", 1)[0])
            self.assertIsNotNone(payload["result"])
            api = wizard if name in wizard_only else self.api
            signature(getattr(api, name)).bind(*payload["args"])
            methods[name] = payload
        self.assertEqual(set(methods), set(webui._METHODS) | wizard_only)
        message = methods["chat_data"]["result"]["messages"][0]
        self.assertEqual((message["read_by"], message["readers_total"]), ([], 1))
        self.assertIs(methods["client_chat_target"]["result"]["chat_open"], True)
        options = methods["get_settings"]["result"]["handoff_targets"]["options"]
        ids = [option["id"] for option in options]
        self.assertEqual(ids[-2:], ["file", "clipboard"])
        self.assertIn(methods["set_handoff_default"]["args"][0], ids)
        result = methods["handoff_confirm"]["result"]
        self.assertEqual(result["results"][0]["outcome"], "started")

    def test_geometry_150_percent_primary_work_area_and_adjacent_monitor(self):
        from types import SimpleNamespace
        # Simulate an already DPI-aware caller receiving physical primary work area.
        import ctypes
        user = Mock()
        def area(action, unused, ptr, flags):
            self.assertEqual(action, 0x30)
            r = ptr._obj
            r.left, r.top, r.right, r.bottom = 0, 60, 1920, 1200
            return 1
        user.SystemParametersInfoW.side_effect = area
        user.GetDpiForSystem.return_value = 144
        with patch.object(ctypes, "windll", SimpleNamespace(user32=user), create=True):
            work = webui._win_work_area()
        self.assertEqual(webui._geometry(work), (320, 760, 960, 40))
        primary = SimpleNamespace(x=0, y=0, width=1280, height=800, frame=None, scale=1.5)
        other = SimpleNamespace(x=1280, y=0, width=1024, height=768, frame=None, scale=1)
        with patch.object(sys, "platform", "linux"):
            self.assertEqual(webui._work_area(Mock(screens=[other, primary])), (0, 0, 1280, 800))

    def test_reopen_redocks_on_its_display_only_when_the_work_area_changes(self):
        from unittest.mock import call
        drawer = Mock()
        left = ((-1920, -100, 0, 980), (-1920, -100, -60, 980))
        self.api._drawer_rect, self.api._drawer_dock = [946, 14, 320, 724], [-1920, -100, 0, 980]
        self.api._drawer_side = "left"   # its outer edge: the primary display continues on its right
        with patch.object(webui, "_monitors", return_value=[((0, 0, 1280, 800), (0, 40, 1280, 800)), left]):
            reveal = webui._drawer_reveal(drawer, Mock(), self.api)
            reveal()
            self.assertEqual(drawer.method_calls[-3:], [call.resize(320, 1080), call.move(-1920, -100), call.show()])
            drawer.reset_mock()
            reveal()
            self.assertEqual(drawer.method_calls, [call.show()])
        with patch.object(webui, "_monitors", return_value=[((0, 0, 1280, 800), (0, 40, 1280, 800))]):
            reveal()  # its display is gone: dock on the primary one, at the same side
        self.assertEqual(drawer.method_calls[-3:], [call.resize(320, 760), call.move(0, 40), call.show()])
        self.assertEqual((self.api._drawer_dock, self.api._drawer_side), ([-1920, -100, 0, 980], "left"))

    def test_reopen_leaves_a_floating_sidebar_unless_its_top_bar_is_off_every_work_area(self):
        from unittest.mock import call
        drawer = Mock()
        primary = ((0, 0, 1280, 800), (0, 0, 1280, 752))
        self.api._drawer_rect, self.api._drawer_dock = [400, 300, 320, 724], None
        with patch.object(webui, "_monitors", return_value=[primary]):
            reveal = webui._drawer_reveal(drawer, Mock(), self.api)
            reveal()
            self.assertEqual(drawer.method_calls, [call.show()])
            self.api._drawer_rect = [-900, 200, 320, 700]  # was on a display now unplugged
            reveal()
        self.assertEqual(drawer.method_calls[-3:], [call.resize(320, 752), call.move(960, 0), call.show()])
        self.assertEqual(self.api._drawer_dock, [0, 0, 1280, 800])

    def test_released_sidebar_docks_at_an_outer_edge_or_floats_and_is_saved(self):
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752)), ((1280, 0, 2560, 1024), (1280, 0, 2560, 976))]
        place = Mock()
        webui._drawer_dropped(self.api, [2234, 300, 320, 724], place, displays)  # 6 px from the edge
        place.assert_called_once_with([2240, 0, 320, 976])
        saved = webui.backends.read_settings(self.store.data)
        self.assertEqual((saved["drawer_bounds"], saved["drawer_docked"]),
                         ([2240, 0, 320, 976], {"monitor": [1280, 0, 2560, 1024], "side": "right"}))
        self.assertEqual(self.api._drawer_dock, [1280, 0, 2560, 1024])
        place.reset_mock()
        webui._drawer_dropped(self.api, [955, 300, 320, 948], place, displays)  # inner edge: floats
        place.assert_called_once_with([955, 300, 320, 752])                    # cut to its work area
        saved = webui.backends.read_settings(self.store.data)
        self.assertEqual((saved["drawer_bounds"], saved["drawer_docked"]), ([955, 300, 320, 752], False))
        self.assertIsNone(self.api._drawer_dock)
        place.reset_mock()
        webui._drawer_dropped(self.api, [600, 100, 320, 600], place, displays)
        place.assert_not_called()
        self.assertEqual(webui.backends.read_settings(self.store.data)["drawer_bounds"], [600, 100, 320, 600])
        webui._drawer_dropped(self.api, [959, 1, 320, 752], place, displays[:1])  # a docked one nudged by a pixel
        place.assert_called_once_with([960, 0, 320, 752])
        self.assertEqual((self.api._drawer_dock, self.api._drawer_side), ([0, 0, 1280, 800], "right"))
        place.reset_mock()
        webui._drawer_dropped(self.api, [3, 200, 320, 600], place, displays[:1])   # at the left edge
        place.assert_called_once_with([0, 0, 320, 752])
        saved = webui.backends.read_settings(self.store.data)
        self.assertEqual((saved["drawer_bounds"], saved["drawer_docked"]),
                         ([0, 0, 320, 752], {"monitor": [0, 0, 1280, 800], "side": "left"}))
        self.assertEqual((self.api._drawer_dock, self.api._drawer_side), ([0, 0, 1280, 800], "left"))
        place.reset_mock()
        webui._drawer_dropped(self.api, [3, 200, 320, 600], place, displays)       # the left one is not inner
        place.assert_called_once_with([0, 0, 320, 752])
        webui._drawer_dropped(self.api, [1100, 200, 320, 600], place, displays)    # the inner right one is
        self.assertIsNone(self.api._drawer_dock)
        self.assertEqual(self.api._drawer_side, "left")       # kept for a later dock on the primary display
        saved = webui.backends.read_settings(self.store.data)
        self.assertEqual((saved["drawer_docked"], saved["drawer_side"]), (False, "left"))   # and for the next start

    def test_a_floating_sidebar_keeps_the_side_it_was_docked_to_across_a_restart(self):
        # R-N6: docked at the left, dragged away, started again: it floats where it was left, and docks at the left
        # where its place is lost; dragged back to an edge it takes that edge, as before.
        from unittest.mock import MagicMock
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752))]
        place = Mock()
        webui._drawer_dropped(self.api, [3, 200, 320, 600], place, displays)      # docked at the left
        webui._drawer_dropped(self.api, [600, 100, 320, 600], place, displays)    # dragged away: floats
        saved = webui.backends.read_settings(self.store.data)
        self.assertEqual((saved["drawer_docked"], saved["drawer_side"]), (False, "left"))
        self.api._drawer_side = "right"                                            # as in a new process
        binding = Mock(screens=[])
        binding.create_window.side_effect = [MagicMock(), MagicMock()]
        with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                patch.object(webui, "_monitors", return_value=displays):
            webui._start_shell(binding, self.api, lock.token, None, None)
        self.assertEqual((self.api._drawer_rect, self.api._drawer_dock, self.api._drawer_side),
                         ([600, 100, 320, 600], None, "left"))
        self.api._drawer_rect = [-900, 200, 320, 600]                            # its display gone meanwhile
        with patch.object(sys, "platform", "linux"):
            webui._fit_drawer(self.api, Mock(), displays)
        self.assertEqual((self.api._drawer_rect, self.api._drawer_dock, self.api._drawer_side),
                         ([0, 0, 320, 752], [0, 0, 1280, 800], "left"))
        webui._drawer_dropped(self.api, [958, 100, 320, 600], place, displays)    # to the right edge: docked there
        self.assertEqual((self.api._drawer_dock, self.api._drawer_side), ([0, 0, 1280, 800], "right"))
        self.assertEqual(webui.backends.read_settings(self.store.data)["drawer_side"], "right")
        # Docked at the left and floating again, started where its place is lost and a display is beside the left
        # of the primary one: on the right, as before there were sides, not between the two displays.
        webui._drawer_dropped(self.api, [3, 200, 320, 600], place, displays)
        webui._drawer_dropped(self.api, [600, 100, 320, 600], place, displays)
        self.assertEqual(webui.backends.read_settings(self.store.data)["drawer_side"], "left")
        webui.backends.update_settings(self.store.data, {"drawer_bounds": [5000, 200, 320, 600]})   # its place gone
        beside = displays + [((-1920, 0, 0, 1080), (-1920, 0, 0, 1040))]
        binding = Mock(screens=[])
        binding.create_window.side_effect = [MagicMock(), MagicMock()]
        with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                patch.object(webui, "_monitors", return_value=beside):
            webui._start_shell(binding, self.api, lock.token, None, None)
        self.assertEqual((self.api._drawer_rect, self.api._drawer_dock, self.api._drawer_side),
                         ([960, 0, 320, 752], [0, 0, 1280, 800], "right"))

    def test_windows_keeps_the_sidebar_where_the_move_loop_released_it(self):
        from types import SimpleNamespace as NS
        from unittest.mock import MagicMock
        form, card = MagicMock(), Mock(motion=Mock(origin=None))
        form.WindowState = "Normal"
        form.Bounds = NS(X=1419, Y=21, Width=480, Height=1086)
        user = Mock()
        user.GetDpiForWindow.return_value = 144
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752))]
        events = form.ResizeBegin, form.ResizeEnd  # `+=` rebinds the attributes to its result
        with patch.object(webui, "_user32", return_value=user), patch.object(webui, "_monitors", return_value=displays), \
                patch.object(webui, "_drawer_dropped") as dropped:
            webui._watch_drawer_drop(form, self.api, card)
            begin, end = (event.__iadd__.call_args.args[0] for event in events)
            begin(form, None)
            end(form, None)  # pressed without moving
            dropped.assert_not_called()
            begin(form, None)
            form.Bounds = NS(X=600, Y=150, Width=480, Height=1086)
            card.motion.origin = (1, 2)  # an open animation would put it back
            end(form, None)
            dropped.assert_not_called()
            card.motion.origin = None
            end(form, None)
            (api, rect, place, monitors), _ = dropped.call_args
            self.assertEqual((api, rect, monitors), (self.api, [400, 100, 320, 724], displays))
            place([946, 14, 320, 724])
            form.SetBounds.assert_called_once_with(1419, 21, 480, 1086)
            dropped.reset_mock()
            begin(form, None)
            form.WindowState = "Minimized"
            end(form, None)
            dropped.assert_not_called()

    def test_drag_area_press_starts_the_system_move_loop_on_windows_only(self):
        window, card = Mock(), Mock(visible=True, closing=False, motion=Mock(origin=None))
        self.api._window, self.api._drawer_card = window, card
        with patch.object(webui, "_win_drag") as drag, patch.object(sys, "platform", "win32"):
            self.assertEqual(self.api.client_window_drag("drawer"), {"ok": True, "moving": True})
            drag.assert_called_once_with(window.native)
            for state in (dict(visible=False), dict(closing=True), dict(motion=Mock(origin=(0, 0)))):
                with patch.multiple(card, **state):
                    self.assertEqual(self.api.client_window_drag("drawer"), {"ok": True, "moving": False})
            self.assertFalse(self.api.client_window_drag("chat")["ok"])     # no chat window yet
            self.assertFalse(self.api.client_window_drag("setup")["ok"])
            self.assertFalse(self.api.client_window_drag()["ok"])
            drag.assert_called_once()
        with patch.object(webui, "_win_drag") as drag, patch.object(sys, "platform", "darwin"):
            self.assertEqual(self.api.client_window_drag("drawer"), {"ok": True, "moving": False})
            drag.assert_not_called()

    def test_system_move_loop_starts_from_the_cursor_while_the_primary_button_is_down(self):
        from types import SimpleNamespace as NS
        form, user = Mock(), Mock()
        form.Handle.ToInt64.return_value = 0x7FFF00001234  # a 64-bit handle stays whole
        form.BeginInvoke.side_effect = lambda action: action()

        def cursor(point):
            point._obj.x, point._obj.y = -300, 20
            return True
        user.GetCursorPos.side_effect = cursor
        with patch.object(webui, "_user32", return_value=user), \
                patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn)}):
            for swapped, down, expected in ((0, {1}, True), (1, {2}, True), (0, {2}, False), (1, {1}, False)):
                user.reset_mock()
                user.GetSystemMetrics.return_value = swapped
                user.GetAsyncKeyState.side_effect = lambda key: -32768 if key in down else 0
                webui._win_drag(form)
                if expected:
                    user.ReleaseCapture.assert_called_once_with()
                    user.SendMessageW.assert_called_once_with(0x7FFF00001234, 0xA1, 2, (-300 & 0xffff) | (20 << 16))
                else:
                    user.SendMessageW.assert_not_called()
                    user.ReleaseCapture.assert_not_called()

    def test_mac_page_drag_release_is_kept_on_the_card_worker(self):
        card = Mock(motion=Mock(origin=None))
        card.motion.bounds.return_value = [1150, 40, 320, 800]
        self.api._window, self.api._drawer_card = Mock(), card
        with patch.object(sys, "platform", "darwin"):
            self.assertEqual(self.api.client_window_moved("drawer"), {"ok": True})
        (task, args), = card.queue.put.call_args.args
        displays = [((0, 0, 1440, 900), (0, 25, 1440, 900))]
        with patch.object(webui, "_monitors", return_value=displays), patch.object(webui, "_drawer_dropped") as dropped:
            card.motion.origin = (0, 0)
            task(*args)
            dropped.assert_not_called()
            card.motion.origin = None
            task(*args)
        dropped.assert_called_once_with(self.api, [1150, 40, 320, 800], card.motion.place, displays)
        card.queue.reset_mock()
        with patch.object(sys, "platform", "win32"):
            self.assertEqual(self.api.client_window_moved("drawer"), {"ok": True})
        card.queue.put.assert_not_called()

    def test_windows_keeps_the_chat_card_where_it_was_moved_or_resized(self):
        from types import SimpleNamespace as NS
        from unittest.mock import MagicMock
        form, card = MagicMock(), Mock(motion=Mock(origin=None))
        form.WindowState = "Normal"
        form.Bounds = NS(X=219, Y=24, Width=960, Height=1080)
        self.api._chat_rect = [146, 16, 640, 720]
        saved = lambda: webui.backends.read_settings(self.store.data).get("chat_bounds")
        events = form.ResizeBegin, form.ResizeEnd
        with patch.object(webui, "_form_scale", return_value=1.5):
            webui._watch_chat_bounds(form, self.api, card)
            begin, end = (event.__iadd__.call_args.args[0] for event in events)
            self.api._chat_rect = [0, 0, 640, 720]  # Windows moved it meanwhile; a click on the head
            begin(form, None)
            end(form, None)
            self.assertIsNone(saved())
            begin(form, None)
            form.Bounds = NS(X=-900, Y=150, Width=1215, Height=981)  # dragged by the head
            card.motion.origin = (1, 2)
            end(form, None)
            self.assertIsNone(saved())
            card.motion.origin = None
            end(form, None)
            self.assertEqual((saved(), self.api._chat_rect), ([-600, 100, 810, 654], [-600, 100, 810, 654]))
            begin(form, None)
            form.Bounds = NS(X=-900, Y=150, Width=1500, Height=981)  # wider by an edge
            end(form, None)
            self.assertEqual(saved(), [-600, 100, 1000, 654])
            begin(form, None)
            form.WindowState = "Maximized"
            end(form, None)
            self.assertEqual(saved(), [-600, 100, 1000, 654])

    def test_mac_keeps_the_chat_card_after_a_page_drag_or_a_resize(self):
        card = Mock(motion=Mock(origin=None))
        card.motion.bounds.return_value = [200, 120, 700, 600]
        self.api._chat_window, self.api._chat_card = Mock(), card
        self.api._chat_rect = [400, 90, 640, 720]
        saved = lambda: webui.backends.read_settings(self.store.data).get("chat_bounds")
        with patch.object(sys, "platform", "darwin"):
            self.assertEqual(self.api.client_window_moved("chat"), {"ok": True})
        (task, args), = card.queue.put.call_args.args
        card.motion.bounds.return_value = [400, 90, 640, 720]  # dropped back where it was
        task(*args)
        self.assertIsNone(saved())
        card.motion.bounds.return_value = [200, 120, 700, 600]
        card.motion.origin = (0, 0)
        task(*args)
        self.assertIsNone(saved())
        card.motion.origin = None
        task(*args)
        self.assertEqual(saved(), [200, 120, 700, 600])
        card.motion.bounds.return_value = None  # the main thread did not answer
        task(*args)
        self.assertEqual(saved(), [200, 120, 700, 600])
        # A live resize reports every step; the frame is read once, after the steps pause.
        timers = []

        def timer(delay, function, args):
            timers.append(Mock(delay=delay, run=lambda: function(*args)))
            return timers[-1]
        self.api._chat_resize = None
        with patch.object(webui, "Timer", side_effect=timer):
            webui._mac_chat_resized(self.api, card, 700, 610)
            webui._mac_chat_resized(self.api, card, 700, 640)
        first, last = timers
        first.cancel.assert_called_once_with()
        last.cancel.assert_not_called()
        self.assertEqual((last.delay, last.daemon, self.api._chat_resize), (0.5, True, last))
        last.start.assert_called_once_with()
        card.queue.reset_mock()
        last.run()
        card.queue.put.assert_called_once_with((webui._mac_window_moved, (self.api, "chat", card)))

    def test_minimized_chat_card_comes_back_where_it_was_left(self):
        from unittest.mock import call
        window, card = Mock(), Mock()
        self.api._chat_card = card
        show = webui._chat_reveal(window, self.api)
        with patch.object(sys, "platform", "win32"):
            window.native.WindowState = "Minimized"           # Win+D: Show and Activate alone leave it there
            show()
            # Shown first: a card put away while minimized is hidden, and a hidden form only records a state.
            self.assertEqual(window.method_calls, [call.show(), call.restore()])
            window.reset_mock()
            window.native.WindowState = "Normal"
            show()
            self.assertEqual(window.method_calls, [call.show()])
        window.reset_mock()
        with patch.object(sys, "platform", "darwin"):
            show()
        card.motion.deminiaturize.assert_called_once_with()
        self.assertEqual(window.method_calls, [call.show()])

    def test_open_docked_sidebar_follows_a_changed_work_area(self):
        from types import SimpleNamespace as NS
        window, card = Mock(), Mock(visible=True, closing=False, motion=Mock(origin=None))
        window.native.Invoke.side_effect = lambda action: action()
        self.api._window, self.api._drawer_card = window, card
        self.api._drawer_rect, self.api._drawer_dock = [960, 0, 320, 752], [0, 0, 1280, 800]
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752))]
        with patch.object(sys, "platform", "win32"), patch.object(webui, "_win_monitors", return_value=displays), \
                patch.object(webui, "_set_form_rect") as place, \
                patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn)}):
            webui._redock(self.api)
            place.assert_not_called()
            displays[0] = ((0, 0, 1280, 800), (0, 40, 1280, 800))  # the taskbar moved to the top
            for state in (dict(visible=False), dict(closing=True), dict(motion=Mock(origin=(0, 0)))):
                with patch.multiple(card, **state):
                    webui._redock(self.api)
            window.native.WindowState = "Minimized"  # placed when it shows again
            webui._redock(self.api)
            window.native.WindowState = "Normal"
            self.api._drawer_open = False
            webui._redock(self.api)
            self.api._drawer_open = True
            self.api._drawer_dock = None
            webui._redock(self.api)
            place.assert_not_called()
            self.api._drawer_dock = [0, 0, 1280, 800]
            webui._redock(self.api)
            place.assert_called_once_with(window.native, [960, 40, 320, 760])
            self.assertEqual(self.api._drawer_rect, [960, 40, 320, 760])

    def test_floating_only_beside_a_new_display_it_docks_again_once_that_display_is_gone(self):
        from types import SimpleNamespace as NS
        window, card = Mock(), Mock(visible=True, closing=False, motion=Mock(origin=None))
        window.native.WindowState = "Normal"
        window.native.Invoke.side_effect = lambda action: action()
        api = self.api
        api._window, api._drawer_card = window, card
        api._drawer_rect, api._drawer_dock = [960, 0, 320, 752], [0, 0, 1280, 800]
        laptop = ((0, 0, 1280, 800), (0, 0, 1280, 752))
        beside = ((1280, 0, 2560, 1024), (1280, 0, 2560, 976))
        displays = [laptop, beside]
        with patch.object(sys, "platform", "win32"), \
                patch.object(webui, "_display_list", side_effect=lambda: list(displays)), \
                patch.object(webui, "_monitors", side_effect=lambda webview=None: list(displays)), \
                patch.object(webui, "_set_form_rect") as place, patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn)}):
            webui._redock(api)                         # a display on its right: that side is inner, it floats
            self.assertEqual((api._drawer_dock, api._drawer_inner), (None, [0, 0, 1280, 800]))
            webui._redock(api)
            self.assertIsNone(api._drawer_dock)
            displays.remove(beside)                    # unplugged: an outer side again, docked again
            webui._redock(api)
            self.assertEqual((api._drawer_dock, api._drawer_inner), ([0, 0, 1280, 800], None))
            place.assert_not_called()                  # where it was: nothing to move
            displays.append(beside)
            webui._redock(api)
            displays[0] = ((0, 0, 1280, 800), (0, 40, 1280, 800))   # the taskbar moved meanwhile
            displays.remove(beside)
            webui._redock(api)
            place.assert_called_once_with(window.native, [960, 40, 320, 760])
            # Floating beside the display, the user drags it elsewhere: it stays where they left it.
            displays.append(beside)
            webui._redock(api)
            webui._drawer_dropped(api, [400, 100, 320, 600], Mock(), displays)
            displays.remove(beside)
            webui._redock(api)
            self.assertEqual((api._drawer_dock, api._drawer_inner), (None, None))
            # Closed in the tray meanwhile, it docks again when it shows (_fit_drawer).
            api._drawer_rect, api._drawer_dock, api._drawer_open = [960, 0, 320, 752], [0, 0, 1280, 800], False
            displays[0] = laptop
            displays.append(beside)
            webui._redock(api)                         # closed: not looked at
            self.assertEqual(api._drawer_dock, [0, 0, 1280, 800])
            drawer = Mock()
            reveal = webui._drawer_reveal(drawer, Mock(), api)
            reveal()
            self.assertEqual((api._drawer_dock, api._drawer_inner, api._drawer_rect),
                             (None, [0, 0, 1280, 800], [960, 0, 320, 752]))
            displays.remove(beside)
            reveal()
            self.assertEqual((api._drawer_dock, api._drawer_inner), ([0, 0, 1280, 800], None))

    def test_started_beside_a_display_on_its_docked_side_it_floats_until_the_side_is_outer(self):
        from unittest.mock import MagicMock
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752)), ((1280, 0, 2560, 1024), (1280, 0, 2560, 976))]
        for kept, inner in (({"monitor": [0, 0, 1280, 800], "side": "right"}, [0, 0, 1280, 800]),
                            (False, None)):                # floating by choice, its place gone: not docked later
            with self.subTest(kept=kept):
                webui.backends.update_settings(self.store.data, {"drawer_docked": kept, "drawer_bounds": [-900, 0, 320, 600]})
                self.api._drawer_inner = None
                binding = Mock(screens=[])
                binding.create_window.side_effect = [MagicMock(), MagicMock()]
                with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                        patch.object(webui, "_monitors", return_value=displays):
                    webui._start_shell(binding, self.api, lock.token, None, None)
                self.assertEqual((self.api._drawer_rect, self.api._drawer_dock, self.api._drawer_inner),
                                 ([960, 0, 320, 752], None, inner))

    @unittest.skipUnless(sys.platform == "win32", "Win32 display enumeration")
    def test_windows_lists_displays_in_logical_pixels_primary_first(self):
        import ctypes
        user = Mock()
        user.GetDpiForSystem.return_value = 144
        rows = {1: ((-2880, 0, 0, 1620), (-2880, 0, -90, 1620), 0), 2: ((0, 0, 1920, 1200), (0, 0, 1920, 1128), 1)}

        structures, visitors = [], []

        def info(monitor, ptr):
            structures.append(type(ptr._obj))
            bounds, work, flags = rows[monitor]
            ptr._obj.rcMonitor.left, ptr._obj.rcMonitor.top, ptr._obj.rcMonitor.right, ptr._obj.rcMonitor.bottom = bounds
            ptr._obj.rcWork.left, ptr._obj.rcWork.top, ptr._obj.rcWork.right, ptr._obj.rcWork.bottom = work
            ptr._obj.dwFlags = flags
            return 1
        user.GetMonitorInfoW.side_effect = info

        def enumerate_displays(dc, clip, visit, data):
            visitors.append(type(visit))
            return all(visit(m, None, None, 0) for m in (1, 2))
        user.EnumDisplayMonitors.side_effect = enumerate_displays
        with patch.object(webui, "_user32", return_value=user):
            for _ in range(2):
                self.assertEqual(webui._win_monitors(), [((0, 0, 1280, 800), (0, 0, 1280, 752)),
                                                         ((-1920, 0, 0, 1080), (-1920, 0, -60, 1080))])
            self.assertEqual(user.SetProcessDPIAware.call_count, 2)
            user.EnumDisplayMonitors.return_value, user.EnumDisplayMonitors.side_effect = 0, None
            with self.assertRaises(OSError):
                webui._win_monitors()
        # Python 3.13 keeps every ctypes pointer type for good, and an open docked sidebar lists the displays
        # every two seconds: the structure, the callback type and the function table are made once.
        self.assertEqual((len(structures), len(set(structures)), len(set(visitors))), (4, 1, 1))
        table = webui._user32()
        self.assertIs(table, webui._user32())
        self.assertIs(table.GetMonitorInfoW.argtypes[1], ctypes.POINTER(structures[0]))
        self.assertIs(table.EnumDisplayMonitors.argtypes[2], visitors[0])

    def test_mac_lists_displays_from_the_top_left_corner_of_the_primary_one(self):
        from types import SimpleNamespace as NS

        def rect(x, y, width, height):
            return NS(origin=NS(x=x, y=y), size=NS(width=width, height=height))

        def screen(frame, visible):
            return NS(frame=lambda: rect(*frame), visibleFrame=lambda: rect(*visible))
        # AppKit: origin at the primary display's bottom-left corner, y upwards. The primary display has the
        # menu bar (25) and the Dock (70); one display sits above it, one to its left and lower down.
        appkit = NS(NSScreen=NS(screens=lambda: [screen((0, 0, 1440, 900), (0, 70, 1440, 805)),
                                                 screen((0, 900, 1920, 1080), (0, 900, 1920, 1055)),
                                                 screen((-1280, -200, 1280, 1024), (-1200, -200, 1200, 999))]))
        card = Mock(motion=Mock(origin=None))
        card.motion.bounds.return_value = [1596, -900, 320, 600]  # released near the upper display's right edge
        with patch.dict(sys.modules, {"AppKit": appkit}), patch.object(sys, "platform", "darwin"):
            self.assertEqual(webui._monitors(), [((0, 0, 1440, 900), (0, 25, 1440, 830)),
                                                 ((0, -1080, 1920, 0), (0, -1055, 1920, 0)),
                                                 ((-1280, 76, 0, 1100), (-1200, 101, 0, 1100))])
            webui._mac_window_moved(self.api, "drawer", card)
        card.motion.place.assert_called_once_with([1600, -1055, 320, 1055])
        saved = webui.backends.read_settings(self.store.data)
        self.assertEqual((saved["drawer_bounds"], saved["drawer_docked"]),
                         ([1600, -1055, 320, 1055], {"monitor": [0, -1080, 1920, 0], "side": "right"}))

    def test_mac_reopen_places_the_sidebar_through_its_animator(self):
        from unittest.mock import call
        drawer, card = Mock(), Mock()
        self.api._drawer_card = card
        self.api._drawer_rect, self.api._drawer_dock = [1106, 39, 320, 822], [0, 0, 1440, 900]
        with patch.object(webui, "_monitors", return_value=[((0, 0, 1440, 900), (0, 25, 1440, 900))]), \
                patch.object(sys, "platform", "darwin"):
            webui._drawer_reveal(drawer, Mock(), self.api)()
        # pywebview's move would flip y with the primary display it saw when the window was made.
        card.motion.place.assert_called_once_with([1120, 25, 320, 875])
        self.assertEqual(drawer.method_calls, [call.show()])
        self.assertEqual(self.api._drawer_rect, [1120, 25, 320, 875])

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_drag_area_moves_the_window_but_not_from_its_buttons(self):
        script = r"""
const assert = require("node:assert/strict");
function element(tag, parent, role) {
  const el = {tag, parent, role, listeners: {}, classes: new Set(),
    addEventListener(type, fn, capture) { (this.listeners[type] = this.listeners[type] || []).push(fn); },
    closest(selector) {
      for (let n = this; n; n = n.parent) {
        if ((n.tag === "button" && selector.includes("button")) || (n.role && selector.includes(`[role='${n.role}']`))) return n;
      }
      return null;
    },
    contains(node) { for (let n = node; n; n = n.parent) if (n === this) return true; return false; }};
  el.classList = {toggle: (name, on) => on ? el.classes.add(name) : el.classes.delete(name),
                  remove: name => el.classes.delete(name)};
  return el;
}
function run(hash) {
  const calls = [];
  const winListeners = {};
  global.window = {location: {protocol: "file:", search: "", hash}, addEventListener(type, fn) {
    (winListeners[type] = winListeners[type] || []).push(fn); }};
  global.document = {readyState: "loading", documentElement: {setAttribute() {}}, querySelector() { return null; },
                     addEventListener() {}};
  global.window.pywebview = {api: new Proxy({}, {get: (t, name) => name === "then" ? undefined : (...args) => {
    calls.push([name, ...args]); return name === "client_handshake" ? {ok: true, language: "zh"} : {ok: true}; }})};
  delete require.cache[require.resolve("./mock.js")];
  require("./mock.js");
  const data = global.window.DotBridgeData;
  const region = element("div", null);
  const button = element("button", region);
  const icon = element("svg", button);
  // A popup opened from the bar (the chat card's member list) sits inside the region.
  const popup = element("div", region, "dialog");
  const line = element("span", popup);
  const menu = element("div", region, "menu");
  data.bindWindowDrag(region, "drawer");
  const fire = (target, button, extra = {}) => {
    const ev = Object.assign({target, button, screenX: 10, screenY: 10, prevented: false,
                              preventDefault() { this.prevented = true; }}, extra);
    (region.listeners.mousedown || []).forEach(fn => fn(ev));
    return ev;
  };
  return {calls, region, button, icon, popup, line, menu, fire, up: ev => (winListeners.mouseup || []).forEach(fn => fn(ev)),
          ready: () => (winListeners.pywebviewready || []).forEach(fn => fn())};
}
(async () => {
  const win = run("#drawer");
  win.ready();
  const pressed = win.fire(win.region, 0);
  assert.equal(pressed.prevented, true);
  win.fire(win.icon, 0);
  win.fire(win.button, 0);
  win.fire(win.region, 2);
  win.fire(win.region, 1);
  win.fire(win.popup, 0);
  win.fire(win.line, 0);
  win.fire(win.menu, 0);
  await new Promise(r => setTimeout(r, 20));
  assert.deepEqual(win.calls.filter(c => c[0].startsWith("client_window")), [["client_window_drag", "drawer"]]);
  assert.equal(win.region.classes.size, 0);

  const mac = run("#dotbridge-native");
  mac.ready();
  mac.fire(mac.button, 0);
  assert.equal(mac.region.classes.has("pywebview-drag-region"), false);
  mac.fire(mac.region, 2);
  assert.equal(mac.region.classes.has("pywebview-drag-region"), false);
  mac.fire(mac.region, 1);
  assert.equal(mac.region.classes.has("pywebview-drag-region"), false);
  mac.fire(mac.line, 0);
  assert.equal(mac.region.classes.has("pywebview-drag-region"), false);
  mac.fire(mac.region, 0);
  assert.equal(mac.region.classes.has("pywebview-drag-region"), true);
  mac.up({screenX: 11, screenY: 11});  // a click: nothing to keep
  assert.equal(mac.region.classes.has("pywebview-drag-region"), false);
  mac.fire(mac.region, 0);
  mac.up({screenX: 200, screenY: 90});
  await new Promise(r => setTimeout(r, 20));
  assert.deepEqual(mac.calls.filter(c => c[0].startsWith("client_window")), [["client_window_moved", "drawer"]]);

  const preview = run("");
  preview.fire(preview.region, 0);
  assert.equal(preview.region.listeners.mousedown, undefined);
})().catch(error => { console.error(error); process.exit(1); });
"""
        web = Path(webui.__file__).with_name("web") / "v2"
        result = subprocess.run(["node", "-e", i18n_prelude() + script], cwd=web, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_pin_switches_the_open_sidebar_in_place_and_is_kept(self):
        from types import SimpleNamespace as NS
        api = self.api
        self.assertEqual(api.client_drawer_pinned(), {"ok": True, "pinned": False})   # off by default
        self.assertEqual(api.set_drawer_pinned(True), {"ok": True, "pinned": True})   # no window yet
        self.assertIs(webui.backends.read_settings(self.store.data)["drawer_pinned"], True)
        self.assertEqual(api.client_drawer_pinned(), {"ok": True, "pinned": True})
        for bad in ("false", 0, None):
            self.assertFalse(api.set_drawer_pinned(bad)["ok"])
        self.assertIs(webui.backends.read_settings(self.store.data)["drawer_pinned"], True)
        form = Mock(TopMost=True)
        form.Invoke.side_effect = lambda action: action()
        api._window, api._drawer_card = Mock(native=form), Mock()
        windows = [patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn)})]
        with windows[0], windows[1]:
            self.assertTrue(api.set_drawer_pinned(False)["ok"])   # floating: a window like any other
            self.assertIs(form.TopMost, False)   # on the form's UI thread, the window is not recreated
            form.Invoke.assert_called_once()
            self.assertTrue(api.set_drawer_pinned(True)["ok"])
            self.assertIs(form.TopMost, True)
            api._drawer_dock = [0, 0, 1280, 800]
            self.assertTrue(api.set_drawer_pinned(False)["ok"])
            self.assertIs(form.TopMost, True)    # docked it stays above: what slides out at the edge must be seen
        card = api._drawer_card
        with patch.object(sys, "platform", "darwin"):
            api._drawer_dock = None
            self.assertTrue(api.set_drawer_pinned(True)["ok"])
            card.queue.put.assert_called_once_with((card.motion.pin, (True,)))
            self.assertTrue(api.set_drawer_pinned(False)["ok"])
        self.assertEqual(card.queue.put.call_args.args, ((card.motion.pin, (False,)),))
        self.assertEqual(api.client_drawer_pinned(), {"ok": True, "pinned": False})

    def test_unpinned_the_sidebar_is_above_other_windows_only_while_it_is_docked(self):
        api = self.api
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752))]
        docked, floating = [960, 0, 320, 752], [500, 100, 320, 600]
        for pinned, levels in ((False, [False, True]), (True, [])):   # one change each way; none for a pinned one
            with self.subTest(pinned=pinned):
                api._drawer_pinned, api._drawer_side, api._drawer_inner = pinned, "right", None
                api._drawer_rect, api._drawer_dock = docked, [0, 0, 1280, 800]
                seen = []
                with patch.object(webui, "_apply_on_top", side_effect=lambda a: seen.append(webui._drawer_on_top(a))):
                    for rect in (docked, floating, [520, 90, 320, 600], docked, docked):
                        webui._drawer_dropped(api, rect, Mock(), displays)
                self.assertEqual(seen, levels)

    def test_the_pin_never_saved_is_as_the_sidebar_was_before(self):
        # Before the pin kept the sidebar out it only kept it above other windows (drawer_on_top, on by default).
        docked = {"monitor": [0, 0, 1280, 800], "side": "right"}
        for saved, pinned in (({}, False), ({"drawer_docked": docked}, False), ({"drawer_docked": True}, False),
                              ({"drawer_docked": docked, "drawer_on_top": True}, False),
                              ({"drawer_docked": False}, True), ({"drawer_docked": False, "drawer_on_top": False}, False),
                              ({"drawer_docked": False, "drawer_pinned": False}, False),
                              ({"drawer_docked": docked, "drawer_pinned": True}, True),
                              ({"drawer_docked": False, "drawer_on_top": False, "drawer_pinned": True}, True),
                              ({"drawer_docked": docked, "drawer_pinned": "yes"}, False)):
            with self.subTest(saved=saved):
                self.assertIs(webui._saved_pin(saved), pinned)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_pin_button_shows_the_saved_state_and_reverts_a_failed_switch(self):
        script = r"""
const assert = require("node:assert/strict");
const tick = () => new Promise(resolve => setImmediate(resolve));
const elements = new Map();
function element() {
  const classes = new Set();
  return {
    style: {setProperty(key, value) { this[key] = value; }}, attrs: {}, classes,
    classList: {add(c) { classes.add(c); }, remove(c) { classes.delete(c); }, contains: c => classes.has(c),
                toggle(c, on) { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); }},
    addEventListener(name, fn) { this["on" + name] = fn; },
    setAttribute(name, value) { this.attrs[name] = value; }, getAttribute(name) { return this.attrs[name]; },
    querySelector() {}, querySelectorAll() { return []; }, appendChild() {}
  };
}
function get(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
global.setTimeout = () => {};
global.document = {getElementById: get, createElement: element, documentElement: element(), addEventListener() {},
  querySelectorAll: () => []};
global.window = {location: {protocol: "file:", search: "", hash: "#drawer"},
  addEventListener(name, fn) { this["on" + name] = fn; }};
let pinned = false, fail = false;
const calls = [];
window.pywebview = {api: {
  client_handshake: () => ({ok: true, language: "ja"}),
  client_drawer_pinned: () => ({ok: true, pinned}),
  set_language: () => ({ok: true}),
  set_drawer_pinned(value) {
    calls.push(value);
    if (fail) return {ok: false, error: "busy"};
    pinned = value;
    return {ok: true, pinned: value};
  }
}};
require("./mock.js");
window.onpywebviewready();
window.DotBridgeData.startCard = () => {};
require("./handoff_dialog.js");   // as drawer.html, before drawer.js
require("./workdir_field.js");
require("./discovered.js");
require("./drawer.js");
(async () => {
  await tick();
  const pin = get("drawer-pin-btn");
  assert.equal(pin.classes.has("is-pinned"), false);
  assert.equal(pin.attrs["aria-checked"], "false");
  assert.equal(pin.attrs["aria-label"], "サイドバーを固定");
  assert.match(pin.title, /^固定していません/);
  pin.onclick();
  assert.equal(pin.attrs["aria-checked"], "true");           // at once, before the answer
  await tick();
  assert.deepEqual(calls, [true]);
  assert.equal(pin.classes.has("is-pinned"), true);
  assert.match(pin.title, /^固定中/);
  fail = true;
  pin.onclick();
  await tick();
  assert.deepEqual(calls, [true, false]);
  assert.equal(pin.classes.has("is-pinned"), true);          // a failed switch goes back
  assert.equal(pin.attrs["aria-checked"], "true");
  assert.equal(get("toast").textContent, "busy");
  const language = get("setting-language");                  // the settings panel's language switch
  for (const [lang, label, title] of [["en", "Pin the sidebar", /^Pinned: /], ["zh", "钉住侧边栏", /^已钉住：/]]) {
    language.value = lang;
    language.onchange();
    await tick();
    assert.equal(pin.attrs["aria-label"], label);
    assert.match(pin.title, title);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_top_bar_ends_with_minimize_and_close(self):
        page = (WEB / "v2/drawer.html").read_text("utf-8")
        bar = page[page.index('<div class="drawer-top">'):page.index('<div class="app-update-banner-slot')]
        self.assertEqual(re.findall(r'<button[^>]* id="([^"]+)"', bar),
                         ["drawer-pin-btn", "drawer-notice-btn", "drawer-theme-btn", "drawer-minimize-btn",
                          "drawer-close-btn"])
        tag, attrs = page_element(bar, "drawer-close-btn")
        self.assertEqual((tag, attrs.get("type"), attrs.get("aria-label"), attrs.get("title")),
                         ("button", "button", "关闭侧边栏和聊天卡片", "关闭侧边栏和聊天卡片"))
        # Styled like the other icon buttons, and shown: a rule hiding them would leave no visible way to close.
        css = sheet("dotbridge.css")
        self.assertRegex(css, r"\n\.window-controls \{[^}]*\bdisplay: inline-flex;")
        self.assertRegex(css, r"\n\.window-btn \{[^}]*\bdisplay: inline-flex;[^}]*\bwidth: 28px;\s*height: 28px;")
        self.assertRegex(css, r"\n\.window-btn:hover \{[^}]*\bbackground: var\(--surface-hover\);")
        self.assertRegex(css, r"\n\.window-btn:focus-visible \{[^}]*\bbox-shadow: ")
        self.assertNotRegex(css, r"\.window-(?:btn|controls)\b[^{]*\{[^}]*\bdisplay: none")

    def test_minimize_button_minimizes_only_the_settled_sidebar(self):
        from types import SimpleNamespace as NS
        self.assertFalse(self.api.client_drawer_minimize()["ok"])  # no window yet
        seen = []
        form = Mock(WindowState="Normal")
        form.Invoke.side_effect = lambda action: seen.append((form.WindowState, action(), form.WindowState))
        card = Mock(visible=True, closing=False, motion=Mock(origin=None))
        self.api._window, self.api._drawer_card, self.api._present_chat = Mock(native=form), card, Mock()
        self.api._chat_open = True
        winforms = NS(FormWindowState=NS(Minimized="Minimized"))
        with patch.object(sys, "platform", "win32"), \
                patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn), "System.Windows.Forms": winforms}):
            for state in (dict(visible=False), dict(closing=True), dict(motion=Mock(origin=(0, 0)))):
                with patch.multiple(card, **state):
                    self.assertEqual(self.api.client_drawer_minimize(), {"ok": True, "minimizing": False})
            card.queue.put.assert_not_called()
            self.api._drawer_raised = webui.time.monotonic()      # the tray raised it a moment ago
            self.assertEqual(self.api.client_drawer_minimize(), {"ok": True, "minimizing": True})
            (task, args), = card.queue.put.call_args.args  # run on the card worker, after earlier steps
            with patch.object(card, "motion", Mock(origin=(0, 0))):
                task(*args)                                 # it began to open or close meanwhile
            self.assertEqual(seen, [])
            task(*args)
        self.assertEqual(seen, [("Normal", None, "Minimized")])  # set by the action run on the UI thread
        card.motion.miniaturize.assert_not_called()
        self.api._present_chat.assert_not_called()             # the chat card stays as it is
        self.assertTrue(self.api._drawer_open and self.api._chat_open)
        with patch.object(webui, "_drawer_buried", return_value=True):  # on the taskbar now: a tray click
            webui._toggle_requested(self.api, None)
        card.request.assert_called_once_with(True, started_ms=None)    # brings it back, does not put it away
        self.assertTrue(self.api._drawer_open and self.api._chat_open)
        with patch.object(sys, "platform", "darwin"):
            self.assertTrue(self.api.client_drawer_minimize()["minimizing"])
            (task, args), = card.queue.put.call_args.args
            task(*args)
        card.motion.miniaturize.assert_called_once_with()      # the animator, on the main thread
        self.assertEqual(len(seen), 1)
        with patch.object(sys, "platform", "linux"):
            self.assertEqual(self.api.client_drawer_minimize(), {"ok": True, "minimizing": False})

    def test_minimized_sidebar_comes_back_before_it_is_placed(self):
        from unittest.mock import call
        window, card = Mock(), Mock()
        self.api._drawer_card = card
        work = [((0, 0, 1280, 800), (0, 40, 1280, 800))]  # the taskbar moved while it was minimized
        # A minimized window keeps its place for later and ignores a move: bring it back, place it, show it.
        for system in ("win32", "darwin"):
            window.reset_mock()
            window.native.WindowState = "Minimized"
            self.api._drawer_rect, self.api._drawer_dock = [946, 14, 320, 724], [0, 0, 1280, 800]
            with patch.object(webui, "_monitors", return_value=work), patch.object(sys, "platform", system):
                webui._drawer_reveal(window, Mock(), self.api)()
            if system == "win32":
                self.assertEqual(window.method_calls,
                                 [call.restore(), call.resize(320, 760), call.move(960, 40), call.show()])
            else:
                self.assertEqual(card.motion.method_calls, [call.deminiaturize(), call.place([960, 40, 320, 760])])
                self.assertEqual(window.method_calls, [call.show()])

    def test_close_button_puts_away_in_the_tray_or_quits(self):
        # The question that comes first, and Alt+F4: tests/test_leaving.py.
        from unittest.mock import MagicMock
        from swall.state import read_json
        self.assertFalse(self.api.client_drawer_close()["ok"])  # no windows yet
        tray = health.hold(self.store.data / health.TRAY_LOCK)
        self.addCleanup(tray.close)
        binding = Mock(screens=[])
        drawer, chat = MagicMock(), MagicMock()
        binding.create_window.side_effect = [drawer, chat]
        closing = drawer.events.closing  # "+=" replaces the attribute with what __iadd__ returns
        resident = Mock(stopped=Event())
        started, let_go = [], []

        class Now:  # a thread whose work is done by start(): what it began is known when the call returns
            def __init__(self, target, args=(), kwargs=None, name=None, daemon=None):
                self.run = lambda: target(*args, **kwargs or {})
                started.append((target, daemon))

            def start(self):
                self.run()

        def start(worker, **options):
            close_window = closing.__iadd__.call_args.args[0]  # what closing the window (Alt+F4) runs
            drawer.destroy.side_effect = lambda: let_go.append(close_window())  # Windows: Close raises closing
            self.api._resident = resident                       # the running tray hosts both windows
            self.assertTrue(self.api.open_chat(self.item["repo"])["ok"])
            with self.api._write_lock:                          # a write in progress does not keep them
                self.assertEqual(self.api.client_drawer_close("tray"), {"ok": True, "action": "tray"})
            self.assertFalse(self.api._drawer_open or self.api._chat_open)  # put away together, as a tray click
            self.assertEqual(self.api._chat_restore["group"], self.item["repo"])
            self.assertIs(close_window(), False)                # the same as closing the window there
            self.assertFalse(self.api._leaving.over or drawer.destroy.called or chat.destroy.called)
            resident.quit.assert_not_called()
            self.assertEqual(self.api.client_drawer_close("quit"), {"ok": True, "action": "quit"})
            resident.quit.assert_called_once_with()
            self.assertIn((chat.destroy, True), started)        # both windows close, off the bridge thread
            self.assertIn((drawer.destroy, True), started)
            self.assertEqual(let_go, [None])                    # its own closing then lets the sidebar go
            self.assertTrue(self.api._leaving.over)
            self.assertIs(read_json(lock.path)["closing"], True)
            closed_at = self.api._closed_at
            self.assertEqual(self.api.client_drawer_close(), {"ok": True, "action": "quit"})  # a second click
            self.assertEqual((drawer.destroy.call_count, chat.destroy.call_count, self.api._closed_at),
                             (1, 1, closed_at))

        binding.start.side_effect = start
        with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                patch.object(webui, "Thread", Now), \
                patch.object(webui, "_monitors", return_value=[((0, 0, 1280, 800), (0, 0, 1280, 752))]):
            webui._start_shell(binding, self.api, lock.token, None, None)
        binding.start.assert_called_once()

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_window_buttons_minimize_or_close_the_sidebar_in_three_languages(self):
        script = r"""
const assert = require("node:assert/strict");
const tick = () => new Promise(resolve => setImmediate(resolve));
const elements = new Map();
function element() {
  const classes = new Set();
  return {
    style: {setProperty(key, value) { this[key] = value; }}, attrs: {}, classes,
    classList: {add(c) { classes.add(c); }, remove(c) { classes.delete(c); }, contains: c => classes.has(c),
                toggle(c, on) { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); }},
    addEventListener(name, fn) { this["on" + name] = fn; },
    setAttribute(name, value) { this.attrs[name] = value; }, getAttribute(name) { return this.attrs[name]; },
    querySelector() {}, querySelectorAll() { return []; }, appendChild() {}
  };
}
function get(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
global.setTimeout = () => {};
global.document = {getElementById: get, createElement: element, documentElement: element(), addEventListener() {},
  querySelectorAll: () => []};
global.window = {location: {protocol: "file:", search: "", hash: "#drawer"},
  addEventListener(name, fn) { this["on" + name] = fn; }};
let fail = false;
const calls = [];
window.pywebview = {api: {
  client_handshake: () => ({ok: true, language: "ja"}),
  client_drawer_pinned: () => ({ok: true, pinned: true}),
  set_language: () => ({ok: true}),
  client_drawer_minimize() { calls.push("minimize"); return fail ? {ok: false, error: "busy"} : {ok: true, minimizing: true}; },
  client_drawer_close() { calls.push("close"); return fail ? {ok: false} : {ok: true, quit: false}; }
}};
get("drawer").classList.add("is-open");
require("./mock.js");
window.onpywebviewready();
window.DotBridgeData.startCard = () => {};
require("./handoff_dialog.js");   // as drawer.html, before drawer.js
require("./workdir_field.js");
require("./discovered.js");
require("./drawer.js");
(async () => {
  await tick();
  const minimize = get("drawer-minimize-btn"), close = get("drawer-close-btn");
  assert.equal(minimize.attrs["aria-label"], "サイドバーを最小化");
  assert.equal(minimize.title, "サイドバーを最小化");
  assert.equal(close.attrs["aria-label"], "サイドバーとチャットカードを閉じる");  // what closes, not only "close"
  assert.equal(close.title, "サイドバーとチャットカードを閉じる");
  minimize.onclick();
  close.onclick();
  await tick();
  assert.deepEqual(calls, ["minimize", "close"]);
  assert.equal(get("drawer").classes.has("is-open"), true);   // the backend hides or closes the window
  fail = true;
  minimize.onclick();
  await tick();
  assert.equal(get("toast").textContent, "busy");
  close.onclick();
  await tick();
  assert.equal(get("toast").textContent, "閉じられませんでした");
  assert.deepEqual(calls, ["minimize", "close", "minimize", "close"]);
  const language = get("setting-language");                  // the settings panel's language switch
  for (const [lang, small, shut] of [["en", "Minimize sidebar", "Close the sidebar and the chat card"],
                                     ["zh", "最小化侧边栏", "关闭侧边栏和聊天卡片"]]) {
    language.value = lang;
    language.onchange();
    await tick();
    assert.equal(minimize.attrs["aria-label"], small);
    assert.equal(minimize.title, small);
    assert.equal(close.attrs["aria-label"], shut);
    assert.equal(close.title, shut);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_chat_head_ends_with_the_sidebars_minimize_and_close(self):
        page = (WEB / "v2/chat.html").read_text("utf-8")
        css = sheet("dotbridge.css")
        # A device chat hides what only a group chat has, the two filters too, but never the window buttons:
        # the card keeps its minimize and close buttons in both modes.
        self.assertRegex(css, r"\n\.chat-window\.is-device-mode \.group-only-el \{\s*display: none")
        self.assertRegex(css, r"\n\.chat-window:not\(\.is-device-mode\) \.device-only-el \{\s*display: none")

        class Head(HTMLParser):
            def __init__(self):
                super().__init__()
                self.open, self.buttons = [], {}

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                self.open.append(set((attrs.get("class") or "").split()))
                if tag == "button":  # its own classes and those of every element around it
                    self.buttons[attrs.get("data-filter") or attrs["id"]] = set().union(*self.open)

            def handle_endtag(self, tag):
                self.open.pop()
        head = Head()
        head.feed(page[page.index("<main"):page.index("</header>")])
        mine = ("all", "pending", "chat-minimize-btn", "close-chat-btn")  # other head buttons belong to other tests
        self.assertEqual({name: ("chat-window" in classes, "group-only-el" in classes, "device-only-el" in classes)
                          for name, classes in head.buttons.items() if name in mine},
                         {"all": (True, True, False), "pending": (True, True, False),
                          "chat-minimize-btn": (True, False, False), "close-chat-btn": (True, False, False)})
        right = page[page.index('<div class="chat-head-right">'):page.index("</header>")]
        controls = right[right.index('<div class="window-controls">'):]
        # two filters, group switcher, search, a remote group's settings, then two window buttons
        self.assertEqual(right.count("<button"), 7)
        self.assertEqual(re.findall(r'<button class="window-btn" id="([^"]+)"', controls),
                         ["chat-minimize-btn", "close-chat-btn"])
        for button, label in (("chat-minimize-btn", "最小化聊天卡片"), ("close-chat-btn", "关闭聊天卡片")):
            tag, attrs = page_element(controls, button)
            self.assertEqual((tag, attrs.get("type"), attrs.get("aria-label"), attrs.get("title")),
                             ("button", "button", label, label))
        drawer = (WEB / "v2/drawer.html").read_text("utf-8")

        def icon(text, button):
            return re.search(r'id="%s"[^>]*>\s*(<svg.*?</svg>)' % button, text, re.S).group(1)
        self.assertEqual(icon(page, "chat-minimize-btn"), icon(drawer, "drawer-minimize-btn"))
        self.assertEqual(icon(page, "close-chat-btn"), icon(drawer, "drawer-close-btn"))
        # The sidebar's button rules, nothing of the chat card's own: the same size, hover and focus ring. They
        # end as far from the card's right edge (the bar's right padding less the pull of the controls).
        self.assertNotRegex(css, r"\.chat-head[^{]*\.window-btn")

        def px(selector, prop):
            rule = re.search(r"\n%s \{([^}]*)\}" % re.escape(selector), css).group(1)
            return [float(v) for v in re.search(r"\b%s: ([^;]+);" % prop, rule).group(1).replace("px", "").split()]
        sidebar = px(".drawer-top", "padding")[1] + px(".window-controls", "margin-right")[0]
        chat = px(".chat-head", "padding")[1] + px(".chat-head .window-controls", "margin-right")[0]
        self.assertEqual((sidebar, chat), (16, 16))

    def test_chat_minimize_button_minimizes_only_the_settled_chat_card(self):
        from types import SimpleNamespace as NS
        self.assertFalse(self.api.client_chat_minimize()["ok"])  # no window yet
        seen = []
        form = Mock(WindowState="Normal")
        form.Invoke.side_effect = lambda action: seen.append((form.WindowState, action(), form.WindowState))
        card = Mock(visible=True, closing=False, motion=Mock(origin=None))
        drawer = Mock(visible=True, closing=False, motion=Mock(origin=None))
        self.api._chat_window, self.api._chat_card = Mock(native=form), card
        self.api._window, self.api._drawer_card, self.api._slide_drawer = Mock(), drawer, Mock()
        self.api._drawer_open = self.api._chat_open = True
        winforms = NS(FormWindowState=NS(Minimized="Minimized"))
        with patch.object(sys, "platform", "win32"), \
                patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn), "System.Windows.Forms": winforms}):
            for state in (dict(visible=False), dict(closing=True), dict(motion=Mock(origin=(0, 0)))):
                with patch.multiple(card, **state):
                    self.assertEqual(self.api.client_chat_minimize(), {"ok": True, "minimizing": False})
            card.queue.put.assert_not_called()
            self.assertEqual(self.api.client_chat_minimize(), {"ok": True, "minimizing": True})
            (task, args), = card.queue.put.call_args.args  # run on the card's worker, after earlier steps
            with patch.object(card, "motion", Mock(origin=(0, 0))):
                task(*args)                                 # it began to open or close meanwhile
            self.assertEqual(seen, [])
            task(*args)
        self.assertEqual(seen, [("Normal", None, "Minimized")])  # set by the action run on the UI thread
        card.motion.miniaturize.assert_not_called()
        drawer.queue.put.assert_not_called()                     # the sidebar stays as it is
        self.api._slide_drawer.assert_not_called()
        self.api._window.native.Invoke.assert_not_called()
        self.assertTrue(self.api._drawer_open and self.api._chat_open)  # still open: opening it brings it back
        with patch.object(sys, "platform", "darwin"):
            self.assertTrue(self.api.client_chat_minimize()["minimizing"])
            (task, args), = card.queue.put.call_args.args
            task(*args)
        card.motion.miniaturize.assert_called_once_with()        # the animator, on the main thread
        drawer.motion.miniaturize.assert_not_called()
        self.assertEqual(len(seen), 1)
        with patch.object(sys, "platform", "linux"):
            self.assertEqual(self.api.client_chat_minimize(), {"ok": True, "minimizing": False})

    def test_minimized_chat_card_comes_back_from_the_sidebar_and_after_it_was_put_away(self):
        # Windows, with a form that behaves as WinForms does: a WindowState set on a hidden form is only
        # recorded (ShowWindow needs it visible), and Show uses SW_SHOWMINIMIZED for a recorded Minimized
        # but SW_SHOW for Normal, which leaves a minimized window on the taskbar. Once as a bare Card, once
        # on the real card's route: with an animator and a cloak a hidden card is shown cloaked, painted,
        # uncloaked, then animated from where the animator finds it (GetWindowRect: -32000 if minimized).
        from types import SimpleNamespace as NS
        from swall.presentation import Card

        class Form:
            def __init__(self):
                self.state, self.Visible, self.iconic = "Normal", False, False

            @property
            def WindowState(self):
                return self.state

            @WindowState.setter
            def WindowState(self, value):
                self.state = value
                if self.Visible:
                    self.iconic = value == "Minimized"

            def Invoke(self, action):
                action()

            def Show(self):
                self.Visible = True
                self.iconic = self.iconic or self.state == "Minimized"

        class Window:  # pywebview's window around that form
            def __init__(self, form):
                self.native, self.scripts = form, []

            def show(self):
                self.native.Show()

            def hide(self):
                self.native.Visible = False

            def restore(self):
                self.native.WindowState = "Normal"

            def evaluate_js(self, script, done):
                done(True if script.startswith("window.DotBridgeV2.prepare(") else {})

            def run_js(self, script):
                self.scripts.append(script)

            def set_title(self, title):
                pass

        group, peer = self.item["repo"], "1" * 32
        with self.store.edit() as state:  # a device chat opens in the same card
            state["devices"] = dict(status="active", repo=dict(me="2" * 32), messages={},
                                    members=[dict(id=peer, local=False, name="Desk")])
        winforms = NS(FormWindowState=NS(Minimized="Minimized"))
        for staged in (False, True):
            form, steps = Form(), []
            window = Window(form)
            seen = lambda: (form.Visible, form.iconic, form.WindowState)
            card = Card(window, "chat", self.store, webui._chat_reveal(window, self.api))
            self.addCleanup(card.close)
            if staged:  # as on Windows: an animator, a cloak and a paint before the reveal
                card.motion, card.cloak = Mock(origin=None), lambda on: steps.append(("cloak", on)) or True
                card.paint = lambda done: (steps.append(("paint",) + seen()), done(True))
                card.motion.frames.side_effect = lambda opened: steps.append(("frames", opened) + seen()) or iter(())
            self.api._chat_window, self.api._chat_card, self.api._present_chat = window, card, card.request
            self.api._drawer_card, self.api._slide_drawer = Mock(), Mock()

            def drain():  # until no step is left, also those a step queues behind this mark
                done = Event()

                def mark():
                    if card.queue.empty():
                        done.set()
                    else:
                        card.queue.put((mark, ()))
                card.queue.put((mark, ()))
                self.assertTrue(done.wait(2))
            with self.subTest(staged=staged), patch.object(sys, "platform", "win32"), \
                    patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn), "System.Windows.Forms": winforms}):
                card.loaded()
                self.assertTrue(self.api.open_chat(group)["ok"])
                drain()
                self.assertEqual(seen(), (True, False, "Normal"))
                self.assertTrue(self.api.client_chat_minimize()["minimizing"])
                drain()
                self.assertEqual(seen(), (True, True, "Minimized"))     # on the taskbar
                self.assertTrue(self.api.open_chat(group)["ok"])          # its group clicked in the sidebar
                drain()
                self.assertEqual(seen(), (True, False, "Normal"))        # back where it was
                self.assertTrue(self.api.client_chat_minimize()["minimizing"])
                drain()
                self.assertTrue(self.api.open_device_chat(peer)["ok"])   # or a device in Remote Sessions
                drain()
                self.assertEqual(seen(), (True, False, "Normal"))
                self.assertTrue(self.api.client_chat_minimize()["minimizing"])
                drain()
                self.assertTrue(self.api.toggle_drawer(False)["ok"])     # the tray puts both away
                drain()
                self.assertEqual(seen(), (False, True, "Minimized"))
                self.assertFalse(self.api._chat_open)
                self.assertTrue(self.api.toggle_drawer(True)["ok"])      # and brings both back
                drain()
                self.assertEqual(seen(), (True, False, "Normal"))        # shown, not left on the taskbar
                self.assertTrue(self.api._chat_open)
                self.assertIn("window.DotBridgeV2.refresh(true)", window.scripts)
                reveal = [("cloak", True), ("paint", True, False, "Normal"), ("cloak", False),
                          ("frames", True, True, False, "Normal")]
                # Staged: back from the taskbar while still cloaked, so the page paints and the animator starts
                # from the card's own place. Putting it away animates the minimized form (a real device check).
                put_away = [("frames", False, True, True, "Minimized")]
                self.assertEqual(steps, reveal + put_away + reveal if staged else [])
        self.assertIsNone(webui.backends.read_settings(self.store.data).get("chat_bounds"))

    def test_a_minimized_chat_card_keeps_its_saved_place(self):
        from types import SimpleNamespace as NS
        from unittest.mock import MagicMock
        saved = lambda: webui.backends.read_settings(self.store.data).get("chat_bounds")
        self.api._chat_rect = [146, 16, 640, 720]
        # Windows: a minimized form sits at -32000; a move or size loop that ends then keeps nothing.
        form, card = MagicMock(), Mock(motion=Mock(origin=None))
        form.WindowState = "Normal"
        form.Bounds = NS(X=146, Y=16, Width=640, Height=720)
        events = form.ResizeBegin, form.ResizeEnd  # "+=" replaces the attribute with what __iadd__ returns
        with patch.object(webui, "_form_scale", return_value=1.0):
            webui._watch_chat_bounds(form, self.api, card)
            begin, end = (event.__iadd__.call_args.args[0] for event in events)
            begin(form, None)                            # a move begins on the card in its normal state
            form.WindowState = "Minimized"               # and ends with it minimized
            form.Bounds = NS(X=-32000, Y=-32000, Width=240, Height=40)
            end(form, None)
            self.assertIsNone(saved())
            form.WindowState = "Normal"                  # the same end on a form in its normal state is kept
            form.Bounds = NS(X=200, Y=100, Width=700, Height=600)
            end(form, None)
        self.assertEqual(saved(), [200, 100, 700, 600])
        # macOS: a frame read after a resize step is not kept while the window is in the Dock.
        card = Mock(motion=Mock(origin=None))
        card.motion.bounds.return_value = [0, 900, 160, 90]
        card.motion.miniaturized.return_value = True
        webui._mac_window_moved(self.api, "chat", card)
        self.assertEqual(saved(), [200, 100, 700, 600])
        card.motion.miniaturized.return_value = None     # the main thread did not answer: kept as before
        webui._mac_window_moved(self.api, "chat", card)
        self.assertEqual(saved(), [0, 900, 160, 90])

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_chat_window_buttons_minimize_or_close_the_card_in_three_languages(self):
        script = r"""
const assert = require("node:assert/strict");
const tick = () => new Promise(resolve => setImmediate(resolve));
const settle = async () => { for (let i = 0; i < 20; i++) await tick(); };
const elements = new Map();
function element() {
  const classes = new Set();
  return {
    style: {setProperty(key, value) { this[key] = value; }}, attrs: {}, classes, children: [], dataset: {}, textContent: "", className: "",
    content: {firstElementChild: {cloneNode: element}},
    classList: {add(c) { classes.add(c); }, remove(c) { classes.delete(c); }, contains: c => classes.has(c),
                toggle(c, on) { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); }},
    addEventListener(name, fn) { this["on" + name] = fn; },
    setAttribute(name, value) { this.attrs[name] = value; }, getAttribute(name) { return this.attrs[name]; },
    removeAttribute(name) { delete this.attrs[name]; },
    appendChild(child) { this.children.push(child); return child; },
    removeChild(child) { this.children.splice(this.children.indexOf(child), 1); },
    get firstChild() { return this.children[0]; },
    contains() { return false; }, focus() {}, querySelector() {}, querySelectorAll() { return []; },
    getBoundingClientRect() { return {top: 0, bottom: 0, left: 0, right: 0, width: 0, height: 0}; }
  };
}
function get(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
global.setTimeout = () => 0;
global.clearTimeout = () => {};
global.setInterval = () => 0;
global.clearInterval = () => {};
global.requestAnimationFrame = () => 1;
global.document = {getElementById: get, createElement: element, createTextNode: element, documentElement: element(),
  addEventListener() {}, querySelectorAll: () => []};
global.window = {location: {protocol: "file:", search: "", hash: "#chat-window"},
  addEventListener(name, fn) { this["on" + name] = fn; }, getSelection: () => ({isCollapsed: true})};
let fail = false, answer;
const calls = [];
window.pywebview = {api: {
  client_handshake: () => ({ok: true, language: "ja"}),
  client_chat_target: () => ({ok: true, group: "team", label: "Team", filename: null, chat_open: true, version: 1}),
  chat_data: () => ({ok: true, group: "team", label: "Team", me: "me", members: [], messages: [], warnings: []}),
  get_state: () => new Promise(resolve => { answer = resolve; }),
  client_chat_minimize() { calls.push("minimize"); return fail ? {ok: false, error: "busy"} : {ok: true, minimizing: true}; },
  close_chat() { calls.push("close"); return fail ? {ok: false} : {ok: true, chat_open: false}; }
}};
require("./mock.js");
window.onpywebviewready();
require("./handoff_dialog.js"); require("./chat.js");
const minimize = get("chat-minimize-btn"), close = get("close-chat-btn");
const labels = () => [minimize.attrs["aria-label"], minimize.title, close.attrs["aria-label"], close.title];
(async () => {
  assert.deepEqual(labels(), ["最小化聊天卡片", "最小化聊天卡片", "关闭聊天卡片", "关闭聊天卡片"]);  // before connecting
  await settle();
  assert.deepEqual(labels(), ["チャットカードを最小化", "チャットカードを最小化", "チャットカードを閉じる",
                              "チャットカードを閉じる"]);       // the language the handshake gave
  answer({ok: true, language: "en", letters: [], warnings: []});  // switched in the sidebar since
  await settle();
  assert.deepEqual(labels(), ["Minimize chat card", "Minimize chat card", "Close chat card", "Close chat card"]);
  minimize.onclick();
  await settle();
  assert.deepEqual(calls, ["minimize"]);
  assert.equal(get("toast").textContent, "");                   // the backend minimizes the window
  fail = true;
  minimize.onclick();
  await settle();
  assert.equal(get("toast").textContent, "busy");
  close.onclick();
  await settle();
  assert.equal(get("toast").textContent, "Could not close the chat card");
  assert.deepEqual(calls, ["minimize", "minimize", "close"]);
  window.pywebview.api.client_chat_minimize = () => ({ok: false});
  window.pywebview.api.get_state = () => ({ok: true, language: "zh", letters: [], warnings: []});
  await window.DotBridgeV2.refresh();
  await settle();
  assert.deepEqual(labels(), ["最小化聊天卡片", "最小化聊天卡片", "关闭聊天卡片", "关闭聊天卡片"]);
  minimize.onclick();
  await settle();
  assert.equal(get("toast").textContent, "最小化失败");
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_chat_window_buttons_on_a_preview_page(self):
        script = r"""
const assert = require("node:assert/strict");
const tick = () => new Promise(resolve => setImmediate(resolve));
const settle = async () => { for (let i = 0; i < 20; i++) await tick(); };
const elements = new Map();
function element() {
  const classes = new Set();
  return {
    style: {setProperty(key, value) { this[key] = value; }}, attrs: {}, classes, children: [], dataset: {}, textContent: "", className: "",
    content: {firstElementChild: {cloneNode: element}},
    classList: {add(c) { classes.add(c); }, remove(c) { classes.delete(c); }, contains: c => classes.has(c),
                toggle(c, on) { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); }},
    addEventListener(name, fn) { this["on" + name] = fn; },
    setAttribute(name, value) { this.attrs[name] = value; }, getAttribute(name) { return this.attrs[name]; },
    removeAttribute(name) { delete this.attrs[name]; },
    appendChild(child) { this.children.push(child); return child; },
    removeChild(child) { this.children.splice(this.children.indexOf(child), 1); },
    get firstChild() { return this.children[0]; },
    contains() { return false; }, focus() {}, querySelector() {}, querySelectorAll() { return []; },
    getBoundingClientRect() { return {top: 0, bottom: 0, left: 0, right: 0, width: 0, height: 0}; }
  };
}
function get(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
global.setTimeout = () => 0;
global.clearTimeout = () => {};
global.setInterval = () => 0;
global.clearInterval = () => {};
global.requestAnimationFrame = () => 1;
global.document = {getElementById: get, createElement: element, createTextNode: element, documentElement: element(),
  addEventListener() {}, querySelectorAll: () => []};
// chat.html?preview=1 opened in a browser: there is no window behind the page.
global.window = {location: {protocol: "file:", search: "?preview=1&lang=ja", hash: ""},
  addEventListener(name, fn) { this["on" + name] = fn; }, getSelection: () => ({isCollapsed: true})};
require("./mock.js");
require("./handoff_dialog.js"); require("./chat.js");
const minimize = get("chat-minimize-btn"), close = get("close-chat-btn"), toast = get("toast");
(async () => {
  await settle();
  assert.equal(window.DotBridgeData.hasBackend(), false);
  assert.deepEqual([minimize.title, close.title], ["チャットカードを最小化", "チャットカードを閉じる"]);
  minimize.onclick();
  await settle();
  assert.equal(toast.textContent, "");                        // nothing to minimize and nothing to report
  close.onclick();
  await settle();
  assert.equal(toast.textContent, "チャットカードを閉じるよう要求しました");  // in the page's language
  window.onstorage({key: "dotbridge_v2_language", newValue: JSON.stringify("en")});  // the preview sidebar
  assert.deepEqual([minimize.title, close.title], ["Minimize chat card", "Close chat card"]);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_chat_window_buttons_follow_the_language_in_a_device_chat(self):
        script = r"""
const assert = require("node:assert/strict");
const tick = () => new Promise(resolve => setImmediate(resolve));
const settle = async () => { for (let i = 0; i < 20; i++) await tick(); };
const elements = new Map();
function element() {
  const classes = new Set();
  return {
    style: {setProperty(key, value) { this[key] = value; }}, attrs: {}, classes, children: [], dataset: {}, textContent: "", className: "",
    content: {firstElementChild: {cloneNode: element}},
    classList: {add(c) { classes.add(c); }, remove(c) { classes.delete(c); }, contains: c => classes.has(c),
                toggle(c, on) { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); }},
    addEventListener(name, fn) { this["on" + name] = fn; },
    setAttribute(name, value) { this.attrs[name] = value; }, getAttribute(name) { return this.attrs[name]; },
    removeAttribute(name) { delete this.attrs[name]; },
    appendChild(child) { this.children.push(child); return child; },
    removeChild(child) { this.children.splice(this.children.indexOf(child), 1); },
    get firstChild() { return this.children[0]; },
    contains() { return false; }, focus() {}, querySelector() {}, querySelectorAll() { return []; },
    getBoundingClientRect() { return {top: 0, bottom: 0, left: 0, right: 0, width: 0, height: 0}; }
  };
}
function get(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
global.setTimeout = () => 0;
global.clearTimeout = () => {};
global.setInterval = () => 0;
global.clearInterval = () => {};
global.requestAnimationFrame = () => 1;
global.document = {getElementById: get, createElement: element, createTextNode: element, documentElement: element(),
  addEventListener() {}, querySelectorAll: () => []};
global.window = {location: {protocol: "file:", search: "", hash: "#chat-window"},
  addEventListener(name, fn) { this["on" + name] = fn; }, getSelection: () => ({isCollapsed: true})};
const peer = "1".repeat(32), refreshed = [];
let language = "ja";
window.pywebview = {api: {
  client_handshake: () => ({ok: true, language: "ja"}),
  client_chat_target: () => ({ok: true, device: peer, label: "Desk", chat_open: true, version: 1}),
  client_theme: () => "light",
  client_preferences: () => ({ok: true, language})
}};
// A device chat fills the card through its own controller; the head and its window buttons stay chat.js's.
window.DotBridgeDevices = {createChatController: () => ({
  isActive: () => refreshed.length > 0, activePeerId: () => refreshed.at(-1),
  refresh: async id => { refreshed.push(id); }, exit() {}, onLanguageChange() {}, isModalOpen: () => false
})};
require("./mock.js");
window.onpywebviewready();
require("./handoff_dialog.js"); require("./chat.js");
const minimize = get("chat-minimize-btn"), close = get("close-chat-btn");
const labels = () => [minimize.attrs["aria-label"], minimize.title, close.attrs["aria-label"], close.title];
(async () => {
  await settle();
  assert.deepEqual(refreshed, [peer]);
  assert.deepEqual(labels(), ["チャットカードを最小化", "チャットカードを最小化", "チャットカードを閉じる",
                              "チャットカードを閉じる"]);
  language = "en";                                             // switched in the sidebar since
  await window.DotBridgeV2.refresh();
  await settle();
  assert.deepEqual(refreshed, [peer, peer]);
  assert.deepEqual(labels(), ["Minimize chat card", "Minimize chat card", "Close chat card", "Close chat card"]);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_footer_offers_the_hotkey_only_when_it_works(self):
        script = r"""
const assert = require("node:assert/strict");
const elements = new Map();
function element() {
  const classes = new Set();
  return {
    style: {setProperty(key, value) { this[key] = value; }}, attrs: {}, classes, children: [],
    classList: {add(c) { classes.add(c); }, remove(c) { classes.delete(c); }, contains: c => classes.has(c),
                toggle(c, on) { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); }},
    addEventListener(name, fn) { this["on" + name] = fn; },
    setAttribute(name, value) { this.attrs[name] = value; }, getAttribute(name) { return this.attrs[name]; },
    querySelector() {}, querySelectorAll() { return []; }, appendChild(child) { this.children.push(child); },
    removeChild() {}, insertBefore() {}, contains() { return false; }
  };
}
function get(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
global.setTimeout = () => {};
global.requestAnimationFrame = () => 1;
global.document = {getElementById: get, createElement: element, createTextNode: element, documentElement: element(),
  addEventListener() {}, querySelectorAll: () => []};
global.window = {location: {protocol: "file:", search: "", hash: "#drawer"},
  addEventListener(name, fn) { this["on" + name] = fn; }};
window.pywebview = {api: {client_handshake: () => ({ok: true})}};
require("./mock.js");
window.onpywebviewready();
const api = window.DotBridgeData;
let data = {ok: true, groups: [], pending: [], starred: [], reminder_mode: "normal", hotkey: "Alt+Z",
  status: {level: "ok", line: "ok", extra: []}, theme: "light", drawer_open: true, chat_open: false};
api.startCard = () => {};
api.drawer = async () => JSON.parse(JSON.stringify(data));
api.chatTarget = async () => null;
require("./handoff_dialog.js");   // as drawer.html, before drawer.js
require("./workdir_field.js");
require("./discovered.js");
require("./drawer.js");
(async () => {
  const hint = get("drawer-shortcut"), edge = get("edge-peek"), setting = get("hotkey-setting-val");
  const scan = () => window.DotBridgeV2.refresh();
  await scan();                                     // an older backend without the field: as before
  assert.equal(hint.textContent, "Alt+Z");
  assert.equal(hint.classes.has("is-hidden-el"), false);
  assert.equal(edge.attrs.title, "点击或按 Alt+Z 呼出 Dot Bridge");
  assert.equal(setting.textContent, "Alt+Z");
  data.hotkey_ready = false;                        // no tray: nothing registers the hotkey
  await scan();
  assert.equal(hint.classes.has("is-hidden-el"), true);
  assert.equal(hint.textContent, "");
  assert.equal(edge.attrs.title, "点击呼出 Dot Bridge");
  assert.equal(setting.textContent, "Alt+Z（暂不生效）");  // the setting still shows the configured key, and that it is idle
  data.hotkey_ready = true;                         // the tray started
  await scan();
  assert.equal(hint.classes.has("is-hidden-el"), false);
  assert.equal(hint.textContent, "Alt+Z");
  data.hotkey_ready = false;                        // a partial refresh carries it too and repaints the footer
  await window.DotBridgeV2.refresh({version: 1, groups: [], kinds: ["pending"]});
  assert.equal(hint.classes.has("is-hidden-el"), true);
  assert.equal(edge.attrs.title, "点击呼出 Dot Bridge");
  data.hotkey_ready = true;                         // back with the next full refresh
  await scan();
  assert.equal(hint.classes.has("is-hidden-el"), false);
  assert.equal(edge.attrs.title, "点击或按 Alt+Z 呼出 Dot Bridge");
  data.hotkey = "";                                 // switched off in the settings
  await scan();
  assert.equal(hint.textContent, "快捷键已关闭");
  assert.equal(edge.attrs.title, "点击呼出 Dot Bridge");
  assert.equal(setting.textContent, "已关闭");
  data.hotkey_ready = false;                        // switched off, and no tray either
  await scan();
  assert.equal(hint.classes.has("is-hidden-el"), true);
  assert.equal(setting.textContent, "已关闭");
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_the_tray_shows_the_update_or_the_notices_on_top_of_the_sidebar(self):
        script = r"""
const assert = require("node:assert/strict");
const elements = new Map();
function element() {
  const classes = new Set();
  return {
    style: {setProperty(key, value) { this[key] = value; }}, attrs: {}, classes, children: [], dataset: {},
    classList: {add(c) { classes.add(c); }, remove(c) { classes.delete(c); }, contains: c => classes.has(c),
                toggle(c, on) { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); }},
    addEventListener(name, fn) { this["on" + name] = fn; },
    setAttribute(name, value) { this.attrs[name] = value; }, getAttribute(name) { return this.attrs[name]; },
    removeAttribute(name) { delete this.attrs[name]; },
    querySelector(selector) { return selector === ".sheet-checkbox" ? element() : undefined; },   // a group to announce to
    get childNodes() { return this.children; },
    append(...children) { this.children.push(...children); },
    querySelectorAll() { return []; }, appendChild(child) { this.children.push(child); },
    removeChild() {}, insertBefore() {}, contains() { return false; }, focus() {}
  };
}
function get(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
global.setTimeout = () => {};
global.requestAnimationFrame = () => 1;
global.document = {getElementById: get, createElement: element, createTextNode: element, documentElement: element(),
  addEventListener() {}, querySelectorAll: () => [], contains: () => false};
global.window = {location: {protocol: "file:", search: "", hash: "#drawer"},
  addEventListener(name, fn) { this["on" + name] = fn; }};
window.pywebview = {api: {client_handshake: () => ({ok: true})}};
require("./mock.js");
window.onpywebviewready();
const api = window.DotBridgeData;
const data = {ok: true, groups: [{group: "o/a", label: "a"}], pending: [], starred: [], reminder_mode: "normal",
  hotkey: "Alt+Z", status: {level: "ok", line: "ok", extra: []}, theme: "light", drawer_open: true, chat_open: false};
let status = {ok: true, current: "1.0.0", available: "1.1.0", last_check: null};
let asked = 0;
api.startCard = () => {};
api.drawer = async () => JSON.parse(JSON.stringify(data));
api.chatTarget = async () => null;
api.updateStatus = async () => { asked += 1; return JSON.parse(JSON.stringify(status)); };
let previews = 0;
api.updatePreview = () => { previews += 1; return new Promise(() => {}); };
api.getSettings = async () => ({ok: true});
api.notices = async () => ({ok: true, notices: [], unread: 0});
api.adminGroups = async () => ({ok: true, groups: [{group: "o/a", label: "a", admin: true}]});
require("./handoff_dialog.js");   // as drawer.html, before drawer.js
require("./workdir_field.js");
require("./discovered.js");
require("./drawer.js");
const open = id => get(id).classes.has("is-open");
const settle = async () => { for (let i = 0; i < 10; i += 1) await new Promise(resolve => setImmediate(resolve)); };
(async () => {
  await window.DotBridgeV2.refresh();
  let before = asked;
  await window.DotBridgeV2.show("update");        // a new version: its update panel
  assert.equal(asked, before + 1);                // asked anew: the tray has just checked
  assert.equal(open("app-update-modal-backdrop"), true);
  assert.equal(open("settings-card"), false);
  get("app-update-modal-close-btn").onclick();
  assert.equal(open("app-update-modal-backdrop"), false);
  status = {ok: true, current: "1.0.0", available: null, last_check: null};
  await window.DotBridgeV2.show("update");        // nothing new: the settings, where the check says so
  await settle();                                 // they open once the preferences are here too
  assert.equal(open("app-update-modal-backdrop"), false);
  assert.equal(open("settings-card"), true);
  window.DotBridgeV2.show("notices");             // More settings holds no work: the notices take its place
  assert.equal(open("notice-sheet"), true);
  assert.equal(window.DotBridgeV2.show("unknown"), undefined);
  // What the user is doing stays: an announcement being written, a half-filled sheet, a card, an update panel.
  await settle();
  get("notice-announce-btn").onclick();
  const text = get("notice-announce-text"), compose = () => !get("notice-view-compose").classes.has("is-hidden-el");
  text.value = "draft of an announcement";
  text.oninput();
  assert.equal(compose(), true);
  window.DotBridgeV2.show("notices");
  status = {ok: true, current: "1.0.0", available: "1.1.0", last_check: null};
  before = asked;
  await window.DotBridgeV2.show("update");        // the banner learns of it
  assert.equal(asked, before + 1);
  assert.equal(open("app-update-modal-backdrop"), false);
  assert.deepEqual([text.value, compose(), open("notice-sheet")], ["draft of an announcement", true, true]);
  text.value = "";
  text.oninput();
  window.DotBridgeV2.show("notices");             // nothing written: back to the list
  assert.equal(compose(), false);
  get("notice-close-btn").onclick();
  get("open-add-group-btn").onclick();
  get("add-group-link").value = "o/half";
  window.DotBridgeV2.show("notices");
  await window.DotBridgeV2.show("update");
  assert.deepEqual([open("add-group-sheet"), get("add-group-link").value], [true, "o/half"]);
  assert.equal(open("notice-sheet"), false);
  assert.equal(open("app-update-modal-backdrop"), false);
  get("add-group-close-btn").onclick();
  get("remark-card").classList.add("is-open");    // unsaved nicknames, say
  await window.DotBridgeV2.show("update");
  window.DotBridgeV2.show("notices");
  assert.deepEqual([open("remark-card"), open("app-update-modal-backdrop"), open("notice-sheet")], [true, false, false]);
  get("remark-card").classList.remove("is-open");
  await window.DotBridgeV2.show("update");        // nothing open: the update panel
  assert.equal(open("app-update-modal-backdrop"), true);
  const started = previews;
  await window.DotBridgeV2.show("update");        // already open, perhaps installing: not started again
  assert.equal(previews, started);
  assert.equal(open("app-update-modal-backdrop"), true);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_card_requires_data_and_a_current_frame_before_reveal(self):
        from queue import Queue
        from swall.presentation import Card
        window, cloak, paint = Mock(), Mock(return_value=True), Queue()
        callbacks = Queue()
        window.evaluate_js.side_effect = lambda js, cb: callbacks.put(cb)
        card = Card(window, "drawer", self.store, window.show, cloak, paint.put)
        self.addCleanup(card.close)

        def drain():
            done = Event()
            card.queue.put((done.set, ()))
            self.assertTrue(done.wait(2))

        card.request(True)
        drain()
        window.show.assert_not_called()
        card.loaded()
        callbacks.get(timeout=1)(True)
        first = paint.get(timeout=1)
        cloak.assert_called_once_with(True)
        card.request(False)
        first(True)
        drain()
        window.hide.assert_called_once_with()
        self.assertNotIn(False, [call.args[0] for call in cloak.call_args_list])
        card.request(True)
        paint.get(timeout=1)(True)
        drain()
        cloak.assert_called_with(False)
        callbacks.get(timeout=1)({})
        card.request(False)
        close = callbacks.get(timeout=1)
        card.request(True)
        close({})
        drain()
        window.hide.assert_called_once_with()

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_preview_reads_previous_webview_preferences_and_writes_new_keys(self):
        script = r"""
const assert = require("node:assert/strict");
const storage = new Map([["sage_v2_theme", '"dark"']]);
global.window = {
  location: {protocol: "file:", search: "?preview=1", hash: ""},
  addEventListener() {},
  localStorage: {
    getItem: key => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, value)
  }
};
(async function () {
  require("./mock.js");
  assert.equal(await window.DotBridgeData.clientTheme(), "dark");
  await window.DotBridgeData.setTheme("light");
  assert.equal(storage.get("dotbridge_v2_theme"), '"light"');
  assert.equal(storage.get("sage_v2_theme"), '"dark"');
  delete require.cache[require.resolve("./mock.js")];
  require("./mock.js");
  assert.equal(await window.DotBridgeData.clientTheme(), "light");
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", check=True, timeout=10)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_viewed_notices_stay_read_across_scan(self):
        script = r"""
const assert = require("node:assert/strict");
const tick = () => new Promise(resolve => setImmediate(resolve));
const elements = new Map();
function element() {
  return {
    style: {setProperty(key, value) { this[key] = value; }}, classList: {add() {}, remove() {}, toggle() {}, contains() { return false; }},
    addEventListener(name, fn) { this["on" + name] = fn; },
    setAttribute() {}, getAttribute() {}, querySelector() {}, querySelectorAll() { return []; },
    children: [], childNodes: [], appendChild() {}, insertBefore() {}
  };
}
function get(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
global.setTimeout = () => {};
global.document = {getElementById: get, createElement: element, documentElement: element(), addEventListener() {}};
global.window = {location: {protocol: "file:", search: "", hash: "#drawer"},
  addEventListener(name, fn) { this["on" + name] = fn; }};
const rows = [{id: "a", kind: "announcement", read: false}, {id: "b", kind: "update", read: false}];
let busy = false, fail = false, checks = 0;
window.pywebview = {api: {
  client_handshake: () => ({ok: true}),
  client_notices: () => ({ok: true, unread: rows.filter(n => !n.read).length, notices: rows.map(n => ({...n}))}),
  // Both native writes take the same nonblocking lock.
  async admin_groups() {
    checks++;
    busy = true;
    await tick();
    busy = false;
    return {ok: true, groups: []};
  },
  client_mark_notices_read(ids) {
    if (busy || fail) return {ok: false, error: "busy"};
    // The next scan delivers another notice between display and write.
    if (rows.length === 3) rows.push({id: "d", kind: "update", read: false});
    for (const n of rows) if (!ids || ids.includes(n.id)) n.read = true;
    return {ok: true};
  }
}};
require("./mock.js");
window.onpywebviewready();
const api = window.DotBridgeData;
api.startCard = () => {};
api.chatTarget = api.drawer = async () => null;
require("./handoff_dialog.js");   // as drawer.html, before drawer.js
require("./workdir_field.js");
require("./discovered.js");
require("./drawer.js");
(async () => {
  const scan = () => window.DotBridgeV2.refresh({kinds: ["notices"]});
  const badge = get("drawer-notice-badge");
  await scan();
  assert.equal(badge.textContent, "2");
  const open = () => get("drawer-notice-btn").onclick();
  const close = () => get("notice-close-btn").onclick();
  // A refresh can capture unread rows and finish after the sheet closes.
  let finish;
  api.drawer = () => new Promise(resolve => { finish = resolve; });
  const pending = scan();
  await tick();
  open();
  await tick();
  close();
  assert.equal(checks, 1);
  finish(null);
  await pending;
  assert.equal(badge.textContent, "");
  api.drawer = async () => null;
  await scan();
  assert.equal(badge.textContent, "");
  rows.push({id: "c", kind: "announcement", read: false});
  await scan();
  assert.equal(badge.textContent, "1");
  assert.deepEqual(rows.map(n => n.read), [true, true, false]);

  fail = true;
  open();
  await tick();
  close();
  assert.equal(badge.textContent, "1");
  fail = false;
  open();
  await tick();
  close();
  await scan();
  assert.deepEqual(rows.map(n => n.read), [true, true, true, false]);
  assert.equal(badge.textContent, "1");
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", check=True, timeout=10)

    def test_setup_ai_copy_is_neutral_in_every_language(self):
        # AI 这一步只列本机已有的命令行工具（逐个状态由 tests/setup_preview.js 走一遍），文字不点名产品、不劝装，
        # 三种语言的键一一对应。查的是这一步和完成页摘要用到的全部文字（ai_*、sum_ai*、cli_* 和这一步的说明），
        # 一条也不例外：模型 API 表单里的协议名只出现在下拉菜单的选项里（API_FORMATS），不在文字表中。
        script = (WEB / "v2/setup.js").read_text("utf-8")
        start = [script.index("\n    " + lang + ": {\n") for lang in ("zh", "en", "ja")]
        blocks = [script[a:b] for a, b in zip(start, start[1:] + [script.index("\n  };\n", start[-1])])]
        catalogs = [dict(re.findall(r'(?m)^      (\w+): ("(?:[^"\\]|\\.)*"|\[(?:"(?:[^"\\]|\\.)*"|[^]"])*\])', block))
                    for block in blocks]
        keys = [set(re.findall(r"(?m)^      (\w+):", block)) for block in blocks]
        self.assertEqual(keys[0], keys[1])
        self.assertEqual(keys[0], keys[2])
        self.assertEqual(set(catalogs[0]), keys[0])
        products = re.compile(r"Claude|Codex|Antigravity|Anthropic|OpenAI|Gemini|DeepSeek")
        install = re.compile(r"(?i)install|安装|インストール|導入")
        for catalog in catalogs:
            shown = {key: value for key, value in catalog.items() if key.startswith(("ai_", "sum_ai", "cli_"))}
            shown["step_descs[3]"] = re.findall(r'"((?:[^"\\]|\\.)*)"', catalog["step_descs"])[3]
            self.assertGreater(len(shown), 50)
            for key in ("ai_choice_cli_desc", "ai_choice_api_desc", "ai_cli_recheck_hint", "ai_cli_none_found",
                        "ai_skip_desc", "ai_cli_confirm_intro", "cli_restart"):
                self.assertTrue(catalog[key].strip('"'), key)
            for key, value in shown.items():
                self.assertNotRegex(value, products, key)
                self.assertNotRegex(value, install, key)
            # Shown also when no command-line tool is on this computer, so they do not point at a CLI choice.
            for key in ("ai_skip_active_body", "sum_ai_unselected", "step_descs[3]"):
                self.assertNotIn("CLI", shown[key], key)
        for gone in ("ai_cli_install_btn", "ai_cli_not_installed", "ai_cli_confirm_install_title", "cli_missing"):
            self.assertNotIn(gone, keys[0])
        self.assertNotIn('"install"', script)
        # With no CLI found its choice card is hidden and the API card, which follows it, takes the whole row.
        page = (WEB / "v2/setup.html").read_text("utf-8")
        self.assertLess(page.index('id="ai-mode-cli-btn"'), page.index('id="ai-mode-api-btn"'))
        self.assertRegex((WEB / "v2/setup.css").read_text("utf-8"),
                         r"\n\.setup-choice-card\.is-hidden-el \+ \.setup-choice-card \{\s*grid-column: 1 / -1;\s*\}")

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_setup_health_and_project_folder_previews(self):
        script = r"""
const assert = require("node:assert/strict");
(async function () {
  for (const count of [0, 2]) {
    const search = "?preview=1&state=mixed&health=" + count;
    global.window = {location: {protocol: "file:", search}, addEventListener() {}};
    require("./i18n.js");
    for (const file of require("fs").readdirSync("./i18n")) require("./i18n/" + file);
    delete require.cache[require.resolve("./mock.js")];
    require("./mock.js");
    const api = window.DotBridgeData;
    assert.equal((await api.setupHealth()).length, count);
    const [linked, missing, unlinked] = await api.groupProjectFolders();
    assert.ok(linked.exists && linked.linked && !missing.exists && missing.linked);
    assert.ok(!unlinked.linked && unlinked.path === null);
    for (const row of [linked, missing, unlinked]) {
      assert.equal((await api.openProjectFolder(row.group)).ok, row.exists);
    }
    assert.equal((await api.openProjectFolder(linked.path)).ok, false);
    assert.equal((await api.linkWorkdir(unlinked.group, "/demo/work", false)).ok, false);
    const result = await api.linkWorkdir(unlinked.group, "/demo/work", true);
    assert.equal(result.project_folder.path, "/demo/work");
    const added = await api.addGroup("example-org/demo", "/demo/project", true);
    assert.equal(added.project_folder.path, "/demo/project");
    assert.deepEqual((await api.setupStatus()).project_folders, await api.groupProjectFolders());
    assert.deepEqual((await api.setupFinish()).project_folders, await api.groupProjectFolders());
    const saved = await api.apiSave({format: "openai", provider: "custom", label: "Demo", model: "demo",
        models: ["demo"], base_url: "https://example.invalid/v1"}, "canary-demo-3421");
    assert.equal(saved.ok, true);
    assert.match(saved.id, /^api-[a-f0-9]{8}$/);
    assert.ok(!JSON.stringify(await api.apiList()).includes("3421"));
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        subprocess.run(["node", "-e", script], cwd=WEB / "v2", check=True, timeout=10)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_setup_preview_and_native_handshake(self):
        subprocess.run(["node", "tests/setup_preview.js"], cwd=WEB.parents[1], check=True, timeout=10)

    def test_every_page_keeps_every_hidden_element_hidden(self):
        # 许多组件自带 display（单类或组合类），写在通用的 .is-hidden-el 后面（setup.css 整张都在后面），会盖过它：
        # 引导页露出没有文字的蓝按钮、每一步的上一步/稍后再说/完成、同时摊开的 CLI 与 API 面板；设置里露出没有群
        # 开着时的“先停一停自动交给 AI”、点了只会报错的“卸载”。通用规则里的 !important 压过所有普通声明，与优先级和
        # 先后无关；两张样式表里别的 !important 的 display 只能是 none（dotbridge.css 里聊天页按群聊/设备会话藏元素的规则），只会多藏、不会把元素放出来；
        # 脚本也不写行内的 display（.style.display、整段 style、setAttribute("style") 都算），所以任何带 is-hidden-el
        # 的元素都藏得住。
        page = (WEB / "v2/setup.html").read_text("utf-8")
        css = (WEB / "v2/setup.css").read_text("utf-8")
        shared = (WEB / "v2/dotbridge.css").read_text("utf-8")
        scripts = {name: (WEB / "v2" / name).read_text("utf-8") for name in ("setup.js", "drawer.js", "chat.js", "devices.js")}
        self.assertIn('<html lang="zh-CN" class="setup-page"', page)
        self.assertEqual(re.findall(r'<link rel="stylesheet" href="([\w.]+)">', page), ["dotbridge.css", "setup.css"])
        for name in ("drawer.html", "chat.html"):
            self.assertIn('<link rel="stylesheet" href="dotbridge.css">', (WEB / "v2" / name).read_text("utf-8"))
        self.assertRegex(shared, r"\n\.is-hidden-el \{\s*display: none !important;\s*\}\n")
        important = re.findall(r"display\s*:([^;{}]*)!\s*important", css + shared)
        self.assertEqual({value.strip() for value in important}, {"none"})
        self.assertNotIn("important", page)
        self.assertNotRegex(scripts["setup.js"], r"setProperty\(|\.style\.cssText|\.style\s*(?:=(?!=)|\[)|setAttribute\(\s*[\"']style")
        for name, script in scripts.items():
            self.assertNotRegex(script, r"\.style\.display", name)

    def test_setup_says_what_could_not_be_saved_beside_each_preference(self):
        # 第 1 步每一项都是选了就存，没有保存按钮，存好了也不说（选中的就在眼前）；存不了的原因写在各自的卡片里，不在几张卡之后。
        class Tree(HTMLParser):
            VOID = {"meta", "link", "input", "br", "img", "hr"}

            def __init__(self):
                super().__init__()
                self.stack, self.parents, self.children = [], {}, {}

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if self.stack:
                    self.children.setdefault(self.stack[-1].get("id"), []).append(attrs.get("id") or attrs.get("class"))
                if "id" in attrs:
                    self.parents[attrs["id"]] = self.stack[:]
                if tag not in self.VOID:
                    self.stack.append(attrs)

            def handle_endtag(self, tag):
                if tag not in self.VOID:
                    self.stack.pop()

        tree = Tree()
        tree.feed((WEB / "v2/setup.html").read_text("utf-8"))
        self.assertEqual(tree.stack, [])
        self.assertEqual(tree.children["pane-prefs"], ["setup-card", "setup-card", "setup-card", "pref-rules-card"])
        self.assertNotIn("pref-save-btn", tree.parents)

        def card(element_id):
            return next(i for i, node in enumerate(tree.parents[element_id]) if node.get("class") == "setup-card")

        for item, control in (("handoff", "pref-handoff-list"), ("workdir", "pref-workdir-input"),
                              ("rules", "pref-proj-rules-btn"), ("rules", "pref-global-rules-btn")):
            at = card(control)
            self.assertIs(tree.parents[f"pref-{item}-error"][at], tree.parents[control][at], item)
            self.assertNotIn(f"pref-{item}-badge", tree.parents)
        # The reason a folder was refused, or why none could be picked, stands right under the field.
        field = tree.parents["pref-workdir-error"][-1]
        self.assertIs(tree.parents["pref-workdir-hint"][-1], field)
        page = (WEB / "v2/setup.html").read_text("utf-8")
        order = [page.index(f'id="pref-workdir-{part}"') for part in ("input", "picker-note", "error", "hint")]
        self.assertEqual(order, sorted(order))

    def test_client_setup_and_review_controls(self):
        drawer = (WEB / "v2/drawer.js").read_text("utf-8")
        upgrade = drawer[drawer.index("function buildUpgradeItemCard"):drawer.index("function requestUpgradePreview")]
        self.assertIn("upgrade-compare-grid", upgrade)
        for token in ("upgrade-model-tag", "upgrade-interp-card", "upgrade-explain", "explain_status"):
            self.assertNotIn(token, upgrade)
        self.assertIn("!groups.length && window.DotBridgeData.hasBackend()", drawer)
        self.assertIn('event.kinds.includes("setup") && !data.groups.length', drawer)
        self.assertIn("writeRequest(res.key, preview, posting)", drawer)
        self.assertIn(".claude/settings.local.json", (WEB / "v2/i18n/groupadmin.js").read_text("utf-8"))
        chat = (WEB / "v2/chat.js").read_text("utf-8")
        self.assertIn("var noticeText = m.analysis_notice", chat)
        self.assertIn("msg.handoff_ready !== true", chat)
        self.assertIn("link.value = warning.review_url", chat)
        setup = (WEB / "v2/setup.js").read_text("utf-8")
        self.assertIn("System PATH stays unchanged", setup)
        self.assertIn("Git コミット作成者", setup)

    def test_native_card_uses_the_page_solid_colors_even_without_dwm(self):
        colors = Mock()
        colors.ColorTranslator.FromHtml.side_effect = lambda color: color
        css = (WEB / "v2/dotbridge.css").read_text("utf8")
        with patch.dict(sys.modules, {"System.Drawing": colors}):
            for dark, color in ((True, "#16181D"), (False, "#FCFCFD")):
                form = Mock()
                self.assertIn("--surface-solid: " + color, css)
                with patch.object(webui, "_dwm_card", side_effect=OSError):
                    webui._surface(form, dark)
                self.assertEqual(form.BackColor, color)
                self.assertEqual(form.webview.DefaultBackgroundColor, color)
        selector = 'html[data-windows="1"]:not([data-preview="1"]) :is(.drawer, .chat-window)'
        native = re.search(re.escape(selector) + r"\s*\{([^}]+)", css).group(1)
        for rule in ("inset: 0;", "background: var(--surface-solid);", "border-radius: 0;", "box-shadow: none;",
                     "transition: none;", "transform: none;", "opacity: 1;"):
            self.assertIn(rule, native)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_card_layout_before_body_and_fallback_motion_cleanup(self):
        for name in ("chat", "drawer"):
            head = (WEB / "v2" / (name + ".html")).read_text("utf8").split("</head>")[0]
            self.assertIn('<script src="mock.js"></script>', head)
        script = r"""
const assert = require("node:assert/strict");
const motions = [];
let timeout;
global.setTimeout = fn => { timeout = fn; };
global.requestAnimationFrame = () => 1;
global.cancelAnimationFrame = () => {};
global.matchMedia = () => ({matches: false});
function load(platform, hash, search = "") {
  const attrs = {};
  global.window = {navigator: {platform}, location: {protocol: "file:", search, hash},
                   addEventListener() {}};
  global.document = {
    documentElement: {setAttribute(k, v) { attrs[k] = v; }},
    querySelector: () => ({
      classList: {contains: () => true},
      animate(_, timing) {
        let finish, reject;
        const finished = new Promise((ok, fail) => { finish = ok; reject = fail; });
        const motion = {finished, finish, effect: {getTiming: () => timing},
          pause() { this.playState = "paused"; }, play() { this.playState = "running"; },
          cancel() { this.playState = "idle"; reject(); }};
        motions.push(motion);
        return motion;
      }
    })
  };
  delete require.cache[require.resolve("./mock.js")];
  require("./mock.js");
  return attrs;
}
(async () => {
  for (const hash of ["", "#other", "#drawer", "#chat-window"]) {
    const attrs = load("Win32", hash);
    window.location.hash = "";
    assert.equal(attrs["data-windows"], "1");
    window.DotBridgeData.stageCard();
    await window.DotBridgeData.animateCard(true);
    assert.equal(motions.length, 0);
  }
  assert.equal(load("Win32", "", "?preview=1")["data-windows"], undefined);
  assert.equal(load("MacIntel", "#dotbridge-native")["data-windows"], undefined);
  const api = window.DotBridgeData;
  api.stageCard();
  const opening = api.animateCard(true);
  const closing = api.animateCard(false);
  await opening;
  assert.equal(motions[0].playState, "idle");
  assert.equal(motions[1].playState, "running");
  motions[1].finish();
  await closing;
  assert.equal(motions[1].playState, "idle");
  const stalled = api.animateCard(true);
  timeout();
  await stalled;
  assert.equal(motions[2].playState, "idle");
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", check=True, timeout=10)

    def test_visible_fallback_reload_refreshes_without_pausing_an_opening_animation(self):
        from swall.presentation import Card
        window = Mock()
        card = Card(window, "chat", self.store, window.show)
        self.addCleanup(card.close)
        card.opened = card.visible = True
        card._ready(False)
        window.run_js.assert_called_once_with("window.DotBridgeV2.refresh(true)")

    def test_windows_presents_a_populated_static_page_at_zero_host_alpha(self):
        from queue import Queue
        from swall.presentation import Card
        window, motion, events = Mock(), Mock(), []
        callbacks, paint = Queue(), Queue()
        window.evaluate_js.side_effect = lambda js, cb: callbacks.put((js, cb))
        window.hide.side_effect = lambda: events.append("hide")
        motion.origin = None
        motion.conceal.side_effect = lambda: events.append("alpha 0")
        motion.settle.side_effect = lambda: events.append("settle")

        def frames(opened):
            events.append("open frame" if opened else "close frame")
            yield
            events.append("alpha 255" if opened else "alpha 0")

        motion.frames.side_effect = frames
        def cloak(hidden):
            events.append("cloak" if hidden else "uncloak")
            return True
        card = Card(window, "drawer", self.store, lambda: events.append("show"), cloak, paint.put)
        card.motion = motion
        self.addCleanup(card.close)
        card.request(True)
        card.loaded()
        js, ready = callbacks.get(timeout=1)
        self.assertEqual(js, "window.DotBridgeV2.ready")
        ready(True)
        painted = paint.get(timeout=1)
        self.assertEqual(events, ["alpha 0", "cloak", "show"])
        painted(True)
        self.assertTrue(card.refreshable.wait(1))
        self.assertLess(events.index("uncloak"), events.index("open frame"))
        done = Event()
        motion.settle.side_effect = lambda: (events.append("settle"), done.set())
        card.request(False)
        self.assertTrue(done.wait(1))
        self.assertEqual(events[-4:], ["close frame", "alpha 0", "hide", "settle"])
        self.assertTrue(callbacks.empty())
        window.run_js.assert_called_once_with("window.DotBridgeV2.refresh(true)")

    def test_a_docked_sidebar_slides_past_the_edge_it_is_docked_to(self):
        # win_card_motion.WindowMotion._drawer_travel with user32 faked (any platform).
        from ctypes import wintypes
        from swall import win_card_motion

        def travel(side, neighbour):
            motion = win_card_motion.WindowMotion.__new__(win_card_motion.WindowMotion)
            user = motion.user = Mock()
            motion.docked = lambda: side
            probes = []

            def info(monitor, ptr):
                ptr._obj.rcMonitor.left, ptr._obj.rcMonitor.right = 0, 1920
                return True

            def beyond(point, flags):
                probes.append(point.x)
                return 5 if neighbour else None
            user.MonitorFromRect.return_value = 7
            user.GetMonitorInfoW.side_effect = info
            user.MonitorFromPoint.side_effect = beyond
            rect = wintypes.RECT(0, 0, 480, 1128) if side == "left" else wintypes.RECT(1440, 0, 1920, 1128)
            return motion._drawer_travel(rect, 144), probes[0]
        self.assertEqual(travel("right", False), ((480, 0), 1920))
        self.assertEqual(travel(True, False), ((480, 0), 1920))    # docked before there were sides
        self.assertEqual(travel("left", False), ((-480, 0), -1))
        self.assertEqual(travel("right", True), ((72, 0), 1920))  # another display beyond: a short slide
        self.assertEqual(travel("left", True), ((-72, 0), -1))

    @unittest.skipUnless(sys.platform == "win32", "Win32 HWND motion")
    def test_native_frames_move_and_fade_one_hwnd_and_reverse_at_150_percent(self):
        from swall import win_card_motion as native
        for name, docked, neighbour, offset in (("drawer", True, None, (501, 0)), ("drawer", True, 8, (72, 0)),
                                                ("drawer", False, None, (36, 0)), ("chat", None, None, (0, 36))):
            motion = native.WindowMotion(123, name)
            user = motion.user = Mock()
            user.GetWindowLongW.return_value = 0x80
            user.GetDpiForWindow.return_value = 144
            user.MonitorFromRect.return_value = 7
            user.MonitorFromPoint.return_value = neighbour  # a display continuing past the right edge
            if docked is not None:
                motion.docked = lambda: docked
            def rect(hwnd, ptr):
                ptr._obj.left, ptr._obj.top, ptr._obj.right, ptr._obj.bottom = 1419, 21, 1899, 1107
                return True
            def monitor(handle, ptr):
                ptr._obj.rcMonitor.right = 1920
                return handle == 7
            user.GetWindowRect.side_effect = rect
            user.GetMonitorInfoW.side_effect = monitor
            motion.flush = Mock(return_value=0)
            motion.conceal()
            self.assertEqual(user.SetWindowLongW.call_args.args[2], 0x80080)
            dx, dy = offset
            def pose():
                _, _, x, y, _, _, flags = user.SetWindowPos.call_args.args
                self.assertEqual(flags, 0x15)
                return x, y, user.SetLayeredWindowAttributes.call_args.args[2]
            with patch.object(native, "time") as clock:
                clock.perf_counter.return_value = 0.
                opening = motion.frames(True)
                next(opening)
                self.assertEqual(pose(), (1419 + dx, 21 + dy, 0))
                if neighbour:  # looked up just past the display's right edge, beside the sidebar's top
                    point, flags = user.MonitorFromPoint.call_args.args
                    self.assertEqual((point.x, point.y, flags), (1920, 21, 0))
                clock.perf_counter.return_value = .25
                next(opening)
                midpoint = pose()
                self.assertEqual(midpoint[2], 241)  # CSS ease-out at t = 0.5
                closing = motion.frames(False)
                next(closing)
                self.assertEqual(pose(), midpoint)
                clock.perf_counter.return_value = .55
                self.assertEqual(list(closing), [])
                self.assertEqual(pose(), (1419 + dx, 21 + dy, 0))
                motion.settle()
                self.assertEqual(pose(), (1419, 21, 255))
                self.assertIsNone(motion.origin)
                user.GetWindowRect.assert_called_once()

    @unittest.skipUnless(sys.platform == "win32", "Win32 layered window")
    def test_chat_motion_applies_position_and_uniform_alpha_to_a_hidden_hwnd(self):
        import ctypes
        from ctypes import wintypes
        from swall.win_card_motion import WindowMotion
        user = ctypes.WinDLL("user32", use_last_error=True)
        user.CreateWindowExW.restype = wintypes.HWND
        hwnd = user.CreateWindowExW(0, "STATIC", None, 0x80000000, 75, 90, 320, 300,
                                    None, None, None, None)  # Hidden WS_POPUP with actual Win32 state.
        self.assertTrue(hwnd, ctypes.get_last_error())
        handle = wintypes.HWND(hwnd)
        self.addCleanup(user.DestroyWindow, handle)
        motion = WindowMotion(hwnd, "chat")
        motion.conceal()

        def state():
            rect, alpha, flags = wintypes.RECT(), ctypes.c_ubyte(), wintypes.DWORD()
            self.assertTrue(user.GetWindowRect(handle, ctypes.byref(rect)))
            self.assertTrue(user.GetLayeredWindowAttributes(handle, None, ctypes.byref(alpha), ctypes.byref(flags)))
            self.assertEqual(flags.value, 2)
            return rect.left, rect.top, alpha.value

        # Resize the resting window between presentations. The compositor may
        # translate it but must preserve the new outer dimensions in both directions.
        self.assertTrue(user.SetWindowPos(handle, None, 0, 0, 810, 654, 0x16))
        x, y, alpha = state()
        self.assertEqual(alpha, 0)
        list(motion.frames(True))
        self.assertEqual(state(), (x, y, 255))
        motion.settle()
        list(motion.frames(False))
        self.assertEqual(state(), (x, y + round(24 * user.GetDpiForWindow(handle) / 96), 0))
        motion.settle()
        self.assertEqual(state(), (x, y, 255))
        rect = wintypes.RECT()
        self.assertTrue(user.GetWindowRect(handle, ctypes.byref(rect)))
        self.assertEqual((rect.right - rect.left, rect.bottom - rect.top), (810, 654))

    @unittest.skipUnless(sys.platform == "win32", "WinForms controller startup")
    def test_prewarm_cloaks_before_show_and_parks_without_changing_opacity(self):
        import ctypes
        window, card, user = Mock(), Mock(), Mock()
        form = window.native
        form.Handle.ToInt64.return_value = 123
        form.Invoke.side_effect = lambda action: action()
        user.GetWindowLongW.return_value = 0x40000
        with patch.object(webui, "_cloak", return_value=True) as cloak, \
                patch.object(ctypes, "WinDLL", return_value=user), \
                patch.dict(sys.modules, {"System": Mock(Action=lambda action: action)}):
            webui._prime_windows(window, card)
            cloak.assert_called_once_with(window, True)
            self.assertFalse(window.hidden)
            self.assertEqual(user.SetWindowLongW.call_args.args[2], 0x08000080)
            card.park()
            form.Hide.assert_called_once_with()
            self.assertTrue(window.hidden)
            self.assertEqual(user.SetWindowLongW.call_args.args[2], 0x40000)

    def test_hidden_pages_do_not_receive_background_refresh(self):
        drawer, chat = self.api._window, self.api._chat_window = Mock(), Mock()
        self.api._drawer_open = False
        self.api._refresh()
        drawer.run_js.assert_not_called()
        chat.run_js.assert_not_called()
        self.api._chat_open = True
        self.api._refresh()
        drawer.run_js.assert_not_called()
        chat.run_js.assert_called_once()

    def test_chat_overlay_and_wizard_resize_hits_cursors_and_minimum(self):
        import ctypes
        from types import SimpleNamespace as NS
        from unittest.mock import MagicMock
        form, user = MagicMock(), Mock()
        form.Handle.ToInt64.return_value = 123
        form.ClientSize = NS(Width=960, Height=1080)
        form.PointToScreen.side_effect = lambda location: location
        user.GetDpiForWindow.return_value = 144
        cursors = NS(SizeNWSE="nwse", SizeNESW="nesw", SizeNS="ns", SizeWE="ew", Default="arrow")
        modules = {"System.Windows.Forms": NS(Cursors=cursors, MouseButtons=NS(Left=1), Padding=lambda n: NS(Left=n)),
                   "System.Drawing": NS(Size=lambda w, h: (w, h))}
        move, down, leave = form.MouseMove, form.MouseDown, form.MouseLeave
        end, dpi = form.ResizeEnd, form.DpiChanged
        work = [0, 0, 1280, 760]
        with patch.dict(sys.modules, modules), patch.object(ctypes, "windll", NS(user32=user), create=True), \
                patch.object(webui, "_monitors", side_effect=lambda: [((0, 0, 1280, 800), tuple(work))]):
            chat = MagicMock()
            chat.Handle.ToInt64.return_value = 456
            for fake in (chat, form):
                fake.Bounds = NS(X=0, Y=0, Width=960, Height=1080)
            chat_dpi = chat.DpiChanged
            webui._enable_chat_resize(chat, overlay=True)
            self.assertEqual((chat.Padding.Left, chat.MinimumSize), (0, (720, 780)))
            chat_dpi.__iadd__.call_args.args[0](chat, NS(DeviceDpiNew=192))
            self.assertEqual((chat.Padding.Left, chat.MinimumSize), (0, (960, 1040)))
            chat.MouseDown.__iadd__.assert_not_called()
            chat.ResizeEnd.__iadd__.assert_not_called()  # _watch_chat_bounds keeps the chat card's place
            # The wizard still uses its own WinForms edge handlers.
            webui._enable_chat_resize(form)
            self.assertEqual((form.Padding.Left, form.MinimumSize), (9, (720, 780)))
            end.__iadd__.assert_not_called()
            hover = move.__iadd__.call_args.args[0]
            press = down.__iadd__.call_args.args[0]
            cases = ((8, 8, 13, "nwse"), (500, 8, 12, "ns"), (951, 8, 14, "nesw"), (8, 500, 10, "ew"),
                     (951, 500, 11, "ew"), (8, 1071, 16, "nesw"), (500, 1071, 15, "ns"), (951, 1071, 17, "nwse"))
            for x, y, hit, cursor in cases:
                event = NS(X=x, Y=y, Button=1, Location=NS(X=x, Y=y))
                hover(form, event)
                self.assertEqual(form.Cursor, cursor)
                press(form, event)
                hwnd, message, edge, position = user.SendMessageW.call_args.args
                self.assertEqual((hwnd.value, message, edge, position), (123, 0xA1, hit, x | (y << 16)))
            for x, y, button in ((9, 9, 1), (-1, 5, 1), (0, 5, 2)):
                press(form, NS(X=x, Y=y, Button=button))
            self.assertEqual(user.SendMessageW.call_count, len(cases))
            leave.__iadd__.call_args.args[0](form, None)
            self.assertEqual(form.Cursor, cursors.Default)

            dpi.__iadd__.call_args.args[0](form, NS(DeviceDpiNew=192))
            self.assertEqual((form.Padding.Left, form.MinimumSize), (12, (960, 1040)))
            work[3] = 440   # a display with less room than that: all there is
            dpi.__iadd__.call_args.args[0](form, NS(DeviceDpiNew=144))
            self.assertEqual(form.MinimumSize, (720, 660))

    def test_window_without_a_system_frame_stays_inside_a_display_that_gets_smaller(self):
        """The wizard on a remote desktop made smaller: its last button was below the screen."""
        from types import SimpleNamespace as NS
        big, small = [((0, 0, 1920, 1080), (0, 0, 1920, 1040))], [((0, 0, 1024, 600), (0, 0, 1024, 560))]
        tiny = [((0, 0, 800, 480), (0, 0, 800, 440))]

        class Form:
            WindowState, MinimumSize, Bounds = "Normal", None, NS(X=520, Y=200, Width=880, Height=640)

            def BeginInvoke(self, action):
                action()

            def SetBounds(self, x, y, width, height):
                self.Bounds = NS(X=x, Y=y, Width=max(width, self.MinimumSize[0]), Height=max(height, self.MinimumSize[1]))

            def at(self):
                return webui._form_rect(self)
        form, now = Form(), [big]
        modules = {"System": NS(Action=lambda call: call), "System.Drawing": NS(Size=lambda w, h: (w, h))}
        with patch.dict(sys.modules, modules), patch.object(webui, "_form_scale", return_value=1), \
                patch.object(webui, "_display_list", side_effect=lambda: now[0]):
            window = NS(native=None)
            kept = webui._KeptInside(window)
            kept.look()                                          # asked before there is a window
            window.native = form

            def look(monitors):
                now[0] = monitors
                kept.look()
                return form.at()
            first = look(big)
            self.assertEqual(first, [520, 200, 880, 640])
            self.assertEqual(look(small), [144, 0, 880, 560])
            self.assertEqual(look(tiny), [0, 0, 800, 440])       # less than the usual minimum
            self.assertEqual(look(big), first)                   # there is room again
            self.assertEqual(form.MinimumSize, webui._CHAT_MIN_SIZE)
            form.SetBounds(1500, 700, 880, 640)                  # the user leaves it partly outside: that is up to them
            self.assertEqual(look(big), [1500, 700, 880, 640])
            look(small)
            form.SetBounds(100, 20, 600, 530)                    # the user's own size, meant for the small display
            self.assertEqual(look(big), [100, 20, 600, 530])
            form.WindowState = "Minimized"
            look(tiny)
            form.WindowState = "Normal"
            self.assertEqual(look(tiny), [100, 0, 600, 440])     # noticed when it is back

    def test_wizard_opens_no_larger_than_the_display(self):
        for area, size in (((0, 0, 1920, 1040), (880, 640)), ((0, 0, 853, 440), (853, 440)),
                           ((0, 40, 420, 700), (420, 640))):
            with self.subTest(area=area), patch.object(sys, "platform", "win32"):
                width, height, x, y = webui._geometry(area, drawer=False, chat_size=[880, 640])
                self.assertEqual((width, height), size)
                self.assertTrue(area[0] <= x and area[1] <= y and x + width <= area[2] and y + height <= area[3])

    def test_windows_restores_outer_bounds_after_removing_frame(self):
        import ctypes
        from types import SimpleNamespace
        window = Mock(initial_x=946, initial_y=14, initial_width=320, initial_height=724)
        window.native.Handle.ToInt32.return_value = 512
        user = Mock()
        user.GetDpiForWindow.return_value = 144
        from unittest.mock import MagicMock
        window.native.webview = MagicMock()
        navigation = window.native.webview.NavigationCompleted
        initialized = window.native.webview.CoreWebView2InitializationCompleted
        label = Mock()
        forms = SimpleNamespace(Label=lambda: label, DockStyle=SimpleNamespace(Fill=5))
        with patch.dict(sys.modules, {"System.Windows.Forms": forms, "System.Drawing": Mock()}), \
                patch.object(ctypes, "windll", SimpleNamespace(user32=user), create=True), \
                patch.object(webui, "_surface") as surface:
            with patch.object(webui, "_enable_chat_resize") as resize:
                webui._windows_surface(window, self.api)
                resize.assert_called_once_with(window.native)
            window.native.SetBounds.assert_called_once_with(1419, 21, 480, 1086)
            user.GetDpiForWindow.assert_called_once_with(512)
            surface.assert_called_with(window.native, webui._dark(self.api.client_theme()))
            callback = navigation.__iadd__.call_args.args[0]
            callback(None, SimpleNamespace(IsSuccess=False))
            self.assertTrue(label.Visible)
            self.assertIn("WebView2", label.Text)
            label.BringToFront.assert_called_with()
            surface.assert_called_with(window.native, webui._dark(self.api.client_theme()))
            callback(None, SimpleNamespace(IsSuccess=True))
            self.assertFalse(label.Visible)
            surface.assert_called_with(window.native, webui._dark(self.api.client_theme()))
            # window.close() in a page closes its window as the system would, so the handlers of closing are asked.
            requested = window.native.webview.CoreWebView2.WindowCloseRequested
            with patch.dict(sys.modules, {"System": SimpleNamespace(Action=lambda action: action)}):
                initialized.__iadd__.call_args.args[0](None, SimpleNamespace(IsSuccess=True))
            requested.__iadd__.call_args.args[0](None, None)
            window.native.BeginInvoke.assert_called_once_with(window.native.Close)

            with patch("swall.win_card_motion.WindowMotion"), patch.object(webui, "_prime_windows"), \
                    patch.object(webui, "_enable_chat_resize") as resize, \
                    patch.object(webui, "_watch_chat_bounds") as bounds, \
                    patch.object(webui, "_watch_drawer_drop") as drop:
                card = Mock()
                card.name = "drawer"
                webui._windows_surface(window, self.api, card)
                resize.assert_not_called()
                bounds.assert_not_called()
                drop.assert_called_once_with(window.native, self.api, card)
                self.api._drawer_dock = None
                self.assertFalse(card.motion.docked())
                self.api._drawer_dock = [0, 0, 1280, 800]
                self.assertEqual(card.motion.docked(), "right")
                self.api._drawer_side = "left"     # it slides past the edge it is docked to
                self.assertEqual(card.motion.docked(), "left")
                self.api._drawer_pinned = True     # also where it does not tuck itself away
                self.assertEqual(card.motion.docked(), "left")
                card.name = "chat"
                webui._windows_surface(window, self.api, card)
                resize.assert_called_once_with(window.native, overlay=True)
                bounds.assert_called_once_with(window.native, self.api, card)
                drop.assert_called_once()

    def test_dwm_clips_card_corners_and_disables_system_backdrop_and_border(self):
        import ctypes
        for dark in (True, False):
            attrs, margins = {}, []
            dwm = Mock()
            def attribute(hwnd, key, ptr, size):
                attrs[key] = ptr._obj.value
                return 0
            dwm.DwmSetWindowAttribute.side_effect = attribute
            dwm.DwmExtendFrameIntoClientArea.side_effect = lambda hwnd, ptr: margins.append(list(ptr._obj))
            with patch.object(ctypes, "windll", Mock(dwmapi=dwm), create=True):
                webui._dwm_card(123, dark)
            self.assertEqual(attrs, {2: 2, 3: 1, 20: int(dark), 33: 2, 34: -2, 38: 1})
            self.assertEqual(margins, [[1, 1, 1, 1]])

    def test_scan_request_selects_checked_target_even_if_another_letter_is_newer(self):
        from swall import desktop
        self.api._slide_drawer = Mock()
        self.api._drawer_open = False
        self.api._window, self.api._chat_window = Mock(), Mock()
        newer = dict(self.item, filename="20260103-1200-later.md")
        self.store.put(newer)
        focus = [self.item["repo"], self.item["filename"]]
        with FileLock(self.store.data / "ui.lock", None) as lock:
            from swall.state import read_json
            owner = read_json(lock.path)
            self.assertFalse(desktop.queue_ui_request(self.store.data, dict(owner, token="old"), "toggle"))
            self.assertTrue(desktop.queue_ui_request(self.store.data, owner, "scan", focus))
            stop = Mock()
            stop.wait.side_effect = [False, True]
            with patch.object(self.api, "_topic") as topic, patch.object(sys, "platform", "linux"):
                webui._watch_ui(self.api, lock.token, stop)
            topic.assert_not_called()  # A checked queue key already identifies the review.
            self.assertEqual(self.api._current, self.key)
            self.assertEqual(self.api.client_chat_target(), dict(group=focus[0], label="chat", filename=focus[1], chat_open=True))
            self.api._slide_drawer.assert_not_called()
            self.assertFalse(self.api._drawer_open)
            self.api._chat_window.show.assert_called_once_with()
            self.assertEqual(list((self.store.data / "ui-requests").glob("*.json")), [])
        self.store.finish(self.item, "ignored")
        self.api._chat_window.show.reset_mock()
        webui._scan_open(self.api, focus)
        self.api._chat_window.show.assert_not_called()

    def test_tray_toggle_closing_the_drawer_also_closes_the_chat_card(self):
        # 托盘图标或快捷键收起侧边栏时，开着的聊天卡片一起收回；打开侧边栏不会把卡片带回来。
        self.api._drawer_card, self.api._present_chat = Mock(), Mock()
        self.api._drawer_open, self.api._chat_open = True, True
        self.assertTrue(webui._toggle_requested(self.api, 5)["ok"])
        self.api._drawer_card.request.assert_called_once_with(False, started_ms=5)
        self.api._present_chat.assert_called_once_with(False)
        self.assertFalse(self.api._chat_open)
        webui._toggle_requested(self.api, None)
        self.api._drawer_card.request.assert_called_with(True, started_ms=None)
        self.api._present_chat.assert_called_once_with(False)
        self.assertFalse(self.api._chat_open)

    def test_hotkey_reopens_only_drawer_and_discards_saved_chat(self):
        self.api._drawer_card, self.api._present_chat = Mock(), Mock()
        self.assertTrue(self.api.open_chat(self.item["repo"])["ok"])

        def toggle(trigger):
            webui.desktop.open_review(self.store.data, trigger)
            stop = Mock()
            stop.wait.side_effect = [False, True]
            webui._watch_ui(self.api, lock.token, stop)

        with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                patch.object(webui.desktop, "setup_complete", return_value=True), patch.object(webui.desktop, "launch"):
            toggle("hotkey")
            self.api._present_chat.assert_called_with(False)
            self.assertFalse(self.api._chat_open)
            toggle("click")
            self.assertTrue(self.api._chat_open)
            toggle("click")
            self.api._present_chat.reset_mock()
            toggle("hotkey")
            self.assertTrue(self.api._drawer_open)
            self.assertFalse(self.api._chat_open)
            self.assertIsNone(self.api._chat_restore)
            toggle("click")
            toggle("click")
            self.api._present_chat.assert_not_called()

    def test_a_sidebar_opened_from_the_tray_or_with_the_shortcut_scans_at_once(self):
        self.api._drawer_card, self.api._present_chat = Mock(), Mock()
        self.api._drawer_open = False

        def asked(*triggers):
            for trigger in triggers:
                webui.desktop.open_review(self.store.data, trigger)
            stop = Mock()
            stop.wait.side_effect = [False, True]
            with patch.object(webui.desktop, "scan_on_open") as scan:
                webui._watch_ui(self.api, lock.token, stop)
            return scan.call_count

        with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                patch.object(webui.desktop, "setup_complete", return_value=True), patch.object(webui.desktop, "launch"):
            self.assertEqual(asked("click"), 1)          # opened: it scans
            self.assertTrue(self.api._drawer_open)
            self.assertEqual(asked("click"), 0)          # put away: no scan
            self.assertEqual(asked("hotkey"), 1)
            self.assertEqual(asked("show"), 0)           # already open, brought to the front (who opens it scans)
            self.assertEqual(asked("menu"), 0)
            # Enter on the icon and a clicked balloon open Dot Bridge as well: they scan when they open the sidebar.
            self.assertEqual(asked("key", "key"), 1)     # Enter comes twice: opened once, one scan
            self.assertTrue(self.api._drawer_open)
            self.assertEqual(asked("key"), 0)            # already open: brought to the front
            self.assertEqual(asked("notice"), 0)
            self.assertEqual(asked("click"), 0)
            self.assertEqual(asked("notice"), 1)
            self.assertEqual(asked("click"), 0)
            self.assertEqual(asked("show"), 0)           # a double click (its first click has scanned), an update check
            self.assertTrue(self.api._drawer_open)

    def test_enter_on_the_icon_or_a_balloon_that_brings_a_tucked_away_sidebar_out_scans(self):
        # The sidebar was out of sight at its edge: brought out, it is opened. A double click's show, or the update
        # check's, does not scan; nor does anything that finds it out already.
        api = self.api
        api._drawer_card, api._present_chat = Mock(visible=False, closing=True, motion=None), Mock()
        api._drawer_open = True
        api._drawer_dock = [0, 0, 1280, 800]   # docked: a command can tuck it away

        def asked(trigger, tucked=True):
            if tucked:
                api._dock.opened()
                api._dock.tuck()
            self.assertEqual(api._dock.tucked, tucked)
            webui.desktop.open_review(self.store.data, trigger)
            stop = Mock()
            stop.wait.side_effect = [False, True]
            with patch.object(webui.desktop, "scan_on_open") as scan:
                webui._watch_ui(api, lock.token, stop)
            self.assertEqual((api._drawer_open, api._dock.phase), (True, "expanding" if tucked else "shown"))
            return scan.call_count

        with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                patch.object(webui.desktop, "setup_complete", return_value=True), patch.object(webui.desktop, "launch"):
            self.assertEqual(asked("key"), 1)
            self.assertEqual(asked("notice"), 1)
            self.assertEqual(asked("show"), 0)
            api._dock.settled(True)                      # out
            self.assertEqual(asked("key", tucked=False), 0)
            self.assertEqual(asked("notice", tucked=False), 0)

    def test_the_tray_opens_or_keeps_the_sidebar_with_a_panel_on_top(self):
        # Its balloon has been clicked, or it has checked for updates: never put away, and the page shows the panel.
        self.api._drawer_card, self.api._present_chat = Mock(), Mock()
        self.api._slide_drawer = Mock()
        self.api._window = Mock()
        self.api._window.events.loaded.is_set.return_value = True
        with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                patch.object(webui.desktop, "setup_complete", return_value=True), patch.object(webui.desktop, "launch"):
            for opened, panel in ((False, "update"), (True, "notices"), (True, None)):
                self.api._drawer_open = opened
                self.api._window.run_js.reset_mock()
                webui.desktop.open_review(self.store.data, "show", panel=panel)
                stop = Mock()
                stop.wait.side_effect = [False, True]
                webui._watch_ui(self.api, lock.token, stop)
                self.assertTrue(self.api._drawer_open)
                shown = [c.args[0] for c in self.api._window.run_js.call_args_list if "DotBridgeV2.show" in c.args[0]]
                self.assertEqual(shown, [] if panel is None else
                                 ['window.DotBridgeV2 && window.DotBridgeV2.show && window.DotBridgeV2.show("%s")' % panel])

    def test_hotkey_does_not_restore_device_chat_on_a_later_tray_click(self):
        peer = "1" * 32
        with self.store.edit() as state:
            state["devices"] = dict(status="active", repo=dict(me="2" * 32), messages={},
                                    members=[dict(id=peer, local=False, name="Desk")])
        self.api._drawer_card, self.api._present_chat = Mock(), Mock()
        self.assertTrue(self.api.open_device_chat(peer)["ok"])
        webui._toggle_requested(self.api, None, hotkey=True)
        self.assertEqual(self.api._chat_restore["device"], peer)
        self.api._present_chat.reset_mock()
        webui._toggle_requested(self.api, None, hotkey=True)
        self.assertTrue(self.api._drawer_open)
        self.assertIsNone(self.api._chat_restore)
        webui._toggle_requested(self.api, None)
        webui._toggle_requested(self.api, None)
        self.assertFalse(self.api._chat_open)
        self.api._present_chat.assert_not_called()

    def test_device_worker_refreshes_on_delivery_or_new_mail_only(self):
        with self.store.edit() as state:
            state["devices"] = {"status": "active"}
        for delivery, incoming in ((True, False), (False, True), (False, False), (False, RuntimeError("offline"))):
            stop = Event()
            with patch("swall.devices.drain", return_value=delivery), \
                    patch("swall.devices.poll", side_effect=[incoming]) as probe, \
                    patch.object(self.api, "_refresh") as refresh, patch("swall.health.ring") as ring, \
                    patch.object(self.api._device_wake, "wait", side_effect=lambda timeout: stop.set()):
                webui._watch_devices(self.api, stop)
            self.assertEqual(probe.call_count, int(not delivery))
            if delivery or incoming is True:
                refresh.assert_called_once_with(groups=[], kinds=["devices"])
                ring.assert_called_once_with(self.store.data)
            else:
                refresh.assert_not_called()
                ring.assert_not_called()

    def test_device_worker_starts_what_came_to_a_remote_group_apart_from_the_exchange(self):
        with self.store.edit() as state:
            state["devices"] = {"status": "active"}
        for delivery, started, refreshes in ((False, True, 1), (True, OSError("disk"), 1), (True, False, 1), (True, True, 2)):
            stop = Event()
            with patch("swall.devices.drain", return_value=delivery), patch("swall.devices.poll", return_value=False), \
                    patch("swall.remote_groups.run_due", side_effect=[started]), patch("swall.health.ring"), \
                    patch.object(self.api, "_refresh") as refresh, \
                    patch.object(self.api._device_wake, "wait", side_effect=lambda timeout: stop.set()):
                webui._watch_devices(self.api, stop)
            self.assertEqual(refresh.call_count, refreshes, (delivery, started))
            self.assertIs(self.api._device_wake.is_set(), started is True)   # its receipt goes out at once

    def test_what_fails_in_a_remote_group_never_slows_the_exchange(self):
        # Pairing and device mail are looked at as often as ever, however often a group fails.
        with self.store.edit() as state:
            state["devices"] = dict(status="active", repo=dict(me="1" * 32))
        self.api._drawer_open, self.api._chat_open = True, False
        for failing in (None, KeyError("repo"), OSError("disk")):
            stop, ticks, probes = Event(), [0], []

            def wait(seconds):
                ticks[0] += seconds
                if ticks[0] > 20:
                    stop.set()

            with patch("swall.devices.drain", return_value=False), \
                    patch("swall.devices.poll", side_effect=lambda *a: probes.append(ticks[0])), \
                    patch("swall.remote_groups.run_due", side_effect=failing, return_value=False) as due, \
                    patch.object(self.store, "log") as log, \
                    patch.object(webui.time, "monotonic", side_effect=lambda: ticks[0]), \
                    patch.object(self.api._device_wake, "wait", side_effect=wait):
                webui._watch_devices(self.api, stop)
            self.assertEqual(probes, [0, 4, 8, 12, 16, 20], failing)
            self.assertGreaterEqual(due.call_count, 6, failing)          # and the group is tried again each time
            self.assertEqual(log.call_count, int(failing is not None))   # said once, not every round

    def test_device_worker_refreshes_after_a_persisted_error(self):
        with self.store.edit() as state:
            state["devices"] = {"status": "active"}

        def fail(*args):
            with self.store.edit() as current:
                current["devices"]["status"] = "alarm"
            raise ValueError("unverified")

        stop = Event()
        with patch("swall.devices.drain", side_effect=fail), patch.object(self.api, "_refresh") as refresh, \
                patch.object(self.api._device_wake, "wait", side_effect=lambda timeout: stop.set()):
            webui._watch_devices(self.api, stop)
        refresh.assert_called_once_with(groups=[], kinds=["devices"])

    def test_device_worker_wakes_when_a_read_receipt_is_due_again(self):
        # A device message's read receipt that did not go out is tried again when it is due, not up to the worker's
        # usual sleep later; a letter's receipt (the groups' worker) does not wake it.
        import time
        self.api._drawer_open = self.api._chat_open = False
        for kind, low, high in (("device", 1, 2.5), ("read", 5, 5), (None, 5, 5)):
            with self.store.edit() as state:
                state["devices"] = {"status": "active"}
                state["outbox"] = {} if kind is None else {
                    "t": dict(kind=kind, status="pending", next_attempt=time.time() + 2)}
            stop, slept = Event(), []

            def wait(timeout):
                slept.append(timeout)
                stop.set()

            with patch("swall.devices.drain", return_value=False), patch("swall.devices.poll", return_value=False), \
                    patch.object(self.api._device_wake, "wait", side_effect=wait):
                webui._watch_devices(self.api, stop)
            self.assertEqual(len(slept), 1, kind)
            self.assertTrue(low <= slept[0] <= high, (kind, slept))

    def test_device_poll_pacing_and_wizard_only_during_pairing(self):
        for status, chat, drawer, setup, delay in (
                ("waiting", False, False, True, 2), ("waiting", False, False, False, 2),
                ("active", True, True, False, 2), ("active", False, True, False, 4),
                ("active", False, False, False, 20), ("active", False, False, True, None),
                ("removed", False, True, False, None)):
            with self.store.edit() as state:
                state["devices"] = dict(status=status, repo=dict(me="1"*32))
            self.api._drawer_open, self.api._chat_open = drawer, chat
            self.api._chat_target = {"device": "2"*32}
            stop = Event()
            ticks, probes = [0], []

            def wait(seconds):
                ticks[0] += seconds
                if ticks[0] > (delay or 5):
                    stop.set()

            with patch("swall.devices.drain", return_value=False), \
                    patch("swall.devices.poll", side_effect=lambda *a: probes.append(ticks[0])), \
                    patch.object(webui.time, "monotonic", side_effect=lambda: ticks[0]), \
                    patch.object(self.api._device_wake, "wait", side_effect=wait):
                webui._watch_devices(self.api, stop, setup=setup)
            self.assertEqual(probes, [0, delay] if delay else [])

    def test_external_device_changes_refresh_both_windows_and_preserve_group_scope(self):
        import json
        import os
        peer = "1" * 32
        with self.store.edit() as state:
            state["devices"] = dict(status="active", repo=dict(me="2" * 32), messages={},
                                    members=[dict(id=peer, local=False, name="Desk")])
        self.assertTrue(self.api.open_device_chat(peer)["ok"])
        self.api._window, self.api._chat_window = Mock(), Mock()

        def ticks():
            yield False
            for version in range(1, 4):
                with self.store.edit() as state:
                    if version == 1:
                        state["devices"]["members"][0]["name"] = "Notebook"
                    elif version == 2:
                        state["devices"]["messages"]["letter"] = {"read": True}
                    state["repos"]["other"]["count"] = version
                os.utime(self.store.path, (version, version))
                yield False
            yield True

        stop = Mock()
        stop.wait.side_effect = ticks()
        with patch.object(sys, "platform", "linux"):
            webui._watch_ui(self.api, "token", stop)
        self.api._chat_window.set_title.assert_called_once_with("Dot Bridge · Notebook")
        self.assertEqual(self.api.client_chat_target()["label"], "Notebook")
        for window in (self.api._window, self.api._chat_window):
            events = [json.loads(call.args[0].split(".refresh(")[1][:-1]) for call in window.run_js.call_args_list]
            self.assertEqual([event["kinds"] for event in events], [None, ["devices"], ["devices"], None])
            self.assertTrue(all(event["groups"] is None for event in events))
        self.assertTrue(self.api.open_chat("org/chat")["ok"])
        self.assertNotIn("device", self.api.client_chat_target())

    def test_tray_or_hotkey_brings_a_buried_sidebar_to_the_front_before_putting_it_away(self):
        self.api._drawer_card, self.api._present_chat = Mock(), Mock()
        self.api._drawer_open, self.api._chat_open = True, True
        self.api._chat_restore = {"group": "x", "filename": None}
        now = [100.]
        with patch.object(webui, "_drawer_buried", return_value=True) as buried, \
                patch.object(webui.time, "monotonic", side_effect=lambda: now[0]):
            for hotkey in (False, True):
                now[0] += 2                                   # not a quick repeat (see the next test)
                self.assertTrue(webui._toggle_requested(self.api, 5, hotkey=hotkey)["ok"])
                self.api._drawer_card.request.assert_called_with(True, started_ms=5)
                self.assertTrue(self.api._drawer_open)
                self.assertTrue(self.api._chat_open)  # the chat card is neither put away nor brought back
                self.assertEqual(self.api._chat_restore, {"group": "x", "filename": None})
            self.api._present_chat.assert_not_called()
            buried.return_value = False  # in front now: put away, the chat card with it
            webui._toggle_requested(self.api, 6)
            self.api._drawer_card.request.assert_called_with(False, started_ms=6)
            self.assertFalse(self.api._drawer_open)
            self.api._present_chat.assert_called_once_with(False)
            buried.reset_mock()
            buried.return_value = True
            webui._toggle_requested(self.api, 7, hotkey=True)  # closed: it opens without asking
            buried.assert_not_called()
            self.api._drawer_card.request.assert_called_with(True, started_ms=7)
            self.assertTrue(self.api._drawer_open)

    def test_shortcut_brings_back_a_minimized_sidebar(self):
        # Start menu or desktop shortcut while Dot Bridge runs: the same toggle request as the tray, so a
        # sidebar minimized with its button (buried) is brought back, not put away.
        card = Mock(visible=True, closing=False, motion=Mock(origin=None))
        self.api._drawer_card, self.api._present_chat = card, Mock()
        self.api._drawer_open = True
        with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                health.hold(self.store.data / health.TRAY_LOCK), \
                patch.object(webui.desktop, "setup_complete", return_value=True), \
                patch.object(webui.desktop, "launch") as launch, \
                patch.object(webui, "_drawer_buried", return_value=True) as buried:
            webui.desktop.open_review(self.store.data, "open")
            stop = Mock()
            stop.wait.side_effect = [False, True]
            webui._watch_ui(self.api, lock.token, stop)
        launch.assert_not_called()                  # no second tray or window process
        buried.assert_called_once_with(self.api)
        self.assertEqual(card.request.call_args.args, (True,))
        self.assertTrue(self.api._drawer_open)
        self.api._present_chat.assert_not_called()

    def test_a_sidebar_still_covered_just_after_a_raise_is_put_away(self):
        # Windows can refuse the foreground (a full-screen or elevated window in front): the raise does not
        # take, and a second request soon after puts the sidebar away instead of raising it again and again.
        self.api._drawer_card, self.api._present_chat = Mock(), Mock()
        self.api._drawer_open, self.api._chat_open = True, True
        now = [100.]
        with patch.object(webui, "_drawer_buried", return_value=True), \
                patch.object(webui.time, "monotonic", side_effect=lambda: now[0]):
            webui._toggle_requested(self.api, 5)
            self.api._drawer_card.request.assert_called_with(True, started_ms=5)
            now[0] += 1.25
            webui._toggle_requested(self.api, 6)
            self.api._drawer_card.request.assert_called_with(False, started_ms=6)
            self.assertFalse(self.api._drawer_open)
            self.api._present_chat.assert_called_once_with(False)
            webui._toggle_requested(self.api, 7, hotkey=True)  # put away: the next request opens it
            self.api._drawer_card.request.assert_called_with(True, started_ms=7)
            webui._toggle_requested(self.api, 8)              # covered at once: raised, not a quick repeat
            self.api._drawer_card.request.assert_called_with(True, started_ms=8)
            now[0] += 1.5
            webui._toggle_requested(self.api, 9)              # 1.5 s on: a raise again
            self.api._drawer_card.request.assert_called_with(True, started_ms=9)
            self.assertTrue(self.api._drawer_open)

    def test_one_click_brings_the_sidebar_out_of_another_space(self):
        # macOS: it is open on the desktop while the user is in a full-screen app. The first click used to put it
        # away there, unseen, and only the second one showed it.
        card = Mock(visible=True, closing=False, motion=Mock(origin=None))
        card.motion.miniaturized.return_value = False
        self.api._drawer_card, self.api._present_chat = card, Mock()
        self.api._drawer_open, self.api._chat_open = True, True
        with patch.object(sys, "platform", "darwin"):
            for in_sight, here in ((False, False), (False, True), (None, False), (True, False)):
                card.reset_mock()
                card.motion.on_active_space.return_value = here   # True: the click has switched spaces already
                webui._toggle_requested(self.api, 5, in_sight=in_sight)
                card.reappear.assert_called_once_with(5)
                card.request.assert_not_called()
            card.reset_mock()
            card.visible = False                                  # clicked again while it is on its way
            webui._toggle_requested(self.api, 6, in_sight=False)
            card.reappear.assert_not_called()
            card.request.assert_not_called()
            self.assertTrue(self.api._drawer_open and self.api._chat_open)
            self.api._present_chat.assert_not_called()
            card.visible, card.motion.on_active_space.return_value = True, True
            webui._toggle_requested(self.api, 7, in_sight=True)   # in front of the user: put away
            card.request.assert_called_once_with(False, started_ms=7)
            self.assertFalse(self.api._drawer_open)

    def test_reappearing_card_is_put_away_and_shown_as_from_closed(self):
        from swall.presentation import Card
        events, window = [], Mock()
        window.hide.side_effect = lambda: events.append("hide")
        card = Card(window, "drawer", self.store, lambda: events.append("show"))
        self.addCleanup(card.close)
        card.motion = Mock(origin=None)
        card.motion.conceal.side_effect = lambda: events.append("conceal")   # leaves the full-screen space
        card.motion.frames.side_effect = lambda opened: iter(())
        card.ready = card.visible = card.opened = True
        card.reappear(5)
        done = Event()
        card.queue.put((done.set, ()))
        self.assertTrue(done.wait(2))
        self.assertEqual(events, ["hide", "conceal", "show"])
        self.assertTrue(card.visible and card.opened)

    def test_only_a_settled_open_sidebar_can_be_buried(self):
        card = Mock(visible=True, closing=False, motion=Mock(origin=None, hwnd=77))
        self.api._drawer_card = card
        with patch.object(webui, "_win_buried", return_value=True) as buried:
            with patch.object(sys, "platform", "win32"):
                self.assertTrue(webui._drawer_buried(self.api))
                buried.assert_called_once_with(77)
                for state in (dict(visible=False), dict(closing=True), dict(motion=Mock(origin=(0, 0))),
                              dict(motion=None)):
                    with patch.multiple(card, **state):
                        self.assertFalse(webui._drawer_buried(self.api))
                buried.side_effect = OSError
                self.assertFalse(webui._drawer_buried(self.api))
                buried.side_effect = None
            with patch.object(sys, "platform", "darwin"):
                card.motion.miniaturized.return_value = False
                self.assertFalse(webui._drawer_buried(self.api))
                card.motion.miniaturized.return_value = True   # in the Dock: brought back before put away
                self.assertTrue(webui._drawer_buried(self.api))
                card.motion.miniaturized.return_value = None   # the main thread did not answer
                self.assertFalse(webui._drawer_buried(self.api))
                card.motion.miniaturized.return_value = True
                with patch.object(card, "motion", Mock(origin=(0, 0))):
                    self.assertFalse(webui._drawer_buried(self.api))
            with patch.object(sys, "platform", "linux"):
                self.assertFalse(webui._drawer_buried(self.api))
            self.api._drawer_card = None
            with patch.object(sys, "platform", "win32"):
                self.assertFalse(webui._drawer_buried(self.api))
            self.assertEqual(buried.call_count, 2)  # the first check and the one that raised

    def test_buried_means_minimized_or_partly_covered_by_another_application(self):
        import ctypes
        order = [1, 2, 3, 4, 5, 6, 7, 8, 100, 9]  # z-order from the top; the sidebar is 100
        windows = {}

        def reset():
            windows.clear()
            windows.update({
                1: dict(rect=(900, 100, 1000, 200), visible=False),
                2: dict(rect=(900, 100, 1000, 200), ex=0x8),               # always on top: taskbar, widgets
                3: dict(rect=(900, 100, 1000, 200), pid=7),                # this process: the chat card
                4: dict(rect=(900, 100, 1000, 200), cloaked=2),            # on another virtual desktop
                5: dict(rect=(900, 100, 1000, 200), ex=0x80020),           # click-through overlay
                6: dict(rect=(900, 100, 1000, 200), iconic=True),
                7: dict(rect=(0, 0, 946, 752)),                            # edge to edge beside it
                8: dict(rect=(946, 738, 1280, 800)),                       # edge to edge below it
                100: dict(rect=(946, 14, 1266, 738), pid=7),
                9: dict(rect=(0, 0, 1280, 800))})                          # under it

        def info(hwnd):
            return dict(dict(visible=True, ex=0, pid=9, cloaked=0, iconic=False), **windows[hwnd])

        def pid(hwnd, out):
            out._obj.value = info(hwnd)["pid"]
            return 1

        def box(rect, out):
            r = out._obj
            r.left, r.top, r.right, r.bottom = rect
            return 1

        def attribute(hwnd, key, out, size):
            if key == 9:
                return -1 if info(hwnd).get("nodwm") else 1 - box(info(hwnd)["rect"], out)
            self.assertEqual(key, 14)
            out._obj.value = info(hwnd)["cloaked"]
            return 0
        user, dwm = Mock(), Mock()
        user.GetWindow.side_effect = lambda hwnd, relation: order[order.index(hwnd) - 1] if order.index(hwnd) else None
        user.IsIconic.side_effect = lambda hwnd: info(hwnd)["iconic"]
        user.IsWindowVisible.side_effect = lambda hwnd: info(hwnd)["visible"]
        user.GetWindowLongW.side_effect = lambda hwnd, index: info(hwnd)["ex"]
        user.GetWindowThreadProcessId.side_effect = pid
        user.GetWindowRect.side_effect = lambda hwnd, out: box(info(hwnd).get("window", info(hwnd)["rect"]), out)
        dwm.DwmGetWindowAttribute.side_effect = attribute
        with patch.object(webui, "_user32", return_value=user), patch.object(ctypes, "WinDLL", return_value=dwm, create=True):
            reset()
            self.assertFalse(webui._win_buried(100))
            self.assertEqual({call.args[1] for call in user.GetWindow.call_args_list}, {3})  # GW_HWNDPREV
            windows[7]["rect"] = (0, 0, 947, 752)  # one pixel over it
            self.assertTrue(webui._win_buried(100))
            windows[100]["ex"] = 0x8               # pinned: nothing but other pinned windows can cover it
            self.assertFalse(webui._win_buried(100))
            reset()
            windows[100]["iconic"] = True
            self.assertTrue(webui._win_buried(100))
            reset()
            windows[8].update(nodwm=True, window=(939, 731, 1287, 807))  # no DWM frame: not compared
            self.assertFalse(webui._win_buried(100))
            reset()  # no DWM frame for the sidebar itself: window rectangles for every window
            windows[100].update(nodwm=True, window=(939, 7, 1273, 745))
            windows[7].update(rect=(0, 0, 939, 752), window=(0, 0, 939, 752))
            windows[8].update(rect=(946, 745, 1280, 800), window=(939, 738, 1287, 807))
            self.assertTrue(webui._win_buried(100))
        self.assertEqual(user.GetWindow.call_args_list[-1].args[0], 100)  # stopped at the first window above

    def test_refresh_on_external_changes_and_thirty_second_fallback(self):
        from swall.state import write_json
        now = [100]
        def ticks():
            yield False
            yield False
            write_json(self.store.data / "health.json", {"schema": 1})
            yield False
            now[0] += 29
            yield False
            now[0] += 1
            yield False
            yield True
        stop = Mock()
        stop.wait.side_effect = ticks()
        with patch.object(sys, "platform", "linux"), patch.object(webui.time, "monotonic", side_effect=lambda: now[0]), \
                patch.object(self.api, "_refresh") as refresh:
            webui._watch_ui(self.api, "token", stop)
        self.assertEqual(refresh.call_count, 3)

    def test_a_scan_asked_for_is_drawn_at_once(self):
        # The tray notes a scan that somebody asked for (desktop.note_scan), also one from its menu: the footer says
        # "scanning" without waiting for the thirty second fallback.
        from swall.state import write_json

        def ticks():
            yield False                                               # the first look refreshes anyway
            yield False
            write_json(self.store.data / webui.desktop.SCAN_ASKED, {"session": "run", "at": 1, "run": None})
            yield False
            yield True
        stop = Mock()
        stop.wait.side_effect = ticks()
        with patch.object(sys, "platform", "linux"), patch.object(webui.time, "monotonic", return_value=100), \
                patch.object(self.api, "_refresh") as refresh:
            webui._watch_ui(self.api, "token", stop)
        self.assertEqual(refresh.call_count, 2)

    def test_a_shortcut_that_the_tray_could_not_register_is_drawn_at_once(self):
        # The tray writes its record every minute; only a change of hotkey_failed (drawer_data's hotkey_ready) refreshes
        # the page before the thirty second fallback.
        import os
        from swall.state import write_json
        tray = self.store.data / "tray.json"

        def put(tick, record):
            write_json(tray, record)
            os.utime(tray, ns=(tick * 10**9, tick * 10**9))

        def ticks():
            put(1, {"last_check": 1})
            yield False                                               # the first look refreshes anyway
            put(2, {"last_check": 2})
            yield False
            put(3, {"last_check": 3, "hotkey_failed": "Alt+Z"})       # another program holds it
            yield False
            put(4, {"last_check": 4, "hotkey_failed": "Alt+Z"})
            yield False
            tray.unlink()                                             # the tray has gone
            yield False
            put(5, {"last_check": 5})
            yield False
            yield True
        stop = Mock()
        stop.wait.side_effect = ticks()
        with patch.object(sys, "platform", "linux"), patch.object(webui.time, "monotonic", return_value=100), \
                patch.object(self.api, "_refresh") as refresh:
            webui._watch_ui(self.api, "token", stop)
        self.assertEqual(refresh.call_count, 3)


    # ---- the docked sidebar tucked away at its edge (swall.dock, design §6, critic M3, S9, S16, S17)

    class _Native:
        """What win_dock and mac_dock do, recorded: pointer samples come from a list, tabs are kept."""
        def __init__(self):
            self.samples, self.tabs = [], []

        def sample(self):
            return self.samples.pop(0) if self.samples else (False, False, False)

        def tab(self, rect):
            self.tabs.append(rect)

        def close(self):
            self.tabs.append("closed")

        def recolor(self, color):
            self.tabs.append(("color", color))

    def _until(self, condition, what):
        done = Event()
        for _ in range(500):
            if condition():
                return
            done.wait(0.01)
        self.fail(what)

    def test_a_tucked_away_sidebar_is_open_but_out_of_sight(self):
        # Not the tray: the chat card stays, the page keeps getting refreshes, closing the chat card does not end
        # the windows, and the tray brings it out with a fresh page.
        from threading import Thread
        from swall.presentation import Card
        from tests import window_host
        host = window_host.Host()
        drawer = host.create_window("Dot Bridge", "drawer.html", hidden=True)
        chat = host.create_window("Dot Bridge", "chat.html", hidden=True)
        Thread(target=host.start, args=(lambda: None,), daemon=True).start()
        self.assertTrue(host.ready.wait(5))
        self.addCleanup(host.post, None)
        cards = Card(drawer, "drawer", self.store, drawer.show), Card(chat, "chat", self.store, chat.show)
        for card in cards:
            self.addCleanup(card.close)
            card.loaded()
        native = self._Native()
        api = self.api
        api._window, api._chat_window, api._dock_native = drawer, chat, native
        api._drawer_card, api._slide_drawer = cards[0], cards[0].request
        api._chat_card, api._present_chat = cards[1], cards[1].request
        api._drawer_open = False
        api._drawer_rect, api._drawer_dock = [960, 0, 320, 752], [0, 0, 1280, 800]
        self.assertTrue(api.toggle_drawer(True)["drawer_open"])
        self.assertTrue(api.open_chat(self.item["repo"])["ok"])
        self._until(lambda: all(card.visible and card.refreshable.is_set() for card in cards), "both shown")
        self.assertEqual(api._dock.phase, "shown")
        native.samples = [(True, False, False), (False, False, False)]
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752))]
        with patch.object(webui, "_monitors", return_value=displays):
            webui._dock_step(api, 100.)            # entered
            webui._dock_step(api, 100.)            # away from now on
            webui._dock_step(api, 100.5 - 0.001)
            self.assertEqual(api._dock.phase, "shown")
            webui._dock_step(api, 100.5)           # away for the whole delay: it slides out
            self._until(lambda: not cards[0].visible, "slid out")
            self.assertEqual((api._drawer_open, api._chat_open, cards[1].visible, chat.visible), (True, True, True, True))
            self._until(lambda: not drawer.visible, "hidden on the window's thread")
            seen = len(drawer.scripts)
            api._refresh(groups=["org/chat"], kinds=["pending"])
            self.assertTrue(any(".refresh({" in script for script in drawer.scripts[seen:]))   # still refreshed
            webui._dock_step(api, 101.)
            self.assertEqual((api._dock.phase, native.tabs), ("collapsed", [[1276, 0, 4, 752]]))
            self.assertEqual(webui.ClientApi.drawer_data(api)["drawer_open"], True)
            # The tray brings it out; the pointer has not been on it since, so it stays.
            seen = len(drawer.scripts)
            webui._toggle_requested(api, None)
            self.assertEqual(native.tabs[-1], None)
            self._until(lambda: cards[0].visible and cards[0].refreshable.is_set(), "brought out")
            self.assertIn("window.DotBridgeV2.refresh(true)", drawer.scripts[seen:])
            webui._dock_step(api, 102.)
            self.assertEqual((api._dock.phase, api._dock.entered, api._drawer_quiet), ("shown", False, False))
            webui._dock_step(api, 200.)
            self.assertEqual(api._dock.phase, "shown")
            # The tray tucks it away again; closing the chat card then leaves the windows' process alone.
            webui._toggle_requested(api, None)
            self._until(lambda: not cards[0].visible, "tucked away again")
            self.assertTrue(cards[1].visible)
        api._quit_shell = Mock()
        with patch.object(webui.desktop, "is_running", return_value=False):
            self.assertTrue(api.close_chat()["ok"])
        api._quit_shell.assert_not_called()

    def test_the_pointer_on_the_tab_brings_the_sidebar_out_without_the_keyboard(self):
        card = Mock(visible=True, closing=False, motion=Mock(origin=None))
        native = self._Native()
        api = self.api
        api._drawer_card, api._dock_native, api._drawer_open = card, native, True
        api._drawer_dock, api._drawer_side = [0, 0, 1280, 800], "left"
        api._dock.opened()
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752))]
        with patch.object(webui, "_monitors", return_value=displays):
            native.samples = [(True, False, False), (False, False, False), (False, False, False)]
            for moment in (10., 10., 10.5):
                webui._dock_step(api, moment)
            card.request.assert_called_once_with(False, started_ms=None, fresh=True)
            webui._dock_step(api, 10.6)                        # still sliding
            self.assertEqual(native.tabs, [])
            card.visible = False
            webui._dock_step(api, 10.7)
            self.assertEqual(native.tabs, [[0, 0, 4, 752]])     # on the left edge
            native.samples = [(None, False, True), (None, False, False), (None, False, True), (None, False, True)]
            webui._dock_step(api, 11.)                         # on the tab ...
            webui._dock_step(api, 11.1)                        # ... brushed past
            webui._dock_step(api, 12.)
            self.assertEqual(card.request.call_count, 1)
            webui._dock_step(api, 12.2)                        # rested on it
        card.request.assert_called_with(True, started_ms=None)
        self.assertEqual((native.tabs[-1], api._drawer_quiet, api._dock.phase), (None, True, "expanding"))
        card.visible = True                                    # slid back in
        webui._dock_step(api, 12.4)
        self.assertEqual((api._dock.phase, api._drawer_quiet), ("shown", False))   # a later show activates it

    def test_back_on_the_screen_from_the_taskbar_dock_or_tray_it_stays_until_the_pointer_has_been_on_it(self):
        card, native = Mock(visible=True, closing=False, motion=Mock(origin=None)), self._Native()
        api = self.api
        api._drawer_card, api._dock_native, api._drawer_open = card, native, True
        api._drawer_dock = [0, 0, 1280, 800]
        api._dock.opened()

        def steps(samples, moments):
            native.samples = list(samples)
            for moment in moments:
                webui._dock_step(api, moment)
        with patch.object(webui, "_monitors", return_value=[((0, 0, 1280, 800), (0, 0, 1280, 752))]):
            # The pointer has been on it, then it is minimized; the taskbar button or the Dock restores it, which
            # the backend is not told of, with the pointer still down there.
            steps([(True, False, False), (None, False, False), (None, False, False)], (10., 11., 20.))
            steps([(False, False, False)] * 3, (30., 30.2, 30.6))
            self.assertEqual(api._dock.phase, "shown")
            card.request.assert_not_called()
            # Covered by another window with the pointer on it before: the tray or the shortcut brings it to the front.
            steps([(True, False, False)], (31.,))
            with patch.object(webui, "_drawer_buried", return_value=True):
                webui._toggle_requested(api, None)
            card.request.assert_called_once_with(True, started_ms=None)
            steps([(False, False, False)] * 3, (40., 40.2, 40.6))
            self.assertEqual(api._dock.phase, "shown")
            # Nothing seen for a moment (a secure desktop): that time does not count as away.
            steps([(True, False, False), (False, False, False), None, (False, False, False), (False, False, False)],
                  (41., 41.125, 41.25, 41.375, 41.625))
            self.assertEqual(api._dock.phase, "shown")
            steps([(False, False, False)], (41.875,))
        self.assertEqual(api._dock.phase, "collapsing")
        card.request.assert_called_with(False, started_ms=None, fresh=True)

    def test_without_a_tab_the_sidebar_does_not_stay_tucked_away(self):
        card, native = Mock(visible=False, closing=True, motion=None), self._Native()
        native.tab = lambda rect: rect is None
        api = self.api
        api._drawer_card, api._dock_native, api._drawer_open = card, native, True
        api._drawer_dock = [0, 0, 1280, 800]
        api._dock.opened()
        api._dock.tuck()
        with patch.object(webui, "_monitors", return_value=[((0, 0, 1280, 800), (0, 0, 1280, 752))]):
            webui._dock_step(api, 1.)
        card.request.assert_called_once_with(True, started_ms=None)
        self.assertIsNone(api._dock_native)
        self.assertEqual(webui._dock_step(api, 2.), webui._DOCK_IDLE)   # not looked after any more
        api._dock.settled(True)
        with patch.object(webui, "_drawer_buried", return_value=False):
            webui._toggle_requested(api, 3)                            # the tray closes it, as when it floats
        card.request.assert_called_with(False, started_ms=3)
        self.assertFalse(api._drawer_open)

    def test_a_quiet_reveal_shows_the_sidebar_without_activating_it(self):
        from types import SimpleNamespace as NS
        window, card = Mock(), Mock()
        window.native.WindowState = "Normal"
        window.native.Handle.ToInt64.return_value = 77
        window.native.Invoke.side_effect = lambda action: action()
        self.api._drawer_card = card
        self.api._drawer_rect, self.api._drawer_dock = [960, 0, 320, 752], [0, 0, 1280, 800]
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752))]
        with patch.object(webui, "_monitors", return_value=displays), patch("swall.win_dock.show_quietly") as quiet, \
                patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn)}):
            for system in ("win32", "darwin"):
                with patch.object(sys, "platform", system):
                    self.api._drawer_quiet = True
                    webui._drawer_reveal(window, Mock(), self.api)()
                    window.show.assert_not_called()
                    self.api._drawer_quiet = False
                    webui._drawer_reveal(window, Mock(), self.api)()
                    window.show.assert_called_once_with()
                    window.show.reset_mock()
        quiet.assert_called_once_with(77)
        card.motion.order_front.assert_called_once_with()
        # The work area changed while it was tucked away: placed without pywebview's move, which activates.
        window.reset_mock()
        self.api._drawer_rect, self.api._drawer_quiet = [960, 40, 320, 712], True
        with patch.object(webui, "_monitors", return_value=displays), patch("swall.win_dock.show_quietly"), \
                patch.object(webui, "_set_form_rect") as place, patch.object(sys, "platform", "win32"), \
                patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn)}):
            webui._drawer_reveal(window, Mock(), self.api)()
        place.assert_called_once_with(window.native, [960, 0, 320, 752])
        window.move.assert_not_called()
        window.resize.assert_not_called()

    def test_tray_and_shortcut_tuck_a_docked_sidebar_away_and_bring_it_out(self):
        card, native = Mock(visible=True, closing=False, motion=None), self._Native()
        api = self.api
        api._drawer_card, api._present_chat, api._dock_native = card, Mock(), native
        api._drawer_open, api._chat_open = True, True
        api._drawer_dock = [0, 0, 1280, 800]
        api._dock.opened()
        with patch.object(webui, "_drawer_buried", return_value=False):
            webui._toggle_requested(api, 5)
            card.request.assert_called_once_with(False, started_ms=5, fresh=True)
            self.assertEqual((api._drawer_open, api._chat_open, api._dock.phase), (True, True, "collapsing"))
            api._present_chat.assert_not_called()                 # the chat card stays
            webui._toggle_requested(api, 6, hotkey=True)
            card.request.assert_called_with(True, started_ms=6)
            self.assertEqual((api._dock.phase, api._dock.entered, native.tabs), ("expanding", False, [None]))
            api._dock.settled(True)
            self.assertTrue(api.toggle_drawer(True)["drawer_open"])   # a balloon or a double click: it stays out
            self.assertEqual(card.request.call_count, 2)
            self.assertEqual(api.toggle_drawer(), {"ok": True, "drawer_open": True})   # the page's shortcut: tucked
            card.request.assert_called_with(False, started_ms=None, fresh=True)
            self.assertEqual((api._dock.phase, api._chat_open), ("collapsing", True))
            api._dock.settled(False)
            api._dock.tuck()
            self.assertEqual(api.toggle_drawer(), {"ok": True, "drawer_open": True})   # out again
            card.request.assert_called_with(True, started_ms=None)
            api._dock.tuck()
            self.assertEqual(api.toggle_drawer(False), {"ok": True, "drawer_open": False})   # the close button
            self.assertEqual((api._dock.phase, native.tabs[-1], api._chat_open), ("closed", None, False))
            # Floating, the tray puts it away as before, the chat card with it.
            api.toggle_drawer(True)
            api._drawer_dock, api._chat_open = None, True
            webui._toggle_requested(api, 7)
            card.request.assert_called_with(False, started_ms=7)
            self.assertEqual((api._drawer_open, api._chat_open, api._dock.phase), (False, False, "closed"))
            api.toggle_drawer(True)
            self.assertEqual(api.toggle_drawer(), {"ok": True, "drawer_open": False})   # and so does the page's

    class _Form:
        """A form for _watch_drawer_drop: ResizeBegin and ResizeEnd keep their handlers, drag() raises them."""
        class Hook(list):
            def __iadd__(self, handler):
                self.append(handler)
                return self

        def __init__(self):
            self.ResizeBegin, self.ResizeEnd = self.Hook(), self.Hook()

        def drag(self, rect):
            self.ResizeBegin[0](self, None)
            self.rect = rect
            self.ResizeEnd[0](self, None)

    def _docked_at(self, side):
        """The sidebar, open and docked at side of the only display, and the step for pointer samples there."""
        api = self.api
        card, native = Mock(visible=True, closing=False, motion=Mock(origin=None)), self._Native()
        api._drawer_card, api._present_chat, api._dock_native = card, Mock(), native
        api._drawer_open, api._chat_open, api._drawer_inner = True, True, None
        api._drawer_rect = [0 if side == "left" else 960, 0, 320, 752]
        api._drawer_dock, api._drawer_side = [0, 0, 1280, 800], side
        api._dock = webui.DockState(api._dock.docked)
        api._dock.opened()
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752))]

        def leave(at):
            """The pointer comes onto the sidebar and leaves it: the state a second later."""
            native.samples = [(True, False, False)] + [(False, False, False)] * 10
            with patch.object(webui, "_monitors", return_value=displays):
                for step in range(11):
                    webui._dock_step(api, at + step * 0.1)
            return api._dock.phase
        return card, native, displays, leave

    def test_the_pin_keeps_a_docked_sidebar_out_at_once(self):
        api = self.api
        self.assertEqual(api.client_drawer_pinned(), {"ok": True, "pinned": False})   # off by default
        for bad in ("false", 0, None):
            self.assertFalse(api.set_drawer_pinned(bad)["ok"])
        self.assertNotIn("drawer_pinned", webui.backends.read_settings(self.store.data))
        for side in ("right", "left"):
            with self.subTest(side=side):
                self.assertTrue(api.set_drawer_pinned(False)["ok"])
                card, native, displays, leave = self._docked_at(side)
                self.assertEqual(leave(10.), "collapsing")          # not pinned
                card.visible = False
                with patch.object(webui, "_monitors", return_value=displays):
                    webui._dock_step(api, 12.)
                self.assertEqual((api._dock.phase, len(native.tabs)), ("collapsed", 1))
                card.request.reset_mock()
                # Pinned while it is tucked away: it comes out, without the keyboard, and stays.
                self.assertEqual(api.set_drawer_pinned(True), {"ok": True, "pinned": True})
                self.assertIs(webui.backends.read_settings(self.store.data)["drawer_pinned"], True)
                self.assertEqual(api.client_drawer_pinned(), {"ok": True, "pinned": True})
                card.request.assert_called_once_with(True, started_ms=None)
                self.assertEqual((native.tabs[-1], api._drawer_quiet, api._dock.phase), (None, True, "expanding"))
                card.visible = True
                webui._dock_step(api, 13.)
                self.assertEqual(leave(14.), "shown")
                self.assertEqual(webui._dock_step(api, 16.), webui._DOCK_IDLE)   # the pointer is not looked at
                self.assertEqual(webui._docked_side(api), side)     # it still opens and closes past its edge
                card.request.assert_called_once()
                # Unpinned again, docked: it waits for the pointer to come onto it and leave, then it goes.
                self.assertEqual(api.set_drawer_pinned(False), {"ok": True, "pinned": False})
                native.samples = [(False, False, False)] * 9
                with patch.object(webui, "_monitors", return_value=displays):
                    for step in range(9):
                        webui._dock_step(api, 20. + step * 0.1)
                self.assertEqual(api._dock.phase, "shown")
                self.assertEqual(leave(30.), "collapsing")
                # Set to what it is: a sidebar tucked away stays so.
                card.request.reset_mock()
                self.assertTrue(api.set_drawer_pinned(False)["ok"])
                self.assertEqual(api._dock.phase, "collapsing")
                card.request.assert_not_called()

    def test_a_pin_that_cannot_be_saved_stays_as_it_was(self):
        _, _, _, leave = self._docked_at("right")
        with patch.object(webui.backends, "update_setting", side_effect=OSError("disk")):
            self.assertFalse(self.api.set_drawer_pinned(True)["ok"])
        self.assertEqual(self.api.client_drawer_pinned(), {"ok": True, "pinned": False})
        self.assertEqual(leave(10.), "collapsing")

    def test_pinned_the_tray_and_the_shortcuts_close_a_docked_sidebar_as_a_floating_one(self):
        api = self.api
        toggles = {"tray": lambda: webui._toggle_requested(api, None),
                   "hotkey": lambda: webui._toggle_requested(api, None, hotkey=True),
                   "page": api.toggle_drawer}
        for pinned, after in ((False, (True, True, "collapsing")), (True, (False, False, "closed"))):
            for name, toggle in toggles.items():
                with self.subTest(pinned=pinned, toggle=name), patch.object(webui, "_drawer_buried", return_value=False), \
                        patch.object(webui, "_drawer_elsewhere", return_value=False):
                    self.assertTrue(api.set_drawer_pinned(pinned)["ok"])
                    self._docked_at("left")
                    self.assertTrue(toggle()["ok"])
                    self.assertEqual((api._drawer_open, api._chat_open, api._dock.phase), after)
                    self.assertEqual(api._drawer_dock, [0, 0, 1280, 800])    # where it opens again
                    toggle()
                    self.assertTrue(api._drawer_open)
                    self.assertNotIn(api._dock.phase, ("closed", "collapsing"))

    def test_no_drag_changes_the_pin(self):
        # The place where it is let go decides the side it docks to, however far it was dragged out, and nothing else.
        api = self.api
        start = {"right": [960, 0, 320, 752], "left": [0, 0, 320, 752]}
        for pinned, after in ((False, "collapsing"), (True, "shown")):
            for side, home in start.items():
                other = start["left" if side == "right" else "right"]
                out = 1 if side == "right" else -1
                ends = {"not moved": [home], "1 px sideways": [[home[0] - out, 0, 320, 752]],
                        "1 px down": [[home[0], 1, 320, 752]], "down and up": [[home[0], 60, 320, 752], home],
                        "far out": [[home[0] + out * 200, 0, 320, 752]],
                        "away and back": [[500, 100, 320, 600], home], "other side and back": [other, home]}
                for name, places in ends.items():
                    with self.subTest(pinned=pinned, side=side, drag=name):
                        self.assertTrue(api.set_drawer_pinned(pinned)["ok"])
                        card, _, displays, leave = self._docked_at(side)
                        form = self._Form()
                        with patch.object(webui, "_form_rect", side_effect=lambda form: list(form.rect)), \
                                patch.object(webui, "_set_form_rect", side_effect=lambda f, r: setattr(f, "rect", r)), \
                                patch.object(webui, "_monitors", return_value=displays):
                            form.rect = home
                            webui._watch_drawer_drop(form, api, card)
                            for place in places:
                                form.drag(place)
                        self.assertEqual((api._drawer_dock, api._drawer_side, api._drawer_rect),
                                         ([0, 0, 1280, 800], side, home))
                        self.assertIs(webui.backends.read_settings(self.store.data)["drawer_pinned"], pinned)
                        self.assertEqual(leave(10.), after)

    def test_a_start_takes_the_saved_pin_on_both_sides(self):
        import json
        from unittest.mock import MagicMock
        displays = [((0, 0, 1280, 800), (0, 0, 1280, 752))]
        for side in ("right", "left"):
            for saved, after in (({}, "collapsing"), ({"drawer_pinned": False}, "collapsing"),
                                 ({"drawer_pinned": True}, "shown"), ({"drawer_on_top": True}, "collapsing")):
                with self.subTest(side=side, saved=saved):
                    settings = {"drawer_docked": {"monitor": [0, 0, 1280, 800], "side": side}, **saved}
                    (self.store.data / "settings.json").write_text(json.dumps(settings), "utf-8")
                    self.api._drawer_pinned = after != "shown"      # what must not be left from before
                    binding = Mock(screens=[])
                    binding.create_window.side_effect = [MagicMock(), MagicMock()]
                    with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                            patch.object(webui, "_monitors", return_value=displays):
                        webui._start_shell(binding, self.api, lock.token, None, None)
                    self.assertIs(webui.backends.read_settings(self.store.data)["drawer_pinned"], after == "shown")
                    self.assertEqual([kw["on_top"] for _, kw in binding.create_window.call_args_list], [True, False])
                    self.assertEqual((self.api._drawer_dock, self.api._drawer_side), ([0, 0, 1280, 800], side))
                    self.assertEqual(self._docked_at(side)[3](10.), after)

    def test_a_display_that_comes_and_goes_leaves_the_pin_as_it_is(self):
        from types import SimpleNamespace as NS
        api = self.api
        beside = {"right": ((1280, 0, 2560, 1024), (1280, 0, 2560, 976)),
                  "left": ((-1920, 0, 0, 1080), (-1920, 0, 0, 1040))}
        for pinned, after in ((False, "collapsing"), (True, "shown")):
            for side, display in beside.items():
                with self.subTest(pinned=pinned, side=side):
                    api._window = None
                    self.assertTrue(api.set_drawer_pinned(pinned)["ok"])
                    card, _, displays, leave = self._docked_at(side)
                    api._window = Mock()
                    api._window.native.WindowState = "Normal"
                    api._window.native.Invoke.side_effect = lambda action: action()
                    with patch.object(sys, "platform", "win32"), patch.object(webui, "_set_form_rect"), \
                            patch.object(webui, "_display_list", side_effect=lambda: list(displays)), \
                            patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn)}):
                        displays.append(display)
                        webui._redock(api)
                        self.assertEqual((api._drawer_dock, api._drawer_inner), (None, [0, 0, 1280, 800]))
                        level = lambda: api._window.native.TopMost
                        if not pinned:
                            self.assertIs(level(), False)                   # and below other windows, as one that floats
                        self.assertEqual(leave(10.), "shown")               # floating beside it
                        displays.remove(display)
                        webui._redock(api)
                        if not pinned:
                            self.assertIs(level(), True)
                        # Closed while the display comes and goes: the next show finds it out.
                        window = Mock()
                        for there, on_top in (([display], False), ([], True)):
                            webui._fit_drawer(api, window, [*displays, *there])
                            self.assertIs(api._drawer_dock is None, bool(there))
                            if not pinned:
                                self.assertIs(level(), on_top)
                    self.assertEqual((api._drawer_dock, api._drawer_side), ([0, 0, 1280, 800], side))
                    self.assertEqual(leave(20.), after)

    def test_in_another_space_one_click_brings_a_docked_sidebar_out(self):
        # macOS, the user in a full-screen app and the docked sidebar on the desktop: tucking it away there, where
        # nobody sees it, would take a second click to show it, as putting it away did before 9fc2ba7.
        card, native = Mock(visible=True, closing=False, motion=Mock(origin=None)), self._Native()
        card.motion.miniaturized.return_value = False
        api = self.api
        api._drawer_card, api._present_chat, api._dock_native = card, Mock(), native
        api._drawer_open, api._chat_open = True, True
        api._drawer_dock = [0, 0, 1280, 800]
        api._dock.opened()
        api._dock.pointer(True, False, 1.)                      # the pointer has been on it
        with patch.object(sys, "platform", "darwin"):
            card.motion.on_active_space.return_value = False
            webui._toggle_requested(api, 5, in_sight=False)
            card.reappear.assert_called_once_with(5)
            card.request.assert_not_called()
            self.assertEqual((api._dock.phase, api._dock.entered, api._drawer_open), ("shown", False, True))
            card.visible = False                                  # clicked again while it is on its way
            webui._toggle_requested(api, 6, in_sight=False)
            card.request.assert_not_called()
            self.assertEqual(api._dock.phase, "shown")
            # Tucked away at its edge on the desktop (the tab is not in the full-screen space either): one click.
            api._dock.tuck()
            api._dock.settled(False)
            card.reset_mock()
            webui._toggle_requested(api, 7, in_sight=False)
            card.request.assert_called_once_with(True, started_ms=7)
            card.reappear.assert_not_called()
            self.assertEqual((api._dock.phase, api._dock.entered, native.tabs[-1]), ("expanding", False, None))
            # Out in front of the user: a click tucks it away at its edge, as on Windows.
            api._dock.settled(True)
            card.visible, card.motion.on_active_space.return_value = True, True
            card.reset_mock()
            webui._toggle_requested(api, 8, in_sight=True)
            card.request.assert_called_once_with(False, started_ms=8, fresh=True)
            card.reappear.assert_not_called()
            self.assertEqual((api._dock.phase, api._drawer_open), ("collapsing", True))

    def test_a_click_that_the_pointer_has_overtaken_leaves_the_sidebar_tucked_away(self):
        # A click on the tray icon to tuck a docked sidebar away. The pointer, gone to the icon, tucks it away by
        # itself half a second after it left, maybe before the click gets here: on Windows the click waits for the
        # double click time while the sidebar is out, and a request takes a moment (on macOS the menu bar's click
        # looks at the spaces first). Brought out again by the click, it would stay out, the pointer being elsewhere.
        card, native = Mock(visible=True, closing=False, motion=Mock(origin=None)), self._Native()
        api = self.api
        api._drawer_card, api._present_chat, api._dock_native = card, Mock(), native
        api._drawer_dock = [0, 0, 1280, 800]
        now, wall = [0.], 1_766_000_000_000              # monotonic seconds; the wall clock's ms at monotonic 0
        away, on, pressed = (False, False, False), (True, False, False), (False, True, False)

        def out():
            """What the Windows tray asks when a click comes, and again before it sends one that has waited
            (ResidentTray.sidebar_open, test_tray)."""
            return api._drawer_open is True and not api._dock.tucked

        def steps(samples, moments):
            native.samples = list(samples)
            for moment in moments:
                now[0] = moment
                webui._dock_step(api, moment)

        def sent(at):
            """The tray's toggle, sent at monotonic at (desktop.open_review takes the wall clock), arrives now."""
            return webui._toggle_requested(api, wall + round(at * 1000))

        def opened():
            card.reset_mock()
            card.visible, api._drawer_open = True, True
            api._dock.opened()
            api._dock.settled(True)
            steps([on], (10.,))                           # the user works in it

        with patch.object(webui, "_monitors", return_value=[((0, 0, 1280, 800), (0, 0, 1280, 752))]), \
                patch.object(webui, "_drawer_buried", return_value=False), \
                patch.object(webui.time, "monotonic", side_effect=lambda: now[0]), \
                patch.object(webui.time, "time_ns", side_effect=lambda: (wall * 1000 + round(now[0] * 1e6)) * 1000):
            # A short click, between two looks at the pointer: the sidebar slides out 0.5 s after the pointer left
            # it, before the double click time is over. Then the tray sends nothing (test_tray).
            opened()
            steps([away] * 3, (10.1, 10.2, 10.3))         # released at 10.3: out, so the click waits
            self.assertTrue(out())
            steps([away] * 4, (10.4, 10.5, 10.6, 10.7))
            self.assertEqual((api._dock.phase, out()), ("collapsing", False))   # at 10.8, when the wait is over
            # A press that a look saw: the double click time is over first, and the click is sent while it is out,
            # but the pointer tucks it away before the request arrives.
            opened()
            steps([pressed, away, away], (10.2, 10.3, 10.7))   # away from 10.3 on
            now[0] = 10.75
            self.assertTrue(out())                         # the double click time is over: sent
            steps([away], (10.81,))
            self.assertEqual(api._dock.phase, "collapsing")
            now[0] = 10.83                                 # the request arrives
            self.assertTrue(sent(10.75)["ok"])
            card.request.assert_called_once_with(False, started_ms=None, fresh=True)   # the pointer's tuck only
            self.assertEqual(api._dock.phase, "collapsing")
            # Control: a click on a sidebar that the pointer had tucked away before it brings it out.
            card.visible = False
            steps([away], (10.9,))
            self.assertEqual(api._dock.phase, "collapsed")
            now[0] = 11.5
            self.assertFalse(out())                        # sent at once
            sent(11.5)
            card.request.assert_called_with(True, started_ms=wall + 11500)
            self.assertEqual((api._dock.phase, api._dock.entered), ("expanding", False))
            # Nor is a toggle overtaken whose time is none, or that is older than _OVERTAKEN.
            for started_ms in (5, wall + 10750 - round(webui._OVERTAKEN * 1000) - 1):
                opened()
                steps([away] * 7, (10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7))
                self.assertEqual(api._dock.phase, "collapsing")
                now[0] = 10.75
                webui._toggle_requested(api, started_ms)
                card.request.assert_called_with(True, started_ms=started_ms)
                self.assertEqual(api._dock.phase, "expanding")

    def test_a_scan_brings_a_tucked_away_sidebar_out_with_the_card(self):
        card = Mock(visible=False, closing=True, motion=None)
        api = self.api
        api._drawer_card, api._present_chat, api._drawer_open = card, Mock(), True
        api._drawer_dock = [0, 0, 1280, 800]
        api._dock.opened()
        api._dock.tuck()
        webui._scan_open(api, [self.item["repo"], self.item["filename"]])
        api._present_chat.assert_called_once()
        card.request.assert_called_once_with(True, started_ms=None)
        self.assertEqual((api._dock.phase, api._dock.entered), ("expanding", False))
        api._drawer_open = False                                   # a closed sidebar stays closed
        api._dock.closed()
        card.reset_mock()
        webui._scan_open(api, [self.item["repo"], self.item["filename"]])
        card.request.assert_not_called()
        # A warning's card brings it out too; a warning that is gone by now changes nothing.
        warning = [self.item["repo"], webui.changes.WARNING_FOCUS_PREFIX + "0" * 40]
        api._drawer_open = True
        for found, brought in ((ValueError("gone"), False), ({"group": self.item["repo"], "label": "chat"}, True)):
            api._dock.opened()
            api._dock.tuck()
            card.reset_mock()
            with patch.object(api, "_group_chat_target", side_effect=[found]):
                webui._scan_open(api, warning)
            self.assertEqual((card.request.called, api._dock.phase), (brought, "expanding" if brought else "collapsing"))
        card.request.assert_called_once_with(True, started_ms=None)

    def test_the_tray_or_the_shortcut_that_brings_a_tucked_away_sidebar_out_scans(self):
        # Brought out from its edge by the tray (a click, or its menu) or the shortcut, the sidebar is opened, and it
        # scans. Tucked away by them it does not; nor when the pointer brings it out (resting on its tab), nor when
        # the pointer has tucked it away before a click sent while it was out arrives (that click is done).
        import time
        api = self.api
        api._drawer_card, api._present_chat = Mock(visible=True, closing=False, motion=None), Mock()
        api._dock_native, api._drawer_dock, api._drawer_open = self._Native(), [0, 0, 1280, 800], False

        def asked(trigger=None, **request):
            if trigger:
                webui.desktop.open_review(self.store.data, trigger)
            elif request:
                (self.store.data / "ui-requests").mkdir(exist_ok=True)
                webui.write_json(self.store.data / "ui-requests" / "toggle.json", dict(token=lock.token, **request))
            stop = Mock()
            stop.wait.side_effect = [False, True]
            with patch.object(webui.desktop, "scan_on_open") as scan:
                webui._watch_ui(api, lock.token, stop)
            return scan.call_count

        with FileLock(self.store.data / "ui.lock", None) as lock, patch.object(sys, "platform", "linux"), \
                patch.object(webui.desktop, "setup_complete", return_value=True), patch.object(webui.desktop, "launch"):
            self.assertEqual(asked("click"), 1)                            # opened
            for trigger in ("click", "hotkey", "menu"):
                api._dock.settled(True)
                self.assertEqual((asked(trigger), api._dock.phase), (0, "collapsing"))   # out: tucked away
                api._dock.settled(False)
                self.assertEqual((asked(trigger), api._dock.phase), (1, "expanding"))    # brought out: opened
            # The pointer tucks it away, and brings it out (resting on its tab): no scan.
            now = time.monotonic()
            api._dock.settled(True)
            api._dock.pointer(True, False, now - 2.1)
            api._dock.pointer(False, False, now - 2)
            self.assertEqual(api._dock.tick(now - 1.4), "collapse")
            api._dock.settled(False)
            api._dock.tab(True, now - 1)
            self.assertEqual(api._dock.tick(now - 0.8), "expand")
            self.assertEqual(asked(), 0)
            # A click sent 0.3 seconds ago, while it was out, that the pointer has done since: it stays at its edge.
            now = time.monotonic()
            api._dock.settled(True)
            api._dock.pointer(False, False, now - 0.7)
            self.assertEqual(api._dock.tick(now - 0.1), "collapse")
            self.assertEqual(asked(action="toggle", started_ms=time.time_ns() // 1_000_000 - 300), 0)
            self.assertEqual(api._dock.phase, "collapsing")
            self.assertEqual(asked("hotkey"), 1)                           # given now: brought out, opened

    def test_a_show_brings_a_docked_sidebar_out_and_it_stays_until_the_pointer_has_been_on_it(self):
        # The "show" request (_watch_ui): a double click on the tray icon, Enter on it, the Start menu and the
        # desktop's Dot Bridge on Windows; a clicked balloon and a finished update check on both systems.
        from types import SimpleNamespace as NS
        api = self.api
        api._window = api._chat_window = Mock(native=None)
        api._drawer_dock = [0, 0, 1280, 800]

        def show():
            directory = self.store.data / "ui-requests"
            directory.mkdir(exist_ok=True)
            webui.write_json(directory / "show.json", dict(token="token", action="show", in_sight=False, started_ms=5))
            stop = Mock()
            stop.wait.side_effect = [False, True]
            with patch.object(webui, "_redock"), patch.object(api, "_refresh"), \
                    patch.object(api, "client_theme", return_value="light"), \
                    patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn)}):
                webui._watch_ui(api, "token", stop)

        for platform in ("win32", "darwin"):
            with self.subTest(platform), patch.object(sys, "platform", platform):
                card, native = Mock(visible=True, closing=False, motion=Mock(origin=None)), self._Native()
                card.motion.miniaturized.return_value, card.motion.on_active_space.return_value = False, True
                api._drawer_card, api._slide_drawer, api._dock_native = card, card.request, native
                api._drawer_open = True
                api._dock.closed()
                api._dock.opened()
                # Tucked away at its edge: it slides back, its tab goes, and it stays out until the pointer has been
                # on it.
                api._dock.pointer(True, False, 1.)
                api._dock.tuck()
                api._dock.settled(False)
                card.visible = False
                show()
                card.request.assert_called_once_with(True, started_ms=None)
                card.reappear.assert_not_called()
                self.assertIn(None, native.tabs)
                self.assertEqual((api._dock.phase, api._dock.entered, api._drawer_open), ("expanding", False, True))
                card.visible = True
                native.samples = [(False, False, False)] * 3
                with patch.object(webui, "_monitors", return_value=[((0, 0, 1280, 800), (0, 0, 1280, 752))]):
                    for moment in (2., 3., 9.):
                        webui._dock_step(api, moment)
                self.assertEqual(api._dock.phase, "shown")
                card.request.assert_called_once()
        # macOS, out on the desktop while the user is in a full-screen app: brought into the user's space at once,
        # not tucked away there, and it stays until the pointer has been on it.
        api._dock.pointer(True, False, 10.)
        card.motion.on_active_space.return_value = False
        with patch.object(sys, "platform", "darwin"):
            show()
        card.reappear.assert_called_once_with(5)
        self.assertEqual((api._dock.phase, api._dock.entered, api._drawer_open), ("shown", False, True))

    def test_closed_some_other_way_the_tab_goes_too(self):
        native = self._Native()
        api = self.api
        api._drawer_card, api._dock_native, api._drawer_open = Mock(visible=False), native, True
        api._drawer_dock = [0, 0, 1280, 800]
        api._dock.opened()
        api._dock.tuck()
        api._dock.settled(False)
        api._drawer_quiet = True                                   # the pointer was bringing it out
        webui.ClientApi.toggle_drawer(api, False)                  # hidden while work finishes (Leaving)
        webui._dock_step(api, 1.)
        self.assertEqual((native.tabs, api._dock.phase, api._drawer_quiet), ([None], "closed", False))
        self.assertEqual(webui._dock_step(api, 2.), webui._DOCK_IDLE)
        api._drawer_open = True                                    # opened again by whatever way
        webui._dock_step(api, 3.)
        self.assertEqual((api._dock.phase, api._dock.entered), ("shown", False))

    def _mac_main_thread(self, displays, answers=True):
        """macOS for _redock: what AppHelper.callAfter posts runs on a stand-in main thread of its own (or never, when
        it does not answer); the displays are read there. Yields the threads that read them."""
        from contextlib import ExitStack
        from threading import Thread, current_thread
        from types import SimpleNamespace as NS
        readers = []

        def call_after(step):
            if answers:
                thread = Thread(target=step, name="main thread")
                thread.start()
                thread.join()

        def read():
            readers.append(current_thread().name)
            return displays
        helper = NS(callAfter=call_after)
        stack = ExitStack()
        stack.enter_context(patch.object(sys, "platform", "darwin"))
        stack.enter_context(patch.dict(sys.modules, {"PyObjCTools": NS(AppHelper=helper),
                                                     "PyObjCTools.AppHelper": helper}))
        stack.enter_context(patch.object(webui, "_mac_monitors", side_effect=read))
        return stack, readers

    def test_macos_follows_display_changes_too_and_tucked_away_only_the_tab_moves(self):
        native = self._Native()
        card = Mock(visible=True, closing=False, motion=Mock(origin=None))
        card.motion.miniaturized.return_value = False
        api = self.api
        api._window, api._drawer_card, api._dock_native, api._drawer_open = Mock(), card, native, True
        api._drawer_rect, api._drawer_dock = [1120, 25, 320, 875], [0, 0, 1440, 900]
        api._dock.opened()
        displays = [((0, 0, 1440, 900), (0, 25, 1440, 830))]          # the Dock came up
        stack, readers = self._mac_main_thread(displays)
        with stack:
            webui._redock(api)
            (task, args), = card.queue.put.call_args.args
            task(*args)                                            # on the card's worker
            card.motion.place.assert_called_once_with([1120, 25, 320, 805])
            self.assertEqual(api._drawer_rect, [1120, 25, 320, 805])
            api._dock.tuck()
            api._dock.settled(False)
            card.visible = False
            displays[0] = ((0, 0, 1440, 900), (0, 25, 1440, 900))
            card.queue.reset_mock()
            webui._redock(api)
            self.assertEqual(native.tabs, [[1436, 25, 4, 875]])
            card.queue.put.assert_not_called()
            # A display put beside its edge: that edge is inner now. It floats and comes out.
            displays.append(((1440, 0, 2880, 900), (1440, 0, 2880, 900)))
            webui._redock(api)
        self.assertIsNone(api._drawer_dock)
        self.assertEqual((api._dock.phase, native.tabs[-1]), ("expanding", None))
        card.request.assert_called_once_with(True, started_ms=None)
        self.assertIs(api._drawer_quiet, True)                    # nobody asked for it: the keyboard stays put
        # That display unplugged again: docked again, and out until the pointer has been on it.
        api._dock.settled(True)
        api._dock.pointer(True, False, 1.)
        displays.pop()
        stack, more = self._mac_main_thread(displays)
        with stack:
            webui._redock(api)
        self.assertEqual((api._drawer_dock, api._drawer_inner, api._dock.entered), ([0, 0, 1440, 900], None, False))
        # NSScreen is read on the main thread only, never on the watcher's (R-N3).
        self.assertEqual(set(readers + more), {"main thread"})
        self.assertEqual(len(readers + more), 4)
        # A main thread that does not answer in time: nothing is read, nothing moves, the next look tries again.
        from swall import mac_dock
        displays.append(((1440, 0, 2880, 900), (1440, 0, 2880, 900)))
        stack, late = self._mac_main_thread(displays, answers=False)
        with stack, patch.object(mac_dock, "STEP_TIMEOUT", 0.01):
            webui._redock(api)
        self.assertEqual((late, api._drawer_dock, api._drawer_inner), ([], [0, 0, 1440, 900], None))
        # The watcher looks at displays on macOS as well.
        stop = Mock()
        stop.wait.side_effect = [False, True]
        with patch.object(sys, "platform", "darwin"), patch.object(webui, "_redock") as redock:
            webui._watch_ui(api, "token", stop)
        redock.assert_called_once_with(api)

    def test_the_tab_takes_the_accent_of_a_new_theme_at_once(self):
        # R-N2: made in the theme of the start, it follows a change of theme (the settings file changed) on both
        # systems, and only a change.
        from types import SimpleNamespace as NS
        api = self.api
        api._drawer_open = True
        api._window = api._chat_window = Mock(native=None)
        clock = iter(range(0, 10000, 10))
        for platform, index in (("darwin", 1), ("win32", 0)):
            native = api._dock_native = self._Native()
            stop = Mock()
            stop.wait.side_effect = [False] * 5 + [True]
            with patch.object(sys, "platform", platform), patch.object(webui, "_redock"), \
                    patch.object(api, "_refresh"), patch.object(webui.time, "monotonic", side_effect=lambda: next(clock)), \
                    patch.object(api, "client_theme", side_effect=["light", "light", "dark", "dark", "light"]), \
                    patch.dict(sys.modules, {"System": NS(Action=lambda fn: fn)}):
                webui._watch_ui(api, "token", stop)
            light, dark = webui._TAB_COLORS[False][index], webui._TAB_COLORS[True][index]
            self.assertEqual(native.tabs, [("color", light), ("color", dark), ("color", light)], platform)
        # The accent is the page's (dotbridge.css --blue of each theme), as a COLORREF and as sRGB components.
        css = (WEB / "v2/dotbridge.css").read_text("utf8")
        for colorref, rgb in webui._TAB_COLORS.values():
            parts = (colorref & 0xFF, colorref >> 8 & 0xFF, colorref >> 16 & 0xFF)
            self.assertEqual(tuple(round(part * 255) for part in rgb), parts)
            self.assertIn("--blue: #{:02X}{:02X}{:02X};".format(*parts), css)

    def test_macos_places_a_docked_sidebar_only_out_of_the_dock(self):
        card = Mock(visible=True, closing=False, motion=Mock(origin=None))
        self.api._drawer_rect = [1120, 25, 320, 875]
        for minimized in (True, None):                             # in the Dock, or the main thread did not say
            card.motion.miniaturized.return_value = minimized
            webui._place_docked(self.api, card, [1120, 25, 320, 805])
        card.motion.place.assert_not_called()
        self.assertEqual(self.api._drawer_rect, [1120, 25, 320, 875])
        card.motion.miniaturized.return_value = False
        webui._place_docked(self.api, card, [1120, 25, 320, 805])
        card.motion.place.assert_called_once_with([1120, 25, 320, 805])
        self.assertEqual(self.api._drawer_rect, [1120, 25, 320, 805])

    def test_the_folder_picker_keeps_a_docked_sidebar_out(self):
        seen = []

        def dialog(kind, directory):
            seen.append(set(self.api._dock.holds))
            return None
        self.api._window = Mock(create_file_dialog=dialog)
        with patch.dict(sys.modules, {"webview": Mock()}):
            self.assertEqual(webui._choose_folder(self.api, str(self.store.data)), {"path": None})
            self.api._window.create_file_dialog = Mock(side_effect=OSError("no picker"))
            self.assertEqual(webui._choose_folder(self.api, unopened={"ok": False}), {"ok": False})
        self.assertEqual((seen, self.api._dock.holds), ([{"picker"}], set()))
        # The other pickers go through _dialog: files to send, where to save, a folder for the chat card.
        seen.clear()
        self.api._window = Mock(create_file_dialog=lambda kind, **options: seen.append(set(self.api._dock.holds)))
        with patch.dict(sys.modules, {"webview": Mock()}):
            self.assertEqual(webui._choose_folder(self.api, str(self.store.data), chat=True), {"path": None})
            self.assertIsNone(self.api._dialog("open", allow_multiple=True))
        self.assertEqual((seen, self.api._dock.holds), ([{"picker"}, {"picker"}], set()))

    def test_the_page_reports_its_holds_all_at_once(self):
        api = self.api
        self.assertEqual(api.client_drawer_hold(["dialog", "input"], 1000, 1),
                         {"ok": True, "current": True, "generation": 1000, "sequence": 1})
        self.assertEqual(api._dock.holds, {"dialog", "input"})
        self.assertEqual(api.client_drawer_hold([], 900, 7),                       # an old page
                         {"ok": True, "current": False, "generation": 1000, "sequence": 1})
        self.assertEqual(api._dock.holds, {"dialog", "input"})
        # Two reports sent one after the other (compositionstart, compositionend) that pywebview, a thread for each
        # call, has applied the other way round: the later report stays.
        self.assertTrue(api.client_drawer_hold(["input"], 1000, 3)["current"])
        self.assertEqual(api.client_drawer_hold(["ime", "input"], 1000, 2),
                         {"ok": True, "current": False, "generation": 1000, "sequence": 3})
        self.assertEqual(api._dock.holds, {"input"})
        self.assertEqual(api.client_drawer_hold([], 2000, 1)["current"], True)
        self.assertEqual(api._dock.holds, set())
        for args in ((["picker"], 3000, 1), (["drag"], 3000, 1), ("input", 3000, 1), (["input"], "1", 1),
                     (["input"], True, 1), (["input"], -1, 1), (["input"], 2 ** 53, 1), (["input"], 3000, "2"),
                     (["input"], 3000, False), (["input"], 3000, -1), (["input"], 3000, 2 ** 53)):
            self.assertFalse(api.client_drawer_hold(*args)["ok"], args)
        self.assertEqual(api._dock.holds, set())

WEB = Path(__file__).resolve().parents[1] / "swall" / "web"
CSP = {"default-src": ["'none'"], "script-src": ["'self'", "'unsafe-eval'"], "style-src": ["'self'"],
       "img-src": ["'self'", "data:"], "font-src": ["'self'"], "connect-src": ["'none'"],
       "form-action": ["'none'"], "base-uri": ["'none'"], "frame-ancestors": ["'none'"]}
FORBIDDEN = re.compile(
    r"\b(?:innerHTML|outerHTML|insertAdjacentHTML|eval)\b|\bdocument\s*\.\s*write(?:ln)?\b"
    r"|\bnew\s+Function\b|\b(?:setTimeout|setInterval)\s*\(\s*['\"\x60]"
    r"|<a\b[^>]*\bhref\b|\bwindow\s*\.\s*open\b|\blocation(?:\s*\.\s*href)?\s*=(?!=)"
    r"|\bcreateElement\s*\(\s*['\"]a['\"]\s*\)", re.IGNORECASE)


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []
        self.script = False
        self.inline_script = []

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))
        if tag == "script":
            self.script = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.script = False

    def handle_data(self, data):
        if self.script and data.strip():
            self.inline_script.append(data)


class StaticPageTests(unittest.TestCase):
    # A native dialog (confirm, alert, prompt) stops the sidebar's page and lies outside the window: the backend must
    # hear of it first (withHold), or a docked sidebar slides out under it (design §6.4).
    NATIVE_DIALOG = re.compile(r"(?<![\w.$])(?:window\.)?(confirm|alert|prompt)\s*\(")
    HELD_DIALOG = re.compile(r'withHold\("dialog", function \(\) \{ return (?:window\.)?$')

    def bare_native_dialogs(self, source):
        return [source[:found.start()].count("\n") + 1 for found in self.NATIVE_DIALOG.finditer(source)
                if not self.HELD_DIALOG.search(source[:found.start()])]

    def test_every_native_dialog_of_the_sidebar_holds_it_out(self):
        # Positive control: what the check must report and what it must leave.
        synthetic = ('if (!confirm("x")) {}\nif (!window.alert("y")) {}\nconst z = prompt ("z");\n'
                     'var a = withHold("dialog", function () { return window.confirm("ok"); });\n'
                     'devicesCtrl.confirm(1); reconfirm(2);\n')
        self.assertEqual(self.bare_native_dialogs(synthetic), [1, 2, 3])
        # None is left: the skip-AI confirmation in the settings is a dialog of the page now (openDrawerDialog),
        # held as any open dialog is (test_the_sidebar_page_reports_what_holds_it_out).
        for name in ("drawer.js", "devices.js"):
            source = (WEB / "v2" / name).read_text("utf-8")
            with self.subTest(name):
                self.assertEqual(self.bare_native_dialogs(source), [])

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_the_sidebar_page_reports_what_holds_it_out(self):
        script = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const $ = id => document.getElementById(id);
const observers = [];
global.MutationObserver = class { constructor(fn) { observers.push(fn); } observe() {} };
run(async () => {
  const sent = [];
  let reply = null, focused = true;
  const page = openPage("drawer.html", {api: {
    client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: null}),
    drawer_data: () => ({ok: true, language: "en", groups: [{group: "o/a"}], pending: [], starred: [], status: {},
                         hotkey: "Alt+Z", hotkey_ready: true}),
    get_settings: () => ({ok: true, language: "en", languages: [], hotkey: "Alt+Z", backend: "claude",
                          handoff_options: [], skip_notice: "Skip?",
                          options: [{id: "claude", label: "Claude", available: true}, {id: "none", label: "None", available: true}]}),
    client_drawer_hold: (reasons, generation, sequence) => {
      sent.push([reasons.join(" "), generation, sequence]);
      return reply ? reply(generation, sequence) : {ok: true, current: true, generation, sequence};
    }}});
  document.hasFocus = () => focused;
  // The style sheet hides a closed card, sheet, menu or dialog (visibility: hidden); fake_dom applies no CSS.
  const shown = el => {
    const layer = el.closest(".remark-card, .drawer-sheet, .context-menu, .upgrade-modal-backdrop, .upgrade-confirm-backdrop");
    return !el.closest(".is-hidden-el, [hidden]") && (!layer || layer.classList.contains("is-open"));
  };
  document.querySelectorAll("[role='menu'], [role='dialog'], [role='alertdialog']").forEach(el => { el.checkVisibility = () => shown(el); });
  await page.ready;
  page.runTimers();
  const last = () => sent[sent.length - 1][0];
  const generation = sent[0][1];
  assert.equal(typeof generation, "number");
  assert.deepEqual(sent.map(s => s[0]), [""]);                 // loaded: nothing open, the last page's holds go
  const field = $("add-group-branch");
  field.focus();
  page.fire(field, "focusin");
  page.runTimers();
  assert.equal(last(), "input");
  focused = false;                                            // another application has the keyboard
  page.window.dispatchEvent(page.event("blur"));
  page.runTimers();
  assert.equal(last(), "");
  focused = true;
  page.window.dispatchEvent(page.event("focus"));
  page.runTimers();
  assert.equal(last(), "input");
  page.fire(field, "compositionstart");                       // at once: the candidate window is outside
  assert.equal(last(), "ime input");
  page.fire(field, "compositionend");
  page.runTimers();
  assert.equal(last(), "input");
  field.blur();
  page.fire(field, "focusout");
  page.runTimers();
  assert.equal(last(), "");
  const select = $("bridge-platform");
  page.fire(select, "mousedown", {button: 0});                // its list opens outside the window
  assert.equal(last(), "select");
  page.fire(select, "change");
  page.runTimers();
  assert.equal(last(), "");
  page.fire(select, "keydown", {key: "F4"});
  page.runTimers();
  assert.equal(last(), "select");
  page.fire(select, "keydown", {key: "Escape"});
  page.runTimers();
  assert.equal(last(), "");
  // Closed without a change (the same option again, a click outside the list): no event says so, but the page
  // has the pointer again, which the open list keeps.
  page.fire(select, "mousedown", {button: 0});
  page.fire(select, "mouseup", {button: 0});
  page.fire(select, "click", {button: 0});
  page.runTimers();
  assert.equal(last(), "select");
  page.fire(select, "mousemove", {buttons: 1});
  page.runTimers();
  assert.equal(last(), "select");
  page.fire(select, "mousemove", {buttons: 0});
  page.runTimers();
  assert.equal(last(), "");
  page.fire(select, "mousedown", {button: 0});
  assert.equal(last(), "select");
  page.fire(select, "focusout");                              // the focus, or the window's, went elsewhere
  page.runTimers();
  assert.equal(last(), "");
  page.fire(select, "keydown", {key: "F4"});
  page.runTimers();
  assert.equal(last(), "select");
  page.fire(select, "keyup", {key: "Escape"});                // the list took the key down
  page.runTimers();
  assert.equal(last(), "");
  const realNow = Date.now;
  page.fire(select, "keydown", {key: "F4"});
  page.runTimers();
  assert.equal(last(), "select");
  const opened = realNow();
  Date.now = () => opened + 15000;                            // nothing has said that it closed
  page.runTimers();                                           // the next look while anything is held
  Date.now = realNow;
  assert.equal(last(), "");
  // The close question (the first close), as the upgrade confirmations, is an alertdialog: held all the same.
  for (const [el, cls, reason] of [[$("pending-context-menu"), "is-open", "menu"], [$("remark-card"), "is-open", "dialog"],
                                   [$("close-ask-backdrop"), "is-open", "dialog"], [$("toast"), "is-show", "toast"]]) {
    el.classList.add(cls);
    observers.forEach(fn => fn([]));
    page.runTimers();
    assert.equal(last(), reason);
    el.classList.remove(cls);
    observers.forEach(fn => fn([]));
    page.runTimers();
    assert.equal(last(), "");
  }
  // The skip-AI confirmation, a dialog of the page: held while it is open, let go once it is cancelled.
  page.fire($("open-settings-btn"), "click");
  await page.settle();
  observers.forEach(fn => fn([]));
  page.runTimers();
  assert.equal(last(), "dialog");                             // the settings card
  $("settings-card").checkVisibility = () => false;           // left out, to see the confirmation's own hold
  observers.forEach(fn => fn([]));
  page.runTimers();
  assert.equal(last(), "");
  $("setting-backend").value = "none";
  page.fire($("setting-backend"), "change");
  observers.forEach(fn => fn([]));
  page.runTimers();
  const ask = document.querySelector(".device-modal[role='dialog']");
  assert.ok(ask);
  assert.equal(last(), "dialog");
  page.fire(ask.querySelector(".device-modal-controls .btn-soft"), "click");   // cancelled
  observers.forEach(fn => fn([]));
  page.runTimers();
  assert.equal(document.querySelector(".device-modal[role='dialog']"), null);
  assert.equal(last(), "");
  assert.ok(sent.every(s => s[1] === generation));
  assert.ok(sent.every((s, i) => s[2] === i + 1));                // numbered, one after the other
  assert.ok(sent.slice(1).every((s, i) => s[0] !== sent[i][0]));   // only changes are sent
  // Not heard because a later report of this page came first (each call runs on a thread of its own): rightly so,
  // nothing more to send.
  reply = (generation, sequence) => ({ok: true, current: false, generation, sequence});
  $("toast").classList.add("is-show");
  observers.forEach(fn => fn([]));
  page.runTimers();
  const count = sent.length;
  assert.deepEqual(sent[count - 1], ["toast", generation, count]);
  reply = null;
  await page.settle();
  page.runTimers();
  assert.equal(sent.length, count);
  // The backend has heard a later page (the clock was set back since): a later load time, and the set again.
  reply = () => ({ok: true, current: false, generation: generation + 5000, sequence: 1});
  $("toast").classList.remove("is-show");
  observers.forEach(fn => fn([]));
  page.runTimers();
  reply = null;
  await page.settle();
  page.runTimers();
  assert.deepEqual(sent.slice(count), [["", generation, count + 1], ["", generation + 5001, 1]]);
  // Or more reports at this very load time than this page has sent.
  reply = (generation, sequence) => ({ok: true, current: false, generation, sequence: sequence + 100});
  $("toast").classList.add("is-show");
  observers.forEach(fn => fn([]));
  page.runTimers();
  reply = null;
  await page.settle();
  page.runTimers();
  assert.deepEqual(sent.slice(count + 2), [["toast", generation + 5001, 2], ["toast", generation + 5002, 1]]);
});
"""
        result = subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", capture_output=True,
                                encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])

    def test_settings_pages_keep_their_controls_in_order(self):
        html = (Path(__file__).resolve().parents[1] / "swall/web/v2/drawer.html").read_text("utf8")
        card = html.split('id="settings-card"')[1].split('id="leave-group-card"')[0]
        self.assertIn('id="settings-heading" tabindex="-1"', card)
        self.assertIn('aria-label:shell.settings_back', card)
        for page in ("signin", "general", "about"):
            self.assertRegex(card, f'<button [^>]*id="settings-open-{page}"[^>]*aria-controls="settings-{page}"')
        ids = ["settings-home", "setting-health-list", "settings-open-signin", "settings-open-general",
               "settings-open-about", "settings-signin", "setting-gh-status", "setting-backend", "setting-api-add",
               "setting-ai-list", "setting-handoff", "setting-auto-pause", "setting-proj-rules-box", "setting-proj-rules-btn",
               "setting-global-rules-btn", "settings-api", "setting-api-provider-tab",
               "setting-api-custom-tab", "setting-api-provider", "setting-api-protocol", "setting-api-key",
               "setting-api-fetch", "setting-api-add-model", "setting-api-models", "setting-api-advanced",
               "setting-api-name", "setting-api-url", "setting-api-test", "setting-api-cancel", "setting-api-save",
               "settings-general", "setting-language", "open-hotkey-btn", "setting-close",
               "setting-tray-btn", "setting-found-ignored", "settings-about", "setting-update-box", "setting-uninstall"]
        positions = [card.index(f'id="{name}"') for name in ids]
        self.assertEqual(positions, sorted(positions))

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_the_shortcut_in_the_page_leaves_the_toggle_to_the_backend(self):
        # macOS has no global shortcut: the page's is the shortcut there, and a docked sidebar is tucked away by it
        # as by the tray (the backend knows whether it is docked).
        script = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
run(async () => {
  const asked = [];
  const page = openPage("drawer.html", {api: {
    client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: null}),
    drawer_data: () => ({ok: true, language: "en", groups: [{group: "o/a"}], pending: [], starred: [], status: {},
                         hotkey: "Alt+Z", hotkey_ready: false}),
    client_drawer_hold: (reasons, generation, sequence) => ({ok: true, current: true, generation, sequence}),
    toggle_drawer: force => { asked.push(force); return {ok: true, drawer_open: true}; }}});
  await page.ready;
  page.fire(document.body, "keydown", {key: "z", code: "KeyZ", altKey: true, ctrlKey: false, shiftKey: false, metaKey: false});
  await page.settle();
  assert.deepEqual(asked, [null]);
});
"""
        result = subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", capture_output=True,
                                encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_without_check_visibility_closed_layers_do_not_hold_the_sidebar_out(self):
        # A WebKit before Element.checkVisibility: a closed card, sheet or menu is only made invisible by the style
        # sheet (visibility: hidden), which the page then reads itself.
        script = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const $ = id => document.getElementById(id);
const observers = [];
global.MutationObserver = class { constructor(fn) { observers.push(fn); } observe() {} };
run(async () => {
  const sent = [];
  const page = openPage("drawer.html", {api: {
    client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: null}),
    drawer_data: () => ({ok: true, language: "en", groups: [{group: "o/a"}], pending: [], starred: [], status: {},
                         hotkey: "Alt+Z", hotkey_ready: true}),
    client_drawer_hold: (reasons, generation, sequence) => {
      sent.push(reasons.join(" "));
      return {ok: true, current: true, generation, sequence};
    }}});
  let proto = Object.getPrototypeOf($("remark-card"));
  while (proto && !Object.prototype.hasOwnProperty.call(proto, "checkVisibility")) proto = Object.getPrototypeOf(proto);
  delete proto.checkVisibility;
  assert.equal(typeof $("remark-card").checkVisibility, "undefined");
  const layer = el => el.closest(".remark-card, .drawer-sheet, .context-menu, .upgrade-modal-backdrop, .upgrade-confirm-backdrop");
  window.getComputedStyle = global.getComputedStyle = el => ({getPropertyValue: () => "", display: "block",
    visibility: layer(el) && !layer(el).classList.contains("is-open") ? "hidden" : "visible"});
  await page.ready;
  page.runTimers();
  assert.deepEqual(sent, [""]);                               // loaded: every layer closed
  for (const [el, reason] of [[$("remark-card"), "dialog"], [$("pending-context-menu"), "menu"],
                              [$("add-group-sheet"), "dialog"]]) {
    el.classList.add("is-open");
    observers.forEach(fn => fn([]));
    page.runTimers();
    assert.equal(sent[sent.length - 1], reason);
    el.classList.remove("is-open");
    observers.forEach(fn => fn([]));
    page.runTimers();
    assert.equal(sent[sent.length - 1], "");
  }
  // Open, but in a part the style sheet takes out of the layout (display: none further up): no boxes, not shown.
  const card = $("remark-card");
  card.classList.add("is-open");
  card.getClientRects = () => [];
  observers.forEach(fn => fn([]));
  page.runTimers();
  assert.equal(sent[sent.length - 1], "");
  card.getClientRects = () => [{width: 300, height: 200}];
  observers.forEach(fn => fn([]));
  page.runTimers();
  assert.equal(sent[sent.length - 1], "dialog");
});
"""
        result = subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", capture_output=True,
                                encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])

    def test_v2_pages_have_local_assets_and_original_csp(self):
        pages = list((WEB / "v2").rglob("*.html"))
        self.assertTrue({"drawer.html", "chat.html"} <= {p.name for p in pages})
        for path in pages:
            with self.subTest(page=path):
                self.check_page(path)

    def check_page(self, path):
        page = Page()
        page.feed(path.read_text("utf-8"))
        page.close()
        self.assertFalse(page.inline_script)
        policies, scripts = [], []
        for tag, attrs in page.elements:
            self.assertNotIn(tag, ("style", "a", "base", "iframe", "object", "embed"))
            self.assertFalse(any(a.startswith("on") or a == "style" for a in attrs))
            if tag == "meta" and attrs.get("http-equiv", "").lower() == "content-security-policy":
                self.assertFalse(scripts, "CSP 应在脚本之前")
                policies.append(attrs["content"])
            if tag == "script":
                scripts.append(attrs.get("src"))
                self.assertTrue(attrs.get("src"), "禁止内联脚本")
            for attr in ("src", "href"):
                if attr in attrs:
                    value = attrs[attr]
                    url = urlsplit(value)
                    self.assertFalse(url.scheme or url.netloc or value.startswith(("/", "\\")))
                    asset = (path.parent / url.path).resolve()
                    self.assertTrue(asset.is_relative_to(WEB.resolve()) and asset.is_file(), value)
                    # v2 ships its local preview/data adapter with the pages.
                    # Every referenced script is subject to the same source checks.
                    self.assertNotIn("mock-api", value.lower())
        self.assertEqual(len(policies), 1)
        directives = [s.split() for s in policies[0].split(";") if s.strip()]
        self.assertEqual(len(directives), len(CSP))
        self.assertEqual({key: values for key, *values in directives}, CSP)

    def test_v2_chat_opens_at_the_latest_letter(self):
        # 列表从旧到新：打开群、换群、关上再打开都回到最底下的最新一封；打开期间刷新不动用户的位置。
        script = (WEB / "v2/chat.js").read_text("utf-8")
        self.assertIn("scrollToLatest: true,", script)
        self.assertIn("chatFeedEl.scrollTop = chatFeedEl.scrollHeight;", script)
        self.assertIn("state.chatOpenSeen === false", script)
        self.assertIn("chatFeedEl.scrollTop = savedScrollTop;", script)

    def test_v2_jump_latest_shields_feed_and_closes_recipients(self):
        # 连点“回到最新”时，第二下不能穿过箭头选中卡片；箭头点击也要关掉收件人列表。
        script = (WEB / "v2/chat.js").read_text("utf-8")
        shield = script.index('chatFeedEl.addEventListener("click", function (ev) {')
        guard = script[shield:script.index("}, true);", shield)]
        self.assertIn('jumpLatestBtnEl.classList.contains("is-shielding")', guard)
        self.assertIn("ev.stopPropagation();", guard)
        self.assertIn("ev.preventDefault();", guard)
        handler = script[script.index('jumpLatestBtnEl.addEventListener("click"'):]
        self.assertIn("if (state.toDropdownOpen) setToDropdownOpen(false);", handler[:600])

    def test_v2_handoff_button_requires_successful_analysis(self):
        script = (WEB / "v2/chat.js").read_text("utf-8")
        self.assertIn("msg.handoff_ready === undefined ? !msg.risk_level : msg.handoff_ready !== true", script)
        self.assertIn("var noticeText = m.analysis_notice", script)
        if not shutil.which("node"):
            self.skipTest("JavaScript runtime")
        # The opened pending letter: until its analysis is done the AI button is disabled and says why.
        page = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const letter = {filename: "a.md", folder: "inbox", key: "inbox/a.md", sender: "ann", title: "A", pending: true,
  queue_key: "q1", handoff_ready: false, time: "2026-01-01T00:00:00Z"};
const chat = {ok: true, group: "o/g", label: "G", me: "me", sha: "s1", members: ["me", "ann"], messages: [letter],
  warnings: []};
const page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  client_chat_target: () => ({ok: true, group: "o/g", chat_open: true, filename: "a.md"}),
  chat_data: () => JSON.parse(JSON.stringify(chat)),
  get_state: () => ({ok: true, language: "zh"}),
  client_theme: () => "light",
  client_chat_focus: () => ({ok: true})
}});
const first = () => {
  const button = document.querySelector(".msg-actions button");
  return [page.text(button), button.disabled];
};
run(async () => {
  await page.ready;
  assert.deepEqual(first(), ["分析完成后才能转给 AI", true]);
  letter.handoff_ready = true;
  chat.sha = "s2";
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(first(), ["转到 AI…", false]);
});
"""
        result = subprocess.run(["node", "-e", page], cwd=WEB / "v2", capture_output=True, encoding="utf-8",
                                errors="replace", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_v2_letter_toggle_and_scan_refresh(self):
        script = r"""
const assert = require("node:assert/strict");
const tick = () => new Promise(resolve => setImmediate(resolve));
function element() {
  return {
    className: "", children: [], classList: {add() {}, remove() {}, toggle() {}, contains() { return false; }},
    content: {firstElementChild: {cloneNode: element}}, isConnected: true,
    get childNodes() { return this.children; }, isEqualNode() { return false; },
    insertBefore(child, at) { this.children.splice(at ? this.children.indexOf(at) : this.children.length, 0, child); },
    get nextSibling() { return undefined; },
    addEventListener(name, fn) { this["on" + name] = fn; },
    setAttribute() {}, getAttribute() {}, contains() { return false; }, focus() {},
    get firstChild() { return this.children[0]; },
    appendChild(child) { this.children.push(child); },
    removeChild(child) { this.children.splice(this.children.indexOf(child), 1); },
    querySelectorAll() { return []; },
    querySelector(selector) {
      for (const child of this.children) {
        if (child.className === selector.slice(1)) return child;
        const found = child.querySelector(selector);
        if (found) return found;
      }
    },
    getBoundingClientRect() { return {top: 500 - feed.scrollTop}; }
  };
}
const feed = Object.assign(element(), {scrollTop: 0, scrollHeight: 900, clientHeight: 400});
global.document = {getElementById: id => id === "chat-feed" ? feed : element(),
  createElement: element, createTextNode: element, addEventListener() {}, querySelectorAll: () => []};
global.requestAnimationFrame = () => 1;
global.setTimeout = () => {};
let selected = false, calls = 0, focus = null, finish;
const letter = {filename: "a.md", folder: "inbox", key: "inbox/a.md", blob: "one",
  summary: "## 标题\n- 预览"};
const chat = {group: "chat", messages: [letter], sha: "first"};
global.window = {addEventListener() {}, getSelection: () => ({isCollapsed: !selected}), DotBridgeData: {
  startCard() {}, applyInitialChrome() {}, bindWindowDrag() {}, getQueryParam() {}, createRefresher: fn => fn,
  onConnectFailed() {}, placeToast() {},
  hasBackend: () => true, getState: () => null, chat: () => JSON.parse(JSON.stringify(chat)),
  chatTarget: async () => ({group: chat.group, filename: focus}),
  chatFocus: async (_, name) => { focus = name; },
  clientBody: async () => {
    if (++calls === 2) return new Promise(resolve => { finish = resolve; });
    return {body: [{type: "paragraph", text: "text " + calls}]};
  }
}};
require("./handoff_dialog.js"); require("./chat.js");
(async () => {
  const scan = () => window.DotBridgeV2.refresh();
  const click = control => feed.firstChild.onclick({target: {closest: s => s.split(", ").includes(control)}});
  const text = () => feed.querySelector(".msg-full-body")?.firstChild?.textContent;
  await scan();
  assert.equal(feed.querySelector(".msg-preview").textContent, "预览");
  click();
  await tick();
  assert.equal(text(), "text 1");
  for (const control of ["button", "a", "input", ".star-btn", ".read-chip"]) {
    click(control);
    assert.equal(text(), "text 1");
  }
  selected = true;
  click();
  selected = false;
  assert.equal(text(), "text 1");

  feed.scrollTop = 490;
  chat.sha = "second";
  letter.starred = true;
  await scan();
  assert.equal(text(), "text 1");
  assert.equal(feed.scrollTop, 490);
  letter.blob = "two";
  chat.sha = "third";
  await scan();
  assert.equal(text(), "text 1");
  Object.assign(letter, {folder: "archive", key: "archive/a.md", blob: null});
  chat.sha = "fourth";
  await scan();
  finish({ok: false});
  await tick();
  assert.equal(text(), "text 3");
  assert.equal(feed.scrollTop, 490);
  click();
  assert.equal(feed.querySelector(".msg-full-body"), undefined);
  const card = feed.firstChild;
  assert.equal(card.tabIndex, 0);
  card.onkeydown({target: card, key: "Enter", preventDefault() {}});
  assert.equal(text(), "text 3");
  chat.messages = [];
  await scan();
  chat.messages = [letter];
  await scan();
  assert.equal(feed.querySelector(".msg-full-body"), undefined);
  click();
  await tick();
  assert.equal(text(), "text 3");
  // Another group opens its letter anew: its original is closed under key points, though this one's was open, and
  // open without them (the control).
  chat.group = "other";
  letter.key_points = ["A point"];
  await scan();
  await tick();
  assert.ok(feed.querySelector(".body-toggle"));
  assert.equal(feed.querySelector(".msg-full-body"), undefined);
  chat.group = "third";
  delete letter.key_points;
  await scan();
  await tick();
  assert.match(text(), /^text \d$/);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB / "v2", check=True, timeout=10)

    def test_v2_records_a_pending_letter_as_shown_only_after_drawing_its_full_text(self):
        script = (WEB / "v2/chat.js").read_text("utf-8")
        load = script[script.index("function loadFullBody("):script.index("function buildDigestBox(")]
        # A pending letter is not drawn from the cache here: each 查看原文 reads it again, draws it, then records it
        # with the commit that read returned.
        self.assertIn("if (state.bodyCache[cacheKey] && !msg.pending) {", load)
        self.assertIn("renderFeed({ preserveAnim: true });\n"
                      "      if (!res.truncated && Array.isArray(res.body)) noteBodyShown(msg, res.commit);", load)
        # Nowhere else: other redraws can show a cached copy from an older commit, or an emptied box.
        self.assertEqual(script.count("noteBodyShown("), 2)  # The definition and the call above.
        self.assertEqual(script.count("DotBridgeData.markShown("), 1)
        shown = script[script.index("function noteBodyShown("):script.index("function loadFullBody(")]
        self.assertIn("state.expandedId !== msgKey || !state.fullBodyOpen[msgKey]", shown)
        self.assertIn("if (!group || group !== state.groupId) return;", shown)
        data = (WEB / "v2/mock.js").read_text("utf-8")
        self.assertIn('callApi("client_mark_shown", [group, filename, commit])', data)

    def test_v2_scripts_and_styles_have_no_remote_resources_or_unsafe_js(self):
        for path in WEB.rglob("*"):
            if path.suffix not in (".css", ".js", ".html"):
                continue
            with self.subTest(file=path):
                src = path.read_text("utf-8")
                self.assertNotRegex(src, r"(?i)https?://|\bfetch\s*\(")
                if path.suffix == ".js":
                    self.assertNotRegex(src, FORBIDDEN)
                    self.assertNotIn("mock-api", src)
                    self.assertNotRegex(src, r"\b(?:window\.)?pywebview(?:\.api)?\s*=(?!=)")

    def test_v2_focused_letter_taller_than_the_feed_scrolls_to_its_top(self):
        # 比消息区还高的信若居中，顶上写发件人和标题的那一行会被滚出去；这种卡片和告警卡一样顶部对齐。
        script = (WEB / "v2/chat.js").read_text("utf-8")
        # 算出来的对齐方式要真的交给 scrollIntoView。
        scroll = script[script.index("var blockPos = "):]
        self.assertRegex(scroll, r'^var blockPos = [^;]*;\s*focusedEl\.scrollIntoView\(\{ block: blockPos, ')
        self.assertIn('focusedEl.offsetHeight > chatFeedEl.clientHeight) ? "start" : "center"', script)

    def test_v2_hidden_sheet_field_is_not_shown_by_its_own_display_rule(self):
        # .sheet-field 自己写了 display:flex，盖过通用的 .is-hidden-el；“关联本机工作目录”要等检查通过才出现。
        css = (WEB / "v2/dotbridge.css").read_text("utf-8")
        page = (WEB / "v2/drawer.html").read_text("utf-8")
        self.assertIn('<div class="sheet-field is-hidden-el" id="add-join-workdir-wrap">', page)
        self.assertRegex(css, r"\n\.sheet-field \{[^}]*\bdisplay: flex;")
        self.assertRegex(css, r"\n\.sheet-field\.is-hidden-el \{\s*display: none;\s*\}")

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_v2_sent_reply_returns_the_composer_to_a_new_message(self):
        from tests.test_ui_in_place import PageTest, CHAT
        PageTest().node(CHAT + r"""
for (const m of chat.messages) m.reply_default = m.reply_all_default = ["ann"];
const page = card();
run(async () => {
  await page.ready;
  const input = $("composer-input"), D = window.DotBridgeData;
  D.composePreview = async () => ({ok: true, filename: "out.md"});
  for (const queued of [true, false]) {
    assert.ok($("reply-bar").classList.contains("is-hidden-el"));
    await open(page, queued ? "Title 1.md" : "Title 3.md");
    input.value = "reply";
    for (const ok of [false, true]) {
      D.composeSend = async () => ({ok, queued});
      for (const id of ["composer-send", "send-confirm-btn"]) {
        page.fire($(id), "click");
        await page.settle();
      }
      assert.equal(input.value, ok ? "" : "reply");
      assert.equal($("reply-bar").classList.contains("is-hidden-el"), ok);
      if (ok) assert.ok(document.activeElement === input);
    }
  }
});
""")

    def test_v2_send_without_recipients_leaves_the_recipient_list_open(self):
        # 没选收件人就点发送会打开收件人列表；这一下点击不能再冒泡到“点外面就关”的监听把它关掉。
        script = (WEB / "v2/chat.js").read_text("utf-8")
        self.assertIn('getElementById("composer-send").addEventListener("click", openComposerConfirm);', script)
        self.assertIn("!toPickerEl.contains(ev.target)", script)
        start = script.index("function openComposerConfirm(ev) {")
        branch = script[script.index("if (!state.selectedRecipients.length) {", start):]
        branch = branch[:branch.index("return;")]
        self.assertIn('if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation();', branch)
        self.assertIn("setToDropdownOpen(true);", branch)

    def test_v2_group_rename_takes_the_backend_limit_and_keeps_edits_on_blur(self):
        from swall import groupadmin

        script = (WEB / "v2/drawer.js").read_text("utf-8")
        limit = int(re.search(r"renameInput\.maxLength = (\d+);", script).group(1))

        class Validated(Exception):
            pass

        # 输入框允许的最长显示名，后端正好接受（检查通过、走到加锁那一步）；多一个字就拒绝。
        # 这里靠 set_group_label 先校验、后加锁；真实 API 的 40/41 边界另见 test_groupadmin 的
        # test_group_label_validates_persists_and_reloads_drawer。
        store = Mock(data=Path("unused"))
        with patch("swall.groupadmin.FileLock", side_effect=Validated):
            try:
                with self.assertRaises(Validated):
                    groupadmin.set_group_label(Path("unused.json"), store, "k", "x" * limit)
            except ValueError as exc:
                self.fail(f"the rename input allows {limit} characters but the backend rejects that: {exc}")
            with self.assertRaises(ValueError):
                groupadmin.set_group_label(Path("unused.json"), store, "k", "x" * (limit + 1))
        # 点到别处：改了就和 Enter 一样保存，清空了就恢复群名（本机改过名时），没改才放弃；Esc 仍是放弃。
        # 首行守卫也挡住 Esc：取消时重绘会把仍有焦点的输入框移走，浏览器随之发 blur，不能把它当成保存。
        blur = script[script.index('renameInput.addEventListener("blur", function () {'):]
        blur = blur[:blur.index("});")]
        self.assertIn("if (state.renameBusy || state.renamingGroup !== gid) return;", blur)
        self.assertRegex(blur, r"if \(typed !== labelText && \(typed \|\| g\.renamed\)\) \{\s*"
                               r"commitInlineRename\(g, renameInput\.value, renameInput, true\);\s*"
                               r"\} else \{\s*cancelInlineRename\(\);\s*\}")
        keys = script[script.index('renameInput.addEventListener("keydown", function (ev) {'):]
        keys = keys[:keys.index("});")]
        self.assertIn("commitInlineRename(g, renameInput.value, renameInput);", keys)
        self.assertRegex(keys, r'"Escape"\) \{\s*ev\.preventDefault\(\);\s*cancelInlineRename\(\);')
        # 失焦触发的保存失败：退出改名并提示原因，不把焦点拉回改名框（否则每点一次别处就再试一次）；
        # Enter 失败仍留在框里、焦点回到框里。
        commit = script[script.index("function commitInlineRename(groupObj, rawValue, inputEl, fromBlur) {"):]
        commit = commit[commit.index("setGroupLabel(groupObj.group, nextLabel).then(function (res) {"):]
        self.assertIn("if (res && res.ok === false && fromBlur) {", commit)
        blur_failed = commit[commit.index("if (res && res.ok === false && fromBlur) {"):]
        blur_failed = blur_failed[:blur_failed.index("return;")]
        self.assertIn("if (state.renamingGroup === groupObj.group) {", blur_failed)
        self.assertIn("state.renamingGroup = null;", blur_failed)
        self.assertRegex(blur_failed, r"showToast\([^;]*res\.error")
        self.assertNotIn("focus()", blur_failed)
        self.assertLess(commit.index("&& fromBlur) {"), commit.index("inputEl.focus();"))
