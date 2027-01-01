"""StyleNest local AI intelligence service (zero external API keys required).

Combines the real trained MobileNetV2 garment classifier (`clothing_classifier.keras`),
OpenCV k-means dominant colour extraction, perceptual HSV analysis, and user feedback
learning to auto-tag garments, learn colour preferences, and power smart styling tips.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image

from services.classifier_service import predict_category
from services.color_service import extract_dominant_colours

NEUTRAL_COLOURS = {
    "black", "charcoal", "grey", "gray", "silver", "white",
    "ivory", "beige", "camel", "navy", "denim", "brown",
}
DARK_COLOURS = {"black", "charcoal", "navy", "burgundy", "plum", "brown", "olive"}
LIGHT_COLOURS = {"white", "ivory", "beige", "silver", "blush", "sky blue"}
WARM_ACCENTS = {"coral", "red", "burgundy", "orange", "marigold", "yellow", "pink", "blush"}
COOL_COLOURS = {"navy", "blue", "sky blue", "teal", "sage", "green", "olive", "purple", "plum", "denim"}

# Domain baselines per predicted garment category
CATEGORY_DEFAULTS: dict[str, dict[str, Any]] = {
    "shirt": {"warmth": 2, "formality": 4, "occasions": ["office", "casual"], "seasons": ["all-season"]},
    "t-shirt": {"warmth": 1, "formality": 1, "occasions": ["casual", "college"], "seasons": ["summer", "spring", "all-season"]},
    "trousers": {"warmth": 2, "formality": 4, "occasions": ["office", "casual"], "seasons": ["all-season"]},
    "jeans": {"warmth": 3, "formality": 2, "occasions": ["casual", "college", "travel"], "seasons": ["all-season"]},
    "jacket": {"warmth": 4, "formality": 3, "occasions": ["casual", "office", "travel"], "seasons": ["winter", "autumn"]},
    "dress": {"warmth": 2, "formality": 4, "occasions": ["party", "casual"], "seasons": ["spring", "summer"]},
    "footwear": {"warmth": 2, "formality": 3, "occasions": ["casual", "office", "travel"], "seasons": ["all-season"]},
    "accessory": {"warmth": 1, "formality": 3, "occasions": ["casual", "party"], "seasons": ["all-season"]},
}

CATEGORY_LABELS: dict[str, str] = {
    "shirt": "Shirt",
    "t-shirt": "T-Shirt",
    "trousers": "Trousers",
    "jeans": "Jeans",
    "jacket": "Jacket",
    "dress": "Dress",
    "footwear": "Footwear",
    "accessory": "Accessory",
}


def _infer_attributes(category: str | None, color_name: str | None) -> dict[str, Any]:
    """Infer clean garment title, occasions, seasons, warmth, and formality."""
    cat = (category or "").strip().lower()
    col = (color_name or "").strip()
    col_l = col.lower()

    base = CATEGORY_DEFAULTS.get(
        cat,
        {"warmth": 2, "formality": 2, "occasions": ["casual"], "seasons": ["all-season"]},
    )

    warmth = int(base["warmth"])
    formality = int(base["formality"])
    occasions = list(base["occasions"])
    seasons = list(base["seasons"])
    water_resistant = False

    if cat == "shirt":
        if col_l in {"white", "ivory", "navy", "black", "sky blue", "charcoal"}:
            formality = 4
            occasions = ["office", "casual"]
        elif col_l in WARM_ACCENTS:
            formality = 3
            occasions = ["casual", "party"]
    elif cat == "t-shirt":
        if col_l in {"black", "white", "charcoal", "navy"}:
            formality = 2
            occasions = ["casual", "college", "travel"]
        elif col_l in WARM_ACCENTS:
            seasons = ["summer", "spring"]
    elif cat == "trousers":
        if col_l in {"black", "charcoal", "navy", "beige", "camel"}:
            formality = 4
            occasions = ["office", "party", "casual"]
        elif col_l == "denim":
            formality = 2
            occasions = ["casual", "college", "travel"]
    elif cat == "jacket":
        if col_l in DARK_COLOURS:
            warmth = 4
            water_resistant = col_l in {"black", "charcoal", "navy", "olive"}
        elif col_l in LIGHT_COLOURS:
            warmth = 3
            seasons = ["spring", "autumn"]
        if col_l in {"black", "charcoal", "navy", "camel"}:
            formality = 4
            occasions = ["office", "casual", "travel"]
    elif cat == "dress":
        if col_l in {"burgundy", "plum", "black", "red", "marigold", "purple"}:
            formality = 4
            occasions = ["party", "festive", "wedding"]
            seasons = ["all-season"]
        elif col_l in LIGHT_COLOURS or col_l in {"blush", "pink", "sage", "sky blue"}:
            formality = 3
            occasions = ["casual", "party"]
            seasons = ["spring", "summer"]
    elif cat == "footwear":
        if col_l in {"black", "brown", "camel", "charcoal"}:
            formality = 4
            occasions = ["office", "casual", "party"]
        elif col_l == "white":
            formality = 2
            occasions = ["casual", "college", "travel"]

    # Adjust warmth slightly by colour depth
    if col_l in DARK_COLOURS and cat not in ("accessory",):
        warmth = min(5, warmth + (1 if cat == "jacket" and warmth < 4 else 0))
    elif col_l in LIGHT_COLOURS and warmth > 2:
        warmth = max(1, warmth - 1)

    # Clean human-readable garment title
    cat_label = CATEGORY_LABELS.get(cat, "Piece")
    name = f"{col} {cat_label}".strip() if col else f"New {cat_label}"

    return {
        "name": name[:80],
        "occasions": occasions,
        "seasons": seasons,
        "warmth_level": warmth,
        "formality": formality,
        "water_resistant": water_resistant,
    }


def auto_tag_garment(
    source: str | Path | bytes | Image.Image,
    existing_colors: dict[str, Any] | None = None,
    existing_prediction: dict[str, Any] | None = None,
    existing_items: list[dict[str, Any]] | None = None,
    use_full_crop: bool = False,
) -> dict[str, Any]:
    """Run local quality check + ImageNet non-clothing gate + clothing classifier + colour k-means.

    Honesty guarantee:
    - Never returns default 'Charcoal', 'casual', or 'all-season' values.
    - Seasons and occasions remain blank (optional) until the user chooses them.
    - When verdict is 'no_clothing' or 'uncertain', category, name, and colour are NOT preselected.
    """
    from services.quality_service import (
        _load_pil_rgb,
        build_verdict_and_warning,
        inspect_photo_quality,
        run_imagenet_gate,
    )

    colours = (
        existing_colors
        if existing_colors is not None
        else extract_dominant_colours(source, k=3, use_full_crop=use_full_crop)
    )
    quality = inspect_photo_quality(
        source,
        existing_items=existing_items,
        secondary_colors=(colours or {}).get("secondary_colors") or [],
        dominant_share=(colours or {}).get("dominant_share"),
    )

    try:
        rgb_img = _load_pil_rgb(source)
        imagenet = run_imagenet_gate(rgb_img)
    except Exception:
        imagenet = {
            "available": False,
            "apparel_score": 0.0,
            "non_clothing_score": 0.0,
            "strong_non_clothing": False,
            "soft_non_clothing": False,
            "top_object": None,
            "top_object_score": 0.0,
            "top_labels": [],
        }

    # Skip forcing the 7-class clothing classifier only when strong non-clothing or empty wall
    if quality.get("is_empty_wall") or imagenet.get("strong_non_clothing"):
        prediction = {
            "available": False,
            "category": None,
            "confidence": None,
            "top_k": [],
            "message": "No clothing detected.",
        }
    else:
        prediction = existing_prediction if existing_prediction is not None else predict_category(source)

    verdict_info = build_verdict_and_warning(quality, imagenet, prediction)
    is_confident = verdict_info["verdict"] == "ok" and bool(prediction.get("available"))

    raw_col_name = (colours or {}).get("color_name") or ""
    raw_col_hex = (colours or {}).get("color_hex") or ""
    pred_cat = prediction.get("category") if is_confident else None

    if is_confident and pred_cat:
        cat_label = CATEGORY_LABELS.get(pred_cat, pred_cat.title())
        suggested_col_name = "" if quality.get("is_patterned") else raw_col_name
        suggested_col_hex = "" if quality.get("is_patterned") else raw_col_hex
        suggested_name = f"{suggested_col_name} {cat_label}".strip() if suggested_col_name else ""
    else:
        suggested_col_name = ""
        suggested_col_hex = ""
        suggested_name = ""

    return {
        "verdict": verdict_info["verdict"],
        "title": verdict_info["title"],
        "warning": verdict_info["warning"],
        "actions": verdict_info["actions"],
        "confidence_ok": verdict_info["confidence_ok"],
        "margin": verdict_info["margin"],
        "dhash": quality.get("dhash", ""),
        "quality": quality,
        "imagenet": imagenet,
        "color": colours,
        "classification": prediction,
        "suggested": {
            "name": suggested_name,
            "category": pred_cat,
            "confidence": prediction.get("confidence") if prediction.get("available") else None,
            "top_k": prediction.get("top_k") or [],
            "color_name": suggested_col_name,
            "color_hex": suggested_col_hex,
            "secondary_colors": (colours or {}).get("secondary_colors") or [],
            "palette": (colours or {}).get("palette") or [],
            "occasions": [],
            "seasons": [],
            "warmth_level": None,
            "formality": None,
            "water_resistant": False,
        },
    }


def infer_smart_occasion(
    user: dict | None = None,
    weather: dict | None = None,
    now: datetime | None = None,
) -> str:
    """Automatically choose the most relevant default occasion without asking the user."""
    dt = now or datetime.now()
    prefs = (user or {}).get("style_preferences") or {}
    saved_occs = [str(o).lower() for o in (prefs.get("occasions") or []) if o]

    # Weekend -> favour casual/party if saved, else casual
    if dt.weekday() >= 5:
        if dt.hour >= 18 and "party" in saved_occs:
            return "party"
        return "casual"

    # Weekday evening -> casual
    if dt.hour >= 18:
        return "party" if "party" in saved_occs and dt.weekday() == 4 else "casual"

    # Weekday daytime -> respect saved preference first
    for pref in ("office", "college", "casual"):
        if pref in saved_occs:
            return pref
    if saved_occs:
        return saved_occs[0]
    return "casual"


def learn_colour_preferences(
    feedback_docs: list[dict] | None,
    items_by_id: dict[str, dict] | None,
) -> dict[str, float]:
    """Learn user colour affinity (-1.0 to +1.0) from historical outfit likes & dislikes."""
    if not feedback_docs or not items_by_id:
        return {}
    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    for fb in feedback_docs:
        rating = 1.0 if int(fb.get("rating") or 0) > 0 else -1.0
        for iid in (fb.get("item_ids") or []):
            doc = items_by_id.get(str(iid))
            if not doc:
                continue
            cname = (doc.get("color_name") or "").strip().lower()
            if not cname:
                continue
            totals[cname] = totals.get(cname, 0.0) + rating
            counts[cname] = counts.get(cname, 0) + 1

    affinities: dict[str, float] = {}
    for cname, total in totals.items():
        avg = total / max(1, counts.get(cname, 1))
        affinities[cname] = max(-1.0, min(1.0, avg))
    return affinities


def build_ai_styling_tip(outfit: dict, weather: dict | None = None) -> str:
    """Produce one concise, actionable styling tip tailored to the outfit & live forecast."""
    items = outfit.get("items") or []
    cats = {i.get("category") for i in items}
    has_jacket = "jacket" in cats
    has_water_res = any(bool(i.get("water_resistant")) for i in items)

    if weather and weather.get("available"):
        temp_c = float(weather.get("temp_c", 22.0))
        if weather.get("is_rainy") and not has_water_res:
            return "Rain in the forecast. Pair with a waterproof layer or umbrella."
        if temp_c <= 15 and not has_jacket:
            return f"Chilly {round(temp_c)}°C out. Toss on a jacket for extra warmth."
        if temp_c >= 30 and has_jacket:
            return f"Warm {round(temp_c)}°C day. You can skip the outer layer indoors."
        if temp_c <= 20 and has_jacket:
            return f"Great layered pick for {round(temp_c)}°C weather."

    # Rotation tip
    never_worn = [i for i in items if not i.get("wear_count")]
    if never_worn:
        return f"Gives your unworn {never_worn[0].get('name', 'piece')} a fresh outing today."

    breakdown = outfit.get("breakdown") or {}
    if int(breakdown.get("colour") or 0) >= 24:
        return "High colour harmony. Keep accessories minimal so the look stays crisp."
    if int(breakdown.get("feedback") or 0) > 0:
        return "Matched to colours and pieces you've liked before."
    return "Clean, balanced combination ready to wear straight from your closet."


def suggest_closet_tip(items: list[dict]) -> str | None:
    """Return a single concise AI closet insight based on real wardrobe composition."""
    active = [i for i in items if (i.get("status") or "clean").lower() != "donated"]
    if len(active) < 2:
        return None

    counts = Counter(i.get("category") for i in active)
    tops = counts["shirt"] + counts["t-shirt"]
    bottoms = counts["trousers"] + counts["jeans"]
    dresses = counts["dress"]
    neutrals = sum(1 for i in active if (i.get("color_name") or "").strip().lower() in NEUTRAL_COLOURS)

    if tops >= 2 and bottoms == 0 and dresses == 0:
        return "Add 1 pair of neutral trousers or jeans to unlock instant daily outfits."
    if bottoms >= 2 and tops == 0 and dresses == 0:
        return "Add 1 to 2 tops (shirt or t-shirt) to start generating matched outfits."
    if tops >= 4 and bottoms <= 1:
        return "Adding one more neutral bottom will multiply your outfit combinations."
    if counts["jacket"] == 0 and len(active) >= 5:
        return "One versatile jacket (black, navy, or camel) will cover cool & rainy days."
    if len(active) >= 5 and neutrals / len(active) < 0.35:
        return "A crisp neutral staple (white, black, or navy) will tie your bold colours together."
    laundry = sum(1 for i in active if (i.get("status") or "clean").lower() == "laundry")
    if laundry >= max(2, len(active) // 2):
        return f"{laundry} pieces are in laundry. Mark clean ones back in to refresh your picks."
    unworn = sum(1 for i in active if not i.get("wear_count"))
    if unworn >= 3:
        return f"{unworn} pieces haven't been worn yet. StyleNest is prioritizing them in Outfits."
    return None
