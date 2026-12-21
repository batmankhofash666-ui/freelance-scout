from __future__ import annotations

import hashlib
import html
import json
import os
import urllib.error
import urllib.request
from typing import Any

from .models import Project
from .reporter import format_budget

DASHBOARD_URL = "https://batmankhofash666-ui.github.io/freelance-scout/"


def resolve_telegram_creds(cfg: dict[str, Any]) -> tuple[str, str]:
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or str(cfg.get("bot_token") or "")).strip()
    chat_id = (os.environ.get("TELEGRAM_CHAT_ID") or str(cfg.get("chat_id") or "")).strip()
    return token, chat_id


def safe_callback_data(prefix: str, uid: str) -> str:
    """Guarantee Telegram callback_data fits strictly within 64 UTF-8 bytes."""
    candidate = f"{prefix}:{uid}"
    if len(candidate.encode("utf-8")) <= 64:
        return candidate
    short_hash = hashlib.sha1(uid.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}:h_{short_hash}"


def build_summary_payload(
    selected: list[Project],
    pool_count: int,
    report_date: str,
) -> tuple[str, dict[str, Any]]:
    lines = [
        f"<b>رادار ۲۴/۷ فریلنسری — {html.escape(report_date)}</b>",
        f"فرصت‌های جدید و برتر: <b>{len(selected)}</b> از <b>{pool_count}</b>",
        "",
    ]
    for idx, p in enumerate(selected, start=1):
        ai_mark = f" • AI:{p.ai_can_deliver}" if p.ai_evaluated else ""
        lines.append(
            f"{idx}. <b>[{p.score}]</b> {html.escape(p.title[:70])} "
            f"<i>({html.escape(p.source_fa)}{html.escape(ai_mark)})</i>"
        )
    reply_markup = {
        "inline_keyboard": [
            [
                {"text": "🔍 اسکن فوری", "callback_data": "cmd:scan"},
                {"text": "🌐 داشبورد آنلاین", "url": DASHBOARD_URL},
            ],
            [
                {"text": "🇮🇷 فقط ایران", "callback_data": "cmd:iran"},
                {"text": "🌍 فقط جهانی", "callback_data": "cmd:global"},
                {"text": "📊 وضعیت", "callback_data": "cmd:status"},
            ],
        ]
    }
    return "\n".join(lines), reply_markup


def build_project_card_payload(p: Project, index: int) -> tuple[str, dict[str, Any]]:
    tags = []
    if p.is_new:
        tags.append("جدید")
    if p.ai_evaluated:
        tags.append(f"AI: {p.ai_can_deliver}")
    tag_str = f" [{' | '.join(tags)}]" if tags else ""
    bids_txt = f" | {p.bids_count} پیشنهاد" if p.bids_count is not None else ""

    ai_lines = ""
    if p.ai_evaluated:
        if p.ai_suggested_price or p.ai_estimated_time:
            ai_lines += (
                f"💰 پیشنهاد: <b>{html.escape(p.ai_suggested_price or '—')}</b> "
                f"({html.escape(p.ai_estimated_time or '—')})\n"
            )
        if p.ai_win_angle:
            ai_lines += f"🎯 نکته طلایی: {html.escape(p.ai_win_angle)}\n"

    prop_block = ""
    if p.proposal_draft:
        snippet = p.proposal_draft.strip()
        if len(snippet) > 1500:
            snippet = snippet[:1500] + "..."
        prop_block = f"\n<b>پیشنهاد آماده:</b>\n<pre>{html.escape(snippet)}</pre>"

    text = (
        f"<b>#{index} — {html.escape(p.title)}</b>{html.escape(tag_str)}\n"
        f"⭐ امتیاز: <b>{p.score}/100</b> | {html.escape(p.source_fa)} | {html.escape(p.category)}\n"
        f"💵 بودجه: {html.escape(format_budget(p))}{bids_txt}\n"
        f"{ai_lines}"
        f"{prop_block}"
    )
    if len(text) > 3950:
        text = text[:3940] + "…</pre>"

    reply_markup = {
        "inline_keyboard": [
            [{"text": "🔗 مشاهده و ارسال پیشنهاد", "url": p.url}],
            [
                {"text": "🔄 پروپوزال جدید", "callback_data": safe_callback_data("regen", p.uid)},
                {"text": "✂️ کوتاه‌ترش کن", "callback_data": safe_callback_data("short", p.uid)},
            ],
            [
                {"text": "🗺️ نقشه اجرا و جزئیات", "callback_data": safe_callback_data("plan", p.uid)},
            ],
        ]
    }
    return text, reply_markup


def _send_telegram_message(
    token: str,
    chat_id: str,
    text: str,
    reply_markup: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    body: dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        body["reply_markup"] = reply_markup
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/json; charset=utf-8", "Connection": "close"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if not data.get("ok"):
                return False, f"خطای تلگرام: {data.get('description', 'نامشخص')}"
            return True, "ok"
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")[:240]
        return False, f"خطای HTTP {e.code} در تلگرام: {err_body}"
    except Exception as e:
        return False, f"خطا در ارتباط با تلگرام: {e}"


def send_telegram_report(
    telegram_cfg: dict[str, Any],
    projects: list[Project],
    report_date: str,
    only_new: bool | None = None,
) -> tuple[bool, str]:
    token, chat_id = resolve_telegram_creds(telegram_cfg)
    if not token or not chat_id:
        return False, "تنظیمات Telegram (TELEGRAM_BOT_TOKEN یا TELEGRAM_CHAT_ID) کامل نیست."

    top_n = int(telegram_cfg.get("top_n") or 10)
    use_only_new = bool(telegram_cfg.get("only_new", True)) if only_new is None else only_new
    pool = [p for p in projects if p.is_new] if use_only_new else projects
    selected = pool[:top_n]

    if not selected:
        msg = (
            f"<b>رادار ۲۴/۷ فریلنسری — {html.escape(report_date)}</b>\n"
            "در این اجرا فرصت جدید واجد شرایطی پیدا نشد."
        )
        kb = {
            "inline_keyboard": [
                [
                    {"text": "🔍 اسکن فوری", "callback_data": "cmd:scan"},
                    {"text": "🌐 داشبورد آنلاین", "url": DASHBOARD_URL},
                ]
            ]
        }
        ok, err = _send_telegram_message(token, chat_id, msg, reply_markup=kb)
        return ok, ("1 پیام خلاصه ارسال شد." if ok else err)

    sent = 0
    summary_text, summary_kb = build_summary_payload(selected, len(pool), report_date)
    ok, err = _send_telegram_message(token, chat_id, summary_text, reply_markup=summary_kb)
    if not ok:
        return False, err
    sent += 1

    # Send top 5 opportunities as interactive glass-button cards
    for idx, p in enumerate(selected[:5], start=1):
        card_text, card_kb = build_project_card_payload(p, idx)
        ok, err = _send_telegram_message(token, chat_id, card_text, reply_markup=card_kb)
        if not ok:
            return False, f"ارسال پس از {sent} پیام متوقف شد: {err}"
        sent += 1

    return True, f"{sent} پیام تعاملی (با دکمه شیشه‌ای) به تلگرام ارسال شد."


def send_employer_reply_alerts(
    telegram_cfg: dict[str, Any],
    replies: list[Any],
) -> tuple[bool, str]:
    token, chat_id = resolve_telegram_creds(telegram_cfg)
    if not token or not chat_id:
        return False, "تنظیمات Telegram کامل نیست."

    sent = 0
    for r in replies:
        badge = "🚨 فوری" if getattr(r, "urgency", "") == "فوری" else "🔔 جدید"
        summary = getattr(r, "summary_fa", "") or r.body[:250]
        suggested = getattr(r, "suggested_reply", "")
        reply_block = (
            f"\n\n<b>پیشنهاد پاسخ آماده:</b>\n<pre>{html.escape(suggested[:1500])}</pre>"
            if suggested
            else ""
        )
        text = (
            f"<b>{badge} — پاسخ کارفرما رسید!</b>\n"
            f"📌 پلتفرم: <b>{html.escape(r.platform)}</b>\n"
            f"✉️ موضوع: {html.escape(r.subject)}\n"
            f"📝 خلاصه: {html.escape(summary)}"
            f"{reply_block}"
        )
        buttons = []
        if r.url and r.url.startswith("http"):
            buttons.append([{"text": "💬 باز کردن صفحه گفتگو", "url": r.url}])
        buttons.append([{"text": "🌐 داشبورد آنلاین", "url": DASHBOARD_URL}])
        ok, err = _send_telegram_message(token, chat_id, text, reply_markup={"inline_keyboard": buttons})
        if not ok:
            return False, f"ارسال هشدار پس از {sent} پیام متوقف شد: {err}"
        sent += 1
    return True, f"{sent} هشدار پاسخ کارفرما ارسال شد."
