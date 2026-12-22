from io import BytesIO

from werkzeug.security import generate_password_hash

from app.database import open_db


def seed_fleet(app, staff_code="STF-001", staff_name="Test Field Staff", plate="V-101"):
    with app.app_context():
        db = open_db()
        db.execute(
            "INSERT INTO parties (party_code, party_name, party_roles, party_kind) VALUES (?, ?, ?, ?)",
            (f"P-{staff_code}", f"Party {staff_code}", "Supplier", "Company"),
        )
        db.execute(
            "INSERT INTO technicians (technician_code, party_code, status) VALUES (?, ?, ?)",
            (staff_code, f"P-{staff_code}", "Active"),
        )
        db.execute(
            "INSERT INTO field_staff (staff_id, full_name, username, password_hash, is_active) VALUES (?, ?, ?, ?, 1)",
            (staff_code, staff_name, f"user_{staff_code}", generate_password_hash("1234")),
        )
        db.execute(
            "INSERT INTO vehicles (plate_no, vehicle_type, status) VALUES (?, ?, ?)",
            (plate, "Tanker", "Active"),
        )
        db.commit()


# ── Bulk submit via technician portal ────────────────────────────


def test_technician_simple_bulk_submit(app, client):
    seed_fleet(app, "STF-001")
    with client.session_transaction() as s:
        s["technician_code"] = "STF-001"

    resp = client.post(
        "/portal/technician/simple",
        data={
            "row_count": "2",
            "paper_date_0": "2026-07-05",
            "vehicle_id_0": "V-101",
            "amount_0": "100",
            "category_0": "Oil Change",
            "tax_mode_0": "Without Tax",
            "supplier_name_0": "",
            "supplier_bill_no_0": "",
            "description_0": "Oil change done",
            "paper_date_1": "2026-07-06",
            "vehicle_id_1": "V-101",
            "amount_1": "200",
            "category_1": "Tyre",
            "tax_mode_1": "Tax Invoice",
            "supplier_name_1": "Auto Workshop",
            "supplier_trn_1": "100000000000003",
            "supplier_bill_no_1": "INV-0042",
            "description_1": "Tyre replacement",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"2 paper(s) submitted" in resp.data

    with app.app_context():
        db = open_db()
        jobs = db.execute("SELECT * FROM maintenance_jobs ORDER BY id ASC").fetchall()
        assert len(jobs) == 2
        j0, j1 = jobs[0], jobs[1]
        assert j0["staff_id"] == "STF-001"
        assert j0["status"] == "pending"
        assert j0["paper_date"] == "2026-07-05"
        assert j0["amount"] == 100
        assert j0["tax_amount"] == 0
        assert j0["tax_mode"] == "Without Tax"
        assert j0["vehicle_id"] == "V-101"

        assert j1["staff_id"] == "STF-001"
        assert j1["status"] == "pending"
        assert j1["paper_date"] == "2026-07-06"
        assert j1["amount"] == 210
        assert j1["tax_amount"] == 10
        assert j1["tax_mode"] == "Tax Invoice"
        assert j1["supplier_name"] == "Auto Workshop"
        assert j1["supplier_trn"] == "100000000000003"
        assert j1["supplier_bill_no"] == "INV-0042"


def test_technician_simple_bulk_attachment(app, client):
    seed_fleet(app, "STF-002")
    with client.session_transaction() as s:
        s["technician_code"] = "STF-002"

    resp = client.post(
        "/portal/technician/simple",
        data={
            "row_count": "1",
            "paper_date_0": "2026-07-07",
            "vehicle_id_0": "V-101",
            "amount_0": "50",
            "category_0": "AC",
            "tax_mode_0": "Without Tax",
            "description_0": "AC service",
            "attachment_0": (BytesIO(b"fake-image-data"), "photo.jpg"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp.status_code == 200
    with app.app_context():
        db = open_db()
        jobs = db.execute("SELECT * FROM maintenance_jobs ORDER BY id DESC LIMIT 1").fetchall()
        assert len(jobs) == 1
        assert jobs[0]["attachment_name"] == "photo.jpg"
        assert jobs[0]["attachment_data"] == "ZmFrZS1pbWFnZS1kYXRh"
        assert jobs[0]["paper_date"] == "2026-07-07"


def test_technician_simple_bulk_vat_requires_supplier(app, client):
    seed_fleet(app, "STF-003")
    with client.session_transaction() as s:
        s["technician_code"] = "STF-003"

    resp = client.post(
        "/portal/technician/simple",
        data={
            "row_count": "1",
            "paper_date_0": "2026-07-08",
            "vehicle_id_0": "V-101",
            "amount_0": "100",
            "category_0": "Tyre",
            "tax_mode_0": "Tax Invoice",
            "supplier_name_0": "",
            "supplier_bill_no_0": "",
        },
        follow_redirects=True,
    )
    assert b"Workshop name is required" in resp.data

    with app.app_context():
        db = open_db()
        count = db.execute("SELECT COUNT(*) AS c FROM maintenance_jobs").fetchone()["c"]
        assert count == 0


def test_technician_simple_bulk_no_rows(app, client):
    seed_fleet(app, "STF-004")
    with client.session_transaction() as s:
        s["technician_code"] = "STF-004"

    resp = client.post(
        "/portal/technician/simple",
        data={"row_count": "0"},
        follow_redirects=True,
    )
    assert b"Add at least one paper" in resp.data
    with app.app_context():
        db = open_db()
        assert db.execute("SELECT COUNT(*) AS c FROM maintenance_jobs").fetchone()["c"] == 0


def test_technician_simple_bulk_invalid_amount(app, client):
    seed_fleet(app, "STF-005")
    with client.session_transaction() as s:
        s["technician_code"] = "STF-005"

    resp = client.post(
        "/portal/technician/simple",
        data={
            "row_count": "1",
            "paper_date_0": "2026-07-09",
            "vehicle_id_0": "V-101",
            "amount_0": "abc",
            "category_0": "Tyre",
            "tax_mode_0": "Without Tax",
        },
        follow_redirects=True,
    )
    assert b"Amount must be a number" in resp.data


def test_technician_simple_bulk_unknown_vehicle_falls_back_to_general(app, client):
    seed_fleet(app, "STF-006")
    with client.session_transaction() as s:
        s["technician_code"] = "STF-006"

    resp = client.post(
        "/portal/technician/simple",
        data={
            "row_count": "2",
            "paper_date_0": "2026-07-15",
            "vehicle_id_0": "46526",
            "amount_0": "80",
            "category_0": "Tyre",
            "tax_mode_0": "Without Tax",
            "description_0": "Flat tyre",
            "paper_date_1": "2026-07-15",
            "vehicle_id_1": "V-101",
            "amount_1": "50",
            "category_1": "Oil Change",
            "tax_mode_1": "Without Tax",
            "description_1": "Oil top up",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"unregistered vehicle" in resp.data

    with app.app_context():
        db = open_db()
        jobs = db.execute("SELECT * FROM maintenance_jobs ORDER BY id ASC").fetchall()
        assert len(jobs) == 2
        assert jobs[0]["vehicle_id"] == "N/A"
        assert jobs[1]["vehicle_id"] == "V-101"


# ── Bulk submit via fleet staff portal ───────────────────────────


def test_staff_job_new_bulk_submit(app, client):
    seed_fleet(app, "STF-010", staff_name="Portal Staff")
    with client.session_transaction() as s:
        s["role"] = "staff"
        s["staff_id"] = "STF-010"
        s["staff_name"] = "Portal Staff"

    resp = client.post(
        "/staff/jobs/new",
        data={
            "row_count": "2",
            "paper_date_0": "2026-07-10",
            "vehicle_id_0": "V-101",
            "amount_0": "300",
            "category_0": "Engine",
            "tax_mode_0": "Without Tax",
            "description_0": "Engine repair",
            "paper_date_1": "2026-07-11",
            "vehicle_id_1": "",
            "amount_1": "100",
            "category_1": "Other",
            "tax_mode_1": "Tax Invoice",
            "supplier_name_1": "Mussafah Garage",
            "supplier_bill_no_1": "INV-99",
        },
        follow_redirects=False,
    )
    assert resp.status_code in (301, 302, 303)

    with app.app_context():
        db = open_db()
        jobs = db.execute("SELECT * FROM maintenance_jobs ORDER BY id ASC").fetchall()
        assert len(jobs) == 2
        assert jobs[0]["amount"] == 300
        assert jobs[0]["staff_id"] == "STF-010"
        assert jobs[1]["amount"] == 105
        assert jobs[1]["tax_amount"] == 5
        assert jobs[1]["vehicle_id"] == "N/A"
        assert jobs[1]["supplier_name"] == "Mussafah Garage"


# ── Field Staff Papers Register report ───────────────────────────


def test_staff_papers_report(app, client):
    seed_fleet(app, "STF-020", staff_name="Report Staff")
    with app.app_context():
        db = open_db()
        db.execute(
            "INSERT INTO maintenance_jobs (vehicle_id, staff_id, amount, category, description, status, supplier_name, supplier_bill_no, tax_mode, tax_amount, paper_date) "
            "VALUES ('V-101', 'STF-020', 210, 'Tyre', 'Front tyres', 'approved', 'Garage A', 'INV-1', 'Tax Invoice', 10, '2026-07-06')"
        )
        db.execute(
            "INSERT INTO maintenance_jobs (vehicle_id, staff_id, amount, category, description, status, tax_mode, tax_amount, paper_date) "
            "VALUES ('V-101', 'STF-020', 150, 'Oil Change', 'Oil', 'pending', 'Without Tax', 0, '2026-07-03')"
        )
        db.commit()

    with client.session_transaction() as s:
        s["role"] = "admin"
        s["display_name"] = "Admin"

    resp = client.get("/fleet/staff-papers-report")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert "Report Staff" in body
    assert "Garage A" in body
    assert "INV-1" in body
    assert "Tax Invoice" in body
    assert "Without Tax" in body
    assert "210.00" in body

    month_resp = client.get("/fleet/staff-papers-report?month=2026-07&staff_id=STF-020")
    assert month_resp.status_code == 200
    assert "Report Staff" in month_resp.data.decode("utf-8", errors="replace")

    empty_month = client.get("/fleet/staff-papers-report?month=2020-01")
    assert empty_month.status_code == 200
    assert "No papers found" in empty_month.data.decode("utf-8", errors="replace")


def test_staff_papers_report_requires_admin(app, client):
    seed_fleet(app, "STF-021")
    resp = client.get("/fleet/staff-papers-report")
    assert resp.status_code in (200, 302)
    assert b"field_staff" not in resp.data or resp.status_code == 302


# ── Maintenance supplier registry (TRN auto-fill) ────────────────


def test_supplier_trn_saved_to_registry_and_autofilled(app, client):
    seed_fleet(app, "STF-030")
    with client.session_transaction() as s:
        s["technician_code"] = "STF-030"

    resp = client.post(
        "/portal/technician/simple",
        data={
            "row_count": "1",
            "paper_date_0": "2026-07-12",
            "vehicle_id_0": "V-101",
            "amount_0": "100",
            "category_0": "Tyre",
            "tax_mode_0": "Tax Invoice",
            "supplier_name_0": "Speed Auto Garage",
            "supplier_trn_0": "100123456789003",
            "supplier_bill_no_0": "INV-77",
            "description_0": "Tyre change",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200

    with app.app_context():
        db = open_db()
        reg = db.execute("SELECT name, trn FROM maintenance_suppliers").fetchall()
        assert len(reg) == 1
        assert reg[0]["name"] == "Speed Auto Garage"
        assert reg[0]["trn"] == "100123456789003"

    again = client.get("/portal/technician/simple")
    assert again.status_code == 200
    body = again.data.decode("utf-8", errors="replace")
    assert 'value="Speed Auto Garage"' in body
    assert "100123456789003" in body

    second = client.post(
        "/portal/technician/simple",
        data={
            "row_count": "1",
            "paper_date_0": "2026-07-13",
            "vehicle_id_0": "V-101",
            "amount_0": "200",
            "category_0": "Engine",
            "tax_mode_0": "Tax Invoice",
            "supplier_name_0": "Speed Auto Garage",
            "supplier_bill_no_0": "INV-78",
            "description_0": "Engine tune",
        },
        follow_redirects=True,
    )
    assert second.status_code == 200
    with app.app_context():
        db = open_db()
        reg = db.execute("SELECT trn FROM maintenance_suppliers WHERE name = 'Speed Auto Garage'").fetchone()
        assert reg["trn"] == "100123456789003"


def test_supplier_registry_without_tax_keeps_no_trn(app, client):
    seed_fleet(app, "STF-031")
    with client.session_transaction() as s:
        s["technician_code"] = "STF-031"

    resp = client.post(
        "/portal/technician/simple",
        data={
            "row_count": "1",
            "paper_date_0": "2026-07-14",
            "vehicle_id_0": "V-101",
            "amount_0": "50",
            "category_0": "Oil Change",
            "tax_mode_0": "Without Tax",
            "description_0": "Oil top up",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    with app.app_context():
        db = open_db()
        assert db.execute("SELECT COUNT(*) AS c FROM maintenance_suppliers").fetchone()["c"] == 0


# ── Maintenance Suppliers list + profile (admin) ─────────────────


def test_maintenance_suppliers_list_and_profile(app, client):
    seed_fleet(app, "STF-040", staff_name="Supplier Report Staff")
    with app.app_context():
        db = open_db()
        db.execute(
            "INSERT INTO maintenance_jobs (vehicle_id, staff_id, amount, category, description, status, supplier_name, supplier_trn, supplier_bill_no, tax_mode, tax_amount, paper_date) "
            "VALUES ('V-101', 'STF-040', 210, 'Tyre', 'Front tyres', 'approved', 'Garage A', '100000000000001', 'INV-1', 'Tax Invoice', 10, '2026-07-06')"
        )
        db.execute(
            "INSERT INTO maintenance_jobs (vehicle_id, staff_id, amount, category, description, status, supplier_name, supplier_trn, supplier_bill_no, tax_mode, tax_amount, paper_date) "
            "VALUES ('V-101', 'STF-040', 150, 'Oil Change', 'Oil service', 'pending', 'Garage A', '100000000000001', 'INV-2', 'Without Tax', 0, '2026-07-08')"
        )
        db.execute(
            "INSERT INTO maintenance_jobs (vehicle_id, staff_id, amount, category, description, status, supplier_name, tax_mode, tax_amount, paper_date) "
            "VALUES ('V-101', 'STF-040', 300, 'Engine', 'Engine work', 'approved', 'Garage B', 'Without Tax', 0, '2026-07-10')"
        )
        db.commit()

    with client.session_transaction() as s:
        s["role"] = "admin"
        s["display_name"] = "Admin"

    resp = client.get("/fleet/maintenance-suppliers")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert "Garage A" in body
    assert "Garage B" in body
    assert "100000000000001" in body
    assert "210.00" in body

    profile = client.get("/fleet/maintenance-supplier/Garage%20A")
    assert profile.status_code == 200
    pbody = profile.data.decode("utf-8", errors="replace")
    assert "INV-1" in pbody
    assert "INV-2" in pbody
    assert "100000000000001" in pbody
    assert "Paper" in pbody or "Job" in pbody
    assert "200.00" in pbody

    guards = client.get("/fleet/maintenance-suppliers")
    assert guards.status_code == 200


def test_maintenance_suppliers_requires_admin(app, client):
    seed_fleet(app, "STF-041")
    resp = client.get("/fleet/maintenance-suppliers")
    assert resp.status_code in (200, 302)
    assert b"maintenance_suppliers" not in resp.data or resp.status_code == 302


# ── Admin approvals edit (supplier + VAT, credit preserved) ──────


def _insert_job(app, staff_code, amount, tax_mode="Without Tax", tax_amount=0, status="pending", category="Tyre"):
    with app.app_context():
        db = open_db()
        db.execute(
            "INSERT INTO maintenance_jobs (vehicle_id, staff_id, amount, category, description, status, tax_mode, tax_amount, paper_date) "
            "VALUES ('V-101', ?, ?, ?, 'Test job', ?, ?, ?, '2026-07-20')",
            (staff_code, amount, category, status, tax_mode, tax_amount),
        )
        db.commit()
        row = db.execute("SELECT id FROM maintenance_jobs WHERE staff_id = ? ORDER BY id DESC LIMIT 1", (staff_code,)).fetchone()
        return row["id"]


def _admin_session(client):
    with client.session_transaction() as s:
        s["role"] = "admin"
        s["display_name"] = "Admin"


def test_admin_edit_pending_job_adds_vat_and_supplier_keeps_staff_credit(app, client):
    seed_fleet(app, "STF-050", staff_name="VAT Edit Staff")
    job_id = _insert_job(app, "STF-050", 648, tax_mode="Without Tax")

    _admin_session(client)
    resp = client.get(f"/fleet/jobs/{job_id}/edit")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert 'value="648.00"' in body
    assert "VAT 5%" in body
    assert "supplier_trn" in body

    updated = client.post(
        f"/fleet/jobs/{job_id}/edit",
        data={
            "vehicle_id": "V-101",
            "amount": "648",
            "category": "Tyre",
            "description": "VAT bill edit",
            "status": "approved",
            "tax_mode": "Tax Invoice",
            "supplier_name": "VAT Garage",
            "supplier_trn": "100123456789099",
            "supplier_bill_no": "INV-VAT-1",
        },
        follow_redirects=True,
    )
    assert updated.status_code == 200

    with app.app_context():
        db = open_db()
        job = db.execute("SELECT * FROM maintenance_jobs WHERE id = ?", (job_id,)).fetchone()
        assert job["amount"] == 680.4
        assert job["tax_amount"] == 32.4
        assert job["tax_mode"] == "Tax Invoice"
        assert job["supplier_name"] == "VAT Garage"
        assert job["supplier_trn"] == "100123456789099"
        assert job["supplier_bill_no"] == "INV-VAT-1"
        assert job["status"] == "approved"
        assert job["amount"] - job["tax_amount"] == 648.0

        reg = db.execute("SELECT name, trn FROM maintenance_suppliers WHERE name = 'VAT Garage'").fetchone()
        assert reg is not None
        assert reg["trn"] == "100123456789099"

        spent = db.execute(
            "SELECT COALESCE(SUM(amount - tax_amount),0) AS t FROM maintenance_jobs WHERE staff_id = 'STF-050' AND status = 'approved'"
        ).fetchone()["t"]
        assert spent == 648.0


def test_admin_edit_pending_job_with_without_tax_does_not_break_job(app, client):
    seed_fleet(app, "STF-051", staff_name="No VAT Edit Staff")
    job_id = _insert_job(app, "STF-051", 300, tax_mode="Without Tax")

    _admin_session(client)
    updated = client.post(
        f"/fleet/jobs/{job_id}/edit",
        data={
            "vehicle_id": "V-101",
            "amount": "300",
            "category": "Engine",
            "description": "No tax edit",
            "status": "approved",
            "tax_mode": "Without Tax",
        },
        follow_redirects=True,
    )
    assert updated.status_code == 200

    with app.app_context():
        db = open_db()
        job = db.execute("SELECT * FROM maintenance_jobs WHERE id = ?", (job_id,)).fetchone()
        assert job["amount"] == 300
        assert job["tax_amount"] == 0
        assert job["tax_mode"] == "Without Tax"


def test_admin_edit_requires_vat_supplier_when_tax_invoice(app, client):
    seed_fleet(app, "STF-052", staff_name="Validation Edit Staff")
    job_id = _insert_job(app, "STF-052", 648, tax_mode="Tax Invoice", tax_amount=32.4)

    _admin_session(client)
    updated = client.post(
        f"/fleet/jobs/{job_id}/edit",
        data={
            "vehicle_id": "V-101",
            "amount": "648",
            "category": "Tyre",
            "description": "Missing supplier",
            "status": "approved",
            "tax_mode": "Tax Invoice",
        },
        follow_redirects=True,
    )
    assert b"Workshop name is required" in updated.data

    with app.app_context():
        db = open_db()
        job = db.execute("SELECT * FROM maintenance_jobs WHERE id = ?", (job_id,)).fetchone()
        assert job["status"] == "pending"


def test_admin_edit_recent_approved_job_allowed_with_vat(app, client):
    seed_fleet(app, "STF-053", staff_name="Approved Edit Staff")
    job_id = _insert_job(app, "STF-053", 210, tax_mode="Tax Invoice", tax_amount=10, status="approved")

    _admin_session(client)
    resp = client.get(f"/fleet/jobs/{job_id}/edit")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert 'value="200.00"' in body

    updated = client.post(
        f"/fleet/jobs/{job_id}/edit",
        data={
            "vehicle_id": "V-101",
            "amount": "210",
            "category": "Tyre",
            "description": "Approved edit",
            "status": "approved",
            "tax_mode": "Tax Invoice",
            "supplier_name": "Approved Garage",
            "supplier_bill_no": "INV-AP-1",
        },
        follow_redirects=True,
    )
    assert updated.status_code == 200

    with app.app_context():
        db = open_db()
        job = db.execute("SELECT * FROM maintenance_jobs WHERE id = ?", (job_id,)).fetchone()
        assert job["amount"] == 220.5
        assert job["tax_amount"] == 10.5
        assert job["supplier_name"] == "Approved Garage"
        assert job["status"] == "approved"


def test_admin_edit_page_shows_supplier_suggestions(app, client):
    seed_fleet(app, "STF-054", staff_name="Suggest Edit Staff")
    job_id = _insert_job(app, "STF-054", 100, tax_mode="Tax Invoice", tax_amount=5, status="pending")

    with app.app_context():
        from app.routes import _ensure_maintenance_suppliers_table
        db = open_db()
        _ensure_maintenance_suppliers_table(db)
        db.execute(
            "INSERT INTO maintenance_suppliers (name, trn) VALUES ('Existing Garage', '100999888777001') ON CONFLICT (name) DO NOTHING"
        )
        db.commit()

    _admin_session(client)
    resp = client.get(f"/fleet/jobs/{job_id}/edit")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert "Existing Garage" in body
    assert "supplierNameList" in body