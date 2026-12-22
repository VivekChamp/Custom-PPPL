# Copyright (c) 2026, vivekchamp84@gmail.com and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint, flt

PARENT_FIELD = "custom_parent_item_group"  # exists only on Item master
INVOICE_DOCTYPES = ("Sales Invoice", "Purchase Invoice")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if filters.from_date and filters.to_date and filters.from_date > filters.to_date:
		frappe.throw(_("From Date cannot be after To Date"))

	return get_columns(), get_data(filters)


def get_columns():
	return [
		{"label": _("ID"), "fieldname": "name", "fieldtype": "Dynamic Link", "options": "entry_type", "width": 160},
		{"label": _("Entry Type"), "fieldname": "entry_type", "fieldtype": "Data", "width": 110},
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
		{"label": _("Invoiced Amount"), "fieldname": "invoiced_amount", "fieldtype": "Currency", "width": 130},
		{"label": _("Allocated Amount"), "fieldname": "allocated_amount", "fieldtype": "Currency", "width": 130},
		{"label": _("Account"), "fieldname": "account", "fieldtype": "Link", "options": "Account", "width": 180},
		{"label": _("Branch"), "fieldname": "branch", "fieldtype": "Link", "options": "Branch", "width": 120},
		{"label": _("Source Warehouse"), "fieldname": "warehouse", "fieldtype": "Data", "width": 170},
		{"label": _("Outstanding Amount"), "fieldname": "outstanding_amount", "fieldtype": "Currency", "width": 140},
		{"label": _("Item Group"), "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 150},
		{"label": _("Amount Bifurcation"), "fieldname": "amount_bifurcation", "fieldtype": "Currency", "width": 140},
		{"label": _("Parent Item Group"), "fieldname": "parent_item_group", "fieldtype": "Data", "width": 150},
		{"label": _("Sales Person"), "fieldname": "sales_person", "fieldtype": "Data", "width": 150},
		{"label": _("Owner"), "fieldname": "owner", "fieldtype": "Link", "options": "User", "width": 170},
	]


def to_list(value):
	if not value:
		return []
	if isinstance(value, str):
		return [v.strip() for v in value.split(",") if v.strip()]
	return list(value)


def get_precision():
	return cint(frappe.get_system_settings("currency_precision")) or 2


def split_amount(amount, weights):
	"""Split amount in proportion to weights. The last row takes the rounding
	difference, so the parts always add up to the amount."""
	if not weights:
		return []

	precision = get_precision()
	amount = flt(amount, precision)
	total = sum(weights)

	if not total:
		return [amount] + [0] * (len(weights) - 1)

	parts, running = [], 0
	for w in weights[:-1]:
		part = flt(amount * w / total, precision)
		parts.append(part)
		running += part
	parts.append(flt(amount - running, precision))
	return parts


def get_data(filters):
	pe_has_branch = frappe.get_meta("Payment Entry").has_field("branch")

	entries = get_payment_entries(filters, pe_has_branch) + get_journal_entries(filters)
	if not entries:
		return []
	entries.sort(key=lambda e: (e.header.posting_date, e.header.name))

	invoices_by_type = {dt: set() for dt in INVOICE_DOCTYPES}
	for e in entries:
		for line in e.lines:
			invoices_by_type[line.voucher_type].add(line.voucher_no)

	invoice_info = {dt: get_invoice_info(dt, list(inv)) for dt, inv in invoices_by_type.items() if inv}
	customer_groups = get_customer_groups(entries)

	data = []
	for e in entries:
		pe_values = dict(e.header)
		if pe_values.get("party_type") == "Customer":
			pe_values["customer_group"] = customer_groups.get(pe_values.get("party"))

		lines = e.lines or [
			frappe._dict(voucher_type=None, voucher_no=None, allocated=0)
		]

		
		for line in lines:
			info = invoice_info.get(line.voucher_type, {}) if line.voucher_type else {}
			inv = line.voucher_no
			groups = info.get("groups", {}).get(inv) or []
			invoiced = flt(info.get("invoiced", {}).get(inv))
			ratio = flt(line.allocated) / invoiced if invoiced else 0
			bifurcation = [flt(ratio * g.outstanding, get_precision()) for g in groups]

			branch = info.get("branch", {}).get(inv) or e.branch
			sales_person = ", ".join(info.get("sales_person", {}).get(inv, []))

			for idx, g in enumerate(groups or [None]):
				row = frappe._dict(pe_values)  # payment level values on every row
				row.update(
					# voucher level values on every row
					voucher_type=line.voucher_type,
					voucher_no=line.voucher_no,
					branch=branch,
					sales_person=sales_person,
					invoiced_amount=info.get("invoiced", {}).get(inv, 0),
					allocated_amount=flt(line.allocated, get_precision()),
					# item group level values
					warehouse=", ".join(g.warehouses) if g else "",
					item_group=g.item_group if g else "",
					parent_item_group=", ".join(g.parents) if g else "",
					outstanding_amount=flt(g.outstanding, get_precision()) if g else 0,
					amount_bifurcation=bifurcation[idx] if g else 0,
				)
				data.append(row)

	return data


def get_payment_entries(filters, pe_has_branch):
	fields = [
		"name", "payment_type", "posting_date", "mode_of_payment", "party_type", "party",
		"paid_from_account_currency", "paid_to_account_currency",
		"paid_amount", "paid_from", "paid_to", "status", "owner",
	]
	if pe_has_branch:
		fields.append("branch")

	pe_filters = {
		"company": filters.company,
		"docstatus": ["=", 1],
		"posting_date": ["between", [filters.from_date, filters.to_date]],
	}
	party_types = to_list(filters.party_type)
	if party_types:
		pe_filters["party_type"] = ["in", party_types]

	parties = to_list(filters.party)
	if parties:
		pe_filters["party"] = ["in", parties]

	payments = frappe.get_list(
		"Payment Entry", filters=pe_filters, fields=fields, order_by="posting_date, name"
	)
	if not payments:
		return []

	refs = frappe.get_all(
		"Payment Entry Reference",
		filters={
			"parent": ["in", [p.name for p in payments]],
			"parenttype": "Payment Entry",
			"reference_doctype": ["in", INVOICE_DOCTYPES],
		},
		fields=["parent", "reference_doctype", "reference_name", "allocated_amount"],
		order_by="parent, idx",
	)

	# payment entry -> {(doctype, invoice): allocated amount}
	refs_by_pe = {}
	for r in refs:
		pair = (r.reference_doctype, r.reference_name)
		pairs = refs_by_pe.setdefault(r.parent, {})
		pairs[pair] = pairs.get(pair, 0) + flt(r.allocated_amount)

	entries = []
	for pe in payments:
		pe_branch = pe.get("branch") if pe_has_branch else None
		header = dict(
			name=pe.name,
			entry_type="Payment Entry",
			posting_date=pe.posting_date,
			status=pe.status,
			payment_type=pe.payment_type,
			mode_of_payment=pe.mode_of_payment,
			party_type=pe.party_type,
			party=pe.party,
			currency=pe.paid_to_account_currency if pe.payment_type == "Receive" else pe.paid_from_account_currency,
			paid_amount=pe.paid_amount,
			account=pe.paid_to if pe.payment_type == "Receive" else pe.paid_from,
			owner=pe.owner,
		)
		lines = [
			frappe._dict(voucher_type=dt, voucher_no=inv, allocated=amt)
			for (dt, inv), amt in refs_by_pe.get(pe.name, {}).items()
		]
		entries.append(frappe._dict(header=frappe._dict(header), branch=pe_branch, lines=lines))

	return entries


# Journal Entry party type -> (reference type, payment type, bank side)
JE_PARTY_MAP = {
	"Customer": ("Sales Invoice", "Receive", "debit"),
	"Supplier": ("Purchase Invoice", "Pay", "credit"),
}


def get_journal_entries(filters):
	"""Journal Entry lines against a Customer (reference Sales Invoice) or a
	Supplier (reference Purchase Invoice)."""
	if not frappe.has_permission("Journal Entry", "read"):
		return []

	party_types = to_list(filters.party_type)
	allowed = [pt for pt in JE_PARTY_MAP if not party_types or pt in party_types]
	if not allowed:
		return []

	values = {
		"company": filters.company,
		"from_date": filters.from_date,
		"to_date": filters.to_date,
	}

	# (party type = x AND reference type = y) for each allowed party type
	pair_conditions = []
	for i, pt in enumerate(allowed):
		values[f"pt{i}"] = pt
		values[f"rt{i}"] = JE_PARTY_MAP[pt][0]
		pair_conditions.append(f"(jea.party_type = %(pt{i})s AND jea.reference_type = %(rt{i})s)")

	conditions = [
		"je.docstatus = 1",
		"je.company = %(company)s",
		"je.posting_date BETWEEN %(from_date)s AND %(to_date)s",
		"(" + " OR ".join(pair_conditions) + ")",
	]

	parties = to_list(filters.party)
	if parties:
		conditions.append("jea.party IN %(parties)s")
		values["parties"] = tuple(parties)

	rows = frappe.db.sql(
		f"""
		SELECT
			je.name, je.posting_date, je.owner,
			jea.party_type, jea.party, jea.account_currency, jea.reference_name,
			CASE
				WHEN jea.party_type = 'Customer'
					THEN jea.credit_in_account_currency - jea.debit_in_account_currency
				ELSE jea.debit_in_account_currency - jea.credit_in_account_currency
			END AS amount
		FROM `tabJournal Entry` je
		JOIN `tabJournal Entry Account` jea ON jea.parent = je.name
		WHERE {" AND ".join(conditions)}
		ORDER BY je.posting_date, je.name, jea.idx
		""",
		values,
		as_dict=True,
	)
	if not rows:
		return []

	# the other side of the entry (bank / cash account) for the Account column:
	# debit side for customer receipts, credit side for supplier payments
	other_accounts = {}
	for d in frappe.db.sql(
		"""
		SELECT parent, account, debit_in_account_currency AS debit,
			credit_in_account_currency AS credit
		FROM `tabJournal Entry Account`
		WHERE parent IN %(names)s
			AND IFNULL(party, '') = ''
		ORDER BY parent, idx
		""",
		{"names": tuple({r.name for r in rows})},
		as_dict=True,
	):
		if flt(d.debit) > 0:
			other_accounts.setdefault((d.parent, "debit"), d.account)
		if flt(d.credit) > 0:
			other_accounts.setdefault((d.parent, "credit"), d.account)

	# one entry per (journal entry, party type, party)
	grouped = {}
	for r in rows:
		reference_type, payment_type, bank_side = JE_PARTY_MAP[r.party_type]
		key = (r.name, r.party_type, r.party)
		if key not in grouped:
			grouped[key] = frappe._dict(
				header=frappe._dict(
					name=r.name,
					entry_type="Journal Entry",
					posting_date=r.posting_date,
					status="Submitted",
					payment_type=payment_type,
					party_type=r.party_type,
					party=r.party,
					currency=r.account_currency,
					paid_amount=0,
					account=other_accounts.get((r.name, bank_side)),
					owner=r.owner,
				),
				branch=None,
				lines={},
			)
		g = grouped[key]
		g.header.paid_amount += flt(r.amount)
		pair = (reference_type, r.reference_name)
		g.lines[pair] = g.lines.get(pair, 0) + flt(r.amount)

	entries = []
	for g in grouped.values():
		g.lines = [
			frappe._dict(voucher_type=dt, voucher_no=inv, allocated=amt)
			for (dt, inv), amt in g.lines.items()
		]
		entries.append(g)
	return entries


def get_invoice_info(doctype, invoices):
	"""Return item group wise amounts, invoiced amount, branch and sales person
	maps keyed by invoice name."""
	info = {"groups": {}, "invoiced": {}, "branch": {}, "sales_person": {}}

	header_branch = frappe.get_meta(doctype).has_field("branch")
	item_meta = frappe.get_meta(f"{doctype} Item")
	item_branch = item_meta.has_field("branch")

	# invoiced amount (and branch) from the invoice header
	header_fields = ["name", "grand_total", "rounded_total"]
	if header_branch:
		header_fields.append("branch")
	for d in frappe.get_all(doctype, filters={"name": ["in", invoices]}, fields=header_fields):
		info["invoiced"][d.name] = flt(d.rounded_total) or flt(d.grand_total)
		if header_branch:
			info["branch"][d.name] = d.branch

	# taxable value + igst + cgst + sgst on each item row
	amount_fields = [
		f for f in ("taxable_value", "igst_amount", "cgst_amount", "sgst_amount") if item_meta.has_field(f)
	]
	if "taxable_value" not in amount_fields:
		amount_fields.insert(0, "net_amount")

	item_fields = ["parent", "item_code", "warehouse", "item_group"] + amount_fields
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
		item_group = i.item_group or m.get("item_group") or ""
		parent_group = (m.get(PARENT_FIELD) if has_parent_field else "") or ""

		# same item group rows of an invoice are merged
		groups = info["groups"].setdefault(i.parent, {})
		g = groups.setdefault(
			item_group,
			frappe._dict(item_group=item_group, warehouses=[], parents=[], outstanding=0),
		)
		g.outstanding += sum(flt(i.get(f)) for f in amount_fields)
		if i.warehouse and i.warehouse not in g.warehouses:
			g.warehouses.append(i.warehouse)
		if parent_group and parent_group not in g.parents:
			g.parents.append(parent_group)

		if not header_branch and i.get("branch"):
			info["branch"].setdefault(i.parent, i.branch)

	info["groups"] = {inv: list(groups.values()) for inv, groups in info["groups"].items()}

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


def get_customer_groups(entries):
	customers = list(
		{e.header.party for e in entries if e.header.party_type == "Customer" and e.header.party}
	)
	if not customers:
		return {}
	return {
		d.name: d.customer_group
		for d in frappe.get_all(
			"Customer", filters={"name": ["in", customers]}, fields=["name", "customer_group"]
		)
	}