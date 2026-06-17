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
    checked_period,
    count_by,
    grouped_counts,
    insert,
    load,
    permille_of,
    require_choice,
    require_positive_cents,
    require_text,
    rows_total,
    sweep_due,
)
from voltline.domain.family import load_in_status, move_record, refuse_when
from voltline.errors import StateError, ValidationError
from voltline.specs_debt import CONTACT_CHANNELS, CONTACT_OUTCOMES
from voltline.store import Record, transaction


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
    refuse_when(not (1 <= instalment_count <= 60), "instalments sit outside 1..60",
                code="bad_instalment_count", error=ValidationError)
    with transaction(conn):
        case = load_in_status(conn, "debt_case", case_id, ("open",),
                              f"cannot agree a plan for debt_case {case_id} while it"
                              " is" " {status} (allowed: open)", code="invalid_state")
        outstanding = (as_int(case, "balance_cents") - as_int(case, "recovered_cents"))
        each = outstanding // instalment_count
        refuse_when(each < 1, "instalments would be under a cent", code="instalment_too_small",
                    error=ValidationError)
        plan = insert(conn, "repayment_plan", actor,
                      debt_case_id=case_id, status="active",
                      instalment_count=instalment_count,
                      instalment_cents=each,
                      starts_on=starts_on.isoformat(), ends_on=(starts_on + timedelta(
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
        case = load_in_status(conn, "debt_case", case_id, ("open", "plan_agreed"),
                              f"cannot pay debt_case {case_id} while it is" " {status} (allowed:"
                              " open, plan_agreed)", code="invalid_state")
        outstanding = (as_int(case, "balance_cents") - as_int(case, "recovered_cents"))
        refuse_when(amount_cents > outstanding, "payment exceeds the outstanding balance",
                    code="overpayment", error=ValidationError)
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
                  paid_cents=paid_total, status="paid" if paid_total >= int(row["amount_cents"])
                  else "due",
                  paid_on=paid_on.isoformat()
                  if paid_total >= int(row["amount_cents"]) else None)
            remaining -= applied
        recovered = as_int(case, "recovered_cents") + amount_cents
        settled = recovered >= as_int(case, "balance_cents")
        return apply(conn, "debt_case", case_id, actor, recovered_cents=recovered,
                     status="settled" if settled else case["status"],
                     closed_on=paid_on.isoformat() if settled else None)



def log_contact(conn: sqlite3.Connection, case_id: int, *, actor: str,
                channel: str, outcome: str, contacted_on: date,
                note: str | None = None) -> Record:
    """Log one collection contact against a live case."""
    require_choice(channel, CONTACT_CHANNELS, "contact channel", code="bad_contact_channel")
    require_choice(outcome, CONTACT_OUTCOMES, "contact outcome", code="bad_contact_outcome")
    with transaction(conn):
        load_in_status(conn, "debt_case", case_id, ("open", "plan_agreed", "legal"),
                       f"cannot contact debt_case {case_id} while it is" " {status} (allowed:"
                       " open, plan_agreed, legal)", code="invalid_state")
        return insert(conn, "collection_contact", actor,
                      debt_case_id=case_id, status="logged",
                      channel=channel, outcome=outcome,
                      contacted_on=contacted_on.isoformat(), note=note)


def sweep_instalments(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Mark due instalments past their day overdue; default plans."""
    with transaction(conn):
        ids = sweep_due(conn, "plan_instalment", actor=actor,
                        date_field="due_on", before=today, from_statuses=("due",), target="overdue")
        return {"today": today.isoformat(), "marked_overdue": len(ids)}


def write_off(conn: sqlite3.Connection, case_id: int, *, actor: str,
              reason: str, closed_on: date) -> Record:
    """Write off a case with the reason kept on record."""
    stated = require_text(reason, "a write-off states its reason",
                          code="blank_write_off_reason")
    with transaction(conn):
        load_in_status(conn, "debt_case", case_id, ("open", "plan_agreed", "legal"),
                       f"cannot write off debt_case {case_id} while it is" " {status} (allowed:"
                       " open, plan_agreed, legal)", code="invalid_state")
        return apply(conn, "debt_case", case_id, actor,
                     status="written_off", closed_on=closed_on.isoformat(),
                     write_off_reason=stated)


def escalate_legal(conn: sqlite3.Connection, case_id: int, *, actor: str) -> Record:
    """Escalate an open case to legal recovery."""
    return move_record(conn, "debt_case", case_id, actor, ("open", "plan_agreed"), "legal",
                       f"cannot escalate debt_case {case_id} while it is" " {status} (allowed:"
                       " open, plan_agreed)", code="invalid_state")


def case_summary(conn: sqlite3.Connection, case_id: int) -> Record:
    """Balance, recovery share and contact history of one case."""
    case = load(conn, "debt_case", case_id)
    contacts = conn.execute(
        "SELECT outcome FROM collection_contacts WHERE debt_case_id = ?",
        (case_id,)).fetchall()
    balance = as_int(case, "balance_cents")
    recovered = as_int(case, "recovered_cents")
    return {"case_id": case_id, "status": case["status"],
            "balance_cents": balance, "recovered_cents": recovered,
            "outstanding_cents": balance - recovered,
            "recovered_permille": permille_of(recovered, balance),
            "contact_count": len(contacts),
            "contacts_by_outcome": count_by(
                row["outcome"] for row in contacts)}


def debt_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cases opened, recovery and write-offs in a period."""
    debt_period = checked_period(start, end)
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(balance_cents) AS balance,"
        " SUM(recovered_cents) AS recovered FROM debt_cases"
        " WHERE opened_on >= ? AND opened_on <= ? GROUP BY status",
        (debt_period[0], debt_period[1])).fetchall()
    balance = sum(int(row["balance"]) for row in rows)
    recovered = sum(int(row["recovered"]) for row in rows)
    return {"period": debt_period,
            "case_count": rows_total(rows),
            "cases_by_status": grouped_counts(rows),
            "balance_cents": balance, "recovered_cents": recovered,
            "recovered_permille": permille_of(recovered, balance)}
