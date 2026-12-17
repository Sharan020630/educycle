# EduCycle – Development Checklist

Legend: [x] done and verified · [ ] pending

## Phase 1 – Foundation  ✅
- [x] Python virtual environment (`.venv`, Python 3.15.2) and pinned `requirements.txt`
- [x] Configuration via `.env` / `config.py`; `.env.example`; `.gitignore`
- [x] Dedicated least-privilege MySQL user (`scripts/setup_mysql.py` or `database/create_app_user.sql`)
- [x] `database/schema.sql` – 8 tables, FKs, CHECKs, UNIQUE keys, indexes (re-runnable)
- [x] `database/seed.sql` – 6 categories (re-runnable, no fake data)
- [x] ER diagram (`docs/er_diagram.md`)
- [x] DB helper with per-request connection, parameterised queries, transaction context manager
- [x] App factory, CSRF protection, security headers, error pages (400/403/404/413/500/503)
- [x] CLI: `flask init-db`, `flask check-db`
- [x] Design system (CSS tokens, components), logo, hero illustration, `main.js` behaviours
- [x] Base layout (navbar, footer, flash messages, confirm dialog) and Home page with live stats

## Phase 2 – Authentication  ✅
- [x] Registration with server + browser validation, normalisation, duplicate checks, scrypt hashing
- [x] Login by email or student ID, generic error message, timing-equalised, suspended accounts blocked
- [x] Remember me (30-day cookie) / browser-session cookie; HttpOnly + SameSite=Lax
- [x] Logout (POST + CSRF only)
- [x] `login_required`, `admin_required`, `guest_only`; role read from DB on every request
- [x] Suspended/deleted users signed out immediately; open-redirect protection on `next`
- [x] `flask create-admin`
- [x] DROP privilege removed from setup files (REVOKE included for existing installs)
- [x] tests/test_auth.py – 80 tests, all passing against `educycle_test`

## Phase 3 – Resources  ✅
- [x] Public pages: How It Works, About, Privacy, Terms (footer + navbar links live)
- [x] List a Resource: all four types with type-specific fields shown/required only for the chosen type
- [x] Server-side validation of every field; fields of other types are cleared on save
- [x] Secure image upload: allow-list + Pillow content check, 5 MB limit, pixel limit,
      re-encoding (strips EXIF/GPS and appended payloads), random file names, safe deletion
- [x] Edit listing (owner only; type change blocked while requests are active; reserved/lent locked)
- [x] Delete listing (owner only, POST + CSRF, confirmation dialog); hard delete, or soft delete
      ("Removed by owner") when request history exists; blocked while requests are pending/accepted
- [x] My Listings page (/dashboard/listings) with status summary and pending-request counts
- [x] Explore: keyword search (title / description / category, all terms must match, LIKE wildcards
      escaped), category / type / condition / availability filters, 5 sort orders, pagination that
      keeps filters, invalid parameters ignored safely
- [x] Resource details: type-specific details and action label, owner/guest/admin/unavailable states,
      owner contact details never shown publicly
- [x] Own listings marked "Your listing"; owners get manage actions, never a request action
- [x] tests/test_resources.py – 136 tests; full suite 216 passing against `educycle_test`
- No schema change was needed.

## Phase 4 – Requests (simplified)  ✅
- [x] Request form on the details page for all four types (Request to Buy / Borrow / Exchange / Donation),
      optional message; borrow asks for a return date (within the owner's lending period);
      exchange asks for a description of the offered resource
- [x] Schema migration 001: `requests.requested_return_date` + CHECK (borrow requests need it);
      `flask migrate-db` (re-runnable) and a pending-migration warning in `flask check-db`
- [x] My Requests (/requests/my): resource, owner, date, status, message; cancel pending (confirmation)
- [x] Incoming Requests (/requests/incoming): requester details, resource, type, message, offer,
      return date; accept / reject pending (confirmation dialogs)
- [x] Status filter tabs with counts; status badges; empty states; mobile layout
- [x] Every change runs in one MySQL transaction with row locks (resource, then request)
      and writes `request_status_history`
- [x] Accept reserves the resource; other pending requests are kept (not deleted or auto-rejected),
      cannot be accepted while reserved, can still be rejected / cancelled; new requests are refused
- [x] Rules enforced on the server: students only, not own listing, one active request per resource
      (also a UNIQUE key), only available listings, only owner accepts/rejects, only requester cancels,
      only pending requests change; POST + CSRF everywhere
- [x] Email and phone of both parties shown only after acceptance (Privacy Policy updated)
- [x] Navigation: My Requests, Incoming Requests (with pending count) in the user menu;
      My Listings links pending requests
- [x] tests/test_requests.py – 89 tests; full suite 305 passing against `educycle_test`
- [x] Fixed (Phase 3 CSS): details-page placeholder icon was not centred when a listing has no photo

## Phase 5 – Transactions  ✅ (awaiting review)
- [x] Accepting a request creates its transaction in the same MySQL transaction (one per request:
      service check + UNIQUE key); sale price and borrow return date are snapshotted
- [x] Requests accepted before Phase 5 get their transaction automatically (idempotent) when either
      student opens the dashboard, requests or transaction pages
- [x] Sell / Exchange / Donate: both students confirm (any order) -> completed, request completed,
      resource unavailable, other pending requests auto-declined with history + notification
- [x] Borrow: resource 'lent' on acceptance; borrower confirms return (status return_pending),
      owner confirms receipt (any order) -> completed, resource available again
- [x] Cancel while nobody has confirmed -> transaction + request cancelled, resource available
- [x] Repeated / wrong-type / non-party / finished-transaction actions refused; POST + CSRF only
- [x] Migration 002: `transaction_status_history`; every step recorded
- [x] Transaction History (/transactions, filters) and details page (/transaction/<id>) with
      confirmation progress, contact details while active, and history timeline
- [x] Exchange offer description shown on the transaction page

## Phase 6 – Dashboard and notifications  ✅ (awaiting review)
- [x] Dashboard (/dashboard): 6 live counts, recent activity (listings, requests, transactions),
      quick links; students land here after login; "Dashboard" in the navbar
- [x] Notifications stored in MySQL for: new request, accepted, rejected (incl. automatic), cancelled,
      awaiting your confirmation, borrow return marked, completed, transaction cancelled
- [x] Notification list (all / unread), unread badge on the bell, open (marks read + goes to the
      request or transaction), mark one / all as read; strictly per user
- [x] tests/test_transactions.py – 65 tests; full suite 370 passing against `educycle_test`
- [ ] Profile edit and change password (not requested for this phase)
- [ ] Borrow return reminders (not requested; needs a scheduled job or on-visit check)

## Phase 7 – Admin
- [ ] Admin overview, users, resources, transactions; audit log

## Phase 8 – Testing and documentation
- [x] pytest suite: auth (Phase 2)
- [x] pytest suite: resources (Phase 3)
- [x] pytest suite: requests (Phase 4)
- [x] pytest suite: transactions, dashboard, notifications (Phases 5-6)
- [ ] dedicated cross-cutting security suite
- [ ] Final README and feature completion report
