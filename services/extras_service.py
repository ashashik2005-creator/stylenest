"""Stage 7 extra features: gap analysis, cost per wear, sustainability, packing list & collage PNG."""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from services.image_service import safe_resolve_upload

TOP_CATS = {"shirt", "t-shirt"}
BOTTOM_CATS = {"trousers", "jeans"}


def _as_utc_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc).date()
        return value.astimezone(timezone.utc).date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and len(value) >= 10:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def compute_cost_per_wear_summary(items: list[dict]) -> dict[str, Any]:
    """Compute real cost-per-wear metrics solely from items with a recorded price."""
    active = [i for i in items if (i.get("status") or "clean") != "donated"]
    priced = [i for i in active if i.get("price") is not None and float(i.get("price") or 0) > 0]

    total_value = round(sum(float(i["price"]) for i in priced), 2)
    rows: list[dict[str, Any]] = []
    for item in priced:
        price = float(item["price"])
        wears = int(item.get("wear_count") or 0)
        cpw = round(price / wears, 2) if wears > 0 else price
        rows.append(
            {
                "item": item,
                "price": price,
                "wear_count": wears,
                "cost_per_wear": cpw,
                "has_wears": wears > 0,
            }
        )

    worn_rows = [r for r in rows if r["has_wears"]]
    avg_cpw = round(sum(r["cost_per_wear"] for r in worn_rows) / len(worn_rows), 2) if worn_rows else None
    best_value = sorted(worn_rows, key=lambda r: (r["cost_per_wear"], -r["wear_count"]))[:5]
    needs_wears = sorted(rows, key=lambda r: (-r["cost_per_wear"], r["wear_count"]))[:5]

    return {
        "priced_count": len(priced),
        "total_active": len(active),
        "total_value": total_value,
        "avg_cost_per_wear": avg_cpw,
        "best_value": best_value,
        "needs_wears": needs_wears,
    }


def analyze_wardrobe_gaps(items: list[dict]) -> list[dict[str, str]]:
    """Detect real wardrobe coverage gaps across categories, occasions, and weather."""
    active = [i for i in items if (i.get("status") or "clean") != "donated"]
    if not active:
        return [
            {
                "severity": "high",
                "title": "Wardrobe is empty",
                "detail": "Upload a few tops, bottoms, and footwear to unlock personalised gap analysis.",
                "category_hint": "",
            }
        ]

    cats = {str(i.get("category") or "").lower() for i in active}
    clean = [i for i in active if (i.get("status") or "clean") == "clean"]
    top_count = sum(1 for i in clean if i.get("category") in TOP_CATS)
    bottom_count = sum(1 for i in clean if i.get("category") in BOTTOM_CATS)
    has_dress = "dress" in cats

    gaps: list[dict[str, str]] = []

    if top_count < 3 and not has_dress:
        gaps.append(
            {
                "severity": "high",
                "title": "Low everyday tops",
                "detail": f"Only {top_count} clean shirt/T-shirt piece(s) ready. Aim for 3 to 5 versatile tops for rotation.",
                "category_hint": "shirt",
            }
        )

    if bottom_count < 2 and not has_dress:
        gaps.append(
            {
                "severity": "high",
                "title": "Limited bottoms",
                "detail": f"Only {bottom_count} clean trouser/jeans piece(s) ready. Adding a second pair doubles outfit options.",
                "category_hint": "trousers",
            }
        )

    has_footwear = "footwear" in cats
    has_formal_footwear = any(
        i.get("category") == "footwear"
        and (
            int(i.get("formality") or 2) >= 3
            or any(o in {"office", "wedding", "festive", "party"} for o in (i.get("occasions") or []))
        )
        for i in active
    )
    if not has_footwear:
        gaps.append(
            {
                "severity": "high",
                "title": "No footwear logged",
                "detail": "Add at least one everyday pair and one dressier pair so outfits score cleanly end-to-end.",
                "category_hint": "footwear",
            }
        )
    elif not has_formal_footwear:
        gaps.append(
            {
                "severity": "medium",
                "title": "No formal footwear",
                "detail": "You have shoes, but none tagged for office, festive, party, or wedding (formality 3+).",
                "category_hint": "footwear",
            }
        )

    has_jacket = "jacket" in cats
    has_warm_layer = any(int(i.get("warmth_level") or 2) >= 3 for i in active)
    if not has_jacket or not has_warm_layer:
        gaps.append(
            {
                "severity": "medium",
                "title": "Missing cool-weather layer",
                "detail": "Add a jacket, blazer, or sweater (warmth 3+) for cooler evenings, winter, or travel.",
                "category_hint": "jacket",
            }
        )

    has_rain = any(bool(i.get("water_resistant")) or "monsoon" in (i.get("seasons") or []) for i in active)
    if not has_rain:
        gaps.append(
            {
                "severity": "tip",
                "title": "No rain-ready piece",
                "detail": "Tag a water-resistant jacket or footwear for rainy forecasts and monsoon commutes.",
                "category_hint": "jacket",
            }
        )

    has_festive = any(
        any(o in {"festive", "wedding"} for o in (i.get("occasions") or []))
        for i in active
    )
    if not has_festive:
        gaps.append(
            {
                "severity": "tip",
                "title": "No festive or wedding wear",
                "detail": "No garments are tagged for festive or wedding occasions yet.",
                "category_hint": "",
            }
        )

    has_accessory = "accessory" in cats
    if not has_accessory:
        gaps.append(
            {
                "severity": "tip",
                "title": "No accessories",
                "detail": "Adding watches, belts, scarves, hats, or bags lifts harmony and outfit variety.",
                "category_hint": "accessory",
            }
        )

    has_jeans = "jeans" in cats
    if not has_jeans and "trousers" in cats:
        gaps.append(
            {
                "severity": "tip",
                "title": "No denim jeans",
                "detail": "A classic pair of jeans pairs effortlessly across college, casual, and travel days.",
                "category_hint": "jeans",
            }
        )

    return gaps


def compute_sustainability_score(
    items: list[dict],
    stale_days: int = 45,
    today: date | None = None,
) -> dict[str, Any]:
    """Compute a transparent 0–100 wardrobe sustainability score and donate suggestions."""
    ref = today or datetime.now(timezone.utc).date()
    active = [i for i in items if (i.get("status") or "clean") != "donated"]
    donated = [i for i in items if (i.get("status") or "clean") == "donated"]

    if not active and not donated:
        return {
            "score": 0,
            "grade": "Start closet",
            "pillars": {
                "utilization": 0,
                "wear_depth": 0,
                "rotation": 0,
                "circularity": 0,
            },
            "donate_suggestions": [],
            "donated_items": [],
            "active_count": 0,
            "donated_count": 0,
        }

    total = len(active) or 1
    worn_count = sum(1 for i in active if int(i.get("wear_count") or 0) > 0)
    util_ratio = worn_count / total
    avg_wears = sum(int(i.get("wear_count") or 0) for i in active) / total

    fresh_count = 0
    donate_suggestions: list[dict[str, Any]] = []
    for item in active:
        wears = int(item.get("wear_count") or 0)
        last_worn = _as_utc_date(item.get("last_worn_at"))
        created = _as_utc_date(item.get("created_at"))
        age_days = max(0, (ref - created).days) if created else 0

        if last_worn is not None and (ref - last_worn).days < stale_days:
            fresh_count += 1
        elif wears == 0 and age_days < 30:
            # Give newly added pieces a 30-day grace window
            fresh_count += 1

        if last_worn is not None and (ref - last_worn).days >= 60:
            gap = (ref - last_worn).days
            donate_suggestions.append(
                {
                    "item": item,
                    "reason": f"Unused for {gap} days. Consider donating or restyling.",
                    "days_idle": gap,
                }
            )
        elif wears == 0 and age_days >= 30:
            donate_suggestions.append(
                {
                    "item": item,
                    "reason": f"Added {age_days} days ago and never worn yet.",
                    "days_idle": age_days,
                }
            )

    donate_suggestions.sort(key=lambda s: -s["days_idle"])

    p_util = round(util_ratio * 35)
    p_depth = round(min(1.0, avg_wears / 10.0) * 25)
    p_rot = round((fresh_count / total) * 25)
    unused_ratio = min(1.0, len(donate_suggestions) / total)
    p_circ = round(max(0.0, (1.0 - unused_ratio * 0.7)) * 12) + (3 if donated else 0)
    score = max(0, min(100, p_util + p_depth + p_rot + p_circ))

    if score >= 80:
        grade = "Circular Champion"
    elif score >= 60:
        grade = "Well Balanced"
    elif score >= 40:
        grade = "Growing Rotation"
    else:
        grade = "Refresh Needed"

    return {
        "score": score,
        "grade": grade,
        "avg_wears": round(avg_wears, 1),
        "pillars": {
            "utilization": p_util,
            "wear_depth": p_depth,
            "rotation": p_rot,
            "circularity": min(15, p_circ),
        },
        "donate_suggestions": donate_suggestions[:10],
        "donated_items": donated,
        "active_count": len(active),
        "donated_count": len(donated),
    }


def build_trip_packing_list(
    items: list[dict],
    forecast: dict[str, Any],
    days: int = 3,
    occasion: str = "travel",
) -> dict[str, Any]:
    """Build a weather-aware capsule packing checklist from clean wardrobe items."""
    n_days = max(1, min(14, int(days or 3)))
    clean = [i for i in items if (i.get("status") or "clean") == "clean"]

    forecast_days = (forecast.get("days") or []) if forecast.get("available") else []
    avg_hi = (
        sum(float(d.get("high_c", 24)) for d in forecast_days) / len(forecast_days)
        if forecast_days
        else 24.0
    )
    min_lo = min((float(d.get("low_c", 18)) for d in forecast_days), default=18.0)
    has_rain = any(bool(d.get("is_rainy")) for d in forecast_days)
    is_cool = min_lo <= 17.0 or avg_hi <= 21.0
    is_hot = avg_hi >= 30.0

    def _score_for_trip(item: dict) -> float:
        score = 0.0
        occs = set(item.get("occasions") or [])
        if occasion in occs:
            score += 4.0
        if "travel" in occs or "casual" in occs:
            score += 2.0
        warmth = int(item.get("warmth_level") or 2)
        if is_cool and warmth >= 3:
            score += 3.0
        elif is_hot and warmth <= 2:
            score += 3.0
        if has_rain and item.get("water_resistant"):
            score += 3.5
        # Slightly favour well-loved staples
        score += min(2.0, int(item.get("wear_count") or 0) * 0.2)
        return score

    def _pick(cats: set[str], count: int) -> list[dict]:
        pool = [i for i in clean if i.get("category") in cats]
        pool.sort(key=lambda i: (-_score_for_trip(i), str(i.get("name") or "")))
        return pool[:count]

    tops_needed = min(n_days + 1, 7)
    bottoms_needed = max(1, min(math.ceil(n_days / 2), 4))
    jackets_needed = 2 if (is_cool and n_days >= 5) else (1 if (is_cool or has_rain) else 1)
    shoes_needed = 2 if n_days >= 4 else 1

    groups = [
        {"title": "Tops", "suggested": tops_needed, "items": _pick(TOP_CATS, tops_needed)},
        {"title": "Bottoms", "suggested": bottoms_needed, "items": _pick(BOTTOM_CATS, bottoms_needed)},
        {"title": "Dresses / One-piece", "suggested": 1, "items": _pick({"dress"}, 1 if n_days < 4 else 2)},
        {"title": "Layers & Outerwear", "suggested": jackets_needed, "items": _pick({"jacket"}, jackets_needed)},
        {"title": "Footwear", "suggested": shoes_needed, "items": _pick({"footwear"}, shoes_needed)},
        {"title": "Accessories", "suggested": 2, "items": _pick({"accessory"}, 2)},
    ]
    # Keep empty groups only when essential (tops/bottoms/footwear)
    filtered_groups = [
        g for g in groups if g["items"] or g["title"] in {"Tops", "Bottoms", "Footwear"}
    ]

    tips: list[str] = []
    if has_rain:
        tips.append("Rain is in the forecast. Pack a compact umbrella and water-resistant shoes or layer.")
    if is_cool:
        tips.append(f"Lows dip near {round(min_lo)}°C. Bring a warm layer you can style over tops.")
    if is_hot:
        tips.append(f"Warm afternoons around {round(avg_hi)}°C. Favour breathable cotton or linen pieces.")
    if n_days >= 6:
        tips.append("For trips of 6+ days, plan one mid-trip laundry reset and re-wear neutral bottoms.")
    if not tips:
        tips.append("Mild weather ahead. Versatile neutrals will mix easily across every day.")

    total_picked = sum(len(g["items"]) for g in filtered_groups)
    return {
        "days": n_days,
        "occasion": occasion,
        "has_rain": has_rain,
        "is_cool": is_cool,
        "is_hot": is_hot,
        "groups": filtered_groups,
        "tips": tips,
        "total_picked": total_picked,
    }


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = [
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _hex_to_rgb(hx: str | None, fallback=(96, 165, 250)) -> tuple[int, int, int]:
    if not hx:
        return fallback
    s = hx.strip().lstrip("#")
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return fallback


def render_outfit_collage_png(
    outfit_doc: dict,
    items: list[dict],
    upload_folder: str,
    app_name: str = "StyleNest",
    tagline: str = "Where every outfit finds its way home.",
) -> BytesIO:
    """Generate a crisp 1080x1350 Midnight Obsidian shareable outfit card PNG."""
    W, H = 1080, 1350
    BG = (11, 14, 20)
    CARD = (17, 22, 34)
    RAISED = (24, 32, 50)
    BORDER = (46, 56, 78)
    TEXT = (248, 250, 252)
    MUTED = (156, 168, 189)
    ACCENT = (96, 165, 250)
    CTA = (20, 110, 245)

    canvas = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(canvas)

    # Outer editorial frame
    draw.rounded_rectangle([36, 36, W - 36, H - 36], radius=34, fill=CARD, outline=BORDER, width=2)

    f_brand = _load_font(30, bold=True)
    f_title = _load_font(54, bold=True)
    f_sub = _load_font(26, bold=False)
    f_label = _load_font(22, bold=True)
    f_small = _load_font(20, bold=False)

    # Header brand + occasion + score
    draw.text((82, 82), app_name, font=f_brand, fill=ACCENT)
    occasion = str(outfit_doc.get("occasion") or "casual").upper()
    score = outfit_doc.get("score")
    pill_text = f"{occasion}  ·  {score}/100" if score is not None else occasion
    draw.rounded_rectangle([W - 360, 74, W - 82, 128], radius=27, fill=CTA)
    draw.text((W - 332, 88), pill_text, font=f_label, fill=TEXT)

    title = str(outfit_doc.get("name") or "Curated Outfit")[:32]
    draw.text((82, 148), title, font=f_title, fill=TEXT)
    lookbook = outfit_doc.get("lookbook_name")
    sub_line = f"Lookbook: {lookbook}" if lookbook else "Composed in StyleNest Outfit Studio"
    draw.text((82, 222), sub_line, font=f_sub, fill=MUTED)

    # Garment grid layout
    shown = items[:6]
    gx0, gy0, gx1, gy1 = 82, 290, W - 82, 1120
    gw, gh = gx1 - gx0, gy1 - gy0
    n = len(shown)

    if n == 0:
        draw.rounded_rectangle([gx0, gy0, gx1, gy1], radius=24, fill=RAISED, outline=BORDER, width=2)
        draw.text((gx0 + 180, (gy0 + gy1) // 2), "No garments linked to this outfit.", font=f_sub, fill=MUTED)
    else:
        cols = 1 if n == 1 else (2 if n <= 4 else 3)
        rows = math.ceil(n / cols)
        gap = 22
        cw = (gw - gap * (cols - 1)) // cols
        ch = (gh - gap * (rows - 1)) // rows

        for idx, item in enumerate(shown):
            r = idx // cols
            c = idx % cols
            x0 = gx0 + c * (cw + gap)
            y0 = gy0 + r * (ch + gap)
            x1 = x0 + cw
            y1 = y0 + ch
            draw.rounded_rectangle([x0, y0, x1, y1], radius=22, fill=RAISED, outline=BORDER, width=2)

            photo_h = ch - 82
            img_path = safe_resolve_upload(upload_folder, item.get("image_file") or item.get("thumb_file"))
            if img_path and img_path.is_file():
                try:
                    with Image.open(img_path) as raw:
                        fit = ImageOps.fit(
                            ImageOps.exif_transpose(raw).convert("RGB"),
                            (cw - 16, photo_h - 12),
                            method=Image.Resampling.LANCZOS,
                        )
                        canvas.paste(fit, (x0 + 8, y0 + 8))
                except OSError:
                    pass

            # Caption strip
            nm = str(item.get("name") or "Garment")[:20]
            cat = str(item.get("category") or "").replace("-", " ").title()
            col_rgb = _hex_to_rgb(item.get("color_hex"))
            draw.ellipse([x0 + 18, y1 - 56, x0 + 44, y1 - 30], fill=col_rgb, outline=BORDER, width=2)
            draw.text((x0 + 56, y1 - 62), nm, font=f_label, fill=TEXT)
            draw.text((x0 + 56, y1 - 34), cat, font=f_small, fill=MUTED)

    # Colour palette strip
    sw_y = 1158
    draw.text((82, sw_y), "PALETTE", font=f_small, fill=MUTED)
    sx = 200
    seen_hex: set[str] = set()
    for item in shown:
        hx = str(item.get("color_hex") or "#60A5FA").upper()
        if hx in seen_hex:
            continue
        seen_hex.add(hx)
        draw.ellipse([sx, sw_y - 4, sx + 34, sw_y + 30], fill=_hex_to_rgb(hx), outline=BORDER, width=2)
        draw.text((sx + 42, sw_y + 1), str(item.get("color_name") or ""), font=f_small, fill=TEXT)
        sx += 165
        if sx > W - 180:
            break

    # Footer
    draw.line([82, 1226, W - 82, 1226], fill=BORDER, width=1)
    draw.text((82, 1252), tagline, font=f_small, fill=MUTED)
    draw.text((W - 220, 1252), "stylenest.app", font=f_small, fill=ACCENT)

    buf = BytesIO()
    canvas.save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf
