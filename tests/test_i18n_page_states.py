"""What the pages show when something is missing, refused or on its way, in the three languages.

The page tests run the real pages on tests/fake_dom.js, which applies no CSS; where a style rule carries the
behaviour, the rule itself is checked.
"""
import json
import re
import shutil
import subprocess
import unittest
import unittest.mock
from pathlib import Path

from swall import i18n, runtime
from tests.ui_css import sheet
from tests.i18n_node import V2

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run, visibleTexts} = require("../../../tests/fake_dom.js");
const $ = id => document.getElementById(id);
const hidden = el => Boolean(el.closest(".is-hidden-el"));
const speak = tag => Object.defineProperty(globalThis, "navigator", {value: {language: tag, platform: "Win32"}, configurable: true});
speak("zh-CN");
const button = (root, text) => root.querySelectorAll("button").find(b => b.textContent === text);
"""


def node(test, body):
    result = subprocess.run(["node", "-e", HEAD + "run(async () => {" + body + "});"], cwd=V2, capture_output=True,
                            encoding="utf-8", timeout=60)
    test.assertEqual(result.returncode, 0, result.stderr[-3000:])
    return result.stdout


def css(name):
    return re.sub(r"/\*.*?\*/", "", sheet(name), flags=re.S)


def rule(sheet, selector):
    """The declarations of the rule with exactly this selector."""
    found = re.search(r"(?:^|\})\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", css(sheet))
    if not found:
        raise AssertionError(f"no rule for {selector} in {sheet}")
    return found.group(1)


class StyleTests(unittest.TestCase):
    def test_overlays_leave_the_top_bar_in_reach(self):
        # The sidebar and the chat card have no other title bar: while a panel or a dialog is open, the window can
        # still be moved, minimized and closed.
        for selector in (".card-backdrop", ".drawer-sheet"):
            self.assertRegex(rule("dotbridge.css", selector), r"position: absolute;\s*inset: var\(--top-bar\) 0 0;", selector)
        for selector in (".upgrade-modal-backdrop", ".upgrade-confirm-backdrop", ".device-modal-backdrop"):   # close-ask, too
            self.assertRegex(rule("dotbridge.css", selector), r"position: fixed;\s*inset: var\(--under-top-bar\) 0 0;", selector)
        self.assertIn("height: var(--top-bar);", rule("dotbridge.css", ".drawer-top"))
        self.assertIn("height: var(--chat-bar);", rule("dotbridge.css", ".chat-head"))
        # On Windows the sidebar and card fill the window outside preview mode.
        windows = 'html[data-windows="1"]:not([data-preview="1"])'
        self.assertIn("--under-top-bar: var(--top-bar);", rule("dotbridge.css", f"{windows} .drawer ~ *"))
        self.assertIn("--under-top-bar: var(--chat-bar);", rule("dotbridge.css", f"{windows} .chat-window ~ *"))
        # The backdrops come after the card in the page, which those rules count on.
        drawer = (V2 / "drawer.html").read_text("utf-8")
        for name in ("upgrade-modal-backdrop", "upgrade-confirm-backdrop", "app-update-modal-backdrop"):
            self.assertGreater(drawer.index(f'id="{name}"'), drawer.index("</aside>"), name)

    def test_a_dialog_of_the_wizard_stands_below_the_window_buttons(self):
        # Their backdrop covers the whole page, the title area that moves the window too: the buttons stay above it,
        # and the strip beside them moves the window.
        px = lambda selector, name: int(re.search(r"(?:^|\s)" + name + r": (\d+)px", rule("setup.css", selector)).group(1))
        buttons = px(".setup-head .setup-window-controls", "top") + px(".setup-window-btn", "height")
        strip, top = px(".setup-dialog-drag", "height"), px(".setup-dialog-backdrop", "padding")
        self.assertLessEqual(buttons, strip)
        self.assertLessEqual(strip, top)
        self.assertIn(f"padding: {top}px 20px 20px;", rule("setup.css", ".setup-dialog-backdrop"))
        self.assertIn(f"max-height: calc(100vh - {top + 20}px);", rule("setup.css", ".setup-dialog"))
        self.assertIn("inset: 0 0 auto;", rule("setup.css", ".setup-dialog-drag"))
        page = (V2 / "setup.html").read_text("utf-8")
        backdrop = page[page.index('id="setup-dialog-backdrop"'):]
        self.assertLess(backdrop.index('<div class="setup-dialog-drag pywebview-drag-region" id="setup-dialog-drag"></div>'),
                        backdrop.index('role="dialog"'))
        self.assertIn('bindWindowDragRegion(document.getElementById("setup-dialog-drag"));', (V2 / "setup.js").read_text("utf-8"))

    def test_the_text_to_check_is_not_squeezed_away(self):
        # It scrolls by itself, so it is the part of the dialog that would give way in a small window.
        self.assertIn("flex-shrink: 0;", rule("dotbridge.css", ".device-raw-pre"))
        self.assertIn("overflow-y: auto;", rule("dotbridge.css", ".device-modal-body"))

    def test_the_status_line_is_never_cut(self):
        # In every state: "offline" and "the last scan failed" end with what was not checked.
        line = rule("dotbridge.css", "#drawer-status-text")
        self.assertNotRegex(line, r"nowrap|ellipsis|overflow: hidden|line-clamp|height: \d+px")
        self.assertIn("overflow-wrap: anywhere;", line)
        self.assertNotIn("drawer-footer.", css("dotbridge.css"))
        self.assertNotRegex(rule("dotbridge.css", ".drawer-footer") + rule("dotbridge.css", ".status-live"),
                            r"nowrap|overflow: hidden|(?:^|\s)(?:max-)?height:")

    def test_the_cards_of_a_step_stand_apart(self):
        self.assertRegex(rule("setup.css", "#tools-cards-root"), r"display: flex;\s*flex-direction: column;\s*gap: 1\dpx;")

    def test_native_controls_follow_the_theme(self):
        self.assertIn("color-scheme: light;", rule("dotbridge.css", "body"))
        self.assertIn("color-scheme: dark;", rule("dotbridge.css", 'html[data-theme="dark"] body'))
        self.assertNotRegex(css("dotbridge.css") + css("setup.css"), r"(?:^|\})\s*(?::root|html)\s*\{[^}]*color-scheme")

    def test_a_disabled_send_looks_disabled_and_its_confirmation_stays_in_the_window(self):
        self.assertRegex(rule("dotbridge.css", ".composer-send:disabled"), r"opacity: 0\.\d+;\s*cursor: default;")
        self.assertIn("display: none;", rule("dotbridge.css", ".composer.is-confirming > :not(.send-confirm)"))
        body = rule("dotbridge.css", ".send-confirm-body")
        self.assertRegex(body, r"max-height: min\(\d+px, \d+vh\);\s*overflow-y: auto;")
        page = (V2 / "chat.html").read_text("utf-8")
        confirm = page[page.index('id="send-confirm"'):page.index('<div class="composer-row">')]
        inner = confirm[confirm.index('<div class="send-confirm-body">'):confirm.index('<div class="send-confirm-actions">')]
        for part in ("send-confirm-warnings", "send-confirm-status", "send-confirm-preview"):
            self.assertIn(f'id="{part}"', inner)

    def test_progress_and_failure_of_a_panel_stand_outside_its_scrolled_part(self):
        page = (V2 / "drawer.html").read_text("utf-8")
        for sheet, boxes in (("add-group-sheet", ("add-join-progress", "add-join-error", "bridge-form-error",
                                                  "bridge-push-progress", "bridge-preview-error")),
                             ("invite-sheet", ("invite-push-progress", "invite-preview-error"))):
            part = page[page.index(f'id="{sheet}"'):]
            part = part[:part.index("</section>")]
            status = part[part.index('<div class="sheet-status">'):part.index('<div class="sheet-footer')]
            for box in boxes:
                self.assertIn(f'id="{box}"', status, sheet)
        self.assertIn("flex-shrink: 0;", rule("dotbridge.css", ".sheet-status"))

    def test_code_blocks_have_a_font_for_chinese_and_japanese(self):
        sheets = css("dotbridge.css") + css("setup.css")
        stacks = re.findall(r"--font-mono: ([^;]+);", sheets)
        self.assertEqual(len(stacks), 2)
        for stack in stacks:
            self.assertLess(stack.index('"Microsoft YaHei"'), stack.rindex("monospace"))
        self.assertIn('"Yu Gothic UI"', stacks[1])
        self.assertNotRegex(re.sub(r"--font-mono: [^;]+;", "", sheets), r"font-family:[^;]*monospace")


class WordingTests(unittest.TestCase):
    def test_no_counted_word_is_written_for_both_numbers(self):
        for name in ("drawer.js", "setup.js", "devices.js", "chat.js"):
            for number, line in enumerate((V2 / name).read_text("utf-8").splitlines(), 1):
                self.assertNotRegex(line, r'"[^"]*\w\(s\)[^"]*"', f"{name}:{number}")
        for path in sorted((V2 / "i18n").glob("*.js")):
            self.assertNotIn("(s)", path.read_text("utf-8"), path.name)

    def test_one_set_of_marks_in_each_language(self):
        # "…" while something is going on, as in the other languages; full-width colons in Japanese and Chinese.
        texts = [(path.name, path.read_text("utf-8")) for path in sorted((V2 / "i18n").glob("*.js"))]
        texts += [(name, (V2 / name).read_text("utf-8")) for name in ("drawer.js", "setup.js", "devices.js", "chat.js")]
        for name, source in texts:
            for number, line in enumerate(source.splitlines(), 1):
                for text in re.findall(r'"((?:[^"\\]|\\.)*)"', line.split("//")[0]):
                    self.assertNotIn("...", text, f"{name}:{number}")
                    self.assertNotRegex(text, r"[\u3040-\u30ff\u4e00-\u9fff）」]:", f"{name}:{number}")

    def test_the_wizard_writes_english_titles_in_sentence_case(self):
        source = (V2 / "setup.js").read_text("utf-8")
        english = source[source.index("\n    en: {"):source.index("\n    ja: {")]
        for words in ("Backend", "Login", "GitHub Sign-in", "Browser\"", "Terminal\"", "Runtime\"", "Identity", "& Install", "& Finish"):
            self.assertNotIn(words, english)

    def test_the_sidebar_is_called_by_one_name(self):
        for path in sorted((V2 / "i18n").glob("*.js")):
            self.assertNotIn("抽屉", path.read_text("utf-8"), path.name)

    def test_the_japanese_footer_keeps_the_time_of_the_last_scan(self):
        # 320 px wide, and cut at the end: the line may be as long as the Chinese one, not longer by a sentence.
        line = i18n.t("vd_line_ok", "ja", hm="00:00")
        self.assertIn("00:00", line)
        self.assertLessEqual(len(line), 23)

    def test_repository_changes_keep_their_number_in_the_narrow_sidebar(self):
        self.assertEqual([i18n.tn("warning_file_count", n, "en") for n in (1, 60)], ["Repo change (1)", "Repo changes (60)"])
        for ns, key in (("mock", "warning_title"), ("preview", "warning_file_count"), ("chat", "warning_files_title")):
            text = (V2 / "i18n" / (ns + ".js")).read_text("utf-8")
            self.assertRegex(text, rf'"{key}": \{{"one": "Repo change \(\{{\w+\}}\)", "other": "Repo changes \(\{{\w+\}}\)"\}}')


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class ConnectionTests(unittest.TestCase):
    def test_a_page_without_a_backend_says_so_in_the_language_of_the_computer(self):
        node(self, r"""
const SAYS = {"zh-CN": "无法连接 Dot Bridge", "en-GB": "Cannot connect to Dot Bridge", "ja-JP": "Dot Bridge に接続できません",
              "fr-FR": "Cannot connect to Dot Bridge"};
for (const file of ["drawer.html", "chat.html", "setup.html"]) for (const [tag, words] of Object.entries(SAYS)) {
  speak(tag);
  const page = openPage(file);          // no window.pywebview: nothing ever answers
  await page.settle();
  assert.equal(document.querySelectorAll(".connect-failed").length, 0);
  page.runTimers();                     // the 12 seconds are over
  await page.settle();
  const said = document.querySelectorAll(".connect-failed");
  assert.equal(said.length, 1, file + " " + tag);
  assert.ok(said[0].textContent.startsWith(words), file + " " + tag + ": " + said[0].textContent);
  assert.equal(said[0].getAttribute("role"), "alert");
  assert.equal(said[0].parentNode, document.body);   // above the card, after it in the page
  assert.equal(document.documentElement.getAttribute("data-connect"), "failed");
  if (file === "drawer.html") {
    const line = $("drawer-status-text").textContent;
    assert.ok(["未连接", "Not connected", "未接続"].includes(line), line);
    assert.ok($("drawer-status-dot").classList.contains("is-red"));
  } else if (file === "chat.html") {
    assert.deepEqual([$("composer-send").disabled, $("composer-input").disabled], [true, true]);
  } else {
    assert.ok(["pane-prefs", "next-btn", "back-btn", "finish-btn", "setup-loading"].every(id => hidden($(id))));
  }
  // The window can be closed all the same: the page asks the window itself (swall/webui.py).
  let closed = 0;
  window.close = () => { closed += 1; };
  for (const id of {"drawer.html": ["drawer-close-btn"], "chat.html": ["close-chat-btn"],
                    "setup.html": ["setup-close-btn", "later-btn"]}[file]) {
    closed = 0;
    assert.ok(!$(id).disabled, id);
    page.fire($(id), "click");
    await page.settle();
    assert.deepEqual([closed, $("toast").textContent], [1, ""], id);
  }
}
""")

    def test_a_backend_that_answers_late_takes_the_notice_back(self):
        node(self, r"""
speak("en-US");
const page = openPage("chat.html");
page.runTimers();
await page.settle();
assert.equal($("composer-send").disabled, true);
window.pywebview = {api: {client_handshake: () => ({ok: true, language: "ja"}), client_chat_target: () => ({ok: true, group: null}),
                          get_state: () => ({ok: true, language: "ja"})}};
window.dispatchEvent({type: "pywebviewready"});
await page.settle();
assert.equal(document.querySelectorAll(".connect-failed").length, 0);
assert.equal(document.documentElement.hasAttribute("data-connect"), false);
assert.deepEqual([$("composer-send").disabled, $("composer-input").disabled, $("composer-send").textContent], [false, false, "送信"]);
""")

    def test_setup_shows_its_frame_in_the_right_language_while_the_first_check_runs(self):
        node(self, r"""
let finish;
speak("en-US");
const page = openPage("setup.html", {api: {
  client_handshake: () => ({ok: true, language: "ja"}),
  client_preferences: () => ({ok: true, language: "ja", languages: [], handoff_options: []}),
  client_setup_status: () => new Promise(resolve => { finish = resolve; })}});
await page.settle();
const seen = visibleTexts();
assert.deepEqual([$("rail-subtitle").textContent, $("rail-theme-label").textContent, document.title],
  ["セットアップ", "テーマ", "Dot Bridge · セットアップ"]);
assert.ok(!seen.some(text => /[导题检设]/.test(text)), seen.join("|"));
assert.ok(!hidden($("setup-loading")) && $("setup-loading").textContent.includes("確認しています"));
assert.ok(["pane-prefs", "next-btn", "back-btn", "finish-btn"].every(id => hidden($(id))));
assert.equal($("later-btn").textContent, "後で行う");
finish({ok: true, ready: false, git: {available: false}, gh: {available: false}, github: {}, identity: {}, cli: [], api: [], options: []});
await page.settle();
assert.ok(hidden($("setup-loading")) && !hidden($("pane-prefs")) && !hidden($("next-btn")));
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class FailedReadTests(unittest.TestCase):
    def test_the_sidebar_does_not_call_unread_lists_empty(self):
        node(self, r"""
const EMPTY = /暂无|还没有|No groups yet|No projects or groups yet|Nothing to review|No starred|まだありません|レビュー待ちはありません|トピックはありません/;
for (const [lang, failed, retry] of [["zh", "未能读取", "重试"], ["en", "Could not load", "Retry"], ["ja", "読み込めませんでした", "再試行"]]) {
  let fail = true;
  const page = openPage("drawer.html", {api: {
    client_handshake: () => ({ok: true, language: lang}), client_chat_target: () => ({ok: true, group: null}),
    drawer_data: () => fail ? {ok: false, error: ""} : {ok: true, language: lang, groups: [], pending: [], starred: [],
      status: {level: "ok", line: ""}}}});
  await page.ready;
  const lists = ["group-nav-list", "pending-nav-list", "starred-nav-list"].map($);
  assert.ok(lists.every(list => list.textContent.includes(failed) && !EMPTY.test(list.textContent)), lang);
  assert.ok($("drawer-status-dot").classList.contains("is-red"));
  assert.ok(!/安全墙正常|Safety wall OK|正常です/.test($("drawer-status-text").textContent));
  assert.equal(document.querySelectorAll(".drawer-sheet.is-open").length, 0);   // not "no groups yet, add one"
  fail = false;
  page.fire(button($("group-nav-list"), retry), "click");
  await page.settle();
  assert.ok(EMPTY.test(lists[1].textContent), lang);
  assert.ok(!$("drawer-status-dot").classList.contains("is-red"));
}
""")

    def test_notices_and_nicknames_that_cannot_be_read_offer_to_try_again(self):
        node(self, r"""
let answer = {ok: false, error: ""}, settings = {ok: false, error: "Settings file not readable"}, asked = 0;
const page = openPage("drawer.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: "o/a"}),
  drawer_data: () => ({ok: true, language: "en", groups: [{group: "o/a", me: "me"}], pending: [], starred: [], status: {}}),
  client_notices: () => { asked++; return answer; }, client_notice_history: () => answer,
  client_letters: () => ({ok: true, members: ["ann"]}),
  get_settings: group => group ? settings : {ok: true, language: "en", options: [], remarks: {}}}});
await page.ready;
page.fire($("drawer-notice-btn"), "click");
await page.settle();
const list = $("notice-recent-list");
assert.equal($("notice-recent-error").textContent, "Could not load notifications");
assert.ok(!list.textContent.includes("No notifications"));
answer = {ok: true, notices: [], unread: 0};
page.fire(button(list, "Retry"), "click");
await page.settle();
assert.ok(list.textContent.includes("No notifications") && hidden($("notice-recent-error")));
page.fire($("notice-close-btn"), "click");
page.fire($("open-remarks-btn"), "click");
await page.settle();
const rows = $("remark-rows");
assert.equal(rows.querySelector(".sheet-error").textContent, "Settings file not readable");
assert.equal($("save-remark-btn").disabled, true);       // nothing to save over what was not read
settings = {ok: true, remarks: {ann: "Annie"}};
page.fire(button(rows, "Retry"), "click");
await page.settle();
assert.equal(rows.querySelector("input").value, "Annie");
assert.equal($("save-remark-btn").disabled, false);
""")

    def test_leaving_a_group_whose_details_cannot_be_read_offers_to_try_again(self):
        node(self, r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=en", hash: ""});
await page.ready;
const D = window.DotBridgeData, read = D.leaveGroupPreview;
D.leaveGroupPreview = () => Promise.resolve({ok: false, error: ""});
page.fire(document.querySelector(".group-more-btn"), "click");
page.fire(document.querySelector("#group-context-menu .is-danger"), "click");
await page.settle();
assert.ok(!hidden($("leave-group-error")) && hidden($("confirm-leave-group-btn")));
assert.ok(!hidden($("retry-leave-group-btn")));
D.leaveGroupPreview = read;
page.fire($("retry-leave-group-btn"), "click");
await page.settle();
assert.ok(hidden($("retry-leave-group-btn")) && hidden($("leave-group-error")));
assert.ok(!hidden($("confirm-leave-group-btn")) && !$("confirm-leave-group-btn").disabled);
""")

    def test_a_group_chat_and_a_device_chat_that_cannot_be_read(self):
        node(self, r"""
let chat = {ok: false, error: "Group copy not readable"};
let page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: "o/a", chat_open: true}),
  chat_data: () => chat, get_state: () => ({ok: true, language: "en"})}});
await page.ready;
const feed = $("chat-feed");
assert.ok(feed.textContent.includes("Group copy not readable") && !feed.textContent.includes("No messages yet"));
chat = {ok: true, group: "o/a", me: "me", members: ["me"], messages: []};
page.fire(button(feed, "Retry"), "click");
await page.settle();
assert.ok(feed.textContent.includes("No messages yet"));

let messages = {ok: false};
page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, device: "b", chat_open: true}),
  client_preferences: () => ({ok: true, language: "en"}), client_theme: () => "light",
  client_devices_status: () => ({ok: true, status: "active", me: "a", devices: [{id: "a", local: true}, {id: "b", name: "Desk", system: "Darwin"}]}),
  client_devices_messages: () => messages}});
await page.ready;
const device = $("chat-feed");
assert.ok(device.textContent.includes("Could not load the messages.") && !device.textContent.includes("Start messaging"));
assert.ok($("device-chat-sub").textContent.includes("macOS"));
DotBridgeI18n.setLang("ja");                             // our own sentence follows the language
assert.ok(device.textContent.includes("メッセージを読み込めませんでした"));
messages = {ok: true, messages: []};
page.fire(button(device, "再試行"), "click");
await page.settle();
assert.ok(device.textContent.includes("「Desk」とメッセージを開始"));
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class SetupPreferenceTests(unittest.TestCase):
    WIZARD = r"""
const calls = [];
let answer = () => ({ok: true});
// The one TargetView; saved through set_handoff_default, recorded in calls like the other preferences.
const view = saved => ({options: [{id: "codex-cli", label: "Codex CLI", kind: "cli"}, {id: "claude-cli", label: "Claude Code CLI", kind: "cli"},
                                  {id: "file", label: "Just open the handoff folder", kind: "file"},
                                  {id: "clipboard", label: "Copy the handoff prompt", kind: "clipboard"}],
                        default: saved, default_missing: null, suggested: "codex-cli"});
let prefs = {ok: true, language: "en", languages: [], default_workdir: null, handoff_targets: view(null)};
let left = 0;
const page = openPage("setup.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_preferences: () => prefs,
  client_setup_status: () => ({ok: true, ready: false, git: {available: true}, gh: {available: true}, github: {},
                               identity: {}, cli: [], api: [], options: []}),
  client_set_preferences: values => { calls.push(values); return answer(values); },
  set_handoff_default: id => { calls.push({handoff_target: id}); return Object.assign({targets: view(id)}, answer({handoff_target: id})); },
  setup_later: () => { left++; return {ok: true}; }}});
await page.settle();
const chip = at => $("pref-handoff-list").children[at];
const type = value => { const i = $("pref-workdir-input"); i.focus(); i.value = value; page.fire(i, "input"); };
const leave = () => { $("pref-workdir-input").blur(); page.fire($("pref-workdir-input"), "change"); };
const shown = id => hidden($(id)) ? "" : $(id).textContent;
"""

    def test_a_choice_is_saved_when_it_is_made(self):
        node(self, self.WIZARD + r"""
assert.equal($("pref-save-btn"), null);
prefs = Object.assign({}, prefs, {handoff_targets: view("codex-cli")});
const first = chip(0);
first.focus();
page.fire(first, "click");
assert.equal(chip(0), first);                                  // the same button, and the keyboard is still on it
assert.deepEqual([first.getAttribute("aria-checked"), document.activeElement], ["true", first]);
await page.settle();
assert.deepEqual(calls, [{handoff_target: "codex-cli"}]);      // only what was chosen
type("/work/demo");
await page.settle();
assert.equal(calls.length, 1);                                 // not at every key
prefs = Object.assign({}, prefs, {default_workdir: "/work/demo"});
leave();
await page.settle();
page.fire($("pref-workdir-input"), "keydown", {key: "Enter"}); // saved already: nothing more to send
await page.settle();
assert.deepEqual(calls.slice(1), [{default_workdir: "/work/demo"}]);
prefs = Object.assign({}, prefs, {default_workdir: null});
page.fire($("pref-workdir-clear-btn"), "click");
await page.settle();
assert.deepEqual(calls.slice(2), [{default_workdir: null}]);
// Every choice is on screen by itself: nothing says that it was saved.
assert.ok(!visibleTexts("").some(text => /saved|saving|recommended/i.test(text)), visibleTexts("").join("|"));
""")

    def test_the_saved_target_is_named_as_in_the_sidebar_and_a_lost_one_is_never_replaced(self):
        node(self, self.WIZARD + r"""
const words = () => [$("pref-handoff-label").textContent, $("pref-handoff-hint").textContent,
                     [...$("pref-handoff-list").children].map(el => el.textContent.trim())];
assert.deepEqual(words(), ["Hand off by default to",
  "Pick one and handoffs go straight there. With “Ask each time”, a dialog lets you choose every time. You can change this later in the sidebar and the chat window.",
  ["Codex CLI", "Claude Code CLI", "Just open the handoff folder", "Copy the handoff prompt", "Ask each time"]]);
// Nothing saved: "Ask each time" is the chosen one, and no target is.
const picked = () => [...$("pref-handoff-list").children].filter(el => el.getAttribute("aria-checked") === "true").map(el => el.textContent.trim());
assert.deepEqual(picked(), [DotBridgeI18n.T("shell.handoff_ask")]);
assert.equal($("pref-handoff-label").textContent, DotBridgeI18n.T("shell.settings_handoff_label"));
// Saved, then gone from this device: said so, chosen and greyed, not taken for the suggestion.
await page.settle();
prefs = Object.assign({}, prefs, {handoff_targets: Object.assign(view(null), {default_missing: "agy-cli",
                                                                             default_missing_label: "Antigravity CLI"})});
const second = openPage("setup.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_preferences: () => prefs,
  client_setup_status: () => ({ok: true, ready: false, git: {available: true}, gh: {available: true}, github: {},
                               identity: {}, cli: [], api: [], options: []}),
  set_handoff_default: id => {
    calls.push({handoff_target: id});
    prefs = Object.assign({}, prefs, {handoff_targets: view(id)});   // saved: the lost one is no longer the saved one
    return {ok: true, targets: view(id)};
  }}});
await second.settle(60);
const list = () => [...$("pref-handoff-list").children];
const gone = list()[list().length - 1];
assert.equal(gone.textContent.trim(), "Antigravity CLI (no longer on this device)");
assert.deepEqual([gone.disabled, gone.getAttribute("aria-checked")], [true, "true"]);
assert.equal(list().filter(el => el.getAttribute("aria-checked") === "true").length, 1);
const count = list().length;
second.fire(list()[0], "click");
await second.settle();
assert.deepEqual(calls, [{handoff_target: "codex-cli"}]);
assert.equal(list().length, count);                            // the greyed one stays: nothing moves
assert.equal(list()[count - 1].getAttribute("aria-checked"), "false");
""")

    def test_a_refused_folder_keeps_the_input_and_says_why_beside_it(self):
        node(self, self.WIZARD + r"""
answer = values => "default_workdir" in values ? {ok: false, error: "Not a folder"} : {ok: true};
type("nowhere");
leave();
await page.settle();
assert.ok(shown("pref-workdir-error").startsWith("Not a folder"));
assert.equal(shown("pref-handoff-error"), "");
assert.equal($("pref-workdir-input").value, "nowhere");
page.fire($("next-btn"), "click");                             // Next tries once more, and stays
await page.settle();
assert.equal(calls.length, 2);
assert.ok(!hidden($("pane-prefs")));
page.fire(chip(1), "click");                                   // another choice is saved all the same
await page.settle();
assert.deepEqual(calls.slice(2), [{handoff_target: "claude-cli"}]);
assert.ok(shown("pref-workdir-error").startsWith("Not a folder"));
type("/work/demo");
assert.equal(shown("pref-workdir-error"), "");
answer = () => ({ok: true});
leave();
page.fire($("next-btn"), "click");                             // the click that left the field
await page.settle();
assert.deepEqual(calls.slice(3), [{default_workdir: "/work/demo"}]);
assert.ok(hidden($("pane-prefs")) && !hidden($("pane-tools")));
""")

    def test_saves_go_out_one_after_another_and_leaving_waits_for_them(self):
        node(self, self.WIZARD + r"""
const open = [];
answer = () => new Promise(resolve => open.push(resolve));
type("/work/one");
leave();
await page.settle();
assert.equal($("later-btn").disabled, false);                  // the press that left the field may be on it
page.fire(chip(0), "click");
page.fire($("later-btn"), "click");
await page.settle();
assert.equal(calls.length, 1);                                 // the backend takes one write at a time
assert.equal(left, 0);
type("/work/two");                                             // changed again while the first is out
open.shift()({ok: true});
await page.settle();
assert.equal($("pref-workdir-input").value, "/work/two");      // the answer was about the old folder
while (open.length) { open.shift()({ok: true}); await page.settle(); }
assert.deepEqual(calls, [{default_workdir: "/work/one"}, {handoff_target: "codex-cli"}, {default_workdir: "/work/two"}]);
assert.equal(left, 1);
""")

    def test_later_waits_for_a_language_that_is_not_saved_yet(self):
        # The language is saved at once, but after what is on its way already: here the preferences being read again
        # after the handoff target was saved.
        node(self, self.WIZARD.replace("languages: []", 'languages: [{id: "zh", label: "中文"}, {id: "en", label: "English"}]')
             .replace("client_preferences: () => prefs", "client_preferences: () => hold || prefs")
             .replace("const calls = [];", "const calls = []; let hold = null;") + r"""
const chinese = () => $("pref-lang-grid").children[0];
let read;
hold = new Promise(resolve => { read = () => { hold = null; resolve(prefs); }; });
page.fire(chip(0), "click");
await page.settle();
page.fire(chinese(), "click");
page.fire($("later-btn"), "click");
await page.settle();
page.fire($("pref-lang-grid").children[1], "click");           // and changed again while the window waits to close
await page.settle();
assert.deepEqual([calls, left], [[{handoff_target: "codex-cli"}], 0]);
let done;
answer = values => values.language === "en" ? new Promise(resolve => { done = () => resolve({ok: true}); }) : {ok: true};
read();
await page.settle();
assert.deepEqual([calls.slice(1), left], [[{language: "zh"}, {language: "en"}], 0]);
done();
await page.settle();
assert.equal(left, 1);
""")

    def test_a_refused_language_keeps_the_window_once(self):
        node(self, self.WIZARD.replace("languages: []", 'languages: [{id: "zh", label: "中文"}, {id: "en", label: "English"}]') + r"""
let refuse;
answer = values => "language" in values ? new Promise(resolve => { refuse = () => resolve({ok: false, error: "Settings are locked"}); }) : {ok: true};
page.fire($("pref-lang-grid").children[0], "click");
page.fire($("later-btn"), "click");
await page.settle();
assert.equal(left, 0);
refuse();
await page.settle();
assert.equal(left, 0);                                         // the reason can be read
assert.equal($("toast").textContent, "Settings are locked");
assert.equal($("later-btn").disabled, false);
page.fire($("later-btn"), "click");
await page.settle();
assert.equal(left, 1);
""")

    def test_a_save_does_not_draw_the_lists_anew(self):
        # Leaving the folder field is the press on the next button: what is drawn anew before the mouse button comes
        # up loses the click.
        node(self, self.WIZARD + r"""
const parts = () => [chip(0), $("setup-step-list").children[1], $("pref-lang-grid").children[0]];
const before = parts();
type("/work/demo");
leave();
await page.settle();
assert.ok(parts().every((el, at) => el === before[at]));
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class SetupCheckTests(unittest.TestCase):
    def test_a_failed_check_claims_nothing_about_the_tools_or_the_account(self):
        node(self, r"""
for (const [lang, unknown, wrong] of [["zh", "未检测", /未安装|不支持自动下载|未登录|未就绪/], ["en", "Not checked", /Not installed|not supported|Not signed in/],
                                      ["ja", "未確認", /未インストール|未対応|未ログイン/]]) {
  const page = openPage("setup.html", {api: {
    client_handshake: () => ({ok: true, language: lang}), client_preferences: () => ({ok: true, language: lang, languages: []}),
    client_setup_status: () => ({ok: false, error: "x"})}});
  await page.settle();
  for (const step of [1, 2, 4]) {
    page.fire($("setup-step-list").children[step].querySelector("button"), "click");
    await page.settle();
    const texts = visibleTexts("#toast, #setup-rail, #setup-footer").join("|");
    assert.ok(texts.includes(unknown), lang + step + texts);
    assert.ok(!wrong.test(texts), lang + step + texts);
  }
}
""")

    def test_a_program_that_is_there_but_too_old_is_not_called_missing(self):
        with unittest.mock.patch.object(runtime.toolrun, "Tools") as tools, \
                unittest.mock.patch.object(runtime, "package", return_value=None), \
                unittest.mock.patch.object(runtime, "version", side_effect=runtime.SetupError("gh 无法运行或版本太旧")):
            tools.return_value.path.return_value = str(Path("gh").resolve())
            row = runtime.detect(Path.cwd(), {}, "gh")
        self.assertEqual((row["available"], row.get("found"), row["error"]), (False, True, "gh 无法运行或版本太旧"))
        with unittest.mock.patch.object(runtime.toolrun, "Tools") as tools, \
                unittest.mock.patch.object(runtime, "package", return_value=None):
            tools.return_value.path.side_effect = FileNotFoundError("gh")
            self.assertNotIn("found", runtime.detect(Path.cwd(), {}, "gh"))
        node(self, r"""
const page = openPage("setup.html", {search: "?preview=1&lang=en&state=old-gh&step=tools", hash: ""});
await page.settle();
const cards = $("tools-cards-root").children;
assert.ok(cards[1].textContent.includes("Not usable") && cards[1].textContent.includes("gh cannot run or is too old."));
assert.ok(!cards[1].textContent.includes("Not installed"));
// One line of facts in each card: the reason, under the second one's, is on screen without scrolling.
assert.ok([...cards].every(card => card.querySelector(".setup-meta-grid").classList.contains("setup-meta-grid--row")));
""")


    def test_a_cancelled_install_is_not_shown_as_an_error_and_sources_have_names(self):
        node(self, r"""
const page = openPage("setup.html", {search: "?preview=1&lang=en&state=missing&step=tools", hash: ""});
await page.settle();
const card = $("tools-cards-root").children[0];
assert.ok(card.textContent.includes("Git for Windows"));        // not the id in the manifest
assert.ok(!card.textContent.includes("mingit"));
let end = {ok: false, done: true, phase: "cancelled"};
window.DotBridgeData.setupInstall = () => Promise.resolve({ok: true, job: "j", phase: "starting"});
window.DotBridgeData.setupInstallPoll = (job, cancel) =>
  Promise.resolve(cancel ? end : {ok: true, done: false, phase: "download", received: 1, total: 2});
const install = async () => {
  page.fire(button(card, "Install"), "click");
  page.fire($("setup-dialog-confirm"), "click");
  await page.settle();
  page.fire(button(card, "Cancel"), "click");
  await page.settle();
};
const box = text => card.querySelectorAll(".setup-callout").find(el => el.textContent.startsWith(text) && !hidden(el));
const before = visibleTexts("#setup-dialog-backdrop");
await install();
assert.deepEqual(visibleTexts("#setup-dialog-backdrop"), before);   // the card is as it was, and that says it
end = {ok: false, done: true, phase: "failed", error: "Disk full"};
await install();
assert.ok(box("Disk full").classList.contains("setup-callout--danger"));
""")

    def test_next_says_why_it_is_off_and_only_the_pressed_button_changes(self):
        node(self, r"""
const page = openPage("setup.html", {search: "?preview=1&lang=en&state=missing&step=ai", hash: ""});
await page.settle();
assert.equal($("next-btn").disabled, true);
assert.equal($("footer-note").textContent, "Choose a default AI, or skip for now");
page.fire($("ai-mode-api-btn"), "click");
await page.settle();
const fill = (id, value) => { $(id).value = value; page.fire($(id), "input"); };
fill("ai-api-model-input", "demo-model");
fill("ai-api-key-input", "sk-demo-1234567890");
let answer;
window.DotBridgeData.apiTest = () => new Promise(resolve => { answer = resolve; });
page.fire($("ai-api-test-btn"), "click");
page.fire($("setup-dialog-confirm"), "click");
await page.settle();
assert.deepEqual([$("ai-api-test-btn").textContent, $("ai-api-save-btn").textContent], ["Testing…", "Save"]);
answer({ok: true});
await page.settle();
assert.equal($("ai-api-test-btn").textContent, "Test connection");
page.fire($("ai-api-save-btn"), "click");
page.fire($("setup-dialog-confirm"), "click");
await page.settle();
assert.equal($("ai-api-saved-pill").textContent, "Saved");   // once, beside the name of the key
assert.deepEqual([$("ai-api-feedback").textContent, $("toast").textContent, $("ai-api-key-input").value], ["", "", ""]);
page.fire($("ai-skip-btn"), "click");
page.fire($("setup-dialog-confirm"), "click");
await page.settle();
assert.deepEqual([$("next-btn").disabled, $("footer-note").textContent], [false, ""]);
""")

    def test_a_request_that_never_connected_is_not_called_disconnected(self):
        node(self, r"""
for (const [status, words] of [["rejected", "Not connected"], ["expired", "Not connected"], ["removed", "Disconnected"]]) {
  const page = openPage("setup.html", {search: "?preview=1&lang=en&state=logged-in&step=github&devices=" + status, hash: ""});
  await page.settle();
  assert.equal($("gh-devices-pill").textContent, words, status);
}
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class ChatTests(unittest.TestCase):
    def test_send_can_be_tried_again_when_the_request_itself_fails(self):
        node(self, r"""
const page = openPage("chat.html", {search: "?preview=1&lang=en", hash: ""});
await page.ready;
let fail;
window.DotBridgeData.composeSend = () => new Promise((_, reject) => { fail = reject; });
$("composer-input").value = "hello";
page.fire($("composer-send"), "click");
await page.settle();
page.fire($("send-confirm-btn"), "click");
await page.settle();
assert.equal($("composer-send").disabled, true);
fail(new Error("the window is closing"));
await page.settle();
assert.deepEqual([$("composer-send").disabled, $("composer-send").textContent, $("composer-input").value], [false, "Send", "hello"]);
""")

    def test_the_summary_before_sending_says_once_that_it_is_a_reply(self):
        node(self, r"""
for (const [lang, word] of [["zh", "回复"], ["en", "Reply"], ["ja", "返信"]]) {
  const page = openPage("chat.html", {search: "?preview=1&lang=" + lang, hash: ""});
  await page.ready;
  $("composer-input").value = "hello";                           // the preview opens a letter: a reply to it
  page.fire($("composer-send"), "click");
  await page.settle();
  assert.equal($("send-confirm-meta").textContent.split(word).length - 1, 1, $("send-confirm-meta").textContent);
}
""")

    def test_send_waits_for_the_answer_and_the_confirmation_takes_the_composers_place(self):
        node(self, r"""
let sent, sends = 0;
const page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: "o/a", chat_open: true}),
  chat_data: () => ({ok: true, group: "o/a", me: "me", members: ["me", "ann", "bob"], messages: []}),
  get_state: () => ({ok: true, language: "en"}),
  client_compose_preview: () => ({ok: true, filename: "f", sha256: "s", text: "letter", warnings: []}),
  client_compose_send: () => { sends++; return new Promise(resolve => { sent = resolve; }); }}});
await page.ready;
$("composer-input").value = "hello";
page.fire($("composer-send"), "click");
await page.settle();
assert.ok($("composer").classList.contains("is-confirming"));
assert.equal(document.activeElement, $("send-confirm"));        // not a button: a stray Enter sends nothing
page.fire($("send-confirm-btn"), "click");
assert.ok(!$("composer").classList.contains("is-confirming"));
assert.deepEqual([$("composer-send").disabled, $("composer-send").textContent], [true, "Send"]);
await page.settle();
page.fire($("composer-send"), "click");
await page.settle();
assert.ok($("send-confirm").classList.contains("is-hidden-el"));   // no second confirmation of the same text
sent({ok: false, error: "Offline"});
await page.settle();
assert.equal(sends, 1);
assert.deepEqual([$("composer-send").disabled, $("composer-send").textContent, $("composer-input").value], [false, "Send", "hello"]);
""")

    def test_the_folder_note_is_headed_in_the_language_of_the_page(self):
        # device_mail.project writes the heading into the text to check; the confirmation stays bound to that text.
        node(self, r"""
const HEADING = "工作目录说明（不授予访问权限）";
for (const [lang, heading, read] of [["en", "Working folder note (does not grant access)", "Mark as read"],
                                     ["ja", "作業フォルダー説明（アクセス権限は付与されません）", "既読にする"], ["zh", HEADING, "标为已读"]]) {
  for (const note of ["果园项目", "a\r\nb"]) {
    const confirmed = [];
    const body = "整理下一步计划\n" + HEADING + "\n这是正文";         // the words may stand in the letter itself
    const raw = "Desk → Notebook\n\n" + body + "\n\n" + HEADING + "\n" + note.replace("\r\n", "\n");
    const page = openPage("chat.html", {api: {
      client_handshake: () => ({ok: true, language: lang}), client_chat_target: () => ({ok: true, device: "b", chat_open: true}),
      client_preferences: () => ({ok: true, language: lang}), client_theme: () => "light",
      client_devices_status: () => ({ok: true, status: "active", me: "a", devices: [{id: "a", local: true}, {id: "b", name: "Desk"}]}),
      client_devices_messages: () => ({ok: true, messages: [{id: "m", from: "b", to: "a", at: "2032-04-11T10:00:00Z", body: body,
        task: true, directory: note, delivery: "published", handoff_ready: true}]}),
      client_devices_preview: () => ({ok: true, raw: raw, preview_hash: "h"}),
      client_devices_confirm: (...args) => { confirmed.push(args); return {ok: true}; }}});
    await page.ready;
    page.fire(button($("chat-feed"), read), "click");
    await page.settle();
    const pre = document.querySelector(".device-raw-pre").textContent;
    assert.equal(pre, "Desk → Notebook\n\n" + body + "\n\n" + heading + "\n" + note.replace("\r\n", "\n"));
    page.fire(document.querySelector(".device-modal-confirm"), "click");
    await page.settle();
    assert.equal(confirmed[0][2], "h");
  }
}
""")

    def test_a_device_message_handed_off_says_where_it_went(self):
        # As on a letter's card: the last record and its handoff file under the buttons, the line kept while empty.
        node(self, r"""
const opened = [];
const message = (id, extra) => Object.assign({id, from: "b", to: "a", at: "2032-04-11T10:00:00Z", body: "Body " + id,
  task: false, directory: "", delivery: "published", handoff_ready: true}, extra);
const page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, device: "b", chat_open: true}),
  client_preferences: () => ({ok: true, language: "en"}), client_theme: () => "light",
  client_devices_status: () => ({ok: true, status: "active", me: "a", devices: [{id: "a", local: true}, {id: "b", name: "Desk"}]}),
  client_devices_messages: () => ({ok: true, messages: [
    message("m1", {handoffs: [{id: "r1", at: 1767315600, target: "codex-cli", label: "Codex CLI", mode: "new",
                               outcome: "started", code: null, note: true}]}),
    message("m2"), message("m3", {handoff_ready: false, read: true})]}),
  client_open_handoff_note: id => { opened.push(id); return {ok: true}; }}});
await page.ready;
await page.settle();
const lines = [...document.querySelectorAll(".device-msg-card")].map(card => {
  const line = card.querySelector(".msg-handoff");
  return line ? line.querySelector(".msg-handoff-text").textContent.split(" · ")[0] : null;
});
assert.deepEqual(lines, ["Handed off to Codex CLI", "", null]);
page.fire(document.querySelector(".device-msg-card .msg-handoff-note"), "click");
await page.settle();
assert.deepEqual(opened, ["r1"]);
""")

    def test_a_device_card_can_be_continued_again_and_an_api_only_advises(self):
        # Continuing is not reading: the card keeps "Continue again…" and its own "Mark as read"; its dialog is the
        # target picker of every handoff, where an API says what it is sent and to which host, and uses no folder.
        node(self, r"""
const calls = [];
const card = {repo: "example-org/orchard", branch: "main", commit: "c".repeat(40), from_ai: "AI",
              done: ["Sorted the pears"], unfinished: [], next: ["Check the tests"], notes: []};
const record = {id: "r1", at: 1767315600, target: "codex", label: "Codex", mode: "new", outcome: "prefilled",
                code: null, note: true};
const message = (id, extra) => Object.assign({id, from: "b", to: "a", at: "2032-04-11T10:00:00Z", seq: 1, body: "", card,
  delivery: "published", read: false, handoff_ready: true, chain: [], card_state: "pending"}, extra);
let advised = false;
const view = {options: [{id: "codex", label: "Codex", kind: "app", folder: "yes", modes: ["new"]},
                        {id: "file", label: "Just open the handoff folder", kind: "file", folder: "no", modes: ["folder"]},
                        {id: "api-openai", label: "OpenAI API", kind: "api", folder: "no", modes: ["advice"],
                         host: "api.example.invalid"}],
              default: null, default_missing: null, default_missing_label: null, suggested: "codex"};
const page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, device: "b", chat_open: true}),
  client_preferences: () => ({ok: true, language: "en"}), client_theme: () => "light",
  client_devices_status: () => ({ok: true, status: "active", me: "a", devices: [{id: "a", local: true}, {id: "b", name: "Desk"}]}),
  client_devices_messages: () => ({ok: true, messages: [
    message("c1", {card_state: "continued", continued_by: "codex", continued_at: "2032-04-11T11:00:00Z", read: true,
                   handoffs: advised ? [record, Object.assign({}, record, {id: "r2", target: "api-openai",
                     label: "OpenAI API", mode: "advice", outcome: "advised"})] : [record]}),
    message("c2", {seq: 2})]}),
  client_device_card_continue_options: id => ({ok: true, targets: view, workspace: "/demo/orchard"}),
  client_device_card_continue: (id, target, workspace, hash, confirmed) => {
    calls.push([id, target, workspace, hash, confirmed]);
    if (!hash) return {ok: true, preview_hash: "h", target, workspace, host: target === "api-openai" ? "api.example.invalid" : undefined,
                       card, raw: "Desk → Here"};
    advised = true;
    return {ok: true, outcome: "advised", response: "Check the headers first.", queued: false, launched: false};
  }}});
await page.ready;
await page.settle();
const cards = () => [...document.querySelectorAll(".device-handoff-card")];
const buttons = c => [...c.querySelectorAll(".device-hc-actions button")].map(b => b.textContent);
assert.deepEqual(buttons(cards()[0]), ["Continue again…"]);
assert.deepEqual(buttons(cards()[1]), ["Continue…", "Mark as read"]);
assert.equal(cards()[0].querySelector(".msg-handoff-text").textContent.split(" · ")[0], "Handed off to Codex");
assert.equal(cards()[1].querySelector(".msg-handoff-text").textContent, "");     // kept, empty: nothing moves
page.fire(cards()[0].querySelector(".device-handoff-btn"), "click");
await page.settle();
const dialog = () => document.querySelector(".device-modal");
const select = dialog().querySelector(".device-handoff-select");
assert.deepEqual([...select.options].map(o => o.value), ["", "codex", "file", "api-openai"]);
assert.equal(select.value, "codex");                     // where it went last
const ws = dialog().querySelector(".device-hc-ws-input");
assert.equal(ws.disabled, false);
select.value = "api-openai";
page.fire(select, "change");
await page.settle();
const hint = dialog().querySelector(".handoff-target-hint").textContent;
assert.ok(hint.includes("api.example.invalid") && hint.includes("checks out nothing"), hint);
assert.equal(ws.disabled, true);                         // kept in place, unused: nothing is checked out
page.fire(dialog().querySelector(".device-hc-preview-btn"), "click");
await page.settle();
assert.deepEqual(calls[0], ["c1", "api-openai", null, null, false]);
const summary = dialog().querySelector(".device-hc-preview-summary").textContent;
assert.ok(summary.includes("api.example.invalid") && summary.includes("without the handoff file, local paths"), summary);
page.fire(dialog().querySelector(".device-modal-confirm"), "click");
await page.settle();
assert.deepEqual(calls[1], ["c1", "api-openai", null, "h", true]);
assert.ok(dialog().textContent.includes("Check the headers first."));
const line = cards()[0].querySelector(".msg-handoff");
assert.equal(line.querySelector(".msg-handoff-text").textContent.split(" · ")[0], "Asked OpenAI API for advice");
assert.equal(line.querySelector(".msg-handoff-note").textContent, "Open answer");
""")

    def test_a_card_reopened_after_advice_preselects_the_ai_and_its_badge_names_what_continued_it(self):
        # Reopening the dialog of a card an API last advised on preselects the AI that continued it, never the API
        # (a quick preview and confirm would send the message out again). The badge names the record's AI; the
        # handoff folder and the clipboard name none.
        node(self, r"""
const card = {repo: "example-org/orchard", branch: "main", commit: "c".repeat(40), from_ai: "AI",
              done: ["Sorted the pears"], unfinished: [], next: ["Check the tests"], notes: []};
const record = (id, target, label, outcome) => ({id, at: 1767315600, target, label, mode: "new", outcome, code: null,
                                                 note: true});
const message = (id, seq, continued_by, handoffs) => ({id, from: "b", to: "a", at: "2032-04-11T10:00:00Z", seq,
  body: "", card, delivery: "published", read: false, handoff_ready: true, chain: [], card_state: "continued",
  continued_by, continued_at: "2032-04-11T11:00:00Z", handoffs});
const view = {options: [{id: "codex", label: "Codex", kind: "app", folder: "yes", modes: ["new"]},
                        {id: "claude-cli", label: "Claude Code CLI", kind: "cli", folder: "yes", modes: ["new"]},
                        {id: "file", label: "Just open the handoff folder", kind: "file", folder: "no", modes: ["folder"]},
                        {id: "api-openai", label: "OpenAI API", kind: "api", folder: "no", modes: ["advice"],
                         host: "api.example.invalid"}],
              default: null, default_missing: null, default_missing_label: null, suggested: "file"};
const page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, device: "b", chat_open: true}),
  client_preferences: () => ({ok: true, language: "en"}), client_theme: () => "light",
  client_devices_status: () => ({ok: true, status: "active", me: "a", devices: [{id: "a", local: true}, {id: "b", name: "Desk"}]}),
  client_devices_messages: () => ({ok: true, messages: [
    message("c1", 1, "codex", [record("r1", "codex", "Codex", "prefilled"),
                               record("r2", "api-openai", "OpenAI API", "advised")]),
    message("c2", 2, "claude-cli", [record("r3", "claude-cli", "Claude Code CLI", "started")]),
    message("c3", 3, "file", [record("r4", "file", "Just open the handoff folder", "folder")])]}),
  client_device_card_continue_options: id => ({ok: true, targets: view, workspace: "/demo/orchard"})}});
await page.ready;
await page.settle();
const cards = [...document.querySelectorAll(".device-handoff-card")];
const badge = c => c.querySelector(".device-hc-badge").textContent.split(" · ");
assert.equal(badge(cards[0]).slice(-1)[0], "Codex");
assert.equal(badge(cards[1]).slice(-1)[0], "Claude Code CLI");
assert.equal(badge(cards[2]).length, 2);                    // "Continued · time": no "Manual"
assert.ok(!cards[2].querySelector(".device-hc-badge").textContent.includes("Manual"));
page.fire(cards[0].querySelector(".device-handoff-btn"), "click");
await page.settle();
assert.equal(document.querySelector(".device-modal .device-handoff-select").value, "codex");
""")

    def test_a_device_read_receipt_is_taken_back_in_its_undo_window_in_a_letters_words(self):
        node(self, r"""
for (const [lang, undo, syncing, read] of [["en", "Read · Undo (10s)", "Read · Syncing", "Mark as read"],
                                           ["zh", "已读 · 撤销（10 秒）", "已读 · 同步中", "标为已读"],
                                           ["ja", "既読 · 元に戻す（10 秒）", "既読 · 同期中", "既読にする"]]) {
  const cancels = [];
  let receipt = {receipt: "pending", outbox_id: "job1", undo_until: Date.now() / 1000 + 9.5, attempts: 0};
  const page = openPage("chat.html", {api: {
    client_handshake: () => ({ok: true, language: lang}), client_chat_target: () => ({ok: true, device: "b", chat_open: true}),
    client_preferences: () => ({ok: true, language: lang}), client_theme: () => "light",
    client_devices_status: () => ({ok: true, status: "active", me: "a", devices: [{id: "a", local: true}, {id: "b", name: "Desk"}]}),
    client_devices_messages: () => ({ok: true, messages: [Object.assign({id: "m", from: "b", to: "a", at: "2032-04-11T10:00:00Z",
      body: "Hello", task: false, directory: "", delivery: "published", read: false, handoff_ready: false}, receipt)]}),
    client_cancel_outbox: ids => {
      cancels.push(ids);
      receipt = {};
      return {ok: true, results: [{id: ids[0], outcome: "cancelled", kind: "device", message: "m"}], groups: []};
    }}});
  await page.ready;
  await page.settle();
  // The group chat's own words for a letter's receipt (chat.read_undo), counting down in place.
  const pill = document.querySelector(".device-msg-card [data-device-undo-until]");
  assert.equal(pill.textContent, undo, lang);
  assert.equal(pill.textContent, DotBridgeI18n.T("chat.read_undo", {n: 10}));
  assert.ok(!button($("chat-feed"), read), lang);
  page.fire(pill, "click");
  await page.settle();
  assert.deepEqual(cancels, [["job1"]]);
  assert.ok(!document.querySelector("[data-device-undo-until]"), lang);
  assert.ok(button($("chat-feed"), read), lang);                      // unread again: it can be marked again
  // Its window over (or never one, from an older version): syncing, nothing to take back.
  receipt = {receipt: "pending", outbox_id: "job2", undo_until: Date.now() / 1000 - 1, attempts: 0};
  await window.DotBridgeV2.refresh({groups: [], kinds: ["devices"]});
  await page.settle();
  assert.ok(!document.querySelector("[data-device-undo-until]"), lang);
  assert.equal(document.querySelector(".device-msg-card .device-delivery-pill--pending").textContent, syncing);
}
""")

    def test_a_device_read_receipts_countdown_ends_in_syncing_by_itself(self):
        # Only time passes, the backend says the same: the page's own ticker counts down in place, and once the
        # window is over it fetches the conversation again. A busy answer leaves the button there, usable.
        node(self, r"""
for (const [lang, ten, six, syncing] of [["en", "Read · Undo (10s)", "Read · Undo (6s)", "Read · Syncing"],
                                         ["zh", "已读 · 撤销（10 秒）", "已读 · 撤销（6 秒）", "已读 · 同步中"],
                                         ["ja", "既読 · 元に戻す（10 秒）", "既読 · 元に戻す（6 秒）", "既読 · 同期中"]]) {
  let msgs = 0;
  let receipt = {};
  const cancels = [];
  const page = openPage("chat.html", {api: {
    client_handshake: () => ({ok: true, language: lang}), client_chat_target: () => ({ok: true, device: "b", chat_open: true}),
    client_preferences: () => ({ok: true, language: lang}), client_theme: () => "light",
    client_devices_status: () => ({ok: true, status: "active", me: "a", devices: [{id: "a", local: true}, {id: "b", name: "Desk"}]}),
    client_devices_messages: () => {
      msgs += 1;
      return {ok: true, messages: [Object.assign({id: "m", from: "b", to: "a", at: "2032-04-11T10:00:00Z", body: "Hello",
        task: false, directory: "", delivery: "published", read: false, handoff_ready: false}, receipt)]};
    },
    client_cancel_outbox: ids => {
      cancels.push(ids);
      return {ok: false, code: "busy", error: "BUSY", results: [{id: ids[0], outcome: "busy", kind: "device"}], groups: []};
    }}});
  await page.ready;
  await page.settle();
  const ticks = [];
  globalThis.setInterval = (fn, ms) => { ticks.push([fn, ms]); return 4242; };
  const real = Date.now;
  const base = real();
  Date.now = () => base;
  receipt = {receipt: "pending", outbox_id: "job1", undo_until: base / 1000 + 9.5, attempts: 0};
  await window.DotBridgeV2.refresh({groups: [], kinds: ["devices"]});
  await page.settle();
  let pill = document.querySelector(".device-msg-card [data-device-undo-until]");
  assert.equal(pill.textContent, ten, lang);
  assert.deepEqual(ticks.map(t => t[1]), [250], lang);
  page.fire(pill, "click");                                 // busy: nothing taken back
  await page.settle();
  assert.deepEqual(cancels, [["job1"]], lang);
  pill = document.querySelector(".device-msg-card [data-device-undo-until]");
  assert.ok(pill && !pill.disabled, lang);
  assert.equal($("toast").textContent, "BUSY", lang);
  Date.now = () => base + 4000;
  ticks[0][0]();
  assert.equal(pill.textContent, six, lang);                // in place
  const before = msgs;
  Date.now = () => base + 11000;                            // the window is over
  ticks[0][0]();
  await page.settle();
  assert.ok(msgs > before, lang);
  assert.ok(!document.querySelector("[data-device-undo-until]"), lang);
  assert.equal(document.querySelector(".device-msg-card .device-delivery-pill--pending").textContent, syncing, lang);
  Date.now = real;
}
""")

    def test_a_device_read_receipt_tried_or_failed_is_taken_back_where_it_was_marked_read(self):
        # Its window over, tried and not out yet: Cancel; failed (never tried again): Discard, pressed twice. Each
        # stands where "Mark as read" was, which comes back there; nothing for one about to go out.
        node(self, r"""
for (const [lang, failed, discard, sure, syncing, cancel, read] of [
    ["en", "Receipt failed", "Discard", "Discard?", "Read · Syncing", "Cancel", "Mark as read"],
    ["zh", "回执同步失败", "丢弃", "确认丢弃？", "已读 · 同步中", "取消", "标为已读"],
    ["ja", "既読同期失敗", "破棄", "破棄しますか？", "既読 · 同期中", "キャンセル", "既読にする"]]) {
  const cancels = [];
  let answer = "maybe_delivered";
  let receipt = {receipt: "failed", outbox_id: "job1", attempts: 2};
  const page = openPage("chat.html", {api: {
    client_handshake: () => ({ok: true, language: lang}), client_chat_target: () => ({ok: true, device: "b", chat_open: true}),
    client_preferences: () => ({ok: true, language: lang}), client_theme: () => "light",
    client_devices_status: () => ({ok: true, status: "active", me: "a", devices: [{id: "a", local: true}, {id: "b", name: "Desk"}]}),
    client_devices_messages: () => ({ok: true, messages: [Object.assign({id: "m", from: "b", to: "a", at: "2032-04-11T10:00:00Z",
      body: "Hello", task: false, directory: "", delivery: "published", read: false, handoff_ready: false}, receipt)]}),
    client_cancel_outbox: ids => {
      cancels.push(ids);
      if (answer === "busy") {
        return {ok: false, code: "busy", error: "BUSY", results: [{id: ids[0], outcome: "busy", kind: "device"}], groups: []};
      }
      receipt = {};
      return {ok: true, results: [{id: ids[0], outcome: answer, kind: "device", message: "m"}], groups: []};
    }}});
  await page.ready;
  await page.settle();
  const feed = $("chat-feed");
  const card = () => document.querySelector(".device-msg-card");
  assert.equal(card().querySelector(".device-delivery-pill--failed").textContent, failed, lang);
  assert.ok(!button(feed, read), lang);                     // it would be refused: the receipt is queued
  let btn = button(feed, discard);
  assert.ok(btn && btn.closest(".msg-actions"), lang);
  page.fire(btn, "click");                                  // asks once more
  await page.settle();
  assert.equal(btn.textContent, sure, lang);
  assert.deepEqual(cancels, [], lang);
  page.fire(btn, "click");
  await page.settle();
  assert.deepEqual(cancels, [["job1"]], lang);
  assert.equal($("toast").textContent, DotBridgeI18n.T("chat.undo_maybe"), lang);
  assert.ok(button(feed, read) && !button(feed, discard), lang);   // unread again
  receipt = {receipt: "pending", outbox_id: "job2", undo_until: Date.now() / 1000 - 1, attempts: 1};
  answer = "busy";
  await window.DotBridgeV2.refresh({groups: [], kinds: ["devices"]});
  await page.settle();
  assert.equal(card().querySelector(".device-delivery-pill--pending").textContent, syncing, lang);
  assert.ok(!button(feed, read), lang);
  btn = button(feed, cancel);
  assert.ok(btn && btn.closest(".msg-actions"), lang);
  page.fire(btn, "click");                                  // busy: it stays, usable
  await page.settle();
  assert.equal($("toast").textContent, "BUSY", lang);
  btn = button(feed, cancel);
  assert.ok(btn && !btn.disabled, lang);
  answer = "cancelled";
  page.fire(btn, "click");
  await page.settle();
  assert.deepEqual(cancels, [["job1"], ["job2"], ["job2"]], lang);
  assert.ok(button(feed, read) && !button(feed, cancel), lang);
  receipt = {receipt: "pending", outbox_id: "job3", undo_until: Date.now() / 1000 - 1, attempts: 0};
  await window.DotBridgeV2.refresh({groups: [], kinds: ["devices"]});
  await page.settle();
  assert.deepEqual([read, cancel, discard].map(text => Boolean(button(feed, text))), [false, false, false], lang);
}
""")

    def test_a_device_cards_read_receipt_is_taken_back_where_mark_as_read_was(self):
        # A task card has no receipt badge: its countdown, Cancel and Discard stand in its button row where "Mark as
        # read" was, after "Continue…", which stays as it is; nothing for one about to go out.
        node(self, r"""
for (const [lang, undo, cancel, discard, sure, read] of [
    ["en", "Read · Undo (10s)", "Cancel", "Discard", "Discard?", "Mark as read"],
    ["zh", "已读 · 撤销（10 秒）", "取消", "丢弃", "确认丢弃？", "标为已读"],
    ["ja", "既読 · 元に戻す（10 秒）", "キャンセル", "破棄", "破棄しますか？", "既読にする"]]) {
  const cancels = [];
  const card = {repo: "example-org/orchard", branch: "main", commit: "c".repeat(40), from_ai: "AI",
                done: ["Sorted the pears"], unfinished: [], next: ["Check the tests"], notes: []};
  let receipt = {receipt: "pending", outbox_id: "job1", undo_until: Date.now() / 1000 + 9.5, attempts: 0};
  const page = openPage("chat.html", {api: {
    client_handshake: () => ({ok: true, language: lang}), client_chat_target: () => ({ok: true, device: "b", chat_open: true}),
    client_preferences: () => ({ok: true, language: lang}), client_theme: () => "light",
    client_devices_status: () => ({ok: true, status: "active", me: "a", devices: [{id: "a", local: true}, {id: "b", name: "Desk"}]}),
    client_devices_messages: () => ({ok: true, messages: [Object.assign({id: "c1", from: "b", to: "a",
      at: "2032-04-11T10:00:00Z", seq: 1, body: "", card, delivery: "published", read: false, handoff_ready: true,
      chain: [], card_state: "pending"}, receipt)]}),
    client_cancel_outbox: ids => {
      cancels.push(ids);
      receipt = {};
      return {ok: true, results: [{id: ids[0], outcome: "cancelled", kind: "device", message: "c1"}], groups: []};
    }}});
  await page.ready;
  await page.settle();
  const acts = () => [...document.querySelectorAll(".device-hc-actions button")];
  const again = async () => {
    await window.DotBridgeV2.refresh({groups: [], kinds: ["devices"]});
    await page.settle();
  };
  const first = acts()[0].textContent;
  assert.equal(acts().length, 2, lang);
  assert.equal(acts()[1].textContent, undo, lang);                  // the group chat's words, counting down
  assert.ok(acts()[1].hasAttribute("data-device-undo-until"), lang);
  assert.ok(!button(document, read), lang);
  page.fire(acts()[1], "click");
  await page.settle();
  assert.deepEqual(cancels, [["job1"]], lang);
  assert.deepEqual(acts().map(b => b.textContent), [first, read], lang);   // unread again, in the same place
  receipt = {receipt: "pending", outbox_id: "job2", undo_until: Date.now() / 1000 - 1, attempts: 1};
  await again();
  assert.deepEqual(acts().map(b => b.textContent), [first, cancel], lang);
  receipt = {receipt: "failed", outbox_id: "job3", attempts: 2};
  await again();
  assert.deepEqual(acts().map(b => b.textContent), [first, discard], lang);
  page.fire(acts()[1], "click");                                   // asks once more
  await page.settle();
  assert.deepEqual([acts()[1].textContent, cancels.length], [sure, 1], lang);
  page.fire(acts()[1], "click");
  await page.settle();
  assert.deepEqual(cancels, [["job1"], ["job3"]], lang);
  assert.deepEqual(acts().map(b => b.textContent), [first, read], lang);
  receipt = {receipt: "pending", outbox_id: "job4", undo_until: Date.now() / 1000 - 1, attempts: 0};
  await again();
  assert.deepEqual(acts().map(b => b.textContent), [first], lang);  // about to go out: nothing to press
}
""")

    def test_a_device_messages_digest_has_the_letters_fields_and_none_when_it_is_not_analysed_again(self):
        node(self, r"""
const analysis = {situation: "- Please look", differs: "- They wait; we ship", said: "- News", did: "- Built it", risk_level: "low",
                  suspicious_instructions: [], translated_title: "", translated_body: ""};
for (const [lang, titles] of [
    ["en", ["For us:", "Differs from our plan:", "What they said:", "What they did:"]],
    ["zh", ["和我们有关：", "和我们的计划不同：", "说了什么：", "做了什么："]],
    ["ja", ["こちらに関係すること：", "こちらの計画と違う点：", "相手が言ったこと：", "相手がしたこと："]]]) {
  const row = {from: "b", to: "a", task: false, directory: "", delivery: "published"};
  const page = openPage("chat.html", {api: {
    client_handshake: () => ({ok: true, language: lang}), client_chat_target: () => ({ok: true, device: "b", chat_open: true}),
    client_preferences: () => ({ok: true, language: lang}), client_theme: () => "light",
    client_devices_status: () => ({ok: true, status: "active", me: "a", devices: [{id: "a", local: true}, {id: "b", name: "Desk"}]}),
    client_devices_messages: () => ({ok: true, messages: [
      Object.assign({id: "m1", at: "2032-04-11T10:00:00Z", body: "Old", read: true, handoff_ready: false, analysis_state: null, analysis: null}, row),
      Object.assign({id: "m2", at: "2032-04-11T10:01:00Z", body: "New", read: false, handoff_ready: true, analysis_state: "ready", analysis}, row)]})}});
  await page.ready;
  await page.settle();
  const cards = document.querySelectorAll(".device-msg-card");
  assert.equal(cards.length, 2, lang);
  assert.equal(cards[0].querySelectorAll(".ai-digest").length, 0, lang);
  assert.deepEqual(cards[1].querySelectorAll(".ai-digest .digest-group-title").map(e => e.textContent), titles, lang);
}
""")

    def test_a_device_message_marked_as_read_counts_down_where_it_was_pressed_and_its_row_stays(self):
        # A message from the peer, however high: its countdown stands where "Mark as read" was pressed (no toast
        # says it again), the handoff it no longer offers grey in its place. Taken back, the same buttons are there
        # again; gone out, the row stays grey until another conversation is shown. Nothing below moves.
        node(self, r"""
for (const [lang, handoff, read, undo, syncing] of [
    ["en", "Hand off to AI…", "Mark as read", "Read · Undo (10s)", "Read · Syncing"],
    ["zh", "转到 AI…", "标为已读", "已读 · 撤销（10 秒）", "已读 · 同步中"],
    ["ja", "AI に引き継ぐ…", "既読にする", "既読 · 元に戻す（10 秒）", "既読 · 同期中"]]) {
  const cancels = [];
  let peer = "b";
  // One object, changed in place as the preview's backend does: what the row had is taken when it is pressed.
  const message = {id: "m", from: "b", to: "a", at: "2032-04-11T10:00:00Z", body: "Hello", task: false, directory: "",
                   delivery: "published", analysis_state: "ready", read: false, handoff_ready: true};
  const RECEIPT = ["receipt", "outbox_id", "undo_until", "attempts"];
  const page = openPage("chat.html", {api: {
    client_handshake: () => ({ok: true, language: lang}), client_chat_target: () => ({ok: true, device: peer, chat_open: true}),
    client_preferences: () => ({ok: true, language: lang}), client_theme: () => "light",
    client_devices_status: () => ({ok: true, status: "active", me: "a",
      devices: [{id: "a", local: true}, {id: "b", name: "Desk"}, {id: "c", name: "Attic"}]}),
    client_devices_messages: who => ({ok: true, messages: who !== "b" ? [] : [message]}),
    client_devices_preview: () => ({ok: true, raw: "Desk → Notebook\n\nHello", preview_hash: "h"}),
    client_devices_confirm: () => {
      Object.assign(message, {handoff_ready: false, receipt: "pending", outbox_id: "job1",
                              undo_until: Date.now() / 1000 + 9.5, attempts: 0});
      return {ok: true, queued: true, job: "job1", launched: false, groups: [], undo_until: message.undo_until};
    },
    client_cancel_outbox: ids => {
      cancels.push(ids);
      RECEIPT.forEach(k => delete message[k]);
      message.handoff_ready = true;
      return {ok: true, results: [{id: ids[0], outcome: "cancelled", kind: "device", message: "m"}], groups: []};
    }}});
  await page.ready;
  await page.settle();
  const card = () => document.querySelector(".device-msg-card");
  const row = () => card().querySelectorAll(".msg-actions .btn-soft").map(b => [b.textContent, b.disabled]);
  const parts = () => [...card().children].map(el => el.className);
  const shape = parts();
  assert.deepEqual(row(), [[handoff, false], [read, false]], lang);
  const mark = async () => {
    page.fire(button(card().querySelector(".msg-actions"), read), "click");
    await page.settle();
    page.fire(document.querySelector(".device-modal-confirm"), "click");
    await page.settle();
  };
  await mark();
  assert.deepEqual(row(), [[handoff, true], [undo, false]], lang);
  const slot = card().querySelectorAll(".msg-actions .btn-soft")[1];
  assert.ok(slot.hasAttribute("data-device-undo-until"), lang);
  // Only there: the title row already says what it will once the window is over (one countdown on the screen).
  assert.equal(card().querySelectorAll("[data-device-undo-until]").length, 1, lang);
  assert.equal(card().querySelector(".msg-meta .device-delivery-pill--pending").textContent, syncing, lang);
  assert.deepEqual([parts(), $("toast").textContent], [shape, ""], lang);
  page.fire(slot, "click");
  await page.settle();
  assert.deepEqual(cancels, [["job1"]], lang);
  assert.deepEqual([row(), parts()], [[[handoff, false], [read, false]], shape], lang);   // unread again, in place
  await mark();
  RECEIPT.forEach(k => delete message[k]);                           // its window over, the receipt went out
  Object.assign(message, {read: true, handoff_ready: false});
  await window.DotBridgeV2.refresh({groups: [], kinds: ["devices"]});
  await page.settle();
  assert.deepEqual([row(), parts()], [[[handoff, true], [read, true]], shape], lang);
  peer = "c";
  await window.DotBridgeV2.refresh();
  await page.settle();
  peer = "b";
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.ok(!card().querySelector(".msg-actions"), lang);          // shown again: read, nothing to press
  assert.ok(card().querySelector(".device-delivery-pill--read"), lang);
}
""")

    def test_readers_who_have_not_read_are_marked(self):
        node(self, r"""
const page = openPage("chat.html", {search: "?preview=1&lang=en", hash: ""});
await page.ready;
const label = document.querySelector(".msg-read-label");
assert.equal(label.textContent, "Read status:");
const chips = document.querySelectorAll(".read-chip");
assert.ok(chips.length);
chips.forEach(chip => assert.equal(/\(unread\)$/.test(chip.textContent), chip.classList.contains("is-unread")));
const add = list => (list || []).concat({id: "glowfern", display_name: "glowfern", departed: true});
for (const [lang, left] of [["en", " (left, unread)"], ["zh", "（已退出，未读）"], ["ja", "（退出済み、未読）"]]) {
  const other = openPage("chat.html", {search: "?preview=1&lang=" + lang, hash: ""});
  const D = window.DotBridgeData, chat = D.chat.bind(D);
  D.chat = async (...args) => {
    const r = await chat(...args);
    r.messages.forEach(m => { if (m.readers) m.readers.push("glowfern"); });
    return Object.assign(r, {members: add(r.members), member_info: add(r.member_info)});
  };
  await other.ready;
  const gone = document.querySelectorAll(".read-chip.is-departed.is-unread").map(chip => chip.textContent);
  assert.ok(gone.length && gone.every(text => text === "glowfern" + left), lang + gone.join("|"));   // one pair of brackets
}
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class DeviceDialogTests(unittest.TestCase):
    def test_the_dialogs_name_the_device_they_are_about(self):
        node(self, r"""
const WORDS = {zh: ["「Desk」将停止收发消息", "这台电脑"], en: ["“Desk” will stop", "this computer"], ja: ["「Desk」は送受信できなくなります", "この PC"]};
for (const [lang, [says, wrong]] of Object.entries(WORDS)) {
  const page = openPage("drawer.html", {api: {
    client_handshake: () => ({ok: true, language: lang}), client_chat_target: () => ({ok: true, group: null}),
    drawer_data: () => ({ok: true, language: lang, groups: [{group: "o/a"}], pending: [], starred: [], status: {}}),
    client_devices_status: () => ({ok: true, status: "active", key: "o/d", me: "a", devices: [{id: "a", name: "Here", local: true}, {id: "b", name: "Desk"}],
      requests: [{id: "r", name: "Laptop", code: "123456", request_hash: "q"}]}),
    client_devices_preview: action => ({ok: true, preview_hash: "h", warning: "backend advice on the codes", target: {id: "b", name: "Desk"}})}});
  await page.ready;
  const dialog = () => document.querySelector(".device-modal");
  page.fire(document.querySelector(".devices-menu-btn"), "click");
  page.fire(document.querySelectorAll(".devices-menu-item")[1], "click");
  page.fire(document.querySelectorAll(".device-manage-row")[1].querySelector(".device-btn-danger"), "click");
  await page.settle();
  assert.ok(dialog().querySelector(".device-modal-title").textContent.includes("Desk"));
  const warning = dialog().querySelector(".device-banner").textContent;
  assert.ok(warning.includes(says) && !warning.includes(wrong), warning);
  page.fire(dialog().querySelector(".icon-close"), "click");
  page.fire(document.querySelector(".device-btn-reject"), "click");
  await page.settle();
  assert.ok(dialog().querySelector(".device-modal-title").textContent.includes("Laptop"));
  assert.ok(!dialog().textContent.includes("backend advice"));       // it says when to allow, not what rejecting does
  page.fire(dialog().querySelector(".icon-close"), "click");
}
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class SidebarTests(unittest.TestCase):
    def test_a_toast_stands_above_the_buttons_of_what_is_open(self):
        self.assertIn("bottom: max(8px, calc(var(--toast-offset) + 10px));", rule("dotbridge.css", ".toast.is-anchored"))
        node(self, r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=en&scan=closed", hash: ""});
await page.ready;
const at = (id, top, height) => { $(id).getBoundingClientRect = () => ({top: top, bottom: top + height, height: height}); };
at("drawer-footer", 740, 60);
at("notice-footer", 720, 80);
page.fire($("drawer-scan-btn"), "click");
await page.settle();
assert.equal($("toast").style["--toast-offset"], "60px");  // 800 - 740, CSS adds the gap
assert.ok($("toast").classList.contains("is-anchored"));
page.fire($("drawer-notice-btn"), "click");
await page.settle();
$("toast").style["--toast-offset"] = "";
window.DotBridgeData.placeToast($("toast"), [$("add-group-footer"), $("notice-footer")]);   // the first one on screen counts
assert.equal($("toast").style["--toast-offset"], "80px");
window.DotBridgeData.placeToast($("toast"), [null, $("add-group-footer")]);
assert.equal($("toast").style["--toast-offset"], "");
assert.ok(!$("toast").classList.contains("is-anchored"));
""")

    def test_the_footer_says_scanning_while_a_scan_asked_for_runs(self):
        node(self, r"""
const SAYS = {zh: ["正在扫描…", "安装引导完成后才会扫描", "Dot Bridge 未运行，没有扫描"],
              en: ["Scanning…", "Scans start once Setup is complete", "Dot Bridge is not running. No scan was started."],
              ja: ["スキャン中…", "セットアップが完了するとスキャンを始めます", "Dot Bridge が動作していないため、スキャンしませんでした"]};
for (const [lang, [scanning, needsSetup, notRunning]] of Object.entries(SAYS)) {
  let status = {level: "red", line: "Line before。", extra: ["Why"], scanning: false};
  let answer = {ok: true, code: "started"}, says = true;
  let asked = 0;
  const page = openPage("drawer.html", {api: {
    client_handshake: () => ({ok: true, language: lang}), client_chat_target: () => ({ok: true, group: null}),
    drawer_data: () => ({ok: true, language: lang, groups: [], pending: [], starred: [], status: status}),
    client_scan_now: () => {                               // as the backend: its next snapshot says so
      asked += 1;
      if (says && answer.code !== "setup" && answer.code !== "closed") status = Object.assign({}, status, {scanning: true});
      return answer;
    }}});
  await page.ready;
  const text = $("drawer-status-text"), dot = $("drawer-status-dot");
  assert.equal(text.textContent, "Line before");
  text.getBoundingClientRect = () => ({top: 900, bottom: 941.5, height: 41.5});   // two lines
  page.fire($("drawer-scan-btn"), "click");
  await page.settle();
  assert.equal(asked, 1);
  assert.equal(text.textContent, scanning, lang);
  assert.ok(dot.classList.contains("is-checking") && !dot.classList.contains("is-red"));
  assert.ok(text.classList.contains("is-held") && text.style["--status-held"] === "41.5px");   // no shorter footer
  assert.ok($("drawer-scan-btn").title.startsWith("Line before\nWhy"));                    // the last result stays at hand
  assert.equal($("toast").textContent, "");                                                // nothing else is said
  status = {level: "ok", line: "Line after。", extra: [], scanning: false};                // it has ended
  window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(text.textContent, "Line after");
  assert.ok(!text.classList.contains("is-held") && !text.style["--status-held"]);
  assert.ok(!dot.classList.contains("is-checking"));
  for (const [code, toast] of [["setup", needsSetup], ["closed", notRunning]]) {           // nothing scans: why
    answer = {ok: true, code: code};
    page.fire($("drawer-scan-btn"), "click");
    await page.settle();
    assert.equal($("toast").textContent, toast, lang);
    assert.equal(text.textContent, "Line after");
  }
  answer = {ok: true, code: "queued"};                     // kept, but its scan has ended before the next snapshot:
  says = false;                                            // the footer does not stay at "scanning"
  page.fire($("drawer-scan-btn"), "click");
  await page.settle();
  assert.equal(asked, 4);
  assert.equal(text.textContent, "Line after");
  await page.settle();
}
""")

    def test_a_snapshot_from_before_the_click_does_not_take_scanning_back(self):
        # A refresh is under way when "Scan now" is clicked: what it brings back was read before the click. The footer
        # stays at "scanning" until the snapshot that the click asks for, never the old line for a moment.
        node(self, r"""
let status = {level: "ok", line: "Line before", extra: [], scanning: false};
let held = null;
const page = openPage("drawer.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: null}),
  drawer_data: () => {
    const snap = {ok: true, language: "en", groups: [], pending: [], starred: [], status: Object.assign({}, status)};
    return held ? new Promise(resolve => held.push(() => resolve(snap))) : snap;
  },
  client_scan_now: () => { status = Object.assign({}, status, {scanning: true}); return {ok: true, code: "queued"}; }
}});
await page.ready;
const text = $("drawer-status-text"), dot = $("drawer-status-dot");
for (const line of ["Line before", "Line in between"]) {   // the same snapshot as the last one drawn, and another
  status = Object.assign({}, status, {line: line, scanning: false});
  held = [];
  window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(held.length, 1);
  page.fire($("drawer-scan-btn"), "click");
  await page.settle();
  assert.equal(text.textContent, "Scanning…");
  held.shift()();                                          // the snapshot from before the click comes back
  await page.settle();
  assert.equal(text.textContent, "Scanning…", line);
  assert.ok(dot.classList.contains("is-checking") && text.classList.contains("is-held"));
  assert.equal(held.length, 1);                            // the one the click asks for
  held.shift()();
  held = null;
  await page.settle();
  assert.equal(text.textContent, "Scanning…");
  status = Object.assign({}, status, {scanning: false});   // it has ended
  window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(text.textContent, line);
  assert.ok(!text.classList.contains("is-held"));
}
""")

    def test_the_bell_does_not_take_away_what_is_being_written_or_sent(self):
        node(self, r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=en", hash: ""});
await page.ready;
const shown = () => $("notice-sheet").classList.contains("is-open");
const bell = async () => { page.fire($("drawer-notice-btn"), "click"); await page.settle(); return shown(); };
assert.deepEqual([await bell(), await bell(), await bell()], [true, false, true]);   // it opens and closes
page.fire($("notice-announce-btn"), "click");
assert.equal(await bell(), false);                                                   // nothing written yet
assert.equal(await bell(), true);
page.fire($("notice-announce-btn"), "click");
$("notice-announce-text").value = "half written";
page.fire($("notice-announce-text"), "input");
page.fire($("drawer-notice-btn"), "click");
await page.settle();
assert.equal($("notice-announce-text").value, "half written");
assert.ok(!hidden($("notice-view-compose")));
page.fire($("notice-close-btn"), "click");
page.fire(button($("upgrade-banner-slot"), "View update"), "click");
await page.settle();
assert.ok($("upgrade-modal-backdrop").classList.contains("is-open"));
page.fire($("drawer-notice-btn"), "click");
await page.settle();
assert.ok(!$("upgrade-modal-backdrop").classList.contains("is-open") && $("notice-sheet").classList.contains("is-open"));
""")

    def test_settings_and_the_shortcut_card_tell_what_is_not_set_or_not_working(self):
        node(self, r"""
let chosen = null;
for (const [lang, unset, tray] of [["zh", "未选择", "托盘图标不在"], ["en", "Not selected", "tray icon is missing"], ["ja", "未選択", "トレイアイコンがない"]]) {
  const page = openPage("drawer.html", {api: {
    client_handshake: () => ({ok: true, language: lang}), client_chat_target: () => ({ok: true, group: null}),
    drawer_data: () => ({ok: true, language: lang, groups: [{group: "o/a"}], pending: [], starred: [], status: {}, hotkey: "Alt+Z", hotkey_ready: false}),
    client_set_backend: () => ({ok: false, error: "x"}),
    get_settings: () => ({ok: true, language: lang, languages: [], hotkey: "Alt+Z", backend: chosen, handoff_options: [], options: [{id: "claude", label: "Claude", available: true}]})}});
  await page.ready;
  for (chosen of [null, "gone"]) {                              // none, or one the list does not have
    page.fire($("open-settings-btn"), "click");
    await page.settle();
    const first = $("setting-backend").children[0];
    assert.deepEqual([first.textContent, first.disabled, $("setting-backend").value], [unset, true, ""]);
    $("setting-backend").value = "claude";
    page.fire($("setting-backend"), "change");
    await page.settle();
    assert.equal($("setting-backend").value, "");               // refused: back to nothing chosen, not to an empty field
  }
  chosen = "claude";
  page.fire($("open-settings-btn"), "click");
  await page.settle();
  assert.deepEqual([$("setting-backend").children.length, $("setting-backend").value], [2, "claude"]);   // and "Set up an API…"
  assert.ok($("hotkey-setting-val").textContent.startsWith("Alt+Z") && $("hotkey-setting-val").textContent !== "Alt+Z");
  assert.ok(!$("hotkey-tray-note").classList.contains("is-hidden-el") && $("hotkey-tray-note").textContent.includes(tray));
}
""")

    def test_counts_choose_the_english_form_and_zero_is_left_out(self):
        out = node(self, r"""
const out = {};
for (const lang of ["zh", "en", "ja"]) {
  const page = openPage("drawer.html", {search: "?preview=1&open=upgrade&lang=" + lang, hash: ""});
  await page.ready;
  for (const toggle of document.querySelectorAll("[data-upgrade-toggle]").map(el => el.getAttribute("data-upgrade-toggle"))) {
    page.fire(document.querySelectorAll("[data-upgrade-toggle]").find(el => el.getAttribute("data-upgrade-toggle") === toggle), "click");
    await page.settle();
  }
  out[lang] = [$("upgrade-footer-hint").textContent, ...document.querySelectorAll(".upgrade-summary-text").map(el => el.textContent)];
}
console.log(JSON.stringify(out));
""")
        shown = json.loads(out)
        for lang, lines in shown.items():
            self.assertGreater(len(lines), 1, lang)
            for line in lines:
                self.assertNotIn("(s)", line)
                self.assertNotRegex(line, r"(?<!\d)0 (?:处|か所|件|change|new|place)", lang)
            self.assertFalse(any("{" in line for line in lines), lines)

    def test_the_preview_without_a_chosen_backend_says_so(self):
        node(self, r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=en&open=settings", hash: ""});
await page.ready;
await page.settle();
assert.equal((await window.DotBridgeData.getSettings()).backend, null);   // as from the app's backend
assert.equal($("setting-backend").children[0].textContent, "Not selected");
""")

    def test_the_last_question_before_an_upgrade_speaks_of_one_group_or_of_several(self):
        out = node(self, r"""
const out = {};
for (const lang of ["zh", "en", "ja"]) for (const one of ["", "&upgrade_single=1"]) {
  const page = openPage("drawer.html", {search: "?preview=1&open=upgrade&lang=" + lang + one, hash: ""});
  await page.ready;
  await page.settle();
  page.fire($("upgrade-confirm-open-btn"), "click");
  await page.settle();
  (out[lang] = out[lang] || []).push([document.querySelectorAll(".upgrade-confirm-row").length, $("upgrade-confirm-desc").textContent]);
}
console.log(JSON.stringify(out));
""")
        for lang, several in (("zh", "以上"), ("en", "each group above"), ("ja", "それぞれ")):
            (many, batch), (one, single) = json.loads(out)[lang]
            self.assertGreater(many, 1)
            self.assertEqual(one, 1)
            self.assertIn(several, batch)
            self.assertNotIn(several, single)
            self.assertIn("PROTOCOL.md", single)

    def test_finished_steps_of_an_update_are_not_said_to_be_going_on(self):
        node(self, r"""
for (const [lang, ...done] of [["zh", "✓ 已下载", "✓ 已校验"], ["en", "✓ Downloaded", "✓ Verified"], ["ja", "✓ ダウンロード済み", "✓ 検証済み"]]) {
  const page = openPage("drawer.html", {search: "?preview=1&open=update&update=available&lang=" + lang, hash: ""});
  await page.ready;
  window.DotBridgeData.updateInstall = () => new Promise(() => {});
  page.fire($("app-update-confirm-open-btn"), "click");
  page.fire($("app-update-confirm-yes-btn"), "click");
  await page.settle();
  page.runTimers();
  await page.settle();
  const steps = document.querySelectorAll(".app-update-step").map(el => el.textContent);
  assert.deepEqual(steps.slice(0, 2), done, lang);               // the third, launching, is under way
}
""")

    def test_no_update_leaves_nothing_to_retry(self):
        node(self, r"""
const page = openPage("drawer.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: null}),
  drawer_data: () => ({ok: true, language: "en", groups: [{group: "o/a"}], pending: [], starred: [], status: {}}),
  get_settings: () => ({ok: true, language: "en", options: [], languages: []}),
  client_update_status: () => ({ok: true, current: "1.0.0", available: "1.1.0"}),
  client_update_preview: () => ({ok: false, code: "no_update", error: "x"})}});
await page.ready;
page.fire(button($("app-update-banner-slot"), "View update"), "click");
await page.settle();
assert.ok($("app-update-modal-body").textContent.includes("There is no update to install right now."));
assert.equal(button($("app-update-modal-body"), "Retry"), undefined);
assert.ok(["app-update-retry-btn", "app-update-confirm-open-btn"].every(id => $(id).classList.contains("is-hidden-el")));
assert.equal($("app-update-cancel-btn").textContent, "Close");
""")

    def test_a_protocol_that_is_not_supported_leads_to_the_update_of_dot_bridge(self):
        node(self, r"""
let available = null;
const checks = [];
const status = () => ({ok: true, current: "1.0.0", available});
const pageWith = async () => {
  const page = openPage("drawer.html", {api: {
    client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: null}),
    drawer_data: () => ({ok: true, language: "en", groups: [{group: "o/a", label: "Lake"}], pending: [], starred: [], status: {}}),
    get_settings: () => ({ok: true, language: "en", options: [], languages: []}),
    client_upgrade_bridge_status: () => ({ok: true, available: true, supported: false, can_upgrade: false, target_version: ""}),
    client_update_status: status, client_update_check_now: () => { checks.push(1); return status(); },
    client_update_preview: () => ({ok: false, code: "no_update"})}});
  await page.ready;
  await page.settle();
  return page;
};
const open = id => $(id).classList.contains("is-open");
let page = await pageWith();
page.fire(button($("upgrade-banner-slot"), "Check for updates"), "click");
await page.settle();
assert.deepEqual([open("settings-card"), open("upgrade-modal-backdrop"), checks.length], [true, false, 1]);
available = "1.1.0";   // known already: straight to it
page = await pageWith();
page.fire(button($("upgrade-banner-slot"), "Check for updates"), "click");
await page.settle();
assert.deepEqual([open("app-update-modal-backdrop"), open("settings-card"), open("upgrade-modal-backdrop"), checks.length],
                 [true, false, false, 1]);
""")


if __name__ == "__main__":
    unittest.main()
