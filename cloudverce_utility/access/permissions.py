"""Review-before-apply for a group's permission matrix.

preview_* never writes. apply_* goes through a normal Cloudverce User Group save, so the
existing sync engine (Custom DocPerm, role, role profile) and the Access Change Log run
exactly as they do for a form save.
"""

import frappe
from frappe import _

from cloudverce_utility.access import audit


def _group_module():
	from cloudverce_utility.cloudverce_utility.doctype.cloudverce_user_group import cloudverce_user_group

	return cloudverce_user_group


def check_manage_access(group_name=None):
	if group_name:
		if not frappe.db.exists("Cloudverce User Group", group_name):
			frappe.throw(_("User Group {0} not found").format(group_name), frappe.DoesNotExistError)
		allowed = frappe.has_permission("Cloudverce User Group", "write", doc=group_name)
	else:
		allowed = frappe.has_permission("Cloudverce User Group", "write")
	if not allowed:
		frappe.throw(_("You are not allowed to manage User Groups"), frappe.PermissionError)


def users_in_group(group_name):
	from cloudverce_utility.access_control import _get_users_assigned_to_group

	direct = set(
		frappe.get_all("Has Role", filters={"role": group_name, "parenttype": "User"}, pluck="parent")
	)
	return sorted((_get_users_assigned_to_group(group_name) | direct) - {"Administrator", "Guest"})


def normalize_requested_map(perm_map):
	"""Accept {doctype: [perms]} from the client; keep only managed doctypes.
	Returns (clean_map, skipped_doctypes)."""
	perm_map = frappe.parse_json(perm_map) if isinstance(perm_map, str) else (perm_map or {})
	managed = set(_group_module()._get_managed_doctypes())
	clean, skipped = {}, []
	for doctype, perms in (perm_map or {}).items():
		if doctype not in managed:
			skipped.append(doctype)
			continue
		requested = set(perms or [])
		unknown = requested - set(audit.PERM_NAMES)
		if unknown:
			frappe.throw(_("Unknown permission(s) {0} for {1}").format(", ".join(sorted(unknown)), doctype))
		if requested:
			clean[doctype] = requested
	return clean, sorted(skipped)


def current_map(group_name):
	group = frappe.get_doc("Cloudverce User Group", group_name)
	return audit.permission_rows_to_map(group.permissions)


def build_preview(group_name, new_map, skipped=None):
	group = frappe.get_doc("Cloudverce User Group", group_name)
	changes = audit.diff_permissions(audit.permission_rows_to_map(group.permissions), new_map)
	return {
		"group": group_name,
		"is_admin": bool(group.is_admin),
		"is_active": bool(group.is_active),
		"changes": changes,
		"summary": audit.summarize_permission_changes(changes) or _("No changes"),
		"users_affected": users_in_group(group_name) if changes else [],
		"skipped_doctypes": skipped or [],
	}


def write_map(group_name, new_map, expected_modified=None, source=None):
	"""Replace the group's matrix with new_map (managed doctypes only) and save."""
	group = frappe.get_doc("Cloudverce User Group", group_name)
	if expected_modified and str(group.modified) != str(expected_modified):
		frappe.throw(
			_("{0} was changed by someone else after you opened it. Reload and try again.").format(group_name),
			frappe.TimestampMismatchError,
		)
	managed = set(_group_module()._get_managed_doctypes())
	modules = dict(
		frappe.get_all("DocType", filters={"name": ["in", list(new_map) or [""]]}, fields=["name", "module"], as_list=True)
	)
	# Rows for doctypes outside the current scope are kept untouched.
	rows = [r.as_dict() for r in group.permissions if r.document_type not in managed]
	for row in audit.map_to_permission_rows(new_map):
		row["module"] = modules.get(row["document_type"]) or ""
		rows.append(row)
	group.set("permissions", rows)
	if source:
		group.flags.access_log_source = source
	group.save()
	return group


# ── Whitelisted API ───────────────────────────────────────────────────────────


@frappe.whitelist()
def get_group_matrix(group_name: str):
	"""Everything the Access Studio matrix needs for one group, in one call."""
	check_manage_access(group_name)
	module = _group_module()
	group = frappe.get_doc("Cloudverce User Group", group_name)
	# Housekeeping: drop matrix rows for DocTypes that left the scope (saves only if needed).
	if (group.sync_managed_doctypes() or {}).get("changed"):
		group = frappe.get_doc("Cloudverce User Group", group_name)
	return {
		"group": group_summary(group),
		"modules": module.get_permission_matrix(),
		"permissions": {dt: sorted(p) for dt, p in audit.permission_rows_to_map(group.permissions).items()},
		"perm_names": audit.PERM_NAMES,
		"always_allowed": module.get_baseline_doctypes(),
	}


def user_info(users):
	"""{user: {fullname, image}} so the desk can show names instead of email addresses."""
	if not users:
		return {}
	rows = frappe.get_all("User", filters={"name": ["in", list(users)]}, fields=["name", "full_name", "user_image"])
	return {r.name: {"fullname": r.full_name or r.name, "image": r.user_image} for r in rows}


def group_summary(group):
	from cloudverce_utility.access import temporary

	users = users_in_group(group.name)
	return {
		"name": group.name,
		"is_admin": bool(group.is_admin),
		"is_active": bool(group.is_active),
		"company": group.company,
		"idle_timeout_minutes": group.idle_timeout_minutes,
		"description": group.group_description,
		"modified": str(group.modified),
		"users": users,
		"user_info": user_info(users),
		"user_count": len(users),
		"temporary_until": {u: str(v) for u, v in temporary.active_until(group.name).items()},
		"doctype_count": len(audit.permission_rows_to_map(group.permissions)),
		"field_rule_count": len(group.field_permissions or []),
		"field_rule_doctypes": sorted({r.document_type for r in group.field_permissions or [] if r.document_type}),
		"hidden_menu_count": len(
			audit.hidden_labels_from_json(
				frappe.db.get_value("Cloudverce User Group", group.name, "navigation_visibility_json")
			)
		),
	}


@frappe.whitelist()
def get_group_summary(group_name: str):
	"""Small read-only card for the User Group form."""
	frappe.has_permission("Cloudverce User Group", "read", doc=group_name, throw=True)
	summary = group_summary(frappe.get_doc("Cloudverce User Group", group_name))
	can_write = frappe.has_permission("Cloudverce User Group", "write", doc=group_name, throw=False)
	summary["can_manage"] = can_write and ("System Manager" in frappe.get_roles() or _studio_allowed())
	return summary


def can_open_studio():
	"""Apps screen: show the Access Studio tile to System Managers and group admins."""
	return "System Manager" in frappe.get_roles() or _studio_allowed()


def _studio_allowed():
	roles = set(frappe.get_roles())
	page_roles = set(frappe.get_all("Has Role", filters={"parenttype": "Page", "parent": "access-studio"}, pluck="role"))
	return bool(roles & page_roles)


@frappe.whitelist()
def preview_permission_changes(group_name: str, permissions: dict | str):
	check_manage_access(group_name)
	new_map, skipped = normalize_requested_map(permissions)
	return build_preview(group_name, new_map, skipped)


@frappe.whitelist(methods=["POST"])
def apply_permission_changes(group_name: str, permissions: dict | str, expected_modified: str | None = None):
	check_manage_access(group_name)
	new_map, _skipped = normalize_requested_map(permissions)
	group = write_map(group_name, new_map, expected_modified, source="Access Studio")
	return {"modified": str(group.modified)}


@frappe.whitelist()
def list_groups():
	check_manage_access()
	groups = frappe.get_list(
		"Cloudverce User Group",
		fields=["name", "is_admin", "is_active", "company", "idle_timeout_minutes", "modified"],
		order_by="name asc",
		limit_page_length=0,
	)
	for g in groups:
		g["user_count"] = len(users_in_group(g.name))
	return groups


@frappe.whitelist(methods=["POST"])
def add_users_to_group(group_name: str, users: list | str, valid_until: str | None = None, reason: str | None = None):
	"""Add people to a group (they keep their other groups).

	With valid_until the membership is temporary and ends on its own."""
	from cloudverce_utility.access import membership, temporary

	check_manage_access(group_name)
	users = frappe.parse_json(users) if isinstance(users, str) else (users or [])
	added = 0
	for user in users:
		if valid_until:
			temporary.create(user, group_name, valid_until, reason)
			added += 1
		elif membership.add(user, group_name):
			added += 1
	return {"added": added}


@frappe.whitelist(methods=["POST"])
def remove_user_from_group(group_name: str, user: str):
	from cloudverce_utility.access import membership, temporary

	check_manage_access(group_name)
	membership.remove(user, group_name)
	temporary.cancel_for(user, group_name)
	return {"removed": user}
