#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for recall improvements (2027-01-02):

  * `filter:videos` stays on every x_twikit/X query;
  * `max_results_per_query` bumped 20 -> 40, with safe page-2 cursor pagination
    and clean 429 handling (a 429 on page 2 stops pagination, never crashes);
  * Gemini fallback from gemini-3.8-flash to gemini-3.6-flash on HTTP 503 / 429
    (and still on 404 / timeout), header auth + thinkingLevel=LOW kept;
  * the free AI second-chance classifier (ai_rescue) only inspects rejected
    Hebrew video items from Priority 1 & 2 accounts, caches verdicts inside
    data/translations_cache.json, rescues keep:true high-confidence items with
    filter_source="ai_rescue" through the normal dedup/editorial/translation
    pipeline, fails safe on API errors / malformed JSON, and populates
    stats["filter_telemetry"].

Run:  python3 -m unittest discover -s collector -p "test_*.py" -v
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
import types
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

COLLECTOR_DIR = Path(__file__).resolve().parent
if str(COLLECTOR_DIR) not in sys.path:
    sys.path.insert(0, str(COLLECTOR_DIR))

import ai_rescue as ar  # noqa: E402
import monitor  # noqa: E402
import x_twikit  # noqa: E402


def load_cfg():
    return json.loads((COLLECTOR_DIR / "sources_config.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# 1) recall config invariants: filter:videos + max_results_per_query bump
# --------------------------------------------------------------------------- #
class RecallConfigTests(unittest.TestCase):
    def test_filter_videos_present_on_all_twikit_queries(self):
        cfg = load_cfg()
        tw = cfg["x_twikit"]
        queries = [q["query"] for q in tw["queries"]]
        queries += [b["query"] for b in tw["from_batches_tier1"]]
        queries += [b["query"] for b in tw["from_batches_tier2"]]
        self.assertTrue(queries)
        for q in queries:
            self.assertIn("filter:videos", q, q)
        # X API v2 equivalent (has:videos) stays as well; nothing lost videos-only
        for q in cfg["x_api"]["queries"]:
            self.assertTrue("filter:videos" in q or "has:videos" in q, q)

    def test_max_results_bumped_40_with_polite_sleeps(self):
        cfg = load_cfg()
        tw = cfg["x_twikit"]
        self.assertEqual(tw["max_results_per_query"], 40)
        self.assertEqual(tw.get("pagination_pages"), 2)
        self.assertGreaterEqual(tw["sleep_between_from_queries_seconds"], 2.5)
        self.assertGreaterEqual(tw["sleep_between_queries_seconds"], 2.0)
        self.assertEqual(tw["tier1_batches_per_run"], "all")
        self.assertEqual(tw["tier2_batches_per_run"], 3)

    def test_ai_rescue_config_present_and_free_gemini(self):
        cfg = load_cfg()
        rc = ar.effective_cfg(cfg)
        self.assertTrue(rc["enabled"])
        self.assertEqual(rc["max_candidates_per_run"], 25)
        self.assertAlmostEqual(rc["min_confidence"], 0.65)
        self.assertEqual(rc["models"][0], "gemini-3.8-flash")
        self.assertIn("gemini-3.6-flash", rc["models"])
        self.assertEqual(cfg["ai_rescue"]["gemini_thinking_level"], "LOW")
        self.assertEqual(cfg["translation"]["tier1"]["gemini_model"], "gemini-3.8-flash")
        self.assertEqual(cfg["translation"]["tier1"]["gemini_fallback_model"], "gemini-3.6-flash")


# --------------------------------------------------------------------------- #
# 2) x_twikit pagination + 429-safe behavior
# --------------------------------------------------------------------------- #
class TooManyRequests(Exception):
    """Fake 429 (name contains 'toomany' -> detected by _is_rate_limit_error)."""


def _find_dict(obj, key, find_one=False):
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                found.append(v)
            if isinstance(v, (dict, list)):
                found.extend(_find_dict(v, key, find_one))
                if find_one and found:
                    return found[:1]
    elif isinstance(obj, list):
        for x in obj:
            if isinstance(x, (dict, list)):
                found.extend(_find_dict(x, key, find_one))
                if find_one and found:
                    return found[:1]
    return found[:1] if find_one else found


def _install_fake_twikit_submodules():
    pkg = sys.modules.get("twikit") or types.ModuleType("twikit")
    sys.modules["twikit"] = pkg
    constants = types.ModuleType("twikit.constants")
    constants.FEATURES = {}
    utils = types.ModuleType("twikit.utils")
    utils.find_dict = _find_dict
    tweet = types.ModuleType("twikit.tweet")

    def _tweet_from_data(client, data):
        raise ValueError("not used by test")

    tweet.tweet_from_data = _tweet_from_data
    pkg.constants, pkg.utils, pkg.tweet = constants, utils, tweet
    sys.modules["twikit.constants"] = constants
    sys.modules["twikit.utils"] = utils
    sys.modules["twikit.tweet"] = tweet


def _tweet_node(i):
    node = {"result": {
        "rest_id": str(900000 + i),
        "details": {"full_text": f"פוסט מספר {i}\nגוף ההודעה", "created_at_ms": 1767170000000},
        "legacy": {"lang": "he", "entities": {"media": []}},
        "media_entities2": [{
            "type": "video",
            "media_url_https": "https://pbs.twimg.com/x.jpg",
            "video_info": {"duration_millis": 30000},
        }],
        "core": {"user_results": {"result": {"core": {"screen_name": "kann_news", "name": "Kann"}}}},
    }}
    return node


def _timeline_response(ids, cursor=None):
    entries = [
        {"entryId": f"tweet-{i}", "content": {"itemContent": {"tweet_results": _tweet_node(i)}}}
        for i in ids
    ]
    if cursor:
        entries.append({
            "entryId": f"cursor-bottom-{cursor}",
            "content": {"cursorType": "Bottom", "value": cursor},
        })
    return {"data": {"search_by_raw_query": {"search_timeline": {"timeline": {"instructions": [
        {"type": "TimelineAddEntries", "entries": entries}
    ]}}}}}


class FakeRawClient:
    """Fake twikit Client: returns queued SearchByRawQuery responses or raises."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.gql_calls = []
        self.search_calls = []
        outer = self

        class FakeGQL:
            async def gql_get(self, url, variables, features):
                outer.gql_calls.append((url, dict(variables)))
                idx = len(outer.gql_calls) - 1
                item = outer.responses[idx] if idx < len(outer.responses) else _timeline_response([])
                if isinstance(item, BaseException):
                    raise item
                return item, None

        self.gql = FakeGQL()

    async def search_tweet(self, query, product, count=20):
        self.search_calls.append(query)
        return []


class XTwikitPaginationTests(unittest.TestCase):
    def setUp(self):
        self._orig_twikit = sys.modules.get("twikit")
        self._orig_sub = {k: sys.modules.get(k) for k in
                          ("twikit.constants", "twikit.utils", "twikit.tweet")}
        _install_fake_twikit_submodules()

    def tearDown(self):
        for k, v in self._orig_sub.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        if self._orig_twikit is None:
            sys.modules.pop("twikit", None)
        else:
            sys.modules["twikit"] = self._orig_twikit

    def test_count_40_passed_and_page2_fetched_with_bottom_cursor(self):
        page1 = _timeline_response(range(20), cursor="CURSOR_PAGE_2")
        page2 = _timeline_response(range(20, 40))
        client = FakeRawClient([page1, page2])
        tweets, diag = asyncio.run(
            x_twikit._twikit_query(client, "(from:kann_news) filter:videos", 40, max_pages=2)
        )
        self.assertEqual(len(tweets), 40)
        self.assertEqual(diag, "")
        self.assertEqual(len(client.gql_calls), 2)
        v1 = client.gql_calls[0][1]
        v2 = client.gql_calls[1][1]
        self.assertEqual(v1["count"], 40)
        self.assertNotIn("cursor", v1)
        self.assertEqual(v2["count"], 40)
        self.assertEqual(v2["cursor"], "CURSOR_PAGE_2")
        self.assertIn("SearchByRawQuery", client.gql_calls[0][0])
        self.assertEqual(client.search_calls, [])

    def test_short_first_page_does_not_waste_a_second_request(self):
        client = FakeRawClient([_timeline_response(range(5), cursor="CURSOR_PAGE_2")])
        tweets, _ = asyncio.run(
            x_twikit._twikit_query(client, "q filter:videos", 40, max_pages=2)
        )
        self.assertEqual(len(tweets), 5)
        self.assertEqual(len(client.gql_calls), 1)

    def test_full_40_first_page_stops_without_page2(self):
        client = FakeRawClient([_timeline_response(range(40), cursor="CURSOR_PAGE_2")])
        tweets, _ = asyncio.run(
            x_twikit._twikit_query(client, "q filter:videos", 40, max_pages=2)
        )
        self.assertEqual(len(tweets), 40)
        self.assertEqual(len(client.gql_calls), 1)

    def test_no_cursor_means_no_page2(self):
        client = FakeRawClient([_timeline_response(range(20))])
        tweets, _ = asyncio.run(
            x_twikit._twikit_query(client, "q filter:videos", 40, max_pages=2)
        )
        self.assertEqual(len(tweets), 20)
        self.assertEqual(len(client.gql_calls), 1)

    def test_429_on_page2_stops_pagination_cleanly(self):
        page1 = _timeline_response(range(20), cursor="CURSOR_PAGE_2")
        client = FakeRawClient([page1, TooManyRequests("429 Too Many Requests")])
        with self.assertRaises(x_twikit._RateLimitHit):
            asyncio.run(
                x_twikit._twikit_query(client, "q filter:videos", 40, max_pages=2)
            )
        self.assertEqual(len(client.gql_calls), 2)
        self.assertEqual(client.search_calls, [])  # no silent legacy fallback on 429

    def test_non_429_page2_error_keeps_page1_results(self):
        page1 = _timeline_response(range(20), cursor="CURSOR_PAGE_2")
        client = FakeRawClient([page1, RuntimeError("boom")])
        tweets, diag = asyncio.run(
            x_twikit._twikit_query(client, "q filter:videos", 40, max_pages=2)
        )
        self.assertEqual(len(tweets), 20)
        self.assertEqual(diag, "")
        self.assertEqual(len(client.gql_calls), 2)

    def test_extract_bottom_cursor_variants(self):
        self.assertEqual(
            x_twikit._extract_bottom_cursor(_timeline_response([1], cursor="ABC123")), "ABC123"
        )
        nested = {"instructions": [{"entries": [
            {"entryId": "cursor-top-zzz"},
            {"entryId": "cursor-bottom-XYZ789"},
        ]}]}
        self.assertEqual(x_twikit._extract_bottom_cursor(nested), "XYZ789")
        self.assertIsNone(x_twikit._extract_bottom_cursor({"entries": []}))


# --------------------------------------------------------------------------- #
# 3) Gemini fallback on 503 and 429
# --------------------------------------------------------------------------- #
class GeminiFallbackTests(unittest.TestCase):
    KEY = "AIzaTESTKEY_0123456789abcdef"

    def _tr(self):
        cfg = load_cfg()
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": self.KEY, "GROQ_API_KEY": ""}, clear=False):
            tr = monitor.Translator(cfg, {"schema": 1, "entries": {}})
            tr.gemini_key = self.KEY
        return tr

    @staticmethod
    def _http_error(url, code, body='{"error":{"message":"temporary failure"}}'):
        return urllib.error.HTTPError(url, code, "Error", {}, io.BytesIO(body.encode("utf-8")))

    @staticmethod
    def _ok_response(items):
        return {
            "candidates": [{
                "finishReason": "STOP",
                "content": {"parts": [{"text": json.dumps({"items": items}, ensure_ascii=False)}]},
            }],
        }

    def _assert_fallback_on_status(self, status):
        tr = self._tr()
        called = []
        seen_payload = {}

        def fake_post(url, payload, timeout, headers=None):
            called.append(url)
            seen_payload["headers"] = headers or {}
            seen_payload["gen"] = payload.get("generationConfig", {})
            if "gemini-3.8-flash" in url:
                raise self._http_error(url, status)
            return self._ok_response([{"id": 0, "title_fa": "ترجمهٔ پشتیبان", "summary_fa": "خلاصه",
                                       "note_fa": "یادداشت", "claim_status_fa": "گزارش رسانه‌ای"}])

        with mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            res = tr._ai_batch([{"id": 0, "title": "כותרת", "summary": "", "category": "", "source": ""}])

        self.assertEqual(len(called), 2)
        self.assertIn("gemini-3.8-flash", called[0])
        self.assertIn("gemini-3.6-flash", called[1])
        self.assertIsInstance(res, list)
        self.assertEqual(res[0]["title_fa"], "ترجمهٔ پشتیبان")
        self.assertEqual(tr.ai_model_used, "gemini-3.6-flash")
        self.assertEqual(seen_payload["headers"].get("x-goog-api-key"), self.KEY)
        self.assertEqual(seen_payload["gen"].get("thinkingConfig"), {"thinkingLevel": "LOW"})
        self.assertEqual(seen_payload["gen"].get("responseMimeType"), "application/json")
        errs = " | ".join(tr.last_errors)
        self.assertIn(f"HTTP {status}", errs)
        self.assertIn("AI tier (gemini/gemini-3.8-flash) failed", errs)

    def test_fallback_on_503(self):
        self._assert_fallback_on_status(503)

    def test_fallback_on_429(self):
        self._assert_fallback_on_status(429)

    def test_fallback_on_500_502_504(self):
        for status in (500, 502, 504):
            with self.subTest(status=status):
                self._assert_fallback_on_status(status)

    def test_gemini_generate_json_falls_back_on_503_then_reports_success(self):
        calls = []
        errors = []

        def fake_post(url, payload, timeout, headers=None):
            calls.append(url)
            if "gemini-3.8-flash" in url:
                raise self._http_error(url, 503)
            return {"candidates": [{"finishReason": "STOP",
                                    "content": {"parts": [{"text": '{"verdicts": []}'}]}}]}

        with mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            text, model = monitor.gemini_generate_json(
                "prompt", models=["gemini-3.8-flash", "gemini-3.6-flash"],
                api_key=self.KEY, thinking_level="LOW", timeout_s=90,
                label="AI rescue", on_error=errors.append,
            )
        self.assertEqual(model, "gemini-3.6-flash")
        self.assertEqual(text, '{"verdicts": []}')
        self.assertEqual(len(calls), 2)
        self.assertTrue(any("AI rescue (gemini/gemini-3.8-flash)" in e and "HTTP 503" in e for e in errors), errors)

    def test_non_fallback_status_does_not_retry(self):
        # 400 (bad request) is not transient: no second call, error reported once.
        tr = self._tr()
        called = []

        def fake_post(url, payload, timeout, headers=None):
            called.append(url)
            raise self._http_error(url, 400, '{"error":{"message":"bad request"}}')

        with mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            res = tr._ai_batch([{"id": 0, "title": "כותרת", "summary": "", "category": "", "source": ""}])
        self.assertIsNone(res)
        self.assertEqual(len(called), 1)
        self.assertEqual(len(tr.last_errors), 1)
        self.assertIn("HTTP 400", tr.last_errors[0])


# --------------------------------------------------------------------------- #
# 4) ai_rescue: candidate planning, cache, rescue, fail-safe
# --------------------------------------------------------------------------- #
def rejected_item(item_id, handle, title=None,
                  summary=None,
                  language="he", is_video=True, source_type="x"):
    # unique Hebrew text per item id so the SHA-256 cache key is distinct
    if title is None:
        title = f"דיווח מיוחד מהשטח {item_id}: המפקדים העבירו הודעה דחופה"
    if summary is None:
        summary = f"לפי העדכון האחרון {item_id}, הכוחות קיבלו הנחיות חדשות לקראת הלילה"
    return {
        "id": item_id,
        "title": title,
        "summary": summary,
        "source_type": source_type,
        "is_video": is_video,
        "language": language,
        "url": f"https://x.com/{handle}/status/{abs(hash(item_id)) % 10**18}",
        "author_handle": handle,
        "category": "internal",
        "priority": "supplemental",
        "priority_score": 0,
    }


def rescue_response(rows):
    return {
        "candidates": [{
            "finishReason": "STOP",
            "content": {"parts": [{"text": json.dumps({"verdicts": rows}, ensure_ascii=False)}]},
        }],
    }


class AiRescuePlanningTests(unittest.TestCase):
    def setUp(self):
        self.tiers = {"kann_news": 1, "nivraskin": 2}

    def test_only_priority_1_and_2_hebrew_video_candidates_are_selected(self):
        items = [
            rejected_item("x_spam", "random_guy"),
            rejected_item("x_eng", "kann_news", title="Report: something happened", summary="details", language="en"),
            rejected_item("x_novid", "kann_news", is_video=False),
            rejected_item("x_t2", "nivraskin"),
            rejected_item("x_t1", "kann_news"),
            rejected_item("x_other", "kann_news", source_type="rss"),
        ]
        selected, total = ar.plan_candidates(items, self.tiers, max_candidates=25)
        self.assertEqual(total, 2)
        self.assertEqual([it["id"] for it in selected], ["x_t1", "x_t2"])  # Tier 1 first

    def test_handle_extracted_from_url_when_no_author_handle(self):
        it = rejected_item("x_url", "kann_news")
        it.pop("author_handle")
        selected, total = ar.plan_candidates([it], self.tiers)
        self.assertEqual(total, 1)
        self.assertEqual([x["id"] for x in selected], ["x_url"])

    def test_language_code_iw_counts_as_hebrew(self):
        it = rejected_item("x_iw", "kann_news", title="דיווח", summary="", language="iw")
        selected, total = ar.plan_candidates([it], self.tiers)
        self.assertEqual(total, 1)
        self.assertEqual(len(selected), 1)

    def test_cap_prioritizes_tier1_then_tier2(self):
        items = [rejected_item(f"x_t2_{i}", "nivraskin") for i in range(5)]
        items += [rejected_item(f"x_t1_{i}", "kann_news") for i in range(5)]
        selected, total = ar.plan_candidates(items, self.tiers, max_candidates=3)
        self.assertEqual(total, 10)
        self.assertEqual([x["id"] for x in selected], ["x_t1_0", "x_t1_1", "x_t1_2"])

    def test_parse_verdicts_rejects_malformed_and_normalizes(self):
        cands = [rejected_item("a", "kann_news"), rejected_item("b", "kann_news")]
        self.assertIsNone(ar.parse_verdicts("not json at all", cands))
        self.assertIsNone(ar.parse_verdicts("", cands))
        parsed = ar.parse_verdicts(
            "```json\n" + json.dumps({"verdicts": [
                {"id": 1, "keep": True, "axis": "INTEL", "confidence": 0.9, "reason_fa": "مرتبط با اطلاعات"},
                {"id": 2, "keep": False, "axis": None, "confidence": 0.2, "reason_fa": "نامرتبط"},
            ]}) + "\n```",
            cands,
        )
        self.assertEqual(parsed[1]["axis"], "intel")
        self.assertTrue(parsed[1]["keep"])
        self.assertEqual(parsed[2]["axis"], None)
        self.assertFalse(parsed[2]["keep"])

    def test_decide_requires_valid_axis_and_min_confidence(self):
        self.assertFalse(ar.decide({"keep": True, "axis": "intel", "confidence": 0.5}, 0.65)["keep"])
        self.assertFalse(ar.decide({"keep": True, "axis": None, "confidence": 0.99}, 0.65)["keep"])
        self.assertTrue(ar.decide({"keep": True, "axis": "iran", "confidence": 0.65}, 0.65)["keep"])


class RunAiRescueTests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_cfg()
        self.tiers = {"kann_news": 1, "nivraskin": 2}
        self.now = datetime(2027, 1, 2, 0, 0, tzinfo=timezone.utc)
        self.items = [rejected_item("x_t1", "kann_news"), rejected_item("x_t2", "nivraskin")]

    def test_rescues_keep_true_items_and_caches_verdicts(self):
        cache = {"schema": 1, "entries": {}}
        posts = []

        def fake_post(url, payload, timeout, headers=None):
            posts.append(url)
            self.assertIn("gemini-3.8-flash", url)
            self.assertEqual(headers.get("x-goog-api-key"), "KEY123")
            return rescue_response([
                {"id": 1, "keep": True, "axis": "intel", "confidence": 0.91,
                 "reason_fa": "گزارش دربارهٔ نیروهای امنیتی و آماده‌باش شبانه."},
                {"id": 2, "keep": False, "axis": None, "confidence": 0.2,
                 "reason_fa": "عمومی و نامرتبط."},
            ])

        with mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            rep = monitor.run_ai_rescue(self.items, handle_tiers=self.tiers, cache=cache,
                                        cfg=self.cfg, gemini_key="KEY123", now=self.now)
        self.assertEqual(len(posts), 1)  # one batched request
        self.assertEqual(rep["candidates_total"], 2)
        self.assertEqual(rep["candidates_selected"], 2)
        self.assertEqual(rep["checked"], 2)
        self.assertEqual(rep["kept"], 1)
        self.assertEqual(rep["kept_fresh"], 1)
        self.assertEqual(rep["cached_skips"], 0)
        self.assertEqual(rep["model_used"], "gemini-3.8-flash")
        self.assertEqual(rep["errors"], [])
        self.assertTrue(rep["cache_changed"])
        d1 = rep["decisions"]["x_t1"]
        self.assertTrue(d1["keep"])
        self.assertEqual(d1["axis"], "intel")
        self.assertEqual(d1["source"], "fresh")
        self.assertIn("آماده‌باش", d1["reason_fa"])
        self.assertFalse(rep["decisions"]["x_t2"]["keep"])
        # cached inside translations_cache.json dict under ai_rescue.entries
        self.assertEqual(len(cache["ai_rescue"]["entries"]), 2)
        entry = cache["ai_rescue"]["entries"][ar.verdict_key(self.items[0])]
        self.assertTrue(entry["keep"])
        self.assertEqual(entry["axis"], "intel")
        self.assertEqual(entry["confidence"], 0.91)
        self.assertEqual(entry["handle"], "kann_news")

    def test_cached_verdicts_skip_gemini_on_repeat_runs(self):
        cache = {"schema": 1, "entries": {}}
        verdicts = [
            {"id": 1, "keep": True, "axis": "intel", "confidence": 0.9, "reason_fa": "مرتبط"},
            {"id": 2, "keep": False, "axis": None, "confidence": 0.1, "reason_fa": "نامرتبط"},
        ]
        with mock.patch.object(monitor, "http_post_json", return_value=rescue_response(verdicts)):
            rep1 = monitor.run_ai_rescue(self.items, handle_tiers=self.tiers, cache=cache,
                                         cfg=self.cfg, gemini_key="KEY123", now=self.now)
        self.assertEqual(rep1["checked"], 2)
        self.assertEqual(rep1["cached_skips"], 0)

        # Second run: same items, no HTTP call allowed at all.
        with mock.patch.object(monitor, "http_post_json", side_effect=AssertionError("must not call API")):
            rep2 = monitor.run_ai_rescue(self.items, handle_tiers=self.tiers, cache=cache,
                                         cfg=self.cfg, gemini_key="KEY123", now=self.now)
        self.assertEqual(rep2["checked"], 0)
        self.assertEqual(rep2["cached_skips"], 2)
        self.assertEqual(rep2["kept"], 1)
        self.assertEqual(rep2["kept_cached"], 1)
        self.assertEqual(rep2["kept_fresh"], 0)
        self.assertEqual(rep2["model_used"], "")
        self.assertFalse(rep2["cache_changed"])
        self.assertTrue(rep2["decisions"]["x_t1"]["keep"])
        self.assertEqual(rep2["decisions"]["x_t1"]["source"], "cache")
        self.assertFalse(rep2["decisions"]["x_t2"]["keep"])

    def test_fail_safe_on_api_error_keeps_keyword_verdict(self):
        cache = {"schema": 1, "entries": {}}
        calls = []

        def fake_post(url, payload, timeout, headers=None):
            calls.append(url)
            raise urllib.error.HTTPError(url, 503, "Service Unavailable", {}, io.BytesIO(b'{"error":{}}'))

        with mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            rep = monitor.run_ai_rescue(self.items, handle_tiers=self.tiers, cache=cache,
                                        cfg=self.cfg, gemini_key="KEY123", now=self.now)
        # 2 Gemini models (primary + fallback) then the keyless Pollinations last resort
        self.assertEqual(len(calls), 3)
        self.assertIn("pollinations", calls[-1])
        self.assertEqual(rep["kept"], 0)
        self.assertEqual(rep["decisions"], {})
        self.assertEqual(rep["checked"], 2)
        self.assertTrue(rep["errors"])
        self.assertIn("fail-safe", " ".join(rep["errors"]))
        self.assertEqual(cache["ai_rescue"]["entries"], {})
        self.assertFalse(rep["cache_changed"])

    def test_fail_safe_on_malformed_json(self):
        cache = {"schema": 1, "entries": {}}
        bad = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "this is not json"}]}}]}
        with mock.patch.object(monitor, "http_post_json", return_value=bad):
            rep = monitor.run_ai_rescue(self.items, handle_tiers=self.tiers, cache=cache,
                                        cfg=self.cfg, gemini_key="KEY123", now=self.now)
        self.assertEqual(rep["kept"], 0)
        self.assertEqual(rep["decisions"], {})
        self.assertTrue(any("malformed JSON" in e for e in rep["errors"]), rep["errors"])
        self.assertEqual(cache["ai_rescue"]["entries"], {})

    def test_missing_key_skips_fresh_call_but_applies_cache(self):
        cache = {"schema": 1, "entries": {}}
        verdicts = [{"id": 1, "keep": True, "axis": "intel", "confidence": 0.9, "reason_fa": "مرتبط"},
                    {"id": 2, "keep": False, "axis": None, "confidence": 0.1, "reason_fa": "نامرتبط"}]
        with mock.patch.object(monitor, "http_post_json", return_value=rescue_response(verdicts)):
            monitor.run_ai_rescue(self.items, handle_tiers=self.tiers, cache=cache,
                                  cfg=self.cfg, gemini_key="KEY123", now=self.now)
        fresh_item = rejected_item("x_new", "kann_news", title="דיווח אחר לגמרי", summary="טקסט שונה לחלוטין")
        with mock.patch.object(monitor, "http_post_json", side_effect=AssertionError("no key -> no call")):
            rep = monitor.run_ai_rescue([self.items[0], fresh_item], handle_tiers=self.tiers, cache=cache,
                                        cfg=self.cfg, gemini_key="", now=self.now)
        self.assertEqual(rep["kept"], 1)  # cached x_t1 rescued
        self.assertEqual(rep["cached_skips"], 1)
        self.assertEqual(rep["candidates_selected"], 1)  # only the uncached item is up for a fresh call
        self.assertEqual(rep["checked"], 0)  # nothing sent to Gemini without a key
        self.assertTrue(any("GEMINI_API_KEY" in e for e in rep["errors"]), rep["errors"])

    def test_cached_candidates_do_not_consume_the_fresh_call_cap(self):
        cfg = load_cfg()
        cfg["ai_rescue"]["max_candidates_per_run"] = 1
        cache = {"schema": 1, "entries": {}}
        items = [rejected_item(f"x_t1_{i}", "kann_news") for i in range(3)]
        keep_one = [{"id": 1, "keep": True, "axis": "intel", "confidence": 0.9, "reason_fa": "مرتبط"}]
        with mock.patch.object(monitor, "http_post_json", return_value=rescue_response(keep_one)) as m1:
            rep1 = monitor.run_ai_rescue(items, handle_tiers=self.tiers, cache=cache,
                                         cfg=cfg, gemini_key="KEY123", now=self.now)
        self.assertEqual(m1.call_count, 1)
        self.assertEqual(rep1["candidates_selected"], 1)
        self.assertEqual(rep1["cached_skips"], 0)
        self.assertEqual(len(cache["ai_rescue"]["entries"]), 1)

        # Run 2: candidate 1 is served from cache, candidate 2 gets the fresh slot.
        with mock.patch.object(monitor, "http_post_json", return_value=rescue_response(keep_one)) as m2:
            rep2 = monitor.run_ai_rescue(items, handle_tiers=self.tiers, cache=cache,
                                         cfg=cfg, gemini_key="KEY123", now=self.now)
        self.assertEqual(m2.call_count, 1)
        self.assertEqual(rep2["candidates_total"], 3)
        self.assertEqual(rep2["cached_skips"], 1)
        self.assertEqual(rep2["candidates_selected"], 1)
        self.assertEqual(rep2["candidates_uncached"], 2)
        self.assertEqual(rep2["checked"], 1)
        self.assertEqual(len(cache["ai_rescue"]["entries"]), 2)
        self.assertEqual(rep2["kept"], 2)  # candidate 1 from cache + candidate 2 fresh keep
        self.assertEqual(rep2["kept_cached"], 1)
        self.assertEqual(rep2["kept_fresh"], 1)

    def test_prune_entries_keeps_cache_bounded(self):
        entries = {f"k{i}": {"at": f"2027-01-0{(i % 9) + 1}T00:00:00+00:00"} for i in range(10)}
        self.assertTrue(ar.prune_entries(entries, 4))
        self.assertEqual(len(entries), 4)
        self.assertFalse(ar.prune_entries(entries, 4))


# --------------------------------------------------------------------------- #
# 5) End-to-end monitor.run: rescue enters feed + telemetry + second run cached
# --------------------------------------------------------------------------- #
class AiRescuePipelineTests(unittest.TestCase):
    KEY = "AIzaTESTKEY_0123456789abcdef"

    def _raw_item(self, key, handle, title, summary, published):
        it = monitor.make_item(
            prefix="x",
            key=key,
            title=title,
            summary=summary,
            source_name=f"@{handle}",
            source_type="x",
            url=f"https://x.com/{handle}/status/{key}",
            published=published,
            is_video=True,
            language="he",
        )
        it["_x_handle"] = handle
        it["_discovered_by"] = "x_twikit"
        return it

    def test_rescue_enters_feed_with_filter_source_and_filter_telemetry(self):
        now = datetime.now(timezone.utc)
        rejected_t1 = self._raw_item(
            "9000000000000000001", "kann_news",
            "דיווח מיוחד מהשטח: המפקדים העבירו הודעה דחופה",
            "לפי העדכון האחרון, הכוחות קיבלו הנחיות חדשות לקראת הלילה", now,
        )
        rejected_t2 = self._raw_item(
            "9000000000000000002", "nivraskin",
            "המתאם הראשי הודיע על סיכום הפגישה",
            "הצד השני דחה את ההצעה והבהיר כי ימשיך במדיניות הנוכחית", now,
        )
        rejected_spam = self._raw_item(
            "9000000000000000003", "random_person",
            "דיווח חדש מהרשת: המשפיעים משתפים סרטון קצר",
            "הסרטון הופץ במהירות ברשתות החברתיות", now,
        )
        kept_keyword = self._raw_item(
            "9000000000000000004", "kann_news",
            "תקיפה באיראן: דיווח ראשוני על שיגורים",
            "דיווח על תקיפה באיראן וטילים בליסטיים", now,
        )
        fetched = [rejected_t1, rejected_t2, rejected_spam, kept_keyword]
        free_status = {
            "attempted": True, "queries_configured": 1, "queries_ok": 1,
            "engines": {"duckduckgo_html": {"requests": 1, "ok": 1, "blocked": 0, "errors": 0, "links_found": 4, "last_error": None},
                        "bing_rss": {"requests": 0, "ok": 0, "blocked": 0, "errors": 0, "links_found": 0, "last_error": None}},
            "links_found": 4, "video_links_accepted": 4, "non_video_links_skipped": 0,
        }
        rescue_calls = []
        translation_calls = []

        def fake_post(url, payload, timeout, headers=None):
            text = payload["contents"][0]["parts"][0]["text"]
            if "CANDIDATES (one JSON object per line)" in text:
                rescue_calls.append(text)
                # prove global spam (random_person) never reaches Gemini
                self.assertNotIn("random_person", text)
                self.assertNotIn("9000000000000000004", text)
                return rescue_response([
                    {"id": 1, "keep": True, "axis": "intel", "confidence": 0.88,
                     "reason_fa": "گزارش میدانی دربارهٔ آماده‌باش نیروهای امنیتی در شب."},
                    {"id": 2, "keep": False, "axis": None, "confidence": 0.15,
                     "reason_fa": "گفت‌وگوی سیاسی عمومی و بدون محور مشخص."},
                ])
            translation_calls.append(text)
            return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{
                "text": json.dumps({"items": [
                    {"id": 0, "title_fa": "ترجمهٔ آزمایشی یک", "summary_fa": "خلاصهٔ آزمایشی یک",
                     "note_fa": "یادداشت یک", "claim_status_fa": "گزارش رسانه‌ای"},
                    {"id": 1, "title_fa": "ترجمهٔ آزمایشی دو", "summary_fa": "خلاصهٔ آزمایشی دو",
                     "note_fa": "یادداشت دو", "claim_status_fa": "گزارش رسانه‌ای"},
                ]}, ensure_ascii=False)}]}}]}

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            with mock.patch.object(monitor, "DATA_DIR", tmp), \
                 mock.patch.object(monitor, "ASSETS_DIR", tmp / "assets"), \
                 mock.patch.object(monitor, "fetch_x_free_search", return_value=(fetched, free_status)), \
                 mock.patch.object(monitor, "http_get", side_effect=AssertionError("no network")), \
                 mock.patch.object(monitor, "http_post_json", side_effect=fake_post), \
                 mock.patch.dict(os.environ, {}, clear=False) as env:
                env.pop("X_BEARER_TOKEN", None)
                env.pop("X_COOKIES_JSON", None)
                env["GEMINI_API_KEY"] = self.KEY
                env.pop("GROQ_API_KEY", None)
                with mock.patch("builtins.print"):
                    rc = monitor.run(monitor.parse_args([]))
            self.assertEqual(rc, 0)

            feed = json.loads((tmp / "feed.json").read_text(encoding="utf-8"))
            stats = json.loads((tmp / "stats.json").read_text(encoding="utf-8"))
            cache = json.loads((tmp / "translations_cache.json").read_text(encoding="utf-8"))

            ids = {it["id"] for it in feed["items"]}
            rescued_id = rejected_t1["id"]
            self.assertIn(rescued_id, ids)
            self.assertNotIn(rejected_t2["id"], ids)
            self.assertNotIn(rejected_spam["id"], ids)
            self.assertIn(kept_keyword["id"], ids)
            self.assertEqual(feed["total_items"], 2)

            rescued = next(it for it in feed["items"] if it["id"] == rescued_id)
            self.assertEqual(rescued["filter_source"], "ai_rescue")
            self.assertEqual(rescued["ai_rescue_axis"], "intel")
            self.assertIn("آماده‌باش", rescued["ai_rescue_reason_fa"])
            self.assertEqual(rescued["category"], "intel")
            self.assertEqual(rescued["category_label_fa"], monitor.CATEGORY_LABEL_FA["intel"])
            self.assertEqual(rescued["translation_source"], "gemini")
            self.assertNotEqual(rescued["title_fa"], rescued["title"])
            self.assertTrue(rescued["claim_id"].startswith("clm_"))  # editorial layer ran
            self.assertEqual(rescued["author_handle"], "kann_news")

            self.assertEqual(len(rescue_calls), 1)
            self.assertEqual(len(translation_calls), 1)

            ft = stats["filter_telemetry"]
            self.assertEqual(ft["evaluated_this_run"], 4)
            self.assertEqual(ft["keyword_kept"], 1)
            self.assertEqual(ft["keyword_dropped"], 3)
            self.assertEqual(ft["t1_t2_dropped_candidates"], 2)
            self.assertEqual(ft["ai_rescue_checked"], 2)
            self.assertEqual(ft["ai_rescue_kept"], 1)
            self.assertEqual(ft["ai_rescue_kept_fresh"], 1)
            self.assertEqual(ft["ai_rescue_kept_cached"], 0)
            self.assertEqual(ft["ai_rescue_cached_skips"], 0)
            self.assertEqual(ft["ai_rescue_model_used"], "gemini-3.8-flash")
            self.assertEqual(ft["ai_rescue_errors"], [])
            self.assertTrue(ft["ai_rescue_enabled"])
            self.assertIn("ai_rescue", cache)
            self.assertEqual(len(cache["ai_rescue"]["entries"]), 2)

            # ---- Run 2: everything cached -> zero HTTP/Gemini calls, rescue survives ----
            with mock.patch.object(monitor, "DATA_DIR", tmp), \
                 mock.patch.object(monitor, "ASSETS_DIR", tmp / "assets"), \
                 mock.patch.object(monitor, "fetch_x_free_search", return_value=(fetched, free_status)), \
                 mock.patch.object(monitor, "http_get", side_effect=AssertionError("no network")), \
                 mock.patch.object(monitor, "http_post_json", side_effect=AssertionError("no API call expected")), \
                 mock.patch.dict(os.environ, {}, clear=False) as env:
                env.pop("X_BEARER_TOKEN", None)
                env.pop("X_COOKIES_JSON", None)
                env["GEMINI_API_KEY"] = self.KEY
                env.pop("GROQ_API_KEY", None)
                with mock.patch("builtins.print"):
                    rc2 = monitor.run(monitor.parse_args([]))
            self.assertEqual(rc2, 0)
            feed2 = json.loads((tmp / "feed.json").read_text(encoding="utf-8"))
            stats2 = json.loads((tmp / "stats.json").read_text(encoding="utf-8"))
            ids2 = {it["id"] for it in feed2["items"]}
            self.assertIn(rescued_id, ids2)
            self.assertEqual(feed2["total_items"], 2)
            rescued2 = next(it for it in feed2["items"] if it["id"] == rescued_id)
            self.assertEqual(rescued2["filter_source"], "ai_rescue")
            ft2 = stats2["filter_telemetry"]
            self.assertEqual(ft2["ai_rescue_checked"], 0)
            self.assertEqual(ft2["ai_rescue_cached_skips"], 2)
            self.assertEqual(ft2["ai_rescue_kept"], 1)
            self.assertEqual(ft2["ai_rescue_kept_cached"], 1)
            self.assertEqual(ft2["ai_rescue_kept_fresh"], 0)
            self.assertEqual(ft2["ai_rescue_errors"], [])
            self.assertEqual(stats2["translation"]["untranslated_items"], 0)


if __name__ == "__main__":
    unittest.main()
