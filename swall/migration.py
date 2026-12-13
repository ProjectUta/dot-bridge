"""在状态锁和设置锁内迁移旧群键；所有目标先校验，逐文件原子发布。"""
import copy
import json
from contextlib import ExitStack

from . import backends, changes
from .groups import group_key, normalize
from .state import Store, _mutex, read_json, write_json, write_text_atomic


def _rekey(mapping, convert):
    result = {}
    for old, value in mapping.items():
        new = convert(old)
        if new in result:
            raise ValueError(f"群键迁移目标冲突：{new}")
        result[new] = value
    return result


def _plan(store, repos, config_path):
    aliases = {}
    keys = {group_key(repo) for repo in repos}
    if len({key.casefold() for key in keys}) != len(repos):
        raise ValueError("群组键重复")
    for repo in repos:
        key = group_key(repo)
        aliases.setdefault(key, set()).add(key)
        aliases.setdefault(repo.get("name", key), set()).add(key)

    def resolve(old):
        targets = aliases.get(old, {old})
        if len(targets) != 1:
            raise ValueError(f"旧群名 {old} 对应多个群，请先核对归属")
        return next(iter(targets))

    def compound(old, *, attention=False):
        parts = json.loads(old)
        if not isinstance(parts, list) or not parts:
            raise ValueError("旧群复合键格式无效")
        index = int(attention and len(parts) == 4 and parts[0] == "warning")
        parts[index] = resolve(parts[index])
        return Store.key(*parts)

    writes, moves, removals = {}, {}, []
    retry = []
    if config_path is not None:
        config = json.loads(config_path.read_text(encoding="utf-8-sig"))
        updated = copy.deepcopy(config)
        for entry in updated["repos"]:
            normalize(entry)
            if entry.pop("needs_roster", False):
                retry.append(group_key(entry))
        if [r["key"] for r in updated["repos"]] != [group_key(r) for r in repos]:
            raise ValueError("迁移期间配置已更改，请重试")
        if updated != config:
            writes[config_path] = updated

    old_state = read_json(store.path, {})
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
    for field in ("repos", "farewells"):
        if field in state:
            state[field] = _rekey(state[field], resolve)
    for field in ("handled", "handed_off_at", "handoff_backends", "seen", "shown", "plans", "mentions", "mention_retries"):
        if field in state:
            state[field] = _rekey(state[field], compound)
    if "tray_repos" in state:
        state["tray_repos"] = list(map(resolve, state["tray_repos"]))
    for obj, field in ((state, "tray_letters"), (state, "attention_before_ack"),
                       (state.get("last_ui_launch", {}), "attention")):
        if field in obj:
            obj[field] = [compound(k, attention=True) for k in obj[field]]
    for repo in repos:
        key = group_key(repo)
        records = state.get("repos", {})
        if key in records:
            records[key] = changes.scoped_record(records[key], repo)
    if state != old_state:
        writes[store.path] = state

    settings_path = store.data / "settings.json"
    if settings_path.exists():
        original = backends.read_settings(store.data)
        settings = dict(original)
        if "starred" in settings:
            settings["starred"] = _rekey(settings["starred"], resolve)
        remarks = settings.get("remarks", {})
        if remarks and all(isinstance(v, str) for v in remarks.values()):
            if len(keys) != 1:
                raise ValueError("旧版全局备注无法归属到唯一群组，请先核对归属")
            settings["remarks"] = {next(iter(keys)): remarks}
        elif remarks:
            if not all(isinstance(v, dict) for v in remarks.values()):
                raise ValueError("旧版备注格式不一致")
            settings["remarks"] = _rekey(remarks, resolve)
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
            moves[store.handoff_path(item)] = store.handoff_path(migrated)
    for old_id in old_state.get("handed_off_at", {}):
        old, filename, fingerprint = json.loads(old_id)
        new = resolve(old)
        if old != new:
            item = dict(repo=old, filename=filename, fingerprint=fingerprint)
            moves[store.handoff_path(item)] = store.handoff_path(dict(item, repo=new))
    # 终端启动脚本嵌有旧交接单路径，下次打开交接单时重新生成。
    removals.extend(path.with_suffix(".command") for path in moves if path.with_suffix(".command").is_file())
    for old, targets in aliases.items():
        if targets == {old}:
            continue
        directory = changes._directory(store, old)
        if directory.exists() and resolve(old) != old:
            moves[directory] = changes._directory(store, resolve(old))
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
            try:
                write_json(diagnostic, notes)
            except OSError:
                pass  # 整个目录不可写时，扫描仍会将失败原因交给 health。
            raise ValueError(f"群键迁移失败：{error}") from error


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

