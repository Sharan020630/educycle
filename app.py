"""EduCycle application factory.

Run the development server with:   flask run
CLI helpers:                        flask init-db | flask check-db | flask create-admin
"""
import os
from datetime import datetime

import click
import pymysql
from flask import Flask, current_app, g, render_template, request
from flask_wtf.csrf import CSRFError, CSRFProtect

from config import BASE_DIR, Config
from utils import db
from utils.auth import load_logged_in_user
from utils.formatting import register_filters

csrf = CSRFProtect()

EXPECTED_TABLES = (
    "users", "categories", "resources", "requests", "request_status_history",
    "transactions", "notifications", "admin_actions",
)

ERROR_PAGES = {
    400: ("Bad request", "The request could not be understood. Please go back and try again."),
    403: ("Access denied", "You do not have permission to view this page."),
    404: ("Page not found", "The page you are looking for does not exist or has been removed."),
    413: ("File too large", "The uploaded file is too large. Images must be 5 MB or smaller."),
    500: ("Something went wrong", "An unexpected error occurred. Please try again in a moment."),
    503: ("Service unavailable", "EduCycle cannot reach its database right now. Please try again shortly."),
}


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    if not app.config.get("SECRET_KEY"):
        raise RuntimeError(
            "SECRET_KEY is not set. Copy .env.example to .env and set SECRET_KEY "
            "(see README, 'Configure environment')."
        )

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    csrf.init_app(app)
    db.init_app(app)
    app.before_request(load_logged_in_user)
    register_filters(app)
    _register_blueprints(app)
    _register_template_helpers(app)
    _register_error_handlers(app)
    _register_security_headers(app)
    _register_cli(app)
    return app


def _register_blueprints(app):
    from routes.auth import bp as auth_bp
    from routes.dashboard import bp as dashboard_bp
    from routes.main import bp as main_bp
    from routes.notifications import bp as notifications_bp
    from routes.requests import bp as requests_bp
    from routes.resources import bp as resources_bp
    from routes.transactions import bp as transactions_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(resources_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(requests_bp)
    app.register_blueprint(transactions_bp)
    app.register_blueprint(notifications_bp)


def _register_template_helpers(app):
    @app.context_processor
    def inject_globals():
        user = g.get("user")
        pending_incoming = unread_notifications = 0
        if user is not None:
            try:
                row = db.query_one(
                    "SELECT (SELECT COUNT(*) FROM requests WHERE owner_id = %s AND request_status = 'pending') AS p, "
                    "       (SELECT COUNT(*) FROM notifications WHERE user_id = %s AND is_read = 0) AS n",
                    (user["user_id"], user["user_id"]),
                )
                pending_incoming = int(row["p"] or 0) if user["role"] == "student" else 0
                unread_notifications = int(row["n"] or 0)
            except pymysql.MySQLError:
                pass  # never break page rendering (e.g. on the 503 error page)
        return {
            "current_user": user,
            "pending_incoming": pending_incoming,
            "unread_notifications": unread_notifications,
            "current_year": datetime.now().year,
            "endpoint_exists": lambda name: name in current_app.view_functions,
            "app_tagline": "Share Knowledge. Reuse Resources. Grow Together.",
        }


def _render_error(code):
    title, message = ERROR_PAGES.get(code, ERROR_PAGES[500])
    return render_template("errors/error.html", code=code, title=title, message=message), code


def _register_error_handlers(app):
    for code in (400, 403, 404, 413, 500):
        app.register_error_handler(code, lambda _e, c=code: _render_error(c))

    @app.errorhandler(CSRFError)
    def handle_csrf_error(_e):
        title = "Form expired"
        message = "Your form session expired or the request was not trusted. Please reload the page and try again."
        return render_template("errors/error.html", code=400, title=title, message=message), 400

    @app.errorhandler(pymysql.err.OperationalError)
    def handle_db_down(e):
        app.logger.error("Database connection error: %s", e)
        return _render_error(503)


def _register_security_headers(app):
    @app.after_request
    def set_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        # Pages that show private data must not be cached by the browser
        if request.endpoint and not request.endpoint.startswith(("static", "main.")):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def _register_cli(app):
    @app.cli.command("init-db")
    def init_db_command():
        """Create all tables (safe to re-run) and load the seed categories."""
        schema = os.path.join(BASE_DIR, "database", "schema.sql")
        seed = os.path.join(BASE_DIR, "database", "seed.sql")
        try:
            conn = db.get_db()
            n_schema = db.run_sql_file(schema, conn)
            n_seed = db.run_sql_file(seed, conn)
        except pymysql.MySQLError as exc:
            raise click.ClickException(f"Database initialisation failed: {exc}") from exc
        click.echo(f"Schema applied ({n_schema} statements) and seed loaded ({n_seed} statements) "
                   f"in database '{current_app.config['DB_NAME']}'.")

    @app.cli.command("check-db")
    def check_db_command():
        """Verify the connection, user privileges and table layout."""
        try:
            info = db.query_one("SELECT VERSION() AS version, CURRENT_USER() AS user, DATABASE() AS db")
            rows = db.query_all(
                "SELECT table_name AS name FROM information_schema.tables "
                "WHERE table_schema = DATABASE() ORDER BY table_name"
            )
        except pymysql.MySQLError as exc:
            raise click.ClickException(f"Cannot connect: {exc}") from exc

        click.echo(f"Connected to MySQL {info['version']} as {info['user']}, database '{info['db']}'.")
        present = {r["name"] for r in rows}
        missing = [t for t in EXPECTED_TABLES if t not in present]
        for table in EXPECTED_TABLES:
            if table in present:
                # Table names come from the fixed EXPECTED_TABLES tuple, never user input
                count = db.query_scalar(f"SELECT COUNT(*) FROM `{table}`")
                click.echo(f"  [ok] {table:<24} {count} rows")
            else:
                click.echo(f"  [missing] {table}")
        if missing:
            raise click.ClickException("Some tables are missing. Run: flask init-db")

        from utils.migrations import pending_migrations

        pending = pending_migrations()
        for migration in pending:
            click.echo(f"  [pending migration] {migration['id']}: {migration['description']}")
        if pending:
            raise click.ClickException("Schema is out of date. Run: flask migrate-db")
        click.echo("Database looks good.")

    @app.cli.command("migrate-db")
    def migrate_db_command():
        """Apply pending schema migrations (safe to re-run; never deletes data)."""
        from utils.migrations import apply_pending

        try:
            applied = apply_pending()
        except pymysql.MySQLError as exc:
            raise click.ClickException(f"Migration failed: {exc}") from exc
        db_name = current_app.config["DB_NAME"]
        if applied:
            for migration_id in applied:
                click.echo(f"Applied {migration_id} to database '{db_name}'.")
        else:
            click.echo(f"Database '{db_name}' is already up to date. Nothing to apply.")

    @app.cli.command("create-admin")
    @click.option("--name", prompt="Full name", help="Administrator's full name")
    @click.option("--email", prompt="Email", help="Administrator's login email")
    @click.password_option(help="Password (prompted twice, hidden)")
    def create_admin_command(name, email, password):
        """Create an administrator account (the only way to create one)."""
        from services.auth_service import AccountValidationError, create_admin

        try:
            user_id = create_admin(name, email, password)
        except AccountValidationError as exc:
            raise click.ClickException(" ".join(exc.errors.values())) from exc
        except pymysql.MySQLError as exc:
            raise click.ClickException(f"Database error: {exc}") from exc
        click.echo(f"Administrator '{email.strip().lower()}' created (user_id {user_id}). "
                   "Log in at /login with this email.")


if __name__ == "__main__":
    create_app().run()
