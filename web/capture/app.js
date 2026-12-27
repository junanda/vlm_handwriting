import { prepare } from "./image.js";
import { addPage, blobs, pages, settings } from "./store.js";
import { Sync } from "./upload.js";

const $ = (sel) => document.querySelector(sel);
const KEEP_HISTORY_MS = 7 * 24 * 3600 * 1000;
const UNSENT = new Set(["pending", "uploading"]);

const sync = new Sync({ getToken: () => settings.get("token") });
const thumbUrls = new Map();
const timeFmt = new Intl.DateTimeFormat("id-ID", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const clockFmt = new Intl.DateTimeFormat("id-ID", { hour: "2-digit", minute: "2-digit" });
let notice = null;

function newId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  // randomUUID needs HTTPS; getRandomValues does not.
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

function authHeaders(token) {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function showNotice(text) {
  notice = text;
  $("#notice").textContent = text ?? "";
  $("#notice").hidden = !text;
}

// Profiles are cached so the app can still take photos when it opens without signal.
async function loadProfiles() {
  let list = (await settings.get("profiles")) || [];
  if (navigator.onLine) {
    try {
      const res = await fetch("/v1/profiles", { headers: authHeaders(await settings.get("token")), cache: "no-store" });
      if (res.status === 401) showNotice("Server menolak token. Buka Pengaturan perangkat di bawah dan isi token akses.");
      else if (res.ok) {
        list = await res.json();
        await settings.set("profiles", list);
        if (notice?.startsWith("Server menolak token")) showNotice(null);
      }
    } catch {}
  }
  const select = $("#profile");
  const chosen = select.value || (await settings.get("profile"));
  select.replaceChildren();
  if (!list.length) {
    select.append(new Option("Belum ada daftar. Buka sekali saat ada sinyal.", ""));
  } else {
    select.append(new Option("Pilih jenis buku", ""));
    for (const p of list) select.append(new Option(p.project_name, p.name));
    if (list.some((p) => p.name === chosen)) select.value = chosen;
  }
  updateButtons();
}

function updateButtons() {
  const ready = Boolean($("#profile").value);
  $("#shoot").disabled = !ready;
  $("#pick").disabled = !ready;
}

async function savePhotos(files) {
  const select = $("#profile");
  const profile = select.value;
  const profileName = select.selectedOptions[0]?.textContent ?? profile;
  if (!profile || !files.length) return;
  $("#busy").hidden = false;
  try {
    navigator.storage?.persist?.().then(renderFacts);
    for (const file of files) {
      const { blob, thumb } = await prepare(file);
      const id = newId();
      await addPage({
        id, profile, profileName, createdAt: Date.now(), size: blob.size, thumb,
        state: "pending", attempts: 0, nextTry: 0,
      }, blob);
    }
  } catch (e) {
    showNotice(`Foto tidak bisa disimpan di perangkat: ${e.message}. Coba kosongkan ruang penyimpanan.`);
  } finally {
    $("#busy").hidden = true;
  }
  await render();
  sync.run();
}

function statusOf(page) {
  const progress = sync.progress.get(page.id);
  if (page.state === "uploading" && progress !== undefined) {
    return { text: `Mengirim ${Math.round(progress * 100)}%`, cls: "wait", progress };
  }
  if (UNSENT.has(page.state)) {
    if (page.nextTry > Date.now()) {
      return { text: `Belum terkirim. Dicoba lagi pukul ${clockFmt.format(page.nextTry)}`, cls: "wait" };
    }
    return { text: "Belum terkirim", cls: "wait" };
  }
  if (page.state === "rejected") {
    return { text: `Ditolak server: ${page.error}. Foto ulang halaman ini.`, cls: "red" };
  }
  const s = page.server;
  if (!s) return { text: "Terkirim", cls: "" };
  if (s.review_status === "rephoto") return { text: `Validator minta foto ulang: ${s.review_note}`, cls: "red" };
  if (s.review_status === "approved") return { text: "Sudah dicek validator", cls: "green" };
  if (s.status === "queued") return { text: "Terkirim, menunggu giliran dibaca", cls: "" };
  if (s.status === "processing") return { text: "Sedang dibaca server", cls: "" };
  if (s.status === "failed") return { text: "Gagal dibaca, akan dicek validator", cls: "red" };
  if (s.gate === "green") return { text: "Selesai", cls: "green" };
  if (s.gate === "yellow") return { text: "Selesai, perlu dicek validator", cls: "yellow" };
  return { text: "Perlu dicek ulang oleh validator", cls: "red" };
}

function thumbFor(page) {
  if (!page.thumb) return null;
  if (!thumbUrls.has(page.id)) thumbUrls.set(page.id, URL.createObjectURL(page.thumb));
  return thumbUrls.get(page.id);
}

function pageItem(page) {
  const li = document.createElement("li");
  li.className = "page";
  const url = thumbFor(page);
  const img = document.createElement(url ? "img" : "div");
  img.className = "thumb";
  if (url) {
    img.src = url;
    img.alt = "";
  }
  const body = document.createElement("div");
  const name = Object.assign(document.createElement("p"), { className: "name", textContent: page.profileName });
  const kb = Math.round(page.size / 1024);
  const meta = Object.assign(document.createElement("p"), {
    className: "meta",
    textContent: `${timeFmt.format(page.createdAt)} · ${kb} KB${page.duplicate ? " · foto ini sudah pernah dikirim" : ""}`,
  });
  const st = statusOf(page);
  const status = Object.assign(document.createElement("p"), { className: `status ${st.cls}`, textContent: st.text });
  body.append(name, meta, status);
  if (st.progress !== undefined) {
    body.append(Object.assign(document.createElement("progress"), { max: 1, value: st.progress }));
  }
  li.append(img, body);
  if (page.state === "rejected") {
    const del = Object.assign(document.createElement("button"), {
      className: "btn remove", type: "button", textContent: "Hapus",
    });
    del.setAttribute("aria-label", `Hapus halaman ${page.profileName} ${timeFmt.format(page.createdAt)}`);
    del.addEventListener("click", () => removePage(page.id));
    li.append(del);
  }
  return li;
}

async function removePage(id) {
  await blobs.delete(id);
  await pages.delete(id);
  URL.revokeObjectURL(thumbUrls.get(id));
  thumbUrls.delete(id);
  render();
}

function syncNote(unsent) {
  const s = sync.state;
  if (s.kind === "auth") return "Server menolak token. Isi token akses di Pengaturan perangkat.";
  if (!unsent) return "Semua foto sudah ada di server.";
  if (!navigator.onLine || s.kind === "offline") return "Tidak ada jaringan. Foto terkirim otomatis saat sinyal kembali, selama aplikasi ini terbuka.";
  if (s.kind === "sending") return `Mengirim halaman ${s.index} dari ${s.total}.`;
  if (s.kind === "waiting" && s.until > Date.now()) return `Server belum bisa dihubungi. Dicoba lagi pukul ${clockFmt.format(s.until)}.`;
  return "Menunggu giliran kirim.";
}

let rendering = null;
async function render() {
  if (rendering) return rendering;
  rendering = (async () => {
    const all = (await pages.all()).sort((a, b) => b.createdAt - a.createdAt);
    const unsent = all.filter((p) => UNSENT.has(p.state)).length;
    $("#unsent").textContent = unsent;
    $(".outbox").classList.toggle("clear", unsent === 0);
    $("#sync-note").textContent = syncNote(unsent);
    $("#list").replaceChildren(...all.map(pageItem));
    $("#empty").hidden = all.length > 0;
    const net = $("#net");
    net.textContent = navigator.onLine ? "Ada jaringan" : "Tidak ada jaringan";
    net.classList.toggle("off", !navigator.onLine);
    const ids = new Set(all.map((p) => p.id));
    for (const [id, url] of thumbUrls) {
      if (!ids.has(id)) {
        URL.revokeObjectURL(url);
        thumbUrls.delete(id);
      }
    }
  })();
  try {
    await rendering;
  } finally {
    rendering = null;
  }
}

async function renderFacts() {
  const persisted = await navigator.storage?.persisted?.();
  $("#persisted").textContent = persisted ? "Ya" : "Belum. Foto yang belum terkirim bisa dihapus browser saat ruang penuh.";
  $("#offline-ready").textContent = navigator.serviceWorker?.controller
    ? "Ya"
    : window.isSecureContext ? "Belum. Buka ulang aplikasi sekali saat ada sinyal." : "Tidak. Server harus memakai HTTPS.";
  const est = await navigator.storage?.estimate?.();
  $("#usage").textContent = est ? `${(est.usage / 1048576).toFixed(1)} MB` : "-";
}

async function pruneHistory() {
  const cutoff = Date.now() - KEEP_HISTORY_MS;
  for (const p of await pages.all()) {
    const final = p.state === "sent" && ["done", "failed"].includes(p.server?.status);
    if ((final || p.state === "rejected") && p.createdAt < cutoff) await removePage(p.id);
  }
}

async function clearFinished() {
  for (const p of await pages.all()) {
    if (p.state === "sent" && ["done", "failed"].includes(p.server?.status)) await removePage(p.id);
  }
}

function isIOS() {
  return /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

async function init() {
  const standalone = navigator.standalone || matchMedia("(display-mode: standalone)").matches;
  $("#ios-hint").hidden = !(isIOS() && !standalone);
  $("#token").value = (await settings.get("token")) || "";

  $("#profile").addEventListener("change", (e) => {
    settings.set("profile", e.target.value);
    updateButtons();
  });
  $("#shoot").addEventListener("click", () => $("#shoot-input").click());
  $("#pick").addEventListener("click", () => $("#pick-input").click());
  for (const input of [$("#shoot-input"), $("#pick-input")]) {
    input.addEventListener("change", async () => {
      const files = [...input.files];
      input.value = "";
      await savePhotos(files);
    });
  }
  $("#token-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    await settings.set("token", $("#token").value.trim());
    showNotice(null);
    await loadProfiles();
    sync.run({ forceStatus: true });
  });
  $("#clear").addEventListener("click", async () => {
    await clearFinished();
    render();
  });

  sync.addEventListener("change", render);
  window.addEventListener("online", () => {
    render();
    loadProfiles();
    sync.run({ forceStatus: true });
  });
  window.addEventListener("offline", render);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") sync.run({ forceStatus: true });
  });
  setInterval(() => {
    if (document.visibilityState === "visible") sync.run();
  }, 15_000);

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("sw.js").then(() => navigator.serviceWorker.ready).then(renderFacts).catch(() => {});
  }
  await pruneHistory();
  await render();
  renderFacts();
  await loadProfiles();
  sync.run({ forceStatus: true });
}

init();
