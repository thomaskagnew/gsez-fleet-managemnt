# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe


def ensure_indexes():
	"""Compound indexes not expressible as a first-class DocType JSON property in
	Frappe v15. add_index() is idempotent (checks has_index() first), so this is
	safe to re-run on every migrate."""
	frappe.db.add_index("Mella GPS Log", ["imei", "timestamp"])
	frappe.db.add_index("Mella Stop", ["imei", "start_time"])
	frappe.db.add_index("Fleet Fuel Log", ["vehicle", "date"])
