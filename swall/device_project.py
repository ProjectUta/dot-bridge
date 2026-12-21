"""Repository identity and immutable project handoff checks."""
import json
from pathlib import Path
import re
from subprocess import SubprocessError
from urllib.parse import quote

from . import backends, groupadmin, locations, send, settings as prefs
from .device_attachments import basename
from .device_paths import clone_folder
from .device_protocol import require
from .gitio import Git, GitError
from .toolrun import Tools

INVALID = "请同时提供有效的仓库、分支和完整提交哈希"
UNREADABLE = "无法读取仓库或分支，请检查权限和分支名"
UNPUSHED = "提交不在该分支上，请先推送"
# Why a folder is refused is said in groupadmin's words, without its codes: a card has no field to mark.
NOT_ROOT, IN_DATA, MISMATCH = (groupadmin.WORKDIR_REFUSED[why][1] for why in ("root", "data", "origin"))
# The remote project_archive adds beside a user's own origin that points elsewhere (it is never renamed).
OWN_REMOTE = re.compile(r"dotbridge(?:-[0-9]+)?")


def remote_of(folder, key=None):
    """(name, "owner/name") of the remote that is a project folder's GitHub repository, else (None, None): origin
    when it is on GitHub, else Dot Bridge's own remote (dotbridge, dotbridge-2, ...) added when the project was sent
    as a card. key: only that repository. URLs are read as Git uses them, after insteadOf expansion."""
    git = Git(Path(folder), create_hooks=False)

    def repo(name):
        try:
            url = git.text("remote", "get-url", "--all", name)
        except GitError:
            return None
        found = groupadmin.github_repo(url)
        return found if found and (key is None or found.casefold() == key.casefold()) else None

    try:
        if found := repo("origin"):
            return "origin", found
        for name in sorted(n for n in git.text("remote").split() if OWN_REMOTE.fullmatch(n)):
            if found := repo(name):
                return name, found
    except (GitError, ValueError):
        pass
    return None, None


def validate(value):
    require(isinstance(value, dict) and set(value) == {"repo", "branch", "commit"}, INVALID)
    repo, branch, commit = (value[k] for k in ("repo", "branch", "commit"))
    require(all(isinstance(v, str) for v in (repo, branch, commit)), INVALID)
    require(len(repo) <= 140 and re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repo)
            and groupadmin.parse_link(repo) == repo and basename(repo), INVALID)
    require(0 < len(branch) <= 1024 and branch.isprintable() and branch != "@"
            and not branch.startswith("-") and not branch.endswith(".")
            and ".." not in branch and "@{" not in branch and not re.search(r"[ ~^:?*\\\[]", branch)
            and all(s and not s.startswith(".") and not s.endswith(".lock") for s in branch.split("/"))
            and re.fullmatch("[0-9a-f]{40}", commit), INVALID)


def check(config, repo, branch, commit=None, runner=None):
    validate(dict(repo=repo, branch=branch, commit="0"*40 if commit is None else commit))
    exe, run = send.gh_command(config, runner, timeout=30)

    def get(path):
        return json.loads(run([exe, "api", f"repos/{repo}/{path}"]))

    try:
        head = get("git/ref/heads/" + quote(branch))
        sha = head["object"]["sha"]
        require(head["ref"] == "refs/heads/" + branch and head["object"]["type"] == "commit"
                and re.fullmatch("[0-9a-f]{40}", sha), UNREADABLE)
    except (KeyError, TypeError, ValueError, RuntimeError, OSError, SubprocessError):
        raise ValueError(UNREADABLE) from None
    if commit is not None and commit != sha:
        try:
            comparison = get(f"compare/{commit}...{sha}?per_page=1")
            require(comparison["status"] == "ahead" and comparison["merge_base_commit"]["sha"] == commit)
        except (KeyError, TypeError, ValueError, RuntimeError, OSError, SubprocessError):
            raise ValueError(UNPUSHED) from None
    return dict(repo=repo, branch=branch, commit=commit or sha)


def default_folder(store, project):
    from .projects import folder_name
    default = clone_folder(store, project["repo"])
    if project["branch"].startswith(("projects/", "dotbridge/")):
        return default.with_name(folder_name(project["branch"].split("/", 1)[1]))
    return default


def workspace(config, store, project, folder=None, *, confirm=False):
    validate(project)
    key = project["repo"]
    device = store.read().get("devices", {}).get("repo", {})
    require(key.casefold() != device.get("key", "").casefold() or project["branch"] != device.get("branch"),
            "不能接手设备同步分支")
    if folder is None:
        path = default_folder(store, project)
    else:
        require(isinstance(folder, str) and Path(folder).is_absolute(), NOT_ROOT)
        path = Path(folder)
    require(path.resolve() == path and str(path).isprintable(), NOT_ROOT)
    require(not groupadmin._overlap(path, store.data), IN_DATA)
    if not path.exists():
        if not confirm:
            return str(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        url = "https://github.com/" + key + ".git"
        tools = Tools(config)
        args = ["clone", "--single-branch", "--no-tags", "--branch", project["branch"], "--", url, str(path)]
        env = tools.environment()
        result = tools.run("git", tools.credentials(url, env=env) + args, env=env, timeout=600)
        require(result.returncode == 0, UNREADABLE)
    # The remote that is the card's repository: origin, or Dot Bridge's own beside the user's origin (the project the
    # card was sent from). Its configured URL is checked with the folder rules, its effective one here.
    remote = remote_of(path, key)[0]
    root = groupadmin.check_workdir(path, key, remote=remote or "origin")
    require(remote, MISMATCH)
    return str(root)


SECTIONS = ("done", "unfinished", "next", "notes")
PROJECT = ("repo", "branch", "commit")
BAD_CARD = "交接卡片字段或长度无效"


def coordinates(card):
    return {key: card[key] for key in PROJECT}


def validate_card(card):
    required = {*SECTIONS, *PROJECT, "from_ai"}
    require(isinstance(card, dict) and required <= card.keys() <= required | {"continues"}, BAD_CARD)
    validate(coordinates(card))

    def short(value, limit):
        require(isinstance(value, str) and 0 < len(value) <= limit and value.strip()
                and value.isprintable(), BAD_CARD)

    short(card["from_ai"], 100)
    if "continues" in card:
        require(isinstance(card["continues"], str) and re.fullmatch("[0-9a-f]{64}", card["continues"]), BAD_CARD)
    total = 0
    for key in SECTIONS:
        lines = card[key]
        require(isinstance(lines, list) and len(lines) <= 20, BAD_CARD)
        for line in lines:
            short(line, 500)
            total += len(line)
    require(0 < total <= 12000, BAD_CARD)


def parse_card(value, args=None, *, draft=False):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), BAD_CARD)
        return dict(pairs)

    if isinstance(value, str):
        require(len(value) <= 65536, BAD_CARD)
        try:
            value = json.loads(value, object_pairs_hook=unique)
        except (ValueError, RecursionError):
            raise ValueError(BAD_CARD) from None
    require(isinstance(value, dict), BAD_CARD)
    card = dict(value)
    if draft:
        require(set(card) <= set(SECTIONS) | {"from_ai", "continues"}, BAD_CARD)
        if args is not None:
            require(set(card) == set(SECTIONS), BAD_CARD)
            if args.from_ai is not None:
                card["from_ai"] = args.from_ai
            if args.continues is not None:
                card["continues"] = args.continues
        card.setdefault("from_ai", "AI")
        validate_card(dict(card, repo="owner/project", branch="main", commit="0"*40))
        return card
    if args is not None:
        require(set(card) == set(SECTIONS), BAD_CARD)
        if None in (args.repo, args.branch, args.commit):
            git = Git(Path.cwd(), create_hooks=False)
        repo = args.repo
        if repo is None:
            repo = remote_of(Path.cwd())[1]
            require(repo, INVALID)
        card.update(repo=repo, branch=git.text("branch", "--show-current") if args.branch is None else args.branch,
                    commit=git.text("rev-parse", "HEAD") if args.commit is None else args.commit)
        if args.from_ai is not None:
            card["from_ai"] = args.from_ai
        if args.continues is not None:
            card["continues"] = args.continues
    card.setdefault("from_ai", "AI")
    validate_card(card)
    return card


def suggest(config, store, project):
    key = project["repo"]
    default = default_folder(store, project)
    saved = store.read().get("card_workspaces", {}).get(key.casefold())
    install = locations.root_of_data(store.data)
    work = Path(prefs.default_workdir(backends.read_settings(store.data), install) or prefs.work_folder(install))
    from .projects import branches, listing
    isolated = project["branch"].startswith(("projects/", "dotbridge/"))
    links = branches(store)
    registered = [r["path"] for r in listing(store) if (r["repo"] or "").casefold() == key.casefold()
                  and (not isolated or links.get(r["id"]) == project["branch"])]
    candidates = [*registered, saved, *(r.get("workdir") for r in config["repos"]), default, work, work / key,
                  work / default.name, *(r.get("path") for r in config["repos"] if r.get("scope") != "bridge")]
    root = default.parent
    if root.is_dir():
        candidates.extend(root.iterdir())
    if isolated:
        candidates = registered
        suffix = 2
        base = default
        while default.exists():
            default = base.with_name(base.name + "-" + str(suffix))
            suffix += 1
    for path in candidates:
        if path and Path(path).is_dir():
            try:
                return workspace(config, store, project, str(path))
            except (ValueError, OSError, RuntimeError, SubprocessError):
                continue
    return str(default)


def checkout(config, folder, project):
    git = Git(folder, tools=Tools(config))
    sha = project["commit"]
    name = "handoff-" + sha[:7]
    # Continued here before: the folder is on this card's branch, at its commit or past it (what the AI it went to
    # did, committed or not). Nothing is fetched or checked out again, and that work stays for the next target.
    if (git.text("branch", "--show-current") == name
            and git.run("merge-base", "--is-ancestor", sha, "HEAD", check=False).returncode == 0):
        return
    dirty = "工作区有未提交的改动，请先处理后再接手"
    require(not git.text("status", "--porcelain", "--untracked-files=all"), dirty)
    remote = remote_of(folder, project["repo"])[0]
    require(remote, MISMATCH)
    if remote == "origin":
        git.fetch(project["branch"])
    else:
        # Dot Bridge's own remote: fetched by the repository's address, which carries the GitHub credentials.
        git.run("fetch", "--refmap=", "https://github.com/" + project["repo"] + ".git",
                f"+refs/heads/{project['branch']}:refs/remotes/{remote}/{project['branch']}")
    require(git.is_ancestor(sha, f"refs/remotes/{remote}/" + project["branch"]), UNPUSHED)
    require(not git.text("status", "--porcelain", "--untracked-files=all"), dirty)
    # Retry after a failed launch without resetting an existing branch.
    if git.run("show-ref", "--verify", "--quiet", "refs/heads/" + name, check=False).returncode == 0:
        require(git.text("rev-parse", "refs/heads/" + name) == sha, "同名交接分支已有其他提交")
        git.run("checkout", "--no-overwrite-ignore", name)
    else:
        git.run("checkout", "--no-overwrite-ignore", "-b", name, sha)
    require(git.text("rev-parse", "HEAD") == sha and git.text("branch", "--show-current") == name, INVALID)
