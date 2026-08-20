"""Split reports: service records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

inspection_charge_point_status_split = declare_report(
    "inspection", ("joined", "charge_point", "status")
)

inspection_month_split = declare_report("inspection", ("month", "scheduled_for"))

inspection_weekday_split = declare_report("inspection", ("weekday", "scheduled_for"))

inspection_age_band_split = declare_report("inspection", ("age", "scheduled_for"))

warranty_claim_status_split = declare_report("warranty_claim", ("column", "status"))

warranty_claim_vendor_split = declare_report("warranty_claim", ("column", "vendor"))
