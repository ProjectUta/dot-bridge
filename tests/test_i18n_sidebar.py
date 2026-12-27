"""The sidebar's frame in every interface language: groups, to review, starred topics, the top bar, the alert
mode, member nicknames, the shortcut and the settings cards, the menus and the footer (catalog "shell").

Node runs the real drawer page in tests/fake_dom.js with the preview data of mock.js or a fake backend. A switch
redraws what is on screen in place: the page then reads as if it had been opened in that language, and what the
user typed, the open menu and the open card stay.
"""
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import test_i18n_static as static
from tests.i18n_node import assert_switch_matches_direct

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"

HEAD = r"""
Object.defineProperty(globalThis, "navigator", {value: {platform: "Win32", userAgent: ""}, configurable: true, writable: true});
const assert = require("node:assert/strict");
const {openPage, run, visibleTexts, labelledAttrs} = require("../../../tests/fake_dom.js");
const text = el => (el ? el.textContent : "").replace(/\s+/g, " ").trim();
const byId = id => document.getElementById(id);
const CJK = /[぀-ヿ㐀-鿿＀-￯　-〿]/;
async function switchTo(page, lang) {                // the settings select, as a person switches
  const select = byId("setting-language");
  select.value = lang;
  page.fire(select, "change");
}
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class ShellSwitchTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sidebar_states_read_like_the_page_opened_in_the_language(self):
        # The sidebar, the alert mode panel, the shortcut card and the member nicknames card of the preview.
        # The settings card is checked below with a fake backend too, for what the backend writes into it.
        assert_switch_matches_direct(self, [("drawer.html", ""), ("drawer.html", "open=remind"),
                                            ("drawer.html", "open=hotkey"), ("drawer.html", "open=remarks"),
                                            ("drawer.html", "open=settings")])

    def test_the_list_is_called_projects_and_groups_in_every_language(self):
        # Design 5.3: the four keys that name the list and its button, panel and empty state, by their values.
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=zh", hash: ""});
run(async () => {
  await page.ready;
  const KEYS = [["shell", "groups_title"], ["shell", "add_group_btn"], ["groupadmin", "add_group_title"],
                ["shell", "no_groups"]];
  const want = {
    zh: ["项目和群组", "添加", "添加项目或群组", "还没有项目或群组"],
    en: ["Projects & groups", "Add", "Add a project or group", "No projects or groups yet"],
    ja: ["プロジェクトとグループ", "追加", "プロジェクトまたはグループを追加", "プロジェクトやグループはまだありません"]};
  for (const lang of ["zh", "en", "ja"]) {
    assert.deepEqual(KEYS.map(([ns, key]) => DotBridgeI18n.message(ns, key, null, lang)), want[lang], lang);
  }
});
""")

    def test_sidebar_frame_has_no_chinese_left_in_english(self):
        # Every text of the frame itself (not the group names, letters and topics of the preview data).
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=en&open=hotkey", hash: ""});
run(async () => {
  await page.ready;
  const FRAME = ["#drawer-collapse-handle", "#drawer-pin-btn", "#drawer-notice-btn", "#drawer-theme-btn",
    "#drawer-minimize-btn", "#drawer-close-btn", "#edge-peek", ".nav-group-head", "#open-add-group-btn",
    "#remind-mode-btn", "#remind-panel", "#open-remarks-btn", "#open-settings-btn", "#drawer-scan-btn",
    "#drawer-shortcut", ".group-more-btn", ".group-sub-tag", ".pill-unread", ".pill-new", ".pill-warn",
    ".nav-empty", "#remark-card", "#hotkey-card", "#group-context-menu",
    ".setting-list > .setting-field > label", ".setting-action-row .setting-label", ".setting-toggle-row"];
  // What the data wrote is not the frame's own text: group names, letters, topics, members, the reason a group
  // is read-only and the safety wall's line come from the backend (here the preview's data, in Chinese). Only
  // the places that show them are left out; the frame's own labels of the same class are checked.
  const USER = "#group-nav-list .nav-item-label, #pending-nav-list .nav-item-label, #starred-nav-list .nav-item-label, " +
               "#remark-rows .remark-name, #remark-group-select option";
  const fromData = [];
  (function walk(v) {
    if (typeof v === "string" && CJK.test(v)) fromData.push(v.trim().replace(/[\u3002.]+$/, ""));
    else if (v && typeof v === "object") Object.values(v).forEach(walk);
  })(await window.DotBridgeData.drawer());
  fromData.sort((a, b) => b.length - a.length);
  const own = s => fromData.reduce((rest, d) => rest.split(d).join(""), s);
  const found = [];
  FRAME.forEach(sel => document.querySelectorAll(sel).forEach(el => [el].concat(el.querySelectorAll("*")).forEach(n => {
    if (n.closest(USER) && !n.closest(".is-departed")) return;
    n.childNodes.filter(c => c.nodeType === 3 && CJK.test(own(c.textContent))).forEach(c => found.push(sel + ": " + c.textContent.trim()));
    ["title", "aria-label", "placeholder"].forEach(a => {
      const v = n.getAttribute(a);
      // the notification button's title (the unread count) is written with the notification list's texts
      if (v && CJK.test(own(v)) && !(n.id === "drawer-notice-btn" && a === "title")) found.push(sel + " [" + a + "]: " + v);
    });
  })));
  assert.deepEqual(found, []);
  assert.equal(text(document.querySelector("#open-add-group-btn [data-i18n]")), "Add");   // not joinStrings
  assert.equal(text(byId("remind-mode-label")).startsWith("Alert mode: "), true);
  assert.deepEqual([text(document.querySelector("#open-remarks-btn .nav-item-label")),
                    text(document.querySelector("#open-settings-btn .nav-item-label"))], ["Member nicknames", "More settings"]);
});
""")

    def test_english_before_the_first_snapshot_and_its_counts_of_one(self):
        # Until the first drawer_data the footer says it is loading in the page's language (the page's own
        # default is a Chinese sample line). A count of one takes the singular in English: the unread tooltip and
        # the toast after marking letters as read.
        self.node(r"""
let release;
const held = new Promise(r => { release = r; });
const letter = (name, group) => ({group, filename: name + ".md", title: "Topic " + name, sender: "ann",
                                  queue_key: group + "/" + name + ".md"});
const snapshot = {ok: true, language: "en", reminder_mode: "normal", hotkey: "Alt+Z",
  groups: [{group: "o/one", label: "one", unread: 1, new: 1}, {group: "o/two", label: "two", unread: 1},
           {group: "o/three", label: "three", unread: 2, new: 2}],
  pending: [letter("a", "o/one"), letter("b", "o/one"), letter("c", "o/two")], starred: [],
  status: {level: "ok", line: "Safety wall OK"}};
const page = openPage("drawer.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}),
  get_settings: () => ({ok: true, language: "en", theme: "light", options: [], backend: null}),
  drawer_data: () => held.then(() => snapshot),
  mark_read_many: keys => ({ok: true, queued: true, done: keys.length, groups: ["o/one"], tasks: keys.map((_key, i) =>
    ({id: "t" + i, group: "o/one", filename: i + ".md", kind: "read"}))})
}});
async function markRead(count) {
  const letters = document.querySelectorAll("#pending-nav-list [data-queue-key]");
  for (const el of letters.slice(0, count)) {
    page.fire(el, "pointerdown", {button: 0, ctrlKey: true, clientX: 0, clientY: 0});
    window.dispatchEvent(page.event("pointerup", {button: 0}));
  }
  page.fire(letters[0], "contextmenu", {clientX: 10, clientY: 10});
  await page.settle();
  const label = text(byId("ctx-mark-read-label"));
  page.fire(byId("ctx-mark-read-btn"), "click");
  await page.settle();
  if (count > 1) {   // several at once are asked once (how many, which archive)
    const ask = document.querySelector(".device-modal.batch-read-ask");
    assert.equal(text(ask.querySelector(".device-modal-title")), "Mark " + count + " letters as read?");
    page.fire(ask.querySelector(".device-modal-confirm"), "click");
    await page.settle();
  }
  assert.equal(document.querySelector("#toast button"), null);         // read at once: the toast only says so
  return [label, text(byId("toast"))];
}
run(async () => {
  await page.settle();
  assert.equal(document.documentElement.getAttribute("lang"), "en");
  assert.deepEqual([text(byId("drawer-status-text")), byId("drawer-scan-btn").title], ["Loading…", "Click to scan now"]);
  release();
  await page.ready;
  await page.settle();
  assert.equal(text(byId("drawer-status-text")), "Safety wall OK");
  assert.deepEqual(document.querySelectorAll("#group-nav-list .pill-unread").map(el => el.title).sort(),
                   ["1 unread letter", "1 unread letter (1 new)", "2 unread letters (2 new)"]);
  assert.deepEqual(await markRead(1), ["Mark as read (1)", "Marked 1 letter as read · Syncing"]);
  assert.deepEqual(await markRead(2), ["Mark all as read (2)", "Marked 2 letters as read · Syncing"]);
});
""")

    def test_settings_card_switches_with_its_backend_written_options(self):
        # The labels are the catalog's; the options are
        # written by the backend in the language and fetched again; "Not set", "(unavailable)" and the empty
        # handoff list are the sidebar's own. Switched from zh, the card reads like the card opened in en.
        self.node(r"""
function api(state) {
  return {
    client_handshake: () => ({ok: true, language: state.language}),
    drawer_data: () => ({ok: true, language: state.language, groups: [], pending: []}),
    get_settings: () => ({ok: true, language: state.language, theme: "light", backend: "claude", hotkey: "Alt+Z",
      tray_enabled: true,
      options: [{id: "claude", label: state.language === "zh" ? "Claude（本机）" : "Claude (local)"},
                {id: "codex", label: "Codex", available: false}],
      // The one TargetView, its labels in the backend's language: "file" and "clipboard" are always there.
      handoff_targets: {options: [...(state.handoff ? [{id: "claude", label: "Claude Code", kind: "app"}] : []),
                                  {id: "file", label: state.language === "zh" ? "只打开交接单所在文件夹" : "Just open the handoff folder", kind: "file"},
                                  {id: "clipboard", label: state.language === "zh" ? "复制交接提示" : "Copy the handoff prompt", kind: "clipboard"}],
                        default: null, default_missing: null, suggested: state.handoff ? "claude" : "file"},
      languages: [{id: "zh", label: "中文"}, {id: "en", label: "English"}, {id: "ja", label: "日本語"}]}),
    set_language: next => { state.language = next; return {ok: true, message: "ok"}; }
  };
}
let page;
const card = () => {
  const labels = [];
  for (const id of ["settings-back", "settings-open-general", "settings-back", "settings-open-signin"]) {
    page.fire(byId(id), "click");
    labels.push(...visibleTexts().filter(t => byId("settings-card").textContent.includes(t)));
  }
  return [Array.from(new Set(labels)),
          byId("settings-card").querySelectorAll("[aria-label]").map(el => el.getAttribute("aria-label"))];
};
async function opened(language, handoff) {
  const page = openPage("drawer.html", {api: api({language, handoff})});
  await page.ready;
  page.fire(byId("open-settings-btn"), "click");
  await page.settle();
  assert.equal(byId("setting-ai-toggle").getAttribute("aria-expanded"), "false");
  assert.equal(byId("open-setup-wizard-btn"), null);
  page.fire(byId("settings-open-signin"), "click");
  page.fire(byId("setting-ai-toggle"), "click");
  await page.settle();
  return page;
}
run(async () => {
  for (const handoff of [true, false]) {
    page = await opened("zh", handoff);
    const zh = card();
    assert.ok(zh[0].includes("转交默认转到") && zh[0].includes("每次询问") && zh[0].includes("Claude Code") === handoff, zh[0].join(" | "));
    await switchTo(page, "en");
    await page.settle();
    const switched = card();
    await switchTo(page, "zh");
    await page.settle();
    assert.deepEqual(card(), zh);
    page = await opened("en", handoff);
    const direct = card();
    assert.deepEqual(switched, direct);
    for (const want of ["More settings", "Language", "AI analysis backend", "Hand off by default to", "Shortcut",
                        "Start Dot Bridge at sign-in", "When closing the window", "Codex (unavailable)",
                        "Just open the handoff folder", "Ask each time"]) {
      assert.ok(direct[0].includes(want), want + " in " + direct[0].join(" | "));
    }
    assert.deepEqual(direct[0].filter(t => CJK.test(t)), ["中文", "日本語"]);   // the language names stay
    assert.deepEqual(direct[1].filter(t => CJK.test(t)), []);
    await page.settle();
  }
});
""")

    def test_what_the_user_typed_stays_through_a_switch(self):
        # Member nicknames typed, the shortcut field and a group being renamed: the labels change, the inputs are
        # the same elements with the same text and focus. Checked right at the switch and after its refresh.
        self.node(r"""
run(async () => {
  // member nicknames
  let page = openPage("drawer.html", {search: "?preview=1&lang=zh&open=remarks", hash: ""});
  await page.ready;
  const input = document.querySelector("#remark-rows [data-remark-id]");
  assert.ok(input, "a member row");
  input.value = "Ann (QA)";
  page.fire(input, "input");
  input.focus();
  const remarks = () => [document.querySelector("#remark-rows [data-remark-id]") === input, input.value,
    document.activeElement === input, input.placeholder, text(byId("remark-title")), text(byId("save-remark-btn"))];
  await switchTo(page, "en");
  assert.deepEqual(remarks(), [true, "Ann (QA)", true, "Local nickname", "Member nicknames", "Save nicknames"]);
  await page.settle();
  assert.deepEqual(remarks(), [true, "Ann (QA)", true, "Local nickname", "Member nicknames", "Save nicknames"]);
  await page.settle();

  // the shortcut field and an error about it
  page = openPage("drawer.html", {search: "?preview=1&lang=zh&open=hotkey", hash: ""});
  await page.ready;
  const field = byId("hotkey-input");
  page.fire(field, "keydown", {key: "k", code: "KeyK"});
  assert.equal(text(byId("hotkey-feedback")), "格式无效：请按下 Alt / Ctrl / Shift + 单个字母或数字");
  field.value = "Ctrl+K";
  field.focus();
  const hotkey = () => [field.value, document.activeElement === field, field.placeholder,
    field.getAttribute("aria-label"), text(byId("hotkey-feedback")), text(byId("save-hotkey-btn"))];
  const en = ["Ctrl+K", true, "Not set (off)", "Global shortcut keys",
              "Not a valid shortcut: press Alt / Ctrl / Shift + one letter or digit", "Save shortcut"];
  await switchTo(page, "en");
  assert.deepEqual(hotkey(), en);
  await page.settle();
  assert.deepEqual(hotkey(), en);
  await page.settle();

  // a group being renamed, switched from elsewhere (the tray, setup): nothing else takes the focus
  page = openPage("drawer.html", {search: "?preview=1&lang=zh", hash: ""});
  await page.ready;
  await page.settle();
  // the words of each group row that come with the group's values: counts, error, upgrade badge, "⋯" button
  const rowWords = () => {
    const out = {};
    document.querySelectorAll("#group-nav-list .group-row").forEach(row => {
      out[text(row.querySelector(".nav-item-label"))] = [".pill-unread", ".group-err-icon", ".pill-upgrade", ".group-more-btn"]
        .map(sel => [sel, row.querySelector(sel)]).filter(([, el]) => el)
        .map(([sel, el]) => [sel, el.title, el.getAttribute("aria-label"), text(el)]);
    });
    return out;
  };
  page.fire(document.querySelector(".group-more-btn"), "click");
  page.fire(document.querySelector("#group-context-menu .group-menu-item"), "click");
  const rename = document.querySelector(".group-rename-input");
  rename.value = "Renamed";
  rename.focus();
  const renaming = () => [document.querySelector(".group-rename-input") === rename, rename.value,
    document.activeElement === rename, rename.getAttribute("aria-label")];
  // all of them but the group's error, which is the backend's text and waits for the next snapshot
  const ownWords = words => Object.fromEntries(Object.entries(words).map(([label, row]) =>
    [label, row.filter(words => words[0] !== ".group-err-icon")]));
  DotBridgeI18n.setLang("ja");
  assert.deepEqual(renaming(), [true, "Renamed", true, "グループの表示名を編集"]);
  // the group list is not drawn again while a group is renamed; its own words follow in place
  const tags = () => [".pill-awaiting", ".pill-readonly"].map(sel => text(document.querySelector("#group-nav-list " + sel)))
    .concat([document.querySelector("#group-nav-list .group-more-btn").title]);
  assert.deepEqual(tags(), ["書き込み権限待ち", "読み取り専用", "グループの操作"]);
  const atSwitch = ownWords(rowWords());
  await window.DotBridgeV2.refresh();
  await page.settle();
  // the snapshot after the switch is in ja, the backend's words in the rows (a group's error) too
  const jaWords = rowWords();
  assert.ok(!jaWords["芦苇声库"].some(words => words.some(w => /[一-龥]{4}/.test(w) && !/[ぁ-ヿ]/.test(w))), "no zh error left");
  assert.deepEqual(renaming(), [true, "Renamed", true, "グループの表示名を編集"]);
  // the rest of the sidebar was drawn again around it
  assert.equal(text(document.querySelector("#pending-nav-list .pill-warn")), "変更");
  assert.deepEqual(tags(), ["書き込み権限待ち", "読み取り専用", "グループの操作"]);
  assert.deepEqual(ownWords(jaWords), atSwitch);
  // the same words as the list drawn anew in ja once the rename is given up
  page.fire(rename, "keydown", {key: "Escape"});
  await page.settle();
  assert.equal(document.querySelector(".group-rename-input"), null);
  const drawn = rowWords();
  Object.keys(jaWords).forEach(label => assert.deepEqual(jaWords[label], drawn[label], label));
  assert.equal(Object.keys(drawn).length, Object.keys(jaWords).length + 1);
});
""")

    def test_open_menus_are_drawn_again_in_place(self):
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=zh", hash: ""});
run(async () => {
  await page.ready;
  // the group menu
  page.fire(document.querySelector(".group-more-btn"), "click");
  const menu = byId("group-context-menu");
  const items = () => menu.querySelectorAll(".group-menu-text").map(text);
  assert.ok(items()[0] === "改显示名" && items().includes("跟随全局（日常）"), items().join(" | "));
  DotBridgeI18n.setLang("en");
  assert.equal(menu.classList.contains("is-hidden-el"), false);
  assert.deepEqual([items()[0], text(menu.querySelector(".group-menu-section"))], ["Rename", "Alert mode"]);
  assert.ok(items().includes("Follow global setting(Normal)") && items().includes("Leave group"), items().join(" | "));
  assert.equal(document.querySelectorAll(".group-row.is-menu-open").length, 1);
  const name = text(document.querySelector(".group-row.is-menu-open .nav-item-label"));
  menu.querySelectorAll("[title]").forEach(el => {
    const title = el.getAttribute("title").split(name).join("");      // the group's name is the user's
    assert.ok(!CJK.test(title), title);
  });
  page.fire(document.body, "pointerdown", {button: 0});
  page.fire(document.body, "click");
  DotBridgeI18n.setLang("zh");
  await page.settle();

  // the batch menu of letters to review: two picked with Ctrl, then the right button
  const letters = document.querySelectorAll("#pending-nav-list [data-queue-key]");
  assert.ok(letters.length >= 2, "two letters to review");
  for (const letter of letters.slice(0, 2)) {
    page.fire(letter, "pointerdown", {button: 0, ctrlKey: true, clientX: 0, clientY: 0});
    window.dispatchEvent(page.event("pointerup", {button: 0}));
  }
  page.fire(letters[0], "contextmenu", {clientX: 10, clientY: 10});
  await page.settle();
  const labels = () => [text(byId("ctx-mark-read-label")), text(byId("ctx-handoff-label"))];
  assert.equal(labels()[0], "全部已读（2）");
  DotBridgeI18n.setLang("en");
  assert.equal(byId("pending-context-menu").classList.contains("is-open"), true);
  assert.equal(labels()[0], "Mark all as read (2)");
  assert.ok(/^Hand off all( to .+)? \(2\)$/.test(labels()[1]), labels()[1]);
  DotBridgeI18n.setLang("ja");
  assert.equal(labels()[0], "すべて既読にする（2）");
});
""")

    def test_a_snapshot_that_changes_the_language_is_painted_whole(self):
        # drawer_data brings a new language with a mail-only snapshot that also changed the alert mode: the
        # snapshot is painted whole (renderAll), so the parts only renderAll draws follow it at once. The full
        # snapshot fetched after a partial one is held back here, so what shows comes from the partial one.
        self.node(r"""
const defer = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return {promise, resolve}; };
let language = "zh";
let mode = "normal";
let held = null;
const snapshot = () => ({ok: true, language, reminder_mode: mode, hotkey: "", groups: [], pending: [], starred: [],
                         status: {level: "ok", line: ""}});
const page = openPage("drawer.html", {api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language, theme: "light", options: [], backend: null}),
  drawer_data: groups => (!groups && held ? held.promise : snapshot())
}});
run(async () => {
  await page.ready;
  const shown = () => [text(byId("remind-mode-label")), text(document.querySelector(".remind-desc.is-shown")),
    text(document.querySelector("#group-nav-list .nav-empty")), text(document.querySelector("#pending-nav-list .nav-empty")),
    text(document.querySelector("#starred-nav-list .nav-empty")), text(byId("drawer-status-text")),
    text(byId("drawer-shortcut")), byId("drawer-scan-btn").title, byId("edge-peek").getAttribute("title")];
  assert.deepEqual(shown(), ["提醒模式：日常", "每分钟扫描，有新信正常提醒", "还没有项目或群组", "暂无待审消息", "暂无星标话题",
                             "安全墙正常", "快捷键已关闭", "安全墙正常\n点击立即扫描", "点击呼出 Dot Bridge"]);
  language = "en";
  mode = "focus";
  held = defer();
  window.DotBridgeV2.refresh({version: 1, groups: [], kinds: ["letters"]});   // settles after the held one
  await page.settle();
  assert.equal(document.documentElement.getAttribute("lang"), "en");
  assert.deepEqual(shown(), ["Alert mode: Focus", "Scans every 10 seconds and alerts you to new letters right away",
    "No projects or groups yet", "Nothing to review", "No starred topics", "Safety wall OK", "Shortcut off",
    "Safety wall OK\nClick to scan now", "Click to show Dot Bridge"]);
  held.resolve(snapshot());
  await page.settle();
});
""")

    def test_notice_kind_labels_follow_the_language(self):
        # The kind labels of the notifications (NOTICE_KIND_LABEL_KEYS) are read when a notice is drawn, so an open
        # notification list shows them in the new language.
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=zh&open=notices", hash: ""});
const WANT = {en: {invite: "Invite", member: "Member", perm: "Access", group: "Joined", announce: "Announcement",
                   update: "Update"},
              ja: {invite: "招待", member: "メンバー", perm: "権限", group: "参加", announce: "お知らせ", update: "更新"},
              zh: {invite: "邀请", member: "成员", perm: "权限", group: "加群", announce: "公告", update: "更新"}};
const tags = () => document.querySelectorAll(".notice-kind-tag").map(el => {
  const tone = el.className.split("notice-kind-tag--")[1];
  return [tone, text(el)];
}).filter(([tone]) => tone in WANT.en);
run(async () => {
  await page.ready;
  assert.ok(tags().length >= 2, "kind tags in the preview notifications");
  for (const lang of ["zh", "en", "ja"]) {
    if (lang !== "zh") DotBridgeI18n.setLang(lang);
    await page.settle();
    tags().forEach(([tone, shown]) => assert.equal(shown, WANT[lang][tone], lang + " " + tone));
  }
});
""")


class ShellRangeTests(unittest.TestCase):
    # The sidebar frame's part of the pages, by the anchors that bound it (drawer.js up to the preview
    # components; drawer.html without the add group sheet, the notification inbox, the leave group card and the
    # upgrade dialogs). No text may be written into it without the catalog.
    RANGES = ["drawer.js:1../* ====== 预览通用组件",
              "drawer.html:1..侧边栏内滑出面板：添加群组与建桥",
              'drawer.html:id="card-backdrop"..id="leave-group-card"',
              'drawer.html:id="group-context-menu"..id="upgrade-modal-backdrop"',
              'drawer.html:id="toast"..EOF']

    def hits(self, sources=None):
        violations, errors, _catalogs = static.run(sources)
        self.assertEqual(errors, [])
        found = []
        for spec in self.RANGES:
            name, first, last = static.parse_range(spec, sources)
            self.assertLess(first, last, spec)
            found += [f"{name}:{line}: {text}" for line, _kind, text in violations[name] if first <= line <= last]
        return found

    def test_settings_labels_and_states_in_every_language(self):
        catalogs, errors = static.read_catalogs()
        self.assertEqual(errors, [])
        keys = {"settings_signin", "settings_general", "settings_about", "settings_back", "settings_accounts",
                "settings_update_available", "settings_open_setup", "gh_title", "gh_checking", "gh_signed_in",
                "gh_signed_out", "gh_invalid", "gh_missing", "gh_insecure", "gh_offline", "gh_failed", "gh_relogin",
                "gh_shared", "gh_wait", "gh_code", "gh_logout", "gh_logout_confirm"}
        for lang in static.LANGS:
            self.assertTrue(keys <= catalogs["shell"][lang].keys(), lang)
            self.assertTrue(catalogs["folders"][lang]["ai_add"])

    def test_the_frame_has_no_text_outside_the_catalog(self):
        self.assertEqual(self.hits(), [])
        # the same check finds a literal written into the range
        script = (WEB / "drawer.js").read_text("utf-8").replace('"use strict";', '"use strict";\n  var x = "侧边栏";', 1)
        self.assertEqual(self.hits({"drawer.js": script}), ["drawer.js:3: 侧边栏"])


if __name__ == "__main__":
    unittest.main()
