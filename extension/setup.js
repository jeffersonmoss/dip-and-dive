// The setup page: opens by itself after the extension is added. Finds the helper, then walks through installing, signing in
// to and trying out Claude or Codex. Every button asks the helper on this computer to do the work (see helper/dipdive/providers.py).
import { request } from "./lib/api.js";
import { loadLocalConfig } from "./lib/connect.js";
import { anyReady, cardView } from "./lib/setup-view.js";

const $ = (id) => document.getElementById(id);
const PROVIDERS = ["claude", "codex"];
const tests = {}, shown = {}, starting = {};
let cfg = null, timer = null, checking = false;

const call = (method, path, body, ms = 15000) => request((...a) => fetch(...a), cfg, method, path, body, ms);

async function act(id, action) {
  if (action === "test") return runTest(id);
  if (starting[id]) return;
  starting[id] = true;
  delete tests[id];
  for (const b of $(id).querySelectorAll("button")) b.disabled = true;
  try {
    const r = await call("POST", `/setup/${action}`, { provider: id });
    if (r.status >= 400) showProblem(id, r.json.error_message || "That did not work. Please try again.");
  } catch (e) { showProblem(id, e.message); }
  starting[id] = false;
  await check();
}

async function runTest(id) {
  if (tests[id] === "running") return;
  tests[id] = "running";
  void check();
  try {
    const r = await call("POST", "/setup/test", { provider: id }, 200000);
    tests[id] = r.json.ok ? { ok: true } : { ok: false, message: r.json.error_message || "no reason was given." };
  } catch (e) { tests[id] = { ok: false, message: e.message }; }
  await check();
}

function showProblem(id, text) {
  shown[id] = "";
  const p = document.createElement("p");
  p.className = "err"; p.textContent = text;
  $(id).querySelector(".body").append(p);
}

function drawCard(id, v) {
  const key = JSON.stringify(v);
  if (shown[id] === key) return;  // unchanged: leave the card alone, so a code being typed is not lost
  shown[id] = key;
  const card = $(id), body = card.querySelector(".body");
  card.querySelector(".badge").textContent = v.badge || "";
  const line = (text, cls = "") => { const p = document.createElement("p"); p.textContent = text; p.className = cls; return p; };
  const button = (text, cls, onClick) => { const b = document.createElement("button"); b.type = "button"; b.textContent = text; b.className = cls; b.addEventListener("click", onClick); return b; };
  const parts = [];
  if (v.error) parts.push(line(v.error, "err"));
  if (v.button) parts.push(button(v.button, "primary", () => act(id, v.action)));
  if (v.busy) parts.push(Object.assign(line(v.busy, "spin"), { role: "status" }));
  if (v.text) parts.push(line(v.text));
  if (v.link) {
    const p = line("Nothing opened? "), a = document.createElement("a");
    a.href = v.link; a.target = "_blank"; a.rel = "noopener noreferrer"; a.textContent = "Open the sign-in page";
    p.append(a); parts.push(p);
  }
  if (v.code) {
    const form = document.createElement("form"); form.className = "code";
    const input = Object.assign(document.createElement("input"), { type: "text", placeholder: "Only if you are given a code", autocomplete: "off", spellcheck: false });
    input.setAttribute("aria-label", "Sign-in code");
    const send = Object.assign(document.createElement("button"), { type: "submit", textContent: "Send" });
    form.append(input, send);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!input.value.trim()) return;
      send.disabled = true;
      try {
        const r = await call("POST", "/setup/code", { provider: id, code: input.value.trim() });
        if (r.json.ok) input.value = ""; else input.setCustomValidity(r.json.error_message || "The code was not accepted."), input.reportValidity(), input.setCustomValidity("");
      } catch { /* the next check shows the state */ }
      send.disabled = false;
    });
    parts.push(form);
  }
  if (v.again) parts.push(button("Start the sign-in again", "textbtn", () => act(id, "signin")));
  if (v.signout) parts.push(button("Use a different account", "textbtn", () => act(id, "signin")));
  body.replaceChildren(...parts);
}

async function check() {
  if (checking) return;
  checking = true;
  clearTimeout(timer);
  let wait = 3000;
  try {
    if (!cfg) cfg = await loadLocalConfig(chrome);
    if (!cfg) throw Object.assign(new Error("not installed"), { missing: true });
    const r = await call("GET", "/setup", null, 60000)  /* a newly installed program starts slowly once */;
    if (r.status === 401 || r.status === 403) { cfg = null; throw Object.assign(new Error("refused"), { refused: true }); }
    if (r.status !== 200) throw new Error("no answer");
    const s = r.json, views = {};
    $("helper").className = "banner ok"; $("helper").textContent = "The helper is running on this computer.";
    $("main").hidden = false;
    for (const id of PROVIDERS) {
      const v = views[id] = cardView(id, s.providers[id], tests[id]);
      drawCard(id, v);
      if (v.auto) void Promise.resolve().then(() => runTest(id));
    }
    $("done").hidden = !anyReady(views);
    if (anyReady(views)) wait = 10000;
    const st = await chrome.storage.local.get("mode");
    if (!st.mode && anyReady(views)) await chrome.storage.local.set({ mode: views.codex.ready && !views.claude.ready ? "codex-dip" : "claude-dip" });
  } catch (e) {
    $("helper").className = "banner bad";
    $("helper").textContent = e.missing ? "The helper is not installed yet. Run the Dip'n'Dive installer, then come back to this page."
      : e.refused ? "The helper did not accept this extension. Run the Dip'n'Dive installer again."
      : "The helper is not running. Restart this computer, or run the Dip'n'Dive installer again.";
    $("main").hidden = true;
  }
  checking = false;
  timer = setTimeout(check, wait);
}

try {
  const c = (await chrome.commands.getAll()).find((x) => x.name === "toggle-panel");
  if (c && c.shortcut) $("key").textContent = c.shortcut;
} catch { /* the default is shown */ }
$("try").addEventListener("click", () => { chrome.tabs.create({ url: "https://en.wikipedia.org/wiki/Honey" }); });
window.addEventListener("focus", () => { void check(); });
await check();
