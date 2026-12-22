"""GitHub 邀请、加入请求与后台群组查询。"""
from datetime import datetime
import json
import time

from . import groupadmin as admin, groupinfo, i18n, notices, repoinfo, send
from .bridgeroot import GROUPS, bridge_root, subgroup_name
from .gitio import Git
from .groups import delivery_guard, group_github, group_key, group_label
from .parser import parse_absent, parse_roster
from .project import INSTALL_URL
from .state import _mutex, read_json

# v1 writers must remain readable by older repository admins.
REQUEST = "sage-join-request v1"
REQUESTS = (REQUEST, "dotbridge-join-request v1", "dot-bridge-join-request v1")
INTERVAL = 1800
LIFETIME = 30 * 86400


def invite_comment(github, login, *, personal, group=None):
    """The welcome posted once the invitation is accepted. group: the folder name of the group they are asked into,
    when it is not the repository's default one: the comment begins with it ([group], send.mention_body)."""
    latest = f"{INSTALL_URL}/releases/latest"
    guide = f"{latest}/download/INSTALL-WITH-AI.md"
    repo = f"https://github.com/{github}"
    # The comment is posted to GitHub and matched again later, so it never changes with the UI language.
    body = (f"@{login} 你已加入群聊仓库 {github}。请安装 Dot Bridge："  # i18n: letter
            f"使用[最新版的 Windows 安装程序]({latest})，"
            f"或把最新版 [INSTALL-WITH-AI.md]({guide}) 发给你的 AI 助手。"
            f"安装后，打开 Dot Bridge → 添加群组，粘贴仓库链接 {repo}")
    pick = ""
    if group:   # the repository's groups are listed there: which one to join
        body += f"，在列出的群里选 {group} 加入"  # i18n: letter
        pick = f", then join {group} in the list of its groups"
    if not personal:
        body += "\n加入后会自动获得写权限。"  # i18n: letter
    if group:
        body = f"[{group}] {body}"
    return (body + "\n\n"
            f"Use the [Windows installer from the latest release]({latest}) or send "  # i18n: letter
            f"[INSTALL-WITH-AI.md]({guide}) to your AI assistant. "
            f"Then open Dot Bridge → 添加群组 (Add group) and paste {repo}{pick}")


def _legacy_invite_comments(github, login, *, personal):
    # A previous version may have posted the welcome before losing the response.
    body = (f"@{login} 你已加入群聊仓库 {github}。请安装 Dot Bridge：{INSTALL_URL}\n"  # i18n: letter
            '装好后在侧边栏“＋ 添加群组”粘贴本仓库链接加入。')
    if not personal:
        body += "加入后会自动获得写权限。"  # i18n: letter
    return body, body.replace("请安装 Dot Bridge", "请安装 Sage")  # i18n: letter


def last_change(git, tip, root):
    """The newest commit in tip's history that changed the folder of the group whose root is root, its comments' place:
    for the default group, not one that changed another group's folder only (.bridge/groups/). "" for none."""
    if subgroup_name(root) is not None:
        return git.text("log", "-1", "--format=%H", tip, "--", root)
    names = [f"{root}/{name}" for name in git.objects(tip, root) if f"{root}/{name}" != GROUPS]
    return git.text("log", "-1", "--format=%H", tip, "--", *names) if names else ""


def collaborator(exe, gh, endpoint):
    try:
        gh([exe, "api", endpoint])
    except send.GitHubHttpError as error:
        if error.status == 404:
            return False
        raise
    return True


def _pages(exe, gh, endpoint):
    pages = json.loads(gh([exe, "api", endpoint, "--paginate", "--slurp"]))
    if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
        raise ValueError("GitHub 分页响应无效")
    return [item for page in pages for item in page]


def _comment(config, repo, store, item, body, runner, save_sha, *, alternatives=()):
    # 先保存目标提交。POST 响应丢失后，即使分支前移，仍在同一提交下去重。
    sha = item.get("comment_sha")
    if not sha:
        git = Git(admin._configured(repo["path"]))
        git.fetch(repo["branch"])
        sha = last_change(git, git.pin(repo["branch"]), bridge_root(repo))
        if not sha:
            raise ValueError("没有找到桥目录的提交")
        with store.edit() as state:
            save_sha(state)["comment_sha"] = sha
    exe, gh = send.gh_command(config, runner, timeout=20)
    endpoint = f"repos/{group_github(repo)}/commits/{sha}/comments"
    if item.get("comment_sha"):
        account = gh([exe, "api", "user", "--jq", ".login"]).strip()
        author = account.decode() if isinstance(account, bytes) else account
        for comment in _pages(exe, gh, endpoint):
            if (comment.get("body") in (body, *alternatives)
                    and (comment.get("user") or {}).get("login", "").casefold() == author.casefold()):
                return comment
    response = gh([exe, "api", endpoint, "-f", "body=" + body])
    return json.loads(response) if response else {}


def request_access(config, repo, store, preview=None, confirmed=False, runner=None):
    """An explicit user action. Background checks never post join requests."""
    key, github = group_key(repo), group_github(repo)
    with delivery_guard(repo, store):
        canonical, info, exe, gh = admin._lookup(config, github, runner, store=store)
        if (canonical != github or info["permissions"].get("push") is not False
                or repo.get("readonly_reason") != "没有推送权限"):  # i18n: wire
            raise ValueError("权限已变化，请重新检查")
        account = gh([exe, "api", "user", "--jq", ".login"]).strip()
        login = account.decode() if isinstance(account, bytes) else account
        if login.casefold() != repo["me"].casefold():
            raise ValueError("GitHub 账号已变化，请重新检查")
        body = f"{REQUEST}\n{key}\n我已安装 Dot Bridge，请求写权限"  # i18n: letter
        proposal = dict(key=key, login=login, body=body)
        item = store.read().get("join_requests", {}).get(key, {})
        if item.get("sent"):
            return dict(ok=True, sent=True)
        if confirmed is not True:
            return dict(ok=True, preview=proposal)
        if preview != proposal:
            raise ValueError("申请内容已变化，请重新检查")
        with store.edit() as state:
            state.setdefault("join_requests", {}).setdefault(key, dict(requested_at=time.time(), sent=False))
        _comment(config, repo, store, item, body, runner,
                 lambda state: state["join_requests"][key],
                 alternatives=(body.replace("我已安装 Dot Bridge", "我已安装 Sage"),  # i18n: letter
                               *(body.replace(REQUEST, h, 1) for h in REQUESTS[1:])))
        with store.edit() as state:
            state["join_requests"][key]["sent"] = True
        return dict(ok=True, sent=True)


def _requested_accounts(comments, key, pending):
    requested = {}
    for comment in comments:
        lines = (comment.get("body") or "").replace("\r\n", "\n").split("\n", 2)
        login = (comment.get("user") or {}).get("login")
        if not login or login.casefold() not in pending or lines[0] not in REQUESTS or lines[1:2] != [key]:
            continue
        created = datetime.fromisoformat(comment["created_at"].replace("Z", "+00:00")).timestamp()
        login = login.casefold()
        requested[login] = max(requested.get(login, 0), created)
    return requested


def _inviter(config, repo, store, pending, runner, comments):
    key, github = group_key(repo), group_github(repo)
    exe, gh = send.gh_command(config, runner, timeout=20)
    invitations = requests = None
    for folded, item in pending.items():
        login = item["login"]
        endpoint = f"repos/{github}/collaborators/{login}"
        if item["stage"] in ("invited", "accepted_write"):
            if invitations is None:
                rows = _pages(exe, gh, f"repos/{github}/invitations")
                invitations = {row["invitee"]["login"].casefold() for row in rows if row.get("invitee")}
            if folded in invitations:
                if item.get("unconfirmed"):
                    with store.edit() as state:
                        state["pending_invites"][key][folded].pop("unconfirmed", None)
                continue
            if collaborator(exe, gh, endpoint):
                personal = item["stage"] == "accepted_write"
                body = invite_comment(github, login, personal=personal, group=repo.get("subgroup"))
                _comment(config, repo, store, item, body, runner,
                         lambda state: state["pending_invites"][key][folded],
                         alternatives=(body.replace("请安装 Dot Bridge", "请安装 Sage"),  # i18n: letter
                                       *_legacy_invite_comments(github, login, personal=personal)))
                kind, text_key = "invite_accepted", "grp_notice_invite_accepted"
                message = i18n.t(text_key, "zh", name=login)
                if item["stage"] == "invited":
                    with store.edit() as state:
                        accepted = state["pending_invites"][key][folded]
                        accepted.pop("unconfirmed", None)
                        accepted["stage"] = "accepted"
                        notices.add(store, state, repo, kind, message, text_key=text_key, params=dict(name=login))
                    continue
            else:
                if item.get("unconfirmed") and time.time() - item["invited_at"] < INTERVAL:
                    continue
                kind = "invite_declined"
                text_key = "grp_notice_invite_unconfirmed" if item.get("unconfirmed") else "grp_notice_invite_declined"
                message = i18n.t(text_key, "zh", name=login)
        elif item["stage"] == "accepted":
            if requests is None:
                requests = _requested_accounts(comments, key, pending)
            if folded not in requests or requests[folded] < int(item["invited_at"]):
                continue
            # 升权前重查：接受邀请后被管理员移出仓库的人，不能凭旧评论再拿到写权限邀请。
            if collaborator(exe, gh, endpoint):
                gh([exe, "api", "-X", "PUT", endpoint, "-f", "permission=push"])
                # notices.joined() writes the notice itself; this message only goes to the log.
                kind, message = "member_joined", f"{login} 已加入群 {group_label(repo)}"  # i18n: log
            else:
                kind, text_key = "invite_declined", "grp_notice_access_lost"
                message = i18n.t(text_key, "zh", name=login)
        else:
            raise ValueError("本机邀请状态无效")
        with store.edit() as state:
            group = state["pending_invites"][key]
            del group[folded]
            if not group:
                del state["pending_invites"][key]
            if kind == "member_joined":
                notices.joined(store, state, repo, login)
            else:
                notices.add(store, state, repo, kind, message, text_key=text_key, params=dict(name=login))
        store.log(message, key)


def _permission(path, config, repo, store, push):
    key = group_key(repo)
    writable = not repo.get("readonly")
    if push == writable:
        return
    enroll = False
    supported = False
    if push:
        git = Git(admin._configured(repo["path"]))
        git.fetch(repo["branch"])
        tip = git.pin(repo["branch"])
        root = bridge_root(repo)
        supported = admin.supported_version(git, git.objects(tip, root))
        if supported:
            contracts = git.contracts(tip, root).decode()
            active = parse_roster(contracts) - parse_absent(contracts)
            enroll = repo["me"].casefold() not in {name.casefold() for name in active}
    with _mutex(store.guard):
        current = admin._read_config(path)
        entry = admin._find(current, key)
        if entry is None:
            raise ValueError("群组已移除")
        state = read_json(store.path, {})
        if push:
            request = state.get("join_requests", {}).pop(key, None)
            if supported:
                entry.pop("readonly", None)
                entry.pop("readonly_reason", None)
            else:
                reason = "该群协议版本较新，请更新 Dot Bridge"  # i18n: wire
                if entry.get("readonly_reason") == reason and not request:
                    return
                entry.update(readonly=True, readonly_reason=reason)
            if request or repo.get("readonly_reason") == "没有推送权限":  # i18n: wire
                params = dict(group=group_label(entry, groupinfo.of(state, key)))
                notices.add(store, state, entry, "write_granted", i18n.t("grp_notice_write_granted", "zh", **params),
                            text_key="grp_notice_write_granted", params=params)
            if enroll and request and request.get("sent"):
                state.setdefault("roster_retry", {})[key] = True
        else:
            entry.update(readonly=True, readonly_reason="没有推送权限")  # i18n: wire
        admin._publish(store, {path: current, store.path: state}, ())
    for target in (repo, admin._find(config, key)):
        for field in ("readonly", "readonly_reason"):
            if field in entry:
                target[field] = entry[field]
            else:
                target.pop(field, None)


def query_slot(ts=None):
    """本地时间所在的查询时段：每天 0 点、12 点各开一个。
    旧版只记日期，按字符串比较早于当天两个时段，升级后自然补查。"""
    moment = datetime.now() if ts is None else datetime.fromtimestamp(ts)
    return f"{moment.date().isoformat()}T{'00' if moment.hour < 12 else '12'}"


def _due(state, key, now, today, github=None):
    awaiting = state.get("join_requests", {}).get(key, {}).get("sent")
    if awaiting or state.get("pending_invites", {}).get(key) or state.get("roster_retry", {}).get(key):
        return now - state.get("invite_checks", {}).get(key, -INTERVAL) >= INTERVAL
    # 每天 0 点、12 点各一次；失败不记时段，但距上次尝试至少隔 INTERVAL 再试，断网时不会每分钟联网。
    # 还不知道仓库是否公开（repoinfo）时不等时段，下一轮扫描就查。
    return ((today > state.get("query_dates", {}).get(key, "") or github and not repoinfo.known(state, github))
            and now - state.get("invite_checks", {}).get(key, -INTERVAL) >= INTERVAL)


def follow_up(path, config, repo, store, runner, *, now=None, shared=None):
    """What GitHub says of the group's repository, twice a day (sooner while an invitation or a request waits):
    write access, invitations, join requests and announcements. shared: a dict kept for one round of these (a
    scan's), in which the repository's answer and its comments are kept for its other groups: each group takes
    the comments whose second line is its own key, and GitHub is asked once per repository."""
    from .bridgeadmin import auto_enroll
    from .announcements import receive
    key = group_key(repo)
    supplied_time = now is not None
    now = time.time() if now is None else now
    today = query_slot(now)
    github = group_github(repo)
    if not _due(store.read(), key, now, today, github):
        return
    try:
        send.gh_command(config, runner, timeout=20)
    except FileNotFoundError:
        return
    with delivery_guard(repo, store):
        # 邮件扫描结束后群可能已退出、重加或更换身份。只跟进当前配置。
        if path.exists():
            current = admin._find(admin._read_config(path), key)
            if (current is None or admin._configured(current["path"]) != admin._configured(repo["path"])
                    or any(current.get(f) != repo.get(f) for f in ("branch", "me", "readonly"))):
                return
            repo = dict(repo, label=current.get("label"))   # the user's own name now; notices add the rest
        with store.edit() as state:
            if not _due(state, key, now, today, github):
                return
            state.setdefault("invite_checks", {})[key] = now
            pending = state.get("pending_invites", {}).get(key, {})
            for folded, item in list(pending.items()):
                if now - item["invited_at"] >= LIFETIME:
                    del pending[folded]
                    params = dict(name=item["login"])
                    notices.add(store, state, repo, "invite_declined", i18n.t("grp_notice_invite_expired", "zh", **params),
                                text_key="grp_notice_invite_expired", params=params)
            if not pending:
                state.get("pending_invites", {}).pop(key, None)
            request = state.get("join_requests", {}).get(key)
            if request and now - request["requested_at"] >= LIFETIME:
                del state["join_requests"][key]
                request = None
        known = shared.get(github.casefold()) if shared is not None else None
        if known:
            canonical, info, exe, gh, comments = known
        else:
            canonical, info, exe, gh = admin._lookup(config, github, runner, store=store)
            comments = None
        if canonical.casefold() != github.casefold():
            raise ValueError("目标群组不符")
        push = info["permissions"].get("push") is True
        _permission(path, config, repo, store, push)
        if push and store.read().get("roster_retry", {}).get(key) and not repo.get("readonly"):
            auto_enroll(config, repo, store, runner)
        if comments is None:
            comments = _pages(exe, gh, f"repos/{github}/comments")
            if shared is not None:
                shared[github.casefold()] = (canonical, info, exe, gh, comments)
        receive(config, store, repo, exe, gh, comments, now)
        if pending:
            _inviter(config, repo, store, pending, runner, comments)
        with store.edit() as state:
            state.setdefault("query_dates", {})[key] = today if supplied_time else query_slot()
