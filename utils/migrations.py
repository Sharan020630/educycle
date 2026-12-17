"""Small, explicit schema migrations for databases created before a change.

Each migration has a read-only check that tells whether it is already
applied, so `flask migrate-db` can be run any number of times. New installs
get the final schema directly from database/schema.sql.
"""
import os

from config import BASE_DIR
from utils import db

MIGRATIONS_DIR = os.path.join(BASE_DIR, "database", "migrations")


def _column_exists(table, column):
    return db.query_scalar(
        "SELECT COUNT(*) FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = %s AND column_name = %s",
        (table, column),
    ) > 0


def _table_exists(table):
    return db.query_scalar(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = %s",
        (table,),
    ) > 0


MIGRATIONS = (
    {
        "id": "001_requests_return_date",
        "description": "Add requests.requested_return_date (borrow requests)",
        "file": "001_requests_return_date.sql",
        "is_applied": lambda: _column_exists("requests", "requested_return_date"),
    },
    {
        "id": "002_transaction_history",
        "description": "Create transaction_status_history (transaction steps)",
        "file": "002_transaction_history.sql",
        "is_applied": lambda: _table_exists("transaction_status_history"),
    },
)


def pending_migrations():
    return [m for m in MIGRATIONS if not m["is_applied"]()]


def apply_pending():
    """Apply every pending migration in order. Returns the list of applied ids."""
    applied = []
    for migration in pending_migrations():
        db.run_sql_file(os.path.join(MIGRATIONS_DIR, migration["file"]))
        applied.append(migration["id"])
    return applied
