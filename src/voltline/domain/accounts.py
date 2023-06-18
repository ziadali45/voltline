"""Customer account status and API keys.

API keys are generated with ``secrets``, stored only as SHA-256 hashes,
shown once at issue, and verified with ``hmac.compare_digest``. The
hash column is a hidden spec field, so it cannot leak through record
rendering, JSON export or the audit trail. Scopes are a closed set;
unknown scopes are refused at issue time, not ignored.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime

from voltline.domain.common import apply, as_str, insert, load, require_status
from voltline.errors import ConflictError, ValidationError
from voltline.specs_people import API_KEY_SCOPES
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, now_utc, parse_ts

KEY_PREFIX = "vlk_"


def set_customer_status(
    conn: sqlite3.Connection, customer_id: int, target: str, *, actor: str
) -> Record:
    allowed = {
        "suspended": ("active",),
        "active": ("suspended",),
        "closed": ("active", "suspended"),
    }
    if target not in allowed:
        raise ValidationError(f"unknown customer target {target!r}", code="bad_target")
    with transaction(conn):
        customer = load(conn, "customer", customer_id)
        require_status(customer, "customer", allowed[target], f"mark {target}")
        if target == "closed":
            active = conn.execute(
                "SELECT COUNT(*) AS n FROM sessions"
                " WHERE customer_id = ? AND status = 'active'",
                (customer_id,),
            ).fetchone()
            if int(active["n"]):
                raise ConflictError(
                    f"customer {customer_id} has an active session", code="session_active"
                )
        return apply(conn, "customer", customer_id, {"status": target}, actor=actor
        )


def _hash_key(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def issue_api_key(
    conn: sqlite3.Connection,
    *,
    actor: str,
    label: str,
    customer_id: int | None = None,
    scopes: tuple[str, ...] = ("read",),
    expires_at: datetime | None = None,
) -> Record:
    unknown = [scope for scope in scopes if scope not in API_KEY_SCOPES]
    if unknown:
        raise ValidationError(
            f"unknown scopes: {', '.join(unknown)} (allowed: {', '.join(API_KEY_SCOPES)})",
            code="bad_scope",
        )
    if not scopes:
        raise ValidationError("an API key needs at least one scope", code="bad_scope")
    secret = KEY_PREFIX + secrets.token_urlsafe(32)
    with transaction(conn):
        if customer_id is not None:
            customer = load(conn, "customer", customer_id)
            require_status(customer, "customer", ("active",), "issue keys for")
        record = insert(conn, "api_key",
            {
                "customer_id": customer_id,
                "label": label,
                "key_hash": _hash_key(secret),
                # Display prefix derived from the hash, never from the
                # secret itself: it identifies the key in listings and
                # exports without carrying secret material.
                "key_prefix": KEY_PREFIX + _hash_key(secret)[:8],
                "status": "active",
                "scopes": ",".join(scopes),
                "expires_at": format_ts(expires_at) if expires_at else None,
            },
            actor=actor,
            protected=True,
            hidden=True,
        )
    # The secret is returned exactly once, here; it is never stored.
    return {**record, "secret": secret}


def verify_api_key(
    conn: sqlite3.Connection,
    secret: str,
    *,
    required_scope: str | None = None,
    moment: datetime | None = None,
) -> Record:
    """Verify a presented key; returns a verdict record, never the hash."""
    now = moment or now_utc()
    digest = _hash_key(secret)
    row = conn.execute(
        "SELECT id, customer_id, label, key_hash, status, scopes, expires_at"
        " FROM api_keys WHERE key_hash = ?",
        (digest,),
    ).fetchone()
    if row is None or not hmac.compare_digest(str(row["key_hash"]), digest):
        return {"valid": False, "reason": "unknown_key"}
    if row["status"] != "active":
        return {"valid": False, "reason": f"key_{row['status']}", "api_key_id": row["id"]}
    if row["expires_at"] and parse_ts(str(row["expires_at"])) <= now:
        return {"valid": False, "reason": "key_expired", "api_key_id": row["id"]}
    scopes = str(row["scopes"]).split(",")
    if required_scope is not None and required_scope not in scopes and "admin" not in scopes:
        return {
            "valid": False,
            "reason": "missing_scope",
            "api_key_id": row["id"],
            "scopes": scopes,
        }
    return {
        "valid": True,
        "api_key_id": row["id"],
        "customer_id": row["customer_id"],
        "label": row["label"],
        "scopes": scopes,
    }


def revoke_api_key(conn: sqlite3.Connection, key_id: int, *, actor: str) -> Record:
    with transaction(conn):
        key = load(conn, "api_key", key_id)
        require_status(key, "api_key", ("active",), "revoke")
        return apply(conn, "api_key", key_id, {"status": "revoked"}, actor=actor
        )


def expire_api_keys(
    conn: sqlite3.Connection, *, actor: str, moment: datetime | None = None
) -> Record:
    stamp = format_ts(moment or now_utc())
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM api_keys WHERE status = 'active'"
            " AND expires_at IS NOT NULL AND expires_at <= ? ORDER BY id",
            (stamp,),
        ).fetchall()
        for row in rows:
            apply(conn, "api_key", int(row["id"]),
                {"status": "expired"}, actor=actor,
            )
    return {"expired": len(rows), "at": stamp}


def key_scopes(record: Record) -> list[str]:
    return as_str(record, "scopes").split(",")
