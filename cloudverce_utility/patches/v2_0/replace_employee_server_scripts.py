"""v1 shipped three Employee Server Scripts as fixtures (plain-text password email,
hard-deleting Users). v2 replaces them with cloudverce_utility.employee_access, which is
opt-in. Remove the old scripts and, if they were active, switch the new feature on so the
site keeps working the same way (minus the unsafe parts)."""

import frappe

LEGACY_SCRIPTS = (
	"Employee User Automation",
	"Remove User on Application Access Removal",
	"Delete Linked User on Employee Delete",
)


def execute():
	was_active = False
	for name in LEGACY_SCRIPTS:
		if not frappe.db.exists("Server Script", name):
			continue
		if not frappe.db.get_value("Server Script", name, "disabled"):
			was_active = True
		frappe.delete_doc("Server Script", name, ignore_permissions=True, force=True)

	if was_active and frappe.db.exists("DocType", "Employee"):
		settings = frappe.get_single("Cloudverce Utility Settings")
		settings.enable_employee_user_automation = 1
		settings.flags.ignore_permissions = True
		settings.save()
