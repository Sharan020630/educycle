"""Shared pytest fixtures.

SAFETY: every test runs against the TEST database only (TEST_DB_NAME,
default `educycle_test`). The suite refuses to start if that name does not
end in "_test" or equals the real database name, so the real `educycle`
database can never be reset by the tests.
"""
import os
import re

import pytest
from flask import Blueprint, g
from werkzeug.security import generate_password_hash

from app import create_app
from config import BASE_DIR, Config, TestingConfig
from utils import db
from utils.auth import admin_required, login_required

DEFAULT_PASSWORD = "Passw0rd123"


def _assert_safe_test_database(name):
    if not name or not name.endswith("_test") or name == Config.DB_NAME:
        raise RuntimeError(
            f"Refusing to run tests against database '{name}'. "
            "TEST_DB_NAME must end with '_test' and differ from DB_NAME."
        )


# Test-only routes used to exercise the route guards before real protected pages exist
guard_bp = Blueprint("guard_test", __name__)


@guard_bp.route("/_test/protected")
@login_required
def protected():
    return f"protected-ok:{g.user['user_id']}"


@guard_bp.route("/_test/admin-only")
@admin_required
def admin_only():
    return "admin-ok"


def _rebuild_test_database(app):
    with app.app_context():
        conn = db.get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT DATABASE() AS name")
            current = cur.fetchone()["name"]
            _assert_safe_test_database(current)  # double check on the live connection

            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            cur.execute(
                "SELECT table_name AS t FROM information_schema.tables WHERE table_schema = DATABASE()"
            )
            for row in cur.fetchall():
                if not re.fullmatch(r"[A-Za-z0-9_]+", row["t"]):
                    raise RuntimeError(f"Unexpected table name {row['t']!r}")
                cur.execute(f"DROP TABLE `{row['t']}`")
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        db.run_sql_file(os.path.join(BASE_DIR, "database", "schema.sql"), conn)
        db.run_sql_file(os.path.join(BASE_DIR, "database", "seed.sql"), conn)


def _make_app(config_class, upload_dir):
    _assert_safe_test_database(config_class.DB_NAME)
    app = create_app(config_class)
    app.config["UPLOAD_FOLDER"] = str(upload_dir)  # test images never land in static/uploads
    app.register_blueprint(guard_bp)
    return app


@pytest.fixture(scope="session")
def upload_dir(tmp_path_factory):
    return tmp_path_factory.mktemp("uploads")


@pytest.fixture(scope="session")
def app(upload_dir):
    app = _make_app(TestingConfig, upload_dir)
    _rebuild_test_database(app)
    yield app


class CsrfTestingConfig(TestingConfig):
    WTF_CSRF_ENABLED = True


@pytest.fixture(scope="session")
def csrf_app(app, upload_dir):  # depends on `app` so the database is already built
    return _make_app(CsrfTestingConfig, upload_dir)


@pytest.fixture(autouse=True)
def clean_tables(app):
    """Empty every table except categories before each test."""
    with app.app_context():
        conn = db.get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT DATABASE() AS name")
            _assert_safe_test_database(cur.fetchone()["name"])
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            for table in ("admin_actions", "notifications", "transaction_status_history", "transactions",
                          "request_status_history", "requests", "resources", "users"):
                cur.execute(f"TRUNCATE TABLE `{table}`")
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    yield


@pytest.fixture()
def client(app):
    return app.test_client()


# ---------------------------------------------------------------- helpers
def registration_data(**overrides):
    data = {
        "full_name": "Asha Rao",
        "email": "asha@college.edu",
        "student_id": "1RV21CS001",
        "college_name": "RV College of Engineering",
        "department": "Computer Science",
        "semester": "5",
        "phone": "9876543210",
        "password": DEFAULT_PASSWORD,
        "confirm_password": DEFAULT_PASSWORD,
    }
    data.update(overrides)
    return data


def register(client, **overrides):
    return client.post("/register", data=registration_data(**overrides))


def login(client, identifier="asha@college.edu", password=DEFAULT_PASSWORD, remember=False, next_url=None):
    data = {"identifier": identifier, "password": password}
    if remember:
        data["remember"] = "1"
    if next_url is not None:
        data["next"] = next_url
    return client.post("/login", data=data)


def fetch_user(app, email):
    with app.app_context():
        return db.query_one("SELECT * FROM users WHERE email = %s", (email,))


def run_sql(app, sql, params=()):
    with app.app_context():
        return db.execute(sql, params)


def login_as(client, app, email, role="student", status="active"):
    """Create a user directly and log the client in. Returns the user_id."""
    user_id = create_user_direct(app, email, role=role, status=status)
    resp = login(client, identifier=email)
    assert resp.status_code == 302, "test login failed"
    return user_id


def make_resource(app, owner_id, **overrides):
    """Insert a listing directly. Defaults to an available 'sell' textbook."""
    row = {
        "category_id": 1, "title": "Engineering Mathematics", "description": "Second edition, good condition.",
        "resource_condition": "good", "transaction_type": "sell", "price": 250,
        "borrowing_duration": None, "exchange_requirement": None, "donation_availability": None,
        "pickup_location": "Main library", "availability_status": "available", "is_active": 1,
        "deactivated_reason": None, "image_path": None, "created_at": None,
    }
    row.update(overrides)
    if row["created_at"] is None:
        row.pop("created_at")
    columns = ["owner_id"] + list(row)
    with app.app_context():
        resource_id, _ = db.execute(
            f"INSERT INTO resources ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})",
            tuple([owner_id] + list(row.values())),
        )
        return resource_id


def make_request(app, resource_id, requester_id, owner_id, status="pending", request_type="sell",
                 message=None, with_history=False):
    """Insert a request directly (borrow/exchange get the fields their CHECK constraints require)."""
    from datetime import date, timedelta
    return_date = date.today() + timedelta(days=7) if request_type == "borrow" else None
    offered = "A book in exchange" if request_type == "exchange" else None
    with app.app_context():
        request_id, _ = db.execute(
            "INSERT INTO requests (resource_id, requester_id, owner_id, request_type, request_status, "
            "message, offered_resource_description, requested_return_date) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (resource_id, requester_id, owner_id, request_type, status, message, offered, return_date),
        )
        if with_history:
            db.execute("INSERT INTO request_status_history (request_id, old_status, new_status, changed_by, note) "
                       "VALUES (%s, NULL, 'pending', %s, 'Request sent')", (request_id, requester_id))
        return request_id


def image_bytes(fmt="PNG", size=(64, 48), color=(30, 58, 138), exif=None):
    import io
    from PIL import Image
    buffer = io.BytesIO()
    img = Image.new("RGB", size, color)
    options = {"exif": exif} if exif is not None else {}
    img.save(buffer, format=fmt, **options)
    return buffer.getvalue()


def create_user_direct(app, email, role="student", status="active", password=DEFAULT_PASSWORD, student_id=None):
    """Insert a user without going through the HTTP layer."""
    with app.app_context():
        if role == "admin":
            user_id, _ = db.execute(
                "INSERT INTO users (full_name, email, password_hash, role, account_status) "
                "VALUES ('Admin User', %s, %s, 'admin', %s)",
                (email, generate_password_hash(password), status),
            )
        else:
            user_id, _ = db.execute(
                "INSERT INTO users (full_name, email, student_id, college_name, department, semester, "
                "phone, password_hash, role, account_status) "
                "VALUES ('Test Student', %s, %s, 'Test College', 'CSE', 3, '9876500000', %s, 'student', %s)",
                (email, student_id or ("S" + str(abs(hash(email)))[:8]), generate_password_hash(password), status),
            )
        return user_id
