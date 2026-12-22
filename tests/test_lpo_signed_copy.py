"""Local E2E: LPO signed-copy slot (2nd attachment) + ✅ Signed badge.

- Add LPO with BOTH supplier quotation attachment and supplier-signed copy
- Edit: signed copy replaces only when a new file is chosen; attachment and
  signed copy never touch each other
- LPO list: has_signed -> ✅ link + green Signed badge, no blobs inline
- /lpos/<id>/signed serves the signed bytes (view + ?download=1)
"""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import create_app  # noqa: E402

QUOTE_BYTES = b"QUOTATION-PDF-BYTES-123"
SIGNED_BYTES = b"SIGNED-LPO-PDF-BYTES-456"
SIGNED_B64_CHUNK = "U0lHTkVEX0xQTy1QREYtQllURVMt"  # prefix of b64(SIGNED_BYTES)


@pytest.fixture()
def app_client(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "lpo_signed.db"),
        "SECRET_KEY": "t",
        "GENERATED_DIR": str(tmp_path / "gen"),
        "GENERATED_BACKUP_DIR": "",
        "DRIVER_FILES_DIR": str(tmp_path / "drv"),
    })
    with app.app_context():
        from app.database import open_db
        from app.supplier.routes import _ensure_tables
        _ensure_tables()
        db = open_db()
        db.execute("INSERT INTO suppliers (supplier_code, supplier_name, status) VALUES ('SUP-T1', 'Farman Ullah Diesel Trading LLC', 'Active')")
        db.commit()
        db.close()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        yield c


def _add_lpo(client, with_quote=True, with_signed=True):
    data = {
        "lpo_no": "LPO-TEST-1",
        "lpo_date": "2026-10-22",
        "lpo_type": "fixed",
        "quotation_id": "none",
        "description": "Diesel supply",
        "notes": "",
        "payment_terms": "30 days",
    }
    if with_quote:
        data["attachment"] = (io.BytesIO(QUOTE_BYTES), "quotation.pdf", "application/pdf")
    if with_signed:
        data["signed_copy"] = (io.BytesIO(SIGNED_BYTES), "signed_lpo.pdf", "application/pdf")
    return client.post("/supplier/1/lpos/add", data=data, follow_redirects=True)


def _sql(app, query, params=()):
    with app.app_context():
        from app.database import open_db
        db = open_db()
        rows = db.execute(query, params).fetchall()
        db.close()
        return rows


def test_add_stores_quotation_and_signed_separately(app_client):
    r = _add_lpo(app_client)
    assert r.status_code == 200
    row = _sql(app_client.application, "SELECT attachment_name, signed_name FROM supplier_lpos")[0]
    assert row["attachment_name"] == "quotation.pdf"
    assert row["signed_name"] == "signed_lpo.pdf"


def test_list_shows_signed_badge_and_serves_separately(app_client):
    _add_lpo(app_client)
    html = app_client.get("/supplier/1/lpos").get_data(as_text=True)
    assert "✅ Signed" in html                     # green badge
    assert "/supplier/1/lpos/1/signed" in html     # ✅ open link
    assert "/supplier/1/lpos/1/attachment" in html # 📎 quotation link still there
    assert SIGNED_B64_CHUNK not in html            # no blobs inline


def test_signed_route_view_and_download(app_client):
    _add_lpo(app_client)
    r = app_client.get("/supplier/1/lpos/1/signed")
    assert r.status_code == 200
    assert r.data == SIGNED_BYTES
    assert r.mimetype == "application/pdf"
    r = app_client.get("/supplier/1/lpos/1/signed?download=1")
    assert "attachment" in (r.headers.get("Content-Disposition") or "")
    # quotation route still serves the quotation, not the signed copy
    r = app_client.get("/supplier/1/lpos/1/attachment")
    assert r.data == QUOTE_BYTES


def test_signed_missing_redirects(app_client):
    _add_lpo(app_client, with_signed=False)
    r = app_client.get("/supplier/1/lpos/1/signed")
    assert r.status_code == 302                   # flash + redirect to list
    html = app_client.get("/supplier/1/lpos").get_data(as_text=True)
    assert "✅ Signed" not in html


def test_edit_replaces_signed_only_when_new_file_chosen(app_client):
    _add_lpo(app_client)
    # edit WITHOUT any files -> both stay
    app_client.post("/supplier/1/lpos/1/edit", data={
        "lpo_no": "LPO-TEST-1", "lpo_date": "2026-10-22", "lpo_type": "fixed",
        "quotation_id": "none", "description": "Diesel supply", "notes": "", "payment_terms": "30 days",
    }, follow_redirects=True)
    row = _sql(app_client.application, "SELECT attachment_name, signed_name FROM supplier_lpos")[0]
    assert row["attachment_name"] == "quotation.pdf"
    assert row["signed_name"] == "signed_lpo.pdf"
    # edit with a NEW signed file -> only signed replaced
    app_client.post("/supplier/1/lpos/1/edit", data={
        "lpo_no": "LPO-TEST-1", "lpo_date": "2026-10-22", "lpo_type": "fixed",
        "quotation_id": "none", "description": "Diesel supply", "notes": "", "payment_terms": "30 days",
        "signed_copy": (io.BytesIO(b"SIGNED-V2-BYTES"), "signed_v2.pdf", "application/pdf"),
    }, follow_redirects=True)
    row = _sql(app_client.application, "SELECT attachment_name, signed_name, signed_data FROM supplier_lpos")[0]
    assert row["attachment_name"] == "quotation.pdf"   # untouched
    assert row["signed_name"] == "signed_v2.pdf"
    import base64
    assert base64.b64decode(row["signed_data"]) == b"SIGNED-V2-BYTES"
