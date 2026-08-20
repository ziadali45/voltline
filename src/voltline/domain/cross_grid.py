"""Cross-grid reports: estate attributes against demand."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    NO_SHOW_RATE,
    POWER_BANDS,
    RESERVATION_COMPLETION,
    SESSION_AMOUNT_AVERAGE,
    SESSION_ENERGY_AVERAGE,
    SESSION_SHARE,
    band_report,
    period_bands,
    period_labels,
)
from voltline.specs_energy import CERTIFICATE_SOURCES, STORAGE_CHEMISTRIES
from voltline.specs_grid import CONSTRAINT_KINDS, CONSTRAINT_SOURCES, OFFER_DIRECTIONS
from voltline.specs_network import (
    CONNECTOR_STANDARDS,
    SITE_STATUSES,
)
from voltline.store import Record


def site_city_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by site city in a period.

    City is the unit drivers and councils think in, and a site with no
    city recorded is invisible to both. Sessions by city, unknown
    apart, shows where charging actually happens against where the
    estate claims to be.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(cys.city, 'unknown_city') AS city, "
        "COUNT(DISTINCT cys.id) AS sites, COUNT(DISTINCT cyp.id) AS charge_points, "
        "COUNT(DISTINCT cyc.id) AS connectors, COUNT(cyss.id) AS sessions, "
        "COALESCE(SUM(cyss.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(cyss.amount_cents), "
        "0) AS amount_cents, COUNT(DISTINCT cyss.customer_id) AS customers, "
        "COALESCE(SUM(cyss.idle_minutes), 0) AS idle_minutes FROM sites cys JOIN "
        "charge_points cyp ON cyp.site_id = cys.id JOIN connectors cyc ON "
        "cyc.charge_point_id = cyp.id LEFT JOIN sessions cyss ON cyss.connector_id = cyc.id "
        "AND cyss.status = 'completed' AND cyss.ended_at >= ? AND cyss.ended_at < ? GROUP "
        "BY city ORDER BY sites DESC, city",
        start,
        end,
        rows_key="cities",
        strs=("city",),
        ints=(
            "sites",
            "charge_points",
            "connectors",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "customers",
            "idle_minutes",
        ),
        derived=(
            SESSION_SHARE,
            ("sessions_per_site_milli", "avg_milli", "sessions", "sites"),
            SESSION_AMOUNT_AVERAGE,
        ),
        totals=("sites", "sessions", "energy_mwh", "amount_cents"),
    )


def connector_standard_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Connector faults by plug standard in a period.

    A standard whose plugs fault often is a procurement signal, but
    only faults pinned to a connector count. Connector faults by
    standard, with unpinned faults excluded by the join, keeps that
    signal clean.
    """
    return period_bands(
        conn,
        "SELECT sfc.standard AS standard, COUNT(DISTINCT sfc.id) AS "
        "connectors, COUNT(DISTINCT sfc.charge_point_id) AS charge_points, COUNT(sff.id) AS "
        "faults, COALESCE(SUM(sff.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(sff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(sff.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM connectors sfc LEFT JOIN faults sff ON sff.connector_id = "
        "sfc.id AND sff.reported_at >= ? AND sff.reported_at < ? GROUP BY standard ORDER BY "
        "connectors DESC, standard",
        start,
        end,
        rows_key="standards",
        key="standard",
        labels=CONNECTOR_STANDARDS,
        ints=("connectors", "charge_points", "faults", "severe", "open_faults", "resolved_faults"),
        derived=(
            ("faults_per_connector_milli", "avg_milli", "faults", "connectors"),
            ("severe_permille", "permille", "severe", "faults"),
            ("open_permille", "permille", "open_faults", "faults"),
        ),
        totals=("connectors", "faults", "severe", "open_faults"),
    )


def charge_point_model_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by charger model in a period.

    Model is where firmware, spares and vendor contracts meet.
    Sessions by model, unknown model apart, shows which hardware earns
    and which merely occupies bays.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(mdp.model, 'unknown_model') AS model, "
        "COUNT(DISTINCT mdp.id) AS charge_points, COUNT(DISTINCT mdc.id) AS connectors, "
        "COUNT(DISTINCT mdp.site_id) AS sites, COUNT(mdss.id) AS sessions, "
        "COALESCE(SUM(mdss.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(mdss.amount_cents), "
        "0) AS amount_cents, COUNT(DISTINCT mdss.customer_id) AS customers FROM "
        "charge_points mdp LEFT JOIN connectors mdc ON mdc.charge_point_id = mdp.id LEFT "
        "JOIN sessions mdss ON mdss.connector_id = mdc.id AND mdss.status = 'completed' AND "
        "mdss.ended_at >= ? AND mdss.ended_at < ? GROUP BY model ORDER BY charge_points "
        "DESC, model",
        start,
        end,
        rows_key="models",
        strs=("model",),
        ints=(
            "charge_points",
            "connectors",
            "sites",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "customers",
        ),
        derived=(
            SESSION_SHARE,
            ("sessions_per_point_milli", "avg_milli", "sessions", "charge_points"),
            SESSION_ENERGY_AVERAGE,
        ),
        totals=("charge_points", "sessions", "energy_mwh", "amount_cents"),
    )


def site_status_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservations by current site status in a period.

    A booking at a site now in maintenance is a promise that will be
    broken at the barrier. Reservations by current site status counts
    that broken promise before the driver arrives.
    """
    return period_bands(
        conn,
        "SELECT srs.status AS site_status, COUNT(DISTINCT srs.id) AS "
        "sites, COUNT(DISTINCT src.id) AS connectors, COUNT(srr.id) AS reservations, "
        "COALESCE(SUM(srr.status = 'completed'), 0) AS completed, COALESCE(SUM(srr.status = "
        "'booked'), 0) AS booked, COALESCE(SUM(srr.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(srr.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(srr.hold_fee_cents), 0) AS hold_fees_cents, COUNT(DISTINCT "
        "srr.customer_id) AS customers FROM sites srs JOIN charge_points srp ON srp.site_id "
        "= srs.id JOIN connectors src ON src.charge_point_id = srp.id LEFT JOIN "
        "reservations srr ON srr.connector_id = src.id AND srr.starts_at >= ? AND "
        "srr.starts_at < ? GROUP BY site_status ORDER BY sites DESC, site_status",
        start,
        end,
        rows_key="statuses",
        key="site_status",
        labels=SITE_STATUSES,
        ints=(
            "sites",
            "connectors",
            "reservations",
            "completed",
            "booked",
            "no_show",
            "cancelled",
            "hold_fees_cents",
            "customers",
        ),
        derived=(
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
            ("reservations_per_site_milli", "avg_milli", "reservations", "sites"),
        ),
        totals=("sites", "reservations", "hold_fees_cents"),
    )


def load_event_cap_band_sites(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by cap size band in a period.

    A shallow cap trims peaks; a deep cap turns drivers away. Events
    by cap band, with active-site events inside each band, shows how
    much curtailment was deep enough to matter where it landed.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cbe.cap_kw < 100 THEN 'under_100kw' WHEN "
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
        start,
        end,
        rows_key="bands",
        key="cap_band",
        labels=("under_100kw", "100_to_199kw", "200_to_399kw", "400_plus_kw"),
        ints=(
            "events",
            "completed",
            "active_events",
            "scheduled",
            "cap_kw_total",
            "min_cap_kw",
            "max_cap_kw",
            "sites",
            "active_site_events",
        ),
        derived=(
            ("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
            ("completion_permille", "permille", "completed", "events"),
            ("active_site_permille", "permille", "active_site_events", "events"),
        ),
        totals=("events", "cap_kw_total", "active_site_events"),
    )


def connector_power_band_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservations by connector power band in a period.

    Drivers book rapid plugs for speed and slow plugs for dwell, and
    no-shows differ between the two. Reservations by connector power
    band shows where booked demand evaporates.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN pwr.max_power_kw < 22 THEN 'under_22kw' WHEN "
        "pwr.max_power_kw < 50 THEN '22_to_49kw' WHEN pwr.max_power_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS power_band, COUNT(DISTINCT pwr.id) AS "
        "connectors, COUNT(pwrr.id) AS reservations, COALESCE(SUM(pwrr.status = "
        "'completed'), 0) AS completed, COALESCE(SUM(pwrr.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(pwrr.status = 'no_show'), 0) AS no_show, COALESCE(SUM(pwrr.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(pwrr.hold_fee_cents), 0) AS "
        "hold_fees_cents, COUNT(DISTINCT pwrr.customer_id) AS customers FROM connectors pwr "
        "LEFT JOIN reservations pwrr ON pwrr.connector_id = pwr.id AND pwrr.starts_at >= ? "
        "AND pwrr.starts_at < ? GROUP BY power_band ORDER BY connectors DESC, power_band",
        start,
        end,
        rows_key="bands",
        key="power_band",
        labels=POWER_BANDS,
        ints=(
            "connectors",
            "reservations",
            "completed",
            "booked",
            "no_show",
            "cancelled",
            "hold_fees_cents",
            "customers",
        ),
        derived=(
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
            ("reservations_per_connector_milli", "avg_milli", "reservations", "connectors"),
        ),
        totals=("connectors", "reservations", "hold_fees_cents"),
    )


def grid_constraint_kind_curtailments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Curtailment delivery by grid constraint kind in a period.

    An import cap that never curtails is paperwork; one that fails
    its targets is a compliance risk. Curtailments under each kind
    of constraint, kinds with none seeded apart, separates the two.
    """
    return period_bands(
        conn,
        "SELECT gkc.kind AS kind, COUNT(DISTINCT gkc.id) AS constraints, "
        "COUNT(DISTINCT gkc.site_id) AS sites, COALESCE(MAX(gkc.limit_kw), 0) AS max_limit_kw, "
        "COUNT(gke.id) AS events, COALESCE(SUM(gke.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(gke.status = 'failed'), 0) AS failed, COALESCE(SUM(gke.target_kw), 0) AS "
        "target_kw_total FROM grid_constraints gkc LEFT JOIN curtailment_events gke ON "
        "gke.grid_constraint_id = gkc.id AND gke.starts_at >= ? AND gke.starts_at < ? GROUP BY "
        "kind ORDER BY constraints DESC, kind",
        start,
        end,
        rows_key="kinds",
        key="kind",
        labels=CONSTRAINT_KINDS,
        ints=(
            "constraints",
            "sites",
            "max_limit_kw",
            "events",
            "completed",
            "failed",
            "target_kw_total",
        ),
        derived=(
            ("events_per_constraint_milli", "avg_milli", "events", "constraints"),
            ("curtailment_completion_permille", "permille", "completed", "events"),
            ("target_per_event_milli_kw", "avg_milli", "target_kw_total", "events"),
        ),
        totals=("constraints", "events", "target_kw_total"),
    )


def grid_constraint_source_offers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Flexibility offers by constraint source in a period.

    Offers answering a distribution operator behave differently from
    offers answering an aggregator, in price and in acceptance.
    Offers pinned to constraints by who imposed the constraint shows
    whose signal the estate actually trades against.
    """
    return period_bands(
        conn,
        "SELECT gso.source AS source, COUNT(DISTINCT gso.id) AS "
        "constraints, COUNT(DISTINCT gso.site_id) AS sites, COUNT(gof.id) AS offers, "
        "COALESCE(SUM(gof.offered_kw), 0) AS offered_kw_total, COALESCE(SUM(gof.offered_kw * "
        "gof.price_cents_per_kw), 0) AS offered_value_cents, COALESCE(SUM(gof.status IN "
        "('accepted', 'dispatched', 'settled')), 0) AS accepted_or_beyond, "
        "COALESCE(SUM(gof.status = 'rejected'), 0) AS rejected FROM grid_constraints gso LEFT "
        "JOIN flexibility_offers gof ON gof.grid_constraint_id = gso.id AND gof.starts_at >= ? "
        "AND gof.starts_at < ? GROUP BY source ORDER BY constraints DESC, source",
        start,
        end,
        rows_key="sources",
        key="source",
        labels=CONSTRAINT_SOURCES,
        ints=(
            "constraints",
            "sites",
            "offers",
            "offered_kw_total",
            "offered_value_cents",
            "accepted_or_beyond",
            "rejected",
        ),
        derived=(
            ("offers_per_constraint_milli", "avg_milli", "offers", "constraints"),
            ("offer_acceptance_permille", "permille", "accepted_or_beyond", "offers"),
            ("offered_per_offer_milli_kw", "avg_milli", "offered_kw_total", "offers"),
        ),
        totals=("constraints", "offers", "offered_kw_total"),
    )


def flexibility_direction_site_status(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Flexibility offers by direction against site status in a period.

    A reduce offer from a site in maintenance promises load that may
    not exist. Offers by direction, with constrained and active-site
    offers inside each, weighs the promise against the estate.
    """
    return period_bands(
        conn,
        "SELECT fdo.direction AS direction, COUNT(*) AS offers, "
        "COUNT(DISTINCT fdo.site_id) AS sites, COALESCE(SUM(fdo.grid_constraint_id IS NOT "
        "NULL), 0) AS constrained_offers, COALESCE(SUM(fdo.offered_kw), 0) AS offered_kw_total, "
        "COALESCE(MAX(fdo.price_cents_per_kw), 0) AS max_price_cents_per_kw, "
        "COALESCE(SUM(fdo.status = 'settled'), 0) AS settled, COALESCE(SUM(fds.status = "
        "'active'), 0) AS active_site_offers, COALESCE(SUM(fds.status = 'maintenance'), 0) AS "
        "maintenance_site_offers FROM flexibility_offers fdo JOIN sites fds ON fds.id = "
        "fdo.site_id WHERE fdo.starts_at >= ? AND fdo.starts_at < ? GROUP BY direction ORDER BY "
        "offers DESC, direction",
        start,
        end,
        rows_key="directions",
        key="direction",
        labels=OFFER_DIRECTIONS,
        ints=(
            "offers",
            "sites",
            "constrained_offers",
            "offered_kw_total",
            "max_price_cents_per_kw",
            "settled",
            "active_site_offers",
            "maintenance_site_offers",
        ),
        derived=(
            ("constrained_offer_permille", "permille", "constrained_offers", "offers"),
            ("offered_kw_per_offer_milli", "avg_milli", "offered_kw_total", "offers"),
            ("active_site_offer_permille", "permille", "active_site_offers", "offers"),
        ),
        totals=("offers", "offered_kw_total", "constrained_offers"),
    )


def curtailment_target_band_constraints(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Curtailment events by target size band in a period.

    Small targets fail for noise; large targets fail for physics.
    Events by target band, with import-cap events inside each band,
    shows which size of ask the estate cannot deliver.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cte.target_kw < 40 THEN 'under_40kw' WHEN "
        "cte.target_kw < 90 THEN '40_to_89kw' WHEN cte.target_kw < 160 THEN '90_to_159kw' ELSE "
        "'160_plus_kw' END AS target_band, COUNT(*) AS events, COUNT(DISTINCT "
        "cte.grid_constraint_id) AS constraints, COUNT(DISTINCT ctg.site_id) AS sites, "
        "COALESCE(SUM(cte.status = 'completed'), 0) AS completed, COALESCE(SUM(cte.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(cte.target_kw), 0) AS target_kw_total, "
        "COALESCE(SUM(ctg.kind = 'import_cap'), 0) AS import_cap_events FROM curtailment_events "
        "cte JOIN grid_constraints ctg ON ctg.id = cte.grid_constraint_id WHERE cte.starts_at "
        ">= ? AND cte.starts_at < ? GROUP BY target_band ORDER BY events DESC, target_band",
        start,
        end,
        rows_key="bands",
        key="target_band",
        labels=("under_40kw", "40_to_89kw", "90_to_159kw", "160_plus_kw"),
        ints=(
            "events",
            "constraints",
            "sites",
            "completed",
            "failed",
            "target_kw_total",
            "import_cap_events",
        ),
        derived=(
            ("target_band_completion_permille", "permille", "completed", "events"),
            ("target_band_failure_permille", "permille", "failed", "events"),
            ("average_target_milli_kw", "avg_milli", "target_kw_total", "events"),
        ),
        totals=("events", "target_kw_total"),
    )


def storage_chemistry_dispatches(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage dispatches by battery chemistry in a period.

    Chemistry decides cycle life, so dispatch intensity per chemistry
    is a wear ledger. Dispatches by chemistry, idle chemistries
    seeded apart, shows which cells earn their degradation.
    """
    return period_bands(
        conn,
        "SELECT scu.chemistry AS chemistry, COUNT(DISTINCT scu.id) AS "
        "units, COUNT(DISTINCT scu.site_id) AS sites, COALESCE(MAX(scu.capacity_kwh), 0) AS "
        "max_capacity_kwh, COUNT(scd.id) AS dispatches, COALESCE(SUM(scd.status = 'completed'), "
        "0) AS completed, COALESCE(SUM(scd.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(scd.planned_energy_mwh), 0) AS planned_energy_mwh, "
        "COALESCE(SUM(scd.direction = 'discharge'), 0) AS discharge_dispatches, "
        "COALESCE(SUM(scd.reason = 'grid_support'), 0) AS grid_support_dispatches FROM "
        "storage_units scu LEFT JOIN storage_dispatches scd ON scd.storage_unit_id = scu.id AND "
        "scd.starts_at >= ? AND scd.starts_at < ? GROUP BY chemistry ORDER BY units DESC, "
        "chemistry",
        start,
        end,
        rows_key="chemistries",
        key="chemistry",
        labels=STORAGE_CHEMISTRIES,
        ints=(
            "units",
            "sites",
            "max_capacity_kwh",
            "dispatches",
            "completed",
            "failed",
            "planned_energy_mwh",
            "discharge_dispatches",
            "grid_support_dispatches",
        ),
        derived=(
            ("dispatches_per_unit_milli", "avg_milli", "dispatches", "units"),
            ("dispatch_completion_permille", "permille", "completed", "dispatches"),
            (
                "planned_energy_per_dispatch_milli_mwh",
                "avg_milli",
                "planned_energy_mwh",
                "dispatches",
            ),
        ),
        totals=("units", "dispatches", "planned_energy_mwh"),
    )


def certificate_source_site_coverage(conn: sqlite3.Connection, today: date) -> Record:
    """Certificates covering a date by source against site status.

    A certificate held against a site in maintenance covers energy
    nobody sold. Certificates whose period covers the date, by
    source with active-site holdings inside each, keeps the green
    claim tied to a trading site.
    """
    return band_report(
        conn,
        "SELECT csc.source AS source, COUNT(*) AS certificates, "
        "COUNT(DISTINCT csc.site_id) AS sites, COALESCE(SUM(csc.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(csc.status = 'issued'), 0) AS issued, COALESCE(SUM(csc.status = "
        "'retired'), 0) AS retired, COALESCE(SUM(csc.status = 'transferred'), 0) AS "
        "transferred, COALESCE(SUM(css.status = 'active'), 0) AS active_site_certificates, "
        "COUNT(DISTINCT csc.registry) AS registries FROM renewable_certificates csc JOIN sites "
        "css ON css.id = csc.site_id WHERE csc.period_start <= ? AND csc.period_end >= ? GROUP "
        "BY source ORDER BY certificates DESC, source",
        (today.isoformat(), today.isoformat()),
        rows_key="sources",
        key="source",
        labels=CERTIFICATE_SOURCES,
        ints=(
            "certificates",
            "sites",
            "energy_mwh",
            "issued",
            "retired",
            "transferred",
            "active_site_certificates",
            "registries",
        ),
        derived=(
            ("certificate_retirement_permille", "permille", "retired", "certificates"),
            ("energy_per_certificate_milli_mwh", "avg_milli", "energy_mwh", "certificates"),
            (
                "active_site_certificate_permille",
                "permille",
                "active_site_certificates",
                "certificates",
            ),
        ),
        totals=("certificates", "energy_mwh"),
        today=today,
    )
