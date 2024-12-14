"""Split reports: billing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

refund_month_split = period_split(
    "refund", "month", ("month", "requested_at"), "Refund records by month in a period."
)

refund_weekday_split = period_split(
    "refund", "weekday", ("weekday", "requested_at"), "Refund records by weekday in a period."
)

refund_day_part_split = period_split(
    "refund", "day_part", ("day_part", "requested_at"), "Refund records by day part in a period."
)

refund_age_band_split = today_split(
    "refund", "age_band", ("age", "requested_at"), "Refund records by age band as of a date."
)

invoice_status_split = period_split(
    "invoice", "status", ("column", "status"), "Invoice records by status in a period."
)

invoice_tax_bps_band_split = period_split(
    "invoice",
    "tax_bps_band",
    ("band", "tax_bps", ((1000, "under_1000bps"), (2000, "1000_to_1999bps")), "2000_plus_bps"),
    "Invoice records by tax bps band in a period.",
)
