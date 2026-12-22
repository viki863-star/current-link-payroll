"""Local E2E: customer list must not inline logo blobs (page opens fast).

- /customer/list renders `has_logo` flags + avatars via /customer/<id>/logo
- logo endpoint returns the stored image with a cache header
- customers without a logo keep the initials avatar; missing logo -> 404
"""
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import create_app  # noqa: E402

LOGO_BYTES = b"FAKE-PNG-LOGO-DATA-" * 5
LOGO_B64 = base64.b64encode(LOGO_BYTES).decode("utf-8")


@pytest.fixture()
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "cust_list.db"),
        "SECRET_KEY": "t",
        "GENERATED_DIR": str(tmp_path / "gen"),
        "GENERATED_BACKUP_DIR": "",
        "DRIVER_FILES_DIR": str(tmp_path / "drv"),
    })
    with app.app_context():
        from app.database import open_db
        import app.customer.routes as cr
        # fresh tmp DB per test -> reset the module-level ensure flag
        cr._customer_tables_ensured = False
        cr._ensure_tables()
        db = open_db()
        db.execute("INSERT INTO customers (customer_name, logo_data, logo_type) VALUES (?,?,?)",
                   ("Alpha Traders LLC", LOGO_B64, "image/png"))
        db.execute("INSERT INTO customers (customer_name) VALUES ('No Logo Services')")
        db.commit()
        db.close()
    with app.test_client() as c:
        with c.session_transaction() as s:
            s["role"] = "admin"
            s["admin_workspace"] = "universal"
        yield c


def test_list_has_no_inline_blobs_and_uses_endpoint(client):
    r = client.get("/customer/list")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "/customer/1/logo" in html          # avatar via endpoint
    assert "RkFLRVBOR0RBVEE" not in html       # base64 blob NOT embedded
    assert "data:image" not in html            # no data: URIs anymore
    assert "No Logo" in html                   # customer without logo still listed


def test_logo_endpoint_serves_image_with_cache(client):
    r = client.get("/customer/1/logo")
    assert r.status_code == 200
    assert r.data == LOGO_BYTES
    assert r.mimetype == "image/png"
    assert "max-age" in (r.headers.get("Cache-Control") or "")


def test_missing_logo_404(client):
    r = client.get("/customer/2/logo")
    assert r.status_code == 404
    r = client.get("/customer/999/logo")
    assert r.status_code == 404


def test_search_path_also_light(client):
    r = client.get("/customer/list?search=Alpha")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "/customer/1/logo" in html
    assert "RkFLRVBOR0RBVEE" not in html
