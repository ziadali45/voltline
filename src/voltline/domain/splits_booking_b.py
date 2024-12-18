"""Split reports: booking records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

reservation_age_band_split = today_split(
    "reservation", "age_band", ("age", "starts_at"), "Reservation records by age band as of a date."
)

meter_reading_meter_mwh_band_split = period_split(
    "meter_reading",
    "meter_mwh_band",
    ("band", "meter_mwh", ((10000000, "under_10kwh"), (30000000, "10_to_29kwh")), "30_plus_kwh"),
    "Meter Reading records by meter mwh band in a period.",
)

meter_reading_power_kw_milli_band_split = period_split(
    "meter_reading",
    "power_kw_milli_band",
    ("band", "power_kw_milli", ((22000, "under_22kw"), (50000, "22_to_49kw")), "50_plus_kw"),
    "Meter Reading records by power kw milli band in a period.",
)

meter_reading_month_split = period_split(
    "meter_reading",
    "month",
    ("month", "recorded_at"),
    "Meter Reading records by month in a period.",
)

meter_reading_weekday_split = period_split(
    "meter_reading",
    "weekday",
    ("weekday", "recorded_at"),
    "Meter Reading records by weekday in a period.",
)

meter_reading_day_part_split = period_split(
    "meter_reading",
    "day_part",
    ("day_part", "recorded_at"),
    "Meter Reading records by day part in a period.",
)
