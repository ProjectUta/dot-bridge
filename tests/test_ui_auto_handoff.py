"""Letters handed to the AI automatically, on the pages: a group's dialog (its switch, the people it trusts, why nothing
can be sent now), the switch in the settings that pauses all of it, and what a letter's card says: sent by itself, or why
not.

Node runs the real pages in tests/fake_dom.js with a fake backend, as in tests/test_ui_in_place.py. There is no layout
there: what keeps the places is read in the style sheet, and was measured in a browser.
"""
import shutil
import unittest

from tests.i18n_node import assert_switch_matches_direct, page_dump
from tests.test_ui_handoff_default import BACK, SPLIT
from tests.test_ui_handoff_session import OPEN
from tests.test_ui_in_place import CHAT, SIDEBAR, PageTest
from tests.ui_css import rules, sheet

# auto: what client_auto_handoff answers for the group o/a. saves: what was asked to be saved. answer: how a save is met.
AUTO = r"""
snapshot.groups[0].auto_handoff = true;
let auto = {ok: true, group: "o/a", on: true, paused: false, members: [{name: "ann", trusted: true}, {name: "bob", trusted: false}],
  ready: true, why: null};
let answer = null, prefs = {ok: true, auto_handoff_paused: false, auto_handoff_used: true};
const saves = [], prefSaves = [], asked = [];
const save = (on, names) => { Object.assign(auto, {on, members: auto.members.map(m => ({name: m.name, trusted: names.includes(m.name)}))});
  return copy(auto); };
const start = async (over, lang) => {
  snapshot.language = lang || "en";
  const page = sidebar(Object.assign({
    client_handshake: () => ({ok: true, language: lang || "en"}),
    get_settings: () => Object.assign(copy(settings), {language: lang || "en"}),
    client_auto_handoff: group => { asked.push(group); return copy(auto); },
    client_set_auto_handoff: (group, on, names) => { saves.push([group, on, copy(names)]); return answer ? answer(on, names) : save(on, names); },
    client_preferences: () => copy(prefs),
    client_set_preferences: values => { prefSaves.push(copy(values)); return answer ? answer() : {ok: true}; },
    client_workdir_candidates: group => ({ok: true, group, candidates: [], session_hooks: true, running_hooks: false})}, over || {}));
  await page.ready;
  await page.settle();
  return page;
};
const press = async (page, el) => { page.fire(el, "click"); await page.settle(); };
const openMenu = async (page, row) => { await press(page, all("#group-nav-list .group-more-btn")[row || 0]);
  return all("#group-context-menu .group-menu-item"); };
const subOf = el => text(el.querySelector(".group-menu-sub"));
const labelOf = el => { const words = text(el.querySelector(".group-menu-text")); return words.slice(0, words.length - subOf(el).length); };
const openAuto = async (page, row) => press(page, (await openMenu(page, row)).find(el => /^(Hand to AI automatically|自动交给 AI|AI に自動で渡す)…$/.test(labelOf(el))));
const box = () => one(".auto-dialog");
const toggle = () => box().querySelector(".switch-btn");
const isOn = () => [toggle().classList.contains("is-on"), toggle().getAttribute("aria-checked")];
const ticks = () => box().querySelectorAll(".auto-person").map(row => [text(row), row.querySelector("input").checked]);
const tick = async (page, name) => { const input = box().querySelectorAll(".auto-person").find(row => text(row) === name).querySelector("input");
  input.checked = !input.checked; page.fire(input, "change"); await page.settle(); };
const seen = el => !el.classList.contains("is-unseen") && !el.classList.contains("is-hidden-el");
const why = () => { const el = box().querySelector(".auto-why"), button = el.querySelector("button");
  return seen(el) ? [text(el.querySelector(".device-dialog-hint")), seen(button) ? text(button) : null] : null; };
const nobody = () => seen(box().querySelector(".auto-none-ticked"));
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class DialogTests(PageTest):
    def node(self, script):
        super().node(SIDEBAR + AUTO + script)

    def test_the_menu_opens_the_dialog_and_says_whether_it_is_on(self):
        self.node(r"""
run(async () => {
  const page = await start();
  const labels = [];
  for (const row of [0, 1]) {
    const items = await openMenu(page, row), at = items.findIndex(el => labelOf(el) === "Hand to AI automatically…");
    assert.equal(labelOf(items[at - 1]), "Mute this group…");
    labels.push(subOf(items[at]));
  }
  assert.deepEqual(labels, ["On", ""]);
  // Changed elsewhere, the menu of the next press has it, and nothing on the group's row says so.
  const row = text(all("#group-nav-list .group-more-btn")[1].parentNode);
  snapshot.groups[1].auto_handoff = true;
  await window.DotBridgeV2.refresh();
  await page.settle();
  await openMenu(page, 0);                           // the other one's was open
  assert.equal(subOf((await openMenu(page, 1)).find(el => labelOf(el) === "Hand to AI automatically…")), "On");
  assert.equal(text(all("#group-nav-list .group-more-btn")[1].parentNode), row);
  await openAuto(page);
  assert.deepEqual([asked, text(box().querySelector(".device-modal-title"))], [["o/a"], "Hand to AI automaticallyAlpha"]);
});
""")

    def test_without_a_claude_code_the_menu_does_not_offer_it(self):
        self.node(r"""
run(async () => {
  const page = await start(), there = async row => (await openMenu(page, row)).some(el => labelOf(el) === "Hand to AI automatically…");
  assert.deepEqual([await there(0), await there(1)], [true, true]);
  snapshot.auto_handoff_offered = false;
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual([await there(0), await there(1)], [true, false]);   // on already: there to be turned off
});
""")

    def test_what_it_says_in_each_language(self):
        self.node(r"""
const SAY = {
  zh: ["勾选的人发来的低风险信，会自动送进这个群正开着的 Claude Code 会话。AI 读完先说要点，改文件、回信之前等你点头；信仍算没读。",
       "自动交给 AI", "低风险只是 AI 的判断，可能看错。", "会话要是开着“跳过权限确认”，它读信之后什么都能做。", "还没勾人，不会送。", "关闭"],
  en: ["Hand to AI automatically", "Close"], ja: ["AI に自動で渡す", "閉じる"]};
run(async () => {
  for (const lang of ["zh", "en", "ja"]) {
    const page = await start({}, lang);
    await openAuto(page);
    const words = text(box());
    for (const said of SAY[lang]) assert.ok(words.includes(said), lang + ": " + said);
    if (lang === "en") assert.ok(!/[\u4e00-\u9fff]/.test(words), words);
  }
});
""")

    def test_each_press_is_saved_at_once(self):
        self.node(r"""
run(async () => {
  const page = await start();
  await openAuto(page);
  assert.deepEqual([ticks(), isOn(), nobody()], [[["ann", true], ["bob", false]], [true, "true"], false]);
  assert.deepEqual(box().querySelectorAll(".device-modal-footer button").map(text), ["Close"]);   // nothing to confirm
  await tick(page, "bob");
  await tick(page, "ann");
  await tick(page, "bob");
  assert.deepEqual([saves, nobody()], [[["o/a", true, ["ann", "bob"]], ["o/a", true, ["bob"]], ["o/a", true, []]], true]);
  // Off: grey, still there to be ticked, and what is ticked is kept.
  await press(page, toggle());
  assert.deepEqual([isOn(), nobody()], [[false, "false"], false]);
  assert.ok(box().querySelector(".auto-people").classList.contains("is-off"));
  assert.ok(box().querySelectorAll(".auto-person input").every(el => !el.disabled));
  await tick(page, "ann");
  assert.deepEqual(saves.slice(3), [["o/a", false, []], ["o/a", false, ["ann"]]]);
  assert.equal(toast(), "");
});
""")

    def test_one_that_fails_goes_back_and_says_why(self):
        self.node(r"""
run(async () => {
  const page = await start();
  await openAuto(page);
  for (const [met, words] of [[() => ({ok: false, error: "The disk is full."}), "The disk is full."],
                              [() => ({ok: false}), "Could not save; changed back to what it was"],
                              [() => { throw new Error("x"); }, ""]]) {
    answer = met;
    await tick(page, "bob");
    await press(page, toggle());
    assert.deepEqual([ticks(), isOn()], [[["ann", true], ["bob", false]], [true, "true"]]);
    assert.ok(toast().includes(words) && toast(), toast());
  }
  answer = null;                      // the control: the same press, saved
  await tick(page, "bob");
  assert.deepEqual(ticks(), [["ann", true], ["bob", true]]);
});
""")

    def test_what_is_pressed_while_a_save_is_out_goes_with_the_next(self):
        self.node(r"""
run(async () => {
  const page = await start();
  await openAuto(page);
  const first = defer();
  answer = (on, names) => saves.length === 1 ? first.promise : save(on, names);
  await tick(page, "bob");
  await tick(page, "ann");
  await press(page, toggle());
  // The page comes to be drawn again meanwhile: what was pressed stays.
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual([saves.length, ticks(), isOn()], [1, [["ann", false], ["bob", true]], [false, "false"]]);
  first.resolve(save(true, ["ann", "bob"]));
  await page.settle();
  assert.deepEqual([saves.slice(1), ticks(), isOn()], [[["o/a", false, ["bob"]]], [["ann", false], ["bob", true]], [false, "false"]]);
});
""")

    def test_an_open_dialog_follows_what_changes_elsewhere(self):
        self.node(r"""
run(async () => {
  const page = await start();
  await openAuto(page);
  const rows = box().querySelectorAll(".auto-person");
  assert.equal(why(), null);
  Object.assign(auto, {ready: false, why: "no_session"});
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(why()[1], null);
  assert.ok(same(box().querySelectorAll(".auto-person"), rows));        // the same people: their rows stay
  auto.members.push({name: "cid", trusted: false});
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(ticks().map(row => row[0]), ["ann", "bob", "cid"]);
  // Closed, it asks no more.
  await press(page, box().querySelectorAll(".device-modal-footer button")[0]);
  const count = asked.length;
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual([box(), asked.length], [null, count]);
});
""")

    def test_why_it_cannot_send_now_and_the_way_to_the_folder(self):
        self.node(r"""
const BUTTON = {no_workspace: "Link a working folder…", hooks_off: "Turn it on…"};
run(async () => {
  const page = await start(), told = [];
  await openAuto(page);
  for (const code of ["no_workspace", "hooks_off", "no_analysis", "not_github", "muted", "group_alert", "no_session"]) {
    Object.assign(auto, {ready: false, why: code});
    await window.DotBridgeV2.refresh();
    await page.settle();
    assert.equal(why()[1], BUTTON[code] || null, code);
    told.push(why()[0]);
  }
  auto.paused = true;                                // paused in the settings: that is what is said first
  await window.DotBridgeV2.refresh();
  await page.settle();
  told.push(why()[0]);
  assert.deepEqual([new Set(told).size, told.every(Boolean)], [8, true]);
  // The button goes to the working folder card, which has the tick of the hooks to be turned on.
  Object.assign(auto, {paused: false, why: "hooks_off"});
  snapshot.groups[0].workdir = "/w";
  await window.DotBridgeV2.refresh();
  await page.settle();
  await press(page, box().querySelector(".auto-why button"));
  const row = () => [seen($("workdir-running-row")), $("workdir-running").checked, $("workdir-running").disabled, seen($("workdir-running-desc"))];
  assert.deepEqual([box(), $("workdir-card").classList.contains("is-open"), row()], [null, true, [true, false, false, true]]);
  // Opened from the menu (the control), the card has no such tick while the folder has none of the hooks.
  await press(page, $("close-workdir-btn"));
  await press(page, (await openMenu(page)).find(el => labelOf(el) === "Working folder…"));
  assert.deepEqual([$("workdir-card").classList.contains("is-open"), row()], [true, [false, false, true, false]]);
});
""")

    def test_names_are_only_ever_text_and_alone_in_a_group_there_is_a_sentence(self):
        self.node(r"""
const evil = "<img src=x onerror=alert(1)>", long = "a".repeat(39);
run(async () => {
  snapshot.groups[0].label = evil;
  auto.members = [{name: evil, trusted: true}, {name: long, trusted: false}];
  const page = await start();
  await openAuto(page);
  assert.deepEqual([ticks(), box().querySelectorAll("img").length], [[[evil, true], [long, false]], 0]);
  assert.deepEqual(box().querySelectorAll(".auto-person-name").map(el => el.title), [evil, long]);
  assert.ok(text(box().querySelector(".device-modal-title")).endsWith(evil));
  auto.members = [];
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual([ticks(), nobody(), text(box().querySelector(".auto-people-list"))],
                   [[], false, "There is nobody else in this group yet."]);
});
""")

    def test_an_answer_asked_for_before_a_press_does_not_undo_it(self):
        self.node(r"""
run(async () => {
  const old = defer();
  let hold = false;
  const page = await start({client_auto_handoff: () => hold ? old.promise : copy(auto)});
  await openAuto(page);
  const before = copy(auto);
  hold = true;
  await window.DotBridgeV2.refresh();
  await page.settle();
  hold = false;
  await press(page, toggle());                       // off, and saved
  assert.deepEqual(isOn(), [false, "false"]);
  old.resolve(before);                               // what stood before the press
  await page.settle();
  assert.deepEqual(isOn(), [false, "false"]);
});
""")

    def test_a_save_that_fails_takes_what_was_pressed_meanwhile_back_too(self):
        self.node(r"""
run(async () => {
  const page = await start();
  await openAuto(page);
  const out = defer();
  answer = () => out.promise;
  await tick(page, "bob");
  await press(page, toggle());
  out.resolve({ok: false, error: "The disk is full."});
  await page.settle();
  assert.deepEqual([saves.length, ticks(), isOn(), toast()], [1, [["ann", true], ["bob", false]], [true, "true"], "The disk is full."]);
});
""")

    def test_it_does_not_come_over_what_was_opened_meanwhile(self):
        self.node(r"""
const isOpen = id => $(id).classList.contains("is-open");
run(async () => {
  for (const [what, call] of [["dialog", "client_auto_handoff"], ["settings", "client_preferences"]]) {
    for (const other of [false, true]) {               // nothing else opened (the control): it comes
      const late = defer();
      const page = await start({[call]: () => late.promise});
      if (what === "dialog") await openAuto(page);
      else await press(page, $("open-settings-btn"));
      if (other) await press(page, (await openMenu(page, 1)).find(el => labelOf(el) === "Working folder…"));
      late.resolve(what === "dialog" ? copy(auto) : copy(prefs));
      await page.settle();
      assert.deepEqual([isOpen("workdir-card"), what === "dialog" ? box() !== null : isOpen("settings-card")], [other, !other], what);
    }
  }
});
""")

    def test_it_asks_again_on_coming_back_and_goes_with_its_group(self):
        self.node(r"""
run(async () => {
  const page = await start();
  const back = async () => { window.dispatchEvent({type: "focus"}); await page.settle(); };
  await back();
  assert.equal(asked.length, 0);                     // no dialog (the control): nothing is asked
  await openAuto(page);
  Object.assign(auto, {ready: false, why: "no_session"});
  await back();
  assert.deepEqual([asked.length, why() !== null], [2, true]);
  const other = snapshot.groups.pop();               // another group left (the control): it stays
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.ok(box() !== null);
  snapshot.groups[0] = other;                        // its own
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(box(), null);
});
""")

    def test_it_does_not_open_when_the_group_cannot_be_read(self):
        self.node(r"""
run(async () => {
  const page = await start({client_auto_handoff: () => ({ok: false, error: "No such group."})});
  await openAuto(page);
  assert.deepEqual([box(), toast()], [null, "No such group."]);
});
""")

    def test_nothing_in_it_moves(self):
        # What comes and goes is only made unseen, and the line of why keeps room for two lines; names stay on one.
        found = dict(rules(sheet("dotbridge.css")))
        self.assertIn("visibility: hidden;", found[".auto-none-ticked.is-unseen,\n.auto-why.is-unseen"])
        self.assertIn("min-height: 36px;", found[".auto-why"])
        for selector in (".auto-person-name", ".auto-dialog-group"):
            self.assertIn("text-overflow: ellipsis;", found[selector])
            self.assertIn("white-space: nowrap;", found[selector])


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class SettingsTests(PageTest):
    def node(self, script):
        super().node(SIDEBAR + AUTO + r"""
const row = () => $("setting-auto-pause"), pause = () => $("setting-auto-pause-btn");
const paused = () => [pause().classList.contains("is-on"), pause().getAttribute("aria-checked")];
const openSettings = async page => { page.fire($("close-settings-btn"), "click"); await page.settle();
  page.fire($("open-settings-btn"), "click"); await page.settle(); };
""" + script)

    def test_the_pause_is_there_only_where_it_means_something(self):
        self.node(r"""
run(async () => {
  const seenWith = [];
  for (const [used, stopped] of [[false, false], [true, false], [false, true]]) {
    prefs = {ok: true, auto_handoff_paused: stopped, auto_handoff_used: used};
    const page = await start();
    await openSettings(page);
    seenWith.push([seen(row()), paused()[0]]);
  }
  assert.deepEqual(seenWith, [[false, false], [true, false], [true, true]]);
});
""")

    def test_it_pauses_at_once_and_goes_back_when_that_fails(self):
        self.node(r"""
run(async () => {
  prefs = {ok: true, auto_handoff_paused: true, auto_handoff_used: false};
  const page = await start();
  await openSettings(page);
  await press(page, pause());
  // Off again: nothing uses it any more, but the row stays under the hand until the settings open next time.
  assert.deepEqual([prefSaves, paused(), seen(row())], [[{auto_handoff_paused: false}], [false, "false"], true]);
  answer = () => ({ok: false, error: "The disk is full."});
  await press(page, pause());
  assert.deepEqual([paused(), toast()], [[false, "false"], "The disk is full."]);
  prefs.auto_handoff_paused = false;
  await openSettings(page);
  assert.equal(seen(row()), false);
});
""")

    def test_a_pause_leaves_the_instructions_files_as_they_are_now(self):
        self.node(r"""
run(async () => {
  let files = ["/a/CLAUDE.local.md"], hold = null;
  const page = await start({client_preferences: () => { const said = Object.assign(copy(prefs), {project_instructions: files.length > 0, project_instructions_files: files.slice()});
      return hold ? hold.promise.then(() => said) : said; },
    client_set_preferences: values => { if ("project_instructions" in values) files = []; else Object.assign(prefs, values); return {ok: true}; }});
  await press(page, $("open-settings-btn"));
  const late = hold = defer();
  await press(page, $("setting-proj-rules-btn"));
  hold = null;
  await press(page, $("setting-auto-pause-btn"));
  late.resolve();
  await page.settle();
  assert.equal($("setting-auto-pause-btn").getAttribute("aria-checked"), "true");
  assert.ok($("setting-proj-rules-files-wrap").classList.contains("is-hidden-el"));
});
""")


# A letter's line: OPEN's page, clock and record; held puts why the letter did not go by itself on it.
LINE = r"""
const SAY = {en: {waiting: "Handed to “Work 1” automatically, waiting for it", busy: "“Work 1” reads it when done",
    claimed: "Auto-handed to AI, “Work 1”", unread: "; you mark it as read"},
  zh: {waiting: "自动交给会话「Work 1」，等它来取", busy: "会话「Work 1」正忙，办完就会看", claimed: "已自动交给 AI，会话「Work 1」", unread: "，你看过再标已读"},
  ja: {waiting: "「Work 1」に自動で渡し、受け取り待ち", busy: "「Work 1」の作業後に読みます", claimed: "AI に自動で渡しました：「Work 1」",
    unread: "。確認したら既読にしてください"}};
const auto = over => record(Object.assign({origin: "auto"}, over));
const held = (code, who) => { chat.messages[1].handoffs = []; chat.messages[1].auto_held = code ? {code, who: who || null} : null; };
const whole = () => text(line().querySelector(".msg-handoff-text"));
const actions = () => all(".msg-actions .btn-soft").map(text);
const again = async page => { await window.DotBridgeV2.refresh(); await page.settle(); };
const speak = lang => ({client_handshake: () => ({ok: true, language: lang}),
  get_state: () => ({ok: true, language: lang, handoff_targets: targets()})});
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class CardTests(PageTest):
    def node(self, script):
        super().node(CHAT + BACK + SPLIT + OPEN + LINE + script)

    def test_a_letter_that_went_by_itself_says_how_it_stands(self):
        self.node(r"""
run(async () => {
  for (const lang of ["en", "zh", "ja"]) {
    const say = SAY[lang];
    now = START * 1000;
    auto();
    const page = await start(speak(lang));
    assert.equal(said(), say.waiting);
    auto({rung_at: START + 1});
    await again(page);
    await pass(page, 3);                             // 2 seconds after it was reached
    assert.equal(said(), say.waiting);
    await pass(page, 1);
    assert.equal(said(), say.busy);
    auto({rung_at: START + 1, outcome: "claimed", claimed_at: START + 60});
    await again(page);
    assert.ok(whole().startsWith(say.claimed + " · ") && whole().endsWith(say.unread), whole());
    assert.equal(line().querySelector(".msg-handoff-text").title, whole());
    // Read: nothing is left to the user.
    Object.assign(chat.messages[1], {pending: false, unread: false, queue_key: null, read_by_me: true});
    await again(page);
    assert.ok(whole().startsWith(say.claimed + " · ") && !whole().includes(say.unread), whole());
    Object.assign(chat.messages[1], {pending: true, unread: true, queue_key: "q2", read_by_me: undefined});
  }
});
""")

    def test_it_has_no_ways_on_and_keeps_the_letters_three_actions(self):
        self.node(r"""
run(async () => {
  auto();
  let page = await start();
  const buttons = actions();
  await pass(page, 60);
  assert.deepEqual([ways().length, line().querySelectorAll(".msg-handoff-ways").length], [0, 0]);
  assert.deepEqual([split() !== null, main().disabled], [true, false]);
  assert.ok(buttons.includes("Mark as read") && buttons.includes("Add reply"), buttons.join());
  // Sent by the user (the control): the same clock offers the two ways.
  now = START * 1000;
  record();
  page = await start();
  await pass(page, 60);
  assert.deepEqual([offered(), actions()], [["Other session", "New session"], buttons]);
});
""")

    def test_why_a_letter_did_not_go_by_itself(self):
        self.node(r"""
run(async () => {
  const page = await start(), told = [];
  assert.equal(whole(), "");
  for (const code of ["pusher_other", "pusher_unknown", "risk", "no_analysis", "group_alert", "no_workspace", "hooks_off", "no_session", "paused", "many"]) {
    held(code, code === "pusher_other" ? "mallory" : null);
    await again(page);                               // only that changed: the card shows it
    told.push(whole());
    assert.deepEqual([line().classList.contains("is-warn"), line().querySelector(".msg-handoff-text").title],
                     [code === "pusher_other", whole()], code);
  }
  assert.deepEqual([new Set(told).size, told.every(Boolean)], [10, true]);
  assert.equal(told[0], "Not handed to AI automatically: the letter says ann, but mallory pushed it.");
  for (const code of ["earlier", "wait", "constructor", null]) {
    held(code);
    await again(page);
    assert.deepEqual([whole(), line().classList.contains("is-held")], ["", false], String(code));
  }
  // Once it was handed off, that is what the line says.
  held("risk");
  auto();
  await again(page);
  assert.deepEqual([said(), line().classList.contains("is-held")], [SAY.en.waiting, false]);
  // None took it, and it may go again: as if it had not gone. When it does not go again, what became of it is said.
  for (const code of ["session_ended", "expired", "withdrawn_off"]) {
    auto({outcome: "unclaimed", code: code});
    chat.messages[1].auto_held = {code: "paused", who: null};   // held would take the record away
    await again(page);
    assert.deepEqual([whole(), line().classList.contains("is-held")],
                     ["Handing to AI automatically is paused.", true], code);
    chat.messages[1].auto_held = {code: "wait", who: null};
    await again(page);
    assert.equal(whole(), "", code);
    chat.messages[1].auto_held = null;
    await again(page);
    assert.ok(whole().length > 20 && !line().classList.contains("is-held"), code + ": " + whole());
  }
  assert.ok(whole().startsWith("Taken back before a session picked it up: no longer handed to AI automatically"), whole());
  // What the user sent says what became of it whatever this says (the control).
  chat.messages[1].auto_held = {code: "paused", who: null};
  record({outcome: "unclaimed", code: "expired"});
  await again(page);
  assert.ok(whole().startsWith("No session picked it up in 24 hours"), whole());
});
""")

    def test_only_the_line_is_drawn_again_when_the_reason_changes(self):
        self.node(r"""
run(async () => {
  held("no_session");
  const page = await start();
  const parts = () => [".msg-title", ".ai-digest", ".msg-actions", ".msg-actions .btn-soft"].map(s => line().closest(".msg-card").querySelector(s));
  const before = parts(), words = whole();
  held("pusher_other", "mallory");
  await again(page);
  assert.ok(whole() !== words && line().classList.contains("is-warn"));
  assert.ok(same(parts(), before));
  held("wait");
  await again(page);
  assert.deepEqual([whole(), line().classList.contains("is-warn"), line().classList.contains("is-held")], ["", false, false]);
  assert.ok(same(parts(), before));
});
""")

    def test_names_in_that_line_are_only_ever_text(self):
        self.node(r"""
const evil = "<img src=x onerror=alert(1)>";
run(async () => {
  held("pusher_other", evil);
  const page = await start();
  assert.ok(whole().includes(evil));
  assert.equal(line().querySelectorAll("img").length, 0);
  assert.deepEqual(line().querySelectorAll("bdi").map(text), ["ann", evil]);
});
""")

    def test_the_line_takes_one_line_and_nothing_moves(self):
        found = dict(rules(sheet("dotbridge.css")))
        self.assertEqual([body.strip() for selector, body in rules(sheet("dotbridge.css")) if selector == ".msg-handoff.is-held"],
                         ["flex-wrap: nowrap;", "align-items: flex-start;"])   # the second in a narrow window
        self.assertIn("overflow: hidden", found[".msg-handoff.is-held > .msg-handoff-text"])
        self.assertIn("color: var(--amber-text)", found[".msg-handoff.is-warn"])
        # A narrow window keeps two lines for it: it may take both there, and there only, each name still on one.
        narrow = [block for block in sheet("dotbridge.css").split("@media (max-width: 560px) {")[1:]
                  if block.lstrip().startswith(".msg-handoff.is-held")]
        self.assertEqual(len(narrow), 1)
        self.assertIn("white-space: normal", dict(rules(narrow[0]))[".msg-handoff.is-held .msg-handoff-words"])
        self.assertIn("white-space: nowrap", dict(rules(narrow[0]))[".msg-handoff.is-held bdi.msg-handoff-name"])
        self.assertIn("white-space: pre;", found[".msg-handoff-words"])


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class PreviewTests(unittest.TestCase):
    def test_a_language_switch_reads_like_the_page_opened_in_that_language(self):
        cases = {("drawer.html", "auto=hooks_off&open=auto"): "Turn it on…",
                 ("drawer.html", "auto=paused&open=settings&page=signin"): "Pause handing to AI automatically",
                 ("chat.html", "auto=on&focus=a3"): "Not handed to AI automatically: cannot tell who pushed it."}
        assert_switch_matches_direct(self, list(cases))
        for (page, query), words in cases.items():       # and what is compared is on the page
            self.assertIn(words, " ".join(page_dump(page, query, "en", "direct")["texts"]))


if __name__ == "__main__":
    unittest.main()
