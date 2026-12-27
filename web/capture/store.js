// IndexedDB: page records, photo blobs (kept apart so listing pages never loads photos) and settings.

const DB_NAME = "ocr-capture";
let dbPromise;

function open() {
  dbPromise ??= new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      db.createObjectStore("pages", { keyPath: "id" });
      db.createObjectStore("blobs");
      db.createObjectStore("kv");
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  return dbPromise;
}

async function run(store, mode, fn) {
  const db = await open();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(store, mode);
    const req = fn(tx.objectStore(store));
    tx.oncomplete = () => resolve(req?.result);
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error);
  });
}

export const pages = {
  all: () => run("pages", "readonly", (s) => s.getAll()),
  get: (id) => run("pages", "readonly", (s) => s.get(id)),
  put: (page) => run("pages", "readwrite", (s) => s.put(page)),
  delete: (id) => run("pages", "readwrite", (s) => s.delete(id)),
  async update(id, changes) {
    const page = await pages.get(id);
    if (!page) return null;
    Object.assign(page, changes);
    await pages.put(page);
    return page;
  },
};

export const blobs = {
  get: (id) => run("blobs", "readonly", (s) => s.get(id)),
  put: (id, blob) => run("blobs", "readwrite", (s) => s.put(blob, id)),
  delete: (id) => run("blobs", "readwrite", (s) => s.delete(id)),
};

export const settings = {
  get: (key) => run("kv", "readonly", (s) => s.get(key)),
  set: (key, value) => run("kv", "readwrite", (s) => s.put(value, key)),
};

// Saves the photo and its record in one transaction, so a crash never leaves a record without a photo.
export async function addPage(page, blob) {
  const db = await open();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(["pages", "blobs"], "readwrite");
    tx.objectStore("blobs").put(blob, page.id);
    tx.objectStore("pages").put(page);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}
