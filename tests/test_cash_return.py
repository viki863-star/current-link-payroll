"""'Return' transactions: cash handed back by the driver.

Mirrors the EMP-0027 (Dil Rooz) settlement story of Oct 2026:

  advances issued ....... 10,000 + 10 ................. 10,010
  recovered via slips ... 980 (Sep) + 1,340 (Oct) .....  2,320
  cash returned ......... 5,000 + 2,690 ...............  7,690
  outstanding .........................................      0.00

Returns reduce the open balance, are never consumed by the FIFO deduction,
and never create an owner-fund OUT entry (the cash came IN, not out).
"""

EMP = "EMP-0027"


def _admin(client):
    with client.session_transaction() as s:
        s["role"] = "admin"
        s["admin_workspace"] = "universal"


def _seed(app):
    from app.database import open_db
    from app.hr.routes import ensure_employees_table

    with app.app_context():
        ensure_employees_table()
        db = open_db()
        db.execute(
            "INSERT OR IGNORE INTO employees "
            "(employee_id, full_name, phone_number, employee_type, department, join_date, status) "
            "VALUES (?, 'Dil Rooz', '0502222222', 'Driver', 'Transport', '2026-01-01', 'Active')",
            (EMP,),
        )
        db.execute(
            "INSERT OR IGNORE INTO drivers "
            "(driver_id, full_name, phone_number, vehicle_no, shift, vehicle_type, basic_salary, duty_start, status) "
            "VALUES (?, 'Dil Rooz', '0502222222', '37977', 'Morning', 'Truck', 3000, '2026-01-01', 'Active')",
            (EMP,),
        )
        # Issued advances: 10,000 (Sep) + 10 (Oct)
        db.execute(
            "INSERT INTO driver_transactions "
            "(driver_id, entry_date, salary_month, txn_type, source, amount, details) "
            "VALUES (?, '2026-09-23', '2026-09', 'Advance', 'Cash', 10000, 'take from zairki dokan'), "
            "      (?, '2026-10-05', '2026-10', 'Advance', 'Cash', 10, 'Chanda')",
            (EMP, EMP),
        )
        # Cash returned: 5,000 + 2,690
        db.execute(
            "INSERT INTO driver_transactions "
            "(driver_id, entry_date, salary_month, txn_type, source, amount, details) "
            "VALUES (?, '2026-10-10', '2026-10', 'Return', 'Cash', 5000, 'Cash returned to office'), "
            "      (?, '2026-10-12', '2026-10', 'Return', 'Cash', 2690, 'Cash returned to office')",
            (EMP, EMP),
        )
        # Salary deductions from the advance: Sep 980 / Oct 1,340
        for m, ded in (("2026-09", 980), ("2026-10", 1340)):
            db.execute(
                "INSERT INTO salary_store "
                "(driver_id, entry_date, salary_month, basic_salary, monthly_basic_salary, ot_amount, net_salary) "
                "VALUES (?, ?, ?, 3000, 3000, 0, 3000)",
                (EMP, f"{m}-01", m),
            )
            store = db.execute(
                "SELECT id FROM salary_store WHERE driver_id=? AND salary_month=?",
                (EMP, m),
            ).fetchone()
            db.execute(
                "INSERT INTO salary_slips "
                "(driver_id, salary_store_id, salary_month, total_deductions, available_advance, "
                " remaining_advance, salary_after_deduction, actual_paid_amount, company_balance_due, "
                " payment_source, paid_by, net_payable, pdf_path) "
                "VALUES (?, ?, ?, ?, 9030, 7690, 1660, 1660, 0, 'Cash', 'Admin', 3000, 'slip.pdf')",
                (EMP, store["id"], m, ded),
            )
        db.commit()


# ── Math ──────────────────────────────────────────────────────────

def test_advance_summary_returns_reduce_outstanding(app):
    from app.database import open_db
    from app.routes import _advance_summary

    _seed(app)
    with app.app_context():
        db = open_db()
        s = _advance_summary(db, EMP)

    assert s["total_advance"] == 10010.0     # issued only (returns excluded)
    assert s["total_returned"] == 7690.0
    assert s["total_deducted"] == 2320.0
    assert s["remaining_advance"] == 0.0     # 10,010 − 2,320 − 7,690


def test_kata_truth_outstanding_zero_and_return_rows(app):
    from app.database import open_db
    from app.hr.routes import _kata_truth

    _seed(app)
    with app.app_context():
        db = open_db()
        truth = _kata_truth(db, EMP)

    assert truth["total_given"] == 10010.0
    assert truth["total_returned"] == 7690.0
    assert truth["total_deducted"] == 2320.0
    assert truth["outstanding"] == 0.0

    ret = [r for r in truth["rows"] if r["is_return"]]
    assert len(ret) == 2
    assert all(r["status"] == "returned" for r in ret)
    assert all(r["remaining"] == 0.0 and r["deducted"] == 0.0 for r in ret)
    assert all(r["signed"] < 0 for r in ret)

    issued = [r for r in truth["rows"] if not r["is_return"]]
    assert len(issued) == 2
    assert all(r["remaining"] >= 0 for r in issued)


def test_fifo_deduction_never_consumes_returns(app):
    from app.database import open_db
    from app.routes import _apply_fifo_deduction

    _seed(app)
    with app.app_context():
        db = open_db()
        slip = db.execute(
            "SELECT id FROM salary_slips WHERE driver_id=? AND salary_month='2026-10' ORDER BY id DESC LIMIT 1",
            (EMP,),
        ).fetchone()
        # Try to consume way more than exists — must stop at the real issued
        # total and must never touch the two Return rows.
        _apply_fifo_deduction(db, EMP, slip["id"], 50000, "2026-10")
        rows = db.execute(
            "SELECT id, txn_type, remaining_amount, is_fully_deducted "
            "FROM driver_transactions WHERE driver_id=? ORDER BY id",
            (EMP,),
        ).fetchall()
        ret_ids = [r["id"] for r in rows if (r["txn_type"] or "").upper() == "RETURN"]
        consumed = db.execute(
            "SELECT transaction_id FROM driver_transaction_deductions WHERE driver_id=?",
            (EMP,),
        ).fetchall()
        db.commit()

    assert len(ret_ids) == 2
    assert not {r["transaction_id"] for r in consumed} & set(ret_ids)
    for r in rows:
        if r["id"] in ret_ids:
            # returns start with no tracked remainder and FIFO must leave them
            # exactly that way — if they had been consumed, the flags above
            # would have flipped to fully deducted.
            assert not r["remaining_amount"]
            assert not r["is_fully_deducted"]
        else:
            assert r["is_fully_deducted"]


def test_regression_no_returns_behave_exactly_as_before(app):
    """Driver with no Return rows: totals identical to the old formula."""
    from app.database import open_db
    from app.hr.routes import _kata_truth
    from app.routes import _advance_summary

    _seed(app)
    with app.app_context():
        db = open_db()
        db.execute(
            "DELETE FROM driver_transactions WHERE driver_id=? AND txn_type='Return'",
            (EMP,),
        )
        db.commit()
        s = _advance_summary(db, EMP)
        truth = _kata_truth(db, EMP)

    assert s["total_returned"] == 0.0
    assert s["total_advance"] == 10010.0
    # 10,010 − 2,320 = 7,690 still open (no cash back yet)
    assert s["remaining_advance"] == 7690.0
    assert truth["outstanding"] == 7690.0


# ── Owner fund integrity ──────────────────────────────────────────

def _post_txn(client, txn_type, amount):
    return client.post(
        f"/hr/employees/{EMP}/transactions",
        data={
            "entry_date": "2026-10-12",
            "salary_month": "2026-10",
            "txn_type": txn_type,
            "source": "Owner Fund",
            "given_by": "Owner",
            "amount": str(amount),
            "details": "Settlement cash",
        },
        follow_redirects=True,
    )


def test_return_entry_creates_no_owner_fund_out(app, client):
    from app.database import open_db

    _seed(app)
    _admin(client)

    resp = _post_txn(client, "Advance", 500)
    assert resp.status_code == 200
    with app.app_context():
        db = open_db()
        after_advance = db.execute(
            "SELECT COUNT(*) c FROM owner_fund_entries "
            "WHERE source_table='driver_transactions'"
        ).fetchone()["c"]
        assert after_advance >= 1  # regression: advance still tracks owner fund

    resp = _post_txn(client, "Return", 5000)
    assert resp.status_code == 200
    with app.app_context():
        db = open_db()
        after_return = db.execute(
            "SELECT COUNT(*) c FROM owner_fund_entries "
            "WHERE source_table='driver_transactions'"
        ).fetchone()["c"]
        rows = db.execute(
            "SELECT COUNT(*) c FROM driver_transactions WHERE driver_id=? AND txn_type='Return' "
            "AND amount=5000 AND details='Settlement cash'",
            (EMP,),
        ).fetchone()

    assert rows["c"] == 1                       # the Return itself was saved
    assert after_return == after_advance        # but no new owner-fund OUT row


# ── UI ────────────────────────────────────────────────────────────

def test_transactions_page_shows_returned_card_and_options(app, client):
    _seed(app)
    _admin(client)

    resp = client.get(f"/hr/employees/{EMP}/transactions")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "Returned In Cash" in html
    assert "Return (cash received back)" in html
    # Outstanding must read zeroed on the summary strip
    assert "AED 0.00" in html


def test_kata_pdfs_generate_with_returns(app):
    """Full-history and month kata PDFs build cleanly with Return rows."""
    import tempfile
    from pathlib import Path

    from app.database import open_db
    from app.pdf_service import generate_kata_pdf

    _seed(app)
    with app.app_context():
        db = open_db()
        driver = dict(db.execute("SELECT * FROM drivers WHERE driver_id=?", (EMP,)).fetchone())
        salary_rows = db.execute(
            "SELECT entry_date, salary_month, basic_salary, ot_amount, net_salary, remarks, "
            "personal_vehicle, personal_vehicle_note FROM salary_store WHERE driver_id=? "
            "ORDER BY entry_date ASC, id ASC",
            (EMP,),
        ).fetchall()
        txns = db.execute(
            "SELECT id, entry_date, salary_month, txn_type, source, given_by, amount, details, "
            "remaining_amount, is_fully_deducted FROM driver_transactions WHERE driver_id=? "
            "ORDER BY entry_date ASC, id ASC",
            (EMP,),
        ).fetchall()
        slips = db.execute(
            "SELECT id, generated_at, salary_month, total_deductions, remaining_advance, "
            "salary_after_deduction, actual_paid_amount, company_balance_due, net_payable, "
            "payment_source, paid_by FROM salary_slips WHERE driver_id=? ORDER BY generated_at ASC, id ASC",
            (EMP,),
        ).fetchall()

        with tempfile.TemporaryDirectory() as td:
            p_full = generate_kata_pdf(driver, list(salary_rows), list(txns), list(slips), [], td, "")
            p_month = generate_kata_pdf(
                driver, list(salary_rows), list(txns), list(slips), [], td, "", month_value="2026-10"
            )
            assert p_full and Path(p_full).exists()
            assert p_month and Path(p_month).exists()
