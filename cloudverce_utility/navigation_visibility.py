import frappe
from frappe import _

from cloudverce_utility.access_control import _get_user_group_candidates


def add_navigation_visibility_bootinfo(bootinfo):
	context = get_navigation_visibility_context(frappe.session.user)
	bootinfo.cloudverce_navigation_visibility = context


def _hidden_labels(value):
	config = frappe.parse_json(value) if value else {}
	labels = (config or {}).get("hidden_labels") or (config or {}).get("hidden") or []
	if isinstance(labels, str):
		labels = [labels]
	return {(label or "").strip() for label in labels if (label or "").strip()}


def get_navigation_visibility_context(user=None):
	"""A person in several groups sees an item if ANY of their groups shows it, the same
	way Frappe combines role permissions. So an item is hidden only when every one of
	their groups hides it."""
	user = user or frappe.session.user
	groups = get_user_groups(user)
	if not groups:
		return {"group_name": None, "groups": [], "hidden_labels": []}

	if any(g.is_admin for g in groups):
		hidden = set()
	else:
		hidden = set.intersection(*[_hidden_labels(g.navigation_visibility_json) for g in groups])

	return {
		"group_name": groups[0].name,
		"groups": [g.name for g in groups],
		"hidden_labels": sorted(hidden),
	}


def get_user_groups(user):
	"""Active Cloudverce User Groups of `user` (empty for System Managers), cached per request."""
	if not user or user == "Guest":
		return []
	cache = getattr(frappe.local, "_cvu_user_groups", None)
	if cache is None:
		cache = frappe.local._cvu_user_groups = {}
	if user in cache:
		return cache[user]

	groups = []
	if "System Manager" not in frappe.get_roles(user):
		names = list(dict.fromkeys(_get_user_group_candidates(user)))
		# Direct role assignment counts too (e.g. a group role ticked on the User form).
		direct = frappe.get_all(
			"Has Role", filters={"parent": user, "parenttype": "User"}, pluck="role"
		)
		names += [r for r in direct if r not in names]
		if names:
			groups = frappe.get_all(
				"Cloudverce User Group",
				filters={"name": ["in", names], "is_active": 1},
				fields=["name", "is_admin", "navigation_visibility_json", "idle_timeout_minutes",
					"login_after", "login_before", "allowed_ips"],
				order_by="name asc",
			)
	cache[user] = groups
	return groups


def _get_user_group(user):
	"""First active group of the user. Kept for callers that only need one."""
	groups = get_user_groups(user)
	return groups[0].name if groups else None


def _get_hidden_labels_for_user(user=None):
	"""Return set of hidden labels for the current user's group. Empty set = no restriction."""
	user = user or frappe.session.user
	# System Manager and Administrator are never restricted
	if not user or user in ("Guest",):
		return set()
	if "System Manager" in frappe.get_roles(user) or "Administrator" in frappe.get_roles(user):
		return set()

	ctx = get_navigation_visibility_context(user)
	return set(ctx.get("hidden_labels") or [])


def _nav_label_for_page(doc):
	"""Return the sidebar label used for a Page — try title then name."""
	return (doc.get("title") or doc.get("name") or "").strip()


def _nav_label_for_dashboard(doc):
	return (doc.get("dashboard_name") or doc.get("name") or "").strip()


def _nav_label_for_report(doc):
	return (doc.get("report_name") or doc.get("name") or "").strip()


@frappe.whitelist()
def check_route_access(route: str):
	"""Check if current user can access a given route slug (e.g. 'alert-center')."""
	user = frappe.session.user
	hidden = _get_hidden_labels_for_user(user)
	if not hidden:
		return {"blocked": False}

	route = (route or "").strip().lower()
	for label in hidden:
		slug = label.strip().lower().replace(" ", "-")
		# Remove non-alphanumeric except hyphens
		slug = "".join(c for c in slug if c.isalnum() or c == "-")
		if route == slug:
			return {"blocked": True, "label": label}

	return {"blocked": False}


def has_permission_page(doc, user=None, permission_type=None):
	"""Block Page access when its label is in the user's hidden_labels."""
	hidden = _get_hidden_labels_for_user(user or frappe.session.user)
	if not hidden:
		return True
	label = _nav_label_for_page(doc)
	if label and label in hidden:
		return False
	return True


def has_permission_dashboard(doc, user=None, permission_type=None):
	"""Block Dashboard access when its label is in the user's hidden_labels."""
	hidden = _get_hidden_labels_for_user(user or frappe.session.user)
	if not hidden:
		return True
	label = _nav_label_for_dashboard(doc)
	if label and label in hidden:
		return False
	return True


def has_permission_report(doc, user=None, permission_type=None):
	"""Block Report access when its label is in the user's hidden_labels."""
	hidden = _get_hidden_labels_for_user(user or frappe.session.user)
	if not hidden:
		return True
	label = _nav_label_for_report(doc)
	if label and label in hidden:
		return False
	return True


# ── Dashboard access control ────────────────────────────────────────────────
#
# CAPA FIX: Dashboard has no native `roles` table (unlike Page/Report), and its view
# loads data via get_permitted_charts()/get_permitted_cards() -- both call
# frappe.get_doc("Dashboard", ...) WITHOUT ever calling check_permission(), so the
# has_permission_dashboard hook above is never actually invoked when a Dashboard view
# opens. These two functions override the originals (see hooks.py
# override_whitelisted_methods) to add the missing check, with a message matching
# Frappe's own dynamic Report/Page phrasing ("You don't have access to <Type>: <name>").


def _check_dashboard_access(dashboard_name):
	if not frappe.has_permission("Dashboard", doc=dashboard_name):
		frappe.throw(
			_("You don't have access to Dashboard: {0}. Please contact your System Administrator.").format(
				dashboard_name
			),
			frappe.PermissionError,
		)


@frappe.whitelist()
def get_permitted_charts(dashboard_name: str):
	_check_dashboard_access(dashboard_name)
	from frappe.desk.doctype.dashboard.dashboard import get_permitted_charts as _original

	return _original(dashboard_name)


@frappe.whitelist()
def get_permitted_cards(dashboard_name: str):
	_check_dashboard_access(dashboard_name)
	from frappe.desk.doctype.dashboard.dashboard import get_permitted_cards as _original

	return _original(dashboard_name)


# ── User doctype: non-admin groups restricted to their own record ──────────
#
# get_baseline_doctypes() (cloudverce_user_group.py) grants every Cloudverce User
# Group role access to "User", but only with the reduced select/read/write columns for
# non-admin (is_admin=0) groups via BASELINE_RESTRICTED_FOR_NON_ADMIN. That controls
# which ACTIONS are allowed; these two hooks (wired in hooks.py) control WHICH ROWS —
# a non-admin user can only see/edit their own User record, never anyone else's.
# is_admin=1 groups, System Manager and Administrator are never restricted.


def _user_is_group_admin(user):
	if not user or user == "Guest":
		return False
	if "System Manager" in frappe.get_roles(user) or "Administrator" in frappe.get_roles(user):
		return True
	return any(g.is_admin for g in get_user_groups(user))


def get_permission_query_conditions_user(user=None):
	user = user or frappe.session.user
	if _user_is_group_admin(user):
		return ""
	return f"`tabUser`.name = {frappe.db.escape(user)}"


def has_permission_user(doc, user=None, permission_type=None):
	user = user or frappe.session.user
	if _user_is_group_admin(user):
		return True
	return doc.name == user


# ── Cloudverce User Group: only group Admins manage every group; a normal group's own
# users can READ (never write) only their own group's record, never anyone else's. ──


def get_permission_query_conditions_cloudverce_user_group(user=None):
	user = user or frappe.session.user
	if _user_is_group_admin(user):
		return ""
	names = [g.name for g in get_user_groups(user)]
	if not names:
		return "1=0"
	return "`tabCloudverce User Group`.name in ({})".format(", ".join(frappe.db.escape(n) for n in names))


def has_permission_cloudverce_user_group(doc, user=None, permission_type=None):
	"""Only group Admins (is_admin=1 groups, System Manager, Administrator) may write,
	update, or create a Cloudverce User Group -- this governs BOTH the doctype-level
	permission matrix and the field-level Hidden/Read Only feature, since both save
	paths funnel through this same has_permission("Cloudverce User Group", "write", ...)
	check. A normal group's own users may only READ their own group's record (see
	what permissions apply to them), never write it, and never see/read any other
	group's record.
	"""
	user = user or frappe.session.user
	if _user_is_group_admin(user):
		return True

	if permission_type and permission_type != "read":
		return False

	return doc.name in {g.name for g in get_user_groups(user)}
