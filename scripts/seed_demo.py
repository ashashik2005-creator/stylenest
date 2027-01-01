"""PRESENTATION DEMO-DATA SCRIPT (OPT-IN ONLY) — StyleNest.

IMPORTANT:
- This script is strictly for live demos and college/product presentations.
- It NEVER runs automatically when the Flask app starts.
- All created items are clearly labelled as sample demo data.
- Never prints or logs MONGODB_URI.

Usage:
  Seed demo account:
    .venv\\Scripts\\python.exe scripts/seed_demo.py --email demo@stylenest.local --password DemoUser!23

  Remove demo account & uploaded demo files:
    .venv\\Scripts\\python.exe scripts/seed_demo.py --email demo@stylenest.local --reset
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from models.db import delete_user_account, ensure_indexes, get_db, utc_now  # noqa: E402
from models.schemas import normalize_email  # noqa: E402

DEMO_TAG = "[DEMO] Sample presentation garment created by scripts/seed_demo.py."

DEMO_ITEMS = [
    ("Crisp Ivory Oxford Shirt", "shirt", "Ivory", "#EAE5DC", ["all-season"], ["office", "college", "casual"], 2, 4, False, 1999.0, 9, 1, "clean"),
    ("Sky Chambray Button-Down", "shirt", "Sky", "#6F97BD", ["spring", "summer"], ["office", "casual", "travel"], 1, 3, False, 1699.0, 6, 3, "clean"),
    ("Charcoal Supima Tee", "t-shirt", "Charcoal", "#353942", ["all-season"], ["casual", "college", "gym", "travel"], 1, 1, False, 799.0, 14, 0, "clean"),
    ("Coral Everyday Cotton Tee", "t-shirt", "Coral", "#E06D60", ["summer", "spring"], ["casual", "college"], 1, 1, False, 699.0, 4, 8, "laundry"),
    ("Midnight Tapered Chinos", "trousers", "Navy", "#23304A", ["all-season"], ["office", "college", "travel"], 2, 3, False, 2499.0, 11, 1, "clean"),
    ("Stone Relaxed Trousers", "trousers", "Beige", "#C7BBA6", ["spring", "summer"], ["casual", "office", "festive"], 2, 3, False, 2199.0, 5, 6, "clean"),
    ("Indigo Straight Jeans", "jeans", "Denim", "#3F5D82", ["all-season"], ["college", "casual", "travel", "party"], 2, 2, False, 2999.0, 12, 2, "clean"),
    ("Emerald Wrap Dress", "dress", "Sage", "#537A66", ["spring", "summer"], ["party", "festive", "wedding"], 1, 4, False, 3499.0, 2, 72, "clean"),
    ("Obsidian Rain Shell Jacket", "jacket", "Black", "#1D212B", ["monsoon", "autumn", "winter"], ["travel", "casual", "college"], 4, 2, True, 4499.0, 7, 4, "clean"),
    ("Tailored Slate Blazer", "jacket", "Grey", "#4E5563", ["autumn", "winter", "all-season"], ["office", "party", "wedding"], 3, 5, False, 5999.0, 3, 18, "clean"),
    ("Minimal Leather Sneakers", "footwear", "White", "#E6E8EE", ["all-season"], ["casual", "college", "travel", "office"], 2, 3, True, 3799.0, 15, 0, "clean"),
    ("Classic Cobalt Watch", "accessory", "Cobalt", "#2D63B8", ["all-season"], ["office", "party", "festive", "casual"], 1, 4, True, 4200.0, 10, 0, "clean"),
]


def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    s = hx.strip().lstrip("#")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _load_font(size: int, bold: bool = False):
    for p in (
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ):
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size=size)
            except OSError:
                pass
    return ImageFont.load_default()


def _generate_garment_card(upload_dir: Path, name: str, category: str, color_hex: str) -> tuple[str, str]:
    """Create a clean editorial placeholder JPEG (display + thumb) inside uploads/."""
    rgb = _hex_to_rgb(color_hex)
    w, h = 640, 800
    bg = (17, 22, 34)
    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)

    # Soft tinted garment silhouette panel
    draw.rounded_rectangle([48, 56, w - 48, h - 180], radius=36, fill=rgb, outline=(248, 250, 252), width=2)
    # Minimal hanger + silhouette line art
    cx = w // 2
    stroke = (248, 250, 252) if sum(rgb) < 420 else (17, 22, 34)
    draw.arc([cx - 26, 150, cx + 26, 202], start=180, end=20, fill=stroke, width=6)
    draw.line([cx, 202, cx, 240], fill=stroke, width=6)
    draw.polygon([(cx, 240), (160, 340), (200, 410), (240, 385), (240, 540), (400, 540), (400, 385), (440, 410), (480, 340)], outline=stroke, width=5)

    f_title = _load_font(28, bold=True)
    f_sub = _load_font(20, bold=False)
    draw.text((54, h - 140), name[:28], font=f_title, fill=(248, 250, 252))
    draw.text((54, h - 98), f"{category.replace('-', ' ').title()}  ·  DEMO ITEM", font=f_sub, fill=(156, 168, 189))

    stem = uuid.uuid4().hex
    full_name = f"{stem}.jpg"
    thumb_name = f"{stem}_thumb.jpg"
    img.save(upload_dir / full_name, format="JPEG", quality=88)

    thumb = img.copy()
    thumb.thumbnail((360, 450), Image.Resampling.LANCZOS)
    thumb.save(upload_dir / thumb_name, format="JPEG", quality=84)
    return full_name, thumb_name


def seed_demo(db, upload_dir: Path, email: str, password: str) -> None:
    ensure_indexes(db)
    upload_dir.mkdir(parents=True, exist_ok=True)
    norm_email = normalize_email(email)

    existing = db.users.find_one({"email": norm_email})
    if existing:
        print(f"Demo user '{norm_email}' already exists. Run with --reset first to recreate cleanly.")
        return

    now = utc_now()
    user_doc = {
        "name": "Demo Closet (Presentation)",
        "email": norm_email,
        "password_hash": generate_password_hash(password),
        "city": "Bengaluru",
        "temp_unit": "C",
        "theme": "dark",
        "style_preferences": {
            "styles": ["minimal", "smart-casual", "classic"],
            "occasions": ["office", "casual", "college", "travel"],
            "colours": ["Navy", "Ivory", "Black", "Sage", "Cobalt"],
        },
        "is_demo": True,
        "created_at": now - timedelta(days=95),
        "updated_at": now,
    }
    user_id = db.users.insert_one(user_doc).inserted_id

    item_ids: dict[str, object] = {}
    for (name, cat, cname, chex, seasons, occs, warmth, formality, wr, price, wears, days_ago, status) in DEMO_ITEMS:
        img_file, thumb_file = _generate_garment_card(upload_dir, name, cat, chex)
        doc = {
            "user_id": user_id,
            "name": name,
            "category": cat,
            "color_name": cname,
            "color_hex": chex,
            "secondary_colors": [],
            "seasons": seasons,
            "occasions": occs,
            "warmth_level": warmth,
            "formality": formality,
            "water_resistant": wr,
            "brand": "StyleNest Demo",
            "fabric": "Cotton Blend",
            "notes": DEMO_TAG,
            "price": price,
            "status": status,
            "predicted_category": None,
            "prediction_confidence": None,
            "image_file": img_file,
            "thumb_file": thumb_file,
            "width": 640,
            "height": 800,
            "wear_count": wears,
            "last_worn_at": (now - timedelta(days=days_ago)) if wears > 0 else None,
            "created_at": now - timedelta(days=90),
            "updated_at": now,
        }
        res = db.wardrobe_items.insert_one(doc)
        item_ids[name] = str(res.inserted_id)

    # Saved outfits (named lookbooks + favourite)
    saved_looks = [
        ("Boardroom Crisp", "Office Capsule", "office", True, 92, [item_ids["Crisp Ivory Oxford Shirt"], item_ids["Midnight Tapered Chinos"], item_ids["Minimal Leather Sneakers"], item_ids["Classic Cobalt Watch"]]),
        ("Monsoon Commute", "Weekend & Travel", "travel", True, 88, [item_ids["Charcoal Supima Tee"], item_ids["Indigo Straight Jeans"], item_ids["Obsidian Rain Shell Jacket"], item_ids["Minimal Leather Sneakers"]]),
        ("Evening Festive", "Special Events", "party", False, 86, [item_ids["Emerald Wrap Dress"], item_ids["Tailored Slate Blazer"], item_ids["Classic Cobalt Watch"]]),
    ]
    outfit_oids = []
    for oname, lb, occ, fav, score, ids in saved_looks:
        res = db.outfits.insert_one(
            {
                "user_id": user_id,
                "kind": "saved",
                "name": oname,
                "lookbook_name": lb,
                "item_ids": ids,
                "occasion": occ,
                "weather_snapshot": None,
                "score": score,
                "score_breakdown": {"colour": 28, "weather": 22, "occasion": 24, "rotation": 18},
                "reasons": [
                    f"Balanced {occ} palette created as sample demo data.",
                    "Includes only clean pieces from the demo wardrobe.",
                ],
                "is_favourite": fav,
                "created_at": now - timedelta(days=7),
            }
        )
        outfit_oids.append((res.inserted_id, oname, occ, ids))

    # History entries (builds real active 4-day streak + 3-month chart)
    history_schedule = [
        (0, "office", "Demo presentation day", [item_ids["Crisp Ivory Oxford Shirt"], item_ids["Midnight Tapered Chinos"], item_ids["Minimal Leather Sneakers"]]),
        (1, "college", "Lab & lecture", [item_ids["Charcoal Supima Tee"], item_ids["Indigo Straight Jeans"], item_ids["Minimal Leather Sneakers"]]),
        (2, "travel", "Coffee run & commute", [item_ids["Sky Chambray Button-Down"], item_ids["Indigo Straight Jeans"], item_ids["Obsidian Rain Shell Jacket"]]),
        (3, "casual", "Weekend brunch", [item_ids["Charcoal Supima Tee"], item_ids["Stone Relaxed Trousers"], item_ids["Classic Cobalt Watch"]]),
        (12, "office", "Team review", [item_ids["Crisp Ivory Oxford Shirt"], item_ids["Midnight Tapered Chinos"], item_ids["Tailored Slate Blazer"]]),
        (28, "casual", "Movie evening", [item_ids["Sky Chambray Button-Down"], item_ids["Indigo Straight Jeans"], item_ids["Minimal Leather Sneakers"]]),
        (45, "party", "Dinner celebration", [item_ids["Emerald Wrap Dress"], item_ids["Classic Cobalt Watch"]]),
        (60, "office", "Client meeting", [item_ids["Crisp Ivory Oxford Shirt"], item_ids["Midnight Tapered Chinos"]]),
    ]
    for d_ago, occ, note, ids in history_schedule:
        d = (now - timedelta(days=d_ago)).date().isoformat()
        db.history.insert_one(
            {
                "user_id": user_id,
                "outfit_id": None,
                "item_ids": ids,
                "occasion": occ,
                "worn_date": d,
                "notes": note,
                "weather_snapshot": None,
                "created_at": now - timedelta(days=d_ago),
            }
        )

    # Upcoming planner entries
    for offset, (oid, oname, occ, ids) in zip((1, 2, 4), outfit_oids):
        d = (now + timedelta(days=offset)).date().isoformat()
        db.planner.insert_one(
            {
                "user_id": user_id,
                "date": d,
                "title": oname,
                "outfit_id": oid,
                "item_ids": ids,
                "occasion": occ,
                "notes": "Demo scheduled outfit",
                "status": "planned",
                "created_at": now,
            }
        )

    # Feedback docs
    db.feedback.insert_many(
        [
            {"user_id": user_id, "outfit_id": outfit_oids[0][0], "item_ids": outfit_oids[0][3], "occasion": "office", "rating": 1, "created_at": now - timedelta(days=5)},
            {"user_id": user_id, "outfit_id": None, "item_ids": [item_ids["Coral Everyday Cotton Tee"], item_ids["Tailored Slate Blazer"]], "occasion": "office", "rating": -1, "created_at": now - timedelta(days=4)},
        ]
    )

    print(f"Seeded DEMO presentation account '{norm_email}': 12 items, 3 lookbook outfits, 8 history logs, 3 planned days, 2 feedback signals.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed or reset clearly labelled StyleNest presentation demo data.")
    parser.add_argument("--email", default="demo@stylenest.local", help="Demo account email address.")
    parser.add_argument("--password", default="DemoUser!23", help="Demo account password (for seeding).")
    parser.add_argument("--reset", action="store_true", help="Delete the demo account and its uploaded demo images.")
    args = parser.parse_args()

    from app import create_app

    app = create_app()
    with app.app_context():
        if not app.config.get("DB_READY"):
            print("Database is not connected. Verify MONGODB_URI in .env and retry.", file=sys.stderr)
            return 1
        db = get_db()
        upload_dir = Path(app.config["UPLOAD_FOLDER"])
        if args.reset:
            user = db.users.find_one({"email": normalize_email(args.email)})
            if not user:
                print(f"No demo account found for '{normalize_email(args.email)}'.")
                return 0
            delete_user_account(db, user["_id"], str(upload_dir))
            print(f"Removed demo account '{normalize_email(args.email)}' and all linked demo data/files.")
            return 0

        seed_demo(db, upload_dir, args.email, args.password)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
