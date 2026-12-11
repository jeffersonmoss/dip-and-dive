import test from "node:test";
import assert from "node:assert/strict";
import { cardView, anyReady } from "../lib/setup-view.js";
import { loadLocalConfig, reloadIfUpdated } from "../lib/connect.js";
import { askProvider } from "../lib/ask.js";
import { rig, slot } from "./rig.mjs";

const P = (o = {}) => ({ installed: true, signed_in: false, version: "", task: null, ...o });
const task = (o) => ({ kind: "signin", state: "running", url: null, wants_code: false, message: "", ...o });

test("setup card: install, then sign in, then an automatic try-out, then ready", () => {
  assert.equal(cardView("claude", P({ installed: false })).action, "install");
  assert.match(cardView("codex", P({ installed: false, task: task({ kind: "install" }) })).busy, /Installing Codex/);
  assert.equal(cardView("claude", P()).button, "Sign in to Claude");
  const v = cardView("claude", P({ task: task({ url: "https://claude.com/x", wants_code: true }) }));
  assert.ok(v.busy && v.link && v.code && v.again);
  assert.equal(cardView("claude", P({ signed_in: true })).auto, true, "signed in: tried out without another click");
  assert.equal(cardView("claude", P({ signed_in: true }), "running").auto, undefined, "once");
  assert.equal(cardView("claude", P({ signed_in: true }), { ok: true }).ready, true);
  const bad = cardView("claude", P({ signed_in: true }), { ok: false, message: "limit reached." });
  assert.match(bad.error, /limit reached/);
  assert.equal(bad.action, "test");
});

test("setup card: a failed installation or sign-in says so and offers the same button again", () => {
  const i = cardView("codex", P({ installed: false, task: task({ kind: "install", state: "failed", message: "no network" }) }));
  assert.match(i.error, /did not finish\. no network/);
  assert.equal(i.button, "Install Codex");
  assert.match(cardView("codex", P({ task: task({ state: "failed" }) })).error, /sign-in did not finish/);
  assert.equal(cardView("codex", P({ task: task({ kind: "install", state: "done" }) })).error, "");
  assert.equal(anyReady({ a: { busy: "x" }, b: { ready: true } }), true);
  assert.equal(anyReady({ a: { busy: "x" } }), false);
});

const fakeChrome = (stored = {}, version = "1.0.0") => {
  const c = { stored, reloads: 0, sets: 0,
    runtime: { getURL: (p) => p, getManifest: () => ({ version }), reload: () => { c.reloads++; } },
    storage: { local: { get: async () => ({ ...stored }), set: async (o) => { c.sets++; Object.assign(stored, o); } } } };
  return c;
};
const json = (o) => async () => ({ json: async () => o });
const good = { base: "http://127.0.0.1:8769", token: "k".repeat(43) };

test("the key the installer left is stored once, and only for this computer's own address", async () => {
  const c = fakeChrome();
  assert.deepEqual(await loadLocalConfig(c, json(good)), good);
  await loadLocalConfig(c, json(good));
  assert.equal(c.sets, 1, "unchanged: not written again");
  for (const bad of [{ ...good, base: "http://evil.test:8769" }, { ...good, base: "http://127.0.0.1.evil.test:80" }, { ...good, base: "https://127.0.0.1:8769/x" }, { ...good, token: "short" }, {}]) {
    const d = fakeChrome();
    assert.equal(await loadLocalConfig(d, json(bad)), null);
    assert.equal(d.sets, 0);
  }
  assert.equal(await loadLocalConfig(fakeChrome(), async () => { throw new Error("no file"); }), null);
});

test("new files in the folder reload the extension once per version", async () => {
  const c = fakeChrome();
  assert.equal(await reloadIfUpdated(c, json({ version: "1.0.0" })), false);
  assert.equal(await reloadIfUpdated(c, json({ version: "1.1.0" })), true);
  assert.equal(await reloadIfUpdated(c, json({ version: "1.1.0" })), false);
  assert.equal(c.reloads, 1);
});

test("only Codex set up: Codex is used, the Claude button refuses; neither set up: setup is offered", async () => {
  const h = { codex_ready: true, codex_logged_in: true, codex_installed: true, claude_ready: false, claude_installed: false };
  const r = rig({ slot: slot(), mode: "claude-dip", health: h });
  await r.c.init(1);
  assert.equal(r.log.fetches.find((f) => f.method === "POST").body.mode, "codex-dip");
  assert.equal(r.state.last.claudeReason, "Claude is not installed.");
  assert.equal(r.state.last.needsSetup, false);
  const n = r.log.fetches.length;
  await r.c.selectMode("claude-dip");
  assert.equal(r.log.fetches.slice(n).filter((f) => f.method === "POST").length, 0);
  assert.equal(askProvider("claude-dip", true, false), "codex");
  assert.equal(askProvider("codex-dip", false, false), "codex");
  const none = rig({ mode: "claude-dip", health: { ...h, codex_ready: false, codex_logged_in: false } });
  await none.c.init(1);
  assert.equal(none.state.last.needsSetup, true);
});
