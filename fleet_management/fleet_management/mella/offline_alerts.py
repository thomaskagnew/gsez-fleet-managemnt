# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import add_to_date, now_datetime


def run():
	"""Nightly safety-net sweep. The eager reset/first-alert-detection also happens
	in real time inside connector.py's upsert path; this job exists in case that
	path is ever skipped."""
	settings = frappe.get_single("Mella Settings")
	threshold_hours = settings.offline_hours_threshold or 24
	cutoff = add_to_date(now_datetime(), hours=-threshold_hours)

	stale = frappe.get_all(
		"Mella Vehicle",
		filters={"last_seen": ["<", cutoff], "offline_alert_sent": 0},
		fields=["name", "vehicle_name", "last_seen", "last_latitude", "last_longitude", "last_odometer", "last_status_text"],
	)
	for vehicle in stale:
		_send_offline_alert(settings, vehicle)
		frappe.db.set_value("Mella Vehicle", vehicle.name, "offline_alert_sent", 1, update_modified=False)

	frappe.db.commit()


def _send_offline_alert(settings, vehicle):
	label = vehicle.vehicle_name or vehicle.name
	frappe.sendmail(
		recipients=[settings.offline_alert_email],
		subject=f"Offline Vehicle Alert - {label}",
		message=(
			f"Vehicle {label} (IMEI {vehicle.name}) has not reported in since {vehicle.last_seen}.<br>"
			f"Last known location: {vehicle.last_latitude}, {vehicle.last_longitude}<br>"
			f"Last odometer: {vehicle.last_odometer}<br>"
			f"Last status: {vehicle.last_status_text}"
		),
	)
	frappe.get_doc(
		{
			"doctype": "Fleet Alert",
			"alert_type": "Mella Offline Asset",
			"severity": "Medium",
			"mella_vehicle": vehicle.name,
			"message": f"{label} offline since {vehicle.last_seen}.",
		}
	).insert(ignore_permissions=True)
