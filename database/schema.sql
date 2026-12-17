-- =====================================================================
-- EduCycle - database schema (MySQL 8.0.16+)
--
-- Runs against the CURRENTLY SELECTED database, so the same file builds
-- both `educycle` and `educycle_test`.
--   * Recommended:  flask init-db
--   * Workbench:    double-click the `educycle` schema (makes it the
--                   default), then open and run this file.
-- Every statement uses IF NOT EXISTS, so re-running never destroys data.
--
-- Conventions: enum codes are lowercase; the UI maps them to labels.
-- `condition` is a reserved word in MySQL, hence `resource_condition`.
-- =====================================================================

-- ---------------------------------------------------------------------
-- USERS: students and administrators
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    user_id         INT UNSIGNED     NOT NULL AUTO_INCREMENT,
    full_name       VARCHAR(100)     NOT NULL,
    email           VARCHAR(255)     NOT NULL,
    student_id      VARCHAR(30)      NULL,          -- NULL allowed for admin accounts
    college_name    VARCHAR(150)     NULL,
    department      VARCHAR(100)     NULL,
    semester        TINYINT UNSIGNED NULL,
    phone           VARCHAR(15)      NULL,
    password_hash   VARCHAR(255)     NOT NULL,
    role            ENUM('student','admin')      NOT NULL DEFAULT 'student',
    account_status  ENUM('active','suspended')   NOT NULL DEFAULT 'active',
    last_login      DATETIME         NULL,
    created_at      DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id),
    UNIQUE KEY uq_users_email (email),
    UNIQUE KEY uq_users_student_id (student_id),
    KEY idx_users_role_status (role, account_status),
    CONSTRAINT chk_users_semester CHECK (semester IS NULL OR semester BETWEEN 1 AND 12),
    CONSTRAINT chk_users_student_fields CHECK (
        role = 'admin' OR (student_id IS NOT NULL AND college_name IS NOT NULL
                           AND department IS NOT NULL AND semester IS NOT NULL)
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------
-- CATEGORIES: lookup table for resource categories
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS categories (
    category_id     SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
    category_name   VARCHAR(60)       NOT NULL,
    slug            VARCHAR(60)       NOT NULL,
    icon            VARCHAR(40)       NOT NULL DEFAULT 'box',  -- Bootstrap Icons name
    description     VARCHAR(255)      NULL,
    sort_order      TINYINT UNSIGNED  NOT NULL DEFAULT 0,
    PRIMARY KEY (category_id),
    UNIQUE KEY uq_categories_name (category_name),
    UNIQUE KEY uq_categories_slug (slug)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------
-- RESOURCES: listings; type-specific columns are NULL when not relevant
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS resources (
    resource_id           INT UNSIGNED      NOT NULL AUTO_INCREMENT,
    owner_id              INT UNSIGNED      NOT NULL,
    category_id           SMALLINT UNSIGNED NOT NULL,
    title                 VARCHAR(150)      NOT NULL,
    description           TEXT              NOT NULL,
    image_path            VARCHAR(255)      NULL,     -- file name inside static/uploads
    resource_condition    ENUM('new','like_new','good','acceptable')       NOT NULL,
    transaction_type      ENUM('sell','borrow','exchange','donate')         NOT NULL,
    price                 DECIMAL(10,2)     NULL,     -- sell
    borrowing_duration    SMALLINT UNSIGNED NULL,     -- borrow, in days
    expected_return_date  DATE              NULL,     -- borrow
    exchange_requirement  VARCHAR(255)      NULL,     -- exchange: item wanted
    exchange_details      TEXT              NULL,     -- exchange: extra details
    donation_availability VARCHAR(150)      NULL,     -- donate: when it can be collected
    collection_details    TEXT              NULL,     -- donate: how to collect
    pickup_location       VARCHAR(150)      NOT NULL,
    contact_preference    ENUM('in_app','email','phone')                    NOT NULL DEFAULT 'in_app',
    availability_status   ENUM('available','reserved','lent','unavailable') NOT NULL DEFAULT 'available',
    is_active             TINYINT(1)        NOT NULL DEFAULT 1,  -- 0 = removed by owner or deactivated by admin
    deactivated_reason    VARCHAR(255)      NULL,
    created_at            DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at            DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (resource_id),
    KEY idx_resources_browse (is_active, availability_status, created_at),
    KEY idx_resources_category (category_id),
    KEY idx_resources_owner (owner_id, created_at),
    KEY idx_resources_type (transaction_type),
    CONSTRAINT fk_resources_owner    FOREIGN KEY (owner_id)    REFERENCES users (user_id)          ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_resources_category FOREIGN KEY (category_id) REFERENCES categories (category_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_resources_price CHECK (price IS NULL OR price >= 0),
    CONSTRAINT chk_resources_sell_price CHECK (transaction_type <> 'sell' OR price IS NOT NULL),
    CONSTRAINT chk_resources_borrow_duration CHECK (
        transaction_type <> 'borrow' OR (borrowing_duration IS NOT NULL AND borrowing_duration > 0)
    ),
    CONSTRAINT chk_resources_exchange_req CHECK (transaction_type <> 'exchange' OR exchange_requirement IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------
-- REQUESTS: a student asking for a resource
-- active_key is 1 while the request is pending/accepted and NULL otherwise.
-- MySQL allows repeated NULLs in a UNIQUE index, so uq_requests_one_active
-- lets a student hold at most ONE active request per resource while still
-- keeping any number of finished (rejected/cancelled/completed) ones.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS requests (
    request_id                   INT UNSIGNED NOT NULL AUTO_INCREMENT,
    resource_id                  INT UNSIGNED NOT NULL,
    requester_id                 INT UNSIGNED NOT NULL,
    owner_id                     INT UNSIGNED NOT NULL,
    request_type                 ENUM('sell','borrow','exchange','donate') NOT NULL,
    message                      VARCHAR(500) NULL,
    offered_resource_description VARCHAR(500) NULL,  -- exchange proposals
    requested_return_date        DATE         NULL,  -- borrow: date the borrower proposes to return by
    request_status               ENUM('pending','accepted','rejected','cancelled','completed') NOT NULL DEFAULT 'pending',
    active_key                   TINYINT UNSIGNED
        GENERATED ALWAYS AS (IF(request_status IN ('pending','accepted'), 1, NULL)) STORED,
    created_at                   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at                   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (request_id),
    UNIQUE KEY uq_requests_one_active (resource_id, requester_id, active_key),
    KEY idx_requests_owner_status (owner_id, request_status, created_at),
    KEY idx_requests_requester_status (requester_id, request_status, created_at),
    KEY idx_requests_resource_status (resource_id, request_status),
    CONSTRAINT fk_requests_resource  FOREIGN KEY (resource_id)  REFERENCES resources (resource_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    -- No ON UPDATE action here: MySQL forbids referential actions on columns used in a CHECK constraint.
    CONSTRAINT fk_requests_requester FOREIGN KEY (requester_id) REFERENCES users (user_id)         ON DELETE RESTRICT,
    CONSTRAINT fk_requests_owner     FOREIGN KEY (owner_id)     REFERENCES users (user_id)         ON DELETE RESTRICT,
    CONSTRAINT chk_requests_not_self CHECK (requester_id <> owner_id),
    CONSTRAINT chk_requests_exchange_offer CHECK (request_type <> 'exchange' OR offered_resource_description IS NOT NULL),
    CONSTRAINT chk_requests_borrow_return_date CHECK (request_type <> 'borrow' OR requested_return_date IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------
-- REQUEST_STATUS_HISTORY: audit trail of every request status change
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS request_status_history (
    history_id   INT UNSIGNED NOT NULL AUTO_INCREMENT,
    request_id   INT UNSIGNED NOT NULL,
    old_status   ENUM('pending','accepted','rejected','cancelled','completed') NULL,
    new_status   ENUM('pending','accepted','rejected','cancelled','completed') NOT NULL,
    changed_by   INT UNSIGNED NULL,           -- NULL = changed automatically by the system
    note         VARCHAR(255) NULL,
    created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (history_id),
    KEY idx_history_request (request_id, created_at),
    CONSTRAINT fk_history_request FOREIGN KEY (request_id) REFERENCES requests (request_id) ON DELETE CASCADE  ON UPDATE CASCADE,
    CONSTRAINT fk_history_user    FOREIGN KEY (changed_by) REFERENCES users (user_id)       ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------
-- TRANSACTIONS: created when a request is accepted (one per request)
--   sell/exchange/donate: in_progress -> completed (both parties confirm)
--   borrow:               in_progress -> return_pending -> completed
--   any:                  in_progress/return_pending -> cancelled
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id          INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    request_id              INT UNSIGNED  NOT NULL,
    resource_id             INT UNSIGNED  NOT NULL,
    requester_id            INT UNSIGNED  NOT NULL,
    owner_id                INT UNSIGNED  NOT NULL,
    transaction_type        ENUM('sell','borrow','exchange','donate') NOT NULL,
    transaction_status      ENUM('in_progress','return_pending','completed','cancelled') NOT NULL DEFAULT 'in_progress',
    agreed_price            DECIMAL(10,2) NULL,  -- price snapshot at acceptance (sell)
    expected_return_date    DATE          NULL,  -- borrow
    requester_confirmed_at  DATETIME      NULL,
    owner_confirmed_at      DATETIME      NULL,
    return_marked_at        DATETIME      NULL,  -- borrow: borrower says "returned"
    return_reminder_sent    TINYINT(1)    NOT NULL DEFAULT 0,
    cancelled_by            INT UNSIGNED  NULL,
    cancelled_at            DATETIME      NULL,
    completed_at            DATETIME      NULL,
    created_at              DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at              DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (transaction_id),
    UNIQUE KEY uq_transactions_request (request_id),
    KEY idx_transactions_requester (requester_id, transaction_status),
    KEY idx_transactions_owner (owner_id, transaction_status),
    KEY idx_transactions_resource (resource_id),
    KEY idx_transactions_status (transaction_status, completed_at),
    CONSTRAINT fk_transactions_request   FOREIGN KEY (request_id)   REFERENCES requests (request_id)   ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_transactions_resource  FOREIGN KEY (resource_id)  REFERENCES resources (resource_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_transactions_requester FOREIGN KEY (requester_id) REFERENCES users (user_id)         ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_transactions_owner     FOREIGN KEY (owner_id)     REFERENCES users (user_id)         ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_transactions_canceller FOREIGN KEY (cancelled_by) REFERENCES users (user_id)         ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------
-- TRANSACTION_STATUS_HISTORY: every step of a transaction (migration 002)
-- action: created | requester_confirmed | owner_confirmed | return_marked |
--         return_received | completed | cancelled
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transaction_status_history (
    history_id      INT UNSIGNED NOT NULL AUTO_INCREMENT,
    transaction_id  INT UNSIGNED NOT NULL,
    old_status      ENUM('in_progress','return_pending','completed','cancelled') NULL,
    new_status      ENUM('in_progress','return_pending','completed','cancelled') NOT NULL,
    action          VARCHAR(40)  NOT NULL,
    changed_by      INT UNSIGNED NULL,           -- NULL = system
    note            VARCHAR(255) NULL,
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (history_id),
    KEY idx_txn_history_transaction (transaction_id, created_at),
    CONSTRAINT fk_txn_history_transaction FOREIGN KEY (transaction_id) REFERENCES transactions (transaction_id) ON DELETE CASCADE  ON UPDATE CASCADE,
    CONSTRAINT fk_txn_history_user        FOREIGN KEY (changed_by)     REFERENCES users (user_id)               ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------
-- NOTIFICATIONS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS notifications (
    notification_id        INT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id                INT UNSIGNED NOT NULL,
    message                VARCHAR(255) NOT NULL,
    notification_type      ENUM('request_new','request_accepted','request_rejected','request_cancelled',
                                'transaction_confirmed','transaction_completed','transaction_cancelled',
                                'return_marked','return_reminder','account','system') NOT NULL,
    related_request_id     INT UNSIGNED NULL,
    related_transaction_id INT UNSIGNED NULL,
    is_read                TINYINT(1)   NOT NULL DEFAULT 0,
    created_at             DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (notification_id),
    KEY idx_notifications_user (user_id, is_read, created_at),
    CONSTRAINT fk_notifications_user        FOREIGN KEY (user_id)                REFERENCES users (user_id)               ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_notifications_request     FOREIGN KEY (related_request_id)     REFERENCES requests (request_id)         ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_notifications_transaction FOREIGN KEY (related_transaction_id) REFERENCES transactions (transaction_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------
-- ADMIN_ACTIONS: audit log of administrative actions
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS admin_actions (
    action_id    INT UNSIGNED NOT NULL AUTO_INCREMENT,
    admin_id     INT UNSIGNED NOT NULL,
    action_type  VARCHAR(50)  NOT NULL,   -- e.g. suspend_user, deactivate_resource
    target_type  ENUM('user','resource','transaction','request') NOT NULL,
    target_id    INT UNSIGNED NOT NULL,
    details      VARCHAR(255) NULL,
    created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (action_id),
    KEY idx_admin_actions_admin (admin_id, created_at),
    KEY idx_admin_actions_target (target_type, target_id),
    CONSTRAINT fk_admin_actions_admin FOREIGN KEY (admin_id) REFERENCES users (user_id) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
