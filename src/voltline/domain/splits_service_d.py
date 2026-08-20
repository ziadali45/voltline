"""Split reports: service records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

warranty_claim_amount_cents_band_split = declare_report(
    "warranty_claim",
    ("band", "amount_cents", ((30000, "under_30000c"), (60000, "30000_to_59999c")), "60000_plus_c"),
)

warranty_claim_charge_point_status_split = declare_report(
    "warranty_claim", ("joined", "charge_point", "status")
)

warranty_claim_month_split = declare_report("warranty_claim", ("month", "claimed_on"))

warranty_claim_weekday_split = declare_report("warranty_claim", ("weekday", "claimed_on"))

warranty_claim_age_band_split = declare_report("warranty_claim", ("age", "claimed_on"))
