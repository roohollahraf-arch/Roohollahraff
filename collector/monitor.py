#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
رصد عبری — ایکس | Hebrew OSINT Monitor (X only)
================================================
Pure Python 3 standard library (no pip dependencies).

Collects Hebrew-language VIDEO OSINT items ONLY from X (Twitter):
  * X (Twitter) — optional X API v2 recent search, ONLY when env X_BEARER_TOKEN is set
  * X (Twitter) — optional free twikit collector, ONLY when env X_COOKIES_JSON is set
  * X (Twitter) — free public search-engine fallback (DuckDuckGo HTML + Bing RSS),
    fault-tolerant: records honestly what worked or was blocked.

NO RSS news websites, NO Google News, NO Telegram — by design.

Every item is classified into one of the 7 mission axes, scored into a
priority (critical / high / medium / supplemental), deduplicated by a stable
ID, and translated into fluent Persian (2-tier: free Gemini/Groq AI if a key
is set, otherwise free Google Translate endpoint with a SHA-256 cache).

Run:
  python3 collector/monitor.py            # normal live run
  python3 collector/monitor.py --dry-run  # fetch + print summary, write nothing
  python3 collector/monitor.py --max-age-hours 24
"""

from __future__ import annotations

import argparse
import email.utils
import hashlib
import html
import json
import os
import random
import re
import sys
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    from zoneinfo import ZoneInfo  # Python 3.9+
    TEHRAN_TZ = ZoneInfo("Asia/Tehran")
except Exception:  # pragma: no cover - fallback for minimal environments
    TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30), name="Asia/Tehran")

ROOT = Path(__file__).resolve().parent.parent
COLLECTOR_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
ASSETS_DIR = ROOT / "app" / "app" / "src" / "main" / "assets"
CONFIG_PATH = COLLECTOR_DIR / "sources_config.json"
SOURCES_X_PATH = COLLECTOR_DIR / "sources_x.json"

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "dc": "http://purl.org/dc/elements/1.1/",
}

PRIORITY_LABEL_FA = {
    "critical": "🔴 فوق‌العاده مهم و فوری",
    "high": "🟠 بسیار مهم",
    "medium": "🟡 مهم",
    "supplemental": "⚪ تکمیلی",
}
PRIORITY_RANK = {"critical": 4, "high": 3, "medium": 2, "supplemental": 1}
CATEGORY_LABEL_FA = {
    "iran": "ایران و تحولات مرتبط",
    "conflict": "جنگ و تقابل ایران و اسرائیل",
    "resistance": "محور مقاومت و جبهه‌های منطقه‌ای",
    "internal": "بحران‌ها و اختلافات داخلی اسرائیل",
    "intel": "اطلاعات، جاسوسی و نفوذ",
    "cyber": "حملات سایبری و هک",
    "expose": "افشاگری‌ها و گزارش‌های اختصاصی",
}
CATEGORY_LABEL_HE = {
    "iran": "איראן ומערכה צבאית",
    "conflict": "מלחמה ותקיפות",
    "resistance": "ציר ההתנגדות והזירות",
    "internal": "משבר פנימי בישראל",
    "intel": "מודיעין וריגול",
    "cyber": "סייבר והאקינג",
    "expose": "חשיפות ותחקירים",
}
CATEGORY_NOTE_FA = {
    "iran": "مستقیماً به ایران، توان نظامی/هسته‌ای یا رهبری آن مربوط است",
    "conflict": "به تقابل نظامی ایران و اسرائیل، حملات یا پدافند مربوط است",
    "resistance": "به محور مقاومت یا جبهه‌های منطقه‌ای (لبنان، غزه، یمن، سوریه، عراق) مربوط است",
    "internal": "به سیاست و بحران‌های داخلی اسرائیل مربوط است",
    "intel": "به اطلاعات، جاسوسی، نفوذ یا نهادهای امنیتی مربوط است",
    "cyber": "به حملات سایبری، هک یا نشت داده مربوط است",
    "expose": "به افشاگری، گزارش تحقیقی یا روایت‌های متناقض مربوط است",
}
PRIORITY_NOTE_FA = {
    "critical": "به‌دلیل کلیدواژه‌های حساس در سطح «فوق‌العاده مهم و فوری» قرار گرفته است",
    "high": "در سطح «بسیار مهم» قرار گرفته است",
    "medium": "در سطح «مهم» قرار گرفته است",
    "supplemental": "بدون کلیدواژهٔ محور و در سطح «تکمیلی» ثبت شده است",
}

# Small glossary so note_fa can name the matched Hebrew keywords in Persian.
KEYWORD_FA = {
    "איראן": "ایران", "איראני": "ایرانی", "איראנית": "ایرانی", "איראנים": "ایرانی‌ها",
    "טהרן": "تهران", "משמרות המהפכה": "سپاه پاسداران", "חמינאי": "خامنه‌ای",
    "כוח קודס": "نیروی قدس", "הגרעין האיראני": "هستهٔ ایران", "תוכנית הגרעין": "برنامهٔ هسته‌ای",
    "טילים בליסטיים": "موشک‌های بالستیک", "טילים איראניים": "موشک‌های ایرانی",
    "מתקפה איראנית": "حملهٔ ایرانی", "תקיפה באיראן": "حمله به ایران",
    "מלחמה עם איראן": "جنگ با ایران", "חיזבאללה": "حزب‌الله", "חזבאללה": "حزب‌الله",
    "החותים": "حوثی‌ها", "החות׳ים": "حوثی‌ها", "חמאס": "حماس", "המוסד": "موساد",
    "שבכ": "شاباک", "אמן": "امان (اطلاعات نظامی)", "8200": "واحد ۸۲۰۰",
    "ריגול": "جاسوسی", "סוכן איראני": "عامل ایرانی", "רשת ריגול": "شبکهٔ جاسوسی",
    "חפרפרת": "نفوذی", "סייבר": "سایبری", "מתקפת סייבר": "حملهٔ سایبری",
    "האקרים": "هکرها", "האקרים איראנים": "هکرهای ایرانی", "דליפת מידע": "نشت اطلاعات",
    "פריצה למערכות": "نفوذ به سامانه‌ها", "חשיפה": "افشاگری", "פרסום ראשון": "انتشار نخست",
    "בלעדי": "اختصاصی", "תחקיר": "گزارش تحقیقی", "הותר לפרסום": "مجاز به انتشار",
    "נחשף": "افشا شد", "הדלפה": "نشت اطلاعات", "לבנון": "لبنان", "דרום לבנון": "جنوب لبنان",
    "החזית הצפונית": "جبههٔ شمالی", "ציר ההתנגדות": "محور مقاومت", "תימן": "یمن",
    "עיראק": "عراق", "סוריה": "سوریه", "עזה": "غزه", "חטופים": "اسیران", "נתניהו": "نتانیاهو",
    "איזנקוט": "آیزنکוט", "הקבינט": "کابینه", "מחאה": "اعتراض", "גיוס חרדים": "خدمت حریدی‌ها",
    "מילואים": "ذخیره", "כנסת": "کنست", "צהל": "ارتش اسرائیل", "דובר צהל": "سخنگوی ارتش",
    "מטוסי קרב": "جنگنده‌ها", "יירוטים": "رهگیری‌ها", "הגנה אווירית": "پدافند هوایی",
    "כטב״ם": "پهپاد", "כטבם": "پهپاد", "מנהרות": "تونل‌ها", "פיגוע": "عملیات تروریستی",
    "טרור": "تروریسم", "גבול": "مرز", "יהודה ושומרון": "کرانهٔ باختری", "הפיכה": "کودتا",
    "בחירות": "انتخابات", "ממשלה": "دولت", "הרמטכל": "رئیس ستاد ارتش", "זמיר": "زمیر",
    "שר הביטחון": "وزیر دفاع", "כ״ץ": "کاتس", "ביבי": "بیبی (نتانیاهو)",
}

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
QUOTES_RE = re.compile(r"[\"״'׳׳\u2018\u2019\u201c\u201d]")
HEB_RE = re.compile(r"[\u0590-\u05FF]")
URL_RE = re.compile(r"https?://\S+|www\.\S+|\bt\.co/\S+|\bpic\.(?:x\.com|twitter\.com)/\S+")
HASHTAG_RE = re.compile(r"#[\w\u0590-\u05FF_]+")
MENTION_RE = re.compile(r"(?<![\w])@[A-Za-z0-9_]{2,}")
SHORT_LATIN_OK = {"8200", "gps", "f-35", "idf", "cyber", "hack", "hacked", "ransomware", "malware", "data leak", "cybersecurity"}
FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def to_tehran_str(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TEHRAN_TZ).replace(microsecond=0).isoformat()


def g2j(gy: int, gm: int, gd: int) -> Tuple[int, int, int]:
    """Gregorian date -> Jalali (Shamsi) date. Standard public-domain algorithm."""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621
    gy2 = gy + 1 if gm > 2 else gy
    days = (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + ((gy2 + 399) // 400) - 80 + gd + g_d_m[gm - 1]
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


def to_jalali_fa(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    local = dt.astimezone(TEHRAN_TZ)
    jy, jm, jd = g2j(local.year, local.month, local.day)
    s = f"{jy:04d}/{jm:02d}/{jd:02d} {local.hour:02d}:{local.minute:02d}"
    return s.translate(FA_DIGITS)


def normalize(text: str) -> str:
    """Lowercase, strip Hebrew gershayim/geresh quotes & niqqud, collapse spaces."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", str(text))
    text = QUOTES_RE.sub("", text)
    text = re.sub(r"[\u0591-\u05c7]", "", text)
    text = text.lower()
    text = WS_RE.sub(" ", text)
    return text.strip()


def strip_html(raw: Any) -> str:
    if not raw:
        return ""
    s = str(raw)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</p\s*>", "\n", s, flags=re.I)
    s = TAG_RE.sub(" ", s)
    s = html.unescape(s)
    s = s.replace("\u200f", "").replace("\u200e", "").replace("\u202a", "").replace("\u202c", "")
    s = WS_RE.sub(" ", s)
    return s.strip()


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit].rstrip()
    return cut + "…"


def sha1_id(prefix: str, key: str) -> str:
    digest = hashlib.sha1(key.encode("utf-8", "ignore")).hexdigest()[:16]
    return f"{prefix}_{digest}"


def parse_date(value: Any) -> Optional[datetime]:
    if not value:
        return None
    s = strip_html(str(value)).strip()
    if not s:
        return None
    dt: Optional[datetime] = None
    try:
        dt = email.utils.parsedate_to_datetime(s)
    except Exception:
        dt = None
    if dt is None:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            dt = None
    if dt is None:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M"):
            try:
                dt = datetime.strptime(s, fmt)
                break
            except Exception:
                continue
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def http_get(url: str, timeout: int, user_agent: str, headers: Optional[Dict[str, str]] = None) -> bytes:
    hdrs = {
        "User-Agent": user_agent,
        "Accept": "application/json, application/rss+xml, application/xml, application/atom+xml, text/xml, text/html;q=0.9, */*;q=0.8",
        "Accept-Language": "he-IL,he;q=0.9,en;q=0.6",
        "Accept-Encoding": "identity",
        "Cache-Control": "no-cache",
    }
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_post_json(url: str, payload: Dict[str, Any], timeout: int, headers: Optional[Dict[str, str]] = None) -> Any:
    hdrs = {
        "User-Agent": "HebrewOSINTMonitor/3.0",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if headers:
        hdrs.update(headers)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "ignore"))


def _ai_router_post(url: str, payload: Dict[str, Any], timeout: int, headers: Optional[Dict[str, str]] = None) -> Any:
    """Late-bound HTTP wrapper so MultiAIRouter always uses the current http_post_json.

    Resolving ``http_post_json`` at call time keeps unit-test patches of
    ``monitor.http_post_json`` effective inside the router too.
    """
    return http_post_json(url, payload, timeout, headers=headers)


def load_json(path: Path, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def dump_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def local_name(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def first_text(el: Optional[ET.Element], *names: str) -> str:
    if el is None:
        return ""
    wanted = set(names)
    for node in el.iter():
        if local_name(node.tag) in wanted:
            if node.text and node.text.strip():
                return node.text.strip()
    return ""


# --------------------------------------------------------------------------- #
# classifier (unchanged 7-axis logic)
# --------------------------------------------------------------------------- #
class Classifier:
    def __init__(self, cfg: Dict[str, Any]):
        self.cfg = cfg
        weights = cfg.get("keyword_weights", {})
        self.weight_map: Dict[str, int] = {}
        for level, weight in (("critical", 3), ("high", 2), ("low", 0)):
            for kw in weights.get(level, []):
                nk = normalize(kw)
                if not nk:
                    continue
                if nk not in SHORT_LATIN_OK and len(nk) < 3:
                    continue
                self.weight_map[nk] = max(self.weight_map.get(nk, 0), weight)
        self.cat_keywords: Dict[str, List[str]] = {}
        for cid, meta in cfg.get("categories", {}).items():
            seen = set()
            lst: List[str] = []
            for kw in meta.get("keywords", []):
                nk = normalize(kw)
                if not nk or (nk not in SHORT_LATIN_OK and len(nk) < 3) or nk in seen:
                    continue
                seen.add(nk)
                lst.append(nk)
            self.cat_keywords[cid] = lst
        self.cat_order = list(cfg.get("categories", {}).keys())
        self.boosts = cfg.get("priority_rules", {}).get("source_boost", {})
        self.noise = [normalize(k) for k in cfg.get("noise_keywords", []) if normalize(k)]

    def classify(self, text: str, source_type: str, category_hint: Optional[str] = None) -> Tuple[str, str, List[str], int, bool]:
        norm_text = normalize(text)

        matched: List[Tuple[str, int]] = []
        for kw, w in self.weight_map.items():
            if _keyword_present(kw, norm_text):
                matched.append((kw, w))
        matched.sort(key=lambda kv: (-kv[1], -len(kv[0])))
        raw_score = sum(w for _, w in matched)
        has_critical = any(w >= 3 for _, w in matched)
        score = raw_score + (int(self.boosts.get(source_type, 0)) if raw_score > 0 else 0)

        if score >= 6:
            priority = "critical"
        elif score >= 3:
            priority = "high"
        elif score >= 1:
            priority = "medium"
        else:
            priority = "supplemental"

        cat_scores: Dict[str, int] = {}
        for cid in self.cat_order:
            cnt = 0
            for kw in self.cat_keywords.get(cid, []):
                if _keyword_present(kw, norm_text):
                    cnt += 1
            cat_scores[cid] = cnt

        best_cat = category_hint if category_hint in cat_scores else "internal"
        best_val = cat_scores.get(best_cat, 0)
        for cid in self.cat_order:
            val = cat_scores[cid]
            if val > best_val:
                best_cat, best_val = cid, val
        if best_val == 0 and category_hint not in cat_scores:
            best_cat = "internal"

        matched_words = [kw for kw, _ in matched[:12]]
        return best_cat, priority, matched_words, score, has_critical

    def is_noise(self, text: str) -> bool:
        norm_text = normalize(text)
        return any(kw in norm_text for kw in self.noise)

    def category_match(self, text: str) -> Optional[str]:
        """Return the first axis whose keyword appears in the text (or None)."""
        norm_text = normalize(text)
        for cid in self.cat_order:
            for kw in self.cat_keywords.get(cid, []):
                if _keyword_present(kw, norm_text):
                    return cid
        return None


# --------------------------------------------------------------------------- #
# strict mission-relevance gate + off-topic / music filter (X only)
# --------------------------------------------------------------------------- #
# The mission is limited to 7 axes: Iran; Iran–Israel war/confrontation;
# resistance axis and regional fronts; Israel's internal crises/divisions;
# intelligence/spying/influence; cyber attacks/hacking; exposes/investigative
# reports. Every X item must pass BOTH conditions:
#   1) it contains at least one concrete mission topic term (not only a generic
#      format word such as "ראיון", "צפו", "תיעוד", "חשיפה", "נחשף" ...), and
#   2) it does NOT match a hard off-topic rule (music/auto-generated Topic,
#      sports, entertainment/TV/culture, lifestyle/food/health/travel, real
#      estate, finance/business promos, personal-finance fluff, human interest,
#      foreign off-topic stories, local crime without a political/security
#      angle, or ads/promos).
# This gate deliberately runs for every source_type == "x" item, so
# X API / twikit / X free-search items pass through the exact same rules.
_WCH_CHARS = r"\u0590-\u05FFA-Za-z0-9"
_HEB_WCH = rf"[{_WCH_CHARS}]"
_HEB_PREFIX = r"[הבולמשכה]{0,3}"
# CJK scripts, currency signs and numeric-suffix characters that must never sit
# directly next to a numeric keyword (e.g. "8200円", "8200枚", "8200 thb", "$8200"):
# a bare number touching one of these is a price/amount, not an intelligence reference.
_CJK_CURRENCY_CHARS = (
    r"\u3000-\u30FF\u3400-\u4DBF\u4E00-\u9FFF\uAC00-\uD7AF\u1100-\u11FF"
    r"\u3130-\u318F\u0E00-\u0E7F\uFF00-\uFFEF円¥￥$€£₩₹₪฿元원"
)


def _word_re(term: str) -> str:
    """Whole-word regex for a normalized term (0-3 attached Hebrew prefixes allowed).

    Terms starting/ending with a digit also get CJK/currency/suffix boundary guards,
    so a numeric keyword (8200, יחידה 504, יחידה 9900 ...) can never match inside a
    Japanese/Thai/Korean/Chinese price like "8200円" or "8200 thb".
    """
    t = normalize(term)
    parts = [re.escape(p) for p in t.split()]
    body = r"\s+".join(parts)
    left_cls = _WCH_CHARS + (_CJK_CURRENCY_CHARS if t[:1].isdigit() else "")
    right_cls = _WCH_CHARS + (_CJK_CURRENCY_CHARS if t[-1:].isdigit() else "")
    return rf"(?<![{left_cls}]){_HEB_PREFIX}{body}(?![{right_cls}])"


# --- Unit 8200 contextual matching ---------------------------------------- #
# Bare "8200" is a common price/quantity in Japanese/Thai/Korean/Chinese ads
# (e.g. "#ギア付27インチ自転車8200円" from @kauzojp2). It counts as a mission
# keyword only when it explicitly names Unit 8200:
#   * an explicit "Unit 8200" phrase (Hebrew or other common languages), or
#   * a standalone 8200 NOT attached to digits/CJK/currency where the text
#     contains Hebrew characters (Hebrew-language news context).
# A bare 8200 inside a Japanese/Korean/Chinese/Thai ad is never accepted.
_UNIT_8200_LEFT = rf"(?<![{_WCH_CHARS}])"
_UNIT_8200_RIGHT = rf"(?![{_WCH_CHARS}{_CJK_CURRENCY_CHARS}])"
_UNIT_8200_RE = re.compile(
    rf"{_UNIT_8200_LEFT}[הבולמשכה]{{0,3}}יחידה\s+8200{_UNIT_8200_RIGHT}"
    rf"|{_UNIT_8200_LEFT}(?:unit|unidad|unite|unité|unità|einheit|unidade)\s+8200{_UNIT_8200_RIGHT}"
    rf"|{_UNIT_8200_LEFT}(?:подразделени[ея]|отряд)\s+8200{_UNIT_8200_RIGHT}"
    rf"|(?:ال)?وحدة\s*8200{_UNIT_8200_RIGHT}"
    rf"|(?:یگان|واحد)\s*8200{_UNIT_8200_RIGHT}"
)
_BARE_8200_RE = re.compile(
    rf"(?<![{_WCH_CHARS}{_CJK_CURRENCY_CHARS}])[הבולמשכה]{{0,2}}8200"
    rf"(?![{_WCH_CHARS}{_CJK_CURRENCY_CHARS}])"
    rf"(?!\s*(?:שקל|שקלים|שח|דולר|יורו|רובל|לירה|דינר))"
)


def has_unit_8200_context(norm_text: str) -> bool:
    """True only when 8200 refers to Unit 8200 in context (never a bare price/ad)."""
    if _UNIT_8200_RE.search(norm_text):
        return True
    return bool(HEB_RE.search(norm_text) and _BARE_8200_RE.search(norm_text))


def _keyword_present(kw: str, norm_text: str) -> bool:
    """Context-aware keyword presence for the classifier (8200 needs Unit-8200 context)."""
    if kw == "8200":
        return has_unit_8200_context(norm_text)
    if "8200" in kw or re.search(r"\d{3,}", kw):
        return bool(re.search(_word_re(kw), norm_text))
    return kw in norm_text


CORE_GROUPS: Dict[str, List[str]] = {
    "iran": [
        "איראן", "איראני", "איראנית", "איראנים", "טהרן", "טהראן", "משמרות המהפכה", "חמינאי", "כוח קודס",
        "הגרעין האיראני", "תוכנית הגרעין", "הסכם הגרעין", "טילים בליסטיים", "נפט איראני",
    ],
    "conflict": [
        "מלחמה", "מלחמת", "מלחמות", "תקיפה", "תקיפות", "תקיפת", "חיל האוויר", "חהא", "מטוסי קרב", "פשיטה",
        "מבצע צבאי", "רקטה", "רקטות", "טיל", "טילים", "מיירטים", "יירוט", "יירוטים", "אזעקה", "אזעקות",
        "פיקוד העורף", "העורף", "העורף הישראלי", "מקלטים", "צהל", "דובר צהל", "כוננות", "גיוס מילואים",
        "גיוס נרחב", "כיפת ברזל", "הגנה אווירית", "מבצע שאגת הארי", "פיצוץ", "פיצוצים", "תקיפה אווירית",
        "טייס", "טייסות", "טייסת", "חירום", "מצבי חירום", "החזית האזרחית", "רשות החירום הלאומית",
    ],
    "resistance": [
        "ציר ההתנגדות", "ציר איראן", "הציר האיראני", "שלוחות איראן", "חיזבאללה", "חזבאללה", "לבנון",
        "דרום לבנון", "החזית הצפונית", "החותים", "החות׳ים", "תימן", "עיראק", "המיליציות בעיראק",
        "המיליציות השיעיות", "ההתנגדות האיסלאמית", "סוריה", "חמאס", "הג׳יהאד האיסלאמי",
        "הג'יהאד האיסלאמי", "רצועת עזה", "עזה", "מלחמה רב זירתית", "הים האדום", "באב אל מנדב", "בירות",
        "דאחיה", "גבול לבנון", "מחנה פליטים", "טולכרם", "ג׳נין", "ג'נין", "שכם", "יהודה ושומרון", "הגדה",
        "כיסופים", "עוטף עזה", "פיגוע", "טרור", "מחבל", "מחבלים", "חטוף", "חטופים", "חטופה", "חטופות",
        "משפחות החטופים", "עסקת חטופים", "חיסול", "חיסולים", "חיסל",
    ],
    "internal": [
        "משבר פוליטי", "משבר פנימי", "משבר ממשלתי", "משבר קואליציוני", "משבר אמון", "משבר כלכלי", "מחלוקת",
        "עימות בקבינט", "הקבינט הביטחוני", "הקבינט", "נתניהו", "איזנקוט", "אייזנקוט", "ליברמן", "שר הביטחון",
        "הרמטכל", "הרמטכ״ל", "הרמטכ\"ל", "מחדל", "קרע בעם", "פילוג", "מחאה", "מחאת", "מחאות", "הפגנה",
        "הפגנות", "הפגנת", "מפגין", "מפגינים", "מפגינות", "סרבנות", "מילואים", "מילואימניק", "מילואימניקים",
        "משבר המילואים", "גיוס חרדים", "גיוס המילואים", "התפטרות", "התפטר", "הדחה", "ועדת חקירה", "מפונים",
        "ירידה מהארץ", "קריסת עסקים", "בחירות", "קואליציה", "קואליציית", "אופוזיציה", "כנסת", "הכנסת",
        "הליכוד", "יש עתיד", "הדמוקרטים", "עוצמה יהודית", "ש\"ס", "יהדות התורה", "אגודת ישראל", "דגל התורה",
        "הציונות הדתית", "ציונות הדתית", "העבודה", "מרצ", "חרדים", "חילונים", "משטרת ישראל", "אלימות שוטרים",
        "אלימות משטרתית", "שביתה", "ממשלה", "הממשלה", "ממשלת", "ממשלתי", "ראש הממשלה", "שר האוצר",
        "משרד האוצר", "תקציב הביטחון", "תקציב המדינה", "בג\"ץ", "בג״ץ", "היועץ המשפטי", "רפורמה משפטית",
        "ערוץ כנסת", "מליאת הכנסת", "ועדות הכנסת", "ועדת החוץ והביטחון", "ועדת החוקה", "הכנסת ה-",
        "יאיר גולן", "החוק הנורווגי", "החוק הנורבגי", "חוק הגיוס", "פרעות", "ועדה לביטחון לאומי",
        "ביטחון לאומי", "אמיר ירון",
    ],
    "intel": [
        "המוסד", "שב״כ", "שב\"כ", "שירות הביטחון הכללי", "אמ״ן", "אמ\"ן", "אגף המודיעין", "יחידה 8200",
        "מודיעין איראני", "המודיעין האיראני", "משרד המודיעין האיראני", "ריגול", "מרגל", "מרגלים", "מרגלת",
        "סוכן איראני", "סוכנים איראנים", "גיוס סוכנים", "רשת ריגול", "פרשת ריגול", "חדירה מודיעינית",
        "חדירה ביטחונית", "חפרפרת", "סוכן כפול", "סיכול ריגול", "כשל מודיעיני", "מחדל מודיעיני", "מבצע חשאי",
        "חשיפת מסמכים", "הדלפת מידע", "מידע מסווג", "צנזורה צבאית", "מודיעין", "האגף החשאי", "סיכול ממוקד",
        "לשכת ראש הממשלה", "מועצה לביטחון לאומי", "מל\"ל", "יחידה 504", "יחידה 9900", "שבכ",
    ],
    "cyber": [
        "סייבר", "מתקפת סייבר", "תקיפת סייבר", "האקרים", "האקר", "האקינג", "פריצה למחשבים", "פריצה למערכות",
        "פריצה לטלפון", "פריצה לחשבון", "דליפת מידע", "דליפת נתונים", "גניבת מידע", "לוחמת סייבר",
        "מערך הסייבר", "אבטחת מידע", "תשתיות קריטיות", "שיבושי GPS", "לוחמה אלקטרונית", "כופרה", "נוזקה",
        "וירוס", "פישינג", "חדירה למחשבים", "רוגלות", "רוגלה",
    ],
    "expose": [
        "חשיפת מסמכים", "הדלפת מידע", "מידע מסווג", "דליפת מידע", "דליפת נתונים", "הותר לפרסום",
    ],
    "english": [
        "iran", "iranian", "hamas", "hezbollah", "hizballah", "gaza", "lebanon", "syria", "yemen", "netanyahu",
        "eisenkot", "knesset", "mossad", "shin bet", "unit 8200", "cyber", "cyberattack", "hack", "hacked", "hacker",
        "hackers", "ransomware", "malware", "data leak", "missile", "missiles", "airstrike", "strike", "war",
        "hostage", "hostages", "protest", "protesters", "election", "elections", "intelligence", "terror",
        "terrorist", "terrorism", "attack", "drone", "drones", "irgc", "nuclear", "idf", "rocket", "rockets",
    ],
}
CORE_TERMS = sorted({t for lst in CORE_GROUPS.values() for t in lst})


def _core_pattern(term: str) -> str:
    if term == "מודיעין":
        # Exclude the city Modi'in Illit (מודיעין עילית) from the intelligence keyword.
        return rf"(?<!{_HEB_WCH}){_HEB_PREFIX}מודיעין(?! עילית)(?!{_HEB_WCH})"
    if term == "העבודה":
        # "שוק העבודה" (job market) / "כוח העבודה" (workforce) are not the Labor party.
        return (
            rf"(?<!{_HEB_WCH})(?<!שוק )(?<!תחום )(?<!עולם )(?<!כוח )"
            rf"{_HEB_PREFIX}העבודה(?!{_HEB_WCH})"
        )
    return _word_re(term)


CORE_RE = re.compile("|".join(_core_pattern(t) for t in CORE_TERMS))

# Music-only title detection (conservative, X only).
MUSIC_TITLE_RE = re.compile(
    r"(official\s+music\s+video|\bmusic\s+video\b|\bofficial\s+audio\b|\bofficial\s+lyrics\b|\blyric\s+video\b|"
    r"קליפ\s+רשמי|שיר\s+חדש|ליריקס)",
    re.I,
)
MUSIC_NEWS_GUARD_RE = re.compile(
    r"(חדשות|מבזק|דיווח|ראיון|שידור\s+חי|כתב\s+השטח|חקירה|חיסול|תקיפה|אזעקה|"
    r"\bnews\b|\bbreaking\b|\breport\b|\binterview\b)",
    re.I,
)

NEG_RULES: List[Tuple[str, List[str]]] = [
    ("music", [
        r"(?<![א-ת])(?:[הבולמשכה]{0,3})?שירים(?![א-ת])", r"(?<![א-ת])[הבולמשכה]{0,3}לשיר(?![א-ת])",
        r"(?<![א-ת])[הבולמשכה]{0,3}השיר(?![א-ת])", r"(?<![א-ת])[הבולמשכה]{0,3}בשיר(?![א-ת])",
        _word_re("זמר"), _word_re("זמרת"), r"מוזיקה", r"מוסיקה", r"מוזיקלי", r"מוזיקלית", r"מוזיקאי", r"מוזיקאית",
        r"אלבום", r"סינגל", r"להקה", r"הופעה", r"להופיע", r"סילבסטר", r"קאבר", r"גיטרה", r"קלידן", r"קלידים",
        r"מחרוזת", r"קסטות", r"הזמר במסכה", r"מידד טסה", r"חנן בן ארי", r"איציק קלה", r"איצי קלה", r"יותם ששוני",
        r"הקשב\s*[!|]", r"\bsongs?\b", r"\bsinger\b", r"\balbum\b", r"\bconcert\b",
    ]),
    ("sports", [_word_re(t) for t in [
        "כדורגל", "כדורסל", "טניס", "ספורט", "ליגת העל", "ליגת האלופות", "הפועל", "מכבי", "דרבי",
        "גביע המדינה", "אולימפיאדה", "מרתון", "גולף", "כדוריד", "משחקי",
    ]] + [
        r"מכבי(?! אש)", r"\bfootball\b", r"\bsoccer\b", r"\bbasketball\b", r"\btennis\b", r"\bsports?\b",
    ]),
    ("entertainment_tv", [
        r"קופה ראשית", r"זהו זה", r"הכוורת\s*\|", r"שעשועון", r"טריוויה", r"להב 433", r"יוצרת הסדרה",
        r"סדרת דוקו", r"בת של מי את", r"ערב עם שי שטרן", r"פגישה עם רוני קובן", r"סוכן תרבות", r"מה שתגידו",
        r"הכוכב הבא", r"ריאליטי", r"דוקותיים", r"תיאטרון", r"קולנוע", r"סינמה", r"השחקן", r"השחקנית",
        r"שחקנית", r"קומיקאי", r"סטנדאפ", r"במאית", r"רועי ניק", r"ווארט", r"כוכב הרשת", r"כוכבת",
        r"ברי סרטונים", r"הצינור", r"טוב שבאתם", r"הפרגים", r"מלך הקסטות", r"הופעת אורח", r"פסטיבל",
        r"גורי אלפי", r"מושיקו גמליאלי", r"בת חן סבג", r"תכנית הצהריים של גלי צהל",
        _word_re("שחקן"), _word_re("שחקנים"), _word_re("שחקנית"),
        r"\bmovie\b", r"\btrailer\b", r"\bcelebrity\b", r"\btv\s+show\b", r"\bbox\s+office\b", r"\bactor\b",
        r"\bactress\b",
    ]),
    ("lifestyle_food_health", [
        r"קולינריה", r"מסעד", r"מטבח", _word_re("השף"), _word_re("שפים"), r"מתכון", r"מתכונים",
        r"(?<![א-ת])אוכל(?![א-ת])", _word_re("אוכל"), r"משלוחי האוכל", r"תיירות", r"מלון", r"חופשה",
        r"שלג", r"גשם", r"מזג האוויר", r"טמפרטורות", r"החרמון", r"כיסא גלגלים", r"סרטן", r"אלפא טאו",
        r"אישור השיווק", r"אשוח", r"חג המולד", r"צבא אוקראינה", r"אוקראינה",
        r"\brecipe\b", r"\bcooking\b", r"\brestaurant\b", r"\btravel\b", r"\bweather\b", r"\bhoroscope\b",
    ]),
    ("real_estate", [
        r"נדלן", r"(?<![א-ת])(?<!שכר )[הבולמשכה]{0,3}דירה(?![א-ת])", _word_re("דירות"),
        _word_re("יחידות דיור"), r"מחירי הבתים", r"מחירי הדירות", _word_re("משכנתא"), r"שכונת רקפות",
        r"מכרז לדיור", r"רוכשי דירות", r"קבלנים", r"למגורים", r"הדיירים", r"שוק הנדלן", r"נדלן 10",
        r"תנופת נדלן", r"הזדמנות בבאר שבע", r"\breal\s+estate\b", r"\bapartment\b", r"\bhousing\b",
        r"\bmortgage\b", r"\brent\b",
    ]),
    ("finance_business", [
        r"בורסה", r"וול סטריט", r"מניות", r"מניית", r"שווי הוגן", r"השקעה", r"השקעות", r"הזדמנות השקעה",
        r"קרן סל", r"אגח", r"מטח", r"פארמה", r"מיליארדר", r"אקזיט", r"הייטק", r"מדעי המחשב",
        _word_re("הסבה"), r"בנק אש", r"הבנקאות", r"מס עושר", r"מס העיזבון", r"הערכת שווי",
        r"\bchatgpt\b", r"\bopenai\b", r"תל אביב ניו יורק", r"אנתרופיק", r"claude", r"שבבים", r"השבב", r"מלחמת השבבים", r"רובוט", r"רובוטים",
        r"טסלה", r"סייברקאב", r"\bstocks?\b", r"\bstock\s+market\b", r"\bwall\s+street\b", r"\bcrypto\b",
        r"\bbitcoin\b", r"\binvestment\b", r"\bipo\b", r"\btesla\b", r"\bcybercab\b",
    ]),
    ("personal_finance_lifestyle", [
        r"משקי הבית", r"תעריפי", r"ארנונה", r"חסכונות", r"המחיר הכלכלי", r"הפסיקו לעבוד", r"משפחת רוזנר",
        r"כמה תקבלו", r"התייקרויות", r"ההוצאות שגדלות", r"\bsavings\b", r"\bcost\s+of\s+living\b",
        r"\bhousehold\s+budget\b",
    ]),
    ("human_interest", [
        r"מפגש מרגש", r"רכבה נתקע", r"סניף הדואר", r"כיסא גלגלים", r"עניין[_ ]אישי", r"רב הכותל", r"קבר רשב",
        r"מירון", r"הספיד", r"מצפה יריחו",
    ]),
    ("foreign_offtopic", [_word_re("קובה"), _word_re("הוואנה"), r"\bcuba\b", r"\bhavana\b"]),
    ("local_crime", [
        r"במודיעין עילית", r"נהג האוטובוס שהותקף", r"תקפו באלימות את הנהג", r"נהגי האוטובוס הערבים חוששים",
        r"היכו נהג", r"חטף כדור", r"נורה כשאכל", r"קליע פגע בבית", _word_re("קורקינט"),
        r"תאונת דרכים", r"תאונת עבודה", _word_re("שוד"), _word_re("רכילות"), _word_re("סלבס"),
        _word_re("הישרדות"), _word_re("ליגה"), r"משפחת פשע", r"משפחות פשע",
    ]),
    ("ads_promo", [
        r"פרסומת", r"ממומן", _word_re("קופון"), _word_re("הנחה"), r"מבצע מיוחד", r"להזמין עכשיו", r"משלוח חינם",
        r"\bpromo\b", r"\bdiscount\b", r"\bcoupon\b", r"\bbuy\s+now\b", r"\bsponsored\b", r"\badvertisement\b",
        r"\bgiveaway\b",
    ]),
]
_COMPILED_NEG = [(name, re.compile("|".join(patterns))) for name, patterns in NEG_RULES]


def music_title_reason(item: Dict[str, Any]) -> Optional[str]:
    """Obvious music-only title marker, only when no news guard terms are present."""
    norm_title = normalize(item.get("title") or "")
    m = MUSIC_TITLE_RE.search(norm_title)
    if not m:
        return None
    norm_text = normalize(f"{item.get('title') or ''} {item.get('summary') or ''}")
    if MUSIC_NEWS_GUARD_RE.search(norm_text):
        return None
    return f"music-only title marker ({m.group(0)})"


def off_topic_reasons(item: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Return [(rule_name, matched_text), ...] for hard off-topic rules (X only)."""
    norm_text = normalize(f"{item.get('title') or ''} {item.get('summary') or ''}")
    out: List[Tuple[str, str]] = []
    for name, rx in _COMPILED_NEG:
        m = rx.search(norm_text)
        if m:
            out.append((name, m.group(0)))
    return out


def mission_relevance_hits(item: Dict[str, Any]) -> List[str]:
    """Concrete mission-topic hits in title/summary (not generic format words)."""
    norm_text = normalize(
        f"{item.get('title') or ''} {item.get('summary') or ''} {item.get('text') or ''}"
    )
    hits = {m.group(0) for m in CORE_RE.finditer(norm_text)}
    if has_unit_8200_context(norm_text):
        hits.add("8200")
    return sorted(hits)


def mission_filter_decision(item: Dict[str, Any]) -> Tuple[bool, str]:
    """Return (keep, reason). Applied to every X item before it enters the feed."""
    if item.get("source_type") != "x":
        return False, "unsupported source_type (X only)"
    m_reason = music_title_reason(item)
    if m_reason:
        return False, f"music filter: {m_reason}"
    off = off_topic_reasons(item)
    if off:
        joined = "; ".join(f"{name}: {match}" for name, match in off[:4])
        return False, f"off-topic filter: {joined}"
    hits = mission_relevance_hits(item)
    if not hits:
        return False, "strict mission-relevance gate: no 7-axis topic keyword"
    return True, ""


# --------------------------------------------------------------------------- #
# raw item factory
# --------------------------------------------------------------------------- #
def make_item(
    *,
    prefix: str,
    key: str,
    title: str,
    summary: str,
    source_name: str,
    source_type: str,
    url: str,
    published: Optional[datetime],
    thumbnail_url: Optional[str] = None,
    video_duration: Optional[str] = None,
    is_video: bool = True,
    language: str = "he",
    views: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    title = truncate(strip_html(title), 240)
    summary = truncate(strip_html(summary), 420)
    if not title and not summary:
        return None
    if not title:
        title = truncate(summary, 120)
    if not url:
        return None
    return {
        "id": sha1_id(prefix, key or url),
        "title": title,
        "summary": summary,
        "source_name": source_name or "Unknown",
        "source_type": source_type,
        "published_at": iso_utc(published) if published else None,
        "_published_dt": published,
        "url": url,
        "thumbnail_url": thumbnail_url,
        "video_duration": video_duration,
        "is_video": bool(is_video),
        "language": language,
        "_views": views,
    }


# --------------------------------------------------------------------------- #
# X (Twitter) layer 1 — optional official API v2
# --------------------------------------------------------------------------- #
def fetch_x_api(token: str, cfg: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    xcfg = cfg.get("x_api", {})
    endpoint = xcfg.get("endpoint", "https://api.x.com/2/tweets/search/recent")
    max_results = int(xcfg.get("max_results_per_query", 25))
    items: List[Dict[str, Any]] = []
    errors: List[str] = []
    for q in xcfg.get("queries", []):
        params = {
            "query": q,
            "max_results": str(max(10, max_results)),
            "tweet.fields": "created_at,lang,public_metrics,attachments",
            "expansions": "attachments.media_keys,author_id",
            "media.fields": "type,preview_image_url,url,duration_ms,alt_text",
            "user.fields": "username,name",
        }
        url = endpoint + "?" + urllib.parse.urlencode(params)
        try:
            data = http_get(url, int(cfg.get("request_timeout_seconds", 20)), cfg.get("user_agent", "HebrewOSINTMonitor/3.0"), headers={"Authorization": f"Bearer {token}"})
            payload = json.loads(data.decode("utf-8", "ignore"))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"X API query failed: {exc}")
            continue
        users = {u["id"]: u for u in (payload.get("includes", {}).get("users") or [])}
        media = {m["media_key"]: m for m in (payload.get("includes", {}).get("media") or [])}
        for tw in payload.get("data", []) or []:
            tw_id = tw.get("id", "")
            text = tw.get("text", "")
            user = users.get(tw.get("author_id", ""), {})
            username = user.get("username", "i")
            author_name = user.get("name") or f"@{username}"
            published = parse_date(tw.get("created_at"))
            media_keys = (tw.get("attachments") or {}).get("media_keys") or []
            thumb = None
            duration = None
            has_video = False
            for mk in media_keys:
                m = media.get(mk)
                if not m:
                    continue
                if m.get("type") in ("video", "animated_gif"):
                    has_video = True
                    thumb = m.get("preview_image_url") or thumb
                    if m.get("duration_ms"):
                        secs = int(m["duration_ms"]) // 1000
                        duration = f"{secs // 60}:{secs % 60:02d}"
                elif m.get("type") == "photo" and not thumb:
                    thumb = m.get("url")
            if not has_video:
                continue  # mission is video-only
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
                language=tw.get("lang", "he"),
            )
            if item:
                item["_category_hint"] = None
                item["_x_handle"] = username
                item["_discovered_by"] = "x_api"
                items.append(item)
    return items, errors


# --------------------------------------------------------------------------- #
# X (Twitter) layer 2 — free public search-engine fallback (fault-tolerant)
# --------------------------------------------------------------------------- #
X_STATUS_RE = re.compile(r"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,30})/status(?:es)?/(\d{5,25})", re.I)
XNITTER_RE = re.compile(r"https?://[A-Za-z0-9.\-]+/([A-Za-z0-9_]{1,30})/status(?:es)?/(\d{5,25})", re.I)
VIDEO_HINT_RE = re.compile(r"(וידאו|וידיאו|סרטון|צפו|צפייה|קליפ|תיעוד|וידאו|video|clip|footage)", re.I)


def _ddg_results(query: str, timeout: int, ua: str) -> Tuple[List[Dict[str, str]], str]:
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query, "kl": "il-he"})
    raw = http_get(url, timeout, ua).decode("utf-8", "ignore")
    if "anomaly" in raw.lower() or "captcha" in raw.lower() or len(raw) < 3000:
        return [], "blocked (challenge/anomaly page)"
    out: List[Dict[str, str]] = []
    link_re = re.compile(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
    snip_re = re.compile(r'class="result__snippet"[^>]*>(.*?)</a>', re.S)
    snippets = [strip_html(m.group(1)) for m in snip_re.finditer(raw)]
    for i, m in enumerate(link_re.finditer(raw)):
        href = html.unescape(m.group(1))
        title = strip_html(m.group(2))
        if "uddg=" in href:
            try:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                href = qs.get("uddg", [href])[0]
            except Exception:
                pass
        snip = snippets[i] if i < len(snippets) else ""
        out.append({"url": href, "title": title, "snippet": snip})
    return out, "ok"


def _bing_rss_results(query: str, timeout: int, ua: str) -> Tuple[List[Dict[str, str]], str]:
    url = "https://www.bing.com/search?" + urllib.parse.urlencode({"format": "rss", "q": query, "setlang": "he", "cc": "IL", "count": "30"})
    raw = http_get(url, timeout, ua)
    root = ET.fromstring(raw.lstrip(b"\xef\xbb\xbf \t\r\n"))
    out: List[Dict[str, str]] = []
    for node in root.iter():
        if local_name(node.tag) != "item":
            continue
        title = first_text(node, "title")
        link = first_text(node, "link")
        desc = first_text(node, "description")
        pub = first_text(node, "pubDate")
        out.append({"url": link, "title": title, "snippet": desc, "pubDate": pub})
    return out, "ok"


def fetch_x_free_search(cfg: Dict[str, Any], log: List[str]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    fcfg = cfg.get("x_free_search", {})
    timeout = int(fcfg.get("engine_timeout_seconds", 15))
    ua = cfg.get("user_agent", "HebrewOSINTMonitor/3.0")
    status: Dict[str, Any] = {
        "attempted": bool(fcfg.get("enabled", True)),
        "queries_configured": len(fcfg.get("queries", [])),
        "queries_ok": 0,
        "engines": {
            "duckduckgo_html": {"requests": 0, "ok": 0, "blocked": 0, "errors": 0, "links_found": 0, "last_error": None},
            "bing_rss": {"requests": 0, "ok": 0, "blocked": 0, "errors": 0, "links_found": 0, "last_error": None},
        },
        "links_found": 0,
        "video_links_accepted": 0,
        "non_video_links_skipped": 0,
    }
    items: List[Dict[str, Any]] = []
    if not fcfg.get("enabled", True):
        return items, status

    seen_links = set()
    for qcfg in fcfg.get("queries", []):
        q = f"site:x.com {qcfg['query']}"
        engine_results: List[Dict[str, str]] = []
        q_ok = False
        for engine in ("duckduckgo_html", "bing_rss"):
            st = status["engines"][engine]
            st["requests"] += 1
            try:
                if engine == "duckduckgo_html":
                    res, msg = _ddg_results(q, timeout, ua)
                else:
                    res, msg = _bing_rss_results(q, timeout, ua)
                if msg == "ok":
                    st["ok"] += 1
                    q_ok = True
                else:
                    st["blocked"] += 1
                    st["last_error"] = msg[:160]
                engine_results.extend(res)
            except Exception as exc:  # noqa: BLE001
                st["errors"] += 1
                st["last_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
            time.sleep(0.2)
        if q_ok:
            status["queries_ok"] += 1

        for res in engine_results:
            href = res.get("url", "")
            m = X_STATUS_RE.match(href) or XNITTER_RE.match(href)
            if not m:
                continue
            if "x.com" not in href and "twitter.com" not in href and "xcancel" not in href and "nitter" not in href:
                # only accept genuine X/Twitter status links; ignore unrelated mirrors
                continue
            user, status_id = m.group(1), m.group(2)
            key = f"{user}/{status_id}"
            if key in seen_links:
                continue
            seen_links.add(key)
            status["links_found"] += 1
            text_all = f"{res.get('title','')} {res.get('snippet','')}"
            has_video = bool(VIDEO_HINT_RE.search(text_all))
            if not has_video:
                # mission is video-only: a search snippet is not proof of a video
                status["non_video_links_skipped"] += 1
                continue
            status["video_links_accepted"] += 1
            published = parse_date(res.get("pubDate")) if res.get("pubDate") else None
            item = make_item(
                prefix="x",
                key=key,
                title=res.get("title", "") or res.get("snippet", ""),
                summary=res.get("snippet", ""),
                source_name=f"@{user}",
                source_type="x",
                url=f"https://x.com/{user}/status/{status_id}",
                published=published,
                thumbnail_url=None,
                video_duration=None,
                is_video=True,
                language="he",
            )
            if item:
                item["_category_hint"] = qcfg.get("category_hint")
                item["_x_handle"] = user
                item["_discovered_by"] = "x_free_search"
                items.append(item)
    return items, status


# --------------------------------------------------------------------------- #
# translation layer — 2-tier with SHA-256 cache
# --------------------------------------------------------------------------- #
def prepare_text(text: str) -> str:
    """Clean Hebrew text for translation: strip URLs, hashtags, mentions, boilerplate."""
    if not text:
        return ""
    s = str(text)
    s = re.sub(r"^RT\s+@[\w]+:\s*", "", s)
    s = URL_RE.sub(" ", s)
    s = HASHTAG_RE.sub(" ", s)
    s = MENTION_RE.sub(" ", s)
    s = s.replace("\u200f", "").replace("\u200e", "").replace("\u202b", "").replace("\u202c", "")
    s = WS_RE.sub(" ", s)
    return s.strip()


HEBREW_RE = re.compile(r"[\u0590-\u05FF]")


def hebrew_char_count(text: Any) -> int:
    return len(HEBREW_RE.findall(str(text or "")))


def translation_output_ok(src: str, out: Any) -> bool:
    """Reject empty output, unchanged Hebrew, or partially untranslated text."""
    src = str(src or "")
    out = str(out or "")
    if not out.strip():
        return False
    if not src.strip():
        return True
    src_he = hebrew_char_count(src)
    if src_he == 0:
        # nothing translatable (emoji/link/mention only): the original text is fine
        return True
    if normalize(out) == normalize(src):
        return False
    out_he = hebrew_char_count(out)
    # allow only a tiny quoted Hebrew proper noun, never a half-translated text
    return out_he == 0 or (out_he <= 6 and out_he * 10 <= src_he)


def field_requires_translation(src: Any) -> bool:
    """True when the prepared text of a field contains Hebrew characters to translate."""
    return hebrew_char_count(prepare_text(str(src or ""))) > 0


def translation_fields_untranslated(item: Dict[str, Any]) -> bool:
    """True when a feed item's Persian fields are missing or still contain untranslated Hebrew."""
    if not isinstance(item, dict):
        return False
    t = item.get("title") or ""
    s = item.get("summary") or ""
    tfa = item.get("title_fa") or ""
    sfa = item.get("summary_fa") or ""
    t_needs = field_requires_translation(t)
    s_needs = field_requires_translation(s)
    if not t_needs and not s_needs:
        return False
    if item.get("translation_source") == "untranslated":
        return True
    if t_needs and not translation_output_ok(prepare_text(t), tfa):
        return True
    if s_needs and not translation_output_ok(prepare_text(s), sfa):
        return True
    return False


def rule_based_note(item: Dict[str, Any]) -> str:
    cat = item.get("category", "internal")
    prio = item.get("priority", "supplemental")
    kws = item.get("matched_keywords") or []
    fa_words: List[str] = []
    for k in kws:
        nk = normalize(k)
        fa = KEYWORD_FA.get(nk) or KEYWORD_FA.get(k)
        if fa and fa not in fa_words:
            fa_words.append(fa)
        if len(fa_words) >= 4:
            break
    parts = [CATEGORY_NOTE_FA.get(cat, "")]
    if fa_words:
        parts.append("کلیدواژه‌ها: " + "، ".join(fa_words))
    parts.append(PRIORITY_NOTE_FA.get(prio, ""))
    note = "؛ ".join(p for p in parts if p) + "."
    return truncate(note, 220)


def rule_based_claim_status(item: Dict[str, Any], rules: Dict[str, str]) -> str:
    text = normalize(" ".join([item.get("title", ""), item.get("summary", "")]))
    if any(w in text for w in ("תחקיר", "חשיפה", "בלעדי", "פרסום ראשון", "הותר לפרסמ", "הדלפ", "חושף")):
        return rules.get("investigative", "گزارش اختصاصی / تحقیقی")
    if any(w in text for w in ("ראיון", "ריאיון", "מראיין", "בשיחה", "התארח")):
        return rules.get("interview", "مصاحبه")
    if any(w in text for w in ("ניתוח", "פרשנות", "דעה", "אנליזה", "מסביר", "בעיני")):
        return rules.get("analysis", "تحلیل کارشناسی")
    if any(w in text for w in ("דובר צהל", "דובר צה", "הודעה רשמית", "משרד הבטחון", "לשכת ראש הממשלה", "מטעם", "רשמית")):
        return rules.get("official", "موضع رسمی")
    if item.get("source_type") == "x":
        return rules.get("default_x", "ادعای رسانه‌ای / پست ایکس (بررسی مستقل نشده)")
    return rules.get("default_x", "گزارش رسانه‌ای")


_BATCH_PROVIDERS = {"google_gtx_batch", "clients5_batch", "translate_google_dict_batch"}
_SINGLE_PROVIDERS = {"google_gtx_single", "clients5_single", "translate_google_dict_single", "mymemory"}
_PROVIDER_ALIASES = {
    "clients5_google": ("clients5_batch", "clients5_single"),
    "google_gtx": ("google_gtx_batch", "google_gtx_single"),
    "google_gtx_batch": ("google_gtx_batch",),
    "google_gtx_single": ("google_gtx_single",),
    "clients5_batch": ("clients5_batch",),
    "clients5_single": ("clients5_single",),
    "translate_google_dict": ("translate_google_dict_batch", "translate_google_dict_single"),
    "translate_google_dict_batch": ("translate_google_dict_batch",),
    "translate_google_dict_single": ("translate_google_dict_single",),
    "mymemory": ("mymemory",),
}
_DEFAULT_ENDPOINTS = (
    "google_gtx_batch",
    "clients5_batch",
    "google_gtx_single",
    "clients5_single",
    "translate_google_dict_single",
    "mymemory",
)
_PROVIDER_METHODS = {
    "google_gtx_batch": "_prov_google_gtx_batch",
    "clients5_batch": "_prov_clients5_batch",
    "translate_google_dict_batch": "_prov_translate_google_dict_batch",
    "google_gtx_single": "_prov_google_gtx_single",
    "clients5_single": "_prov_clients5_single",
    "translate_google_dict_single": "_prov_translate_google_dict_single",
    "mymemory": "_prov_mymemory_single",
}


# HTTP statuses where the free Gemini tier makes a retry on the fallback model
# worthwhile: retired/missing model (404) and transient rate-limit / server
# errors (429, 500, 502, 503, 504).  Network errors / timeouts (code is None)
# already fell back before this change.
GEMINI_FALLBACK_HTTP_CODES = (404, 429, 500, 502, 503, 504)


def gemini_should_fallback(exc: BaseException) -> bool:
    """True when a Gemini error on the primary model should try the fallback model."""
    code = Translator._http_status(exc)
    if code is None:
        return True  # timeout / network error
    return code in GEMINI_FALLBACK_HTTP_CODES


def gemini_generate_json(
    prompt: str,
    *,
    models: List[str],
    api_key: str,
    thinking_level: str,
    timeout_s: int,
    post_json: Optional[Any] = None,
    label: str = "AI tier",
    on_error: Optional[Any] = None,
) -> Tuple[Optional[str], str]:
    """POST one generateContent prompt to Gemini with safe model fallback.

    Uses header auth (``x-goog-api-key``) so the key never appears in a URL, keeps
    ``responseMimeType=application/json`` and optional ``thinkingLevel`` (LOW), and
    falls back from the primary model to the configured fallback model on 404,
    429, 5xx or network/timeout errors.  Returns ``(raw_text, model_used)``;
    ``raw_text`` is ``None`` on failure and ``model_used`` is the last model tried.
    """
    if post_json is None:
        post_json = http_post_json
    models = [str(m).strip() for m in (models or []) if str(m or "").strip()]
    if not models:
        return None, ""
    gen_cfg: Dict[str, Any] = {"responseMimeType": "application/json"}
    if thinking_level:
        # Gemini 3+ rejects deprecated sampling params and defaults to medium thinking,
        # which is too slow for a batch turn; LOW keeps latency bounded.
        gen_cfg["thinkingConfig"] = {"thinkingLevel": str(thinking_level).upper()}
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": gen_cfg,
    }
    resp: Any = None
    model = models[-1]
    for idx, candidate_model in enumerate(models):
        model = candidate_model
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        t0 = time.time()
        try:
            resp = post_json(url, payload, timeout_s, headers={"x-goog-api-key": api_key})
            break
        except Exception as exc:  # noqa: BLE001
            elapsed = time.time() - t0
            detail = Translator._http_error_detail(exc, api_key)
            if on_error:
                on_error(
                    f"{label} (gemini/{model}) failed after {elapsed:.1f}s: "
                    f"{type(exc).__name__}: {detail}"
                )
            resp = None
            if gemini_should_fallback(exc) and idx < len(models) - 1:
                continue
            return None, model
    if resp is None:
        return None, model
    raw_text, finish = Translator._gemini_extract_text(resp)
    if not raw_text.strip():
        block = ""
        if isinstance(resp, dict):
            block = str((resp.get("promptFeedback") or {}).get("blockReason") or "")
        if on_error:
            on_error(
                f"{label} (gemini/{model}) returned empty text "
                f"(finishReason={finish or 'n/a'}, blockReason={block or 'n/a'})"
            )
        return None, model
    return raw_text, model


class Translator:
    """Two-tier Hebrew->Persian translator with persistent SHA-256 cache.

    Tier 1 (if GEMINI_API_KEY or GROQ_API_KEY is set): AI news-grade batch translation
    with note_fa and claim_status_fa.  Tier 2 (always, zero-key): free Google Translate
    web endpoint (clients5), with translate.googleapis.com and MyMemory fallbacks.
    """

    def __init__(self, cfg: Dict[str, Any], cache: Dict[str, Any], router: Optional[Any] = None):
        self.tcfg = cfg.get("translation", {})
        self.sl = self.tcfg.get("source_lang", "he")
        self.tl = self.tcfg.get("target_lang", "fa")
        self.timeout = int(cfg.get("request_timeout_seconds", 20))
        self.ua = cfg.get("user_agent", "HebrewOSINTMonitor/3.0")
        self.cache: Dict[str, Dict[str, Any]] = cache.setdefault("entries", {})
        self.dirty = False
        self.gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
        self.groq_key = os.environ.get("GROQ_API_KEY", "").strip()
        self.openrouter_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        self.sambanova_key = os.environ.get("SAMBANOVA_API_KEY", "").strip()
        try:
            import ai_router as air
        except ImportError:
            from . import ai_router as air
        self.router = router if router is not None else air.MultiAIRouter(cfg, post_json=_ai_router_post)
        self.ai_keys = {
            "gemini": self.gemini_key,
            "groq": self.groq_key,
            "openrouter": self.openrouter_key,
            "sambanova": self.sambanova_key,
        }
        # First keyed provider in the configured waterfall order (gemini first).
        self.ai_source = next((name for name in self.router.order if self.ai_keys.get(name)), None)
        self.ai_provider_used = ""
        self.new_count = 0
        self.failed_this_run = 0
        self.last_errors: List[str] = []
        self._last_free_call = 0.0
        self.ai_used_this_run = 0
        self.ai_model_used = ""
        self.free_used_this_run = 0
        self._ai_failed = False
        # ---- Tier 2 resilience (backoff/jitter, rotation, cooldown) ---- #
        tier2_cfg = self.tcfg.get("tier2", {})
        if not isinstance(tier2_cfg, dict):
            tier2_cfg = {}
        self.tier2 = tier2_cfg
        self._providers = self._resolve_providers(tier2_cfg.get("endpoints"))
        self._provider_state: Dict[str, Dict[str, Any]] = {}
        self.provider_used_this_run: Dict[str, int] = {}
        self.http_calls_this_run = 0
        self._max_errors = 40
        self._backoff_base = max(0.0, float(tier2_cfg.get("backoff_base_seconds", 1.5)))
        self._backoff_max = max(0.0, float(tier2_cfg.get("backoff_max_seconds", 12.0)))
        self._backoff_jitter = max(0.0, float(tier2_cfg.get("backoff_jitter_seconds", 0.6)))
        self._max_retries = max(0, int(tier2_cfg.get("max_retries_per_provider", 2)))
        self._cooldown = max(0.0, float(tier2_cfg.get("provider_cooldown_seconds", 300.0)))
        self._single_max_chars = max(100, int(tier2_cfg.get("single_max_chars", 900)))
        self._rng = random.Random()

    @classmethod
    def _resolve_providers(cls, endpoints: Any) -> List[str]:
        out: List[str] = []
        items = endpoints if isinstance(endpoints, (list, tuple)) else []
        for name in items:
            for expanded in _PROVIDER_ALIASES.get(str(name), ()):
                if expanded not in out:
                    out.append(expanded)
        if not out:
            out = list(_DEFAULT_ENDPOINTS)
        return out

    def text_key(self, text: str) -> str:
        return hashlib.sha256(normalize(text).encode("utf-8", "ignore")).hexdigest()

    def lookup(self, text: str) -> Optional[Dict[str, Any]]:
        if not text:
            return None
        return self.cache.get(self.text_key(text))

    def put(self, text: str, fa: str, src: str, **extra: Any) -> None:
        if not text or not fa:
            return
        k = self.text_key(text)
        entry = {"fa": fa, "src": src, "at": iso_utc(now_utc())}
        for ek, ev in extra.items():
            if ev:
                entry[ek] = ev
        old = self.cache.get(k)
        if old and old.get("note_fa") and not entry.get("note_fa"):
            entry["note_fa"] = old["note_fa"]
        if old and old.get("claim_status_fa") and not entry.get("claim_status_fa"):
            entry["claim_status_fa"] = old["claim_status_fa"]
        old_hits = int((old or {}).get("hits", 0))
        entry["hits"] = old_hits + 1
        self.cache[k] = entry
        self.dirty = True
        self.new_count += 1

    # ---- Tier 1: AI ------------------------------------------------------ #
    @staticmethod
    def _sanitize_error_text(text: Any, secret: str = "", limit: int = 300) -> str:
        """Collapse whitespace, redact anything that looks like a key, and cap length."""
        s = re.sub(r"\s+", " ", str(text or "")).strip()
        if secret:
            s = s.replace(secret, "***")
        s = re.sub(r"(?i)\b(key|api_key|apikey|access_token|token)=([^&\s\"'<>]+)", r"\1=***", s)
        s = re.sub(r"AIza[0-9A-Za-z_\-]{8,}", "***", s)
        s = re.sub(r"gsk_[0-9A-Za-z]{8,}", "***", s)
        return s[:limit]

    @classmethod
    def _http_error_detail(cls, exc: BaseException, secret: str = "", limit: int = 300) -> str:
        """Best-effort HTTP status + sanitized response-body snippet for an API error."""
        code = cls._http_status(exc)
        body = ""
        fp = getattr(exc, "fp", None)
        if fp is not None:
            try:
                raw = fp.read()
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8", "ignore")
                body = str(raw or "")
            except Exception:  # noqa: BLE001
                body = ""
        snippet = cls._sanitize_error_text(body, secret, limit)
        if not snippet:
            reason = getattr(exc, "reason", None) or str(exc)
            snippet = cls._sanitize_error_text(reason, secret, limit)
        if code is not None:
            return f"HTTP {code}: {snippet}" if snippet else f"HTTP {code}"
        return snippet or type(exc).__name__

    @staticmethod
    def _gemini_extract_text(resp: Any) -> Tuple[str, str]:
        """Return (text, finishReason) from a generateContent response, skipping thought parts."""
        if not isinstance(resp, dict):
            return "", ""
        cands = resp.get("candidates") or []
        if not cands or not isinstance(cands[0], dict):
            return "", ""
        c0 = cands[0]
        finish = str(c0.get("finishReason") or "")
        parts = (c0.get("content") or {}).get("parts") or []
        chunks = [
            p.get("text")
            for p in parts
            if isinstance(p, dict) and not p.get("thought") and isinstance(p.get("text"), str)
        ]
        return "".join(chunks), finish

    def _ai_batch(self, rows: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
        if not self.ai_source:
            return None
        t1 = self.tcfg.get("tier1", {})
        if not isinstance(t1, dict):
            t1 = {}
        prompt = (
            "You are a professional Hebrew-to-Persian news translator and OSINT editor. "
            "Translate each item's Hebrew title and description into fluent, accurate, news-grade Persian (فارسی روان و خبری). "
            "Preserve exact Persian names of people/agencies/places (موساد، شاباک، کنست، حزب‌الله، آیزنکوت، نتانیاهو، سپاه پاسداران، کان ۱۱، شبکه ۱۳، ارتش اسرائیل، سخنگوی ارتش). "
            "Do NOT invent facts. If the description is empty, write a neutral Persian summary based only on the title. "
            "For each item also produce: "
            "note_fa = one short Persian sentence (max 25 words) explaining the news/strategic significance based only on the text; "
            "claim_status_fa = exactly one of: «گزارش رسانه‌ای» / «تحلیل کارشناسی» / «مصاحبه» / «موضع رسمی» / «گزارش اختصاصی» / «اظهارنظر شخصی» / «ادعای رسانه‌ای» / «نیازمند بررسی بیشتر». "
            "Respond ONLY with a JSON object: {\"items\":[{\"id\":1,\"title_fa\":\"...\",\"summary_fa\":\"...\",\"note_fa\":\"...\",\"claim_status_fa\":\"...\"}]}."
        )
        user_payload = {"items": rows}
        full_prompt = prompt + "\n\nINPUT JSON:\n" + json.dumps(user_payload, ensure_ascii=False)
        try:
            import ai_router as air
        except ImportError:
            from . import ai_router as air
        model_overrides: Dict[str, List[str]] = {}
        primary = str(t1.get("gemini_model") or "gemini-3.8-flash").strip()
        fallback = str(t1.get("gemini_fallback_model") or "").strip()
        gemini_models: List[str] = [primary] if primary else []
        if fallback and fallback != primary:
            gemini_models.append(fallback)
        if gemini_models:
            model_overrides["gemini"] = gemini_models
        groq_model = str(t1.get("groq_model") or "").strip()
        if groq_model:
            base_groq = list((self.router.providers.get("groq") or {}).get("models") or [])
            model_overrides["groq"] = [groq_model] + [m for m in base_groq if m != groq_model]
        keys = {
            "gemini": self.gemini_key,
            "groq": self.groq_key,
            "openrouter": self.openrouter_key,
            "sambanova": self.sambanova_key,
        }
        res = self.router.generate_json(
            full_prompt,
            label="AI tier",
            keys=keys,
            model_overrides=model_overrides,
            error_sink=self._err,
        )
        self.ai_model_used = res.model
        if res.provider:
            self.ai_provider_used = res.provider
        raw_text = res.text
        provider = res.provider or self.ai_source or "ai"
        model = res.model
        if not raw_text:
            return None
        try:
            parsed = air.extract_json(raw_text)
            items = parsed.get("items") if isinstance(parsed, dict) else parsed
            if isinstance(items, list):
                return items
            self._err(
                f"AI tier ({provider}/{model}) returned unexpected JSON shape: "
                f"{self._sanitize_error_text(raw_text, limit=200)}"
            )
        except ValueError as exc:
            self._err(
                f"AI tier ({provider}/{model}) returned non-JSON: {type(exc).__name__}: "
                f"{self._sanitize_error_text(raw_text, limit=200)}"
            )
        except Exception as exc:  # noqa: BLE001
            secret = keys.get(res.provider, "")
            self._err(
                f"AI tier ({provider}/{model}) failed: {type(exc).__name__}: "
                f"{self._sanitize_error_text(str(exc), secret, 200)}"
            )
        return None

    # ---- Tier 2: free endpoints ----------------------------------------- #
    # Providers are tried in the configured order.  Batch-capable providers are
    # used first (fewer requests => fewer 429s on shared GitHub Actions IPs),
    # with per-item providers as the last resort.  Every provider call gets
    # exponential backoff + jitter on 429/5xx, and a provider that still fails
    # goes into cooldown so the rest of the run does not keep hammering it.
    def _sleep(self) -> None:
        gap = float(self.tier2.get("sleep_seconds", 0.35))
        dt = time.time() - self._last_free_call
        if dt < gap:
            time.sleep(gap - dt)
        self._last_free_call = time.time()

    def _err(self, msg: str) -> None:
        self.last_errors.append(msg)
        if len(self.last_errors) > self._max_errors:
            del self.last_errors[:-self._max_errors]

    @staticmethod
    def _http_status(exc: BaseException) -> Optional[int]:
        code = getattr(exc, "code", None)
        return code if isinstance(code, int) else None

    @classmethod
    def _is_retryable(cls, exc: BaseException) -> bool:
        code = cls._http_status(exc)
        if code in (408, 425, 429, 500, 502, 503, 504):
            return True
        if isinstance(exc, TimeoutError):
            return True
        if isinstance(exc, urllib.error.URLError) and not isinstance(exc, urllib.error.HTTPError):
            return True
        return False

    def _provider_available(self, name: str) -> bool:
        st = self._provider_state.get(name)
        if not st:
            return True
        return time.time() >= float(st.get("cooldown_until", 0.0))

    def _call_provider(self, name: str, fn, *args) -> Any:
        """Call one free provider with backoff+jitter on 429/5xx and cooldown on failure."""
        if not self._provider_available(name):
            return None
        attempts = self._max_retries + 1
        for attempt in range(attempts):
            self._sleep()
            self.http_calls_this_run += 1
            try:
                res = fn(*args)
            except Exception as exc:  # noqa: BLE001
                self._err(f"{name}: {type(exc).__name__}: {str(exc)[:100]}")
                if not self._is_retryable(exc):
                    return None
                if attempt < attempts - 1:
                    delay = min(self._backoff_max, self._backoff_base * (2 ** attempt))
                    if self._backoff_jitter > 0:
                        delay += self._rng.uniform(0.0, self._backoff_jitter)
                    if delay > 0:
                        time.sleep(delay)
                    continue
                st = self._provider_state.setdefault(name, {"failures": 0, "cooldown_until": 0.0})
                st["failures"] = int(st.get("failures", 0)) + 1
                st["cooldown_until"] = time.time() + self._cooldown
                return None
            if res is None:
                return None
            st = self._provider_state.setdefault(name, {"failures": 0, "cooldown_until": 0.0})
            st["failures"] = 0
            return res
        return None

    def _note_provider_used(self, name: str) -> None:
        self.provider_used_this_run[name] = self.provider_used_this_run.get(name, 0) + 1

    def _run_provider(self, name: str, arg: Any) -> Any:
        method_name = _PROVIDER_METHODS.get(name)
        if not method_name:
            return None
        fn = getattr(self, method_name)
        return self._call_provider(name, fn, arg)

    def _batch_providers(self) -> List[str]:
        return [p for p in self._providers if p in _BATCH_PROVIDERS]

    def _single_providers(self) -> List[str]:
        return [p for p in self._providers if p in _SINGLE_PROVIDERS]

    # -- raw provider calls (raise on HTTP errors; return parsed text/None) -- #
    def _prov_google_gtx_batch(self, texts: List[str]) -> Optional[List[Optional[str]]]:
        params = [("client", "gtx"), ("sl", self.sl), ("tl", self.tl)] + [("q", t) for t in texts]
        url = "https://translate.googleapis.com/translate_a/t?" + urllib.parse.urlencode(params)
        d = json.loads(http_get(url, self.timeout, self.ua).decode("utf-8", "ignore"))
        return self._parse_batch(d, len(texts))

    def _prov_clients5_batch(self, texts: List[str]) -> Optional[List[Optional[str]]]:
        params = [("client", "dict-chrome-ex"), ("sl", self.sl), ("tl", self.tl)] + [("q", t) for t in texts]
        url = "https://clients5.google.com/translate_a/t?" + urllib.parse.urlencode(params)
        d = json.loads(http_get(url, self.timeout, self.ua).decode("utf-8", "ignore"))
        return self._parse_batch(d, len(texts))

    def _prov_translate_google_dict_batch(self, texts: List[str]) -> Optional[List[Optional[str]]]:
        params = [("client", "dict-chrome-ex"), ("sl", self.sl), ("tl", self.tl)] + [("q", t) for t in texts]
        url = "https://translate.google.com/translate_a/t?" + urllib.parse.urlencode(params)
        d = json.loads(http_get(url, self.timeout, self.ua).decode("utf-8", "ignore"))
        return self._parse_batch(d, len(texts))

    @staticmethod
    def _parse_batch(d: Any, n: int) -> Optional[List[Optional[str]]]:
        out: List[Optional[str]] = [None] * n
        if not isinstance(d, list) or not d:
            return None
        if n == 1:
            first = d[0]
            if isinstance(first, str) and first.strip():
                out[0] = first.strip()
                return out
            if isinstance(first, list) and first:
                if isinstance(first[0], str) and first[0].strip():
                    out[0] = first[0].strip()
                    return out
                # translate_a/single style: [[[text, orig, ...], ...]]
                txt = "".join(s[0] for s in first if isinstance(s, list) and s and isinstance(s[0], str))
                if txt.strip():
                    out[0] = txt.strip()
                    return out
            return None
        if len(d) == n:
            got = False
            for i, x in enumerate(d):
                if isinstance(x, str):
                    out[i] = x.strip() or None
                elif isinstance(x, list) and x and isinstance(x[0], str):
                    out[i] = x[0].strip() or None
                if out[i]:
                    got = True
            return out if got else None
        return None

    def _prov_google_gtx_single(self, text: str) -> Optional[str]:
        url = "https://translate.googleapis.com/translate_a/single?" + urllib.parse.urlencode(
            {"client": "gtx", "sl": self.sl, "tl": self.tl, "dt": "t", "q": text})
        d = json.loads(http_get(url, self.timeout, self.ua).decode("utf-8", "ignore"))
        segs = d[0] if isinstance(d, list) and d else []
        out = "".join(s[0] for s in segs if isinstance(s, list) and s and isinstance(s[0], str))
        return out.strip() or None

    def _prov_clients5_single(self, text: str) -> Optional[str]:
        params = [("client", "dict-chrome-ex"), ("sl", self.sl), ("tl", self.tl), ("q", text)]
        url = "https://clients5.google.com/translate_a/t?" + urllib.parse.urlencode(params)
        d = json.loads(http_get(url, self.timeout, self.ua).decode("utf-8", "ignore"))
        res = self._parse_batch(d, 1)
        return res[0] if res else None

    def _prov_translate_google_dict_single(self, text: str) -> Optional[str]:
        params = [("client", "dict-chrome-ex"), ("sl", self.sl), ("tl", self.tl), ("q", text)]
        url = "https://translate.google.com/translate_a/t?" + urllib.parse.urlencode(params)
        d = json.loads(http_get(url, self.timeout, self.ua).decode("utf-8", "ignore"))
        res = self._parse_batch(d, 1)
        return res[0] if res else None

    def _prov_mymemory_single(self, text: str) -> Optional[str]:
        url = "https://api.mymemory.translated.net/get?" + urllib.parse.urlencode(
            {"q": text[:480], "langpair": f"{self.sl}|{self.tl}"})
        d = json.loads(http_get(url, self.timeout, self.ua).decode("utf-8", "ignore"))
        out = ((d.get("responseData") or {}).get("translatedText") or "").strip()
        if out and "MYMEMORY WARNING" not in out.upper():
            return out
        return None

    # -- orchestration -- #
    @staticmethod
    def _split_text(text: str, limit: int) -> List[str]:
        if len(text) <= limit:
            return [text]
        pieces: List[str] = []
        cur: List[str] = []
        cur_len = 0
        for w in text.split():
            if cur and cur_len + len(w) + 1 > limit:
                pieces.append(" ".join(cur))
                cur, cur_len = [], 0
            cur.append(w)
            cur_len += len(w) + 1
        if cur:
            pieces.append(" ".join(cur))
        return pieces

    def _translate_single_provider(self, text: str) -> Optional[str]:
        if not text or not text.strip():
            return None
        if len(text) > self._single_max_chars:
            parts = self._split_text(text, self._single_max_chars)
            if len(parts) > 1:
                outs = [self._translate_single_provider(p) for p in parts]
                if all(outs):
                    return " ".join(o.strip() for o in outs if o)
                return None
        for name in self._single_providers():
            res = self._run_provider(name, text)
            if res and translation_output_ok(text, res):
                self._note_provider_used(name)
                return res.strip()
        return None

    def _translate_batch_chunk(self, chunk_texts: List[str]) -> List[Optional[str]]:
        n = len(chunk_texts)
        best: List[Optional[str]] = [None] * n
        for name in self._batch_providers():
            unresolved = [i for i in range(n) if best[i] is None]
            if not unresolved:
                break
            sub = [chunk_texts[i] for i in unresolved]
            res = self._run_provider(name, sub)
            if not res:
                continue
            for j, i in enumerate(unresolved):
                cand = res[j] if j < len(res) else None
                if cand and translation_output_ok(chunk_texts[i], cand):
                    best[i] = cand.strip()
                    self._note_provider_used(name)
        for i, src in enumerate(chunk_texts):
            if best[i] is None:
                best[i] = self._translate_single_provider(src)
        return best

    def _free_one(self, text: str) -> Optional[str]:
        return self._translate_single_provider(text)

    def _free_batch(self, texts: List[str]) -> List[Optional[str]]:
        """Translate texts in polite batches, rotating providers with backoff."""
        max_items = int(self.tier2.get("batch_max_items", 10))
        max_chars = int(self.tier2.get("batch_max_chars", 1500))
        out: List[Optional[str]] = [None] * len(texts)
        chunks: List[List[int]] = []
        cur: List[int] = []
        cur_chars = 0
        for i, t in enumerate(texts):
            if cur and (len(cur) >= max_items or cur_chars + len(t) > max_chars):
                chunks.append(cur)
                cur, cur_chars = [], 0
            cur.append(i)
            cur_chars += len(t) + 4
        if cur:
            chunks.append(cur)
        for chunk in chunks:
            chunk_texts = [texts[i] for i in chunk]
            res = self._translate_batch_chunk(chunk_texts)
            for j, i in enumerate(chunk):
                out[i] = res[j] if j < len(res) else None
                if out[i]:
                    self.free_used_this_run += 1
        return out

    @staticmethod
    def _is_ai_source(src: Any) -> bool:
        """True for cache entries produced by any free AI provider in the router chain."""
        return str(src or "").startswith(("gemini", "groq", "openrouter", "sambanova", "pollinations"))

    def lookup_valid(self, text: str) -> Optional[Dict[str, Any]]:
        """Cache lookup that rejects empty or partially untranslated (Hebrew-left) entries."""
        e = self.lookup(text)
        if not e:
            return None
        src = str(e.get("src", ""))
        if self._is_ai_source(src):
            return e
        return e if translation_output_ok(text, e.get("fa", "")) else None

    def cached_is_weak(self, text: str) -> bool:
        """True when the cached translation exists but is unusable (e.g. Hebrew left in)."""
        e = self.lookup(text)
        if not e:
            return False
        if hebrew_char_count(text) == 0:
            return False
        src = str(e.get("src", ""))
        if self._is_ai_source(src):
            return False
        return not translation_output_ok(text, e.get("fa", ""))

    def translate_missing(self, missing_texts: List[str], force_texts: Optional[Iterable[str]] = None) -> None:
        """Translate every text not in cache (tier 2) and store in cache.

        `force_texts` are retranslated even if a (weak/unusable) cached entry exists.
        """
        if not missing_texts:
            return
        max_new = int(self.tcfg.get("max_new_translations_per_run", 260))
        force = set(force_texts or [])
        todo = missing_texts[:max_new]
        # Tier 1 (AI) — needs paired items; handled by translate_items_with_ai()
        # Tier 2 (free)
        remaining = [t for t in todo if (t in force) or not self.lookup(t)]
        free_tr = self._free_batch(remaining) if remaining else []
        for t, fa in zip(remaining, free_tr):
            if fa and translation_output_ok(t, fa):
                self.put(t, fa.strip(), "google_free")
            else:
                self.failed_this_run += 1
        if len(missing_texts) > max_new:
            self._err(f"translation cap reached: {len(missing_texts)} missing, {max_new} attempted this run")


# --------------------------------------------------------------------------- #
# pipeline
# --------------------------------------------------------------------------- #
def enrich(item: Dict[str, Any], clf: Classifier) -> Dict[str, Any]:
    text_for_match = f"{item.get('title', '')} {item.get('summary', '')}"
    category, priority, matched, score, has_critical = clf.classify(text_for_match, item.get("source_type", "x"), item.get("_category_hint"))
    is_video = bool(item.get("is_video")) or item.get("source_type") == "x"
    # noise filter: drop sports/entertainment/general items unless a critical mission keyword matched.
    # An item with NO mission keyword, NO generic security keyword and NO axis keyword is unrelated
    # to the 7 mission axes and is dropped (relevance-first, per the mission prompt).
    generic_only = {"ישראל", "צפו", "שר", "צבא"}
    has_axis_signal = any(k not in generic_only for k in matched) or (clf.category_match(text_for_match) is not None)
    # strict mission gate + off-topic/music filter — applies to every X item.
    # (This replaces the old score==0/no-axis relevance heuristic, which missed non-Hebrew
    # X items and bypassed noise rules when a generic "critical" format word matched.)
    filter_ok, _filter_reason = mission_filter_decision(item)
    drop = not filter_ok
    item["drop_flag"] = drop
    item["category"] = category
    item["category_label_fa"] = CATEGORY_LABEL_FA.get(category, category)
    item["category_label_he"] = CATEGORY_LABEL_HE.get(category, category)
    item["priority"] = priority
    item["priority_label_fa"] = PRIORITY_LABEL_FA[priority]
    item["priority_score"] = score
    item["matched_keywords"] = matched
    item["is_video"] = is_video

    published_dt = item.pop("_published_dt", None)
    if not item.get("published_at") and published_dt:
        item["published_at"] = iso_utc(published_dt)
    views = item.pop("_views", None)
    if views is not None:
        item["views"] = views
    if item.get("_x_handle") and not item.get("author_handle"):
        item["author_handle"] = str(item["_x_handle"]).lstrip("@")
    for k in list(item.keys()):
        if k.startswith("_") and k not in ("_discovered_by",):
            item.pop(k, None)
    if "_discovered_by" in item:
        item["discovered_by"] = item.pop("_discovered_by")
    return item


def _apply_editorial_layer(items: List[Dict[str, Any]], sources_x: Dict[str, Any], now: datetime) -> Dict[str, Any]:
    """Apply the free deterministic editorial engine to every feed item.

    Adds the Master Prompt editorial fields without removing any existing field,
    annotates evolution/duplicate labels, and returns rollup metrics.
    """
    try:
        import editorial as ed  # run as script: python3 collector/monitor.py
    except ImportError:
        from . import editorial as ed  # imported as package collector.monitor
    refs_doc = ed.load_refs()
    known_handles = {
        str(a.get("handle", "")).lower().lstrip("@")
        for a in (sources_x.get("accounts") or [])
        if isinstance(a, dict) and a.get("handle")
    }
    for it in items:
        url = str(it.get("url") or "")
        m = re.search(r"(?:x|twitter)\.com/([A-Za-z0-9_]{1,30})/status", url, re.I)
        handle = m.group(1) if m else ""
        meta = {
            "category": it.get("category"),
            "handle": handle,
            "known_source": handle.lower() in known_handles if handle else False,
            "has_media": bool(it.get("is_video")) or bool(it.get("thumbnail_url")),
            "thread_partial": bool(it.get("thread_partial")),
            "missing_context": it.get("missing_context") or [],
        }
        ed.apply_editorial(it, refs_doc=refs_doc, now=now, meta=meta)
    ed.annotate_evolution(items)
    metrics = ed.build_editorial_metrics(items, now)
    print(
        f"[editorial] active={metrics['active_count']} review={metrics['review_count']} "
        f"archive={metrics['archive_count']} core_explore_100="
        f"{metrics['core_explore_100']['core_pct']}%/{metrics['core_explore_100']['explore_pct']}%"
    )
    return metrics


def run_ai_rescue(
    rejected_items: List[Dict[str, Any]],
    *,
    handle_tiers: Dict[str, int],
    cache: Dict[str, Any],
    cfg: Dict[str, Any],
    gemini_key: str,
    now: Optional[datetime] = None,
    router: Optional[Any] = None,
) -> Dict[str, Any]:
    """Free AI second-chance classifier for rejected Priority 1/2 Hebrew videos.

    Cached verdicts in ``cache['ai_rescue']['entries']`` (inside the committed
    data/translations_cache.json) are applied first so rejected items are never
    re-sent to the AI layer every run.  Only the remaining candidates go out in
    ONE batched JSON request through the shared ``MultiAIRouter`` waterfall
    (gemini-3.8-flash -> gemini-3.6-flash -> groq -> openrouter -> sambanova ->
    pollinations).  Any API error or malformed JSON fails safe: no rescue is
    applied and the error is reported in ``errors`` (stats.json
    ``filter_telemetry.ai_rescue_errors``).
    """
    try:
        import ai_rescue as ar
    except ImportError:
        from . import ai_rescue as ar

    now_dt = now or now_utc()
    now_iso = iso_utc(now_dt)
    rcfg = ar.effective_cfg(cfg)
    report: Dict[str, Any] = {
        "enabled": bool(rcfg.get("enabled", True)),
        "candidates_total": 0,
        "candidates_selected": 0,
        "candidates_uncached": 0,
        "checked": 0,
        "cached_skips": 0,
        "kept": 0,
        "kept_fresh": 0,
        "kept_cached": 0,
        "dropped_fresh": 0,
        "model_used": "",
        "provider_used": "",
        "errors": [],
        "cache_changed": False,
        "decisions": {},
    }
    if not report["enabled"]:
        return report

    block = ar.ensure_cache_block(cache)
    entries = block["entries"]
    # Every unique qualifying candidate is considered so cached verdicts are
    # applied to all of them; the per-run cap below applies to FRESH (uncached)
    # candidates only, so each run reaches new videos instead of re-selecting
    # the same cached 25 forever.
    all_candidates, total = ar.plan_candidates(rejected_items, handle_tiers, max_candidates=None)
    report["candidates_total"] = total

    min_conf = float(rcfg.get("min_confidence", 0.65))
    decisions: Dict[str, Dict[str, Any]] = report["decisions"]
    pending_all: List[Dict[str, Any]] = []
    for item in all_candidates:
        key = ar.verdict_key(item)
        cached = entries.get(key)
        if isinstance(cached, dict) and ("keep" in cached):
            d = ar.decide(cached, min_conf)
            if d is not None:
                d["source"] = "cache"
                decisions[str(item.get("id"))] = d
                report["cached_skips"] += 1
                if d["keep"]:
                    report["kept_cached"] += 1
                continue
        pending_all.append(item)
    max_fresh = max(0, int(rcfg.get("max_candidates_per_run", 25)))
    pending = pending_all[:max_fresh]
    report["candidates_selected"] = len(pending)
    report["candidates_uncached"] = len(pending_all)

    if pending:
        try:
            import ai_router as air
        except ImportError:
            from . import ai_router as air
        rtr = router if router is not None else air.MultiAIRouter(cfg, post_json=_ai_router_post)
        rescue_keys = {"gemini": gemini_key}
        if not rtr.keyed_providers(keys=rescue_keys):
            report["errors"].append(
                "GEMINI_API_KEY is not set; ai_rescue skipped (fail-safe: keyword verdict kept)"
            )
        else:
            prompt = ar.build_prompt(pending)
            res = rtr.generate_json(
                prompt,
                label="AI rescue",
                keys=rescue_keys,
                model_overrides={"gemini": list(rcfg.get("models") or [])},
                error_sink=report["errors"].append,
            )
            report["model_used"] = res.model or ""
            report["provider_used"] = res.provider or ""
            report["checked"] = len(pending)
            if not res.text:
                report["errors"].append(
                    "ai_rescue API failed; keeping original keyword verdict (fail-safe)"
                )
            else:
                verdicts = ar.parse_verdicts(res.text, pending)
                if verdicts is None:
                    report["errors"].append(
                        "ai_rescue returned malformed JSON; keeping original keyword verdict (fail-safe)"
                    )
                else:
                    for idx, item in enumerate(pending, 1):
                        v = verdicts.get(idx)
                        if v is None:
                            continue
                        key = ar.verdict_key(item)
                        entries[key] = {
                            "keep": bool(v.get("keep")),
                            "axis": v.get("axis"),
                            "confidence": v.get("confidence", 0.0),
                            "reason_fa": v.get("reason_fa", ""),
                            "at": now_iso,
                            "handle": ar.extract_handle(item),
                            "item_id": str(item.get("id") or ""),
                        }
                        report["cache_changed"] = True
                        d = ar.decide(entries[key], min_conf)
                        d["source"] = "fresh"
                        decisions[str(item.get("id"))] = d
                        if d["keep"]:
                            report["kept_fresh"] += 1
                        else:
                            report["dropped_fresh"] += 1
                    if report["cache_changed"]:
                        block["updated_at"] = now_iso
                        block["note_fa"] = (
                            "کش تصمیم‌های طبقه‌بند دوم‌فرصت هوش مصنوعی (ai_rescue) با کلید SHA-256 متن؛ "
                            "برای جلوگیری از ارسال دوبارهٔ ویدئوهای ردشده به Gemini."
                        )
                        if ar.prune_entries(entries, int(rcfg.get("cache_max_entries", 3000))):
                            block["pruned_at"] = now_iso
    report["kept"] = report["kept_fresh"] + report["kept_cached"]
    return report


def run(args: argparse.Namespace) -> int:
    started = time.time()
    cfg = load_json(CONFIG_PATH, None)
    if not cfg:
        print(f"[fatal] cannot read config: {CONFIG_PATH}", file=sys.stderr)
        return 2
    sources_x = load_json(SOURCES_X_PATH, {"accounts": []})
    clf = Classifier(cfg)

    timeout = int(cfg.get("request_timeout_seconds", 20))
    max_age_hours = args.max_age_hours if args.max_age_hours is not None else int(cfg.get("max_item_age_hours", 240))
    max_items = int(cfg.get("max_feed_items", 1500))
    max_seen = int(cfg.get("max_seen_ids", 50000))

    prev_feed = load_json(DATA_DIR / "feed.json", {"items": []})
    prev_seen = load_json(DATA_DIR / "seen_ids.json", {"ids": {}})
    # ONLY keep X items from the previous archive — anything else (legacy other-source items) is dropped.
    # Also re-apply the strict mission/off-topic filter so any older junk item is pruned automatically.
    prev_items: Dict[str, Dict[str, Any]] = {}
    for it in prev_feed.get("items", []):
        if not (isinstance(it, dict) and it.get("id") and it.get("source_type") == "x"):
            continue
        if it.get("filter_source") == "ai_rescue":
            # Previously rescued by the free AI second-chance classifier; keep it
            # until the cached / live AI verdict explicitly says otherwise.
            prev_items[it["id"]] = it
            continue
        keep_prev, _prev_reason = mission_filter_decision(dict(it))
        if keep_prev:
            prev_items[it["id"]] = it
    # Remember which previously-published items still need translation (e.g. a
    # run that hit 429 on every free endpoint) so the next run backfills them
    # first, with a bounded per-run retry cap.
    prev_untranslated_ids = {
        it["id"] for it in prev_items.values() if translation_fields_untranslated(it)
    }
    seen_ids: Dict[str, str] = dict(prev_seen.get("ids", {}))
    channel_names_fa: Dict[str, str] = {}

    fetched: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []
    ok_sources: List[str] = []

    # ---- X layer ---- #
    x_token = os.environ.get("X_BEARER_TOKEN", "").strip()
    x_enabled = False
    x_api_ok = False
    x_api_items = 0
    if x_token and cfg.get("x_api"):
        x_enabled = True
        try:
            x_items, x_errs = fetch_x_api(x_token, cfg)
            x_api_items = len(x_items)
            fetched.extend(x_items)
            ok_sources.append("x:api")
            x_api_ok = True
            if x_errs:
                errors.extend({"kind": "x", "source": "api", "error": e[:300]} for e in x_errs)
            print(f"[ok]   x:api -> {len(x_items)} items")
        except Exception as exc:  # noqa: BLE001
            errors.append({"kind": "x", "source": "api", "error": str(exc)[:300]})
            print(f"[warn] x:api -> {exc}", file=sys.stderr)
    x_free_items, x_free_status = fetch_x_free_search(cfg, [])
    fetched.extend(x_free_items)
    print(f"[x]    free search fallback -> {len(x_free_items)} video items ({x_free_status['links_found']} links seen)")

    # ---- X layer (optional, free): twikit with cookies from X_COOKIES_JSON ---- #
    x_twikit_cookies = os.environ.get("X_COOKIES_JSON", "").strip()
    x_twikit_items: List[Dict[str, Any]] = []
    x_twikit_status = "not_configured"
    x_twikit_errors: List[str] = []
    if x_twikit_cookies:
        try:
            try:
                from x_twikit import fetch_x_twikit  # run as script: python3 collector/monitor.py
            except ImportError:
                from .x_twikit import fetch_x_twikit  # imported as package collector.monitor
            x_twikit_items, x_twikit_status, x_twikit_errors = fetch_x_twikit(
                x_twikit_cookies, cfg, make_item=make_item, parse_date=parse_date
            )
            fetched.extend(x_twikit_items)
            if x_twikit_status == "ok":
                ok_sources.append("x:twikit")
            if x_twikit_errors:
                errors.extend({"kind": "x", "source": "twikit", "error": e[:300]} for e in x_twikit_errors)
            print(f"[x]    twikit -> status={x_twikit_status} items={len(x_twikit_items)}")
        except Exception as exc:  # noqa: BLE001
            x_twikit_status = f"error: {type(exc).__name__}: {str(exc)[:140]}"
            errors.append({"kind": "x", "source": "twikit", "error": x_twikit_status[:300]})
            print(f"[warn] x:twikit -> {x_twikit_status}", file=sys.stderr)

    # ---- merge / dedupe / classify ---- #
    now = now_utc()
    cutoff = now - timedelta(hours=max_age_hours)
    new_count = 0
    fresh_valid = 0
    evaluated_count = 0
    keyword_kept_count = 0
    keyword_dropped_count = 0

    # Shared committed cache (translation entries + ai_rescue verdicts).
    cache = load_json(DATA_DIR / "translations_cache.json", {"schema": 1, "entries": {}})
    if not isinstance(cache, dict):
        cache = {"schema": 1, "entries": {}}
    # One shared waterfall router per run: a provider cooled down during
    # ai_rescue is not retried by Tier-1 translation (and vice versa).
    try:
        import ai_router as air
    except ImportError:
        from . import ai_router as air
    ai_router_instance = air.MultiAIRouter(cfg, post_json=_ai_router_post)

    try:
        import ai_rescue as ar
    except ImportError:
        from . import ai_rescue as ar

    rejected_by_id: Dict[str, Dict[str, Any]] = {}
    for raw in fetched:
        if not raw.get("id"):
            continue
        fresh_valid += 1
        is_new_to_seen = raw["id"] not in seen_ids
        if raw["id"] in prev_items:
            first_seen = prev_items[raw["id"]].get("first_seen_at") or seen_ids.get(raw["id"]) or iso_utc(now)
        else:
            first_seen = iso_utc(now)
        enriched = enrich(raw, clf)
        drop = bool(enriched.pop("drop_flag", False))
        enriched["first_seen_at"] = first_seen
        enriched["_is_new"] = bool(raw["id"] not in prev_items)
        evaluated_count += 1
        if drop:
            keyword_dropped_count += 1
            rejected_by_id[raw["id"]] = enriched
        else:
            keyword_kept_count += 1
            prev_items[raw["id"]] = enriched
        if is_new_to_seen:
            seen_ids[raw["id"]] = iso_utc(now)

    # ---- free AI second-chance classifier (ai_rescue) for Priority 1 & 2 Hebrew videos ---- #
    handle_tiers = ar.build_tier_map(sources_x)
    rescue = run_ai_rescue(
        list(rejected_by_id.values()),
        handle_tiers=handle_tiers,
        cache=cache,
        cfg=cfg,
        gemini_key=os.environ.get("GEMINI_API_KEY", "").strip(),
        now=now,
        router=ai_router_instance,
    )
    for rid, item in rejected_by_id.items():
        d = rescue["decisions"].get(str(item.get("id")))
        if d and d.get("keep"):
            axis = d.get("axis") if d.get("axis") in CATEGORY_LABEL_FA else None
            item["filter_source"] = "ai_rescue"
            item["ai_rescue_axis"] = d.get("axis")
            item["ai_rescue_reason_fa"] = d.get("reason_fa") or ""
            item["ai_rescue_confidence"] = d.get("confidence")
            item["ai_rescue_cache_source"] = d.get("source")
            if axis:
                item["category"] = axis
                item["category_label_fa"] = CATEGORY_LABEL_FA.get(axis, axis)
                item["category_label_he"] = CATEGORY_LABEL_HE.get(axis, axis)
            prev_items[item["id"]] = item
        elif d is not None:
            prev_items.pop(item["id"], None)
        else:
            # No verdict (fail-safe): keep an already-rescued item, drop the rest.
            prev = prev_items.get(item["id"])
            if not (isinstance(prev, dict) and prev.get("filter_source") == "ai_rescue"):
                prev_items.pop(item["id"], None)
    ai_rescue_dirty = bool(rescue.get("cache_changed"))
    print(
        f"[ai_rescue] dropped={keyword_dropped_count} t1t2_candidates={rescue['candidates_total']} "
        f"selected={rescue['candidates_selected']} checked={rescue['checked']} "
        f"kept={rescue['kept']} cached_skips={rescue['cached_skips']} "
        f"model={rescue['model_used'] or '-'} errors={len(rescue['errors'])}"
    )

    kept: List[Dict[str, Any]] = []
    for it in prev_items.values():
        if it.get("source_type") != "x":
            continue
        pub_dt = parse_date(it.get("published_at"))
        age_dt = pub_dt or parse_date(it.get("first_seen_at")) or now
        if age_dt >= cutoff:
            if pub_dt:
                it["published_at"] = iso_utc(pub_dt)
            kept.append(it)

    # ---- duplicate / near-duplicate collapsing (X only) ---- #
    # Runs before truncation & translation so reposted clips/quotes do not eat
    # feed slots (max_feed_items) or translation budget; the best representative is kept and
    # its dup_count/note_fa record how many other sources carried the story.
    try:
        from dedup import dedupe_items, apply_dup_note
    except ImportError:
        from .dedup import dedupe_items, apply_dup_note
    kept, dedup_report = dedupe_items(kept)
    print(
        f"[dedup] input={dedup_report['input']} kept={dedup_report['output']} "
        f"removed={dedup_report['removed']} clusters={dedup_report['clusters_merged']} "
        f"cross_platform={dedup_report['cross_platform_clusters']}"
    )

    kept.sort(key=lambda it: (it.get("published_at") or it.get("first_seen_at") or "", it.get("priority_score", 0)), reverse=True)
    kept = kept[:max_items]
    new_count = sum(1 for it in kept if it.pop("_is_new", False))

    # ---- translation (cache-first) ---- #
    tr = Translator(cfg, cache, router=ai_router_instance)
    claim_rules = cfg.get("claim_status_rules_fa", {})
    review_default = claim_rules.get("review_status_fa", "بررسی براساس توضیحات و عنوان ویدئو")

    # items needing translation first: newest + highest priority
    kept_sorted_for_tr = sorted(kept, key=lambda it: (PRIORITY_RANK.get(it.get("priority", "supplemental"), 1), it.get("published_at") or ""), reverse=True)
    for it in kept_sorted_for_tr:
        it["_title_clean"] = prepare_text(it.get("title", ""))
        it["_summary_clean"] = prepare_text(it.get("summary", ""))

    # ---- automatic backfill of previously untranslated items ---- #
    # Cached (valid) entries resolve immediately without a network request; only
    # items whose Persian text is still missing go through the network, capped
    # per run so a 429-heavy runner is not hammered further.
    tcfg_all = cfg.get("translation", {}) if isinstance(cfg.get("translation", {}), dict) else {}
    backfill_cap = max(0, int(tcfg_all.get("backfill_max_items_per_run", 30)))
    backfill_candidates = [it for it in kept_sorted_for_tr if it.get("id") in prev_untranslated_ids]
    backfill_selected_ids: set = set()
    backfill_deferred_ids: set = set()
    backfill_force: set = set()
    backfill_prior_texts: List[str] = []
    backfill_seen: set = set()
    backfill_stats: Dict[str, Any] = {
        "candidates": len(backfill_candidates),
        "cap_this_run": backfill_cap,
        "resolved_from_cache": 0,
        "selected_for_retry": 0,
        "deferred": 0,
        "translated_this_run": 0,
        "remaining_after": 0,
    }
    for it in backfill_candidates:
        fields = [it.get("_title_clean", ""), it.get("_summary_clean", "")]
        needs = [t for t in fields if t and hebrew_char_count(t) > 0 and (not tr.lookup(t) or tr.cached_is_weak(t))]
        if not needs:
            backfill_stats["resolved_from_cache"] += 1
            continue
        if len(backfill_selected_ids) >= backfill_cap:
            backfill_deferred_ids.add(it.get("id"))
            continue
        backfill_selected_ids.add(it.get("id"))
        for t in needs:
            if t not in backfill_seen:
                backfill_seen.add(t)
                backfill_prior_texts.append(t)
            if tr.lookup(t):
                backfill_force.add(t)
    backfill_stats["selected_for_retry"] = len(backfill_selected_ids)
    backfill_stats["deferred"] = len(backfill_deferred_ids)

    missing_texts: List[str] = list(backfill_prior_texts)
    missing_set: set = set(missing_texts)
    for it in kept_sorted_for_tr:
        if it.get("id") in backfill_deferred_ids:
            continue
        for t in (it.get("_title_clean", ""), it.get("_summary_clean", "")):
            if not t or t in missing_set or hebrew_char_count(t) == 0:
                continue
            if not tr.lookup(t) or tr.cached_is_weak(t):
                missing_set.add(t)
                missing_texts.append(t)
                if tr.lookup(t):
                    backfill_force.add(t)

    # Tier 1: AI for paired items (batch)
    if tr.ai_source and missing_texts:
        t1 = cfg.get("translation", {}).get("tier1", {})
        batch_size = int(t1.get("batch_size", 15))
        candidates = [it for it in kept_sorted_for_tr if it.get("id") not in backfill_deferred_ids and not tr.lookup(it.get("_title_clean", ""))][: int(cfg.get("translation", {}).get("max_new_translations_per_run", 260))]
        for start_i in range(0, len(candidates), batch_size):
            chunk = candidates[start_i:start_i + batch_size]
            rows = []
            for j, it in enumerate(chunk):
                rows.append({
                    "id": j,
                    "title": it.get("title", ""),
                    "summary": it.get("summary", ""),
                    "category": CATEGORY_LABEL_FA.get(it.get("category", ""), ""),
                    "source": channel_names_fa.get(it.get("source_name", ""), it.get("source_name", "")),
                })
            res = tr._ai_batch(rows)
            if not res:
                tr._ai_failed = True
                break
            by_id = {}
            for r in res:
                try:
                    by_id[int(r.get("id"))] = r
                except Exception:
                    continue
            for j, it in enumerate(chunk):
                r = by_id.get(j)
                if not r:
                    continue
                tfa = (r.get("title_fa") or "").strip()
                sfa = (r.get("summary_fa") or "").strip()
                note = (r.get("note_fa") or "").strip()
                claim = (r.get("claim_status_fa") or "").strip()
                if tfa:
                    tr.put(it.get("_title_clean", ""), tfa, tr.ai_provider_used or tr.ai_source, note_fa=note, claim_status_fa=claim)
                if sfa:
                    tr.put(it.get("_summary_clean", ""), sfa, tr.ai_provider_used or tr.ai_source)
                tr.ai_used_this_run += 1

    # Tier 2: free endpoints for whatever is still missing
    remaining = [t for t in missing_texts if (t in backfill_force) or not tr.lookup(t)]
    if remaining:
        tr.translate_missing(remaining, force_texts=backfill_force)

    # ---- finalize items ---- #
    out_items: List[Dict[str, Any]] = []
    translation_counts: Dict[str, int] = {}
    untranslated_items_count = 0
    items_with_untranslated_fields = 0
    id_translation_ok: Dict[str, bool] = {}
    for it in kept:
        title_clean = it.pop("_title_clean", None) or prepare_text(it.get("title", ""))
        summary_clean = it.pop("_summary_clean", None) or prepare_text(it.get("summary", ""))
        te = tr.lookup_valid(title_clean)
        se = tr.lookup_valid(summary_clean)
        title_fa = te["fa"] if te else it.get("title", "")
        summary_fa = se["fa"] if se else it.get("summary", "")
        src_used = (te or {}).get("src") or (se or {}).get("src") or "untranslated"
        title_bad = field_requires_translation(it.get("title", "")) and te is None
        summary_bad = field_requires_translation(it.get("summary", "")) and se is None
        if title_bad:
            untranslated_items_count += 1
        if title_bad or summary_bad:
            items_with_untranslated_fields += 1
        id_translation_ok[str(it.get("id"))] = not (title_bad or summary_bad)
        it["title"] = it.get("title", "")
        it["title_fa"] = title_fa
        it["summary"] = it.get("summary", "")
        it["summary_fa"] = summary_fa
        it["translation_source"] = src_used
        # note_fa / claim_status_fa — prefer AI-provided, else honest rule-based
        note_ai = (te or {}).get("note_fa") or (se or {}).get("note_fa")
        claim_ai = (te or {}).get("claim_status_fa") or (se or {}).get("claim_status_fa")
        it["note_fa"] = note_ai.strip() if note_ai else rule_based_note(it)
        apply_dup_note(it)
        it["claim_status_fa"] = claim_ai.strip() if claim_ai else rule_based_claim_status(it, claim_rules)
        it["review_status_fa"] = review_default
        # source_name_fa
        sname = it.get("source_name", "")
        if it.get("source_name_fa") and it["source_name_fa"].startswith("@"):
            pass
        if it.get("channel_id") and it["channel_id"] in channel_names_fa:
            it["source_name_fa"] = channel_names_fa[it["channel_id"]]
        elif sname in channel_names_fa:
            it["source_name_fa"] = channel_names_fa[sname]
        else:
            it["source_name_fa"] = it.get("source_name_fa") or sname
        # timestamps
        dt = parse_date(it.get("published_at"))
        if dt:
            it["published_at"] = iso_utc(dt)
            it["published_at_tehran"] = to_tehran_str(dt)
            it["published_at_jalali_fa"] = to_jalali_fa(dt)
        else:
            it["published_at_tehran"] = None
            it["published_at_jalali_fa"] = None
        it["priority_rank"] = PRIORITY_RANK.get(it.get("priority", "supplemental"), 1)
        it.pop("is_new", None)
        it.pop("_is_new", None)
        translation_counts[src_used] = translation_counts.get(src_used, 0) + 1
        out_items.append(it)

    backfill_stats["translated_this_run"] = sum(1 for i in backfill_selected_ids if id_translation_ok.get(str(i)))
    backfill_stats["remaining_after"] = sum(1 for it in backfill_candidates if not id_translation_ok.get(str(it.get("id"))))

    # ---- editorial layer (free deterministic, Master Prompt §9/§10) ---- #
    editorial_metrics = _apply_editorial_layer(out_items, sources_x, now)

    # prune seen ids
    if len(seen_ids) > max_seen:
        excess = len(seen_ids) - max_seen
        for k in list(seen_ids.keys())[:excess]:
            seen_ids.pop(k, None)

    # ---- stats ---- #
    def count_by(field: str, items: Iterable[Dict[str, Any]]) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for it in items:
            val = str(it.get(field, "unknown"))
            out[val] = out.get(val, 0) + 1
        return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))

    last_24h_cutoff = now - timedelta(hours=24)
    last_24h = [it for it in out_items if (parse_date(it.get("published_at")) or now) >= last_24h_cutoff]

    x_rotation_raw = load_json(DATA_DIR / "x_rotation_state.json", {})
    x_rotation = x_rotation_raw if isinstance(x_rotation_raw, dict) else {}
    # Fallback: stats.json -> x_twikit_rotation is the committed mirror (schema v2).
    if int(x_rotation.get("version", 0) or 0) < 2:
        prev_stats = load_json(DATA_DIR / "stats.json", {})
        prev_rot = prev_stats.get("x_twikit_rotation") if isinstance(prev_stats, dict) else None
        if isinstance(prev_rot, dict) and int(prev_rot.get("version", 0) or 0) >= 2:
            x_rotation = prev_rot
    x_accounts_count = len(sources_x.get("accounts", [])) if isinstance(sources_x, dict) else 0

    x_free_configured = int(x_free_status.get("queries_configured", 0))
    x_free_ok = int(x_free_status.get("queries_ok", 0))
    x_api_configured = 1 if x_enabled else 0
    x_api_ok_count = 1 if x_api_ok else 0
    x_twikit_configured = 1 if x_twikit_cookies else 0
    x_twikit_ok_count = 1 if x_twikit_status == "ok" else 0
    x_sources_configured = x_free_configured + x_api_configured + x_twikit_configured
    x_sources_ok = x_free_ok + x_api_ok_count + x_twikit_ok_count

    # ---- candidate source discovery tracker (new X handles only) ----
    try:
        from candidate_sources import build_candidate_update, dump_candidate_state
    except ImportError:
        from .candidate_sources import build_candidate_update, dump_candidate_state
    cand_update = build_candidate_update(
        out_items, cfg=cfg, sources_x=sources_x, data_dir=DATA_DIR, now=now
    )
    candidate_summary = cand_update["summary"]
    candidate_mirror = cand_update["mirror"]
    candidate_updated_utc = cand_update["updated_utc"]
    print(
        f"[candidates] tracked={candidate_summary['total_tracked']} "
        f"recommended={candidate_summary['recommended_count']} "
        f"(x={candidate_summary['x_recommended_count']}) "
        f"watching={candidate_summary['watching_count']}"
    )

    filter_telemetry = {
        "evaluated_this_run": evaluated_count,
        "keyword_kept": keyword_kept_count,
        "keyword_dropped": keyword_dropped_count,
        "t1_t2_dropped_candidates": rescue["candidates_total"],
        "ai_rescue_checked": rescue["checked"],
        "ai_rescue_kept": rescue["kept"],
        "ai_rescue_cached_skips": rescue["cached_skips"],
        "ai_rescue_model_used": rescue["model_used"] or None,
        "ai_rescue_provider_used": rescue.get("provider_used") or None,
        "ai_rescue_errors": rescue["errors"][:10],
        "ai_rescue_enabled": rescue["enabled"],
        "ai_rescue_candidates_selected": rescue["candidates_selected"],
        "ai_rescue_candidates_uncached": rescue.get("candidates_uncached", 0),
        "ai_rescue_kept_fresh": rescue["kept_fresh"],
        "ai_rescue_kept_cached": rescue["kept_cached"],
        "ai_rescue_dropped_fresh": rescue["dropped_fresh"],
        "note_fa": (
            "تله‌متری فیلتر و بازیابی: evaluated_this_run تعداد آیتم‌های تازه‌بررسی‌شده در این اجرا؛ "
            "keyword_kept / keyword_dropped تصمیم فیلتر کلیدواژه‌ای؛ t1_t2_dropped_candidates ویدئوهای عبری ردشده از حساب‌های اولویت ۱ و ۲؛ "
            "ai_rescue_checked تعداد ارسالی به Gemini در این اجرا (بدون کش)؛ ai_rescue_kept تعداد کل نجات‌یافته (تازه + کش)؛ "
            "ai_rescue_cached_skips تعداد تصمیم‌های بازیابی‌شده از کش (بدون تماس با API)؛ "
            "ai_rescue_kept_fresh / ai_rescue_kept_cached / ai_rescue_dropped_fresh تفکیک نتایج تازه. "
            "در خطای API یا JSON خراب، تصمیم فیلتر کلیدواژه‌ای دست‌نخورده می‌ماند (fail-safe)."
        ),
    }

    stats = {
        "last_run_utc": iso_utc(now),
        "last_run_tehran": to_tehran_str(now),
        "last_run_tehran_fa": to_jalali_fa(now),
        "last_successful_run_utc": iso_utc(now),
        "last_successful_run_tehran": to_tehran_str(now),
        "duration_seconds": round(time.time() - started, 2),
        "mission": "رصد ۲۴/۷ محتوای ویدئویی عبری‌زبان — فقط ایکس (X)",
        "total_items": len(out_items),
        "new_items_this_run": new_count,
        "fetched_items_this_run": fresh_valid,
        "by_source_type": count_by("source_type", out_items),
        "by_category": count_by("category", out_items),
        "by_priority": count_by("priority", out_items),
        "by_translation_source": translation_counts,
        "filter_telemetry": filter_telemetry,
        "editorial_metrics": editorial_metrics,
        "last_24h": {
            "total": len(last_24h),
            "by_priority": count_by("priority", last_24h),
            "by_category": count_by("category", last_24h),
            "by_source_type": count_by("source_type", last_24h),
        },
        "sources": {
            "total_configured": x_sources_configured,
            "ok": x_sources_ok,
            "failed": max(0, x_sources_configured - x_sources_ok),
            "by_kind_ok": {
                "x_free_search": x_free_ok,
                "x_api": x_api_ok_count,
                "x_twikit": x_twikit_ok_count,
            },
            "by_kind_configured": {
                "x_free_search": x_free_configured,
                "x_api": x_api_configured,
                "x_twikit": x_twikit_configured,
            },
            "errors": errors[:40],
        },
        "x_accounts_total": sources_x.get("total", len(sources_x.get("accounts", []))),
        "x_api_enabled": x_enabled,
        "x_api_items": x_api_items,
        "x_twikit_status": x_twikit_status,
        "x_twikit_items": len(x_twikit_items),
        "x_twikit_errors": x_twikit_errors[:10],
        "x_twikit_note_fa": (
            "لایهٔ اختیاری و رایگان twikit فقط وقتی Secret با نام X_COOKIES_JSON تنظیم شده باشد اجرا می‌شود "
            "(کوکی‌های یک حساب فرعی و غیرشخصی ایکس). وضعیت صادقانه در x_twikit_status ثبت می‌شود: "
            "not_configured / ok / error: دلیل. کوکی‌ها ممکن است منقضی شوند و ایکس نرخ‌محدودی اعمال می‌کند. "
            "ترتیب هر اجرا: (۱) همهٔ ۳ دستهٔ اولویت ۱ (۵۷ حساب؛ منهای حساب غیرفعال mossad_career → ۵۶ حساب فعال) همیشه اول و کامل؛ "
            "(۲) ۳ دسته از ۵ دستهٔ اولویت ۲ (۱۰۶ حساب؛ منهای ilanadayan1 → ۱۰۵ حساب فعال) با چرخش قطعی cursor → پوشش کامل در هر ۲ اجرا؛ "
            "(۳) ۴ کوئری موضوعی گستردهٔ عبری. جمعاً ۱۰ کوئری در هر اجرا؛ از ۲۰۲۷-۰۱-۰۲ سقف هر کوئری ۴۰ نتیجه و در صورت وجود cursor صفحهٔ دوم هم (حداکثر ۲ صفحه) دریافت می‌شود. "
            "با رسیدن به ۴۲۹ اجرا متوقف و بقیه به اجرای بعد موکول می‌شود."
        ),
        "x_twikit_rotation": {
            "version": x_rotation.get("version", 2),
            "cursor": x_rotation.get("tier2_cursor", x_rotation.get("cursor", 0)),
            "tier2_cursor": x_rotation.get("tier2_cursor", x_rotation.get("cursor", 0)),
            "batch_count": x_rotation.get("tier2_batch_count", x_rotation.get("batch_count", 0)),
            "tier2_batch_count": x_rotation.get("tier2_batch_count", x_rotation.get("batch_count", 0)),
            "tier1_batch_count": x_rotation.get("tier1_batch_count", 0),
            "batches_per_run": x_rotation.get("tier2_batches_per_run", x_rotation.get("batches_per_run", 0)),
            "tier2_batches_per_run": x_rotation.get("tier2_batches_per_run", x_rotation.get("batches_per_run", 0)),
            "sequence": x_rotation.get("sequence", 0),
            "runs": x_rotation.get("runs", 0),
            "queries_per_run": x_rotation.get("queries_per_run", 0),
            "max_results_per_query": x_rotation.get("max_results_per_query"),
            "pagination_pages": x_rotation.get("pagination_pages"),
            "handles_total": x_rotation.get("handles_total", x_accounts_count),
            "tier1_handles_total": x_rotation.get("tier1_handles_total", 0),
            "tier2_handles_total": x_rotation.get("tier2_handles_total", 0),
            "last_selected_ids": x_rotation.get("last_selected_ids", []),
            "last_completed_ids": x_rotation.get("last_completed_ids", []),
            "last_tier1_ids": x_rotation.get("last_tier1_ids", []),
            "last_tier2_selected_ids": x_rotation.get("last_tier2_selected_ids", []),
            "last_tier2_completed_ids": x_rotation.get("last_tier2_completed_ids", []),
            "last_broad_ids": x_rotation.get("last_broad_ids", []),
            "last_rate_limited": bool(x_rotation.get("last_rate_limited", False)),
            "last_run_utc": x_rotation.get("last_run_utc"),
            "note_fa": (
                "دو سطحی: اولویت ۱ همیشه اول و کامل در هر اجرا (۳ دستهٔ from_t1)؛ اولویت ۲ دوم با چرخش cursor "
                "(۳ دسته از ۵ دستهٔ from_t2 در هر اجرا → پوشش کامل در ۲ اجرا)؛ سپس ۴ کوئری موضوعی گسترده. "
                "cursor فقط به اندازهٔ دسته‌های اولویت ۲ که واقعاً مصرف شده‌اند جلو می‌رود و با ۴۲۹ متوقف می‌شود."
            ),
        },
        "x_free_search": x_free_status,
        "x_free_search_note_fa": (
            "لایهٔ رایگان کشف ایکس بدون توکن: تلاش صادقانه با DuckDuckGo HTML و Bing RSS. "
            "در صورت مسدودشدن یا نمایهٔ ناقص، نتیجه در همین بخش ثبت می‌شود و هیچ ادعایی دربارهٔ پوشش کامل ایکس نمی‌شود."
        ),
        "translation": {
            "tier1_configured": bool(tr.ai_source),
            "tier1_provider": tr.ai_source,
            "tier1_provider_used": tr.ai_provider_used or None,
            "tier1_model_used": tr.ai_model_used,
            "tier2_free_fallback": "translate.googleapis.com gtx (batch) + clients5.google.com + translate.google.com dict-chrome-ex + MyMemory (exponential backoff + jitter, provider rotation, cooldown)",
            "tier2_endpoints": list(tr._providers),
            "providers_used_this_run": dict(tr.provider_used_this_run),
            "http_requests_this_run": tr.http_calls_this_run,
            "cache_entries": len(tr.cache),
            "translated_this_run": tr.new_count,
            "ai_items_this_run": tr.ai_used_this_run,
            "free_calls_this_run": tr.free_used_this_run,
            "failed_this_run": tr.failed_this_run,
            "by_source_in_feed": translation_counts,
            "untranslated_items": untranslated_items_count,
            "items_with_untranslated_fields": items_with_untranslated_fields,
            "backfill": backfill_stats,
            "errors": tr.last_errors[:10],
        },
        "ai_router": ai_router_instance.telemetry(),
        "honesty_notes_fa": [
            "این پروژه فقط ایکس (X) را رصد می‌کند؛ هیچ RSS خبری، Google News یا تلگرامی وجود ندارد.",
            f"بدون X_BEARER_TOKEN، جمع‌آوری مستقیم از X API انجام نمی‌شود و لایهٔ رایگان موتور جست‌وجو تأخیر/پوشش ناقص دارد و ممکن است مسدود شود؛ همهٔ {x_accounts_count} حساب واقعی ایکس برای باز کردن دستی و جست‌وجوی ویدئو در اپ موجودند.",
            "بررسی محتوای داخل ویدئو انجام نمی‌شود؛ خلاصه و ترجمه بر اساس عنوان و توضیحات است (وضعیت بررسی: «بررسی براساس توضیحات و عنوان ویدئو»).",
            "ترجمهٔ پیش‌فرض با سرویس رایگان Google Translate است؛ برای ترجمه و خلاصهٔ خبری سطح هوش مصنوعی، یکی از کلیدهای رایگان GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY / SAMBANOVA_API_KEY را در GitHub Secrets بگذارید. زنجیرهٔ چندموتورهٔ ai_router خودکار از هر موتوری که سهمیه‌اش تمام یا خطادار شد به موتور رایگان بعدی (و در پایان Pollinations بدون کلید) می‌رود؛ همه بدون کارت بانکی و مستقل از اعتبار اپ هستند.",
            "لایهٔ twikit اختیاری است و فقط با X_COOKIES_JSON (کوکی‌های حساب فرعی ایکس) فعال می‌شود؛ بدون آن وضعیت x_twikit_status برابر not_configured است و هیچ ادعایی دربارهٔ پوشش ایکس نمی‌شود.",
        ],
        "seen_ids_total": len(seen_ids),
        "dedup": {
            "input_items": dedup_report["input"],
            "output_items": dedup_report["output"],
            "removed_this_run": dedup_report["removed"],
            "clusters_merged": dedup_report["clusters_merged"],
            "cross_platform_clusters": dedup_report["cross_platform_clusters"],
            "removed_by_source_type": dedup_report["removed_by_source_type"],
            "note_fa": (
                "حذف تکراری‌ها و هم‌پوشان‌های ایکس: عنوان نرمال‌شدهٔ یکسان، یا هم‌پوشانی توکنی "
                "بالا (Jaccard/containment) در بازهٔ ۷۲ ساعت؛ برنده بر اساس اولویت، اعتبار منبع، "
                "محتوای غنی‌تر و زمان انتشار زودتر انتخاب می‌شود و تعداد منابع دیگر در dup_count ثبت می‌شود. "
                "شناسه‌های seen_ids هرگز حذف نمی‌شوند تا آیتم‌های تکراری دوباره برنگردند."
            ),
        },
        "candidate_sources_summary": candidate_summary,
        "candidate_sources_mirror": candidate_mirror,
        "candidate_sources_updated_utc": candidate_updated_utc,
    }

    feed = {
        "generated_at": iso_utc(now),
        "generated_at_tehran": to_tehran_str(now),
        "generated_at_jalali_fa": to_jalali_fa(now),
        "timezone": "Asia/Tehran",
        "mission": "رصد ۲۴/۷ محتوای ویدئویی عبری‌زبان — فقط ایکس (X)",
        "total_items": len(out_items),
        "new_items_this_run": new_count,
        "editorial_version": editorial_metrics.get("editorial_version"),
        "categories": {cid: {"label_fa": CATEGORY_LABEL_FA.get(cid, cid), "label_he": CATEGORY_LABEL_HE.get(cid, cid)} for cid in cfg.get("categories", {})},
        "items": out_items,
    }

    if args.dry_run:
        print("\n=== DRY RUN (nothing written) ===")
        print(json.dumps({k: stats[k] for k in ("total_items", "new_items_this_run", "by_source_type", "by_priority", "by_category", "by_translation_source", "sources")}, ensure_ascii=False, indent=1)[:3500])
        for it in out_items[:10]:
            print(f"- [{it['priority']}] [{it['category']}] {it['source_type']} | {it['source_name_fa']} | {it.get('published_at_tehran')}")
            print(f"    HE: {it['title'][:90]}")
            print(f"    FA: {it.get('title_fa','')[:120]}  ({it.get('translation_source')})")
        return 0

    dump_json(DATA_DIR / "feed.json", feed)
    dump_json(DATA_DIR / "stats.json", stats)
    dump_json(DATA_DIR / "editorial_metrics.json", editorial_metrics)
    dump_candidate_state(cand_update["state"], DATA_DIR / "candidate_sources.json")
    dump_json(DATA_DIR / "seen_ids.json", {"updated_at": iso_utc(now), "ids": seen_ids})
    if tr.dirty:
        cache["schema"] = 1
        cache["updated_at"] = iso_utc(now)
        cache["note_fa"] = "کش ترجمهٔ عبری→فارسی با کلید SHA-256 متن نرمال‌شده؛ برای جلوگیری از تکرار درخواست به سرویس‌های ترجمه."
        dump_json(DATA_DIR / "translations_cache.json", cache)

    print(
        f"\n[done] total={len(out_items)} new={new_count} fetched={fresh_valid} "
        f"sources_ok={x_sources_ok}/{x_sources_configured} failed={len(errors)} "
        f"translated_new={tr.new_count} failed_tr={tr.failed_this_run} duration={stats['duration_seconds']}s"
    )
    print(f"[done] feed -> {DATA_DIR / 'feed.json'}")
    return 0


def run_backfill_only(args: argparse.Namespace) -> int:
    """Translate previously-untranslated items in data/feed.json without fetching new items.

    Uses the same Translator hardening and the same bounded per-run backfill cap as a live run.
    """
    cfg = load_json(CONFIG_PATH, None)
    if not cfg:
        print(f"[fatal] cannot read config: {CONFIG_PATH}", file=sys.stderr)
        return 2
    feed_path = DATA_DIR / "feed.json"
    feed = load_json(feed_path, None)
    if not isinstance(feed, dict) or not isinstance(feed.get("items"), list):
        print(f"[fatal] feed not found or invalid: {feed_path}", file=sys.stderr)
        return 2
    stats = load_json(DATA_DIR / "stats.json", {})
    if not isinstance(stats, dict):
        stats = {}
    cache = load_json(DATA_DIR / "translations_cache.json", {"schema": 1, "entries": {}})
    if not isinstance(cache, dict):
        cache = {"schema": 1, "entries": {}}
    tr = Translator(cfg, cache)
    tcfg_all = cfg.get("translation", {}) if isinstance(cfg.get("translation", {}), dict) else {}
    cap = max(0, int(tcfg_all.get("backfill_max_items_per_run", 30)))
    now = now_utc()
    items = [it for it in feed["items"] if isinstance(it, dict)]
    candidates = [it for it in items if translation_fields_untranslated(it)]
    candidates_sorted = sorted(
        candidates,
        key=lambda it: (PRIORITY_RANK.get(it.get("priority", "supplemental"), 1), it.get("published_at") or ""),
        reverse=True,
    )
    candidate_ids = {str(it.get("id")) for it in candidates_sorted}
    selected_ids: set = set()
    force: set = set()
    queue: List[str] = []
    seen: set = set()
    clean_by_id: Dict[str, Tuple[str, str]] = {}
    resolved_from_cache = 0
    deferred = 0
    for it in candidates_sorted:
        sid = str(it.get("id"))
        tc = prepare_text(it.get("title", ""))
        sc = prepare_text(it.get("summary", ""))
        clean_by_id[sid] = (tc, sc)
        needs = [t for t in (tc, sc) if t and hebrew_char_count(t) > 0 and (not tr.lookup(t) or tr.cached_is_weak(t))]
        if not needs:
            resolved_from_cache += 1
            continue
        if len(selected_ids) >= cap:
            deferred += 1
            continue
        selected_ids.add(sid)
        for t in needs:
            if t not in seen:
                seen.add(t)
                queue.append(t)
            if tr.lookup(t):
                force.add(t)
    if queue:
        tr.translate_missing(queue, force_texts=force)

    translation_counts: Dict[str, int] = {}
    untranslated_items_count = 0
    items_with_untranslated_fields = 0
    ok_by_id: Dict[str, bool] = {}
    for it in items:
        sid = str(it.get("id"))
        if sid in candidate_ids:
            tc, sc = clean_by_id.get(sid, (prepare_text(it.get("title", "")), prepare_text(it.get("summary", ""))))
            te = tr.lookup_valid(tc)
            se = tr.lookup_valid(sc)
            it["title_fa"] = te["fa"] if te else it.get("title", "")
            it["summary_fa"] = se["fa"] if se else it.get("summary", "")
            it["translation_source"] = (te or {}).get("src") or (se or {}).get("src") or "untranslated"
        title_bad = field_requires_translation(it.get("title", "")) and not translation_output_ok(prepare_text(it.get("title", "")), it.get("title_fa", ""))
        summary_bad = field_requires_translation(it.get("summary", "")) and not translation_output_ok(prepare_text(it.get("summary", "")), it.get("summary_fa", ""))
        if title_bad:
            untranslated_items_count += 1
        if title_bad or summary_bad:
            items_with_untranslated_fields += 1
        ok_by_id[sid] = not (title_bad or summary_bad)
        src = str(it.get("translation_source") or "untranslated")
        translation_counts[src] = translation_counts.get(src, 0) + 1

    backfill_stats = {
        "candidates": len(candidates_sorted),
        "cap_this_run": cap,
        "resolved_from_cache": resolved_from_cache,
        "selected_for_retry": len(selected_ids),
        "deferred": deferred,
        "translated_this_run": sum(1 for sid in selected_ids if ok_by_id.get(sid)),
        "remaining_after": sum(1 for it in candidates_sorted if not ok_by_id.get(str(it.get("id")))),
    }

    feed["total_items"] = len(items)
    dump_json(feed_path, feed)
    stats["total_items"] = len(items)
    stats["by_translation_source"] = translation_counts
    tstat = stats.get("translation") if isinstance(stats.get("translation"), dict) else {}
    tstat.update({
        "tier1_configured": bool(tr.ai_source),
        "tier1_provider": tr.ai_source,
        "tier1_provider_used": tr.ai_provider_used or None,
        "tier1_model_used": tr.ai_model_used,
        "tier2_free_fallback": "translate.googleapis.com gtx (batch) + clients5.google.com + translate.google.com dict-chrome-ex + MyMemory (exponential backoff + jitter, provider rotation, cooldown)",
        "tier2_endpoints": list(tr._providers),
        "providers_used_this_run": dict(tr.provider_used_this_run),
        "http_requests_this_run": tr.http_calls_this_run,
        "cache_entries": len(tr.cache),
        "translated_this_run": tr.new_count,
        "failed_this_run": tr.failed_this_run,
        "free_calls_this_run": tr.free_used_this_run,
        "by_source_in_feed": translation_counts,
        "untranslated_items": untranslated_items_count,
        "items_with_untranslated_fields": items_with_untranslated_fields,
        "backfill": backfill_stats,
        "errors": tr.last_errors[:10],
        "backfill_only_at_utc": iso_utc(now),
    })
    stats["translation"] = tstat
    stats["ai_router"] = tr.router.telemetry()
    dump_json(DATA_DIR / "stats.json", stats)
    # keep the standalone editorial metrics mirror in sync with the live run's stats
    if isinstance(stats.get("editorial_metrics"), dict):
        dump_json(DATA_DIR / "editorial_metrics.json", stats["editorial_metrics"])
    if tr.dirty or ai_rescue_dirty:
        cache["schema"] = 1
        cache["updated_at"] = iso_utc(now)
        cache["note_fa"] = "کش ترجمهٔ عبری‌فارسی با کلید SHA-256 متن نرمال‌شده؛ برای جلوگیری از تکرار درخواست به سرویس‌های ترجمه."
        dump_json(DATA_DIR / "translations_cache.json", cache)
    print(
        f"[backfill] candidates={backfill_stats['candidates']} selected={backfill_stats['selected_for_retry']} "
        f"resolved_from_cache={resolved_from_cache} deferred={deferred} translated={backfill_stats['translated_this_run']} "
        f"remaining={backfill_stats['remaining_after']} failed={tr.failed_this_run} requests={tr.http_calls_this_run}"
    )
    print(f"[backfill] untranslated_items={untranslated_items_count} items_with_untranslated_fields={items_with_untranslated_fields}")
    return 0


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Hebrew OSINT Monitor collector (X only)")
    p.add_argument("--dry-run", action="store_true", help="fetch and print summary without writing data files")
    p.add_argument("--max-age-hours", type=int, default=None, help="override max item age in hours")
    p.add_argument("--backfill-only", action="store_true", help="only translate previously-untranslated items in data/feed.json (no fetch)")
    return p.parse_args(argv)


if __name__ == "__main__":
    try:
        _args = parse_args()
        sys.exit(run_backfill_only(_args) if _args.backfill_only else run(_args))
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)
