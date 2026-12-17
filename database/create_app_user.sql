-- =====================================================================
-- EduCycle - one-time MySQL setup (run as root in MySQL Workbench)
--
-- Creates the two databases and a dedicated, least-privilege
-- application account. The app itself never connects as root.
--
-- BEFORE RUNNING: replace CHANGE_ME_STRONG_PASSWORD (all 4 places, use
-- Find & Replace) with a strong password IN THE WORKBENCH EDITOR ONLY. Do not save the
-- password into this file. Put the same password into DB_PASSWORD
-- in your local .env file.
--
-- Easier alternative: run  scripts/setup_mysql.py  which prompts for
-- the passwords and writes DB_PASSWORD into .env for you.
-- =====================================================================

CREATE DATABASE IF NOT EXISTS educycle
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE DATABASE IF NOT EXISTS educycle_test
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

-- Two host entries so both "localhost" and "127.0.0.1" connections work.
CREATE USER IF NOT EXISTS 'educycle_app'@'localhost' IDENTIFIED BY 'CHANGE_ME_STRONG_PASSWORD';
CREATE USER IF NOT EXISTS 'educycle_app'@'127.0.0.1' IDENTIFIED BY 'CHANGE_ME_STRONG_PASSWORD';
-- Re-running the script resets the password on both entries.
ALTER USER 'educycle_app'@'localhost' IDENTIFIED BY 'CHANGE_ME_STRONG_PASSWORD';
ALTER USER 'educycle_app'@'127.0.0.1' IDENTIFIED BY 'CHANGE_ME_STRONG_PASSWORD';

-- Application database: data access plus the DDL needed by "flask init-db".
-- DROP is deliberately NOT granted: the app never removes tables from the real database.
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES
  ON educycle.* TO 'educycle_app'@'localhost', 'educycle_app'@'127.0.0.1';

-- Remove DROP if an earlier version of this script granted it (MySQL 8.0.30+).
REVOKE IF EXISTS DROP ON educycle.* FROM 'educycle_app'@'localhost', 'educycle_app'@'127.0.0.1';

-- Test database: full control, because the test suite rebuilds it.
GRANT ALL PRIVILEGES
  ON educycle_test.* TO 'educycle_app'@'localhost', 'educycle_app'@'127.0.0.1';

FLUSH PRIVILEGES;
