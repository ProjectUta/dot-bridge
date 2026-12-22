"""Status line, tray and verdict texts in zh/en/ja. lang=None stays the Chinese of the session report and main.py
health, and does not load i18n."""
import ast
import itertools
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from swall import health, i18n, notices, verdict
from swall.catalog import verdict as verdict_catalog
from swall.state import Store, write_json
from swall.tray import core
from tests.fakeclock import FakeClock
from tests.helpers import app, proc, scenarios
from tests.helpers.scenarios import alive, healthy

# Chinese characters, kana and full-width punctuation: none may be left in an English text.
CJK = re.compile("[\u3000-\u303f\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]")
KANA = re.compile("[\u3040-\u30ff]")
NOW = {"wall": 1_800_000_000.0, "awake": 50_000.0, "cont": 60_000.0}
REPO = "acme/sky"
LANGS = ("zh", "en", "ja")
time_utc = time.gmtime   # a fixed zone for the clock texts

# Facts to vary one at a time. Every text is a stored Chinese original the catalogs know, or ASCII.
ERRORS = (None, {"type": None, "text": "扫描提前退出", "where": None},
          {"type": "ValueError", "text": "退出码 3", "where": "scan.py:10"}, {"type": None, "text": "", "where": None},
          {"type": None, "text": "安全墙状态记录出错（finish），这次的结果不可信", "where": None}, "plain error", "")
AXES = {
    "state": ["missing", "unreadable", "schema", "incomplete", "other"], "seconds": [30, 600, 9000, None],
    "ended": [True, False], "count": [1, 3], "letters": [2, None, 0],
    "result": ["config", "crash", "failed", "terminated", "busy", "weird", None, "ok", "lock_lost", "repo_errors"],
    "text": ["扫描提前退出", None, "x" * 300, "fatal: unable to access"],
    "class": ["auth", "roster", "disk", "network", "other", None, "strange"], "busy": ["busy", None],
    "status": ["skipped", "error", "weird", None, "partial", "ok", "unknown"],
    "seen": [NOW["wall"] - 60, NOW["wall"] - 90000, None], "repos": [[REPO], [REPO, "acme/two"], []],
    "before": [True, False], "current": [True, False], "where": ["scan.py:1", None],
    "since": [NOW["wall"] - 120, NOW["wall"] - 90000], "error": list(ERRORS),
    "at": [NOW["wall"] - 120, NOW["wall"] - 90000], "starts": [1, 3],
}
CODES = (verdict.ORDER + verdict.HINTS + verdict.TRAY + verdict.APP
         + ("GROUP_MIGRATION", "UPDATE_UNVERIFIED", "MISSING_GITHUB"))


def _variants():
    base = {key: values[0] for key, values in AXES.items()}
    found = [dict(base)]
    for key, values in AXES.items():
        found += [dict(base, **{key: value}) for value in values[1:]]
    found += [dict(base, result=result, before=before, error=error) for result, before, error
              in itertools.product(["crash", "weird", "terminated", None], [True, False], [None, ERRORS[2]])]
    return found


def _texts(lang):
    """[(tag, text or exception type)] for every finding text, confirmation and first line."""
    out = []

    def emit(tag, call):
        try:
            out.append((tag, call()))
        except Exception as error:   # REPO_FAIL with an unknown class raises KeyError, as it always did
            out.append((tag, type(error)))

    for code, (i, facts), plain in itertools.product(CODES, enumerate(_variants()), (False, True)):
        repo = REPO if code in verdict.REPO + ("OFFLINE", "ATTEMPT_FAILED", "MISSING_GITHUB") else None
        f = verdict.Finding(code, "red", repo, facts)
        if code in verdict.TRAY:
            emit((code, i, plain), lambda: verdict.tray_text(f, plain, lang=lang))
        elif code in verdict.HINTS + verdict.APP or code in ("UPDATE_UNVERIFIED", "MISSING_GITHUB"):
            emit((code, i, plain), lambda: verdict.hint_text(f, NOW, localtime=time_utc, plain=plain, lang=lang))
        else:
            emit((code, i, plain), lambda: verdict.reason(f, NOW, localtime=time_utc, plain=plain, lang=lang))
    for why, seconds in itertools.product(["no_end", "no_repos", "unfinished", "run_clock", "no_repo_record",
                                           "no_repo_success", "liveness", "file", None], [10, 700, 8000]):
        emit(("confirm", why, seconds), lambda: verdict._confirm_text({"why": why, "seconds": seconds}, lang=lang))
    for tag, v in _verdicts():
        emit(("line", tag), lambda: verdict.first_line(v, NOW, localtime=time_utc, lang=lang))
    return out


def _stamp(back, slept=0.0):
    return {"wall": NOW["wall"] - back - slept, "awake": NOW["awake"] - back, "cont": NOW["cont"] - back - slept}


def _verdicts():
    F, V = verdict.Finding, verdict.Verdict
    base = {key: values[0] for key, values in AXES.items()}
    found = [("clock", V(state="clock")), ("not ok", V(last=None)),
             ("unscoped", V(last={"at": _stamp(100)}, unscoped=True)), ("attempt bare", V(attempt_failed=[REPO])),
             ("interrupted", V(hints=[F("LAST_INTERRUPTED", "hint", None, {"current": True})]))]
    found += [(f"red {code}", V(red=[F(code, "red", REPO if code in verdict.REPO else None, dict(base))]))
              for code in verdict.ORDER + ("CRASHED", "GROUP_MIGRATION") if code != "REPO_FAIL"]
    found += [(f"crashed often", V(red=[F("CRASHED", "red", None, dict(base, starts=3))]))]
    found += [(f"app {code} {at}", V(hints=[F(code, "hint", None, {"at": at, "starts": 1})]))
              for code in verdict.APP for at in (NOW["wall"] - 90000, None) if at or code == "CLOSED"]
    found += [(f"confirming {why} {seconds}", V(confirming={"why": why, "seconds": seconds}))
              for why in ("no_end", "liveness", "file", "no_repo_record") for seconds in (400, 30)]
    found += [(f"offline {seen}", V(hints=[F("OFFLINE", "hint", REPO, {"seconds": 4000, "seen": seen})]))
              for seen in (NOW["wall"] - 60, None)]
    found += [(f"last_failed {result} {before}",
               V(hints=[F("LAST_FAILED", "hint", None, {"result": result, "before": before, "current": True})]))
              for result, before in itertools.product(["crash", "weird", None, "busy"], [True, False])]
    found += [(f"attempt {i}", V(hints=[F("ATTEMPT_FAILED", "hint", REPO, facts)], attempt_failed=[REPO]))
              for i, facts in enumerate(({"class": "auth", "seen": NOW["wall"] - 60},
                                         {"class": None, "seen": None, "status": "weird"}))]
    found += [(f"ok {slept} {running}", V(last={"at": _stamp(100, slept)},
                                          alive_run=None if running is None else {"at": _stamp(running)}))
              for slept, running in itertools.product([0.0, 4000.0], [None, 900, 9000])]
    return found


class VerdictLanguageTests(unittest.TestCase):
    def test_lang_none_and_zh_are_the_same_chinese(self):
        plain, zh = _texts(None), _texts("zh")
        self.assertGreater(len(plain), 3000)
        self.assertEqual(plain, zh)
        self.assertTrue(any(text is KeyError for _, text in plain))   # REPO_FAIL with an unknown class still raises
        self.assertTrue(all(CJK.search(text) for tag, text in plain if isinstance(text, str) and tag[0] == "line"))

    def test_en_and_ja_have_the_same_cases_and_no_chinese_in_english(self):
        plain = _texts(None)
        for lang in ("en", "ja"):
            texts = _texts(lang)
            self.assertEqual([(tag, text if isinstance(text, type) else str) for tag, text in texts],
                             [(tag, text if isinstance(text, type) else str) for tag, text in plain])
            for (tag, text), (_, chinese) in zip(texts, plain):
                if not isinstance(text, str) or text == chinese == tag[0]:
                    continue   # an exception, or an unknown code shown as itself
                with self.subTest(lang=lang, tag=tag):
                    self.assertNotEqual(text, chinese)
                    if lang == "en":
                        self.assertIsNone(CJK.search(text), text)
                    else:
                        self.assertRegex(text, KANA)

    def test_session_texts_never_load_i18n(self):
        script = """import sys
sys.path.insert(0, sys.argv[1])
from swall import verdict
F, V = verdict.Finding, verdict.Verdict
now = {"wall": 1e9, "awake": 1.0, "cont": 1.0}
verdict.first_line(V(red=[F("NO_FILE", "red")]), now)
verdict.reason(F("FAILING", "red", None, {"count": 2, "error": {"text": "扫描提前退出"}}), now, lang=None)
verdict.hint_text(F("AI_FAILED", "hint", None, {"count": 2}), now)
verdict.tray_text(F("RESTARTS", "hint", None, {"count": 2}))
print("before", "swall.i18n" in sys.modules)
verdict.first_line(V(red=[F("NO_FILE", "red")]), now, lang="en")
print("after", "swall.i18n" in sys.modules)
"""
        with TemporaryDirectory() as temp:
            log = Path(temp) / "out.txt"
            code = proc.run_bounded([*proc.PYTHON, "-c", script, str(Path(verdict.__file__).parents[1])], 60, log)
            output = log.read_text(encoding="utf-8", errors="replace")
        self.assertEqual(code, 0, output)
        self.assertEqual(output.split(), ["before", "False", "after", "True"])

    def test_session_chinese_is_the_catalog_chinese(self):
        keys = {key for key in verdict_catalog.MESSAGES if key.startswith("vd_")}
        self.assertEqual(keys, set(verdict_catalog.MESSAGES))
        self.assertEqual(set(verdict._ZH), keys)
        for key in keys:
            self.assertEqual(verdict._ZH[key], verdict_catalog.MESSAGES[key][0], key)
            self.assertEqual(i18n.CATALOGS["zh"][key], verdict._ZH[key], key)

    def test_health_error_text_is_shown_in_each_language(self):
        clock = FakeClock()
        for text, translated in (("扫描提前退出", True), ("安全墙状态记录出错（finish），这次的结果不可信", True),
                                 ("退出码 7", True), ("unexpected EOF", False)):
            sc = scenarios.build("failing-crash", clock)
            sc["health"]["last_end"]["error"] = {"type": None, "text": text, "where": None}
            now = clock()
            v = verdict.evaluate(scenarios.health_value(sc), now, sc["anchor"], alive=alive)
            self.assertEqual(v.codes(), ["FAILING"])
            shown = {lang: verdict.reason(v.red[0], now, lang=lang) for lang in LANGS}
            self.assertEqual(shown["zh"], verdict.reason(v.red[0], now))
            self.assertIn(text, shown["zh"])
            for lang in ("en", "ja"):
                with self.subTest(text=text, lang=lang):
                    self.assertEqual(i18n.diagnostic(text, lang) != text, translated)
                    self.assertIn(i18n.diagnostic(text, lang), shown[lang])
                    if translated:
                        self.assertNotIn(text, shown[lang])
            self.assertIsNone(CJK.search(shown["en"]), shown["en"])
            sc = scenarios.build("failing-crash" + scenarios.JUST, clock)
            sc["health"]["last_end"]["error"] = {"type": None, "text": text, "where": None}
            now = clock()
            v = verdict.evaluate(scenarios.health_value(sc), now, sc["anchor"], alive=alive)
            hint, = [f for f in v.hints if f.code == "LAST_FAILED"]
            self.assertIn(text, verdict.hint_text(hint, now))
            self.assertIn(i18n.diagnostic(text, "ja"), verdict.hint_text(hint, now, lang="ja"))
            self.assertIsNone(CJK.search(verdict.hint_text(hint, now, lang="en")))

    def test_a_whole_scan_failure_is_shown_line_by_line(self):
        # health._result joins the errors of one scan with newlines; scan.py writes "group key：error".
        lines = ["acme/one：Git 操作失败（fetch）：fatal: early EOF", "acme/two：Git 操作超时（fetch，60 秒）",
                 "设备同步失败，请检查设备状态"]
        run = SimpleNamespace(failure=None, busy=False, scan_errors=lines,
                              repos={"acme/one": {"state": "error"}, "acme/two": {"state": "error"}})
        result, error = health._result(run, 1, None)
        self.assertEqual((result, error["text"]), ("failed", "\n".join(lines)))
        hooks = {"type": None, "text": "安全墙状态记录出错（finish、slots），这次的结果不可信", "where": None}
        bodies = [line.split("：", 1)[1] for line in lines[:2]] + lines[2:]
        colon = {"en": ": ", "ja": "："}
        expected = {lang: ["acme/one" + colon[lang] + i18n.diagnostic(bodies[0], lang),
                           "acme/two" + colon[lang] + i18n.diagnostic(bodies[1], lang), i18n.diagnostic(bodies[2], lang)]
                    for lang in ("en", "ja")}
        clock = FakeClock()
        cases = (("failing-crash", verdict.reason), ("failing-crash" + scenarios.JUST, verdict.hint_text))
        for stored, parts in ((error, expected), (hooks, {"en": ["(finish, slots)"], "ja": ["（finish、slots）"]})):
            for name, text in cases:
                sc = scenarios.build(name, clock)
                sc["health"]["last_end"]["error"] = stored
                now = clock()
                v = verdict.evaluate(scenarios.health_value(sc), now, sc["anchor"], alive=alive)
                f, = v.red if text is verdict.reason else [f for f in v.hints if f.code == "LAST_FAILED"]
                self.assertEqual(f.code, "FAILING" if text is verdict.reason else "LAST_FAILED")
                shown = {lang: text(f, now, lang=lang) for lang in LANGS}
                with self.subTest(stored=stored["text"], name=name):
                    self.assertEqual(shown["zh"], text(f, now))
                    self.assertIn(" ".join(stored["text"].split()), shown["zh"])
                    self.assertIsNone(CJK.search(shown["en"]), shown["en"])
                    self.assertIn(" ".join(parts["en"]), shown["en"])
                    self.assertIn(" ".join(parts["ja"]), shown["ja"])
                    self.assertNotIn("Git 操作", shown["ja"])
        # A prefix with spaces is not a group key, and an error the catalogs do not know stays as recorded.
        for line in ("清理 a.md：扫描提前退出", "旧 群：扫描提前退出", "星图：没有登记的错误", "：扫描提前退出"):
            self.assertEqual(verdict._orig(line, "en"), line)
        self.assertEqual(verdict._orig("星图：扫描提前退出", "en"), "星图: The scan exited early")
        # A GitHub key before an unknown error: only the separator is in the reader's language.
        self.assertEqual(verdict._orig("acme/one：没有登记的错误", "en"), "acme/one: 没有登记的错误")
        # The other lines scan.py writes whole (a handoff file not removed, a group and its log both failing)
        # read in each language, the log error too.
        lock = "等了 30 秒仍拿不到锁：scan.lock"
        whole = (f"清理交接单 a.md 失败：{lock}",
                 f"acme/one：群组查询失败：Git 操作超时（fetch，60 秒）；日志写入失败：{lock}")
        for line in whole:
            for lang in ("en", "ja"):
                shown = verdict._orig(line, lang)
                with self.subTest(line=line, lang=lang):
                    self.assertIn(i18n.diagnostic(lock, lang).rstrip(".。"), shown)
                    self.assertNotIn("拿不到锁", shown)
                    self.assertNotRegex(shown, "[.。]{2}|[.。][)）]")   # no doubled stops around a detail
                    if lang == "en":
                        self.assertIsNone(CJK.search(shown), shown)
        self.assertEqual(verdict._orig(whole[1], "en"),
                         "acme/one: checking the group failed (" + i18n.diagnostic("Git 操作超时（fetch，60 秒）", "en")[:-1]
                         + "), and writing the log failed too (" + i18n.diagnostic(lock, "en")[:-1] + ")")

    def test_an_unreadable_clock_reads_in_each_language(self):
        def broken(seconds=None):
            raise OverflowError("timestamp out of range for platform time_t")

        ok = verdict.Verdict(last={"at": _stamp(100)})
        interrupted = verdict.Finding("LAST_INTERRUPTED", "hint", None, {"since": NOW["wall"] - 60, "where": "x"})
        for show in (lambda lang: verdict.first_line(ok, NOW, localtime=broken, lang=lang),
                     lambda lang: verdict.hint_text(interrupted, NOW, localtime=broken, lang=lang)):
            shown = {lang: show(lang) for lang in (None, *LANGS)}
            self.assertIn("时间不明", shown[None])
            self.assertEqual(shown["zh"], shown[None])
            self.assertIn("time unknown", shown["en"])
            self.assertIsNone(CJK.search(shown["en"]), shown["en"])
            self.assertIn("時刻不明", shown["ja"])

    def test_i18n_is_loaded_by_name_in_one_function_only(self):
        # test_verdict's SourceTests reads import statements only; importlib is the standard library, so this
        # checks that the one dynamic import is i18n, inside _i18n(), which the session texts never call.
        def loads(source):
            found = []

            def visit(node, where):
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, ast.Call):
                        func = child.func
                        if (func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)) in (
                                "import_module", "__import__"):
                            found.append((where, ast.unparse(child)))
                    elif isinstance(child, ast.ImportFrom) and (child.module or "").startswith("importlib"):
                        found.append((where, ast.unparse(child)))
                    visit(child, child.name if isinstance(child, (ast.FunctionDef, ast.ClassDef)) else where)

            visit(ast.parse(source), "")
            return found

        source = Path(verdict.__file__).read_text(encoding="utf-8")
        self.assertEqual(loads(source), [("_i18n", "importlib.import_module(__package__ + '.i18n')")])
        sample = ("import importlib\ndef _i18n():\n    return importlib.import_module(__package__ + '.i18n')\n"
                  "def other():\n    return importlib.import_module('swall.scan')\n"
                  "from importlib import import_module\nx = __import__('swall.state')\n")
        self.assertEqual([where for where, _ in loads(sample)], ["_i18n", "other", "", ""])   # positive control


class TrayLanguageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "data"
        self.clock = FakeClock()
        clock = patch("swall.health.now", self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        self.body = healthy(self.clock())
        self.body["attention"].update(letters=1, warnings=2, run="older")
        write_json(self.data / "health.json", self.body)
        write_json(self.data / "setup.json", {"completed_at": "2026-12-01T01:00:00+00:00"})
        app.running(self, self.data)
        self.store = Store(self.data)
        self.repo = dict(key="example/sky", label="星图", me="bob", scope="repo")

    def system(self, lang):
        return patch("swall.i18n._os_language", return_value=lang)

    def balloon(self, tray, kind, text, **fields):
        with self.store.edit() as state:
            notices.add(self.store, state, self.repo, kind, text, **fields)
        return tray.group_notice()

    def test_menu_tooltip_and_balloon_in_each_language(self):
        expected = {"zh": ("Dot Bridge 通知", "Nova 已加入群 星图", "Nova 已接受邀请", "待审 3 封。"),
                    "en": ("Dot Bridge notification", "Nova joined 星图", "Nova accepted the invitation",
                           " 3 to review."),
                    "ja": ("Dot Bridge の通知", "Nova が 星图 に参加しました", "Nova が招待を承諾しました",
                           "レビュー待ち 3 件。")}
        # What waits, as the tooltip counts it (state.review_count): a letter in the queue, two warnings of the group.
        write_json(self.data / "state.json", {"tray_repos": [self.repo["key"]], "repos": {self.repo["key"]: {
            "pending_warnings": ["a.ini", "b.ini"], "last_sha": "c" * 40}}})
        write_json(self.data / "queue/one.json", dict(repo=self.repo["key"], filename="one.md", fingerprint="f" * 64))
        with self.system("en"):
            tray = core.Tray(self.data, None)
            for lang, (title, joined, accepted, pending) in expected.items():
                with self.subTest(lang=lang):
                    write_json(self.data / "settings.json", {"language": lang})
                    menu = tray.menu()
                    self.assertEqual(menu, [(key, i18n.t("tray_" + key, lang))
                                            for key in (("scan", "update", "quit") if sys.platform == "darwin"
                                                        else ("open", "scan", "update", "quit"))])
                    tray.refresh()
                    now = self.clock()
                    line = verdict.first_line(verdict.one_shot(self.data, now), now, lang=lang)
                    self.assertEqual(tray.tooltip, line + pending)
                    with self.store.edit() as state:
                        state.get("joined_members", {}).clear()
                        notices.joined(self.store, state, self.repo, "Nova")
                    self.assertEqual(tray.group_notice(), (title, joined))
                    self.assertEqual(self.balloon(tray, "invite_accepted", "Nova 已接受邀请"), (title, accepted))
                    shown = [tray.tooltip, title, joined, accepted] + [label for _, label in menu]
                    if lang == "zh":
                        self.assertEqual(tray.tooltip, verdict.first_line(verdict.one_shot(self.data, now), now)
                                         + "待审 3 封。")
                    elif lang == "en":
                        self.assertEqual(["".join(CJK.findall(text)) for text in shown],
                                         ["", "", "星图", ""] + [""] * len(menu))   # only the group's own name
                    else:
                        self.assertTrue(all(KANA.search(text) for text in shown), shown)
        self.assertEqual([row["text"] for row in self.store.read()["notices"]],
                         ["Nova 已加入群 星图", "Nova 已接受邀请"] * 3)

    def test_without_a_saved_language_the_tray_follows_the_system(self):
        with self.system("zh"):
            tray = core.Tray(self.data, None)
        for system, saved, lang in (("en", None, "en"), ("ja", None, "ja"), ("", None, "en"),
                                    ("zh", None, "zh"), ("ja", "zh", "zh"), ("ja", "fr", "zh"), ("zh", "en", "en")):
            with self.subTest(system=system, saved=saved), self.system(system):
                write_json(self.data / "settings.json", {} if saved is None else {"language": saved})
                self.assertEqual(tray._lang(), lang)
                self.assertEqual(tray.menu()[-1][1], i18n.t("tray_quit", lang))
                with patch.object(verdict, "first_line", wraps=verdict.first_line) as first:
                    tray.refresh()
                self.assertEqual(first.call_args.kwargs["lang"], lang)
                self.assertEqual(self.balloon(tray, "invite_accepted", "Nova 已接受邀请")[0],
                                 i18n.t("notice_tray_title", lang))
        (self.data / "settings.json").unlink()
        with self.system("ja"):
            self.assertEqual(tray._lang(), "ja")
            (self.data / "settings.json").write_text("{", encoding="utf-8")   # unreadable: Chinese, as in the window
            self.assertEqual(tray._lang(), "zh")

    def test_tooltip_stays_within_the_windows_limit_and_keeps_the_count(self):
        clipped = 0
        for lang, (tag, v), pending in itertools.product(LANGS, _verdicts(), (0, 1, 3, 12345)):
            line = verdict.first_line(v, NOW, localtime=time_utc, lang=lang)
            tip = core.tooltip(line, pending, lang)
            with self.subTest(lang=lang, tag=tag, pending=pending):
                self.assertLessEqual(len(tip.encode("utf-16-le")) // 2, 127)
                if pending:
                    self.assertIn(str(pending), tip)
                whole = i18n.t("notice_tray_tooltip", lang, line=line, n=pending) if pending else line
                if len(whole.encode("utf-16-le")) // 2 <= 127:
                    self.assertEqual(tip, whole)
                else:
                    clipped += 1
                    self.assertTrue(tip.endswith("…"))
                    if pending:
                        self.assertTrue(tip.startswith(i18n.t("notice_tray_tooltip_count_first", lang, line="",
                                                              n=pending)))
        self.assertGreater(clipped, 0)   # some red lines are longer than the limit: the clipping path ran
        self.assertEqual(core.TOOLTIP_LIMIT, 127)   # NOTIFYICONDATAW.szTip: 128 UTF-16 units with the NUL
        self.assertEqual(core.tooltip("a" * 200, 0, "en"), "a" * 126 + "…")
        self.assertEqual(core.tooltip("\U0001f600" * 100, 0, "en"), "\U0001f600" * 63 + "…")
        self.assertEqual(core.tooltip("安全墙：正常。", 2, "zh"), "安全墙：正常。待审 2 封。")

    def test_the_tooltip_is_whole_sentences_in_each_language(self):
        # The status line ends its sentence and the count is one of its own: no "。；" where they meet, and no
        # "已经 不到 1 分钟" (a duration under a minute has sentences of its own).
        joined = re.compile(r"[。；，、：.;,:] *[。；，、：;,:]|[。.] *[.]|\S  +|已经 不到|for less than|1 分未満")
        # The made-up facts give these red lines 30 seconds; they are found only after minutes.
        self.assertGreaterEqual(min(health.T_STALE, health.T_HANG, health.T_OK), 60)
        cases = [(tag, v) for tag, v in _verdicts() if tag not in ("red STOPPED", "red HUNG", "red NO_SUCCESS")]
        for lang, (tag, v), pending in itertools.product(LANGS, cases, (0, 3)):
            line = verdict.first_line(v, NOW, localtime=time_utc, lang=lang)
            with self.subTest(lang=lang, tag=tag, pending=pending):
                self.assertRegex(line, r"[。.]$")
                tip = core.tooltip(line, pending, lang, None)
                self.assertIsNone(joined.search(tip), tip)
                if pending:
                    self.assertTrue(tip.startswith(line))
        for key in [k for k in verdict_catalog.MESSAGES if k.startswith("vd_line_")]:
            for lang, text in zip(LANGS, verdict_catalog.MESSAGES[key]):
                for form in text.values() if isinstance(text, dict) else [text]:
                    with self.subTest(lang=lang, key=key):
                        self.assertRegex(form, r"[。.]$")   # every status line ends its sentence
        for lang, (short, long) in {"zh": ("还没有扫描记录", "已经 6 分钟没有扫描记录"),
                                    "en": ("no scan records yet", "no scan records for 6 minutes"),
                                    "ja": ("スキャンの記録がまだありません", "スキャンの記録が 6 分間ありません")}.items():
            for seconds, words in ((30, short), (None, short), (400, long)):
                with self.subTest(lang=lang, seconds=seconds):
                    v = verdict.Verdict(confirming={"why": "file", "seconds": seconds})
                    self.assertIn(words, verdict.first_line(v, NOW, lang=lang))
        # Why it may still be checking: right after opening Dot Bridge, in each language and on both systems (and in
        # Japanese 直後 is not one more item of the list).
        for lang, why, seconds, system in itertools.product(LANGS, ("no_end", "file"), (30, 400), ("win32", "darwin")):
            with self.subTest(lang=lang, why=why, seconds=seconds, system=system), patch("sys.platform", system):
                line = verdict.first_line(verdict.Verdict(confirming={"why": why, "seconds": seconds}), NOW, lang=lang)
                self.assertIn("Dot Bridge", line)
                self.assertNotIn("直後、", line)


class CountedNoticeTests(unittest.TestCase):
    def test_render_picks_the_plural_form_and_keeps_bad_counts_as_stored(self):
        row = dict(id="1", key="example/sky", label="sky", kind="update", title="更新", text="x", at=1, read=False,
                   title_key="notice_title_update", text_key="vd_ai_waiting_count", params={"n": 1})
        for n in (1, 2):
            counted = dict(row, params={"n": n})
            self.assertEqual(notices.render(counted, "en")["text"], i18n.tn("vd_ai_waiting_count", n, "en"))
            self.assertEqual(notices.render(counted, "zh")["text"], verdict._ZH["vd_ai_waiting_count"].format(n=n))
        self.assertNotEqual(i18n.tn("vd_ai_waiting_count", 1, "en"), i18n.tn("vd_ai_waiting_count", 2, "en"))
        for bad in (dict(row, params={}), dict(row, params={"n": "x", 1: 2})):
            for lang in ("zh", "en", "ja"):
                self.assertIs(notices.render(bad, lang), bad)


if __name__ == "__main__":
    unittest.main()
