#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for the free Multi-Provider AI Waterfall Router (`collector/ai_router.py`).

Covers:
  * config block (`ai_router`) presence, provider order and exclusion of dead /
    credit-card-gated services (GitHub Models, Cerebras);
  * Gemini first success stops the waterfall (no wasted Groq/Pollinations calls);
  * Gemini 429/503 → second Gemini model → Groq → OpenRouter → SambaNova →
    keyless Pollinations automatic fallthrough;
  * per-run circuit breaker: 401/402/403 cools a provider for the rest of the run
    without repeated retries; 400 non-model stops once; 404 / model-decommissioned
    400 tries the next model and stops when the list is exhausted;
  * Pollinations prompt-length guard (>12,000 chars skipped cleanly), 402 cooled
    immediately, 413 skipped;
  * robust JSON extraction: fenced markdown blocks, prose-wrapped objects, raw
    JSON arrays/objects, malformed input rejected;
  * monitor.py integration: Tier-1 translation and ai_rescue route through the
    shared MultiAIRouter, keep provider attribution in the cache, and emit the
    `ai_router` telemetry block in stats.json.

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
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

COLLECTOR_DIR = Path(__file__).resolve().parent
if str(COLLECTOR_DIR) not in sys.path:
    sys.path.insert(0, str(COLLECTOR_DIR))

import ai_router as air  # noqa: E402
import monitor  # noqa: E402


def load_cfg():
    return json.loads((COLLECTOR_DIR / "sources_config.json").read_text(encoding="utf-8"))


ALL_KEYS = {
    "GEMINI_API_KEY": "AIzaTEST_gemini_1234567890abcd",
    "GROQ_API_KEY": "gsk_TESTgroqkey1234567890",
    "OPENROUTER_API_KEY": "sk-or-v1-TESTopenrouter1234567890",
    "SAMBANOVA_API_KEY": "sambanova_TEST_key_1234567890",
}


def http_error(url, code, body='{"error":{"message":"failure"}}'):
    return urllib.error.HTTPError(url, code, "Error", {}, io.BytesIO(body.encode("utf-8")))


def gemini_ok(obj):
    return {
        "candidates": [{
            "finishReason": "STOP",
            "content": {"parts": [{"text": json.dumps(obj, ensure_ascii=False)}]},
        }]
    }


def gemini_text(text):
    return {
        "candidates": [{
            "finishReason": "STOP",
            "content": {"parts": [{"text": text}]},
        }]
    }


def openai_ok(obj):
    content = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return {
        "choices": [{
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": content},
        }]
    }


class FakeHTTP:
    """Record every call and delegate to a handler(url, payload, timeout, headers)."""

    def __init__(self, handler):
        self.calls = []
        self.handler = handler

    def __call__(self, url, payload, timeout, headers=None):
        self.calls.append({"url": url, "payload": payload, "timeout": timeout, "headers": dict(headers or {})})
        return self.handler(url, payload, timeout, headers or {})

    def urls(self):
        return [c["url"] for c in self.calls]


def make_router(env=None, handler=None, cfg=None):
    cfg = cfg if cfg is not None else load_cfg()
    fake = FakeHTTP(handler or (lambda url, payload, timeout, headers: (_ for _ in ()).throw(AssertionError(url))))
    router = air.MultiAIRouter(cfg, post_json=fake, env=dict(env or {}))
    return router, fake


# --------------------------------------------------------------------------- #
# 1) config invariants
# --------------------------------------------------------------------------- #
class AIRouterConfigTests(unittest.TestCase):
    def test_config_block_present_with_free_priority_order(self):
        cfg = load_cfg()
        ar_cfg = cfg["ai_router"]
        self.assertTrue(ar_cfg["enabled"])
        self.assertEqual(ar_cfg["order"], ["gemini", "groq", "openrouter", "sambanova", "pollinations"])
        provs = ar_cfg["providers"]
        self.assertEqual(provs["gemini"]["env_key"], "GEMINI_API_KEY")
        self.assertEqual(provs["groq"]["env_key"], "GROQ_API_KEY")
        self.assertEqual(provs["openrouter"]["env_key"], "OPENROUTER_API_KEY")
        self.assertEqual(provs["sambanova"]["env_key"], "SAMBANOVA_API_KEY")
        self.assertFalse(provs["pollinations"]["requires_key"])
        self.assertEqual(provs["pollinations"]["max_prompt_chars"], 12000)
        self.assertEqual(provs["pollinations"]["timeout_seconds"], 25)
        self.assertIn("gemini-3.8-flash", provs["gemini"]["models"])
        self.assertIn("gemini-3.6-flash", provs["gemini"]["models"])
        self.assertEqual(provs["openrouter"]["models"][0], "openrouter/free")
        self.assertEqual(provs["groq"]["models"], ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"])
        self.assertEqual(cfg["translation"]["tier1"]["groq_model"], "openai/gpt-oss-120b")
        self.assertTrue(ar_cfg.get("note_fa", "").strip())
        # existing translation models stay untouched
        self.assertEqual(cfg["translation"]["tier1"]["gemini_model"], "gemini-3.8-flash")
        self.assertEqual(cfg["translation"]["tier1"]["gemini_fallback_model"], "gemini-3.6-flash")

    def test_dead_or_card_gated_services_not_registered(self):
        ar_cfg = load_cfg()["ai_router"]
        provs = ar_cfg["providers"]
        self.assertEqual(set(provs.keys()), {"gemini", "groq", "openrouter", "sambanova", "pollinations"})
        self.assertNotIn("github", ar_cfg["order"])
        self.assertNotIn("cerebras", ar_cfg["order"])
        for name, prov in provs.items():
            self.assertNotIn("github", str(prov.get("endpoint", "")).lower(), name)
            self.assertNotIn("cerebras", str(prov.get("endpoint", "")).lower(), name)

    def test_configured_providers_reflects_env_keys(self):
        cfg = load_cfg()
        r_none = air.MultiAIRouter(cfg, env={})
        self.assertEqual(r_none.configured_providers(), ["pollinations"])
        self.assertEqual(r_none.keyed_providers(), [])
        r_gem = air.MultiAIRouter(cfg, env={"GEMINI_API_KEY": ALL_KEYS["GEMINI_API_KEY"]})
        self.assertEqual(r_gem.configured_providers(), ["gemini", "pollinations"])
        self.assertEqual(r_gem.keyed_providers(), ["gemini"])
        r_all = air.MultiAIRouter(cfg, env=dict(ALL_KEYS))
        self.assertEqual(r_all.configured_providers(), ["gemini", "groq", "openrouter", "sambanova", "pollinations"])
        self.assertEqual(r_all.keyed_providers(), ["gemini", "groq", "openrouter", "sambanova"])


# --------------------------------------------------------------------------- #
# 2) core waterfall behaviour
# --------------------------------------------------------------------------- #
class AIRouterWaterfallTests(unittest.TestCase):
    def test_gemini_success_stops_before_other_providers(self):
        calls_seen = []

        def handler(url, payload, timeout, headers):
            calls_seen.append(url)
            if "gemini-3.8-flash" not in url:
                raise AssertionError("unexpected call: " + url)
            return gemini_ok({"items": []})

        router, fake = make_router(env=dict(ALL_KEYS), handler=handler)
        res = router.generate_json("hello", label="AI tier")
        self.assertEqual(res.provider, "gemini")
        self.assertEqual(res.model, "gemini-3.8-flash")
        self.assertEqual(json.loads(res.text), {"items": []})
        self.assertEqual(len(fake.calls), 1)
        call = fake.calls[0]
        self.assertIn("/models/gemini-3.8-flash:generateContent", call["url"])
        self.assertEqual(call["headers"].get("x-goog-api-key"), ALL_KEYS["GEMINI_API_KEY"])
        self.assertNotIn(ALL_KEYS["GEMINI_API_KEY"], call["url"])
        gen_cfg = call["payload"]["generationConfig"]
        self.assertEqual(gen_cfg.get("responseMimeType"), "application/json")
        self.assertEqual(gen_cfg.get("thinkingConfig"), {"thinkingLevel": "LOW"})
        self.assertEqual(call["timeout"], 90)
        tel = router.telemetry()
        self.assertEqual(tel["providers_used"], ["gemini"])
        self.assertEqual(tel["calls_by_provider"], {"gemini": 1})
        self.assertEqual(tel["providers_cooled_down"], [])
        self.assertEqual(tel["last_provider_used"], "gemini")
        self.assertEqual(tel["last_model_used"], "gemini-3.8-flash")
        self.assertEqual(tel["errors"], [])

    def test_gemini_429_falls_back_to_gemini_3_6_flash(self):
        def handler(url, payload, timeout, headers):
            if "gemini-3.8-flash" in url:
                raise http_error(url, 429, '{"error":{"message":"quota exceeded"}}')
            if "gemini-3.6-flash" in url:
                return gemini_ok({"verdicts": []})
            raise AssertionError("unexpected call: " + url)

        router, fake = make_router(env={"GEMINI_API_KEY": ALL_KEYS["GEMINI_API_KEY"]}, handler=handler)
        res = router.generate_json("hello", label="AI rescue")
        self.assertEqual(res.provider, "gemini")
        self.assertEqual(res.model, "gemini-3.6-flash")
        self.assertEqual(len(fake.calls), 2)
        self.assertIn("gemini-3.8-flash", fake.calls[0]["url"])
        self.assertIn("gemini-3.6-flash", fake.calls[1]["url"])
        errs = " | ".join(router.errors)
        self.assertIn("AI rescue (gemini/gemini-3.8-flash) failed", errs)
        self.assertIn("HTTP 429", errs)
        self.assertIn("gemini/gemini-3.8-flash", router.telemetry()["models_cooled_down"])
        # provider itself is still usable through its fallback model
        self.assertNotIn("gemini", router.telemetry()["providers_cooled_down"])

    def test_waterfall_gemini_to_groq_to_openrouter_to_sambanova_to_pollinations(self):
        def handler(url, payload, timeout, headers):
            if "generativelanguage.googleapis.com" in url:
                raise http_error(url, 503, '{"error":{"message":"backend overloaded"}}')
            if "api.groq.com" in url:
                raise http_error(url, 503, '{"error":{"message":"unavailable"}}')
            if "openrouter.ai" in url:
                raise http_error(url, 500, '{"error":{"message":"server error"}}')
            if "sambanova.ai" in url:
                raise http_error(url, 429, '{"error":{"message":"rate limited"}}')
            if "text.pollinations.ai" in url:
                return openai_ok({"verdicts": [{"id": 1, "keep": True}]})
            raise AssertionError("unexpected call: " + url)

        router, fake = make_router(env=dict(ALL_KEYS), handler=handler)
        res = router.generate_json("hello", label="AI tier")
        self.assertEqual(res.provider, "pollinations")
        self.assertEqual(res.model, "openai-fast")
        self.assertEqual(res.text, json.dumps({"verdicts": [{"id": 1, "keep": True}]}))

        hosts = []
        for c in fake.calls:
            for host in ("generativelanguage.googleapis.com", "api.groq.com", "openrouter.ai", "sambanova.ai", "text.pollinations.ai"):
                if host in c["url"]:
                    hosts.append(host)
                    break
        # strict priority order: once a provider is exhausted we never go back
        order_index = [("generativelanguage.googleapis.com", "api.groq.com", "openrouter.ai", "sambanova.ai", "text.pollinations.ai").index(h) for h in hosts]
        self.assertEqual(order_index, sorted(order_index))
        self.assertEqual(hosts[0], "generativelanguage.googleapis.com")
        self.assertEqual(hosts[-1], "text.pollinations.ai")

        tel = router.telemetry()
        self.assertEqual(tel["providers_used"], ["pollinations"])
        self.assertEqual(tel["calls_by_provider"], {
            "gemini": 2, "groq": 3, "openrouter": 1, "sambanova": 2, "pollinations": 1,
        })
        self.assertEqual(tel["providers_cooled_down"], ["gemini", "groq", "openrouter", "sambanova"])
        self.assertEqual(tel["last_provider_used"], "pollinations")
        self.assertEqual(tel["last_model_used"], "openai-fast")

        # request shapes per provider
        gem_sambanova = [c for c in fake.calls if "sambanova.ai" in c["url"]]
        self.assertEqual([c["payload"]["model"] for c in gem_sambanova], ["Meta-Llama-3.3-70B-Instruct", "DeepSeek-V3.1"])
        groq_calls = [c for c in fake.calls if "api.groq.com" in c["url"]]
        self.assertEqual([c["payload"]["model"] for c in groq_calls],
                         ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"])
        self.assertEqual(groq_calls[0]["payload"].get("response_format"), {"type": "json_object"})
        self.assertEqual(groq_calls[0]["headers"].get("Authorization"), f"Bearer {ALL_KEYS['GROQ_API_KEY']}")
        openrouter_calls = [c for c in fake.calls if "openrouter.ai" in c["url"]]
        self.assertEqual(openrouter_calls[0]["payload"]["model"], "openrouter/free")
        poll_calls = [c for c in fake.calls if "text.pollinations.ai" in c["url"]]
        self.assertEqual(poll_calls[0]["payload"]["model"], "openai-fast")
        self.assertEqual(poll_calls[0]["timeout"], 25)
        self.assertNotIn("Authorization", poll_calls[0]["headers"])
        self.assertIn("messages", poll_calls[0]["payload"])

    def test_gemini_429_falls_to_groq_and_gemini_stays_cooled_for_the_run(self):
        def handler(url, payload, timeout, headers):
            if "generativelanguage.googleapis.com" in url:
                raise http_error(url, 429, '{"error":{"message":"quota"}}')
            if "api.groq.com" in url:
                return openai_ok({"ok": True})
            raise AssertionError("unexpected call: " + url)

        router, fake = make_router(env={"GEMINI_API_KEY": ALL_KEYS["GEMINI_API_KEY"], "GROQ_API_KEY": ALL_KEYS["GROQ_API_KEY"]}, handler=handler)
        r1 = router.generate_json("first")
        self.assertEqual(r1.provider, "groq")
        self.assertEqual(r1.model, "openai/gpt-oss-120b")
        self.assertEqual(sum(1 for u in fake.urls() if "generativelanguage" in u), 2)
        self.assertEqual(router.telemetry()["providers_cooled_down"], ["gemini"])

        r2 = router.generate_json("second")
        self.assertEqual(r2.provider, "groq")
        # second call went straight to Groq: Gemini was NOT retried after cooldown
        self.assertEqual(sum(1 for u in fake.urls() if "generativelanguage" in u), 2)
        self.assertEqual(router.telemetry()["calls_by_provider"], {"gemini": 2, "groq": 2})
        self.assertEqual(router.telemetry()["providers_used"], ["groq"])

    def test_401_402_403_cools_provider_for_rest_of_run_without_retrying_models(self):
        for status in (401, 402, 403):
            with self.subTest(status=status):
                def handler(url, payload, timeout, headers, status=status):
                    if "generativelanguage.googleapis.com" in url:
                        raise http_error(url, status, '{"error":{"message":"unauthorized"}}')
                    if "api.groq.com" in url:
                        return openai_ok({"ok": True})
                    raise AssertionError("unexpected call: " + url)

                router, fake = make_router(
                    env={"GEMINI_API_KEY": ALL_KEYS["GEMINI_API_KEY"], "GROQ_API_KEY": ALL_KEYS["GROQ_API_KEY"]},
                    handler=handler,
                )
                r1 = router.generate_json("first")
                self.assertEqual(r1.provider, "groq")
                # 401/402/403 does not try the provider's fallback model
                self.assertEqual(sum(1 for u in fake.urls() if "generativelanguage" in u), 1)
                self.assertEqual(router.telemetry()["providers_cooled_down"], ["gemini"])

                r2 = router.generate_json("second")
                self.assertEqual(r2.provider, "groq")
                self.assertEqual(sum(1 for u in fake.urls() if "generativelanguage" in u), 1)
                self.assertEqual(router.telemetry()["calls_by_provider"], {"gemini": 1, "groq": 2})

    def test_400_non_model_error_stops_without_calling_other_providers(self):
        def handler(url, payload, timeout, headers):
            raise http_error(url, 400, '{"error":{"message":"bad request"}}')

        router, fake = make_router(env=dict(ALL_KEYS), handler=handler)
        res = router.generate_json("hello", label="AI tier")
        self.assertIsNone(res.text)
        self.assertEqual(res.provider, "")
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(len(router.errors), 1)
        self.assertIn("HTTP 400", router.errors[0])

    def test_groq_model_decommissioned_400_tries_next_model(self):
        def handler(url, payload, timeout, headers):
            if "api.groq.com" in url:
                if payload["model"] == "openai/gpt-oss-120b":
                    raise http_error(url, 400, '{"error":{"message":"model_decommissioned"}}')
                return openai_ok({"ok": True})
            raise AssertionError("unexpected call: " + url)

        router, fake = make_router(env={"GROQ_API_KEY": ALL_KEYS["GROQ_API_KEY"]}, handler=handler)
        res = router.generate_json("hello")
        self.assertEqual(res.provider, "groq")
        self.assertEqual(res.model, "openai/gpt-oss-20b")
        self.assertEqual(len(fake.calls), 2)

    def test_404_without_remaining_model_stops_cleanly(self):
        def handler(url, payload, timeout, headers):
            raise http_error(url, 404, '{"error":{"message":"model not found"}}')

        router, fake = make_router(env={"GEMINI_API_KEY": ALL_KEYS["GEMINI_API_KEY"]}, handler=handler)
        res = router.generate_json("hello", model_overrides={"gemini": ["gemini-3.8-flash"]})
        self.assertIsNone(res.text)
        self.assertEqual(len(fake.calls), 1)
        self.assertIn("HTTP 404", router.errors[0])

    def test_timeout_falls_through_to_next_provider(self):
        def handler(url, payload, timeout, headers):
            if "generativelanguage.googleapis.com" in url:
                raise TimeoutError("The read operation timed out")
            if "api.groq.com" in url:
                return openai_ok({"ok": True})
            raise AssertionError("unexpected call: " + url)

        router, fake = make_router(
            env={"GEMINI_API_KEY": ALL_KEYS["GEMINI_API_KEY"], "GROQ_API_KEY": ALL_KEYS["GROQ_API_KEY"]},
            handler=handler,
        )
        res = router.generate_json("hello", label="AI tier")
        self.assertEqual(res.provider, "groq")
        errs = " | ".join(router.errors)
        self.assertIn("TimeoutError", errs)
        self.assertIn("The read operation timed out", errs)

    def test_empty_gemini_text_falls_through_to_next_provider(self):
        def handler(url, payload, timeout, headers):
            if "generativelanguage.googleapis.com" in url:
                return {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "thinking...", "thought": True}]}}]}
            if "api.groq.com" in url:
                return openai_ok({"ok": True})
            raise AssertionError("unexpected call: " + url)

        router, fake = make_router(
            env={"GEMINI_API_KEY": ALL_KEYS["GEMINI_API_KEY"], "GROQ_API_KEY": ALL_KEYS["GROQ_API_KEY"]},
            handler=handler,
        )
        res = router.generate_json("hello", label="AI tier")
        self.assertEqual(res.provider, "groq")
        errs = " | ".join(router.errors)
        self.assertIn("returned empty text", errs)
        self.assertIn("MAX_TOKENS", errs)


# --------------------------------------------------------------------------- #
# 3) Pollinations guards
# --------------------------------------------------------------------------- #
class PollinationsGuardTests(unittest.TestCase):
    def test_prompt_over_12000_chars_skips_pollinations_without_calling_it(self):
        def handler(url, payload, timeout, headers):
            if "generativelanguage.googleapis.com" in url:
                raise http_error(url, 429, '{"error":{"message":"quota"}}')
            raise AssertionError("pollinations must be skipped, got: " + url)

        router, fake = make_router(env={"GEMINI_API_KEY": ALL_KEYS["GEMINI_API_KEY"]}, handler=handler)
        res = router.generate_json("x" * 12001, label="AI tier")
        self.assertIsNone(res.text)
        self.assertFalse(any("pollinations" in u for u in fake.urls()))
        self.assertNotIn("pollinations", router.telemetry()["calls_by_provider"])
        errs = " | ".join(router.errors)
        self.assertIn("skipped: prompt length 12001 exceeds 12000 chars", errs)
        # prompt-length skip is per call, not a cooldown
        self.assertNotIn("pollinations", router.telemetry()["providers_cooled_down"])

    def test_prompt_of_exactly_12000_chars_still_reaches_pollinations(self):
        def handler(url, payload, timeout, headers):
            if "generativelanguage.googleapis.com" in url:
                raise http_error(url, 429, '{"error":{"message":"quota"}}')
            if "text.pollinations.ai" in url:
                return openai_ok({"ok": True})
            raise AssertionError("unexpected call: " + url)

        router, fake = make_router(env={"GEMINI_API_KEY": ALL_KEYS["GEMINI_API_KEY"]}, handler=handler)
        res = router.generate_json("x" * 12000, label="AI tier")
        self.assertEqual(res.provider, "pollinations")
        self.assertEqual(sum(1 for u in fake.urls() if "text.pollinations.ai" in u), 1)

    def test_pollinations_402_is_respected_and_cooled_without_retrying(self):
        def handler(url, payload, timeout, headers):
            if "generativelanguage.googleapis.com" in url:
                raise http_error(url, 429, '{"error":{"message":"quota"}}')
            if "text.pollinations.ai" in url:
                raise http_error(url, 402, '{"error":{"message":"daily IP limit reached"}}')
            raise AssertionError("unexpected call: " + url)

        router, fake = make_router(env={"GEMINI_API_KEY": ALL_KEYS["GEMINI_API_KEY"]}, handler=handler)
        res = router.generate_json("hello", label="AI tier")
        self.assertIsNone(res.text)
        self.assertEqual(sum(1 for u in fake.urls() if "text.pollinations.ai" in u), 1)
        self.assertIn("pollinations", router.telemetry()["providers_cooled_down"])
        self.assertIn("HTTP 402", " | ".join(router.errors))

        before = len(fake.calls)
        res2 = router.generate_json("hello again", label="AI tier")
        self.assertIsNone(res2.text)
        # everything is cooled: no call at all on the next attempt of the same run
        self.assertEqual(len(fake.calls), before)

    def test_pollinations_413_is_skipped_without_cooldown(self):
        def handler(url, payload, timeout, headers):
            if "generativelanguage.googleapis.com" in url:
                raise http_error(url, 429, '{"error":{"message":"quota"}}')
            if "text.pollinations.ai" in url:
                raise http_error(url, 413, '{"error":{"message":"payload too large"}}')
            raise AssertionError("unexpected call: " + url)

        router, fake = make_router(env={"GEMINI_API_KEY": ALL_KEYS["GEMINI_API_KEY"]}, handler=handler)
        res = router.generate_json("hello", label="AI tier")
        self.assertIsNone(res.text)
        self.assertEqual(sum(1 for u in fake.urls() if "text.pollinations.ai" in u), 1)
        self.assertNotIn("pollinations", router.telemetry()["providers_cooled_down"])
        self.assertIn("HTTP 413", " | ".join(router.errors))


# --------------------------------------------------------------------------- #
# 4) JSON extraction
# --------------------------------------------------------------------------- #
class JsonExtractionTests(unittest.TestCase):
    def test_plain_object_and_array(self):
        self.assertEqual(air.extract_json('{"items":[1,2]}'), {"items": [1, 2]})
        self.assertEqual(air.extract_json('[{"id":0,"title_fa":"سلام"}]'), [{"id": 0, "title_fa": "سلام"}])

    def test_fenced_markdown_json(self):
        fenced = '```json\n{"items":[{"id":0,"title_fa":"ترجمه"}]}\n```'
        self.assertEqual(air.extract_json(fenced)["items"][0]["title_fa"], "ترجمه")
        fenced_arr = '```\n[{"id":1}]\n```'
        self.assertEqual(air.extract_json(fenced_arr), [{"id": 1}])

    def test_prose_wrapped_json_and_nested_braces_in_strings(self):
        text = 'Here is the JSON you asked for:\n{"items":[{"id":0,"title_fa":"متن با } و { داخل رشته"}]}\nThanks!'
        parsed = air.extract_json(text)
        self.assertEqual(parsed["items"][0]["title_fa"], "متن با } و { داخل رشته")

    def test_malformed_json_raises_value_error(self):
        with self.assertRaises(ValueError):
            air.extract_json("this is not json at all")
        with self.assertRaises(ValueError):
            air.extract_json("")
        with self.assertRaises(ValueError):
            air.extract_json(None)


# --------------------------------------------------------------------------- #
# 5) monitor.py integration (Tier-1 translation + ai_rescue)
# --------------------------------------------------------------------------- #
class MonitorIntegrationTests(unittest.TestCase):
    GEMINI = ALL_KEYS["GEMINI_API_KEY"]
    GROQ = ALL_KEYS["GROQ_API_KEY"]

    def test_ai_batch_uses_groq_after_gemini_429_and_parses_fenced_json(self):
        cfg = load_cfg()
        cache = {"schema": 1, "entries": {}}
        calls = []
        fenced = "```json\n" + json.dumps({"items": [
            {"id": 0, "title_fa": "ترجمهٔ گروک", "summary_fa": "خلاصه", "note_fa": "یادداشت", "claim_status_fa": "گزارش رسانه‌ای"}
        ]}, ensure_ascii=False) + "\n```"

        def fake_post(url, payload, timeout, headers=None):
            calls.append((url, payload, headers or {}))
            if "generativelanguage.googleapis.com" in url:
                raise http_error(url, 429, '{"error":{"message":"quota exhausted"}}')
            if "api.groq.com" in url:
                return {"choices": [{"finish_reason": "stop", "message": {"content": fenced}}]}
            raise AssertionError("unexpected call: " + url)

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": self.GEMINI, "GROQ_API_KEY": self.GROQ}, clear=False), \
             mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            tr = monitor.Translator(cfg, cache)
            rows = [{"id": 0, "title": "כותרת", "summary": "", "category": "", "source": ""}]
            res = tr._ai_batch(rows)

        self.assertIsInstance(res, list)
        self.assertEqual(res[0]["title_fa"], "ترجمهٔ گروک")
        self.assertEqual(tr.ai_model_used, "openai/gpt-oss-120b")
        self.assertEqual(tr.ai_provider_used, "groq")
        self.assertEqual(sum(1 for u, _, _ in calls if "generativelanguage" in u), 2)
        self.assertEqual(sum(1 for u, _, _ in calls if "api.groq.com" in u), 1)
        tel = tr.router.telemetry()
        self.assertEqual(tel["providers_used"], ["groq"])
        self.assertEqual(tel["providers_cooled_down"], ["gemini"])
        self.assertTrue(any("HTTP 429" in e for e in tr.last_errors), tr.last_errors)

    def test_ai_batch_falls_to_keyless_pollinations_and_cache_trusts_its_source(self):
        cfg = load_cfg()
        cache = {"schema": 1, "entries": {}}
        pollinations_resp = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({
            "items": [{"id": 0, "title_fa": "ترجمهٔ پولینیشن", "summary_fa": "خلاصه", "note_fa": "یادداشت", "claim_status_fa": "گزارش رسانه‌ای"}]
        }, ensure_ascii=False)}}]}

        def fake_post(url, payload, timeout, headers=None):
            if "generativelanguage.googleapis.com" in url:
                raise http_error(url, 429, '{"error":{"message":"quota"}}')
            if "text.pollinations.ai" in url:
                return pollinations_resp
            raise AssertionError("unexpected call: " + url)

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": self.GEMINI, "GROQ_API_KEY": "", "OPENROUTER_API_KEY": "", "SAMBANOVA_API_KEY": ""}, clear=False), \
             mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            tr = monitor.Translator(cfg, cache)
            res = tr._ai_batch([{"id": 0, "title": "כותרת", "summary": "", "category": "", "source": ""}])
            tr.put("כותרת", "ترجمهٔ پولینیشن", "pollinations")

        self.assertIsInstance(res, list)
        self.assertEqual(tr.ai_provider_used, "pollinations")
        self.assertEqual(tr.ai_model_used, "openai-fast")
        self.assertIsNotNone(tr.lookup_valid("כותרת"))
        self.assertTrue(monitor.Translator._is_ai_source("pollinations"))
        self.assertTrue(monitor.Translator._is_ai_source("openrouter"))
        self.assertTrue(monitor.Translator._is_ai_source("sambanova"))
        self.assertFalse(monitor.Translator._is_ai_source("google_free"))

    def test_ai_batch_accepts_raw_json_array(self):
        cfg = load_cfg()
        cache = {"schema": 1, "entries": {}}
        raw_array = [{"id": 0, "title_fa": "آرایه", "summary_fa": "خلاصه", "note_fa": "یادداشت", "claim_status_fa": "گزارش رسانه‌ای"}]

        def fake_post(url, payload, timeout, headers=None):
            return gemini_ok(raw_array)

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": self.GEMINI, "GROQ_API_KEY": ""}, clear=False), \
             mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            tr = monitor.Translator(cfg, cache)
            res = tr._ai_batch([{"id": 0, "title": "כותרת", "summary": "", "category": "", "source": ""}])
        self.assertEqual(res[0]["title_fa"], "آرایه")

    def test_run_ai_rescue_falls_back_to_groq_when_gemini_quota_exhausted(self):
        cfg = load_cfg()
        cache = {"schema": 1, "entries": {}}
        tiers = {"kann_news": 1, "nivraskin": 2}
        items = [
            rejected_item("x_t1", "kann_news"),
            rejected_item("x_t2", "nivraskin"),
        ]
        calls = []

        def fake_post(url, payload, timeout, headers=None):
            calls.append(url)
            if "generativelanguage.googleapis.com" in url:
                raise http_error(url, 429, '{"error":{"message":"quota"}}')
            if "api.groq.com" in url:
                content = json.dumps({"verdicts": [
                    {"id": 1, "keep": True, "axis": "intel", "confidence": 0.9, "reason_fa": "مرتبط با محور اطلاعات"},
                    {"id": 2, "keep": False, "axis": None, "confidence": 0.1, "reason_fa": "نامرتبط"},
                ]}, ensure_ascii=False)
                return {"choices": [{"finish_reason": "stop", "message": {"content": content}}]}
            raise AssertionError("unexpected call: " + url)

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": self.GEMINI, "GROQ_API_KEY": self.GROQ}, clear=False), \
             mock.patch.object(monitor, "http_post_json", side_effect=fake_post):
            rep = monitor.run_ai_rescue(items, handle_tiers=tiers, cache=cache, cfg=cfg,
                                        gemini_key="KEY123", now=datetime(2027, 1, 2, 0, 0, tzinfo=timezone.utc))

        self.assertEqual(rep["kept"], 1)
        self.assertEqual(rep["kept_fresh"], 1)
        self.assertEqual(rep["provider_used"], "groq")
        self.assertEqual(rep["model_used"], "openai/gpt-oss-120b")
        self.assertEqual(rep["checked"], 2)
        self.assertEqual(sum(1 for u in calls if "generativelanguage" in u), 2)
        self.assertEqual(sum(1 for u in calls if "api.groq.com" in u), 1)
        self.assertEqual(rep["decisions"]["x_t1"]["axis"], "intel")
        self.assertFalse(rep["decisions"]["x_t2"]["keep"])
        self.assertEqual(len(cache["ai_rescue"]["entries"]), 2)

    def test_run_ai_rescue_without_any_key_skips_without_calling_keyless(self):
        cfg = load_cfg()
        cache = {"schema": 1, "entries": {}}
        tiers = {"kann_news": 1}
        items = [rejected_item("x_t1", "kann_news")]
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": "", "OPENROUTER_API_KEY": "", "SAMBANOVA_API_KEY": ""}, clear=False), \
             mock.patch.object(monitor, "http_post_json", side_effect=AssertionError("no call expected")):
            rep = monitor.run_ai_rescue(items, handle_tiers=tiers, cache=cache, cfg=cfg, gemini_key="",
                                        now=datetime(2027, 1, 2, 0, 0, tzinfo=timezone.utc))
        self.assertEqual(rep["checked"], 0)
        self.assertTrue(any("GEMINI_API_KEY" in e for e in rep["errors"]), rep["errors"])
        self.assertEqual(rep["decisions"], {})

    def test_full_run_shared_router_cooldown_and_ai_router_telemetry(self):
        now = datetime.now(timezone.utc)
        rejected_t1 = self._raw_item(
            "9100000000000000001", "kann_news",
            "דיווח מיוחד מהשטח: המפקדים העבירו הודעה דחופה",
            "לפי העדכון האחרון, הכוחות קיבלו הנחיות חדשות לקראת הלילה", now,
        )
        kept_keyword = self._raw_item(
            "9100000000000000002", "kann_news",
            "תקיפה באיראן: דיווח ראשוני על שיגורים",
            "דיווח על תקיפה באיראן וטילים בליסטיים", now,
        )
        fetched = [rejected_t1, kept_keyword]
        free_status = {
            "attempted": True, "queries_configured": 1, "queries_ok": 1,
            "engines": {"duckduckgo_html": {"requests": 1, "ok": 1, "blocked": 0, "errors": 0, "links_found": 2, "last_error": None},
                        "bing_rss": {"requests": 0, "ok": 0, "blocked": 0, "errors": 0, "links_found": 0, "last_error": None}},
            "links_found": 2, "video_links_accepted": 2, "non_video_links_skipped": 0,
        }
        gemini_calls = []
        groq_calls = []

        def fake_post(url, payload, timeout, headers=None):
            if "generativelanguage.googleapis.com" in url:
                gemini_calls.append(url)
                raise http_error(url, 429, '{"error":{"message":"quota exceeded"}}')
            if "api.groq.com" in url:
                groq_calls.append(url)
                text = payload["messages"][0]["content"]
                if "CANDIDATES (one JSON object per line)" in text:
                    return openai_ok({"verdicts": [{
                        "id": 1, "keep": True, "axis": "intel", "confidence": 0.88,
                        "reason_fa": "گزارش میدانی دربارهٔ آماده‌باش نیروهای امنیتی.",
                    }]})
                return openai_ok({"items": [
                    {"id": 0, "title_fa": "ترجمهٔ نخست", "summary_fa": "خلاصهٔ نخست", "note_fa": "یادداشت", "claim_status_fa": "گزارش رسانه‌ای"},
                    {"id": 1, "title_fa": "ترجمهٔ دوم", "summary_fa": "خلاصهٔ دوم", "note_fa": "یادداشت", "claim_status_fa": "گزارش رسانه‌ای"},
                ]})
            raise AssertionError("unexpected call: " + url)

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
                env["GEMINI_API_KEY"] = self.GEMINI
                env["GROQ_API_KEY"] = self.GROQ
                env.pop("OPENROUTER_API_KEY", None)
                env.pop("SAMBANOVA_API_KEY", None)
                with mock.patch("builtins.print"):
                    rc = monitor.run(monitor.parse_args([]))
            self.assertEqual(rc, 0)
            feed = json.loads((tmp / "feed.json").read_text(encoding="utf-8"))
            stats = json.loads((tmp / "stats.json").read_text(encoding="utf-8"))

        # shared per-run router: gemini hit only twice (both models once in rescue), then cooled
        self.assertEqual(len(gemini_calls), 2)
        self.assertEqual(len(groq_calls), 2)  # 1 rescue + 1 translation batch
        ar_stats = stats["ai_router"]
        for key in ("providers_configured", "providers_used", "providers_cooled_down", "calls_by_provider",
                    "last_provider_used", "last_model_used", "errors"):
            self.assertIn(key, ar_stats)
        self.assertEqual(ar_stats["providers_used"], ["groq"])
        self.assertEqual(ar_stats["providers_cooled_down"], ["gemini"])
        self.assertEqual(ar_stats["calls_by_provider"], {"gemini": 2, "groq": 2})
        self.assertEqual(ar_stats["last_provider_used"], "groq")
        self.assertEqual(ar_stats["last_model_used"], "openai/gpt-oss-120b")
        self.assertTrue(any("HTTP 429" in e for e in ar_stats["errors"]))
        self.assertIn("gemini", ar_stats["providers_configured"])
        self.assertIn("groq", ar_stats["providers_configured"])
        self.assertIn("pollinations", ar_stats["providers_configured"])

        ft = stats["filter_telemetry"]
        self.assertEqual(ft["ai_rescue_kept"], 1)
        self.assertEqual(ft["ai_rescue_provider_used"], "groq")
        self.assertEqual(ft["ai_rescue_model_used"], "openai/gpt-oss-120b")
        self.assertEqual(stats["translation"]["tier1_configured"], True)
        self.assertEqual(stats["translation"]["tier1_provider_used"], "groq")
        self.assertEqual(stats["translation"]["untranslated_items"], 0)

        self.assertEqual(feed["total_items"], 2)
        for it in feed["items"]:
            self.assertEqual(it["translation_source"], "groq")
            self.assertNotEqual(it["title_fa"], it["title"])
        self.assertTrue(any(it.get("filter_source") == "ai_rescue" for it in feed["items"]))

    @staticmethod
    def _raw_item(key, handle, title, summary, published):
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


def rejected_item(item_id, handle, title=None, summary=None, language="he", is_video=True, source_type="x"):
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


if __name__ == "__main__":
    unittest.main()
