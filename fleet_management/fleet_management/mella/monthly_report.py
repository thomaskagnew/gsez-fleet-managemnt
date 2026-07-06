# Copyright (c) 2026, kanenus and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import add_days, flt, get_first_day, get_last_day, getdate, now_datetime
from frappe.utils.pdf import get_pdf


def run():
	"""Scheduled for the 1st of each month at 01:00, reporting on the previous month."""
	today = getdate()
	last_month_day = add_days(get_first_day(today), -1)
	month_start = get_first_day(last_month_day)
	month_end = get_last_day(last_month_day)

	settings = frappe.get_single("Mella Settings")
	report_log = frappe.new_doc("Mella Report Log")
	report_log.report_month = month_start
	report_log.generated_on = now_datetime()
	report_log.email_recipients = settings.email_recipients

	try:
		context = _build_context(month_start, month_end)
		html = frappe.render_template("templates/mella_monthly_report.html", context)
		pdf_content = get_pdf(html)

		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"mella-fleet-report-{month_start}.pdf",
				"content": pdf_content,
				"is_private": 1,
			}
		)
		file_doc.save(ignore_permissions=True)
		report_log.pdf_file = file_doc.file_url

		recipients = [r.strip() for r in (settings.email_recipients or "").replace("\n", ",").split(",") if r.strip()]
		if recipients:
			frappe.sendmail(
				recipients=recipients,
				subject=f"Fleet Report - {month_start.strftime('%B %Y')}",
				message="Please find attached the monthly Mella fleet report.",
				attachments=[{"fname": file_doc.file_name, "fcontent": pdf_content}],
			)
			report_log.email_sent = 1
	except Exception:
		report_log.email_sent = 0
		report_log.error_message = frappe.get_traceback()
		frappe.log_error(title="Mella monthly report generation failed")

	report_log.insert(ignore_permissions=True)
	frappe.db.commit()


def _build_context(month_start, month_end):
	vehicles = frappe.get_all("Mella Vehicle", fields=["name", "vehicle_name"])
	fleet_summary = []
	stop_details = []
	offline_assets = []

	settings = frappe.get_single("Mella Settings")
	offline_hours_threshold = settings.offline_hours_threshold or 24

	for vehicle in vehicles:
		logs = frappe.get_all(
			"Mella GPS Log",
			filters={"imei": vehicle.name, "timestamp": ["between", [month_start, month_end]]},
			fields=["timestamp", "speed", "engine", "odometer", "fuel_1"],
			order_by="timestamp asc",
		)

		distance_km = 0
		avg_speed = 0
		idle_hours = 0
		fuel_consumed = 0
		last_odometer = None
		offline_days = 0

		if logs:
			odometers = [flt(l.odometer) for l in logs if l.odometer]
			fuels = [flt(l.fuel_1) for l in logs if l.fuel_1 is not None]
			speeds = [flt(l.speed) for l in logs if l.speed is not None]

			if odometers:
				distance_km = max(odometers) - min(odometers)
				last_odometer = odometers[-1]
			if fuels:
				fuel_consumed = max(fuels) - min(fuels)
			if speeds:
				avg_speed = sum(speeds) / len(speeds)

			idle_samples = sum(1 for l in logs if flt(l.speed) == 0 and l.engine == "on")
			interval_minutes = flt(settings.sync_interval_minutes or 3)
			idle_hours = idle_samples * interval_minutes / 60

			days_with_data = {getdate(l.timestamp) for l in logs}
			total_days = (month_end - month_start).days + 1
			offline_days = total_days - len(days_with_data)

		stop_count = frappe.db.count(
			"Mella Stop",
			filters={"imei": vehicle.name, "start_time": ["between", [month_start, month_end]]},
		)

		fleet_summary.append(
			{
				"vehicle_name": vehicle.vehicle_name or vehicle.name,
				"distance_km": round(distance_km, 1),
				"avg_speed": round(avg_speed, 1),
				"idle_hours": round(idle_hours, 1),
				"stop_count": stop_count,
				"fuel_consumed": round(fuel_consumed, 1),
				"last_odometer": last_odometer,
				"offline_days": offline_days,
			}
		)

		stops = frappe.get_all(
			"Mella Stop",
			filters={"imei": vehicle.name, "start_time": ["between", [month_start, month_end]]},
			fields=["start_time", "end_time", "duration_minutes", "average_latitude", "average_longitude"],
		)
		for stop in stops:
			stop_details.append({"vehicle_name": vehicle.vehicle_name or vehicle.name, **stop})

		if vehicle.name:
			last_seen = frappe.db.get_value("Mella Vehicle", vehicle.name, "last_seen")
			if last_seen and (now_datetime() - frappe.utils.get_datetime(last_seen)).total_seconds() / 3600 > offline_hours_threshold:
				offline_assets.append({"vehicle_name": vehicle.vehicle_name or vehicle.name, "last_seen": last_seen})

	return {
		"month_label": month_start.strftime("%B %Y"),
		"generated_on": now_datetime(),
		"fleet_summary": fleet_summary,
		"stop_details": stop_details,
		"offline_assets": offline_assets,
	}
