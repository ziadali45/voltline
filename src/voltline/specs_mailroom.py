"""Mail room specs: inbound mail and franking.

Inbound mail is logged and distributed; outbound post is
franked against department budgets.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, status, text

MAIL_KINDS = ("letter", "parcel", "recorded", "legal")
MAIL_STATUSES = ("received", "distributed", "collected")

INBOUND_MAIL = entity(
    "inbound_mail",
    "inbound_mail",
    "An inbound mail item.",
    text("recipient", required=True, max_length=200, indexed=True),
    enum("kind", MAIL_KINDS, required=True, indexed=True),
    status(MAIL_STATUSES, "received"),
    day("received_on", required=True, indexed=True),
    day("distributed_on", protected=True),
)

FRANKING = entity(
    "franking",
    "frankings",
    "Outbound franked post.",
    text("department", required=True, max_length=100, indexed=True),
    integer("items", required=True, minimum=1),
    cents("cost_cents", required=True, minimum=0),
    day("franked_on", required=True, indexed=True),
)

MAILROOM_ENTITIES = (INBOUND_MAIL, FRANKING)
