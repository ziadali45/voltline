"""Insight CLI verbs: analysis, reconciliation and planning read models.

These verbs answer operator questions over existing records (meter
series, aging, scorecards, forecasts) without owning new state; the
few that mutate say so in their help text and go through the same
actor/audit path as every other write. Declared as a verb table like
the operational modules (see cli_common.Verb).
"""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, register_verbs

INSIGHT_VERBS: tuple[Verb, ...] = (
)


def register_insight_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, INSIGHT_VERBS)
