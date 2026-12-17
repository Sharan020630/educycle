<<<<<<< HEAD
# EduCycle

**Share Knowledge. Reuse Resources. Grow Together.**

EduCycle is a student-to-student platform for selling, lending, exchanging and
donating academic resources. Built with Flask (Python), MySQL, Jinja2,
Bootstrap 5 and vanilla JavaScript.

> Status: **Phases 5 and 6 (transactions, dashboard, notifications) complete.** See
> [docs/CHECKLIST.md](docs/CHECKLIST.md) for progress. The admin area follows in a later phase.

## Features available now

* Student registration, login (email or student ID), remember me, logout; `flask create-admin`
* List a resource to **sell, lend, exchange or donate**, with an optional photo
* Edit and delete your own listings; **My Listings** at `/dashboard/listings`
* **Explore Resources**: keyword search, category / type / condition / availability filters,
  sorting and pagination
* Resource details page with type-specific information
* **Requests**: Request to Buy / Borrow (with a return date) / Exchange (describe your offer) /
  Donation, with an optional message
* **My Requests** (`/requests/my`): track and cancel your pending requests
* **Incoming Requests** (`/requests/incoming`): accept or reject requests for your listings.
  Accepting reserves the resource and shows both students each other's email and phone
* **Transactions**: accepting a request starts a transaction. Sell / Exchange / Donate complete
  when both students confirm the handover; Borrow completes when the borrower confirms the return
  and the owner confirms receiving it (the item then becomes available again). A transaction can be
  cancelled until someone confirms. **Transaction History** at `/transactions`
* **Dashboard** (`/dashboard`): your live counts, recent activity and quick links (you land here
  after logging in)
* **Notifications** (bell icon, `/notifications`): new requests, accept / reject / cancel,
  "your confirmation is needed", completed and cancelled transactions; mark one or all as read
* How It Works, About, Privacy Policy and Terms pages

---

## Requirements

| Software | Version used |
|---|---|
| Python | 3.15.2 (3.11+ should work) |
| MySQL Server | 8.0.46 (8.0.19+ required) |
| MySQL Workbench | optional, for browsing the database |

An internet connection is needed in the browser for Bootstrap, Bootstrap Icons
and Google Fonts (loaded from CDNs).

## 1. Create the virtual environment

From the `educycle` folder in a PowerShell terminal:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
```

## 2. Configure environment

Copy the template (skip if `.env` already exists):

```powershell
Copy-Item .env.example .env
```

Generate a `SECRET_KEY` and paste it into `.env`:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

`.env` is git-ignored. Never commit it or share its contents.

## 3. Create the MySQL database and application user

The app connects as a dedicated user, **`educycle_app`**, that can only access the
`educycle` and `educycle_test` databases. Your root password is needed once to
create that user and is never stored. Choose **one** option:

### Option A – guided script (recommended)

```powershell
python scripts\setup_mysql.py
```

It asks (with hidden input) for the MySQL root password and for a password for
`educycle_app` (press Enter to generate a strong one), creates both databases and
the user, checks that the user can log in, and writes `DB_PASSWORD` into `.env`.

### Option B – MySQL Workbench

1. Open `database/create_app_user.sql` in Workbench while connected as root.
2. Use *Find & Replace* to replace `CHANGE_ME_STRONG_PASSWORD` with your chosen
   password **in the editor only** (do not save the file), then execute it.
3. Put the same password in `.env` as `DB_PASSWORD=...`. If it contains `#`,
   spaces or quotes, wrap it in single quotes: `DB_PASSWORD='my #pass'`.

## 4. Create the tables

```powershell
flask init-db      # creates tables + categories; safe to run again
flask check-db     # verifies the connection and lists every table
```

(Workbench alternative: double-click the `educycle` schema to make it the default,
then run `database/schema.sql` followed by `database/seed.sql`.)

### Upgrading an existing database

Databases created before a schema change need its migration. Run this after pulling
new code (safe to run any time; it skips migrations that are already applied and never
deletes data):

```powershell
flask migrate-db
flask check-db      # reports "[pending migration]" if anything is still missing
```

| Migration | Phase | Change |
|---|---|---|
| `001_requests_return_date` | 4 | adds `requests.requested_return_date` (borrow requests) |
| `002_transaction_history` | 5 | creates the `transaction_status_history` table |

## 5. Run the application

```powershell
flask run
```

Open <http://127.0.0.1:5000>.

## 6. Create an administrator account

Administrators cannot sign up through the website. Create one from the terminal:

```powershell
flask create-admin
```

It asks for a name, an email and a password (hidden, entered twice). Log in at
`/login` with that email.

## Running the tests

```powershell
python -m pytest            # add -v for one line per test
```

Tests run **only** against the `educycle_test` database (`TEST_DB_NAME`). The suite
rebuilds that database on every run and refuses to start if `TEST_DB_NAME` does
not end in `_test` or equals `DB_NAME`, so your real data is never touched.

## Project structure

```
educycle/
├── app.py               application factory, error handlers, CLI commands
├── config.py            settings loaded from .env
├── database/            schema.sql, seed.sql, create_app_user.sql
├── docs/                ER diagram, development checklist
├── models/              SQL data access (parameterised queries only)
├── routes/              Flask blueprints (thin handlers)
├── services/            business logic
├── utils/               db connection helper, formatting filters
├── scripts/             setup_mysql.py
├── templates/           Jinja2 templates (base, pages, partials, errors)
├── static/              css, js, img, uploads/
└── tests/               pytest suites (Phase 8)
```

## Image uploads

Listing photos are optional. Accepted: JPG, PNG or WebP up to 5 MB (requests over 6 MB are
refused outright). Every upload is decoded and re-encoded by Pillow, which removes EXIF data
(including phone GPS location) and anything hidden inside the file. Images are resized to at most
1600 px and stored under `static/uploads/` with random names. That folder is git-ignored.

## Known limitations

* **Forgot password** is not available because no email (SMTP) service is configured.
* **Payments** are arranged directly between students; EduCycle does not process
  or verify payments.
* No email, SMS, push or chat: notifications are in-app only, and students contact each other
  using the details shown after acceptance. Notifications appear when a page is loaded (no live updates).
* No automatic reminders before a borrowed item's return date.
* Profile editing and password change are not available yet.
=======
# educycle
>>>>>>> 6a6c5a3583fd2bf3b0a6a59e3ec1240891f8521c
