"""Presets and JSON export/import of User Groups, so a tested setup can be reused on
another site (staging → production, or one client to the next).

Export format (version 1):
{
  "format": "cloudverce-access", "version": 1, "exported_on": "...", "source_site": "...",
  "groups": [{
    "group_name": "...", "group_description": "...", "is_admin": 0, "is_active": 1,
    "idle_timeout_minutes": 0,
    "permissions": {"Sales Invoice": ["read", "write", ...]},
    "field_rules": [{"doctype": "...", "fieldname": "...", "state": "Hidden" | "Read Only"}],
    "hidden_menu_items": ["..."]
  }]
}
"""

import json
import os

import frappe
from frappe import _

from cloudverce_utility.access import audit
from cloudverce_utility.access.permissions import (
	build_preview,
	check_manage_access,
	current_map,
	normalize_requested_map,
	write_map,
)

EXPORT_FORMAT = "cloudverce-access"
EXPORT_VERSION = 1
PRESET_DIR = os.path.join(os.path.dirname(__file__), "presets")
GROUP_FIELDS = (
	"group_description",
	"is_admin",
	"is_active",
	"idle_timeout_minutes",
	"login_after",
	"login_before",
	"allowed_ips",
)


def _group_module():
	from cloudverce_utility.cloudverce_utility.doctype.cloudverce_user_group import cloudverce_user_group

	return cloudverce_user_group


# ── Presets ───────────────────────────────────────────────────────────────────


def load_presets():
	presets = {}
	for filename in sorted(os.listdir(PRESET_DIR)):
		if filename.endswith(".json"):
			# nosemgrep: frappe-security-file-traversal -- fixed folder inside the app, names come from os.listdir
			with open(os.path.join(PRESET_DIR, filename)) as f:
				presets[filename[:-5]] = json.load(f)
	for hook_path in frappe.get_hooks("cloudverce_access_presets"):
		# Other apps can ship presets: hooks.py → cloudverce_access_presets = ["my_app.presets.get"]
		presets.update(frappe.get_attr(hook_path)() or {})
	return presets


def _get_preset(preset):
	presets = load_presets()
	if preset not in presets:
		frappe.throw(_("Preset {0} not found").format(preset))
	return presets[preset]


def _preset_target_map(group_name, preset, mode):
	if mode not in ("merge", "replace"):
		frappe.throw(_("Mode must be 'merge' or 'replace'"))
	requested, skipped = normalize_requested_map(_get_preset(preset)["permissions"])
	if mode == "replace":
		return requested, skipped
	merged = {dt: set(p) for dt, p in current_map(group_name).items()}
	for dt, perms in requested.items():
		merged[dt] = merged.get(dt, set()) | perms
	return merged, skipped


@frappe.whitelist()
def list_presets():
	check_manage_access()
	managed = set(_group_module()._get_managed_doctypes())
	result = []
	for key, preset in load_presets().items():
		doctypes = list(preset.get("permissions") or {})
		result.append(
			{
				"name": key,
				"title": preset.get("title") or key,
				"description": preset.get("description") or "",
				"doctypes": doctypes,
				"available": [dt for dt in doctypes if dt in managed],
				"missing": [dt for dt in doctypes if dt not in managed],
			}
		)
	return result


@frappe.whitelist()
def preview_preset(group_name: str, preset: str, mode: str = "merge"):
	check_manage_access(group_name)
	target, skipped = _preset_target_map(group_name, preset, mode)
	return build_preview(group_name, target, skipped)


@frappe.whitelist(methods=["POST"])
def apply_preset(group_name: str, preset: str, mode: str = "merge", expected_modified: str | None = None):
	check_manage_access(group_name)
	target, skipped = _preset_target_map(group_name, preset, mode)
	title = _get_preset(preset).get("title") or preset
	group = write_map(group_name, target, expected_modified, source=_("preset {0}, {1}").format(title, mode))
	audit.log(group_name, "Preset Applied", _("{0} ({1})").format(title, mode), {"skipped_doctypes": skipped})
	return {"modified": str(group.modified), "skipped_doctypes": skipped}


# ── Export ────────────────────────────────────────────────────────────────────


def export_group(group_name):
	group = frappe.get_doc("Cloudverce User Group", group_name)
	return {
		"group_name": group.name,
		**{f: group.get(f) for f in GROUP_FIELDS},
		"permissions": {dt: sorted(p) for dt, p in audit.permission_rows_to_map(group.permissions).items()},
		"field_rules": [
			{"doctype": r.document_type, "fieldname": r.fieldname, "state": r.field_state}
			for r in group.field_permissions or []
		],
		"hidden_menu_items": audit.hidden_labels_from_json(
			frappe.db.get_value("Cloudverce User Group", group.name, "navigation_visibility_json")
		),
	}


@frappe.whitelist()
def export_groups(group_names: list | str | None = None):
	check_manage_access()
	names = frappe.parse_json(group_names) if group_names else None
	if not names:
		names = frappe.get_all("Cloudverce User Group", pluck="name", order_by="name asc")
	groups = []
	for name in names:
		check_manage_access(name)
		groups.append(export_group(name))
	return {
		"format": EXPORT_FORMAT,
		"version": EXPORT_VERSION,
		"exported_on": str(frappe.utils.now_datetime()),
		"source_site": frappe.local.site,
		"groups": groups,
	}


# ── Import ────────────────────────────────────────────────────────────────────


def _parse_payload(payload):
	data = frappe.parse_json(payload) if isinstance(payload, str) else payload
	if not isinstance(data, dict) or data.get("format") != EXPORT_FORMAT:
		frappe.throw(_("This file is not a CloudVerce access export."))
	if frappe.utils.cint(data.get("version")) > EXPORT_VERSION:
		frappe.throw(_("This file was exported by a newer version of CloudVerce Utility. Update the app first."))
	groups = data.get("groups") or []
	for g in groups:
		if not (g.get("group_name") or "").strip():
			frappe.throw(_("Every group in the file needs a group_name"))
	return groups


@frappe.whitelist()
def preview_import(payload: dict | str):
	check_manage_access()
	result = []
	for g in _parse_payload(payload):
		name = g["group_name"].strip()
		requested, skipped = normalize_requested_map(g.get("permissions") or {})
		exists = bool(frappe.db.exists("Cloudverce User Group", name))
		before = current_map(name) if exists else {}
		changes = audit.diff_permissions(before, requested)
		result.append(
			{
				"group": name,
				"exists": exists,
				"is_admin": bool(frappe.utils.cint(g.get("is_admin"))),
				"changes": changes,
				"summary": audit.summarize_permission_changes(changes) or _("No permission changes"),
				"field_rules": len(g.get("field_rules") or []),
				"hidden_menu_items": len(g.get("hidden_menu_items") or []),
				"skipped_doctypes": skipped,
			}
		)
	return result


@frappe.whitelist(methods=["POST"])
def import_groups(payload: dict | str, overwrite: int = 0):
	check_manage_access()
	return _import(_parse_payload(payload), frappe.utils.cint(overwrite))


def _import(groups, overwrite=0, source="import", note=None):
	module = _group_module()
	imported, skipped_groups = [], []

	for g in groups:
		name = g["group_name"].strip()
		exists = frappe.db.exists("Cloudverce User Group", name)
		if exists and not overwrite:
			skipped_groups.append(name)
			continue

		if exists:
			group = frappe.get_doc("Cloudverce User Group", name)
			for f in GROUP_FIELDS:
				if f in g:
					group.set(f, g[f])
			group.flags.access_log_source = source
			group.save()
		else:
			group = frappe.get_doc(
				{"doctype": "Cloudverce User Group", "group_name": name, **{f: g[f] for f in GROUP_FIELDS if f in g}}
			)
			group.flags.access_log_source = source
			group.insert()

		requested, skipped_doctypes = normalize_requested_map(g.get("permissions") or {})
		write_map(name, requested, source=source)

		rules_by_doctype = {}
		for rule in g.get("field_rules") or []:
			rules_by_doctype.setdefault(rule.get("doctype"), []).append(
				{
					"fieldname": rule.get("fieldname"),
					"hidden": rule.get("state") == "Hidden",
					"read_only": rule.get("state") == "Read Only",
				}
			)
		managed = set(module._get_managed_doctypes())
		for doctype, rows in rules_by_doctype.items():
			if doctype in managed:
				module.save_field_permissions(name, doctype, frappe.as_json(rows))

		if "hidden_menu_items" in g and not frappe.db.get_value("Cloudverce User Group", name, "is_admin"):
			module.set_navigation_visibility(name, frappe.as_json(g.get("hidden_menu_items") or []))

		if source == "import":
			audit.log(name, "Imported", note or _("Imported from file"), {"skipped_doctypes": skipped_doctypes})
		imported.append({"group": name, "skipped_doctypes": skipped_doctypes})

	return {"imported": imported, "skipped_existing": skipped_groups}


@frappe.whitelist(methods=["POST"])
def duplicate_group(group_name: str, new_name: str):
	"""Copy a group's settings, access, field rules and menu into a new group (without its people)."""
	check_manage_access()
	check_manage_access(group_name)
	new_name = (new_name or "").strip()
	if not new_name:
		frappe.throw(_("Give the new group a name"))
	if frappe.db.exists("Cloudverce User Group", new_name) or frappe.db.exists("Role", new_name):
		frappe.throw(_("{0} already exists. Pick another name.").format(new_name))
	data = export_group(group_name)
	data["group_name"] = new_name
	result = _import([data], source=_("copied from {0}").format(group_name))
	return {"name": new_name, "skipped_doctypes": result["imported"][0]["skipped_doctypes"]}
