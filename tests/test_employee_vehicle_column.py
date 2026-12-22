"""Employee list downloads must carry a Vehicle Number column.

Drivers / crane operators get their plate number; other roles stay blank.
Covers both exports: Excel (`/hr/employees/download/excel`) and PDF.
"""

from io import BytesIO


def _seed(app):
    from app.database import open_db
    from app.hr.routes import ensure_employees_table

    with app.app_context():
        ensure_employees_table()
        db = open_db()
        db.execute(
            "INSERT OR IGNORE INTO employees "
            "(employee_id, full_name, phone_number, employee_type, department, join_date, status) "
            "VALUES ('EMP-0001', 'Zubair Ahmed', '0501111111', 'Driver', 'Transport', '2026-01-01', 'Active')"
        )
        db.execute(
            "INSERT OR IGNORE INTO employees "
            "(employee_id, full_name, phone_number, employee_type, department, join_date, status) "
            "VALUES ('EMP-0002', 'Office Boy', '0502222222', 'Staff', 'Admin', '2026-01-01', 'Active')"
        )
        db.execute(
            "INSERT OR IGNORE INTO employees "
            "(employee_id, full_name, phone_number, employee_type, department, join_date, status) "
            "VALUES ('EMP-0003', 'Crane Man', '0503333333', 'Crane Operator', 'Transport', '2026-01-01', 'Active')"
        )
        # driver/operator rows resolve their plate from `drivers.vehicle_no`
        for eid, name, plate in (
            ("EMP-0001", "Zubair Ahmed", "AB-4477"),
            ("EMP-0003", "Crane Man", "17201"),
        ):
            db.execute(
                "INSERT OR IGNORE INTO drivers "
                "(driver_id, full_name, phone_number, vehicle_no, shift, vehicle_type, basic_salary, duty_start, status) "
                "VALUES (?, ?, ?, ?, 'Morning', 'Truck', 0, '2026-01-01', 'Active')",
                (eid, name, "0501111111", plate),
            )
        db.commit()


def _admin_session(client):
    with client.session_transaction() as s:
        s["role"] = "admin"
        s["admin_workspace"] = "universal"


def test_employee_excel_has_vehicle_number_column(app, client):
    _seed(app)
    _admin_session(client)

    resp = client.get("/hr/employees/download/excel")
    assert resp.status_code == 200
    assert resp.data[:2] == b"PK"  # it really is an xlsx

    from openpyxl import load_workbook

    wb = load_workbook(BytesIO(resp.data))
    ws = wb.active

    heads = [c.value for c in ws[1]]
    assert "Vehicle Number" in heads, f"column missing, headers={heads}"
    idx = heads.index("Vehicle Number")

    plate_by_emp = {row[0].value: row[idx].value for row in ws.iter_rows(min_row=2)}

    # Driver + Crane Operator → plate number present
    assert plate_by_emp.get("EMP-0001") == "AB-4477"
    assert plate_by_emp.get("EMP-0003") == "17201"
    # Non-driving role → blank, not a fake value
    assert not plate_by_emp.get("EMP-0002")

    # other columns must still be intact
    for expected in ("Employee ID", "Full Name", "Salary (AED)", "Status", "Termination Date"):
        assert expected in heads


def test_employee_pdf_has_vehicle_column(app, client):
    _seed(app)
    _admin_session(client)

    resp = client.get("/hr/employees/download/pdf")
    assert resp.status_code == 200
    assert resp.data[:4] == b"%PDF"

    from pypdf import PdfReader

    reader = PdfReader(BytesIO(resp.data))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)

    assert "Vehicle" in text
    assert "AB-4477" in text        # driver's plate printed
    assert "17201" in text          # operator's plate printed


def test_employee_list_page_still_shows_vehicle(app, client):
    _seed(app)
    _admin_session(client)

    resp = client.get("/hr/employees")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert "Vehicle" in body
    assert "Zubair Ahmed" in body
