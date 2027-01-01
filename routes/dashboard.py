"""Authenticated dashboard blueprint with live Open-Meteo weather & today's outfit."""

from __future__ import annotations

from datetime import datetime

from flask import Blueprint, jsonify, render_template, request
from pymongo.errors import ConfigurationError, PyMongoError

from models.db import get_db, utc_now
from routes.auth import get_current_user, login_required
from services.ai_service import infer_smart_occasion, suggest_closet_tip
from services.recommendation_service import recommend_outfits
from services.weather_service import (
    detect_location_by_ip,
    get_current_weather,
    get_weather_for_coords,
    reverse_geocode,
)

dashboard_bp = Blueprint("dashboard", __name__)


def _time_greeting() -> str:
    hour = datetime.now().hour
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


@dashboard_bp.route("/dashboard")
@login_required
def home():
    user = get_current_user()
    user_id = user["_id"]

    stats = {
        "wardrobe_count": 0,
        "clean_count": 0,
        "laundry_count": 0,
        "saved_outfits": 0,
        "worn_count": 0,
        "planned_count": 0,
    }
    recent_items: list[dict] = []
    today_outfit: dict | None = None
    ai_closet_tip: str | None = None
    db_error = False

    weather = get_current_weather(user.get("city"), unit=user.get("temp_unit", "C"))

    try:
        db = get_db()
        all_items = list(
            db.wardrobe_items.find({"user_id": user_id, "status": {"$ne": "donated"}}).sort("created_at", -1)
        )
        stats["wardrobe_count"] = len(all_items)
        stats["clean_count"] = sum(1 for i in all_items if i.get("status") == "clean")
        stats["laundry_count"] = sum(1 for i in all_items if i.get("status") == "laundry")
        stats["saved_outfits"] = db.outfits.count_documents({"user_id": user_id})
        stats["worn_count"] = db.history.count_documents({"user_id": user_id})
        stats["planned_count"] = db.planner.count_documents({"user_id": user_id})
        recent_items = all_items[:4]

        default_occ = infer_smart_occasion(user, weather)
        feedback_docs = list(db.feedback.find({"user_id": user_id}).sort("created_at", -1).limit(100))
        recs = recommend_outfits(
            all_items,
            occasion=default_occ,
            weather=weather,
            user=user,
            feedback_docs=feedback_docs,
            limit=1,
        )
        today_outfit = recs[0] if recs else None
        ai_closet_tip = suggest_closet_tip(all_items)
    except (PyMongoError, ConfigurationError):
        db_error = True

    first_name = (user.get("name") or "there").split()[0]

    return render_template(
        "dashboard.html",
        user=user,
        first_name=first_name,
        greeting=_time_greeting(),
        weather=weather,
        today_outfit=today_outfit,
        ai_closet_tip=ai_closet_tip,
        stats=stats,
        recent_items=recent_items,
        db_error=db_error,
        active_nav="dashboard",
    )


@dashboard_bp.route("/api/voice-summary")
@login_required
def voice_summary():
    """Lightweight authenticated JSON summary used by the Voice Stylist assistant."""
    user = get_current_user()
    user_id = user["_id"]
    weather = get_current_weather(user.get("city"), unit=user.get("temp_unit", "C"))
    try:
        db = get_db()
        items = list(
            db.wardrobe_items.find({"user_id": user_id, "status": {"$ne": "donated"}})
        )
        clean = [i for i in items if (i.get("status") or "clean") == "clean"]
        laundry = [i for i in items if i.get("status") == "laundry"]
        saved_looks = db.outfits.count_documents({"user_id": user_id})
        fav_looks = db.outfits.count_documents({"user_id": user_id, "is_favourite": True})
        return jsonify(
            {
                "ok": True,
                "first_name": (user.get("name") or "there").split()[0],
                "total": len(items),
                "clean": len(clean),
                "laundry": len(laundry),
                "saved_looks": saved_looks,
                "fav_looks": fav_looks,
                "weather": weather,
                "tip": suggest_closet_tip(items),
            }
        )
    except (PyMongoError, ConfigurationError):
        return jsonify({"ok": False, "error": "Database unavailable right now."}), 503


@dashboard_bp.route("/api/location/detect", methods=["POST"])
@login_required
def detect_location():
    """Detect user's live city from device GPS coords (preferred) or public IP fallback."""
    user = get_current_user()
    payload = request.get_json(silent=True) or {}
    loc = None

    raw_lat = payload.get("lat")
    raw_lon = payload.get("lon")
    if raw_lat is not None and raw_lon is not None:
        try:
            lat = float(raw_lat)
            lon = float(raw_lon)
            if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                loc = reverse_geocode(lat, lon)
        except (ValueError, TypeError):
            loc = None

    if not loc:
        forwarded = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        client_ip = forwarded or request.remote_addr
        loc = detect_location_by_ip(client_ip)

    if not loc:
        return jsonify({"ok": False, "error": "Could not detect your location right now."}), 503

    city = loc["city"]
    country = loc.get("country", "")
    lat = loc["lat"]
    lon = loc["lon"]
    weather = get_weather_for_coords(
        lat,
        lon,
        city_label=city,
        country=country,
        unit=user.get("temp_unit", "C"),
    )

    try:
        db = get_db()
        db.users.update_one(
            {"_id": user["_id"]},
            {
                "$set": {
                    "city": city,
                    "location_lat": lat,
                    "location_lon": lon,
                    "location_auto": True,
                    "location_source": loc.get("source", "ip"),
                    "updated_at": utc_now(),
                }
            },
        )
    except (PyMongoError, ConfigurationError):
        pass

    return jsonify(
        {
            "ok": True,
            "city": city,
            "country": country,
            "source": loc.get("source", "ip"),
            "weather": weather,
        }
    )


@dashboard_bp.route("/api/voice-ask", methods=["POST"])
@login_required
def voice_ask():
    """General Fashion & Dress Voice Stylist endpoint (any city weather, styling, colours, fabric, closet)."""
    from services.stylist_chat_service import answer_stylist_query

    user = get_current_user()
    payload = request.get_json(silent=True) or {}
    message = (payload.get("message") or "").strip()[:300]

    items: list[dict] = []
    feedback_docs: list[dict] = []
    try:
        db = get_db()
        items = list(
            db.wardrobe_items.find({"user_id": user["_id"], "status": {"$ne": "donated"}})
        )
        feedback_docs = list(
            db.feedback.find({"user_id": user["_id"]}).sort("created_at", -1).limit(100)
        )
    except (PyMongoError, ConfigurationError):
        pass

    result = answer_stylist_query(message, user, items=items, feedback_docs=feedback_docs)
    return jsonify(result)
