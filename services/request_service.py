"""Request workflow: create, accept, reject, cancel.

Every state change runs in one MySQL transaction that
  1. locks the resource row, then the request row (always in that order,
     which avoids deadlocks between concurrent actions),
  2. re-checks permissions and state on the locked rows,
  3. updates the request, writes request_status_history and, on accept,
     the resource availability.
Any failure rolls the whole change back.

Rules for other pending requests when one is accepted: they are KEPT as
pending (not rejected), so the owner can still choose one of them if the
accepted arrangement falls through. While the resource is reserved they
cannot be accepted, and they can still be rejected or cancelled. Nothing is
ever deleted, so the full history stays intact.
"""
import pymysql

from models import request as request_model
from services import notification_service
from services.transaction_service import create_for_accepted_request
from utils.db import transaction
from utils.validators import validate_request


class RequestError(Exception):
    """Base error; `status` is the HTTP status code the route should use."""
    status = 400


class RequestNotFound(RequestError):
    status = 404


class RequestPermissionDenied(RequestError):
    status = 403


class RequestStateError(RequestError):
    status = 409


class RequestValidationError(RequestError):
    def __init__(self, errors):
        super().__init__("; ".join(errors.values()))
        self.errors = errors


DUPLICATE_MESSAGE = "You already have an active request for this resource."
OWN_LISTING_MESSAGE = "You cannot request your own listing."
UNAVAILABLE_MESSAGE = "This resource is not available for requests right now."


def _is_duplicate_key(exc):
    return exc.args and exc.args[0] == 1062 and "uq_requests_one_active" in str(exc.args[1:])


# ------------------------------------------------------------------ create
def create_request(user, resource_id, form):
    """Create a pending request from `user` for a resource. Returns request_id."""
    try:
        with transaction() as cur:
            resource = request_model.lock_resource(cur, resource_id)
            if resource is None or resource["is_active"] != 1 or resource["owner_status"] != "active":
                raise RequestNotFound("This resource no longer exists.")
            if resource["owner_id"] == user["user_id"]:
                raise RequestPermissionDenied(OWN_LISTING_MESSAGE)
            if resource["availability_status"] != "available":
                raise RequestStateError(UNAVAILABLE_MESSAGE)
            if request_model.has_active(cur, resource_id, user["user_id"]):
                raise RequestStateError(DUPLICATE_MESSAGE)

            data, errors = validate_request(form, resource)
            if errors:
                raise RequestValidationError(errors)

            request_id = request_model.insert(
                cur, resource_id, user["user_id"], resource["owner_id"], resource["transaction_type"],
                data["message"], data["offered_resource_description"], data["requested_return_date"],
            )
            request_model.add_history(cur, request_id, None, "pending", user["user_id"], "Request sent")
            notification_service.request_sent(cur, resource["owner_id"], user["full_name"], resource["title"],
                                              request_id, resource["transaction_type"])
            return request_id
    except pymysql.err.IntegrityError as exc:
        # A simultaneous duplicate submission is stopped by the UNIQUE key on active requests
        if _is_duplicate_key(exc):
            raise RequestStateError(DUPLICATE_MESSAGE) from exc
        raise


# ------------------------------------------------------------ owner actions
def _lock_for_action(cur, request_id):
    """Lock resource then request. Returns (request, resource) or raises RequestNotFound."""
    snapshot = request_model.get_by_id(request_id)
    if snapshot is None:
        raise RequestNotFound("Request not found.")
    resource = request_model.lock_resource(cur, snapshot["resource_id"])
    request = request_model.lock_request(cur, request_id)
    if request is None or resource is None:
        raise RequestNotFound("Request not found.")
    return request, resource


def accept_request(user, request_id):
    with transaction() as cur:
        request, resource = _lock_for_action(cur, request_id)
        if request["owner_id"] != user["user_id"]:
            raise RequestPermissionDenied("Only the owner of this resource can accept requests for it.")
        if request["request_status"] != "pending":
            raise RequestStateError(f"This request is already {request['request_status']}.")
        if resource["is_active"] != 1:
            raise RequestStateError("This listing is no longer active.")
        if resource["availability_status"] != "available":
            raise RequestStateError(
                "This resource is already reserved or unavailable. Another request may have been accepted."
            )
        request_model.set_status(cur, request_id, "accepted")
        request_model.add_history(cur, request_id, "pending", "accepted", user["user_id"], "Accepted by owner")
        # Phase 5: start the transaction and reserve the resource ('lent' for borrow) in the same
        # MySQL transaction, so a request can never be accepted without its transaction.
        transaction_id = create_for_accepted_request(cur, request, resource, user)
        notification_service.request_accepted(cur, request["requester_id"], user["full_name"], resource["title"],
                                              request_id, transaction_id)
    return transaction_id


def reject_request(user, request_id):
    with transaction() as cur:
        request, resource = _lock_for_action(cur, request_id)
        if request["owner_id"] != user["user_id"]:
            raise RequestPermissionDenied("Only the owner of this resource can reject requests for it.")
        if request["request_status"] != "pending":
            raise RequestStateError(f"This request is already {request['request_status']}.")
        request_model.set_status(cur, request_id, "rejected")
        request_model.add_history(cur, request_id, "pending", "rejected", user["user_id"], "Rejected by owner")
        notification_service.request_rejected(cur, request["requester_id"], resource["title"], request_id)
    return request


# -------------------------------------------------------- requester actions
def cancel_request(user, request_id):
    with transaction() as cur:
        request, resource = _lock_for_action(cur, request_id)
        if request["requester_id"] != user["user_id"]:
            raise RequestPermissionDenied("You can only cancel your own requests.")
        if request["request_status"] != "pending":
            raise RequestStateError("Only pending requests can be cancelled.")
        request_model.set_status(cur, request_id, "cancelled")
        request_model.add_history(cur, request_id, "pending", "cancelled", user["user_id"], "Cancelled by requester")
        notification_service.request_cancelled(cur, request["owner_id"], user["full_name"], resource["title"],
                                               request_id)
    return request
