"""Support-ticket CLI verbs: cases, replies, SLA and reports."""

from __future__ import annotations

from voltline.cli_common import AT_ARG, Verb, arg, bool_arg, period_verb, ts_arg
from voltline.domain import support_ops
from voltline.specs_support import (
    MESSAGE_AUTHOR_KINDS,
    TICKET_CATEGORIES,
    TICKET_PRIORITIES,
)

SUPPORT_VERBS: tuple[Verb, ...] = (
    Verb(
        "support-ticket",
        "open",
        "open a driver support ticket",
        support_ops.open_ticket,
        args=(
            arg("--category", required=True, choices=TICKET_CATEGORIES),
            arg("--subject", required=True),
            arg("--opened-at", ts_arg, required=True),
            arg("--priority", choices=TICKET_PRIORITIES, default="normal"),
            arg("--customer-id", int),
            arg("--site-id", int),
            arg("--charge-point-id", int),
            arg("--description"),
        ),
    ),
    Verb(
        "support-ticket",
        "message",
        "append a message to a ticket thread",
        support_ops.add_message,
        with_id=True,
        args=(
            arg("--author-kind", required=True, choices=MESSAGE_AUTHOR_KINDS),
            arg("--body", required=True),
            arg("--sent-at", ts_arg),
            arg("--internal", bool_arg, default=False),
        ),
    ),
    Verb(
        "support-ticket",
        "assign",
        "assign a ticket to a responder",
        support_ops.assign_ticket,
        with_id=True,
        args=(arg("--assignee", required=True),),
    ),
    Verb(
        "support-ticket",
        "transition",
        "move a ticket through triage, work and waiting states",
        support_ops.transition_ticket,
        with_id=True,
        args=(
            arg("--target", required=True, choices=("triaged", "in_progress", "waiting_customer")),
        ),
    ),
    Verb(
        "support-ticket",
        "resolve",
        "resolve a ticket with its resolution",
        support_ops.resolve_ticket,
        with_id=True,
        args=(arg("--resolution", required=True), AT_ARG),
    ),
    Verb(
        "support-ticket", "close", "close a resolved ticket", support_ops.close_ticket, with_id=True
    ),
    Verb(
        "support-ticket",
        "reopen",
        "reopen a ticket resolved within seven days",
        support_ops.reopen_ticket,
        with_id=True,
        args=(AT_ARG,),
    ),
    Verb(
        "support-ticket",
        "sla-report",
        "open tickets breaching or nearing their SLA deadline",
        support_ops.sla_report,
        actor=False,
        args=(AT_ARG, arg("--due-within-hours", int, default=4)),
    ),
    period_verb(
        "support-ticket",
        "report",
        "ticket volume and responsiveness in a period",
        support_ops.ticket_report,
    ),
    Verb(
        "customer",
        "ticket-history",
        "one customer's support tickets",
        support_ops.customer_ticket_history,
        actor=False,
        with_id=True,
    ),
)
