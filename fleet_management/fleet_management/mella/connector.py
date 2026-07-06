# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import time

import frappe
import requests
from frappe.utils import cint, flt, get_datetime, now_datetime

MELLA_BASE_URL = "https://mellatech.et/et/api/api.php"
BACKOFF_MINUTES = [1, 2, 4]
KNOWN_FIELDS = {
	"imei",
	"name",
	"group",  # observed in live responses, not in the TOR sample; not currently stored
	"odometer",
	"engine",
	"status",
	"dt_server",
	"dt_tracker",
	"lat",
	"lng",
	"altitude",
	"angle",
	"speed",
	"fuel_1",
	"fuel_2",
	"fuel_can_level_percent",
	"fuel_can_level_value",
	"custom_fields",
}


def sync():
	"""Scheduler entry point, ticked every minute. Self-throttles against the
	configured sync_interval_minutes so the interval is live-configurable from
	Mella Settings with no hooks.py/bench-restart round trip, and retries sooner
	than the normal interval (1, 2, 4 minutes) right after a failure."""
	settings = frappe.get_single("Mella Settings")
	now = now_datetime()

	if settings.last_sync_time:
		elapsed_minutes = (now - get_datetime(settings.last_sync_time)).total_seconds() / 60
	else:
		elapsed_minutes = None

	failure_count = cint(settings.consecutive_failure_count)
	if failure_count and elapsed_minutes is not None:
		backoff = BACKOFF_MINUTES[min(failure_count, len(BACKOFF_MINUTES)) - 1]
		if elapsed_minutes < backoff:
			return
	elif elapsed_minutes is not None and elapsed_minutes < cint(settings.sync_interval_minutes):
		return

	_run_sync(settings)


def _run_sync(settings):
	api_key = settings.get_password("api_key")
	status_code, duration_ms, payload, error = _fetch(api_key)

	success = payload is not None
	record_count = len(payload) if isinstance(payload, list) else 0

	_record_api_log(status_code, duration_ms, success, error, record_count)

	settings.db_set("last_sync_time", now_datetime(), update_modified=False)

	if success:
		_process_payload(payload)
		settings.db_set("last_sync_status", "Success", update_modified=False)
		settings.db_set("consecutive_failure_count", 0, update_modified=False)
	else:
		settings.db_set("last_sync_status", "Failed", update_modified=False)
		new_count = cint(settings.consecutive_failure_count) + 1
		settings.db_set("consecutive_failure_count", new_count, update_modified=False)
		if new_count == 3:
			_send_failure_alert(settings, error)

	frappe.db.commit()


def _fetch(api_key):
	# api=user & ver=1.0 are required by the live Mella endpoint though undocumented
	# in the TOR (confirmed by direct testing: omitting them returns HTTP 200 with
	# an empty body regardless of key validity).
	params = {"api": "user", "ver": "1.0", "key": api_key, "cmd": "user_get_objects"}
	start = time.monotonic()
	try:
		response = requests.get(MELLA_BASE_URL, params=params, timeout=15)
		duration_ms = int((time.monotonic() - start) * 1000)
		response.raise_for_status()
		return response.status_code, duration_ms, response.json(), None
	except requests.RequestException as e:
		duration_ms = int((time.monotonic() - start) * 1000)
		status_code = getattr(getattr(e, "response", None), "status_code", None)
		return status_code, duration_ms, None, str(e)


def _record_api_log(status_code, duration_ms, success, error, record_count):
	frappe.get_doc(
		{
			"doctype": "Mella API Log",
			"request_time": now_datetime(),
			"url": f"{MELLA_BASE_URL}?key=***&cmd=user_get_objects",
			"response_code": status_code,
			"duration_ms": duration_ms,
			"success": 1 if success else 0,
			"record_count": record_count,
			"error": error,
		}
	).insert(ignore_permissions=True)


def _process_payload(payload):
	unknown_fields = set()
	for raw in payload:
		if not isinstance(raw, dict) or not raw.get("imei"):
			continue
		try:
			unknown_fields |= set(raw.keys()) - KNOWN_FIELDS
			parsed = _parse_vehicle_object(raw)
			_upsert_mella_vehicle(parsed)
			_insert_gps_log_row(parsed)
		except Exception:
			frappe.log_error(title="Mella connector: failed to process vehicle object")
			continue

	if unknown_fields:
		frappe.log_error(
			title="Mella connector: unknown fields encountered",
			message=f"Unrecognized keys in Mella API response, ignored: {sorted(unknown_fields)}",
		)


def _parse_vehicle_object(raw):
	def _float(key):
		try:
			return flt(raw.get(key))
		except (TypeError, ValueError):
			return None

	def _int(key):
		try:
			value = raw.get(key)
			return cint(value) if value is not None else None
		except (TypeError, ValueError):
			return None

	return {
		"imei": raw.get("imei"),
		"vehicle_name": raw.get("name"),
		"odometer": _float("odometer"),
		"engine": raw.get("engine"),
		"status": raw.get("status"),
		"dt_server": raw.get("dt_server"),
		"dt_tracker": raw.get("dt_tracker"),
		"lat": raw.get("lat"),
		"lng": raw.get("lng"),
		"altitude": raw.get("altitude"),
		"angle": raw.get("angle"),
		"speed": _float("speed"),
		"fuel_1": _float("fuel_1"),
		"fuel_2": _float("fuel_2"),
		"fuel_can_level_percent": _int("fuel_can_level_percent"),
		"fuel_can_level_value": _int("fuel_can_level_value"),
	}


def _upsert_mella_vehicle(parsed):
	imei = parsed["imei"]
	was_offline = frappe.db.get_value("Mella Vehicle", imei, "offline_alert_sent")

	if frappe.db.exists("Mella Vehicle", imei):
		doc = frappe.get_doc("Mella Vehicle", imei)
	else:
		doc = frappe.new_doc("Mella Vehicle")
		doc.imei = imei

	doc.vehicle_name = parsed["vehicle_name"] or doc.vehicle_name
	doc.last_seen = parsed["dt_server"] or now_datetime()
	doc.last_latitude = parsed["lat"]
	doc.last_longitude = parsed["lng"]
	doc.last_speed = parsed["speed"]
	doc.last_odometer = parsed["odometer"]
	doc.engine_status = parsed["engine"]
	doc.last_fuel_1 = parsed["fuel_1"]
	doc.last_fuel_2 = parsed["fuel_2"]
	doc.last_fuel_can_level_percent = parsed["fuel_can_level_percent"]
	doc.last_status_text = parsed["status"]

	# eager reset: fresh data arriving for a previously-stale vehicle clears the
	# offline flag immediately, rather than waiting for the nightly safety-net sweep.
	if was_offline:
		doc.offline_alert_sent = 0

	doc.save(ignore_permissions=True)
	_sync_erp_vehicle(doc)


def _sync_erp_vehicle(mella_doc):
	"""Keep the core ERPNext Vehicle list in sync with Mella: link an existing
	Vehicle by matching license_plate to Mella's vehicle name, or auto-create one
	if no match exists, then push forward last_odometer and the tracking-source
	custom fields either way."""
	vehicle_name = mella_doc.link_to_erp_vehicle
	if not vehicle_name and mella_doc.vehicle_name:
		vehicle_name = frappe.db.get_value("Vehicle", {"license_plate": mella_doc.vehicle_name}, "name")

	is_new = not (vehicle_name and frappe.db.exists("Vehicle", vehicle_name))
	if is_new:
		vehicle = frappe.new_doc("Vehicle")
		vehicle.license_plate = mella_doc.vehicle_name or mella_doc.imei
		vehicle.make = "Unknown"
		vehicle.model = "Unknown"
		vehicle.fuel_type = frappe.db.get_single_value("Fleet Settings", "default_fuel_type") or "Diesel"
		vehicle.uom = frappe.db.get_single_value("Fleet Settings", "default_vehicle_uom") or "Unit"
		# last_odometer can only be set here, at creation — ERPNext core marks it
		# set_only_once, so any later change must go through frappe.db.set_value()
		# (see below), never doc.save(), or it raises CannotChangeConstantError.
		vehicle.last_odometer = cint(mella_doc.last_odometer) or 0
		vehicle.fleet_manager_notes = (
			"Auto-registered from Mella sync. Make/model/fuel type are placeholders — please review."
		)
		vehicle.tracking_source = "Mella GPS"
		vehicle.mella_vehicle = mella_doc.name
		vehicle.insert(ignore_permissions=True)
	else:
		vehicle = frappe.get_doc("Vehicle", vehicle_name)
		vehicle.tracking_source = "Mella GPS"
		vehicle.mella_vehicle = mella_doc.name
		vehicle.save(ignore_permissions=True)

		if mella_doc.last_odometer and flt(mella_doc.last_odometer) > flt(vehicle.last_odometer or 0):
			frappe.db.set_value(
				"Vehicle", vehicle.name, "last_odometer", cint(mella_doc.last_odometer), update_modified=False
			)

	if mella_doc.link_to_erp_vehicle != vehicle.name:
		mella_doc.db_set("link_to_erp_vehicle", vehicle.name, update_modified=False)

	if is_new:
		frappe.get_doc(
			{
				"doctype": "Fleet Alert",
				"alert_type": "Vehicle Auto-Registered",
				"severity": "Low",
				"vehicle": vehicle.name,
				"mella_vehicle": mella_doc.name,
				"message": (
					f"Vehicle {vehicle.name} was auto-created from Mella sync (no existing Vehicle "
					f"matched license plate '{mella_doc.vehicle_name}'). Make/model/fuel type are "
					f"placeholders — please review and update."
				),
			}
		).insert(ignore_permissions=True)


def _insert_gps_log_row(parsed):
	imei = parsed["imei"]
	timestamp = parsed["dt_server"]
	if not timestamp:
		return

	last_logged = frappe.db.get_value(
		"Mella GPS Log", {"imei": imei}, "timestamp", order_by="timestamp desc"
	)
	if last_logged and get_datetime(timestamp) <= get_datetime(last_logged):
		return

	frappe.get_doc(
		{
			"doctype": "Mella GPS Log",
			"imei": imei,
			"timestamp": timestamp,
			"dt_tracker": parsed["dt_tracker"],
			"lat": parsed["lat"],
			"lng": parsed["lng"],
			"altitude": parsed["altitude"],
			"angle": parsed["angle"],
			"speed": parsed["speed"],
			"odometer": parsed["odometer"],
			"engine": parsed["engine"],
			"fuel_1": parsed["fuel_1"],
			"fuel_2": parsed["fuel_2"],
			"fuel_can_level_percent": parsed["fuel_can_level_percent"],
			"fuel_can_level_value": parsed["fuel_can_level_value"],
		}
	).insert(ignore_permissions=True)


def _send_failure_alert(settings, error):
	frappe.sendmail(
		recipients=[settings.offline_alert_email],
		subject="Mella GPS sync failing",
		message=f"Mella API sync has failed 3 times in a row. Last error: {error}",
	)
	frappe.get_doc(
		{
			"doctype": "Fleet Alert",
			"alert_type": "Mella Sync Failure",
			"severity": "High",
			"message": f"Mella API sync failed 3 consecutive times. Last error: {error}",
		}
	).insert(ignore_permissions=True)
