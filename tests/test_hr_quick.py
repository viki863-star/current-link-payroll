def _seed_hr_employee(app, employee_id="EMP-001", name="Test Employee"):
    from app.database import open_db

    with app.app_context():
        db = open_db()
        db.execute(
            "INSERT OR IGNORE INTO employees (employee_id, full_name, phone_number, employee_type, department, join_date, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (employee_id, name, "0500000000", "Driver", "Transport", "2026-01-01", "Active"),
        )
        try:
            db.execute(
                "INSERT OR IGNORE INTO drivers (driver_id, full_name, phone_number, vehicle_no, shift, vehicle_type, basic_salary, duty_start, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (employee_id, name, "0500000000", "", "Morning", "Car", 0, "2026-01-01", "Active"),
            )
        except Exception:
            pass
        db.commit()


def _admin_session(client):
    with client.session_transaction() as s:
        s["role"] = "admin"
        s["admin_workspace"] = "universal"


def test_hr_quick_transaction_records_for_any_employee(app, client):
    _seed_hr_employee(app, "EMP-001")
    _admin_session(client)

    resp = client.post(
        "/hr/transactions/quick",
        data={
            "employee_id": "EMP-001",
            "txn_type": "Advance",
            "amount": "250.00",
            "entry_date": "2026-08-01",
            "salary_month": "2026-08",
            "source": "Cash",
            "given_by": "Admin",
            "details": "Fuel advance",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"250.00" in resp.data
    assert b"Test Employee" in resp.data

    from app.database import open_db

    with app.app_context():
        db = open_db()
        txn = db.execute(
            "SELECT * FROM driver_transactions WHERE driver_id = 'EMP-001'"
        ).fetchone()
        assert txn is not None
        assert txn["txn_type"] == "Advance"
        assert txn["amount"] == 250.0
        assert txn["source"] == "Cash"
        assert txn["details"] == "Fuel advance"


def test_hr_quick_transaction_requires_valid_employee(app, client):
    _admin_session(client)

    resp = client.post(
        "/hr/transactions/quick",
        data={
            "employee_id": "",
            "txn_type": "Advance",
            "amount": "100",
            "given_by": "x",
            "details": "y",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200

    from app.database import open_db

    with app.app_context():
        db = open_db()
        count = db.execute("SELECT COUNT(*) AS c FROM driver_transactions").fetchone()["c"]
        assert count == 0


def test_hr_dashboard_shows_quick_transaction_panel(app, client):
    _seed_hr_employee(app, "EMP-001")
    _admin_session(client)

    resp = client.get("/hr")
    assert resp.status_code == 200
    assert b"Quick Transaction" in resp.data
    assert b"EMP-001" in resp.data