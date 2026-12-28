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
import base64
import json
import re
import threading
import time
import types
from datetime import datetime, timezone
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


# ---------------------------------------------------------------------------
# twikit compatibility shim (2026-12-28)
# ---------------------------------------------------------------------------
# `pip install twikit` currently resolves to twikit 2.3.3 (the last upstream
# PyPI release).  Its ClientTransaction (twikit/x_client_transaction/
# transaction.py) breaks against X's current front-end for two reasons:
#
#   1. 2026-03-18: X split the webpack chunk metadata into two maps, so the old
#      inline regex  'ondemand.s': 'hash'  no longer matches.  X now emits
#      `,20113:"ondemand.s"` in one map and `,20113:"2c5bb94"` in a separate
#      hash map (upstream d60/twikit issues #408 / #409; unmerged PRs #411 /
#      #416; iSarabjitDhiman/XClientTransaction commit 2ff8438).
#      -> get_indices() raises "Couldn't get KEY_BYTE indices" on the first
#      query; because upstream sets `home_page_response` BEFORE get_indices(),
#      every later query then dies with AttributeError: 'ClientTransaction'
#      object has no attribute 'key'.
#   2. Late 2026: x.com serves the new Vite "x-web" shell, whose HTML does not
#      reference `ondemand.s` at all.  It still carries the classic
#      `twitter-site-verification` meta and four `loading-x-anim-N` SVG frames,
#      so the classic animation-key path can still be exercised with
#      deterministic fallback indices.  That yields a well-formed
#      X-Client-Transaction-Id (best effort: only X can confirm whether it
#      accepts a fallback-index id).
#
# The shim patches twikit's ClientTransaction class in memory right before the
# Client is created (no workflow / dependency change needed) and never raises
# the confusing AttributeError cascade again.

_ON_DEMAND_INLINE_RE = re.compile(r"""['"]ondemand\.s['"]\s*:\s*['"]([\w.-]+)['"]""")
_ON_DEMAND_CHUNK_ID_RE = re.compile(r"""[,\s](\d{1,7})\s*:\s*['"]ondemand\.s['"]""")
_ON_DEMAND_HASH_FMT = r"""[,\s]{}\s*:\s*['"]([0-9a-fA-F]{{4,}})['"]"""
_INDICES_LEGACY_RE = re.compile(r"""\((\w{1,2})\[(\d{1,2})\],\s*16\)""")
_INDICES_SPLIT_RE = re.compile(r"""\[(\d{1,2})\],\s*16""")
_ANIM_FRAME_ID_RE = re.compile(r"""^loading-x-anim-(\d+)$""")

# Query id of x.com's current search operation, read from x-web's own Relay
# artifact (assets/c48f167b8176c.js): name=SearchByRawQuery.
_SEARCH_BY_RAW_QUERY_URL = (
    "https://x.com/i/api/graphql/wpr2r_G_rNu2D8tj6_LEnA/SearchByRawQuery"
)
# Relay-provided variables of that artifact (params.providedVariables).  X's
# GraphQL schema requires them to be present in `variables`; without them the
# API answers 422 GRAPHQL_VALIDATION_FAILED "must be defined".
_SEARCH_RAW_QUERY_RELAY_VARS = (
    "__relay_internal__pv__xclientsfeaturesappviewerisloggedinrelayprovider",
    "__relay_internal__pv__xclientsfeaturestweetcomponentssupplementaryframeenabledrelayprovider",
    "__relay_internal__pv__replydownvoteenabledrelayprovider",
    "__relay_internal__pv__xclientsfeaturestweetcomponentspostctapostctafetchenabledrelayprovider",
    "__relay_internal__pv__xclientsfeaturestweetcomponentsgrokanalyzepostrelayprovider",
    "__relay_internal__pv__xclientsfeaturestranslationgroktranslatedpostenabledrelayprovider",
    "__relay_internal__pv__xclientsfeaturestranslationnoteautotranslationenabledrelayprovider",
    "__relay_internal__pv__brandpartnerlabelenabledrelayprovider",
    "__relay_internal__pv__brandpartnerreviewenabledrelayprovider",
    "__relay_internal__pv__xclientsfeaturestweetcomponentsmediavideochaptersfetchenabledrelayprovider",
    "__relay_internal__pv__brandpartnertaggingenabledrelayprovider",
    "__relay_internal__pv__composerv2enabledrelayprovider",
    "__relay_internal__pv__xclientsfeaturestweetliveeventpostcontextliveeventpostcontextenabledrelayprovider",
    "__relay_internal__pv__xclientsfeaturestweetsportspostcontextenabledrelayprovider",
    "__relay_internal__pv__timelineuserbioautotranslationrelayprovider",
)


def _homepage_diag(body: str) -> str:
    """Short, secret-free description of what x.com's HTML looked like."""
    try:
        anim = len(re.findall(r"id=['\"]loading-x-anim-\d+['\"]", body or ""))
        return (
            f"html_len={len(body or '')}, "
            f"site_verification={'twitter-site-verification' in (body or '')}, "
            f"anim_frames={anim}, "
            f"x_web={'/x-web/' in (body or '')}"
        )
    except Exception:  # noqa: BLE001
        return "html=<uninspectable>"


def _anim_frames(response: Any) -> List[Any]:
    """Return exactly the loading-x-anim-0..3 SVG frames (x-web adds 2 extra
    elements sharing the prefix: loading-x-anim-css and loading-x-anim-svgs)."""
    frames = [
        f for f in response.select("[id^='loading-x-anim-']")
        if _ANIM_FRAME_ID_RE.match(f.get("id") or "")
    ]
    if not frames:
        frames = response.select("[id^='loading-x-anim']")
    return frames


def _fallback_indices(response: Any) -> Optional[Tuple[int, List[int]]]:
    """Driven when x.com has no ondemand.s chunk (new x-web shell).

    The classic algorithm needs a row index and a few key-byte indices that
    used to live in ondemand.s.<hash>a.js.  Without that bundle we derive
    deterministic in-range indices from the page's own key bytes; the rest of
    the animation-key computation (site-verification key + 4 SVG frames) is
    unchanged.
    """
    try:
        el = response.select_one("[name='twitter-site-verification']")
        if not el:
            return None
        key = el.get("content") or ""
        kb = list(base64.b64decode(bytes(key, "utf-8")))
        if not kb or len(kb) < 16:
            return None
        if not _anim_frames(response):
            return None
        n = len(kb)
        row_index = kb[0] % n
        indices = sorted({kb[1] % n, kb[2] % n, kb[3] % n})
        return row_index, indices
    except Exception:  # noqa: BLE001
        return None


def _install_twikit_compat() -> None:
    """Monkey-patch twikit's ClientTransaction before any Client is created."""
    try:
        from twikit.x_client_transaction import transaction as tx_mod
        from twikit.x_client_transaction.utils import handle_x_migration
    except Exception:  # noqa: BLE001
        return

    CTS = tx_mod.ClientTransaction
    if getattr(CTS, "_x_twikit_compat_patched", False):
        return

    async def _get_indices(self, home_page_response, session, headers):
        response = self.validate_response(home_page_response) or self.home_page_response
        body = str(response)
        file_hash: Optional[str] = None
        how: Optional[str] = None

        # Legacy inline layout: 'ondemand.s': '<hash>'
        m = _ON_DEMAND_INLINE_RE.search(body)
        if m:
            file_hash, how = m.group(1), "inline"

        # 2026-03-18 split layout: ,<chunk_id>:"ondemand.s" + ,<chunk_id>:"<hash>"
        if not file_hash:
            cm = _ON_DEMAND_CHUNK_ID_RE.search(body)
            if cm:
                chunk_id = cm.group(1)
                hm = re.search(_ON_DEMAND_HASH_FMT.format(chunk_id), body)
                if hm:
                    file_hash, how = hm.group(1), f"chunkmap:{chunk_id}"

        key_byte_indices: List[str] = []
        if file_hash:
            url = (
                "https://abs.twimg.com/responsive-web/client-web/"
                f"ondemand.s.{file_hash}a.js"
            )
            try:
                r = await session.request(method="GET", url=url, headers=headers)
                js = str(getattr(r, "text", "") or "")
            except Exception:  # noqa: BLE001
                js = ""
            # Legacy JS shape:  (e[12], 16)
            found = [x.group(2) for x in _INDICES_LEGACY_RE.finditer(js)]
            # Newer JS shape:   [12], 16
            if not found:
                found = [x.group(1) for x in _INDICES_SPLIT_RE.finditer(js)]
            key_byte_indices = found

        if key_byte_indices:
            nums = list(map(int, key_byte_indices))
            return nums[0], nums[1:]

        # Fallback for the new x-web shell (no ondemand.s reference at all).
        fb = _fallback_indices(response)
        if fb is not None:
            return fb

        raise Exception(
            f"Couldn't get KEY_BYTE indices "
            f"[{(how or 'no ondemand.s chunk found')}; {_homepage_diag(body)}]"
        )

    async def _init(self, session, headers):
        # Reset every field first: a failed init must not leave a half-built
        # transaction that only produces AttributeError('key') afterwards.
        self.home_page_response = None
        self.key = None
        self.key_bytes = None
        self.animation_key = None

        home_page_response = await handle_x_migration(session, headers)
        self.home_page_response = self.validate_response(home_page_response)
        try:
            self.DEFAULT_ROW_INDEX, self.DEFAULT_KEY_BYTES_INDICES = await self.get_indices(
                self.home_page_response, session, headers
            )
            self.key = self.get_key(response=self.home_page_response)
            self.key_bytes = self.get_key_bytes(key=self.key)
            self.animation_key = self.get_animation_key(
                key_bytes=self.key_bytes, response=self.home_page_response
            )
        except Exception:
            self.home_page_response = None
            self.key = None
            self.key_bytes = None
            self.animation_key = None
            raise

    def _get_frames(self, response=None):
        response = self.validate_response(response) or self.home_page_response
        return _anim_frames(response)

    CTS.get_indices = _get_indices
    CTS.init = _init
    CTS.get_frames = _get_frames
    CTS._x_twikit_compat_patched = True

    # Also refresh the module-level regex objects for anything reading them.
    try:
        tx_mod.ON_DEMAND_FILE_REGEX = _ON_DEMAND_CHUNK_ID_RE
    except Exception:  # noqa: BLE001
        pass


async def _search_by_raw_query(client: Any, query: str, count: int) -> Tuple[List[Any], str]:
    """Fallback for twikit 2.3.3's stale SearchTimeline operation.

    x.com (2026) serves search through the Relay operation `SearchByRawQuery`
    (query id below was read from x-web's own bundle:
    assets/c48f167b8176c.js -> params.id).  twikit 2.3.3 still calls the 2025
    `SearchTimeline` id and gets HTTP 404 NotFound.  We call the current
    operation with twikit's authenticated session and reuse twikit's own
    timeline-entry parser.

    Returns (tweets, sanitized diagnostic string for empty results).
    """
    from twikit.constants import FEATURES
    from twikit.tweet import tweet_from_data
    from twikit.utils import find_dict

    variables = {
        "rawQuery": query,
        "count": count,
        "querySource": "typed_query",
        "product": "Latest",
        "withMediaGridTweet": False,
    }
    for name in _SEARCH_RAW_QUERY_RELAY_VARS:
        variables[name] = name.endswith("appviewerisloggedinrelayprovider")
    response, _ = await client.gql.gql_get(_SEARCH_BY_RAW_QUERY_URL, variables, FEATURES)
    if not isinstance(response, dict):
        return [], f"response_type={type(response).__name__} len={len(str(response))}"

    raw_diag = _raw_query_diag(response)
    instructions = find_dict(response, "instructions", find_one=True)
    if not instructions:
        return [], raw_diag + " no_instructions"

    # 2026 timeline entries no longer carry `entryId`-prefixed ids (X renamed
    # them to snake_case and the entry content shape changed).  Instead of
    # matching entry ids, walk the whole instruction tree and parse every
    # tweet_results.result object with twikit's own parser.
    nodes: List[Any] = []
    _extract_tweet_nodes(response, nodes)
    out: List[Any] = []
    seen_ids = set()
    parse_errors = 0
    first_err = ""
    for node in nodes:
        tw = None
        try:
            tw = _parse_tweet_node(node)
        except Exception as exc:  # noqa: BLE001
            parse_errors += 1
            if not first_err:
                first_err = f"{type(exc).__name__}: {_short(exc, 90)}"
        if tw is None:
            # fallback to twikit's own parser (older payload shapes)
            try:
                tw = tweet_from_data(client, node)
            except Exception:  # noqa: BLE001
                tw = None
        if tw is not None:
            tid = str(getattr(tw, "id", "") or "")
            if tid and tid not in seen_ids:
                seen_ids.add(tid)
                out.append(tw)
    diag = raw_diag + (f" nodes={len(nodes)} parse_errors={parse_errors} first_err=[{first_err}]" if not out else "")
    if not out and nodes:
        diag += _node_diag(nodes)
    return out, (diag if not out else "")


def _parse_tweet_node(node: Any) -> Optional[Any]:
    """Parse X's 2026 `tweet_results.result` payload into a twikit-compatible shim.

    2026 payload layout (SearchByRawQuery):
      {rest_id, id: base64('Tweet:<rest_id>'), details: {full_text, created_at_ms},
       legacy: {lang, conversation_id_str, entities: {media: [...]}},
       media_entities2: [{type: 'video'|'photo', media_url_https, video_info}],
       core: {user_results: {result: {core: {screen_name, name}}}}}
    The shim exposes id / text / created_at / lang / user / _legacy exactly as
    twikit's Tweet does, so the rest of this collector works unchanged.
    """
    if not isinstance(node, dict):
        return None
    r = node.get("result") if isinstance(node.get("result"), dict) else node
    if isinstance(r.get("tweet"), dict):  # TweetWithVisibilityResults wrapper
        r = r["tweet"]
    if not isinstance(r, dict):
        return None

    rid = str(r.get("rest_id") or "")
    if not rid and isinstance(r.get("id"), str):
        try:
            dec = base64.b64decode(r["id"] + "==").decode("utf-8", "ignore")
            if dec.startswith("Tweet:"):
                rid = dec.split(":", 1)[1]
        except Exception:  # noqa: BLE001
            rid = ""
    if not rid:
        return None

    details = r.get("details") if isinstance(r.get("details"), dict) else {}
    legacy = r.get("legacy") if isinstance(r.get("legacy"), dict) else {}

    text = details.get("full_text") or legacy.get("full_text") or legacy.get("text") or ""
    if not text and isinstance(r.get("note_tweet"), dict):
        ntr = r["note_tweet"].get("note_tweet_results") or {}
        if isinstance(ntr, dict):
            res = ntr.get("result") if isinstance(ntr.get("result"), dict) else {}
            ntext = res.get("text") if isinstance(res, dict) else None
            if isinstance(ntext, str):
                text = ntext

    created_at = None
    ms = details.get("created_at_ms")
    if ms is not None:
        try:
            created_at = datetime.fromtimestamp(float(ms) / 1000.0, tz=timezone.utc).isoformat()
        except Exception:  # noqa: BLE001
            created_at = None
    if not created_at:
        created_at = legacy.get("created_at") or r.get("created_at")

    lang = legacy.get("lang") or r.get("lang") or ""

    user = None
    core = r.get("core") if isinstance(r.get("core"), dict) else {}
    ur: Any = {}
    if isinstance(core.get("user_results"), dict):
        ur = core["user_results"].get("result") or {}
    if isinstance(ur, dict):
        ucore = ur.get("core") if isinstance(ur.get("core"), dict) else {}
        ulg = ur.get("legacy") if isinstance(ur.get("legacy"), dict) else {}
        screen = ucore.get("screen_name") or ulg.get("screen_name") or ""
        name = ucore.get("name") or ulg.get("name") or ""
        if screen or name:
            user = types.SimpleNamespace(screen_name=str(screen), name=str(name))

    media_items: List[Dict[str, Any]] = []
    m2 = r.get("media_entities2")
    if isinstance(m2, list):
        media_items = [m for m in m2 if isinstance(m, dict)]
    if not media_items and isinstance(legacy.get("entities"), dict):
        em = legacy["entities"].get("media")
        if isinstance(em, list):
            media_items = [m for m in em if isinstance(m, dict)]

    legacy_shim = {"entities": {"media": media_items}, "lang": lang, "full_text": text}
    return types.SimpleNamespace(
        id=str(rid),
        text=str(text),
        created_at=created_at,
        lang=lang,
        user=user,
        _legacy=legacy_shim,
        media=[],
    )


def _node_diag(nodes: List[Any]) -> str:
    """Compact summary of the first tweet node (keys only, no content)."""
    try:
        r0 = nodes[0].get("result") if isinstance(nodes[0], dict) else None
        if not isinstance(r0, dict):
            return ""
        lg = r0.get("legacy") if isinstance(r0.get("legacy"), dict) else {}
        core = r0.get("core") if isinstance(r0.get("core"), dict) else {}
        ur = {}
        if isinstance(core.get("user_results"), dict):
            ur = core["user_results"].get("result") or {}
        ur = ur if isinstance(ur, dict) else {}
        ulg = ur.get("legacy") if isinstance(ur.get("legacy"), dict) else {}
        ucore = ur.get("core") if isinstance(ur.get("core"), dict) else {}
        details = r0.get("details") if isinstance(r0.get("details"), dict) else {}
        m2 = r0.get("media_entities2") if isinstance(r0.get("media_entities2"), list) else []
        m2keys = list(m2[0].keys()) if m2 and isinstance(m2[0], dict) else []
        ents = lg.get("entities") if isinstance(lg.get("entities"), dict) else {}
        emedia = ents.get("media") if isinstance(ents.get("media"), list) else []
        emkeys = list(emedia[0].keys()) if emedia and isinstance(emedia[0], dict) else []
        nt = r0.get("note_tweet") if isinstance(r0.get("note_tweet"), dict) else {}
        return (
            f" node0: id={str(r0.get('id'))[:25]} legacy_keys={list(lg.keys())[:18]} "
            f"core_keys={list(core.keys())[:8]} user_keys={list(ur.keys())[:10]} "
            f"user_legacy_keys={list(ulg.keys())[:14]} user_core_keys={list(ucore.keys())[:6]} "
            f"all_keys={list(r0.keys())} "
            f"scalars={ {k: str(v)[:60] for k, v in r0.items() if isinstance(v, (str, int, bool, float))} } "
            f"details_keys={list(details.keys())[:15]} details_scalars={ {k: str(v)[:80] for k, v in details.items() if isinstance(v, (str, int, bool, float))} } "
            f"media2_keys={m2keys} media2_scalars={ {k: str(v)[:60] for k, v in (m2[0] if m2 and isinstance(m2[0], dict) else {}).items() if isinstance(v, (str, int, bool, float))} } "
            f"emedia_keys={emkeys} note_tweet_keys={list(nt.keys())[:6]} "
            f"user_core={json.dumps(ucore, ensure_ascii=False)[:200]}"
        )
    except Exception:  # noqa: BLE001
        return ""


def _extract_tweet_nodes(node: Any, out: List[Any], depth: int = 0) -> None:
    """Collect every `tweet_results` payload (plus `result`) from a timeline."""
    if depth > 16 or len(out) >= 200:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "tweet_results" and isinstance(v, dict):
                out.append(v)
                continue
            if k in ("user_results", "core", "legacy", "entities", "media"):
                continue
            if isinstance(v, (dict, list)):
                _extract_tweet_nodes(v, out, depth + 1)
    elif isinstance(node, list):
        for x in node:
            _extract_tweet_nodes(x, out, depth + 1)


def _raw_query_diag(response: Any) -> str:
    """Small secret-free summary of a SearchByRawQuery JSON response."""
    try:
        blob = json.dumps(response, ensure_ascii=False)
        data = response.get("data") if isinstance(response, dict) else None
        data_keys = list(data.keys())[:8] if isinstance(data, dict) else []
        shape = _schema_lines(data)[:24]
        return (
            f"data_keys={data_keys}, instructions={'instructions' in blob}, "
            f"entryIds={blob.count(chr(34) + 'entryId' + chr(34))}, "
            f"tweet_results={'tweet_results' in blob}, len={len(blob)}, "
            f"shape={' | '.join(shape)[:500]}"
        )
    except Exception:  # noqa: BLE001
        return "diag_unavailable"


def _schema_lines(obj: Any, prefix: str = "", depth: int = 0, out: Optional[List[str]] = None) -> List[str]:
    skip = {"legacy", "core", "user_results", "tweet_results", "entities", "edit_control", "media", "avatar"}
    if out is None:
        out = []
    if depth > 8 or len(out) >= 60:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            if len(out) >= 60:
                break
            p = f"{prefix}.{k}" if prefix else str(k)
            if str(k) in skip and depth > 0:
                out.append(f"{p}:{type(v).__name__}")
                continue
            out.append(f"{p}:{type(v).__name__}")
            if isinstance(v, (dict, list)):
                _schema_lines(v, p, depth + 1, out)
    elif isinstance(obj, list):
        if obj:
            _schema_lines(obj[0], prefix + "[0]", depth + 1, out)
    return out


def _first_entries_sample(obj: Any, depth: int = 0) -> str:
    """JSON snippet of the first entry-like object found in a response."""
    if depth > 12:
        return ""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "entries" and isinstance(v, list) and v:
                return json.dumps(v[0], ensure_ascii=False)[:360]
            if isinstance(v, (dict, list)):
                s = _first_entries_sample(v, depth + 1)
                if s:
                    return s
    elif isinstance(obj, list):
        for x in obj[:5]:
            s = _first_entries_sample(x, depth + 1)
            if s:
                return s
    return ""


async def _search_all(
    cookies: Dict[str, str],
    queries: List[Dict[str, Any]],
    count: int,
    sleep_s: float,
    make_item: Callable[..., Optional[Dict[str, Any]]],
    parse_date: Callable[[Any], Optional[datetime]],
) -> Tuple[List[Dict[str, Any]], List[str], int, List[str]]:
    from twikit import Client  # imported only here so the module is optional

    _install_twikit_compat()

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
            tweets = None
            if type(exc).__name__ == "NotFound":
                # twikit 2.3.3 uses the stale 2025 SearchTimeline operation id.
                # Retry with x.com's current SearchByRawQuery operation.
                try:
                    tweets, rq_diag = await _search_by_raw_query(client, query, count)
                    succeeded += 1
                    if rq_diag:
                        errors.append(f"{qcfg.get('id', 'query')}: note: {rq_diag}")
                except Exception as exc2:  # noqa: BLE001
                    errors.append(
                        f"{qcfg.get('id', 'query')}: legacy={type(exc).__name__} 404; "
                        f"raw_query={type(exc2).__name__}: {_short(exc2, 180)}"
                    )
                    await asyncio.sleep(min(sleep_s, 1.0))
                    continue
            if tweets is None:
                errors.append(f"{qcfg.get('id', 'query')}: {type(exc).__name__}: {_short(exc, 200)}")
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
        return [], f"error: {_short(reason, 280)}", errors[:10]
    return items, "ok", errors[:10]
