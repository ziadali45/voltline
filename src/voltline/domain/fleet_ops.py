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
