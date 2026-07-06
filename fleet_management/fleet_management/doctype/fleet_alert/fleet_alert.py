# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class FleetAlert(Document):
	def after_insert(self):
		self.notify_fleet_managers()

	def notify_fleet_managers(self):
		users = frappe.get_all(
			"Has Role",
			filters={"role": "Fleet Manager", "parenttype": "User"},
			pluck="parent",
		)
		for user in users:
			frappe.get_doc(
				{
					"doctype": "Notification Log",
					"for_user": user,
					"subject": f"Fleet Alert: {self.alert_type}",
					"email_content": self.message or "",
					"document_type": self.doctype,
					"document_name": self.name,
				}
			).insert(ignore_permissions=True)
