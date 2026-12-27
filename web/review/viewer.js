// Photo viewer: wheel or buttons to zoom, drag to pan, rotate in 90° steps.

export class Viewer {
  constructor(stage, img) {
    this.stage = stage;
    this.img = img;
    this.scale = 1;
    this.x = 0;
    this.y = 0;
    this.rot = 0;
    img.addEventListener("load", () => this.fit());
    stage.addEventListener("wheel", (e) => {
      e.preventDefault();
      this.zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX, e.clientY);
    }, { passive: false });
    stage.addEventListener("dblclick", (e) => this.zoomAt(2, e.clientX, e.clientY));
    let drag = null;
    stage.addEventListener("pointerdown", (e) => {
      drag = { x: e.clientX - this.x, y: e.clientY - this.y };
      stage.setPointerCapture(e.pointerId);
      stage.classList.add("dragging");
    });
    stage.addEventListener("pointermove", (e) => {
      if (!drag) return;
      this.x = e.clientX - drag.x;
      this.y = e.clientY - drag.y;
      this.apply();
    });
    const end = () => {
      drag = null;
      stage.classList.remove("dragging");
    };
    stage.addEventListener("pointerup", end);
    stage.addEventListener("pointercancel", end);
    new ResizeObserver(() => this.img.naturalWidth && this.fit()).observe(stage);
  }

  load(url) {
    this.rot = 0;
    this.img.src = url;
  }

  size() {
    const turned = this.rot % 180 !== 0;
    const w = this.img.naturalWidth;
    const h = this.img.naturalHeight;
    return turned ? [h, w] : [w, h];
  }

  fit() {
    const [w, h] = this.size();
    if (!w) return;
    const box = this.stage.getBoundingClientRect();
    this.scale = Math.min(box.width / w, box.height / h) * 0.98;
    this.x = (box.width - w * this.scale) / 2;
    this.y = (box.height - h * this.scale) / 2;
    this.apply();
  }

  actual() {
    const box = this.stage.getBoundingClientRect();
    this.zoomAt(1 / this.scale, box.left + box.width / 2, box.top + box.height / 2);
  }

  rotate() {
    this.rot = (this.rot + 90) % 360;
    this.fit();
  }

  zoomAt(factor, cx, cy) {
    const next = Math.min(8, Math.max(0.05, this.scale * factor));
    const box = this.stage.getBoundingClientRect();
    const px = cx - box.left;
    const py = cy - box.top;
    const k = next / this.scale;
    this.x = px - (px - this.x) * k;
    this.y = py - (py - this.y) * k;
    this.scale = next;
    this.apply();
  }

  apply() {
    const [w, h] = this.size();
    const nw = this.img.naturalWidth;
    const nh = this.img.naturalHeight;
    // Rotate around the image centre, then place the rotated box at (x, y).
    this.img.style.transform =
      `translate(${this.x}px, ${this.y}px) scale(${this.scale}) ` +
      `translate(${w / 2}px, ${h / 2}px) rotate(${this.rot}deg) translate(${-nw / 2}px, ${-nh / 2}px)`;
  }
}
