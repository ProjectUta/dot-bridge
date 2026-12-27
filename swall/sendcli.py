"""Two-step compose for assistants. Only the outbox publishes a confirmed letter."""
import difflib
import io
import json
from pathlib import Path
import secrets
import subprocess
import sys
from datetime import datetime
from time import time

from . import bridgeadmin, bridgeroot, bridgeupgrade, desktop, groupadmin, history, i18n, outbox, parser, richtext, send
from .gitio import Git, GitError
from . import device_attachments, device_mail, device_project, device_protocol as protocol, device_repo
from .state import FileLock
from . import projects, project_archive, statuscheck
from .groups import group_key, group_label, require_writable

_LIFETIME = 15 * 60
_CHANGED = "预览后内容已变化，请重新预览"
_UNKNOWN = "预览哈希无效、已使用或已过期，请重新预览"
_ERRORS = (ValueError, RuntimeError, OSError, subprocess.SubprocessError)


def _reviewed(repo, state):
    record = state["repos"].get(group_key(repo), {})
    require_writable(repo, None, record=record)
    checked = history.checked_commit(record)
    if (not checked or record.get("pending_warnings") or record.get("scan_incomplete")
            or record.get("last_sha", checked) != checked
            or repo.get("scope") == "bridge" and record.get("approved_sha") != checked):
        raise ValueError("请先在审核窗口审过再发信")
    return checked, record.get("approved_sha")


def _body(path):
    # Allow Windows line endings, but never interpret a bare CR as a newline.
    limit = 2 * send.MAX_REPLY_CHARS + 1
    if path is None:
        stream = sys.stdin
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8-sig", errors="strict", newline="")
        body = stream.read(limit)
    else:
        if not Path(path).is_file():
            raise ValueError("请指定可读取的 UTF-8 正文文件")
        with Path(path).open(encoding="utf-8-sig", newline="") as stream:
            body = stream.read(limit)
    body = body.replace("\r\n", "\n")
    if richtext.visible(body) != body:
        raise ValueError("正文含不可见的控制字符，请删除后重试")
    return body


def _reply(git, root, pin, name, roster, limit):
    # Use the history reader's normal-file and archive rules, but load only this letter.
    trees = history._trees(git, pin, root)
    matches = [folder for folder, tree in trees.items() if name in tree]
    if len(matches) == 1 and trees[matches[0]][name][0] <= limit:
        folder = matches[0]
        data = git.blob(pin, f"{root}/{folder}/{name}")
        _, letter = history._letter(data, name, roster, trees, folder)
        if isinstance(letter, parser.Letter):
            return letter
    raise ValueError("请指定已审副本中的有效信件")


def _recipients(active, reply, selection, me, members):
    """active: a new letter's default recipients (parser.Membership.everyone: those muted left out). A reply goes to
    its default as the chat card's Reply has it (parser.reply_defaults): the sender, muted or not; none other instead
    when the sender is not in the group (choose with --to)."""
    if selection == "all":
        return active
    if selection is not None:
        return [name.strip() for name in selection.split(",")]
    if reply is None:
        return active
    default = parser.reply_defaults(reply, me, members)[0]
    if not default:
        raise ValueError("原信发件人不在群里（已退出或还没入群），不能只回复他；可以用 --to 名字,名字 选收件人，或仅标已读")
    return default


def _profile_diff(git, tip, preview, record, me, body):
    path = preview["status_path"]
    if not path:
        return ""
    new = preview.pop("status_text")
    if preview["status_new_text"] is not None:
        return preview["status_new_text"]
    folder, name = path.rsplit("/", 1)
    safe = statuscheck.safe_blob(record.get("checked_status"), name)
    if record.get("status_pending") or not safe or safe != git.objects(tip, folder)[name][2]:
        # Replies can merge old cells into status_line. Show only this draft's contribution.
        if preview["reply_to"]:
            now = datetime.now()
            _, preview["status_line"] = send._update_status_text(
                send.render_status(me, now.date()), me=me, group=preview["group"], recipients=preview["to"],
                filename=preview["filename"], body=body, now=now)
        return "+" + preview["status_line"]
    old = git.blob(tip, path).decode("utf-8")
    return "\n".join(difflib.unified_diff(old.splitlines(), new.splitlines(), path, path, n=0, lineterm=""))


def _others_only(git, root, reviewed, tip):
    """Whether the commits after the reviewed one touched other groups' folders (under .bridge/groups/ other than
    the group's own root, and for a group there also the default group's: bridgeroot.in_another_group) and nothing
    else, so that this group's files and the rest are as reviewed, and the tip has no name that a checkout could
    take for another (bridgeroot.tree_alarms) but those reviewed. Another group sending on the same branch then does
    not stop a draft."""
    try:
        if not git.is_ancestor(reviewed, tip):
            return False
        paths = [path for _, path, *_ in git.changes_since(reviewed, tip)]
        if not paths or not all(bridgeroot.in_another_group(root, path) for path in paths):
            return False
        alarms = bridgeroot.tree_alarms(git, tip, root)
        return not alarms or alarms.items() <= bridgeroot.tree_alarms(git, reviewed, root).items()
    except GitError:
        return False


def _build(config, repo, store, saved, gh_runner):
    options = saved["options"]
    filename = saved.get("filename")
    state = store.read()
    send.check_status_pending(state, group_key(repo), options["type"])
    reviewed = _reviewed(repo, state)
    pin, _ = reviewed
    git = Git(repo["path"])
    origin = send.check_delivery_target(git, repo, pin)
    identity = git.require_identity()
    git.check_delivery_refs(repo["branch"])
    try:
        send.fetch_delivery(git, repo["branch"])
    except send.DeliveryOffline:
        if filename is None:
            raise
        # Recheck locally when offline. The worker checks the fetched tip before publishing.
    else:
        if repo.get("github") and not bridgeupgrade._has_push(config, repo, gh_runner, store):
            raise ValueError("没有推送权限")
    tip, root = git.pin(repo["branch"]), bridgeroot.bridge_root(repo)
    key = group_key(repo)
    if tip != pin:
        if not _others_only(git, root, pin, tip):
            raise ValueError("请先在审核窗口审过再发信")
        pin = tip   # only other groups' folders changed since the review: draft on the remote's latest commit
    elif bridgeroot.new_alarms(git, state["repos"][key], pin, root, repo.get("scope") == "bridge",
                               bridgeroot.subgroups_hidden(store, key, repo)):
        raise ValueError("请先在审核窗口审过再发信")
    contracts = git.contracts(pin, root).decode("utf-8")
    roster = parser.roster_table(contracts)
    members = parser.membership(store.read(), group_key(repo), contracts)
    active = members.everyone(repo["me"])
    reply_to = options["reply_to"]
    reply = None if reply_to is None else _reply(git, root, pin, reply_to, roster, config["max_letter_bytes"])
    recipients = _recipients(active, reply, options["to"], repo["me"], members)
    draft = dict(recipients=recipients, letter_type=options["type"], subject=options["subject"],
                 body=options["body"], mention=options["mention"], reply_to=reply_to)
    preview = send.compose_preview(config, repo, store, **draft, filename=filename, reviewed=pin)
    name = preview["filename"]
    preview.update(group=group_key(repo), label=group_label(repo), subject=send.letter_topic(name),
                   excluded=[n for n in roster if n not in preview["to"]],
                   departed=[n for n in roster if n in members.departed],
                   muted=[n for n in roster if n in members.muted and n != repo["me"]])
    preview["status_diff"] = _profile_diff(git, pin, preview, state["repos"][group_key(repo)], repo["me"], options["body"])
    draft.update(expected_filename=name, expected_sha256=preview["sha256"],
                 expected_status_sha256=preview["status_sha256"])
    digest = bridgeadmin._hash([saved["nonce"], saved["created"], outbox._identity(repo), identity, origin,
                                reviewed, roster, options, draft, preview])
    return dict(ok=True, **preview, preview_hash=digest), draft, reviewed


def _preview(args, config, repo, store, gh_runner):
    path = str(Path(args.body_file).absolute()) if args.body_file is not None else None
    options = dict(to=args.to, type=args.type if args.type is not None else ("回复" if args.reply_to else "提问"),  # i18n: wire
                   subject=args.subject or "", mention=args.mention != "no", reply_to=args.reply_to,
                   body_file=path, body=_body(path))
    saved = dict(options=options, nonce=secrets.token_hex(16), created=time())
    result, _, reviewed = _build(config, repo, store, saved, gh_runner)
    with store.edit() as state:
        if _reviewed(repo, state) != reviewed:
            raise ValueError(_CHANGED)
        state.setdefault("send_previews", {})[group_key(repo)] = dict(
            saved, filename=result["filename"], preview_hash=result["preview_hash"])
    return result


def _fresh(saved):
    created = saved.get("created")
    return type(created) in (int, float) and 0 <= time() - created < _LIFETIME


def _device_send(config, store, runner, saved, confirm=None):
    options = saved["options"]
    if "card" in options:
        device_project.validate_card(options["card"])
        if "archive" not in options:
            device_project.check(config, **device_project.coordinates(options["card"]), runner=runner)
    sources = device_attachments.manifest(options["paths"])
    with FileLock(store.data / "devices.lock", stale_after=None, wait=3):
        data = store.read().get("devices", {})
        protocol.require(data.get("status") == "active", device_mail.STALE)
        repo = data["repo"]
        snap = device_repo.current(config, store, data, runner)
        protocol.require(snap.status == "active" and snap.roster.tail == data["tail"], device_mail.STALE)
        members = snap.roster.members
        target = options["device"].casefold()
        matches = [m for m in members.values() if target in (m["id"], m["name"].casefold())]
        protocol.require(len(matches) == 1 and ("card" not in options or matches[0]["id"] != repo["me"]), "无效的设备标识")
        values = dict(options, to=matches[0]["id"], sources=sources)
        row = device_mail._compose(config, data, members, values)
        digest = bridgeadmin._hash([saved["nonce"], saved["created"], options, repo, data["tail"],
                                    matches[0], row, sources])
        plan = options.get("archive")
        if plan and confirm is not None:
            protocol.require(store.read().get("device_send_preview") == saved and _fresh(saved)
                             and confirm == digest, _CHANGED)
            sha = project_archive.execute(config, store, plan, runner)
            row["card"] = dict(row["card"], commit=sha)
            projects.register(store, plan["folder"], "handoff", plan["repo"], branch=plan["branch"],
                              name=options["project"]["name"])
        with store.edit() as state:
            live = state["devices"]
            protocol.require(live["repo"] == repo and live["tail"] == data["tail"]
                             and live["seq"] == data["seq"] and live["status"] == "active", _CHANGED)
            if confirm is None:
                state["device_send_preview"] = dict(saved, preview_hash=digest)
                return dict(ok=True, device=matches[0], preview_hash=digest, body=row["body"],
                            **({"card": dict(row["card"], commit=None) if plan and plan["commit_message"]
                                else row["card"], "project": row["project"]} if "card" in row else {}),
                            **(plan or {}),
                            files=[dict(name=s["name"], size=s["size"], sha256=s["sha256"]) for s in sources])
            protocol.require(state.get("device_send_preview") == saved and _fresh(saved)
                             and confirm == digest, _CHANGED)
            result = device_mail._queue_letter(config, store, state, members, row, snap.pin, sources)
            del state["device_send_preview"]
    if "card" in row:
        projects.follow(store, row["to"], repo=row["card"].get("repo"), folder=plan["folder"] if plan else None)
    from . import devices
    try:
        devices.sync(config, store, runner)
    except _ERRORS:
        pass
    return _status(store.read(), result["job"])


def card_preview(config, store, device, card, runner=None, *, path=None, repo_mode=None, repo=None):
    protocol.require(isinstance(device, str) and device.strip(), "无效的设备标识")
    options = dict(device=device, body="", paths=[])
    if not set(device_project.PROJECT).intersection(card):
        plan = project_archive.preview(config, store, path, repo_mode, repo, runner)
        if plan.get("needs_choice"):
            return project_archive.display(dict(plan, code="needs_choice"), i18n.current(store.data))
        if not plan["scan"]["ok"]:
            blocked = dict(plan, ok=False, code="scan_blocked", blocked=True, error="扫描未通过，未推送")
            return project_archive.display(blocked, i18n.current(store.data))
        options["archive"] = plan
        card = dict(card, repo=plan["repo"], branch=plan["branch"], commit=plan["head"] or "0"*40)
        name = next((r["name"] for r in projects.listing(store) if r["path"] == plan["folder"]),
                    Path(plan["folder"]).name[:100].strip())
    else:
        protocol.require(path is None and repo_mode is None and repo is None, _CHANGED)
        name = card["repo"].split("/")[-1][:100]
    options.update(card=card, project=dict(name=name, repo=card["repo"]))
    saved = dict(options=options, nonce=secrets.token_hex(16), created=time())
    return project_archive.display(_device_send(config, store, runner, saved), i18n.current(store.data))


def card_confirm(config, store, digest, runner=None):
    saved = store.read().get("device_send_preview")
    protocol.require(saved and "card" in saved["options"] and saved["preview_hash"] == digest and _fresh(saved),
                     _UNKNOWN)
    return _device_send(config, store, runner, saved, digest)


def _confirm(args, config, store, config_path, gh_runner):
    if any(v is not None for v in (args.reply_to, args.to, args.type, args.subject, args.mention)):
        raise ValueError(_UNKNOWN)
    device = store.read().get("device_send_preview")
    if device and device["preview_hash"] == args.confirm:
        protocol.require("card" not in device["options"] and args.group is None and _fresh(device), _UNKNOWN)
        return _device_send(config, store, gh_runner, device, args.confirm)
    previews = store.read().get("send_previews", {})
    group = next((key for key, row in previews.items() if row.get("preview_hash") == args.confirm), None)
    if not group or (args.group is not None and args.group.casefold() != group.casefold()):
        raise ValueError(_UNKNOWN)
    saved = previews[group]
    if not _fresh(saved):
        raise ValueError(_UNKNOWN)
    repo = groupadmin._find(config, group)
    if not repo:
        raise ValueError(_CHANGED)
    try:
        result, draft, reviewed = _build(config, repo, store, saved, gh_runner)
        if result["preview_hash"] != args.confirm:
            raise ValueError(_CHANGED)
        path = saved["options"]["body_file"]
        if path is not None and _body(path) != draft["body"]:
            raise ValueError(_CHANGED)
        task = outbox.compose_task(config, repo, store, draft)
        outbox.check_enqueue_target(config, repo, store, config_path)
        # Consume approval and enqueue under the same state lock, even with concurrent confirms.
        with store.edit() as state:
            pending = state.get("send_previews", {})
            if (pending.get(group) != saved or not _fresh(saved) or _reviewed(repo, state) != reviewed
                    or task["pinned"] != reviewed[0]):
                raise ValueError(_CHANGED)
            outbox.enqueue_task(store, state, task)
            if task["id"] not in state["outbox"]:
                raise ValueError(_CHANGED)
            del pending[group]
    except send.StatusPending:
        raise
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise ValueError(_CHANGED) from exc
    return _deliver(config, repo, store, config_path, task, gh_runner)


def _status(state, task_id):
    task = state["outbox"].get(task_id)
    if task and task["kind"] in ("compose", "device"):
        status = "failed" if task["status"] == "failed" else "queued"
        return dict(ok=True, task_id=task_id, status=status, sha=None)
    for receipts in state.get("send_receipts", {}).values():
        if task_id in receipts:
            return dict(ok=True, task_id=task_id, status="delivered", sha=receipts[task_id])
    raise ValueError("找不到投递任务，请在 Dot Bridge 核实，切勿重复发送")


def _deliver(config, repo, store, config_path, task, gh_runner):
    group, name = task["group"], task["filename"]
    try:
        outbox.drain_group(config, repo, store, config_path=config_path, task_id=task["id"])
        if task["draft"]["mention"]:
            outbox.deliver_mentions(config, repo, store, gh_runner, config_path=config_path, filename=name)
    except _ERRORS:
        # Approval is durable. Do not ask the caller to enqueue again on transport errors.
        pass
    state = store.read()
    result = _status(state, task["id"])
    mention = "off"
    if task["draft"]["mention"]:
        mention = state["mentions"].get(store.key(group, name, result["sha"]), "pending")
    return dict(result, filename=name, queued=result["status"] == "queued", mention=mention)


def _print(result, lang):
    def t(key, **fields):
        return i18n.t("send_" + key, lang, **fields)

    if "task_id" in result:
        print("task_id", result["task_id"], t(result["status"]), result["sha"] or "")
        if "note" in result:
            print(result["note"])
        if "filename" in result:
            print(result["filename"], t(result["mention"]))
        return
    if "device" in result or result.get("needs_choice") or result.get("blocked"):
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(t("summary", group=result["group"], label=result["label"], to=", ".join(result["to"]),
            excluded=", ".join(result["excluded"]) or "—", departed=", ".join(result["departed"]) or "—",
            muted=", ".join(result.get("muted") or ()) or "—",
            kind=result["type"], subject=result["subject"], mention="yes" if result["mention"] else "no"))
    if result.get("exposure_note"):   # in the summary the user is shown
        print(result["exposure_note"])
    print(result["filename"])
    print(result["text"], end="")
    if result["status_path"]:
        print(result["status_path"])
        print(result["status_diff"])
    for warning in result["warnings"]:
        print(t("warning"), t(warning["kind"]), ", ".join(warning["matches"]))
    print("preview_hash", result["preview_hash"])
    print(result["instructions"])


def run(args, config, store, config_path, cwd_repo, gh_runner):
    lang = i18n.current(store.data)
    try:
        if args.command == "send-status":
            result = _status(store.read(), args.task_id)
        elif args.command == "handoff":
            if args.confirm is None:
                explicit = bool(args.branch or args.commit or (args.repo and not args.repo_mode))
                card = device_project.parse_card(_body(None), args, draft=not explicit)
                result = card_preview(config, store, args.to, card, gh_runner, path=args.path,
                                      repo_mode=args.repo_mode, repo=None if explicit else args.repo)
                if "preview_hash" in result:
                    result["instructions"] = i18n.t("card_confirm", lang, digest=result["preview_hash"])
            else:
                protocol.require(all(v is None for v in (args.to, args.from_ai, args.continues, args.repo,
                                                         args.branch, args.commit, args.path, args.repo_mode)), _UNKNOWN)
                result = card_confirm(config, store, args.confirm, gh_runner)
        elif args.device is not None and args.confirm is None:
            protocol.require(args.body_stdin and all(v is None for v in (
                args.group, args.reply_to, args.to, args.type, args.subject, args.mention)), "设备数据无效")
            options = dict(device=args.device, body=_body(None), paths=[str(Path(v).absolute()) for v in args.file])
            saved = dict(options=options, nonce=secrets.token_hex(16), created=time())
            result = _device_send(config, store, gh_runner, saved)
            result["instructions"] = i18n.t("send_confirm", lang, digest=result["preview_hash"])
        elif args.device is not None or args.file:
            raise ValueError("设备数据无效")
        elif args.confirm is not None:
            result = _confirm(args, config, store, config_path, gh_runner)
        else:
            repo = cwd_repo if args.group is None else groupadmin._find(config, args.group)
            if not repo:
                keys = ", ".join(group_key(r) for r in config["repos"])
                raise ValueError(i18n.t("send_group", lang, keys=keys or "—"))
            result = _preview(args, config, repo, store, gh_runner)
            if result.get("exposure") == "public":   # repoinfo.PUBLIC: said with --json too, in words
                result["exposure_note"] = i18n.t("send_public", lang)
            result["instructions"] = i18n.t("send_confirm", lang, digest=result["preview_hash"])
        if result.get("status") == "queued" and not desktop.is_running(store.data):
            result["note"] = i18n.t("send_closed", lang)   # nobody else sends it meanwhile
    except _ERRORS as error:
        message = i18n.diagnostic(str(error), lang)
        if not args.json:
            print(message, file=sys.stderr)
            return 1
        result = dict(ok=False, error=message)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        _print(result, lang)
    return int(not result["ok"])
