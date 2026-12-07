// Access Studio: one screen to manage who can do what.
// Copyright (c) 2026, CloudVerce. MIT License.

const CVU = "cloudverce_utility.access.";
const CVU_GROUP = "cloudverce_utility.cloudverce_utility.doctype.cloudverce_user_group.cloudverce_user_group.";
const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));

// Plain-language names for Frappe's permission types.
const PERM_LABELS = {
	select: [__("Pick"), __("Can choose it in link fields")],
	read: [__("View"), __("Can open and read")],
	write: [__("Edit"), __("Can change existing records")],
	create: [__("Create"), __("Can add new records")],
	delete: [__("Delete"), __("Can delete records")],
	submit: [__("Submit"), __("Can submit (finalise) documents")],
	cancel: [__("Cancel"), __("Can cancel submitted documents")],
	amend: [__("Amend"), __("Can amend cancelled documents")],
	print: [__("Print"), __("Can print and download PDF")],
	email: [__("Email"), __("Can email from the document")],
	report: [__("Reports"), __("Can use report view")],
	import: [__("Import"), __("Can use Data Import")],
	export: [__("Export"), __("Can export to Excel/CSV")],
};

// Simple access levels: what most people want, without 13 checkboxes.
const LEVELS = [
	{ key: "none", label: __("No access"), perms: [] },
	{ key: "view", label: __("View"), perms: ["select", "read", "print", "report"] },
	{
		key: "standard",
		label: __("Standard"),
		perms: ["select", "read", "write", "create", "submit", "print", "email", "report", "export"],
	},
	{
		key: "full",
		label: __("Full"),
		perms: ["select", "read", "write", "create", "delete", "submit", "cancel", "amend", "print", "email", "report", "import", "export"],
	},
];
const LEVEL_HELP = __(
	"View: open, print and run reports. Standard: also create, edit and submit. Full: everything, including delete, cancel and import."
);

frappe.pages["access-studio"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Access Studio"), single_column: true });
	wrapper.access_studio = new AccessStudio(page);
};

frappe.pages["access-studio"].on_page_show = function (wrapper) {
	const studio = wrapper.access_studio;
	const routeGroup = frappe.get_route()[1];
	if (studio && routeGroup && routeGroup !== studio.current) studio.select_group(routeGroup);
};

class AccessStudio {
	constructor(page) {
		this.page = page;
		this.groups = [];
		this.current = null;
		this.data = null;
		this.draft = {};
		this.saved = {};
		this.collapsed = new Set();
		this.tab = "access";
		this.advanced = localStorage.getItem("cvu_studio_advanced") === "1";
		this.inject_css();
		this.make_layout();
		this.page.set_primary_action(__("New Group"), () => this.new_group(), "add");
		this.page.add_menu_item(__("Settings"), () => frappe.set_route("Form", "Cloudverce Utility Settings"));
		this.page.add_menu_item(__("Change History (all groups)"), () => frappe.set_route("List", "Cloudverce Access Log"));
		this.load_groups().then(() => {
			const first = frappe.get_route()[1] || (this.groups[0] && this.groups[0].name);
			first ? this.select_group(first) : this.render_welcome();
		});
		window.addEventListener("beforeunload", (e) => {
			if (this.dirty_count()) {
				e.preventDefault();
				e.returnValue = "";
			}
		});
	}

	// ── Layout & group list ──────────────────────────────────────────────

	make_layout() {
		this.$root = $(`
			<div class="cvu-studio">
				<aside class="cvu-side">
					<div class="cvu-side-title">${__("Groups")}</div>
					<input type="search" class="form-control input-sm cvu-group-search" placeholder="${__("Find a group")}">
					<div class="cvu-group-list"></div>
				</aside>
				<main class="cvu-main"></main>
			</div>`).appendTo(this.page.main);
		this.$list = this.$root.find(".cvu-group-list");
		this.$main = this.$root.find(".cvu-main");
		this.$root.find(".cvu-group-search").on("input", (e) => this.render_group_list(e.target.value));
	}

	load_groups() {
		return frappe.xcall(CVU + "permissions.list_groups").then((groups) => {
			this.groups = groups || [];
			this.render_group_list(this.$root.find(".cvu-group-search").val() || "");
		});
	}

	render_group_list(filter = "") {
		const q = filter.trim().toLowerCase();
		const items = this.groups.filter((g) => !q || g.name.toLowerCase().includes(q));
		this.$list.html(
			items.length
				? items
						.map(
							(g) => `
				<button class="cvu-group ${g.name === this.current ? "active" : ""}" data-name="${esc(g.name)}">
					<span class="cvu-avatar">${esc(g.name.trim().charAt(0).toUpperCase())}</span>
					<span class="cvu-group-text">
						<span class="cvu-group-name">${esc(g.name)}</span>
						<span class="cvu-group-meta">${
							!g.is_active ? __("Disabled") : g.is_admin ? __("Full access") : (g.user_count === 1 ? __("1 person") : __("{0} people", [g.user_count]))
						}</span>
					</span>
					<span class="cvu-dot ${!g.is_active ? "off" : g.is_admin ? "admin" : "on"}"></span>
				</button>`
						)
						.join("")
				: `<div class="cvu-muted cvu-pad">${q ? __("No match") : __("No groups yet")}</div>`
		);
		this.$list.find(".cvu-group").on("click", (e) => this.select_group(e.currentTarget.dataset.name));
	}

	render_welcome() {
		this.$main.html(`
			<div class="cvu-welcome">
				<div class="cvu-welcome-icon">🔐</div>
				<h3>${__("Control who can do what, in three steps")}</h3>
				<ol class="cvu-steps">
					<li><b>${__("Create a group")}</b> ${__("such as Sales Team or Store.")}</li>
					<li><b>${__("Choose access")}</b> ${__("for each document type, or start from a ready-made preset.")}</li>
					<li><b>${__("Add people")}</b> ${__("to the group. That's it.")}</li>
				</ol>
				<button class="btn btn-primary">${__("Create your first group")}</button>
			</div>`);
		this.$main.find("button").on("click", () => this.new_group());
	}

	new_group() {
		const d = new frappe.ui.Dialog({
			title: __("New Group"),
			fields: [
				{ fieldname: "group_name", label: __("Group Name"), fieldtype: "Data", reqd: 1, description: __("e.g. Sales Team, Store, Accounts") },
				{ fieldname: "group_description", label: __("What is it for?"), fieldtype: "Small Text" },
			],
			primary_action_label: __("Create"),
			primary_action: (values) => {
				d.disable_primary_action();
				frappe.db
					.insert({ doctype: "Cloudverce User Group", is_active: 1, ...values })
					.then((doc) => {
						d.hide();
						this.tab = "presets";
						return this.load_groups().then(() => this.select_group(doc.name, true));
					})
					.catch(() => d.enable_primary_action());
			},
		});
		d.show();
	}

	duplicate_dialog(source) {
		frappe.prompt(
			{
				fieldname: "new_name",
				fieldtype: "Data",
				label: __("Name of the new group"),
				reqd: 1,
				default: __("{0} (copy)", [source]),
				description: __("Access, field rules, menu and sign-in settings are copied. People are not."),
			},
			({ new_name }) =>
				frappe.xcall(CVU + "portability.duplicate_group", { group_name: source, new_name }).then((r) => {
					frappe.show_alert({ message: __("Created {0}", [esc(r.name)]), indicator: "green" });
					this.load_groups().then(() => this.select_group(r.name, true));
				}),
			__("Duplicate {0}", [source]),
			__("Create copy")
		);
	}

	select_group(name, force) {
		if (name === this.current && this.data && !force) return;
		const go = () => {
			this.current = name;
			this.draft = {};
			this.saved = {};
			if (frappe.get_route()[1] !== name) frappe.set_route("access-studio", name);
			this.render_group_list(this.$root.find(".cvu-group-search").val() || "");
			this.reload_group();
		};
		this.dirty_count() ? frappe.confirm(__("You have unsaved changes. Discard them?"), go) : go();
	}

	reload_group() {
		this.$main.html(`<div class="cvu-skeleton"></div>`);
		return frappe.xcall(CVU + "permissions.get_group_matrix", { group_name: this.current }).then((data) => {
			this.data = data;
			if (data.group && data.group.user_info) frappe.update_user_info(data.group.user_info);
			this.saved = this.to_sets(data.permissions);
			this.draft = this.to_sets(data.permissions);
			this.render_group();
		});
	}

	to_sets(map) {
		const out = {};
		Object.keys(map || {}).forEach((dt) => (out[dt] = new Set(map[dt])));
		return out;
	}

	render_group() {
		const g = this.data.group;
		const tabs = [
			["access", __("Access")],
			["people", __("People") + ` <span class="cvu-count">${g.user_count}</span>`],
			["fields", __("Field Rules")],
			["menu", __("Menu")],
			["presets", __("Presets & Copy")],
			["test", __("Check a Person")],
			["history", __("History")],
		];
		this.$main.html(`
			<div class="cvu-head">
				<div class="cvu-head-text">
					<div class="cvu-title">${esc(g.name)}
						${!g.is_active ? `<span class="indicator-pill red">${__("Disabled")}</span>` : g.is_admin ? `<span class="indicator-pill blue">${__("Full access")}</span>` : `<span class="indicator-pill green">${__("Enabled")}</span>`}
					</div>
					<div class="cvu-muted">${esc(g.description) || __("No description")}${
						g.idle_timeout_minutes ? " · " + __("signs out after {0} idle minutes", [g.idle_timeout_minutes]) : ""
					}</div>
				</div>
				<div class="cvu-head-actions">
					<button class="btn btn-default btn-sm" data-action="duplicate">${__("Duplicate")}</button>
					<button class="btn btn-default btn-sm" data-action="details">${__("Edit details")}</button>
				</div>
			</div>
			<div class="cvu-tabs">${tabs
				.map(([k, l]) => `<button class="cvu-tab ${this.tab === k ? "active" : ""}" data-tab="${k}">${l}</button>`)
				.join("")}</div>
			<div class="cvu-tab-body"></div>`);
		this.$main.find("[data-action=details]").on("click", () => frappe.set_route("Form", "Cloudverce User Group", g.name));
		this.$main.find("[data-action=duplicate]").on("click", () => this.duplicate_dialog(g.name));
		this.$main.find(".cvu-tab").on("click", (e) => {
			const next = e.currentTarget.dataset.tab;
			const switchTab = () => {
				if (this.tab === "access") this.draft = this.to_sets(this.data.permissions);
				this.tab = next;
				this.$main.find(".cvu-tab").removeClass("active");
				$(e.currentTarget).addClass("active");
				this.render_tab();
			};
			this.tab === "access" && this.dirty_count()
				? frappe.confirm(__("You have unsaved access changes. Discard them?"), switchTab)
				: switchTab();
		});
		this.render_tab();
	}

	render_tab() {
		this.$body = this.$main.find(".cvu-tab-body").empty();
		({
			access: () => this.render_access(),
			people: () => this.render_people(),
			fields: () => this.render_fields(),
			menu: () => this.render_menu(),
			presets: () => this.render_presets(),
			test: () => this.render_test(),
			history: () => this.render_history(),
		})[this.tab]();
	}

	admin_note() {
		return `<div class="cvu-note">${__(
			"This group has full access to everything, so there is nothing to choose here. To limit it, untick “Full Access (Admin)” in Edit details."
		)}</div>`;
	}

	// ── Access tab ───────────────────────────────────────────────────────

	dirty_count() {
		if (!this.data) return 0;
		let n = 0;
		new Set([...Object.keys(this.saved), ...Object.keys(this.draft)]).forEach((dt) => {
			const a = this.saved[dt] || new Set();
			const b = this.draft[dt] || new Set();
			if (a.size !== b.size || [...a].some((p) => !b.has(p))) n++;
		});
		return n;
	}

	draft_map() {
		const out = {};
		Object.keys(this.draft).forEach((dt) => this.draft[dt].size && (out[dt] = [...this.draft[dt]]));
		return out;
	}

	level_of(perms) {
		const s = perms || new Set();
		const match = LEVELS.find((l) => l.perms.length === s.size && l.perms.every((p) => s.has(p)));
		return match ? match.key : "custom";
	}

	render_access() {
		const { group, modules } = this.data;
		if (group.is_admin) {
			this.$body.html(this.admin_note());
			return;
		}
		this.$body.html(`
			<div class="cvu-toolbar">
				<input type="search" class="form-control input-sm cvu-dt-search" placeholder="${__("Find a document type")}">
				<label class="cvu-switch-label"><input type="checkbox" class="cvu-only"> ${__("Only with access")}</label>
				<label class="cvu-switch-label" title="${__("Show every individual permission")}"><input type="checkbox" class="cvu-adv" ${this.advanced ? "checked" : ""}> ${__("Advanced")}</label>
				<span class="cvu-spacer"></span>
				<button class="btn btn-default btn-sm" data-action="add-doctype">+ ${__("Add document type")}</button>
			</div>
			${modules.length ? `<p class="cvu-muted cvu-help">${LEVEL_HELP}</p><div class="cvu-access"></div>` : this.no_scope_html()}
			<div class="cvu-savebar">
				<span class="cvu-savebar-text"></span>
				<button class="btn btn-default btn-sm" data-action="discard">${__("Discard")}</button>
				<button class="btn btn-primary btn-sm" data-action="review">${__("Review & Save")}</button>
			</div>
			${this.always_allowed_html()}`);
		this.$access = this.$body.find(".cvu-access");
		const $search = this.$body.find(".cvu-dt-search");
		const $only = this.$body.find(".cvu-only");
		this.refresh_access = () => this.render_access_rows($search.val(), $only.is(":checked"));
		$search.on("input", frappe.utils.debounce(this.refresh_access, 150));
		$only.on("change", this.refresh_access);
		this.$body.find(".cvu-adv").on("change", (e) => {
			this.advanced = e.target.checked;
			localStorage.setItem("cvu_studio_advanced", this.advanced ? "1" : "0");
			this.refresh_access();
		});
		this.$body.find("[data-action=add-doctype]").on("click", () => this.add_doctype_dialog());
		this.$body.find("[data-action=discard]").on("click", () => {
			this.draft = this.to_sets(this.data.permissions);
			this.refresh_access();
		});
		this.$body.find("[data-action=review]").on("click", () => this.review());
		if (modules.length) this.refresh_access();
		this.update_savebar();
	}

	no_scope_html() {
		return `<div class="cvu-empty">
			<div class="cvu-empty-title">${__("No document types to choose from yet")}</div>
			<p class="cvu-muted">${__("Click “Add document type” to add one, or include more apps in Settings.")}</p>
		</div>`;
	}

	always_allowed_html() {
		const list = this.data.always_allowed || [];
		return list.length
			? `<details class="cvu-always"><summary class="cvu-muted">${__("Always available to every group ({0})", [list.length])}</summary>
				<div class="cvu-chips">${list.map((d) => `<span class="cvu-chip">${esc(__(d))}</span>`).join("")}</div>
				<div class="cvu-muted">${__("Change this list in Settings.")}</div></details>`
			: "";
	}

	render_access_rows(filter = "", onlyGranted = false) {
		const q = (filter || "").trim().toLowerCase();
		const perms = Object.keys(PERM_LABELS);
		let html = "";
		this.data.modules.forEach((m) => {
			const items = m.items.filter((it) => {
				if (q && !it.doctype.toLowerCase().includes(q) && !__(it.doctype).toLowerCase().includes(q) && !m.module.toLowerCase().includes(q)) return false;
				return !onlyGranted || (this.draft[it.doctype] && this.draft[it.doctype].size);
			});
			if (!items.length) return;
			const collapsed = this.collapsed.has(m.module) && !q;
			const withAccess = items.filter((it) => this.draft[it.doctype] && this.draft[it.doctype].size).length;
			html += `<section class="cvu-mod">
				<header class="cvu-mod-head" data-module="${esc(m.module)}">
					<span class="cvu-caret">${collapsed ? "▸" : "▾"}</span>
					<span class="cvu-mod-name">${esc(__(m.module))}</span>
					<span class="cvu-muted">${__("{0} of {1}", [withAccess, items.length])}</span>
					<span class="cvu-spacer"></span>
					<span class="cvu-muted cvu-setall">${__("Set all")}</span>
					${this.level_buttons(null, m.module)}
				</header>`;
			if (!collapsed) {
				if (this.advanced) {
					html += `<div class="cvu-adv-wrap"><table class="cvu-adv-grid"><thead><tr><th></th>${perms
						.map((p) => `<th title="${esc(PERM_LABELS[p][1])}">${esc(PERM_LABELS[p][0])}</th>`)
						.join("")}</tr></thead><tbody>`;
					items.forEach((it) => {
						const set = this.draft[it.doctype] || new Set();
						const saved = this.saved[it.doctype] || new Set();
						html += `<tr data-doctype="${esc(it.doctype)}"><td class="cvu-adv-name">${this.doctype_label(it)}</td>${perms
							.map(
								(p) =>
									`<td class="${saved.has(p) !== set.has(p) ? "cvu-changed" : ""}"><input type="checkbox" data-perm="${p}" ${set.has(p) ? "checked" : ""}></td>`
							)
							.join("")}</tr>`;
					});
					html += `</tbody></table></div>`;
				} else {
					items.forEach((it) => {
						const set = this.draft[it.doctype] || new Set();
						const changed = this.level_of(set) !== this.level_of(this.saved[it.doctype]) || this.set_changed(it.doctype);
						html += `<div class="cvu-dt ${changed ? "changed" : ""}" data-doctype="${esc(it.doctype)}">
							<div class="cvu-dt-name">${this.doctype_label(it)}</div>
							${this.level_buttons(it.doctype)}
						</div>`;
					});
				}
			}
			html += `</section>`;
		});
		this.$access.html(html || `<div class="cvu-muted cvu-pad">${__("Nothing matches your search.")}</div>`);
		this.bind_access_rows();
		this.update_savebar();
	}

	set_changed(dt) {
		const a = this.saved[dt] || new Set();
		const b = this.draft[dt] || new Set();
		return a.size !== b.size || [...a].some((p) => !b.has(p));
	}

	doctype_label(it) {
		const remove = it.is_shortcut
			? `<button class="btn btn-link btn-xs cvu-remove-dt" title="${__("Remove from this list")}" data-doctype="${esc(it.doctype)}" data-workspace="${esc(it.source_workspace)}">×</button>`
			: "";
		return `<a href="/app/${frappe.router.slug(it.doctype)}" target="_blank">${esc(__(it.doctype))}</a>${remove}`;
	}

	level_buttons(doctype, module) {
		const current = doctype ? this.level_of(this.draft[doctype]) : null;
		return `<div class="cvu-levels" ${doctype ? `data-doctype="${esc(doctype)}"` : `data-module="${esc(module)}"`}>
			${LEVELS.map((l) => `<button class="cvu-level lvl-${l.key} ${current === l.key ? "active" : ""}" data-level="${l.key}">${l.label}</button>`).join("")}
			${current === "custom" ? `<span class="cvu-level custom active" title="${__("Switch on Advanced to see the details")}">${__("Custom")}</span>` : ""}
		</div>`;
	}

	bind_access_rows() {
		const levelPerms = (key) => new Set(LEVELS.find((l) => l.key === key).perms);
		this.$access.find(".cvu-mod-head").on("click", (e) => {
			if ($(e.target).closest(".cvu-levels").length) return;
			const mod = e.currentTarget.dataset.module;
			this.collapsed.has(mod) ? this.collapsed.delete(mod) : this.collapsed.add(mod);
			this.refresh_access();
		});
		this.$access.find(".cvu-levels button").on("click", (e) => {
			e.stopPropagation();
			const $levels = $(e.currentTarget).closest(".cvu-levels");
			const level = e.currentTarget.dataset.level;
			const doctype = $levels.data("doctype");
			if (doctype) {
				this.draft[doctype] = levelPerms(level);
			} else {
				const mod = this.data.modules.find((m) => m.module === $levels.data("module"));
				mod.items.forEach((it) => (this.draft[it.doctype] = levelPerms(level)));
			}
			this.refresh_access();
		});
		this.$access.find("input[data-perm]").on("change", (e) => {
			const dt = $(e.target).closest("tr").data("doctype");
			this.set_perm(dt, e.target.dataset.perm, e.target.checked);
			this.refresh_access();
		});
		this.$access.find(".cvu-remove-dt").on("click", (e) => {
			e.preventDefault();
			const { doctype, workspace } = e.currentTarget.dataset;
			frappe.confirm(
				__("Remove {0} from the list? Its access settings for every group are kept but no longer shown.", [__(doctype)]),
				() =>
					frappe
						.xcall(CVU_GROUP + "remove_doctype_from_sidebar", { doctype, workspace })
						.then(() => this.reload_group())
			);
		});
	}

	set_perm(dt, perm, on) {
		if (!this.draft[dt]) this.draft[dt] = new Set();
		on ? this.draft[dt].add(perm) : this.draft[dt].delete(perm);
		if (on && perm !== "read" && perm !== "select") this.draft[dt].add("read");
		if (!on && perm === "read") ["write", "create", "delete", "submit", "cancel", "amend"].forEach((p) => this.draft[dt].delete(p));
	}

	update_savebar() {
		const n = this.dirty_count();
		const $bar = this.$body && this.$body.find(".cvu-savebar");
		if (!$bar || !$bar.length) return;
		$bar.toggleClass("visible", !!n);
		$bar.find(".cvu-savebar-text").text(n ? __("{0} document type(s) changed", [n]) : "");
	}

	review() {
		frappe
			.xcall(CVU + "permissions.preview_permission_changes", { group_name: this.current, permissions: this.draft_map() })
			.then((preview) =>
				this.show_preview(preview, __("Save changes"), () =>
					frappe
						.xcall(CVU + "permissions.apply_permission_changes", {
							group_name: this.current,
							permissions: this.draft_map(),
							expected_modified: this.data.group.modified,
						}, "POST", { freeze: true, freeze_message: __("Saving…") })
						.then(() => {
							// Saved: nothing is pending any more, even before the reload finishes.
							this.saved = this.to_sets(this.draft_map());
							this.draft = this.to_sets(this.draft_map());
							frappe.show_alert({ message: __("Saved. People in this group see the change on their next page load."), indicator: "green" }, 6);
							return this.reload_group();
						})
				)
			);
	}

	add_doctype_dialog() {
		frappe.xcall(CVU_GROUP + "get_eligible_sidebar_workspaces").then((workspaces) => {
			if (!workspaces.length) {
				frappe.msgprint(__("No app is included yet. Turn one on in Settings, under Included Apps."));
				return;
			}
			const d = new frappe.ui.Dialog({
				title: __("Add document type"),
				fields: [
					{
						fieldname: "doctype",
						fieldtype: "Link",
						options: "DocType",
						label: __("Document type"),
						reqd: 1,
						get_query: () => ({ filters: { istable: 0, issingle: 0 } }),
					},
					{
						fieldname: "workspace",
						fieldtype: "Select",
						label: __("Show it under"),
						reqd: 1,
						options: workspaces.map((w) => ({ value: w.name, label: w.label })),
						default: workspaces[0].name,
						description: __("It also appears as a shortcut in that sidebar."),
					},
				],
				primary_action_label: __("Add"),
				primary_action: (v) =>
					frappe.xcall(CVU_GROUP + "add_doctype_to_sidebar", v).then(() => {
						d.hide();
						this.reload_group();
					}),
			});
			d.show();
		});
	}

	// Shared review dialog for access edits, presets and imports.
	show_preview(preview, actionLabel, onConfirm) {
		const rows = (preview.changes || [])
			.map(
				(c) => `<div class="cvu-diff-row"><div class="cvu-diff-dt">${esc(__(c.doctype))}</div><div>
					${c.granted.map((p) => `<span class="cvu-chip add">+ ${esc((PERM_LABELS[p] || [p])[0])}</span>`).join("")}
					${c.revoked.map((p) => `<span class="cvu-chip del">− ${esc((PERM_LABELS[p] || [p])[0])}</span>`).join("")}
				</div></div>`
			)
			.join("");
		const users = preview.users_affected || [];
		const d = new frappe.ui.Dialog({
			title: __("Check before saving"),
			size: "large",
			primary_action_label: actionLabel,
			primary_action: () => {
				d.disable_primary_action();
				Promise.resolve(onConfirm()).finally(() => d.hide());
			},
		});
		d.$body.html(`
			<div class="cvu-preview-sum">${esc(preview.summary)}</div>
			${preview.is_admin ? `<div class="cvu-note">${__("This group has full access, so these choices have no effect until that is turned off.")}</div>` : ""}
			${users.length ? `<p class="cvu-muted">${__("Affects {0} person(s): {1}", [users.length, users.slice(0, 12).map((u) => esc(frappe.user.full_name(u))).join(", ") + (users.length > 12 ? " …" : "")])}</p>` : ""}
			${(preview.skipped_doctypes || []).length ? `<div class="cvu-note">${__("Not available on this site, skipped: {0}", [preview.skipped_doctypes.map((d) => esc(__(d))).join(", ")])}</div>` : ""}
			${rows ? `<div class="cvu-diff">${rows}</div>` : `<p class="cvu-muted">${__("Nothing would change.")}</p>`}`);
		if (!rows) d.disable_primary_action();
		d.show();
	}

	// ── People tab ───────────────────────────────────────────────────────

	render_people() {
		const users = this.data.group.users || [];
		const until = this.data.group.temporary_until || {};
		this.$body.html(`
			<div class="cvu-toolbar">
				<span class="cvu-muted">${__("People in this group get its access. Someone in several groups gets the access of all of them.")}</span>
				<span class="cvu-spacer"></span>
				<button class="btn btn-primary btn-sm" data-action="add">+ ${__("Add people")}</button>
			</div>
			<div class="cvu-people">${
				users.length
					? users
							.map(
								(u) => `<div class="cvu-person">
						${frappe.avatar(u, "avatar-small")}
						<a href="/app/user/${encodeURIComponent(u)}">${esc(frappe.user.full_name(u))}</a>
						<span class="cvu-muted">${esc(u)}</span>
						${until[u] ? `<span class="cvu-tag" title="${esc(frappe.datetime.str_to_user(until[u]))}">${__("Until {0}", [esc(frappe.datetime.str_to_user(until[u]))])}</span>` : ""}
						<span class="cvu-spacer"></span>
						<button class="btn btn-link btn-xs" data-remove="${esc(u)}">${__("Remove")}</button>
					</div>`
							)
							.join("")
					: `<div class="cvu-empty"><div class="cvu-empty-title">${__("Nobody here yet")}</div><p class="cvu-muted">${__("Add people to give them this group's access.")}</p></div>`
			}</div>`);
		this.$body.find("[data-action=add]").on("click", () => {
			const d = new frappe.ui.Dialog({
				title: __("Add people"),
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
				primary_action_label: __("Add"),
				primary_action: ({ users, valid_until, reason }) =>
					frappe.xcall(CVU + "permissions.add_users_to_group", { group_name: this.current, users, valid_until, reason }).then((r) => {
						d.hide();
						frappe.show_alert({ message: __("{0} person(s) added", [r.added]), indicator: "green" });
						this.load_groups();
						this.reload_group();
					}),
			});
			d.show();
		});
		this.$body.find("[data-remove]").on("click", (e) => {
			const user = e.currentTarget.dataset.remove;
			frappe.confirm(__("Remove {0} from this group? They lose its access straight away.", [esc(frappe.user.full_name(user))]), () =>
				frappe.xcall(CVU + "permissions.remove_user_from_group", { group_name: this.current, user }).then(() => {
					this.load_groups();
					this.reload_group();
				})
			);
		});
	}

	// ── Field rules tab ──────────────────────────────────────────────────

	render_fields() {
		if (this.data.group.is_admin) {
			this.$body.html(this.admin_note());
			return;
		}
		const doctypes = this.data.modules.flatMap((m) => m.items.map((it) => it.doctype)).sort();
		this.$body.html(`
			<p class="cvu-muted cvu-help">${__("Hide a field, or make it read-only, for this group only. Everyone else is unaffected.")}</p>
			<div class="cvu-field-pick"></div>
			<div class="cvu-field-list"></div>`);
		if (!doctypes.length) {
			this.$body.find(".cvu-field-list").html(this.no_scope_html());
			return;
		}
		const pick = frappe.ui.form.make_control({
			parent: this.$body.find(".cvu-field-pick"),
			df: {
				fieldtype: "Autocomplete",
				fieldname: "doctype",
				label: __("Document type"),
				options: doctypes.map((d) => ({ value: d, label: __(d) })),
				change: () => pick.get_value() && this.load_fields(pick.get_value()),
			},
			render_input: true,
		});
		const with_rules = (this.data.group.field_rule_doctypes || []).filter((d) => doctypes.includes(d));
		if (with_rules.length) {
			$(`<div class="cvu-muted cvu-help">${__("Has rules:")} ${with_rules
				.map((d) => `<a class="cvu-chip" data-pick="${esc(d)}">${esc(__(d))}</a>`)
				.join("")}</div>`)
				.appendTo(this.$body.find(".cvu-field-pick"))
				.find("[data-pick]")
				.on("click", (e) => pick.set_value(e.currentTarget.dataset.pick));
			pick.set_value(with_rules[0]);
		}
	}

	load_fields(doctype) {
		const $list = this.$body.find(".cvu-field-list").html(`<div class="cvu-skeleton small"></div>`);
		frappe.xcall(CVU_GROUP + "get_doctype_field_permission_config", { doctype, group_name: this.current }).then((cfg) => {
			const state = Object.assign({}, cfg.saved);
			const choices = [
				["", __("Normal")],
				["Read Only", __("Read only")],
				["Hidden", __("Hidden")],
			];
			$list.html(`
				<input type="search" class="form-control input-sm cvu-field-search" placeholder="${__("Find a field")}">
				<div class="cvu-fields">${cfg.fields
					.map(
						(f) => `<div class="cvu-field" data-fieldname="${esc(f.fieldname)}" data-search="${esc((f.label + " " + f.fieldname).toLowerCase())}">
						<div class="cvu-field-name">${esc(__(f.label))} <span class="cvu-muted">${esc(f.fieldtype)}</span>
							${f.is_mandatory ? `<span class="cvu-warn" title="${__("Hiding a required field can stop this group from saving.")}">${__("Required")}</span>` : ""}</div>
						<div class="cvu-levels">${choices
							.filter(([v]) => !(v === "Read Only" && f.is_read_only))
							.map(([v, l]) => `<button class="cvu-level ${(state[f.fieldname] || "") === v ? "active" : ""}" data-state="${v}">${l}</button>`)
							.join("")}</div>
					</div>`
					)
					.join("")}</div>
				<div class="cvu-savebar visible"><span class="cvu-savebar-text">${esc(__(doctype))}</span>
					<button class="btn btn-primary btn-sm" data-action="save-fields">${__("Save field rules")}</button></div>`);
			$list.find(".cvu-field-search").on("input", (e) => {
				const q = e.target.value.trim().toLowerCase();
				$list.find(".cvu-field").each((_, el) => $(el).toggle(!q || el.dataset.search.includes(q)));
			});
			$list.find(".cvu-field .cvu-level").on("click", (e) => {
				const $f = $(e.currentTarget).closest(".cvu-field");
				state[$f.data("fieldname")] = e.currentTarget.dataset.state;
				$f.find(".cvu-level").removeClass("active");
				$(e.currentTarget).addClass("active");
			});
			$list.find("[data-action=save-fields]").on("click", () => {
				const rows = Object.keys(state)
					.filter((k) => state[k])
					.map((fieldname) => ({ fieldname, hidden: state[fieldname] === "Hidden", read_only: state[fieldname] === "Read Only" }));
				frappe.xcall(CVU_GROUP + "save_field_permissions", { group_name: this.current, doctype, rows }).then(() => {
					frappe.show_alert({ message: __("Field rules saved"), indicator: "green" });
					// The save bumped the group's timestamp: refresh data quietly so later saves don't conflict.
					frappe.xcall(CVU + "permissions.get_group_matrix", { group_name: this.current }).then((d) => {
						this.data = d;
						this.saved = this.to_sets(d.permissions);
						this.draft = this.to_sets(d.permissions);
					});
				});
			});
		});
	}

	// ── Menu tab ─────────────────────────────────────────────────────────

	render_menu() {
		if (this.data.group.is_admin) {
			this.$body.html(this.admin_note());
			return;
		}
		Promise.all([
			frappe.xcall(CVU_GROUP + "get_navigation_visibility_matrix"),
			frappe.xcall(CVU_GROUP + "get_navigation_visibility_config", { group_name: this.current }),
		]).then(([matrix, config]) => {
			const hidden = new Set(((config && JSON.parse(config)) || {}).hidden_labels || []);
			if (!matrix.length) {
				this.$body.html(`<div class="cvu-empty"><div class="cvu-empty-title">${__("No pages, reports or dashboards in the menu yet")}</div></div>`);
				return;
			}
			this.$body.html(`
				<p class="cvu-muted cvu-help">${__("Switch off what this group should not see. Hidden pages and reports are also blocked if someone types the link.")}</p>
				${matrix
					.map(
						(m) => `<section class="cvu-mod"><header class="cvu-mod-head static"><span class="cvu-mod-name">${esc(__(m.module))}</span></header>
					${m.items
						.map(
							(it) => `<label class="cvu-menu-item">
							<span>${esc(__(it.display))} <span class="cvu-muted">${esc(__(it.link_type))}</span></span>
							<span class="cvu-toggle"><input type="checkbox" data-label="${esc(it.label)}" ${hidden.has(it.label) ? "" : "checked"}><span></span></span>
						</label>`
						)
						.join("")}</section>`
					)
					.join("")}
				<div class="cvu-savebar"><span class="cvu-savebar-text">${__("Menu changed")}</span>
					<button class="btn btn-primary btn-sm" data-action="save-menu">${__("Save menu")}</button></div>`);
			this.$body.find("input[data-label]").on("change", () => this.$body.find(".cvu-savebar").addClass("visible"));
			this.$body.find("[data-action=save-menu]").on("click", () => {
				const labels = this.$body
					.find("input[data-label]:not(:checked)")
					.map((_, el) => el.dataset.label)
					.get();
				frappe.xcall(CVU_GROUP + "set_navigation_visibility", { name: this.current, hidden_labels: labels }).then(() => {
					frappe.show_alert({ message: __("Menu saved"), indicator: "green" });
					this.$body.find(".cvu-savebar").removeClass("visible");
				});
			});
		});
	}

	// ── Presets & copy tab ───────────────────────────────────────────────

	render_presets() {
		const g = this.data.group;
		this.$body.html(`
			<h5 class="cvu-h">${__("Start from a ready-made role")}</h5>
			<p class="cvu-muted cvu-help">${__("“Add to current” keeps what the group already has. “Use only this” replaces it. You see every change before it is saved.")}</p>
			<div class="cvu-presets"><div class="cvu-skeleton small"></div></div>
			<h5 class="cvu-h cvu-gap">${__("Copy groups to another site")}</h5>
			<p class="cvu-muted cvu-help">${__("Download groups as a file, then upload it on another site, for example from testing to live.")}</p>
			<div class="cvu-row-gap">
				<button class="btn btn-default btn-sm" data-action="export-one">${__("Download this group")}</button>
				<button class="btn btn-default btn-sm" data-action="export-all">${__("Download all groups")}</button>
				<button class="btn btn-default btn-sm" data-action="import">${__("Upload a file…")}</button>
				<input type="file" accept=".json,application/json" class="hidden cvu-import-file">
			</div>`);
		frappe.xcall(CVU + "portability.list_presets").then((presets) => {
			this.$body.find(".cvu-presets").html(
				presets
					.map((p) => {
						const off = g.is_admin || !p.available.length;
						return `<div class="cvu-preset">
						<div class="cvu-preset-title">${esc(p.title)}</div>
						<p class="cvu-muted">${esc(p.description)}</p>
						<div class="cvu-chips">${p.doctypes
							.slice(0, 6)
							.map((d) => `<span class="cvu-chip ${p.missing.includes(d) ? "muted" : ""}">${esc(__(d))}</span>`)
							.join("")}${p.doctypes.length > 6 ? `<span class="cvu-muted">+${p.doctypes.length - 6}</span>` : ""}</div>
						${p.missing.length ? `<div class="cvu-muted small">${__("{0} not on this site", [p.missing.length])}</div>` : ""}
						<div class="cvu-row-gap">
							<button class="btn btn-xs btn-primary" data-preset="${esc(p.name)}" data-mode="merge" ${off ? "disabled" : ""}>${__("Add to current")}</button>
							<button class="btn btn-xs btn-default" data-preset="${esc(p.name)}" data-mode="replace" ${off ? "disabled" : ""}>${__("Use only this")}</button>
						</div>
					</div>`;
					})
					.join("")
			);
			this.$body.find("[data-preset]").on("click", (e) => this.apply_preset(e.currentTarget.dataset.preset, e.currentTarget.dataset.mode));
		});
		this.$body.find("[data-action=export-one]").on("click", () => this.export_groups([this.current]));
		this.$body.find("[data-action=export-all]").on("click", () => this.export_groups(null));
		const $file = this.$body.find(".cvu-import-file");
		this.$body.find("[data-action=import]").on("click", () => $file.trigger("click"));
		$file.on("change", (e) => {
			const file = e.target.files[0];
			e.target.value = "";
			if (file) file.text().then((text) => this.import_payload(text));
		});
	}

	apply_preset(preset, mode) {
		const args = { group_name: this.current, preset, mode };
		frappe.xcall(CVU + "portability.preview_preset", args).then((preview) =>
			this.show_preview(preview, __("Save changes"), () =>
				frappe
					.xcall(CVU + "portability.apply_preset", { ...args, expected_modified: this.data.group.modified }, "POST", {
						freeze: true,
						freeze_message: __("Saving…"),
					})
					.then(() => {
						frappe.show_alert({ message: __("Preset applied"), indicator: "green" });
						this.tab = "access";
						this.draft = {};
						this.saved = {};
						return this.reload_group();
					})
			)
		);
	}

	export_groups(names) {
		frappe.xcall(CVU + "portability.export_groups", { group_names: names }).then((data) => {
			const blob = new Blob([JSON.stringify(data, null, 1)], { type: "application/json" });
			const a = document.createElement("a");
			a.href = URL.createObjectURL(blob);
			a.download = `groups-${names && names.length === 1 ? frappe.scrub(names[0]) : "all"}-${frappe.datetime.nowdate()}.json`;
			a.click();
			URL.revokeObjectURL(a.href);
		});
	}

	import_payload(text) {
		let payload;
		try {
			payload = JSON.parse(text);
		} catch (e) {
			frappe.msgprint(__("This file could not be read. Please upload a file downloaded from Access Studio."));
			return;
		}
		frappe.xcall(CVU + "portability.preview_import", { payload }).then((groups) => {
			const d = new frappe.ui.Dialog({
				title: __("Upload {0} group(s)", [groups.length]),
				size: "large",
				fields: [
					{ fieldname: "overwrite", fieldtype: "Check", label: __("Replace groups that already exist here"), default: 0 },
					{ fieldname: "list", fieldtype: "HTML" },
				],
				primary_action_label: __("Upload"),
				primary_action: ({ overwrite }) => {
					d.disable_primary_action();
					frappe
						.xcall(CVU + "portability.import_groups", { payload, overwrite })
						.then((r) => {
							d.hide();
							frappe.msgprint(
								__("Added or updated: {0}. Left unchanged (already here): {1}.", [
									r.imported.map((x) => esc(x.group)).join(", ") || __("none"),
									r.skipped_existing.map(esc).join(", ") || __("none"),
								])
							);
							this.load_groups().then(() => this.reload_group());
						})
						.catch(() => d.enable_primary_action());
				},
			});
			d.fields_dict.list.$wrapper.html(
				`<div class="cvu-diff">${groups
					.map(
						(g) => `<div class="cvu-diff-row"><div class="cvu-diff-dt">${esc(g.group)}
						${g.exists ? `<span class="indicator-pill orange">${__("already here")}</span>` : `<span class="indicator-pill green">${__("new")}</span>`}
						${g.is_admin ? `<span class="indicator-pill blue">${__("Full access")}</span>` : ""}</div>
						<div>${esc(g.summary)}${g.skipped_doctypes.length ? `<div class="cvu-muted">${__("Not on this site")}: ${g.skipped_doctypes.map((x) => esc(__(x))).join(", ")}</div>` : ""}</div></div>`
					)
					.join("")}</div>`
			);
			d.show();
		});
	}

	// ── Check a person tab ───────────────────────────────────────────────

	render_test() {
		this.$body.html(`
			<p class="cvu-muted cvu-help">${__("Pick anyone to see exactly what they can do right now, including access from outside this group. Nothing is changed.")}</p>
			<div class="cvu-sim-form"></div>
			<div class="cvu-sim-result"></div>`);
		const control = frappe.ui.form.make_control({
			parent: this.$body.find(".cvu-sim-form"),
			df: {
				fieldtype: "Link",
				options: "User",
				fieldname: "user",
				label: __("Person"),
				get_query: () => ({ filters: { user_type: "System User", enabled: 1 } }),
				change: () => control.get_value() && this.simulate(control.get_value()),
			},
			render_input: true,
		});
		const first = (this.data.group.users || [])[0];
		if (first) control.set_value(first);
	}

	simulate(user) {
		const $r = this.$body.find(".cvu-sim-result").html(`<div class="cvu-skeleton small"></div>`);
		frappe.xcall(CVU + "simulator.simulate_user", { user }).then((s) => {
			const shown = ["read", "write", "create", "delete", "submit", "print", "export"];
			let html = `<div class="cvu-sim-head">
				${frappe.avatar(s.user.name, "avatar-medium")}
				<div><div class="cvu-title">${esc(s.user.full_name || s.user.name)}</div>
				<div class="cvu-muted">${(s.groups || []).length ? __("Groups: {0}", [s.groups.map(esc).join(", ")]) : __("Not in any group")}
				· ${s.idle_timeout_minutes ? __("signs out after {0} idle min", [s.idle_timeout_minutes]) : __("no auto sign-out")}</div></div>
			</div>`;
			if (s.is_unrestricted) html += `<div class="cvu-note">${__("This person is a System Manager and can do everything.")}</div>`;
			if ((s.sign_in_hours || []).length || (s.allowed_ips || []).length)
				html += `<div class="cvu-note">${[
					(s.sign_in_hours || []).length ? __("Can sign in only between {0}", [s.sign_in_hours.map(esc).join(", ")]) : "",
					(s.allowed_ips || []).length ? __("Only from network addresses starting with {0}", [s.allowed_ips.map(esc).join(", ")]) : "",
				]
					.filter(Boolean)
					.join("<br>")}</div>`;
			html += `<div class="cvu-adv-wrap"><table class="cvu-adv-grid"><thead><tr><th></th>${shown
				.map((p) => `<th>${esc(PERM_LABELS[p][0])}</th>`)
				.join("")}</tr></thead><tbody>`;
			s.modules.forEach((m) => {
				const rows = m.items.filter((it) => it.granted.length);
				if (!rows.length) return;
				html += `<tr class="cvu-sim-mod"><td colspan="${shown.length + 1}">${esc(__(m.module))}</td></tr>`;
				rows.forEach((it) => {
					html += `<tr><td class="cvu-adv-name">${esc(__(it.doctype))}</td>${shown
						.map((p) => `<td>${it.granted.includes(p) ? `<span class="cvu-yes">✓</span>` : ""}</td>`)
						.join("")}</tr>`;
				});
			});
			html += `</tbody></table></div>`;
			if (!s.modules.some((m) => m.items.some((it) => it.granted.length)))
				html += `<div class="cvu-muted cvu-pad">${__("No access to any document type in the list.")}</div>`;
			if (s.field_rules.length)
				html += `<h5 class="cvu-h cvu-gap">${__("Field rules")}</h5><div class="cvu-chips">${s.field_rules
					.map((f) => `<span class="cvu-chip">${esc(__(f.document_type))} · ${esc(__(f.label || f.fieldname))}: ${esc(__(f.field_state))}</span>`)
					.join("")}</div>`;
			if (s.hidden_menu_items.length)
				html += `<h5 class="cvu-h cvu-gap">${__("Hidden from menu")}</h5><div class="cvu-chips">${s.hidden_menu_items
					.map((l) => `<span class="cvu-chip">${esc(__(l))}</span>`)
					.join("")}</div>`;
			$r.html(html);
		});
	}

	// ── History tab ──────────────────────────────────────────────────────

	render_history() {
		this.$body.html(`<div class="cvu-skeleton small"></div>`);
		frappe.xcall(CVU + "audit.get_activity", { group_name: this.current }).then((rows) => {
			if (!rows.length) {
				this.$body.html(`<div class="cvu-empty"><div class="cvu-empty-title">${__("No changes yet")}</div></div>`);
				return;
			}
			this.$body.html(
				`<div class="cvu-timeline">${rows
					.map((r) => {
						const changes = JSON.parse(r.changes || "{}");
						const detail = Array.isArray(changes) && changes.length && changes[0].doctype !== undefined && changes[0].granted
							? `<div class="cvu-diff">${changes
									.map(
										(c) => `<div class="cvu-diff-row"><div class="cvu-diff-dt">${esc(__(c.doctype))}</div><div>${c.granted
											.map((p) => `<span class="cvu-chip add">+ ${esc((PERM_LABELS[p] || [p])[0])}</span>`)
											.join("")}${c.revoked.map((p) => `<span class="cvu-chip del">− ${esc((PERM_LABELS[p] || [p])[0])}</span>`).join("")}</div></div>`
									)
									.join("")}</div>`
							: `<pre>${esc(JSON.stringify(changes, null, 2))}</pre>`;
						return `<details class="cvu-event">
						<summary>${frappe.avatar(r.changed_by, "avatar-xs")}
							<b>${esc(frappe.user.full_name(r.changed_by))}</b> <span class="cvu-muted">${esc(__(r.action)).toLowerCase()}</span>
							<span>${esc(r.summary)}</span>
							<span class="cvu-spacer"></span><span class="cvu-muted">${frappe.datetime.comment_when(r.changed_on)}</span>
						</summary>${detail}</details>`;
					})
					.join("")}</div>`
			);
		});
	}

	// ── Styles ───────────────────────────────────────────────────────────

	inject_css() {
		if (document.getElementById("cvu-studio-css")) return;
		const style = document.createElement("style");
		style.id = "cvu-studio-css";
		style.textContent = `
			.cvu-studio{display:grid;grid-template-columns:250px minmax(0,1fr);gap:20px;align-items:start}
			.cvu-side{position:sticky;top:70px}
			.cvu-side-title{font-size:var(--text-xs);text-transform:uppercase;letter-spacing:.06em;color:var(--text-muted);margin:4px 4px 8px}
			.cvu-group-list{margin-top:8px;max-height:calc(100vh - 200px);overflow:auto;display:flex;flex-direction:column;gap:2px}
			.cvu-group{display:flex;gap:10px;align-items:center;width:100%;text-align:left;border:0;background:none;padding:8px;border-radius:var(--border-radius-md);color:var(--text-color)}
			.cvu-group:hover{background:var(--fg-hover-color)}
			.cvu-group.active{background:var(--card-bg);box-shadow:var(--shadow-sm)}
			.cvu-avatar{width:30px;height:30px;border-radius:8px;display:grid;place-items:center;background:var(--subtle-accent);color:var(--text-color);font-weight:600;flex:none}
			.cvu-group-text{display:flex;flex-direction:column;min-width:0;flex:1}
			.cvu-group-name{font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
			.cvu-group-meta{font-size:var(--text-xs);color:var(--text-muted)}
			.cvu-dot{width:8px;height:8px;border-radius:50%;flex:none}
			.cvu-dot.on{background:var(--green-500)}.cvu-dot.off{background:var(--gray-400)}.cvu-dot.admin{background:var(--blue-500)}
			.cvu-main{background:var(--card-bg);border-radius:var(--border-radius-lg);box-shadow:var(--card-shadow,var(--shadow-sm));padding:20px 24px;min-height:65vh;min-width:0}
			.cvu-head{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}
			.cvu-title{font-size:var(--text-xl);font-weight:600;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
			.cvu-muted{color:var(--text-muted);font-size:var(--text-sm)}
			.cvu-help{margin:0 0 12px}
			.cvu-pad{padding:16px}
			.cvu-h{margin:0 0 4px;font-weight:600}
			.cvu-gap{margin-top:28px}
			.cvu-spacer{flex:1}
			.cvu-count{background:var(--control-bg);border-radius:999px;padding:0 7px;font-size:var(--text-xs);margin-left:2px}
			.cvu-tabs{display:flex;gap:2px;border-bottom:1px solid var(--border-color);margin:18px 0 16px;overflow-x:auto}
			.cvu-tab{border:0;background:none;padding:8px 12px;color:var(--text-muted);border-bottom:2px solid transparent;margin-bottom:-1px;white-space:nowrap}
			.cvu-tab:hover{color:var(--text-color)}
			.cvu-tab.active{color:var(--text-color);border-bottom-color:var(--text-color);font-weight:600}
			.cvu-toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
			.cvu-toolbar .form-control{max-width:240px}
			.cvu-switch-label{display:flex;gap:6px;align-items:center;margin:0;font-size:var(--text-sm);color:var(--text-muted);cursor:pointer}
			.cvu-mod{border:1px solid var(--border-color);border-radius:var(--border-radius-md);margin-bottom:10px;overflow:hidden}
			.cvu-mod-head{display:flex;gap:8px;align-items:center;padding:8px 12px;background:var(--subtle-fg);cursor:pointer;flex-wrap:wrap}
			.cvu-mod-head.static{cursor:default}
			.cvu-mod-name{font-weight:600}
			.cvu-setall{font-size:var(--text-xs)}
			.cvu-mod-head .cvu-levels .cvu-level{padding:1px 8px;font-size:var(--text-xs)}
			.cvu-dt{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 12px;border-top:1px solid var(--border-color)}
			.cvu-dt:hover{background:var(--fg-hover-color)}
			.cvu-dt.changed{box-shadow:inset 3px 0 0 var(--orange-400)}
			.cvu-dt-name a,.cvu-adv-name a{color:var(--text-color)}
			.cvu-remove-dt{opacity:0;padding:0 4px}
			.cvu-dt:hover .cvu-remove-dt,tr:hover .cvu-remove-dt{opacity:.6}
			.cvu-levels{display:inline-flex;background:var(--control-bg);border-radius:var(--border-radius-md);padding:2px;gap:2px;flex-wrap:wrap}
			.cvu-level{border:0;background:none;padding:3px 10px;border-radius:calc(var(--border-radius-md) - 2px);font-size:var(--text-sm);color:var(--text-muted);white-space:nowrap}
			.cvu-level:hover{color:var(--text-color)}
			.cvu-level.active{background:var(--card-bg);color:var(--text-color);box-shadow:var(--shadow-xs,0 1px 2px rgba(0,0,0,.08));font-weight:500}
			.cvu-level.lvl-none.active{color:var(--gray-700)}
			.cvu-level.lvl-view.active{color:var(--blue-600)}
			.cvu-level.lvl-standard.active{color:var(--green-600)}
			.cvu-level.lvl-full.active{color:var(--purple-600,var(--blue-700))}
			.cvu-level.custom{color:var(--orange-600)}
			.cvu-adv-wrap{overflow:auto}
			.cvu-adv-grid{width:100%;border-collapse:collapse;font-size:var(--text-sm)}
			.cvu-adv-grid th{font-weight:500;color:var(--text-muted);padding:6px 4px;text-align:center;white-space:nowrap;border-bottom:1px solid var(--border-color)}
			.cvu-adv-grid td{padding:5px 4px;text-align:center;border-top:1px solid var(--border-color)}
			.cvu-adv-grid td.cvu-adv-name{text-align:left;padding-left:12px;min-width:200px}
			.cvu-adv-grid td.cvu-changed{background:var(--orange-50,#fff4e5)}
			.cvu-sim-mod td{text-align:left!important;font-weight:600;background:var(--subtle-fg);padding-left:12px!important}
			.cvu-savebar{position:sticky;bottom:12px;display:none;gap:8px;align-items:center;justify-content:flex-end;background:var(--card-bg);border:1px solid var(--border-color);box-shadow:var(--shadow-lg,0 8px 24px rgba(0,0,0,.12));border-radius:var(--border-radius-lg);padding:10px 12px;margin-top:12px;z-index:5}
			.cvu-savebar.visible{display:flex}
			.cvu-savebar-text{flex:1;font-weight:500}
			.cvu-always{margin-top:16px}
			.cvu-always summary{cursor:pointer}
			.cvu-head-actions{display:flex;gap:8px;flex-shrink:0}
			.cvu-tag{padding:1px 8px;border-radius:999px;background:var(--bg-orange);color:var(--text-on-orange);font-size:var(--text-xs);white-space:nowrap}
			.cvu-chip{display:inline-block;padding:2px 9px;margin:2px;border-radius:999px;background:var(--control-bg);font-size:var(--text-xs)}
			.cvu-chip.add{background:var(--green-100);color:var(--green-800)}
			.cvu-chip.del{background:var(--red-100);color:var(--red-800)}
			.cvu-chip.muted{opacity:.5;text-decoration:line-through}
			.cvu-chips{margin:6px 0}
			.cvu-note{background:var(--subtle-accent);border-radius:var(--border-radius-md);padding:10px 14px;margin:8px 0;font-size:var(--text-sm)}
			.cvu-empty{text-align:center;padding:40px 16px}
			.cvu-empty-title{font-size:var(--text-lg);font-weight:600;margin-bottom:4px}
			.cvu-welcome{max-width:520px;margin:48px auto;text-align:center}
			.cvu-welcome-icon{width:56px;height:56px;margin:0 auto 12px;border-radius:16px;background:var(--subtle-accent);display:grid;place-items:center}
			.cvu-steps{text-align:left;margin:16px auto 24px;max-width:420px;color:var(--text-muted);line-height:2}
			.cvu-steps b{color:var(--text-color)}
			.cvu-people{display:flex;flex-direction:column}
			.cvu-person{display:flex;gap:10px;align-items:center;padding:10px 4px;border-bottom:1px solid var(--border-color)}
			.cvu-field-pick{max-width:360px}
			.cvu-field-search{max-width:240px;margin:8px 0}
			.cvu-field{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:8px 4px;border-bottom:1px solid var(--border-color)}
			.cvu-warn{background:var(--orange-100);color:var(--orange-700);border-radius:999px;padding:0 8px;font-size:var(--text-xs);margin-left:6px}
			.cvu-menu-item{display:flex;justify-content:space-between;align-items:center;padding:8px 12px;border-top:1px solid var(--border-color);margin:0;cursor:pointer;font-weight:400}
			.cvu-toggle{position:relative;width:34px;height:20px;flex:none}
			.cvu-toggle input{opacity:0;width:0;height:0;position:absolute}
			.cvu-toggle span{position:absolute;inset:0;background:var(--gray-300);border-radius:999px;transition:.2s}
			.cvu-toggle span:before{content:"";position:absolute;width:16px;height:16px;left:2px;top:2px;background:#fff;border-radius:50%;transition:.2s;box-shadow:0 1px 2px rgba(0,0,0,.2)}
			.cvu-toggle input:checked+span{background:var(--green-500)}
			.cvu-toggle input:checked+span:before{transform:translateX(14px)}
			.cvu-presets{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px;margin-top:8px}
			.cvu-preset{border:1px solid var(--border-color);border-radius:var(--border-radius-lg);padding:14px;display:flex;flex-direction:column;gap:6px}
			.cvu-preset p{margin:0;flex:1}
			.cvu-preset-title{font-weight:600}
			.cvu-row-gap{display:flex;gap:8px;flex-wrap:wrap;margin-top:6px}
			.cvu-preview-sum{font-weight:600;font-size:var(--text-base);margin-bottom:8px}
			.cvu-diff{border:1px solid var(--border-color);border-radius:var(--border-radius-md);overflow:hidden;margin-top:8px}
			.cvu-diff-row{display:grid;grid-template-columns:minmax(140px,30%) 1fr;gap:10px;padding:8px 12px;border-top:1px solid var(--border-color)}
			.cvu-diff-row:first-child{border-top:0}
			.cvu-diff-dt{font-weight:500}
			.cvu-sim-head{display:flex;gap:12px;align-items:center;margin:12px 0}
			.cvu-yes{color:var(--green-600)}
			.cvu-timeline{display:flex;flex-direction:column}
			.cvu-event{border-bottom:1px solid var(--border-color);padding:10px 0}
			.cvu-event summary{cursor:pointer;display:flex;gap:8px;align-items:center;flex-wrap:wrap;list-style:none}
			.cvu-event pre{margin-top:8px;max-height:260px;overflow:auto;font-size:var(--text-xs)}
			.cvu-skeleton{height:240px;border-radius:var(--border-radius-md);background:linear-gradient(90deg,var(--subtle-fg) 25%,var(--control-bg) 50%,var(--subtle-fg) 75%);background-size:200% 100%;animation:cvu-shimmer 1.2s infinite}
			.cvu-skeleton.small{height:80px}
			@keyframes cvu-shimmer{to{background-position:-200% 0}}
			@media (max-width:900px){.cvu-studio{grid-template-columns:1fr}.cvu-side{position:static}.cvu-dt{flex-direction:column;align-items:flex-start}}
		`;
		document.head.appendChild(style);
	}
}
