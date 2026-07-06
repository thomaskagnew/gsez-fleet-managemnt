// Marker color rule for fleet map views:
//   green  = engine on & moving
//   yellow = engine on & stopped
//   red    = engine off
//   grey   = stale (no data for > 1 hour)
window.fleet_management = window.fleet_management || {};

fleet_management.get_marker_color = function (vehicle) {
	if (vehicle.last_seen) {
		const age_hours = (frappe.datetime.now_datetime() - new Date(vehicle.last_seen)) / 3600000;
		if (age_hours > 1) return "#9e9e9e";
	}
	if (vehicle.engine_status === "on") {
		return vehicle.speed && vehicle.speed > 0 ? "#2e7d32" : "#f4c20d";
	}
	return "#e53935";
};

// Arrow-shaped marker rotated by heading (vehicle.angle, degrees), matching the
// orientation-aware markers used on Mella's own dashboard. Vehicles with no
// heading data (Kanenus-hardware sources without an angle field) fall back to
// a plain dot.
fleet_management.get_marker_icon = function (vehicle, L) {
	const color = fleet_management.get_marker_color(vehicle);
	if (vehicle.angle === null || vehicle.angle === undefined) {
		return L.divIcon({
			className: "fleet-marker",
			html: `<span style="display:inline-block;width:14px;height:14px;border-radius:50%;background:${color};border:2px solid #fff;box-shadow:0 0 2px rgba(0,0,0,0.5);"></span>`,
			iconSize: [14, 14],
			iconAnchor: [7, 7],
		});
	}
	return L.divIcon({
		className: "fleet-marker",
		html: `<div style="transform: rotate(${vehicle.angle}deg); width:22px; height:22px;">
			<svg width="22" height="22" viewBox="0 0 24 24">
				<path d="M12 2 L20 20 L12 16 L4 20 Z" fill="${color}" stroke="#fff" stroke-width="1.5"/>
			</svg>
		</div>`,
		iconSize: [22, 22],
		iconAnchor: [11, 11],
	});
};
