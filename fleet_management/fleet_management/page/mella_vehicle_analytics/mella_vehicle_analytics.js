frappe.pages["mella-vehicle-analytics"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: "Mella Vehicle Analytics",
		single_column: true,
	});

	new MellaVehicleAnalytics(page);
};

class MellaVehicleAnalytics {
	constructor(page) {
		this.page = page;
		this.make_controls();
		this.make_layout();
	}

	make_controls() {
		this.vehicle_field = this.page.add_field({
			fieldname: "imei",
			fieldtype: "Link",
			options: "Mella Vehicle",
			label: __("Vehicle"),
			change: () => this.refresh(),
		});

		const today = frappe.datetime.get_today();
		this.from_field = this.page.add_field({
			fieldname: "from_date",
			fieldtype: "Date",
			label: __("From Date"),
			default: frappe.datetime.add_days(today, -7),
			change: () => this.refresh(),
		});

		this.to_field = this.page.add_field({
			fieldname: "to_date",
			fieldtype: "Date",
			label: __("To Date"),
			default: today,
			change: () => this.refresh(),
		});
	}

	make_layout() {
		this.$body = $(`
			<div class="mella-analytics">
				<div class="row mella-kpi-row" style="margin: 16px 0;">
					<div class="col-sm-3"><div class="mella-kpi-tile"><h4>${__("Average Speed")}</h4><div class="kpi-avg-speed">-</div></div></div>
					<div class="col-sm-3"><div class="mella-kpi-tile"><h4>${__("Max Speed")}</h4><div class="kpi-max-speed">-</div></div></div>
					<div class="col-sm-3"><div class="mella-kpi-tile"><h4>${__("Total Distance (km)")}</h4><div class="kpi-distance">-</div></div></div>
					<div class="col-sm-3"><div class="mella-kpi-tile"><h4>${__("Idle Hours")}</h4><div class="kpi-idle">-</div></div></div>
				</div>
				<div class="mella-chart"></div>
			</div>
		`).appendTo(this.page.main);
	}

	refresh() {
		const imei = this.vehicle_field.get_value();
		const from_date = this.from_field.get_value();
		const to_date = this.to_field.get_value();
		if (!imei || !from_date || !to_date) return;

		frappe.call({
			method: "fleet_management.fleet_management.mella.analytics.get_vehicle_kpis",
			args: { imei, from_date, to_date },
			callback: (r) => this.render_kpis(r.message || {}),
		});

		frappe.call({
			method: "fleet_management.fleet_management.mella.analytics.get_vehicle_speed_series",
			args: { imei, from_date, to_date },
			callback: (r) => this.render_chart(r.message || []),
		});
	}

	render_kpis(kpis) {
		this.$body.find(".kpi-avg-speed").text((kpis.avg_speed || 0).toFixed(1) + " km/h");
		this.$body.find(".kpi-max-speed").text((kpis.max_speed || 0).toFixed(1) + " km/h");
		this.$body.find(".kpi-distance").text((kpis.total_distance_km || 0).toFixed(1));
		this.$body.find(".kpi-idle").text((kpis.idle_hours || 0).toFixed(1));
	}

	render_chart(series) {
		const container = this.$body.find(".mella-chart").get(0);
		container.innerHTML = "";
		if (!series.length) return;

		new frappe.Chart(container, {
			title: __("Speed Over Time"),
			data: {
				labels: series.map((s) => s.hour),
				datasets: [
					{ name: __("Avg Speed"), values: series.map((s) => s.avg_speed) },
					{ name: __("Max Speed"), values: series.map((s) => s.max_speed) },
				],
			},
			type: "line",
			height: 300,
			colors: ["#2e7d32", "#f39c12"],
		});
	}
}
