#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
X (Twitter) optional collector — free read layer via `twikit`
=============================================================
Activated ONLY when the environment variable X_COOKIES_JSON is non-empty.
If it is empty (default), nothing in this file is imported or executed and the
rest of the monitor keeps working exactly as before (stdlib only).

How it works
------------
* `twikit` (optional third-party package, installed only in the workflow step
  that runs when X_COOKIES_JSON exists) drives X's public web search with the
  cookies of a SECONDARY, NON-PERSONAL X account.
* For each Hebrew query of the 7 mission axes it runs X search with
  `filter:videos` (video-only), reads the returned tweets, keeps only tweets
  that really carry a video/animated-gif attachment, and converts them to the
  exact same raw-item schema as the other X layers:
    source_type="x", is_video=True, title, summary, url, published_at,
    thumbnail_url, video_duration.
  Classification, dedup and Persian translation are done later by monitor.py.

Honest status reporting
-----------------------
`fetch_x_twikit()` returns `status` exactly one of:
  "ok"                  -> at least one query succeeded (may still be 0 items)
  "error: <reason>"     -> twikit missing, cookies invalid, or every query failed
The caller writes it to data/stats.json as `x_twikit_status`.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple


DEFAULT_QUERIES: List[Dict[str, Any]] = [
    {"id": "iran", "category_hint": "iran",
     "query": "(איראן OR איראני OR טהרן OR משמרות המהפכה OR חמינאי) filter:videos -is:retweet"},
    {"id": "conflict", "category_hint": "conflict",
     "query": "(תקיפה באיראן OR \"מלחמה עם איראן\" OR טילים בליסטיים OR יירוטים) filter:videos -is:retweet"},
    {"id": "resistance", "category_hint": "resistance",
     "query": "(חיזבאללה OR חזבאללה OR החותים OR חמאס OR לבנון OR סוריה) filter:videos -is:retweet"},
    {"id": "internal", "category_hint": "internal",
     "query": "(נתניהו OR איזנקוט OR הקבינט OR מחאה OR חטופים) filter:videos -is:retweet"},
    {"id": "intel", "category_hint": "intel",
     "query": "(המוסד OR שב״כ OR ריגול OR 8200 OR אמ״ן) filter:videos -is:retweet"},
    {"id": "cyber", "category_hint": "cyber",
     "query": "(מתקפת סייבר OR האקרים OR דליפת מידע OR פריצה) filter:videos -is:retweet"},
    {"id": "expose", "category_hint": "expose",
     "query": "(חשיפה OR תחקיר OR \"פרסום ראשון\" OR בלעדי OR \"הותר לפרסום\") filter:videos -is:retweet"},
]


def _short(msg: Any, limit: int = 180) -> str:
    s = re.sub(r"\s+", " ", str(msg)).strip()
    return s[:limit]


def parse_cookies(raw: str) -> Optional[Dict[str, str]]:
    """Accept several common cookie-export shapes and return {name: value}.

    * {"auth_token": "...", "ct0": "..."}                     (flat dict)
    * [{"name": "auth_token", "value": "...", ...}, ...]      (Cookie-Editor JSON list)
    * {"cookies": [ ... ]}                                    (wrapper object)
    * {"auth_token": {"value": "..."}, ...}                   (nested value objects)
    """
    if not raw or not str(raw).strip():
        return None
    try:
        data = json.loads(raw)
    except Exception:
        return None

    if isinstance(data, dict) and isinstance(data.get("cookies"), list):
        data = data["cookies"]

    out: Dict[str, str] = {}
    if isinstance(data, list):
        for c in data:
            if not isinstance(c, dict):
                continue
            name = c.get("name") or c.get("Name")
            val = c.get("value") if c.get("value") is not None else c.get("Value")
            if name is not None and val is not None:
                out[str(name)] = str(val)
    elif isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, str):
                out[str(k)] = v
            elif isinstance(v, dict) and isinstance(v.get("value"), str):
                out[str(k)] = v["value"]
    if not out:
        return None
    return out


def _queries_from_cfg(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    tw_cfg = cfg.get("x_twikit", {}) if isinstance(cfg.get("x_twikit"), dict) else {}
    raw = tw_cfg.get("queries")
    out: List[Dict[str, Any]] = []
    if isinstance(raw, list) and raw:
        for i, q in enumerate(raw):
            if isinstance(q, str):
                out.append({"id": f"q{i}", "category_hint": None, "query": q})
            elif isinstance(q, dict) and q.get("query"):
                out.append({"id": q.get("id", f"q{i}"), "category_hint": q.get("category_hint"), "query": q["query"]})
        if out:
            return out
    # Fallback: reuse the X API axis queries, swapping has:videos -> filter:videos.
    xcfg = cfg.get("x_api", {}) if isinstance(cfg.get("x_api"), dict) else {}
    for i, q in enumerate(xcfg.get("queries", [])):
        if isinstance(q, str) and q.strip():
            out.append({"id": f"api{i}", "category_hint": None, "query": q.replace("has:videos", "filter:videos")})
    return out or [dict(q) for q in DEFAULT_QUERIES]


def _extract_media(tweet: Any) -> Tuple[bool, Optional[str], Optional[str]]:
    """Return (has_video, thumbnail_url, duration 'm:ss') for a twikit Tweet."""
    has_video = False
    thumb: Optional[str] = None
    duration: Optional[str] = None

    # Preferred: raw entity dicts from the tweet payload (they carry video_info).
    raw_entities: List[Dict[str, Any]] = []
    try:
        legacy = getattr(tweet, "_legacy", None) or {}
        ents = (legacy.get("entities") or {}).get("media") or []
        if isinstance(ents, list):
            raw_entities = [e for e in ents if isinstance(e, dict)]
        if not raw_entities:
            ext = (legacy.get("extended_entities") or {}).get("media") or []
            if isinstance(ext, list):
                raw_entities = [e for e in ext if isinstance(e, dict)]
    except Exception:
        raw_entities = []

    for e in raw_entities:
        mtype = str(e.get("type", ""))
        if mtype in ("video", "animated_gif"):
            has_video = True
            thumb = e.get("media_url_https") or e.get("media_url") or thumb
            dur_ms = None
            vi = e.get("video_info")
            if isinstance(vi, dict):
                dur_ms = vi.get("duration_millis")
            if dur_ms:
                try:
                    secs = int(dur_ms) // 1000
                    duration = f"{secs // 60}:{secs % 60:02d}"
                except Exception:
                    pass
        elif mtype == "photo" and not thumb:
            thumb = e.get("media_url_https") or e.get("media_url") or thumb

    # Fallback: public twikit Media objects.
    if not raw_entities:
        try:
            for m in (getattr(tweet, "media", None) or []):
                mtype = str(getattr(m, "type", "") or "")
                if mtype in ("video", "animated_gif"):
                    has_video = True
                    thumb = getattr(m, "media_url", None) or getattr(m, "url", None) or thumb
                elif mtype == "photo" and not thumb:
                    thumb = getattr(m, "media_url", None) or thumb
        except Exception:
            pass

    return has_video, thumb, duration


async def _search_all(
    cookies: Dict[str, str],
    queries: List[Dict[str, Any]],
    count: int,
    sleep_s: float,
    make_item: Callable[..., Optional[Dict[str, Any]]],
    parse_date: Callable[[Any], Optional[datetime]],
) -> Tuple[List[Dict[str, Any]], List[str], int, List[str]]:
    from twikit import Client  # imported only here so the module is optional

    items: List[Dict[str, Any]] = []
    errors: List[str] = []
    succeeded = 0
    seen_ids = set()

    client = Client("en-US")
    client.set_cookies(cookies)

    for qcfg in queries:
        query = qcfg["query"]
        if "filter:videos" not in query and "has:videos" not in query:
            query = query + " filter:videos"
        try:
            res = await client.search_tweet(query, "Latest", count=count)
            tweets = list(res) if res is not None else []
            succeeded += 1
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{qcfg.get('id', 'query')}: {type(exc).__name__}: {_short(exc, 120)}")
            await asyncio.sleep(min(sleep_s, 1.0))
            continue

        for tw in tweets[: count * 2]:
            try:
                tw_id = str(getattr(tw, "id", "") or "")
                if not tw_id or tw_id in seen_ids:
                    continue
                has_video, thumb, duration = _extract_media(tw)
                if not has_video:
                    continue  # mission is video-only
                text = str(getattr(tw, "text", "") or "")
                user = getattr(tw, "user", None)
                username = str(getattr(user, "screen_name", "") or "i") if user else "i"
                author_name = str(getattr(user, "name", "") or f"@{username}") if user else f"@{username}"
                published = parse_date(getattr(tw, "created_at", None))
                lang = str(getattr(tw, "lang", "") or "he")
                title = text.split("\n", 1)[0]
                item = make_item(
                    prefix="x",
                    key=tw_id,
                    title=title,
                    summary=text,
                    source_name=author_name,
                    source_type="x",
                    url=f"https://x.com/{username}/status/{tw_id}",
                    published=published,
                    thumbnail_url=thumb,
                    video_duration=duration,
                    is_video=True,
                    language=lang,
                )
                if item:
                    item["_category_hint"] = qcfg.get("category_hint")
                    item["_x_handle"] = username
                    item["_discovered_by"] = "x_twikit"
                    items.append(item)
                    seen_ids.add(tw_id)
            except Exception:  # noqa: BLE001
                continue
        if sleep_s > 0:
            await asyncio.sleep(sleep_s)
    return items, errors, succeeded, [q.get("id", "?") for q in queries]


def _run_coro(coro: Any) -> Any:
    """Run an async coroutine from sync code, even if a loop is already running."""
    try:
        asyncio.get_running_loop()
        running = True
    except RuntimeError:
        running = False
    if not running:
        return asyncio.run(coro)

    box: Dict[str, Any] = {}

    def _worker() -> None:
        try:
            box["value"] = asyncio.run(coro)
        except Exception as exc:  # noqa: BLE001
            box["error"] = exc

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    t.join()
    if "error" in box:
        raise box["error"]
    return box.get("value")


def fetch_x_twikit(
    cookies_raw: str,
    cfg: Dict[str, Any],
    *,
    make_item: Callable[..., Optional[Dict[str, Any]]],
    parse_date: Callable[[Any], Optional[datetime]],
) -> Tuple[List[Dict[str, Any]], str, List[str]]:
    """Collect X video tweets with twikit using cookies from X_COOKIES_JSON.

    Returns (items, status, errors); status is "ok" or "error: <short reason>".
    """
    try:
        import twikit  # noqa: F401
    except Exception as exc:  # ImportError or broken dependency
        return [], f"error: twikit not installed ({type(exc).__name__})", []

    cookies = parse_cookies(cookies_raw)
    if not cookies:
        return [], "error: X_COOKIES_JSON is not valid cookie JSON", []
    if not cookies.get("auth_token") or not cookies.get("ct0"):
        return [], "error: cookies must contain auth_token and ct0", []

    tw_cfg = cfg.get("x_twikit", {}) if isinstance(cfg.get("x_twikit"), dict) else {}
    count = max(5, min(50, int(tw_cfg.get("max_results_per_query", 20))))
    sleep_s = float(tw_cfg.get("sleep_between_queries_seconds", 1.5))
    queries = _queries_from_cfg(cfg)

    try:
        items, errors, succeeded, _ = _run_coro(_search_all(cookies, queries, count, sleep_s, make_item, parse_date))
    except Exception as exc:  # noqa: BLE001
        return [], f"error: {type(exc).__name__}: {_short(exc, 140)}", []

    if succeeded == 0:
        reason = errors[0] if errors else "all queries failed"
        return [], f"error: {_short(reason, 160)}", errors[:10]
    return items, "ok", errors[:10]
