"""File-serving routes must not escape the generated-files root.

Before the fix, ``/public/<path>`` checked ``filename.startswith("staff_advances/")``
and then handed the result straight to ``Path(GENERATED_DIR) / filename``.
Because Werkzeug does not decode ``%2e%2e`` for us, a request for

    /public/staff_advances/../../.env

passed the prefix check and resolved two levels above GENERATED_DIR, serving
the deployment's secrets with no login at all. These tests pin the behaviour:
traversal is rejected, and the legitimate PDF links still work.
"""
import os
from pathlib import Path

from app.routes import _safe_generated_path

SECRET_MARKER = "TOP_SECRET_MARKER_do_not_serve"


def admin_session(client):
    with client.session_transaction() as session:
        session["role"] = "admin"
        session["display_name"] = "Admin"


def _write_secret_next_to_generated_dir(app) -> Path:
    """Place a file exactly where ``staff_advances/../../.env`` resolves to."""
    generated = Path(app.config["GENERATED_DIR"]).resolve()
    secret = generated.parent / ".env"
    secret.write_text(f"MAIL_PASSWORD={SECRET_MARKER}\n", encoding="utf-8")
    return secret


def _assert_not_served(response):
    assert SECRET_MARKER.encode() not in response.data, (
        "traversal succeeded: the secret file was served"
    )


# ---------------------------------------------------------------------------
# Unit level — the guard itself
# ---------------------------------------------------------------------------


def test_safe_path_allows_a_normal_relative_file(app):
    with app.app_context():
        resolved = _safe_generated_path("staff_advances/advance_1.pdf")
    assert resolved is not None
    assert resolved == Path(app.config["GENERATED_DIR"]).resolve() / "staff_advances/advance_1.pdf"


def test_safe_path_rejects_dotdot(app):
    with app.app_context():
        for evil in (
            "staff_advances/../../.env",
            "../.env",
            "../../etc/passwd",
            "drivers/DRV-1/../../../secrets.txt",
            "staff_jobs/foo/../../../../root/.ssh/id_rsa",
        ):
            assert _safe_generated_path(evil) is None, f"allowed: {evil}"


def test_safe_path_rejects_absolute_paths(app):
    """A path that is absolute *on this platform* must be rejected.

    Absolute paths look different per OS, and a Windows drive path is just an
    odd relative filename on POSIX - it would correctly resolve inside the
    root. Asserting otherwise makes the test fail on Linux CI for the wrong
    reason, so test the native form only.
    """
    if os.name == "nt":
        evils = [r"C:\Windows\System32\config\SAM", r"\\server\share\secret.txt"]
    else:
        evils = ["/etc/passwd", "/root/.ssh/id_rsa"]
    with app.app_context():
        for evil in evils:
            assert _safe_generated_path(evil) is None, f"allowed: {evil}"


def test_safe_path_rejects_when_generated_dir_is_absent(app, monkeypatch):
    with app.app_context():
        monkeypatch.setitem(app.config, "GENERATED_DIR", "")
        assert _safe_generated_path("staff_advances/x.pdf") is None


# ---------------------------------------------------------------------------
# HTTP level — /public (the unauthenticated one)
# ---------------------------------------------------------------------------


def test_public_route_requires_login(app, client):
    _write_secret_next_to_generated_dir(app)

    response = client.get("/public/staff_advances/../../.env")

    assert response.status_code in (302, 401, 403)
    _assert_not_served(response)


def test_public_route_blocks_traversal_even_when_logged_in(app, client):
    admin_session(client)
    _write_secret_next_to_generated_dir(app)

    response = client.get("/public/staff_advances/../../.env")

    assert response.status_code == 404
    _assert_not_served(response)


def test_public_route_blocks_percent_encoded_traversal(app, client):
    admin_session(client)
    _write_secret_next_to_generated_dir(app)

    # %2e%2e is NOT decoded by Werkzeug, so it reaches the route intact and
    # would previously have sailed past a startswith() check.
    response = client.get("/public/staff_advances/%2e%2e/%2e%2e/.env")

    assert response.status_code == 404
    _assert_not_served(response)


def test_public_route_still_serves_a_real_staff_pdf(app, client):
    admin_session(client)
    generated = Path(app.config["GENERATED_DIR"]).resolve()
    folder = generated / "staff_advances"
    folder.mkdir(parents=True, exist_ok=True)
    pdf = folder / "staff_advances_DRV-1_2026-12.pdf"
    pdf.write_bytes(b"%PDF-1.4 legit staff advance sheet")

    response = client.get("/public/staff_advances/staff_advances_DRV-1_2026-12.pdf")

    assert response.status_code == 200
    assert b"%PDF-1.4" in response.data


def test_public_route_ignores_other_folders(app, client):
    admin_session(client)
    generated = Path(app.config["GENERATED_DIR"]).resolve()
    (generated / "owner_fund").mkdir(parents=True, exist_ok=True)
    (generated / "owner_fund" / "kata.pdf").write_bytes(b"%PDF-1.4 owner money")

    response = client.get("/public/owner_fund/kata.pdf")

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# HTTP level — /generated (role-scoped)
# ---------------------------------------------------------------------------


def test_generated_route_blocks_traversal_for_admin(app, client):
    admin_session(client)
    _write_secret_next_to_generated_dir(app)

    response = client.get("/generated/staff_advances/../../.env")

    assert response.status_code in (302, 404)
    _assert_not_served(response)


def test_generated_route_requires_login(app, client):
    _write_secret_next_to_generated_dir(app)

    response = client.get("/generated/anything/report.pdf")

    assert response.status_code in (302, 401, 403)


def test_generated_route_still_serves_an_admin_file(app, client):
    admin_session(client)
    generated = Path(app.config["GENERATED_DIR"]).resolve()
    folder = generated / "owner_fund"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "kata.pdf").write_bytes(b"%PDF-1.4 statement")

    response = client.get("/generated/owner_fund/kata.pdf")

    assert response.status_code == 200
    assert b"%PDF-1.4" in response.data


def test_driver_cannot_read_another_drivers_folder(app, client):
    with client.session_transaction() as session:
        session["role"] = "driver"
        session["driver_id"] = "DRV-ALPHA"
        session["display_name"] = "Alpha"

    generated = Path(app.config["GENERATED_DIR"]).resolve()
    other = generated / "drivers" / "DRV-BRAVO"
    other.mkdir(parents=True, exist_ok=True)
    (other / "slip.pdf").write_bytes(b"%PDF-1.4 bravo salary slip")

    response = client.get("/generated/drivers/DRV-BRAVO/slip.pdf")

    assert response.status_code in (302, 404)
    assert b"%PDF-1.4" not in response.data
