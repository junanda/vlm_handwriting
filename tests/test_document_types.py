"""Document types in the database: the files as version 1, and pages that keep the version they were read with."""

import json
import logging
import shutil

import asyncpg
import pytest

from app.adapters.db import document_types, pages
from app.adapters.schema_registry import get_profile, load_profiles
from app.adapters.vlm import build_system_prompt
from app.config import ROOT
from app.domain.document_type import DefinitionError, from_profile, mask_to_regex, to_profile
from app.entrypoints.worker import run_config_test, run_page
from app.services import export

from .conftest import add_page, fake_envelope, new_version

FILES = load_profiles()
HEAD = [{"key": "tanggal", "type": "tanggal"}, {"key": "cuaca", "type": "teks", "required": True}]


def in_order(rules):
    return sorted(rules, key=lambda r: r["path"])


@pytest.mark.parametrize("name", FILES)
async def test_the_database_gives_what_the_file_gave(pool, name):
    """The model gets the same bytes and a page is judged by the same rules as before the move."""
    file, stored = FILES[name], (await document_types.latest(pool))[name]
    assert build_system_prompt(stored) == build_system_prompt(file)
    assert json.dumps(stored["output_schema"]) == json.dumps(file["output_schema"])
    assert in_order(stored["validation_rules"]) == in_order(file["validation_rules"])
    assert set(stored["free_text_fields"]) == set(file["free_text_fields"])
    rest = file.keys() - {"output_schema", "validation_rules", "free_text_fields"}
    assert {k: stored[k] for k in rest} == {k: file[k] for k in rest}
    assert stored.keys() - file.keys() == {"version", "active"}


async def test_seeding_again_changes_nothing_and_reports_an_edited_file(pool, tmp_path, caplog):
    schemas = tmp_path / "schemas"
    shutil.copytree(ROOT / "schemas", schemas)
    await new_version(pool, "logbook_operasional", title="Dari dashboard")
    await document_types.seed(pool, schemas)
    assert await pool.fetchval("SELECT count(*) FROM document_types") == 4 and not caplog.records

    f = schemas / "logbook_operasional.json"
    f.write_text(json.dumps(json.loads(f.read_text()) | {"project_name": "Dari file"}))
    (schemas / "buku_tamu.json").write_text((schemas / "notulensi_rapat.json").read_text())
    load_profiles.cache_clear()
    with caplog.at_level(logging.WARNING):
        await document_types.seed(pool, schemas)
    load_profiles.cache_clear()
    assert [r.args for r in caplog.records] == [("logbook_operasional",)]
    now = await document_types.latest(pool)
    assert now["logbook_operasional"]["project_name"] == "Dari dashboard" and now["buku_tamu"]["version"] == 1


async def test_versions_cannot_be_rewritten(pool):
    for sql in ("UPDATE document_types SET definition = '{}'", "DELETE FROM document_types"):
        with pytest.raises(asyncpg.RaiseError):
            await pool.execute(sql)


@pytest.mark.parametrize("change", [
    lambda p: p["validation_rules"].append({"path": "header_context.tanggal", "rule": "regex", "pattern": "^x+$"}),
    lambda p: p["validation_rules"].append({"path": "extracted_records[].jam", "rule": "baru"}),
    lambda p: p["output_schema"]["properties"]["header_context"]["properties"]["tanggal"].update(maxLength=3),
    lambda p: p.pop("output_schema"),
])
def test_a_file_that_would_lose_something_is_refused(change):
    profile = json.loads((ROOT / "schemas/logbook_operasional.json").read_text())
    change(profile)
    with pytest.raises(DefinitionError):
        from_profile("logbook_operasional", profile)


def test_an_unknown_field_type_is_refused():
    d = from_profile("notulensi_rapat", get_profile("notulensi_rapat"))
    with pytest.raises(DefinitionError):
        to_profile("x", 1, d | {"head": [{"key": "a", "type": "gambar"}]})


@pytest.mark.parametrize("mask, regex", [
    ("REG-9999-9999", r"^REG-\d{4}-\d{4}$"), ("INV/9", r"^INV/\d$"), ("AA.99", r"^[A-Z]{2}\.\d{2}$"),
    (r"F\AK-\9", "^FAK-9$"), ("BOOK((9", r"^BOOK\(\(\d$")])
def test_masks(mask, regex):
    assert mask_to_regex(mask) == regex


async def test_a_page_keeps_the_version_it_was_read_with(client, pool, settings):
    from app.adapters.db import users
    await users.add_user(pool, "kepala", "kata-sandi-panjang", "admin", [])
    await client.post("/v1/review/login", json={"username": "kepala", "password": "kata-sandi-panjang"})
    got = []

    def read(path, profile, s, note):
        got.append(profile["version"])
        head = {k: "2026-03-02" if k == "tanggal" else "isi" for k in
                profile["output_schema"]["properties"]["header_context"]["properties"]}
        return fake_envelope() | {"header_context": head}

    old, waiting = await add_page(pool), await add_page(pool)
    await run_page(settings, pool, read, old)
    assert await new_version(pool, "logbook_operasional", head=HEAD) == 2
    await run_page(settings, pool, read, waiting)
    assert got == [1, 2]

    async def fields(pid):
        r = (await client.get(f"/v1/review/pages/{pid}")).json()
        return list(r["profile"]["output_schema"]["properties"]["header_context"]["properties"])
    assert await fields(old) == ["tanggal", "lokasi_atau_unit", "petugas_piket"]
    assert await fields(waiting) == ["tanggal", "cuaca"]

    # The old page is still checked by its own rules, and can be approved.
    data = {"document_type": "logbook_harian_teknisi", "page_number_detected": 1, "extracted_records": [],
            "header_context": {"tanggal": "2026-03-02", "lokasi_atau_unit": None, "petugas_piket": "Budi"}}
    issues = (await client.post(f"/v1/review/pages/{waiting}/check", json={"data": data})).json()["issues"]
    assert any(i["kind"] == "schema" for i in issues)
    r = await client.post(f"/v1/review/pages/{old}", json={"decision": "approve", "data": data, "version": 0})
    assert r.status_code == 200, r.text

    # One file holds the columns of both versions, the newest first.
    f = await export.export(pool, "kepala", fmt="csv", visible=None, status=None, gate=None, review=None, since=None, until=None)
    header, *lines = f.content.decode("utf-8-sig").splitlines()
    assert header.split(";")[9:13] == ["Tanggal", "Cuaca", "Lokasi atau unit", "Petugas piket"]
    assert [line.split(";")[9:13] for line in lines] == [["2026-03-02", "", "", "Budi"], ["2026-03-02", "isi", "", ""]]

    # A trial of model settings compares with what is on the page, so it uses the page's version too.
    test_id = await pool.fetchval("INSERT INTO config_tests (page_id, settings, status, created_by) "
                                  "VALUES ($1, '{}', 'running', 'x') RETURNING test_id", old)
    await run_config_test(settings, pool, read, {"test_id": test_id, "page_id": old, "settings": {}})
    assert got[-1] == 1


async def test_pages_from_before_versions(pool):
    await new_version(pool, "logbook_operasional", head=HEAD)
    read_before, waiting = await add_page(pool), await add_page(pool)
    await pool.execute("UPDATE pages SET attempts = 1, status = 'done' WHERE page_id = $1", read_before)
    versions = [(await document_types.of_page(pool, await pages.get_page(pool, p)))["version"] for p in (read_before, waiting)]
    assert versions == [1, 2]


async def test_a_type_that_is_not_in_the_database_fails_the_page(pool, settings):
    pid = await add_page(pool, profile="tidak_ada")
    results = [(await run_page(settings, pool, lambda *a: fake_envelope(), pid)).result for _ in range(settings.max_tries)]
    assert results[-1] == "failed" and "tidak_ada" in (await pages.get_page(pool, pid))["error"]


async def test_a_new_type_works_without_a_restart(client, pool):
    await pool.execute("""INSERT INTO document_types (name, version, definition, created_by)
                          SELECT 'buku_tamu', 1, definition, 'test' FROM document_types WHERE name = 'notulensi_rapat'""")
    assert "buku_tamu" in [p["name"] for p in (await client.get("/v1/profiles")).json()]
