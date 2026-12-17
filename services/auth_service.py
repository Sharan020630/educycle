"""Authentication business logic: registration, login checks, admin creation."""
from functools import lru_cache

import pymysql
from werkzeug.security import check_password_hash, generate_password_hash

from models import user as user_model
from utils.validators import validate_email, validate_full_name, validate_new_password

INVALID_CREDENTIALS = "Invalid email/student ID or password."
ACCOUNT_SUSPENDED = "Your account has been suspended. Please contact the administrator."
DUPLICATE_EMAIL = "An account with this email already exists."
DUPLICATE_STUDENT_ID = "An account with this student ID already exists."

MAX_LOGIN_PASSWORD_LENGTH = 1024  # longer input cannot be a valid password; bound hashing cost


class AccountValidationError(Exception):
    """Raised with a {field: message} dict when account data is rejected."""

    def __init__(self, errors):
        super().__init__("; ".join(errors.values()))
        self.errors = errors


@lru_cache(maxsize=1)
def _dummy_hash():
    # Used to spend the same hashing time when the account does not exist,
    # so response timing does not reveal which emails/student IDs are registered.
    return generate_password_hash("educycle-timing-equaliser")


def _duplicate_errors_from_integrity(exc):
    """Map a MySQL duplicate-key error (1062) to field errors."""
    if exc.args and exc.args[0] == 1062:
        message = str(exc.args[1]) if len(exc.args) > 1 else ""
        if "uq_users_student_id" in message:
            return {"student_id": DUPLICATE_STUDENT_ID}
        if "uq_users_email" in message:
            return {"email": DUPLICATE_EMAIL}
    return None


def register_student(data):
    """Create a student account from validated registration data. Returns the new user_id."""
    errors = {}
    if user_model.email_exists(data["email"]):
        errors["email"] = DUPLICATE_EMAIL
    if user_model.student_id_exists(data["student_id"]):
        errors["student_id"] = DUPLICATE_STUDENT_ID
    if errors:
        raise AccountValidationError(errors)

    try:
        return user_model.create_student(
            full_name=data["full_name"],
            email=data["email"],
            student_id=data["student_id"],
            college_name=data["college_name"],
            department=data["department"],
            semester=data["semester"],
            phone=data["phone"],
            password_hash=generate_password_hash(data["password"]),
        )
    except pymysql.err.IntegrityError as exc:
        # Two simultaneous registrations can both pass the pre-check; the UNIQUE keys decide.
        mapped = _duplicate_errors_from_integrity(exc)
        if mapped:
            raise AccountValidationError(mapped) from exc
        raise


def authenticate(identifier, password):
    """Check credentials. Returns (user, None) on success or (None, error_message)."""
    identifier = (identifier or "").strip()
    password = (password or "")[:MAX_LOGIN_PASSWORD_LENGTH]

    if "@" in identifier:
        row = user_model.get_with_hash_by_email(identifier.lower())
    else:
        row = user_model.get_with_hash_by_student_id(identifier.upper())

    if row is None:
        check_password_hash(_dummy_hash(), password)
        return None, INVALID_CREDENTIALS
    if not check_password_hash(row["password_hash"], password):
        return None, INVALID_CREDENTIALS
    # Suspension is revealed only to someone who knows the correct password.
    if row["account_status"] != "active":
        return None, ACCOUNT_SUSPENDED

    user_model.update_last_login(row["user_id"])
    row.pop("password_hash", None)
    return row, None


def create_admin(full_name, email, password):
    """Create an administrator account (used by `flask create-admin`). Returns user_id."""
    errors = {}
    full_name, err = validate_full_name(full_name)
    if err:
        errors["full_name"] = err
    email, err = validate_email(email)
    if err:
        errors["email"] = err
    password, err = validate_new_password(password, None)
    if err:
        errors["password"] = err
    if not errors and user_model.email_exists(email):
        errors["email"] = DUPLICATE_EMAIL
    if errors:
        raise AccountValidationError(errors)

    try:
        return user_model.create_admin(full_name, email, generate_password_hash(password))
    except pymysql.err.IntegrityError as exc:
        mapped = _duplicate_errors_from_integrity(exc)
        if mapped:
            raise AccountValidationError(mapped) from exc
        raise
