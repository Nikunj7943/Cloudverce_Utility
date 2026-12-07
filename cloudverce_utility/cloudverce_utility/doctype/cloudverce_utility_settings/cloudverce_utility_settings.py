# Copyright (c) 2026, Nikunj Parmar and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class CloudverceUtilitySettings(Document):
	def validate(self):
		seen = set()
		for row in self.get("always_allowed_doctypes") or []:
			if row.document_type in seen:
				frappe.throw(frappe._("{0} is listed more than once in Always-Allowed DocTypes").format(row.document_type))
			seen.add(row.document_type)
			meta = frappe.db.get_value("DocType", row.document_type, ["istable", "issingle"], as_dict=True)
			if meta and meta.istable:
				frappe.throw(frappe._("{0} is a child table and cannot be granted directly").format(row.document_type))

	def on_update(self):
		# Scope changed → drop the per-request caches so the next request re-detects
		# managed modules/doctypes. Also clear bootinfo so users pick up new visibility.
		for attr in (
			"_cloudverce_managed_modules_cache",
			"_cloudverce_managed_doctypes_cache",
			"_cloudverce_shortcut_doctypes_cache",
		):
			if hasattr(frappe.local, attr):
				delattr(frappe.local, attr)
		frappe.clear_cache()

		self._sync_always_allowed_doctypes()
		self._sync_employee_automation()

	def _sync_always_allowed_doctypes(self):
		from cloudverce_utility.cloudverce_utility.doctype.cloudverce_user_group.cloudverce_user_group import (
			_ensure_baseline_group_permissions,
			_ensure_protected_role_permissions,
			get_baseline_doctypes,
			revoke_baseline_doctypes,
		)

		before = self.get_doc_before_save()
		old = {r.document_type for r in (before.get("always_allowed_doctypes") if before else None) or []}
		new = {r.document_type for r in (self.get("always_allowed_doctypes") or [])}
		if old == new:
			return
		revoke_baseline_doctypes(sorted(old - new))
		_ensure_baseline_group_permissions()
		_ensure_protected_role_permissions(get_baseline_doctypes())

	def _sync_employee_automation(self):
		if self.enable_employee_user_automation:
			from cloudverce_utility.employee_access import ensure_employee_custom_fields

			ensure_employee_custom_fields()
