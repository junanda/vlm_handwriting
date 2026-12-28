"""The commands an operator runs: accounts, audit check and photo retention."""

import io
import logging

import pytest

from app import auth, retention_cli, store, users

from .conftest import DB_URL
from .test_retention import age, photo
from .test_review import PW, done_page


@pytest.fixture
async def env(pool, settings, monkeypatch):
    """The commands open their own connection; point it at this test's schema."""
    schema = await pool.fetchval("SELECT current_schema()")
    monkeypatch.setenv("DATABASE_URL", f"{DB_URL}?search_path={schema}")
    monkeypatch.setenv("UPLOAD_DIR", str(settings.upload_dir))
    monkeypatch.setenv("PHOTO_RETENTION_DAYS", "30")


def type_password(monkeypatch, pw):
    monkeypatch.setattr("sys.stdin", io.StringIO(pw + "\n"))


async def test_account_life_cycle(env, pool, monkeypatch, capsys):
    type_password(monkeypatch, PW)
    assert await users.main(["add", "rina", "--projects", "logbook_operasional", "--password-stdin"]) == 0
    assert await auth.authenticate(pool, "rina", PW)

    type_password(monkeypatch, PW)
    with pytest.raises(SystemExit, match="sudah ada"):
        await users.main(["add", "rina", "--password-stdin"])
    with pytest.raises(SystemExit, match="profil tidak dikenal"):
        await users.main(["add", "budi", "--projects", "salah", "--password-stdin"])
    type_password(monkeypatch, "pendek")
    with pytest.raises(SystemExit, match="minimal"):
        await users.main(["add", "budi", "--password-stdin"])

    token = await auth.open_session(pool, "rina", 1)
    type_password(monkeypatch, PW + "-baru")
    assert await users.main(["passwd", "rina", "--password-stdin"]) == 0
    assert await auth.session_user(pool, token) is None
    assert await auth.authenticate(pool, "rina", PW + "-baru")

    capsys.readouterr()
    assert await users.main(["list"]) == 0
    assert capsys.readouterr().out.split() == ["rina", "reviewer", "aktif", "logbook_operasional"]

    token = await auth.open_session(pool, "rina", 1)
    assert await users.main(["disable", "rina"]) == 0
    assert await auth.session_user(pool, token) is None
    assert await auth.authenticate(pool, "rina", PW + "-baru") is None
    await users.main(["list"])
    assert "nonaktif" in capsys.readouterr().out

    actions = [r["action"] for r in await pool.fetch("SELECT action FROM audit_log ORDER BY id")]
    assert actions == ["user_add", "user_passwd", "user_disable"]
    assert await users.main(["verify-audit"]) == 0
    assert "3 baris diperiksa: rantai hash utuh" in capsys.readouterr().out


async def test_retention_command(env, pool, settings, caplog):
    caplog.set_level(logging.INFO)
    pid = await done_page(pool, settings)
    await age(pool, pid, 31, "approved")
    assert await retention_cli.main(["--dry-run"]) == 0
    assert photo(settings, pid).exists() and "1 foto akan dihapus" in caplog.text
    assert await retention_cli.main([]) == 0
    assert not photo(settings, pid).exists()
    assert (await store.get_page(pool, pid))["photo_deleted_at"] is not None

    outside = await done_page(pool, settings)
    await age(pool, outside, 31, "approved")
    await pool.execute("UPDATE pages SET path = '/etc/hosts' WHERE page_id = $1", outside)
    assert await retention_cli.main(["--dry-run"]) == 1
