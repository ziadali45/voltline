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
    require_status,
    transition,
)
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, validate_window


def install_storage_unit(conn: sqlite3.Connection, *, actor: str, site_id: int,
                         name: str, chemistry: str, capacity_kwh: int,
                         max_discharge_kw: int,
                         installed_on: date | None = None,
                         serial: str | None = None) -> Record:
    """Register a battery in commissioning; it dispatches once online."""
    if max_discharge_kw > capacity_kwh * 4:
        raise ValidationError(
            f"discharge {max_discharge_kw} kW is implausible for a"
            f" {capacity_kwh} kWh unit", code="implausible_discharge")
    with transaction(conn):
        host_site = load(conn, "site", site_id)
        require_status(host_site, "site", ("planned", "active", "maintenance"),
                       "install storage at")
        return insert(conn, "storage_unit", actor, site_id=site_id, name=name,
            chemistry=chemistry, capacity_kwh=capacity_kwh,
            max_discharge_kw=max_discharge_kw, status="commissioning",
            state_of_charge_pct=50,
            installed_on=installed_on.isoformat() if installed_on else None,
            serial=serial)


def commission_storage_unit(conn: sqlite3.Connection, unit_id: int, *, actor: str) -> Record:
    return transition(conn, "storage_unit", unit_id, target="online",
                      actor=actor, allowed=("commissioning", "offline"),
                      verb="commission storage")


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
        return transition(conn, "storage_unit", unit_id, target="offline",
                          actor=actor, allowed=("online",),
                          verb="take storage offline")


def decommission_storage_unit(conn: sqlite3.Connection, unit_id: int, *, actor: str) -> Record:
    """Decommission a drained unit; stored energy must go somewhere first."""
    with transaction(conn):
        unit = load(conn, "storage_unit", unit_id)
        require_status(unit, "storage_unit",
                       ("commissioning", "online", "offline"),
                       "decommission storage")
        charge_pct = as_int(unit, "state_of_charge_pct")
        if charge_pct > 5:
            raise ConflictError(
                f"unit {unit_id} still holds {charge_pct}% charge;"
                " discharge before decommissioning", code="storage_not_drained")
        return apply(conn, "storage_unit", unit_id, actor,
                     status="decommissioned")


def set_state_of_charge(conn: sqlite3.Connection, unit_id: int, *, actor: str,
                        state_of_charge_pct: int) -> Record:
    """Record a measured state of charge from the battery controller.

    This is a measurement correction, not a dispatch: it refuses on a
    decommissioned unit and outside 0..100 instead of clamping.
    """
    if not 0 <= state_of_charge_pct <= 100:
        raise ValidationError(
            f"state of charge {state_of_charge_pct} outside 0..100",
            code="bad_state_of_charge")
    with transaction(conn):
        unit = load(conn, "storage_unit", unit_id)
        require_status(unit, "storage_unit",
                       ("commissioning", "online", "offline"),
                       "measure state of charge on")
        return apply(conn, "storage_unit", unit_id, actor,
                     state_of_charge_pct=state_of_charge_pct)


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
    if planned_energy_mwh <= 0:
        raise ValidationError("planned dispatch energy must be positive",
                              code="bad_dispatch_energy")
    with transaction(conn):
        unit = load(conn, "storage_unit", storage_unit_id)
        require_status(unit, "storage_unit", ("online",), "dispatch")
        window_hours_milli = int(
            (ends_at - starts_at).total_seconds() * 1000 // 3600)
        deliverable_mwh = as_int(unit, "max_discharge_kw") \
            * window_hours_milli * 1000
        if planned_energy_mwh > deliverable_mwh:
            raise ConflictError(
                f"planned {planned_energy_mwh} mWh exceeds deliverable"
                f" {deliverable_mwh} mWh in the window",
                code="dispatch_beyond_rating")
        overlap = conn.execute(
            "SELECT id FROM storage_dispatches WHERE storage_unit_id = ?"
            " AND status IN ('scheduled', 'running')"
            " AND starts_at < ? AND ends_at > ?",
            (storage_unit_id, format_ts(ends_at),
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
    return transition(conn, "storage_dispatch", dispatch_id, target="running",
                      actor=actor, allowed=("scheduled",),
                      verb="start dispatch")


def cancel_dispatch(conn: sqlite3.Connection, dispatch_id: int, *, actor: str) -> Record:
    return transition(conn, "storage_dispatch", dispatch_id, target="cancelled",
                      actor=actor, allowed=("scheduled",),
                      verb="cancel dispatch")


def complete_dispatch(conn: sqlite3.Connection, dispatch_id: int, *,
                      actor: str, delivered_energy_mwh: int,
                      revenue_cents: int = 0) -> Record:
    """Complete a dispatch and move the unit's state of charge by it.

    Discharge drains, charge fills; the resulting percentage is
    computed from capacity and refuses outside 0..100 rather than
    clamping, because a dispatch that over-drains is a metering or
    planning error the operator must see.
    """
    if delivered_energy_mwh < 0 or revenue_cents < 0:
        raise ValidationError(
            "delivered energy and revenue must not be negative",
            code="bad_dispatch_outcome")
    with transaction(conn):
        dispatch = load(conn, "storage_dispatch", dispatch_id)
        require_status(dispatch, "storage_dispatch",
                       ("scheduled", "running"), "complete dispatch")
        unit_id = as_int(dispatch, "storage_unit_id")
        unit = load(conn, "storage_unit", unit_id)
        capacity_mwh = as_int(unit, "capacity_kwh") * 1_000_000
        delta_pct = delivered_energy_mwh * 100 // capacity_mwh
        current_pct = as_int(unit, "state_of_charge_pct")
        if dispatch["direction"] == "discharge":
            resulting_pct = current_pct - delta_pct
        else:
            resulting_pct = current_pct + delta_pct
        if not 0 <= resulting_pct <= 100:
            raise ConflictError(
                f"dispatch {dispatch_id} would move unit {unit_id} to"
                f" {resulting_pct}% charge", code="dispatch_overruns_charge")
        apply(conn, "storage_unit", unit_id, actor,
              state_of_charge_pct=resulting_pct)
        return apply(conn, "storage_dispatch", dispatch_id, actor,
            status="completed", delivered_energy_mwh=delivered_energy_mwh,
            revenue_cents=revenue_cents)


def fail_dispatch(conn: sqlite3.Connection, dispatch_id: int, *, actor: str) -> Record:
    return transition(conn, "storage_dispatch", dispatch_id, target="failed",
                      actor=actor, allowed=("scheduled", "running"),
                      verb="fail dispatch")


def register_certificate(conn: sqlite3.Connection, *, actor: str,
                         site_id: int, source: str, serial: str,
                         period_start: date, period_end: date,
                         energy_mwh: int,
                         registry: str | None = None) -> Record:
    """Register an issued certificate against a site and period."""
    if period_end < period_start:
        raise ValidationError(
            f"certificate period {period_start}..{period_end} is inverted",
            code="certificate_period")
    if energy_mwh <= 0:
        raise ValidationError("certificate energy must be positive",
                              code="bad_certificate_energy")
    with transaction(conn):
        certificate_site = load(conn, "site", site_id)
        require_status(certificate_site, "site",
                       ("planned", "active", "maintenance"),
                       "register certificates for")
        return insert(conn, "renewable_certificate", actor, site_id=site_id,
            source=source, serial=serial, registry=registry,
            period_start=period_start.isoformat(),
            period_end=period_end.isoformat(), energy_mwh=energy_mwh,
            status="issued")


def retire_certificate(conn: sqlite3.Connection, certificate_id: int, *,
                       actor: str, retired_on: date) -> Record:
    """Retire a certificate against sales in its own period."""
    with transaction(conn):
        certificate = load(conn, "renewable_certificate", certificate_id)
        require_status(certificate, "renewable_certificate", ("issued",),
                       "retire certificate")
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
    if not transferred_to.strip():
        raise ValidationError("transfer needs a named recipient",
                              code="certificate_recipient_required")
    return transition(conn, "renewable_certificate", certificate_id,
                      target="transferred", actor=actor, allowed=("issued",),
                      verb="transfer certificate",
                      transferred_to=transferred_to)


def sweep_expired_certificates(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Expire issued certificates whose period ended before today.

    Retirement after the period is normal (sales are reconciled in
    arrears), so only certificates still issued a full period later
    are swept: period_end more than 90 days before today.
    """
    cert_cutoff = (today - timedelta(days=90)).isoformat()
    certs_expired = 0
    with transaction(conn):
        stale_certs = conn.execute(
            "SELECT id FROM renewable_certificates WHERE status = 'issued'"
            " AND period_end < ? ORDER BY id", (cert_cutoff,)).fetchall()
        for stale_cert in stale_certs:
            apply(conn, "renewable_certificate", int(stale_cert["id"]), actor,
                  status="expired")
            certs_expired += 1
    return {"today": today.isoformat(), "expired": certs_expired,
            "cutoff_period_end": cert_cutoff}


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
