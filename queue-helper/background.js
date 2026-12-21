// Dip'n'Dive Queue: its own right-click item, because Chrome folds two items from one extension into a submenu.
// A click hands the link to Dip'n'Dive (fixed id below), which puts it at the end of its back/forward queue.
const DIPDIVE_ID = "laeiclenkfbfdllloggojplefckobdlh";
const MENU_ID = "dipdive-queue";
const swallow = () => void chrome.runtime.lastError;

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: MENU_ID, title: "Queue", contexts: ["link", "video", "page"] }, swallow);
});

chrome.contextMenus.onClicked.addListener((info) => {
  if (info.menuItemId !== MENU_ID) return;
  const { linkUrl, srcUrl, frameUrl, pageUrl } = info;
  chrome.runtime.sendMessage(DIPDIVE_ID, { type: "dipdive-queue", info: { linkUrl, srcUrl, frameUrl, pageUrl } }, (reply) => {
    const ok = !chrome.runtime.lastError && reply && reply.ok;
    chrome.action?.setBadgeText?.({ text: ok ? "" : "!" }, swallow);
  });
});
