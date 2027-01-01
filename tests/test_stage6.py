"""Stage 6 tests: insights analytics, planner calendar CRUD, wear logging, and history deletion."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import patch

import mongomock
import pytest
from PIL import Image

from app import create_app
from services.insights_service import (
    build_insights_summary,
    compute_unworn_alerts,
    compute_wear_streak,
)


def _png_bytes(colour=(35, 55, 110)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 64), colour).save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


@pytest.fixture()
def app(tmp_path):
    test_db = mongomock.MongoClient().stylenest_test
    return create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "TEST_DB": test_db,
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        }
    )


@pytest.fixture()
def client(app):
    return app.test_client()


def _register_and_upload(client, email="stage6@example.com"):
    client.post(
        "/register",
        data={
            "name": "Maya Rao",
            "email": email,
            "password": "Password123!",
            "confirm_password": "Password123!",
            "city": "",
            "temp_unit": "C",
        },
        follow_redirects=True,
    )
    resp = client.post(
        "/upload/api",
        data={
            "name": "Navy Oxford Shirt",
            "category": "shirt",
            "color_name": "Navy",
            "color_hex": "#243456",
            "seasons": ["all-season"],
            "occasions": ["office", "casual"],
            "image": (BytesIO(_png_bytes()), "shirt.png"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    data = resp.get_json()
    return data.get("id") or data["item"]["id"]


def test_insights_streak_and_unworn_math():
    today = date(2026, 12, 31)
    history = [
        {"worn_date": "2026-12-31"},
        {"worn_date": "2026-12-30"},
        {"worn_date": "2026-12-29"},
        {"worn_date": "2026-12-20"},
        {"worn_date": "2026-12-19"},
    ]
    streak = compute_wear_streak(history, today=today)
    assert streak["current"] == 3
    assert streak["longest"] == 3
    assert streak["unique_days"] == 5

    items = [
        {
            "_id": "a",
            "name": "Fresh Tee",
            "category": "t-shirt",
            "color_name": "Ivory",
            "color_hex": "#F4ECE1",
            "wear_count": 4,
            "last_worn_at": datetime(2026, 12, 30, tzinfo=timezone.utc),
            "created_at": datetime(2026, 10, 1, tzinfo=timezone.utc),
        },
        {
            "_id": "b",
            "name": "Old Blazer",
            "category": "jacket",
            "color_name": "Black",
            "color_hex": "#1E1A24",
            "wear_count": 1,
            "last_worn_at": datetime(2026, 10, 1, tzinfo=timezone.utc),
            "created_at": datetime(2026, 9, 1, tzinfo=timezone.utc),
        },
        {
            "_id": "c",
            "name": "Never Worn Cap",
            "category": "accessory",
            "color_name": "Coral",
            "color_hex": "#FF6B5E",
            "wear_count": 0,
            "last_worn_at": None,
            "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
        },
    ]
    alerts = compute_unworn_alerts(items, stale_days=45, today=today)
    names = [a["item"]["name"] for a in alerts]
    assert names == ["Old Blazer", "Never Worn Cap"]

    summary = build_insights_summary(items, history, saved_outfits_count=2, planned_count=1, today=today)
    assert summary["total_items"] == 3
    assert summary["worn_items_count"] == 2
    assert summary["utilization_pct"] == 67
    assert len(summary["monthly"]) == 6
    assert summary["monthly"][-1]["count"] == 5


def test_planner_schedule_mark_worn_and_history_delete(app, client):
    item_id = _register_and_upload(client)
    today_str = datetime.now(timezone.utc).date().isoformat()

    with patch("routes.planner.get_multi_day_forecast", return_value={"available": False, "days": []}):
        res = client.get("/planner")
        assert res.status_code == 200
        assert b"Plan your" in res.data

        # Reject invalid date
        bad = client.post("/planner/schedule", json={"date": "not-a-date", "item_ids": [item_id]})
        assert bad.status_code == 400

        # Schedule valid look
        sched = client.post(
            "/planner/schedule",
            json={
                "date": today_str,
                "title": "Demo Day Look",
                "occasion": "office",
                "item_ids": [item_id],
                "notes": "Bring blazer",
            },
        )
        assert sched.status_code == 201
        entry_id = sched.get_json()["id"]

        # Calendar page renders scheduled title
        cal = client.get("/planner")
        assert cal.status_code == 200
        assert b"Demo Day Look" in cal.data

        # Mark planned look as worn -> logs history & increments wear_count
        worn = client.post(f"/planner/{entry_id}/wear", json={})
        assert worn.status_code == 200
        assert worn.get_json()["ok"] is True

        # Idempotent second call does not double-increment
        worn2 = client.post(f"/planner/{entry_id}/wear", json={})
        assert worn2.status_code == 200
        assert worn2.get_json().get("already_worn") is True

    db = app.config["TEST_DB"]
    item = db.wardrobe_items.find_one({"name": "Navy Oxford Shirt"})
    assert item["wear_count"] == 1
    hist = list(db.history.find({}))
    assert len(hist) == 1
    hist_id = str(hist[0]["_id"])

    # Insights & History pages and JSON endpoint return real data
    ins = client.get("/insights")
    assert ins.status_code == 200
    assert b"Wear activity" in ins.data
    assert b"Navy Oxford Shirt" in ins.data

    hredir = client.get("/history", follow_redirects=False)
    assert hredir.status_code == 302
    assert "tab=history" in hredir.headers["Location"]

    jdata = client.get("/insights/data")
    assert jdata.status_code == 200
    payload = jdata.get_json()
    assert payload["total_wear_logs"] == 1
    assert payload["streak"]["current"] == 1

    # Delete history entry -> decrements wear_count cleanly back to 0
    hdel = client.post(f"/history/{hist_id}/delete", json={})
    assert hdel.status_code == 200
    assert db.history.count_documents({}) == 0
    assert db.wardrobe_items.find_one({"name": "Navy Oxford Shirt"})["wear_count"] == 0

    # Delete planner entry
    pdel = client.post(f"/planner/{entry_id}/delete", json={})
    assert pdel.status_code == 200
    assert db.planner.count_documents({}) == 0


def test_planner_and_history_user_isolation(app, client):
    item_a = _register_and_upload(client, email="alice@example.com")
    tomorrow = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
    sched = client.post(
        "/planner/schedule",
        json={"date": tomorrow, "title": "Alice Look", "occasion": "casual", "item_ids": [item_a]},
    )
    entry_a = sched.get_json()["id"]
    client.post(f"/planner/{entry_a}/wear", json={})
    hist_a = str(app.config["TEST_DB"].history.find_one({})["_id"])

    # Register user B
    client.post("/logout")
    client.post(
        "/register",
        data={
            "name": "Bob",
            "email": "bob@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )

    assert client.post(f"/planner/{entry_a}/delete", json={}).status_code == 404
    assert client.post(f"/planner/{entry_a}/wear", json={}).status_code == 404
    assert client.post(f"/history/{hist_a}/delete", json={}).status_code == 404
    assert client.get("/insights/data").get_json()["total_wear_logs"] == 0
