"""Mail room operations: inbound mail and franking."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_mailroom import MAIL_KINDS
from voltline.store import Record, transaction


def receive_mail(conn: sqlite3.Connection, *, actor: str,
                 recipient: str, kind: str,
                 received_on: date) -> Record:
    """Log an inbound mail item."""
    if kind not in MAIL_KINDS:
        raise ValidationError(f"unknown mail kind {kind!r}",
                              code="bad_mail_kind")
    with transaction(conn):
        return insert(conn, "inbound_mail", actor,
                      recipient=require_text(
                          recipient, "mail names its recipient",
                          code="blank_recipient"),
                      kind=kind, status="received",
                      received_on=received_on.isoformat())


def distribute_mail(conn: sqlite3.Connection, mail_id: int, *,
                    actor: str, distributed_on: date) -> Record:
    """Distribute a received mail item."""
    with transaction(conn):
        mail = load(conn, "inbound_mail", mail_id)
        require_status(mail, "inbound_mail",
                       ("received",), "distribute")
        return apply(conn, "inbound_mail", mail_id, actor,
                     status="distributed",
                     distributed_on=distributed_on.isoformat())


def frank_post(conn: sqlite3.Connection, *, actor: str,
               department: str, items: int, cost_cents: int,
               franked_on: date) -> Record:
    """Record outbound franked post."""
    if items < 1:
        raise ValidationError("franking needs items",
                              code="bad_franking_items")
    with transaction(conn):
        return insert(conn, "franking", actor,
                      department=require_text(
                          department, "franking names its department",
                          code="blank_department"),
                      items=items, cost_cents=cost_cents,
                      franked_on=franked_on.isoformat())


def mailroom_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Mail received, distribution and franking in a period."""
    mail_period = checked_period(start, end)
    mail = conn.execute(
        "SELECT kind, status, COUNT(*) AS n FROM inbound_mail"
        " WHERE received_on >= ? AND received_on <= ?"
        " GROUP BY kind, status",
        (mail_period[0], mail_period[1])).fetchall()
    franking = conn.execute(
        "SELECT COALESCE(SUM(items), 0) AS items,"
        " COALESCE(SUM(cost_cents), 0) AS cents FROM frankings"
        " WHERE franked_on >= ? AND franked_on <= ?",
        (mail_period[0], mail_period[1])).fetchone()
    total = sum(int(row["n"]) for row in mail)
    distributed = sum(int(row["n"]) for row in mail
                      if row["status"] in ("distributed",
                                           "collected"))
    return {"period": mail_period, "mail_count": total,
            "distributed_permille": permille_of(distributed, total),
            "franked_items": int(franking["items"]),
            "franking_cents": int(franking["cents"])}
