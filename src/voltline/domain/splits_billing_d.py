"""Split reports: billing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

invoice_customer_status_split = declare_report("invoice", ("joined", "customer", "status"))

invoice_month_split = declare_report("invoice", ("month", "period_start"))

invoice_weekday_split = declare_report("invoice", ("weekday", "period_start"))

invoice_age_band_split = declare_report("invoice", ("age", "period_start"))

payment_status_split = declare_report("payment", ("column", "status"))

payment_method_split = declare_report("payment", ("column", "method"))
