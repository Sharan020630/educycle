"""Data access for the users table.

`PUBLIC_COLUMNS` never includes password_hash; only the *_with_hash lookups,
used exclusively by the authentication service, return it.
"""
from utils.db import execute, query_one, query_scalar

PUBLIC_COLUMNS = (
    "user_id, full_name, email, student_id, college_name, department, semester, phone, "
    "role, account_status, last_login, created_at, updated_at"
)


def get_by_id(user_id):
    return query_one(f"SELECT {PUBLIC_COLUMNS} FROM users WHERE user_id = %s", (user_id,))


def get_with_hash_by_email(email):
    return query_one(
        f"SELECT {PUBLIC_COLUMNS}, password_hash FROM users WHERE email = %s", (email,)
    )


def get_with_hash_by_student_id(student_id):
    return query_one(
        f"SELECT {PUBLIC_COLUMNS}, password_hash FROM users WHERE student_id = %s", (student_id,)
    )


def email_exists(email):
    return query_scalar("SELECT COUNT(*) FROM users WHERE email = %s", (email,)) > 0


def student_id_exists(student_id):
    return query_scalar("SELECT COUNT(*) FROM users WHERE student_id = %s", (student_id,)) > 0


def create_student(full_name, email, student_id, college_name, department, semester, phone, password_hash):
    user_id, _ = execute(
        "INSERT INTO users (full_name, email, student_id, college_name, department, semester, "
        "                   phone, password_hash, role) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'student')",
        (full_name, email, student_id, college_name, department, semester, phone, password_hash),
    )
    return user_id


def create_admin(full_name, email, password_hash):
    user_id, _ = execute(
        "INSERT INTO users (full_name, email, password_hash, role) VALUES (%s, %s, %s, 'admin')",
        (full_name, email, password_hash),
    )
    return user_id


def update_last_login(user_id):
    execute("UPDATE users SET last_login = NOW() WHERE user_id = %s", (user_id,))


def count_admins():
    return query_scalar("SELECT COUNT(*) FROM users WHERE role = 'admin'")
