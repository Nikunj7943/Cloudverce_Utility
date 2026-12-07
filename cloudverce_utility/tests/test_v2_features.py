"""Tests for multi-group membership, sign-in limits, temporary access, duplicate,
the weekly digest, clean uninstall and the v1 → v2 upgrade patch."""

from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase
from frappe.utils import add_days, now_datetime

from cloudverce_utility.access import digest, login_policy, membership, permissions, portability, temporary
from cloudverce_utility.cloudverce_utility.doctype.cloudverce_user_group import cloudverce_user_group
from cloudverce_utility.role_profile_sync import ensure_role_profile_for_role
from cloudverce_utility.tests.test_access_studio import MANAGED, _delete_group

_RUN = frappe.generate_hash(length=6)
GROUP_A = f"_cvu-v2a-{_RUN}"
GROUP_B = f"_cvu-v2b-{_RUN}"
GROUP_COPY = f"_cvu-v2copy-{_RUN}"
USER = f"cvu-v2-{_RUN}@example.com"


class TestLoginPolicyRules(UnitTestCase):
	def test_parse_ips(self):
		self.assertEqual(login_policy.parse_ips("10.0.0.\n 192.168.1.5 , 172.16."), ["10.0.0.", "192.168.1.5", "172.16."])
		self.assertEqual(login_policy.parse_ips(None), [])

	def test_hour_allowed(self):
		self.assertTrue(login_policy.hour_allowed(None, 3))
		self.assertTrue(login_policy.hour_allowed([(9, 18)], 9))
		self.assertFalse(login_policy.hour_allowed([(9, 18)], 18))
		self.assertTrue(login_policy.hour_allowed([(9, 12), (20, 24)], 21))

	def test_ip_allowed(self):
		self.assertTrue(login_policy.ip_allowed(None, None))
		self.assertTrue(login_policy.ip_allowed(["10.0.0."], "10.0.0.7"))
		self.assertFalse(login_policy.ip_allowed(["10.0.0."], "10.0.1.7"))
		self.assertFalse(login_policy.ip_allowed(["10.0.0."], None))

	def test_digest_render_escapes(self):
		row = frappe._dict(action="People Added", summary="<script>x</script>", changed_by="a@b.c", changed_on=now_datetime())
		html = digest.render(
			{"change_count": 1, "group_count": 1, "groups": {"<b>G</b>": [row]}, "ending_soon": []}
		)
		self.assertNotIn("<script>", html)
		self.assertNotIn("<b>G</b>", html)


class TestV2Features(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		scope = patch.object(cloudverce_user_group, "_get_managed_doctypes", return_value=MANAGED)
		scope.start()
		self.addCleanup(scope.stop)
		self.addCleanup(self._cleanup)
		for name in (GROUP_A, GROUP_B):
			frappe.get_doc({"doctype": "Cloudverce User Group", "group_name": name, "is_active": 1}).insert()
			ensure_role_profile_for_role(name)
		if not frappe.db.exists("User", USER):
			frappe.get_doc({"doctype": "User", "email": USER, "first_name": "CVU V2", "send_welcome_email": 0}).insert()

	def _cleanup(self):
		frappe.set_user("Administrator")
		frappe.db.delete("Cloudverce Temporary Access", {"user": USER})
		if frappe.db.exists("User", USER):
			frappe.delete_doc("User", USER, force=True, ignore_permissions=True)
		for name in (GROUP_A, GROUP_B, GROUP_COPY):
			_delete_group(name)

	def _fresh(self):
		frappe.local._cvu_user_groups = {}
		frappe.cache.delete_value(f"cvu_login_policy:{USER}")
		frappe.clear_cache(user=USER)

	def test_person_can_be_in_two_groups(self):
		permissions.add_users_to_group(GROUP_A, [USER])
		permissions.add_users_to_group(GROUP_B, [USER])
		self._fresh()
		roles = frappe.get_roles(USER)
		self.assertIn(GROUP_A, roles)
		self.assertIn(GROUP_B, roles)

		permissions.remove_user_from_group(GROUP_A, USER)
		self._fresh()
		roles = frappe.get_roles(USER)
		self.assertNotIn(GROUP_A, roles)
		self.assertIn(GROUP_B, roles)

	def test_sign_in_hours_any_group_allows(self):
		frappe.db.set_value("Cloudverce User Group", GROUP_A, {"login_after": 9, "login_before": 18})
		membership.add(USER, GROUP_A)
		self._fresh()
		policy = login_policy.get_policy(USER)
		self.assertEqual(policy["windows"], [(9, 18)])
		self.assertIsNotNone(login_policy.check(USER, ip="1.2.3.4", hour=20))
		self.assertIsNone(login_policy.check(USER, ip="1.2.3.4", hour=10))

		# A second group with no hours set lifts the limit.
		membership.add(USER, GROUP_B)
		self._fresh()
		self.assertIsNone(login_policy.get_policy(USER)["windows"])
		self.assertIsNone(login_policy.check(USER, ip="1.2.3.4", hour=20))

	def test_allowed_ips(self):
		group = frappe.get_doc("Cloudverce User Group", GROUP_A)
		group.allowed_ips = "10.0.0.\n192.168.1.5"
		group.save()
		membership.add(USER, GROUP_A)
		self._fresh()
		self.assertIsNone(login_policy.check(USER, ip="10.0.0.9", hour=10))
		self.assertIsNotNone(login_policy.check(USER, ip="8.8.8.8", hour=10))

	def test_login_hours_validation(self):
		group = frappe.get_doc("Cloudverce User Group", GROUP_A)
		group.login_after, group.login_before = 18, 9
		with self.assertRaises(frappe.ValidationError):
			group.save()

	def test_temporary_access_expires(self):
		permissions.add_users_to_group(GROUP_A, [USER], valid_until=str(add_days(now_datetime(), 1)), reason="Audit")
		self.assertTrue(membership.is_member(USER, GROUP_A))
		self.assertIn(USER, permissions.get_group_summary(GROUP_A)["temporary_until"])

		name = frappe.db.get_value("Cloudverce Temporary Access", {"user": USER, "user_group": GROUP_A})
		frappe.db.set_value("Cloudverce Temporary Access", name, "valid_until", add_days(now_datetime(), -1))
		temporary.expire_due()

		self.assertFalse(membership.is_member(USER, GROUP_A))
		self.assertEqual(frappe.db.get_value("Cloudverce Temporary Access", name, "status"), "Expired")
		self.assertTrue(frappe.db.exists("Cloudverce Access Log", {"user_group": GROUP_A, "action": "Access Expired"}))

	def test_temporary_access_needs_future_date(self):
		with self.assertRaises(frappe.ValidationError):
			permissions.add_users_to_group(GROUP_A, [USER], valid_until=str(add_days(now_datetime(), -1)))

	def test_manual_remove_cancels_temporary_record(self):
		permissions.add_users_to_group(GROUP_A, [USER], valid_until=str(add_days(now_datetime(), 1)))
		permissions.remove_user_from_group(GROUP_A, USER)
		self.assertEqual(
			frappe.db.get_value("Cloudverce Temporary Access", {"user": USER, "user_group": GROUP_A}, "status"),
			"Cancelled",
		)

	def test_duplicate_group(self):
		permissions.apply_permission_changes(GROUP_A, {"ToDo": ["read", "write"]})
		frappe.db.set_value("Cloudverce User Group", GROUP_A, {"login_after": 8, "login_before": 20})
		membership.add(USER, GROUP_A)

		portability.duplicate_group(GROUP_A, GROUP_COPY)
		self.assertEqual(permissions.current_map(GROUP_COPY), {"ToDo": {"read", "write"}})
		copy = frappe.db.get_value("Cloudverce User Group", GROUP_COPY, ["login_after", "login_before"], as_dict=True)
		self.assertEqual((copy.login_after, copy.login_before), (8, 20))
		self.assertEqual(permissions.users_in_group(GROUP_COPY), [])  # people are not copied

		with self.assertRaises(frappe.ValidationError):
			portability.duplicate_group(GROUP_A, GROUP_COPY)

	def test_digest_collect_and_send(self):
		membership.add(USER, GROUP_A)
		data = digest.collect()
		self.assertIn(GROUP_A, data["groups"])

		frappe.db.set_single_value("Cloudverce Utility Settings", "enable_weekly_digest", 0)
		self.assertIsNone(digest.send_weekly_digest())
		with patch.object(frappe, "sendmail") as sendmail:
			frappe.db.set_single_value("Cloudverce Utility Settings", "digest_recipients", "ops@example.com")
			self.assertEqual(digest.send_weekly_digest(force=True), ["ops@example.com"])
			sendmail.assert_called_once()
		frappe.db.set_single_value("Cloudverce Utility Settings", "digest_recipients", "")

	def test_uninstall_removes_group_permissions(self):
		from cloudverce_utility.access.uninstall import before_uninstall

		permissions.apply_permission_changes(GROUP_A, {"ToDo": ["read"]})
		self.assertTrue(frappe.db.exists("Custom DocPerm", {"role": GROUP_A}))
		frappe.db.savepoint("cvu_uninstall")
		try:
			before_uninstall()
			self.assertFalse(frappe.db.exists("Custom DocPerm", {"role": GROUP_A}))
			self.assertFalse(frappe.db.exists("Has Role", {"parenttype": "Page", "role": GROUP_A}))
		finally:
			frappe.db.rollback(save_point="cvu_uninstall")
			frappe.clear_cache()

	def test_upgrade_patch_replaces_legacy_server_scripts(self):
		from cloudverce_utility.patches.v2_0 import replace_employee_server_scripts as patch_module

		name = patch_module.LEGACY_SCRIPTS[0]
		frappe.db.savepoint("cvu_patch")
		try:
			if not frappe.db.exists("Server Script", name):
				doc = frappe.new_doc("Server Script")
				doc.update({"name": name, "script_type": "API", "api_method": f"cvu_legacy_{_RUN}", "script": "pass", "disabled": 0})
				doc.db_insert()
			settings = MagicMock()
			with patch.object(frappe, "get_single", return_value=settings):
				patch_module.execute()
			self.assertFalse(frappe.db.exists("Server Script", name))
			if frappe.db.exists("DocType", "Employee"):
				self.assertEqual(settings.enable_employee_user_automation, 1)
				settings.save.assert_called_once()
		finally:
			frappe.db.rollback(save_point="cvu_patch")
