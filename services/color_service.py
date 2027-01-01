"""Dominant colour extraction using OpenCV k-means and perceptual CIE Lab matching.

Masks near-uniform border background colours (common in phone/flat-lay shots)
before running k-means inside the centre-weighted garment region.
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps

# Curated fashion colour palette (name -> hex)
FASHION_PALETTE: list[tuple[str, str]] = [
    ("Black", "#1E1A24"),
    ("Charcoal", "#3B3740"),
    ("Grey", "#8A8591"),
    ("Silver", "#B8BBC2"),
    ("White", "#F7F7F5"),
    ("Ivory", "#F4ECE1"),
    ("Beige", "#D9C7AE"),
    ("Camel", "#C69C6D"),
    ("Brown", "#7A5238"),
    ("Navy", "#243456"),
    ("Denim", "#4E6E91"),
    ("Blue", "#3B6FA0"),
    ("Sky Blue", "#60A5FA"),
    ("Teal", "#2E7B7F"),
    ("Sage", "#7FA88A"),
    ("Olive", "#6B7B47"),
    ("Green", "#4E7A5B"),
    ("Marigold", "#F4B740"),
    ("Yellow", "#E9C44C"),
    ("Orange", "#E07A38"),
    ("Coral", "#FF6B5E"),
    ("Red", "#C93A2E"),
    ("Burgundy", "#6E233A"),
    ("Blush", "#E8B4B8"),
    ("Pink", "#E295A8"),
    ("Plum", "#3B1F4A"),
    ("Purple", "#6D4C85"),
]


def _hex_to_bgr(hex_code: str) -> np.ndarray:
    h = hex_code.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return np.array([b, g, r], dtype=np.uint8)


def _rgb_to_hex(rgb: tuple[int, int, int] | np.ndarray) -> str:
    r, g, b = [max(0, min(255, int(round(float(c))))) for c in rgb]
    return f"#{r:02X}{g:02X}{b:02X}"


def _build_palette_lab() -> tuple[list[str], list[str], np.ndarray]:
    names = [n for n, _ in FASHION_PALETTE]
    hexes = [h for _, h in FASHION_PALETTE]
    bgr = np.array([_hex_to_bgr(h) for h in hexes], dtype=np.uint8).reshape(1, -1, 3)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    return names, hexes, lab


_PALETTE_NAMES, _PALETTE_HEXES, _PALETTE_LAB = _build_palette_lab()


def closest_fashion_colour(rgb: tuple[int, int, int] | np.ndarray) -> tuple[str, str]:
    """Map an RGB triplet to the perceptually closest named fashion colour in CIE Lab."""
    r, g, b = [max(0, min(255, int(round(float(c))))) for c in rgb]
    bgr = np.array([[[b, g, r]]], dtype=np.uint8)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).reshape(1, 3).astype(np.float32)
    dists = np.linalg.norm(_PALETTE_LAB - lab, axis=1)
    idx = int(np.argmin(dists))
    return _PALETTE_NAMES[idx], _PALETTE_HEXES[idx]


def _load_rgb_array(source: str | Path | bytes | Image.Image) -> np.ndarray:
    """Decode any supported image source into a compact RGB numpy array (max 160px)."""
    if isinstance(source, Image.Image):
        img = ImageOps.exif_transpose(source)
    elif isinstance(source, (bytes, bytearray)):
        with Image.open(BytesIO(source)) as opened:
            img = ImageOps.exif_transpose(opened).copy()
    else:
        with Image.open(source) as opened:
            img = ImageOps.exif_transpose(opened).copy()

    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        rgba = img.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[3])
        rgb = bg
    else:
        rgb = img.convert("RGB")

    rgb.thumbnail((160, 160), Image.Resampling.LANCZOS)
    return np.asarray(rgb, dtype=np.uint8)


def _load_face_cascade():
    """Lazily load OpenCV's built-in frontal face cascade (never crashes if unavailable)."""
    try:
        xml_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if xml_path.is_file():
            cascade = cv2.CascadeClassifier(str(xml_path))
            if not cascade.empty():
                return cascade
    except Exception:
        pass
    return None


_FACE_CASCADE = _load_face_cascade()


def _detect_torso_region(rgb: np.ndarray) -> tuple[int, int, int, int] | None:
    """If a face is visible (selfie / worn photo), return the garment torso box below the neck."""
    if _FACE_CASCADE is None:
        return None
    h, w, _ = rgb.shape
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    # Pad top slightly so faces touching the upper edge of a selfie still trigger cleanly
    pad_top = max(8, int(h * 0.12))
    padded = cv2.copyMakeBorder(gray, pad_top, 0, 0, 0, cv2.BORDER_REPLICATE)
    faces = _FACE_CASCADE.detectMultiScale(
        padded,
        scaleFactor=1.08,
        minNeighbors=3,
        minSize=(max(16, w // 7), max(16, h // 8)),
    )
    if len(faces) == 0:
        return None

    # Use the largest detected face (the wearer)
    fx, fy, fw, fh = max(faces, key=lambda b: b[2] * b[3])
    fy_unpad = max(0, fy - pad_top)
    # Skip chin/neck slightly and focus strictly on chest/shoulders/torso garment
    y0 = min(h - 1, int(fy_unpad + fh * 1.18))
    y1 = h
    if (y1 - y0) < max(12, int(h * 0.22)):
        return None

    cx = fx + fw / 2.0
    half_w = max(fw * 0.90, w * 0.24)
    x0 = max(0, int(cx - half_w))
    x1 = min(w, int(cx + half_w))
    if (x1 - x0) < 12:
        return None
    return (x0, y0, x1, y1)


def _grabcut_foreground_mask(rgb: np.ndarray) -> np.ndarray | None:
    """Segment the centred garment from outer room/studio background via OpenCV GrabCut."""
    h, w, _ = rgb.shape
    if h < 24 or w < 24:
        return None
    margin_x = max(2, int(w * 0.08))
    margin_y = max(2, int(h * 0.08))
    rw = max(4, w - 2 * margin_x)
    rh = max(4, h - 2 * margin_y)
    rect = (margin_x, margin_y, rw, rh)
    mask = np.zeros((h, w), np.uint8)
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    try:
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        cv2.grabCut(bgr, mask, rect, bgd_model, fgd_model, 3, cv2.GC_INIT_WITH_RECT)
        fg = (mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)
        ratio = float(fg.sum()) / float(h * w)
        if 0.12 <= ratio <= 0.92:
            return fg
    except cv2.error:
        return None
    return None


def _select_foreground_pixels(rgb: np.ndarray) -> np.ndarray:
    """Isolate garment pixels while excluding walls, room background, and wearer's face."""
    h, w, _ = rgb.shape

    # Sample outer edge strips (top, left, right) to estimate backdrop colours even in messy rooms
    pad = max(2, min(8, h // 10, w // 10))
    border_strips = [
        rgb[:pad, :, :].reshape(-1, 3),
        rgb[:, :pad, :].reshape(-1, 3),
        rgb[:, -pad:, :].reshape(-1, 3),
    ]
    all_border = np.concatenate(border_strips, axis=0).astype(np.float32)

    # 1. Selfie / worn-garment mode: if a face is found, crop directly to the torso garment below it
    torso = _detect_torso_region(rgb)
    if torso is not None:
        tx0, ty0, tx1, ty1 = torso
        work_rgb = rgb[ty0:ty1, tx0:tx1]
        wh, ww, _ = work_rgb.shape
        # Inner core of the torso shirt avoids walls left/right of shoulders
        iy0, iy1 = 0, max(1, int(wh * 0.92))
        ix0, ix1 = int(ww * 0.18), max(int(ww * 0.18) + 1, int(ww * 0.82))
        core_img = work_rgb[iy0:iy1, ix0:ix1]
        core = core_img.reshape(-1, 3).astype(np.float32)

        # In worn selfies, a hand/arm crossing the chest adds skin tones — exclude YCrCb skin pixels
        # only when sufficient non-skin garment fabric remains.
        if core_img.size > 0:
            ycrcb = cv2.cvtColor(core_img, cv2.COLOR_RGB2YCrCb).reshape(-1, 3)
            cr, cb = ycrcb[:, 1], ycrcb[:, 2]
            not_skin = ~((cr >= 133) & (cr <= 173) & (cb >= 77) & (cb <= 127))
            if int(not_skin.sum()) >= max(40, int(len(core) * 0.25)):
                core = core[not_skin]

        bg_med = np.median(all_border, axis=0)
        dists = np.linalg.norm(core - bg_med, axis=1)
        filtered = core[dists > 34.0]
        if len(filtered) >= max(40, int(len(core) * 0.2)):
            return filtered
        return core

    # 2. Classic flat-lay / hanger uniform backdrop check (fast & exact for studio shots)
    patch = max(2, min(8, h // 10, w // 10))
    corners = np.concatenate(
        [
            rgb[:patch, :patch].reshape(-1, 3),
            rgb[:patch, -patch:].reshape(-1, 3),
            rgb[-patch:, :patch].reshape(-1, 3),
            rgb[-patch:, -patch:].reshape(-1, 3),
        ],
        axis=0,
    ).astype(np.float32)

    y0, y1 = int(h * 0.14), max(int(h * 0.14) + 1, int(h * 0.86))
    x0, x1 = int(w * 0.16), max(int(w * 0.16) + 1, int(w * 0.84))
    crop = rgb[y0:y1, x0:x1]
    pixels = crop.reshape(-1, 3).astype(np.float32)
    corner_std = float(np.mean(np.std(corners, axis=0)))

    if corner_std < 28.0:
        bg_med = np.median(corners, axis=0)
        dists = np.linalg.norm(pixels - bg_med, axis=1)
        fg = pixels[dists > 26.0]
        if len(fg) >= max(40, int(len(pixels) * 0.12)):
            return fg

    # 3. Real-world / cluttered background: OpenCV GrabCut foreground garment extraction
    fg_mask = _grabcut_foreground_mask(rgb)
    if fg_mask is not None:
        # Also bias toward centre so side wall objects are ignored
        yy, xx = np.ogrid[:h, :w]
        inner = (xx >= int(w * 0.12)) & (xx <= int(w * 0.88)) & (yy >= int(h * 0.10)) & (yy <= int(h * 0.92))
        combined = fg_mask & inner
        if int(combined.sum()) >= max(50, int(h * w * 0.10)):
            return rgb[combined].astype(np.float32)
        return rgb[fg_mask].astype(np.float32)

    # 4. Safe fallback: suppress pixels close to any outer-border median tone
    strip_meds = [np.median(s.astype(np.float32), axis=0) for s in border_strips if len(s)]
    keep = np.ones(len(pixels), dtype=bool)
    for sm in strip_meds:
        keep &= np.linalg.norm(pixels - sm, axis=1) > 30.0
    fg = pixels[keep]
    if len(fg) >= max(40, int(len(pixels) * 0.15)):
        return fg

    return pixels


def extract_dominant_colours(
    source: str | Path | bytes | Image.Image,
    k: int = 3,
    use_full_crop: bool = False,
) -> dict[str, Any]:
    """Run OpenCV k-means clustering and return dominant + secondary garment colours."""
    rgb = _load_rgb_array(source)
    pixels = rgb.reshape(-1, 3).astype(np.float32) if use_full_crop else _select_foreground_pixels(rgb)

    if len(pixels) == 0:
        return {
            "color_name": "",
            "color_hex": "",
            "palette_hex": "",
            "dominant_share": 0.0,
            "secondary_colors": [],
            "palette": [],
            "method": "opencv_kmeans",
        }

    # Ensure we never request more clusters than unique pixel colours
    unique_count = len(np.unique(pixels.astype(np.uint8), axis=0))
    n_clusters = max(1, min(k, unique_count, len(pixels)))

    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, labels, centers = cv2.kmeans(
        pixels.astype(np.float32),
        n_clusters,
        None,
        criteria,
        attempts=5,
        flags=cv2.KMEANS_PP_CENTERS,
    )

    counts = np.bincount(labels.flatten(), minlength=n_clusters)
    order = np.argsort(-counts)
    total = float(counts.sum()) or 1.0

    palette: list[dict[str, Any]] = []
    for idx in order:
        center_rgb = centers[idx]
        exact_hex = _rgb_to_hex(center_rgb)
        name, named_hex = closest_fashion_colour(center_rgb)
        share = round(float(counts[idx]) / total, 3)
        palette.append(
            {
                "name": name,
                "hex": exact_hex,
                "palette_hex": named_hex,
                "share": share,
            }
        )

    # Merge duplicate fashion colour names (e.g. two dark Charcoal shades from lighting)
    merged: list[dict[str, Any]] = []
    for entry in palette:
        existing = next((m for m in merged if m["name"].lower() == entry["name"].lower()), None)
        if existing:
            existing["share"] = round(existing["share"] + entry["share"], 3)
        else:
            merged.append(entry)
    merged.sort(key=lambda m: m["share"], reverse=True)

    primary = merged[0]
    secondary = [p for p in merged[1:] if p["share"] >= 0.08]

    return {
        "color_name": primary["name"],
        "color_hex": primary["hex"],
        "palette_hex": primary["palette_hex"],
        "dominant_share": primary["share"],
        "secondary_colors": secondary,
        "palette": merged,
        "method": "opencv_kmeans_crop" if use_full_crop else "opencv_kmeans",
    }
