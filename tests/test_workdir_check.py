"""One check of a working folder (groupadmin.check_workdir), wherever one is given: joining, creating a bridge, linking
from the window and the command line, a device card's folder, and without Git the folder of a handoff. The folders that
are suggested go by the same rules; the setup wizard's default working folder may be any folder (check_default_workdir).
WORKDIR_REFUSED is the only place that names why a folder is refused, in three languages.
"""
import ast
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from swall import device_project, groupadmin, handoff, i18n, project_archive, workdirs
from swall.gitio import Git
from swall.state import read_json, write_json
from tests.test_groupadmin import KEY
from tests.test_workdir_link import WorkdirFixture

ROOT = Path(__file__).resolve().parents[1]
LANGS = ("zh", "en", "ja")
FOLDER_CODES = {"workdir_invalid", "workdir_overlap", "workdir_mismatch", "workdir_too_broad",
                "workdir_repo_conflict", "workdir_me_conflict"}
SENTENCES = [words for _, words in groupadmin.WORKDIR_REFUSED.values()]


def sentences_in(source):
    """The sentences of WORKDIR_REFUSED a module writes out, alone or in a longer text."""
    return [words for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Constant) and isinstance(node.value, str)
            for words in SENTENCES if words in node.value]


def names_of_folder_codes(source):
    """The lines of a module that name a code of WORKDIR_REFUSED as an error's (i18n.coded's second argument)."""
    return [node.lineno for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) == "coded"
            and len(node.args) == 2 and isinstance(node.args[1], ast.Constant) and node.args[1].value in FOLDER_CODES]


# The root of a drive, told by hand: "x.parent == x". Allowed only where it is not about a working folder.
DRIVE_ROOT = re.compile(r"\b([\w.]+)\.parent == \1\b(?!\.)")
DRIVE_ROOT_ALLOWED = {"swall/groupadmin.py": 1,    # misplaced: the one check
                      "swall/maintenance.py": 1}   # the installation that is about to be removed


class OneCheckTests(WorkdirFixture):
    def refusal(self, call, *args, **kw):
        with self.assertRaises(ValueError) as caught:
            call(*args, **kw)
        return caught.exception.ui_code, str(caught.exception)

    def test_the_check_with_git_without_and_with_the_other_folders(self):
        check, why = groupadmin.check_workdir, groupadmin.WORKDIR_REFUSED
        work, plain = self.work.repo.resolve(), self.folder.resolve() / "plain"
        (plain / "inner").mkdir(parents=True)
        self.assertEqual(check(str(work), KEY), work)
        self.assertEqual(check(work), work)                    # of any repository
        self.assertEqual(check(str(plain), offline=True), plain)
        self.assertEqual(self.refusal(check, plain), why["root"])
        self.assertEqual(self.refusal(check, work, "demo/proj"), why["origin"])
        for value, reason in (("", "root"), (None, "root"), (3, "root"), (plain / "gone", "missing"),
                              (work / "project.txt", "missing"), (Path.home(), "wide"), (work.anchor, "wide"),
                              (groupadmin.ROOT / "swall", "install"), (groupadmin.ROOT, "install")):
            for offline in (False, True):
                with self.subTest(value=value, offline=offline):
                    self.assertEqual(self.refusal(check, value, KEY, offline=offline), why[reason])
        clone = groupadmin.clone_path(self.store, KEY)
        mine = dict(path=str(clone), workdir=str(plain))
        used = dict(path=str(self.folder / "x"), workdir=str(plain))
        inside = dict(path=str(self.folder / "x"), workdir=str(plain / "inner"))
        for folder, repos, current, reason in (
                (work, [used], None, None), (plain, [mine], mine, None), (plain, [used], None, "group"),
                (plain, [mine, inside], mine, "group"), (self.store.data.parent, [], None, "data")):
            kw = dict(offline=True, store=self.store, repos=repos, clone=clone, current=current)
            with self.subTest(folder=folder, reason=reason):
                if reason:
                    self.assertEqual(self.refusal(check, folder, **kw), why[reason])
                else:
                    self.assertEqual(check(folder, **kw), folder)
        self.assertEqual(self.refusal(check, work, offline=True, store=self.store, clone=work / "clone"), why["clone"])
        # Where the group's clone will be may not be known yet: the other folders are looked at all the same.
        self.assertEqual(check(work, offline=True, store=self.store), work)
        self.assertEqual(self.refusal(check, plain, offline=True, store=self.store, repos=[used]), why["group"])

    def test_an_origin_on_github_that_is_no_repositorys_address_refuses_the_folder(self):
        # More path, or more than one slash at the end: said of the folder, with its code, not of a link the user
        # never typed.
        self.assertEqual(groupadmin.github_repo("https://github.com/Acme/chat.git"), "Acme/chat")
        self.assertEqual([groupadmin.github_repo(url) for url in ("", "https://example.org/Acme/chat")], [None, None])
        # A host is read as Git reads it: none that only Unicode's case rules make github.com (a dotted capital I, a
        # long s) is on GitHub. An origin with two URLs (get-url --all gives a line each) is no repository's address,
        # in any form: a project sent as a card is refused, as before, rather than given a remote beside it.
        self.assertEqual([groupadmin.github_repo(url) for url in ("https://g\u0130thub.com/" + KEY,
                                                                  "http\u017f://github.com/" + KEY)], [None, None])
        for i, prefix in enumerate(("https://github.com/", "ssh://git@github.com/")):
            git = Git(self.clone(f"two{i}", prefix + KEY), create_hooks=False)
            git.run("remote", "set-url", "--add", "origin", prefix + "Acme/other")
            url = git.text("remote", "get-url", "--all", "origin")
            with self.subTest(url=url):
                self.assertEqual(url.split("\n"), [prefix + KEY, prefix + "Acme/other"])
                with self.assertRaises(ValueError):
                    groupadmin.github_repo(url)
                with self.assertRaises(ValueError):
                    project_archive._remote(git)
        for name, extra in (("slashes", "//"), ("more", "/extra"), ("more-slash", "/extra/")):
            url = "https://github.com/" + KEY + extra
            folder = self.clone(name, url)
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    groupadmin.github_repo(url)
                for key in (KEY, None):
                    self.assertEqual(self.refusal(groupadmin.check_workdir, folder, key), groupadmin.WORKDIR_REFUSED["origin"])
                for lang in LANGS:
                    self.language(lang)
                    code, words = groupadmin.WORKDIR_REFUSED["origin"]
                    self.assertEqual(self.api().client_add_group(KEY, str(folder), True),
                                     dict(ok=False, code=code, error=i18n.diagnostic(words, lang)))

    def test_a_slash_or_git_at_the_end_of_an_origin_names_the_same_repository_everywhere(self):
        # groupadmin.github_repo is the one place that reads a remote's URL: linking (check_workdir), the folders
        # suggested (workdirs), a device card's repository (device_project.remote_of) and a project sent as a card
        # (project_archive._remote) all take these as the group's repository. Written as a group's own clone is
        # checked (send._origin_target): the ssh:// form too, and the host in any case.
        top = self.folder / "ends"
        prefixes = ("https://github.com/", "git@github.com:", "ssh://git@github.com/", "HTTPS://GitHub.COM/",
                    "Git@GitHub.com:", "SSH://git@GITHUB.com/")
        for i, url in enumerate(prefix + KEY + end for prefix in prefixes for end in ("", ".git", "/", ".git/")):
            folder = top / str(i) / "chat"
            folder.mkdir(parents=True)
            git = Git(folder, create_hooks=False)
            git.run("init", "-q")
            git.run("remote", "add", "origin", url)
            folder = folder.resolve()
            with self.subTest(url=url):
                self.assertEqual(groupadmin.github_repo(url), KEY)
                self.assertEqual(groupadmin.check_workdir(folder, KEY), folder)
                self.assertEqual(groupadmin.check_workdir(folder, KEY.upper()), folder)
                self.assertEqual(workdirs.candidates(KEY, [], default=str(top / str(i)), data=self.store.data,
                                                     home=self.folder / "home"), [{"path": str(folder), "source": "default"}])
                self.assertEqual(device_project.remote_of(folder), ("origin", KEY))
                self.assertEqual(device_project.remote_of(folder, KEY.lower()), ("origin", KEY))
                self.assertEqual(project_archive._remote(git), ("origin", KEY))
        # Positive control: another repository's, in each of the four.
        other = top / "other"
        other.mkdir()
        git = Git(other, create_hooks=False)
        git.run("init", "-q")
        git.run("remote", "add", "origin", "https://github.com/Acme/other/")
        other = other.resolve()
        self.assertEqual(self.refusal(groupadmin.check_workdir, other, KEY), groupadmin.WORKDIR_REFUSED["origin"])
        self.assertEqual(workdirs.candidates(KEY, [], default=str(top), data=self.store.data, home=self.folder / "home"), [])
        self.assertEqual(device_project.remote_of(other, KEY), (None, None))
        self.assertEqual(project_archive._remote(git), ("origin", "Acme/other"))

    def test_a_handoff_and_the_suggestions_go_by_the_same_rules(self):
        data = self.store.data
        work, root = self.work.repo.resolve(), self.folder.resolve() / "app"
        kept = root / "work" / "chat"
        plain = self.folder.resolve() / "plain"
        for folder in (kept, root / "docs", data / "x", plain):
            folder.mkdir(parents=True)
        for folder in (work, plain):   # device messages may be handed over in any folder: Git is not asked about it
            self.assertEqual(handoff.check_device_folder(str(folder), data), folder)
        for folder in (Path.home(), Path(work.anchor), work / "gone", data / "x", groupadmin.ROOT / "docs"):
            with self.subTest(folder=folder):
                self.assertEqual(self.refusal(handoff.check_device_folder, str(folder), data),
                                 ("workdir_invalid", i18n.t("workdir_invalid", "zh")))
        with patch.object(groupadmin, "ROOT", root), patch.object(handoff, "ROOT", root):
            self.assertEqual(groupadmin.check_workdir(kept, offline=True), kept)
            for folder in (root / "docs", root, root.parent):   # in it, itself, and around it
                self.assertEqual(self.refusal(groupadmin.check_workdir, folder, offline=True),
                                 groupadmin.WORKDIR_REFUSED["install"])
            # A handoff takes what may be linked: a clone in the installation's work folder (where clones go while no
            # default working folder was chosen), and nothing else of the installation.
            (kept / ".git").mkdir()
            self.assertEqual(handoff.workspace_view(dict(scope="bridge", workdir=str(kept)), data), (kept, "linked"))
            self.assertEqual(handoff.check_device_folder(str(kept), data), kept)
            for folder in (root / "docs", root, root.parent, data, data / "x"):
                self.assertIsNone(handoff._usable_folder(str(folder), data), folder)
        search = workdirs._Search(KEY, [], None, None, data, Path.home(), root, 0, 1, lambda: 0)
        search.refused, search.home_path, search.root_path = [], Path.home().resolve(), root
        for folder in (kept, root / "docs", root, root.parent, Path.home().resolve(), Path(work.anchor), work):
            with self.subTest(folder=folder), patch.object(groupadmin, "ROOT", root):
                try:
                    refused = not groupadmin.check_workdir(folder, offline=True)
                except ValueError:
                    refused = True
                self.assertIs(search.refuses(folder), refused)

    def test_the_default_working_folder_may_be_any_folder(self):
        api = self.api()
        plain = self.folder.resolve() / "plain"
        plain.mkdir()
        for folder in (plain, plain / "new", Path.home(), Path(plain.anchor), self.store.data.parent):
            with self.subTest(folder=folder):
                self.assertEqual(api.client_set_preferences({"default_workdir": str(folder)}), {"ok": True, "code": "ok"})
                self.assertEqual(api.client_preferences()["default_workdir"], str(folder))
        before = read_json(self.store.data / "settings.json")
        for folder in ("plain", str(plain / "no" / "new"), str(self.config), str(plain) + "\x07", 3):
            with self.subTest(folder=folder):
                result = api.client_set_preferences({"default_workdir": folder})
                self.assertEqual((result["ok"], result["code"], result["error"]),
                                 (False, "workdir_invalid", i18n.t("workdir_invalid", "zh")))
        self.assertEqual(read_json(self.store.data / "settings.json"), before)

    def test_joining_a_bridge_and_linking_say_the_same_of_a_folder(self):
        # The same folders, given in each place: the same code and words, and nothing is changed.
        def group(key, me, name, workdir=None):
            return dict(key=key, github=key, label=name, path=str(self.folder / name), workdir=workdir, me=me,
                        branch="main", scope="bridge")

        used = self.clone("used")
        config = dict(read_json(self.config), repos=[group("demo/proj", "alice", "proj", str(used))])
        write_json(self.config, config)
        before = self.config.read_bytes()
        wrong = self.clone("wrong", "https://github.com/demo/proj.git")
        for folder, reason in ((self.folder / "gone", "missing"), (Path.home(), "wide"), (wrong, "origin"),
                               (used, "group"), (self.folder, "root"), (groupadmin.ROOT / "docs", "install")):
            for lang in LANGS:
                self.language(lang)
                code, words = groupadmin.WORKDIR_REFUSED[reason]
                want = dict(ok=False, code=code, error=i18n.diagnostic(words, lang))
                api = self.api()
                with self.subTest(folder=folder, lang=lang):
                    self.assertEqual(api.client_add_group(KEY, str(folder), True), want)
                    self.assertEqual(api.client_create_bridge_preview(KEY, "Linux", False, None, str(folder)), want)
                    # Linking needs the group joined: beside the one that has the used folder, for this call.
                    write_json(self.config, dict(config, repos=[*config["repos"], group(KEY, "bob", "chat")]))
                    try:
                        self.assertEqual(self.api().client_link_workdir(KEY, str(folder)), want)
                    finally:
                        self.config.write_bytes(before)


class OnePlaceTests(unittest.TestCase):
    def test_only_groupadmin_says_why_a_folder_is_refused(self):
        self.assertEqual({code for code, _ in groupadmin.WORKDIR_REFUSED.values()}, FOLDER_CODES)
        found = {}
        for path in sorted((ROOT / "swall").rglob("*.py")):
            source, name = path.read_text(encoding="utf-8-sig"), path.relative_to(ROOT).as_posix()
            if name != "swall/groupadmin.py" and names_of_folder_codes(source):
                found[name] = names_of_folder_codes(source)
            hits = len(DRIVE_ROOT.findall(source))
            self.assertEqual(hits, DRIVE_ROOT_ALLOWED.get(name, 0), name + ": checks for the root of a drive itself")
        self.assertEqual(found, {})
        # The sentences too, also where they are said without a code (a device card): each is written once, in the
        # table, besides the catalogs that translate it.
        written = {}
        for path in sorted((ROOT / "swall").rglob("*.py")):
            name = path.relative_to(ROOT).as_posix()
            if name != "swall/i18n.py" and not name.startswith("swall/catalog/"):
                for words in sentences_in(path.read_text(encoding="utf-8-sig")):
                    written.setdefault(words, []).append(name)
        self.assertEqual(written, {words: ["swall/groupadmin.py"] for words in SENTENCES})
        # Positive controls: what device_project.py, handoff.py and clientapi.py had before.
        self.assertEqual(sentences_in('MISMATCH = %r\nx = f"%s {why}"\ny = "origin"\n' % (SENTENCES[-1], SENTENCES[0])),
                         [SENTENCES[-1], SENTENCES[0]])
        self.assertEqual(names_of_folder_codes(
            'raise i18n.coded(ValueError(t("workdir_invalid", lang)), "workdir_invalid")\n'
            'raise i18n.coded(ValueError("x"), "workdir_tracked")\n'), [1])
        self.assertEqual(len(DRIVE_ROOT.findall("if not path.is_dir() or path.parent == path or path == home:\n"
                                                "if path.parent == path.x or path.parent == other:\n")), 1)

    def test_every_reason_reads_in_three_languages(self):
        for reason, (code, words) in groupadmin.WORKDIR_REFUSED.items():
            shown = [i18n.diagnostic(words, lang) for lang in LANGS]
            with self.subTest(reason=reason):
                self.assertEqual(shown[0], words)
                self.assertEqual(len(set(shown)), 3)
                self.assertRegex(shown[1], r"^[ -~]+$")


if __name__ == "__main__":
    unittest.main()
