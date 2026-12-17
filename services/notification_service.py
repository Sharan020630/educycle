"""In-app notifications (stored in MySQL; no email/SMS/push).

Notifications are written with the same cursor as the change they describe,
so they are committed or rolled back together with it.
"""
from flask import url_for

from models import notification as notification_model


def _title(text, limit=60):
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _first_name(full_name):
    return (full_name or "").split(" ")[0] or "A student"


# ------------------------------------------------------- request events
def request_sent(cur, owner_id, requester_name, resource_title, request_id, request_type):
    verbs = {"sell": "wants to buy", "borrow": "wants to borrow",
             "exchange": "proposed an exchange for", "donate": "requested your donation"}
    notification_model.insert(
        cur, owner_id, "request_new",
        f"{_first_name(requester_name)} {verbs[request_type]} “{_title(resource_title)}”.",
        request_id=request_id)


def request_accepted(cur, requester_id, owner_name, resource_title, request_id, transaction_id):
    notification_model.insert(
        cur, requester_id, "request_accepted",
        f"{_first_name(owner_name)} accepted your request for “{_title(resource_title)}”. "
        "Arrange the handover, then confirm it on the transaction page.",
        request_id=request_id, transaction_id=transaction_id)


def request_rejected(cur, requester_id, resource_title, request_id, automatic=False):
    reason = " because the item is no longer available" if automatic else ""
    notification_model.insert(
        cur, requester_id, "request_rejected",
        f"Your request for “{_title(resource_title)}” was declined{reason}.",
        request_id=request_id)


def request_cancelled(cur, owner_id, requester_name, resource_title, request_id):
    notification_model.insert(
        cur, owner_id, "request_cancelled",
        f"{_first_name(requester_name)} cancelled their request for “{_title(resource_title)}”.",
        request_id=request_id)


# --------------------------------------------------- transaction events
def awaiting_confirmation(cur, user_id, actor_name, resource_title, transaction_id, request_id, what):
    """The other party confirmed; `user_id` still needs to confirm."""
    notification_model.insert(
        cur, user_id, "return_marked" if what == "return" else "transaction_confirmed",
        f"{_first_name(actor_name)} confirmed "
        f"{'the return of' if what == 'return' else 'the handover of'} “{_title(resource_title)}”. "
        "Your confirmation is needed to complete it.",
        request_id=request_id, transaction_id=transaction_id)


def transaction_completed(cur, user_ids, resource_title, transaction_id, request_id):
    for user_id in user_ids:
        notification_model.insert(
            cur, user_id, "transaction_completed",
            f"The transaction for “{_title(resource_title)}” is complete.",
            request_id=request_id, transaction_id=transaction_id)


def transaction_cancelled(cur, user_id, actor_name, resource_title, transaction_id, request_id):
    notification_model.insert(
        cur, user_id, "transaction_cancelled",
        f"{_first_name(actor_name)} cancelled the transaction for “{_title(resource_title)}”.",
        request_id=request_id, transaction_id=transaction_id)


# ----------------------------------------------------------- reading
def target_url(notification, user_id):
    """Where a notification leads. Built only from stored ids, never from user input."""
    if notification["related_transaction_id"]:
        return url_for("transactions.transaction_detail", transaction_id=notification["related_transaction_id"])
    if notification["related_request_id"]:
        if notification["notification_type"] in ("request_new", "request_cancelled"):
            return url_for("requests.incoming") + f"#req-{notification['related_request_id']}"
        return url_for("requests.my_requests") + f"#req-{notification['related_request_id']}"
    return url_for("notifications.list_notifications")
