"""FTA Decision No. 13 of 2026 — supplier verification before input tax deduction.

All of these tests only ever ADD data (new tables + new rows). No existing
supplier/invoice rows are modified, which mirrors the production migration.
"""

from datetime import date, timedelta

from app.database import open_db
from app.supplier.routes import _ensure_tables


TODAY = date.today().isoformat()
ALL_CHECKS = {
    "chk_general": "Yes",
    "chk_genuine_reason": "Yes",
    "chk_payment_justified": "Yes",
    "payment_electronic": "Yes",
    "price_justified": "Yes",
    "within_licence_activity": "Yes",
    "goods_origin_verified": "Yes",
    "third_party_payment": "",
    "verification_note": "",
    "payment_explanation": "",
    "cash_reason": "",
    "intermediary_note": "",
}


def seed(app, code="SUP900", name="Test Supplier LLC"):
    with app.app_context():
        db = open_db()
        _ensure_tables()
        db.execute(
            "INSERT INTO suppliers (supplier_code, supplier_name, supplier_type, trn) VALUES (?,?, 'with_invoice', '100000000000003')",
            (code, name),
        )
        db.commit()


def login(client):
    with client.session_transaction() as s:
        s["role"] = "admin"
        s["display_name"] = "Admin"


def test_compliance_page_loads(app, client):
    seed(app)
    login(client)
    resp = client.get("/supplier/1/compliance")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert "Supplier Information Form" in body
    assert "Federal Tax Authority Decision No. 13 of 2026" in body
    assert "Test Supplier LLC" in body
    # Every section of the Supplier Information Form must render
    for section in [
        "Section A — Supplier Identity",
        "Trade Licence &amp; Incorporation Verification",
        "Authorised Representative",
        "Section B — Commercial",
        "Section C — Supplier Risk Assessment",
        "Place of Business Verification",
        "Sign-off, Policy &amp; Re-verification",
        "Documentation Checklist",
        "Save Verification Record",
    ]:
        assert section in body, f"missing section: {section}"
    # Art. 3.3 risk questions and Art. 5 sign-off fields
    for field in [
        "risk_addr_change", "risk_people_change", "risk_disproportionate",
        "risk_justification", "verified_by", "next_due", "policy_ref",
        "incorporation_source", "place_verify_method", "supplies_12m",
    ]:
        assert f'name="{field}"' in body, f"missing field: {field}"


def test_compliance_save_sets_status_next_due_and_thresholds(app, client):
    seed(app)
    login(client)

    resp = client.post(
        "/supplier/1/compliance",
        data={
            "legal_form": "Legal person",
            "trade_license_no": "CN-123456",
            "trade_license_authority": "Dubai DED",
            "incorporation_source": "Dubai DED portal",
            "incorporation_verified_on": TODAY,
            "incorporation_verified_by": "Waqar",
            "details_match": "Yes",
            "rep_name": "Ali",
            "rep_designation": "General Manager",
            "rep_in_licence": "Yes",
            "rep_id_type": "Emirates ID",
            "rep_id_no": "784-1990-1234567-1",
            "risk_addr_change": "No",
            "risk_people_change": "No",
            "risk_disproportionate": "No",
            "risk_rating": "Low",
            "place_verify_method": "Electronic means",
            "place_verify_on": TODAY,
            "place_verify_by": "Waqar",
            "place_compatible": "Yes",
            "supplies_12m": "50000",
            "supplies_next_12m": "60000",
            "status": "Verified",
            "verified_by": "Waqar",
            "verified_on": TODAY,
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200

    with app.app_context():
        db = open_db()
        row = db.execute("SELECT * FROM supplier_compliance WHERE supplier_id = 1").fetchone()
        assert row is not None
        assert row["status"] == "Verified"
        assert row["risk_rating"] == "Low"
        assert row["next_due"] == (date.today() + timedelta(days=365)).isoformat()
        # Art. 3.4 — below AED 375,000, so no bank confirmation / media review
        assert row["bank_check_required"] == "No"


def test_compliance_high_spend_flags_375k_threshold(app, client):
    seed(app)
    login(client)
    client.post(
        "/supplier/1/compliance",
        data={"supplies_12m": "500000", "supplies_next_12m": "450000", "status": "Pending Docs"},
        follow_redirects=True,
    )

    with app.app_context():
        db = open_db()
        row = db.execute("SELECT * FROM supplier_compliance WHERE supplier_id = 1").fetchone()
        assert row["bank_check_required"] == "Yes"
        assert row["status"] == "Pending Docs"

    body = client.get("/supplier/1/compliance").data.decode("utf-8", errors="replace")
    assert "AED 375,000" in body          # Art. 3.4 warning surfaced
    assert "AED 100,000" in body          # Art. 6.2 warning surfaced


def test_compliance_is_idempotent_add_only(app, client):
    """Saving twice must update one row, never duplicate or touch suppliers."""
    seed(app)
    login(client)
    client.post("/supplier/1/compliance", data={"status": "Pending Docs"})
    client.post("/supplier/1/compliance", data={"status": "Verified", "verified_on": TODAY})

    with app.app_context():
        db = open_db()
        assert db.execute("SELECT COUNT(*) FROM supplier_compliance").fetchone()[0] == 1
        # suppliers table untouched apart from the row we inserted in seed()
        sup = db.execute("SELECT supplier_name, trn FROM suppliers WHERE id = 1").fetchone()
        assert sup["supplier_name"] == "Test Supplier LLC"
        assert sup["trn"] == "100000000000003"


def test_invoice_with_vat_requires_article_4_checklist(app, client):
    seed(app)
    login(client)

    resp = client.post(
        "/supplier/1/invoices/add",
        data={"invoice_no": "INV-100", "invoice_date": TODAY, "amount": "5000", "vat_percentage": "5"},
        follow_redirects=True,
    )
    body = resp.data.decode("utf-8", errors="replace")
    assert resp.status_code == 200
    assert "Article 4 verification" in body   # blocking flash message

    with app.app_context():
        db = open_db()
        assert db.execute("SELECT COUNT(*) FROM supplier_invoices").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM supplier_supply_verification").fetchone()[0] == 0


def test_invoice_with_checklist_is_saved_with_verification(app, client):
    seed(app)
    login(client)

    resp = client.post(
        "/supplier/1/invoices/add",
        data={
            "invoice_no": "INV-101",
            "invoice_date": TODAY,
            "amount": "5000",
            "vat_percentage": "5",
            **ALL_CHECKS,
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200

    with app.app_context():
        db = open_db()
        inv = db.execute("SELECT id, vat_amount FROM supplier_invoices WHERE invoice_no='INV-101'").fetchone()
        assert inv is not None
        assert round(float(inv["vat_amount"]), 2) == 250.00

        ver = db.execute(
            "SELECT * FROM supplier_supply_verification WHERE ref_type='invoice' AND ref_id=?",
            (inv["id"],),
        ).fetchone()
        assert ver is not None
        assert ver["chk_general"] == "Yes"
        assert ver["exception_applied"] == "No"
        assert ver["vat_amount"] == 250.00
        assert ver["verified_on"]


def test_no_answer_needs_written_justification(app, client):
    seed(app)
    login(client)

    bad = dict(ALL_CHECKS)
    bad["goods_origin_verified"] = "No"
    bad["verification_note"] = ""

    resp = client.post(
        "/supplier/1/invoices/add",
        data={"invoice_no": "INV-102", "invoice_date": TODAY, "amount": "1000", "vat_percentage": "5", **bad},
        follow_redirects=True,
    )
    body = resp.data.decode("utf-8", errors="replace")
    assert "written and justified explanation" in body or "record the clear and justified" in body
    with app.app_context():
        db = open_db()
        assert db.execute("SELECT COUNT(*) FROM supplier_invoices").fetchone()[0] == 0

    # With the justification recorded it goes through
    bad["verification_note"] = "Supplier replaced the damaged part — market price confirmed by two quotes."
    resp = client.post(
        "/supplier/1/invoices/add",
        data={"invoice_no": "INV-102", "invoice_date": TODAY, "amount": "1000", "vat_percentage": "5", **bad},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    with app.app_context():
        db = open_db()
        assert db.execute("SELECT COUNT(*) FROM supplier_invoices").fetchone()[0] == 1


def test_small_supply_exception_art_6_1(app, client):
    seed(app)
    login(client)

    # Below AED 10,000 excl. VAT -> the checklist can be bypassed
    resp = client.post(
        "/supplier/1/invoices/add",
        data={
            "invoice_no": "INV-200",
            "invoice_date": TODAY,
            "amount": "9000",
            "vat_percentage": "5",
            "exception_applied": "on",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    with app.app_context():
        db = open_db()
        assert db.execute("SELECT COUNT(*) FROM supplier_invoices WHERE invoice_no='INV-200'").fetchone()[0] == 1
        ver = db.execute("SELECT * FROM supplier_supply_verification WHERE supply_ref='INV-200'").fetchone()
        assert ver is not None
        assert ver["exception_applied"] == "Yes"

    # Not below AED 10,000 -> exception refused (Art. 6.1)
    resp = client.post(
        "/supplier/1/invoices/add",
        data={
            "invoice_no": "INV-201",
            "invoice_date": TODAY,
            "amount": "25000",
            "vat_percentage": "5",
            "exception_applied": "on",
        },
        follow_redirects=True,
    )
    body = resp.data.decode("utf-8", errors="replace")
    assert "AED 10,000 exception" in body
    with app.app_context():
        db = open_db()
        assert db.execute("SELECT COUNT(*) FROM supplier_invoices WHERE invoice_no='INV-201'").fetchone()[0] == 0


def test_invoice_without_vat_needs_no_checklist(app, client):
    seed(app)
    login(client)
    resp = client.post(
        "/supplier/1/invoices/add",
        data={"invoice_no": "INV-300", "invoice_date": TODAY, "amount": "700", "vat_percentage": "0"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    with app.app_context():
        db = open_db()
        assert db.execute("SELECT COUNT(*) FROM supplier_invoices WHERE invoice_no='INV-300'").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM supplier_supply_verification").fetchone()[0] == 0


def test_supplier_list_shows_verification_badge(app, client):
    seed(app)
    login(client)
    body = client.get("/supplier/list").data.decode("utf-8", errors="replace")
    assert "VAT Verification" in body
    assert "Not Verified" in body

    client.post("/supplier/1/compliance", data={"status": "Verified", "verified_on": TODAY})
    body = client.get("/supplier/list").data.decode("utf-8", errors="replace")
    assert "Verified" in body


def test_verification_register_page(app, client):
    seed(app)
    login(client)
    resp = client.get("/supplier/compliance/register")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert "Test Supplier LLC" in body
    assert "AED 375,000" in body


def test_profile_and_documents_tab_render(app, client):
    seed(app)
    login(client)
    resp = client.get("/supplier/1?tab=documents")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert "VAT Verification" in body
    resp = client.get("/supplier/1")
    assert resp.status_code == 200
    assert b"input tax risk" in resp.data.lower()


def test_invoice_form_shows_article_4_block(app, client):
    seed(app)
    login(client)
    resp = client.get("/supplier/1/invoices/add")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")
    assert 'id="vatChecks"' in body
    assert "chk_general" in body
    assert "goods_origin_verified" in body
    assert "exception_applied" in body
    # Warning shown while the supplier itself is not yet verified
    assert "Supplier verification" in body or "input tax" in body.lower()
