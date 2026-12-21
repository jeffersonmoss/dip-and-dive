// Back and forward through the summaries shown in the panel, the way a browser's buttons work. One trail per computer,
// shared by every Chrome window (chrome.storage.local "trail"). A new summary after going back cuts off the forward
// part, like a browser; showing a summary that is already on the trail just moves there.
// Each item keeps what the panel needs to show it at once: { url, jobId, entryId, title, channel, channelUrl, mode, result, ts },
// plus `playlist` for a video of a YouTube playlist (the whole playlist is one stop, see pushTrail).
// A queued link (right-click > Queue, 1.13) is a stop with no summary yet: { url, queued: true, ts }. It waits at the end of
// the trail, the forward arrow reaches it like a page backed up over, and arriving there summarizes it (controller.goTrail).
// Queued stops are never cut off: a new summary after going back keeps them ahead of it.

export const TRAIL = Object.freeze({ key: "trail", max: 100 });

export function emptyTrail() { return { items: [], pos: -1 }; }

export function normTrail(t) {
  if (!t || !Array.isArray(t.items)) return emptyTrail();
  const items = t.items.filter((x) => x && typeof x.url === "string" && (typeof x.jobId === "string" || x.queued === true));
  const pos = Number.isInteger(t.pos) ? Math.max(-1, Math.min(t.pos, items.length - 1)) : items.length - 1;
  return { items, pos };
}

// The trail after a summary is shown. Already on it (the same job): only the position moves.
export function pushTrail(trail, item) {
  const t = normTrail(trail);
  // A YouTube playlist is one stop: paging through it (lib/playlist.js) replaces the stop it is on, forward part kept.
  const list = item && item.playlist && item.playlist.listId;
  if (list && t.pos >= 0 && t.items[t.pos].playlist && t.items[t.pos].playlist.listId === list) {
    const items = t.items.slice();
    items[t.pos] = item;
    return { items, pos: t.pos };
  }
  // The queued stop the panel is on has just been summarized: it becomes that summary, the rest of the queue stays ahead.
  if (t.pos >= 0 && t.items[t.pos].queued && t.items[t.pos].url === item.url) {
    const items = t.items.slice();
    items[t.pos] = item;
    return { items, pos: t.pos };
  }
  const at = t.items.findIndex((x) => !x.queued && x.jobId === item.jobId);
  if (at >= 0) {
    const items = t.items.slice();
    items[at] = { ...items[at], ...item };   // a newer title or result for the same job
    return { items, pos: at };
  }
  const waiting = t.items.slice(t.pos + 1).filter((x) => x.queued && x.url !== item.url);
  let items = t.items.slice(0, t.pos + 1).filter((x) => !(x.queued && x.url === item.url));
  items.push(item);
  const pos = items.length - 1;
  items = items.concat(waiting);
  const drop = Math.max(0, items.length - TRAIL.max);
  return { items: items.slice(drop), pos: Math.max(0, pos - drop) };
}

// Right-click > Queue: the link goes to the end of the line. A link already waiting is not queued twice.
export function queueTrail(trail, url, ts = Date.now()) {
  const t = normTrail(trail);
  if (t.items.some((x) => x.queued && x.url === url)) return t;
  let items = t.items.concat([{ url, queued: true, ts }]);
  let pos = t.pos;
  if (items.length > TRAIL.max) { const drop = items.length - TRAIL.max; items = items.slice(drop); pos = Math.max(-1, pos - drop); }
  return { items, pos };
}

export const queuedCount = (trail) => { const t = normTrail(trail); return t.items.slice(t.pos + 1).filter((x) => x.queued).length; };

// { trail, item } one step back (-1) or forward (+1), or null when there is nothing that way.
export function stepTrail(trail, delta) {
  const t = normTrail(trail);
  const pos = t.pos + delta;
  if (pos < 0 || pos >= t.items.length) return null;
  return { trail: { items: t.items, pos }, item: t.items[pos] };
}

export const canBack = (trail) => normTrail(trail).pos > 0;
export const canForward = (trail) => { const t = normTrail(trail); return t.pos < t.items.length - 1; };
