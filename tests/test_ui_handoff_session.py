"""Handing a letter to a running session on the pages: where one press says it went, the sessions in the button's menu, the
record's line while the letter waits (and its two ways on), and what the dialog chooses.

Node runs the real pages in tests/fake_dom.js with a fake backend, as in tests/test_ui_handoff_default.py. The clock is
the test's (Date.now); there is no layout: what keeps the places is read in the style sheet.
"""
import re
import shutil
import unittest

from tests.test_ui_handoff_default import BACK, SPLIT
from tests.test_ui_in_place import CHAT, PageTest
from tests.ui_css import rules, sheet, theme

# Claude Code CLI reaches running sessions, Codex does not. rows: the sessions open in the working folder, the default
# first. asked: what handoff_confirm got after the token, each time. record: puts one on the letter; time passes with pass.
OPEN = r"""
OPTIONS[0].modes = ["new", "running"];
const START = 1767315600;
let now = START * 1000;
Date.now = () => now;
const pass = async (page, seconds) => { now += seconds * 1000; page.runTimers(); await page.settle(); };
const id = n => "0123456789abcdef0000000" + n;
const session = (n, over) => Object.assign({id: id(n), short: "c0ffee0" + n, title: "Work " + n, folder: "/w", group: "o/g",
  tool: "claude-code", source: "startup", started_at: START - 900, last_active: START - 60 * n, can_wake: true, open: true,
  default: n === 1}, over);
let rows = [session(1), session(2)], hooks = true, asked = [];
const sent = (s, over) => Object.assign(handed("claude-cli"), {mode: "running", results: [{group: "o/g", filename: "2.md", blob: "b2.md",
  outcome: "queued_for_session", read: false, mode: "running", session: s && {short: s.short, title: s.title}}]}, over);
const api = over => backend(Object.assign({
  handoff_sessions: group => { steps.push("sessions " + group); return {ok: true, running_hooks: hooks, sessions: hooks ? copy(rows) : []}; },
  handoff_preview: refs => { const p = backend().handoff_preview(refs); p.groups.forEach(g => { g.running_hooks = hooks; });
    return Object.assign(p, {sessions: copy(rows)}); },
  handoff_confirm: (_token, ...rest) => { asked.push(rest); return rest[1] === "new" ? handed(rest[0]) : sent(rows[0]); }}, over));
const record = over => { chat.messages[1].handoffs = [Object.assign({id: "r1", at: START, target: "claude-cli", label: "Claude Code CLI",
  mode: "running", outcome: "queued_for_session", code: null, claimed_at: null, session: {short: "c0ffee01", title: "Work 1"},
  can_wake: true, rung_at: null, note: true}, over)]; };
const line = () => all(".ai-digest .msg-handoff").find(el => !el.classList.contains("msg-record-status"));
const said = () => text(line().querySelector(".msg-handoff-text")).split(" · ")[0];
const ways = () => line().querySelectorAll(".msg-handoff-way");
const offered = () => ways().filter(b => !b.classList.contains("is-unseen")).map(text);
const names = () => menu().querySelectorAll(".handoff-session-name").map(text);
const start = async (over, title) => {
  const page = card(api(over));
  await page.ready;
  await page.settle();
  await open(page, title || "Title 2.md");
  return page;
};
const press = async (page, el) => { page.fire(el, "click"); await page.settle(); };
const errors = () => all(".device-modal .device-dialog-error").filter(el => !el.classList.contains("is-hidden-el")).map(text);
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class SessionTest(PageTest):
    def node(self, script):
        super().node(CHAT + BACK + SPLIT + OPEN + script)


class PressTests(SessionTest):
    def test_one_press_leaves_the_way_to_the_backend_and_says_which_session(self):
        # The page gives no mode. In a session the letter is not read yet: "Mark as read" stays and nothing is undone.
        # Started anew instead (the control), the toast says that.
        self.node(r"""
const long = "Sort the water levels of the north bank and the east bank";
const CASES = [[sent({short: "c0ffee01", title: "Work 1"}), "Sent to the session “Work 1”"],
               [sent({short: "c0ffee03", title: null}), "Sent to the session “c0ffee03”"],
               [sent({short: "c0ffee04", title: long}), "Sent to the session “" + long.slice(0, 39) + "…”"],
               [sent(null), "Handed to a running session: it goes in with the next thing you say there"],
               [handed("claude-cli"), "Started Claude Code CLI in a new terminal"]];
run(async () => {
  for (const [answer, words] of CASES) {
    asked = [];
    const page = await start({handoff_confirm: (_token, ...rest) => { asked.push(rest); return answer; }});
    await press(page, main());
    assert.deepEqual([asked, toast(), dialog()], [[["claude-cli"]], words, null]);
    assert.deepEqual([text(all(".msg-actions .btn-soft")[0]), one("[data-undo-until]")], ["Mark as read", null]);
  }
});
""")

    def test_groups_that_went_different_ways_are_all_told(self):
        self.node(r"""
const row = (outcome, s, wakes) => ({group: "o/g", filename: "2.md", outcome, session: s || null, can_wake: wakes});
const say = results => window.DotBridgeHandoff.outcomeText({ok: true, target: {label: "Claude Code CLI"}, results});
const a = {short: "a", title: "One"}, b = {short: "b", title: "Two"};
run(async () => {
  await start();
  assert.deepEqual([say([row("queued_for_session", a), row("queued_for_session", a)]),
                    say([row("queued_for_session", a), row("queued_for_session", b)]),
                    say([row("started"), row("queued_for_session", a)]), say([row("started"), row("started")])],
                   ["Sent to the session “One”", "Sent to 2 sessions",
                    "Sent to the session “One”; the rest: Started Claude Code CLI in a new terminal",
                    "Started Claude Code CLI in a new terminal"]);
  // One that cannot be woken has not seen it: said as on the letter's own line.
  assert.deepEqual([say([row("queued_for_session", a, false)]), say([row("queued_for_session", a, true)])],
                   [DotBridgeI18n.T("handoff.record_speak", {title: "One"}), "Sent to the session “One”"]);
});
""")


class MenuTests(SessionTest):
    def test_the_menu_lists_the_open_sessions_first_and_a_press_sends_the_letter_there(self):
        self.node(r"""
rows = [session(1), session(2, {title: null}), session(3, {can_wake: false, last_active: null})];
const tags = () => menu().querySelectorAll(".context-menu-item").map(el => text(el.querySelector(".handoff-session-tag")));
const about = () => menu().querySelectorAll(".context-menu-item").map(el => text(el.querySelector(".handoff-session-about")).replace(/[\d:-]+( [\d:]+)?/, "T"));
run(async () => {
  const page = await start();
  await press(page, more());
  assert.deepEqual(menu().querySelectorAll(".group-menu-section").map(text), ["Send to an open session", "Hand off by default to"]);
  assert.deepEqual(names(), ["Work 1", "Session c0ffee02", "Work 3"]);
  assert.deepEqual(tags().slice(0, 3), ["Default", "", ""]);
  assert.deepEqual(about().slice(0, 3), ["last prompt T", "last prompt T", "sees it once you say something there"]);
  assert.equal(items()[3], "Somewhere else this time…");
  assert.ok(document.activeElement === menu().querySelector(".context-menu-item"));
  await press(page, menu().querySelectorAll(".context-menu-item")[1]);
  // Sent there now; neither the default target nor anything else is saved.
  assert.deepEqual([asked, menu(), dialog(), steps], [[["claude-cli", "running", id(2)]], null, null, ["sessions o/g", "preview"]]);
  assert.equal(toast(), "Sent to the session “Work 1”");               // as the backend says where

  // The default cannot reach a session: the first target that can does, and the default stays.
  [saved, asked, steps] = ["codex", [], []];
  await window.DotBridgeV2.refresh();
  await page.settle();
  await press(page, more());
  await press(page, menu().querySelectorAll(".context-menu-item")[0]);
  assert.deepEqual([asked, steps, says()], [[["claude-cli", "running", id(1)]], ["sessions o/g", "preview"], ["Hand off to Codex", false]]);

  // Six of them at most: the dialog has the rest.
  rows = [1, 2, 3, 4, 5, 6, 7, 8].map(n => session(n));
  await press(page, more());
  assert.deepEqual(names(), ["Work 1", "Work 2", "Work 3", "Work 4", "Work 5", "Work 6"]);

  // Two targets reach a session: the default one takes the letter there, though it is the second; the first of them
  // where the default is neither (the control).
  OPTIONS.unshift(Object.assign(target("claude", "Claude", "app", "unverified"), {modes: ["new", "running"]}));
  for (const [kept, takes] of [["claude-cli", "claude-cli"], ["codex", "claude"]]) {
    [saved, asked] = [kept, []];
    await window.DotBridgeV2.refresh();
    await page.settle();
    if (!menu()) await press(page, more());
    await press(page, item("Work 2"));
    assert.deepEqual(asked, [[takes, "running", id(2)]], kept);
  }
});
""")

    def test_the_menu_never_covers_its_button(self):
        # Pressed again, the button closes the menu: over it, the press would choose what is there. Under it where the
        # menu fits, else on the side with more room, as high as that room, and it scrolls. Placed at the window's top
        # as high as it is, the longest one here would cover the button (the control).
        self.node(r"""
const PAD = 8, GAP = 4, HIGH = 26, WINDOW = 720;
let top = 0, tall = 0;
run(async () => {
  const page = await start();
  window.innerHeight = WINDOW;
  window.DotBridgeData.themePx = name => ({"--menu-pad": PAD, "--menu-anchor-gap": GAP})[name] || 0;
  const every = Object.getPrototypeOf(document.body);
  every.getBoundingClientRect = function () {
    const y = this.classList.contains("handoff-split-more") ? top : 0;
    return {top: y, bottom: y + HIGH, left: 300, right: 320, width: 20, height: HIGH};
  };
  Object.defineProperty(every, "offsetHeight", {get() { return this.classList.contains("handoff-menu") ? tall : 0; }, set() {}});
  const clear = (y, height) => y >= top + HIGH + GAP || y + height <= top - GAP;
  for (const [at, height, under, scrolls] of [[380, 290, true, false], [380, 360, false, false], [380, 530, false, true],
                                             [187, 530, true, true], [2, 900, true, true], [690, 900, false, true]]) {
    [top, tall] = [at, height];
    await press(page, more());
    const [y, room] = ["--menu-y", "--menu-room"].map(name => parseInt(menu().style[name], 10));
    const shown = Math.min(tall, room), name = at + " " + height;
    assert.ok(clear(y, shown), name);
    assert.ok(y >= PAD && y + shown <= WINDOW - PAD, name);
    assert.deepEqual([y > top, shown < tall], [under, scrolls], name);
    assert.equal(room, under ? WINDOW - PAD - (top + HIGH + GAP) : top - GAP - PAD, name);
    await press(page, more());
    assert.equal(menu(), null);
  }
  [top, tall] = [380, 530];
  assert.equal(clear(PAD, tall), false);
});
""")
        found = dict(rules(sheet("dotbridge.css")))
        self.assertIn("max-height: min(var(--menu-room, 100vh), calc(100vh - 16px));", found[".handoff-menu"])
        self.assertIn("overflow-y: auto;", found[".handoff-menu"])

    def test_without_sessions_the_menu_is_as_it_was(self):
        # None there, the hooks off, the question failed or not answered within a second. With one (the control) the
        # section is there. Where no target reaches a session nothing is asked and the menu opens at once.
        self.node(r"""
const plain = ["Somewhere else this time…", "* Claude Code CLI", "Codex", "Just open the handoff folder", "Copy the handoff prompt", "Ask each time"];
run(async () => {
  for (const [name, set, sessions] of [
      ["one", {}, ["Work 1", "Work 2"]], ["none", {rows: []}, []], ["hooks off", {hooks: false}, []],
      ["failed", {api: {handoff_sessions: () => ({ok: false, error: "busy"})}}, []],
      ["thrown", {api: {handoff_sessions: () => { throw new Error("busy"); }}}, []],
      ["slow", {api: {handoff_sessions: () => new Promise(() => {})}}, []]]) {
    [rows, hooks] = [set.rows || [session(1), session(2)], set.hooks !== false];
    const page = await start(set.api);
    await press(page, more());
    if (name === "slow") {
      assert.equal(menu(), null);
      await pass(page, 1);
    }
    assert.deepEqual([names(), items().slice(sessions.length)], [sessions, plain], name);
  }
  OPTIONS[0].modes = ["new"];
  steps = [];
  const page = await start();
  page.fire(more(), "click");
  assert.deepEqual([items(), steps], [plain, []]);
});
""")

    def test_the_menu_opens_once_the_sessions_are_known_and_only_where_it_was_asked_for(self):
        # Before the answer there is no menu, after it the menu is whole. Pressed again, Escape, a press elsewhere, the
        # focus in another field or the window left meanwhile: it does not open. Left alone it does (the control).
        self.node(r"""
const doc = (page, type, el) => document.dispatchEvent(page.event(type, {target: el}));
const MEANWHILE = {
  "nothing": [() => {}, true], "its card drawn again": [async page => { chat.messages[1].title += "!"; await window.DotBridgeV2.refresh(); }, true],
  "pressed again": [page => page.fire(more(), "click"), false], "a press elsewhere": [page => doc(page, "pointerdown", $("composer-input")), false],
  "Escape": [page => { const ev = page.event("keydown", {key: "Escape"}); document.dispatchEvent(ev); assert.ok(ev.stopped); }, false],
  "writing": [() => $("composer-input").focus(), false], "left": [page => window.dispatchEvent(page.event("blur")), false],
  "another group": [() => window.DotBridgeV2.dismiss(), false]
};
run(async () => {
  for (const [name, [act, opens]] of Object.entries(MEANWHILE)) {
    chat.messages[1].title = "Title 2.md";
    const gate = defer();
    const page = await start({handoff_sessions: async () => { await gate.promise; return {ok: true, running_hooks: true, sessions: copy(rows)}; }});
    page.fire(more(), "click");
    await page.settle();
    assert.equal(menu(), null, name);
    await act(page);
    await page.settle();
    gate.resolve();
    await page.settle();
    assert.equal(Boolean(menu()), opens, name);
    if (!opens) continue;
    const whole = items();
    assert.deepEqual([names(), more().getAttribute("aria-expanded")], [["Work 1", "Work 2"], "true"], name);
    await page.settle();
    assert.deepEqual(items(), whole);
  }
});
""")

    def test_the_menu_with_sessions_works_from_the_keyboard(self):
        self.node(r"""
const at = () => text(document.activeElement.querySelector(".context-menu-label"));
run(async () => {
  const page = await start();
  const key = name => document.activeElement.dispatchEvent(page.event("keydown", {key: name, bubbles: true}));
  more().focus();
  await press(page, more());
  assert.ok(at().startsWith("Work 1"));
  const walked = ["ArrowDown", "ArrowDown", "End", "ArrowDown", "Home"].map(name => { key(name); return at(); });
  assert.deepEqual(walked.map(w => w.replace(/last prompt.*/, "")), ["Work 2", "Somewhere else this time…", "Ask each time", "Work 1", "Work 1"]);
  key("Escape");
  assert.ok(menu() === null && document.activeElement === more());
});
""")


class LineTests(SessionTest):
    def test_what_the_line_says_as_time_passes(self):
        # It waits as long as it takes and never says that it did not arrive. Reached (rung_at) and not taken for three
        # seconds, the session is busy; one that cannot be woken has to be spoken to.
        self.node(r"""
const WORDS = {zh: ["等会话「Work 1」来取", "会话「Work 1」正忙，办完就会看", "等会话「Work 1」来取，要在那边说句话", "已被会话「Work 1」领取"],
               en: ["Waiting for “Work 1”", "“Work 1” reads it when done", "Speak in “Work 1” first", "Picked up by “Work 1”"],
               ja: ["「Work 1」の受け取り待ち", "「Work 1」の作業後に読みます", "「Work 1」での発言待ち", "「Work 1」が受け取りました"]};
run(async () => {
  for (const [lang, [waiting, busy, speak, taken]] of Object.entries(WORDS)) {
    const inLang = {client_handshake: () => ({ok: true, language: lang}), get_state: () => ({ok: true, language: lang, handoff_targets: targets()})};
    const shown = async over => {
      now = START * 1000 + 500;
      record(over);
      const page = await start(inLang);
      const out = [said()];
      for (const seconds of [2, 1.5, 7, 86000]) { await pass(page, seconds); out.push(said()); }
      return out;
    };
    assert.deepEqual(await shown({}), Array(5).fill(waiting), lang);                       // 0.5, 2.5, 4, 11 s, a day
    assert.deepEqual(await shown({rung_at: START + 0.4}), [waiting, waiting, busy, busy, busy], lang);
    assert.deepEqual(await shown({can_wake: false}), Array(5).fill(speak), lang);
    assert.deepEqual(await shown({outcome: "claimed", claimed_at: START + 0.4}), Array(5).fill(taken), lang);
  }
  // Opened again later, it goes on from when it was sent. The whole of it is in its title.
  now = (START + 60) * 1000;
  record({rung_at: START + 1, session: {short: "c0ffee01", title: "Work  1\nand more"}});
  await start();
  const slot = line().querySelector(".msg-handoff-text");
  assert.equal(said(), "“Work 1 and more” reads it when done");
  assert.ok(slot.title.startsWith("“Work 1 and more” reads it when done · "));
  assert.equal(slot.getAttribute("data-widest").split("\n").length, 5);
  assert.ok(slot.getAttribute("data-widest").split("\n").includes(slot.title));
  assert.equal(text(slot.querySelector(".msg-handoff-name")), "Work 1 and more");
});
""")

    def test_the_two_ways_on_come_after_ten_seconds_and_keep_their_place(self):
        # There from the start, unseen (their room is kept); seen after ten seconds without the letter taken, at once
        # when its session closed, never once it was taken nor where the letter was taken back. Without another session
        # there is only "New session".
        self.node(r"""
const both = ["Other session", "New session"];
run(async () => {
  const shown = async (over, wait) => {
    now = (START + 1) * 1000;
    record(over);
    const page = await start();
    const out = [offered()];
    assert.deepEqual(ways().map(text), both);
    await pass(page, wait);
    out.push(offered());
    assert.deepEqual(ways().map(text).sort(), both.slice().sort());
    return out;
  };
  assert.deepEqual(await shown({}, 8.5), [[], []]);                                       // 9.5 s
  assert.deepEqual(await shown({}, 9.1), [[], both]);
  assert.deepEqual(await shown({session: null, can_wake: null}, 9.1), [[], both]);         // the next one to speak there
  assert.deepEqual(await shown({outcome: "claimed", claimed_at: START + 1}, 20), [[], []]);
  assert.deepEqual(await shown({outcome: "unclaimed", code: "session_ended"}, 20), [both, both]);
  assert.equal(said(), "“Work 1” closed without it");
  for (const code of ["expired", "withdrawn", "withdrawn_folder"]) {
    record({outcome: "unclaimed", code});
    const page = await start();
    await pass(page, 20);
    assert.deepEqual([ways().length, line().classList.contains("is-session")], [0, false], code);
  }

  rows = [session(1)];                                                                    // none but the one it waits for
  assert.deepEqual(await shown({}, 9.1), [[], ["New session"]]);
  rows = [session(1), session(2)];
  const page = await start();
  now = (START + 20) * 1000;
  assert.deepEqual(offered(), both);                                                      // a new page asks anew
  rows = [session(1)];
  window.dispatchEvent(page.event("focus"));                                              // back from another window
  await page.settle();
  assert.deepEqual(offered(), ["New session"]);
  rows = [session(1), session(2)];
  window.dispatchEvent(page.event("focus"));
  await page.settle();
  assert.deepEqual(offered(), both);
});
""")

    def test_a_way_that_comes_later_does_not_move_the_other(self):
        # It takes the place after it, for the eye, the keyboard and a screen reader alike.
        self.node(r"""
run(async () => {
  now = (START + 20) * 1000;
  record({});
  rows = [session(1)];
  const page = await start();
  assert.deepEqual(offered(), ["New session"]);
  rows = [session(1), session(2)];
  window.dispatchEvent(page.event("focus"));
  await page.settle();
  assert.deepEqual(offered(), ["New session", "Other session"]);
  chat.messages[1].summary = "Another text";                                               // its card drawn anew
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(offered(), ["New session", "Other session"]);
});
""")

    def test_not_known_is_not_taken_for_no_other_session(self):
        # The sessions were known; asked again, the question fails or is not answered: the two ways and the open menu
        # stay, and the menu opens again with the sessions as they were. None but its own (the control) takes both away.
        self.node(r"""
const both = ["Other session", "New session"];
const back = async page => { window.dispatchEvent(page.event("focus")); await page.settle(); await pass(page, 1); };
run(async () => {
  for (const [name, fails] of Object.entries({failed: () => ({ok: false, error: "busy"}), thrown: () => { throw new Error("busy"); },
                                              unanswered: () => new Promise(() => {})})) {
    let answer = () => ({ok: true, running_hooks: true, sessions: copy(rows)});
    now = (START + 20) * 1000;
    record({});
    const page = await start({handoff_sessions: () => answer()});
    await press(page, ways()[0]);
    assert.deepEqual([offered(), names()], [both, ["Work 1", "Work 2"]], name);
    answer = fails;
    await back(page);
    assert.deepEqual([offered(), names()], [both, ["Work 1", "Work 2"]], name);
    await press(page, ways()[0]);
    assert.equal(menu(), null);
    await press(page, ways()[0]);
    await pass(page, 1);
    assert.deepEqual([offered(), names()], [both, ["Work 1", "Work 2"]], name);
    answer = () => ({ok: true, running_hooks: true, sessions: [session(1)]});
    await back(page);
    assert.deepEqual([offered(), menu()], [["New session"], null], name);
  }

  // Never known: nothing for a second, so that both would come together; then "New session" alone. A late answer counts.
  const gate = defer();
  now = (START + 20) * 1000;
  const page = await start({handoff_sessions: () => gate.promise});
  assert.deepEqual(offered(), []);
  await pass(page, 1);
  assert.deepEqual(offered(), ["New session"]);
  await pass(page, 5);
  gate.resolve({ok: true, running_hooks: true, sessions: copy(rows)});
  await page.settle();
  assert.deepEqual(offered(), ["New session", "Other session"]);
});
""")

    def test_the_places_are_kept_by_the_style_sheet(self):
        css = sheet("dotbridge.css")
        found = {}
        for selector, body in rules(css):
            found.setdefault(selector, body)      # the first of each: the narrow window's come after
        self.assertIn("visibility: hidden;", found[".msg-handoff-way.is-unseen"])   # nor pointer, key or screen reader
        self.assertIn("flex-wrap: nowrap;", found[".msg-handoff.is-session"])
        self.assertIn("white-space: nowrap;", found[".msg-handoff.is-session > *"])
        # What does not fit: the title down to four characters, then the time, then the words after the title; each with
        # its ellipsis. The words before the title stay whole.
        self.assertIn("flex: 1 0 var(--handoff-title-min);", found[".msg-handoff-name"])
        self.assertEqual(theme()["--handoff-title-min"], "4em")
        self.assertIn("max-width: max-content;", found[".msg-handoff-name"])
        self.assertIn("flex-shrink: 0;", found[".msg-handoff-rest"])
        self.assertIn("flex-shrink: 1;", found[".msg-handoff-name ~ .msg-handoff-rest"])
        self.assertIn("flex-shrink: 10000;", found[".msg-handoff-name ~ .msg-handoff-rest.is-when"])
        self.assertIn("text-overflow: ellipsis;", found[".msg-handoff-name,\n.msg-handoff-name ~ .msg-handoff-rest"])
        # In a narrow window the words have the first of the two lines kept there, the links the second.
        self.assertRegex(css, r"@media \(max-width: 560px\) \{\s*\.msg-handoff\.is-session \{ flex-wrap: wrap; \}\s*"
                              r"\.msg-handoff\.is-session > \.msg-handoff-text \{ flex-basis: 100%; \}\s*\}")
        self.assertFalse(re.search(r"\.msg-handoff-way[^{]*\{[^}]*display: none", css))

    def test_only_the_line_is_drawn_again_with_time_and_with_one_timer(self):
        # Three and ten seconds after: the words and the ways change, and every other element of the card stays (a
        # selection, the focus and an open menu with them). So too when the backend says the session was reached. A
        # letter that changed (the control) is drawn anew.
        self.node(r"""
const parts = () => cards()[2].querySelectorAll("*").filter(el => !el.closest(".msg-handoff-text"));
const lineTimers = page => page.timers.filter(t => String(t.fn).includes("paintLines")).length;
run(async () => {
  now = START * 1000;
  record({});
  const page = await start();
  assert.ok(text(cards()[2]).includes("Title 2.md"));
  const before = parts();
  more().focus();
  await press(page, more());
  const list = menu();
  record({rung_at: START + 1});
  now += 1000;
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(said(), "Waiting for “Work 1”");
  await pass(page, 3.1);
  assert.equal(said(), "“Work 1” reads it when done");
  await pass(page, 7);
  assert.deepEqual(offered(), ["Other session", "New session"]);
  assert.ok(same(parts(), before), "the card was drawn again");
  assert.ok(menu() === list && list.contains(document.activeElement));
  assert.equal(lineTimers(page), 0);                                   // nothing more to come: no timer

  now = START * 1000;
  record({rung_at: START + 1});
  const again = await start();
  assert.equal(lineTimers(again), 1);
  for (let i = 0; i < 5; i++) { chat.messages[0].title = "Title " + i; await window.DotBridgeV2.refresh(); await again.settle(); }
  assert.equal(lineTimers(again), 1);
  const drawn = parts();
  chat.messages[1].summary = "Another text";
  await window.DotBridgeV2.refresh();
  await again.settle();
  assert.ok(!same(parts(), drawn));
});
""")

    def test_another_session_or_a_new_one_goes_at_once(self):
        self.node(r"""
rows = [session(1), session(2), session(3, {can_wake: false})];
run(async () => {
  now = (START + 20) * 1000;
  record({});
  const page = await start();
  const [other, anew] = ways();
  assert.deepEqual([other.getAttribute("aria-haspopup"), other.getAttribute("aria-expanded")], ["menu", "false"]);
  await press(page, other);
  // The sessions alone, the one it waits for marked and not to be chosen.
  assert.deepEqual([names(), items().length, other.getAttribute("aria-expanded")], [["Work 1", "Work 2", "Work 3"], 3, "true"]);
  assert.deepEqual([item("Work 1").disabled, text(item("Work 1").querySelector(".handoff-session-tag")), item("Work 2").disabled],
                   [true, "Waiting for it", false]);
  assert.ok(document.activeElement === item("Work 2"));
  await press(page, item("Work 3"));
  assert.deepEqual([asked, dialog(), menu()], [[["claude-cli", "running", id(3)]], null, null]);
  // The same target, a new session.
  asked = [];
  saved = "codex";
  await press(page, anew);
  assert.deepEqual([asked, dialog(), toast()], [[["claude-cli", "new"]], null, "Started Claude Code CLI in a new terminal"]);

  // On its way: neither can be pressed, and the button says so.
  const gate = defer();
  const slow = await start({handoff_confirm: () => gate.promise});
  page.fire(ways()[1], "click");
  await slow.settle();
  assert.deepEqual([ways().map(b => b.disabled), says()], [[true, true], ["Handing off…", true]]);
  gate.resolve(handed("claude-cli"));
  await slow.settle();
  assert.deepEqual(ways().map(b => b.disabled), [false, false]);

  // It failed: the dialog says why, with the same target and way chosen.
  for (const [n, mode, chosenSession] of [[0, "running", id(2)], [1, "new", null]]) {
    const failed = await start({handoff_confirm: () => refused});
    await press(failed, ways()[n]);
    if (!n) await press(failed, item("Work 2"));
    const selects = dialog().querySelectorAll("select");
    assert.deepEqual([errors(), chosen(), selects[1].value], [["Could not open this target."], "claude-cli", mode]);
    if (chosenSession) assert.equal(selects[2].value, chosenSession);
  }
});
""")

    def test_a_letter_taken_while_the_menu_is_open_closes_it(self):
        # Nothing is to be sent a second time by a press that comes too late. The keyboard goes on from the letter's
        # button, as it does from a way on that goes while it has the focus. Only reached (the control), menu and focus stay.
        self.node(r"""
const reached = {rung_at: START + 12}, taken = {outcome: "claimed", claimed_at: START + 21};
run(async () => {
  for (const [over, opened, stays] of [[reached, true, true], [taken, true, false], [reached, false, true], [taken, false, false]]) {
    now = (START + 20) * 1000;
    record({});
    const page = await start();
    ways()[0].focus();
    if (opened) await press(page, ways()[0]);
    assert.equal(Boolean(menu()), opened);
    record(over);
    await window.DotBridgeV2.refresh();
    await page.settle();
    assert.equal(Boolean(menu()), opened && stays);
    const at = document.activeElement;
    assert.ok(!stays ? at === main() : opened ? menu().contains(at) : at === ways()[0], JSON.stringify([over, opened]));
  }
  // Gone with time or an answer, not with the letter: the same.
  for (const opened of [true, false]) {
    [now, rows] = [(START + 20) * 1000, [session(1), session(2)]];
    record({});
    const page = await start();
    ways()[0].focus();
    if (opened) await press(page, ways()[0]);
    rows = [session(1)];
    window.dispatchEvent(page.event("focus"));
    await page.settle();
    assert.deepEqual([offered(), menu()], [["New session"], null]);
    assert.ok(document.activeElement === main());
  }
});
""")

    def test_a_device_messages_line_stays_as_it_was(self):
        # Without the letter's options: text and the handoff file's link, whatever the record. With them (the control)
        # the line follows its session.
        self.node(r"""
run(async () => {
  await start();
  const r = {id: "r", at: START, target: "claude-cli", label: "Claude Code CLI", mode: "running", outcome: "queued_for_session", note: true};
  const make = opts => window.DotBridgeHandoff.recordLine(r, () => {}, opts);
  assert.deepEqual([make().className, make().children.map(el => el.className)], ["msg-handoff", ["msg-handoff-text", "link-btn msg-handoff-note"]]);
  assert.ok(text(make()).startsWith("Handed to a running session, waiting for its next prompt"));
  assert.equal(make({key: "k", group: "o/g", onGo() {}}).className, "msg-handoff is-session");
});
""")


class DialogTests(SessionTest):
    def test_the_default_session_is_chosen_beforehand_and_the_way_goes_with_it(self):
        self.node(r"""
rows = [session(1), session(2), session(3, {can_wake: false})];
const selects = () => dialog().querySelectorAll("select");
const pick = (page, el, value) => { el.value = value; page.fire(el, "change"); };
const ask = async over => { asked = []; saved = null; const page = await start(over); await press(page, main()); return page; };
run(async () => {
  let page = await ask();
  assert.deepEqual(selects().map(s => s.value), ["claude-cli", "running", id(1)]);
  const listed = selects()[2].options.map(text);
  assert.deepEqual(selects()[2].options.map(o => o.value), [id(1), id(2), id(3), ""]);       // "the next to speak" last
  assert.ok(listed[0].startsWith("Work 1 (default) · last prompt ") && listed[0].endsWith(" · c0ffee01"), listed[0]);
  assert.ok(listed[1].startsWith("Work 2 · last prompt ") && listed[2].startsWith("Work 3 · sees it once you say something there · "));
  assert.equal(always().disabled, false);                               // one press goes there as well, later
  pick(page, selects()[2], id(2));
  assert.equal(always().disabled, true);
  assert.equal(always().closest("label").title, "Later, one press goes to the default session (or a new one), not the one chosen here");
  pick(page, selects()[1], "new");                                      // nor a new one, while there is a default one
  assert.equal(always().disabled, true);
  goTo(page, "codex");                                                  // that can only open a new one
  assert.equal(always().disabled, false);
  goTo(page, "claude-cli");
  pick(page, selects()[1], "running");
  assert.deepEqual([selects()[2].value, always().disabled], [id(2), true]);
  await confirm(page);
  assert.deepEqual(asked, [["claude-cli", "running", id(2)]]);

  // Another target and back: what the user chose stays; before that, what is chosen for them.
  page = await ask();
  goTo(page, "codex");
  assert.deepEqual([selects()[1].value, selects()[1].disabled], ["new", true]);
  goTo(page, "claude-cli");
  assert.deepEqual(selects().slice(1).map(s => s.value), ["running", id(1)]);
  pick(page, selects()[1], "new");
  goTo(page, "codex");
  goTo(page, "claude-cli");
  assert.equal(selects()[1].value, "new");
  await confirm(page);
  assert.deepEqual(asked, [["claude-cli", "new"]]);                       // said, not left to the backend

  page = await ask();
  pick(page, selects()[2], "");
  await confirm(page);
  assert.deepEqual(asked, [["claude-cli", "running"]]);

  // No default session, or no hooks for it: a new one, as before.
  for (const set of [{rows: [session(4, {can_wake: false, open: null})]}, {rows: [session(1)], hooks: false}]) {
    [rows, hooks] = [set.rows, set.hooks !== false];
    page = await ask();
    assert.equal(selects()[1].value, "new");
    await confirm(page);
    assert.deepEqual(asked, [["claude-cli", "new"]]);
  }
  // A target with no such ways gets none.
  page = await ask();
  goTo(page, "file");
  await confirm(page);
  assert.deepEqual(asked, [["file"]]);
});
""")

    def test_a_chosen_session_that_has_ended_gives_way_to_the_default_one(self):
        # Said to be gone when it was confirmed: the sessions are listed again without it. One still open stays chosen
        # (the control: it was the default that ended).
        self.node(r"""
run(async () => {
  for (const [left, then] of [[[session(1), session(3)], id(1)], [[session(2, {default: true}), session(3)], id(2)]]) {
    [saved, asked, rows] = [null, [], [session(1), session(2), session(3)]];
    const page = await start({handoff_confirm: (_token, ...rest) => {
      asked.push(rest);
      rows = left;
      return {ok: false, code: "session_gone", error: "That session has ended.", results: []};
    }});
    await press(page, main());
    const session_ = () => dialog().querySelectorAll("select")[2];
    session_().value = id(2);
    page.fire(session_(), "change");
    await confirm(page);
    assert.deepEqual([asked, errors()], [[["claude-cli", "running", id(2)]], ["That session has ended."]]);
    assert.deepEqual([session_().value, session_().options.map(o => o.value)], [then, left.map(s => s.id).concat("")]);
  }
});
""")

    def test_several_groups_each_go_to_their_default_session(self):
        # One group has one, the other none: "running" is chosen, says what becomes of each, and leaves the way to the
        # backend. "A new session" is said to it (the control). The other group has no hooks: it can go all the same.
        self.node(r"""
const refs = [{group: "o/g", filename: "2.md"}, {group: "o/h", filename: "5.md"}];
const two = asks => { const p = backend().handoff_preview(asks); p.groups[0].running_hooks = true;
  return Object.assign(p, {sessions: [session(1)]}); };
run(async () => {
  for (const [way, args] of [["running", ["claude-cli"]], ["new", ["claude-cli", "new"]]]) {
    [asked, saved] = [[], "claude-cli"];
    const page = await start({handoff_preview: two});
    window.DotBridgeHandoff.open({key: "k", refs});
    await page.settle();
    const mode = dialog().querySelectorAll("select")[1];
    assert.equal(mode.value, "running");
    assert.ok(text(dialog().querySelector(".handoff-running")).includes(
      "A group with a default session goes to that session, a group without one to a new session"));
    assert.equal(dialog().querySelector(".device-modal-confirm").disabled, false);
    mode.value = way;
    page.fire(mode, "change");
    await confirm(page);
    assert.deepEqual(asked, [args], way);
  }
});
""")

    def test_only_a_target_that_reaches_no_session_says_so(self):
        # Claude's desktop app reaches running sessions too: the sentence that sends the user to the clipboard is for
        # the others.
        self.node(r"""
OPTIONS.unshift(Object.assign(target("claude", "Claude", "app", "unverified"), {modes: ["new", "running"]}));
run(async () => {
  saved = null;
  const page = await start();
  await press(page, main());
  const said = () => dialog().querySelector(".handoff-mode-row select").title;
  goTo(page, "claude");
  assert.equal(said(), "");
  goTo(page, "codex");
  assert.ok(said().includes("choose Copy the handoff prompt"));
});
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class PreviewTests(PageTest):
    def test_the_browser_preview_plays_each_story(self):
        # ?running= : the sessions, and what a letter meets there. Timers run by hand, one step after another.
        self.node(BACK + SPLIT + r"""
let now = 1767315600000;
Date.now = () => now;
const words = () => { const all_ = all(".ai-digest .msg-handoff"); return text(all_[all_.length - 1].querySelector(".msg-handoff-text")).split(" · ")[0]; };
const offered = () => all(".msg-handoff-way").filter(b => !b.classList.contains("is-unseen")).length;
run(async () => {
  for (const [name, steps_] of Object.entries({
      quick: [[1, /^Waiting for/, 0], [2, /^Picked up by/, 0]],
      busy: [[1, /^Waiting for/, 0], [5, /reads it when done$/, 0], [11, /reads it when done$/, 2], [21, /^Picked up by/, 0]],
      silent: [[5, /^Waiting for/, 0], [11, /^Waiting for/, 2], [90, /^Waiting for/, 2]],
      closed: [[3, /^Waiting for/, 0], [5, /closed without it$/, 2]]})) {
    now = 1767315600000;
    const begun = now;
    const page = openPage("chat.html", {search: "?preview=1&lang=en&handoff=cli&running=" + name, hash: ""});
    await page.ready;
    await page.settle();
    page.fire(more(), "click");
    await page.settle();
    assert.equal(menu().querySelectorAll(".handoff-session-name").length, 4);
    page.fire(more(), "click");
    const due = [];                                                     // the page's timers, each at its own moment
    const later = global.setTimeout;
    global.setTimeout = (fn, ms) => { const t = {fn, at: now + (ms || 0)}; due.push(t); return t; };
    global.clearTimeout = t => { const at = due.indexOf(t); if (at !== -1) due.splice(at, 1); };
    page.fire(main(), "click");
    await page.settle();
    assert.ok(toast().startsWith("Sent to the session “"), toast());
    for (const [seconds, said, ways] of steps_) {
      const until = begun + seconds * 1000;
      for (;;) {
        const next = due.filter(t => t.at <= until).sort((a, b) => a.at - b.at)[0];
        if (!next) break;
        due.splice(due.indexOf(next), 1);
        now = Math.max(now, next.at);
        next.fn();
        await page.settle();
      }
      now = until;
      await page.settle();
      assert.match(words(), said, name + " " + seconds);
      assert.equal(offered(), ways, name + " " + seconds);
    }
    global.setTimeout = later;
  }
});
""")


if __name__ == "__main__":
    unittest.main()
