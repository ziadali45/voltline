"""Legal specs: matters, deadlines and settlement agreements.

Disputes that leave operations become legal matters with counsel,
court deadlines that must never be missed, and settlements whose
instalments are tracked to completion.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status, text

MATTER_STATUSES = ("open", "negotiating", "litigation", "settled",
                   "closed")
MATTER_TYPES = ("contract", "employment", "property", "regulatory",
                "debt_recovery", "injury")
DEADLINE_STATUSES = ("pending", "met", "missed", "extended")
DEADLINE_KINDS = ("filing", "hearing", "disclosure", "payment",
                  "appeal")
SETTLEMENT_STATUSES = ("draft", "agreed", "performing", "completed",
                       "breached")

LEGAL_MATTER = entity(
    "legal_matter", "legal_matters",
    "A legal case or negotiation under management.",
    ref_to("customer", required=False), ref_to("site", required=False),
    status(MATTER_STATUSES, "open"),
    text("title", required=True, max_length=200),
    enum("matter_type", MATTER_TYPES, required=True, indexed=True),
    text("counsel", required=True, max_length=160),
    cents("exposure_cents", default=0, minimum=0),
    day("opened_on", required=True, indexed=True),
    day("closed_on", protected=True))

COURT_DEADLINE = entity(
    "court_deadline", "court_deadlines",
    "A dated obligation on a legal matter.",
    ref_to("legal_matter"), status(DEADLINE_STATUSES, "pending"),
    enum("kind", DEADLINE_KINDS, required=True, indexed=True),
    text("description", required=True, max_length=300),
    day("due_on", required=True, indexed=True),
    day("met_on", protected=True))

SETTLEMENT_AGREEMENT = entity(
    "settlement_agreement", "settlement_agreements",
    "Agreed terms closing a legal matter for a sum.",
    ref_to("legal_matter"), status(SETTLEMENT_STATUSES, "draft"),
    cents("amount_cents", required=True, minimum=1),
    cents("paid_cents", default=0, minimum=0, protected=True),
    day("agreed_on", required=True),
    day("due_on", required=True, indexed=True))

LEGAL_ENTITIES = (LEGAL_MATTER, COURT_DEADLINE, SETTLEMENT_AGREEMENT)
