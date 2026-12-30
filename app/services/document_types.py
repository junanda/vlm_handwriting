"""Document types from the dashboard (docs/rencana-jenis-dokumen.md): add, change, archive, and who may check them.
Every change is a new version, and pages keep the version they were read with, so nothing here can damage data."""

from ..adapters.db import document_types as store
from ..domain.document_type import editable, merge, problems, slug, tidy, to_profile


class Refused(Exception):
    """str() is the message for the admin; `errors` says which fields of the form it is about."""

    def __init__(self, message: str, errors: list[dict] | None = None):
        super().__init__(message)
        self.errors = errors or []


class Invalid(Refused):
    pass


class Conflict(Refused):
    pass


class Unknown(Refused):
    pass


async def _rows(pool, name: str) -> list:
    rows = await store.versions(pool, name)
    if not rows:
        raise Unknown("jenis dokumen tidak ditemukan")
    return rows


async def listing(pool) -> list[dict]:
    return [{"name": r["name"], "title": r["definition"]["title"], "version": r["version"], "active": r["active"],
             "pages": r["pages"], "head": len(r["definition"]["head"]), "rows": len(r["definition"]["rows"])}
            for r in await store.newest_rows(pool)]


async def view(pool, name: str, version: int | None = None) -> dict:
    """One type as the form shows it, in its newest version or an earlier one."""
    rows = await _rows(pool, name)
    shown = next((r for r in rows if version in (None, r["version"])), None)
    if shown is None:
        raise Unknown(f"versi {version} tidak ditemukan")
    return {"name": name, "version": shown["version"], "latest": rows[0]["version"], "active": rows[0]["active"],
            "pages": await store.page_count(pool, name), "definition": editable(shown["definition"]),
            "reviewers": [dict(r) for r in await store.reviewers(pool, name)],
            "history": [{"version": r["version"], "at": r["created_at"].isoformat(timespec="seconds"), "by": r["created_by"],
                         "active": r["active"]} for r in rows]}


def _fields(d: dict) -> set[str]:
    return {f"{part}.{f['key']}" for part in ("head", "rows") for f in d[part]}


async def _save(pool, username: str, name: str, base: int, sent: dict, earlier: list) -> int:
    d = tidy(sent, [r["definition"] for r in earlier])
    errors = problems(d)
    titles = {r["definition"]["title"].casefold() for r in await store.newest_rows(pool) if r["name"] != name}
    if d["title"].casefold() in titles:
        errors.insert(0, {"path": "title", "message": "Nama ini sudah dipakai jenis dokumen lain."})
    if errors:
        raise Invalid("ada isian yang perlu diperbaiki", errors)
    before = earlier[0]["definition"] if earlier else None
    if before and editable(before) == d:
        raise Invalid("tidak ada yang berubah")
    definition = merge(before, d, name=name, version=base + 1)
    to_profile(name, base + 1, definition)  # whatever is stored can be read again
    was, now = _fields(before) if before else set(), _fields(d)
    version = await store.add(pool, name, base=base, definition=definition, active=earlier[0]["active"] if earlier else True,
                              username=username, action="document_type_save",
                              detail={"added": sorted(now - was), "removed": sorted(was - now)})
    if version is None:
        raise Conflict("jenis dokumen ini baru saja diubah oleh admin lain; muat ulang untuk melihat versinya")
    return version


async def create(pool, username: str, sent: dict) -> str:
    """Returns the name of the new type, made from its title and never changed afterwards."""
    name = slug(sent["title"])
    if name and (name == "lainnya" or await store.versions(pool, name)):
        raise Invalid("ada isian yang perlu diperbaiki",
                      [{"path": "title", "message": "Nama ini sudah dipakai jenis dokumen lain."}])
    await _save(pool, username, name, 0, sent, [])
    return name


def _still(rows: list, base: int) -> None:
    if rows[0]["version"] != base:
        raise Conflict(f"jenis dokumen ini baru saja diubah oleh {rows[0]['created_by']}; muat ulang untuk melihat versinya")


async def save(pool, username: str, name: str, base: int, sent: dict) -> None:
    rows = await _rows(pool, name)
    _still(rows, base)
    await _save(pool, username, name, base, sent, rows)


async def set_active(pool, username: str, name: str, base: int, active: bool) -> None:
    """Archive a type or use it again. Its pages, and photos still waiting on a phone, are kept and read as before."""
    rows = await _rows(pool, name)
    _still(rows, base)
    if rows[0]["active"] == active:
        raise Invalid("tidak ada yang berubah")
    if await store.add(pool, name, base=base, definition=rows[0]["definition"], active=active, username=username,
                       action="document_type_archive", detail={"active": active}) is None:
        raise Conflict("jenis dokumen ini baru saja diubah oleh admin lain; muat ulang untuk melihat versinya")


async def set_reviewers(pool, username: str, name: str, usernames: list[str]) -> None:
    await _rows(pool, name)
    known = {r["username"] for r in await store.reviewers(pool, name)}
    if unknown := sorted(set(usernames) - known):
        raise Invalid(f"bukan validator aktif: {', '.join(unknown)}")
    await store.set_reviewers(pool, name, usernames, by=username)
