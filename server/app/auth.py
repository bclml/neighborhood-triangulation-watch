"""
Authentication helpers.

NOTE FOR CONTRIBUTORS
---------------------
Three kinds of credentials exist:

* **Admin password**: one per server (v1 keeps it simple for neighbourhood
  hosts). Hashed with scrypt from the standard library, so there are no extra
  dependencies. Logging in returns a random session token that the dashboard
  sends as `Authorization: Bearer <token>`. Only a sha256 of the token is
  stored.
* **Device tokens**: one per ESP32 node, created when the node is registered
  (the Phase 2 web flasher burns it into the device). Sent in every telemetry
  message as `auth_token`. Stored as a sha256 hash.
* **Guest key**: one per server, shown as a QR code for the Android app.
  It grants read-only access when `public_map_open` is false. Stored in
  clear, because the dashboard must be able to display it.

Federation keys live in `federation.py`.

Never log raw tokens or passwords.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from fastapi import Depends, Header, HTTPException, Query, Request

SESSION_TTL_S = 12 * 3600

# scrypt cost parameters. n=2**14 runs in ~50 ms on a Raspberry Pi 4.
_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def new_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, dk_hex = stored.split("$")
    except ValueError:
        return False
    dk = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), **_SCRYPT)
    # Constant-time compare so response timing reveals nothing.
    return hmac.compare_digest(dk.hex(), dk_hex)


# ---------------------------------------------------------------------------
# FastAPI dependencies. `request.app.state.ctx` is the AppContext (see main.py).
# ---------------------------------------------------------------------------


def create_session(db) -> str:
    token = new_token()
    db.execute(
        "INSERT INTO sessions(token_hash, expires) VALUES(?, ?)",
        (sha256(token), time.time() + SESSION_TTL_S),
    )
    return token


def session_valid(db, token: str | None) -> bool:
    if not token:
        return False
    row = db.one("SELECT expires FROM sessions WHERE token_hash=?", (sha256(token),))
    return bool(row and row["expires"] > time.time())


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def require_admin(request: Request, authorization: str | None = Header(default=None)) -> None:
    """Dependency: reject the request unless it carries a valid admin session."""
    db = request.app.state.ctx.db
    if not session_valid(db, _bearer(authorization)):
        raise HTTPException(status_code=401, detail="Admin login required")


def require_viewer(
    request: Request,
    key: str | None = Query(default=None, description="Guest key (from the QR code)"),
    authorization: str | None = Header(default=None),
) -> None:
    """Dependency for read-only public data.

    Passes if the map is open to everyone, OR the caller has the guest key,
    OR the caller is a logged-in admin.
    """
    ctx = request.app.state.ctx
    if ctx.db.get_setting("public_map_open"):
        return
    guest = ctx.db.get_setting("guest_key")
    if key and guest and hmac.compare_digest(key, guest):
        return
    if session_valid(ctx.db, _bearer(authorization)):
        return
    raise HTTPException(status_code=401, detail="Guest key required")


def is_admin_request(request: Request) -> bool:
    return session_valid(request.app.state.ctx.db, _bearer(request.headers.get("authorization")))


AdminDep = Depends(require_admin)
ViewerDep = Depends(require_viewer)
