"""Server-side input validation.

Every validator returns (clean_value, error_message). error_message is None
when the value is valid. Browser-side checks exist only for convenience;
these functions are the authority.
"""
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+"
    r"@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)
STUDENT_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9/-]{2,29}$")
# Indian mobile: optional +91 / 91 / 0 prefix, then 10 digits starting with 6-9
PHONE_RE = re.compile(r"^(?:\+?91|0)?([6-9]\d{9})$")
NAME_EXTRA_CHARS = set(" .'-")

SEMESTER_MIN, SEMESTER_MAX = 1, 8
PASSWORD_MIN, PASSWORD_MAX = 8, 128
PASSWORD_RULE_TEXT = "At least 8 characters, including at least one letter and one number."


def _text(raw):
    """Normalise a form value: str, trimmed, inner whitespace collapsed."""
    if raw is None:
        return ""
    return " ".join(str(raw).split())


def validate_required_text(raw, label, min_len=1, max_len=255):
    value = _text(raw)
    if not value:
        return value, f"{label} is required."
    if len(value) < min_len:
        return value, f"{label} must be at least {min_len} characters."
    if len(value) > max_len:
        return value, f"{label} must be at most {max_len} characters."
    return value, None


def validate_full_name(raw):
    value, error = validate_required_text(raw, "Full name", min_len=2, max_len=100)
    if error:
        return value, error
    if not all(ch.isalpha() or ch in NAME_EXTRA_CHARS for ch in value) or not any(ch.isalpha() for ch in value):
        return value, "Full name may contain only letters, spaces, dots, apostrophes and hyphens."
    return value, None


def validate_email(raw):
    value = _text(raw).lower()
    if not value:
        return value, "Email address is required."
    if len(value) > 255 or not EMAIL_RE.match(value):
        return value, "Enter a valid email address, for example name@college.edu."
    return value, None


def validate_student_id(raw):
    value = _text(raw).upper().replace(" ", "")
    if not value:
        return value, "Student ID / USN is required."
    if not STUDENT_ID_RE.match(value):
        return value, "Student ID must be 3-30 characters: letters, numbers, '-' or '/'."
    return value, None


def validate_semester(raw):
    value = _text(raw)
    if not value:
        return None, "Please select your semester."
    if not value.isdigit() or not SEMESTER_MIN <= int(value) <= SEMESTER_MAX:
        return None, f"Semester must be between {SEMESTER_MIN} and {SEMESTER_MAX}."
    return int(value), None


def validate_phone(raw):
    value = re.sub(r"[\s\-()]", "", _text(raw))
    if not value:
        return value, "Phone number is required."
    match = PHONE_RE.match(value)
    if not match:
        return value, "Enter a valid 10-digit Indian mobile number (optionally starting with +91)."
    return match.group(1), None


def validate_new_password(password, confirm):
    password = password or ""
    if not password:
        return None, "Password is required."
    if len(password) < PASSWORD_MIN or len(password) > PASSWORD_MAX:
        return None, f"Password must be {PASSWORD_MIN}-{PASSWORD_MAX} characters long."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return None, "Password must include at least one letter and one number."
    if confirm is not None and password != confirm:
        return None, "Passwords do not match."
    return password, None


def validate_registration(form):
    """Validate the registration form. Returns (data, errors)."""
    data, errors = {}, {}

    def take(field, result):
        value, error = result
        data[field] = value
        if error:
            errors[field] = error

    take("full_name", validate_full_name(form.get("full_name")))
    take("email", validate_email(form.get("email")))
    take("student_id", validate_student_id(form.get("student_id")))
    take("college_name", validate_required_text(form.get("college_name"), "College name", 2, 150))
    take("department", validate_required_text(form.get("department"), "Department", 2, 100))
    take("semester", validate_semester(form.get("semester")))
    take("phone", validate_phone(form.get("phone")))

    password, pw_error = validate_new_password(form.get("password"), form.get("confirm_password"))
    data["password"] = password
    if pw_error:
        target = "confirm_password" if pw_error == "Passwords do not match." else "password"
        errors[target] = pw_error
    return data, errors


# ---------------------------------------------------------------------------
# Resource listings
# ---------------------------------------------------------------------------
CONDITIONS = ("new", "like_new", "good", "acceptable")
TRANSACTION_TYPES = ("sell", "borrow", "exchange", "donate")
CONTACT_PREFERENCES = ("in_app", "email", "phone")
OWNER_SETTABLE_AVAILABILITY = ("available", "unavailable")  # reserved/lent are set by the system

PRICE_MIN, PRICE_MAX = Decimal("1"), Decimal("100000")
BORROW_DAYS_MIN, BORROW_DAYS_MAX = 1, 365


def _multiline(raw):
    """Trim and normalise line endings but keep paragraphs (for descriptions)."""
    if raw is None:
        return ""
    text = str(raw).replace("\r\n", "\n").replace("\r", "\n").strip()
    return re.sub(r"\n{3,}", "\n\n", text)


def validate_optional_multiline(raw, label, max_len):
    value = _multiline(raw)
    if len(value) > max_len:
        return value, f"{label} must be at most {max_len} characters."
    return (value or None), None


def validate_choice(raw, allowed, message):
    value = _text(raw)
    if value not in allowed:
        return None, message
    return value, None


def validate_price(raw):
    value = _text(raw).replace(",", "")
    if not value:
        return None, "Selling price is required for items you sell."
    try:
        price = Decimal(value)
    except InvalidOperation:
        return None, "Enter the price as a number, for example 250 or 249.50."
    if not price.is_finite() or price.as_tuple().exponent < -2:
        return None, "Price can have at most 2 decimal places."
    if price < PRICE_MIN or price > PRICE_MAX:
        return None, f"Price must be between ₹{PRICE_MIN:,} and ₹{PRICE_MAX:,}."
    return price.quantize(Decimal("0.01")), None


def validate_borrow_days(raw):
    value = _text(raw)
    if not value:
        return None, "Borrowing duration is required for items you lend."
    if not value.isdigit() or not BORROW_DAYS_MIN <= int(value) <= BORROW_DAYS_MAX:
        return None, f"Borrowing duration must be {BORROW_DAYS_MIN}-{BORROW_DAYS_MAX} days."
    return int(value), None


def validate_return_date(raw, today=None):
    """Optional latest return date for a lendable item: after today, within a year."""
    value = _text(raw)
    if not value:
        return None, None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None, "Enter the return date as a valid date."
    today = today or date.today()
    if parsed <= today:
        return None, "The expected return date must be in the future."
    if parsed > today + timedelta(days=365):
        return None, "The expected return date must be within one year."
    return parsed, None


def validate_resource(form, category_ids):
    """Validate the add/edit listing form. Returns (data, errors).

    Fields that do not belong to the chosen transaction type are set to None,
    so switching a listing from 'sell' to 'donate' clears its price, etc.
    """
    data, errors = {}, {}

    def take(field, result):
        value, error = result
        data[field] = value
        if error:
            errors[field] = error

    take("title", validate_required_text(form.get("title"), "Title", 3, 150))

    category_raw = _text(form.get("category_id"))
    if category_raw.isdigit() and int(category_raw) in category_ids:
        data["category_id"] = int(category_raw)
    else:
        data["category_id"] = None
        errors["category_id"] = "Please choose a category."

    description = _multiline(form.get("description"))
    data["description"] = description
    if len(description) < 10:
        errors["description"] = "Description must be at least 10 characters."
    elif len(description) > 5000:
        errors["description"] = "Description must be at most 5000 characters."

    take("resource_condition", validate_choice(form.get("resource_condition"), CONDITIONS,
                                               "Please choose the condition."))
    take("transaction_type", validate_choice(form.get("transaction_type"), TRANSACTION_TYPES,
                                             "Please choose how you want to share this resource."))
    take("pickup_location", validate_required_text(form.get("pickup_location"), "Pickup location", 3, 150))
    take("availability_status", validate_choice(form.get("availability_status") or "available",
                                                OWNER_SETTABLE_AVAILABILITY, "Please choose the availability."))
    take("contact_preference", validate_choice(form.get("contact_preference") or "in_app",
                                               CONTACT_PREFERENCES, "Please choose a contact preference."))

    for field in ("price", "borrowing_duration", "expected_return_date", "exchange_requirement",
                  "exchange_details", "donation_availability", "collection_details"):
        data[field] = None

    kind = data["transaction_type"]
    if kind == "sell":
        take("price", validate_price(form.get("price")))
    elif kind == "borrow":
        take("borrowing_duration", validate_borrow_days(form.get("borrowing_duration")))
        take("expected_return_date", validate_return_date(form.get("expected_return_date")))
    elif kind == "exchange":
        take("exchange_requirement", validate_required_text(
            form.get("exchange_requirement"), "Item wanted in exchange", 3, 255))
        take("exchange_details", validate_optional_multiline(
            form.get("exchange_details"), "Exchange details", 2000))
    elif kind == "donate":
        take("donation_availability", validate_required_text(
            form.get("donation_availability"), "Donation availability", 3, 150))
        take("collection_details", validate_optional_multiline(
            form.get("collection_details"), "Collection details", 2000))
    return data, errors


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
REQUEST_MESSAGE_MAX = 500
OFFER_MIN, OFFER_MAX = 3, 500


def latest_allowed_return_date(resource, today=None):
    """Last date a borrower may propose: today + duration, capped by the owner's latest date."""
    today = today or date.today()
    latest = today + timedelta(days=int(resource["borrowing_duration"] or 1))
    if resource.get("expected_return_date") and resource["expected_return_date"] < latest:
        latest = resource["expected_return_date"]
    return latest


def validate_request(form, resource, today=None):
    """Validate a request for `resource` (needs transaction_type, borrowing_duration,
    expected_return_date). Returns (data, errors)."""
    today = today or date.today()
    data = {"message": None, "offered_resource_description": None, "requested_return_date": None}
    errors = {}

    message = _multiline(form.get("message"))
    if len(message) > REQUEST_MESSAGE_MAX:
        errors["message"] = f"Message must be at most {REQUEST_MESSAGE_MAX} characters."
    data["message"] = message or None

    kind = resource["transaction_type"]
    if kind == "borrow":
        raw = _text(form.get("requested_return_date"))
        latest = latest_allowed_return_date(resource, today)
        if not raw:
            errors["requested_return_date"] = "Please choose the date you will return it by."
        else:
            try:
                proposed = date.fromisoformat(raw)
            except ValueError:
                errors["requested_return_date"] = "Enter the return date as a valid date."
            else:
                if proposed <= today:
                    errors["requested_return_date"] = "The return date must be in the future."
                elif proposed > latest:
                    errors["requested_return_date"] = (
                        f"The return date must be on or before {latest.strftime('%d %b %Y')}."
                    )
                else:
                    data["requested_return_date"] = proposed
    elif kind == "exchange":
        offered = _multiline(form.get("offered_resource_description"))
        if len(offered) < OFFER_MIN:
            errors["offered_resource_description"] = "Describe the resource you are offering in exchange."
        elif len(offered) > OFFER_MAX:
            errors["offered_resource_description"] = f"Offer description must be at most {OFFER_MAX} characters."
        else:
            data["offered_resource_description"] = offered
    return data, errors


def validate_login(form):
    """Validate presence/size only; credentials are checked by auth_service."""
    identifier = _text(form.get("identifier"))
    password = form.get("password") or ""
    errors = {}
    if not identifier:
        errors["identifier"] = "Enter your email or student ID."
    elif len(identifier) > 255:
        errors["identifier"] = "That email or student ID is too long."
    if not password:
        errors["password"] = "Enter your password."
    return {"identifier": identifier, "password": password}, errors
