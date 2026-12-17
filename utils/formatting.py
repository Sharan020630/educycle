"""Display labels for database enum codes and Jinja filters."""
from datetime import date, datetime

CONDITION_LABELS = {
    "new": "New",
    "like_new": "Like New",
    "good": "Good",
    "acceptable": "Acceptable",
}

TRANSACTION_TYPE_LABELS = {
    "sell": "Sell",
    "borrow": "Borrow",
    "exchange": "Exchange",
    "donate": "Donate",
}

TRANSACTION_TYPE_ICONS = {
    "sell": "tag",
    "borrow": "arrow-repeat",
    "exchange": "arrow-left-right",
    "donate": "gift",
}

AVAILABILITY_LABELS = {
    "available": "Available",
    "reserved": "Reserved",
    "lent": "On Loan",
    "unavailable": "Unavailable",
}

REQUEST_STATUS_LABELS = {
    "pending": "Pending",
    "accepted": "Accepted",
    "rejected": "Rejected",
    "cancelled": "Cancelled",
    "completed": "Completed",
}

TRANSACTION_STATUS_LABELS = {
    "in_progress": "In Progress",
    "return_pending": "Return Pending",
    "completed": "Completed",
    "cancelled": "Cancelled",
}

CONTACT_PREFERENCE_LABELS = {
    "in_app": "Through EduCycle requests",
    "email": "Email",
    "phone": "Phone",
}

# Bootstrap contextual colour per status code, used by the |status_class filter
STATUS_CLASSES = {
    "available": "success",
    "reserved": "warning",
    "lent": "info",
    "unavailable": "secondary",
    "pending": "warning",
    "accepted": "primary",
    "rejected": "danger",
    "cancelled": "secondary",
    "completed": "success",
    "in_progress": "primary",
    "return_pending": "info",
    "active": "success",
    "suspended": "danger",
}

ALL_LABELS = {}
for _mapping in (
    CONDITION_LABELS,
    TRANSACTION_TYPE_LABELS,
    AVAILABILITY_LABELS,
    REQUEST_STATUS_LABELS,
    TRANSACTION_STATUS_LABELS,
    CONTACT_PREFERENCE_LABELS,
):
    ALL_LABELS.update(_mapping)


def label(code):
    if code is None:
        return ""
    return ALL_LABELS.get(code, str(code).replace("_", " ").title())


def status_class(code):
    return STATUS_CLASSES.get(code, "secondary")


def money(value):
    if value is None:
        return ""
    return f"₹{value:,.2f}".replace(".00", "")


def date_fmt(value, fmt="%d %b %Y"):
    if not value:
        return ""
    if isinstance(value, (date, datetime)):
        return value.strftime(fmt)
    return str(value)


def datetime_fmt(value):
    return date_fmt(value, "%d %b %Y, %I:%M %p")


def register_filters(app):
    app.jinja_env.filters["label"] = label
    app.jinja_env.filters["status_class"] = status_class
    app.jinja_env.filters["money"] = money
    app.jinja_env.filters["date"] = date_fmt
    app.jinja_env.filters["datetime"] = datetime_fmt
