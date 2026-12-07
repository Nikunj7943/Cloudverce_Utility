// Copyright (c) 2026, CloudVerce. MIT License.
// The form is a simple record page: what the group is, plus a summary of its access.
// All access editing happens in Access Studio (/app/access-studio).

frappe.ui.form.on("Cloudverce User Group", {
	refresh(frm) {
		render_summary(frm);
	},

	after_save(frm) {
		if (frm._cvu_was_new) {
			frm._cvu_was_new = false;
			frappe.show_alert({ message: __("Group created. Now choose what it can access."), indicator: "green" });
			frappe.set_route("access-studio", frm.doc.name);
		}
	},

	before_save(frm) {
		frm._cvu_was_new = frm.is_new();
	},
});

function render_summary(frm) {
	const $wrap = frm.get_field("access_summary").$wrapper;
	if (frm.is_new()) {
		$wrap.html(`<div class="cvu-form-note">${__(
			"Give the group a name and save. You will then pick what it can open, create and change."
		)}</div>`);
		return;
	}
	$wrap.html(`<div class="text-muted small">${__("Loading access summary…")}</div>`);

	frappe.xcall("cloudverce_utility.access.permissions.get_group_summary", { group_name: frm.doc.name }).then((s) => {
		if (s.user_info) frappe.update_user_info(s.user_info);
		const tile = (value, label) => `
			<div class="cvu-form-tile">
				<div class="cvu-form-value">${value}</div>
				<div class="cvu-form-label">${label}</div>
			</div>`;
		const status = !s.is_active
			? `<span class="indicator-pill red">${__("Disabled")}</span>`
			: s.is_admin
			? `<span class="indicator-pill blue">${__("Full access")}</span>`
			: `<span class="indicator-pill green">${__("Enabled")}</span>`;

		$wrap.html(`
			<div class="cvu-form-card">
				<div class="cvu-form-head">
					<div>${status}</div>
					<div class="cvu-form-actions">
						${s.can_manage ? `<button class="btn btn-primary btn-sm" data-action="studio">${__("Edit Access")}</button>` : ""}
						<button class="btn btn-default btn-sm" data-action="users">${__("Add People")}</button>
					</div>
				</div>
				<div class="cvu-form-tiles">
					${tile(s.user_count, __("People"))}
					${tile(s.is_admin ? __("All") : s.doctype_count, __("Documents with access"))}
					${tile(s.field_rule_count, __("Field rules"))}
					${tile(s.hidden_menu_count, __("Hidden menu items"))}
				</div>
				${
					s.users.length
						? `<div class="cvu-form-people">${s.users
								.slice(0, 12)
								.map((u) => `<a class="cvu-form-person" href="/app/user/${encodeURIComponent(u)}">${frappe.utils.escape_html(frappe.user.full_name(u))}</a>`)
								.join("")}${s.users.length > 12 ? `<span class="text-muted small">+${s.users.length - 12}</span>` : ""}</div>`
						: `<div class="text-muted small">${__("Nobody is in this group yet.")}</div>`
				}
			</div>`);

		$wrap.find("[data-action=studio]").on("click", () => frappe.set_route("access-studio", frm.doc.name));
		$wrap.find("[data-action=users]").on("click", () => add_people_dialog(frm));
	});
	inject_form_css();
}

// People join a group through its Role Profile (same name as the group).
function add_people_dialog(frm) {
	const d = new frappe.ui.Dialog({
		title: __("Add people to {0}", [frm.doc.name]),
		fields: [
			{
				fieldname: "users",
				fieldtype: "MultiSelectList",
				label: __("People"),
				reqd: 1,
				description: __("People keep any other groups they are already in."),
				get_data: (txt) => frappe.db.get_link_options("User", txt, { user_type: "System User", enabled: 1 }),
			},
			{
				fieldname: "valid_until",
				fieldtype: "Datetime",
				label: __("Access Ends On (optional)"),
				description: __("Leave empty for permanent access. When this time passes, they are taken out of the group automatically."),
			},
			{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), depends_on: "valid_until" },
		],
	});
	d.set_primary_action(__("Add"), ({ users, valid_until, reason }) => {
		frappe
			.xcall("cloudverce_utility.access.permissions.add_users_to_group", {
				group_name: frm.doc.name,
				users,
				valid_until,
				reason,
			})
			.then((r) => {
				d.hide();
				frappe.show_alert({ message: __("{0} person(s) added", [r.added]), indicator: "green" });
				render_summary(frm);
			});
	});
	d.show();
}

function inject_form_css() {
	if (document.getElementById("cvu-form-css")) return;
	const style = document.createElement("style");
	style.id = "cvu-form-css";
	style.textContent = `
		.cvu-form-card{border:1px solid var(--border-color);border-radius:var(--border-radius-lg);padding:16px;background:var(--card-bg)}
		.cvu-form-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:14px}
		.cvu-form-actions{display:flex;gap:8px}
		.cvu-form-tiles{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:12px}
		.cvu-form-tile{background:var(--subtle-fg);border-radius:var(--border-radius-md);padding:12px}
		.cvu-form-value{font-size:var(--text-2xl);font-weight:600;line-height:1.2}
		.cvu-form-label{color:var(--text-muted);font-size:var(--text-sm)}
		.cvu-form-people{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
		.cvu-form-person{background:var(--control-bg);border-radius:999px;padding:2px 10px;font-size:var(--text-sm);color:var(--text-color)}
		.cvu-form-note{background:var(--subtle-accent);border-radius:var(--border-radius-md);padding:12px;color:var(--text-muted)}
		@media (max-width:768px){.cvu-form-tiles{grid-template-columns:repeat(2,minmax(0,1fr))}}
	`;
	document.head.appendChild(style);
}
