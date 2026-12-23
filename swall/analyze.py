"""通过固定的无工具 CLI 调用取得只读分析，再在本机复验结构。"""

import json
import re

from . import backends, i18n, richtext
from .bridgeroot import DEFAULT_ROOT, paths
from .gitio import GitError
from .parser import FormatError, parse_letter, valid_filename


START = "<<<LETTER_START>>>"
END = "<<<LETTER_END>>>"
# 5: background letters are limited to letters reviewed on this machine; older analyses may quote pending letters.
# 7: summarize every point and question in plain words. Drafting belongs to handoff.
# 8: only displayed and handled letters, visible excerpts and checked status blobs are background.
# 9: short, and about the reader first; differs: where the sender departs from our plan (own_letters, STATUS).
SCHEMA_VERSION = 9
# Statuses written only by a person acting in the review window. ignored and read_elsewhere do not count.
REVIEWED = ("replied", "marked_read", "handed_off")
MAX_TRANSLATION = 30000
STATUS_BYTES = 16 * 1024
HISTORY_BYTES = 4 * 1024
HISTORY_COUNT = 5
OWN_BYTES = 8 * 1024
OWN_COUNT = 3
OWN_WINDOW = 30   # The last commits looked at for them.
DIFF_BYTES = 64 * 1024
BLOCK_NAMES = ("LETTER", "TITLE", "READER", "STATUS", "HISTORY", "DIFF", "ANNOUNCEMENT", "SENDER",
               *(f"HISTORY_{i}" for i in range(1, HISTORY_COUNT + 1)),
               *(f"OWN_{i}" for i in range(1, OWN_COUNT + 1)))
MARKERS = tuple(f"<<<{name}_{end}>>>" for name in BLOCK_NAMES for end in ("START", "END"))


def _prompts(lang):
    language = i18n.LANGS[lang]
    return (i18n.t("analysis_task", lang, language=language),
            i18n.t("analysis_system", lang, language=language))


TASK, SYSTEM = _prompts("zh")
_PROPERTIES = {
    "translated_title": {"type": "string", "maxLength": 300},
    "translated_body": {"type": "string", "maxLength": MAX_TRANSLATION},
    "situation": {"type": "string", "maxLength": 30000},
    "differs": {"type": "string", "maxLength": 30000},
    "said": {"type": "string", "maxLength": 30000},
    "did": {"type": "string", "maxLength": 30000},
    "suspicious_instructions": {
        "type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 500},
    },
    "risk_level": {"type": "string", "enum": ["low", "medium", "high"]},
}
# The digest, in the order it is shown.
POINTS = ("situation", "differs", "said", "did")
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": _PROPERTIES, "required": list(_PROPERTIES),
}


def _value_ok(value, rules):
    """按本模块用到的 JSON Schema 子集复验一个值：string、boolean、array、object。"""
    kind = rules["type"]
    if kind == "string":
        return (isinstance(value, str) and len(value) <= rules.get("maxLength", len(value))
                and ("enum" not in rules or value in rules["enum"]))
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "array":
        return (isinstance(value, list) and len(value) <= rules["maxItems"]
                and all(_value_ok(item, rules["items"]) for item in value))
    if kind == "object":
        properties = rules["properties"]
        return (isinstance(value, dict) and value.keys() == properties.keys()
                and all(_value_ok(value[key], sub) for key, sub in properties.items()))
    return False


def _analysis_error(record, properties=_PROPERTIES):
    if not isinstance(record, dict) or record.keys() != properties.keys():
        return "分析字段缺失或含多余字段"
    for key, rules in properties.items():
        value = record[key]
        if rules["type"] == "string":
            if not isinstance(value, str) or len(value) > rules.get("maxLength", len(value)):
                return f"分析字段 {key} 类型或长度无效"
            if "enum" in rules and value not in rules["enum"]:
                return f"分析字段 {key} 枚举值无效"
        elif rules["type"] == "array":
            if not isinstance(value, list) or len(value) > rules["maxItems"]:
                return f"分析字段 {key} 列表无效"
            if not all(_value_ok(item, rules["items"]) for item in value):
                return f"分析字段 {key} 列表项无效"
        elif not _value_ok(value, rules):
            return f"分析字段 {key} 类型或长度无效"
    try:
        json.dumps(record, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        return "分析含无效的 Unicode 字符"
    return None


def _strip_markers(text, markers):
    if "<<<" not in text:
        return text
    # 用栈消除嵌套标记。删除后可能露出另一个标记的前半段。
    chars = []
    for char in text:
        chars.append(char)
        if char == ">" and chars[-3:] == [">", ">", ">"]:
            for marker in markers:
                if "".join(chars[-len(marker):]) == marker:
                    del chars[-len(marker):]
                    break
    return "".join(chars)


def strip_letter_markers(text):
    return _strip_markers(text, (START, END))


def data_block(name, text, limit=None):
    safe = _strip_markers(text.replace("@", "＠"), MARKERS).encode("utf-8")  # i18n: cli
    if limit is not None:
        safe = safe[:limit].decode("utf-8", "ignore").encode("utf-8")
    return f"<<<{name}_START>>>\n".encode() + safe + f"\n<<<{name}_END>>>\n".encode()


def reviewed_letters(handled, repo, shown):
    """本机 state["handled"] 里已读（人标的，或转交后 AI 拿到时自动标的）、且
    state["shown"] 记着审核窗口显示过全文（当时分析已完成）的信，
    返回 {(文件名, 指纹)}。两者的键都是 Store.key(仓库, 文件名, 指纹)。"""
    reviewed = set()
    for key, status in handled.items():
        # The header can mark a letter read without opening its body.
        if status not in REVIEWED or key not in shown:
            continue
        try:
            group, name, fingerprint = json.loads(key)
        except (TypeError, ValueError):
            continue
        # A hand-edited or damaged state.json must not stop the scan: an unhashable part would raise TypeError.
        if group == repo and isinstance(name, str) and isinstance(fingerprint, str):
            reviewed.add((name, fingerprint))
    return frozenset(reviewed)


def _shown_text(name, letter):
    """A letter as background: only what the review window shows. reply_to is free text the window never displays, the
    body goes as the window draws it, and characters that draw as nothing are left out."""
    return richtext.visible(f"{name}\nfrom: {letter.sender}\nto: {', '.join(letter.to)}\n"
                            f"type: {letter.type}\n\n{richtext.drawn_text(letter.body)}")


def own_letters(git, commits, me, *, roster, max_letter_bytes, root=DEFAULT_ROOT):
    """What the user sent last from this device, newest first: where our plan is read (differs). Chat (闲聊) holds none, as
    for the status file (send._status_update_at_sha).
    commits: the ones this device pushed for them (state["send_receipts"], oldest first). The letters are read there and
    not in the tree, where any member can write one that says it is from me. A commit that is gone is left out; [] when
    the letters cannot be read: the letter is analysed without them."""
    # A hand-edited or damaged state.json must neither stop the scan nor give Git an option.
    commits = [sha for sha in commits if isinstance(sha, str)
               and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha)][-OWN_WINDOW:]
    if not commits:
        return []
    folder = paths(root).inbox + "/"
    try:
        added = {path.removeprefix(folder): new[1] for _, path, modes, new, _ in git.written_by(commits, folder)
                 if modes == (b"000000", b"100644")}
        names = sorted(filter(valid_filename, added), reverse=True)
        blobs = git.blobs([added[name] for name in names], max_letter_bytes=max_letter_bytes)
        letters = [parse_letter(name, blobs[added[name]].decode("utf-8"), roster) for name in names]
    except (GitError, UnicodeDecodeError):
        return []
    return [_shown_text(name, letter) for name, letter in zip(names, letters)
            if not isinstance(letter, FormatError) and letter.sender == me
            and letter.type != "闲聊"][:OWN_COUNT]  # i18n: wire


def gather_context(git, pinned, me, sender, current, *, inbox, archive, roster, max_letter_bytes,
                   reviewed=frozenset(), status_blob=None, root=DEFAULT_ROOT):
    """从固定树的普通 blob 选取背景。本人状态文件只在它是 100644、blob 等于 status_blob（状态检查以当前版本
    判为安全的那一份，statuscheck.safe_blob）时才取；None 表示不取。root：群根（bridgeroot.bridge_root），
    inbox、archive 由调用方按同一个群给。
    往来信只取 reviewed 里的（文件名, 指纹）：本机审过、内容没变的信。
    树上的回执、所在目录和 from 谁都能改，不作为审过的依据。按文件名时间倒序，再按严格信头核对双方。
    摘录只含审核窗口显示的部分：文件名、from、to、type 和窗口画出来的正文（reply_to 窗口不显示，不放；代码围栏
    开头行的信息串窗口不画，也不放），并去掉画出来看不见的字符。"""
    status = ""
    entry = git.objects(pinned, paths(root).status).get(f"{me}.md")
    regular = (b"100644", b"100755")
    # Any member can rewrite it without a path warning. The status check reads only 100644 files, and while
    # letters are analysed only the previous scan's result exists, so a file changed since then waits a scan.
    if status_blob is not None and entry and entry[0] == b"100644" and entry[2] == status_blob:
        data = git.run("cat-file", "blob", entry[2], max_output=STATUS_BYTES).stdout
        status = data.decode("utf-8", "ignore")
    history = []
    names = {name for name, _ in reviewed}
    for name in sorted((archive.keys() | inbox.keys()) & names, reverse=True):
        if name == current or not valid_filename(name):
            continue
        for entries in (inbox, archive):
            entry = entries.get(name)
            if not entry or entry[0] not in regular or entry[1] > max_letter_bytes:
                continue
            # Same decoding and parsing as Snapshot.letters, so the fingerprint matches what was reviewed.
            data = git.run("cat-file", "blob", entry[2]).stdout
            try:
                letter = parse_letter(name, data.decode("utf-8"), roster)
            except UnicodeDecodeError:
                continue
            if isinstance(letter, FormatError) or (name, letter.fingerprint) not in reviewed:
                continue
            if {me, sender} <= {letter.sender, *letter.to}:
                history.append(_shown_text(name, letter).encode("utf-8")[:HISTORY_BYTES].decode("utf-8", "ignore"))
                break
        if len(history) == HISTORY_COUNT:
            break
    return status, history


def _body_length(text):
    # Standalone callers can pass a complete wire-format letter or just prose.
    lines = text.split("\n")
    if lines[0].removeprefix("\ufeff").rstrip("\r") == "---":
        start = next((i + 1 for i in range(1, len(lines)) if lines[i].rstrip("\r") == "---"), None)
        if start is not None:
            for i in range(start, len(lines)):
                if lines[i].rstrip() == "## 已读确认":  # i18n: letter
                    return sum(len(line) + 1 for line in lines[start:i])
    return len(text)


def translation_too_long(text, body=None):
    return (len(body) if body is not None else _body_length(text)) > MAX_TRANSLATION


def analyze_letter(text, config, *, context=("", ()), me=None, command_prefix=None, temp_root=None,
                   backend=None, data=None, lang=None, body=None, title="", own=()):
    lang = i18n.current(data) if lang is None else lang
    task, system = _prompts(lang)
    too_long = translation_too_long(text, body)
    if too_long:
        task += " " + i18n.t("analysis_skip_translation", lang)
    status, history = context
    parts = [data_block("LETTER", text)]
    if title:
        parts.append(data_block("TITLE", title))
    if me:
        parts.append(data_block("READER", me))
    if status:
        parts.append(data_block("STATUS", status, STATUS_BYTES))
    for i, letter in enumerate(own[:OWN_COUNT], 1):
        parts.append(data_block(f"OWN_{i}", letter, OWN_BYTES))
    for i, letter in enumerate(history[:HISTORY_COUNT], 1):
        parts.append(data_block(f"HISTORY_{i}", letter, HISTORY_BYTES))
    report, error = run_analysis(config, task, system, SCHEMA, b"".join(parts), command_prefix=command_prefix,
                                 temp_root=temp_root, backend=backend, data=data)
    if too_long and report is not None:
        report["translated_body"] = ""
        report["translated_title"] = ""
    return report, error


def analysis_cache_matches(item, me, lang="zh"):
    report = item.get("analysis")
    return (item.get("analysis_version") == SCHEMA_VERSION and item.get("analysis_me", me) == me
            and item.get("analysis_language") == lang
            and (report is None or _analysis_error(report) is None))


def prior_risk(item, me):
    """Only the safety fields survive an upgrade, for the same letter and reader."""
    version = item.get("analysis_version")
    if (type(version) is not int or not 5 <= version <= SCHEMA_VERSION or item.get("format_error")
            or item.get("analysis_me", me) != me):
        return None
    # An earlier upgrade may still be awaiting reanalysis when this upgrade runs.
    source = item.get("analysis") if version < SCHEMA_VERSION else None
    if source is None:
        source = item.get("prior_risk")
    fields = ("risk_level", "suspicious_instructions")
    if isinstance(source, dict) and all(_value_ok(source.get(k), _PROPERTIES[k]) for k in fields):
        return {k: source[k] for k in fields}
    return None


def cached_analysis(item, me, lang="zh"):
    if not item.get("format_error") and analysis_cache_matches(item, me, lang):
        return item.get("analysis"), item.get("analysis_error")
    return None, None


def run_analysis(config, task, system, schema, stdin, *, command_prefix=None, temp_root=None, backend=None, data=None):
    """信件与 diff 共用同一无工具进程、环境白名单和本地复验。"""
    try:
        analysis = backends.analyze(config, task, system, schema, stdin, command_prefix, temp_root, backend, data)
    except ValueError as error:
        return None, str(error)
    error = _analysis_error(analysis, schema["properties"])
    return (None, error) if error else (analysis, None)
