from __future__ import annotations

import html
import json
import os
import urllib.error
import urllib.request
from typing import Any

from .models import Project
from .reporter import format_budget


def resolve_telegram_creds(cfg: dict[str, Any]) -> tuple[str, str]:
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or str(cfg.get("bot_token") or "")).strip()
    chat_id = (os.environ.get("TELEGRAM_CHAT_ID") or str(cfg.get("chat_id") or "")).strip()
    return token, chat_id


def build_telegram_messages(
    projects: list[Project],
    report_date: str,
    top_n: int = 10,
    only_new: bool = False,
    max_len: int = 3850,
) -> list[str]:
    pool = [p for p in projects if p.is_new] if only_new else projects
    selected = pool[:top_n]
    if not selected:
        return [
            f"<b>گزارش رادار فریلنسری ({html.escape(report_date)})</b>\n"
            "در این اجرا فرصت جدید واجد شرایطی پیدا نشد."
        ]

    header = (
        f"<b>رادار ۲۴/۷ فریلنسری — {html.escape(report_date)}</b>\n"
        f"برترین فرصت‌ها ({len(selected)} از {len(pool)}):\n"
    )
    chunks: list[str] = []
    current = header

    for idx, p in enumerate(selected, start=1):
        tags = []
        if p.is_new:
            tags.append("جدید")
        if p.ai_evaluated:
            tags.append(f"AI:{p.ai_can_deliver}")
        tag_txt = f" [{ ' | '.join(tags) }]" if tags else ""
        bids_txt = f" | {p.bids_count} پیشنهاد" if p.bids_count is not None else ""
        ai_lines = ""
        if p.ai_evaluated:
            if p.ai_suggested_price or p.ai_estimated_time:
                ai_lines += f"پیشنهاد: {html.escape(p.ai_suggested_price or '—')} ({html.escape(p.ai_estimated_time or '—')})\n"
            if p.ai_win_angle:
                ai_lines += f"نکته طلایی: {html.escape(p.ai_win_angle)}\n"

        entry = (
            f"\n{idx}. <b>{html.escape(p.title)}</b>{html.escape(tag_txt)}\n"
            f"امتیاز: {p.score}/100 | {html.escape(p.source_fa)} | {html.escape(p.category)}\n"
            f"بودجه: {html.escape(format_budget(p))}{bids_txt}\n"
            f"{ai_lines}"
            f'<a href="{html.escape(p.url, quote=True)}">مشاهده و ارسال پیشنهاد</a>\n'
        )
        if len(current) + len(entry) > max_len and current != header:
            chunks.append(current.strip())
            current = entry
        else:
            current += entry

    if current.strip():
        chunks.append(current.strip())

    # Append ready-to-copy proposals for the top 3 items
    top_props = [p for p in selected[:3] if p.proposal_draft]
    for idx, p in enumerate(top_props, start=1):
        prop_msg = (
            f"<b>پیشنهاد آماده #{idx} — {html.escape(p.title[:80])}</b>\n"
            f"<pre>{html.escape(p.proposal_draft[:3200])}</pre>"
        )
        chunks.append(prop_msg)

    return chunks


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
    messages = build_telegram_messages(projects, report_date, top_n=top_n, only_new=use_only_new)

    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    for i, text in enumerate(messages, start=1):
        payload = json.dumps(
            {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                if not data.get("ok"):
                    return False, f"خطای تلگرام در پیام {i}: {data.get('description', 'نامشخص')}"
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:200]
            return False, f"خطای HTTP {e.code} در ارسال تلگرام: {body}"
        except Exception as e:
            return False, f"خطا در ارتباط با تلگرام: {e}"

    return True, f"{len(messages)} پیام به تلگرام ارسال شد."
