"""Student dashboard figures and recent activity, computed from the student's own rows."""
from flask import url_for

from models import resource as resource_model
from utils.db import query_all, query_one

ACTIVITY_LIMIT = 10


def get_stats(user_id):
    row = query_one(
        "SELECT "
        " (SELECT COUNT(*) FROM resources WHERE owner_id = %s "
        "     AND NOT (is_active = 0 AND deactivated_reason <=> %s)) AS listings_total, "
        " (SELECT COUNT(*) FROM resources WHERE owner_id = %s AND is_active = 1 "
        "     AND availability_status = 'available') AS listings_available, "
        " (SELECT COUNT(*) FROM requests WHERE owner_id = %s AND request_status = 'pending') AS incoming_pending, "
        " (SELECT COUNT(*) FROM requests WHERE requester_id = %s AND request_status = 'pending') AS outgoing_pending, "
        " (SELECT COUNT(*) FROM transactions WHERE (owner_id = %s OR requester_id = %s) "
        "     AND transaction_status IN ('in_progress', 'return_pending')) AS transactions_active, "
        " (SELECT COUNT(*) FROM transactions WHERE (owner_id = %s OR requester_id = %s) "
        "     AND transaction_status = 'completed') AS transactions_completed",
        (user_id, resource_model.OWNER_REMOVED_REASON, user_id, user_id, user_id, user_id, user_id, user_id, user_id),
    )
    return {key: int(value or 0) for key, value in row.items()}


def get_recent_activity(user_id, limit=ACTIVITY_LIMIT):
    """Latest events on the student's listings, requests and transactions (newest first)."""
    rows = query_all(
        "("
        " SELECT h.created_at AS at, 'request' AS kind, q.request_id AS ref_id, h.new_status AS status, "
        "        h.note, h.changed_by, u.full_name AS actor_name, r.title, q.owner_id "
        " FROM request_status_history h "
        " JOIN requests q ON q.request_id = h.request_id "
        " JOIN resources r ON r.resource_id = q.resource_id "
        " LEFT JOIN users u ON u.user_id = h.changed_by "
        " WHERE (q.owner_id = %s OR q.requester_id = %s)"
        # accepted -> completed/cancelled is mirrored by the transaction history: show it once
        "   AND NOT (h.old_status <=> 'accepted')"
        ") UNION ALL ("
        " SELECT h.created_at, 'transaction', t.transaction_id, h.new_status, h.note, h.changed_by, "
        "        u.full_name, r.title, t.owner_id "
        " FROM transaction_status_history h "
        " JOIN transactions t ON t.transaction_id = h.transaction_id "
        " JOIN resources r ON r.resource_id = t.resource_id "
        " LEFT JOIN users u ON u.user_id = h.changed_by "
        " WHERE t.owner_id = %s OR t.requester_id = %s"
        ") UNION ALL ("
        " SELECT r.created_at, 'listing', r.resource_id, r.availability_status, 'Listed a resource', "
        "        r.owner_id, NULL, r.title, r.owner_id "
        " FROM resources r WHERE r.owner_id = %s AND NOT (r.is_active = 0 AND r.deactivated_reason <=> %s)"
        ") ORDER BY at DESC LIMIT %s",
        (user_id, user_id, user_id, user_id, user_id, resource_model.OWNER_REMOVED_REASON, int(limit)),
    )
    activity = []
    for row in rows:
        if row["kind"] == "transaction":
            link = url_for("transactions.transaction_detail", transaction_id=row["ref_id"])
        elif row["kind"] == "request":
            page = "requests.incoming" if row["owner_id"] == user_id else "requests.my_requests"
            link = url_for(page) + f"#req-{row['ref_id']}"
        else:
            link = url_for("resources.resource_detail", resource_id=row["ref_id"])
        if row["changed_by"] == user_id:
            actor = "You"
        else:
            actor = row["actor_name"] or "EduCycle"
        activity.append({**row, "actor": actor, "link": link})
    return activity
