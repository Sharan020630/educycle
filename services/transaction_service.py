"""Transaction workflows (Phase 5).

A transaction is created, in the same MySQL transaction, when an owner accepts
a request (request_service.accept_request -> create_for_accepted_request).

Sell / Exchange / Donate
    Both students confirm the handover (any order). When both have confirmed:
    transaction -> completed, request -> completed, resource -> unavailable,
    and the other pending requests for that resource are declined (with history
    and a notification) because the item has gone.

Borrow
    On acceptance the resource becomes 'lent'. The borrower confirms "I returned
    it" (status -> return_pending) and the owner confirms "I received it back"
    (any order). When both have confirmed: transaction -> completed,
    request -> completed, resource -> available again (other pending requests
    are kept so the owner can lend it to someone else).

Cancel
    Either student may cancel while nobody has confirmed anything yet:
    transaction -> cancelled, request -> cancelled, resource -> available.

Locking order everywhere: resource row, then transaction row, then request row.
Every step writes transaction_status_history and notifications with the same
cursor, so a failure rolls everything back.
"""
from datetime import datetime

from models import request as request_model
from models import transaction as transaction_model
from services import notification_service
from utils.db import query_all, transaction


class TransactionError(Exception):
    status = 400


class TransactionNotFound(TransactionError):
    status = 404


class TransactionPermissionDenied(TransactionError):
    status = 403


class TransactionStateError(TransactionError):
    status = 409


FINAL_AVAILABILITY = {"sell": "unavailable", "exchange": "unavailable", "donate": "unavailable",
                      "borrow": "available"}
RESERVED_AVAILABILITY = {"sell": "reserved", "exchange": "reserved", "donate": "reserved", "borrow": "lent"}


def is_party(txn, user):
    return user is not None and user["user_id"] in (txn["owner_id"], txn["requester_id"])


# ------------------------------------------------------------------ create
def create_for_accepted_request(cur, request, resource, actor):
    """Create the transaction for a just-accepted request (caller holds the locks).

    Returns the transaction_id. Never creates a second transaction for a request.
    """
    existing = transaction_model.exists_for_request(cur, request["request_id"])
    if existing:
        return existing
    transaction_id = transaction_model.insert(cur, request, resource)
    transaction_model.add_history(cur, transaction_id, None, "in_progress", "created", actor["user_id"],
                                  "Request accepted; transaction started")
    request_model.set_resource_availability(cur, resource["resource_id"],
                                            RESERVED_AVAILABILITY[request["request_type"]])
    return transaction_id


def ensure_transactions_for_user(user):
    """Create transactions for accepted requests that predate Phase 5 (idempotent, safe to call often)."""
    for row in transaction_model.accepted_requests_without_transaction(user["user_id"]):
        snapshot = request_model.get_by_id(row["request_id"])
        with transaction() as cur:
            resource = request_model.lock_resource(cur, snapshot["resource_id"])
            request = request_model.lock_request(cur, row["request_id"])
            if resource is None or request is None or request["request_status"] != "accepted":
                continue
            if transaction_model.exists_for_request(cur, request["request_id"]):
                continue
            transaction_id = transaction_model.insert(cur, request, resource)
            transaction_model.add_history(cur, transaction_id, None, "in_progress", "created", None,
                                          "Created for a request accepted before transactions were introduced")


# ------------------------------------------------------------- confirm
def _lock(cur, transaction_id, user):
    snapshot = transaction_model.get_detail(transaction_id)
    if snapshot is None:
        raise TransactionNotFound("Transaction not found.")
    if not is_party(snapshot, user):
        raise TransactionPermissionDenied("Only the two students involved can update this transaction.")
    resource = request_model.lock_resource(cur, snapshot["resource_id"])
    txn = transaction_model.lock(cur, transaction_id)
    request = request_model.lock_request(cur, snapshot["request_id"])
    return txn, resource, request, snapshot


def _complete(cur, txn, resource, request, actor, now):
    transaction_model.update(cur, txn["transaction_id"], transaction_status="completed", completed_at=now)
    transaction_model.add_history(cur, txn["transaction_id"], txn["transaction_status"], "completed",
                                  "completed", actor["user_id"], "Both students confirmed")
    if request["request_status"] == "accepted":
        request_model.set_status(cur, request["request_id"], "completed")
        request_model.add_history(cur, request["request_id"], "accepted", "completed", actor["user_id"],
                                  "Transaction completed")
    request_model.set_resource_availability(cur, resource["resource_id"],
                                            FINAL_AVAILABILITY[txn["transaction_type"]])
    notification_service.transaction_completed(
        cur, (txn["owner_id"], txn["requester_id"]), resource["title"], txn["transaction_id"], request["request_id"])

    if txn["transaction_type"] != "borrow":
        # The item has changed hands: decline the requests that were still waiting for it
        cur.execute(
            "SELECT request_id, requester_id FROM requests "
            "WHERE resource_id = %s AND request_status = 'pending' FOR UPDATE",
            (resource["resource_id"],),
        )
        for waiting in cur.fetchall():
            request_model.set_status(cur, waiting["request_id"], "rejected")
            request_model.add_history(cur, waiting["request_id"], "pending", "rejected", None,
                                      "Automatically declined: resource no longer available")
            notification_service.request_rejected(cur, waiting["requester_id"], resource["title"],
                                                  waiting["request_id"], automatic=True)


def confirm(user, transaction_id, kind):
    """Record the user's confirmation.

    kind = 'handover' for sell/exchange/donate, 'return' for borrow.
    Returns 'completed' when this confirmation completed the transaction, else 'confirmed'.
    """
    with transaction() as cur:
        txn, resource, request, snapshot = _lock(cur, transaction_id, user)
        expected_kind = "return" if txn["transaction_type"] == "borrow" else "handover"
        if kind != expected_kind:
            raise TransactionStateError("That confirmation does not apply to this type of transaction.")
        if txn["transaction_status"] not in transaction_model.ACTIVE_STATUSES:
            raise TransactionStateError(f"This transaction is already {txn['transaction_status'].replace('_', ' ')}.")

        is_owner = user["user_id"] == txn["owner_id"]
        my_field = "owner_confirmed_at" if is_owner else "requester_confirmed_at"
        other_field = "requester_confirmed_at" if is_owner else "owner_confirmed_at"
        if txn[my_field] is not None:
            raise TransactionStateError("You have already confirmed this transaction.")

        now = datetime.now().replace(microsecond=0)
        fields = {my_field: now}
        new_status = txn["transaction_status"]
        if kind == "return" and not is_owner:
            fields["return_marked_at"] = now
            new_status = "return_pending"
            action, note = "return_marked", "Borrower confirmed the item was returned"
        elif kind == "return":
            action, note = "return_received", "Owner confirmed the item was received back"
        else:
            action = "owner_confirmed" if is_owner else "requester_confirmed"
            note = f"{'Owner' if is_owner else 'Requester'} confirmed the handover"
        if new_status != txn["transaction_status"]:
            fields["transaction_status"] = new_status

        transaction_model.update(cur, transaction_id, **fields)
        transaction_model.add_history(cur, transaction_id, txn["transaction_status"], new_status, action,
                                      user["user_id"], note)

        if txn[other_field] is not None:
            txn = dict(txn, transaction_status=new_status, **{my_field: now})
            _complete(cur, txn, resource, request, user, now)
            return "completed"

        other_id = txn["requester_id"] if is_owner else txn["owner_id"]
        notification_service.awaiting_confirmation(cur, other_id, user["full_name"], resource["title"],
                                                   transaction_id, request["request_id"], kind)
        return "confirmed"


# -------------------------------------------------------------- cancel
def can_cancel(txn):
    return (txn["transaction_status"] == "in_progress"
            and txn["owner_confirmed_at"] is None and txn["requester_confirmed_at"] is None)


def cancel(user, transaction_id):
    with transaction() as cur:
        txn, resource, request, snapshot = _lock(cur, transaction_id, user)
        if not can_cancel(txn):
            raise TransactionStateError(
                "This transaction can no longer be cancelled because it has been confirmed or finished.")
        now = datetime.now().replace(microsecond=0)
        transaction_model.update(cur, transaction_id, transaction_status="cancelled",
                                 cancelled_at=now, cancelled_by=user["user_id"])
        transaction_model.add_history(cur, transaction_id, "in_progress", "cancelled", "cancelled",
                                      user["user_id"], "Cancelled before completion")
        if request["request_status"] == "accepted":
            request_model.set_status(cur, request["request_id"], "cancelled")
            request_model.add_history(cur, request["request_id"], "accepted", "cancelled", user["user_id"],
                                      "Transaction cancelled")
        if resource["availability_status"] in ("reserved", "lent"):
            request_model.set_resource_availability(cur, resource["resource_id"], "available")
        other_id = txn["requester_id"] if user["user_id"] == txn["owner_id"] else txn["owner_id"]
        notification_service.transaction_cancelled(cur, other_id, user["full_name"], resource["title"],
                                                   transaction_id, request["request_id"])


# --------------------------------------------------------------- reads
def get_for_party(transaction_id, user):
    txn = transaction_model.get_detail(transaction_id)
    if txn is None:
        raise TransactionNotFound("Transaction not found.")
    if not is_party(txn, user):
        raise TransactionPermissionDenied("Only the two students involved can view this transaction.")
    return txn


def transaction_ids_by_request(request_ids):
    """{request_id: (transaction_id, status)} for the given requests."""
    if not request_ids:
        return {}
    placeholders = ", ".join(["%s"] * len(request_ids))
    rows = query_all(
        f"SELECT request_id, transaction_id, transaction_status FROM transactions WHERE request_id IN ({placeholders})",
        tuple(request_ids),
    )
    return {row["request_id"]: row for row in rows}
