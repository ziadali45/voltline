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


def grant_site_access(
    conn: sqlite3.Connection, *, actor: str, access_credential_id: int,
    site_id: int, starts_on: date, ends_on: date | None = None,
    granted_by: str | None = None,
) -> Record:
    """Grant a credential access to a site for a window, once."""
    if ends_on is not None and ends_on < starts_on:
        raise ValidationError(
            f"grant ends {ends_on} before it starts {starts_on}",
            code="grant_window")
    with transaction(conn):
        credential = load(conn, "access_credential", access_credential_id)
        require_status(credential, "access_credential", ("active",),
                       "grant access for")
        if as_str(credential, "expires_on") < starts_on.isoformat():
            raise ConflictError(
                f"credential expires {credential['expires_on']} before"
                f" the grant starts {starts_on}", code="credential_expired")
        site = load(conn, "site", site_id)
        require_status(site, "site", ("planned", "active", "maintenance"),
                       "grant access to")
        clash = conn.execute(
            "SELECT id FROM access_grants WHERE access_credential_id = ?"
            " AND site_id = ? AND status IN ('granted', 'suspended')"
            " AND starts_on <= COALESCE(?, '9999-12-31')"
            " AND COALESCE(ends_on, '9999-12-31') >= ?",
            (access_credential_id, site_id,
             ends_on.isoformat() if ends_on else None,
             starts_on.isoformat())).fetchone()
        if clash is not None:
            raise ConflictError(
                f"grant {int(clash['id'])} already covers this credential"
                " at this site", code="grant_overlap")
        return insert(conn, "access_grant", actor,
            access_credential_id=access_credential_id, site_id=site_id,
            status="granted", starts_on=starts_on.isoformat(),
            ends_on=ends_on.isoformat() if ends_on else None,
            granted_by=granted_by)


def suspend_access_grant(conn: sqlite3.Connection, grant_id: int,
                         *, actor: str) -> Record:
    return transition(conn, "access_grant", grant_id, actor=actor,
                      allowed=("granted",), target="suspended", verb="suspend")


def reinstate_access_grant(conn: sqlite3.Connection, grant_id: int,
                           *, actor: str) -> Record:
    return transition(conn, "access_grant", grant_id, actor=actor,
                      allowed=("suspended",), target="granted",
                      verb="reinstate")


def revoke_access_grant(conn: sqlite3.Connection, grant_id: int,
                        *, actor: str) -> Record:
    return transition(conn, "access_grant", grant_id, actor=actor,
                      allowed=("granted", "suspended"), target="revoked",
                      verb="revoke")
