#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Publish collector output to the places that need it:
  data/feed.json            -> docs/data/feed.json  (GitHub Pages dashboard)
  data/stats.json           -> docs/data/stats.json
  data/feed.json            -> app/app/src/main/assets/feed_snapshot.json (bundled sample)
  collector/sources_config.json (youtube_channels) -> app/app/src/main/assets/sources_youtube.json
  collector/sources_x.json  -> app/app/src/main/assets/sources_x.json

Pure stdlib. Run after collector/monitor.py:
  python3 collector/publish.py
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DOCS_DATA = ROOT / "docs" / "data"
ASSETS = ROOT / "app" / "app" / "src" / "main" / "assets"
CONFIG = ROOT / "collector" / "sources_config.json"
SOURCES_X = ROOT / "collector" / "sources_x.json"

CATEGORY_LABEL_FA = {
    "iran": "ایران و تحولات مرتبط",
    "conflict": "جنگ و تقابل ایران و اسرائیل",
    "resistance": "محور مقاومت و جبهه‌های منطقه‌ای",
    "internal": "بحران‌ها و اختلافات داخلی اسرائیل",
    "intel": "اطلاعات، جاسوسی و نفوذ",
    "cyber": "حملات سایبری و هک",
    "expose": "افشاگری‌ها و گزارش‌های اختصاصی",
}


def main() -> int:
    DOCS_DATA.mkdir(parents=True, exist_ok=True)
    ASSETS.mkdir(parents=True, exist_ok=True)

    for name in ("feed.json", "stats.json"):
        src = DATA / name
        if src.exists():
            shutil.copyfile(src, DOCS_DATA / name)
            print(f"[copy] {src} -> {DOCS_DATA / name}")

    feed = DATA / "feed.json"
    if feed.exists():
        shutil.copyfile(feed, ASSETS / "feed_snapshot.json")
        print(f"[copy] {feed} -> {ASSETS / 'feed_snapshot.json'}")

    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    channels = []
    for ch in cfg.get("youtube_channels", []):
        channels.append({
            "name": ch.get("name", ""),
            "name_fa": ch.get("name_fa", ch.get("name", "")),
            "handle": ch.get("handle", ""),
            "channel_id": ch.get("channel_id", ""),
            "url": ch.get("url") or f"https://www.youtube.com/channel/{ch.get('channel_id','')}",
            "category": ch.get("category_hint", "internal"),
            "category_label_fa": CATEGORY_LABEL_FA.get(ch.get("category_hint", "internal"), ""),
            "focus_fa": ch.get("focus_fa", ""),
        })
    out = {
        "version": 1,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "note_fa": "کانال‌های عبری‌زبان یوتیوب که RSS رسمی آن‌ها با پاسخ ۲۰۰ و ویدئوهای واقعی عبری تأیید شده است؛ هیچ کانال ساختگی وجود ندارد.",
        "total": len(channels),
        "channels": channels,
    }
    (ASSETS / "sources_youtube.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"[write] {ASSETS / 'sources_youtube.json'} ({len(channels)} channels)")

    if SOURCES_X.exists():
        shutil.copyfile(SOURCES_X, ASSETS / "sources_x.json")
        print(f"[copy] {SOURCES_X} -> {ASSETS / 'sources_x.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
