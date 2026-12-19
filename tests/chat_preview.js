// Exercise the actual translated page and its local preview fixtures.
const assert = require("node:assert/strict");
const path = require("node:path");
const {openPage} = require("./fake_dom.js");

async function test(lang) {
  const page = openPage(path.join(__dirname, "../swall/web/v2/chat.html"),
    {hash: "", search: "?preview=1&lang=" + lang});
  await page.ready;
  const get = page.byId, api = window.DotBridgeData;
  const dialog = get("chat-find"), query = get("find-query"), results = get("find-results");
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; page.fire(dialog, "close"); };
  function key(key, options = {}) {
    page.fire(document, "keydown", {key, ctrlKey: true, target: query, ...options});
  }
  async function input(text) {
    query.value = text;
    page.fire(dialog, "input");
    page.runTimers();
    await page.settle();
  }
  key("f", {isComposing: true});
  assert.ok(!dialog.open);
  key("f");
  assert.ok(dialog.open);
  assert.equal(get("find-heading").textContent, DotBridgeI18n.T("chat.ux_body"));
  get("find-sender").value = "reedfox";
  get("find-from").value = "2032-04-11";
  get("find-until").value = "2032-04-10";
  await input("照片");
  assert.equal(get("find-status").textContent, DotBridgeI18n.T("chat.ux_range"));
  get("find-until").value = "2032-04-11";
  await input("照片");
  assert.equal(results.children.length, 1);
  assert.match(results.textContent, /reedfox/);
  key("f");
  await input("木桥");
  assert.equal(results.children.length, 0);
  get("find-all").checked = true;
  await input("木桥");
  assert.equal(results.children.length, 1);
  key("Enter", {ctrlKey: false});
  await page.settle();
  assert.equal((await api.chat()).group, "moonfen/trail-map");
  assert.ok(get("chat-feed").querySelector(".is-focused"));
  key("k");
  await page.settle();
  await input("FIELD-NOTES");
  assert.equal(results.children.length, 1);
  results.firstChild.click();
  await page.settle();
  assert.equal((await api.chat()).group, "moonfen/field-notes");
  const previews = [];
  api.composePreview = async (...args) => { previews.push(args); return {ok: true, text: args[4], warnings: []}; };
  api.composeSend = () => assert.fail("shortcut sent a message");
  get("composer-input").value = "fixture";
  key("Enter", {repeat: true});
  key("Enter", {isComposing: true});
  assert.equal(previews.length, 0);
  key("Enter");
  await page.settle();
  assert.equal(previews.length, 1);
  assert.equal(previews[0][2], "闲聊");
  assert.equal(previews[0][5], false);
  assert.ok(!get("send-confirm").classList.contains("is-hidden-el"));
  key("Enter");
  assert.equal(previews.length, 1);
}

(async () => {
  for (const lang of ["zh", "en", "ja"]) await test(lang);
  console.log("Chat preview passed (zh, en, ja)");
})().catch(error => { console.error(error); process.exitCode = 1; });
