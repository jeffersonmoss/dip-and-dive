// Helper HTTP client. Every request has an AbortController deadline (10 s by default; 5 s was too short while the helper is busy summarizing).
export class ApiError extends Error {
  constructor(kind, message, status) {
    super(message);
    this.kind = kind; // "timeout" | "network" | "config"
    this.status = status;
  }
}

export async function request(fetchImpl, cfg, method, path, body, timeoutMs = 10000) {
  if (!cfg || !cfg.base || !cfg.token) throw new ApiError("config", "Dip'n'Dive is not connected yet. Run its installer, then reopen this panel.");
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const res = await fetchImpl(cfg.base.replace(/\/+$/, "") + path, {
      method,
      headers: { Authorization: `Bearer ${cfg.token}`, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
      signal: ctl.signal,
      cache: "no-store",
    });
    let json = null;
    try { json = await res.json(); } catch { /* non-JSON body */ }
    return { status: res.status, json: json || {} };
  } catch (e) {
    if (e && e.name === "AbortError") throw new ApiError("timeout", `The helper did not answer within ${Math.round(timeoutMs / 1000)} seconds.`);
    throw new ApiError("network", "The Dip'n'Dive helper is not running.");
  } finally {
    clearTimeout(timer);
  }
}
