"""Request management: send, accept, reject, cancel; incoming and outgoing lists.

All state-changing routes are POST-only (CSRF-protected by Flask-WTF) and
the service layer re-checks ownership and state on locked database rows.
"""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from models import request as request_model
from routes.resources import render_resource_detail
from services import request_service, transaction_service
from services.request_service import (
    RequestNotFound, RequestPermissionDenied, RequestStateError, RequestValidationError,
)
from utils.auth import student_required

bp = Blueprint("requests", __name__)

STATUS_FILTERS = ("pending", "accepted", "completed", "rejected", "cancelled")
SUCCESS_MESSAGES = {
    "sell": "Your request to buy has been sent to the owner.",
    "borrow": "Your request to borrow has been sent to the owner.",
    "exchange": "Your exchange proposal has been sent to the owner.",
    "donate": "Your donation request has been sent to the owner.",
}


def _status_filter():
    status = request.args.get("status", "")
    return status if status in STATUS_FILTERS else None


def _run_action(action, request_id, success_message, redirect_endpoint):
    """Shared error handling for accept/reject/cancel."""
    try:
        action(g.user, request_id)
    except RequestNotFound:
        abort(404)
    except RequestPermissionDenied:
        abort(403)
    except RequestStateError as exc:
        flash(str(exc), "warning")
    else:
        flash(success_message, "success")
    return redirect(url_for(redirect_endpoint))


# ------------------------------------------------------------------ create
@bp.route("/request/create/<int:resource_id>", methods=["POST"])
@student_required
def create_request(resource_id):
    try:
        request_id = request_service.create_request(g.user, resource_id, request.form)
    except RequestValidationError as exc:
        flash("Please correct the highlighted fields and try again.", "danger")
        form = {k: request.form.get(k, "") for k in ("message", "offered_resource_description",
                                                     "requested_return_date")}
        return render_resource_detail(resource_id, request_form=form, request_errors=exc.errors, status=400)
    except RequestNotFound:
        abort(404)
    except RequestPermissionDenied:
        abort(403)
    except RequestStateError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("resources.resource_detail", resource_id=resource_id))

    request_type = request_model.get_by_id(request_id)["request_type"]
    flash(SUCCESS_MESSAGES[request_type] + " You can follow it under My Requests.", "success")
    return redirect(url_for("requests.my_requests"))


# ------------------------------------------------------------- owner side
@bp.route("/requests/incoming")
@student_required
def incoming():
    transaction_service.ensure_transactions_for_user(g.user)
    status = _status_filter()
    rows = request_model.list_incoming(g.user["user_id"], status)
    ids = [r["request_id"] for r in rows]
    return render_template(
        "incoming_requests.html",
        requests=rows,
        status=status,
        counts=request_model.status_counts("owner_id", g.user["user_id"]),
        history=request_model.history_for(ids),
        txns=transaction_service.transaction_ids_by_request(ids),
    )


@bp.route("/request/accept/<int:request_id>", methods=["POST"])
@student_required
def accept_request(request_id):
    try:
        transaction_id = request_service.accept_request(g.user, request_id)
    except RequestNotFound:
        abort(404)
    except RequestPermissionDenied:
        abort(403)
    except RequestStateError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("requests.incoming"))
    flash("Request accepted and a transaction has started. Contact the student to arrange the handover, "
          "then confirm it here once it is done.", "success")
    return redirect(url_for("transactions.transaction_detail", transaction_id=transaction_id))


@bp.route("/request/reject/<int:request_id>", methods=["POST"])
@student_required
def reject_request(request_id):
    return _run_action(request_service.reject_request, request_id, "Request rejected.", "requests.incoming")


# --------------------------------------------------------- requester side
@bp.route("/requests/my")
@student_required
def my_requests():
    transaction_service.ensure_transactions_for_user(g.user)
    status = _status_filter()
    rows = request_model.list_outgoing(g.user["user_id"], status)
    ids = [r["request_id"] for r in rows]
    return render_template(
        "my_requests.html",
        requests=rows,
        status=status,
        counts=request_model.status_counts("requester_id", g.user["user_id"]),
        history=request_model.history_for(ids),
        txns=transaction_service.transaction_ids_by_request(ids),
    )


@bp.route("/request/cancel/<int:request_id>", methods=["POST"])
@student_required
def cancel_request(request_id):
    return _run_action(request_service.cancel_request, request_id, "Your request has been cancelled.",
                       "requests.my_requests")
