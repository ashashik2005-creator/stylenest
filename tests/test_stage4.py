"""Stage 4 tests: OpenCV k-means dominant colour extraction & honest classifier fallback."""

from __future__ import annotations

import io
import re
from pathlib import Path

import mongomock
import pytest
from PIL import Image, ImageDraw

from app import create_app
from services.classifier_service import get_model_status, predict_category
from services.color_service import extract_dominant_colours


def make_garment_png(bg=(255, 255, 255), fg=(127, 168, 138), accent=None) -> bytes:
    img = Image.new("RGB", (240, 300), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([50, 45, 190, 255], fill=fg)
    if accent:
        d.rectangle([80, 175, 160, 240], fill=accent)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def app(tmp_path):
    client = mongomock.MongoClient()
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-stage4-secret",
            "TEST_DB": client["stylenest_stage4_test"],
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


def login_new_user(client, email="stage4@example.com"):
    tok = get_csrf(client, "/register")
    client.post(
        "/register",
        data={
            "csrf_token": tok,
            "name": "Colour QA",
            "email": email,
            "password": "SafePassword!123",
            "confirm_password": "SafePassword!123",
        },
        follow_redirects=True,
    )


def test_opencv_kmeans_masks_white_background_and_names_colour():
    sage_png = make_garment_png(bg=(255, 255, 255), fg=(127, 168, 138))
    res = extract_dominant_colours(sage_png, k=3)
    assert res["method"] == "opencv_kmeans"
    assert res["color_name"] == "Sage", f"Expected Sage, got {res}"

    plum_png = make_garment_png(bg=(248, 248, 246), fg=(59, 31, 74))
    res2 = extract_dominant_colours(plum_png, k=3)
    assert res2["color_name"] == "Plum", f"Expected Plum, got {res2}"

    navy_coral_png = make_garment_png(bg=(255, 255, 255), fg=(36, 52, 86), accent=(255, 107, 94))
    res3 = extract_dominant_colours(navy_coral_png, k=3)
    assert res3["color_name"] == "Navy", f"Expected Navy, got {res3}"
    assert any(s["name"] == "Coral" for s in res3["secondary_colors"]), res3


def test_classifier_never_fakes_predictions_without_trained_model(tmp_path):
    missing_model = tmp_path / "does_not_exist.keras"
    missing_classes = tmp_path / "missing_classes.json"

    status = get_model_status(model_path=missing_model, classes_path=missing_classes)
    assert status["available"] is False

    pred = predict_category(
        make_garment_png(),
        model_path=missing_model,
        classes_path=missing_classes,
    )
    assert pred["available"] is False
    assert pred["category"] is None
    assert pred["confidence"] is None
    assert "manually" in pred["message"].lower()


def test_analyze_endpoint_and_secondary_colour_persistence(client):
    login_new_user(client)
    tok = get_csrf(client, "/upload")

    # CSRF check
    no_csrf = client.post(
        "/upload/analyze",
        data={"image": (io.BytesIO(make_garment_png()), "shirt.png", "image/png")},
    )
    assert no_csrf.status_code == 400

    # Invalid file check
    bad = client.post(
        "/upload/analyze",
        data={"csrf_token": tok, "image": (io.BytesIO(b"junk"), "fake.png", "image/png")},
    )
    assert bad.status_code == 400

    # Real image analysis returns OpenCV colour + honest absent model
    png = make_garment_png(bg=(255, 255, 255), fg=(59, 31, 74), accent=(244, 183, 64))
    ok = client.post(
        "/upload/analyze",
        data={"csrf_token": tok, "image": (io.BytesIO(png), "blazer.png", "image/png")},
    )
    assert ok.status_code == 200
    body = ok.get_json()
    assert body["ok"] is True
    assert body["color"]["color_name"] == "Plum"
    assert body["classification"]["available"] is True
    assert body["classification"]["category"] in (
        "accessory", "dress", "footwear", "jacket", "jeans", "shirt", "t-shirt", "trousers"
    )

    # Save via /upload/api and verify secondary colours render on detail view
    up = client.post(
        "/upload/api",
        data={
            "csrf_token": tok,
            "image": (io.BytesIO(png), "blazer.png", "image/png"),
            "name": "Plum Marigold Blazer",
            "category": "jacket",
            "color_name": body["color"]["color_name"],
            "color_hex": body["color"]["color_hex"],
        },
    )
    assert up.status_code == 201
    saved = up.get_json()
    assert saved["color_name"] == "Plum"
    assert any(c["name"] == "Marigold" for c in saved["secondary_colors"])

    detail = client.get(saved["detail_url"])
    assert detail.status_code == 200
    assert b"Marigold" in detail.data
