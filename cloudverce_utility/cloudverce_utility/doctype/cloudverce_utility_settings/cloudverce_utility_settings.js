// Copyright (c) 2026, Nikunj Parmar and contributors
// For license information, please see license.txt

frappe.ui.form.on("Cloudverce Utility Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Open Access Studio"), () => frappe.set_route("access-studio"));
		frm.add_custom_button(
			__("Refresh Sidebar Preview"),
			() =>
				frappe.call({
					method: "cloudverce_utility.cloudverce_utility.doctype.cloudverce_user_group.cloudverce_user_group.refresh_workspace_sidebar_preview",
					freeze: true,
					callback: () => {
						frappe.show_alert({ message: __("Sidebar preview refreshed"), indicator: "green" });
						frm.reload_doc();
					},
				}),
			__("Tools")
		);
		frm.add_custom_button(
			__("Send Access Digest Now"),
			() =>
				frappe.xcall("cloudverce_utility.access.digest.send_now").then((to) =>
					frappe.show_alert({ message: __("Digest queued for {0}", [to.join(", ")]), indicator: "green" })
				),
			__("Tools")
		);
	},
});
