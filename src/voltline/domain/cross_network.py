"""Cross-network reports: estate attributes against activity and outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    band_report,
    label_report,
)
from voltline.specs_network import (
    CONNECTOR_STANDARDS,
    SITE_STATUSES,
)
from voltline.store import Record
from voltline.timeutil import period_bounds


def connector_cable_fault_bands(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by connector cable length band in a period.

    Short cables strain plugs and long cables get driven over;
    banding faults by reach shows which end of the estate is
    actually breaking. Unknown length is its own band, never
    folded into short. Faults count by reported date.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN cn.cable_length_m IS NULL THEN 'unknown' WHEN cn.cable_length_m "
        "<= 3 THEN 'short' WHEN cn.cable_length_m <= 5 THEN 'standard' ELSE 'long' END AS "
        "cable_band, COUNT(DISTINCT cn.id) AS connectors, COUNT(cf.id) AS faults, "
        "COALESCE(SUM(cf.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(cf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults FROM connectors cn LEFT JOIN faults cf ON cf.connector_id = cn.id AND "
        "cf.reported_at >= ? AND cf.reported_at < ? GROUP BY cable_band",
        period_bounds(start, end), rows_key="bands", key="cable_band",
        labels=("unknown", "short", "standard", "long"),
        ints=("connectors", "faults", "severe", "open_faults"),
        derived=(("faults_per_connector_milli", "avg_milli", "faults", "connectors"),
                 ("severe_permille", "permille", "severe", "faults")),
        totals=("connectors", "open_faults", "faults"),
        period=(start, end))


def site_country_charging(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed charging by site country in a period.

    The estate footprint counts sites per country; this counts
    what those sites actually sold. Sites with no completed
    session still appear through their country row, and a site
    with no country recorded is named unknown, not dropped.
    """
    return label_report(
        conn,
        "SELECT COALESCE(st.country_code, 'unknown') AS country_code, COUNT(DISTINCT st.id) "
        "AS sites, COUNT(ss.id) AS sessions, COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(ss.amount_cents), 0) AS amount_cents, COUNT(DISTINCT ss.customer_id) "
        "AS customers FROM sites st JOIN charge_points cp ON cp.site_id = st.id JOIN "
        "connectors cn ON cn.charge_point_id = cp.id LEFT JOIN sessions ss ON "
        "ss.connector_id = cn.id AND ss.status = 'completed' AND ss.ended_at >= ? AND "
        "ss.ended_at < ? GROUP BY country_code ORDER BY sessions DESC, country_code",
        period_bounds(start, end), rows_key="countries", strs=("country_code",),
        ints=("sites", "sessions", "energy_mwh", "amount_cents", "customers"),
        derived=(("session_share_permille", "share", "sessions", "sessions"),
                 ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions")),
        totals=("energy_mwh", "amount_cents", "sessions"),
        period=(start, end))


def charge_point_model_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Period faults by charge point model.

    Vendor footprint counts the estate; this counts which model
    is generating the fault queue. Faults per point separates a
    large fleet with ordinary failures from a small fleet that
    breaks constantly. Unknown model is named, not merged.
    """
    return label_report(
        conn,
        "SELECT COALESCE(mp.model, 'unknown') AS model, COUNT(DISTINCT mp.id) AS "
        "charge_points, COUNT(mf.id) AS faults, COALESCE(SUM(mf.severity IN ('high', "
        "'critical')), 0) AS severe, COALESCE(SUM(mf.status IN ('open', 'acknowledged', "
        "'in_progress')), 0) AS open_faults, COALESCE(SUM(mf.status IN ('resolved', "
        "'closed')), 0) AS resolved FROM charge_points mp LEFT JOIN faults mf ON "
        "mf.charge_point_id = mp.id AND mf.reported_at >= ? AND mf.reported_at < ? GROUP BY "
        "model ORDER BY faults DESC, model",
        period_bounds(start, end), rows_key="models", strs=("model",),
        ints=("charge_points", "faults", "severe", "open_faults", "resolved"),
        derived=(("faults_per_point_milli", "avg_milli", "faults", "charge_points"),
                 ("severe_permille", "permille", "severe", "faults")),
        totals=("open_faults", "charge_points", "faults"),
        period=(start, end))


def site_status_open_faults(conn: sqlite3.Connection) -> Record:
    """Open faults by site lifecycle status.

    A maintenance or decommissioned site still carrying open
    critical faults is a different problem from an active site
    doing so: the first is stranded work, the second is lost
    trading. Faults are distinct-counted so a point with many
    plugs cannot inflate its site.
    """
    return band_report(
        conn,
        "SELECT st.status AS site_status, COUNT(DISTINCT st.id) AS sites, COUNT(DISTINCT "
        "cp.id) AS charge_points, COUNT(DISTINCT cn.id) AS connectors, COUNT(DISTINCT "
        "sf.id) AS open_faults, COUNT(DISTINCT CASE WHEN sf.severity IN ('high', "
        "'critical') THEN sf.id END) AS severe_open FROM sites st LEFT JOIN charge_points "
        "cp ON cp.site_id = st.id LEFT JOIN connectors cn ON cn.charge_point_id = cp.id "
        "LEFT JOIN faults sf ON sf.charge_point_id = cp.id AND sf.status IN ('open', "
        "'acknowledged', 'in_progress') GROUP BY site_status",
        rows_key="statuses", key="site_status",
        labels=SITE_STATUSES,
        ints=("sites", "charge_points", "connectors", "open_faults", "severe_open"),
        derived=(("open_per_site_milli", "avg_milli", "open_faults", "sites"),
                 ("severe_permille", "permille", "severe_open", "open_faults")),
        totals=("severe_open", "sites", "open_faults"))


def connector_standard_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation outcomes by connector standard in a period.

    Standard outcomes already cover charging; this covers the
    booking promise before it. A standard whose plugs are booked
    and then abandoned is capacity other drivers could not use,
    so no-show share rides beside volume and hold fees.
    """
    return band_report(
        conn,
        "SELECT cn.standard AS standard, COUNT(DISTINCT cn.id) AS connectors, COUNT(rb.id) "
        "AS reservations, COALESCE(SUM(rb.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(rb.status = 'no_show'), 0) AS no_show, COALESCE(SUM(rb.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(rb.hold_fee_cents), 0) AS "
        "hold_fees_cents, COALESCE(SUM(CAST(ROUND((julianday(rb.ends_at) - "
        "julianday(rb.starts_at)) * 1440) AS INTEGER)), 0) AS held_minutes FROM connectors "
        "cn LEFT JOIN reservations rb ON rb.connector_id = cn.id AND rb.starts_at >= ? AND "
        "rb.starts_at < ? GROUP BY standard",
        period_bounds(start, end), rows_key="standards", key="standard",
        labels=CONNECTOR_STANDARDS,
        ints=("connectors", "reservations", "completed", "no_show", "cancelled",
            "hold_fees_cents", "held_minutes"),
        derived=(("no_show_permille", "permille", "no_show", "reservations"),
                 ("completion_permille", "permille", "completed", "reservations"),
                 ("average_held_milli_minutes", "avg_milli", "held_minutes", "reservations")),
        totals=("no_show", "hold_fees_cents", "reservations"),
        period=(start, end))
