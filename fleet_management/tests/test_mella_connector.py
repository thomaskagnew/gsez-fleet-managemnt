# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import json
import os
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from fleet_management.fleet_management.mella import connector

FIXTURE_PATH = os.path.join(os.path.dirname(__file__), "fixtures", "mella_sample_payload.json")
TEST_IMEI = "TEST-MELLA-IMEI-0001"
TEST_LICENSE_PLATE = "TEST-MELLA-PLATE-001"

# Mella Settings is a singleton shared with the real, live connector — tests must
# save and restore its real values rather than relying on FrappeTestCase's normal
# per-test rollback, since connector.sync() calls frappe.db.commit() internally
# (required for a real scheduled job), which defeats that rollback.
SETTINGS_FIELDS = [
	"email_recipients",
	"offline_alert_email",
	"last_sync_time",
	"last_sync_status",
	"consecutive_failure_count",
	"sync_interval_minutes",
	"stop_threshold_minutes",
	"offline_hours_threshold",
]


def load_sample_payload():
	with open(FIXTURE_PATH) as f:
		return json.load(f)


def _mock_response(status_code=200, json_data=None, raise_error=None):
	mock = MagicMock()
	mock.status_code = status_code
	mock.json.return_value = json_data or []
	if raise_error:
		mock.raise_for_status.side_effect = raise_error
	else:
		mock.raise_for_status.return_value = None
	return mock


class TestMellaConnector(FrappeTestCase):
	def setUp(self):
		settings = frappe.get_single("Mella Settings")
		self._original_api_key = settings.get_password("api_key")
		self._original_values = {f: settings.get(f) for f in SETTINGS_FIELDS}

		settings.api_key = "test-key"
		settings.email_recipients = "test@example.com"
		settings.offline_alert_email = "admin@example.com"
		settings.last_sync_time = None
		settings.consecutive_failure_count = 0
		settings.save(ignore_permissions=True)

		self._cleanup_test_imei()

	def tearDown(self):
		self._cleanup_test_imei()

		settings = frappe.get_single("Mella Settings")
		settings.api_key = self._original_api_key
		for field, value in self._original_values.items():
			settings.set(field, value)
		settings.save(ignore_permissions=True)
		frappe.db.commit()

	def _cleanup_test_imei(self):
		frappe.db.delete("Mella GPS Log", {"imei": TEST_IMEI})
		frappe.db.delete("Fleet Alert", {"mella_vehicle": TEST_IMEI})

		vehicles_to_clean = set(frappe.get_all("Vehicle", filters={"mella_vehicle": TEST_IMEI}, pluck="name"))
		if frappe.db.exists("Vehicle", TEST_LICENSE_PLATE):
			vehicles_to_clean.add(TEST_LICENSE_PLATE)
		for vehicle in vehicles_to_clean:
			frappe.delete_doc("Vehicle", vehicle, ignore_permissions=True, delete_permanently=True, force=True)

		if frappe.db.exists("Mella Vehicle", TEST_IMEI):
			frappe.delete_doc("Mella Vehicle", TEST_IMEI, ignore_permissions=True, delete_permanently=True, force=True)

		frappe.db.commit()

	@patch("fleet_management.fleet_management.mella.connector.requests.get")
	def test_sync_success_creates_vehicle_and_log(self, mock_get):
		mock_get.return_value = _mock_response(200, load_sample_payload())

		connector.sync()

		self.assertTrue(frappe.db.exists("Mella Vehicle", TEST_IMEI))
		vehicle = frappe.get_doc("Mella Vehicle", TEST_IMEI)
		self.assertEqual(vehicle.vehicle_name, TEST_LICENSE_PLATE)
		self.assertEqual(vehicle.engine_status, "off")

		logs = frappe.get_all("Mella GPS Log", filters={"imei": TEST_IMEI})
		self.assertEqual(len(logs), 1)

		api_logs = frappe.get_all("Mella API Log", fields=["success"], order_by="creation desc", limit_page_length=1)
		self.assertEqual(api_logs[0].success, 1)

		settings = frappe.get_single("Mella Settings")
		self.assertEqual(settings.consecutive_failure_count, 0)

	@patch("fleet_management.fleet_management.mella.connector.requests.get")
	def test_sync_links_or_creates_erp_vehicle(self, mock_get):
		mock_get.return_value = _mock_response(200, load_sample_payload())

		connector.sync()

		mella_vehicle = frappe.get_doc("Mella Vehicle", TEST_IMEI)
		self.assertTrue(mella_vehicle.link_to_erp_vehicle)

		vehicle = frappe.get_doc("Vehicle", mella_vehicle.link_to_erp_vehicle)
		self.assertEqual(vehicle.license_plate, TEST_LICENSE_PLATE)
		self.assertEqual(vehicle.tracking_source, "Mella GPS")
		self.assertEqual(vehicle.mella_vehicle, mella_vehicle.name)
		self.assertEqual(vehicle.last_odometer, 557)
		self.assertTrue(
			frappe.db.exists(
				"Fleet Alert", {"alert_type": "Vehicle Auto-Registered", "mella_vehicle": mella_vehicle.name}
			)
		)

		# re-sync must not create a second Vehicle or a second alert (idempotent linking)
		settings = frappe.get_single("Mella Settings")
		settings.db_set("last_sync_time", None, update_modified=False)
		connector.sync()

		self.assertEqual(frappe.db.count("Vehicle", filters={"mella_vehicle": mella_vehicle.name}), 1)
		self.assertEqual(
			frappe.db.count(
				"Fleet Alert", filters={"alert_type": "Vehicle Auto-Registered", "mella_vehicle": mella_vehicle.name}
			),
			1,
		)

	@patch("fleet_management.fleet_management.mella.connector.requests.get")
	def test_sync_links_existing_vehicle_by_license_plate(self, mock_get):
		if not frappe.db.exists("Vehicle", TEST_LICENSE_PLATE):
			frappe.get_doc(
				{
					"doctype": "Vehicle",
					"license_plate": TEST_LICENSE_PLATE,
					"make": "SINO TRUCK",
					"model": "Dump Truck",
					"fuel_type": "Diesel",
					"uom": "Unit",
					"last_odometer": 100,
				}
			).insert(ignore_permissions=True)

		mock_get.return_value = _mock_response(200, load_sample_payload())
		connector.sync()

		vehicle = frappe.get_doc("Vehicle", TEST_LICENSE_PLATE)
		self.assertEqual(vehicle.tracking_source, "Mella GPS")
		self.assertEqual(vehicle.make, "SINO TRUCK", "pre-existing Vehicle fields must not be overwritten")
		self.assertEqual(vehicle.last_odometer, 557, "odometer should advance to Mella's higher reading")
		self.assertFalse(
			frappe.db.exists("Fleet Alert", {"alert_type": "Vehicle Auto-Registered", "vehicle": TEST_LICENSE_PLATE}),
			"linking to an existing Vehicle must not raise an auto-registration alert",
		)

	@patch("fleet_management.fleet_management.mella.connector.requests.get")
	def test_sync_dedupes_unchanged_timestamp(self, mock_get):
		mock_get.return_value = _mock_response(200, load_sample_payload())
		connector.sync()

		# force through the throttle for a second immediate call
		settings = frappe.get_single("Mella Settings")
		settings.db_set("last_sync_time", None, update_modified=False)
		connector.sync()

		logs = frappe.get_all("Mella GPS Log", filters={"imei": TEST_IMEI})
		self.assertEqual(len(logs), 1, "duplicate GPS Log row should not be created for the same dt_server")

	@patch("fleet_management.fleet_management.mella.connector.requests.get")
	def test_sync_failure_increments_counter(self, mock_get):
		mock_get.side_effect = connector.requests.RequestException("boom")

		connector.sync()

		settings = frappe.get_single("Mella Settings")
		self.assertEqual(settings.consecutive_failure_count, 1)
		self.assertEqual(settings.last_sync_status, "Failed")

	@patch("fleet_management.fleet_management.mella.connector.frappe.sendmail")
	@patch("fleet_management.fleet_management.mella.connector.requests.get")
	def test_third_consecutive_failure_sends_alert(self, mock_get, mock_sendmail):
		mock_get.side_effect = connector.requests.RequestException("boom")

		for _ in range(3):
			settings = frappe.get_single("Mella Settings")
			settings.db_set("last_sync_time", None, update_modified=False)
			connector.sync()

		self.assertTrue(mock_sendmail.called)
		self.assertTrue(frappe.db.exists("Fleet Alert", {"alert_type": "Mella Sync Failure"}))

	@patch("fleet_management.fleet_management.mella.connector.requests.get")
	def test_unknown_fields_do_not_raise(self, mock_get):
		payload = load_sample_payload()
		payload[0]["some_new_field_from_mella"] = "unexpected"
		mock_get.return_value = _mock_response(200, payload)

		connector.sync()

		self.assertTrue(frappe.db.exists("Mella Vehicle", TEST_IMEI))
