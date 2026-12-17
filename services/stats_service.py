"""Platform statistics, always computed from live database rows."""
from utils.db import query_one


def get_platform_stats():
    row = query_one(
        "SELECT "
        " (SELECT COUNT(*) FROM users WHERE role = 'student') AS students, "
        " (SELECT COUNT(*) FROM resources) AS resources_listed, "
        " (SELECT COUNT(*) FROM transactions WHERE transaction_status = 'completed') AS transactions_completed, "
        " (SELECT COUNT(DISTINCT resource_id) FROM transactions "
        "   WHERE transaction_status = 'completed') AS resources_reused"
    )
    return {key: int(value or 0) for key, value in row.items()}
