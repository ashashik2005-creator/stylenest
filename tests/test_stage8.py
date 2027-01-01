"""Stage 8 tests: demo-data script end-to-end and final security/config checks."""

from __future__ import annotations

from pathlib import Path

import mongomock

from models.db import delete_user_account
from scripts.seed_demo import DEMO_TAG, seed_demo
from services.stylist_chat_service import _extract_city_from_weather_query


def test_seed_demo_creates_and_cleans_up_presentation_data(tmp_path):
    db = mongomock.MongoClient().stylenest_stage8
    upload_dir = tmp_path / "uploads"

    seed_demo(db, upload_dir, email="demo@stylenest.local", password="DemoUser!23")

    user = db.users.find_one({"email": "demo@stylenest.local"})
    assert user is not None
    assert user.get("is_demo") is True
    assert db.wardrobe_items.count_documents({"user_id": user["_id"]}) == 12
    assert db.wardrobe_items.count_documents({"user_id": user["_id"], "notes": DEMO_TAG}) == 12
    assert db.outfits.count_documents({"user_id": user["_id"]}) == 3
    assert db.history.count_documents({"user_id": user["_id"]}) == 8
    assert db.planner.count_documents({"user_id": user["_id"]}) == 3
    assert db.feedback.count_documents({"user_id": user["_id"]}) == 2

    # 12 display + 12 thumb JPEGs generated inside upload_dir
    files = list(upload_dir.glob("*.jpg"))
    assert len(files) == 24

    # Reset deletes all Mongo records and uploaded files
    delete_user_account(db, user["_id"], str(upload_dir))
    assert db.users.count_documents({}) == 0
    assert db.wardrobe_items.count_documents({}) == 0
    assert db.outfits.count_documents({}) == 0
    assert db.history.count_documents({}) == 0
    assert db.planner.count_documents({}) == 0
    assert db.feedback.count_documents({}) == 0
    assert list(upload_dir.glob("*.jpg")) == []


def test_gitignore_protects_secrets_datasets_and_uploads():
    gitignore = Path(__file__).resolve().parent.parent / ".gitignore"
    text = gitignore.read_text(encoding="utf-8")
    for pattern in (".env", "uploads/", "datasets/", "models/*.keras"):
        assert pattern in text


def test_weather_city_extraction_rejects_generic_weather_questions():
    assert _extract_city_from_weather_query("How is the weather?") is None
    assert _extract_city_from_weather_query("What's the weather today") is None
    assert _extract_city_from_weather_query("weather in Delhi") == "Delhi"
    assert _extract_city_from_weather_query("London weather") == "London"
