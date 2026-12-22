"""Share-card (screenshot summary) on /owner-fund.

The owner-fund page renders a screenshot-friendly summary card showing the
last N transactions with a running balance and a headline "Baki Raqam"
figure, so the admin can screenshot it and send it to the company owner.
"""

def admin_session(client):
    with client.session_transaction() as session:
        session["role"] = "admin"
        session["display_name"] = "Admin"


def _seed_entry(client, **overrides):
    payload = {
        "entry_id": "",
        "owner_name": "Nasrullah",
        "entry_date": "2026-04-12",
        "amount": "50000",
        "received_by": "Waqar",
        "payment_method": "Cash",
        "transaction_type": "IN",
        "details": "seed entry",
    }
    payload.update(overrides)
    return client.post("/owner-fund", data=payload, follow_redirects=True)


def test_share_card_renders_with_headline_balance(app, client):
    admin_session(client)

    created_in = _seed_entry(client)
    assert b"Owner fund entry saved." in created_in.data

    created_out = _seed_entry(
        client,
        entry_date="2026-04-15",
        amount="20000",
        transaction_type="OUT",
        details="diesel expense",
    )
    assert b"Owner fund entry saved." in created_out.data

    page = client.get("/owner-fund")

    assert page.status_code == 200
    assert b'id="ofShare"' in page.data
    assert b"Baki Raqam" in page.data
    assert b"Transaction Summary" in page.data
    # Copy + print tools used to hand the summary to the owner
    assert b'id="ofCopyBtn"' in page.data
    assert b"Print / PDF" in page.data
    # Running-balance column of the share card
    assert b"Last2 Transactions" in page.data.replace(b" ", b"") or b"Last 2 Transactions" in page.data
    assert b"running balance" in page.data

    # 50000 in - 20000 out = 30000 outstanding
    assert b"30000.00" in page.data


def test_share_card_balance_tracks_selected_period(app, client):
    admin_session(client)

    _seed_entry(client, entry_date="2026-03-01", amount="10000", details="march deposit")
    _seed_entry(client, entry_date="2026-04-12", amount="50000", details="april deposit")

    # Filtered to March only -> closing balance must be 10000, not 60000
    page = client.get("/owner-fund?date_from=2026-03-01&date_to=2026-03-31")
    assert page.status_code == 200
    assert b'id="ofShare"' in page.data
    assert b"10000.00" in page.data
    assert b"60000.00" not in page.data


def test_share_card_absent_when_no_transactions(app, client):
    admin_session(client)

    page = client.get("/owner-fund")
    assert page.status_code == 200
    # No entries seeded -> the share card is not rendered at all
    assert b'id="ofShare"' not in page.data


def test_share_card_requires_admin(app, client):
    with client.session_transaction() as session:
        session["role"] = "driver"
        session["driver_id"] = "DRV-T1"
        session["display_name"] = "Driver"

    page = client.get("/owner-fund", follow_redirects=False)
    # Drivers must never see the owner fund ledger (it holds money figures)
    assert page.status_code in (302, 403)
    assert b'id="ofShare"' not in page.data


def test_share_card_last_rows_are_most_recent(app, client):
    admin_session(client)

    for i in range(1, 6):
        _seed_entry(
            client,
            entry_date=f"2026-04-{i:02d}",
            amount=str(1000 * i),
            details=f"entry {i}",
        )

    page = client.get("/owner-fund")
    assert page.status_code == 200

    html = page.data.decode("utf-8", "ignore")
    card_start = html.index('id="ofShare"')
    card_end = html.index("of-share-foot", card_start)
    card = html[card_start:card_end]

    # Chronological order inside the card: oldest of the last rows first,
    # most recent last (so the final row shows the current balance).
    assert card.index("entry 1") < card.index("entry 5")
    # The newest transaction carries the running total 1+2+3+4+5 = 15000
    assert "15000.00" in card


def test_share_card_flags_a_negative_balance(app, client):
    """Money paid out beyond what the owner deposited must read as an advance."""
    admin_session(client)

    _seed_entry(client, entry_date="2026-05-01", amount="10000", details="deposit")
    _seed_entry(
        client,
        entry_date="2026-05-02",
        amount="25000",
        transaction_type="OUT",
        details="overspend",
    )

    page = client.get("/owner-fund")
    assert page.status_code == 200
    html = page.data.decode("utf-8", "ignore")

    assert b'id="ofShare"' in page.data
    assert b'class="of-share-hero is-neg"' in page.data
    assert b"-15000.00" in page.data
    assert "advance" in html


def test_share_card_carries_data_for_the_copy_button(app, client):
    """The plain-text summary is built in JS from these attributes."""
    admin_session(client)

    _seed_entry(client, entry_date="2026-06-01", amount="4000", details="deposit")
    _seed_entry(
        client,
        entry_date="2026-06-02",
        amount="1500",
        transaction_type="OUT",
        details="fuel",
    )

    page = client.get("/owner-fund")
    html = page.data.decode("utf-8", "ignore")
    card = html[html.index('id="ofShare"') :]

    assert 'data-bal="2500.00"' in card
    assert 'data-in="4000.00"' in card
    assert 'data-out="1500.00"' in card
    assert 'data-asof="' in card
    assert 'data-period="All time"' in card


def test_share_card_uses_the_selected_period(app, client):
    admin_session(client)

    _seed_entry(client, entry_date="2026-07-05", amount="9000", details="july")

    page = client.get("/owner-fund?month=2026-07")
    html = page.data.decode("utf-8", "ignore")

    assert b'id="ofShare"' in page.data
    assert 'data-period="Month: 2026-07"' in html
    assert "Month: 2026-07" in html
