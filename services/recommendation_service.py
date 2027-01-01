"""Rule-based outfit recommendation engine with transparent scoring & explanations.

Scores every candidate outfit across:
  - Colour harmony (25 pts)
  - Weather fit (20 pts)
  - Occasion fit (20 pts)
  - Season fit (10 pts)
  - User style preferences (10 pts)
  - Recency & rotation (10 pts)
  - Like / dislike feedback adjustment (5 pts, clamped cleanly)
Strictly excludes garments marked `laundry` or `donated`.
"""

from __future__ import annotations

import colorsys
import itertools
import random
from datetime import datetime, timezone
from typing import Any

NEUTRAL_NAMES = {
    "black",
    "charcoal",
    "grey",
    "gray",
    "silver",
    "white",
    "ivory",
    "beige",
    "camel",
    "navy",
    "denim",
    "brown",
}

OCCASION_FORMALITY = {
    "gym": (1, 1),
    "casual": (1, 3),
    "college": (1, 3),
    "travel": (1, 3),
    "office": (3, 5),
    "party": (3, 5),
    "festive": (3, 5),
    "wedding": (4, 5),
}

TOP_CATS = {"shirt", "t-shirt"}
BOTTOM_CATS = {"trousers", "jeans"}


def current_season(now: datetime | None = None) -> str:
    month = (now or datetime.now(timezone.utc)).month
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4):
        return "spring"
    if month in (5, 6):
        return "summer"
    if month in (7, 8, 9):
        return "monsoon"
    return "autumn"


def _hex_to_hsl(hex_code: str) -> tuple[float, float, float]:
    h = (hex_code or "#8A8591").lstrip("#")
    if len(h) != 6:
        return (0.0, 0.0, 0.5)
    try:
        r, g, b = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
    except ValueError:
        return (0.0, 0.0, 0.5)
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    return (hue * 360.0, sat, light)


def score_colour_harmony(items: list[dict]) -> tuple[int, str]:
    """Score colour harmony from 0 to 25 and return a concise explanation."""
    if len(items) <= 1:
        return 18, "Single piece baseline palette."

    hues = []
    neutral_count = 0
    for it in items:
        cname = (it.get("color_name") or "").strip().lower()
        h, s, l = _hex_to_hsl(it.get("color_hex") or "#8A8591")
        if cname in NEUTRAL_NAMES or s < 0.16 or l < 0.16 or l > 0.9:
            neutral_count += 1
        else:
            hues.append(h)

    if not hues:
        return 24, "Timeless all-neutral tonal palette pairs effortlessly."
    if len(hues) == 1:
        return 24, f"Anchored neutral tones let your {items[0].get('color_name', 'accent')} piece stand out."

    # Check pairwise hue wheel distances for non-neutral garments
    diffs = []
    for a, b in itertools.combinations(hues, 2):
        d = abs(a - b) % 360.0
        diffs.append(min(d, 360.0 - d))
    max_diff = max(diffs)
    min_diff = min(diffs)

    if max_diff <= 22:
        return 23, "Cohesive monochromatic harmony across similar hues."
    if max_diff <= 52:
        return 22, "Smooth analogous colour pairing keeps the look balanced."
    if any(150 <= d <= 180 for d in diffs):
        return 25, "Strong complementary contrast balanced by clean silhouettes."
    if any(105 <= d <= 140 for d in diffs) and neutral_count >= 1:
        return 21, "Energetic triadic accents grounded by a neutral anchor."
    if min_diff >= 65 and neutral_count == 0 and len(hues) >= 3:
        return 13, "Bold multi-accent mix. Adding a neutral layer could soften it."
    return 18, "Pleasant everyday colour combination."


def score_weather_fit(items: list[dict], weather: dict | None) -> tuple[int, str]:
    """Score weather compatibility from 0 to 20 based on Open-Meteo conditions."""
    if not weather or not weather.get("available"):
        return 15, "Neutral weather score (live forecast unavailable)."

    temp_c = float(weather.get("temp_c", 22.0))
    is_rainy = bool(weather.get("is_rainy", False))
    wind_kmh = float(weather.get("wind_kmh", 0.0))

    avg_warmth = sum(int(i.get("warmth_level") or 2) for i in items) / max(1, len(items))
    has_jacket = any(i.get("category") == "jacket" for i in items)
    has_water_res = any(bool(i.get("water_resistant")) for i in items)

    if temp_c <= 14:
        target = 4.2
        layer_bonus = 2 if has_jacket else -3
        note = f"Cool {round(temp_c)}°C weather favours warmer layers"
    elif temp_c <= 22:
        target = 2.7
        layer_bonus = 1 if has_jacket else 0
        note = f"Mild {round(temp_c)}°C weather fits mid-weight pieces"
    elif temp_c <= 29:
        target = 1.9
        layer_bonus = -2 if has_jacket else 1
        note = f"Warm {round(temp_c)}°C weather favours breathable layers"
    else:
        target = 1.2
        layer_bonus = -4 if has_jacket else 2
        note = f"Hot {round(temp_c)}°C weather calls for light, airy fabrics"

    raw = 18 - abs(avg_warmth - target) * 4.2 + layer_bonus
    if is_rainy:
        if has_water_res:
            raw += 2
            note += " and includes rain-ready protection"
        else:
            raw -= 2
            note += " (consider adding a water-resistant layer)"
    elif wind_kmh >= 25 and has_jacket:
        raw += 1
        note += " for breezy winds"

    score = int(max(0, min(20, round(raw))))
    return score, note + "."


def score_occasion_fit(items: list[dict], occasion: str) -> tuple[int, str]:
    occ = (occasion or "casual").strip().lower()
    tagged_matches = 0
    untagged_count = 0
    weighted_sum = 0.0
    for i in items:
        occs = [str(o).strip().lower() for o in (i.get("occasions") or []) if str(o).strip()]
        if not occs:
            untagged_count += 1
            weighted_sum += 0.55
        elif occ in occs:
            tagged_matches += 1
            weighted_sum += 1.0
    ratio = weighted_sum / max(1, len(items))

    lo, hi = OCCASION_FORMALITY.get(occ, (1, 5))
    avg_form = sum(int(i.get("formality") or 2) for i in items) / max(1, len(items))
    form_pen = 0.0
    if avg_form < lo:
        form_pen = (lo - avg_form) * 3.0
    elif avg_form > hi:
        form_pen = (avg_form - hi) * 2.5

    score = int(max(0, min(20, round(ratio * 16 + 4 - form_pen))))
    if tagged_matches == len(items):
        note = f"Every piece is tagged for {occ}."
    elif tagged_matches > 0 and untagged_count > 0:
        note = f"{tagged_matches}/{len(items)} tagged for {occ}; remaining pieces open to any occasion."
    elif tagged_matches > 0:
        note = f"{tagged_matches}/{len(items)} pieces match your {occ} occasion."
    elif untagged_count == len(items):
        note = f"Flexible outfit for {occ} (occasions left blank)."
    else:
        note = f"Flexible fallback pairing for {occ}."
    return score, note


def score_season_fit(items: list[dict], season: str | None = None) -> tuple[int, str]:
    active_season = (season or current_season()).lower()
    weighted_sum = 0.0
    untagged_count = 0
    for i in items:
        seasons = [str(s).strip().lower() for s in (i.get("seasons") or []) if str(s).strip()]
        if not seasons:
            untagged_count += 1
            weighted_sum += 0.6
        elif active_season in seasons or "all-season" in seasons:
            weighted_sum += 1.0
    score = int(round((weighted_sum / max(1, len(items))) * 10))
    if untagged_count == len(items):
        return score, f"Neutral season score for {active_season} (season left blank)."
    return score, f"Season-aligned for {active_season}." if score >= 8 else f"Mixed seasonality for {active_season}."


def score_preferences(items: list[dict], user: dict | None, occasion: str) -> tuple[int, str]:
    prefs = (user or {}).get("style_preferences") or {}
    pref_colours = {c.lower() for c in (prefs.get("colours") or [])}
    pref_occasions = {o.lower() for o in (prefs.get("occasions") or [])}

    score = 5
    notes = []
    colour_hits = sum(1 for i in items if (i.get("color_name") or "").lower() in pref_colours)
    if colour_hits:
        score += min(4, colour_hits * 2)
        notes.append("matches your preferred colours")
    if occasion.lower() in pref_occasions:
        score += 1
        notes.append("matches a favourite occasion")

    score = max(0, min(10, score))
    reason = ("Style profile: " + " and ".join(notes) + ".") if notes else "Open preference baseline."
    return score, reason


def score_recency(items: list[dict], now: datetime | None = None) -> tuple[int, str]:
    ref = now or datetime.now(timezone.utc)
    ages = []
    never_worn = 0
    for it in items:
        last = it.get("last_worn_at")
        if last is None:
            never_worn += 1
            ages.append(45)
        else:
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            ages.append(max(0, (ref - last).days))

    avg_age = sum(ages) / max(1, len(ages))
    if avg_age <= 1:
        return 2, "Recently worn pieces. Consider rotating."
    if avg_age <= 4:
        return 6, "Moderate rotation spacing."
    if never_worn > 0:
        return 10, f"Includes {never_worn} fresh unworn piece{'s' if never_worn > 1 else ''}!"
    return 9, f"Well-rested items (avg {round(avg_age)} days since last wear)."


def score_feedback(
    items: list[dict],
    feedback_docs: list[dict],
    occasion: str,
    colour_affinities: dict[str, float] | None = None,
) -> tuple[int, str]:
    if not feedback_docs and not colour_affinities:
        return 0, ""

    item_ids = {str(i["_id"]) for i in items if i.get("_id") is not None}
    delta = 0.0
    for fb in feedback_docs or []:
        fb_items = {str(x) for x in (fb.get("item_ids") or [])}
        overlap = len(item_ids & fb_items)
        if not overlap:
            continue
        rating = 1 if int(fb.get("rating") or 0) > 0 else -1
        weight = 2.0 if overlap >= 2 else 1.0
        if (fb.get("occasion") or "").lower() == (occasion or "").lower():
            weight += 0.5
        delta += rating * weight

    colour_boost = 0.0
    if colour_affinities:
        vals = [
            colour_affinities[(i.get("color_name") or "").strip().lower()]
            for i in items
            if (i.get("color_name") or "").strip().lower() in colour_affinities
        ]
        if vals:
            colour_boost = (sum(vals) / len(vals)) * 2.5
            delta += colour_boost

    clamped = int(max(-8, min(8, round(delta))))
    if clamped > 0:
        if colour_boost >= 1.0 and clamped == round(colour_boost):
            return clamped, f"Boosted (+{clamped}) for colours you consistently like."
        return clamped, f"Boosted (+{clamped}) from outfits you previously liked."
    if clamped < 0:
        return clamped, f"Adjusted ({clamped}) based on past dislikes."
    return 0, ""


def score_outfit(
    items: list[dict],
    occasion: str = "casual",
    weather: dict | None = None,
    user: dict | None = None,
    feedback_docs: list[dict] | None = None,
    season: str | None = None,
    colour_affinities: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Score a specific list of garments and build human-readable 'Why this outfit' bullets."""
    from services.ai_service import build_ai_styling_tip

    c_pts, c_why = score_colour_harmony(items)
    w_pts, w_why = score_weather_fit(items, weather)
    o_pts, o_why = score_occasion_fit(items, occasion)
    s_pts, s_why = score_season_fit(items, season)
    p_pts, p_why = score_preferences(items, user, occasion)
    r_pts, r_why = score_recency(items)
    f_pts, f_why = score_feedback(items, feedback_docs or [], occasion, colour_affinities=colour_affinities)

    total = max(0, min(100, c_pts + w_pts + o_pts + s_pts + p_pts + r_pts + 3 + f_pts))
    reasons = [c_why, w_why, o_why, r_why]
    if f_why:
        reasons.append(f_why)

    result = {
        "score": int(total),
        "breakdown": {
            "colour": c_pts,
            "weather": w_pts,
            "occasion": o_pts,
            "season": s_pts,
            "preferences": p_pts,
            "recency": r_pts,
            "feedback": f_pts,
        },
        "reasons": reasons,
        "item_ids": [str(i["_id"]) for i in items if i.get("_id") is not None],
        "items": items,
        "occasion": occasion,
    }
    result["ai_tip"] = build_ai_styling_tip(result, weather=weather)
    return result


def _generate_candidate_sets(clean_items: list[dict], locked_item: dict | None = None, max_candidates: int = 80) -> list[list[dict]]:
    tops = [i for i in clean_items if i.get("category") in TOP_CATS]
    bottoms = [i for i in clean_items if i.get("category") in BOTTOM_CATS]
    dresses = [i for i in clean_items if i.get("category") == "dress"]
    jackets = [i for i in clean_items if i.get("category") == "jacket"]
    footwear = [i for i in clean_items if i.get("category") == "footwear"]
    accessories = [i for i in clean_items if i.get("category") == "accessory"]

    locked_id = str(locked_item["_id"]) if locked_item else None
    combos: list[list[dict]] = []

    def add_combo(base: list[dict]):
        # Attach optional jacket / footwear / accessory deterministically without blowing up combos
        if locked_item:
            lcat = locked_item.get("category")
            if lcat == "jacket" and locked_item not in base:
                base = base + [locked_item]
            elif lcat == "footwear" and locked_item not in base:
                base = base + [locked_item]
            elif lcat == "accessory" and locked_item not in base:
                base = base + [locked_item]

        if footwear and not any(x.get("category") == "footwear" for x in base):
            base = base + [footwear[len(combos) % len(footwear)]]
        if jackets and not any(x.get("category") == "jacket" for x in base) and len(combos) % 2 == 0:
            base = base + [jackets[len(combos) % len(jackets)]]
        if accessories and not any(x.get("category") == "accessory" for x in base) and len(combos) % 3 == 0:
            base = base + [accessories[len(combos) % len(accessories)]]

        if locked_id and not any(str(x["_id"]) == locked_id for x in base):
            return
        combos.append(base)

    # Top + Bottom combinations
    for t in tops:
        for b in bottoms:
            if locked_item and locked_item.get("category") in TOP_CATS and str(t["_id"]) != locked_id:
                continue
            if locked_item and locked_item.get("category") in BOTTOM_CATS and str(b["_id"]) != locked_id:
                continue
            if locked_item and locked_item.get("category") == "dress":
                continue
            add_combo([t, b])
            if len(combos) >= max_candidates:
                return combos

    # Dress combinations
    for d in dresses:
        if locked_item and locked_item.get("category") in (TOP_CATS | BOTTOM_CATS):
            continue
        if locked_item and locked_item.get("category") == "dress" and str(d["_id"]) != locked_id:
            continue
        add_combo([d])
        if len(combos) >= max_candidates:
            return combos

    return combos


def recommend_outfits(
    items: list[dict],
    occasion: str = "casual",
    weather: dict | None = None,
    user: dict | None = None,
    feedback_docs: list[dict] | None = None,
    locked_item_id: str | None = None,
    surprise: bool = False,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Generate and rank clean outfit suggestions from a user's wardrobe."""
    # Strictly exclude laundry & donated items
    clean_items = [
        i for i in items if (i.get("status") or "clean").lower() == "clean"
    ]
    if not clean_items:
        return []

    locked_item = None
    if locked_item_id:
        locked_item = next((i for i in clean_items if str(i["_id"]) == str(locked_item_id)), None)
        if locked_item is None:
            return []

    candidates = _generate_candidate_sets(clean_items, locked_item=locked_item)
    if not candidates:
        return []

    from services.ai_service import learn_colour_preferences

    items_by_id = {str(i["_id"]): i for i in items if i.get("_id") is not None}
    colour_affinities = learn_colour_preferences(feedback_docs or [], items_by_id)

    scored = [
        score_outfit(
            combo,
            occasion=occasion,
            weather=weather,
            user=user,
            feedback_docs=feedback_docs,
            colour_affinities=colour_affinities,
        )
        for combo in candidates
    ]
    scored.sort(key=lambda r: r["score"], reverse=True)

    # Deduplicate by exact item ID set
    unique: list[dict[str, Any]] = []
    seen_sets: set[frozenset[str]] = set()
    for entry in scored:
        key = frozenset(entry["item_ids"])
        if key in seen_sets:
            continue
        seen_sets.add(key)
        unique.append(entry)

    if surprise and len(unique) > 1:
        pool = unique[: min(len(unique), max(limit * 2, 8))]
        rng = random.SystemRandom()
        weights = [max(1, e["score"] - 30) for e in pool]
        chosen: list[dict[str, Any]] = []
        remaining = list(zip(pool, weights))
        while remaining and len(chosen) < limit:
            total_w = sum(w for _, w in remaining)
            pick = rng.uniform(0, total_w)
            acc = 0.0
            for idx, (item, w) in enumerate(remaining):
                acc += w
                if pick <= acc:
                    chosen.append(item)
                    remaining.pop(idx)
                    break
        return chosen

    return unique[:limit]
