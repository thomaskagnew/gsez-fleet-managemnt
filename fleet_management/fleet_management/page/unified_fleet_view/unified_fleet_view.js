frappe.pages["unified-fleet-view"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: "Unified Fleet View",
		single_column: true,
	});

	new UnifiedFleetView(page, wrapper);
};

const REFRESH_INTERVAL_MS = 60000;

class UnifiedFleetView {
	constructor(page, wrapper) {
		this.page = page;
		this.markers = {};
		this.vehicles = [];
		this.hidden = new Set();
		this.selected = null;
		this.track_layer = null;
		this.track_points = [];
		this.scrub_marker = null;

		frappe.require(
			["/assets/frappe/js/lib/leaflet/leaflet.css", "/assets/frappe/js/lib/leaflet/leaflet.js"],
			() => this.setup()
		);

		$(wrapper).on("hide", () => this.stop_auto_refresh());
	}

	setup() {
		this.make_layout();
		this.make_map();
		this.refresh();
		this.start_auto_refresh();
	}

	make_layout() {
		this.$body = $(`
			<div class="ufv-container" style="display:flex; height: 560px; border: 1px solid var(--border-color); border-radius: var(--border-radius);">
				<div class="ufv-sidebar" style="width: 300px; border-right: 1px solid var(--border-color); display:flex; flex-direction:column;">
					<div style="padding: 8px;">
						<input type="text" class="form-control input-sm ufv-search" placeholder="${__("Search vehicles...")}">
					</div>
					<div class="ufv-list" style="flex:1; overflow-y:auto;"></div>
				</div>
				<div class="ufv-main" style="flex:1; display:flex; flex-direction:column; min-width:0;">
					<div class="ufv-map" style="flex:1;"></div>
					<div class="ufv-details" style="display:none; border-top: 1px solid var(--border-color); padding: 12px; max-height: 260px; overflow-y:auto;"></div>
				</div>
			</div>
		`).appendTo(this.page.main);

		this.$body.find(".ufv-search").on("input", (e) => this.render_list(e.target.value));
	}

	make_map() {
		this.map = L.map(this.$body.find(".ufv-map").get(0)).setView([9.03, 38.74], 7);
		L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
			attribution: "&copy; OpenStreetMap contributors",
		}).addTo(this.map);
	}

	start_auto_refresh() {
		this.refresh_timer = setInterval(() => this.refresh(), REFRESH_INTERVAL_MS);
	}

	stop_auto_refresh() {
		if (this.refresh_timer) clearInterval(this.refresh_timer);
	}

	refresh() {
		frappe.call({
			method: "fleet_management.fleet_management.mella.analytics.get_unified_fleet_status",
			callback: (r) => {
				this.vehicles = r.message || [];
				this.render_list();
				this.render_markers();
				if (this.selected) this.load_details(this.selected);
			},
		});
	}

	render_list(filter) {
		const $list = this.$body.find(".ufv-list").empty();
		const term = (filter || "").toLowerCase();

		this.vehicles
			.filter((v) => v.label.toLowerCase().includes(term))
			.forEach((v) => {
				const color = fleet_management.get_marker_color(v);
				const checked = this.hidden.has(v.name) ? "" : "checked";
				const badge_class = v.source === "Mella GPS" ? "badge-success" : "badge-secondary";
				const $row = $(`
					<div class="ufv-row" data-name="${v.name}" style="display:flex; align-items:center; gap:8px; padding:6px 8px; cursor:pointer; border-bottom:1px solid var(--border-color);">
						<input type="checkbox" class="ufv-visibility" ${checked}>
						<span style="display:inline-block; width:10px; height:10px; border-radius:50%; background:${color}; flex-shrink:0;"></span>
						<div style="min-width:0; flex:1;">
							<div style="font-weight:500; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
								${frappe.utils.escape_html(v.label)}
								<span class="badge ${badge_class}" style="font-size:10px;">${v.source}</span>
							</div>
							<div class="text-muted" style="font-size:11px;">
								${v.last_seen ? frappe.datetime.comment_when(v.last_seen) : __("No data")}
								${v.speed != null ? " · " + v.speed + " kph" : ""}
							</div>
						</div>
					</div>
				`);

				if (v.name === this.selected) {
					$row.css("background", "var(--bg-light-gray)");
				}

				$row.find(".ufv-visibility").on("click", (e) => {
					e.stopPropagation();
					if (e.target.checked) this.hidden.delete(v.name);
					else this.hidden.add(v.name);
					this.render_markers();
				});

				$row.on("click", () => this.select_vehicle(v));

				$list.append($row);
			});
	}

	render_markers() {
		Object.values(this.markers).forEach((m) => this.map.removeLayer(m));
		this.markers = {};

		this.vehicles
			.filter((v) => v.lat && v.lng && !this.hidden.has(v.name))
			.forEach((v) => {
				const marker = L.marker([parseFloat(v.lat), parseFloat(v.lng)], {
					icon: fleet_management.get_marker_icon(v, L),
				})
					.addTo(this.map)
					.on("click", () => this.select_vehicle(v));
				marker.bindTooltip(`${frappe.utils.escape_html(v.label)} (${v.speed || 0} kph)`);
				this.markers[v.name] = marker;
			});
	}

	select_vehicle(vehicle) {
		this.selected = vehicle.name;
		this.render_list(this.$body.find(".ufv-search").val());

		if (vehicle.lat && vehicle.lng) {
			this.map.panTo([parseFloat(vehicle.lat), parseFloat(vehicle.lng)]);
		}

		if (vehicle.source === "Mella GPS") {
			this.load_details(vehicle.name);
		} else {
			this.render_kanenus_placeholder(vehicle);
		}
	}

	render_kanenus_placeholder(vehicle) {
		const $details = this.$body.find(".ufv-details").show();
		$details.html(`
			<h5>${frappe.utils.escape_html(vehicle.label)} <span class="badge badge-secondary">${vehicle.source}</span></h5>
			<p class="text-muted">${__("No live telemetry available — this vehicle is not yet connected to a GPS data source.")}</p>
		`);
	}

	load_details(imei) {
		frappe.call({
			method: "fleet_management.fleet_management.mella.analytics.get_vehicle_detail",
			args: { imei },
			callback: (r) => this.render_details(r.message),
		});
	}

	render_details(d) {
		if (!d) return;
		const $details = this.$body.find(".ufv-details").show();

		const field = (label, value) => `
			<div class="col-sm-3" style="margin-bottom:8px;">
				<div class="text-muted" style="font-size:11px;">${label}</div>
				<div>${value != null && value !== "" ? value : "-"}</div>
			</div>
		`;

		$details.html(`
			<h5>${frappe.utils.escape_html(d.vehicle_name || d.imei)} <span class="badge badge-success">Mella GPS</span></h5>
			<div class="row">
				${field(__("Status"), d.status_text)}
				${field(__("Speed"), d.speed != null ? d.speed + " kph" : null)}
				${field(__("Odometer"), d.odometer != null ? d.odometer + " km" : null)}
				${field(__("Altitude"), d.altitude != null ? d.altitude + " m" : null)}
				${field(__("Angle"), d.angle != null ? d.angle + "°" : null)}
				${field(__("Fuel 1"), d.fuel_1)}
				${field(__("Fuel 2"), d.fuel_2)}
				${field(__("Fuel Can Level"), d.fuel_can_level_percent != null ? d.fuel_can_level_percent + "%" : null)}
				${field(__("Position"), d.lat && d.lng ? `${d.lat}, ${d.lng}` : null)}
				${field(__("Time (Tracker)"), d.dt_tracker)}
				${field(__("Time (Server)"), d.dt_server)}
				${field(__("Engine"), d.engine_status)}
			</div>
			<div class="ufv-playback" style="margin-top:8px;">
				<button class="btn btn-xs btn-default ufv-toggle-playback">${__("Show Route")}</button>
				<div class="ufv-playback-controls" style="display:none; margin-top:8px;">
					<div class="row">
						<div class="col-sm-6 ufv-from"></div>
						<div class="col-sm-6 ufv-to"></div>
					</div>
					<button class="btn btn-xs btn-primary ufv-run-playback" style="margin-top:8px;">${__("Draw Route")}</button>
					<input type="range" class="ufv-scrubber" style="width:100%; margin-top:8px;" min="0" max="0" value="0" disabled>
				</div>
			</div>
		`);

		this.wire_playback_controls($details, d.imei);
	}

	wire_playback_controls($details, imei) {
		$details.find(".ufv-toggle-playback").on("click", () => {
			const $controls = $details.find(".ufv-playback-controls");
			const showing = $controls.is(":visible");
			$controls.toggle();
			if (!showing && !this.from_control) {
				const now = frappe.datetime.now_datetime();
				const from_default = frappe.datetime.add_days(now.split(" ")[0], -1) + " " + now.split(" ")[1];

				this.from_control = frappe.ui.form.make_control({
					parent: $details.find(".ufv-from"),
					df: { fieldname: "from_datetime", fieldtype: "Datetime", label: __("From") },
					render_input: true,
				});
				this.from_control.set_value(from_default);

				this.to_control = frappe.ui.form.make_control({
					parent: $details.find(".ufv-to"),
					df: { fieldname: "to_datetime", fieldtype: "Datetime", label: __("To") },
					render_input: true,
				});
				this.to_control.set_value(now);
			}
		});

		$details.find(".ufv-run-playback").on("click", () => {
			frappe.call({
				method: "fleet_management.fleet_management.mella.analytics.get_vehicle_track",
				args: {
					imei,
					from_datetime: this.from_control.get_value(),
					to_datetime: this.to_control.get_value(),
				},
				callback: (r) => this.draw_track(r.message || [], $details),
			});
		});
	}

	draw_track(points, $details) {
		this.track_points = points;
		if (this.track_layer) this.map.removeLayer(this.track_layer);
		if (this.scrub_marker) this.map.removeLayer(this.scrub_marker);

		if (!points.length) {
			frappe.show_alert({ message: __("No GPS data for this window."), indicator: "orange" });
			return;
		}

		const latlngs = points.map((p) => [parseFloat(p.lat), parseFloat(p.lng)]);
		this.track_layer = L.polyline(latlngs, { color: "#2e7d32" }).addTo(this.map);
		this.map.fitBounds(this.track_layer.getBounds());
		this.scrub_marker = L.marker(latlngs[0]).addTo(this.map);

		const $scrubber = $details.find(".ufv-scrubber");
		$scrubber.attr("max", points.length - 1).val(0).prop("disabled", false);
		$scrubber.off("input").on("input", (e) => this.scrub_to(parseInt(e.target.value, 10)));
	}

	scrub_to(index) {
		const point = this.track_points[index];
		if (!point || !this.scrub_marker) return;
		this.scrub_marker.setLatLng([parseFloat(point.lat), parseFloat(point.lng)]);
		this.scrub_marker.bindPopup(`${point.timestamp} - ${point.speed || 0} km/h`).openPopup();
	}
}
