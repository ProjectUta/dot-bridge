"""The examples in docs/API-client-v2.md and docs/multigroup.md have the keys that the window's API returns."""
import json
from pathlib import Path
import re

from swall.state import read_json
from swall.webui import Api
from tests.test_subgroups import CHAT, CHAT_ROOT, KEY, SubgroupFixture

# In every row while no AI backend is chosen, as here, and in none otherwise.
NO_BACKEND = {"analysis_state", "analysis_notice", "handoff_ready"}


def examples():
    """{method: the result in its example}"""
    docs = Path(__file__).resolve().parents[1] / "docs"
    text = "\n".join((docs / name).read_text("utf-8") for name in ("API-client-v2.md", "multigroup.md"))
    return {part[1:part.index("(")]: json.loads(part.split("```json", 1)[1].split("```", 1)[0])["result"]
            for part in re.split(r"(?m)^#{3,4} (?=`\w+\()", text)[1:]}


def differences(example, returned, sometimes=()):
    """(keys of every row returned that no example row has, keys of the example that no row returned has, but those in
    sometimes)"""
    shown, always = set().union(*example), set.intersection(*map(set, returned))
    return always - shown - NO_BACKEND, shown - set().union(*returned) - set(sometimes)


class ExampleKeysTests(SubgroupFixture):
    def test_examples_have_the_keys_returned(self):
        self.make_group("chat", name="闲聊室", purpose="闲聊")
        self.add_member(CHAT_ROOT, "bob")
        self.commit({f"{CHAT_ROOT}/inbox/20261220-0900-接口.md":
                     "---\nfrom: bob\nto: alice\ntype: 提问\n---\n请确认字段。\n\n## 已读确认\n- [ ] alice\n".encode()})
        self.reviewed("alice", KEY, CHAT)
        self.commit({f"{CHAT_ROOT}/run.sh": b"echo"})
        self.scan_as("alice")
        api = Api(read_json(self.config), self.store, config_path=self.config)
        doc = examples()
        drawer, chat, letters, state = api.drawer_data(), api.chat_data(CHAT), api.client_letters(CHAT), api.get_state()
        letter, = (row for row in drawer["pending"] if row["kind"] == "letter")
        warning, = (row for row in drawer["pending"] if row["kind"] == "warning")
        documented = {row["kind"]: row for row in doc["drawer_data"]["pending"]}
        preview = api.client_compose_preview(CHAT, ["bob"], "提问", "时间", "周五可以吗？", False)
        rows = [("drawer_data", [doc["drawer_data"]], [drawer], ()),
                ("groups", doc["drawer_data"]["groups"], drawer["groups"], ()),
                ("pending letter", [documented["letter"]], [letter], ()),
                ("pending warning", [documented["warning"]], [warning], ()),
                ("client_groups", doc["client_groups"], api.client_groups(), ("readonly", "readonly_reason")),
                ("chat_data", [doc["chat_data"]], [chat], ()),
                ("client_letters", [doc["client_letters"]], [letters], ()),
                ("client_letters rows", doc["client_letters"]["letters"], letters["letters"], ("risk_level",)),
                ("get_state", [doc["get_state"]], [state], ()),
                ("get_state letters", doc["get_state"]["letters"], state["letters"], ()),
                ("get_state warnings", doc["get_state"]["warnings"], state["warnings"], ()),
                ("compose", [doc["client_compose_preview"]], [preview], ()),
                ("announce", doc["announce_preview"]["groups"], api.announce_preview([KEY], "周五开会")["groups"], ()),
                ("discovered", [doc["client_discovered"]], [drawer["discovered"]], ("ok",))]
        rows += [("chat " + name, doc["chat_data"][name], chat[name], ("handoffs",))
                 for name in ("members", "member_info", "messages", "warnings")]
        for name, example, returned, sometimes in rows:
            with self.subTest(name):
                self.assertEqual(differences(example, returned, sometimes), (set(), set()))
        # Control: a key left out of an example, or in it and not returned, is found.
        group = dict(doc["drawer_data"]["groups"][0], old_name=1)
        del group["exposure"]
        self.assertEqual(differences([group], drawer["groups"]), ({"exposure"}, {"old_name"}))


def load_tests(loader, standard_tests, pattern):
    """Only the test defined in this module, not the ones its fixture class inherits."""
    return loader.suiteClass([ExampleKeysTests("test_examples_have_the_keys_returned")])
