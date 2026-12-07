"""Adding people to and removing them from User Groups.

A person can be in several groups. Membership is stored the Frappe way: the group's
Role Profile on the User, so the roles are the union of every group they are in.
"""

import frappe
from frappe import _

from cloudverce_utility.access import audit


def check_target_user(user):
	if user in ("Administrator", "Guest") or "System Manager" in frappe.get_roles(user):
		frappe.throw(
			_("{0} is a System Manager. System Managers are not managed by User Groups.").format(user)
		)


def _profile_for(group):
	return frappe.db.get_value("Role Profile", {"role_profile": group}, "name") or group


def is_member(user, group):
	profile = _profile_for(group)
	return bool(
		frappe.db.exists("User Role Profile", {"parent": user, "parenttype": "User", "role_profile": profile})
	)


def add(user, group, log=True):
	"""Add one person to a group, keeping their other groups. Returns True if they were added."""
	from cloudverce_utility.employee_access import _assign_group

	check_target_user(user)
	doc = frappe.get_doc("User", user)
	if not _assign_group(doc, group, replace=False):
		return False
	doc.save(ignore_permissions=True)
	if log:
		audit.log(group, "People Added", _("{0} was added to the group").format(user), {"users": [user]})
	return True


def remove(user, group, action="People Removed", summary=None):
	"""Take one person out of a group. Returns True if they were a member."""
	check_target_user(user)
	doc = frappe.get_doc("User", user)
	profile = _profile_for(group)
	before = len(doc.get("role_profiles") or [])
	doc.set("role_profiles", [r for r in doc.get("role_profiles") or [] if r.role_profile != profile])
	changed = len(doc.get("role_profiles") or []) != before
	if doc.get("role_profile_name") == profile:
		doc.role_profile_name = None
		changed = True
	if any(r.role == group for r in doc.get("roles") or []):
		doc.set("roles", [r for r in doc.get("roles") or [] if r.role != group])
		changed = True
	if not changed:
		return False
	doc.save(ignore_permissions=True)
	audit.log(group, action, summary or _("{0} was removed from the group").format(user), {"users": [user]})
	return True
