"""Fleet operations: accounts, driver caps and vehicle custody.

An account bills monthly, prepaid or on credit; a driver charges
under a monthly cap; a vehicle has one custodian at a time. Moves
that would strand a driver or double-book a vehicle refuse loudly
instead of rewriting custody history.
"""

from __future__ import annotations

import sqlite3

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


def _open_assignments(conn: sqlite3.Connection, account_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM fleet_assignments fa"
        " JOIN fleet_drivers fd ON fd.id = fa.fleet_driver_id"
        " WHERE fd.fleet_account_id = ? AND fa.status = 'assigned'",
        (account_id,)).fetchone()
    return int(row["n"])


def open_fleet_account(
    conn: sqlite3.Connection, *, actor: str, customer_id: int, code: str,
    name: str, billing_mode: str, credit_limit_cents: int,
    cost_centre: str | None = None,
) -> Record:
    """Open a fleet account; billing mode and credit limit must agree."""
    if credit_limit_cents < 0:
        raise ValidationError("credit limit must not be negative",
                              code="negative_credit_limit")
    if billing_mode == "prepaid" and credit_limit_cents:
        raise ValidationError("prepaid fleet accounts carry no credit limit",
                              code="prepaid_credit_limit")
    if billing_mode == "credit" and not credit_limit_cents:
        raise ValidationError("credit fleet accounts need a positive limit",
                              code="credit_limit_required")
    with transaction(conn):
        owner = load(conn, "customer", customer_id)
        require_status(owner, "customer", ("active",), "open a fleet account for")
        return insert(conn, "fleet_account", actor, customer_id=customer_id,
            code=code, name=name, billing_mode=billing_mode, status="active",
            credit_limit_cents=credit_limit_cents, cost_centre=cost_centre)


def suspend_fleet_account(conn: sqlite3.Connection, account_id: int,
                          *, actor: str) -> Record:
    """Suspend an account with no vehicle currently assigned out."""
    with transaction(conn):
        account = load(conn, "fleet_account", account_id)
        require_status(account, "fleet_account", ("active",), "suspend")
        if _open_assignments(conn, account_id):
            raise ConflictError(
                f"fleet account {account_id} has vehicles assigned out",
                code="fleet_account_busy")
        return apply(conn, "fleet_account", account_id, actor,
                     status="suspended")


def reactivate_fleet_account(conn: sqlite3.Connection, account_id: int,
                             *, actor: str) -> Record:
    return transition(conn, "fleet_account", account_id, actor=actor,
                      allowed=("suspended",), target="active",
                      verb="reactivate")


def close_fleet_account(conn: sqlite3.Connection, account_id: int,
                        *, actor: str) -> Record:
    """Close an account once no driver is active and no vehicle is out."""
    with transaction(conn):
        account = load(conn, "fleet_account", account_id)
        require_status(account, "fleet_account", ("active", "suspended"),
                       "close")
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM fleet_drivers"
            " WHERE fleet_account_id = ? AND status = 'active'",
            (account_id,)).fetchone()
        if int(row["n"]) or _open_assignments(conn, account_id):
            raise ConflictError(
                f"fleet account {account_id} still has active drivers"
                " or assigned vehicles", code="fleet_account_busy")
        return apply(conn, "fleet_account", account_id, actor, status="closed")


def enrol_fleet_driver(
    conn: sqlite3.Connection, *, actor: str, fleet_account_id: int,
    driver_code: str, name: str, licence_class: str,
    monthly_cap_cents: int, phone: str | None = None,
) -> Record:
    """Enrol a driver under an active account with a positive cap."""
    if monthly_cap_cents <= 0:
        raise ValidationError("monthly cap must be positive",
                              code="cap_not_positive")
    with transaction(conn):
        account = load(conn, "fleet_account", fleet_account_id)
        require_status(account, "fleet_account", ("active",), "enrol a driver in")
        return insert(conn, "fleet_driver", actor,
            fleet_account_id=fleet_account_id, driver_code=driver_code,
            name=name, licence_class=licence_class, status="active",
            monthly_cap_cents=monthly_cap_cents, phone=phone)


def _driver_open_assignment(conn: sqlite3.Connection, driver_id: int) -> bool:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM fleet_assignments"
        " WHERE fleet_driver_id = ? AND status = 'assigned'",
        (driver_id,)).fetchone()
    return bool(int(row["n"]))


def suspend_fleet_driver(conn: sqlite3.Connection, driver_id: int,
                         *, actor: str) -> Record:
    """Suspend a driver who is not currently custodian of a vehicle."""
    with transaction(conn):
        driver = load(conn, "fleet_driver", driver_id)
        require_status(driver, "fleet_driver", ("active",), "suspend")
        if _driver_open_assignment(conn, driver_id):
            raise ConflictError(
                f"fleet driver {driver_id} still has a vehicle assigned",
                code="driver_assigned")
        return apply(conn, "fleet_driver", driver_id, actor, status="suspended")


def reinstate_fleet_driver(conn: sqlite3.Connection, driver_id: int,
                           *, actor: str) -> Record:
    return transition(conn, "fleet_driver", driver_id, actor=actor,
                      allowed=("suspended",), target="active", verb="reinstate")


def mark_fleet_driver_left(conn: sqlite3.Connection, driver_id: int,
                           *, actor: str) -> Record:
    """Record a driver leaving; custody must be handed back first."""
    with transaction(conn):
        driver = load(conn, "fleet_driver", driver_id)
        require_status(driver, "fleet_driver", ("active", "suspended"),
                       "mark left")
        if _driver_open_assignment(conn, driver_id):
            raise ConflictError(
                f"fleet driver {driver_id} still has a vehicle assigned",
                code="driver_assigned")
        return apply(conn, "fleet_driver", driver_id, actor, status="left")


def driver_spend_check(conn: sqlite3.Connection, driver_id: int, *,
                       amount_cents: int, spent_cents: int) -> Record:
    """Whether a charge fits the driver's remaining monthly cap.

    The check is read-only and exact: remaining cap is cap minus
    month-to-date spend, and a shortfall is reported in cents rather
    than clamped to the cap.
    """
    if amount_cents <= 0:
        raise ValidationError("amount must be positive", code="bad_amount")
    if spent_cents < 0:
        raise ValidationError("spent amount must not be negative",
                              code="negative_spent")
    driver = load(conn, "fleet_driver", driver_id)
    require_status(driver, "fleet_driver", ("active",), "charge as")
    account = load(conn, "fleet_account", as_int(driver, "fleet_account_id"))
    require_status(account, "fleet_account", ("active",), "charge under")
    cap = as_int(driver, "monthly_cap_cents")
    remaining = cap - spent_cents
    return {
        "fleet_driver_id": driver_id,
        "driver_code": as_str(driver, "driver_code"),
        "monthly_cap_cents": cap,
        "spent_cents": spent_cents,
        "remaining_cents": remaining,
        "amount_cents": amount_cents,
        "approved": 1 if amount_cents <= remaining else 0,
        "shortfall_cents": max(amount_cents - remaining, 0),
    }
