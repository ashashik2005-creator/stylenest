"""Wardrobe CRUD, upload (drag/drop, camera, bulk, live OpenCV analysis), filters, laundry toggle, and protected media."""

from __future__ import annotations

import json
import re
from io import BytesIO
from pathlib import Path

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
from PIL import Image, UnidentifiedImageError
from pymongo.errors import ConfigurationError, PyMongoError

from models.db import get_db, to_object_id, utc_now
from models.schemas import (
    CATEGORIES,
    CATEGORY_KEYS,
    OCCASION_KEYS,
    OCCASIONS,
    PREFERRED_COLOURS,
    SEASON_KEYS,
    SEASONS,
    sanitize_choices,
)
from routes.auth import get_current_user, login_required
from services.ai_service import auto_tag_garment
from services.classifier_service import get_model_status, predict_category
from services.color_service import FASHION_PALETTE, extract_dominant_colours
from services.image_service import (
    ALLOWED_EXTENSIONS,
    ALLOWED_FORMATS,
    ImageStorageError,
    ImageValidationError,
    cleanup_local_upload_files,
    delete_item_files,
    safe_resolve_upload,
    validate_and_save_image,
)

wardrobe_bp = Blueprint("wardrobe", __name__)

COLOUR_HEX_MAP = {name: hx for name, hx in FASHION_PALETTE}
for _name, _hx in PREFERRED_COLOURS:
    COLOUR_HEX_MAP.setdefault(_name, _hx)

ALLOWED_STATUSES = {"clean", "laundry", "donated"}


def _colour_hex_for(colour_name: str, fallback: str = "#8A8591") -> str:
    if not colour_name:
        return fallback
    if colour_name in COLOUR_HEX_MAP:
        return COLOUR_HEX_MAP[colour_name]
    for name, hx in COLOUR_HEX_MAP.items():
        if name.lower() == colour_name.lower():
            return hx
    return fallback


def _parse_int_range(raw: str | None, default: int, lo: int = 1, hi: int = 5) -> int:
    try:
        val = int(raw or default)
        return max(lo, min(hi, val))
    except (TypeError, ValueError):
        return default


def _parse_price(raw: str | None) -> float | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        val = round(float(text), 2)
        if val < 0 or val > 10_000_000:
            return None
        return val
    except ValueError:
        return None


def _default_upload_name(file_obj) -> str:
    """Use a readable filename as a fallback, not opaque UUID camera/dataset names."""
    if not file_obj or not file_obj.filename:
        return "New garment"
    stem = Path(file_obj.filename).stem
    if re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", stem, re.IGNORECASE):
        return "New garment"
    return stem.replace("_", " ").replace("-", " ").title()[:80] or "New garment"


def _parse_secondary_colors(raw: str | None) -> list[dict]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, list):
            return []
        out = []
        for entry in parsed[:4]:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name", "")).strip()[:32]
            hx = str(entry.get("hex", "")).strip()
            if name and re.match(r"^#[0-9a-fA-F]{6}$", hx):
                share = entry.get("share", 0)
                try:
                    share = round(max(0.0, min(1.0, float(share))), 3)
                except (TypeError, ValueError):
                    share = 0.0
                out.append({"name": name, "hex": hx.upper(), "share": share})
        return out
    except (json.JSONDecodeError, TypeError):
        return []


def _clean_item_metadata(form, default_name: str = "Untitled piece") -> tuple[dict, dict[str, str]]:
    """Validate and normalize wardrobe item metadata from form fields."""
    errors: dict[str, str] = {}
    name = (form.get("name") or "").strip() or default_name
    if len(name) > 80:
        errors["name"] = "Item name must be 80 characters or fewer."

    category = (form.get("category") or "").strip().lower()
    if category not in CATEGORY_KEYS:
        errors["category"] = "Please confirm a clothing category."

    color_name = (form.get("color_name") or "").strip()
    if not color_name:
        errors["color_name"] = "Please confirm the main colour."
    elif len(color_name) > 40:
        errors["color_name"] = "Colour name must be 40 characters or fewer."

    raw_hex = (form.get("color_hex") or "").strip()
    color_hex = raw_hex.upper() if re.match(r"^#[0-9a-fA-F]{6}$", raw_hex) else _colour_hex_for(color_name)

    # Season and occasion are optional — keep blank if user did not choose them
    seasons = sanitize_choices(form.getlist("seasons"), SEASON_KEYS)
    occasions = sanitize_choices(form.getlist("occasions"), OCCASION_KEYS)

    brand = (form.get("brand") or "").strip()[:60]
    fabric = (form.get("fabric") or "").strip()[:60]
    notes = (form.get("notes") or "").strip()[:300]
    price_raw = form.get("price")
    price = _parse_price(price_raw)
    if (price_raw or "").strip() and price is None:
        errors["price"] = "Enter a valid non-negative price."

    status = (form.get("status") or "clean").strip().lower()
    if status not in ALLOWED_STATUSES:
        status = "clean"

    meta = {
        "name": name,
        "category": category,
        "color_name": color_name,
        "color_hex": color_hex,
        "seasons": seasons,
        "occasions": occasions,
        "warmth_level": _parse_int_range(form.get("warmth_level"), 2),
        "formality": _parse_int_range(form.get("formality"), 2),
        "water_resistant": form.get("water_resistant") in ("1", "true", "on", "yes"),
        "brand": brand,
        "fabric": fabric,
        "notes": notes,
        "price": price,
        "status": status,
    }
    return meta, errors


@wardrobe_bp.route("/wardrobe")
@login_required
def index():
    user = get_current_user()
    user_id = user["_id"]

    q = (request.args.get("q") or "").strip()
    f_category = (request.args.get("category") or "").strip().lower()
    f_colour = (request.args.get("colour") or "").strip()
    f_season = (request.args.get("season") or "").strip().lower()
    f_occasion = (request.args.get("occasion") or "").strip().lower()
    f_status = (request.args.get("status") or "active").strip().lower()
    sort_key = (request.args.get("sort") or "newest").strip().lower()

    query: dict = {"user_id": user_id}
    if f_status in ALLOWED_STATUSES:
        query["status"] = f_status
    elif f_status == "active":
        query["status"] = {"$ne": "donated"}

    if f_category in CATEGORY_KEYS:
        query["category"] = f_category
    if f_colour:
        query["color_name"] = {"$regex": f"^{re.escape(f_colour)}$", "$options": "i"}
    if f_season in SEASON_KEYS:
        query["seasons"] = f_season
    if f_occasion in OCCASION_KEYS:
        query["occasions"] = f_occasion
    if q:
        esc = re.escape(q)
        query["$or"] = [
            {"name": {"$regex": esc, "$options": "i"}},
            {"brand": {"$regex": esc, "$options": "i"}},
            {"fabric": {"$regex": esc, "$options": "i"}},
            {"color_name": {"$regex": esc, "$options": "i"}},
            {"category": {"$regex": esc, "$options": "i"}},
        ]

    sort_map = {
        "newest": [("created_at", -1)],
        "oldest": [("created_at", 1)],
        "name": [("name", 1)],
        "most_worn": [("wear_count", -1), ("created_at", -1)],
        "price_high": [("price", -1), ("created_at", -1)],
    }
    sort_spec = sort_map.get(sort_key, sort_map["newest"])

    items: list[dict] = []
    available_colours: list[str] = []
    total_count = clean_count = laundry_count = 0
    db_error = False

    try:
        db = get_db()
        total_count = db.wardrobe_items.count_documents({"user_id": user_id, "status": {"$ne": "donated"}})
        clean_count = db.wardrobe_items.count_documents({"user_id": user_id, "status": "clean"})
        laundry_count = db.wardrobe_items.count_documents({"user_id": user_id, "status": "laundry"})
        available_colours = sorted(
            {
                c
                for c in db.wardrobe_items.distinct("color_name", {"user_id": user_id})
                if isinstance(c, str) and c.strip()
            }
        )
        items = list(db.wardrobe_items.find(query).sort(sort_spec))
    except (PyMongoError, ConfigurationError):
        db_error = True

    filters_active = bool(q or f_category or f_colour or f_season or f_occasion or f_status != "active")

    return render_template(
        "wardrobe/index.html",
        items=items,
        total_count=total_count,
        clean_count=clean_count,
        laundry_count=laundry_count,
        available_colours=available_colours,
        categories=CATEGORIES,
        seasons=SEASONS,
        occasions=OCCASIONS,
        filters={"q": q, "category": f_category, "colour": f_colour, "season": f_season, "occasion": f_occasion, "status": f_status, "sort": sort_key},
        filters_active=filters_active,
        db_error=db_error,
        active_nav="wardrobe",
    )


@wardrobe_bp.route("/upload/analyze", methods=["POST"])
@login_required
def analyze_upload():
    """Analyze an uploaded JPG/PNG in memory using OpenCV k-means + optional MobileNetV2."""
    file_obj = request.files.get("image")
    if file_obj is None or not file_obj.filename:
        return jsonify({"ok": False, "error": "Please select an image file."}), 400

    ext = Path(file_obj.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        return jsonify({"ok": False, "error": "Only JPG and PNG images can be analyzed."}), 400

    raw = file_obj.read()
    if not raw or len(raw) > current_app.config["MAX_CONTENT_LENGTH"]:
        return jsonify({"ok": False, "error": "Image is empty or exceeds the size limit."}), 400

    try:
        with Image.open(BytesIO(raw)) as probe:
            if (probe.format or "").upper() not in ALLOWED_FORMATS:
                return jsonify({"ok": False, "error": "File contents must be a valid JPG or PNG."}), 400
            probe.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        return jsonify({"ok": False, "error": "Could not read this image."}), 400

    use_full_crop = str(request.form.get("cropped", "")).lower() in ("1", "true", "yes")
    existing_items: list[dict] = []
    try:
        user = get_current_user()
        existing_items = list(
            get_db().wardrobe_items.find(
                {"user_id": user["_id"], "image_dhash": {"$exists": True, "$ne": ""}},
                {"name": 1, "image_dhash": 1},
            )
        )
    except (PyMongoError, ConfigurationError):
        existing_items = []

    analysis = auto_tag_garment(
        raw,
        existing_items=existing_items,
        use_full_crop=use_full_crop,
    )

    return jsonify(
        {
            "ok": True,
            "verdict": analysis["verdict"],
            "title": analysis["title"],
            "warning": analysis["warning"],
            "actions": analysis["actions"],
            "confidence_ok": analysis["confidence_ok"],
            "margin": analysis["margin"],
            "dhash": analysis["dhash"],
            "quality": analysis["quality"],
            "imagenet": analysis["imagenet"],
            "color": analysis["color"],
            "classification": analysis["classification"],
            "suggested": analysis["suggested"],
        }
    )


@wardrobe_bp.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    user = get_current_user()
    if request.method == "POST":
        file_obj = request.files.get("image")
        meta, errors = _clean_item_metadata(request.form, default_name=_default_upload_name(file_obj))
        if errors:
            for msg in errors.values():
                flash(msg, "error")
            return redirect(url_for("wardrobe.upload"))

        saved = None
        try:
            saved = validate_and_save_image(
                file_obj,
                upload_folder=current_app.config["UPLOAD_FOLDER"],
                max_bytes=current_app.config["MAX_CONTENT_LENGTH"],
                use_blob_storage=current_app.config.get("USE_BLOB_STORAGE", False),
            )
            local_image = saved.get("local_image_file", saved["image_file"])
            full_path = safe_resolve_upload(current_app.config["UPLOAD_FOLDER"], local_image)
            colours = extract_dominant_colours(full_path, k=3) if full_path else None
            pred = predict_category(full_path) if full_path else {"available": False, "category": None, "confidence": None}
            image_dhash = ""
            if full_path:
                try:
                    from services.quality_service import _load_pil_rgb, compute_dhash

                    image_dhash = compute_dhash(_load_pil_rgb(full_path))
                except Exception:
                    image_dhash = ""

            now = utc_now()
            doc = {
                "user_id": user["_id"],
                **meta,
                "predicted_category": pred.get("category") if pred.get("available") else None,
                "prediction_confidence": pred.get("confidence") if pred.get("available") else None,
                "secondary_colors": colours.get("secondary_colors", []) if colours else [],
                "image_dhash": image_dhash,
                "image_file": saved["image_file"],
                "thumb_file": saved["thumb_file"],
                "width": saved["width"],
                "height": saved["height"],
                "wear_count": 0,
                "last_worn_at": None,
                "created_at": now,
                "updated_at": now,
            }
            get_db().wardrobe_items.insert_one(doc)
            cleanup_local_upload_files(current_app.config["UPLOAD_FOLDER"], saved)
            flash(f"Added “{doc['name']}” to your wardrobe.", "success")
            return redirect(url_for("wardrobe.index"))
        except ImageValidationError as exc:
            flash(str(exc), "error")
            return redirect(url_for("wardrobe.upload"))
        except ImageStorageError as exc:
            flash(str(exc), "error")
            return redirect(url_for("wardrobe.upload"))
        except (PyMongoError, ConfigurationError):
            if saved is not None:
                delete_item_files(current_app.config["UPLOAD_FOLDER"], saved)
            flash("Could not save item right now. Please try again.", "error")
            return redirect(url_for("wardrobe.upload"))

    return render_template(
        "wardrobe/upload.html",
        categories=CATEGORIES,
        seasons=SEASONS,
        occasions=OCCASIONS,
        colour_palette=sorted(COLOUR_HEX_MAP.items()),
        model_status=get_model_status(),
        active_nav="upload",
    )


@wardrobe_bp.route("/upload/api", methods=["POST"])
@login_required
def upload_api():
    """AJAX upload endpoint used by the drag-and-drop bulk upload queue."""
    user = get_current_user()
    file_obj = request.files.get("image")
    # Honour explicit user confirmation — never silently force category, colour, season, or occasion.
    meta, errors = _clean_item_metadata(request.form, default_name=_default_upload_name(file_obj))
    if errors:
        return jsonify({"ok": False, "errors": errors, "error": next(iter(errors.values()))}), 400

    try:
        saved = validate_and_save_image(
            file_obj,
            upload_folder=current_app.config["UPLOAD_FOLDER"],
            max_bytes=current_app.config["MAX_CONTENT_LENGTH"],
            use_blob_storage=current_app.config.get("USE_BLOB_STORAGE", False),
        )
    except ImageValidationError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except ImageStorageError as exc:
        current_app.logger.error("Upload storage error (%s).", exc.__class__.__name__)
        return jsonify({"ok": False, "error": str(exc)}), 503

    # Server-side perceptual hash + colour metadata (only fills secondary swatches, never overrides blank confirmation)
    local_image = saved.get("local_image_file", saved["image_file"])
    full_path = safe_resolve_upload(current_app.config["UPLOAD_FOLDER"], local_image)
    use_full_crop = str(request.form.get("cropped", "")).lower() in ("1", "true", "yes")
    extracted = extract_dominant_colours(full_path, k=3, use_full_crop=use_full_crop) if full_path else None
    secondary = _parse_secondary_colors(request.form.get("secondary_colors")) or (
        extracted.get("secondary_colors", []) if extracted else []
    )
    image_dhash = (request.form.get("image_dhash") or "").strip()[:32]
    if not image_dhash and full_path:
        try:
            from services.quality_service import _load_pil_rgb, compute_dhash

            image_dhash = compute_dhash(_load_pil_rgb(full_path))
        except Exception:
            image_dhash = ""

    # Honest AI metadata (None unless confidently detected by local model)
    pred_cat = (request.form.get("predicted_category") or "").strip().lower()
    if pred_cat not in CATEGORY_KEYS:
        pred_cat = None
    pred_conf = None
    raw_conf = request.form.get("prediction_confidence")
    if pred_cat and raw_conf:
        try:
            pred_conf = round(max(0.0, min(1.0, float(raw_conf))), 4)
        except ValueError:
            pred_conf = None

    try:
        now = utc_now()
        doc = {
            "user_id": user["_id"],
            **meta,
            "predicted_category": pred_cat,
            "prediction_confidence": pred_conf,
            "secondary_colors": secondary,
            "image_dhash": image_dhash,
            "image_file": saved["image_file"],
            "thumb_file": saved["thumb_file"],
            "width": saved["width"],
            "height": saved["height"],
            "wear_count": 0,
            "last_worn_at": None,
            "created_at": now,
            "updated_at": now,
        }
        res = get_db().wardrobe_items.insert_one(doc)
        cleanup_local_upload_files(current_app.config["UPLOAD_FOLDER"], saved)
        item_id = str(res.inserted_id)
        return (
            jsonify(
                {
                    "ok": True,
                    "id": item_id,
                    "name": doc["name"],
                    "category": doc["category"],
                    "color_name": doc["color_name"],
                    "color_hex": doc["color_hex"],
                    "secondary_colors": doc["secondary_colors"],
                    "thumb_url": url_for("wardrobe.serve_media", item_id=item_id, variant="thumb"),
                    "detail_url": url_for("wardrobe.detail", item_id=item_id),
                }
            ),
            201,
        )
    except (PyMongoError, ConfigurationError):
        delete_item_files(current_app.config["UPLOAD_FOLDER"], saved)
        return jsonify({"ok": False, "error": "Database error while saving garment."}), 500


@wardrobe_bp.route("/wardrobe/<item_id>")
@login_required
def detail(item_id: str):
    user = get_current_user()
    oid = to_object_id(item_id)
    if oid is None:
        abort(404)

    item = get_db().wardrobe_items.find_one({"_id": oid, "user_id": user["_id"]})
    if item is None:
        abort(404)

    price = item.get("price")
    wear_count = int(item.get("wear_count") or 0)
    cost_per_wear = round(price / wear_count, 2) if (price is not None and wear_count > 0) else None

    return render_template("wardrobe/detail.html", item=item, cost_per_wear=cost_per_wear, active_nav="wardrobe")


@wardrobe_bp.route("/wardrobe/<item_id>/edit", methods=["GET", "POST"])
@login_required
def edit(item_id: str):
    user = get_current_user()
    oid = to_object_id(item_id)
    if oid is None:
        abort(404)

    db = get_db()
    item = db.wardrobe_items.find_one({"_id": oid, "user_id": user["_id"]})
    if item is None:
        abort(404)

    errors: dict[str, str] = {}
    if request.method == "POST":
        meta, errors = _clean_item_metadata(request.form, default_name=item.get("name", "Garment"))
        if not errors:
            try:
                meta["updated_at"] = utc_now()
                db.wardrobe_items.update_one({"_id": oid, "user_id": user["_id"]}, {"$set": meta})
                flash("Garment updated.", "success")
                return redirect(url_for("wardrobe.detail", item_id=str(oid)))
            except (PyMongoError, ConfigurationError):
                errors["form"] = "Could not update item right now."
        item = {**item, **meta}

    return render_template(
        "wardrobe/edit.html",
        item=item,
        errors=errors,
        categories=CATEGORIES,
        seasons=SEASONS,
        occasions=OCCASIONS,
        colour_palette=sorted(COLOUR_HEX_MAP.items()),
        active_nav="wardrobe",
    )


@wardrobe_bp.route("/wardrobe/<item_id>/status", methods=["POST"])
@login_required
def toggle_status(item_id: str):
    user = get_current_user()
    oid = to_object_id(item_id)
    if oid is None:
        abort(404)

    db = get_db()
    item = db.wardrobe_items.find_one({"_id": oid, "user_id": user["_id"]})
    if item is None:
        abort(404)

    requested = (request.form.get("status") or "").strip().lower()
    if request.is_json:
        requested = (request.get_json(silent=True) or {}).get("status", "").strip().lower()

    new_status = requested if requested in ALLOWED_STATUSES else ("laundry" if item.get("status") == "clean" else "clean")
    db.wardrobe_items.update_one({"_id": oid, "user_id": user["_id"]}, {"$set": {"status": new_status, "updated_at": utc_now()}})

    wants_json = request.is_json or (
        request.accept_mimetypes.best == "application/json" and not request.accept_mimetypes.accept_html
    )
    if wants_json:
        return jsonify({"ok": True, "id": str(oid), "status": new_status})

    label = {"clean": "Clean & ready", "laundry": "In laundry", "donated": "Marked donated"}[new_status]
    flash(f"“{item.get('name', 'Item')}” → {label}.", "success")
    return redirect(request.referrer or url_for("wardrobe.detail", item_id=str(oid)))


@wardrobe_bp.route("/wardrobe/<item_id>/delete", methods=["POST"])
@login_required
def delete(item_id: str):
    user = get_current_user()
    oid = to_object_id(item_id)
    if oid is None:
        abort(404)

    db = get_db()
    item = db.wardrobe_items.find_one({"_id": oid, "user_id": user["_id"]})
    if item is None:
        abort(404)

    delete_item_files(current_app.config["UPLOAD_FOLDER"], item)
    db.wardrobe_items.delete_one({"_id": oid, "user_id": user["_id"]})
    flash(f"Deleted “{item.get('name', 'item')}” from your wardrobe.", "info")
    return redirect(url_for("wardrobe.index"))


@wardrobe_bp.route("/wardrobe/<item_id>/ai-tag", methods=["POST"])
@login_required
def ai_tag_item(item_id: str):
    """Re-run local AI tagging (MobileNetV2 + OpenCV) on an existing saved garment photo."""
    user = get_current_user()
    oid = to_object_id(item_id)
    if oid is None:
        return jsonify({"ok": False, "error": "Garment not found."}), 404

    item = get_db().wardrobe_items.find_one({"_id": oid, "user_id": user["_id"]})
    if item is None:
        return jsonify({"ok": False, "error": "Garment not found."}), 404

    try:
        path = safe_resolve_upload(current_app.config["UPLOAD_FOLDER"], item.get("image_file"))
    except ImageStorageError as exc:
        current_app.logger.error("Private image storage error (%s).", exc.__class__.__name__)
        return jsonify({"ok": False, "error": "Image storage is temporarily unavailable."}), 503
    if path is None:
        return jsonify({"ok": False, "error": "Image file missing."}), 404

    analysis = auto_tag_garment(path)
    return jsonify(
        {
            "ok": True,
            "verdict": analysis["verdict"],
            "title": analysis["title"],
            "warning": analysis["warning"],
            "actions": analysis["actions"],
            "color": analysis["color"],
            "classification": analysis["classification"],
            "suggested": analysis["suggested"],
        }
    )


@wardrobe_bp.route("/media/<item_id>")
@wardrobe_bp.route("/media/<item_id>/<variant>")
@login_required
def serve_media(item_id: str, variant: str = "full"):
    """Serve user-owned garment images securely from outside static/."""
    user = get_current_user()
    oid = to_object_id(item_id)
    if oid is None:
        abort(404)

    item = get_db().wardrobe_items.find_one({"_id": oid, "user_id": user["_id"]}, {"image_file": 1, "thumb_file": 1})
    if item is None:
        abort(404)

    field = "thumb_file" if variant == "thumb" else "image_file"
    try:
        path = safe_resolve_upload(current_app.config["UPLOAD_FOLDER"], item.get(field))
    except ImageStorageError as exc:
        current_app.logger.error("Private media storage error (%s).", exc.__class__.__name__)
        abort(503)
    if path is None:
        abort(404)

    resp = send_file(path, mimetype="image/jpeg", conditional=True)
    resp.headers["Cache-Control"] = "private, max-age=86400"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp
