"""Real wardrobe analytics, streaks, unworn alerts, and history aggregation."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any


def _parse_iso_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and len(value) >= 10:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _as_utc_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc).date()
        return value.astimezone(timezone.utc).date()
    return _parse_iso_date(value)


def compute_wear_streak(history_docs: list[dict], today: date | None = None) -> dict[str, int]:
    """Compute current and longest consecutive-day wear streaks from real history."""
    ref = today or datetime.now(timezone.utc).date()
    unique_days = sorted({d for doc in history_docs if (d := _parse_iso_date(doc.get("worn_date"))) is not None})
    if not unique_days:
        return {"current": 0, "longest": 0, "unique_days": 0}

    longest = 1
    run = 1
    for i in range(1, len(unique_days)):
        if (unique_days[i] - unique_days[i - 1]).days == 1:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 1

    day_set = set(unique_days)
    # Streak counts as active if user logged today or yesterday
    cursor = ref if ref in day_set else (ref - timedelta(days=1) if (ref - timedelta(days=1)) in day_set else None)
    current = 0
    while cursor is not None and cursor in day_set:
        current += 1
        cursor -= timedelta(days=1)

    return {"current": current, "longest": longest, "unique_days": len(unique_days)}


def compute_category_breakdown(items: list[dict]) -> list[dict[str, Any]]:
    """Aggregate item count and total wears per category."""
    total_items = len(items) or 1
    counts: Counter[str] = Counter()
    wears: Counter[str] = Counter()
    for item in items:
        cat = (item.get("category") or "other").strip().lower()
        counts[cat] += 1
        wears[cat] += int(item.get("wear_count") or 0)

    rows = []
    for cat, cnt in counts.most_common():
        rows.append(
            {
                "category": cat,
                "label": cat.replace("-", " ").title(),
                "count": cnt,
                "wears": wears[cat],
                "share_pct": round((cnt / total_items) * 100),
            }
        )
    return rows


def compute_colour_breakdown(items: list[dict], limit: int = 8) -> list[dict[str, Any]]:
    """Aggregate dominant wardrobe colours with real hex swatches."""
    total_items = len(items) or 1
    counts: Counter[str] = Counter()
    hexes: dict[str, str] = {}
    for item in items:
        cname = (item.get("color_name") or "Neutral").strip()
        counts[cname] += 1
        if cname not in hexes and item.get("color_hex"):
            hexes[cname] = str(item["color_hex"])

    rows = []
    for cname, cnt in counts.most_common(limit):
        rows.append(
            {
                "name": cname,
                "hex": hexes.get(cname, "#60A5FA"),
                "count": cnt,
                "share_pct": round((cnt / total_items) * 100),
            }
        )
    return rows


def compute_occasion_breakdown(history_docs: list[dict]) -> list[dict[str, Any]]:
    """Count logged wear entries by occasion."""
    total = len(history_docs) or 1
    counts: Counter[str] = Counter()
    for doc in history_docs:
        occ = (doc.get("occasion") or "casual").strip().lower()
        counts[occ] += 1
    return [
        {
            "occasion": occ,
            "label": occ.replace("-", " ").title(),
            "count": cnt,
            "share_pct": round((cnt / total) * 100),
        }
        for occ, cnt in counts.most_common()
    ]


def compute_monthly_activity(
    history_docs: list[dict],
    months: int = 6,
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Build worn-outfit counts across the last N calendar months."""
    ref = today or datetime.now(timezone.utc).date()
    counts: Counter[tuple[int, int]] = Counter()
    for doc in history_docs:
        d = _parse_iso_date(doc.get("worn_date"))
        if d is not None:
            counts[(d.year, d.month)] += 1

    # Walk backward N-1 months safely without external deps
    year, month = ref.year, ref.month
    slots: list[tuple[int, int]] = []
    for _ in range(max(1, months)):
        slots.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    slots.reverse()

    max_count = max((counts[s] for s in slots), default=0) or 1
    series = []
    for y, m in slots:
        c = counts[(y, m)]
        label = date(y, m, 1).strftime("%b")
        series.append(
            {
                "key": f"{y:04d}-{m:02d}",
                "label": label,
                "full_label": date(y, m, 1).strftime("%b %Y"),
                "count": c,
                "height_pct": round((c / max_count) * 100) if c > 0 else 0,
            }
        )
    return series


def compute_most_worn(items: list[dict], limit: int = 6) -> list[dict]:
    worn = [i for i in items if int(i.get("wear_count") or 0) > 0]
    worn.sort(key=lambda i: (-int(i.get("wear_count") or 0), str(i.get("name") or "").lower()))
    return worn[:limit]


def compute_unworn_alerts(
    items: list[dict],
    stale_days: int = 45,
    limit: int = 8,
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Flag items never worn or unworn for `stale_days`+ days."""
    ref = today or datetime.now(timezone.utc).date()
    alerts: list[dict[str, Any]] = []
    for item in items:
        wear_count = int(item.get("wear_count") or 0)
        last_worn = _as_utc_date(item.get("last_worn_at"))
        created = _as_utc_date(item.get("created_at"))
        if wear_count == 0 or last_worn is None:
            age_days = max(0, (ref - created).days) if created else 0
            alerts.append(
                {
                    "item": item,
                    "reason": "Never worn yet",
                    "days_since": age_days,
                    "never_worn": True,
                }
            )
        else:
            gap = (ref - last_worn).days
            if gap >= stale_days:
                alerts.append(
                    {
                        "item": item,
                        "reason": f"Unworn for {gap} days",
                        "days_since": gap,
                        "never_worn": False,
                    }
                )

    # Prioritise longest-unworn first, then never-worn items
    alerts.sort(key=lambda a: (0 if not a["never_worn"] else 1, -a["days_since"]))
    return alerts[:limit]


def build_insights_summary(
    items: list[dict],
    history_docs: list[dict],
    saved_outfits_count: int = 0,
    planned_count: int = 0,
    feedback_docs: list[dict] | None = None,
    stale_days: int = 45,
    today: date | None = None,
) -> dict[str, Any]:
    """Assemble all real Stage 6 insights metrics for one user."""
    active_items = [i for i in items if (i.get("status") or "clean") != "donated"]
    total_items = len(active_items)
    worn_items_count = sum(1 for i in active_items if int(i.get("wear_count") or 0) > 0)
    utilization_pct = round((worn_items_count / total_items) * 100) if total_items else 0
    total_piece_wears = sum(int(i.get("wear_count") or 0) for i in active_items)

    fb = feedback_docs or []
    likes = sum(1 for f in fb if int(f.get("rating") or 0) > 0)
    dislikes = sum(1 for f in fb if int(f.get("rating") or 0) < 0)

    streak = compute_wear_streak(history_docs, today=today)
    unworn = compute_unworn_alerts(active_items, stale_days=stale_days, limit=12, today=today)

    return {
        "total_items": total_items,
        "worn_items_count": worn_items_count,
        "utilization_pct": utilization_pct,
        "total_wear_logs": len(history_docs),
        "total_piece_wears": total_piece_wears,
        "saved_outfits": saved_outfits_count,
        "planned_count": planned_count,
        "streak": streak,
        "likes": likes,
        "dislikes": dislikes,
        "categories": compute_category_breakdown(active_items),
        "colours": compute_colour_breakdown(active_items),
        "occasions": compute_occasion_breakdown(history_docs),
        "monthly": compute_monthly_activity(history_docs, months=6, today=today),
        "most_worn": compute_most_worn(active_items, limit=6),
        "unworn_alerts": unworn,
        "stale_days": stale_days,
    }
