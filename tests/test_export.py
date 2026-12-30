import copy
import csv
import io
import json

import pytest

from app.adapters.db import audit, pages
from app.services import export

from .conftest import add_page
from .test_admin import admin, login, reviewer  # noqa: F401
from .test_review import LOGBOOK, done_page

URL = "/v1/admin/export"


def table(response) -> list[dict]:
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"\xef\xbb\xbf")  # Excel reads UTF-8 only with the BOM
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline=""), delimiter=";"))


def logbook(**first_row):
    data = copy.deepcopy(LOGBOOK)
    data["extracted_records"][0] |= first_row
    return data


async def approve(pool, pid, data):
    await pool.execute("""UPDATE pages SET reviewed = $2, review_status = 'approved', reviewed_by = 'rina',
                          reviewed_at = now(), review_version = 1 WHERE page_id = $1""", pid, data)


async def exports(pool):
    return await pool.fetch("SELECT actor, page_id, detail FROM audit_log WHERE action = 'export' ORDER BY id")


async def test_needs_login(client):
    assert (await client.get(URL, params={"format": "csv"})).status_code == 401


async def test_csv_has_a_line_per_written_row_and_prefers_corrections(reviewer, pool, settings):
    read = await done_page(pool, settings)
    fixed = await done_page(pool, settings)
    await approve(pool, fixed, logbook(jam="07:45", aktivitas_atau_temuan='Ganti "seal"; cek\nulang'))
    await add_page(pool)  # still waiting: no data
    r = await reviewer.get(URL, params={"format": "csv"})
    lines = table(r)
    n = len(LOGBOOK["extracted_records"])
    assert [x["ID halaman"] for x in lines] == [read] * n + [fixed] * n  # oldest first
    assert [x["Baris"] for x in lines[:n]] == [str(i + 1) for i in range(n)]
    assert (lines[0]["Sumber data"], lines[0]["Tinjauan"], lines[0]["Warna"]) == ("Bacaan model", "Belum ditinjau", "Kuning")
    assert (lines[n]["Sumber data"], lines[n]["Ditinjau oleh"], lines[n]["Jam"]) == ("Hasil koreksi", "rina", "07:45")
    assert lines[n]["Aktivitas atau temuan"] == 'Ganti "seal"; cek\nulang'
    assert "Field flags" not in lines[0]
    assert [r.headers[f"X-Export-{k}"] for k in ("Pages", "Skipped", "Unapproved")] == ["2", "1", "1"]
    assert 'filename="ekspor-logbook_operasional-' in r.headers["content-disposition"]


async def test_json_keeps_the_data_and_the_export_is_audited_without_values(reviewer, pool, settings):
    pid = await done_page(pool, settings, gate="green", reasons=[], data=logbook(aktivitas_atau_temuan="RAHASIA"))
    await done_page(pool, settings)
    r = await reviewer.get(URL, params={"format": "json", "gate": "green"})
    (page,) = r.json()["pages"]
    assert (page["page_id"], page["source"]) == (pid, "model")
    assert page["data"]["extracted_records"][0]["aktivitas_atau_temuan"] == "RAHASIA"
    (entry,) = await exports(pool)
    assert (entry["actor"], entry["page_id"]) == ("rina", None)
    assert entry["detail"] == {"format": "json", "pages": 1,
                               "filters": {"gate": "green", "profiles": ["logbook_operasional"]}}
    assert "RAHASIA" not in json.dumps(entry["detail"])
    assert (await audit.verify(pool))[0]


@pytest.mark.parametrize("filters", [{}, {"gate": "yellow"}, {"review": "approved"}, {"review": "none"}, {"status": "done"},
                                     {"since": "2020-01-01T00:00:00Z"}, {"until": "2020-01-01T00:00:00Z"}])
async def test_same_filters_as_the_list(reviewer, pool, settings, filters):
    await done_page(pool, settings)
    await done_page(pool, settings, gate="green", reasons=[])
    await approve(pool, await done_page(pool, settings), LOGBOOK)
    listed = (await reviewer.get("/v1/admin/pages", params=filters)).json()["items"]
    got = (await reviewer.get(URL, params={"format": "json", **filters})).json()["pages"]
    assert {p["page_id"] for p in got} == {p["page_id"] for p in listed}


async def test_reviewer_only_gets_own_projects(reviewer, pool, settings):
    await done_page(pool, settings, profile="catatan_kesehatan")
    for params in ({}, {"profile": "catatan_kesehatan"}):
        assert (await reviewer.get(URL, params={"format": "json", **params})).json()["pages"] == []
        assert table(await reviewer.get(URL, params={"format": "csv", **params})) == []


async def test_csv_holds_one_kind_of_book(admin, pool, settings):
    await done_page(pool, settings)
    await done_page(pool, settings, profile="catatan_kesehatan")
    r = await admin.get(URL, params={"format": "csv"})
    assert r.status_code == 422 and "satu jenis dokumen" in r.json()["detail"]
    assert not await exports(pool)
    assert table(await admin.get(URL, params={"format": "csv", "profile": "logbook_operasional"}))
    assert len((await admin.get(URL, params={"format": "json"})).json()["pages"]) == 2


async def test_too_many_pages_is_refused_not_cut_off(reviewer, pool, settings, monkeypatch):
    monkeypatch.setattr(export, "MAX_PAGES", 1)
    await done_page(pool, settings)
    assert (await reviewer.get(URL, params={"format": "csv"})).status_code == 200
    await done_page(pool, settings)
    r = await reviewer.get(URL, params={"format": "csv"})
    assert r.status_code == 422 and "persempit" in r.json()["detail"]
    assert len(await exports(pool)) == 1


async def test_failed_page_without_output_and_page_without_rows(reviewer, pool, settings):
    await done_page(pool, settings, gate="red", status=pages.FAILED)
    empty = await done_page(pool, settings, data=LOGBOOK | {"extracted_records": []})
    (line,) = table(await reviewer.get(URL, params={"format": "csv"}))
    assert (line["ID halaman"], line["Baris"], line["Jam"]) == (empty, "", "")


@pytest.mark.parametrize("value, shown", [
    (None, ""), (True, "Ya"), (False, "Tidak"), (58.5, "58,5"), (58.0, "58"), (1234.5678, "1234,5678"), (7, "7"), (["Budi", "Sari"], "Budi, Sari"),
    ("=1+1", "'=1+1"), ("@SUM(A1)", "'@SUM(A1)"), (" =1+1", "' =1+1"), ("-cek ulang", "'-cek ulang"), ("+cmd|x", "'+cmd|x"),
    ("-", "-"), ("-5", "-5"), ("+62811", "+62811"), ("120/80", "120/80"), ("08:30", "08:30")])
def test_cells(value, shown):
    assert export.cell(value) == shown
