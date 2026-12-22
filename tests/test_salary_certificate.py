"""Salary certificate: preview tab + PDF download (read-only routes).

The certificate states what is *payable* — never that cash was paid —
and both routes only read from employees / salary_store / company_profile.
"""

import re
from io import BytesIO

EMP = "EMP-0027"


def _admin(client):
    with client.session_transaction() as s:
        s["role"] = "admin"
        s["admin_workspace"] = "universal"


def _seed(app):
    from app.database import open_db
    from app.hr.routes import ensure_employees_table

    with app.app_context():
        ensure_employees_table()
        db = open_db()
        db.execute(
            "INSERT OR IGNORE INTO employees "
            "(employee_id, full_name, phone_number, employee_type, department, designation, "
            " contract_type, join_date, basic_salary, nationality, passport_no, status) "
            "VALUES (?, 'Dil Rooz', '0502222222', 'Driver', 'Transport', 'Water Tanker Driver', "
            " 'Permanent', '2026-01-01', 3000, 'Pakistani', 'AB1234567', 'Active')",
            (EMP,),
        )
        db.execute(
            "INSERT OR IGNORE INTO drivers "
            "(driver_id, full_name, phone_number, vehicle_no, shift, vehicle_type, basic_salary, duty_start, status) "
            "VALUES (?, 'Dil Rooz', '0502222222', '37977', 'Morning', 'Truck', 3000, '2026-01-01', 'Active')",
            (EMP,),
        )
        db.execute(
            "INSERT INTO salary_store "
            "(driver_id, entry_date, salary_month, basic_salary, monthly_basic_salary, "
            " ot_amount, net_salary) "
            "VALUES (?, '2026-10-01', '2026-10', 3000, 3000, 0, 3000)",
            (EMP,),
        )
        db.commit()


def test_preview_tab_renders(client, app):
    _seed(app)
    _admin(client)
    r = client.get(f"/hr/employees/{EMP}/salary-certificate")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "SALARY CERTIFICATE" in html
    assert "TO WHOM IT MAY CONCERN" in html
    assert "Dil Rooz" in html
    assert "Water Tanker Driver" in html
    assert "3,000.00" in html          # comma-formatted, matches the PDF
    assert "36,000.00" in html          # annual = monthly x 12
    assert "Three Thousand Dirhams Only" in html
    assert f"SC-{EMP}-" in html         # reference number
    assert "not a promise of payment" in html  # money-truth disclaimer
    assert "Download PDF" in html


def test_pdf_downloads_and_reads_back(client, app):
    _seed(app)
    _admin(client)
    r = client.get(f"/hr/employees/{EMP}/salary-certificate/pdf")
    assert r.status_code == 200
    assert r.headers.get("Content-Type") == "application/pdf"
    assert "Salary_Certificate" in r.headers.get("Content-Disposition", "")
    data = r.data
    assert data[:5] == b"%PDF-"

    from pypdf import PdfReader

    text = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(data)).pages)
    compact = re.sub(r"\s+", "", text)
    assert "SALARYCERTIFICATE" in compact
    assert "TOWHOMITMAYCONCERN" in compact
    assert EMP in text
    assert "Three Thousand Dirhams Only" in text
    assert "official purposes" in text
    # money-truth: payable language, never "paid"
    assert "notapromiseofpayment" in compact
    assert "hasbeenpaid" not in compact.lower()
    assert "salarypaid" not in compact.lower()


def test_purpose_param_flows_to_preview_and_pdf(client, app):
    _seed(app)
    _admin(client)
    r = client.get(
        f"/hr/employees/{EMP}/salary-certificate",
        query_string={"purpose": "visa processing - immigration"},
    )
    assert r.status_code == 200
    assert "visa processing - immigration" in r.get_data(as_text=True)

    r2 = client.get(
        f"/hr/employees/{EMP}/salary-certificate/pdf",
        query_string={"purpose": "visa processing - immigration"},
    )
    assert r2.status_code == 200
    from pypdf import PdfReader

    text = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(r2.data)).pages)
    assert "visa processing - immigration" in text


def test_profile_header_has_certificate_button(client, app):
    _seed(app)
    _admin(client)
    r = client.get(f"/hr/employees/{EMP}", follow_redirects=True)
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "salary-certificate" in html
    assert "Salary Certificate" in html


def test_unknown_employee_redirects(client, app):
    _admin(client)
    r = client.get("/hr/employees/EMP-9999/salary-certificate")
    assert r.status_code == 302
    r2 = client.get("/hr/employees/EMP-9999/salary-certificate/pdf")
    assert r2.status_code == 302
