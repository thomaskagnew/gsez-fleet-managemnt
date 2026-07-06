# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from fleet_management.fleet_management.mella import stop_detection

TEST_IMEI = "TEST-STOP-0001"


class TestStopDetection(FrappeTestCase):
	def setUp(self):
		self._original_threshold = frappe.db.get_single_value("Mella Settings", "stop_threshold_minutes")

		frappe.get_doc({"doctype": "Mella Vehicle", "imei": TEST_IMEI, "vehicle_name": "Test Stop Vehicle"}).insert(
			ignore_permissions=True
		)
		frappe.db.set_single_value("Mella Settings", "stop_threshold_minutes", 20)
		frappe.db.commit()

	def tearDown(self):
		frappe.db.delete("Mella GPS Log", {"imei": TEST_IMEI})
		frappe.db.delete("Mella Stop", {"imei": TEST_IMEI})
		if frappe.db.exists("Mella Vehicle", TEST_IMEI):
			frappe.delete_doc("Mella Vehicle", TEST_IMEI, ignore_permissions=True, delete_permanently=True, force=True)
		frappe.db.set_single_value("Mella Settings", "stop_threshold_minutes", self._original_threshold)
		frappe.db.commit()

	def _seed_log(self, minutes_ago, speed, lat="8.577102", lng="39.154258"):
		ts = add_to_date(now_datetime(), minutes=-minutes_ago)
		frappe.get_doc(
			{
				"doctype": "Mella GPS Log",
				"imei": TEST_IMEI,
				"timestamp": ts,
				"speed": speed,
				"lat": lat,
				"lng": lng,
				"engine": "on",
			}
		).insert(ignore_permissions=True)

	def test_detects_stop_over_threshold(self):
		# 39-minute contiguous zero-speed window (mirrors the TOR's example stop)
		for minutes_ago in range(60, 20, -3):
			self._seed_log(minutes_ago, 0)
		# bracket with moving samples
		self._seed_log(63, 40)
		self._seed_log(18, 40)

		stop_detection.run(lookback_hours=2)

		stops = frappe.get_all(
			"Mella Stop", filters={"imei": TEST_IMEI}, fields=["name", "duration_minutes"]
		)
		self.assertEqual(len(stops), 1)
		self.assertGreaterEqual(stops[0].duration_minutes, 20)

		marked = frappe.get_all(
			"Mella GPS Log", filters={"imei": TEST_IMEI, "is_stop": 1}
		)
		self.assertTrue(len(marked) > 0)

	def test_short_stop_below_threshold_ignored(self):
		self._seed_log(20, 40)
		self._seed_log(15, 0)
		self._seed_log(10, 0)
		self._seed_log(5, 40)

		stop_detection.run(lookback_hours=2)

		stops = frappe.get_all("Mella Stop", filters={"imei": TEST_IMEI})
		self.assertEqual(len(stops), 0)

	def test_overlapping_runs_merge_instead_of_duplicating(self):
		for minutes_ago in range(60, 20, -3):
			self._seed_log(minutes_ago, 0)
		self._seed_log(63, 40)

		# first run: trailing window still open (no closing "moving" sample yet)
		stop_detection.run(lookback_hours=2)
		first_count = frappe.db.count("Mella Stop", filters={"imei": TEST_IMEI})

		# more zero-speed rows arrive, extending the same stop; run again
		for minutes_ago in range(18, 6, -3):
			self._seed_log(minutes_ago, 0)
		self._seed_log(3, 40)

		stop_detection.run(lookback_hours=2)
		second_count = frappe.db.count("Mella Stop", filters={"imei": TEST_IMEI})

		self.assertEqual(first_count, 1)
		self.assertEqual(second_count, 1, "extending stop should merge, not duplicate")
