"""The working folders found on this computer in the add group sheet and the form for creating a bridge.

Node runs the real sidebar page in tests/fake_dom.js, with a fake backend or the preview data of mock.js. The check
fills in nothing: what it found is listed under the field, with where each was found, and "Use this" only puts the
path into the field; joining and creating the bridge still wait for the user. Nothing found shows nothing.
"""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


SHEET_HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const defer = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return {promise, resolve}; };
const byId = id => document.getElementById(id);
const shown = id => !byId(id).closest(".is-hidden-el");
// The folders found under a field: each row's path, tip, button text and whether it waits.
const rows = id => shown(id) ? byId(id).querySelectorAll(".workdir-found-row").map(r =>
  [r.querySelector(".workdir-found-path").textContent, r.getAttribute("title"), r.querySelector("button").textContent,
   r.querySelector("button").disabled]) : [];
const use = (id, i) => byId(id).querySelectorAll(".workdir-found-use")[i];
"""

# Joining with a fake backend: the check fills in nothing; "Use this" fills the field, the user still joins.
SHEET_BACKEND = SHEET_HEAD + r"""
const calls = [];
let check = null, join = null;
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: [{group: "o/g", label: "G", me: "ann", members: ["ann"]}], pending: []}),
  set_language: () => ({ok: true}),
  client_add_group_check: link => { calls.push(["check", link]); return check; },
  client_add_group: (...args) => { calls.push(["join"].concat(args)); return join; },
  client_create_bridge_preview: (...args) => { calls.push(["bridge"].concat(args)); return {ok: false, error: "stop"}; }
}});
const checkLink = async link => {
  byId("add-group-link").value = link;
  page.fire(byId("add-group-check-btn"), "click");
  await page.settle();
};
run(async () => {
  await page.ready;
  page.fire(byId("open-add-group-btn"), "click");
  await page.settle();
  assert.deepEqual([shown("add-group-workdir-found"), shown("bridge-workdir-found")], [false, false]);
  // Even an old backend's "workdir" is not filled in: the field stays empty, what was found is listed under it.
  check = {ok: true, status: "将加入", key: "o/n", branch: "main", me: "ann", workdir: "/never/filled",
           workdir_candidates: [{path: "/work/n", source: "default"}, {path: "/opened/n", source: "claude"}]};
  await checkLink("o/n");
  assert.equal(byId("add-group-workdir").value, "");
  assert.ok(shown("add-join-workdir-wrap"));
  assert.deepEqual(rows("add-group-workdir-found"), [["/work/n", "在默认工作文件夹里找到", "用这个", false],
                                                     ["/opened/n", "Claude Code 打开过这个文件夹", "用这个", false]]);
  assert.equal(byId("add-group-workdir-found-label").textContent, "在本机找到：");
  // Use this fills the field and nothing else: no join, the rows as they were.
  const before = byId("add-group-workdir-found").querySelectorAll(".workdir-found-row");
  page.fire(use("add-group-workdir-found", 1), "click");
  await page.settle();
  assert.equal(byId("add-group-workdir").value, "/opened/n");
  assert.equal(document.activeElement, byId("add-group-workdir"));
  assert.deepEqual(calls, [["check", "o/n"]]);
  assert.ok(byId("add-group-workdir-found").querySelectorAll(".workdir-found-row").every((r, i) => r === before[i]));
  // Joining stays the user's own confirmation, with what is in the field; Use this waits with the form.
  const pending = defer();
  join = pending.promise;
  page.fire(byId("add-group-primary-btn"), "click");
  await page.settle();
  assert.deepEqual(calls[1], ["join", "o/n", "/opened/n", true, "main", "将加入", null]);
  assert.deepEqual(rows("add-group-workdir-found").map(r => r[3]), [true, true]);
  pending.resolve({ok: false, error: "nope"});
  await page.settle();
  assert.deepEqual(rows("add-group-workdir-found").map(r => r[3]), [false, false]);
  // A new check empties the field again; nothing found shows nothing at all.
  check = {ok: true, status: "只读加入", key: "o/m", branch: "main", me: "ann", reason: "没有推送权限",
           workdir_candidates: []};
  await checkLink("o/m");
  assert.deepEqual([byId("add-group-workdir").value, shown("add-join-workdir-wrap"),
                    shown("add-group-workdir-found")], ["", true, false]);
  // No bridge yet: the form to create one lists them under its own field.
  check = {ok: false, status: "no_bridge", code: "no_bridge", key: "o/b", branch: "main", can_create: true,
           error: "该仓库还没有桥", workdir_candidates: [{path: "/near/b", source: "sibling"}]};
  await checkLink("o/b");
  page.fire(document.querySelectorAll("#add-group-check-result .sheet-result-action")[0], "click");
  await page.settle();
  assert.deepEqual([byId("bridge-workdir").value, rows("bridge-workdir-found")],
                   ["", [["/near/b", "在其他群的工作目录旁边找到", "用这个", false]]]);
  page.fire(use("bridge-workdir-found", 0), "click");
  await page.settle();
  assert.equal(byId("bridge-workdir").value, "/near/b");
  page.fire(byId("add-group-primary-btn"), "click");
  await page.settle();
  assert.equal(calls[calls.length - 1][0], "bridge");
  assert.equal(calls[calls.length - 1][5], "/near/b");
  // The words follow the language, in place.
  DotBridgeI18n.setLang("en");
  assert.deepEqual(rows("bridge-workdir-found"), [["/near/b", "Found next to another group's working folder",
                                                   "Use this", false]]);
  assert.equal(byId("bridge-workdir-found-label").textContent, "Found on this device:");
  DotBridgeI18n.setLang("ja");
  assert.deepEqual(rows("bridge-workdir-found")[0].slice(1, 3),
                   ["ほかのグループの作業フォルダーの隣で見つかりました", "これを使う"]);
});
"""

# The preview (mock.js): a repository "with a clone" lists two folders, in each language.
SHEET_PREVIEW = SHEET_HEAD + r"""
run(async () => {
  const out = {};
  for (const lang of ["zh", "en", "ja"]) {
    const page = openPage("drawer.html", {search: "?preview=1&lang=" + lang + "&open=add-group", hash: ""});
    await page.ready;
    // The last one: one of the two folders chosen as the clone folder, so it is not listed.
    for (const [link, clone] of [["demo/clone-notes", ""], ["demo/plain-notes", ""],
                                 ["demo/clone-notes", "D:\\Projects\\clone-notes"]]) {
      byId("add-group-link").value = link;
      byId("add-group-clone").value = clone;
      page.fire(byId("add-group-check-btn"), "click");
      await page.settle();
      out[lang + " " + link + (clone ? " cloned there" : "")] = [byId("add-group-workdir").value,
        byId("add-group-workdir-found-label").textContent].concat(rows("add-group-workdir-found"));
    }
    await page.settle();
  }
  console.log(JSON.stringify(out));
});
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class SheetTests(unittest.TestCase):
    """The add group sheet: the folders found are listed under the working folder field, never filled in."""

    def node(self, script):
        web = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"
        result = subprocess.run(["node", "-e", script], cwd=web, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""

    def test_the_field_stays_empty_and_use_this_only_fills_it(self):
        self.node(SHEET_BACKEND)

    def test_the_preview_lists_them_in_each_language(self):
        out = json.loads(self.node(SHEET_PREVIEW))
        words = {"zh": ("在本机找到：", "在默认工作文件夹里找到", "Claude Code 打开过这个文件夹", "用这个"),
                 "en": ("Found on this device:", "Found in the default working folder",
                        "Claude Code has opened this folder", "Use this"),
                 "ja": ("この端末で見つかったフォルダー：", "デフォルト作業フォルダーで見つかりました",
                        "Claude Code で開いたことのあるフォルダーです", "これを使う")}
        for lang, (label, default, claude, use) in words.items():
            with self.subTest(lang=lang):
                self.assertEqual(out[lang + " demo/clone-notes"],
                                 ["", label, ["D:\\Projects\\clone-notes", default, use, False],
                                  ["E:\\Work\\clone-notes", claude, use, False]])
                self.assertEqual(out[lang + " demo/plain-notes"], ["", label])
                self.assertEqual(out[lang + " demo/clone-notes cloned there"],
                                 ["", label, ["E:\\Work\\clone-notes", claude, use, False]])


if __name__ == "__main__":
    unittest.main()
