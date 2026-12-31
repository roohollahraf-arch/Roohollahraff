#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ورود دستی آفلاین JSON/CSV — Manual Import CLI (Master Prompt §2)
==================================================================
Free, offline, zero-cost path for licensed/exported data (JSON or CSV):

    python3 -m collector.ingest_manual --input file.json --dry-run
    python3 -m collector.ingest_manual --input file.csv  --apply
    python3 collector/ingest_manual.py --input file.json --apply --out data/manual_import.json

Rules (honest by design):
  * Every imported row gets ``"origin": "manual_import"`` — it is NEVER presented
    as live X coverage (imports are stored in data/manual_import.json, not mixed
    into the live X feed).
  * X 64-bit ids are validated as STRINGS; float ids are rejected (precision loss).
  * A row without text (title/summary) is marked ``pipeline_state = "NEEDS_INPUT"``
    with ``missing_context = ["text"]`` — a bare link does not give access to content.
  * Missing text also gets ``coverage = "MEDIA_UNAVAILABLE"`` and
    ``editorial_status = "REVIEW"``.
  * Default mode is --dry-run (writes nothing); --apply writes the import store.

Pure Python 3 standard library.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

COLLECTOR_DIR = Path(__file__).resolve().parent
ROOT = COLLECTOR_DIR.parent
DEFAULT_OUT = ROOT / "data" / "manual_import.json"

try:
    from editorial import (  # type: ignore
        EDITORIAL_VERSION, apply_editorial, load_refs, make_claim_id, safe_str_id,
        normalize_hebrew_for_match,
    )
except ImportError:  # imported as package collector.ingest_manual
    from .editorial import (  # type: ignore
        EDITORIAL_VERSION, apply_editorial, load_refs, make_claim_id, safe_str_id,
        normalize_hebrew_for_match,
    )

ORIGIN = "manual_import"
URL_RE = re.compile(r"^https?://[^\s]+$", re.I)
X_URL_RE = re.compile(r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,30})/status(?:es)?/(\d{5,25})", re.I)

# Column aliases (English + Persian) for CSV / JSON input
ALIASES: Dict[str, List[str]] = {
    "id": ["id", "post_id", "status_id", "tweet_id", "شناسه", "کد", "آی‌دی"],
    "url": ["url", "link", "source_url", "لینک", "نشانی", "آدرس"],
    "title": ["title", "headline", "عنوان", "تیتر"],
    "summary": ["summary", "text", "description", "body", "content", "متن", "توضیحات", "خلاصه"],
    "source_name": ["source_name", "author", "author_handle", "handle", "account", "منبع", "نویسنده", "حساب"],
    "source_name_fa": ["source_name_fa", "author_fa", "نام_فارسی", "نام فارسی"],
    "published_at": ["published_at", "published", "date", "created_at", "تاریخ", "زمان انتشار"],
    "category": ["category", "axis", "محور", "دسته"],
    "is_video": ["is_video", "video", "ویدیو"],
    "media_url": ["media_url", "thumbnail_url", "media", "رسانه"],
    "language": ["language", "lang", "زبان"],
    "coverage": ["coverage", "پوشش"],
    "thread_partial": ["thread_partial", "ناقص"],
}


def _pick(row: Dict[str, Any], field: str) -> Any:
    for key in ALIASES.get(field, [field]):
        if key in row and row[key] not in (None, ""):
            return row[key]
        # case-insensitive fallback
        for rk in row:
            if str(rk).strip().lower() == str(key).strip().lower() and row[rk] not in (None, ""):
                return row[rk]
    return None


def _as_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    return str(v or "").strip().lower() in ("1", "true", "yes", "بله", "درست")


def _as_utc_iso(v: Any) -> Optional[str]:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        dt = v if v.tzinfo else v.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()
    s = str(v).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()
    except Exception:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            dt = datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
            return dt.replace(microsecond=0).isoformat()
        except Exception:
            continue
    return None


def load_input(path: Path) -> List[Dict[str, Any]]:
    """Read a JSON array/object or CSV file into a list of raw dict rows."""
    suffix = path.suffix.lower()
    if suffix == ".json":
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(doc, list):
            return [r for r in doc if isinstance(r, dict)]
        if isinstance(doc, dict):
            if isinstance(doc.get("items"), list):
                return [r for r in doc["items"] if isinstance(r, dict)]
            return [doc]
        return []
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            sample = fh.read(4096)
            fh.seek(0)
            delim = ";" if sample.count(";") > sample.count(",") else ","
            reader = csv.DictReader(fh, delimiter=delim)
            return [dict(r) for r in reader if any(str(v or "").strip() for v in r.values())]
    raise ValueError(f"فرمت ورودی پشتیبانی نمی‌شود (فقط .json یا .csv): {path.suffix}")


def build_import_item(raw: Dict[str, Any], index: int = 0, refs_doc: Optional[Dict[str, Any]] = None,
                      now: Optional[datetime] = None) -> Dict[str, Any]:
    """Validate one raw row and return {"item": ..., "rejected": bool, "reason": ...}."""
    now = now or datetime.now(timezone.utc)
    raw_id = raw.get("id") if "id" in raw else _pick(raw, "id")
    post_id = ""
    if raw_id not in (None, ""):
        try:
            post_id = safe_str_id(raw_id)
        except ValueError:
            return {"item": None, "rejected": True, "reason": "ID_FLOAT_PRECISION",
                    "reason_fa": "شناسه به‌صورت عدد اعشاری آمده و برای شناسه‌های ۶۴بیتی ایکس دقت از دست می‌رود؛ شناسه را رشته‌ای بفرستید."}
    url = str(_pick(raw, "url") or "").strip()
    if url and not URL_RE.match(url):
        return {"item": None, "rejected": True, "reason": "BAD_URL",
                "reason_fa": "نشانی URL معتبر نیست (فقط http/https)."}
    title = str(_pick(raw, "title") or "").strip()
    summary = str(_pick(raw, "summary") or "").strip()
    if not post_id:
        base = url or (title + "|" + summary) or f"row-{index}"
        post_id = "manual_" + hashlib.sha1(base.encode("utf-8", "ignore")).hexdigest()[:16]
    handle = ""
    m = X_URL_RE.match(url) if url else None
    if m:
        handle = m.group(1)
    source_name = str(_pick(raw, "source_name") or (("@" + handle) if handle else "ورود دستی")).strip()
    category = str(_pick(raw, "category") or "").strip() or None
    published = _as_utc_iso(_pick(raw, "published_at"))
    is_video = _as_bool(_pick(raw, "is_video"))
    media_url = str(_pick(raw, "media_url") or "").strip() or None
    coverage_raw = str(_pick(raw, "coverage") or "").strip().upper() or None
    thread_partial = _as_bool(_pick(raw, "thread_partial"))

    has_text = bool(title or summary)
    item: Dict[str, Any] = {
        "id": post_id,
        "title": title,
        "summary": summary,
        "source_name": source_name,
        "source_name_fa": str(_pick(raw, "source_name_fa") or source_name),
        "source_type": "x" if (handle or (url and "x.com" in url)) else "manual",
        "published_at": published,
        "url": url,
        "thumbnail_url": media_url,
        "is_video": is_video,
        "language": str(_pick(raw, "language") or ("he" if re.search(r"[\u0590-\u05FF]", title + summary) else "")),
        "origin": ORIGIN,
        "imported_at": now.astimezone(timezone.utc).replace(microsecond=0).isoformat(),
        "is_live_x_coverage": False,
        "coverage_note_origin_fa": "این ردیف با ورود دستی JSON/CSV وارد شده است و پوشش زندهٔ X محسوب نمی‌شود.",
    }
    if category:
        item["category"] = category
    if not has_text:
        item["missing_context"] = ["text"]
        item["coverage"] = "MEDIA_UNAVAILABLE"
        item["pipeline_state"] = "NEEDS_INPUT"
        item["editorial_status"] = "REVIEW"
        item["needs_input"] = True
    else:
        item["missing_context"] = []
        item["needs_input"] = False
        if coverage_raw in ("TEXT_ONLY", "MEDIA_UNAVAILABLE", "THREAD_PARTIAL", "INCONCLUSIVE"):
            item["coverage"] = coverage_raw

    meta = {
        "category": category,
        "handle": handle,
        "known_source": False,
        "thread_partial": thread_partial,
        "has_media": bool(is_video or media_url),
        "missing_context": item["missing_context"],
    }
    apply_editorial(item, refs_doc=refs_doc if refs_doc is not None else load_refs(), now=now, meta=meta)
    # hard honesty guarantees for manual imports
    item["origin"] = ORIGIN
    item["is_live_x_coverage"] = False
    if not has_text:
        item["pipeline_state"] = "NEEDS_INPUT"
        item["editorial_status"] = "REVIEW"
        item["coverage"] = "MEDIA_UNAVAILABLE"
        item["missing_context"] = ["text"]
        item["needs_input"] = True
    else:
        item["needs_input"] = False
        item["pipeline_state"] = "NEEDS_INPUT" if item.get("pipeline_state") == "NEEDS_INPUT" else item.get("pipeline_state", "SCREENED")
    item["claim_id"] = safe_str_id(item.get("claim_id")) or make_claim_id(item, None, index)
    return {"item": item, "rejected": False, "reason": ""}


def import_rows(rows: List[Dict[str, Any]], refs_doc: Optional[Dict[str, Any]] = None,
                now: Optional[datetime] = None) -> Dict[str, Any]:
    """Validate and enrich a list of raw rows. Returns structured result (no disk writes)."""
    now = now or datetime.now(timezone.utc)
    if refs_doc is None:
        refs_doc = load_refs()
    items: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    for i, raw in enumerate(rows):
        res = build_import_item(raw, index=i, refs_doc=refs_doc, now=now)
        if res["rejected"]:
            rejected.append({"index": i, "reason": res["reason"], "reason_fa": res["reason_fa"]})
        else:
            items.append(res["item"])
    needs_input = sum(1 for it in items if it.get("pipeline_state") == "NEEDS_INPUT")
    return {
        "origin": ORIGIN,
        "generated_at_utc": now.astimezone(timezone.utc).replace(microsecond=0).isoformat(),
        "editorial_version": EDITORIAL_VERSION,
        "is_live_x_coverage": False,
        "note_fa": (
            "ورود دستی JSON/CSV یک مسیر آفلاین و رایگان است و پوشش زندهٔ X محسوب نمی‌شود؛ "
            "ردیف‌های بدون متن با وضعیت NEEDS_INPUT ثبت می‌شوند چون لینک تنها دسترسی به محتوا نمی‌دهد."
        ),
        "summary": {
            "total_rows": len(rows),
            "accepted": len(items),
            "rejected": len(rejected),
            "needs_input": needs_input,
            "with_text": len(items) - needs_input,
        },
        "rejected_rows": rejected,
        "items": items,
    }


def merge_into_store(result: Dict[str, Any], out_path: Path) -> Dict[str, Any]:
    """Merge imported items into the manual-import store (never into live X feed)."""
    store: Dict[str, Any] = {
        "version": 1,
        "origin": ORIGIN,
        "is_live_x_coverage": False,
        "note_fa": result.get("note_fa", ""),
        "updated_at_utc": result.get("generated_at_utc"),
        "items": [],
    }
    if out_path.exists():
        try:
            old = json.loads(out_path.read_text(encoding="utf-8"))
            if isinstance(old, dict) and isinstance(old.get("items"), list):
                store["items"] = old["items"]
        except Exception:
            pass
    by_id = {str(it.get("id")): it for it in store["items"] if isinstance(it, dict) and it.get("id")}
    added = 0
    updated = 0
    for it in result.get("items", []):
        iid = str(it.get("id"))
        if iid in by_id:
            updated += 1
        else:
            added += 1
        by_id[iid] = it
    store["items"] = list(by_id.values())
    store["total"] = len(store["items"])
    store["updated_at_utc"] = result.get("generated_at_utc")
    store["last_import_summary"] = result.get("summary")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(out_path)
    return {"added": added, "updated": updated, "total": store["total"], "out": str(out_path)}


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="ورود دستی آفلاین JSON/CSV (پوشش زندهٔ X نیست)")
    p.add_argument("--input", required=True, help="مسیر فایل JSON یا CSV")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="فقط اعتبارسنجی و گزارش (پیش‌فرض)")
    g.add_argument("--apply", action="store_true", help="نوشتن در انبار ورود دستی")
    p.add_argument("--out", default=str(DEFAULT_OUT), help="مسیر انبار ورود دستی (پیش‌فرض data/manual_import.json)")
    return p.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    in_path = Path(args.input)
    if not in_path.exists():
        print(f"[error] فایل ورودی پیدا نشد: {in_path}", file=sys.stderr)
        return 2
    try:
        rows = load_input(in_path)
    except Exception as exc:  # noqa: BLE001
        print(f"[error] خواندن ورودی ناموفق: {exc}", file=sys.stderr)
        return 2
    result = import_rows(rows)
    summary = dict(result["summary"])
    summary["origin"] = ORIGIN
    summary["mode"] = "apply" if args.apply else "dry-run"
    summary["is_live_x_coverage"] = False
    if args.apply:
        mres = merge_into_store(result, Path(args.out))
        summary["store"] = mres
    print(json.dumps({
        "ok": True,
        "mode": summary["mode"],
        "origin": ORIGIN,
        "is_live_x_coverage": False,
        "note_fa": result["note_fa"],
        "summary": summary,
        "rejected_rows": result["rejected_rows"][:20],
        "sample": [
            {
                "id": it["id"], "origin": it["origin"], "pipeline_state": it.get("pipeline_state"),
                "editorial_status": it.get("editorial_status"), "coverage": it.get("coverage"),
                "final_score": it.get("final_score"), "missing_context": it.get("missing_context"),
            }
            for it in result["items"][:10]
        ],
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
