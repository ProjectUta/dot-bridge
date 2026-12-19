const assert = require("node:assert/strict");
const path = require("node:path");
const {openPage, run} = require("./fake_dom.js");

run(async () => {
  for (const lang of ["zh", "en", "ja"]) {
    const page = openPage(path.join(__dirname, "../swall/web/v2/chat.html"),
      {hash: "", search: "?preview=1&devices=active&device=desk&lang=" + lang});
    await page.ready;
    const get = page.byId;
    const draft = {done: [], unfinished: [], next: [], notes: []};
    const preview = (mode) => window.DotBridgeData.deviceCardPreview("desk", draft, "/demo/garden", mode, "Fern/garden");
    assert.equal((await preview()).code, "needs_choice");
    for (const mode of ["new", "shared", "existing"]) {
      const plan = await preview(mode);
      assert.equal(plan.ok, true);
      assert.equal(plan.steps.at(-1), DotBridgeI18n.T("transfer.send_card"));
      assert.ok(plan.steps[2].includes(mode === "new" ? plan.repo : plan.branch));
    }
    assert.equal(document.querySelectorAll(".device-sidebar-row").length, 2);
    assert.ok(document.querySelectorAll(".device-file-bubble").length >= 10);
    page.fire(get("device-sidebar-add-btn"), "click");
    assert.equal(document.querySelectorAll(".device-steps-list li").length, 4);
    page.fire(document, "keydown", {key: "Escape"});
    page.fire(get("device-project-btn"), "click");
    assert.equal(get("device-project-btn").getAttribute("aria-expanded"), "true");
    page.fire(document, "keydown", {key: "Escape"});
    page.fire(document.querySelector(".device-sidebar-row.is-local"), "click");
    await page.settle();
    assert.equal(get("chat-title").textContent, DotBridgeI18n.T("devices.local_memo_label"));
  }
  console.log("Device preview passed (zh, en, ja)");
});
