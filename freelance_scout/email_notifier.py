from __future__ import annotations

import html
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from .models import Project
from .reporter import format_budget


def resolve_email_creds(cfg: dict[str, Any]) -> tuple[str, int, str, str, str]:
    host = (os.environ.get("SMTP_HOST") or str(cfg.get("smtp_host") or "smtp.gmail.com")).strip()
    port = int(os.environ.get("SMTP_PORT") or cfg.get("smtp_port") or 587)
    user = (os.environ.get("SMTP_USER") or str(cfg.get("smtp_user") or "")).strip()
    password = (os.environ.get("SMTP_PASSWORD") or str(cfg.get("smtp_password") or "")).strip()
    to_email = (os.environ.get("EMAIL_TO") or str(cfg.get("to_email") or user)).strip()
    return host, port, user, password, to_email


def send_email_report(
    email_cfg: dict[str, Any],
    projects: list[Project],
    report_date: str,
    only_new: bool = True,
) -> tuple[bool, str]:
    host, port, user, password, to_email = resolve_email_creds(email_cfg)
    if not user or not password or not to_email:
        return False, "تنظیمات ایمیل کامل نیست (SMTP_USER / SMTP_PASSWORD / EMAIL_TO)."

    top_n = int(email_cfg.get("top_n") or 12)
    pool = [p for p in projects if p.is_new] if only_new else projects
    selected = pool[:top_n]
    if not selected:
        return True, "فرصت جدیدی برای ارسال ایمیل نبود."

    rows = []
    for i, p in enumerate(selected, start=1):
        prop_dir = "ltr" if p.language == "en" else "rtl"
        ai_html = ""
        if p.ai_evaluated and p.ai_win_angle:
            ai_html = f"<div style='color:#6d28d9;font-size:13px;margin-top:4px;'><b>نکته طلایی AI:</b> {html.escape(p.ai_win_angle)}</div>"
        rows.append(
            f"""
            <div style="border:1px solid #e2e8f0;border-radius:10px;padding:12px 16px;margin-bottom:12px;background:#fff;">
              <div style="font-size:15px;font-weight:bold;">{i}. <a href="{html.escape(p.url, quote=True)}" style="color:#0284c7;text-decoration:none;">{html.escape(p.title)}</a></div>
              <div style="font-size:13px;color:#475569;margin-top:4px;">
                امتیاز: <b>{p.score}/100</b> | {html.escape(p.source_fa)} | {html.escape(p.category)} | بودجه: {html.escape(format_budget(p))}
              </div>
              {ai_html}
              <pre dir="{prop_dir}" style="background:#f8fafc;border-radius:8px;padding:8px 10px;font-size:12px;white-space:pre-wrap;font-family:inherit;margin-top:8px;">{html.escape(p.proposal_draft)}</pre>
            </div>
            """
        )

    html_body = (
        f'<div dir="rtl" style="font-family:Tahoma,Arial,sans-serif;max-width:720px;margin:auto;color:#0f172a;">'
        f"<h2>رادار روزانه پروژه‌های فریلنسری — {html.escape(report_date)}</h2>"
        f"<p>{len(selected)} فرصت برتر برای بررسی امروز:</p>"
        f"{''.join(rows)}"
        f"</div>"
    )

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"گزارش پروژه‌های فریلنسری ({report_date}) — {len(selected)} فرصت برتر"
    msg["From"] = user
    msg["To"] = to_email
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.login(user, password)
            server.send_message(msg)
        return True, f"ایمیل به {to_email} ارسال شد."
    except Exception as exc:
        return False, f"خطا در ارسال ایمیل: {exc}"
