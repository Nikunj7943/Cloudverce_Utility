# Copyright (c) 2026, Nikunj Parmar and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class CloudverceAccessLog(Document):
	"""Append-only audit trail of access changes. Rows are written by
	cloudverce_utility.access.audit and never edited afterwards."""

	def validate(self):
		if not self.is_new():
			frappe.throw(frappe._("Access Log entries cannot be edited."))
