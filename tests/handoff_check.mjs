// Drives the real chat card in headless Edge over the DevTools protocol for tests/handoff_check.py.
// usage: node handoff_check.mjs <bridge url> <msedge.exe> <profile dir> <out dir> <group> <first letter> <second letter>
//        <a letter read before>
// One JSON line per step on stdout; screenshots in <out dir>. Exits 1 on the first step that does not hold.
import { spawn } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

const [base, edge, profile, out, group, first, second, third] = process.argv.slice(2);
// Each step also goes to steps.log at once, so a journey that hangs still says where.
const log = (step, extra = {}) => {
  const line = JSON.stringify({ step, at: new Date().toISOString(), ...extra });
  console.log(line);
  try { appendFileSync(path.join(out, "steps.log"), line + "\n"); } catch (error) { /* no log, the run goes on */ }
};

class Cdp {
  constructor(url) {
    this.ws = new WebSocket(url);
    this.seq = 0;
    this.waiting = new Map();
    this.events = [];
    this.listeners = new Map();
    this.ws.addEventListener("message", event => {
      const message = JSON.parse(event.data);
      if (message.id && this.waiting.has(message.id)) {
        const { resolve, reject } = this.waiting.get(message.id);
        this.waiting.delete(message.id);
        if (message.error) reject(new Error(JSON.stringify(message.error)));
        else resolve(message.result);
      } else if (message.method) {
        this.events.push(message);
        const listener = this.listeners.get(message.method);
        if (listener) listener(message.params);
      }
    });
  }
  open() {
    return new Promise((resolve, reject) => {
      this.ws.addEventListener("open", resolve, { once: true });
      this.ws.addEventListener("error", reject, { once: true });
    });
  }
  send(method, params = {}) {
    const id = ++this.seq;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve, reject) => this.waiting.set(id, { resolve, reject }));
  }
  on(method, listener) {
    this.listeners.set(method, listener);
  }
  close() {
    this.ws.close();
  }
}

// The page's pywebview API: every call goes out through a DevTools binding (the page's own CSP forbids fetch, as
// pywebview's native bridge needs none), this driver posts it to the bridge, which calls the real backend, and the
// answer comes back into the page.
const BRIDGE = `(() => {
  const waiting = new Map();
  let seq = 0;
  window.__bridgeAnswer = (id, ok, value) => {
    const call = waiting.get(id);
    if (!call) return;
    waiting.delete(id);
    if (ok) call.resolve(value);
    else call.reject(new Error(value));
  };
  window.pywebview = {api: new Proxy({}, {get: (target, name) =>
    typeof name !== "string" || name === "then" ? undefined : (...args) => new Promise((resolve, reject) => {
      const id = ++seq;
      waiting.set(id, {resolve, reject});
      window.__bridgeCall(JSON.stringify({id, name, args}));
    })})};
  addEventListener("DOMContentLoaded", () => setTimeout(() => dispatchEvent(new Event("pywebviewready")), 0));
})();`;

// In-page helpers, put on window once the page has loaded.
const HELPERS = `
window.__h = {
  visible: el => Boolean(el && el.getClientRects().length && getComputedStyle(el).visibility !== "hidden"),
  button: text => [...document.querySelectorAll("button")].find(b => b.textContent.trim() === text && __h.visible(b)),
  card: name => [...document.querySelectorAll(".msg-card")].find(c => c.dotBridgeMessage && c.dotBridgeMessage.filename === name),
  rect: el => { const r = el.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; },
  modal: () => document.querySelector(".device-modal.handoff-modal"),
  text: sel => { const el = [...document.querySelectorAll(sel)].find(e => __h.visible(e)); return el ? el.textContent.trim() : null; }
};
true;
`;

let edgeProcess = null;
let browser = null;
let page = null;

// The promise, or an error after so many milliseconds; the timer goes with the answer (nothing keeps node alive).
function within(promise, timeout, what) {
  let timer;
  const limit = new Promise((resolve, reject) => {
    timer = setTimeout(() => reject(new Error("no answer in " + timeout + " ms to " + what)), timeout);
  });
  return Promise.race([promise, limit]).finally(() => clearTimeout(timer));
}

async function evaluate(expression, timeout = 20000) {
  const result = await within(page.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }),
                              timeout, expression.slice(0, 120));
  if (result.exceptionDetails) throw new Error("page: " + JSON.stringify(result.exceptionDetails).slice(0, 600));
  return result.result.value;
}

async function until(expression, what, timeout = 15000) {
  const end = Date.now() + timeout;
  let last;
  while (Date.now() < end) {
    last = await evaluate(expression);
    if (last) return last;
    await sleep(100);
  }
  throw new Error("timed out waiting for " + what + " (last: " + JSON.stringify(last) + ")");
}

async function shot(name) {
  const { data } = await page.send("Page.captureScreenshot", { format: "png" });
  writeFileSync(path.join(out, name + ".png"), Buffer.from(data, "base64"));
}

function check(condition, what, extra) {
  if (!condition) throw new Error("check failed: " + what + (extra === undefined ? "" : " " + JSON.stringify(extra)));
}

async function api(name, ...args) {
  const response = await fetch(base + "/api/" + name, { method: "POST", body: JSON.stringify(args),
                                                        signal: AbortSignal.timeout(20000) });
  return response.json();
}

async function startEdge() {
  mkdirSync(path.join(profile, "tmp"), { recursive: true });
  let portFile = null;
  // The tests give every run a new, empty home folder (tests/__init__.py). Edge's first start there can hang
  // without ever writing its port; it is stopped and started again, in a user data folder of its own (the next start
  // takes a fraction of a second). All of them are in the profile folder, which the test removes.
  for (let attempt = 1; !portFile || !existsSync(portFile); attempt++) {
    if (attempt > 3) throw new Error("Edge did not start");
    const data = path.join(profile, "edge-" + attempt);
    portFile = path.join(data, "DevToolsActivePort");
    edgeProcess = spawn(edge, ["--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
      "--disable-extensions", "--remote-debugging-port=0", "--user-data-dir=" + data, "--window-size=1100,900",
      "about:blank"], { stdio: "ignore", windowsHide: true,
      env: { ...process.env, TEMP: path.join(profile, "tmp"), TMP: path.join(profile, "tmp") } });
    const end = Date.now() + 15000;
    while (!existsSync(portFile) && Date.now() < end) await sleep(100);
    if (!existsSync(portFile)) {
      log("edge start again", { attempt });
      edgeProcess.kill();
      await sleep(1500);
    }
  }
  await sleep(200);
  const [port, browserPath] = readFileSync(portFile, "utf8").trim().split(/\r?\n/);
  browser = new Cdp("ws://127.0.0.1:" + port + browserPath);
  await within(browser.open(), 15000, "the browser's DevTools socket");
  const list = await within(fetch("http://127.0.0.1:" + port + "/json/list").then(r => r.json()), 15000, "the page list");
  const target = list.find(t => t.type === "page");
  page = new Cdp(target.webSocketDebuggerUrl);
  await within(page.open(), 15000, "the page's DevTools socket");
  await page.send("Page.enable");
  await page.send("Runtime.enable");
  await page.send("Log.enable");   // CSP refusals and failed loads land here, not in the console
  await page.send("Runtime.addBinding", { name: "__bridgeCall" });
  page.on("Runtime.bindingCalled", params => {
    if (params.name !== "__bridgeCall") return;
    const { id, name, args } = JSON.parse(params.payload);
    api(name, ...args).then(value => [true, value], error => [false, String(error)]).then(([ok, value]) =>
      page.send("Runtime.evaluate", { expression: `window.__bridgeAnswer(${id}, ${ok}, ${JSON.stringify(value)})`,
                                      contextId: params.executionContextId })).catch(() => { /* the page has gone */ });
  });
  await page.send("Page.addScriptToEvaluateOnNewDocument", { source: BRIDGE });
  await page.send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 900, deviceScaleFactor: 1, mobile: false });
}

async function stopEdge() {
  try {
    if (browser) await Promise.race([browser.send("Browser.close"), sleep(5000)]);
  } catch (error) {
    // already gone
  }
  if (edgeProcess && edgeProcess.exitCode === null) {
    const exited = new Promise(resolve => edgeProcess.once("exit", resolve));
    if (await Promise.race([exited.then(() => true), sleep(15000).then(() => false)]) === false) edgeProcess.kill();
  }
  if (page) page.close();
  if (browser) browser.close();
}

// Opens a letter's card (expanded, with its buttons).
async function openLetter(name) {
  await until(`(() => { const c = __h.card(${JSON.stringify(name)}); if (!c) return false;
    if (!c.querySelector(".msg-actions")) c.click(); return true; })()`, "the card of " + name);
  await until(`(() => { const c = __h.card(${JSON.stringify(name)}); return Boolean(c && c.querySelector(".msg-actions")); })()`,
              "the buttons of " + name);
  await settled(`JSON.stringify(__h.rect(__h.card(${JSON.stringify(name)}).querySelector(".msg-actions")))`,
                "the opened card of " + name);
}

// Waits until the expression gives the same answer three times running (an opening card has stopped moving).
async function settled(expression, what, timeout = 10000) {
  const end = Date.now() + timeout;
  let last = null;
  let same = 0;
  while (Date.now() < end) {
    const now = await evaluate(expression);
    same = now === last ? same + 1 : 0;
    if (same >= 2) return now;
    last = now;
    await sleep(150);
  }
  throw new Error("still moving: " + what + " (last: " + last + ")");
}

// The places of the card's buttons, both parts of the handoff's one: whatever they say, they stay there.
const places = name => evaluate(`JSON.stringify(${actionButtons(name)}.map(__h.rect))`);

// The toast of the previous step may still be up: only this step's counts.
async function clearToast() {
  await evaluate(`(() => { const t = document.getElementById("toast"); t.classList.remove("is-show"); t.textContent = ""; })()`);
}

const shownToast = () => until(`(() => { const t = document.getElementById("toast");
  return t && t.classList.contains("is-show") && t.textContent; })()`, "the result toast");

const shownRecord = (name, said) => until(`(() => { const c = __h.card(${JSON.stringify(name)}); const r = c && c.querySelector(".msg-handoff-text");
  return r && r.textContent.startsWith(${JSON.stringify(said)}) && r.textContent; })()`, "the card's handoff record: " + said);

// An item of the small button's menu, by its words.
async function pickFromMenu(name, words) {
  await until(`(() => { const b = __h.card(${JSON.stringify(name)}).querySelector(".handoff-split-more"); return b && !b.disabled; })()`,
              "the menu's button on " + name);
  await evaluate(`__h.card(${JSON.stringify(name)}).querySelector(".handoff-split-more").click()`);
  const item = `[...document.querySelectorAll(".handoff-menu .context-menu-item")]
    .find(b => b.querySelector(".context-menu-label").textContent === ${JSON.stringify(words)})`;
  await until(`Boolean(${item})`, words + " in the menu");
  check(await evaluate(`document.querySelector(".handoff-menu").contains(document.activeElement)`),
        "the menu has the focus as it opens, so the keyboard reaches it");
  await shot(name.replace(/\W/g, "_") + "-menu");
  await evaluate(`${item}.click()`);
}

// One press with a default: there, without the dialog.
async function goStraight(name, label) {
  const before = await places(name);
  await clearToast();
  await clickAction(name, "转到 " + label);
  const toast = await shownToast();
  check(!(await evaluate("Boolean(__h.modal())")), "no dialog on the way to the default");
  const record = await shownRecord(name, "已转给 " + label);
  await sleep(300);
  const after = await places(name);
  check(after === before, "no button of the card moved", { before, after });
  await shot(name.replace(/\W/g, "_") + "-3-straight");
  log("handed off to the default", { name, toast, record });
  return { toast, record };
}

// button null: from the menu, "Somewhere else this time…" (there is a default).
async function handOff(name, target, label, { link = false, expectLast = null, button = "转到 AI…",
                                               record: said = "已转给 " + label } = {}) {
  const before = await places(name);
  if (button) await clickAction(name, button);
  else await pickFromMenu(name, "这次选别的去处…");
  await until("Boolean(__h.modal())", "the handoff dialog");
  const dialog = await evaluate(`(() => { const m = __h.modal(); const s = m.querySelector("select");
    return {options: [...s.options].map(o => [o.value, o.textContent]), value: s.value,
            folder: m.querySelector(".handoff-folder-row").textContent, confirm: m.querySelector(".device-modal-confirm").disabled}; })()`);
  if (expectLast !== null) check(dialog.value === expectLast, "the last target is chosen again", dialog.value);
  const confirmAt = JSON.parse(await settled(`JSON.stringify(__h.rect(__h.modal().querySelector(".device-modal-confirm")))`, "the opening dialog"));
  await evaluate(`(() => { const s = __h.modal().querySelector("select"); s.value = ${JSON.stringify(target)};
    s.dispatchEvent(new Event("change", {bubbles: true})); })()`);
  check(JSON.stringify(await evaluate(`__h.rect(__h.modal().querySelector(".device-modal-confirm"))`)) === JSON.stringify(confirmAt),
        "choosing a target does not move the confirm button");
  if (link) {
    check(dialog.folder.includes("还没有关联工作目录"), "an unlinked group says so", dialog.folder);
    check(await evaluate(`__h.modal().querySelector(".device-modal-confirm").disabled`), "an AI target needs a folder first");
    await shot(name.replace(/\W/g, "_") + "-1-unlinked");
    await evaluate(`[...__h.modal().querySelectorAll("button")].find(b => b.textContent.trim() === "关联工作目录…").click()`);
    await until(`__h.modal() && __h.modal().querySelector(".handoff-folder-row").textContent.includes("工作目录：")`,
                "the linked folder in the dialog");
    check(await evaluate(`__h.modal().querySelector("select").value`) === target, "the chosen target stays after linking");
  }
  await until(`!__h.modal().querySelector(".device-modal-confirm").disabled`, "the confirm button");
  await shot(name.replace(/\W/g, "_") + "-2-" + target);
  await clearToast();
  await evaluate(`__h.modal().querySelector(".device-modal-confirm").click()`);
  await until("!__h.modal()", "the dialog to close");
  const toast = await shownToast();
  const record = await shownRecord(name, said);
  await sleep(300);
  const after = await places(name);
  check(after === before, "no button of the card moved", { before, after });
  await shot(name.replace(/\W/g, "_") + "-3-after-" + target);
  log("handed off", { name, target, options: dialog.options, toast, record });
  return { dialog, toast, record };
}

async function main() {
  mkdirSync(out, { recursive: true });
  check((await api("client_chat_focus", group, first)).ok, "the chat card's group");
  await startEdge();
  log("edge started");
  await page.send("Page.navigate", { url: base + "/chat.html?lang=zh&theme=light#chat-window" });
  await until("Boolean(window.DotBridgeV2 && window.DotBridgeData)", "the chat page");
  await evaluate(HELPERS);
  log("page loaded");
  await until("document.querySelectorAll('.msg-card').length >= 2", "two letters", 30000);
  log("loaded", { cards: await evaluate("document.querySelectorAll('.msg-card').length") });
  await openLetter(first);

  const one = await handOff(first, "codex", "Codex", { link: true });
  const ids = one.dialog.options.map(o => o[0]);
  check(JSON.stringify(ids.filter(Boolean)) === JSON.stringify(["codex", "claude-cli", "file", "clipboard"]),
        "the dialog lists what this device has, then the file and the clipboard", ids);
  check(one.toast.includes("已在 Codex 里填好"), "the toast says it was only filled in", one.toast);
  check(one.record.startsWith("已转给 Codex"), "the card says where it went", one.record);
  // The AI has got it, so it is read: its receipt given up, it waits again, with its record.
  await readAtOnce(first, "read-by-handoff-1");
  await giveUp(first);

  // A default from the button's menu, saved without a word; then one press goes there.
  await pickFromMenu(first, "Claude Code CLI");
  const again = await goStraight(first, "Claude Code CLI");
  check(again.toast.includes("已在新终端里启动"), "the CLI started", again.toast);
  await readAtOnce(first, "read-by-handoff-2");
  await giveUp(first);

  await evaluate(`[...__h.card(${JSON.stringify(first)}).querySelectorAll(".msg-handoff-note")][0].click()`);
  await sleep(500);
  log("opened the handoff file");

  await openLetter(second);
  const file = await handOff(second, "file", "只打开交接单所在文件夹", { button: null, record: "已打开交接单所在文件夹" });
  check(file.toast.includes("已打开交接单所在文件夹"), "only the folder was opened", file.toast);
  const waits = `(() => { const b = ${actionButtons(second)}[0]; return b.textContent.trim() === "标为已读" && !b.disabled; })()`;
  check(await evaluate(waits), "opening the folder is no read: the letter still waits");
  await handToSession(second);

  // A letter read before (an older version marked it read when it handed it off): its button says it goes again,
  // from its record, and the record line says what was done.
  await openLetter(third);
  const buttons = await evaluate(`${actionButtons(third)}.map(b => b.textContent.trim())`);
  check(buttons.includes("再次转到 Claude Code CLI") && !buttons.some(b => b.startsWith("转到 ")), "a read letter goes again from its record", buttons);
  check((await evaluate(`__h.card(${JSON.stringify(third)}).querySelector(".msg-handoff-text").textContent`)).startsWith("旧版已转给 Codex"),
        "the older version's record is on the card");
  const copied = await handOff(third, "clipboard", "复制交接提示", { button: null, record: "已复制交接提示", expectLast: "codex" });
  check(copied.toast.includes("交接提示已复制"), "the prompt was copied", copied.toast);

  await pushUnreadHereAndReadAgain(second);
  await markReadAndGiveUp(first);
  await ignoreAndBack(first);
  await newAgain(first);
  log("done");
}

// Handed to the Claude Code session running in the working folder: Claude Code CLI, "Hand to a running session"; the
// folder has no hooks for running sessions (nor the reminder), so the dialog asks for its tick (which writes them,
// with the reminder) before it can go; the session
// recorded there is chosen. Once that session takes a prompt (the driver: test_prompt) the card says it was picked up.
async function handToSession(name) {
  const card = JSON.stringify(name);
  const modal = "__h.modal()";
  await pickFromMenu(name, "这次选别的去处…");
  await until("Boolean(__h.modal())", "the handoff dialog");
  const confirmAt = JSON.parse(await settled(`JSON.stringify(__h.rect(${modal}.querySelector(".device-modal-confirm")))`, "the opening dialog"));
  await evaluate(`(() => { const s = ${modal}.querySelector("select"); s.value = "claude-cli";
    s.dispatchEvent(new Event("change", {bubbles: true})); })()`);
  const mode = `${modal}.querySelector(".handoff-mode-row select")`;
  check(!(await evaluate(`${mode}.disabled`)), "Claude Code CLI can go to a running session");
  check(JSON.stringify(await evaluate(`__h.rect(${modal}.querySelector(".device-modal-confirm"))`)) === JSON.stringify(confirmAt),
        "choosing Claude Code CLI does not move the confirm button");
  await evaluate(`(() => { const s = ${mode}; s.value = "running"; s.dispatchEvent(new Event("change", {bubbles: true})); })()`);
  await until(`Boolean(${modal}.querySelector(".handoff-hooks-row input"))`, "the reminder's tick");
  check(await evaluate(`${modal}.querySelector(".device-modal-confirm").disabled`), "no running session without the reminder");
  check((await evaluate(`${modal}.querySelector(".handoff-running").textContent`)).includes("会话空闲时不会自己醒来"),
        "the dialog says an idle session does not wake up");
  await shot(name.replace(/\W/g, "_") + "-4-running-tick");
  await evaluate(`${modal}.querySelector(".handoff-hooks-row input").click()`);
  await until(`${modal}.querySelector(".handoff-hooks-row input").checked && !${modal}.querySelector(".device-modal-confirm").disabled`,
              "the reminder on and the confirm button");
  const sessions = await evaluate(`[...${modal}.querySelector(".handoff-session-row select").options].map(o => [o.value, o.textContent])`);
  check(sessions.length === 2 && sessions[0][0] === "" && sessions[0][1] === "下一个在这个文件夹里发话的会话"
        && /^会话 c0ffee00 · /.test(sessions[1][1]), "the next session to speak, then the one recorded there", sessions);
  await evaluate(`(() => { const s = ${modal}.querySelector(".handoff-session-row select"); s.value = ${JSON.stringify(sessions[1][0])};
    s.dispatchEvent(new Event("change", {bubbles: true})); })()`);
  await shot(name.replace(/\W/g, "_") + "-5-running-session");
  await clearToast();
  await evaluate(`${modal}.querySelector(".device-modal-confirm").click()`);
  await until("!__h.modal()", "the dialog to close");
  const toast = await shownToast();
  check(toast.includes("已交给正在运行的会话"), "the toast says it waits for the session", toast);
  const record = `(() => { const r = __h.card(${card}) && __h.card(${card}).querySelector(".msg-handoff-text"); return r ? r.textContent : ""; })()`;
  await until(`${record}.startsWith("已交给正在运行的会话，等它下一次发话")`, "the card waiting for the session");
  const took = await api("test_prompt");
  check(took.ok && took.said.includes("[Dot Bridge] 新交接单：请读 "), "the session took it on its prompt", took);
  await pushed();
  const claimed = await until(`${record}.startsWith("已被会话领取（不一定是你发的那一句）") && ${record}`, "the card: picked up by a session");
  await shot(name.replace(/\W/g, "_") + "-6-claimed");
  log("handed to a running session", { name, sessions, toast, claimed, said: took.said });
}

const meta = name => `(() => { const c = __h.card(${JSON.stringify(name)}); return c ? c.querySelector(".msg-meta").textContent : ""; })()`;
const actionButtons = name => `[...__h.card(${JSON.stringify(name)}).querySelectorAll(".msg-actions button")]`;

async function clickAction(name, label) {
  await until(`${actionButtons(name)}.some(b => b.textContent.trim() === ${JSON.stringify(label)} && !b.disabled)`,
              label + " on " + name);
  await evaluate(`${actionButtons(name)}.find(b => b.textContent.trim() === ${JSON.stringify(label)} && !b.disabled).click()`);
}

// What the backend does after a write that queued something: it pushes a refresh to its windows. The bridge has
// no window to push to, so the driver says it.
async function pushed() {
  await sleep(300);
  await evaluate("window.DotBridgeV2.refresh()");
}

// Marked as read by its button; given up before it went out, it waits again.
async function markReadAndGiveUp(name) {
  await openLetter(name);
  const hint = await evaluate(`__h.text(".msg-card .msg-record-status")`);
  check(hint && hint.includes("归档"), "the last reader is told beforehand that it is archived", hint);
  const before = await places(name);
  await clearToast();
  await clickAction(name, "标为已读");
  await pushed();
  await readAtOnce(name, "remedy-1-read");
  const after = await places(name);
  check(after === before, "no button of the card moved", { before, after });
  check((await evaluate(`document.getElementById("toast").textContent`)) === "", "the card says it, no toast");
  const stuck = await giveUp(name);
  log("read, then given up offline", { name, stuck });
}

// Marked as read, by its button or because an AI got it: at once. Mark as read is grey where it was (after the text,
// kept at the feed's edge), the title row says Syncing, and nothing counts down or asks whether to undo it.
async function readAtOnce(name, picture) {
  const slot = `${actionButtons(name)}[0]`;
  await until(`${meta(name)}.includes("已读 · 同步中")`, "read, its receipt on its way");
  check(await evaluate(`${slot}.textContent.trim() === "标为已读" && ${slot}.disabled`), "Mark as read is grey in its place");
  const undo = await evaluate(`[...document.querySelectorAll(".msg-card button, #toast button, [data-undo-until]")]
    .map(b => b.textContent.trim()).filter(t => t.includes("撤销"))`);
  check(!undo.length, "nothing to undo", undo);
  await shot(picture);
}

// Tried without a network (the driver), the receipt has not gone out: the open card says why, and Cancel there gives it
// up. The letter waits again.
async function giveUp(name) {
  const tried = await api("test_offline");
  check(tried.ok && tried.outbox.length === 1 && tried.outbox[0][0] === "pending", "the receipt was tried and stays", tried);
  await pushed();
  const line = `__h.card(${JSON.stringify(name)}).querySelector(".msg-record-status")`;
  const cancel = `[...${line}.querySelectorAll(".msg-record-link")].find(b => b.textContent.trim() === "取消")`;
  await until(`Boolean(${cancel})`, "Cancel on the open card");
  const stuck = await evaluate(`${line}.textContent`);
  check(stuck.includes("offline"), "the card says why it has not gone out", stuck);
  await evaluate(`${cancel}.click()`);
  await until(`${meta(name)}.includes("待审")`, "the letter waiting again");
  check(await evaluate(`(() => { const b = ${actionButtons(name)}[0]; return b.textContent.trim() === "标为已读" && !b.disabled; })()`),
        "Mark as read back in its place");
  return stuck;
}

// Read since the session picked it up, and pushed (the driver), unread here: a full scan keeps it, and read here again
// it pushes nothing.
async function pushUnreadHereAndReadAgain(name) {
  await openLetter(name);
  await until(`${meta(name)}.includes("已读 · 同步中")`, "read, its receipt waiting");
  const delivered = await api("test_push");
  check(delivered.ok && delivered.changed && !delivered.outbox.length, "the receipt went out at once", delivered);
  await reload();
  await openLetter(name);
  await clickAction(name, "标为未读");
  await until(`${meta(name)}.includes("本机未读")`, "unread here on the card");
  const scanned = await api("test_scan");
  check(scanned.ok, "a full scan", scanned);
  await reload();
  await until(`${meta(name)}.includes("本机未读")`, "still unread here after the full scan");
  await shot("remedy-2-unread-here");
  await openLetter(name);
  await clickAction(name, "标为已读");
  await until(`!${meta(name)}.includes("本机未读")`, "read here again");
  check(!(await evaluate(meta(name))).includes("同步中"), "read here again queues nothing");
  const again = await api("test_push");
  check(again.ok && !again.changed && again.tip === delivered.tip, "nothing more went out", { delivered, again });
  log("pushed, unread here, read here again", { name, tip: delivered.tip });
}

// Ignored, it says so; opened again, Stop ignoring puts it back to review.
async function ignoreAndBack(name) {
  await openLetter(name);
  await clickAction(name, "忽略");
  await until(`${meta(name)}.includes("已忽略")`, "ignored on the card");
  await openLetter(name);
  await clickAction(name, "取消忽略");
  await until(`${meta(name)}.includes("待审")`, "waiting again after Stop ignoring");
  await shot("remedy-3-unignored");
  log("ignored, then back", { name });
}

// Seen, it is marked as new from its record: New comes back and stays through the refreshes while the card is
// open, and once it is closed (the driver checks the backend's record afterwards).
async function newAgain(name) {
  await openLetter(name);
  const link = `[...__h.card(${JSON.stringify(name)}).querySelectorAll(".msg-record-status .msg-record-link")]
    .find(b => b.textContent.trim() === "标为未看")`;
  await until(`Boolean(${link}) && !${link}.disabled`, "Mark as new on " + name);
  await evaluate(`${link}.click()`);
  const isNew = `Boolean(__h.card(${JSON.stringify(name)}).querySelector(".pill-new[data-new-for]"))`;
  await until(isNew, "New again on " + name);
  await pushed();
  await sleep(800);
  check(await evaluate(isNew), "still new after a refresh while it is open");
  await evaluate(`__h.card(${JSON.stringify(name)}).click()`);
  await until(`!__h.card(${JSON.stringify(name)}).querySelector(".msg-actions")`, "the card of " + name + " closed");
  check(await evaluate(isNew), "still new once closed");
  await shot("remedy-4-new-again");
  log("marked as new", { name });
}

async function reload() {
  await page.send("Page.reload", { ignoreCache: true });
  await until("Boolean(window.DotBridgeV2 && window.DotBridgeData && document.querySelectorAll('.msg-card').length)",
              "the chat page again", 30000);
  await evaluate(HELPERS);
}

try {
  await main();
} catch (error) {
  const thrown = page ? page.events.filter(e => e.method === "Runtime.exceptionThrown").map(e => {
    const details = e.params.exceptionDetails;
    return (details.exception && details.exception.description) || details.text;
  }).slice(-5) : [];
  const said = page ? page.events.filter(e => e.method === "Runtime.consoleAPICalled").map(e =>
    e.params.args.map(a => a.value === undefined ? a.description : String(a.value)).join(" ")).slice(-5) : [];
  const logged = page ? page.events.filter(e => e.method === "Log.entryAdded").map(e => e.params.entry.text).slice(-5) : [];
  log("failed", { error: String(error && error.stack || error), page_errors: thrown, console: said, log: logged });
  try { await shot("failure"); } catch (e) { /* the page may be gone */ }
  process.exitCode = 1;
} finally {
  await stopEdge();
}
