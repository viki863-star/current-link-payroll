"""Local E2E: supplier document upload (Trade License) + expiry alerts.

- Trade License / VAT Certificate upload on the supplier profile (with expiry).
- Expiry Report page lists supplier docs that are expired / expiring <=30d,
  with supplier name, status and link back to the supplier documents tab.
- Supplier profile documents tab shows red EXPIRED / amber "expiring in N days".
- Main dashboard expiry counts include supplier_documents.
"""
import sys
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import create_app  # noqa: E402

PDF = b"%PDF-1.4 fake certificate" * 3
TODAY = date.today()
EXPIRED = (TODAY - timedelta(days=5)).isoformat()
SOON = (TODAY + timedelta(days=10)).isoformat()
FAR = (TODAY + timedelta(days=200)).isoformat()


@pytest.fixture()
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "doc_alerts.db"),
        "SECRET_KEY": "t",
        "GENERATED_DIR": str(tmp_path / "gen"),
        "GENERATED_BACKUP_DIR": "",
        "DRIVER_FILES_DIR": str(tmp_path / "drv"),
    })
    with app.app_context():
        from app.supplier.routes import _ensure_tables, _get_db
        _ensure_tables()
        db = _get_db()
        db.execute("INSERT INTO suppliers (supplier_code, supplier_name) VALUES ('SUP-9401', 'Alert Test Supplier')")
        db.commit()
        db.close()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        with app.app_context():
            from app.supplier.routes import _get_db
            db = _get_db()
            c.sid = db.execute("SELECT id FROM suppliers WHERE supplier_code='SUP-9401'").fetchone()["id"]
            db.close()
        yield c


def _upload(client, doc_type, expiry, name="Cert.pdf"):
    data = {
        "doc_type": doc_type,
        "doc_name": name,
        "doc_ref": "REF-1",
        "expiry_date": expiry,
        "notes": "",
        "file": (BytesIO(PDF), "cert.pdf"),
    }
    return client.post(
        f"/supplier/{client.sid}/documents/add",
        data=data,
        content_type="multipart/form-data",
        follow_redirects=True,
    )


def test_trade_license_upload_stored_and_listed(client):
    r = _upload(client, "Trade License", FAR, name="Trade License 2026.pdf")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Trade License 2026.pdf" in html  # shown on the profile documents tab
    with client.application.app_context():
        from app.supplier.routes import _get_db
        db = _get_db()
        row = db.execute(
            "SELECT doc_type, expiry_date, file_data FROM supplier_documents WHERE doc_name=?",
            ("Trade License 2026.pdf",),
        ).fetchone()
        db.close()
    assert row and row["doc_type"] == "Trade License"
    assert row["expiry_date"] == FAR
    assert row["file_data"], "file bytes must be stored"


def test_expired_vat_certificate_in_expiry_report(client):
    _upload(client, "VAT Certificate", EXPIRED, name="VAT Certificate 2025.pdf")
    r = client.get("/documents/expiry-report")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "VAT Certificate 2025.pdf" in html
    assert "Alert Test Supplier" in html
    assert "EXPIRED" in html
    # Filter: expired view must contain it, soon view must not
    r = client.get("/documents/expiry-report?f=expired")
    assert "VAT Certificate 2025.pdf" in r.get_data(as_text=True)
    r = client.get("/documents/expiry-report?f=soon")
    assert "VAT Certificate 2025.pdf" not in r.get_data(as_text=True)


def test_expiring_soon_badges(client):
    _upload(client, "VAT Certificate", SOON, name="VAT Certificate soon.pdf")
    # Expiry report shows days left
    r = client.get("/documents/expiry-report?f=soon")
    html = r.get_data(as_text=True)
    assert "VAT Certificate soon.pdf" in html
    assert "10 days left" in html
    # Supplier profile documents tab shows amber "expiring in 10 days"
    r = client.get(f"/supplier/{client.sid}?tab=documents")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "expiring in 10 days" in html


def test_expired_badge_on_profile(client):
    _upload(client, "Trade License", EXPIRED, name="Old Trade License.pdf")
    r = client.get(f"/supplier/{client.sid}?tab=documents")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "(expired)" in html
    assert "Old Trade License.pdf" in html


def test_dashboard_counts_include_supplier_docs(client):
    _upload(client, "VAT Certificate", EXPIRED, name="Dashboard VAT.pdf")
    r = client.get("/dashboard")
    assert r.status_code == 200, f"dashboard returned {r.status_code}"
    html = r.get_data(as_text=True)
    assert "expired" in html and "document" in html
    # The alert must link to the new expiry report (not only the hub)
    assert "/documents/expiry-report" in html
