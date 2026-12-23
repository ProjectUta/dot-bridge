"""自动升级沿用本机通知中心、免打扰与已读规则。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from swall import backends, bridgeupgrade, notices
from swall.state import Store
from swall.webui import Api


class UpgradeNoticeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        # No clone there: the group does not move on at once (bridgeadmin.advance_own), and the notice comes all the same.
        self.repo = dict(key="example/sky", label="星图", me="bob", scope="repo", path=str(Path(temp.name) / "clone"))
        self.api = Api(dict(repos=[self.repo]), self.store)
        with self.store.edit() as state:
            state["repos"][self.repo["key"]] = dict(last_sha="a"*40, pending_warnings=[])

    def publish(self, auto=True):
        bridgeupgrade._published(self.store, self.repo, "a"*40, "b"*40, "1.1", auto)

    def test_one_update_in_center_and_tray(self):
        self.publish()
        row, = self.api.client_notices()["notices"]
        self.assertEqual((row["key"], row["kind"], row["text"]),
                         ("example/sky", "update", "已把 星图 的协议自动更新到 1.1"))
        self.assertEqual(notices.pop_notice(self.store), row["text"])
        self.assertIsNone(notices.pop_notice(self.store))
        self.assertEqual(self.api.client_notices()["unread"], 1)
        self.api.client_mark_notices_read([row["id"]])
        self.assertEqual(self.api.client_notices()["unread"], 0)
        self.assertTrue(self.api.client_notice_history()["notices"][0]["read"])

    def test_render_keeps_rows_and_pop_can_return_the_whole_row(self):
        with self.store.edit() as state:
            for text in ("Nova 已接受邀请", "Sky 已接受邀请"):
                notices.add(self.store, state, self.repo, "invite_accepted", text)
        first, second = self.store.read()["notices"]
        self.assertIs(notices.render(first, "zh"), first)
        for lang, text in (("en", "Nova accepted the invitation"), ("ja", "Nova が招待を承諾しました")):
            self.assertEqual(notices.render(first, lang)["text"], text)
        self.assertEqual(first["text"], "Nova 已接受邀请")
        popped = notices.pop_notice(self.store, full=True)
        self.assertEqual(popped, first)
        popped["text"] = "changed"
        self.assertEqual(self.store.read()["notices"][0]["text"], first["text"])
        self.assertEqual(notices.pop_notice(self.store), second["text"])
        self.assertIsNone(notices.pop_notice(self.store, full=True))

    def test_add_stores_text_keys_only_when_given(self):
        params = {"name": "Sky"}
        with self.store.edit() as state:
            notices.add(self.store, state, self.repo, "invite_accepted", "Nova 已接受邀请", at=1)
            notices.add(self.store, state, self.repo, "invite_accepted", "Sky 已接受邀请", at=2,
                        title_key="notice_invite_title", text_key="notice_invite_accepted", params=params)
            params["name"] = "changed"   # the row keeps its own copy
        plain, keyed = self.store.read()["notices"]
        self.assertFalse({"title_key", "text_key", "params"} & plain.keys())
        self.assertEqual({k: v for k, v in keyed.items() if k not in ("id", "at")},
                         {"key": "example/sky", "label": "星图", "kind": "invite_accepted", "title": "邀请已接受",
                          "text": "Sky 已接受邀请", "read": False, "title_key": "notice_invite_title",
                          "text_key": "notice_invite_accepted", "params": {"name": "Sky"}})

    def test_dnd_keeps_update_in_center(self):
        backends.update_setting(self.store.data, "reminder_mode", "dnd")
        self.publish()
        self.assertIsNone(notices.pop_notice(self.store))
        self.assertEqual(self.api.client_notices()["unread"], 1)

    def test_manual_confirmation_is_not_an_auto_notice(self):
        self.publish(auto=False)
        self.assertFalse(self.api.client_notices()["notices"])
