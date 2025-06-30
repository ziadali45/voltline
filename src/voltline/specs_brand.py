"""Brand specs: trademarks, domains and licence agreements.

The brand is protected by registered marks and domains with
renewal dates, and licensed to partners under agreements with
royalty terms.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

MARK_STATUSES = ("pending", "registered", "opposed", "expired",
                 "abandoned")
DOMAIN_STATUSES = ("active", "expiring", "expired", "transferred")
LICENCE_STATUSES = ("draft", "active", "expired", "terminated")

TRADEMARK = entity(
    "trademark", "trademarks",
    "A registered or pending trade mark.",
    status(MARK_STATUSES, "pending"),
    text("mark", required=True, max_length=200),
    text("jurisdiction", required=True, max_length=80, indexed=True),
    text("classes", required=True, max_length=200),
    day("filed_on", required=True),
    day("expires_on", required=True, indexed=True))

DOMAIN_REGISTRATION = entity(
    "domain_registration", "domain_registrations",
    "A domain name held for the brand.",
    status(DOMAIN_STATUSES, "active"),
    text("domain", required=True, max_length=253, unique=True),
    text("registrar", required=True, max_length=160),
    day("registered_on", required=True),
    day("expires_on", required=True, indexed=True),
    cents("renewal_cents", default=0, minimum=0))

LICENCE_AGREEMENT = entity(
    "licence_agreement", "licence_agreements",
    "A partner licence to use the brand.",
    ref_to("trademark", required=False),
    status(LICENCE_STATUSES, "draft"),
    text("licensee", required=True, max_length=200),
    integer("royalty_bps", default=0, minimum=0, maximum=10000),
    day("starts_on", required=True), day("ends_on", required=True,
                                         indexed=True))

BRAND_ENTITIES = (TRADEMARK, DOMAIN_REGISTRATION, LICENCE_AGREEMENT)
