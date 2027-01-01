"""Stage 2 automated auth, CSRF, isolation, preferences, export, and index tests.

Uses mongomock strictly inside pytest so tests run fast and leave Atlas untouched.
Live MongoDB Atlas verification is run separately when .env is configured.
"""

from __future__ import annotations

import re

import mongomock
import pytest

from app import create_app
from models.db import COLLECTIONS


@pytest.fixture()
def app():
    client = mongomock.MongoClient()
    test_db = client["stylenest_test"]
    flask_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-not-for-prod",
            "TEST_DB": test_db,
        }
    )
    yield flask_app


@pytest.fixture()
def client(app):
    return app.test_client()


def get_csrf(client, path: str) -> str:
    resp = client.get(path)
    assert resp.status_code == 200, (path, resp.status_code)
    match = re.search(rb'name="csrf_token" value="([^"]+)"', resp.data)
    assert match, f"Missing CSRF token on {path}"
    return match.group(1).decode()


def register_user(client, email: str, password: str = "SafePass!123", name: str = "Aanya", city: str = "Pune"):
    token = get_csrf(client, "/register")
    return client.post(
        "/register",
        data={
            "csrf_token": token,
            "name": name,
            "email": email,
            "city": city,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )


def test_indexes_created_on_all_six_collections(app):
    assert app.test_client().get("/").status_code == 200
    db = app.config["TEST_DB"]
    for col in COLLECTIONS:
        names = set(db[col].index_information().keys())
        assert len(names) >= 2, f"Expected custom indexes on {col}, got {names}"
    assert "idx_users_email_unique" in db.users.index_information()
    assert "idx_wardrobe_user_created" in db.wardrobe_items.index_information()
    assert "idx_outfits_user_fav" in db.outfits.index_information()
    assert "idx_history_user_date" in db.history.index_information()
    assert "idx_planner_user_date" in db.planner.index_information()
    assert "idx_feedback_user_rating" in db.feedback.index_information()


def test_database_initialization_is_deferred_until_first_request(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr("models.db.init_db", lambda app: calls.append(app))
    client = mongomock.MongoClient()
    flask_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-deferred-db-init",
            "TEST_DB": client["stylenest_deferred_init_test"],
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        }
    )

    assert calls == []
    test_client = flask_app.test_client()
    assert test_client.get("/").status_code == 200
    assert calls == [flask_app]
    assert test_client.get("/").status_code == 200
    assert calls == [flask_app]


def test_protected_routes_redirect_when_logged_out(client):
    for path in ("/dashboard", "/profile", "/settings", "/wardrobe", "/upload", "/studio", "/planner", "/insights"):
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]


def test_csrf_protection_rejects_missing_token(client):
    resp = client.post(
        "/register",
        data={
            "name": "No Token",
            "email": "notoken@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert resp.status_code == 400


def test_register_profile_settings_export_logout_login_delete(app, client):
    db = app.config["TEST_DB"]
    email = "aanya@example.com"
    pw = "StrongPass!99"

    # Register
    resp = register_user(client, email=email, password=pw, name="Aanya", city="Bengaluru")
    assert resp.status_code == 200
    assert b"Aanya" in resp.data
    saved = db.users.find_one({"email": email})
    assert saved is not None
    assert saved["password_hash"] != pw

    # Duplicate email rejected after logout
    ltoken = get_csrf(client, "/dashboard")
    resp = client.post("/logout", data={"csrf_token": ltoken}, follow_redirects=True)
    assert resp.status_code == 200
    assert client.get("/dashboard").status_code == 302

    dup_resp = register_user(client, email=email, password=pw, name="Aanya Two")
    assert dup_resp.status_code == 200
    assert b"already exists" in dup_resp.data

    # Wrong password rejected
    lgtoken = get_csrf(client, "/login")
    bad = client.post("/login", data={"csrf_token": lgtoken, "email": email, "password": "wrong"})
    assert bad.status_code == 200
    assert b"Incorrect email or password" in bad.data

    # Valid login succeeds
    lgtoken = get_csrf(client, "/login")
    ok = client.post("/login", data={"csrf_token": lgtoken, "email": email, "password": pw}, follow_redirects=True)
    assert ok.status_code == 200
    assert b"Wardrobe snapshot" in ok.data

    # Profile preferences save
    ptoken = get_csrf(client, "/profile")
    presp = client.post(
        "/profile",
        data={
            "csrf_token": ptoken,
            "name": "Aanya Rao",
            "city": "Mumbai",
            "occasions": ["office", "festive"],
            "colours": ["Plum", "Coral"],
            "styles": ["minimal", "classic"],
            "notes": "Cotton preferred.",
        },
        follow_redirects=True,
    )
    assert presp.status_code == 200
    fresh = db.users.find_one({"email": email})
    assert fresh["name"] == "Aanya Rao"
    assert fresh["city"] == "Mumbai"
    assert fresh["style_preferences"]["occasions"] == ["office", "festive"]

    # Settings save & password change
    stoken = get_csrf(client, "/settings")
    sresp = client.post(
        "/settings",
        data={
            "csrf_token": stoken,
            "action": "preferences",
            "theme": "dark",
            "city": "Delhi",
            "temp_unit": "F",
        },
        follow_redirects=True,
    )
    assert sresp.status_code == 200
    fresh = db.users.find_one({"email": email})
    assert fresh["theme"] == "dark"
    assert fresh["temp_unit"] == "F"
    assert fresh["city"] == "Delhi"

    # Data export omits password_hash
    exp = client.get("/settings/export")
    assert exp.status_code == 200
    assert b"password_hash" not in exp.data
    assert b"Delhi" in exp.data

    # User data isolation check on export & delete
    other_id = db.users.insert_one({"email": "other@example.com", "password_hash": "x", "name": "Other"}).inserted_id
    db.wardrobe_items.insert_one({"user_id": other_id, "name": "Other Secret Coat"})
    db.wardrobe_items.insert_one({"user_id": saved["_id"], "name": "My Linen Shirt"})

    exp2 = client.get("/settings/export")
    assert b"My Linen Shirt" in exp2.data
    assert b"Other Secret Coat" not in exp2.data

    # Delete account deletes only current user's data
    dtoken = get_csrf(client, "/settings")
    dresp = client.post(
        "/settings/delete",
        data={"csrf_token": dtoken, "confirm_delete": "DELETE", "delete_password": pw},
        follow_redirects=True,
    )
    assert dresp.status_code == 200
    assert db.users.count_documents({"email": email}) == 0
    assert db.wardrobe_items.count_documents({"name": "My Linen Shirt"}) == 0
    assert db.wardrobe_items.count_documents({"name": "Other Secret Coat"}) == 1


def test_open_redirect_blocked_on_login(client):
    token = get_csrf(client, "/register")
    client.post(
        "/register",
        data={
            "csrf_token": token,
            "name": "Safe User",
            "email": "safe@example.com",
            "password": "SafePassword1",
            "confirm_password": "SafePassword1",
        },
        follow_redirects=True,
    )
    ltoken = get_csrf(client, "/dashboard")
    client.post("/logout", data={"csrf_token": ltoken}, follow_redirects=True)

    lgtoken = get_csrf(client, "/login?next=https://evil.example")
    resp = client.post(
        "/login",
        data={
            "csrf_token": lgtoken,
            "email": "safe@example.com",
            "password": "SafePassword1",
            "next": "https://evil.example",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/dashboard")
