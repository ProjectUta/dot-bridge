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
    const classes = new Set();
    return {
      children, style: {setProperty(key, value) { this[key] = value; }}, dataset: {}, value: "", textContent: "",
      get firstChild() { return children[0]; },
      appendChild(child) { children.push(child); },
      removeChild(child) { children.splice(children.indexOf(child), 1); },
      setAttribute(key, val) { attrs[key] = val; },
      removeAttribute(key) { delete attrs[key]; },
      getAttribute(key) { return attrs[key]; },
      // Tracks only what scripts add or toggle; classes written into className or the HTML are not seen.
      classList: {
        add(...names) { names.forEach(name => classes.add(name)); },
        remove(...names) { names.forEach(name => classes.delete(name)); },
        toggle(name, force) {
          const on = force === undefined ? !classes.has(name) : Boolean(force);
          if (on) classes.add(name); else classes.delete(name);
          return on;
        },
        contains(name) { return classes.has(name); }
      },
      addEventListener(name, fn, options) {
        this["on" + name] = fn;
        this["capture" + name] = options === true || Boolean(options && options.capture);
      },
      scrollIntoView(options) { this.scrolledIntoView = options || true; },
      focus() {}
    };
  }
  function get(id) {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  }
  let closed = 0;   // how often the page asked its window itself to close
  const window = { location: {protocol, search, hash, hostname}, addEventListener(name, fn) { events[name] = fn; },
                   close() { closed += 1; } };
  const document = {readyState: "complete", createElement: element, getElementById: get, documentElement: element(),
    addEventListener() {}, body: element()};
  const timers = new Set();
  const context = vm.createContext({window, document, URL, URLSearchParams, TextEncoder,
    clearTimeout(fn) { timers.delete(fn); }, setTimeout(fn) { timers.add(fn); return fn; },
    setInterval() {}, clearInterval() {}});
  const run = file => vm.runInContext(fs.readFileSync("swall/web/v2/" + file + ".js", "utf8"), context);
  // As setup.html does: the language core and its catalogs before mock.js.
  const html = fs.readFileSync("swall/web/v2/setup.html", "utf8");
  for (const [, src] of html.matchAll(/<script src="(i18n[^"]*)\.js" defer>/g)) run(src);
  run("mock");
  run("workdir_field");   // as setup.html, before setup.js
  return {get, window, api: window.DotBridgeData, events, run, timers, closed: () => closed};
}

async function checkApiForm(query) {
  const {api, get, run} = page(query + "logged-in&step=ai");
  const protocols = [
    ["openai", "https://api.openai.com/v1", "/chat/completions"],
    ["anthropic", "https://api.anthropic.com/v1", "/messages"],
    ["gemini", "https://generativelanguage.googleapis.com/v1beta", "/models/sample:generateContent"]
  ];
  const draft = (id, url) => ({provider:id, format:id, base_url:url, model:"demo", models:["demo"]});
  const sample = "dummy-key";
  const custom = "https://gateway.invalid:8443/team/v1";
  for (const [id, , suffix] of protocols) {
    const saved = page(query + "logged-in&step=ai");
    const savedEntry = await saved.api.apiSave({...draft(id, custom), models:["demo", "spare"]}, sample);
    assert.equal(savedEntry.ok, true);
    assert.equal((await saved.api.setSetupBackend(savedEntry.id, false)).ok, true);
    saved.run("setup");
    await tick();
    assert.equal(saved.get("ai-api-protocol").value, savedEntry.id);
    assert.equal(saved.get("ai-api-url-input").value, custom);
    assert.equal(saved.get("ai-api-key-input").value, "");
    const modelField = saved.get("ai-api-model-input");
    modelField.value = "new-model";
    modelField.oninput();
    saved.get("ai-api-save-btn").onclick();
    saved.get("setup-dialog-confirm").onclick();
    await tick();
    const rows = (await saved.api.apiList()).api;
    assert.equal(rows.length, 1);
    assert.equal(rows[0].id, savedEntry.id);
    assert.deepEqual([...rows[0].models], ["demo", "spare", "new-model"]);
    assert.equal(rows[0].model, "new-model");
    for (const url of ["", "http://example.invalid", "https://name@example.invalid", custom + "?tag=1",
      custom + "#test", custom + "/../v2", custom + "/%2e%2e/", "https://example.invalid:0",
      "https://127.1", custom + suffix.toUpperCase() + "/"]) {
      assert.equal(api.apiBaseUrl(id, url), null, url);
      assert.equal((await api.apiTest(draft(id, url), sample)).ok, false);
      assert.equal((await api.apiSave(draft(id, url), sample)).ok, false);
    }
  }
  assert.equal(api.apiBaseUrl("gemini", custom + "/models"), null);
  run("setup");
  await tick();
  get("ai-mode-api-btn").onclick();
  const select = get("ai-api-protocol");
  const url = get("ai-api-url-input");
  const key = get("ai-api-key-input");
  const model = get("ai-api-model-input");
  const dialog = get("setup-dialog-backdrop");
  assert.equal(select.value, "openai");
  assert.deepEqual(select.children.map(p => p.value), [...(await api.apiList()).catalog].map(p => p.id));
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
      await tick();   // a key is saved after whatever is being saved already
      const [name, entry, sentKey] = calls.pop();
      assert.equal(name, method);
      assert.equal(sentKey, sample);
      assert.deepEqual(JSON.parse(JSON.stringify(entry)), {...draft(id, custom), label:entry.label});
    }
    assert.equal(key.value, "");
    const config = await api.apiList();
    assert(!JSON.stringify(config).includes(sample));
    const entry = config.api.find(p => p.id === select.value);
    assert.equal(entry.provider, id);
    assert.equal(entry.base_url, custom);
    assert.equal((await api.apiTest({...entry, base_url:custom + "/"}, null)).ok, true);
    assert.equal((await api.apiTest({...entry, base_url:custom + "/other"}, null)).ok, false);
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
    // Footer: Back from step 2, Later on every step (the frameless wizard window has no title bar of its own),
    // Next until the last step, Finish only there. Ready tools and a signed-in account keep their buttons hidden,
    // labelled and disabled, so they never show up as blank blocks that still act. Minimize and close at the top
    // right are there on every step too, labelled in the page's language; close says Setup can go on later.
    const windowLabels = {
      zh: ["最小化安装引导", "关闭安装引导，稍后再继续"],
      en: ["Minimize Setup", "Close Setup and continue later"],
      ja: ["セットアップを最小化", "セットアップを閉じて後で続ける"]
    }[lang];
    for (const [index, step] of ["prefs", "tools", "github", "ai", "finish"].entries()) {
      const wizard = page(query + "logged-in&step=" + step);
      wizard.run("setup");
      await tick();
      const hidden = id => wizard.get(id).classList.contains("is-hidden-el");
      assert.deepEqual([hidden("back-btn"), hidden("later-btn"), hidden("next-btn"), hidden("finish-btn")],
        [index === 0, false, index === 4, index !== 4], step);
      assert.ok(wizard.get("later-btn").textContent && !wizard.get("later-btn").disabled, step);
      const controls = ["setup-minimize-btn", "setup-close-btn"].map(id => wizard.get(id));
      assert.deepEqual(controls.map(btn => [btn.getAttribute("aria-label"), btn.title, btn.disabled === true]),
        windowLabels.map(label => [label, label, false]), step);
      assert.ok(controls.every(btn => !btn.classList.contains("is-hidden-el")), step);
      if (step === "tools") {
        assert.equal(wizard.get("tools-cards-root").children.length, 2);
        for (const card of wizard.get("tools-cards-root").children) {
          const row = card.children[card.children.length - 1];
          assert.ok(row.classList.contains("is-hidden-el") && row.children[0].textContent && row.children[0].disabled);
        }
      }
      if (step === "github") {
        const login = wizard.get("gh-login-btn");
        assert.ok(login.classList.contains("is-hidden-el") && login.textContent && login.disabled);
      }
    }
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
    // While the sign-in waits for somebody at the browser, every way out stays open, and it can be cancelled.
    const exits = () => ["later-btn", "setup-close-btn", "setup-minimize-btn"].map(id => login.get(id).disabled === true);
    const cancel = login.get("gh-cancel-btn");
    const cancelShown = () => !cancel.classList.contains("is-hidden-el");
    assert.deepEqual(exits(), [false, false, false]);
    assert.ok(cancelShown() && cancel.textContent && !cancel.disabled);
    login.api.setupGhPoll = async () => ({ok:false, done:true, phase:"failed", error:"timeout"});
    for (const poll of [...login.timers]) poll();
    await tick();
    assert.equal(login.get("gh-device-code").textContent, "");
    assert.equal(login.get("gh-device-url").textContent, "");
    assert.equal(login.get("gh-login-error").textContent, "timeout");
    assert.equal(button.disabled, false);
    assert.notEqual(button.textContent, prompt);
    // A sign-in that timed out is over: there is nothing to cancel.
    assert.deepEqual([...exits(), cancelShown()], [false, false, false, false]);
    button.onclick();
    login.get("setup-dialog-confirm").onclick();
    await tick();
    assert.equal(attempts, 2);
    assert.equal(login.get("gh-login-error").textContent, "");
    // Cancelling hides the code at once, also from an answer still on its way, and asks the backend once.
    const polled = async answer => {
      login.api.setupGhPoll = async () => answer;
      for (const poll of [...login.timers]) poll();
      await tick();
    };
    const device = {ok:true, phase:"device", code:"ABCD-1234", url:"https://github.com/login/device"};
    const idle = cancel.textContent;
    const requests = [];
    login.api.setupGhCancel = () => new Promise(resolve => requests.push(resolve));
    await polled(device);
    assert.equal(login.get("gh-device-code").textContent, "ABCD-1234");
    cancel.onclick();
    cancel.onclick();
    assert.equal(requests.length, 1);
    assert.deepEqual([cancel.disabled, button.disabled, login.get("gh-device-code").textContent], [true, true, ""]);
    assert.notEqual(cancel.textContent, idle);
    assert.equal(button.textContent, prompt);   // not "signing in" beside "cancelling"
    assert.deepEqual(exits(), [false, false, false]);
    await polled(device);
    assert.deepEqual([login.get("gh-device-code").textContent, login.get("gh-device-url").textContent], ["", ""]);
    requests[0]({ok:true, running:true});
    await tick();
    await polled({ok:false, done:true, phase:"cancelled", code:null, url:null});
    assert.deepEqual([button.disabled, button.textContent, login.get("gh-login-error").textContent, cancelShown()],
      [false, prompt, "", false]);
    assert.equal(login.get("toast").textContent, "");   // the button to sign in is back: that says it
    // Signing in again works at once. A request that fails can be made again, and an account that was authorized
    // in the browser a moment before the request is signed in.
    button.onclick();
    login.get("setup-dialog-confirm").onclick();
    await tick();
    assert.deepEqual([attempts, cancelShown(), cancel.disabled, cancel.textContent], [3, true, false, idle]);
    cancel.onclick();
    requests[1]({ok:false, error:"no answer"});
    await tick();
    assert.deepEqual([login.get("toast").textContent, cancel.disabled], ["no answer", false]);
    cancel.onclick();
    requests[2]({ok:true, running:true});
    await tick();
    const account = {logged_in:true, login:"mistfin", plaintext:false};
    const checked = login.api.setupStatus.bind(login.api);
    login.api.setupStatus = async () => Object.assign(await checked(), {github:account});
    await polled({ok:true, done:true, phase:"done", github:account,
      identity:{name:"mistfin", email:"42+mistfin@example.invalid", source:"github"}});
    assert.deepEqual([button.classList.contains("is-hidden-el"), cancelShown()], [true, false]);
    assert.equal(login.get("gh-auth-pill").textContent, {zh: "已登录", en: "Signed in", ja: "ログイン済み"}[lang]);
    // The preview itself: cancelling leaves it signed out, and cancelling again is not an error.
    const demo = page(query + "logged-out&step=github").api;
    const started = await demo.setupGhLogin(true);
    assert.equal((await demo.setupGhPoll(started.job)).phase, "device");
    assert.equal((await demo.setupGhCancel()).running, true);
    assert.equal((await demo.setupGhPoll(started.job)).phase, "cancelled");
    assert.deepEqual(JSON.parse(JSON.stringify(await demo.setupGhCancel())), {ok:true, running:false});
    assert.equal((await demo.setupStatus()).github.logged_in, false);
    assert.equal((await demo.setupGhLogin(true)).ok, true);
    // AI step: only command-line tools found on this computer get a row (no "not installed" label, no install
    // button); with none found the CLI choice is gone and a neutral note says so. Outside the model API form
    // (which names protocols, with their default address and model) and the default card (which lists available
    // backends), the only product names on the step are those of the rows, each in its own row.
    const products = /Claude|Codex|Antigravity|Anthropic|OpenAI|Gemini|DeepSeek/;
    const textOf = el => [el.textContent, ...el.children.map(textOf)].join(" ");
    const stepIds = [...fs.readFileSync("swall/web/v2/setup.html", "utf8").matchAll(/id="(ai-[\w-]+)"/g)]
      .map(match => match[1]).filter(id => !/^ai-(api-|default-|cli-list$)/.test(id));
    assert.ok(stepIds.length > 12 && stepIds.includes("ai-skip-active-banner"));
    for (const [preset, names] of [["missing", []], ["skip", []], ["logged-out", ["Claude"]],
      ["logged-in", ["Claude", "Codex"]], ["missing-npm", ["Claude", "Antigravity"]],
      ["mixed", ["Claude", "Codex", "Antigravity"]]]) {
      const ai = page(query + preset + "&step=ai");
      ai.run("setup");
      await tick();
      const rows = ai.get("ai-cli-list").children;
      assert.deepEqual(rows.map(row => row.children[0].children[0].children[0].textContent), names, preset);
      assert.equal(ai.get("ai-mode-cli-btn").classList.contains("is-hidden-el"), !names.length, preset);
      // It stays when AI analysis is skipped. It suggests nothing, but on a computer with no AI tool at all it names
      // the supported ones as the backend does ("skip" has the Claude app).
      assert.equal(ai.get("ai-cli-none-note").classList.contains("is-hidden-el"), names.length > 0, preset);
      const {supported, none_detected} = await ai.api.setupStatus();
      assert.equal(none_detected, preset === "missing", preset);
      assert.equal(supported.every(name => ai.get("ai-cli-none-note").textContent.includes(name)), none_detected, preset);
      const neutral = id => !(none_detected && id === "ai-cli-none-note");
      if (!names.length) {
        ai.get("ai-mode-cli-btn").onclick();
        assert.equal(ai.get("ai-cli-panel").classList.contains("is-hidden-el"), true);
      }
      for (const id of ["step-subheading", "ai-mode-cli-desc", "ai-mode-api-desc", "ai-cli-recheck-hint",
        "ai-cli-none-note", "ai-skip-desc"].filter(neutral)) {
        assert.ok(ai.get(id).textContent && !products.test(ai.get(id).textContent), preset + " " + id);
      }
      for (const id of ["step-subheading", ...stepIds].filter(neutral)) {
        assert.ok(!products.test(textOf(ai.get(id))), preset + " " + id + ": " + textOf(ai.get(id)));
      }
      if (preset === "skip") assert.ok(textOf(ai.get("ai-skip-active-banner")).trim(), preset);
      for (const [index, row] of rows.entries()) {
        // name, version and sign-in state; the only action is to sign in (the default is chosen on its own card)
        assert.ok(row.children[0].children[0].children.length <= 3, preset);
        assert.ok(row.children[1].children.length <= 1, preset);
        assert.ok(!products.test(textOf(row).split(names[index]).join("")), preset + " " + textOf(row));
      }
    }
    // A CLI that is installed but signed out still offers its own sign-in command in a terminal.
    const signin = page(query + "logged-in&step=ai");
    signin.run("setup");
    await tick();
    const codex = signin.get("ai-cli-list").children[1];
    assert.equal(codex.children[1].children.length, 1);
    codex.children[1].children[0].onclick();
    // intro ending in a colon, the command, its copy button, then what to do once signed in
    const dialog = signin.get("setup-dialog-body").children;
    assert.equal(dialog.length, 4);
    assert.match(dialog[0].textContent, /[:：]$/);
    assert.equal(dialog[1].textContent, "/demo/bin/codex");
    assert.ok(dialog[3].textContent && !dialog[0].textContent.includes(dialog[3].textContent));
    assert.equal(signin.get("setup-dialog-confirm").disabled, false);
    signin.get("setup-dialog-confirm").onclick();
    await tick();
    assert.equal((await signin.api.setupStatus()).cli[1].logged_in, true);
    await checkApiForm(query);
    const {api, get, run} = page(query + "active-api&step=ai");
    const active = (await api.preferences()).backend;
    run("setup");
    await tick();
    assert.equal(get("ai-api-protocol").value, active);
    assert.equal(get("ai-api-url-input").value, "https://custom.invalid/v1");
    assert.equal((await api.apiDelete(active)).ok, true);
    assert.equal((await api.preferences()).choice_required, true);
    const ro = await api.addGroupCheck("github.com/example/readonly");
    assert.equal(ro.branch, "develop");
    const joined = await api.addGroup(ro.key, null, true, ro.branch, ro.status);
    assert.equal(joined.can_request, true);
    const request = await api.writeRequest(ro.key, null, false);
    assert(request.preview.login && request.preview.body.includes(ro.key));
    assert.equal((await api.writeRequest("example/error", request.preview, true)).sent, false);
    assert.equal((await api.addGroupCheck("example/readonly-nobridge")).can_create, false);
    // Sign-in status unknown (Antigravity) can be chosen, as in Dot Bridge (backends.cli_usable); signed out cannot.
    assert.equal((await api.setSetupBackend("agy", false)).ok, true);
    assert.equal((await page(query + "logged-in&step=ai").api.setSetupBackend("codex", false)).ok, false);
  }
  // Later in the native window: a handoff choice on step 1 is saved when it is made, and Later waits a moment for
  // that, then the backend closes the window. It does so whatever is running: the backend finishes a download with
  // the window hidden and cancels a GitHub sign-in, which can also be cancelled on its own.
  function nativeWizard(calls, overrides = {}) {
    const wizard = page("", "file:", "#setup-window");
    wizard.window.pywebview = {api: Object.assign({
      client_handshake: () => ({ok: true, language: "en"}),
      client_preferences: () => ({ok: true, language: "en", languages: [], default_workdir: null, backend: null,
        choice_required: true, handoff_targets: {options: [{id: "codex-cli", label: "Codex CLI", kind: "cli"},
          {id: "file", label: "Just open the handoff folder", kind: "file"}], default: null, default_missing: null,
          suggested: "codex-cli"}}),
      client_setup_status: () => ({ok: true, ready: false, git: {available: false, download: {version: "2.0"}},
        gh: {available: true}, github: {logged_in: false, plaintext: false}, identity: {source: "missing"},
        cli: [], api: [], options: []}),
      client_set_preferences: values => { calls.push(["save", values]); return {ok: true}; },
      set_handoff_default: id => { calls.push(["save", {handoff_target: id}]); return {ok: true}; },
      client_setup_install: (tool, confirmed) => { calls.push(["install", tool, confirmed]); return {ok: true, job: "j1", phase: "starting"}; },
      setup_later: () => { calls.push(["later"]); return {ok: true}; },
      setup_minimize: () => { calls.push(["minimize"]); return {ok: true, minimizing: true}; }
    }, overrides)};
    wizard.events.pywebviewready();
    return wizard;
  }
  const leaving = [];
  const first = nativeWizard(leaving);
  await tick();
  first.run("setup");
  await tick();
  assert.equal(first.get("later-btn").classList.contains("is-hidden-el"), false);
  first.get("pref-handoff-list").children[0].onclick();
  first.get("later-btn").onclick();
  await tick();
  assert.deepEqual(JSON.parse(JSON.stringify(leaving)),
    [["save", {handoff_target: "codex-cli"}], ["later"]]);
  assert.equal(first.get("toast").textContent, "");  // no toast on the way out: the window closes at once
  const installing = [];
  const busy = nativeWizard(installing, {
    client_setup_install_poll: (job, cancel) => { installing.push(["poll", job, cancel]); return {ok: true, done: false, phase: "download"}; }
  });
  await tick();
  busy.run("setup");
  await tick();
  busy.get("next-btn").onclick();
  busy.get("tools-cards-root").children[0].children[5].children[0].onclick();
  busy.get("setup-dialog-confirm").onclick();
  await tick();
  const usable = wizard => ["later-btn", "setup-close-btn", "setup-minimize-btn"].map(id => wizard.get(id).disabled !== true);
  assert.deepEqual(usable(busy), [true, true, true]);
  busy.get("setup-minimize-btn").onclick();
  busy.get("setup-close-btn").onclick();
  await tick();
  assert.deepEqual(installing, [["install", "git", true], ["minimize"], ["later"]]);
  // The window can come back before the download is done. Everything is as it was: the download can be cancelled,
  // and the window closed again.
  assert.deepEqual(usable(busy), [true, true, true]);
  busy.get("tools-cards-root").children[0].children[5].children[1].onclick();
  await tick();
  busy.get("later-btn").onclick();
  await tick();
  assert.deepEqual(installing.slice(3), [["poll", "j1", true], ["later"]]);
  const signing = [];
  const login = nativeWizard(signing, {
    client_setup_status: () => ({ok: true, ready: false, git: {available: true}, gh: {available: true},
      github: {logged_in: false, plaintext: false}, identity: {source: "missing"}, cli: [], api: [], options: []}),
    client_setup_gh_login: confirmed => { signing.push(["login", confirmed]); return {ok: true, job: "g1", phase: "starting"}; },
    client_setup_gh_poll: () => ({ok: true, done: false, phase: "device", code: "ABCD-1234", url: "https://github.com/login/device"}),
    client_setup_gh_cancel: (...given) => { signing.push(["cancel", ...given]); return {ok: true, running: true}; }
  });
  await tick();
  login.run("setup");
  await tick();
  login.get("next-btn").onclick();
  login.get("next-btn").onclick();
  assert.equal(login.get("gh-login-btn").disabled, false);
  assert.equal(login.get("later-btn").disabled, false);
  assert.equal(login.get("setup-close-btn").disabled, false);
  login.get("gh-login-btn").onclick();
  login.get("setup-dialog-confirm").onclick();
  await tick();
  assert.deepEqual(["later-btn", "setup-close-btn", "setup-minimize-btn"].map(id => login.get(id).disabled === true),
    [false, false, false]);
  login.get("setup-minimize-btn").onclick();
  await tick();
  assert.deepEqual(signing, [["login", true], ["minimize"]]);
  login.get("gh-cancel-btn").onclick();
  await tick();
  assert.deepEqual(signing, [["login", true], ["minimize"], ["cancel"]]);
  login.get("setup-close-btn").onclick();
  login.get("later-btn").onclick();   // one way out: the second press does nothing
  await tick();
  assert.deepEqual(signing, [["login", true], ["minimize"], ["cancel"], ["later"]]);
  const inflight = [];
  const saving = nativeWizard(inflight, {
    client_set_preferences: values => { inflight.push(["save", values]); return new Promise(() => {}); },
    set_handoff_default: id => { inflight.push(["save", {handoff_target: id}]); return new Promise(() => {}); }
  });
  await tick();
  saving.run("setup");
  await tick();
  saving.get("pref-handoff-list").children[0].onclick();
  await tick();
  assert.equal(saving.get("later-btn").disabled, false);   // the click that made the choice may go on to it
  saving.get("later-btn").onclick();
  assert.deepEqual([saving.get("later-btn").disabled, saving.get("setup-close-btn").disabled], [true, true]);
  saving.get("setup-close-btn").onclick();
  await tick();
  assert.deepEqual(inflight.map(call => call[0]), ["save"]);
  // A save that does not answer (a folder on a network drive) keeps the window open for a moment only.
  for (const expire of [...saving.timers]) expire();
  await tick();
  assert.deepEqual(inflight.map(call => call[0]), ["save", "later"]);
  assert.deepEqual(usable(saving), [true, true, true]);
  // Connecting this computer on the Remote Sessions card keeps none of the three waiting.
  const joining = page("?preview=1&lang=en&state=logged-in&step=github");
  joining.run("setup");
  await tick();
  const previews = [];
  joining.api.devicesStartPreview = () => new Promise((resolve, reject) => previews.push({resolve, reject}));
  joining.get("gh-devices-name-input").value = "Field laptop";
  joining.get("gh-devices-join-btn").onclick();
  assert.equal(previews.length, 1);
  assert.deepEqual(usable(joining), [true, true, true]);
  previews[0].resolve({ok: false, error: "Offline"});
  await tick();
  assert.equal(joining.get("gh-devices-error").textContent, "Offline");
  joining.get("gh-devices-join-btn").onclick();
  assert.deepEqual(usable(joining), [true, true, true]);
  previews[1].reject(new Error("no answer"));
  await tick();
  assert.equal(joining.get("gh-devices-error").textContent, "Operation failed. Re-check and try again.");
  // A dialog's backdrop covers the page, Later and the drag areas included, but not the two buttons at the top
  // right (setup.css). Closing the window answers no to a dialog that waits for an answer: it closes and its action
  // is not run. However the window was closed, the backend has the page do the same (dismiss). A confirmed
  // connection keeps its dialog open and busy until the backend is done, which can take a while.
  const dialogOpen = () => joining.get("setup-dialog-backdrop").getAttribute("aria-hidden") === "false";
  const confirms = [];
  joining.api.devicesStartConfirm = () => new Promise(resolve => confirms.push(resolve));
  const offer = {ok: true, preview_hash: "f".repeat(64), name: "Field laptop", devices: []};
  for (const [at, answer] of [() => joining.get("setup-dialog-cancel").onclick(),
                              () => joining.get("setup-close-btn").onclick(),
                              () => joining.window.DotBridgeV2.dismiss()].entries()) {
    joining.get("gh-devices-join-btn").onclick();
    previews[2 + at].resolve(offer);
    await tick();
    assert.deepEqual([dialogOpen(), ...usable(joining)], [true, true, true, true]);
    answer();
    assert.equal(dialogOpen(), false);
    joining.get("setup-dialog-confirm").onclick();   // nothing left to confirm
    await tick();
    assert.equal(confirms.length, 0);
  }
  joining.get("gh-devices-join-btn").onclick();
  previews[5].resolve(offer);
  await tick();
  joining.get("setup-dialog-confirm").onclick();
  assert.equal(confirms.length, 1);
  joining.get("setup-dialog-cancel").onclick();
  joining.get("setup-close-btn").onclick();
  joining.window.DotBridgeV2.dismiss();
  await tick();
  assert.deepEqual([dialogOpen(), ...usable(joining)], [true, true, true, true]);
  confirms[0]({ok: false, error: "Offline"});
  await tick();
  assert.deepEqual([dialogOpen(), ...usable(joining)], [false, true, true, true]);
  // Finish is one request, so that it is completed if the window is closed meanwhile. Refused, the steps are asked
  // for again and show why.
  const finishing = [];
  let done = {ok: false, error: "Not ready"};
  const ready = {ok: true, ready: true, python: {available: true}, git: {available: true}, gh: {available: true},
    github: {logged_in: true, login: "sample", plaintext: false}, identity: {source: "github"}, cli: [], api: [],
    options: [{id: "none", available: true}]};
  const last = nativeWizard(finishing, {
    client_preferences: () => ({ok: true, language: "en", languages: [], default_workdir: null, backend: "none",
      choice_required: false, handoff_targets: {options: [], default: null, default_missing: null, suggested: "file"}}),
    client_setup_status: () => { finishing.push(["status"]); return ready; },
    setup_finish: () => { finishing.push(["finish"]); return done; }
  });
  await tick();
  last.run("setup");
  await tick();
  for (let step = 0; step < 4; step += 1) last.get("next-btn").onclick();
  assert.equal(last.get("finish-btn").disabled, false);
  last.get("finish-btn").onclick();
  assert.deepEqual([last.get("finish-btn").disabled, last.get("recheck-btn").disabled, ...usable(last)],
    [true, true, true, true, true]);
  await tick();
  assert.deepEqual(finishing, [["status"], ["finish"], ["status"]]);
  assert.equal(last.get("toast").textContent, "Not ready");
  assert.deepEqual([last.get("finish-btn").disabled, last.get("recheck-btn").disabled], [false, false]);
  // Accepted, the backend closes the window: the page stands still until it is gone, and Finish stays off.
  done = {ok: true};
  last.get("toast").textContent = "";
  last.get("finish-btn").onclick();
  await tick();
  assert.deepEqual(finishing.slice(3), [["finish"]]);
  assert.deepEqual([last.get("toast").textContent, last.get("finish-btn").disabled, last.get("recheck-btn").disabled],
    ["", true, false]);
  // A page that has not connected to the backend, or never does: close and Later ask the window itself.
  const alone = page("", "file:", "#setup-window");
  alone.run("setup");
  await tick();
  assert.deepEqual(usable(alone), [true, true, true]);
  alone.get("setup-close-btn").onclick();
  await tick();
  alone.get("later-btn").onclick();
  await tick();
  assert.equal(alone.closed(), 2);
  // A failed save on step 1 stops the first click of Later: the reason is scrolled into view beside the folder,
  // with a line that Later now closes without saving; no toast, it would say the same again. The next click
  // closes and does not retry.
  const failing = [];
  const unsaved = nativeWizard(failing, {
    client_set_preferences: values => { failing.push(["save", values]); return {ok: false, error: "Folder not usable"}; }
  });
  await tick();
  unsaved.run("setup");
  await tick();
  unsaved.get("pref-workdir-input").value = "/demo/missing";
  unsaved.get("pref-workdir-input").oninput();
  unsaved.get("later-btn").onclick();
  await tick();
  assert.deepEqual(JSON.parse(JSON.stringify(failing)),
    [["save", {default_workdir: "/demo/missing"}]]);
  const box = unsaved.get("pref-workdir-error");
  assert.equal(box.textContent, "Folder not usable");
  assert.ok(!box.classList.contains("is-hidden-el") && box.scrolledIntoView);
  assert.deepEqual(box.children.map(line => line.textContent),
    ["Later or the close button at the top right closes Setup without saving these changes."]);
  assert.equal(unsaved.get("toast").textContent, "");
  assert.equal(unsaved.get("later-btn").disabled, false);
  unsaved.get("later-btn").onclick();
  await tick();
  assert.deepEqual(failing.map(call => call[0]), ["save", "later"]);
  // The close button at the top right takes the same way out: an unsaved choice on step 1 is saved first, then
  // the backend closes the window, with no toast; a failed save keeps the window open with the reason in view,
  // and the next click closes without trying again.
  const closing = [];
  const viaClose = nativeWizard(closing);
  await tick();
  viaClose.run("setup");
  await tick();
  viaClose.get("pref-handoff-list").children[0].onclick();
  viaClose.get("setup-close-btn").onclick();
  assert.deepEqual([viaClose.get("setup-close-btn").disabled, viaClose.get("later-btn").disabled], [true, true]);
  await tick();
  assert.deepEqual(JSON.parse(JSON.stringify(closing)),
    [["save", {handoff_target: "codex-cli"}], ["later"]]);
  assert.equal(viaClose.get("toast").textContent, "");
  const refused = [];
  const closeUnsaved = nativeWizard(refused, {
    client_set_preferences: values => {
      refused.push(["save", values]);
      return {ok: false, error: "Folder not usable"};
    }
  });
  await tick();
  closeUnsaved.run("setup");
  await tick();
  closeUnsaved.get("pref-workdir-input").value = "/demo/missing";
  closeUnsaved.get("pref-workdir-input").oninput();
  closeUnsaved.get("setup-close-btn").onclick();
  await tick();
  assert.deepEqual(refused.map(call => call[0]), ["save"]);
  const reason = closeUnsaved.get("pref-workdir-error");
  assert.ok(!reason.classList.contains("is-hidden-el") && reason.scrolledIntoView);
  assert.equal(reason.children.length, 1);
  assert.deepEqual([closeUnsaved.get("setup-close-btn").disabled, closeUnsaved.get("toast").textContent], [false, ""]);
  closeUnsaved.get("setup-close-btn").onclick();
  await tick();
  assert.deepEqual(refused.map(call => call[0]), ["save", "later"]);
  // Minimize asks the backend to hide the window and changes nothing on the page; when it cannot, a toast says so.
  const hiding = [];
  const small = nativeWizard(hiding);
  await tick();
  small.run("setup");
  await tick();
  small.get("setup-minimize-btn").onclick();
  await tick();
  assert.deepEqual(hiding, [["minimize"]]);
  assert.equal(small.get("toast").textContent, "");
  assert.deepEqual([small.get("later-btn").disabled, small.get("setup-close-btn").disabled], [false, false]);
  for (const [answer, shown] of [[{ok: false, error: "Busy"}, "Busy"], [{ok: false}, "Could not minimize Setup"]]) {
    const stuck = nativeWizard([], {setup_minimize: () => answer});
    await tick();
    stuck.run("setup");
    await tick();
    stuck.get("setup-minimize-btn").onclick();
    await tick();
    assert.equal(stuck.get("toast").textContent, shown);
  }
  // A preview page is not a window: minimize leaves it as it is, without an error. Switching the language relabels
  // both buttons at once.
  const preview = page("?preview=1&lang=en&state=logged-in&step=prefs");
  preview.run("setup");
  await tick();
  preview.get("setup-minimize-btn").onclick();
  await tick();
  assert.equal(preview.get("toast").textContent, "");
  preview.get("pref-lang-grid").children.find(btn => btn.children[1].textContent === "ja").onclick();
  assert.deepEqual(["setup-minimize-btn", "setup-close-btn"].map(id => [preview.get(id).getAttribute("aria-label"),
    preview.get(id).title]), [["セットアップを最小化", "セットアップを最小化"],
    ["セットアップを閉じて後で続ける", "セットアップを閉じて後で続ける"]]);
  // Dragging: the title area and the brand at the top of the rail are pywebview's drag region, which looks for its
  // class on each press. Listening first (capture), a left press on blank space keeps the class; a press on a
  // control in the region, or with another button, takes it away for that press.
  for (const id of ["setup-head", "setup-brand"]) {
    const region = preview.get(id);
    const control = {name: "a button in the region"};
    let asked = "";
    region.contains = node => node === control;
    const press = (button, hit) => region.onmousedown({button, target: {
      closest(selector) { asked = selector; return hit; }
    }});
    const dragging = () => region.classList.contains("pywebview-drag-region");
    assert.equal(region.capturemousedown, true, id);
    press(0, null);
    assert.equal(dragging(), true, id);
    assert.deepEqual(asked.split(/,\s*/), ["button", "a", "input", "select", "textarea", "label", "[role='button']",
      "[role='switch']", "[contenteditable='true']", "[role='dialog']", "[role='listbox']", "[role='menu']"]);
    press(0, control);
    assert.equal(dragging(), false, id);
    press(0, null);
    assert.equal(dragging(), true, id);
    press(2, null);
    assert.equal(dragging(), false, id);
    press(0, {name: "a control around the region"});
    assert.equal(dragging(), true, id);
    // No text drag starts in the region (its text is not selectable, but select all still covers it): a text drag
    // hides the button coming up from pywebview, and the window would keep following the mouse.
    let prevented = false;
    region.ondragstart({preventDefault() { prevented = true; }});
    assert.equal(prevented, true, id);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
