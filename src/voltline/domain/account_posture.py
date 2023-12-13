"""Account posture: API key health and balance bands."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, permille_of, typed_row
from voltline.money import average_milli
from voltline.store import Record


def api_key_posture(conn: sqlite3.Connection, today: date) -> Record:
    """API key estate by status, scope and expiry horizon.

    Key hashes and prefixes never leave the store: this report
    counts keys and scopes only. Active keys expiring within 30
    days are named by count so rotation can be planned.
    """
    posture_source = conn.execute(
        "SELECT ak.status AS status, COUNT(*) AS keys,"
        " COUNT(DISTINCT ak.customer_id) AS customers,"
        " COALESCE(SUM(ak.scopes LIKE '%read%'), 0) AS read_keys,"
        " COALESCE(SUM(ak.scopes LIKE '%charge%'), 0) AS charge_keys,"
        " COALESCE(SUM(ak.scopes LIKE '%admin%'), 0) AS admin_keys,"
        " COALESCE(SUM(ak.expires_at IS NULL), 0) AS never_expires,"
        " COALESCE(SUM(ak.expires_at IS NOT NULL"
        " AND substr(ak.expires_at, 1, 10) < ?), 0) AS expired_by_date,"
        " COALESCE(SUM(ak.last_used_at IS NULL), 0) AS never_used"
        " FROM api_keys ak GROUP BY ak.status ORDER BY ak.status",
        (today.isoformat(),)).fetchall()
    horizon = conn.execute(
        "SELECT COUNT(*) AS expiring_30d FROM api_keys"
        " WHERE status = 'active' AND expires_at IS NOT NULL"
        " AND substr(expires_at, 1, 10) >= ?"
        " AND substr(expires_at, 1, 10) <= date(?, '+30 days')",
        (today.isoformat(), today.isoformat())).fetchone()
    posture_rows: list[Record] = []
    for row in posture_source:
        entry = typed_row(row, ints=("keys", "customers", "read_keys",
                                     "charge_keys", "admin_keys",
                                     "never_expires", "expired_by_date",
                                     "never_used"), strs=("status",))
        posture_rows.append(entry)
    for label in ("active", "revoked", "expired"):
        if all(r["status"] != label for r in posture_rows):
            posture_rows.append({
                "status": label, "keys": 0, "customers": 0, "read_keys": 0,
                "charge_keys": 0, "admin_keys": 0, "never_expires": 0,
                "expired_by_date": 0, "never_used": 0})
    return {
        "today": today.isoformat(), "statuses": posture_rows,
        "keys": sum(as_int(r, "keys") for r in posture_rows),
        "active_keys": sum(as_int(r, "keys") for r in posture_rows
                           if r["status"] == "active"),
        "expiring_within_30d": int(horizon["expiring_30d"]),
        "never_used": sum(as_int(r, "never_used") for r in posture_rows),
    }


def balance_bands(conn: sqlite3.Connection) -> Record:
    """Customers by balance against their credit limit.

    Over-limit is its own band, including balance owed on a zero
    limit: folding those into a utilisation percentage would need
    a division the data does not support. In-credit means balance
    at or below zero.
    """
    balance_source = conn.execute(
        "SELECT CASE WHEN bc.balance_cents <= 0 THEN 'in_credit'"
        " WHEN bc.credit_limit_cents = 0 THEN 'over_limit'"
        " WHEN bc.balance_cents * 2 < bc.credit_limit_cents THEN 'under_half'"
        " WHEN bc.balance_cents <= bc.credit_limit_cents THEN 'half_to_limit'"
        " ELSE 'over_limit' END AS balance_band, COUNT(*) AS customers,"
        " COALESCE(SUM(bc.balance_cents), 0) AS balance_cents,"
        " COALESCE(SUM(bc.credit_limit_cents), 0) AS credit_limit_cents,"
        " COALESCE(SUM(bc.status = 'suspended'), 0) AS suspended"
        " FROM customers bc GROUP BY balance_band").fetchall()
    balance_found = {str(r["balance_band"]): r for r in balance_source}
    balance_total = sum(int(r["customers"]) for r in balance_source)
    balance_entries: list[Record] = []
    for balance_label in ("in_credit", "under_half", "half_to_limit", "over_limit"):
        balance_row = balance_found.get(balance_label)
        if balance_row is None:
            balance_entries.append({
                "balance_band": balance_label, "customers": 0, "balance_cents": 0,
                "credit_limit_cents": 0, "suspended": 0, "share_permille": 0,
                "average_balance_milli_cents": 0})
        else:
            balance_entry = typed_row(
                balance_row, ints=("customers", "balance_cents",
                                   "credit_limit_cents", "suspended"),
                strs=("balance_band",))
            balance_customers = as_int(balance_entry, "customers")
            balance_entry["share_permille"] = permille_of(
                balance_customers, balance_total)
            balance_entry["average_balance_milli_cents"] = average_milli(
                as_int(balance_entry, "balance_cents"), balance_customers)
            balance_entries.append(balance_entry)
    return {
        "bands": balance_entries, "customers": balance_total,
        **common.totals_of(balance_entries, ("balance_cents", "credit_limit_cents",
                                          "suspended")),
    }


def api_key_expiry(conn: sqlite3.Connection, today: date) -> Record:
    """Active API keys by time left before expiry, stale named apart.

    A key still marked active past its expiry date is a sweep that
    has not run; it gets its own band instead of inflating the
    within-a-week count. Hashes and prefixes never render.
    """
    expiry_stamp = today.isoformat()
    expiry_source = conn.execute(
        "SELECT CASE WHEN ak.expires_at IS NULL THEN 'no_expiry'"
        " WHEN substr(ak.expires_at, 1, 10) < ? THEN 'past_expiry'"
        " WHEN substr(ak.expires_at, 1, 10) <= date(?, '+7 days')"
        " THEN 'within_7_days'"
        " WHEN substr(ak.expires_at, 1, 10) <= date(?, '+30 days')"
        " THEN '8_to_30_days'"
        " WHEN substr(ak.expires_at, 1, 10) <= date(?, '+90 days')"
        " THEN '31_to_90_days' ELSE 'over_90_days' END AS expiry_band,"
        " COUNT(*) AS keys, COUNT(DISTINCT ak.customer_id) AS customers,"
        " COALESCE(SUM(ak.last_used_at IS NOT NULL), 0) AS used_keys,"
        " COALESCE(SUM(ak.scopes LIKE '%admin%'), 0) AS admin_keys"
        " FROM api_keys ak WHERE ak.status = 'active' GROUP BY expiry_band",
        (expiry_stamp, expiry_stamp, expiry_stamp, expiry_stamp)).fetchall()
    status_row = conn.execute(
        "SELECT COALESCE(SUM(ak2.status = 'revoked'), 0) AS revoked,"
        " COALESCE(SUM(ak2.status = 'expired'), 0) AS expired"
        " FROM api_keys ak2").fetchone()
    expiry_found = {str(r["expiry_band"]): r for r in expiry_source}
    expiry_total = sum(int(r["keys"]) for r in expiry_source)
    expiry_entries: list[Record] = []
    for expiry_label in ("past_expiry", "within_7_days", "8_to_30_days",
                         "31_to_90_days", "over_90_days", "no_expiry"):
        expiry_row = expiry_found.get(expiry_label)
        if expiry_row is None:
            expiry_entries.append({
                "expiry_band": expiry_label, "keys": 0, "customers": 0,
                "used_keys": 0, "admin_keys": 0, "share_permille": 0})
        else:
            expiry_entry = typed_row(
                expiry_row, ints=("keys", "customers", "used_keys", "admin_keys"),
                strs=("expiry_band",))
            expiry_entry["share_permille"] = permille_of(
                as_int(expiry_entry, "keys"), expiry_total)
            expiry_entries.append(expiry_entry)
    return {
        "as_of": expiry_stamp, "bands": expiry_entries,
        "active_keys": expiry_total,
        "revoked_keys": int(status_row["revoked"]),
        "expired_keys": int(status_row["expired"]),
        "admin_keys": sum(as_int(r, "admin_keys") for r in expiry_entries),
    }
