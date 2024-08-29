"""Split reports: billing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def credit_note_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by status in a period."""
    return split_report(conn, 'credit_note', rows_key='credit_note_status_rows',
        key='status', group=('column', 'status'),
        labels=('draft', 'issued', 'applied', 'void'),
        measures=(
            ('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'invoice_id', 'distinct_invoices')),
        totals=('records', 'total_amount_cents'), date_column='issued_on', period=(start, end))


def credit_note_reason_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by reason in a period."""
    return split_report(conn, 'credit_note', rows_key='credit_note_reason_rows',
        key='reason', group=('column', 'reason'),
        labels=('goodwill', 'billing_error', 'outage', 'duplicate_charge', 'tax_correction'),
        measures=(
            ('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'invoice_id', 'distinct_invoices'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records')),
        totals=('records', 'total_amount_cents'), date_column='issued_on', period=(start, end))


def credit_note_amount_cents_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by amount cents band in a period."""
    return split_report(conn, 'credit_note', rows_key='credit_note_amount_cents_band_rows',
        key='amount_cents_band',
        group=('band', 'amount_cents',
               ((5000, 'under_5000c'), (20000, '5000_to_19999c')), '20000_plus_c'),
        measures=(
            ('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'invoice_id', 'distinct_invoices'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records')),
        totals=('records', 'total_amount_cents'), date_column='issued_on', period=(start, end))


def credit_note_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by customer status in a period."""
    return split_report(conn, 'credit_note', rows_key='credit_note_customer_status_rows',
        key='customer_status', group=('joined', 'customer', 'status'),
        labels=('active', 'suspended', 'closed'),
        measures=(
            ('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'invoice_id', 'distinct_invoices'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records')),
        totals=('records', 'total_amount_cents'), date_column='issued_on', period=(start, end))


def credit_note_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by month in a period."""
    return split_report(conn, 'credit_note', rows_key='credit_note_month_rows',
        key='month', group=('month', 'issued_on'),
        measures=(
            ('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'invoice_id', 'distinct_invoices'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records')),
        totals=('records', 'total_amount_cents'), date_column='issued_on', period=(start, end))


def credit_note_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by weekday in a period."""
    return split_report(conn, 'credit_note', rows_key='credit_note_weekday_rows',
        key='weekday', group=('weekday', 'issued_on'),
        measures=(
            ('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'invoice_id', 'distinct_invoices'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records')),
        totals=('records', 'total_amount_cents'), date_column='issued_on', period=(start, end))
