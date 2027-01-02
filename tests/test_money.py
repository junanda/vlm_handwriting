"""Amounts of money and the sums of a document type, up to the colour of the page."""

import copy
import dataclasses
import json

import pytest

from app.adapters.vlm import reading_schema
from app.domain.document_type import DefinitionError, to_profile
from app.domain.location import targets
from app.domain.money import to_amount
from app.domain.validator import validate
from app.services import pipeline, review

from .test_pipeline import FakeClient, fake, ok, tokens_for  # noqa: F401


def field(key, kind, required=False):
    return {"key": key, "type": kind} | ({"required": True} if required else {})


INVOICE = {
    "title": "Invoice", "hint": "Halaman berisi invoice.", "document_types": ["invoice", "lainnya"],
    "project_id": "proj_invoice", "schema_version": "1",
    "head": [field("nomor", "teks", True), field("subtotal", "uang"), field("diskon", "uang"), field("ppn", "uang"),
             field("total", "uang", True)],
    "rows": [field("barang", "teks", True), field("jumlah", "angka", True), field("harga", "uang", True),
             field("total_baris", "uang", True)],
    "checks": [{"kind": "kali", "a": "jumlah", "b": "harga", "c": "total_baris"},
               {"kind": "jumlah", "a": "total_baris", "c": "subtotal"},
               {"kind": "total", "a": "subtotal", "b": "diskon", "d": "ppn", "c": "total"}]}
PROFILE = to_profile("invoice", 1, INVOICE)


def written(**head):
    """As the model copies it from the page."""
    row = lambda name, n, price, total: {"barang": name, "jumlah": n, "harga": price, "total_baris": total,  # noqa: E731
                                         "field_flags": []}
    return {"document_type": "invoice", "page_number_detected": None,
            "header_context": {"nomor": "INV-1", "subtotal": "Rp 965.000,-", "diskon": "15.000", "ppn": "104.500",
                               "total": "Rp. 1.054.500"} | head,
            "extracted_records": [row("Kertas A4", 10, "55.000", "550.000"), row("Tinta", 4, "85.000", "340.000"),
                                  row("Map", 25, "3.000", "75.000")]}


@pytest.fixture
def read(fake):  # noqa: F811
    s, img = fake

    def run(answer, profile=PROFILE):
        FakeClient.script = {"vlm": answer if isinstance(answer, list) else ok(answer)}
        return pipeline.process_page(img, profile, dataclasses.replace(s, pipeline_mode="pola1"), make_reader=FakeClient)
    return run


def reasons(env):
    return env["document_metadata"]["review_gate"], env["document_metadata"]["review_reasons"]


@pytest.mark.parametrize("text, amount", [
    ("1.500.000", 1500000), ("Rp 1.500.000,-", 1500000), ("Rp. 1.500.000", 1500000), ("rp1.500.000.-", 1500000),
    ("Rp1.500.000,=", 1500000), ("IDR 1.500.000", 1500000), ("1 500 000", 1500000), ("1500000", 1500000),
    ("1.500.000,50", 1500000.5), ("1.500.000,00", 1500000), ("1,500,000", 1500000), ("1,500,000.00", 1500000),
    ("55.000", 55000), ("55,000", 55000), ("500", 500), ("0", 0), ("-15.000", -15000), ("(15.000)", -15000),
    ("- Rp 15.000", -15000), ("15.00 SR", 15), ("260.10 SR", 260.1), ("1.500.000ZRL", 1500000), ("-2.78 SR", -2.78), ("Rp -15.000", -15000), (1500000, 1500000), (1500000.0, 1500000), (1500000.5, 1500000.5)])
def test_amounts(text, amount):
    got = to_amount(text)
    assert got == amount and type(got) is type(amount)


@pytest.mark.parametrize("text", ["1.5", "1.5?0.000", "1.500.00", "15.00.000", "5 jt", "1.500 rb", "500 K", "23.99 E", "1.5 SR", "SR", "dua juta", "?", "1.500.000,5",
                                  "1.500.000/2", "", 1.5, 55.0, True])
def test_amounts_that_are_not_certain(text):
    assert to_amount(text) is None


def test_the_model_copies_amounts_and_numbers_are_stored():
    asked, stored = reading_schema(PROFILE)["properties"], PROFILE["output_schema"]["properties"]
    assert asked["header_context"]["properties"]["total"]["type"] == ["string", "null"]
    assert stored["header_context"]["properties"]["total"]["type"] == ["number", "null"]
    assert asked["extracted_records"]["items"]["properties"]["jumlah"]["type"] == ["number", "null"]


def test_a_correct_invoice_is_green(read):
    env = read(written())
    assert reasons(env) == ("green", [])
    assert env["header_context"] == {"nomor": "INV-1", "subtotal": 965000, "diskon": 15000, "ppn": 104500, "total": 1054500}
    assert [r["total_baris"] for r in env["extracted_records"]] == [550000, 340000, 75000]


def test_a_misread_digit_is_red_where_the_sum_fails(read):
    page = written()
    page["extracted_records"][1]["total_baris"] = "840.000"
    assert reasons(read(page)) == ("red", [
        "extracted_records[1].total_baris: 4 × 85.000 = 340.000, tetapi tertulis 840.000",
        "header_context.subtotal: jumlah semua baris = 1.465.000, tetapi tertulis 965.000"])
    assert reasons(read(written(total="1.045.500"))) == ("red", [
        "header_context.total: 965.000 − 15.000 + 104.500 = 1.054.500, tetapi tertulis 1.045.500"])


def test_an_amount_that_cannot_be_read_is_yellow_and_stops_its_sums(read):
    page = written()
    page["extracted_records"][1]["total_baris"] = "3?0.000"
    env = read(page)
    assert reasons(env) == ("yellow", [
        "extracted_records[1].total_baris: nominal tidak terbaca pasti, tertulis '3?0.000'"])
    assert env["extracted_records"][1]["total_baris"] is None
    assert reasons(read(written(diskon="1?.000")))[0] == "yellow"


def test_when_the_reviewer_leaves_it_empty_it_is_required(read):
    env = read(written(total="1.0?4.500"))
    data = review.clean({k: env.get(k) for k in review.DATA_KEYS} | {"document_type": "invoice"})
    assert [(i["path"], i["message"]) for i in review.check(data, PROFILE)] == [("header_context.total", "kosong (wajib diisi)")]
    data["header_context"]["total"] = 1054500
    assert review.check(data, PROFILE) == []
    data["header_context"]["total"] = "1.054.500"  # text never gets into a number field
    assert [i["kind"] for i in review.check(data, PROFILE)] == ["schema"]


@pytest.mark.parametrize("head, gate", [
    ({"diskon": None, "ppn": None, "total": "965.000"}, "green"),
    ({"diskon": "Rp -", "ppn": "-", "total": "965.000"}, "green"),
    ({"diskon": "-15.000"}, "green"),  # written as a negative number
    ({"total": "1.054.501"}, "green"), ({"total": "1.054.499"}, "green"), ({"total": "1.054.502"}, "red"),
    ({"subtotal": None}, "green"),  # nothing to compare with
])
def test_empty_parts_and_rounding(read, head, gate):
    assert reasons(read(written(**head)))[0] == gate


SPLIT = [{"kind": "total", "a": "subtotal", "b": "diskon", "c": "total"}, {"kind": "total", "a": "dpp", "d": "ppn", "c": "total"}]


@pytest.mark.parametrize("head, gate", [
    ({"dpp": "855.856", "ppn": "94.144"}, "green"),
    ({"dpp": "950.000", "ppn": "0"}, "yellow"), ({"dpp": "950.000", "ppn": None}, "yellow"),
    ({"dpp": None, "ppn": None}, "green"),  # no tax on the invoice
    ({"dpp": "855.856", "ppn": None}, "red"),
])
def test_a_tax_that_may_be_missed_is_yellow_but_can_be_approved(read, head, gate):
    definition = copy.deepcopy(INVOICE) | {"checks": SPLIT}
    definition["head"].append(field("dpp", "uang"))
    profile = to_profile("invoice", 1, definition)
    env = read(written(**{"total": "950.000"} | head), profile)
    assert reasons(env)[0] == gate
    if gate == "yellow":
        assert reasons(env)[1] == ["header_context.ppn: kosong atau 0, mungkin terlewat; cocokkan dengan foto"]
        data = review.clean({k: env.get(k) for k in review.DATA_KEYS} | {"document_type": "invoice"})
        assert review.check(data, profile) == []


@pytest.mark.parametrize("head, gate", [
    ({"diskon": None, "layanan": "57.900", "ppn": "102.290", "total": "1.125.190"}, "green"),  # a restaurant: both on top
    ({"ppn": "94.144", "total": "950.000"}, "green"),  # a shop: in the prices
    ({"ppn": None, "total": "950.000"}, "green"),
    ({"ppn": "94.144", "total": "960.000"}, "red"),
    ({"ppn": "9?.144", "total": "1.044.144"}, "yellow"),
])
def test_a_tax_may_be_in_the_prices_or_come_on_top(read, head, gate):
    definition = copy.deepcopy(INVOICE)
    definition["head"].append(field("layanan", "uang"))
    definition["checks"][2] = {"kind": "total", "a": "subtotal", "b": "diskon", "d": "layanan", "e": "ppn", "c": "total"}
    env = read(written(**{"layanan": None} | head), to_profile("struk", 1, definition))
    assert reasons(env)[0] == gate
    if gate == "red":
        assert reasons(env)[1] == ["header_context.total: 965.000 − 15.000 + 94.144 = 1.044.144, tetapi tertulis 960.000"]


def test_a_missing_row_total_still_shows_a_wrong_subtotal():
    data = {"document_type": "invoice", "page_number_detected": None,
            "header_context": {"nomor": "1", "subtotal": 100, "diskon": None, "ppn": None, "total": 100},
            "extracted_records": [{"barang": "a", "jumlah": 1.5, "harga": 60.1, "total_baris": 90.15, "field_flags": []},
                                  {"barang": "b", "jumlah": 1, "harga": 1, "total_baris": None, "field_flags": []}]}
    assert [i.path for i in validate(data, PROFILE).issues] == ["extracted_records[1].total_baris", "header_context.subtotal"]


def test_two_readings_are_compared_as_amounts(read):
    twice = PROFILE | {"self_consistency": True}
    other = written(subtotal="965000", diskon="Rp 15.000")
    assert reasons(read([ok(written()), ok(other)], twice)) == ("green", [])
    other["header_context"]["ppn"] = "104.800"
    assert reasons(read([ok(written()), ok(other)], twice)) == (
        "yellow", ["header_context.ppn: hasil dua kali pembacaan berbeda"])


def test_a_doubtful_ocr_word_marks_its_amount(fake):  # noqa: F811
    s, img = fake
    text = "Total 1.054.500 Kertas"
    FakeClient.script = {"ocr": ok(content=text, tokens=tokens_for(text, {"1.054.500": 0.3})), "map": ok(written())}
    env = pipeline.process_page(img, PROFILE, s, make_reader=FakeClient)
    gate, why = reasons(env)
    assert gate == "yellow" and any(r.startswith("header_context.total: OCR ragu") for r in why)


def test_amounts_are_looked_for_on_the_photo(read):
    env = read(written())
    assert ("header_context.total", "1054500") in [(t.path, t.text) for t in targets(env, PROFILE["output_schema"])]


@pytest.mark.parametrize("check", [
    {"kind": "bagi", "a": "jumlah", "b": "harga", "c": "total_baris"},
    {"kind": "kali", "a": "jumlah", "b": "harga"},
    {"kind": "kali", "a": "barang", "b": "harga", "c": "total_baris"},
    {"kind": "jumlah", "a": "total_baris", "c": "total_baris"},
    {"kind": "total", "a": "subtotal", "b": "hilang", "c": "total"},
    {"kind": "jumlah", "a": "total_baris", "c": "subtotal", "x": 1},
])
def test_checks_that_cannot_work_are_refused(check):
    with pytest.raises(DefinitionError):
        to_profile("invoice", 1, copy.deepcopy(INVOICE) | {"checks": [check]})


async def test_an_invoice_type_from_the_database(pool):
    from app.adapters.db import document_types
    await pool.execute("INSERT INTO document_types (name, version, definition, created_by) VALUES ('invoice', 1, $1, 't')", INVOICE)
    stored = (await document_types.latest(pool))["invoice"]
    assert stored == PROFILE | {"active": True}
    assert json.dumps(reading_schema(stored)) == json.dumps(reading_schema(PROFILE))  # also in the same order


def test_cents_are_exact():
    assert to_amount("2,97") == 2.97 and to_amount("$2.97") is None and to_amount("1.500.000,29") == 1500000.29
