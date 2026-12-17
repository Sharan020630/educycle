"""In-app notifications: list, mark as read (optionally opening the linked page), mark all read."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from models import notification as notification_model
from services import notification_service
from utils.auth import login_required

bp = Blueprint("notifications", __name__)


@bp.route("/notifications")
@login_required
def list_notifications():
    unread_only = request.args.get("filter") == "unread"
    return render_template(
        "notifications.html",
        notifications=notification_model.list_for_user(g.user["user_id"], unread_only=unread_only),
        unread_only=unread_only,
        unread_total=notification_model.unread_count(g.user["user_id"]),
    )


@bp.route("/notifications/read/<int:notification_id>", methods=["POST"])
@login_required
def mark_read(notification_id):
    notification = notification_model.get_for_user(notification_id, g.user["user_id"])
    if notification is None:  # does not exist OR belongs to someone else: same answer
        abort(404)
    notification_model.mark_read(notification_id, g.user["user_id"])
    if request.form.get("open"):
        return redirect(notification_service.target_url(notification, g.user["user_id"]))
    return redirect(url_for("notifications.list_notifications"))


@bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_read():
    count = notification_model.mark_all_read(g.user["user_id"])
    flash(f"Marked {count} notification{'' if count == 1 else 's'} as read." if count
          else "You have no unread notifications.", "success" if count else "info")
    return redirect(url_for("notifications.list_notifications"))
