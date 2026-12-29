"""Loads the profiles in schemas/*.json: the document types a new database starts with (db/document_types.py).

The service reads them from the database. Only the scripts, which work without one, use these files directly.
"""

import json
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

from ..config import get_settings

PIPELINES = ("pola1", "pola2")
REQUIRED_KEYS = {"project_id", "project_name", "schema_version", "allowed_document_types", "output_schema"}


class SchemaProfileError(ValueError):
    pass


def _check_profile(name: str, profile: dict) -> None:
    missing = REQUIRED_KEYS - profile.keys()
    if missing:
        raise SchemaProfileError(f"{name}: missing keys {sorted(missing)}")
    Draft202012Validator.check_schema(profile["output_schema"])
    days = profile.get("photo_retention_days", 0)
    if days is not None and (isinstance(days, bool) or not isinstance(days, (int, float)) or days < 0):
        raise SchemaProfileError(f"{name}: photo_retention_days must be a number >= 0 or null (keep forever)")
    if profile.get("pipeline", "pola1") not in PIPELINES:
        raise SchemaProfileError(f"{name}: pipeline must be one of {PIPELINES}")
    doc_type_enum = profile["output_schema"]["properties"]["document_type"].get("enum")
    if doc_type_enum and set(doc_type_enum) != set(profile["allowed_document_types"]):
        raise SchemaProfileError(f"{name}: document_type enum differs from allowed_document_types")


@lru_cache
def load_profiles(schemas_dir: Path | None = None) -> dict[str, dict]:
    schemas_dir = schemas_dir or get_settings().schemas_dir
    profiles = {}
    for path in sorted(Path(schemas_dir).glob("*.json")):
        profile = json.loads(path.read_text(encoding="utf-8"))
        _check_profile(path.name, profile)
        profile["profile_name"] = path.stem
        profiles[path.stem] = profile
    return profiles


def get_profile(name_or_project_id: str) -> dict:
    profiles = load_profiles()
    if name_or_project_id in profiles:
        return profiles[name_or_project_id]
    for profile in profiles.values():
        if profile["project_id"] == name_or_project_id:
            return profile
    raise KeyError(f"Unknown schema profile: {name_or_project_id}. Available: {sorted(profiles)}")
