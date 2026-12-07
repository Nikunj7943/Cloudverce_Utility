"""Per-group idle sign-out.

For a user: the SHORTEST idle time among their groups that set one; if none of their
groups sets one, Settings' Default; 0 means no idle sign-out. (Shortest, because this
is a security limit, unlike access, where the most generous group wins.)

The sign-out runs in the browser. The site's Session Expiry (System Settings) is still
what the server enforces, so keep that at least as long as the longest group time.
"""

import frappe
from frappe.utils import cint


def get_idle_timeout_seconds(user=None):
	user = user or frappe.session.user
	if not user or user == "Guest":
		return 0

	from cloudverce_utility.navigation_visibility import get_user_groups

	minutes = [cint(g.idle_timeout_minutes) for g in get_user_groups(user) if cint(g.idle_timeout_minutes) > 0]
	if minutes:
		return min(minutes) * 60

	if frappe.db.exists("DocType", "Cloudverce Utility Settings"):
		default = cint(frappe.db.get_single_value("Cloudverce Utility Settings", "default_idle_timeout_minutes"))
		return max(default, 0) * 60
	return 0
