"""Stage 7 blueprint: Lookbooks & Favourites, Trip Packing List, Share Collage & Closet Health."""

from __future__ import annotations

import re

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from pymongo.errors import ConfigurationError, PyMongoError

from models.db import get_db, to_object_id, utc_now
from models.schemas import OCCASION_KEYS, OCCASIONS
from routes.auth import get_current_user, login_required
from services.extras_service import (
    analyze_wardrobe_gaps,
    build_trip_packing_list,
    compute_cost_per_wear_summary,
    compute_sustainability_score,
    render_outfit_collage_png,
)
from services.weather_service import get_multi_day_forecast

extras_bp = Blueprint("extras", __name__)


def _safe_filename(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", (name or "outfit").strip().lower()).strip("-")
    return f"stylenest-{slug[:40] or 'outfit'}.png"


@extras_bp.route("/lookbooks")
@login_required
def lookbooks():
    """Favourites and named lookbooks manager with shareable PNG downloads."""
    user = get_current_user()
    user_id = user["_id"]
    filter_fav = request.args.get("fav") in ("1", "true", "yes")
    filter_lb = (request.args.get("lookbook") or "").strip()

    db_error = False
    outfits: list[dict] = []
    lookbook_names: list[str] = []
    fav_count = 0
    total_saved = 0

    try:
        db = get_db()
        all_items = list(db.wardrobe_items.find({"user_id": user_id}))
        item_map = {str(i["_id"]): i for i in all_items}

        all_saved = list(db.outfits.find({"user_id": user_id}).sort("created_at", -1))
        total_saved = len(all_saved)
        fav_count = sum(1 for o in all_saved if o.get("is_favourite"))
        lookbook_names = sorted(
            {
                str(o["lookbook_name"]).strip()
                for o in all_saved
                if o.get("lookbook_name") and str(o["lookbook_name"]).strip()
            }
        )

        for doc in all_saved:
            if filter_fav and not doc.get("is_favourite"):
                continue
            if filter_lb and (doc.get("lookbook_name") or "").strip() != filter_lb:
                continue
            copy = dict(doc)
            copy["id"] = str(doc["_id"])
            copy["items"] = [item_map[str(x)] for x in (doc.get("item_ids") or []) if str(x) in item_map]
            outfits.append(copy)
    except (PyMongoError, ConfigurationError):
        db_error = True

    return render_template(
        "extras/lookbooks.html",
        user=user,
        outfits=outfits,
        lookbook_names=lookbook_names,
        filter_fav=filter_fav,
        filter_lb=filter_lb,
        fav_count=fav_count,
        total_saved=total_saved,
        db_error=db_error,
        active_nav="lookbooks",
    )


@extras_bp.route("/lookbooks/<outfit_id>/favourite", methods=["POST"])
@login_required
def toggle_favourite(outfit_id: str):
    user = get_current_user()
    oid = to_object_id(outfit_id)
    if not oid:
        abort(404)
    db = get_db()
    doc = db.outfits.find_one({"_id": oid, "user_id": user["_id"]})
    if not doc:
        if request.is_json:
            return jsonify({"ok": False, "error": "Outfit not found."}), 404
        abort(404)

    new_val = not bool(doc.get("is_favourite"))
    db.outfits.update_one({"_id": oid, "user_id": user["_id"]}, {"$set": {"is_favourite": new_val}})
    if request.is_json:
        return jsonify({"ok": True, "is_favourite": new_val})
    flash("Added to favourites." if new_val else "Removed from favourites.", "success")
    return redirect(request.referrer or url_for("extras.lookbooks"))


@extras_bp.route("/lookbooks/<outfit_id>/rename", methods=["POST"])
@login_required
def rename_outfit(outfit_id: str):
    user = get_current_user()
    oid = to_object_id(outfit_id)
    if not oid:
        abort(404)
    db = get_db()
    doc = db.outfits.find_one({"_id": oid, "user_id": user["_id"]})
    if not doc:
        if request.is_json:
            return jsonify({"ok": False, "error": "Outfit not found."}), 404
        abort(404)

    payload = request.get_json(silent=True) or request.form
    name = (payload.get("name") or doc.get("name") or "Saved look").strip()[:80]
    lookbook = (payload.get("lookbook_name") or "").strip()[:60] or None
    db.outfits.update_one(
        {"_id": oid, "user_id": user["_id"]},
        {"$set": {"name": name, "lookbook_name": lookbook, "updated_at": utc_now()}},
    )
    if request.is_json:
        return jsonify({"ok": True, "name": name, "lookbook_name": lookbook})
    flash(f"Updated “{name}”.", "success")
    return redirect(request.referrer or url_for("extras.lookbooks"))


@extras_bp.route("/lookbooks/<outfit_id>/delete", methods=["POST"])
@login_required
def delete_outfit(outfit_id: str):
    user = get_current_user()
    oid = to_object_id(outfit_id)
    if not oid:
        abort(404)
    db = get_db()
    res = db.outfits.delete_one({"_id": oid, "user_id": user["_id"]})
    if res.deleted_count == 0:
        if request.is_json:
            return jsonify({"ok": False, "error": "Outfit not found."}), 404
        abort(404)
    if request.is_json:
        return jsonify({"ok": True})
    flash("Deleted saved outfit.", "info")
    return redirect(url_for("extras.lookbooks"))


@extras_bp.route("/lookbooks/<outfit_id>/share.png")
@login_required
def share_collage(outfit_id: str):
    """Download a server-rendered Midnight Obsidian PNG collage for one saved outfit."""
    user = get_current_user()
    oid = to_object_id(outfit_id)
    if not oid:
        abort(404)
    db = get_db()
    doc = db.outfits.find_one({"_id": oid, "user_id": user["_id"]})
    if not doc:
        abort(404)

    item_oids = [o for o in (to_object_id(x) for x in (doc.get("item_ids") or [])) if o is not None]
    found = {str(i["_id"]): i for i in db.wardrobe_items.find({"_id": {"$in": item_oids}, "user_id": user["_id"]})}
    ordered_items = [found[str(x)] for x in (doc.get("item_ids") or []) if str(x) in found]

    png_buf = render_outfit_collage_png(
        doc,
        ordered_items,
        upload_folder=current_app.config["UPLOAD_FOLDER"],
        app_name=current_app.config["APP_NAME"],
        tagline=current_app.config["APP_TAGLINE"],
    )
    resp = send_file(
        png_buf,
        mimetype="image/png",
        as_attachment=True,
        download_name=_safe_filename(doc.get("name", "outfit")),
    )
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@extras_bp.route("/packing")
@login_required
def packing():
    """Weather-driven trip packing list builder using Open-Meteo multi-day forecast."""
    user = get_current_user()
    destination = (request.args.get("destination") or user.get("city") or "").strip()
    try:
        days = max(1, min(14, int(request.args.get("days") or 4)))
    except ValueError:
        days = 4
    occasion = (request.args.get("occasion") or "travel").strip().lower()
    if occasion not in OCCASION_KEYS:
        occasion = "travel"

    forecast = (
        get_multi_day_forecast(destination, days=days, unit=user.get("temp_unit", "C"))
        if destination
        else {"available": False, "days": [], "error": "Enter a destination city to fetch live forecast."}
    )

    db_error = False
    plan = {"days": days, "occasion": occasion, "groups": [], "tips": [], "total_picked": 0, "has_rain": False, "is_cool": False, "is_hot": False}
    try:
        items = list(get_db().wardrobe_items.find({"user_id": user["_id"], "status": "clean"}))
        plan = build_trip_packing_list(items, forecast, days=days, occasion=occasion)
    except (PyMongoError, ConfigurationError):
        db_error = True

    return render_template(
        "extras/packing.html",
        user=user,
        destination=destination,
        days=days,
        occasion=occasion,
        occasions=OCCASIONS,
        forecast=forecast,
        plan=plan,
        db_error=db_error,
        active_nav="packing",
    )


@extras_bp.route("/closet-health")
@login_required
def closet_health():
    """Sustainability score, donate suggestions, gap analysis, and cost-per-wear insights."""
    user = get_current_user()
    db_error = False
    sustainability = compute_sustainability_score([])
    gaps: list[dict[str, str]] = []
    cpw = compute_cost_per_wear_summary([])

    try:
        items = list(get_db().wardrobe_items.find({"user_id": user["_id"]}).sort("created_at", -1))
        sustainability = compute_sustainability_score(items)
        gaps = analyze_wardrobe_gaps(items)
        cpw = compute_cost_per_wear_summary(items)
    except (PyMongoError, ConfigurationError):
        db_error = True

    return render_template(
        "extras/closet_health.html",
        user=user,
        sustainability=sustainability,
        gaps=gaps,
        cpw=cpw,
        db_error=db_error,
        active_nav="closet_health",
    )
