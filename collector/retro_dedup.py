#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Retroactively deduplicate data/feed.json and refresh derived stats.

Used once after adding collector/dedup.py (and re-runnable safely: dedupe is
idempotent because dup_count/note_fa history is preserved and note_fa suffix is
never doubled).

    python3 collector/retro_dedup.py
    python3 collector/publish.py   # mirror to docs/data + app asset snapshot

Never touches seen_ids.json (removed duplicate IDs stay in seen_ids so they can
never reappear) and preserves every unrelated stats key (candidate_sources_*,
x_twikit_rotation, ...).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
COLLECTOR = Path(__file__).resolve().parent
if str(COLLECTOR) not in sys.path:
    sys.path.insert(0, str(COLLECTOR))

from dedup import dedupe_items  # noqa: E402


def load_json(path: Path, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001
        return default


def dump_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def parse_dt(value: Any) -> Any:
    if not value:
        return None
    try:
        s = str(value).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:  # noqa: BLE001
        return None


def count_by(field: str, items: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for it in items:
        val = str(it.get(field, "unknown"))
        out[val] = out.get(val, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


def main() -> int:
    feed_path = DATA / "feed.json"
    stats_path = DATA / "stats.json"
    feed = load_json(feed_path, None)
    stats = load_json(stats_path, {})
    if not isinstance(feed, dict) or not isinstance(feed.get("items"), list):
        print(f"[fatal] cannot read feed: {feed_path}", file=sys.stderr)
        return 2

    before = list(feed["items"])
    before_by_type = count_by("source_type", before)

    kept, report = dedupe_items(before)

    after_by_type = count_by("source_type", kept)
    removed_by_type = report["removed_by_source_type"]
    cross_removed = 0
    # removed duplicates that belonged to cross-platform clusters
    by_id_type = {it.get("id"): it.get("source_type") for it in before}
    for cl in report["clusters"]:
        if cl.get("cross_platform"):
            for did in cl.get("dropped_ids", []):
                if by_id_type.get(did) is None:
                    cross_removed += 1

    feed["items"] = kept
    feed["total_items"] = len(kept)
    feed["dedup_applied"] = {
        "input_items": report["input"],
        "output_items": report["output"],
        "removed": report["removed"],
        "clusters_merged": report["clusters_merged"],
        "cross_platform_clusters": report["cross_platform_clusters"],
        "removed_by_source_type": removed_by_type,
        "note_fa": "حذف تکراری‌ها و هم‌پوشان‌ها با collector/dedup.py؛ dup_count روی آیتم باقی‌مانده ثبت شده است.",
    }

    # ---- refresh stats while preserving everything else ---- #
    stats["total_items"] = len(kept)
    stats["by_source_type"] = after_by_type
    stats["by_category"] = count_by("category", kept)
    stats["by_priority"] = count_by("priority", kept)
    stats["by_translation_source"] = count_by("translation_source", kept)

    now = parse_dt(stats.get("last_run_utc")) or parse_dt(feed.get("generated_at")) or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=24)
    last_24h = [it for it in kept if (parse_dt(it.get("published_at")) or now) >= cutoff]
    stats["last_24h"] = {
        "total": len(last_24h),
        "by_priority": count_by("priority", last_24h),
        "by_category": count_by("category", last_24h),
        "by_source_type": count_by("source_type", last_24h),
    }
    seen = load_json(DATA / "seen_ids.json", {"ids": {}})
    if isinstance(seen, dict) and isinstance(seen.get("ids"), dict):
        stats["seen_ids_total"] = len(seen["ids"])

    stats["dedup"] = {
        "input_items": report["input"],
        "output_items": report["output"],
        "removed_this_run": report["removed"],
        "clusters_merged": report["clusters_merged"],
        "cross_platform_clusters": report["cross_platform_clusters"],
        "removed_by_source_type": removed_by_type,
        "note_fa": (
            "حذف تکراری‌ها و هم‌پوشان‌های ایکس و یوتیوب: عنوان نرمال‌شدهٔ یکسان، یا هم‌پوشانی توکنی "
            "بالا (Jaccard/containment) در بازهٔ ۷۲ ساعت؛ برنده بر اساس اولویت، اعتبار منبع، "
            "محتوای غنی‌تر و زمان انتشار زودتر انتخاب می‌شود و تعداد منابع دیگر در dup_count ثبت می‌شود. "
            "شناسه‌های seen_ids هرگز حذف نمی‌شوند تا آیتم‌های تکراری دوباره برنگردند."
        ),
    }

    dump_json(feed_path, feed)
    dump_json(stats_path, stats)

    print(f"[retro-dedup] total: {len(before)} -> {len(kept)} (removed {report['removed']})")
    print(f"[retro-dedup] by_source_type before: {before_by_type}")
    print(f"[retro-dedup] by_source_type after:  {after_by_type}")
    print(f"[retro-dedup] removed by source_type: {removed_by_type}")
    print(f"[retro-dedup] clusters merged: {report['clusters_merged']} | cross-platform clusters: {report['cross_platform_clusters']}")
    print(f"[retro-dedup] feed -> {feed_path}")
    print(f"[retro-dedup] stats -> {stats_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
