"""Shared domain constants and validation helpers for StyleNest."""

from __future__ import annotations

import re

CATEGORIES: list[tuple[str, str]] = [
    ("shirt", "Shirt"),
    ("t-shirt", "T-shirt"),
    ("trousers", "Trousers"),
    ("jeans", "Jeans"),
    ("dress", "Dress"),
    ("jacket", "Jacket"),
    ("footwear", "Footwear"),
    ("accessory", "Accessory"),
]

OCCASIONS: list[tuple[str, str]] = [
    ("college", "College"),
    ("office", "Office"),
    ("casual", "Casual"),
    ("party", "Party"),
    ("festive", "Festive"),
    ("wedding", "Wedding"),
    ("gym", "Gym"),
    ("travel", "Travel"),
]

SEASONS: list[tuple[str, str]] = [
    ("spring", "Spring"),
    ("summer", "Summer"),
    ("monsoon", "Monsoon"),
    ("autumn", "Autumn"),
    ("winter", "Winter"),
    ("all-season", "All-season"),
]

STYLE_TAGS: list[tuple[str, str]] = [
    ("minimal", "Minimal"),
    ("classic", "Classic"),
    ("smart-casual", "Smart casual"),
    ("streetwear", "Streetwear"),
    ("ethnic", "Ethnic / Festive"),
    ("relaxed", "Relaxed"),
    ("sporty", "Sporty"),
    ("monochrome", "Monochrome"),
]

PREFERRED_COLOURS: list[tuple[str, str]] = [
    ("Plum", "#3B1F4A"),
    ("Coral", "#FF6B5E"),
    ("Marigold", "#F4B740"),
    ("Sage", "#7FA88A"),
    ("Ivory", "#F4ECE1"),
    ("Black", "#1E1A24"),
    ("Navy", "#243456"),
    ("Camel", "#C69C6D"),
    ("Blush", "#E8B4B8"),
    ("Olive", "#6B7B47"),
    ("Denim", "#4E6E91"),
    ("Burgundy", "#6E233A"),
]

TEMP_UNITS: tuple[str, ...] = ("C", "F")
THEME_CHOICES: tuple[str, ...] = ("system", "light", "dark")

CATEGORY_KEYS = {k for k, _ in CATEGORIES}
OCCASION_KEYS = {k for k, _ in OCCASIONS}
SEASON_KEYS = {k for k, _ in SEASONS}
STYLE_KEYS = {k for k, _ in STYLE_TAGS}
COLOUR_NAMES = {name for name, _ in PREFERRED_COLOURS}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def is_valid_email(email: str) -> bool:
    return bool(email and len(email) <= 254 and EMAIL_RE.match(email))


def sanitize_choices(values: list[str], allowed: set[str]) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in values or []:
        val = (raw or "").strip()
        if val in allowed and val not in seen:
            seen.add(val)
            cleaned.append(val)
    return cleaned
