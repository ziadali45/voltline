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
    insert,
    load,
    require_status,
    transition,
)
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction


def open_service_contract(
    conn: sqlite3.Connection, *, actor: str, site_id: int, vendor: str,
    tier: str, monthly_fee_cents: int, response_hours: int,
    starts_on: date, ends_on: date, auto_renew: bool = False,
    reference: str | None = None,
) -> Record:
    """Draft a contract; activation is a separate, checked move."""
    if ends_on <= starts_on:
        raise ValidationError(
            f"contract ends {ends_on} before it starts {starts_on}",
            code="contract_window")
    if monthly_fee_cents < 0:
        raise ValidationError("monthly fee must not be negative",
                              code="negative_fee")
    with transaction(conn):
        covered_site = load(conn, "site", site_id)
        require_status(covered_site, "site",
                       ("planned", "active", "maintenance"),
                       "contract service for")
        clash = conn.execute(
            "SELECT id FROM service_contracts WHERE site_id = ? AND vendor = ?"
            " AND status IN ('draft', 'active', 'suspended')",
            (site_id, vendor)).fetchone()
        if clash is not None:
            raise ConflictError(
                f"site {site_id} already has a live {vendor} contract"
                f" {int(clash['id'])}", code="contract_exists")
        return insert(conn, "service_contract", actor, site_id=site_id,
            vendor=vendor, tier=tier, status="draft",
            monthly_fee_cents=monthly_fee_cents,
            response_hours=response_hours, starts_on=starts_on.isoformat(),
            ends_on=ends_on.isoformat(), auto_renew=auto_renew,
            reference=reference)


def activate_service_contract(conn: sqlite3.Connection, contract_id: int,
                              *, actor: str, today: date) -> Record:
    """Activate a draft whose window includes today, one live per site."""
    with transaction(conn):
        contract = load(conn, "service_contract", contract_id)
        require_status(contract, "service_contract", ("draft",), "activate")
        if not as_str(contract, "starts_on") <= today.isoformat() \
                <= as_str(contract, "ends_on"):
            raise ConflictError(
                f"contract {contract_id} window {contract['starts_on']}"
                f"..{contract['ends_on']} does not include {today}",
                code="contract_not_current")
        live = conn.execute(
            "SELECT id FROM service_contracts WHERE site_id = ?"
            " AND status = 'active' AND id != ?",
            (as_int(contract, "site_id"), contract_id)).fetchone()
        if live is not None:
            raise ConflictError(
                f"site already covered by active contract {int(live['id'])}",
                code="contract_overlap")
        return apply(conn, "service_contract", contract_id, actor,
                     status="active")


def suspend_service_contract(conn: sqlite3.Connection, contract_id: int,
                             *, actor: str) -> Record:
    return transition(conn, "service_contract", contract_id, actor=actor,
                      allowed=("active",), target="suspended",
                      verb="suspend")


def resume_service_contract(conn: sqlite3.Connection, contract_id: int,
                            *, actor: str) -> Record:
    return transition(conn, "service_contract", contract_id, actor=actor,
                      allowed=("suspended",), target="active", verb="resume")


def terminate_service_contract(conn: sqlite3.Connection, contract_id: int,
                               *, actor: str) -> Record:
    return transition(conn, "service_contract", contract_id, actor=actor,
                      allowed=("draft", "active", "suspended"),
                      target="terminated", verb="terminate")


def sweep_expired_contracts(conn: sqlite3.Connection, *, actor: str,
                            today: date) -> Record:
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
            " ORDER BY id", (today.isoformat(),)).fetchall()
        for row in rows:
            contract_id = int(row["id"])
            if int(row["auto_renew"]):
                rolled = date.fromisoformat(str(row["ends_on"])) \
                    + timedelta(days=365)
                apply(conn, "service_contract", contract_id, actor,
                      ends_on=rolled.isoformat())
                renewed += 1
            else:
                apply(conn, "service_contract", contract_id, actor,
                      status="expired")
                expired += 1
    return {"today": today.isoformat(), "expired": expired,
            "renewed": renewed, "examined": len(rows)}
