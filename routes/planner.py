"""Stage 6 blueprint: Outfit Calendar Planner, Wear History, and Insights."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from typing import Any

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from pymongo.errors import ConfigurationError, PyMongoError

from models.db import get_db, to_object_id, utc_now
from models.schemas import OCCASION_KEYS, OCCASIONS
from routes.auth import get_current_user, login_required
from services.insights_service import build_insights_summary
from services.weather_service import get_multi_day_forecast

planner_bp = Blueprint("planner", __name__)


def _parse_month_param(raw: str | None) -> tuple[int, int]:
    today = datetime.now(timezone.utc).date()
    if raw and len(raw) == 7 and raw[4] == "-":
        try:
            y = int(raw[:4])
            m = int(raw[5:7])
            if 2000 <= y <= 2100 and 1 <= m <= 12:
                return y, m
        except ValueError:
            pass
    return today.year, today.month


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    idx = (year * 12 + (month - 1)) + delta
    return idx // 12, (idx % 12) + 1


def _parse_iso_date_str(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip()[:10]
    try:
        date.fromisoformat(s)
        return s
    except ValueError:
        return None


def _hydrate_entries(docs: list[dict], item_map: dict[str, dict]) -> list[dict]:
    hydrated = []
    for doc in docs:
        pieces = []
        for iid in doc.get("item_ids") or []:
            item = item_map.get(str(iid))
            if item is not None:
                pieces.append(item)
        copy = dict(doc)
        copy["id"] = str(doc["_id"])
        copy["items"] = pieces
        hydrated.append(copy)
    return hydrated


@planner_bp.route("/planner")
@login_required
def calendar_view():
    user = get_current_user()
    user_id = user["_id"]
    year, month = _parse_month_param(request.args.get("month"))
    month_key = f"{year:04d}-{month:02d}"
    month_label = date(year, month, 1).strftime("%B %Y")
    prev_y, prev_m = _shift_month(year, month, -1)
    next_y, next_m = _shift_month(year, month, 1)
    today_str = datetime.now(timezone.utc).date().isoformat()
    prefill_date = _parse_iso_date_str(request.args.get("date")) or today_str

    db_error = False
    clean_items: list[dict] = []
    saved_outfits: list[dict] = []
    entries_by_date: dict[str, list[dict]] = {}
    upcoming_entries: list[dict] = []
    month_entries_count = 0

    try:
        db = get_db()
        all_items = list(
            db.wardrobe_items.find({"user_id": user_id, "status": {"$ne": "donated"}}).sort("created_at", -1)
        )
        item_map = {str(i["_id"]): i for i in all_items}
        clean_items = [i for i in all_items if (i.get("status") or "clean") == "clean"]
        saved_outfits = list(db.outfits.find({"user_id": user_id}).sort("created_at", -1).limit(50))
        for o in saved_outfits:
            o["items"] = [item_map[str(x)] for x in (o.get("item_ids") or []) if str(x) in item_map]

        month_docs = list(
            db.planner.find(
                {
                    "user_id": user_id,
                    "date": {"$gte": f"{month_key}-01", "$lte": f"{month_key}-31"},
                }
            ).sort([("date", 1), ("created_at", 1)])
        )
        hydrated_month = _hydrate_entries(month_docs, item_map)
        month_entries_count = len(hydrated_month)
        for entry in hydrated_month:
            entries_by_date.setdefault(entry["date"], []).append(entry)

        upcoming_docs = list(
            db.planner.find({"user_id": user_id, "date": {"$gte": today_str}})
            .sort([("date", 1), ("created_at", 1)])
            .limit(12)
        )
        upcoming_entries = _hydrate_entries(upcoming_docs, item_map)
    except (PyMongoError, ConfigurationError):
        db_error = True

    # Attach 7-day forecast by date when user has a city set
    forecast_by_date: dict[str, dict[str, Any]] = {}
    forecast = get_multi_day_forecast(user.get("city"), days=7, unit=user.get("temp_unit", "C"))
    if forecast.get("available"):
        for d in forecast.get("days") or []:
            forecast_by_date[d["date"]] = d

    cal = calendar.Calendar(firstweekday=0)  # Monday first
    weeks = []
    for week in cal.monthdatescalendar(year, month):
        week_cells = []
        for day_obj in week:
            iso = day_obj.isoformat()
            week_cells.append(
                {
                    "date": iso,
                    "day": day_obj.day,
                    "in_month": day_obj.month == month,
                    "is_today": iso == today_str,
                    "entries": entries_by_date.get(iso, []),
                    "weather": forecast_by_date.get(iso),
                }
            )
        weeks.append(week_cells)

    return render_template(
        "planner/calendar.html",
        user=user,
        month_key=month_key,
        month_label=month_label,
        prev_month=f"{prev_y:04d}-{prev_m:02d}",
        next_month=f"{next_y:04d}-{next_m:02d}",
        today_str=today_str,
        prefill_date=prefill_date,
        weeks=weeks,
        upcoming_entries=upcoming_entries,
        month_entries_count=month_entries_count,
        clean_items=clean_items,
        saved_outfits=saved_outfits,
        occasions=OCCASIONS,
        forecast=forecast,
        db_error=db_error,
        active_nav="planner",
    )


@planner_bp.route("/planner/schedule", methods=["POST"])
@login_required
def schedule():
    """Schedule a saved outfit or selected garments onto a calendar date."""
    user = get_current_user()
    user_id = user["_id"]
    payload = request.get_json(silent=True) or request.form

    date_str = _parse_iso_date_str(payload.get("date"))
    month_redirect = date_str[:7] if date_str else None
    if not date_str:
        msg = "Please choose a valid calendar date."
        if request.is_json:
            return jsonify({"ok": False, "error": msg}), 400
        flash(msg, "error")
        return redirect(url_for("planner.calendar_view"))

    occasion = (payload.get("occasion") or "casual").strip().lower()
    if occasion not in OCCASION_KEYS:
        occasion = "casual"
    title = (payload.get("title") or "").strip()[:80]
    notes = (payload.get("notes") or "").strip()[:240]
    outfit_id_raw = (payload.get("outfit_id") or "").strip()

    db = get_db()
    outfit_oid = None
    item_ids: list[str] = []

    if outfit_id_raw:
        oid = to_object_id(outfit_id_raw)
        outfit_doc = db.outfits.find_one({"_id": oid, "user_id": user_id}) if oid else None
        if not outfit_doc:
            msg = "Selected saved outfit was not found."
            if request.is_json:
                return jsonify({"ok": False, "error": msg}), 404
            flash(msg, "error")
            return redirect(url_for("planner.calendar_view", month=month_redirect))
        outfit_oid = outfit_doc["_id"]
        item_ids = [str(x) for x in (outfit_doc.get("item_ids") or [])]
        if not title:
            title = outfit_doc.get("name") or f"{occasion.title()} look"
    else:
        raw_ids = payload.get("item_ids")
        if isinstance(raw_ids, str):
            raw_list = [x.strip() for x in raw_ids.split(",") if x.strip()]
        elif isinstance(raw_ids, list):
            raw_list = [str(x).strip() for x in raw_ids if str(x).strip()]
        else:
            raw_list = request.form.getlist("item_ids")
        oids = [o for o in (to_object_id(x) for x in raw_list) if o is not None]
        if oids:
            owned = list(db.wardrobe_items.find({"_id": {"$in": oids}, "user_id": user_id}, {"_id": 1}))
            item_ids = [str(d["_id"]) for d in owned]

    if not item_ids:
        msg = "Pick a saved outfit or at least one garment from your wardrobe."
        if request.is_json:
            return jsonify({"ok": False, "error": msg}), 400
        flash(msg, "error")
        return redirect(url_for("planner.calendar_view", month=month_redirect, date=date_str))

    doc = {
        "user_id": user_id,
        "date": date_str,
        "title": title or f"{occasion.title()} outfit",
        "outfit_id": outfit_oid,
        "item_ids": item_ids,
        "occasion": occasion,
        "notes": notes,
        "status": "planned",
        "created_at": utc_now(),
    }
    res = db.planner.insert_one(doc)
    if request.is_json:
        return jsonify({"ok": True, "id": str(res.inserted_id), "date": date_str}), 201
    flash(f"Scheduled “{doc['title']}” for {date_str}.", "success")
    return redirect(url_for("planner.calendar_view", month=month_redirect))


@planner_bp.route("/planner/<entry_id>/wear", methods=["POST"])
@login_required
def mark_planned_worn(entry_id: str):
    """Mark a scheduled outfit as worn, logging it into wear history."""
    user = get_current_user()
    user_id = user["_id"]
    oid = to_object_id(entry_id)
    if not oid:
        flash("Invalid planner entry.", "error")
        return redirect(url_for("planner.calendar_view"))

    db = get_db()
    entry = db.planner.find_one({"_id": oid, "user_id": user_id})
    if not entry:
        if request.is_json:
            return jsonify({"ok": False, "error": "Planned entry not found."}), 404
        flash("Planned entry not found.", "error")
        return redirect(url_for("planner.calendar_view"))

    month_key = entry["date"][:7]
    if entry.get("status") == "worn":
        if request.is_json:
            return jsonify({"ok": True, "already_worn": True})
        flash("This planned outfit is already marked as worn.", "info")
        return redirect(url_for("planner.calendar_view", month=month_key))

    item_oids = [o for o in (to_object_id(x) for x in (entry.get("item_ids") or [])) if o is not None]
    owned_docs = list(db.wardrobe_items.find({"_id": {"$in": item_oids}, "user_id": user_id}, {"_id": 1}))
    owned_oids = [d["_id"] for d in owned_docs]
    owned_strs = [str(o) for o in owned_oids]
    now = utc_now()

    db.planner.update_one(
        {"_id": oid, "user_id": user_id},
        {"$set": {"status": "worn", "worn_at": now}},
    )
    if owned_oids:
        db.history.insert_one(
            {
                "user_id": user_id,
                "outfit_id": entry.get("outfit_id"),
                "planner_id": oid,
                "item_ids": owned_strs,
                "occasion": entry.get("occasion") or "casual",
                "worn_date": entry["date"],
                "notes": entry.get("notes") or f"From planner: {entry.get('title', '')}".strip(),
                "weather_snapshot": None,
                "created_at": now,
            }
        )
        db.wardrobe_items.update_many(
            {"_id": {"$in": owned_oids}, "user_id": user_id},
            {"$inc": {"wear_count": 1}, "$set": {"last_worn_at": now, "updated_at": now}},
        )

    msg = f"Logged “{entry.get('title', 'Planned outfit')}” as worn for {entry['date']}."
    if request.is_json:
        return jsonify({"ok": True, "message": msg})
    flash(msg, "success")
    return redirect(url_for("planner.calendar_view", month=month_key))


@planner_bp.route("/planner/<entry_id>/delete", methods=["POST"])
@login_required
def delete_planned(entry_id: str):
    """Remove a user's own scheduled planner entry."""
    user = get_current_user()
    oid = to_object_id(entry_id)
    if not oid:
        if request.is_json:
            return jsonify({"ok": False, "error": "Invalid entry."}), 400
        flash("Invalid planner entry.", "error")
        return redirect(url_for("planner.calendar_view"))

    db = get_db()
    entry = db.planner.find_one({"_id": oid, "user_id": user["_id"]})
    if not entry:
        if request.is_json:
            return jsonify({"ok": False, "error": "Entry not found."}), 404
        flash("Planner entry not found.", "error")
        return redirect(url_for("planner.calendar_view"))

    month_key = entry["date"][:7]
    db.planner.delete_one({"_id": oid, "user_id": user["_id"]})
    if request.is_json:
        return jsonify({"ok": True})
    flash("Removed scheduled outfit from planner.", "success")
    return redirect(url_for("planner.calendar_view", month=month_key))


@planner_bp.route("/insights")
@login_required
def insights():
    """Real analytics charts, streaks, unworn alerts, and wear history timeline."""
    user = get_current_user()
    user_id = user["_id"]
    active_tab = "history" if (request.args.get("tab") or "").lower() == "history" else "overview"

    db_error = False
    summary = build_insights_summary([], [], 0, 0, [])
    history_entries: list[dict] = []

    try:
        db = get_db()
        all_items = list(
            db.wardrobe_items.find({"user_id": user_id, "status": {"$ne": "donated"}}).sort("created_at", -1)
        )
        item_map = {str(i["_id"]): i for i in all_items}
        history_docs = list(
            db.history.find({"user_id": user_id}).sort([("worn_date", -1), ("created_at", -1)]).limit(250)
        )
        feedback_docs = list(db.feedback.find({"user_id": user_id}).limit(300))
        saved_count = db.outfits.count_documents({"user_id": user_id})
        planned_count = db.planner.count_documents({"user_id": user_id})

        summary = build_insights_summary(
            all_items,
            history_docs,
            saved_outfits_count=saved_count,
            planned_count=planned_count,
            feedback_docs=feedback_docs,
            stale_days=45,
        )
        history_entries = _hydrate_entries(history_docs, item_map)
    except (PyMongoError, ConfigurationError):
        db_error = True

    return render_template(
        "insights/index.html",
        user=user,
        summary=summary,
        history_entries=history_entries,
        active_tab=active_tab,
        db_error=db_error,
        active_nav="insights",
    )


@planner_bp.route("/history")
@login_required
def history_redirect():
    return redirect(url_for("planner.insights", tab="history"))


@planner_bp.route("/history/<entry_id>/delete", methods=["POST"])
@login_required
def delete_history(entry_id: str):
    """Delete a user's own wear history entry and safely decrement garment wear counts."""
    user = get_current_user()
    oid = to_object_id(entry_id)
    if not oid:
        flash("Invalid history entry.", "error")
        return redirect(url_for("planner.insights", tab="history"))

    db = get_db()
    doc = db.history.find_one({"_id": oid, "user_id": user["_id"]})
    if not doc:
        if request.is_json:
            return jsonify({"ok": False, "error": "History entry not found."}), 404
        flash("History entry not found.", "error")
        return redirect(url_for("planner.insights", tab="history"))

    db.history.delete_one({"_id": oid, "user_id": user["_id"]})

    # Safely decrement wear_count without ever dropping below 0
    item_oids = [o for o in (to_object_id(x) for x in (doc.get("item_ids") or [])) if o is not None]
    for ioid in item_oids:
        item = db.wardrobe_items.find_one({"_id": ioid, "user_id": user["_id"]}, {"wear_count": 1})
        if item and int(item.get("wear_count") or 0) > 0:
            db.wardrobe_items.update_one(
                {"_id": ioid, "user_id": user["_id"]},
                {"$inc": {"wear_count": -1}, "$set": {"updated_at": utc_now()}},
            )

    if request.is_json:
        return jsonify({"ok": True})
    flash("Removed entry from wear history.", "success")
    return redirect(url_for("planner.insights", tab="history"))


@planner_bp.route("/insights/data")
@login_required
def insights_data():
    """JSON metrics endpoint scoped strictly to the signed-in user."""
    user = get_current_user()
    user_id = user["_id"]
    try:
        db = get_db()
        all_items = list(db.wardrobe_items.find({"user_id": user_id, "status": {"$ne": "donated"}}))
        history_docs = list(db.history.find({"user_id": user_id}).sort("worn_date", -1).limit(250))
        feedback_docs = list(db.feedback.find({"user_id": user_id}).limit(300))
        saved_count = db.outfits.count_documents({"user_id": user_id})
        planned_count = db.planner.count_documents({"user_id": user_id})
        summary = build_insights_summary(
            all_items,
            history_docs,
            saved_outfits_count=saved_count,
            planned_count=planned_count,
            feedback_docs=feedback_docs,
        )
        # Drop raw Mongo documents for JSON serialization
        return jsonify(
            {
                "ok": True,
                "total_items": summary["total_items"],
                "worn_items_count": summary["worn_items_count"],
                "utilization_pct": summary["utilization_pct"],
                "total_wear_logs": summary["total_wear_logs"],
                "streak": summary["streak"],
                "likes": summary["likes"],
                "dislikes": summary["dislikes"],
                "categories": summary["categories"],
                "colours": summary["colours"],
                "occasions": summary["occasions"],
                "monthly": summary["monthly"],
            }
        )
    except (PyMongoError, ConfigurationError):
        return jsonify({"ok": False, "error": "Could not load insights data."}), 500
