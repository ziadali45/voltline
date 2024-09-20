"""Support specs: driver tickets and their message thread.

A driver who cannot charge needs a case, not a phone note: the
ticket carries category, priority and the site or charge point
involved, and every reply is a message row so first-response
and resolution times are measured from data. Internal notes
share the thread but are flagged, so they never count as a
customer response.
"""

from __future__ import annotations

from voltline.spec import boolean, entity, enum, ref_to, stamp, status, text

TICKET_CATEGORIES = (
    "cannot_charge", "payment", "connector_fault", "account",
    "roaming", "site_access", "other")
TICKET_PRIORITIES = ("critical", "high", "normal", "low")
TICKET_STATUSES = (
    "open", "triaged", "in_progress", "waiting_customer",
    "resolved", "closed")
MESSAGE_AUTHOR_KINDS = ("customer", "agent", "system")

SUPPORT_TICKET = entity("support_ticket", "support_tickets",
    "One driver support case with an SLA deadline.",
    ref_to("customer", required=False),
    ref_to("site", required=False),
    ref_to("charge_point", required=False),
    enum("category", TICKET_CATEGORIES, required=True, indexed=True),
    enum("priority", TICKET_PRIORITIES, default="normal", indexed=True),
    status(TICKET_STATUSES, "open"),
    text("subject", required=True, max_length=200),
    text("description", max_length=2000),
    text("assignee", max_length=120),
    stamp("opened_at", required=True, indexed=True),
    stamp("sla_due_at", required=True, indexed=True, protected=True),
    stamp("first_response_at", protected=True),
    stamp("resolved_at", protected=True),
    text("resolution", max_length=1000, protected=True),
    domain_writes_only=True)

TICKET_MESSAGE = entity("ticket_message", "ticket_messages",
    "One message on a support ticket thread.",
    ref_to("support_ticket"),
    enum("author_kind", MESSAGE_AUTHOR_KINDS, required=True, indexed=True),
    text("body", required=True, max_length=4000),
    boolean("internal", default=False),
    stamp("sent_at", required=True, indexed=True),
    domain_writes_only=True)

SUPPORT_ENTITIES = (SUPPORT_TICKET, TICKET_MESSAGE)
