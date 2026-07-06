# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

TEST_VEHICLE = "TEST-FLEET-VEH-001"
TEST_EMPLOYEE = None


class TestFleetDoctypes(FrappeTestCase):
	def setUp(self):
		if not frappe.db.exists("Vehicle", TEST_VEHICLE):
			frappe.get_doc(
				{
					"doctype": "Vehicle",
					"license_plate": TEST_VEHICLE,
					"make": "Test Make",
					"model": "Test Model",
					"last_odometer": 1000,
					"uom": "Unit",
				}
			).insert(ignore_permissions=True)

		global TEST_EMPLOYEE
		if not TEST_EMPLOYEE:
			existing = frappe.get_all("Employee", limit_page_length=1, pluck="name")
			TEST_EMPLOYEE = existing[0] if existing else None

	def test_fleet_trip_distance_and_odometer_push(self):
		if not TEST_EMPLOYEE:
			self.skipTest("No Employee record available in this site to link as driver")

		trip = frappe.get_doc(
			{
				"doctype": "Fleet Trip",
				"vehicle": TEST_VEHICLE,
				"driver": TEST_EMPLOYEE,
				"start_datetime": frappe.utils.now_datetime(),
				"end_datetime": frappe.utils.now_datetime(),
				"start_odometer": 1000,
				"end_odometer": 1050,
			}
		)
		trip.insert(ignore_permissions=True)
		self.assertEqual(trip.distance_km, 50)

		trip.submit()
		vehicle_odometer = frappe.db.get_value("Vehicle", TEST_VEHICLE, "last_odometer")
		self.assertEqual(vehicle_odometer, 1050)

	def test_fleet_fuel_log_sudden_drop_alert(self):
		frappe.db.delete("Fleet Fuel Log", {"vehicle": TEST_VEHICLE})
		frappe.db.delete("Fleet Alert", {"vehicle": TEST_VEHICLE})
		frappe.db.set_single_value("Fleet Settings", "fuel_drop_alert_percent", 30)

		# three healthy logs at ~10 km/l
		odometer = 1000
		for i in range(3):
			odometer += 100
			frappe.get_doc(
				{
					"doctype": "Fleet Fuel Log",
					"vehicle": TEST_VEHICLE,
					"date": add_days(today(), i - 5),
					"odometer": odometer,
					"quantity": 10,
				}
			).insert(ignore_permissions=True)

		# a log with a sharp consumption drop (same distance, much more fuel used)
		odometer += 50
		frappe.get_doc(
			{
				"doctype": "Fleet Fuel Log",
				"vehicle": TEST_VEHICLE,
				"date": today(),
				"odometer": odometer,
				"quantity": 25,
			}
		).insert(ignore_permissions=True)

		self.assertTrue(
			frappe.db.exists("Fleet Alert", {"vehicle": TEST_VEHICLE, "alert_type": "Sudden Fuel Drop"})
		)

	def test_fleet_maintenance_overdue_flip(self):
		doc = frappe.get_doc(
			{
				"doctype": "Fleet Maintenance",
				"vehicle": TEST_VEHICLE,
				"maintenance_type": "Scheduled",
				"service_date": add_days(today(), -40),
				"next_service_due_date": add_days(today(), -10),
				"status": "Scheduled",
			}
		)
		doc.insert(ignore_permissions=True)
		self.assertEqual(doc.status, "Overdue")
