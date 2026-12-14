"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const tick = () => new Promise(resolve => setImmediate(resolve));

function page(search, protocol = "file:", hash = "", hostname = "") {
  const elements = new Map();
  const events = {};
  function element() {
    const attrs = {};
    const children = [];
    return {
      children, style: {}, dataset: {}, value: "", textContent: "",
      get firstChild() { return children[0]; },
      appendChild(child) { children.push(child); },
      removeChild(child) { children.splice(children.indexOf(child), 1); },
      setAttribute(key, val) { attrs[key] = val; },
      removeAttribute(key) { delete attrs[key]; },
      getAttribute(key) { return attrs[key]; },
      classList: {add() {}, remove() {}, toggle() {}, contains() { return false; }},
      addEventListener(name, fn) { this["on" + name] = fn; },
      focus() {}
    };
  }
  function get(id) {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  }
  const window = { location: {protocol, search, hash, hostname}, addEventListener(name, fn) { events[name] = fn; } };
  const document = {readyState: "complete", createElement: element, getElementById: get, documentElement: element(),
    addEventListener() {}, body: element()};
  const timers = new Set();
  const context = vm.createContext({window, document, URL, URLSearchParams, TextEncoder,
    clearTimeout(fn) { timers.delete(fn); }, setTimeout(fn) { timers.add(fn); return fn; },
    setInterval() {}, clearInterval() {}});
  const run = file => vm.runInContext(fs.readFileSync("swall/web/v2/" + file + ".js", "utf8"), context);
  run("mock");
  return {get, window, api: window.DotBridgeData, events, run, timers};
}

async function checkApiForm(query) {
  const {api, get, run} = page(query + "logged-in&step=ai");
  const protocols = [
    ["api-openai", "https://api.openai.com/v1", "/chat/completions"],
    ["api-anthropic", "https://api.anthropic.com/v1", "/messages"],
    ["api-gemini", "https://generativelanguage.googleapis.com/v1beta", "/models/sample:generateContent"]
  ];
  const sample = "dummy-key";
  const custom = "https://gateway.invalid:8443/team/v1";
  for (const [id, , suffix] of protocols) {
    const saved = page(query + "logged-in&step=ai");
    assert.equal((await saved.api.apiSave(id, sample, "demo", custom)).ok, true);
    assert.equal((await saved.api.setSetupBackend(id, false)).ok, true);
    saved.run("setup");
    await tick();
    assert.equal(saved.get("ai-api-protocol").value, id);
    assert.equal(saved.get("ai-api-url-input").value, custom);
    assert.equal(saved.get("ai-api-key-input").value, "");
    for (const url of ["", "http://example.invalid", "https://name@example.invalid", custom + "?tag=1",
      custom + "#test", custom + "/../v2", custom + "/%2e%2e/", "https://example.invalid:0",
      "https://127.1", custom + suffix.toUpperCase() + "/"]) {
      assert.equal(api.apiBaseUrl(id, url), null, url);
      assert.equal((await api.apiTest(id, sample, "demo", url)).ok, false);
      assert.equal((await api.apiSave(id, sample, "demo", url)).ok, false);
    }
  }
  assert.equal(api.apiBaseUrl("api-gemini", custom + "/models"), null);
  run("setup");
  await tick();
  get("ai-mode-api-btn").onclick();
  const select = get("ai-api-protocol");
  const url = get("ai-api-url-input");
  const key = get("ai-api-key-input");
  const model = get("ai-api-model-input");
  const dialog = get("setup-dialog-backdrop");
  assert.equal(select.value, "api-openai");
  assert.deepEqual(select.children.map(p => p.value), protocols.map(([id]) => id));
  const calls = [];
  for (const method of ["apiTest", "apiSave"]) {
    const original = api[method];
    api[method] = (...args) => { calls.push([method, ...args]); return original(...args); };
  }
  for (const [id, official] of protocols) {
    if (select.value !== id) {
      key.value = sample;
      select.value = id;
      select.onchange({target:select});
      assert.equal(key.value, "");
    }
    assert.equal(url.value, official);
    assert(!url.readOnly);
    key.value = sample;
    url.value = custom;
    url.oninput();
    assert.equal(key.value, "");
    for (const [address, name] of [["", "demo"], [custom, ""], [custom, sample], [custom + "/" + sample, "demo"]]) {
      url.value = address;
      url.oninput();
      key.value = sample;
      model.value = name;
      model.oninput();
      get("ai-api-save-btn").onclick();
      assert.notEqual(dialog.getAttribute("aria-hidden"), "false");
    }
    url.value = custom;
    url.oninput();
    model.value = "demo";
    model.oninput();
    get("ai-api-test-btn").onclick();
    assert.notEqual(dialog.getAttribute("aria-hidden"), "false");
    for (const [button, method] of [["test", "apiTest"], ["save", "apiSave"]]) {
      key.value = sample;
      get("ai-api-" + button + "-btn").onclick();
      assert.equal(calls.length, 0);
      assert.equal(dialog.getAttribute("aria-hidden"), "false");
      const body = get("setup-dialog-body");
      assert.equal(body.firstChild.textContent, "gateway.invalid:8443");
      assert(body.children[1].textContent.includes(custom));
      assert(body.children[1].textContent.includes("demo"));
      assert(!JSON.stringify(body).includes(sample));
      url.value = "https://changed.invalid";
      get("setup-dialog-confirm").onclick();
      assert.deepEqual(calls.pop(), [method, id, sample, "demo", custom]);
      await tick();
    }
    assert.equal(key.value, "");
    const config = await api.apiProviders();
    assert(!JSON.stringify(config).includes(sample));
    assert.equal(config.providers.find(p => p.id === id).base_url, custom);
    assert.equal((await api.apiTest(id, null, "demo", custom + "/")).ok, true);
    assert.equal((await api.apiTest(id, null, "demo", custom + "/other")).ok, false);
    calls.length = 0;
    key.value = sample;
    get("ai-api-reset").onclick();
    assert.equal(url.value, official);
    assert.equal(key.value, "");
    get("ai-api-test-btn").onclick();
    assert.notEqual(dialog.getAttribute("aria-hidden"), "false");
  }
}

(async function () {
  for (const args of [[""], ["?preview=1","https:", "", "example.org"], ["?preview=1","file:","#setup-window"],
    ["?preview=1","file:","#drawer"], ["?preview=1","file:","#chat-window"]]) {
    const {api, window, events} = page(...args);
    assert.equal(api.isPreview(), false);
    let ready = false;
    api.onReady(() => { ready = true; });
    events.pywebviewready();
    await tick();
    assert.equal(ready, false);
    window.pywebview = {api: {client_handshake: () => ({ok:true})}};
    events.pywebviewready();
    await tick();
    assert.equal(ready, true);
    assert.equal((await api.setupFinish()).ok, false);
  }
  assert.equal(page("?preview=1","http:", "", "localhost").api.isPreview(), true);
  const html = fs.readFileSync("swall/web/v2/setup.html", "utf8");
  assert.match(html, /<select\b[^>]*id="ai-api-protocol"/);
  assert(!html.includes('id="ai-api-provider-tabs"'));
  for (const field of ["url", "key", "model"]) {
    assert.equal(html.split('id="ai-api-' + field + '-input"').length, 2);
  }
  for (const lang of ["en","ja","zh"]) {
    const query = "?preview=1&lang=" + lang + "&state=";
    const pending = page(query + "logged-in&step=finish");
    pending.run("setup");
    await tick();
    assert.equal(pending.get("finish-btn").disabled, true);
    assert.equal((await pending.api.setupFinish()).ok, false);
    const skip = page(query + "skip&step=finish");
    skip.run("setup");
    await tick();
    assert.equal(skip.get("finish-btn").disabled, false);
    assert.equal((await skip.api.setupFinish()).ok, true);
    const letters = (await skip.api.chat("moonfen/field-notes")).messages;
    assert(letters.some(m => m.analysis_notice && !m.risk_level && m.handoff_ready));
    const review = await page(query + "first-review").api.chat("moonfen/field-notes");
    assert(review.warnings.some(w => w.baseline_notice && w.review_url.endsWith("/tree/" + w.sha + "/.bridge")));
    for (const state of ["missing-git","old-gh","offline","plaintext"]) {
      const blocked = page(query + state + "&step=github");
      blocked.run("setup");
      await tick();
      assert.equal(blocked.get("gh-login-btn").disabled, true, state);
      assert.equal((await blocked.api.setupGhLogin(true)).ok, false);
      if (state === "plaintext") assert.match(blocked.get("gh-plaintext-callout").firstChild.textContent, /--user mistfin/);
    }
    const login = page(query + "logged-out&step=github");
    login.run("setup");
    await tick();
    const button = login.get("gh-login-btn");
    const prompt = button.textContent;
    let attempts = 0;
    login.api.setupGhLogin = async () => ({ok:true, job:++attempts, phase:"starting"});
    login.api.setupGhPoll = async () => ({ok:true, phase:"device", code:"ABCD-1234", url:"https://github.com/login/device"});
    button.onclick();
    login.get("setup-dialog-confirm").onclick();
    await tick();
    for (const poll of [...login.timers]) poll();
    await tick();
    assert.equal(login.get("gh-device-code").textContent, "ABCD-1234");
    assert.equal(button.disabled, true);
    login.api.setupGhPoll = async () => ({ok:false, done:true, phase:"failed", error:"timeout"});
    for (const poll of [...login.timers]) poll();
    await tick();
    assert.equal(login.get("gh-device-code").textContent, "");
    assert.equal(login.get("gh-device-url").textContent, "");
    assert.equal(login.get("gh-login-error").textContent, "timeout");
    assert.equal(button.disabled, false);
    assert.notEqual(button.textContent, prompt);
    button.onclick();
    login.get("setup-dialog-confirm").onclick();
    await tick();
    assert.equal(attempts, 2);
    assert.equal(login.get("gh-login-error").textContent, "");
    const deps = page(query + "missing-npm&step=ai");
    deps.run("setup");
    await tick();
    deps.get("ai-cli-list").children[1].children[1].firstChild.onclick();
    assert.equal(deps.get("setup-dialog-confirm").disabled, true);
    assert.match(deps.get("setup-dialog-body").firstChild.textContent, /npm/);
    assert.match(deps.get("setup-dialog-body").children[1].textContent, /developers.openai.com/);
    await checkApiForm(query);
    const {api, get, run} = page(query + "active-api&step=ai");
    assert.equal((await api.apiDelete("api-openai")).ok, false);
    run("setup");
    await tick();
    assert.equal(get("ai-api-protocol").value, "api-openai");
    assert.equal(get("ai-api-url-input").value, "https://custom.invalid/v1");
    const ro = await api.addGroupCheck("github.com/example/readonly");
    assert.equal(ro.branch, "develop");
    const joined = await api.addGroup(ro.key, null, true, ro.branch, ro.status);
    assert.equal(joined.can_request, true);
    const request = await api.writeRequest(ro.key, null, false);
    assert(request.preview.login && request.preview.body.includes(ro.key));
    assert.equal((await api.writeRequest("example/error", request.preview, true)).sent, false);
    assert.equal((await api.addGroupCheck("example/readonly-nobridge")).can_create, false);
    assert.equal((await api.setSetupBackend("agy", false)).ok, false);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
