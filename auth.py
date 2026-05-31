"""
auth.py
-------
User store + password hashing for v2.2.

Storage
    users.json at the project root. Each entry:
        {
          "id":            "u_abcd1234",
          "email":         "admin@school.local",
          "name":          "Site Administrator",
          "role":          "admin",          # admin | teacher | parent | student
          "password_hash": "pbkdf2_sha256$200000$<salt_b64>$<dk_b64>",
          "created_at":    "ISO-8601",
          "must_change_password": true | false,
        }

    Users are GLOBAL (not per academic year), so they live outside the
    year-scoped Excel workbooks.

Hashing
    Stdlib only — no bcrypt / passlib dependency. PBKDF2-HMAC-SHA256
    with 200,000 iterations. Salt is 16 random bytes per user.
    Compare uses hmac.compare_digest to defeat timing attacks.

Bootstrap
    On the first call to load_users(), if users.json is missing, we
    seed one default admin: ``admin@school.local`` / ``change-me`` and
    flag it with ``must_change_password: true``. The Flask startup logs
    a WARNING with the credentials so the operator sees them once.

Concurrency
    A single threading.Lock guards reads + writes; the file is
    small (KB scale) and updates are infrequent (only on user add /
    password change), so we save the whole document atomically via
    a tmp file + os.replace each time.

CLI
    Run ``python -m auth add-user EMAIL PASSWORD ROLE`` from the
    project root to create a user from the terminal.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


# --- Storage ----------------------------------------------------------------

BASE_DIR: Path = Path(__file__).resolve().parent
USERS_PATH: Path = BASE_DIR / "users.json"

# RLock — add_user() and set_password() hold the lock and then call
# load_users() which acquires the same lock. RLock allows the same
# thread to re-enter without deadlocking.
_users_lock = threading.RLock()


VALID_ROLES: tuple[str, ...] = ("admin", "teacher", "parent", "student")


class AuthError(ValueError):
    """User-facing auth failure (bad creds, role missing, etc.)."""


# --- Hashing ----------------------------------------------------------------

_PBKDF2_ITERS = 200_000
_HASH_PREFIX = "pbkdf2_sha256"


def hash_password(plain: str) -> str:
    if not isinstance(plain, str) or len(plain) == 0:
        raise AuthError("Password is required.")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"),
                             salt, _PBKDF2_ITERS)
    return (
        f"{_HASH_PREFIX}${_PBKDF2_ITERS}$"
        f"{base64.b64encode(salt).decode()}$"
        f"{base64.b64encode(dk).decode()}"
    )


def verify_password(plain: str, stored: str) -> bool:
    if not stored or not isinstance(stored, str):
        return False
    try:
        algo, iters_s, salt_b64, dk_b64 = stored.split("$", 3)
    except ValueError:
        return False
    if algo != _HASH_PREFIX:
        return False
    try:
        iters = int(iters_s)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
    except (TypeError, ValueError):
        return False
    candidate = hashlib.pbkdf2_hmac("sha256",
                                    plain.encode("utf-8"), salt, iters)
    return hmac.compare_digest(candidate, expected)


# --- User store -------------------------------------------------------------

def _atomic_write(payload: dict) -> None:
    tmp = USERS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    os.replace(tmp, USERS_PATH)


def _seed_default_admin() -> dict:
    default_pw = "change-me"
    user = {
        "id":            "u_" + secrets.token_hex(6),
        "email":         "admin@school.local",
        "name":          "Site Administrator",
        "role":          "admin",
        "password_hash": hash_password(default_pw),
        "created_at":    datetime.now().replace(microsecond=0).isoformat(),
        "must_change_password": True,
    }
    payload = {"users": [user]}
    _atomic_write(payload)
    logger.warning(
        "users.json seeded with default admin: %s / %s — "
        "change the password immediately.",
        user["email"], default_pw,
    )
    return payload


def load_users() -> dict:
    """Return the parsed users.json document. Bootstraps on first run."""
    with _users_lock:
        if not USERS_PATH.exists():
            return _seed_default_admin()
        # Treat a zero-byte file as missing — we deliberately allow
        # this re-seed because the operator (or a crash mid-write)
        # is the only way to get there and rejecting locks the app
        # out completely.
        try:
            if USERS_PATH.stat().st_size == 0:
                return _seed_default_admin()
        except OSError:
            pass
        try:
            with USERS_PATH.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or "users" not in data:
                raise ValueError("users.json missing 'users' key")
            return data
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            # If a non-empty users.json is malformed, refuse to seed
            # (we'd risk masking real data loss). Surface a clean
            # error and let the operator restore from backup.
            raise AuthError(
                f"users.json unreadable: {exc}. "
                f"Restore from backup or delete the file to re-seed."
            )


def find_by_email(email: str) -> Optional[dict]:
    if not email:
        return None
    target = email.strip().lower()
    try:
        users = load_users()["users"]
    except AuthError as exc:
        logger.error("users.json unreadable in find_by_email: %s", exc)
        return None
    for u in users:
        if str(u.get("email", "")).strip().lower() == target:
            return u
    return None


def find_by_id(user_id: str) -> Optional[dict]:
    if not user_id:
        return None
    try:
        users = load_users()["users"]
    except AuthError as exc:
        # A corrupted users.json should NOT 500 every request — that
        # locks the operator out. Log loudly and treat as "no user
        # found" so endpoints surface a clean 401 instead.
        logger.error("users.json unreadable in find_by_id: %s", exc)
        return None
    for u in users:
        if u.get("id") == user_id:
            return u
    return None


def public_user(user: dict) -> dict:
    """Strip secrets before returning a user to the frontend."""
    name = (user.get("name") or "").strip()
    return {
        "id":       user.get("id"),
        "email":    user.get("email"),
        "name":     name,
        "initials": _initials(name),
        "role":     user.get("role"),
        "must_change_password": bool(user.get("must_change_password")),
    }


def _initials(name: str) -> str:
    parts = [p for p in (name or "").split() if p]
    if not parts:
        return "·"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


# --- Write paths ------------------------------------------------------------

def add_user(*, email: str, name: str, password: str, role: str) -> dict:
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        raise AuthError("A valid email is required.")
    if role not in VALID_ROLES:
        raise AuthError(f"Role must be one of {', '.join(VALID_ROLES)}.")
    with _users_lock:
        data = load_users()  # may seed if missing
        for u in data["users"]:
            if str(u.get("email", "")).strip().lower() == email:
                raise AuthError(f"User '{email}' already exists.")
        user = {
            "id":            "u_" + secrets.token_hex(6),
            "email":         email,
            "name":          (name or email).strip(),
            "role":          role,
            "password_hash": hash_password(password),
            "created_at":    datetime.now().replace(microsecond=0).isoformat(),
            "must_change_password": False,
        }
        data["users"].append(user)
        _atomic_write(data)
        logger.info("Added user %s (%s)", email, role)
        return public_user(user)


def set_password(
    user_id: str,
    new_password: str,
    *,
    must_change_on_next_login: bool = False,
) -> None:
    """
    Set a user's password.

    ``must_change_on_next_login`` lets an admin issue a temporary
    password that the operator is required to rotate on first login —
    useful when delivering credentials by an out-of-band channel
    (printed letter, SMS) where the issuer should not retain the
    plaintext.
    """
    if not new_password or len(new_password) < 6:
        raise AuthError("Password must be at least 6 characters.")
    with _users_lock:
        data = load_users()
        for u in data["users"]:
            if u.get("id") == user_id:
                u["password_hash"] = hash_password(new_password)
                u["must_change_password"] = bool(must_change_on_next_login)
                _atomic_write(data)
                return
        raise AuthError("User not found.")


def list_all_users() -> list[dict]:
    """Return every user as a public dict (no password hashes)."""
    try:
        data = load_users()
    except AuthError:
        return []
    return [public_user(u) for u in data["users"]]


def delete_user(user_id: str) -> bool:
    """Remove a user by id. Refuses to delete the last admin so the
    operator can't lock themselves out of the system.

    Returns True if a row was removed, False if user_id wasn't found.
    Raises AuthError if deletion would leave zero active admins.
    """
    with _users_lock:
        data = load_users()
        users = data["users"]
        target = next((u for u in users if u.get("id") == user_id), None)
        if target is None:
            return False
        if target.get("role") == "admin":
            remaining_admins = sum(
                1 for u in users
                if u.get("role") == "admin" and u.get("id") != user_id
            )
            if remaining_admins == 0:
                raise AuthError(
                    "Refusing to delete the last admin — promote another "
                    "user to admin first."
                )
        data["users"] = [u for u in users if u.get("id") != user_id]
        _atomic_write(data)
        logger.info("Deleted user %s", target.get("email"))
        return True


# --- CLI --------------------------------------------------------------------

def _main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "add-user":
        if len(argv) != 5:
            print("usage: python -m auth add-user EMAIL PASSWORD ROLE",
                  file=sys.stderr)
            return 2
        try:
            user = add_user(
                email=argv[2],
                password=argv[3],
                role=argv[4],
                name=argv[2].split("@")[0],
            )
        except AuthError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(user, indent=2))
        return 0

    if len(argv) >= 2 and argv[1] == "set-password":
        if len(argv) != 4:
            print("usage: python -m auth set-password EMAIL NEW_PASSWORD",
                  file=sys.stderr)
            return 2
        target = find_by_email(argv[2])
        if not target:
            print("error: user not found.", file=sys.stderr)
            return 1
        try:
            set_password(target["id"], argv[3])
        except AuthError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"ok: password updated for {argv[2]}")
        return 0

    print(
        "auth.py — user store CLI\n"
        "  python -m auth add-user EMAIL PASSWORD ROLE\n"
        "  python -m auth set-password EMAIL NEW_PASSWORD\n"
        f"  ROLE in: {', '.join(VALID_ROLES)}",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
