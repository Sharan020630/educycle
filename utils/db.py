"""MySQL connection handling.

One PyMySQL connection per request, stored on flask.g and closed on teardown.
Every helper takes SQL with %s placeholders plus a params tuple; values are
never formatted into SQL strings (prevents SQL injection).
"""
import re
from contextlib import contextmanager

import pymysql
from flask import current_app, g
from pymysql.cursors import DictCursor


def _connect(database=True):
    cfg = current_app.config
    return pymysql.connect(
        host=cfg["DB_HOST"],
        port=cfg["DB_PORT"],
        user=cfg["DB_USER"],
        password=cfg["DB_PASSWORD"],
        database=cfg["DB_NAME"] if database else None,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=True,
        connect_timeout=5,
    )


def get_db():
    """Return the connection for the current request, opening it if needed."""
    if "db" not in g:
        g.db = _connect()
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        try:
            conn.close()
        except pymysql.Error:
            pass


def query_one(sql, params=()):
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def query_all(sql, params=()):
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def query_scalar(sql, params=()):
    """Return the first column of the first row (or None)."""
    row = query_one(sql, params)
    if not row:
        return None
    return next(iter(row.values()))


def execute(sql, params=()):
    """Run an INSERT/UPDATE/DELETE outside an explicit transaction.

    Returns the cursor's lastrowid (INSERT) and rowcount as a tuple.
    """
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        return cur.lastrowid, cur.rowcount


@contextmanager
def transaction():
    """Group several statements atomically.

        with transaction() as cur:
            cur.execute("SELECT ... FOR UPDATE", (...))
            cur.execute("UPDATE ...", (...))

    Commits on success; rolls back and re-raises on any exception.
    """
    conn = get_db()
    conn.begin()
    try:
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


# ---------------------------------------------------------------------------
# SQL file runner (used by "flask init-db" and the test suite)
# ---------------------------------------------------------------------------
_LINE_COMMENT = re.compile(r"^\s*--.*$", re.MULTILINE)


def split_sql_statements(sql_text):
    """Split a schema/seed file into statements.

    The project's SQL files contain no procedures, triggers or semicolons
    inside string literals, so stripping line comments and splitting on ';'
    is sufficient and predictable.
    """
    cleaned = _LINE_COMMENT.sub("", sql_text)
    return [stmt.strip() for stmt in cleaned.split(";") if stmt.strip()]


def run_sql_file(path, conn=None):
    """Execute every statement in an SQL file. Returns the statement count."""
    with open(path, encoding="utf-8") as fh:
        statements = split_sql_statements(fh.read())
    conn = conn or get_db()
    with conn.cursor() as cur:
        for stmt in statements:
            cur.execute(stmt)
    return len(statements)


def init_app(app):
    app.teardown_appcontext(close_db)
