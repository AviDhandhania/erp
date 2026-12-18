frappe.ui.form.on("Clothing Metadata Settings", {
    refresh(frm) {
        _render_metadata_quick_editor(frm);
        _render_naming_builder(frm);
    },
    naming_template(frm) {
        _render_naming_builder(frm);
    },
    naming_separator(frm) {
        _render_naming_builder(frm);
    },
    enable_auto_item_naming(frm) {
        _render_naming_builder(frm);
    },
});

const _NAMING_TOKENS = [
    { key: "brand", label: "Brand", sample: "ROMAIN" },
    { key: "custom_clothing_category", label: "Category", sample: "Bottom" },
    { key: "custom_clothing_product_type", label: "Product Type", sample: "Denim" },
    { key: "custom_clothing_fit", label: "Fit", sample: "Flare" },
    { key: "custom_clothing_pattern", label: "Pattern", sample: "Plain Weave" },
    { key: "custom_clothing_style_code", label: "Style Code", sample: "RMNJ-0034" },
    { key: "custom_clothing_collection", label: "Collection", sample: "AW26" },
    { key: "custom_clothing_fabric", label: "Fabric", sample: "Cotton" },
    { key: "custom_clothing_season", label: "Season", sample: "Winter" },
];

function _render_naming_builder(frm) {
    const wrapper = frm.fields_dict.naming_builder_html && frm.fields_dict.naming_builder_html.$wrapper;
    if (!wrapper) return;
    const e = frappe.utils.escape_html;
    const tmpl = frm.doc.naming_template || "";
    const sep = frm.doc.naming_separator != null && frm.doc.naming_separator !== "" ? frm.doc.naming_separator : " ";

    const sampleMap = {};
    _NAMING_TOKENS.forEach((t) => { sampleMap[t.key] = t.sample; });
    const matches = tmpl.match(/\{([a-zA-Z0-9_]+)\}/g) || [];
    const previewParts = matches
        .map((m) => sampleMap[m.slice(1, -1)] || "")
        .filter((v) => v);
    const preview = previewParts.join(sep);

    const buttons = _NAMING_TOKENS
        .map(
            (t) => `<button type="button" class="btn btn-xs btn-default cm-token-btn" data-token="{${e(t.key)}}">+ ${e(t.label)}</button>`
        )
        .join(" ");

    wrapper.html(`
        <div style="padding:12px;border:1px solid var(--border-color);border-radius:8px;background:var(--subtle-fg);margin:4px 0 12px;">
            <div style="font-size:12px;font-weight:600;margin-bottom:8px;">${__("Click fields in order to add to Naming Template:")}</div>
            <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;">
                ${buttons}
                <button type="button" class="btn btn-xs btn-danger cm-token-clear">${__("Clear")}</button>
            </div>
            <div style="font-size:12px;">
                <span class="text-muted">${__("Live Preview:")}</span>
                <b style="margin-left:6px;">${e(preview || "—")}</b>
            </div>
        </div>
    `);

    wrapper.find(".cm-token-btn").on("click", function () {
        const tok = $(this).data("token");
        const cur = (frm.doc.naming_template || "").trim();
        frm.set_value("naming_template", cur ? `${cur} ${tok}` : tok);
    });

    wrapper.find(".cm-token-clear").on("click", function () {
        frm.set_value("naming_template", "");
    });
}

function _render_metadata_quick_editor(frm) {
    const wrapper = frm.fields_dict.quick_editor_html && frm.fields_dict.quick_editor_html.$wrapper;
    if (!wrapper) return;

    const e = frappe.utils.escape_html;
    const rows = frm.doc.options || [];

    const groups = [
        { title: "Categories", field_key: "Category", category: "All", placeholder: "e.g. Accessories" },
        { title: "Bottom — Product Types", field_key: "Product Type", category: "Bottom", placeholder: "e.g. Joggers" },
        { title: "Top — Product Types", field_key: "Product Type", category: "Top", placeholder: "e.g. Hoodie" },
        { title: "Bottom — Fits", field_key: "Fit", category: "Bottom", placeholder: "e.g. Tapered" },
        { title: "Top — Fits", field_key: "Fit", category: "Top", placeholder: "e.g. Oversized" },
        { title: "Bottom — Patterns", field_key: "Pattern", category: "Bottom", placeholder: "e.g. Twill Weave" },
        { title: "Top — Patterns", field_key: "Pattern", category: "Top", placeholder: "e.g. Solid" },
    ];

    const cards = groups
        .map((g, idx) => {
            const items = rows.filter(
                (r) => r.field_key === g.field_key && (r.category || "All") === g.category
            );
            const pills = items.length
                ? items
                      .map((r) => {
                          const disabled = !r.enabled;
                          return `
                            <span class="cm-pill" style="display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:999px;font-size:12px;border:1px solid var(--border-color);background:${disabled ? "var(--bg-color)" : "var(--subtle-fg)"};opacity:${disabled ? "0.55" : "1"};">
                                <span>${e(r.value)}</span>
                                <a href="#" class="cm-remove" data-name="${e(r.name)}" title="${__("Remove")}" style="color:var(--text-muted);font-weight:700;text-decoration:none;line-height:1;">&times;</a>
                            </span>`;
                      })
                      .join("")
                : `<span class="text-muted" style="font-size:12px;">${__("No values yet")}</span>`;

            return `
                <div class="frappe-card" style="padding:14px;border:1px solid var(--border-color);border-radius:8px;background:var(--card-bg);">
                    <div style="font-weight:600;font-size:13px;margin-bottom:10px;">${e(g.title)}</div>
                    <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px;min-height:28px;align-items:center;">
                        ${pills}
                    </div>
                    <div style="display:flex;gap:6px;">
                        <input type="text" class="form-control input-sm cm-input" data-idx="${idx}" placeholder="${e(g.placeholder)}" style="flex:1;" />
                        <button type="button" class="btn btn-sm btn-primary cm-add" data-idx="${idx}">${__("Add")}</button>
                    </div>
                </div>`;
        })
        .join("");

    wrapper.html(`
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(280px, 1fr));gap:12px;margin:8px 0 4px;">
            ${cards}
        </div>
        <div class="text-muted" style="font-size:11px;margin:8px 0 12px;">
            ${__("Tip: Type a value and press Enter to add it quickly. Click Save when done to update all Item dropdowns.")}
        </div>
    `);

    const addValue = (idx) => {
        const g = groups[idx];
        const input = wrapper.find(`.cm-input[data-idx="${idx}"]`);
        const val = (input.val() || "").trim();
        if (!val) return;
        const exists = (frm.doc.options || []).some(
            (r) =>
                r.field_key === g.field_key &&
                (r.category || "All") === g.category &&
                String(r.value || "").trim().toLowerCase() === val.toLowerCase()
        );
        if (exists) {
            frappe.show_alert({ message: __("{0} already exists in {1}", [val, g.title]), indicator: "orange" });
            input.val("").focus();
            return;
        }
        const row = frm.add_child("options", {
            field_key: g.field_key,
            category: g.category,
            value: val,
            enabled: 1,
        });
        frm.refresh_field("options");
        frm.dirty();
        _render_metadata_quick_editor(frm);
        wrapper.find(`.cm-input[data-idx="${idx}"]`).focus();
    };

    wrapper.find(".cm-add").on("click", function () {
        addValue(Number($(this).data("idx")));
    });

    wrapper.find(".cm-input").on("keydown", function (ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            addValue(Number($(this).data("idx")));
        }
    });

    wrapper.find(".cm-remove").on("click", function (ev) {
        ev.preventDefault();
        const rowName = $(this).data("name");
        const remaining = (frm.doc.options || []).filter((r) => r.name !== rowName);
        frm.doc.options = remaining;
        frm.refresh_field("options");
        frm.dirty();
        _render_metadata_quick_editor(frm);
    });
}
