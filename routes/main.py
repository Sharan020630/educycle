"""Public pages."""
from flask import Blueprint, render_template

from models import category as category_model
from models import resource as resource_model
from services.stats_service import get_platform_stats

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    return render_template(
        "index.html",
        stats=get_platform_stats(),
        categories=category_model.get_all_with_counts(),
        featured=resource_model.get_recent_available(limit=8),
    )


@bp.route("/how-it-works")
def how_it_works():
    return render_template("how_it_works.html")


@bp.route("/about")
def about():
    return render_template("about.html", stats=get_platform_stats())


@bp.route("/privacy")
def privacy():
    return render_template("privacy.html")


@bp.route("/terms")
def terms():
    return render_template("terms.html")
