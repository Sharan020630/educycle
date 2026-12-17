-- =====================================================================
-- Migration 002 (Phase 5): history of transaction steps.
--
-- Creates ONE new table. No existing table or row is modified.
-- Apply with:   flask migrate-db   (skipped automatically if already applied)
-- Workbench alternative: select the `educycle` schema and run this file;
-- IF NOT EXISTS makes a repeated run harmless.
-- =====================================================================

CREATE TABLE IF NOT EXISTS transaction_status_history (
    history_id      INT UNSIGNED NOT NULL AUTO_INCREMENT,
    transaction_id  INT UNSIGNED NOT NULL,
    old_status      ENUM('in_progress','return_pending','completed','cancelled') NULL,
    new_status      ENUM('in_progress','return_pending','completed','cancelled') NOT NULL,
    action          VARCHAR(40)  NOT NULL,
    changed_by      INT UNSIGNED NULL,
    note            VARCHAR(255) NULL,
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (history_id),
    KEY idx_txn_history_transaction (transaction_id, created_at),
    CONSTRAINT fk_txn_history_transaction FOREIGN KEY (transaction_id) REFERENCES transactions (transaction_id) ON DELETE CASCADE  ON UPDATE CASCADE,
    CONSTRAINT fk_txn_history_user        FOREIGN KEY (changed_by)     REFERENCES users (user_id)               ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
