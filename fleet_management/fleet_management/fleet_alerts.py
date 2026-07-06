# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import today


def check_maintenance_due():
	"""Daily sweep: flip open Fleet Maintenance rows to Overdue and raise a Fleet Alert.

	A due date passing purely by time isn't a save-time event, so this scan is
	needed in addition to the validate()-time check on the Fleet Maintenance doctype.
	"""
	rows = frappe.get_all(
		"Fleet Maintenance",
		filters={
			"status": ["in", ["Scheduled", "In Progress"]],
			"next_service_due_date": ["<", today()],
		},
		fields=["name", "vehicle", "next_service_due_date"],
	)
	for row in rows:
		frappe.db.set_value("Fleet Maintenance", row.name, "status", "Overdue", update_modified=False)
		frappe.get_doc(
			{
				"doctype": "Fleet Alert",
				"alert_type": "Maintenance Due",
				"severity": "Medium",
				"vehicle": row.vehicle,
				"message": f"Fleet Maintenance {row.name} is overdue (was due {row.next_service_due_date}).",
			}
		).insert(ignore_permissions=True)
	frappe.db.commit()
