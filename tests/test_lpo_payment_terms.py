"""Local E2E: per-LPO payment terms.

- Add form prefills Payment Terms from the supplier profile.
- Custom terms posted on add/edit are stored per LPO.
- Issued LPO PDF shows "Payment Terms: ..." (per-LPO value first).
- LPO without its own terms falls back to the supplier profile terms.
"""
import re
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import create_app  # noqa: E402

SUP_TERMS = "Payment due 45 days from invoice date"
LPO_TERMS = "Payment within 30 days from invoice date"


def _pdf_text(data: bytes) -> str:
    """Extract text from the LPO PDF (handles pypdf encryption + compression)."""
    from io import BytesIO as _BIO

    from pypdf import PdfReader
    reader = PdfReader(_BIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            pass
    text = "\n".join((p.extract_text() or "") for p in reader.pages)
    return re.sub(r"\s+", " ", text)


@pytest.fixture()
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "lpo_pt.db"),
        "SECRET_KEY": "t",
        "GENERATED_DIR": str(tmp_path / "gen"),
        "GENERATED_BACKUP_DIR": "",
        "DRIVER_FILES_DIR": str(tmp_path / "drv"),
    })
    with app.app_context():
        from app.supplier.routes import _ensure_tables, _get_db
        _ensure_tables()
        db = _get_db()
        db.execute(
            "INSERT INTO suppliers (supplier_code, supplier_name, payment_terms) VALUES ('SUP-9301', 'PT Supplier', ?)",
            (SUP_TERMS,),
        )
        db.commit()
        db.close()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        with app.app_context():
            from app.supplier.routes import _get_db
            db = _get_db()
            c.sid = db.execute("SELECT id FROM suppliers WHERE supplier_code='SUP-9301'").fetchone()["id"]
            db.close()
        yield c


def _lpo_row(client, lpo_no):
    with client.application.app_context():
        from app.supplier.routes import _get_db
        db = _get_db()
        row = db.execute("SELECT id, payment_terms FROM supplier_lpos WHERE lpo_no=?", (lpo_no,)).fetchone()
        db.close()
    return dict(row) if row else None


def _post_add(client, lpo_no, payment_terms=None):
    data = {
        "lpo_no": lpo_no,
        "lpo_date": "2026-10-15",
        "lpo_type": "fixed",
        "quotation_id": "none",
        "description": "PT test",
        "notes": "",
        "item_desc[]": "Service",
        "item_qty[]": "1",
        "item_basis[]": "fixed",
        "item_rate[]": "100",
    }
    if payment_terms is not None:
        data["payment_terms"] = payment_terms
    return client.post(
        f"/supplier/{client.sid}/lpos/add",
        data=data,
        content_type="multipart/form-data",
        follow_redirects=True,
    )


def test_add_form_prefills_supplier_terms(client):
    r = client.get(f"/supplier/{client.sid}/lpos/add")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'name="payment_terms"' in html
    assert SUP_TERMS in html, "supplier profile terms must prefill the field"


def test_add_stores_custom_terms(client):
    r = _post_add(client, "LPO-PT-1", payment_terms=LPO_TERMS)
    assert r.status_code == 200
    row = _lpo_row(client, "LPO-PT-1")
    assert row["payment_terms"] == LPO_TERMS


def test_edit_updates_terms_and_prefills(client):
    _post_add(client, "LPO-PT-2", payment_terms=LPO_TERMS)
    row = _lpo_row(client, "LPO-PT-2")
    # Edit form shows saved value
    r = client.get(f"/supplier/{client.sid}/lpos/{row['id']}/edit")
    assert r.status_code == 200
    assert LPO_TERMS in r.get_data(as_text=True)
    # Edit with revised terms -> stored
    new_terms = "Revised: 15 days net"
    data = {
        "lpo_no": "LPO-PT-2",
        "lpo_date": "2026-10-15",
        "lpo_type": "fixed",
        "quotation_id": "none",
        "description": "PT test",
        "notes": "",
        "item_desc[]": "Service",
        "item_qty[]": "1",
        "item_basis[]": "fixed",
        "item_rate[]": "100",
        "payment_terms": new_terms,
    }
    r = client.post(
        f"/supplier/{client.sid}/lpos/{row['id']}/edit",
        data=data,
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert r.status_code == 200
    assert _lpo_row(client, "LPO-PT-2")["payment_terms"] == new_terms


def test_pdf_shows_per_lpo_terms(client):
    _post_add(client, "LPO-PT-3", payment_terms=LPO_TERMS)
    row = _lpo_row(client, "LPO-PT-3")
    r = client.get(f"/supplier/{client.sid}/lpos/{row['id']}/pdf")
    assert r.status_code == 200
    assert r.data[:5] == b"%PDF-"
    txt = _pdf_text(r.data)
    assert "Payment Terms" in txt, "PDF must show the Payment Terms label"
    assert LPO_TERMS in txt, "PDF must show this LPO's payment terms"


def test_pdf_falls_back_to_supplier_terms(client):
    _post_add(client, "LPO-PT-4", payment_terms="")  # no per-LPO terms
    row = _lpo_row(client, "LPO-PT-4")
    assert row["payment_terms"] == ""
    r = client.get(f"/supplier/{client.sid}/lpos/{row['id']}/pdf")
    assert r.status_code == 200
    txt = _pdf_text(r.data)
    assert "Payment Terms" in txt
    assert SUP_TERMS in txt, "empty per-LPO terms must fall back to supplier profile terms"
