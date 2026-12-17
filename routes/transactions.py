"""Transaction history, details and confirmation actions (Phase 5)."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from models import transaction as transaction_model
from services import transaction_service
from services.transaction_service import (
    TransactionNotFound, TransactionPermissionDenied, TransactionStateError,
)
from utils.auth import student_required

bp = Blueprint("transactions", __name__)

STATUS_FILTERS = ("active", "completed", "cancelled")


@bp.route("/transactions")
@student_required
def list_transactions():
    transaction_service.ensure_transactions_for_user(g.user)
    status = request.args.get("status") if request.args.get("status") in STATUS_FILTERS else None
    return render_template(
        "transactions.html",
        transactions=transaction_model.list_for_user(g.user["user_id"], status),
        counts=transaction_model.counts_for_user(g.user["user_id"]),
        status=status,
    )


@bp.route("/transaction/<int:transaction_id>")
@student_required
def transaction_detail(transaction_id):
    try:
        txn = transaction_service.get_for_party(transaction_id, g.user)
    except TransactionNotFound:
        abort(404)
    except TransactionPermissionDenied:
        abort(403)
    return render_template(
        "transaction_detail.html",
        t=txn,
        is_owner=txn["owner_id"] == g.user["user_id"],
        history=transaction_model.history(transaction_id),
        can_cancel=transaction_service.can_cancel(txn),
    )


def _run(kind_or_action, transaction_id):
    try:
        if kind_or_action == "cancel":
            transaction_service.cancel(g.user, transaction_id)
            flash("The transaction has been cancelled and the resource is available again.", "info")
        else:
            outcome = transaction_service.confirm(g.user, transaction_id, kind_or_action)
            if outcome == "completed":
                flash("Both of you have confirmed. The transaction is complete.", "success")
            else:
                flash("Your confirmation has been recorded. Waiting for the other student to confirm.", "success")
    except TransactionNotFound:
        abort(404)
    except TransactionPermissionDenied:
        abort(403)
    except TransactionStateError as exc:
        flash(str(exc), "warning")
    return redirect(url_for("transactions.transaction_detail", transaction_id=transaction_id))


@bp.route("/transaction/complete/<int:transaction_id>", methods=["POST"])
@student_required
def complete_transaction(transaction_id):
    """Confirm the handover of a sold, exchanged or donated resource."""
    return _run("handover", transaction_id)


@bp.route("/transaction/confirm-return/<int:transaction_id>", methods=["POST"])
@student_required
def confirm_return(transaction_id):
    """Borrow: the borrower confirms returning it, the owner confirms receiving it."""
    return _run("return", transaction_id)


@bp.route("/transaction/cancel/<int:transaction_id>", methods=["POST"])
@student_required
def cancel_transaction(transaction_id):
    return _run("cancel", transaction_id)
