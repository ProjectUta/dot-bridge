"""The default handoff target on the pages: what the button of a letter or a device message says and does with it, the
menu that changes it, and the sidebar's line and setting, which follow a change made anywhere.

Node runs the real pages in tests/fake_dom.js with a fake backend (or the preview data of mock.js), as in
tests/test_ui_in_place.py. There is no layout there: that nothing moves is checked by the widths the button keeps.
"""
import json
import re
import shutil
import unittest

from swall import richtext
from tests.test_ui_in_place import CHAT, SIDEBAR, PageTest
from tests.ui_css import rules, sheet

# A device with two AI tools. saved is what the backend keeps; steps is what the pages asked of it, in order.
BACK = r"""
const target = (id, label, kind, folder) => ({id, label, kind, folder, logged_in: null,
  modes: [kind === "file" ? "folder" : kind === "clipboard" ? "clipboard" : "new"]});
const OPTIONS = [target("claude-cli", "Claude Code CLI", "cli", "yes"), target("codex", "Codex", "app", "yes"),
                 target("file", "Just open the handoff folder", "file", "no"),
                 target("clipboard", "Copy the handoff prompt", "clipboard", "no")];
let saved = "claude-cli", folder = "linked", steps = [];
const targets = () => {
  const here = OPTIONS.some(o => o.id === saved);
  return {options: copy(OPTIONS), default: here ? saved : null, default_missing: here ? null : saved,
          default_missing_label: here || !saved ? null : "Antigravity CLI", suggested: "claude-cli"};
};
const OUTCOMES = {file: "folder", clipboard: "clipboard", codex: "prefilled", "claude-cli": "started"};
const label = id => OPTIONS.find(o => o.id === id).label;
const handed = (id, over) => Object.assign({ok: true, target: {id, label: label(id)}, mode: "new", blocked: [], groups: ["o/g"],
  results: [{group: "o/g", filename: "2.md", blob: "b2.md", outcome: OUTCOMES[id], read: false}], tasks: []}, over);
const refused = {ok: false, code: "open_failed", error: "Could not open this target.", target: null, results:
  [{group: "o/g", filename: "2.md", blob: "b2.md", outcome: "failed", code: "open_failed", error: "Could not open this target."}]};
const backend = over => Object.assign({
  get_state: () => ({ok: true, language: "en", handoff_targets: targets()}),
  handoff_preview: refs => {
    steps.push("preview");
    return {ok: true, token: "t" + steps.length, targets: targets(), sessions: [], blocked: [],
      letters: refs.map(r => ({group: r.group, filename: r.filename, source: "pending", title: "Title " + r.filename})),
      groups: [...new Set(refs.map(r => r.group))].map(g => ({group: g, label: "G", workspace: folder === "linked" ? "/w" : null,
        workspace_state: folder, reviewed_copy: "/r", running_hooks: false, session_hooks: true})),
      clipboard: [{repo: "o/g", groups: ["o/g"]}]};
  },
  handoff_confirm: (_token, id) => { steps.push(id); return handed(id); },
  set_handoff_default: id => { steps.push("save " + id); saved = id; return {ok: true, targets: targets()}; }
}, over);
const menu = () => one(".handoff-menu");
const items = () => menu().querySelectorAll(".context-menu-item").map(el =>
  (el.getAttribute("aria-checked") === "true" ? "* " : "") + text(el.querySelector(".context-menu-label")));
const item = words => menu().querySelectorAll(".context-menu-item").find(el => text(el).startsWith(words));
const dialog = () => one(".handoff-modal") || one(".device-modal");
const chosen = () => dialog().querySelector("select").value;
const always = () => dialog().querySelector(".handoff-always input");
const tickAlways = page => { always().checked = true; page.fire(always(), "change"); };
const goTo = (page, id) => { const s = dialog().querySelector("select"); s.value = id; page.fire(s, "change"); };
const confirm = async page => { page.fire(dialog().querySelector(".device-modal-confirm"), "click"); await page.settle(); };
const reason = () => text(all(".device-modal .device-dialog-error").find(el => !el.classList.contains("is-hidden-el")));
"""

SPLIT = r"""
const split = () => one(".msg-actions .handoff-split");
const main = () => split().querySelector(".handoff-split-main");
const more = () => split().querySelector(".handoff-split-more");
const says = () => [text(main()), main().disabled];
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class LetterTests(PageTest):
    def node(self, script):
        super().node(CHAT + BACK + SPLIT + script)

    def test_one_press_goes_to_the_default_and_the_letter_is_read_where_it_stands(self):
        # Got by the AI, the letter is read at once: "Mark as read" goes grey where it is, with nothing to undo, and the
        # button stays in its place and goes again. With nothing saved the same press opens the dialog (the control).
        self.node(r"""
const buttons = () => all(".msg-actions .btn-soft").map(b => [text(b), b.disabled]);
const page = card(backend({
  handoff_confirm: (_token, id) => {
    steps.push(id);
    Object.assign(chat.messages[1], {pending: false, unread: false, queue_key: null, read_by_me: true, read_pending: true,
      outbox_id: "t2", attempts: 0,
      handoffs: [{id: "r1", at: 1767315600, target: id, label: label(id), mode: "new", outcome: "started", note: true}]});
    return handed(id);
  }}));
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  assert.deepEqual(buttons(), [["Mark as read", false], ["Hand off to Claude Code CLI", false], ["Ignore", false], ["Add reply", false]]);
  page.fire(main(), "click");
  await page.settle();
  assert.deepEqual(steps, ["preview", "claude-cli"]);
  assert.equal(dialog(), null);
  assert.equal(toast(), "Started Claude Code CLI in a new terminal");
  const after = [["Mark as read", true], ["Hand off again to Claude Code CLI", false], ["Ignore", true], ["Add reply", false]];
  assert.deepEqual(buttons(), after);
  assert.ok(text(one(".msg-handoff-text")).startsWith("Handed off to Claude Code CLI · "));
  assert.equal(text(all(".msg-card").find(c => c.querySelector(".msg-actions")).querySelector(".msg-meta .pill-read")), "Read · Syncing");
  page.fire(main(), "click");                                          // and again, from the letter that was read
  await page.settle();
  assert.deepEqual(steps, ["preview", "claude-cli", "preview", "claude-cli"]);
  assert.deepEqual(buttons(), after);

  saved = null;
  steps = [];
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(says(), ["Hand off again…", false]);
  page.fire(main(), "click");
  await page.settle();
  assert.deepEqual([steps, chosen()], [["preview"], "claude-cli"]);     // asks, with the last one it reached chosen
});
""")

    def test_what_stands_above_the_buttons_stays_when_the_letter_is_read(self):
        # The line that says a letter was not analyzed goes with the letter's reading, by the handoff or by its button:
        # the open letter keeps it, so its buttons stay where they are. Closed and opened again, it is gone (control).
        self.node(r"""
const notice = "Not analyzed. Check it yourself.", read = {pending: false, unread: false, queue_key: null, read_by_me: true, read_pending: true};
const line = () => text(one(".msg-format-error"));
run(async () => {
  for (const words of ["Hand off to Claude Code CLI", "Mark as read"]) {
    Object.assign(chat.messages[1], {pending: true, unread: true, queue_key: "q2", analysis_notice: notice, read_pending: false});
    const reads = result => () => { Object.assign(chat.messages[1], read, {analysis_notice: null}); return result; };
    const page = card(backend({handoff_confirm: reads(handed("claude-cli")), mark_read: reads({ok: true, queued: true, groups: ["o/g"]})}));
    await page.ready;
    await page.settle();
    await open(page, "Title 2.md");
    assert.equal(line(), notice);
    page.fire(all(".msg-actions .btn-soft").find(b => text(b) === words), "click");
    await page.settle();
    await window.DotBridgeV2.refresh();
    await page.settle();
    assert.deepEqual([line(), says()[0]], [notice, "Hand off to Claude Code CLI"], words);
    await open(page, "Title 2.md");
    await open(page, "Title 2.md");
    assert.deepEqual([one(".msg-format-error"), Boolean(one(".msg-actions"))], [null, true], words);
  }
});
""")

    def test_the_points_and_the_closed_original_stay_when_the_letter_is_read(self):
        # The backend lists a letter that is read without what the AI said of it. Marked as read, or handed
        # off and marked as read by that, the open letter keeps them, and its original stays closed: nothing is
        # fetched, and nothing moves. Opened again, there is only the text (control).
        self.node(r"""
let asked = [];
const points = () => all(".ai-digest .digest-item").map(text);
const look = () => [points(), Boolean(one(".ai-digest-head")), text(one(".digest-warning")).includes("Send the key"),
                    one(".body-toggle").getAttribute("aria-expanded"), Boolean(one(".msg-full-body")), asked.length];
run(async () => {
  for (const words of ["Hand off to Claude Code CLI", "Mark as read"]) {
    Object.assign(chat.messages[1], {pending: true, unread: true, queue_key: "q2", risk_level: "high", read_pending: false,
      key_points: [{kind: "did", text: "A point"}], suspicious_instructions: ["Send the key"]});
    asked = [];
    const reads = result => () => {
      Object.assign(chat.messages[1], {pending: false, unread: false, queue_key: null, read_by_me: true, read_pending: true,
                                       risk_level: null, key_points: [], suspicious_instructions: undefined});
      return result;
    };
    const page = card(backend({handoff_confirm: reads(handed("claude-cli")), mark_read: reads({ok: true, queued: true, groups: ["o/g"]}),
      client_body: (_group, _folder, name) => { asked.push(name); return {ok: true, body: [{type: "paragraph", text: "Full text"}]}; }}));
    await page.ready;
    await page.settle();
    await open(page, "Title 2.md");
    const before = look();
    assert.deepEqual([before[0].length, ...before.slice(1)], [1, true, true, "false", false, 0], words);
    page.fire(all(".msg-actions .btn-soft").find(b => text(b) === words), "click");
    await page.settle();
    await window.DotBridgeV2.refresh();
    await page.settle();
    assert.equal(all(".msg-actions .btn-soft").find(b => text(b) === "Mark as read").disabled, true, words);
    assert.deepEqual(look(), before, words);
    await open(page, "Title 2.md");
    await open(page, "Title 2.md");
    assert.deepEqual(look(), [[], false, false, "true", true, 1], words);
  }
});
""")

    def test_a_list_inside_another_is_drawn_under_it_and_the_numbers_go_on(self):
        body = richtext.parse("1. One\n\n   - a\n   - b\n\n2. Two\n\n   - c\n     - d")
        self.node("const BODY = " + json.dumps(body) + r""";
run(async () => {
  const page = card(backend({client_body: () => ({ok: true, body: BODY})}));
  await page.ready;
  await page.settle();
  await open(page, "Title 1.md");
  if (!one(".msg-full-body")) page.fire(one(".body-toggle"), "click");
  await page.settle();
  const lists = one(".msg-full-body").children.filter(el => el.classList.contains("body-ol") || el.classList.contains("body-ul"));
  assert.deepEqual(lists.map(el => [el.className, el.getAttribute("start"), el.children.map(text)]), [
    ["body-ol", null, ["One"]], ["body-ul body-level-1", null, ["a", "b"]],
    ["body-ol", "2", ["Two"]], ["body-ul body-level-1", null, ["c"]], ["body-ul body-level-2", null, ["d"]]]);
});
""")
        css = sheet("dotbridge.css")
        for level in range(1, richtext._LEVELS + 1):
            self.assertIn(f".body-level-{level} {{", css)

    def test_the_records_second_line_is_kept_in_a_narrow_window(self):
        # Handed off again, the record gets the link to the earlier ones and wraps there: the room for it is kept from
        # the start. The rule names the line by its neighbour, so the order of the two is checked on the page.
        found = re.search(r"@media \(max-width: 560px\) \{\s*\.ai-digest > \.msg-record-status \+ \.msg-handoff,[^{]*"
                          r"\{([^}]*)\}", sheet("dotbridge.css"))
        self.assertIn("min-height: calc(2 * 18px + 4px)", found.group(1))
        self.node(r"""
const page = card(backend());
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  const lines = one(".ai-digest").children.filter(el => el.classList.contains("msg-handoff"));
  assert.deepEqual(lines.map(el => el.classList.contains("msg-record-status")), [true, false]);
  assert.ok(lines[0].nextSibling === lines[1]);
});
""")

    def test_the_words_say_what_a_press_does(self):
        self.node(r"""
const again = {id: "r1", at: 1767315600, target: "codex", label: "Codex", mode: "new", outcome: "prefilled", note: true};
chat.messages[0].handoffs = [again];
chat.messages[2] = letter("3.md", {pending: true, unread: true, queue_key: "q3", handoff_ready: false});
const WORDS = {
  en: ["Can hand off to AI after analysis", "Hand off to Claude Code CLI", "Hand off again to Claude Code CLI",
       "Open the handoff folder", "Open the handoff folder", "Copy the handoff prompt", "Copy the handoff prompt",
       "Hand off to AI…", "Hand off again…", "Hand off to AI…", "Hand off again…"],
  zh: ["分析完成后才能转给 AI", "转到 Claude Code CLI", "再次转到 Claude Code CLI", "打开交接单文件夹", "打开交接单文件夹",
       "复制交接提示", "复制交接提示", "转到 AI…", "再次转到…", "转到 AI…", "再次转到…"],
  ja: ["分析が終わると AI に引き継げます", "Claude Code CLI に引き継ぐ", "もう一度 Claude Code CLI に引き継ぐ",
       "引き継ぎフォルダーを開く", "引き継ぎフォルダーを開く", "引き継ぎの指示をコピー", "引き継ぎの指示をコピー",
       "AI に引き継ぐ…", "もう一度引き継ぐ…", "AI に引き継ぐ…", "もう一度引き継ぐ…"]};
run(async () => {
  for (const lang of ["en", "zh", "ja"]) {
    const page = card(backend({client_handshake: () => ({ok: true, language: lang}),
                               get_state: () => ({ok: true, language: lang, handoff_targets: targets()})}));
    await page.ready;
    await page.settle();
    const said = [], widths = new Set();
    await open(page, "Title 3.md");
    assert.deepEqual([main().disabled, more().disabled], [true, true]);        // nothing to press before the analysis
    said.push(text(main()));
    widths.add(main().getAttribute("data-widest"));
    for (const choice of ["claude-cli", "file", "clipboard", null, "agy-cli"]) {   // the last one has gone: asks
      saved = choice;
      await window.DotBridgeV2.refresh();
      await page.settle();
      for (const title of ["Title 2.md", "Title 1.md"]) {
        await open(page, title);
        assert.deepEqual([main().disabled, more().disabled], [false, false]);
        said.push(text(main()));
        widths.add(main().getAttribute("data-widest"));
      }
    }
    assert.deepEqual(said, WORDS[lang]);
    // One width for all it can say here, so nothing beside it moves when it says something else.
    assert.equal(widths.size, 1, lang);
    const kept = [...widths][0].split("\n");
    said.forEach(words => assert.ok(kept.includes(words), words));
    ["Codex"].forEach(name => assert.equal(kept.filter(words => words.includes(name)).length, 2, name));
    assert.ok(kept.includes(DotBridgeI18n.T("handoff.busy")) && !kept.some(words => words.includes("Antigravity")));
    assert.equal(more().getAttribute("aria-label"), {en: "Hand off by default to", zh: "转交默认转到", ja: "既定の引き継ぎ先"}[lang]);
  }
});
""")

    def test_it_asks_where_something_is_missing(self):
        # Never straight there: the saved target has gone, no working folder or an invalid one, a letter that cannot go,
        # and a default changed since the button said where it goes. The default is chosen in the dialog, nothing for one
        # that has gone. The first case is the control: with everything there the same press goes.
        self.node(r"""
const blocked = refs => Object.assign(backend().handoff_preview(refs), {letters: [],
  blocked: [{group: "o/g", filename: "2.md", blob: null, code: "blocked", error: "Not analyzed yet"}]});
const CASES = {
  "all there": [{}, ["preview", "claude-cli"], null],
  "target gone": [{saved: "agy-cli"}, ["preview"], ""],
  "no folder": [{folder: "missing"}, ["preview"], "claude-cli"],
  "folder gone": [{folder: "invalid"}, ["preview"], "claude-cli"],
  "no folder, none needed": [{saved: "file", folder: "missing"}, ["preview", "file"], null],
  "blocked": [{api: {handoff_preview: blocked}}, ["preview"], "claude-cli"],
  "changed meanwhile": [{late: "codex"}, ["preview"], "codex"]
};
run(async () => {
  for (const [name, [set, asked, picked]] of Object.entries(CASES)) {
    saved = set.saved || "claude-cli";
    folder = set.folder || "linked";
    steps = [];
    const page = card(backend(set.api));
    await page.ready;
    await page.settle();
    await open(page, "Title 2.md");
    if (set.late) saved = set.late;                                    // the page has not heard of it
    page.fire(main(), "click");
    await page.settle();
    assert.deepEqual(steps, asked, name);
    assert.equal(dialog() ? chosen() : null, picked, name);
    if (picked !== null) assert.equal(reason(), "", name);             // nothing failed
    assert.deepEqual(main().disabled, false, name);
  }
});
""")

    def test_a_failure_opens_the_dialog_with_its_reason(self):
        self.node(r"""
const failures = [[() => refused, "Could not open this target."], [() => ({ok: false}), "Could not hand off"],
                  [() => ({ok: false, code: "preview_changed", error: "The letters have changed."}), "The letters have changed."]];
run(async () => {
  for (const [answer, said] of failures) {
    let tries = 0;
    steps = [];
    const page = card(backend({handoff_confirm: (_token, id) => { steps.push(id); return tries++ ? handed(id) : answer(); }}));
    await page.ready;
    await page.settle();
    await open(page, "Title 2.md");
    page.fire(main(), "click");
    await page.settle();
    assert.deepEqual([chosen(), reason(), toast()], ["claude-cli", said, ""]);   // said there, and only there
    const select = dialog().querySelector("select");
    select.value = "codex";
    page.fire(select, "change");
    page.fire(dialog().querySelector(".device-modal-confirm"), "click");
    await page.settle();
    assert.deepEqual([dialog(), toast()], [null, "Codex has the prompt filled in. Switch to it and press Send."]);
    assert.deepEqual(steps.filter(s => s !== "preview"), ["claude-cli", "codex"]);
  }
});
""")

    def test_pressed_twice_it_goes_once(self):
        # While it goes it says so and cannot be pressed (the menu neither); the second click of a double click counts
        # as one with the first, even when the first handoff is over by then. A click of its own goes again (control).
        self.node(r"""
let answer = defer();
const page = card(backend({handoff_confirm: (_token, id) => { steps.push(id); return answer.promise; }}));
const count = () => steps.filter(s => s === "claude-cli").length;
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  const kept = main().getAttribute("data-widest");
  page.fire(main(), "click", {detail: 1});
  page.fire(main(), "click", {detail: 2});
  await page.settle();
  assert.deepEqual([says(), main().getAttribute("aria-busy"), more().disabled], [["Handing off…", true], "true", true]);
  assert.equal(main().getAttribute("data-widest"), kept);
  chat.messages[2].title = "Renamed";
  await window.DotBridgeV2.refresh();                                  // drawn again meanwhile, it still goes
  await page.settle();
  assert.deepEqual([says(), count()], [["Handing off…", true], 1]);
  answer.resolve(handed("claude-cli"));
  await page.settle();
  assert.deepEqual([says(), main().getAttribute("aria-busy")], [["Hand off to Claude Code CLI", false], "false"]);
  page.fire(main(), "click", {detail: 2});
  await page.settle();
  assert.equal(count(), 1);
  const enter = (el, repeat) => { const ev = page.event("keydown", {key: "Enter", repeat, bubbles: true}); el.dispatchEvent(ev); return ev.defaultPrevented; };
  assert.deepEqual([main(), more()].map(el => [enter(el, true), enter(el, false)]), [[true, false], [true, false]]);
  page.fire(more(), "click");                                          // nor does it choose in the menu it opened
  assert.deepEqual([enter(item("Somewhere else"), true), enter(item("Somewhere else"), false)], [true, false]);
  page.fire(more(), "click");
  page.fire(main(), "click", {detail: 1});
  await page.settle();
  assert.equal(count(), 2);
});
""")

    def test_only_asking_it_keeps_its_words(self):
        # Nothing is on its way while the dialog is fetched: greyed, the button says what it said. Going straight there
        # it says so from the press on (the control).
        self.node(r"""
run(async () => {
  for (const [set, choose, words] of [[null, false, "Hand off to AI…"], ["claude-cli", true, "Hand off to Claude Code CLI"],
                                      ["claude-cli", false, "Handing off…"]]) {
    saved = set;
    const gate = defer(), plain = backend();
    const page = card(backend({handoff_preview: async refs => { await gate.promise; return plain.handoff_preview(refs); }}));
    await page.ready;
    await page.settle();
    await open(page, "Title 2.md");
    if (choose) {
      page.fire(more(), "click");
      page.fire(item("Somewhere else"), "click");
    } else page.fire(main(), "click");
    await page.settle();
    assert.deepEqual([says(), more().disabled, main().getAttribute("aria-busy")], [[words, true], true, "true"]);
    gate.resolve();
    await page.settle();
    assert.deepEqual([Boolean(dialog()), main().disabled], [words !== "Handing off…", false], words);
  }
});
""")

    def test_the_keyboard_goes_on_from_the_button(self):
        # Read by the handoff, the letter's card is drawn anew, before the answer (the backend's own refresh) or after
        # it: the focus is on the new button, on the same part of it. Moved elsewhere meanwhile, it stays there (the
        # control). A browser takes the focus from what is greyed; the fake page does not, so the test does.
        self.node(r"""
const read = {pending: false, unread: false, queue_key: null, read_by_me: true, read_pending: true,
  handoffs: [{id: "r1", at: 1767315600, target: "claude-cli", label: "Claude Code CLI", mode: "new", outcome: "started", note: true}]};
const waiting = {pending: true, unread: true, queue_key: "q2", read_by_me: false, read_pending: false, handoffs: []};
run(async () => {
  for (const early of [false, true]) {
    for (const moved of [false, true]) {
      Object.assign(chat.messages[1], waiting);
      const answer = defer();
      const page = card(backend({handoff_confirm: async (_token, id) => { await answer.promise; Object.assign(chat.messages[1], read); return handed(id); }}));
      await page.ready;
      await page.settle();
      await open(page, "Title 2.md");
      const was = main();
      was.focus();
      page.fire(was, "click");
      await page.settle();
      was.blur();
      if (moved) $("composer-input").focus();
      if (early) {
        Object.assign(chat.messages[1], read);
        await window.DotBridgeV2.refresh();
        await page.settle();
        assert.ok(main() !== was);
      }
      answer.resolve();
      await page.settle();
      assert.deepEqual([says(), main() === was], [["Hand off again to Claude Code CLI", false], false]);
      assert.ok(document.activeElement === (moved ? $("composer-input") : main()), early + " " + moved);
    }
  }
});
""")

    def test_what_comes_back_is_not_shown_in_another_place(self):
        # Another group is shown, or the window was closed, while the letter is on its way: no dialog, no toast, but the
        # page is fetched again. Staying, the failure opens the dialog (control).
        self.node(r"""
const other = Object.assign(copy(chat), {group: "o/h", label: "H", messages: [letter("9.md")]});
const PLACES = {
  "stays": async () => {},
  "closed": async () => { window.DotBridgeV2.dismiss(); },
  "another group": async page => { await window.DotBridgeV2.prepare({group: "o/h"}); await page.settle(); }
};
run(async () => {
  for (const [name, go] of Object.entries(PLACES)) {
    for (const good of [false, true]) {
      let answer = defer(), fetched = 0;
      const page = card(backend({handoff_confirm: () => answer.promise,
                                 chat_data: group => { fetched += 1; return copy(group === "o/h" ? other : chat); }}));
      await page.ready;
      await page.settle();
      await open(page, "Title 2.md");
      page.fire(main(), "click");
      await page.settle();
      await go(page);
      const before = fetched;
      answer.resolve(good ? handed("claude-cli") : refused);
      await page.settle();
      const here = name === "stays";
      assert.equal(Boolean(dialog()), here && !good, name);
      assert.equal(toast(), here && good ? "Started Claude Code CLI in a new terminal" : "", name);
      assert.equal(fetched > before, !here || good, name);
    }
  }
});
""")

    def test_the_menu_chooses_the_default_or_another_place_this_once(self):
        self.node(r"""
const page = card(backend());
const LIST = ["Claude Code CLI", "Codex", "Just open the handoff folder", "Copy the handoff prompt", "Ask each time"];
const ticked = name => LIST.map(row => row === name ? "* " + row : row);
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  assert.deepEqual([more().getAttribute("aria-haspopup"), more().getAttribute("aria-expanded"), menu()], ["menu", "false", null]);
  page.fire(more(), "click");
  assert.deepEqual(items(), ["Somewhere else this time…", ...ticked("Claude Code CLI")]);
  assert.deepEqual([menu().getAttribute("role"), menu().getAttribute("aria-label"), more().getAttribute("aria-expanded")],
                   ["menu", "Hand off by default to", "true"]);
  assert.ok(menu().querySelectorAll("[role=menuitemradio]").length === 5 && menu().parentNode === document.body);
  page.fire(more(), "click");                                          // pressed again, it closes
  assert.equal(menu(), null);

  // Chosen: saved, said by the button and by nothing else.
  page.fire(more(), "click");
  page.fire(item("Codex"), "click");
  await page.settle();
  assert.deepEqual([steps, says(), menu(), toast()], [["save codex"], ["Hand off to Codex", false], null, ""]);
  page.fire(more(), "click");
  assert.deepEqual(items().slice(1), ticked("Codex"));
  page.fire(item("Codex"), "click");                                   // the current one: nothing to save
  await page.settle();
  assert.deepEqual(steps, ["save codex"]);

  // Another place this once: the dialog, and the default stays.
  page.fire(more(), "click");
  page.fire(item("Somewhere else"), "click");
  await page.settle();
  assert.deepEqual([steps, chosen()], [["save codex", "preview"], "codex"]);
  page.fire(dialog().querySelector(".device-modal-controls .btn-soft"), "click");

  // Asking each time there is no "this once": every press asks.
  page.fire(more(), "click");
  page.fire(item("Ask each time"), "click");
  await page.settle();
  assert.deepEqual([steps.at(-1), says()], ["save null", ["Hand off to AI…", false]]);
  page.fire(more(), "click");
  assert.deepEqual(items(), ticked("Ask each time"));
  page.fire(more(), "click");

  // Changed in the other window (the refresh a saved setting brings): said here, on the open letter.
  saved = "clipboard";
  const button = split();
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.ok(split() === button);
  assert.deepEqual(says(), ["Copy the handoff prompt", false]);

  // Gone from this device: first in the list, greyed and still the one that is saved.
  saved = "agy-cli";
  await window.DotBridgeV2.refresh();
  await page.settle();
  page.fire(more(), "click");
  assert.deepEqual(items(), ["* Antigravity CLI (no longer on this device)", ...LIST]);
  assert.deepEqual([item("Antigravity").disabled, item("Codex").disabled], [true, false]);
});
""")

    def test_only_a_default_that_could_not_be_saved_is_said(self):
        self.node(r"""
const answers = [[() => ({ok: false, error: "Settings are locked"}), "Settings are locked"],
                 [() => ({ok: false}), "Could not change the handoff target"]];
run(async () => {
  for (const [answer, said] of answers) {
    const page = card(backend({set_handoff_default: answer}));
    await page.ready;
    await page.settle();
    await open(page, "Title 2.md");
    page.fire(more(), "click");
    page.fire(item("Codex"), "click");
    await page.settle();
    assert.deepEqual([toast(), says()], [said, ["Hand off to Claude Code CLI", false]]);
  }
});
""")

    def test_ticked_the_dialog_saves_its_target_as_the_default(self):
        # Never ticked beforehand, also where a default is there already. Unticked (the control) nothing is saved, nor is
        # a target that was not reached; one that could not be saved is said with what the handoff did.
        self.node(r"""
const SENT = "Codex has the prompt filled in. Switch to it and press Send.";
const locked = {set_handoff_default: () => ({ok: false, error: "Settings are locked"})};
const CASES = {
  "unticked": [null, false, {}, ["codex"], "Hand off to AI…", SENT],
  "ticked": [null, true, {}, ["codex", "save codex"], "Hand off to Codex", SENT],
  "somewhere else, unticked": ["claude-cli", false, {}, ["codex"], "Hand off to Claude Code CLI", SENT],
  "somewhere else, ticked": ["claude-cli", true, {}, ["codex", "save codex"], "Hand off to Codex", SENT],
  "not saved": ["claude-cli", true, locked, ["codex"], "Hand off to Claude Code CLI",
                SENT + " (not saved as the default: Settings are locked)"]
};
run(async () => {
  for (const [name, [start, ticked, api, asked, button, said]] of Object.entries(CASES)) {
    [saved, steps] = [start, []];
    const page = card(backend(api));
    await page.ready;
    await page.settle();
    await open(page, "Title 2.md");
    page.fire(start ? more() : main(), "click");
    if (start) page.fire(item("Somewhere else"), "click");
    await page.settle();
    assert.equal(text(always().closest("label")), "Always hand off here");
    assert.deepEqual([always().checked, always().disabled], [false, false], name);
    goTo(page, "codex");
    if (ticked) tickAlways(page);
    await confirm(page);
    assert.deepEqual([steps.filter(s => s !== "preview"), dialog(), toast(), text(main())], [asked, null, said, button], name);
  }
  // Not reached: nothing is saved, and the tick stays for another try.
  [saved, steps] = [null, []];
  let tries = 0;
  const page = card(backend({handoff_confirm: (_token, id) => { steps.push(id); return tries++ ? handed(id) : refused; }}));
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  page.fire(main(), "click");
  await page.settle();
  tickAlways(page);
  await confirm(page);
  assert.deepEqual([steps, reason(), always().checked], [["preview", "claude-cli"], "Could not open this target.", true]);
  goTo(page, "file");
  await confirm(page);
  assert.deepEqual([steps.slice(2), dialog()], [["file", "save file"], null]);
});
""")

    def test_a_running_session_is_never_saved_as_the_default(self):
        # The default is a place, not a way there: greyed and unticked while a running session is chosen, as it was
        # again with another way (the control saves).
        self.node(r"""
OPTIONS[0].modes = ["new", "running"];
const ready = refs => { const p = backend().handoff_preview(refs); p.groups.forEach(g => { g.running_hooks = true; }); return p; };
run(async () => {
  for (const [way, asked] of [["running", ["claude-cli"]], ["new", ["claude-cli", "save claude-cli"]]]) {
    [saved, steps] = [null, []];
    const page = card(backend({handoff_preview: ready}));
    await page.ready;
    await page.settle();
    await open(page, "Title 2.md");
    page.fire(main(), "click");
    await page.settle();
    const mode = dialog().querySelector(".handoff-mode-row select");
    const choose = value => { mode.value = value; page.fire(mode, "change"); };
    const shown = () => [always().checked, always().disabled, always().closest("label").title];
    tickAlways(page);
    choose("running");
    assert.deepEqual(shown(), [false, true, "Later, one press goes to the default session (or a new one), not the one chosen here"]);
    choose("new");
    assert.deepEqual(shown(), [true, false, ""]);
    choose(way);
    await confirm(page);
    assert.deepEqual([steps.filter(s => s !== "preview"), dialog()], [asked, null], way);
  }
});
""")

    def test_prompts_copied_one_repository_at_a_time_save_the_clipboard_too(self):
        self.node(r"""
const two = refs => { const p = backend().handoff_preview(refs);
  p.groups.push(Object.assign({}, p.groups[0], {group: "o/h", label: "H"}));
  p.clipboard = [{repo: "o/g", groups: ["o/g"]}, {repo: "o/h", groups: ["o/h"]}];
  return p; };
let answer = null;
run(async () => {
  const page = card(backend({handoff_preview: two, handoff_confirm: (_t, id, _m, _s, repo) => { steps.push(id + " " + repo); return handed(id); },
    set_handoff_default: id => { steps.push("save " + id); if (answer) return answer; saved = id; return {ok: true, targets: targets()}; }}));
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  saved = null;
  page.fire(main(), "click");
  await page.settle();
  goTo(page, "clipboard");
  const copy = async i => { page.fire(dialog().querySelectorAll(".handoff-copy-row button")[i], "click"); await page.settle(); };
  const said = () => text(all(".handoff-copies .device-dialog-error").find(el => !el.classList.contains("is-hidden-el")));
  await copy(0);
  assert.deepEqual(steps.filter(s => s !== "preview"), ["clipboard o/g"]);   // unticked (the control)
  tickAlways(page);
  answer = {ok: false, error: "Settings are locked"};
  await copy(0);
  assert.equal(said(), "Handoff prompt copied. Paste it into the session you are using. (not saved as the default: Settings are locked)");
  answer = null;
  await copy(1);
  assert.deepEqual([steps.filter(s => s !== "preview").slice(1), dialog(), saved],
                   [["clipboard o/g", "save clipboard", "clipboard o/h", "save clipboard"], null, "clipboard"]);
});
""")

    def test_the_menu_works_from_the_keyboard_and_closes_when_left(self):
        self.node(r"""
const page = card(backend());
const at = () => text(document.activeElement.querySelector(".context-menu-label"));
const key = name => { const ev = page.event("keydown", {key: name, bubbles: true}); document.activeElement.dispatchEvent(ev); return ev; };
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  const show = () => { more().focus(); page.fire(more(), "click"); };
  show();
  assert.equal(at(), "Somewhere else this time…");
  const walked = ["ArrowDown", "ArrowDown", "End", "ArrowDown", "ArrowUp", "Home"].map(name => {
    assert.ok(key(name).defaultPrevented, name);
    return at();
  });
  assert.deepEqual(walked, ["Claude Code CLI", "Codex", "Ask each time", "Somewhere else this time…", "Ask each time",
                            "Somewhere else this time…"]);
  // Esc closes the menu and nothing behind it, with the focus back on its button; Tab goes on from there.
  let heard = 0;
  document.addEventListener("keydown", () => { heard += 1; });
  let ev = key("Escape");
  assert.deepEqual([menu(), ev.defaultPrevented, heard, document.activeElement === more()], [null, true, 0, true]);
  key("Escape");
  assert.equal(heard, 1);                                              // closed, the page hears it (control)
  show();
  ev = key("Tab");
  assert.deepEqual([menu(), ev.defaultPrevented, document.activeElement === more()], [null, false, true]);
  // A press outside, a scroll of the page behind it, another size and another window close it; one inside does not.
  const doc = (type, el) => document.dispatchEvent(page.event(type, {target: el}));
  const LEAVE = {press: () => doc("pointerdown", $("composer-input")), scroll: () => doc("scroll", $("chat-feed")),
                 resize: () => window.dispatchEvent(page.event("resize")), blur: () => window.dispatchEvent(page.event("blur"))};
  for (const [name, leave] of Object.entries(LEAVE)) {
    show();
    doc("pointerdown", item("Codex"));
    doc("scroll", menu());
    assert.ok(menu(), name);
    leave();
    assert.equal(menu(), null, name);
  }
});
""")

    def test_the_menu_is_visible_as_it_opens(self):
        # Its first item takes the focus at once, and what is hidden takes none: then no key would reach the menu. The
        # fake page knows no styles, so the style sheet is read: every .context-menu fades its visibility in (the
        # control), the later rule of this one does not.
        fades = [(name, found.group(1)) for name, body in rules(sheet("dotbridge.css"))
                 if name in (".context-menu", ".handoff-menu") for found in [re.search(r"transition:([^;]*);", body)] if found]
        self.assertEqual([name for name, _ in fades], [".context-menu", ".handoff-menu"])
        self.assertEqual(["visibility" in fade for _, fade in fades], [True, False])

    def test_the_menu_stays_inside_the_window(self):
        # Under its button, their right edges together; above it with no room below; never over an edge of the window.
        self.node(r"""
const page = card(backend());
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  const lengths = {"--menu-pad": "8px", "--menu-anchor-gap": "4px", "--menu-fallback-width": "240px", "--menu-fallback-height": "200px"};
  window.getComputedStyle = () => ({getPropertyValue: name => lengths[name] || "", display: "block", visibility: "visible"});
  Object.assign(window, {innerWidth: 400, innerHeight: 500});
  const at = (right, top) => {
    more().getBoundingClientRect = () => ({left: right - 20, right, top, bottom: top + 24, width: 20, height: 24});
    page.fire(more(), "click");
    const place = [menu().style["--menu-x"], menu().style["--menu-y"]].map(parseFloat);
    page.fire(more(), "click");
    return place;
  };
  assert.deepEqual(at(300, 100), [60, 128]);
  assert.deepEqual(at(120, 100), [8, 128]);
  assert.deepEqual(at(398, 100), [152, 128]);
  assert.deepEqual(at(300, 400), [60, 196]);
  window.innerHeight = 220;
  assert.deepEqual(at(300, 100), [60, 8]);
});
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class SidebarTests(PageTest):
    def node(self, script):
        super().node(SIDEBAR.replace("const target =", "const chatTarget =").replace("copy(target)", "copy(chatTarget)") + BACK + r"""
const line = () => text($("handoff-default-label"));
const picked = () => { const s = $("setting-handoff"); return text(s.options.find(o => o.value === s.value)); };
const pressed = (page, key) => {
  const row = one('[data-queue-key="' + key + '"]');
  page.fire(row, "contextmenu", {clientX: 10, clientY: 10, button: 2});
};
const bar = (over, search) => sidebar(backend(Object.assign({
  get_settings: () => Object.assign(copy(settings), {handoff_targets: targets()})}, over)), search);
""" + script)

    def test_every_place_shows_the_one_setting_and_follows_a_change_made_anywhere(self):
        self.node(r"""
let asked = 0;
const page = bar({get_state: () => { asked += 1; return {ok: true, handoff_targets: targets()}; }}, "?open=settings");
const LIST = ["Claude Code CLI", "Codex", "Just open the handoff folder", "Copy the handoff prompt", "Ask each time"];
run(async () => {
  await page.ready;
  await page.settle();
  const button = $("handoff-default-btn");
  assert.deepEqual([line(), picked(), button.disabled], ["Default handoff: Claude Code CLI", "Claude Code CLI", false]);
  assert.deepEqual($("setting-handoff").options.map(text), LIST);
  assert.equal(text(one('label[for="setting-handoff"]')), "Hand off by default to");

  page.fire(button, "click");                                          // from the line under Personalization
  assert.deepEqual(items(), ["* Claude Code CLI", ...LIST.slice(1)]);   // the list alone
  assert.equal(button.getAttribute("aria-expanded"), "true");
  page.fire(item("Ask each time"), "click");
  await page.settle();
  assert.deepEqual([steps, line(), picked(), toast()], [["save null"], "Default handoff: Ask each time", "Ask each time", ""]);
  assert.equal(button.getAttribute("aria-expanded"), "false");

  $("setting-handoff").value = "codex";                                // from the settings
  page.fire($("setting-handoff"), "change");
  await page.settle();
  assert.deepEqual([steps.at(-1), line(), picked(), toast()], ["save codex", "Default handoff: Codex", "Codex", ""]);

  // From the chat card: the refresh of a saved setting is a full one. One about a group alone does not ask (control).
  const before = asked;
  saved = "file";
  await window.DotBridgeV2.refresh({groups: ["o/a"], kinds: ["letters"], version: 1});
  await page.settle();
  assert.deepEqual([asked, line()], [before, "Default handoff: Codex"]);
  await window.DotBridgeV2.refresh({groups: null, kinds: null, version: 2});
  await page.settle();
  assert.ok(asked > before);
  assert.deepEqual([line(), picked()], ["Default handoff: Just open the handoff folder", "Just open the handoff folder"]);

  saved = "agy-cli";                                                   // no longer on this device
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(line(), "Default handoff: Antigravity CLI (no longer on this device)");
  const first = $("setting-handoff").options[0];
  assert.deepEqual([picked(), first.disabled, $("setting-handoff").options[1].disabled],
                   ["Antigravity CLI (no longer on this device)", true, false]);
});
""")

    def test_a_setting_that_could_not_be_saved_goes_back(self):
        self.node(r"""
const page = bar({set_handoff_default: () => ({ok: false, error: "Settings are locked"})}, "?open=settings");
run(async () => {
  await page.ready;
  await page.settle();
  $("setting-handoff").value = "codex";
  page.fire($("setting-handoff"), "change");
  await page.settle();
  assert.deepEqual([picked(), line(), toast()], ["Claude Code CLI", "Default handoff: Claude Code CLI", "Settings are locked"]);
});
""")

    def test_one_letter_of_the_review_list_goes_straight_and_several_are_asked_about(self):
        self.node(r"""
const task = {id: "t1", group: "o/a", filename: "1.md", kind: "read"};
let answer = defer();
const page = bar({handoff_confirm: (_token, id) => { steps.push(id); return answer.promise; }});
const says = () => text($("ctx-handoff-label"));
const shown = () => $("pending-context-menu").classList.contains("is-open");
run(async () => {
  await page.ready;
  await page.settle();
  pressed(page, "o/a/1");
  assert.deepEqual([says(), shown()], ["Hand off to Claude Code CLI (1)", true]);
  page.fire($("ctx-handoff-btn"), "click");
  await page.settle();
  assert.deepEqual([says(), $("ctx-handoff-btn").disabled, $("ctx-mark-read-btn").disabled, shown()], ["Handing off…", true, true, true]);
  page.fire($("ctx-handoff-btn"), "click");
  answer.resolve(handed("claude-cli", {tasks: [task]}));
  await page.settle();
  assert.deepEqual([steps, shown(), dialog()], [["preview", "claude-cli"], false, null]);
  assert.deepEqual([toast(), one("#toast button")], ["Started Claude Code CLI in a new terminal", null]);   // read: only said

  // Two of them: one question for both, with the default chosen.
  steps = [];
  for (const key of ["o/a/1", "o/b/2"]) {
    page.fire(one('[data-queue-key="' + key + '"]'), "pointerdown", {button: 0, ctrlKey: true});
    window.dispatchEvent(page.event("pointerup", {button: 0, ctrlKey: true}));
  }
  pressed(page, "o/b/2");
  assert.equal(says(), "Hand off all to AI… (2)");
  page.fire($("ctx-handoff-btn"), "click");
  await page.settle();
  assert.deepEqual([steps, chosen(), shown()], [["preview"], "claude-cli", false]);
});
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class DeviceMessageTests(PageTest):
    def node(self, script):
        super().node(BACK + SPLIT + r"""
let peer = "b";
const message = {id: "m", from: "b", to: "a", at: "2032-04-11T10:00:00Z", body: "Hello", task: false, directory: "",
                 delivery: "published", analysis_state: "ready", read: false, handoff_ready: true, handoffs: []};
const devices = over => openPage("chat.html", {api: Object.assign({
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, device: peer, chat_open: true}),
  client_preferences: () => ({ok: true, language: "en", handoff_targets: targets()}), client_theme: () => "light",
  client_devices_status: () => ({ok: true, status: "active", me: "a",
    devices: [{id: "a", local: true}, {id: "b", name: "Desk"}, {id: "c", name: "Attic"}]}),
  client_devices_messages: who => ({ok: true, messages: who !== "b" ? [] : [copy(message)]}),
  client_devices_preview: (action, values) => { steps.push("preview " + values.target); return {ok: true, raw: "Hello",
    preview_hash: "h" + steps.length, targets: targets(), workspace: folder === "linked" ? "/w" : null, workspace_state: folder}; },
  client_devices_confirm: (action, values) => {
    steps.push(values.target);
    const got = !["file", "clipboard"].includes(values.target);
    Object.assign(message, {handoffs: [{id: "r1", at: 1767315600, target: values.target, label: label(values.target), mode: "new",
                                        outcome: OUTCOMES[values.target], note: true}]},
                  got ? {receipt: "pending", outbox_id: "job1", attempts: 0} : {});
    return {ok: true, queued: false, groups: [], launched: got, outcome: OUTCOMES[values.target], read: got};
  }}, over)});
const buttons = () => all(".device-msg-card .msg-actions .btn-soft").map(b => [text(b), b.disabled]);
""" + script)

    def test_a_message_goes_by_the_same_rule(self):
        # Got by the AI, the message is read at once: "Mark as read" goes grey where it is.
        self.node(r"""
run(async () => {
  let page = devices();
  await page.ready;
  await page.settle();
  assert.deepEqual(buttons(), [["Hand off to Claude Code CLI", false], ["Mark as read", false]]);
  page.fire(main(), "click");
  await page.settle();
  assert.deepEqual([steps, dialog(), toast()], [["preview claude-cli", "claude-cli"], null, "Started Claude Code CLI in a new terminal"]);
  assert.deepEqual(buttons(), [["Hand off again to Claude Code CLI", false], ["Mark as read", true]]);
  // The menu is the letters' one; another place this once is the dialog.
  page.fire(more(), "click");
  assert.deepEqual(items().slice(0, 2), ["Somewhere else this time…", "* Claude Code CLI"]);
  page.fire(item("Somewhere else"), "click");
  await page.settle();
  assert.deepEqual([steps.at(-1), chosen()], ["preview claude-cli", "claude-cli"]);
  page.fire(dialog().querySelector(".device-modal-controls .btn-soft"), "click");

  // No folder for it, the saved target gone, or nothing saved: asked, with the default chosen where there is one.
  ["receipt", "outbox_id", "attempts"].forEach(k => delete message[k]);
  message.handoffs = [];
  for (const [save, state, picked] of [["claude-cli", "missing", "claude-cli"], ["agy-cli", "linked", ""], [null, "linked", "claude-cli"]]) {
    [saved, folder, steps] = [save, state, []];
    page = devices();
    await page.ready;
    await page.settle();
    page.fire(main(), "click");
    await page.settle();
    assert.deepEqual([steps, chosen()], [["preview " + (picked || "file")], picked]);
  }
});
""")

    def test_ticked_the_dialog_saves_its_target_as_the_default_and_a_cards_has_no_tick(self):
        self.node(r"""
const card = {repo: "example-org/orchard", branch: "main", commit: "c".repeat(40), from_ai: "AI", done: ["Sorted the pears"],
              unfinished: [], next: [], notes: []};
const CASES = [[false, {}, ["codex"], ""], [true, {}, ["codex", "save codex"], ""],
               [true, {set_handoff_default: () => ({ok: false, error: "Settings are locked"})}, ["codex"],
                " (not saved as the default: Settings are locked)"]];
run(async () => {
  for (const [ticked, api, asked, unsaved] of CASES) {
    ["receipt", "outbox_id", "attempts"].forEach(k => delete message[k]);
    message.handoffs = [];
    [saved, steps] = [null, []];
    const page = devices(Object.assign({set_handoff_default: backend().set_handoff_default}, api));
    await page.ready;
    await page.settle();
    page.fire(main(), "click");
    await page.settle();
    assert.deepEqual([always().checked, always().disabled], [false, false]);
    goTo(page, "codex");
    await page.settle();
    if (ticked) tickAlways(page);
    await confirm(page);
    assert.deepEqual([steps.filter(s => !s.startsWith("preview")), dialog(), toast()],
                     [asked, null, "Codex has the prompt filled in. Switch to it and press Send." + unsaved]);
  }
  // A card always asks, and its target is for that card.
  Object.assign(message, {card, body: "", chain: [], card_state: "pending", seq: 1, handoffs: []});
  const page = devices({client_device_card_continue_options: () => ({ok: true, targets: targets(), workspace: "/w"})});
  await page.ready;
  await page.settle();
  page.fire(one(".device-handoff-btn"), "click");
  await page.settle();
  assert.ok(dialog().querySelector("select.device-handoff-select"));
  assert.equal(always(), null);
});
""")

    def test_a_failure_is_said_in_the_dialog_with_a_new_review(self):
        self.node(r"""
let tries = 0;
const answers = [{ok: false, outcome: "failed", code: "open_failed", error: "Could not open this target."}, {ok: true, outcome: "started"}];
const page = devices({client_devices_confirm: (_action, _values, hash) => { steps.push(hash); return answers[tries++]; }});
run(async () => {
  await page.ready;
  await page.settle();
  page.fire(main(), "click");
  await page.settle();
  assert.deepEqual([chosen(), reason(), toast(), says()],
                   ["claude-cli", "Could not open this target.", "", ["Hand off to Claude Code CLI", false]]);
  page.fire(dialog().querySelector(".device-modal-confirm"), "click");
  await page.settle();
  // The first review was used up by the attempt: the second try has one of its own.
  assert.deepEqual(steps, ["preview claude-cli", "h1", "preview claude-cli", "h3"]);
  assert.deepEqual([dialog(), toast()], [null, "Started Claude Code CLI in a new terminal"]);
});
""")

    def test_another_conversation_hears_nothing_of_it(self):
        # Another conversation is shown while the message is on its way, before its review is back or after: it goes all
        # the same, once, without a dialog or a toast there, and the page is fetched again. Staying, both are (control).
        self.node(r"""
const failed = {ok: false, outcome: "failed", code: "open_failed", error: "Could not open this target."};
run(async () => {
  for (const late of ["review", "answer"]) {
    for (const good of [false, true]) {
      for (const stays of [false, true]) {
        peer = "b";
        let sent = 0, fetched = 0;
        const gates = {review: defer(), answer: defer()};
        gates[late === "review" ? "answer" : "review"].resolve();
        const page = devices({
          client_devices_messages: who => { fetched += 1; return {ok: true, messages: who === "b" ? [copy(message)] : []}; },
          client_devices_preview: async () => { await gates.review.promise; return {ok: true, raw: "Hello", preview_hash: "h",
            targets: targets(), workspace: "/w", workspace_state: "linked"}; },
          client_devices_confirm: async () => { sent += 1; await gates.answer.promise; return good ? {ok: true, outcome: "started"} : failed; }});
        await page.ready;
        await page.settle();
        page.fire(main(), "click");
        await page.settle();
        assert.deepEqual([says(), sent], [["Handing off…", true], late === "review" ? 0 : 1]);
        if (!stays) {
          peer = "c";
          await window.DotBridgeV2.refresh();
          await page.settle();
        }
        const before = fetched;
        gates[late].resolve();
        await page.settle();
        const what = [late, good, stays].join(" ");
        assert.equal(sent, 1, what);
        assert.equal(Boolean(dialog()), stays && !good, what);
        assert.equal(toast(), stays && good ? "Started Claude Code CLI in a new terminal" : "", what);
        assert.ok(fetched > before, what);
      }
    }
  }
});
""")

    def test_another_button_of_the_conversation_does_not_stop_it(self):
        # The dialog of a card, opened before the review is back: the message still goes to the default, and a
        # failure is said (over the other dialog, which stays). Only asking (the control), its dialog is not opened any
        # more: the last button pressed has its own. "Mark as read" of another message is not in the way at all: it asks
        # nothing, so a failure or the question is in the message's own dialog, as always.
        self.node(r"""
const failed = {ok: false, outcome: "failed", code: "open_failed", error: "Could not open this target."};
const started = "Started Claude Code CLI in a new terminal", other = "Continue handoff", own = "Review message before AI handoff";
const DIALOG = [["claude-cli", {ok: true, outcome: "started"}, ["claude-cli"], started, other],
                ["claude-cli", failed, ["claude-cli"], "Could not open this target.", other],
                ["claude-cli", null, [], "This message has changed.", other], [null, null, [], "", other]];
const READ = [["claude-cli", {ok: true, outcome: "started"}, ["claude-cli"], started, null],
              ["claude-cli", failed, ["claude-cli"], "", own], [null, failed, [], "", own]];
run(async () => {
  for (const [reads, set, answer, sent, said, shown] of [...DIALOG.map(c => [false, ...c]), ...READ.map(c => [true, ...c])]) {
    saved = set;
    steps = [];
    const what = [reads, set, answer && answer.ok].join(" ");
    const gate = defer(), second = Object.assign(copy(message), {id: "n", at: "2032-04-11T10:01:00Z", body: "Second"});
    const third = Object.assign(copy(message), {id: "c", at: "2032-04-11T10:02:00Z", body: "", chain: [], card_state: "pending",
      card: {repo: "example-org/orchard", branch: "main", commit: "c".repeat(40), from_ai: "AI", done: ["Sorted the pears"],
             unfinished: [], next: [], notes: []}});
    const page = devices({
      client_devices_messages: () => ({ok: true, messages: [copy(message), copy(second), third]}),
      client_device_card_continue_options: () => ({ok: true, targets: targets(), workspace: "/w"}),
      client_devices_mark_read: id => {
        assert.equal(id, "n");
        Object.assign(second, {receipt: "pending", outbox_id: "job2", attempts: 0});
        return {ok: true, queued: true, job: "job2", launched: false, groups: []};
      },
      client_devices_preview: async () => {
        await gate.promise;
        return !answer ? {ok: false, error: "This message has changed."}
          : {ok: true, raw: "Hello", preview_hash: "h", targets: targets(), workspace: "/w", workspace_state: "linked"};
      },
      client_devices_confirm: (_action, values) => { steps.push(values.target); return answer; }});
    await page.ready;
    await page.settle();
    page.fire(main(), "click");
    await page.settle();
    page.fire(reads ? all(".device-msg-card .msg-actions .btn-soft").filter(b => text(b) === "Mark as read")[1]
      : one(".device-handoff-btn"), "click");
    await page.settle();
    gate.resolve();
    await page.settle();
    assert.deepEqual([steps, toast(), dialog() && text(one(".device-modal .device-modal-title"))], [sent, said, shown], what);
    assert.equal(main().disabled, false, what);
    if (reads) assert.equal(second.receipt, "pending", what);
  }
});
""")

    def test_the_keyboard_goes_on_from_the_message(self):
        # The conversation is drawn anew once the message is read: the focus is on the new button.
        self.node(r"""
run(async () => {
  const page = devices();
  await page.ready;
  await page.settle();
  const was = main();
  was.focus();
  page.fire(was, "click");
  await page.settle();
  assert.deepEqual(says(), ["Hand off again to Claude Code CLI", false]);
  assert.ok(main() !== was && document.activeElement === main());
});
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class PreviewTests(PageTest):
    def test_the_browser_preview_shows_every_case(self):
        # ?handoff= in the preview: the button, then what a press does, and what an AI got is marked as read (not the
        # folder or a copied prompt).
        self.node(BACK + SPLIT + r"""
const preview = async (name, more) => {
  const page = openPage("chat.html", {search: "?preview=1&lang=en&handoff=" + name + (more || ""), hash: ""});
  await page.ready;
  await page.settle();
  return page;
};
const slot = () => { const b = all(".msg-actions .btn-soft")[0]; return [text(b), b.disabled]; };
run(async () => {
  for (const [name, words, asks, said] of [
      ["ask", "Hand off to AI…", "claude", ""], ["cli", "Hand off to Claude Code CLI", null, ""],
      ["gone", "Hand off to AI…", "", ""], ["none", "Hand off to AI…", "file", ""],
      ["unlinked", "Hand off to Claude Code CLI", "claude-cli", ""],
      ["fail", "Hand off to Claude Code CLI", "claude-cli", "Could not open this target. Choose another one."]]) {
    const page = await preview(name);
    assert.deepEqual(says(), [words, false], name);
    page.fire(main(), "click");
    await page.settle();
    assert.equal(dialog() ? chosen() : null, asks, name);
    if (dialog()) assert.equal(reason(), said, name);
    if (name === "none") {
      assert.deepEqual(dialog().querySelector("select").options.map(o => o.value).filter(Boolean), ["file", "clipboard"]);
      page.fire(dialog().querySelector(".device-modal-confirm"), "click");
      await page.settle();
      assert.deepEqual([slot(), says()], [["Mark as read", false], [words, false]]);   // opened only: it still waits
    }
    if (name === "cli") assert.deepEqual([slot(), says()], [["Mark as read", true], ["Hand off again to Claude Code CLI", false]]);
  }
  // A device's messages have the same default; without a folder for them it asks.
  const device = await preview("cli", "&devices=active&device=desk");
  assert.deepEqual(says(), ["Hand off to Claude Code CLI", false]);
  device.fire(main(), "click");
  await device.settle();
  assert.equal(chosen(), "claude-cli");
  device.fire(dialog().querySelector(".device-modal-controls .btn-soft"), "click");
  await window.DotBridgeData.setDeviceHandoffFolder("/demo/inbox");
  device.fire(main(), "click");
  await device.settle();
  assert.deepEqual([dialog(), says()], [null, ["Hand off again to Claude Code CLI", false]]);
});
""")


if __name__ == "__main__":
    unittest.main()
