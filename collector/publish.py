#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Publish collector output to the places that need it:
  data/feed.json            -> docs/data/feed.json  (GitHub Pages dashboard)
  data/stats.json           -> docs/data/stats.json
  data/feed.json            -> app/app/src/main/assets/feed_snapshot.json (bundled sample)
  collector/sources_x.json  -> app/app/src/main/assets/sources_x.json
  app/app/src/main/assets/sources_youtube.json -> empty legacy stub (X-only; kept so the
    existing GitHub workflow `git add` path stays valid)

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

    # Editorial rollups mirror: data/editorial_metrics.json (canonical live copy is
    # also embedded in data/stats.json -> editorial_metrics).
    em = DATA / "editorial_metrics.json"
    if em.exists():
        shutil.copyfile(em, DOCS_DATA / "editorial_metrics.json")
        print(f"[copy] {em} -> {DOCS_DATA / 'editorial_metrics.json'}")
    else:
        try:
            st = json.loads((DATA / "stats.json").read_text(encoding="utf-8"))
            if isinstance(st.get("editorial_metrics"), dict):
                (DATA / "editorial_metrics.json").write_text(
                    json.dumps(st["editorial_metrics"], ensure_ascii=False, indent=1) + "\n",
                    encoding="utf-8",
                )
                shutil.copyfile(DATA / "editorial_metrics.json", DOCS_DATA / "editorial_metrics.json")
                print("[write] data/editorial_metrics.json (from stats.json)")
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] editorial_metrics mirror skipped: {exc}")

    feed = DATA / "feed.json"
    if feed.exists():
        shutil.copyfile(feed, ASSETS / "feed_snapshot.json")
        print(f"[copy] {feed} -> {ASSETS / 'feed_snapshot.json'}")

    # Legacy compatibility asset path: the product is X-only. Keep an empty stub
    # because the (un-editable) GitHub workflow still runs `git add` on this path.
    out = {
        "version": 2,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "note_fa": "این برنامه فقط ایکس را رصد می‌کند؛ این فایل برای سازگاری با گردش‌کار موجود خالی نگه داشته می‌شود.",
        "total": 0,
        "channels": [],
    }
    (ASSETS / "sources_youtube.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"[write] {ASSETS / 'sources_youtube.json'} (legacy empty stub, 0 channels)")

    if SOURCES_X.exists():
        shutil.copyfile(SOURCES_X, ASSETS / "sources_x.json")
        print(f"[copy] {SOURCES_X} -> {ASSETS / 'sources_x.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
