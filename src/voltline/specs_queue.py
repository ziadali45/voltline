"""Queue specs: site waiting lists and connector offers.

When every connector at a site is busy, drivers join a queue
instead of circling the car park. An entry records who is
waiting, for which plug standard and minimum power; an offer
records each connector held for an entry and how it ended, so
fairness and no-shows are answerable from data, not memory. A
per-site policy bounds the queue: offer lifetime, maximum
waiting entries and how many unanswered offers close an entry.
"""

from __future__ import annotations

from voltline.spec import (
    boolean,
    entity,
    enum,
    integer,
    kw,
    ref,
    ref_to,
    stamp,
    status,
    text,
)
from voltline.specs_network import CONNECTOR_STANDARDS

QUEUE_PRIORITIES = ("accessibility", "fleet", "standard")
QUEUE_ENTRY_STATUSES = (
    "waiting", "offered", "accepted", "fulfilled", "expired", "cancelled")
QUEUE_OFFER_STATUSES = ("pending", "accepted", "declined", "expired")
QUEUE_POLICY_STATUSES = ("active", "paused")

QUEUE_POLICY = entity("queue_policy", "queue_policies",
    "Waiting-list bounds for one site.",
    ref("site_id", "site", required=True, unique=True),
    status(QUEUE_POLICY_STATUSES, "active"),
    integer("offer_ttl_minutes", default=10, minimum=1, maximum=120),
    integer("max_waiting", default=50, minimum=1, maximum=1000),
    integer("max_offers_per_entry", default=3, minimum=1, maximum=20),
    boolean("priority_enabled", default=True),
    domain_writes_only=True)

QUEUE_ENTRY = entity("queue_entry", "queue_entries",
    "One driver waiting for a connector at one site.",
    ref_to("customer"),
    ref_to("vehicle", required=False),
    ref_to("site"),
    enum("connector_standard", CONNECTOR_STANDARDS, required=True, indexed=True),
    kw("min_power_kw", default=0, minimum=0, maximum=1000),
    enum("priority", QUEUE_PRIORITIES, default="standard", indexed=True),
    status(QUEUE_ENTRY_STATUSES, "waiting"),
    stamp("joined_at", required=True, indexed=True),
    integer("offered_count", default=0, minimum=0, protected=True),
    stamp("last_offered_at", protected=True),
    stamp("closed_at", protected=True),
    text("close_reason", max_length=300),
    domain_writes_only=True)

QUEUE_OFFER = entity("queue_offer", "queue_offers",
    "One connector held for one queue entry until it is answered.",
    ref_to("queue_entry"),
    ref_to("connector"),
    status(QUEUE_OFFER_STATUSES, "pending"),
    stamp("offered_at", required=True, indexed=True),
    stamp("expires_at", required=True, indexed=True),
    stamp("responded_at", protected=True),
    domain_writes_only=True)

QUEUE_ENTITIES = (QUEUE_POLICY, QUEUE_ENTRY, QUEUE_OFFER)
