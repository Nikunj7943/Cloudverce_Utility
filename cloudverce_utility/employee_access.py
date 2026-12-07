"""Optional Employee → User login automation (requires HRMS).

Off by default. Enabled from Cloudverce Utility Settings > Employee Login Automation,
which also creates the two Employee custom fields this needs.

Behaviour when an Employee has "Application Access" ticked:
- a User is created from Company Email (or an existing one is re-enabled and linked),
- the selected Cloudverce User Group is assigned through its Role Profile,
- Frappe's own welcome email is sent, carrying a set-password link (no password is
  ever generated or emailed in plain text),
- with "Create User Permission" on, the User is restricted to the Employee's Company.

Unticking "Application Access", or deleting the Employee, DISABLES the User instead of
deleting it, so documents, comments and the audit trail stay intact.
"""

import frappe
from frappe import _

ACCESS_FIELD = "custom_application_access"
GROUP_FIELD = "custom_role_profile"
PROTECTED_USERS = ("Administrator", "Guest")


def ensure_employee_custom_fields():
	if not frappe.db.exists("DocType", "Employee"):
		frappe.throw(_("Employee Login Automation needs the HRMS app (Employee DocType not found)."))

	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(
		{
			"Employee": [
				{
					"fieldname": "cvu_access_section",
					"fieldtype": "Section Break",
					"label": _("Application Access"),
					"insert_after": "create_user_permission",
				},
				{
					"fieldname": ACCESS_FIELD,
					"fieldtype": "Check",
					"label": _("Application Access"),
					"description": _("Create or enable this Employee's login. Unticking disables it."),
					"insert_after": "cvu_access_section",
				},
				{
					"fieldname": GROUP_FIELD,
					"fieldtype": "Link",
					"options": "Cloudverce User Group",
					"label": _("User Group"),
					"depends_on": f"eval:doc.{ACCESS_FIELD}",
					"mandatory_depends_on": f"eval:doc.{ACCESS_FIELD}",
					"insert_after": ACCESS_FIELD,
				},
			]
		},
		update=True,
	)


def _settings():
	if not frappe.db.exists("DocType", "Cloudverce Utility Settings"):
		return None
	return frappe.get_cached_doc("Cloudverce Utility Settings")


def _active(doc):
	settings = _settings()
	return bool(settings and settings.enable_employee_user_automation and doc.meta.has_field(ACCESS_FIELD))


# ── Hooks (wired in hooks.py) ─────────────────────────────────────────────────


def before_save(doc, method=None):
	if not _active(doc):
		return

	if doc.get(ACCESS_FIELD):
		if not doc.company_email:
			frappe.throw(_("<b>Company Email</b> is required for Application Access."))
		if not doc.first_name:
			frappe.throw(_("<b>First Name</b> is required for Application Access."))
		# Only ever switched ON here: an admin who later unticks it on purpose is respected.
		if doc.meta.has_field("create_user_permission") and not doc.create_user_permission:
			doc.create_user_permission = 1
	elif doc.user_id and doc.has_value_changed(ACCESS_FIELD):
		_disable_user(doc.user_id)


def on_update(doc, method=None):
	if not _active(doc) or not doc.get(ACCESS_FIELD):
		return

	user_email = doc.company_email.strip()
	group = doc.get(GROUP_FIELD)

	if frappe.db.exists("User", user_email):
		user = frappe.get_doc("User", user_email)
		changed = False
		if not user.enabled:
			user.enabled = 1
			changed = True
		if group and _assign_group(user, group):
			changed = True
		if changed:
			user.save(ignore_permissions=True)
			frappe.msgprint(_("Login {0} updated.").format(frappe.bold(user_email)), alert=True, indicator="green")
	else:
		_create_user(doc, user_email, group)

	if doc.user_id != user_email:
		frappe.db.set_value("Employee", doc.name, "user_id", user_email)
		doc.user_id = user_email

	if doc.get("create_user_permission"):
		_restrict_to_company(user_email, doc)


def on_trash(doc, method=None):
	if _active(doc) and doc.user_id:
		_disable_user(doc.user_id)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _create_user(doc, user_email, group):
	settings = _settings()
	user = frappe.new_doc("User")
	user.email = user_email
	user.first_name = doc.first_name
	user.last_name = doc.last_name
	user.enabled = 1
	user.user_type = "System User"
	# Frappe's own welcome email: contains a one-time set-password link.
	user.send_welcome_email = 1
	if group:
		_assign_group(user, group)
	if settings and settings.employee_module_profile:
		user.module_profile = settings.employee_module_profile
	user.insert(ignore_permissions=True)
	frappe.msgprint(
		_("Login created for {0}. A set-password email has been queued.").format(frappe.bold(user_email)),
		alert=True,
		indicator="green",
	)


def _assign_group(user, group, replace=True):
	"""Give the User the group's Role Profile. Returns True if anything changed.

	replace=True makes it the person's only group (Employee automation);
	replace=False adds it next to the groups they already have.
	"""
	from cloudverce_utility.role_profile_sync import ensure_role_profile_for_role

	profile = frappe.db.get_value("Role Profile", {"role_profile": group}, "name") or ensure_role_profile_for_role(group)
	if not profile:
		frappe.throw(_("User Group {0} has no Role Profile yet. Save the group once and retry.").format(group))

	current = [row.role_profile for row in (user.get("role_profiles") or [])]
	if replace:
		if current == [profile]:
			return False
		user.set("role_profiles", [{"role_profile": profile}])
		return True
	if profile in current:
		return False
	user.append("role_profiles", {"role_profile": profile})
	return True


def _disable_user(user_id):
	if user_id in PROTECTED_USERS or not frappe.db.exists("User", user_id):
		return
	user = frappe.get_doc("User", user_id)
	if not user.enabled:
		return
	user.enabled = 0
	user.save(ignore_permissions=True)
	frappe.msgprint(
		_("Login {0} has been disabled.").format(frappe.bold(user_id)), alert=True, indicator="orange"
	)


def _restrict_to_company(user_email, doc):
	if not doc.get("company"):
		return
	if not frappe.db.exists(
		"User Permission", {"user": user_email, "allow": "Company", "for_value": doc.company}
	):
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user_email,
				"allow": "Company",
				"for_value": doc.company,
				"apply_to_all_doctypes": 1,
			}
		).insert(ignore_permissions=True)

	# Keep the end state Company-only: drop the Employee-type permission core HRMS adds.
	for name in frappe.get_all(
		"User Permission",
		filters={"user": user_email, "allow": "Employee", "for_value": doc.name},
		pluck="name",
	):
		frappe.delete_doc("User Permission", name, ignore_permissions=True)
