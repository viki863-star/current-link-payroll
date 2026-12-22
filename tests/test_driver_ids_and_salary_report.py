"""Driver / operator documents: Driving License + Emirates ID (both sides).

Covers the profile upload, the merged single-employee PDF, the "Download all"
ZIP (one PDF per driver) and the paid salary report page + Excel export.
"""

import io
import zipfile

MONTH = "2026-08"


def _png_bytes():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (60, 36), (180, 40, 40)).save(buf, format="PNG")
    return buf.getvalue()


def _seed(app):
    from app.database import open_db
    from app.hr.routes import ensure_employees_table

    with app.app_context():
        ensure_employees_table()
        db = open_db()
        for eid, name, etype in (
            ("EMP-0001", "Driver One", "Driver"),
            ("EMP-0002", "Office Boy", "Staff"),
            ("EMP-0003", "Crane One", "Crane Operator"),
        ):
            db.execute(
                "INSERT OR IGNORE INTO employees "
                "(employee_id, full_name, phone_number, employee_type, department, join_date, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (eid, name, "0501111111", etype, "Transport", "2026-01-01", "Active"),
            )
        db.commit()


def _admin(client):
    with client.session_transaction() as s:
        s["role"] = "admin"
        s["admin_workspace"] = "universal"


def _upload_ids(client, employee_id="EMP-0001"):
    png = _png_bytes()
    return client.post(
        f"/hr/employees/{employee_id}/ids",
        data={
            "driving_license_no": "1234567",
            "driving_license_expiry": "2027-05-05",
            "emirates_id_no": "784-1990-1234567-1",
            "driving_license_front": (io.BytesIO(png), "dl_front.png", "image/png"),
            "driving_license_back": (io.BytesIO(png), "dl_back.png", "image/png"),
            "emirates_id_front": (io.BytesIO(png), "eid_front.png", "image/png"),
            "emirates_id_back": (io.BytesIO(png), "eid_back.png", "image/png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )


def _seed_salary(app):
    from app.database import open_db

    with app.app_context():
        db = open_db()
        # salary_store / salary_slips keep a foreign key to `drivers`
        db.execute(
            "INSERT OR IGNORE INTO drivers "
            "(driver_id, full_name, phone_number, vehicle_no, shift, vehicle_type, basic_salary, duty_start, status) "
            "VALUES ('EMP-0001', 'Driver One', '0501111111', 'AB-1234', 'Morning', 'Truck', 3000, '2026-01-01', 'Active')"
        )
        db.execute(
            "INSERT OR IGNORE INTO salary_store "
            "(driver_id, entry_date, salary_month, basic_salary, monthly_basic_salary, ot_amount, net_salary) "
            "VALUES ('EMP-0001', '2026-08-01', ?, 3000, 3000, 150, 3150)",
            (MONTH,),
        )
        store = db.execute(
            "SELECT id FROM salary_store WHERE driver_id='EMP-0001' AND salary_month=?",
            (MONTH,),
        ).fetchone()
        db.execute(
            "INSERT INTO salary_slips "
            "(driver_id, salary_store_id, salary_month, total_deductions, available_advance, "
            " remaining_advance, salary_after_deduction, actual_paid_amount, company_balance_due, "
            " payment_source, paid_by, net_payable, pdf_path) "
            "VALUES ('EMP-0001', ?, ?, 100, 500, 400, 3050, 2000, 1050, 'Cash', 'Admin', 3150, 'slip.pdf')",
            (store["id"], MONTH),
        )
        db.execute(
            "INSERT INTO driver_transactions "
            "(driver_id, entry_date, salary_month, txn_type, source, amount, details) "
            "VALUES ('EMP-0001', '2026-08-01', ?, 'Advance', 'Cash', 500, 'Fuel advance')",
            (MONTH,),
        )
        db.commit()


# ── Upload ─────────────────────────────────────────────────────────

def test_upload_saves_both_documents_and_leaves_others_alone(app, client):
    _seed(app)
    _admin(client)

    resp = _upload_ids(client)
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")

    assert "784-1990-1234567-1" in body          # EID number shows in profile
    assert "1234567" in body                      # license number shows
    assert body.count("data:image/png;base64,") >= 4   # 4 sides rendered

    from app.database import open_db

    with app.app_context():
        db = open_db()
        row = db.execute(
            "SELECT driving_license_no, driving_license_expiry, emirates_id_no, "
            "driving_license_front, emirates_id_back, emirates_id_back_type "
            "FROM employees WHERE employee_id='EMP-0001'"
        ).fetchone()
        assert row["driving_license_no"] == "1234567"
        assert row["driving_license_expiry"] == "2027-05-05"
        assert row["emirates_id_no"] == "784-1990-1234567-1"
        assert row["driving_license_front"]
        assert row["emirates_id_back"]
        assert row["emirates_id_back_type"] == "image/png"

        # every other employee keeps empty columns — nothing is touched
        other = db.execute(
            "SELECT driving_license_no, emirates_id_front FROM employees WHERE employee_id='EMP-0002'"
        ).fetchone()
        assert other["driving_license_no"] is None
        assert other["emirates_id_front"] is None


def test_upload_rejects_non_image_file(app, client):
    _seed(app)
    _admin(client)

    resp = client.post(
        "/hr/employees/EMP-0001/ids",
        data={
            "driving_license_no": "",
            "driving_license_expiry": "",
            "emirates_id_no": "",
            "emirates_id_front": (io.BytesIO(b"%PDF-1.4 not an image"), "x.pdf", "application/pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"only JPG, PNG or WEBP images are allowed" in resp.data

    from app.database import open_db

    with app.app_context():
        db = open_db()
        row = db.execute(
            "SELECT emirates_id_front FROM employees WHERE employee_id='EMP-0001'"
        ).fetchone()
        assert not row["emirates_id_front"]


# ── Merged PDF ─────────────────────────────────────────────────────

def test_employee_ids_pdf_merges_front_and_back(app, client):
    _seed(app)
    _admin(client)
    _upload_ids(client)

    resp = client.get("/hr/employees/EMP-0001/ids/pdf")
    assert resp.status_code == 200
    assert resp.data[:4] == b"%PDF"
    assert "EMP-0001" in resp.headers.get("Content-Disposition", "")

    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(resp.data))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "DRIVING LICENSE" in text
    assert "EMIRATES ID" in text
    assert "1234567" in text
    assert "784-1990-1234567-1" in text
    assert "Front side" in text and "Back side" in text


# ── Status page + bulk ZIP ─────────────────────────────────────────

def test_driver_ids_page_reports_who_is_missing(app, client):
    _seed(app)
    _admin(client)

    resp = client.get("/hr/driver-ids")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")

    assert "Driver One" in body
    assert "Crane One" in body
    assert "Office Boy" not in body          # non-driving staff are excluded
    assert "Missing" in body

    _upload_ids(client)
    resp = client.get("/hr/driver-ids")
    body = resp.data.decode("utf-8", errors="replace")
    assert "Uploaded" in body
    assert "Download all (ZIP" in body       # button appears once something exists


def test_download_all_returns_one_pdf_per_driver(app, client):
    _seed(app)
    _admin(client)
    _upload_ids(client)

    resp = client.get("/hr/driver-ids/download")
    assert resp.status_code == 200
    assert resp.data[:2] == b"PK"
    assert "zip" in resp.headers.get("Content-Type", "")

    zf = zipfile.ZipFile(io.BytesIO(resp.data))
    names = zf.namelist()
    assert len(names) == 1, names            # only the driver who uploaded
    assert names[0].startswith("EMP-0001_")
    assert zf.read(names[0])[:4] == b"%PDF"


def test_download_all_without_any_upload_redirects(app, client):
    _seed(app)
    _admin(client)

    resp = client.get("/hr/driver-ids/download", follow_redirects=True)
    assert resp.status_code == 200
    assert b"nothing to download" in resp.data


# ── Paid salary report ─────────────────────────────────────────────

def test_paid_salary_report_page_shows_paid_balance_ot_and_advance(app, client):
    _seed(app)
    _seed_salary(app)
    _admin(client)

    resp = client.get(f"/hr/paid-salary-report?month={MONTH}")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")

    assert "Driver One" in body
    assert "Office Boy" in body            # every employee shows up, even without salary data
    assert "Crane One" in body
    assert "Actual Paid" in body
    assert "Not Run" in body               # ... flagged as Not Run
    assert "Balance Due" in body
    assert "Overtime Total" in body
    assert "Advance on Drivers" in body
    assert "2,000.00" in body                # actually paid
    assert "1,050.00" in body                # still due
    assert "150.00" in body                  # overtime
    assert "400.00" in body                  # advance outstanding (500 given - 100 deducted)
    assert "Partial" in body                 # 2000 paid of 3050 payable


def test_paid_salary_report_counts_owner_fund_payments(app, client):
    from app.database import open_db

    _seed(app)
    _seed_salary(app)
    _admin(client)

    with app.app_context():
        db = open_db()
        slip = db.execute(
            "SELECT id FROM salary_slips WHERE driver_id='EMP-0001' AND salary_month=?",
            (MONTH,),
        ).fetchone()
        # how salaries are actually handed over (Run Salary → owner fund payout)
        db.execute(
            "INSERT INTO owner_fund_entries "
            "(owner_name, entry_date, amount, received_by, payment_method, details, "
            " transaction_type, source_table, source_id) "
            "VALUES ('nasrullah', '2026-09-05', 700, 'Driver One', 'Cash', ?, "
            " 'Salary Paid', 'salary_slips', ?)",
            (f"Salary Slip {MONTH} — Driver One", slip["id"]),
        )
        db.commit()

    resp = client.get(f"/hr/paid-salary-report?month={MONTH}")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")

    # 2,000 (slip) + 700 (owner fund) paid of 3,050 payable -> 350 still due
    assert "2,700.00" in body        # Actual Paid includes the owner-fund payout
    assert "350.00" in body          # balance shrinks accordingly
    assert "2026-09-05" in body      # Paid On column
    assert "Owner Fund" in body      # payment source tooltip
    assert "Partial" in body


def test_paid_salary_report_excel_download(app, client):
    from openpyxl import load_workbook

    _seed(app)
    _seed_salary(app)
    _admin(client)

    resp = client.get(f"/hr/paid-salary-report/excel?month={MONTH}")
    assert resp.status_code == 200
    assert resp.data[:2] == b"PK"
    assert f"paid_salary_report_{MONTH}.xlsx" in resp.headers.get("Content-Disposition", "")

    wb = load_workbook(io.BytesIO(resp.data))
    ws = wb.active
    heads = [c.value for c in ws[1]]
    for expected in (
        "Employee ID", "Name", "Net Salary", "OT Amount",
        "Advance (Due)", "Deductions", "Actual Paid", "Balance Due", "Payment Status",
    ):
        assert expected in heads, f"missing column, headers={heads}"

    row = [c.value for c in ws[2]]
    assert row[heads.index("Employee ID")] == "EMP-0001"
    assert row[heads.index("Net Salary")] == 3150.0
    assert row[heads.index("OT Amount")] == 150.0
    assert row[heads.index("Advance (Due)")] == 400.0
    assert row[heads.index("Actual Paid")] == 2000.0
    assert row[heads.index("Balance Due")] == 1050.0
    assert row[heads.index("Payment Status")] == "Partial"

    total_row = [c.value for c in ws[ws.max_row]]
    assert total_row[0] == "TOTAL"
    assert total_row[heads.index("Actual Paid")] == 2000.0
    assert total_row[heads.index("Balance Due")] == 1050.0


def test_report_links_exist_and_existing_pages_still_render(app, client):
    _seed(app)
    _admin(client)

    # the employee list carries the new entry button and still lists everyone
    resp = client.get("/hr/employees")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert "Driver IDs" in body
    assert "Driver One" in body

    # salary dashboard links to the new report
    resp = client.get("/hr/salary-dashboard")
    assert resp.status_code == 200
    assert b"Paid Salary Report" in resp.data

    # profile tab renders (empty state before anything is uploaded)
    resp = client.get("/hr/employees/EMP-0001/ids")
    assert resp.status_code == 200
    assert b"No image yet" in resp.data
    assert b"Download PDF" in resp.data


def test_id_status_lists_active_employees_and_dashboard_links_to_it(app, client):
    _seed(app)
    _admin(client)
    _upload_ids(client)          # EMP-0001 now has licence + EID

    resp = client.get("/hr/id-status")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")

    # driving staff and office staff alike — every active employee is listed
    assert "Active employees" in body
    for name in ("Driver One", "Office Boy", "Crane One"):
        assert name in body, f"{name} missing from the status page"

    assert "Uploaded" in body       # EMP-0001 has documents
    assert "Missing" in body        # the rest do not
    assert "Missing only" in body   # quick filter
    assert "Download all (ZIP" in body   # still offered for the driver scope

    # HR dashboard links to the status route
    resp = client.get("/hr")
    assert resp.status_code == 200
    assert b"/hr/id-status" in resp.data

    # the driver-only page keeps excluding non-driving staff
    resp = client.get("/hr/driver-ids")
    assert b"Office Boy" not in resp.data
    assert b"Driver One" in resp.data


def test_driver_ids_page_lists_only_active_drivers(app, client):
    from app.database import open_db

    _seed(app)
    with app.app_context():
        db = open_db()
        db.execute(
            "INSERT OR IGNORE INTO employees "
            "(employee_id, full_name, phone_number, employee_type, department, join_date, status) "
            "VALUES ('EMP-0009', 'Old Driver', '0502222222', 'Driver', 'Transport', '2024-01-01', 'Terminated')"
        )
        db.commit()
    _admin(client)

    resp = client.get("/hr/driver-ids")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert "Driver One" in body       # active driver stays
    assert "Crane One" in body        # active operator stays
    assert "Old Driver" not in body   # terminated driver is hidden

    # the all-employee status page hides non-active staff as well
    resp = client.get("/hr/id-status")
    assert resp.status_code == 200
    assert b"Old Driver" not in resp.data
    assert b"Driver One" in resp.data


def test_vehicle_add_form_keeps_add_action_after_validation_error(app, client):
    """Regression: the Add form must never flip to the edit endpoint.

    The form action used to key off v.plate_no; the add route re-renders with
    v=request.form after a validation error, so the second submit posted to
    /fleet/vehicles/<plate>/edit and flashed "Vehicle not found."
    """
    _admin(client)
    _seed(app)

    # missing vehicle_type -> validation error with the typed plate kept
    rv = client.post(
        "/fleet/vehicles/add",
        data={"plate_no": "99001", "vehicle_type": "", "model": "Hino"},
    )
    assert rv.status_code == 200
    html = rv.get_data(as_text=True)
    assert 'action="/fleet/vehicles/add"' in html
    assert "/fleet/vehicles/99001/edit" not in html

    # completing the form now really adds the vehicle
    rv = client.post(
        "/fleet/vehicles/add",
        data={"plate_no": "99001", "vehicle_type": "Truck", "model": "Hino",
              "year": "2024", "ownership_type": "Company", "vehicle_category": "Solo"},
        follow_redirects=True,
    )
    html = rv.get_data(as_text=True)
    assert "Vehicle not found" not in html
    assert "99001 added" in html

    # the edit form still posts to the edit endpoint
    rv = client.get("/fleet/vehicles/99001/edit")
    assert rv.status_code == 200
    assert 'action="/fleet/vehicles/99001/edit"' in rv.get_data(as_text=True)


def test_technician_login_iphone_hardening_and_case_insensitive(app, client):
    """iPhone Safari: no autocorrect mangling, 16px inputs, case-insensitive code lookup."""
    from werkzeug.security import generate_password_hash

    from app.database import open_db

    _seed(app)
    with app.app_context():
        db = open_db()
        db.execute("DELETE FROM technicians WHERE technician_code = 'IPHONE-T1'")
        db.execute(
            "INSERT INTO technicians (technician_code, user_id, password_hash, phone_number, specialization, status) "
            "VALUES ('IPHONE-T1', 'IphoneTest', ?, '0500000000', 'Tester', 'Active')",
            (generate_password_hash("Secret123"),),
        )
        db.commit()

    try:
        rv = client.get("/technician-login")
        html = rv.get_data(as_text=True)
        assert 'autocapitalize="none"' in html
        assert 'autocorrect="off"' in html
        assert 'autocomplete="current-password"' in html
        assert "font-size:16px" in html
        # login pages are never cached (stale CSRF tokens on mobile Safari)
        assert "no-store" in (rv.headers.get("Cache-Control") or "")

        # lowercase code + uppercase stored -> must still log in (iOS autocapitalize)
        rv = client.post(
            "/technician-login",
            data={"user_id": "iphone-t1", "password": "Secret123"},
        )
        assert rv.status_code == 200
        assert not (rv.headers.get("Location") or "").endswith("/technician-login")
        with client.session_transaction() as sess:
            assert sess.get("technician_code") == "IPHONE-T1"

        # wrong password still rejected with a visible message
        rv = client.post(
            "/technician-login",
            data={"user_id": "IPHONE-T1", "password": "wrong-pass"},
            follow_redirects=True,
        )
        assert "not correct" in rv.get_data(as_text=True)
    finally:
        with app.app_context():
            db = open_db()
            db.execute("DELETE FROM technicians WHERE technician_code = 'IPHONE-T1'")
            db.commit()


def test_document_edit_never_wipes_preview(app, client):
    """Edit re-upload must keep a working flip-card preview when the new file
    cannot be rendered, and must regenerate it when it can (magic-byte sniff,
    even if the browser sends a lying content-type)."""
    import base64 as b64
    from io import BytesIO

    from app.database import open_db

    _seed(app)
    _admin(client)
    tiny_png = b64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    old_thumb = b64.b64encode(b"old-thumb-bytes").decode()
    old_prev = b64.b64encode(b"old-prev-bytes").decode()
    with app.app_context():
        db = open_db()
        db.execute("DELETE FROM documents WHERE doc_name = 'PREVIEW-KEEP-TEST'")
        db.execute(
            "INSERT INTO documents (entity_type, entity_id, doc_name, doc_category, "
            "file_data, file_type, file_size, thumbnail_data, pdf_preview_data) "
            "VALUES ('vehicle', 'T-KEEP', 'PREVIEW-KEEP-TEST', 'Mulkiya', ?, 'image/png', ?, ?, ?)",
            (b64.b64encode(tiny_png).decode(), len(tiny_png), old_thumb, old_prev),
        )
        db.commit()
        doc_id = db.execute(
            "SELECT id FROM documents WHERE doc_name='PREVIEW-KEEP-TEST'"
        ).fetchone()["id"]

    try:
        # 1) unrenderable new file -> old preview must survive
        rv = client.post(
            f"/documents/{doc_id}/edit",
            data={
                "entity_type": "vehicle", "entity_id": "T-KEEP",
                "doc_name": "PREVIEW-KEEP-TEST", "doc_category": "Mulkiya",
                "file": (BytesIO(b"neither pdf nor image"), "junk.txt"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert rv.status_code == 200
        with app.app_context():
            db = open_db()
            row = db.execute(
                "SELECT thumbnail_data t, pdf_preview_data p FROM documents WHERE id=?",
                (doc_id,),
            ).fetchone()
        assert row["t"] == old_thumb, "failed generation wiped thumbnail_data"
        assert row["p"] == old_prev, "failed generation wiped pdf_preview_data"
        # the kept preview still serves
        assert client.get(f"/documents/{doc_id}/preview").status_code == 200

        # 2) valid PNG declared as application/octet-stream -> sniffed + regenerated
        rv = client.post(
            f"/documents/{doc_id}/edit",
            data={
                "entity_type": "vehicle", "entity_id": "T-KEEP",
                "doc_name": "PREVIEW-KEEP-TEST", "doc_category": "Mulkiya",
                "file": (BytesIO(tiny_png), "pic.bin"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert rv.status_code == 200
        with app.app_context():
            db = open_db()
            row = db.execute(
                "SELECT thumbnail_data t, file_type ft FROM documents WHERE id=?",
                (doc_id,),
            ).fetchone()
        assert row["t"] not in (None, "", old_thumb), "thumbnail not regenerated"
        assert row["ft"] == "application/octet-stream"
    finally:
        with app.app_context():
            db = open_db()
            db.execute("DELETE FROM documents WHERE doc_name = 'PREVIEW-KEEP-TEST'")
            db.commit()


def test_salary_dashboard_excel_shows_actual_paid_and_stored(app, client):
    """The salary-dashboard Excel must carry the real money columns — stored
    salary, actually paid (slip truth) and balance — plus a TOTAL row."""
    from io import BytesIO

    from openpyxl import load_workbook

    from app.database import open_db

    _seed(app)
    _admin(client)
    with app.app_context():
        db = open_db()
        db.execute("DELETE FROM salary_slips WHERE salary_month='2026-09' AND driver_id IN ('EMP-0001','EMP-0002')")
        db.execute("DELETE FROM salary_store WHERE salary_month='2026-09' AND driver_id IN ('EMP-0001','EMP-0002')")
        for _did, _bs in (("EMP-0001", 6000), ("EMP-0002", 3000)):
            db.execute(
                "INSERT OR IGNORE INTO drivers (driver_id, full_name, vehicle_no, shift, "
                "vehicle_type, basic_salary) VALUES (?, ?, '0', 'Morning', 'Bus', ?)",
                (_did, _did, _bs),
            )
        db.execute(
            "INSERT INTO salary_store (driver_id, entry_date, salary_month, basic_salary, "
            "monthly_basic_salary, ot_amount, net_salary) "
            "VALUES ('EMP-0001', '2026-09-01', '2026-09', 6000, 6000, 500, 6500)"
        )
        store_id = db.execute(
            "SELECT id FROM salary_store WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
        ).fetchone()["id"]
        db.execute(
            "INSERT INTO salary_slips (driver_id, salary_store_id, salary_month, "
            "salary_after_deduction, actual_paid_amount, net_payable, pdf_path) "
            "VALUES ('EMP-0001', ?, '2026-09', 6200, 5000, 6500, 'x.pdf')",
            (store_id,),
        )
        db.execute(
            "INSERT INTO salary_store (driver_id, entry_date, salary_month, basic_salary, "
            "monthly_basic_salary, net_salary) "
            "VALUES ('EMP-0002', '2026-09-01', '2026-09', 3000, 3000, 3400)"
        )
        db.commit()
        n1 = db.execute("SELECT full_name FROM employees WHERE employee_id='EMP-0001'").fetchone()["full_name"]
        n2 = db.execute("SELECT full_name FROM employees WHERE employee_id='EMP-0002'").fetchone()["full_name"]

    try:
        rv = client.get("/hr/salary-dashboard/download/excel?month=2026-09&status=active")
        assert rv.status_code == 200
        wb = load_workbook(BytesIO(rv.data))
        ws = wb.active
        heads = [c.value for c in ws[1]]
        for h in ("Stored Salary", "Actually Paid", "Balance Due", "Salary Status"):
            assert h in heads, heads
        idx = {h: i for i, h in enumerate(heads)}
        rows = {}
        total_row = None
        for row in ws.iter_rows(min_row=2):
            if row[0].value == "TOTAL":
                total_row = row
                continue
            rows[row[idx["Employee Name"]].value] = row

        r1 = rows[n1]
        assert r1[idx["Stored Salary"]].value == 6500
        assert r1[idx["Actually Paid"]].value == 5000
        assert r1[idx["Balance Due"]].value == 1200  # payable 6200 - paid 5000
        assert r1[idx["Salary Status"]].value == "Paid"
        r2 = rows[n2]
        assert r2[idx["Stored Salary"]].value == 3400
        assert r2[idx["Actually Paid"]].value == 0
        assert r2[idx["Balance Due"]].value == 3400  # unpaid -> full balance
        assert r2[idx["Salary Status"]].value == "Unpaid"
        assert total_row is not None, "missing TOTAL row"
        assert total_row[idx["Actually Paid"]].value >= 5000
        assert total_row[idx["Stored Salary"]].value >= 9900
    finally:
        with app.app_context():
            db = open_db()
            db.execute("DELETE FROM salary_slips WHERE salary_month='2026-09' AND driver_id IN ('EMP-0001','EMP-0002')")
            db.execute("DELETE FROM salary_store WHERE salary_month='2026-09' AND driver_id IN ('EMP-0001','EMP-0002')")
            db.commit()


def test_paid_salary_report_excel_two_months(app, client):
    """The paid-salary report and its Excel must accept a second month and put
    both months (each with its own TOTAL) in one download, while a single-month
    download keeps the exact old layout (header on row 1)."""
    from io import BytesIO

    from openpyxl import load_workbook

    from app.database import open_db

    _seed(app)
    _admin(client)
    with app.app_context():
        db = open_db()
        for _did, _bs in (("EMP-0001", 6000), ("EMP-0002", 3000)):
            db.execute(
                "INSERT OR IGNORE INTO drivers (driver_id, full_name, vehicle_no, shift, "
                "vehicle_type, basic_salary) VALUES (?, ?, '0', 'Morning', 'Bus', ?)",
                (_did, _did, _bs),
            )
        # Sep 2026: EMP-0001 paid 5,000 (slip truth)
        db.execute(
            "INSERT INTO salary_store (driver_id, entry_date, salary_month, basic_salary, "
            "monthly_basic_salary, ot_amount, net_salary) "
            "VALUES ('EMP-0001', '2026-09-01', '2026-09', 6000, 6000, 500, 6500)"
        )
        sid_sep = db.execute(
            "SELECT id FROM salary_store WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
        ).fetchone()["id"]
        db.execute(
            "INSERT INTO salary_slips (driver_id, salary_store_id, salary_month, "
            "salary_after_deduction, actual_paid_amount, net_payable, pdf_path) "
            "VALUES ('EMP-0001', ?, '2026-09', 6200, 5000, 6500, 'x.pdf')",
            (sid_sep,),
        )
        # Aug 2026: EMP-0001 paid 4,000 (slip truth)
        db.execute(
            "INSERT INTO salary_store (driver_id, entry_date, salary_month, basic_salary, "
            "monthly_basic_salary, net_salary) "
            "VALUES ('EMP-0001', '2026-08-01', '2026-08', 6000, 6000, 6500)"
        )
        sid_aug = db.execute(
            "SELECT id FROM salary_store WHERE driver_id='EMP-0001' AND salary_month='2026-08'"
        ).fetchone()["id"]
        db.execute(
            "INSERT INTO salary_slips (driver_id, salary_store_id, salary_month, "
            "salary_after_deduction, actual_paid_amount, net_payable, pdf_path) "
            "VALUES ('EMP-0001', ?, '2026-08', 6500, 4000, 6500, 'y.pdf')",
            (sid_aug,),
        )
        db.commit()

    try:
        # 1) Single month -> layout unchanged: header row at row 1, "#" first cell
        rv = client.get("/hr/paid-salary-report/excel?month=2026-09")
        assert rv.status_code == 200
        ws = load_workbook(BytesIO(rv.data)).active
        assert ws.cell(row=1, column=1).value == "#", "single-month layout changed"

        # 2) Two months -> one file, both sections, one TOTAL each, correct paid sums
        rv = client.get("/hr/paid-salary-report/excel?month=2026-09&month2=2026-08")
        assert rv.status_code == 200
        cd = rv.headers.get("Content-Disposition") or ""
        assert "paid_salary_report_2026-09_2026-08.xlsx" in cd, cd
        ws = load_workbook(BytesIO(rv.data)).active
        section = None
        paid_sums = {"Sep 2026": 0.0, "Aug 2026": 0.0}
        total_rows = []
        for r in range(1, ws.max_row + 1):
            first = ws.cell(row=r, column=1).value
            if first in paid_sums:
                section = first
            elif first == "TOTAL":
                total_rows.append(r)
                section = None
            elif isinstance(first, int) and section:
                paid_sums[section] += ws.cell(row=r, column=12).value or 0
        assert "Sep 2026" in [
            ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)
        ], "missing month sections"
        assert len(total_rows) == 2, f"expected 2 TOTAL rows, got {total_rows}"
        assert paid_sums["Sep 2026"] == 5000, paid_sums
        assert paid_sums["Aug 2026"] == 4000, paid_sums

        # 3) Report page shows both months and the Excel link carries month2
        rv = client.get("/hr/paid-salary-report?month=2026-09&month2=2026-08")
        assert rv.status_code == 200
        html = rv.get_data(as_text=True)
        assert "Sep 2026" in html and "Aug 2026" in html
        assert "month2=2026-08" in html, "Excel link lost month2"
        assert "2nd month" in html, "second-month selector missing"

        # 4) Single-month page still works without month2
        rv = client.get("/hr/paid-salary-report?month=2026-09")
        assert rv.status_code == 200
        html = rv.get_data(as_text=True)
        assert "Sep 2026" in html and "No salary records" not in html
    finally:
        with app.app_context():
            db = open_db()
            db.execute(
                "DELETE FROM salary_slips WHERE salary_month IN ('2026-09','2026-08') "
                "AND driver_id='EMP-0001'"
            )
            db.execute(
                "DELETE FROM salary_store WHERE salary_month IN ('2026-09','2026-08') "
                "AND driver_id='EMP-0001'"
            )
            db.commit()


def test_slip_rerun_reuses_orphaned_payment_entry(app, client):
    """Re-running a salary slip after the old slip was deleted must re-point the
    already-recorded Owner Fund payment instead of creating a second one
    (production incident: Shah Khalid 3,047 x2 = 6,094 in the paid report)."""
    from app.database import open_db

    _seed(app)
    _admin(client)
    with app.app_context():
        db = open_db()
        db.execute(
            "INSERT OR IGNORE INTO drivers (driver_id, full_name, vehicle_no, shift, "
            "vehicle_type, basic_salary) VALUES ('EMP-0001', 'Driver One', '0', 'Morning', 'Bus', 6000)"
        )
        db.execute(
            "DELETE FROM salary_slips WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
        )
        db.execute(
            "DELETE FROM salary_store WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
        )
        db.execute(
            "INSERT INTO salary_store (driver_id, entry_date, salary_month, basic_salary, "
            "monthly_basic_salary, net_salary) "
            "VALUES ('EMP-0001', '2026-09-01', '2026-09', 6000, 6000, 6500)"
        )
        db.commit()
        store_id = db.execute(
            "SELECT id FROM salary_store WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
        ).fetchone()["id"]

    payload = {
        "salary_store_id": str(store_id),
        "deduction_amount": "0",
        "payment_date": "2026-10-05",
        "payment_source": "Owner Fund",
        "paid_by": "",
        "payment_notes": "",
    }
    details = "Salary Slip 2026-09 — Driver One"

    def _funds():
        with app.app_context():
            db = open_db()
            return db.execute(
                "SELECT id, amount, source_id FROM owner_fund_entries WHERE details = ? ORDER BY id",
                (details,),
            ).fetchall()

    try:
        # 1st run: slip + one Owner Fund payment entry
        rv = client.post(
            "/hr/employees/EMP-0001/salary-slip", data=payload, follow_redirects=True
        )
        assert rv.status_code == 200
        f1 = _funds()
        assert len(f1) == 1, f"first run must create exactly one entry, got {len(f1)}"

        # old slip deleted while the payment record was kept (the incident)
        with app.app_context():
            db = open_db()
            db.execute(
                "DELETE FROM salary_slips WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
            )
            db.commit()

        # 2nd run: must REUSE + re-point the existing entry, never duplicate
        rv = client.post(
            "/hr/employees/EMP-0001/salary-slip", data=payload, follow_redirects=True
        )
        assert rv.status_code == 200
        f2 = _funds()
        assert len(f2) == 1, f"duplicate payment entry created: {len(f2)}"
        with app.app_context():
            db = open_db()
            slip = db.execute(
                "SELECT id FROM salary_slips WHERE driver_id='EMP-0001' "
                "AND salary_month='2026-09' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        assert slip is not None, "second run did not create a slip"
        assert f2[0]["source_id"] == slip["id"], (dict(f2[0]), dict(slip))
        assert float(f2[0]["amount"]) == 6500.0

        # paid report shows ONE salary, not two
        with app.app_context():
            from app.hr.routes import _paid_salary_report_rows

            db = open_db()
            rows = [
                r
                for r in _paid_salary_report_rows(db, "2026-09")
                if r["employee_id"] == "EMP-0001"
            ]
        assert rows, "employee missing from paid report"
        assert float(rows[0]["paid"]) == 6500.0, rows[0]["paid"]
        assert rows[0]["status"] == "Paid", rows[0]["status"]
    finally:
        with app.app_context():
            db = open_db()
            db.execute(
                "DELETE FROM owner_fund_entries WHERE details = ?", (details,)
            )
            db.execute(
                "DELETE FROM salary_slips WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
            )
            db.execute(
                "DELETE FROM salary_store WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
            )
            db.commit()


def test_slip_delete_confirm_offers_owner_fund_choice(app, client):
    """Deleting a salary slip must open the confirm page that asks whether the
    linked Owner Fund payment entry should be deleted too — and honour both
    choices (keep = fund survives, delete = fund goes with the slip)."""
    from app.database import open_db

    _seed(app)
    _admin(client)
    details = "Salary Slip 2026-09 — Driver One"

    def _mk_slip_and_fund(db):
        db.execute(
            "INSERT OR IGNORE INTO drivers (driver_id, full_name, vehicle_no, shift, "
            "vehicle_type, basic_salary) VALUES ('EMP-0001', 'Driver One', '0', 'Morning', 'Bus', 6000)"
        )
        db.execute(
            "DELETE FROM owner_fund_entries WHERE details = ?", (details,)
        )
        db.execute(
            "DELETE FROM salary_slips WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
        )
        db.execute(
            "DELETE FROM salary_store WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
        )
        db.execute(
            "INSERT INTO salary_store (driver_id, entry_date, salary_month, basic_salary, "
            "monthly_basic_salary, net_salary) "
            "VALUES ('EMP-0001', '2026-09-01', '2026-09', 6000, 6000, 6500)"
        )
        store_id = db.execute(
            "SELECT id FROM salary_store WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
        ).fetchone()["id"]
        db.execute(
            "INSERT INTO salary_slips (driver_id, salary_store_id, salary_month, "
            "salary_after_deduction, actual_paid_amount, net_payable, payment_source, pdf_path) "
            "VALUES ('EMP-0001', ?, '2026-09', 6500, 6500, 6500, 'Owner Fund', 'x.pdf')",
            (store_id,),
        )
        slip_id = db.execute(
            "SELECT id FROM salary_slips WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
        ).fetchone()["id"]
        db.execute(
            "INSERT INTO owner_fund_entries (owner_name, entry_date, amount, received_by, "
            "payment_method, transaction_type, details, source_table, source_id) "
            "VALUES ('Driver One', '2026-10-05', 6500, 'Driver One', 'Cash', 'OUT', ?, "
            "'salary_slips', ?)",
            (details, slip_id),
        )
        db.commit()
        return store_id, slip_id

    with app.app_context():
        db = open_db()
        store_id, slip_id = _mk_slip_and_fund(db)

    url = f"/hr/employees/EMP-0001/salary-slip/{store_id}/delete"
    try:
        # 1) GET opens the confirm page with the Owner Fund question + choices
        rv = client.get(url)
        assert rv.status_code == 200
        html = rv.get_data(as_text=True)
        assert "Do you want to delete this from Owner Fund report too?" in html
        assert "Yes, delete both" in html
        assert "No, keep Owner Fund entry" in html
        assert "AED 6500" in html

        # 2) choice = NO -> slip gone, Owner Fund entry KEPT (flash says so)
        rv = client.post(url, data={"delete_owner_fund": "no"}, follow_redirects=True)
        assert rv.status_code == 200
        with app.app_context():
            db = open_db()
            slips = db.execute(
                "SELECT COUNT(*) c FROM salary_slips WHERE id=?", (slip_id,)
            ).fetchone()["c"]
            funds = db.execute(
                "SELECT COUNT(*) c FROM owner_fund_entries WHERE source_id=?", (slip_id,)
            ).fetchone()["c"]
        assert slips == 0, "slip not deleted"
        assert funds == 1, "Owner Fund entry must be KEPT on 'no'"
        assert "Owner Fund entry kept" in rv.get_data(as_text=True)

        # 3) choice = YES -> new slip + linked fund both deleted
        with app.app_context():
            db = open_db()
            store_id, slip_id = _mk_slip_and_fund(db)
        url = f"/hr/employees/EMP-0001/salary-slip/{store_id}/delete"
        rv = client.post(url, data={"delete_owner_fund": "yes"}, follow_redirects=True)
        assert rv.status_code == 200
        with app.app_context():
            db = open_db()
            slips = db.execute(
                "SELECT COUNT(*) c FROM salary_slips WHERE id=?", (slip_id,)
            ).fetchone()["c"]
            funds = db.execute(
                "SELECT COUNT(*) c FROM owner_fund_entries WHERE source_id=?", (slip_id,)
            ).fetchone()["c"]
        assert slips == 0, "slip not deleted"
        assert funds == 0, "Owner Fund entry must be deleted on 'yes'"
    finally:
        with app.app_context():
            db = open_db()
            db.execute("DELETE FROM owner_fund_entries WHERE details = ?", (details,))
            db.execute(
                "DELETE FROM salary_slips WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
            )
            db.execute(
                "DELETE FROM salary_store WHERE driver_id='EMP-0001' AND salary_month='2026-09'"
            )
            db.commit()
