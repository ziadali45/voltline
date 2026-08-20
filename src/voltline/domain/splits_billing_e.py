"""Split reports: billing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

payment_amount_cents_band_split = declare_report(
    "payment",
    ("band", "amount_cents", ((1000, "under_1000c"), (10000, "1000_to_9999c")), "10000_plus_c"),
)

payment_customer_status_split = declare_report("payment", ("joined", "customer", "status"))

payment_month_split = declare_report("payment", ("month", "received_at"))

payment_weekday_split = declare_report("payment", ("weekday", "received_at"))

payment_day_part_split = declare_report("payment", ("day_part", "received_at"))

payment_age_band_split = declare_report("payment", ("age", "received_at"))
