"""Access operations: credentials, grants and authorization.

Authorization is a decision with a recorded reason, never a silent
boolean: blocked, expired and revoked credentials, closed sites and
missing grants each deny for their own named cause, and a credential
past its expiry date is marked expired as the attempt is recorded.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_str,
    insert,
    load,
    require_status,
    transition,
)
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction


def issue_credential(
    conn: sqlite3.Connection, *, actor: str, customer_id: int,
    identifier: str, kind: str, expires_on: date, today: date,
    label: str | None = None,
) -> Record:
    """Issue a credential to an active customer, expiring in future."""
    if expires_on < today:
        raise ValidationError(
            f"credential expires {expires_on} before issue date {today}",
            code="credential_already_expired")
    if not identifier.strip():
        raise ValidationError("credential identifier must not be blank",
                              code="blank_identifier")
    with transaction(conn):
        owner = load(conn, "customer", customer_id)
        require_status(owner, "customer", ("active",), "issue a credential to")
        return insert(conn, "access_credential", actor,
            customer_id=customer_id, identifier=identifier.strip(), kind=kind,
            status="active", expires_on=expires_on.isoformat(), label=label)


def block_credential(conn: sqlite3.Connection, credential_id: int,
                     *, actor: str) -> Record:
    return transition(conn, "access_credential", credential_id, actor=actor,
                      allowed=("active",), target="blocked", verb="block")


def unblock_credential(conn: sqlite3.Connection, credential_id: int,
                       *, actor: str, today: date) -> Record:
    """Unblock a credential that has not passed its expiry date."""
    with transaction(conn):
        credential = load(conn, "access_credential", credential_id)
        require_status(credential, "access_credential", ("blocked",),
                       "unblock")
        if as_str(credential, "expires_on") < today.isoformat():
            raise ConflictError(
                f"credential {credential_id} expired"
                f" {credential['expires_on']}; issue a replacement",
                code="credential_expired")
        return apply(conn, "access_credential", credential_id, actor,
                     status="active")


def revoke_credential(conn: sqlite3.Connection, credential_id: int,
                      *, actor: str) -> Record:
    """Revoke a credential and every live grant it holds, atomically."""
    with transaction(conn):
        credential = load(conn, "access_credential", credential_id)
        require_status(credential, "access_credential",
                       ("active", "blocked", "expired"), "revoke")
        cursor = conn.execute(
            "UPDATE access_grants SET status = 'revoked'"
            " WHERE access_credential_id = ?"
            " AND status IN ('granted', 'suspended')", (credential_id,))
        revoked = apply(conn, "access_credential", credential_id, actor,
                        status="revoked")
        return {**revoked, "grants_revoked": cursor.rowcount}


def sweep_expired_credentials(conn: sqlite3.Connection, *, actor: str,
                              today: date) -> Record:
    """Mark active or blocked credentials past expiry as expired."""
    expired = 0
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM access_credentials"
            " WHERE status IN ('active', 'blocked') AND expires_on < ?"
            " ORDER BY expires_on, id", (today.isoformat(),)).fetchall()
        for row in rows:
            apply(conn, "access_credential", int(row["id"]), actor,
                  status="expired")
            expired += 1
    return {"expired": expired, "today": today.isoformat()}
