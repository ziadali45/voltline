"""Onboarding specs: partner onboarding, checks and go-live.

New site hosts and partners pass checks before go-live; each
check is owned and dated so blockers are visible.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, status, text

ONBOARDING_STATUSES = ("started", "in_checks", "ready", "live",
                       "abandoned")
CHECK_STATUSES = ("pending", "passed", "failed", "waived")
CHECK_KINDS = ("identity", "banking", "contract", "site_survey",
               "training", "insurance")

PARTNER_ONBOARDING = entity(
    "partner_onboarding", "partner_onboardings",
    "A partner being onboarded to the network.",
    status(ONBOARDING_STATUSES, "started"),
    text("partner_name", required=True, max_length=200),
    text("contact_email", required=True, max_length=254),
    day("started_on", required=True, indexed=True),
    day("live_on", protected=True))

ONBOARDING_CHECK = entity(
    "onboarding_check", "onboarding_checks",
    "One go-live check for a partner.",
    ref_to("partner_onboarding"), status(CHECK_STATUSES, "pending"),
    enum("kind", CHECK_KINDS, required=True, indexed=True),
    text("owner", required=True, max_length=120),
    day("due_on", required=True, indexed=True),
    day("decided_on", protected=True))

ONBOARDING_ENTITIES = (PARTNER_ONBOARDING, ONBOARDING_CHECK)
