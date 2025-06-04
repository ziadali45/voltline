"""Survey specs: campaigns, responses and follow-ups.

Customer voice is gathered in campaigns with scored responses;
detractors raise follow-up tasks so a low score becomes a
conversation rather than a statistic.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

CAMPAIGN_STATUSES = ("draft", "open", "closed")
CAMPAIGN_KINDS = ("nps", "satisfaction", "post_install", "churn")
RESPONSE_STATUSES = ("recorded", "flagged", "resolved")
FOLLOWUP_STATUSES = ("open", "contacted", "resolved", "unreachable")

SURVEY_CAMPAIGN = entity(
    "survey_campaign", "survey_campaigns",
    "A customer survey run over a window.",
    status(CAMPAIGN_STATUSES, "draft"),
    text("title", required=True, max_length=200),
    enum("kind", CAMPAIGN_KINDS, required=True, indexed=True),
    day("opens_on", required=True), day("closes_on", required=True,
                                        indexed=True),
    integer("target_responses", default=100, minimum=1))

SURVEY_RESPONSE = entity(
    "survey_response", "survey_responses",
    "One scored response to a campaign.",
    ref_to("survey_campaign"), ref_to("customer", required=False),
    status(RESPONSE_STATUSES, "recorded"),
    integer("score", required=True, minimum=0, maximum=10),
    text("comment", max_length=1000),
    day("responded_on", required=True, indexed=True))

SURVEY_FOLLOWUP = entity(
    "survey_followup", "survey_followups",
    "A task to contact a detractor from a response.",
    ref_to("survey_response"), status(FOLLOWUP_STATUSES, "open"),
    text("owner", required=True, max_length=120),
    day("due_on", required=True, indexed=True),
    day("resolved_on", protected=True),
    text("resolution_note", max_length=500, protected=True))

SURVEY_ENTITIES = (SURVEY_CAMPAIGN, SURVEY_RESPONSE, SURVEY_FOLLOWUP)
