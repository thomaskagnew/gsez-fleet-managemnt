# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import add_to_date, flt, get_datetime, now_datetime

CHUNK_SIZE = 500


def run(lookback_hours=48):
	settings = frappe.get_single("Mella Settings")
	threshold_minutes = settings.stop_threshold_minutes or 20
	since = add_to_date(now_datetime(), hours=-lookback_hours)

	vehicles = frappe.get_all("Mella Vehicle", pluck="name")
	for imei in vehicles:
		_process_vehicle(imei, since, threshold_minutes)


def _process_vehicle(imei, since, threshold_minutes):
	rows = frappe.get_all(
		"Mella GPS Log",
		filters={"imei": imei, "timestamp": [">=", since]},
		fields=["name", "timestamp", "speed", "lat", "lng"],
		order_by="timestamp asc",
	)

	window = None
	for row in rows:
		if flt(row.speed) == 0:
			if window is None:
				window = {"start": row.timestamp, "end": row.timestamp, "rows": [row]}
			else:
				window["end"] = row.timestamp
				window["rows"].append(row)
		else:
			if window is not None:
				_flush(imei, window, threshold_minutes)
				window = None
	if window is not None:
		_flush(imei, window, threshold_minutes)


def _flush(imei, window, threshold_minutes):
	start = get_datetime(window["start"])
	end = get_datetime(window["end"])
	duration_minutes = int((end - start).total_seconds() / 60)
	if duration_minutes < threshold_minutes:
		return

	lats = [flt(r.lat) for r in window["rows"] if r.lat]
	lngs = [flt(r.lng) for r in window["rows"] if r.lng]
	avg_lat = sum(lats) / len(lats) if lats else None
	avg_lng = sum(lngs) / len(lngs) if lngs else None

	stop_name = _upsert_stop(imei, start, end, duration_minutes, avg_lat, avg_lng)
	_mark_source_rows(window["rows"], duration_minutes)
	return stop_name


def _upsert_stop(imei, start, end, duration_minutes, avg_lat, avg_lng):
	existing = frappe.get_all(
		"Mella Stop",
		filters=[
			["imei", "=", imei],
			["start_time", "<=", end],
			["end_time", ">=", start],
		],
		fields=["name", "start_time", "end_time"],
		limit_page_length=1,
	)

	if existing:
		row = existing[0]
		new_start = min(get_datetime(row.start_time), start)
		new_end = max(get_datetime(row.end_time), end)
		new_duration = int((new_end - new_start).total_seconds() / 60)
		frappe.db.set_value(
			"Mella Stop",
			row.name,
			{
				"start_time": new_start,
				"end_time": new_end,
				"duration_minutes": new_duration,
				"average_latitude": avg_lat,
				"average_longitude": avg_lng,
			},
			update_modified=False,
		)
		return row.name

	doc = frappe.get_doc(
		{
			"doctype": "Mella Stop",
			"imei": imei,
			"start_time": start,
			"end_time": end,
			"duration_minutes": duration_minutes,
			"average_latitude": avg_lat,
			"average_longitude": avg_lng,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def _mark_source_rows(rows, duration_minutes):
	names = [r.name for r in rows]
	for i in range(0, len(names), CHUNK_SIZE):
		chunk = names[i : i + CHUNK_SIZE]
		placeholders = ", ".join(["%s"] * len(chunk))
		frappe.db.sql(
			f"""UPDATE `tabMella GPS Log`
				SET is_stop = 1, stop_duration_minutes = %s
				WHERE name IN ({placeholders})""",
			[duration_minutes, *chunk],
		)
	frappe.db.commit()
