"""Document types (document_types): every change is a new version, and each page keeps the one it was read with."""

import logging
from pathlib import Path

from ...domain.document_type import from_profile, to_profile
from ..schema_registry import load_profiles

log = logging.getLogger("ocr.document_types")


def _profile(row) -> dict:
    return to_profile(row["name"], row["version"], row["definition"])


async def seed(conn, schemas_dir: Path) -> None:
    """Files in schemas/ become version 1 of the types the database does not have yet. After that the database counts."""
    for name, profile in load_profiles(schemas_dir).items():
        definition = from_profile(name, profile)
        first = await conn.fetchval("SELECT definition FROM document_types WHERE name = $1 AND version = 1", name)
        if first is None:
            await conn.execute("INSERT INTO document_types (name, version, definition, created_by) VALUES ($1, 1, $2, 'system')",
                               name, definition)
        elif first != definition:
            log.warning("schemas/%s.json was changed after it was loaded into the database; the change is not used", name)


async def latest(pool) -> dict[str, dict]:
    """Name -> profile in its newest version, in order of name."""
    rows = await pool.fetch("SELECT DISTINCT ON (name) * FROM document_types ORDER BY name, version DESC")
    return {r["name"]: _profile(r) for r in sorted(rows, key=lambda r: r["name"])}


async def every_version(pool) -> dict[tuple[str, int], dict]:
    return {(r["name"], r["version"]): _profile(r) for r in await pool.fetch("SELECT * FROM document_types")}


def version_of(page) -> int | None:
    """The version a page was read with. None: not read yet, so the newest one applies.
    Pages read before versions existed used the files, which are version 1."""
    return page["profile_version"] or (1 if page["attempts"] else None)


async def of_page(pool, page) -> dict:
    row = await pool.fetchrow("""SELECT * FROM document_types WHERE name = $1 AND ($2::int IS NULL OR version = $2)
                                 ORDER BY version DESC LIMIT 1""", page["profile"], version_of(page))
    if row is None:
        raise LookupError(f"jenis dokumen {page['profile']} tidak ada di database")
    return _profile(row)
