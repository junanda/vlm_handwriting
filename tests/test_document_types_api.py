"""Adding and changing document types from the dashboard."""

import asyncio
import copy

import pytest

from app.adapters.db import audit, document_types, users
from app.adapters.vlm import build_system_prompt
from app.domain.document_type import editable, slug, to_profile
from app.domain.validator import validate
from app.entrypoints.worker import run_page

from .conftest import add_page, fake_envelope
from .test_admin import PW, admin, login, reviewer, upload  # noqa: F401
from .test_export import table
from .test_review import done_page

URL = "/v1/admin/document-types"
PAGES = "/v1/admin/pages"


def f(label, kind="teks", required=False, **more):
    return {"label": label, "type": kind, "required": required, **more}


INVOICE = {
    "title": "Invoice", "writing": "cetak", "hint": "Halaman berisi invoice dari penjual.",
    "head": [f("Nomor invoice", required=True), f("Tanggal", "tanggal", True), f("Subtotal", "uang"), f("Total", "uang", True)],
    "rows": [f("Nama barang", required=True), f("Jumlah", "angka", True, min=0), f("Harga satuan", "uang", True),
             f("Total baris", "uang", True), f("Satuan", "pilihan", options=["buah", " rim ", "rim"])],
    "checks": [{"kind": "kali", "a": "jumlah", "b": "harga_satuan", "c": "total_baris"},
               {"kind": "jumlah", "a": "total_baris", "c": "subtotal"}]}


def changed(definition, **changes):
    return copy.deepcopy(definition) | changes


async def save(client, name, base, definition):
    return await client.post(f"{URL}/{name}/versions", json={"base_version": base, "definition": definition})


async def errors(response):
    assert response.status_code == 422, response.text
    return [(e["path"], e["message"]) for e in response.json()["detail"]["errors"]]


async def test_a_new_type_from_form_to_reading(admin, pool, settings):  # noqa: F811
    r = await admin.post(URL, json=INVOICE)
    assert r.status_code == 201, r.text
    made = r.json()
    assert (made["name"], made["version"], made["active"], made["pages"]) == ("invoice", 1, True, 0)
    assert [x["key"] for x in made["definition"]["head"]] == ["nomor_invoice", "tanggal", "subtotal", "total"]
    assert made["definition"]["rows"][4] == {"key": "satuan", "label": "Satuan", "type": "pilihan", "required": False,
                                             "options": ["buah", "rim"], "outside": "error"}

    assert "invoice" in [p["name"] for p in (await admin.get("/v1/profiles")).json()]
    pid = (await upload(admin, "invoice")).json()["page_id"]
    seen = []
    await run_page(settings, pool, lambda path, profile, *a: seen.append(profile) or fake_envelope(), pid)
    assert "dokumen cetak berbahasa" in build_system_prompt(seen[0]) and len(seen[0]["checks"]) == 2
    assert seen[0]["allowed_document_types"] == ["invoice", "lainnya"]

    listed = {t["name"]: t for t in (await admin.get(URL)).json()}
    assert listed["invoice"] == {"name": "invoice", "title": "Invoice", "version": 1, "active": True, "pages": 1,
                                 "head": 4, "rows": 5}
    assert set(listed) == {"invoice", "catatan_kesehatan", "logbook_operasional", "notulensi_rapat"}


@pytest.mark.parametrize("name", ["catatan_kesehatan", "logbook_operasional", "notulensi_rapat"])
async def test_the_first_types_can_be_edited_without_losing_anything(admin, pool, name):  # noqa: F811
    before = (await document_types.latest(pool))[name]
    d = (await admin.get(f"{URL}/{name}")).json()["definition"]
    assert d["head"][0]["label"] and "_" not in d["head"][0]["label"]
    assert (await save(admin, name, 1, d)).json()["detail"] == "tidak ada yang berubah"
    r = await save(admin, name, 1, d | {"hint": "Petunjuk baru"})
    assert r.status_code == 200 and r.json()["version"] == 2
    after = (await document_types.latest(pool))[name]
    labels = after.pop("labels")
    assert labels[f"header_context.{d['head'][0]['key']}"] == d["head"][0]["label"] and len(labels) == len(d["head"] + d["rows"])
    assert after == before | {"version": 2, "schema_version": "2", "domain_instructions": "Petunjuk baru"}


async def test_versions_and_two_admins(admin, pool):  # noqa: F811
    await admin.post(URL, json=INVOICE)
    d = (await admin.get(f"{URL}/invoice")).json()["definition"]
    both = await asyncio.gather(save(admin, "invoice", 1, d | {"hint": "a"}), save(admin, "invoice", 1, d | {"hint": "b"}))
    assert sorted(r.status_code for r in both) == [200, 409]
    assert (await save(admin, "invoice", 1, d | {"hint": "c"})).status_code == 409
    now = (await admin.get(f"{URL}/invoice")).json()
    assert [(h["version"], h["by"]) for h in now["history"]] == [(2, "kepala"), (1, "kepala")]
    old = (await admin.get(f"{URL}/invoice?version=1")).json()
    assert (old["version"], old["latest"], old["definition"]["hint"]) == (1, 2, INVOICE["hint"])
    assert (await admin.get(f"{URL}/invoice?version=9")).status_code == 404
    assert (await admin.get(f"{URL}/tidak_ada")).status_code == 404


async def test_a_key_never_changes_its_type(admin):  # noqa: F811
    await admin.post(URL, json=INVOICE)
    d = (await admin.get(f"{URL}/invoice")).json()["definition"]
    # A new label keeps the key, so the data stays in the same column.
    d["rows"][2]["label"] = "Harga per buah"
    d["rows"].append(f("Harga satuan"))  # the key of that name is in use under the other label
    d = (await save(admin, "invoice", 1, d)).json()["definition"]
    assert [x["key"] for x in d["rows"]] == ["nama_barang", "jumlah", "harga_satuan", "total_baris", "satuan", "harga_satuan_2"]

    d["rows"] = [x for x in d["rows"] if x["key"] not in ("jumlah", "harga_satuan_2")] + [f("Jumlah", "uang")]
    d = (await save(admin, "invoice", 2, d | {"checks": [{"kind": "kali", "a": "jumlah", "b": "harga_satuan", "c": "total_baris"}]})).json()["definition"]
    assert d["rows"][-1]["key"] == "jumlah_2" and d["checks"][0]["a"] == "jumlah_2"
    # Back with its first type: the same column again.
    d["rows"].append(f("Banyaknya", "angka") | {"key": "jumlah"})
    d = (await save(admin, "invoice", 3, d)).json()["definition"]
    assert d["rows"][-1]["key"] == "jumlah"


async def test_every_mistake_is_reported_at_its_field(admin):  # noqa: F811
    bad = changed(INVOICE, title=" ", hint="x" * 2001, head=[f(""), f("Total", "uang"), f(" total "), f("Field flags"), f("???")],
                  rows=[f("A", "pilihan", options=["satu", " "]), f("B", "kode", mask="REG"), f("C", "angka", min=5, max=2),
                        f("D", "kode", mask=r"\9\A")],
                  checks=[{"kind": "kali", "a": "a"}, {"kind": "jumlah", "a": "b", "c": "total"}])
    assert [p for p, _ in await errors(await admin.post(URL, json=bad))] == [
        "title", "hint", "head[0].label", "head[2].label", "head[3].label", "head[4].label",
        "rows[0].options", "rows[1].mask", "rows[2].min", "rows[3].mask", "checks[0]", "checks[1]"]
    assert await errors(await admin.post(URL, json=changed(INVOICE, head=[], rows=[], checks=[]))) == [
        ("head", "Tambahkan paling sedikit satu isian.")]
    many = await errors(await admin.post(URL, json=changed(INVOICE, head=[f(f"h{i}") for i in range(31)],
                                                           rows=[f(f"r{i}") for i in range(16)], checks=[])))
    assert [p for p, _ in many] == ["head", "rows"]
    for wrong in ({"extra": 1}, {"writing": "sandi"}, {"head": [f("A", "gambar")]}, {"head": [f("A") | {"free": True}]}):
        assert (await admin.post(URL, json=changed(INVOICE, **wrong))).status_code == 422
    assert len((await admin.get(URL)).json()) == 3


async def test_names_are_not_used_twice(admin):  # noqa: F811
    await admin.post(URL, json=INVOICE)
    for title in ("invoice", " INVOICE! ", "Lainnya"):
        assert [p for p, _ in await errors(await admin.post(URL, json=changed(INVOICE, title=title)))] == ["title"]
    # Told together with the other mistakes, not one after the other.
    assert [p for p, _ in await errors(await admin.post(URL, json=changed(INVOICE, head=[f("")], checks=[])))] == ["title", "head[0].label"]
    d = (await admin.get(f"{URL}/logbook_operasional")).json()["definition"]
    assert await errors(await save(admin, "logbook_operasional", 1, d | {"title": "Invoice"})) == [
        ("title", "Nama ini sudah dipakai jenis dokumen lain.")]


async def test_archived_types_take_no_new_uploads_but_keep_their_pages(admin, pool, settings):  # noqa: F811
    pid = await add_page(pool, profile="notulensi_rapat")
    r = await admin.post(f"{URL}/notulensi_rapat/archive", json={"base_version": 1, "active": False})
    assert (r.json()["active"], r.json()["version"], r.json()["pages"]) == (False, 2, 1)
    assert (await admin.post(f"{URL}/notulensi_rapat/archive", json={"base_version": 1, "active": True})).status_code == 409
    assert (await admin.post(f"{URL}/notulensi_rapat/archive", json={"base_version": 2, "active": False})).status_code == 422

    assert "notulensi_rapat" not in [p["name"] for p in (await admin.get("/v1/profiles")).json()]
    assert (await upload(admin, "notulensi_rapat")).status_code == 422
    me = {p["name"]: p["active"] for p in (await admin.get("/v1/review/me")).json()["profiles"]}
    assert me == {"catatan_kesehatan": True, "logbook_operasional": True, "notulensi_rapat": False}
    assert (await run_page(settings, pool, lambda *a: fake_envelope(), pid)).result == "green"
    assert (await admin.get(f"/v1/review/pages/{pid}")).status_code == 200
    # A photo taken before that still arrives from the phone.
    from .conftest import jpeg_bytes
    r = await admin.post("/v1/pages", data={"profile": "notulensi_rapat"}, files={"file": ("a.jpg", jpeg_bytes(9), "image/jpeg")})
    assert r.status_code == 202

    d = (await admin.get(f"{URL}/notulensi_rapat")).json()["definition"]
    assert not (await save(admin, "notulensi_rapat", 2, d | {"hint": "x"})).json()["active"]  # editing does not bring it back
    r = await admin.post(f"{URL}/notulensi_rapat/archive", json={"base_version": 3, "active": True})
    assert r.json()["active"] and (await upload(admin, "notulensi_rapat")).status_code == 202


async def test_who_may_check_a_type(admin, pool, make_client, settings):  # noqa: F811
    await admin.post(URL, json=INVOICE)
    for name, projects in (("dimas", ["invoice"]), ("lama", ["invoice"])):
        await users.add_user(pool, name, PW, "reviewer", projects)
    await users.disable_user(pool, "lama")
    rina = await login(await make_client(settings), pool)
    pid = await add_page(pool, profile="invoice")
    assert (await rina.get(f"/v1/review/pages/{pid}")).status_code == 404

    r = await admin.post(f"{URL}/invoice/reviewers", json={"usernames": ["rina"]})
    assert r.json()["reviewers"] == [{"username": "dimas", "allowed": False}, {"username": "rina", "allowed": True}]
    assert (await rina.get(f"/v1/review/pages/{pid}")).status_code == 200
    projects = {u["username"]: u["projects"] for u in await users.list_users(pool)}
    assert projects["rina"] == ["logbook_operasional", "invoice"] and projects["dimas"] == [] and projects["lama"] == ["invoice"]

    for who in ("kepala", "lama", "tidak_ada"):
        assert (await admin.post(f"{URL}/invoice/reviewers", json={"usernames": [who]})).status_code == 422
    n = await pool.fetchval("SELECT count(*) FROM audit_log")
    await admin.post(f"{URL}/invoice/reviewers", json={"usernames": ["rina"]})
    assert await pool.fetchval("SELECT count(*) FROM audit_log") == n  # nothing changed, nothing logged


async def test_the_form_and_the_export_use_the_labels(admin, pool, settings):  # noqa: F811
    await admin.post(URL, json=changed(INVOICE, checks=[]))
    read = {"document_type": "invoice", "page_number_detected": 1,
            "header_context": {"nomor_invoice": "A1", "tanggal": "2026-12-29", "subtotal": None, "total": 1500000},
            "extracted_records": [{"nama_barang": "Kertas", "jumlah": 2, "harga_satuan": 55000, "total_baris": 110000,
                                   "satuan": "rim", "field_flags": []}]}
    pid = await done_page(pool, settings, profile="invoice", data=read)
    await pool.execute("UPDATE pages SET profile_version = 1 WHERE page_id = $1", pid)
    shown = (await admin.get(f"/v1/review/pages/{pid}")).json()["profile"]
    assert shown["labels"]["extracted_records[].harga_satuan"] == "Harga satuan"
    assert shown["money_fields"] == ["header_context.subtotal", "header_context.total", "extracted_records[].harga_satuan",
                                     "extracted_records[].total_baris"]

    # Another label for one field, and "Jumlah" made again as money: two columns with one name.
    d = (await admin.get(f"{URL}/invoice")).json()["definition"]
    d["rows"][2]["label"] = "=Harga per buah"
    d["rows"][1] = f("Jumlah", "uang")
    assert (await save(admin, "invoice", 1, d)).status_code == 200
    (line,) = table(await admin.get("/v1/admin/export", params={"format": "csv", "profile": "invoice"}))
    assert line["Total"] == "1500000" and line["'=Harga per buah"] == "55000"
    assert (line["Jumlah (jumlah)"], line["Jumlah (jumlah_2)"]) == ("2", "")
    old = (await admin.get(f"/v1/review/pages/{pid}")).json()["profile"]
    assert old["labels"]["extracted_records[].harga_satuan"] == "Harga satuan"  # as it was read


async def test_validators_to_choose_from(admin, pool):  # noqa: F811
    for name in ("sari", "dimas", "lama"):
        await users.add_user(pool, name, PW, "reviewer", [])
    await users.disable_user(pool, "lama")
    assert (await admin.get("/v1/admin/validators")).json() == ["dimas", "sari"]


async def test_changes_are_audited(admin, pool):  # noqa: F811
    await admin.post(URL, json=changed(INVOICE, rows=[], checks=[]))
    d = (await admin.get(f"{URL}/invoice")).json()["definition"]
    await save(admin, "invoice", 1, d | {"head": [*d["head"][1:], f("Penjual")]})
    await admin.post(f"{URL}/invoice/archive", json={"base_version": 2, "active": False})
    rows, _ = await audit.search(pool, actor="kepala")
    assert [(r["action"], r["detail"]) for r in rows][:3] == [
        ("document_type_archive", {"type": "invoice", "version": 3, "active": False}),
        ("document_type_save", {"type": "invoice", "version": 2, "added": ["head.penjual"], "removed": ["head.nomor_invoice"]}),
        ("document_type_save", {"type": "invoice", "version": 1, "removed": [],
                                "added": ["head.nomor_invoice", "head.subtotal", "head.tanggal", "head.total"]})]
    assert (await audit.verify(pool))[0]


async def test_admins_only(client, reviewer):  # noqa: F811
    calls = [("GET", ""), ("GET", "/logbook_operasional"), ("POST", ""), ("POST", "/logbook_operasional/versions"),
             ("POST", "/logbook_operasional/archive"), ("POST", "/logbook_operasional/reviewers")]
    for method, path in calls:
        assert (await reviewer.request(method, URL + path, json={} if method == "POST" else None)).status_code == 403
    assert (await reviewer.get("/v1/admin/validators")).status_code == 403
    client.cookies.clear()
    assert (await client.get("/v1/admin/validators")).status_code == 401
    for method, path in calls:
        assert (await client.request(method, URL + path, json={} if method == "POST" else None)).status_code == 401
    assert (await client.post(URL, content="{}", headers={"content-type": "text/plain"})).status_code == 415


def test_a_document_without_a_table_and_open_limits():
    from app.domain.document_type import merge, problems, tidy
    d = tidy(changed(INVOICE, head=[f("Umur", "angka", min=0), f("Peserta", "daftar", True)], rows=[], checks=[]))
    assert problems(d) == []
    profile = to_profile("x", 1, merge(None, d, name="x", version=1))
    page = {"document_type": "x", "page_number_detected": None, "header_context": {"umur": -1, "peserta": []}, "extracted_records": []}
    assert [i.message for i in validate(page, profile).issues] == ["di luar batas wajar paling kecil 0: -1.0", "kosong (wajib diisi)"]
    page["extracted_records"] = [{"field_flags": []}]
    assert any(i.kind == "schema" for i in validate(page, profile).issues)
    assert editable(merge(None, d, name="x", version=1)) == d


@pytest.mark.parametrize("text, key", [("Nama Barang", "nama_barang"), ("PPN 11%", "ppn_11"), ("2024", "isian_2024"),
                                       ("Café", "cafe"), ("???", ""), ("a" * 90, "a" * 60)])
def test_slug(text, key):
    assert slug(text) == key
