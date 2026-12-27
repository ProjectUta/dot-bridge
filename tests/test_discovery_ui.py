"""The groups found on this device, on the sidebar and at the top of the add panel (swall/web/v2/discovered.js): what is
clicked stays where it is and says what happens, one click joins only when the check says so, and the settings take
an ignored one back.

Node runs the real sidebar page in tests/fake_dom.js behind a fake backend that keeps the list as the real one does.
"""
import shutil
import unittest

from tests.test_ui_in_place import PageTest, SIDEBAR
from tests.ui_css import sheet

# A backend with four groups found: joined and ignored ones are left out of what it lists, as discovery.view does.
FOUND = SIDEBAR + r"""
const item = (github, subgroup, folder, branch) => ({key: github + (subgroup ? "/" + subgroup : ""), github,
  subgroup: subgroup || null, branch: branch || "main", folder: folder || null});
const items = [item("o/a", "chat"), item("demo/library", null, "D:\\Projects\\library", "feature"),
               item("demo/library", "side-proj", "D:\\Projects\\library", "feature"), item("demo/notes", null, "/srv/notes")];
let more = false;
const ignored = [], calls = [];
const added = () => snapshot.groups.map(g => g.group);
const list = () => copy({items: items.filter(i => !ignored.includes(i.key) && !added().includes(i.key)), more,
  ignored: items.filter(i => ignored.includes(i.key)).map(({key, github, subgroup}) => ({key, github, subgroup}))});
const ready = (github, group) => ({ok: true, code: "ready", status: "将加入", key: github + (group ? "/" + group : ""),
  github, group: group || undefined, branch: "main", exposure: "private", me: "me", path: "/demo/clone",
  workdir: null, workdir_candidates: [], one_click: true});
let answer = ready;
const found = more => sidebar(Object.assign({
  drawer_data: () => copy(Object.assign({}, snapshot, {discovered: list()})),
  client_discovered: refresh => { calls.push(["discovered", refresh]); return Object.assign({ok: true}, list()); },
  client_discovery_ignore: (key, on) => {
    calls.push(["ignore", key, on]);
    if (on) ignored.push(key); else ignored.splice(ignored.indexOf(key), 1);
    return {ok: true, item: key, ignored: on};
  },
  client_add_group_check: (github, branch, clone, group) => {
    calls.push(["check", github, branch, group || null]);
    return answer(github, group, branch);
  },
  client_add_group: (github, workdir, confirm, branch, status, clone, group) => {
    calls.push(["join", github, workdir, branch, status, group || null]);
    const key = github + (group ? "/" + group : "");
    snapshot.groups.unshift({group: key, label: key, me: "me"});
    return {ok: true, code: "joined", status: "已加入", key};
  }}, more || {}));
const box = id => $(id || "found-groups");
const lines = id => [...$((id || "found-groups") + "-list").children];
const names = id => lines(id).map(el => text(el.querySelector(".found-groups-name") || el));
const act = (row, id) => lines(id)[row].querySelector(".found-groups-act");
const cross = (row, id) => lines(id)[row].querySelector(".found-groups-ignore");
// What a row says on its second line: where it was found, or what was done with it.
const says = (row, id) => text([...lines(id)[row].querySelectorAll(".found-groups-where, .found-groups-status")]
  .find(el => !el.classList.contains("is-hidden-el")));
const hidden = el => Boolean(el.closest(".is-hidden-el"));
const enter = el => el.dispatchEvent({type: "mouseenter"});
const leave = el => el.dispatchEvent({type: "mouseleave"});
const ALL = ["o/a · chat", "demo/library", "demo/library · side-proj", "demo/notes"];
const order = () => [...$("group-nav-list").children].map(el => el.dotBridgeKey);
const refresh = async page => { await window.DotBridgeV2.refresh(); await page.settle(); };
// A closed menu is hidden by the style sheet, which the fake DOM has not: said here, or the group list's order would
// be held all the time (test_ui_in_place).
const start = async page => {
  let proto = Object.getPrototypeOf($("pending-context-menu"));
  while (proto && !Object.prototype.hasOwnProperty.call(proto, "checkVisibility")) proto = Object.getPrototypeOf(proto);
  delete proto.checkVisibility;
  const layer = el => el.closest(".context-menu");
  window.getComputedStyle = global.getComputedStyle = el => ({getPropertyValue: () => "", display: "block",
    visibility: layer(el) && !layer(el).classList.contains("is-open") ? "hidden" : "visible"});
  await page.ready;
  await page.settle();
};
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class FoundGroupsTests(PageTest):
    def test_the_line_under_the_group_list(self):
        self.node(FOUND + r"""
const page = found();
run(async () => {
  await start(page);
  const order = [...$("found-groups").parentNode.children].map(el => el.id);
  assert.deepEqual(order.slice(-3), ["group-nav-list", "found-groups", "open-add-group-btn"]);
  assert.ok(!hidden(box()) && hidden($("found-groups-list")));                      // one line, folded
  assert.equal(text($("found-groups-toggle").firstElementChild), "Found on this device: 4");
  page.fire($("found-groups-toggle"), "click");
  assert.ok(!hidden($("found-groups-list")));
  assert.equal($("found-groups-toggle").getAttribute("aria-expanded"), "true");
  assert.deepEqual(names(), ALL);
  assert.deepEqual([0, 1, 3].map(i => says(i)), ["A repository you have joined", "D:\\Projects\\library", "/srv/notes"]);
  assert.equal(lines()[1].querySelector(".workdir-found-path").title, "D:\\Projects\\library");
  assert.deepEqual([text(act(0)), cross(0).title], ["Join", "Ignore"]);
  // More than are listed: said at the end. Another language: the same rows, in its words.
  more = true;
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(names(), ALL.concat("There are more"));
  const before = lines();
  DotBridgeI18n.setLang("ja");
  assert.ok(same(lines(), before));
  assert.deepEqual([text(act(0)), says(0), names()[4]], ["参加", "参加済みのリポジトリ", "ほかにもあります"]);
  await page.settle();
  // None left: no line at all.
  items.length = 0;
  more = false;
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.ok(hidden(box()));
});
""")

    def test_joined_with_one_click_where_it_is(self):
        # T36, T38: nothing moves under the pointer, neither in this list nor in the group list above it.
        self.node(FOUND + r"""
const held = defer();
const page = found({client_add_group: (...args) => { calls.push(["join", ...args]); return held.promise; }});
run(async () => {
  await start(page);
  page.fire($("found-groups-toggle"), "click");
  enter(box());
  const before = lines(), groups = [...$("group-nav-list").children];
  page.fire(act(0), "click");
  assert.deepEqual([says(0), act(0).getAttribute("aria-disabled"), cross(0).disabled], ["Joining…", "true", true]);
  page.fire(act(0), "click");                                        // pressed again: nothing
  await page.settle();
  // The branch its repository's group is on; no working folder is chosen; no panel opens.
  assert.deepEqual(calls, [["check", "o/a", "main", "chat"],
                           ["join", "o/a", null, true, "main", "将加入", null, "chat"]]);
  snapshot.groups.unshift({group: "o/a/chat", label: "A · chat", me: "me"});
  await window.DotBridgeV2.refresh();                                // the backend's list has it no more
  await page.settle();
  held.resolve({ok: true, code: "joined", status: "已加入", key: "o/a/chat"});
  await page.settle();
  assert.ok(same(lines(), before));
  assert.deepEqual([says(0), act(0).disabled, cross(0).disabled], ["Joined", true, true]);
  assert.ok(same([...$("group-nav-list").children], groups), "a group above moved the list");
  assert.ok(!$("add-group-sheet").classList.contains("is-open"));
  assert.equal(toast(), "");
  leave(box());
  assert.deepEqual(names(), ALL.slice(1));
  assert.ok(same(lines(), before.slice(1)));
  assert.equal($("group-nav-list").children.length, groups.length + 1);
  await page.settle();
});
""")

    def test_the_group_list_above_keeps_its_order_while_this_one_is_held(self):
        # T38: another order, or two groups gone quiet (a fold: the list gets lower), would move the rows down here.
        self.node(FOUND + r"""
const page = found();
const AB = ["group:o/a", "group:o/b"], BA = ["group:o/b", "group:o/a"];
run(async () => {
  await start(page);
  assert.deepEqual(order(), AB);
  enter(box());
  snapshot.groups.reverse();
  await refresh(page);
  assert.deepEqual(order(), AB);
  snapshot.groups.forEach(g => { g.band = "quiet"; });
  await refresh(page);
  assert.deepEqual(order(), AB);
  snapshot.groups.forEach(g => { g.band = "active"; });
  await refresh(page);
  leave(box());
  assert.deepEqual(order(), BA);                                     // left: at once
  snapshot.groups.reverse();                                         // control: the pointer is not in it
  await refresh(page);
  assert.deepEqual(order(), AB);
  document.hasFocus = () => true;                                    // the keyboard in it holds it too
  document.focusVisible = true;
  act(0).focus();
  snapshot.groups.reverse();
  await refresh(page);
  assert.deepEqual(order(), AB);
  $("open-settings-btn").focus();
  page.fire(box(), "focusout");
  page.runTimers();
  assert.deepEqual(order(), BA);
  await page.settle();
});
""")

    def test_from_the_group_list_into_this_one_the_order_waits_on(self):
        self.node(FOUND + r"""
const page = found();
const groups = $("group-nav-list");
run(async () => {
  await start(page);
  const before = order();
  enter(groups);
  snapshot.groups.reverse();
  await refresh(page);
  groups.dispatchEvent({type: "mouseleave", relatedTarget: $("found-groups-toggle")});
  enter(box());
  assert.deepEqual(order(), before);
  leave(box());
  assert.deepEqual(order(), before.slice().reverse());
  enter(groups);
  snapshot.groups.reverse();
  await refresh(page);
  groups.dispatchEvent({type: "mouseleave", relatedTarget: $("open-add-group-btn")});   // control: past it
  assert.deepEqual(order(), before);
  await page.settle();
});
""")

    def test_a_group_that_comes_another_way_is_shown_at_once(self):
        # Control for the one above: only while the pointer is in the list of found ones does a new group wait.
        self.node(FOUND + r"""
const page = found();
run(async () => {
  await start(page);
  const count = () => $("group-nav-list").children.length;
  snapshot.groups.push({group: "o/new", label: "New", me: "me"});
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(count(), 3);
  // Without any group yet the list says so; the first one joined from here comes when it is left.
  snapshot.groups.length = 0;
  await window.DotBridgeV2.refresh();
  await page.settle();
  const none = text($("group-nav-list"));
  enter(box());
  page.fire(act(3), "click");
  await page.settle();
  assert.equal(text($("group-nav-list")), none);
  leave(box());
  assert.ok(text($("group-nav-list")).includes("demo/notes"));
  await page.settle();
});
""")

    def test_ignoring_only_those_clicked_and_taking_it_back(self):
        self.node(FOUND + r"""
const page = found();
run(async () => {
  await start(page);
  page.fire($("found-groups-toggle"), "click");
  enter(box());
  const before = lines();
  page.fire(cross(1), "click");
  page.fire(cross(2), "click");
  assert.deepEqual([says(1), text(act(1)), cross(1).disabled], ["Ignored", "Undo", true]);
  await page.settle();
  assert.ok(same(lines(), before));
  assert.deepEqual(ignored.slice(), ["demo/library", "demo/library/side-proj"]);
  assert.deepEqual([says(0), says(3)], ["A repository you have joined", "/srv/notes"]);
  page.fire(act(1), "click");
  page.fire(act(1), "click", {detail: 2});                           // the second of a double click joins nothing
  assert.deepEqual([says(1), text(act(1))], ["D:\\Projects\\library", "Join"]);
  await page.settle();
  assert.ok(same(lines(), before));
  assert.deepEqual(ignored.slice(), ["demo/library/side-proj"]);
  assert.ok(!calls.some(call => call[0] === "check" || call[0] === "join"));
  leave(box());
  assert.deepEqual(names(), [ALL[0], ALL[1], ALL[3]]);
  assert.ok(lines()[1] === before[1] && lines()[2] === before[3]);
  await page.settle();
  page.fire(act(1), "click");                                        // control: a single one does
  await page.settle();
  assert.ok(calls.some(call => call[0] === "join"));
});
""")

    def test_what_could_not_be_saved_or_joined_is_as_it_was(self):
        self.node(FOUND + r"""
const page = found({client_discovery_ignore: () => ({ok: false, error: "busy"}),
                    client_add_group: () => ({ok: false, code: "join_failed", error: "Another task is running"})});
run(async () => {
  await start(page);
  page.fire($("found-groups-toggle"), "click");
  enter(box());
  page.fire(cross(0), "click");
  assert.equal(says(0), "Ignored");
  await page.settle();
  assert.deepEqual([says(0), text(act(0)), cross(0).disabled], ["A repository you have joined", "Join", false]);
  assert.equal(toast(), "Could not save that. Try again.");
  page.fire(act(1), "click");
  await page.settle();
  assert.deepEqual([says(1), act(1).getAttribute("aria-disabled"), act(1).disabled], ["D:\\Projects\\library", "false", false]);
  assert.equal(toast(), "Another task is running");
});
""")

    def test_one_that_needs_a_look_opens_the_panel_at_its_check(self):
        # Public, internal, unknown, read-only: the page looks at one_click alone.
        self.node(FOUND + r"""
const page = found();
run(async () => {
  await start(page);
  page.fire($("found-groups-toggle"), "click");
  for (const more of [{exposure: "public"}, {exposure: "internal"}, {exposure: "unknown"},
                      {code: "readonly", status: "只读加入", reason: "没有推送权限"}]) {
    answer = (github, group) => Object.assign(ready(github, group), more, {one_click: false});
    enter(box());
    page.fire(act(2), "click");
    await page.settle();
    assert.ok($("add-group-sheet").classList.contains("is-open"), JSON.stringify(more));
    assert.deepEqual([$("add-group-link").value, $("add-group-branch").value], ["demo/library", "main"]);
    assert.ok(!hidden($("add-group-check-result")) && text($("add-group-check-result")).includes("demo/library/side-proj"));
    assert.ok(hidden($("add-found-groups-list")));                   // folded: the result is what to look at
    assert.equal(says(2), "D:\\Projects\\library");                  // the row waits as it was
    leave(box());
    page.fire($("add-group-close-btn"), "click");
    await page.settle();
  }
  assert.ok(!calls.some(call => call[0] === "join"));
  // Joined from the panel: that group, not the repository's default one.
  page.fire(act(2), "click");
  await page.settle();
  page.fire($("add-group-primary-btn"), "click");
  await page.settle();
  assert.deepEqual(calls.filter(call => call[0] === "join"), [["join", "demo/library", null, "main", "只读加入", "side-proj"]]);
});
""")

    def test_a_panel_or_a_card_in_use_is_not_taken_over(self):
        self.node(FOUND + r"""
const held = defer();
const page = found({client_add_group_check: () => held.promise});
run(async () => {
  await start(page);
  page.fire($("found-groups-toggle"), "click");
  page.fire(act(3), "click");
  page.fire($("open-add-group-btn"), "click");                       // meanwhile the user types a link
  $("add-group-link").value = "o/typed";
  await page.settle();
  held.resolve(Object.assign(ready("demo/notes"), {one_click: false}));
  await page.settle();
  assert.equal($("add-group-link").value, "o/typed");
  assert.ok(hidden($("add-group-check-result")));
  assert.ok(toast().startsWith("demo/notes needs a look"), toast());
});
""")

    def test_the_branch_of_a_clone_is_asked_only_when_the_repository_has_no_such_group(self):
        self.node(FOUND + r"""
const page = found();
run(async () => {
  await start(page);
  page.fire(act(1), "click");
  await page.settle();
  assert.deepEqual(calls.splice(0), [["check", "demo/library", null, null],
                                     ["join", "demo/library", null, "main", "将加入", null]]);
  answer = (github, group, branch) => branch ? Object.assign(ready(github, group), {branch})
    : {ok: false, code: "no_group", error: "no such group"};
  page.fire(act(1), "click");
  await page.settle();
  assert.deepEqual(calls.splice(0), [["check", "demo/library", null, "side-proj"],
                                     ["check", "demo/library", "feature", "side-proj"],
                                     ["join", "demo/library", null, "feature", "将加入", "side-proj"]]);
  assert.equal(names()[1], "demo/notes");
  // The repository's branch is the clone's: not asked again.
  const no = branch => ({ok: false, code: "no_bridge", status: "no_bridge", github: "demo/notes", branch,
    exposure: "private", error: "no bridge", can_create: false, one_click: false});
  answer = () => no("main");
  page.fire(act(1), "click");
  await page.settle();
  assert.deepEqual(calls.splice(0), [["check", "demo/notes", null, null]]);
  assert.equal($("add-group-branch").value, "main");
  page.fire($("add-group-close-btn"), "click");
  // Asked again and that failed: the first answer is the one to look at.
  let last = {ok: false, code: "network", error: "GitHub cannot be reached"};
  answer = (github, group, branch) => branch ? last : no("trunk");
  page.fire(act(1), "click");
  await page.settle();
  assert.deepEqual(calls.splice(0), [["check", "demo/notes", null, null], ["check", "demo/notes", "main", null]]);
  assert.equal($("add-group-branch").value, "trunk");
  page.fire($("add-group-close-btn"), "click");
  last = Object.assign(ready("demo/notes"), {exposure: "public", one_click: false});   // control: one that did not
  page.fire(act(1), "click");
  await page.settle();
  assert.equal($("add-group-branch").value, "main");
});
""")

    def test_the_add_panel_has_the_same_list_at_its_top(self):
        self.node(FOUND + r"""
const early = item("aa/early", null, "D:\\Projects\\early");
const looked = defer();
const page = found({client_discovered: refresh => { calls.push(["discovered", refresh]); return looked.promise; }});
const panel = "add-found-groups", height = () => $(panel + "-list").style["--found-height"];
run(async () => {
  await start(page);
  page.fire($("open-add-group-btn"), "click");
  await page.settle();
  assert.deepEqual(calls, [["discovered", true]]);
  assert.ok($("add-step-check").firstElementChild === box(panel) && !hidden($(panel + "-list")));
  assert.deepEqual(names(panel), ALL);
  // What the look on opening finds goes after the rows that are there, in the height they have: the row under the
  // pointer and the link field below stay where they are. The same for a snapshot that comes meanwhile.
  const drawn = lines(panel);
  items.unshift(early);
  $(panel + "-list").getBoundingClientRect = () => ({height: 120.5});
  looked.resolve(Object.assign({ok: true}, list()));
  await page.settle();
  assert.deepEqual(names(panel), ALL.concat("aa/early"));
  assert.ok(same(lines(panel).slice(0, 4), drawn));
  assert.equal(height(), "120.5px");
  assert.equal(text($(panel + "-label")), "Found on this device: 5");
  assert.deepEqual(names(), ["aa/early"].concat(ALL));               // control: the one not in use is in order
  enter($("add-group-sheet"));
  await refresh(page);
  assert.ok(same(lines(panel).slice(0, 4), drawn));
  leave($("add-group-sheet"));                                       // left: in order, as high as its rows
  assert.deepEqual(names(panel), ["aa/early"].concat(ALL));
  assert.equal(height(), "");
  items.shift();
  await refresh(page);
  assert.equal(names(panel)[0], "aa/early");                         // one that is gone goes when it is left
  enter($("add-group-sheet"));
  leave($("add-group-sheet"));
  assert.deepEqual(names(panel), ALL);
  items.push(item("demo/late", null, "D:\\Projects\\late"));
  await refresh(page);
  // What is clicked stays as it is while the pointer is anywhere in the panel.
  enter($("add-group-sheet"));
  const before = lines(panel);
  page.fire(cross(0, panel), "click");
  page.fire(act(4, panel), "click");
  await page.settle();
  assert.ok(same(lines(panel), before));
  assert.deepEqual([says(0, panel), says(4, panel)], ["Ignored", "Joined"]);
  assert.deepEqual(names(), ALL.slice(1));                           // the sidebar behind it is not held
  leave($("add-group-sheet"));
  assert.deepEqual(names(panel), ALL.slice(1));
  // One that needs a look: its result is in the panel, and the row says where.
  answer = (github, group) => Object.assign(ready(github, group), {exposure: "public", one_click: false});
  enter($("add-group-sheet"));
  page.fire(act(2, panel), "click");
  await page.settle();
  assert.deepEqual([says(2, panel), $("add-group-link").value], ["See the result below", "demo/notes"]);
  assert.ok(!hidden($("add-group-check-result")));
  leave($("add-group-sheet"));
  assert.equal(says(2, panel), "/srv/notes");
  await page.settle();
});
""")

    def test_the_add_panel_opened_with_none_known(self):
        # No line and no gap for it; what is found meanwhile waits until the panel is left or opened again, so the
        # link field stays where it is, also while the user types there with the pointer elsewhere.
        self.node(FOUND + r"""
const all4 = items.splice(0);
let looked = defer();
const page = found({client_discovered: () => looked.promise});
const panel = "add-found-groups";
const line = () => [box(panel).classList.contains("is-hidden-el"), hidden($(panel + "-list"))];
run(async () => {
  await start(page);
  page.fire($("open-add-group-btn"), "click");
  await page.settle();
  assert.deepEqual(line(), [true, true]);
  page.fire($("add-group-link"), "keydown", {key: "o"});
  looked.resolve({ok: true, items: [], more: false, ignored: []});   // nothing
  await page.settle();
  assert.deepEqual(line(), [true, true]);
  assert.ok(hidden(box()));                                          // control: the sidebar has no line then
  page.fire($("add-group-close-btn"), "click");
  looked = defer();
  page.fire($("open-add-group-btn"), "click");
  await page.settle();
  items.push(...all4);
  looked.resolve(Object.assign({ok: true}, list()));
  await page.settle();
  assert.deepEqual(line(), [true, true]);                            // found now: nothing moves here
  assert.deepEqual([hidden(box()), names()], [false, ALL]);          // control: the sidebar has them
  enter($("add-group-sheet"));
  leave($("add-group-sheet"));                                       // left: its line comes, folded
  assert.deepEqual(line(), [false, true]);
  assert.equal(text($(panel + "-label")), "Found on this device: 4");
  page.fire($(panel + "-toggle"), "click");                          // opened by the user: all of them
  assert.deepEqual([line()[1], names(panel)], [false, ALL]);
  page.fire($("add-group-close-btn"), "click");
  page.fire($("open-add-group-btn"), "click");                       // known by now: open from the start
  await page.settle();
  assert.deepEqual(line(), [false, false]);
});
""")

    def test_what_was_done_in_a_panel_that_is_closed_is_forgotten(self):
        # Closed without the pointer leaving it: a group joined there and left later is found again.
        self.node(FOUND + r"""
const page = found();
const panel = "add-found-groups";
run(async () => {
  await start(page);
  page.fire($("open-add-group-btn"), "click");
  await page.settle();
  enter($("add-group-sheet"));
  page.fire(act(0, panel), "click");
  await page.settle();
  assert.equal(says(0, panel), "Joined");
  await refresh(page);
  assert.equal(says(0, panel), "Joined");                            // control: open, it still says so
  page.fire($("add-group-close-btn"), "click");
  await refresh(page);
  assert.deepEqual(names(), ALL.slice(1));
  snapshot.groups.shift();
  await refresh(page);
  assert.deepEqual(names(), ALL);
});
""")

    def test_the_settings_take_an_ignored_one_back(self):
        self.node(FOUND + r"""
ignored.push("demo/library/side-proj", "demo/notes");
const page = found();
run(async () => {
  await start(page);
  assert.deepEqual(names(), ALL.slice(0, 2));
  const settingsBox = "setting-found-ignored";
  const openGeneral = async () => {
    page.fire($("open-settings-btn"), "click");
    await page.settle();
    const general = $("settings-open-general");
    assert.ok(!hidden(general) && !general.disabled);
    page.fire(general, "click");
    await page.settle();
    assert.ok(!hidden($("settings-general")));
  };
  await openGeneral();
  assert.ok(!hidden($(settingsBox)));
  assert.deepEqual(names(settingsBox), [ALL[2], ALL[3]]);
  const before = lines(settingsBox);
  page.fire(act(0, settingsBox), "click");
  assert.deepEqual([text(act(0, settingsBox)), act(0, settingsBox).disabled], ["Undone", true]);
  await page.settle();
  assert.ok(same(lines(settingsBox), before));
  assert.deepEqual(ignored.slice(), ["demo/notes"]);
  assert.deepEqual(names(), ALL.slice(0, 3));
  page.fire($("close-settings-btn"), "click");
  await openGeneral();
  assert.deepEqual(names(settingsBox), [ALL[3]]);
  page.fire(act(0, settingsBox), "click");
  await page.settle();
  page.fire($("close-settings-btn"), "click");
  await openGeneral();
  assert.ok(hidden($(settingsBox)));                                 // none: nothing about it
});
""")

    def test_the_preview_plays_it_through(self):
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=zh", hash: ""});
const lines = () => [...$("found-groups-list").children];
run(async () => {
  await page.ready;
  await page.settle();
  assert.equal(text($("found-groups-toggle").firstElementChild), "在本机发现 4 个");
  page.fire(lines()[1].querySelector(".found-groups-act"), "click");
  await page.settle();
  assert.equal(text($("found-groups-toggle").firstElementChild), "在本机发现 3 个");
  assert.ok(text($("group-nav-list")).includes("tide-log"));
  page.fire(lines()[2].querySelector(".found-groups-act"), "click");   // the public one: looked at first
  await page.settle();
  assert.ok($("add-group-sheet").classList.contains("is-open"));
});
""")

    def test_places_and_heights_are_kept_by_the_style_sheet(self):
        css = sheet("dotbridge.css")
        # What sets its own display is hidden by a rule of its own: folded, or with nothing found.
        self.assertRegex(css, r"\.found-groups\.is-hidden-el,\s+\.found-groups-list\.is-hidden-el,\s+"
                              r"#setting-found-ignored\.is-hidden-el \{\s+display: none;")
        self.assertRegex(css, r"\n\.found-groups-list \{[^}]*\n  height: var\(--found-height, auto\);\s+"
                              r"max-height: clamp\(48px, 60vh - 320px, 200px\);[^}]*overflow-y: auto;")
        self.assertRegex(css, r"\n#add-found-groups-list \{\s+scrollbar-gutter: stable;")
        self.assertRegex(css, r"\.found-groups-where,\s+\.found-groups-status \{\s+height: 18px;")
        self.assertRegex(css, r"\.found-groups-act:disabled,\s+\.found-groups \.found-groups-ignore:disabled \{\s+"
                              r"visibility: hidden;")


if __name__ == "__main__":
    unittest.main()
