"""What a document type holds (docs/rencana-jenis-dokumen.md) and the profile the rest of the code works with.

A definition lists its fields in arrays, because jsonb does not keep the order of object keys and that order decides
the columns in the form and the export, and what the model reads first. The JSON Schema, the validation rules and the
list of free-text fields are made from it here:

    {"title", "writing"?, "hint", "document_types": [...], "project_id", "schema_version", <the keys in OPTIONS>,
     "head": [field, ...], "rows": [field, ...], "checks"?: [check, ...]}
    field: {"key", "label"?, "type", "required"?, "free"?, and per type "options" and "outside", "min" and "max", or "mask"}
    outside: a "pilihan" the model answers with something else is an "error" or a "warning"; with "schema" it cannot
    check: one of these, with keys of number fields (see validator.check_sums)
        {"kind": "kali", "a", "b", "c"}         a x b = c in every row
        {"kind": "jumlah", "a", "c"}            column a added up = c in the head
        {"kind": "total", "a", "b"?, "d"?, "e"?, "c"} a - b + d = c in the head, or a - b + d + e = c: e is a tax that
                                                may be in the prices already
"""

import re
import unicodedata
from collections.abc import Iterable

OPTIONS = ("lora_adapter", "self_consistency", "queue_priority", "pipeline", "photo_retention_days")
WRITINGS = ("tangan", "cetak", "campuran")
OUTSIDE = ("error", "warning", "schema")
MAX_FIELDS = {"head": 30, "rows": 15}  # more makes the model's answer so long that it is cut off
MAX_CHECKS, MAX_OPTIONS = 10, 30
MAX_TITLE, MAX_LABEL, MAX_MASK, MAX_HINT = 80, 60, 40, 2000
KEY = re.compile(r"[a-z][a-z0-9_]{0,69}")
TIME = r"^([01]\d|2[0-3]):[0-5]\d$"
SYSTOLIC, DIASTOLIC = [70, 250], [40, 150]
NUMBERS = ("angka", "uang")
CHECKS = {"kali": {"a": "rows", "b": "rows", "c": "rows"}, "jumlah": {"a": "rows", "c": "head"},
          "total": {"a": "head", "b": "head", "d": "head", "e": "head", "c": "head"}}
TYPES = ("teks", "angka", "uang", "tanggal", "jam", "pilihan", "kode", "yatidak", "daftar", "tekanan")
_OPTIONAL = {("total", "b"), ("total", "d"), ("total", "e")}
_FLAGS = {"type": "array", "items": {"type": "string"}}
_TEXT = {"type": ["string", "null"]}
_SCHEMAS = {
    "teks": _TEXT,
    "kode": _TEXT,
    "angka": {"type": ["number", "null"]},
    "uang": {"type": ["number", "null"]},
    "tanggal": _TEXT | {"description": "Format YYYY-MM-DD"},
    "jam": _TEXT | {"description": "Format HH:MM"},
    "tekanan": _TEXT | {"description": "Format sistolik/diastolik"},
    "yatidak": {"type": ["boolean", "null"]},
    "daftar": _FLAGS,
}


class DefinitionError(ValueError):
    pass


def mask_to_regex(mask: str) -> str:
    """'REG-9999' -> '^REG-\\d{4}$'. 9 is any digit, A any capital letter, a backslash keeps the next character."""
    units = []
    for escaped, char in re.findall(r"(\\?)(.)", mask):
        unit = char if escaped else {"9": r"\d", "A": "[A-Z]"}.get(char, char)
        if unit == char and char in r"\.^$*+?{}[]|()":
            unit = "\\" + char
        if units and units[-1][0] == unit:
            units[-1][1] += 1
        else:
            units.append([unit, 1])
    return "^" + "".join(u if n == 1 else f"{u}{{{n}}}" if u in (r"\d", "[A-Z]") else u * n for u, n in units) + "$"


# What the model is asked for; domain/money.py makes the number.
_MONEY_AS_WRITTEN = _TEXT | {"description": "Nominal persis seperti tertulis, dengan titik dan komanya"}


def _field_schema(f: dict, reading: bool = False) -> dict:
    if reading and f["type"] == "uang":
        return dict(_MONEY_AS_WRITTEN)
    if f["type"] == "pilihan":
        # "schema": the model can only answer with one of the options. Otherwise it writes what it sees.
        if f.get("outside") == "schema":
            return {"type": "string", "enum": list(f["options"])}
        # A value outside the list turns the page red, so the model is told the list.
        told = {"description": "Salah satu dari: " + ", ".join(f["options"])} if f.get("outside", "error") == "error" else {}
        return _TEXT | told
    return dict(_SCHEMAS[f["type"]])


def _rule(f: dict) -> dict | None:
    kind = f["type"]
    rule = None
    if kind == "tanggal":
        rule = {"rule": "date", "format": "%Y-%m-%d"}
    elif kind == "jam":
        rule = {"rule": "regex", "pattern": TIME}
    elif kind == "kode":
        rule = {"rule": "regex", "pattern": mask_to_regex(f["mask"])}
    elif kind == "tekanan":
        rule = {"rule": "blood_pressure", "systolic": SYSTOLIC, "diastolic": DIASTOLIC}
    elif kind == "angka" and ("min" in f or "max" in f):
        rule = {"rule": "range"} | {k: f[k] for k in ("min", "max") if k in f}
    elif kind == "pilihan" and f.get("outside") != "schema":
        rule = {"rule": "enum", "values": list(f["options"])}
        if f.get("outside") == "warning":
            rule["severity"] = "warning"
    if f.get("required"):
        rule = rule | {"required": True} if rule else {"rule": "required"}
    return rule


def _object(fields: list[dict], extra: dict | None = None, reading: bool = False) -> dict:
    properties = {f["key"]: _field_schema(f, reading) for f in fields} | (extra or {})
    return {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}


def _paths(d: dict) -> list[tuple[str, dict]]:
    return [(f"header_context.{f['key']}", f) for f in d["head"]] + [(f"extracted_records[].{f['key']}", f) for f in d["rows"]]


def _output_schema(d: dict, reading: bool = False) -> dict:
    top = {
        "document_type": {"type": "string", "enum": list(d["document_types"])},
        "page_number_detected": {"type": ["integer", "null"]},
        "header_context": _object(d["head"], reading=reading),
        "extracted_records": {"type": "array", "items": _object(d["rows"], {"field_flags": _FLAGS}, reading),
                              **({} if d["rows"] else {"maxItems": 0})},
    }
    return {"type": "object", "additionalProperties": False, "required": list(top), "properties": top}


def _check_problem(d: dict, c: dict) -> str | None:
    parts = CHECKS.get(c.get("kind"))
    if parts is None or c.keys() - parts.keys() - {"kind"}:
        return "cek hitungan tidak dikenal"
    for name, part in parts.items():
        if c.get(name) is None:
            if (c["kind"], name) not in _OPTIONAL:
                return "pilih semua isian yang dihitung"
        elif c[name] not in {f["key"] for f in d[part] if f["type"] in NUMBERS}:
            return f"{c[name]} bukan isian angka atau uang di {'kepala' if part == 'head' else 'tabel'}"
    return None


def _checks(d: dict) -> list[dict]:
    for c in d.get("checks", []):
        if problem := _check_problem(d, c):
            raise DefinitionError(f"{problem}: {c}")
    return [dict(c) for c in d.get("checks", [])]


def to_profile(name: str, version: int, d: dict) -> dict:
    """The profile used to read, check, show and export a page of this type."""
    try:
        money = [path for path, f in _paths(d) if f["type"] == "uang"]
        checks = _checks(d)
        labels = {path: f["label"] for path, f in _paths(d) if f.get("label")}
        return {
            "profile_name": name,
            "version": version,
            "project_id": d["project_id"],
            "project_name": d["title"],
            "schema_version": d["schema_version"],
            "allowed_document_types": list(d["document_types"]),
            "domain_instructions": d["hint"],
            **({"writing": d["writing"]} if d.get("writing", "tangan") != "tangan" else {}),
            **{k: d[k] for k in OPTIONS if k in d},
            "output_schema": _output_schema(d),
            **({"reading_schema": _output_schema(d, reading=True), "money_fields": money} if money else {}),
            **({"checks": checks} if checks else {}),
            **({"labels": labels} if labels else {}),
            "validation_rules": [{"path": path} | rule for path, f in _paths(d) if (rule := _rule(f))],
            "free_text_fields": [path for path, f in _paths(d) if f.get("free")],
        }
    except KeyError as e:
        raise DefinitionError(f"{name} versi {version}: {e} tidak ada atau tidak dikenal") from None


def _field_from(key: str, schema: dict, rule: dict | None, free: bool) -> dict:
    f, kind = {"key": key}, (rule or {}).get("rule")
    if schema.get("enum"):
        f |= {"type": "pilihan", "options": schema["enum"], "outside": "schema"}
    elif schema["type"] == "array":
        f["type"] = "daftar"
    elif "boolean" in schema["type"]:
        f["type"] = "yatidak"
    elif "number" in schema["type"]:
        f["type"] = "angka"
        if kind == "range":
            f |= {"min": rule["min"], "max": rule["max"]}
    elif kind == "date":
        f["type"] = "tanggal"
    elif kind == "blood_pressure":
        f["type"] = "tekanan"
    elif kind == "regex" and rule["pattern"] == TIME:
        f["type"] = "jam"
    elif kind == "regex":
        mask = re.sub(r"\\d\{(\d+)\}", lambda m: "9" * int(m[1]), rule["pattern"].removeprefix("^").removesuffix("$"))
        f |= {"type": "kode", "mask": mask}
    elif kind == "enum":
        f |= {"type": "pilihan", "options": rule["values"], "outside": rule.get("severity", "error")}
    else:
        f["type"] = "teks"
    if rule and (kind == "required" or rule.get("required")):
        f["required"] = True
    if free:
        f["free"] = True
    return f


def _same(a: dict, b: dict) -> bool:
    """Equal, also in the order of the schema's fields. The order of the rules only decides that of the messages."""
    def order(node):
        if isinstance(node, dict):
            return [(k, order(v)) for k, v in node.items()]
        return [order(v) for v in node] if isinstance(node, list) else node

    def plain(p: dict) -> dict:
        return {k: v for k, v in p.items() if k not in ("profile_name", "version", "output_schema")} | {
            "validation_rules": sorted(p.get("validation_rules", []), key=repr_rule),
            "free_text_fields": sorted(p.get("free_text_fields", []))}

    def repr_rule(r: dict) -> str:
        return repr(sorted(r.items()))

    return plain(a) == plain(b) and order(a["output_schema"]) == order(b["output_schema"])


def from_profile(name: str, profile: dict) -> dict:
    """The definition for a file in schemas/. Refused when it would not give exactly the same profile back."""
    try:
        schema = profile["output_schema"]["properties"]
        rules = {r["path"]: r for r in profile.get("validation_rules", [])}
        free = set(profile.get("free_text_fields", []))

        def fields(prefix: str, properties: dict) -> list[dict]:
            return [_field_from(k, v, rules.get(prefix + k), prefix + k in free)
                    for k, v in properties.items() if k != "field_flags"]

        d = {"title": profile["project_name"], "hint": profile.get("domain_instructions", ""),
             "document_types": profile["allowed_document_types"], "project_id": profile["project_id"],
             "schema_version": profile["schema_version"], **{k: profile[k] for k in OPTIONS if k in profile},
             "head": fields("header_context.", schema["header_context"]["properties"]),
             "rows": fields("extracted_records[].", schema["extracted_records"]["items"]["properties"])}
        same = _same(to_profile(name, 1, d), profile)
    except (KeyError, TypeError) as e:
        raise DefinitionError(f"{name}: tidak bisa dijadikan definisi jenis dokumen ({e})") from None
    if not same:
        raise DefinitionError(f"{name}: memuat aturan atau bentuk isian yang tidak dikenal definisi jenis dokumen")
    return d


# What an admin edits. Everything else in a definition stays as it is.

_OF_TYPE = {"pilihan": ("options", "outside"), "angka": ("min", "max"), "kode": ("mask",)}


def label_of(key: str) -> str:
    """For types from schemas/, which have no labels."""
    return (key[:1].upper() + key[1:]).replace("_", " ")


def slug(text: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()
    found = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[:MAX_LABEL].strip("_")
    return found if not found or found[0].isalpha() else f"isian_{found}"  # JavaScript moves keys like "2024" to the front


def editable(d: dict) -> dict:
    """The part of a definition an admin sees and sends back."""
    def field(f: dict) -> dict:
        out = {"key": f["key"], "label": f.get("label") or label_of(f["key"]), "type": f["type"],
               "required": bool(f.get("required"))}
        if f["type"] == "pilihan":
            out |= {"options": list(f["options"]), "outside": f.get("outside", "error")}
        return out | {k: f[k] for k in ("min", "max", "mask") if k in f}

    return {"title": d["title"], "writing": d.get("writing", "tangan"), "hint": d["hint"],
            "head": [field(f) for f in d["head"]], "rows": [field(f) for f in d["rows"]],
            "checks": [dict(c) for c in d.get("checks", [])]}


def _tidy_field(f: dict) -> dict:
    out = {"key": f.get("key") or slug(f["label"]), "label": " ".join(f["label"].split()), "type": f["type"],
           "required": bool(f.get("required"))}
    out |= {k: f[k] for k in _OF_TYPE.get(f["type"], ()) if f.get(k) is not None}
    if "options" in out:
        out["options"] = list(dict.fromkeys(o for o in (" ".join(o.split()) for o in out["options"]) if o))
    if f["type"] == "pilihan":
        out.setdefault("outside", "error")
    if "mask" in out:
        out["mask"] = out["mask"].strip()
    return out


def tidy(sent: dict, earlier: Iterable[dict] = ()) -> dict:
    """The sent definition with clean text and a key for every field. `earlier` holds all earlier versions.

    A key keeps its type for good, so one column never holds both numbers and text: a field that changed its type, or
    reuses the name of a removed field of another type, gets a new key ("harga_2"), also in the checks."""
    used: dict[str, dict[str, set[str]]] = {"head": {}, "rows": {}}
    for d in earlier:
        for part, keys in used.items():
            for f in d[part]:
                keys.setdefault(f["key"], set()).add(f["type"])
    out = {"title": " ".join(sent["title"].split()), "writing": sent["writing"], "hint": sent["hint"].strip()}
    renamed: dict[str, dict[str, str]] = {"head": {}, "rows": {}}
    for part, keys in used.items():
        fields = [_tidy_field(f) for f in sent[part]]
        # A field without a key is new. Its name may be the key of a field that has another label by now.
        taken = {f["key"] for f, raw in zip(fields, sent[part]) if raw.get("key")}
        for f, raw in zip(fields, sent[part]):
            key, n = f["key"], 2
            while key and (keys.get(f["key"], {f["type"]}) != {f["type"]}
                           or (f["key"] in taken and not (raw.get("key") and f["key"] == key))):
                f["key"], n = f"{key}_{n}", n + 1
            taken.add(f["key"])
            if raw.get("key") or key not in {r.get("key") for r in sent[part]}:  # a check means the field that has the key
                renamed[part][key] = f["key"]
        out[part] = fields
    out["checks"] = [{k: renamed[CHECKS[c["kind"]][k]].get(v, v) if k in CHECKS[c["kind"]] else v
                      for k, v in c.items() if v is not None} for c in sent["checks"]]
    return out


def problems(d: dict) -> list[dict]:
    """What is wrong with a tidied definition: [{"path": "rows[2].mask", "message"}], in the order of the form."""
    found = []

    def bad(path: str, message: str) -> None:
        found.append({"path": path, "message": message})

    if not d["title"] or not slug(d["title"]):
        bad("title", "Isi nama jenis dokumen.")
    elif len(d["title"]) > MAX_TITLE:
        bad("title", f"Nama paling panjang {MAX_TITLE} karakter.")
    if len(d["hint"]) > MAX_HINT:
        bad("hint", f"Petunjuk paling panjang {MAX_HINT} karakter.")
    if not d["head"] and not d["rows"]:
        bad("head", "Tambahkan paling sedikit satu isian.")
    for part, most in MAX_FIELDS.items():
        if len(d[part]) > most:
            bad(part, f"Paling banyak {most} {'isian kepala' if part == 'head' else 'kolom tabel'}.")
        labels, keys = set(), set()
        for i, f in enumerate(d[part]):
            at, name = f"{part}[{i}]", f["label"].casefold()
            if not name or not f["key"]:
                bad(f"{at}.label", "Isi nama isian.")
            elif len(f["label"]) > MAX_LABEL:
                bad(f"{at}.label", f"Nama isian paling panjang {MAX_LABEL} karakter.")
            elif name in labels or f["key"] in keys:
                bad(f"{at}.label", "Nama ini sudah dipakai isian lain.")
            elif not KEY.fullmatch(f["key"]) or f["key"] == "field_flags":
                bad(f"{at}.label", "Nama ini tidak bisa dipakai.")
            labels.add(name)
            keys.add(f["key"])
            if f["type"] == "pilihan":
                options = f.get("options") or []
                if len(options) < 2:
                    bad(f"{at}.options", "Isi paling sedikit dua pilihan.")
                elif len(options) > MAX_OPTIONS or max(map(len, options)) > MAX_LABEL:
                    bad(f"{at}.options", f"Paling banyak {MAX_OPTIONS} pilihan, masing-masing {MAX_LABEL} karakter.")
            elif f["type"] == "kode":
                mask = f.get("mask", "")
                if not re.search(r"[9A]", re.sub(r"\\.", "", mask)) or len(mask) > MAX_MASK:
                    bad(f"{at}.mask", "Tulis pola dengan 9 untuk angka dan A untuk huruf, misalnya REG-9999.")
            elif f["type"] == "angka" and "min" in f and "max" in f and f["min"] > f["max"]:
                bad(f"{at}.min", "Batas kecil melebihi batas besar.")
    if len(d["checks"]) > MAX_CHECKS:
        bad("checks", f"Paling banyak {MAX_CHECKS} cek hitungan.")
    for i, c in enumerate(d["checks"]):
        if problem := _check_problem(d, c):
            bad(f"checks[{i}]", problem[0].upper() + problem[1:] + ".")
    return found


def merge(previous: dict | None, d: dict, *, name: str, version: int) -> dict:
    """The definition to store: what the admin edits, and the rest from the version before it."""
    base = previous or {"document_types": [name, "lainnya"], "project_id": f"proj_{name}"}
    free = {(part, f["key"]) for part in ("head", "rows") for f in base.get(part, []) if f.get("free")}
    fields = {part: [f | ({"free": True} if (part, f["key"]) in free else {}) for f in d[part]] for part in ("head", "rows")}
    return base | d | fields | {"schema_version": str(version)}
