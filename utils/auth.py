"""Session loading, route guards and safe redirects.

The session cookie stores only user_id and role. On every request the user is
re-loaded from MySQL, so role changes and suspensions take effect immediately
and the role used for authorisation always comes from the database.
"""
from functools import wraps
from urllib.parse import urlsplit

from flask import abort, current_app, flash, g, redirect, request, session, url_for

from models import user as user_model


def load_logged_in_user():
    """before_request hook: populate g.user from the session."""
    g.user = None
    if request.endpoint == "static":
        return
    user_id = session.get("user_id")
    if user_id is None:
        return

    user = user_model.get_by_id(user_id)
    if user is None:
        session.clear()
        flash("Your session has ended. Please log in again.", "warning")
        return
    if user["account_status"] != "active":
        session.clear()
        flash("Your account has been suspended. Please contact the administrator.", "danger")
        return
    g.user = user


def login_user(user, remember=False):
    """Start a fresh authenticated session."""
    session.clear()  # drop any pre-login data (session fixation defence)
    session["user_id"] = user["user_id"]
    session["role"] = user["role"]
    session.permanent = bool(remember)  # permanent => cookie kept for PERMANENT_SESSION_LIFETIME


def logout_user():
    session.clear()


def is_safe_redirect(target):
    """Allow only relative paths on this site (blocks open redirects)."""
    if not target or not isinstance(target, str):
        return False
    if any(ch in target for ch in ("\\", "\r", "\n", "\t")):
        return False
    if not target.startswith("/") or target.startswith("//"):
        return False
    parts = urlsplit(target)
    return not parts.scheme and not parts.netloc


def home_url_for(user):
    """Landing page after login, based on role and the pages that exist."""
    endpoint = "admin.dashboard" if user and user["role"] == "admin" else "dashboard.overview"
    if endpoint in current_app.view_functions:
        return url_for(endpoint)
    return url_for("main.index")


def _login_redirect():
    flash("Please log in to continue.", "warning")
    target = request.full_path if request.query_string else request.path
    return redirect(url_for("auth.login", next=target))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return _login_redirect()
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return _login_redirect()
        if g.user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def student_required(view):
    """Logged-in students only (admins moderate listings; they do not own them)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return _login_redirect()
        if g.user["role"] != "student":
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def guest_only(view):
    """For login/register: signed-in users are sent to their home page."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is not None:
            return redirect(home_url_for(g.user))
        return view(*args, **kwargs)

    return wrapped
