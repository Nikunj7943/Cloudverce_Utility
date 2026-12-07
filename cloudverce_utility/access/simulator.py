""""View as user": what a given user can actually do, without logging in as them.

Permissions come from Frappe's own resolver (frappe.permissions.get_role_permissions), so
the result reflects everything that applies to the user (this app's groups, other roles,
Custom DocPerm, standard DocPerm), not just the group's matrix.
"""

import frappe
from frappe import _

from cloudverce_utility.access import audit
from cloudverce_utility.access.permissions import check_manage_access
from cloudverce_utility.access.session_policy import get_idle_timeout_seconds

SIMULATED_PTYPES = audit.PERM_NAMES


@frappe.whitelist()
def simulate_user(user: str):
	check_manage_access()
	if not user or not frappe.db.exists("User", user):
		frappe.throw(_("User {0} not found").format(user))

	from cloudverce_utility.access.login_policy import get_policy
	from cloudverce_utility.cloudverce_utility.doctype.cloudverce_user_group.cloudverce_user_group import (
		get_permission_matrix,
	)
	from cloudverce_utility.navigation_visibility import get_navigation_visibility_context, get_user_groups

	user_doc = frappe.db.get_value("User", user, ["name", "full_name", "enabled", "user_type"], as_dict=True)
	roles = frappe.get_roles(user)
	is_unrestricted = "System Manager" in roles or user == "Administrator"
	groups = get_user_groups(user)
	group = groups[0] if groups else None

	modules = []
	for module in get_permission_matrix():
		rows = []
		for item in module["items"]:
			doctype = item["doctype"]
			perms = frappe.permissions.get_role_permissions(frappe.get_meta(doctype), user=user)
			granted = [p for p in SIMULATED_PTYPES if perms.get(p)]
			rows.append({"doctype": doctype, "section": item.get("section"), "granted": granted})
		modules.append({"module": module["module"], "items": rows})

	field_rules = effective_field_rules([g.name for g in groups]) if groups and not any(g.is_admin for g in groups) else []
	policy = get_policy(user) if groups and not is_unrestricted else {"windows": None, "ips": None}

	return {
		"user": user_doc,
		"roles": sorted(roles),
		"is_unrestricted": is_unrestricted,
		"group": {"name": group.name, "is_admin": group.is_admin} if group else None,
		"groups": [g.name for g in groups],
		"sign_in_hours": [f"{a:02d}:00-{b:02d}:00" for a, b in policy["windows"]] if policy["windows"] else [],
		"allowed_ips": policy["ips"] or [],
		"modules": modules,
		"perm_names": SIMULATED_PTYPES,
		"field_rules": field_rules,
		"hidden_menu_items": get_navigation_visibility_context(user).get("hidden_labels") or [],
		"idle_timeout_minutes": get_idle_timeout_seconds(user) // 60,
	}


def effective_field_rules(group_names):
	"""A field is restricted only if EVERY group restricts it (roles add up in Frappe).
	Read Only beats Hidden when groups disagree."""
	rows = frappe.get_all(
		"Cloudverce User Group Field Permission",
		filters={"parent": ["in", group_names], "parenttype": "Cloudverce User Group"},
		fields=["parent", "document_type", "fieldname", "label", "field_state"],
		order_by="document_type asc, idx asc",
	)
	by_field = {}
	for r in rows:
		by_field.setdefault((r.document_type, r.fieldname), []).append(r)
	result = []
	for (doctype, fieldname), rs in by_field.items():
		if len({r.parent for r in rs}) < len(set(group_names)):
			continue
		state = "Read Only" if any(r.field_state == "Read Only" for r in rs) else "Hidden"
		result.append({"document_type": doctype, "fieldname": fieldname, "label": rs[0].label, "field_state": state})
	return result
