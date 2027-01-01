"""Stage 5 tests: Open-Meteo weather parser, rule-based recommendations, lock, feedback, save, wear."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import mongomock
import pytest
from bson import ObjectId

from app import create_app
from services.recommendation_service import recommend_outfits, score_colour_harmony, score_outfit
from services.weather_service import c_to_f, describe_wmo_code, get_current_weather


@pytest.fixture()
def app(tmp_path):
    client = mongomock.MongoClient()
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-stage5-secret",
            "TEST_DB": client["stylenest_stage5_test"],
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        }
    )


@pytest.fixture()
def client(app):
    return app.test_client()


def get_csrf(client, path: str) -> str:
    r = client.get(path)
    assert r.status_code == 200
    m = re.search(rb'name="csrf_token" value="([^"]+)"', r.data)
    assert m
    return m.group(1).decode()


def seed_wardrobe(db, user_id):
    now = datetime.now(timezone.utc)
    docs = [
        {
            "_id": ObjectId(),
            "user_id": user_id,
            "name": "Ivory Oxford Shirt",
            "category": "shirt",
            "color_name": "Ivory",
            "color_hex": "#F4ECE1",
            "seasons": ["all-season"],
            "occasions": ["office", "casual"],
            "warmth_level": 2,
            "formality": 4,
            "water_resistant": False,
            "status": "clean",
            "wear_count": 0,
            "last_worn_at": None,
            "created_at": now,
        },
        {
            "_id": ObjectId(),
            "user_id": user_id,
            "name": "Navy Chinos",
            "category": "trousers",
            "color_name": "Navy",
            "color_hex": "#243456",
            "seasons": ["all-season"],
            "occasions": ["office", "casual"],
            "warmth_level": 2,
            "formality": 4,
            "water_resistant": False,
            "status": "clean",
            "wear_count": 1,
            "last_worn_at": now - timedelta(days=12),
            "created_at": now,
        },
        {
            "_id": ObjectId(),
            "user_id": user_id,
            "name": "Dirty Gym Tee",
            "category": "t-shirt",
            "color_name": "Red",
            "color_hex": "#C93A2E",
            "seasons": ["summer"],
            "occasions": ["gym"],
            "warmth_level": 1,
            "formality": 1,
            "water_resistant": False,
            "status": "laundry",
            "wear_count": 5,
            "last_worn_at": now - timedelta(days=1),
            "created_at": now,
        },
        {
            "_id": ObjectId(),
            "user_id": user_id,
            "name": "Rain Shell Jacket",
            "category": "jacket",
            "color_name": "Charcoal",
            "color_hex": "#3B3740",
            "seasons": ["monsoon", "winter"],
            "occasions": ["office", "travel", "casual"],
            "warmth_level": 3,
            "formality": 3,
            "water_resistant": True,
            "status": "clean",
            "wear_count": 0,
            "last_worn_at": None,
            "created_at": now,
        },
    ]
    db.wardrobe_items.insert_many(docs)
    return docs


def test_weather_helpers_and_empty_city_fallback():
    assert describe_wmo_code(0) == ("Clear sky", "clear")
    assert describe_wmo_code(63)[1] == "rain"
    assert c_to_f(0) == 32.0
    res = get_current_weather("")
    assert res["available"] is False


def test_colour_harmony_and_laundry_exclusion(app):
    db = app.config["TEST_DB"]
    uid = ObjectId()
    docs = seed_wardrobe(db, uid)
    weather = {"available": True, "temp_c": 18.0, "is_rainy": True, "wind_kmh": 14.0}

    pts, why = score_colour_harmony([docs[0], docs[1]])
    assert pts >= 22 and why

    recs = recommend_outfits(docs, occasion="office", weather=weather, limit=5)
    assert len(recs) >= 1
    # Laundry item must NEVER be recommended
    for rec in recs:
        assert str(docs[2]["_id"]) not in rec["item_ids"]
        assert len(rec["reasons"]) >= 3


def test_lock_item_and_feedback_adjusts_scores(app):
    db = app.config["TEST_DB"]
    uid = ObjectId()
    docs = seed_wardrobe(db, uid)

    locked_id = str(docs[3]["_id"])
    recs = recommend_outfits(docs, occasion="office", locked_item_id=locked_id, limit=5)
    assert len(recs) >= 1
    assert all(locked_id in r["item_ids"] for r in recs)

    base = score_outfit([docs[0], docs[1]], occasion="office")["score"]
    liked = score_outfit(
        [docs[0], docs[1]],
        occasion="office",
        feedback_docs=[{"item_ids": [str(docs[0]["_id"]), str(docs[1]["_id"])], "occasion": "office", "rating": 1}],
    )["score"]
    disliked = score_outfit(
        [docs[0], docs[1]],
        occasion="office",
        feedback_docs=[{"item_ids": [str(docs[0]["_id"]), str(docs[1]["_id"])], "occasion": "office", "rating": -1}],
    )["score"]
    assert liked > base > disliked


def test_studio_feedback_save_and_mark_worn_routes(app, client, monkeypatch):
    # Avoid real outbound network inside unit test
    monkeypatch.setattr(
        "routes.outfits.get_current_weather",
        lambda city, unit="C": {"available": True, "city": "Bengaluru", "temp": 22, "temp_c": 22, "unit": unit, "condition": "Partly cloudy", "is_rainy": False, "wind_kmh": 10},
    )
    monkeypatch.setattr(
        "routes.dashboard.get_current_weather",
        lambda city, unit="C": {"available": True, "city": "Bengaluru", "temp": 22, "temp_c": 22, "unit": unit, "condition": "Partly cloudy", "is_rainy": False, "wind_kmh": 10},
    )

    tok = get_csrf(client, "/register")
    client.post(
        "/register",
        data={
            "csrf_token": tok,
            "name": "Studio User",
            "email": "studio@example.com",
            "city": "Bengaluru",
            "password": "SafePassword!123",
            "confirm_password": "SafePassword!123",
        },
        follow_redirects=True,
    )
    db = app.config["TEST_DB"]
    user = db.users.find_one({"email": "studio@example.com"})
    docs = seed_wardrobe(db, user["_id"])

    page = client.get("/studio?occasion=office")
    assert page.status_code == 200
    assert b"Why this outfit" in page.data
    assert b"Dirty Gym Tee" not in page.data

    st_tok = get_csrf(client, "/studio")
    ids = [str(docs[0]["_id"]), str(docs[1]["_id"])]

    # Feedback
    fb = client.post(
        "/studio/feedback",
        json={"item_ids": ids, "rating": 1, "occasion": "office"},
        headers={"X-CSRFToken": st_tok},
    )
    assert fb.status_code == 200 and fb.get_json()["ok"] is True
    assert db.feedback.count_documents({"user_id": user["_id"]}) == 1

    # Save outfit
    sv = client.post(
        "/studio/save",
        json={"item_ids": ids, "occasion": "office", "name": "Mon Office Look", "lookbook_name": "Workwear"},
        headers={"X-CSRFToken": st_tok},
    )
    assert sv.status_code == 201 and sv.get_json()["ok"] is True
    assert db.outfits.count_documents({"user_id": user["_id"], "lookbook_name": "Workwear"}) == 1

    # Mark as worn updates history + wear_count
    wr = client.post(
        "/studio/wear",
        data={"csrf_token": st_tok, "occasion": "office", "item_ids": ",".join(ids)},
        follow_redirects=True,
    )
    assert wr.status_code == 200
    assert db.history.count_documents({"user_id": user["_id"]}) == 1
    fresh = db.wardrobe_items.find_one({"_id": docs[0]["_id"]})
    assert fresh["wear_count"] == 1
