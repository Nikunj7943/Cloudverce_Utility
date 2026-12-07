"""Sign-in hours and allowed IP addresses per User Group.

Rules for someone in several groups: allowed if ANY of their groups allows it (a group
with no hours set allows any time; a group with no IPs set allows any address). System
Managers and Administrator are never limited, so an admin can always get in to fix a
wrong setting.

Enforced twice:
- at sign-in (on_login hook), with a clear message,
- on every request (before_request hook, cached per user), so a session that runs past
  the allowed hours, or moves to another network, is signed out.
"""

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

CACHE_TTL = 300  # seconds


def parse_ips(value):
	return [p.strip() for p in (value or "").replace(",", "\n").splitlines() if p.strip()]


def get_policy(user):
	"""{"windows": [(after, before), ...] or None, "ips": [...] or None}. None = unlimited."""
	key = f"cvu_login_policy:{user}"
	cached = frappe.cache.get_value(key)
	if cached is not None:
		return cached

	from cloudverce_utility.navigation_visibility import get_user_groups

	groups = get_user_groups(user)
	policy = {"windows": None, "ips": None}
	if groups:
		windows, ips = [], []
		any_time, any_ip = False, False
		for g in groups:
			after, before = cint(g.get("login_after")), cint(g.get("login_before"))
			if not after and not before:
				any_time = True
			else:
				windows.append((after, before or 24))
			group_ips = parse_ips(g.get("allowed_ips"))
			if group_ips:
				ips.extend(group_ips)
			else:
				any_ip = True
		policy = {"windows": None if any_time else windows, "ips": None if any_ip else sorted(set(ips))}

	frappe.cache.set_value(key, policy, expires_in_sec=CACHE_TTL)
	return policy


def hour_allowed(windows, hour):
	return windows is None or any(after <= hour < before for after, before in windows)


def ip_allowed(ips, ip):
	return ips is None or bool(ip and any(ip.startswith(prefix) for prefix in ips))


def is_exempt(user):
	return not user or user in ("Administrator", "Guest") or "System Manager" in frappe.get_roles(user)


def check(user, ip=None, hour=None):
	"""Return a reason string if `user` may not be signed in now, else None."""
	if is_exempt(user):
		return None
	policy = get_policy(user)
	hour = now_datetime().hour if hour is None else hour
	if not hour_allowed(policy["windows"], hour):
		spans = ", ".join(f"{a:02d}:00-{b:02d}:00" for a, b in policy["windows"])
		return _("You can only sign in between {0}.").format(spans)
	if not ip_allowed(policy["ips"], ip):
		return _("Sign-in is not allowed from this location ({0}).").format(ip or _("unknown"))
	return None


# ── Hooks ─────────────────────────────────────────────────────────────────────


def on_login(login_manager):
	user = getattr(login_manager, "user", None)
	# An admin impersonating someone is not that person signing in; don't block it.
	current = frappe.session.user if getattr(frappe.local, "session", None) else None
	if current and current not in ("Guest", user) and is_exempt(current):
		return
	reason = check(user, frappe.local.request_ip)
	if reason:
		frappe.throw(reason, frappe.AuthenticationError)


def before_request():
	user = frappe.session.user if getattr(frappe.local, "session", None) else None
	if not user or user == "Guest" or is_exempt(user):
		return
	reason = check(user, frappe.local.request_ip)
	if not reason:
		return
	from frappe.sessions import clear_sessions

	clear_sessions(user, force=True)
	frappe.local.session.user = "Guest"
	frappe.throw(reason, frappe.SessionExpired)
