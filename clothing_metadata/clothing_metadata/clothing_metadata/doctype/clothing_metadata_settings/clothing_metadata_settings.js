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

frappe.ui.form.on("Clothing Metadata Option", {
    options_add(frm) {
        _render_metadata_quick_editor(frm);
        _render_naming_builder(frm);
    },
    options_remove(frm) {
        _render_metadata_quick_editor(frm);
        _render_naming_builder(frm);
    },
    field_key(frm) {
        _render_metadata_quick_editor(frm);
        _render_naming_builder(frm);
    },
    category(frm) {
        _render_metadata_quick_editor(frm);
    },
    value(frm) {
        _render_metadata_quick_editor(frm);
    },
    abbreviation(frm) {
        _render_metadata_quick_editor(frm);
        _render_naming_builder(frm);
    },
    enabled(frm) {
        _render_metadata_quick_editor(frm);
    },
});

function _slugify_field_key(fieldKey) {
    const slug = String(fieldKey || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
    return slug ? `custom_clothing_${slug}` : "";
}

function _get_all_naming_tokens(frm) {
    const base = [
        { key: "brand", label: "Brand", sample: "ROMAIN" },
        { key: "custom_article_number", label: "Article Number", sample: "ART-0001" },
        { key: "custom_clothing_category", label: "Category", sample: "Bottom" },
        { key: "custom_clothing_product_type", label: "Product Type", sample: "Denim" },
        { key: "custom_clothing_fit", label: "Fit", sample: "Flare" },
        { key: "custom_clothing_pattern", label: "Pattern", sample: "Plain Weave" },
    ];
    const seen = new Set(base.map((t) => t.key));
    (frm.doc.options || []).forEach((r) => {
        const fk = (r.field_key || "").trim();
        if (!fk) return;
        const key = _slugify_field_key(fk);
        if (key && !seen.has(key)) {
            seen.add(key);
            base.push({ key, label: fk, sample: r.value || fk });
        }
    });
    return base;
}

function _render_naming_builder(frm) {
    const wrapper = frm.fields_dict.naming_builder_html && frm.fields_dict.naming_builder_html.$wrapper;
    if (!wrapper) return;
    const e = frappe.utils.escape_html;
    const tokens = _get_all_naming_tokens(frm);
    const tmpl = frm.doc.naming_template || "";
    const sep = frm.doc.naming_separator != null && frm.doc.naming_separator !== "" ? frm.doc.naming_separator : " ";

    const sampleMap = {};
    tokens.forEach((t) => { sampleMap[t.key] = t.sample; });
    const matches = tmpl.match(/\{([a-zA-Z0-9_]+)\}/g) || [];
    const previewParts = matches
        .map((m) => sampleMap[m.slice(1, -1)] || "")
        .filter((v) => v);
    const preview = previewParts.join(sep);

    const buttons = tokens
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

    // Dynamically discover every (field_key, category) group in options
    const groupMap = new Map();
    const ensureGroup = (fk, cat) => {
        const key = `${fk}|||${cat}`;
        if (!groupMap.has(key)) {
            groupMap.set(key, {
                field_key: fk,
                category: cat,
                title: cat && cat !== "All" ? `${cat} — ${fk}` : fk,
            });
        }
    };

    ensureGroup("Category", "All");
    rows.forEach((r) => {
        const fk = (r.field_key || "").trim();
        const cat = (r.category || "All").trim() || "All";
        if (fk) ensureGroup(fk, cat);
    });

    const groups = Array.from(groupMap.values());

    const cards = groups
        .map((g, idx) => {
            const items = rows.filter(
                (r) =>
                    (r.field_key || "").trim() === g.field_key &&
                    ((r.category || "All").trim() || "All") === g.category
            );
            const pills = items.length
                ? items
                      .map((r) => {
                          const disabled = !r.enabled;
                          const label = r.abbreviation ? `${r.value} (${r.abbreviation})` : r.value;
                          return `
                            <span class="cm-pill" style="display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:999px;font-size:12px;border:1px solid var(--border-color);background:${disabled ? "var(--bg-color)" : "var(--subtle-fg)"};opacity:${disabled ? "0.55" : "1"};">
                                <span>${e(label)}</span>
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
                        <input type="text" class="form-control input-sm cm-input" data-idx="${idx}" placeholder="${__("Value...")}" style="flex:1;" />
                        <input type="text" class="form-control input-sm cm-abbr" data-idx="${idx}" placeholder="${__("Abbr")}" style="width:76px;" />
                        <button type="button" class="btn btn-sm btn-primary cm-add" data-idx="${idx}">${__("Add")}</button>
                    </div>
                </div>`;
        })
        .join("");

    wrapper.html(`
        <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:12px;margin:8px 0 12px;border:1px dashed var(--border-color);border-radius:8px;background:var(--subtle-fg);">
            <span style="font-weight:600;font-size:12px;">${__("Add New Field:")}</span>
            <input type="text" class="form-control input-sm cm-new-field" placeholder="${__("Field Name (e.g. Wash, GSM, Collar)")}" style="width:220px;" />
            <input type="text" class="form-control input-sm cm-new-cat" value="All" placeholder="${__("Category (All / Bottom / Top)")}" style="width:160px;" />
            <input type="text" class="form-control input-sm cm-new-val" placeholder="${__("First Value (e.g. Stone Wash)")}" style="width:200px;" />
            <button type="button" class="btn btn-sm btn-success cm-add-field">${__("+ Create Field")}</button>
        </div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(280px, 1fr));gap:12px;margin:4px 0;">
            ${cards}
        </div>
        <div class="text-muted" style="font-size:11px;margin:8px 0 12px;">
            ${__("Tip: Add any custom field name above or in the Advanced Table View below. Click Save to automatically create/update the dropdowns on Item and in the Naming Culture Builder.")}
        </div>
    `);

    const addValue = (idx) => {
        const g = groups[idx];
        const input = wrapper.find(`.cm-input[data-idx="${idx}"]`);
        const val = (input.val() || "").trim();
        if (!val) return;
        const exists = (frm.doc.options || []).some(
            (r) =>
                (r.field_key || "").trim().toLowerCase() === g.field_key.toLowerCase() &&
                ((r.category || "All").trim() || "All").toLowerCase() === g.category.toLowerCase() &&
                String(r.value || "").trim().toLowerCase() === val.toLowerCase()
        );
        if (exists) {
            frappe.show_alert({ message: __("{0} already exists in {1}", [val, g.title]), indicator: "orange" });
            input.val("").focus();
            return;
        }
        const abbrInput = wrapper.find(`.cm-abbr[data-idx="${idx}"]`);
        const abbr = (abbrInput.val() || "").trim();
        frm.add_child("options", {
            field_key: g.field_key,
            category: g.category,
            value: val,
            abbreviation: abbr,
            enabled: 1,
        });
        frm.refresh_field("options");
        frm.dirty();
        _render_metadata_quick_editor(frm);
        _render_naming_builder(frm);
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

    wrapper.find(".cm-add-field").on("click", function () {
        const fk = (wrapper.find(".cm-new-field").val() || "").trim();
        const cat = (wrapper.find(".cm-new-cat").val() || "All").trim() || "All";
        const val = (wrapper.find(".cm-new-val").val() || "").trim();
        if (!fk || !val) {
            frappe.show_alert({ message: __("Please enter both a Field Name and a first Value."), indicator: "orange" });
            return;
        }
        frm.add_child("options", {
            field_key: fk,
            category: cat,
            value: val,
            enabled: 1,
        });
        frm.refresh_field("options");
        frm.dirty();
        _render_metadata_quick_editor(frm);
        _render_naming_builder(frm);
    });

    wrapper.find(".cm-remove").on("click", function (ev) {
        ev.preventDefault();
        const rowName = $(this).data("name");
        const idx = (frm.doc.options || []).findIndex((r) => r.name === rowName);
        if (idx >= 0) {
            frm.get_field("options").grid.grid_rows[idx].remove();
        }
        frm.dirty();
        _render_metadata_quick_editor(frm);
        _render_naming_builder(frm);
    });
}
