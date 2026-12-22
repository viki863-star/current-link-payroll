"""Local E2E: vehicle Partnership tab — two-account expense ledger.

Tanker 16257 style setup (agreement: Shakir/Current Link ⇄ Asam Ud Din, 50-50):
- Partnership tab renders on the vehicle profile with both account labels.
- Add entries under company / partner account; totals + settlement math
  (who owes whom after the %50/%50 split).
- Validation (amount must be a positive number), delete, per-vehicle isolation.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import create_app  # noqa: E402

PLATE = "16257"


@pytest.fixture()
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "partner_ledger.db"),
        "SECRET_KEY": "t",
        "GENERATED_DIR": str(tmp_path / "gen"),
        "GENERATED_BACKUP_DIR": "",
        "DRIVER_FILES_DIR": str(tmp_path / "drv"),
    })
    with app.app_context():
        from app.database import open_db
        import app.fleet.routes as fr
        import app.supplier.routes as sr
        # Each test gets a fresh tmp DB -> force the fleet/supplier table
        # ensure functions to run again (they are process-level flags).
        fr._fleet_tables_ensured = False
        fr.ensure_fleet_tables()
        sr._ensure_tables()
        db = open_db()
        db.execute(
            "INSERT INTO vehicles (plate_no, vehicle_type, ownership_type, partner_name, partner_percent, status) VALUES (?,?,?,?,?,?)",
            (PLATE, "Tanker", "Partnership", "Asam Ud Din", 50, "Active"),
        )
        db.execute(
            "INSERT INTO vehicles (plate_no, vehicle_type, ownership_type, status) VALUES ('9999','Truck','Standard','Active')",
        )
        db.commit()
        db.close()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        yield c


def _add(client, party, amount, description, plate=PLATE, extra=None):
    data = {"entry_date": "2026-10-16", "party": party, "description": description, "amount": str(amount), "notes": ""}
    if extra:
        data.update(extra)
    return client.post(f"/fleet/vehicles/{plate}/partnership/entry/add", data=data, follow_redirects=True)


def _sql(app, query, params=()):
    with app.app_context():
        from app.database import open_db
        db = open_db()
        rows = db.execute(query, params).fetchall()
        db.close()
        return rows


def test_partnership_tab_renders_with_both_accounts(client):
    r = client.get(f"/fleet/vehicles/{PLATE}?tab=partnership")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Asam Ud Din" in html            # partner label from vehicle record
    assert "Total Shared Expenses" in html
    assert "Add Expense Entry" in html
    assert "Company account" in html and "Partner account" in html
    assert "?tab=partnership" in html       # tab button present


def test_settlement_math_company_paid_more(client):
    _add(client, "company", "1000", "Diesel filling")
    _add(client, "partner", "400", "Insurance share")
    html = client.get(f"/fleet/vehicles/{PLATE}?tab=partnership").get_data(as_text=True)
    assert "AED 1,400.00" in html           # total
    assert "AED 1,000.00" in html           # company paid
    assert "AED 400.00" in html             # partner paid
    assert "Asam Ud Din owes" in html       # partner underpaid: 1000-700=300
    assert "300.00" in html
    rows = _sql(client.application, "SELECT party, amount FROM vehicle_partner_ledger WHERE plate_no=? ORDER BY id", (PLATE,))
    assert [r["party"] for r in rows] == ["company", "partner"]
    assert [float(r["amount"]) for r in rows] == [1000.0, 400.0]


def test_settlement_math_partner_paid_more(client):
    _add(client, "company", "1000", "Diesel")
    _add(client, "partner", "1600", "Major repair paid by Asam")
    html = client.get(f"/fleet/vehicles/{PLATE}?tab=partnership").get_data(as_text=True)
    # company paid 1000 but owes 1300 → company owes partner 300
    assert "owes" in html and "300.00" in html
    assert "Current Link owes" in html      # company label falls back to Current Link


def test_validation_and_delete(client):
    r = _add(client, "company", "abc", "Bad amount")
    assert "Amount must be a number" in r.get_data(as_text=True)
    r = _add(client, "company", "0", "Zero amount")
    assert "Amount must be greater than zero" in r.get_data(as_text=True)
    r = _add(client, "wrongparty", "50", "Bad party")
    assert "Choose who paid" in r.get_data(as_text=True)
    assert _sql(client.application, "SELECT COUNT(*) AS c FROM vehicle_partner_ledger")[0]["c"] == 0

    _add(client, "partner", "250", "Tyre puncture")
    row = _sql(client.application, "SELECT id FROM vehicle_partner_ledger WHERE plate_no=?", (PLATE,))[0]
    r = client.post(f"/fleet/vehicles/{PLATE}/partnership/entry/{row['id']}/delete", follow_redirects=True)
    assert r.status_code == 200
    assert _sql(client.application, "SELECT COUNT(*) AS c FROM vehicle_partner_ledger")[0]["c"] == 0


def test_delete_scoped_to_plate(client):
    _add(client, "company", "100", "For 16257")
    row = _sql(client.application, "SELECT id FROM vehicle_partner_ledger WHERE plate_no=?", (PLATE,))[0]
    # deleting with a DIFFERENT plate must not touch the row
    client.post(f"/fleet/vehicles/9999/partnership/entry/{row['id']}/delete", follow_redirects=True)
    assert _sql(client.application, "SELECT COUNT(*) AS c FROM vehicle_partner_ledger")[0]["c"] == 1


def test_isolation_between_vehicles(client):
    _add(client, "company", "500", "Only for tanker", plate=PLATE)
    html = client.get("/fleet/vehicles/9999?tab=partnership").get_data(as_text=True)
    assert r_status_ok(html)
    assert "AED 0.00" in html
    assert "Koi entry nahi" in html


def r_status_ok(html):
    return "Add Expense Entry" in html
