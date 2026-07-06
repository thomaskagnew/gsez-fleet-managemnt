# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import get_datetime


def _request_window(vehicle_request):
	"""Return the (start, end) datetime window a Vehicle Request wants a vehicle for."""
	start_time = vehicle_request.expected_start_time or "00:00:00"
	end_time = vehicle_request.expected_end_time or "23:59:59"
	start = get_datetime(f"{vehicle_request.trip_date} {start_time}")
	end = get_datetime(f"{vehicle_request.trip_date} {end_time}")
	return start, end


def _vehicle_has_conflict(vehicle, start, end):
	"""True if `vehicle` already has a Planned/In Progress Fleet Trip overlapping [start, end]."""
	overlapping = frappe.get_all(
		"Fleet Trip",
		filters=[
			["vehicle", "=", vehicle],
			["status", "in", ["Planned", "In Progress"]],
			["start_datetime", "<", end],
			["end_datetime", ">", start],
		],
		limit_page_length=1,
	)
	return bool(overlapping)


@frappe.whitelist()
def get_available_vehicles(trip_date, expected_start_time=None, expected_end_time=None):
	"""Vehicles NOT already booked in an overlapping Fleet Trip for the requested window.

	This is a pragmatic availability filter, not a usage-pattern optimization model.
	"""
	start_time = expected_start_time or "00:00:00"
	end_time = expected_end_time or "23:59:59"
	start = get_datetime(f"{trip_date} {start_time}")
	end = get_datetime(f"{trip_date} {end_time}")

	all_vehicles = frappe.get_all("Vehicle", fields=["name", "license_plate", "make", "model"])
	return [v for v in all_vehicles if not _vehicle_has_conflict(v.name, start, end)]


@frappe.whitelist()
def assign(vehicle_request, vehicle, driver):
	"""Assign a vehicle+driver to an approved Vehicle Request, creating a Fleet Trip.

	Rejects the assignment if the vehicle already has an overlapping Fleet Trip.
	"""
	doc = frappe.get_doc("Vehicle Request", vehicle_request)
	if doc.status != "Approved":
		frappe.throw("Vehicle Request must be Approved before a vehicle can be assigned.")

	start, end = _request_window(doc)
	if _vehicle_has_conflict(vehicle, start, end):
		frappe.throw(f"Vehicle {vehicle} is already booked for an overlapping trip window.")

	trip = frappe.get_doc(
		{
			"doctype": "Fleet Trip",
			"vehicle_request": doc.name,
			"vehicle": vehicle,
			"driver": driver,
			"department": doc.department,
			"purpose": doc.purpose,
			"start_datetime": start,
			"end_datetime": end,
			"destination": doc.destination,
			"status": "Planned",
		}
	)
	trip.insert(ignore_permissions=True)

	doc.db_set("assigned_vehicle", vehicle, update_modified=False)
	doc.db_set("assigned_driver", driver, update_modified=False)
	doc.db_set("fleet_trip", trip.name, update_modified=False)
	doc.db_set("status", "Assigned", update_modified=False)

	return trip.name
