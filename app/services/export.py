"""Download the data of many pages as one file (PRD D4). Corrected data where a validator approved the page, otherwise
what the model read; every row says which. Who exported what is audited, without the values.

CSV is for a spreadsheet with Indonesian settings: semicolons, decimal commas, UTF-8 with BOM, one line per written
row. JSON is for programs and keeps the data as stored.
"""

import asyncio
import csv
import io
import json
import re
from dataclasses import dataclass
from datetime import datetime

from ..adapters.db import audit, document_types, pages
from ..domain.document_type import label_of
from .review import model_data

MAX_PAGES = 5000
GATES = {"green": "Hijau", "yellow": "Kuning", "red": "Merah"}
REVIEWS = {"approved": "Disetujui", "rephoto": "Diminta foto ulang"}
SOURCES = {"reviewed": "Hasil koreksi", "model": "Bacaan model"}
PAGE_COLUMNS = ["ID halaman", "Diunggah", "Warna", "Tinjauan", "Ditinjau oleh", "Ditinjau pada", "Sumber data",
                "Nomor halaman", "Jenis dokumen"]
NUMBER = re.compile(r"[+-]?\d+([.,]\d+)*")


class ExportRefused(Exception):
    pass


@dataclass
class Export:
    content: bytes
    filename: str
    media_type: str
    pages: int
    skipped: int  # matching pages without data: still waiting, or failed
    unapproved: int  # yellow or red and not approved


def cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Ya" if value else "Tidak"
    if isinstance(value, float):
        return str(value).removesuffix(".0").replace(".", ",")
    if isinstance(value, list):
        return safe(", ".join(str(v) for v in value))
    if isinstance(value, dict):
        return safe(json.dumps(value, ensure_ascii=False))
    return safe(str(value))


def safe(text: str) -> str:
    """Handwriting like "=1+1" must arrive as text, not run as a formula in the spreadsheet."""
    start = text.lstrip()
    if start[:1] in ("=", "+", "-", "@") and len(start) > 1 and not NUMBER.fullmatch(start):
        return "'" + text
    return text


def columns(profiles: list[dict], items: list[dict]) -> tuple[list[str], list[str]]:
    """Header and row fields in schema order, those of the first profile first, then any that only the data has."""
    header, row = {}, {}
    for profile in profiles:
        schema = profile["output_schema"]["properties"]
        header |= dict.fromkeys(schema["header_context"].get("properties", {}))
        row |= dict.fromkeys(schema["extracted_records"]["items"]["properties"])
    for item in items:
        header |= dict.fromkeys(item["data"]["header_context"] or {})
        for record in item["data"]["extracted_records"] or []:
            row |= dict.fromkeys(record)
    row.pop("field_flags", None)
    return list(header), list(row)


def headings(profiles: list[dict], place: str, keys: list[str]) -> list[str]:
    """The label of each field, the newest one first. Two fields with one label (a field removed and made again with
    another type) are told apart by their keys."""
    labels = {}
    for profile in reversed(profiles):
        labels |= profile.get("labels", {})
    names = [labels.get(f"{place}.{k}") or label_of(k) for k in keys]
    return [safe(f"{n} ({k})" if names.count(n) > 1 else n) for n, k in zip(names, keys)]


def local(iso: str | None) -> str:
    return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M") if iso else ""


def to_csv(items: list[dict], profiles: list[dict]) -> bytes:
    header, row = columns(profiles, items)
    out = io.StringIO()
    write = csv.writer(out, delimiter=";", lineterminator="\r\n").writerow
    write([*PAGE_COLUMNS, *headings(profiles, "header_context", header), "Baris",
           *headings(profiles, "extracted_records[]", row)])
    for p in items:
        d = p["data"]
        start = [p["page_id"], local(p["created_at"]), GATES.get(p["gate"], ""),
                 REVIEWS.get(p["review_status"], "Belum ditinjau"), cell(p["reviewed_by"]), local(p["reviewed_at"]),
                 SOURCES[p["source"]], cell(d["page_number_detected"]), cell(d["document_type"])]
        start += [cell((d["header_context"] or {}).get(k)) for k in header]
        records = d["extracted_records"] or []
        for n, record in enumerate(records, 1):
            write([*start, n, *(cell(record.get(k)) for k in row)])
        if not records:
            write([*start, *[""] * (1 + len(row))])
    return out.getvalue().encode("utf-8-sig")


def to_json(items: list[dict], filters: dict, now: datetime) -> bytes:
    return json.dumps({"exported_at": now.isoformat(timespec="seconds"), "filters": filters, "pages": items},
                      ensure_ascii=False, indent=1).encode()


def item_of(rec, profile: dict | None) -> dict | None:
    if rec["reviewed"] is not None:
        source, data = "reviewed", rec["reviewed"]
    elif rec["result"] is not None and profile:
        source, data = "model", model_data(rec, profile)
    else:
        return None
    at = {k: rec[k].isoformat(timespec="seconds") if rec[k] else None for k in ("created_at", "reviewed_at")}
    return {"page_id": str(rec["page_id"]), "profile": rec["profile"], "status": rec["status"], "gate": rec["gate"],
            "review_status": rec["review_status"], "reviewed_by": rec["reviewed_by"], **at, "source": source,
            "data": data}


async def export(pool, username: str, *, fmt: str, visible: list[str] | None, **filters) -> Export:
    rows = await pages.with_data(pool, profiles=visible, limit=MAX_PAGES + 1, **filters)
    if len(rows) > MAX_PAGES:
        raise ExportRefused(f"lebih dari {MAX_PAGES} halaman; persempit tanggal unggahnya, lalu ekspor per bagian")
    profiles, versions = await document_types.latest(pool), await document_types.every_version(pool)

    def profile_of(rec) -> dict | None:
        version = document_types.version_of(rec)
        return versions.get((rec["profile"], version)) if version else profiles.get(rec["profile"])

    items = [i for r in rows if (i := item_of(r, profile_of(r)))]
    books = {i["profile"] for i in items}
    if fmt == "csv" and len(books) > 1:
        raise ExportRefused("kolom tiap jenis dokumen berbeda; pilih satu jenis dokumen untuk CSV")
    now = datetime.now().astimezone()
    used = {k: v.isoformat() if isinstance(v, datetime) else v for k, v in filters.items() if v is not None}
    if visible is not None:
        used["profiles"] = visible
    if fmt == "csv":
        book = next(iter(books), None)
        used_versions = {document_types.version_of(r) for r in rows}
        newest = profiles[book]["version"] if book in profiles else None
        shown = [versions[n, v] for n, v in sorted(versions, reverse=True) if n == book and (v == newest or v in used_versions)]
        content = await asyncio.to_thread(to_csv, items, shown)
    else:
        content = await asyncio.to_thread(to_json, items, used, now)
    # Logged before anything is sent: no file leaves without an entry.
    await audit.record(pool, username, "export", None, {"format": fmt, "pages": len(items), "filters": used})
    name = f"ekspor-{next(iter(books)) if len(books) == 1 else 'data'}-{now:%Y%m%d-%H%M}.{fmt}"
    return Export(content, name, "text/csv; charset=utf-8" if fmt == "csv" else "application/json", len(items),
                  len(rows) - len(items),
                  sum(i["review_status"] != "approved" and i["gate"] != "green" for i in items))
