"""Read invoices with the real model and the "Invoice" type of the dashboard, and count the fields that are right.

    uv run python scripts/eval_invoice.py            # -> runs/invoice-<time>.json
    uv run python scripts/eval_invoice.py --only tiruan

Needs the model server, not the database. Labels are in dataset/training/invoice-label.json, next to the photos in
dataset/training/invoice/, in invoice-asli-label.json for dataset/training/invoice-asli/, and the labelled receipts in dataset/receipts/ (none is committed). Three made-up invoices in rupiah are drawn first, because those
photos have none: computer text without a camera is easier than a real photo, so they are counted apart.
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.adapters.vlm import VLMClient  # noqa: E402
from app.domain.document_type import merge, to_profile  # noqa: E402
from app.services.pipeline import process_page  # noqa: E402

DATA = ROOT / "dataset" / "training"
FONT = "/System/Library/Fonts/Supplemental/Arial{}.ttf"
HEAD = ("nomor_invoice", "tanggal", "jatuh_tempo", "penjual", "pembeli", "subtotal", "diskon", "dpp", "ppn", "total")
ROWS = ("nama_barang", "jumlah", "satuan", "harga_satuan", "total_baris")
NAMES = ("penjual", "pembeli", "nama_barang")  # right when nearly the same: a photo cuts names off


def f(label: str, kind: str = "teks", required: bool = False) -> dict:
    key = re.sub(r"\W+", "_", label.lower())
    return {"key": key, "label": label, "type": kind, "required": required}


# Same as INVOICE in web/dashboard/src/lib/doctype.ts, what an admin gets with "Mulai dari contoh".
INVOICE = {
    "title": "Invoice", "writing": "cetak", "hint": (
        "Halaman berisi invoice dari penjual. Tabel hanya memuat barang atau jasa yang dibeli; "
        "subtotal, diskon, pajak, total, dan pembayaran bukan baris tabel. Jumlah adalah banyaknya barang (qty). "
        "Harga satuan adalah harga untuk satu barang. Total baris adalah jumlah dikali harga satuan. "
        "Harga sudah termasuk PPN. Subtotal adalah jumlah semua total baris sebelum diskon. "
        "DPP adalah total sebelum pajak, dan PPN adalah nominal pajaknya. "
        "Tulis nominal hanya angkanya, tanpa kode atau huruf di belakangnya."),
    "head": [f("Nomor invoice", required=True), f("Tanggal", "tanggal", True), f("Jatuh tempo", "tanggal"),
             f("Penjual", required=True), f("Pembeli"), f("Subtotal", "uang"), f("Diskon", "uang"), f("DPP", "uang"),
             f("PPN", "uang"), f("Total", "uang", True)],
    "rows": [f("Nama barang", required=True), f("Jumlah", "angka", True), f("Satuan"), f("Harga satuan", "uang", True),
             f("Total baris", "uang", True)],
    "checks": [{"kind": "kali", "a": "jumlah", "b": "harga_satuan", "c": "total_baris"},
               {"kind": "jumlah", "a": "total_baris", "c": "subtotal"},
               {"kind": "total", "a": "subtotal", "b": "diskon", "c": "total"},
               {"kind": "total", "a": "dpp", "d": "ppn", "c": "total"}]}

# (file, how amounts and dates are written, head, rows). Every name here is made up. Prices include PPN.
MADE_UP = [
    ("tiruan-1", lambda n: f"Rp {n:,}".replace(",", "."), "12 Januari 2027", "26 Januari 2027",
     ("INV/2027/01/0087", "2027-01-12", "2027-01-26", "CV Contoh Sejahtera", "PT Pembeli Contoh", 9650000, 150000, 8558559, 941441, 9500000),
     [("Kertas HVS A4 80 gram", 100, "rim", 55000, 5500000), ("Tinta printer hitam", 40, "botol", 85000, 3400000),
      ("Map plastik", 250, "buah", 3000, 750000)]),
    ("tiruan-2", lambda n: f"{n:,}".replace(",", ".") + ",00", "05/11/2026", "05/12/2026",
     ("0457-XI-26", "2026-11-05", "2026-12-05", "UD Tiruan Makmur", "Koperasi Contoh Bersama", 38475000, 975000, 33783784, 3716216, 37500000),
     [("Semen 50 kg", 150, "sak", 68500, 10275000), ("Besi beton 10 mm", 200, "batang", 81000, 16200000),
      ("Cat tembok putih 25 kg", 12, "pail", 1000000, 12000000)]),
    ("tiruan-3", lambda n: f"{n:,}".replace(",", "."), "28-12-2026", "",
     ("TC-000912", "2026-12-28", None, "Toko Contoh Elektronik", "Budi Contoh", 21505500, None, None, None, 21505500),
     [("Laptop 14 inci", 1, "unit", 12750000, 12750000), ("Monitor 24 inci", 2, "unit", 1899000, 3798000),
      ("Keyboard", 3, "unit", 275000, 825000), ("Mouse nirkabel", 5, "unit", 149500, 747500),
      ("Kabel HDMI 2 m", 10, "buah", 45000, 450000), ("Printer laser", 1, "unit", 2450000, 2450000),
      ("Stopkontak 5 lubang", 5, "buah", 97000, 485000)]),
]


def draw(out: Path, written, date: str, due: str, head: tuple, rows: list) -> None:
    page = Image.new("RGB", (1240, 1754), "#fbfaf6")
    d = ImageDraw.Draw(page)
    font, bold, big = (ImageFont.truetype(FONT.format(kind), size) for kind, size in (("", 26), (" Bold", 26), (" Bold", 44)))
    h = dict(zip(HEAD, head))
    d.text((90, 90), h["penjual"], font=bold, fill="#222")
    d.text((90, 126), "Jl. Contoh No. 1, Kota Contoh", font=font, fill="#222")
    d.text((1150, 90), "INVOICE", font=big, fill="#222", anchor="ra")
    lines = [("No. Invoice", h["nomor_invoice"]), ("Tanggal", date), ("Jatuh tempo", due), ("Kepada", h["pembeli"])]
    y = 230
    for name, value in lines:
        if value:
            d.text((90, y), name, font=font, fill="#222")
            d.text((290, y), f": {value}", font=font, fill="#222")
            y += 42
    y += 40
    columns = [("No", 90, "la"), ("Nama barang", 150, "la"), ("Jumlah", 650, "ra"), ("Satuan", 680, "la"),
               ("Harga satuan", 950, "ra"), ("Total", 1150, "ra")]
    table = [(str(i), r[0], str(r[1]), r[2], written(r[3]), written(r[4])) for i, r in enumerate(rows, 1)]
    for n, row in enumerate([tuple(c[0] for c in columns), *table]):
        for (_, x, anchor), text in zip(columns, row):
            d.text((x, y), text, font=font if n else bold, fill="#222", anchor=anchor)
        d.line((90, y + 40, 1150, y + 40), fill="#888", width=2)
        y += 54
    y += 20
    for name, amount in (("Subtotal", h["subtotal"]), ("Diskon", h["diskon"]), ("Total", h["total"]), ("DPP", h["dpp"]),
                         ("Termasuk PPN 11%", h["ppn"])):
        if amount is not None:
            d.text((700, y), name, font=bold if name == "Total" else font, fill="#222")
            d.text((1150, y), written(amount), font=bold if name == "Total" else font, fill="#222", anchor="ra")
            y += 44
    page.rotate(1.2, fillcolor="#777", expand=True, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.8)).save(out, quality=70)


def made_up() -> list[dict]:
    folder = DATA / "invoice-tiruan"
    folder.mkdir(parents=True, exist_ok=True)
    items = []
    for name, written, date, due, head, rows in MADE_UP:
        assert all(r[1] * r[3] == r[4] for r in rows) and sum(r[4] for r in rows) == head[5]
        assert head[5] - (head[6] or 0) == head[9]
        assert head[8] is None or head[8] == round(head[9] * 11 / 111) == head[9] - head[7]
        draw(folder / f"{name}.jpg", written, date, due, head, rows)
        items.append({"id": name, "group": "tiruan", "image": str(folder / f"{name}.jpg"), "head": dict(zip(HEAD, head)),
                      "rows": [dict(zip(ROWS, r)) for r in rows]})
    return items


def photos() -> list[dict]:
    labels = json.loads((DATA / "invoice-label.json").read_text(encoding="utf-8"))
    return [x | {"group": "foto", "image": str(DATA / "invoice" / f"{x['id']}.jpg")} for x in labels]


def real() -> list[dict]:
    """The owner's own receipts. The id is the file name."""
    labels = json.loads((DATA / "invoice-asli-label.json").read_text(encoding="utf-8"))
    return [x | {"group": "asli", "image": str(DATA / "invoice-asli" / x["id"])} for x in labels]


def receipts() -> list[dict]:
    """Shop receipts labelled by others. Only the shop, the total and the amount of each item can be compared."""
    folder, items = ROOT / "dataset" / "receipts", []
    for image in ElementTree.parse(folder / "annotations.xml").getroot().iter("image"):
        found = {}
        for box in image.iter("box"):
            found.setdefault(box.get("label"), []).append(box.findtext("attribute") or "")
        amounts = [re.findall(r"-?\d+\.\d\d\b", text) for text in found.get("item", [])]
        total = re.findall(r"\d+\.\d\d\b", " ".join(found.get("total", [])))
        if total and all(amounts):  # skips the one in rupiah and the one without a total
            items.append({"id": image.get("name"), "group": "struk", "image": str(folder / image.get("name")),
                          "head": {"penjual": found["shop"][0], "total": float(total[-1])},
                          "rows": [{"nama_barang": re.split(r"\s\d", text)[0], "total_baris": float(a[-1])}
                                   for text, a in zip(found["item"], amounts)]})
    return items


def plain(text) -> str:
    return re.sub(r"[\W_]+", "", str(text or "")).casefold()


def right(key: str, want, got) -> bool:
    """`want` may be a list: any of them is right."""
    if isinstance(want, list):
        return any(right(key, w, got) for w in want)
    if want is None or got is None:
        return want == got
    if isinstance(want, (int, float)):
        return isinstance(got, (int, float)) and abs(want - got) < 0.005
    a, b = plain(want), plain(got)
    return a == b or key in NAMES and bool(b) and (a in b or fuzz.ratio(a, b) >= 90)


def score(item: dict, envelope: dict) -> list[dict]:
    """Every labelled field: {"field", "want", "got", "ok"}. A field that is not in the label is not counted."""
    got_head, left = envelope.get("header_context") or {}, list(envelope.get("extracted_records") or [])
    out = [{"field": k, "want": v, "got": got_head.get(k), "ok": right(k, v, got_head.get(k))} for k, v in item["head"].items()]
    for i, want in enumerate(item["rows"]):
        # Compared with the row whose name is nearest, so one missed row does not spoil the ones after it.
        name = want["nama_barang"][0] if isinstance(want["nama_barang"], list) else want["nama_barang"]
        best = max(left, key=lambda r: (fuzz.ratio(plain(name), plain(r.get("nama_barang"))),
                                        right("", want["total_baris"], r.get("total_baris"))), default={})
        if best:
            left.remove(best)
        out += [{"field": k, "row": i + 1, "want": v, "got": best.get(k), "ok": right(k, v, best.get(k))} for k, v in want.items()]
    return out


GROUPS = {"asli": real, "foto": photos, "struk": receipts, "tiruan": made_up}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=GROUPS)
    ap.add_argument("--hint", help="use this instead of the default instructions for the model")
    args = ap.parse_args()
    definition = INVOICE | ({"hint": args.hint} if args.hint else {})
    profile = to_profile("invoice", 1, merge(None, definition, name="invoice", version=1))
    items = [x for group, load in GROUPS.items() if args.only in (None, group) for x in load()]
    done = []
    for item in items:
        envelope = process_page(item["image"], profile, make_reader=VLMClient)
        fields, meta = score(item, envelope), envelope["document_metadata"]
        done.append({"id": item["id"], "group": item["group"], "gate": meta["review_gate"], "reasons": meta["review_reasons"],
                     "latency_s": envelope["quality"]["latency_s"], "rows": [len(item["rows"]), len(envelope.get("extracted_records") or [])],
                     "fields": fields, "answer": {k: envelope.get(k) for k in ("header_context", "extracted_records")}})
        r = done[-1]
        print(f"{r['id']}: {sum(x['ok'] for x in fields)}/{len(fields)} benar, {r['gate']}, baris {r['rows'][1]}/{r['rows'][0]}, "
              f"{r['latency_s']:.0f} detik", flush=True)
        for x in fields:
            if not x["ok"]:
                print(f"    {x['field']}{' baris %d' % x['row'] if 'row' in x else ''}: harus {x['want']!r}, terbaca {x['got']!r}")
        for reason in r["reasons"]:
            print(f"    ! {reason}")
    for group in GROUPS:
        mine = [x for r in done if r["group"] == group for x in r["fields"]]
        for key in (*HEAD, *ROWS) if mine else ():
            ok = [x["ok"] for x in mine if x["field"] == key]
            if ok:
                print(f"{group:7} {key:14} {sum(ok):3}/{len(ok)}")
        if mine:
            print(f"{group:7} {'baris tepat':14} {sum(r['rows'][0] == r['rows'][1] for r in done if r['group'] == group):3}/{sum(r['group'] == group for r in done)}")
            print(f"{group:7} {'semua':14} {sum(x['ok'] for x in mine):3}/{len(mine)}")
    out = ROOT / "runs" / f"invoice-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    print("hasil lengkap:", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
