"""Data access for the categories table."""
from utils.db import query_all, query_one


def get_all():
    return query_all(
        "SELECT category_id, category_name, slug, icon, description "
        "FROM categories ORDER BY sort_order, category_name"
    )


def get_all_with_counts():
    """Categories plus the number of currently browsable listings in each."""
    return query_all(
        "SELECT c.category_id, c.category_name, c.slug, c.icon, c.description, "
        "       COUNT(r.resource_id) AS listing_count "
        "FROM categories c "
        "LEFT JOIN resources r ON r.category_id = c.category_id "
        "     AND r.is_active = 1 AND r.availability_status = 'available' "
        "GROUP BY c.category_id, c.category_name, c.slug, c.icon, c.description, c.sort_order "
        "ORDER BY c.sort_order, c.category_name"
    )


def get_by_id(category_id):
    return query_one(
        "SELECT category_id, category_name, slug, icon, description "
        "FROM categories WHERE category_id = %s",
        (category_id,),
    )
