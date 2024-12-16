"""Split reports: service records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split

service_contract_status_split = period_split(
    "service_contract",
    "status",
    ("column", "status"),
    "Service Contract records by status in a period.",
)

service_contract_tier_split = period_split(
    "service_contract", "tier", ("column", "tier"), "Service Contract records by tier in a period."
)

service_contract_vendor_split = period_split(
    "service_contract",
    "vendor",
    ("column", "vendor"),
    "Service Contract records by vendor in a period.",
)

service_contract_monthly_fee_cents_band_split = period_split(
    "service_contract",
    "monthly_fee_cents_band",
    (
        "band",
        "monthly_fee_cents",
        ((30000, "under_30000c"), (60000, "30000_to_59999c")),
        "60000_plus_c",
    ),
    "Service Contract records by monthly fee cents band in a period.",
)

service_contract_response_hours_band_split = period_split(
    "service_contract",
    "response_hours_band",
    ("band", "response_hours", ((12, "under_12h"), (48, "12_to_47h")), "48_plus_h"),
    "Service Contract records by response hours band in a period.",
)

service_contract_site_status_split = period_split(
    "service_contract",
    "site_status",
    ("joined", "site", "status"),
    "Service Contract records by site status in a period.",
)
