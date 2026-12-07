"""Integration tests for the Access Studio APIs.

Scope ("managed DocTypes") normally comes from workspace sidebars; it is patched here to
two core DocTypes so the tests run on a bare Frappe site.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from cloudverce_utility.access import audit, permissions, portability, session_policy
from cloudverce_utility.cloudverce_utility.doctype.cloudverce_user_group import cloudverce_user_group

MANAGED = ["Note", "ToDo"]
# Unique per run, so tests never touch (or collide with) groups someone created on the site.
_RUN = frappe.generate_hash(length=6)
GROUP = f"_cvu-test-{_RUN}"
GROUP_2 = f"_cvu-test-import-{_RUN}"


def _delete_group(name):
	"""Remove a group these tests created, even if something assigned people to it."""
	if frappe.db.exists("Cloudverce User Group", name):
		frappe.db.delete("Has Role", {"role": name, "parenttype": "User"})
		profile = frappe.db.get_value("Role Profile", {"role_profile": name}, "name")
		if profile:
			frappe.db.delete("User Role Profile", {"role_profile": profile, "parenttype": "User"})
		frappe.delete_doc("Cloudverce User Group", name, force=True, ignore_permissions=True)
	frappe.db.delete("Cloudverce Access Log", {"user_group": name})
	frappe.db.delete("Cloudverce Temporary Access", {"user_group": name})
	# Some code paths under test commit (menu save, import), so the group may already be
	# committed; commit the cleanup too, or the test runner's final rollback would undo it.
	frappe.db.commit()


class TestAccessStudio(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.scope = patch.object(cloudverce_user_group, "_get_managed_doctypes", return_value=MANAGED)
		self.scope.start()
		self.addCleanup(self.scope.stop)
		self.addCleanup(lambda: [_delete_group(n) for n in (GROUP, GROUP_2)])
		frappe.get_doc({"doctype": "Cloudverce User Group", "group_name": GROUP, "is_active": 1}).insert()

	def tearDown(self):
		frappe.set_user("Administrator")

	def custom_perm(self, doctype):
		return frappe.db.get_value(
			"Custom DocPerm",
			{"parent": doctype, "role": GROUP, "permlevel": 0},
			["read", "write", "create", "delete"],
			as_dict=True,
		)

	def test_preview_does_not_write(self):
		preview = permissions.preview_permission_changes(GROUP, {"ToDo": ["read", "write"]})
		self.assertEqual(preview["changes"], [{"doctype": "ToDo", "granted": ["read", "write"], "revoked": []}])
		self.assertEqual(permissions.current_map(GROUP), {})

	def test_preview_skips_out_of_scope_doctypes(self):
		preview = permissions.preview_permission_changes(GROUP, {"ToDo": ["read"], "User": ["read"]})
		self.assertEqual(preview["skipped_doctypes"], ["User"])

	def test_apply_syncs_custom_docperm_and_logs(self):
		modified = str(frappe.db.get_value("Cloudverce User Group", GROUP, "modified"))
		permissions.apply_permission_changes(GROUP, {"ToDo": ["read", "write"]}, expected_modified=modified)

		self.assertEqual(permissions.current_map(GROUP), {"ToDo": {"read", "write"}})
		self.assertEqual(self.custom_perm("ToDo"), {"read": 1, "write": 1, "create": 0, "delete": 0})
		# Not granted → explicit deny row, so Note is closed for this role.
		self.assertEqual(self.custom_perm("Note"), {"read": 0, "write": 0, "create": 0, "delete": 0})

		log = frappe.get_all(
			"Cloudverce Access Log",
			filters={"user_group": GROUP, "action": "Permissions Changed"},
			fields=["changes"],
		)
		self.assertEqual(len(log), 1)
		self.assertEqual(frappe.parse_json(log[0].changes)[0]["granted"], ["read", "write"])

	def test_apply_rejects_stale_timestamp(self):
		with self.assertRaises(frappe.TimestampMismatchError):
			permissions.apply_permission_changes(
				GROUP, {"ToDo": ["read"]}, expected_modified="2000-01-01 00:00:00"
			)

	def test_unknown_permission_rejected(self):
		with self.assertRaises(frappe.ValidationError):
			permissions.preview_permission_changes(GROUP, {"ToDo": ["read", "teleport"]})

	def test_export_import_roundtrip(self):
		permissions.apply_permission_changes(GROUP, {"ToDo": ["read", "create"], "Note": ["read"]})
		payload = portability.export_groups([GROUP])
		payload["groups"][0]["group_name"] = GROUP_2

		preview = portability.preview_import(frappe.as_json(payload))
		self.assertFalse(preview[0]["exists"])

		result = portability.import_groups(frappe.as_json(payload))
		self.assertEqual([r["group"] for r in result["imported"]], [GROUP_2])
		self.assertEqual(permissions.current_map(GROUP_2), {"ToDo": {"read", "create"}, "Note": {"read"}})

		# Existing group is left alone unless overwrite is asked for.
		again = portability.import_groups(frappe.as_json(payload))
		self.assertEqual(again["skipped_existing"], [GROUP_2])

	def test_import_rejects_foreign_file(self):
		with self.assertRaises(frappe.ValidationError):
			portability.preview_import('{"groups": []}')

	def test_preset_merge_keeps_existing_access(self):
		permissions.apply_permission_changes(GROUP, {"Note": ["read"]})
		with patch.object(
			portability,
			"load_presets",
			return_value={"t": {"title": "T", "permissions": {"ToDo": ["read"], "Sales Invoice": ["read"]}}},
		):
			preview = portability.preview_preset(GROUP, "t", "merge")
			self.assertEqual(preview["skipped_doctypes"], ["Sales Invoice"])
			portability.apply_preset(GROUP, "t", "merge")
			self.assertEqual(permissions.current_map(GROUP), {"Note": {"read"}, "ToDo": {"read"}})
			portability.apply_preset(GROUP, "t", "replace")
			self.assertEqual(permissions.current_map(GROUP), {"ToDo": {"read"}})

	def test_idle_timeout_resolution(self):
		user = "test@example.com"
		group = frappe.get_doc("Cloudverce User Group", GROUP)
		group.idle_timeout_minutes = 15
		group.save()
		groups = [frappe._dict(name=GROUP, idle_timeout_minutes=15), frappe._dict(name="other", idle_timeout_minutes=60)]
		with patch("cloudverce_utility.navigation_visibility.get_user_groups", return_value=groups):
			# Several groups: the shortest idle time wins.
			self.assertEqual(session_policy.get_idle_timeout_seconds(user), 15 * 60)
		with patch("cloudverce_utility.navigation_visibility.get_user_groups", return_value=[]):
			frappe.db.set_single_value("Cloudverce Utility Settings", "default_idle_timeout_minutes", 0)
			self.assertEqual(session_policy.get_idle_timeout_seconds(user), 0)

	def test_add_and_remove_people(self):
		user = "cvu-test-person@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc({"doctype": "User", "email": user, "first_name": "CVU Test", "send_welcome_email": 0}).insert()
		self.addCleanup(lambda: frappe.delete_doc("User", user, force=True, ignore_permissions=True))
		from cloudverce_utility.role_profile_sync import ensure_role_profile_for_role

		ensure_role_profile_for_role(GROUP)

		self.assertEqual(permissions.add_users_to_group(GROUP, [user])["added"], 1)
		self.assertIn(user, permissions.users_in_group(GROUP))
		self.assertIn(GROUP, frappe.get_roles(user))

		permissions.remove_user_from_group(GROUP, user)
		frappe.clear_cache(user=user)
		self.assertNotIn(user, permissions.users_in_group(GROUP))
		self.assertNotIn(GROUP, frappe.get_roles(user))

	def test_system_manager_cannot_be_added(self):
		with self.assertRaises(frappe.ValidationError):
			permissions.add_users_to_group(GROUP, ["Administrator"])

	def test_admin_groups_get_studio_access(self):
		page_roles = lambda: set(  # noqa: E731
			frappe.get_all("Has Role", filters={"parenttype": "Page", "parent": "access-studio"}, pluck="role")
		)
		self.assertNotIn(GROUP, page_roles())
		group = frappe.get_doc("Cloudverce User Group", GROUP)
		group.is_admin = 1
		group.save()
		self.assertIn(GROUP, page_roles())
		self.assertIn("System Manager", page_roles())
		group.is_admin = 0
		group.save()
		self.assertNotIn(GROUP, page_roles())

	def test_group_summary(self):
		permissions.apply_permission_changes(GROUP, {"ToDo": ["read"]})
		summary = permissions.get_group_summary(GROUP)
		self.assertEqual(summary["doctype_count"], 1)
		self.assertTrue(summary["can_manage"])

	def test_non_manager_cannot_preview(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			permissions.preview_permission_changes(GROUP, {"ToDo": ["read"]})
