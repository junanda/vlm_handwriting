"""Manage review accounts and check the audit log.

    uv run python -m app.users add NAME [--role reviewer|admin] [--projects catatan_kesehatan,logbook_operasional]
    uv run python -m app.users passwd NAME
    uv run python -m app.users disable NAME
    uv run python -m app.users list
    uv run python -m app.users verify-audit

The password is asked on the terminal, or read from stdin with --password-stdin.
"""

import argparse
import asyncio
import getpass
import sys

import asyncpg

from . import audit, auth, store
from .config import get_settings
from .schema_registry import load_profiles


def read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Password: ")
    if first != getpass.getpass("Ulangi password: "):
        sys.exit("password tidak sama")
    return first


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.users")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("name")
    a.add_argument("--role", choices=auth.ROLES, default="reviewer")
    a.add_argument("--projects", default="", help="profil dipisah koma; admin melihat semua")
    a.add_argument("--password-stdin", action="store_true")
    pw = sub.add_parser("passwd")
    pw.add_argument("name")
    pw.add_argument("--password-stdin", action="store_true")
    sub.add_parser("disable").add_argument("name")
    sub.add_parser("list")
    sub.add_parser("verify-audit")
    args = ap.parse_args(argv)

    s = get_settings()
    pool = await store.connect(s.database_url)
    try:
        if args.cmd == "add":
            projects = [p for p in args.projects.split(",") if p]
            unknown = set(projects) - set(load_profiles(s.schemas_dir))
            if unknown:
                sys.exit(f"profil tidak dikenal: {sorted(unknown)}")
            await auth.add_user(pool, args.name, read_password(args.password_stdin), args.role, projects)
            await audit.record(pool, "cli", "user_add", detail={"user": args.name, "role": args.role,
                                                                  "projects": projects})
            print(f"akun {args.name} dibuat")
        elif args.cmd == "passwd":
            if not await auth.set_password(pool, args.name, read_password(args.password_stdin)):
                sys.exit(f"akun {args.name} tidak ada")
            await audit.record(pool, "cli", "user_passwd", detail={"user": args.name})
            print("password diganti; sesi lama ditutup")
        elif args.cmd == "disable":
            await pool.execute("UPDATE users SET active = false WHERE username = $1", args.name)
            await pool.execute("DELETE FROM sessions WHERE username = $1", args.name)
            await audit.record(pool, "cli", "user_disable", detail={"user": args.name})
            print(f"akun {args.name} dinonaktifkan")
        elif args.cmd == "list":
            for r in await pool.fetch("SELECT username, role, projects, active FROM users ORDER BY username"):
                print(f"{r['username']:<20} {r['role']:<9} {'aktif' if r['active'] else 'nonaktif':<9} "
                      f"{','.join(r['projects']) or '-'}")
        else:
            ok, bad, n = await audit.verify(pool)
            print(f"{n} baris diperiksa: " + ("rantai hash utuh" if ok else f"RUSAK mulai baris id {bad}"))
            return 0 if ok else 1
    except ValueError as e:
        sys.exit(str(e))
    except asyncpg.UniqueViolationError:
        sys.exit(f"akun {args.name} sudah ada")
    finally:
        await pool.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
