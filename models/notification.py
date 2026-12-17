"""Data access for notifications. Every read/write is scoped to one user_id."""
from utils.db import execute, query_all, query_one, query_scalar

MAX_MESSAGE = 255


def insert(cur, user_id, notification_type, message, request_id=None, transaction_id=None):
    """Create a notification inside the caller's MySQL transaction."""
    cur.execute(
        "INSERT INTO notifications (user_id, notification_type, message, related_request_id, related_transaction_id) "
        "VALUES (%s, %s, %s, %s, %s)",
        (user_id, notification_type, message[:MAX_MESSAGE], request_id, transaction_id),
    )


def list_for_user(user_id, unread_only=False, limit=100):
    unread_sql = "AND is_read = 0 " if unread_only else ""
    return query_all(
        "SELECT notification_id, notification_type, message, related_request_id, related_transaction_id, "
        "       is_read, created_at "
        "FROM notifications WHERE user_id = %s "
        f"{unread_sql}"
        "ORDER BY created_at DESC, notification_id DESC LIMIT %s",
        (user_id, int(limit)),
    )


def get_for_user(notification_id, user_id):
    """A notification only if it belongs to the user (ownership enforced in SQL)."""
    return query_one(
        "SELECT * FROM notifications WHERE notification_id = %s AND user_id = %s", (notification_id, user_id)
    )


def unread_count(user_id):
    return int(query_scalar(
        "SELECT COUNT(*) FROM notifications WHERE user_id = %s AND is_read = 0", (user_id,)
    ) or 0)


def mark_read(notification_id, user_id):
    _, rowcount = execute(
        "UPDATE notifications SET is_read = 1 WHERE notification_id = %s AND user_id = %s",
        (notification_id, user_id),
    )
    return rowcount


def mark_all_read(user_id):
    _, rowcount = execute("UPDATE notifications SET is_read = 1 WHERE user_id = %s AND is_read = 0", (user_id,))
    return rowcount
