"""建桥和邀请的预览、复核及发布。预览凭据只保存在本机。"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import platform as host
import re
import subprocess
import time

from . import groupadmin as admin, groupinfo, i18n, locations, repoinfo, send
from .bridgeroot import DEFAULT_ROOT, bridge_root, group_roots, paths, subgroup_name, tree_alarms
from .bridgetemplate import render_template
from .gitio import Git, checked_sha
from .groups import delivery_guard, group_github, group_key, group_label, normalize, require_writable
from .parser import (MEMBER_NAME, MUTED, Membership, invite_row, parse_absent, parse_roster, refresh_muted,
                     set_member_cell)
from .state import read_json, write_json


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                                     separators=(",", ":")).encode("ascii")).hexdigest()


def _receipt(store, operation, key):
    return admin._safe_child(store.data, "bridge-previews", _hash([operation, key]) + ".json")


def _check_origin(git, github):
    send.check_origin(git, github)


def _load(path, expected):
    if not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError("预览哈希无效")
    receipt = read_json(path)
    if not receipt or receipt.get("preview_hash") != expected:
        raise ValueError("预览哈希不符，请重新预览")
    options = receipt["options"]
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", options["base"]):
        raise ValueError("预览基准无效，请重新预览")
    return options


def _preview(options, changes):
    files = {p: data.decode("utf-8") for p, (_, _, data) in changes.items()}
    modes = {p: [a.decode(), b.decode()] for p, (a, b, _) in changes.items()}
    return dict(ok=True, **options, files=files, preview_hash=_hash([options, files, modes]))


def _check_history(git, start, base, path, *, creating=False, changed="远端成员名单已变化，请重新预览"):
    """Nothing between the two commits touched path: the roster (or GROUP.md, with its own changed), or (creating)
    the folder of the new group."""
    if start == base:
        return
    if not git.is_ancestor(start, base):
        raise ValueError("远端历史已回退或替换，请重新预览")
    if git.text("rev-list", "--full-history", "-1", f"{start}..{base}", "--", path):
        if creating and subgroup_name(path):
            raise ValueError("远端的小群文件夹已变更，请返回编辑并重新预览。若小群已存在，请在侧边栏的“添加”里选择该小群加入。")
        if creating:
            raise ValueError("远端已有桥变更，请改用 add-group 加入")
        raise ValueError(changed)


def _publish(git, options, expected, build, data_dir, message, *, root=DEFAULT_ROOT, creating=False, own=None):
    """root: the group's, where the commit writes (send._verify); creating: it creates that group. own: (store, the
    group's key) for a commit to a group this device is in, pushed as its own (send.push_own)."""
    branch = options["branch"]
    git.require_identity()
    git.check_delivery_refs(branch)
    candidate = None
    previous = git.pin(branch)
    for attempt in range(5):
        git.fetch(branch)
        base = git.pin(branch)
        if not git.is_ancestor(previous, base):
            raise ValueError("远端历史已回退或替换，请重新预览")
        if candidate and git.is_ancestor(candidate, base):
            return candidate
        if attempt == 4:
            break
        changes = build(base)
        if _preview(options, changes)["preview_hash"] != expected:
            raise ValueError("预览哈希不符，请重新预览")
        if not changes:
            return None
        candidate = send._build(git, base, changes, message, data_dir)
        send._verify(git, base, candidate, changes, root=root, create_bridge=creating)
        if (send.push_own(git, branch, base, candidate, *own, changes) if own
                else send.push_candidate(git, branch, base, candidate)):
            return candidate
        previous = base
    raise RuntimeError("推送失败，请重新预览后重试")


def create_bridge(path, store, link, *, platform=None, agents_line=None, branch=None,
                  workdir=None, preview_hash=None, gh_runner=None, clone_dir=None, public_ok=None,
                  name=None, purpose=None, project=None):
    """Preview (no preview_hash) or push the new bridge. A public repository (repoinfo) shows the bridge to anyone:
    the preview says so (exposure) and the push needs public_ok, the user's own tick. Both go into the options the
    preview hash binds (public_ack), and the confirmation looks the repository up again: one that has changed since
    the preview gives the hash mismatch, to preview again. name, purpose, project: the group's GROUP.md (groupinfo),
    by default the repository's name and 开发; bound by the preview as well."""
    config = admin._read_config(path)
    github, info, exe, gh = admin._lookup(config, link, gh_runner, store=store)
    key, root = github, DEFAULT_ROOT   # the repository's default group: its key is the repository's name
    exposure = repoinfo.repo_exposure(info)
    if info["permissions"].get("push") is not True:
        raise ValueError("没有推送权限")
    if admin._find(config, key):
        raise ValueError("群组已添加")
    receipt = _receipt(store, "create", key)
    saved = _load(receipt, preview_hash) if preview_hash is not None else {}
    public_ack = repoinfo.push_ack(exposure, saved if preview_hash is not None else None, public_ok)
    branch = saved.get("branch", info.get("default_branch", "main")) if branch is None else branch
    platform = saved.get("platform", host.system()) if platform is None else platform
    agents_line = saved.get("agents_line", False) if agents_line is None else agents_line
    if type(agents_line) is not bool:
        raise ValueError("建桥提示选项必须是布尔值")
    if name is None and purpose is None and project is None and "group_info" in saved:
        about = saved["group_info"]
    else:
        about = groupinfo.validate(github.split("/")[1][:groupinfo.NAME_MAX] if name is None else name,
                                   "开发" if purpose is None else purpose, project)  # i18n: wire
    login = gh([exe, "api", "user", "--jq", ".login"]).strip()
    me = login.decode() if isinstance(login, bytes) else login
    if clone_dir is None:
        clone_dir = saved.get("clone_dir")
    dest, reuse = admin.clone_destination(store, key, clone_dir, github=github)
    if workdir is None:
        workdir = saved.get("workdir")
    folder = admin.check_folders(store, config["repos"], dict(key=key, github=github, me=me), dest, workdir)
    if folder:   # what register_clone writes into it, checked first (a settings file that cannot be merged)
        install = locations.root_of_config(path)
        admin._link_hooks(install, folder, me, key, admin.hooks.wanted_in(install, config, store.data, folder), None,
                          preview=True)
    with admin.clone_stage(store, key, dest, not saved or reuse) as tmp:
        git = admin._clone(tmp, github, branch)
        _check_origin(git, github)
        start = saved.get("base", git.pin(branch))
        preview_folder = str(folder) if folder else None
        options = dict(key=key, branch=branch, base=start, me=me, platform=platform,
                       agents_line=agents_line, workdir=preview_folder, clone_dir=str(dest), reuse=reuse,
                       exposure=exposure, public_ack=public_ack, group_info=about)

        def build(base):
            _check_history(git, start, base, root, creating=True)
            send.require_new_bridge(git, base)
            changes = {p: (b"000000", b"100644", data) for p, data in render_template(me, platform, root).items()}
            changes[paths(root).group_info] = (b"000000", b"100644", groupinfo.render(about))
            if agents_line:
                changes["AGENTS.md"] = send.agents_append(git, base)
            return changes

        if preview_hash is None:
            result = _preview(options, build(start))
            write_json(receipt, dict(options=options, preview_hash=result["preview_hash"]))
            return dict(result, code="ready")
        sha = _publish(git, options, preview_hash, build, tmp, "创建群聊桥", root=root, creating=True)  # i18n: letter
        entry = dict(key=key, github=github, branch=branch, path=str(dest),
                     me=me, scope="bridge", workdir=str(folder) if folder else None)
        try:
            if not admin.register_clone(path, store, entry, git, folder, created_sha=sha, reuse=reuse):
                raise ValueError("群组已被另一个窗口加入")
        except Exception as error:
            raise RuntimeError(f"桥已推送，本机登记失败，请用 add-group 加入：{error}") from error
        try:   # the baseline, as shown in the preview (groupadmin.add_group does the same)
            with store.edit() as state:
                repoinfo.remember_repo(state, github, info)
        except OSError:
            pass
        try:   # its GROUP.md is reviewed already, the creator's own (register_clone): shown at once
            groupinfo.refresh(store, key, entry)
        except (OSError, ValueError, RuntimeError):
            pass
        shown = groupinfo.of(store.read(), key)   # the name the window shows from now on (label), as the sidebar does
        return dict(ok=True, key=key, code="created", status="已建桥", sha=sha, label=group_label(entry, shown),  # i18n: wire
                    project_folder=admin.project_folder(entry, shown), path=str(dest), reuse=reuse)


def create_subgroup(path, store, link, group, *, platform=None, branch=None, workdir=None, preview_hash=None,
                    gh_runner=None, clone_dir=None, public_ok=None, name=None, purpose=None, project=None):
    """Preview (no preview_hash) or push a new group in the repository link, beside its default group: in
    .bridge/groups/<group> (a lowercase folder name, bridgeroot.NAME), with the files a new group starts with and its
    GROUP.md (name, by default the folder's; purpose, by default 开发; project), and nothing else (send._verify). It
    gets a clone of its own here (groupadmin._clone_group), on the branch its default group is joined on here unless
    branch says otherwise. As create_bridge: a public repository needs public_ok, the user's tick, and every member of
    the repository can read the new group's letters (subgroup_preview_lines)."""
    config = admin._read_config(path)
    github, info, exe, gh = admin._lookup(config, link, gh_runner, store=store)
    entry = dict(github=github, subgroup=group)
    normalize(entry)   # the folder name, or ValueError
    key, root = entry["key"], bridge_root(entry)
    exposure = repoinfo.repo_exposure(info)
    if info["permissions"].get("push") is not True:
        raise ValueError("没有推送权限")
    if admin._find(config, key):
        raise ValueError("群组已添加")
    receipt = _receipt(store, "create", key)
    saved = _load(receipt, preview_hash) if preview_hash is not None else {}
    public_ack = repoinfo.push_ack(exposure, saved if preview_hash is not None else None, public_ok)
    default = admin._find(config, github)   # the repository's default group, when it is joined here
    if branch is None:
        branch = saved.get("branch") or (default["branch"] if default else info.get("default_branch", "main"))
    platform = saved.get("platform", host.system()) if platform is None else platform
    if name is None and purpose is None and project is None and "group_info" in saved:
        about = saved["group_info"]
    else:
        about = groupinfo.validate(group if name is None else name, "开发" if purpose is None else purpose,  # i18n: wire
                                   project)
    login = gh([exe, "api", "user", "--jq", ".login"]).strip()
    me = login.decode() if isinstance(login, bytes) else login
    if clone_dir is None:
        clone_dir = saved.get("clone_dir")
    dest, reuse = admin.clone_destination(store, key, clone_dir, github=github)
    if reuse:
        raise admin.subgroup_clone_error()
    if workdir is None:
        workdir = saved.get("workdir")
    folder = admin.check_folders(store, config["repos"], dict(entry, me=me), dest, workdir)
    if folder:
        install = locations.root_of_config(path)
        admin._link_hooks(install, folder, me, key, admin.hooks.wanted_in(install, config, store.data, folder), None,
                          preview=True)
    with admin.clone_stage(store, key, dest, not saved) as tmp:
        git = admin._clone_group(tmp, github, branch, root)
        _check_origin(git, github)
        start = saved.get("base", git.pin(branch))
        options = dict(key=key, group=group, branch=branch, base=start, me=me, platform=platform,
                       workdir=str(folder) if folder else None, clone_dir=str(dest), reuse=reuse,
                       exposure=exposure, public_ack=public_ack, group_info=about)

        def build(base):
            _check_history(git, start, base, root, creating=True)
            send.require_new_subgroup(git, base, root)
            changes = {p: (b"000000", b"100644", data) for p, data in render_template(me, platform, root).items()}
            changes[paths(root).group_info] = (b"000000", b"100644", groupinfo.render(about))
            return changes

        if preview_hash is None:
            result = _preview(options, build(start))
            write_json(receipt, dict(options=options, preview_hash=result["preview_hash"]))
            return dict(result, code="ready")
        # The push is this device's own also where the default group's review sees the new folder (an older entry of
        # the whole repository, a clone of the user's own): it does not warn this device there (scan.warnings_since).
        sha = _publish(git, options, preview_hash, build, tmp, "创建子群", root=root, creating=True,  # i18n: letter
                       own=(store, group_key(default)) if default else None)
        entry = dict(key=key, github=github, branch=branch, path=str(dest), me=me, scope="bridge",
                     workdir=str(folder) if folder else None, subgroup=group)
        try:
            if not admin.register_clone(path, store, entry, git, folder, created_sha=sha, reuse=reuse):
                raise ValueError("群组已被另一个窗口加入")
        except Exception as error:
            raise RuntimeError(f"子群已推送，本机登记失败，请用 add-group --group 加入：{error}") from error
        try:
            with store.edit() as state:
                repoinfo.remember_repo(state, github, info)
        except OSError:
            pass
        try:
            groupinfo.refresh(store, key, entry)
        except (OSError, ValueError, RuntimeError):
            pass
        receipt.unlink(missing_ok=True)
        shown = groupinfo.of(store.read(), key)
        return dict(ok=True, key=key, group=group, code="created", status="已建桥", sha=sha,  # i18n: wire
                    label=group_label(entry, shown), project_folder=admin.project_folder(entry, shown),
                    path=str(dest), reuse=reuse)


def subgroup_preview_lines(lang):
    """What the preview of a new group in a repository says every time, in lang: whoever can read the repository can
    read the group, and a member on a version that does not know such groups takes each of its changes for a warning.
    The window says the same in its own words (groupadmin.subgroup_*)."""
    return [i18n.t("grp_subgroup_shared", lang), i18n.t("grp_subgroup_old_versions", lang)]


def reads_every_group(lang, **fields):
    """The one sentence that a person given access to a repository (an invitation to it, a request for write access
    granted) can read the letters of every group in it, not only the one they are asked into."""
    return i18n.t("grp_reads_every_group", lang, **fields)


@contextmanager
def _write_target(path, store, key, *, writable=True):
    config = admin._read_config(path)
    repo = admin._find(config, key)
    if not repo:
        raise ValueError("群组未添加")
    key = group_key(repo)
    with delivery_guard(repo, store):
        config = admin._read_config(path)
        current = admin._find(config, key)
        if repo != current:
            raise ValueError("群组配置已变化，请重新预览")
        if writable:
            require_writable(repo, store)
        git = Git(admin._configured(repo["path"]))
        admin._check_locations(store, config["repos"], git.repo, current=current)
        if repo.get("github"):
            _check_origin(git, group_github(repo))
        yield config, repo, git


def _preview_tip(git, branch):
    git.check_delivery_refs(branch)
    previous = git.pin(branch, optional=True)
    git.fetch(branch)
    tip = git.pin(branch)
    if previous and not git.is_ancestor(previous, tip):
        raise ValueError("远端历史已回退或替换，请重新预览")
    return tip


def _reviewed_base(repo, store):
    record = store.read()["repos"].get(group_key(repo), {})
    approved = record.get("approved_sha")
    if (not approved and repo.get("scope") != "bridge"
            and record.get("pending_warnings") == [] and not record.get("scan_incomplete")):
        approved = checked_sha(record)
    if not isinstance(approved, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", approved):
        raise ValueError("请先确认群组的已审基准")
    return approved


def _members_at(git, repo, store, base):
    approved, root = _reviewed_base(repo, store), bridge_root(repo)
    entries = git.objects(base, root)
    if not admin.supported_version(git, entries):
        raise ValueError("该群协议版本较新，只读加入，请更新 Dot Bridge")
    if (not git.is_ancestor(approved, base)
            or entries.get("contracts.md") != git.objects(approved, root).get("contracts.md")):
        raise ValueError("远端成员名单已变化，请审核后重新预览")
    return git.contracts(base, root)


def invite(path, store, key, login, *, preview_hash=None, gh_runner=None, lang=None):
    from .invites import collaborator, invite_comment
    if not isinstance(login, str) or not MEMBER_NAME.fullmatch(login):
        raise ValueError("无效的 GitHub 用户名")
    with _write_target(path, store, key, writable=False) as (config, repo, git):
        key, github = group_key(repo), group_github(repo)
        canonical, info, exe, gh = admin._lookup(config, github, gh_runner, for_invite=True, store=store)
        if canonical.casefold() != github.casefold():
            raise ValueError("目标群组不符")
        require_writable(repo, store)
        try:
            user = json.loads(gh([exe, "api", "users/" + login]))
        except (RuntimeError, ValueError, OSError) as error:
            raise ValueError("无法验证 GitHub 用户，请检查账号和连接") from error
        if (not isinstance(user, dict) or not isinstance(user.get("login"), str)
                or user["login"].casefold() != login.casefold()):
            raise ValueError("未找到该 GitHub 用户")
        branch = repo["branch"]
        receipt = _receipt(store, "invite", key)
        tip = _preview_tip(git, branch)
        start = _load(receipt, preview_hash)["base"] if preview_hash is not None else tip
        _check_history(git, start, tip, paths(bridge_root(repo)).contracts)
        raw = _members_at(git, repo, store, tip).decode()
        if login.casefold() in {n.casefold() for n in Membership(raw).active}:
            raise ValueError("他已经在群里了")
        endpoint = f"repos/{github}/collaborators/{login}"
        # Access is to the repository: with another group in it, they can read that one's letters too.
        shared = repo.get("subgroup") or len(group_roots(git, tip)) > 1
        if collaborator(exe, gh, endpoint):
            if not shared:
                raise ValueError("他已经能访问这个仓库")
            # A repository of more than one group they can read already (through another of them, say): there is
            # nothing to send. They join this group themselves (add-group, or the list of the repository's groups in
            # the window); once they have reviewed it there, their own Dot Bridge adds their row to its roster
            # (auto_enroll).
            receipt.unlink(missing_ok=True)
            group = repo.get("subgroup")
            message = (i18n.t("grp_invite_collaborator", lang or "zh", name=login, repo=github, group=group) if group
                       else i18n.t("grp_invite_collaborator_default", lang or "zh", name=login, repo=github))
            return dict(ok=True, key=key, login=login, code="collaborator", github_invite=None, message=message)
        if login.casefold() in store.read().get("pending_invites", {}).get(key, {}):
            raise ValueError("本机已有该成员的待办邀请")
        owner_type = info["owner"]["type"]
        personal = owner_type == "User"
        note = "grp_invite_note_personal" if personal else "grp_invite_note"
        comment = invite_comment(github, login, personal=personal, group=repo.get("subgroup"))

        def said(lang):
            text = i18n.t(note, lang, name=login)
            return i18n.t("grp_invite_note_shared", lang, text=text, more=reads_every_group(lang, name=login)) \
                if shared else text

        # The preview hash binds the Chinese note; the window gets it in its own language.
        options = dict(key=key, branch=branch, base=start, login=login, owner_type=owner_type,
                       github_invite_note=said("zh"), github_invite_comment=comment)
        result = _preview(options, {})
        if preview_hash is None:
            write_json(receipt, dict(options=options, preview_hash=result["preview_hash"]))
            return dict(result, github_invite_note=said(lang or "zh"))
        if result["preview_hash"] != preview_hash:
            raise ValueError("预览哈希不符，请重新预览")
        with store.edit() as state:
            pending = state.setdefault("pending_invites", {}).setdefault(key, {})
            pending[login.casefold()] = dict(login=login, invited_at=time.time(), unconfirmed=True,
                                             stage="accepted_write" if personal else "invited")
        gh([exe, "api", "-X", "PUT", endpoint] + ([] if personal else ["-f", "permission=pull"]))
        with store.edit() as state:
            state["pending_invites"][key][login.casefold()].pop("unconfirmed", None)
        receipt.unlink(missing_ok=True)
        result = dict(ok=True, key=key, status="已邀请", github_invite="sent", sha=None)  # i18n: wire
        if lang is not None:
            # status is an API value; the window shows this message. The command line keeps its output.
            result["message"] = i18n.t("grp_invite_sent", lang, name=login)
        return result


def _roster_reviewed(git, repo, store, base, entries):
    """远端名单与本机已审基准一致才可自动登记；没有已审基准也算未审。"""
    try:
        approved = _reviewed_base(repo, store)
    except ValueError:
        return False
    return (git.is_ancestor(approved, base)
            and entries.get("contracts.md") == git.objects(approved, bridge_root(repo)).get("contracts.md"))


def membership_push(git, branch, root, base, raw, revised, store, message, key=None):
    """只发布本人名单行（群根 root 下的名单）；名单在 fetch 后变化则交给下一次操作重试。key：本群的键，推送算本机
    自己的（send.push_own），本机的扫描不为它告警。"""
    options = dict(branch=branch, base=base)
    path = paths(root).contracts

    def build(tip):
        _check_history(git, base, tip, path)
        entries = git.objects(tip, root)
        if not admin.supported_version(git, entries) or git.contracts(tip, root) != raw:
            raise ValueError("远端桥版本或成员名单已变化")
        mode = entries["contracts.md"][0]
        return {path: (mode, mode, revised)}

    expected = _preview(options, build(base))["preview_hash"]
    return _publish(git, options, expected, build, store.data, message, root=root,
                    own=(store, key) if key else None)


def advance_own(store, repo, base, sha):
    """After this device pushed sha right on top of base (send.push_own): when base is the group's reviewed commit
    with nothing left to review, the group moves on to sha at once, as a scan that has nothing to warn about would,
    and sha is no longer waited for. Otherwise the next scan sees it, and does not warn about it. Whether it moved."""
    key = group_key(repo)
    with store.edit() as state:
        record = state["repos"].get(key, {})
        # 只有直接接在已审基准之后才能同步前移；否则下次扫描仍须审核中间的提交。
        if not (record.get("last_sha") == checked_sha(record) == base and not record.get("scan_incomplete")
                and (repo.get("scope") != "bridge" or record.get("approved_sha") == base)
                and record.get("pending_warnings") == []):
            return False
        try:
            git, root = Git(repo["path"]), bridge_root(repo)
            # By the names alone: a push of this device's own changes the content of its file each time.
            if tree_alarms(git, sha, root).keys() - tree_alarms(git, base, root).keys():
                return False   # its file came beside a name that a checkout may take for it: the next scan lists both
            admin.update_copy(store, key, repo, sha)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            # 远端已成功。保留提交标记，下一次扫描重试检出，不能提前推进已审位置。
            return False
        send.forget_own(state, key, (sha,))
        record.update(last_sha=sha, checked_sha=sha)
        if repo.get("scope") == "bridge":
            record["approved_sha"] = sha
        return True


def edit_group_info(path, store, key, name, purpose, project="", *, preview_hash=None):
    """Preview (no preview_hash) or push the group's GROUP.md (groupinfo) with these fields, the only file the commit
    changes, on top of the GROUP.md this device has reviewed: one changed on the remote since is reviewed first. The
    push is this device's own (send.push_own); the other members review it before it shows there. Done, the group goes
    by the new name here at once when nothing else waits for review (advance_own)."""
    about = groupinfo.validate(name, purpose, project)
    with _write_target(path, store, key) as (config, repo, git):
        key, root = group_key(repo), bridge_root(repo)
        target = paths(root).group_info
        receipt = _receipt(store, "group_info", key)
        tip = _preview_tip(git, repo["branch"])
        start = _load(receipt, preview_hash)["base"] if preview_hash is not None else tip
        changed = "远端群信息已变化，请审核后重新预览"
        _check_history(git, start, tip, target, changed=changed)
        approved = _reviewed_base(repo, store)
        entries = git.objects(start, root)
        if not admin.supported_version(git, entries):
            raise ValueError("该群协议版本较新，请更新 Dot Bridge")
        if not git.is_ancestor(approved, start) or entries.get("GROUP.md") != git.objects(approved, root).get("GROUP.md"):
            raise ValueError(changed)
        raw = git.blob(start, target) if "GROUP.md" in entries else None
        if raw is not None and entries["GROUP.md"][0] != b"100644":
            raise ValueError("GROUP.md 不是普通文件或过大")
        revised = groupinfo.render(about)
        if raw == revised:
            raise ValueError("群信息没有变化")
        options = dict(key=key, branch=repo["branch"], base=start, **about)

        def build(base):
            _check_history(git, start, base, target, changed=changed)
            return {target: (b"000000" if raw is None else b"100644", b"100644", revised)}

        result = _preview(options, build(start))
        if preview_hash is None:
            write_json(receipt, dict(options=options, preview_hash=result["preview_hash"]))
            return result
        if result["preview_hash"] != preview_hash:
            raise ValueError("预览哈希不符，请重新预览")
        sha = _publish(git, options, preview_hash, build, store.data, "更新群信息", root=root,  # i18n: letter
                       own=(store, key))
        receipt.unlink(missing_ok=True)
    advance_own(store, repo, git.text("rev-parse", sha + "^"), sha)
    try:
        groupinfo.refresh(store, key, repo, git)
    except (OSError, ValueError, RuntimeError):
        pass
    return dict(ok=True, key=key, sha=sha, **about,
                label=group_label(repo, groupinfo.of(store.read(), key)))


MUTE_REASONS = ("readonly", "not_member", "not_joined", "departed")


def can_mute(readonly, state):
    """Whether this device's user can mute (or unmute) a group, and why not: one of MUTE_REASONS, which the sidebar's
    menu and the command line say in their words. readonly: the group is read-only here (as the sidebar shows it: its
    configuration, or a protocol too new); state: the user's own, parser.Membership.state (None: not on the roster).
    A read-only member cannot push the roster; do not disturb keeps this device quiet then."""
    if readonly:
        return False, "readonly"
    if state is None:
        return False, "not_member"
    if state in ("not_joined", "departed"):
        return False, state
    return True, None


def mute(path, store, key, on, platform=None, *, preview_hash=None, lang=None):
    """Preview (no preview_hash) or push this device's user muting the group (on) or unmuting it (design §4.2): their
    own platform cell of the roster becomes "已静音（today, UTC）", or back to what it was (mute_prev_cell, which the
    card shows and the user may change: platform; else this computer's system). The roster pushed is the one this
    device has reviewed (no change waits for review, _members_at), as the push of its own (send.push_own: no warning
    here, the others review it). Done, it is in effect here at once (refresh_muted), the cell before muting is kept
    (mute_prev_cell), and the group's letters waiting here leave the queue for good (quiet_names), as the scan does.
    lang: the card's lines (description), in the page's language."""
    from . import parser
    if type(on) is not bool:
        raise ValueError("静音选项必须是布尔值")
    with _write_target(path, store, key, writable=False) as (config, repo, git):
        key, root = group_key(repo), bridge_root(repo)
        target = paths(root).contracts
        record = store.read()["repos"].get(key, {})
        me = repo["me"]
        readonly = bool(repo.get("readonly") or record.get("protocol_readonly"))
        receipt = _receipt(store, "mute", key)
        tip = _preview_tip(git, repo["branch"])
        previewed = _load(receipt, preview_hash) if preview_hash is not None else None
        start = previewed["base"] if previewed else tip
        _check_history(git, start, tip, target)
        raw = _members_at(git, repo, store, start)
        members = Membership(raw.decode("utf-8"))
        allowed, reason = can_mute(readonly, members.state(me))
        if reason == "readonly":
            raise ValueError("只读群不能静音")
        if reason == "not_member":
            raise ValueError("你不在成员名单里")
        if reason == "not_joined":
            raise ValueError("你还没有入群，不能静音")
        if not allowed:
            raise ValueError("你已退出该群")
        require_writable(repo, store)
        cell = parser.roster_table(raw.decode("utf-8"))[me][0]
        if on == cell.startswith(MUTED):
            raise ValueError("你已静音该群" if on else "你没有静音该群")
        state = store.read()
        if on:
            # The day of the preview (UTC), so that one confirmed after midnight still has its hash.
            kept = previewed.get("cell") if previewed else None
            dated = isinstance(kept, str) and re.fullmatch(MUTED + r"（\d{4}-\d{2}-\d{2}）", kept)  # i18n: letter
            revised_cell = kept if dated else f"{MUTED}（{datetime.now(timezone.utc).date().isoformat()}）"  # i18n: letter
        else:
            saved = state.get("mute_prev_cell", {}).get(key)
            revised_cell = platform if platform is not None else saved if isinstance(saved, str) else host.system()
            if (not isinstance(revised_cell, str) or not revised_cell.strip()
                    or revised_cell.strip().startswith((parser.DEPARTED, parser.NOT_JOINED, MUTED))):
                raise ValueError("请输入有效的平台名称")
            revised_cell = revised_cell.strip()
        revised = set_member_cell(raw, me, revised_cell)
        change = [(before.strip(), after.strip()) for before, after in
                  zip(raw.decode("utf-8").splitlines(), revised.decode("utf-8").splitlines()) if before != after]
        options = dict(key=key, branch=repo["branch"], base=start, on=on, cell=revised_cell, previous=cell)

        def build(base):
            _check_history(git, start, base, target)
            mode = git.objects(base, root)["contracts.md"][0]
            return {target: (mode, mode, revised)}

        result = _preview(options, build(start))
        if preview_hash is None:
            write_json(receipt, dict(options=options, preview_hash=result["preview_hash"]))
            waiting = len(store.quiet_items(store.read(), key))
            words = lang or "zh"
            lines = ([i18n.t("grp_mute_others", words), i18n.tn("grp_mute_here", waiting, words),
                      i18n.t("grp_mute_review", words)] if on else [i18n.t("grp_unmute_note", words)])
            return dict(result, lines=lines, waiting=waiting, row_before=change[0][0] if change else "",
                        row_after=change[0][1] if change else "", platform=None if on else revised_cell)
        if result["preview_hash"] != preview_hash:
            raise ValueError("预览哈希不符，请重新预览")
        sha = membership_push(git, repo["branch"], root, start, raw, revised, store, "更新成员状态", key)  # i18n: letter
        receipt.unlink(missing_ok=True)
        with store.edit() as live:
            if on:
                live.setdefault("mute_prev_cell", {})[key] = cell
            else:
                live.get("mute_prev_cell", {}).pop(key, None)
            pending = target in live["repos"].get(key, {}).get("pending_warnings", ())
            refresh_muted(live, key, revised.decode("utf-8"), pending)
            if on:
                # What waits here leaves the queue for good, as the card said (quiet_names), as the next scan
                # would have it; a scan running meanwhile leaves it so (scan.scan).
                names = store.drop_quiet(live, key)
                if names:
                    table = live.setdefault("quiet_names", {})
                    table[key] = sorted(names.union(table.get(key) or ()))
    if sha:
        advance_own(store, repo, git.text("rev-parse", sha + "^"), sha)
    return dict(ok=True, key=key, on=on, sha=sha, muted=on)


def auto_enroll(config, repo, store, runner):
    """在该群的 delivery_guard 内调用。持久待办只在成功后清除。"""
    from . import notices
    key = group_key(repo)
    if not store.read().get("roster_retry", {}).get(key):
        return
    exe, gh = send.gh_command(config, runner, timeout=20)
    account = gh([exe, "api", "user", "--jq", ".login"]).strip()
    if isinstance(account, bytes):
        account = account.decode()
    if account.casefold() != repo["me"].casefold():
        raise ValueError("本机身份与 GitHub 登录用户不符")
    git = Git(admin._configured(repo["path"]))
    _check_origin(git, group_github(repo))
    branch, root = repo["branch"], bridge_root(repo)
    base = _preview_tip(git, branch)
    entries = git.objects(base, root)
    if not admin.supported_version(git, entries):
        raise ValueError("该群协议版本较新，请更新 Dot Bridge")
    if not _roster_reviewed(git, repo, store, base, entries):
        return   # 远端名单有本机未审的改动：先停下，用户在审核窗口审过后下次查询再登记
    raw = git.contracts(base, root)
    revised = invite_row(raw, repo["me"], platform=host.system(), allow_existing=True)
    if revised != raw:
        membership_push(git, branch, root, base, raw, revised, store, "加入群聊成员名单", key)  # i18n: letter
    with store.edit() as state:
        if state.get("roster_retry", {}).pop(key, False):
            params = dict(group=group_label(repo, groupinfo.of(state, key)))
            notices.add(store, state, repo, "joined_group", i18n.t("grp_notice_joined_group", "zh", **params),
                        text_key="grp_notice_joined_group", params=params)
