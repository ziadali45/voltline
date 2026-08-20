"""IT operations specs: helpdesk tickets, device loans, licences.

Staff raise tickets, borrow devices and consume software
licences; seat counts and loan returns are tracked.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, status, text

TICKET_STATUSES = ("open", "in_progress", "resolved", "closed")
TICKET_PRIORITIES = ("low", "normal", "high", "urgent")
LOAN_STATUSES = ("on_loan", "returned", "overdue", "lost")
LICENCE_STATUSES = ("active", "expiring", "expired", "cancelled")

HELPDESK_TICKET = entity(
    "helpdesk_ticket",
    "helpdesk_tickets",
    "A staff IT helpdesk ticket.",
    text("requester", required=True, max_length=200),
    text("subject", required=True, max_length=300),
    status(TICKET_STATUSES, "open"),
    enum("priority", TICKET_PRIORITIES, required=True, indexed=True),
    day("opened_on", required=True, indexed=True),
    day("resolved_on", protected=True),
    integer("satisfaction", protected=True),
)

DEVICE_LOAN = entity(
    "device_loan",
    "device_loans",
    "A staff device loan.",
    text("asset_tag", required=True, max_length=100, indexed=True),
    text("borrower", required=True, max_length=200),
    status(LOAN_STATUSES, "on_loan"),
    day("loaned_on", required=True, indexed=True),
    day("due_on", required=True),
    day("returned_on", protected=True),
)

SOFTWARE_LICENCE = entity(
    "software_licence",
    "software_licences",
    "A software licence with seat allocation.",
    text("product", required=True, max_length=200, indexed=True),
    status(LICENCE_STATUSES, "active"),
    integer("seats_total", required=True, minimum=1),
    integer("seats_used", default=0, minimum=0, protected=True),
    cents("annual_cost_cents", default=0, minimum=0),
    day("renews_on", required=True, indexed=True),
)

ITOPS_ENTITIES = (HELPDESK_TICKET, DEVICE_LOAN, SOFTWARE_LICENCE)
