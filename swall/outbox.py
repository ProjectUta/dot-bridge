"""Durable local approvals. Only a group-locked worker publishes their Git candidates."""
from collections import defaultdict
from functools import cache
from itertools import takewhile
import time
from types import SimpleNamespace
import uuid

from . import history, i18n, notices, send
from .bridgeroot import bridge_root
from .gitio import Git
from .groups import delivery_guard, group_key, require_writable
from .parser import reply_defaults, roster_table
from .state import LockBusy, Store, put_back, read_key, withdraw_waiting

UNDO_SECONDS = 10      # a letter sent from the window waits this long first: it can be taken back
STUCK_ATTEMPTS = 6     # still not out after this many tries (the wait between them is 30 minutes by then): one notice
CANCELLED = ("cancelled", "busy", "already_delivered", "maybe_delivered")   # what cancel() can say


def _identity(repo):
    return [str(repo["path"]), repo["me"], repo["branch"], repo.get("github", ""), repo.get("scope", "repo")]


def _task(repo, kind, name, pinned, *, undo=False, **fields):
    """undo: it goes out only after UNDO_SECONDS (undo_until, next_attempt): cancel() takes it back until then."""
    task = dict(id=uuid.uuid4().hex, group=group_key(repo), kind=kind, filename=name, pinned=pinned,
                identity=_identity(repo), created_at=time.time(), attempts=0, status="pending", **fields)
    if undo and UNDO_SECONDS > 0:
        task["undo_until"] = task["next_attempt"] = task["created_at"] + UNDO_SECONDS
    return task


def read_task(config, repo, store, item, queue_key=None, *, checked=None, record=None):
    """Marking as read (by the user, or handed to an AI): the receipt goes out at once."""
    group = group_key(repo)
    if record is None:
        record = store.read()["repos"].get(group, {})
    require_writable(repo, store, record=record)
    if item["repo"] != group:
        raise ValueError("信件与目标群组不一致")
    if checked is None:
        oid = record.get("inbox_oids", {}).get(item["filename"])
        parsed = item.get("parsed")
        # The completed scan indexed ordinary inbox blobs and queued only unread letters.
        if (queue_key and oid and oid == item.get("blob_id") and item["pinned"] == history.checked_commit(record)
                and record.get("scan_inputs", {}).get("me") == repo["me"] and isinstance(parsed, dict)
                and repo["me"] in parsed.get("to", [])):
            checked = item
        else:
            checked = send.inbox_read_item(config, repo, item["pinned"], item["filename"], state=store.read())
    if (item["fingerprint"] != checked["fingerprint"]
            or item.get("blob_id") and item["blob_id"] != checked["blob_id"]):
        raise ValueError("原信版本已变化")
    if repo.get("scope") == "bridge":
        reviewed = record.get("approved_sha")
        if reviewed != checked["pinned"]:
            if not reviewed:
                raise ValueError("原信与已批准版本不一致")
            send._approved(config, repo, Git(repo["path"]), reviewed, checked, None, expected_blob=checked["blob_id"],
                           state=store.read())
    return _task(repo, "read", item["filename"], checked["pinned"], blob=checked["blob_id"],
                 fingerprint=checked["fingerprint"], queue_key=queue_key)


def compose_task(config, repo, store, draft, *, undo=False):
    """undo: sent from the window, it waits UNDO_SECONDS. A letter an AI sends with send --confirm does not: the user
    confirmed its preview already, and it goes out at once (critic S10)."""
    require_writable(repo, store)
    git = Git(repo["path"])
    pinned = history.checked_commit(store.read()["repos"].get(group_key(repo), {}))
    if not pinned:
        raise ValueError("请先扫描并核对群组")
    name = draft["expected_filename"]
    recipients, kind = draft["recipients"], draft["letter_type"]
    body, mention, reply_to = draft["body"], draft["mention"], draft["reply_to"]
    send._validate_compose_inputs(recipients, kind, body, mention, reply_to)
    if not isinstance(name, str) or not send.valid_filename(name):
        raise ValueError("预览文件名无效")
    _, _, data, letter, inbox, archive = send._compose_at_sha(
        config, repo, git, pinned, recipients, kind, draft["subject"], body, mention, filename=name, reply_to=reply_to,
        state=store.read())
    if name in inbox or name in archive or send._digest(data) != draft["expected_sha256"]:
        raise send.PreviewExpired("预览内容已变化，请重新预览")
    info = send._status_update_at_sha(repo, git, store, git.pin(repo["branch"]), letter.to, kind,
                                      name, body, reply_to=reply_to)
    if (info[4] if info else None) != draft["expected_status_sha256"]:
        raise send.PreviewExpired("状态文件已变化，请重新预览")
    return _task(repo, "compose", name, pinned, undo=undo, draft=draft, to=list(letter.to))


def enqueue(store, tasks, *, replace_id=None):
    # All selected rows enter one transaction, so a polling worker cannot split a batch.
    with store.edit() as state:
        if replace_id is not None:
            old = state["outbox"].get(replace_id)
            if (not old or old["status"] != "failed" or old["kind"] != "compose" or len(tasks) != 1
                    or tasks[0]["group"] != old["group"] or tasks[0]["kind"] != "compose"):
                raise ValueError("原草稿已变化")
            del state["outbox"][replace_id]
        for task in tasks:
            enqueue_task(store, state, task)
        # Marked as read from now on: no running session is to take them in after this. Once none was refused, and
        # all at once: none of them is left waiting anew as another one's (handoff.withdraw).
        withdraw_waiting(store, state, *{read_key(task) for task in tasks if task["kind"] == "read"} - {None})


def _replaceable_failure(receipt, blob):
    """A failed read receipt that a new one takes the place of: it was for another blob of the letter, or an older
    version queued it on handoff (migration.migrate_handoffs), whose letter waits to be reviewed again."""
    return receipt["status"] == "failed" and (receipt.get("blob") != blob or bool(receipt.get("handoff")))


def enqueue_task(store, state, task):
    record = state["repos"].get(task["group"], {})
    if (history.checked_commit(record) != task["pinned"] or record.get("scan_inputs", {}).get("readonly")
            or task["identity"][-1] == "bridge" and not record.get("approved_sha")):
        raise ValueError("审核版本或群组权限已变化")
    key = task.get("queue_key")
    if key:
        _, item = store._queue_path(task["group"], task["filename"])
        if (not item or store.item_key(item) != key or key in state["handled"]
                or item.get("blob_id") and item["blob_id"] != task["blob"]):
            raise ValueError("待审项已变化")
        if state["plans"].get(key, {}).get("filename"):
            raise ValueError("已有待推送的回复")
    published = state["published"].get(task["group"], {}).get(task["filename"])
    if (published and published["kind"] == task["kind"] and published.get("blob") == task.get("blob")
            and published.get("draft") == task.get("draft")):
        return
    existing = next((other for other in state["outbox"].values()
                     if (other["group"], other["filename"], other["kind"]) ==
                     (task["group"], task["filename"], task["kind"])), None)
    if existing and task["kind"] == "read":
        # The receipt of an earlier version does not stop this one: it failed, or it cannot do any more (another
        # letter now), unless a commit built for it may be on the remote already.
        obsolete = (existing.get("blob") != task["blob"] and existing.get("fingerprint") != task["fingerprint"]
                    and not _candidate(store, state, existing))
        if _replaceable_failure(existing, task["blob"]) or obsolete:
            del state["outbox"][existing["id"]]
            existing = None
    if existing:
        if (existing["status"] != "pending" or existing.get("draft") != task.get("draft")
                or existing.get("blob") != task.get("blob")):
            raise ValueError("该信已有投递任务，请先处理")
        return
    if task["kind"] == "compose":
        send.check_status_pending(state, task["group"], task["draft"]["letter_type"])
    state["outbox"][task["id"]] = task


def overlay(result, state, group):
    messages = result["letters"]
    scanned_count = len(messages)
    by_name = {r["filename"]: r for r in messages}
    oids = result.get("inbox_oids", {})
    for row in messages:
        if row["folder"] == "inbox":
            row["blob"] = oids.get(row["filename"])
    entries = list(state["published"].get(group, {}).values())
    entries.extend(r for r in state["outbox"].values() if r["group"] == group)
    # The members as the history read them (member_info's state), for whom a reply to a letter of mine on its way
    # goes to: parser.reply_defaults, as for any letter a scan has read.
    states = {info.get("id"): info.get("state") for info in result.get("member_info") or ()}
    absent = {name for name, kind in states.items() if kind in ("departed", "not_joined")}
    members = SimpleNamespace(absent=absent, skip=absent | {name for name, kind in states.items() if kind == "muted"})
    for task in entries:
        name = task["filename"]
        row = by_name.get(name)
        sent = "candidate" in task
        failed = not sent and task["status"] == "failed"
        if task["kind"] == "read":
            if row is None and failed:
                stamp, title = send.letter_timestamp_and_title(name)
                row = history._row_id(group, "outbox", name, stamp)
                row.update(title=title, unread=False)
                messages.append(row)
            if row is None or (not failed and row.get("blob") != task["blob"]):
                continue
            if failed and row.get("blob") and _replaceable_failure(task, row["blob"]):
                row["receipt_replaceable"] = True   # the letter there now can be marked as read all the same
            if not failed:
                if "unread_names" in result:
                    result["unread_names"].discard(name)
                row.update(unread=False, read_by_me=True, read_pending=not sent, pending=False)
                if task["identity"][1] not in row.get("read_by", []):
                    row["read_by"] = [*row.get("read_by", []), task["identity"][1]]
        else:
            if sent and row is not None:
                continue
            draft = task["draft"]
            stamp, title = send.letter_timestamp_and_title(name)
            row = history._row_id(group, "inbox", name, stamp)
            row.update({"from": task["identity"][1]}, to=task["to"], type=draft["letter_type"],
                       mention=draft["mention"], reply_to=draft["reply_to"], title=title,
                       summary=history._summary(draft["body"]) or draft["body"][:200], unread=False, send_pending=not failed and not sent,
                       local_body=draft["body"])
            me = task["identity"][1]
            row["reply_default"], row["reply_all_default"] = reply_defaults(
                SimpleNamespace(sender=me, to=list(task["to"])), me, members)
            if failed or not sent:
                row["key"] = task["id"]
            messages.append(row)
        if not sent:
            row["outbox_id"] = task["id"]
            # Still to go out: once tried, how often, why not and when next; a letter, until when it can be taken back.
            row["attempts"] = task.get("attempts", 0)
            if task["kind"] == "compose":
                row["undo_until"] = task.get("undo_until")
            if not failed and task.get("attempts"):
                row.update(last_error=task.get("last_error", ""), next_attempt=task.get("next_attempt"))
        if failed:
            row.update(delivery_failed=task["kind"], last_error=task.get("last_error", ""))
    reminders = {name for name, _, _ in send.owed_mentions(state, Store, {"key": group})}
    for row in messages:
        if row["filename"] in reminders:
            row["mention_pending"] = True
    if scanned_count != len(messages):
        messages.sort(key=lambda r: (r["time"], r["filename"]))
    return result


def _error(store, repo, tasks, error, *, readonly_check=False):
    transient = isinstance(error, send.DeliveryOffline)
    now = time.time()
    with store.edit() as state:
        for task in tasks:
            row = state["outbox"].get(task["id"])
            if not row or row["status"] != "pending":
                continue
            row["attempts"] += 1
            row["last_error"] = str(error)[:500] or type(error).__name__
            if transient:
                row["readonly_check"] = readonly_check
                row["next_attempt"] = now + min(1800, 30 * 2 ** min(6, row["attempts"] - 1))
                if row["attempts"] == STUCK_ATTEMPTS + 1 and row["kind"] != "device":
                    # Not failed: it still goes out by itself once it can. Said once, the card has the rest.
                    params = dict(filename=row["filename"], n=row["attempts"], detail=row["last_error"])
                    title = "notice_title_delivery_stuck"
                    notices.add(store, state, repo, "delivery_failed", i18n.tn("notice_delivery_stuck", params["n"], "zh",
                                                                               filename=params["filename"],
                                                                               detail=params["detail"]),
                                title=i18n.t(title, "zh"), title_key=title, text_key="notice_delivery_stuck",
                                params=params)
            else:
                row["status"] = "failed"
                if row["kind"] == "device":
                    continue  # Device errors stay in the peer conversation.
                title = "api_notice_read_unsynced" if row["kind"] == "read" else "api_notice_not_sent"
                # Stored in Chinese for older readers; the keys let each reader show it in its language.
                params = dict(filename=row["filename"], detail=row["last_error"])
                notices.add(store, state, repo, "delivery_failed", i18n.t("api_notice_delivery_failed", "zh", **params),
                            title=i18n.t(title, "zh"), title_key=title, text_key="api_notice_delivery_failed",
                            params=params)


def _read_item(task):
    return dict(repo=task["group"], filename=task["filename"], pinned=task["pinned"],
                fingerprint=task["fingerprint"], blob_id=task["blob"])


def _finish(store, repo, tasks, candidate):
    group = group_key(repo)
    for row in tasks:
        item = _read_item(row) if row["kind"] == "read" else None
        if item:
            store.finish(item, "marked_read", delivery=(row, candidate))
        else:
            with store.edit() as state:
                store.record_delivery(state, row, candidate)
                if row["draft"].get("expected_status_sha256"):
                    send.remember_status(state, repo, store, candidate)
            store.log("composed", group, row["filename"])


def _already_handled(state, row):
    status = state["handled"].get(row.get("queue_key"))
    return status is not None and not (row.get("handoff") and status == "handed_off")


def _publish_reads(config, repo, store, tasks):
    git = Git(repo["path"])
    branch = repo["branch"]
    git.require_identity()
    git.check_delivery_refs(branch)
    old_tip = git.pin(branch, optional=True)
    plan = tasks[0].get("plan", {})
    candidate = plan.get("candidate")
    send.fetch_delivery(git, branch, unresolved=candidate)
    base = git.pin(branch)
    if candidate and git.is_ancestor(candidate, base):
        _finish(store, repo, tasks, candidate)
        return
    if any(sha and sha != base and not git.is_ancestor(sha, base) for sha in (old_tip, plan.get("base"))):
        raise ValueError("远端分支历史已回退或替换")
    send.check_delivery_target(git, repo, base)
    approved = []
    changes = {}
    state = store.read()
    record = state["repos"].get(group_key(repo), {})
    checked = history.checked_commit(record)
    @cache
    def roster(sha):
        return roster_table(git.contracts(sha, bridge_root(repo)).decode())

    @cache
    def on_branch(sha):
        return sha == base or git.is_ancestor(sha, base)

    for row in tasks:
        try:
            item = _read_item(row)
            legacy_key = row.get("queue_key") or store.key(row["group"], row["filename"], row["pinned"], row["blob"])
            legacy = state["plans"].get(legacy_key, {})
            if legacy.get("filename"):
                raise ValueError("已有待推送的回复")
            if legacy.get("candidate") and git.is_ancestor(legacy["candidate"], base):
                _finish(store, repo, [row], legacy["candidate"])
                continue
            if not checked or not on_branch(row["pinned"]) or not on_branch(checked):
                raise ValueError("审核基线已失效")
            if _already_handled(state, row):
                raise ValueError("待审项已处理")
            versions = {checked}
            if repo.get("scope") == "bridge":
                if not on_branch(record["approved_sha"]):
                    raise ValueError("批准基线已失效")
                versions.add(record["approved_sha"])
            for version in versions - {row["pinned"], base}:
                send._approved(config, repo, git, version, item, None, expected_blob=row["blob"], state=state)
            if row["pinned"] != base and roster(row["pinned"]) != roster(base):
                raise ValueError("群组名单已变化")
            # With who has muted the group in effect here, as the window said beforehand (archives): the tick of the
            # last one waited for moves the letter to archive/, a muted member not waited for.
            paths, _ = send._approved(config, repo, git, base, item, None, expected_blob=row["blob"], state=state)
            if changes.keys() & paths.keys():
                raise ValueError("批量回执路径冲突")
            changes.update(paths)
            approved.append(row)
        except ValueError as error:
            _error(store, repo, [row], error)
    if not approved:
        return
    members_hash = send._digest(store.key(*sorted(r["id"] for r in approved)).encode())
    if plan.get("base") != base or plan.get("members_hash") != members_hash:
        candidate = send._build(git, base, changes, "标记已读", store.data)  # i18n: wire
    send._verify(git, base, candidate, changes, root=bridge_root(repo))
    with store.edit() as live:
        latest = live["repos"].get(group_key(repo), {})
        require_writable(repo, store, record=latest)
        if history.checked_commit(latest) != checked or latest.get("approved_sha") != record.get("approved_sha"):
            raise ValueError("审核基线已变化")
        if any(_already_handled(live, row) for row in approved):
            raise ValueError("待审项已处理")
        if any(row["id"] not in live["outbox"] for row in approved):
            return   # another version's took its place meanwhile (enqueue_task): the rest go in the next round
        for row in approved:
            live["outbox"][row["id"]]["plan"] = dict(base=base, candidate=candidate, members_hash=members_hash)
    if not send.push_candidate(git, branch, base, candidate):
        raise send.DeliveryOffline("推送结果待核实")
    _finish(store, repo, approved, candidate)


def current_target(config, repo, config_path):
    if config_path is None:
        return config, repo
    from main import validate_config
    from .groupadmin import _read_config
    current = _read_config(config_path)
    validate_config(current)
    for entry in current["repos"]:
        if group_key(entry) == group_key(repo):
            return current, entry
    raise ValueError("群组已移除")


def check_enqueue_target(config, repo, store, config_path):
    _, current = current_target(config, repo, config_path)
    if _identity(current) != _identity(repo):
        raise ValueError("群组配置已变化")
    require_writable(current, store)


def deliver_mentions(config, repo, store, runner=None, *, config_path=None, filename=None, quitting=lambda: False):
    """quitting: as for drain_group, asked before each mention."""
    try:
        with delivery_guard(repo, store):
            config, current = current_target(config, repo, config_path)
            if _identity(current) != _identity(repo):
                return False
            require_writable(current, store)
            def owed():
                return [row for row in send.owed_mentions(store.read(), store, repo)
                        if filename is None or row[0] == filename]

            before = owed()
            if not before:
                return False
            git = Git(repo["path"])
            send.retry_mentions(config, repo, store, git, git.pin(repo["branch"]), runner,
                                takewhile(lambda row: not quitting(), before))
            return before != owed()
    except (LockBusy, ValueError):
        return False


def _candidate(store, state, row):
    """The commit built for this task, which may have gone out already (K11): its plan's, or for a read receipt one
    that an older version planned in state["plans"] (critic S11)."""
    candidate = row.get("plan", {}).get("candidate")
    if not candidate and row["kind"] == "read":
        key = row.get("queue_key") or store.key(row["group"], row["filename"], row["pinned"], row["blob"])
        plan = state["plans"].get(key, {})
        if not plan.get("filename"):
            candidate = plan.get("candidate")
    return candidate


def cancel(store, repo, id):
    """Take back a task that has not gone out: a read receipt (the letter waits again) or a letter (its draft is
    returned, for the composer). Returns (outcome, row) with outcome one of CANCELLED:

    busy: it is being pushed right now (the group's delivery guard is held), nothing changed; already_delivered: a
    commit built for it is on the remote already, it is finished as delivered; cancelled: it is gone and never went
    out; maybe_delivered: it is gone, but whether its commit went out could not be checked (no network): a receipt
    that did is then found by the next scan (read elsewhere), and an @ reminder of a letter that did is still owed."""
    lock = delivery_guard(repo, store)
    try:
        lock.__enter__()
    except LockBusy:
        return "busy", store.read()["outbox"].get(id)
    try:
        state = store.read()
        row = state["outbox"].get(id)
        if row is None or row["group"] != group_key(repo) or row["kind"] == "device":
            raise ValueError("任务已变化")
        candidate = _candidate(store, state, row)
        outcome = "cancelled"
        if candidate:
            try:
                git = Git(repo["path"])
                git.check_delivery_refs(repo["branch"])
                send.fetch_delivery(git, repo["branch"], unresolved=candidate)
                delivered = git.is_ancestor(candidate, git.pin(repo["branch"]))
            except (RuntimeError, OSError, ValueError):
                delivered, outcome = False, "maybe_delivered"
            if delivered:
                _finish(store, repo, [row], candidate)
                return "already_delivered", row
        with store.edit() as live:
            if live["outbox"].pop(id, None) is None:
                raise ValueError("任务已变化")
            if read_key(row):
                put_back(live, read_key(row))
            if outcome == "maybe_delivered" and row["kind"] == "compose" and row["draft"].get("mention"):
                live["mention_retries"][store.key(row["group"], row["filename"], candidate)] = row["to"]
        store.log("outbox_" + outcome, row["group"], row["filename"])
        return outcome, row
    finally:
        lock.__exit__(None, None, None)


def wait_seconds(state, longest, now=None, *, device=False):
    """How long the delivery worker may sleep: until the next task is due (the undo window of a letter ending, or
    the wait before another try), at most longest.
    device: for the device worker (webui._watch_devices), its tasks only; else the groups' only."""
    now = time.time() if now is None else now
    due = [r.get("next_attempt", 0) for r in state["outbox"].values()
           if r["status"] == "pending" and (r["kind"] == "device") == device and r.get("next_attempt", 0) > now]
    return max(0.05, min([longest, *(when - now for when in due)]))


def _reconcile_readonly(repo, store, rows, refusal):
    """A lost push response can precede loss of write access."""
    candidates = defaultdict(list)
    state = store.read()
    changed = False
    for row in rows:
        candidate = _candidate(store, state, row)
        if row["identity"] == _identity(repo) and candidate:
            if not row.get("readonly_check") or row["next_attempt"] <= time.time():
                candidates[candidate].append(row)
        else:
            _error(store, repo, [row], refusal)
            changed = True
    if not candidates:
        return changed
    try:
        git = Git(repo["path"])
        branch = repo["branch"]
        git.check_delivery_refs(branch)
        send.fetch_delivery(git, branch)
        tip = git.pin(branch)
        delivered = {sha for sha in candidates if git.is_ancestor(sha, tip)}
    except (ValueError, RuntimeError, OSError) as error:
        for batch in candidates.values():
            _error(store, repo, batch, send.DeliveryOffline(str(error)), readonly_check=True)
        return True
    for candidate, batch in candidates.items():
        if candidate in delivered:
            _finish(store, repo, batch, candidate)
        else:
            _error(store, repo, batch, refusal)
    return True


def drain_group(config, repo, store, *, config_path=None, task_id=None, quitting=lambda: False):
    """quitting() says that the user has quit Dot Bridge. It is asked before each letter: the one that is being sent is
    finished, the others wait for the next start."""
    group = group_key(repo)
    def pending():
        # Not one still in its undo window: that leaves the delivery guard free, for cancel().
        now = time.time()
        return [r for r in store.read()["outbox"].values()
                if r["group"] == group and r["status"] == "pending" and (task_id is None or r["id"] == task_id)
                and r.get("undo_until", 0) <= now]
    if not pending():
        return False
    try:
        with delivery_guard(repo, store):
            rows = pending()
            if not rows:
                return False
            try:
                config, repo = current_target(config, repo, config_path)
            except ValueError as error:
                _error(store, repo, rows, error)
                return bool(rows)
            try:
                require_writable(repo, store, record=store.read()["repos"].get(group, {}))
            except ValueError as error:
                return _reconcile_readonly(repo, store, rows, error)
            batches = defaultdict(list)
            for row in rows:
                if row["identity"] != _identity(repo):
                    _error(store, repo, [row], ValueError("群组配置已变化"))
                elif row.get("next_attempt", 0) <= time.time():
                    key = row["id"] if row["kind"] == "compose" else row.get("plan", {}).get("candidate")
                    batches[key].append(row)
            for batch in batches.values():
                if quitting():
                    break
                row = batch[0]
                try:
                    if row["kind"] == "read":
                        _publish_reads(config, repo, store, batch)
                    else:
                        sha = send._deliver_compose(config, repo, store, **row["draft"], task=row)
                        _finish(store, repo, batch, sha)
                except LockBusy:
                    continue
                except (ValueError, RuntimeError) as error:
                    # A foreground attempt leaves final failure handling to the regular worker.
                    if task_id is None or isinstance(error, send.DeliveryOffline):
                        _error(store, repo, batch, error)
            return bool(batches) or any(r["identity"] != _identity(repo) for r in rows)
    except LockBusy:
        return False
