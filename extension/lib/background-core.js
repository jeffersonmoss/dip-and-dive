// Service worker logic with chrome injected, so it can be unit-tested.
import { DEFAULT_MODE, menuLabel, normalizeMode } from "./modes.js";
import { OPEN_HISTORY, createHistoryOpener } from "./history.js";
import { pickUrl } from "./urls.js";
import { TRAIL, queueTrail } from "./trail.js";
import { registerWatchedRecorder } from "./watched.js";
import { registerYoutubeActions } from "./youtube-actions.js";
import { registerMediaHush } from "./media-hush.js";

export const MENU_ID = "dipdive-run";
// 1.13: right-click > Queue puts the link at the end of the back/forward trail. The menu item belongs to the small
// "Dip'n'Dive Queue" extension (../queue-helper, installed as the Queue folder), because Chrome folds two items from one extension into a submenu;
// it sends the click here, and only a message from that extension's fixed id is accepted.
export const QUEUE_HELPER_ID = "jfldaoochgeeamknpmbbjjdpmfkpbdgc";
export const QUEUE_MESSAGE = "dipdive-queue";
export const TOGGLE_COMMAND = "toggle-panel";  // Option+W, see manifest "commands"
export const slotKey = (windowId) => `slot:${windowId}`;

export const MAX_SLOTS = 20;

// The per-window slot a right-click, the URL field and the pin button all write; the panel of that window submits it.
export const makeSlot = (url, windowId, requestId, ts = Date.now()) => ({ url, requestId, windowId, ts, consumed: false });

// Keep only the newest MAX_SLOTS per-window slots (window ids change after a restart, so old ones pile up).
export async function pruneSlots(storage, keep = MAX_SLOTS) {
  const all = await storage.get(null);
  const slots = Object.entries(all).filter(([k]) => k.startsWith("slot:")).sort((a, b) => (b[1].ts || 0) - (a[1].ts || 0));
  const drop = slots.slice(keep).map(([k]) => k);
  if (drop.length) await storage.remove(drop);
}

export function registerBackground(chrome, uuid = () => crypto.randomUUID()) {
  const swallow = () => void chrome.runtime.lastError;
  registerWatchedRecorder(chrome);
  registerYoutubeActions(chrome);
  registerMediaHush(chrome);
  // Settings that older installs stored for features that are gone (clipboard sending, the YouTube default picker, Premium,
  // playback speed) are forgotten.
  try { chrome.storage.local.remove?.(["clipboardMachines", "computerName", "youtubeAfterDip", "youtubePremium", "youtubePlaybackSpeed"])?.catch?.(() => {}); } catch { /* storage unavailable */ }

  async function currentMode() {
    const { mode } = await chrome.storage.local.get("mode");
    return normalizeMode(mode ?? DEFAULT_MODE);
  }

  async function setLabel() {
    const title = menuLabel(await currentMode());
    chrome.contextMenus.update(MENU_ID, { title }, swallow);
  }

  // Created once, at install or update. Creating the same id again throws, so startup and mode changes only update.
  // Clicking the toolbar icon opens the side panel (also reaches the restored slot).
  if (chrome.sidePanel.setPanelBehavior) chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }, swallow);

  chrome.runtime.onInstalled.addListener(async () => {
    const title = menuLabel(await currentMode());
    chrome.contextMenus.create({ id: MENU_ID, title, contexts: ["link", "video", "page"] }, swallow);
  });
  // Queue changes the trail in storage only; a queue click must not race another one, so they run one after another.
  let queueing = Promise.resolve();
  function queueLink(url) {
    queueing = queueing.then(async () => {
      const st = await chrome.storage.local.get([TRAIL.key]);
      await chrome.storage.local.set({ [TRAIL.key]: queueTrail(st[TRAIL.key], url) });
      if (chrome.action && chrome.action.setBadgeText) {  // a brief "+1" on the toolbar icon says it was queued
        chrome.action.setBadgeText({ text: "+1" }, swallow);
        setTimeout(() => chrome.action.setBadgeText({ text: "" }, swallow), 1500);
      }
    }).catch(() => {});
    return queueing;
  }
  chrome.runtime.onStartup.addListener(() => { setLabel(); });
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area === "local" && changes.mode) setLabel();
  });

  if (chrome.runtime.onMessageExternal) {
    chrome.runtime.onMessageExternal.addListener((m, sender, sendResponse) => {
      if (!sender || sender.id !== QUEUE_HELPER_ID || !m || m.type !== QUEUE_MESSAGE) return false;
      const url = m.info && typeof m.info === "object" ? pickUrl(m.info) : null;
      if (!url) { sendResponse({ ok: false }); return false; }
      queueLink(url).then(() => sendResponse({ ok: true }));
      return true;  // the answer is sent later
    });
  }
  chrome.contextMenus.onClicked.addListener((info, tab) => {
    // Nothing may be awaited before this call: Chrome only honors the user gesture synchronously.
    const windowId = tab && tab.windowId;
    if (windowId === undefined) return;
    chrome.sidePanel.open({ windowId }, swallow);
    const url = pickUrl(info);
    if (!url) return;
    const slot = makeSlot(url, windowId, uuid());
    chrome.storage.local.set({ [slotKey(windowId)]: slot }).then(() => pruneSlots(chrome.storage.local));
  });
  // Option+W (1.12, manifest "commands"): opens the panel in the window in front, or closes it there when it is open.
  // The worker remembers which windows have the panel open (sidePanel.onOpened/onClosed), but it forgets on a restart,
  // so an open panel also closes itself on the same key (panel.js): the worker's open() is then a no-op.
  if (chrome.commands && chrome.commands.onCommand) {
    const openIn = new Set();
    chrome.sidePanel.onOpened?.addListener?.((i) => { if (i && i.windowId !== undefined) openIn.add(i.windowId); });
    chrome.sidePanel.onClosed?.addListener?.((i) => { if (i && i.windowId !== undefined) openIn.delete(i.windowId); });
    chrome.commands.onCommand.addListener((command, tab) => {
      if (command !== TOGGLE_COMMAND) return;
      // Nothing may be awaited before open(): Chrome only honors the key press as a user gesture synchronously.
      const windowId = tab && tab.windowId;
      if (windowId === undefined) return;
      if (openIn.has(windowId) && chrome.sidePanel.close) {
        openIn.delete(windowId);
        chrome.sidePanel.close({ windowId }).catch(() => {});
        return;
      }
      chrome.sidePanel.open({ windowId }, swallow);
    });
  }
  // The panels' History button asks the service worker to open or reuse the History tab. One worker, one in-flight
  // lookup-or-create shared by every panel and window, so two quick clicks cannot both find no tab and open two.
  if (chrome.runtime.onMessage && chrome.runtime.getURL) {
    const openHistory = createHistoryOpener(chrome, chrome.runtime.getURL("history.html"));
    chrome.runtime.onMessage.addListener((m, sender, sendResponse) => {
      if (!m || m.type !== OPEN_HISTORY) return false;
      openHistory().then((how) => sendResponse({ ok: true, how }), (e) => sendResponse({ ok: false, error: String((e && e.message) || e) }));
      return true;  // the answer is sent later
    });
  }
  return { setLabel };
}
