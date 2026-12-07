from frappe.tests import UnitTestCase

from cloudverce_utility.access import audit


class TestPermissionDiff(UnitTestCase):
	def test_rows_to_map_drops_empty_rows(self):
		rows = [
			{"document_type": "ToDo", "perm_read": 1, "perm_write": 1},
			{"document_type": "Note"},
			{"document_type": "", "perm_read": 1},
		]
		self.assertEqual(audit.permission_rows_to_map(rows), {"ToDo": {"read", "write"}})

	def test_map_roundtrip(self):
		perm_map = {"ToDo": {"read", "create"}, "Note": {"select"}}
		self.assertEqual(audit.permission_rows_to_map(audit.map_to_permission_rows(perm_map)), perm_map)

	def test_unknown_permission_rejected(self):
		with self.assertRaises(Exception):
			audit.map_to_permission_rows({"ToDo": {"read", "fly"}})

	def test_diff_reports_only_changes_in_canonical_order(self):
		before = {"ToDo": {"read", "write"}, "Note": {"read"}, "Event": {"read"}}
		after = {"ToDo": {"read", "write"}, "Note": {"read", "delete", "create"}, "File": {"read"}}
		self.assertEqual(
			audit.diff_permissions(before, after),
			[
				{"doctype": "Event", "granted": [], "revoked": ["read"]},
				{"doctype": "File", "granted": ["read"], "revoked": []},
				{"doctype": "Note", "granted": ["create", "delete"], "revoked": []},
			],
		)

	def test_summary(self):
		changes = audit.diff_permissions({"A": {"read"}}, {"A": {"write"}, "B": {"read"}})
		self.assertIn("2 DocType(s) changed", audit.summarize_permission_changes(changes))
		self.assertEqual(audit.summarize_permission_changes([]), "")


class TestFieldAndMenuDiff(UnitTestCase):
	def test_field_rules(self):
		before = audit.field_rules_to_map(
			[{"document_type": "ToDo", "fieldname": "description", "field_state": "Hidden"}]
		)
		after = audit.field_rules_to_map(
			[
				{"document_type": "ToDo", "fieldname": "description", "field_state": "Read Only"},
				{"document_type": "ToDo", "fieldname": "date", "field_state": "Hidden"},
			]
		)
		self.assertEqual(
			audit.diff_field_rules(before, after),
			[
				{"doctype": "ToDo", "fieldname": "date", "from": "Default", "to": "Hidden"},
				{"doctype": "ToDo", "fieldname": "description", "from": "Hidden", "to": "Read Only"},
			],
		)

	def test_hidden_labels(self):
		self.assertEqual(
			audit.diff_hidden_labels(["A", "B"], ["B", "C"]), {"hidden": ["C"], "shown": ["A"]}
		)
		self.assertEqual(audit.hidden_labels_from_json('{"hidden_labels": "X"}'), ["X"])
		self.assertEqual(audit.hidden_labels_from_json(None), [])
