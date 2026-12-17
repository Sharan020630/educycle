"""Phase 2 tests: registration, login, logout, sessions, route guards, security."""
import re

import pytest
from werkzeug.security import check_password_hash

from services import auth_service
from tests.conftest import (
    DEFAULT_PASSWORD, create_user_direct, fetch_user, login, register, registration_data, run_sql,
)
from utils import db


def session_cookie(response):
    for header in response.headers.getlist("Set-Cookie"):
        if header.startswith("session="):
            return header
    return None


# =====================================================================
# Registration
# =====================================================================
class TestRegistration:
    def test_register_page_renders(self, client):
        resp = client.get("/register")
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        for field in ("full_name", "email", "student_id", "college_name", "department",
                      "semester", "phone", "password", "confirm_password"):
            assert f'name="{field}"' in html
        assert "Semester 8" in html and "Semester 9" not in html

    def test_successful_registration_redirects_to_login(self, client, app):
        resp = register(client)
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith("/login")
        follow = client.get("/login")
        assert "Registration successful" in follow.get_data(as_text=True)

        user = fetch_user(app, "asha@college.edu")
        assert user is not None
        assert user["role"] == "student"
        assert user["account_status"] == "active"
        assert user["semester"] == 5

    def test_input_is_normalised(self, client, app):
        register(client, email="  Asha.Rao@College.EDU ", student_id="1rv21cs001",
                 phone="+91 98765-43210", full_name="  Asha   Rao ")
        user = fetch_user(app, "asha.rao@college.edu")
        assert user is not None
        assert user["student_id"] == "1RV21CS001"
        assert user["phone"] == "9876543210"
        assert user["full_name"] == "Asha Rao"

    def test_password_is_hashed_not_plaintext(self, client, app):
        register(client)
        user = fetch_user(app, "asha@college.edu")
        assert user["password_hash"] != DEFAULT_PASSWORD
        assert DEFAULT_PASSWORD not in user["password_hash"]
        assert user["password_hash"].startswith("scrypt:")
        assert check_password_hash(user["password_hash"], DEFAULT_PASSWORD)

    def test_duplicate_email_rejected(self, client, app):
        register(client)
        resp = register(client, student_id="1RV21CS999")
        assert resp.status_code == 400
        assert "An account with this email already exists." in resp.get_data(as_text=True)
        with app.app_context():
            assert db.query_scalar("SELECT COUNT(*) FROM users") == 1

    def test_duplicate_email_is_case_insensitive(self, client, app):
        register(client)
        resp = register(client, email="ASHA@College.edu", student_id="1RV21CS999")
        assert resp.status_code == 400
        assert "An account with this email already exists." in resp.get_data(as_text=True)

    def test_duplicate_student_id_rejected(self, client, app):
        register(client)
        resp = register(client, email="other@college.edu", student_id="1rv21cs001")
        assert resp.status_code == 400
        assert "An account with this student ID already exists." in resp.get_data(as_text=True)
        with app.app_context():
            assert db.query_scalar("SELECT COUNT(*) FROM users") == 1

    def test_race_condition_duplicate_is_caught_by_unique_key(self, app, monkeypatch):
        """Simulate two simultaneous registrations: the pre-check passes, MySQL's UNIQUE key blocks."""
        register(app.test_client())
        from models import user as user_model
        monkeypatch.setattr(user_model, "email_exists", lambda email: False)
        monkeypatch.setattr(user_model, "student_id_exists", lambda sid: False)
        resp = register(app.test_client(), student_id="1RV21CS777")
        assert resp.status_code == 400
        assert "An account with this email already exists." in resp.get_data(as_text=True)

    def test_password_mismatch(self, client, app):
        resp = register(client, confirm_password="Different123")
        assert resp.status_code == 400
        assert "Passwords do not match." in resp.get_data(as_text=True)
        assert fetch_user(app, "asha@college.edu") is None

    @pytest.mark.parametrize("password, message", [
        ("short1", "Password must be 8-128 characters long."),
        ("onlyletters", "Password must include at least one letter and one number."),
        ("12345678", "Password must include at least one letter and one number."),
    ])
    def test_weak_passwords_rejected(self, client, app, password, message):
        resp = register(client, password=password, confirm_password=password)
        assert resp.status_code == 400
        assert message in resp.get_data(as_text=True)
        assert fetch_user(app, "asha@college.edu") is None

    @pytest.mark.parametrize("field, value, message", [
        ("email", "not-an-email", "Enter a valid email address"),
        ("email", "a@b", "Enter a valid email address"),
        ("semester", "9", "Semester must be between 1 and 8."),
        ("semester", "0", "Semester must be between 1 and 8."),
        ("semester", "abc", "Semester must be between 1 and 8."),
        ("phone", "12345", "Enter a valid 10-digit Indian mobile number"),
        ("phone", "1234567890", "Enter a valid 10-digit Indian mobile number"),
        ("student_id", "A!", "Student ID must be 3-30 characters"),
        ("full_name", "R2D2", "Full name may contain only letters"),
    ])
    def test_invalid_values_rejected(self, client, app, field, value, message):
        resp = register(client, **{field: value})
        assert resp.status_code == 400
        assert message in resp.get_data(as_text=True)
        with app.app_context():
            assert db.query_scalar("SELECT COUNT(*) FROM users") == 0

    @pytest.mark.parametrize("field", [
        "full_name", "email", "student_id", "college_name", "department", "semester", "phone", "password",
    ])
    def test_missing_required_field(self, client, app, field):
        resp = register(client, **{field: ""})
        assert resp.status_code == 400
        assert 'is-invalid' in resp.get_data(as_text=True)
        with app.app_context():
            assert db.query_scalar("SELECT COUNT(*) FROM users") == 0

    def test_form_keeps_values_but_never_echoes_password(self, client):
        resp = register(client, email="bad-email", password="Secret999x", confirm_password="Secret999x")
        html = resp.get_data(as_text=True)
        assert 'value="Asha Rao"' in html
        assert 'value="bad-email"' in html
        assert "Secret999x" not in html


# =====================================================================
# Login
# =====================================================================
class TestLogin:
    def test_login_page_renders(self, client):
        resp = client.get("/login")
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert 'name="identifier"' in html and 'name="remember"' in html

    def test_login_with_email(self, client, app):
        register(client)
        resp = login(client)
        assert resp.status_code == 302
        with client.session_transaction() as sess:
            assert sess["user_id"] == fetch_user(app, "asha@college.edu")["user_id"]
            assert sess["role"] == "student"
        assert "Welcome back, Asha!" in client.get("/").get_data(as_text=True)

    def test_login_with_student_id_case_insensitive(self, client):
        register(client)
        resp = login(client, identifier="1rv21cs001")
        assert resp.status_code == 302
        with client.session_transaction() as sess:
            assert "user_id" in sess

    def test_login_with_email_case_insensitive(self, client):
        register(client)
        assert login(client, identifier="ASHA@College.EDU").status_code == 302

    def test_last_login_updated(self, client, app):
        register(client)
        assert fetch_user(app, "asha@college.edu")["last_login"] is None
        login(client)
        assert fetch_user(app, "asha@college.edu")["last_login"] is not None

    def test_wrong_password(self, client):
        register(client)
        resp = login(client, password="WrongPass999")
        assert resp.status_code == 401
        assert "Invalid email/student ID or password." in resp.get_data(as_text=True)
        with client.session_transaction() as sess:
            assert "user_id" not in sess

    def test_unknown_user_gets_identical_message(self, client):
        resp = login(client, identifier="nobody@college.edu")
        assert resp.status_code == 401
        assert "Invalid email/student ID or password." in resp.get_data(as_text=True)

    def test_unknown_user_still_runs_password_hash(self, client, monkeypatch):
        """Timing defence: a hash check happens even when the account does not exist."""
        calls = []
        real = auth_service.check_password_hash
        monkeypatch.setattr(auth_service, "check_password_hash",
                            lambda h, p: calls.append(h) or real(h, p))
        login(client, identifier="ghost@college.edu")
        assert len(calls) == 1

    def test_empty_fields(self, client):
        resp = client.post("/login", data={"identifier": "", "password": ""})
        assert resp.status_code == 400
        html = resp.get_data(as_text=True)
        assert "Enter your email or student ID." in html
        assert "Enter your password." in html

    def test_suspended_user_cannot_login(self, client, app):
        create_user_direct(app, "sus@college.edu", status="suspended")
        resp = login(client, identifier="sus@college.edu")
        assert resp.status_code == 401
        assert "Your account has been suspended" in resp.get_data(as_text=True)
        with client.session_transaction() as sess:
            assert "user_id" not in sess

    def test_suspension_not_revealed_without_correct_password(self, client, app):
        create_user_direct(app, "sus@college.edu", status="suspended")
        resp = login(client, identifier="sus@college.edu", password="WrongPass999")
        html = resp.get_data(as_text=True)
        assert "suspended" not in html
        assert "Invalid email/student ID or password." in html

    def test_password_never_echoed_after_failure(self, client):
        resp = login(client, identifier="x@college.edu", password="MySecret123")
        assert "MySecret123" not in resp.get_data(as_text=True)

    def test_admin_login_with_email(self, client, app):
        create_user_direct(app, "admin@college.edu", role="admin")
        assert login(client, identifier="admin@college.edu").status_code == 302
        assert client.get("/_test/admin-only").status_code == 200


# =====================================================================
# Sessions, remember me, logout
# =====================================================================
class TestSession:
    def test_session_cookie_flags_without_remember(self, client):
        register(client)
        cookie = session_cookie(login(client, remember=False))
        assert cookie is not None
        assert "HttpOnly" in cookie
        assert "SameSite=Lax" in cookie
        assert "Expires=" not in cookie  # browser-session cookie

    def test_remember_me_sets_30_day_cookie(self, client):
        register(client)
        cookie = session_cookie(login(client, remember=True))
        assert "Expires=" in cookie
        assert "HttpOnly" in cookie

    def test_session_stores_only_id_and_role(self, client):
        register(client)
        login(client)
        with client.session_transaction() as sess:
            assert set(sess.keys()) - {"_flashes", "_permanent"} == {"user_id", "role"}

    def test_login_clears_previous_session_data(self, client):
        register(client)
        with client.session_transaction() as sess:
            sess["planted"] = "attacker-value"
        login(client)
        with client.session_transaction() as sess:
            assert "planted" not in sess

    def test_logout_clears_session(self, client):
        register(client)
        login(client)
        resp = client.post("/logout")
        assert resp.status_code == 302
        with client.session_transaction() as sess:
            assert "user_id" not in sess
        assert client.get("/_test/protected").status_code == 302

    def test_logout_rejects_get(self, client):
        assert client.get("/logout").status_code == 405

    def test_navbar_reflects_login_state(self, client):
        html = client.get("/").get_data(as_text=True)
        assert 'href="/login"' in html and 'href="/register"' in html
        register(client)
        login(client)
        html = client.get("/").get_data(as_text=True)
        assert 'action="/logout"' in html
        assert 'href="/login"' not in html

    def test_suspended_while_logged_in_is_signed_out(self, client, app):
        register(client)
        login(client)
        assert client.get("/_test/protected").status_code == 200
        run_sql(app, "UPDATE users SET account_status = 'suspended' WHERE email = %s", ("asha@college.edu",))
        resp = client.get("/_test/protected")
        assert resp.status_code == 302
        with client.session_transaction() as sess:
            assert "user_id" not in sess

    def test_deleted_user_session_is_cleared(self, client, app):
        register(client)
        login(client)
        run_sql(app, "DELETE FROM users WHERE email = %s", ("asha@college.edu",))
        assert client.get("/_test/protected").status_code == 302
        with client.session_transaction() as sess:
            assert "user_id" not in sess

    def test_role_comes_from_database_not_cookie(self, client, app):
        register(client)
        login(client)
        with client.session_transaction() as sess:
            sess["role"] = "admin"  # tampering with the role in the session has no effect
        assert client.get("/_test/admin-only").status_code == 403

    def test_forged_cookie_is_ignored(self, app):
        client = app.test_client()
        client.set_cookie("session", "eyJ1c2VyX2lkIjoxfQ.forged.signature", domain="localhost")
        assert client.get("/_test/protected").status_code == 302


# =====================================================================
# Route guards and redirects
# =====================================================================
class TestAccessControl:
    def test_protected_route_redirects_guest_to_login_with_next(self, client):
        resp = client.get("/_test/protected")
        assert resp.status_code == 302
        assert "/login?next=/_test/protected" in resp.headers["Location"]

    def test_next_is_followed_after_login(self, client):
        register(client)
        resp = login(client, next_url="/_test/protected")
        assert resp.headers["Location"].endswith("/_test/protected")

    @pytest.mark.parametrize("evil", [
        "https://evil.example.com/", "//evil.example.com", "/\\evil.example.com",
        "javascript:alert(1)", "http:/evil.example.com",
    ])
    def test_open_redirect_blocked(self, client, evil):
        register(client)
        resp = login(client, next_url=evil)
        location = resp.headers["Location"]
        assert "evil" not in location and "javascript" not in location
        assert location.endswith("/dashboard")  # the student's normal landing page (Phase 6)

    def test_student_gets_403_on_admin_route(self, client):
        register(client)
        login(client)
        assert client.get("/_test/admin-only").status_code == 403

    def test_guest_redirected_from_admin_route(self, client):
        assert client.get("/_test/admin-only").status_code == 302

    def test_logged_in_user_redirected_away_from_login_and_register(self, client):
        register(client)
        login(client)
        assert client.get("/login").status_code == 302
        assert client.get("/register").status_code == 302

    def test_private_pages_not_cached(self, client):
        assert client.get("/login").headers.get("Cache-Control") == "no-store"


# =====================================================================
# Security
# =====================================================================
class TestSecurity:
    def test_login_without_csrf_token_rejected(self, csrf_app):
        client = csrf_app.test_client()
        resp = client.post("/login", data={"identifier": "a@b.edu", "password": "x"})
        assert resp.status_code == 400
        assert "Form expired" in resp.get_data(as_text=True)

    def test_register_without_csrf_token_rejected(self, csrf_app):
        resp = csrf_app.test_client().post("/register", data=registration_data())
        assert resp.status_code == 400
        assert fetch_user(csrf_app, "asha@college.edu") is None

    def test_logout_without_csrf_token_rejected(self, csrf_app):
        assert csrf_app.test_client().post("/logout").status_code == 400

    def test_forms_carry_working_csrf_token(self, csrf_app):
        client = csrf_app.test_client()
        page = client.get("/register").get_data(as_text=True)
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        resp = client.post("/register", data=registration_data(csrf_token=token))
        assert resp.status_code == 302
        page = client.get("/login").get_data(as_text=True)
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        resp = client.post("/login", data={"identifier": "asha@college.edu",
                                           "password": DEFAULT_PASSWORD, "csrf_token": token})
        assert resp.status_code == 302

    @pytest.mark.parametrize("payload", [
        "' OR '1'='1", "' OR 1=1 -- ", "admin@college.edu' -- ", "\" OR \"\"=\"", "1; DROP TABLE users",
    ])
    def test_sql_injection_in_login_fails_safely(self, client, app, payload):
        create_user_direct(app, "admin@college.edu", role="admin")
        resp = login(client, identifier=payload, password=payload)
        assert resp.status_code == 401
        with client.session_transaction() as sess:
            assert "user_id" not in sess
        with app.app_context():
            assert db.query_scalar("SELECT COUNT(*) FROM users") == 1

    def test_sql_text_in_registration_is_stored_literally(self, client, app):
        evil = "Robert'); DROP TABLE users; --"
        resp = register(client, college_name=evil)
        assert resp.status_code == 302
        assert fetch_user(app, "asha@college.edu")["college_name"] == evil
        with app.app_context():
            assert db.query_scalar("SELECT COUNT(*) FROM users") == 1

    def test_html_in_input_is_escaped(self, client):
        resp = register(client, email="<script>alert(1)</script>")
        html = resp.get_data(as_text=True)
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;" in html

    def test_overlong_login_password_handled(self, client):
        register(client)
        resp = login(client, password="A1" * 100_000)
        assert resp.status_code == 401


# =====================================================================
# create-admin CLI
# =====================================================================
class TestCreateAdminCommand:
    def test_create_admin(self, app):
        runner = app.test_cli_runner()
        result = runner.invoke(args=["create-admin", "--name", "Site Admin", "--email", "Admin@College.edu"],
                               input="AdminPass123\nAdminPass123\n")
        assert result.exit_code == 0, result.output
        user = fetch_user(app, "admin@college.edu")
        assert user["role"] == "admin"
        assert user["student_id"] is None
        assert check_password_hash(user["password_hash"], "AdminPass123")

    def test_create_admin_rejects_weak_password(self, app):
        result = app.test_cli_runner().invoke(
            args=["create-admin", "--name", "Site Admin", "--email", "admin@college.edu"],
            input="weak\nweak\n")
        assert result.exit_code != 0
        assert "Password must be 8-128 characters long." in result.output
        assert fetch_user(app, "admin@college.edu") is None

    def test_create_admin_rejects_duplicate_email(self, app):
        create_user_direct(app, "admin@college.edu", role="admin")
        result = app.test_cli_runner().invoke(
            args=["create-admin", "--name", "Other Admin", "--email", "admin@college.edu"],
            input="AdminPass123\nAdminPass123\n")
        assert result.exit_code != 0
        assert "already exists" in result.output
