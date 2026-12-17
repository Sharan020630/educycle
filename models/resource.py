"""Data access for the resources table.

All values are passed as query parameters. The only SQL fragments built
dynamically are chosen from fixed allow-lists (SORT_ORDERS, filter columns).
"""
from utils.db import execute, query_all, query_one, query_scalar

OWNER_REMOVED_REASON = "Removed by owner"

# Columns used by resource cards across the site
CARD_COLUMNS = (
    "r.resource_id, r.title, r.description, r.image_path, r.resource_condition, "
    "r.transaction_type, r.price, r.availability_status, r.pickup_location, r.created_at, "
    "c.category_name, c.slug AS category_slug, c.icon AS category_icon, "
    "u.user_id AS owner_id, u.full_name AS owner_name, u.college_name AS owner_college"
)

EDITABLE_FIELDS = (
    "category_id", "title", "description", "resource_condition", "transaction_type", "price",
    "borrowing_duration", "expected_return_date", "exchange_requirement", "exchange_details",
    "donation_availability", "collection_details", "pickup_location", "contact_preference",
)

SORT_ORDERS = {
    "newest": "r.created_at DESC, r.resource_id DESC",
    "oldest": "r.created_at ASC, r.resource_id ASC",
    "price_low": "r.price IS NULL, r.price ASC, r.created_at DESC",
    "price_high": "r.price IS NULL, r.price DESC, r.created_at DESC",
    "title": "r.title ASC, r.resource_id ASC",
}

_BROWSABLE = "r.is_active = 1 AND u.account_status = 'active'"


def get_recent_available(limit=8):
    """Newest active, available listings (home page)."""
    return query_all(
        f"SELECT {CARD_COLUMNS} "
        "FROM resources r "
        "JOIN categories c ON c.category_id = r.category_id "
        "JOIN users u ON u.user_id = r.owner_id "
        f"WHERE {_BROWSABLE} AND r.availability_status = 'available' "
        "ORDER BY r.created_at DESC, r.resource_id DESC "
        "LIMIT %s",
        (int(limit),),
    )


def _like_pattern(term):
    """Escape LIKE wildcards so user text is matched literally."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search(filters, page, per_page):
    """Search browsable listings. `filters` must already be validated.

    filters keys: terms (list[str]), search_in ('all'|'title'), category_id, transaction_type,
    resource_condition, availability ('available'|'reserved'|'lent'|'unavailable'|'any'), sort.
    Returns (rows, total_count).
    """
    where = [_BROWSABLE]
    params = []

    for term in filters.get("terms", []):
        pattern = _like_pattern(term)
        if filters.get("search_in") == "title":
            where.append("r.title LIKE %s")
            params.append(pattern)
        else:
            where.append("(r.title LIKE %s OR r.description LIKE %s OR c.category_name LIKE %s)")
            params.extend([pattern, pattern, pattern])

    for column, key in (("r.category_id", "category_id"),
                        ("r.transaction_type", "transaction_type"),
                        ("r.resource_condition", "resource_condition")):
        if filters.get(key) is not None:
            where.append(f"{column} = %s")
            params.append(filters[key])

    availability = filters.get("availability", "available")
    if availability != "any":
        where.append("r.availability_status = %s")
        params.append(availability)

    base = ("FROM resources r "
            "JOIN categories c ON c.category_id = r.category_id "
            "JOIN users u ON u.user_id = r.owner_id "
            "WHERE " + " AND ".join(where))
    total = query_scalar(f"SELECT COUNT(*) {base}", tuple(params))

    order_by = SORT_ORDERS.get(filters.get("sort"), SORT_ORDERS["newest"])
    offset = (page - 1) * per_page
    rows = query_all(
        f"SELECT {CARD_COLUMNS} {base} ORDER BY {order_by} LIMIT %s OFFSET %s",
        tuple(params) + (int(per_page), int(offset)),
    )
    return rows, int(total or 0)


def get_by_id(resource_id):
    """Raw resource row (any state)."""
    return query_one("SELECT * FROM resources WHERE resource_id = %s", (resource_id,))


def get_detail(resource_id):
    """Resource with category and public owner information (any state; caller checks visibility)."""
    return query_one(
        "SELECT r.*, c.category_name, c.slug AS category_slug, c.icon AS category_icon, "
        "       u.full_name AS owner_name, u.college_name AS owner_college, "
        "       u.department AS owner_department, u.account_status AS owner_status, "
        "       u.created_at AS owner_since "
        "FROM resources r "
        "JOIN categories c ON c.category_id = r.category_id "
        "JOIN users u ON u.user_id = r.owner_id "
        "WHERE r.resource_id = %s",
        (resource_id,),
    )


def list_by_owner(owner_id):
    """Owner's listings, excluding ones the owner removed (soft-deleted)."""
    return query_all(
        "SELECT r.resource_id, r.title, r.image_path, r.transaction_type, r.price, "
        "       r.availability_status, r.is_active, r.deactivated_reason, r.created_at, r.updated_at, "
        "       c.category_name, c.icon AS category_icon, "
        "       (SELECT COUNT(*) FROM requests q WHERE q.resource_id = r.resource_id "
        "         AND q.request_status = 'pending') AS pending_requests "
        "FROM resources r JOIN categories c ON c.category_id = r.category_id "
        "WHERE r.owner_id = %s "
        "  AND NOT (r.is_active = 0 AND r.deactivated_reason <=> %s) "
        "ORDER BY r.created_at DESC, r.resource_id DESC",
        (owner_id, OWNER_REMOVED_REASON),
    )


def create(owner_id, data, image_path):
    columns = ("owner_id",) + EDITABLE_FIELDS + ("availability_status", "image_path")
    values = (owner_id,) + tuple(data[f] for f in EDITABLE_FIELDS) + (data["availability_status"], image_path)
    placeholders = ", ".join(["%s"] * len(columns))
    resource_id, _ = execute(
        f"INSERT INTO resources ({', '.join(columns)}) VALUES ({placeholders})", values
    )
    return resource_id


def update(resource_id, owner_id, data, image_path, availability_status):
    """Update a listing. owner_id in the WHERE clause is a second ownership guard."""
    assignments = ", ".join(f"{f} = %s" for f in EDITABLE_FIELDS)
    params = tuple(data[f] for f in EDITABLE_FIELDS) + (image_path, availability_status, resource_id, owner_id)
    _, rowcount = execute(
        f"UPDATE resources SET {assignments}, image_path = %s, availability_status = %s "
        "WHERE resource_id = %s AND owner_id = %s",
        params,
    )
    return rowcount


def hard_delete(resource_id, owner_id):
    _, rowcount = execute("DELETE FROM resources WHERE resource_id = %s AND owner_id = %s",
                          (resource_id, owner_id))
    return rowcount


def soft_delete(resource_id, owner_id):
    _, rowcount = execute(
        "UPDATE resources SET is_active = 0, deactivated_reason = %s "
        "WHERE resource_id = %s AND owner_id = %s",
        (OWNER_REMOVED_REASON, resource_id, owner_id),
    )
    return rowcount


def count_requests(resource_id, statuses=None):
    if statuses:
        placeholders = ", ".join(["%s"] * len(statuses))
        return query_scalar(
            f"SELECT COUNT(*) FROM requests WHERE resource_id = %s AND request_status IN ({placeholders})",
            (resource_id, *statuses),
        )
    return query_scalar("SELECT COUNT(*) FROM requests WHERE resource_id = %s", (resource_id,))


def count_transactions(resource_id):
    return query_scalar("SELECT COUNT(*) FROM transactions WHERE resource_id = %s", (resource_id,))
