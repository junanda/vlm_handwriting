// Shrinks a camera photo before it is stored (brief D.3: 3-5 MB down to a few hundred KB).

const MAX_SIDE = 2000;
const QUALITY = 0.85;
const THUMB_SIDE = 240;

function canvas(w, h) {
  if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(w, h);
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  return c;
}

async function encode(bitmap, maxSide, quality) {
  const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
  const w = Math.round(bitmap.width * scale);
  const h = Math.round(bitmap.height * scale);
  const c = canvas(w, h);
  c.getContext("2d").drawImage(bitmap, 0, 0, w, h);
  if (c.convertToBlob) return c.convertToBlob({ type: "image/jpeg", quality });
  return new Promise((resolve) => c.toBlob(resolve, "image/jpeg", quality));
}

// Returns { blob, thumb }. A file the browser cannot decode is kept as is; the server decides.
export async function prepare(file) {
  let bitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    return { blob: file, thumb: null };
  }
  try {
    const small = Math.max(bitmap.width, bitmap.height) <= MAX_SIDE;
    let blob = await encode(bitmap, MAX_SIDE, QUALITY);
    if (small && file.type === "image/jpeg" && file.size <= blob.size) blob = file;
    const thumb = await encode(bitmap, THUMB_SIDE, 0.7);
    return { blob, thumb };
  } finally {
    bitmap.close();
  }
}
