"""Groups found on this device and joined from the list (swall.discovery): what is found and where, what is never read,
once a day and at the opening of the add panel, ignoring and taking it back, and which check lets one click join.

Offline, in temporary folders with a made-up home folder; GitHub is a stand-in and the names are fictional. Clones
in the folder tests are hand-written (.git/config, .git/HEAD, the names in .bridge/), all the search looks at.
"""
import builtins
import contextlib
from functools import partial
import io
import json
import os
from pathlib import Path
import subprocess
import time
import unittest
from unittest.mock import patch

from swall import bridgeroot, discovery, groupadmin as admin, settings as prefs, webui, workdirs
from swall.state import Store, read_json, write_json
from tests.test_groupadmin import KEY
from tests.test_subgroups import CHAT, SIDE, SubgroupFixture
from tests.test_workdir_suggest import SearchFixture, clone, link_folder, not_here, unlink_folder

HOUR = 3600
NOON = time.mktime((2026, 12, 1, 12, 0, 0, 0, 0, -1))   # a day here is this computer's
URL = "https://github.com/%s.git"
SECRET = "letters and GROUP.md stay unread"


def bridge(folder, github="demo/library", *subgroups, default=True, head="ref: refs/heads/main\n"):
    """folder becomes a clone of github with these groups, each with a letter, a status file and a GROUP.md."""
    clone(folder, URL % github)
    (folder / ".git/HEAD").write_text(head, "utf-8")
    roots = [bridgeroot.DEFAULT_ROOT] * default + [f"{bridgeroot.GROUPS}/{name}" for name in subgroups]
    (folder / bridgeroot.DEFAULT_ROOT).mkdir()
    for root in roots:
        for path in ("PROTOCOL.md", "GROUP.md", "contracts.md", "inbox/20261201-1200-hello.md", "status/ann.md"):
            target = folder / root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(SECRET, "utf-8")
    return folder


@contextlib.contextmanager
def files_opened():
    """The files opened meanwhile, whatever way Python opens them."""
    opened = []

    def noted(real):
        def call(path, *args, **kwargs):
            if isinstance(path, (str, bytes, os.PathLike)):
                opened.append(Path(os.fsdecode(path)))
            return real(path, *args, **kwargs)
        return call
    with patch.object(builtins, "open", noted(builtins.open)), patch.object(io, "open", noted(io.open)), \
            patch.object(os, "open", noted(os.open)):
        yield opened


class FolderFixture(SearchFixture):
    def groups(self, repos=(), *, default=True, **options):
        options.setdefault("home", self.home)
        options.setdefault("root", self.root)
        found, more, self.whole = workdirs.groups(list(repos), default=str(self.default) if default is True else default,
                                                  data=self.data, **options)
        return found, more

    def names(self, *args, **options):
        """What was found, as (repository, folder name) in the order found."""
        return [(row["github"], row["subgroup"]) for row in self.groups(*args, **options)[0]]


class FolderTests(FolderFixture):
    def test_the_groups_of_a_clone_in_each_of_the_three_places(self):
        # T35: the default group and two others of one repository, in the default working folder; a repository opened
        # in Claude Code; a repository beside another group's working folder.
        mine = bridge(self.default / "library", "Demo/library", "chat", "side-proj")
        opened = bridge(self.top / "elsewhere/notes", "demo/notes")
        self.claude(str(opened))
        side = clone(self.top / "side/proj", URL % "demo/proj")
        beside = bridge(self.top / "side/tools", "demo/tools", "chat", default=False)
        found, more = self.groups([self.group("demo/proj", side)])
        rows = [("Demo/library", None, mine), ("Demo/library", "chat", mine), ("Demo/library", "side-proj", mine),
                ("demo/notes", None, opened), ("demo/tools", "chat", beside)]
        self.assertEqual(found, [dict(github=github, subgroup=subgroup, branch="main", folder=str(folder))
                                 for github, subgroup, folder in rows])
        self.assertIs(more, False)

    def test_what_is_no_group_to_join(self):
        control = bridge(self.default / "a-control", "demo/control")
        clone(self.default / "plain", URL % "demo/plain")                            # no .bridge
        bridge(self.default / "elsewhere", "demo/elsewhere")
        (self.default / "elsewhere/.git/config").write_text('[remote "origin"]\n\turl = https://example.invalid/x/y\n')
        bridge(self.default / "none", "demo/none", default=False)                    # .bridge without PROTOCOL.md
        names = bridge(self.default / "names", "demo/names", "Upper", "-dash", "x" * 41, "good", default=False)
        (names / bridgeroot.GROUPS / "empty").mkdir()                                # no PROTOCOL.md
        (names / bridgeroot.GROUPS / "folder/PROTOCOL.md").mkdir(parents=True)       # not a file
        devices = [bridge(self.default / f"devices-{i}", f"demo/devices-{i}", "chat") for i in range(2)]
        (devices[0] / ".bridge/DEVICES").write_text("", "utf-8")
        (devices[1] / ".bridge/DEVICES").mkdir()                                     # whatever it is
        self.assertEqual(self.names(), [("demo/control", None), ("demo/names", "good")])
        (devices[0] / ".bridge/DEVICES").unlink()                                    # control: nothing else kept it out
        self.assertEqual(self.names()[1:3], [("demo/devices-0", None), ("demo/devices-0", "chat")])
        self.assertTrue(control.is_dir())

    def test_links_and_what_is_not_on_this_computer_are_passed_over(self):
        real = bridge(self.top / "real", "demo/real", "chat")
        linked = clone(self.default / "linked", URL % "demo/linked")
        link_folder(linked / ".bridge", real / ".bridge")
        inside = bridge(self.default / "inside", "demo/inside", default=False)
        (inside / bridgeroot.GROUPS).mkdir()
        link_folder(inside / bridgeroot.GROUPS / "chat", real / bridgeroot.GROUPS / "chat")
        away = bridge(self.default / "away", "demo/away", "chat")
        try:
            self.assertEqual(self.names(), [("demo/away", None), ("demo/away", "chat")])
            with not_here(away / ".bridge/PROTOCOL.md"):
                self.assertEqual(self.names(), [("demo/away", "chat")])
            with not_here(away / ".bridge"):
                self.assertEqual(self.names(), [])
        finally:
            unlink_folder(linked / ".bridge")
            unlink_folder(inside / bridgeroot.GROUPS / "chat")

    def test_the_branch_is_the_one_the_clone_is_on(self):
        for i, (head, branch) in enumerate((("ref: refs/heads/main\n", "main"), ("ref: refs/heads/feat/议题\n", "feat/议题"),
                                            ("a" * 40 + "\n", None), ("ref: refs/tags/v1\n", None), ("", None),
                                            ("ref: refs/heads/a\x07b\n", None))):
            with self.subTest(head=head):
                folder = bridge(self.default / f"r{i}", f"demo/r{i}", head=head)
                self.assertEqual(self.groups()[0][-1], dict(github=f"demo/r{i}", subgroup=None, branch=branch,
                                                            folder=str(folder)))
        (folder / ".git/HEAD").unlink()
        self.assertIsNone(self.groups()[0][-1]["branch"])
        # A linked work tree has a HEAD of its own beside the shared configuration.
        (folder / ".git/worktrees/w").mkdir(parents=True)
        (folder / ".git/worktrees/w/commondir").write_text("../..\n", "utf-8")
        (folder / ".git/worktrees/w/HEAD").write_text("ref: refs/heads/talk\n", "utf-8")
        tree = self.top / "tree"
        (tree / ".bridge").mkdir(parents=True)
        (tree / ".bridge/PROTOCOL.md").write_text("", "utf-8")
        (tree / ".git").write_text(f"gitdir: {folder / '.git/worktrees/w'}\n", "utf-8")
        self.assertEqual(self.groups(default=str(tree))[0], [dict(github="demo/r5", subgroup=None, branch="talk",
                                                                  folder=str(tree))])

    def test_each_group_once_where_it_was_found_first(self):
        first = bridge(self.default / "a", "demo/library")
        bridge(self.default / "b", "Demo/Library", "chat")
        self.assertEqual([(row["subgroup"], Path(row["folder"]).name) for row in self.groups()[0]],
                         [(None, first.name), ("chat", "b")])

    def test_at_most_twenty_and_then_that_there_are_more(self):
        for i in range(20):
            bridge(self.default / f"r{i:02}", f"demo/r{i:02}")
        found, more = self.groups()
        self.assertEqual((len(found), more), (20, False))
        bridge(self.default / "r20", "demo/r20")
        found, more = self.groups()
        self.assertEqual((len(found), found[-1]["github"], more), (20, "demo/r19", True))
        self.assertIs(self.whole, True)   # it stopped as it has enough, not for want of time
        # Two that will not be shown make room for the others, and are in the list for when they will be.
        found, more = self.groups(passed=lambda github, subgroup: github in ("demo/r03", "demo/r04"))
        self.assertEqual((len(found), more), (21, False))

    def test_the_look_is_bounded_by_its_entries(self):
        bridge(self.default / "library", "demo/library", *(f"g{i:02}" for i in range(15)))
        self.assertEqual(len(self.groups()[0]), 16)
        few = len(self.groups(entries=20)[0])
        self.assertTrue(0 < few < 16, few)   # what is in .bridge/ counts too
        self.assertEqual(self.groups(entries=0)[0], [])

    def test_a_look_says_whether_it_got_to_its_end(self):
        opened = bridge(self.top / "elsewhere/notes", "demo/notes")
        bridge(self.default / "library", "demo/library")
        self.claude(str(opened))
        self.assertEqual((len(self.names()), self.whole), (2, True))
        with workdirs._CLAUDE_LOCK:   # another look reads .claude.json
            self.assertEqual((self.names(), self.whole), ([("demo/library", None)], False))
        for limits in (dict(entries=1), dict(seconds=0, clock=iter(range(1000)).__next__)):
            with self.subTest(limits=limits):
                self.assertEqual((self.names(**limits), self.whole), ([], False))
        (self.home / ".claude.json").unlink()   # none there: nothing passed over
        self.assertEqual((len(self.names()), self.whole), (1, True))

    def test_no_letter_status_file_or_group_info_is_opened(self):
        folder = bridge(self.default / "library", "demo/library", "chat")
        with files_opened() as opened:
            self.assertEqual(len(self.groups()[0]), 2)
        inside = [path.relative_to(folder).as_posix() for path in opened if path.is_relative_to(folder)]
        self.assertEqual({path for path in inside if not path.startswith(".git/")}, set())
        self.assertLessEqual(set(inside), {".git/config", ".git/HEAD", ".git/commondir"})
        self.assertIn(".git/HEAD", inside)   # control: what it does read is noted
        with files_opened() as opened:       # control: each way of opening a letter is
            letter = folder / ".bridge/inbox/20261201-1200-hello.md"
            self.assertEqual(letter.read_text("utf-8"), SECRET)
            with open(letter, encoding="utf-8"):
                pass
            os.close(os.open(letter, os.O_RDONLY))
        self.assertGreaterEqual(opened.count(letter), 3)

    def test_no_process_is_started(self):
        bridge(self.default / "library", "demo/library", "chat")
        with patch.object(subprocess.Popen, "__init__", side_effect=AssertionError("a process")) as started:
            self.assertEqual(len(self.groups()[0]), 2)
            with self.assertRaises(AssertionError):   # control
                subprocess.run(["git", "--version"])
        self.assertEqual(started.call_count, 1)

    def test_on_a_mac_the_guarded_folders_wait_until_the_user_has_given_one(self):
        documents = bridge(self.home / "Documents/library", "demo/library")
        opened = bridge(self.top / "elsewhere/notes", "demo/notes")
        self.claude(str(documents), str(opened))
        both = {("demo/library", None), ("demo/notes", None)}
        self.assertEqual(set(self.names(default=None)), both)   # control: not on a Mac
        with patch.object(workdirs, "MAC", True):
            self.assertEqual(self.names(default=None), [("demo/notes", None)])
            self.default = self.home / "Documents/work"         # the user has given Documents
            self.default.mkdir()
            self.assertEqual(set(self.names()), both)

    def test_the_suggestions_for_a_working_folder_are_as_they_were(self):
        mine = bridge(self.default / "chat", KEY, "chat")
        bridge(self.default / "library", "demo/library")
        self.assertEqual(self.find(), [{"path": str(mine), "source": "default"}])
        self.assertEqual(workdirs.candidates(None, [], default=str(self.default), data=self.data, home=self.home), [])


class ListTests(FolderFixture):
    """What is kept, when it is looked for, and what of it is shown."""

    def setUp(self):
        super().setUp()
        self.store = Store(self.data)
        self.config = dict(repos=[])
        self.enterContext(patch.object(workdirs, "HOME", self.home))
        self.enterContext(patch.object(workdirs, "groups", partial(workdirs.groups, root=self.root)))
        write_json(self.data / "settings.json", dict(default_workdir=str(self.default)))

    def joined(self, key, github=KEY, branch="main", **more):
        self.config["repos"].append(dict(key=key, github=github, branch=branch, me="ann", scope="bridge",
                                         path=str(self.top / key.replace("/", "-")), **more))

    def view(self):
        return discovery.view(self.config, self.store.read(), prefs.load(self.data))

    def keys(self):
        return [item["key"] for item in self.view()["items"]]

    def look(self, now=NOON):
        discovery.look(self.config, self.store, self.root, now=now)

    def test_joined_and_ignored_ones_are_left_out_and_come_back(self):
        folder = bridge(self.default / "library", "demo/library", "chat", "side-proj")
        self.look()
        everything = ["demo/library", "demo/library/chat", "demo/library/side-proj"]
        self.assertEqual(self.keys(), everything)
        self.assertEqual(self.view()["items"][1], dict(key="demo/library/chat", github="demo/library", subgroup="chat",
                                                       branch="main", folder=str(folder)))
        self.joined("Demo/Library/chat", "Demo/Library", subgroup="chat")
        self.assertEqual(self.keys(), [everything[0], everything[2]])
        self.assertEqual(discovery.ignore(self.data, "Demo/library", True), "Demo/library")
        self.assertEqual(self.keys(), everything[2:])
        self.assertEqual(self.view()["ignored"], [dict(key="Demo/library", github="Demo/library", subgroup=None)])
        self.look()   # looking again brings none of them back
        self.assertEqual(self.keys(), everything[2:])
        discovery.ignore(self.data, "demo/LIBRARY", False)
        self.config["repos"].clear()   # left
        self.assertEqual(self.keys(), everything)   # both at once, without another look
        for bad in ("", "library", "a/b/c/d", "a/b/Chat", "../b"):
            with self.subTest(key=bad), self.assertRaises(ValueError):
                discovery.ignore(self.data, bad, True)
        self.assertEqual(self.view()["ignored"], [])

    def test_the_repositories_of_the_groups_come_first_on_the_default_groups_branch(self):
        bridge(self.default / "chat", KEY, "chat", "extra", head="ref: refs/heads/feature\n")
        self.look()
        self.joined(SIDE, subgroup="side-proj", branch="old")
        with self.store.edit() as state:
            state["repo_groups"] = {SIDE: [None, "chat", "side-proj"]}
        rows = lambda: [(item["key"], item["branch"], item["folder"] is None) for item in self.view()["items"]]
        self.assertEqual(rows(), [(KEY, "old", True), (CHAT, "old", True), (KEY + "/extra", "feature", False)])
        self.joined(KEY, branch="talk")
        with self.store.edit() as state:
            state["repo_groups"][KEY] = [None, "chat"]
        self.assertEqual(rows(), [(CHAT, "talk", True), (KEY + "/extra", "feature", False)])

    def test_twenty_are_shown_and_that_there_are_more(self):
        self.joined(KEY)
        with self.store.edit() as state:
            state["repo_groups"] = {KEY: [None] + [f"g{i:02}" for i in range(20)]}
        self.assertEqual((len(self.keys()), self.view()["more"]), (20, False))
        bridge(self.default / "library", "demo/library")
        self.look()
        self.assertEqual((len(self.keys()), self.view()["more"]), (20, True))

    def test_once_a_day_and_a_write_only_for_something_new(self):
        bridge(self.default / "library", "demo/library")
        with patch.object(workdirs, "groups", wraps=workdirs.groups) as looked:
            for now, times in ((NOON - 11 * HOUR, 1), (NOON - HOUR, 1), (NOON + 11 * HOUR, 1), (NOON + 13 * HOUR, 2)):
                discovery.daily(self.config, self.store, self.root, now=now)
                self.assertEqual(looked.call_count, times, now)
        before = self.store.path.read_bytes()
        later = NOON + 14 * HOUR
        self.look(later)   # the add panel opened, nothing new
        self.assertEqual(self.store.path.read_bytes(), before)
        bridge(self.default / "notes", "demo/notes")
        self.look(later)
        self.assertEqual(self.keys(), ["demo/library", "demo/notes"])
        self.assertEqual(self.store.read()["discovered"]["at"], later)

    def test_a_look_cut_short_takes_nothing_away(self):
        opened = bridge(self.top / "elsewhere/notes", "demo/notes")
        bridge(self.default / "library", "demo/library")
        self.claude(str(opened))
        self.look()
        both = ["demo/library", "demo/notes"]
        self.assertEqual(self.keys(), both)
        before = self.store.path.read_bytes()
        with workdirs._CLAUDE_LOCK:
            self.look(NOON + 60)
            self.assertEqual(self.keys(), both)
            self.assertEqual(self.store.path.read_bytes(), before)   # nothing new: nothing written
            (self.default / "library/.git/HEAD").write_text("ref: refs/heads/feature\n", "utf-8")
            bridge(self.default / "tools", "demo/tools")
            self.look(NOON + 120)   # what it did find counts
        self.assertEqual([(item["key"], item["branch"]) for item in self.view()["items"]],
                         [("demo/library", "feature"), ("demo/notes", "main"), ("demo/tools", "main")])
        self.claude()
        self.look(NOON + 180)       # control: one that got to its end replaces all of it
        self.assertEqual(self.keys(), ["demo/library", "demo/tools"])

    def test_added_and_ignored_ones_leave_room_for_others_in_a_look(self):
        for i in range(22):
            bridge(self.default / f"r{i:02}", f"demo/r{i:02}")
        self.look()
        self.assertEqual((len(self.keys()), self.view()["more"]), (20, True))   # control
        self.joined("demo/r00", "demo/r00")
        discovery.ignore(self.data, "demo/r01", True)
        self.look()
        self.assertEqual((self.keys(), self.view()["more"]), ([f"demo/r{i:02}" for i in range(2, 22)], False))

    def test_a_damaged_state_loses_the_damaged_rows_alone(self):
        good = dict(github="demo/library", subgroup=None, branch="main", folder="/x/library")
        with self.store.edit() as state:
            state["discovered"] = dict(at=NOON, more=False, items=[
                dict(github="demo/x"), "demo/y", None, dict(good, github=5), dict(good, subgroup=["chat"]), good])
        self.assertEqual(self.keys(), ["demo/library"])

    def test_a_portable_copy_keeps_the_folder_as_one_of_its_own(self):
        from swall import portable
        self.assertIn("folder", portable._FIELDS)


class OneClickTests(unittest.TestCase):
    def test_only_a_group_that_can_be_joined_with_write_access_in_a_private_repository(self):
        def groups(status):
            return dict(code="groups", groups=[dict(group=None, status=status), dict(group="chat", status="将加入")])

        for result, answer in ((dict(code="ready"), True), (dict(code="readonly"), False), (dict(code="no_bridge"), False),
                               (dict(code="already_added"), False), (dict(), False), (groups("将加入"), True),
                               (groups("只读加入"), False), (groups("已添加"), False)):
            for exposure in ("private", "public", "internal", "unknown", None):
                with self.subTest(result=result, exposure=exposure):
                    self.assertIs(discovery.one_click(dict(result, exposure=exposure)), answer and exposure == "private")


class WindowTests(SubgroupFixture):
    """Through the window's calls and a scan, with real Git repositories."""

    def setUp(self):
        super().setUp()
        # When TEMP lives inside the checkout, the fixture installation is still separate from b-work.
        self.enterContext(patch.object(workdirs, "groups", partial(workdirs.groups, root=self.b_config.parent)))
        self.work = self.folder / "b-work"
        self.work.mkdir()
        self.b_store.data.mkdir(parents=True, exist_ok=True)
        write_json(self.b_store.data / "settings.json", dict(default_workdir=str(self.work)))
        self.who = "bob"
        self.push = True
        self.private = True
        inner = self.gh.side_effect

        def gh(argv, *, timeout, tools=None):
            answer = inner(argv, timeout=timeout, tools=tools)
            if argv[1] == "api" and argv[2].casefold() == "repos/" + KEY.casefold():
                if self.private is not None:
                    return json.dumps(dict(json.loads(answer), private=self.private,
                                           visibility="private" if self.private else "public"))
            return answer

        self.gh.side_effect = gh

    def api(self):
        return webui.Api(read_json(self.b_config), self.b_store, config_path=self.b_config)

    def keys(self, api=None):
        return [item["key"] for item in (api or self.api()).client_discovered()["items"]]

    def test_found_in_a_folder_joined_with_one_click_and_found_again_when_left(self):
        self.who = "alice"
        self.make_group("chat")
        self.who = "bob"
        folder = bridge(self.work / "chat", KEY, "chat")
        api = self.api()
        self.assertEqual(self.keys(api), [])                                # not looked at yet
        answer = api.client_discovered(True)
        self.assertEqual((answer["ok"], answer["more"], answer["ignored"]), (True, False, []))
        self.assertEqual([(i["key"], i["folder"]) for i in answer["items"]], [(KEY, str(folder)), (CHAT, str(folder))])
        self.assertEqual(api.drawer_data()["discovered"], dict(items=answer["items"], more=False, ignored=[]))
        check = api.client_add_group_check(KEY, None, None, "chat")
        self.assertIs(check["one_click"], True)
        self.assertEqual(check["workdir_candidates"], [{"path": str(folder), "source": "default"}])
        with patch.object(api, "_reload_groups"):
            joined = api.client_add_group(KEY, None, True, check["branch"], check["status"], None, "chat")
        self.assertEqual((joined["code"], joined["workdir"]), ("joined", None))   # the folder is not taken as its workdir
        self.assertEqual(self.keys(), [KEY])
        self.assertIsNone(self.entry("bob", CHAT).get("workdir"))
        # Nothing of it was reviewed for the user: the group's first review is still to be made.
        self.assertIsNone(self.b_store.read()["repos"].get(CHAT, {}).get("approved_sha"))
        admin.remove_group(self.b_config, self.b_store, CHAT)
        self.assertEqual(self.keys(), [KEY, CHAT])

    def test_what_opens_the_panel_instead(self):
        # T36: public, internal, unknown and read-only are looked at first.
        self.assertIs(self.api().client_add_group_check(KEY)["one_click"], True)   # control
        self.push = False
        self.assertIs(self.api().client_add_group_check(KEY)["one_click"], False)
        self.push = True
        for private in (False, None):   # public; GitHub does not say
            self.private = private
            check = self.api().client_add_group_check(KEY)
            with self.subTest(exposure=check["exposure"]):
                self.assertEqual((check["exposure"], check["one_click"]),
                                 ("public" if private is False else "unknown", False))
        self.private = True
        admin.add_group(self.b_config, self.b_store, KEY)
        self.assertIs(self.api().client_add_group_check(KEY)["one_click"], False)   # added already

    def test_a_scan_notes_the_other_groups_of_the_repository(self):
        self.who = "alice"
        self.make_group("chat")
        self.make_group("side-proj")
        admin.add_group(self.b_config, self.b_store, KEY)
        state = self.scan_as("bob")
        self.assertEqual(state["repo_groups"], {KEY: [None, "chat", "side-proj"]})
        items = self.api().client_discovered()["items"]
        self.assertEqual([(i["key"], i["branch"], i["folder"]) for i in items], [(CHAT, "main", None), (SIDE, "main", None)])
        # One more group: the next scan sees the new commit. One gone: it is no longer there.
        self.who = "alice"
        self.make_group("extra")
        self.scan_as("bob")
        self.assertEqual(self.keys(), [CHAT, KEY + "/extra", SIDE])
        # A state written before the table was there: an unchanged group's scan fills it in once.
        with self.b_store.edit() as state:
            del state["repo_groups"]
        with patch.object(discovery, "note", wraps=discovery.note) as noted:
            self.scan_as("bob")
            self.assertEqual(self.keys(), [CHAT, KEY + "/extra", SIDE])
            self.scan_as("bob")
        self.assertEqual(noted.call_count, 1)
        admin.remove_group(self.b_config, self.b_store, KEY)
        self.assertEqual(self.b_store.read()["repo_groups"], {})   # its repository is no longer one of theirs
        self.assertEqual(self.keys(), [])

    def test_the_first_scan_of_a_day_looks_in_the_folders(self):
        bridge(self.work / "library", "demo/library")
        admin.add_group(self.b_config, self.b_store, KEY)
        with patch.object(discovery, "look", wraps=discovery.look) as looked:
            self.scan_as("bob")
            self.scan_as("bob")
        self.assertEqual(looked.call_count, 1)
        self.assertEqual(self.keys(), ["demo/library"])
        with patch.object(discovery, "daily", side_effect=OSError("x")) as failed:   # and no scan fails for it
            self.scan_as("bob")
        self.assertEqual(failed.call_count, 1)

    def test_ignoring_changes_the_list_at_once_and_joining_ends_it(self):
        bridge(self.work / "chat", KEY, "chat")
        bridge(self.work / "library", "demo/library")
        api = self.api()
        api.client_discovered(True)
        version = api._refresh_version
        self.assertEqual(api.client_discovery_ignore(KEY, True), dict(ok=True, item=KEY, ignored=True))
        self.assertEqual(api.client_discovery_ignore("demo/library", True)["ok"], True)
        drawn = api.drawer_data()
        self.assertEqual([i["key"] for i in drawn["discovered"]["items"]], [CHAT])
        self.assertGreater(api._refresh_version, version)
        ignored = api.client_discovered()["ignored"]
        self.assertEqual([row["key"] for row in ignored], [KEY, "demo/library"])
        self.assertEqual(api.client_discovery_ignore("demo/library", False)["ignored"], False)
        self.assertEqual(self.keys(api), [CHAT, "demo/library"])
        admin.add_group(self.b_config, self.b_store, KEY)   # joined by its link all the same
        self.assertEqual(prefs.load(self.b_store.data)["discovery_ignored"], {})
        admin.remove_group(self.b_config, self.b_store, KEY)
        self.assertEqual(self.keys(), [KEY, CHAT, "demo/library"])

    def test_what_the_window_refuses(self):
        api = self.api()
        for method, args in (("client_discovered", ("yes",)), ("client_discovery_ignore", (KEY, 1)),
                             ("client_discovery_ignore", (None, True)), ("client_discovery_ignore", ("a/b/c/d", True))):
            with self.subTest(method=method, args=args):
                self.assertIs(getattr(api, method)(*args)["ok"], False)
        for name in ("client_discovered", "client_discovery_ignore"):
            self.assertEqual(webui._METHODS.count(name), 1)


def load_tests(loader, standard_tests, pattern):
    """Only the tests defined in this module, not the ones its fixture classes inherit."""
    suite = unittest.TestSuite()
    for case in (FolderTests, ListTests, OneClickTests, WindowTests):
        suite.addTests(case(name) for name in sorted(vars(case)) if name.startswith("test_"))
    return suite


if __name__ == "__main__":
    unittest.main()
