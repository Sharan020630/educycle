"""Data access for requests and request_status_history.

Functions that take `cur` run inside a caller-managed transaction
(utils.db.transaction) so that locking and multi-row updates are atomic.
"""
from utils.db import query_all, query_one

ACTIVE_STATUSES = ("pending", "accepted")

_LIST_COLUMNS = (
    "q.request_id, q.resource_id, q.requester_id, q.owner_id, q.request_type, q.message, "
    "q.offered_resource_description, q.requested_return_date, q.request_status, q.created_at, q.updated_at, "
    "r.title AS resource_title, r.image_path AS resource_image, r.price AS resource_price, "
    "r.availability_status AS resource_availability, r.is_active AS resource_active, "
    "r.pickup_location, r.borrowing_duration, c.icon AS category_icon"
)


# ------------------------------------------------------------------ reads
def get_by_id(request_id):
    return query_one("SELECT * FROM requests WHERE request_id = %s", (request_id,))


def get_active_for(resource_id, requester_id):
    """The requester's pending/accepted request for a resource, if any."""
    return query_one(
        "SELECT request_id, request_status, created_at FROM requests "
        "WHERE resource_id = %s AND requester_id = %s AND request_status IN ('pending', 'accepted') "
        "ORDER BY request_id DESC LIMIT 1",
        (resource_id, requester_id),
    )


def list_outgoing(requester_id, status=None):
    """Requests the student has sent, with the owner's public details."""
    params = [requester_id]
    status_sql = ""
    if status:
        status_sql = "AND q.request_status = %s "
        params.append(status)
    return query_all(
        f"SELECT {_LIST_COLUMNS}, "
        "       o.full_name AS owner_name, o.college_name AS owner_college, o.department AS owner_department, "
        "       o.email AS owner_email, o.phone AS owner_phone, r.contact_preference "
        "FROM requests q "
        "JOIN resources r ON r.resource_id = q.resource_id "
        "JOIN categories c ON c.category_id = r.category_id "
        "JOIN users o ON o.user_id = q.owner_id "
        f"WHERE q.requester_id = %s {status_sql}"
        "ORDER BY FIELD(q.request_status, 'accepted', 'pending') DESC, q.created_at DESC, q.request_id DESC",
        tuple(params),
    )


def list_incoming(owner_id, status=None):
    """Requests received for the owner's listings, with the requester's details."""
    params = [owner_id]
    status_sql = ""
    if status:
        status_sql = "AND q.request_status = %s "
        params.append(status)
    return query_all(
        f"SELECT {_LIST_COLUMNS}, "
        "       u.full_name AS requester_name, u.college_name AS requester_college, "
        "       u.department AS requester_department, u.semester AS requester_semester, "
        "       u.email AS requester_email, u.phone AS requester_phone, "
        "       u.account_status AS requester_status "
        "FROM requests q "
        "JOIN resources r ON r.resource_id = q.resource_id "
        "JOIN categories c ON c.category_id = r.category_id "
        "JOIN users u ON u.user_id = q.requester_id "
        f"WHERE q.owner_id = %s {status_sql}"
        "ORDER BY FIELD(q.request_status, 'accepted', 'pending') DESC, q.created_at DESC, q.request_id DESC",
        tuple(params),
    )


def status_counts(column, user_id):
    """{status: count} for requests where `column` (requester_id/owner_id) is the user."""
    if column not in ("requester_id", "owner_id"):
        raise ValueError("invalid column")
    rows = query_all(
        f"SELECT request_status, COUNT(*) AS n FROM requests WHERE {column} = %s GROUP BY request_status",
        (user_id,),
    )
    return {row["request_status"]: int(row["n"]) for row in rows}


def history_for(request_ids):
    """{request_id: [history rows oldest first]} for the given requests."""
    if not request_ids:
        return {}
    placeholders = ", ".join(["%s"] * len(request_ids))
    rows = query_all(
        "SELECT h.request_id, h.old_status, h.new_status, h.note, h.created_at, u.full_name AS changed_by_name "
        "FROM request_status_history h LEFT JOIN users u ON u.user_id = h.changed_by "
        f"WHERE h.request_id IN ({placeholders}) ORDER BY h.created_at, h.history_id",
        tuple(request_ids),
    )
    grouped = {}
    for row in rows:
        grouped.setdefault(row["request_id"], []).append(row)
    return grouped


# ------------------------------------------------- transactional writes
def lock_resource(cur, resource_id):
    cur.execute(
        "SELECT r.resource_id, r.owner_id, r.transaction_type, r.availability_status, r.is_active, "
        "       r.borrowing_duration, r.expected_return_date, r.title, r.price, u.account_status AS owner_status "
        "FROM resources r JOIN users u ON u.user_id = r.owner_id "
        "WHERE r.resource_id = %s FOR UPDATE OF r",  # lock the listing only, not the owner's user row
        (resource_id,),
    )
    return cur.fetchone()


def lock_request(cur, request_id):
    cur.execute("SELECT * FROM requests WHERE request_id = %s FOR UPDATE", (request_id,))
    return cur.fetchone()


def has_active(cur, resource_id, requester_id):
    cur.execute(
        "SELECT COUNT(*) AS n FROM requests WHERE resource_id = %s AND requester_id = %s "
        "AND request_status IN ('pending', 'accepted')",
        (resource_id, requester_id),
    )
    return cur.fetchone()["n"] > 0


def insert(cur, resource_id, requester_id, owner_id, request_type, message, offered, return_date):
    cur.execute(
        "INSERT INTO requests (resource_id, requester_id, owner_id, request_type, message, "
        "                      offered_resource_description, requested_return_date) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (resource_id, requester_id, owner_id, request_type, message, offered, return_date),
    )
    return cur.lastrowid


def set_status(cur, request_id, new_status):
    cur.execute("UPDATE requests SET request_status = %s WHERE request_id = %s", (new_status, request_id))


def add_history(cur, request_id, old_status, new_status, changed_by, note=None):
    cur.execute(
        "INSERT INTO request_status_history (request_id, old_status, new_status, changed_by, note) "
        "VALUES (%s, %s, %s, %s, %s)",
        (request_id, old_status, new_status, changed_by, note),
    )


def set_resource_availability(cur, resource_id, availability):
    cur.execute("UPDATE resources SET availability_status = %s WHERE resource_id = %s",
                (availability, resource_id))
