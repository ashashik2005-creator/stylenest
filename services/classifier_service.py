"""MobileNetV2 garment category classifier loader & honest fallback service.

STRICT HONESTY RULE:
Until a real trained model file (`models/clothing_classifier.keras`) and its
`models/class_names.json` exist on disk, this service ALWAYS returns
`available: False` and asks the user to choose the category manually.
It NEVER fakes, guesses, or hard-codes predictions.
"""

from __future__ import annotations

import json
import logging
from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

DEFAULT_MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "clothing_classifier.keras"
DEFAULT_CLASSES_PATH = Path(__file__).resolve().parent.parent / "models" / "class_names.json"
DEFAULT_METRICS_PATH = Path(__file__).resolve().parent.parent / "models" / "metrics.json"

_cached_model = None
_cached_classes: list[str] | None = None
_cached_mtime: float | None = None


def get_model_status(
    model_path: Path = DEFAULT_MODEL_PATH,
    classes_path: Path = DEFAULT_CLASSES_PATH,
    metrics_path: Path = DEFAULT_METRICS_PATH,
) -> dict[str, Any]:
    """Return honest status metadata about the trained classifier artifact."""
    ready = model_path.is_file() and classes_path.is_file()
    metrics = None
    if ready and metrics_path.is_file():
        try:
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            metrics = None
    return {
        "available": ready,
        "model_file": str(model_path.name),
        "metrics": metrics,
        "message": (
            "MobileNetV2 model loaded and ready."
            if ready
            else "No trained category model found yet. Please pick the category manually."
        ),
    }


def _load_model_if_available(
    model_path: Path = DEFAULT_MODEL_PATH,
    classes_path: Path = DEFAULT_CLASSES_PATH,
):
    global _cached_model, _cached_classes, _cached_mtime
    if not (model_path.is_file() and classes_path.is_file()):
        return None, None

    mtime = model_path.stat().st_mtime
    if _cached_model is not None and _cached_classes is not None and _cached_mtime == mtime:
        return _cached_model, _cached_classes

    try:
        import tensorflow as tf  # Lazy import so app starts fast without TF overhead

        model = tf.keras.models.load_model(model_path)
        classes = json.loads(classes_path.read_text(encoding="utf-8"))
        if not isinstance(classes, list) or not classes:
            return None, None

        _cached_model = model
        _cached_classes = [str(c) for c in classes]
        _cached_mtime = mtime
        return _cached_model, _cached_classes
    except Exception as exc:
        logger.warning("Could not load clothing classifier (%s).", exc.__class__.__name__)
        return None, None


def _load_pil_rgb(source: str | Path | bytes | Image.Image) -> Image.Image:
    if isinstance(source, Image.Image):
        img = ImageOps.exif_transpose(source)
    elif isinstance(source, (bytes, bytearray)):
        with Image.open(BytesIO(source)) as opened:
            img = ImageOps.exif_transpose(opened).copy()
    else:
        with Image.open(source) as opened:
            img = ImageOps.exif_transpose(opened).copy()
    return img.convert("RGB")


def _to_mobilenet_batch(pil_images: list[Image.Image], target_size=(224, 224)) -> np.ndarray:
    arrays = []
    for img in pil_images:
        resized = img.resize(target_size, Image.Resampling.BILINEAR)
        arr = np.asarray(resized, dtype=np.float32)
        arrays.append((arr / 127.5) - 1.0)
    return np.stack(arrays, axis=0)


def _prepare_image(source: str | Path | bytes | Image.Image, target_size=(224, 224)) -> np.ndarray:
    return _to_mobilenet_batch([_load_pil_rgb(source)], target_size=target_size)


def _detect_upper_garment_crop(rgb_img: Image.Image) -> tuple[Image.Image | None, bool]:
    """If a close-up wearer's face is visible (selfie), return (torso_crop, is_closeup)."""
    try:
        from services.color_service import _detect_torso_region

        arr = np.asarray(rgb_img.copy())
        h, w, _ = arr.shape
        scale = 1.0
        if max(h, w) > 320:
            scale = 320.0 / float(max(h, w))
            det = np.asarray(rgb_img.resize((max(16, int(w * scale)), max(16, int(h * scale))), Image.Resampling.BILINEAR))
        else:
            det = arr

        torso = _detect_torso_region(det)
        if torso is None:
            return None, False

        tx0, ty0, tx1, ty1 = torso
        dh, dw, _ = det.shape
        # Check whether this is a tight close-up selfie vs distant full-body shot
        is_closeup = (ty0 / float(max(1, dh))) >= 0.18 and (ty1 - ty0) <= dh * 0.85

        # Expand slightly wider so sleeves & neckline remain visible to MobileNetV2
        x0 = max(0, int((tx0 / scale) - w * 0.10))
        y0 = max(0, int((ty0 / scale) - h * 0.05))
        x1 = min(w, int((tx1 / scale) + w * 0.10))
        y1 = min(h, int(ty1 / scale))
        if (x1 - x0) < 32 or (y1 - y0) < 32:
            return None, False
        return rgb_img.crop((x0, y0, x1, y1)), is_closeup
    except Exception:
        return None, False


def predict_category(
    source: str | Path | bytes | Image.Image,
    model_path: Path = DEFAULT_MODEL_PATH,
    classes_path: Path = DEFAULT_CLASSES_PATH,
    top_k: int = 3,
) -> dict[str, Any]:
    """Predict garment category using the trained MobileNetV2 model with selfie-aware ensemble TTA."""
    model, classes = _load_model_if_available(model_path=model_path, classes_path=classes_path)
    if model is None or not classes:
        return {
            "available": False,
            "category": None,
            "confidence": None,
            "top_k": [],
            "message": "AI category model is not trained yet. Please pick the category manually.",
        }

    rgb_img = _load_pil_rgb(source)
    torso_crop, is_closeup = _detect_upper_garment_crop(rgb_img)

    if torso_crop is not None:
        # Run sharp 2-view horizontal-flip TTA directly on the isolated torso garment
        batch = _to_mobilenet_batch([torso_crop, ImageOps.mirror(torso_crop)])
        preds = np.asarray(model.predict(batch, verbose=0), dtype=np.float32)
        probs = np.mean(preds, axis=0)

        # Only mask lower-body classes on tight close-up selfies (where only upper body is visible)
        if is_closeup:
            upper_allowed = {"t-shirt", "shirt", "jacket", "dress"}
            masked = probs.copy()
            allowed_sum = 0.0
            for idx, cname in enumerate(classes):
                if str(cname).lower() not in upper_allowed:
                    masked[idx] = 0.0
                else:
                    allowed_sum += float(masked[idx])
            if allowed_sum > 0.0:
                probs = masked / allowed_sum
    else:
        # Standard flat-lay / hanger garment: 2-view horizontal-flip TTA
        batch = _to_mobilenet_batch([rgb_img, ImageOps.mirror(rgb_img)])
        preds = np.asarray(model.predict(batch, verbose=0), dtype=np.float32)
        probs = np.mean(preds, axis=0)

    order = np.argsort(-probs)[: max(1, min(top_k, len(classes)))]

    top_items = [
        {"category": classes[int(i)], "confidence": round(float(probs[int(i)]), 4)}
        for i in order
    ]
    best = top_items[0]
    return {
        "available": True,
        "category": best["category"],
        "confidence": best["confidence"],
        "top_k": top_items,
        "message": f"Suggested {best['category']} ({round(best['confidence'] * 100)}% confidence). You can change it anytime.",
    }
