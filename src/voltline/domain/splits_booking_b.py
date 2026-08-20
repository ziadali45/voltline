"""Split reports: booking records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

reservation_age_band_split = declare_report("reservation", ("age", "starts_at"))

meter_reading_meter_mwh_band_split = declare_report(
    "meter_reading",
    ("band", "meter_mwh", ((10000000, "under_10kwh"), (30000000, "10_to_29kwh")), "30_plus_kwh"),
)

meter_reading_power_kw_milli_band_split = declare_report(
    "meter_reading",
    ("band", "power_kw_milli", ((22000, "under_22kw"), (50000, "22_to_49kw")), "50_plus_kw"),
)

meter_reading_month_split = declare_report("meter_reading", ("month", "recorded_at"))

meter_reading_weekday_split = declare_report("meter_reading", ("weekday", "recorded_at"))

meter_reading_day_part_split = declare_report("meter_reading", ("day_part", "recorded_at"))
