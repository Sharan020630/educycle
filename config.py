"""Application configuration, loaded from environment variables / .env."""
import os
from datetime import timedelta

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "")

    # Database (dedicated application user, never root).
    # DB_* wins; otherwise the MYSQL* variables Railway's MySQL service provides are used.
    DB_HOST = os.environ.get("DB_HOST") or os.environ.get("MYSQLHOST", "127.0.0.1")
    DB_PORT = int(os.environ.get("DB_PORT") or os.environ.get("MYSQLPORT", "3306"))
    DB_NAME = os.environ.get("DB_NAME") or os.environ.get("MYSQLDATABASE", "educycle")
    DB_USER = os.environ.get("DB_USER") or os.environ.get("MYSQLUSER", "educycle_app")
    DB_PASSWORD = os.environ.get("DB_PASSWORD") or os.environ.get("MYSQLPASSWORD", "")

    # Uploads: images are validated to 5 MB; the request limit leaves room for form fields
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
    MAX_IMAGE_BYTES = 5 * 1024 * 1024
    MAX_CONTENT_LENGTH = 6 * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

    # Sessions
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE")
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)  # used only when "Remember me" is ticked

    # CSRF tokens stay valid for the life of the session
    WTF_CSRF_TIME_LIMIT = None

    RESOURCES_PER_PAGE = 12
    TESTING = False

    # Footer contact details (optional; hidden when empty)
    CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "")
    CONTACT_PHONE = os.environ.get("CONTACT_PHONE", "")
    CONTACT_ADDRESS = os.environ.get("CONTACT_ADDRESS", "")


class TestingConfig(Config):
    TESTING = True
    DB_NAME = os.environ.get("TEST_DB_NAME", "educycle_test")
    SECRET_KEY = os.environ.get("SECRET_KEY") or "test-secret-key-not-for-production"
    WTF_CSRF_ENABLED = False  # individual security tests re-enable it
