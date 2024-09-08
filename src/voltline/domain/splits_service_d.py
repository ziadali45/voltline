"""Split reports: service records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def warranty_claim_amount_cents_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by amount cents band in a period."""
    return split_report(conn, 'warranty_claim', rows_key='warranty_claim_amount_cents_band_rows',
        key='amount_cents_band',
        group=('band', 'amount_cents',
               ((30000, 'under_30000c'), (60000, '30000_to_59999c')), '60000_plus_c'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'filed', 'filed_records'),
            ('count_if', 'status', 'under_review', 'under_review_records'),),
        totals=('records', 'total_amount_cents'), date_column='claimed_on', period=(start, end))


def warranty_claim_charge_point_status_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by charge point status in a period."""
    return split_report(conn, 'warranty_claim', rows_key='warranty_claim_charge_point_status_rows',
        key='charge_point_status', group=('joined', 'charge_point', 'status'),
        labels=('online', 'offline', 'faulted', 'maintenance', 'decommissioned'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'filed', 'filed_records'),
            ('count_if', 'status', 'under_review', 'under_review_records'),),
        totals=('records', 'total_amount_cents'), date_column='claimed_on', period=(start, end))


def warranty_claim_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by month in a period."""
    return split_report(conn, 'warranty_claim', rows_key='warranty_claim_month_rows',
        key='month', group=('month', 'claimed_on'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'filed', 'filed_records'),
            ('count_if', 'status', 'under_review', 'under_review_records'),),
        totals=('records', 'total_amount_cents'), date_column='claimed_on', period=(start, end))


def warranty_claim_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by weekday in a period."""
    return split_report(conn, 'warranty_claim', rows_key='warranty_claim_weekday_rows',
        key='weekday', group=('weekday', 'claimed_on'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'filed', 'filed_records'),
            ('count_if', 'status', 'under_review', 'under_review_records'),),
        totals=('records', 'total_amount_cents'), date_column='claimed_on', period=(start, end))


def warranty_claim_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Warranty Claim records by age band as of a date."""
    return split_report(conn, 'warranty_claim', rows_key='warranty_claim_age_band_rows',
        key='age_band', group=('age', 'claimed_on'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'filed', 'filed_records'),
            ('count_if', 'status', 'under_review', 'under_review_records'),),
        totals=('records', 'total_amount_cents'), today=today)
