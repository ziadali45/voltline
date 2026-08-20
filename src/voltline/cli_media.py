"""Media CLI verbs: enquiries, assets, deadlines."""

from __future__ import annotations

from voltline.cli_common import (
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    sweep_verb,
    today_verb,
)
from voltline.domain import media_ops
from voltline.specs_media import ASSET_KINDS

MEDIA_VERBS: tuple[Verb, ...] = (
    Verb(
        "press-enquiry",
        "log",
        "log a press enquiry",
        media_ops.log_enquiry,
        args=(
            arg("--outlet", required=True),
            arg("--journalist", required=True),
            arg("--topic", required=True),
            arg("--received-on", date_arg, required=True),
            arg("--deadline-on", date_arg, required=True),
        ),
    ),
    Verb(
        "press-enquiry",
        "respond",
        "respond to an enquiry",
        media_ops.respond_enquiry,
        with_id=True,
        args=(
            arg("--responded-on", date_arg, required=True),
            arg("--declined", bool_arg, default=False),
        ),
    ),
    Verb(
        "media-asset",
        "register",
        "register a media asset",
        media_ops.register_asset,
        args=(
            arg("--kind", required=True, choices=ASSET_KINDS),
            arg("--title", required=True),
            arg("--storage-ref", required=True),
            arg("--rights-expire-on", date_arg, required=True),
            arg("--site-id", int),
        ),
    ),
    sweep_verb("media-asset", "expire", "expire asset rights", media_ops.expire_assets),
    today_verb(
        "press-enquiry",
        "deadlines",
        "enquiry deadlines in the horizon",
        media_ops.deadlines_due,
        extra=(arg("--within-days", int, default=7),),
    ),
    period_verb("press-enquiry", "report", "media in a period", media_ops.media_report),
)
