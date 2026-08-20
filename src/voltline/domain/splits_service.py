"""Split reports: service records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

service_contract_status_split = declare_report("service_contract", ("column", "status"))

service_contract_tier_split = declare_report("service_contract", ("column", "tier"))

service_contract_vendor_split = declare_report("service_contract", ("column", "vendor"))

service_contract_monthly_fee_cents_band_split = declare_report(
    "service_contract",
    (
        "band",
        "monthly_fee_cents",
        ((30000, "under_30000c"), (60000, "30000_to_59999c")),
        "60000_plus_c",
    ),
)

service_contract_response_hours_band_split = declare_report(
    "service_contract",
    ("band", "response_hours", ((12, "under_12h"), (48, "12_to_47h")), "48_plus_h"),
)

service_contract_site_status_split = declare_report(
    "service_contract", ("joined", "site", "status")
)
