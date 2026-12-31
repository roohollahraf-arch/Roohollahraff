#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
رندر قالب پیام خصوصی تلگرام — DRY-RUN ONLY
=============================================
Free formatter for the two Persian editorial templates (سرنخ فوری / منتخب).

Safety defaults (Master Prompt §12):
  * DRY_RUN=1 and SEND=0 by default — nothing is ever sent.
  * Real sending requires explicit SEND=1, DRY_RUN=0, BOT_TOKEN and a private
    CHAT_ID configured by the owner in secrets. This module never reads a token
    from the repo and never makes a network call in dry-run mode.
  * HTML is escaped; URLs are built from the item id/url and emitted as safe
    text links.
  * A message is recorded as delivered only after the Bot API returns ok+message_id;
    unknown delivery is recorded as UNKNOWN_DELIVERY.

Run:
  DRY_RUN=1 SEND=0 python3 collector/telegram_dryrun.py --from data/feed.json --limit 3
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

COLLECTOR_DIR = Path(__file__).resolve().parent
ROOT = COLLECTOR_DIR.parent

X_URL_BUILD_RE = re.compile(r"^https://x\.com/([A-Za-z0-9_]{1,30})/status/(\d{5,25})")


def esc(v: Any) -> str:
    return html.escape(str(v if v is not None else ""), quote=True)


def safe_text(v: Any) -> str:
    """Strip control chars and collapse whitespace before templating."""
    s = str(v if v is not None else "")
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def build_primary_url(item: Dict[str, Any]) -> str:
    url = safe_text(item.get("url"))
    if X_URL_BUILD_RE.match(url):
        return url
    post_id = str(item.get("post_id") or item.get("id") or "")
    handle = str(item.get("handle") or item.get("x_handle") or "")
    if handle and post_id.isdigit():
        return f"https://x.com/{handle}/status/{post_id}"
    return url if url.startswith("http") else ""


def _tehran_time(item: Dict[str, Any]) -> str:
    return safe_text(item.get("published_at_jalali_fa") or item.get("published_at_tehran") or "")


def render_quick_lead(item: Dict[str, Any]) -> str:
    """قالب سرنخ فوری (Master Prompt §12)."""
    title = safe_text(item.get("title_fa") or item.get("title") or "")
    summary = safe_text(item.get("summary_fa") or item.get("title_fa") or item.get("summary") or "")
    source = safe_text(item.get("source_name_fa") or item.get("source_name") or "منبع نامشخص")
    when = _tehran_time(item)
    coverage = safe_text(item.get("coverage_label_fa") or "فقط متن/کپشن خوانده شد")
    caution = safe_text(item.get("caution_fa") or "")
    if caution.startswith("فقط متن/کپشن خوانده شده است"):
        caution = ""
    status_line = f"وضعیت بررسی — {coverage}" + (f"؛ {caution}" if caution else "")
    url = build_primary_url(item)
    lines = [
        "⚡ سرنخ فوری ایکس",
        esc(title),
        "",
    ]
    if summary and summary != title:
        lines.append(esc(summary))
        lines.append("")
    lines += [
        f"{esc(source)} · {esc(when)}",
        esc(status_line),
    ]
    if url:
        lines.append(f'<a href="{esc(url)}">مشاهدهٔ پست اصلی</a>')
    return "\n".join(lines)


def render_selected(item: Dict[str, Any]) -> str:
    """قالب منتخب (Master Prompt §12)."""
    title = safe_text(item.get("title_fa") or item.get("title") or "بدون عنوان")
    summary = safe_text(item.get("summary_fa") or "")
    source = safe_text(item.get("source_name_fa") or item.get("source_name") or "منبع نامشخص")
    handle = safe_text(item.get("handle") or "")
    if not handle:
        m = re.search(r"x\.com/([A-Za-z0-9_]{1,30})/status", safe_text(item.get("url")))
        handle = m.group(1) if m else ""
    when = _tehran_time(item)
    evo = safe_text(item.get("evolution_label") or "")
    angle = safe_text(item.get("narrative_angle_label_fa") or "")
    group = safe_text(item.get("editorial_group") or "")
    family = safe_text(item.get("core_family_label_fa") or "")
    final = item.get("final_score")
    sem = item.get("semantic_score")
    lex = item.get("lexical_score")
    ref = item.get("ref_id") or 0
    ref_score = item.get("ref_match_score") or 0
    ref_diff = safe_text(item.get("ref_diff_fa") or "")
    coverage = safe_text(item.get("coverage") or "")
    note = safe_text(item.get("two_level_note_fa") or item.get("attribution_fa") or "")
    caution = safe_text(item.get("caution_fa") or "")
    he = safe_text(item.get("title") or "")
    url = build_primary_url(item)
    lines: List[str] = []
    if evo:
        lines.append(esc(evo))
    lines.append(f"🔵 {esc(title)}")
    lines.append("")
    lines.append(f"{esc(source)}" + (f" · @{esc(handle)}" if handle else "") + f" · {esc(when)}")
    lines.append("")
    lines.append("کپشن پیشنهادی")
    lines.append(esc(summary or title))
    lines.append("")
    if he:
        lines.append("شاهد عبری")
        lines.append(esc(he[:280]))
        lines.append("")
    if url:
        lines.append(f'🔗 <a href="{esc(url)}">پست اصلی</a>')
        lines.append("")
    lines.append("یادداشت سردبیر")
    lines.append(
        f"گروه: {esc(group)}" + (f" · خانواده: {esc(family)}" if family else "")
        + (f" · زاویه: {esc(angle)}" if angle else "")
    )
    score_txt = f"امتیاز نهایی: {final}/۹۹" if final is not None else ""
    if sem is not None:
        score_txt += f" (معنایی {sem}/۱۰۰، واژگانی {lex}/۹۰، شباهت مرجع {ref_score}/۲۵"
        score_txt += f" — مرجع {ref})" if ref else ")"
    if score_txt:
        lines.append(score_txt)
    if ref_diff:
        lines.append(ref_diff)
    if coverage:
        lines.append(f"پوشش: {coverage} ({safe_text(item.get('coverage_label_fa') or '')})")
    if note:
        lines.append(note)
    if caution:
        lines.append(f"احتیاط: {caution}")
    return "\n".join(lines)


def build_outbox(items: List[Dict[str, Any]], limit: int = 5) -> List[Dict[str, Any]]:
    """Render up to `limit` ACTIVE items as dry-run messages (no network)."""
    selected = [it for it in items if it.get("editorial_status") == "ACTIVE"]
    selected.sort(key=lambda it: (-(it.get("final_score") or 0),
                                  -(1 if it.get("urgency") == "critical" else 0)))
    out: List[Dict[str, Any]] = []
    for it in selected[:limit]:
        out.append({
            "claim_id": it.get("claim_id"),
            "item_id": it.get("id"),
            "template": "quick_lead" if (it.get("final_score") or 0) < 75 else "selected",
            "text": render_quick_lead(it) if (it.get("final_score") or 0) < 75 else render_selected(it),
            "delivery_status": "DRY_RUN_NOT_SENT",
        })
    return out


def send_message(text: str, bot_token: str, chat_id: str, timeout: int = 20) -> Dict[str, Any]:
    """Real send — ONLY called when SEND=1 and DRY_RUN=0 are explicitly set."""
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": chat_id, "text": text, "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", "ignore"))
        if payload.get("ok") and (payload.get("result") or {}).get("message_id"):
            return {"status": "DELIVERED", "message_id": payload["result"]["message_id"]}
        return {"status": "UNKNOWN_DELIVERY", "detail": str(payload)[:200]}
    except Exception as exc:  # noqa: BLE001
        return {"status": "UNKNOWN_DELIVERY", "detail": f"{type(exc).__name__}: {str(exc)[:160]}"}


def dry_run_flags(env: Optional[Dict[str, str]] = None) -> Tuple[bool, bool]:
    env = env or os.environ
    dry = str(env.get("DRY_RUN", "1")).strip() not in ("0", "false", "False")
    send = str(env.get("SEND", "0")).strip() in ("1", "true", "True")
    return dry, send


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="رندر پیام فارسی تلگرام — پیش‌فرض فقط DRY_RUN")
    p.add_argument("--from", dest="feed", default=str(ROOT / "data" / "feed.json"))
    p.add_argument("--limit", type=int, default=3)
    return p.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    dry, send = dry_run_flags()
    if send and dry:
        send = False  # DRY_RUN=1 always wins
    feed = json.loads(Path(args.feed).read_text(encoding="utf-8"))
    outbox = build_outbox(feed.get("items") or [], args.limit)
    bot_token = os.environ.get("BOT_TOKEN", "").strip()
    chat_id = os.environ.get("CHAT_ID", "").strip()
    real_send = bool(send and (not dry) and bot_token and chat_id)
    result: Dict[str, Any] = {
        "mode": "SEND" if real_send else "DRY_RUN",
        "DRY_RUN": 1 if dry else 0,
        "SEND": 1 if send else 0,
        "note_fa": "پیش‌فرض DRY_RUN=1 و SEND=0 است؛ بدون BOT_TOKEN و CHAT_ID خصوصی هیچ ارسالی انجام نمی‌شود.",
        "messages": outbox,
    }
    if real_send:
        for m in outbox:
            m["delivery_status"] = send_message(m["text"], bot_token, chat_id).get("status")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
