"""Split reports: billing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

invoice_customer_status_split = period_split(
    "invoice",
    "customer_status",
    ("joined", "customer", "status"),
    "Invoice records by customer status in a period.",
)

invoice_month_split = period_split(
    "invoice", "month", ("month", "period_start"), "Invoice records by month in a period."
)

invoice_weekday_split = period_split(
    "invoice", "weekday", ("weekday", "period_start"), "Invoice records by weekday in a period."
)

invoice_age_band_split = today_split(
    "invoice", "age_band", ("age", "period_start"), "Invoice records by age band as of a date."
)

payment_status_split = period_split(
    "payment", "status", ("column", "status"), "Payment records by status in a period."
)

payment_method_split = period_split(
    "payment", "method", ("column", "method"), "Payment records by method in a period."
)
