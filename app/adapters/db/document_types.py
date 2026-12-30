"""Document types (document_types): every change is a new version, and each page keeps the one it was read with."""

import logging
from pathlib import Path

from ...domain.document_type import from_profile, to_profile
from ..schema_registry import load_profiles
from . import audit

log = logging.getLogger("ocr.document_types")


def _profile(row) -> dict:
    return to_profile(row["name"], row["version"], row["definition"]) | {"active": row["active"]}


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
    """Name -> profile in its newest version, in order of name. Archived types are in it with active = False."""
    rows = await pool.fetch("SELECT DISTINCT ON (name) * FROM document_types ORDER BY name, version DESC")
    return {r["name"]: _profile(r) for r in sorted(rows, key=lambda r: r["name"])}


async def every_version(pool) -> dict[tuple[str, int], dict]:
    return {(r["name"], r["version"]): _profile(r) for r in await pool.fetch("SELECT * FROM document_types")}


async def versions(pool, name: str) -> list:
    """The stored rows of one type, newest first."""
    return await pool.fetch("SELECT * FROM document_types WHERE name = $1 ORDER BY version DESC", name)


async def newest_rows(pool) -> list:
    return await pool.fetch("""SELECT DISTINCT ON (name) *, (SELECT count(*) FROM pages p WHERE p.profile = d.name) AS pages
                               FROM document_types d ORDER BY name, version DESC""")


async def page_count(pool, name: str) -> int:
    return await pool.fetchval("SELECT count(*) FROM pages WHERE profile = $1", name)


async def add(pool, name: str, *, base: int, definition: dict, active: bool, username: str, action: str,
              detail: dict) -> int | None:
    """Save the version after `base` (0: a new type) with its audit entry. None when someone else saved one first."""
    async with pool.acquire() as conn, conn.transaction():
        version = await conn.fetchval(
            """INSERT INTO document_types (name, version, definition, active, created_by)
               SELECT $1, $2 + 1, $3, $4, $5
               WHERE COALESCE((SELECT max(version) FROM document_types WHERE name = $1), 0) = $2
               ON CONFLICT DO NOTHING RETURNING version""", name, base, definition, active, username)
        if version is not None:
            await audit.record(conn, username, action, detail={"type": name, "version": version} | detail)
        return version


async def reviewers(pool, name: str) -> list:
    """Active validators, and whether each may open pages of this type. Admins open everything."""
    return await pool.fetch("""SELECT username, $1 = ANY(projects) AS allowed FROM users
                               WHERE role = 'reviewer' AND active ORDER BY username""", name)


async def validators(pool) -> list[str]:
    return [r["username"] for r in await pool.fetch(
        "SELECT username FROM users WHERE role = 'reviewer' AND active ORDER BY username")]


async def set_reviewers(pool, name: str, usernames: list[str], *, by: str) -> None:
    """Exactly these active validators may open the type. Their other types stay as they are."""
    async with pool.acquire() as conn, conn.transaction():
        added = await conn.fetch("""UPDATE users SET projects = array_append(projects, $1)
                                    WHERE role = 'reviewer' AND active AND username = ANY($2) AND NOT $1 = ANY(projects)
                                    RETURNING username""", name, usernames)
        removed = await conn.fetch("""UPDATE users SET projects = array_remove(projects, $1)
                                      WHERE role = 'reviewer' AND active AND NOT username = ANY($2) AND $1 = ANY(projects)
                                      RETURNING username""", name, usernames)
        if added or removed:
            await audit.record(conn, by, "document_type_reviewers", detail={
                "type": name, "added": sorted(r["username"] for r in added), "removed": sorted(r["username"] for r in removed)})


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
