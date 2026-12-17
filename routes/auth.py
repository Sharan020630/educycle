"""Registration, login and logout."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from services import auth_service
from utils.auth import guest_only, home_url_for, is_safe_redirect, login_user, logout_user
from utils.validators import PASSWORD_RULE_TEXT, SEMESTER_MAX, SEMESTER_MIN, validate_login, validate_registration

bp = Blueprint("auth", __name__)

# Fields echoed back into the form after a failed submit (never passwords)
REGISTRATION_ECHO_FIELDS = ("full_name", "email", "student_id", "college_name", "department", "semester", "phone")


def _render_register(form=None, errors=None, status=200):
    return render_template(
        "register.html",
        form=form or {},
        errors=errors or {},
        semester_options=[(n, f"Semester {n}") for n in range(SEMESTER_MIN, SEMESTER_MAX + 1)],
        password_rule=PASSWORD_RULE_TEXT,
    ), status


@bp.route("/register", methods=["GET", "POST"])
@guest_only
def register():
    if request.method == "GET":
        return _render_register()

    data, errors = validate_registration(request.form)
    if not errors:
        try:
            auth_service.register_student(data)
        except auth_service.AccountValidationError as exc:
            errors = exc.errors
        else:
            flash("Registration successful. Please log in with your new account.", "success")
            return redirect(url_for("auth.login"))

    echo = {field: request.form.get(field, "") for field in REGISTRATION_ECHO_FIELDS}
    flash("Please correct the highlighted fields and try again.", "danger")
    return _render_register(echo, errors, status=400)


@bp.route("/login", methods=["GET", "POST"])
@guest_only
def login():
    next_url = request.values.get("next", "")
    if not is_safe_redirect(next_url):
        next_url = ""

    if request.method == "GET":
        return render_template("login.html", form={}, errors={}, next_url=next_url)

    data, errors = validate_login(request.form)
    form_echo = {"identifier": data["identifier"], "remember": bool(request.form.get("remember"))}
    if errors:
        return render_template("login.html", form=form_echo, errors=errors, next_url=next_url), 400

    user, error = auth_service.authenticate(data["identifier"], data["password"])
    if user is None:
        flash(error, "danger")
        return render_template("login.html", form=form_echo, errors={}, next_url=next_url), 401

    login_user(user, remember=bool(request.form.get("remember")))
    flash(f"Welcome back, {user['full_name'].split(' ')[0]}!", "success")
    return redirect(next_url or home_url_for(user))


@bp.route("/logout", methods=["POST"])
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.index"))
