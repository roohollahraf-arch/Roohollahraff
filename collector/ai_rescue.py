#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Free AI second-chance classifier (`ai_rescue`) for Priority 1 & 2 Hebrew X videos.

The deterministic keyword gate (`mission_filter_decision`) keeps the feed precise
but can miss Hebrew videos whose wording does not contain an exact 7-axis keyword.
This module gives rejected Hebrew video items from Priority 1 / Priority 2
accounts (from `sources_x.json`) a second chance: one batched JSON request to the
already-configured free Gemini key (gemini-3.8-flash with gemini-3.6-flash
fallback) decides whether each item clearly belongs to one of the 7 mission axes.

Design rules
------------
* Only Hebrew video items from Priority 1 / Priority 2 handles qualify.
* Verdicts are cached by SHA-256 of the normalized text inside
  ``data/translations_cache.json`` under ``ai_rescue.entries`` (a committed file)
  so a rejected item is not re-sent to Gemini on every single run.
* Fail safe: any API error or malformed JSON keeps the original keyword-filter
  verdict (the item stays dropped) and the error is recorded in ``stats.json``.
* Pure Python standard library; the Gemini call itself lives in ``monitor.py``
  (``gemini_generate_json``) and is injected by the caller.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Tuple

# ---- the 7 mission axes (الف–ز) ------------------------------------------- #
AXIS_KEYS: Tuple[str, ...] = (
    "iran",        # الف — ایران و تحولات مرتبط
    "conflict",    # ب — جنگ و تقابل ایران و اسرائیل
    "resistance",  # پ — محور مقاومت و جبهه‌های منطقه‌ای
    "internal",    # ت — بحران‌ها و اختلافات داخلی اسرائیل
    "intel",       # ث — اطلاعات، جاسوسی و نفوذ
    "cyber",       # ج — حملات سایبری و هک
    "expose",      # چ — افشاگری‌ها و گزارش‌های اختصاصی
)
AXIS_LABELS_FA: Dict[str, str] = {
    "iran": "ایران و تحولات مرتبط",
    "conflict": "جنگ و تقابل ایران و اسرائیل",
    "resistance": "محور مقاومت و جبهه‌های منطقه‌ای",
    "internal": "بحران‌ها و اختلافات داخلی اسرائیل",
    "intel": "اطلاعات، جاسوسی و نفوذ",
    "cyber": "حملات سایبری و هک",
    "expose": "افشاگری‌ها و گزارش‌های اختصاصی",
}
AXIS_ALIASES: Dict[str, str] = {
    "iran": "iran", "ایران": "iran", "ایران و تحولات مرتبط": "iran",
    "conflict": "conflict", "جنگ و تقابل ایران و اسرائیل": "conflict", "war": "conflict",
    "resistance": "resistance", "محور مقاومت و جبهه‌های منطقه‌ای": "resistance",
    "محور مقاومت": "resistance", "proxy": "resistance",
    "internal": "internal", "بحران‌ها و اختلافات داخلی اسرائیل": "internal",
    "بحران داخلی": "internal", "domestic": "internal",
    "intel": "intel", "اطلاعات، جاسوسی و نفوذ": "intel", "اطلاعات و جاسوسی": "intel",
    "intelligence": "intel", "security": "intel",
    "cyber": "cyber", "حملات سایبری و هک": "cyber", "سایبری": "cyber",
    "expose": "expose", "افشاگری‌ها و گزارش‌های اختصاصی": "expose", "افشاگری": "expose",
}

DEFAULT_CFG: Dict[str, Any] = {
    "enabled": True,
    "max_candidates_per_run": 25,
    "min_confidence": 0.65,
    "cache_max_entries": 3000,
    "gemini_timeout_seconds": 90,
    "gemini_thinking_level": "LOW",
}

_HEB_RE = re.compile(r"[\u0590-\u05FF]")
_STATUS_HANDLE_RE = re.compile(r"(?:x|twitter)\.com/([A-Za-z0-9_]{1,30})/status", re.I)
_WS_RE = re.compile(r"\s+")
_HEBREW_LANG_CODES = ("he", "iw", "he-il", "hebrew")


def effective_cfg(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Merge ``cfg["ai_rescue"]`` with defaults and resolve the Gemini models."""
    out = dict(DEFAULT_CFG)
    raw = cfg.get("ai_rescue") if isinstance(cfg, dict) else None
    if isinstance(raw, dict):
        out.update(raw)
    t1: Dict[str, Any] = {}
    if isinstance(cfg, dict) and isinstance(cfg.get("translation"), dict):
        cand = cfg["translation"].get("tier1")
        if isinstance(cand, dict):
            t1 = cand
    if isinstance(raw, dict) and "gemini_model" in raw:
        primary = str(raw.get("gemini_model") or "").strip()
    else:
        primary = str(t1.get("gemini_model") or "gemini-3.8-flash").strip()
    if isinstance(raw, dict) and "gemini_fallback_model" in raw:
        fallback = str(raw.get("gemini_fallback_model") or "").strip()
    else:
        fallback = str(t1.get("gemini_fallback_model") or "gemini-3.6-flash").strip()
    models = [primary] if primary else []
    if fallback and fallback != primary:
        models.append(fallback)
    out["models"] = models
    try:
        out["max_candidates_per_run"] = max(0, int(out.get("max_candidates_per_run", 25)))
    except Exception:  # noqa: BLE001
        out["max_candidates_per_run"] = 25
    try:
        out["min_confidence"] = float(out.get("min_confidence", 0.65))
    except Exception:  # noqa: BLE001
        out["min_confidence"] = 0.65
    try:
        out["cache_max_entries"] = max(100, int(out.get("cache_max_entries", 3000)))
    except Exception:  # noqa: BLE001
        out["cache_max_entries"] = 3000
    out["enabled"] = bool(out.get("enabled", True))
    return out


def build_tier_map(sources_x: Any) -> Dict[str, int]:
    """Map lowercase handle -> priority tier (1 or 2) from ``sources_x.json``."""
    tiers: Dict[str, int] = {}
    accounts = sources_x.get("accounts") if isinstance(sources_x, dict) else None
    for acc in accounts or []:
        if not isinstance(acc, dict):
            continue
        handle = str(acc.get("handle") or "").strip().lstrip("@").lower()
        if not handle:
            continue
        try:
            tier = int(acc.get("priority_tier"))
        except Exception:  # noqa: BLE001
            continue
        if tier in (1, 2):
            tiers[handle] = min(tier, tiers.get(handle, tier))
    return tiers


def extract_handle(item: Any) -> str:
    """Normalized lowercase handle from author_handle / _x_handle / x.com URL."""
    if not isinstance(item, dict):
        return ""
    for key in ("author_handle", "_x_handle", "handle"):
        val = item.get(key)
        if val:
            return str(val).strip().lstrip("@").lower()
    m = _STATUS_HANDLE_RE.search(str(item.get("url") or ""))
    return m.group(1).lower() if m else ""


def is_hebrew_item(item: Any) -> bool:
    """True when the item is Hebrew (language code or Hebrew letters in text)."""
    if not isinstance(item, dict):
        return False
    lang = str(item.get("language") or "").strip().lower()
    if lang in _HEBREW_LANG_CODES:
        return True
    text = f"{item.get('title') or ''} {item.get('summary') or ''}"
    return bool(_HEB_RE.search(text))


def verdict_key(item: Any) -> str:
    """Stable cache key: SHA-256 of the normalized title+summary (fallback id)."""
    if not isinstance(item, dict):
        return ""
    text = f"{item.get('title') or ''}\n{item.get('summary') or ''}"
    norm = _WS_RE.sub(" ", text).strip()
    if norm:
        return hashlib.sha256(norm.encode("utf-8", "ignore")).hexdigest()
    return str(item.get("id") or "")


def plan_candidates(
    rejected_items: List[Dict[str, Any]],
    handle_tiers: Dict[str, int],
    max_candidates: Optional[int] = 25,
) -> Tuple[List[Dict[str, Any]], int]:
    """Select rejected Priority 1/2 Hebrew video candidates (Tier 1 first).

    Returns ``(selected_items, total_qualifying_count)``.  ``total`` counts every
    rejected item that qualifies (before the per-run cap and before dedup), which
    is what telemetry reports as ``t1_t2_dropped_candidates``.  ``max_candidates``
    caps the returned list (``None`` returns every unique candidate in priority
    order so the caller can apply cached verdicts before the fresh-call cap).
    """
    picked: List[Tuple[int, int, Dict[str, Any]]] = []
    seen_keys = set()
    total = 0
    for idx, item in enumerate(rejected_items or []):
        if not isinstance(item, dict):
            continue
        if item.get("source_type") != "x":
            continue
        if not item.get("is_video"):
            continue
        if not is_hebrew_item(item):
            continue
        handle = extract_handle(item)
        tier = handle_tiers.get(handle)
        if tier not in (1, 2):
            continue
        total += 1
        key = verdict_key(item) or str(item.get("id") or "")
        if key in seen_keys:
            continue
        seen_keys.add(key)
        picked.append((tier, idx, item))
    picked.sort(key=lambda t: (t[0], t[1]))
    if max_candidates is None:
        selected = [it for _, _, it in picked]
    else:
        cap = max(0, int(max_candidates))
        selected = [it for _, _, it in picked[:cap]]
    return selected, total


# ---- verdict cache (inside data/translations_cache.json) ------------------ #
def ensure_cache_block(cache: Dict[str, Any]) -> Dict[str, Any]:
    """Return (and create if missing) the ``ai_rescue`` block of the cache dict."""
    block = cache.get("ai_rescue") if isinstance(cache, dict) else None
    if not isinstance(block, dict):
        block = {}
    entries = block.get("entries")
    if not isinstance(entries, dict):
        entries = {}
    block["schema"] = 1
    block["entries"] = entries
    if isinstance(cache, dict):
        cache["ai_rescue"] = block
    return block


def cache_entries(cache: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return ensure_cache_block(cache)["entries"]


def prune_entries(entries: Dict[str, Any], max_entries: int) -> bool:
    """Drop the oldest cached verdicts when the cache grows past its cap."""
    if not isinstance(entries, dict) or len(entries) <= max(1, int(max_entries)):
        return False
    ordered = sorted(entries.items(), key=lambda kv: str((kv[1] or {}).get("at") or ""))
    excess = len(entries) - max(1, int(max_entries))
    for key, _ in ordered[:excess]:
        entries.pop(key, None)
    return True


# ---- prompt / parsing / decision ------------------------------------------ #
def build_prompt(candidates: List[Dict[str, Any]]) -> str:
    """One batched classification prompt for all candidates of this run."""
    lines: List[str] = []
    for i, it in enumerate(candidates, 1):
        handle = extract_handle(it)
        title = str(it.get("title") or "").strip()[:300]
        summary = str(it.get("summary") or "").strip()[:450]
        lines.append(
            json.dumps({"id": i, "handle": handle, "title": title, "summary": summary}, ensure_ascii=False)
        )
    blob = "\n".join(lines)
    return (
        "You are an OSINT triage editor for a Persian-language feed monitoring Hebrew X (Twitter) videos. "
        "A strict keyword filter already REJECTED the Hebrew video posts below. "
        "For EACH post decide whether the post's own text (title + description) substantively belongs to one of these 7 mission axes:\n"
        "- iran = ایران، رهبری، سپاه پاسداران، برنامه هسته‌ای، توان نظامی/موشکی، سیاست داخلی و خارجی ایران\n"
        "- conflict = جنگ و تقابل نظامی ایران و اسرائیل، حملات، پدافند، موشک، پهپاد، عملیات میدانی\n"
        "- resistance = محور مقاومت و جبهه‌های منطقه‌ای: حزب‌الله، لبنان، سوریه، حماس/غزه، حوثی‌ها/یمن، عراق، کرانه باختری\n"
        "- internal = بحران‌ها و اختلافات داخلی اسرائیل: نتانیاهو، کابینه، اعتراض‌ها، اسیران، انتخابات، سیاست داخلی، ارتش و سربازی\n"
        "- intel = اطلاعات، جاسوسی، نفوذ، موساد، شاباک، امنیت، واحد ۸۲۰۰، عملیات مخفی\n"
        "- cyber = حملات سایبری، هک، نشت داده، خرابکاری سامانه‌ها\n"
        "- expose = افشاگری، گزارش تحقیقی/اختصاصی، اسناد محرمانه، روایت‌های متناقض و راستی‌آزمایی\n"
        "Rules:\n"
        "1) keep=true only when the post itself is clearly and substantially about one of these 7 axes.\n"
        "2) Reject (keep=false) sports, entertainment/celebrities, music, ads/promos, lifestyle/food/health/travel, real estate, "
        "personal finance, local crime without a security/political angle, human-interest fluff, and generic vague posts.\n"
        "3) Do not invent facts that are not in the Hebrew text.\n"
        "4) confidence is a number from 0.0 to 1.0.\n"
        "5) reason_fa is ONE short Persian sentence (max 20 words).\n"
        "Respond ONLY with a JSON object in this exact shape:\n"
        '{"verdicts":[{"id":1,"keep":true,"axis":"iran|conflict|resistance|internal|intel|cyber|expose",'
        '"confidence":0.82,"reason_fa":"..."}]}\n'
        "Use axis=null when keep=false. Every id from 1 to N must appear exactly once.\n\n"
        "CANDIDATES (one JSON object per line):\n" + blob
    )


def _normalize_axis(raw: Any) -> Optional[str]:
    s = str(raw or "").strip().lower()
    if not s or s in ("null", "none", "-", "n/a"):
        return None
    if s in AXIS_KEYS:
        return s
    return AXIS_ALIASES.get(s)


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:  # noqa: BLE001
        return default


def parse_verdicts(raw_text: Any, candidates: List[Dict[str, Any]]) -> Optional[Dict[int, Dict[str, Any]]]:
    """Parse Gemini's JSON answer into ``{1-based candidate id: verdict}``.

    Returns ``None`` for malformed / unusable output (caller fails safe).
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        return None
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"```\s*$", "", text).strip()
    try:
        parsed = json.loads(text)
    except Exception:  # noqa: BLE001
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            parsed = json.loads(text[start:end + 1])
        except Exception:  # noqa: BLE001
            return None
    rows = parsed.get("verdicts") if isinstance(parsed, dict) else parsed
    if not isinstance(rows, list):
        return None
    out: Dict[int, Dict[str, Any]] = {}
    n = len(candidates)
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            idx = int(row.get("id"))
        except Exception:  # noqa: BLE001
            continue
        if idx < 1 or idx > n:
            continue
        keep_raw = row.get("keep")
        if isinstance(keep_raw, str):
            keep = keep_raw.strip().lower() in ("true", "1", "yes", "بله", "درست")
        else:
            keep = bool(keep_raw)
        conf = _to_float(row.get("confidence"), 0.0)
        if 1.0 < conf <= 100.0:
            conf = conf / 100.0
        conf = max(0.0, min(1.0, conf))
        axis = _normalize_axis(row.get("axis"))
        reason = str(row.get("reason_fa") or "").strip()[:300]
        out[idx] = {"keep": keep, "axis": axis, "confidence": round(conf, 3), "reason_fa": reason}
    if not out:
        return None
    return out


def decide(verdict: Any, min_confidence: float = 0.65) -> Optional[Dict[str, Any]]:
    """Turn a stored model verdict into a final decision (keep needs valid axis + confidence)."""
    if not isinstance(verdict, dict):
        return None
    axis = _normalize_axis(verdict.get("axis"))
    conf = _to_float(verdict.get("confidence"), 0.0)
    keep = bool(verdict.get("keep")) and axis in AXIS_KEYS and conf >= float(min_confidence)
    return {
        "keep": keep,
        "axis": axis,
        "confidence": conf,
        "reason_fa": str(verdict.get("reason_fa") or "")[:300],
    }
