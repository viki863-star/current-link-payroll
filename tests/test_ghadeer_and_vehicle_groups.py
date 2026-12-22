"""Vehicle registry divided sections + Ghadeer (TAQA prepaid water) cards.

Note: /fleet/vehicles and /fleet/vehicles/<plate> routes carry pre-existing
PostgreSQL-only SQL (DISTINCT ON), so route-level checks skip on the local
sqlite scratch DB — grouping logic + template rendering are covered directly.
"""

import pytest

VEHICLES = [
    ("TR-111", "Flat Bed Trailer", "Flat Bed 12M", "Trailer"),
    ("TR-222", "Tractor Unit", "Tractor", "Head"),
    ("WT-333", "Tanker - Drinking Water", "Tanker Drinking", "Solo"),
    ("NT-444", "Tanker - Non-Drinking Water", "Tanker Non-Drinking", "Solo"),
    ("DT-555", "Tanker - Drainage", "Tanker Drainage", "Solo"),
    ("CR-666", "Crane", "Crane", "Solo"),
    ("FL-777", "Forklift", "Forklift", "Solo"),
    ("BK-888", "Box Truck", "Box Truck", "Solo"),
]

SECTION_TITLES = [
    "Trailers",
    "Drinking Water Tankers",
    "Non-Drinking Water Tankers",
    "Drainage Tankers",
    "Cranes",
    "Forklifts",
    "Other Vehicles",
]


def _admin(client):
    with client.session_transaction() as s:
        s["role"] = "admin"
        s["admin_workspace"] = "universal"


def _backend(app):
    from app.database import open_db

    with app.app_context():
        return open_db().backend


def _skip_if_not_postgres(app):
    if _backend(app) != "postgres":
        pytest.skip("route uses PG-only DISTINCT ON SQL; local scratch DB is sqlite")


def _seed(app):
    import app.fleet.routes as fleet_routes
    from app.database import open_db

    with app.app_context():
        # fresh DB per test: make sure fleet tables are (re)created for it
        fleet_routes._fleet_tables_ensured = False
        fleet_routes.ensure_fleet_tables()
        db = open_db()
        for plate, vtype, sub, cat in VEHICLES:
            db.execute(
                "INSERT OR IGNORE INTO vehicles (plate_no, vehicle_type, vehicle_sub_type, vehicle_category, status) "
                "VALUES (?, ?, ?, ?, 'Active')",
                (plate, vtype, sub, cat),
            )
        db.commit()


def _tx(client, card_id, **form):
    return client.post(f"/fleet/ghadeer-cards/{card_id}/tx", data=form, follow_redirects=True)


def test_vehicle_group_key_mapping():
    from app.fleet.routes import _vehicle_group_key

    expected = {
        "TR-111": "trailers",
        "TR-222": "trailers",
        "WT-333": "drinking",
        "NT-444": "non_drinking",
        "DT-555": "drainage",
        "CR-666": "cranes",
        "FL-777": "forklifts",
        "BK-888": "others",
    }
    for plate, vtype, sub, cat in VEHICLES:
        key = _vehicle_group_key(
            {"vehicle_type": vtype, "vehicle_sub_type": sub, "vehicle_category": cat}
        )
        assert key == expected[plate], f"{plate} -> {key}"

    # substring edge cases: "non-drinking" contains "drinking"
    assert _vehicle_group_key({"vehicle_type": "Tanker - Non-Drinking Water"}) == "non_drinking"
    assert _vehicle_group_key({"vehicle_type": "Tanker - Drinking Water"}) == "drinking"
    assert _vehicle_group_key({"vehicle_type": "Tanker - Drainage"}) == "drainage"
    # category alone decides trailers (user edits category -> moves section)
    assert _vehicle_group_key({"vehicle_category": "Trailer", "vehicle_type": "Box Truck"}) == "trailers"
    assert _vehicle_group_key({"vehicle_type": "Curtain Side Trailer"}) == "trailers"
    assert _vehicle_group_key({"vehicle_type": "Excavator"}) == "others"


def test_vehicle_list_template_divided_sections(app, client):
    from flask import render_template

    from app.database import open_db
    from app.fleet.routes import VEHICLE_GROUPS, _vehicle_group_key

    _admin(client)
    _seed(app)
    with app.app_context():
        db = open_db()
        vehicles = [dict(r) for r in db.execute("SELECT * FROM vehicles ORDER BY plate_no").fetchall()]

    grouped = {key: [] for key, _, _ in VEHICLE_GROUPS}
    for v in vehicles:
        grouped[_vehicle_group_key(v)].append(v)
    groups = [(k, t, i, grouped[k]) for k, t, i in VEHICLE_GROUPS if grouped[k]]
    group_counts = [(k, t, i, len(grouped[k])) for k, t, i in VEHICLE_GROUPS]

    with app.test_request_context("/fleet/vehicles"):
        html = render_template(
            "fleet/vehicle_list.html",
            vehicles=vehicles,
            groups=groups,
            group_counts=group_counts,
            stats={"total": 8, "active": 8, "inactive": 0, "heads": 1, "trailers": 1},
            q="",
            type_filter="",
            ownership_filter="",
            status_filter="",
            vehicle_types=[],
            ownership_types=[],
            VEHICLE_TYPES=[],
            OWNERSHIP_TYPES=[],
        )

    for title in SECTION_TITLES:
        assert title in html, f"missing section: {title}"
    # 7 section anchors rendered
    assert html.count('id="grp-') == 7
    # each vehicle inside its section: check plate order relative to anchors
    pos = {k: html.index(f'id="grp-{k}"') for k in ("trailers", "drinking", "non_drinking", "drainage", "cranes", "forklifts", "others")}
    plate_at = {plate: html.index(plate) for plate, *_ in VEHICLES}
    assert plate_at["TR-111"] > pos["trailers"]
    assert plate_at["TR-222"] > pos["trailers"]
    assert plate_at["WT-333"] > pos["drinking"]
    assert plate_at["NT-444"] > pos["non_drinking"]
    assert plate_at["DT-555"] > pos["drainage"]
    assert plate_at["CR-666"] > pos["cranes"]
    assert plate_at["FL-777"] > pos["forklifts"]
    assert plate_at["BK-888"] > pos["others"]
    # drinking section must come BEFORE non-drinking plate
    assert plate_at["WT-333"] < plate_at["NT-444"]
    # group count chips present in KPI row
    assert "Drinking Water Tankers: <strong>1</strong>" in html.replace("  ", " ")


def test_vehicle_list_route_divided_sections(app, client):
    _admin(client)
    _seed(app)
    _skip_if_not_postgres(app)
    rv = client.get("/fleet/vehicles")
    assert rv.status_code == 200
    html = rv.get_data(as_text=True)
    for title in SECTION_TITLES:
        assert title in html, f"missing section: {title}"


def test_ghadeer_card_lifecycle(app, client):
    _admin(client)
    _seed(app)

    # list page renders empty
    rv = client.get("/fleet/ghadeer-cards")
    assert rv.status_code == 200
    assert "No Ghadeer cards yet" in rv.get_data(as_text=True)

    # add card with opening balance
    rv = client.post(
        "/fleet/ghadeer-cards/add",
        data={
            "card_no": "GH-001",
            "vehicle_plate": "WT-333",
            "cardholder": "Driver Sami",
            "opening_balance": "5000",
            "tx_date": "2026-10-01",
            "notes": "first card",
        },
        follow_redirects=True,
    )
    assert rv.status_code == 200
    html = rv.get_data(as_text=True)
    assert "GH-001" in html
    assert "5000.00" in html  # opening balance on detail hero

    # duplicate rejected
    rv = client.post("/fleet/ghadeer-cards/add", data={"card_no": "gh-001"}, follow_redirects=True)
    assert "already exists" in rv.get_data(as_text=True)

    from app.database import open_db

    with app.app_context():
        db = open_db()
        card = db.execute("SELECT id FROM ghadeer_cards WHERE card_no = 'GH-001'").fetchone()
        card_id = card["id"]

    # recharge + fill
    _tx(client, card_id, tx_type="Recharge", amount="2500", tx_date="2026-10-02", station="TAQA Mussafah")
    _tx(
        client,
        card_id,
        tx_type="Fill",
        amount="1200",
        tx_date="2026-10-03",
        volume_m3="10",
        station="TAQA Mussafah",
        ref_no="R-77",
    )

    html = client.get(f"/fleet/ghadeer-cards/{card_id}").get_data(as_text=True)
    assert "6300.00" in html  # 5000 + 2500 - 1200
    assert "TAQA Mussafah" in html
    assert "10 m³" in html or "10.0" in html

    # list page shows the balance too
    html = client.get("/fleet/ghadeer-cards").get_data(as_text=True)
    assert "6300.00" in html

    # card with transactions cannot be deleted
    rv = client.post(f"/fleet/ghadeer-cards/{card_id}/delete", follow_redirects=True)
    assert "set its status to Inactive" in rv.get_data(as_text=True)

    # delete the Fill entry -> balance rises
    with app.app_context():
        db = open_db()
        tx = db.execute(
            "SELECT id FROM ghadeer_transactions WHERE card_id = ? AND tx_type = 'Fill'", (card_id,)
        ).fetchone()
    client.post(f"/fleet/ghadeer-cards/{card_id}/tx/{tx['id']}/delete", follow_redirects=True)
    html = client.get(f"/fleet/ghadeer-cards/{card_id}").get_data(as_text=True)
    assert "7500.00" in html  # 5000 + 2500

    # edit card: rename
    rv = client.post(
        f"/fleet/ghadeer-cards/{card_id}/edit",
        data={"card_no": "GH-001-B", "vehicle_plate": "WT-333", "status": "Active"},
        follow_redirects=True,
    )
    assert "GH-001-B" in rv.get_data(as_text=True)


def test_vehicle_profile_shows_ghadeer_card(app, client):
    _admin(client)
    _seed(app)
    _skip_if_not_postgres(app)

    client.post(
        "/fleet/ghadeer-cards/add",
        data={"card_no": "GH-PR", "vehicle_plate": "WT-333", "opening_balance": "6300"},
        follow_redirects=True,
    )
    html = client.get("/fleet/vehicles/WT-333?tab=overview").get_data(as_text=True)
    assert "Ghadeer GH-PR" in html
    assert "AED 6300" in html


def test_ghadeer_validation(app, client):
    _admin(client)
    _seed(app)
    rv = client.post(
        "/fleet/ghadeer-cards/add",
        data={"card_no": "GH-9", "vehicle_plate": "WT-333"},
        follow_redirects=True,
    )
    assert rv.status_code == 200

    from app.database import open_db

    with app.app_context():
        db = open_db()
        card = db.execute("SELECT id FROM ghadeer_cards WHERE card_no = 'GH-9'").fetchone()
        card_id = card["id"]

    # amount required
    rv = _tx(client, card_id, tx_type="Recharge", amount="0")
    assert "greater than zero" in rv.get_data(as_text=True)
    # bad type rejected
    rv = _tx(client, card_id, tx_type="Hack", amount="100")
    assert "Invalid transaction type" in rv.get_data(as_text=True)
    # empty card deletes fine
    rv = client.post(f"/fleet/ghadeer-cards/{card_id}/delete", follow_redirects=True)
    assert "deleted" in rv.get_data(as_text=True)


def _png_bytes():
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (120, 75), (40, 90, 200)).save(buf, format="PNG")
    return buf.getvalue()


def test_ghadeer_card_photos_and_pdf(app, client):
    import io

    _admin(client)
    _seed(app)
    client.post("/fleet/ghadeer-cards/add", data={"card_no": "GH-PH"}, follow_redirects=True)

    from app.database import open_db

    with app.app_context():
        db = open_db()
        cid = db.execute("SELECT id FROM ghadeer_cards WHERE card_no = 'GH-PH'").fetchone()["id"]

    png = _png_bytes()

    # upload front
    rv = client.post(
        f"/fleet/ghadeer-cards/{cid}/image/front",
        data={"image": (io.BytesIO(png), "front.png", "image/png")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert rv.status_code == 200
    assert "Front side photo saved" in rv.get_data(as_text=True)

    # served back byte-identical
    rv = client.get(f"/fleet/ghadeer-cards/{cid}/image/front")
    assert rv.status_code == 200
    assert rv.mimetype == "image/png"
    assert rv.data == png

    # back side
    rv = client.post(
        f"/fleet/ghadeer-cards/{cid}/image/back",
        data={"image": (io.BytesIO(png), "back.png", "image/png")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "Back side photo saved" in rv.get_data(as_text=True)

    # detail page renders both tiles + PDF button
    html = client.get(f"/fleet/ghadeer-cards/{cid}").get_data(as_text=True)
    assert f"/image/front" in html and f"/image/back" in html
    assert "Download PDF" in html

    # list page camera badge
    assert "📷" in client.get("/fleet/ghadeer-cards").get_data(as_text=True)

    # bogus image bytes rejected, original kept
    rv = client.post(
        f"/fleet/ghadeer-cards/{cid}/image/front",
        data={"image": (io.BytesIO(b"definitely not an image"), "x.png", "image/png")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "valid image" in rv.get_data(as_text=True)
    assert client.get(f"/fleet/ghadeer-cards/{cid}/image/front").data == png

    # PDF statement with a real entry
    client.post(
        f"/fleet/ghadeer-cards/{cid}/tx",
        data={"tx_type": "Recharge", "amount": "750", "tx_date": "2026-10-05"},
        follow_redirects=True,
    )
    rv = client.get(f"/fleet/ghadeer-cards/{cid}/pdf")
    assert rv.status_code == 200
    assert rv.mimetype == "application/pdf"
    assert rv.data[:5] == b"%PDF-"
    assert len(rv.data) > 1500
    assert "Ghadeer_Card_GH-PH.pdf" in rv.headers.get("Content-Disposition", "")

    # unknown side -> 404
    assert client.get(f"/fleet/ghadeer-cards/{cid}/image/sideways").status_code == 404

    # remove photo -> 404
    client.post(f"/fleet/ghadeer-cards/{cid}/image/front", data={"action": "delete"}, follow_redirects=True)
    assert client.get(f"/fleet/ghadeer-cards/{cid}/image/front").status_code == 404

    # cleanup: tx then card
    with app.app_context():
        db = open_db()
        db.execute("DELETE FROM ghadeer_transactions WHERE card_id = ?", (cid,))
        db.commit()
    client.post(f"/fleet/ghadeer-cards/{cid}/delete", follow_redirects=True)
    with app.app_context():
        db = open_db()
        assert db.execute("SELECT COUNT(*) FROM ghadeer_cards").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM ghadeer_transactions").fetchone()[0] == 0
