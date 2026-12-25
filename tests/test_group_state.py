"""What state.json keeps per group is listed once (state.GROUP_STATE_FIELDS, GROUP_ITEM_FIELDS, REPO_STATE_FIELDS):
removing a group takes all of it out, and a group whose key changes takes all of it along but for what GitHub said
when it had no repository. Fictional groups in temporary folders."""
import ast
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from swall import announcements, groupadmin, invites, migration, send
from swall.groups import normalize
from swall.state import GROUP_ITEM_FIELDS, GROUP_STATE_FIELDS, REPO_STATE_FIELDS, Store, read_json, write_json
from swall.webui import Api

ROOT = Path(__file__).resolve().parents[1]
OLD, KEY, OTHER = "chat", "Acme/chat", "demo/library"
NAME = "20261201-1200-hello.md"
# Top-level tables of state.json that are not a group's: why.
NOT_BY_GROUP = {
    "outbox": "by task: each task says its group (groupadmin._remove_plan goes through them)",
    "notices": "a list of notices, each with its group's key (groupadmin._remove_plan goes through them)",
    "notice_tray": "a list of notices' IDs",
    "device_files": "this account's devices",
    "device_drafts": "this account's devices",
    "card_workspaces": "folders by the repository of a device card's project",
    "remote": "the remote groups of this account's devices, by an ID of their own (remote_groups)",
}


def tables(source):
    """The tables a module makes in state.json: state.setdefault("name", ...), also for the names an open state has
    elsewhere (live, current, latest)."""
    return {node.args[0].value for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "setdefault"
            and isinstance(node.func.value, ast.Name) and node.func.value.id in ("state", "live", "current", "latest")
            and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)}


def key_of(field, group):
    """The key an entry of a group has in one of GROUP_ITEM_FIELDS."""
    if field == "own_status_commits":
        return Store.key(group, "clone", "main", "alice")
    return Store.key(group, NAME, "digest")


def full_state(group, mark):
    """A state with an entry of group in every table, marked so that the entries of two groups differ."""
    state = {field: {group: {"mark": mark}} for field in GROUP_STATE_FIELDS if field != "member_events"}
    state.update({field: {key_of(field, group): mark} for field in GROUP_ITEM_FIELDS})
    state.update(tray_repos=[group], tray_letters=[key_of("seen", group)],
                 attention_before_ack=[Store.key("warning", group, "a.md", "b" * 40)],
                 last_ui_launch={"attention": [Store.key("warning", group, "a.md", "b" * 40)]})
    return state


def merged(first, second):
    """The two states' entries in one."""
    state = json.loads(json.dumps(first))
    for field, value in second.items():
        if isinstance(value, list):
            state[field] = state.get(field, []) + value
        elif field == "last_ui_launch":
            state[field] = {"attention": state.get(field, {}).get("attention", []) + value["attention"]}
        else:
            state[field] = {**state.get(field, {}), **value}
    return state


class RegistryTests(unittest.TestCase):
    def test_every_table_of_the_state_is_listed(self):
        listed = {*GROUP_STATE_FIELDS, *GROUP_ITEM_FIELDS, *REPO_STATE_FIELDS}
        self.assertEqual(len(listed), len(GROUP_STATE_FIELDS) + len(GROUP_ITEM_FIELDS) + len(REPO_STATE_FIELDS))
        found = set()
        for path in sorted((ROOT / "swall").rglob("*.py")):
            made = tables(path.read_text(encoding="utf-8-sig"))
            found |= made
            self.assertEqual(made - listed - NOT_BY_GROUP.keys(), set(), path.name)
        self.assertGreater(len(found), 25)
        self.assertEqual(NOT_BY_GROUP.keys() - found - {"outbox"}, set())
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(Store(Path(tmp)).read().keys() - listed - NOT_BY_GROUP.keys(), set())

    def test_positive_control_a_table_that_is_not_listed_is_found(self):
        self.assertEqual(tables('with store.edit() as live:\n    live.setdefault("new_table", {})[key] = 1\n'
                                'entry.setdefault("mine", {})\n'), {"new_table"})


def moved_state(mark):
    """full_state(OLD, mark) after the migration: under KEY, but for what GitHub said when there was no repository;
    and the mark that config.json's labels are the user's own (M2, migration.LABELS_OWN)."""
    return full_state(KEY, mark) | {field: {} for field in migration._ASKED_AGAIN} | {migration.LABELS_OWN: True}


class OldNameTests(unittest.TestCase):
    """The migration of a group that had only a name before."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "data")
        self.config = Path(tmp.name) / "config.json"
        self.repo = dict(name=OLD, github="git@github.com:Acme/chat.git")
        write_json(self.config, {"repos": [self.repo]})
        normalize(self.repo)

    def planned(self, state):
        """state.json as the migration would write it."""
        write_json(self.store.path, state)
        writes, _, _ = migration._plan(self.store, [self.repo], self.config)
        return writes.get(self.store.path, state)

    def test_every_table_moves_with_the_key(self):
        self.assertEqual(self.planned(full_state(OLD, "mine")), moved_state("mine"))
        # Another group's entries stay where they are, and what is kept by repository does not change.
        beside = full_state(OTHER, "other") | {"repo_info": {KEY.casefold(): {"private": True}}}
        self.assertEqual(self.planned(merged(full_state(OLD, "mine"), beside)), merged(moved_state("mine"), beside))

    def test_a_repository_filled_in_is_asked_about_at_once(self):
        """Without a repository the lookup failed: the user was no admin, and the next try was half an hour away. That
        says nothing of the repository, so with it both are asked for again, not when the old answer has run out."""
        old = dict(name=OLD, me="alice", path="clone", branch="main")
        normalize(old)
        api = Api({"repos": [old]}, self.store)
        self.assertEqual([row["admin"] for row in api.admin_groups()["groups"]], [False])
        now = time.time()
        with patch.object(send, "gh_command", return_value=("gh", Mock())), self.assertRaises(ValueError):
            invites.follow_up(self.config.with_name("none.json"), {"repos": [old]}, old, self.store, None)
        state = self.store.read()
        self.assertEqual((state["admin_groups"][OLD]["admin"], list(state["invite_checks"])), (False, [OLD]))
        self.assertFalse(invites._due(state, OLD, now + 60, invites.query_slot(now)))   # positive control: not yet
        migration.migrate(self.store, [self.repo], self.config)
        self.assertTrue(invites._due(self.store.read(), KEY, now + 60, invites.query_slot(now), KEY))
        with patch.object(announcements, "is_admin", return_value=True) as asked:
            rows = Api({"repos": [dict(self.repo, me="alice", path="clone", branch="main")]}, self.store).admin_groups()
        self.assertEqual([(row["group"], row["admin"]) for row in rows["groups"]], [(KEY, True)])
        self.assertEqual(asked.call_args.args[1], KEY)

    def test_running_it_again_changes_nothing(self):
        state = {field: value for field, value in full_state(OLD, "mine").items()
                 if field not in ("handed_off_at", "handoff_backends", "handoffs")}   # their own migration ends these
        write_json(self.store.path, state)
        migration.migrate(self.store, [self.repo], self.config)
        moved = read_json(self.store.path)
        self.assertEqual({k: v for k, v in moved.items() if k in state},
                         {k: v for k, v in moved_state("mine").items() if k in state})
        with patch.object(migration, "write_json", side_effect=AssertionError("written again")):
            migration.migrate(self.store, [self.repo], self.config)
        self.assertEqual(read_json(self.store.path), moved)

    def test_two_entries_for_one_group_stop_it_and_nothing_is_written(self):
        for field in ("repos", "farewells", "activity_at", "handled", "seen", "plans"):
            with self.subTest(field=field):
                state = {field: merged(full_state(OLD, "old"), full_state(KEY, "new"))[field]}
                write_json(self.store.path, state)
                write_json(self.config, {"repos": [dict(name=OLD, github="git@github.com:Acme/chat.git")]})
                before = self.store.path.read_bytes(), self.config.read_bytes()
                with self.assertRaisesRegex(ValueError, "群键迁移目标冲突"):
                    migration.migrate(self.store, [self.repo], self.config)
                self.assertEqual((self.store.path.read_bytes(), self.config.read_bytes()), before)
                self.assertIn("群键迁移目标冲突", read_json(self.store.data / "group-diagnostics.json")["error"])

    def test_what_an_earlier_version_left_under_the_old_name_does_not_stop_it(self):
        """An earlier version moved some of the tables only. The group's entry since then stays, what was left behind
        goes, and the next scan finds nothing to do."""
        left = {field for field in (*GROUP_STATE_FIELDS, *GROUP_ITEM_FIELDS) if field not in migration._MOVED_BEFORE}
        self.assertIn("admin_groups", left)
        mixed = merged(full_state(OLD, "old"), full_state(KEY, "new"))
        state = {field: value for field, value in mixed.items() if field in left}
        write_json(self.store.path, state)
        migration.migrate(self.store, [self.repo], self.config)
        moved = read_json(self.store.path)
        self.assertEqual({field: moved[field] for field in state},
                         {field: value for field, value in full_state(KEY, "new").items() if field in left})
        with patch.object(migration, "write_json", side_effect=AssertionError("written again")):
            migration.migrate(self.store, [self.repo], self.config)

    def test_what_was_left_under_a_name_two_groups_have_does_not_stop_it(self):
        """Nobody can tell whose it is: it goes, except under a name that is the key of one of them still. In the
        tables that always moved, such a name stops the migration as before."""
        mixed = merged(merged(full_state(OLD, "old"), full_state(KEY, "new")), full_state(OTHER, "other"))
        left = {field: value for field, value in mixed.items() if field in (*GROUP_STATE_FIELDS, *GROUP_ITEM_FIELDS)
                and field not in migration._MOVED_BEFORE}
        for second, kept in ((dict(name=OLD, github=OTHER), ()), (dict(name=OLD), (OLD,))):
            with self.subTest(second=second):
                entries = [dict(name=OLD, github=KEY), second]
                write_json(self.config, {"repos": entries})
                for entry in entries:
                    normalize(entry)
                write_json(self.store.path, left)
                migration.migrate(self.store, entries, self.config)
                moved = read_json(self.store.path)
                for field, value in left.items():
                    names = {key if field in GROUP_STATE_FIELDS else json.loads(key)[0] for key in moved[field]}
                    self.assertEqual(names, {KEY, OTHER, *kept}, field)
                    self.assertEqual({key: value[key] for key in moved[field]}, moved[field])
                with patch.object(migration, "write_json", side_effect=AssertionError("written again")):
                    migration.migrate(self.store, entries, self.config)
                write_json(self.store.path, {"seen": mixed["seen"]})
                with self.assertRaisesRegex(ValueError, "旧群名 chat 对应多个群"):
                    migration.migrate(self.store, entries, self.config)


class RemovingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.store = Store(self.folder / "data")
        self.entry = dict(key=KEY, github=KEY, label="chat", name=OLD, scope="bridge", branch="main", me="alice",
                          path=str(self.folder / "clone"))
        self.other = dict(self.entry, key=OTHER, github=OTHER, name="library", path=str(self.folder / "other"))

    def left(self, state, repos):
        write_json(self.store.path, state)
        writes, _ = groupadmin._remove_plan(self.store, {"repos": repos}, self.entry)
        return writes[self.store.path]

    def test_every_table_loses_the_group_under_both_names_and_keeps_the_others(self):
        mine = merged(full_state(KEY, "mine"), full_state(OLD, "old"))
        other = full_state(OTHER, "other")
        self.assertEqual(self.left(merged(mine, other), [self.entry, self.other]), other)

    def test_what_is_kept_by_repository_goes_with_the_last_group_in_it(self):
        info = {"repo_info": {KEY.casefold(): {"private": True}, OTHER: {"private": True}}}
        state = merged(full_state(KEY, "mine"), info)
        self.assertEqual(self.left(state, [self.entry, self.other])["repo_info"], {OTHER: {"private": True}})
        # Another group in the same repository: the repository is still one of a group's.
        second = dict(self.entry, key=KEY + "/side", github=KEY.upper(), subgroup="side", name=None)
        self.assertEqual(self.left(state, [self.entry, second])["repo_info"], info["repo_info"])


if __name__ == "__main__":
    unittest.main()
