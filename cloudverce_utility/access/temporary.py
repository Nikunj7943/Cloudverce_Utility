"""Temporary access: group membership that ends on its own."""

import frappe
from frappe import _
from frappe.utils import format_datetime, get_datetime, now_datetime

from cloudverce_utility.access import audit, membership

DOCTYPE = "Cloudverce Temporary Access"


def grant(user, group):
	"""Called when an Active Temporary Access record is created."""
	if membership.is_member(user, group):
		frappe.throw(
			_("{0} is already a permanent member of {1}. Remove them first to give time-limited access.").format(
				user, group
			)
		)
	membership.add(user, group, log=False)


def create(user, group, valid_until, reason=None):
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"user": user,
			"user_group": group,
			"valid_until": get_datetime(valid_until),
			"reason": reason,
		}
	)
	doc.insert(ignore_permissions=True)
	audit.log(
		group,
		"People Added",
		_("{0} was added to the group until {1}").format(user, format_datetime(doc.valid_until)),
		{"users": [user], "valid_until": str(doc.valid_until)},
	)
	return doc


def revoke(doc, status):
	"""End a temporary membership now. status is Expired or Cancelled."""
	if status == "Expired":
		summary = _("Temporary access for {0} ended on {1}").format(doc.user, format_datetime(doc.valid_until))
		membership.remove(doc.user, doc.user_group, action="Access Expired", summary=summary)
	else:
		membership.remove(doc.user, doc.user_group)
	frappe.db.set_value(DOCTYPE, doc.name, "status", status, update_modified=False)


def cancel_for(user, group):
	"""Someone was removed by hand: mark any open temporary record as Cancelled."""
	for name in frappe.get_all(DOCTYPE, filters={"user": user, "user_group": group, "status": "Active"}, pluck="name"):
		frappe.db.set_value(DOCTYPE, name, "status", "Cancelled", update_modified=False)


def active_until(group):
	"""{user: valid_until} for people whose membership in group is temporary."""
	rows = frappe.get_all(
		DOCTYPE,
		filters={"user_group": group, "status": "Active"},
		fields=["user", "valid_until"],
	)
	return {r.user: r.valid_until for r in rows}


def expire_due():
	"""Hourly scheduler job."""
	due = frappe.get_all(
		DOCTYPE,
		filters={"status": "Active", "valid_until": ["<=", now_datetime()]},
		fields=["name", "user", "user_group", "valid_until"],
	)
	for row in due:
		try:
			if frappe.db.exists("User", row.user) and frappe.db.exists("Cloudverce User Group", row.user_group):
				revoke(row, "Expired")
			else:
				frappe.db.set_value(DOCTYPE, row.name, "status", "Expired", update_modified=False)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"Cloudverce: could not end temporary access {row.name}")
