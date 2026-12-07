// Group admins (non System Managers) can choose the columns and list options
// for the document types their group manages. Saved through
// cloudverce_utility.access_control.save_listview_settings_api.

window.CVU = window.CVU || {};

(function () {
	const SAVE_METHOD = "cloudverce_utility.access_control.save_listview_settings_api";
	const MAX_COLUMNS = 10;
	const OPTIONS = [
		["disable_count", __("Hide the record count")],
		["disable_sidebar_stats", __("Hide sidebar statistics")],
		["disable_auto_refresh", __("Do not refresh automatically")],
		["disable_comment_count", __("Hide comment count")],
		["show_tags", __("Show tags")],
		["allow_edit", __("Allow editing many records at once")],
	];
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));

	class ColumnPicker {
		constructor(listview) {
			this.listview = listview;
			this.doctype = listview.doctype;
			this.meta = frappe.get_meta(this.doctype);
			this.settings = listview.list_view_settings || {};
			this.columns = this.initial_columns();
			this.original = this.columns.map((c) => c.fieldname);
			this.search = "";
			this.make();
		}

		// The first column is always the title; the status pill is kept if the doctype has one.
		title_column() {
			const title = this.meta.title_field && frappe.meta.get_docfield(this.doctype, this.meta.title_field.trim());
			return title ? { fieldname: title.fieldname, label: title.label } : { fieldname: "name", label: "ID" };
		}

		initial_columns() {
			let cols = [];
			try {
				cols = this.settings.fields ? JSON.parse(this.settings.fields) : [];
			} catch (e) {
				cols = [];
			}
			if (!cols.length) {
				cols = [this.title_column()];
				if (frappe.has_indicator(this.doctype)) cols.push({ fieldname: "status_field", label: "Status", type: "Status" });
				this.meta.fields
					.filter((f) => f.in_list_view && !frappe.model.no_value_type.includes(f.fieldtype))
					.forEach((f) => cols.push({ fieldname: f.fieldname, label: f.label }));
			}
			const seen = new Set();
			return cols.filter((c) => c.fieldname && !seen.has(c.fieldname) && seen.add(c.fieldname));
		}

		available() {
			const chosen = new Set(this.columns.map((c) => c.fieldname));
			const q = this.search.toLowerCase();
			return this.meta.fields.filter(
				(f) =>
					!frappe.model.no_value_type.includes(f.fieldtype) &&
					!f.hidden &&
					!chosen.has(f.fieldname) &&
					(!q || (__(f.label || "") + " " + f.fieldname).toLowerCase().includes(q))
			);
		}

		is_locked(col, idx) {
			return idx === 0 || col.fieldname === "status_field";
		}

		make() {
			this.dialog = new frappe.ui.Dialog({
				title: __("Columns for {0}", [__(this.doctype)]),
				size: "large",
				fields: [
					{ fieldtype: "HTML", fieldname: "picker" },
					{ fieldtype: "Section Break", label: __("List options"), collapsible: 1 },
					...OPTIONS.map(([fieldname, label], i) => [
						{ fieldtype: "Check", fieldname, label, default: this.settings[fieldname] || 0 },
						...(i === 2 ? [{ fieldtype: "Column Break" }] : []),
					]).flat(),
				],
				primary_action_label: __("Save"),
				primary_action: () => this.save(),
			});
			this.$picker = this.dialog.get_field("picker").$wrapper;
			this.inject_css();
			this.render();
			this.dialog.show();
		}

		render() {
			const free = MAX_COLUMNS - this.columns.length;
			this.$picker.html(`
				<div class="cvu-cols">
					<div class="cvu-cols-pane">
						<div class="cvu-cols-head">${__("Shown")} <span class="text-muted">${this.columns.length}/${MAX_COLUMNS}</span></div>
						<div class="cvu-cols-list">${this.columns
							.map((c, i) => {
								const locked = this.is_locked(c, i);
								return `<div class="cvu-col-row" data-idx="${i}">
									<span class="cvu-col-label">${esc(__(c.label || c.fieldname, null, this.doctype))}</span>
									${locked ? `<span class="text-muted small">${i === 0 ? __("title") : __("status")}</span>` : `
									<button class="btn btn-xs btn-default" data-move="-1" ${i <= 1 ? "disabled" : ""} title="${__("Move up")}">↑</button>
									<button class="btn btn-xs btn-default" data-move="1" ${i === this.columns.length - 1 ? "disabled" : ""} title="${__("Move down")}">↓</button>
									<button class="btn btn-xs btn-default" data-drop title="${__("Remove")}">✕</button>`}
								</div>`;
							})
							.join("")}</div>
					</div>
					<div class="cvu-cols-pane">
						<div class="cvu-cols-head">${__("Add a column")}</div>
						<input class="form-control input-xs cvu-cols-search" placeholder="${__("Search fields")}" value="${esc(this.search)}">
						<div class="cvu-cols-list">${
							free <= 0
								? `<div class="text-muted small cvu-cols-empty">${__("Remove a column to add another.")}</div>`
								: this.available()
										.map(
											(f) => `<div class="cvu-col-row cvu-col-add" data-field="${esc(f.fieldname)}">
												<span class="cvu-col-label">${esc(__(f.label || f.fieldname, null, this.doctype))}</span>
												<span class="text-muted small">${esc(__(f.fieldtype))}</span>
											</div>`
										)
										.join("") || `<div class="text-muted small cvu-cols-empty">${__("No more fields")}</div>`
						}</div>
					</div>
				</div>`);

			this.$picker.find("[data-move]").on("click", (e) => {
				const i = Number($(e.currentTarget).closest("[data-idx]").data("idx"));
				const j = i + Number(e.currentTarget.dataset.move);
				[this.columns[i], this.columns[j]] = [this.columns[j], this.columns[i]];
				this.render();
			});
			this.$picker.find("[data-drop]").on("click", (e) => {
				this.columns.splice(Number($(e.currentTarget).closest("[data-idx]").data("idx")), 1);
				this.render();
			});
			this.$picker.find(".cvu-col-add").on("click", (e) => {
				const f = this.meta.fields.find((x) => x.fieldname === e.currentTarget.dataset.field);
				if (f) this.columns.push({ fieldname: f.fieldname, label: f.label });
				this.render();
			});
			this.$picker.find(".cvu-cols-search").on(
				"input",
				frappe.utils.debounce((e) => {
					this.search = e.target.value;
					this.render();
					this.$picker.find(".cvu-cols-search").trigger("focus").val(this.search);
				}, 200)
			);
		}

		save() {
			const values = this.dialog.get_values() || {};
			const now = this.columns.map((c) => c.fieldname);
			const settings = { fields: JSON.stringify(this.columns) };
			OPTIONS.forEach(([fieldname]) => (settings[fieldname] = values[fieldname] ? 1 : 0));
			frappe
				.xcall(SAVE_METHOD, {
					doctype: this.doctype,
					listview_settings: settings,
					removed_listview_fields: this.original.filter((f) => !now.includes(f)),
				})
				.then((r) => {
					this.dialog.hide();
					frappe.show_alert({ message: __("List updated"), indicator: "green" });
					this.listview.refresh_columns(r.meta, r.listview_settings);
				});
		}

		inject_css() {
			if (document.getElementById("cvu-cols-css")) return;
			const style = document.createElement("style");
			style.id = "cvu-cols-css";
			style.textContent = `
				.cvu-cols{display:grid;grid-template-columns:1fr 1fr;gap:16px}
				.cvu-cols-pane{border:1px solid var(--border-color);border-radius:var(--border-radius-md);padding:10px;min-height:280px}
				.cvu-cols-head{font-weight:600;margin-bottom:8px;display:flex;justify-content:space-between}
				.cvu-cols-search{margin-bottom:8px}
				.cvu-cols-list{max-height:320px;overflow:auto}
				.cvu-col-row{display:flex;align-items:center;gap:6px;padding:6px 8px;border-radius:var(--border-radius-sm)}
				.cvu-col-row:hover{background:var(--subtle-fg)}
				.cvu-col-label{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
				.cvu-col-add{cursor:pointer}
				.cvu-cols-empty{padding:8px}
				@media (max-width:640px){.cvu-cols{grid-template-columns:1fr}}`;
			document.head.appendChild(style);
		}
	}

	function allowed(listview) {
		const boot = frappe.boot || {};
		return (
			!frappe.user.has_role("System Manager") &&
			boot.cloudverce_is_list_settings_admin &&
			(boot.cloudverce_list_settings_doctypes || []).includes(listview.doctype)
		);
	}

	function patch() {
		const ListView = frappe.views && frappe.views.ListView;
		if (!ListView) return false;
		if (ListView.prototype._cvu_columns_patched) return true;

		const base_menu = ListView.prototype.get_menu_items;
		const base_show = ListView.prototype.show_list_settings;

		ListView.prototype.get_menu_items = function () {
			const items = base_menu.call(this) || [];
			if (allowed(this) && !items.some((i) => i.label === __("List Settings", null, "Button in list view menu"))) {
				items.push(this.get_view_settings());
			}
			return items;
		};
		ListView.prototype.show_list_settings = function () {
			if (!allowed(this)) return base_show.call(this);
			frappe.model.with_doctype(this.doctype, () => new ColumnPicker(this));
		};
		ListView.prototype._cvu_columns_patched = true;
		return true;
	}

	CVU.patch_list_view_for_list_settings = patch;
	if (!patch()) {
		const timer = setInterval(() => patch() && clearInterval(timer), 200);
	}
})();
