# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from fleet_management.fleet_management import dispatch

TEST_VEHICLE = "TEST-DISPATCH-VEH-001"
TEST_EMPLOYEE = None


class TestDispatch(FrappeTestCase):
	def setUp(self):
		if not frappe.db.exists("Vehicle", TEST_VEHICLE):
			frappe.get_doc(
				{
					"doctype": "Vehicle",
					"license_plate": TEST_VEHICLE,
					"make": "Test",
					"model": "Test",
					"last_odometer": 1000,
					"uom": "Unit",
				}
			).insert(ignore_permissions=True)

		global TEST_EMPLOYEE
		if not TEST_EMPLOYEE:
			existing = frappe.get_all("Employee", limit_page_length=1, pluck="name")
			TEST_EMPLOYEE = existing[0] if existing else None
		if not TEST_EMPLOYEE:
			self.skipTest("No Employee record available in this site to link as driver")

	def _make_request(self, trip_date=None):
		req = frappe.get_doc(
			{
				"doctype": "Vehicle Request",
				"trip_date": trip_date or add_days(today(), 1),
				"expected_start_time": "08:00:00",
				"expected_end_time": "12:00:00",
				"purpose": "Site visit",
			}
		)
		req.insert(ignore_permissions=True)
		req.submit()
		return req

	def test_request_approve_assign_flow(self):
		req = self._make_request()
		self.assertEqual(req.status, "Pending Approval")

		req.approve()
		req.reload()
		self.assertEqual(req.status, "Approved")

		trip_name = dispatch.assign(req.name, TEST_VEHICLE, TEST_EMPLOYEE)
		req.reload()
		self.assertEqual(req.status, "Assigned")
		self.assertEqual(req.assigned_vehicle, TEST_VEHICLE)
		self.assertTrue(frappe.db.exists("Fleet Trip", trip_name))

	def test_assigning_already_booked_vehicle_is_rejected(self):
		trip_date = add_days(today(), 2)

		req1 = self._make_request(trip_date)
		req1.approve()
		dispatch.assign(req1.name, TEST_VEHICLE, TEST_EMPLOYEE)

		req2 = self._make_request(trip_date)
		req2.approve()

		with self.assertRaises(frappe.ValidationError):
			dispatch.assign(req2.name, TEST_VEHICLE, TEST_EMPLOYEE)

	def test_reject_sets_reason(self):
		req = self._make_request(add_days(today(), 3))
		req.reject(reason="No vehicles available")
		req.reload()
		self.assertEqual(req.status, "Rejected")
		self.assertEqual(req.rejection_reason, "No vehicles available")
