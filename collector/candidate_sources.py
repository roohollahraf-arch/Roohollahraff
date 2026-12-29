#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Candidate source discovery tracker — Hebrew OSINT Monitor (X + YouTube only)
==========================================================================
Automatically tracks NEW X handles / YouTube channels that are NOT in the
verified source banks (`collector/sources_x.json`, `collector/sources_config.json`)
but produce passing, relevant 🔴 critical / 🟠 high items.

How it works
------------
* Every run of `collector/monitor.py` feeds the final (post-filter) feed items
  into `build_candidate_update()`.
* Only items with priority in ("critical", "high") are considered; ⚪ supplemental
  (and 🟡 medium) items are ignored.
* Known sources are skipped:
    - X: lowercase handles from `collector/sources_x.json` (161)
    - YouTube: channel IDs + normalized names/handles from `collector/sources_config.json` (27)
* Each unknown source is keyed by `x:{handle_lower}` or `yt:{channel_id_or_name}`.
  The same `item_id` is NEVER counted twice (checked via `item_id_hashes`, so the
  cap on the displayed `item_ids` list cannot cause double counting).
* `status` becomes "recommended" once `count >= 3` distinct real 🔴/🟠 items;
  below that it stays "watching".
* State is written atomically to `data/candidate_sources.json` (capped at the top
  200 entries) AND mirrored into `data/stats.json`:
    - candidate_sources_summary  (compact: totals + top 15 recommended)
    - candidate_sources_mirror   (full entries + sequence, so the state survives
                                  GitHub Actions commits even if the workflow does
                                  not `git add data/candidate_sources.json`)
    - candidate_sources_updated_utc

Standalone usage (seed / manual re-scan of the current feed):
    python3 collector/candidate_sources.py            # update data files from data/feed.json
    python3 collector/candidate_sources.py --dry-run  # print summary only, write nothing
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
COLLECTOR_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
CONFIG_PATH = COLLECTOR_DIR / "sources_config.json"
SOURCES_X_PATH = COLLECTOR_DIR / "sources_x.json"

TRACKED_PRIORITIES: Tuple[str, ...] = ("critical", "high")
PRIORITY_SAMPLE_RANK = {"critical": 2, "high": 1}
PROMOTION_THRESHOLD = 3
MAX_ENTRIES = 200
MAX_ITEM_IDS = 25
MAX_ITEM_HASHES = 300
TOP_RECOMMENDED_LIMIT = 15

X_STATUS_URL_RE = re.compile(
    r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/(?:status|statuses)(?:/|$)",
    re.I,
)
X_PROFILE_URL_RE = re.compile(
    r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/?$",
    re.I,
)
YT_CHANNEL_URL_RE = re.compile(r"youtube\.com/channel/(UC[A-Za-z0-9_-]{10,})")
X_HANDLE_RE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
X_RESERVED_HANDLES = {
    "i", "web", "home", "search", "intent", "share", "hashtag", "explore",
    "notifications", "messages", "settings", "login", "signup", "tos", "privacy",
}

NOTE_FA = (
    "منابع کاندیدای کشف‌شدهٔ خودکار: حساب‌های ایکس یا کانال‌های یوتیوب تازه‌ای که در فهرست منابع تأییدشده "
    "(sources_x.json / sources_config.json) نیستند ولی ویدئوی واجد شرایط 🔴 فوق‌العاده مهم یا 🟠 بسیار مهم "
    "تولید کرده‌اند. هر منبع با کلید یکتا (x:handle یا yt:channel_id/name) ردیابی می‌شود؛ هر item_id فقط یک بار "
    "شمرده می‌شود. با رسیدن به ۳ ویدئوی متمایز 🔴/🟠 وضعیت به «recommended» (پیشنهاد افزودن به منابع تأییدشده) "
    "تغییر می‌کند و پیش از آن «watching» است."
)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(dt: Optional[datetime] = None) -> str:
    dt = dt or now_utc()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def load_json(path: Path, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def dump_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def normalize_name(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    text = text.lstrip("@").strip()
    return " ".join(text.split())


def item_id_hash(item_id: str) -> str:
    return hashlib.sha1(str(item_id).encode("utf-8")).hexdigest()[:16]


def clean_handle(value: Any) -> str:
    return str(value or "").strip().lstrip("@").strip()


# --------------------------------------------------------------------------- #
# known verified source banks
# --------------------------------------------------------------------------- #
def build_known_sets(cfg: Optional[Dict[str, Any]], sources_x: Optional[Dict[str, Any]]) -> Dict[str, set]:
    """Build the known-source lookup sets from the two verified source files."""
    x_handles: set = set()
    if isinstance(sources_x, dict):
        for acc in sources_x.get("accounts", []) or []:
            if not isinstance(acc, dict):
                continue
            for field in ("handle", "username"):
                h = clean_handle(acc.get(field))
                if h:
                    x_handles.add(h.lower())
            m = X_PROFILE_URL_RE.match(str(acc.get("url") or "").strip())
            if m:
                x_handles.add(m.group(1).lower())

    yt_ids: set = set()
    yt_names: set = set()
    if isinstance(cfg, dict):
        for ch in cfg.get("youtube_channels", []) or []:
            if not isinstance(ch, dict):
                continue
            cid = str(ch.get("channel_id") or "").strip()
            if cid:
                yt_ids.add(cid)
            m = YT_CHANNEL_URL_RE.search(str(ch.get("url") or ""))
            if m:
                yt_ids.add(m.group(1))
            for field in ("name", "name_fa", "handle"):
                val = ch.get(field)
                if val:
                    norm = normalize_name(val)
                    if norm:
                        yt_names.add(norm)
            h = clean_handle(ch.get("handle"))
            if h:
                yt_names.add(normalize_name(h))
    return {"x_handles": x_handles, "yt_channel_ids": yt_ids, "yt_names": yt_names}


# --------------------------------------------------------------------------- #
# source identity extraction
# --------------------------------------------------------------------------- #
def extract_x_handle(item: Dict[str, Any]) -> Optional[str]:
    for field in ("source_handle", "x_handle", "_x_handle", "author_handle", "screen_name"):
        h = clean_handle(item.get(field))
        if h and X_HANDLE_RE.match(h) and h.lower() not in X_RESERVED_HANDLES:
            return h
    url = str(item.get("url") or "").strip()
    m = X_STATUS_URL_RE.match(url)
    if m:
        h = m.group(1)
        if h.lower() not in X_RESERVED_HANDLES:
            return h
    return None


def source_identity(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Return a stable identity dict for the item's source, or None if undetermined."""
    st = str(item.get("source_type") or "").strip().lower()
    if st == "x":
        handle = extract_x_handle(item)
        if not handle:
            return None
        name = str(item.get("source_name") or "").strip() or f"@{handle}"
        return {
            "source_type": "x",
            "key": f"x:{handle.lower()}",
            "handle_or_id": handle,
            "name": name,
            "url": f"https://x.com/{handle}",
            "channel_id": "",
        }
    if st == "youtube":
        cid = str(item.get("channel_id") or "").strip()
        if not cid:
            m = YT_CHANNEL_URL_RE.search(str(item.get("source_url") or ""))
            if m:
                cid = m.group(1)
        name = str(item.get("source_name") or "").strip()
        source_url = str(item.get("source_url") or "").strip()
        if cid:
            return {
                "source_type": "youtube",
                "key": f"yt:{cid}",
                "handle_or_id": cid,
                "name": name or cid,
                "url": source_url or f"https://www.youtube.com/channel/{cid}",
                "channel_id": cid,
            }
        nname = normalize_name(name)
        if not nname:
            return None
        return {
            "source_type": "youtube",
            "key": f"yt:{nname}",
            "handle_or_id": nname,
            "name": name,
            "url": source_url,
            "channel_id": "",
        }
    return None


def is_known_source(identity: Dict[str, Any], known: Dict[str, set]) -> bool:
    if identity.get("source_type") == "x":
        return clean_handle(identity.get("handle_or_id")).lower() in known.get("x_handles", set())
    if identity.get("source_type") == "youtube":
        cid = str(identity.get("channel_id") or "").strip()
        if cid and cid in known.get("yt_channel_ids", set()):
            return True
        for field in ("name", "handle_or_id"):
            norm = normalize_name(identity.get(field))
            if norm and norm in known.get("yt_names", set()):
                return True
    return False


# --------------------------------------------------------------------------- #
# state load / merge
# --------------------------------------------------------------------------- #
def _normalize_loaded_entry(raw: Dict[str, Any]) -> Dict[str, Any]:
    e = copy.deepcopy(raw)
    key = str(e.get("key") or "").strip()
    e["key"] = key
    e["source_type"] = str(e.get("source_type") or ("x" if key.startswith("x:") else "youtube"))
    e.setdefault("handle_or_id", key.split(":", 1)[-1])
    e["handle_or_id"] = str(e.get("handle_or_id") or key.split(":", 1)[-1])
    e["name"] = str(e.get("name") or e["handle_or_id"])
    e["url"] = str(e.get("url") or "")
    ids = e.get("item_ids") if isinstance(e.get("item_ids"), list) else []
    e["item_ids"] = [str(x) for x in ids][-MAX_ITEM_IDS:]
    hashes = e.get("item_id_hashes") if isinstance(e.get("item_id_hashes"), list) else []
    if not hashes:
        hashes = [item_id_hash(x) for x in e["item_ids"]]
    e["item_id_hashes"] = [str(x) for x in hashes][-MAX_ITEM_HASHES:]
    e["count"] = int(e.get("count") or 0)
    e["critical_count"] = int(e.get("critical_count") or 0)
    e["high_count"] = int(e.get("high_count") or 0)
    cats = e.get("categories") if isinstance(e.get("categories"), dict) else {}
    e["categories"] = {str(k): int(v) for k, v in cats.items()}
    e["first_seen_at"] = e.get("first_seen_at")
    e["last_seen_at"] = e.get("last_seen_at")
    e["sample_title_fa"] = str(e.get("sample_title_fa") or "")
    e["sample_url"] = str(e.get("sample_url") or "")
    e["sample_priority"] = str(e.get("sample_priority") or "")
    e["status"] = str(e.get("status") or ("recommended" if e["count"] >= PROMOTION_THRESHOLD else "watching"))
    return e


def load_state(
    data_dir: Optional[Path] = None,
    candidate_path: Optional[Path] = None,
    stats_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Load previously persisted candidate state, merging the file and the stats mirror.

    Priority: state source with the highest `sequence` wins for duplicate keys;
    keys that exist only in the other source are kept (clean unique-key merge).
    """
    base = Path(data_dir) if data_dir else DATA_DIR
    cpath = Path(candidate_path) if candidate_path else base / "candidate_sources.json"
    spath = Path(stats_path) if stats_path else base / "stats.json"
    full = load_json(cpath, None)
    stats = load_json(spath, {})

    state_sources: List[Tuple[int, List[Any]]] = []
    if isinstance(full, dict) and isinstance(full.get("entries"), list) and full.get("entries"):
        state_sources.append((int(full.get("sequence") or 0), full.get("entries") or []))
    mirror = stats.get("candidate_sources_mirror") if isinstance(stats, dict) else None
    if isinstance(mirror, dict) and isinstance(mirror.get("entries"), list) and mirror.get("entries"):
        state_sources.append((int(mirror.get("sequence") or 0), mirror.get("entries") or []))
    elif isinstance(stats, dict) and isinstance(stats.get("candidate_sources_summary"), dict):
        summary = stats.get("candidate_sources_summary") or {}
        tr = summary.get("top_recommended")
        if isinstance(tr, list) and tr:
            state_sources.append((int(summary.get("sequence") or 0), tr))

    state_sources.sort(key=lambda pair: pair[0], reverse=True)
    sequence = state_sources[0][0] if state_sources else 0
    merged: Dict[str, Dict[str, Any]] = {}
    for _seq, entries in state_sources:
        for raw in entries:
            if not isinstance(raw, dict) or not raw.get("key"):
                continue
            key = str(raw["key"])
            e = _normalize_loaded_entry(raw)
            cur = merged.get(key)
            if cur is None:
                merged[key] = e
                continue
            cur_count = int(cur.get("count", 0))
            e_count = int(e.get("count", 0))
            if e_count > cur_count or (
                e_count == cur_count
                and str(e.get("last_seen_at") or "") > str(cur.get("last_seen_at") or "")
            ):
                merged[key] = e
    return {"version": 1, "sequence": sequence, "entries": list(merged.values())}


# --------------------------------------------------------------------------- #
# update / summary
# --------------------------------------------------------------------------- #
def update_state(
    state: Dict[str, Any],
    items: Iterable[Dict[str, Any]],
    known: Dict[str, set],
    now_iso: Optional[str] = None,
) -> Dict[str, Any]:
    """Return a NEW state dict with qualifying unknown-source items counted (dedup by item_id)."""
    now_iso = now_iso or iso_utc()
    seq = int(state.get("sequence") or 0) + 1
    entries: Dict[str, Dict[str, Any]] = {}
    for raw in state.get("entries", []) or []:
        if isinstance(raw, dict) and raw.get("key"):
            entries[str(raw["key"])] = _normalize_loaded_entry(raw)

    # Process oldest -> newest so the most recent highest-priority item becomes the sample.
    for it in reversed(list(items or [])):
        if not isinstance(it, dict):
            continue
        prio = str(it.get("priority") or "")
        if prio not in TRACKED_PRIORITIES:
            continue
        item_id = str(it.get("id") or "").strip()
        if not item_id:
            continue
        ident = source_identity(it)
        if not ident or is_known_source(ident, known):
            continue

        key = ident["key"]
        e = entries.get(key)
        if e is None:
            e = {
                "source_type": ident["source_type"],
                "key": key,
                "handle_or_id": ident["handle_or_id"],
                "name": ident["name"],
                "url": ident["url"],
                "item_ids": [],
                "item_id_hashes": [],
                "count": 0,
                "critical_count": 0,
                "high_count": 0,
                "categories": {},
                "first_seen_at": now_iso,
                "last_seen_at": now_iso,
                "sample_title_fa": "",
                "sample_url": "",
                "sample_priority": "",
                "status": "watching",
            }
            entries[key] = e

        digest = item_id_hash(item_id)
        if digest in e["item_id_hashes"]:
            continue  # this exact item was already counted -> never double count

        e["item_id_hashes"].append(digest)
        e["item_id_hashes"] = e["item_id_hashes"][-MAX_ITEM_HASHES:]
        e["item_ids"].append(item_id)
        e["item_ids"] = e["item_ids"][-MAX_ITEM_IDS:]
        e["count"] += 1
        if prio == "critical":
            e["critical_count"] += 1
        else:
            e["high_count"] += 1
        cat = str(it.get("category") or "unknown")
        e["categories"][cat] = int(e["categories"].get(cat, 0)) + 1

        # refresh identity metadata from the latest observation
        if ident.get("name"):
            e["name"] = ident["name"]
        if ident.get("url"):
            e["url"] = ident["url"]
        if ident.get("handle_or_id"):
            e["handle_or_id"] = ident["handle_or_id"]

        e["last_seen_at"] = now_iso

        if PRIORITY_SAMPLE_RANK[prio] >= PRIORITY_SAMPLE_RANK.get(e.get("sample_priority") or "", 0):
            e["sample_title_fa"] = str(it.get("title_fa") or it.get("title") or "")[:240]
            e["sample_url"] = str(it.get("url") or "")
            e["sample_priority"] = prio

    entry_list = list(entries.values())
    for e in entry_list:
        e["status"] = "recommended" if e["count"] >= PROMOTION_THRESHOLD else "watching"

    # deterministic sort: recommended first, critical_count desc, count desc, last_seen_at desc, key asc
    entry_list.sort(key=lambda e: str(e.get("key") or ""))
    entry_list.sort(key=lambda e: str(e.get("last_seen_at") or ""), reverse=True)
    entry_list.sort(key=lambda e: (
        0 if e.get("status") == "recommended" else 1,
        -int(e.get("critical_count", 0)),
        -int(e.get("count", 0)),
    ))
    entry_list = entry_list[:MAX_ENTRIES]

    recommended_count = sum(1 for e in entry_list if e.get("status") == "recommended")
    return {
        "version": 1,
        "sequence": seq,
        "updated_at_utc": now_iso,
        "promotion_threshold": PROMOTION_THRESHOLD,
        "note_fa": NOTE_FA,
        "total_tracked": len(entry_list),
        "recommended_count": recommended_count,
        "watching_count": len(entry_list) - recommended_count,
        "entries": entry_list,
    }


def compact_entry(e: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "source_type": e.get("source_type", ""),
        "key": e.get("key", ""),
        "handle_or_id": e.get("handle_or_id", ""),
        "name": e.get("name", ""),
        "url": e.get("url", ""),
        "status": e.get("status", ""),
        "count": int(e.get("count", 0)),
        "critical_count": int(e.get("critical_count", 0)),
        "high_count": int(e.get("high_count", 0)),
        "sample_title_fa": e.get("sample_title_fa", ""),
        "sample_url": e.get("sample_url", ""),
        "last_seen_at": e.get("last_seen_at"),
    }


def summarize(state: Dict[str, Any]) -> Dict[str, Any]:
    entries = state.get("entries", []) or []
    recommended = [e for e in entries if e.get("status") == "recommended"]
    ordered = sorted(recommended, key=lambda e: e.get("key") or "")
    ordered.sort(key=lambda e: str(e.get("last_seen_at") or ""), reverse=True)
    ordered.sort(key=lambda e: (-int(e.get("critical_count", 0)), -int(e.get("count", 0))))
    return {
        "total_tracked": len(entries),
        "recommended_count": len(recommended),
        "x_recommended_count": sum(1 for e in recommended if e.get("source_type") == "x"),
        "youtube_recommended_count": sum(1 for e in recommended if e.get("source_type") == "youtube"),
        "watching_count": len(entries) - len(recommended),
        "promotion_threshold": PROMOTION_THRESHOLD,
        "top_recommended": [compact_entry(e) for e in ordered[:TOP_RECOMMENDED_LIMIT]],
    }


def build_mirror(state: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "version": 1,
        "sequence": int(state.get("sequence") or 0),
        "updated_at_utc": state.get("updated_at_utc"),
        "entries": state.get("entries", []) or [],
    }


def build_candidate_update(
    items: Iterable[Dict[str, Any]],
    cfg: Optional[Dict[str, Any]] = None,
    sources_x: Optional[Dict[str, Any]] = None,
    data_dir: Optional[Path] = None,
    now: Optional[datetime] = None,
    candidate_path: Optional[Path] = None,
    stats_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Compute the updated candidate state + stats summary/mirror (does NOT write files)."""
    if cfg is None:
        cfg = load_json(CONFIG_PATH, {})
    if sources_x is None:
        sources_x = load_json(SOURCES_X_PATH, {})
    state = load_state(data_dir=data_dir, candidate_path=candidate_path, stats_path=stats_path)
    known = build_known_sets(cfg, sources_x)
    new_state = update_state(state, items, known, now_iso=iso_utc(now))
    return {
        "state": new_state,
        "summary": summarize(new_state),
        "mirror": build_mirror(new_state),
        "updated_utc": new_state["updated_at_utc"],
    }


def dump_candidate_state(state: Dict[str, Any], path: Optional[Path] = None) -> None:
    dump_json_atomic(Path(path) if path else DATA_DIR / "candidate_sources.json", state)


def print_top(summary: Dict[str, Any], limit: int = TOP_RECOMMENDED_LIMIT) -> None:
    print(
        f"[candidates] tracked={summary.get('total_tracked', 0)} "
        f"recommended={summary.get('recommended_count', 0)} "
        f"(x={summary.get('x_recommended_count', 0)}, youtube={summary.get('youtube_recommended_count', 0)}) "
        f"watching={summary.get('watching_count', 0)}"
    )
    for e in (summary.get("top_recommended") or [])[:limit]:
        print(
            f"  - [{e.get('source_type')}] {e.get('handle_or_id')} | {e.get('name')} | "
            f"count={e.get('count')} (crit={e.get('critical_count')}, high={e.get('high_count')})"
        )
        print(f"      {e.get('sample_url')}")


# --------------------------------------------------------------------------- #
# CLI (seed / manual scan of data/feed.json)
# --------------------------------------------------------------------------- #
def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Candidate source discovery tracker (X + YouTube)")
    p.add_argument("--data-dir", default=str(DATA_DIR), help="data directory (default: ./data)")
    p.add_argument("--feed", default=None, help="feed file to scan (default: <data-dir>/feed.json)")
    p.add_argument("--config", default=str(CONFIG_PATH), help="sources_config.json path")
    p.add_argument("--sources-x", default=str(SOURCES_X_PATH), help="sources_x.json path")
    p.add_argument("--dry-run", action="store_true", help="print summary without writing anything")
    p.add_argument("--top", type=int, default=TOP_RECOMMENDED_LIMIT, help="how many top recommended entries to print")
    return p.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    data_dir = Path(args.data_dir)
    feed_path = Path(args.feed) if args.feed else data_dir / "feed.json"
    feed = load_json(feed_path, {"items": []})
    items = feed.get("items", []) if isinstance(feed, dict) else []
    cfg = load_json(Path(args.config), {})
    sources_x = load_json(Path(args.sources_x), {})
    result = build_candidate_update(items, cfg=cfg, sources_x=sources_x, data_dir=data_dir)
    state, summary, mirror = result["state"], result["summary"], result["mirror"]

    if not args.dry_run:
        dump_candidate_state(state, data_dir / "candidate_sources.json")
        stats = load_json(data_dir / "stats.json", {})
        if not isinstance(stats, dict):
            stats = {}
        stats["candidate_sources_summary"] = summary
        stats["candidate_sources_mirror"] = mirror
        stats["candidate_sources_updated_utc"] = result["updated_utc"]
        dump_json_atomic(data_dir / "stats.json", stats)
        print(f"[write] {data_dir / 'candidate_sources.json'} (sequence={state['sequence']})")
        print(f"[write] {data_dir / 'stats.json'} (candidate_sources_summary + mirror)")
    else:
        print("[dry-run] nothing written")

    print_top(summary, args.top)
    return 0


if __name__ == "__main__":
    sys.exit(main())
