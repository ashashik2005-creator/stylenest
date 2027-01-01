"""Stage 3 tests: upload validation, protected media, CRUD, filters, laundry toggle, isolation."""

from __future__ import annotations

import io
import re

import mongomock
import pytest
from bson import ObjectId
from PIL import Image
from werkzeug.datastructures import FileStorage

from app import create_app
from services import image_service


def make_image_bytes(fmt: str = "PNG", size: tuple[int, int] = (240, 300), colour=(59, 31, 74)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, colour)
    img.save(buf, format=fmt)
    return buf.getvalue()


@pytest.fixture()
def app(tmp_path):
    client = mongomock.MongoClient()
    test_db = client["stylenest_wardrobe_test"]
    flask_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-wardrobe",
            "TEST_DB": test_db,
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
            "MAX_CONTENT_LENGTH": 2 * 1024 * 1024,
        }
    )
    yield flask_app


@pytest.fixture()
def client(app):
    return app.test_client()


def get_csrf(client, path: str) -> str:
    resp = client.get(path)
    assert resp.status_code == 200
    m = re.search(rb'name="csrf_token" value="([^"]+)"', resp.data)
    assert m
    return m.group(1).decode()


def register_and_login(client, email: str, name: str = "Tester"):
    token = get_csrf(client, "/register")
    resp = client.post(
        "/register",
        data={
            "csrf_token": token,
            "name": name,
            "email": email,
            "password": "SafePassword!123",
            "confirm_password": "SafePassword!123",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200


def test_upload_rejects_invalid_and_spoofed_files(client):
    register_and_login(client, "val@example.com")
    token = get_csrf(client, "/upload")

    # Wrong extension
    r1 = client.post(
        "/upload/api",
        data={
            "csrf_token": token,
            "image": (io.BytesIO(b"hello"), "notes.txt", "text/plain"),
            "category": "shirt",
        },
    )
    assert r1.status_code == 400
    assert r1.get_json()["ok"] is False

    # Fake PNG bytes
    r2 = client.post(
        "/upload/api",
        data={
            "csrf_token": token,
            "image": (io.BytesIO(b"not a real png"), "fake.png", "image/png"),
            "category": "shirt",
        },
    )
    assert r2.status_code == 400
    assert r2.get_json()["ok"] is False

    # Missing category
    r3 = client.post(
        "/upload/api",
        data={
            "csrf_token": token,
            "image": (io.BytesIO(make_image_bytes("JPEG")), "shirt.jpg", "image/jpeg"),
            "category": "",
        },
    )
    assert r3.status_code == 400


def test_uuid_photo_filename_uses_readable_name_fallback(client):
    register_and_login(client, "uuid-filename@example.com")
    token = get_csrf(client, "/upload")
    response = client.post(
        "/upload/api",
        data={
            "csrf_token": token,
            "image": (
                io.BytesIO(make_image_bytes("JPEG")),
                "00003aeb-ace5-43bf-9a0c-dc31a03e9cd2.jpg",
                "image/jpeg",
            ),
            "category": "jacket",
            "color_name": "Plum",
        },
    )

    assert response.status_code == 201
    assert response.get_json()["name"] == "New garment"


def test_private_blob_upload_roundtrip_and_cleanup(tmp_path, monkeypatch):
    stored: dict[str, bytes] = {}
    deleted: list[str] = []

    def fake_put(pathname, body, content_type):
        assert content_type == "image/jpeg"
        stored[pathname] = body
        return pathname

    monkeypatch.setattr(image_service, "put_private_blob", fake_put)
    monkeypatch.setattr(image_service, "get_private_blob", lambda pathname: stored[pathname])
    monkeypatch.setattr(image_service, "delete_private_blobs", deleted.extend)

    saved = image_service.validate_and_save_image(
        FileStorage(
            io.BytesIO(make_image_bytes("JPEG")),
            filename="garment.jpg",
            content_type="image/jpeg",
        ),
        str(tmp_path / "uploads"),
        use_blob_storage=True,
    )
    image_key = saved["image_file"].removeprefix("blob:")
    thumb_key = saved["thumb_file"].removeprefix("blob:")

    assert image_key in stored and thumb_key in stored
    cached = image_service.safe_resolve_upload(str(tmp_path / "uploads"), saved["image_file"])
    assert cached is not None
    assert cached.read_bytes() == stored[image_key]

    image_service.cleanup_local_upload_files(str(tmp_path / "uploads"), saved)
    assert not (tmp_path / "uploads" / saved["local_image_file"]).exists()
    image_service.delete_item_files(str(tmp_path / "uploads"), saved)
    assert set(deleted) == {image_key, thumb_key}
    assert not cached.exists()


def test_private_blob_media_remains_scoped_to_its_owner(app, client, monkeypatch):
    register_and_login(client, "blob-owner@example.com")
    db = app.config["TEST_DB"]
    owner = db.users.find_one({"email": "blob-owner@example.com"})
    image_id = ObjectId()
    image_key = "a" * 32
    db.wardrobe_items.insert_one(
        {
            "_id": image_id,
            "user_id": owner["_id"],
            "image_file": f"blob:wardrobe/{image_key}.jpg",
            "thumb_file": f"blob:wardrobe/{image_key}_thumb.jpg",
        }
    )
    monkeypatch.setattr(image_service, "get_private_blob", lambda _pathname: make_image_bytes("JPEG"))

    owned_response = client.get(f"/media/{image_id}/thumb")
    assert owned_response.status_code == 200
    assert owned_response.mimetype == "image/jpeg"
    assert owned_response.data.startswith(b"\xff\xd8")

    other_client = app.test_client()
    register_and_login(other_client, "blob-other@example.com")
    assert other_client.get(f"/media/{image_id}/thumb").status_code == 404


def test_vercel_configuration_enforces_production_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("SECRET_KEY", "deployment-test-secret")
    monkeypatch.setenv("MAX_CONTENT_LENGTH_MB", "8")
    app = create_app({"TESTING": True, "UPLOAD_FOLDER": str(tmp_path / "uploads")})

    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert app.config["MAX_CONTENT_LENGTH"] == 4 * 1024 * 1024
    assert app.config["USE_BLOB_STORAGE"] is True


def test_vercel_requires_a_stable_secret_key(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("SECRET_KEY", raising=False)

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app()


def test_full_wardrobe_crud_filters_laundry_and_media_isolation(app, client):
    register_and_login(client, "alice@example.com", name="Alice")
    token = get_csrf(client, "/upload")

    # Upload 2 real images (JPG + PNG)
    up1 = client.post(
        "/upload/api",
        data={
            "csrf_token": token,
            "image": (io.BytesIO(make_image_bytes("JPEG", colour=(59, 31, 74))), "plum_blazer.jpg", "image/jpeg"),
            "name": "Plum Blazer",
            "category": "jacket",
            "color_name": "Plum",
            "occasions": "office",
            "seasons": "winter",
            "price": "2500",
        },
    )
    assert up1.status_code == 201
    item1_id = up1.get_json()["id"]

    up2 = client.post(
        "/upload/api",
        data={
            "csrf_token": token,
            "image": (io.BytesIO(make_image_bytes("PNG", colour=(127, 168, 138))), "sage_tee.png", "image/png"),
            "name": "Sage Cotton Tee",
            "category": "t-shirt",
            "color_name": "Sage",
            "occasions": "casual",
            "seasons": "summer",
        },
    )
    assert up2.status_code == 201
    item2_id = up2.get_json()["id"]

    # Protected media serves real JPEG bytes with nosniff
    media = client.get(f"/media/{item1_id}/thumb")
    assert media.status_code == 200
    assert media.mimetype == "image/jpeg"
    assert media.headers["X-Content-Type-Options"] == "nosniff"

    # Wardrobe grid + search + filters
    w_all = client.get("/wardrobe")
    assert b"Plum Blazer" in w_all.data and b"Sage Cotton Tee" in w_all.data

    w_search = client.get("/wardrobe?q=Blazer")
    assert b"Plum Blazer" in w_search.data and b"Sage Cotton Tee" not in w_search.data

    w_cat = client.get("/wardrobe?category=t-shirt&colour=Sage")
    assert b"Sage Cotton Tee" in w_cat.data and b"Plum Blazer" not in w_cat.data

    # Laundry status toggle
    ltoken = get_csrf(client, f"/wardrobe/{item1_id}")
    st = client.post(f"/wardrobe/{item1_id}/status", data={"csrf_token": ltoken, "status": "laundry"}, follow_redirects=True)
    assert st.status_code == 200
    assert b"In laundry" in st.data
    w_laundry = client.get("/wardrobe?status=laundry")
    assert b"Plum Blazer" in w_laundry.data and b"Sage Cotton Tee" not in w_laundry.data

    # Edit garment
    etoken = get_csrf(client, f"/wardrobe/{item2_id}/edit")
    ed = client.post(
        f"/wardrobe/{item2_id}/edit",
        data={
            "csrf_token": etoken,
            "name": "Sage Relaxed Tee",
            "category": "t-shirt",
            "color_name": "Sage",
            "status": "clean",
            "warmth_level": "1",
            "formality": "1",
            "seasons": ["summer"],
            "occasions": ["casual", "college"],
        },
        follow_redirects=True,
    )
    assert ed.status_code == 200
    assert b"Sage Relaxed Tee" in ed.data

    # Cross-user isolation: log out, register Bob, confirm Bob cannot access Alice's item or photo
    out_tok = get_csrf(client, "/dashboard")
    client.post("/logout", data={"csrf_token": out_tok})
    register_and_login(client, "bob@example.com", name="Bob")

    assert client.get(f"/wardrobe/{item1_id}").status_code == 404
    assert client.get(f"/media/{item1_id}").status_code == 404
    assert client.get(f"/media/{item1_id}/thumb").status_code == 404
    bob_w = client.get("/wardrobe")
    assert b"Plum Blazer" not in bob_w.data

    # Bob cannot delete Alice's item
    bob_tok = get_csrf(client, "/wardrobe")
    assert client.post(f"/wardrobe/{item1_id}/delete", data={"csrf_token": bob_tok}).status_code == 404

    # Alice logs back in and deletes item1 cleanly
    out_tok2 = get_csrf(client, "/dashboard")
    client.post("/logout", data={"csrf_token": out_tok2})
    lg_tok = get_csrf(client, "/login")
    client.post("/login", data={"csrf_token": lg_tok, "email": "alice@example.com", "password": "SafePassword!123"})
    del_tok = get_csrf(client, f"/wardrobe/{item1_id}")
    del_resp = client.post(f"/wardrobe/{item1_id}/delete", data={"csrf_token": del_tok}, follow_redirects=True)
    assert del_resp.status_code == 200
    assert client.get(f"/media/{item1_id}").status_code == 404
