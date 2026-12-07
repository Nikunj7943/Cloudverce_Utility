"""Access Change Log: who changed which group's access, when, and exactly what.

The diff helpers are pure functions (no DB) so they are reused by the preview API and
unit-tested directly.
"""

import frappe
from frappe import _

# Child-table fieldname → short permission name shown to people.
PERM_FIELDS = {
	"perm_select": "select",
	"perm_read": "read",
	"perm_write": "write",
	"perm_create": "create",
	"perm_delete": "delete",
	"perm_submit": "submit",
	"perm_cancel": "cancel",
	"perm_amend": "amend",
	"perm_print": "print",
	"perm_email": "email",
	"perm_report": "report",
	"perm_import": "import",
	"perm_export": "export",
}
PERM_NAMES = list(PERM_FIELDS.values())
SETTINGS_FIELDS = (
	"is_admin",
	"is_active",
	"company",
	"idle_timeout_minutes",
	"group_description",
	"login_after",
	"login_before",
	"allowed_ips",
)


# ── Pure diff helpers ─────────────────────────────────────────────────────────


def _get(row, key):
	return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def permission_rows_to_map(rows):
	"""[{document_type, perm_read: 1, ...}] → {doctype: set("read", ...)}; empty rows dropped."""
	result = {}
	for row in rows or []:
		doctype = (_get(row, "document_type") or "").strip()
		if not doctype:
			continue
		perms = {name for field, name in PERM_FIELDS.items() if _get(row, field)}
		if perms:
			result[doctype] = perms
	return result


def map_to_permission_rows(perm_map):
	"""{doctype: iterable of names} → child rows (inverse of permission_rows_to_map)."""
	rows = []
	for doctype in sorted(perm_map):
		perms = set(perm_map[doctype] or [])
		unknown = perms - set(PERM_NAMES)
		if unknown:
			frappe.throw(_("Unknown permission(s) {0} for {1}").format(", ".join(sorted(unknown)), doctype))
		if perms:
			rows.append(
				{"document_type": doctype, **{f: int(n in perms) for f, n in PERM_FIELDS.items()}}
			)
	return rows


def diff_permissions(before, after):
	"""Compare two {doctype: set(perms)} maps. Returns changed doctypes only:
	[{"doctype", "granted": [...], "revoked": [...]}], sorted by doctype."""
	changes = []
	for doctype in sorted(set(before) | set(after)):
		old = set(before.get(doctype) or ())
		new = set(after.get(doctype) or ())
		if old == new:
			continue
		changes.append(
			{
				"doctype": doctype,
				"granted": [p for p in PERM_NAMES if p in new - old],
				"revoked": [p for p in PERM_NAMES if p in old - new],
			}
		)
	return changes


def field_rules_to_map(rows):
	return {
		(_get(r, "document_type"), _get(r, "fieldname")): _get(r, "field_state")
		for r in rows or []
		if _get(r, "document_type") and _get(r, "fieldname") and _get(r, "field_state")
	}


def diff_field_rules(before, after):
	"""Compare {(doctype, fieldname): state} maps. state None = default (visible, editable)."""
	changes = []
	for key in sorted(set(before) | set(after)):
		old, new = before.get(key), after.get(key)
		if old != new:
			changes.append(
				{"doctype": key[0], "fieldname": key[1], "from": old or "Default", "to": new or "Default"}
			)
	return changes


def diff_hidden_labels(before, after):
	before, after = set(before or []), set(after or [])
	return {"hidden": sorted(after - before), "shown": sorted(before - after)}


def summarize_permission_changes(changes):
	if not changes:
		return ""
	granted = sum(len(c["granted"]) for c in changes)
	revoked = sum(len(c["revoked"]) for c in changes)
	return _("{0} DocType(s) changed: {1} permission(s) granted, {2} revoked").format(
		len(changes), granted, revoked
	)


def hidden_labels_from_json(value):
	config = frappe.parse_json(value) if value else {}
	labels = (config or {}).get("hidden_labels") or []
	return [labels] if isinstance(labels, str) else list(labels)


# ── Writing log entries ───────────────────────────────────────────────────────


def log(user_group, action, summary, changes=None):
	if not frappe.db.exists("DocType", "Cloudverce Access Log"):
		return
	entry = frappe.get_doc(
		{
			"doctype": "Cloudverce Access Log",
			"user_group": user_group,
			"action": action,
			"summary": summary,
			"changes": frappe.as_json(changes or {}),
			"changed_by": frappe.session.user,
			"changed_on": frappe.utils.now_datetime(),
		}
	)
	entry.insert(ignore_permissions=True)
	return entry.name


def log_group_update(doc):
	"""Called from Cloudverce User Group.on_update. Writes one entry per kind of change."""
	if doc.flags.get("skip_access_log"):
		return
	before = doc.get_doc_before_save()
	source = doc.flags.get("access_log_source")
	suffix = f" ({source})" if source else ""

	if before is None:
		perms = permission_rows_to_map(doc.permissions)
		log(
			doc.name,
			"Group Created",
			_("Group created{0}").format(suffix)
			+ (f"; {summarize_permission_changes(diff_permissions({}, perms))}" if perms else ""),
			{"permissions": diff_permissions({}, perms), "is_admin": doc.is_admin},
		)
		return

	settings_changes = {
		f: {"from": before.get(f), "to": doc.get(f)}
		for f in SETTINGS_FIELDS
		if (before.get(f) or None) != (doc.get(f) or None)
	}
	if settings_changes:
		log(
			doc.name,
			"Group Settings Changed",
			_("Changed: {0}{1}").format(", ".join(settings_changes), suffix),
			settings_changes,
		)

	perm_changes = diff_permissions(
		permission_rows_to_map(before.permissions), permission_rows_to_map(doc.permissions)
	)
	if perm_changes:
		log(doc.name, "Permissions Changed", summarize_permission_changes(perm_changes) + suffix, perm_changes)

	field_changes = diff_field_rules(
		field_rules_to_map(before.field_permissions), field_rules_to_map(doc.field_permissions)
	)
	if field_changes:
		log(
			doc.name,
			"Field Rules Changed",
			_("{0} field rule(s) changed{1}").format(len(field_changes), suffix),
			field_changes,
		)


def log_menu_change(group_name, before_json, after_json):
	diff = diff_hidden_labels(hidden_labels_from_json(before_json), hidden_labels_from_json(after_json))
	if not diff["hidden"] and not diff["shown"]:
		return
	log(
		group_name,
		"Menu Visibility Changed",
		_("{0} item(s) hidden, {1} shown").format(len(diff["hidden"]), len(diff["shown"])),
		diff,
	)


@frappe.whitelist()
def get_activity(group_name: str | None = None, limit: int = 50):
	"""Latest Access Change Log entries, for one group or all of them."""
	from cloudverce_utility.access.permissions import check_manage_access

	check_manage_access(group_name if group_name and frappe.db.exists("Cloudverce User Group", group_name) else None)
	filters = {"user_group": group_name} if group_name else {}
	return frappe.get_all(
		"Cloudverce Access Log",
		filters=filters,
		fields=["name", "user_group", "action", "summary", "changes", "changed_by", "changed_on"],
		order_by="changed_on desc",
		limit=min(frappe.utils.cint(limit) or 50, 500),
	)
