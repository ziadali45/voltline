"""Split reports: booking records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

meter_reading_age_band_split = declare_report("meter_reading", ("age", "recorded_at"))
