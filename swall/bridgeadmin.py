"""建桥和邀请的预览、复核及发布。预览凭据只保存在本机。"""
from contextlib import contextmanager
import hashlib
import json
import platform as host
import re
import time

from . import groupadmin as admin, i18n, locations, repoinfo, send
from .bridgeroot import DEFAULT_ROOT, bridge_root, paths
from .bridgetemplate import render_template
from .gitio import Git, checked_sha
from .groups import delivery_guard, group_github, group_key, group_label, require_writable
from .parser import MEMBER_NAME, invite_row, parse_absent, parse_roster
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


def _check_history(git, start, base, path, *, creating=False):
    """Nothing between the two commits touched path: the roster, or (creating) the folder of the new group."""
    if start == base:
        return
    if not git.is_ancestor(start, base):
        raise ValueError("远端历史已回退或替换，请重新预览")
    if git.text("rev-list", "--full-history", "-1", f"{start}..{base}", "--", path):
        if creating:
            raise ValueError("远端已有桥变更，请改用 add-group 加入")
        raise ValueError("远端成员名单已变化，请重新预览")


def _publish(git, options, expected, build, data_dir, message, *, creating=False):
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
        send._verify(git, base, candidate, changes, create_bridge=creating)
        if send.push_candidate(git, branch, base, candidate):
            return candidate
        previous = base
    raise RuntimeError("推送失败，请重新预览后重试")


def create_bridge(path, store, link, *, platform=None, agents_line=None, branch=None,
                  workdir=None, preview_hash=None, gh_runner=None, clone_dir=None, public_ok=None):
    """Preview (no preview_hash) or push the new bridge. A public repository (repoinfo) shows the bridge to anyone:
    the preview says so (exposure) and the push needs public_ok, the user's own tick. Both go into the options the
    preview hash binds (public_ack), and the confirmation looks the repository up again: one that has changed since
    the preview gives the hash mismatch, to preview again."""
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
    login = gh([exe, "api", "user", "--jq", ".login"]).strip()
    me = login.decode() if isinstance(login, bytes) else login
    if clone_dir is None:
        clone_dir = saved.get("clone_dir")
    dest, reuse = admin.clone_destination(store, key, clone_dir, github=github)
    if workdir is None:
        workdir = saved.get("workdir")
    folder = admin._workdir(workdir, github) if workdir is not None else None
    admin._check_locations(store, config["repos"], dest, folder)
    if folder:   # what register_clone writes into it, checked first (a settings file that cannot be merged)
        admin._link_hooks(locations.root_of_config(path), folder, me, key, admin.hooks.wanted(config, store.data), None,
                          preview=True)
    with admin.clone_stage(store, key, dest, not saved or reuse) as tmp:
        git = admin._clone(tmp, github, branch)
        _check_origin(git, github)
        start = saved.get("base", git.pin(branch))
        preview_folder = str(folder) if folder else None
        options = dict(key=key, branch=branch, base=start, me=me, platform=platform,
                       agents_line=agents_line, workdir=preview_folder, clone_dir=str(dest), reuse=reuse,
                       exposure=exposure, public_ack=public_ack)

        def build(base):
            _check_history(git, start, base, root, creating=True)
            send.require_new_bridge(git, base)
            changes = {p: (b"000000", b"100644", data) for p, data in render_template(me, platform, root).items()}
            if agents_line:
                changes["AGENTS.md"] = send.agents_append(git, base)
            return changes

        if preview_hash is None:
            result = _preview(options, build(start))
            write_json(receipt, dict(options=options, preview_hash=result["preview_hash"]))
            return dict(result, code="ready")
        sha = _publish(git, options, preview_hash, build, tmp, "创建群聊桥", creating=True)  # i18n: letter
        entry = dict(key=key, github=github, label=github.split("/")[1], branch=branch, path=str(dest),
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
        return dict(ok=True, key=key, code="created", status="已建桥", sha=sha, project_folder=admin.project_folder(entry), path=str(dest), reuse=reuse)  # i18n: wire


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
        if login.casefold() in {n.casefold() for n in parse_roster(raw) - parse_absent(raw)}:
            raise ValueError("他已经在群里了")
        endpoint = f"repos/{github}/collaborators/{login}"
        if collaborator(exe, gh, endpoint):
            raise ValueError("他已经能访问这个仓库")
        if login.casefold() in store.read().get("pending_invites", {}).get(key, {}):
            raise ValueError("本机已有该成员的待办邀请")
        owner_type = info["owner"]["type"]
        personal = owner_type == "User"
        note = "grp_invite_note_personal" if personal else "grp_invite_note"
        comment = invite_comment(github, login, personal=personal)
        # The preview hash binds the Chinese note; the window gets it in its own language.
        options = dict(key=key, branch=branch, base=start, login=login, owner_type=owner_type,
                       github_invite_note=i18n.t(note, "zh", name=login), github_invite_comment=comment)
        result = _preview(options, {})
        if preview_hash is None:
            write_json(receipt, dict(options=options, preview_hash=result["preview_hash"]))
            return dict(result, github_invite_note=i18n.t(note, lang or "zh", name=login))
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


def membership_push(git, branch, root, base, raw, revised, store, message):
    """只发布本人名单行（群根 root 下的名单）；名单在 fetch 后变化则交给下一次操作重试。"""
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
    return _publish(git, options, expected, build, store.data, message)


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
        membership_push(git, branch, root, base, raw, revised, store, "加入群聊成员名单")  # i18n: letter
    with store.edit() as state:
        if state.get("roster_retry", {}).pop(key, False):
            params = dict(group=group_label(repo))
            notices.add(store, state, repo, "joined_group", i18n.t("grp_notice_joined_group", "zh", **params),
                        text_key="grp_notice_joined_group", params=params)
