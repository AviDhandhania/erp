"""Read-only clothing catalogue built from native ERPNext records."""

from collections import defaultdict
from datetime import date

import frappe
from frappe.utils import cint, flt, getdate, nowdate

from sales_erp.roles import ROLE_BUSINESS_ADMIN, ROLE_SALES_MANAGER, ROLE_SALESPERSON
from sales_erp.security import assigned_documents, require_role

CATALOGUE_ROLES = {ROLE_SALESPERSON, ROLE_SALES_MANAGER, ROLE_BUSINESS_ADMIN}
PAGE_SIZE = 12
MAX_PAGE_SIZE = 24
MAX_SEARCH_LENGTH = 80
METADATA_FIELDS = {
    "category": "custom_clothing_category",
    "product_type": "custom_clothing_product_type",
    "fit": "custom_clothing_fit",
    "pattern": "custom_clothing_pattern",
}


def _dynamic_metadata_fields():
    """Return active Clothing Metadata fields configured in Clothing Metadata Settings."""
    meta = frappe.get_meta("Item")
    raw_map = None
    try:
        from clothing_metadata.taxonomy import get_dynamic_metadata_field_map

        raw_map = get_dynamic_metadata_field_map()
    except Exception:
        raw_map = None

    if not raw_map:
        raw_map = {
            "Category": "custom_clothing_category",
            "Product Type": "custom_clothing_product_type",
            "Fit": "custom_clothing_fit",
            "Pattern": "custom_clothing_pattern",
        }

    fields = []
    seen = set()
    for label, fieldname in raw_map.items():
        if not fieldname or fieldname in seen or not meta.has_field(fieldname):
            continue
        seen.add(fieldname)
        key = fieldname.removeprefix("custom_clothing_")
        fields.append({"key": key, "label": label, "fieldname": fieldname})
    return fields


def _clean(value, limit=MAX_SEARCH_LENGTH):
    return (value or "").strip()[:limit]


def _selling_price_list(requested=None):
    default_price_list = frappe.db.get_single_value(
        "Selling Settings", "selling_price_list"
    )
    requested = _clean(requested, 140)
    if requested and requested != default_price_list:
        frappe.throw(
            frappe._("You cannot access that selling price list."),
            frappe.PermissionError,
        )
    price_list = default_price_list
    if not price_list:
        frappe.throw(frappe._("Configure a default Selling Price List first."))
    enabled = frappe.db.get_value(
        "Price List", price_list, ["enabled", "selling", "currency"], as_dict=True
    )
    if not enabled or not enabled.enabled or not enabled.selling:
        frappe.throw(frappe._("The selected selling price list is unavailable."))
    return price_list, enabled.currency


def _active_prices(item_uoms, price_list):
    if not item_uoms:
        return {}
    current_date = nowdate()
    rows = frappe.get_all(
        "Item Price",
        filters={
            "item_code": ["in", list(item_uoms)],
            "price_list": price_list,
            "selling": 1,
        },
        fields=[
            "item_code",
            "uom",
            "price_list_rate",
            "currency",
            "valid_from",
            "valid_upto",
            "customer",
            "supplier",
            "batch_no",
        ],
        order_by="valid_from desc, modified desc",
    )
    prices = {}
    today_value = date.fromisoformat(current_date)
    for row in rows:
        if row.customer or row.supplier or row.batch_no:
            continue
        if row.uom and row.uom != item_uoms[row.item_code]:
            continue
        if row.valid_from and getdate(row.valid_from) > today_value:
            continue
        if row.valid_upto and getdate(row.valid_upto) < today_value:
            continue
        prices.setdefault(
            row.item_code,
            {"rate": flt(row.price_list_rate), "currency": row.currency},
        )
    return prices


def _stock(item_codes):
    """Return aggregate on-hand stock, respecting configured Warehouse User Permissions."""
    if not item_codes:
        return {}
    filters = {"item_code": ["in", item_codes]}
    permitted_warehouses = assigned_documents("Warehouse")
    if permitted_warehouses:
        filters["warehouse"] = ["in", permitted_warehouses]
    rows = frappe.get_all(
        "Bin",
        filters=filters,
        fields=["item_code", {"SUM": "actual_qty", "as": "actual_qty"}],
        group_by="item_code",
    )
    return {row.item_code: flt(row.actual_qty) for row in rows}


def _variant_attributes(item_codes):
    if not item_codes:
        return {}
    rows = frappe.get_all(
        "Item Variant Attribute",
        filters={"parent": ["in", item_codes], "parenttype": "Item"},
        fields=["parent", "attribute", "attribute_value", "idx"],
        order_by="parent asc, idx asc",
    )
    values = defaultdict(list)
    for row in rows:
        values[row.parent].append(
            {"attribute": row.attribute, "value": row.attribute_value}
        )
    return values


def _product_images(item_codes):
    """Return gallery rows only for already permission-filtered Item templates."""
    images = defaultdict(list)
    if not item_codes:
        return images
    rows = frappe.get_all(
        "Clothing Product Image",
        filters={
            "parent": ["in", item_codes],
            "parenttype": "Item",
            "parentfield": "custom_clothing_product_images",
        },
        fields=["parent", "image", "caption", "idx"],
        order_by="parent asc, idx asc",
    )
    seen = defaultdict(set)
    for row in rows:
        if row.image:
            img_url = row.image.replace("/assets/clothing_erp/", "/assets/sales_erp/")
            if img_url in seen[row.parent]:
                continue
            seen[row.parent].add(img_url)
            images[row.parent].append(
                {"image": img_url, "caption": row.caption or ""}
            )
    return images


def _clothing_item_groups():
    """Return all Item Group names under Clothing Metadata Settings -> clothing_root_item_group."""
    root = "Apparel"
    if frappe.db.exists("DocType", "Clothing Metadata Settings"):
        val = (
            frappe.db.get_single_value("Clothing Metadata Settings", "clothing_root_item_group")
            or ""
        ).strip()
        if val:
            root = val
    bounds = frappe.db.get_value("Item Group", root, ["lft", "rgt"], as_dict=True)
    if not bounds:
        return None
    return frappe.db.sql(
        "SELECT name FROM `tabItem Group` WHERE lft >= %s AND rgt <= %s",
        (bounds.lft, bounds.rgt),
        pluck=True,
    )


def _templates(
    search=None,
    item_group=None,
    brand=None,
    metadata=None,
    start=0,
    page_size=PAGE_SIZE,
):
    filters = {"disabled": 0, "has_variants": 1, "is_sales_item": 1}
    allowed_groups = _clothing_item_groups()
    if item_group:
        if allowed_groups is not None and item_group not in allowed_groups:
            return []
        filters["item_group"] = item_group
    elif allowed_groups:
        filters["item_group"] = ["in", allowed_groups]
    if brand:
        filters["brand"] = brand
    field_map = {m["key"]: m["fieldname"] for m in _dynamic_metadata_fields()}
    for key, val in (metadata or {}).items():
        if not val:
            continue
        fieldname = field_map.get(key) or (key if meta.has_field(key) else None)
        if fieldname:
            filters[fieldname] = val
    kwargs = {}
    meta = frappe.get_meta("Item")
    if search:
        pattern = f"%{search}%"
        or_filters = {
            "name": ["like", pattern],
            "item_name": ["like", pattern],
        }
        if meta.has_field("custom_article_number"):
            or_filters["custom_article_number"] = ["like", pattern]
        kwargs["or_filters"] = or_filters

    fields = [
        "name",
        "item_name",
        "item_group",
        "brand",
        "description",
        "image",
        "stock_uom",
    ]
    for m in _dynamic_metadata_fields():
        if m["fieldname"] not in fields:
            fields.append(m["fieldname"])
    if meta.has_field("custom_article_number") and "custom_article_number" not in fields:
        fields.append("custom_article_number")

    return frappe.get_list(
        "Item",
        filters=filters,
        fields=fields,
        order_by="item_name asc, name asc",
        start=start,
        limit=page_size + 1,
        **kwargs,
    )


@frappe.whitelist()
def get_catalogue(
    search=None,
    item_group=None,
    brand=None,
    metadata_filters=None,
    category=None,
    product_type=None,
    fit=None,
    pattern=None,
    customer=None,
    page=1,
    page_size=PAGE_SIZE,
    price_list=None,
):
    """Return a paginated, matrix-ready view of ERPNext item variants."""
    require_role(CATALOGUE_ROLES)
    search = _clean(search)
    item_group = _clean(item_group, 140)
    brand = _clean(brand, 140)
    parsed_meta = frappe.parse_json(metadata_filters) if isinstance(metadata_filters, str) else (metadata_filters or {})
    if not isinstance(parsed_meta, dict):
        parsed_meta = {}
    metadata = {
        _clean(k, 80): _clean(v, 140)
        for k, v in parsed_meta.items()
        if _clean(v, 140)
    }
    for k, v in {
        "category": category,
        "product_type": product_type,
        "fit": fit,
        "pattern": pattern,
    }.items():
        cleaned = _clean(v, 140)
        if cleaned and k not in metadata:
            metadata[k] = cleaned
    page = max(cint(page), 1)
    page_size = min(max(cint(page_size), 1), MAX_PAGE_SIZE)
    if customer:
        if price_list:
            frappe.throw(
                frappe._("The retailer's configured Price List is used automatically."),
                frappe.PermissionError,
            )
        selected_price_list, default_currency = None, None
    else:
        selected_price_list, default_currency = _selling_price_list(price_list)

    template_rows = _templates(
        search, item_group, brand, metadata, (page - 1) * page_size, page_size
    )
    has_more = len(template_rows) > page_size
    template_rows = template_rows[:page_size]
    template_names = [row.name for row in template_rows]
    galleries = _product_images(template_names)
    variants = (
        frappe.get_list(
            "Item",
            filters={
                "disabled": 0,
                "is_sales_item": 1,
                "variant_of": ["in", template_names],
            },
            fields=["name", "item_name", "variant_of", "image", "stock_uom"],
            order_by="variant_of asc, name asc",
            limit=500,
        )
        if template_names
        else []
    )
    variant_codes = [row.name for row in variants]
    attributes = _variant_attributes(variant_codes)
    prices = (
        _active_prices(
            {row.name: row.stock_uom for row in variants}, selected_price_list
        )
        if selected_price_list
        else {}
    )
    stock = _stock(variant_codes)
    customer_prices = {}
    if customer:
        from sales_erp.pricing import get_customer_prices

        customer_prices, customer_price_list, customer_currency = get_customer_prices(
            _clean(customer, 140), variant_codes
        )
        selected_price_list = customer_price_list or selected_price_list
        default_currency = customer_currency or default_currency
    grouped = defaultdict(list)
    for variant in variants:
        price = customer_prices.get(variant.name) or prices.get(variant.name)
        grouped[variant.variant_of].append(
            {
                "item_code": variant.name,
                "item_name": variant.item_name,
                "image": variant.image,
                "uom": variant.stock_uom,
                "attributes": attributes.get(variant.name, []),
                "price": price["rate"] if price else None,
                "currency": price["currency"] if price else default_currency,
                "actual_qty": stock.get(variant.name, 0),
                "available": stock.get(variant.name, 0) > 0,
            }
        )

    dyn_fields = _dynamic_metadata_fields()
    products = []
    for template in template_rows:
        images = galleries.get(template.name, [])
        meta_chips = [
            {"key": m["key"], "label": m["label"], "value": template.get(m["fieldname"])}
            for m in dyn_fields
            if template.get(m["fieldname"])
        ]
        products.append(
            {
                "item_code": template.name,
                "item_name": template.item_name,
                "item_group": template.item_group,
                "brand": template.brand,
                "style_code": template.get("custom_article_number"),
                "category": template.get("custom_clothing_category"),
                "product_type": template.get("custom_clothing_product_type"),
                "fit": template.get("custom_clothing_fit"),
                "pattern": template.get("custom_clothing_pattern"),
                "metadata": meta_chips,
                "description": template.description,
                "image": images[0]["image"] if images else None,
                "images": images,
                "uom": template.stock_uom,
                "variants": grouped.get(template.name, []),
            }
        )
    return {
        "products": products,
        "pagination": {"page": page, "page_size": page_size, "has_more": has_more},
        "price_list": selected_price_list,
        "currency": default_currency,
        "customer": customer or None,
    }


@frappe.whitelist()
def get_catalogue_filters():
    require_role(CATALOGUE_ROLES)
    allowed_groups = _clothing_item_groups()
    item_filters = {"disabled": 0, "has_variants": 1, "is_sales_item": 1}
    if allowed_groups:
        item_filters["item_group"] = ["in", allowed_groups]
    metadata = {}
    metadata_fields_list = []
    for m in _dynamic_metadata_fields():
        fieldname = m["fieldname"]
        rows = frappe.get_list(
            "Item",
            filters=item_filters,
            fields=[fieldname],
            group_by=fieldname,
            order_by=f"{fieldname} asc",
            limit=500,
        )
        vals = [row.get(fieldname) for row in rows if row.get(fieldname)]
        metadata[m["key"]] = vals
        metadata_fields_list.append(
            {
                "key": m["key"],
                "label": m["label"],
                "fieldname": fieldname,
                "values": vals,
            }
        )
    if frappe.has_permission("Customer", "read"):
        retailers = frappe.get_list(
            "Customer",
            filters={"disabled": 0},
            fields=["name", "customer_name", "customer_group", "territory", "mobile_no", "email_id", "primary_address"],
            order_by="customer_name asc",
            limit=500,
        )
    else:
        from sales_erp.security import get_salesperson_customer_conditions
        cond = get_salesperson_customer_conditions() or "1=1"
        retailers = frappe.db.sql(
            f"""
            SELECT name, customer_name, customer_group, territory, mobile_no, email_id, primary_address
            FROM `tabCustomer`
            WHERE disabled = 0 AND ({cond})
            ORDER BY customer_name ASC
            LIMIT 500
            """,
            as_dict=True,
        )
    missing_addr_names = [r["name"] for r in retailers if not r.get("primary_address")]
    if missing_addr_names:
        links = frappe.get_all(
            "Dynamic Link",
            filters={
                "link_doctype": "Customer",
                "link_name": ["in", missing_addr_names],
                "parenttype": "Address",
            },
            fields=["link_name", "parent"],
            order_by="creation desc",
        )
        addr_map = {}
        for l in links:
            addr_map.setdefault(l.link_name, l.parent)
        if addr_map:
            addrs = frappe.get_all(
                "Address",
                filters={"name": ["in", list(set(addr_map.values()))]},
                fields=["name", "address_line1", "city", "state", "pincode", "country"],
            )
            addr_by_name = {a["name"]: a for a in addrs}
            for r in retailers:
                if not r.get("primary_address") and r["name"] in addr_map:
                    a = addr_by_name.get(addr_map[r["name"]])
                    if a:
                        r["primary_address"] = ", ".join(
                            p for p in [a.get("address_line1"), a.get("city"), a.get("state"), a.get("pincode"), a.get("country")] if p
                        )
    missing_contact_names = [
        r["name"] for r in retailers if not r.get("mobile_no") or not r.get("email_id")
    ]
    if missing_contact_names:
        contact_links = frappe.get_all(
            "Dynamic Link",
            filters={
                "link_doctype": "Customer",
                "link_name": ["in", missing_contact_names],
                "parenttype": "Contact",
            },
            fields=["link_name", "parent"],
            order_by="creation desc",
        )
        contact_map = {}
        for l in contact_links:
            contact_map.setdefault(l.link_name, l.parent)
        if contact_map:
            contacts = frappe.get_all(
                "Contact",
                filters={"name": ["in", list(set(contact_map.values()))]},
                fields=["name", "mobile_no", "phone", "email_id"],
            )
            contact_by_name = {c["name"]: c for c in contacts}
            for r in retailers:
                c = contact_by_name.get(contact_map.get(r["name"]))
                if not c:
                    continue
                if not r.get("mobile_no"):
                    r["mobile_no"] = c.get("mobile_no") or c.get("phone")
                if not r.get("email_id"):
                    r["email_id"] = c.get("email_id")

    territories = sorted(
        {
            t
            for t in (
                frappe.get_all("Territory", filters={"is_group": 0}, pluck="name", limit=500)
                + [r.get("territory") for r in retailers if r.get("territory")]
            )
            if t
        }
    )
    customer_groups = sorted(
        {
            g
            for g in (
                frappe.get_all("Customer Group", filters={"is_group": 0}, pluck="name", limit=500)
                + [r.get("customer_group") for r in retailers if r.get("customer_group")]
            )
            if g
        }
    )

    ig_filters = {"is_group": 0}
    if allowed_groups:
        ig_filters["name"] = ["in", allowed_groups]
    return {
        "item_groups": frappe.get_list(
            "Item Group",
            filters=ig_filters,
            pluck="name",
            order_by="name asc",
            limit=500,
        ),
        "brands": frappe.get_list(
            "Brand", pluck="name", order_by="name asc", limit=500
        ),
        "retailers": retailers,
        "territories": territories,
        "customer_groups": customer_groups,
        "metadata_fields": metadata_fields_list,
        **metadata,
    }
