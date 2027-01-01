"""Fetch a balanced Men & Women 8-class dataset via Hugging Face public /rows API.

Samples evenly across all 44,072 rows of `ashraq/fashion-product-images-small`
(Men & Women Western + Indian styles including Jeans, Kurtas, Kurtis, Sarees,
Shirts, Tops, T-shirts, Trousers, Jackets, Blazers, Footwear, and Accessories).

Zero C-extension DLL dependencies — uses pure Python requests + Pillow.
"""

from __future__ import annotations

import csv
import io
import random
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "datasets" / "fashion-curated"
API_ROWS = "https://datasets-server.huggingface.co/rows"
DATASET_ID = "ashraq/fashion-product-images-small"

ARTICLE_MAP: dict[str, str] = {
    # Shirt (Men & Women)
    "Shirts": "shirt",
    "Tops": "shirt",
    "Tunics": "shirt",
    # T-Shirt (Men & Women)
    "Tshirts": "t-shirt",
    "Camisoles": "t-shirt",
    # Trousers (Men & Women, non-denim)
    "Trousers": "trousers",
    "Track Pants": "trousers",
    "Shorts": "trousers",
    "Capris": "trousers",
    "Leggings": "trousers",
    "Churidar": "trousers",
    "Salwar": "trousers",
    "Patiala": "trousers",
    "Lounge Pants": "trousers",
    # Jeans (Men & Women — previously 0 images!)
    "Jeans": "jeans",
    "Jeggings": "jeans",
    # Dress (Women dresses/skirts/sarees/kurtis + Men kurtas)
    "Dresses": "dress",
    "Skirts": "dress",
    "Kurtas": "dress",
    "Kurtis": "dress",
    "Sarees": "dress",
    "Jumpsuit": "dress",
    "Kurta Sets": "dress",
    # Jacket / Outerwear (Men & Women)
    "Jackets": "jacket",
    "Blazers": "jacket",
    "Sweaters": "jacket",
    "Sweatshirts": "jacket",
    "Shrug": "jacket",
    "Waistcoat": "jacket",
    "Nehru Jackets": "jacket",
    "Coats": "jacket",
    "Rain Jacket": "jacket",
    # Footwear (Men & Women)
    "Casual Shoes": "footwear",
    "Formal Shoes": "footwear",
    "Sports Shoes": "footwear",
    "Heels": "footwear",
    "Flats": "footwear",
    "Sandals": "footwear",
    "Sports Sandals": "footwear",
    "Flip Flops": "footwear",
    "Boots": "footwear",
    # Accessories (Men & Women)
    "Watches": "accessory",
    "Handbags": "accessory",
    "Backpacks": "accessory",
    "Belts": "accessory",
    "Sunglasses": "accessory",
    "Caps": "accessory",
    "Wallets": "accessory",
    "Scarves": "accessory",
    "Ties": "accessory",
    "Clutches": "accessory",
    "Stoles": "accessory",
    "Dupatta": "accessory",
}

KEEP_GENDERS = {"Men", "Women", "Unisex"}
MAX_PER_CLASS = 420  # balanced ~210 Men + ~210 Women per class (~3,300+ curated photos)
# Sample across the whole 44k dataset (every 250 rows -> ~176 pages of 100 = 17,600 rows)
SAMPLE_OFFSETS = list(range(0, 44000, 400))


def fetch_page(offset: int) -> list[dict]:
    for attempt in range(3):
        try:
            r = requests.get(
                API_ROWS,
                params={
                    "dataset": DATASET_ID,
                    "config": "default",
                    "split": "train",
                    "offset": offset,
                    "length": 100,
                },
                timeout=15,
            )
            if r.status_code == 429:
                time.sleep(2.0 * (attempt + 1))
                continue
            if r.status_code != 200:
                return []
            out = []
            for entry in r.json().get("rows") or []:
                row = entry.get("row") or {}
                gender = str(row.get("gender") or "").strip()
                article = str(row.get("articleType") or "").strip()
                cat = ARTICLE_MAP.get(article)
                img_info = row.get("image") or {}
                src = img_info.get("src") if isinstance(img_info, dict) else None
                if cat and gender in KEEP_GENDERS and src and row.get("id"):
                    out.append({
                        "id": int(row["id"]),
                        "cat": cat,
                        "gender": gender,
                        "article": article,
                        "src": src,
                    })
            return out
        except requests.RequestException:
            time.sleep(1.0)
    return []


def download_one(item: dict, img_out: Path) -> dict | None:
    fname = f"fpi_{item['id']}"
    dest = img_out / f"{fname}.jpg"
    if dest.is_file() and dest.stat().st_size > 1000:
        return {
            "image": fname,
            "label": item["cat"],
            "gender": item["gender"],
            "article_type": item["article"],
        }
    for attempt in range(2):
        try:
            resp = requests.get(item["src"], timeout=15)
            if resp.status_code == 429:
                time.sleep(1.5)
                continue
            if resp.status_code != 200 or not resp.content:
                return None
            with Image.open(io.BytesIO(resp.content)) as im:
                rgb = im.convert("RGB")
                if rgb.width < 32 or rgb.height < 32:
                    return None
                rgb.save(dest, format="JPEG", quality=90)
            return {
                "image": fname,
                "label": item["cat"],
                "gender": item["gender"],
                "article_type": item["article"],
            }
        except Exception:
            time.sleep(0.5)
    return None


def main() -> int:
    img_out = OUT_DIR / "images"
    img_out.mkdir(parents=True, exist_ok=True)
    csv_path = OUT_DIR / "images.csv"

    print(f"Fetching {len(SAMPLE_OFFSETS)} pages across 44k dataset...", flush=True)
    buckets: dict[tuple[str, str], list[dict]] = defaultdict(list)
    seen_ids: set[int] = set()
    pages_done = 0

    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(fetch_page, off) for off in SAMPLE_OFFSETS]
        for fut in as_completed(futs):
            pages_done += 1
            for item in fut.result():
                if item["id"] in seen_ids:
                    continue
                seen_ids.add(item["id"])
                gb = "Women" if item["gender"] == "Women" else ("Men" if item["gender"] == "Men" else "Unisex")
                buckets[(item["cat"], gb)].append(item)
            if pages_done % 20 == 0 or pages_done == len(SAMPLE_OFFSETS):
                print(f"  Pages {pages_done}/{len(SAMPLE_OFFSETS)} (unique mapped={len(seen_ids)})", flush=True)

    rng = random.Random(42)
    selected: list[dict] = []
    cats = sorted({cat for cat, _ in buckets})
    print("\n=== Balancing Men / Women / Unisex ===", flush=True)
    for cat in cats:
        men = list(buckets[(cat, "Men")])
        women = list(buckets[(cat, "Women")])
        uni = list(buckets[(cat, "Unisex")])
        rng.shuffle(men)
        rng.shuffle(women)
        rng.shuffle(uni)
        half = MAX_PER_CLASS // 2
        take_w = women[:half]
        take_m = men[:half]
        rem = MAX_PER_CLASS - len(take_w) - len(take_m)
        extras = women[half:] + men[half:] + uni
        rng.shuffle(extras)
        chosen = take_w + take_m + extras[: max(0, rem)]
        selected.extend(chosen)
        print(
            f"  {cat:10s}: avail M={len(men):4d} W={len(women):4d} U={len(uni):3d} -> picked {len(chosen):3d} "
            f"(M={sum(1 for x in chosen if x['gender']=='Men')}, W={sum(1 for x in chosen if x['gender']=='Women')}, U={sum(1 for x in chosen if x['gender']=='Unisex')})",
            flush=True,
        )

    print(f"\nDownloading {len(selected)} curated images...", flush=True)
    saved_rows: list[dict] = []
    done = 0
    with ThreadPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(download_one, it, img_out) for it in selected]
        for fut in as_completed(futs):
            done += 1
            res = fut.result()
            if res:
                saved_rows.append(res)
            if done % 300 == 0 or done == len(selected):
                print(f"  Downloaded {len(saved_rows)}/{done} (of {len(selected)})", flush=True)

    rng.shuffle(saved_rows)
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["image", "label", "gender", "article_type"])
        w.writeheader()
        w.writerows(saved_rows)

    print(f"\nDONE! Saved {len(saved_rows)} real Men & Women images -> {OUT_DIR}", flush=True)
    print("By class:", dict(sorted(Counter(r["label"] for r in saved_rows).items())), flush=True)
    print("By gender:", dict(sorted(Counter(r["gender"] for r in saved_rows).items())), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
