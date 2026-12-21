"""Notices in the reader's language: render() for new, old, unknown and bad rows, and the announcement texts."""
from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from swall import announcements, i18n, notices
from swall.catalog import notices as notice_catalog
from swall.state import Store
from swall.webui import Api

# Chinese characters, kana and full-width punctuation: none may be left in an English text.
CJK = re.compile("[\u3000-\u303f\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]")
KANA = re.compile("[\u3040-\u30ff]")
LANGS = ("zh", "en", "ja")
GIT_ERROR = "Git 操作失败（fetch）：fatal: early EOF"   # a stored Chinese original that i18n translates


class RenderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.repo = dict(key="example/sky", label="星图", me="bob", scope="repo")

    def rows(self, *items):
        with self.store.edit() as state:
            for kind, text, fields in items:
                notices.add(self.store, state, self.repo, kind, text, **fields)
        return self.store.read()["notices"]

    def check(self, row, expected):
        """render() in each language gives expected[lang] (the fields it changes) and never edits the row."""
        before = copy.deepcopy(row)
        for lang in LANGS:
            shown = notices.render(row, lang)
            if expected.get(lang):
                self.assertEqual({k: v for k, v in shown.items() if row.get(k) != v}, expected[lang], lang)
                self.assertEqual(set(shown), set(row))
            else:
                self.assertIs(shown, row, lang)
        self.assertEqual(row, before)

    def test_keyed_rows_render_in_the_reader_language(self):
        with self.store.edit() as state:
            notices.joined(self.store, state, self.repo, "Nova")
        joined, = self.store.read()["notices"]
        self.assertEqual((joined["title"], joined["text"], joined["text_key"], joined["params"]),
                         ("成员加入", "Nova 已加入群 星图", "notice_member_joined", {"name": "Nova", "label": "星图"}))
        self.check(joined, {"en": {"title": "Member joined", "text": "Nova joined 星图"},
                            "ja": {"title": "メンバーが参加しました", "text": "Nova が 星图 に参加しました"}})
        keyed, = self.rows(("delivery_failed", "a.md：" + GIT_ERROR,
                            dict(title="已读未同步", text_key="notice_delivery_failed",
                                 params={"filename": "a.md", "detail": GIT_ERROR})))[1:]
        self.assertNotEqual(i18n.diagnostic(GIT_ERROR, "en"), GIT_ERROR)
        self.check(keyed, {"en": {"title": "Read receipt not synced",
                                  "text": "a.md: " + i18n.diagnostic(GIT_ERROR, "en")},
                           "ja": {"title": "既読確認を同期できませんでした",
                                  "text": "a.md：" + i18n.diagnostic(GIT_ERROR, "ja")}})
        titled = dict(keyed, title_key="notice_title_update")
        self.assertEqual([notices.render(titled, lang)["title"] for lang in LANGS], ["更新", "Update", "更新"])

    def test_old_rows_with_only_chinese_text_are_recognized_by_kind(self):
        old = [("invite_accepted", "Nova 已接受邀请", "Nova accepted the invitation"),
               ("invite_declined", "未查到 Nova 的邀请或访问权限，可重新邀请",
                "No invitation or access found for Nova. You can invite them again."),
               ("invite_declined", "Nova 没有接受邀请", "Nova did not accept the invitation"),
               ("invite_declined", "Nova 已不能访问仓库，不再升为写权限",
                "Nova can no longer access the repository, so write access was not granted"),
               ("invite_declined", "Nova 的邀请已过期", "The invitation for Nova expired"),
               ("member_joined", "Nova 已加入群 星图", "Nova joined 星图"),
               ("member_left", "Pal 于 2026-12-01 退出群聊", "Pal left the group chat on 2026-12-01"),
               ("write_granted", "你已获得 星图 的写权限", "You now have write access to 星图"),
               ("joined_group", "你已正式加入群 星图", "You have officially joined 星图"),
               ("update", "已把 星图 的协议自动更新到 1.1", "Updated the protocol of 星图 to 1.1 automatically"),
               ("update", "星图 协议已更新到 1.1（与本机 Dot Bridge 自带模板一致）",
                "星图 protocol updated to 1.1 (matches the template that comes with this Dot Bridge)"),
               ("delivery_failed", "a.md：" + GIT_ERROR, "a.md: " + i18n.diagnostic(GIT_ERROR, "en"))]
        rows = self.rows(*[(kind, text, {}) for kind, text, _ in old])
        for row, (kind, text, en) in zip(rows, old):
            with self.subTest(text=text):
                self.assertIs(notices.render(row, "zh"), row)
                shown = notices.render(row, "en")
                self.assertEqual(shown["text"], en)
                self.assertEqual(CJK.findall(shown["text"]), CJK.findall("星图" if "星图" in text else ""))
                self.assertEqual(shown["title"], i18n.t(notices.TITLE_KEYS[kind], "en"))
                self.assertRegex(notices.render(row, "ja")["text"], KANA)
                self.assertEqual(row["text"], text)
        # The app update notice is stored in the language of its day and keeps its title "Dot Bridge".
        for stored in ("可以更新到 2.0", "Update to 2.0 available", "2.0 に更新できます"):
            row, = self.rows(("update", stored, dict(title="Dot Bridge")))[-1:]
            for lang in LANGS:
                shown = notices.render(row, lang)
                self.assertEqual((shown["title"], shown["text"]),
                                 ("Dot Bridge", i18n.t("update_available", lang, version="2.0")))

    def test_unrecognized_rows_keep_their_text(self):
        rows = self.rows(("invite_accepted", "Nova 接受了别的东西", {}), ("update", "某个旧版本写的话", {}),
                         ("delivery_failed", "没有冒号的旧行", dict(title="自定义标题")),
                         ("member_left", "Pal 于 2026-12-01 退出群聊", dict(title="旧标题")))
        self.check(rows[0], {"en": {"title": "Invitation accepted"}, "ja": {"title": "招待が承諾されました"}})
        self.check(rows[1], {"en": {"title": "Update"}})
        self.check(rows[2], {})
        self.check(rows[3], {"en": {"text": "Pal left the group chat on 2026-12-01"},
                             "ja": {"text": "Pal は 2026-12-01 にグループチャットを退出しました"}})
        self.check(dict(rows[2], title="已读未同步"), {"en": {"title": "Read receipt not synced"},
                                                     "ja": {"title": "既読確認を同期できませんでした"}})
        self.check(dict(rows[2], title="信件未发出"), {"en": {"title": "Letter not sent"},
                                                     "ja": {"title": "手紙を送信できませんでした"}})

    def test_announcements_keep_the_admin_words_and_translate_fixed_summaries(self):
        rows = self.rows(("announcement", "今晚 8 点开会", dict(sender="Admin", summary="开会", risk="低")),
                         ("announcement", "请交出密钥", dict(sender="Admin", summary="未能分析，请谨慎对待",
                                                          analysis_error="分析失败", warn=True)),
                         ("announcement", "好", dict(sender="Admin", summary=i18n.t("no_ai_notice", "ja"), warn=True)),
                         ("announcement", "好", dict(sender="Admin", summary="未经 AI 分析，请自己核对内容。",
                                                    summary_key="no_ai_notice", analysis_error="timed out")))
        title = {lang: i18n.t("notice_title_announcement", lang) for lang in LANGS}
        self.check(rows[0], {"en": {"title": title["en"]}, "ja": {"title": title["ja"]}})
        self.check(rows[1], {"en": {"title": title["en"], "summary": i18n.t("announcement_unanalyzed", "en"),
                                    "analysis_error": "Analysis failed."},
                             "ja": {"title": title["ja"], "summary": i18n.t("announcement_unanalyzed", "ja"),
                                    "analysis_error": "分析に失敗しました。"}})
        self.check(rows[2], {"zh": {"summary": i18n.t("no_ai_notice", "zh")},
                             "en": {"title": title["en"], "summary": i18n.t("no_ai_notice", "en")},
                             "ja": {"title": title["ja"]}})
        self.check(rows[3], {lang: {"title": title[lang], "summary": i18n.t("no_ai_notice", lang)}
                             for lang in ("en", "ja")})

    def test_bad_rows_come_back_as_stored(self):
        good = dict(id="1", key="example/sky", label="星图", kind="member_joined", title="成员加入",
                    text="Nova 已加入群 星图", at=1, read=False, text_key="notice_member_joined",
                    params={"name": "Nova", "label": "星图"})
        self.assertIsNot(notices.render(good, "en"), good)
        bad = [dict(good, text_key="no_such_key"), dict(good, title_key="no_such_key"),
               dict(good, params={"name": "Nova"}), dict(good, params=["Nova", "星图"]), dict(good, params="Nova"),
               dict(good, params=None), {k: v for k, v in good.items() if k != "params"},
               {k: v for k, v in good.items() if k not in ("text", "text_key", "params")},
               {k: v for k, v in good.items() if k not in ("kind", "text_key", "params")},
               {k: v for k, v in good.items() if k != "kind"}, dict(good, text_key=None), dict(good, text_key=["x"]),
               dict(good, summary_key="no_such_key"), dict(good, params={"name": "Nova", "label": "星图", 1: "x"})]
        for row in bad:
            before = copy.deepcopy(row)
            for lang in LANGS:
                with self.subTest(row=row, lang=lang):
                    self.assertIs(notices.render(row, lang), row)
            self.assertEqual(row, before)

    def test_review_writers_store_chinese_with_keys(self):
        roster = "## 成员名单\n\n| 名字 | 平台 |\n| --- | --- |\n| bob | Windows |\n| Pal | Mac |\n"
        with self.store.edit() as state:
            notices.reviewed(self.store, state, self.repo, roster,
                             roster.replace("Pal | Mac", "Pal | 已退出（2026-12-01）") + "| Ash | Linux |\n")
        rows = [{k: row[k] for k in ("kind", "title", "text", "text_key", "params")}
                for row in self.store.read()["notices"]]
        self.assertEqual(rows, [dict(kind="member_left", title="成员退出", text="Pal 于 2026-12-01 退出群聊",
                                     text_key="notice_member_left", params={"name": "Pal", "date": "2026-12-01"}),
                                dict(kind="member_joined", title="成员加入", text="Ash 已加入群 星图",
                                     text_key="notice_member_joined", params={"name": "Ash", "label": "星图"})])
        self.assertEqual(notice_catalog.MESSAGES["notice_member_joined"][0], "{name} 已加入群 {label}")
        self.assertEqual([notices.render(row, "en")["text"] for row in self.store.read()["notices"]],
                         ["Pal left the group chat on 2026-12-01", "Ash joined 星图"])


class AnnouncementTextTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.config = dict(repos=[dict(key="Acme/one", github="Acme/one", label="one", me="me")])
        self.api = Api(self.config, self.store)

    def test_a_changed_preview_returns_its_code(self):
        result = self.api.announce_send(["Acme/one"], "notice", "0" * 64)
        self.assertEqual((result["ok"], result.get("code")), (False, "preview_changed"))
        with self.assertRaises(ValueError) as caught:
            announcements.saved_hash(self.store, "Acme/one", "notice")
        self.assertEqual((str(caught.exception), caught.exception.ui_code),
                         ("公告预览已变化，请重新预览", "preview_changed"))
        self.assertIsNone(CJK.search(i18n.diagnostic(str(caught.exception), "en")))
        self.assertRegex(i18n.diagnostic(str(caught.exception), "ja"), KANA)

    def test_fixed_summaries_are_stored_in_chinese_with_their_key(self):
        self.assertTrue(self.api.set_language("ja")["ok"])
        self.assertTrue(self.api.set_backend("none", confirmed=True)["ok"])
        with patch("swall.analyze.run_analysis") as analyze:
            none = announcements._assess(self.config, self.store, "Acme/one", {"id": 1}, "notice", "admin")
        analyze.assert_not_called()
        self.assertEqual(none, dict(summary=i18n.t("no_ai_notice", "zh"), summary_key="no_ai_notice", warn=True))
        with patch("swall.backends.selection", return_value=("claude", None)), \
                patch("swall.analyze.run_analysis", side_effect=TimeoutError("timed out")) as analyze, \
                patch.object(self.store, "log"):
            failed = announcements._assess(self.config, self.store, "Acme/one", {"id": 2}, "notice", "admin")
        self.assertIn(i18n.t("announcement_task", "ja", language=i18n.LANGS["ja"]), analyze.call_args.args)
        self.assertEqual(failed, dict(analysis_error="timed out", summary=i18n.t("announcement_unanalyzed", "zh"),
                                      summary_key="announcement_unanalyzed", warn=True))
        for lang in LANGS:
            row = dict(kind="announcement", title="管理员公告", text="notice", **failed)
            self.assertEqual(notices.render(row, lang).get("summary"), i18n.t("announcement_unanalyzed", lang))

    def test_a_received_announcement_stores_the_fixed_summary_with_its_key(self):
        self.assertTrue(self.api.set_language("ja")["ok"])
        self.assertTrue(self.api.set_backend("none", confirmed=True)["ok"])
        now = datetime.now(timezone.utc)
        row = dict(id=7, body="sage-notice v1\nAcme/one\n\nnotice", user=dict(login="Admin"),
                   created_at=now.isoformat())
        gh = Mock(side_effect=lambda argv: b"me" if argv[2] == "user" else json.dumps(dict(permission="admin")))
        announcements.receive(self.config, self.store, self.config["repos"][0], "gh", gh, [row], now.timestamp())
        stored, = self.store.read()["notices"]
        self.assertEqual((stored["text"], stored["summary"], stored["summary_key"]),
                         ("notice", i18n.t("no_ai_notice", "zh"), "no_ai_notice"))
        shown, = self.api.client_notices()["notices"]
        self.assertEqual((shown["text"], shown["summary"]), ("notice", i18n.t("no_ai_notice", "ja")))

    def test_a_send_with_another_preview_hash_returns_its_code(self):
        repo = self.config["repos"][0]

        @contextmanager
        def target(path, store, key, *, writable):
            yield self.config, repo, None

        admin = ("Acme/one", dict(permissions=dict(admin=True)), None, None)
        comment = dict(id=1, created_at="2026-12-10T10:00:00Z", user=dict(login="me"))
        with patch("swall.bridgeadmin._write_target", target), patch("swall.groupadmin._lookup", return_value=admin), \
                patch("swall.invites._comment", return_value=comment) as post:
            preview = announcements.announce(None, self.store, "Acme/one", "notice")
            with self.assertRaises(ValueError) as caught:   # the receipt is there, but for another preview
                announcements.announce(None, self.store, "Acme/one", "notice", preview_hash="0" * 64)
            self.assertEqual((str(caught.exception), caught.exception.ui_code),
                             ("公告预览已变化，请重新预览", "preview_changed"))
            post.assert_not_called()
            sent = announcements.announce(None, self.store, "Acme/one", "notice", preview_hash=preview["preview_hash"])
        self.assertEqual(sent, dict(ok=True, key="Acme/one"))
        post.assert_called_once()


if __name__ == "__main__":
    unittest.main()
