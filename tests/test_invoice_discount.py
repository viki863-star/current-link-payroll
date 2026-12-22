"""Local E2E: invoice discount (checkbox -> amount) — add/edit/view/PDF.

Uses the exact SPO-13645 LPO numbers: 590 x 313 = 184,670 - 10,600 disc
= 174,070 net, VAT 5% = 8,703.50, total = 182,773.50.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import create_app  # noqa: E402

LPO = dict(sub=184670.00, disc=10600.00, net=174070.00, vat=8703.50, total=182773.50)


@pytest.fixture()
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "inv_disc.db"),
        "SECRET_KEY": "t",
        "GENERATED_DIR": str(tmp_path / "gen"),
        "GENERATED_BACKUP_DIR": "",
        "DRIVER_FILES_DIR": str(tmp_path / "drv"),
    })
    with app.app_context():
        import app.customer.routes as cr
        cr._customer_tables_ensured = False  # fresh tmp DB per test
        cr._ensure_tables()
        db = cr._get_db()
        db.execute("INSERT INTO customers (customer_name, customer_code, status) VALUES ('Gulf Contractors', 'CUS-9001', 'Active')")
        db.commit()
        cid = db.execute("SELECT id FROM customers WHERE customer_code='CUS-9001'").fetchone()[0]
        db.close()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        c.cid = cid
        yield c


def _form(discount=None, inv_no="INV-T-001"):
    d = {
        "invoice_date": "2026-10-14",
        "invoice_type": "vat",
        "invoice_no": inv_no,
        "vat_percent": "5",
        "item_desc[]": "Supply of TSE Water Tanker - Sep",
        "item_qty[]": "590",
        "item_unit[]": "trip",
        "item_rate[]": "313",
    }
    if discount is not None:
        d["discount"] = discount
    return d


def _inv_row(app, cid):
    with app.app_context():
        from app.customer.routes import _get_db
        db = _get_db()
        row = db.execute(
            "SELECT amount, discount, vat_amount, total_amount FROM customer_invoices WHERE customer_id=?",
            (cid,),
        ).fetchone()
        db.close()
        return dict(row)


def test_add_with_discount(client):
    r = client.post(f"/customer/{client.cid}/invoice/add", data=_form(discount="10600"), follow_redirects=True)
    assert r.status_code == 200
    row = _inv_row(client.application, client.cid)
    assert row["amount"] == pytest.approx(LPO["sub"])
    assert (row["discount"] or 0) == pytest.approx(LPO["disc"])
    assert row["vat_amount"] == pytest.approx(LPO["vat"])  # VAT on discounted net
    assert row["total_amount"] == pytest.approx(LPO["total"])


def test_add_without_discount_zero(client):
    r = client.post(f"/customer/{client.cid}/invoice/add", data=_form(discount="", inv_no="INV-T-002"), follow_redirects=True)
    assert r.status_code == 200
    row = _inv_row(client.application, client.cid)
    assert (row["discount"] or 0) == 0
    assert row["vat_amount"] == pytest.approx(round(LPO["sub"] * 0.05, 2))
    assert row["total_amount"] == pytest.approx(round(LPO["sub"] * 1.05, 2))


def test_view_shows_discount(client):
    client.post(f"/customer/{client.cid}/invoice/add", data=_form(discount="10600"))
    iid = _inv_row.__wrapped__ if False else None
    with client.application.app_context():
        from app.customer.routes import _get_db
        db = _get_db()
        iid = db.execute("SELECT id FROM customer_invoices WHERE customer_id=? ORDER BY id DESC", (client.cid,)).fetchone()[0]
        db.close()
    r = client.get(f"/customer/{client.cid}/invoice/{iid}")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "Discount" in html
    assert "Total After Discount" in html
    assert "10,600.00" in html
    assert "174,070.00" in html
    assert "182,773.50" in html


def test_pdf_shows_discount(client):
    client.post(f"/customer/{client.cid}/invoice/add", data=_form(discount="10600"))
    with client.application.app_context():
        from app.customer.routes import _get_db
        db = _get_db()
        iid = db.execute("SELECT id FROM customer_invoices WHERE customer_id=? ORDER BY id DESC", (client.cid,)).fetchone()[0]
        db.close()
    r = client.get(f"/customer/{client.cid}/invoice/{iid}/pdf")
    assert r.status_code == 200
    assert r.content_type == "application/pdf"
    import pymupdf
    doc = pymupdf.open(stream=r.data, filetype="pdf")
    text = "\n".join(p.get_text() for p in doc)
    doc.close()
    assert "Discount" in text
    assert "Total After Discount" in text
    assert "10,600.00" in text
    assert "174,070.00" in text


def test_edit_updates_discount(client):
    client.post(f"/customer/{client.cid}/invoice/add", data=_form(discount="10600"))
    with client.application.app_context():
        from app.customer.routes import _get_db
        db = _get_db()
        iid = db.execute("SELECT id FROM customer_invoices WHERE customer_id=? ORDER BY id DESC", (client.cid,)).fetchone()[0]
        db.close()
    data = _form(discount="5000")
    r = client.post(f"/customer/{client.cid}/invoice/{iid}/edit", data=data, follow_redirects=True)
    assert r.status_code == 200
    row = _inv_row(client.application, client.cid)
    assert (row["discount"] or 0) == pytest.approx(5000)
    assert row["total_amount"] == pytest.approx(round((LPO["sub"] - 5000) * 1.05, 2))

