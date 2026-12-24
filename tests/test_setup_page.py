"""The setup wizard does not jump and does not repeat itself.

A choice shows on its own control and nowhere else; a click moves nothing around it; a redraw keeps the elements that
have not changed. The page tests run the real page on tests/fake_dom.js, which applies no CSS and has no sizes; where a
style rule keeps the place of something, the rule is checked.
"""
import re
import shutil
import unittest

from tests.i18n_node import V2
from tests.test_i18n_page_states import css, node, rule

def px(selector, name):
    return float(re.search(r"(?:^|\s)" + name + r": (-?[\d.]+)px", rule("setup.css", selector)).group(1))


PAGE = r"""
const open = async (query, lang = "en") => {
  const page = openPage("setup.html", {search: "?preview=1&lang=" + lang + "&" + query, hash: ""});
  await page.settle();
  page.press = async el => { page.fire(el, "click"); await page.settle(); };
  page.confirm = () => page.press($("setup-dialog-confirm"));
  return page;
};
// What can be read on the page, a closed dialog left out.
const texts = () => visibleTexts("#setup-dialog-backdrop");
// The elements of the page (or of a part of it) in order: the same ones after a redraw, not others that look the same.
const elements = (part = "body") => document.querySelectorAll(part + " *").filter(el => !el.closest("#toast, #setup-dialog-backdrop"));
const same = (before, why, part) => {
  const now = elements(part);
  assert.equal(now.length, before.length, why);
  before.forEach((el, at) => assert.ok(el === now[at], why + " " + el.localName + "#" + el.id + "." + el.className));
};
// Keeps the answers of a method back: held[0]() gives the first call its answer, held[0](value) gives it this one.
const hold = name => {
  const D = window.DotBridgeData, real = D[name].bind(D), held = [];
  D[name] = (...args) => new Promise(resolve => held.push(value => resolve(value === undefined ? real(...args) : value)));
  return held;
};
// A browser takes the focus from a button that is switched off or goes away.
const blurred = () => { document.activeElement = document.body; };
const chosen = list => $(list).children.filter(el => el.getAttribute("aria-checked") === "true").map(el => el.textContent);
const STEPS = ["prefs", "tools", "github", "ai", "finish"];
"""


class PlaceTests(unittest.TestCase):
    """What keeps its place in the style sheet."""

    def test_the_cards_keep_their_width_when_the_page_starts_to_scroll(self):
        body = rule("setup.css", ".setup-body")
        self.assertIn("overflow-y: scroll;", body)
        bar = int(re.search(r"width: (\d+)px;", rule("setup.css", ".setup-body::-webkit-scrollbar")).group(1))
        right, left = re.search(r"padding: \d+px (\d+)px \d+px (\d+)px;", body).groups()
        self.assertEqual(int(right) + bar, int(left))

    def test_a_button_is_as_wide_as_the_widest_of_its_labels(self):
        self.assertIn("display: inline-grid;", rule("setup.css", ".setup-page [data-room]"))
        other = rule("setup.css", ".setup-page [data-room]::after")
        for part in ("content: attr(data-room);", "white-space: pre;", "height: 0;", "visibility: hidden;"):
            self.assertIn(part, other)

    def test_an_installation_takes_the_place_of_the_package_and_its_button(self):
        self.assertRegex(css("setup.css"), r"\.setup-card\.has-install > \.setup-meta-grid,\s*"
                                           r"\.setup-card\.has-install > \.setup-progress-box \{\s*grid-area: 2 / 1;\s*\}")
        self.assertIn("grid-area: 2 / 2;", rule("setup.css", ".setup-card.has-install > .setup-btn-row"))
        # The package keeps its height under the progress. Cancel has a border, so Install has one too.
        self.assertIn("visibility: hidden;", rule("setup.css", ".setup-card.is-installing > .setup-meta-grid"))
        self.assertIn("border: 1px solid transparent;", rule("setup.css", ".setup-card.has-install .setup-btn--primary"))

    def test_the_title_has_room_for_two_lines_where_some_steps_need_them(self):
        line = px(".setup-desc", "font-size") * float(re.search(r"line-height: ([\d.]+);", rule("setup.css", ".setup-desc")).group(1))
        self.assertEqual(px('html.setup-page:not([lang|="zh"]) .setup-desc', "min-height"), 2 * line)

    def test_the_word_later_stands_in_line_with_the_cards(self):
        padding = re.search(r"padding: 0 (\d+)px;", rule("setup.css", ".setup-btn")).group(1)
        self.assertEqual(px(".setup-footer-left .setup-btn--ghost", "margin-left"), -int(padding))

    def test_rows_and_notes_are_as_high_with_and_without_what_comes_and_goes(self):
        # The row of a tool: with or without its sign-in button.
        padding = px(".setup-cli-row", "padding")
        self.assertEqual(px(".setup-cli-row", "min-height"), px(".setup-btn--sm", "height") + 2 * padding + 2)
        # The name of the key: with or without the button that deletes it.
        self.assertEqual(px(".setup-api-saved-bar", "min-height"), px(".setup-api-saved-bar .setup-btn", "height"))
        # The offer to skip AI, and what takes its place.
        self.assertRegex(css("setup.css"), r"\.setup-skip-row,\s*#ai-skip-active-banner \{\s*min-height: \d+px;\s*\}")
        # Every kind of tag has a border, so that a tag keeps its size when the state changes.
        self.assertIn("border: 1px solid transparent;", rule("setup.css", ".setup-pill"))
        for kind in ("ok", "warn", "danger", "info", "muted"):
            self.assertNotRegex(rule("setup.css", ".setup-pill--" + kind), r"border:|padding")
        # The result of a test stands beside the buttons, not under them: two lines in their height.
        page = (V2 / "setup.html").read_text("utf-8")
        row = page[page.rindex('<div class="setup-btn-row">', 0, page.index('id="ai-api-feedback"')):]
        self.assertIn('id="ai-api-save-btn"', row[:row.index('id="ai-api-feedback"')])
        line = px(".setup-api-test-msg", "font-size") * float(re.search(r"line-height: ([\d.]+);", rule("setup.css", ".setup-api-test-msg")).group(1))
        self.assertLessEqual(2 * line, px(".setup-btn", "height"))

    def test_what_a_screen_reader_is_told_is_still_there(self):
        page = (V2 / "setup.html").read_text("utf-8")
        for name, part in (("pref-handoff-error", 'role="alert"'), ("pref-workdir-error", 'role="alert"'),
                           ("pref-workdir-picker-note", 'aria-live="polite"'), ("global-error-box", 'role="alert"'),
                           ("gh-login-error", 'role="alert"'), ("gh-devices-error", 'role="alert"'), ("toast", 'aria-live="polite"'),
                           ("gh-auth-pill", 'role="status"'), ("gh-login-phase-text", 'aria-live="polite"'),
                           ("gh-device-box", 'aria-live="polite"'), ("ai-api-saved-pill", 'role="status"'),
                           ("ai-api-feedback", 'aria-live="polite"'), ("ai-skip-active-banner", 'tabindex="-1"'),
                           ("pref-handoff-none-note", 'role="status"'), ("ai-cli-none-note", 'role="status"'),
                           ("pref-handoff-list", 'role="radiogroup"'), ("ai-default-options", 'role="radiogroup"'),
                           ("ai-default-options", 'aria-labelledby="ai-default-title"')):
            tag = re.search(r'<[^>]*\bid="' + name + r'"[^>]*>', page).group()
            self.assertIn(part, tag, name)

    def test_later_stays_where_it_is_on_every_step(self):
        page = (V2 / "setup.html").read_text("utf-8")
        left = page[page.index('<div class="setup-footer-left">'):page.index('<div class="setup-footer-right">')]
        self.assertEqual(re.findall(r'id="([\w-]+)"', left), ["later-btn"])
        right = page[page.index('<div class="setup-footer-right">'):page.index("</footer>")]
        self.assertEqual(re.findall(r'id="([\w-]+)"', right), ["footer-note", "back-btn", "next-btn", "finish-btn"])

    def test_the_devices_come_up_below_the_account_and_the_identity(self):
        # What is known of them comes later than the rest of the step.
        page = (V2 / "setup.html").read_text("utf-8")
        step = page[page.index('id="pane-github"'):page.index('id="pane-ai"')]
        self.assertEqual(re.findall(r'<div class="setup-card[^"]*" id="([\w-]+)"', step), ["gh-auth-card", "gh-identity-card", "gh-devices-card"])

    def test_what_skipping_means_stands_where_the_offer_stood(self):
        # Everything that comes and goes on the AI step is below what stays: a click moves nothing above it.
        page = (V2 / "setup.html").read_text("utf-8")
        order = ["ai-mode-grid", "ai-cli-none-note", "ai-cli-panel", "ai-api-panel", "ai-default-card", "ai-skip-row",
                 "ai-skip-active-banner"]
        at = [page.index(f'id="{name}"') for name in order]
        self.assertEqual(at, sorted(at))


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class RedrawTests(unittest.TestCase):
    def test_checking_again_with_the_same_result_keeps_every_element(self):
        node(self, PAGE + r"""
for (const step of STEPS) for (const state of ["mixed", "active-api", "missing", "plaintext"]) {
  const page = await open("step=" + step + "&state=" + state);
  const before = elements(), read = texts();
  await page.press($("recheck-btn"));
  same(before, step + " " + state);
  assert.deepEqual(texts(), read, step + " " + state);
}
""")

    def test_choosing_keeps_the_buttons_and_says_nothing(self):
        node(self, PAGE + r"""
let page = await open("step=prefs&state=logged-in");
let before = elements();
for (const at of [2, 3, 0]) {
  await page.press($("pref-handoff-list").children[at]);
  assert.deepEqual(chosen("pref-handoff-list"), [["Claude", "Claude Code CLI", "Codex CLI", "Just open the handoff folder"][at]]);
}
await page.press($("pref-workdir-choose-btn"));
assert.ok($("pref-workdir-input").value);
await page.press($("pref-workdir-clear-btn"));
same(before, "preferences");
assert.equal($("toast").textContent, "");

page = await open("step=ai&state=mixed");
before = ["#pane-ai", "#setup-rail", "#setup-footer"].map(part => [part, elements(part)]);
for (const at of [1, 2, 3, 0]) {
  const option = $("ai-default-options").children[at];
  await page.press(option);
  assert.deepEqual(chosen("ai-default-options"), [option.textContent]);
}
before.forEach(([part, list]) => same(list, "default backend", part));
assert.equal($("toast").textContent, "");
""")

    def test_a_choice_is_not_undone_by_a_check_that_was_asked_for_before_it(self):
        node(self, PAGE + r"""
for (const [step, list, at] of [["prefs", "pref-lang-grid", 2], ["prefs", "pref-handoff-list", 2], ["ai", "ai-default-options", 1]]) {
  const page = await open("step=" + step + "&state=mixed");
  const D = window.DotBridgeData, read = D.preferences.bind(D), option = $(list).children[at], seen = new Set();
  let late;
  D.preferences = () => read().then(old => new Promise(resolve => { late = () => resolve(old); }));
  await page.press($("recheck-btn"));
  D.preferences = read;
  page.fire(option, "click");                                     // while the check is out: its answer has the old value
  seen.add(chosen(list).join());
  late();
  for (let round = 0; round < 20; round += 1) { await page.settle(1); seen.add(chosen(list).join()); }
  assert.deepEqual([...seen], [option.textContent], list);
}
for (const [step, list, at] of [["prefs", "pref-handoff-list", 2], ["ai", "ai-default-options", 1]]) {
  const page = await open("step=" + step + "&state=mixed");
  const D = window.DotBridgeData, read = D.preferences.bind(D), option = $(list).children[at];
  let late;
  D.preferences = () => read().then(old => new Promise(resolve => { late = () => resolve(old); }));
  await page.press($("recheck-btn"));
  D.preferences = read;
  await page.press(option);                                       // chosen, saved and read again before the old answer
  late();
  await page.settle();
  assert.deepEqual(chosen(list), [option.textContent], list);
}
""")

    def test_another_language_keeps_the_buttons_and_starts_no_check_in_sight(self):
        node(self, PAGE + r"""
let page = await open("step=prefs&state=logged-in");
const buttons = $("pref-lang-grid").children.concat($("setup-step-list").children);
buttons[2].focus();
await page.press(buttons[2]);
assert.equal($("step-heading").textContent, "基本設定");
$("pref-lang-grid").children.concat($("setup-step-list").children).forEach((el, at) => assert.ok(el === buttons[at]));
assert.deepEqual([chosen("pref-lang-grid"), document.activeElement], [["日本語ja"], buttons[2]]);

// The check that follows a choice is not one the user asked for: the button at the top right does not start to turn.
page = await open("step=prefs&state=logged-in");
let finish;
window.DotBridgeData.setupStatus = () => new Promise(resolve => { finish = resolve; });
await page.press($("pref-lang-grid").children[0]);
assert.ok(finish);
assert.deepEqual([$("recheck-btn").disabled, $("recheck-btn-label").textContent], [false, "重新检测"]);
""")

    def test_only_the_icon_of_the_check_button_moves(self):
        node(self, PAGE + r"""
for (const [lang, word, busy] of [["zh", "重新检测", "检测中…"], ["en", "Re-check", "Checking…"], ["ja", "再検出", "検出中…"]]) {
  const page = await open("step=tools&state=mixed", lang), held = hold("setupStatus"), button = $("recheck-btn");
  const look = () => [$("recheck-btn-label").textContent, button.classList.contains("is-busy"), button.disabled, button.getAttribute("aria-busy"), button.getAttribute("aria-label") || ""];
  button.focus();
  page.fire(button, "click");
  blurred();
  await page.settle();
  assert.deepEqual(look(), [word, true, true, "true", busy], lang);
  held[0]();
  await page.settle();
  assert.deepEqual(look(), [word, false, false, "false", ""], lang);
  assert.equal(document.activeElement, button);                   // the keyboard is back on it
  page.fire(button, "click");
  $("later-btn").focus();                                         // it stays where the user went meanwhile
  await page.settle();
  held[1]();
  await page.settle();
  assert.equal(document.activeElement, $("later-btn"));
}
""")

    def test_a_step_opens_at_its_top(self):
        node(self, PAGE + r"""
let page = await open("step=ai&state=mixed");
const body = $("setup-body");
for (const id of ["next-btn", "back-btn"]) {
  body.scrollTop = 190;
  await page.press($(id));
  assert.equal(body.scrollTop, 0, id);
}
body.scrollTop = 190;
await page.press($("recheck-btn"));
await page.press($("ai-default-options").children[1]);
await page.press($("setup-step-list").children[3].children[0]);   // the open step
assert.equal(body.scrollTop, 190);                                // nothing but another step scrolls the page
page = await open("step=prefs&state=mixed");
const saves = hold("setHandoffDefault");
page.fire($("pref-handoff-list").children[1], "click");           // Next waits for it
$("setup-body").scrollTop = 40;
await page.press($("next-btn"));
assert.equal($("step-heading").textContent, "Preferences");
saves[0]();
await page.settle();
assert.deepEqual([$("step-heading").textContent, $("setup-body").scrollTop], ["Git & GitHub CLI", 0]);
""")

    def test_next_and_finish_are_equally_wide(self):
        node(self, PAGE + r"""
for (const lang of ["zh", "en", "ja"]) {
  await open("step=ai&state=mixed", lang);
  const [next, finish] = ["next-btn", "finish-btn"].map($);
  assert.deepEqual([next.getAttribute("data-room"), finish.getAttribute("data-room")], [finish.textContent, next.textContent], lang);
}
""")

    def test_an_older_check_does_not_replace_a_newer_one(self):
        node(self, PAGE + r"""
const page = await open("step=tools&state=missing");
const D = window.DotBridgeData, read = D.setupStatus.bind(D), answers = [];
D.setupStatus = () => new Promise(resolve => answers.push(resolve));
await page.press($("pref-lang-grid").children[0]);               // a quiet check is on its way
await page.press($("recheck-btn"));
assert.equal(answers.length, 2);
const old = await read(), now = JSON.parse(JSON.stringify(old));
now.git = {available: true, private: true, version: "2.56.1", release_date: "2026-11-30", age_days: 13};
answers[1](now);
await page.settle();
answers[0](old);
await page.settle();
assert.ok($("tools-cards-root").children[0].textContent.includes("已就绪"));
assert.equal($("recheck-btn").disabled, false);
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class BackendChoiceTests(unittest.TestCase):
    def test_a_choice_shows_at_once_and_is_taken_back_when_it_is_refused(self):
        node(self, PAGE + r"""
const page = await open("step=ai&state=mixed");
const D = window.DotBridgeData, options = $("ai-default-options").children;
let answer;
D.setSetupBackend = () => new Promise(resolve => { answer = resolve; });
await page.press(options[1]);
assert.deepEqual(chosen("ai-default-options"), [options[1].textContent]);   // before the answer
answer({ok: false, error: "Settings are locked"});
await page.settle();
assert.deepEqual(chosen("ai-default-options"), [options[0].textContent]);
assert.equal($("toast").textContent, "Settings are locked");
D.setSetupBackend = () => Promise.reject(new Error("the window is closing"));
await page.press(options[1]);
assert.deepEqual(chosen("ai-default-options"), [options[0].textContent]);
assert.equal($("toast").textContent, "Operation failed. Re-check and try again.");
""")

    def test_the_last_of_several_quick_choices_counts(self):
        node(self, PAGE + r"""
const page = await open("step=ai&state=mixed");
const D = window.DotBridgeData, save = D.setSetupBackend.bind(D), options = $("ai-default-options").children;
const asked = [], seen = new Set();
D.setSetupBackend = (id, confirmed) => new Promise(resolve => asked.push([id, () => resolve(save(id, confirmed))]));
for (const at of [1, 0, 1]) page.fire(options[at], "click");
page.fire(options[1], "click");                                  // chosen already: not sent again
for (let at = 0; at < 3; at += 1) {
  await page.settle();
  assert.equal(asked.length, at + 1);                             // one after another
  chosen("ai-default-options").forEach(text => seen.add(text));
  asked[at][1]();
}
await page.settle();
chosen("ai-default-options").forEach(text => seen.add(text));
assert.deepEqual(asked.map(([id]) => id), ["codex", "claude", "codex"]);
assert.deepEqual([...seen], [options[1].textContent]);           // never back to an earlier one in between
""")

    def test_the_only_backend_is_not_chosen_for_the_user_and_choosing_opens_no_form(self):
        node(self, PAGE + r"""
const page = await open("step=ai&state=logged-in");
assert.equal($("ai-default-options").children.length, 1);
assert.deepEqual(chosen("ai-default-options"), []);
assert.deepEqual([$("next-btn").disabled, $("footer-note").textContent], [true, "Choose a default AI, or skip for now"]);
await page.press($("ai-default-options").children[0]);
assert.deepEqual([$("next-btn").disabled, $("footer-note").textContent], [false, ""]);
await page.press($("recheck-btn"));
assert.ok(hidden($("ai-cli-panel")) && hidden($("ai-api-panel")));
""")

    def test_a_way_to_use_ai_opens_and_closes_with_its_card(self):
        node(self, PAGE + r"""
const page = await open("step=ai&state=mixed"), cli = $("ai-mode-cli-btn"), api = $("ai-mode-api-btn");
const now = () => [cli, api].map(card => [card.getAttribute("aria-expanded"), card.classList.contains("is-active")].join()).concat(hidden($("ai-cli-panel")), hidden($("ai-api-panel")));
const NONE = ["false,false", "false,false", true, true], CLI = ["true,true", "false,false", false, true], API = ["false,false", "true,true", true, false];
if (now()[0] === "true,true") await page.press(cli);
assert.deepEqual(now(), NONE);
for (const [card, want] of [[cli, CLI], [cli, NONE], [api, API], [api, NONE], [cli, CLI], [api, API], [cli, CLI], [cli, NONE]]) {
  await page.press(card);
  assert.deepEqual(now(), want);
}
await page.press($("recheck-btn"));          // a check does not open what was closed
assert.deepEqual(now(), NONE);
await page.press(api);
$("ai-api-key-input").value = "typed";
await page.press(api);
await page.press(api);
assert.equal($("ai-api-key-input").value, "typed");
""")

    def test_the_default_is_said_in_one_place(self):
        node(self, PAGE + r"""
for (const [lang, word] of [["zh", /默认/], ["en", /default/i], ["ja", /既定/]]) {
  const page = await open("step=ai&state=mixed", lang);
  const said = visibleTexts("#toast, #setup-rail, #setup-footer").filter(text => word.test(text));
  assert.deepEqual(said, [$("ai-default-title").textContent], lang);
  // All that can be chosen are there, whichever format the form below shows, and so the chosen one always is.
  const all = $("ai-default-options").children.map(el => el.textContent);
  assert.equal(all.length, 5);   // Claude, Codex, Antigravity (sign-in unknown) and the two APIs set up
  await page.press($("ai-mode-api-btn"));
  for (const id of ["anthropic", "gemini", "openai"]) {
    $("ai-api-protocol").value = id;
    page.fire($("ai-api-protocol"), "change");
    assert.deepEqual($("ai-default-options").children.map(el => el.textContent), all);
    assert.equal(chosen("ai-default-options").length, 1);
  }
}
""")

    def test_skipping_says_what_it_means_where_the_offer_was_and_nowhere_else(self):
        node(self, PAGE + r"""
for (const state of ["logged-in", "missing"]) {
  const page = await open("step=ai&state=" + state);
  const note = hidden($("ai-cli-none-note"));
  await page.press($("ai-skip-btn"));
  await page.confirm();
  assert.ok(hidden($("ai-skip-row")) && !hidden($("ai-skip-active-banner")));
  assert.equal($("ai-skip-active-banner").children[0].textContent, "Currently selected: No AI analysis");
  assert.equal(document.activeElement, $("ai-skip-active-banner"));   // the button that was pressed is gone
  assert.equal(hidden($("ai-cli-none-note")), note);
  assert.equal($("toast").textContent, "");
  assert.equal($("next-btn").disabled, false);
}
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class QuietTests(unittest.TestCase):
    def test_a_key_that_is_saved_or_deleted_shows_before_the_next_check_is_back(self):
        node(self, PAGE + r"""
const page = await open("step=ai&state=missing");
await page.press($("ai-mode-api-btn"));
const fill = (id, value) => { $(id).value = value; page.fire($(id), "input"); };
fill("ai-api-model-input", "demo-model");
fill("ai-api-key-input", "sk-demo-1234567890");
const D = window.DotBridgeData, read = D.setupStatus.bind(D);
D.setupStatus = () => new Promise(() => {});                     // this one takes its time
await page.press($("ai-api-save-btn"));
await page.confirm();
assert.deepEqual([$("ai-api-save-btn").textContent, $("ai-api-saved-pill").textContent, $("ai-api-key-input").value],
  ["Save", "Saved", ""]);
assert.ok(!hidden($("ai-default-card")) && $("ai-default-options").textContent.includes("demo-model"));
assert.ok(!hidden($("ai-api-delete-btn")));
await page.press($("ai-api-delete-btn"));
await page.press($("ai-api-delete-confirm"));
assert.equal($("ai-api-saved-pill").textContent, "Not configured");
assert.ok(hidden($("ai-default-card")) && hidden($("ai-api-delete-btn")));
assert.deepEqual([$("toast").textContent, $("recheck-btn").disabled], ["", false]);
// The answer agrees with what is on screen: nothing is drawn again.
D.setupStatus = read;
await page.press($("ai-api-test-btn"));                           // no key: the reason beside the button
assert.equal($("ai-api-feedback").textContent, "Enter an API key first.");
const before = elements();
await page.press($("recheck-btn"));
same(before, "after the check");
""")

    def test_while_a_request_is_out_only_its_button_says_so(self):
        node(self, PAGE + r"""
const page = await open("step=ai&state=active-api");
$("ai-api-key-input").value = "sk-demo-1234567890";
for (const [button, method, busy] of [["ai-api-test-btn", "apiTest", "Testing…"], ["ai-api-save-btn", "apiSave", "Saving…"]]) {
  let answer;
  window.DotBridgeData[method] = () => new Promise(resolve => { answer = resolve; });
  const idle = $(button).textContent;
  assert.equal($(button).getAttribute("data-room"), busy);        // the width it needs then is there already
  await page.press($(button));
  await page.confirm();
  assert.deepEqual([$(button).textContent, $(button).getAttribute("data-room"), $("ai-api-feedback").textContent], [busy, idle, ""]);
  answer({ok: false, error: "Offline"});
  await page.settle();
  assert.deepEqual([$(button).textContent, $("ai-api-feedback").textContent], [idle, "Offline"]);
  assert.ok($("ai-api-feedback").classList.contains("is-error") && $("ai-api-feedback").classList.contains("setup-btn-note"));
}
assert.equal($("toast").textContent, "");
""")

    def test_signing_in_and_cancelling_are_seen_on_the_card(self):
        node(self, PAGE + r"""
const page = await open("step=github&state=logged-out");
const D = window.DotBridgeData, login = $("gh-login-btn"), idle = login.textContent, before = texts();
let phase = {ok: true, phase: "starting"}, jobs = 0;
D.setupGhLogin = () => Promise.resolve({ok: true, job: ++jobs, phase: "starting"});
D.setupGhPoll = () => Promise.resolve(phase);
const poll = async answer => { phase = answer; page.runTimers(); await page.settle(); };
await page.press(login);
await page.confirm();
assert.deepEqual([login.textContent, login.disabled, $("gh-login-phase-text").textContent], [idle, true, "Starting device authorization…"]);
const device = {ok: true, phase: "device", code: "ABCD-1234", url: "https://github.com/login/device"};
await poll(device);
assert.ok(texts().includes("ABCD-1234"));
const drawn = elements(), read = ["gh-device-code", "gh-device-heading", "gh-login-phase-text"].map(id => [id, $(id).childNodes[0]]);
await poll(device);                                               // the same again: a screen reader has nothing new to read
same(drawn, "polling");
read.forEach(([id, text]) => assert.ok(text && $(id).childNodes[0] === text, id));
await page.press($("gh-cancel-btn"));
assert.equal($("gh-login-phase-text").textContent, "");
await poll({ok: false, done: true, phase: "cancelled"});
assert.deepEqual(texts(), before);
await page.press(login);
await page.confirm();
const github = {logged_in: true, login: "mistfin", plaintext: false}, identity = {name: "mistfin", email: "42+mistfin@example.invalid", source: "github"};
const status = D.setupStatus.bind(D);
D.setupStatus = () => status().then(now => Object.assign(now, {github, identity}));
await poll({ok: true, done: true, phase: "done", github, identity});
assert.equal($("toast").textContent, "");
assert.equal($("gh-auth-pill").textContent, "Signed in");
assert.ok(hidden($("gh-login-actions")));                         // no empty row where the buttons were
""")

    def test_an_identity_that_is_missing_is_said_once(self):
        node(self, PAGE + r"""
for (const lang of ["zh", "en", "ja"]) {
  await open("step=github&state=logged-out", lang);
  const card = $("gh-identity-card");
  assert.ok(hidden($("gh-identity-meta")) && !hidden($("gh-identity-missing-note")), lang);
  await open("step=github&state=logged-in", lang);
  assert.ok(!hidden($("gh-identity-meta")) && hidden($("gh-identity-missing-note")), lang);
}
""")

    def test_an_installed_tool_takes_the_place_of_the_progress_in_one_go(self):
        node(self, PAGE + r"""
const page = await open("step=tools&state=missing");
const D = window.DotBridgeData, card = $("tools-cards-root").children[0], read = D.setupStatus.bind(D);
const bar = card.querySelector(".setup-progress-box");
D.setupInstallPoll = () => Promise.resolve({ok: true, done: true, phase: "done"});
let answer;
D.setupStatus = () => new Promise(resolve => { answer = resolve; });
await page.press(button(card, "Install"));
await page.confirm();
page.runTimers();
await page.settle();
// Installed; the check is still out. No "not installed" and no Install button in between, and nothing to cancel.
assert.ok(!hidden(bar) && hidden(card.querySelector(".setup-btn--primary")) && button(card, "Cancel").disabled);
assert.ok(!card.textContent.includes("Not installed"));
const status = await read();
status.git = {available: true, private: true, version: "2.56.1", release_date: "2026-11-30", age_days: 13};
answer(status);
await page.settle();
assert.ok(hidden(bar) && card.textContent.includes("Ready") && card.textContent.includes("2.56.1"));
assert.equal(card.querySelectorAll(".setup-callout").filter(el => !hidden(el)).length, 0);
assert.equal($("toast").textContent, "");
""")

    def test_a_connected_computer_is_said_on_the_card_or_on_another_step_by_a_notice(self):
        node(self, PAGE + r"""
for (const step of ["github", "ai"]) {
  const page = await open("step=github&state=logged-in");
  const D = window.DotBridgeData;
  await page.press($("gh-devices-join-btn"));
  D.hasBackend = () => true;
  await page.confirm();
  assert.ok(!hidden($("gh-devices-code-box")) && hidden($("gh-devices-pill")));
  const waiting = await D.devicesStatus();
  D.devicesStatus = () => Promise.resolve(Object.assign({}, waiting, {status: "active", code: null}));
  if (step === "ai") await page.press($("next-btn"));
  page.runTimers();
  await page.settle();
  const words = "Connected. You can send messages now.";
  assert.equal($("toast").textContent, step === "ai" ? words : "");
  if (step === "ai") await page.press($("back-btn"));
  assert.ok(hidden($("gh-devices-code-box")) && !hidden($("gh-devices-done-box")));
  assert.equal($("gh-devices-done-box").textContent, words);
  assert.equal($("gh-devices-code").textContent, "");
}
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class OneAfterAnotherTests(unittest.TestCase):
    """Something is pressed while the last thing is still being saved or checked. The real backend takes one write at
    a time and refuses the next one at once."""

    def test_finish_waits_for_a_choice_that_is_still_being_saved(self):
        node(self, PAGE + r"""
const refusal = {ok: false, error: "Settings are locked"};
for (const [state, at, answer] of [["mixed", 1], ["logged-in", 0], ["mixed", 1, refusal]]) {
  const page = await open("step=ai&state=" + state), options = $("ai-default-options").children;
  const before = chosen("ai-default-options"), saves = hold("setSetupBackend");
  let asked = 0;
  window.DotBridgeData.setupFinish = () => { asked += 1; return Promise.resolve({ok: true}); };
  const look = () => [asked, $("finish-btn").disabled, $("recheck-btn").disabled, $("footer-note").textContent, $("toast").textContent];
  await page.press(options[at]);
  await page.press($("next-btn"));
  await page.press($("finish-btn"));
  assert.deepEqual(look(), [0, true, true, "", ""], state);
  saves[0](answer);
  await page.settle();
  if (!answer) {
    assert.deepEqual(look(), [1, true, false, "", ""], state);     // accepted: the window is going
    continue;
  }
  // Taken back, with the reason. What was to be finished has changed, so that is for the user to say again.
  assert.deepEqual([chosen("ai-default-options"), look()], [before, [0, false, false, "", "Settings are locked"]]);
  await page.press($("finish-btn"));
  assert.equal(asked, 1);
}
""")

    def test_a_choice_that_is_refused_on_the_way_out_keeps_the_window_once(self):
        node(self, PAGE + r"""
const page = await open("step=ai&state=mixed"), D = window.DotBridgeData, saves = hold("setSetupBackend");
let left = 0;
D.hasBackend = () => true;
D.setupLater = () => { left += 1; return Promise.resolve({ok: true}); };
page.fire($("ai-default-options").children[1], "click");
await page.press($("later-btn"));
assert.equal(left, 0);
saves[0]({ok: false, error: "Settings are locked"});
await page.settle();
assert.deepEqual([left, $("toast").textContent, $("later-btn").disabled], [0, "Settings are locked", false]);
await page.press($("later-btn"));
assert.equal(left, 1);
""")

    def test_a_check_asked_for_while_a_choice_is_saved_does_not_undo_it(self):
        node(self, PAGE + r"""
for (const [step, state, list, at, method] of [["ai", "mixed", "ai-default-options", 1, "setSetupBackend"], ["ai", "logged-in", "ai-default-options", 0, "setSetupBackend"],
    ["prefs", "mixed", "pref-handoff-list", 2, "setHandoffDefault"], ["prefs", "mixed", "pref-lang-grid", 2, "setPreferences"]]) {
  const page = await open("step=" + step + "&state=" + state), option = $(list).children[at];
  const saves = hold(method), checks = hold("setupStatus"), seen = new Set();
  const look = async () => { for (let round = 0; round < 10; round += 1) { seen.add(chosen(list).join() + "|" + $("next-btn").disabled); await page.settle(1); } };
  page.fire(option, "click");
  page.fire($("recheck-btn"), "click");
  await look();
  saves[0]();
  await look();
  for (const answer of checks) { answer(); await look(); }
  assert.deepEqual([...seen], [option.textContent + "|false"], list + " " + state);
  assert.equal($("recheck-btn").disabled, false);
}
""")

    def test_checks_that_come_back_in_another_order_leave_finish_on(self):
        node(self, PAGE + r"""
const page = await open("step=finish&state=mixed"), checks = hold("setupStatus");
const look = () => [$("finish-btn").disabled, $("footer-note").textContent, $("setup-step-list").children[4].children[0].title];
assert.deepEqual(look(), [false, "", "Finish · Ready"]);
await page.press($("recheck-btn"));
assert.deepEqual(look(), [true, "", "Finish · Ready"]);            // off while it checks; nothing is missing
await page.press($("pref-lang-grid").children[0]);
await page.press($("pref-lang-grid").children[1]);                 // two more checks, and English again
assert.equal(checks.length, 3);
for (const at of [2, 1, 0]) { checks[at](); await page.settle(); }
assert.deepEqual([look(), $("recheck-btn").disabled], [[false, "", "Finish · Ready"], false]);
""")

    def test_a_check_in_the_background_does_not_say_that_something_is_missing(self):
        node(self, PAGE + r"""
let page = await open("step=ai&state=active-api");
const checks = hold("setupStatus"), finish = hold("setupFinish");
const look = () => [$("footer-note").textContent, $("finish-btn").disabled, $("toast").textContent];
$("ai-api-key-input").value = "sk-demo-1234567890";
await page.press($("ai-api-save-btn"));
await page.confirm();
await page.press($("next-btn"));
assert.deepEqual(look(), ["", false, ""]);
await page.press($("finish-btn"));
checks[0]();                                                       // the check after the key was saved
await page.settle();
assert.deepEqual(look(), ["", true, ""]);
finish[0]({ok: true});
await page.settle();
assert.deepEqual(look(), ["", true, ""]);
// What is missing is said, while it is checked again too.
page = await open("step=finish&state=missing");
const note = "Complete all required items to enable Finish";
assert.equal($("footer-note").textContent, note);
hold("setupStatus");
await page.press($("recheck-btn"));
await page.press($("back-btn"));
await page.press($("next-btn"));
assert.deepEqual(look(), [note, true, ""]);
""")

    def test_a_key_waits_for_the_choice_before_it_and_no_older_check_hides_it(self):
        node(self, PAGE + r"""
const page = await open("step=ai&state=logged-in"), D = window.DotBridgeData;
const old = JSON.parse(JSON.stringify(await D.setupStatus())), tag = () => $("ai-api-saved-pill").textContent;
await page.press($("ai-mode-api-btn"));
const checks = hold("setupStatus"), choices = hold("setSetupBackend"), keys = hold("apiSave"), gone = hold("apiDelete");
await page.press($("recheck-btn"));                                // asked before the key: its answer has none
for (const [id, value] of [["ai-api-model-input", "demo-model"], ["ai-api-key-input", "sk-demo-1234567890"]]) {
  $(id).value = value;
  page.fire($(id), "input");
}
await page.press($("ai-default-options").children[0]);
await page.press($("ai-api-save-btn"));
await page.confirm();
assert.deepEqual([keys.length, tag()], [0, "Not configured"]);
choices[0]();
await page.settle();
assert.equal(keys.length, 1);
keys[0]();
await page.settle();
assert.equal(tag(), "Saved");
checks[0](old);
await page.settle();
assert.deepEqual([tag(), $("recheck-btn").disabled], ["Saved", false]);
checks[1]();
await page.settle();
assert.deepEqual([tag(), $("ai-api-feedback").textContent, $("toast").textContent], ["Saved", "", ""]);
// Deleting waits as well.
await page.press($("ai-default-options").children[1]);
await page.press($("ai-default-options").children[0]);
await page.press($("ai-api-delete-btn"));
await page.press($("ai-api-delete-confirm"));
assert.equal(gone.length, 0);
choices[1]();
await page.settle();
choices[2]();
await page.settle();
assert.equal(gone.length, 1);
""")

    def test_devices_are_looked_at_again_when_a_newer_check_takes_the_place_of_the_one_that_asked(self):
        node(self, PAGE + r"""
const page = await open("step=github&state=logged-in"), checks = hold("setupStatus"), D = window.DotBridgeData, read = D.devicesStatus.bind(D);
let looked = 0;
D.devicesStatus = () => { looked += 1; return read(); };
await page.press($("recheck-btn"));
await page.press($("pref-lang-grid").children[0]);
checks[0]();
await page.settle();
assert.equal(looked, 0);
checks[1]();
await page.settle();
assert.equal(looked, 1);
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class FailureTests(unittest.TestCase):
    """What went wrong is on screen, not only in the page; where it cannot be seen, a notice says it."""

    def test_a_sign_in_that_failed(self):
        node(self, PAGE + r"""
for (const away of [false, true]) {
  const page = await open("step=github&state=logged-out"), D = window.DotBridgeData, box = $("gh-login-error");
  assert.ok(hidden(box));
  D.setupGhLogin = () => Promise.resolve({ok: true, job: 1, phase: "starting"});
  D.setupGhPoll = () => Promise.resolve({ok: false, done: true, phase: "failed", error: "Timed out"});
  await page.press($("gh-login-btn"));
  await page.confirm();
  if (away) await page.press($("back-btn"));
  page.runTimers();
  await page.settle();
  assert.equal($("toast").textContent, away ? "GitHub sign-in failed. Step 3 says why." : "");
  if (away) await page.press($("next-btn"));
  assert.deepEqual([box.textContent, hidden(box), $("gh-login-btn").textContent], ["Timed out", false, "Sign in to GitHub again"]);
}
""")

    def test_an_installation_that_failed(self):
        node(self, PAGE + r"""
for (const away of [false, true]) {
  const page = await open("step=tools&state=missing"), card = $("tools-cards-root").children[1];
  const box = () => card.querySelectorAll(".setup-callout--danger").filter(el => !hidden(el)).map(el => el.textContent);
  window.DotBridgeData.setupInstall = () => Promise.resolve({ok: true, job: 1, phase: "starting"});
  window.DotBridgeData.setupInstallPoll = () => Promise.resolve({ok: false, done: true, phase: "failed", error: "Disk full"});
  await page.press(button(card, "Install"));
  await page.confirm();
  if (away) await page.press($("next-btn"));
  page.runTimers();
  await page.settle();
  assert.equal($("toast").textContent, away ? "GitHub CLI (gh) could not be installed. Step 2 says why." : "");
  if (away) await page.press($("back-btn"));
  assert.deepEqual(box(), ["Disk full"]);
  window.DotBridgeData.setupInstallPoll = () => Promise.resolve({ok: true, done: false, phase: "download"});
  await page.press(button(card, "Install"));
  await page.confirm();
  assert.deepEqual(box(), []);                                     // it is being put right
}
""")

    def test_a_key_that_could_not_be_saved_tested_or_deleted(self):
        node(self, PAGE + r"""
for (const [press, method] of [["ai-api-save-btn", "apiSave"], ["ai-api-test-btn", "apiTest"]]) {
  for (const away of [false, true]) for (const answer of [{ok: false, error: "Vault is locked"}, null]) {
    const page = await open("step=ai&state=active-api"), words = answer ? "Vault is locked" : "Operation failed. Re-check and try again.";
    let end;
    window.DotBridgeData[method] = () => new Promise((resolve, reject) => { end = answer ? () => resolve(answer) : () => reject(new Error("gone")); });
    $("ai-api-key-input").value = "sk-demo-1234567890";
    await page.press($(press));
    await page.confirm();
    if (away) {
      await page.press($("next-btn"));
      assert.deepEqual([$("finish-btn").disabled, $("footer-note").textContent], [true, ""]);
    }
    end();
    await page.settle();
    assert.deepEqual([$("ai-api-feedback").textContent, $("toast").textContent, $("finish-btn").disabled], [words, away ? words : "", false]);
    assert.ok($("ai-api-feedback").classList.contains("is-error") && !$(press).disabled);
  }
}
for (const answer of [() => Promise.resolve({ok: false, error: "Vault is locked"}), () => Promise.reject(new Error("gone"))]) {
  const page = await open("step=ai&state=mixed");
  await page.press($("ai-mode-api-btn"));
  const tag = $("ai-api-saved-pill").textContent;
  window.DotBridgeData.apiDelete = answer;
  await page.press($("ai-api-delete-btn"));
  await page.press($("ai-api-delete-confirm"));
  assert.ok(["Vault is locked", "Operation failed. Re-check and try again."].includes($("toast").textContent));
  assert.ok(!$("setup-dialog-backdrop").classList.contains("is-open"));
  assert.equal($("ai-api-saved-pill").textContent, tag);
}
""")

    def test_a_terminal_that_did_not_open_and_a_computer_that_could_not_be_connected(self):
        node(self, PAGE + r"""
let page = await open("step=ai&state=logged-in");
await page.press($("ai-mode-cli-btn"));
window.DotBridgeData.setupOpenCli = () => Promise.resolve({ok: false, error: "No terminal"});
await page.press(button($("ai-cli-list"), "Sign in in terminal"));
await page.confirm();
assert.equal($("toast").textContent, "No terminal");

const box = () => [$("gh-devices-error").textContent, hidden($("gh-devices-error"))];
for (const [method, confirm] of [["devicesStartPreview", false], ["devicesStartConfirm", true]]) {
  page = await open("step=github&state=logged-in");
  assert.ok(hidden($("gh-devices-error")));
  window.DotBridgeData[method] = () => Promise.resolve({ok: false, error: "Offline"});
  await page.press($("gh-devices-join-btn"));
  if (confirm) await page.confirm();
  assert.deepEqual(box(), ["Offline", false], method);
}
""")

    def test_a_check_that_failed_in_the_background(self):
        node(self, PAGE + r"""
const page = await open("step=prefs&state=mixed"), box = $("global-error-box");
assert.ok(hidden(box));
for (const [answer, words] of [[() => Promise.resolve({ok: false, error: "Cannot read the state"}), "Cannot read the state"],
    [() => Promise.reject(new Error("gone")), "Operation failed. Re-check and try again."]]) {
  window.DotBridgeData.setupStatus = answer;
  const other = $("pref-lang-grid").children.slice(0, 2).find(el => el.getAttribute("aria-checked") !== "true");
  await page.press(other);
  assert.deepEqual([box.textContent, hidden(box)], [words, false]);
}
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class FocusTests(unittest.TestCase):
    def test_the_keyboard_goes_on_where_the_next_button_is(self):
        node(self, PAGE + r"""
// Install, Cancel and Install again are in one place.
let page = await open("step=tools&state=missing");
const card = $("tools-cards-root").children[0], D = window.DotBridgeData;
D.setupInstallPoll = (job, cancel) => Promise.resolve(cancel ? {ok: false, done: true, phase: "cancelled"} : {ok: true, done: false, phase: "download", received: 5, total: 10});
const [install, cancel] = ["Install", "Cancel"].map(text => button(card, text));
assert.deepEqual([install.parentNode === cancel.parentNode, install.getAttribute("data-room")], [true, "Install\nCancel\nCancelling…"]);
assert.equal(cancel.getAttribute("data-room"), install.getAttribute("data-room"));
assert.deepEqual([hidden(install), hidden(cancel), card.classList.contains("is-installing")], [false, true, false]);
install.focus();
page.fire(install, "click");
await page.confirm();
page.runTimers();
await page.settle();
assert.deepEqual([hidden(install), hidden(cancel), card.classList.contains("is-installing"), card.classList.contains("has-install")], [true, false, true, true]);
assert.equal(document.activeElement, cancel);
page.fire(cancel, "click");
blurred();
await page.settle();
assert.deepEqual([hidden(install), hidden(cancel), card.classList.contains("is-installing")], [false, true, false]);
assert.equal(document.activeElement, install);

page = await open("step=github&state=logged-out");
const login = $("gh-login-btn"), stop = $("gh-cancel-btn");
window.DotBridgeData.setupGhLogin = () => Promise.resolve({ok: true, job: 1, phase: "starting"});
window.DotBridgeData.setupGhPoll = () => Promise.resolve({ok: false, done: true, phase: "cancelled"});
window.DotBridgeData.setupGhCancel = () => Promise.resolve({ok: true, running: true});
await page.press(login);
await page.confirm();
stop.focus();
page.fire(stop, "click");
blurred();
await page.settle();
page.runTimers();
await page.settle();
assert.deepEqual([hidden(stop), document.activeElement], [true, login]);
""")

    def test_the_pairing_code_is_brought_into_view(self):
        node(self, PAGE + r"""
for (const press of ["gh-devices-join-btn", "gh-devices-reset-btn"]) {
  const page = await open("step=github&state=logged-in"), shown = [];
  $("gh-devices-card").scrollIntoView = how => shown.push([how, hidden($("gh-devices-actions"))]);
  await page.press($(press));
  await page.confirm();
  assert.deepEqual(shown, [[{block: "nearest", behavior: "smooth"}, true]], press);   // after the card shows it
}
""")

    def test_the_first_backend_to_choose_is_brought_into_view(self):
        node(self, PAGE + r"""
const fill = page => { for (const [id, value] of [["ai-api-model-input", "demo-model"], ["ai-api-key-input", "sk-demo-1234567890"]]) { $(id).value = value; page.fire($(id), "input"); } };
for (const [state, step, times] of [["missing", "ai", 1], ["skip", "ai", 0], ["missing", "prefs", 0]]) {
  const page = await open("step=ai&state=" + state), shown = [];
  $("ai-default-card").scrollIntoView = how => shown.push(how);
  await page.press($("ai-mode-api-btn"));
  fill(page);
  const keys = hold("apiSave");
  await page.press($("ai-api-save-btn"));
  await page.confirm();
  if (step !== "ai") await page.press($("setup-step-list").children[0].children[0]);
  keys[0]();
  await page.settle();
  assert.ok(!$("ai-default-card").classList.contains("is-hidden-el"));
  await page.press($("recheck-btn"));
  assert.deepEqual(shown, Array(times).fill({block: "nearest", behavior: "smooth"}), state + " " + step);   // once
}
// Not when the step opens: it starts at its top.
const shown = [], real = Object.getPrototypeOf($("ai-default-card")).scrollIntoView;
Object.getPrototypeOf($("ai-default-card")).scrollIntoView = function () { shown.push(this.id); };
const page = await open("step=prefs&state=logged-in");
await page.press($("setup-step-list").children[3].children[0]);
Object.getPrototypeOf($("ai-default-card")).scrollIntoView = real;
assert.deepEqual(shown, []);
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class SaidOnceTests(unittest.TestCase):
    def test_the_account_is_said_once(self):
        node(self, PAGE + r"""
for (const [lang, title] of [["zh", "GitHub 账号"], ["en", "GitHub account"], ["ja", "GitHub アカウント"]]) {
  await open("step=github&state=logged-in", lang);
  const said = document.querySelectorAll("#gh-auth-card *").filter(el => !el.children.length && !hidden(el)).map(el => el.textContent);
  assert.equal(said.filter(text => text.includes(title)).length, 1, lang);
  assert.equal(said.filter(text => /凭据|credential|認証情報/.test(text)).length, 1, lang);
  assert.equal($("gh-account-meta").children.length, 1);
}
""")

    def test_the_hint_to_check_again_is_for_a_tool_that_is_not_signed_in(self):
        node(self, PAGE + r"""
const page = await open("step=ai&state=logged-in"), D = window.DotBridgeData, hint = $("ai-cli-recheck-hint");
await page.press($("ai-mode-cli-btn"));
assert.ok(!hidden(hint));
const now = JSON.parse(JSON.stringify(await D.setupStatus()));
now.cli.forEach(tool => { tool.logged_in = true; });
D.setupStatus = () => Promise.resolve(now);
await page.press($("recheck-btn"));
assert.ok(hidden(hint) && !hidden($("ai-cli-list")));
""")

    def test_the_summary_marks_what_is_optional_and_what_is_old(self):
        node(self, PAGE + r"""
const page = await open("step=finish&state=mixed"), D = window.DotBridgeData, rows = $("finish-summary-list").children;
assert.deepEqual(rows.map(row => row.querySelectorAll(".setup-req-tag").map(el => el.textContent).join()), ["", "", "", "", "", "", "Optional"]);
for (const at of [0, 1, 2]) assert.match(rows[at].querySelector(".setup-summary-detail").textContent, /^v\d/);
const now = JSON.parse(JSON.stringify(await D.setupStatus()));
Object.assign(now.git, {age_days: 120, update_recommended: true});
Object.assign(now.gh, {age_days: 12, update_recommended: false});
Object.assign(now.python, {age_days: 12, update_recommended: false});
D.setupStatus = () => Promise.resolve(now);
await page.press($("recheck-btn"));
const details = $("finish-summary-list").querySelectorAll(".setup-summary-detail").slice(0, 3);
const dates = details.map(line => line.children[0]);
assert.deepEqual(dates.map(date => [/, 120 days ago$/.test(date.textContent), date.classList.contains("is-aged")]), [[false, false], [true, true], [false, false]]);
details.forEach(line => assert.match(line.textContent, /^v\d\S* · released \d{4}-\d\d-\d\d/));
assert.ok(!hidden($("finish-age-banner")));
// A tool of the system has no release date: its version stands alone.
const system = Object.assign({}, now, {git: Object.assign({}, now.git, {release_date: null, age_days: null, update_recommended: false})});
D.setupStatus = () => Promise.resolve(system);
await page.press($("recheck-btn"));
assert.match($("finish-summary-list").querySelectorAll(".setup-summary-detail")[1].textContent, /^v[\d.]+\w*(\.\w+)*$/);
assert.ok(hidden($("finish-age-banner")));
""")

    def test_a_version_or_a_model_stays_in_one_piece(self):
        self.assertIn("display: inline-block;", rule("setup.css", ".setup-option-detail"))
        node(self, PAGE + r"""
await open("step=ai&state=mixed");
const options = $("ai-default-options").children;
for (const option of options) {
  const [detail] = option.querySelectorAll(".setup-option-detail");
  assert.match(detail.textContent, /^\(.+\)$/);
  assert.ok(option.textContent.endsWith(" " + detail.textContent));
}
""")

    def test_linking_a_folder_asks_about_the_reminder_and_says_what_the_handoff_setting_writes(self):
        # The working folder card's tick, as the group's row offers it; what is confirmed is what is sent. The note
        # names the setting as the settings do, and the one file it writes.
        node(self, PAGE + r"""
const page = await open("step=finish&state=mixed", "zh"), D = window.DotBridgeData, links = [];
D.linkWorkdir = (...args) => { links.push(args); return Promise.resolve({ok: true}); };
D.setupChooseFolder = () => Promise.resolve({ok: true, path: "/demo/picked"});
const choose = () => $("finish-folders-list").querySelectorAll("button").find(b => b.textContent === "选择文件夹");
const box = () => $("setup-dialog-body").querySelector("input.sheet-checkbox");
await page.press(choose());
assert.equal(box().checked, true);
const words = $("setup-dialog-body").textContent;
for (const said of ["在这个文件夹的 Claude Code 会话开头提醒信件", "工作目录里的 AI 交接说明", "CLAUDE.local.md"]) {
  assert.ok(words.includes(said), words);
}
assert.ok(!words.includes("项目规则"), words);
box().checked = false;
await page.confirm();
assert.deepEqual(links.at(-1).slice(1), ["/demo/picked", true, false]);
// A row that offers it off: not ticked; ticked by the user, it is sent ticked.
const now = JSON.parse(JSON.stringify(await D.setupStatus()));
now.project_folders.forEach(row => { row.session_hooks = false; });
D.setupStatus = () => Promise.resolve(now);
await page.press($("recheck-btn"));
await page.press(choose());
assert.equal(box().checked, false);
box().checked = true;
await page.confirm();
assert.deepEqual(links.at(-1).slice(1), ["/demo/picked", true, true]);
""")

    def test_the_handoff_target_is_read_again_when_the_backend_changes(self):
        node(self, PAGE + r"""
const page = await open("step=ai&state=mixed"), D = window.DotBridgeData, read = D.preferences.bind(D);
D.preferences = () => read().then(now => Object.assign({}, now, {handoff_targets: Object.assign({}, now.handoff_targets,
  {default: "codex-cli"})}));
await page.press($("ai-default-options").children[1]);
assert.deepEqual(chosen("pref-handoff-list"), ["Codex CLI"]);
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class NoAiToolTests(unittest.TestCase):
    """A computer with no AI tool, neither an app nor a command line: steps 1 and 4 say which ones are supported."""

    NOTES = r"""
const step1 = () => $("pref-handoff-none-note"), step4 = () => $("ai-cli-none-note");
// What the backend says from now on: found: {id: [app, command line]}; supported: the product names.
const device = (D, found, supported) => {
  const status = D.setupStatus.bind(D), prefs = D.preferences.bind(D);
  D.setupStatus = () => status().then(now => Object.assign(now, supported ? {supported} : {}, {
    none_detected: !Object.values(found).some(tools => tools.includes(true)),
    cli: now.cli.map(row => Object.assign(row, {installed: Boolean((found[row.id] || [])[1])}))}));
  D.preferences = () => prefs().then(now => {
    const ai = Object.entries(found).flatMap(([id, [app, cli]]) => [
      ...(app ? [{id, label: id + " app", kind: "app"}] : []), ...(cli ? [{id: id + "-cli", label: id + " CLI", kind: "cli"}] : [])]);
    const fixed = now.handoff_targets.options.filter(o => o.kind === "file" || o.kind === "clipboard");
    return Object.assign(now, {handoff_targets: Object.assign(now.handoff_targets, {options: [...ai, ...fixed]})});
  });
};
"""

    def test_the_names_are_the_backends_joined_as_the_language_does(self):
        node(self, PAGE + self.NOTES + r"""
const LISTS = {
  zh: ["甲", "甲 和 乙", "甲、乙 和 丙", "甲、乙、丙 和 丁"],
  en: ["甲", "甲 and 乙", "甲, 乙, and 丙", "甲, 乙, 丙, and 丁"],
  ja: ["甲", "甲、乙", "甲、乙、丙", "甲、乙、丙、丁"]};
const AROUND = {zh: ["目前支持 ", "。装好其中一个后，点右上角“重新检测”。"], en: ["currently supports ", ". Once you have set one up, click Re-check at the top right."],
  ja: ["現在 ", " に対応しています。いずれかを使えるようにしたら、右上の「再検出」を押してください。"]};
for (const lang of ["zh", "en", "ja"]) for (const count of [1, 2, 3, 4]) {
  const page = await open("step=prefs&state=missing", lang);
  device(window.DotBridgeData, {}, ["甲", "乙", "丙", "丁"].slice(0, count));
  await page.press($("recheck-btn"));
  const text = AROUND[lang][0] + LISTS[lang][count - 1] + AROUND[lang][1];
  assert.ok(!hidden(step1()) && step1().textContent.endsWith(text), step1().textContent);
  await page.press($("setup-step-list").children[3].children[0]);
  assert.ok(!hidden(step4()) && step4().textContent.endsWith(text), step4().textContent);
  assert.ok(step4().textContent.includes("Dot Bridge") && step4().textContent.length > step1().textContent.length);
  assert.ok(![step1(), step4()].some(el => /[{}]|Claude|Codex|Antigravity/.test(el.textContent)));   // no name of the page's own
}
""")

    def test_it_is_there_only_while_none_of_the_six_is_detected(self):
        node(self, PAGE + self.NOTES + r"""
const NO_CLI = "No AI command-line tool was found on this device.";
for (const id of ["claude", "codex", "agy"]) for (const kind of [0, 1]) {
  const page = await open("step=prefs&state=missing"), D = window.DotBridgeData, before = [D.setupStatus, D.preferences];
  const goTo = at => page.press($("setup-step-list").children[at].children[0]);
  const labels = () => $("pref-handoff-list").children.map(el => el.textContent);
  const notes = async () => { const one = !hidden(step1()); await goTo(3); const four = !hidden(step4()) && step4().textContent; await goTo(0); return [one, four]; };
  const NONE = [true, "No AI tool was found on this computer yet. Dot Bridge is a companion to your AI subscription and currently supports "
    + "Claude Code, Codex, and Antigravity. Once you have set one up, click Re-check at the top right."];
  assert.deepEqual(await notes(), NONE);
  assert.deepEqual(labels(), ["Just open the handoff folder", "Copy the handoff prompt and paste it into a session you are using", "Ask each time"]);
  // One is there after a check: the note goes and the list has it. With an app alone, step 4 has no command line to offer.
  device(D, {[id]: [kind === 0, kind === 1]});
  await page.press($("recheck-btn"));
  assert.deepEqual(await notes(), [false, kind ? false : NO_CLI], id + kind);
  assert.equal(labels()[0], id + (kind ? " CLI" : " app"));
  await goTo(3);
  assert.equal(hidden($("ai-mode-cli-btn")), !kind);
  await goTo(0);
  // And gone again.
  [D.setupStatus, D.preferences] = before;
  await page.press($("recheck-btn"));
  assert.deepEqual(await notes(), NONE);
}
// A check that failed says nothing about the AI tools, on either step.
const page = await open("step=prefs&state=missing");
window.DotBridgeData.setupStatus = () => Promise.resolve({ok: false, error: "x"});
await page.press($("recheck-btn"));
assert.ok(hidden(step1()));
await page.press($("setup-step-list").children[3].children[0]);
assert.ok(hidden(step4()), step4().textContent);
""")

    def test_no_click_brings_it_or_takes_it_away(self):
        node(self, PAGE + self.NOTES + r"""
let page = await open("step=prefs&state=missing");
let before = elements("#pane-prefs"), words = step1().textContent;
for (const at of [0, 1, 2]) {
  await page.press($("pref-handoff-list").children[at]);
  assert.equal($("pref-handoff-list").children[at].getAttribute("aria-checked"), "true");   // file and clipboard can be chosen
  assert.ok(!hidden(step1()) && step1().textContent === words);
}
same(before, "step 1", "#pane-prefs");
page = await open("step=ai&state=missing");
words = step4().textContent;
for (const id of ["ai-mode-api-btn", "ai-mode-api-btn", "ai-skip-btn"]) {
  await page.press($(id));
  assert.ok(!hidden(step4()) && step4().textContent === words, id);
}
await page.confirm();
assert.ok(!hidden(step4()));
""")

    def test_both_steps_know_of_an_ai_set_up_since_the_last_check_once_a_choice_is_saved(self):
        node(self, PAGE + self.NOTES + r"""
for (const kind of [0, 1]) {
  const page = await open("step=prefs&state=missing"), D = window.DotBridgeData;
  const goTo = at => page.press($("setup-step-list").children[at].children[0]);
  assert.ok(!hidden(step1()));
  await goTo(3);
  assert.ok(!hidden(step4()) && step4().textContent.startsWith("No AI tool was found"));
  await goTo(0);
  // Codex is set up. Saving a choice brings the targets with it, and asks for one more check.
  device(D, {codex: [kind === 0, kind === 1]});
  const checks = hold("setupStatus");
  await page.press($("pref-handoff-list").children[0]);
  assert.equal(checks.length, 1);
  await goTo(3);   // while that check runs
  assert.ok(!step4().textContent.startsWith("No AI tool was found"), step4().textContent);
  await goTo(0);
  assert.ok(hidden(step1()));
  await goTo(3);
  checks[0]();
  await page.settle();
  assert.deepEqual([hidden(step4()), hidden($("ai-mode-cli-btn"))], kind ? [true, false] : [false, true]);
  await goTo(0);
  assert.ok(hidden(step1()));
  assert.equal($("pref-handoff-list").children[0].textContent, kind ? "codex CLI" : "codex app");
  // The check and the targets agree again: another choice asks for none.
  await page.press($("pref-handoff-list").children[1]);
  assert.equal(checks.length, 1);
}
""")

    def test_without_a_saved_target_the_summary_says_ask_each_time(self):
        node(self, PAGE + r"""
for (const [lang, ask] of [["zh", "每次询问"], ["en", "Ask each time"], ["ja", "毎回確認する"]]) {
  const page = await open("step=prefs&state=missing", lang);
  assert.deepEqual(chosen("pref-handoff-list"), [ask]);
  assert.ok($("pref-handoff-hint").textContent.includes(ask));
  const line = () => $("finish-summary-list").textContent;
  assert.ok(line().includes(ask), line());
  await page.press($("pref-handoff-list").children[0]);
  await page.press($("setup-step-list").children[4].children[0]);
  assert.ok(!line().includes(ask), line());
}
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class RulesTests(unittest.TestCase):
    """The switches of the AI instructions, on the first page as in the sidebar's settings."""

    def test_both_are_on_and_off_is_saved_at_once(self):
        node(self, PAGE + r"""
const page = await open("step=prefs"), D = window.DotBridgeData, sent = [], real = D.setPreferences.bind(D);
D.setPreferences = values => { sent.push(values); return real(values); };
const buttons = [$("pref-proj-rules-btn"), $("pref-global-rules-btn")];
const on = () => buttons.map(el => el.getAttribute("aria-checked"));
assert.deepEqual(on(), ["true", "true"]);
const card = $("pref-rules-card").textContent;
for (const said of ["CLAUDE.local.md", "all projects on this device", "repository names and local paths", "stays on this device"]) {
  assert.ok(card.includes(said), said);
}
const before = elements();
await page.press(buttons[0]);
await page.press(buttons[1]);
assert.deepEqual(sent, [{project_instructions: false}, {global_instructions: false}]);
assert.deepEqual(on(), ["false", "false"]);
assert.ok(!$("setup-dialog-backdrop").classList.contains("is-open"));
same(before, "nothing around the switches is drawn anew");
""")

    def test_the_global_files_are_turned_on_again_only_after_they_were_shown(self):
        node(self, PAGE + r"""
const page = await open("step=prefs"), D = window.DotBridgeData, sent = [], real = D.setPreferences.bind(D);
const button = $("pref-global-rules-btn"), on = () => button.getAttribute("aria-checked");
const opened = () => $("setup-dialog-backdrop").classList.contains("is-open");
await page.press(button);
D.setPreferences = values => { sent.push(values); return real(values); };
await page.press(button);
assert.ok(opened());
assert.equal(on(), "false");
const shown = (await D.preferences()).global_instructions_preview, words = $("setup-dialog-body").textContent;
for (const said of [...shown.files, shown.body, "all projects on this device"]) assert.ok(words.includes(said), said);
await page.press($("setup-dialog-cancel"));
assert.deepEqual([sent, on(), opened()], [[], "false", false]);
await page.press(button);
await page.confirm();
assert.deepEqual([sent, on(), opened()], [[{global_instructions: true, global_confirm: shown.confirm}], "true", false]);
// Refused: the switch goes back and why is said under it.
D.setPreferences = () => Promise.resolve({ok: false, error: "Settings are locked"});
await page.press(button);
assert.equal(on(), "true");
assert.equal($("pref-rules-error").textContent, "Settings are locked");
assert.ok(!$("pref-rules-error").classList.contains("is-hidden-el"));
""")

    def test_what_the_dialog_says(self):
        # The same lines on both pages. Files a commit would take along are named; nothing to agree to without a preview.
        node(self, PAGE + r"""
await open("step=prefs");
const {lines} = window.DotBridgeRulesDialog;
assert.equal(lines(null), null);
assert.equal(lines({files: ["a"], body: "b"}), null);
const all = lines({files: ["/h/CLAUDE.md"], in_git: ["/h/AGENTS.md"], linked: ["/h/GEMINI.md"],
  body: "SECTION", confirm: "x"});
assert.ok(all[0].endsWith("\n/h/CLAUDE.md"));
assert.ok(all[1].includes("Git") && all[1].endsWith("\n/h/AGENTS.md"));
assert.equal(all[2], DotBridgeI18n.T("rules.global_linked") + "\n/h/GEMINI.md");
assert.equal(all.at(-1), "SECTION");
// Nothing to write to: said so, and no tool that is not installed is named.
const none = lines({files: [], in_git: [], linked: [], body: "", confirm: "x"});
assert.deepEqual([none[0], none.length], [DotBridgeI18n.T("rules.global_no_files"), 3]);
""")


if __name__ == "__main__":
    unittest.main()
