"""The first half of mock.js (up to mockHttps) and its catalog, mock, in every interface language.

callApi, parseHotkey and formatCommitters run in the app itself, so their words come from the mock catalog in the
page's language. The preview's sample data keeps the texts the backend would write in the reader's language
(notice titles and texts, a scan error, a change's file count, a diff note, the simulated letter failures) as
catalog keys that are looked up at every fetch, so the first refresh after a switch has the new language. Names,
letters, announcements and AI summaries stay as written (user content), and wire values stay Chinese.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import test_i18n_static as static
from tests.i18n_node import page_dumps

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "swall" / "web" / "v2"
RANGE = "mock.js:1..function mockHttps(rest) {"
# Wire values in the range that i18n.js's WIRE table does not list yet (a group's readonly_reason): they stay
# Chinese, marked "// i18n: wire", and pass the range check once the table has them.
PENDING_WIRE = {"没有推送权限"}
HAN_KANA = re.compile(r"[぀-ヿ㐀-䶿一-鿿]+")
WARNING_SHA = "fa8d87425cdc28eb66bc701d62257e15cc2a335d"
TRAIL_M3 = '["moonfen/trail-map","m3","f0c41a28135782ce88504c202b291533078ff3b77e7d3d47e13ce9cf376e432d"]'

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run, visibleTexts} = require("../../../tests/fake_dom.js");
"""

# What the helpers say, language by language. zh is the text the app showed before the catalogs.
RUNTIME = {
    "zh": {
        "unavailable": "后端接口不可用", "failed": "请求失败",
        "hotkeys": ["快捷键至少需要一个修饰键（Alt / Ctrl / Shift）和一个字母或数字",
                    "快捷键仅支持 Alt / Ctrl / Shift + 单个字母或数字",
                    "快捷键格式无效（示例：Alt+Z、Ctrl+Shift+S）"],
        "me": "我", "me_git": "我（Git：Mo）", "no_name": "（未署名）",
        "two": "reedfox（Git：Reed Fox）、tidemint", "three": "tidemint 等 3 人",
        "one_text": "提交人：reedfox（Git：Reed Fox）", "two_text": "提交人：reedfox（Git：Reed Fox）、tidemint",
        "title": ["提交人取自 Git 记录，名字和邮箱谁都能随便填，没有验证：",
                  "· Reed Fox <r.local>（GitHub 按提交里的邮箱对到账号 reedfox，即成员 reedfox；邮箱同样可以冒填）",
                  "· tidemint <t.local>"],
    },
    "en": {
        "unavailable": "Native interface unavailable", "failed": "Request failed",
        "hotkeys": ["A shortcut needs at least one modifier key (Alt / Ctrl / Shift) and one letter or digit",
                    "A shortcut can only combine Alt / Ctrl / Shift with a single letter or digit",
                    "Invalid shortcut (for example Alt+Z or Ctrl+Shift+S)"],
        "me": "Me", "me_git": "Me (Git: Mo)", "no_name": "(no name)",
        "two": "reedfox (Git: Reed Fox), tidemint", "three": "3 (tidemint and others)",
        "one_text": "Committer: reedfox (Git: Reed Fox)", "two_text": "Committers: reedfox (Git: Reed Fox), tidemint",
        "title": ["Committers come from Git records, where anyone can enter any name and email. They are not verified:",
                  "· Reed Fox <r.local> (GitHub matched the commit email to account reedfox, that is member reedfox; "
                  "an email can be faked too)",
                  "· tidemint <t.local>"],
    },
    "ja": {
        "unavailable": "接続先の機能を利用できません", "failed": "リクエストに失敗しました",
        "hotkeys": ["ショートカットには修飾キー（Alt / Ctrl / Shift）を 1 つ以上と、英字か数字を 1 つ含めてください",
                    "ショートカットに使えるのは、Alt / Ctrl / Shift と英字か数字 1 文字の組み合わせだけです",
                    "ショートカットの形式が正しくありません（例：Alt+Z、Ctrl+Shift+S）"],
        "me": "自分", "me_git": "自分（Git：Mo）", "no_name": "（名前なし）",
        "two": "reedfox（Git：Reed Fox）、tidemint", "three": "3 人（tidemint など）",
        "one_text": "コミット作成者：reedfox（Git：Reed Fox）", "two_text": "コミット作成者：reedfox（Git：Reed Fox）、tidemint",
        "title": ["コミット作成者は Git の記録から取っています。名前とメールアドレスは誰でも自由に入力でき、検証されていません：",
                  "· Reed Fox <r.local>（GitHub がコミットのメールアドレスからアカウント reedfox、つまりメンバー reedfox "
                  "に対応付けました。メールアドレスも偽装できます）",
                  "· tidemint <t.local>"],
    },
}


# formatCommitters' tooltip for my own commit: I am named in the page's language, and the account (login) and the
# member stay apart (they differ in this fixture).
TITLE_ME = {
    "zh": "· Me <m.local>（GitHub 按提交里的邮箱对到账号 me-gh，即成员 我；邮箱同样可以冒填）",
    "en": "· Me <m.local> (GitHub matched the commit email to account me-gh, that is member Me; an email can be "
          "faked too)",
    "ja": "· Me <m.local>（GitHub がコミットのメールアドレスからアカウント me-gh、つまりメンバー 自分 に対応付けました。"
          "メールアドレスも偽装できます）",
}
for _lang, _want in RUNTIME.items():
    _want["title_me"] = [_want["title"][0], TITLE_ME[_lang], _want["title"][2]]
# The catalog keys parseHotkey returns with its messages (error_key), for "Z", "Alt+Z+Q" and a 40-character spec.
HOTKEY_KEYS = ["mock.hotkey_need_modifier", "mock.hotkey_unsupported", "mock.hotkey_invalid"]


def mock_catalog():
    return static.load_catalog_text("mock", (WEB / "i18n" / "mock.js").read_text("utf-8"))


def mock_only_runs():
    """Runs of Han and kana (3 or more) in the zh values of the mock catalog that no other page script or page
    writes: if one shows up on an en or ja page, it came from this catalog and was left in Chinese."""
    others = "".join((WEB / name).read_text("utf-8") for name in
                     ("drawer.js", "chat.js", "devices.js", "setup.js", "drawer.html", "chat.html", "setup.html"))
    others += "".join(p.read_text("utf-8") for p in (WEB / "i18n").glob("*.js") if p.stem != "mock")
    mock = (WEB / "mock.js").read_text("utf-8")
    others += mock[mock.index("  function mockHttps(rest) {"):]          # its second half has the preview catalog
    data = mock_catalog()
    runs = set()
    for key, value in data["zh"].items():
        if data["ja"][key] == value:
            continue
        for form in (value.values() if isinstance(value, dict) else [value]):
            runs.update(run for run in HAN_KANA.findall(static.PLACEHOLDER.sub(" ", form)) if len(run) >= 3)
    return sorted(run for run in runs if run not in others)


class PreviewDataCatalogTests(unittest.TestCase):
    def test_the_range_has_no_chinese_outside_the_catalog(self):
        violations, errors, _catalogs = static.run()
        self.assertEqual(errors, [])
        name, first, last = static.parse_range(RANGE)
        hits = [v for v in violations[name] if first <= v[0] <= last]
        self.assertEqual([text for _line, _kind, text in hits if text not in PENDING_WIRE], [])
        lines = (WEB / name).read_text("utf-8").split("\n")
        for line, _kind, text in hits:
            self.assertRegex(lines[line - 1], r"//\s*i18n: wire\s*$", text)

    def test_every_key_of_the_mock_catalog_is_used(self):
        src = (WEB / "mock.js").read_text("utf-8")
        used = {key.split(".", 1)[1] for key in static.used_keys_js(src, {"mock"}) if key.startswith("mock.")}
        self.assertEqual(sorted(set(mock_catalog()["zh"]) - used), [])

    def test_the_leftover_check_has_text_to_look_for(self):
        runs = mock_only_runs()
        self.assertIn("已接受仓库邀请", runs)        # a sample notice
        self.assertIn("邮箱同样可以冒填", runs)       # formatCommitters' tooltip
        self.assertGreater(len(runs), 30)


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class PreviewDataPageTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_app_helpers_speak_the_language_of_the_handshake(self):
        # The app itself: the handshake sets the language; a backend method that is missing, throws or rejects, a
        # hotkey that does not parse and the committers of a change read in that language.
        self.node(r"""
const WANT = """ + json.dumps(RUNTIME, ensure_ascii=False) + r""";
const HOTKEY_KEYS = """ + json.dumps(HOTKEY_KEYS) + r""";
const reed = {name: "Reed Fox", git: "Reed Fox <r.local>", login: "reedfox", member: "reedfox"};
const mint = {name: "tidemint", git: "tidemint <t.local>", login: null, member: null};
const mine = {name: "Me", git: "Me <m.local>", login: "me-gh", member: "me"};
run(async () => {
  for (const lang of ["en", "ja", "zh"]) {
    const want = WANT[lang];
    const page = openPage("drawer.html", {api: {client_handshake: () => ({ok: true, language: lang}),
                                                drawer_data: () => { throw null; },
                                                client_groups: () => Promise.reject(null)}});
    await page.ready;
    const D = window.DotBridgeData;
    assert.equal(DotBridgeI18n.lang(), lang);
    assert.deepEqual(await D.notices(), {ok: false, error: want.unavailable});      // no such method
    assert.deepEqual(await D.drawer(), {ok: false, error: want.failed});            // threw without a message
    assert.deepEqual(await D.clientGroups(), {ok: false, error: want.failed});      // rejected without one
    assert.deepEqual(["Z", "Alt+Z+Q", "x".repeat(40)].map(s => D.parseHotkey(s).error), want.hotkeys);
    const keys = ["Z", "Alt+Z+Q", "x".repeat(40)].map(s => D.parseHotkey(s).error_key);
    assert.deepEqual(keys, HOTKEY_KEYS);
    assert.deepEqual(keys.map(k => DotBridgeI18n.T(k)), want.hotkeys);                // the key says it again
    assert.equal(D.parseHotkey("Alt+Z").ok, true);
    const fmt = D.formatCommitters;
    assert.equal(fmt([mine], "me").names, want.me);
    assert.equal(fmt([Object.assign({}, mine, {name: "Mo"})], "me").names, want.me_git);
    assert.equal(fmt([{git: "<x.local>"}], "me").names, want.no_name);
    assert.equal(fmt([reed, mint], "me").names, want.two);
    assert.equal(fmt([mint, reed, mine], "me").names, want.three);
    assert.equal(fmt([reed], "me").text, want.one_text);
    assert.equal(fmt([reed, mint], "me").text, want.two_text);
    assert.deepEqual(fmt([reed, mint], "me").title.split("\n"), want.title);
    assert.deepEqual(fmt([mine, mint], "me").title.split("\n"), want.title_me);
    await page.settle();
  }
});
""")

    def test_sample_texts_follow_the_language_at_every_fetch(self):
        # The preview switched from zh: the next fetch has the backend's texts in the new language; user content
        # and wire values do not move; text that preview code assigned later is kept.
        self.node(r"""
const SHA = "%(sha)s";
const M3 = %(m3)s;
const byId = list => Object.fromEntries(list.map(n => [n.id, n]));
const fetchAll = async () => {
  const D = window.DotBridgeData;
  const notices = byId((await D.notices()).notices);
  const history = byId((await D.noticeHistory(0, 60)).notices);
  const groups = Object.fromEntries((await D.clientGroups()).map(g => [g.group, g]));
  const warnings = (await D.drawer()).pending.filter(p => p.kind === "warning").map(p => p.title);
  const note = (await D.getChange("moonfen/field-notes", SHA, "scripts/plot-levels.sh")).diff_note;
  return {notices, history, groups, warnings, note, read: (await D.markRead(M3)).error,
          handoff: (await D.handoffPreview([{group: JSON.parse(M3)[0], filename: JSON.parse(M3)[1], blob: null}]))
            .blocked[0].error};
};
run(async () => {
  const page = openPage("drawer.html", {search: "?preview=1&lang=zh&update=available", hash: ""});
  await page.ready;
  const zh = await fetchAll();
  assert.equal(zh.notices["notice-2"].title, "邀请已接受");
  assert.equal(zh.notices["notice-2"].text, "driftbud 已接受仓库邀请，已自动 @ 对方并附上安装指引。");
  assert.equal(zh.notices["notice-update"].text, "可以更新到 0.11.0");
  assert.equal(zh.history["notice-hist-1"].text, "pinesail 已加入群聊。（记录 #1）");
  assert.equal(zh.groups["demo/reed-songs"].error, "最近一次拉取超时（GitHub 连接中断），其他群组不受影响");
  assert.deepEqual(zh.warnings, ["仓库改动：2 个文件", "仓库改动：1 个文件"]);
  assert.equal(zh.read, "原信已更新，请重新扫描");

  DotBridgeI18n.setLang("en");
  const en = await fetchAll();
  assert.equal(en.notices["notice-bridge-minor"].title, "Update");
  assert.equal(en.notices["notice-bridge-minor"].text, "Updated the protocol of 月沼观测站 to 1.1 automatically");
  assert.equal(en.notices["notice-2"].title, "Invitation accepted");
  assert.equal(en.notices["notice-5"].text, 'glowfern left “月沼观测站”.');
  assert.equal(en.notices["notice-update"].text, "Update to 0.11.0 available");
  assert.equal(en.history["notice-hist-1"].title, "New member joined");
  assert.equal(en.history["notice-hist-1"].text, "pinesail joined the group chat. (record #1)");
  assert.equal(en.history["notice-hist-6"].text, "The Moon Marsh guide has updated its birdsong index. (record #6)");
  assert.equal(en.groups["moonfen/sketchbook"].readonly_reason, "Join request sent. Waiting for an admin to grant write access.");
  assert.equal(en.groups["demo/reed-songs"].error,
               "The last pull timed out (the GitHub connection dropped). Other groups are not affected.");
  assert.deepEqual(en.warnings, ["Repo changes (2)", "Repo change (1)"]);
  assert.equal(en.note, "New script file. Check that its content and permissions are as expected.");
  assert.equal(en.read, "The original letter has changed. Scan again.");
  assert.equal(en.handoff, "Analysis is not finished yet.");
  // user content and wire values as written
  for (const id of ["notice-1", "notice-warn-1"]) {
    for (const field of ["title", "text", "risk", "summary"]) assert.equal(en.notices[id][field], zh.notices[id][field]);
  }
  assert.equal(en.groups["demo/reed-songs"].readonly_reason, "没有推送权限");
  assert.equal(en.groups["demo/reed-songs"].label, "芦苇声库");

  DotBridgeI18n.setLang("ja");
  const ja = await fetchAll();
  assert.equal(ja.notices["notice-2"].title, "招待が承諾されました");
  assert.equal(ja.history["notice-hist-3"].text, "「水鸟绘本组」のプッシュ権限を取得しました。（記録 #3）");
  assert.deepEqual(ja.warnings, ["リポジトリの変更（2）", "リポジトリの変更（1）"]);
  assert.equal(ja.read, "元の手紙が変更されました。再スキャンしてください。");
  assert.equal(ja.handoff, "分析がまだ完了していません。");

  DotBridgeI18n.setLang("zh");
  assert.deepEqual(await fetchAll(), zh);                 // and back, word for word
  await page.settle();

  // Preview code that writes its own title (61 files) keeps it in every language.
  const many = openPage("drawer.html", {search: "?preview=1&lang=en&warn_files=many", hash: ""});
  await many.ready;
  const first = (await window.DotBridgeData.drawer()).pending.find(p => p.kind === "warning");
  assert.notEqual(first.title, "Repo changes (2)");
  assert.ok(first.title.includes(String(first.files.length)) && first.files.length > 2, first.title);
  await many.settle();
});
""" % {"sha": WARNING_SHA, "m3": json.dumps(TRAIL_M3)})

    def test_a_shortcut_typed_in_the_card_stays_while_the_language_changes(self):
        self.node(r"""
run(async () => {
  const page = openPage("drawer.html", {search: "?preview=1&lang=zh&open=hotkey", hash: ""});
  await page.ready;
  const input = document.getElementById("hotkey-input");
  const save = document.getElementById("save-hotkey-btn");
  const feedback = document.getElementById("hotkey-feedback");
  input.value = "Alt+Z+Q";
  page.fire(save, "click");
  await page.settle();
  assert.equal(feedback.textContent, "快捷键仅支持 Alt / Ctrl / Shift + 单个字母或数字");
  // The input stays. The message already on the card stays as written until it is shown again: parseHotkey
  // gives its key (error_key) for the card to keep and redraw, which is the sidebar's part. Saving again
  // shows it in the new language.
  DotBridgeI18n.setLang("en");
  assert.equal(input.value, "Alt+Z+Q");
  await page.settle();                                  // the refresh after the switch
  assert.equal(input.value, "Alt+Z+Q");
  page.fire(save, "click");
  await page.settle();
  assert.equal(feedback.textContent, "A shortcut can only combine Alt / Ctrl / Shift with a single letter or digit");
});
""")

    def test_preview_pages_with_sample_data_switch_in_place_and_leave_no_chinese(self):
        # Sidebar (groups, changes with their committers), notices (with an update) and the chat card on a change:
        # none of the mock catalog's Chinese is left on the en and ja pages, and a switched sidebar reads like the
        # sidebar opened in the language (its switch fetches the data again). The open notice sheet repaints the notices it
        # already has, and the chat card only takes the language on a preview switch, until its next refresh:
        # both are checked opened in the language only.
        runs = mock_only_runs()
        committers = {"en": "Committers: reedfox (Git: Reed Fox), tidemint",
                      "ja": "コミット作成者：reedfox（Git：Reed Fox）、tidemint"}
        brief = {"en": "Committers: reedfox +1", "ja": "コミット：reedfox ほか 1 人"}   # the sidebar is narrow
        cases = [("drawer.html", "", True, brief),
                 ("drawer.html", "update=available&open=notices", False,
                  {"en": "Invitation accepted", "ja": "招待が承諾されました"}),
                 ("chat.html", "focus=warning:" + WARNING_SHA, False, committers)]

        def shown(dump):
            return dump["texts"] + [a for row in dump["attrs"] for a in row if a]

        for page, query, switches, expect in cases:
            order = [("zh", "direct"), ("en", "direct"), ("ja", "direct")]
            if switches:
                order += [("en", "switch"), ("ja", "switch")]
            dumps = page_dumps(page, query, order)
            with self.subTest(page=page, query=query):
                # the page does show the catalog's text in zh, so the check below can see it
                self.assertTrue([run for run in runs if any(run in s for s in shown(dumps["zh", "direct"]))])
            for lang in ("en", "ja"):
                with self.subTest(page=page, query=query, lang=lang):
                    direct = dumps[lang, "direct"]
                    self.assertEqual(direct["lang"], lang)
                    self.assertIn(expect[lang], shown(direct))
                    self.assertEqual([run for run in runs if any(run in s for s in shown(direct))], [])
                    if switches:
                        self.assertEqual(dumps[lang, "switch"], direct)


if __name__ == "__main__":
    unittest.main()
