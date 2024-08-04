"""Access operations: credentials, grants and authorization.

Authorization is a decision with a recorded reason, never a silent
boolean: blocked, expired and revoked credentials, closed sites and
missing grants each deny for their own named cause, and a credential
past its expiry date is marked expired as the attempt is recorded.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    insert,
    load,
    require_status,
    transition,
)
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts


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


def authorize_access(
    conn: sqlite3.Connection, *, actor: str, access_credential_id: int,
    charge_point_id: int, attempted_at: datetime,
) -> Record:
    """Decide one authorization attempt and record the reason.

    Credential state is judged first, then site state, then grant
    coverage, so the recorded reason names the first failing gate a
    driver would have to fix.
    """
    attempt_day = attempted_at.date().isoformat()
    with transaction(conn):
        credential = load(conn, "access_credential", access_credential_id)
        point = load(conn, "charge_point", charge_point_id)
        site = load(conn, "site", as_int(point, "site_id"))
        cred_status = as_str(credential, "status")
        if cred_status == "active" and \
                as_str(credential, "expires_on") < attempt_day:
            apply(conn, "access_credential", access_credential_id, actor,
                  status="expired")
            cred_status = "expired"
        if cred_status != "active":
            outcome, reason = "denied", cred_status
        elif as_str(site, "status") != "active":
            outcome, reason = "denied", "site_closed"
        else:
            grant = conn.execute(
                "SELECT id FROM access_grants"
                " WHERE access_credential_id = ? AND site_id = ?"
                " AND status = 'granted' AND starts_on <= ?"
                " AND COALESCE(ends_on, '9999-12-31') >= ?",
                (access_credential_id, as_int(site, "id"),
                 attempt_day, attempt_day)).fetchone()
            if grant is None:
                outcome, reason = "denied", "no_grant"
            else:
                outcome, reason = "granted", "ok"
        return insert(conn, "access_attempt", actor,
            access_credential_id=access_credential_id,
            charge_point_id=charge_point_id,
            attempted_at=format_ts(attempted_at), outcome=outcome,
            reason=reason)


def credential_summary(conn: sqlite3.Connection,
                       credential_id: int) -> Record:
    """Grant coverage and attempt history for one credential."""
    credential = load(conn, "access_credential", credential_id)
    row = conn.execute(
        "SELECT"
        " (SELECT COUNT(*) FROM access_grants"
        "   WHERE access_credential_id = ? AND status = 'granted')"
        "   AS live_grants,"
        " (SELECT COUNT(DISTINCT site_id) FROM access_grants"
        "   WHERE access_credential_id = ? AND status = 'granted')"
        "   AS granted_sites,"
        " (SELECT COUNT(*) FROM access_attempts"
        "   WHERE access_credential_id = ? AND outcome = 'granted')"
        "   AS granted_attempts,"
        " (SELECT COUNT(*) FROM access_attempts"
        "   WHERE access_credential_id = ? AND outcome = 'denied')"
        "   AS denied_attempts,"
        " (SELECT MAX(attempted_at) FROM access_attempts"
        "   WHERE access_credential_id = ?) AS last_attempt_at",
        (credential_id,) * 5).fetchone()
    return {
        "access_credential_id": credential_id,
        "identifier": as_str(credential, "identifier"),
        "kind": as_str(credential, "kind"),
        "status": as_str(credential, "status"),
        "expires_on": as_str(credential, "expires_on"),
        "live_grants": int(row["live_grants"]),
        "granted_sites": int(row["granted_sites"]),
        "granted_attempts": int(row["granted_attempts"]),
        "denied_attempts": int(row["denied_attempts"]),
        "last_attempt_at": row["last_attempt_at"],
    }
