# Copyright (c) 2026, vivekchamp84@gmail.com and contributors
# For license information, please see license.txt

import frappe
from frappe import _

PARENT_FIELD = "custom_parent_item_group"  # exists only on Item master
INVOICE_DOCTYPES = ("Sales Invoice", "Purchase Invoice")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if filters.from_date and filters.to_date and filters.from_date > filters.to_date:
		frappe.throw(_("From Date cannot be after To Date"))

	return get_columns(), get_data(filters)


def get_columns():
	return [
		{"label": _("ID"), "fieldname": "name", "fieldtype": "Link", "options": "Payment Entry", "width": 160},
		{"label": _("Posting Date"), "fieldname": "posting_date", "fieldtype": "Date", "width": 95},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 95},
		{"label": _("Payment Type"), "fieldname": "payment_type", "fieldtype": "Data", "width": 95},
		{"label": _("Mode of Payment"), "fieldname": "mode_of_payment", "fieldtype": "Link", "options": "Mode of Payment", "width": 130},
		{"label": _("Party Type"), "fieldname": "party_type", "fieldtype": "Data", "width": 90},
		{"label": _("Party"), "fieldname": "party", "fieldtype": "Dynamic Link", "options": "party_type", "width": 200},
		{"label": _("Customer Group"), "fieldname": "customer_group", "fieldtype": "Link", "options": "Customer Group", "width": 140},
		{"label": _("Voucher No"), "fieldname": "voucher_no", "fieldtype": "Data", "width": 170},
		{"label": _("Currency"), "fieldname": "currency", "fieldtype": "Link", "options": "Currency", "width": 120},
		{"label": _("Paid Amount"), "fieldname": "paid_amount", "fieldtype": "Currency", "width": 120},
		{"label": _("Account"), "fieldname": "account", "fieldtype": "Link", "options": "Account", "width": 180},
		{"label": _("Branch"), "fieldname": "branch", "fieldtype": "Link", "options": "Branch", "width": 120},
		{"label": _("Source Warehouse"), "fieldname": "warehouse", "fieldtype": "Link", "options": "Warehouse", "width": 170},
		{"label": _("Item Group"), "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 150},
		{"label": _("Parent Item Group"), "fieldname": "parent_item_group", "fieldtype": "Link", "options": "Item Group", "width": 150},
		{"label": _("Sales Person"), "fieldname": "sales_person", "fieldtype": "Data", "width": 150},
		{"label": _("Owner"), "fieldname": "owner", "fieldtype": "Link", "options": "User", "width": 170},
	]


def get_data(filters):
	pe_has_branch = frappe.get_meta("Payment Entry").has_field("branch")

	fields = [
		"name", "payment_type", "posting_date", "mode_of_payment", "party_type", "party", "paid_from_account_currency", "paid_to_account_currency",
		"paid_amount", "paid_from", "paid_to", "status", "owner",
	]
	if pe_has_branch:
		fields.append("branch")

	pe_filters = {
		"company": filters.company,
		"docstatus": ["=", 1],
		"posting_date": ["between", [filters.from_date, filters.to_date]],
	}
	if filters.party_type:
		party_types = filters.party_type

		if isinstance(party_types, str):
			party_types = [p.strip() for p in party_types.split(",") if p.strip()]

		pe_filters["party_type"] = ["in", party_types]

	if filters.party:
		parties = filters.party

		if isinstance(parties, str):
			parties = [p.strip() for p in parties.split(",") if p.strip()]

		pe_filters["party"] = ["in", parties]

	payments = frappe.get_list(
		"Payment Entry", filters=pe_filters, fields=fields, order_by="posting_date, name"
	)
	if not payments:
		return []

	# references: payment entry -> [(doctype, invoice)]
	refs = frappe.get_all(
		"Payment Entry Reference",
		filters={
			"parent": ["in", [p.name for p in payments]],
			"parenttype": "Payment Entry",
			"reference_doctype": ["in", INVOICE_DOCTYPES],
		},
		fields=["parent", "reference_doctype", "reference_name"],
		order_by="parent, idx",
	)
	refs_by_pe = {}
	invoices_by_type = {dt: set() for dt in INVOICE_DOCTYPES}
	for r in refs:
		pair = (r.reference_doctype, r.reference_name)
		if pair not in refs_by_pe.setdefault(r.parent, []):
			refs_by_pe[r.parent].append(pair)
		invoices_by_type[r.reference_doctype].add(r.reference_name)

	invoice_info = {dt: get_invoice_info(dt, list(inv)) for dt, inv in invoices_by_type.items() if inv}
	customer_groups = get_customer_groups(payments)

	data = []
	for pe in payments:
		pe_branch = pe.get("branch") if pe_has_branch else None

		pe_values = dict(
			name=pe.name,
			posting_date=pe.posting_date,
			status=pe.status,
			payment_type=pe.payment_type,
			mode_of_payment=pe.mode_of_payment,
			party_type=pe.party_type,
			party=pe.party,
			customer_group=customer_groups.get(pe.party) if pe.party_type == "Customer" else None,
			currency=pe.paid_to_account_currency if pe.payment_type == "Receive" else pe.paid_from_account_currency,
			paid_amount=pe.paid_amount,
			account=pe.paid_to if pe.payment_type == "Receive" else pe.paid_from,
			owner=pe.owner,
		)

		lines = []
		for dt, inv in refs_by_pe.get(pe.name, []):
			info = invoice_info.get(dt, {})
			lines.append(
				frappe._dict(
					voucher_type=dt,
					voucher_no=inv,
					branch=info.get("branch", {}).get(inv) or pe_branch,
					sales_person=", ".join(info.get("sales_person", {}).get(inv, [])),
					combos=info.get("combos", {}).get(inv) or [],
				)
			)
		if not lines:
			lines.append(frappe._dict(branch=pe_branch, sales_person="", combos=[]))

		first_row = True
		for line in lines:
			# same warehouse + item group + parent item group are already merged
			for idx, combo in enumerate(line.combos or [("", "", "")]):
				row = frappe._dict(
					warehouse=combo[0], item_group=combo[1], parent_item_group=combo[2]
				)

				if first_row:
					row.update(pe_values)
					first_row = False

				# voucher level values - shown on the first row of each voucher
				if idx == 0:
					row.update(
						voucher_type=line.get("voucher_type"),
						voucher_no=line.get("voucher_no"),
						branch=line.branch,
						sales_person=line.sales_person,
					)
				elif line.get("voucher_type"):
					row.voucher_type = line.voucher_type  # keeps row identifiable, not displayed

				data.append(row)

	return data


def get_invoice_info(doctype, invoices):
	"""Return combos, branch and sales person maps keyed by invoice name."""
	info = {"combos": {}, "branch": {}, "sales_person": {}}

	# branch from the invoice header, else from item rows
	header_branch = frappe.get_meta(doctype).has_field("branch")
	item_branch = frappe.get_meta(f"{doctype} Item").has_field("branch")

	if header_branch:
		for d in frappe.get_all(doctype, filters={"name": ["in", invoices]}, fields=["name", "branch"]):
			info["branch"][d.name] = d.branch

	item_fields = ["parent", "item_code", "warehouse", "item_group"]
	if item_branch and not header_branch:
		item_fields.append("branch")

	items = frappe.get_all(
		f"{doctype} Item",
		filters={"parent": ["in", invoices], "parenttype": doctype},
		fields=item_fields,
		order_by="parent, idx",
	)

	# item master (item group fallback + custom parent item group)
	item_master_fields = ["name", "item_group"]
	has_parent_field = frappe.get_meta("Item").has_field(PARENT_FIELD)
	if has_parent_field:
		item_master_fields.append(PARENT_FIELD)

	master = {
		d.name: d
		for d in frappe.get_all(
			"Item",
			filters={"name": ["in", list({i.item_code for i in items if i.item_code})]},
			fields=item_master_fields,
		)
	}

	for i in items:
		m = master.get(i.item_code, {})
		combo = (
			i.warehouse or "",
			i.item_group or m.get("item_group") or "",
			(m.get(PARENT_FIELD) if has_parent_field else "") or "",
		)
		combos = info["combos"].setdefault(i.parent, [])
		if combo not in combos:
			combos.append(combo)

		if not header_branch and i.get("branch"):
			info["branch"].setdefault(i.parent, i.branch)

	# sales team exists only on Sales Invoice
	if doctype == "Sales Invoice":
		for d in frappe.get_all(
			"Sales Team",
			filters={"parenttype": "Sales Invoice", "parent": ["in", invoices]},
			fields=["parent", "sales_person"],
			order_by="parent, idx",
		):
			info["sales_person"].setdefault(d.parent, []).append(d.sales_person)

	return info


def get_customer_groups(payments):
	customers = list({p.party for p in payments if p.party_type == "Customer" and p.party})
	if not customers:
		return {}
	return {
		d.name: d.customer_group
		for d in frappe.get_all(
			"Customer", filters={"name": ["in", customers]}, fields=["name", "customer_group"]
		)
	}