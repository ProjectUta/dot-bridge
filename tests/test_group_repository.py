"""A group's key is not its repository's name: more than one group can be in a repository, and what is asked of the
repository (links, the GitHub API, a clone's origin, whether it is a device repository) takes groups.group_github or
groups_of_repo. Fictional groups; nothing here asks GitHub."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from swall import announcements, bridgeupgrade, device_repo, groupadmin, invites, projects, send
from swall.groups import group_github, group_key, groups_of_repo, normalize
from swall.state import Store, write_json

KEY, OTHER = "Acme/chat", "demo/library"
# A group that is not its repository's default one: its key has three parts.
SIDE = dict(key=KEY + "/side", github=KEY, subgroup="side", me="alice", branch="main", path="clone")


class RepositoryIsNotAGroupTests(unittest.TestCase):
    def test_group_github_is_the_repository_and_never_the_key(self):
        for repo, expected in ((dict(github="https://github.com/Acme/chat.git"), KEY), (dict(name="chat"), ""),
                               (dict(key=KEY, github=KEY), KEY), (dict(key="chat", name="chat", github=""), ""),
                               (SIDE, KEY), (dict(key=KEY), "")):
            with self.subTest(repo=repo):
                self.assertEqual(group_github(repo), expected)

    def test_groups_of_repo(self):
        first, old, link = dict(key=KEY, github=KEY), dict(name="chat"), dict(github="git@github.com:demo/library.git")
        config = {"repos": [first, SIDE, old, link]}
        self.assertEqual(groups_of_repo(config, "acme/CHAT"), [first, SIDE])
        self.assertEqual(groups_of_repo(config, OTHER), [link])
        self.assertEqual(groups_of_repo(config, "demo/other"), [])
        self.assertEqual(groups_of_repo(config, ""), [])   # an old entry has no repository: it is not in "" either
        self.assertEqual(groups_of_repo({}, KEY), [])

    def test_a_repository_with_only_another_group_is_not_taken_for_a_device_repository(self):
        self.assertIsNone(groupadmin._find({"repos": [SIDE]}, KEY))   # by key alone it would be free
        with patch.object(device_repo, "account") as account, self.assertRaisesRegex(ValueError, "设备仓库身份"):
            device_repo.binding({"repos": [SIDE]}, Mock(), KEY)
        account.assert_not_called()

    def test_an_old_entry_without_a_repository_is_refused_as_before(self):
        repo = dict(name="chat", me="alice", branch="main", path="clone")
        normalize(repo)
        runner = Mock(side_effect=AssertionError("GitHub was asked"))
        self.assertIs(bridgeupgrade._has_push({"repos": [repo]}, repo, runner), False)
        with self.assertRaisesRegex(ValueError, "请输入 GitHub HTTPS 链接"):
            announcements.is_admin({"repos": [repo]}, group_github(repo), runner)
        with patch.object(send, "_origin_target", return_value=("github", KEY.casefold())), \
                self.assertRaisesRegex(ValueError, "origin 与群组不符"):
            send.check_origin(Mock(), group_github(repo))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            git = Mock()
            git.text.return_value = str(folder)
            git.run.return_value.stdout = f"https://github.com/{KEY}".encode()
            with patch.object(groupadmin, "Git", return_value=git):
                self.assertEqual(groupadmin._clone_root(folder, KEY), folder)   # positive control
                with self.assertRaises(ValueError) as raised:
                    groupadmin._clone_root(folder, group_github(repo))
        self.assertEqual(raised.exception.ui_code, "workdir_mismatch")

    def test_a_clones_origin_is_compared_with_the_repository(self):
        git = Mock()
        git.objects.return_value = {}
        for origin, right in ((KEY, True), (OTHER, False)):
            with self.subTest(origin=origin), patch.object(send, "_origin_target",
                                                          return_value=("github", origin.casefold())):
                if right:
                    self.assertEqual(send.check_delivery_target(git, SIDE, "a" * 40), ("github", KEY.casefold()))
                    send.check_origin(git, group_github(SIDE))
                else:
                    with self.assertRaisesRegex(ValueError, "与群组不符"):
                        send.check_delivery_target(git, SIDE, "a" * 40)
        git.objects.assert_called_with("a" * 40, ".bridge/groups/side")   # its own protocol version

    def test_the_folder_linked_to_a_group_is_its_repositorys(self):
        old = dict(name="library", me="alice", branch="main")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            store, config = Store(folder / "data"), folder / "config.json"
            write_json(config, {"repos": [dict(SIDE, path=str(folder / "a")), dict(old, path=str(folder / "b"))]})
            asked = []

            def workdir(value, github, **_):
                asked.append(github)
                raise ValueError("stop here")

            for key in (SIDE["key"], "library"):
                with patch.object(groupadmin, "check_workdir", workdir), self.assertRaisesRegex(ValueError, "stop here"):
                    groupadmin.link_workdir(config, store, key, folder / "work")
            self.assertEqual(asked, [KEY, ""])
            linked = {"repos": [dict(SIDE, workdir=str(folder / "one")), dict(old, workdir=str(folder / "two"))]}
            with patch.object(projects, "origin", return_value=OTHER):
                projects.groups(store, linked)
            # The folder of a group beside a repository's default one may be any project's: its own origin names it.
            self.assertEqual({row["name"]: row["repo"] for row in projects.listing(store)}, {"one": OTHER, "two": OTHER})
            linked["repos"].append(dict(key=KEY, github=KEY, scope="bridge", workdir=str(folder / "three")))
            with patch.object(projects, "origin", return_value=OTHER):
                projects.groups(store, linked)
            self.assertEqual({row["name"]: row["repo"] for row in projects.listing(store)},
                             {"one": OTHER, "two": OTHER, "three": KEY})

    def test_what_is_asked_of_github_names_the_repository(self):
        self.assertRaises(ValueError, groupadmin.parse_link, group_key(SIDE))   # a key taken for a link is refused
        asked = []

        def gh(argv):
            asked.append(argv[2])
            if argv[2] == "user":
                return b"alice"
            return json.dumps(dict(full_name=KEY, permissions=dict(push=True, admin=True), permission="admin", id=1))

        config = {"repos": [SIDE]}
        self.assertIs(bridgeupgrade._has_push(config, SIDE, gh), True)
        self.assertIs(announcements.is_admin(config, group_github(SIDE), gh), True)
        store = Mock()
        store.read.return_value = {}
        row = dict(id=7, body=f"{announcements.HEADER}\n{group_key(SIDE)}\n\nhello", user=dict(login="alice"),
                   created_at="2026-12-01T00:00:00Z")
        with patch.object(announcements, "_record") as record:
            announcements.receive(config, store, SIDE, "gh", gh, [row], announcements._created(row))
        self.assertEqual(record.call_count, 1)   # the comment names the group by its key
        invites._comment(config, SIDE, store, dict(comment_sha="c" * 40), "text",
                         lambda argv: "[]" if "--paginate" in argv else gh(argv), None)
        self.assertEqual({path for path in asked if path != "user"}, {
            f"repos/{KEY}", f"repos/{KEY}/collaborators/alice/permission", f"repos/{KEY}/commits/{'c' * 40}/comments"})
        self.assertIn(f"https://github.com/{KEY}\n", invites.invite_comment(group_github(SIDE), "bob", personal=False))


if __name__ == "__main__":
    unittest.main()
