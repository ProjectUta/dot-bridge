"""A group's own information as two members meet it, step by step: alice creates the bridge with a GROUP.md, bob joins
and reviews it, alice changes the group info, bob sees the change once he has reviewed it, another member joins (a
notice), bob renames the group on his device and clears the rename again.

At each step the sidebar row, the chat card's title and its send confirmation (label), what a new letter starts as
(purpose), the notices in each language, the session report in each language and the AI instruction files each take
the name they should: what the user reads shows the reviewed GROUP.md under a name given on this device; what an AI
reads never shows either. Real Git in temporary folders, fictional names.
"""
from contextlib import redirect_stdout
from io import StringIO
import unittest
from unittest.mock import Mock

import main
from swall import bridgeadmin, groupadmin as admin, hooks, notices, parser, scan as scanning
from swall.scan import ack
from swall.state import Store, read_json, write_json
from swall.webui import Api
from tests.test_bridgeadmin import BridgeAdminTests, KEY

GROUP_MD = ".bridge/GROUP.md"
NAMES = ("观测站", "讨论室", "我的叫法")
LANGS = ("zh", "en", "ja")


class TwoMembersTests(BridgeAdminTests):
    def setUp(self):
        super().setUp()
        self.who = "alice"
        inner = self.gh.side_effect

        def gh(argv, *, timeout, tools=None):
            if argv[1:] == ["api", "user", "--jq", ".login"]:
                return self.who.encode()
            return inner(argv, timeout=timeout, tools=tools)

        self.gh.side_effect = gh
        self.b_store = Store(self.folder / "b/install/data")
        self.b_config = self.b_store.data.parent / "config.json"
        self.b_config.parent.mkdir(parents=True)
        self.b_config.write_bytes(self.before)

    def scan_as(self, config_path, store):
        config = read_json(config_path)
        config["max_analyses_per_scan"] = config["max_change_analyses_per_scan"] = 0
        self.assertEqual(scanning.scan(config, store, launch=Mock(), gh_runner=lambda _: b""), [])

    def shown(self, config_path, store):
        """The name of the sidebar row, the chat card's title and its send confirmation; what a new letter starts
        as there."""
        api = Api(read_json(config_path), store, config_path=config_path)
        row, = api.drawer_data()["groups"]
        chat = api.chat_data(KEY)
        self.assertEqual(row["shown_name"], row["label"])
        return (row["label"], chat["shown_name"], chat["label"]), chat["purpose"]

    def joined_notices(self, store):
        return {lang: [notices.render(r, lang)["text"] for r in store.read().get("notices", [])
                       if r["kind"] == "member_joined"] for lang in LANGS}

    def member_joins(self, name):
        """name joins the roster (another member's push); bob scans and reviews it."""
        self.writer.run("pull", "--ff-only")
        sha = self.publish(".bridge/contracts.md",
                           parser.invite_row(self.writer.contracts("HEAD"), name, platform="Linux"))
        self.scan_as(self.b_config, self.b_store)
        ack(self.b_store, KEY, sha)

    def reports(self, config_path, store):
        out = {}
        for lang in LANGS:
            write_json(store.data / "settings.json", dict(language=lang))
            buffer = StringIO()
            with redirect_stdout(buffer):
                self.assertEqual(main.main(["session-report", "--repo", str(self.work.repo)],
                                           config=read_json(config_path), store=store), 0)
            out[lang] = buffer.getvalue()
        (store.data / "settings.json").unlink()
        return out

    def test_each_place_takes_the_name_it_should(self):
        # 1. alice creates the bridge with GROUP.md: her own, reviewed already, names it at once, the answer too
        #    (the window's toast and done page).
        preview = bridgeadmin.create_bridge(self.config, self.store, KEY, name="观测站", purpose="开发",
                                            project="example-org/tiny-tool")
        self.assertIn(GROUP_MD, preview["files"])
        done = bridgeadmin.create_bridge(self.config, self.store, KEY, preview_hash=preview["preview_hash"])
        self.assertEqual((done["label"], done["project_folder"]["label"]), ("观测站", "观测站"))
        self.assertEqual(self.shown(self.config, self.store), (("观测站",) * 3, "开发"))
        self.scan_as(self.config, self.store)
        # 2. bob joins: nothing of GROUP.md until he has reviewed it (control), then its name.
        self.who = "bob"
        admin.add_group(self.b_config, self.b_store, "acme/chat", workdir=self.work.repo)
        self.scan_as(self.b_config, self.b_store)
        self.assertEqual(self.shown(self.b_config, self.b_store), (("chat",) * 3, None))
        ack(self.b_store, KEY, self.b_store.read()["repos"][KEY]["last_sha"])
        self.assertEqual(self.shown(self.b_config, self.b_store), (("观测站",) * 3, "开发"))
        self.scan_as(self.b_config, self.b_store)
        self.scan_as(self.b_config, self.b_store)
        # 3. alice changes the group info: her own push, shown there at once.
        self.who = "alice"
        self.scan_as(self.config, self.store)
        record = self.store.read()["repos"][KEY]
        if record.get("pending_warnings"):
            ack(self.store, KEY, record["last_sha"])
        first = bridgeadmin.edit_group_info(self.config, self.store, KEY, "讨论室", "闲聊", "example-org/tiny-tool")
        pushed = bridgeadmin.edit_group_info(self.config, self.store, KEY, "讨论室", "闲聊", "example-org/tiny-tool",
                                             preview_hash=first["preview_hash"])
        self.assertEqual(pushed["label"], "讨论室")
        self.assertEqual(self.shown(self.config, self.store), (("讨论室",) * 3, "闲聊"))
        # 4. bob: a warning of its kind, and the old name until he has reviewed it (control); then the new one.
        self.who = "bob"
        self.scan_as(self.b_config, self.b_store)
        record = self.b_store.read()["repos"][KEY]
        self.assertEqual(record["pending_warnings"], [GROUP_MD])
        self.assertIn("群信息 1 个", scanning.warning_line(KEY, record.get("warning_base"), record["last_sha"],
                                                       record["pending_warnings"]))
        self.assertEqual(self.shown(self.b_config, self.b_store), (("观测站",) * 3, "开发"))
        ack(self.b_store, KEY, record["last_sha"])
        self.assertEqual(self.shown(self.b_config, self.b_store), (("讨论室",) * 3, "闲聊"))
        # 5. Another member joins: bob's notice names the group as he reads it, in each language.
        self.member_joins("carol")
        self.assertEqual(self.joined_notices(self.b_store),
                         dict(zh=["carol 已加入群 讨论室"], en=["carol joined 讨论室"], ja=["carol が 讨论室 に参加しました"]))
        # 6. bob renames the group on his device: it goes by that name wherever he reads it, its own stays.
        api = Api(read_json(self.b_config), self.b_store, config_path=self.b_config)
        self.assertEqual(api.set_group_label(KEY, "我的叫法"), dict(ok=True, group=KEY, label="我的叫法"))
        self.member_joins("dave")
        self.assertEqual(self.shown(self.b_config, self.b_store), (("我的叫法",) * 3, "闲聊"))
        row, = Api(read_json(self.b_config), self.b_store, config_path=self.b_config).drawer_data()["groups"]
        self.assertEqual((row["group_name"], row["renamed"]), ("讨论室", True))
        self.assertEqual(self.joined_notices(self.b_store)["zh"], ["carol 已加入群 讨论室", "dave 已加入群 我的叫法"])
        # What an AI reads names the group by its key (control: the key is there), in each language, and never by a
        # name of its GROUP.md; the name bob gave it himself is in the sections of the AI files.
        reports = self.reports(self.b_config, self.b_store)
        body, global_body, _ = hooks._bodies(self.b_config.parent, read_json(self.b_config), self.b_store.data, "zh")
        for text in (*reports.values(), body):
            self.assertIn(KEY, text)
        for name in NAMES:
            self.assertFalse([lang for lang, text in reports.items() if name in text], name)
            for section in (body, global_body):
                self.assertIs(name in section, name == "我的叫法", name)
        # 7. bob clears the rename: the group's own name is back, and nothing of it is left in config.json.
        self.assertEqual(api.set_group_label(KEY, ""), dict(ok=True, group=KEY, label="讨论室"))
        self.assertEqual(self.shown(self.b_config, self.b_store), (("讨论室",) * 3, "闲聊"))
        self.assertNotIn("label", read_json(self.b_config)["repos"][0])


def load_tests(loader, standard_tests, pattern):
    """Only the tests defined in this module, not the ones its fixture class inherits."""
    return unittest.TestSuite(TwoMembersTests(name) for name in sorted(vars(TwoMembersTests))
                              if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
