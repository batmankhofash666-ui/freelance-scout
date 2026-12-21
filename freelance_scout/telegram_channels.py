from __future__ import annotations

import html
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from .models import Project

_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


def _to_ascii_digits(text: str) -> str:
    return text.translate(_DIGIT_MAP)


def _clean_tg_html(raw: str) -> str:
    if not raw:
        return ""
    s = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(html.unescape(s))
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return "\n".join(line.strip() for line in s.splitlines()).strip()


def _relative_iso(raw_dt: str) -> str:
    if not raw_dt:
        return ""
    try:
        dt = datetime.fromisoformat(raw_dt.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        secs = (datetime.now(timezone.utc) - dt).total_seconds()
        if secs < 0:
            return dt.strftime("%Y-%m-%d")
        if secs < 3600:
            return f"{max(1, int(secs // 60))} دقیقه پیش"
        if secs < 86400:
            return f"{int(secs // 3600)} ساعت پیش"
        days = int(secs // 86400)
        return f"{days} روز پیش" if days <= 30 else dt.strftime("%Y-%m-%d")
    except Exception:
        return raw_dt[:10]


def _extract_toman_budget(text: str) -> int | None:
    norm = _to_ascii_digits(text).replace("٬", ",").replace("،", ",")
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(میلیون|هزار)?\s*تومان", norm)
    if not m:
        return None
    num_str = m.group(1)
    unit = (m.group(2) or "").strip()
    try:
        if unit == "میلیون":
            return int(float(num_str.replace(",", ".")) * 1_000_000)
        if unit == "هزار":
            return int(float(num_str.replace(",", ".")) * 1_000)
        val = int(re.sub(r"[^\d]", "", num_str))
        return val if val >= 50_000 else None
    except ValueError:
        return None


def _extract_hashtags(text: str) -> list[str]:
    tags = re.findall(r"#([\w\u0600-\u06FF]+)", text)
    out: list[str] = []
    seen: set[str] = set()
    for t in tags:
        clean = t.replace("_", " ").strip()
        key = clean.lower()
        if clean and key not in seen:
            seen.add(key)
            out.append(clean)
    return out[:8]


def parse_channel_html(handle: str, raw_html: str, max_posts: int = 20) -> list[Project]:
    """Parse public Telegram web preview HTML (https://t.me/s/<handle>)."""
    clean_handle = handle.lstrip("@").strip()
    # Split on each message wrapper with data-post="handle/123"
    blocks = re.split(r'(?=data-post="[^"]+/\d+")', raw_html)
    projects: list[Project] = []
    seen_ids: set[str] = set()

    for block in reversed(blocks[1:]):
        if len(projects) >= max_posts:
            break
        m_post = re.search(r'data-post="([^/"]+)/(\d+)"', block)
        if not m_post:
            continue
        post_handle, msg_id = m_post.group(1), m_post.group(2)
        if msg_id in seen_ids:
            continue

        m_text = re.search(
            r'<div[^>]+class="[^"]*tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
            block,
            re.S,
        )
        if not m_text:
            continue
        text = _clean_tg_html(m_text.group(1))
        if len(text) < 40:
            continue

        seen_ids.add(msg_id)
        lines = [ln for ln in text.splitlines() if ln.strip()]
        raw_title = lines[0] if lines else text
        title = raw_title[:92].rstrip() + ("..." if len(raw_title) > 95 else "")
        is_fa = bool(re.search(r"[\u0600-\u06FF]", text[:300]))

        m_time = re.search(r'<time[^>]+datetime="([^"]+)"', block)
        posted_text = _relative_iso(m_time.group(1)) if m_time else ""

        budget_max = _extract_toman_budget(text) if is_fa else None
        tags = _extract_hashtags(text)
        if "تلگرام" not in tags and is_fa:
            tags.append("کانال تلگرام")

        projects.append(
            Project(
                uid=f"tg:{post_handle}:{msg_id}",
                source="tg_channels",
                source_fa=f"تلگرام (@{post_handle})",
                source_id=msg_id,
                title=title,
                description=text[:1800],
                url=f"https://t.me/{post_handle}/{msg_id}",
                market="iran" if is_fa else "global",
                job_type="freelance",
                language="fa" if is_fa else "en",
                currency="IRT" if budget_max else "TEXT",
                budget_max=budget_max,
                skills=tags,
                posted_text=posted_text,
            )
        )
    return projects


def _fetch_channel_page(handle: str, timeout: int, retries: int = 2) -> str:
    clean = handle.lstrip("@").strip()
    url = f"https://t.me/s/{clean}"
    last_err: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
                "Connection": "close",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="ignore")
        except (urllib.error.URLError, TimeoutError, ConnectionResetError, OSError) as exc:
            last_err = exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (400, 404):
                raise
            if attempt < retries - 1:
                time.sleep(1.0)
    assert last_err is not None
    raise last_err


def resolve_channel_handles(config_channels: list[str] | None) -> list[str]:
    env_raw = (os.environ.get("TELEGRAM_CHANNELS") or "").strip()
    if env_raw:
        return [c.lstrip("@").strip() for c in env_raw.split(",") if c.strip()]
    return [c.lstrip("@").strip() for c in (config_channels or []) if str(c).strip()]


def fetch_telegram_channels(
    handles: list[str] | None,
    timeout: int = 12,
    max_per_channel: int = 15,
) -> tuple[list[Project], list[str]]:
    resolved = resolve_channel_handles(handles)
    all_projects: list[Project] = []
    errors: list[str] = []
    for handle in resolved:
        try:
            raw_html = _fetch_channel_page(handle, timeout=timeout)
            parsed = parse_channel_html(handle, raw_html, max_posts=max_per_channel)
            all_projects.extend(parsed)
        except Exception as exc:
            errors.append(f"@{handle}: {exc}")
    return all_projects, errors
