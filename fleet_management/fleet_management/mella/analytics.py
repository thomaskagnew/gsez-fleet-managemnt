# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import flt

MAX_TRACK_POINTS = 2000
MAX_TRACK_DAYS = 7


@frappe.whitelist()
def get_vehicle_speed_series(imei, from_date, to_date):
	"""Hourly-bucketed avg/max speed, computed in SQL so a month of data returns
	~720 rows instead of ~14,000 raw rows (meets the <3s load requirement)."""
	return frappe.db.sql(
		"""
		SELECT
			DATE_FORMAT(timestamp, '%%Y-%%m-%%d %%H:00:00') AS hour,
			AVG(speed) AS avg_speed,
			MAX(speed) AS max_speed
		FROM `tabMella GPS Log`
		WHERE imei=%(imei)s AND timestamp BETWEEN %(from_date)s AND %(to_date)s
		GROUP BY hour
		ORDER BY hour
		""",
		{"imei": imei, "from_date": from_date, "to_date": to_date},
		as_dict=True,
	)


@frappe.whitelist()
def get_vehicle_kpis(imei, from_date, to_date):
	row = frappe.db.sql(
		"""
		SELECT
			AVG(speed) AS avg_speed,
			MAX(speed) AS max_speed,
			MAX(odometer) - MIN(odometer) AS total_distance_km,
			SUM(CASE WHEN speed = 0 AND engine = 'on' THEN 1 ELSE 0 END) AS idle_samples,
			COUNT(*) AS total_samples
		FROM `tabMella GPS Log`
		WHERE imei=%(imei)s AND timestamp BETWEEN %(from_date)s AND %(to_date)s
		""",
		{"imei": imei, "from_date": from_date, "to_date": to_date},
		as_dict=True,
	)
	if not row or not row[0].total_samples:
		return {"avg_speed": 0, "max_speed": 0, "total_distance_km": 0, "idle_hours": 0}

	r = row[0]
	# Idle hours approximated from the sampling interval (Mella Settings.sync_interval_minutes)
	# times the count of idle samples.
	interval_minutes = flt(frappe.db.get_single_value("Mella Settings", "sync_interval_minutes") or 3)
	idle_hours = flt(r.idle_samples) * interval_minutes / 60

	return {
		"avg_speed": flt(r.avg_speed),
		"max_speed": flt(r.max_speed),
		"total_distance_km": flt(r.total_distance_km),
		"idle_hours": idle_hours,
	}


def _latest_gps_log_angles():
	"""One imei -> angle lookup for the most recent GPS Log row per vehicle,
	used to orient map markers by heading (matches Mella's own dashboard)."""
	rows = frappe.db.sql(
		"""
		SELECT g.imei, g.angle
		FROM `tabMella GPS Log` g
		INNER JOIN (
			SELECT imei, MAX(timestamp) AS max_ts FROM `tabMella GPS Log` GROUP BY imei
		) latest ON g.imei = latest.imei AND g.timestamp = latest.max_ts
		""",
		as_dict=True,
	)
	return {r.imei: r.angle for r in rows}


@frappe.whitelist()
def get_unified_fleet_status():
	"""Merge core Vehicle rows (Kanenus-hardware, tagged via tracking_source) and
	Mella Vehicle rows into one normalized list for the map/sidebar."""
	result = []

	vehicles = frappe.get_all(
		"Vehicle",
		fields=["name", "license_plate", "tracking_source", "mella_vehicle"],
	)
	for v in vehicles:
		if v.mella_vehicle:
			# already represented, with full live telemetry, by its linked Mella
			# Vehicle entry below — showing both would duplicate the same physical
			# vehicle and the Vehicle-side "name" (license plate) isn't a valid
			# Mella Vehicle identifier for the details drawer to look up.
			continue
		result.append(
			{
				"name": v.name,
				"label": v.license_plate or v.name,
				"source": v.tracking_source or "None",
				"lat": None,
				"lng": None,
				"speed": None,
				"angle": None,
				"engine_status": None,
				"status_text": None,
				"last_seen": None,
			}
		)

	angles = _latest_gps_log_angles()
	# Raw SQL, not frappe.get_all(fields=[...]): the "last_seen" fieldname is
	# silently dropped by DatabaseQuery's field-list handling for reasons not
	# worth chasing further here — frappe.get_doc()/SELECT * are unaffected.
	mella_vehicles = frappe.db.sql(
		"""
		SELECT name, vehicle_name, last_latitude, last_longitude, last_speed,
			engine_status, last_status_text, last_seen
		FROM `tabMella Vehicle`
		""",
		as_dict=True,
	)
	for mv in mella_vehicles:
		result.append(
			{
				"name": mv.name,
				"label": mv.vehicle_name or mv.name,
				"source": "Mella GPS",
				"lat": mv.last_latitude,
				"lng": mv.last_longitude,
				"speed": mv.last_speed,
				"angle": angles.get(mv.name),
				"engine_status": mv.engine_status,
				"status_text": mv.last_status_text,
				"last_seen": mv.last_seen,
			}
		)

	return result


@frappe.whitelist()
def get_vehicle_detail(imei):
	"""Rich single-vehicle snapshot for the details drawer: Mella Vehicle's last-known
	fields merged with the most recent GPS Log row (for altitude/angle/device timestamp,
	which aren't stored on Mella Vehicle itself)."""
	vehicle = frappe.get_doc("Mella Vehicle", imei)
	latest_log = frappe.get_all(
		"Mella GPS Log",
		filters={"imei": imei},
		fields=["altitude", "angle", "dt_tracker", "timestamp"],
		order_by="timestamp desc",
		limit_page_length=1,
	)
	log = latest_log[0] if latest_log else {}

	return {
		"imei": vehicle.name,
		"vehicle_name": vehicle.vehicle_name,
		"engine_status": vehicle.engine_status,
		"status_text": vehicle.last_status_text,
		"speed": vehicle.last_speed,
		"odometer": vehicle.last_odometer,
		"fuel_1": vehicle.last_fuel_1,
		"fuel_2": vehicle.last_fuel_2,
		"fuel_can_level_percent": vehicle.last_fuel_can_level_percent,
		"lat": vehicle.last_latitude,
		"lng": vehicle.last_longitude,
		"last_seen": vehicle.last_seen,
		"altitude": log.get("altitude"),
		"angle": log.get("angle"),
		"dt_tracker": log.get("dt_tracker"),
		"dt_server": log.get("timestamp"),
	}


@frappe.whitelist()
def get_vehicle_track(imei, from_datetime, to_datetime):
	"""Ordered {timestamp, lat, lng, speed} points for route/trip playback.
	Downsampled server-side so a long window doesn't ship tens of thousands of
	points to the browser."""
	total = frappe.db.count(
		"Mella GPS Log",
		filters={"imei": imei, "timestamp": ["between", [from_datetime, to_datetime]]},
	)
	if not total:
		return []

	step = max(1, total // MAX_TRACK_POINTS)
	rows = frappe.db.sql(
		"""
		SELECT timestamp, lat, lng, speed
		FROM `tabMella GPS Log`
		WHERE imei=%(imei)s AND timestamp BETWEEN %(from_datetime)s AND %(to_datetime)s
		ORDER BY timestamp ASC
		""",
		{"imei": imei, "from_datetime": from_datetime, "to_datetime": to_datetime},
		as_dict=True,
	)
	return rows[::step]
