"""Account cohort and API-key scope read models."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import as_int, bump, period_pair, totals_of
from voltline.money import average_milli
from voltline.specs_people import API_KEY_SCOPES
from voltline.store import Record
from voltline.timeutil import format_ts, parse_ts, period_bounds


def api_key_scope_audit(conn: sqlite3.Connection, moment: datetime) -> Record:
    """Who holds which scopes among active keys, and the risky ones.

    Admin keys and customer-less service keys are listed by prefix;
    keys past expiry but still active are named so they can be swept
    or revoked deliberately.
    """
    rows = conn.execute(
        "SELECT audit_key.id AS api_key_id, audit_key.label AS label,"
        " audit_key.key_prefix AS key_prefix, audit_key.scopes AS scopes,"
        " audit_key.customer_id AS customer_id,"
        " holder.name AS customer_name, audit_key.expires_at AS expires_at"
        " FROM api_keys audit_key"
        " LEFT JOIN customers holder ON holder.id = audit_key.customer_id"
        " WHERE audit_key.status = 'active' ORDER BY audit_key.id"
    ).fetchall()
    status_row = conn.execute(
        "SELECT COALESCE(SUM(status = 'active'), 0) AS active,"
        " COALESCE(SUM(status = 'revoked'), 0) AS revoked,"
        " COALESCE(SUM(status = 'expired'), 0) AS expired FROM api_keys"
    ).fetchone()
    scope_counts = dict.fromkeys(API_KEY_SCOPES, 0)
    combinations: dict[str, int] = {}
    admin_keys, service_keys, expired_active = [], [], []
    with_expiry = 0
    for row in rows:
        scopes = [scope.strip() for scope in str(row["scopes"]).split(",") if scope.strip()]
        for scope in scopes:
            if scope in scope_counts:
                scope_counts[scope] += 1
        combination = ",".join(sorted(scopes))
        combinations[combination] = combinations.get(combination, 0) + 1
        summary = {
            "api_key_id": int(row["api_key_id"]),
            "label": row["label"],
            "key_prefix": row["key_prefix"],
            "customer_id": row["customer_id"],
            "scopes": scopes,
            "customer_name": row["customer_name"],
            "expires_at": row["expires_at"],
        }
        if "admin" in scopes:
            admin_keys.append(summary)
        if row["customer_id"] is None:
            service_keys.append(summary)
        if row["expires_at"]:
            with_expiry += 1
            if parse_ts(str(row["expires_at"])) <= moment:
                expired_active.append(summary)
    return {
        "at": format_ts(moment),
        "active_keys": len(rows),
        "status_counts": dict(status_row),
        "scope_counts": scope_counts,
        "combinations": [
            {"scopes": key.split(",") if key else [], "keys": combinations[key]}
            for key in sorted(combinations)
        ],
        "admin_keys": admin_keys,
        "service_keys": service_keys,
        "expired_but_active": expired_active,
        "keys_with_expiry": with_expiry,
        "keys_without_expiry": len(rows) - with_expiry,
    }


def customer_cohort(conn: sqlite3.Connection, from_day: date, to_day: date) -> Record:
    """Customers grouped by joined month, valued over a period.

    Customers with no joined date form an explicit ``unknown`` cohort
    rather than being dropped. Revenue is completed sessions ending
    in the period; balance is current stored balance.
    """
    bounds = period_bounds(from_day, to_day)
    rows = conn.execute(
        "SELECT cu.id AS customer_id, cu.status AS status,"
        " cu.joined_on AS joined_on, cu.balance_cents AS balance_cents,"
        " COUNT(cohort_session.id) AS sessions,"
        " COALESCE(SUM(cohort_session.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(cohort_session.amount_cents), 0) AS revenue_cents"
        " FROM customers cu LEFT JOIN sessions cohort_session"
        " ON cohort_session.customer_id = cu.id"
        " AND cohort_session.status = 'completed'"
        " AND cohort_session.ended_at >= ?"
        " AND cohort_session.ended_at < ?"
        " GROUP BY cu.id, cu.status, cu.joined_on, cu.balance_cents"
        " ORDER BY cu.joined_on IS NULL, cu.joined_on, cu.id",
        bounds,
    ).fetchall()
    cohorts: dict[str, Record] = {}
    for row in rows:
        joined = str(row["joined_on"])[:7] if row["joined_on"] else "unknown"
        cohort_entry = cohorts.setdefault(
            joined,
            {
                "cohort": joined,
                "customers": 0,
                "active": 0,
                "suspended": 0,
                "closed": 0,
                "sessions": 0,
                "energy_mwh": 0,
                "revenue_cents": 0,
                "balance_cents": 0,
            },
        )
        bump(cohort_entry, "customers")
        row_status = str(row["status"])
        if row_status in ("active", "suspended", "closed"):
            cohort_entry[row_status] = as_int(cohort_entry, row_status) + 1
        bump(cohort_entry, "sessions", int(row["sessions"]))
        bump(cohort_entry, "energy_mwh", int(row["energy_mwh"]))
        cohort_entry["revenue_cents"] = as_int(cohort_entry, "revenue_cents") + int(
            row["revenue_cents"]
        )
        cohort_entry["balance_cents"] = as_int(cohort_entry, "balance_cents") + int(
            row["balance_cents"]
        )
    ordered = [cohorts[key] for key in sorted(cohorts, key=lambda key: (key == "unknown", key))]
    for cohort_entry in ordered:
        customers = as_int(cohort_entry, "customers")
        cohort_sessions = as_int(cohort_entry, "sessions")
        cohort_entry["revenue_per_customer_milli_cents"] = average_milli(
            as_int(cohort_entry, "revenue_cents"), customers
        )
        cohort_entry["revenue_per_session_milli_cents"] = (
            average_milli(as_int(cohort_entry, "revenue_cents"), cohort_sessions)
            if cohort_sessions
            else 0
        )
    return {
        "period": period_pair(from_day, to_day),
        "cohorts": ordered,
        "customers": len(rows),
        **totals_of(ordered, ("sessions", "revenue_cents")),
    }
