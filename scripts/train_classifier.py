"""Train a real MobileNetV2 transfer-learning garment classifier for StyleNest.

Supports combining:
  - datasets/clothing-dataset   (real everyday phone photos — Clothing Dataset Full, CC0)
  - datasets/fashion-curated    (balanced Men & Women Western + Indian styles incl. Jeans, Kurtas, Sarees)

Run:
  .venv\\Scripts\\python.exe scripts/train_classifier.py `
    --data-dir datasets/clothing-dataset `
    --extra-dir datasets/fashion-curated `
    --out-model models/clothing_classifier_v2.keras

Outputs real held-out metrics on BOTH:
  - combined test set (all 8 classes)
  - real phone-photo test subset (from primary --data-dir only)
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"

# Map Clothing Dataset (Full) + curated labels -> StyleNest 8 categories
LABEL_MAP: dict[str, str] = {
    "Shirt": "shirt",
    "Blouse": "shirt",
    "Polo": "t-shirt",
    "T-Shirt": "t-shirt",
    "Longsleeve": "t-shirt",
    "Top": "t-shirt",
    "Body": "t-shirt",
    "Pants": "trousers",
    "Shorts": "trousers",
    "Jeans": "jeans",
    "Dress": "dress",
    "Skirt": "dress",
    "Outwear": "jacket",
    "Blazer": "jacket",
    "Hoodie": "jacket",
    "Undershirt": "t-shirt",
    "Shoes": "footwear",
    "Hat": "accessory",
    # Direct normalized names (used by fashion-curated)
    "shirt": "shirt",
    "t-shirt": "t-shirt",
    "trousers": "trousers",
    "jeans": "jeans",
    "dress": "dress",
    "jacket": "jacket",
    "footwear": "footwear",
    "accessory": "accessory",
}

TARGET_CATEGORIES = [
    "shirt",
    "t-shirt",
    "trousers",
    "jeans",
    "dress",
    "jacket",
    "footwear",
    "accessory",
]


def load_manifest(data_dir: Path, source_tag: str) -> tuple[list[tuple[Path, str, str]], Counter]:
    """Load real (image_path, mapped_category, source_tag) pairs from images.csv."""
    csv_path = data_dir / "images.csv"
    if not csv_path.is_file():
        raise FileNotFoundError(f"Could not find {csv_path}.")

    img_dir = None
    for candidate_name in ("images_original", "images_compressed", "images"):
        cand = data_dir / candidate_name
        if cand.is_dir():
            img_dir = cand
            break
    if img_dir is None:
        raise FileNotFoundError(f"No images directory under {data_dir}.")

    def validate_image_file(path: Path) -> bool:
        try:
            from PIL import Image

            with Image.open(path) as im:
                im.verify()
            return True
        except Exception:
            return False

    records: list[tuple[Path, str, str]] = []
    skipped = Counter()
    missing_or_corrupt = 0

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            raw_label = (row.get("label") or "").strip()
            mapped = LABEL_MAP.get(raw_label)
            if not mapped:
                skipped[raw_label or "unknown"] += 1
                continue
            img_id = (row.get("image") or "").strip()
            if not img_id:
                continue
            candidate = img_dir / f"{img_id}.jpg"
            if not candidate.is_file():
                matches = list(img_dir.glob(f"{img_id}.*"))
                if not matches:
                    missing_or_corrupt += 1
                    continue
                candidate = matches[0]
            if not validate_image_file(candidate):
                missing_or_corrupt += 1
                continue
            records.append((candidate, mapped, source_tag))

    if missing_or_corrupt:
        print(f"[{source_tag}] Skipped {missing_or_corrupt} missing/unreadable image(s).")
    return records, skipped


def split_stratified(records: list[tuple[Path, str, str]], seed: int = 42):
    """Stratify by (category, source_tag) so both phone & studio photos appear in train/val/test."""
    rng = random.Random(seed)
    by_group: dict[tuple[str, str], list[Path]] = {}
    for path, label, src in records:
        by_group.setdefault((label, src), []).append(path)

    train, val, test = [], [], []
    for (label, src), paths in sorted(by_group.items()):
        paths = list(paths)
        rng.shuffle(paths)
        n = len(paths)
        if n < 5:
            print(f"Skipping sparse group ({label}, {src}) ({n} images; need >= 5).")
            continue
        n_val = max(1, int(round(n * 0.15)))
        n_test = max(1, int(round(n * 0.15)))
        n_train = n - n_val - n_test
        train.extend((p, label, src) for p in paths[:n_train])
        val.extend((p, label, src) for p in paths[n_train : n_train + n_val])
        test.extend((p, label, src) for p in paths[n_train + n_val :])

    rng.shuffle(train)
    rng.shuffle(val)
    rng.shuffle(test)
    return train, val, test


def build_tf_dataset(items, class_to_idx, batch_size: int, training: bool, img_size: int = 224):
    import tensorflow as tf

    paths = [str(p) for p, _, _ in items]
    labels = [class_to_idx[lbl] for _, lbl, _ in items]
    ds = tf.data.Dataset.from_tensor_slices((paths, labels))

    def load_and_preprocess(path, label):
        raw = tf.io.read_file(path)
        img = tf.image.decode_image(raw, channels=3, expand_animations=False)
        img.set_shape([None, None, 3])
        img = tf.image.resize(img, [img_size, img_size])
        img = tf.cast(img, tf.float32)
        img = (img / 127.5) - 1.0  # MobileNetV2 range [-1, 1]
        return img, label

    ds = ds.map(load_and_preprocess, num_parallel_calls=tf.data.AUTOTUNE)
    if training:
        ds = ds.shuffle(min(len(items), 1536))
    return ds.batch(batch_size).prefetch(tf.data.AUTOTUNE)


def evaluate_split(model, items, class_names, class_to_idx, batch_size: int):
    import numpy as np

    ds = build_tf_dataset(items, class_to_idx, batch_size, training=False)
    loss, acc = model.evaluate(ds, verbose=0)
    y_true, y_pred = [], []
    for batch_x, batch_y in ds:
        preds = np.argmax(model.predict(batch_x, verbose=0), axis=1)
        y_true.extend(batch_y.numpy().tolist())
        y_pred.extend(preds.tolist())

    per_class = {}
    for idx, cname in enumerate(class_names):
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == idx and p == idx)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != idx and p == idx)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == idx and p != idx)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        per_class[cname] = {
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "support": tp + fn,
        }
    return float(acc), float(loss), per_class


def main() -> int:
    parser = argparse.ArgumentParser(description="Train StyleNest MobileNetV2 garment classifier.")
    parser.add_argument("--data-dir", type=Path, required=True, help="Primary phone-photo dataset.")
    parser.add_argument("--extra-dir", type=Path, action="append", default=[], help="Extra curated dataset(s).")
    parser.add_argument("--out-model", type=Path, default=MODELS_DIR / "clothing_classifier.keras")
    parser.add_argument("--out-classes", type=Path, default=MODELS_DIR / "class_names.json")
    parser.add_argument("--out-metrics", type=Path, default=MODELS_DIR / "metrics.json")
    parser.add_argument("--epochs", type=int, default=12, help="Warm-up epochs with frozen base.")
    parser.add_argument("--fine-tune-epochs", type=int, default=8, help="Fine-tuning epochs.")
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    import tensorflow as tf
    from tensorflow.keras import layers, models

    print(f"Python {sys.version.split()[0]} · TensorFlow {tf.__version__}")
    records, skipped = load_manifest(args.data_dir, source_tag="phone")
    print(f"[phone] Loaded {len(records)} images (skipped unmapped: {dict(skipped)})")

    for idx, extra in enumerate(args.extra_dir):
        if extra.is_dir():
            ext_recs, ext_skip = load_manifest(extra, source_tag=f"curated_{idx}")
            print(f"[curated_{idx}] Loaded {len(ext_recs)} images from {extra.name} (skipped: {dict(ext_skip)})")
            records.extend(ext_recs)

    train_items, val_items, test_items = split_stratified(records, seed=args.seed)
    class_names = sorted({lbl for _, lbl, _ in train_items})
    class_to_idx = {c: i for i, c in enumerate(class_names)}

    train_counts = Counter(lbl for _, lbl, _ in train_items)
    print(f"\nClasses ({len(class_names)}): {class_names}")
    print(f"Train counts: {dict(sorted(train_counts.items()))}")
    print(f"Splits -> train: {len(train_items)}, val: {len(val_items)}, test: {len(test_items)}")

    train_ds = build_tf_dataset(train_items, class_to_idx, args.batch_size, training=True)
    val_ds = build_tf_dataset(val_items, class_to_idx, args.batch_size, training=False)

    # Sqrt-damped class weights prevent low-precision collapse on minority classes (shirt/dress)
    total = sum(train_counts.values())
    class_weights = {
        class_to_idx[c]: float((total / (len(class_names) * train_counts[c])) ** 0.5)
        for c in class_names
    }

    aug = models.Sequential(
        [
            layers.RandomFlip("horizontal"),
            layers.RandomRotation(0.09),
            layers.RandomTranslation(0.06, 0.06),
            layers.RandomZoom(0.12),
            layers.RandomContrast(0.15),
        ],
        name="augmentation",
    )

    weights_file = (
        Path.home()
        / ".keras"
        / "models"
        / "mobilenet_v2_weights_tf_dim_ordering_tf_kernels_1.0_224_no_top.h5"
    )
    base = tf.keras.applications.MobileNetV2(
        input_shape=(224, 224, 3),
        include_top=False,
        weights=str(weights_file) if weights_file.is_file() else "imagenet",
    )
    base.trainable = False

    inputs = layers.Input(shape=(224, 224, 3))
    x = aug(inputs)
    x = base(x, training=False)
    x = layers.GlobalAveragePooling2D()(x)
    x = layers.Dropout(0.35)(x)
    x = layers.Dense(128, activation="swish")(x)
    x = layers.Dropout(0.20)(x)
    outputs = layers.Dense(len(class_names), activation="softmax")(x)
    model = models.Model(inputs, outputs, name="stylenest_mobilenetv2_v2")

    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate=1e-3),
        loss="sparse_categorical_crossentropy",
        metrics=["accuracy"],
    )

    args.out_model.parent.mkdir(parents=True, exist_ok=True)
    checkpoint_cb = tf.keras.callbacks.ModelCheckpoint(
        str(args.out_model), monitor="val_accuracy", save_best_only=True
    )
    plateau_cb = tf.keras.callbacks.ReduceLROnPlateau(
        monitor="val_loss", factor=0.5, patience=2, min_lr=1e-6, verbose=1
    )

    print("\n--- Phase 1: Frozen MobileNetV2 warm-up ---")
    model.fit(
        train_ds,
        validation_data=val_ds,
        epochs=args.epochs,
        class_weight=class_weights,
        callbacks=[
            tf.keras.callbacks.EarlyStopping(
                monitor="val_accuracy", patience=3, restore_best_weights=True
            ),
            plateau_cb,
            checkpoint_cb,
        ],
        verbose=2,
    )

    if args.fine_tune_epochs > 0:
        print("\n--- Phase 2: Fine-tuning top 50 MobileNetV2 layers (BatchNorm frozen) ---")
        base.trainable = True
        for layer in base.layers[:-50]:
            layer.trainable = False
        for layer in base.layers:
            if isinstance(layer, layers.BatchNormalization):
                layer.trainable = False
        model.compile(
            optimizer=tf.keras.optimizers.Adam(learning_rate=5e-5),
            loss="sparse_categorical_crossentropy",
            metrics=["accuracy"],
        )
        model.fit(
            train_ds,
            validation_data=val_ds,
            epochs=args.fine_tune_epochs,
            class_weight=class_weights,
            callbacks=[
                tf.keras.callbacks.EarlyStopping(
                    monitor="val_accuracy", patience=3, restore_best_weights=True
                ),
                tf.keras.callbacks.ReduceLROnPlateau(
                    monitor="val_loss", factor=0.5, patience=2, min_lr=5e-6, verbose=1
                ),
                checkpoint_cb,
            ],
            verbose=2,
        )

    print("\n--- Held-out Test Set Evaluation (best saved checkpoint) ---")
    if args.out_model.is_file():
        model = tf.keras.models.load_model(args.out_model)

    test_acc, test_loss, per_class = evaluate_split(model, test_items, class_names, class_to_idx, args.batch_size)
    phone_test = [it for it in test_items if it[2] == "phone"]
    phone_acc, phone_loss, phone_per_class = evaluate_split(
        model, phone_test, class_names, class_to_idx, args.batch_size
    ) if phone_test else (0.0, 0.0, {})

    missing_targets = [c for c in TARGET_CATEGORIES if c not in class_names]
    metrics = {
        "dataset": "Clothing Dataset (Full) + Fashion Product Images (Men & Women balanced)",
        "architecture": "MobileNetV2 v2 (Transfer learning + top-50 fine-tuning, sqrt class weights)",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "test_accuracy": round(test_acc, 4),
        "test_loss": round(test_loss, 4),
        "phone_test_accuracy": round(phone_acc, 4),
        "phone_test_loss": round(phone_loss, 4),
        "splits": {"train": len(train_items), "val": len(val_items), "test": len(test_items), "phone_test": len(phone_test)},
        "classes": class_names,
        "missing_categories": missing_targets,
        "per_class": per_class,
        "phone_per_class": phone_per_class,
    }

    args.out_classes.write_text(json.dumps(class_names, indent=2), encoding="utf-8")
    args.out_metrics.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    print(f"\nCOMBINED TEST ACCURACY: {test_acc * 100:.2f}% (loss={test_loss:.4f})")
    print(f"REAL PHONE-ONLY TEST ACCURACY: {phone_acc * 100:.2f}% (n={len(phone_test)})")
    print(f"MISSING CLASSES: {missing_targets}")
    print(f"Saved model -> {args.out_model}")
    print(f"Saved metrics -> {args.out_metrics}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
