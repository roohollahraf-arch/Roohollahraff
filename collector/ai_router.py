#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Multi-provider free AI waterfall router (no paid APIs, no credit cards).

The collector's two AI layers — Tier-1 translation (`Translator._ai_batch`) and
the second-chance classifier (`run_ai_rescue`) — both call ``MultiAIRouter``.
Providers are tried in the order configured under ``ai_router`` in
``collector/sources_config.json``:

    1. gemini      (GEMINI_API_KEY, native generateContent JSON API)
    2. groq        (GROQ_API_KEY, OpenAI-compatible chat completions)
    3. openrouter  (OPENROUTER_API_KEY, OpenAI-compatible, ``openrouter/free``)
    4. sambanova   (SAMBANOVA_API_KEY, OpenAI-compatible)
    5. pollinations (KEYLESS, anonymous last-resort fallback)

Resilience rules (per run):
  * ``401`` / ``402`` / ``403`` → the provider is cooled down for the rest of
    the run (no repeated retries) and the router moves to the next provider.
  * ``429`` / ``5xx`` / timeout / network error / empty answer → the failing
    model is cooled down for the rest of the run, the provider's next model is
    tried, and when none is left the next provider is tried immediately.
  * ``404`` or a model-missing ``400`` → next model of the same provider; if the
    list is exhausted the router stops cleanly (a configuration problem, not a
    transient one that other providers would fix).
  * ``413`` or a prompt longer than a provider's ``max_prompt_chars`` (12,000
    chars for Pollinations) → the provider is skipped cleanly without retrying.
  * Any other ``4xx`` (e.g. a plain ``400``) → the call stops and reports the
    error once instead of hammering other providers.

The module is pure Python standard library and has no import-time dependency on
``monitor.py`` (the HTTP client is injected), so it can be unit-tested alone.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_ORDER: Tuple[str, ...] = ("gemini", "groq", "openrouter", "sambanova", "pollinations")

DEFAULT_PROVIDERS: Dict[str, Dict[str, Any]] = {
    "gemini": {
        "kind": "gemini",
        "enabled": True,
        "requires_key": True,
        "env_key": "GEMINI_API_KEY",
        "endpoint": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        "models": ["gemini-3.8-flash", "gemini-3.6-flash"],
        "thinking_level": "LOW",
        "timeout_seconds": 90,
    },
    "groq": {
        "kind": "openai",
        "enabled": True,
        "requires_key": True,
        "env_key": "GROQ_API_KEY",
        "endpoint": "https://api.groq.com/openai/v1/chat/completions",
        "models": ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "openai/gpt-oss-20b"],
        "timeout_seconds": 60,
        "temperature": 0.2,
        "json_mode": True,
    },
    "openrouter": {
        "kind": "openai",
        "enabled": True,
        "requires_key": True,
        "env_key": "OPENROUTER_API_KEY",
        "endpoint": "https://openrouter.ai/api/v1/chat/completions",
        "models": ["openrouter/free"],
        "timeout_seconds": 60,
        "temperature": 0.2,
    },
    "sambanova": {
        "kind": "openai",
        "enabled": True,
        "requires_key": True,
        "env_key": "SAMBANOVA_API_KEY",
        "endpoint": "https://api.sambanova.ai/v1/chat/completions",
        "models": ["Meta-Llama-3.3-70B-Instruct", "DeepSeek-V3.1"],
        "timeout_seconds": 60,
        "temperature": 0.2,
    },
    "pollinations": {
        "kind": "openai",
        "enabled": True,
        "requires_key": False,
        "env_key": "",
        "endpoint": "https://text.pollinations.ai/openai",
        "models": ["openai-fast"],
        "timeout_seconds": 25,
        "temperature": 0.2,
        "max_prompt_chars": 12000,
    },
}

# HTTP statuses that mean "this provider is unusable for the rest of the run".
COOL_PROVIDER_CODES = (401, 402, 403)
# HTTP statuses (and None = timeout / network) worth trying on the next model or provider.
TRANSIENT_ERROR_CODES = (408, 425, 429, 500, 502, 503, 504)
# OpenAI-compatible providers report a retired/unknown model as HTTP 400 with one of these hints.
MODEL_MISSING_400_HINTS = (
    "model_decommissioned",
    "decommission",
    "model_not_found",
    "model not found",
    "does not exist",
    "no such model",
    "invalid model",
    "unknown model",
)

_KEY_ASSIGN_RE = re.compile(r"(?i)\b(key|api_key|apikey|access_token|token)=([^&\s\"'<>]+)")
_AIZA_RE = re.compile(r"AIza[0-9A-Za-z_\-]{8,}")
_GSK_RE = re.compile(r"gsk_[0-9A-Za-z]{8,}")
_SK_RE = re.compile(r"sk-[0-9A-Za-z_\-]{8,}")


def default_config() -> Dict[str, Any]:
    """Return a fresh copy of the built-in ``ai_router`` config block."""
    return {
        "enabled": True,
        "order": list(DEFAULT_ORDER),
        "providers": {name: dict(prov) for name, prov in DEFAULT_PROVIDERS.items()},
    }


# ---- telemetry / error hygiene --------------------------------------------- #
def sanitize_error_text(text: Any, secret: str = "", limit: int = 300) -> str:
    """Collapse whitespace, redact anything that looks like a key, and cap length."""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if secret:
        s = s.replace(secret, "***")
    s = _KEY_ASSIGN_RE.sub(r"\1=***", s)
    s = _AIZA_RE.sub("***", s)
    s = _GSK_RE.sub("***", s)
    s = _SK_RE.sub("***", s)
    return s[:limit]


def _http_status(exc: BaseException) -> Optional[int]:
    code = getattr(exc, "code", None)
    return code if isinstance(code, int) else None


def _exception_body(exc: BaseException) -> str:
    fp = getattr(exc, "fp", None)
    if fp is None:
        return ""
    try:
        raw = fp.read()
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "ignore")
        return str(raw or "")
    except Exception:  # noqa: BLE001
        return ""


def exception_detail(exc: BaseException, secret: str = "", limit: int = 300, body: Optional[str] = None) -> str:
    """Best-effort HTTP status + sanitized response-body snippet for an API error."""
    code = _http_status(exc)
    if body is None:
        body = _exception_body(exc)
    snippet = sanitize_error_text(body, secret, limit)
    if not snippet:
        reason = getattr(exc, "reason", None) or str(exc) or type(exc).__name__
        snippet = sanitize_error_text(reason, secret, limit)
    if code is not None:
        return f"HTTP {code}: {snippet}" if snippet else f"HTTP {code}"
    return snippet or type(exc).__name__


def _looks_like_model_missing(text: Any) -> bool:
    s = str(text or "").lower()
    return any(hint in s for hint in MODEL_MISSING_400_HINTS)


# ---- JSON extraction (fenced blocks, prose-wrapped arrays/objects) --------- #
def _balanced_json_scan(text: str) -> Any:
    """Find the first balanced JSON object/array anywhere in ``text``."""
    for opener, closer in (("{", "}"), ("[", "]")):
        start = 0
        while True:
            i = text.find(opener, start)
            if i < 0:
                break
            depth = 0
            in_str = False
            esc = False
            j = i
            while j < len(text):
                ch = text[j]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                else:
                    if ch == '"':
                        in_str = True
                    elif ch == opener:
                        depth += 1
                    elif ch == closer:
                        depth -= 1
                        if depth == 0:
                            try:
                                return json.loads(text[i:j + 1])
                            except Exception:  # noqa: BLE001
                                break
                j += 1
            start = i + 1
    return None


def extract_json(raw_text: Any) -> Any:
    """Parse model output into JSON.

    Handles plain JSON, fenced ```json ... ``` blocks, prose wrapped around a
    JSON object/array, and raw top-level arrays or objects.  Raises ``ValueError``
    when no usable JSON can be found.
    """
    if raw_text is None:
        raise ValueError("empty AI output")
    text = str(raw_text).lstrip("\ufeff").strip()
    if not text:
        raise ValueError("empty AI output")
    candidates: List[str] = []
    if text.startswith("```"):
        stripped = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", text)
        stripped = re.sub(r"```\s*$", "", stripped).strip()
        if stripped:
            candidates.append(stripped)
    if "```" in text:
        for m in re.finditer(r"```[A-Za-z0-9_-]*\s*(.*?)```", text, re.S):
            inner = (m.group(1) or "").strip()
            if inner:
                candidates.append(inner)
    candidates.append(text)
    for cand in candidates:
        try:
            return json.loads(cand)
        except Exception:  # noqa: BLE001
            continue
    found = _balanced_json_scan(text)
    if found is not None:
        return found
    raise ValueError("no JSON object/array found in AI output")


# ---- HTTP + response parsing ----------------------------------------------- #
def default_post_json(url: str, payload: Dict[str, Any], timeout: int, headers: Optional[Dict[str, str]] = None) -> Any:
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
        raw = resp.read().decode("utf-8", "ignore")
    return json.loads(raw) if raw.strip() else {}


def gemini_extract_text(resp: Any) -> Tuple[str, str, str]:
    """Return (text, finishReason, blockReason) from a generateContent response."""
    if not isinstance(resp, dict):
        return "", "", ""
    block = ""
    pf = resp.get("promptFeedback")
    if isinstance(pf, dict):
        block = str(pf.get("blockReason") or "")
    cands = resp.get("candidates") or []
    if not cands or not isinstance(cands[0], dict):
        return "", "", block
    c0 = cands[0]
    finish = str(c0.get("finishReason") or "")
    parts = (c0.get("content") or {}).get("parts") or []
    chunks = [
        p.get("text")
        for p in parts
        if isinstance(p, dict) and not p.get("thought") and isinstance(p.get("text"), str)
    ]
    return "".join(chunks), finish, block


def openai_extract_text(resp: Any) -> Tuple[str, str, str]:
    """Return (text, finishReason, blockReason) from an OpenAI-compatible response."""
    if not isinstance(resp, dict):
        return "", "", ""
    choices = resp.get("choices")
    if not isinstance(choices, list) or not choices:
        block = ""
        err = resp.get("error")
        if isinstance(err, dict):
            block = str(err.get("message") or err.get("code") or "")
        elif err:
            block = str(err)
        elif resp.get("message"):
            block = str(resp.get("message"))
        return "", "", block
    c0 = choices[0] if isinstance(choices[0], dict) else {}
    finish = str(c0.get("finish_reason") or "")
    msg = c0.get("message") if isinstance(c0.get("message"), dict) else {}
    content = msg.get("content")
    if content is None:
        content = c0.get("text")
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content
        )
    if content is None:
        content = ""
    return (content if isinstance(content, str) else str(content)), finish, ""


@dataclass
class RouterResult:
    text: Optional[str] = None
    provider: str = ""
    model: str = ""
    attempts: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.text)


class MultiAIRouter:
    """Free multi-provider AI waterfall with per-run circuit-breaker/cooldown."""

    def __init__(
        self,
        cfg: Optional[Dict[str, Any]] = None,
        *,
        post_json: Optional[Any] = None,
        on_error: Optional[Any] = None,
        env: Optional[Any] = None,
        keys: Optional[Dict[str, Any]] = None,
    ):
        self.cfg = cfg if isinstance(cfg, dict) else {}
        raw = self.cfg.get("ai_router")
        self.acfg: Dict[str, Any] = raw if isinstance(raw, dict) else {}
        self.enabled = bool(self.acfg.get("enabled", True))

        raw_providers = self.acfg.get("providers") if isinstance(self.acfg.get("providers"), dict) else {}
        merged: Dict[str, Dict[str, Any]] = {}
        for name in DEFAULT_ORDER:
            prov = dict(DEFAULT_PROVIDERS[name])
            override = raw_providers.get(name)
            if isinstance(override, dict):
                prov.update(override)
            merged[name] = prov
        for name, override in raw_providers.items():
            if name not in merged and isinstance(override, dict):
                merged[str(name)] = dict(override)
        self.providers = merged

        raw_order = self.acfg.get("order")
        if isinstance(raw_order, list) and raw_order:
            order = [str(n) for n in raw_order if str(n) in merged]
        else:
            order = list(DEFAULT_ORDER)
        self.order = order

        self.env = os.environ if env is None else env
        self.keys: Dict[str, str] = {str(k): str(v or "").strip() for k, v in (keys or {}).items()}
        self.post_json = post_json or default_post_json
        self.on_error = on_error
        try:
            self.max_errors = max(5, int(self.acfg.get("max_errors", 40) or 40))
        except Exception:  # noqa: BLE001
            self.max_errors = 40

        self.calls_by_provider: Dict[str, int] = {}
        self.providers_used: List[str] = []
        self.cooled_down: List[str] = []
        self._cooled_down_set: set = set()
        self._cooled_models: set = set()
        self.errors: List[str] = []
        self.last_provider_used = ""
        self.last_model_used = ""
        self._last_keys: Optional[Dict[str, str]] = None

    # ---- config / keys ---------------------------------------------------- #
    @staticmethod
    def _requires_key(prov: Dict[str, Any]) -> bool:
        return bool(prov.get("requires_key", bool(prov.get("env_key"))))

    def _key_for(self, name: str, prov: Dict[str, Any], keys: Optional[Dict[str, str]]) -> str:
        if isinstance(keys, dict) and name in keys:
            return str(keys.get(name) or "").strip()
        if name in self.keys:
            return str(self.keys.get(name) or "").strip()
        env_key = prov.get("env_key")
        if not env_key:
            return ""
        try:
            return str(self.env.get(env_key, "") or "").strip()
        except Exception:  # noqa: BLE001
            return ""

    def configured_providers(self, keys: Optional[Dict[str, str]] = None) -> List[str]:
        """Providers enabled and ready (key present, or keyless) in priority order."""
        ks = keys if isinstance(keys, dict) else (self._last_keys if self._last_keys is not None else self.keys)
        out: List[str] = []
        for name in self.order:
            prov = self.providers.get(name) or {}
            if not prov.get("enabled", True):
                continue
            if self._requires_key(prov) and not self._key_for(name, prov, ks):
                continue
            out.append(name)
        return out

    def keyed_providers(self, keys: Optional[Dict[str, str]] = None) -> List[str]:
        """Configured providers that require an API key (the keyed AI layer gate)."""
        ks = keys if isinstance(keys, dict) else (self._last_keys if self._last_keys is not None else self.keys)
        out: List[str] = []
        for name in self.configured_providers(keys=ks):
            prov = self.providers.get(name) or {}
            if self._requires_key(prov):
                out.append(name)
        return out

    # ---- telemetry / cooldown helpers ------------------------------------- #
    def _log(self, msg: str, sink: Optional[Any] = None) -> None:
        self.errors.append(msg)
        if len(self.errors) > self.max_errors:
            del self.errors[:-self.max_errors]
        target = sink if sink is not None else self.on_error
        if callable(target):
            try:
                target(msg)
            except Exception:  # noqa: BLE001
                pass

    def _cool_down(self, name: str) -> None:
        if name not in self._cooled_down_set:
            self._cooled_down_set.add(name)
            self.cooled_down.append(name)

    def _has_remaining_model(self, name: str, models: List[str]) -> bool:
        return any((name, m) not in self._cooled_models for m in models)

    def telemetry(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "providers_order": list(self.order),
            "providers_configured": self.configured_providers(),
            "providers_used": list(self.providers_used),
            "providers_cooled_down": list(self.cooled_down),
            "models_cooled_down": [f"{n}/{m}" for (n, m) in sorted(self._cooled_models)],
            "calls_by_provider": dict(self.calls_by_provider),
            "last_provider_used": self.last_provider_used,
            "last_model_used": self.last_model_used,
            "errors": self.errors[-10:],
            "note_fa": (
                "زنجیرهٔ چندموتورهٔ هوش مصنوعی رایگان بدون کارت بانکی و مستقل از اعتبار اپ: "
                "ترتیب تلاش gemini → groq → openrouter → sambanova → pollinations (بدون کلید، آخرین پناه). "
                "خطای ۴۰۱/۴۰۲/۴۰۳ موتور را تا پایان اجرا خاموش می‌کند؛ ۴۲۹/۵xx/تایم‌اوت یا پاسخ خالی، مدل را "
                "خاموش و به مدل بعدی و سپس موتور بعدی منتقل می‌شود؛ ۴۱۳ یا پرامپت بیش از ۱۲٬۰۰۰ نویسه "
                "Pollinations را بدون تلاش دوباره رد می‌کند. providers_configured موتورهای آمادهٔ دارای کلید "
                "(و Pollinations بدون کلید) و providers_used موتورهایی است که در این اجرا پاسخ معتبر دادند."
            ),
        }

    # ---- provider HTTP calls ---------------------------------------------- #
    def _post_gemini(self, prov: Dict[str, Any], model: str, prompt: str, key: str, timeout_s: int) -> Any:
        endpoint = str(prov.get("endpoint") or DEFAULT_PROVIDERS["gemini"]["endpoint"])
        if "{model}" in endpoint:
            url = endpoint.replace("{model}", urllib.parse.quote(model, safe=""))
        else:
            url = f"{endpoint.rstrip('/')}/{urllib.parse.quote(model, safe='')}:generateContent"
        gen_cfg: Dict[str, Any] = {"responseMimeType": "application/json"}
        thinking = str(prov.get("thinking_level") or "").strip()
        if thinking:
            gen_cfg["thinkingConfig"] = {"thinkingLevel": thinking.upper()}
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": gen_cfg,
        }
        return self.post_json(url, payload, timeout_s, headers={"x-goog-api-key": key})

    def _post_openai(self, prov: Dict[str, Any], model: str, prompt: str, key: str, timeout_s: int) -> Any:
        url = str(prov.get("endpoint") or "")
        headers: Dict[str, str] = {}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        payload: Dict[str, Any] = {"model": model, "messages": [{"role": "user", "content": prompt}]}
        temp = prov.get("temperature")
        if temp is not None:
            try:
                payload["temperature"] = float(temp)
            except Exception:  # noqa: BLE001
                pass
        if prov.get("json_mode"):
            payload["response_format"] = {"type": "json_object"}
        max_tokens = prov.get("max_tokens")
        if max_tokens:
            try:
                payload["max_tokens"] = int(max_tokens)
            except Exception:  # noqa: BLE001
                pass
        return self.post_json(url, payload, timeout_s, headers=headers)

    def _attempt(
        self,
        name: str,
        prov: Dict[str, Any],
        model: str,
        prompt: str,
        key: str,
        timeout_s: int,
    ) -> Dict[str, Any]:
        t0 = time.time()
        kind = str(prov.get("kind") or "openai").strip().lower()
        try:
            if kind == "gemini":
                resp = self._post_gemini(prov, model, prompt, key, timeout_s)
                text, finish, block = gemini_extract_text(resp)
            else:
                resp = self._post_openai(prov, model, prompt, key, timeout_s)
                text, finish, block = openai_extract_text(resp)
        except Exception as exc:  # noqa: BLE001
            elapsed = time.time() - t0
            code = _http_status(exc)
            body = _exception_body(exc)
            detail = exception_detail(exc, key or "", body=body)
            model_missing = code == 400 and _looks_like_model_missing(body + " " + detail)
            return {
                "status": "error",
                "provider": name,
                "model": model,
                "code": code,
                "type": type(exc).__name__,
                "detail": detail,
                "elapsed": elapsed,
                "model_missing": bool(model_missing),
            }
        elapsed = time.time() - t0
        if not (text or "").strip():
            return {
                "status": "empty",
                "provider": name,
                "model": model,
                "finish": finish or "",
                "block": block or "",
                "elapsed": elapsed,
            }
        return {
            "status": "ok",
            "provider": name,
            "model": model,
            "text": text,
            "elapsed": elapsed,
        }

    # ---- main entry point -------------------------------------------------- #
    def generate_json(
        self,
        prompt: str,
        *,
        label: str = "AI",
        keys: Optional[Dict[str, Any]] = None,
        model_overrides: Optional[Dict[str, List[str]]] = None,
        error_sink: Optional[Any] = None,
    ) -> RouterResult:
        """Send one prompt through the waterfall; return the first valid text.

        The returned text is the raw model answer (usually JSON, possibly fenced);
        callers parse it with :func:`extract_json`.  ``RouterResult.text`` is
        ``None`` when every provider failed.
        """
        self.last_provider_used = ""
        self.last_model_used = ""
        prompt = prompt if isinstance(prompt, str) else str(prompt or "")
        if keys is not None:
            self._last_keys = {str(k): str(v or "").strip() for k, v in keys.items()}
        if not self.enabled or not prompt.strip():
            return RouterResult(None, "", "")

        ks = self._last_keys if self._last_keys is not None else self.keys
        overrides = model_overrides if isinstance(model_overrides, dict) else {}
        last_model = ""

        for name in self.order:
            prov = self.providers.get(name) or {}
            if not prov.get("enabled", True):
                continue
            if name in self._cooled_down_set:
                continue
            key = self._key_for(name, prov, ks)
            if self._requires_key(prov) and not key:
                continue
            models = [
                str(m).strip()
                for m in (overrides.get(name) or prov.get("models") or [])
                if str(m or "").strip()
            ]
            if not models:
                continue
            try:
                max_chars = int(prov.get("max_prompt_chars") or 0)
            except Exception:  # noqa: BLE001
                max_chars = 0
            if max_chars and len(prompt) > max_chars:
                self._log(
                    f"{label} ({name}) skipped: prompt length {len(prompt)} exceeds {max_chars} chars",
                    error_sink,
                )
                continue
            try:
                timeout_s = int(prov.get("timeout_seconds") or 60)
            except Exception:  # noqa: BLE001
                timeout_s = 60

            skipped_provider = False
            for model in models:
                if (name, model) in self._cooled_models:
                    continue
                last_model = model
                self.calls_by_provider[name] = self.calls_by_provider.get(name, 0) + 1
                out = self._attempt(name, prov, model, prompt, key, timeout_s)
                if out["status"] == "ok":
                    self.last_provider_used = name
                    self.last_model_used = model
                    if name not in self.providers_used:
                        self.providers_used.append(name)
                    return RouterResult(out["text"], name, model)

                if out["status"] == "empty":
                    self._log(
                        f"{label} ({name}/{model}) returned empty text "
                        f"(finishReason={out.get('finish') or 'n/a'}, blockReason={out.get('block') or 'n/a'})",
                        error_sink,
                    )
                    self._cooled_models.add((name, model))
                    continue

                code = out.get("code")
                self._log(
                    f"{label} ({name}/{model}) failed after {out.get('elapsed', 0.0):.1f}s: "
                    f"{out.get('type', 'Error')}: {out.get('detail', '')}",
                    error_sink,
                )
                if code in COOL_PROVIDER_CODES:
                    self._cool_down(name)
                    skipped_provider = True
                    break
                if code == 404:
                    self._cooled_models.add((name, model))
                    if not self._has_remaining_model(name, models):
                        self.last_model_used = model
                        return RouterResult(None, "", model)
                    continue
                if code == 413:
                    # Prompt too large for this provider: skip it without cooling.
                    skipped_provider = True
                    break
                if code == 400 and out.get("model_missing"):
                    self._cooled_models.add((name, model))
                    if not self._has_remaining_model(name, models):
                        self.last_model_used = model
                        return RouterResult(None, "", model)
                    continue
                if code in TRANSIENT_ERROR_CODES or code is None:
                    self._cooled_models.add((name, model))
                    continue
                # Other non-retryable request errors (plain 400, 422, ...).
                self.last_model_used = model
                return RouterResult(None, "", model)

            if not skipped_provider and not self._has_remaining_model(name, models):
                self._cool_down(name)

        self.last_model_used = last_model
        return RouterResult(None, "", last_model)
