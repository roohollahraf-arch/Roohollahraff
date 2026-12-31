#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit/simulation tests for collector/x_twikit.py (stdlib unittest only).

Run:  python3 -m unittest discover -s collector -p "test_*.py" -v

Simulates `twikit` with an in-memory fake Client that records every search
query, proving that `fetch_x_twikit`:
  * executes ALL Priority 1 (`from_t1_*`) batches FIRST, every run,
  * then rotating Priority 2 (`from_t2_*`) batches SECOND,
  * then the 4 lean broad Hebrew topic queries LAST,
  * keeps every batch query <= 480 chars with `filter:videos -is:retweet`,
  * covers 100% of active Priority 1 & Priority 2 accounts across 2 runs,
  * skips inactive accounts (@mossad_career, @ilanadayan1),
  * stops cleanly on 429 and advances the tier2 cursor only past completed batches.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path

COLLECTOR_DIR = Path(__file__).resolve().parent
if str(COLLECTOR_DIR) not in sys.path:
    sys.path.insert(0, str(COLLECTOR_DIR))

import x_twikit  # noqa: E402

COOKIES = json.dumps({"auth_token": "dummy", "ct0": "dummy"})
BROAD_IDS = ["tw_iran", "tw_conflict", "tw_resistance", "tw_internal"]


class TooManyRequests(Exception):
    """Fake 429 error (name contains 'toomany' -> detected by _is_rate_limit_error)."""


def make_item(**kw):
    return {
        "id": f"x_{kw.get('key', '0')}",
        "title": kw.get("title", ""),
        "summary": kw.get("summary", ""),
        "source_name": kw.get("source_name", ""),
        "source_type": kw.get("source_type", "x"),
        "url": kw.get("url", ""),
        "published_at": kw.get("published", None),
        "is_video": kw.get("is_video", True),
        "language": kw.get("language", "he"),
    }


def parse_date(value):
    if isinstance(value, datetime):
        return value
    return None


class FakeTwikitTwikit:
    """Fake `twikit` module: Client records queries and can raise 429 on demand."""

    def __init__(self, fail_predicate=None):
        self.calls = []
        self.fail_predicate = fail_predicate or (lambda q: False)

        outer = self

        class FakeClient:
            def __init__(self, lang="en-US"):
                self.lang = lang

            def set_cookies(self, cookies):
                self.cookies = cookies

            async def search_tweet(self, query, product, count=20):
                outer.calls.append(query)
                if outer.fail_predicate(query):
                    raise TooManyRequests("429 Too Many Requests")
                return []

        self.module = types.ModuleType("twikit")
        self.module.Client = FakeClient


class XTwikitTwoTierTests(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads((COLLECTOR_DIR / "sources_config.json").read_text(encoding="utf-8"))
        # no real sleeps in simulation
        self.cfg["x_twikit"]["sleep_between_queries_seconds"] = 0
        self.cfg["x_twikit"]["sleep_between_from_queries_seconds"] = 0
        self.cfg["x_twikit"]["max_results_per_query"] = 5
        self.sx = json.loads((COLLECTOR_DIR / "sources_x.json").read_text(encoding="utf-8"))

        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._orig_rot_path = x_twikit.ROTATION_STATE_PATH
        self._orig_stats_path = x_twikit.STATS_PATH
        x_twikit.ROTATION_STATE_PATH = self.tmp / "x_rotation_state.json"
        x_twikit.STATS_PATH = self.tmp / "stats.json"
        self._orig_twikit = sys.modules.get("twikit")

        # query -> id maps (from config)
        tw = self.cfg["x_twikit"]
        self.q2id = {}
        for b in tw["from_batches_tier1"] + tw["from_batches_tier2"]:
            self.q2id[b["query"]] = b["id"]
        for q in tw["queries"]:
            self.q2id[q["query"]] = q["id"]
        self.tier1_batches = tw["from_batches_tier1"]
        self.tier2_batches = tw["from_batches_tier2"]

    def tearDown(self):
        x_twikit.ROTATION_STATE_PATH = self._orig_rot_path
        x_twikit.STATS_PATH = self._orig_stats_path
        if self._orig_twikit is None:
            sys.modules.pop("twikit", None)
        else:
            sys.modules["twikit"] = self._orig_twikit
        self._tmp.cleanup()

    def _install_fake(self, fail_predicate=None):
        fake = FakeTwikitTwikit(fail_predicate)
        sys.modules["twikit"] = fake.module
        return fake

    def _run(self, fail_predicate=None):
        fake = self._install_fake(fail_predicate)
        items, status, errors = x_twikit.fetch_x_twikit(
            COOKIES, self.cfg, make_item=make_item, parse_date=parse_date
        )
        ids = [self.q2id.get(q, q) for q in fake.calls]
        return ids, status, errors, fake

    def _state(self):
        return json.loads(x_twikit.ROTATION_STATE_PATH.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------ #
    def test_source_bank_and_batch_invariants(self):
        self.assertEqual(self.sx["total"], 163)
        self.assertEqual(self.sx["tier1_count"], 57)
        self.assertEqual(self.sx["tier2_count"], 106)
        accounts = self.sx["accounts"]
        self.assertEqual(len(accounts), 163)
        handles = [a["handle"].lower() for a in accounts]
        self.assertEqual(len(set(handles)), 163, "duplicate handles")

        standard = {"handle", "name", "url", "source_type", "focus", "affiliation",
                    "status", "last_checked", "relevance", "video_history",
                    "category", "search_url_x", "priority_tier", "sub_category"}
        for a in accounts:
            self.assertTrue(standard.issubset(a.keys()), a.get("handle"))
            self.assertIn(a["priority_tier"], (1, 2))

        t1 = [a for a in accounts if a["priority_tier"] == 1]
        t2 = [a for a in accounts if a["priority_tier"] == 2]
        self.assertEqual((len(t1), len(t2)), (57, 106))

        active1 = {a["handle"].lower() for a in t1 if x_twikit.is_active_account(a)}
        active2 = {a["handle"].lower() for a in t2 if x_twikit.is_active_account(a)}
        self.assertEqual(len(active1), 56)   # 57 - @mossad_career (غیرفعال)
        self.assertEqual(len(active2), 105)  # 106 - @ilanadayan1 (تقریباً غیرفعال)
        self.assertNotIn("mossad_career", active1)
        self.assertNotIn("ilanadayan1", active2)
        self.assertIn("mossad_career", handles)  # still in sources_x.json, flagged inactive
        self.assertIn("mossad_career", {a["handle"].lower() for a in t1 if not x_twikit.is_active_account(a)})
        # low-activity accounts stay in active polling
        self.assertIn("nivraskin", active2)

        tiers = x_twikit.load_tier_batches(self.cfg)
        b1, b2 = tiers["tier1"], tiers["tier2"]
        self.assertEqual(len(b1), 3)
        self.assertEqual(len(b2), 5)

        covered1 = [h.lower() for b in b1 for h in b["handles"]]
        covered2 = [h.lower() for b in b2 for h in b["handles"]]
        self.assertEqual(len(covered1), len(set(covered1)))
        self.assertEqual(len(covered2), len(set(covered2)))
        self.assertEqual(set(covered1), active1)
        self.assertEqual(set(covered2), active2)
        self.assertFalse(set(covered1) & set(covered2))

        max_len = 0
        for b in b1 + b2:
            self.assertLessEqual(len(b["query"]), 480, b["id"])
            self.assertEqual(len(b["query"]), b["chars"])
            self.assertTrue(b["query"].startswith("(from:"))
            self.assertTrue(b["query"].endswith(" filter:videos -is:retweet"))
            max_len = max(max_len, len(b["query"]))
        self.assertEqual(max_len, 438)  # longest tier2 batch

        # lean broad set = 4 queries; total per run = 3 + 3 + 4 = 10
        self.assertEqual([q["id"] for q in self.cfg["x_twikit"]["queries"]], BROAD_IDS)
        self.assertEqual(self.cfg["x_twikit"]["tier2_batches_per_run"], 3)

    def test_load_tier_batches_fallback_rebuilds_same_tiers(self):
        cfg2 = copy.deepcopy(self.cfg)
        cfg2["x_twikit"].pop("from_batches_tier1")
        cfg2["x_twikit"].pop("from_batches_tier2")
        tiers = x_twikit.load_tier_batches(cfg2)
        self.assertEqual(len(tiers["tier1"]), 3)
        self.assertEqual(len(tiers["tier2"]), 5)
        self.assertEqual(
            [h.lower() for b in tiers["tier1"] for h in b["handles"]],
            [h.lower() for b in self.tier1_batches for h in b["handles"]],
        )
        self.assertEqual(
            [h.lower() for b in tiers["tier2"] for h in b["handles"]],
            [h.lower() for b in self.tier2_batches for h in b["handles"]],
        )

    def test_fetch_order_tier1_first_then_tier2_then_broad_and_two_run_coverage(self):
        # ---- Run 1 ----
        ids1, status, errors, _ = self._run()
        self.assertEqual(status, "ok")
        self.assertEqual(len(ids1), 10)
        self.assertEqual(ids1[0:3], ["from_t1_01", "from_t1_02", "from_t1_03"])
        self.assertEqual(ids1[3:6], ["from_t2_01", "from_t2_02", "from_t2_03"])
        self.assertEqual(ids1[6:10], BROAD_IDS)

        st1 = self._state()
        self.assertEqual(st1["version"], 2)
        self.assertEqual(st1["sequence"], 1)
        self.assertEqual(st1["runs"], 1)
        self.assertEqual(st1["tier1_batch_count"], 3)
        self.assertEqual(st1["tier2_batch_count"], 5)
        self.assertEqual(st1["tier2_batches_per_run"], 3)
        self.assertEqual(st1["tier2_cursor"], 3)
        self.assertEqual(st1["cursor"], 3)
        self.assertEqual(st1["queries_per_run"], 10)
        self.assertEqual(st1["handles_total"], 161)
        self.assertEqual(st1["tier1_handles_total"], 56)
        self.assertEqual(st1["tier2_handles_total"], 105)
        self.assertEqual(st1["last_tier1_ids"], ["from_t1_01", "from_t1_02", "from_t1_03"])
        self.assertEqual(st1["last_tier2_selected_ids"], ["from_t2_01", "from_t2_02", "from_t2_03"])
        self.assertEqual(st1["last_tier2_completed_ids"], ["from_t2_01", "from_t2_02", "from_t2_03"])
        self.assertEqual(st1["last_broad_ids"], BROAD_IDS)
        self.assertFalse(st1["last_rate_limited"])

        # ---- Run 2: tier1 again first (all 3), tier2 continues from cursor 3 ----
        ids2, status2, errors2, _ = self._run()
        self.assertEqual(status2, "ok")
        self.assertEqual(len(ids2), 10)
        self.assertEqual(ids2[0:3], ["from_t1_01", "from_t1_02", "from_t1_03"])
        self.assertEqual(ids2[3:6], ["from_t2_04", "from_t2_05", "from_t2_01"])
        self.assertEqual(ids2[6:10], BROAD_IDS)
        st2 = self._state()
        self.assertEqual(st2["sequence"], 2)
        self.assertEqual(st2["runs"], 2)
        self.assertEqual(st2["tier2_cursor"], 1)  # (3 + 3) % 5

        # 100% coverage of active accounts across 2 runs
        run1_t2 = {i for i in ids1[3:6]}
        run2_t2 = {i for i in ids2[3:6]}
        self.assertEqual(run1_t2 | run2_t2, {b["id"] for b in self.tier2_batches})
        covered2 = {h.lower() for bid in (run1_t2 | run2_t2)
                    for b in self.tier2_batches if b["id"] == bid for h in b["handles"]}
        covered1 = {h.lower() for b in self.tier1_batches for h in b["handles"]}
        self.assertEqual(len(covered2), 105)  # all active Priority 2
        self.assertEqual(len(covered1), 56)   # all active Priority 1, every run

    def test_429_during_tier2_stops_gracefully_and_resumes_from_consumed_cursor(self):
        fail_q = next(b["query"] for b in self.tier2_batches if b["id"] == "from_t2_02")
        ids1, status, errors, _ = self._run(fail_predicate=lambda q: q == fail_q)
        self.assertEqual(status, "ok")  # tier1 + t2_01 succeeded
        self.assertEqual(ids1, ["from_t1_01", "from_t1_02", "from_t1_03", "from_t2_01", "from_t2_02"])
        self.assertTrue(any("429" in e for e in errors), errors)
        self.assertTrue(any("429 hit" in e and "Tier-2" in e for e in errors), errors)
        st1 = self._state()
        self.assertEqual(st1["tier2_cursor"], 1)  # only from_t2_01 consumed
        self.assertEqual(st1["last_tier2_completed_ids"], ["from_t2_01"])
        self.assertEqual(st1["last_tier1_ids"], ["from_t1_01", "from_t1_02", "from_t1_03"])
        self.assertFalse(st1["last_broad_ids"])
        self.assertTrue(st1["last_rate_limited"])

        # next run resumes at from_t2_02 (not skipping the failed batch)
        ids2, status2, errors2, _ = self._run()
        self.assertEqual(status2, "ok")
        self.assertEqual(ids2[0:3], ["from_t1_01", "from_t1_02", "from_t1_03"])
        self.assertEqual(ids2[3:6], ["from_t2_02", "from_t2_03", "from_t2_04"])
        self.assertEqual(ids2[6:10], BROAD_IDS[:4])
        self.assertEqual(self._state()["tier2_cursor"], 4)  # (1 + 3) % 5

    def test_429_during_tier1_stops_immediately_and_keeps_cursor(self):
        fail_q = next(b["query"] for b in self.tier1_batches if b["id"] == "from_t1_02")
        ids1, status, errors, _ = self._run(fail_predicate=lambda q: q == fail_q)
        self.assertEqual(status, "ok")  # from_t1_01 succeeded
        self.assertEqual(ids1, ["from_t1_01", "from_t1_02"])  # no tier2, no broad after 429
        self.assertTrue(any("priority-1 first" in e for e in errors), errors)
        st1 = self._state()
        self.assertEqual(st1["tier2_cursor"], 0)
        self.assertEqual(st1["last_tier1_ids"], ["from_t1_01"])
        self.assertEqual(st1["last_tier2_completed_ids"], [])
        self.assertEqual(st1["last_broad_ids"], [])
        self.assertTrue(st1["last_rate_limited"])

        # next run starts again at tier1 first, then tier2 from cursor 0
        ids2, status2, _, _ = self._run()
        self.assertEqual(status2, "ok")
        self.assertEqual(ids2[0:3], ["from_t1_01", "from_t1_02", "from_t1_03"])
        self.assertEqual(ids2[3:6], ["from_t2_01", "from_t2_02", "from_t2_03"])
        self.assertEqual(ids2[6:10], BROAD_IDS)

    def test_load_rotation_state_prefers_committed_stats_mirror(self):
        ids1, _, _, _ = self._run()
        state = self._state()
        # simulate a fresh runner: rotation file gone, stats.json mirror committed
        x_twikit.ROTATION_STATE_PATH = self.tmp / "missing_rotation.json"
        (self.tmp / "stats.json").write_text(
            json.dumps({"x_twikit_rotation": dict(state, sequence=5, runs=5)}), encoding="utf-8"
        )
        loaded = x_twikit.load_rotation_state(5, 3, 3)
        self.assertEqual(loaded["sequence"], 5)
        self.assertEqual(loaded["tier2_cursor"], 3)
        self.assertEqual(loaded["tier2_batch_count"], 5)
        self.assertEqual(loaded["tier1_batch_count"], 3)

    def test_stale_v1_rotation_state_is_ignored(self):
        (self.tmp / "x_rotation_state.json").write_text(json.dumps({
            "version": 1, "cursor": 1, "batch_count": 8, "batches_per_run": 3,
            "sequence": 11, "runs": 11, "handles_total": 161,
        }), encoding="utf-8")
        loaded = x_twikit.load_rotation_state(5, 3, 3)
        self.assertEqual(loaded["version"], 2)
        self.assertEqual(loaded["tier2_cursor"], 0)
        self.assertEqual(loaded["sequence"], 0)


class RawQueryClient:
    """Fake twikit Client for _twikit_query: gql_get (SearchByRawQuery) + search_tweet."""

    def __init__(self, gql_response=None, gql_error=None, search_result=None, search_error=None):
        self.gql_calls = []
        self.search_calls = []
        self.gql_response = gql_response
        self.gql_error = gql_error
        self.search_result = search_result if search_result is not None else []
        self.search_error = search_error
        outer = self

        class FakeGQL:
            async def gql_get(self, url, variables, features):
                outer.gql_calls.append((url, variables))
                if outer.gql_error is not None:
                    raise outer.gql_error
                return outer.gql_response, None

        self.gql = FakeGQL()

    async def search_tweet(self, query, product, count=20):
        self.search_calls.append(query)
        if self.search_error is not None:
            raise self.search_error
        return list(self.search_result)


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


def _search_raw_response(tweet_id="1234567890", video=True):
    media = ([{"type": "video", "media_url_https": "https://pbs.twimg.com/x.jpg",
               "video_info": {"duration_millis": 65000}}] if video else [])
    node = {"result": {
        "rest_id": tweet_id,
        "id": "VHdlZXQ6MTIzNDU2Nzg5MA==",
        "details": {"full_text": "כותרת\nגוף", "created_at_ms": 1767170000000},
        "legacy": {"lang": "he", "entities": {"media": []}},
        "media_entities2": media,
        "core": {"user_results": {"result": {"core": {"screen_name": "test_user", "name": "Test User"}}}},
    }}
    return {"data": {"search_by_raw_query": {"search_timeline": {"timeline": {"instructions": [
        {"type": "TimelineAddEntries", "entries": [
            {"entryId": "tweet-1", "content": {"itemContent": {"tweet_results": node}}}
        ]}
    ]}}}}}


def _install_fake_twikit_submodules():
    """Provide twikit.constants/utils/tweet submodules for _search_by_raw_query."""
    pkg = sys.modules.get("twikit")
    if pkg is None:
        pkg = types.ModuleType("twikit")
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


class XTwikitRawQueryTests(unittest.TestCase):
    """Regression tests for 2026-12-31 silent-zero bug.

    twikit's search_tweet started returning an empty Result with no exception
    (SearchTimeline HTTP 200, entryId-less new shape), so the old
    NotFound-only fallback to SearchByRawQuery never ran and every query
    reported status=ok with 0 tweets.  _twikit_query must now use
    SearchByRawQuery first and only fall back to search_tweet if it fails.
    """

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

    def test_raw_query_used_first_and_returns_tweets(self):
        import asyncio
        client = RawQueryClient(gql_response=_search_raw_response("987654321"))
        tweets, diag = asyncio.run(x_twikit._twikit_query(client, "(from:a OR from:b) filter:videos", 20))
        self.assertEqual([t.id for t in tweets], ["987654321"])
        self.assertEqual(diag, "")
        self.assertEqual(len(client.gql_calls), 1)
        self.assertIn("SearchByRawQuery", client.gql_calls[0][0])
        self.assertEqual(client.search_calls, [])  # twikit search_tweet not called
        hv, thumb, dur = x_twikit._extract_media(tweets[0])
        self.assertTrue(hv)
        self.assertEqual(dur, "1:05")

    def test_silent_empty_search_tweet_cannot_hide_results(self):
        # The old path: search_tweet returns [] with no error; raw query has data.
        import asyncio
        client = RawQueryClient(gql_response=_search_raw_response("111"), search_result=[])
        tweets, diag = asyncio.run(x_twikit._twikit_query(client, "q filter:videos", 20))
        self.assertEqual(len(tweets), 1)
        self.assertEqual(diag, "")

    def test_falls_back_to_search_tweet_when_raw_query_fails(self):
        import asyncio

        class NotFound(Exception):
            pass

        class Tw:
            id = "555"
            text = "x"
            lang = "he"
            user = None
            created_at = None
            _legacy = {}
            media = []

        tw = Tw()
        client = RawQueryClient(gql_error=NotFound("404"), search_result=[tw])
        tweets, diag = asyncio.run(x_twikit._twikit_query(client, "q", 20))
        self.assertEqual([t.id for t in tweets], ["555"])
        self.assertEqual(len(client.search_calls), 1)

    def test_429_from_raw_query_raises_rate_limit_hit(self):
        import asyncio

        class TooManyRequests(Exception):
            pass

        client = RawQueryClient(gql_error=TooManyRequests("429 Too Many Requests"))
        with self.assertRaises(x_twikit._RateLimitHit):
            asyncio.run(x_twikit._twikit_query(client, "q", 20))
        self.assertEqual(client.search_calls, [])

    def test_empty_raw_query_result_returns_diagnostic_note(self):
        import asyncio
        empty = {"data": {"search_by_raw_query": {"search_timeline": {"timeline": {"instructions": [
            {"type": "TimelineAddEntries", "entries": []}
        ]}}}}}
        client = RawQueryClient(gql_response=empty)
        tweets, diag = asyncio.run(x_twikit._twikit_query(client, "q", 20))
        self.assertEqual(tweets, [])
        self.assertTrue(diag and "nodes=0" in diag, diag)  # never silent again


if __name__ == "__main__":
    unittest.main(verbosity=2)
