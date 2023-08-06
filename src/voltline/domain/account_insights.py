"""Account read models: credit risk, API keys and customer cohorts.

API-key reports select label, prefix and scopes only; the stored hash
is a hidden field and never leaves the database through these reads.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import as_int, period_pair, validate_limit
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.specs_people import API_KEY_SCOPES
from voltline.store import Record
from voltline.timeutil import format_ts, parse_ts, period_bounds

_RISK_TIERS = ("over_limit", "high", "medium", "low")


def _risk_tier(balance: int, limit: int, overdue: int) -> tuple[str, int]:
    utilisation = round_ratio(balance * 1000, limit) if limit else (
        1000 if balance > 0 else 0)
    if balance > limit:
        return "over_limit", utilisation
    if overdue > 0 or utilisation >= 800:
        return "high", utilisation
    if utilisation >= 500:
        return "medium", utilisation
    return "low", utilisation


def credit_risk_report(conn: sqlite3.Connection, limit: int = 20) -> Record:
    """Open accounts ranked by credit risk, worst first.

    Over-limit beats high utilisation, and any overdue invoice makes
    an account high risk whatever its utilisation. Closed accounts
    are excluded from ranking and counted separately.
    """
    validate_limit(limit, maximum=250)
    rows = conn.execute(
        "SELECT cu.id AS customer_id, cu.name AS name, cu.email AS email,"
        " cu.status AS status, cu.balance_cents AS balance_cents,"
        " cu.credit_limit_cents AS credit_limit_cents,"
        " COALESCE(inv.overdue_cents, 0) AS overdue_cents,"
        " COALESCE(inv.open_invoice_cents, 0) AS open_invoice_cents,"
        " (SELECT COUNT(*) FROM sessions WHERE customer_id = cu.id"
        "   AND status = 'completed') AS completed_sessions,"
        " (SELECT MAX(ended_at) FROM sessions WHERE customer_id = cu.id"
        "   AND status = 'completed') AS last_session_at,"
        " (SELECT MAX(received_at) FROM payments WHERE customer_id = cu.id"
        "   AND status = 'completed') AS last_payment_at"
        " FROM customers cu LEFT JOIN ("
        "   SELECT customer_id,"
        "   SUM((total_cents - paid_cents) * (status = 'overdue'))"
        "     AS overdue_cents,"
        "   SUM((total_cents - paid_cents)"
        "       * (status IN ('issued', 'overdue'))) AS open_invoice_cents"
        "   FROM invoices GROUP BY customer_id) inv"
        "   ON inv.customer_id = cu.id"
        " WHERE cu.status != 'closed' ORDER BY cu.id").fetchall()
    closed = conn.execute(
        "SELECT COUNT(*) AS n FROM customers WHERE status = 'closed'").fetchone()
    ranked: list[Record] = []
    for row in rows:
        balance = int(row["balance_cents"])
        credit_limit = int(row["credit_limit_cents"])
        tier, utilisation = _risk_tier(
            balance, credit_limit, int(row["overdue_cents"]))
        ranked.append({
            "customer_id": int(row["customer_id"]), "name": row["name"],
            "email": row["email"], "status": row["status"],
            "balance_cents": balance, "credit_limit_cents": credit_limit,
            "credit_headroom_cents": credit_limit - balance,
            "utilisation_permille": utilisation, "risk_tier": tier,
            "overdue_cents": int(row["overdue_cents"]),
            "open_invoice_cents": int(row["open_invoice_cents"]),
            "completed_sessions": int(row["completed_sessions"]),
            "last_session_at": row["last_session_at"],
            "last_payment_at": row["last_payment_at"]})
    rank = {label: index for index, label in enumerate(_RISK_TIERS)}
    ranked.sort(key=lambda item: (rank[str(item["risk_tier"])],
                                  -as_int(item, "utilisation_permille"),
                                  -as_int(item, "balance_cents"),
                                  as_int(item, "customer_id")))
    return {
        "customers_considered": len(ranked),
        "excluded_closed": int(closed["n"]),
        "tier_counts": {label: sum(1 for account in ranked
                                   if account["risk_tier"] == label)
                        for label in _RISK_TIERS},
        "total_balance_cents": sum(as_int(account, "balance_cents") for account in ranked),
        "total_overdue_cents": sum(as_int(account, "overdue_cents") for account in ranked),
        "customers": ranked[:limit], "limit": limit,
        "truncated": len(ranked) > limit,
    }


def api_key_expiry_report(
        conn: sqlite3.Connection, moment: datetime, horizon_days: int = 30) -> Record:
    """Active keys by expiry bucket, attention list first.

    A key past expiry but still marked active is reported as expired
    here; sweeping it to expired status remains the write verb's job.
    Only label, prefix, scopes and owner are selected.
    """
    if horizon_days < 0 or horizon_days > 365:
        raise ValidationError(
            "expiry horizon must be 0 to 365 days", code="bad_horizon")
    rows = conn.execute(
        "SELECT key_row.id AS api_key_id, key_row.label AS label,"
        " key_row.key_prefix AS key_prefix, key_row.status AS status,"
        " key_row.scopes AS scopes, key_row.customer_id AS customer_id,"
        " owner.name AS customer_name, key_row.expires_at AS expires_at,"
        " key_row.last_used_at AS last_used_at FROM api_keys key_row"
        " LEFT JOIN customers owner ON owner.id = key_row.customer_id"
        " ORDER BY key_row.expires_at IS NULL, key_row.expires_at,"
        " key_row.id").fetchall()
    horizon_end = moment + timedelta(days=horizon_days)
    buckets = {"expired": 0, "expiring": 0, "later": 0, "never": 0}
    status_counts: dict[str, int] = {}
    attention_rows: list[Record] = []
    for row in rows:
        status_counts[str(row["status"])] = (
            status_counts.get(str(row["status"]), 0) + 1)
        if str(row["status"]) != "active":
            continue  # counted above; only active keys get expiry buckets
        expires = parse_ts(str(row["expires_at"])) if row["expires_at"] else None
        if expires is None:
            bucket = "never"
        elif expires <= moment:
            bucket = "expired"
        elif expires <= horizon_end:
            bucket = "expiring"
        else:
            bucket = "later"
        buckets[bucket] += 1
        if bucket in ("expired", "expiring"):
            attention_rows.append({
                "api_key_id": int(row["api_key_id"]), "label": row["label"],
                "key_prefix": row["key_prefix"], "bucket": bucket,
                "scopes": str(row["scopes"]).split(","),
                "customer_id": row["customer_id"], "customer_name": row["customer_name"],
                "expires_at": row["expires_at"],
                "days_remaining": (expires - moment).days if expires else None,
                "last_used_at": row["last_used_at"]})
    return {
        "at": format_ts(moment), "horizon_days": horizon_days,
        "horizon_end": format_ts(horizon_end), "total_keys": len(rows),
        "status_counts": status_counts, "buckets": buckets,
        "attention": attention_rows,
    }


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
        " WHERE audit_key.status = 'active' ORDER BY audit_key.id").fetchall()
    status_row = conn.execute(
        "SELECT COALESCE(SUM(status = 'active'), 0) AS active,"
        " COALESCE(SUM(status = 'revoked'), 0) AS revoked,"
        " COALESCE(SUM(status = 'expired'), 0) AS expired FROM api_keys").fetchone()
    scope_counts = dict.fromkeys(API_KEY_SCOPES, 0)
    combinations: dict[str, int] = {}
    admin_keys, service_keys, expired_active = [], [], []
    with_expiry = 0
    for row in rows:
        scopes = [scope.strip() for scope in str(row["scopes"]).split(",")
                  if scope.strip()]
        for scope in scopes:
            if scope in scope_counts:
                scope_counts[scope] += 1
        combination = ",".join(sorted(scopes))
        combinations[combination] = combinations.get(combination, 0) + 1
        summary = {"api_key_id": int(row["api_key_id"]), "label": row["label"],
                   "key_prefix": row["key_prefix"],
                   "customer_id": row["customer_id"], "scopes": scopes,
                   "customer_name": row["customer_name"], "expires_at": row["expires_at"]}
        if "admin" in scopes:
            admin_keys.append(summary)
        if row["customer_id"] is None:
            service_keys.append(summary)
        if row["expires_at"]:
            with_expiry += 1
            if parse_ts(str(row["expires_at"])) <= moment:
                expired_active.append(summary)
    return {
        "at": format_ts(moment), "active_keys": len(rows),
        "status_counts": dict(status_row), "scope_counts": scope_counts,
        "combinations": [{"scopes": key.split(",") if key else [],
                          "keys": combinations[key]}
                         for key in sorted(combinations)],
        "admin_keys": admin_keys, "service_keys": service_keys,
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
        " ORDER BY cu.joined_on IS NULL, cu.joined_on, cu.id", bounds).fetchall()
    cohorts: dict[str, Record] = {}
    for row in rows:
        joined = str(row["joined_on"])[:7] if row["joined_on"] else "unknown"
        entry = cohorts.setdefault(joined, {
            "cohort": joined, "customers": 0, "active": 0, "suspended": 0,
            "closed": 0, "sessions": 0, "energy_mwh": 0, "revenue_cents": 0,
            "balance_cents": 0})
        entry["customers"] = as_int(entry, "customers") + 1
        row_status = str(row["status"])
        if row_status in ("active", "suspended", "closed"):
            entry[row_status] = as_int(entry, row_status) + 1
        entry["sessions"] = as_int(entry, "sessions") + int(row["sessions"])
        entry["energy_mwh"] = as_int(entry, "energy_mwh") + int(row["energy_mwh"])
        entry["revenue_cents"] = as_int(entry, "revenue_cents") + int(row["revenue_cents"])
        entry["balance_cents"] = as_int(entry, "balance_cents") + int(row["balance_cents"])
    ordered = [cohorts[key] for key in sorted(
        cohorts, key=lambda key: (key == "unknown", key))]
    for entry in ordered:
        customers = as_int(entry, "customers")
        cohort_sessions = as_int(entry, "sessions")
        entry["revenue_per_customer_milli_cents"] = average_milli(
            as_int(entry, "revenue_cents"), customers)
        entry["revenue_per_session_milli_cents"] = (
            average_milli(as_int(entry, "revenue_cents"), cohort_sessions)
            if cohort_sessions else 0)
    return {
        "period": period_pair(from_day, to_day), "cohorts": ordered,
        "customers": len(rows),
        "sessions": sum(as_int(entry, "sessions") for entry in ordered),
        "revenue_cents": sum(as_int(entry, "revenue_cents") for entry in ordered),
    }
