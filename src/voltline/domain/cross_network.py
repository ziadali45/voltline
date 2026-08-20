"""Cross-network reports: estate attributes against activity and outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    NO_SHOW_RATE,
    OPEN_FAULT_RATE,
    RESERVATION_COMPLETION,
    SESSION_AMOUNT_AVERAGE,
    SESSION_ENERGY_AVERAGE,
    SESSION_SHARE,
    SEVERE_FAULT_RATE,
    band_report,
    period_bands,
    period_labels,
)
from voltline.specs_network import (
    CONNECTOR_STANDARDS,
    SITE_STATUSES,
)
from voltline.store import Record


def connector_cable_fault_bands(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by connector cable length band in a period.

    Short cables strain plugs and long cables get driven over;
    banding faults by reach shows which end of the estate is
    actually breaking. Unknown length is its own band, never
    folded into short. Faults count by reported date.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cn.cable_length_m IS NULL THEN 'unknown' WHEN "
        "cn.cable_length_m <= 3 THEN 'short' WHEN cn.cable_length_m <= 5 THEN 'standard' "
        "ELSE 'long' END AS cable_band, COUNT(DISTINCT cn.id) AS connectors, COUNT(cf.id) "
        "AS faults, COALESCE(SUM(cf.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(cf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults FROM connectors cn LEFT JOIN faults cf ON cf.connector_id = cn.id AND "
        "cf.reported_at >= ? AND cf.reported_at < ? GROUP BY cable_band",
        start,
        end,
        rows_key="bands",
        key="cable_band",
        labels=("unknown", "short", "standard", "long"),
        ints=("connectors", "faults", "severe", "open_faults"),
        derived=(
            ("faults_per_connector_milli", "avg_milli", "faults", "connectors"),
            SEVERE_FAULT_RATE,
        ),
        totals=("connectors", "open_faults", "faults"),
    )


def site_country_charging(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed charging by site country in a period.

    The estate footprint counts sites per country; this counts
    what those sites actually sold. Sites with no completed
    session still appear through their country row, and a site
    with no country recorded is named unknown, not dropped.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(st.country_code, 'unknown') AS country_code, "
        "COUNT(DISTINCT st.id) AS sites, COUNT(ss.id) AS sessions, "
        "COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(ss.amount_cents), 0) "
        "AS amount_cents, COUNT(DISTINCT ss.customer_id) AS customers FROM sites st JOIN "
        "charge_points cp ON cp.site_id = st.id JOIN connectors cn ON cn.charge_point_id = "
        "cp.id LEFT JOIN sessions ss ON ss.connector_id = cn.id AND ss.status = 'completed' "
        "AND ss.ended_at >= ? AND ss.ended_at < ? GROUP BY country_code ORDER BY sessions "
        "DESC, country_code",
        start,
        end,
        rows_key="countries",
        strs=("country_code",),
        ints=("sites", "sessions", "energy_mwh", "amount_cents", "customers"),
        derived=(SESSION_SHARE, SESSION_AMOUNT_AVERAGE),
        totals=("energy_mwh", "amount_cents", "sessions"),
    )


def charge_point_model_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Period faults by charge point model.

    Vendor footprint counts the estate; this counts which model
    is generating the fault queue. Faults per point separates a
    large fleet with ordinary failures from a small fleet that
    breaks constantly. Unknown model is named, not merged.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(mp.model, 'unknown') AS model, COUNT(DISTINCT "
        "mp.id) AS charge_points, COUNT(mf.id) AS faults, COALESCE(SUM(mf.severity IN "
        "('high', 'critical')), 0) AS severe, COALESCE(SUM(mf.status IN ('open', "
        "'acknowledged', 'in_progress')), 0) AS open_faults, COALESCE(SUM(mf.status IN "
        "('resolved', 'closed')), 0) AS resolved FROM charge_points mp LEFT JOIN faults mf "
        "ON mf.charge_point_id = mp.id AND mf.reported_at >= ? AND mf.reported_at < ? GROUP "
        "BY model ORDER BY faults DESC, model",
        start,
        end,
        rows_key="models",
        strs=("model",),
        ints=("charge_points", "faults", "severe", "open_faults", "resolved"),
        derived=(
            ("faults_per_point_milli", "avg_milli", "faults", "charge_points"),
            SEVERE_FAULT_RATE,
        ),
        totals=("open_faults", "charge_points", "faults"),
    )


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
        "SELECT st.status AS site_status, COUNT(DISTINCT st.id) AS "
        "sites, COUNT(DISTINCT cp.id) AS charge_points, COUNT(DISTINCT cn.id) AS "
        "connectors, COUNT(DISTINCT sf.id) AS open_faults, COUNT(DISTINCT CASE WHEN "
        "sf.severity IN ('high', 'critical') THEN sf.id END) AS severe_open FROM sites st "
        "LEFT JOIN charge_points cp ON cp.site_id = st.id LEFT JOIN connectors cn ON "
        "cn.charge_point_id = cp.id LEFT JOIN faults sf ON sf.charge_point_id = cp.id AND "
        "sf.status IN ('open', 'acknowledged', 'in_progress') GROUP BY site_status",
        rows_key="statuses",
        key="site_status",
        labels=SITE_STATUSES,
        ints=("sites", "charge_points", "connectors", "open_faults", "severe_open"),
        derived=(
            ("open_per_site_milli", "avg_milli", "open_faults", "sites"),
            ("severe_permille", "permille", "severe_open", "open_faults"),
        ),
        totals=("severe_open", "sites", "open_faults"),
    )


def connector_standard_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation outcomes by connector standard in a period.

    Standard outcomes already cover charging; this covers the
    booking promise before it. A standard whose plugs are booked
    and then abandoned is capacity other drivers could not use,
    so no-show share rides beside volume and hold fees.
    """
    return period_bands(
        conn,
        "SELECT cn.standard AS standard, COUNT(DISTINCT cn.id) AS "
        "connectors, COUNT(rb.id) AS reservations, COALESCE(SUM(rb.status = 'completed'), "
        "0) AS completed, COALESCE(SUM(rb.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(rb.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(rb.hold_fee_cents), 0) AS hold_fees_cents, "
        "COALESCE(SUM(CAST(ROUND((julianday(rb.ends_at) - julianday(rb.starts_at)) * 1440) "
        "AS INTEGER)), 0) AS held_minutes FROM connectors cn LEFT JOIN reservations rb ON "
        "rb.connector_id = cn.id AND rb.starts_at >= ? AND rb.starts_at < ? GROUP BY "
        "standard",
        start,
        end,
        rows_key="standards",
        key="standard",
        labels=CONNECTOR_STANDARDS,
        ints=(
            "connectors",
            "reservations",
            "completed",
            "no_show",
            "cancelled",
            "hold_fees_cents",
            "held_minutes",
        ),
        derived=(
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
            ("average_held_milli_minutes", "avg_milli", "held_minutes", "reservations"),
        ),
        totals=("no_show", "hold_fees_cents", "reservations"),
    )


def site_plug_density_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed charging by how many plugs a site carries.

    A four-plug site should out-sell a single-plug site, but
    sessions per plug shows whether density earns its grid
    connection or merely spreads the same demand thinner.
    Sites with no plug stay visible as stranded estate rather
    than vanishing from the denominator. Sessions count by
    ended date; each site is aggregated before banding so a
    busy plug cannot inflate its site's plug count.
    """
    return period_bands(
        conn,
        "WITH site_use AS (SELECT st.id AS site_id, "
        "COUNT(DISTINCT cn.id) AS plugs, COUNT(ss.id) AS sessions, "
        "COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(ss.amount_cents), 0) AS amount_cents FROM sites st "
        "LEFT JOIN charge_points cp ON cp.site_id = st.id LEFT JOIN connectors cn "
        "ON cn.charge_point_id = cp.id LEFT JOIN sessions ss ON ss.connector_id = cn.id "
        "AND ss.status = 'completed' AND ss.ended_at >= ? AND ss.ended_at < ? "
        "GROUP BY st.id) SELECT CASE WHEN plugs = 0 THEN 'no_plugs' WHEN plugs = 1 "
        "THEN 'single_plug' WHEN plugs <= 3 THEN 'two_or_three' ELSE 'four_plus' END "
        "AS density_band, COUNT(*) AS sites, COALESCE(SUM(plugs), 0) AS connectors, "
        "COALESCE(SUM(sessions), 0) AS sessions, COALESCE(SUM(energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(amount_cents), 0) AS amount_cents FROM site_use "
        "GROUP BY density_band",
        start,
        end,
        rows_key="bands",
        key="density_band",
        labels=("no_plugs", "single_plug", "two_or_three", "four_plus"),
        ints=("sites", "connectors", "sessions", "energy_mwh", "amount_cents"),
        derived=(
            SESSION_SHARE,
            SESSION_AMOUNT_AVERAGE,
            ("sessions_per_site_milli", "avg_milli", "sessions", "sites"),
            ("sessions_per_connector_milli", "avg_milli", "sessions", "connectors"),
        ),
        totals=("sites", "connectors", "sessions"),
    )


def charge_point_plug_count_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Period faults by how many plugs a charge point carries.

    Multi-plug points share one cabinet, so a cabinet fault
    strands more drivers there; banding by plug count shows
    whether fault load follows that exposure or sits on
    single-plug units. A point with no plug fitted is its own
    band. Faults count by reported date, distinct-counted so
    plug rows cannot multiply one cabinet fault.
    """
    return period_bands(
        conn,
        "WITH point_load AS (SELECT mp.id AS point_id, "
        "COUNT(DISTINCT cn.id) AS plugs, COUNT(DISTINCT mf.id) AS faults, "
        "COUNT(DISTINCT CASE WHEN mf.severity IN ('high', 'critical') THEN mf.id END) "
        "AS severe, COUNT(DISTINCT CASE WHEN mf.status IN "
        "('open', 'acknowledged', 'in_progress') THEN mf.id END) AS open_faults, "
        "COUNT(DISTINCT CASE WHEN mf.status IN ('resolved', 'closed') THEN mf.id END) "
        "AS resolved FROM charge_points mp LEFT JOIN connectors cn "
        "ON cn.charge_point_id = mp.id LEFT JOIN faults mf "
        "ON mf.charge_point_id = mp.id AND mf.reported_at >= ? AND mf.reported_at < ? "
        "GROUP BY mp.id) SELECT CASE plugs WHEN 0 THEN 'no_plugs' WHEN 1 THEN "
        "'single_plug' WHEN 2 THEN 'two_plugs' ELSE 'three_plus' END AS plug_band, "
        "COUNT(*) AS charge_points, COALESCE(SUM(plugs), 0) AS connectors, "
        "COALESCE(SUM(faults), 0) AS faults, COALESCE(SUM(severe), 0) AS severe, "
        "COALESCE(SUM(open_faults), 0) AS open_faults, COALESCE(SUM(resolved), 0) "
        "AS resolved FROM point_load GROUP BY plug_band",
        start,
        end,
        rows_key="bands",
        key="plug_band",
        labels=("no_plugs", "single_plug", "two_plugs", "three_plus"),
        ints=("charge_points", "connectors", "faults", "severe", "open_faults", "resolved"),
        derived=(
            ("faults_per_point_milli", "avg_milli", "faults", "charge_points"),
            SEVERE_FAULT_RATE,
            OPEN_FAULT_RATE,
        ),
        totals=("charge_points", "connectors", "faults"),
    )


def connector_point_power_ratio_sessions(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Completed charging by plug power against its point's cap.

    A plug rated far below its charge point is derated estate:
    drivers queue for nameplate the plug cannot deliver. A
    plug rated above its point can never reach its own label.
    Banding completed sessions by that ratio shows which
    mismatch actually carries traffic, with idle minutes
    beside energy so slow plugs cannot hide behind volume.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cn.max_power_kw * 2 < cp.max_power_kw "
        "THEN 'under_half' WHEN cn.max_power_kw < cp.max_power_kw THEN 'half_to_under' "
        "WHEN cn.max_power_kw = cp.max_power_kw THEN 'matched' ELSE 'over_point' END "
        "AS ratio_band, COUNT(DISTINCT cn.id) AS connectors, COUNT(ss.id) AS sessions, "
        "COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(ss.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(ss.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT ss.customer_id) AS customers FROM connectors cn "
        "JOIN charge_points cp ON cp.id = cn.charge_point_id LEFT JOIN sessions ss "
        "ON ss.connector_id = cn.id AND ss.status = 'completed' "
        "AND ss.ended_at >= ? AND ss.ended_at < ? GROUP BY ratio_band",
        start,
        end,
        rows_key="bands",
        key="ratio_band",
        labels=("under_half", "half_to_under", "matched", "over_point"),
        ints=("connectors", "sessions", "energy_mwh", "amount_cents", "idle_minutes", "customers"),
        derived=(
            SESSION_SHARE,
            SESSION_ENERGY_AVERAGE,
            ("average_idle_milli_minutes", "avg_milli", "idle_minutes", "sessions"),
        ),
        totals=("connectors", "sessions", "energy_mwh"),
    )


def charge_point_model_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation outcomes by charge point model in a period.

    Model sessions show what a model sold; this shows what
    drivers tried to book on it. A model with heavy no-shows
    may be hard to find or hard to start, and its held plugs
    were capacity nobody else could take. Reservations count
    by booked start; an unrecorded model is named unknown.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(mp.model, 'unknown') AS model, "
        "COUNT(DISTINCT mp.id) AS charge_points, COUNT(DISTINCT cn.id) AS connectors, "
        "COUNT(rb.id) AS reservations, COALESCE(SUM(rb.status = 'completed'), 0) "
        "AS completed, COALESCE(SUM(rb.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(rb.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(rb.hold_fee_cents), 0) AS hold_fees_cents, "
        "COUNT(DISTINCT rb.customer_id) AS customers FROM charge_points mp "
        "LEFT JOIN connectors cn ON cn.charge_point_id = mp.id "
        "LEFT JOIN reservations rb ON rb.connector_id = cn.id "
        "AND rb.starts_at >= ? AND rb.starts_at < ? GROUP BY model "
        "ORDER BY reservations DESC, model",
        start,
        end,
        rows_key="models",
        strs=("model",),
        ints=(
            "charge_points",
            "connectors",
            "reservations",
            "completed",
            "no_show",
            "cancelled",
            "hold_fees_cents",
            "customers",
        ),
        derived=(
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
            ("reservations_per_point_milli", "avg_milli", "reservations", "charge_points"),
        ),
        totals=("charge_points", "reservations", "hold_fees_cents"),
    )


def site_timezone_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation outcomes by site timezone in a period.

    Booking windows are promised in local time, so a timezone
    whose reservations cancel or no-show at a higher rate may
    be where window arithmetic or driver messaging misleads.
    Sites keep their timezone row even with no booking, and
    hold fees ride beside outcomes so a small timezone with
    expensive holds is not read as a small problem.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(st.timezone, 'unknown') AS timezone, "
        "COUNT(DISTINCT st.id) AS sites, COUNT(DISTINCT cp.id) AS charge_points, "
        "COUNT(DISTINCT cn.id) AS connectors, COUNT(rb.id) AS reservations, "
        "COALESCE(SUM(rb.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(rb.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(rb.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(rb.hold_fee_cents), 0) AS hold_fees_cents, "
        "COUNT(DISTINCT rb.customer_id) AS customers FROM sites st "
        "LEFT JOIN charge_points cp ON cp.site_id = st.id "
        "LEFT JOIN connectors cn ON cn.charge_point_id = cp.id "
        "LEFT JOIN reservations rb ON rb.connector_id = cn.id "
        "AND rb.starts_at >= ? AND rb.starts_at < ? GROUP BY timezone "
        "ORDER BY reservations DESC, timezone",
        start,
        end,
        rows_key="timezones",
        strs=("timezone",),
        ints=(
            "sites",
            "charge_points",
            "connectors",
            "reservations",
            "completed",
            "no_show",
            "cancelled",
            "hold_fees_cents",
            "customers",
        ),
        derived=(
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
            ("reservations_per_site_milli", "avg_milli", "reservations", "sites"),
            ("average_hold_fee_milli_cents", "avg_milli", "hold_fees_cents", "reservations"),
        ),
        totals=("sites", "reservations", "hold_fees_cents"),
    )


def site_standard_mix_open_faults(conn: sqlite3.Connection) -> Record:
    """Open faults by how many plug standards a site installs.

    A site serving several standards carries more cable and
    protocol variety to maintain; this asks whether its open
    fault queue is heavier per site than a single-standard
    site's, or whether variety is free. Sites with no plug
    fitted are separate, and faults are distinct-counted so
    a many-plug site cannot inflate one cabinet fault.
    """
    return band_report(
        conn,
        "WITH site_mix AS (SELECT st.id AS site_id, "
        "COUNT(DISTINCT cn.standard) AS standards, COUNT(DISTINCT cn.id) AS plugs, "
        "COUNT(DISTINCT CASE WHEN sf.status IN ('open', 'acknowledged', 'in_progress') "
        "THEN sf.id END) AS open_faults, COUNT(DISTINCT CASE WHEN sf.severity IN "
        "('high', 'critical') AND sf.status IN ('open', 'acknowledged', 'in_progress') "
        "THEN sf.id END) AS severe_open FROM sites st "
        "LEFT JOIN charge_points cp ON cp.site_id = st.id "
        "LEFT JOIN connectors cn ON cn.charge_point_id = cp.id "
        "LEFT JOIN faults sf ON sf.charge_point_id = cp.id GROUP BY st.id) "
        "SELECT CASE standards WHEN 0 THEN 'no_plugs' WHEN 1 THEN 'single_standard' "
        "WHEN 2 THEN 'two_standards' ELSE 'three_plus' END AS mix_band, "
        "COUNT(*) AS sites, COALESCE(SUM(plugs), 0) AS connectors, "
        "COALESCE(SUM(open_faults), 0) AS open_faults, "
        "COALESCE(SUM(severe_open), 0) AS severe_open FROM site_mix GROUP BY mix_band",
        rows_key="bands",
        key="mix_band",
        labels=("no_plugs", "single_standard", "two_standards", "three_plus"),
        ints=("sites", "connectors", "open_faults", "severe_open"),
        derived=(
            ("connectors_per_site_milli", "avg_milli", "connectors", "sites"),
            ("open_per_site_milli", "avg_milli", "open_faults", "sites"),
            ("severe_permille", "permille", "severe_open", "open_faults"),
        ),
        totals=("sites", "connectors", "open_faults"),
    )
