"""Drainage specs: gullies, interceptors and jetting.

Forecourt drainage runs through oil interceptors that
are emptied and inspected on schedule.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, status, text

ASSET_KINDS = ("gully", "interceptor", "channel", "soakaway")
ASSET_STATUSES = ("clear", "blocked", "damaged")
SERVICE_KINDS = ("jetting", "emptying", "cctv_survey", "repair")
SERVICE_RESULTS = ("clear", "partial", "failed")

DRAINAGE_ASSET = entity(
    "drainage_asset",
    "drainage_assets",
    "A drainage asset.",
    ref_to("site"),
    enum("kind", ASSET_KINDS, required=True, indexed=True),
    text("location", required=True, max_length=200),
    status(ASSET_STATUSES, "clear"),
    day("next_service_on", required=True, indexed=True),
)

DRAINAGE_SERVICE = entity(
    "drainage_service",
    "drainage_services",
    "A drainage service visit.",
    ref_to("drainage_asset"),
    enum("kind", SERVICE_KINDS, required=True),
    enum("result", SERVICE_RESULTS, required=True),
    day("serviced_on", required=True, indexed=True),
)

DRAINAGE_ENTITIES = (DRAINAGE_ASSET, DRAINAGE_SERVICE)
