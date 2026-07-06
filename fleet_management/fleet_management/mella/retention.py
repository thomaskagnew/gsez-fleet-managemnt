# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import add_to_date, now_datetime

RETAIN_DAYS = 90
BATCH_SIZE = 2000


def run():
	cutoff = add_to_date(now_datetime(), days=-RETAIN_DAYS)
	_purge("Mella GPS Log", "timestamp", cutoff)
	_purge("Mella API Log", "request_time", cutoff)


def _purge(doctype, date_field, cutoff):
	table = f"tab{doctype}"
	while True:
		frappe.db.sql(
			f"DELETE FROM `{table}` WHERE `{date_field}` < %s LIMIT %s",
			(cutoff, BATCH_SIZE),
		)
		rows_deleted = frappe.db._cursor.rowcount
		frappe.db.commit()
		if not rows_deleted:
			break
