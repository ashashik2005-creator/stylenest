"""Outfit Studio blueprint: live weather, rule-based recommendations, mix & match, feedback, save, wear."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from pymongo.errors import ConfigurationError, PyMongoError

from models.db import get_db, to_object_id, utc_now
from models.schemas import OCCASION_KEYS, OCCASIONS
from routes.auth import get_current_user, login_required
from services.ai_service import infer_smart_occasion
from services.recommendation_service import recommend_outfits, score_outfit
from services.weather_service import get_current_weather

outfits_bp = Blueprint("outfits", __name__)


def _serialize_outfit(outfit: dict) -> dict:
    return {
        "score": outfit["score"],
        "breakdown": outfit["breakdown"],
        "reasons": outfit["reasons"],
        "ai_tip": outfit.get("ai_tip", ""),
        "item_ids": outfit["item_ids"],
        "occasion": outfit["occasion"],
        "items": [
            {
                "id": str(i["_id"]),
                "name": i.get("name", "Garment"),
                "category": i.get("category", ""),
                "color_name": i.get("color_name", ""),
                "color_hex": i.get("color_hex", "#8A8591"),
                "thumb_url": url_for("wardrobe.serve_media", item_id=str(i["_id"]), variant="thumb"),
                "detail_url": url_for("wardrobe.detail", item_id=str(i["_id"])),
            }
            for i in outfit["items"]
        ],
    }


def _load_user_context(user: dict):
    db = get_db()
    user_id = user["_id"]
    all_items = list(
        db.wardrobe_items.find({"user_id": user_id, "status": {"$ne": "donated"}}).sort("created_at", -1)
    )
    clean_items = [i for i in all_items if (i.get("status") or "clean") == "clean"]
    feedback_docs = list(db.feedback.find({"user_id": user_id}).sort("created_at", -1).limit(200))
    return all_items, clean_items, feedback_docs


@outfits_bp.route("/studio")
@login_required
def studio():
    user = get_current_user()
    weather = get_current_weather(user.get("city"), unit=user.get("temp_unit", "C"))
    raw_occasion = (request.args.get("occasion") or "").strip().lower()
    occasion = raw_occasion if raw_occasion in OCCASION_KEYS else infer_smart_occasion(user, weather)
    locked_id = (request.args.get("lock") or "").strip() or None
    surprise = request.args.get("surprise") in ("1", "true", "yes")
    clean_items: list[dict] = []
    suggestions: list[dict] = []
    laundry_count = 0
    db_error = False

    try:
        all_items, clean_items, feedback_docs = _load_user_context(user)
        laundry_count = sum(1 for i in all_items if i.get("status") == "laundry")
        suggestions = recommend_outfits(
            all_items,
            occasion=occasion,
            weather=weather,
            user=user,
            feedback_docs=feedback_docs,
            locked_item_id=locked_id,
            surprise=surprise,
            limit=6,
        )
    except (PyMongoError, ConfigurationError):
        db_error = True

    return render_template(
        "outfits/studio.html",
        user=user,
        weather=weather,
        occasion=occasion,
        occasions=OCCASIONS,
        locked_id=locked_id or "",
        surprise=surprise,
        clean_items=clean_items,
        laundry_count=laundry_count,
        suggestions=suggestions,
        db_error=db_error,
        active_nav="studio",
    )


@outfits_bp.route("/studio/recommend", methods=["POST"])
@login_required
def recommend_api():
    """AJAX recommendation endpoint for instant lock, surprise me, or mix-and-match scoring."""
    user = get_current_user()
    payload = request.get_json(silent=True) or request.form
    occasion = (payload.get("occasion") or "casual").strip().lower()
    if occasion not in OCCASION_KEYS:
        occasion = "casual"
    locked_id = (payload.get("lock") or "").strip() or None
    surprise = str(payload.get("surprise", "")).lower() in ("1", "true", "yes")
    custom_ids = payload.get("item_ids")

    weather = get_current_weather(user.get("city"), unit=user.get("temp_unit", "C"))
    try:
        all_items, clean_items, feedback_docs = _load_user_context(user)
        if custom_ids and isinstance(custom_ids, list):
            wanted = {str(x) for x in custom_ids}
            picked = [i for i in clean_items if str(i["_id"]) in wanted]
            if not picked:
                return jsonify({"ok": False, "error": "Select at least one clean garment."}), 400
            scored = score_outfit(picked, occasion=occasion, weather=weather, user=user, feedback_docs=feedback_docs)
            return jsonify({"ok": True, "weather": weather, "outfits": [_serialize_outfit(scored)]})

        suggestions = recommend_outfits(
            all_items,
            occasion=occasion,
            weather=weather,
            user=user,
            feedback_docs=feedback_docs,
            locked_item_id=locked_id,
            surprise=surprise,
            limit=6,
        )
        return jsonify({"ok": True, "weather": weather, "outfits": [_serialize_outfit(o) for o in suggestions]})
    except (PyMongoError, ConfigurationError):
        return jsonify({"ok": False, "error": "Could not load wardrobe data."}), 500


@outfits_bp.route("/studio/feedback", methods=["POST"])
@login_required
def feedback():
    """Record like (+1) or dislike (-1) feedback so future scores adapt."""
    user = get_current_user()
    payload = request.get_json(silent=True) or request.form
    raw_ids = payload.get("item_ids")
    if isinstance(raw_ids, str):
        item_ids = [x.strip() for x in raw_ids.split(",") if x.strip()]
    elif isinstance(raw_ids, list):
        item_ids = [str(x).strip() for x in raw_ids if str(x).strip()]
    else:
        item_ids = request.form.getlist("item_ids")

    rating_val = 1 if str(payload.get("rating", "1")) in ("1", "like", "true") else -1
    occasion = (payload.get("occasion") or "casual").strip().lower()
    if occasion not in OCCASION_KEYS:
        occasion = "casual"

    if not item_ids:
        return jsonify({"ok": False, "error": "Missing outfit items."}), 400 if request.is_json else redirect(url_for("outfits.studio"))

    # Keep only valid IDs owned by the current user
    oids = [o for o in (to_object_id(x) for x in item_ids) if o is not None]
    db = get_db()
    owned = [str(d["_id"]) for d in db.wardrobe_items.find({"_id": {"$in": oids}, "user_id": user["_id"]}, {"_id": 1})]
    if not owned:
        return jsonify({"ok": False, "error": "No matching garments found."}), 404

    db.feedback.insert_one(
        {
            "user_id": user["_id"],
            "outfit_id": None,
            "item_ids": owned,
            "occasion": occasion,
            "rating": rating_val,
            "created_at": utc_now(),
        }
    )

    msg = "Liked! Future suggestions will favour this pairing." if rating_val > 0 else "Got it. We'll lower similar pairings next time."
    if request.is_json:
        return jsonify({"ok": True, "rating": rating_val, "message": msg})
    flash(msg, "success")
    return redirect(url_for("outfits.studio", occasion=occasion))


@outfits_bp.route("/studio/save", methods=["POST"])
@login_required
def save_outfit():
    """Save an outfit (optionally into a named lookbook or favourites)."""
    user = get_current_user()
    payload = request.get_json(silent=True) or request.form
    raw_ids = payload.get("item_ids")
    if isinstance(raw_ids, str):
        item_ids = [x.strip() for x in raw_ids.split(",") if x.strip()]
    elif isinstance(raw_ids, list):
        item_ids = [str(x).strip() for x in raw_ids if str(x).strip()]
    else:
        item_ids = request.form.getlist("item_ids")

    name = (payload.get("name") or "").strip()[:80]
    lookbook_name = (payload.get("lookbook_name") or "").strip()[:60]
    occasion = (payload.get("occasion") or "casual").strip().lower()
    if occasion not in OCCASION_KEYS:
        occasion = "casual"
    is_fav = str(payload.get("is_favourite", "")).lower() in ("1", "true", "on", "yes")

    oids = [o for o in (to_object_id(x) for x in item_ids) if o is not None]
    db = get_db()
    items = list(db.wardrobe_items.find({"_id": {"$in": oids}, "user_id": user["_id"]}))
    if not items:
        if request.is_json:
            return jsonify({"ok": False, "error": "Select valid garments from your closet."}), 400
        flash("Select valid garments from your closet.", "error")
        return redirect(url_for("outfits.studio"))

    weather = get_current_weather(user.get("city"), unit=user.get("temp_unit", "C"))
    feedback_docs = list(db.feedback.find({"user_id": user["_id"]}).limit(200))
    scored = score_outfit(items, occasion=occasion, weather=weather, user=user, feedback_docs=feedback_docs)

    doc = {
        "user_id": user["_id"],
        "kind": "saved",
        "name": name or f"{occasion.title()} look",
        "lookbook_name": lookbook_name or None,
        "item_ids": [str(i["_id"]) for i in items],
        "occasion": occasion,
        "weather_snapshot": weather if weather.get("available") else None,
        "score": scored["score"],
        "score_breakdown": scored["breakdown"],
        "reasons": scored["reasons"],
        "is_favourite": is_fav,
        "created_at": utc_now(),
    }
    res = db.outfits.insert_one(doc)
    if request.is_json:
        return jsonify({"ok": True, "id": str(res.inserted_id), "name": doc["name"]}), 201
    flash(f"Saved “{doc['name']}” to your outfits.", "success")
    return redirect(url_for("outfits.studio", occasion=occasion))


@outfits_bp.route("/studio/wear", methods=["POST"])
@login_required
def mark_worn():
    """Log an outfit into wear history and increment wear counts on each garment."""
    user = get_current_user()
    payload = request.get_json(silent=True) or request.form
    raw_ids = payload.get("item_ids")
    if isinstance(raw_ids, str):
        item_ids = [x.strip() for x in raw_ids.split(",") if x.strip()]
    elif isinstance(raw_ids, list):
        item_ids = [str(x).strip() for x in raw_ids if str(x).strip()]
    else:
        item_ids = request.form.getlist("item_ids")

    occasion = (payload.get("occasion") or "casual").strip().lower()
    if occasion not in OCCASION_KEYS:
        occasion = "casual"
    notes = (payload.get("notes") or "").strip()[:240]

    oids = [o for o in (to_object_id(x) for x in item_ids) if o is not None]
    db = get_db()
    owned_docs = list(db.wardrobe_items.find({"_id": {"$in": oids}, "user_id": user["_id"]}, {"_id": 1}))
    if not owned_docs:
        if request.is_json:
            return jsonify({"ok": False, "error": "No valid garments selected."}), 400
        flash("No valid garments selected.", "error")
        return redirect(url_for("outfits.studio"))

    owned_oids = [d["_id"] for d in owned_docs]
    owned_strs = [str(o) for o in owned_oids]
    now = utc_now()
    worn_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    weather = get_current_weather(user.get("city"), unit=user.get("temp_unit", "C"))

    db.history.insert_one(
        {
            "user_id": user["_id"],
            "outfit_id": None,
            "item_ids": owned_strs,
            "occasion": occasion,
            "worn_date": worn_date,
            "notes": notes,
            "weather_snapshot": weather if weather.get("available") else None,
            "created_at": now,
        }
    )
    db.wardrobe_items.update_many(
        {"_id": {"$in": owned_oids}, "user_id": user["_id"]},
        {"$inc": {"wear_count": 1}, "$set": {"last_worn_at": now, "updated_at": now}},
    )

    msg = f"Marked {len(owned_strs)} pieces as worn for {worn_date}."
    if request.is_json:
        return jsonify({"ok": True, "message": msg, "worn_date": worn_date})
    flash(msg, "success")
    return redirect(url_for("outfits.studio", occasion=occasion))


@outfits_bp.route("/api/weather")
@login_required
def weather_api():
    user = get_current_user()
    city = (request.args.get("city") or user.get("city") or "").strip()
    unit = (request.args.get("unit") or user.get("temp_unit") or "C").strip().upper()
    return jsonify(get_current_weather(city, unit=unit))
