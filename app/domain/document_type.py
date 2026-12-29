"""What a document type holds (docs/rencana-jenis-dokumen.md) and the profile the rest of the code works with.

A definition lists its fields in arrays, because jsonb does not keep the order of object keys and that order decides
the columns in the form and the export, and what the model reads first. The JSON Schema, the validation rules and the
list of free-text fields are made from it here:

    {"title", "hint", "document_types": [...], "project_id", "schema_version", <the keys in OPTIONS>,
     "head": [field, ...], "rows": [field, ...], "checks"?: [check, ...]}
    field: {"key", "type", "required"?, "free"?, and per type "options" and "outside", "min" and "max", or "mask"}
    check: one of these, with keys of number fields (see validator.check_sums)
        {"kind": "kali", "a", "b", "c"}         a x b = c in every row
        {"kind": "jumlah", "a", "c"}            column a added up = c in the head
        {"kind": "total", "a", "b"?, "d"?, "c"} a - b + d = c in the head
"""

import re

OPTIONS = ("lora_adapter", "self_consistency", "queue_priority", "pipeline", "photo_retention_days")
TIME = r"^([01]\d|2[0-3]):[0-5]\d$"
SYSTOLIC, DIASTOLIC = [70, 250], [40, 150]
NUMBERS = ("angka", "uang")
CHECKS = {"kali": {"a": "rows", "b": "rows", "c": "rows"}, "jumlah": {"a": "rows", "c": "head"},
          "total": {"a": "head", "b": "head", "d": "head", "c": "head"}}
_OPTIONAL = {("total", "b"), ("total", "d")}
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
        return {"type": "string", "enum": list(f["options"])} if f.get("outside") == "schema" else dict(_TEXT)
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
    elif kind == "angka" and "min" in f:
        rule = {"rule": "range", "min": f["min"], "max": f["max"]}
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
        "extracted_records": {"type": "array", "items": _object(d["rows"], {"field_flags": _FLAGS}, reading)},
    }
    return {"type": "object", "additionalProperties": False, "required": list(top), "properties": top}


def _checks(d: dict) -> list[dict]:
    numbers = {part: {f["key"] for f in d[part] if f["type"] in NUMBERS} for part in ("head", "rows")}
    for c in d.get("checks", []):
        parts = CHECKS.get(c.get("kind"))
        if parts is None or c.keys() - parts.keys() - {"kind"}:
            raise DefinitionError(f"cek hitungan tidak dikenal: {c}")
        for name, part in parts.items():
            if c.get(name) not in numbers[part] and not (c.get(name) is None and (c["kind"], name) in _OPTIONAL):
                raise DefinitionError(f"cek hitungan {c['kind']}: {c.get(name)} bukan isian angka atau uang di {part}")
    return [dict(c) for c in d.get("checks", [])]


def to_profile(name: str, version: int, d: dict) -> dict:
    """The profile used to read, check, show and export a page of this type."""
    try:
        money = [path for path, f in _paths(d) if f["type"] == "uang"]
        checks = _checks(d)
        return {
            "profile_name": name,
            "version": version,
            "project_id": d["project_id"],
            "project_name": d["title"],
            "schema_version": d["schema_version"],
            "allowed_document_types": list(d["document_types"]),
            "domain_instructions": d["hint"],
            **{k: d[k] for k in OPTIONS if k in d},
            "output_schema": _output_schema(d),
            **({"reading_schema": _output_schema(d, reading=True), "money_fields": money} if money else {}),
            **({"checks": checks} if checks else {}),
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
