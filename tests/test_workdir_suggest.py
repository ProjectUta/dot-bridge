"""Working folders suggested, never chosen for the user (swall.workdirs and the two window calls that list them).

Offline, in temporary folders with a made-up home folder: the real home folder and its .claude.json are never read.
Most clones here are folders with a hand-written .git/config, all the search reads; a few files and repositories
made by Git itself check that it reads them as Git does. The search starts no process, looks only in its three
places and no deeper, leaves out what linking would refuse, and stops at its limits. Joining fills in nothing: the
check lists what was found, and so does the working folder card.
"""
import contextlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from swall import i18n, webui, workdirs
from swall.state import read_json, write_json
from tests.test_groupadmin import KEY, GroupAdminFixture


def clone(folder, url="https://github.com/acme/chat.git"):
    """folder becomes a clone whose origin is url, as far as the search can tell: a .git/config."""
    (folder / ".git").mkdir(parents=True)
    (folder / ".git/config").write_text(
        '[core]\n\tbare = false\n[remote "origin"]\n\turl = %s\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n' % url,
        "utf-8")
    return folder


def link_folder(directory, target):
    """directory becomes a link to target: a junction on Windows, a symbolic link elsewhere."""
    if sys.platform == "win32":
        from _winapi import CreateJunction
        CreateJunction(str(target), str(directory))
    else:
        directory.symlink_to(target, target_is_directory=True)


def unlink_folder(directory):
    directory.unlink() if directory.is_symlink() else os.rmdir(directory)


# The attributes of a cloud drive's folder on Windows: a directory and a reparse point whose tag (a cloud file's)
# names no other place. Its content may be on this computer or not (RECALL_ON_DATA_ACCESS and the like).
CLOUD_TAG = 0x9000601A
RECALL = 0x400000


def marked(info, attributes=0, flags=0, tag=None):
    """What os.stat says, with these attributes (Windows) or flags (macOS) added: as a cloud drive's item says."""
    return SimpleNamespace(st_mode=info.st_mode, st_size=info.st_size,
                           st_reparse_tag=getattr(info, "st_reparse_tag", 0) if tag is None else tag,
                           st_file_attributes=getattr(info, "st_file_attributes", 0) | attributes,
                           st_flags=getattr(info, "st_flags", 0) | flags)


@contextlib.contextmanager
def not_here(*paths, attributes=RECALL, flags=0):
    """os.stat and os.lstat say the content of these files or folders is not on this computer."""
    names = {os.path.normcase(os.fspath(path)) for path in paths}
    real_stat, real_lstat = os.stat, os.lstat

    def mark(real):
        def call(path, *args, **kwargs):
            info = real(path, *args, **kwargs)
            if isinstance(path, (str, os.PathLike)) and os.path.normcase(os.fspath(path)) in names:
                return marked(info, attributes, flags)
            return info
        return call
    with patch.object(os, "stat", mark(real_stat)), patch.object(os, "lstat", mark(real_lstat)):
        yield


class CloudEntry:
    """A folder in a listing as a cloud drive lists it: a reparse point that is no link; attributes: its content
    is not here too."""

    def __init__(self, entry, attributes):
        self.entry, self.name, self.attributes = entry, entry.name, attributes

    def is_dir(self, follow_symlinks=True):
        return self.entry.is_dir(follow_symlinks=follow_symlinks)

    def stat(self, follow_symlinks=True):
        info = self.entry.stat(follow_symlinks=follow_symlinks)
        return marked(info, 0x400 | self.attributes, tag=CLOUD_TAG) if self.is_dir() else info


@contextlib.contextmanager
def listed_from_a_cloud_drive(attributes=0):
    scandir = os.scandir

    @contextlib.contextmanager
    def listing(path):
        with scandir(path) as entries:
            yield [CloudEntry(entry, attributes) for entry in entries]
    with patch.object(workdirs.os, "scandir", listing):
        yield


GIT = shutil.which("git")


def real_git(*args, cwd, nothing):
    """Git itself, run in cwd, without the user's or the system's configuration (nothing: a file that is not there)."""
    env = dict(os.environ, GIT_CONFIG_GLOBAL=str(nothing), GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    return subprocess.run([GIT, *args], cwd=cwd, env=env, capture_output=True, encoding="utf-8", errors="replace",
                          timeout=60)


class SearchFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name).resolve()
        self.home = self.top / "home"
        self.data = self.top / "install" / "data"
        self.root = self.top / "app" / "dot-bridge"
        self.default = self.top / "work"
        for folder in (self.home, self.data, self.root, self.default):
            folder.mkdir(parents=True)
        mac = patch.object(workdirs, "MAC", False)   # what a Mac adds, a test says itself
        mac.start()
        self.addCleanup(mac.stop)

    def find(self, repos=(), *, default=True, **options):
        options.setdefault("home", self.home)
        options.setdefault("root", self.root)
        return workdirs.candidates(KEY, list(repos), default=str(self.default) if default is True else default,
                                   data=self.data, **options)

    def paths(self, *args, **kwargs):
        return [row["path"] for row in self.find(*args, **kwargs)]

    def claude(self, *names, raw=None):
        """.claude.json in the made-up home: these folders opened in Claude Code, each with what it keeps about it."""
        if raw is None:
            raw = json.dumps({"numStartups": 3, "projects": {
                name: {"allowedTools": [], "history": [{"display": "a prompt"}]} for name in names}}).encode()
        (self.home / ".claude.json").write_bytes(raw)

    @staticmethod
    def group(key, workdir=None, path=None):
        return dict(key=key, github=key, path=str(path) if path else "data/groups/x/repo",
                    workdir=str(workdir) if workdir else None, me="ann", branch="main", scope="bridge")


class PlacesTests(SearchFixture):
    def test_each_place_in_its_order_and_where_each_was_found(self):
        mine = clone(self.default / "chat-a", "git@github.com:ACME/Chat.git")   # any case, SSH or HTTPS
        clone(self.default / "other", "https://github.com/demo/other.git")
        (self.default / "plain").mkdir()
        opened = clone(self.top / "elsewhere" / "chat-b", "https://github.com/acme/chat")
        in_a_value = clone(self.top / "elsewhere" / "chat-v")
        side = clone(self.top / "side" / "proj", "https://github.com/demo/proj.git")
        beside = clone(self.top / "side" / "chat-c")
        # Claude Code writes Windows paths with forward slashes; names that are no folder here are passed over.
        self.claude(str(self.top / "missing"), "relative/chat", str(opened).replace("\\", "/"))
        settings = json.loads((self.home / ".claude.json").read_text("utf-8"))
        settings["projects"][str(self.top / "missing")]["note"] = str(in_a_value)   # what it keeps is not looked at
        (self.home / ".claude.json").write_text(json.dumps(settings), "utf-8")
        found = self.find([self.group("demo/proj", side)])
        self.assertEqual(found, [{"path": str(mine), "source": "default"},
                                 {"path": str(opened), "source": "claude"},
                                 {"path": str(beside), "source": "sibling"}])
        self.assertEqual(workdirs.SOURCES, ("default", "claude", "sibling"))

    def test_only_one_level_down_and_no_links_in_a_folder(self):
        clone(self.default / "projects" / "chat")          # two levels down: not looked at
        elsewhere = clone(self.top / "elsewhere" / "chat")
        inside, chosen = self.default / "linked", self.top / "chosen"
        link_folder(inside, elsewhere)                     # a junction or link in the folder: passed over
        link_folder(chosen, elsewhere)
        try:
            self.assertEqual(self.find(), [])
            # The default folder itself is used even when it is a link: the user chose it.
            self.assertEqual(self.find(default=str(chosen)), [{"path": str(elsewhere), "source": "default"}])
        finally:
            unlink_folder(inside)
            unlink_folder(chosen)
        self.assertEqual(sorted(p.name for p in elsewhere.iterdir()), [".git"])

    def test_the_groups_folder_where_dot_bridges_work_folder_keeps_it(self):
        # owner/name in the default folder: looked at right after the folder itself, before the folders directly in
        # it; any other folder two levels down is not.
        first = clone(self.default / "a-chat")
        owner, name = KEY.split("/")
        nested = clone(self.default / owner / name)
        clone(self.default / "other" / name)
        self.assertEqual(self.find(), [{"path": str(nested), "source": "default"},
                                       {"path": str(first), "source": "default"}])
        # The owner folder's content is not on this device (a cloud drive's placeholder): nothing in it is looked at.
        with not_here(self.default / owner):
            self.assertEqual(self.paths(), [str(first)])
        # A link or junction on the way is not followed, as in the folders directly in the default folder.
        shutil.rmtree(nested)
        elsewhere = clone(self.top / "elsewhere" / name)
        link_folder(nested, elsewhere)
        try:
            self.assertEqual(self.paths(), [str(first)])
        finally:
            unlink_folder(nested)
        self.assertEqual(sorted(p.name for p in elsewhere.iterdir()), [".git"])

    def test_the_same_folder_is_listed_once(self):
        mine = clone(self.default / "Chat")
        spelled = str(mine).replace("\\", "/")
        self.claude(spelled.swapcase() if os.name == "nt" else spelled, str(mine))
        self.assertEqual(self.find(), [{"path": str(mine), "source": "default"}])

    def test_at_most_five_by_name(self):
        for name in ("c7", "c3", "c1", "c6", "c2", "c5", "c4"):
            clone(self.default / name)
        self.assertEqual(workdirs.RESULTS, 5)
        self.assertEqual(self.paths(), [str(self.default / name) for name in ("c1", "c2", "c3", "c4", "c5")])

    def test_the_origin_must_name_the_group_as_a_link_does_when_joining(self):
        # One slash at the end is the same repository (groupadmin.github_repo), so are the ssh:// form and the host in
        # any case; more path, or two slashes, is none, nor a host that only Unicode's case rules make github.com.
        good = ("https://github.com/acme/chat", "https://github.com/Acme/chat.git", "git@github.com:acme/chat.git",
                "git@github.com:acme/chat", "https://github.com/acme/chat/", "ssh://git@github.com/acme/chat.git",
                "HTTPS://GitHub.com/acme/chat", "git@GITHUB.COM:acme/chat/")
        bad = ("https://github.com/acme/chat-extra", "https://gitlab.com/acme/chat", "file:///srv/acme/chat",
               "https://user@github.com/acme/chat", "https://github.com/acme/chat.git.git", "acme/chat",
               "https://github.com/acme/chat//", "https://github.com/acme/chat/extra",
               "ssh://git@github.com/acme/chat/extra", "ssh://github.com/acme/chat",
               "https://g\u0130thub.com/acme/chat")
        for index, url in enumerate(good + bad):
            clone(self.default / ("r%02d" % index), url)
        with patch.object(workdirs, "RESULTS", 20):
            self.assertEqual(self.paths(), [str(self.default / ("r%02d" % i)) for i in range(len(good))])

    def test_without_the_places_nothing_is_found(self):
        clone(self.default / "chat")
        self.assertEqual(self.find(default=None), [])
        self.assertEqual(self.find(default=""), [])
        self.assertEqual(self.find(default="relative/work"), [])
        self.assertEqual(self.find(default=str(self.top / "missing")), [])
        self.assertEqual(workdirs.candidates(None, [], default=str(self.default), data=self.data, home=self.home,
                                             root=self.root), [])


class RefusedTests(SearchFixture):
    """Each folder that linking refuses is left out, one rule at a time; the same folder is found without it."""

    def test_the_groups_own_folder_and_the_other_groups_folders(self):
        linked = clone(self.default / "chat-linked")
        spare = clone(self.default / "chat-spare")
        # The card: the folder the group has now is not offered again, the others are.
        own = self.group(KEY, linked)
        self.assertEqual(self.paths([own], current=own), [str(spare)])
        self.assertEqual(self.paths([]), [str(linked), str(spare)])
        # Nor the group's own clone (chosen when joining, it may be anywhere), nor while joining the folder chosen
        # for it, or a folder around that.
        own = self.group(KEY, None, path=spare)
        self.assertEqual(self.paths([own], current=own), [str(linked)])
        for chosen in (spare, spare / "sub"):
            with self.subTest(clone=chosen):
                self.assertEqual(self.paths([], clone=str(chosen)), [str(linked)])
        self.assertEqual(self.paths([], clone=str(self.top / "elsewhere")), [str(linked), str(spare)])
        # Another group's working folder, a folder in it, a folder around it, its clone.
        for name, other in (("its folder", self.group("demo/x", linked)),
                            ("a folder around", self.group("demo/x", linked / "sub")),
                            ("a folder in it", self.group("demo/x", self.default)),
                            ("its clone", self.group("demo/x", None, path=linked))):
            with self.subTest(name):
                self.assertNotIn(str(linked), self.paths([other]))
        # A legacy entry with a relative or odd folder breaks nothing.
        self.assertEqual(self.paths([dict(name="legacy", path="x", workdir=3), "not an entry"]),
                         [str(linked), str(spare)])

    def test_dot_bridge_its_data_the_home_folder_and_a_drive(self):
        in_data = clone(self.data / "groups" / "abc" / "repo")
        in_app = clone(self.root / "clone")
        around_app = clone(self.root.parent)
        clone(self.home)
        cases = (("the data folder", in_data), ("in the installation", in_app),
                 ("around the installation", around_app), ("the home folder", self.home))
        other_home = self.top / "other-home"
        other_home.mkdir()
        for name, folder in cases:
            with self.subTest(name):
                self.claude(str(folder))
                self.assertEqual(self.find(default=None), [])
                # Control: where nothing refuses it, the same folder is found.
                shutil.copy(self.home / ".claude.json", other_home / ".claude.json")
                elsewhere = self.top / "other-place"
                self.assertEqual(workdirs.candidates(KEY, [], data=elsewhere / "data", home=other_home,
                                                     root=elsewhere / "app"),
                                 [{"path": str(folder), "source": "claude"}])
        # The installation's work folder is where working folders may be (Dot Bridge's default working folder).
        in_work = clone(self.root / "work" / "chat")
        self.claude(str(in_work))
        self.assertEqual(self.find(default=None), [{"path": str(in_work), "source": "claude"}])
        # The root of a drive by itself (here nothing else refuses it), and a folder on it.
        search = workdirs._Search(KEY, [], None, None, self.data, self.home, self.root, 0, 1, time.monotonic)
        search.refused, search.home_path = [], self.home
        self.assertTrue(search.refuses(Path(self.top.anchor)))
        self.assertFalse(search.refuses(self.top / "elsewhere"))
        search.refused, search.root_path = [self.data], self.root
        self.assertFalse(search.refuses(self.top / "elsewhere"))
        for folder, refused in ((self.root, True), (self.root.parent, True), (self.root / "x", True),
                                (self.root / "work", False), (self.root / "work" / "x", False)):
            with self.subTest(folder=folder):
                self.assertEqual(search.refuses(folder), refused)


    def test_a_folder_claude_opened_inside_a_clone_stands_for_the_clone(self):
        mine = clone(self.top / "elsewhere" / "chat")
        inner = mine / "docs" / "notes"
        inner.mkdir(parents=True)
        other = clone(mine / "vendor" / "lib", "https://github.com/demo/lib.git")   # a repository of its own inside
        (other / "src").mkdir()
        plain = self.top / "elsewhere" / "plain" / "src"
        plain.mkdir(parents=True)
        self.claude(str(plain), str(other / "src"), str(inner), str(mine / "docs"))
        self.assertEqual(self.find(default=None), [{"path": str(mine), "source": "claude"}])
        self.claude(str(plain), str(other / "src"))
        self.assertEqual(self.find(default=None), [])
        # A home folder kept in Git is not looked at from the folders in it.
        clone(self.home)
        (self.home / "code").mkdir()
        self.claude(str(self.home / "code"))
        self.assertEqual(self.find(default=None), [])
        # Each folder on the way counts.
        deep = mine / Path(*"abcdefghijklmnopqrstuvwxyz")
        deep.mkdir(parents=True)
        self.claude(str(deep))
        self.assertEqual(self.paths(default=None, entries=20), [])
        self.assertEqual(self.paths(default=None, entries=60), [str(mine)])
        with patch.object(workdirs, "MAC", True):   # up from a folder in Documents: not looked at there
            guarded = clone(self.home / "Documents" / "chat") / "src"
            guarded.mkdir()
            self.claude(str(guarded))
            self.assertEqual(self.paths(default=None), [])


class LimitTests(SearchFixture):
    def test_the_look_stops_after_so_many_entries(self):
        for i in range(30):
            (self.default / ("a%02d" % i)).mkdir()
        last = clone(self.default / "zz-chat")
        self.assertEqual(self.paths(entries=40), [])
        self.assertEqual(self.paths(entries=100), [str(last)])
        self.assertEqual(workdirs.ENTRIES, 4000)
        # Project names count too, once each, the last ones in the file first: those opened lately are not the ones
        # the limit leaves out.
        opened = clone(self.top / "elsewhere" / "chat")
        names = [str(self.top / ("p%02d" % i)) for i in range(50)]
        self.claude(str(opened), *names)
        self.assertEqual(self.paths(default=None, entries=40), [])
        self.assertEqual(self.paths(default=None, entries=60), [str(opened)])
        self.claude(*names, str(opened))
        self.assertEqual(self.paths(default=None, entries=10), [str(opened)])

    def test_the_look_stops_after_its_time(self):
        for i in range(10):
            (self.default / ("a%02d" % i)).mkdir()
        last = clone(self.default / "zz-chat")
        ticks = iter(range(10 ** 6))
        self.assertEqual(self.paths(seconds=5, clock=lambda: next(ticks)), [])
        self.assertEqual(self.paths(seconds=5, clock=lambda: 0), [str(last)])
        self.assertEqual(workdirs.SECONDS, 1.0)

    def test_a_place_that_does_not_answer_costs_about_the_time_limit(self):
        first = clone(self.default)
        clone(self.default / "chat")
        held = threading.Event()
        scandir = os.scandir

        def hang(path):
            held.wait(10)
            return scandir(path)

        started = time.monotonic()
        with patch.object(workdirs.os, "scandir", side_effect=hang):
            found = self.paths(seconds=0.2)
            spent = time.monotonic() - started
            held.set()
            for thread in threading.enumerate():
                if thread.name == "workdir-suggestions":
                    thread.join(10)
        self.assertEqual(found, [str(first)])   # what was found until then
        self.assertLess(spent, 2)


class ProcessTests(SearchFixture):
    def test_no_process_is_started(self):
        mine = clone(self.default / "chat-a")
        opened = clone(self.top / "elsewhere" / "chat-b")
        self.claude(str(opened))
        side = clone(self.top / "side" / "proj", "https://github.com/demo/proj.git")
        beside = clone(self.top / "side" / "chat-c")
        with patch.object(subprocess.Popen, "__init__", side_effect=AssertionError("a process")) as started, \
                patch.object(os, "system", side_effect=AssertionError("a process")) as system:
            found = self.paths([self.group("demo/proj", side)])
        self.assertEqual(found, [str(mine), str(opened), str(beside)])
        self.assertEqual((started.call_count, system.call_count), (0, 0))


class ClaudeFileTests(SearchFixture):
    def test_only_the_project_names_of_a_readable_object(self):
        opened = clone(self.top / "elsewhere" / "chat")
        good = json.dumps({"projects": {str(opened): {}}}).encode()
        for name, raw in (("not JSON", b"{\"projects\": {"), ("a list", b"[]"),
                          ("projects a list", json.dumps({"projects": [str(opened)]}).encode()),
                          ("the name in a value", json.dumps({"projects": {"x": str(opened)}}).encode()),
                          ("not UTF-8", good.replace(b"{}", b"{\"k\": \"\xff\"}"))):
            with self.subTest(name):
                self.claude(raw=raw)
                self.assertEqual(self.find(default=None), [])
        self.claude(raw=b"\xef\xbb\xbf" + good)   # a byte order mark is fine
        self.assertEqual(self.paths(default=None), [str(opened)])
        # Too large: not even opened. Control: the same file within the limit is.
        self.claude(raw=good)
        with patch.object(workdirs, "CLAUDE_JSON", len(good) - 1), \
                patch.object(workdirs, "open", create=True, wraps=open) as reads:
            self.assertEqual(self.paths(default=None), [])
        self.assertEqual(reads.call_count, 0)
        with patch.object(workdirs, "CLAUDE_JSON", len(good)), \
                patch.object(workdirs, "open", create=True, wraps=open) as reads:
            self.assertEqual(self.paths(default=None), [str(opened)])
        self.assertGreater(reads.call_count, 0)
        self.assertEqual(workdirs.CLAUDE_JSON, 64 * 1024 * 1024)
        (self.home / ".claude.json").unlink()
        (self.home / ".claude.json").mkdir()   # not a file
        self.assertEqual(self.paths(default=None), [])

    @unittest.skipUnless(os.name == "nt", "Windows drives")
    def test_a_folder_on_another_computer_is_not_looked_at(self):
        mine = clone(self.default / "chat-a")
        opened = clone(self.top / "elsewhere" / "chat")
        self.claude("\\\\server\\share\\chat", "//server/share/chat", str(opened))
        self.assertEqual(self.paths(), [str(mine), str(opened)])
        drive = self.top.drive.upper()
        with patch.object(workdirs, "_drive_type", side_effect=lambda d: 4 if d == drive else 3) as kind:
            # A network drive: only the folders Claude Code opened there are passed over, not the default folder.
            self.assertEqual(self.paths(), [str(mine)])
        kind.assert_called_with(drive)
        search = workdirs._Search(KEY, [], None, None, self.data, self.home, self.root, 0, 1, time.monotonic)
        for name, remote in (("\\\\server\\share\\x", True), ("\\\\?\\UNC\\server\\share\\x", True),
                             ("\\\\?\\" + str(opened), False), (str(opened), False)):
            with self.subTest(name):
                self.assertEqual(search.remote(Path(name)), remote)

    def test_one_read_at_a_time_and_only_the_names_are_kept(self):
        opened = clone(self.top / "elsewhere" / "chat")
        self.claude(str(opened))
        # Another look is reading .claude.json: this one does without it rather than read it again meanwhile.
        with workdirs._CLAUDE_LOCK:
            self.assertEqual(self.find(default=None), [])
        self.assertEqual(self.paths(default=None), [str(opened)])
        self.assertFalse(workdirs._CLAUDE_LOCK.locked())
        # What the file keeps about each folder is dropped as it is read.
        raw = '{"projects": {"/a": {"history": [{"display": "x"}], "n": 1}}, "userID": "u", "oauth": {"k": "v"}}'
        self.assertEqual(json.loads(raw, object_pairs_hook=workdirs._projects_only),
                         {"projects": {"/a": None}, "userID": None, "oauth": None})

    def test_a_home_folder_that_cannot_be_found_gives_none(self):
        clone(self.default / "chat")
        with patch.object(Path, "home", side_effect=RuntimeError("no home")), patch.object(workdirs, "HOME", None):
            self.assertEqual(workdirs.candidates(KEY, [], default=str(self.default), data=self.data, root=self.root), [])

    def test_on_a_mac_the_guarded_folders_wait_until_the_user_has_given_one(self):
        documents = clone(self.home / "Documents" / "chat")
        opened = clone(self.top / "elsewhere" / "chat")
        self.claude(str(opened), str(documents))
        self.assertEqual(self.paths(default=None), [str(documents), str(opened)])   # not on a Mac
        with patch.object(workdirs, "MAC", True):
            self.assertEqual(self.paths(default=None), [str(opened)])
            # The default folder is in Documents: the user has given that folder already.
            self.default = self.home / "Documents" / "work"
            self.default.mkdir()
            self.assertEqual(self.paths(), [str(documents), str(opened)])
        # Next to another group's folder in the home folder: Documents is one of the guarded folders too.
        (self.home / ".claude.json").unlink()
        side = clone(self.home / "proj", "https://github.com/demo/proj.git")
        clone(self.home / "Desktop")
        beside = clone(self.home / "code-chat")
        other = [self.group("demo/proj", side)]
        self.assertEqual(self.paths(other, default=None), [str(beside), str(self.home / "Desktop")])
        with patch.object(workdirs, "MAC", True):
            self.assertEqual(self.paths(other, default=None), [str(beside)])
        search = workdirs._Search(KEY, [], None, None, self.data, self.home, self.root, 0, 1, time.monotonic)
        self.assertEqual(search.guarded_top(Path("/Volumes/disk/chat")), Path("/Volumes/disk"))
        self.assertEqual(search.guarded_top(self.home / "Library" / "x"), self.home / "Library")
        self.assertIsNone(search.guarded_top(self.home / "code" / "chat"))

    def test_on_a_mac_a_link_on_the_way_to_a_folder_claude_opened_is_not_followed(self):
        # A folder opened through a link that leads into Documents: following it would look there.
        documents = clone(self.home / "Documents" / "chat")
        opened = clone(self.top / "elsewhere" / "chat")
        through = self.top / "through"
        link_folder(through, self.home / "Documents")
        try:
            self.claude(str(opened), str(through / "chat"))
            self.assertEqual(self.paths(default=None), [str(documents), str(opened)])   # not on a Mac
            with patch.object(workdirs, "MAC", True):
                self.assertEqual(self.paths(default=None), [str(opened)])
        finally:
            unlink_folder(through)


class HereTests(SearchFixture):
    """A cloud drive's folders are folders like any other, but nothing whose content is elsewhere is fetched."""

    def test_a_cloud_drives_folders_are_looked_at_unless_their_content_is_elsewhere(self):
        # Only a junction or a symbolic link is a link: a cloud drive's reparse point names no other place.
        def info(tag, mode=stat.S_IFDIR):
            return SimpleNamespace(st_mode=mode, st_file_attributes=0x10 | 0x400, st_reparse_tag=tag)
        self.assertEqual([workdirs._link(info(tag)) for tag in (CLOUD_TAG, 0xA0000003, 0xA000000C, 0)],
                         [False, True, True, False])
        self.assertTrue(workdirs._link(info(0, stat.S_IFLNK)))
        # Listed as a cloud drive lists its folders, their content here: the folders in the default folder and those
        # next to another group's are looked at.
        mine = clone(self.default / "chat-a")
        side = clone(self.top / "side" / "proj", "https://github.com/demo/proj.git")
        beside = clone(self.top / "side" / "chat-c")
        others = [self.group("demo/proj", side)]
        with listed_from_a_cloud_drive():
            self.assertEqual(self.paths(others), [str(mine), str(beside)])
        # Their content elsewhere, as the listing says: not even opened (only the default folder itself is).
        with listed_from_a_cloud_drive(RECALL), \
                patch.object(workdirs, "git_config_path", wraps=workdirs.git_config_path) as looked:
            self.assertEqual(self.paths(others), [])
        self.assertEqual([call.args[0] for call in looked.call_args_list], [self.default])

    def test_nothing_is_fetched_in_any_place(self):
        # The folder, its .git, the configuration, .claude.json: each is passed over when its content is elsewhere.
        opened = clone(self.top / "elsewhere" / "chat")
        self.claude(str(opened))
        for name, path in (("the folder", opened), (".git", opened / ".git"),
                           ("the configuration", opened / ".git" / "config"),
                           (".claude.json", self.home / ".claude.json")):
            for attribute in (0x1000, 0x40000, RECALL):   # offline, recall on open, recall on data access
                with self.subTest(name, attribute=hex(attribute)), not_here(path, attributes=attribute):
                    self.assertEqual(self.paths(default=None), [])
        self.assertEqual(self.paths(default=None), [str(opened)])
        # The default folder itself the same way.
        mine = clone(self.default)
        with not_here(mine):
            self.assertEqual(self.paths(), [str(opened)])
        # macOS says so with a flag of its own.
        with not_here(opened / ".git" / "config", attributes=0, flags=workdirs.MAC_DATALESS):
            self.assertEqual(self.paths(default=None), [str(opened)])
            with patch.object(workdirs, "MAC", True):
                self.assertEqual(self.paths(default=None), [])


class GitFilesTests(unittest.TestCase):
    CONFIGS = {
        "plain": '[remote "origin"]\n\turl = https://github.com/acme/chat.git\n',
        "spaced and commented": '  [remote "origin"]  # the remote\n  URL =   https://github.com/acme/chat  ; there\n',
        "quoted": '[remote "origin"]\n\turl = "https://github.com/acme/chat"\n',
        "escaped quote": '[remote "origin"]\n\turl = "https://github.com/acme/\\"chat"\n',
        "continued": '[remote "origin"]\n\turl = https://github.com/\\\nacme/chat\n',
        "last wins": '[remote "origin"]\n\turl = https://github.com/acme/one\n[remote "origin"]\n\turl = '
                     'https://github.com/acme/two\n',
        "legacy section": '[Remote.Origin]\n\turl = https://github.com/acme/chat\n',
        "section any case": '[REMOTE "origin"]\n\tUrl = https://github.com/acme/chat\n',
        "subsection keeps its case": '[remote "Origin"]\n\turl = https://github.com/acme/chat\n',
        "another remote": '[remote "upstream"]\n\turl = https://github.com/acme/chat\n',
        "CRLF": '[remote "origin"]\r\n\turl = https://github.com/acme/chat\r\n',
        "same line": '[remote "origin"] url = https://github.com/acme/chat\n',
        "include not followed": '[include]\n\tpath = other\n[remote "origin"]\n\tfetch = x\n',
        "bad line": '[remote "origin"]\n\turl = https://github.com/acme/chat\n=oops\n',
        "open quote": '[remote "origin"]\n\turl = "https://github.com/acme/chat\n',
        "unknown escape": '[remote "origin"]\n\turl = https://github.com/acme\\q/chat\n',
        "no value": '[remote "origin"]\n\turl\n',
        "empty": '',
    }

    def test_origin_is_read_as_git_reads_it(self):
        expected = {"plain": "https://github.com/acme/chat.git", "spaced and commented": "https://github.com/acme/chat",
                    "quoted": "https://github.com/acme/chat", "escaped quote": 'https://github.com/acme/"chat',
                    "continued": "https://github.com/acme/chat", "last wins": "https://github.com/acme/two",
                    "legacy section": "https://github.com/acme/chat",
                    "section any case": "https://github.com/acme/chat", "CRLF": "https://github.com/acme/chat",
                    "same line": "https://github.com/acme/chat"}
        for name, text in self.CONFIGS.items():
            with self.subTest(name):
                self.assertEqual(workdirs.origin_url(text), expected.get(name))

    @unittest.skipUnless(GIT, "Git")
    def test_git_itself_reads_the_same(self):
        with tempfile.TemporaryDirectory() as temp:
            for index, (name, text) in enumerate(self.CONFIGS.items()):
                path = Path(temp) / ("c%02d" % index)
                path.write_bytes(text.encode("utf-8"))
                result = real_git("config", "--file", str(path), "--get", "remote.origin.url", cwd=temp,
                                  nothing=Path(temp) / "none")
                git = result.stdout[:-1] if result.returncode == 0 and result.stdout[:-1] else None
                with self.subTest(name, git=git):
                    self.assertEqual(workdirs.origin_url(text), git)

    def test_the_configuration_of_a_work_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            top = Path(temp)
            self.assertIsNone(workdirs.git_config_path(top))
            (top / ".git").mkdir()
            self.assertEqual(workdirs.git_config_path(top), top / ".git" / "config")
            # A submodule or a separate Git folder: "gitdir:" relative to the folder, or absolute.
            sub = top / "sub"
            sub.mkdir()
            (sub / ".git").write_text("gitdir: ../.git/modules/sub\n", "utf-8")
            self.assertEqual(workdirs.git_config_path(sub), sub / "../.git/modules/sub" / "config")
            (sub / ".git").write_text("gitdir: %s\r\n" % (top / "elsewhere.git"), "utf-8")
            self.assertEqual(workdirs.git_config_path(sub), top / "elsewhere.git" / "config")
            # A linked work tree: its own Git folder names the shared one in commondir.
            worktree = top / ".git" / "worktrees" / "wt"
            worktree.mkdir(parents=True)
            (worktree / "commondir").write_text("../..\n", "utf-8")
            (sub / ".git").write_text("gitdir: %s\n" % worktree, "utf-8")
            self.assertEqual(workdirs.git_config_path(sub), worktree / "../.." / "config")
            for text in ("gitdir:", "gitdir: \n", "not a gitdir line", "gitdir: a\nb\n", "x" * 5000):
                with self.subTest(text=text[:20]):
                    (sub / ".git").write_text(text, "utf-8")
                    self.assertIsNone(workdirs.git_config_path(sub))

    @unittest.skipUnless(GIT, "Git")
    def test_a_linked_work_tree_made_by_git(self):
        with tempfile.TemporaryDirectory() as temp:
            main, tree, nothing = Path(temp) / "main", Path(temp) / "tree", Path(temp) / "none"
            self.assertEqual(real_git("init", "-q", str(main), cwd=temp, nothing=nothing).returncode, 0)
            for args in (("remote", "add", "origin", "git@github.com:acme/chat.git"),
                         ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-q",
                          "--allow-empty", "-m", "start"),
                         ("worktree", "add", "-q", str(tree))):
                self.assertEqual(real_git(*args, cwd=main, nothing=nothing).returncode, 0, args)
            config = workdirs.git_config_path(tree)
            self.assertEqual(config.resolve(), (main / ".git" / "config").resolve())
            said = real_git("config", "--get", "remote.origin.url", cwd=tree, nothing=nothing).stdout.strip()
            self.assertEqual(workdirs.origin_url(config.read_text("utf-8")), said)
            self.assertEqual(said, "git@github.com:acme/chat.git")


class WindowTests(GroupAdminFixture):
    """The check before joining and the working folder card, through the window's API."""

    def setUp(self):
        super().setUp()
        write_json(self.store.data / "settings.json", dict(ai_backend="none", ai_config_backend=None))

    def api(self):
        return webui.Api(read_json(self.config), self.store, config_path=self.config)

    def prefer(self, **values):
        path = self.store.data / "settings.json"
        write_json(path, dict(read_json(path, {}), **values))

    def test_the_check_fills_in_nothing_and_lists_what_it_found(self):
        work = self.work.repo.resolve()
        self.prefer(default_workdir=str(work))
        api = self.api()
        result = api.client_add_group_check(KEY)
        self.assertEqual((result["status"], result["workdir"]), ("将加入", None))
        self.assertEqual(result["workdir_candidates"], [{"path": str(work), "source": "default"}])
        # The folders in the default folder too; a clone of another repository is not one.
        self.work.run("remote", "set-url", "origin", "https://github.com/other/project")
        self.prefer(default_workdir=str(self.folder))
        nested = clone(self.folder / "nested-chat")
        self.assertEqual(api.client_add_group_check(KEY)["workdir_candidates"],
                         [{"path": str(nested.resolve()), "source": "default"}])
        # Joined, the check says so and lists nothing.
        self.assertEqual(api.client_add_group(KEY, None, True)["status"], "已加入")
        result = api.client_add_group_check(KEY)
        self.assertEqual(result["status"], "已添加")
        self.assertNotIn("workdir_candidates", result)

    def test_without_a_default_folder_the_work_folder_is_looked_at(self):
        # None set: the installation's work folder (what the preferences show), where the group has owner/name.
        nested = clone(self.config.parent.joinpath("work", *KEY.split("/")))
        self.assertEqual(self.api().client_add_group_check(KEY)["workdir_candidates"],
                         [{"path": str(nested.resolve()), "source": "default"}])

    def test_a_repository_without_a_bridge_lists_them_for_creating_one(self):
        self.publish(".bridge/PROTOCOL.md", None)
        self.prefer(default_workdir=str(self.work.repo))
        result = self.api().client_add_group_check(KEY)
        self.assertEqual((result["status"], result["workdir_candidates"]),
                         ("no_bridge", [{"path": str(self.work.repo.resolve()), "source": "default"}]))

    def test_the_card_lists_the_other_clones_not_the_linked_one(self):
        self.add()
        work = self.work.repo.resolve()
        spare = clone(self.folder / "spare-chat").resolve()
        self.prefer(default_workdir=str(self.folder))
        api = self.api()
        self.assertEqual(api.client_workdir_candidates(KEY),
                         dict(ok=True, group=KEY, candidates=[{"path": str(spare), "source": "default"},
                                                              {"path": str(work), "source": "default"}],
                              session_hooks=False, running_hooks=False))   # the analysis backend is not Claude
                                                                           # here (hooks.wanted)
        self.assertTrue(api.client_link_workdir(KEY, str(work))["ok"])
        self.assertEqual(api.client_workdir_candidates(KEY)["candidates"],
                         [{"path": str(spare), "source": "default"}])
        before = (self.config.read_bytes(), sorted(p.name for p in self.folder.iterdir()))
        api.client_workdir_candidates(KEY)
        self.assertEqual((self.config.read_bytes(), sorted(p.name for p in self.folder.iterdir())), before)
        for group in ("demo/none", None, 3):
            with self.subTest(group=group):
                result = api.client_workdir_candidates(group)
                self.assertEqual((result["ok"], result["error"]), (False, i18n.t("missing_repo", "zh")))

    def test_a_group_without_a_repository_has_none(self):
        config = read_json(self.config)
        config["repos"].append(dict(name="legacy", path=str(self.work.repo), me="bob", branch="main"))
        write_json(self.config, config)
        clone(self.folder / "legacy")
        self.prefer(default_workdir=str(self.folder))
        self.assertEqual(self.api().client_workdir_candidates("legacy"),
                         dict(ok=True, group="legacy", candidates=[], session_hooks=False, running_hooks=False))

    def test_the_window_has_the_call(self):
        self.assertEqual(webui._METHODS.count("client_workdir_candidates"), 1)


def load_tests(loader, standard_tests, pattern):
    """Only the tests defined in this module, not the ones its fixture classes inherit."""
    suite = unittest.TestSuite()
    for case in (PlacesTests, RefusedTests, LimitTests, ProcessTests, ClaudeFileTests, HereTests, GitFilesTests,
                 WindowTests):
        suite.addTests(case(name) for name in sorted(vars(case)) if name.startswith("test_"))
    return suite


if __name__ == "__main__":
    unittest.main()
