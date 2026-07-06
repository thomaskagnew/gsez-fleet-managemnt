# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import getdate, today


class FleetMaintenance(Document):
	def validate(self):
		self.check_overdue()

	def check_overdue(self):
		if self.status in ("Completed",):
			return
		if self.next_service_due_date and getdate(self.next_service_due_date) < getdate(today()):
			self.status = "Overdue"
