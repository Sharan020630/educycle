"""One-time MySQL setup for EduCycle.

Run from the project folder, in YOUR terminal:

    .venv\\Scripts\\python.exe scripts\\setup_mysql.py

What it does:
  1. Asks for the MySQL root password (hidden input, used once, never stored).
  2. Asks for a password for the new 'educycle_app' user, or generates one.
  3. Creates the `educycle` and `educycle_test` databases.
  4. Creates the least-privilege 'educycle_app' user and grants access to
     those two databases only.
  5. Writes DB_USER / DB_PASSWORD (and a SECRET_KEY if missing) into .env.

The root password is never written anywhere.
"""
import argparse
import getpass
import os
import re
import secrets
import shutil
import string
import sys

import pymysql

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(PROJECT_DIR, ".env")
ENV_EXAMPLE_PATH = os.path.join(PROJECT_DIR, ".env.example")
APP_USER = "educycle_app"
APP_HOSTS = ("localhost", "127.0.0.1")


def ask_secret(prompt):
    """Hidden prompt in a real terminal; plain line read when input is piped."""
    if sys.stdin.isatty():
        return getpass.getpass(prompt)
    print(prompt, end="", flush=True)
    # PowerShell pipes may prefix a byte-order mark; it is never part of a password
    return sys.stdin.readline().lstrip("﻿").rstrip("\r\n")


def generate_password(length=24):
    alphabet = string.ascii_letters + string.digits + "-_.@#%"
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(length))
        if (any(c.islower() for c in pwd) and any(c.isupper() for c in pwd)
                and any(c.isdigit() for c in pwd)):
            return pwd


def update_env_file(values):
    """Set KEY=value lines in .env (created from .env.example if missing)."""
    if not os.path.exists(ENV_PATH):
        shutil.copyfile(ENV_EXAMPLE_PATH, ENV_PATH)
        print("Created .env from .env.example")
    with open(ENV_PATH, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    for key, value in values.items():
        # Single-quoted dotenv values are taken literally (no '#' comments, no escapes)
        if not re.fullmatch(r"[A-Za-z0-9_.\-@]*", value):
            value = f"'{value}'"
        pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
        for i, line in enumerate(lines):
            if pattern.match(line):
                lines[i] = f"{key}={value}"
                break
        else:
            lines.append(f"{key}={value}")
    with open(ENV_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def read_env_value(key):
    if not os.path.exists(ENV_PATH):
        return ""
    with open(ENV_PATH, encoding="utf-8") as fh:
        for line in fh:
            if line.strip().startswith(f"{key}="):
                return line.split("=", 1)[1].strip()
    return ""


def main():
    global ENV_PATH
    parser = argparse.ArgumentParser(description="Create the EduCycle MySQL databases and app user.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3306)
    parser.add_argument("--admin-user", default="root", help="MySQL administrative account (default: root)")
    parser.add_argument("--db-name", default="educycle")
    parser.add_argument("--test-db-name", default="educycle_test")
    parser.add_argument("--env-file", default=ENV_PATH, help="dotenv file to update (default: project .env)")
    args = parser.parse_args()
    ENV_PATH = os.path.abspath(args.env_file)

    print(f"EduCycle MySQL setup - server {args.host}:{args.port}\n")
    admin_password = ask_secret(f"MySQL password for '{args.admin_user}' (input hidden): ")

    try:
        conn = pymysql.connect(host=args.host, port=args.port, user=args.admin_user,
                               password=admin_password, autocommit=True, connect_timeout=5)
    except pymysql.MySQLError as exc:
        sys.exit(f"\nCould not connect as '{args.admin_user}': {exc}\n"
                 "Check that the MySQL80 service is running and the password is correct.")
    finally:
        admin_password = None  # drop the reference as soon as it is no longer needed

    app_password = ask_secret(
        f"Password for the new '{APP_USER}' user (press Enter to generate a strong one): "
    )
    if not app_password:
        app_password = generate_password()
        print("Generated a strong random password (it will be saved only in .env).")
    elif len(app_password) < 12:
        sys.exit("Please use at least 12 characters for the application password.")
    elif "'" in app_password or "\\" in app_password:
        sys.exit("Please avoid single quotes and backslashes in the application password.")

    for name in (args.db_name, args.test_db_name):
        if not re.fullmatch(r"[A-Za-z0-9_]+", name):
            sys.exit(f"Invalid database name: {name}")

    # DROP is deliberately not granted on the real database (least privilege)
    app_privs = "SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES"
    with conn.cursor() as cur:
        # Identifiers cannot be parameterised; they are validated above / constants.
        for name in (args.db_name, args.test_db_name):
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{name}` "
                        "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
        for host in APP_HOSTS:
            cur.execute("CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s", (APP_USER, host, app_password))
            cur.execute("ALTER USER %s@%s IDENTIFIED BY %s", (APP_USER, host, app_password))
            cur.execute(f"GRANT {app_privs} ON `{args.db_name}`.* TO %s@%s", (APP_USER, host))
            # Clean up DROP granted by earlier versions of this script (MySQL 8.0.30+)
            cur.execute(f"REVOKE IF EXISTS DROP ON `{args.db_name}`.* FROM %s@%s", (APP_USER, host))
            cur.execute(f"GRANT ALL PRIVILEGES ON `{args.test_db_name}`.* TO %s@%s", (APP_USER, host))
        cur.execute("FLUSH PRIVILEGES")
    conn.close()
    print(f"Databases '{args.db_name}' and '{args.test_db_name}' are ready.")
    print(f"User '{APP_USER}' created for hosts: {', '.join(APP_HOSTS)}.")

    # Verify the new account can actually log in before touching .env
    try:
        check = pymysql.connect(host=args.host, port=args.port, user=APP_USER,
                                password=app_password, database=args.db_name, connect_timeout=5)
        check.close()
    except pymysql.MySQLError as exc:
        sys.exit(f"The new user could not log in: {exc}")
    print(f"Verified: '{APP_USER}' can log in to '{args.db_name}'.")

    values = {
        "DB_HOST": args.host,
        "DB_PORT": str(args.port),
        "DB_NAME": args.db_name,
        "DB_USER": APP_USER,
        "DB_PASSWORD": app_password,
        "TEST_DB_NAME": args.test_db_name,
    }
    if not read_env_value("SECRET_KEY"):
        values["SECRET_KEY"] = secrets.token_hex(32)
    update_env_file(values)
    print("Saved connection settings to .env (this file is git-ignored).")
    print("\nNext step:  flask init-db   (creates the tables and categories)")


if __name__ == "__main__":
    main()
