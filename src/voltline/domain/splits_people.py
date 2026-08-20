"""Split reports: people records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

customer_status_split = declare_report("customer", ("column", "status"))

customer_name_split = declare_report("customer", ("column", "name"))

customer_credit_limit_cents_band_split = declare_report(
    "customer",
    (
        "band",
        "credit_limit_cents",
        ((10000, "under_10000c"), (100000, "10000_to_99999c")),
        "100000_plus_c",
    ),
)

customer_month_split = declare_report("customer", ("month", "joined_on"))

customer_weekday_split = declare_report("customer", ("weekday", "joined_on"))

customer_age_band_split = declare_report("customer", ("age", "joined_on"))
