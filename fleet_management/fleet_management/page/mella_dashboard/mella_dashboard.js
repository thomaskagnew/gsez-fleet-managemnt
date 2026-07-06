const MELLA_DASHBOARD_URL = "https://mellatech.et/et/";

frappe.pages["mella-dashboard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: "Mella Dashboard",
		single_column: true,
	});

	window.open(MELLA_DASHBOARD_URL, "_blank");

	$(`
		<div style="padding: 24px; text-align: center;">
			<p>${__("Opening the Mella Dashboard in a new tab...")}</p>
			<a href="${MELLA_DASHBOARD_URL}" target="_blank" class="btn btn-primary btn-sm">
				${__("Click here if it didn't open")}
			</a>
		</div>
	`).appendTo(page.main);
};
