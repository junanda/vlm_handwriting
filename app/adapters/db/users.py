"""Reviewer accounts and sessions for the review UI.

Passwords are hashed with scrypt. A session is a random token in an HttpOnly cookie; only its
sha256 is stored, so a database dump does not give working sessions.
"""

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
ROLES = ("reviewer", "admin")
MIN_PASSWORD = 10


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${b64(salt)}${b64(key)}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, key = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, base64.b64decode(key))


# Spent on unknown usernames too, so response time does not reveal which accounts exist.
_DUMMY = hash_password(secrets.token_hex(8))


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def add_user(pool, username: str, password: str, role: str = "reviewer", projects: list[str] = ()) -> None:
    if role not in ROLES:
        raise ValueError(f"role harus salah satu dari {ROLES}")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"password minimal {MIN_PASSWORD} karakter")
    await pool.execute(
        "INSERT INTO users (username, password_hash, role, projects) VALUES ($1, $2, $3, $4)",
        username, hash_password(password), role, list(projects))


async def set_password(pool, username: str, password: str) -> bool:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"password minimal {MIN_PASSWORD} karakter")
    done = await pool.execute("UPDATE users SET password_hash = $2 WHERE username = $1", username,
                              hash_password(password))
    await pool.execute("DELETE FROM sessions WHERE username = $1", username)
    return done.endswith("1")


async def authenticate(pool, username: str, password: str):
    row = await pool.fetchrow("SELECT * FROM users WHERE username = $1 AND active", username)
    ok = check_password(password, row["password_hash"] if row else _DUMMY)
    return row if row and ok else None


async def open_session(pool, username: str, hours: float) -> str:
    token = secrets.token_urlsafe(32)
    await pool.execute("DELETE FROM sessions WHERE expires_at < now()")
    await pool.execute("INSERT INTO sessions (token_hash, username, expires_at) VALUES ($1, $2, $3)",
                       _token_hash(token), username, datetime.now(timezone.utc) + timedelta(hours=hours))
    return token


async def session_user(pool, token: str | None):
    if not token:
        return None
    return await pool.fetchrow(
        """SELECT u.* FROM sessions s JOIN users u USING (username)
           WHERE s.token_hash = $1 AND s.expires_at > now() AND u.active""", _token_hash(token))


async def close_session(pool, token: str | None) -> None:
    if token:
        await pool.execute("DELETE FROM sessions WHERE token_hash = $1", _token_hash(token))


def can_open(user, profile: str) -> bool:
    return user["role"] == "admin" or profile in user["projects"]


async def disable_user(pool, username: str) -> None:
    await pool.execute("UPDATE users SET active = false WHERE username = $1", username)
    await pool.execute("DELETE FROM sessions WHERE username = $1", username)


async def list_users(pool) -> list:
    return await pool.fetch("SELECT username, role, projects, active FROM users ORDER BY username")
