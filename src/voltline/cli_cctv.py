"""CCTV CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import cctv_ops
from voltline.specs_cctv import REQUESTER_KINDS

CCTV_VERBS: tuple[Verb, ...] = (
    Verb(
        "cctv-camera",
        "register",
        "register a camera",
        cctv_ops.register_camera,
        args=(
            SITE_ID_ARG,
            arg("--label", required=True),
            arg("--retention-days", int, required=True),
            arg("--installed-on", date_arg, required=True),
        ),
    ),
    Verb(
        "footage-request",
        "request",
        "request footage",
        cctv_ops.request_footage,
        with_id=True,
        args=(
            arg("--requester", required=True, choices=REQUESTER_KINDS),
            arg("--incident-on", date_arg, required=True),
            arg("--requested-on", date_arg, required=True),
        ),
    ),
    Verb(
        "footage-request", "disclose", "disclose footage", cctv_ops.disclose_footage, with_id=True
    ),
    period_verb("cctv-camera", "report", "CCTV requests in a period", cctv_ops.cctv_report),
    period_verb("cctv-camera", "trend", "cctv trend vs previous period", cctv_ops.cctv_trend),
)
