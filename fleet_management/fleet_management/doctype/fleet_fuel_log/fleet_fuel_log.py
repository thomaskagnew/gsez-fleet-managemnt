# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import flt


class FleetFuelLog(Document):
	def validate(self):
		self.calculate_total_cost()
		self.calculate_consumption()
		self.check_sudden_drop()

	def calculate_total_cost(self):
		if self.quantity and self.unit_cost:
			self.total_cost = flt(self.quantity) * flt(self.unit_cost)

	def get_previous_logs(self, limit):
		return frappe.get_all(
			"Fleet Fuel Log",
			filters={"vehicle": self.vehicle, "date": ["<", self.date], "name": ["!=", self.name]},
			fields=["name", "odometer", "quantity", "consumption_since_last"],
			order_by="date desc, creation desc",
			limit_page_length=limit,
		)

	def calculate_consumption(self):
		previous = self.get_previous_logs(1)
		if not previous or not self.odometer or not previous[0].odometer or not self.quantity:
			self.consumption_since_last = 0
			return
		distance = flt(self.odometer) - flt(previous[0].odometer)
		if distance > 0 and self.quantity:
			self.consumption_since_last = flt(distance / flt(self.quantity))
		else:
			self.consumption_since_last = 0

	def check_sudden_drop(self):
		"""Raise a Fleet Alert if consumption drops more than the configured percent
		below the rolling average of the last 3 fuel logs for this vehicle."""
		recent = self.get_previous_logs(3)
		history = [flt(r.get("consumption_since_last")) for r in recent if r.get("consumption_since_last")]
		if not history or not self.consumption_since_last:
			return
		average = sum(history) / len(history)
		if average <= 0:
			return
		threshold = flt(frappe.db.get_single_value("Fleet Settings", "fuel_drop_alert_percent") or 30)
		drop_percent = (average - self.consumption_since_last) / average * 100
		if drop_percent >= threshold:
			frappe.get_doc(
				{
					"doctype": "Fleet Alert",
					"alert_type": "Sudden Fuel Drop",
					"severity": "High",
					"vehicle": self.vehicle,
					"message": (
						f"Fuel consumption for {self.vehicle} dropped {drop_percent:.0f}% "
						f"below its recent average ({average:.2f} km/l -> {self.consumption_since_last:.2f} km/l)."
					),
				}
			).insert(ignore_permissions=True)
