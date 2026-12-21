from __future__ import annotations

import email
import email.header
import hashlib
import imaplib
import os
import re
from dataclasses import dataclass
from typing import Any

from .models import Project

_PLATFORM_MAP: list[tuple[str, str, str]] = [
    ("upwork", "Upwork (ایمیل)", "global"),
    ("jobinja", "جابینجا (ایمیل)", "iran"),
    ("jobvision", "جاب‌ویژن (ایمیل)", "iran"),
    ("ponisha", "پونیشا (ایمیل)", "iran"),
    ("karlancer", "کارلنسر (ایمیل)", "iran"),
    ("parscoders", "پارس‌کدرز (ایمیل)", "iran"),
    ("freelancer", "Freelancer (ایمیل)", "global"),
    ("quera", "کوئرا (ایمیل)", "iran"),
    ("linkedin", "LinkedIn (ایمیل)", "global"),
]

_DIGEST_TERMS = (
    "job alert",
    "jobs matching",
    "new jobs for you",
    "daily digest",
    "فرصت‌های شغلی پیشنهادی",
    "آگهی‌های جدید",
    "پروژه‌های جدید امروز",
)

_NEWSLETTER_TERMS = (
    "خبرنامه",
    "newsletter",
    "weekly digest",
)

_REPLY_TERMS = (
    "پاسخ جدید",
    "پیام جدید",
    "گفتگو",
    "گفت‌گو",
    "پیشنهاد شما تایید",
    "تایید پیشنهاد",
    "پیشنهادتان تایید",
    "واگذار شد",
    "انتخاب شدید",
    "برنده پروژه",
    "دعوت به همکاری",
    "دعوت به مصاحبه",
    "new message",
    "sent you a message",
    "replied to",
    "invited you",
    "interview",
    "offer received",
    "you have been awarded",
    "project awarded",
    "hired you",
    "proposal viewed",
    "accepted your proposal",
)

_SKIP_URL_TERMS = (
    "unsubscribe",
    "privacy",
    "preferences",
    "settings",
    "notification",
    "logo",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    "tracking",
    "fonts.googleapis",
    "facebook.com",
    "twitter.com",
    "instagram.com",
    "t.me/",
)

_JOB_URL_HINTS = (
    "/jobs/",
    "/job/",
    "/project/",
    "/projects/",
    "/companies/",
    "/magnet/jobs/",
    "/hire/",
    "~01",
    "~02",
)


@dataclass
class EmployerReply:
    uid: str
    platform: str
    subject: str
    sender: str
    body: str
    url: str
    received_at: str
    language: str = "fa"
    is_new: bool = True
    urgency: str = "عادی"
    summary_fa: str = ""
    suggested_reply: str = ""


def _decode_header_value(raw: str | None) -> str:
    if not raw:
        return ""
    parts = email.header.decode_header(raw)
    out: list[str] = []
    for chunk, enc in parts:
        if isinstance(chunk, bytes):
            try:
                out.append(chunk.decode(enc or "utf-8", errors="replace"))
            except LookupError:
                out.append(chunk.decode("utf-8", errors="replace"))
        else:
            out.append(chunk)
    return "".join(out).strip()


def _extract_body_parts(msg: email.message.Message) -> tuple[str, str]:
    text_plain = ""
    text_html = ""
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition") or "")
            if "attachment" in disp.lower():
                continue
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            charset = part.get_content_charset() or "utf-8"
            try:
                decoded = payload.decode(charset, errors="replace")
            except LookupError:
                decoded = payload.decode("utf-8", errors="replace")
            if ctype == "text/plain" and not text_plain:
                text_plain = decoded
            elif ctype == "text/html" and not text_html:
                text_html = decoded
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            try:
                decoded = payload.decode(charset, errors="replace")
            except LookupError:
                decoded = payload.decode("utf-8", errors="replace")
            if msg.get_content_type() == "text/html":
                text_html = decoded
            else:
                text_plain = decoded
    return text_plain, text_html


def _plain_from_parts(text_plain: str, text_html: str) -> str:
    if text_plain.strip():
        return re.sub(r"\s+", " ", text_plain).strip()
    if text_html.strip():
        cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text_html, flags=re.S | re.I)
        cleaned = re.sub(r"<[^>]+>", " ", cleaned)
        return re.sub(r"\s+", " ", cleaned).strip()
    return ""


def detect_platform(sender: str, subject: str) -> tuple[str, str, str]:
    hay = f"{sender} {subject}".lower()
    for code, label, market in _PLATFORM_MAP:
        if code in hay:
            return code, label, market
    return "email_alert", "ایمیل هشدار", "global"


def classify_email_kind(sender: str, subject: str, body: str) -> str:
    """Return ``'reply'``, ``'job_alert'``, or ``'ignore'``."""
    hay = f"{subject} {body[:500]}".lower()
    if any(t in hay for t in _NEWSLETTER_TERMS):
        return "ignore"
    is_digest = any(t in hay for t in _DIGEST_TERMS)
    if any(t in hay for t in _REPLY_TERMS) and not is_digest:
        return "reply"
    if is_digest or any(h in body.lower() for h in _JOB_URL_HINTS):
        return "job_alert"
    return "ignore"


def _clean_url(url: str) -> str:
    return url.rstrip(".,;)\"]'")


def _pick_primary_url(text_plain: str, text_html: str) -> str:
    combined = f"{text_html}\n{text_plain}"
    urls = re.findall(r"https?://[^\s\"'<>)]+", combined)
    fallback = ""
    for u in urls:
        cu = _clean_url(u)
        low = cu.lower()
        if any(skip in low for skip in _SKIP_URL_TERMS):
            continue
        if any(h in low for h in _JOB_URL_HINTS) or "message" in low or "chat" in low or "room" in low:
            return cu
        if not fallback:
            fallback = cu
    return fallback


def extract_jobs_from_email(
    sender: str,
    subject: str,
    text_plain: str,
    text_html: str,
    date_str: str = "",
    max_items: int = 5,
) -> list[Project]:
    """Extract up to ``max_items`` individual job entries from a job-alert email digest."""
    code, label, market = detect_platform(sender, subject)
    plain = _plain_from_parts(text_plain, text_html)
    is_fa = bool(re.search(r"[\u0600-\u06FF]", f"{subject} {plain[:300]}"))

    candidates: list[tuple[str, str]] = []
    seen_urls: set[str] = set()

    # 1. Prefer HTML anchors that carry meaningful titles + job URLs
    if text_html:
        for href, anchor_html in re.findall(
            r'<a\b[^>]*href=["\'](https?://[^"\']+)["\'][^>]*>(.*?)</a>',
            text_html,
            re.S | re.I,
        ):
            url = _clean_url(href)
            low = url.lower()
            if any(skip in low for skip in _SKIP_URL_TERMS):
                continue
            if not any(h in low for h in _JOB_URL_HINTS):
                continue
            anchor_txt = re.sub(r"<[^>]+>", " ", anchor_html)
            anchor_txt = re.sub(r"\s+", " ", anchor_txt).strip()
            if len(anchor_txt) < 10 or len(anchor_txt) > 160:
                continue
            if url in seen_urls:
                continue
            seen_urls.add(url)
            candidates.append((anchor_txt, url))
            if len(candidates) >= max_items:
                break

    # 2. Fallback to single primary link with subject as title
    if not candidates:
        primary_url = _pick_primary_url(text_plain, text_html)
        if primary_url:
            candidates.append((subject or f"اعلان پروژه از {label}", primary_url))

    projects: list[Project] = []
    for title, url in candidates:
        uid_hash = hashlib.sha1(f"{code}|{url}|{title}".encode("utf-8")).hexdigest()[:12]
        projects.append(
            Project(
                uid=f"em:{uid_hash}",
                source="imap_alerts",
                source_fa=label,
                source_id=uid_hash,
                title=title,
                description=plain[:1500],
                url=url,
                market=market if code != "email_alert" else ("iran" if is_fa else "global"),
                job_type="freelance" if code in ("upwork", "freelancer", "ponisha", "karlancer", "parscoders") else "remote",
                language="fa" if is_fa else "en",
                currency="TEXT",
                skills=[code, "email-alert"],
                posted_text=date_str[:22],
            )
        )
    return projects


def _resolve_imap_creds(cfg: dict[str, Any]) -> tuple[str, str, str, str, int, list[str]]:
    host = (os.environ.get("IMAP_HOST") or str(cfg.get("host") or "imap.gmail.com")).strip()
    user = (os.environ.get("IMAP_USER") or str(cfg.get("user") or "")).strip()
    password = (os.environ.get("IMAP_PASSWORD") or str(cfg.get("password") or "")).strip()
    mailbox = str(cfg.get("mailbox") or "INBOX").strip()
    max_emails = int(cfg.get("max_emails") or 20)
    keywords = [
        str(k).lower()
        for k in (
            cfg.get("sender_keywords")
            or ["upwork", "jobinja", "jobvision", "freelancer", "ponisha", "karlancer", "parscoders", "quera"]
        )
    ]
    return host, user, password, mailbox, max_emails, keywords


def fetch_imap_alerts(cfg: dict[str, Any]) -> list[Project]:
    """Read freelance job-alert emails (Upwork, Jobinja, JobVision, etc.) via IMAP."""
    host, user, password, mailbox, max_emails, keywords = _resolve_imap_creds(cfg)
    if not host or not user or not password:
        raise ValueError("تنظیمات IMAP کامل نیست (IMAP_HOST / IMAP_USER / IMAP_PASSWORD).")

    projects: list[Project] = []
    mail = imaplib.IMAP4_SSL(host, 993, timeout=15)
    try:
        mail.login(user, password)
        mail.select(mailbox, readonly=True)
        status, data = mail.search(None, "ALL")
        if status != "OK" or not data or not data[0]:
            return []
        msg_ids = data[0].split()[-max_emails * 4 :]
        for mid in reversed(msg_ids):
            if len(projects) >= max_emails * 2:
                break
            st, fetched = mail.fetch(mid, "(RFC822)")
            if st != "OK" or not fetched or not isinstance(fetched[0], tuple):
                continue
            msg = email.message_from_bytes(fetched[0][1])
            sender = _decode_header_value(msg.get("From"))
            subject = _decode_header_value(msg.get("Subject"))
            if not any(k in sender.lower() or k in subject.lower() for k in keywords):
                continue
            text_plain, text_html = _extract_body_parts(msg)
            plain = _plain_from_parts(text_plain, text_html)
            if classify_email_kind(sender, subject, plain) != "job_alert":
                continue
            extracted = extract_jobs_from_email(
                sender, subject, text_plain, text_html, date_str=str(msg.get("Date") or "")
            )
            projects.extend(extracted)
    finally:
        try:
            mail.logout()
        except Exception:
            pass
    return projects


def fetch_employer_replies(cfg: dict[str, Any]) -> list[EmployerReply]:
    """Detect employer replies, messages, invitations, and project awards via IMAP."""
    host, user, password, mailbox, max_emails, keywords = _resolve_imap_creds(cfg)
    if not host or not user or not password:
        raise ValueError("تنظیمات IMAP کامل نیست (IMAP_HOST / IMAP_USER / IMAP_PASSWORD).")

    replies: list[EmployerReply] = []
    mail = imaplib.IMAP4_SSL(host, 993, timeout=15)
    try:
        mail.login(user, password)
        mail.select(mailbox, readonly=True)
        status, data = mail.search(None, "ALL")
        if status != "OK" or not data or not data[0]:
            return []
        msg_ids = data[0].split()[-max_emails * 4 :]
        for mid in reversed(msg_ids):
            st, fetched = mail.fetch(mid, "(RFC822)")
            if st != "OK" or not fetched or not isinstance(fetched[0], tuple):
                continue
            msg = email.message_from_bytes(fetched[0][1])
            sender = _decode_header_value(msg.get("From"))
            subject = _decode_header_value(msg.get("Subject"))
            if not any(k in sender.lower() or k in subject.lower() for k in keywords):
                continue
            text_plain, text_html = _extract_body_parts(msg)
            plain = _plain_from_parts(text_plain, text_html)
            if classify_email_kind(sender, subject, plain) != "reply":
                continue
            _, label, _ = detect_platform(sender, subject)
            date_str = str(msg.get("Date") or "")[:24]
            uid_hash = hashlib.sha1(f"rep|{sender}|{subject}|{date_str}".encode("utf-8")).hexdigest()[:14]
            is_fa = bool(re.search(r"[\u0600-\u06FF]", f"{subject} {plain[:300]}"))
            replies.append(
                EmployerReply(
                    uid=f"reply:{uid_hash}",
                    platform=label,
                    subject=subject or "پیام جدید از کارفرما",
                    sender=sender,
                    body=plain[:1800],
                    url=_pick_primary_url(text_plain, text_html),
                    received_at=date_str,
                    language="fa" if is_fa else "en",
                )
            )
    finally:
        try:
            mail.logout()
        except Exception:
            pass
    return replies
