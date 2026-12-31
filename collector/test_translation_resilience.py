#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for the hardened free-translation layer and the automatic backfill pass.

Covers:
  * exponential backoff + jitter on HTTP 429 / 5xx before rotating providers;
  * provider rotation and per-run cooldown when every provider is rate-limited;
  * rejection of partially-untranslated (Hebrew-left) output;
  * batch chunking so fewer requests are sent;
  * automatic backfill of previously `untranslated` items in feed.json with a
    bounded per-run cap, cache-first resolution, and a second run finishing the rest;
  * `--backfill-only` CLI mode.

Run:  python3 -m unittest discover -s collector -p "test_*.py" -v
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

COLLECTOR_DIR = Path(__file__).resolve().parent
if str(COLLECTOR_DIR) not in sys.path:
    sys.path.insert(0, str(COLLECTOR_DIR))

import monitor  # noqa: E402


def _base_cfg(**tier2_overrides):
    cfg = json.loads((COLLECTOR_DIR / "sources_config.json").read_text(encoding="utf-8"))
    tier2 = dict(cfg["translation"]["tier2"])
    tier2.update({
        "sleep_seconds": 0,
        "backoff_base_seconds": 0.01,
        "backoff_max_seconds": 0.05,
        "backoff_jitter_seconds": 0.0,
        "max_retries_per_provider": 2,
        "provider_cooldown_seconds": 60,
    })
    tier2.update(tier2_overrides)
    cfg["translation"]["tier2"] = tier2
    return cfg


def _http_429(url="https://example.invalid"):
    return urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)


def _http_500(url="https://example.invalid"):
    return urllib.error.HTTPError(url, 500, "Internal Server Error", {}, None)


def _qs(url):
    return urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)


def _fake_fa(text: str, idx: int = 0) -> str:
    """Deterministic Hebrew-free Persian placeholder for a source text."""
    return f"ترجمه فارسی آزمایشی {idx}"


class TranslatorBackoffTests(unittest.TestCase):
    def test_429_on_first_provider_backs_off_then_rotates(self):
        cfg = _base_cfg(endpoints=["google_gtx_batch", "clients5_batch"])
        tr = monitor.Translator(cfg, {"schema": 1, "entries": {}})
        calls = []
        sleeps = []

        def fake_get(url, timeout, ua, headers=None):
            calls.append(url)
            if "translate.googleapis.com" in url:
                raise _http_429(url)
            qs = _qs(url).get("q", [])
            return json.dumps([f"سلام دنیا {i}" for i in range(len(qs))]).encode("utf-8")

        with mock.patch.object(monitor, "http_get", side_effect=fake_get), \
             mock.patch.object(monitor.time, "sleep", side_effect=lambda s: sleeps.append(s)):
            tr.translate_missing(["שלום עולם"])

        self.assertEqual(tr.failed_this_run, 0)
        entry = tr.lookup("שלום עולם")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["fa"], "سلام دنیا 0")
        self.assertEqual(entry["src"], "google_free")
        self.assertIn("clients5_batch", tr.provider_used_this_run)
        self.assertNotIn("google_gtx_batch", tr.provider_used_this_run)
        # 3 attempts against the 429 provider (1 + 2 retries), then 1 request to the fallback
        gtx_calls = [c for c in calls if "translate.googleapis.com" in c]
        self.assertEqual(len(gtx_calls), 3)
        self.assertEqual(sum(1 for c in calls if "clients5.google.com" in c), 1)
        # exponential backoff delays 0.01 then 0.02 (no jitter)
        backoff_sleeps = [round(s, 4) for s in sleeps if s > 0]
        self.assertEqual(backoff_sleeps[:2], [0.01, 0.02])

    def test_all_providers_429_fails_gracefully_and_cools_down(self):
        cfg = _base_cfg(endpoints=["google_gtx_batch", "clients5_batch", "google_gtx_single"])
        tr = monitor.Translator(cfg, {"schema": 1, "entries": {}})
        calls = []

        def fake_get(url, timeout, ua, headers=None):
            calls.append(url)
            raise _http_429(url)

        with mock.patch.object(monitor, "http_get", side_effect=fake_get), \
             mock.patch.object(monitor.time, "sleep", lambda s: None):
            tr.translate_missing(["טקסט ראשון"])
            first_round = len(calls)
            self.assertEqual(tr.failed_this_run, 1)
            self.assertEqual(tr.cache, {})
            # 3 providers x 3 attempts, then all are put in cooldown
            self.assertEqual(first_round, 9)
            tr.translate_missing(["טקסט שני"])
            self.assertEqual(tr.failed_this_run, 2)
            # cooldown prevents hammering the rate-limited providers again this run
            self.assertEqual(len(calls), first_round)
        for name in ("google_gtx_batch", "clients5_batch", "google_gtx_single"):
            self.assertGreater(tr._provider_state[name]["cooldown_until"], 0)
        self.assertTrue(any("429" in e for e in tr.last_errors))

    def test_5xx_is_retried_and_succeeds(self):
        cfg = _base_cfg(endpoints=["google_gtx_batch"])
        tr = monitor.Translator(cfg, {"schema": 1, "entries": {}})
        state = {"n": 0}
        sleeps = []

        def fake_get(url, timeout, ua, headers=None):
            state["n"] += 1
            if state["n"] == 1:
                raise _http_500(url)
            qs = _qs(url).get("q", [])
            return json.dumps([_fake_fa(q) for q in qs]).encode("utf-8")

        with mock.patch.object(monitor, "http_get", side_effect=fake_get), \
             mock.patch.object(monitor.time, "sleep", side_effect=lambda s: sleeps.append(s)):
            tr.translate_missing(["פיגוע באיראן"])

        self.assertEqual(state["n"], 2)
        self.assertEqual(tr.failed_this_run, 0)
        self.assertIsNotNone(tr.lookup("פיגוע באיראן"))
        self.assertTrue(any(s > 0 for s in sleeps))

    def test_partial_hebrew_output_is_rejected_and_next_provider_used(self):
        cfg = _base_cfg(endpoints=["google_gtx_batch", "clients5_batch"])
        tr = monitor.Translator(cfg, {"schema": 1, "entries": {}})

        def fake_get(url, timeout, ua, headers=None):
            qs = _qs(url).get("q", [])
            if "translate.googleapis.com" in url:
                # half-translated output still carries Hebrew characters
                return json.dumps(["نبرد برای אבטחת נתניהו"] * len(qs)).encode("utf-8")
            return json.dumps(["نبرد برای امنیت نتانیاهو"] * len(qs)).encode("utf-8")

        with mock.patch.object(monitor, "http_get", side_effect=fake_get), \
             mock.patch.object(monitor.time, "sleep", lambda s: None):
            tr.translate_missing(["הקרב על אבטחת נתניהו"])

        entry = tr.lookup("הקרב על אבטחת נתניהו")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["fa"], "نبرد برای امنیت نتانیاهو")
        self.assertFalse(monitor.HEBREW_RE.search(entry["fa"]))
        self.assertIn("clients5_batch", tr.provider_used_this_run)
        self.assertNotIn("google_gtx_batch", tr.provider_used_this_run)

    def test_partial_hebrew_output_only_fails_honestly(self):
        cfg = _base_cfg(endpoints=["google_gtx_batch"])
        tr = monitor.Translator(cfg, {"schema": 1, "entries": {}})

        def fake_get(url, timeout, ua, headers=None):
            qs = _qs(url).get("q", [])
            return json.dumps(["نبرد برای אבטחת נתניהו"] * len(qs)).encode("utf-8")

        with mock.patch.object(monitor, "http_get", side_effect=fake_get), \
             mock.patch.object(monitor.time, "sleep", lambda s: None):
            tr.translate_missing(["הקרב על אבטחת נתניהו"])

        self.assertIsNone(tr.lookup("הקרב על אבטחת נתניהו"))
        self.assertEqual(tr.failed_this_run, 1)

    def test_batch_chunking_sends_fewer_requests(self):
        cfg = _base_cfg(endpoints=["google_gtx_batch"], batch_max_items=10, batch_max_chars=1500)
        tr = monitor.Translator(cfg, {"schema": 1, "entries": {}})
        calls = []

        def fake_get(url, timeout, ua, headers=None):
            calls.append(url)
            qs = _qs(url).get("q", [])
            return json.dumps([_fake_fa(q, i) for i, q in enumerate(qs)]).encode("utf-8")

        texts = [f"טקסט מספר {i} על איראן" for i in range(25)]
        with mock.patch.object(monitor, "http_get", side_effect=fake_get), \
             mock.patch.object(monitor.time, "sleep", lambda s: None):
            tr.translate_missing(texts)

        self.assertEqual(len(calls), 3)  # 10 + 10 + 5
        self.assertEqual(tr.failed_this_run, 0)
        self.assertEqual(len([t for t in texts if tr.lookup(t)]), 25)


def _make_prev_item(key: str, title: str, summary: str, priority: str = "high", untranslated: bool = True):
    now = datetime.now(timezone.utc)
    item = monitor.make_item(
        prefix="x",
        key=key,
        title=title,
        summary=summary,
        source_name="@kann_news",
        source_type="x",
        url=f"https://x.com/kann_news/status/{key}",
        published=now - timedelta(hours=1),
        is_video=True,
    )
    item.pop("_published_dt", None)
    item.pop("_views", None)
    item["first_seen_at"] = monitor.iso_utc(now - timedelta(hours=1))
    item["category"] = "iran"
    item["priority"] = priority
    item["priority_score"] = 5
    item["matched_keywords"] = ["איראן"]
    item["title_fa"] = title if untranslated else "ترجمه قبلی"
    item["summary_fa"] = summary if untranslated else "خلاصه قبلی"
    item["translation_source"] = "untranslated" if untranslated else "google_free"
    return item


def _fake_http_for_batch(url, timeout, ua, headers=None):
    qs = _qs(url).get("q", [])
    if "translate_a/single" in url:
        pair = qs[0] if qs else ""
        return json.dumps([[[_fake_fa(pair), pair, None, None, 3]]]).encode("utf-8")
    return json.dumps([_fake_fa(q) for q in qs if q]).encode("utf-8")


class BackfillPipelineTests(unittest.TestCase):
    def _run_once(self, tmp: Path, cfg: dict, fetch_mock):
        with mock.patch.object(monitor, "DATA_DIR", tmp), \
             mock.patch.object(monitor, "CONFIG_PATH", cfg_path_factory(tmp, cfg)), \
             mock.patch.object(monitor, "fetch_x_free_search", fetch_mock), \
             mock.patch.object(monitor, "http_get", side_effect=_fake_http_for_batch), \
             mock.patch.object(monitor.time, "sleep", lambda s: None), \
             mock.patch.dict(os.environ, {}, clear=False) as env:
            env.pop("X_BEARER_TOKEN", None)
            env.pop("X_COOKIES_JSON", None)
            env.pop("GEMINI_API_KEY", None)
            env.pop("GROQ_API_KEY", None)
            with redirect_stdout(io.StringIO()):
                return monitor.run(monitor.parse_args([]))

    def test_backfill_retries_untranslated_items_with_bounded_cap(self):
        free_status = {
            "attempted": True, "queries_configured": 0, "queries_ok": 0,
            "engines": {}, "links_found": 0, "video_links_accepted": 0, "non_video_links_skipped": 0,
        }
        fetch_mock = mock.Mock(return_value=([], free_status))
        cfg = _base_cfg()
        cfg["translation"]["backfill_max_items_per_run"] = 2
        cfg["max_item_age_hours"] = 240

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            items = [
                _make_prev_item("1001", "תקיפה באיראן: דיווח ראשוני על שיגורים", "דיווח על תקיפה באיראן וטילים בליסטיים"),
                _make_prev_item("1002", "חיזבאללה בלבנון מאיים בתגובה", "חיזבאללה בלבנון הגיב לתקיפה"),
                _make_prev_item("1003", "מתקפת סייבר על מערכות בישראל", "מתקפת סייבר חמורה דווחה"),
                _make_prev_item("1004", "המוסד חשף רשת ריגול", "רשת ריגול של המוסד נחשפה", untranslated=False),
            ]
            # weak cached entry for 1004 would not be retried because it is clean; add a
            # partially-translated item 1005 whose cached fa still carries Hebrew
            item5 = _make_prev_item("1005", "צה״ל תקף משלוח אמצעי לחימה בלבנון", "גורם צבאי אישר את התקיפה בלבנון")
            items.append(item5)
            feed = {"items": items, "total_items": len(items)}
            (tmp / "feed.json").write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
            (tmp / "seen_ids.json").write_text(json.dumps({"ids": {it["id"]: monitor.iso_utc(datetime.now(timezone.utc)) for it in items}}), encoding="utf-8")

            weak_src = monitor.prepare_text(item5["title"])
            weak_fa = 'یک منبع نظامی تایید کرد: צה״ל תקף משלוח אמצעי לחימה בלבנון'
            cache = {
                "schema": 1,
                "entries": {
                    "dummy": {"fa": "x", "src": "google_free"},
                },
            }
            # real cache keys (needs Translator helpers)
            tr_tmp = monitor.Translator(cfg, cache)
            cache["entries"][tr_tmp.text_key(weak_src)] = {"fa": weak_fa, "src": "google_free", "at": monitor.iso_utc(datetime.now(timezone.utc))}
            # item 1004 is already translated and its valid cache entries exist
            for txt in (items[3]["title"], items[3]["summary"]):
                cache["entries"][tr_tmp.text_key(monitor.prepare_text(txt))] = {
                    "fa": "ترجمه قبلی", "src": "google_free", "at": monitor.iso_utc(datetime.now(timezone.utc)),
                }
            (tmp / "translations_cache.json").write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")

            # --- run 1: only 2 of the 4 candidates are retried (cap = 2) ---
            self.assertEqual(self._run_once(tmp, cfg, fetch_mock), 0)
            feed1 = json.loads((tmp / "feed.json").read_text(encoding="utf-8"))
            stats1 = json.loads((tmp / "stats.json").read_text(encoding="utf-8"))
            bf1 = stats1["translation"]["backfill"]
            self.assertEqual(bf1["candidates"], 4)  # 1001,1002,1003,1005
            self.assertEqual(bf1["selected_for_retry"], 2)
            self.assertEqual(bf1["deferred"], 2)
            self.assertEqual(bf1["remaining_after"], 2)
            self.assertEqual(stats1["translation"]["untranslated_items"], 2)
            by_id1 = {it["id"]: it for it in feed1["items"]}
            # the already-translated item stayed untouched and never hit the network
            self.assertEqual(by_id1[monitor.sha1_id("x", "1004")]["title_fa"], "ترجمه قبلی")
            translated_count1 = sum(1 for it in feed1["items"] if not monitor.translation_fields_untranslated(it))
            self.assertEqual(translated_count1, 3)  # 1004 + two backfilled

            # --- run 2: finishes the remaining two, untranslated becomes 0 ---
            self.assertEqual(self._run_once(tmp, cfg, fetch_mock), 0)
            feed2 = json.loads((tmp / "feed.json").read_text(encoding="utf-8"))
            stats2 = json.loads((tmp / "stats.json").read_text(encoding="utf-8"))
            bf2 = stats2["translation"]["backfill"]
            self.assertEqual(bf2["candidates"], 2)
            self.assertEqual(bf2["remaining_after"], 0)
            self.assertEqual(stats2["translation"]["untranslated_items"], 0)
            self.assertEqual(stats2["translation"]["items_with_untranslated_fields"], 0)
            self.assertEqual(stats2["translation"]["by_source_in_feed"].get("untranslated", 0), 0)
            for it in feed2["items"]:
                self.assertFalse(monitor.translation_fields_untranslated(it), it["id"])
                self.assertFalse(monitor.HEBREW_RE.search(it["title_fa"]), it["title_fa"])
                self.assertFalse(monitor.HEBREW_RE.search(it["summary_fa"]), it["summary_fa"])

    def test_cached_valid_translation_resolves_without_network_even_past_cap(self):
        free_status = {
            "attempted": True, "queries_configured": 0, "queries_ok": 0,
            "engines": {}, "links_found": 0, "video_links_accepted": 0, "non_video_links_skipped": 0,
        }
        fetch_mock = mock.Mock(return_value=([], free_status))
        cfg = _base_cfg()
        cfg["translation"]["backfill_max_items_per_run"] = 1
        cfg["max_item_age_hours"] = 240
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            a = _make_prev_item("2001", "תקיפה באיראן: דיווח נוסף", "פרטים נוספים על התקיפה באיראן")
            b = _make_prev_item("2002", "חיזבאללה מגיב במדיה", "חיזבאללה פרסם הודעה")
            c = _make_prev_item("2003", "מתקפת סייבר חדשה דווחה", "מתקפת סייבר על אתרים")
            (tmp / "feed.json").write_text(json.dumps({"items": [a, b, c], "total_items": 3}, ensure_ascii=False), encoding="utf-8")
            (tmp / "seen_ids.json").write_text(json.dumps({"ids": {}}), encoding="utf-8")
            # put valid cache entries for item c's title+summary (so it needs no network)
            cache = {"schema": 1, "entries": {}}
            tr_tmp = monitor.Translator(cfg, cache)
            for txt in (c["title"], c["summary"]):
                cache["entries"][tr_tmp.text_key(monitor.prepare_text(txt))] = {
                    "fa": "ترجمه از پیش موجود", "src": "google_free", "at": monitor.iso_utc(datetime.now(timezone.utc)),
                }
            (tmp / "translations_cache.json").write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")

            calls = {"n": 0}

            def counting_http(url, timeout, ua, headers=None):
                calls["n"] += 1
                return _fake_http_for_batch(url, timeout, ua, headers)

            with mock.patch.object(monitor, "DATA_DIR", tmp), \
                 mock.patch.object(monitor, "CONFIG_PATH", cfg_path_factory(tmp, cfg)), \
                 mock.patch.object(monitor, "fetch_x_free_search", fetch_mock), \
                 mock.patch.object(monitor, "http_get", side_effect=counting_http), \
                 mock.patch.object(monitor.time, "sleep", lambda s: None), \
                 mock.patch.dict(os.environ, {}, clear=False) as env:
                env.pop("X_BEARER_TOKEN", None)
                env.pop("X_COOKIES_JSON", None)
                env.pop("GEMINI_API_KEY", None)
                env.pop("GROQ_API_KEY", None)
                with redirect_stdout(io.StringIO()):
                    rc = monitor.run(monitor.parse_args([]))
            self.assertEqual(rc, 0)
            stats = json.loads((tmp / "stats.json").read_text(encoding="utf-8"))
            bf = stats["translation"]["backfill"]
            self.assertEqual(bf["candidates"], 3)
            self.assertEqual(bf["resolved_from_cache"], 1)
            self.assertEqual(bf["selected_for_retry"], 1)   # cap = 1 network retry
            self.assertEqual(bf["deferred"], 1)
            self.assertEqual(bf["remaining_after"], 1)
            # one batch request for the single selected item (title+summary in one chunk)
            self.assertEqual(calls["n"], 1)


def cfg_path_factory(tmp: Path, cfg: dict) -> Path:
    p = tmp / "_test_sources_config.json"
    p.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    return p


class BackfillOnlyModeTests(unittest.TestCase):
    def test_backfill_only_translates_feed_without_fetching(self):
        cfg = _base_cfg()
        cfg["translation"]["backfill_max_items_per_run"] = 30
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            it = _make_prev_item("3001", "הקרב על אבטחת נתניהו: האשמות חדשות", "ראש האופוזיציה מאשים את סביבת איזנקוט")
            feed = {"items": [it], "total_items": 1, "generated_at": monitor.iso_utc(datetime.now(timezone.utc))}
            (tmp / "feed.json").write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
            stats = {
                "total_items": 1,
                "by_translation_source": {"untranslated": 1},
                "translation": {"by_source_in_feed": {"untranslated": 1}, "errors": []},
            }
            (tmp / "stats.json").write_text(json.dumps(stats, ensure_ascii=False), encoding="utf-8")
            with mock.patch.object(monitor, "DATA_DIR", tmp), \
                 mock.patch.object(monitor, "CONFIG_PATH", cfg_path_factory(tmp, cfg)), \
                 mock.patch.object(monitor, "http_get", side_effect=_fake_http_for_batch), \
                 mock.patch.object(monitor.time, "sleep", lambda s: None), \
                 mock.patch.object(monitor, "fetch_x_free_search", side_effect=AssertionError("no fetch in backfill-only")):
                with redirect_stdout(io.StringIO()):
                    rc = monitor.run_backfill_only(monitor.parse_args(["--backfill-only"]))
            self.assertEqual(rc, 0)
            feed2 = json.loads((tmp / "feed.json").read_text(encoding="utf-8"))
            stats2 = json.loads((tmp / "stats.json").read_text(encoding="utf-8"))
            item2 = feed2["items"][0]
            self.assertEqual(item2["translation_source"], "google_free")
            self.assertFalse(monitor.HEBREW_RE.search(item2["title_fa"]))
            self.assertFalse(monitor.HEBREW_RE.search(item2["summary_fa"]))
            self.assertEqual(stats2["translation"]["untranslated_items"], 0)
            self.assertEqual(stats2["translation"]["items_with_untranslated_fields"], 0)
            self.assertEqual(stats2["by_translation_source"], {"google_free": 1})
            self.assertEqual(stats2["translation"]["by_source_in_feed"], {"google_free": 1})
            self.assertEqual(stats2["translation"]["backfill"]["candidates"], 1)
            self.assertEqual(stats2["translation"]["backfill"]["translated_this_run"], 1)
            self.assertTrue((tmp / "translations_cache.json").exists())


class GeminiTierTests(unittest.TestCase):
    """Tier-1 Gemini tests: active model name, safe error snippets, 404 fallback."""

    KEY = "AIzaTESTKEY_0123456789abcdef"

    def _tr(self):
        cfg = _base_cfg()
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": self.KEY, "GROQ_API_KEY": ""}, clear=False):
            tr = monitor.Translator(cfg, {"schema": 1, "entries": {}})
            # __init__ already captured the env key; restore after patch exits
            tr.gemini_key = self.KEY
        return tr

    @staticmethod
    def _http_error(url, code, body):
        return urllib.error.HTTPError(url, code, "Not Found", {}, io.BytesIO(body.encode("utf-8")))

    @staticmethod
    def _ok_response(items):
        return {
            "candidates": [{
                "finishReason": "STOP",
                "content": {"parts": [{"text": json.dumps({"items": items}, ensure_ascii=False)}]},
            }],
        }

    def test_config_uses_active_stable_flash_model(self):
        cfg = json.loads((COLLECTOR_DIR / "sources_config.json").read_text(encoding="utf-8"))
        t1 = cfg["translation"]["tier1"]
        self.assertEqual(t1["gemini_model"], "gemini-3.8-flash")
        self.assertEqual(t1.get("gemini_fallback_model"), "gemini-3.6-flash")
        self.assertEqual(t1.get("gemini_thinking_level"), "LOW")
        self.assertNotIn("2.0-flash", json.dumps(t1))

    def test_success_uses_configured_model_with_key_in_header_only(self):
        tr = self._tr()
        seen = {}

        def fake_post(url, payload, timeout, headers=None):
            seen["url"] = url
            seen["headers"] = headers or {}
            seen["timeout"] = timeout
            seen["payload"] = payload
            return self._ok_response([{"id": 0, "title_fa": "ترجمه", "summary_fa": "خلاصه", "note_fa": "یادداشت", "claim_status_fa": "گزارش رسانه‌ای"}])

        with mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            res = tr._ai_batch([{"id": 0, "title": "כותרת", "summary": "תיאור", "category": "ایران", "source": "کان"}])

        self.assertIsInstance(res, list)
        self.assertEqual(res[0]["title_fa"], "ترجمه")
        self.assertIn("/models/gemini-3.8-flash:generateContent", seen["url"])
        self.assertNotIn("key=", seen["url"])
        self.assertNotIn(self.KEY, seen["url"])
        self.assertEqual(seen["headers"].get("x-goog-api-key"), self.KEY)
        gen_cfg = seen["payload"]["generationConfig"]
        self.assertEqual(gen_cfg.get("thinkingConfig"), {"thinkingLevel": "LOW"})
        self.assertEqual(gen_cfg.get("responseMimeType"), "application/json")
        self.assertNotIn("temperature", gen_cfg)
        self.assertEqual(seen["timeout"], 90)
        self.assertEqual(tr.ai_model_used, "gemini-3.8-flash")
        self.assertEqual(tr.last_errors, [])

    def test_timeout_on_primary_falls_back_to_secondary_model(self):
        tr = self._tr()
        called = []

        def fake_post(url, payload, timeout, headers=None):
            called.append(url)
            if "gemini-3.8-flash" in url:
                raise TimeoutError("The read operation timed out")
            return self._ok_response([{"id": 0, "title_fa": "ترجمه", "summary_fa": "خلاصه", "note_fa": "", "claim_status_fa": "مصاحبه"}])

        with mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            res = tr._ai_batch([{"id": 0, "title": "כותרת", "summary": "", "category": "", "source": ""}])

        self.assertEqual(len(called), 2)
        self.assertIn("gemini-3.6-flash", called[1])
        self.assertIsInstance(res, list)
        self.assertEqual(tr.ai_model_used, "gemini-3.6-flash")
        errs = " | ".join(tr.last_errors)
        self.assertIn("AI tier (gemini/gemini-3.8-flash) failed after", errs)
        self.assertIn("TimeoutError", errs)
        self.assertIn("The read operation timed out", errs)

    def test_404_body_is_logged_sanitized_and_fallback_model_is_used(self):
        tr = self._tr()
        called = []

        def fake_post(url, payload, timeout, headers=None):
            called.append(url)
            if "gemini-3.8-flash" in url:
                body = json.dumps({"error": {"code": 404, "message": "models/gemini-3.8-flash is not found; ?key=" + self.KEY, "status": "NOT_FOUND"}})
                raise self._http_error(url, 404, body)
            return self._ok_response([{"id": 0, "title_fa": "ترجمه جایگزین", "summary_fa": "خلاصه", "note_fa": "", "claim_status_fa": "گزارش رسانه‌ای"}])

        with mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            res = tr._ai_batch([{"id": 0, "title": "כותרת", "summary": "", "category": "", "source": ""}])

        self.assertEqual(len(called), 2)
        self.assertIn("gemini-3.8-flash", called[0])
        self.assertIn("gemini-3.6-flash", called[1])
        self.assertIsInstance(res, list)
        self.assertEqual(res[0]["title_fa"], "ترجمه جایگزین")
        self.assertEqual(tr.ai_model_used, "gemini-3.6-flash")
        errs = " | ".join(tr.last_errors)
        self.assertIn("AI tier (gemini/gemini-3.8-flash) failed", errs)
        self.assertIn("NOT_FOUND", errs)
        self.assertIn("HTTP 404", errs)
        self.assertNotIn(self.KEY, errs)
        self.assertNotIn("key=" + self.KEY, errs)

    def test_persistent_404_without_fallback_is_reported_once(self):
        tr = self._tr()
        tr.tcfg["tier1"]["gemini_fallback_model"] = ""

        def fake_post(url, payload, timeout, headers=None):
            raise self._http_error(url, 404, '{"error":{"message":"Model not found"}}')

        with mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            self.assertIsNone(tr._ai_batch([{"id": 0, "title": "כותרת", "summary": "", "category": "", "source": ""}]))

        self.assertEqual(len(tr.last_errors), 1)
        self.assertIn("HTTP 404", tr.last_errors[0])
        self.assertIn("Model not found", tr.last_errors[0])

    def test_thought_parts_are_skipped_and_answer_text_is_parsed(self):
        tr = self._tr()
        answer = json.dumps({"items": [{"id": 0, "title_fa": "ترجمه", "summary_fa": "خلاصه", "note_fa": "", "claim_status_fa": "مصاحبه"}]}, ensure_ascii=False)
        resp = {
            "candidates": [{
                "finishReason": "STOP",
                "content": {"parts": [
                    {"text": "reasoning that should be ignored", "thought": True},
                    {"text": answer},
                ]},
            }],
        }
        with mock.patch.object(monitor, "http_post_json", return_value=resp):
            res = tr._ai_batch([{"id": 0, "title": "כותרת", "summary": "", "category": "", "source": ""}])
        self.assertIsInstance(res, list)
        self.assertEqual(res[0]["title_fa"], "ترجمه")
        self.assertEqual(tr.last_errors, [])

    def test_empty_text_response_logs_finish_reason(self):
        tr = self._tr()
        resp = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "thinking...", "thought": True}]}}]}
        with mock.patch.object(monitor, "http_post_json", return_value=resp):
            self.assertIsNone(tr._ai_batch([{"id": 0, "title": "כותרת", "summary": "", "category": "", "source": ""}]))
        self.assertTrue(any("returned empty text" in e and "MAX_TOKENS" in e for e in tr.last_errors), tr.last_errors)

    def test_error_sanitizer_redacts_keys_and_caps_length(self):
        raw = "  401    key=SECRET123&x=1  AIzaABCDEFGH12345  gsk_abcdefgh12345678  " + ("x" * 500)
        out = monitor.Translator._sanitize_error_text(raw, "SECRET123", limit=100)
        self.assertLessEqual(len(out), 100)
        self.assertNotIn("SECRET123", out)
        self.assertNotIn("AIzaABCDEFGH12345", out)
        self.assertNotIn("gsk_abcdefgh12345678", out)
        self.assertIn("key=***", out)

    def test_groq_http_error_includes_body_snippet(self):
        cfg = _base_cfg()
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": "gsk_abcdefgh12345678"}, clear=False):
            tr = monitor.Translator(cfg, {"schema": 1, "entries": {}})
            tr.groq_key = "gsk_abcdefgh12345678"

        def fake_post(url, payload, timeout, headers=None):
            raise self._http_error(url, 400, '{"error":{"message":"model_decommissioned gsk_abcdefgh12345678"}}')

        with mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            self.assertIsNone(tr._ai_batch([{"id": 0, "title": "כותרת", "summary": "", "category": "", "source": ""}]))
        errs = " | ".join(tr.last_errors)
        self.assertIn("AI tier (groq/llama-3.3-70b-versatile) failed", errs)
        self.assertIn("model_decommissioned", errs)
        self.assertNotIn("gsk_abcdefgh12345678", errs)


if __name__ == "__main__":
    unittest.main()
