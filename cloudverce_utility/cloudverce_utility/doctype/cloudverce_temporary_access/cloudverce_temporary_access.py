# Copyright (c) 2026, Nikunj Parmar and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, now_datetime


class CloudverceTemporaryAccess(Document):
	"""A group membership with an end time. Creating an Active record adds the person
	to the group; the hourly job (access.temporary.expire_due) takes them out again."""

	def validate(self):
		if self.status == "Active" and get_datetime(self.valid_until) <= now_datetime():
			frappe.throw(_("Access Ends On must be in the future."))

	def after_insert(self):
		if self.status == "Active":
			from cloudverce_utility.access.temporary import grant

			grant(self.user, self.user_group)

	def on_trash(self):
		if self.status == "Active":
			from cloudverce_utility.access.temporary import revoke

			revoke(self, "Cancelled")
