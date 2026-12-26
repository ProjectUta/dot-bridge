"""在状态锁和设置锁内迁移旧群键；所有目标先校验，逐文件原子发布。"""
import copy
import hashlib
import json
from contextlib import ExitStack
import re
import time
import uuid

from . import backends, bridgeroot, changes, locations
from .groups import default_label, delivery_guard, group_key, normalize
from .settings import PER_GROUP
from .state import (GROUP_ITEM_FIELDS, GROUP_STATE_FIELDS, LockBusy, StateDamaged, Store, _mutex, group_item_lists,
                    read_json, write_json, write_text_atomic)

HANDOFF_BACKUP = "state.json.pre-handoff-v2"
_QUEUE_FIELDS = ("handed_off", "handoff_backend", "handed_off_at")
# The tables an earlier version moved with a group's key. It left the others behind, and config.json still has the
# old name, so a group may have an entry under its old name in those beside the one it has written since.
_MOVED_BEFORE = frozenset({
    "repos", "farewells", "activity_at", "handled", "handed_off_at", "handoff_backends", "handoffs", "seen", "shown",
    "plans", "mentions", "mention_retries"})
# When GitHub was last asked and whether the user is an admin there. Under the old name there was no repository to ask
# about: that is not an answer about the new one, which is asked at once instead of when the old answer runs out.
_ASKED_AGAIN = ("admin_groups", "invite_checks")
# In state.json once M2 has run: the labels in config.json are the user's own names (groups.group_label). An earlier
# version wrote each group's default name there; one the user writes now, even the same, stays.
LABELS_OWN = "labels_own"


def _rekey(mapping, convert, *, strict=True):
    """mapping with its keys converted; two that become one stop the migration, and so does a name of two groups.
    Not strict: what is under an old name is what an earlier version left behind, which nothing has read since: it
    goes when the new key has an entry of its own, or when it cannot be told whose it is (convert gives None)."""
    result = {}
    for old, value in mapping.items():
        new = convert(old, strict=strict)
        if not strict and (new is None or new != old and new in mapping):
            continue
        if new in result:
            raise ValueError(f"群键迁移目标冲突：{new}")
        result[new] = value
    return result


def _own_upgrades(state):
    """M4: an upgrade this device pushed, which an earlier version kept in the group's scan record (own_upgrade), is
    one of its own pushes (send.push_own: state.own_commits[key] = {commit: [paths]}). One that cannot be read goes."""
    for key, record in state.get("repos", {}).items():
        if not isinstance(record, dict) or "own_upgrade" not in record:
            continue
        sha = record.pop("own_upgrade")
        try:
            root = bridgeroot.bridge_root(record.get("scan_inputs", {}))
        except (AttributeError, ValueError):
            continue
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha):
            continue
        table = state.setdefault("own_commits", {})
        if not isinstance(table.get(key), dict):
            table[key] = {}
        table[key].setdefault(sha, sorted(bridgeroot.paths(root).upgrade))


def _plan(store, repos, config_path):
    aliases = {}
    keys = {group_key(repo) for repo in repos}
    if len({key.casefold() for key in keys}) != len(repos):
        raise ValueError("群组键重复")
    for repo in repos:
        key = group_key(repo)
        aliases.setdefault(key, set()).add(key)
        aliases.setdefault(repo.get("name", key), set()).add(key)

    def resolve(old, *, strict=True):
        targets = aliases.get(old, {old})
        if len(targets) == 1:
            return next(iter(targets))
        if strict:
            raise ValueError(f"旧群名 {old} 对应多个群，请先核对归属")
        return old if old in keys else None   # the key of one of them now: that one's

    def compound(old, *, attention=False, strict=True):
        parts = json.loads(old)
        if not isinstance(parts, list) or not parts:
            raise ValueError("旧群复合键格式无效")
        index = int(attention and len(parts) == 4 and parts[0] == "warning")
        parts[index] = resolve(parts[index], strict=strict)
        return None if parts[index] is None else Store.key(*parts)

    writes, moves, removals = {}, {}, []
    retry = []
    old_state = read_json(store.path, {})
    labels_own = bool(old_state.get(LABELS_OWN))
    if config_path is not None:
        config = locations.read_config(config_path)
        updated = copy.deepcopy(config)
        for entry in updated["repos"]:
            normalize(entry)
            if entry.pop("needs_roster", False):
                retry.append(group_key(entry))
            # M2, once: an earlier version wrote every group's default name as its label, which would go before the
            # name in GROUP.md. A label is the user's own name from now on (groupadmin.set_group_label).
            if not labels_own and entry.get("label") == default_label(entry):
                del entry["label"]
        if [r["key"] for r in updated["repos"]] != [group_key(r) for r in repos]:
            raise ValueError("迁移期间配置已更改，请重试")
        if updated != config:
            writes[config_path] = updated

    for old, record in old_state.get("repos", {}).items():
        previous = record.get("scan_inputs", {}).get("github")
        if previous and old != resolve(old):
            source = {"github": previous}
            normalize(source)
            if source["key"].casefold() != resolve(old).casefold():
                raise ValueError(f"旧群 {old} 记录的 github 与当前配置不一致")
    state = copy.deepcopy(old_state)
    if "member_events" in state:
        from .notices import migrate as migrate_notices
        migrate_notices(state)
    for key in retry:
        state.setdefault("roster_retry", {})[key] = True
    for field in _ASKED_AGAIN:
        if isinstance(state.get(field), dict):
            state[field] = {k: v for k, v in state[field].items() if resolve(k, strict=False) == k}
    for fields, convert in ((GROUP_STATE_FIELDS, resolve), (GROUP_ITEM_FIELDS, compound)):
        for field in fields:
            if isinstance(state.get(field), dict):
                state[field] = _rekey(state[field], convert, strict=field in _MOVED_BEFORE)
    # Also with no group yet (once there is a state.json to keep it): the first group's label, written by this version
    # only when the user renames it, is the user's own as well.
    if config_path is not None and (updated["repos"] or old_state) and not labels_own:
        state[LABELS_OWN] = True
    _own_upgrades(state)
    if "tray_repos" in state:
        state["tray_repos"] = list(map(resolve, state["tray_repos"]))
    for holder, field in group_item_lists(state):
        holder[field] = [compound(k, attention=True) for k in holder[field]]
    for repo in repos:
        key = group_key(repo)
        records = state.get("repos", {})
        if key in records:
            records[key] = changes.scoped_record(records[key], repo)
    if state != old_state:
        writes[store.path] = state

    settings_path = locations.settings_file(store.data)
    if settings_path.exists():
        original = backends.read_settings(store.data)
        settings = dict(original)
        remarks = settings.get("remarks", {})
        if remarks and all(isinstance(v, str) for v in remarks.values()):
            if len(keys) != 1:
                raise ValueError("旧版全局备注无法归属到唯一群组，请先核对归属")
            settings["remarks"] = {next(iter(keys)): remarks}
        elif remarks and not all(isinstance(v, dict) for v in remarks.values()):
            raise ValueError("旧版备注格式不一致")
        for field in PER_GROUP:   # each group's entries move with its key (group_reminder_modes too)
            if isinstance(settings.get(field), dict):
                settings[field] = _rekey(settings[field], resolve)
        if settings != original:
            writes[settings_path] = settings

    for path in store.queue.glob("*.json"):
        item = read_json(path)
        old = item["repo"]
        new = resolve(old)
        if new != old:
            migrated = dict(item, repo=new)
            dest, existing = store._queue_path(new, item["filename"])
            if (existing is not None and existing != migrated) or dest in writes:
                raise ValueError("旧待审信与目标群的待审信冲突")
            writes[dest] = migrated
            removals.append(path)
    for old, targets in aliases.items():
        if targets == {old}:
            continue
        # A group's cache and its handoff files (each group has a folder of its own) move with its key.
        for folder in (changes._directory, lambda store, group: store.handoff_dir(group)):
            directory = folder(store, old)
            if directory.exists() and resolve(old) != old:
                moves[directory] = folder(store, resolve(old))
    moves = {src: dst for src, dst in moves.items() if src.exists()}
    if any(dst.exists() for dst in moves.values()):
        raise ValueError("目标群的缓存或交接单已存在")
    return writes, moves, removals


def migrate(store, repos, config_path=None):
    """两把既有短事务锁按固定顺序获取。保留原始字节供发布失败时回滚。"""
    with _mutex(store.guard), _mutex(store.data / ".settings.guard"):
        diagnostic = store.data / "group-diagnostics.json"
        notes = {"missing_github": [group_key(r) for r in repos if not r.get("github")]}
        try:
            writes, moves, removals = _plan(store, repos, config_path)
            if notes["missing_github"]:
                if notes != read_json(diagnostic, {}):
                    writes[diagnostic] = notes
            elif diagnostic.exists():
                removals.append(diagnostic)
            _publish(writes, moves, removals)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            notes["error"] = str(error)[:300]
            if isinstance(error, StateDamaged):
                notes["state_damaged"] = True
            try:
                write_json(diagnostic, notes)
            except OSError:
                pass  # 整个目录不可写时，扫描仍会将失败原因交给 health。
            if isinstance(error, StateDamaged):
                raise
            raise ValueError(f"群键迁移失败：{error}") from error
    try:
        migrate_handoffs(store, repos)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        # The old state still works as it did (state.put, Store.finishing); the next run tries again.
        store.log(f"转交记录迁移失败：{error}")  # i18n: log


def _legacy(store, state):
    """Whether anything is left of the version that marked a letter as read when it was handed off."""
    if any(status == "handed_off" for status in state.get("handled", {}).values()):
        return True
    if state.get("handed_off_at") or state.get("handoff_backends"):
        return True
    if "card_history" in state or "last_card_target" in state:
        return True
    try:
        settings = backends.read_settings(store.data)
    except (OSError, ValueError):
        settings = {}
    if "handoff_target" in settings and settings["handoff_target"] is None:
        return True
    return any(any(field in (read_json(path) or {}) for field in _QUEUE_FIELDS) for path in store.queue.glob("*.json"))


def migrate_handoffs(store, repos):
    """The old handoff marked the letter as read at once ("handed_off" and a queued receipt). Now a handoff is a
    record in handoffs[key], and a letter is read once its receipt is out, whoever queued it (design 4.10):

    - each handed_off letter gets a "legacy" record (target unknown when none was kept, never taken for Claude);
    - a receipt that version queued and that has not gone out yet goes out as any does (an AI that has the letter
      marks it as read now too): its letter is read from then on, and one notice per group says so;
    - what is no longer taken as read is for the remote to say, its group is scanned again in full: with no receipt
      queued any more nothing here says whether it went out (queuing it may have failed, or the failed task was
      discarded). Checked there, the letter stays out of review; still unchecked, it comes back, as one whose
      receipt was refused does (its failed task stays, to be tried again or discarded, or for a new receipt to
      take its place: outbox.enqueue_task);
    - the per-letter fields of the old model go, and a saved "no target" (null) becomes no saved target. A group no
      longer configured has nothing left to scan or deliver here: its old keys without a queued receipt just go;
    - a device card continued once ("card_history", which refused a second time) gets a "legacy" record: it still
      shows as continued and can be continued again; one an API answered gets an "advised" record and is not
      continued. Its read receipt is left as it is.

    Each group's delivery guard is taken first, as delivery takes it before the state, so nothing changes under a
    receipt that is being pushed; a busy group is left for the next run. state.json is copied to HANDOFF_BACKUP once,
    before the first change, and written only when something changed. Running it again changes nothing."""
    if not store.path.exists() or not _legacy(store, read_json(store.path, {}) or {}):
        return
    from . import notices
    from .i18n import t
    by_group = {group_key(repo): repo for repo in repos}
    with ExitStack() as stack:
        held = set()
        for group in sorted(by_group):
            try:
                stack.enter_context(delivery_guard(by_group[group], store))
                held.add(group)
            except LockBusy:
                continue
        with _mutex(store.guard), _mutex(store.data / ".settings.guard"):
            backup = store.data / HANDOFF_BACKUP
            if not backup.exists():
                write_text_atomic(backup, store.path.read_bytes().decode("utf-8"))
            state = store._read_state()
            before = json.dumps(state, sort_keys=True, ensure_ascii=True)
            now = time.time()
            handled = state["handled"]
            started = state.get("handed_off_at", {})
            targets = state.get("handoff_backends", {})
            going = {}
            for key in [k for k, status in handled.items() if status == "handed_off"]:
                group, filename, fingerprint = json.loads(key)
                tasks = [task for task in state["outbox"].values() if task.get("kind") == "read"
                         and task.get("queue_key") == key and task.get("status") in ("pending", "failed")]
                if group not in by_group:
                    if not tasks:
                        del handled[key]
                        started.pop(key, None)
                        targets.pop(key, None)
                    continue
                if group not in held:
                    continue
                item = dict(repo=group, filename=filename, fingerprint=fingerprint)
                note = None
                old = locations.handoff_dir(store.data) / (hashlib.sha256(key.encode("utf-8", "surrogatepass"))
                                                .hexdigest()[:24] + ".md")
                new = store.handoff_path(item)
                if old.is_file() and not old.is_symlink():
                    if not new.exists():
                        new.parent.mkdir(parents=True, exist_ok=True)
                        old.rename(new)
                    old.with_suffix(".command").unlink(missing_ok=True)
                if new.is_file():
                    note = new.relative_to(locations.handoff_dir(store.data.absolute())).as_posix()
                target = targets.get(key)
                records = state.setdefault("handoffs", {}).setdefault(key, [])
                if not any(r.get("outcome") == "legacy" for r in records):
                    records.insert(0, dict(id=uuid.uuid4().hex, at=started.get(key),
                                           target=target if isinstance(target, str) else None, mode="new",
                                           workspace=None, note=note, token=None, outcome="legacy",
                                           session=None, claimed_at=None, migrated_at=now))
                if any(task["status"] == "pending" for task in tasks):
                    going[group] = going.get(group, 0) + 1
                # Read or not is for the remote to say: the next full scan of the group, which pushes what is queued
                # first, puts the letter back to review only while its receipt there is still unchecked.
                del handled[key]
                state["repos"].setdefault(group, {})["scan_incomplete"] = True
                started.pop(key, None)
                targets.pop(key, None)
            for mapping in (started, targets):
                for key in [k for k in mapping if handled.get(k) != "handed_off"]:
                    del mapping[key]
            history = state.pop("card_history", None)
            state.pop("last_card_target", None)
            for card, row in history.items() if isinstance(history, dict) else ():
                if not isinstance(row, dict):
                    continue
                records = state.setdefault("handoffs", {}).setdefault(store.key("devices", card), [])
                if any("migrated_at" in r for r in records):
                    continue
                from .apibackends import is_entry_id
                from .device_protocol import timestamp
                try:
                    at = timestamp(row.get("continued_at"))
                except (ValueError, TypeError):
                    at = None
                target = row.get("continued_by")
                # An API that version "continued" it with only answered: it is advice now, and the card is not
                # continued (no reply was kept, so there is nothing to open).
                api = is_entry_id(target)
                records.insert(0, dict(id=uuid.uuid4().hex, at=at, target=target if isinstance(target, str) else None,
                                       mode="advice" if api else "new", workspace=None, note=None, token=None,
                                       outcome="advised" if api else "legacy", session=None, claimed_at=None,
                                       migrated_at=now))
            if "handoff_backends" in state and not targets:
                del state["handoff_backends"]
            for group, count in going.items():
                params = dict(n=count)
                notices.add(store, state, by_group[group], "handoff", t("notice_handoff_legacy", "zh", **params),
                            title=t("notice_title_handoff", "zh"), title_key="notice_title_handoff",
                            text_key="notice_handoff_legacy", params=params)
            queued = {}
            for path in store.queue.glob("*.json"):
                item = read_json(path)
                if not isinstance(item, dict) or not any(field in item for field in _QUEUE_FIELDS):
                    continue
                queued[path] = {k: v for k, v in item.items() if k not in _QUEUE_FIELDS}
                key = store.item_key(item)
                records = state.setdefault("handoffs", {}).setdefault(key, [])
                if item.get("handed_off") and not any(r.get("outcome") == "legacy" for r in records):
                    # Back in review a day after an old handoff: where it went is kept as a record.
                    target = item.get("handoff_backend")
                    records.insert(0, dict(id=uuid.uuid4().hex, at=item.get("handed_off_at"),
                                           target=target if isinstance(target, str) else None, mode="new",
                                           workspace=None, note=None, token=None, outcome="legacy",
                                           session=None, claimed_at=None, migrated_at=now))
                if not records:
                    del state["handoffs"][key]
            if not state.get("handoffs"):
                state.pop("handoffs", None)   # as it was read: nothing recorded, nothing written
            if json.dumps(state, sort_keys=True, ensure_ascii=True) != before:
                store.save(state)
            for path, item in queued.items():
                write_json(path, item)
            try:
                settings = backends.read_settings(store.data)
            except FileNotFoundError:
                settings = {}
            if "handoff_target" in settings and settings["handoff_target"] is None:
                del settings["handoff_target"]   # the old "not set" (only open the folder): now chosen each time
                write_json(locations.settings_file(store.data), settings)


def _publish(writes, moves, removals):
    with ExitStack() as rollback:
        for src, dst in moves.items():
            src.rename(dst)
            rollback.callback(dst.rename, src)
        for path, value in writes.items():
            original = path.read_bytes().decode("utf-8") if path.exists() else None
            write_json(path, value)
            if original is None:
                rollback.callback(path.unlink, missing_ok=True)
            else:
                rollback.callback(write_text_atomic, path, original)
        for path in removals:
            original = path.read_bytes().decode("utf-8")
            path.unlink()
            rollback.callback(write_text_atomic, path, original)
        rollback.pop_all()

