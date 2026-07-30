app_name = "fleet_management"
app_title = "Fleet Management"
app_publisher = "kanenus"
app_description = "Fleet Management and Mella GPS Integration Module"
app_email = "info@kanenustechnologies.com"
app_license = "mit"

required_apps = ["erpnext"]

# include js in page
page_js = {"unified-fleet-view": "public/js/mella_map_markers.js"}

# Fixtures
# --------
# Custom Fields/DocPerm extending core Vehicle non-invasively (never editing
# ERPNext's own vehicle.json), plus the Fleet Manager role.
fixtures = [
	{"doctype": "Role", "filters": [["name", "=", "Fleet Manager"]]},
	{
		"doctype": "Custom Field",
		"filters": [
			["dt", "=", "Vehicle"],
			["fieldname", "in", ["tracking_source", "mella_vehicle", "department", "fleet_manager_notes"]],
		],
	},
	{"doctype": "Custom DocPerm", "filters": [["parent", "=", "Vehicle"], ["role", "=", "Fleet Manager"]]},
]

# Scheduled Tasks
# ---------------

scheduler_events = {
	"cron": {
		"* * * * *": ["fleet_management.fleet_management.mella.connector.sync"],
		"0 2 * * *": ["fleet_management.fleet_management.mella.stop_detection.run"],
		# "0 6 * * *": ["fleet_management.fleet_management.mella.offline_alerts.run"],
		"0 1 1 * *": ["fleet_management.fleet_management.mella.monthly_report.run"],
	},
	"daily": [
		"fleet_management.fleet_management.mella.retention.run",
		"fleet_management.fleet_management.fleet_alerts.check_maintenance_due",
	],
}

# Migration
# ---------
# Compound indexes (Mella GPS Log, Mella Stop, Fleet Fuel Log) aren't expressible
# as a first-class DocType JSON property in Frappe v15; add_index() is idempotent
# so this is safe to re-run on every migrate.
after_migrate = ["fleet_management.fleet_management.setup.ensure_indexes"]
