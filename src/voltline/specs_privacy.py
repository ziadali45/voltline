"""Privacy specs: consent records and data-subject requests.

Consent is per purpose and dated, because "the customer agreed
to something once" is not an answer to a regulator: each grant
carries its source and expiry, withdrawal is its own state, and
a fresh grant supersedes the old one instead of stacking two
live answers to the same question. A privacy request carries
its statutory clock — received, due, identity verified,
completed — so overdue handling is a query, not a memory.
"""

from __future__ import annotations

from voltline.spec import (
    boolean,
    day,
    entity,
    enum,
    ref_to,
    stamp,
    status,
    text,
)

CONSENT_PURPOSES = (
    "marketing", "analytics", "roaming_share", "location_history",
    "partner_offers")
CONSENT_STATUSES = ("granted", "withdrawn", "superseded", "expired")
CONSENT_SOURCES = ("app", "web", "point_of_sale", "import", "phone")
REQUEST_KINDS = (
    "access", "erasure", "portability", "rectification", "restriction")
REQUEST_STATUSES = (
    "received", "identity_pending", "in_progress", "completed", "rejected")
IDENTITY_METHODS = ("account_login", "document", "signed_form", "in_person")

CONSENT_RECORD = entity(
    "consent_record", "consent_records",
    "One customer's consent answer for one purpose, with its source.",
    ref_to("customer"),
    enum("purpose", CONSENT_PURPOSES, required=True, indexed=True),
    status(CONSENT_STATUSES, "granted"),
    enum("source", CONSENT_SOURCES, required=True),
    stamp("granted_at", required=True, indexed=True),
    stamp("expires_at", indexed=True),
    stamp("withdrawn_at", protected=True),
    text("evidence", max_length=500),
    domain_writes_only=True)

PRIVACY_REQUEST = entity(
    "privacy_request", "privacy_requests",
    "A data-subject request with its response deadline.",
    ref_to("customer"),
    enum("kind", REQUEST_KINDS, required=True, indexed=True),
    status(REQUEST_STATUSES, "received"),
    stamp("received_at", required=True, indexed=True),
    day("due_on", required=True, indexed=True, protected=True),
    enum("identity_method", IDENTITY_METHODS, protected=True),
    stamp("identity_verified_at", protected=True),
    boolean("deadline_extended", default=False, protected=True),
    text("extension_reason", max_length=500, protected=True),
    stamp("completed_at", protected=True),
    text("outcome_summary", max_length=1000, protected=True),
    text("rejection_reason", max_length=1000, protected=True),
    text("export_reference", max_length=200, protected=True),
    domain_writes_only=True)

PRIVACY_ENTITIES = (CONSENT_RECORD, PRIVACY_REQUEST)
