"""Mail room operations: inbound mail and franking."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    insert,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import move_record, refuse_when
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.specs_mailroom import MAIL_KINDS
from voltline.store import Record


def receive_mail(conn: sqlite3.Connection, *, actor: str, recipient: str, kind: str,
                 received_on: date) -> Record:
    """Log an inbound mail item."""
    require_choice(kind, MAIL_KINDS, "mail kind", code="bad_mail_kind")
    return insert(conn, "inbound_mail", actor,
                  recipient=require_text(recipient, "mail names its recipient",
                                         code="blank_recipient"),
                  kind=kind, status="received", received_on=received_on.isoformat())


def distribute_mail(conn: sqlite3.Connection, mail_id: int, *, actor: str,
                    distributed_on: date) -> Record:
    """Distribute a received mail item."""
    return move_record(conn, "inbound_mail", mail_id, actor, ("received",), "distributed",
                       f"cannot distribute inbound_mail {mail_id} while it is"
                       " {status} (allowed: received)", code="invalid_state",
                       distributed_on=distributed_on.isoformat())


def frank_post(conn: sqlite3.Connection, *, actor: str, department: str, items: int,
               cost_cents: int, franked_on: date) -> Record:
    """Record outbound franked post."""
    refuse_when(items < 1, "franking needs items", code="bad_franking_items",
                error=ValidationError)
    return insert(conn, "franking", actor,
                  department=require_text(department, "franking names its department",
                                          code="blank_department"),
                  items=items, cost_cents=cost_cents, franked_on=franked_on.isoformat())


def mailroom_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Mail received, distribution and franking in a period."""
    mail_period = checked_period(start, end)
    mail = grouped_rows(conn, "inbound_mail", "status", date_field="received_on",
                        period=mail_period)
    franking = grouped_rows(conn, "franking", "department", date_field="franked_on",
                            period=mail_period, sums=("items", "cost_cents"))
    total = rows_total(mail)
    distributed = (rows_share(mail, "status", "distributed")
                   + rows_share(mail, "status", "collected"))
    return {"period": mail_period, "mail_count": total,
            "distributed_permille": permille_of(distributed, total),
            "franked_items": rows_sum(franking, "items"),
            "franking_cents": rows_sum(franking, "cost_cents")}
