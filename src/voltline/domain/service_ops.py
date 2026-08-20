"""Service obligations: contracts, inspections and warranty claims.

A site under an active contract has a vendor bound to a response
time; an inspection scores a charge point and a failure takes it out
of service until it passes; a warranty claim tracks money owed by a
vendor for a repair. Each lifecycle refuses moves its status does
not allow instead of silently rewriting history.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    band_report,
    insert,
    load,
    refuse_if_exists,
    require_positive_cents,
    require_status,
    require_text,
    transition,
)
from voltline.domain.faults import open_blocking_faults
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction


def open_service_contract(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    vendor: str,
    tier: str,
    monthly_fee_cents: int,
    response_hours: int,
    starts_on: date,
    ends_on: date,
    auto_renew: bool = False,
    reference: str | None = None,
) -> Record:
    """Draft a contract; activation is a separate, checked move."""
    if ends_on <= starts_on:
        raise ValidationError(
            f"contract ends {ends_on} before it starts {starts_on}", code="contract_window"
        )
    if monthly_fee_cents < 0:
        raise ValidationError("monthly fee must not be negative", code="negative_fee")
    with transaction(conn):
        covered_site = load(conn, "site", site_id)
        require_status(
            covered_site, "site", ("planned", "active", "maintenance"), "contract service for"
        )
        refuse_if_exists(
            conn,
            "SELECT id FROM service_contracts WHERE site_id = ? AND vendor = ?"
            " AND status IN ('draft', 'active', 'suspended')",
            (site_id, vendor),
            f"site {site_id} already has a live {vendor} contract {{id}}",
            code="contract_exists",
            error=ConflictError,
        )
        return insert(
            conn,
            "service_contract",
            actor,
            site_id=site_id,
            vendor=vendor,
            tier=tier,
            status="draft",
            monthly_fee_cents=monthly_fee_cents,
            response_hours=response_hours,
            starts_on=starts_on.isoformat(),
            ends_on=ends_on.isoformat(),
            auto_renew=auto_renew,
            reference=reference,
        )


def activate_service_contract(
    conn: sqlite3.Connection, contract_id: int, *, actor: str, today: date
) -> Record:
    """Activate a draft whose window includes today, one live per site."""
    with transaction(conn):
        contract = load(conn, "service_contract", contract_id)
        require_status(contract, "service_contract", ("draft",), "activate")
        if not as_str(contract, "starts_on") <= today.isoformat() <= as_str(contract, "ends_on"):
            raise ConflictError(
                f"contract {contract_id} window {contract['starts_on']}"
                f"..{contract['ends_on']} does not include {today}",
                code="contract_not_current",
            )
        live = conn.execute(
            "SELECT id FROM service_contracts WHERE site_id = ? AND status = 'active' AND id != ?",
            (as_int(contract, "site_id"), contract_id),
        ).fetchone()
        if live is not None:
            raise ConflictError(
                f"site already covered by active contract {int(live['id'])}",
                code="contract_overlap",
            )
        return apply(conn, "service_contract", contract_id, actor, status="active")


def suspend_service_contract(conn: sqlite3.Connection, contract_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "service_contract",
        contract_id,
        actor=actor,
        allowed=("active",),
        target="suspended",
        verb="suspend",
    )


def resume_service_contract(conn: sqlite3.Connection, contract_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "service_contract",
        contract_id,
        actor=actor,
        allowed=("suspended",),
        target="active",
        verb="resume",
    )


def terminate_service_contract(conn: sqlite3.Connection, contract_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "service_contract",
        contract_id,
        actor=actor,
        allowed=("draft", "active", "suspended"),
        target="terminated",
        verb="terminate",
    )


def sweep_expired_contracts(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Expire live contracts past their end date unless auto-renewing.

    Auto-renew contracts roll their end date forward a year instead:
    the vendor obligation continues, and the sweep says how many of
    each it touched so the operator can chase the expired ones.
    """
    expired = renewed = 0
    with transaction(conn):
        rows = conn.execute(
            "SELECT id, ends_on, auto_renew FROM service_contracts"
            " WHERE status IN ('active', 'suspended') AND ends_on < ?"
            " ORDER BY id",
            (today.isoformat(),),
        ).fetchall()
        for row in rows:
            contract_id = int(row["id"])
            if int(row["auto_renew"]):
                rolled = date.fromisoformat(str(row["ends_on"])) + timedelta(days=365)
                apply(conn, "service_contract", contract_id, actor, ends_on=rolled.isoformat())
                renewed += 1
            else:
                apply(conn, "service_contract", contract_id, actor, status="expired")
                expired += 1
    return {
        "today": today.isoformat(),
        "expired": expired,
        "renewed": renewed,
        "examined": len(rows),
    }


INSPECTION_PASS_SCORE = 70


def schedule_inspection(
    conn: sqlite3.Connection,
    *,
    actor: str,
    charge_point_id: int,
    kind: str,
    scheduled_for: date,
    inspector: str | None = None,
) -> Record:
    """Book an inspection; one open inspection per kind per point."""
    with transaction(conn):
        inspected_point = load(conn, "charge_point", charge_point_id)
        require_status(
            inspected_point,
            "charge_point",
            ("online", "offline", "faulted", "maintenance"),
            "inspect",
        )
        pending = conn.execute(
            "SELECT id FROM inspections WHERE charge_point_id = ? AND kind = ?"
            " AND status IN ('scheduled', 'in_progress')",
            (charge_point_id, kind),
        ).fetchone()
        if pending is not None:
            raise ConflictError(
                f"{kind} inspection {int(pending['id'])} already open for"
                f" charge point {charge_point_id}",
                code="inspection_open",
            )
        return insert(
            conn,
            "inspection",
            actor,
            charge_point_id=charge_point_id,
            kind=kind,
            status="scheduled",
            scheduled_for=scheduled_for.isoformat(),
            inspector=inspector,
        )


def start_inspection(conn: sqlite3.Connection, inspection_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "inspection",
        inspection_id,
        actor=actor,
        allowed=("scheduled",),
        target="in_progress",
        verb="start inspection",
    )


def complete_inspection(
    conn: sqlite3.Connection,
    inspection_id: int,
    *,
    actor: str,
    score: int,
    completed_on: date,
    findings: str | None = None,
) -> Record:
    """Score an inspection; below the pass mark fails and faults the point.

    The score decides the status, never the caller: a caller cannot
    record a pass with a failing score or hide a failure behind a
    pass. A failed inspection takes an online point out of service;
    a later pass returns a faulted point only when no blocking fault
    is open, mirroring fault restoration.
    """
    if not 0 <= score <= 100:
        raise ValidationError(f"inspection score {score} outside 0..100", code="bad_score")
    outcome = "passed" if score >= INSPECTION_PASS_SCORE else "failed"
    with transaction(conn):
        inspection = load(conn, "inspection", inspection_id)
        require_status(
            inspection, "inspection", ("scheduled", "in_progress"), "complete inspection"
        )
        if completed_on.isoformat() < as_str(inspection, "scheduled_for"):
            raise ConflictError(
                f"inspection {inspection_id} completed {completed_on} before"
                f" its scheduled date {inspection['scheduled_for']}",
                code="inspection_early",
            )
        updated = apply(
            conn,
            "inspection",
            inspection_id,
            actor,
            status=outcome,
            score=score,
            completed_on=completed_on.isoformat(),
            findings=findings,
        )
        point_id = as_int(inspection, "charge_point_id")
        point = load(conn, "charge_point", point_id)
        if outcome == "failed" and point["status"] == "online":
            apply(conn, "charge_point", point_id, actor, status="faulted")
        if (
            outcome == "passed"
            and point["status"] == "faulted"
            and open_blocking_faults(conn, point_id) == 0
        ):
            apply(conn, "charge_point", point_id, actor, status="online")
        return updated


def waive_inspection(
    conn: sqlite3.Connection, inspection_id: int, *, actor: str, findings: str
) -> Record:
    """Waive a scheduled inspection, recording why on the record."""
    findings = require_text(
        findings, "waiving an inspection needs a reason", code="waive_reason_required"
    )
    return transition(
        conn,
        "inspection",
        inspection_id,
        actor=actor,
        allowed=("scheduled",),
        target="waived",
        verb="waive inspection",
        findings=findings,
    )


def overdue_inspections(conn: sqlite3.Connection, today: date, limit: int = 50) -> Record:
    """Open inspections scheduled before today, oldest first."""
    if not 1 <= limit <= 1000:
        raise ValidationError(f"limit must be between 1 and 1000, got {limit}", code="bad_limit")
    rows = conn.execute(
        "SELECT i.id AS inspection_id, i.charge_point_id, i.kind, i.status,"
        " i.scheduled_for, i.inspector, cp.serial AS charge_point_serial,"
        " CAST(julianday(?) - julianday(i.scheduled_for) AS INTEGER)"
        " AS days_overdue FROM inspections i"
        " JOIN charge_points cp ON cp.id = i.charge_point_id"
        " WHERE i.status IN ('scheduled', 'in_progress')"
        " AND i.scheduled_for < ? ORDER BY i.scheduled_for, i.id LIMIT ?",
        (today.isoformat(), today.isoformat(), limit),
    ).fetchall()
    overdue = [dict(row) for row in rows]
    return {
        "today": today.isoformat(),
        "overdue": overdue,
        "total": len(overdue),
        "worst_days_overdue": max((int(row["days_overdue"]) for row in overdue), default=0),
    }


def file_warranty_claim(
    conn: sqlite3.Connection,
    *,
    actor: str,
    charge_point_id: int,
    vendor: str,
    claimed_on: date,
    amount_cents: int,
    fault_id: int | None = None,
    reference: str | None = None,
) -> Record:
    """File a claim; a fault-linked claim must name that point's fault."""
    require_positive_cents(amount_cents, "claim amount")
    with transaction(conn):
        claimed_point = load(conn, "charge_point", charge_point_id)
        require_status(
            claimed_point,
            "charge_point",
            ("online", "offline", "faulted", "maintenance"),
            "claim warranty for",
        )
        if fault_id is not None:
            claimed_fault = load(conn, "fault", fault_id)
            if as_int(claimed_fault, "charge_point_id") != charge_point_id:
                raise ConflictError(
                    f"claim fault {fault_id} belongs to another charge point"
                    f" than {charge_point_id}",
                    code="claim_fault_mismatch",
                )
        return insert(
            conn,
            "warranty_claim",
            actor,
            charge_point_id=charge_point_id,
            fault_id=fault_id,
            vendor=vendor,
            claimed_on=claimed_on.isoformat(),
            amount_cents=amount_cents,
            status="filed",
            reference=reference,
        )


def review_warranty_claim(conn: sqlite3.Connection, claim_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "warranty_claim",
        claim_id,
        target="under_review",
        actor=actor,
        allowed=("filed",),
        verb="review claim",
    )


def approve_warranty_claim(conn: sqlite3.Connection, claim_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "warranty_claim",
        claim_id,
        target="approved",
        actor=actor,
        allowed=("filed", "under_review"),
        verb="approve claim",
    )


def reject_warranty_claim(conn: sqlite3.Connection, claim_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "warranty_claim",
        claim_id,
        target="rejected",
        actor=actor,
        allowed=("filed", "under_review"),
        verb="reject claim",
    )


def pay_warranty_claim(
    conn: sqlite3.Connection, claim_id: int, *, actor: str, paid_cents: int, settled_on: date
) -> Record:
    """Settle an approved claim; partial settlement is recorded as paid
    only when the vendor paid the full claimed amount, otherwise the
    shortfall refuses so it is chased, not silently written off."""
    with transaction(conn):
        claim = load(conn, "warranty_claim", claim_id)
        require_status(claim, "warranty_claim", ("approved",), "pay claim")
        claimed = as_int(claim, "amount_cents")
        if paid_cents != claimed:
            raise ConflictError(
                f"claim {claim_id} is for {claimed} cents, vendor paid"
                f" {paid_cents}; shortfall stays open",
                code="claim_shortfall",
            )
        if settled_on.isoformat() < as_str(claim, "claimed_on"):
            raise ConflictError(
                f"claim {claim_id} settled {settled_on} before it was"
                f" claimed {claim['claimed_on']}",
                code="claim_settled_early",
            )
        return apply(
            conn,
            "warranty_claim",
            claim_id,
            actor,
            status="paid",
            paid_cents=paid_cents,
            settled_on=settled_on.isoformat(),
        )


def warranty_claim_aging(conn: sqlite3.Connection, today: date) -> Record:
    """Open claims by age band, with the money still owed by vendors."""
    return band_report(
        conn,
        "SELECT CASE WHEN julianday(?) - julianday(wc.claimed_on) < 30"
        " THEN 'under_30d' WHEN julianday(?) - julianday(wc.claimed_on) < 90"
        " THEN '30_to_89d' WHEN julianday(?) - julianday(wc.claimed_on) < 180"
        " THEN '90_to_179d' ELSE '180_plus_d' END AS age_band,"
        " COUNT(*) AS claims,"
        " COALESCE(SUM(wc.status = 'filed'), 0) AS filed,"
        " COALESCE(SUM(wc.status = 'under_review'), 0) AS under_review,"
        " COALESCE(SUM(wc.status = 'approved'), 0) AS approved,"
        " COALESCE(SUM(wc.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT wc.vendor) AS vendors,"
        " COUNT(DISTINCT wc.charge_point_id) AS charge_points"
        " FROM warranty_claims wc"
        " WHERE wc.status IN ('filed', 'under_review', 'approved')"
        " GROUP BY age_band",
        (today.isoformat(), today.isoformat(), today.isoformat()),
        rows_key="bands",
        key="age_band",
        labels=("under_30d", "30_to_89d", "90_to_179d", "180_plus_d"),
        ints=(
            "claims",
            "filed",
            "under_review",
            "approved",
            "amount_cents",
            "vendors",
            "charge_points",
        ),
        derived=(
            ("amount_share_permille", "share", "amount_cents", "amount_cents"),
            ("average_claim_milli_cents", "avg_milli", "amount_cents", "claims"),
        ),
        totals=("claims", "amount_cents"),
        today=today,
    )
