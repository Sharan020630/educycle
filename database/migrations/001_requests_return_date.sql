-- =====================================================================
-- Migration 001 (Phase 4): store the return date a borrower proposes.
--
-- Adds one nullable column to `requests` and a CHECK that borrow
-- requests always carry it. No existing rows are modified or deleted.
--
-- Apply with:   flask migrate-db
-- (the command skips this file when the column already exists, so it is
--  safe to run repeatedly; fresh installs get the column from schema.sql)
--
-- Workbench alternative: select the `educycle` schema, then run this file
-- once. Do not run it twice by hand (MySQL would report a duplicate column).
--
-- Note: the CHECK is validated against existing rows. It succeeds as long
-- as there are no borrow requests yet, which is true before Phase 4.
-- =====================================================================

ALTER TABLE requests
  ADD COLUMN requested_return_date DATE NULL AFTER offered_resource_description,
  ADD CONSTRAINT chk_requests_borrow_return_date
      CHECK (request_type <> 'borrow' OR requested_return_date IS NOT NULL);
