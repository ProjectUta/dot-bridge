"""Group administration in three languages: what the window shows, the error codes it compares, and notices.

zh output stays exactly as before; the command line passes no language and keeps it too. en has no Chinese or
Japanese left except wire values (join status, readonly_reason), and ja is Japanese. A failed call shows the
catalog's own sentence, not a generic hint put in place of untranslated text. A preview hash binds the Chinese
wording, so switching the language between preview and confirm keeps the preview valid.

The fixture classes come from the group administration tests; load_tests runs only the tests written here.
"""
import copy
from datetime import datetime
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from swall import (bridgemerge, bridgetemplate as template, bridgeupgrade as upgrade, farewell, groupadmin, i18n,
                   invites, scan, webui)
from swall.state import Store, read_json, write_json
from tests import test_bridgeadmin, test_bridgeupgrade, test_i18n_static_py as static_py, test_invites
from tests.test_groupadmin import KEY, GroupAdminFixture

CJK = re.compile("[　-〿぀-ヿ㐀-鿿＀-￯]")
KANA = re.compile("[぀-ヿ]")
LANGS = ("zh", "en", "ja")
NOTE = "AI 可通过 main.py send 展示完整预览，经用户同意后再确认发信。"   # a published protocol note
GROUP_MODULES = ("swall/bridgeadmin.py", "swall/bridgemerge.py", "swall/bridgeupgrade.py", "swall/farewell.py",
                 "swall/groupadmin.py", "swall/groups.py", "swall/invites.py")


def set_language(store, lang):
    path = store.data / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, dict(read_json(path, {}), language=lang))


class TextChecks:
    def assert_language(self, text, lang, zh):
        """zh: the text exactly as before. en: no Chinese or Japanese. ja: Japanese, not the Chinese."""
        if lang == "zh":
            self.assertEqual(text, zh)
        elif lang == "en":
            self.assertTrue(text)
            self.assertIsNone(CJK.search(text), text)
        else:
            self.assertNotEqual(text, zh)
            self.assertRegex(text, KANA)

    def assert_catalog_error(self, result, lang, zh):
        """A failed call shows the catalog's own sentence, not a generic hint put in place of untranslated text."""
        self.assertIs(result["ok"], False, result)
        self.assertEqual(result["error"], i18n.diagnostic(zh, lang))
        self.assert_language(result["error"], lang, zh)

    def assert_keyed(self, rows, keys):
        """Notices keep the Chinese text for older readers and carry a key and params for render()."""
        self.assertEqual({row["text_key"] for row in rows}, keys)
        for row in rows:
            self.assertEqual(i18n.t(row["text_key"], "zh", **row["params"]), row["text"])
            for lang in ("en", "ja"):
                self.assert_language(i18n.t(row["text_key"], lang, **row["params"]), lang, row["text"])

    @staticmethod
    def window(api, name, *args, **kwargs):
        """Call a method the way the window does (webui._expose): the read wrapper, then _client_result."""
        return webui._client_result(api, name, webui._read(getattr(type(api), name)), *args, **kwargs)


class CatalogTextTests(TextChecks, unittest.TestCase):
    def test_identity_mismatch_names_its_source_in_every_language(self):
        with TemporaryDirectory() as tmp:
            repo = dict(me="alice", path=tmp)
            with self.assertRaises(ValueError) as from_environment:
                farewell.check_identity(repo, {"BRIDGE_ME": "eve"})
            settings = Path(tmp, ".claude", "settings.local.json")
            settings.parent.mkdir()
            write_json(settings, {"env": {"BRIDGE_ME": "eve"}})
            with self.assertRaises(ValueError) as from_file:
                farewell.check_identity(repo, {})
        for error, source in ((from_environment.exception, "环境变量 BRIDGE_ME"),
                              (from_file.exception, "settings.local.json 的 BRIDGE_ME")):
            zh = str(error)
            self.assertIn(source, zh)
            for lang in LANGS:
                text = i18n.diagnostic(zh, lang)
                self.assert_language(text, lang, zh)
                self.assertIn("alice", text)
                self.assertIn("eve", text)

    def test_merge_report_copy_follows_the_language_and_the_report_does_not(self):
        def files(text):
            return {"PROTOCOL.md": text, "TEMPLATE.md": b"example", "VERSION": b"1\n"}

        report, parts = bridgemerge.plan(files(b"A\nB\nC"), files(b"team\nB\nC"), files(b"new\nadded\nC"), "three-way")
        self.assertEqual(report["summary"], "保留 0 处本群改动，加入 1 处新内容，有 1 处需要你选。")
        conflict, = report["groups"]["conflict"]
        self.assertEqual(conflict["group_diff"].splitlines()[:2], ["--- 原文", "+++ 本群"])
        self.assertEqual(conflict["template_diff"].splitlines()[:2], ["--- 原文", "+++ 新模板"])
        frozen = copy.deepcopy(report)
        self.assertEqual(bridgemerge.localized(report, "zh"), report)
        for lang in ("en", "ja"):
            shown = bridgemerge.localized(report, lang)
            self.assert_language(shown["summary"], lang, report["summary"])
            for kind, items in shown["groups"].items():
                for item, stored in zip(items, report["groups"][kind], strict=True):
                    for field in ("group_diff", "template_diff"):
                        lines, before = item[field].splitlines(), stored[field].splitlines()
                        self.assertEqual(lines[2:], before[2:])   # the same hunks under translated headings
                        if before:
                            self.assert_language("\n".join(lines[:2]), lang, "\n".join(before[:2]))
        self.assertEqual(report, frozen)
        result = bridgemerge.render(report, parts, {"conflict-1": "group"}, require_all=True)
        self.assertTrue(bridgemerge.match_received(report, parts, result))
        self.assertEqual(report["summary"], "保留 0 处本群改动，加入 1 处新内容，发布者已选择 1 处冲突。")
        self.assert_language(bridgemerge.localized(report, "en")["summary"], "en", report["summary"])
        bridgemerge.prepare_analysis(report)
        self.assertEqual({item["label"] for item in report["groups"]["conflict"]}, {"模型意见"})
        bridgemerge.prepare_analysis(report, "en")
        self.assertEqual({item["label"] for item in report["groups"]["conflict"]}, {"Model opinion"})

    def test_protocol_update_notice_keeps_the_chinese_text_and_adds_a_key(self):
        with TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "data")
            store.data.mkdir()
            repo = dict(key=KEY, github=KEY, label="Star", scope="bridge")
            with store.edit() as state:
                state.setdefault("repos", {})[KEY] = {}
            upgrade._published(store, repo, "a" * 40, "b" * 40, "1.2", True)
            row, = store.read()["notices"]
        self.assertEqual((row["kind"], row["title"], row["text"]), ("update", "更新", "已把 Star 的协议自动更新到 1.2"))
        self.assertEqual(row["params"], dict(group="Star", version="1.2"))
        self.assert_keyed([row], {"grp_notice_protocol_updated"})

    def test_every_published_protocol_note_is_translated(self):
        """The upgrade preview shows a release's notes through DIAGNOSTICS; a release without them shows Chinese."""
        published = json.loads(Path(template.__file__).with_name("bridge_templates.json").read_text("utf-8"))
        self.assertTrue(published)
        for row in published:
            for lang in LANGS:
                self.assert_language(i18n.diagnostic(row["notes"], lang), lang, row["notes"])

    def test_group_modules_have_no_untranslatable_text(self):
        """The static check for these modules alone, with their lines in the failure."""
        found = {path: static_py.scan(static_py.ROOT, path) for path in GROUP_MODULES}
        self.assertEqual({path: hits for path, hits in found.items() if hits}, {})


class GroupTextTests(TextChecks, GroupAdminFixture):
    def api(self):
        return webui.Api(read_json(self.config), self.store, config_path=self.config)

    def test_no_bridge_returns_its_code_and_the_window_language(self):
        self.publish(".bridge/PROTOCOL.md", None)
        for lang in LANGS:
            set_language(self.store, lang)
            api = self.api()
            for name, args in (("client_add_group_check", (KEY,)), ("client_add_group", (KEY, None, True))):
                for result in (getattr(api, name)(*args), self.window(api, name, *args)):
                    with self.subTest(lang=lang, name=name):
                        error = result.pop("error")
                        self.assertEqual(result.pop("workdir_candidates", None),
                                         [] if name == "client_add_group_check" else None)
                        self.assertIs(result.pop("one_click", None),
                                      False if name == "client_add_group_check" else None)
                        self.assertEqual(result, dict(ok=False, status="no_bridge", key=KEY, github=KEY, branch="main",
                                                      path=str(groupadmin.clone_path(self.store, KEY)), reuse=False,
                                                      can_create=True, code="no_bridge", exposure="unknown"))
                        self.assert_language(error, lang, "该仓库还没有桥")

    def test_create_bridge_code_reaches_the_window_in_every_language(self):
        (self.writer.repo / ".bridge/PROTOCOL.md").unlink()
        (self.writer.repo / ".bridge/PROTOCOL.md").mkdir()
        self.publish(".bridge/PROTOCOL.md/notes.txt", b"not a protocol file")
        for lang in LANGS:
            set_language(self.store, lang)
            api = self.api()
            for result in (api.client_add_group_check(KEY), api.client_add_group(KEY, confirm=True),
                           self.window(api, "client_add_group", KEY, confirm=True)):
                with self.subTest(lang=lang):
                    self.assertEqual((result["ok"], result["code"]), (False, "create_bridge"))
                    self.assertEqual(set(result), {"ok", "error", "code"})
                    self.assert_language(result["error"], lang, "该仓库还没有桥，请使用 create-bridge 建桥")

    def test_readonly_join_keeps_wire_values_and_translates_nothing_else(self):
        self.push = False
        set_language(self.store, "en")
        result = self.window(self.api(), "client_add_group_check", KEY)
        self.assertEqual((result["status"], result["reason"]), ("只读加入", "没有推送权限"))
        self.assertTrue(result["can_request"])
        for field, value in result.items():
            if isinstance(value, str) and field not in ("status", "reason"):
                self.assertIsNone(CJK.search(value), (field, value))

    def test_leave_preview_reads_in_the_window_language_and_keeps_its_hash(self):
        self.push = False
        self.add()
        cli = groupadmin.leave_group(self.config, self.store, KEY)
        self.assertEqual(cli["description"], "只读群无法通知其他成员，只会从本机移除")
        for lang in LANGS:
            set_language(self.store, lang)
            preview = self.window(self.api(), "client_leave_group_preview", KEY)
            self.assertEqual(preview["preview_hash"], cli["preview_hash"])
            self.assert_language(preview["description"], lang, cli["description"])
        set_language(self.store, "ja")
        self.assertTrue(self.api().client_leave_group_confirm(KEY, cli["preview_hash"])["ok"])

    def test_label_and_lookup_errors_read_in_the_window_language(self):
        self.add()
        for lang in LANGS:
            set_language(self.store, lang)
            api = self.api()
            for (group, label), zh in (((KEY, "字" * 41), "群组显示名须为 1 至 40 个可打印字符"),
                                       (("other/group", "x"), "群组未添加")):
                result = api.set_group_label(group, label)
                self.assertFalse(result["ok"])
                self.assert_language(result["error"], lang, zh)

    def test_leave_confirm_and_write_request_errors_read_in_the_window_language(self):
        self.push = False
        self.add()
        for lang in LANGS:
            set_language(self.store, lang)
            api = self.api()
            self.assert_catalog_error(self.window(api, "client_leave_group_confirm", KEY, "0" * 64, True),
                                      lang, "退出预览已变化，请重新预览")
            self.login = "Eve"
            self.assert_catalog_error(self.window(api, "client_write_request", KEY), lang, "GitHub 账号已变化，请重新检查")
            self.login, self.push = "Bob", True
            self.assert_catalog_error(self.window(api, "client_write_request", KEY), lang, "权限已变化，请重新检查")
            self.push = False

    def test_write_access_and_enrollment_notices_carry_keys(self):
        self.push = False
        self.login = "Nova"
        self.add(me="Nova")
        cfg = read_json(self.config)
        repo, = cfg["repos"]
        api = self.api()
        preview = api.client_write_request(KEY)["preview"]
        self.assertTrue(api.client_write_request(KEY, preview, True)["sent"])
        with self.store.edit() as state:   # the first review of .bridge/ is done; only then is the roster joined
            state["repos"].setdefault(KEY, {}).update(approved_sha=self.tip, last_sha=self.tip, pending_warnings=[])
        self.push = True
        now = self.store.read()["join_requests"][KEY]["requested_at"] + invites.INTERVAL
        invites.follow_up(self.config, cfg, repo, self.store, None, now=now)
        rows = self.store.read()["notices"]
        self.assertEqual([(row["kind"], row["text"]) for row in rows],
                         [("write_granted", "你已获得 chat 的写权限"), ("joined_group", "你已正式加入群 chat")])
        self.assert_keyed(rows, {"grp_notice_write_granted", "grp_notice_joined_group"})


class InviteTextTests(TextChecks, test_bridgeadmin.BridgeAdminTests):
    def api(self):
        return webui.Api(read_json(self.config), self.store, config_path=self.config)

    def test_invite_note_follows_the_language_and_the_hash_does_not(self):
        self.created()
        notes = {"User": "个人仓库在 GitHub 上只能给写权限，对方接受后直接能写。接受后自动 @ Bob 并附安装链接。",
                 "Organization": "给 Bob 发只读仓库邀请；接受后自动 @ 他并附安装链接；装好 Dot Bridge 加入后自动升为写权限。"}
        for owner, zh in notes.items():
            self.owner_type = owner
            cli = self.invite("Bob")
            self.assertEqual(cli["github_invite_note"], zh)
            for lang in LANGS:
                set_language(self.store, lang)
                preview = self.window(self.api(), "client_invite_preview", KEY, "Bob")
                with self.subTest(owner=owner, lang=lang):
                    self.assertEqual(preview["preview_hash"], cli["preview_hash"])
                    self.assertEqual(preview["github_invite_comment"], cli["github_invite_comment"])   # posted as is
                    self.assert_language(preview["github_invite_note"], lang, zh)
        from_japanese = preview["preview_hash"]   # the last preview above was shown in ja
        set_language(self.store, "zh")
        self.assertTrue(self.api().client_invite_confirm(KEY, "Bob", from_japanese)["ok"])
        for lang in LANGS:
            set_language(self.store, lang)
            result = self.window(self.api(), "client_invite_preview", KEY, "Bob")
            self.assertFalse(result["ok"])
            self.assert_language(result["error"], lang, "本机已有该成员的待办邀请")

    def test_invite_confirm_reports_in_the_window_language(self):
        self.created()
        sent = dict(ok=True, key=KEY, status="已邀请", github_invite="sent", sha=None)   # status is an API value
        for lang in LANGS:
            set_language(self.store, lang)
            api = self.api()
            preview = self.window(api, "client_invite_preview", KEY, "Bob")
            self.assert_catalog_error(self.window(api, "client_invite_confirm", KEY, "Bob", "0" * 64, True),
                                      lang, "预览哈希不符，请重新预览")
            result = self.window(api, "client_invite_confirm", KEY, "Bob", preview["preview_hash"], True)
            message = result.pop("message")
            self.assertEqual(result, sent)
            self.assert_language(message, lang, "已邀请：Bob")   # zh: the toast the window showed before
            self.assertIn("Bob", message)
            with self.store.edit() as state:   # so that the next language can invite the same person
                del state["pending_invites"][KEY]["bob"]
        self.assertEqual(self.invite("Bob", preview_hash=self.invite("Bob")["preview_hash"]), sent)   # command line

    def test_create_bridge_exits_in_every_language(self):
        cli = self.create(platform="Linux")
        for lang in LANGS:
            set_language(self.store, lang)
            api = self.api()
            self.assertEqual(self.window(api, "client_create_bridge_preview", KEY, "Linux"), cli)   # nothing to translate
            self.assert_catalog_error(self.window(api, "client_create_bridge_confirm", KEY, "0" * 64, True),
                                      lang, "预览哈希不符，请重新预览")
        self.push = False
        for lang in LANGS:
            set_language(self.store, lang)
            self.assert_catalog_error(self.window(self.api(), "client_create_bridge_preview", KEY, "Linux"),
                                      lang, "没有推送权限")
        self.push = True
        result = self.window(self.api(), "client_create_bridge_confirm", KEY, cli["preview_hash"], True)
        self.assertEqual((result["ok"], result["status"]), (True, "已建桥"))   # an API value; the window has its own text
        for lang in LANGS:
            set_language(self.store, lang)
            self.assert_catalog_error(self.window(self.api(), "client_create_bridge_preview", KEY, "Linux"),
                                      lang, "群组已添加")

    def test_leave_description_and_identity_error_in_every_language(self):
        self.created()
        zh = f"将 alice 的名单平台改为已退出（{datetime.now().date()}），随后清理本机群组"
        for lang in LANGS:
            set_language(self.store, lang)
            with patch.dict("os.environ", BRIDGE_ME="alice"):
                preview = self.window(self.api(), "client_leave_group_preview", KEY)
            self.assertFalse(preview["local_only"])
            self.assert_language(preview["description"], lang, zh)
            with patch.dict("os.environ", BRIDGE_ME="eve"):
                result = self.window(self.api(), "client_leave_group_preview", KEY)
            self.assertFalse(result["ok"])
            self.assert_language(result["error"], lang, "身份不一致：config.json 的 me 是 alice，环境变量 BRIDGE_ME 是 eve。"
                                                         "请先核对是谁在卸载，改正后再重试；什么都没有改动")


class UpgradeTextTests(TextChecks, test_bridgeupgrade.UpgradeTests):
    def status_in(self, lang):
        set_language(self.store, lang)
        result = self.window(self.api, "client_upgrade_bridge_status", KEY)
        self.assertTrue(result["ok"], result)
        return result

    def test_status_gives_a_reason_code_and_a_reason_in_the_window_language(self):
        for lang in LANGS:
            set_language(self.store, lang)
            result = self.window(self.api, "client_upgrade_bridge_preview", KEY)
            self.assertFalse(result["ok"])
            self.assert_language(result["error"], lang, "该群没有可用的协议升级")
        self.release(2)
        self.assertEqual(self.status_in("en")["reason_code"], "")
        self.assertEqual(self.status_in("en")["reason"], "")
        self.push = False
        self.assertEqual(upgrade.status(self.config, self.store, KEY)["reason"], "需要有写权限的成员升级")
        for lang in LANGS:
            result = self.status_in(lang)
            self.assertEqual(result["reason_code"], "no_push")
            self.assert_language(result["reason"], lang, "需要有写权限的成员升级")
        self.push = True
        sha = self.publish(".bridge/VERSION", b"3\n")
        self.run_scan()
        scan.ack(self.store, KEY, sha)
        for lang in LANGS:
            result = self.status_in(lang)
            self.assertEqual(result["reason_code"], "unsupported")
            self.assert_language(result["reason"], lang, "该群协议版本不受支持，请更新 Dot Bridge")

    def test_preview_follows_the_language_and_the_hash_does_not(self):
        self.merged_fixture(conflicts=False)
        template.PUBLISHED[-1]["notes"] = NOTE
        cli = upgrade.upgrade(self.config, self.store, KEY)
        self.assertEqual(cli["notes"], NOTE)
        previews = {}
        for lang in LANGS:
            set_language(self.store, lang)
            preview = previews[lang] = self.window(self.api, "client_upgrade_bridge_preview", KEY)
            self.assertTrue(preview["ok"], preview)
            self.assertEqual(preview["preview_hash"], cli["preview_hash"])
            if lang == "zh":
                self.assertEqual(preview, cli)
                continue
            self.assert_language(preview["notes"], lang, NOTE)
            self.assert_language(preview["merge"]["summary"], lang, cli["merge"]["summary"])
            self.assertEqual(preview["merge"]["counts"], cli["merge"]["counts"])
            for kind, items in preview["merge"]["groups"].items():
                for item, stored in zip(items, cli["merge"]["groups"][kind], strict=True):
                    for field in ("group_diff", "template_diff"):
                        lines, before = item[field].splitlines(), stored[field].splitlines()
                        self.assertEqual(lines[2:], before[2:])
                        if before:
                            self.assert_language("\n".join(lines[:2]), lang, "\n".join(before[:2]))
        set_language(self.store, "ja")
        result = self.api.client_upgrade_bridge_confirm(KEY, previews["en"]["preview_hash"], True)
        self.assertTrue(result["ok"], result)

    def test_overwrite_warning_in_every_language(self):
        self.release(2)
        template.PUBLISHED[:] = template.PUBLISHED[-1:]
        for lang in LANGS:
            set_language(self.store, lang)
            preview = self.api.client_upgrade_bridge_preview(KEY)
            self.assertEqual(preview["merge"]["mode"], "overwrite")
            self.assert_language(preview["overwrite_warning"], lang,
                                 "未找到原模板，将整份覆盖本群对 PROTOCOL.md 或 TEMPLATE.md 的改动")

    def test_confirm_errors_read_in_the_window_language(self):
        self.merged_fixture(conflicts=True)
        for lang in LANGS:
            set_language(self.store, lang)
            preview = self.window(self.api, "client_upgrade_bridge_preview", KEY)
            self.assertFalse(preview["can_confirm"])
            for digest, zh in ((preview["preview_hash"], "请逐处选择保留本群的或用新模板的，再确认升级"),
                               ("0" * 64, "预览哈希不符，请重新预览")):
                result = self.window(self.api, "client_upgrade_bridge_confirm", KEY, digest, True)
                self.assert_catalog_error(result, lang, zh)


class InviteNoticeTests(TextChecks, test_invites.FollowupTests):
    def test_invite_notices_keep_the_chinese_text_and_carry_keys(self):
        self.pending("Sky")
        self.pending("Nova", stage="accepted", at=100 - invites.LIFETIME)
        self.pending("Lin")
        self.collaborators.add("Lin")
        self.pending("Max", stage="accepted")
        body = f"sage-join-request v1\n{KEY}\n我已安装 Dot Bridge，请求写权限"
        self.comments.append(dict(user=dict(login="Max"), body=body, created_at="1970-01-01T00:21:40Z"))
        self.pending("Ivy", at=100 - invites.INTERVAL)
        with self.store.edit() as state:
            state["pending_invites"][KEY]["ivy"]["unconfirmed"] = True
        self.poll(100)
        rows = self.store.read()["notices"]
        self.assertEqual(sorted(row["text"] for row in rows),
                         sorted(["Sky 没有接受邀请", "Nova 的邀请已过期", "Lin 已接受邀请", "Max 已不能访问仓库，不再升为写权限",
                                 "未查到 Ivy 的邀请或访问权限，可重新邀请"]))
        self.assert_keyed(rows, {"grp_notice_invite_declined", "grp_notice_invite_expired", "grp_notice_invite_accepted",
                                 "grp_notice_access_lost", "grp_notice_invite_unconfirmed"})


def load_tests(loader, standard_tests, pattern):
    """Only the tests defined in this module, not the ones its fixture classes inherit."""
    suite = unittest.TestSuite()
    for case in (CatalogTextTests, GroupTextTests, InviteTextTests, UpgradeTextTests, InviteNoticeTests):
        suite.addTests(case(name) for name in sorted(vars(case)) if name.startswith("test_"))
    return suite


if __name__ == "__main__":
    unittest.main()
