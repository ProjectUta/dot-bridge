"""群组加入、关联与移除。命令行和窗口共用这些事务。"""
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

import install_snapshot as installer

from . import bridgeroot, bridgetemplate, changes, history, hooks, i18n, locations, repoinfo, settings as prefs
from .executable import ROOT
from .gitio import Git, GitError
from .groups import delivery_guard, group_github, group_key, group_label, groups_of_repo, normalize
from .parser import MEMBER_NAME, Membership
from .send import check_origin, gh_command
from .settings import PER_GROUP, WORK
from .state import (GROUP_ITEM_FIELDS, GROUP_STATE_FIELDS, REPO_STATE_FIELDS, FileLock, _plain_directory, _mutex,
                    group_item_lists, read_json, safe_child as _safe_child, write_json)


def shown(text, lang):
    """A Chinese sentence as the window shows it in lang. The command line passes no lang and keeps it."""
    return text if lang is None else i18n.diagnostic(text, lang)


def readable_versions(major):
    return frozenset(range(max(1, major - 1), major + 1))


SUPPORTED_VERSIONS = readable_versions(bridgetemplate.PUBLISHED[-1]["major"])


def parse_link(link):
    if isinstance(link, str) and link.startswith("github.com/"):
        link = "https://" + link
    if not isinstance(link, str) or not re.fullmatch(
            r"(?:https://github\.com/|git@github\.com:)?[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", link):
        raise ValueError("请输入 GitHub HTTPS 链接、SSH 链接或 owner/repo")
    repo = {"github": link}
    normalize(repo)
    return repo["key"]


def github_repo(url):
    """The "owner/name" a remote's URL names on GitHub; None for one that is elsewhere (or empty). It is read as Git
    and GitHub take it, and as a group's own clone is checked (send._origin_target): https://github.com/,
    git@github.com: or ssh://git@github.com/, in any case; one slash at the end names the same repository
    (".../chat/", ".../chat.git/": owner/chat). So wherever a remote is read: linking, the folders suggested, a
    device card's repository and a project sent as one. ValueError, as parse_link, for one on GitHub that is no
    repository's address (more path)."""
    on_github = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)(.*)", url,
                             re.IGNORECASE | re.ASCII | re.DOTALL)
    if not on_github:
        return None
    return parse_link("https://github.com/" + on_github[1].removesuffix("/"))


def _configured(path):
    """A group's folder as config.json has it, resolved (swall.locations.resolve_config_value)."""
    return locations.resolve_config_value(path, ROOT)


def project_folder(entry, info=None):
    # The transport clone (path) is separate from the user's Git worktree. info: the group's (groupinfo.of), for its
    # name as the user reads it.
    value = entry.get("workdir")
    folder = Path(value) if isinstance(value, str) and value else None
    linked = bool(folder and folder.is_absolute())
    exists = False
    if linked:
        try:
            # check_workdir gives canonical paths. Refuse redirected links/junctions.
            exists = folder.resolve(strict=True) == folder and folder.is_dir()
        except (OSError, ValueError, RuntimeError):
            pass
    return dict(group=group_key(entry), label=group_label(entry, info), path=str(folder) if linked else None,
                exists=exists, linked=linked)


def clone_path(store, key):
    return _safe_child(store.data, "groups", changes._digest(key), "repo")


def _overlap(first, second):
    return first.is_relative_to(second) or second.is_relative_to(first)


def _clone_error():
    return i18n.coded(ValueError("请选择新目录、空目录或此仓库的克隆根目录"), "clone_invalid")


def subgroup_clone_error():
    return i18n.coded(ValueError("小群需要独立的稀疏克隆，请留空克隆目录或选择新目录或空目录。已有工作树可以关联为工作目录。"),
                      "subgroup_own_clone")


def clone_destination(store, key, value=None, *, github, staging=None):
    """(folder, whether it is a clone to use as it is) for the clone of the group key: value, a folder the user
    chose, or Dot Bridge's own. A clone that is there already must be one of the repository github."""
    invalid = subgroup_clone_error if key.count("/") == 2 else _clone_error
    default = clone_path(store, key)
    if value is None:
        dest = default
    else:
        if not isinstance(value, (str, Path)) or not str(value).isprintable() or not Path(value).is_absolute():
            raise invalid()
        dest = Path(value)
        if _configured(dest) != dest or (dest != default and _overlap(dest, store.data.resolve())):
            raise invalid()
    if dest == default:
        if dest.parent.exists():
            raise i18n.coded(ValueError("克隆目标已存在"), "clone_exists")
        return dest, False
    if not os.path.lexists(dest):
        parent = next((p for p in dest.parents if os.path.lexists(p)), None)
        if parent is None or not _plain_directory(parent):
            raise invalid()
        return dest, False
    if not _plain_directory(dest):
        raise invalid()
    if not any(item != staging for item in dest.iterdir()):
        return dest, False
    if key.count("/") == 2:
        raise subgroup_clone_error()
    try:
        _clone_root(dest, github)
        check_origin(Git(dest, create_hooks=False), github)
    except (OSError, RuntimeError, ValueError) as error:
        raise invalid() from error
    return dest, True


@contextmanager
def clone_stage(store, key, dest, preview):
    # Preview never creates the chosen folder. Publish on its own volume.
    if preview:
        parent = locations.root_of_data(store.data)
    elif dest == clone_path(store, key):
        parent = dest.parent.parent
    else:
        parent = dest
    with ExitStack() as cleanup:
        for directory in reversed((parent, *parent.parents)):
            if not directory.exists():
                directory.mkdir()
                cleanup.callback(_remove_empty, directory)
        yield Path(cleanup.enter_context(tempfile.TemporaryDirectory(dir=parent)))


# Why a folder is not taken as a group's working folder: the code, by which the window tells that it is the folder
# that was refused, and the sentence, said in the window's language (i18n.diagnostic). Written here only; what refuses
# a folder without the code (a clone's place, a device card's project) takes its sentence from here. Claude settings
# that cannot be written in the folder have codes of their own (swall.hooks): the folder itself is fine then.
WORKDIR_REFUSED = {
    "root": ("workdir_invalid", "该文件夹不在任何 Git 项目里，请选你平时打开这个项目的文件夹"),
    "missing": ("workdir_invalid", "找不到该文件夹"),
    "wide": ("workdir_invalid", "工作目录不能是用户主目录或磁盘根目录"),
    "install": ("workdir_overlap", "工作目录不能与 Dot Bridge 安装目录重叠"),
    "data": ("workdir_overlap", "工作目录不能与 Dot Bridge 数据目录重叠"),
    "clone": ("workdir_overlap", "工作目录与 Dot Bridge 克隆重叠"),
    "group": ("workdir_overlap", "路径与其他群组的目录重叠"),
    "origin": ("workdir_mismatch", "该文件夹里是别的 Git 仓库，不是这个群的（origin 对不上）"),
    "broad": ("workdir_too_broad", "该文件夹不是 Git 工作树，它的下一层却有 Git 项目：写在这里的说明会被下面所有项目的会话读到。"
                                   "请选其中一个项目，或单独建一个文件夹"),
    "repo": ("workdir_repo_conflict", "该文件夹已关联另一个仓库的群，不同仓库的群不能共用一个文件夹"),
    "me": ("workdir_me_conflict", "你在该文件夹已关联的群里用的是另一个成员名，一个文件夹只能用一个成员名"),
}


def _refused(why):
    code, words = WORKDIR_REFUSED[why]
    return i18n.coded(ValueError(words), code)


def not_a_folder(lang):
    """For what was typed in the window and is no absolute path of a folder: refused before any other check."""
    return i18n.coded(ValueError(i18n.t("workdir_invalid", lang)), "workdir_invalid")


def misplaced(path, home, root):
    """Why no working folder may be at path, whatever is in it (a key of WORKDIR_REFUSED), else None: it is the root
    of a drive or the home folder, or in or around the installation (root; None: not looked at) other than in its
    work folder, which is kept for working folders. All of them resolved. swall.workdirs suggests none of these."""
    if path.parent == path or path == home:
        return "wide"
    if root is not None and _overlap(path, root) and not path.is_relative_to(root / WORK):
        return "install"
    return None


def _holds_projects(path):
    """Whether folders directly in path are Git working trees while path is none itself: instructions written there
    would be read by the sessions in all of them (Claude Code reads the CLAUDE.local.md of the folders above)."""
    if os.path.lexists(path / ".git"):
        return False
    try:
        with os.scandir(path) as entries:
            return any(entry.is_dir() and os.path.lexists(os.path.join(entry.path, ".git")) for entry in entries)
    except OSError:
        raise _refused("missing") from None


def _not_shared(entry, other):
    """Why the group entry may not work in the folder another group, other, works in (a key of WORKDIR_REFUSED), else
    None. Groups of one repository may, under one member name (the folder has one BRIDGE_ME): whoever reads one can
    read the other, so a session there crosses no border. The default groups of two repositories never could, and are
    told so as before. entry: its configuration entry, or what is known of it while joining (me may come later)."""
    if entry is None or not (entry.get("subgroup") or other.get("subgroup")):
        return "group"
    if group_github(entry).casefold() != group_github(other).casefold():
        return "repo"
    names = {str(r["me"]).strip().casefold() for r in (entry, other) if r.get("me")}
    return "me" if len(names) > 1 else None


def _check_locations(store, repos, dest, folder=None, current=None, entry=None):
    """dest, the place of a group's clone, and folder, its working folder, against the folders of the groups in repos
    (all but current, the group's own entry), Dot Bridge's data and each other: none in or around another. Only a
    folder that groups work in (locations.linked_groups) may be shared, whole, with entry, the group folder is for,
    where _not_shared has nothing against it; and so may dest, where it is the clone an old whole-repository group
    (current) works in itself."""
    others = [other for other in repos if other is not current]
    sharing = locations.linked_groups({"repos": others}, folder, ROOT) if folder else []
    own = dest is not None and current is not None and any(
        row is current for row in locations.linked_groups({"repos": [current]}, dest, ROOT))
    beside = [other for other in locations.linked_groups({"repos": others}, dest, ROOT)
              if _not_shared(current, other) is None] if own else []
    for other in others:
        for field in ("path", "workdir"):
            if other.get(field):
                path = _configured(other[field])
                if dest is not None and _overlap(path, dest) and not (
                        path == dest and any(other is row for row in beside)):
                    raise ValueError(WORKDIR_REFUSED["group"][1])
                if folder and _overlap(path, folder) and not (path == folder and any(other is row for row in sharing)):
                    raise _refused("group")
    for other in sharing:
        why = _not_shared(entry, other)
        if why:
            raise _refused(why)
    if folder and _overlap(folder, store.data.resolve()):
        raise _refused("data")
    if folder and dest is not None and _overlap(folder, dest):
        raise _refused("clone")


def check_workdir(folder, key=None, *, offline=False, remote="origin", store=None, repos=(), clone=None, current=None,
                  entry=None):
    """The folder, resolved, when it may be a group's working folder; else ValueError, coded as in WORKDIR_REFUSED.
    The one check of a working folder: when joining, creating a bridge and linking (the working folder card, the setup
    wizard's last step, the handoff dialog, link-workdir), for a device card's project folder, and for the folder a
    handoff works in (handoff._usable_folder, offline).

    It is there, a folder, and not misplaced. Then by the group it is for (entry: its configuration entry, or what is
    known of it while joining; None: as for a default group):
    - a repository's default group: unless offline (no Git process then, and nothing in the folder is looked at), a
      clone of the group's repository on GitHub (key; None: of any). Any folder in it will do: the root of the clone is
      what is checked and returned, so nobody has to know which folder that is. remote: the remote that is the
      repository (a device card's project folder may have it as Dot Bridge's own remote);
    - another group of the repository (subgroup): any folder, another project's or none of Git's (a small project
      borrows the group), but not one with projects in it (_holds_projects).
    With store, it also has nothing in common with Dot Bridge's data, with clone (the group's own; None: not known yet)
    and with the folders of the other groups in repos (all but current, the group's entry), but that groups of one
    repository may work in one folder (_check_locations)."""
    if not isinstance(folder, (str, Path)) or not str(folder).strip():
        raise _refused("root")
    try:
        path = Path(folder).expanduser().resolve(strict=True)
        if not path.is_dir():
            raise FileNotFoundError(path)
    except (OSError, RuntimeError, ValueError):
        raise _refused("missing") from None
    why = misplaced(path, Path.home().resolve(), ROOT)
    if why:
        raise _refused(why)
    if entry is not None and entry.get("subgroup"):
        if _holds_projects(path):
            raise _refused("broad")
    elif not offline:
        path = _clone_root(path, key, remote, inside=True)
    if store is not None:
        _check_locations(store, repos, clone, path, current, entry)
    return path


def check_folders(store, repos, entry, clone, workdir=None, current=None):
    """The folders of a group being joined, created or linked (entry: what is known of it): the working folder chosen
    for it, resolved (check_workdir), None without one; the place of its clone is looked at either way."""
    if workdir is not None:
        return check_workdir(workdir, group_github(entry), store=store, repos=repos, clone=clone, current=current,
                             entry=entry)
    _check_locations(store, repos, clone, current=current)
    return None


def check_default_workdir(folder, lang):
    """The default working folder, as the setup wizard saves it: the absolute path of any folder, there already or
    to be made in one that is (saving makes none). It only says where the folder picker opens and where clones are
    looked for, so check_workdir's rules are not for it."""
    try:
        valid = (isinstance(folder, str) and folder.isprintable() and Path(folder).is_absolute()
                 and (Path(folder).is_dir() or (not Path(folder).exists() and Path(folder).parent.is_dir())))
    except (OSError, ValueError):
        valid = False
    if not valid:
        raise not_a_folder(lang)


def _clone_root(path, key, remote="origin", *, inside=False):
    """The root of the clone of key that path is, or with inside is in. A folder inside is another one than what was
    checked before, so where it is, is looked at again (misplaced: a home folder kept in Git, say)."""
    git = Git(path, create_hooks=False)
    try:
        top = git.text("rev-parse", "--show-toplevel")
    except GitError:
        top = ""
    top = Path(top).resolve() if top else None
    if top is None or top != path and not inside:
        raise _refused("root")
    why = misplaced(top, Path.home().resolve(), ROOT) if top != path else None
    if why:
        raise _refused(why)
    actual = _remote_repo(git, remote)
    if actual is None or key is not None and actual.casefold() != key.casefold():
        raise _refused("origin")
    return top


def _remote_repo(git, remote="origin"):
    """The repository on GitHub that a remote of a folder is (github_repo); None without one."""
    origin = git.run("config", "--get", f"remote.{remote}.url", check=False).stdout.decode("utf-8", "replace").strip()
    try:
        return github_repo(origin)
    except ValueError:
        return None   # it is the folder that is refused: nobody typed this link


def borrowed(folder, github):
    """Whether a folder a group of the repository github works in is another project's: its origin is not that
    repository, or it is in no Git working tree."""
    try:
        actual = _remote_repo(Git(folder, create_hooks=False))
    except (GitError, OSError, ValueError):
        actual = None
    return actual is None or actual.casefold() != github.casefold()


def _find(config, key):
    if not isinstance(key, str) or not key:
        raise ValueError("群组键无效")
    return next((r for r in config["repos"] if group_key(r).casefold() == key.casefold()), None)


def _read_config(path):
    return locations.read_config(path)


def _lookup(config, link, runner, *, for_invite=False, store=None):
    """GitHub's answer for the repository link: its owner/name as GitHub writes it, the whole answer, and gh.
    With store, whether it is public is kept for the groups of config in it (repoinfo.note); only a record: when
    the state cannot be written the lookup still answers, and the next one keeps it."""
    slug = parse_link(link)
    program, run = gh_command(config, runner, timeout=20)
    try:
        info = json.loads(run([program, "api", "repos/" + slug]))
    except (RuntimeError, OSError, ValueError) as error:
        raise ValueError("无法读取 GitHub 仓库，请检查仓库是否存在及读取权限") from error
    if not isinstance(info, dict) or not isinstance(info.get("permissions"), dict):
        raise ValueError("GitHub 未返回仓库权限")
    github = info.get("full_name")
    if parse_link(github) != github:
        raise ValueError("GitHub 返回的仓库名称无效")
    if store is not None:
        try:
            repoinfo.note(store, config, github, info)
        except OSError:
            pass   # the state lock held elsewhere (TimeoutError) or a failed write: kept next time
    if for_invite:
        if info["permissions"].get("admin") is not True:
            raise ValueError("你没有这个仓库的管理员权限，请让仓库管理员邀请")
        if (info.get("owner") or {}).get("type") not in ("User", "Organization"):
            raise ValueError("GitHub 未返回支持的仓库所有者类型")
    return github, info, program, run


def _clone(stage, github, branch):
    git = Git(stage, create_hooks=False)
    if not isinstance(branch, str) or not branch or branch == "@" or branch.startswith("-") or "@{" in branch:
        raise ValueError("分支名无效")
    git.run("check-ref-format", "--branch", branch)
    url = "https://github.com/" + github + ".git"
    if git.text("ls-remote", "--get-url", url) != url:
        raise ValueError("Git 配置重写了克隆源地址")
    git.run("clone", "--no-checkout", "--no-recurse-submodules", "--single-branch",
            "--template=", "--branch", branch, "--", url, "repo", https_only=True)
    repo = Git(stage / "repo", create_hooks=False)
    repo.run("config", "protocol.allow", "never")
    repo.run("config", "protocol.https.allow", "always")
    repo.run("config", "http.followRedirects", "false")
    repo.run("config", "core.sparseCheckout", "true")
    repo.run("config", "core.sparseCheckoutCone", "false")
    repo.run("config", "core.symlinks", "false")
    patterns = repo.repo / ".git/info/sparse-checkout"
    patterns.parent.mkdir(exist_ok=True)
    patterns.write_bytes(bridgeroot.SPARSE)
    return repo


def _clone_group(stage, github, branch, root):
    """_clone for the group whose root is root: its clone checks out that folder alone (bridgeroot.sparse). Nothing
    is checked out yet, so the pattern is in place before anything is."""
    git = _clone(stage, github, branch)
    pattern = bridgeroot.sparse(root)
    if pattern != bridgeroot.SPARSE:
        (git.repo / ".git" / "info" / "sparse-checkout").write_bytes(pattern)
    return git


# The status (a wire value) of the check of a repository with more than one group: it lists them (_listed).
GROUPS_STATUS = "多个群"  # i18n: wire


def _group_rows(config, git, sha, github, push, roots):
    """The groups of the repository github at sha (roots: bridgeroot.group_roots), its default group first: what a
    check lists to join. Each row: group (its folder name, None for the default group), key, label, status (已添加,
    将加入 or 只读加入, as a check of that group says), reason, and info, its GROUP.md as the remote has it: nobody has
    reviewed it, so it is only ever shown as text, next to a word that says so."""
    from . import groupinfo
    from .groups import default_label
    rows = []
    for root in sorted(roots, key=lambda r: (bridgeroot.subgroup_name(r) is not None, r)):
        name = bridgeroot.subgroup_name(root)
        entry = dict(github=github, **({} if name is None else dict(subgroup=name)))
        normalize(entry)
        added = _find(config, entry["key"])
        reason = ""
        if added:
            status = "已添加"  # i18n: wire
        else:
            if not supported_version(git, git.objects(sha, root)):
                reason = "该群协议版本较新，请更新 Dot Bridge"  # i18n: wire
            elif not push:
                reason = "没有推送权限"  # i18n: wire
            status = "只读加入" if reason else "将加入"  # i18n: wire
        try:
            info, _ = groupinfo.read(git, sha, root)
        except (GitError, OSError, ValueError):
            info = None
        rows.append(dict(group=name, key=entry["key"], label=group_label(added) if added else default_label(entry),
                         status=status, reason=reason, info=info))
    return rows


def _listed(config, git, sha, branch, github, info, exposure):
    """The check's answer for a repository that has other groups besides (or instead of) its default one at sha, or
    None for one that has none: the window lists them to join one by one (code "groups"). can_create: a new group may
    be made in it (create_subgroup): there is a default group and the user may push."""
    try:
        roots = bridgeroot.group_roots(git, sha)
        if not any(bridgeroot.subgroup_name(root) for root in roots):
            return None
        push = info["permissions"].get("push") is True
        rows = _group_rows(config, git, sha, github, push, roots)
    except GitError:
        return None
    return dict(ok=True, code="groups", status=GROUPS_STATUS, key=github, github=github, branch=branch,
                exposure=exposure, groups=rows,
                can_create=push and any(row["group"] is None for row in rows))


def protocol_major(git, entries):
    if "VERSION" not in entries:
        return 1
    mode, size, oid = entries["VERSION"]
    if mode not in (b"100644", b"100755") or size > 32:
        return None
    value = git.blobs([oid], max_letter_bytes=32)[oid].strip()
    return int(value) if value.isdigit() else None


def supported_version(git, entries):
    return protocol_major(git, entries) in SUPPORTED_VERSIONS


def managed_clone(store, key, inputs):
    """(path, force) of the clone this installation checks out for the key, or None: old configurations may point
    at a working repository, which is never checked out."""
    if inputs.get("scope") != "bridge":
        return None
    path = Path(inputs["path"]).resolve()
    if path == clone_path(store, key):
        return path, True
    identity = read_json(store.path, {}).get("managed_clones", {}).get(key)
    if identity and identity == _clone_identity(path):
        return path, False
    return None


def update_copy(store, key, inputs, sha):
    """旧配置可指向工作仓库；只有本安装为该键分配的克隆才允许检出。"""
    managed = managed_clone(store, key, inputs)
    if managed:
        _checkout(managed[0], sha, force=managed[1])


def hide_subgroups(store, key, inputs):
    """Leave the other groups' folders (.bridge/groups/) out of a clone made before the sparse pattern excluded
    them: once, for a clone this installation checks out whose pattern is still the original one, then check out
    the approved commit again. Runs under scan.lock. If the folder stays, the original pattern is put back and
    the next scan tries again; until then the review takes that folder as part of the default group's checkout."""
    managed = managed_clone(store, key, inputs)
    if not managed:
        return
    path, force = managed
    patterns = path / ".git" / "info" / "sparse-checkout"
    try:
        if patterns.read_bytes() != bridgeroot.SPARSE_BEFORE:
            return   # already done, or not a pattern this installation wrote
    except OSError:
        return
    folder = path / bridgeroot.GROUPS
    failed = None
    # Under the state lock, as an acknowledgement checks out: neither puts the other's approved commit back.
    with store.edit() as state:
        record = state["repos"].get(key, {})
        try:
            installer.atomic_write(patterns, bridgeroot.SPARSE, temp_dir=patterns.parent)
            if record.get("approved_sha"):
                _checkout(path, record["approved_sha"], force=force)
            if os.path.lexists(folder):
                Git(path).run("sparse-checkout", "reapply")
            if os.path.lexists(folder):
                raise OSError(str(folder))
        except (GitError, OSError, ValueError) as error:
            failed = f"未能从已审副本移出其他群的文件夹，下次扫描重试：{error}"  # i18n: log
            try:
                installer.atomic_write(patterns, bridgeroot.SPARSE_BEFORE, temp_dir=patterns.parent)
            except OSError:
                pass
        logged = record.pop("subgroups_error", None)
        if failed:
            record["subgroups_error"] = failed
    if failed and failed != logged:   # not once a minute while the same thing is in the way
        store.log(failed, key)


def _clone_identity(path):
    metadata = path / ".git"
    if not _plain_directory(metadata):
        return None
    info = metadata.stat()
    return [str(path), info.st_dev, info.st_ino]


def _checkout(path, sha, *, force):
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha):
        raise ValueError("已审提交无效")
    options = ["--force"] if force else []
    Git(path).run("checkout", "--detach", *options, sha, "--")


def _restore(path, original):
    if original is not None and path.exists() and path.read_bytes() == original:
        return
    if original is None:
        path.unlink(missing_ok=True)
    else:
        installer.write_settings_file(path, original)


def _link_hooks(root, folder, me, key, want, rollback, *, preview=False, explicit=False, skipped=None, running=None):
    """The session hooks and BRIDGE_ME for a folder being linked, kept out of Git (hooks.install) when want; running:
    the hooks for running sessions too (None: as they are). Returns whether they are in it. A settings file that Git
    tracks is not written into: when the user asked for the hooks (explicit, the working folder card's tick) that
    fails with the code workdir_tracked, which says why; otherwise the folder is linked without them, and the code
    goes into skipped (a list) for the caller to say once."""
    if not want:
        return False
    try:
        hooks.install(root, folder, me, group=key, preview=preview, rollback=rollback, running=running)
    except ValueError as error:
        if explicit or getattr(error, "ui_code", None) != "workdir_tracked":
            raise
        if skipped is not None:
            skipped.append("workdir_tracked")
        return False
    return True


def add_group(config_path, store, link, *, workdir=None, me=None, branch=None, dry_run=False, gh_runner=None,
              expected_status=None, lang=None, clone_dir=None, group=None):
    """Joins (or checks, dry_run) a group of the repository link: its default group, or with group the one in
    .bridge/groups/<group>, whose branch is by default the one its default group is joined on here. A check without
    group of a repository that has other groups lists them all (_listed, code "groups") and joins none; with only the
    default group it answers as it always has."""
    config = _read_config(config_path)
    github, info, program, gh = _lookup(config, link, gh_runner, store=store)
    asked = dict(github=github) if group is None else dict(github=github, subgroup=group)
    normalize(asked)   # a folder name a group may have, or ValueError
    key, bridge = asked["key"], bridgeroot.bridge_root(asked)   # the default group's key is the repository's name
    named = {} if group is None else dict(group=group)
    exposure = repoinfo.repo_exposure(info)
    if branch is None:
        default = _find(config, github) if group is not None else None
        branch = default["branch"] if default else info.get("default_branch", "main")
    existing = _find(config, key)
    if existing:
        added = dict(ok=True, code="already_added", status="已添加", key=key, github=github, exposure=exposure,  # i18n: wire
                     project_folder=project_folder(existing),
                     can_request=existing.get("readonly_reason") == "没有推送权限"  # i18n: wire
                     and not info["permissions"].get("push"), **named)
        if dry_run and group is None:
            # The other groups as the default group's own clone has them (no new clone, nothing checked out).
            try:
                git = Git(_configured(existing["path"]), create_hooks=False)
                sha = git.pin(existing["branch"], optional=True)
            except (GitError, OSError):
                sha = None
            listed = sha and _listed(config, git, sha, existing["branch"], github, info, exposure)
            if listed:
                return dict(listed, can_request=added["can_request"])
        return added
    dest, reuse = clone_destination(store, key, clone_dir, github=github)
    if group is not None and reuse:
        raise subgroup_clone_error()
    folder = check_folders(store, config["repos"], asked, dest, workdir)
    root = locations.root_of_config(config_path)
    # 未审文件不检出。预检只使用自动清理的临时克隆，发布时在目标卷上暂存。
    with clone_stage(store, key, dest, dry_run or reuse) as stage:
        git = _clone_group(stage, github, branch, bridge)
        sha = git.pin(branch)
        entries = git.objects(sha, bridge)
        if dry_run and group is None and entries.get("groups", (None,))[0] == bridgeroot.TREE:
            listed = _listed(config, git, sha, branch, github, info, exposure)
            if listed:
                return listed
        if group is not None:
            if bridge not in bridgeroot.group_roots(git, sha):
                raise i18n.coded(ValueError("这个仓库里没有这个群"), "no_group")
        elif "DEVICES" in entries:
            raise ValueError("请从“远程会话”加入")
        elif "PROTOCOL.md" not in entries:
            return dict(ok=False, status="no_bridge", key=key, github=github, branch=branch, path=str(dest),
                        reuse=reuse, can_create=info["permissions"].get("push") is True,
                        error=shown("该仓库还没有桥", lang), code="no_bridge", exposure=exposure)
        if entries["PROTOCOL.md"][0] not in (b"100644", b"100755"):
            raise i18n.coded(ValueError("该仓库还没有桥，请使用 create-bridge 建桥"), "create_bridge")
        login = me
        if login is None:
            login = gh([program, "api", "user", "--jq", ".login"]).strip()
            if isinstance(login, bytes):
                login = login.decode("utf-8")
        if not isinstance(login, str) or not MEMBER_NAME.fullmatch(login):
            raise ValueError("无效的 GitHub 用户名")
        members = [m for m in git.roster(sha, bridge) if m.casefold() == login.casefold()]
        if len(members) > 1:
            raise ValueError("成员名单存在大小写重复的身份")
        member = members[0] if members else login
        absent = Membership(git.contracts(sha, bridge).decode()).absent
        reason = ""
        if not supported_version(git, entries):
            reason = "该群协议版本较新，请更新 Dot Bridge"  # i18n: wire
        elif info["permissions"].get("push") is not True:
            reason = "没有推送权限"  # i18n: wire
        entry = dict(key=key, github=github, path=str(dest),
                     workdir=str(folder) if folder else None, me=member, branch=branch, scope="bridge")
        if group is not None:
            entry["subgroup"] = group
        if folder:   # again now that the member's name is known: a folder other groups work in has one
            _check_locations(store, config["repos"], dest, folder, entry=entry)
        needs_roster = not reason and (not members or member in absent)
        if reason:
            entry["readonly"] = True
            entry["readonly_reason"] = reason
        result = dict(ok=True, key=key, github=github, code="readonly" if reason else "ready", reuse=reuse,
                      status="只读加入" if reason else "将加入", reason=reason,  # i18n: wire
                      awaiting_write=False, can_request=reason == "没有推送权限", path=str(dest), workdir=entry["workdir"],  # i18n: wire
                      me=member, branch=branch, scope="bridge", exposure=exposure, **named)
        if dry_run:
            if folder:
                result["session_hooks"] = _link_hooks(root, folder, member, key,
                                                      hooks.wanted_in(root, config, store.data, folder), None, preview=True)
            return result
        if expected_status is not None and expected_status != result["status"]:
            raise ValueError("权限已变化，请重新检查")
        skipped = []
        written = register_clone(config_path, store, entry, git, folder, reuse=reuse, enroll=needs_roster,
                                 skipped=skipped)
        if not written:
            return dict(ok=True, code="already_added", status="已添加", key=key, github=github,  # i18n: wire
                        exposure=exposure, project_folder=project_folder(_find(_read_config(config_path), key)),
                        **named)
        try:   # what the check said is the baseline: a later lookup that finds it public after private says so
            with store.edit() as state:
                repoinfo.remember_repo(state, github, info)
        except OSError:
            pass   # not known yet: the next scan looks it up (invites.follow_up)
        if folder:
            result["session_hooks"] = written == "hooks"
            if skipped:
                # Said once when the group is added: Git tracks the folder's Claude settings, so the reminder is off.
                result["session_hooks_skipped"] = skipped[0]
        if needs_roster:
            from .bridgeadmin import auto_enroll
            try:
                with delivery_guard(entry, store):
                    auto_enroll(config, entry, store, gh_runner)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                store.log(f"自动加入名单待重试：{error}", key)  # i18n: log
        return dict(result, project_folder=project_folder(entry), code="readonly" if reason else "joined", status="只读加入" if reason else "已加入")  # i18n: wire


def register_clone(config_path, store, entry, git, folder, *, created_sha=None, enroll=False, reuse=False,
                   skipped=None):
    """原子发布克隆、配置及建桥者逐字节确认过的基准。带工作目录时按 hooks.wanted 写会话钩子：返回 "hooks"
    表示写了，True 表示登记了、没写钩子，False 表示该群已登记。设置文件被 Git 跟踪而没写时，skipped 里记下原因。"""
    key = entry["key"]
    with (FileLock(store.data / "scan.lock"), _mutex(store.guard),
          _mutex(store.data / ".settings.guard"), ExitStack() as undo):
        config = _read_config(config_path)
        if _find(config, key):
            return False
        dest, existing = clone_destination(store, key, entry["path"], github=group_github(entry),
                                           staging=git.repo.parent)
        if existing != reuse:
            raise _clone_error()
        _check_locations(store, config["repos"], dest, folder, entry=entry)
        writes, files = _remove_plan(store, config, entry, include_clone=False)
        if created_sha and not reuse:
            # Complete the initial checkout in staging so rollback covers it too.
            _checkout(git.repo, created_sha, force=True)
        if reuse:
            # Never replace, check out or delete a user-owned worktree.
            existing_git = Git(dest, create_hooks=False)
            existing_git.check_delivery_refs(entry["branch"])
            existing_git.fetch(entry["branch"])
        elif dest == clone_path(store, key):
            dest.parent.mkdir()
            undo.callback(dest.parent.rmdir)
            git.repo.rename(dest)
            undo.callback(dest.rename, git.repo)
        else:
            # Keep a selected empty directory and its permissions intact.
            if git.repo.parent.parent != dest:
                raise _clone_error()
            for item in list(git.repo.iterdir()):
                target = dest / item.name
                if os.path.lexists(target):
                    raise _clone_error()
                item.rename(target)
                undo.callback(target.rename, item)
            state = writes.setdefault(store.path, read_json(store.path, {}))
            state.setdefault("managed_clones", {})[key] = _clone_identity(dest)
        if enroll:
            state = writes.setdefault(store.path, read_json(store.path, {}))
            state.setdefault("roster_retry", {})[key] = True
        if created_sha:
            state = writes.setdefault(store.path, read_json(store.path, {}))
            # subgroup too: until the first scan, the group's root is read from here (bridgeroot.bridge_root).
            state.setdefault("repos", {})[key] = dict(
                last_sha=created_sha, checked_sha=created_sha, approved_sha=created_sha,
                pending_warnings=[], scan_inputs={k: entry[k] for k in ("scope", "me", "path", "branch", "subgroup")
                                                  if k in entry})
        # Joined or created just now: the group is new here, so it starts in the group list's active band
        # (clientapi.group_order) and not in the quiet fold. A bridge created here has its checked commit already,
        # and its first scan is not a first check (scan._arrived).
        state = writes.setdefault(store.path, read_json(store.path, {}))
        state.setdefault("activity_at", {})[key] = time.time()
        root = locations.root_of_config(config_path)
        written = folder is not None and _link_hooks(root, folder, entry["me"], key,
                                                    hooks.wanted_in(root, config, store.data, folder), undo,
                                                    skipped=skipped)
        config["repos"].append(entry)
        writes[config_path] = config
        _publish(store, writes, files)
        undo.pop_all()
        # CLAUDE.local.md in the new working folder, unless turned off; the sections say the new group.
        hooks.reconcile(root, config, store.data, add=[folder] if folder else ())
    return "hooks" if written else True


def _remove_empty(directory):
    if directory.is_dir() and not any(directory.iterdir()):
        directory.rmdir()


def set_group_label(config_path, store, key, label):
    """The user's own name for the group on this device (groupinfo.check_name), or with nothing but blanks, none: the
    group goes by its name again (groups.group_label). label in the answer is the name it goes by now."""
    from . import groupinfo
    if isinstance(label, str) and not label.strip():
        label = None
    else:
        label = groupinfo.check_name(label)
    state = store.read()   # before the state's lock is taken below
    with FileLock(store.data / "scan.lock"), _mutex(store.guard):
        config = _read_config(config_path)
        entry = _find(config, key)
        if entry is None:
            raise ValueError("群组未添加")
        before = entry.pop("label", None)
        if label is not None:
            entry["label"] = label
        if label != before:
            write_json(config_path, config)
            hooks.reconcile(locations.root_of_config(config_path), config, store.data)   # the sections say the name
        return dict(ok=True, group=group_key(entry), label=group_label(entry, groupinfo.of(state, group_key(entry))))


def apply_project_settings(config_path, config, store, *, turned_on=()):
    """After the user changed project_instructions or global_instructions in the settings: CLAUDE.local.md in the
    working folders and the sections in the global AI files as they say now (hooks.reconcile). turned_on: those of the
    two turned on just now (the global one after the window showed which files get what), so also where the user had
    taken the section out by hand. The session hooks are not this setting's: they are each working folder's own
    tick."""
    with FileLock(store.data / "scan.lock"), _mutex(store.data / ".settings.guard"):
        if config_path.is_file():
            config = _read_config(config_path)
        return hooks.reconcile(locations.root_of_config(config_path), config, store.data, turned_on=turned_on)


def link_workdir(config_path, store, key, workdir, *, session_hooks=None, running_hooks=None, legacy_hooks=False):
    """Links a working folder, or changes it (changing is unlinking the old one first); None unlinks. session_hooks:
    whether the folder gets the letter reminder and BRIDGE_ME (the working folder card's tick; linking the folder
    linked now again with False takes them out, with the hooks for running sessions). None: the folder linked now
    keeps what it has, another one gets the reminder when hooks.wanted_in. running_hooks: the hooks for running
    sessions (the handoff dialog's tick, the card's second one): True writes them, with the reminder where it is
    off; False takes them out of the folder linked now and leaves the reminder; None: as they are (none in another
    folder). What waited for a running session in a folder that no longer takes handoffs in is taken back at once
    (handoff.withdraw_folder). A folder that other groups of the repository work in too keeps what is written in it
    when it is unlinked or changed (hooks.take_back); the ticks are the folder's, so they turn it off for all. A
    borrowed folder that is no longer one to link (projects came into it) can still have its ticks turned off.
    legacy_hooks changes only the ticks in an older whole-repository group's own clone (hooks.legacy_hook_target).
    Recheck the target under lock so a stale card cannot link a folder or change a different clone."""
    if session_hooks is not None and type(session_hooks) is not bool:
        raise ValueError("会话钩子选项必须是布尔值")
    if running_hooks is not None and type(running_hooks) is not bool or session_hooks is False and running_hooks:
        raise ValueError("会话钩子选项必须是布尔值")
    with FileLock(store.data / "scan.lock"), _mutex(store.guard), ExitStack() as undo:
        config = _read_config(config_path)
        entry = _find(config, key)
        if entry is None:
            raise ValueError("群组未添加")
        key = group_key(entry)
        root = locations.root_of_config(config_path)
        dest = _configured(entry["path"])
        previous = hooks.workdir(entry, root) if workdir is not None or entry.get("workdir") else None
        if legacy_hooks:
            if (not hooks.legacy_hook_target(entry) or workdir is None or _configured(workdir) != dest
                    or session_hooks is None and running_hooks is None):
                raise _refused("clone")
            previous = dest
        if (session_hooks is not None or running_hooks is not None) and hooks.load(root) is None:
            # Background maintenance can skip a corrupt registry. A switch must not claim a change it cannot record.
            raise i18n.coded(ValueError(i18n.t("workdir_registry", i18n.current(store.data))), "workdir_settings")
        off = session_hooks is False or running_hooks is False and session_hooks is None   # nothing new is written
        if (off and (legacy_hooks or entry.get("subgroup")) and workdir is not None and previous is not None
                and previous.is_dir() and Path(workdir) == previous):
            folder = previous
        else:
            folder = check_folders(store, config["repos"], entry, None if legacy_hooks else dest, workdir,
                                   current=entry)
        same = previous is not None and previous == folder
        kept = False
        if previous and not same:   # changing or unlinking takes back first
            kept = not hooks.take_back(root, previous, entry.get("me"), undo, config=config, leaving=entry)
        written = running = False
        linking = False
        if folder:
            # Link sends the current reminder value. Changing either tick alone leaves removed instructions out.
            reminder = hooks.active(root, folder) if same else None
            linking = not same or (running_hooks is None and session_hooks in (None, reminder))
            want = True if running_hooks else session_hooks
            if want is None:
                want = reminder if same else hooks.wanted_in(root, config, store.data, folder)
            if session_hooks is False and same:   # turned off: the folder's tick, for every group that works there
                hooks.take_back(root, folder, entry.get("me"), undo)
            elif running_hooks is False and same:
                hooks.drop_running(root, folder, undo)   # only the hooks for running sessions turned off
            written = _link_hooks(root, folder, entry["me"], key, want, undo,
                                  explicit=session_hooks is True or running_hooks is True,
                                  running=True if running_hooks else None)
            if not same and hooks.kept_by(root, config, folder, entry):
                written = hooks.active(root, folder)   # what the other groups there have stays, ticked here or not
            running = written and hooks.active(root, folder, installer.HANDOFF)
        if not legacy_hooks:
            entry["workdir"] = str(folder) if folder else None
            write_json(config_path, config)
        undo.pop_all()
        if not legacy_hooks:
            hooks.reconcile(root, config, store.data, add=[folder] if linking else ())
        status = i18n.t("project_linked" if folder else "workdir_unlinked", i18n.current(store.data))
        result = dict(ok=True, status=status, key=key, workdir=entry.get("workdir"),
                      project_folder=project_folder(entry), session_hooks=written, running_hooks=running)
    if previous and not same:
        _withdraw(store, previous, key if kept else None)
    if folder and not running:
        _withdraw(store, folder)
    return result


def _withdraw(store, folder, group=None):
    """After the change is written (and its locks are let go): what waited for a running session in a working folder
    that no longer takes handoffs in is taken back at once (handoff.withdraw_folder); group: only this one no longer
    works there, so only its own."""
    from . import handoff
    if folder is not None:
        handoff.withdraw_folder(store, folder, group=group)


def unlink_workdir(config_path, store, key):
    """Undoes link_workdir: the group keeps no working folder, and what was written into it is taken back
    (hooks.take_back, hooks.reconcile), and so is what waited there for a running session. A group without one is
    left as it is."""
    return link_workdir(config_path, store, key, None)


def _remove_plan(store, config, entry, *, include_clone=True):
    key = group_key(entry)
    aliases = {key}
    old = entry.get("name")
    if old and not any(r is not entry and old in (r.get("name"), group_key(r)) for r in config["repos"]):
        aliases.add(old)
    state = read_json(_safe_child(store.data, "state.json"), {})
    settings_path = _safe_child(store.data, locations.SETTINGS)
    settings = read_json(settings_path, {})
    files = set()

    def handoff(item):
        # Where a handoff file was before each group had a folder of its own (the folder goes as a whole below).
        path = locations.handoff_dir(store.data.absolute()) / store.handoff_path(item).name
        files.update((path, path.with_suffix(".command")))

    for path in _safe_child(store.data, locations.HANDOFF).glob("*.json"):
        if not re.fullmatch(r"[0-9a-f]{24}\.json", path.name):
            continue
        record = read_json(_safe_child(store.data, locations.HANDOFF, path.name))
        if isinstance(record, dict) and record.get("repo") in aliases:
            files.add(path)
    for path in _safe_child(store.data, "queue").glob("*.json"):
        item = read_json(_safe_child(store.data, "queue", path.name))
        if item["repo"] in aliases:
            files.add(path)
            handoff(item)
    for field in GROUP_STATE_FIELDS:
        for alias in aliases:
            state.get(field, {}).pop(alias, None)
    github = group_github(entry)
    if github and not any(repo is not entry for repo in groups_of_repo(config, github)):
        for field in REPO_STATE_FIELDS:
            state.get(field, {}).pop(github.casefold(), None)
    for token, task in list(state.get("outbox", {}).items()):
        if task["group"] in aliases:
            del state["outbox"][token]
    if "notices" in state:
        state["notices"] = [row for row in state["notices"] if row["key"] not in aliases]
        ids = {row["id"] for row in state["notices"]}
        state["notice_tray"] = [i for i in state.get("notice_tray", []) if i in ids]
    for field in GROUP_ITEM_FIELDS:
        mapping = state.get(field, {})
        for token in list(mapping):
            parts = json.loads(token)
            if parts[0] in aliases:
                if field in ("handled", "handed_off_at", "handoff_backends", "handoffs") and len(parts) == 3:
                    handoff(dict(zip(("repo", "filename", "fingerprint"), parts)))
                del mapping[token]

    def belongs(token):
        parts = json.loads(token)
        return parts[0] in aliases or (parts[0] == "warning" and parts[1] in aliases)

    if "tray_repos" in state:
        state["tray_repos"] = [v for v in state["tray_repos"] if v not in aliases]
    for holder, field in group_item_lists(state):
        holder[field] = [v for v in holder[field] if not belongs(v)]
    remarks = settings.get("remarks", {})
    if remarks and all(isinstance(v, str) for v in remarks.values()):
        if len(config["repos"]) != 1:
            raise ValueError("旧版全局备注无法归属到唯一群组")
        settings["remarks"] = {group_key(config["repos"][0]): remarks}
    for field in PER_GROUP:
        entries = prefs.value(settings, field)
        for alias in aliases:
            entries.pop(alias, None)
    # Joined, it is no longer one to ignore; left later, it is found again (swall.discovery).
    prefs.value(settings, "discovery_ignored").pop(key.casefold(), None)
    for alias in aliases:
        files.update((changes._directory(store, alias), history._cache_path(store.data, alias), store.handoff_dir(alias)))
    from .bridgeadmin import _receipt
    for operation in ("invite", "join-roster", "announce", "leave", "create", "upgrade"):
        files.add(_receipt(store, operation, key))
    path = _configured(entry["path"])
    managed = clone_path(store, key)
    if include_clone and path == managed:
        _check_locations(store, config["repos"], managed.parent, None, current=entry)
        if entry.get("workdir") and _overlap(managed.parent, _configured(entry["workdir"])):
            raise ValueError(WORKDIR_REFUSED["clone"][1])
        files.add(managed.parent)
    writes = {p: v for p, v in ((store.path, state), (settings_path, settings)) if v != read_json(p, {})}
    validated = {_safe_child(store.data, p.relative_to(store.data)) for p in files}
    return writes, {p for p in validated if p.exists()}


def _publish(store, writes, files):
    # 退役的文件先移到同一卷，任一配置替换失败均可按相反顺序还原。
    with ExitStack() as cleanup, ExitStack() as undo:
        if files:
            trash = Path(cleanup.enter_context(tempfile.TemporaryDirectory(dir=store.data)))
            for i, src in enumerate(sorted(files)):
                dst = trash / str(i)
                src.rename(dst)
                undo.callback(dst.rename, src)
        for path, obj in writes.items():
            original = path.read_bytes() if path.exists() else None
            if path == store.path:
                store.save(obj)
            else:
                write_json(path, obj)
            undo.callback(_restore, path, original)
        undo.pop_all()


def remove_group(config_path, store, key, *, dry_run=False):
    with ExitStack() as locks:
        if not dry_run:
            locks.enter_context(FileLock(store.data / "scan.lock"))
        config = _read_config(config_path)
        entry = _find(config, key)
        if entry is None:
            raise ValueError("群组未添加")
        key = group_key(entry)
        if not dry_run:
            locks.enter_context(delivery_guard(entry, store))
            locks.enter_context(_mutex(store.guard))
            locks.enter_context(_mutex(store.data / ".settings.guard"))
            config = _read_config(config_path)   # autohandoff writes it under the state's lock alone
            entry = _find(config, key)
        writes, files = _remove_plan(store, config, entry)
        config["repos"].remove(entry)
        writes[config_path] = config
        kept = False
        with ExitStack() as undo:
            if entry.get("workdir"):
                folder = _configured(entry["workdir"])
                # Without its member name: whether it may share the folder is no question any more.
                _check_locations(store, config["repos"], clone_path(store, key), folder, entry=dict(entry, me=None))
                if not dry_run:   # as unlinking takes it back
                    kept = not hooks.take_back(locations.root_of_config(config_path), folder, entry["me"], undo,
                                               config=config, leaving=entry)
            if dry_run:
                return dict(ok=True, status="将移除", key=key, workdir=entry.get("workdir"),  # i18n: cli
                            files=[str(p) for p in sorted(files | set(writes))])
            _publish(store, writes, files)
            undo.pop_all()
        hooks.reconcile(locations.root_of_config(config_path), config, store.data)   # its folder's section goes
        if clone_path(store, key) in files:
            _remove_empty(clone_path(store, key).parent)
    _withdraw(store, _configured(entry["workdir"]) if entry.get("workdir") else None, key if kept else None)
    return dict(ok=True, status="已移除", key=key)  # i18n: cli



def leave_group(config_path, store, key, *, preview_hash=None, gh_runner=None, lang=None):
    from datetime import datetime
    from . import bridgeadmin, farewell
    from .parser import Membership

    with FileLock(store.data / "scan.lock", stale_after=None):
        config = _read_config(config_path)
        entry = _find(config, key)
        if entry is None:
            raise ValueError("群组未添加")
        key = group_key(entry)
        with delivery_guard(entry, store):
            base = None
            readonly = bool(entry.get("readonly"))
            github, bridge = group_github(entry), bridgeroot.bridge_root(entry)
            if not readonly and github:
                canonical, info, _, _ = _lookup(config, github, gh_runner, store=store)
                if canonical.casefold() != github.casefold():
                    raise ValueError("目标群组不符")
                readonly = info["permissions"].get("push") is not True
            receipt = bridgeadmin._receipt(store, "leave", key)
            now = datetime.now()
            if preview_hash is not None:
                saved = read_json(receipt, {})
                if saved.get("preview_hash") != preview_hash or not saved.get("at"):
                    raise ValueError("退出预览已变化，请重新预览")
                previewed_at = datetime.fromisoformat(saved["at"])
                if previewed_at.date() != now.date():
                    raise ValueError("退出日期已变化，请重新预览")
                now = previewed_at
            if not readonly:
                git = Git(_configured(entry["path"]))
                if github:
                    bridgeadmin._check_origin(git, github)
                base = bridgeadmin._preview_tip(git, entry["branch"])
                readonly = not supported_version(git, git.objects(base, bridge))
            target = dict(entry, path=str(_configured(entry["path"])))
            local = True
            if readonly:
                note, fields = "grp_leave_readonly", {}
            else:
                contracts = git.contracts(base, bridge).decode()
                me = entry["me"]
                members = Membership(contracts)
                local = me not in members.roster or me in members.departed
                note, fields = "grp_leave_absent", {}
                if not local:
                    from .groups import require_writable
                    require_writable(entry, store)
                    farewell.check_identity(target)
                    note, fields = "grp_leave_departed", dict(name=me, date=str(now.date()))
            # The preview hash binds the Chinese wording, so a language switch keeps the preview valid.
            digest = bridgeadmin._hash(["leave", entry, base, local, i18n.t(note, "zh", **fields), str(now.date())])
            if preview_hash is None:
                write_json(receipt, {"preview_hash": digest, "at": now.isoformat()})
                description = i18n.t(note, lang or "zh", **fields)
                folder = hooks.workdir(entry, locations.root_of_config(config_path))
                if folder is not None and hooks.kept_by(locations.root_of_config(config_path), config, folder, entry):
                    folder = None   # other groups work there too: nothing is taken back
                left = None if folder is None else hooks.leaving(locations.root_of_config(config_path), folder)
                if left:
                    # Leaving takes back what this installation wrote into the working folder, as unlinking does.
                    more = i18n.t("grp_leave_workdir" if left == "hook" else "grp_leave_workdir_account", lang or "zh",
                                  folder=str(folder))
                    description = i18n.t("grp_leave_also", lang or "zh", text=description, more=more)
                if folder is not None and hooks.has_section(locations.root_of_config(config_path), folder):
                    more = i18n.t("grp_leave_workdir_rules", lang or "zh", folder=str(folder))
                    description = i18n.t("grp_leave_also", lang or "zh", text=description, more=more)
                if entry.get("subgroup"):   # one group of the repository goes; its clone is its own (clone_path)
                    description = i18n.t("grp_leave_also", lang or "zh", text=description,
                                         more=i18n.t("grp_leave_subgroup", lang or "zh"))
                return dict(ok=True, key=key, preview_hash=digest, description=description, local_only=local)
            if preview_hash != digest:
                raise ValueError("退出预览已变化，请重新预览")
            if not local:
                raw = contracts.encode()
                revised = farewell.mark_departed(raw, me, str(now.date()))
                bridgeadmin.membership_push(git, entry["branch"], bridge, base, raw, revised, store, "退出群聊成员名单",  # i18n: letter
                                            key)
            with _mutex(store.guard), _mutex(store.data / ".settings.guard"), ExitStack() as undo:
                config = _read_config(config_path)   # autohandoff writes it under the state's lock alone
                entry = _find(config, key)
                writes, files = _remove_plan(store, config, entry)
                kept = _leave_hooks(locations.root_of_config(config_path), config, entry, undo)
                config["repos"].remove(entry)
                writes[config_path] = config
                _publish(store, writes, files)
                undo.pop_all()
            hooks.reconcile(locations.root_of_config(config_path), config, store.data)   # its folder's section goes
            _withdraw(store, hooks.workdir(entry, locations.root_of_config(config_path)), key if kept else None)
            return dict(ok=True, key=key, status="已退出", local_only=local)  # i18n: wire


def _leave_hooks(root, config, entry, rollback):
    """Leaving takes back what this installation wrote into the group's working folder, as unlinking does
    (hooks.take_back). Settings it cannot take it out of (a link, a file that does not parse, one it cannot write,
    held by another program) do not stop the leave (the roster may have changed already): what it changed of them goes
    back as it was, the folder stays recorded, and uninstalling tries again and says what to do by hand. Returns
    whether it is all kept, for the other groups that work there."""
    folder = hooks.workdir(entry, root)
    if folder is None:
        return False
    attempt = ExitStack()
    try:
        taken = hooks.take_back(root, folder, entry.get("me"), attempt, config=config, leaving=entry)
    except (OSError, ValueError):
        for step in (attempt.close, lambda: hooks.keep_recorded(root, folder, group_key(entry), rollback)):
            try:
                step()
            except OSError:
                pass   # left as it is: the records of the hook and of BRIDGE_ME, if any, still reach it on uninstalling
        return False
    rollback.push(attempt)   # put back with the rest if leaving fails after this
    return not taken
