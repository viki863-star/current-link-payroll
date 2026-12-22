from werkzeug.security import generate_password_hash

from app.database import open_db
from app.supplier.routes import _ensure_tables


def seed(app, staff_code="STF-001"):
    with app.app_context():
        db = open_db()
        _ensure_tables()
        db.execute(
            "INSERT INTO technicians (technician_code, party_code, status) VALUES (?, NULL, 'Active')",
            (staff_code,),
        )
        db.execute(
            "INSERT INTO field_staff (staff_id, full_name, username, password_hash, is_active) VALUES (?, ?, ?, ?, 1)",
            (staff_code, "Test Staff", f"user_{staff_code}", generate_password_hash("1234")),
        )
        db.execute(
            "INSERT INTO vehicles (plate_no, vehicle_type, status) VALUES ('V-101', 'Tanker', 'Active')",
        )
        db.commit()


def seed_invoice(app):
    with app.app_context():
        db = open_db()
        db.execute(
            "INSERT INTO suppliers (supplier_code, supplier_name, supplier_type) VALUES ('SUP-1', 'Main Supplier', 'with_invoice')",
        )
        db.execute(
            "INSERT INTO supplier_invoices (supplier_id, invoice_no, invoice_date, amount, vat_percentage, vat_amount, total_amount, status) "
            "VALUES (1, 'INV-MAIN', '2026-08-04', 100, 5.0, 5.0, 105.0, 'approved')"
        )
        db.commit()


def test_purchase_report_includes_tax_papers(app, client):
    seed(app, "STF-001")
    seed_invoice(app)
    with app.app_context():
        db = open_db()
        db.execute(
            "INSERT INTO maintenance_papers (paper_no, paper_date, tax_mode, supplier_name, supplier_trn, supplier_bill_no, work_summary, subtotal, tax_amount, total_amount, review_status) "
            "VALUES ('PP-01', '2026-08-01', 'Tax Invoice', 'Garage A', 'TRN1', 'INV-A', 'Work A', 90, 4.5, 94.5, 'Approved')"
        )
        db.execute(
            "INSERT INTO maintenance_papers (paper_no, paper_date, tax_mode, supplier_name, subtotal, tax_amount, total_amount, review_status) "
            "VALUES ('PP-02', '2026-08-02', 'Without Tax', 'Cash Shop', 120, 0, 120, 'Approved')"
        )
        db.execute(
            "INSERT INTO maintenance_jobs (vehicle_id, staff_id, amount, category, description, status, supplier_name, supplier_bill_no, tax_mode, tax_amount, paper_date) "
            "VALUES ('V-101', 'STF-001', 210, 'Tyre', 'Tyre work', 'approved', 'Garage J', 'INV-J', 'Tax Invoice', 10, '2026-08-03')"
        )
        db.commit()

    with client.session_transaction() as s:
        s["role"] = "admin"
        s["display_name"] = "Admin"

    resp = client.get("/supplier/purchase-report")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    # Tax papers show up
    assert "PP-01" in body
    assert "94.50" in body
    assert "4.50" in body
    # Approved tax job shows up
    assert "JOB-" in body
    assert "210.00" in body
    assert "Garage J" in body
    # Supplier invoice row (must not crash on paper_no)
    assert "INV-MAIN" in body
    assert "Main Supplier" in body
    assert "105.00" in body
    # Without-tax paper must NOT appear
    assert "PP-02" not in body
    # Totals: net 290 + 100 = 390, vat 14.5 + 5 = 19.5, gross 304.5 + 105 = 409.5
    assert "390.00" in body
    assert "19.50" in body
    assert "409.50" in body

    # Date filter includes only records in range
    filtered = client.get("/supplier/purchase-report?from=2026-08-02&to=2026-08-02")
    fbody = filtered.data.decode("utf-8", errors="replace")
    assert "PP-02" not in fbody  # PP-02 is without tax; not shown either way
    assert "PP-01" not in fbody
    assert "JOB-" not in fbody
    assert "INV-MAIN" not in fbody


def test_purchase_report_excel_export(app, client):
    seed(app, "STF-003")
    seed_invoice(app)
    with app.app_context():
        db = open_db()
        db.execute(
            "INSERT INTO maintenance_papers (paper_no, paper_date, tax_mode, supplier_name, supplier_trn, supplier_bill_no, work_summary, subtotal, tax_amount, total_amount, review_status) "
            "VALUES ('PP-01', '2026-08-01', 'Tax Invoice', 'Garage A', 'TRN1', 'INV-A', 'Work A', 90, 4.5, 94.5, 'Approved')"
        )
        db.execute(
            "INSERT INTO maintenance_jobs (vehicle_id, staff_id, amount, category, description, status, supplier_name, supplier_bill_no, tax_mode, tax_amount, paper_date) "
            "VALUES ('V-101', 'STF-003', 210, 'Tyre', 'Tyre work', 'approved', 'Garage J', 'INV-J', 'Tax Invoice', 10, '2026-08-03')"
        )
        db.commit()

    with client.session_transaction() as s:
        s["role"] = "admin"
        s["display_name"] = "Admin"

    resp = client.get("/supplier/purchase-report/export/excel?from=2026-08-01&to=2026-08-31")
    assert resp.status_code == 200
    assert resp.mimetype == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert resp.headers["Content-Disposition"]
    xlsx = resp.data
    assert xlsx[:2] == b"PK"

    from io import BytesIO
    from openpyxl import load_workbook
    ws = load_workbook(BytesIO(xlsx)).active
    cols = [ws.cell(row=1, column=ci).value for ci in range(1, 8)]
    assert cols == ["Date", "Type", "Ref / Invoice No", "Supplier", "Net Purchase (AED)", "VAT (AED)", "GROSS Purchase (AED)"]
    assert ws.cell(row=2, column=1).value == "Period: 2026-08-01 to 2026-08-31"
    print("EXCEL EXPORT COLS:", cols)

    values = [(ws.cell(row=r, column=1).value, ws.cell(row=r, column=2).value) for r in range(3, ws.max_row + 1)]
    print("EXCEL ROWS:", values)
    suppliers = [ws.cell(row=r, column=4).value for r in range(3, ws.max_row + 1)]
    print("EXCEL SUPPLIERS:", suppliers)
    assert any("Garage" in (n or "") for n in suppliers)


def test_purchase_report_pdf_export(app, client):
    seed(app, "STF-004")
    seed_invoice(app)
    with client.session_transaction() as s:
        s["role"] = "admin"
        s["display_name"] = "Admin"

    resp = client.get("/supplier/purchase-report/export/pdf?from=2026-08-01&to=2026-08-04")
    assert resp.status_code == 200
    assert resp.mimetype == "application/pdf"
    assert resp.data[:4] == b"%PDF"
    assert "Supplier_Purchase_Report_2026-08-01_to_2026-08-04.pdf" in resp.headers["Content-Disposition"]


def test_purchase_report_excel_respects_filters(app, client):
    seed(app, "STF-005")
    seed_invoice(app)
    with app.app_context():
        db = open_db()
        db.execute(
            "INSERT INTO maintenance_papers (paper_no, paper_date, tax_mode, supplier_name, subtotal, tax_amount, total_amount, review_status) "
            "VALUES ('PP-01', '2026-08-01', 'Tax Invoice', 'Garage A', 90, 4.5, 94.5, 'Approved')"
        )
        db.commit()

    with client.session_transaction() as s:
        s["role"] = "admin"
        s["display_name"] = "Admin"

    resp = client.get("/supplier/purchase-report/export/excel?from=2026-08-02&to=2026-08-31")
    assert resp.status_code == 200
    from io import BytesIO
    from openpyxl import load_workbook
    ws = load_workbook(BytesIO(resp.data)).active
    rows = list(ws.iter_rows(min_row=3, values_only=True))
    print("EXCEL FILTERED ROWS:", rows[:3])
    paper_present = [r for r in rows if r and r[0] is not None and "Garage A" == r[3]]
    assert not paper_present, "Garage A (PP-01 on 08-01) must be excluded by from=08-02"
    in_range = [r for r in rows if r and r[0] is not None and r[3] == "Main Supplier"]
    assert in_range, "Main Supplier invoice within range must be included"


def test_purchase_report_no_tax_records_empty(app, client):
    seed(app, "STF-002")
    with client.session_transaction() as s:
        s["role"] = "admin"
        s["display_name"] = "Admin"
    resp = client.get("/supplier/purchase-report")
    assert resp.status_code == 200
    assert "No purchase records found" in resp.data.decode("utf-8", errors="replace")