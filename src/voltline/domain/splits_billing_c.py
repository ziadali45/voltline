"""Split reports: billing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

refund_month_split = declare_report("refund", ("month", "requested_at"))

refund_weekday_split = declare_report("refund", ("weekday", "requested_at"))

refund_day_part_split = declare_report("refund", ("day_part", "requested_at"))

refund_age_band_split = declare_report("refund", ("age", "requested_at"))

invoice_status_split = declare_report("invoice", ("column", "status"))

invoice_tax_bps_band_split = declare_report(
    "invoice",
    ("band", "tax_bps", ((1000, "under_1000bps"), (2000, "1000_to_1999bps")), "2000_plus_bps"),
)
