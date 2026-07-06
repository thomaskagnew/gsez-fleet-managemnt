# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import flt


class FleetTrip(Document):
	def validate(self):
		self.calculate_distance()

	def calculate_distance(self):
		if self.start_odometer and self.end_odometer:
			self.distance_km = flt(self.end_odometer) - flt(self.start_odometer)

	def on_submit(self):
		if self.end_odometer:
			current = flt(frappe.db.get_value("Vehicle", self.vehicle, "last_odometer") or 0)
			if flt(self.end_odometer) > current:
				frappe.db.set_value("Vehicle", self.vehicle, "last_odometer", self.end_odometer)
