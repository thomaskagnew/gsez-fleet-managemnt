# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime


class VehicleRequest(Document):
	def on_submit(self):
		self.status = "Pending Approval"
		self.db_set("status", "Pending Approval", update_modified=False)
		self.notify_fleet_managers()

	def on_cancel(self):
		self.db_set("status", "Cancelled", update_modified=False)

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
					"subject": f"New Vehicle Request {self.name} awaiting approval",
					"email_content": self.purpose or "",
					"document_type": self.doctype,
					"document_name": self.name,
				}
			).insert(ignore_permissions=True)

	@frappe.whitelist()
	def approve(self):
		frappe.only_for(["Fleet Manager", "System Manager"])
		if self.status != "Pending Approval":
			frappe.throw("Only requests Pending Approval can be approved.")
		self.db_set("status", "Approved", update_modified=False)
		self.db_set("approved_by", frappe.session.user, update_modified=False)
		self.db_set("approved_on", now_datetime(), update_modified=False)

	@frappe.whitelist()
	def reject(self, reason=None):
		frappe.only_for(["Fleet Manager", "System Manager"])
		if self.status != "Pending Approval":
			frappe.throw("Only requests Pending Approval can be rejected.")
		self.db_set("status", "Rejected", update_modified=False)
		self.db_set("rejection_reason", reason, update_modified=False)
