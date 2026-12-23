---
title: Current Link Payroll
emoji: "🚛"
colorFrom: blue
colorTo: yellow
sdk: docker
app_port: 7860
---

# Current Link Driver Payroll System

## Overview

Current Link is a driver-focused payroll and operations system for:

- driver master management
- transactions and advances
- salary store and salary slip generation
- owner fund tracking
- driver self-service portal
- PDF output for salary slips, KATA, and timesheets

## Project Structure

```text
current-link-payroll/
├── app/                  # Flask application (blueprints: core, documents,
│                         #   hr, fleet, supplier, customer, ai)
├── tests/                # pytest test suite (run: python -m pytest)
├── scripts/
│   ├── deploy/           # deploy helper variants (PowerShell / shell)
│   ├── migrations/       # one-off SQL migrations
│   ├── systemd/          # systemd service + timer units
│   └── tools/            # doc generators (user guide, pitch deck, thumbnails)
├── docs/                 # User guide PDF, pitch deck, deployment guide
├── plans/                # phase plans and completion reports
├── archive/              # LOCAL ONLY - never committed (see .gitignore)
│   ├── dev-scripts/      # one-off check_*/fix_*/test_* scripts from past fixes
│   ├── archives/         # old zip / tar.gz / rar project snapshots
│   ├── debug-workspace/  # tmp/, tmp_pdf/, login_* scratch output
│   ├── logs/             # old serve_*.log files
│   └── reports/          # old debug HTML output
├── media/                # uploaded / static media assets
├── backups/              # local DB + generated-file backups
├── generated/            # generated PDFs and exports (gitignored)
├── pdf_designs/          # PDF design source assets
├── app.py                # dev server entry point (port 5000)
├── serve.py              # production entry point (Waitress, port 7860)
├── start_current_link.bat# one-click local launcher
├── deploy_helper.py      # preferred deploy script (backs up, resets, restarts)
├── ssh_run.py            # run a shell command on the server over SSH
├── backup.sh             # nightly DB backup (cron)
└── requirements.txt      # pinned Python dependencies
```

Only `app/`, `tests/`, `scripts/`, `docs/`, `plans/` and the root entry-point /
config files belong in git. Everything under `archive/` is local scratch and is
ignored on purpose.

## Security Setup

This project no longer keeps production secrets inside source code.

Create a local `.env` file based on `.env.example`:

```text
SECRET_KEY=replace-with-a-long-random-secret
ADMIN_PASSWORD=replace-with-admin-password
ADMIN_PASSWORD_HASH=
OWNER_PASSWORD=replace-with-owner-password
OWNER_PASSWORD_HASH=
DATABASE_FILE=D:/CurrentLinkData/Database/payroll.db
REQUIRE_DATABASE_URL=false
LOGIN_MAX_ATTEMPTS=5
LOGIN_LOCK_MINUTES=15
SESSION_COOKIE_SECURE=false
GENERATED_DIR=D:/CurrentLinkData/Generated
GENERATED_BACKUP_DIR=D:/CurrentLinkData/Backups
DRIVER_FILES_DIR=D:/CurrentLinkData/Generated/Drivers
PC_MIRROR_ROOT=
PC_MIRROR_LOG_DIR=
```

## Local Data Setup

On Windows local installs, Current Link ERP now prefers this structure automatically:

- `D:/CurrentLinkData/Database/payroll.db`
- `D:/CurrentLinkData/Generated`
- `D:/CurrentLinkData/Backups`

The app creates these folders on startup if they do not already exist. If `D:` is unavailable, it falls back to the project-local generated storage so the app can still run.

## Backup Policy

- Daily: database only
- Weekly: database + generated files ZIP
- Monthly: full archive
- Retention:
  - keep 7 daily backups
  - keep 4 weekly backups
  - keep 12 monthly backups

Admin users can open the in-app Backup Center to:

- create a DB backup now
- create a full backup ZIP
- download the latest available backup
- run a full PC mirror copy on demand

## Hybrid PC Mirror

For live Linux deployments, keep the live app and live database on the server, then mount your Windows PC share and configure:

- `PC_MIRROR_ROOT=/mnt/pc_d/CurrentLinkData`
- `PC_MIRROR_LOG_DIR=/opt/current-link/app/local_data/Backups/PC_Mirror_Logs`

The in-app Backup Center can trigger a manual full PC copy, and the repo includes:

- `scripts/run_pc_mirror_sync.py`
- `scripts/systemd/current-link-pc-mirror-sync.service`
- `scripts/systemd/current-link-pc-mirror-sync.timer`

These sync:

- `Generated`
- `Backups`
- latest DB snapshot as `Database/payroll_snapshot_latest.db`

## Restore Local SQLite

To restore the local SQLite database:

1. Stop the app.
2. Copy the backup `.db` file to `D:/CurrentLinkData/Database/payroll.db`
3. Start the app again.

## Roles

- `Admin`
  - password comes from `ADMIN_PASSWORD` or `ADMIN_PASSWORD_HASH`
  - full access to drivers, payroll, transactions, imports, and owner fund
- `Owner`
  - access code comes from `OWNER_PASSWORD` or `OWNER_PASSWORD_HASH`
  - owner fund and owner reporting access
- `Driver`
  - login with registered phone number and driver PIN
  - access timesheet, salary slips, and transaction history

## Driver Security

- Driver login requires:
  - registered phone number
  - driver PIN
- Driver PIN is set from the add/edit driver form
- Driver PIN is stored as a secure password hash
- Admin and Owner passwords can also be stored as Werkzeug password hashes
- Login attempts are rate-limited with temporary lockouts after repeated failures

## Main Features

- Admin, Owner, and Driver portals
- Driver phone + PIN self-service login
- CSRF protection for forms
- Strict numeric validation for money and hours
- Driver create, edit, active/inactive, and delete
- Driver transactions with edit/delete
- Salary store with duplicate-month update protection
- OT month is saved automatically as previous month of the salary month
- Salary slip PDF with duplicate generation protection
- Driver KATA PDF
- Owner Fund page and Owner Fund PDF
- Owner Fund create, edit, and delete
- Driver timesheet entry and timesheet PDF
- Import from `Currentlink.xlsm`
- Import from uploaded `Driver.pdf`
- Mobile-friendly driver portal
- Landing page plus dedicated services page

## Supplier VAT Verification (FTA Decision No. 13 of 2026)

Implements the supplier verification and per-supply measures required before input
VAT is deducted (UAE VAT Law Art. 54(bis)). Effective 1 October 2026.

- **Supplier Information Form** at `/supplier/<id>/compliance` — Sections A–H:
  identity and incorporation verification, authorised representative, trade licence,
  commercial/threshold details, risk assessment, place of business, documentation
  checklist, sign-off, policy reference and 12-month re-verification.
- **Verification register** at `/supplier/compliance/register` — status, next due
  date, 12-month supplies and the Article 3.4 / 6 threshold flags per supplier.
- **Thresholds (auto-calculated)**
  - AED 10,000 excluding VAT — per-supply exception (Art. 6.1).
  - AED 100,000 over the rolling 12 months — that exception is withdrawn (Art. 6.2).
  - AED 375,000 — bank account confirmation and media/public review become mandatory (Art. 3.4).
  - 12 months — a supplier that has not been verified in the previous 12 months must be re-verified (Art. 5.1).
- **Per-supply checklist** — saving a supplier invoice with VAT > 0 requires the
  Article 4 verification (genuine commercial reason, payment method, electronic
  payment, price, licensed activity, authenticity/origin) plus a written
  justification for any negative answer. The completed checklist is stored with
  the invoice in `supplier_supply_verification`.
- **UI** — verification badge on the supplier list, warning banner and new
  *Documents* and *VAT Verification* tabs on the supplier profile.
- **Data safety** — additive only: two new tables (`supplier_compliance`,
  `supplier_supply_verification`), extra `DOC_TYPES` entries. No existing table is
  dropped, rewritten or deleted.

Tests: `tests/test_supplier_compliance.py` (13 tests).

## Supplier Emirates ID (printed on payment vouchers)

Each supplier can carry an Emirates ID that is printed on every payment receipt —
the voucher page that carries the **PAID** stamp.

- **Where to add it** — *Supplier → Edit* → **Emirates ID** block: the ID number
  plus **Front side** and **Back side** images (JPG / PNG / WEBP, max 5 MB each).
  Uploading a new file replaces only that side; leaving the file input empty keeps
  what is already stored.
- **Where it appears** — supplier profile *Overview* card (number + both sides),
  and the payment voucher at `/supplier/<id>/payments/<pay_id>/voucher`: the Payee
  block shows the ID number and both images are embedded underneath.
  The section is **always reserved** — a blank `ID No` line plus empty front/back
  boxes — so the space is visible even before anything is uploaded.
- **Size** — both sides render full width, stacked (≈2× the first version) so the
  text printed on the card stays readable; click an image to open it full size.
- **Data safety** — additive only: five `TEXT` columns on `suppliers`
  (`emirates_id_no`, `emirates_id_front`, `emirates_id_front_type`,
  `emirates_id_back`, `emirates_id_back_type`), added by the guarded
  `ALTER TABLE` loop in `_ensure_tables()`. Existing rows are untouched and a
  supplier with no Emirates ID renders the voucher exactly as before.

Tests: `tests/test_supplier_emirates_id.py` (7 tests).

## Driver / Operator documents (Driving License + Emirates ID)

Every driver and crane operator can carry their **Driving License** and
**Emirates ID**, each with a front and a back side, and download them as PDF.

- **Where to add it** — *Employee Profile → License & ID* tab: license number and
  expiry, EID number, plus four file inputs (DL front/back, EID front/back,
  JPG / PNG / WEBP, max 5 MB). Leaving an input empty keeps the image already
  stored. Click a stored image to open it full size.
- **Download one** — *Download PDF (both sides merged)* builds a single A4 PDF for
  that employee: header, both documents, front and back side by side
  (`/hr/employees/<id>/ids/pdf`).
- **Download all** — *Employees → Driver IDs* (`/hr/driver-ids`) lists every
  driver/operator with an uploaded / missing flag and a running count, and the
  **Download all (ZIP)** button (`/hr/driver-ids/download`) returns one merged
  PDF per person — only people who actually uploaded something are included.
- **PDF module** — `app/hr/license_pdf.py`; images are EXIF-corrected, downscaled
  to 1600 px and re-encoded as JPEG so the PDF (and the ZIP) stay small. Missing
  sides render as a dashed *Not uploaded* box.
- **Data safety** — additive only: eleven `TEXT` columns on `employees`
  (`driving_license_no`, `driving_license_expiry`, `driving_license_front[_type]`,
  `driving_license_back[_type]`, `emirates_id_no`, `emirates_id_front[_type]`,
  `emirates_id_back[_type]`), created by `REQUIRED_COLUMNS` at startup and by the
  guarded `ALTER TABLE` loop in `ensure_employees_table()`. Existing rows and
  other employees are never touched.

## Paid salary report (paid / balance / overtime / advance)

`/hr/paid-salary-report` — one route showing the selected month (defaults to the
**previous calendar month**) with, per employee: basic, net salary, overtime,
outstanding advance on the driver, deductions, **actual paid**, **balance still
due** and a Paid / Partial / Unpaid / Not Run status, plus a totals row and
summary cards. `/hr/paid-salary-report/excel` exports the same table to Excel.
Linked from the **Employee Salary Dashboard**; rows open the employee profile.

Data is read-only: `salary_store` (salary + OT), the latest `salary_slips` row
per employee (paid, balance, deductions), `_advance_summary()` for the advance
still on the driver, and current vehicle assignment for the Vehicle column.

Tests: `tests/test_driver_ids_and_salary_report.py` (9 tests).

## Driver Folders

Generated assets are stored inside:

- `generated/drivers/<driver-name>__<driver-id>/salary_slips`
- `generated/drivers/<driver-name>__<driver-id>/kata_pdfs`
- `generated/drivers/<driver-name>__<driver-id>/timesheets`
- `generated/drivers/<driver-name>__<driver-id>/profile`

## Local Run

1. Install dependencies:

```powershell
# Running the app only:
py -m pip install -r requirements.txt

# Developing (adds pytest, ruff, paramiko for the deploy helpers, pymupdf
# for the PDF assertions in the tests, and python-pptx for the deck builder):
py -m pip install -r requirements-dev.txt
```

2. Start the app:

```powershell
py serve.py
```

3. Open:

```text
http://127.0.0.1:7860
```

`serve.py` listens on **7860** (see the `port=7860` in `serve.py` and `EXPOSE
7860` in the Dockerfile); nginx proxies `currentlinkgc.com` to it. Nothing runs
on 5000.

You can also use:

- `start_current_link.bat`

## Tests

Run the test suite:

```powershell
py -m pytest -q
```

Current tests cover:

- driver login rules
- admin login hash and rate-limit rules
- salary store update rules
- OT month previous-month rule
- transaction validation
- driver delete cleanup
- owner fund edit and delete
- owner fund share card (summary copy / print)
- generated-file access security (path traversal and auth on `/public/`)

## Lint and CI

`ruff` is configured in `ruff.toml` with a deliberately narrow rule set —
syntax errors, undefined names and broken comparisons only. Those are the
rules that flag an actual defect; style rules on a ~22k-line legacy file would
bury real problems under formatting noise.

```powershell
# Blocking rules - must be clean:
py -m ruff check .

# Advisory rules - reported, never fails the build:
py -m ruff check . --exit-zero --statistics --select F401,F841,F541,I001,UP,SIM
```

The same job runs `scripts/tools/check_requirements.py`, which parses every
import with `ast` and fails when a package is not declared in the requirements
file that installs it. The check is **scope-aware**: code under `app/` must be
satisfiable from `requirements.txt` alone, because that is all the production
image installs, while `tests/` and `scripts/` may lean on `requirements-dev.txt`.

It exists because two such gaps had already shipped — `openpyxl` missing from
XLSX export, then `pymupdf` missing from the test gate — and neither was visible
on a machine where the package happened to be installed by hand. The server also
had `pdf2image`, `pillow-heif` and `pytesseract` installed without being
declared, so a rebuild would have silently dropped document thumbnails and OCR.

```powershell
py scripts/tools/check_requirements.py
```

`.github/workflows/ci.yml` runs all of the above, plus the test suite, on every
push and pull request. It pins Python to 3.12 to match the production Dockerfile.

Tests are gated **per test, not per file**. `tests/known-failures.txt` lists
the 46 assertions that were already failing before this work; CI runs
everything else and fails the build if any of it breaks - so a *new* failure
inside an already-failing file is caught too, which a file-level split would
miss. The full baseline still runs as a separate informational step, so the
real numbers stay visible and the list cannot rot unnoticed.

```powershell
# What CI blocks on (everything except the baseline):
py scripts/tools/run_test_gate.py

# Which baseline entries still fail, and which are now stale:
py scripts/tools/run_test_gate.py --only-baseline
```

## Public Deployment Ready

This project includes:

- `serve.py`
- `waitress`
- `Dockerfile`
- `.dockerignore`
- `render.yaml`
- `railway.json`
- `Procfile`

### Hugging Face Spaces

1. Create a new Space on Hugging Face
2. Choose `Docker` as the Space SDK
3. Import or push this repository into the Space
4. In Space `Settings -> Variables and secrets`, set:
   - `SECRET_KEY`
   - `ADMIN_PASSWORD` or `ADMIN_PASSWORD_HASH`
   - `OWNER_PASSWORD` or `OWNER_PASSWORD_HASH`
   - `SESSION_COOKIE_SECURE=true`
   - `REQUIRE_DATABASE_URL=false` for demo use
5. The Space reads the included `Dockerfile` and serves the app on port `7860`

Important:

- Free Spaces do not provide durable local storage for long-term business data
- For real public use, connect an external Postgres database and store generated files outside local disk

## Deploy Notes

### Render

1. Push project to GitHub
2. Create a new Web Service on Render
3. Use:
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `python serve.py`
4. Add Render Postgres and set `DATABASE_URL`
5. Set `SECRET_KEY`, `ADMIN_PASSWORD` or `ADMIN_PASSWORD_HASH`, and `OWNER_PASSWORD` or `OWNER_PASSWORD_HASH`
6. Set `REQUIRE_DATABASE_URL=true` for public production deployment

### Railway

1. Push project to GitHub
2. Create a Railway project
3. Use `railway.json`
4. Set `DATABASE_URL`, `SECRET_KEY`, `ADMIN_PASSWORD`, and `OWNER_PASSWORD`

### Railway Durable Setup

To avoid losing live data after redeploys or crashes:

1. Add a Railway PostgreSQL service
2. In the `web` service, set:
   - `DATABASE_URL=${{Postgres.DATABASE_URL}}`
   - `REQUIRE_DATABASE_URL=true`
   - `GENERATED_DIR=/data/generated`
   - `DRIVER_FILES_DIR=/data/generated/drivers`
3. Attach a Railway Volume to the `web` service at:
   - `/data`
4. Keep `SECRET_KEY`, `ADMIN_PASSWORD`, and `OWNER_PASSWORD` set in Railway Variables

If you already have good local SQLite data and need to restore it into Railway Postgres, use:

```powershell
py -3 scripts\migrate_sqlite_to_postgres.py --sqlite payroll.db --database-url "YOUR_RAILWAY_DATABASE_URL"
```

The migration script preserves IDs and uses safe upserts by default, so rerunning it will not wipe the target.

### Docker / VPS

```powershell
docker build -t current-link-payroll .
docker run -p 7860:7860 current-link-payroll
```

The container listens on 7860 (`serve.py` hardcodes it and the Dockerfile
`EXPOSE`s it), so the published port has to be 7860 as well. Then open
<http://127.0.0.1:7860>.

## Data Safety

- Local SQLite is suitable for local/offline use
- Public hosting should use `DATABASE_URL` with Postgres
- Driver photos are stored in the database as well as generated files
- Salary slips can be rebuilt from saved payroll data if the PDF file is missing
- Automatic daily backups keep the SQLite database protected without creating large daily ZIP archives

## Important Note

If the system must work from any network or any city/site, deploy it on a public server with:

- public domain or public URL
- Postgres database
- environment variables for secrets
- HTTPS enabled
