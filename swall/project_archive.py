"""Build an immutable, reviewable worktree snapshot before publishing a handoff."""
from collections import Counter
from datetime import datetime
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import quote

from . import device_project, device_repo, groupadmin, i18n, projects, send
from .device_protocol import require
from .gitio import Git
from .toolrun import Tools

IGNORE = """# BEGIN Dot Bridge
node_modules/
venv/
.venv/
__pycache__/
*.py[cod]
.env*
build/
dist/
.cache/
.pytest_cache/
.next/
.DS_Store
Thumbs.db
desktop.ini
.bridge/
CLAUDE.local.md
.claude/settings.local.json*
# END Dot Bridge
"""
FILE_LIMIT = 50 * 1024**2
TOTAL_LIMIT = 1024**3
SECRET = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-)[\w-]{16,}"
                    rb"|(?:AKIA|ASIA)[A-Z0-9]{16}|(?:api[_-]?key|password|secret|token)[\"']?\s*[:=]\s*"
                    rb"[\"']?[^\s\"']{8,}", re.I)
CHANGED = "项目已变化，请重新预览"


class SnapshotTools(Tools):
    """Keep the temporary index and preview objects out of the user's repository."""
    overlay = None

    def environment(self, **kwargs):
        env = super().environment(**kwargs)
        env.update(self.overlay or {})
        env["GIT_LITERAL_PATHSPECS"] = "0"
        return env


def _get(exe, gh, route):
    try:
        return json.loads(gh([exe, "api", route]))
    except send.GitHubHttpError as exc:
        if exc.status != 404:
            raise
        return None


def _unique(base, taken):
    for n in range(1, 1001):
        value = base if n == 1 else f"{base}-{n}"
        if not taken(value):
            return value
    raise ValueError("名称已占用，请更换目录名")


def _remote(git):
    names = git.text("remote").splitlines()
    for name in sorted(names, key=lambda n: n != "origin"):
        require(re.fullmatch(r"[\w.-]+", name) and not name.startswith("-"), "远端名称无效")
        url = git.text("remote", "get-url", "--all", name)
        if url.startswith(("https://github.com/", "git@github.com:")):
            key = groupadmin.parse_link(url)
            require(git.text("remote", "get-url", "--push", "--all", name) == url, "请核对远端推送地址")
            return name, key
    # No GitHub remote yet: it is added as origin when the project has none, else as Dot Bridge's own (dotbridge),
    # which a card coming back is continued from too (device_project.remote_of). The user's origin (which points
    # elsewhere) and their other remotes are never renamed or changed: nothing of theirs is put back on failure.
    return ("origin" if "origin" not in names else _unique("dotbridge", names.__contains__)), None


def _head(git):
    result = git.run("rev-parse", "--verify", "--quiet", "HEAD", check=False)
    require(result.returncode in (0, 1), CHANGED)
    return result.stdout.decode().strip()


def _snapshot(git, plan, temp, preview):
    folder = git.repo
    if not plan["init"]:
        staged = git.run("ls-files", "--stage", "-z").stdout
    if plan["init"] and preview:
        Git(temp, tools=git.tools, create_hooks=False).run("init", "--template=", "-b", "main")
        git.tools.overlay = dict(GIT_DIR=str(temp / ".git"), GIT_WORK_TREE=str(folder))
    else:
        git.tools.overlay = {}
    env = git.tools.overlay
    env["GIT_INDEX_FILE"] = str(temp / "index")
    if preview and not plan["init"]:
        objects = git.text("rev-parse", "--path-format=absolute", "--git-path", "objects")
        (temp / "objects").mkdir()
        env.update(GIT_OBJECT_DIRECTORY=str(temp / "objects"), GIT_ALTERNATE_OBJECT_DIRECTORIES=objects)
    if not plan["init"]:
        # Preserve tracked-but-ignored and force-added files for both staging and scanning.
        git.run("update-index", "-z", "--index-info", input=staged)
    args = ["add", "-A", "--", ".", ":(exclude,icase,glob)**/.bridge/**",
            ":(exclude,icase,glob)**/CLAUDE.local.md", ":(exclude,icase,glob)**/.claude/settings.local.json*"]
    if plan["ignore"] and preview:
        # Supply the proposed ignore rules without writing to the source folder.
        rules = temp / "ignore"
        rules.write_bytes(IGNORE.encode())
        env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.excludesFile", GIT_CONFIG_VALUE_0=str(rules))
    git.run(*args)
    if plan["ignore"] and preview:
        oid = git.run("hash-object", "-w", "--stdin", input=IGNORE.encode()).stdout.decode().strip()
        git.run("update-index", "--add", "--cacheinfo", "100644", oid, ".gitignore")
    return git.text("write-tree")


def _scan(git, plan):
    hits, objects, top = set(), {}, Counter()
    size = 0

    def inspect(name, oid):
        parts = name.lower().split("/")
        if (".bridge" in parts or parts[-1].startswith(".env") or
                parts[-1] in ("id_rsa", "id_ed25519", "id_ecdsa", "credentials.json", "claude.local.md") or
                name.lower().endswith((".pem", ".key", ".p12", ".pfx"))):
            hits.add(name + " (敏感文件)")
        objects.setdefault(oid, name)

    changed = None
    if plan["remote_head"]:
        changed = set(git.run("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-only", "-z",
                              plan["remote_head"], plan["tree"], "--").stdout.split(b"\0"))
    for raw in git.run("ls-tree", "-rlz", plan["tree"]).stdout.split(b"\0"):
        if raw:
            meta, path = raw.split(b"\t", 1)
            _, kind, oid, length = meta.split()
            if changed is not None and path not in changed:
                continue
            name = path.decode()
            top[name.split("/")[0]] += 1
            if kind == b"blob":
                size += int(length)
                inspect(name, oid.decode())
    # Include deleted and overwritten blobs in every unpublished commit, including merges.
    if plan["head"] and not plan["orphan"]:
        revisions = [plan["head"]]
        if plan["remote_head"]:
            revisions.append("^" + plan["remote_head"])
        if SECRET.search(git.run("log", "--format=%B", *revisions, "--").stdout):
            hits.add("待推送提交说明含疑似密钥或凭据")
        changes = git.run("log", "--format=", "--no-ext-diff", "--no-textconv", "--raw", "-m",
                          "--root", "--no-renames", "--no-abbrev", "-z", *revisions, "--").stdout.split(b"\0")
        fields = iter(changes)
        for raw in fields:
            if raw.strip():
                mode, new, old_oid, oid, status = raw.split()
                name = next(fields).decode()
                if new not in (b"000000", b"160000"):
                    inspect(name, oid.decode())
    total = 0
    if objects:
        lines = git.run("cat-file", "--batch-check", input=("\n".join(objects) + "\n").encode()).stdout.splitlines()
        require(len(lines) == len(objects), CHANGED)
        batch, amount = [], 0
        def scan_batch():
            for oid, blob in git.blobs(batch, max_letter_bytes=FILE_LIMIT).items():
                if SECRET.search(blob):
                    hits.add(objects[oid] + " (疑似密钥或凭据)")
        for line in lines:
            oid, kind, length = line.decode().split()
            require(kind == "blob", CHANGED)
            total += int(length)
            if int(length) > FILE_LIMIT:
                hits.add(objects[oid] + " (>50 MiB)")
            elif total <= TOTAL_LIMIT:
                batch.append(oid)
                amount += int(length)
                if len(batch) >= 256 or amount >= 8 * 1024**2:
                    scan_batch()
                    batch, amount = [], 0
        scan_batch()
    if max(size, total) > TOTAL_LIMIT:
        hits.add("总大小超过 1 GiB")
    plan.update(files_count=sum(top.values()), total_size=size, top_level=dict(top),
                scan=dict(ok=not hits, hits=sorted(hits), bytes=total))


def preview(config, store, path, mode=None, repo=None, runner=None, stamp=None):
    folder = Path(path or Path.cwd()).resolve(strict=True)
    require(folder.is_dir() and folder.name and not groupadmin._overlap(folder, store.data)
            and not any(part.casefold() in (".bridge", ".git") for part in folder.parts), "请选择独立项目目录")
    init = not os.path.lexists(folder / ".git")
    git = Git(folder, tools=SnapshotTools(config), create_hooks=False)
    remote, key = ("origin", None) if init else _remote(git)
    if not key and mode is None:
        return dict(ok=True, needs_choice=True, folder=str(folder), recommended="new",
                    options=["new", "shared", "existing"],
                    instructions="请让用户选择，禁止代选。--repo-mode new 新建私库（推荐），shared 使用设备库独立分支，"
                                 "existing --repo owner/name 使用已有私库独立分支。")
    require((key and mode is None) or (not key and mode in ("new", "shared", "existing")), CHANGED)
    require((mode == "existing") == bool(repo), "existing 需要 --repo owner/name")
    stamp = stamp or datetime.now().isoformat(timespec="seconds")
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", folder.name).strip("-.")[:88].rstrip(".") or "project"
    slug = re.sub(r"\.{2,}", "-", slug).removesuffix(".git").removesuffix(".lock") or "project"
    if not init:
        require(Path(git.text("rev-parse", "--show-toplevel")).resolve() == folder, CHANGED)
        require(not git.text("ls-files", "--unmerged"), "请先解决 Git 合并冲突")
        gitdir = Path(git.text("rev-parse", "--absolute-git-dir"))
        require(git.text("rev-parse", "--show-object-format") == "sha1", "交接仅支持 SHA-1 项目")
        require(not git.text("diff", "--cached", "--name-only", "--", ":(icase,glob)**/.bridge/**",
                             ":(icase,glob)**/CLAUDE.local.md", ":(icase,glob)**/.claude/settings.local.json*"),
                "请先取消暂存本机说明或 .bridge/ 文件")
        require(not any((gitdir / name).exists() for name in
                        ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "index.lock")),
                "请先完成正在进行的 Git 操作")
    head = "" if init else _head(git)
    current = "main" if init else git.text("branch", "--show-current")
    # The branch's own upstream, read here: the snapshot below runs Git in a temporary environment.
    upstream = "" if init else git.run("rev-parse", "--symbolic-full-name", "@{upstream}",
                                       check=False).stdout.decode().strip()
    orphan = mode in ("shared", "existing")
    device = store.read().get("devices", {}).get("repo", {})
    exe, gh = send.gh_command(config, runner, timeout=30)
    private = True
    if mode == "new":
        exe, gh, user = device_repo.account(config, runner)
        key = _unique(user["login"] + "/" + slug, lambda k: _get(exe, gh, "repos/" + k) is not None)
    else:
        if orphan:
            key = device.get("key") if mode == "shared" else groupadmin.parse_link(repo)
            require(key and (mode != "existing" or key == repo), device_project.INVALID)
        info = _get(exe, gh, "repos/" + key)
        require(info and info.get("full_name", "").casefold() == key.casefold()
                and info.get("permissions", {}).get("push") is True and not info.get("archived"), "需要可写的仓库")
        private = info.get("private") is True
        if orphan or current.startswith(("projects/", "dotbridge/")):
            require(private, "需要可写的私有仓库")
        if key.casefold() == device.get("key", "").casefold():
            require(private and info.get("id") == device.get("repo_id"), "请核对设备仓库")

    def tip(branch):
        ref = _get(exe, gh, f"repos/{key}/git/ref/heads/" + quote(branch))
        if ref is None:
            return ""
        sha = ref.get("object", {}).get("sha", "")
        require(ref.get("ref") == "refs/heads/" + branch and re.fullmatch("[0-9a-f]{40}", sha), CHANGED)
        return sha

    branch = current
    linked = projects.branches(store).get(projects.identifier(folder))
    if not mode and linked and current.startswith("handoff-"):
        branch = linked
    if orphan or not current:
        base = ("projects/" if mode == "shared" else "dotbridge/") + slug if orphan else "handoff/" + stamp[:10]
        def taken(name):
            return ((not init and not git.run("show-ref", "--verify", "--quiet", "refs/heads/" + name,
                                              check=False).returncode) or (mode != "new" and tip(name)))
        branch = _unique(base, taken)
    device_project.validate(dict(repo=key, branch=branch, commit="0"*40))
    if key.casefold() == device.get("key", "").casefold():
        require(branch != device["branch"] and branch.startswith(("projects/", "dotbridge/", "handoff-")),
                "禁止向设备同步分支交接")
    remote_head = "" if mode or not current else tip(branch)
    if remote_head:
        require(head and git.is_ancestor(remote_head, head), "远端有新提交，请先同步项目")
    plan = dict(folder=str(folder), repo=key, mode=mode, stamp=stamp, init=init,
                ignore=init and not os.path.lexists(folder / ".gitignore"), remote=remote,
                private=private, branch=branch, current=current, orphan=orphan, head=head, remote_head=remote_head)
    with tempfile.TemporaryDirectory(dir=store.data) as tmp:
        plan["tree"] = _snapshot(git, plan, Path(tmp), True)
        dirty = orphan or not head or plan["tree"] != git.text("rev-parse", head + "^{tree}")
        _scan(git, plan)
    plan["commit_message"] = "Dot Bridge 交接存档 " + stamp if dirty else None
    plan["push"] = dirty or head != remote_head
    # The branch's own upstream on another remote (the user's) stays as it is: it is never pointed at Dot Bridge's.
    plan["track"] = ((not upstream or upstream.startswith(f"refs/remotes/{remote}/"))
                     and (plan["push"] or upstream != f"refs/remotes/{remote}/{branch}"))
    plan["steps"] = _steps(plan, "zh")
    return plan


def _steps(plan, lang):
    def label(key, value=None):
        return i18n.t("archive_" + key, lang, value=value)

    branch, mode = plan["branch"], plan["mode"]
    return [text for flag, text in (
        (plan["init"], "git init -b main"), (plan["ignore"], label("ignore")),
        (mode == "new", label("private", plan["repo"])),
        (mode, i18n.t("archive_remote", lang, remote=plan["remote"], value=plan["repo"])),
        (plan["orphan"], label("orphan", branch)),
        (not plan["current"] and not plan["orphan"], label("branch", branch)),
        (plan["commit_message"], plan["commit_message"]), (True, label("scan")),
        (plan["push"], label("push", branch)), (plan["track"], label("track", plan["remote"] + "/" + branch)),
        (True, label("send"))) if flag]


def display(result, lang):
    """Translate a copy only. The actual commit text and the saved confirmation plan stay unchanged."""
    shown = dict(result)
    for field in ("instructions", "error"):
        if field in result:
            shown[field] = i18n.diagnostic(result[field], lang)
    if "scan" in result:
        def reason(hit):
            for suffix in (" (敏感文件)", " (疑似密钥或凭据)"):
                if hit.endswith(suffix):
                    return hit[:-len(suffix)] + i18n.diagnostic(suffix, lang)
            return i18n.diagnostic(hit, lang)

        shown["scan"] = dict(result["scan"], hits=[reason(hit) for hit in result["scan"]["hits"]])
        shown["steps"] = _steps(result, lang)
    return shown


def _push(git, plan, sha):
    # Pin the exact scanned object, even if another process advances HEAD.
    url = "https://github.com/" + plan["repo"] + ".git"
    require(git.text("ls-remote", "--get-url", url) == url, CHANGED)
    rewrites = git.run("config", "--get-regexp", r"^url\..*\.pushinsteadof$", check=False)
    require(rewrites.returncode == 1, "请先核对 Git 推送地址改写设置")
    ref = "refs/heads/" + plan["branch"]
    git.run("push", "--no-follow-tags", "--force-with-lease=" + ref + ":" + plan["remote_head"],
            url, sha + ":" + ref, https_only=True)


def _track(git, plan, sha):
    ref = "refs/heads/" + plan["branch"]
    git.run("update-ref", "--no-deref", "refs/remotes/" + plan["remote"] + "/" + plan["branch"], sha)
    local = git.text("branch", "--show-current")
    git.run("config", "branch." + local + ".remote", plan["remote"])
    git.run("config", "branch." + local + ".merge", ref)


def execute(config, store, plan, runner=None):
    try:
        return _execute(config, store, plan, runner)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"{exc}。未发送交接卡，已完成的本地步骤会保留，请重新预览。目标 {plan['repo']}") from exc


def _execute(config, store, plan, runner):
    folder, key = Path(plan["folder"]), plan["repo"]
    actual = preview(config, store, folder, plan["mode"], key if plan["mode"] == "existing" else None,
                     runner, plan["stamp"])
    require(actual == plan and plan["scan"]["ok"], CHANGED)
    git = Git(folder, tools=SnapshotTools(config))
    if plan["init"]:
        git.run("init", "--template=", "-b", "main")
    if plan["ignore"]:
        with (folder / ".gitignore").open("xb") as stream:
            stream.write(IGNORE.encode())
    sha = plan["head"]
    if plan["commit_message"]:
        with tempfile.TemporaryDirectory(dir=store.data) as tmp:
            tree = _snapshot(git, plan, Path(tmp), False)
            require(tree == plan["tree"], CHANGED)
        git.tools.overlay = None
        parents = ["-p", sha] if sha and not plan["orphan"] else []
        sha = git.text("commit-tree", tree, *parents, "-m", plan["commit_message"])
    require(_head(git) == plan["head"] and git.text("branch", "--show-current") == plan["current"], CHANGED)
    if plan["commit_message"] or not plan["current"]:
        local = plan["current"] if plan["current"] and not plan["orphan"] else plan["branch"]
        ref = "refs/heads/" + local
        previous = plan["head"] if not plan["orphan"] and plan["current"] else ""
        git.run("update-ref", "--no-deref", ref, sha, previous or "0"*40)
        if plan["current"] != local:
            git.run("symbolic-ref", "HEAD", ref)
        git.run("read-tree", sha)
    if plan["mode"] == "new":
        exe, gh = send.gh_command(config, runner, timeout=30)
        info = json.loads(gh([exe, "api", "user/repos", "--method", "POST", "-f", "name=" + key.split("/")[1],
                              "-F", "private=true"]))
        require(info.get("private") is True and info.get("full_name") == key, CHANGED)
        with projects.edit(store) as db:
            db.setdefault("created", {})[key] = str(folder)
    if plan["mode"]:
        git.run("remote", "add", "-t", plan["branch"], plan["remote"], "https://github.com/" + key + ".git")
    if plan["push"]:
        try:
            _push(git, plan, sha)
        except (RuntimeError, OSError, ValueError) as exc:
            raise ValueError(f"推送失败，本地存档和远端 {key} 已保留，请重新预览重试") from exc
    if plan["track"]:
        _track(git, plan, sha)
    return sha
