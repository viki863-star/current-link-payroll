"""Local E2E: supplier LPO attachment (supplier quotation file).

- Add LPO with uploaded quotation file -> stored (base64), list shows 📎,
  attachment route serves the exact bytes (inline + ?download=1).
- Edit without file keeps the old attachment; edit with new file replaces it.
- LPO linked to a supplier quotation: attachment route falls back to the
  quotation's own file (no duplicate storage).
- LPO with nothing attached redirects safely (no 500).
"""
import sys
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import create_app  # noqa: E402

PDF_A = b"%PDF-1.4 fake quotation A" * 3
PDF_B = b"%PDF-1.4 fake quotation B" * 3
QPDF = b"%PDF-1.4 supplier quotation file" * 3


@pytest.fixture()
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "lpo_att.db"),
        "SECRET_KEY": "t",
        "GENERATED_DIR": str(tmp_path / "gen"),
        "GENERATED_BACKUP_DIR": "",
        "DRIVER_FILES_DIR": str(tmp_path / "drv"),
    })
    with app.app_context():
        from app.supplier.routes import _ensure_tables, _get_db
        _ensure_tables()
        db = _get_db()
        db.execute("INSERT INTO suppliers (supplier_code, supplier_name) VALUES ('SUP-9201', 'Attach Test Supplier')")
        db.commit()
        db.close()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        c.sid = _supplier_id(app, c)
        yield c


def _supplier_id(app, c):
    with app.app_context():
        from app.supplier.routes import _get_db
        db = _get_db()
        sid = db.execute("SELECT id FROM suppliers WHERE supplier_code='SUP-9201'").fetchone()["id"]
        db.close()
    return sid


def _add_lpo(client, lpo_no="LPO-ATT-1", file_bytes=None, file_name="quotation.pdf", quotation_id="none"):
    data = {
        "lpo_no": lpo_no,
        "lpo_date": "2026-10-15",
        "lpo_type": "fixed",
        "quotation_id": quotation_id,
        "description": "Attachment test LPO",
        "notes": "",
        "item_desc[]": "Service",
        "item_qty[]": "1",
        "item_basis[]": "fixed",
        "item_rate[]": "500",
    }
    if file_bytes is not None:
        data["attachment"] = (BytesIO(file_bytes), file_name)
    r = client.post(
        f"/supplier/{client.sid}/lpos/add",
        data=data,
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert r.status_code == 200
    with client.application.app_context():
        from app.supplier.routes import _get_db
        db = _get_db()
        row = db.execute(
            "SELECT id, attachment_name, attachment_data, attachment_type FROM supplier_lpos WHERE lpo_no=?",
            (lpo_no,),
        ).fetchone()
        db.close()
    assert row, "LPO was not created"
    return row


def test_add_lpo_with_attachment(client):
    row = _add_lpo(client, "LPO-ATT-1", file_bytes=PDF_A, file_name="supplier_quotation.pdf")
    assert row["attachment_name"] == "supplier_quotation.pdf"
    assert row["attachment_data"], "attachment bytes must be stored"
    # List page shows the 📎 link
    r = client.get(f"/supplier/{client.sid}/lpos")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "attachment" in html  # 📎 link url contains /attachment
    # Serves exact bytes (inline)
    r = client.get(f"/supplier/{client.sid}/lpos/{row['id']}/attachment")
    assert r.status_code == 200
    assert r.data == PDF_A
    # Download mode sets Content-Disposition
    r = client.get(f"/supplier/{client.sid}/lpos/{row['id']}/attachment?download=1")
    assert r.status_code == 200
    assert "attachment" in (r.headers.get("Content-Disposition") or "").lower()
    assert "supplier_quotation.pdf" in (r.headers.get("Content-Disposition") or "")


def test_edit_keeps_then_replaces_attachment(client):
    row = _add_lpo(client, "LPO-ATT-2", file_bytes=PDF_A, file_name="old.pdf")
    # Edit WITHOUT a new file -> attachment kept
    data = {
        "lpo_no": "LPO-ATT-2",
        "lpo_date": "2026-10-15",
        "lpo_type": "fixed",
        "quotation_id": "none",
        "description": "edited",
        "notes": "",
        "item_desc[]": "Service",
        "item_qty[]": "2",
        "item_basis[]": "fixed",
        "item_rate[]": "500",
    }
    r = client.post(
        f"/supplier/{client.sid}/lpos/{row['id']}/edit",
        data=data,
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert r.status_code == 200
    r = client.get(f"/supplier/{client.sid}/lpos/{row['id']}/attachment")
    assert r.status_code == 200
    assert r.data == PDF_A, "attachment must survive an edit without new file"
    # Edit WITH a new file -> replaced
    data["attachment"] = (BytesIO(PDF_B), "new.pdf")
    r = client.post(
        f"/supplier/{client.sid}/lpos/{row['id']}/edit",
        data=data,
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert r.status_code == 200
    r = client.get(f"/supplier/{client.sid}/lpos/{row['id']}/attachment")
    assert r.status_code == 200
    assert r.data == PDF_B, "attachment must be replaced by new upload"


def test_linked_quotation_file_served_as_fallback(client):
    # Seed a supplier quotation WITH a file
    with client.application.app_context():
        from app.supplier.routes import _get_db
        db = _get_db()
        import base64
        db.execute(
            "INSERT INTO supplier_quotations (supplier_id, quotation_no, quotation_date, amount, file_data, file_type) VALUES (?,?,?,?,?,?)",
            (client.sid, "QT-9001", "2026-10-01", 1234.0,
             base64.b64encode(QPDF).decode("utf-8"), "application/pdf"),
        )
        qid = db.execute("SELECT id FROM supplier_quotations WHERE quotation_no='QT-9001'").fetchone()["id"]
        db.commit()
        db.close()
    row = _add_lpo(client, "LPO-ATT-3", file_bytes=None, quotation_id=str(qid))
    assert row["attachment_data"] is None, "no direct upload for this LPO"
    # 📎 still available because the linked quotation has a file
    r = client.get(f"/supplier/{client.sid}/lpos")
    assert "attachment" in r.get_data(as_text=True)
    r = client.get(f"/supplier/{client.sid}/lpos/{row['id']}/attachment?download=1")
    assert r.status_code == 200
    assert r.data == QPDF, "must serve the linked quotation's file"
    cd = r.headers.get("Content-Disposition") or ""
    assert "QT-9001" in cd


def test_no_attachment_redirects_safely(client):
    row = _add_lpo(client, "LPO-ATT-4", file_bytes=None)  # no file, no quotation
    r = client.get(f"/supplier/{client.sid}/lpos/{row['id']}/attachment", follow_redirects=True)
    assert r.status_code == 200  # flashed redirect back to the list, no 500
    assert "No attachment" in r.get_data(as_text=True)
