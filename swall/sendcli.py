"""Two-step compose for assistants. Only the outbox publishes a confirmed letter."""
import difflib
import io
import json
from pathlib import Path
import secrets
import subprocess
import sys
from time import time

from . import bridgeadmin, bridgeupgrade, desktop, groupadmin, history, i18n, outbox, parser, richtext, send
from .gitio import Git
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


def _reply(git, pin, name, roster, limit):
    # Use the history reader's normal-file and archive rules, but load only this letter.
    trees = history._trees(git, pin)
    matches = [folder for folder, tree in trees.items() if name in tree]
    if len(matches) == 1 and trees[matches[0]][name][0] <= limit:
        folder = matches[0]
        data = git.blob(pin, f".bridge/{folder}/{name}")
        _, letter = history._letter(data, name, roster, trees, folder)
        if isinstance(letter, parser.Letter):
            return letter
    raise ValueError("请指定已审副本中的有效信件")


def _recipients(active, reply, selection):
    if selection == "all":
        return active
    if selection is not None:
        return [name.strip() for name in selection.split(",")]
    # chat.js resolveDefaultReplySender, including its reply-all fallback.
    if reply is None:
        return active
    if reply.sender in active:
        return [reply.sender]
    return [who for who in reply.to if who in active] or active


def _profile_diff(git, tip, preview):
    path = preview["status_path"]
    if not path:
        return ""
    new = preview.pop("status_text")
    if preview["status_new_text"] is not None:
        return preview["status_new_text"]
    old = git.blob(tip, path).decode("utf-8")
    return "\n".join(difflib.unified_diff(old.splitlines(), new.splitlines(), path, path, n=0, lineterm=""))


def _build(config, repo, store, saved, gh_runner):
    options = saved["options"]
    filename = saved.get("filename")
    reviewed = _reviewed(repo, store.read())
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
        if repo.get("github") and not bridgeupgrade._has_push(config, repo, gh_runner):
            raise ValueError("没有推送权限")
    if git.pin(repo["branch"]) != pin:
        raise ValueError("请先在审核窗口审过再发信")
    contracts = git.contracts(pin).decode("utf-8")
    roster = parser.roster_table(contracts)
    absent = parser.parse_absent(contracts)
    departed = parser.parse_departed(contracts)
    active = [name for name in roster if name != repo["me"] and name not in absent]
    reply_to = options["reply_to"]
    reply = None if reply_to is None else _reply(git, pin, reply_to, roster, config["max_letter_bytes"])
    recipients = _recipients(active, reply, options["to"])
    draft = dict(recipients=recipients, letter_type=options["type"], subject=options["subject"],
                 body=options["body"], mention=options["mention"], reply_to=reply_to)
    preview = send.compose_preview(config, repo, store, **draft, filename=filename, reviewed=pin)
    name = preview["filename"]
    preview.update(group=group_key(repo), label=group_label(repo), subject=send.letter_topic(name),
                   excluded=[n for n in roster if n not in preview["to"]],
                   departed=[n for n in roster if n in departed])
    preview["status_diff"] = _profile_diff(git, pin, preview)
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


def _confirm(args, config, store, config_path, gh_runner):
    if any(v is not None for v in (args.reply_to, args.to, args.type, args.subject, args.mention)):
        raise ValueError(_UNKNOWN)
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
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise ValueError(_CHANGED) from exc
    return _deliver(config, repo, store, config_path, task, gh_runner)


def _status(state, task_id):
    task = state["outbox"].get(task_id)
    if task and task["kind"] == "compose":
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
    print(t("summary", group=result["group"], label=result["label"], to=", ".join(result["to"]),
            excluded=", ".join(result["excluded"]) or "—", departed=", ".join(result["departed"]) or "—",
            kind=result["type"], subject=result["subject"], mention="yes" if result["mention"] else "no"))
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
        elif args.confirm is not None:
            result = _confirm(args, config, store, config_path, gh_runner)
        else:
            repo = cwd_repo if args.group is None else groupadmin._find(config, args.group)
            if not repo:
                keys = ", ".join(group_key(r) for r in config["repos"])
                raise ValueError(i18n.t("send_group", lang, keys=keys or "—"))
            result = _preview(args, config, repo, store, gh_runner)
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
