// Copyright (c) 2026, kanenus and contributors
// For license information, please see license.txt

frappe.ui.form.on("Vehicle Request", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;

		const can_manage = frappe.user.has_role("Fleet Manager") || frappe.user.has_role("System Manager");
		if (!can_manage) return;

		if (frm.doc.status === "Pending Approval") {
			frm.add_custom_button(__("Approve"), () => {
				frm.call("approve").then(() => frm.reload_doc());
			});
			frm.add_custom_button(__("Reject"), () => {
				frappe.prompt(
					{ fieldname: "reason", fieldtype: "Small Text", label: __("Rejection Reason") },
					(values) => {
						frm.call("reject", { reason: values.reason }).then(() => frm.reload_doc());
					},
					__("Reject Vehicle Request")
				);
			});
		}

		if (frm.doc.status === "Approved") {
			frm.add_custom_button(__("Assign Vehicle"), () => {
				frappe.call({
					method: "fleet_management.fleet_management.dispatch.get_available_vehicles",
					args: {
						trip_date: frm.doc.trip_date,
						expected_start_time: frm.doc.expected_start_time,
						expected_end_time: frm.doc.expected_end_time,
					},
					callback: (r) => {
						const vehicles = (r.message || []).map((v) => v.name);
						const dialog = new frappe.ui.Dialog({
							title: __("Assign Vehicle"),
							fields: [
								{
									fieldname: "vehicle",
									fieldtype: "Select",
									label: __("Available Vehicle"),
									options: vehicles,
									reqd: 1,
								},
								{
									fieldname: "driver",
									fieldtype: "Link",
									label: __("Driver"),
									options: "Employee",
									reqd: 1,
								},
							],
							primary_action_label: __("Assign"),
							primary_action: (values) => {
								frappe.call({
									method: "fleet_management.fleet_management.dispatch.assign",
									args: {
										vehicle_request: frm.doc.name,
										vehicle: values.vehicle,
										driver: values.driver,
									},
									callback: () => {
										dialog.hide();
										frm.reload_doc();
									},
								});
							},
						});
						dialog.show();
					},
				});
			});
		}
	},
});
