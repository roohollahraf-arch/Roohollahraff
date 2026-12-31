#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests: the whole collector pipeline is 100% X-only (no YouTube).

Run:  python3 -m unittest discover -s collector -p "test_*.py" -v
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

COLLECTOR_DIR = Path(__file__).resolve().parent
if str(COLLECTOR_DIR) not in sys.path:
    sys.path.insert(0, str(COLLECTOR_DIR))

import candidate_sources as cs  # noqa: E402
import dedup  # noqa: E402
import monitor  # noqa: E402


class XOnlyConfigTests(unittest.TestCase):
    def test_config_has_no_youtube_sections(self):
        cfg = json.loads((COLLECTOR_DIR / "sources_config.json").read_text(encoding="utf-8"))
        self.assertNotIn("youtube_channels", cfg)
        self.assertNotIn("youtube_search", cfg)
        self.assertNotIn("youtube", cfg.get("priority_rules", {}).get("source_boost", {}))
        self.assertNotIn("youtube", json.dumps(cfg, ensure_ascii=False).lower())

    def test_sources_x_bank_is_intact_2_tier_163(self):
        sx = json.loads((COLLECTOR_DIR / "sources_x.json").read_text(encoding="utf-8"))
        accounts = sx.get("accounts", [])
        self.assertEqual(len(accounts), 163)
        tiers = {}
        for acc in accounts:
            tiers[acc.get("priority_tier")] = tiers.get(acc.get("priority_tier"), 0) + 1
        self.assertEqual(tiers.get(1), 57)
        self.assertEqual(tiers.get(2), 106)


class XOnlyCodeTests(unittest.TestCase):
    def test_monitor_has_no_youtube_fetchers(self):
        names = dir(monitor)
        for banned in ("fetch_youtube_source", "fetch_youtube_search", "parse_youtube_feed",
                       "parse_youtube_search_page", "youtube_music_reason"):
            self.assertNotIn(banned, names)
        src = Path(monitor.__file__).read_text(encoding="utf-8").lower()
        self.assertNotIn("youtube", src)

    def test_mission_filter_rejects_non_x_sources(self):
        base = {
            "title": "תקיפה באיראן: דיווח ראשוני",
            "summary": "פרטים נוספים על התקיפה",
        }
        ok, _ = monitor.mission_filter_decision(dict(base, source_type="x"))
        self.assertTrue(ok)
        for st in ("youtube", "rss", "telegram", "web"):
            ok2, reason = monitor.mission_filter_decision(dict(base, source_type=st))
            self.assertFalse(ok2)
            self.assertIn("unsupported source_type", reason)

    def test_x_twikit_module_has_no_youtube_logic(self):
        src = (COLLECTOR_DIR / "x_twikit.py").read_text(encoding="utf-8").lower()
        self.assertNotIn("youtube", src)
        self.assertIn("searchbyrawquery", src)

    def test_dedup_and_candidates_have_no_youtube_logic(self):
        for mod in (dedup, cs):
            src = Path(mod.__file__).read_text(encoding="utf-8").lower()
            self.assertNotIn("youtube", src)


class XOnlyPipelineRunTests(unittest.TestCase):
    def test_run_collects_only_x_and_writes_x_only_stats(self):
        now = datetime.now(timezone.utc)
        item = monitor.make_item(
            prefix="x",
            key="1234567890123456789",
            title="תקיפה באיראן: דיווח ראשוני על שיגורים",
            summary="דיווח על תקיפה באיראן וטילים בליסטיים",
            source_name="@kann_news",
            source_type="x",
            url="https://x.com/kann_news/status/1234567890123456789",
            published=now,
            is_video=True,
        )
        item["_x_handle"] = "kann_news"
        item["_discovered_by"] = "x_free_search"

        free_status = {
            "attempted": True,
            "queries_configured": 1,
            "queries_ok": 1,
            "engines": {
                "duckduckgo_html": {"requests": 1, "ok": 1, "blocked": 0, "errors": 0, "links_found": 1, "last_error": None},
                "bing_rss": {"requests": 0, "ok": 0, "blocked": 0, "errors": 0, "links_found": 0, "last_error": None},
            },
            "links_found": 1,
            "video_links_accepted": 1,
            "non_video_links_skipped": 0,
        }

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            real_dump = monitor.dump_json
            real_load = monitor.load_json
            with mock.patch.object(monitor, "DATA_DIR", tmp), \
                 mock.patch.object(monitor, "ASSETS_DIR", tmp / "assets"), \
                 mock.patch.object(monitor, "fetch_x_free_search", return_value=([item], free_status)) as m_free, \
                 mock.patch.object(monitor, "http_get", side_effect=AssertionError("network must not be called")), \
                 mock.patch.dict(os.environ, {}, clear=False) as env:
                env.pop("X_BEARER_TOKEN", None)
                env.pop("X_COOKIES_JSON", None)
                env.pop("GEMINI_API_KEY", None)
                env.pop("GROQ_API_KEY", None)
                args = monitor.parse_args([])
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    rc = monitor.run(args)
            self.assertEqual(rc, 0)
            m_free.assert_called_once()

            feed = json.loads((tmp / "feed.json").read_text(encoding="utf-8"))
            stats = json.loads((tmp / "stats.json").read_text(encoding="utf-8"))
            cand = json.loads((tmp / "candidate_sources.json").read_text(encoding="utf-8"))

            self.assertEqual(len(feed["items"]), 1)
            self.assertEqual(feed["items"][0]["source_type"], "x")
            self.assertEqual(stats["by_source_type"], {"x": 1})
            self.assertEqual(stats["last_24h"]["by_source_type"], {"x": 1})
            self.assertEqual(stats["sources"]["by_kind_configured"].get("x_twikit"), 0)
            self.assertEqual(stats["sources"]["by_kind_configured"].get("x_free_search"), 1)
            self.assertNotIn("youtube", stats["sources"]["by_kind_ok"])
            self.assertNotIn("youtube", stats["sources"]["by_kind_configured"])
            self.assertNotIn("youtube", json.dumps(feed, ensure_ascii=False).lower())
            self.assertNotIn("youtube", json.dumps(stats, ensure_ascii=False).lower())
            self.assertNotIn("یوتیوب", json.dumps(feed, ensure_ascii=False))
            self.assertNotIn("یوتیوب", json.dumps(stats, ensure_ascii=False))
            for e in cand.get("entries", []):
                self.assertEqual(e.get("source_type"), "x")
                self.assertTrue(str(e.get("key", "")).startswith("x:"))


class XOnlyPublishedDataTests(unittest.TestCase):
    """The committed data files must contain zero YouTube items/keys."""

    def _check_json(self, path: Path):
        if not path.exists():
            self.skipTest(f"missing {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        blob = json.dumps(data, ensure_ascii=False).lower()
        self.assertNotIn("youtube", blob.replace("all in youtube", ""))
        if isinstance(data, dict) and "items" in data:
            for it in data["items"]:
                self.assertEqual(it.get("source_type"), "x")
            self.assertEqual(data.get("total_items"), len(data["items"]))
        if isinstance(data, dict) and "by_source_type" in data:
            self.assertEqual(set(data["by_source_type"].keys()) <= {"x"}, True)

    def test_committed_data_is_x_only(self):
        root = COLLECTOR_DIR.parent
        for rel in ("data/feed.json", "data/stats.json", "docs/data/feed.json",
                    "docs/data/stats.json", "app/app/src/main/assets/feed_snapshot.json"):
            self._check_json(root / rel)

    def test_legacy_youtube_asset_is_empty_stub(self):
        p = COLLECTOR_DIR.parent / "app" / "app" / "src" / "main" / "assets" / "sources_youtube.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data.get("total"), 0)
        self.assertEqual(data.get("channels"), [])


if __name__ == "__main__":
    unittest.main()
