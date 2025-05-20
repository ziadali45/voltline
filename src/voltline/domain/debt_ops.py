"""Debt operations: cases, repayment plans and contacts.

A plan splits the outstanding balance into monthly instalments
with the final one absorbing the rounding remainder, all created
in one transaction. Payments apply to the earliest unpaid
instalment first and update case recovery in the same write.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    insert,
    load,
    require_positive_cents,
    require_status,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

CONTACT_CHANNELS = ("email", "phone", "letter", "sms", "visit")
CONTACT_OUTCOMES = ("no_answer", "promised", "disputed", "paid",
                    "vulnerable", "wrong_party")


def open_case(conn: sqlite3.Connection, *, actor: str, customer_id: int,
              balance_cents: int, opened_on: date) -> Record:
    """Open a debt case; one live case per customer."""
    require_positive_cents(balance_cents, "debt balance")
    with transaction(conn):
        debtor = load(conn, "customer", customer_id)
        live = conn.execute(
            "SELECT id FROM debt_cases WHERE customer_id = ?"
            " AND status IN ('open', 'plan_agreed', 'legal')",
            (customer_id,)).fetchone()
        if live is not None:
            raise StateError(f"customer already has live case "
                             f"{live['id']}", code="case_already_open")
        return insert(conn, "debt_case", actor,
                      customer_id=as_int(debtor, "id"), status="open",
                      balance_cents=balance_cents,
                      opened_on=opened_on.isoformat())


def agree_plan(conn: sqlite3.Connection, case_id: int, *, actor: str,
               instalment_count: int, starts_on: date) -> Record:
    """Split the outstanding balance into monthly instalments."""
    if not 1 <= instalment_count <= 60:
        raise ValidationError("instalments sit outside 1..60",
                              code="bad_instalment_count")
    with transaction(conn):
        case = load(conn, "debt_case", case_id)
        require_status(case, "debt_case", ("open",), "agree a plan for")
        outstanding = (as_int(case, "balance_cents")
                       - as_int(case, "recovered_cents"))
        each = outstanding // instalment_count
        if each < 1:
            raise ValidationError("instalments would be under a cent",
                                  code="instalment_too_small")
        plan = insert(conn, "repayment_plan", actor,
                      debt_case_id=case_id, status="active",
                      instalment_count=instalment_count,
                      instalment_cents=each,
                      starts_on=starts_on.isoformat(),
                      ends_on=(starts_on + timedelta(
                          days=30 * (instalment_count - 1))).isoformat())
        for sequence in range(1, instalment_count + 1):
            amount = each if sequence < instalment_count else \
                outstanding - each * (instalment_count - 1)
            insert(conn, "plan_instalment", actor,
                   repayment_plan_id=as_int(plan, "id"), status="due",
                   sequence=sequence, amount_cents=amount,
                   due_on=(starts_on + timedelta(
                       days=30 * (sequence - 1))).isoformat())
        apply(conn, "debt_case", case_id, actor, status="plan_agreed")
        return plan



def record_payment(conn: sqlite3.Connection, case_id: int, *,
                   actor: str, amount_cents: int,
                   paid_on: date) -> Record:
    """Apply a payment to the earliest unpaid instalments."""
    require_positive_cents(amount_cents, "payment")
    with transaction(conn):
        case = load(conn, "debt_case", case_id)
        require_status(case, "debt_case", ("open", "plan_agreed"),
                       "pay")
        outstanding = (as_int(case, "balance_cents")
                       - as_int(case, "recovered_cents"))
        if amount_cents > outstanding:
            raise ValidationError("payment exceeds the outstanding "
                                  "balance", code="overpayment")
        remaining = amount_cents
        rows = conn.execute(
            "SELECT i.id, i.amount_cents, i.paid_cents"
            " FROM plan_instalments i"
            " JOIN repayment_plans p ON p.id = i.repayment_plan_id"
            " WHERE p.debt_case_id = ? AND i.status IN ('due', 'overdue')"
            " ORDER BY i.due_on, i.sequence", (case_id,)).fetchall()
        for row in rows:
            if remaining == 0:
                break
            owed = int(row["amount_cents"]) - int(row["paid_cents"])
            applied = min(owed, remaining)
            paid_total = int(row["paid_cents"]) + applied
            apply(conn, "plan_instalment", int(row["id"]), actor,
                  paid_cents=paid_total,
                  status="paid" if paid_total >= int(row["amount_cents"])
                  else "due",
                  paid_on=paid_on.isoformat()
                  if paid_total >= int(row["amount_cents"]) else None)
            remaining -= applied
        recovered = as_int(case, "recovered_cents") + amount_cents
        settled = recovered >= as_int(case, "balance_cents")
        return apply(conn, "debt_case", case_id, actor,
                     recovered_cents=recovered,
                     status="settled" if settled else case["status"],
                     closed_on=paid_on.isoformat() if settled else None)

