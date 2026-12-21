from __future__ import annotations

import email
import email.header
import hashlib
import imaplib
import os
import re
from typing import Any

from .models import Project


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


def _extract_body(msg: email.message.Message) -> str:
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

    if text_plain:
        return re.sub(r"\s+", " ", text_plain).strip()
    if text_html:
        cleaned = re.sub(r"<[^>]+>", " ", text_html)
        return re.sub(r"\s+", " ", cleaned).strip()
    return ""


def _pick_project_url(body: str) -> str:
    urls = re.findall(r"https?://[^\s\"'<>)]+", body)
    for u in urls:
        low = u.lower()
        if any(skip in low for skip in ("unsubscribe", "privacy", "preferences", "logo", ".png", ".jpg", ".gif", "tracking")):
            continue
        return u.rstrip(".,;")
    return ""


def fetch_imap_alerts(cfg: dict[str, Any]) -> list[Project]:
    """Read freelance job-alert emails (Upwork, Jobinja, JobVision, etc.) via IMAP."""
    host = (os.environ.get("IMAP_HOST") or str(cfg.get("host") or "")).strip()
    user = (os.environ.get("IMAP_USER") or str(cfg.get("user") or "")).strip()
    password = (os.environ.get("IMAP_PASSWORD") or str(cfg.get("password") or "")).strip()
    mailbox = str(cfg.get("mailbox") or "INBOX").strip()
    max_emails = int(cfg.get("max_emails") or 15)
    keywords = [str(k).lower() for k in (cfg.get("sender_keywords") or ["upwork", "jobinja", "jobvision", "freelancer"])]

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
        msg_ids = data[0].split()[-max_emails * 3:]
        for mid in reversed(msg_ids):
            if len(projects) >= max_emails:
                break
            st, fetched = mail.fetch(mid, "(RFC822)")
            if st != "OK" or not fetched or not isinstance(fetched[0], tuple):
                continue
            msg = email.message_from_bytes(fetched[0][1])
            sender = _decode_header_value(msg.get("From")).lower()
            subject = _decode_header_value(msg.get("Subject"))
            if not any(k in sender or k in subject.lower() for k in keywords):
                continue
            body = _extract_body(msg)
            link = _pick_project_url(body) or f"mailto:{user}"
            uid_hash = hashlib.sha1(f"{sender}|{subject}|{msg.get('Date','')}".encode("utf-8")).hexdigest()[:12]
            is_fa = bool(re.search(r"[\u0600-\u06FF]", subject + " " + body[:200]))
            projects.append(
                Project(
                    uid=f"email_alert:{uid_hash}",
                    source="imap_alerts",
                    source_fa="ایمیل هشدار",
                    source_id=uid_hash,
                    title=subject or "اعلان پروژه از ایمیل",
                    description=body[:1600],
                    url=link,
                    market="iran" if is_fa else "global",
                    job_type="freelance",
                    language="fa" if is_fa else "en",
                    currency="TEXT",
                    skills=["email-alert"],
                    posted_text=str(msg.get("Date") or "")[:22],
                )
            )
    finally:
        try:
            mail.logout()
        except Exception:
            pass
    return projects
