"""Student dashboard: overview (Phase 6) and My Listings (Phase 3)."""
from flask import Blueprint, g, render_template

from models import resource as resource_model
from services import dashboard_service, transaction_service
from utils.auth import student_required

bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")


@bp.route("")
@student_required
def overview():
    transaction_service.ensure_transactions_for_user(g.user)
    return render_template(
        "dashboard.html",
        stats=dashboard_service.get_stats(g.user["user_id"]),
        activity=dashboard_service.get_recent_activity(g.user["user_id"]),
    )


@bp.route("/listings")
@student_required
def listings():
    rows = resource_model.list_by_owner(g.user["user_id"])
    counts = {
        "total": len(rows),
        "available": sum(1 for r in rows if r["is_active"] and r["availability_status"] == "available"),
        "in_use": sum(1 for r in rows if r["is_active"] and r["availability_status"] in ("reserved", "lent")),
        "inactive": sum(1 for r in rows if not r["is_active"] or r["availability_status"] == "unavailable"),
    }
    return render_template("my_listings.html", listings=rows, counts=counts)
