"""Explore, details, and add/edit/delete for resource listings."""
import math
from datetime import date, timedelta

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from models import category as category_model
from models import request as request_model
from models import resource as resource_model
from services import resource_service
from services.resource_service import (
    ResourceNotFound, ResourcePermissionDenied, ResourceStateError, ResourceValidationError,
)
from utils.auth import student_required
from utils.formatting import (
    AVAILABILITY_LABELS, CONDITION_LABELS, CONTACT_PREFERENCE_LABELS, TRANSACTION_TYPE_LABELS,
)
from utils.validators import (
    BORROW_DAYS_MAX, CONDITIONS, REQUEST_MESSAGE_MAX, TRANSACTION_TYPES, latest_allowed_return_date,
)

bp = Blueprint("resources", __name__)

AVAILABILITY_FILTERS = ("available", "reserved", "lent", "unavailable", "any")
SORT_LABELS = {
    "newest": "Newest first", "oldest": "Oldest first", "price_low": "Price: low to high",
    "price_high": "Price: high to low", "title": "Title A-Z",
}
MAX_SEARCH_TERMS = 5
REQUEST_ACTION_LABELS = {
    "sell": ("Request to Buy", "cart"),
    "borrow": ("Request to Borrow", "arrow-repeat"),
    "exchange": ("Request Exchange", "arrow-left-right"),
    "donate": ("Request Donation", "gift"),
}
FORM_FIELDS = (
    "title", "category_id", "description", "resource_condition", "transaction_type", "price",
    "borrowing_duration", "expected_return_date", "exchange_requirement", "exchange_details",
    "donation_availability", "collection_details", "pickup_location", "availability_status",
    "contact_preference",
)


# ---------------------------------------------------------------- explore
def _parse_filters(args, category_ids):
    """Turn query-string values into validated filters. Unknown values are ignored, never errors."""
    q = " ".join(args.get("q", "").split())[:100]
    category = args.get("category", "")
    page = args.get("page", "1")
    filters = {
        "q": q,
        "terms": q.split()[:MAX_SEARCH_TERMS],
        "search_in": args.get("search_in") if args.get("search_in") in ("all", "title") else "all",
        "category_id": int(category) if category.isdigit() and int(category) in category_ids else None,
        "transaction_type": args.get("type") if args.get("type") in TRANSACTION_TYPES else None,
        "resource_condition": args.get("condition") if args.get("condition") in CONDITIONS else None,
        "availability": args.get("availability") if args.get("availability") in AVAILABILITY_FILTERS
        else "available",
        "sort": args.get("sort") if args.get("sort") in resource_model.SORT_ORDERS else "newest",
        "page": int(page) if page.isdigit() and int(page) >= 1 else 1,
    }
    return filters


def _query_args(filters):
    """Query-string parameters that differ from the defaults (for links and pagination)."""
    args = {}
    if filters["q"]:
        args["q"] = filters["q"]
    if filters["search_in"] != "all":
        args["search_in"] = filters["search_in"]
    if filters["category_id"] is not None:
        args["category"] = filters["category_id"]
    if filters["transaction_type"]:
        args["type"] = filters["transaction_type"]
    if filters["resource_condition"]:
        args["condition"] = filters["resource_condition"]
    if filters["availability"] != "available":
        args["availability"] = filters["availability"]
    if filters["sort"] != "newest":
        args["sort"] = filters["sort"]
    return args


@bp.route("/resources")
def list_resources():
    categories = category_model.get_all()
    filters = _parse_filters(request.args, {c["category_id"] for c in categories})
    per_page = current_app.config["RESOURCES_PER_PAGE"]

    rows, total = resource_model.search(filters, filters["page"], per_page)
    pages = max(1, math.ceil(total / per_page))
    if filters["page"] > pages:  # out-of-range page: show the last real page
        filters["page"] = pages
        rows, total = resource_model.search(filters, pages, per_page)

    base_args = _query_args(filters)
    active_filter_count = sum(1 for k in ("category", "type", "condition", "availability") if k in base_args)
    return render_template(
        "resources.html",
        resources=rows,
        total=total,
        page=filters["page"],
        pages=pages,
        per_page=per_page,
        filters=filters,
        base_args=base_args,
        active_filter_count=active_filter_count,
        categories=categories,
        type_labels=TRANSACTION_TYPE_LABELS,
        condition_labels=CONDITION_LABELS,
        availability_labels=AVAILABILITY_LABELS,
        sort_labels=SORT_LABELS,
    )


# ---------------------------------------------------------------- details
def render_resource_detail(resource_id, request_form=None, request_errors=None, status=200):
    """Render the details page. Also used by the request route to redisplay a form with errors."""
    resource = resource_model.get_detail(resource_id)
    user = g.get("user")
    if not resource_service.is_visible_to(resource, user):
        abort(404)

    is_owner = user is not None and user["user_id"] == resource["owner_id"]
    is_requestable = resource["is_active"] == 1 and resource["availability_status"] == "available"
    action_label, action_icon = REQUEST_ACTION_LABELS[resource["transaction_type"]]
    my_active_request = None
    if user is not None and not is_owner and user["role"] == "student":
        my_active_request = request_model.get_active_for(resource_id, user["user_id"])

    today = date.today()
    latest_return = (latest_allowed_return_date(resource, today)
                     if resource["transaction_type"] == "borrow" else None)
    return render_template(
        "resource_details.html",
        r=resource,
        is_owner=is_owner,
        is_requestable=is_requestable,
        can_request=bool(user) and user["role"] == "student" and not is_owner and is_requestable,
        my_active_request=my_active_request,
        action_label=action_label,
        action_icon=action_icon,
        contact_labels=CONTACT_PREFERENCE_LABELS,
        request_form=request_form or {},
        request_errors=request_errors or {},
        min_request_return=(today + timedelta(days=1)).isoformat(),
        max_request_return=latest_return.isoformat() if latest_return else None,
        max_request_return_label=latest_return.strftime("%d %b %Y") if latest_return else "",
        request_message_max=REQUEST_MESSAGE_MAX,
    ), status


@bp.route("/resource/<int:resource_id>")
def resource_detail(resource_id):
    return render_resource_detail(resource_id)


# ---------------------------------------------------------------- add / edit
def _form_context(form, errors, mode, resource=None):
    today = date.today()
    return {
        "form": form,
        "errors": errors,
        "mode": mode,
        "resource": resource,
        "category_options": [(c["category_id"], c["category_name"]) for c in category_model.get_all()],
        "condition_labels": CONDITION_LABELS,
        "type_labels": TRANSACTION_TYPE_LABELS,
        "contact_labels": CONTACT_PREFERENCE_LABELS,
        "min_return_date": (today + timedelta(days=1)).isoformat(),
        "max_return_date": (today + timedelta(days=365)).isoformat(),
        "max_borrow_days": BORROW_DAYS_MAX,
    }


def _echo(form):
    return {field: form.get(field, "") for field in FORM_FIELDS}


def _form_from_resource(resource):
    form = {}
    for field in FORM_FIELDS:
        value = resource.get(field)
        if value is None:
            form[field] = ""
        elif hasattr(value, "isoformat"):
            form[field] = value.isoformat()
        else:
            form[field] = str(value)
    return form


@bp.route("/resource/add", methods=["GET", "POST"])
@student_required
def add_resource():
    if request.method == "GET":
        defaults = {"transaction_type": "sell", "availability_status": "available", "contact_preference": "in_app"}
        return render_template("add_resource.html", **_form_context(defaults, {}, "add"))

    try:
        resource_id = resource_service.create_resource(g.user, request.form, request.files.get("image"))
    except ResourceValidationError as exc:
        flash("Please correct the highlighted fields and try again.", "danger")
        return render_template("add_resource.html", **_form_context(_echo(request.form), exc.errors, "add")), 400

    flash("Your resource has been listed successfully.", "success")
    return redirect(url_for("resources.resource_detail", resource_id=resource_id))


@bp.route("/resource/edit/<int:resource_id>", methods=["GET", "POST"])
@student_required
def edit_resource(resource_id):
    try:
        resource = resource_service.get_owned_resource(resource_id, g.user)
    except ResourceNotFound:
        abort(404)
    except ResourcePermissionDenied:
        abort(403)

    if request.method == "GET":
        return render_template("edit_resource.html",
                               **_form_context(_form_from_resource(resource), {}, "edit", resource))

    try:
        resource_service.update_resource(g.user, resource_id, request.form, request.files.get("image"),
                                         remove_image=bool(request.form.get("remove_image")))
    except ResourceValidationError as exc:
        flash("Please correct the highlighted fields and try again.", "danger")
        return render_template("edit_resource.html",
                               **_form_context(_echo(request.form), exc.errors, "edit", resource)), 400

    flash("Your listing has been updated.", "success")
    return redirect(url_for("resources.resource_detail", resource_id=resource_id))


@bp.route("/resource/delete/<int:resource_id>", methods=["POST"])
@student_required
def delete_resource(resource_id):
    try:
        outcome = resource_service.delete_resource(g.user, resource_id)
    except ResourceNotFound:
        abort(404)
    except ResourcePermissionDenied:
        abort(403)
    except ResourceStateError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("resources.resource_detail", resource_id=resource_id))

    if outcome == "removed":
        flash("Your listing has been removed. Its request history is kept for the students involved.", "success")
    else:
        flash("Your listing has been deleted.", "success")
    return redirect(url_for("dashboard.listings"))
