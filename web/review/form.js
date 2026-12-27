// Editable form built from a project's JSON Schema. Every field carries its data path
// (header_context.tanggal, extracted_records[2].jam) so validation issues can be shown on it.

const DOUBT = /ragu|tidak terbaca|berbeda|keyakinan/i;
const el = (tag, props = {}, ...kids) => {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...kids.filter((k) => k != null));
  return n;
};

export const label = (key) => (key.charAt(0).toUpperCase() + key.slice(1)).replaceAll("_", " ");
const types = (s) => [].concat(s?.type ?? []);
const kindOf = (issue) => issue.kind ?? (DOUBT.test(issue.message) ? "doubt" : "rule");

function getAt(obj, path) {
  return path.split(/\.|\[|\]/).filter(Boolean).reduce((o, k) => (o == null ? undefined : o[k]), obj);
}

function setAt(obj, path, value) {
  const keys = path.split(/\.|\[|\]/).filter(Boolean);
  const last = keys.pop();
  const parent = keys.reduce((o, k) => o[k], obj);
  parent[last] = value;
}

function parse(raw, schema) {
  const t = types(schema);
  if (t.includes("array")) {
    const items = raw.split("\n").map((x) => x.trim()).filter(Boolean);
    return items;
  }
  const v = raw.trim();
  if (v === "") return t.includes("null") ? null : "";
  if (t.includes("boolean")) return v === "true";
  if (t.includes("number") || t.includes("integer")) {
    const n = Number(v.replace(",", "."));
    if (Number.isFinite(n) && (!t.includes("integer") || t.includes("number") || Number.isInteger(n))) return n;
    return v; // left as text: the schema check reports it
  }
  return raw;
}

function format(value, schema) {
  if (value == null) return "";
  if (Array.isArray(value)) return value.join("\n");
  return String(value);
}

function grow(t) {
  t.style.height = "auto";
  t.style.height = `${t.scrollHeight + 2}px`;
}

export class SchemaForm {
  constructor(root, onChange) {
    this.root = root;
    this.onChange = onChange;
    this.original = [];
    this.live = [];
    this.touched = new Set();
    this.rowsChanged = false;
  }

  render(schema, data, originalIssues) {
    this.schema = schema;
    this.data = structuredClone(data);
    this.original = originalIssues.map((i) => ({ ...i, kind: kindOf(i) }));
    this.live = [];
    this.touched = new Set();
    this.rowsChanged = false;
    this.draw();
  }

  value() {
    return structuredClone(this.data);
  }

  setLive(issues) {
    this.live = issues;
    this.paintIssues();
  }

  draw() {
    const props = this.schema.properties;
    const head = el("section", { className: "block" }, el("h3", { textContent: "Kepala halaman" }));
    const grid = el("div", { className: "grid" });
    grid.append(this.field("document_type", props.document_type, "Jenis dokumen"));
    grid.append(this.field("page_number_detected", props.page_number_detected, "Nomor halaman"));
    for (const [k, s] of Object.entries(props.header_context?.properties ?? {})) {
      grid.append(this.field(`header_context.${k}`, s, label(k)));
    }
    head.append(grid);

    const recSchema = props.extracted_records.items;
    const rows = el("section", { className: "block" },
      el("h3", { textContent: `Baris catatan (${this.data.extracted_records.length})` }));
    this.data.extracted_records.forEach((rec, i) => {
      const box = el("div", { className: "record" });
      const remove = el("button", { type: "button", className: "link", textContent: "Hapus baris" });
      remove.setAttribute("aria-label", `Hapus baris ${i + 1}`);
      remove.addEventListener("click", () => this.removeRow(i));
      box.append(el("div", { className: "record-head" }, el("h4", { textContent: `Baris ${i + 1}` }), remove));
      const g = el("div", { className: "grid" });
      for (const [k, s] of Object.entries(recSchema.properties)) {
        if (k === "field_flags") continue;
        g.append(this.field(`extracted_records[${i}].${k}`, s, label(k)));
      }
      box.append(g);
      rows.append(box);
    });
    const add = el("button", { type: "button", className: "btn", textContent: "Tambah baris" });
    add.addEventListener("click", () => this.addRow(recSchema));
    rows.append(add);

    this.general = el("ul", { className: "general" });
    this.root.replaceChildren(this.general, head, rows);
    this.root.querySelectorAll("textarea").forEach(grow);
    this.paintIssues();
  }

  field(path, schema, text) {
    const id = `f-${path.replace(/[^\w]/g, "_")}`;
    const value = getAt(this.data, path);
    const t = types(schema);
    let input;
    if (schema.enum || t.includes("boolean")) {
      input = el("select", { id });
      const options = schema.enum ?? ["true", "false"];
      if (t.includes("null") || !schema.enum) input.append(new Option("(kosong)", ""));
      for (const o of options) input.append(new Option(o === "true" ? "Ya" : o === "false" ? "Tidak" : o, o));
      input.value = value == null ? "" : String(value);
    } else if (t.includes("string") || t.includes("array")) {
      input = el("textarea", { id, rows: 1, value: format(value, schema), spellcheck: false });
      input.addEventListener("input", () => grow(input));
    } else {
      input = el("input", { id, value: format(value, schema), inputMode: "decimal", autocomplete: "off" });
    }
    input.dataset.path = path;
    if (schema.description) input.placeholder = schema.description;
    if (t.includes("array")) input.placeholder = "satu nama per baris";
    input.addEventListener(input.tagName === "SELECT" ? "change" : "input", () => {
      setAt(this.data, path, parse(input.value, schema));
      this.touched.add(path);
      this.paintIssues();
      this.onChange();
    });
    const wide = t.includes("array") || (typeof value === "string" && value.length > 32);
    return el("div", { className: "field" + (wide ? " wide" : "") },
      el("label", { htmlFor: id, textContent: text }), input);
  }

  addRow(recSchema) {
    const row = {};
    for (const [k, s] of Object.entries(recSchema.properties)) row[k] = k === "field_flags" ? [] : types(s).includes("array") ? [] : null;
    this.data.extracted_records.push(row);
    this.rowsChanged = true;
    this.draw();
    this.onChange();
    this.root.querySelector(".record:last-of-type textarea, .record:last-of-type input")?.focus();
  }

  removeRow(i) {
    this.data.extracted_records.splice(i, 1);
    this.rowsChanged = true;
    this.draw();
    this.onChange();
  }

  // Models sometimes flag a field by its printed label ("Paraf", "TL") instead of its key.
  findInput(path) {
    const exact = this.root.querySelector(`#f-${path.replace(/[^\w]/g, "_")}`);
    if (exact) return exact;
    const m = path.match(/^(.*\.)([^.]+)$/);
    if (!m) return null;
    const want = m[2].toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
    if (!want) return null;
    const prefix = `f-${m[1].replace(/[^\w]/g, "_")}`;
    const fields = [...this.root.querySelectorAll(`[id^="${prefix}"]`)];
    return fields.find((f) => f.id === prefix + want)
      ?? fields.find((f) => f.id.slice(prefix.length).startsWith(want)) ?? null;
  }

  // Model markers stay until the reviewer edits that field; live rule checks always show.
  paintIssues() {
    for (const f of this.root.querySelectorAll(".field")) {
      f.classList.remove("issue-yellow", "issue-red");
      f.querySelectorAll(".why").forEach((n) => n.remove());
    }
    const shown = [];
    for (const i of this.original) {
      const at = this.findInput(i.path)?.dataset.path ?? i.path;
      if (this.touched.has(at)) continue;
      if (this.rowsChanged && i.path.startsWith("extracted_records")) continue;
      shown.push({ ...i, from: "model" });
    }
    for (const i of this.live) if (i.kind !== "doubt") shown.push({ ...i, from: "check" });

    const general = [];
    for (const i of shown) {
      const input = this.findInput(i.path);
      if (!input) {
        general.push(i);
        continue;
      }
      const f = input.closest(".field");
      f.classList.add(i.kind === "doubt" ? "issue-yellow" : "issue-red");
      f.append(el("p", { className: "why", textContent: i.message }));
    }
    this.general.replaceChildren(...general.map((i) =>
      el("li", { className: i.kind === "doubt" ? "issue-yellow" : "issue-red", textContent: `${i.path}: ${i.message}` })));
    this.general.hidden = general.length === 0;
    return shown;
  }
}
