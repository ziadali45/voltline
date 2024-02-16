"""Cross-risk reports: exceptions across billing."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def fault_source_maintenance(conn: sqlite3.Connection,
                             srcjob_start: date, srcjob_end: date) -> Record:
    """Maintenance raised per fault source in a period.

    Telemetry faults arrive with evidence; customer-reported faults
    arrive with a story. Jobs and cost by fault source shows which
    channel produces work that actually gets done, and which produces
    noise.
    """
    srcjob_bounds = period_bounds(srcjob_start, srcjob_end)
    srcjob_source = conn.execute(
        "SELECT sjf.source AS source,"
        " COUNT(DISTINCT sjf.id) AS faults,"
        " COUNT(DISTINCT CASE WHEN sjf.severity IN ('high', 'critical') THEN sjf.id END) AS"
        " severe_faults,"
        " COUNT(DISTINCT CASE WHEN sjf.status IN ('open', 'acknowledged', 'in_progress')"
        " THEN sjf.id END) AS open_faults,"
        " COUNT(sjj.id) AS jobs,"
        " COALESCE(SUM(sjj.status = 'completed'), 0) AS completed_jobs,"
        " COALESCE(SUM(sjj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(sjj.actual_cost_cents), 0) AS actual_cents"
        " FROM faults sjf LEFT JOIN maintenance_jobs sjj ON sjj.fault_id = sjf.id"
        " WHERE sjf.reported_at >= ? AND sjf.reported_at < ?"
        " GROUP BY source ORDER BY faults DESC, source", srcjob_bounds).fetchall()
    srcjob_rows = band_rows(srcjob_source, key="source",
                            labels=("telemetry", "customer", "operator", "inspection"),
                            ints=("faults", "severe_faults", "open_faults", "jobs",
                                "completed_jobs", "estimated_cents", "actual_cents"))
    for srcjob_entry in srcjob_rows:
        srcjob_entry["jobs_per_fault_milli"] = average_milli_or_zero(
            as_int(srcjob_entry, "jobs"), as_int(srcjob_entry, "faults"))
        srcjob_entry["job_completion_permille"] = permille_of(
            as_int(srcjob_entry, "completed_jobs"), as_int(srcjob_entry, "jobs"))
        srcjob_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(srcjob_entry, "actual_cents"), as_int(srcjob_entry, "estimated_cents"))
    return {
        "period": period_pair(srcjob_start, srcjob_end), "sources": srcjob_rows,
        **totals_of(srcjob_rows, ("faults", "jobs", "estimated_cents", "actual_cents")),
    }


def payment_reference_band_outcomes(conn: sqlite3.Connection,
                                    payref_start: date, payref_end: date) -> Record:
    """Payment outcomes by reference completeness in a period.

    Payments without a usable reference are the ones reconciliation
    cannot match, and they fail differently from referenced money.
    Banding by reference completeness counts that exposure without
    printing a single reference.
    """
    payref_bounds = period_bounds(payref_start, payref_end)
    payref_source = conn.execute(
        "SELECT CASE WHEN prp.reference IS NULL THEN 'no_reference' WHEN"
        " length(prp.reference) < 6 THEN 'short_reference' ELSE 'full_reference' END AS"
        " reference_band,"
        " COUNT(*) AS payments,"
        " COALESCE(SUM(prp.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(prp.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(prp.status = 'refunded'), 0) AS refunded,"
        " COALESCE(SUM(prp.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(CASE WHEN prp.status = 'completed' THEN prp.amount_cents END), 0) AS"
        " completed_cents,"
        " COUNT(DISTINCT prp.customer_id) AS customers,"
        " COUNT(DISTINCT prp.invoice_id) AS invoices"
        " FROM payments prp"
        " WHERE prp.received_at >= ? AND prp.received_at < ?"
        " GROUP BY reference_band ORDER BY payments DESC, reference_band",
        payref_bounds).fetchall()
    payref_rows = band_rows(payref_source, key="reference_band",
                            labels=("no_reference", "short_reference", "full_reference"),
                            ints=("payments", "completed", "failed", "refunded",
                                "amount_cents", "completed_cents", "customers", "invoices"))
    for payref_entry in payref_rows:
        payref_entry["completion_permille"] = permille_of(
            as_int(payref_entry, "completed"), as_int(payref_entry, "payments"))
        payref_entry["failure_permille"] = permille_of(
            as_int(payref_entry, "failed"), as_int(payref_entry, "payments"))
        payref_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(payref_entry, "amount_cents"), as_int(payref_entry, "payments"))
    return {
        "period": period_pair(payref_start, payref_end), "bands": payref_rows,
        **totals_of(payref_rows, ("payments", "completed", "amount_cents", "completed_cents")),
    }
