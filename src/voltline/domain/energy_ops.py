"""Energy assets: storage dispatch and renewable certificates.

A storage unit's state of charge is operation-owned: dispatches move
it by the energy they actually deliver, never by a typed-in number.
Certificates retire against a period once; a retired certificate
cannot be transferred or retired again.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    insert,
    load,
    require_text,
    sweep_due,
)
from voltline.domain.family import load_in_status, move_record, refuse_when
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, validate_window


def install_storage_unit(conn: sqlite3.Connection, *, actor: str, site_id: int,
                         name: str, chemistry: str, capacity_kwh: int,
                         max_discharge_kw: int,
                         installed_on: date | None = None,
                         serial: str | None = None) -> Record:
    """Register a battery in commissioning; it dispatches once online."""
    refuse_when(max_discharge_kw > capacity_kwh * 4,
                f"discharge {max_discharge_kw} kW is implausible for a {capacity_kwh} kWh unit",
                code="implausible_discharge", error=ValidationError)
    with transaction(conn):
        load_in_status(conn, "site", site_id, ("planned", "active", "maintenance"),
                    f"cannot install storage at site {site_id} while it is" " {status} (allowed:"
                    " planned, active, maintenance)", code="invalid_state")
        return insert(conn, "storage_unit", actor, site_id=site_id, name=name,
            chemistry=chemistry, capacity_kwh=capacity_kwh,
            max_discharge_kw=max_discharge_kw, status="commissioning",
            state_of_charge_pct=50,
            installed_on=installed_on.isoformat() if installed_on else None,
            serial=serial)


def commission_storage_unit(conn: sqlite3.Connection, unit_id: int, *, actor: str) -> Record:
    return move_record(conn, "storage_unit", unit_id, actor, ("commissioning", "offline"), "online",
                f"cannot commission storage storage_unit {unit_id} while it is" " {status}"
                " (allowed: commissioning, offline)", code="invalid_state")


def take_storage_offline(conn: sqlite3.Connection, unit_id: int, *, actor: str) -> Record:
    """Offline only with no running dispatch relying on the unit."""
    with transaction(conn):
        running = conn.execute(
            "SELECT id FROM storage_dispatches WHERE storage_unit_id = ?"
            " AND status = 'running'", (unit_id,)).fetchone()
        if running is not None:
            raise ConflictError(
                f"dispatch {int(running['id'])} is running on unit {unit_id}",
                code="dispatch_running")
        return move_record(conn, "storage_unit", unit_id, actor, ("online",), "offline",
                    f"cannot take storage offline storage_unit {unit_id} while it is" " {status}"
                    " (allowed: online)", code="invalid_state")


def decommission_storage_unit(conn: sqlite3.Connection, unit_id: int, *, actor: str) -> Record:
    """Decommission a drained unit; stored energy must go somewhere first."""
    with transaction(conn):
        unit = load_in_status(conn, "storage_unit", unit_id, ("commissioning", "online", "offline"),
                    f"cannot decommission storage storage_unit {unit_id} while it is" " {status}"
                    " (allowed: commissioning, online, offline)", code="invalid_state")
        charge_pct = as_int(unit, "state_of_charge_pct")
        refuse_when(charge_pct > 5,
                    f"unit {unit_id} still holds {charge_pct}% charge; discharge before"
                    " decommissioning", code="storage_not_drained", error=ConflictError)
        return apply(conn, "storage_unit", unit_id, actor, status="decommissioned")


def set_state_of_charge(conn: sqlite3.Connection, unit_id: int, *, actor: str,
                        state_of_charge_pct: int) -> Record:
    """Record a measured state of charge from the battery controller.

    This is a measurement correction, not a dispatch: it refuses on a
    decommissioned unit and outside 0..100 instead of clamping.
    """
    refuse_when(not (0 <= state_of_charge_pct <= 100),
                f"state of charge {state_of_charge_pct} outside 0..100", code="bad_state_of_charge",
                error=ValidationError)
    with transaction(conn):
        load_in_status(conn, "storage_unit", unit_id, ("commissioning", "online", "offline"),
                    f"cannot measure state of charge on storage_unit {unit_id} while it"
                    " is" " {status} (allowed: commissioning, online, offline)",
                    code="invalid_state")
        return apply(conn, "storage_unit", unit_id, actor, state_of_charge_pct=state_of_charge_pct)


def schedule_dispatch(conn: sqlite3.Connection, *, actor: str,
                      storage_unit_id: int, direction: str, reason: str,
                      starts_at: datetime, ends_at: datetime,
                      planned_energy_mwh: int) -> Record:
    """Plan a dispatch window; overlapping windows on one unit refuse.

    Planned energy is bounded by what the unit can physically move in
    the window at its discharge rating, so a plan cannot promise the
    grid energy the battery cannot deliver.
    """
    validate_window(starts_at, ends_at)
    refuse_when(planned_energy_mwh <= 0, "planned dispatch energy must be positive",
                code="bad_dispatch_energy", error=ValidationError)
    with transaction(conn):
        unit = load_in_status(conn, "storage_unit", storage_unit_id, ("online",),
                    f"cannot dispatch storage_unit {storage_unit_id} while it is" " {status}"
                    " (allowed: online)", code="invalid_state")
        window_hours_milli = int(
            (ends_at - starts_at).total_seconds() * 1000 // 3600)
        deliverable_mwh = as_int(unit, "max_discharge_kw") \
            * window_hours_milli * 1000
        refuse_when(planned_energy_mwh > deliverable_mwh,
                    f"planned {planned_energy_mwh} mWh exceeds deliverable {deliverable_mwh} mWh"
                    " in the window", code="dispatch_beyond_rating", error=ConflictError)
        overlap = conn.execute(
            "SELECT id FROM storage_dispatches WHERE storage_unit_id = ?"
            " AND status IN ('scheduled', 'running')"
            " AND starts_at < ? AND ends_at > ?", (storage_unit_id, format_ts(ends_at),
             format_ts(starts_at))).fetchone()
        if overlap is not None:
            raise ConflictError(
                f"dispatch {int(overlap['id'])} already covers part of"
                f" this window on unit {storage_unit_id}",
                code="dispatch_overlap")
        return insert(conn, "storage_dispatch", actor,
            storage_unit_id=storage_unit_id, direction=direction,
            reason=reason, starts_at=format_ts(starts_at),
            ends_at=format_ts(ends_at), status="scheduled",
            planned_energy_mwh=planned_energy_mwh)


def start_dispatch(conn: sqlite3.Connection, dispatch_id: int, *, actor: str) -> Record:
    return move_record(conn, "storage_dispatch", dispatch_id, actor, ("scheduled",), "running",
                f"cannot start dispatch storage_dispatch {dispatch_id} while it is" " {status}"
                " (allowed: scheduled)", code="invalid_state")


def cancel_dispatch(conn: sqlite3.Connection, dispatch_id: int, *, actor: str) -> Record:
    return move_record(conn, "storage_dispatch", dispatch_id, actor, ("scheduled",), "cancelled",
                f"cannot cancel dispatch storage_dispatch {dispatch_id} while it is" " {status}"
                " (allowed: scheduled)", code="invalid_state")


def complete_dispatch(conn: sqlite3.Connection, dispatch_id: int, *,
                      actor: str, delivered_energy_mwh: int,
                      revenue_cents: int = 0) -> Record:
    """Complete a dispatch and move the unit's state of charge by it.

    Discharge drains, charge fills; the resulting percentage is
    computed from capacity and refuses outside 0..100 rather than
    clamping, because a dispatch that over-drains is a metering or
    planning error the operator must see.
    """
    refuse_when(delivered_energy_mwh < 0 or revenue_cents < 0,
                "delivered energy and revenue must not be negative", code="bad_dispatch_outcome",
                error=ValidationError)
    with transaction(conn):
        dispatch = load_in_status(conn, "storage_dispatch", dispatch_id, ("scheduled", "running"),
                    f"cannot complete dispatch storage_dispatch {dispatch_id} while it"
                    " is" " {status} (allowed: scheduled, running)", code="invalid_state")
        unit_id = as_int(dispatch, "storage_unit_id")
        unit = load(conn, "storage_unit", unit_id)
        capacity_mwh = as_int(unit, "capacity_kwh") * 1_000_000
        delta_pct = delivered_energy_mwh * 100 // capacity_mwh
        current_pct = as_int(unit, "state_of_charge_pct")
        if dispatch["direction"] == "discharge":
            resulting_pct = current_pct - delta_pct
        else:
            resulting_pct = current_pct + delta_pct
        refuse_when(not (0 <= resulting_pct <= 100),
                    f"dispatch {dispatch_id} would move unit {unit_id} to {resulting_pct}% charge",
                    code="dispatch_overruns_charge", error=ConflictError)
        apply(conn, "storage_unit", unit_id, actor,
              state_of_charge_pct=resulting_pct)
        return apply(conn, "storage_dispatch", dispatch_id, actor,
            status="completed", delivered_energy_mwh=delivered_energy_mwh,
            revenue_cents=revenue_cents)


def fail_dispatch(conn: sqlite3.Connection, dispatch_id: int, *, actor: str) -> Record:
    return move_record(conn, "storage_dispatch", dispatch_id, actor, ("scheduled", "running"),
                "failed",
                f"cannot fail dispatch storage_dispatch {dispatch_id} while it is" " {status}"
                " (allowed: scheduled, running)", code="invalid_state")


def register_certificate(conn: sqlite3.Connection, *, actor: str,
                         site_id: int, source: str, serial: str,
                         period_start: date, period_end: date,
                         energy_mwh: int,
                         registry: str | None = None) -> Record:
    """Register an issued certificate against a site and period."""
    refuse_when(period_end < period_start,
                f"certificate period {period_start}..{period_end} is inverted",
                code="certificate_period", error=ValidationError)
    refuse_when(energy_mwh <= 0, "certificate energy must be positive",
                code="bad_certificate_energy", error=ValidationError)
    with transaction(conn):
        load_in_status(conn, "site", site_id, ("planned", "active", "maintenance"),
                    f"cannot register certificates for site {site_id} while it is" " {status}"
                    " (allowed: planned, active, maintenance)", code="invalid_state")
        return insert(conn, "renewable_certificate", actor, site_id=site_id,
            source=source, serial=serial, registry=registry,
            period_start=period_start.isoformat(),
            period_end=period_end.isoformat(), energy_mwh=energy_mwh,
            status="issued")


def retire_certificate(conn: sqlite3.Connection, certificate_id: int, *,
                       actor: str, retired_on: date) -> Record:
    """Retire a certificate against sales in its own period."""
    with transaction(conn):
        certificate = load_in_status(conn, "renewable_certificate", certificate_id, ("issued",),
                    f"cannot retire certificate renewable_certificate {certificate_id} while it"
                    " is" " {status} (allowed: issued)", code="invalid_state")
        if retired_on.isoformat() < as_str(certificate, "period_start"):
            raise ConflictError(
                f"certificate {certificate_id} retired {retired_on} before"
                f" its period starts {certificate['period_start']}",
                code="certificate_retired_early")
        return apply(conn, "renewable_certificate", certificate_id, actor,
                     status="retired", retired_on=retired_on.isoformat())


def transfer_certificate(conn: sqlite3.Connection, certificate_id: int, *,
                         actor: str, transferred_to: str) -> Record:
    """Transfer an issued certificate to another holder, named on record."""
    transferred_to = require_text(
        transferred_to, 'transfer needs a named recipient', code='certificate_recipient_required')
    return move_record(conn, "renewable_certificate", certificate_id, actor, ("issued",),
                "transferred",
                f"cannot transfer certificate renewable_certificate {certificate_id} while it"
                " is" " {status} (allowed: issued)", code="invalid_state",
                transferred_to=transferred_to)


def sweep_expired_certificates(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Expire issued certificates whose period ended before today.

    Retirement after the period is normal (sales are reconciled in
    arrears), so only certificates still issued a full period later
    are swept: period_end more than 90 days before today.
    """
    cert_cutoff = today - timedelta(days=90)
    ids = sweep_due(conn, "renewable_certificate", actor=actor,
                    date_field="period_end", before=cert_cutoff,
                    from_statuses=("issued",), target="expired")
    return {"today": today.isoformat(), "expired": len(ids),
            "cutoff_period_end": cert_cutoff.isoformat()}


def certificate_coverage(conn: sqlite3.Connection, site_id: int, period_start: date,
                         period_end: date) -> Record:
    """Retired certificate energy against energy sold at a site.

    Sessions completed at the site in the period are the sales the
    certificates must cover; coverage below 1000 permille means some
    energy sold as renewable was not backed by a retired certificate.
    """
    coverage_site = load(conn, "site", site_id)
    sold = conn.execute(
        "SELECT COALESCE(SUM(covs.energy_mwh), 0) AS energy_mwh,"
        " COUNT(*) AS sessions FROM sessions covs"
        " JOIN connectors covc ON covc.id = covs.connector_id"
        " JOIN charge_points covp ON covp.id = covc.charge_point_id"
        " WHERE covp.site_id = ? AND covs.status = 'completed'"
        " AND covs.ended_at >= ? AND covs.ended_at < ?",
        (site_id, period_start.isoformat(), period_end.isoformat())).fetchone()
    covered = conn.execute(
        "SELECT COALESCE(SUM(covr.energy_mwh), 0) AS energy_mwh,"
        " COUNT(*) AS certificates FROM renewable_certificates covr"
        " WHERE covr.site_id = ? AND covr.status = 'retired'"
        " AND covr.period_start >= ? AND covr.period_end <= ?",
        (site_id, period_start.isoformat(), period_end.isoformat())).fetchone()
    sold_mwh = int(sold["energy_mwh"])
    covered_mwh = int(covered["energy_mwh"])
    return {
        "site_id": site_id, "site_status": coverage_site["status"],
        "period": [period_start.isoformat(), period_end.isoformat()],
        "sold_energy_mwh": sold_mwh, "sessions": int(sold["sessions"]),
        "retired_energy_mwh": covered_mwh,
        "certificates": int(covered["certificates"]),
        "coverage_permille": (covered_mwh * 1000 // sold_mwh) if sold_mwh else 0,
        "shortfall_mwh": max(sold_mwh - covered_mwh, 0),
    }
