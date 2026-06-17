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
    refuse_if_exists,
    require_text,
    sweep_due,
)
from voltline.domain.family import load_in_status, move_record, refuse_when
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts


def issue_credential(
    conn: sqlite3.Connection, *, actor: str, customer_id: int,
    identifier: str, kind: str, expires_on: date, today: date,
    label: str | None = None,
) -> Record:
    """Issue a credential to an active customer, expiring in future."""
    refuse_when(expires_on < today, f"credential expires {expires_on} before issue date {today}",
                code="credential_already_expired", error=ValidationError)
    identifier = require_text(
        identifier, 'credential identifier must not be blank', code='blank_identifier')
    with transaction(conn):
        load_in_status(conn, "customer", customer_id, ("active",),
                       f"cannot issue a credential to customer {customer_id} while it"
                       " is" " {status} (allowed: active)", code="invalid_state")
        return insert(conn, "access_credential", actor,
            customer_id=customer_id, identifier=identifier.strip(), kind=kind,
            status="active", expires_on=expires_on.isoformat(), label=label)


def block_credential(conn: sqlite3.Connection, credential_id: int, *, actor: str) -> Record:
    return move_record(conn, "access_credential", credential_id, actor, ("active",), "blocked",
                       f"cannot block access_credential {credential_id} while it is" " {status}"
                       " (allowed: active)", code="invalid_state")


def unblock_credential(conn: sqlite3.Connection, credential_id: int,
                       *, actor: str, today: date) -> Record:
    """Unblock a credential that has not passed its expiry date."""
    with transaction(conn):
        credential = load_in_status(conn, "access_credential", credential_id, ("blocked",),
                                    f"cannot unblock access_credential {credential_id} while it"
                                    " is" " {status} (allowed: blocked)", code="invalid_state")
        if as_str(credential, "expires_on") < today.isoformat():
            raise ConflictError(
                f"credential {credential_id} expired"
                f" {credential['expires_on']}; issue a replacement",
                code="credential_expired")
        return apply(conn, "access_credential", credential_id, actor, status="active")


def revoke_credential(conn: sqlite3.Connection, credential_id: int, *, actor: str) -> Record:
    """Revoke a credential and every live grant it holds, atomically."""
    with transaction(conn):
        load_in_status(conn, "access_credential", credential_id, ("active", "blocked", "expired"),
                       f"cannot revoke access_credential {credential_id} while it is" " {status}"
                       " (allowed: active, blocked, expired)", code="invalid_state")
        cursor = conn.execute(
            "UPDATE access_grants SET status = 'revoked'"
            " WHERE access_credential_id = ?"
            " AND status IN ('granted', 'suspended')", (credential_id,))
        revoked = apply(conn, "access_credential", credential_id, actor,
                        status="revoked")
        return {**revoked, "grants_revoked": cursor.rowcount}


def sweep_expired_credentials(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Mark active or blocked credentials past expiry as expired."""
    ids = sweep_due(conn, "access_credential", actor=actor,
                    date_field="expires_on", before=today, from_statuses=("active", "blocked"),
                    target="expired")
    return {"expired": len(ids), "today": today.isoformat()}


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
        credential = load_in_status(conn, "access_credential", access_credential_id, ("active",),
                                    "cannot grant access for access_credential"
                                    f" {access_credential_id} while it is" " {status} (allowed:"
                                    " active)", code="invalid_state")
        if as_str(credential, "expires_on") < starts_on.isoformat():
            raise ConflictError(
                f"credential expires {credential['expires_on']} before"
                f" the grant starts {starts_on}", code="credential_expired")
        load_in_status(conn, "site", site_id, ("planned", "active", "maintenance"),
                       f"cannot grant access to site {site_id} while it is" " {status} (allowed:"
                       " planned, active, maintenance)", code="invalid_state")
        refuse_if_exists(
            conn, "SELECT id FROM access_grants WHERE access_credential_id = ?"
            " AND site_id = ? AND status IN ('granted', 'suspended')"
            " AND starts_on <= COALESCE(?, '9999-12-31')"
            " AND COALESCE(ends_on, '9999-12-31') >= ?", (access_credential_id, site_id,
             ends_on.isoformat() if ends_on else None,
             starts_on.isoformat()),
            "grant {id} already covers this credential at this site",
            code="grant_overlap", error=ConflictError)
        return insert(conn, "access_grant", actor,
            access_credential_id=access_credential_id, site_id=site_id,
            status="granted", starts_on=starts_on.isoformat(),
            ends_on=ends_on.isoformat() if ends_on else None, granted_by=granted_by)


def suspend_access_grant(conn: sqlite3.Connection, grant_id: int, *, actor: str) -> Record:
    return move_record(conn, "access_grant", grant_id, actor, ("granted",), "suspended",
                       f"cannot suspend access_grant {grant_id} while it is" " {status} (allowed:"
                       " granted)", code="invalid_state")


def reinstate_access_grant(conn: sqlite3.Connection, grant_id: int, *, actor: str) -> Record:
    return move_record(conn, "access_grant", grant_id, actor, ("suspended",), "granted",
                       f"cannot reinstate access_grant {grant_id} while it is" " {status}"
                       " (allowed: suspended)", code="invalid_state")


def revoke_access_grant(conn: sqlite3.Connection, grant_id: int, *, actor: str) -> Record:
    return move_record(conn, "access_grant", grant_id, actor, ("granted", "suspended"), "revoked",
                       f"cannot revoke access_grant {grant_id} while it is" " {status} (allowed:"
                       " granted, suspended)", code="invalid_state")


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
            charge_point_id=charge_point_id, attempted_at=format_ts(attempted_at), outcome=outcome,
            reason=reason)


def credential_summary(conn: sqlite3.Connection,
                       credential_id: int) -> Record:
    """Grant coverage and attempt history for one credential."""
    credential = load(conn, "access_credential", credential_id)
    row = conn.execute(
        "SELECT" " (SELECT COUNT(*) FROM access_grants"
        "   WHERE access_credential_id = ? AND status = 'granted')" "   AS live_grants,"
        " (SELECT COUNT(DISTINCT site_id) FROM access_grants"
        "   WHERE access_credential_id = ? AND status = 'granted')" "   AS granted_sites,"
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
