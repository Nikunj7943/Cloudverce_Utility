"""Weekly Access Digest: one short email about the last 7 days of access changes."""

import frappe
from frappe import _
from frappe.utils import add_days, escape_html, format_datetime, get_url, now_datetime

SETTINGS = "Cloudverce Utility Settings"


def collect(days=7):
	"""Everything the email shows, as plain data (also used by tests)."""
	now = now_datetime()
	since = add_days(now, -days)
	logs = frappe.get_all(
		"Cloudverce Access Log",
		filters={"changed_on": [">=", since]},
		fields=["user_group", "action", "summary", "changed_by", "changed_on"],
		order_by="changed_on desc",
	)
	by_group = {}
	for row in logs:
		by_group.setdefault(row.user_group or _("(no group)"), []).append(row)

	ending = frappe.get_all(
		"Cloudverce Temporary Access",
		filters={"status": "Active", "valid_until": ["between", [now, add_days(now, days)]]},
		fields=["user", "user_group", "valid_until"],
		order_by="valid_until asc",
	)
	return {
		"since": since,
		"until": now,
		"change_count": len(logs),
		"groups": by_group,
		"ending_soon": ending,
		"group_count": frappe.db.count("Cloudverce User Group", {"is_active": 1}),
	}


def recipients():
	raw = frappe.db.get_single_value(SETTINGS, "digest_recipients") or ""
	emails = [e.strip() for e in raw.replace(",", "\n").splitlines() if e.strip()]
	if emails:
		return emails
	from frappe.utils.user import get_users_with_role

	return [u for u in get_users_with_role("System Manager") if u not in ("Administrator", "Guest")]


def render(data):
	studio = get_url("/app/access-studio")
	parts = [
		f"<p>{escape_html(_('Here is what changed in user access over the last 7 days.'))}</p>",
		f"<p><b>{data['change_count']}</b> {escape_html(_('change(s)'))} · "
		f"<b>{data['group_count']}</b> {escape_html(_('active group(s)'))}</p>",
	]
	if not data["change_count"]:
		parts.append(f"<p>{escape_html(_('No access changes this week.'))}</p>")
	for group, rows in sorted(data["groups"].items()):
		parts.append(f"<h4 style='margin:16px 0 4px'>{escape_html(group)}</h4><ul style='margin:0;padding-left:18px'>")
		for r in rows[:15]:
			parts.append(
				f"<li>{escape_html(_(r.action))}: {escape_html(r.summary or '')} "
				f"<span style='color:#888'>— {escape_html(r.changed_by or '')}, {escape_html(format_datetime(r.changed_on))}</span></li>"
			)
		if len(rows) > 15:
			parts.append(f"<li style='color:#888'>{escape_html(_('and {0} more').format(len(rows) - 15))}</li>")
		parts.append("</ul>")
	if data["ending_soon"]:
		parts.append(f"<h4 style='margin:16px 0 4px'>{escape_html(_('Time-limited access ending this week'))}</h4><ul style='margin:0;padding-left:18px'>")
		for r in data["ending_soon"]:
			parts.append(
				f"<li>{escape_html(r.user)} — {escape_html(r.user_group)}, "
				f"{escape_html(_('ends {0}').format(format_datetime(r.valid_until)))}</li>"
			)
		parts.append("</ul>")
	parts.append(f"<p style='margin-top:16px'><a href='{studio}'>{escape_html(_('Open Access Studio'))}</a></p>")
	return "".join(parts)


def send_weekly_digest(force=False):
	"""Weekly scheduler job. force=True sends even if the setting is off (used by the button)."""
	if not force and not frappe.db.get_single_value(SETTINGS, "enable_weekly_digest"):
		return None
	to = recipients()
	if not to:
		return None
	data = collect()
	frappe.sendmail(
		recipients=to,
		subject=_("Weekly access digest: {0} change(s)").format(data["change_count"]),
		message=render(data),
		header=[_("Weekly Access Digest"), "blue"],
	)
	return to


@frappe.whitelist(methods=["POST"])
def send_now():
	frappe.only_for("System Manager")
	to = send_weekly_digest(force=True)
	if not to:
		frappe.throw(_("Nobody to send it to. Add an address under Send To."))
	return to
