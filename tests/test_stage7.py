"""Stage 7 tests: lookbooks, favourites, shareable collage PNG, packing list, gaps, CPW & sustainability."""

from __future__ import annotations

from datetime import date, datetime, timezone
from io import BytesIO
from unittest.mock import patch

import mongomock
import pytest
from PIL import Image

from app import create_app
from services.extras_service import (
    analyze_wardrobe_gaps,
    build_trip_packing_list,
    compute_cost_per_wear_summary,
    compute_sustainability_score,
)


def _png_bytes(colour=(24, 90, 175)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (96, 120), colour).save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


@pytest.fixture()
def app(tmp_path):
    test_db = mongomock.MongoClient().stylenest_stage7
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


def _register_and_seed(client, email="stage7@example.com"):
    client.post(
        "/register",
        data={
            "name": "Aarav Mehta",
            "email": email,
            "password": "Password123!",
            "confirm_password": "Password123!",
            "city": "Bengaluru",
            "temp_unit": "C",
        },
        follow_redirects=True,
    )
    items = []
    for name, cat, price, occs in [
        ("White Linen Shirt", "shirt", "1800", ["office", "casual", "travel"]),
        ("Charcoal Chinos", "trousers", "2200", ["office", "travel"]),
        ("White Sneakers", "footwear", "3500", ["casual", "travel"]),
    ]:
        resp = client.post(
            "/upload/api",
            data={
                "name": name,
                "category": cat,
                "color_name": "Navy",
                "color_hex": "#243456",
                "price": price,
                "seasons": ["all-season"],
                "occasions": occs,
                "image": (BytesIO(_png_bytes()), f"{cat}.png"),
            },
            content_type="multipart/form-data",
        )
        assert resp.status_code == 201
        items.append(resp.get_json()["id"])
    return items


def test_extras_gap_cpw_sustainability_and_packing():
    today = date(2026, 12, 31)
    items = [
        {
            "_id": "1",
            "name": "White Shirt",
            "category": "shirt",
            "status": "clean",
            "warmth_level": 1,
            "formality": 3,
            "price": 1000,
            "wear_count": 10,
            "occasions": ["office", "travel"],
            "seasons": ["all-season"],
            "last_worn_at": datetime(2026, 12, 28, tzinfo=timezone.utc),
            "created_at": datetime(2026, 8, 1, tzinfo=timezone.utc),
        },
        {
            "_id": "2",
            "name": "Casual Sneaker",
            "category": "footwear",
            "status": "clean",
            "warmth_level": 2,
            "formality": 1,
            "price": 2000,
            "wear_count": 0,
            "occasions": ["casual"],
            "seasons": ["summer"],
            "last_worn_at": None,
            "created_at": datetime(2026, 9, 1, tzinfo=timezone.utc),
        },
    ]

    gaps = analyze_wardrobe_gaps(items)
    titles = [g["title"] for g in gaps]
    assert "No formal footwear" in titles
    assert "Missing cool-weather layer" in titles

    cpw = compute_cost_per_wear_summary(items)
    assert cpw["priced_count"] == 2
    assert cpw["total_value"] == 3000.0
    assert cpw["avg_cost_per_wear"] == 100.0
    assert cpw["best_value"][0]["item"]["name"] == "White Shirt"

    sust = compute_sustainability_score(items, stale_days=45, today=today)
    assert 0 <= sust["score"] <= 100
    assert len(sust["donate_suggestions"]) == 1
    assert sust["donate_suggestions"][0]["item"]["name"] == "Casual Sneaker"

    forecast = {
        "available": True,
        "city": "London",
        "country": "UK",
        "unit": "C",
        "days": [
            {"date": "2027-01-02", "high_c": 10.0, "low_c": 4.0, "high": 10.0, "low": 4.0, "rain_probability": 70, "is_rainy": True, "condition": "Rain"}
        ],
    }
    pack = build_trip_packing_list(items, forecast, days=4, occasion="travel")
    assert pack["has_rain"] is True
    assert pack["is_cool"] is True
    assert pack["total_picked"] == 2


def test_lookbooks_share_png_packing_and_closet_health_routes(app, client):
    ids = _register_and_seed(client)

    with patch("routes.outfits.get_current_weather", return_value={"available": False}):
        save_res = client.post(
            "/studio/save",
            json={
                "item_ids": ids,
                "name": "Office Capsule One",
                "lookbook_name": "Work Week",
                "occasion": "office",
                "is_favourite": True,
            },
        )
    assert save_res.status_code == 201
    outfit_id = save_res.get_json()["id"]

    # Lookbooks page filters
    lb_all = client.get("/lookbooks")
    assert lb_all.status_code == 200
    assert b"Office Capsule One" in lb_all.data
    assert b"Work Week" in lb_all.data

    lb_fav = client.get("/lookbooks?fav=1")
    assert lb_fav.status_code == 200
    assert b"Office Capsule One" in lb_fav.data

    # Rename / move lookbook & toggle favourite
    ren = client.post(
        f"/lookbooks/{outfit_id}/rename",
        json={"name": "Client Pitch Look", "lookbook_name": "Keynote"},
    )
    assert ren.status_code == 200
    fav = client.post(f"/lookbooks/{outfit_id}/favourite", json={})
    assert fav.status_code == 200
    assert fav.get_json()["is_favourite"] is False

    # Shareable PNG collage is a real valid 1080x1350 PNG image
    png_res = client.get(f"/lookbooks/{outfit_id}/share.png")
    assert png_res.status_code == 200
    assert png_res.mimetype == "image/png"
    with Image.open(BytesIO(png_res.data)) as img:
        assert img.format == "PNG"
        assert img.size == (1080, 1350)

    # Trip packing list route
    mock_fc = {
        "available": True,
        "city": "Goa",
        "country": "India",
        "unit": "C",
        "days": [
            {"date": "2027-01-01", "high_c": 31.0, "low_c": 22.0, "high": 31.0, "low": 22.0, "rain_probability": 10, "is_rainy": False, "condition": "Clear"}
        ],
    }
    with patch("routes.extras.get_multi_day_forecast", return_value=mock_fc):
        pack_res = client.get("/packing?destination=Goa&days=3&occasion=travel")
    assert pack_res.status_code == 200
    assert b"Goa, India" in pack_res.data
    assert b"White Linen Shirt" in pack_res.data

    # Closet health page
    health = client.get("/closet-health")
    assert health.status_code == 200
    assert b"Sustainability score" in health.data
    assert b"Wardrobe gap analysis" in health.data
    assert b"Cost per wear" in health.data
    assert b"7500" in health.data  # 1800 + 2200 + 3500

    # Isolation check with user B
    client.post("/logout")
    client.post(
        "/register",
        data={
            "name": "Other User",
            "email": "other7@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert client.get(f"/lookbooks/{outfit_id}/share.png").status_code == 404
    assert client.post(f"/lookbooks/{outfit_id}/favourite", json={}).status_code == 404
    assert client.post(f"/lookbooks/{outfit_id}/delete", json={}).status_code == 404
