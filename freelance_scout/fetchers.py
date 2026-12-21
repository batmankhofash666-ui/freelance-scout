from __future__ import annotations

import concurrent.futures
import email.utils
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

from .imap_fetcher import fetch_imap_alerts
from .models import Project
from .telegram_channels import fetch_telegram_channels

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def to_ascii_digits(text: str) -> str:
    return text.translate(_DIGIT_MAP)


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    cleaned = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    cleaned = re.sub(r"</(p|div|li|h[1-6])>", "\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(html.unescape(cleaned))
    cleaned = re.sub(r"[ \t\r\f\v]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _parse_int(val: Any) -> int | None:
    if val is None or val == "" or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return int(val)
    s = to_ascii_digits(str(val))
    s = re.sub(r"[^\d]", "", s)
    return int(s) if s else None


def _relative_from_dt(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    delta_sec = (datetime.now(timezone.utc) - dt).total_seconds()
    if delta_sec < 0:
        return dt.strftime("%Y-%m-%d")
    if delta_sec < 3600:
        return f"{max(1, int(delta_sec // 60))} دقیقه پیش"
    if delta_sec < 86400:
        return f"{int(delta_sec // 3600)} ساعت پیش"
    days = int(delta_sec // 86400)
    if days <= 30:
        return f"{days} روز پیش"
    return dt.strftime("%Y-%m-%d")


def _format_epoch(ts: Any, is_ms: bool = True) -> str:
    val = _parse_int(ts)
    if not val:
        return ""
    try:
        secs = val / 1000.0 if is_ms else float(val)
        return _relative_from_dt(datetime.fromtimestamp(secs, tz=timezone.utc))
    except Exception:
        return ""


def _format_iso_date(raw: Any) -> str:
    if not raw:
        return ""
    s = str(raw).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return _relative_from_dt(dt)
    except Exception:
        try:
            dt = email.utils.parsedate_to_datetime(s)
            return _relative_from_dt(dt)
        except Exception:
            return s[:10]


def _fetch_url(url: str, timeout: int, retries: int = 3, accept: str | None = None) -> str:
    last_err: Exception | None = None
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": accept or "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "fa,en-US;q=0.8,en;q=0.5",
        "Connection": "close",
    }
    for attempt in range(retries):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="ignore")
        except (urllib.error.URLError, TimeoutError, ConnectionResetError, OSError) as exc:
            last_err = exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (400, 401, 403, 404):
                raise
            if attempt < retries - 1:
                time.sleep(1.2 * (attempt + 1))
    assert last_err is not None
    raise last_err


# ---------------------------------------------------------------------------
# Iranian Platforms
# ---------------------------------------------------------------------------

def _extract_ponisha_items(raw_html: str) -> list[dict[str, Any]]:
    m = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        raw_html,
        re.S,
    )
    if not m:
        raise ValueError("ساختار __NEXT_DATA__ در صفحه پونیشا پیدا نشد.")
    data = json.loads(m.group(1))
    queries = (
        data.get("props", {})
        .get("pageProps", {})
        .get("dehydratedState", {})
        .get("queries", [])
    )
    for q in queries:
        qk = q.get("queryKey")
        st_data = q.get("state", {}).get("data")
        if (
            isinstance(st_data, dict)
            and isinstance(st_data.get("data"), list)
            and st_data["data"]
            and isinstance(st_data["data"][0], dict)
            and "id" in st_data["data"][0]
            and "title" in st_data["data"][0]
        ):
            return st_data["data"]
        if (
            isinstance(qk, list)
            and len(qk) >= 2
            and qk[0] == "search"
            and qk[1] == "projects"
            and isinstance(st_data, dict)
            and isinstance(st_data.get("data"), list)
        ):
            return st_data["data"]
    raise ValueError("لیست پروژه‌ها در داده پونیشا پیدا نشد.")


def fetch_ponisha(pages: int, timeout: int) -> list[Project]:
    projects: list[Project] = []
    seen_ids: set[str] = set()
    for page in range(1, pages + 1):
        raw_html = _fetch_url(f"https://ponisha.ir/search/projects?page={page}", timeout)
        for item in _extract_ponisha_items(raw_html):
            pid = str(item.get("id") or "").strip()
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            skills = [
                str(s.get("title")).strip()
                for s in (item.get("skills") or [])
                if isinstance(s, dict) and s.get("title")
            ]
            projects.append(
                Project(
                    uid=f"ponisha:{pid}",
                    source="ponisha",
                    source_fa="پونیشا",
                    source_id=pid,
                    title=_strip_html(str(item.get("title") or "")),
                    description=_strip_html(str(item.get("description") or "")),
                    url=f"https://ponisha.ir/project/{pid}",
                    market="iran",
                    job_type="freelance",
                    language="fa",
                    currency="IRT",
                    budget_min=_parse_int(item.get("amount_min")),
                    budget_max=_parse_int(item.get("amount_max")),
                    bids_count=_parse_int(item.get("project_bids_count")),
                    skills=skills,
                    posted_text=_format_epoch(item.get("approved_at"), is_ms=True),
                )
            )
    return projects


def _extract_karlancer_items(raw_html: str) -> list[dict[str, Any]]:
    matches = re.findall(
        r'<script id="[^"]*state[^"]*" type="application/json">(.*?)</script>',
        raw_html,
        re.S | re.I,
    )
    if not matches:
        raise ValueError("اسکریپت state در صفحه کارلنسر پیدا نشد.")
    for raw_json in matches:
        try:
            state = json.loads(raw_json)
        except json.JSONDecodeError:
            continue
        if not isinstance(state, dict):
            continue
        for v in state.values():
            if not isinstance(v, dict):
                continue
            body = v.get("b")
            if not isinstance(body, dict):
                continue
            bdata = body.get("data")
            if isinstance(bdata, dict) and "projects" in bdata:
                projs = bdata["projects"]
                if isinstance(projs, dict) and isinstance(projs.get("data"), list):
                    return projs["data"]
                if isinstance(projs, list):
                    return projs
    raise ValueError("لیست پروژه‌ها در state کارلنسر پیدا نشد.")


def fetch_karlancer(pages: int, timeout: int) -> list[Project]:
    projects: list[Project] = []
    seen_ids: set[str] = set()
    for page in range(1, pages + 1):
        raw_html = _fetch_url(f"https://www.karlancer.com/search?page={page}", timeout)
        for item in _extract_karlancer_items(raw_html):
            if not isinstance(item, dict) or item.get("is_expired") is True:
                continue
            pid = str(item.get("id") or "").strip()
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            title = _strip_html(str(item.get("title") or ""))
            skills = [
                str(s.get("name")).strip()
                for s in (item.get("skills") or [])
                if isinstance(s, dict) and s.get("name")
            ]
            slug = str(item.get("url") or "").strip()
            short_url = str(item.get("shortened_url") or "").strip()
            if slug:
                proj_url = f"https://www.karlancer.com/project/{urllib.parse.quote(slug, safe='-_')}"
            elif short_url:
                proj_url = short_url if short_url.startswith("http") else f"https://{short_url}"
            else:
                proj_url = f"https://www.karlancer.com/search?q={urllib.parse.quote(title)}"

            rate_raw = item.get("rate")
            try:
                rate_val = float(rate_raw) if rate_raw is not None else None
            except (TypeError, ValueError):
                rate_val = None

            projects.append(
                Project(
                    uid=f"karlancer:{pid}",
                    source="karlancer",
                    source_fa="کارلنسر",
                    source_id=pid,
                    title=title,
                    description=_strip_html(str(item.get("description") or "")),
                    url=proj_url,
                    market="iran",
                    job_type="freelance",
                    language="fa",
                    currency="IRT",
                    budget_min=_parse_int(item.get("min_budget")),
                    budget_max=_parse_int(item.get("max_budget")),
                    bids_count=_parse_int(item.get("bids_count")),
                    skills=skills,
                    posted_text=re.sub(r"\s+", " ", str(item.get("past_time") or "")).strip(),
                    is_onsite=bool(item.get("is_onsite")),
                    is_urgent=bool(item.get("is_urgent")),
                    employer_rate=rate_val,
                )
            )
    return projects


def _parse_parscoders_page(raw_html: str) -> list[Project]:
    blocks = re.split(r'(?=<div id="project_\d+_row")', raw_html)[1:]
    parsed: list[Project] = []
    for block in blocks:
        m_id = re.search(r'id="project_(\d+)_row"', block)
        if not m_id:
            continue
        pid = m_id.group(1)
        m_link = re.search(
            r'<a\b[^>]*href="([^"]+)"[^>]*class="[^"]*project--link[^"]*"[^>]*>(.*?)</a>',
            block,
            re.S,
        ) or re.search(
            r'<a\b[^>]*class="[^"]*project--link[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            block,
            re.S,
        )
        if not m_link:
            continue

        href = html.unescape(m_link.group(1).strip())
        proj_url = href if href.startswith("http") else f"https://parscoders.com{href}"
        title = _strip_html(m_link.group(2))

        m_desc = re.search(r'<div class="project-text[^"]*">(.*?)</div>', block, re.S)
        desc = _strip_html(m_desc.group(1)) if m_desc else ""

        m_meta = re.search(r'<i class="fas fa-calendar-alt"></i>\s*(.*?)\s*</div>', block, re.S)
        meta_ascii = to_ascii_digits(_strip_html(m_meta.group(1)) if m_meta else "")
        m_bids = re.search(r"(\d+)\s*پیشنهاد", meta_ascii)
        bids_count = int(m_bids.group(1)) if m_bids else None
        posted_text = re.split(r"\s+با\s+\d+\s*پیشنهاد", meta_ascii)[0].strip()

        m_budget = re.search(
            r"حداکثر\s*بودجه\s*[:：]?\s*([\d,،]+)\s*تومان",
            to_ascii_digits(_strip_html(block)),
        )
        budget_max = _parse_int(m_budget.group(1)) if m_budget else None

        raw_skills = re.findall(
            r'<a\b[^>]*class="[^"]*skill--item[^"]*"[^>]*>(.*?)</a>',
            block,
            re.S,
        )
        skills: list[str] = []
        seen_sk: set[str] = set()
        for sk in raw_skills:
            clean_sk = _strip_html(sk)
            key = clean_sk.lower()
            if clean_sk and key not in seen_sk:
                seen_sk.add(key)
                skills.append(clean_sk)

        parsed.append(
            Project(
                uid=f"parscoders:{pid}",
                source="parscoders",
                source_fa="پارس‌کدرز",
                source_id=pid,
                title=title,
                description=desc,
                url=proj_url,
                market="iran",
                job_type="freelance",
                language="fa",
                currency="IRT",
                budget_max=budget_max,
                bids_count=bids_count,
                skills=skills,
                posted_text=posted_text,
            )
        )
    return parsed


def fetch_parscoders(pages: int, timeout: int) -> list[Project]:
    projects: list[Project] = []
    seen_ids: set[str] = set()
    for page in range(1, pages + 1):
        url = (
            "https://parscoders.com/project/only-available/1"
            if page == 1
            else f"https://parscoders.com/project/only-available/1/?page={page}"
        )
        page_projects = _parse_parscoders_page(_fetch_url(url, timeout))
        if page == 1 and not page_projects:
            raise ValueError("هیچ پروژه‌ای از صفحه اول پارس‌کدرز استخراج نشد.")
        for p in page_projects:
            if p.source_id in seen_ids:
                continue
            seen_ids.add(p.source_id)
            projects.append(p)
    return projects


def fetch_quera(pages: int, timeout: int) -> list[Project]:
    raw_html = _fetch_url("https://quera.org/magnet/jobs", timeout)
    m = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        raw_html,
        re.S,
    )
    if not m:
        raise ValueError("ساختار __NEXT_DATA__ در صفحه کوئرا پیدا نشد.")
    data = json.loads(m.group(1))
    edges = (
        data.get("props", {})
        .get("pageProps", {})
        .get("jobs", {})
        .get("edges", [])
    )
    projects: list[Project] = []
    for edge in edges:
        node = edge.get("node") if isinstance(edge, dict) else None
        if not isinstance(node, dict) or not node.get("open", True):
            continue
        collab = str(node.get("collaboration_type") or "")
        offers_remote = bool(node.get("offers_remote"))
        if not offers_remote and not any(k in collab for k in ("پروژه", "دورکار", "پاره")):
            continue
        pk = str(node.get("pk") or "").strip()
        if not pk:
            continue
        title = _strip_html(str(node.get("title") or ""))
        company = ""
        if isinstance(node.get("company"), dict):
            company = str(node["company"].get("name") or "").strip()
        full_title = f"{title} — {company}" if company else title
        salary_short = str(node.get("salary_short") or node.get("salary") or "").strip()
        city = node["city"].get("name", "") if isinstance(node.get("city"), dict) else ""
        level = str(node.get("level") or "").strip()
        desc = f"شرکت: {company or 'نامشخص'} | همکاری: {collab or 'دورکاری'} | سطح: {level or 'نامشخص'} | شهر: {city or 'نامشخص'}"
        techs: list[str] = []
        for t in node.get("technologies") or []:
            if isinstance(t, dict) and t.get("name"):
                techs.append(str(t["name"]).strip())
            elif isinstance(t, str):
                techs.append(t.strip())
        if offers_remote:
            techs.append("دورکاری")
        if level:
            techs.append(level)
        projects.append(
            Project(
                uid=f"quera:{pk}",
                source="quera",
                source_fa="کوئرا مگنت",
                source_id=pk,
                title=full_title,
                description=desc,
                url=f"https://quera.org/magnet/jobs/{pk}",
                market="iran",
                job_type="freelance" if "پروژه" in collab else "remote",
                language="fa",
                currency="TEXT",
                budget_raw=salary_short,
                skills=techs,
                posted_text=_format_iso_date(node.get("publish_time")),
            )
        )
    return projects


# ---------------------------------------------------------------------------
# Global Platforms (Official Public APIs & RSS)
# ---------------------------------------------------------------------------

def fetch_freelancer(pages: int, timeout: int) -> list[Project]:
    projects: list[Project] = []
    seen_ids: set[str] = set()
    limit = 30
    for page in range(1, pages + 1):
        offset = (page - 1) * limit
        url = (
            "https://www.freelancer.com/api/projects/0.1/projects/active/"
            f"?limit={limit}&offset={offset}&job_details=true&full_description=true&compact=false"
        )
        raw = _fetch_url(url, timeout, accept="application/json")
        data = json.loads(raw)
        items = data.get("result", {}).get("projects", [])
        for item in items:
            pid = str(item.get("id") or "").strip()
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            curr = item.get("currency") or {}
            rate = float(curr.get("exchange_rate") or 1.0)
            budget = item.get("budget") or {}
            bmin_raw = budget.get("minimum")
            bmax_raw = budget.get("maximum")
            bmin_usd = int(round(float(bmin_raw) * rate)) if bmin_raw else None
            bmax_usd = int(round(float(bmax_raw) * rate)) if bmax_raw else None
            bid_stats = item.get("bid_stats") or {}
            bids_count = _parse_int(bid_stats.get("bid_count"))
            skills = [
                str(j.get("name")).strip()
                for j in (item.get("jobs") or [])
                if isinstance(j, dict) and j.get("name")
            ]
            seo_url = str(item.get("seo_url") or "").strip()
            proj_url = (
                f"https://www.freelancer.com/projects/{seo_url}"
                if seo_url
                else f"https://www.freelancer.com/projects/{pid}"
            )
            desc = _strip_html(str(item.get("description") or item.get("preview_description") or ""))
            projects.append(
                Project(
                    uid=f"freelancer:{pid}",
                    source="freelancer",
                    source_fa="Freelancer.com",
                    source_id=pid,
                    title=_strip_html(str(item.get("title") or "")),
                    description=desc[:2000],
                    url=proj_url,
                    market="global",
                    job_type="freelance",
                    language="en",
                    currency="USD",
                    budget_min=bmin_usd,
                    budget_max=bmax_usd,
                    bids_count=bids_count,
                    skills=skills[:10],
                    posted_text=_format_epoch(item.get("time_submitted"), is_ms=False),
                    is_urgent=bool(item.get("urgent")),
                )
            )
    return projects


def fetch_remoteok(pages: int, timeout: int) -> list[Project]:
    raw = _fetch_url("https://remoteok.com/api", timeout, accept="application/json")
    data = json.loads(raw)
    items = [x for x in data if isinstance(x, dict) and x.get("position")]
    projects: list[Project] = []
    cap = 25 * pages
    for item in items[:cap]:
        pid = str(item.get("id") or "").strip()
        if not pid:
            continue
        pos = _strip_html(str(item.get("position") or ""))
        company = _strip_html(str(item.get("company") or ""))
        title = f"{pos} @ {company}" if company else pos
        desc = _strip_html(str(item.get("description") or ""))
        tags = [str(t).strip() for t in (item.get("tags") or []) if t]
        smin = _parse_int(item.get("salary_min"))
        smax = _parse_int(item.get("salary_max"))
        projects.append(
            Project(
                uid=f"remoteok:{pid}",
                source="remoteok",
                source_fa="RemoteOK",
                source_id=pid,
                title=title,
                description=desc[:1800],
                url=str(item.get("url") or f"https://remoteok.com/remote-jobs/{pid}"),
                market="global",
                job_type="remote",
                language="en",
                currency="USD_YEAR",
                budget_min=smin if smin and smin > 0 else None,
                budget_max=smax if smax and smax > 0 else None,
                skills=tags[:10],
                posted_text=_format_iso_date(item.get("date")),
            )
        )
    return projects


def fetch_remotive(pages: int, timeout: int) -> list[Project]:
    limit = min(50, 25 * pages)
    raw = _fetch_url(
        f"https://remotive.com/api/remote-jobs?limit={limit}",
        timeout,
        accept="application/json",
    )
    data = json.loads(raw)
    projects: list[Project] = []
    for item in data.get("jobs", []):
        pid = str(item.get("id") or "").strip()
        if not pid:
            continue
        pos = _strip_html(str(item.get("title") or ""))
        company = _strip_html(str(item.get("company_name") or ""))
        title = f"{pos} @ {company}" if company else pos
        tags = [str(t).strip() for t in (item.get("tags") or []) if t]
        cat = str(item.get("category") or "").strip()
        if cat and cat not in tags:
            tags.append(cat)
        projects.append(
            Project(
                uid=f"remotive:{pid}",
                source="remotive",
                source_fa="Remotive",
                source_id=pid,
                title=title,
                description=_strip_html(str(item.get("description") or ""))[:1800],
                url=str(item.get("url") or ""),
                market="global",
                job_type="remote",
                language="en",
                currency="TEXT",
                budget_raw=str(item.get("salary") or "").strip(),
                skills=tags[:10],
                posted_text=_format_iso_date(item.get("publication_date")),
            )
        )
    return projects


def fetch_wwr(pages: int, timeout: int) -> list[Project]:
    raw = _fetch_url(
        "https://weworkremotely.com/categories/remote-programming-jobs.rss",
        timeout,
        accept="application/rss+xml,application/xml,text/xml",
    )
    root = ET.fromstring(raw)
    projects: list[Project] = []
    cap = 25 * pages
    for item in root.findall(".//item")[:cap]:
        guid = (item.findtext("guid") or item.findtext("link") or "").strip()
        link = (item.findtext("link") or guid).strip()
        title = _strip_html(item.findtext("title") or "")
        desc = _strip_html(item.findtext("description") or "")
        cat = _strip_html(item.findtext("category") or "")
        region = _strip_html(item.findtext("region") or "")
        if not title or not link:
            continue
        pid = re.sub(r"[^a-zA-Z0-9_-]", "", guid.rstrip("/").split("/")[-1])[:40] or str(abs(hash(link)))
        skills = [s for s in [cat, region] if s]
        projects.append(
            Project(
                uid=f"wwr:{pid}",
                source="wwr",
                source_fa="WeWorkRemotely",
                source_id=pid,
                title=title,
                description=desc[:1800],
                url=link,
                market="global",
                job_type="remote",
                language="en",
                currency="TEXT",
                skills=skills,
                posted_text=_format_iso_date(item.findtext("pubDate")),
            )
        )
    return projects


def fetch_jobicy(pages: int, timeout: int) -> list[Project]:
    count = min(50, 25 * pages)
    raw = _fetch_url(
        f"https://jobicy.com/api/v2/remote-jobs?count={count}",
        timeout,
        accept="application/json",
    )
    data = json.loads(raw)
    projects: list[Project] = []
    for item in data.get("jobs", []):
        pid = str(item.get("id") or "").strip()
        if not pid:
            continue
        pos = _strip_html(str(item.get("jobTitle") or ""))
        company = _strip_html(str(item.get("companyName") or ""))
        title = f"{pos} @ {company}" if company else pos
        desc = _strip_html(str(item.get("jobDescription") or item.get("jobExcerpt") or ""))
        skills = [str(s).strip() for s in (item.get("jobIndustry") or []) if s]
        geo = str(item.get("jobGeo") or "").strip()
        if geo:
            skills.append(geo)
        projects.append(
            Project(
                uid=f"jobicy:{pid}",
                source="jobicy",
                source_fa="Jobicy",
                source_id=pid,
                title=title,
                description=desc[:1800],
                url=str(item.get("url") or ""),
                market="global",
                job_type="remote",
                language="en",
                currency="USD_YEAR",
                budget_min=_parse_int(item.get("annualSalaryMin")),
                budget_max=_parse_int(item.get("annualSalaryMax")),
                skills=skills[:10],
                posted_text=_format_iso_date(item.get("pubDate")),
            )
        )
    return projects


def fetch_himalayas(pages: int, timeout: int) -> list[Project]:
    limit = min(50, 25 * pages)
    raw = _fetch_url(
        f"https://himalayas.app/jobs/api?limit={limit}",
        timeout,
        accept="application/json",
    )
    data = json.loads(raw)
    projects: list[Project] = []
    for item in data.get("jobs", []):
        guid = str(item.get("guid") or item.get("applicationLink") or "").strip()
        if not guid:
            continue
        pid = re.sub(r"[^a-zA-Z0-9_-]", "", guid.rstrip("/").split("/")[-1])[:40] or str(abs(hash(guid)))
        pos = _strip_html(str(item.get("title") or ""))
        company = _strip_html(str(item.get("companyName") or ""))
        title = f"{pos} @ {company}" if company else pos
        desc = _strip_html(str(item.get("description") or item.get("excerpt") or ""))
        cats = [str(c).replace("-", " ").strip() for c in (item.get("categories") or []) if c]
        projects.append(
            Project(
                uid=f"himalayas:{pid}",
                source="himalayas",
                source_fa="Himalayas",
                source_id=pid,
                title=title,
                description=desc[:1800],
                url=str(item.get("applicationLink") or guid),
                market="global",
                job_type="remote",
                language="en",
                currency="USD_YEAR",
                budget_min=_parse_int(item.get("minSalary")),
                budget_max=_parse_int(item.get("maxSalary")),
                skills=cats[:10],
                posted_text=_format_epoch(item.get("pubDate"), is_ms=False)
                if isinstance(item.get("pubDate"), (int, float))
                else _format_iso_date(item.get("pubDate")),
            )
        )
    return projects


# ---------------------------------------------------------------------------
# Deduplication & Orchestrator
# ---------------------------------------------------------------------------

def deduplicate_projects(projects: list[Project]) -> tuple[list[Project], int]:
    """Remove exact UID duplicates and near-identical re-posted ads inside a run."""
    seen_uids: set[str] = set()
    seen_fps: set[str] = set()
    unique: list[Project] = []
    dropped = 0
    for p in projects:
        if p.uid in seen_uids:
            dropped += 1
            continue
        norm_title = re.sub(r"[\W_]+", "", to_ascii_digits(p.title.lower()))[:42]
        norm_desc = re.sub(r"[\W_]+", "", to_ascii_digits(p.description.lower()))[:60]
        fp = f"{p.source}|{norm_title}|{norm_desc}"
        if norm_title and fp in seen_fps:
            dropped += 1
            continue
        seen_uids.add(p.uid)
        if norm_title:
            seen_fps.add(fp)
        unique.append(p)
    return unique, dropped


_SITE_MARKET = {
    "ponisha": "iran",
    "karlancer": "iran",
    "parscoders": "iran",
    "quera": "iran",
    "freelancer": "global",
    "remoteok": "global",
    "remotive": "global",
    "wwr": "global",
    "jobicy": "global",
    "himalayas": "global",
    "tg_channels": "all",
    "imap_alerts": "all",
}

_FETCHERS = {
    "ponisha": fetch_ponisha,
    "karlancer": fetch_karlancer,
    "parscoders": fetch_parscoders,
    "quera": fetch_quera,
    "freelancer": fetch_freelancer,
    "remoteok": fetch_remoteok,
    "remotive": fetch_remotive,
    "wwr": fetch_wwr,
    "jobicy": fetch_jobicy,
    "himalayas": fetch_himalayas,
}


def fetch_all_sites(
    sites_cfg: dict[str, bool],
    pages: int = 2,
    timeout: int = 15,
    market: str = "all",
    imap_cfg: dict[str, Any] | None = None,
    tg_channels: list[str] | None = None,
) -> tuple[list[Project], dict[str, int], list[str], int]:
    enabled = []
    for name, on in sites_cfg.items():
        if not on:
            continue
        site_mkt = _SITE_MARKET.get(name, "all")
        if market != "all" and site_mkt not in (market, "all"):
            continue
        if name in _FETCHERS or name in ("imap_alerts", "tg_channels"):
            enabled.append(name)

    all_projects: list[Project] = []
    counts: dict[str, int] = {name: 0 for name in enabled}
    errors: list[str] = []

    if not enabled:
        return all_projects, counts, ["هیچ سایتی در تنظیمات فعال نیست."], 0

    def _run_site(site_name: str) -> tuple[list[Project], list[str]]:
        if site_name == "imap_alerts":
            return fetch_imap_alerts(imap_cfg or {}), []
        if site_name == "tg_channels":
            return fetch_telegram_channels(tg_channels, timeout=timeout)
        return _FETCHERS[site_name](pages, timeout), []

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(enabled))) as ex:
        futures = {ex.submit(_run_site, name): name for name in enabled}
        for fut in concurrent.futures.as_completed(futures):
            name = futures[fut]
            try:
                res, sub_errors = fut.result()
                counts[name] = len(res)
                all_projects.extend(res)
                for se in sub_errors:
                    errors.append(f"{name} ({se})")
            except Exception as exc:
                errors.append(f"{name}: {exc}")

    deduped, dropped = deduplicate_projects(all_projects)
    return deduped, counts, errors, dropped
