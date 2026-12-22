"""Local E2E: vehicle battery warranty — expiry date + warranty card.

- Save expiry + upload card on the vehicle profile (Documents tab card)
- Card view/download route; date-only update keeps the card safe
- Expired/soon/valid badge logic
- Expiry report page includes battery warranties (Vehicle source)
- Dashboard renders fine with the new alert counter
"""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import create_app  # noqa: E402

PLATE = "16257"
CARD_BYTES = b"BATTERY-WARRANTY-CARD-PDF-BYTES"

FUTURE = "2027-06-30"   # valid, >30 days out
SOON = "2026-11-05"     # within 30 days of today (2026-10-22)
EXPIRED = "2026-09-01"  # in the past


@pytest.fixture()
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "battery.db"),
        "SECRET_KEY": "t",
        "GENERATED_DIR": str(tmp_path / "gen"),
        "GENERATED_BACKUP_DIR": "",
        "DRIVER_FILES_DIR": str(tmp_path / "drv"),
    })
    with app.app_context():
        from app.database import open_db
        import app.fleet.routes as fr
        import app.supplier.routes as sr
        # fresh tmp DB per test -> reset process-level ensure flags
        fr._fleet_tables_ensured = False
        fr.ensure_fleet_tables()
        sr._ensure_tables()
        db = open_db()
        db.execute("INSERT INTO vehicles (plate_no, vehicle_type, status) VALUES (?, 'Tanker', 'Active')", (PLATE,))
        db.execute("INSERT INTO vehicles (plate_no, vehicle_type, status) VALUES ('9999', 'Truck', 'Active')")
        db.commit()
        db.close()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        yield c


def _save(client, expiry="", with_card=False, plate=PLATE, start=""):
    data = {"battery_warranty_expiry": expiry, "battery_warranty_start": start}
    if with_card:
        data["warranty_card"] = (io.BytesIO(CARD_BYTES), "warranty.pdf", "application/pdf")
    return client.post(f"/fleet/vehicles/{plate}/battery-warranty", data=data, follow_redirects=True)


def _sql(app, query, params=()):
    with app.app_context():
        from app.database import open_db
        db = open_db()
        rows = db.execute(query, params).fetchall()
        db.close()
        return rows


def test_save_date_and_card_then_profile_shows(client):
    r = _save(client, expiry=FUTURE, with_card=True)
    assert r.status_code == 200
    row = _sql(client.application, "SELECT battery_warranty_expiry, battery_warranty_card_name FROM vehicles WHERE plate_no=?", (PLATE,))[0]
    assert row["battery_warranty_expiry"] == FUTURE
    assert row["battery_warranty_card_name"] == "warranty.pdf"
    html = client.get(f"/fleet/vehicles/{PLATE}?tab=documents").get_data(as_text=True)
    assert "Battery Warranty" in html
    assert "Valid" in html
    assert "View Card" in html
    assert FUTURE in html
    assert "bwFill" in html          # live SVG battery icon present


def test_card_route_view_and_download(client):
    _save(client, expiry=FUTURE, with_card=True)
    r = client.get(f"/fleet/vehicles/{PLATE}/battery-warranty/card")
    assert r.status_code == 200
    assert r.data == CARD_BYTES
    r = client.get(f"/fleet/vehicles/{PLATE}/battery-warranty/card?download=1")
    assert "attachment" in (r.headers.get("Content-Disposition") or "")


def test_card_route_missing_redirects(client):
    r = client.get(f"/fleet/vehicles/{PLATE}/battery-warranty/card")
    assert r.status_code == 302


def test_date_only_update_keeps_card(client):
    _save(client, expiry=FUTURE, with_card=True)
    _save(client, expiry=SOON)  # no file -> card must stay
    row = _sql(client.application, "SELECT battery_warranty_expiry, battery_warranty_card_name FROM vehicles WHERE plate_no=?", (PLATE,))[0]
    assert row["battery_warranty_expiry"] == SOON
    assert row["battery_warranty_card_name"] == "warranty.pdf"
    html = client.get(f"/fleet/vehicles/{PLATE}?tab=documents").get_data(as_text=True)
    assert "Expires in" in html


def test_expired_badge_shows(client):
    _save(client, expiry=EXPIRED)
    html = client.get(f"/fleet/vehicles/{PLATE}?tab=documents").get_data(as_text=True)
    assert "Expired" in html
    assert 'data-fill="0"' in html          # battery icon fully drained
    assert "bw-pulse" in html               # critical pulse animation


def test_start_date_gives_exact_fill(client):
    from datetime import date as _d
    _save(client, start="2026-01-01", expiry="2027-01-01")
    row = _sql(client.application, "SELECT battery_warranty_start FROM vehicles WHERE plate_no=?", (PLATE,))[0]
    assert row["battery_warranty_start"] == "2026-01-01"
    total = (_d(2027, 1, 1) - _d(2026, 1, 1)).days
    remaining = (_d(2027, 1, 1) - _d.today()).days
    pct = max(0, min(100, round(remaining * 100 / total)))
    html = client.get(f"/fleet/vehicles/{PLATE}?tab=documents").get_data(as_text=True)
    assert f'data-fill="{pct}"' in html     # exact remaining/total fill
    assert f">{pct}%<" in html              # percent chip
    assert "bwTick" in html                 # live JS recalculation


def test_fallback_fill_without_start(client):
    from datetime import date as _d
    _save(client, expiry=FUTURE)            # no start date -> 365-day degrade
    days_left = (_d(2027, 6, 30) - _d.today()).days
    pct = min(100, round(days_left * 100 / 365))
    html = client.get(f"/fleet/vehicles/{PLATE}?tab=documents").get_data(as_text=True)
    assert f'data-fill="{pct}"' in html


def test_period_dropdown_autofills_expiry(client):
    # no dates yet -> "1 year" preselected (the common case)
    html = client.get(f"/fleet/vehicles/{PLATE}?tab=documents").get_data(as_text=True)
    assert 'id="bwPeriod"' in html
    assert 'value="12" selected' in html
    assert 'id="bwStart"' in html and 'id="bwExpiry"' in html
    assert "bwAddMonths" in html            # auto-calc JS present
    assert "bwSyncExpiry" in html
    # saved anniversary pair (start + exactly 1 year) -> server preselects 1 year
    _save(client, start="2026-01-01", expiry="2027-01-01")
    html = client.get(f"/fleet/vehicles/{PLATE}?tab=documents").get_data(as_text=True)
    assert 'value="12" selected' in html
    # non-anniversary pair -> Custom selected
    _save(client, start="2026-01-01", expiry="2026-12-01")
    html = client.get(f"/fleet/vehicles/{PLATE}?tab=documents").get_data(as_text=True)
    assert 'value="custom" selected' in html


def test_expiry_report_includes_battery_warranties(client):
    _save(client, expiry=EXPIRED)                       # vehicle 16257 -> expired
    _save(client, expiry=SOON, plate="9999")            # vehicle 9999 -> soon
    html = client.get("/documents/expiry-report").get_data(as_text=True)
    assert "Battery Warranty" in html
    assert PLATE in html and "9999" in html
    html = client.get("/documents/expiry-report?f=expired").get_data(as_text=True)
    assert PLATE in html and "9999" not in html
    html = client.get("/documents/expiry-report?f=soon").get_data(as_text=True)
    assert "9999" in html and PLATE not in html


def test_dashboard_still_renders_with_battery_counter(client):
    _save(client, expiry=EXPIRED, with_card=True)
    r = client.get("/dashboard")
    assert r.status_code == 200
