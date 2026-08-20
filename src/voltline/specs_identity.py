"""Identity verification specs: checks, documents, reviews.

A customer proves identity with a document; each check is
reviewed once, approval sets an expiry, and an expired or
rejected check leaves the customer unverified until a fresh
document passes.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, status, text

CHECK_STATUSES = ("pending", "approved", "rejected", "expired")
DOCUMENT_STATUSES = ("submitted", "accepted", "rejected")
REVIEW_OUTCOMES = ("approved", "rejected")
DOCUMENT_KINDS = ("passport", "driving_licence", "national_id")

IDENTITY_CHECK = entity(
    "identity_check",
    "identity_checks",
    "One identity verification attempt by a customer.",
    ref_to("customer"),
    status(CHECK_STATUSES, "pending"),
    enum("document_kind", DOCUMENT_KINDS, required=True, indexed=True),
    text("document_ref", required=True, max_length=80),
    day("submitted_on", required=True, indexed=True),
    day("expires_on", indexed=True, protected=True),
    text("rejection_reason", max_length=500, protected=True),
)

IDENTITY_DOCUMENT = entity(
    "identity_document",
    "identity_documents",
    "A document image reference attached to an identity check.",
    ref_to("identity_check"),
    status(DOCUMENT_STATUSES, "submitted"),
    text("storage_ref", required=True, max_length=200),
    text("checksum", required=True, max_length=80),
    day("uploaded_on", required=True),
)

VERIFICATION_REVIEW = entity(
    "verification_review",
    "verification_reviews",
    "The single review decision on an identity check.",
    ref_to(
        "identity_check",
    ),
    status(REVIEW_OUTCOMES, "approved"),
    text("reviewer", required=True, max_length=120),
    day("reviewed_on", required=True, indexed=True),
    text("notes", max_length=1000),
    unique_together=(("identity_check_id",),),
)

IDENTITY_ENTITIES = (IDENTITY_CHECK, IDENTITY_DOCUMENT, VERIFICATION_REVIEW)
