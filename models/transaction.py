"""Data access for transactions and transaction_status_history.

Functions taking `cur` run inside a caller-managed MySQL transaction.
"""
from utils.db import query_all, query_one

ACTIVE_STATUSES = ("in_progress", "return_pending")

_LIST_COLUMNS = (
    "t.transaction_id, t.request_id, t.resource_id, t.requester_id, t.owner_id, t.transaction_type, "
    "t.transaction_status, t.agreed_price, t.expected_return_date, t.requester_confirmed_at, "
    "t.owner_confirmed_at, t.return_marked_at, t.completed_at, t.cancelled_at, t.created_at, t.updated_at, "
    "r.title AS resource_title, r.image_path AS resource_image, c.icon AS category_icon, "
    "CASE WHEN t.owner_id = %s THEN rq.full_name ELSE ow.full_name END AS other_name, "
    "CASE WHEN t.owner_id = %s THEN 'owner' ELSE 'requester' END AS my_role"
)


# ------------------------------------------------------------------ reads
def get_detail(transaction_id):
    """Everything the details page needs (caller checks that the viewer is a party)."""
    return query_one(
        "SELECT t.*, r.title AS resource_title, r.image_path AS resource_image, r.pickup_location, "
        "       r.availability_status AS resource_availability, c.icon AS category_icon, "
        "       q.message AS request_message, q.offered_resource_description, q.requested_return_date, "
        "       q.request_status, "
        "       ow.full_name AS owner_name, ow.email AS owner_email, ow.phone AS owner_phone, "
        "       ow.department AS owner_department, ow.college_name AS owner_college, "
        "       rq.full_name AS requester_name, rq.email AS requester_email, rq.phone AS requester_phone, "
        "       rq.department AS requester_department, rq.college_name AS requester_college "
        "FROM transactions t "
        "JOIN resources r ON r.resource_id = t.resource_id "
        "JOIN categories c ON c.category_id = r.category_id "
        "JOIN requests q ON q.request_id = t.request_id "
        "JOIN users ow ON ow.user_id = t.owner_id "
        "JOIN users rq ON rq.user_id = t.requester_id "
        "WHERE t.transaction_id = %s",
        (transaction_id,),
    )


def list_for_user(user_id, status=None):
    params = [user_id, user_id, user_id, user_id]
    status_sql = ""
    if status == "active":
        status_sql = "AND t.transaction_status IN ('in_progress', 'return_pending') "
    elif status in ("completed", "cancelled"):
        status_sql = "AND t.transaction_status = %s "
        params.append(status)
    return query_all(
        f"SELECT {_LIST_COLUMNS} "
        "FROM transactions t "
        "JOIN resources r ON r.resource_id = t.resource_id "
        "JOIN categories c ON c.category_id = r.category_id "
        "JOIN users ow ON ow.user_id = t.owner_id "
        "JOIN users rq ON rq.user_id = t.requester_id "
        "WHERE (t.owner_id = %s OR t.requester_id = %s) "
        f"{status_sql}"
        "ORDER BY FIELD(t.transaction_status, 'return_pending', 'in_progress') DESC, "
        "         t.updated_at DESC, t.transaction_id DESC",
        tuple(params),
    )


def counts_for_user(user_id):
    row = query_one(
        "SELECT SUM(transaction_status IN ('in_progress', 'return_pending')) AS active, "
        "       SUM(transaction_status = 'completed') AS completed, "
        "       SUM(transaction_status = 'cancelled') AS cancelled "
        "FROM transactions WHERE owner_id = %s OR requester_id = %s",
        (user_id, user_id),
    )
    return {key: int(value or 0) for key, value in row.items()}


def history(transaction_id):
    return query_all(
        "SELECT h.old_status, h.new_status, h.action, h.note, h.created_at, u.full_name AS changed_by_name "
        "FROM transaction_status_history h LEFT JOIN users u ON u.user_id = h.changed_by "
        "WHERE h.transaction_id = %s ORDER BY h.created_at, h.history_id",
        (transaction_id,),
    )


def accepted_requests_without_transaction(user_id):
    """Accepted requests involving the user that have no transaction yet (accepted before Phase 5)."""
    return query_all(
        "SELECT q.request_id FROM requests q "
        "LEFT JOIN transactions t ON t.request_id = q.request_id "
        "WHERE q.request_status = 'accepted' AND t.transaction_id IS NULL "
        "  AND (q.owner_id = %s OR q.requester_id = %s)",
        (user_id, user_id),
    )


# ------------------------------------------------- transactional writes
def lock(cur, transaction_id):
    cur.execute("SELECT * FROM transactions WHERE transaction_id = %s FOR UPDATE", (transaction_id,))
    return cur.fetchone()


def exists_for_request(cur, request_id):
    cur.execute("SELECT transaction_id FROM transactions WHERE request_id = %s", (request_id,))
    row = cur.fetchone()
    return row["transaction_id"] if row else None


def insert(cur, request, resource):
    cur.execute(
        "INSERT INTO transactions (request_id, resource_id, requester_id, owner_id, transaction_type, "
        "                          transaction_status, agreed_price, expected_return_date) "
        "VALUES (%s, %s, %s, %s, %s, 'in_progress', %s, %s)",
        (
            request["request_id"], request["resource_id"], request["requester_id"], request["owner_id"],
            request["request_type"],
            resource.get("price") if request["request_type"] == "sell" else None,
            request.get("requested_return_date") if request["request_type"] == "borrow" else None,
        ),
    )
    return cur.lastrowid


def update(cur, transaction_id, **fields):
    """Update named columns; column names come only from this module's callers (fixed set)."""
    allowed = {"transaction_status", "requester_confirmed_at", "owner_confirmed_at", "return_marked_at",
               "completed_at", "cancelled_at", "cancelled_by"}
    if not fields or set(fields) - allowed:
        raise ValueError("invalid transaction fields")
    assignments = ", ".join(f"{name} = %s" for name in fields)
    cur.execute(f"UPDATE transactions SET {assignments} WHERE transaction_id = %s",
                (*fields.values(), transaction_id))


def add_history(cur, transaction_id, old_status, new_status, action, changed_by, note=None):
    cur.execute(
        "INSERT INTO transaction_status_history (transaction_id, old_status, new_status, action, changed_by, note) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (transaction_id, old_status, new_status, action, changed_by, note),
    )
