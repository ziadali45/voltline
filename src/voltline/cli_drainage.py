"""Drainage CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import drainage_ops
from voltline.specs_drainage import (
    ASSET_KINDS,
    SERVICE_KINDS,
    SERVICE_RESULTS,
)

DRAINAGE_VERBS: tuple[Verb, ...] = (
    Verb(
        "drainage-asset",
        "register",
        "register an asset",
        drainage_ops.register_asset,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=ASSET_KINDS),
            arg("--location", required=True),
            arg("--next-service-on", date_arg, required=True),
        ),
    ),
    Verb(
        "drainage-asset",
        "service",
        "service an asset",
        drainage_ops.service_asset,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=SERVICE_KINDS),
            arg("--result", required=True, choices=SERVICE_RESULTS),
            arg("--serviced-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "drainage-asset", "report", "drainage services in a period", drainage_ops.drainage_report
    ),
    period_verb(
        "drainage-asset", "trend", "drainage trend vs previous period", drainage_ops.drainage_trend
    ),
)
