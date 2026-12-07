"""Clean uninstall: undo the permission changes this app made, so the site goes back to
its standard (file-based) permissions instead of keeping hidden leftovers.

Removed:
- every Custom DocPerm row of a User Group role (all permlevels),
- the Administrator / System Manager / mirrored rows this app added on the same
  DocTypes, when nothing else is left there (so standard DocPerm applies again),
- the per-field permlevel Property Setters created for field rules,
- User Group roles on Page / Report restriction lists (restriction cleared if only
  admin roles would remain).

Kept: the Roles and Role Profiles themselves (users keep their assignments, which grant
nothing once the rows above are gone), and the Access Change Log is dropped with the app's
tables.
"""

import frappe

ADMIN_ROLES = {"Administrator", "System Manager"}


def before_uninstall():
	from cloudverce_utility.role_profile_sync import FRAPPE_SYSTEM_ROLES

	if not frappe.db.table_exists("Cloudverce User Group"):
		return

	roles = [r for r in frappe.get_all("Cloudverce User Group", pluck="name") if r not in FRAPPE_SYSTEM_ROLES]
	field_rules = frappe.get_all(
		"Cloudverce User Group Field Permission", fields=["document_type", "fieldname"], distinct=True
	)

	touched = set()
	if roles:
		touched = set(frappe.get_all("Custom DocPerm", filters={"role": ["in", roles]}, pluck="parent"))
		frappe.db.delete("Custom DocPerm", {"role": ["in", roles]})

	# Field rules: drop the permlevel Property Setters and every permlevel>0 row on them.
	for rule in field_rules:
		frappe.db.delete(
			"Property Setter",
			{"doc_type": rule.document_type, "field_name": rule.fieldname, "property": "permlevel"},
		)
		touched.add(rule.document_type)
	for doctype in {r.document_type for r in field_rules}:
		frappe.db.delete("Custom DocPerm", {"parent": doctype, "permlevel": [">", 0]})

	# Rows left only for system roles were mirrors this app added: remove them so the
	# DocType falls back to its standard permissions.
	system_roles = ADMIN_ROLES | set(FRAPPE_SYSTEM_ROLES)
	for doctype in touched:
		remaining = set(frappe.get_all("Custom DocPerm", filters={"parent": doctype}, pluck="role"))
		if remaining and remaining <= system_roles:
			frappe.db.delete("Custom DocPerm", {"parent": doctype})

	if roles:
		for parenttype in ("Page", "Report"):
			parents = set(
				frappe.get_all(
					"Has Role", filters={"parenttype": parenttype, "role": ["in", roles]}, pluck="parent"
				)
			)
			frappe.db.delete("Has Role", {"parenttype": parenttype, "role": ["in", roles]})
			for parent in parents:
				remaining = set(
					frappe.get_all("Has Role", filters={"parenttype": parenttype, "parent": parent}, pluck="role")
				)
				if remaining <= ADMIN_ROLES:
					frappe.db.delete("Has Role", {"parenttype": parenttype, "parent": parent})

	frappe.clear_cache()
