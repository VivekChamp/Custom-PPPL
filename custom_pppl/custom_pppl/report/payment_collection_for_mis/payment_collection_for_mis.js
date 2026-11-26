// Copyright (c) 2026, vivekchamp84@gmail.com and contributors
// For license information, please see license.txt

const PARTY_TYPES = ["Customer", "Supplier"];

// MultiSelectList value can be an array or a comma separated string
function get_list_value(fieldname) {
	let value = frappe.query_report.get_filter_value(fieldname) || [];
	if (typeof value === "string") {
		value = value.split(",").map((v) => v.trim());
	}
	return value.filter(Boolean);
}

frappe.query_reports["Payment Collection for MIS"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.month_start(),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "party_type",
			label: __("Party Type"),
			fieldtype: "MultiSelectList",
			get_data: function (txt) {
				return PARTY_TYPES.filter(
					(d) => !txt || d.toLowerCase().includes(txt.toLowerCase())
				).map((d) => ({ value: d, description: "" }));
			},
			on_change: function () {
				// a custom on_change replaces the default refresh, so do both here
				const selected = get_list_value("party_type");
				const parties = get_list_value("party");

				// keep the selected parties only while a party type is still chosen
				if (parties.length && !selected.length) {
					frappe.query_report.set_filter_value("party", []);
				}
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "party",
			label: __("Party"),
			fieldtype: "MultiSelectList",
			get_data: function (txt) {
				// no party type selected = search in both Customer and Supplier
				let party_types = get_list_value("party_type");
				if (!party_types.length) party_types = PARTY_TYPES;

				return Promise.all(
					party_types.map((party_type) =>
						frappe.db.get_link_options(party_type, txt).then((res) =>
							(res || []).map((d) => ({
								value: d.value || d.name || d,
								description: d.description || party_type,
							}))
						)
					)
				).then((results) => {
					const unique = new Map();
					results.flat().forEach((d) => {
						if (!unique.has(d.value)) unique.set(d.value, d);
					});
					return Array.from(unique.values());
				});
			},
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
	],

	formatter: function (value, row, column, data, default_formatter) {
		const raw = value;
		value = default_formatter(value, row, column, data);

		if (!data || !raw) return value;

		const esc = frappe.utils.escape_html;
		const badge = (text, bg, fg) =>
			`<span style="background:${bg};color:${fg};padding:2px 8px;border-radius:10px;
			font-size:11px;font-weight:600;white-space:nowrap;">${esc(String(text))}</span>`;

		switch (column.fieldname) {
			case "branch":
				return badge(raw, "rgba(230,126,34,0.15)", "#b9650f");
			case "warehouse":
				return badge(raw, "rgba(41,128,185,0.15)", "#1f6fa8");
			case "item_group":
				return badge(raw, "rgba(39,174,96,0.15)", "#1e8449");
			case "parent_item_group":
				return badge(raw, "rgba(142,68,173,0.15)", "#8e44ad");
			case "status":
				return raw === "Submitted"
					? badge(raw, "rgba(39,174,96,0.15)", "#1e8449")
					: badge(raw, "rgba(127,127,127,0.18)", "#777");
			case "voucher_no":
				if (data.voucher_type) {
					return `<a href="${frappe.utils.get_form_link(data.voucher_type, raw)}"
						style="font-weight:500;">${esc(String(raw))}</a>`;
				}
				return value;
		}

		return value;
	},
};