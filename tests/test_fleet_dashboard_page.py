"""Local E2E: /fleet dashboard renders the new Fleet Operations design.

Covers the dual-dialect SQL fixes (fuel %s placeholder + trend chart
TO_CHAR/INTERVAL are Postgres-only) — the page must render on SQLite too.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import create_app  # noqa: E402


def _make_app(tmp_path, name):
    return create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / name),
        "SECRET_KEY": "t",
        "GENERATED_DIR": str(tmp_path / "gen"),
        "GENERATED_BACKUP_DIR": "",
        "DRIVER_FILES_DIR": str(tmp_path / "drv"),
    })


@pytest.fixture()
def client(tmp_path):
    app = _make_app(tmp_path, "fleet_dash.db")
    with app.app_context():
        from app.database import open_db
        import app.fleet.routes as fr
        fr._fleet_tables_ensured = False
        fr.ensure_fleet_tables()
        db = open_db()
        db.execute("INSERT INTO vehicles (plate_no, vehicle_type, ownership_type, status) VALUES ('16201', 'Drinking Water Tanker', 'Standard', 'Active')")
        db.execute("INSERT INTO vehicles (plate_no, vehicle_type, ownership_type, partner_name, status) VALUES ('16202', 'Drainage Tanker', 'Partnership', 'Al Noor', 'Active')")
        db.commit()
        db.close()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        yield c


@pytest.fixture()
def empty_client(tmp_path):
    app = _make_app(tmp_path, "fleet_dash_empty.db")
    with app.app_context():
        import app.fleet.routes as fr
        fr._fleet_tables_ensured = False
        fr.ensure_fleet_tables()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        yield c


def test_fleet_dashboard_renders_new_design(client):
    r = client.get("/fleet")
    assert r.status_code == 200, f"got {r.status_code}"
    html = r.get_data(as_text=True)
    # KPI strip
    assert "Fleet Total" in html
    assert "Pending Approvals" in html
    assert "Fuel — This Month" in html
    # sections of the new design
    assert "Fleet Composition" in html
    assert "Maintenance Trend" in html
    assert "Quick Access" in html
    assert "Field Staff Balances" in html
    assert "Top Vehicles by Expense" in html
    # quick links preserved
    for frag in ("ghadeer-cards", "technician-login", "vat", "fuel"):
        assert frag in html, f"missing link {frag}"
    # local chart.js (no CDN dependency)
    assert "vendor/chart.umd.min.js" in html
    assert "cdn.jsdelivr.net" not in html
    # counts come from seeded data
    assert 'fo-donut-center' in html


def test_fleet_dashboard_empty_states(empty_client):
    r = empty_client.get("/fleet")
    assert r.status_code == 200, f"got {r.status_code}"
    html = r.get_data(as_text=True)
    assert "No vehicles yet" in html
    assert "No approved maintenance yet" in html


def test_fleet_dashboard_status_filter_link_case(client):
    # the Active KPI / link must use status=Active (stored case)
    r = client.get("/fleet/vehicles?status=Active")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "16201" in html and "16202" in html
