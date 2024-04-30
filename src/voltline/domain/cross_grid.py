"""Cross-grid reports: estate attributes against demand."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    POWER_BANDS,
    band_report,
    label_report,
)
from voltline.specs_network import (
    CONNECTOR_STANDARDS,
    SITE_STATUSES,
)
from voltline.store import Record
from voltline.timeutil import period_bounds


def site_city_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by site city in a period.

    City is the unit drivers and councils think in, and a site with no
    city recorded is invisible to both. Sessions by city, unknown
    apart, shows where charging actually happens against where the
    estate claims to be.
    """
    return label_report(conn, "SELECT COALESCE(cys.city, 'unknown_city') AS city, "
        "COUNT(DISTINCT cys.id) AS sites, COUNT(DISTINCT cyp.id) AS charge_points, "
        "COUNT(DISTINCT cyc.id) AS connectors, COUNT(cyss.id) AS sessions, "
        "COALESCE(SUM(cyss.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(cyss.amount_cents), "
        "0) AS amount_cents, COUNT(DISTINCT cyss.customer_id) AS customers, "
        "COALESCE(SUM(cyss.idle_minutes), 0) AS idle_minutes FROM sites cys JOIN "
        "charge_points cyp ON cyp.site_id = cys.id JOIN connectors cyc ON "
        "cyc.charge_point_id = cyp.id LEFT JOIN sessions cyss ON cyss.connector_id = cyc.id "
        "AND cyss.status = 'completed' AND cyss.ended_at >= ? AND cyss.ended_at < ? GROUP "
        "BY city ORDER BY sites DESC, city",
        period_bounds(start, end), rows_key="cities", strs=("city", ), ints=("sites",
        "charge_points", "connectors", "sessions", "energy_mwh", "amount_cents", "customers",
        "idle_minutes"), derived=(("session_share_permille", "share", "sessions", "sessions"),
        ("sessions_per_site_milli", "avg_milli", "sessions", "sites"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions")),
        totals=("sites", "sessions", "energy_mwh", "amount_cents"), period=(start, end))


def connector_standard_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Connector faults by plug standard in a period.

    A standard whose plugs fault often is a procurement signal, but
    only faults pinned to a connector count. Connector faults by
    standard, with unpinned faults excluded by the join, keeps that
    signal clean.
    """
    return band_report(conn, "SELECT sfc.standard AS standard, COUNT(DISTINCT sfc.id) AS "
        "connectors, COUNT(DISTINCT sfc.charge_point_id) AS charge_points, COUNT(sff.id) AS "
        "faults, COALESCE(SUM(sff.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(sff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(sff.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM connectors sfc LEFT JOIN faults sff ON sff.connector_id = "
        "sfc.id AND sff.reported_at >= ? AND sff.reported_at < ? GROUP BY standard ORDER BY "
        "connectors DESC, standard",
        period_bounds(start, end), rows_key="standards", key="standard",
        labels=CONNECTOR_STANDARDS, ints=("connectors", "charge_points", "faults", "severe",
        "open_faults", "resolved_faults"),
        derived=(("faults_per_connector_milli", "avg_milli", "faults", "connectors"),
        ("severe_permille", "permille", "severe", "faults"),
        ("open_permille", "permille", "open_faults", "faults")), totals=("connectors", "faults",
        "severe", "open_faults"), period=(start, end))


def charge_point_model_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by charger model in a period.

    Model is where firmware, spares and vendor contracts meet.
    Sessions by model, unknown model apart, shows which hardware earns
    and which merely occupies bays.
    """
    return label_report(conn, "SELECT COALESCE(mdp.model, 'unknown_model') AS model, "
        "COUNT(DISTINCT mdp.id) AS charge_points, COUNT(DISTINCT mdc.id) AS connectors, "
        "COUNT(DISTINCT mdp.site_id) AS sites, COUNT(mdss.id) AS sessions, "
        "COALESCE(SUM(mdss.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(mdss.amount_cents), "
        "0) AS amount_cents, COUNT(DISTINCT mdss.customer_id) AS customers FROM "
        "charge_points mdp LEFT JOIN connectors mdc ON mdc.charge_point_id = mdp.id LEFT "
        "JOIN sessions mdss ON mdss.connector_id = mdc.id AND mdss.status = 'completed' AND "
        "mdss.ended_at >= ? AND mdss.ended_at < ? GROUP BY model ORDER BY charge_points "
        "DESC, model",
        period_bounds(start, end), rows_key="models", strs=("model", ), ints=("charge_points",
        "connectors", "sites", "sessions", "energy_mwh", "amount_cents", "customers"),
        derived=(("session_share_permille", "share", "sessions", "sessions"),
        ("sessions_per_point_milli", "avg_milli", "sessions", "charge_points"),
        ("average_energy_milli_mwh", "avg_milli", "energy_mwh", "sessions")),
        totals=("charge_points", "sessions", "energy_mwh", "amount_cents"), period=(start, end))


def site_status_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservations by current site status in a period.

    A booking at a site now in maintenance is a promise that will be
    broken at the barrier. Reservations by current site status counts
    that broken promise before the driver arrives.
    """
    return band_report(conn, "SELECT srs.status AS site_status, COUNT(DISTINCT srs.id) AS "
        "sites, COUNT(DISTINCT src.id) AS connectors, COUNT(srr.id) AS reservations, "
        "COALESCE(SUM(srr.status = 'completed'), 0) AS completed, COALESCE(SUM(srr.status = "
        "'booked'), 0) AS booked, COALESCE(SUM(srr.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(srr.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(srr.hold_fee_cents), 0) AS hold_fees_cents, COUNT(DISTINCT "
        "srr.customer_id) AS customers FROM sites srs JOIN charge_points srp ON srp.site_id "
        "= srs.id JOIN connectors src ON src.charge_point_id = srp.id LEFT JOIN "
        "reservations srr ON srr.connector_id = src.id AND srr.starts_at >= ? AND "
        "srr.starts_at < ? GROUP BY site_status ORDER BY sites DESC, site_status",
        period_bounds(start, end), rows_key="statuses", key="site_status", labels=SITE_STATUSES,
        ints=("sites", "connectors", "reservations", "completed", "booked", "no_show",
        "cancelled", "hold_fees_cents", "customers"),
        derived=(("no_show_permille", "permille", "no_show", "reservations"),
        ("completion_permille", "permille", "completed", "reservations"),
        ("reservations_per_site_milli", "avg_milli", "reservations", "sites")), totals=("sites",
        "reservations", "hold_fees_cents"), period=(start, end))


def load_event_cap_band_sites(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by cap size band in a period.

    A shallow cap trims peaks; a deep cap turns drivers away. Events
    by cap band, with active-site events inside each band, shows how
    much curtailment was deep enough to matter where it landed.
    """
    return band_report(conn, "SELECT CASE WHEN cbe.cap_kw < 100 THEN 'under_100kw' WHEN "
        "cbe.cap_kw < 200 THEN '100_to_199kw' WHEN cbe.cap_kw < 400 THEN '200_to_399kw' "
        "ELSE '400_plus_kw' END AS cap_band, COUNT(*) AS events, COALESCE(SUM(cbe.status = "
        "'completed'), 0) AS completed, COALESCE(SUM(cbe.status = 'active'), 0) AS "
        "active_events, COALESCE(SUM(cbe.status = 'scheduled'), 0) AS scheduled, "
        "COALESCE(SUM(cbe.cap_kw), 0) AS cap_kw_total, COALESCE(MIN(cbe.cap_kw), 0) AS "
        "min_cap_kw, COALESCE(MAX(cbe.cap_kw), 0) AS max_cap_kw, COUNT(DISTINCT "
        "cbe.site_id) AS sites, COALESCE(SUM(cbs3.status = 'active'), 0) AS "
        "active_site_events FROM load_events cbe JOIN sites cbs3 ON cbs3.id = cbe.site_id "
        "WHERE cbe.starts_at >= ? AND cbe.starts_at < ? GROUP BY cap_band ORDER BY events "
        "DESC, cap_band",
        period_bounds(start, end), rows_key="bands", key="cap_band", labels=("under_100kw",
        "100_to_199kw", "200_to_399kw", "400_plus_kw"), ints=("events", "completed",
        "active_events", "scheduled", "cap_kw_total", "min_cap_kw", "max_cap_kw", "sites",
        "active_site_events"),
        derived=(("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
        ("completion_permille", "permille", "completed", "events"),
        ("active_site_permille", "permille", "active_site_events", "events")), totals=("events",
        "cap_kw_total", "active_site_events"), period=(start, end))


def connector_power_band_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservations by connector power band in a period.

    Drivers book rapid plugs for speed and slow plugs for dwell, and
    no-shows differ between the two. Reservations by connector power
    band shows where booked demand evaporates.
    """
    return band_report(conn, "SELECT CASE WHEN pwr.max_power_kw < 22 THEN 'under_22kw' WHEN "
        "pwr.max_power_kw < 50 THEN '22_to_49kw' WHEN pwr.max_power_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS power_band, COUNT(DISTINCT pwr.id) AS "
        "connectors, COUNT(pwrr.id) AS reservations, COALESCE(SUM(pwrr.status = "
        "'completed'), 0) AS completed, COALESCE(SUM(pwrr.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(pwrr.status = 'no_show'), 0) AS no_show, COALESCE(SUM(pwrr.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(pwrr.hold_fee_cents), 0) AS "
        "hold_fees_cents, COUNT(DISTINCT pwrr.customer_id) AS customers FROM connectors pwr "
        "LEFT JOIN reservations pwrr ON pwrr.connector_id = pwr.id AND pwrr.starts_at >= ? "
        "AND pwrr.starts_at < ? GROUP BY power_band ORDER BY connectors DESC, power_band",
        period_bounds(start, end), rows_key="bands", key="power_band", labels=POWER_BANDS,
        ints=("connectors", "reservations", "completed", "booked", "no_show", "cancelled",
        "hold_fees_cents", "customers"),
        derived=(("no_show_permille", "permille", "no_show", "reservations"),
        ("completion_permille", "permille", "completed", "reservations"),
        ("reservations_per_connector_milli", "avg_milli", "reservations", "connectors")),
        totals=("connectors", "reservations", "hold_fees_cents"), period=(start, end))
