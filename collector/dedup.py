#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Duplicate / near-duplicate collapsing for the Hebrew OSINT feed (X + YouTube).

The feed aggregates 163 X accounts (57 Priority 1 + 106 Priority 2), X twikit
keyword/from: batches and 43 YouTube sources.  The same clip, quote or headline
is frequently reposted by several
accounts/channels (and the same outlet often posts the clip on both X and
YouTube).  This module collapses such reposts into the best single card while
recording how many other sources carried the same story.

Design (calibrated on the real 500-item feed):
  * Text normalization for Hebrew / Persian / English: strips URLs, @mentions,
    #hashtags, emojis, punctuation, Hebrew niqqud & gershayim, breaking-news
    filler words, outlet promo blocks and standard stopwords; light Hebrew
    prefix stemming (ה/ו/ב/ל/מ/ש/כ on words of length >= 6).
  * Exact signature: identical normalized Hebrew headline (or identical Persian
    translation headline) after removing filler/source suffixes.
  * Near-duplicate: token Jaccard / containment on title+summary content words
    within a 72h window, plus a rare-token overlap rule for the same event
    paraphrased by different accounts.
  * Works inside X, inside YouTube and cross-platform (X <-> YouTube).
  * Winner ranking: priority > source authority > richer content > earliest
    published timestamp.  Authority comes first from the two-tier X source bank:
    any handle with `priority_tier == 1` in `collector/sources_x.json` is
    authoritative Tier 1 (score 3), `priority_tier == 2` is Tier 2 (score 2),
    and any other account is score 1 (the static TIER1_X_HANDLES set is only a
    fallback when sources_x.json is unreadable).
  * The winner gets `dup_count`, `dup_sources` and a short Persian note
    (`پوشش هم‌زمان در N منبع دیگر`) appended to note_fa once (idempotent).
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

# --------------------------------------------------------------------------- #
# constants
# --------------------------------------------------------------------------- #
PRIORITY_RANK = {
    "supplemental": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}

# tier-1 authoritative X handles (official / major Israeli broadcasters & outlets)
TIER1_X_HANDLES = {
    # major broadcasters & outlets
    "kann_news", "kann", "kann_news_",
    "c14_news", "arutz20", "now14israel",
    "newsisrael13", "channel13il", "reshettv",
    "n12news", "keshet12",
    "i24news_he",
    "haaretz", "ynetalerts", "ynet", "ynetnews",
    "israelhayomheb",
    "tv10israel", "knesset99", "knessetil",
    "amit_segal",
    "newskolhai", "radio103fm", "glzradio", "reshetbet",
    # official state / military / spokespeople
    "israelipm_heb", "netanyahu", "isaac_herzog",
    "idfonline", "idfspokesperson", "idf", "iafsite",
    "israel_mod", "israelhebrew", "israelmfa", "israelgov",
    "pikudhaoref1", "il_police", "mdais",
    "centcomhebrew", "centcom",
    # official politicians whose own statement is the primary source
    "bezalelsm", "itamarbengvir", "israel_katz",
}

# YouTube channel authority by channel id / name fragment
TIER1_YT_CHANNEL_IDS = {
    "UC_HwfTAcjBESKZRJq6BTCpg",  # כאן | חדשות
    "UCvQmPpU20hw1Trss_CVwaew",  # חדשות 13
    "UCKEImtWikw9usC1pl_9m1nQ",  # C14
    "UCYNmQ9W-0CYoW8a4thzxB0g",  # ישראל היום
    "UCpSSzrovhI4fA2PQNItecUA",  # ynet
    "UCDqXTwewuU7YkmrpCousIIg",  # GLZ Radio
    "UCpjNXONNE-JUz7QACB1Cgcw",  # ערוץ כנסת 99
    "UCOyYs3ZtsGMmt3L5eaywsXA",  # רשת 13
    "UCisowXt5wZkp2sR3rFh9lnQ",  # i24NEWS עברית
    "UCMw0hN39IPLXbHDknSLM04A",  # ערוץ 10
    "UC_8c9z45ij9CUOUp14xz-dA",  # מעריב
    "UCnl6VjqWdAIqbuhPb7XR7LA",  # Calcalist
    "UCnX_m_iaFUvIjGSZ1K1fsAA",  # Globes
    "UCDJ6HHS5wkNaSREumdJRYhg",  # כאן דיגיטל
    "UCdURFUatW3GUF_0k1F0tcxA",  # ערוץ 7
    "UCKK1JzwJzAVVJToQ4ezjDtg",  # כיכר השבת
    "UCT_fHXxrIlPq6UEz4b64J6g",  # סרוגים
    "UCW4jrUdKsLeZ42v0oonhMXA",  # 103fm
    "UCmDmEyDk1hIz60_YgFwpkJw",  # עדכוני צה״ל
    "UCL_ch4us9Gnx9H5uw8iBFKw",  # שב״כ
    "UCJboXXfoy9Ik4MKU9cpA-Uw",  # Haaretz
    "UC5KbmHkBV59FzJ-Dr5wfrKg",  # קשת 12
    "UCZH1ZFHSLSZEh_Ek2L-vrgA",  # החדשות N12
    "UC_pnbWCKZ4TJaMAYiX1FfbQ",  # INSS
    "UC4elaDPpw25TipG2U33paLA",  # The Knesset
    "UCKqFqiCe1dCUxRe0_YNZ6gg",  # כאן 11
}

TIER1_YT_NAME_FRAGMENTS = (
    "c14", "ערוץ 7", "ערוץ כנסת", "i24news", "כאן", "ynet", "חדשות 13",
    "רשת 13", "103fm", "כיכר השבת", "the knesset", "מעריב", "themarker",
    "כלכליסט", "גלובס", "הארץ", "haaretz", "ישראל היום", "גלצ", "רשת 13",
    "סרוגים", "kan", "חדשות 12", "n12",
)

# Hebrew niqqud / cantillation
_NIQQUD_RE = re.compile(r"[\u0591-\u05C7]")
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.I)
_MENTION_RE = re.compile(r"(?<!\w)@[\w\u0590-\u05FF]+")
_HASHTAG_RE = re.compile(r"#[\w\u0590-\u05FF_]+")
_NON_WORD_RE = re.compile(r"[^\w\u0590-\u05FF\u0600-\u06FF ]+")
_WS_RE = re.compile(r"\s+")

# breaking-news filler words (removed from signature and treated as stopwords)
FILLER_WORDS = {
    "ראשוני", "דחוף", "צפו", "תיעוד", "עכשיו", "דיווח", "דיווחים",
    "פרסום", "ראשון", "מבזק", "שידור", "חי", "בלייב", "לייב",
    "فوری", "گزارش", "اول", "ویدئو", "ویدیو", "ببینید", "تازه", "الان",
}

# outlet names that are often appended/prefixed to headlines
SOURCE_WORDS = {
    "n12", "n12news", "n12news_", "i24news", "i24news_he", "i24", "ynet",
    "ynetnews", "kann", "kann_news", "c14", "c14_news", "knesset99",
    "channel13", "news13", "מעריב", "וואלה", "הארץ", "ישראל", "היום",
    "13", "14", "12", "11", "7", "99", "103fm",
}

STOPWORDS = {
    # Hebrew function words
    "את", "של", "על", "עם", "אל", "לא", "כי", "זה", "זו", "הוא", "היא",
    "הם", "הן", "אני", "אתה", "אנחנו", "אתם", "אחרי", "לפני", "בין",
    "תחת", "מעל", "עוד", "כבר", "רק", "אז", "שם", "כאן", "פה", "מאוד",
    "יותר", "פחות", "אחד", "אחת", "היום", "אתמול", "מחר", "עכשיו",
    "אבל", "גם", "או", "אם", "כן", "מה", "מי", "איך", "למה", "כל", "יש",
    "אין", "היה", "הייתה", "יהיה", "עד", "כבר", "בלי", "לפי", "כדי",
    "בגלל", "כאשר", "שהוא", "שהיא", "וגו", "ממש", "הרי", "הלא", "הזו",
    "הזה", "הזאת", "האלה", "אליו", "אליה", "עליו", "מול", "אשר", "כך",
    "שלא", "כולל", "בתוך", "מתוך", "לעבר", "עבור", "אצל", "בו", "בה",
    "בהם", "בהן", "לו", "לה", "להם", "להן", "אותו", "אותה", "אותם",
    "אותן", "אותנו", "אותי", "לי", "לנו", "לכם", "שלך", "שלו", "שלה",
    "שלהם", "שלנו", "שלכם", "אלו", "אלה", "היה", "הם", "הנה", "אמר",
    "אמרה", "אומר", "פי", "שעל", "ביותר", "כמו", "יחד", "בכך", "אף",
    # pronouns / auxiliaries that show up attached after stemming
    "הוא", "היא", "וכן", "אף", "עלול", "יכול", "צריך", "רוצה",
    # English / platform boilerplate
    "https", "http", "twitter", "facebook", "instagram", "tiktok",
    "telegram", "whatsapp", "youtube", "yt", "www", "com", "html", "the",
    "and", "for", "from", "with",
    # Persian function words (for translated headlines)
    "از", "به", "در", "که", "این", "آن", "با", "برای", "را", "می", "های",
    "یک", "هم", "تا", "بر", "است", "شد", "شود", "کرد", "نیز", "اما", "یا",
    "بر", "روی", "بین", "پس", "چه", "هر", "همه", "خود", "دیگر", "باید",
}

STOPWORDS |= FILLER_WORDS | SOURCE_WORDS

# outlet promo boilerplate inside YouTube descriptions — cut everything from the
# first marker onward before tokenizing.
_PROMO_RE = re.compile(
    r"(C14\s*\|\s*ערוץ החדשות"
    r"|הצטרפו אלינו"
    r"|הצטרפו לערוץ"
    r"|עקבו אחרינו"
    r"|כל הזכויות שמורות"
    r"|Twitter:"
    r"|Facebook:"
    r"|Instagram:"
    r"|Whatsapp:"
    r"|Telegram:"
    r"|טלגרם:"
    r"|בואו לעקוב"
    r"|הורידו את האפליקציה"
    r")",
    re.I,
)

# trailing outlet suffix on a headline: " | חדשות 14", " - כאן 11", " · N12", ...
_SOURCE_SUFFIX_RE = re.compile(
    r"\s*[|\-–—·•]\s*(?:"
    r"חדשות\s*(?:14|13|12|11)"
    r"|כאן\s*(?:11|14|ב)"
    r"|N12(?:News)?"
    r"|i24NEWS(?:_HE)?"
    r"|ynet(?:news)?"
    r"|וואלה"
    r"|מעריב"
    r"|ישראל היום"
    r"|ערוץ\s*(?:14|13|12|7|10)"
    r"|Channel\s*(?:14|13|12)"
    r"|Knesset\s*99"
    r"|103FM"
    r")\s*$",
    re.I,
)

_DUP_NOTE_RE = re.compile(r"\s*·\s*پوشش هم‌زمان در \d+ منبع دیگر")


# --------------------------------------------------------------------------- #
# normalization
# --------------------------------------------------------------------------- #
def strip_boilerplate(text: str) -> str:
    """Remove platform/outlet promo blocks from a description."""
    if not text:
        return ""
    m = _PROMO_RE.search(text)
    if m:
        text = text[: m.start()]
    return text


def normalize_text(text: str) -> str:
    """Lowercase, strip URLs/mentions/hashtags/punctuation/niqqud/gershayim."""
    if not text:
        return ""
    s = str(text)
    s = _URL_RE.sub(" ", s)
    s = _MENTION_RE.sub(" ", s)
    s = _HASHTAG_RE.sub(" ", s)
    s = _NIQQUD_RE.sub("", s)
    for ch in '״׳"\'`’‘“”':
        s = s.replace(ch, "")
    # emojis / symbols / punctuation -> space (keeps letters & digits of HE/FA/EN)
    s = _NON_WORD_RE.sub(" ", s)
    s = _WS_RE.sub(" ", s).strip().lower()
    return s


def _stem_hebrew(token: str) -> str:
    """Light Hebrew prefix stripping for overlap matching (safe length guard)."""
    if len(token) >= 6 and token[0] in "הובלמשכ":
        return token[1:]
    return token


def content_tokens(text: str) -> List[str]:
    """Normalized content tokens (used for near-duplicate similarity)."""
    out: List[str] = []
    for tok in normalize_text(text).split():
        if len(tok) <= 1 or tok in STOPWORDS:
            continue
        st = _stem_hebrew(tok)
        if st in STOPWORDS:
            continue
        out.append(st)
    return out


def title_signature(item: Dict[str, Any]) -> str:
    """Normalized headline signature used for exact duplicate matching."""
    raw = str(item.get("title") or "")
    raw = _SOURCE_SUFFIX_RE.sub("", raw).strip()
    toks = content_tokens(raw)
    # drop trailing outlet suffix tokens if they survived punctuation splitting
    while toks and toks[-1] in SOURCE_WORDS:
        toks.pop()
    return " ".join(toks)


def fa_signature(item: Dict[str, Any]) -> str:
    raw = str(item.get("title_fa") or "")
    raw = _SOURCE_SUFFIX_RE.sub("", raw).strip()
    toks = content_tokens(raw)
    return " ".join(toks)


def content_token_set(item: Dict[str, Any]) -> Set[str]:
    title = str(item.get("title") or "")
    summary = strip_boilerplate(str(item.get("summary") or ""))
    # summary often repeats the title; set() removes duplication naturally
    text = f"{title} {summary}"
    return set(content_tokens(text))


def _meaningful_length(item: Dict[str, Any]) -> int:
    summary = strip_boilerplate(str(item.get("summary") or ""))
    title = str(item.get("title") or "")
    # count letters/digits (Hebrew/Persian/Latin) only
    def letters(s: str) -> int:
        return sum(1 for ch in s if ch.isalnum())
    return letters(summary) + letters(title)


# --------------------------------------------------------------------------- #
# authority & winner ranking
# --------------------------------------------------------------------------- #
def x_handle(item: Dict[str, Any]) -> str:
    url = str(item.get("url") or "")
    m = re.search(r"(?:x|twitter)\.com/([^/?#]+)", url, re.I)
    if m:
        return m.group(1).lower()
    name = str(item.get("source_name") or "").lstrip("@").lower()
    return name


# legacy static Tier-1 handles kept as a fallback only (used when
# collector/sources_x.json cannot be read); the live ranking reads
# `priority_tier` straight from sources_x.json via _tier_lookup_from_sources_x().
SOURCES_X_PATH = Path(__file__).resolve().parent / "sources_x.json"
_TIER_LOOKUP_CACHE: Optional[Dict[str, int]] = None


def _tier_lookup_from_sources_x() -> Dict[str, int]:
    """handle(lower) -> priority_tier (1 or 2) from collector/sources_x.json."""
    global _TIER_LOOKUP_CACHE
    if _TIER_LOOKUP_CACHE is not None:
        return _TIER_LOOKUP_CACHE
    lookup: Dict[str, int] = {}
    try:
        doc = json.loads(SOURCES_X_PATH.read_text(encoding="utf-8"))
        accounts = doc.get("accounts") if isinstance(doc, dict) else None
        if isinstance(accounts, list):
            for acc in accounts:
                if not isinstance(acc, dict):
                    continue
                handle = str(acc.get("handle") or "").strip().lstrip("@").lower()
                tier = acc.get("priority_tier")
                if handle and tier in (1, 2):
                    lookup[handle] = int(tier)
    except Exception:  # noqa: BLE001
        lookup = {}
    _TIER_LOOKUP_CACHE = lookup
    return lookup


def _reset_tier_lookup_cache() -> None:
    """Test helper: drop the cached priority-tier lookup."""
    global _TIER_LOOKUP_CACHE
    _TIER_LOOKUP_CACHE = None


def authority_score(item: Dict[str, Any]) -> int:
    """3 = Priority-1 / tier-1 official/major outlet, 2 = Priority-2 X source,
    1 = other.

    Priority tiers come from `priority_tier` in collector/sources_x.json:
    `priority_tier == 1` is always authoritative Tier 1.  The static
    TIER1_X_HANDLES set is only consulted when a handle is absent from
    sources_x.json (or the file is unreadable).
    """
    st = str(item.get("source_type") or "")
    if st == "youtube":
        cid = str(item.get("channel_id") or "")
        name = str(item.get("source_name") or "").lower()
        if cid in TIER1_YT_CHANNEL_IDS:
            return 3
        for frag in TIER1_YT_NAME_FRAGMENTS:
            if frag in name:
                return 3
        return 1
    handle = x_handle(item)
    tier = _tier_lookup_from_sources_x().get(handle)
    if tier == 1:
        return 3
    if tier == 2:
        return 2
    if handle in TIER1_X_HANDLES:
        return 3
    return 1


def _parse_dt(value: Any) -> Optional[datetime]:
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


def item_time(item: Dict[str, Any]) -> Optional[datetime]:
    return _parse_dt(item.get("published_at")) or _parse_dt(item.get("first_seen_at"))


def winner_key(item: Dict[str, Any]) -> Tuple:
    """Sort key where the *highest* tuple wins.

    1. priority (critical > high > medium > supplemental)
    2. source authority (tier-1 outlet/official > other)
    3. richer content (longer meaningful text)
    4. earliest published timestamp (original poster over later reposter)
    5. stable id tie-break
    """
    prio = PRIORITY_RANK.get(str(item.get("priority") or "supplemental").lower(), 1)
    auth = authority_score(item)
    rich = _meaningful_length(item)
    dt = item_time(item)
    # earliest wins -> negative epoch seconds is larger for older items;
    # missing timestamp sorts last.
    earliest = -dt.timestamp() if dt else -1e18
    return (prio, auth, rich, earliest, str(item.get("id") or ""))


def same_source_key(item: Dict[str, Any]) -> str:
    if str(item.get("source_type") or "") == "youtube":
        return "yt:" + str(item.get("channel_id") or item.get("source_name") or "")
    return "x:" + x_handle(item)


# --------------------------------------------------------------------------- #
# duplicate relation
# --------------------------------------------------------------------------- #
def are_duplicates(
    a: Dict[str, Any],
    b: Dict[str, Any],
    *,
    window_hours: float = 72.0,
    rare_threshold: int = 0,
) -> bool:
    """True when item *b* is a duplicate / repost of item *a*."""
    ta, tb = item_time(a), item_time(b)
    if ta and tb and abs((ta - tb).total_seconds()) > window_hours * 3600:
        return False

    # 1) exact normalized headline signature
    sa = (a.get("_dedup_sig") if "_dedup_sig" in a else title_signature(a))
    sb = (b.get("_dedup_sig") if "_dedup_sig" in b else title_signature(b))
    if sa and sb and sa == sb and len(sa) >= 3:
        return True
    fa = a.get("_dedup_fa_sig") if "_dedup_fa_sig" in a else fa_signature(a)
    fb = b.get("_dedup_fa_sig") if "_dedup_fa_sig" in b else fa_signature(b)
    if fa and fb and fa == fb and len(fa.replace(" ", "")) >= 12:
        return True

    A: Set[str] = a["_dedup_tokens"] if "_dedup_tokens" in a else content_token_set(a)
    B: Set[str] = b["_dedup_tokens"] if "_dedup_tokens" in b else content_token_set(b)
    if not A or not B:
        return False
    inter = A & B
    n_inter = len(inter)
    if n_inter < 4:
        return False
    union = len(A | B)
    jac = n_inter / union
    cont = n_inter / min(len(A), len(B))

    # 2) strong token overlap (same headline / clipped quote)
    if jac >= 0.55 and n_inter >= 4:
        return True
    # 3) one text contained in the other (short post quoting a longer report)
    if cont >= 0.80 and jac >= 0.35 and n_inter >= 5:
        return True
    if cont >= 0.90 and n_inter >= 8:
        return True
    # 4) same account/channel re-posting the same short clip with tweaked caption
    if same_source_key(a) == same_source_key(b) and cont >= 0.85 and n_inter >= 4:
        return True
    # 5) same event paraphrased by two accounts: many shared rare content words
    if rare_threshold and n_inter >= 8 and jac >= 0.28:
        rare = sum(1 for t in inter if t in a.get("_dedup_rare", set()))
        if rare >= 10:
            return True
    # 6) long texts with high overlap (lightly reworded repost)
    if jac >= 0.38 and n_inter >= 15:
        return True
    return False


# --------------------------------------------------------------------------- #
# main entry
# --------------------------------------------------------------------------- #
def _note_suffix(dup_count: int) -> str:
    return f"پوشش هم‌زمان در {dup_count} منبع دیگر"


def apply_dup_note(item: Dict[str, Any]) -> Dict[str, Any]:
    """(Re-)append the short Persian corroboration note once (idempotent)."""
    try:
        n = int(item.get("dup_count") or 0)
    except Exception:  # noqa: BLE001
        n = 0
    if n <= 0:
        return item
    base = _DUP_NOTE_RE.sub("", str(item.get("note_fa") or "")).strip()
    suffix = _note_suffix(n)
    item["note_fa"] = f"{base} · {suffix}" if base else suffix
    return item


def dedupe_items(
    items: Iterable[Dict[str, Any]],
    *,
    window_hours: float = 72.0,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Collapse duplicate items into their best representative.

    Returns (kept_items, report).  Input dicts are not mutated except the
    winners which receive `dup_count` / `dup_sources` / note_fa suffix.
    """
    pool: List[Dict[str, Any]] = [it for it in items if isinstance(it, dict)]
    n = len(pool)
    if n == 0:
        return [], {
            "input": 0, "output": 0, "removed": 0, "clusters_merged": 0,
            "cross_platform_clusters": 0, "removed_by_source_type": {},
        }

    # pre-compute tokens / signatures / df for the rare-token rule
    df: Dict[str, int] = {}
    for it in pool:
        tok = content_token_set(it)
        it["_dedup_tokens"] = tok
        it["_dedup_sig"] = title_signature(it)
        it["_dedup_fa_sig"] = fa_signature(it)
        for t in tok:
            df[t] = df.get(t, 0) + 1
    rare_cut = max(6, int(round(0.02 * n)))
    for it in pool:
        it["_dedup_rare"] = {t for t in it["_dedup_tokens"] if df.get(t, 0) <= rare_cut}

    # union-find over duplicate pairs, comparing only items within the window
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: int, y: int) -> None:
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[ry] = rx

    order = sorted(
        range(n),
        key=lambda i: (item_time(pool[i]) or datetime.min.replace(tzinfo=timezone.utc), i),
    )
    win = timedelta(hours=window_hours)
    for oi, i in enumerate(order):
        ti = item_time(pool[i])
        for oj in range(oi + 1, len(order)):
            j = order[oj]
            tj = item_time(pool[j])
            if ti and tj and (tj - ti) > win:
                break
            if are_duplicates(pool[i], pool[j], window_hours=window_hours, rare_threshold=rare_cut):
                union(i, j)

    clusters: Dict[int, List[int]] = {}
    for idx in range(n):
        clusters.setdefault(find(idx), []).append(idx)

    kept_ids: Set[int] = set()
    removed = 0
    removed_by_type: Dict[str, int] = {}
    clusters_merged = 0
    cross_platform = 0
    cluster_report: List[Dict[str, Any]] = []

    for members in clusters.values():
        if len(members) == 1:
            idx = members[0]
            it = pool[idx]
            # preserve historical dup metadata; strip private keys later
            kept_ids.add(idx)
            continue

        # winner = max by winner_key
        winner_idx = max(members, key=lambda i: winner_key(pool[i]))
        winner = pool[winner_idx]
        dropped_idxs = [i for i in members if i != winner_idx]

        hist_count = 0
        source_names: List[str] = []
        for i in members:
            it = pool[i]
            try:
                hist_count += int(it.get("dup_count") or 0)
            except Exception:  # noqa: BLE001
                pass
            for s in it.get("dup_sources") or []:
                if s and s not in source_names:
                    source_names.append(str(s))
        # dropped source names (this round)
        for i in dropped_idxs:
            s = str(pool[i].get("source_name") or "").strip()
            if s and s not in source_names:
                source_names.append(s)
        total_dup = hist_count + len(dropped_idxs)

        platforms = {str(pool[i].get("source_type") or "") for i in members}
        is_cross = len(platforms) > 1
        if is_cross:
            cross_platform += 1
        clusters_merged += 1
        removed += len(dropped_idxs)
        for i in dropped_idxs:
            st = str(pool[i].get("source_type") or "unknown")
            removed_by_type[st] = removed_by_type.get(st, 0) + 1

        winner["dup_count"] = total_dup
        winner["dup_sources"] = source_names[:10]
        apply_dup_note(winner)

        kept_ids.add(winner_idx)
        cluster_report.append({
            "kept_id": winner.get("id"),
            "kept_source": winner.get("source_name"),
            "kept_source_type": winner.get("source_type"),
            "dropped_ids": [pool[i].get("id") for i in dropped_idxs],
            "dropped_sources": [pool[i].get("source_name") for i in dropped_idxs],
            "dup_count": total_dup,
            "cross_platform": is_cross,
        })

    # build output in input order, cleaning private keys on every item
    kept: List[Dict[str, Any]] = []
    for idx, it in enumerate(pool):
        for k in list(it.keys()):
            if k.startswith("_dedup_"):
                it.pop(k, None)
        if idx in kept_ids:
            kept.append(it)

    report = {
        "input": n,
        "output": len(kept),
        "removed": removed,
        "clusters_merged": clusters_merged,
        "cross_platform_clusters": cross_platform,
        "removed_by_source_type": removed_by_type,
        "clusters": cluster_report,
    }
    return kept, report
