"""The front end's language core (swall/web/v2/i18n.js) and how the pages follow a language switch.

Node runs the real pages in tests/fake_dom.js: their markup, every script they load, and a fake backend or
the preview data in mock.js. A switch must redraw what is on screen without reloading, and switching back must
give exactly the same text as before.
"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.i18n_node import assert_switch_matches_direct

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"

HEAD = r"""
const assert = require("node:assert/strict");
const {install, openPage, run, visibleTexts} = require("../../../tests/fake_dom.js");
const visible = () => visibleTexts();
const titles = (...ids) => ids.map(id => document.getElementById(id).title);
"""

# Preview states (mock.js query parameters) whose switched page must read like the page opened in the language.
# The panels' own states are in their test files, also with assert_switch_matches_direct (tests/i18n_node).
SWITCH_CASES = [("drawer.html", ""), ("drawer.html", "devices=active"), ("chat.html", ""),
                ("chat.html", "devices=active&device=1"), ("setup.html", ""), ("setup.html", "step=ai")]


class FontTests(unittest.TestCase):
    def test_japanese_pages_put_japanese_fonts_first(self):
        # Kanji in Microsoft YaHei or PingFang SC take their Chinese forms: a Japanese page lists Japanese fonts
        # first, and the Chinese fonts only at the end, as the fallback for simplified characters in user content.
        # Every page loads dotbridge.css first, and setup.css takes the same variable.
        css = (WEB / "dotbridge.css").read_text("utf-8")
        stack = re.search(r"\n:root:lang\(ja\) \{\s*--font-sans: ([^;]+);", css).group(1)
        fonts = [font.strip().strip('"') for font in stack.split(",")]
        self.assertEqual(fonts[:3], ["Yu Gothic UI", "Meiryo UI", "Hiragino Sans"])
        self.assertEqual(fonts[-3:], ["Microsoft YaHei", "PingFang SC", "sans-serif"])
        self.assertEqual([f for f in fonts if "YaHei" in f or "PingFang" in f], ["Microsoft YaHei", "PingFang SC"])
        self.assertRegex((WEB / "setup.css").read_text("utf-8"), r"html\.setup-page body \{[^}]*font-family: var\(--font-sans\);")
        for page in ("drawer.html", "chat.html", "setup.html"):
            links = re.findall(r'<link rel="stylesheet" href="([^"]+)">', (WEB / page).read_text("utf-8"))
            self.assertEqual(links[0], "dotbridge.css", page)


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class I18nFrontTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_switched_page_reads_like_the_page_opened_in_that_language(self):
        assert_switch_matches_direct(self, SWITCH_CASES)

    def test_the_harness_fails_a_body_that_fails_or_never_finishes(self):
        for body, message in (("run(() => new Promise(() => {}));", "did not finish"),
                              ('run(async () => { assert.equal(1, 2); });', "AssertionError")):
            with self.subTest(message):
                result = subprocess.run(["node", "-e", HEAD + body], cwd=WEB, capture_output=True, encoding="utf-8",
                                        errors="replace", timeout=60)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)

    def test_lookup_fallback_placeholders_and_plurals(self):
        self.node(r"""
const dom = install();
require("./i18n.js");
require("./i18n/common.js");
const I = DotBridgeI18n;
window.DotBridgeData = {language: "zh"};
I.add("t", {zh: {hello: "你好，{name}", only_zh: "只有中文", files: {other: "{n} 个文件"}, pair: "{a} 和 {b}"},
            en: {hello: "Hello, {name}", files: {one: "{n} file", other: "{n} files"}, pair: "{a} and {b}"},
            ja: {hello: "こんにちは、{name}", files: {other: "{n} 件のファイル"}, pair: "{a} と {b}"}});
assert.equal(I.T("t.hello", {name: "Ann"}), "你好，Ann");
window.DotBridgeData.language = "en";
assert.equal(I.lang(), "en");
assert.equal(I.T("t.hello", {name: "Ann"}), "Hello, Ann");
assert.equal(I.T("t.only_zh"), "只有中文");                    // missing in en: zh
assert.equal(I.T("t.nothing"), "t.nothing");                  // missing everywhere: the key
assert.equal(I.T("nope.hello"), "nope.hello");
assert.equal(I.T("t.hello"), "Hello, {name}");                // a missing value keeps its placeholder
assert.equal(I.T("t.hello", {name: null}), "Hello, {name}");
assert.equal(I.T("t.hello", {name: 0}), "Hello, 0");
assert.equal(I.has("t.only_zh"), true);
assert.equal(I.has("t.nothing"), false);
assert.deepEqual([I.TN("t.files", 1), I.TN("t.files", 2), I.TN("t.files", 0)], ["1 file", "2 files", "0 files"]);
assert.equal(I.TN("t.files", 2, {n: "two"}), "two files");
window.DotBridgeData.language = "ja";
assert.deepEqual([I.TN("t.files", 1), I.TN("t.files", 3)], ["1 件のファイル", "3 件のファイル"]);
window.DotBridgeData.language = "zh";
assert.equal(I.TN("t.files", 1), "1 个文件");                  // only en has a singular
window.DotBridgeData.language = "fr";
assert.equal(I.lang(), "zh");                                 // anything else reads as zh
window.DotBridgeData.language = "en";
const strong = document.createElement("strong");
strong.textContent = "Bob";
assert.deepEqual(I.parts("t.pair", {a: "Ann", b: strong}), ["Ann", " and ", strong]);
assert.deepEqual(I.parts("t.pair", {a: "Ann"}), ["Ann", " and {b}"]);
const box = document.createElement("p");
box.textContent = "old";
I.fill(box, "t.pair", {a: "Ann", b: strong});
assert.deepEqual(box.childNodes.map(n => n.nodeType === 3 ? n.textContent : n.localName), ["Ann", " and ", "strong"]);
assert.equal(I.listSep(), ", ");
window.DotBridgeData.language = "zh";
assert.equal(I.listSep(), "、");
""")

    def test_wire_values_show_in_the_language_and_unknown_ones_as_they_are(self):
        self.node(r"""
install();
require("./i18n.js");
require("./i18n/common.js");
const I = DotBridgeI18n;
window.DotBridgeData = {language: "zh"};
const shown = () => [I.wire("letter_type", "提问"), I.wire("join_status", "只读加入"), I.wire("risk", "高"),
  I.wire("risk", "HIGH"), I.wire("file_status", "M"), I.wire("file_status", "renamed")];
assert.deepEqual(shown(), ["提问", "只读加入", "高", "高", "修改", "重命名"]);
window.DotBridgeData.language = "en";
assert.deepEqual(shown(), ["Question", "Join read-only", "High", "High", "Modified", "Renamed"]);
window.DotBridgeData.language = "ja";
assert.deepEqual(shown(), ["質問", "読み取り専用で参加", "高", "高", "変更", "名前変更"]);
assert.deepEqual([I.wire("letter_type", "通知"), I.wire("risk", null), I.wire("nothing", "x")], ["通知", "", "x"]);
assert.deepEqual([I.wire("file_status", " M "), I.wire("letter_type", " 提问\n"), I.wire("file_status", " x ")],
                 ["変更", "質問", "x"]);                       // spaces around a value do not count
""")

    def test_relative_time_has_the_sidebars_steps(self):
        self.node(r"""
install();
require("./i18n.js");
require("./i18n/common.js");
const I = DotBridgeI18n;
window.DotBridgeData = {language: "zh"};
const steps = [0, 59, 60, 3599, 3600, 86399, 86400, 29 * 86400, 30 * 86400, 364 * 86400, 365 * 86400, 800 * 86400];
assert.deepEqual(steps.map(I.relTime), ["刚刚", "刚刚", "1 分钟前", "59 分钟前", "1 小时前", "23 小时前", "1 天前",
  "29 天前", "1 个月前", "12 个月前", "1 年前", "2 年前"]);
window.DotBridgeData.language = "en";
assert.deepEqual([30, 120, 7200, 86400 * 2].map(I.relTime), ["Just now", "2m ago", "2h ago", "2d ago"]);
window.DotBridgeData.language = "ja";
assert.deepEqual([30, 120, 7200, 86400 * 40].map(I.relTime), ["たった今", "2分前", "2時間前", "1か月前"]);
assert.deepEqual([NaN, undefined, "60"].map(I.relTime), ["", "", ""]);
""")

    def test_set_lang_marks_up_the_page_and_tells_listeners_only_of_a_real_change(self):
        self.node(r"""
const dom = install();
require("./i18n.js");
const I = DotBridgeI18n;
I.add("t", {zh: {label: "标签", tip: "提示"}, en: {label: "Label", tip: "Tip"}, ja: {label: "ラベル", tip: "ヒント"}});
assert.equal(I.lang(), "zh");                                 // no DotBridgeData yet: its own language
const label = document.createElement("span");
label.setAttribute("data-i18n", "t.label");
label.textContent = "标签";
const button = document.createElement("button");
button.setAttribute("data-i18n-attr", "title:t.tip; aria-label:t.label");
const owned = document.createElement("span");
owned.setAttribute("data-i18n", "t.label");
owned.setAttribute("data-i18n-js", "");
owned.textContent = "page script text";
[label, button, owned].forEach(el => document.body.appendChild(el));
window.DotBridgeData = {language: "zh"};
const calls = [];
const stop = I.onChange((next, prev) => calls.push(["first", next, prev]));
I.onChange(() => { throw new Error("one broken redraw"); });
I.onChange((next, prev) => calls.push(["last", next, prev]));
assert.equal(I.changeCount(), 0);
assert.equal(I.setLang("en"), "en");
assert.equal(I.changeCount(), 1);
assert.equal(window.DotBridgeData.language, "en");
assert.equal(document.documentElement.getAttribute("lang"), "en");
assert.deepEqual([label.textContent, button.title, button.getAttribute("aria-label"), owned.textContent],
                 ["Label", "Tip", "Label", "page script text"]);
assert.deepEqual(calls, [["first", "en", "zh"], ["last", "en", "zh"]]);   // the broken one did not stop the last
assert.equal(dom.timers.length, 1);                                          // its error is thrown later, not here
I.setLang("en");
assert.equal(calls.length, 2);                                               // no change, no redraw
assert.equal(I.changeCount(), 1);                                            // and no change counted
stop();
I.setLang("xx");                                                             // unknown: zh
assert.equal(document.documentElement.getAttribute("lang"), "zh-CN");
assert.deepEqual(calls, [["first", "en", "zh"], ["last", "en", "zh"], ["last", "zh", "en"]]);
I.apply(label);                                                              // the root itself counts
assert.equal(label.textContent, "标签");
I.setLang("ja");
assert.equal(document.documentElement.getAttribute("lang"), "ja");
assert.equal(label.textContent, "ラベル");
""")

    def test_sidebar_switches_in_place_and_back_to_exactly_the_same_text(self):
        # Preview data: groups, pending items, Remote Sessions open; the settings select switches without reloading.
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=zh&devices=active", hash: ""});
run(async () => {
  await page.ready;
  assert.equal(document.documentElement.getAttribute("lang"), "zh-CN");
  page.fire(document.getElementById("open-settings-btn"), "click");
  await page.settle();
  page.fire(document.getElementById("settings-open-general"), "click");
  const zh = visible();
  assert.ok(zh.includes("远程会话") && zh.includes("本机"));
  const select = document.getElementById("setting-language");
  select.value = "en";
  page.fire(select, "change");
  await page.settle();
  assert.equal(document.documentElement.getAttribute("lang"), "en");
  assert.deepEqual(titles("drawer-minimize-btn", "drawer-close-btn"),
                   ["Minimize sidebar", "Close the sidebar and the chat card"]);
  const en = visible();
  assert.ok(en.includes("Remote Sessions") && en.includes("This device") && en.includes("Language"), en.join(" | "));
  assert.ok(!en.includes("远程会话"));
  select.value = "zh";
  page.fire(select, "change");
  await page.settle();
  assert.deepEqual(visible(), zh);
  // The named tables redraw at the switch itself, before the refresh that follows comes back.
  DotBridgeI18n.setLang("ja");
  assert.ok(visible().includes("リモートセッション"));
});
""")

    def test_sidebar_takes_the_language_from_drawer_data(self):
        self.node(r"""
const reads = [];
let language = "zh";
const page = openPage("drawer.html", {api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: groups => { reads.push((groups ? "part:" : "full:") + language);
    return Object.assign({ok: true, groups: [], pending: []}, language ? {language} : {}); },
  client_devices_status: () => ({ok: true, status: "active", warning: "", key: "k", me: "2".repeat(32), requests: [],
    notices: [], notice_ids: [], devices: [
      {id: "1".repeat(32), name: "Desk", system: "Windows", local: false, last_activity: null, unread: 0},
      {id: "2".repeat(32), name: "Laptop", system: "Darwin", local: true, last_activity: null, unread: 0}]})
}});
run(async () => {
  await page.ready;
  const zh = visible();
  assert.equal(document.documentElement.getAttribute("lang"), "zh-CN");
  assert.ok(zh.includes("远程会话"), zh.join(" | "));
  // Changed elsewhere (setup, another window): a mail-only refresh brings it. It does not fetch Remote Sessions
  // again, so the section redraws on the switch itself.
  language = "ja";
  const before = reads.length;
  await window.DotBridgeV2.refresh({version: 1, groups: [], kinds: ["letters"]});
  await page.settle();
  assert.equal(document.documentElement.getAttribute("lang"), "ja");
  assert.equal(window.DotBridgeData.language, "ja");
  // The mail snapshot was partial: everything is fetched once more in the new language.
  assert.deepEqual(reads.slice(before), ["part:ja", "full:ja"]);
  assert.deepEqual(titles("drawer-minimize-btn"), ["サイドバーを最小化"]);
  const ja = visible();
  assert.ok(ja.includes("リモートセッション") && !ja.includes("远程会话"), ja.join(" | "));
  language = undefined;                             // a backend without the field changes nothing
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(window.DotBridgeData.language, "ja");
  language = "zh";
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(visible(), zh);
});
""")

    def test_open_settings_fetch_their_backend_written_labels_again(self):
        self.node(r"""
let language = "zh";
const label = () => ({zh: "不使用 AI 分析", en: "No AI analysis", ja: "AI分析なし"}[language]);
const page = openPage("drawer.html", {api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  drawer_data: () => ({ok: true, language, groups: [], pending: []}),
  get_settings: () => ({ok: true, language, theme: "light", backend: "none", options: [{id: "none", label: label()}],
    languages: [{id: "zh", label: "中文"}, {id: "en", label: "English"}, {id: "ja", label: "日本語"}]}),
  set_language: next => { language = next; return {ok: true, message: "ok"}; }
}});
run(async () => {
  await page.ready;
  page.fire(document.getElementById("open-settings-btn"), "click");
  await page.settle();
  const select = document.getElementById("setting-language");
  const backend = () => document.getElementById("setting-backend").options.map(o => o.textContent);
  page.fire(document.getElementById("settings-open-general"), "click");
  assert.deepEqual(backend(), ["不使用 AI 分析", "添加 AI…"]);
  select.value = "en";
  page.fire(select, "change");
  await page.settle();
  assert.equal(document.getElementById("settings-heading").textContent, "General");
  assert.deepEqual(backend(), ["No AI analysis", "Add AI…"]);
  assert.equal(select.value, "en");
});
""")

    def test_an_older_snapshot_does_not_move_the_sidebar_language_back(self):
        # While the settings select switches zh -> en, a refresh is in flight: a focus refresh (it reuses the last
        # snapshot), or a mail refresh whose snapshot was taken before the switch; in "coalesce" a focus event
        # also replaces the full refresh queued after the switch; in "error" the full refresh after the switch
        # fails and a focus refresh then reuses the snapshot from before it. The language must go to en once and
        # stay, and a full snapshot must be fetched in en.
        self.node(r"""
const defer = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return {promise, resolve}; };
async function race(variant) {
  let language = "zh";
  let hold = null;
  let failNext = false;
  const log = [];
  const page = openPage("drawer.html", {api: {
    client_handshake: () => ({ok: true, language: "zh"}),
    get_settings: () => ({ok: true, language, theme: "light", backend: "none", options: [{id: "none", label: "x"}],
      languages: [{id: "zh", label: "中文"}, {id: "en", label: "English"}, {id: "ja", label: "日本語"}]}),
    drawer_data: groups => {
      log.push((groups ? "part:" : "full:") + language);
      if (failNext) { failNext = false; return {ok: false, error: "unavailable"}; }
      return {ok: true, language, groups: [], pending: []};
    },
    client_chat_target: () => hold ? hold.promise : {ok: true, chat_open: false},
    set_language: next => { language = next; return {ok: true, message: "ok"}; }
  }});
  await page.ready;
  await window.DotBridgeV2.refresh({version: 1, groups: [], kinds: ["letters"]});
  await page.settle();
  DotBridgeI18n.onChange((next, prev) => log.push(prev + "->" + next));
  log.length = 0;
  const select = document.getElementById("setting-language");
  if (variant === "error") {
    failNext = true;
    select.value = "en";
    page.fire(select, "change");
    await page.settle();
    await window.DotBridgeV2.refresh({version: 1, kinds: ["focus"]});
  } else {
    hold = defer();
    const inFlight = window.DotBridgeV2.refresh(variant === "mail" ? {version: 2, groups: [], kinds: ["letters"]}
                                                                    : {version: 1, kinds: ["focus"]});
    await page.settle();
    select.value = "en";
    page.fire(select, "change");                   // set_language, setLang("en"), refresh() queued behind it
    await page.settle();
    if (variant === "coalesce") window.DotBridgeV2.refresh({version: 1, kinds: ["focus"]});
    const release = hold;
    hold = null;
    release.resolve({ok: true, chat_open: false});
    await inFlight;
  }
  await page.settle(80);
  const changes = log.filter(entry => entry.includes("->"));
  assert.deepEqual(changes, ["zh->en"], variant + ": " + log.join(", "));
  assert.ok(log.includes("full:en"), variant + ": " + log.join(", "));
  assert.deepEqual([DotBridgeI18n.lang(), document.documentElement.getAttribute("lang"), select.value],
                   ["en", "en", "en"], variant);
}
run(async () => {
  for (const variant of ["focus", "mail", "coalesce", "error"]) await race(variant);
});
""")

    def test_chat_card_reopened_from_its_cache_keeps_the_language(self):
        # The cache keeps a group's state from before a switch; reopening the group must not bring zh back.
        self.node(r"""
let language = "zh";
let group = "o/a";
const chat = g => ({ok: true, group: g, label: g, me: "me", sha: "s-" + g, members: ["me", "ann"], warnings: [],
  messages: [{filename: "a.md", folder: "inbox", key: "inbox/a.md", sender: "ann", to: ["me"], title: "A " + g,
              time: "2026-01-01T00:00:00Z"}]});
const reads = [];
const page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  client_chat_target: () => ({ok: true, group, chat_open: true}),
  chat_data: g => { reads.push(g || group); return chat(g || group); },
  get_state: () => ({ok: true, language}),
  client_theme: () => "light",
  client_chat_focus: () => ({ok: true})
}});
run(async () => {
  await page.ready;
  group = "o/b";
  await window.DotBridgeV2.refresh();
  await page.settle();
  language = "en";                                  // the sidebar switched; the next fetch says so
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(DotBridgeI18n.lang(), "en");
  group = "o/a";
  const before = reads.length;
  await window.DotBridgeV2.prepare({group: "o/a"}); // seen before the switch: opened from the cache
  await page.settle();
  assert.deepEqual(reads.slice(before), []);       // the cache path, not a new fetch
  assert.deepEqual([DotBridgeI18n.lang(), document.documentElement.getAttribute("lang")], ["en", "en"]);
  assert.deepEqual(titles("chat-minimize-btn"), ["Minimize chat card"]);
});
""")

    def test_the_join_string_table_is_gone(self):
        # Every element joinStrings translated is marked now: the table, J() and translateControls are removed
        # and nothing calls them; a marked element takes its text from the catalog, or from the script that owns
        # it, both when switched and when opened.
        for name in ("drawer.js", "chat.js", "mock.js", "setup.js", "devices.js", "i18n.js"):
            source = (WEB / name).read_text("utf-8")
            for word in ("joinStrings", "translateControls", "function J(", " J("):
                self.assertNotIn(word, source, name)
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=zh&open=settings", hash: ""});
run(async () => {
  await page.ready;
  DotBridgeI18n.add("t", {zh: {add: "添加群组"}, en: {add: "Add a group"}, ja: {add: "グループを追加"}});
  const span = document.querySelector("#open-add-group-btn span:not(.nav-add-plus)");
  assert.equal(span.textContent, "添加");
  span.setAttribute("data-i18n", "t.add");
  const owned = document.querySelectorAll(".setting-list *").find(el => !el.children.length && el.textContent === "语言");
  owned.setAttribute("data-i18n-js", "");
  owned.textContent = "page script text";
  const select = document.getElementById("setting-language");
  select.value = "en";
  page.fire(select, "change");
  await page.settle();
  assert.deepEqual([span.textContent, owned.textContent], ["Add a group", "page script text"]);
});
""")

    def test_chat_card_redraws_its_letters_when_the_language_changes(self):
        self.node(r"""
let language = "zh";
const chat = {ok: true, group: "o/g", label: "G", me: "me", sha: "s1", members: ["me", "ann"],
  messages: [{filename: "a.md", folder: "inbox", key: "inbox/a.md", sender: "ann", to: ["me"], type: "提问",
              title: "A", time: "2026-01-01T00:00:00Z"}], warnings: []};
const page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  client_chat_target: () => ({ok: true, group: "o/g", chat_open: true}),
  chat_data: () => JSON.parse(JSON.stringify(chat)),
  get_state: () => ({ok: true, language}),
  client_theme: () => "light",
  client_chat_focus: () => ({ok: true})
}});
run(async () => {
  await page.ready;
  const zh = visible();
  const card = document.querySelector(".msg-card");
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(document.querySelector(".msg-card"), card);          // same data, same language: not redrawn
  language = "en";                                                  // the sidebar switched
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(document.documentElement.getAttribute("lang"), "en");
  assert.equal(document.querySelector(".msg-card"), card);          // the card stays,
  assert.equal(card.querySelector(".msg-type-tag").textContent, "Question");   // what is in it is drawn again
  assert.deepEqual(titles("chat-minimize-btn", "close-chat-btn"), ["Minimize chat card", "Close chat card"]);
  language = "zh";
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(visible(), zh);
});
""")

    def test_pages_start_in_their_language_before_they_are_shown(self):
        self.node(r"""
const page = openPage("chat.html", {search: "?preview=1&lang=ja", hash: ""});
run(async () => {
  await page.ready;
  assert.equal(document.documentElement.getAttribute("lang"), "ja");
  assert.deepEqual(titles("chat-minimize-btn", "close-chat-btn"), ["チャットカードを最小化", "チャットカードを閉じる"]);
  assert.ok(document.getElementById("chat-minimize-btn-typo") === null, "a real page has no made-up ids");
});
""")

    def test_device_chat_redraws_on_a_language_switch(self):
        self.node(r"""
const page = openPage("chat.html", {search: "?preview=1&lang=zh&devices=active&device=1", hash: ""});
run(async () => {
  await page.ready;
  assert.ok(document.querySelector(".chat-window").classList.contains("is-device-mode"));
  const zh = visible();
  assert.ok(zh.some(t => t.startsWith("远程会话 · ")), zh.join(" | "));
  window.dispatchEvent({type: "storage", key: "dotbridge_v2_language", newValue: JSON.stringify("en")});
  await page.settle();
  const en = visible();
  assert.ok(en.some(t => t.startsWith("Remote Sessions · ")), en.join(" | "));
  window.dispatchEvent({type: "storage", key: "dotbridge_v2_language", newValue: JSON.stringify("zh")});
  await page.settle();
  assert.deepEqual(visible(), zh);
});
""")

    def test_setup_tells_the_other_scripts_when_its_own_buttons_switch(self):
        self.node(r"""
const page = openPage("setup.html", {search: "?preview=1&lang=zh&step=prefs", hash: ""});
run(async () => {
  await page.ready;
  const ja = document.getElementById("pref-lang-grid").children.find(b => b.children[1] && page.text(b.children[1]) === "ja");
  if (ja.onclick) ja.onclick(); else ja.click();
  await page.settle();
  assert.equal(DotBridgeI18n.lang(), "ja");
  assert.equal(window.DotBridgeData.language, "ja");
  assert.equal(document.documentElement.getAttribute("lang"), "ja");
});
""")

    def test_setup_follows_a_language_set_outside_its_own_buttons(self):
        self.node(r"""
const page = openPage("setup.html", {search: "?preview=1&lang=zh", hash: ""});
run(async () => {
  await page.ready;
  const zh = visible();
  assert.equal(document.title, "Dot Bridge · 安装引导");
  DotBridgeI18n.setLang("ja");
  await page.settle();
  assert.equal(document.title, "Dot Bridge · セットアップ");
  assert.equal(document.documentElement.getAttribute("lang"), "ja");
  assert.ok(visible().includes("表示言語"));
  DotBridgeI18n.setLang("zh");
  await page.settle();
  assert.deepEqual(visible(), zh);
});
""")


if __name__ == "__main__":
    unittest.main()
