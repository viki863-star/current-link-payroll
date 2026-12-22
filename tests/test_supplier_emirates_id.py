"""Supplier Emirates ID: number + front/back images, printed on the PAID payment voucher.

Covers the whole chain — add/edit form -> suppliers row -> profile card -> the
payment voucher page that carries the PAID stamp.
"""

from io import BytesIO

from app.database import open_db

PNG_1PX = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)

EID_NO = "784-1990-1234567-1"


def _admin(client):
    with client.session_transaction() as s:
        s["role"] = "admin"
        s["admin_workspace"] = "universal"


def _create_supplier(app, client, name="EID Test Supplier", bad_file=False):
    payload = {
        "supplier_name": name,
        "supplier_type": "with_invoice",
        "payment_terms": "Due on receipt",
        "category": "Transport",
        "notes": "for emirates id test",
        "emirates_id_no": EID_NO,
    }
    if bad_file:
        payload["emirates_id_front"] = (BytesIO(b"not an image"), "evil.txt")
    else:
        payload["emirates_id_front"] = (BytesIO(PNG_1PX), "front.png")
        payload["emirates_id_back"] = (BytesIO(PNG_1PX), "back.png")

    resp = client.post("/supplier/add", data=payload, content_type="multipart/form-data")
    assert resp.status_code == 302, resp.data[:400]

    with app.app_context():
        db = open_db()
        row = db.execute(
            "SELECT id, emirates_id_no, emirates_id_front, emirates_id_front_type,"
            " emirates_id_back, emirates_id_back_type FROM suppliers WHERE supplier_name = ?",
            (name,),
        ).fetchone()
    assert row is not None, "supplier was not created"
    return dict(row)


def test_emirates_id_number_and_images_are_stored(app, client):
    _admin(client)
    sup = _create_supplier(app, client)

    assert sup["emirates_id_no"] == EID_NO
    assert sup["emirates_id_front"], "front side was not stored"
    assert sup["emirates_id_back"], "back side was not stored"
    assert sup["emirates_id_front_type"] == "image/png"
    assert sup["emirates_id_back_type"] == "image/png"


def test_profile_shows_emirates_id_card(app, client):
    _admin(client)
    sup = _create_supplier(app, client, name="Profile EID Supplier")

    resp = client.get(f"/supplier/{sup['id']}")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")

    assert "Emirates ID" in body
    assert EID_NO in body
    assert "Emirates ID front" in body
    assert "Emirates ID back" in body
    assert body.count("data:image/png;base64,") >= 2


def test_payment_voucher_prints_emirates_id_and_both_sides(app, client):
    _admin(client)
    sup = _create_supplier(app, client, name="Voucher EID Supplier")

    resp = client.post(
        f"/supplier/{sup['id']}/payments/add",
        data={
            "payment_date": "2026-09-30",
            "amount": "1500.00",
            "payment_method": "Cash",
            "reference_no": "REF-001",
            "notes": "Part settlement of invoice",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302, resp.data[:400]

    with app.app_context():
        db = open_db()
        pay = db.execute(
            "SELECT id FROM supplier_payment_records WHERE supplier_id = ? ORDER BY id DESC",
            (sup["id"],),
        ).fetchone()
    assert pay is not None, "payment was not recorded"

    voucher = client.get(f"/supplier/{sup['id']}/payments/{pay['id']}/voucher")
    assert voucher.status_code == 200, voucher.data[:400]
    body = voucher.data.decode("utf-8", errors="replace")

    # the PAID receipt itself
    assert "PAID" in body
    # emirates id number in the Payee block
    assert EID_NO in body
    assert "Supplier Emirates ID" in body
    assert "Front side" in body
    assert "Back side" in body
    # both images embedded
    assert body.count("data:image/png;base64,") >= 2


def test_edit_keeps_images_when_no_new_file_is_chosen(app, client):
    _admin(client)
    sup = _create_supplier(app, client, name="Edit EID Supplier")

    resp = client.post(
        f"/supplier/{sup['id']}/edit",
        data={
            "supplier_name": "Edit EID Supplier",
            "supplier_type": "with_invoice",
            "payment_terms": "Net 30",
            "status": "Active",
            "notes": "edited",
            "emirates_id_no": EID_NO,
        },
    )
    assert resp.status_code == 302, resp.data[:400]

    with app.app_context():
        db = open_db()
        row = db.execute(
            "SELECT emirates_id_front, emirates_id_back, emirates_id_no FROM suppliers WHERE id = ?",
            (sup["id"],),
        ).fetchone()

    assert row["emirates_id_front"], "front side was wiped by an edit without a new file"
    assert row["emirates_id_back"], "back side was wiped by an edit without a new file"
    assert row["emirates_id_no"] == EID_NO


def test_edit_replaces_images_when_a_new_file_is_uploaded(app, client):
    _admin(client)
    sup = _create_supplier(app, client, name="Replace EID Supplier")

    new_png = PNG_1PX + b"\x00"  # different bytes -> must be stored as-is
    resp = client.post(
        f"/supplier/{sup['id']}/edit",
        data={
            "supplier_name": "Replace EID Supplier",
            "supplier_type": "with_invoice",
            "payment_terms": "Net 30",
            "status": "Active",
            "notes": "replaced",
            "emirates_id_no": "784-1990-7654321-9",
            "emirates_id_front": (BytesIO(new_png), "new_front.png"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 302, resp.data[:400]

    with app.app_context():
        db = open_db()
        row = db.execute(
            "SELECT emirates_id_no, emirates_id_front, emirates_id_back FROM suppliers WHERE id = ?",
            (sup["id"],),
        ).fetchone()

    assert row["emirates_id_no"] == "784-1990-7654321-9"
    import base64

    assert row["emirates_id_front"] == base64.b64encode(new_png).decode("ascii")
    assert row["emirates_id_back"], "back side must survive a one-sided replace"


def test_non_image_file_is_rejected_and_nothing_is_saved(app, client):
    _admin(client)

    resp = client.post(
        "/supplier/add",
        data={
            "supplier_name": "Bad File Supplier",
            "supplier_type": "with_invoice",
            "payment_terms": "Due on receipt",
            "emirates_id_no": EID_NO,
            "emirates_id_front": (BytesIO(b"<script>alert(1)</script>"), "evil.txt"),
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 200, "form should re-render with the error"
    assert b"JPG, PNG or WEBP" in resp.data

    with app.app_context():
        db = open_db()
        count = db.execute(
            "SELECT COUNT(*) FROM suppliers WHERE supplier_name = ?", ("Bad File Supplier",)
        ).fetchone()[0]
    assert count == 0, "a rejected upload must not create a supplier"


def test_voucher_always_carries_the_emirates_id_space(app, client):
    """Suppliers with no Emirates ID still get the ID row + blank front/back boxes."""
    _admin(client)

    resp = client.post(
        "/supplier/add",
        data={"supplier_name": "No EID Supplier", "supplier_type": "with_invoice", "payment_terms": "Cash"},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 302, resp.data[:400]

    with app.app_context():
        db = open_db()
        sup = db.execute("SELECT id FROM suppliers WHERE supplier_name = ?", ("No EID Supplier",)).fetchone()
        assert sup is not None

    resp = client.post(
        f"/supplier/{sup['id']}/payments/add",
        data={"payment_date": "2026-09-30", "amount": "250", "payment_method": "Cash", "notes": "no eid"},
        follow_redirects=False,
    )
    assert resp.status_code == 302, resp.data[:400]

    with app.app_context():
        db = open_db()
        pay = db.execute(
            "SELECT id FROM supplier_payment_records WHERE supplier_id = ? ORDER BY id DESC",
            (sup["id"],),
        ).fetchone()

    voucher = client.get(f"/supplier/{sup['id']}/payments/{pay['id']}/voucher")
    assert voucher.status_code == 200, voucher.data[:400]
    body = voucher.data.decode("utf-8", errors="replace")

    assert "PAID" in body
    # the section is always reserved, even when nothing is stored
    assert "Supplier Emirates ID" in body
    assert "Emirates ID" in body            # Payee column row
    assert "Front side" in body and "Back side" in body
    assert "eid-blank" in body              # the two empty boxes
    assert "eid-blank-line" in body         # the empty "ID No:" line
    # but no image is embedded
    assert "data:image" not in body


def test_voucher_print_css_keeps_the_id_section_on_one_page(app, client):
    """Print must put front/back side by side at card size, not stacked full width."""
    _admin(client)
    sup = _create_supplier(app, client, name="Print Layout Supplier")

    resp = client.post(
        f"/supplier/{sup['id']}/payments/add",
        data={"payment_date": "2026-09-30", "amount": "900", "payment_method": "Cash", "notes": "print layout"},
        follow_redirects=False,
    )
    assert resp.status_code == 302, resp.data[:400]

    with app.app_context():
        db = open_db()
        pay = db.execute(
            "SELECT id FROM supplier_payment_records WHERE supplier_id = ? ORDER BY id DESC",
            (sup["id"],),
        ).fetchone()

    voucher = client.get(f"/supplier/{sup['id']}/payments/{pay['id']}/voucher")
    assert voucher.status_code == 200
    body = voucher.data.decode("utf-8", errors="replace")

    # the print block must exist and must contain the compact ID layout
    assert "@media print" in body
    print_css = body[body.index("@media print"):]
    assert ".pv-eid .g{flex-direction:row" in print_css      # side by side, not stacked
    assert "height:52mm" in print_css                        # capped at actual card height
    assert "object-fit:contain" in print_css                 # no distortion, stays legible
    # screen layout stays full width and stacked (readable)
    assert ".pv-eid .g { display:flex; flex-direction:column" in body
    assert ".pv-eid img { width:100%" in body


def test_profile_shows_emirates_id_space_before_anything_is_uploaded(app, client):
    """The profile must offer the upload slot so the ID can actually be added."""
    _admin(client)
    resp = client.post(
        "/supplier/add",
        data={"supplier_name": "Blank EID Supplier", "supplier_type": "with_invoice", "payment_terms": "Cash"},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 302, resp.data[:400]

    with app.app_context():
        db = open_db()
        sup = db.execute("SELECT id FROM suppliers WHERE supplier_name = ?", ("Blank EID Supplier",)).fetchone()

    resp = client.get(f"/supplier/{sup['id']}")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8", errors="replace")

    assert "Emirates ID" in body
    assert "Add Emirates ID" in body        # upload button
    assert "No image yet" in body           # both empty placeholders
    assert "data:image" not in body
