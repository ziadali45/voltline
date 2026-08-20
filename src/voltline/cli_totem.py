"""Totem CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import totem_ops
from voltline.specs_totem import DISPLAY_KINDS, UPDATE_REASONS

TOTEM_VERBS: tuple[Verb, ...] = (
    Verb(
        "price-totem",
        "register",
        "register a price totem",
        totem_ops.register_totem,
        args=(
            SITE_ID_ARG,
            arg("--location", required=True),
            arg("--display", required=True, choices=DISPLAY_KINDS),
            arg("--displayed-cents-per-kwh", int, required=True),
            arg("--installed-on", date_arg, required=True),
        ),
    ),
    Verb(
        "price-totem",
        "refresh",
        "update a totem display",
        totem_ops.update_totem,
        with_id=True,
        args=(
            arg("--reason", required=True, choices=UPDATE_REASONS),
            arg("--new-cents-per-kwh", int, required=True),
            arg("--updated-on", date_arg, required=True),
        ),
    ),
    period_verb("price-totem", "report", "totem updates in a period", totem_ops.totem_report),
)
