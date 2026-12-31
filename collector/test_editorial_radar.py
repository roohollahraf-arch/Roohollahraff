#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Acceptance & unit tests for the Master Prompt v1.2 editorial radar layer.

Run:  python3 -m unittest discover -s collector -p "test_*.py" -v

Covers the master prompt's mandatory acceptance scenarios (§15) adapted to the
free deterministic editorial engine:
  1. Meaningful expose without keyword «ایران» and without video is NOT dropped.
  2. Unverified high-engagement post does not beat an evidenced independent post.
  3. Quote-tweet denial is not treated as endorsement.
  4. Exact scoring formula (80, 17, 40 -> 71) and rubric gates -> REVIEW.
  5. Duplicate/evolution labels & string ID safety (never float precision loss).
  6. Rolling 70/30 ratio excludes corrections/tests/health/unverified/duplicates.
  7. Manual JSON/CSV importer marks NEEDS_INPUT on missing text and manual_import origin.
  8. OFF locked source never auto-reactivates.
  9. Published data carries editorial fields, metrics and zero regressions.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

COLLECTOR_DIR = Path(__file__).resolve().parent
ROOT = COLLECTOR_DIR.parent
if str(COLLECTOR_DIR) not in sys.path:
    sys.path.insert(0, str(COLLECTOR_DIR))

import editorial as ed  # noqa: E402
import ingest_manual as imp  # noqa: E402
import monitor  # noqa: E402
import x_twikit  # noqa: E402

NOW = datetime(2026, 12, 31, 21, 0, tzinfo=timezone.utc)
REFS = ed.load_refs()


def mk(**kw):
    base = {
        "id": "x_0001",
        "title": "",
        "summary": "",
        "source_name": "@unknown",
        "source_type": "x",
        "url": "https://x.com/unknown/status/1000000000000000001",
        "published_at": "2026-12-31T18:00:00+00:00",
        "is_video": False,
    }
    base.update(kw)
    return base


class ReferenceIndexTests(unittest.TestCase):
    def test_44_style_refs_marked_style_ref_only(self):
        self.assertEqual(REFS.get("kind"), "style_ref_only")
        refs = REFS.get("refs") or []
        self.assertEqual(len(refs), 44)
        self.assertEqual(len({r["ref"] for r in refs}), 44)
        for r in refs:
            self.assertEqual(r.get("kind"), "style_ref_only")
            self.assertIn(r["family"], list("ABCDEF"))
            self.assertIn(r["angle"], list(ed.ANGLE_LABELS_FA.keys()))
            self.assertTrue(r["title_fa"].strip())
            self.assertTrue(r["summary_fa"].strip())
        fams = {}
        for r in refs:
            fams[r["family"]] = fams.get(r["family"], 0) + 1
        self.assertEqual(fams, {"A": 15, "B": 8, "C": 6, "D": 6, "E": 4, "F": 5})

    def test_six_core_families_eight_angles_seven_packs(self):
        self.assertEqual(len(ed.CORE_FAMILIES), 6)
        self.assertEqual(len(ed.ANGLE_LABELS_FA), 8)
        self.assertEqual(set(ed.ANGLE_LABELS_FA), {
            "contrast", "expose", "critique", "testimony", "identity",
            "conditional_forecast", "mechanism", "qa"})
        self.assertEqual(len(ed.KEYWORD_PACKS), 7)
        labels = [p["label_fa"] for p in ed.KEYWORD_PACKS]
        self.assertIn("ایران و تقابل", labels)
        self.assertIn("علائم روایت", labels)

    def test_lexical_score_formula_max_90(self):
        # 2 topic packs (40) + 2 narrative signals (30) + >=10 words (10) + digits (10) = 90
        text = ("חשיפה חדשה درباره איראן וטילים: לפי המסמכים, בשב״כ יש 14 תיקים פתוחים "
                "שעוד לא פורסמו לציבור הרחב במשך שנים רבות מאוד")
        lex = ed.compute_lexical(text)
        self.assertEqual(lex["score"], 90)
        self.assertEqual(lex["keyword_pts"], 40)
        self.assertEqual(lex["narrative_pts"], 30)
        self.assertEqual(lex["length_pts"], 10)
        self.assertEqual(lex["digit_pts"], 10)
        # short text, no digits, one pack, no narrative -> 20
        lex2 = ed.compute_lexical("איראן")
        self.assertEqual(lex2["score"], 20)


class AcceptanceScenariosTests(unittest.TestCase):
    def test_1_meaningful_expose_without_iran_and_without_video_is_not_dropped(self):
        item = mk(
            id="x_1001",
            title="חשיפה: מסמכים פנימיים של השב״כ חושפים מחדל חמור בהקצאת תקציבים",
            summary=("לפי המסמכים, 12 מיליון שקל הופנו שלא כחוק בשנת 2025. "
                     "גורם בכיר בשב״כ אישר את הפרטים."),
            source_name="@kann_news",
            url="https://x.com/kann_news/status/1000000000000001001",
            is_video=False,
            category="intel",
        )
        self.assertNotIn("איראן", item["title"] + item["summary"])
        self.assertFalse(item["is_video"])
        keep, reason = monitor.mission_filter_decision(dict(item))
        self.assertTrue(keep, reason)
        fields = ed.evaluate_item(item, REFS, now=NOW)
        self.assertEqual(fields["editorial_status"], "ACTIVE")
        self.assertGreaterEqual(fields["semantic_score"], 53)
        self.assertEqual(fields["editorial_group"], "CORE")
        self.assertEqual(fields["core_family"], "B")
        self.assertEqual(fields["coverage"], "TEXT_ONLY")
        self.assertEqual(fields["origin"], "x_live")
        self.assertTrue(fields["final_score"] > 42)

    def test_2_unverified_high_engagement_does_not_beat_evidenced(self):
        # A: speculative, no evidence, unknown account, MASSIVE engagement numbers
        a = mk(
            id="x_2001",
            title="לפי פרסומים זרים: איראן עומדת לפתוח במתקפה עצומה מחר",
            summary="שמועות טוענות שטילים כבר הועברו. נטען כי הכל מתוכנן. ייתכן מאוד.",
            source_name="@random_gossip",
            url="https://x.com/random_gossip/status/1000000000000002001",
            is_video=True, category="iran",
            views=9_500_000, likes=480_000, retweets=75_000, replies=12_000,
        )
        # B: evidenced independent post: documents + numbers + quote + known source
        b = mk(
            id="x_2002",
            title="דוח רשמי חושף: 62 נאשמים בפרשת ריגול, 14 מהם הורשעו",
            summary=("לפי המסמכים הרשמיים, שב״כ הגיש 62 כתבי אישום בשנת 2025. "
                     "גורם בשב״כ אמר: \"המגמה עלתה 40% לעומת השנה שעברה\"."),
            source_name="@kann_news",
            url="https://x.com/kann_news/status/1000000000000002002",
            is_video=False, category="intel",
        )
        fa = ed.evaluate_item(a, REFS, now=NOW)
        fb = ed.evaluate_item(b, REFS, now=NOW)
        self.assertGreater(fb["final_score"], fa["final_score"])
        self.assertGreater(fb["semantic_score"], fa["semantic_score"])
        self.assertEqual(fa["editorial_status"], "REVIEW")
        self.assertEqual(fa["confidence"], "low")
        self.assertIn(fb["editorial_status"], ("ACTIVE", "REVIEW"))
        self.assertNotEqual(fb["confidence"], "low")
        # engagement fields are never part of the rubric formula
        fa_no_eng = ed.evaluate_item({k: v for k, v in a.items() if k not in ("views", "likes", "retweets", "replies")}, REFS, now=NOW)
        self.assertEqual(fa["final_score"], fa_no_eng["final_score"])

    def test_3_quote_denial_is_not_endorsement(self):
        q = mk(
            id="x_3001",
            title="לא נכון: איראן לא ירתה טילים הלילה",
            summary="הכחישו את הדיווח: \"לא נכון, לא ירו שום טיל\". הדיווח שקר.",
            is_quote=True, quoted_post_id="1000000000000003000",
            source_name="@kann_news",
            url="https://x.com/kann_news/status/1000000000000003001",
            category="iran",
        )
        fields = ed.evaluate_item(q, REFS, now=NOW)
        self.assertEqual(fields["quote_relation"], "denial")
        self.assertIn("تکذیب", fields["attribution_fa"])
        self.assertNotIn("تأیید/بازنشر", fields["attribution_fa"])
        self.assertIn("نقل‌قول تکذیبی", fields["quote_relation_label_fa"])

    def test_4_exact_scoring_formula_and_gates(self):
        self.assertEqual(ed.combine_scores(80, 17, 40), 71)
        self.assertEqual(ed.combine_scores(100, 25, 90), 99)
        self.assertEqual(ed.combine_scores(0, 0, 0), 0)
        # rubric gates -> REVIEW (quotable below 6 while final/semantic are acceptable)
        rubric_fail = [15, 8, 6, 5, 2, 7, 5, 4, 4]
        self.assertEqual(sum(rubric_fail), 56)
        gates = ed.check_gates(rubric_fail, 56)
        self.assertFalse(gates["all_ok"])
        self.assertIn("quotable_ge_6", gates["failed"])
        self.assertEqual(ed.decide_status(50, 56, gates, False), "REVIEW")
        # semantic >= 53 gate
        gates2 = ed.check_gates([15, 8, 8, 5, 2, 7, 7, 4, 4], 52)
        self.assertIn("semantic_ge_53", gates2["failed"])
        self.assertEqual(ed.decide_status(55, 52, gates2, False), "REVIEW")
        # all gates pass: below final<42 AND semantic<63 -> REVIEW, else ACTIVE
        ok = ed.check_gates([15, 8, 8, 5, 2, 7, 7, 4, 4], 60)
        self.assertTrue(ok["all_ok"])
        self.assertEqual(ed.decide_status(40, 60, ok, False), "REVIEW")
        self.assertEqual(ed.decide_status(45, 60, ok, False), "ACTIVE")
        self.assertEqual(ed.decide_status(90, 90, ok, True), "REVIEW")
        # urgency thresholds are independent from confidence
        self.assertEqual(ed.urgency_for(90), ("critical", "فوری"))
        self.assertEqual(ed.urgency_for(75), ("high", "بسیار مهم"))
        self.assertEqual(ed.urgency_for(55), ("medium", "مهم"))
        self.assertEqual(ed.urgency_for(54), ("low", "تکمیلی"))

    def test_5_duplicate_evolution_labels_and_string_ids(self):
        # normalization: strips niqqud/bidi/quotes/tracking URL, keeps negation & numbers
        raw = 'אִירָאן לֹא יָרְתָה 2 טִילִים https://t.co/abc?utm_source=test'
        norm = ed.normalize_hebrew_for_match(raw)
        self.assertIn("לא", norm)
        self.assertIn("2", norm)
        self.assertNotIn("http", norm)
        self.assertNotIn("utm_source", norm)
        self.assertNotIn("\u200f", ed.normalize_hebrew_for_match("א\u200fיראן"))

        prior = mk(id="x_4001", title="דיווח ראשון: פגיעה ישירה באזור המרכז",
                   summary="טיל פגע בבניין.",
                   conversation_id="conv_555", media_id="med_777",
                   url="https://x.com/a/status/1000000000000004001",
                   claim_id="clm_prior0000000001")
        # thread continuation
        cont = mk(id="x_4002", title="המשך: עוד פרטים על הפגיעה במרכז",
                  summary="דיווח נוסף מהזירה.", conversation_id="conv_555",
                  url="https://x.com/a/status/1000000000000004002")
        ev = ed.detect_evolution(cont, [prior])
        self.assertEqual(ev["evolution_label"], "🔁 ادامهٔ همان رشته، با اطلاعات تازه")
        self.assertEqual(ev["related_claim_id"], "clm_prior0000000001")
        # same video, new point
        vid = mk(id="x_4003", title="הסרטון מהזירה עם תיאור חדש לגמרי",
                 summary="מה שלא סיפרו על התקיפה.", media_id="med_777",
                 url="https://x.com/b/status/1000000000000004003")
        self.assertEqual(ed.detect_evolution(vid, [prior])["evolution_label"],
                         "🔁 همان ویدئوی قبلی، با نکته‌ای تازه")
        # correction
        corr = mk(id="x_4004", title="תיקון: לא היה יירוט, מדובר באזעקת שווא",
                  summary="חזר בו מפרטי הדיווח הקודם.")
        self.assertEqual(ed.detect_evolution(corr, [prior])["evolution_label"], "اصلاحیه")
        # lead follow-up (high token overlap + new digits)
        follow = mk(id="x_4005", title="דיווח ראשון: פגיעה ישירה באזור המרכז",
                    summary="טיל פגע בבניין. 3 פצועים פונו לבית החולים.",
                    url="https://x.com/c/status/1000000000000004005")
        self.assertEqual(ed.detect_evolution(follow, [prior])["evolution_label"], "تکمیل سرنخ قبلی")
        # exact duplicate text
        dup = mk(id="x_4006", title="דיווח ראשון: פגיעה ישירה באזור המרכז",
                 summary="טיל פגע בבניין.",
                 url="https://x.com/d/status/1000000000000004006")
        self.assertTrue(ed.detect_evolution(dup, [prior])["duplicate"])
        # string ID safety
        self.assertEqual(ed.safe_str_id("2138689437403853186"), "2138689437403853186")
        self.assertEqual(ed.safe_str_id(2138689437403853186), "2138689437403853186")
        with self.assertRaises(ValueError):
            ed.safe_str_id(2138689437403853186.0)
        cid1 = ed.make_claim_id(prior, "same text")
        cid2 = ed.make_claim_id(prior, "same text")
        self.assertIsInstance(cid1, str)
        self.assertTrue(cid1.startswith("clm_"))
        self.assertEqual(cid1, cid2)
        self.assertNotEqual(cid1, ed.make_claim_id(prior, "same text", index=1))

    def test_6_rolling_70_30_ratio_excludes_corrections_tests_duplicates(self):
        now = datetime(2026, 12, 31, 21, 0, tzinfo=timezone.utc)
        items = []
        for i in range(7):
            items.append({"id": f"c{i}", "claim_id": f"clm_c{i}", "editorial_group": "CORE",
                          "editorial_status": "ACTIVE", "published_at": (now - timedelta(hours=2)).isoformat(),
                          "confidence": "high"})
        for i in range(3):
            items.append({"id": f"e{i}", "claim_id": f"clm_e{i}", "editorial_group": "EXPLORE",
                          "editorial_status": "ACTIVE", "published_at": (now - timedelta(hours=3)).isoformat(),
                          "confidence": "medium"})
        # excluded categories (all EXPLORE so they would distort to 7/8 if counted)
        excluded = [
            {"id": "corr", "claim_id": "clm_corr", "editorial_group": "EXPLORE", "editorial_status": "ACTIVE",
             "published_at": (now - timedelta(hours=1)).isoformat(), "evolution_label": "اصلاحیه"},
            {"id": "test_1", "claim_id": "clm_t1", "editorial_group": "EXPLORE", "editorial_status": "ACTIVE",
             "published_at": (now - timedelta(hours=1)).isoformat(), "is_test": True},
            {"id": "health1", "claim_id": "clm_h1", "editorial_group": "EXPLORE", "editorial_status": "ACTIVE",
             "published_at": (now - timedelta(hours=1)).isoformat(), "kind": "health"},
            {"id": "dup1", "claim_id": "clm_d1", "editorial_group": "EXPLORE", "editorial_status": "ACTIVE",
             "published_at": (now - timedelta(hours=1)).isoformat(), "duplicate": True},
            {"id": "lead1", "claim_id": "clm_l1", "editorial_group": "EXPLORE", "editorial_status": "ACTIVE",
             "published_at": (now - timedelta(hours=1)).isoformat(), "unverified_lead": True},
            {"id": "rev1", "claim_id": "clm_r1", "editorial_group": "EXPLORE", "editorial_status": "REVIEW",
             "published_at": (now - timedelta(hours=1)).isoformat()},
            {"id": "old1", "claim_id": "clm_old", "editorial_group": "EXPLORE", "editorial_status": "ACTIVE",
             "published_at": (now - timedelta(hours=30)).isoformat()},
        ]
        all_items = items + excluded
        ratio = ed.compute_ratio(all_items, now)
        b100 = ratio["core_explore_100"]
        # the 30h-old eligible item is still among the last 100 selected claims
        self.assertEqual(b100["total"], 11)
        self.assertEqual(b100["core"], 7)
        self.assertEqual(b100["explore"], 4)
        # 24h window excludes the 30h-old item and all 7 excluded categories
        b24 = ratio["core_explore_24h"]
        self.assertEqual(b24["total"], 10)
        self.assertEqual(b24["core"], 7)
        self.assertEqual(b24["explore"], 3)
        self.assertEqual(b24["core_pct"], 70.0)
        self.assertEqual(b24["explore_pct"], 30.0)
        # duplicate claim_ids count once
        dup_claim = {"id": "c0copy", "claim_id": "clm_c0", "editorial_group": "CORE",
                     "editorial_status": "ACTIVE", "published_at": now.isoformat(), "confidence": "high"}
        ratio2 = ed.compute_ratio(items[:10] + [dup_claim], now)
        self.assertEqual(ratio2["core_explore_100"]["total"], 10)
        # metrics rollup keys
        for it in items:
            it.update({"narrative_angle": "expose", "core_family": "A", "coverage": "TEXT_ONLY",
                       "urgency": "medium", "editorial_status": it["editorial_status"]})
        m = ed.build_editorial_metrics(items, now)
        self.assertIn("core_explore_100", m)
        self.assertIn("core_explore_24h", m)
        self.assertIn("by_angle", m)
        self.assertIn("by_core_family", m)
        self.assertEqual(m["active_count"], 10)
        self.assertEqual(m["coverage_counts"]["TEXT_ONLY"], 10)

    def test_7_manual_importer_marks_needs_input_and_origin(self):
        rows = [
            {"id": "5555555555555555555", "title": "דיווח: 3 פצועים בפיצוץ בצפון",
             "summary": "לפי הדיווח, פיצוץ אירע סמוך לצומת.", "source_name": "@ynetnews",
             "url": "https://x.com/ynetnews/status/5555555555555555555", "category": "conflict"},
            {"id": "6666666666666666666", "url": "https://x.com/kan_news/status/6666666666666666666"},
            {"id": 1.23e18, "title": "bad float id", "summary": "x"},
        ]
        res = imp.import_rows(rows, refs_doc=REFS, now=NOW)
        self.assertEqual(res["origin"], "manual_import")
        self.assertFalse(res["is_live_x_coverage"])
        self.assertEqual(res["summary"]["accepted"], 2)
        self.assertEqual(res["summary"]["rejected"], 1)
        self.assertEqual(res["summary"]["needs_input"], 1)
        self.assertEqual(res["rejected_rows"][0]["reason"], "ID_FLOAT_PRECISION")
        by_id = {it["id"]: it for it in res["items"]}
        ok_item = by_id["5555555555555555555"]
        self.assertEqual(ok_item["origin"], "manual_import")
        self.assertFalse(ok_item["is_live_x_coverage"])
        self.assertNotEqual(ok_item["pipeline_state"], "NEEDS_INPUT")
        self.assertIn("editorial_status", ok_item)
        need = by_id["6666666666666666666"]
        self.assertEqual(need["origin"], "manual_import")
        self.assertEqual(need["pipeline_state"], "NEEDS_INPUT")
        self.assertEqual(need["editorial_status"], "REVIEW")
        self.assertEqual(need["coverage"], "MEDIA_UNAVAILABLE")
        self.assertIn("text", need["missing_context"])

        # CSV round-trip via load_input + CLI dry-run / apply
        with tempfile.TemporaryDirectory() as td:
            csv_path = Path(td) / "rows.csv"
            csv_path.write_text(
                "id,title,summary,url\n"
                "7777777777777777777,חשיפה: מסמכים חדשים ממשרד הביטחון,"
                "לפי המסמכים 14 מיליון שקל הוסטו,https://x.com/kann_news/status/7777777777777777777\n"
                "8888888888888888888,,,https://x.com/kann_news/status/8888888888888888888\n",
                encoding="utf-8",
            )
            csv_rows = imp.load_input(csv_path)
            self.assertEqual(len(csv_rows), 2)
            res_csv = imp.import_rows(csv_rows, refs_doc=REFS, now=NOW)
            self.assertEqual(res_csv["summary"]["accepted"], 2)
            self.assertEqual(res_csv["summary"]["needs_input"], 1)
            self.assertTrue(all(it["origin"] == "manual_import" for it in res_csv["items"]))

            out_store = Path(td) / "manual_import.json"
            proc = subprocess.run(
                [sys.executable, "-m", "collector.ingest_manual", "--input", str(csv_path),
                 "--dry-run", "--out", str(out_store)],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout[proc.stdout.index("{"):])
            self.assertEqual(payload["origin"], "manual_import")
            self.assertFalse(payload["is_live_x_coverage"])
            self.assertEqual(payload["summary"]["needs_input"], 1)
            self.assertFalse(out_store.exists(), "dry-run must not write the store")

            proc2 = subprocess.run(
                [sys.executable, "-m", "collector.ingest_manual", "--input", str(csv_path),
                 "--apply", "--out", str(out_store)],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertTrue(out_store.exists())
            store = json.loads(out_store.read_text(encoding="utf-8"))
            self.assertFalse(store["is_live_x_coverage"])
            self.assertEqual(store["origin"], "manual_import")
            self.assertEqual(store["total"], 2)

    def test_8_off_locked_source_never_auto_reactivates(self):
        off = {"handle": "sample", "status": "فعال", "lifecycle_status": "OFF", "off_locked": True}
        res = ed.transition_lifecycle(off, "ACTIVE", reason="auto quality check")
        self.assertFalse(res["applied"])
        self.assertTrue(res["blocked_by_off_lock"])
        self.assertEqual(res["account"]["lifecycle_status"], "OFF")
        self.assertTrue(res["account"]["off_locked"])
        self.assertFalse(ed.is_account_pollable(off))
        self.assertFalse(x_twikit.is_active_account(off))
        # even without off_locked, lifecycle OFF is locked
        off2 = {"handle": "sample2", "status": "فعال", "lifecycle_status": "OFF"}
        res2 = ed.transition_lifecycle(off2, "ACTIVE")
        self.assertFalse(res2["applied"])
        self.assertEqual(res2["account"]["lifecycle_status"], "OFF")
        # a normal ACTIVE account can move to WATCH
        active = {"handle": "sample3", "status": "فعال", "lifecycle_status": "ACTIVE"}
        res3 = ed.transition_lifecycle(active, "WATCH")
        self.assertTrue(res3["applied"])
        self.assertEqual(res3["account"]["lifecycle_status"], "WATCH")
        self.assertTrue(ed.is_account_pollable(res3["account"]))

        # sources_x.json bank keeps 163 intact accounts + lifecycle fields
        sx = json.loads((COLLECTOR_DIR / "sources_x.json").read_text(encoding="utf-8"))
        accounts = sx["accounts"]
        self.assertEqual(len(accounts), 163)
        self.assertEqual(sum(1 for a in accounts if a["priority_tier"] == 1), 57)
        self.assertEqual(sum(1 for a in accounts if a["priority_tier"] == 2), 106)
        for a in accounts:
            self.assertIn(a.get("lifecycle_status"), ("ACTIVE", "WATCH", "REVIEW", "PAUSED", "OFF"))
            self.assertIn("off_locked", a)
        mc = next(a for a in accounts if a["handle"] == "mossad_career")
        self.assertEqual(mc["lifecycle_status"], "OFF")
        self.assertTrue(mc["off_locked"])
        self.assertFalse(x_twikit.is_active_account(mc))


class PublishedDataTests(unittest.TestCase):
    def test_9_published_feed_carries_editorial_fields_and_metrics(self):
        feed_path = ROOT / "data" / "feed.json"
        stats_path = ROOT / "data" / "stats.json"
        metrics_path = ROOT / "data" / "editorial_metrics.json"
        feed = json.loads(feed_path.read_text(encoding="utf-8"))
        stats = json.loads(stats_path.read_text(encoding="utf-8"))
        self.assertEqual(feed["total_items"], len(feed["items"]))
        required = ("editorial_group", "core_family", "narrative_angle", "final_score",
                    "semantic_score", "lexical_score", "ref_match_score", "ref_id",
                    "ref_diff_fa", "rubric", "coverage", "pipeline_state",
                    "editorial_status", "confidence", "claim_id", "evolution_label",
                    "caution_fa", "attribution_fa", "two_level_note_fa", "origin")
        for it in feed["items"]:
            for key in required:
                self.assertIn(key, it, f"missing {key} in {it.get('id')}")
            self.assertIsInstance(it["claim_id"], str)
            self.assertTrue(it["claim_id"].startswith("clm_"))
            self.assertIsInstance(it["final_score"], int)
            self.assertLessEqual(it["final_score"], 99)
            self.assertEqual(len(it["rubric"]), 9)
            self.assertIn(it["coverage"], ed.COVERAGE_VALUES)
            self.assertIn(it["editorial_status"], ("ACTIVE", "REVIEW", "ARCHIVE"))
            self.assertIn(it["editorial_group"], ("CORE", "EXPLORE"))
            self.assertEqual(it["source_type"], "x")
            # backward compatible fields preserved
            self.assertIn("title_fa", it)
            self.assertIn("translation_source", it)
        self.assertIn("editorial_metrics", stats)
        em = stats["editorial_metrics"]
        for key in ("core_explore_100", "core_explore_24h", "by_angle", "by_core_family",
                    "review_count", "archive_count", "active_count", "coverage_counts"):
            self.assertIn(key, em)
        self.assertTrue(metrics_path.exists())
        em_file = json.loads(metrics_path.read_text(encoding="utf-8"))
        self.assertEqual(em_file["total_items"], len(feed["items"]))
        blob = json.dumps(em_file, ensure_ascii=False).lower()
        self.assertNotIn("youtube", blob)

    def test_10_monitor_run_applies_editorial_layer(self):
        now = datetime.now(timezone.utc)
        item = monitor.make_item(
            prefix="x", key="1234567890123456789",
            title="חשיפה: מסמכים של המוסד חושפים מחדל, 12 מיליון שקל",
            summary="לפי המסמכים, המוסד הסתיר 12 מיליון שקל מהציבור בשנת 2025.",
            source_name="@kann_news", source_type="x",
            url="https://x.com/kann_news/status/1234567890123456789",
            published=now, is_video=True,
        )
        item["_x_handle"] = "kann_news"
        item["_discovered_by"] = "x_twikit"
        fresh = {
            "attempted": True, "queries_configured": 1, "queries_ok": 1,
            "engines": {"duckduckgo_html": {"requests": 1, "ok": 1, "blocked": 0, "errors": 0, "links_found": 1, "last_error": None},
                        "bing_rss": {"requests": 0, "ok": 0, "blocked": 0, "errors": 0, "links_found": 0, "last_error": None}},
            "links_found": 1, "video_links_accepted": 1, "non_video_links_skipped": 0,
        }
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            with mock.patch.object(monitor, "DATA_DIR", tmp), \
                 mock.patch.object(monitor, "ASSETS_DIR", tmp / "assets"), \
                 mock.patch.object(monitor, "fetch_x_free_search", return_value=([item], fresh)), \
                 mock.patch.object(monitor, "http_get", side_effect=AssertionError("no network")), \
                 mock.patch.dict(os.environ, {}, clear=False) as env:
                for k in ("X_BEARER_TOKEN", "X_COOKIES_JSON", "GEMINI_API_KEY", "GROQ_API_KEY"):
                    env.pop(k, None)
                with mock.patch("builtins.print"):
                    rc = monitor.run(monitor.parse_args([]))
            self.assertEqual(rc, 0)
            feed = json.loads((tmp / "feed.json").read_text(encoding="utf-8"))
            stats = json.loads((tmp / "stats.json").read_text(encoding="utf-8"))
            it = feed["items"][0]
            self.assertEqual(it["editorial_group"], "CORE")
            self.assertTrue(it["claim_id"].startswith("clm_"))
            self.assertIn("final_score", it)
            self.assertEqual(it["origin"], "x_twikit")
            self.assertEqual(it["coverage"], "TEXT_ONLY")
            self.assertIn("editorial_metrics", stats)
            self.assertTrue((tmp / "editorial_metrics.json").exists())
            self.assertEqual(stats["editorial_metrics"]["total_items"], 1)
            blob = json.dumps(feed, ensure_ascii=False).lower()
            self.assertNotIn("youtube", blob)

    def test_11_telegram_dryrun_defaults_and_templates(self):
        import telegram_dryrun as tg
        dry, send = tg.dry_run_flags({})
        self.assertTrue(dry)
        self.assertFalse(send)
        feed = json.loads((ROOT / "data" / "feed.json").read_text(encoding="utf-8"))
        outbox = tg.build_outbox(feed["items"], limit=3)
        self.assertEqual(len(outbox), 3)
        for m in outbox:
            self.assertEqual(m["delivery_status"], "DRY_RUN_NOT_SENT")
            self.assertIn("⚡ سرنخ فوری ایکس", m["text"]) if m["template"] == "quick_lead" else self.assertIn("🔵", m["text"])
        # XSS / html safety: raw < > in source text must be escaped
        evil = {"id": "x_evil", "title_fa": "<script>alert(1)</script>", "summary_fa": "a <b",
                "editorial_status": "ACTIVE", "final_score": 60, "url": "javascript:alert(1)"}
        msg = tg.render_quick_lead(evil)
        self.assertNotIn("<script>", msg)
        self.assertIn("&lt;script&gt;", msg)
        self.assertNotIn("javascript:alert", msg)
        # docs templates exist and enforce DRY_RUN=1/SEND=0
        t1 = (ROOT / "docs" / "templates" / "telegram_format_dryrun.md").read_text(encoding="utf-8")
        self.assertIn("DRY_RUN=1", t1)
        self.assertIn("SEND=0", t1)
        t2 = (ROOT / "docs" / "templates" / "capability_matrix.md").read_text(encoding="utf-8")
        for status in ("آزموده‌شده روی حساب واقعی", "آزموده‌شده با دادهٔ شبیه‌سازی",
                       "پیاده‌شده و نیازمند دسترسی", "پیاده‌نشده"):
            self.assertIn(status, t2)


if __name__ == "__main__":
    unittest.main()
