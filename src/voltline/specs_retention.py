"""Retention specs: churn risk, save offers and win-back campaigns.

Customers drifting away are flagged, offered a reason to stay,
and lapsed customers are campaigned back. Outcomes are recorded
so offer effectiveness is measurable.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

RISK_STATUSES = ("flagged", "contacted", "saved", "churned",
                 "dismissed")
OFFER_STATUSES = ("offered", "accepted", "declined", "expired")
CAMPAIGN_STATUSES = ("planned", "running", "ended")

CHURN_RISK = entity(
    "churn_risk", "churn_risks",
    "A customer flagged as likely to churn.",
    ref_to("customer"), status(RISK_STATUSES, "flagged"),
    integer("risk_score", required=True, minimum=0, maximum=1000,
            indexed=True),
    text("signal", required=True, max_length=300),
    day("flagged_on", required=True, indexed=True))

SAVE_OFFER = entity(
    "save_offer", "save_offers",
    "An offer made to retain a flagged customer.",
    ref_to("churn_risk"), status(OFFER_STATUSES, "offered"),
    cents("discount_cents", required=True, minimum=1),
    integer("valid_days", required=True, minimum=1),
    day("offered_on", required=True, indexed=True),
    day("expires_on", required=True, indexed=True, protected=True))

WINBACK_CAMPAIGN = entity(
    "winback_campaign", "winback_campaigns",
    "A campaign to win back lapsed customers.",
    status(CAMPAIGN_STATUSES, "planned"),
    text("name", required=True, max_length=200),
    day("starts_on", required=True), day("ends_on", required=True,
                                         indexed=True),
    integer("targeted", default=0, minimum=0, protected=True),
    integer("returned", default=0, minimum=0, protected=True))

RETENTION_ENTITIES = (CHURN_RISK, SAVE_OFFER, WINBACK_CAMPAIGN)
