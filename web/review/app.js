import { SchemaForm } from "./form.js";
import { Viewer } from "./viewer.js";

const $ = (s) => document.querySelector(s);
const GATE = { red: "Merah", yellow: "Kuning", green: "Hijau (sampel)" };
const ACTION = {
  view: "membuka", approve: "menyetujui", rephoto: "minta foto ulang", login: "masuk", logout: "keluar", upload: "mengunggah",
};
const timeFmt = new Intl.DateTimeFormat("id-ID", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const fmt = (iso) => (iso ? timeFmt.format(new Date(iso)) : "-");
const short = (name) => name.split(" / ")[0];

const state = { queue: "todo", items: [], current: null, profiles: {}, detail: null };
const viewer = new Viewer($("#stage"), $("#photo"));
$("#photo").addEventListener("error", () => {
  if (!$("#photo").getAttribute("src")) return;
  $("#photo").hidden = true;
  $("#photo-gone").textContent = "Foto tidak bisa dimuat dari server.";
  $("#photo-gone").hidden = false;
});
const form = new SchemaForm($("#form"), () => scheduleCheck());

class ApiError extends Error {
  constructor(status, body) {
    super(typeof body?.detail === "string" ? body.detail : body?.detail?.message ?? `HTTP ${status}`);
    this.status = status;
    this.body = body?.detail;
  }
}

async function api(path, { method = "GET", body } = {}) {
  const res = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = res.headers.get("content-type")?.includes("json") ? await res.json() : null;
  if (res.status === 401 && path !== "/v1/review/login") {
    showLogin();
    throw new ApiError(401, data);
  }
  if (!res.ok) throw new ApiError(res.status, data);
  return data;
}

// Login

function showLogin() {
  stream?.close();
  clearTimeout(streamTimer);
  $("#app").hidden = true;
  $("#login").hidden = false;
  $("#username").focus();
}

async function start() {
  let me;
  try {
    me = await api("/v1/review/me");
  } catch {
    return;
  }
  $("#login").hidden = true;
  $("#app").hidden = false;
  $("#who").textContent = `${me.username} (${me.role === "admin" ? "admin" : "validator"})`;
  const c = me.clock;
  const warn = $("#clock-warn");
  // Unknown only matters to whoever runs the server; a clock known to be off matters to everyone.
  const show = c.synced === false || (c.synced === null && me.role === "admin");
  warn.textContent = c.synced === false
    ? `Jam server belum tersinkron (${c.detail}). Waktu di riwayat dan audit log bisa tidak tepat.`
    : `Status jam server tidak diketahui: ${c.detail}.`;
  warn.hidden = !show;
  state.profiles = Object.fromEntries(me.profiles.map((p) => [p.name, p.project_name]));
  const sel = $("#f-profile");
  sel.replaceChildren(new Option("Semua", ""), ...me.profiles.map((p) => new Option(short(p.project_name), p.name)));
  await loadQueue();
  follow();
  const fromHash = location.hash.slice(1);
  if (fromHash) openPage(fromHash);
}

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#login-error").hidden = true;
  try {
    await api("/v1/review/login", { method: "POST", body: { username: $("#username").value, password: $("#password").value } });
    $("#password").value = "";
    start();
  } catch (err) {
    $("#login-error").textContent = sentence(err.message);
    $("#login-error").hidden = false;
  }
});

$("#logout").addEventListener("click", async () => {
  await api("/v1/review/logout", { method: "POST" }).catch(() => {});
  location.hash = "";
  showLogin();
});

// Queue

// The queue follows changes as they happen. A dropped stream reconnects by itself and starts with `ready`.
let stream, streamTimer, queueTimer;
function follow() {
  stream?.close();
  clearTimeout(streamTimer);
  stream = new EventSource("/v1/admin/stream");
  const soon = () => {
    queueTimer ??= setTimeout(async () => {
      queueTimer = undefined;
      await loadQueue().catch(() => {});
    }, 1000);
  };
  stream.addEventListener("ready", soon);
  stream.addEventListener("page", soon);
  stream.onerror = () => {
    if (stream.readyState === EventSource.CLOSED) streamTimer = setTimeout(follow, 15000);
  };
}

async function loadQueue() {
  const q = new URLSearchParams({ queue: state.queue });
  if ($("#f-gate").value) q.set("gate", $("#f-gate").value);
  if ($("#f-profile").value) q.set("profile", $("#f-profile").value);
  const data = await api(`/v1/review/pages?${q}`);
  state.items = data.items;
  const t = data.todo;
  const n = t.red + t.yellow + t.green;
  $("#n-todo").textContent = `(${n})`;
  document.title = `${n ? `(${n}) ` : ""}Review hasil OCR`;
  renderQueue();
}

function renderQueue() {
  const focused = $("#items").contains(document.activeElement) ? document.activeElement.dataset.id : null;
  $("#items").replaceChildren(...state.items.map((it) => {
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.id = it.page_id;
    if (it.page_id === state.current) b.setAttribute("aria-current", "true");
    const t = Object.assign(document.createElement("span"), { className: "t", textContent: short(state.profiles[it.profile] ?? it.profile) });
    if (it.priority === "high") t.append(Object.assign(document.createElement("span"), { className: "prio", textContent: "prioritas" }));
    const g = Object.assign(document.createElement("span"), { className: `gate ${it.gate}` });
    g.textContent = it.status === "failed" ? "Gagal diproses" : `${GATE[it.gate]}${it.n_issues ? `, ${it.n_issues} catatan` : ""}`;
    const m = Object.assign(document.createElement("span"), {
      className: "m",
      textContent: state.queue === "todo" ? `Diunggah ${fmt(it.created_at)}`
        : `${it.review_status === "approved" ? "Disetujui" : "Foto ulang"} oleh ${it.reviewed_by}, ${fmt(it.reviewed_at)}`,
    });
    b.append(t, g, m);
    b.addEventListener("click", () => openPage(it.page_id));
    const li = document.createElement("li");
    li.append(b);
    return li;
  }));
  if (focused) $(`#items [data-id="${focused}"]`)?.focus({ preventScroll: true });
  $("#items-empty").hidden = state.items.length > 0;
}

function selectTab(queue) {
  state.queue = queue;
  $("#tab-todo").setAttribute("aria-selected", String(queue === "todo"));
  $("#tab-done").setAttribute("aria-selected", String(queue === "done"));
  loadQueue();
}
$("#tab-todo").addEventListener("click", () => selectTab("todo"));
$("#tab-done").addEventListener("click", () => selectTab("done"));
$("#f-gate").addEventListener("change", loadQueue);
$("#f-profile").addEventListener("change", loadQueue);

// One page

async function openPage(id) {
  let d;
  try {
    d = await api(`/v1/review/pages/${id}`);
  } catch (err) {
    if (err.status !== 401) message(err.message);
    return;
  }
  state.current = id;
  state.detail = d;
  location.hash = id;
  renderQueue();
  $("#placeholder").hidden = true;
  $("#viewer").hidden = false;
  $("#editor").hidden = false;
  const gone = $("#photo-gone");
  if (d.page.photo_deleted_at) {
    $("#photo").hidden = true;
    gone.textContent = `Foto sudah dihapus pada ${fmt(d.page.photo_deleted_at)} sesuai aturan retensi. Data hasil baca tetap tersimpan.`;
    gone.hidden = false;
  } else {
    $("#photo").hidden = false;
    gone.hidden = true;
    viewer.load(`/v1/review/pages/${id}/image`);
  }

  const p = d.page;
  $("#page-title").textContent = d.profile.project_name;
  $("#page-meta").textContent = [
    `Diunggah ${fmt(p.created_at)}`,
    d.model.name ? `dibaca ${d.model.name.split(" + ").map((m) => m.split("/").pop()).join(" lalu ")}` : null,
    p.latency_s ? `${Math.round(p.latency_s)} detik` : null,
  ].filter(Boolean).join(" · ");
  const st = $("#page-state");
  st.className = `state gate ${p.gate}`;
  st.textContent = p.status === "failed" ? `Gagal diproses: ${p.error ?? ""}. Isi manual dari foto.`
    : p.gate === "green" ? "Hijau: diambil sebagai sampel pemeriksaan."
    : p.gate === "yellow" ? "Kuning: cek isian yang disorot."
    : "Merah: cek seluruh halaman.";
  if (p.review_status) {
    st.textContent += ` Sudah ${p.review_status === "approved" ? "disetujui" : "diminta foto ulang"} oleh ${p.reviewed_by}, ${fmt(p.reviewed_at)}.`;
  }

  $("#ocr").hidden = !d.model.ocr_text;
  $("#ocr-text").textContent = d.model.ocr_text ?? "";
  form.render(d.profile.output_schema, d.reviewed ?? d.model.data, d.reviewed ? [] : d.issues);
  resetDecision();
  loadHistory(id);
  $("#form").scrollTop = 0;
}

async function loadHistory(id) {
  const rows = await api(`/v1/review/pages/${id}/audit`).catch(() => []);
  $("#history-list").replaceChildren(...rows.map((r) => {
    const li = document.createElement("li");
    const changed = r.detail?.changed?.length ? `, ${r.detail.changed.length} isian diubah` : "";
    li.textContent = `${fmt(r.at)}: ${r.actor} ${ACTION[r.action] ?? r.action}${changed}`;
    return li;
  }));
}

let checkTimer;
function scheduleCheck() {
  clearTimeout(checkTimer);
  checkTimer = setTimeout(async () => {
    if (!state.current) return;
    try {
      const r = await api(`/v1/review/pages/${state.current}/check`, { method: "POST", body: { data: form.value() } });
      form.setLive(r.issues);
    } catch {}
  }, 400);
}

// Decision

function resetDecision() {
  $("#decide-msg").hidden = true;
  $("#rephoto-box").hidden = true;
  $("#decide-buttons").hidden = false;
  $("#rephoto-note").value = "";
}

const sentence = (s) => (typeof s === "string" && s ? s[0].toUpperCase() + s.slice(1) : s);

function message(content, ok = false) {
  content = Array.isArray(content) ? [sentence(content[0]), ...content.slice(1)] : sentence(content);
  const box = $("#decide-msg");
  box.className = `decide-msg${ok ? " ok" : ""}`;
  box.replaceChildren(...(Array.isArray(content) ? content : [content]));
  box.hidden = false;
}

function nextPage() {
  const i = state.items.findIndex((x) => x.page_id === state.current);
  const next = state.items[i + 1] ?? state.items.find((x) => x.page_id !== state.current);
  if (next) openPage(next.page_id);
}

async function decide(decision, extra = {}) {
  const body = { decision, version: state.detail.page.version, ...extra };
  if (decision === "approve") body.data = form.value();
  const buttons = document.querySelectorAll(".decide button");
  buttons.forEach((b) => (b.disabled = true));
  try {
    await api(`/v1/review/pages/${state.current}`, { method: "POST", body });
    const done = state.current;
    await loadQueue();
    if (state.queue === "todo") {
      const next = state.items.find((x) => x.page_id !== done);
      if (next) return openPage(next.page_id);
      state.current = null;
    }
    message(decision === "approve" ? "Disetujui." : "Permintaan foto ulang tersimpan.", true);
  } catch (err) {
    if (err.status === 409 && err.body?.issues) {
      const list = document.createElement("ul");
      for (const i of err.body.issues) list.append(Object.assign(document.createElement("li"), { textContent: `${i.path}: ${i.message}` }));
      const force = Object.assign(document.createElement("button"), {
        type: "button", className: "btn danger", textContent: "Isian sudah sesuai foto, setujui",
      });
      force.addEventListener("click", () => decide("approve", { accept_issues: true }));
      message([`${err.message}. Periksa lagi, atau setujui bila isinya memang begitu di kertas:`, list, force]);
      form.setLive(err.body.issues);
    } else if (err.status === 409) {
      const reload = Object.assign(document.createElement("button"), { type: "button", className: "link", textContent: "Muat ulang halaman" });
      reload.addEventListener("click", () => openPage(state.current));
      message([err.message, " ", reload]);
    } else if (err.status === 422 && err.body?.issues) {
      form.setLive(err.body.issues);
      message(`${err.message}. Perbaiki isian yang ditandai merah.`);
    } else if (err.status !== 401) {
      message(err.message);
    }
  } finally {
    buttons.forEach((b) => (b.disabled = false));
  }
}

$("#approve").addEventListener("click", () => decide("approve"));
$("#rephoto").addEventListener("click", () => {
  $("#rephoto-box").hidden = false;
  $("#decide-buttons").hidden = true;
  $("#rephoto-note").focus();
});
$("#rephoto-cancel").addEventListener("click", resetDecision);
$("#rephoto-send").addEventListener("click", () => {
  const note = $("#rephoto-note").value.trim();
  if (!note) return message("Tulis alasannya supaya petugas tahu apa yang harus diperbaiki.");
  decide("rephoto", { note });
});
$("#next").addEventListener("click", nextPage);
$("#v-fit").addEventListener("click", () => viewer.fit());
$("#v-actual").addEventListener("click", () => viewer.actual());
$("#v-rotate").addEventListener("click", () => viewer.rotate());
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && state.current && !$("#editor").hidden) {
    e.preventDefault();
    decide("approve");
  }
});

start();
