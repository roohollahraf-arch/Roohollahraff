#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for collector/dedup.py (stdlib unittest only).

Run:  python3 -m unittest discover -s collector -p "test_*.py" -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

COLLECTOR_DIR = Path(__file__).resolve().parent
if str(COLLECTOR_DIR) not in sys.path:
    sys.path.insert(0, str(COLLECTOR_DIR))

import dedup  # noqa: E402


def x_item(item_id, handle, *, title, summary="", priority="high", source_name=None,
           published="2026-12-29T10:00:00+00:00", title_fa="عنوان", note_fa="یادداشت"):
    return {
        "id": item_id,
        "source_type": "x",
        "source_name": source_name or handle,
        "url": f"https://x.com/{handle}/status/{item_id}",
        "priority": priority,
        "title": title,
        "summary": summary or title,
        "title_fa": title_fa,
        "note_fa": note_fa,
        "published_at": published,
        "first_seen_at": published,
    }


def yt_item(item_id, channel_id, name, *, title, summary="", priority="high",
            published="2026-12-29T10:00:00+00:00", title_fa="عنوان یوتیوب"):
    return {
        "id": item_id,
        "source_type": "youtube",
        "source_name": name,
        "channel_id": channel_id,
        "url": f"https://www.youtube.com/watch?v={item_id}",
        "priority": priority,
        "title": title,
        "summary": summary or title,
        "title_fa": title_fa,
        "note_fa": "یادداشت یوتیوب",
        "published_at": published,
        "first_seen_at": published,
    }


class TestNormalization(unittest.TestCase):
    def test_normalize_strips_urls_mentions_hashtags_niqqud_punctuation(self):
        raw = 'צפו🎥: "מִשְׁפָּט" עם @kann_news #חדשות https://t.co/abc123!'
        norm = dedup.normalize_text(raw)
        self.assertNotIn("http", norm)
        self.assertNotIn("@", norm)
        self.assertNotIn("#", norm)
        self.assertNotIn('"', norm)
        self.assertNotIn("ְ", norm)  # niqqud removed
        self.assertIn("משפט", norm)

    def test_filler_prefix_and_source_suffix_yield_same_signature(self):
        a = x_item("a", "agg", title="צפו: עו\"ד עמית בכר תקף את חיילינו | חדשות 14")
        b = x_item("b", "agg2", title="עו״ד עמית בכר תקף את חיילינו - N12")
        self.assertEqual(dedup.title_signature(a), dedup.title_signature(b))

    def test_strip_boilerplate_cuts_outlet_promo(self):
        s = "כותרת החדשה C14 | ערוץ החדשות של ישראל • הצטרפו אלינו עכשיו גם ב: אפליקציה"
        self.assertEqual(dedup.strip_boilerplate(s).strip(), "כותרת החדשה")


class TestDuplicates(unittest.TestCase):
    def test_exact_normalized_duplicate_merges(self):
        items = [
            x_item("1", "agg_one", title='השר לשעבר, ח"כ שיקלי:', priority="high"),
            x_item("2", "agg_two", title='השר לשעבר, ח״כ שיקלי: https://t.co/xyz', priority="high",
                   published="2026-12-29T10:05:00+00:00"),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(rep["removed"], 1)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["dup_count"], 1)
        self.assertIn("پوشش هم‌زمان در 1 منبع دیگر", kept[0]["note_fa"])

    def test_hebrew_filler_prefix_duplicate(self):
        items = [
            x_item("1", "agg_one", title="דיווח ראשוני: צה\"ל תוקף בדרום לבנון", priority="critical"),
            x_item("2", "agg_two", title="צה\"ל תוקף בדרום לבנון",
                   published="2026-12-29T10:03:00+00:00", priority="critical"),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(rep["removed"], 1)
        self.assertEqual(len(kept), 1)

    def test_near_duplicate_x_repost(self):
        quote = 'פינדרוס על ממשלת נתניהו: "מכרנו את עצמנו 4 שנים אפילו לא בשביל אולי. סתם בחינם"'
        items = [
            x_item("1", "reporter_a", title=quote, priority="critical",
                   published="2026-12-28T21:28:00+00:00"),
            x_item("2", "agg_b", title=quote + " (אדמקר) https://t.co/abc", priority="critical",
                   published="2026-12-28T23:33:00+00:00"),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(rep["removed"], 1)
        # same priority/authority -> richer text (the repost carries the extra "(אדמקר)") wins
        self.assertEqual(kept[0]["id"], "2")

    def test_near_duplicate_slightly_reworded_x_repost(self):
        items = [
            x_item("1", "kann_news", priority="critical",
                   title="מה הטעם לשנות את נתניהו באיזנקוט אם המדיניות לא תשתנה? אם אני משנה כבר אני רוצה להרגיש את זה"),
            x_item("2", "Knesset99", priority="critical", published="2026-12-29T10:20:00+00:00",
                   title="מה הטעם להחליף את נתניהו באייזנקוט אם המדיניות לא תשתנה? אם אני כבר משנה, אני רוצה להרגיש את זה"),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(rep["removed"], 1)

    def test_youtube_channel_suffix_dup(self):
        items = [
            yt_item("yt1", "UCKEImtWikw9usC1pl_9m1nQ", "C14", priority="supplemental",
                    title="ריבונות במכירת חיסול: החוקים שמקדמות המפלגות הערביות ומסכנות את ישראל"),
            yt_item("yt2", "UCKEImtWikw9usC1pl_9m1nQ", "C14", priority="supplemental",
                    published="2026-12-29T14:58:00+00:00",
                    title="ריבונות במכירת חיסול: החוקים שמקדמות המפלגות הערביות ומסכנות את ישראל | חדשות 14"),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(rep["removed"], 1)
        self.assertEqual(len(kept), 1)

    def test_youtube_boilerplate_does_not_glue_unrelated_videos(self):
        promo = (" C14 | ערוץ החדשות של ישראל • הצטרפו אלינו עכשיו גם ב: אפליקציה ◄ https://onelink.to/x "
                 "פייסבוק טוויטר אינסטגרם טיקטוק ערוץ 14 גאה להציג טלוויזיה ערכית שחרטה על דגלה")
        items = [
            yt_item("yt1", "UCKEImtWikw9usC1pl_9m1nQ", "C14", priority="supplemental",
                    title="ריבונות במכירת חיסול: החוקים שמקדמות המפלגות הערביות ומסכנות את ישראל",
                    summary="ריבונות במכירת חיסול | דנה ורון על חבילת החוקים" + promo),
            yt_item("yt2", "UCKEImtWikw9usC1pl_9m1nQ", "C14", priority="supplemental",
                    title="לא מוריד רגל מהגז: משרת הקבע המבוגר בצה\"ל מכין נהגי העתיד",
                    summary="לא מוריד רגל מהגז: משרת הקבע המבוגר" + promo),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(rep["removed"], 0)  # unrelated stories stay separate

    def test_cross_platform_x_youtube_dup(self):
        headline = "עו\"ד עמית בכר תקף את חיילינו הגיבורים: \"אתם לא יהודים\" - והתנצל"
        items = [
            x_item("x1", "C14_news", title=headline, priority="high",
                   published="2026-12-29T06:01:00+00:00"),
            yt_item("yt1", "UCKEImtWikw9usC1pl_9m1nQ", "C14", title=headline, priority="high",
                    summary=headline + " צפו בקטע המלא מתוך תוכנית הבוקר"),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(rep["removed"], 1)
        self.assertEqual(rep["cross_platform_clusters"], 1)
        self.assertEqual(len(kept), 1)

    def test_72h_window_keeps_old_recurring_item_separate(self):
        items = [
            yt_item("yt1", "UCpjNXONNE-JUz7QACB1Cgcw", "ערוץ כנסת 99", priority="supplemental",
                    title="שידור חי | מליאת הכנסת", published="2026-12-25T10:00:00+00:00"),
            yt_item("yt2", "UCpjNXONNE-JUz7QACB1Cgcw", "ערוץ כנסת 99", priority="supplemental",
                    title="שידור חי | מליאת הכנסת", published="2026-12-29T10:00:00+00:00"),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(rep["removed"], 0)

    def test_distinct_iran_hezbollah_stories_stay_separate(self):
        items = [
            x_item("1", "kann_news", priority="critical",
                   title="יו\"ר הפרלמנט האיראני על חיסול רמטכ\"ל חיזבאללה: איראן מאשרת את זכותה הלגיטימית של לבנון",
                   summary="יו\"ר הפרלמנט האיראני קליבאף על החיסול של רמטכ\"ל חיזבאללה באיראן מאשרת את זכותה של לבנון"),
            x_item("2", "kann_news", priority="critical", published="2026-12-29T11:00:00+00:00",
                   title="צה\"ל תקף מחסני אמל\"ח בדרום לבנון; חיזבאללה מאיים בתגובה",
                   summary="צה\"ל תוקף בדרום לבנון חיזבאללה מאיים پاسخ"),
            x_item("3", "newsisrael13", priority="critical", published="2026-12-29T12:00:00+00:00",
                   title="איראן מזהירה את ישראל: לכל תקיפה בלבנון תהיה תגובה",
                   summary="איראן מזהירה את ישראל בלבנון חיזבאללה"),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(rep["removed"], 0)
        self.assertEqual(len(kept), 3)


class TestWinnerSelection(unittest.TestCase):
    def test_winner_prefers_higher_priority_over_authority(self):
        quote = 'מבזק: יו"ר הפרלמנט האיראני קליבאף על חיסול רמטכ"ל חיזבאללה: איראן מאשרת את זכות לבנון'
        items = [
            x_item("1", "C14_news", title=quote, priority="high",
                   published="2026-12-29T10:00:00+00:00"),
            x_item("2", "random_agg", title=quote, priority="critical",
                   published="2026-12-29T10:05:00+00:00"),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["id"], "2")  # critical beats tier-1 high

    def test_winner_prefers_tier1_authority(self):
        quote = 'השרים מפעילים לחץ על השב"כ להתערב בהפגנות: "הסיכוי שלנו כאזרחים הוא אפסי"'
        items = [
            x_item("2", "random_agg", title=quote, priority="critical",
                   published="2026-12-29T09:00:00+00:00",
                   summary=quote + " עוד פרטים"),
            x_item("1", "C14_news", title=quote, priority="critical",
                   published="2026-12-29T09:30:00+00:00"),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["id"], "1")
        self.assertEqual(kept[0]["dup_count"], 1)

    def test_winner_prefers_richer_content_then_earliest(self):
        headline = "ראש הממשלה לשעבר בנימין נתניהו: ליברמן ואיזנקוט לוקחים מהגיבורים שלנו"
        rich = x_item("rich", "agg_a", title=headline, priority="critical",
                      summary=headline + " תתביישו! עוד המשך דברים ארוכים", published="2026-12-29T10:05:00+00:00")
        short = x_item("short", "agg_b", title=headline, priority="critical",
                       summary=headline, published="2026-12-29T10:00:00+00:00")
        kept, _ = dedup.dedupe_items([dict(short), dict(rich)])
        self.assertEqual(kept[0]["id"], "rich")

        # equal richness -> earliest published wins
        a = x_item("a", "agg_a", title="כותרת זהה לחלוטין לבדיקה", summary="summary_long_text_abc",
                   priority="high", published="2026-12-29T08:00:00+00:00")
        b = x_item("b", "agg_b", title="כותרת זהה לחלוטין לבדיקה", summary="summary_long_text_abc",
                   priority="high", published="2026-12-29T09:00:00+00:00")
        kept2, _ = dedup.dedupe_items([dict(b), dict(a)])
        self.assertEqual(kept2[0]["id"], "a")

    def test_note_is_idempotent_and_history_accumulates(self):
        base = x_item("1", "C14_news", title="כותרת זהה לשתי רשתות שונות", priority="critical")
        dup1 = x_item("2", "agg_a", title="כותרת זהה לשתי רשתות שונות", priority="critical")
        kept, _ = dedup.dedupe_items([dict(base), dict(dup1)])
        self.assertEqual(kept[0]["dup_count"], 1)
        note_once = kept[0]["note_fa"]
        self.assertEqual(note_once.count("پوشش هم‌زمان در"), 1)

        # re-running on an already-annotated winner must not duplicate the note
        kept2, _ = dedup.dedupe_items([dict(kept[0])])
        self.assertEqual(kept2[0]["note_fa"].count("پوشش هم‌زمان در"), 1)
        # apply_dup_note is also idempotent
        dedup.apply_dup_note(kept2[0])
        self.assertEqual(kept2[0]["note_fa"].count("پوشش هم‌زمان در"), 1)

        # new duplicate next run increments the historical count
        dup2 = x_item("3", "agg_b", title="כותרת זהה לשתי רשתות שונות", priority="critical",
                      published="2026-12-29T11:00:00+00:00")
        kept3, _ = dedup.dedupe_items([dict(kept2[0]), dict(dup2)])
        self.assertEqual(kept3[0]["dup_count"], 2)
        self.assertIn("پوشش هم‌زمان در 2 منبع دیگر", kept3[0]["note_fa"])
        self.assertEqual(kept3[0]["note_fa"].count("پوشش هم‌زمان در"), 1)


class TestSourcesXPriorityTier(unittest.TestCase):
    """dedup authority must follow `priority_tier` in sources_x.json."""

    def test_priority_tier_1_from_sources_x_is_authoritative_tier1(self):
        import json
        sx = json.loads((COLLECTOR_DIR / "sources_x.json").read_text(encoding="utf-8"))
        t1 = [a["handle"] for a in sx["accounts"] if a.get("priority_tier") == 1]
        t2 = [a["handle"] for a in sx["accounts"] if a.get("priority_tier") == 2]
        # handles absent from the legacy static TIER1_X_HANDLES set
        t1_handle = next(h for h in t1 if h.lower() not in dedup.TIER1_X_HANDLES)
        t2_handle = next(h for h in t2 if h.lower() not in dedup.TIER1_X_HANDLES)

        self.assertEqual(dedup.authority_score(x_item("a", t1_handle, title="כותרת")), 3)
        self.assertEqual(dedup.authority_score(x_item("b", t2_handle, title="כותרת")), 2)
        self.assertEqual(dedup.authority_score(x_item("c", "random_agg_x", title="כותרת")), 1)

        quote = 'השרים מפעילים לחץ על השב"כ להתערב בהפגנות'
        items = [
            x_item("p2", t2_handle, title=quote, priority="critical"),
            x_item("p1", t1_handle, title=quote, priority="critical"),
        ]
        kept, rep = dedup.dedupe_items(items)
        self.assertEqual(rep["removed"], 1)
        self.assertEqual(kept[0]["id"], "p1")  # Priority 1 beats Priority 2

        # Priority 2 still beats an unknown/aggregator handle
        items2 = [
            x_item("agg", "random_agg_x", title=quote, priority="critical"),
            x_item("p2b", t2_handle, title=quote, priority="critical"),
        ]
        kept2, rep2 = dedup.dedupe_items(items2)
        self.assertEqual(rep2["removed"], 1)
        self.assertEqual(kept2[0]["id"], "p2b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
