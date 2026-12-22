"""Local E2E: invoice soft-delete (Trash) + audit log + restore + numbering.

Safety rules tested:
- Delete = soft delete: row + items stay in DB (restorable), money history untouched.
- audit_logs records customer_invoice_deleted / customer_invoice_restored.
- Trashed invoice disappears from profile list, dashboard, and view page.
- Trash tab lists it with Restore button.
- Deleted invoice numbers are NEVER reused (max+1 across all rows incl. trash).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import create_app  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "inv_trash.db"),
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
        db.execute("INSERT INTO customers (customer_name, customer_code, status) VALUES ('Trash Test Co', 'CUS-9101', 'Active')")
        db.commit()
        cid = db.execute("SELECT id FROM customers WHERE customer_code='CUS-9101'").fetchone()[0]
        db.close()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        c.cid = cid
        yield c


def _create_invoice(client, inv_no="NS-TRASH-1"):
    data = {
        "invoice_date": "2026-10-15",
        "invoice_type": "vat",
        "invoice_no": inv_no,
        "vat_percent": "5",
        "item_desc[]": "Test trips",
        "item_qty[]": "10",
        "item_unit[]": "trip",
        "item_rate[]": "100",
    }
    r = client.post(f"/customer/{client.cid}/invoice/add", data=data, follow_redirects=True)
    assert r.status_code == 200
    with client.application.app_context():
        from app.customer.routes import _get_db
        db = _get_db()
        row = db.execute("SELECT id FROM customer_invoices WHERE invoice_no=?", (inv_no,)).fetchone()
        db.close()
    assert row, "invoice was not created"
    return row["id"]


def _row(client, iid):
    with client.application.app_context():
        from app.customer.routes import _get_db
        db = _get_db()
        inv = db.execute("SELECT id, invoice_no, total_amount, deleted_at FROM customer_invoices WHERE id=?", (iid,)).fetchone()
        items = db.execute("SELECT COUNT(*) AS n FROM customer_invoice_items WHERE invoice_id=?", (iid,)).fetchone()["n"]
        db.close()
    return dict(inv), items


def test_delete_is_soft_and_audited(client):
    iid = _create_invoice(client, "NS-TRASH-1")
    r = client.post(f"/customer/{client.cid}/invoice/{iid}/delete", follow_redirects=True)
    assert r.status_code == 200
    inv, items = _row(client, iid)
    # Soft delete: row + items still exist
    assert inv["deleted_at"], "deleted_at must be set"
    assert items == 1, "items must be kept for restore"
    # Audit entry recorded
    with client.application.app_context():
        from app.customer.routes import _get_db
        db = _get_db()
        a = db.execute("SELECT action, entity_id, details FROM audit_logs WHERE action='customer_invoice_deleted' ORDER BY id DESC").fetchone()
        db.close()
    assert a, "audit log entry missing"
    assert a["entity_id"] == str(iid)
    assert "NS-TRASH-1" in a["details"]


def test_trashed_invoice_hidden_everywhere(client):
    iid = _create_invoice(client, "NS-TRASH-2")
    client.post(f"/customer/{client.cid}/invoice/{iid}/delete", follow_redirects=True)
    # Active profile list must not show it
    r = client.get(f"/customer/{client.cid}?tab=invoices")
    assert r.status_code == 200
    assert b"NS-TRASH-2" not in r.data
    # View page must not show it (redirects away)
    r = client.get(f"/customer/{client.cid}/invoice/{iid}", follow_redirects=True)
    assert r.status_code == 200
    assert b"NS-TRASH-2" not in r.data
    # Dashboard recent list must not show it
    r = client.get("/customer/")
    assert r.status_code == 200
    assert b"NS-TRASH-2" not in r.data


def test_trash_list_and_restore(client):
    iid = _create_invoice(client, "NS-TRASH-3")
    client.post(f"/customer/{client.cid}/invoice/{iid}/delete", follow_redirects=True)
    # Trash tab shows it with Restore
    r = client.get(f"/customer/{client.cid}?tab=invoices&trash=1")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "NS-TRASH-3" in html
    assert "Restore" in html
    # Restore brings it back
    r = client.post(f"/customer/{client.cid}/invoice/{iid}/restore", follow_redirects=True)
    assert r.status_code == 200
    inv, _ = _row(client, iid)
    assert inv["deleted_at"] is None
    # Active list shows it again
    r = client.get(f"/customer/{client.cid}?tab=invoices")
    assert b"NS-TRASH-3" in r.data
    # Audit entry for restore
    with client.application.app_context():
        from app.customer.routes import _get_db
        db = _get_db()
        a = db.execute("SELECT action FROM audit_logs WHERE action='customer_invoice_restored' ORDER BY id DESC").fetchone()
        db.close()
    assert a, "restore audit entry missing"


def test_deleted_numbers_never_reused(client):
    iid = _create_invoice(client, "NS884")  # first number on a fresh DB
    client.post(f"/customer/{client.cid}/invoice/{iid}/delete", follow_redirects=True)
    # Next invoice (auto number) must NOT reuse NS884
    data = {
        "invoice_date": "2026-10-16",
        "invoice_type": "vat",
        "vat_percent": "5",
        "item_desc[]": "Next trips",
        "item_qty[]": "5",
        "item_unit[]": "trip",
        "item_rate[]": "100",
    }
    client.post(f"/customer/{client.cid}/invoice/add", data=data, follow_redirects=True)
    with client.application.app_context():
        from app.customer.routes import _get_db
        db = _get_db()
        nos = [r["invoice_no"] for r in db.execute("SELECT invoice_no FROM customer_invoices ORDER BY id").fetchall()]
        db.close()
    assert "NS884" in nos
    active = [n for n in nos if n != "NS884"]
    assert active and active[0] == "NS885", f"expected NS885, got {nos}"


def test_delete_unknown_invoice_is_safe(client):
    r = client.post(f"/customer/{client.cid}/invoice/99999/delete", follow_redirects=True)
    assert r.status_code == 200
    r = client.post(f"/customer/{client.cid}/invoice/99999/restore", follow_redirects=True)
    assert r.status_code == 200
