#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for collector/candidate_sources.py (stdlib unittest only).

Run:  python3 -m unittest discover -s collector -p "test_*.py" -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

COLLECTOR_DIR = Path(__file__).resolve().parent
if str(COLLECTOR_DIR) not in sys.path:
    sys.path.insert(0, str(COLLECTOR_DIR))

import candidate_sources as cs  # noqa: E402


def x_item(item_id, handle, priority="critical", category="iran", title_fa="عنوان", status_id="1"):
    return {
        "id": item_id,
        "source_type": "x",
        "source_name": f"@{handle}",
        "url": f"https://x.com/{handle}/status/{status_id}",
        "priority": priority,
        "category": category,
        "title_fa": title_fa,
        "title": "כותרת",
        "published_at": "2026-12-29T06:00:00+00:00",
        "first_seen_at": "2026-12-29T06:01:00+00:00",
    }


def yt_item(item_id, channel_id, name, priority="high", category="conflict", title_fa="عنوان یوتیوب"):
    return {
        "id": item_id,
        "source_type": "youtube",
        "source_name": name,
        "channel_id": channel_id,
        "source_url": f"https://www.youtube.com/channel/{channel_id}",
        "url": f"https://www.youtube.com/watch?v={item_id}",
        "priority": priority,
        "category": category,
        "title_fa": title_fa,
        "title": "כותרת",
        "published_at": "2026-12-29T06:00:00+00:00",
        "first_seen_at": "2026-12-29T06:01:00+00:00",
    }


class CandidateSourcesTests(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads((COLLECTOR_DIR / "sources_config.json").read_text(encoding="utf-8"))
        self.sources_x = json.loads((COLLECTOR_DIR / "sources_x.json").read_text(encoding="utf-8"))
        self.known = cs.build_known_sets(self.cfg, self.sources_x)
        self.now = "2026-12-29T07:00:00+00:00"

    # (a) known handle from sources_x.json is skipped ---------------------------------
    def test_known_x_handle_is_skipped(self):
        known_handle = self.sources_x["accounts"][0]["handle"]
        # upper/lower case mix must still match
        items = [x_item("x_known1", known_handle.upper()), x_item("x_known2", known_handle.lower())]
        state = cs.update_state({"sequence": 0, "entries": []}, items, self.known, self.now)
        self.assertEqual(state["entries"], [])
        self.assertEqual(state["total_tracked"], 0)

    def test_known_youtube_channel_and_name_are_skipped(self):
        ch = self.cfg["youtube_channels"][0]
        # by channel_id
        items = [yt_item("yt_known1", ch["channel_id"], ch.get("name", ""))]
        # by normalized name only (no channel_id / source_url)
        no_id_item = yt_item("yt_known2", "", "  " + ch.get("name", "").upper() + "  ")
        no_id_item.pop("channel_id")
        no_id_item.pop("source_url")
        no_id_item["channel_id"] = ""
        items.append(no_id_item)
        state = cs.update_state({"sequence": 0, "entries": []}, items, self.known, self.now)
        self.assertEqual(state["entries"], [])

    # (b) same item_id is NOT double-counted across 2 runs -----------------------------
    def test_same_item_not_double_counted_across_runs(self):
        items = [x_item("x_dup1", "new_cand_h", priority="critical")]
        state1 = cs.update_state({"sequence": 0, "entries": []}, items, self.known, self.now)
        self.assertEqual(state1["entries"][0]["count"], 1)
        state2 = cs.update_state(state1, items, self.known, self.now)
        e = state2["entries"][0]
        self.assertEqual(e["count"], 1)
        self.assertEqual(e["critical_count"], 1)
        self.assertEqual(e["item_ids"], ["x_dup1"])
        self.assertEqual(state2["sequence"], 2)

    def test_dedupe_survives_item_ids_cap(self):
        # 30 distinct items for one handle > MAX_ITEM_IDS (25); re-running must not recount.
        items = [x_item(f"x_many{i}", "many_handle", priority="high") for i in range(30)]
        state = cs.update_state({"sequence": 0, "entries": []}, items, self.known, self.now)
        e = state["entries"][0]
        self.assertEqual(e["count"], 30)
        self.assertEqual(len(e["item_ids"]), cs.MAX_ITEM_IDS)  # capped at 25 most recent
        state2 = cs.update_state(state, items, self.known, self.now)
        self.assertEqual(state2["entries"][0]["count"], 30)

    # (c) 3 distinct 🔴/🟠 items promote watching -> recommended ------------------------
    def test_promotion_threshold(self):
        items = [
            x_item("x_p1", "promo_handle", priority="critical", category="iran"),
            x_item("x_p2", "promo_handle", priority="high", category="cyber"),
        ]
        state = cs.update_state({"sequence": 0, "entries": []}, items, self.known, self.now)
        e = state["entries"][0]
        self.assertEqual(e["status"], "watching")
        self.assertEqual(e["count"], 2)
        self.assertEqual(e["critical_count"], 1)
        self.assertEqual(e["high_count"], 1)
        self.assertEqual(e["categories"], {"iran": 1, "cyber": 1})
        self.assertEqual(e["key"], "x:promo_handle")

        items.append(x_item("x_p3", "promo_handle", priority="high", category="iran"))
        state = cs.update_state(state, items, self.known, self.now)
        e = state["entries"][0]
        self.assertEqual(e["count"], 3)
        self.assertEqual(e["status"], "recommended")
        self.assertEqual(state["recommended_count"], 1)
        summary = cs.summarize(state)
        self.assertEqual(summary["recommended_count"], 1)
        self.assertEqual(summary["x_recommended_count"], 1)
        self.assertEqual(summary["youtube_recommended_count"], 0)
        self.assertEqual(summary["top_recommended"][0]["handle_or_id"], "promo_handle")
        self.assertEqual(summary["top_recommended"][0]["sample_url"], "https://x.com/promo_handle/status/1")

    def test_youtube_candidate_recommended(self):
        items = [yt_item(f"yt_new{i}", "UCnewcandidate0000000001", "ערוץ חדש", priority="high") for i in range(3)]
        state = cs.update_state({"sequence": 0, "entries": []}, items, self.known, self.now)
        e = state["entries"][0]
        self.assertEqual(e["source_type"], "youtube")
        self.assertEqual(e["key"], "yt:UCnewcandidate0000000001")
        self.assertEqual(e["status"], "recommended")
        summary = cs.summarize(state)
        self.assertEqual(summary["youtube_recommended_count"], 1)
        self.assertEqual(summary["x_recommended_count"], 0)

    # (d) supplemental (⚪) items are ignored -------------------------------------------
    def test_supplemental_and_medium_ignored(self):
        items = [
            x_item("x_supp1", "supp_handle", priority="supplemental"),
            x_item("x_supp2", "supp_handle", priority="supplemental"),
            x_item("x_med1", "supp_handle", priority="medium"),
        ]
        state = cs.update_state({"sequence": 0, "entries": []}, items, self.known, self.now)
        self.assertEqual(state["entries"], [])
        self.assertEqual(state["total_tracked"], 0)

    # state mirror merge: stats mirror with higher sequence wins -------------------------
    def test_load_state_merges_file_and_stats_mirror_by_sequence(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            e_old = {
                "source_type": "x", "key": "x:mirror_handle", "handle_or_id": "mirror_handle",
                "name": "Old", "url": "https://x.com/mirror_handle", "item_ids": ["x_old"],
                "count": 1, "critical_count": 1, "high_count": 0, "categories": {"iran": 1},
                "first_seen_at": "2026-12-29T00:00:00+00:00", "last_seen_at": "2026-12-29T00:00:00+00:00",
                "sample_title_fa": "قدیمی", "sample_url": "https://x.com/mirror_handle/status/1", "status": "watching",
            }
            e_new = dict(e_old, count=3, item_ids=["x_old", "x_new2", "x_new3"], status="recommended",
                         sample_url="https://x.com/mirror_handle/status/3", last_seen_at="2026-12-29T06:00:00+00:00")
            e_other = dict(e_old, key="x:only_in_file", handle_or_id="only_in_file", url="https://x.com/only_in_file")
            (tmp / "candidate_sources.json").write_text(json.dumps({
                "sequence": 2, "entries": [e_old, e_other],
            }), encoding="utf-8")
            (tmp / "stats.json").write_text(json.dumps({
                "candidate_sources_mirror": {"sequence": 5, "entries": [e_new]},
            }), encoding="utf-8")
            state = cs.load_state(data_dir=tmp)
            self.assertEqual(state["sequence"], 5)
            by_key = {e["key"]: e for e in state["entries"]}
            self.assertEqual(by_key["x:mirror_handle"]["count"], 3)  # newer mirror wins
            self.assertEqual(by_key["x:mirror_handle"]["status"], "recommended")
            self.assertIn("x:only_in_file", by_key)  # unique key kept from file

    def test_entries_capped_at_max_and_sorted_recommended_first(self):
        items = []
        # 210 unknown handles; one recommended (3 critical), rest watching
        for i in range(3):
            items.append(x_item(f"x_rec{i}", "top_handle", priority="critical"))
        for i in range(210):
            items.append(x_item(f"x_w{i}", f"handle_{i:03d}", priority="high"))
        state = cs.update_state({"sequence": 0, "entries": []}, items, self.known, self.now)
        self.assertEqual(len(state["entries"]), cs.MAX_ENTRIES)
        self.assertEqual(state["entries"][0]["key"], "x:top_handle")
        self.assertEqual(state["entries"][0]["status"], "recommended")


if __name__ == "__main__":
    unittest.main()
