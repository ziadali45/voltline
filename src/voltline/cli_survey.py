"""Survey CLI verbs: campaigns, responses and follow-ups."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import survey_ops
from voltline.specs_survey import CAMPAIGN_KINDS

SURVEY_VERBS: tuple[Verb, ...] = (
    Verb(
        "survey-campaign",
        "create-campaign",
        "create a campaign",
        survey_ops.create_campaign,
        args=(
            arg("--title", required=True),
            arg("--kind", required=True, choices=CAMPAIGN_KINDS),
            arg("--opens-on", date_arg, required=True),
            arg("--closes-on", date_arg, required=True),
            arg("--target-responses", int, default=100),
        ),
    ),
    Verb(
        "survey-campaign",
        "set-status",
        "open or close a campaign",
        survey_ops.set_campaign_status,
        with_id=True,
        args=(arg("--status", required=True, choices=("open", "closed")),),
    ),
    Verb(
        "survey-campaign",
        "record-response",
        "record a response",
        survey_ops.record_response,
        with_id=True,
        args=(
            arg("--score", int, required=True),
            arg("--responded-on", date_arg, required=True),
            arg("--comment"),
            arg("--customer-id", int),
            arg("--followup-owner", default="support"),
        ),
    ),
    Verb(
        "survey-followup",
        "resolve",
        "resolve a follow-up",
        survey_ops.resolve_followup,
        with_id=True,
        args=(
            arg("--resolved-on", date_arg, required=True),
            arg("--resolution-note", required=True),
        ),
    ),
    Verb(
        "survey-followup",
        "mark-contacted",
        "mark contacted",
        survey_ops.mark_contacted,
        with_id=True,
    ),
    Verb(
        "survey-campaign",
        "summary",
        "NPS and response count",
        survey_ops.campaign_summary,
        with_id=True,
        actor=False,
    ),
    period_verb(
        "survey-response",
        "report",
        "responses and follow-ups in a period",
        survey_ops.survey_report,
    ),
)
