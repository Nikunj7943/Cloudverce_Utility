"""v2 made the Always-Allowed DocTypes list configurable and much shorter. On a site
that already ran v1, copy the old hard-coded list into Settings so upgrading never
silently revokes access a group relied on. Admins can prune it afterwards.

Fresh installs never run this (Frappe marks every patch done on install)."""

import frappe


def execute():
	if not frappe.db.count("Cloudverce User Group"):
		return

	from cloudverce_utility.cloudverce_utility.doctype.cloudverce_user_group.cloudverce_user_group import (
		LEGACY_BASELINE_DOCTYPES,
	)

	settings = frappe.get_single("Cloudverce Utility Settings")
	present = {r.document_type for r in settings.get("always_allowed_doctypes") or []}
	for dt in LEGACY_BASELINE_DOCTYPES:
		if dt not in present and frappe.db.exists("DocType", dt):
			settings.append("always_allowed_doctypes", {"document_type": dt})
	settings.flags.ignore_permissions = True
	settings.save()
