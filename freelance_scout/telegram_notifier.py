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

RLM = "\u200F"  # Right-to-Left Mark
LRM = "\u200E"  # Left-to-Right Mark
LRI = "\u2066"  # Left-to-Right Isolate
PDI = "\u2069"  # Pop Directional Isolate

_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def to_fa_digits(value: int | str) -> str:
    return str(value).translate(_FA_DIGITS)


def ltr_iso(text: str) -> str:
    """Isolate an inline LTR token (USD, numbers, English titles, handles) inside RTL text."""
    s = str(text or "").strip()
    return f"{LRI}{s}{PDI}" if s else ""


def rtl_line(text: str) -> str:
    """Force Telegram to treat a Persian line as RTL regardless of leading emoji/digits/English."""
    return f"{RLM}{text}" if text else ""


def bidi_block(text: str, lang: str = "fa") -> str:
    """Apply clean per-line BiDi direction marks to a multi-line proposal/reply."""
    mark = LRM if lang == "en" else RLM
    lines = str(text or "").strip().splitlines()
    return "\n".join(f"{mark}{ln}" if ln.strip() else "" for ln in lines)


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


def build_single_report_payload(
    selected: list[Project],
    pool_count: int,
    report_date: str,
    max_chars: int = 3600,
) -> tuple[str, dict[str, Any]]:
    """Build ONE crisp, airy RTL Telegram message highlighting top new opportunities."""
    preview = selected[:8]
    lines = [
        rtl_line(f"<b>📡 پروژه‌های جدید امروز — {ltrIso_date(report_date)}</b>"),
        rtl_line(f"مجموع: <b>{to_fa_digits(pool_count)}</b> آگهی مناسب (نمایش {to_fa_digits(len(preview))} مورد برتر)"),
        "",
    ]
    current_len = sum(len(x) + 1 for x in lines)

    for idx, p in enumerate(preview, start=1):
        title_clean = html.escape(p.title[:60] + ("…" if len(p.title) > 60 else ""))
        title_html = ltr_iso(title_clean) if p.language == "en" else title_clean
        budget_html = ltr_iso(html.escape(format_budget(p)))
        entry = rtl_line(
            f'<b>{to_fa_digits(idx)}.</b> <a href="{html.escape(p.url, quote=True)}">{title_html}</a> — {budget_html}'
        )
        if current_len + len(entry) + 100 > max_chars:
            break
        lines.append(entry)
        current_len += len(entry) + 1

    lines.append("")
    lines.append(rtl_line("برای مرور راحت با فونت خوانا و کپی فوری پروپوزال، دکمه اول را بزن 👇"))

    reply_markup = {
        "inline_keyboard": [
            [{"text": "📱 مشاهده همه آگهی‌ها (صفحه شیک)", "web_app": {"url": DASHBOARD_URL}}],
            [
                {"text": "🇮🇷 مرور ایران", "callback_data": "c:iran:0"},
                {"text": "🌍 مرور جهانی", "callback_data": "c:global:0"},
                {"text": "✨ ویژه AI", "callback_data": "c:ai:0"},
            ],
        ]
    }
    return "\n".join(lines), reply_markup


def ltrIso_date(report_date: str) -> str:
    return ltr_iso(report_date)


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

    top_n = int(telegram_cfg.get("top_n") or 20)
    use_only_new = bool(telegram_cfg.get("only_new", True)) if only_new is None else only_new
    pool = [p for p in projects if p.is_new] if use_only_new else projects
    selected = pool[:top_n]

    if not selected:
        msg = (
            rtl_line(f"<b>📡 رادار ۲۴/۷ فریلنسری — {ltr_iso(report_date)}</b>")
            + "\n"
            + rtl_line("در این اجرا فرصت جدید واجد شرایطی پیدا نشد. می‌توانی آخرین لیست کامل را در داشبورد یا منوی پایین ببینی.")
        )
        kb = {
            "inline_keyboard": [
                [{"text": "📱 صفحه کامل قابل اسکرول", "web_app": {"url": DASHBOARD_URL}}],
                [
                    {"text": "📋 مرور همه آگهی‌ها", "callback_data": "p:all:0"},
                    {"text": "🔍 اسکن فوری", "callback_data": "cmd:scan"},
                ],
            ]
        }
        ok, err = _send_telegram_message(token, chat_id, msg, reply_markup=kb)
        return ok, ("1 پیام خلاصه ارسال شد." if ok else err)

    text, kb = build_single_report_payload(selected, len(pool), report_date)
    ok, err = _send_telegram_message(token, chat_id, text, reply_markup=kb)
    if not ok:
        return False, err
    return True, f"1 پیام یکپارچه تعاملی ({len(selected)} آگهی + صفحه قابل اسکرول) ارسال شد."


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
        lang = getattr(r, "language", "fa")
        reply_block = (
            f"\n\n{rtl_line('<b>پیشنهاد پاسخ آماده:</b>')}\n<pre>{html.escape(bidi_block(suggested[:1500], lang))}</pre>"
            if suggested
            else ""
        )
        text = (
            f"{rtl_line(f'<b>{badge} — پاسخ کارفرما رسید!</b>')}\n"
            f"{rtl_line(f'📌 پلتفرم: <b>{html.escape(r.platform)}</b>')}\n"
            f"{rtl_line(f'✉️ موضوع: {html.escape(r.subject)}')}\n"
            f"{rtl_line(f'📝 خلاصه: {html.escape(summary)}')}"
            f"{reply_block}"
        )
        buttons = []
        if r.url and r.url.startswith("http"):
            buttons.append([{"text": "💬 باز کردن صفحه گفتگو", "url": r.url}])
        buttons.append([{"text": "📱 داشبورد آنلاین", "web_app": {"url": DASHBOARD_URL}}])
        ok, err = _send_telegram_message(token, chat_id, text, reply_markup={"inline_keyboard": buttons})
        if not ok:
            return False, f"ارسال هشدار پس از {sent} پیام متوقف شد: {err}"
        sent += 1
    return True, f"{sent} هشدار پاسخ کارفرما ارسال شد."
