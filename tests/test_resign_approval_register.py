"""Local E2E: professional staff resignation + job Approval Register.

- Employment Status select (Active / Inactive / Resigned) on staff edit with a
  resignation date; profile + staff list show the status; technician portal
  account is locked (technicians.status -> Inactive); new advances blocked.
- Old form fallback (is_active checkbox only) keeps pre-change behaviour.
- Approval Register (/fleet/approvals/register): every approved/rejected job
  with the exact decision date (decided_at, falling back to approved_at for
  legacy rows), rejection reason, bill no, filters (status/staff/date/search).
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import create_app  # noqa: E402

TODAY = date.today().isoformat()
LEGACY_DAY = date.today() - timedelta(days=400)
LEGACY_ISO = LEGACY_DAY.isoformat()
SID = "EMP-9901"


@pytest.fixture()
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "resign_reg.db"),
        "SECRET_KEY": "t",
        "GENERATED_DIR": str(tmp_path / "gen"),
        "GENERATED_BACKUP_DIR": "",
        "DRIVER_FILES_DIR": str(tmp_path / "drv"),
    })
    with app.app_context():
        from app.database import open_db
        db = open_db()
        db.execute(
            "INSERT INTO field_staff (staff_id, full_name, phone, username, password_hash, is_active) VALUES (?,?,?,?,?,1)",
            (SID, "Test Technician", "0501111111", "testtech1", "x"),
        )
        db.commit()
        db.close()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        yield c


def _sql(app, query, params=()):
    with app.app_context():
        from app.database import open_db
        db = open_db()
        rows = db.execute(query, params).fetchall()
        db.close()
        return rows


def _run(app, fn):
    with app.app_context():
        from app.database import open_db
        db = open_db()
        fn(db)
        db.commit()
        db.close()


def _edit_post(client, data):
    base = {"full_name": "Test Technician", "phone": "0501111111", "username": "testtech1", "password": ""}
    base.update(data)
    return client.post(f"/fleet/staff/{SID}/edit", data=base, follow_redirects=True)


def _seed_job(app, desc, bill=""):
    holder = {}
    with app.app_context():
        from app.database import open_db
        db = open_db()
        db.execute("INSERT OR IGNORE INTO vehicles (plate_no, vehicle_type) VALUES ('A-1111','Truck')")
        cur = db.execute(
            "INSERT INTO maintenance_jobs (vehicle_id, staff_id, amount, category, description, status, supplier_bill_no) "
            "VALUES ('A-1111', ?, 750, 'Tyre', ?, 'pending', ?)",
            (SID, desc, bill),
        )
        holder["id"] = cur.lastrowid
        db.commit()
        db.close()
    return holder["id"]


def test_resign_via_edit_form_sets_badge_and_locks_portal(client):
    app = client.application
    r = _edit_post(client, {"employment_status": "Resigned", "resign_date": LEGACY_ISO})
    assert r.status_code == 200
    row = _sql(app, "SELECT employment_status, is_active, resign_date FROM field_staff WHERE staff_id=?", (SID,))[0]
    assert row["employment_status"] == "Resigned"
    assert row["is_active"] == 0
    assert row["resign_date"] == LEGACY_ISO
    # Technician portal account locked (technician_login refuses non-Active)
    tech = _sql(app, "SELECT status FROM technicians WHERE technician_code=?", (SID,))[0]
    assert tech["status"] == "Inactive"
    # Profile shows RESIGNED badge with the date
    html = client.get(f"/fleet/staff/{SID}/profile").get_data(as_text=True)
    assert "Resigned" in html and LEGACY_ISO in html
    # Staff list chip
    html = client.get("/fleet/staff").get_data(as_text=True)
    assert "Resigned" in html


def test_reactivate_clears_resign_date(client):
    app = client.application
    _edit_post(client, {"employment_status": "Resigned", "resign_date": LEGACY_ISO})
    r = _edit_post(client, {"employment_status": "Active"})
    assert r.status_code == 200
    row = _sql(app, "SELECT employment_status, is_active, resign_date FROM field_staff WHERE staff_id=?", (SID,))[0]
    assert row["employment_status"] == "Active"
    assert row["is_active"] == 1
    assert row["resign_date"] is None
    tech = _sql(app, "SELECT status FROM technicians WHERE technician_code=?", (SID,))[0]
    assert tech["status"] == "Active"
    html = client.get(f"/fleet/staff/{SID}/profile").get_data(as_text=True)
    assert "Active" in html and "Resigned ·" not in html


def test_edit_form_has_status_select_and_profile_defaults_active(client):
    html = client.get(f"/fleet/staff/{SID}/edit").get_data(as_text=True)
    assert 'name="employment_status"' in html
    assert "Resigned (left the company)" in html
    assert 'name="resign_date"' in html
    html = client.get(f"/fleet/staff/{SID}/profile").get_data(as_text=True)
    assert "Active" in html  # untouched staff defaults to Active badge


def test_legacy_is_active_checkbox_still_works(client):
    # Stale form (only the old checkbox) — is_active checked must map to Active
    r = _edit_post(client, {"is_active": "1"})
    assert r.status_code == 200
    row = _sql(client.application, "SELECT employment_status, is_active FROM field_staff WHERE staff_id=?", (SID,))[0]
    assert row["is_active"] == 1
    assert row["employment_status"] == "Active"
    # unchecked -> Inactive (NOT Resigned)
    r = _edit_post(client, {})
    row = _sql(client.application, "SELECT employment_status, is_active FROM field_staff WHERE staff_id=?", (SID,))[0]
    assert row["is_active"] == 0
    assert row["employment_status"] == "Inactive"


def test_resigned_staff_cannot_receive_new_advances(client):
    app = client.application
    _edit_post(client, {"employment_status": "Resigned", "resign_date": TODAY})
    r = client.post(f"/fleet/staff/{SID}/profile", data={"amount": "250", "entry_date": TODAY}, follow_redirects=True)
    assert r.status_code == 200
    assert "new advances are disabled" in r.get_data(as_text=True)
    n = _sql(app, "SELECT COUNT(*) AS c FROM maintenance_staff_advances WHERE staff_code=?", (SID,))[0]["c"]
    assert n == 0


def test_approve_stamps_decided_at_and_register_lists_it(client):
    app = client.application
    job_id = _seed_job(app, "Approved tyre change AX-1")
    r = client.post(f"/fleet/jobs/{job_id}/approve", follow_redirects=True)
    assert r.status_code == 200
    row = _sql(app, "SELECT status, approved_at, decided_at FROM maintenance_jobs WHERE id=?", (job_id,))[0]
    assert row["status"] == "approved"
    assert str(row["approved_at"])[:10] == TODAY
    assert str(row["decided_at"])[:10] == TODAY
    # Register shows it with the decision date + staff link
    html = client.get("/fleet/approvals/register").get_data(as_text=True)
    assert "Approved tyre change AX-1" in html
    assert TODAY in html
    assert "approved" in html
    # Approvals page links to the register and shows the Decided column
    html = client.get("/fleet/approvals").get_data(as_text=True)
    assert "/fleet/approvals/register" in html
    assert "Decided</th>" in html


def test_reject_reason_and_register_filters_and_legacy_fallback(client):
    app = client.application
    job_ok = _seed_job(app, "Approved oil filter job")
    job_no = _seed_job(app, "Rejected brake job", bill="BILL-777")
    client.post(f"/fleet/jobs/{job_ok}/approve", follow_redirects=True)
    r = client.post(f"/fleet/jobs/{job_no}/reject", data={"admin_notes": "Wrong bill amount"}, follow_redirects=True)
    assert r.status_code == 200
    row = _sql(app, "SELECT status, decided_at, admin_notes FROM maintenance_jobs WHERE id=?", (job_no,))[0]
    assert row["status"] == "rejected"
    assert str(row["decided_at"])[:10] == TODAY
    assert row["admin_notes"] == "Wrong bill amount"

    # Legacy approved row: decided_at NULL -> register falls back to approved_at
    def _legacy(db):
        db.execute("INSERT OR IGNORE INTO vehicles (plate_no, vehicle_type) VALUES ('A-2222','Bus')")
        cur = db.execute(
            "INSERT INTO maintenance_jobs (vehicle_id, staff_id, amount, category, description, status, supplier_bill_no) "
            "VALUES ('A-2222', ?, 100, 'Electrical', 'Legacy approved job', 'approved', 'BILL-OLD')",
            (SID,),
        )
        db.execute(
            "UPDATE maintenance_jobs SET approved_at = ? WHERE id = ?",
            (f"{LEGACY_ISO}T09:30:00", cur.lastrowid),
        )
    _run(app, _legacy)

    html = client.get("/fleet/approvals/register").get_data(as_text=True)
    assert "Legacy approved job" in html
    assert LEGACY_ISO in html            # decision date falls back to approved_at
    assert "Wrong bill amount" in html   # rejection reason visible

    # status filter
    html = client.get("/fleet/approvals/register?status=rejected").get_data(as_text=True)
    assert "Rejected brake job" in html and "Wrong bill amount" in html
    assert "Approved oil filter job" not in html and "Legacy approved job" not in html
    # decision-date range filter (legacy only — today's rows outside the window)
    html = client.get(
        f"/fleet/approvals/register?date_from={(LEGACY_DAY - timedelta(days=1)).isoformat()}"
        f"&date_to={(LEGACY_DAY + timedelta(days=1)).isoformat()}"
    ).get_data(as_text=True)
    assert "Legacy approved job" in html
    assert "Approved oil filter job" not in html and "Rejected brake job" not in html
    # search filter
    html = client.get("/fleet/approvals/register?q=BILL-777").get_data(as_text=True)
    assert "Rejected brake job" in html and "Legacy approved job" not in html


def test_bulk_approve_stamps_decided_at(client):
    app = client.application
    job_id = _seed_job(app, "Bulk approved job BW-9")
    r = client.post("/fleet/jobs/approve-all", follow_redirects=True)
    assert r.status_code == 200
    row = _sql(app, "SELECT status, approved_at, decided_at FROM maintenance_jobs WHERE id=?", (job_id,))[0]
    assert row["status"] == "approved"
    assert str(row["decided_at"])[:10] == TODAY
