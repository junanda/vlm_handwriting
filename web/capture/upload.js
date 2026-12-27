// Sends stored photos with tus (resumable) and fetches page status. Runs only while the app is open:
// Safari has no Background Sync, so it starts on open, when signal returns and on a timer.

import { blobs, pages } from "./store.js";

const CHUNK = 256 * 1024;
const OFFSET_TYPE = "application/offset+octet-stream";
const REQUEST_TIMEOUT_MS = 60_000;
const STATUS_EVERY_MS = 30_000;
// Keep asking until a validator has decided, except for green pages, which rarely get reviewed.
const settled = (s) => Boolean(s?.review_status) || (s?.status === "done" && s?.gate === "green");
// The page will never be accepted as sent; retrying does not help.
const REJECT = new Set([400, 409, 413, 415, 422]);

export class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function httpError(res) {
  let detail = res.statusText || `HTTP ${res.status}`;
  try {
    detail = (await res.json()).detail ?? detail;
  } catch {}
  return new HttpError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
}

function request(url, opts, token) {
  const headers = { "Tus-Resumable": "1.0.0", ...opts.headers };
  if (token) headers.Authorization = `Bearer ${token}`;
  return fetch(url, { ...opts, headers, cache: "no-store", signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS) });
}

const b64 = (s) => btoa(unescape(encodeURIComponent(s)));

function finished(res) {
  const id = res.headers.get("X-Page-Id");
  return id ? { pageId: id, duplicate: res.headers.get("X-Page-Duplicate") === "1" } : null;
}

// Uploads one page, resuming from what the server already has. save() persists progress.
export async function tusSend(page, blob, { token, save, onProgress }) {
  let url = page.uploadUrl;
  let res;
  let offset = 0;
  if (url) {
    res = await request(url, { method: "HEAD" }, token);
    if (res.status === 404) url = null;
    else if (!res.ok) throw await httpError(res);
    else offset = Number(res.headers.get("Upload-Offset"));
  }
  if (!url) {
    res = await request("/v1/tus", {
      method: "POST",
      headers: {
        "Upload-Length": String(blob.size),
        "Upload-Metadata": `profile ${b64(page.profile)},page_id ${b64(page.id)}`,
      },
    }, token);
    if (res.status !== 201) throw await httpError(res);
    url = new URL(res.headers.get("Location"), location.origin).pathname;
    offset = Number(res.headers.get("Upload-Offset") || 0);
    await save({ uploadUrl: url, offset });
  }
  let done = finished(res);
  // Once all bytes are there, an empty PATCH retries the server's intake step.
  for (let stalls = 0; !done; ) {
    const before = offset;
    res = await request(url, {
      method: "PATCH",
      headers: { "Content-Type": OFFSET_TYPE, "Upload-Offset": String(offset) },
      body: blob.slice(offset, offset + CHUNK),
    }, token);
    if (res.status !== 204 && res.status !== 409) throw await httpError(res);
    offset = Number(res.headers.get("Upload-Offset"));
    if (Number.isNaN(offset)) throw new HttpError(res.status, "server tidak mengirim Upload-Offset");
    onProgress?.(offset / blob.size);
    await save({ offset });
    done = finished(res);
    if (!done && offset <= before && ++stalls >= 2) throw new Error("server belum mengonfirmasi halaman");
  }
  return done;
}

function backoffMs(attempts) {
  const base = Math.min(15_000 * 2 ** (attempts - 1), 600_000);
  return base * (0.8 + Math.random() * 0.4);
}

export class Sync extends EventTarget {
  constructor({ getToken }) {
    super();
    this.getToken = getToken;
    this.running = false;
    this.again = false;
    this.lastStatusAt = 0;
    // { kind: "idle" | "offline" | "sending" | "waiting" | "auth", ... }
    this.state = { kind: "idle" };
    this.progress = new Map();
  }

  emit(state) {
    if (state) this.state = state;
    this.dispatchEvent(new Event("change"));
  }

  async run({ forceStatus = false } = {}) {
    if (this.running) {
      this.again = true;
      return;
    }
    this.running = true;
    try {
      do {
        this.again = false;
        await this.uploadDue();
        if (forceStatus || Date.now() - this.lastStatusAt > STATUS_EVERY_MS) await this.refreshStatus();
        forceStatus = false;
      } while (this.again);
    } finally {
      this.running = false;
    }
  }

  async uploadDue() {
    const waiting = (await pages.all())
      .filter((p) => p.state === "pending" || p.state === "uploading")
      .sort((a, b) => a.createdAt - b.createdAt);
    if (!waiting.length) return this.emit({ kind: "idle" });
    if (!navigator.onLine) return this.emit({ kind: "offline" });

    const token = await this.getToken();
    for (const [i, page] of waiting.entries()) {
      if (page.nextTry > Date.now()) continue;
      const blob = await blobs.get(page.id);
      if (!blob) {
        await pages.update(page.id, { state: "rejected", error: "foto tidak ada lagi di perangkat" });
        continue;
      }
      this.emit({ kind: "sending", index: i + 1, total: waiting.length });
      await pages.update(page.id, { state: "uploading" });
      try {
        const r = await tusSend(page, blob, {
          token,
          save: (changes) => pages.update(page.id, changes),
          onProgress: (f) => {
            this.progress.set(page.id, f);
            this.emit();
          },
        });
        // The server has the photo: remove it from the device (brief D.3, lost-device risk).
        await pages.update(page.id, {
          state: "sent", serverId: r.pageId, duplicate: r.duplicate, sentAt: Date.now(),
          attempts: 0, error: null, server: null,
        });
        await blobs.delete(page.id);
        this.lastStatusAt = 0;
      } catch (e) {
        if (e.status === 401 || e.status === 403) {
          await pages.update(page.id, { state: "pending" });
          return this.emit({ kind: "auth" });
        }
        if (REJECT.has(e.status)) {
          await pages.update(page.id, { state: "rejected", error: e.message });
          await blobs.delete(page.id);
          continue;
        }
        // Network or server trouble: the next pages would fail the same way, so stop this round.
        const attempts = (page.attempts || 0) + 1;
        const nextTry = Date.now() + backoffMs(attempts);
        await pages.update(page.id, { state: "pending", attempts, nextTry, error: e.message });
        return this.emit({ kind: "waiting", until: nextTry, error: e.message });
      } finally {
        this.progress.delete(page.id);
      }
    }
    const left = (await pages.all()).filter((p) => p.state === "pending" || p.state === "uploading");
    if (!left.length) return this.emit({ kind: "idle" });
    const until = Math.min(...left.map((p) => p.nextTry || 0));
    this.emit({ kind: "waiting", until, error: left.find((p) => p.nextTry === until)?.error });
  }

  async refreshStatus() {
    if (!navigator.onLine) return;
    const open = (await pages.all()).filter((p) => p.state === "sent" && !settled(p.server));
    this.lastStatusAt = Date.now();
    if (!open.length) return;
    const ids = [...new Set(open.map((p) => p.serverId))];
    const token = await this.getToken();
    for (let i = 0; i < ids.length; i += 200) {
      let res;
      try {
        res = await fetch("/v1/pages/status", {
          method: "POST",
          headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
          body: JSON.stringify({ page_ids: ids.slice(i, i + 200) }),
          cache: "no-store",
          signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
        });
      } catch {
        return;
      }
      if (res.status === 401) return this.emit({ kind: "auth" });
      if (!res.ok) return;
      const found = await res.json();
      for (const p of open) {
        if (found[p.serverId]) await pages.update(p.id, { server: found[p.serverId] });
      }
    }
    this.emit();
  }
}
