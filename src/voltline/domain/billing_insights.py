"""Billing read models: invoice tax, settlement exposure, collections."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, period_pair
from voltline.errors import ValidationError
from voltline.money import bps_of, round_ratio
from voltline.store import Record


def invoice_tax_reconciliation(conn: sqlite3.Connection, invoice_start: date,
                               invoice_end: date) -> Record:
    """Stored invoice tax versus what the billing rule expects.

    Invoices starting in the period, void excluded from money totals.
    With invoice-level tax the expectation is bps of subtotal; without
    it the expectation is the session tax carried through. Variance is
    stored minus expected, per tax rate and in total.
    """
    rows = conn.execute(
        "SELECT inv.id AS invoice_id, inv.status AS status,"
        " inv.tax_bps AS tax_bps, inv.subtotal_cents AS subtotal_cents,"
        " inv.tax_cents AS tax_cents, inv.total_cents AS total_cents,"
        " inv.paid_cents AS paid_cents, COUNT(billed.id) AS sessions,"
        " COALESCE(SUM(billed.tax_cents), 0) AS session_tax_cents"
        " FROM invoices inv LEFT JOIN sessions billed"
        " ON billed.invoice_id = inv.id"
        " WHERE inv.period_start >= ? AND inv.period_start <= ?"
        " GROUP BY inv.id, inv.status, inv.tax_bps, inv.subtotal_cents,"
        " inv.tax_cents, inv.total_cents, inv.paid_cents ORDER BY inv.id",
        (invoice_start.isoformat(), invoice_end.isoformat())).fetchall()
    groups: dict[int, Record] = {}
    invoice_status_counts: dict[str, int] = {}
    excluded_void = 0
    for row in rows:
        invoice_status = str(row["status"])
        invoice_status_counts[invoice_status] = (
            invoice_status_counts.get(invoice_status, 0) + 1)
        if invoice_status == "void":
            excluded_void += 1
            continue  # void invoices counted above, excluded from money
        tax_bps = int(row["tax_bps"])
        entry = groups.setdefault(tax_bps, {
            "tax_bps": tax_bps, "invoices": 0, "sessions": 0,
            "subtotal_cents": 0, "tax_cents": 0, "total_cents": 0,
            "paid_cents": 0, "outstanding_cents": 0,
            "session_tax_cents": 0, "expected_tax_cents": 0})
        expected = (bps_of(int(row["subtotal_cents"]), tax_bps) if tax_bps
                    else int(row["session_tax_cents"]))
        entry["invoices"] = as_int(entry, "invoices") + 1
        entry["sessions"] = as_int(entry, "sessions") + int(row["sessions"])
        for tax_field in ("subtotal_cents", "tax_cents", "total_cents",
                          "paid_cents", "session_tax_cents"):
            entry[tax_field] = as_int(entry, tax_field) + int(row[tax_field])
        entry["outstanding_cents"] = (as_int(entry, "outstanding_cents")
                                      + int(row["total_cents"])
                                      - int(row["paid_cents"]))
        entry["expected_tax_cents"] = as_int(entry, "expected_tax_cents") + expected
    ordered = [groups[rate] for rate in sorted(groups)]
    for entry in ordered:
        entry["variance_cents"] = (as_int(entry, "tax_cents")
                                   - as_int(entry, "expected_tax_cents"))
    tax_totals = dict.fromkeys(
        ("invoices", "subtotal_cents", "tax_cents", "total_cents",
         "session_tax_cents", "expected_tax_cents", "variance_cents",
         "outstanding_cents"), 0)
    for rate_entry in ordered:
        for total_key in tax_totals:
            tax_totals[total_key] += as_int(rate_entry, total_key)
    return {
        "period": period_pair(invoice_start, invoice_end),
        "by_tax_bps": ordered, "status_counts": invoice_status_counts,
        "excluded_void": excluded_void, **tax_totals,
    }


def settlement_currency_exposure(conn: sqlite3.Connection, today: date) -> Record:
    """Open settlement money owed, grouped by partner currency.

    Draft, issued and disputed settlements are exposure; paid and
    cancelled are excluded and counted. Amounts stay in each partner's
    settlement currency: totals across currencies are labelled as a
    mixed-currency sum, never presented as converted money.
    """
    rows = conn.execute(
        "SELECT st.id AS settlement_id, st.status AS status,"
        " st.gross_cents AS gross_cents,"
        " st.commission_cents AS commission_cents,"
        " st.net_cents AS net_cents, st.session_count AS session_count,"
        " st.due_on AS due_on, partner.id AS partner_id,"
        " partner.name AS partner_name, partner.code AS partner_code,"
        " partner.settlement_currency AS currency"
        " FROM settlements st JOIN roaming_partners partner"
        " ON partner.id = st.roaming_partner_id"
        " WHERE st.status IN ('draft', 'issued', 'disputed')"
        " ORDER BY partner.settlement_currency, st.due_on, st.id").fetchall()
    excluded = conn.execute(
        "SELECT COUNT(*) AS n FROM settlements"
        " WHERE status IN ('paid', 'cancelled')").fetchone()
    currencies: dict[str, Record] = {}
    status_by_currency: dict[str, dict[str, int]] = {}
    partners: list[Record] = []
    for row in rows:
        currency = str(row["currency"])
        entry = currencies.setdefault(currency, {
            "currency": currency, "settlements": 0, "sessions": 0,
            "gross_cents": 0, "commission_cents": 0, "net_payable_cents": 0,
            "overdue_count": 0, "overdue_net_cents": 0})
        entry["settlements"] = as_int(entry, "settlements") + 1
        entry["sessions"] = as_int(entry, "sessions") + int(row["session_count"])
        for exposure_field in ("gross_cents", "commission_cents"):
            entry[exposure_field] = (as_int(entry, exposure_field)
                                     + int(row[exposure_field]))
        entry["net_payable_cents"] = as_int(entry, "net_payable_cents") + int(row["net_cents"])
        if row["due_on"] and str(row["due_on"]) < today.isoformat():
            entry["overdue_count"] = as_int(entry, "overdue_count") + 1
            entry["overdue_net_cents"] = as_int(entry, "overdue_net_cents") + int(row["net_cents"])
        currency_status_counts = status_by_currency.setdefault(currency, {})
        settlement_status = str(row["status"])
        currency_status_counts[settlement_status] = (
            currency_status_counts.get(settlement_status, 0) + 1)
        partners.append(dict(row))
    ordered = [currencies[code] for code in sorted(currencies)]
    for entry in ordered:
        entry["by_status"] = status_by_currency[str(entry["currency"])]
    return {
        "as_of": today.isoformat(), "by_currency": ordered,
        "partners": partners, "open_settlements": len(partners),
        "excluded_paid_or_cancelled": int(excluded["n"]),
        "mixed_currency_net_cents": sum(as_int(entry, "net_payable_cents")
                                        for entry in ordered),
        "mixed_currency_overdue_net_cents": sum(
            as_int(entry, "overdue_net_cents") for entry in ordered),
        "mixed_currency_note": "sum across currencies, not converted",
    }


def cash_collection_forecast(
        conn: sqlite3.Connection, today: date, horizon_days: int = 30) -> Record:
    """Open invoice money by due bucket, with a history-based expectation.

    Buckets are overdue, due within the horizon, due later and no due
    date. The expectation applies the historical collection permille
    (paid over billed on issued/overdue/paid invoices) to outstanding
    money; the basis is reported, not hidden in a single number.
    """
    if horizon_days not in range(366):
        raise ValidationError(
            "forecast horizon must be 0 to 365 days", code="bad_horizon")
    horizon_end = today + timedelta(days=horizon_days)
    history = conn.execute(
        "SELECT COALESCE(SUM(total_cents), 0) AS billed_cents,"
        " COALESCE(SUM(paid_cents), 0) AS paid_cents FROM invoices"
        " WHERE status IN ('issued', 'overdue', 'paid')").fetchone()
    open_rows = conn.execute(
        "SELECT inv.id AS invoice_id, inv.customer_id AS customer_id,"
        " inv.status AS status, inv.due_on AS due_on,"
        " inv.total_cents - inv.paid_cents AS outstanding_cents"
        " FROM invoices inv WHERE inv.status IN ('issued', 'overdue')"
        " AND inv.total_cents > inv.paid_cents"
        " ORDER BY inv.due_on IS NULL, inv.due_on, inv.id"
    ).fetchall()
    buckets: dict[str, Record] = {label: {
        "bucket": label, "invoices": 0, "outstanding_cents": 0}
        for label in ("overdue", "due_within_horizon", "due_later",
                      "no_due_date")}
    for row in open_rows:
        due_on = str(row["due_on"]) if row["due_on"] else None
        if due_on is None:
            label = "no_due_date"
        elif due_on < today.isoformat():
            label = "overdue"
        elif due_on <= horizon_end.isoformat():
            label = "due_within_horizon"
        else:
            label = "due_later"
        bucket = buckets[label]
        bucket["invoices"] = as_int(bucket, "invoices") + 1
        bucket["outstanding_cents"] = (as_int(bucket, "outstanding_cents")
                                       + int(row["outstanding_cents"]))
    outstanding = sum(as_int(bucket, "outstanding_cents")
                      for bucket in buckets.values())
    billed = int(history["billed_cents"])
    paid = int(history["paid_cents"])
    collection_permille = round_ratio(paid * 1000, billed) if billed else 0
    return {
        "horizon_days": horizon_days, "horizon_end": horizon_end.isoformat(),
        "as_of": today.isoformat(),
        "buckets": [buckets[label] for label in
                    ("overdue", "due_within_horizon", "due_later",
                     "no_due_date")],
        "open_invoices": len(open_rows), "outstanding_cents": outstanding,
        "historical_billed_cents": billed, "historical_paid_cents": paid,
        "historical_collection_permille": collection_permille,
        "expected_collection_cents": round_ratio(
            outstanding * collection_permille, 1000),
        "expectation_basis": "historical paid/billed permille on outstanding",
    }
