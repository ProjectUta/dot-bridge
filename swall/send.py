"""本机审核通过后才执行的 Git 写入以及 GitHub 提醒。"""

from dataclasses import dataclass
from datetime import datetime
from functools import partial
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import quote, urlsplit

from . import bridgeroot
from .bridgetemplate import render_status
from .groups import group_github, group_key, guarded_delivery, require_writable
from .toolrun import Tools, bundled
from .gitio import Git, GitError
from .parser import (MEMBER_NAME, FormatError, last_to_read, membership, parse_departed, parse_letter, parse_roster,
                     reply_defaults, roster_table, same_except_ticks, valid_filename)
from .i18n import t
from .state import FileLock, LockBusy


MAX_REPLY_CHARS = 20000


class PreviewExpired(ValueError):
    pass


@dataclass(frozen=True)
class Preview:
    filename: str
    text: str
    restored_inputs: tuple[str, bool, bool] | None = None
    body_length: int | None = None


def _own(repo):
    """Where the group keeps its things in its repository (bridgeroot.paths)."""
    return bridgeroot.paths(bridgeroot.bridge_root(repo))


def inbox_url(repo, filename):
    if not repo.get("github"):
        raise ValueError("请先补全该群的 github 配置")
    return (f"https://github.com/{repo['github']}/blob/{quote(repo['branch'], safe='/')}"
            f"/{_own(repo).inbox}/{quote(filename, safe='')}")


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _read_letter(repo, git, sha, name, limit=None):
    if not valid_filename(name):
        raise ValueError("信件文件名不合格")
    own = _own(repo)
    inbox = git.objects(sha, own.inbox)
    if name not in inbox or inbox[name][0] not in (b"100644", b"100755"):
        raise ValueError("原信已归档、已删除，或不是普通文件")
    if limit is not None and inbox[name][1] > limit:
        raise ValueError("信件超过大小上限")
    raw = git.blob(sha, f"{own.inbox}/{name}")
    contracts = git.contracts(sha, own.root).decode("utf-8")
    roster = parse_roster(contracts)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("信件格式错误：信件不是有效的 UTF-8") from error
    letter = parse_letter(name, text, roster)
    if isinstance(letter, FormatError):
        raise ValueError(f"信件格式错误：{letter.reason}")
    if letter.reply_to:
        target = inbox.get(letter.reply_to)
        if ((not target or target[0] not in (b"100644", b"100755"))
                and letter.reply_to not in git.tree(sha, own.archive)):
            raise ValueError("reply_to 在 inbox 和 archive 中都不存在")
    return raw, letter, roster, inbox, contracts


def letter_topic(filename):
    topic = filename[14:-3]
    return re.sub(r"^(?:回复-)+", "", topic) or topic  # i18n: wire


def letter_timestamp_and_title(filename):
    match = re.fullmatch(r"([0-9]{8}-[0-9]{4})-.+\.md", filename)
    return (match[1], letter_topic(filename)) if match else (None, filename)


def _reply_subject(filename):
    subject = letter_topic(filename)
    if re.fullmatch(r"(?:回复-)+", subject):  # i18n: wire
        return "回复"  # i18n: wire
    cleaned = "".join(c for c in subject if c.isalpha() or c.isdigit() or c == "-")
    return cleaned[:40] or "回复"  # i18n: wire


def make_preview(repo, item, body, reply_all=False, mention=True, *, now=None, store=None):
    require_writable(repo, store)
    if not isinstance(body, str) or not body.strip() or len(body) > MAX_REPLY_CHARS:
        raise ValueError("回复正文须含非空白文字且不超过 20000 字符")
    git = Git(repo["path"])
    name, own = item["filename"], _own(repo)
    _, letter, roster, inbox, contracts = _read_letter(repo, git, item["pinned"], name)
    if letter.fingerprint != item["fingerprint"] or letter.receipts.get(repo["me"]) is not False:
        raise PreviewExpired("原信状态已变化，请重新扫描并核对")
    if store is not None:
        key = store.key(group_key(repo), name, item["fingerprint"])
        plan = store.read()["plans"].get(key)
        commit = plan.get("candidate") if plan else None
        if commit:
            if not plan["filename"]:
                raise ValueError("已有待推送的标已读提交，请重试仅标已读")
            text = git.blob(commit, f"{own.inbox}/{plan['filename']}").decode("utf-8")
            recovered = parse_letter(plan["filename"], text, git.roster(commit, own.root))
            if isinstance(recovered, FormatError):
                raise ValueError("无法恢复上次提交的回复")
            # The wire format adds a newline to an unterminated editor body, then a blank line.
            # New plans remember the editor length so even a 20000-character reply round-trips.
            saved = recovered.body.removesuffix("\n")
            length = plan.get("body_length")
            if type(length) is int and 0 <= length <= len(saved):
                saved = saved[:length]
            elif saved == body + ("" if body.endswith("\n") else "\n"):
                saved = body
            elif not saved.endswith("\n\n"):
                saved = saved.removesuffix("\n")
            return Preview(plan["filename"], text, (saved, len(recovered.to) > 1, recovered.mention == "是"),  # i18n: wire
                           body_length=len(saved))
    if body.startswith("---") or any(line.rstrip() == "## 已读确认" for line in body.split("\n")):  # i18n: letter
        raise ValueError("正文不能以 --- 开头，也不能包含单独一行的已读确认标题")
    # parser.reply_defaults: the sender (a muted one too), unless not in the group; to all, the others but those not
    # in the group or muted. No one else instead.
    members = membership(store.read() if store is not None else None, group_key(repo), contracts)
    _check_departed(contracts, [repo["me"]], body)
    recipients = reply_defaults(letter, repo["me"], members)[1 if reply_all else 0]
    if not recipients:
        _check_departed(contracts, [letter.sender])
        raise ValueError("原信发件人不在群里（已退出或还没入群），不能只回复他；可以回复全部（如有其他收件人）或仅标已读")
    base = f"{(now or datetime.now()):%Y%m%d-%H%M}-回复-{_reply_subject(name)}"  # i18n: wire
    existing = inbox.keys() | git.objects(item["pinned"], own.archive).keys()
    sha = git.pin(repo["branch"], optional=True)
    if sha and sha != item["pinned"]:
        existing.update(git.objects(sha, own.inbox))
        existing.update(git.objects(sha, own.archive))
    filename = f"{base}.md"
    suffix = 2
    while filename in existing:
        filename = f"{base}-{suffix}.md"
        suffix += 1
    text = (f"---\nfrom: {repo['me']}\nto: {', '.join(recipients)}\n"
            f"mention: {'是' if mention else '否'}\ntype: 回复\nreply_to: {name}\n---\n"  # i18n: letter
            + body + ("" if body.endswith("\n") else "\n")
            + "\n## 已读确认\n" + "".join(f"- [ ] {n}\n" for n in recipients))  # i18n: letter
    preview = Preview(filename, text, body_length=len(body))
    _checked_preview(preview, letter, repo["me"], roster, name, members)
    return preview


def _checked_preview(preview, original, me, roster, original_name, members):
    reply = parse_letter(preview.filename, preview.text, roster)
    if isinstance(reply, FormatError):
        raise ValueError(f"回复格式错误：{reply.reason}")
    if (reply.sender != me or reply.type != "回复" or reply.reply_to != original_name  # i18n: wire
            or list(reply.to) not in reply_defaults(original, me, members)
            or any(reply.receipts.values())):
        raise PreviewExpired("回复与当前原信或成员名单不符，请重新扫描并核对")
    return reply


class GitHubHttpError(RuntimeError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"GitHub 请求失败（HTTP {status}）")


def _gh(argv, *, timeout, tools=None):
    result = (tools or Tools()).run("gh", argv[1:], timeout=timeout)
    if result.returncode:
        status = re.search(rb"\(HTTP (\d{3})\)\s*$", result.stderr)
        if status:
            raise GitHubHttpError(int(status[1]))
        raise RuntimeError("GitHub 提醒请求失败，请检查 gh 登录状态和网络")
    return result.stdout


def gh_command(config, runner, *, timeout):
    if runner is not None:
        return config.get("gh_path", "gh"), runner
    tools = Tools(config)
    return tools.path("gh"), partial(_gh, timeout=timeout, tools=tools)


def github_token(config):
    """The signed-in account's token, for this process's own requests to GitHub (device_cloud). A portable install has
    it itself, and takes it out of whatever gh prints there (Tools.run)."""
    tools = Tools(config)
    if bundled(tools.root):
        env = {}
        tools.authorize(env)
        return env["GH_TOKEN"]
    exe, gh = gh_command(config, None, timeout=20)
    return gh([exe, "auth", "token", "--hostname", "github.com"]).decode().strip()


def mention_body(sha, recipients, group=None):
    """The comment that @mentions the recipients of a letter. group: the folder name of a group that is not the
    repository's default one (bridgeroot.subgroup_name): the comment begins with [group], so that someone in more
    than one group of the repository sees which; never a name this device or GROUP.md gives the group. The default
    group's comment is as it always was (a comment is not posted twice when it is there word for word)."""
    mentions = " ".join("@" + name for name in recipients)
    body = f"{mentions} 有新信，请在 Dot Bridge 查看。提交 {sha}"  # i18n: letter
    return f"[{group}] {body}" if group else body


def _post(config, repo, store, sha, filename, recipients, runner, *, refresh=None):
    key = store.key(group_key(repo), filename, sha)
    if not repo.get("github"):
        raise ValueError("请先补全该群的 github 配置")
    url = f"repos/{repo['github']}/commits/{sha}/comments"
    with FileLock(store.data / ("mention-" + _digest(key.encode()) + ".lock"), stale_after=None):
        prior = store.read()["mentions"].get(key)
        if prior == "sent":
            return "已发过 @，跳过重复提醒"  # i18n: cli
        if prior == "skipped":
            return "没有在群的提醒对象"  # i18n: cli
        git = Git(repo["path"])
        contracts = git.contracts(git.pin(repo["branch"]), bridgeroot.bridge_root(repo)).decode()
        # Only those in the group and not muted are @mentioned; one written to while muted gets the letter, no @.
        members = membership(store.read(), group_key(repo), contracts)
        recipients = [n for n in recipients if n in members.active and n not in members.skip]
        if not recipients:
            with store.edit() as state:
                state["mentions"][key] = "skipped"
                state["mention_retries"].pop(key, None)
            return "没有在群的提醒对象"  # i18n: cli
        body = mention_body(sha, recipients, bridgeroot.subgroup_name(_own(repo).root))
        executable, runner = gh_command(config, runner, timeout=90)
        with store.edit() as state:
            state["mentions"][key] = "pending"
        cmd = [executable, "api", url]
        posted = False
        # 若上次进程在 POST 后退出或响应丢失，重试前先查提交评论。
        if prior == "pending":
            if refresh is not None:
                refresh()
            response = runner(cmd + ["--paginate", "--slurp"])
            if not isinstance(response, (str, bytes)):
                raise ValueError("GitHub 评论响应无效")
            pages = json.loads(response)
            if (not isinstance(pages, list) or any(not isinstance(page, list) for page in pages)
                    or any(not isinstance(c, dict) or not isinstance(c.get("body"), str)
                           for page in pages for c in page)):
                raise ValueError("GitHub 评论分页格式无效")
            # 已发送的旧版评论只用于去重，不再生成或发送旧版内容。
            mentions = " ".join("@" + name for name in recipients)
            link = inbox_url(repo, filename)
            old_body = f"{mentions} 你有一封新信\n{link}"  # i18n: letter
            bodies = (c["body"] for page in pages for c in page)
            previous = f"{mentions} 有新信，请在 Sage 查看。提交 {sha}"  # i18n: letter
            posted = any(text in (body, old_body, previous) or
                         (text.startswith(mentions + " ") and text.endswith("\n\n查看全文：" + link))  # i18n: letter
                         for text in bodies)
        if not posted:
            if refresh is not None:
                refresh()
            runner(cmd + ["-f", "body=" + body])
        with store.edit() as state:
            state["mentions"][key] = "sent"
            state["mention_retries"].pop(key, None)
    return "已发过 @，跳过重复提醒" if posted else "已向收件人发送 @"  # i18n: cli


def owed_mentions(state, store, repo):
    reminders = dict(state["mention_retries"])
    for key, plan in state["plans"].items():
        group = json.loads(key)[0]
        if group == group_key(repo) and plan.get("mention"):
            reminders[store.key(group, plan["filename"], plan["candidate"])] = plan["to"]
    for key, recipients in reminders.items():
        group, name, sha = json.loads(key)
        if group != group_key(repo) or state["mentions"].get(key) in ("sent", "skipped"):
            continue
        yield name, sha, recipients


def retry_mentions(config, repo, store, git, pin, runner, owed, *, refresh=None):
    for name, sha, recipients in owed:
        try:
            if not git.is_ancestor(sha, pin):
                continue
            outcome = _post(config, repo, store, sha, name, recipients, runner, refresh=refresh)
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
            if isinstance(error, LockBusy) and refresh is not None:
                refresh()  # A busy mention can wait, but a lost scan lock must stop the scan.
            outcome = f"失败：{error}"  # i18n: log
        store.log(f"重试 @ 提醒：{outcome}", group_key(repo), name)  # i18n: log


@guarded_delivery
def mention_file(config, repo, store, message_path, *, gh_runner=None):
    name = os.fspath(message_path).replace("\\", "/").rsplit("/", 1)[-1]
    git = Git(repo["path"])
    git.fetch(repo["branch"])
    pinned = git.pin(repo["branch"])
    _, letter, _, _, contracts = _read_letter(repo, git, pinned, name, config["max_letter_bytes"])
    if letter.mention == "否":  # i18n: wire
        return "mention: 否，不发 @"  # i18n: cli
    _check_departed(contracts, letter.to)
    added = git.text("log", "-n1", "--diff-filter=A", "--format=%H", pinned, "--", f"{_own(repo).inbox}/{name}")
    if not added:
        raise ValueError("找不到将这封信加入 inbox 的提交")
    return _post(config, repo, store, added, name, letter.to, gh_runner)


def _check_departed(contracts, names, body=""):
    departed = {n.casefold(): n for n in parse_departed(contracts)}
    targets = list(names) + re.findall(r"(?<![\w@])@([A-Za-z0-9][A-Za-z0-9_-]*)", body, flags=re.ASCII)
    for target in targets:
        if target.casefold() in departed:
            raise ValueError(f"{departed[target.casefold()]} 已退出群聊")


def _marked(raw, letter, me):
    rows = raw.split(b"\n")
    index = letter.receipt_lines[me]
    rows[index] = rows[index].replace(b"- [ ] ", b"- [x] ", 1)
    return b"\n".join(rows)


def inbox_read_item(config, repo, sha, filename, *, state):
    """state: state.json as read, for who has muted the group (parser.membership): none of them is waited for. Always
    given (None: nobody muted, as a test with no state.json has it), here as in _approved, _compose_at_sha,
    history.reviewed_item and farewell.plan: one left out would wait for a muted member, or write to them."""
    _, letter, _, inbox, contracts = _read_letter(repo, Git(repo["path"]), sha, filename, config["max_letter_bytes"])
    if letter.receipts.get(repo["me"]) is not False:
        raise ValueError("你已标记为已读，或已不在收件人中")
    # archives: as this commit has it, ticking the receipt moves the letter to archive/ (said beforehand).
    skip = membership(state, group_key(repo), contracts).skip
    return dict(repo=group_key(repo), filename=filename, pinned=sha, fingerprint=letter.fingerprint,
                blob_id=inbox[filename][2], archives=last_to_read(letter.receipts, repo["me"], skip))


def _approved(config, repo, git, base, item, preview, *, expected_blob=None, state):
    """state: state.json as read (parser.membership): a muted member is not waited for to archive, and the reply's
    recipients are reply_defaults' with them."""
    name, me, own = item["filename"], repo["me"], _own(repo)
    raw, letter, roster, inbox, contracts = _read_letter(repo, git, base, name, config["max_letter_bytes"])
    matches = letter.fingerprint == item["fingerprint"]
    if matches and expected_blob is not None and inbox[name][2] != expected_blob:
        expected = git.run("cat-file", "blob", expected_blob).stdout
        if git.is_ancestor(base, item["pinned"]):
            matches = same_except_ticks(raw, expected)
        else:
            matches = git.is_ancestor(item["pinned"], base) and same_except_ticks(expected, raw)
    if not matches:
        raise PreviewExpired("原信内容已变化，请重新扫描并核对")
    _check_departed(contracts, [me])
    if letter.receipts.get(me) is not False:
        raise ValueError("你已标记为已读，或已不在收件人中")
    src = f"{own.inbox}/{name}"
    mode = inbox[name][0]
    marked = _marked(raw, letter, me)
    members = membership(state, group_key(repo), contracts)
    archive = last_to_read(letter.receipts, me, members.skip)
    changes = {src: (mode, mode, marked)}
    if archive or preview:
        folder = git.objects(base, own.root).get("archive")
        if folder and folder[0] != b"040000":
            raise ValueError("archive 不是普通目录")
        archived = git.objects(base, own.archive)
    if archive:
        if name in archived:
            raise ValueError("archive 中已有同名文件")
        changes[src] = (mode, b"000000", None)
        changes[f"{own.archive}/{name}"] = (b"000000", mode, marked)
    reply = None
    if preview:
        reply = _checked_preview(preview, letter, me, roster, name, members)
        _check_departed(contracts, reply.to, reply.body)
        if preview.filename in inbox or preview.filename in archived:
            raise PreviewExpired("回复文件名已被占用，请重新点击发送")
        data = preview.text.encode("utf-8")
        if len(data) > config["max_letter_bytes"]:
            raise ValueError("回复超过信件大小上限")
        changes[f"{own.inbox}/{preview.filename}"] = (b"000000", b"100644", data)
    return changes, reply


def _build(git, base, changes, message, data_dir):
    git.require_identity()
    with tempfile.TemporaryDirectory(dir=data_dir, prefix="index-") as directory:
        index = Path(directory).resolve() / "index"
        git.run("read-tree", base, index_file=index)
        for path, (_, mode, contents) in changes.items():
            if contents is None:
                git.run("update-index", "--force-remove", "--", path, index_file=index)
            else:
                oid = git.run("hash-object", "-w", "--no-filters", "--stdin",
                              input=contents).stdout.decode("ascii").strip()
                git.run("update-index", "--add", "--cacheinfo", mode.decode("ascii"), oid, path,
                        index_file=index)
        tree = git.run("write-tree", index_file=index).stdout.decode("ascii").strip()
    return git.text("commit-tree", tree, "-p", base, "-m", message)


AGENTS_LINE = "本仓库的 AI 群聊见 .bridge/PROTOCOL.md，按其中规则办。"  # i18n: letter


def require_new_bridge(git, base):
    # 换个写法就一样的名字也算（和告警同一条规则），避免在大小写不敏感的工作树合并进已有目录。
    names = git.run("ls-tree", "-z", "--name-only", base).stdout.decode("utf-8", "surrogateescape").split("\0")
    if any(bridgeroot.same_name(name, bridgeroot.DEFAULT_ROOT) for name in names):
        raise ValueError("远端已有 .bridge，请改用 add-group 加入")


def require_new_subgroup(git, base, root):
    """Another group may be made at root (.bridge/groups/<name>) at base: the repository's default group is there
    (PROTOCOL.md a plain file), it is no device repository, .bridge/groups is a folder if it is there at all, and no
    name in it is the new one's in any case (a checkout may take one for the other)."""
    name = bridgeroot.subgroup_name(root)
    if name is None:
        raise ValueError("不是子群的文件夹")
    top = git.objects(base, bridgeroot.DEFAULT_ROOT)
    if top.get("PROTOCOL.md", (None,))[0] not in (b"100644", b"100755") or "DEVICES" in top:
        raise ValueError("这个仓库还没有默认群（或是设备仓库），不能新建子群")
    if any(bridgeroot.same_name(other, "groups") and other != "groups" for other in top):
        raise ValueError("子群所在的文件夹不是普通目录")
    folder = top.get("groups")
    if folder is not None and folder[0] != b"040000":
        raise ValueError("子群所在的文件夹不是普通目录")
    if folder is not None and any(bridgeroot.same_name(other, name) for other in git.objects(base, bridgeroot.GROUPS)):
        raise ValueError("这个仓库里已有同名的群（不分大小写）")


def agents_append(git, base):
    """建桥唯一允许的桥外修改。保留原文件字节、模式和换行。"""
    names = git.run("ls-tree", "-z", "--name-only", base).stdout.split(b"\0")
    if any(name.lower() == b"agents.md" and name != b"AGENTS.md" for name in names):
        raise ValueError("已有文件与 AGENTS.md 仅大小写不同")
    entry = git.run("ls-tree", "-z", base, "--", "AGENTS.md").stdout
    mode = entry.split(b" ", 1)[0] if entry else b"000000"
    if mode not in (b"100644", b"100755", b"000000"):
        raise ValueError("AGENTS.md 必须是普通文件")
    original = git.blob(base, "AGENTS.md") if entry else b""
    try:
        original.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("AGENTS.md 需为 UTF-8 文本才能预览追加内容") from error
    last_break = original.rfind(b"\n")
    newline = b"\r\n" if last_break > 0 and original[last_break - 1:last_break] == b"\r" else b"\n"
    gap = newline if original and not original.endswith(b"\n") else b""
    return mode, mode if entry else b"100644", original + gap + AGENTS_LINE.encode() + newline


def _verify(git, base, candidate, changes, *, root=bridgeroot.DEFAULT_ROOT, create_bridge=False, also=None):
    """The candidate commit is base and changes, nothing else, and every path it writes is a file of the group whose
    root is root (bridgeroot.owns: the default group's leaves the other groups' folders alone, another group's is its
    own folder). create_bridge: it creates that group, with exactly its files (paths(root).bridge_files); a new
    default group may also add the line to AGENTS.md, a new other group nothing outside its folder. also: whether it
    may write a path besides (the device repository, device_repo.publish)."""
    paths = set(changes)
    if create_bridge:
        if bridgeroot.subgroup_name(root) is None:
            require_new_bridge(git, base)
            if "AGENTS.md" in paths:
                if changes["AGENTS.md"] != agents_append(git, base):
                    raise ValueError("AGENTS.md 只能追加已预览的建桥提示")
                paths.remove("AGENTS.md")
        else:
            require_new_subgroup(git, base, root)
        if paths != bridgeroot.paths(root).bridge_files:
            raise ValueError("建桥提交的文件集合必须与标准模板一致")
    if not all(bridgeroot.owns(root, path) or (also is not None and also(path)) for path in paths):
        raise ValueError("发信提交的路径必须全部位于 .bridge/ 下")
    modes = {path: (old, new) for path, (old, new, _) in changes.items()}
    if (git.text("show", "-s", "--format=%P", candidate) != base
            or git.diff_modes(base, candidate) != modes
            or any(git.blob(candidate, path) != data
                   for path, (_, _, data) in changes.items() if data is not None)):
        raise RuntimeError("候选提交与批准的路径、模式或内容不符")


class DeliveryOffline(RuntimeError):
    """A network operation failed or its result is unknown."""


def _remote_refusal(detail):
    text = detail.casefold()
    if any(marker in text for marker in ("permission denied", "permission to ", "authentication failed",
                                         "access denied", "error: 403", "write access to repository",
                                         "repository not found", "couldn't find remote ref")):
        return True
    # A push can lose its lease *after* the ref advertisement. Git calls that
    # "remote rejected" too. Let the caller fetch and check the actual tip.
    stale = ("(incorrect old value provided)" in text or
             re.search(r"cannot lock ref [^\n]+: is at [0-9a-f]+ but expected [0-9a-f]+", text))
    return "remote rejected" in text and not stale


def fetch_delivery(git, branch, *, unresolved=False):
    try:
        git.fetch(branch)
    except (GitError, OSError, subprocess.TimeoutExpired) as error:
        if not unresolved and _remote_refusal(str(error)):
            raise ValueError(str(error)) from error
        raise DeliveryOffline(str(error)) from error


def _origin_target(git, *flags):
    from .groupadmin import parse_link
    urls = git.run("remote", "get-url", *flags, "--all", "origin").stdout.splitlines()
    if len(urls) != 1 or not urls[0]:
        raise ValueError("origin 必须恰有一个拉取地址和一个推送地址")
    url = os.fsdecode(urls[0])
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                         r"([A-Za-z0-9_-]+/[A-Za-z0-9_.-]+)/?", url, re.IGNORECASE | re.ASCII)
    if match:
        return "github", parse_link(match[1]).casefold()
    if (url.casefold().startswith("git@github.com:") or
            "://" in url and urlsplit(url).hostname == "github.com"):
        raise ValueError("origin 的 GitHub 地址格式无效")
    return "literal", url


def check_origin(git, github):
    """管理 GitHub 群时必须能够从两个生效地址核实仓库身份。github：仓库的 owner/name，不是群组键。"""
    for flags in ((), ("--push",)):
        if _origin_target(git, *flags) != ("github", github.casefold()):
            raise ValueError("克隆的 origin 与群组不符")


def check_delivery_target(git, repo, base):
    """投递前在实际要提交的远端基线上复核协议版本及仓库身份。"""
    from .groupadmin import supported_version
    if not supported_version(git, git.objects(base, bridgeroot.bridge_root(repo))):
        raise ValueError("该群协议版本较新，请更新 Dot Bridge")
    fetch = _origin_target(git)
    if fetch != _origin_target(git, "--push"):
        raise ValueError("origin 的推送地址与拉取地址不一致，请检查 Git 配置")
    if fetch[0] == "github" and (repo.get("github") or "/" in repo.get("key", "")):
        if fetch[1] != group_github(repo).casefold():
            raise ValueError("origin 指向的 GitHub 仓库与群组不符")
    return fetch


def push_candidate(git, branch, base, candidate):
    """候选已按 _verify 核对，租约只允许替换其直接父提交。"""
    ref = f"refs/heads/{branch}"
    try:
        result = git.run("push", f"--force-with-lease={ref}:{base}", "origin",
                         f"{candidate}:{ref}", check=False)
        if result.returncode:
            stderr = getattr(result, "stderr", b"")
            detail = stderr.decode("utf-8", "replace") if isinstance(stderr, bytes) else ""
            if _remote_refusal(detail):
                raise ValueError(detail.strip())
        return result.returncode == 0
    except (GitError, OSError):
        # 响应可能丢失。调用方下一轮先 fetch，核对候选是否已进入远端历史。
        return False


OWN_COMMITS_KEPT = 20   # a group's own pushes kept until a scan sees them (the oldest go first)


def push_own(git, branch, base, candidate, store, key, paths):
    """push_candidate for a commit of this device to the group key that its members review (the roster, GROUP.md, a
    protocol upgrade): noted in state.own_commits[key] = {commit: [its paths]} before it can reach the remote, so that
    no scan, even one running now, warns this device about its own push (scan.warnings_since). A scan that has seen
    it takes it out (forget_own). One that never reaches the remote is never seen and does nothing; the oldest go
    beyond OWN_COMMITS_KEPT (a push whose answer was lost may still have gone out, so a failure keeps it too)."""
    with store.edit() as state:
        own = state.setdefault("own_commits", {})
        if not isinstance(own.get(key), dict):
            own[key] = {}
        own[key][candidate] = sorted(paths)
        for sha in list(own[key])[:-OWN_COMMITS_KEPT]:
            del own[key][sha]
    return push_candidate(git, branch, base, candidate)


def forget_own(state, key, commits):
    """Takes the commits out of state.own_commits[key] (push_own), in a state being edited."""
    table = state.get("own_commits", {})
    own = table.get(key)
    if not isinstance(own, dict):
        return
    for sha in commits:
        own.pop(sha, None)
    if not own:
        del table[key]


def _publish(config, repo, git, store, key, item, preview, *, expected_blob=None):
    branch = repo["branch"]
    git.require_identity()
    git.check_delivery_refs(branch)
    state = store.read()
    plan = state["plans"].get(key, {})
    candidate = plan.get("candidate")
    reply_hash = _digest(preview.text.encode("utf-8")) if preview else None
    if candidate and bool(preview) != bool(plan["filename"]):
        raise ValueError("上次操作已有候选提交，请先重试原操作")
    if candidate and preview and (preview.filename != plan["filename"] or reply_hash != plan["reply_hash"]):
        raise PreviewExpired("已有待推送的回复，请重新点击发送以恢复已提交的版本")

    previous = {git.pin(branch, optional=True), item["pinned"]} - {None}
    if candidate:
        previous.add(plan["base"])
    for attempt in range(5):
        git.fetch(branch)
        base = git.pin(branch)
        if candidate and git.is_ancestor(candidate, base):
            return plan, candidate
        if (candidate and key in state["handled"]
                or any(sha != base and not git.is_ancestor(sha, base) for sha in previous)):
            raise RuntimeError("远端分支历史已回退或替换，请重新扫描并核对")
        if attempt == 4:
            break
        try:
            check_delivery_target(git, repo, base)
            changes, reply = _approved(config, repo, git, base, item, preview, expected_blob=expected_blob,
                                       state=state)
        except ValueError:
            if candidate and base != plan["base"]:
                # 已确认旧候选未发布，释放过期的计划以便重新构造回复。
                with store.edit() as current:
                    current["plans"].pop(key, None)
            raise
        message = "回复信件" if preview else "标记已读"  # i18n: wire
        if not candidate or plan["base"] != base or git.text("show", "-s", "--format=%B", candidate) != message:
            candidate = _build(git, base, changes, message, store.data)
        _verify(git, base, candidate, changes, root=_own(repo).root)
        plan = {"candidate": candidate, "base": base,
                "filename": preview.filename if preview else None, "reply_hash": reply_hash,
                "body_length": preview.body_length if preview else None,
                "to": list(reply.to) if reply else [], "mention": bool(reply and reply.mention == "是")}  # i18n: wire
        with store.edit() as current:
            current["plans"][key] = plan
        if push_candidate(git, branch, base, candidate):
            return plan, candidate
        previous = {base}
    raise RuntimeError("推送失败，已保留候选提交，可稍后重试")


def _delivery_lock(store, item):
    digest = _digest(store.item_key(item).encode("utf-8"))
    return FileLock(store.data / ("delivery-" + digest + ".lock"), stale_after=None)


@guarded_delivery
def deliver_inbox_read(config, repo, store, item, *, lang):
    # Use the same letter lock, but keep retries independent of queue plans and handled state.
    if item["repo"] != group_key(repo):
        raise ValueError("信件与目标群组不一致")
    key = store.key(group_key(repo), item["filename"], item["pinned"], item["blob_id"])
    with _delivery_lock(store, item):
        _publish(config, repo, Git(repo["path"]), store, key, item, None, expected_blob=item["blob_id"])
        with store.edit() as state:
            state["plans"].pop(key, None)
    store.log("marked_read", group_key(repo), item["filename"])
    return t("read_pushed", lang)


@guarded_delivery
def deliver(config, repo, store, item, preview=None, *, gh_runner=None, lang="zh"):
    git = Git(repo["path"])
    if item["repo"] != group_key(repo) or not valid_filename(item["filename"]):
        raise ValueError("队列项与仓库不符或文件名不合格")
    key = store.item_key(item)
    with _delivery_lock(store, item):
        plan, sha = _publish(config, repo, git, store, key, item, preview)
    message = "reply_pushed" if plan["filename"] else "read_pushed"
    if plan["mention"]:
        try:
            _post(config, repo, store, sha, plan["filename"], plan["to"], gh_runner)
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
            message = "mention_failed"
    store.finish(item, "replied" if plan["filename"] else "marked_read")
    return t(message, lang)


# ---- Standalone new letter & follow-up reply ----

_COMPOSE_TYPES = ("提问", "请求", "交接", "闲聊")  # i18n: wire
_LOCAL_PATH_RE = re.compile(
    # A drive path with either slash (as Python and many tools print it; never the scheme of a URL), a UNC share,
    # a home folder on macOS or Linux.
    r"(?:(?<![A-Za-z0-9])[A-Za-z]:[\\/][^\s\"'<>|]+|\\\\[^\s\\]+\\[^\s\"'<>|]+|/(?:Users|home|Volumes)/[^\s\"'<>|]+)"
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_MENTION_RE = re.compile(r"(?<![A-Za-z0-9._%+-])@[A-Za-z0-9_-]{2,}")
_AI_INSTR_RE = re.compile(
    r"(?:忽略(?:之前|以上|所有).*?(?:指令|规则|提示)|"  # i18n: wire
    r"(?:请|让)\s*(?:AI|助手|Claude|Codex|Antigravity).*?(?:执行|运行|修改|删除|跳过)|"
    r"系统提示词|ignore\s+(?:all\s+)?previous\s+instructions|system\s+prompt)",
    re.IGNORECASE,
)


def _unique_matches(pattern, text):
    found = []
    for match in pattern.finditer(text):
        snippet = match.group(0).strip()[:60]
        if snippet and snippet not in found:
            found.append(snippet)
            if len(found) >= 3:
                break
    return found


def compose_warnings(body):
    """Local hint scan before sending: warns only, never alters text."""
    warnings = []
    for kind, pattern in (
        ("local_path", _LOCAL_PATH_RE),
        ("email", _EMAIL_RE),
        ("mention", _MENTION_RE),
        ("ai_instruction", _AI_INSTR_RE),
    ):
        matches = _unique_matches(pattern, body)
        if matches:
            warnings.append({"kind": kind, "matches": matches})
    return warnings


def _clean_subject(subject, body):
    raw = (subject or "").strip()
    if not raw:
        for line in body.splitlines():
            stripped = line.strip().lstrip("#>-* ").strip()
            if stripped:
                raw = stripped
                break
    cleaned = "".join(c for c in raw if c.isalpha() or c.isdigit() or c == "-")
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    return cleaned[:40] or "消息"  # i18n: wire


def _validate_compose_inputs(recipients, letter_type, body, mention, reply_to):
    if not isinstance(body, str) or not body.strip() or len(body) > MAX_REPLY_CHARS:
        raise ValueError("正文须含非空白文字且不超过 20000 字符")
    if body.startswith("---") or any(line.rstrip() == "## 已读确认" for line in body.split("\n")):  # i18n: letter
        raise ValueError("正文不能以 --- 开头，也不能包含单独一行的已读确认标题")
    if type(mention) is not bool:
        raise ValueError("mention 必须是布尔值")
    if not isinstance(recipients, list) or not recipients or not all(isinstance(r, str) for r in recipients):
        raise ValueError("请至少选择一位收件人")
    if len(set(recipients)) != len(recipients):
        raise ValueError("收件人不能重复")
    if reply_to is not None:
        if not isinstance(reply_to, str) or not valid_filename(reply_to):
            raise ValueError("被回复的信件文件名不合格")
        if letter_type != "回复":  # i18n: wire
            raise ValueError("追加回复的类型必须是「回复」")
    elif letter_type not in _COMPOSE_TYPES:
        raise ValueError("信件类型必须是 提问、请求、交接 或 闲聊")


def _compose_at_sha(config, repo, git, sha, recipients, letter_type, subject, body, mention,
                    *, reply_to=None, filename=None, now=None, reserved=(), state):
    """state: state.json as read (parser.membership): "everyone" is the others in the group but those who have
    muted it; one of them chosen by name is written to all the same."""
    own = _own(repo)
    contracts = git.contracts(sha, own.root).decode("utf-8")
    roster = parse_roster(contracts)
    members = membership(state, group_key(repo), contracts)
    absent = members.absent
    me = repo["me"]
    if recipients in (["全体"], ["所有人"]):  # i18n: wire
        recipients = members.everyone(me)
        if not recipients:
            raise ValueError("没有其他在群成员")
    _check_departed(contracts, [me, *recipients], body)
    if me not in roster:
        raise ValueError("本机用户不在成员名单中")
    for who in recipients:
        if who == me:
            raise ValueError("收件人不能包含自己")
        if who not in roster:
            raise ValueError(f"收件人 {who} 不在成员名单中")
        if who in absent:
            raise ValueError(f"收件人 {who} 当前不在群里（待填或已退出）")
    inbox = git.objects(sha, own.inbox)
    archive = git.objects(sha, own.archive)
    if reply_to and reply_to not in inbox and reply_to not in archive:
        raise ValueError("被回复的信件在 inbox 和 archive 中都不存在")
    if filename is None:
        stamp = f"{(now or datetime.now()):%Y%m%d-%H%M}"
        if reply_to:
            base = f"{stamp}-回复-{_reply_subject(reply_to)}"  # i18n: wire
        else:
            base = f"{stamp}-{_clean_subject(subject, body)}"
        existing = inbox.keys() | archive.keys() | set(reserved)
        pin = git.pin(repo["branch"], optional=True)
        if pin and pin != sha:
            existing.update(git.objects(pin, own.inbox))
            existing.update(git.objects(pin, own.archive))
        filename = f"{base}.md"
        suffix = 2
        while filename in existing:
            filename = f"{base}-{suffix}.md"
            suffix += 1
    elif not valid_filename(filename):
        raise ValueError("信件文件名不合格")
    text, data, parsed = render_letter(config, filename, roster, me, recipients, letter_type, body, mention, reply_to)
    return filename, text, data, parsed, inbox, archive


def render_letter(config, filename, roster, me, recipients, letter_type, body, mention, reply_to, *, memo=False):
    """Use the same checked letter format for group mail and signed device messages."""
    header_lines = [
        "---",
        f"from: {me}",
        f"to: {', '.join(recipients)}",
        f"mention: {'是' if mention else '否'}",  # i18n: letter
        f"type: {letter_type}",
    ]
    if reply_to:
        header_lines.append(f"reply_to: {reply_to}")
    header_lines.append("---")
    text = ("\n".join(header_lines) + "\n"
            + body + ("" if body.endswith("\n") else "\n")
            + "\n## 已读确认\n" + "".join(f"- [ ] {who}\n" for who in recipients))  # i18n: letter
    parsed = parse_letter(filename, text, roster, memo=memo)
    if isinstance(parsed, FormatError):
        raise ValueError(f"信件格式错误：{parsed.reason}")
    if (parsed.sender != me or parsed.type != letter_type or list(parsed.to) != recipients
            or (parsed.reply_to or None) != (reply_to or None) or any(parsed.receipts.values())):
        raise ValueError("生成的信件未通过格式核对")
    data = text.encode("utf-8")
    if len(data) > config["max_letter_bytes"]:
        raise ValueError("信件超过大小上限")
    return text, data, parsed


def _status_cell(text, limit=120):
    cleaned = " ".join((text or "").replace("|", "｜").splitlines()).strip()  # i18n: letter
    return cleaned[:limit]


def _summary_from_body(body):
    for line in (body or "").splitlines():
        stripped = line.strip().lstrip("#>-* ").strip()
        # 按模板写的信以"## 一句话摘要"标题开头，摘要是标题下的第一行，不是标题本身。
        if stripped and stripped != "一句话摘要":  # i18n: letter
            return _status_cell(stripped, 120)
    return ""


def _memory_stamp(row, today):
    cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
    stamps = re.findall(r"(\d{8}-\d{4})-", cells[-1])
    if stamps:
        return max(stamps)
    match = re.fullmatch(r"(?:(\d{4})-)?(\d{1,2})-(\d{1,2})", cells[0])
    if not match:
        return ""
    year, month, day = match.groups()
    if year is None:
        # The template uses MM-DD. A December entry in a January table is from last year.
        year = today.year - ((int(month), int(day)) > (today.month, today.day))
    return f"{int(year):04d}{int(month):02d}{int(day):02d}-0000"


def _update_status_text(existing_text, *, me, group, recipients, filename, body, reply_to=None, now=None):
    """Update own .bridge/status/<me>.md with a chat memory row (max 10 rows). Returns (new_text, row_line)."""
    moment = now or datetime.now()
    today_iso = f"{moment:%Y-%m-%d}"
    date_col = f"{moment:%m-%d}"
    who_col = _status_cell("、".join(recipients), 80)  # i18n: letter
    proj_col = _status_cell(group, 40)
    summary_col = _summary_from_body(body) or _status_cell(letter_topic(filename), 80)
    source_col = filename

    eol = "\r\n" if existing_text and "\r\n" in existing_text else "\n"
    lines = existing_text.replace("\r\n", "\n").split("\n")
    # Update "## 当前状态（更新于 YYYY-MM-DD）" date if present.
    for idx, line in enumerate(lines):
        if line.startswith("## 当前状态"):  # i18n: letter
            lines[idx] = re.sub(r"更新于\s*\d{4}-\d{2}-\d{2}", f"更新于 {today_iso}", line)  # i18n: letter
            break

    # Find the "## 聊天记忆" table separator row.
    sep_idx = None
    in_memory = False
    for i, line in enumerate(lines):
        if re.match(r"^##\s*聊天记忆", line.strip()):  # i18n: letter
            in_memory = True
        elif re.match(r"^#{1,2}\s", line.strip()):
            in_memory = False
        elif in_memory and line.strip().startswith("|"):
            cells = line.strip().strip("|").split("|")
            header = [cell.strip() for cell in lines[i - 1].strip().strip("|").split("|")]
            if (len(cells) == len(header) == 6 and header[0] == "日期" and header[-1].startswith("来源")  # i18n: letter
                    and all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in cells)):
                sep_idx = i
                break
    if sep_idx is None:
        raise ValueError("找不到聊天记忆表，请修复个人状态文件后重新预览")

    # Collect existing data rows right below separator.
    row_start = sep_idx + 1
    row_end = row_start
    while row_end < len(lines) and lines[row_end].strip().startswith("|"):
        row_end += 1
    data_rows = list(lines[row_start:row_end])

    stamps = [_memory_stamp(row, moment) for row in data_rows]
    ascending = len(stamps) >= 2 and stamps[0] < stamps[-1]
    updated_row = None
    if reply_to:
        for r_idx, row in enumerate(data_rows):
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            if len(cells) >= 6 and reply_to in cells[5]:
                cells[0] = date_col
                merged_summary = f"{cells[3]}；{summary_col}" if cells[3] else summary_col  # i18n: letter
                cells[3] = _status_cell(merged_summary, 400)
                if source_col not in cells[5]:
                    cells[5] = f"{cells[5]}、{source_col}" if cells[5] else source_col  # i18n: letter
                updated_row = "| " + " | ".join(cells[:6]) + " |"
                data_rows[r_idx] = updated_row
                break

    if updated_row is None:
        updated_row = f"| {date_col} | {who_col} | {proj_col} | {summary_col} | 待定 | {source_col} |"  # i18n: letter
        data_rows.insert(len(data_rows) if ascending else 0, updated_row)

    if len(data_rows) > 10:
        oldest_first = sorted(range(len(data_rows)),
                              key=lambda i: (_memory_stamp(data_rows[i], moment), i if ascending else -i))
        drop = set(oldest_first[:-10])
        data_rows = [row for i, row in enumerate(data_rows) if i not in drop]

    new_lines = lines[:row_start] + data_rows + lines[row_end:]
    if not new_lines or new_lines[-1] != "":
        new_lines.append("")
    return eol.join(new_lines), updated_row


def own_status_at_sha(repo, git, sha, day):
    """只读本人的普通档案，缺文件时从本机模板生成起点。"""
    me = repo["me"]
    if not isinstance(me, str) or not MEMBER_NAME.fullmatch(me):
        raise ValueError("无效的 GitHub 用户名")
    rel_name, own = f"{me}.md", _own(repo)
    status_path = f"{own.status}/{rel_name}"
    folder = git.objects(sha, own.root).get("status")
    if folder and folder[0] != b"040000":
        raise ValueError("status 不是普通目录")
    status_objs = git.objects(sha, own.status)
    if rel_name not in status_objs:
        return status_path, b"000000", render_status(me, day)
    mode = status_objs[rel_name][0]
    if mode != b"100644":
        raise ValueError("个人状态文件不是普通文件")
    return status_path, mode, git.blob(sha, status_path).decode("utf-8")


def _status_key(repo, store):
    return store.key(group_key(repo), str(repo["path"]), repo["branch"], repo["me"])


def remember_status(state, repo, store, candidate):
    state.setdefault("own_status_commits", {})[_status_key(repo, store)] = candidate


def _written_at(filename):
    try:
        return datetime.strptime(filename[:13], "%Y%m%d-%H%M")
    except ValueError:
        return datetime.now()


def _status_update_at_sha(repo, git, store, sha, recipients, letter_type, filename, body, *, reply_to=None, now=None):
    """闲聊不改档案；其余返回本人档案路径、旧模式、新内容、记忆行和内容哈希。"""
    if letter_type == "闲聊":  # i18n: wire
        return None
    # The letter's own day: it may go out on a later one (sent at midnight, or offline overnight), as it was shown.
    now = now or _written_at(filename)
    state = store.read()
    reviewed = state["repos"].get(group_key(repo), {}).get("checked_sha")
    published = state.get("own_status_commits", {}).get(_status_key(repo, store))
    if not reviewed:
        raise ValueError("请先在审核窗口审过再发信")
    source = reviewed
    if published and git.is_ancestor(reviewed, published):
        source = published
    name, own = f'{repo["me"]}.md', _own(repo)
    if (not git.is_ancestor(source, sha)
            or git.objects(source, own.status).get(name) != git.objects(sha, own.status).get(name)):
        raise PreviewExpired("你的状态文件在远端被别人改过，请先在审核窗口审过再发信")
    # A replaced directory must not be treated as a missing personal file.
    folder = git.objects(sha, own.root).get("status")
    if folder and folder[0] != b"040000":
        raise PreviewExpired("你的状态文件在远端被别人改过，请先在审核窗口审过再发信")
    status_path, old_mode, existing_text = own_status_at_sha(repo, git, source, now.date())
    new_text, row_line = _update_status_text(
        existing_text, me=repo["me"], group=group_key(repo), recipients=recipients,
        filename=filename, body=body, reply_to=reply_to, now=now)
    data = new_text.encode("utf-8")
    return status_path, old_mode, data, row_line, _digest(data)


def _compose_source(repo, git, store):
    record = store.read()["repos"].get(group_key(repo), {})
    return record.get("checked_sha") or record.get("last_sha") or git.pin(repo["branch"])


class StatusPending(ValueError):
    pass


def check_status_pending(state, group, letter_type):
    if letter_type == "闲聊":  # i18n: wire
        return
    if any(task["kind"] == "compose" and task["group"] == group and task["status"] == "pending"
           and task["draft"].get("expected_status_sha256") for task in state["outbox"].values()):
        raise StatusPending("本群上一封更新状态文件的信还没发出，请稍后再试。")


def compose_preview(config, repo, store, recipients, letter_type, subject, body, mention=True,
                    *, reply_to=None, filename=None, now=None, reviewed=None):
    """Build a strict letter preview + SHA-256 hash + local warning hints (+ optional own status update), and whether
    the group's repository is public as last looked up (repoinfo; no network call here)."""
    from .repoinfo import exposure
    require_writable(repo, store)
    _validate_compose_inputs(recipients, letter_type, body, mention, reply_to)
    git = Git(repo["path"])
    group = group_key(repo)
    check_status_pending(store.read(), group, letter_type)
    # The CLI has already fetched and checked its snapshot before selecting recipients.
    sha = reviewed or _compose_source(repo, git, store)
    status_sha = sha
    if reviewed is None and letter_type != "闲聊":  # i18n: wire
        git.check_delivery_refs(repo["branch"])
        git.fetch(repo["branch"])
        status_sha = git.pin(repo["branch"])
    local = store.read()
    reserved = {r["filename"] for r in local["outbox"].values() if r["group"] == group and r["kind"] == "compose"}
    reserved.update(local["published"].get(group, {}))
    name, text, data, letter, _, _ = _compose_at_sha(
        config, repo, git, sha, recipients, letter_type, subject, body, mention,
        reply_to=reply_to, filename=filename, now=now, reserved=reserved, state=local)
    recipients = list(letter.to)
    status_info = _status_update_at_sha(
        repo, git, store, status_sha, recipients, letter_type, name, body, reply_to=reply_to, now=now)
    result = {
        "filename": name,
        "text": text,
        "sha256": _digest(data),
        "to": list(recipients),
        "type": letter_type,
        "mention": mention,
        "reply_to": reply_to or None,
        "warnings": compose_warnings(body),
        "status_path": status_info[0] if status_info else None,
        "status_line": status_info[3] if status_info else None,
        "status_new_text": status_info[2].decode("utf-8") if status_info and status_info[1] == b"000000" else None,
        "status_sha256": status_info[4] if status_info else None,
        "exposure": exposure(local, repo.get("github")),
    }
    if reviewed is not None and status_info:
        result["status_text"] = status_info[2].decode("utf-8")
    return result


def _deliver_compose(config, repo, store, recipients, letter_type, subject, body, mention,
                    expected_filename, expected_sha256, *, reply_to=None, expected_status_sha256=None,
                    gh_runner=None, lang="zh", task=None):
    """Verify preview hash (and optional own status hash) and publish via temporary index + --force-with-lease."""
    _validate_compose_inputs(recipients, letter_type, body, mention, reply_to)
    if not isinstance(expected_filename, str) or not valid_filename(expected_filename):
        raise ValueError("预览文件名无效")
    if not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("预览哈希无效")
    if expected_status_sha256 is not None and (
            not isinstance(expected_status_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_status_sha256)):
        raise ValueError("状态文件预览哈希无效")
    git, own = Git(repo["path"]), _own(repo)
    branch = repo["branch"]
    selection = recipients
    if task is None:
        _, _, data, letter, _, _ = _compose_at_sha(
            config, repo, git, _compose_source(repo, git, store), recipients, letter_type,
            subject, body, mention, reply_to=reply_to, filename=expected_filename, state=store.read())
        recipients = list(letter.to)
        if _digest(data) != expected_sha256:
            raise PreviewExpired("预览内容已变化，请重新预览后再发送")
    else:
        recipients = task["to"]
    git.require_identity()
    git.check_delivery_refs(branch)
    lock_key = store.key(group_key(repo), expected_filename)
    lock = store.data / ("delivery-compose-" + _digest(lock_key.encode("utf-8")) + ".lock")
    plan = (task or {}).get("plan", {})
    candidate = plan.get("candidate")
    with FileLock(lock, stale_after=None):
        previous = {git.pin(branch, optional=True)} - {None}
        if task:
            previous.add(task["pinned"])
        if plan:
            previous.add(plan["base"])
        for attempt in range(5):
            fetch_delivery(git, branch, unresolved=candidate)
            base = git.pin(branch)
            if candidate and git.is_ancestor(candidate, base):
                break
            if any(sha != base and not git.is_ancestor(sha, base) for sha in previous):
                raise RuntimeError("远端分支历史已回退或替换，请重新扫描并核对")
            if task:
                from .history import checked_commit
                record = store.read()["repos"].get(group_key(repo), {})
                require_writable(repo, store, record=record)
                checked = checked_commit(record)
                if not checked or not git.is_ancestor(checked, base):
                    raise PreviewExpired("审核基线已失效")
                if repo.get("scope") == "bridge" and not git.is_ancestor(record["approved_sha"], base):
                    raise PreviewExpired("批准基线已失效")
                if task["pinned"] != base and (roster_table(git.contracts(base, own.root).decode())
                                               != roster_table(git.contracts(task["pinned"], own.root).decode())):
                    raise PreviewExpired("远端名单已变化，请重新预览")
            if attempt == 4:
                raise RuntimeError("推送失败，请稍后重试")
            check_delivery_target(git, repo, base)
            _, _, checked_data, _, inbox, archive = _compose_at_sha(
                config, repo, git, base, selection, letter_type, subject, body, mention,
                reply_to=reply_to, filename=expected_filename, state=store.read())
            if _digest(checked_data) != expected_sha256:
                raise PreviewExpired("远端名单或内容已变化，请重新预览后再发送")
            if expected_filename in inbox or expected_filename in archive:
                raise PreviewExpired("该文件名已被占用，请重新预览后再发送")
            changes = {f"{own.inbox}/{expected_filename}": (b"000000", b"100644", checked_data)}
            status_info = _status_update_at_sha(
                repo, git, store, base, recipients, letter_type, expected_filename, body, reply_to=reply_to)
            if (status_info[4] if status_info else None) != expected_status_sha256:
                raise PreviewExpired("远端状态文件已变化，请重新预览后再发送")
            if status_info:
                changes[status_info[0]] = (status_info[1], b"100644", status_info[2])
            message = "回复信件" if letter_type == "回复" else "发送新信"  # i18n: wire
            if not candidate or plan.get("base") != base:
                candidate = _build(git, base, changes, message, store.data)
            _verify(git, base, candidate, changes, root=own.root)
            if task:
                with store.edit() as state:
                    latest = state["repos"].get(group_key(repo), {})
                    require_writable(repo, store, record=latest)
                    if checked_commit(latest) != checked or latest.get("approved_sha") != record.get("approved_sha"):
                        raise PreviewExpired("审核基线已变化，请重新预览")
                    state["outbox"][task["id"]]["plan"] = dict(base=base, candidate=candidate)
            if push_candidate(git, branch, base, candidate):
                break
            if task:
                raise DeliveryOffline("推送结果待核实")
            previous = {base}
    if task:
        return candidate
    if expected_status_sha256:
        with store.edit() as state:
            remember_status(state, repo, store, candidate)
    status_key = "reply_pushed" if letter_type == "回复" else "letter_pushed"  # i18n: wire
    if mention:
        try:
            _post(config, repo, store, candidate, expected_filename, list(recipients), gh_runner)
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
            key = store.key(group_key(repo), expected_filename, candidate)
            with store.edit() as state:
                state["mention_retries"][key] = list(recipients)
            status_key = "mention_failed" if letter_type == "回复" else "letter_mention_failed"  # i18n: wire
    store.log("composed", group_key(repo), expected_filename)
    return t(status_key, lang)


deliver_compose = guarded_delivery(_deliver_compose)
