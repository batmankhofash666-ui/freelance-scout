from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import Project


def format_budget(p: Project) -> str:
    def fmt(n: int) -> str:
        return f"{n:,}".replace(",", "٬")

    if p.currency == "USD":
        if p.budget_min and p.budget_max and p.budget_min != p.budget_max:
            return f"${p.budget_min:,} - ${p.budget_max:,}"
        if p.budget_max:
            return f"تا ${p.budget_max:,}"
        if p.budget_min:
            return f"از ${p.budget_min:,}"
        return "توافقی (USD)"

    if p.currency == "USD_YEAR":
        if p.budget_min and p.budget_max and p.budget_min != p.budget_max:
            return f"${p.budget_min:,} - ${p.budget_max:,} / سال"
        if p.budget_max:
            return f"تا ${p.budget_max:,} / سال"
        if p.budget_min:
            return f"از ${p.budget_min:,} / سال"
        return "ذکر نشده"

    if p.currency == "TEXT":
        return p.budget_raw or "توافقی / ذکر نشده"

    if p.budget_min and p.budget_max and p.budget_min != p.budget_max:
        return f"{fmt(p.budget_min)} تا {fmt(p.budget_max)} تومان"
    if p.budget_max:
        return f"تا {fmt(p.budget_max)} تومان"
    if p.budget_min:
        return f"از {fmt(p.budget_min)} تومان"
    return "توافقی / نامشخص"


def _build_markdown(
    qualified: list[Project],
    stats: dict[str, Any],
    errors: list[str],
    report_date: str,
) -> str:
    sc_txt = " | ".join(f"{k}: {v}" for k, v in stats["site_counts"].items())
    lines: list[str] = [
        f"# گزارش روزانه پروژه‌های فریلنسری و دورکاری — {report_date}",
        "",
        f"- **زمان اجرا:** `{stats['generated_at']}`",
        f"- **کل آگهی‌های یکتای بررسی‌شده:** {stats['total_fetched']} (تکراری حذف‌شده: {stats.get('dup_dropped', 0)})",
        f"- **منابع:** {sc_txt}",
        f"- **واجد شرایط (امتیاز ≥ {stats['min_score']}):** {stats['qualified_total']} (جدید: {stats['new_qualified']} | تحلیل‌شده با AI: {stats.get('ai_evaluated', 0)})",
        f"- **حذف‌شده (حضوری / نامرتبط / غیراخلاقی):** {stats['excluded_count']}",
        "",
    ]
    if errors:
        lines.append("## خطاها / هشدارهای دریافت داده")
        for err in errors:
            lines.append(f"- `{err}`")
        lines.append("")

    if not qualified:
        lines.append("در این اجرا پروژه واجد شرایطی با حداقل امتیاز تنظیم‌شده پیدا نشد.")
        return "\n".join(lines) + "\n"

    lines.append("## برترین فرصت‌های پیشنهادی")
    lines.append("")

    for idx, p in enumerate(qualified, start=1):
        badges = []
        if p.is_new:
            badges.append("جدید")
        if p.ai_evaluated:
            badges.append(f"AI: {p.ai_can_deliver}")
        badge_str = f" **[{' | '.join(badges)}]**" if badges else ""
        bids_txt = f"{p.bids_count} پیشنهاد" if p.bids_count is not None else "نامشخص"
        skills_txt = "، ".join(p.skills[:6]) if p.skills else "—"
        mkt_fa = "ایران" if p.market == "iran" else "جهانی"
        type_fa = "فریلنسری" if p.job_type == "freelance" else "دورکاری"

        lines.append(f"### {idx}. {p.title}{badge_str}")
        lines.append(
            f"- **امتیاز:** `{p.score}/100` ({p.confidence}) | **منبع:** {p.source_fa} ({mkt_fa} / {type_fa}) | **دسته:** {p.category}"
        )
        lines.append(
            f"- **بودجه:** {format_budget(p)} | **رقابت:** {bids_txt} | **زمان:** {p.posted_text or '—'}"
        )
        lines.append(f"- **مهارت‌ها:** {skills_txt}")
        if p.ai_evaluated:
            if p.ai_suggested_price or p.ai_estimated_time:
                lines.append(
                    f"- **پیشنهاد ایجنت AI:** قیمت `{p.ai_suggested_price or '—'}` | زمان `{p.ai_estimated_time or '—'}`"
                )
            if p.ai_win_angle:
                lines.append(f"- **نکته طلایی بردن پروژه:** {p.ai_win_angle}")
            if p.ai_execution_plan:
                lines.append(f"- **نقشه اجرا:** {' ← '.join(p.ai_execution_plan)}")
        if p.reasons:
            lines.append(f"- **دلایل انتخاب:** {'؛ '.join(p.reasons)}")
        if p.red_flags:
            lines.append(f"- **هشدارها:** {'؛ '.join(p.red_flags)}")
        lines.append(f"- **لینک:** [{p.url}]({p.url})")
        if p.proposal_draft:
            lines.append("")
            lines.append("**پیش‌نویس پیشنهاد:**")
            for pl in p.proposal_draft.splitlines():
                lines.append(f"> {pl}")
        lines.append("")
        lines.append("---")
        lines.append("")

    return "\n".join(lines)


def _safe_json_for_script(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False)
    return raw.replace("</", "<\\/").replace("<!--", "<\\!--")


def _build_html(
    qualified: list[Project],
    stats: dict[str, Any],
    errors: list[str],
    report_date: str,
) -> str:
    items_payload = []
    for p in qualified:
        items_payload.append(
            {
                "uid": p.uid,
                "source": p.source,
                "source_fa": p.source_fa,
                "market": p.market,
                "job_type": p.job_type,
                "language": p.language,
                "title": p.title,
                "description": p.description,
                "url": p.url,
                "budget_text": format_budget(p),
                "budget_max": p.budget_max or 0,
                "currency": p.currency,
                "bids_count": p.bids_count,
                "skills": p.skills[:6],
                "posted_text": p.posted_text or "—",
                "is_new": p.is_new,
                "is_urgent": p.is_urgent,
                "score": p.score,
                "confidence": p.confidence,
                "category": p.category,
                "proposal_draft": p.proposal_draft,
                "ai_evaluated": p.ai_evaluated,
                "ai_can_deliver": p.ai_can_deliver,
                "ai_suggested_price": p.ai_suggested_price,
                "ai_estimated_time": p.ai_estimated_time,
                "ai_win_angle": p.ai_win_angle,
                "ai_execution_plan": p.ai_execution_plan,
            }
        )

    categories = sorted({p.category for p in qualified if p.category})
    cat_options = "\n".join(
        f'<option value="{html.escape(c, quote=True)}">{html.escape(c)}</option>'
        for c in categories
    )
    sites_present = sorted({(p.source, p.source_fa) for p in qualified}, key=lambda x: x[1])
    site_options = "\n".join(
        f'<option value="{html.escape(code, quote=True)}">{html.escape(label)}</option>'
        for code, label in sites_present
    )
    json_blob = _safe_json_for_script(items_payload)

    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>رادار پروژه‌های فریلنسری — {html.escape(report_date)}</title>
<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>
<link rel="preconnect" href="https://fonts.googleapis.com" crossorigin>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://cdn.jsdelivr.net/gh/rastikerdar/vazirmatn@v33.003/Vazirmatn-font-face.css" rel="stylesheet">
<link href="https://fonts.googleapis.com/css2?family=Vazirmatn:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
  :root {{
    --font: "Vazirmatn", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    --radius: 16px;
    --bg: #0c1222;
    --surface: #141d31;
    --surface-2: #1c2842;
    --border: rgba(148, 163, 184, 0.16);
    --text: #f1f5f9;
    --muted: #94a3b8;
    --primary: #10b981;
    --primary-ink: #042f1e;
    --accent: #38bdf8;
    --ai: #a78bfa;
    --ai-bg: rgba(167, 139, 250, 0.12);
    --amber: #fbbf24;
    --shadow: 0 6px 24px rgba(2, 6, 23, 0.35);
  }}
  html[data-theme="light"] {{
    --bg: #f4f6fb;
    --surface: #ffffff;
    --surface-2: #f1f5f9;
    --border: rgba(15, 23, 42, 0.1);
    --text: #0f172a;
    --muted: #64748b;
    --primary: #059669;
    --primary-ink: #ffffff;
    --accent: #0284c7;
    --ai: #7c3aed;
    --ai-bg: rgba(124, 58, 237, 0.08);
    --amber: #d97706;
    --shadow: 0 4px 18px rgba(15, 23, 42, 0.07);
  }}
  * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
  body {{
    margin: 0;
    font-family: var(--font);
    background: var(--bg);
    color: var(--text);
    line-height: 1.65;
    font-size: 15px;
    transition: background 0.2s ease, color 0.2s ease;
  }}
  button, input, select, textarea, pre {{ font-family: var(--font); }}
  .wrap {{
    max-width: 780px;
    margin: 0 auto;
    padding: 16px 14px 64px;
  }}
  .topbar {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 14px;
  }}
  .brand {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
  .brand h1 {{ margin: 0; font-size: 1.25rem; font-weight: 800; letter-spacing: -0.01em; }}
  .count-pill {{
    font-size: 0.78rem;
    font-weight: 600;
    padding: 3px 10px;
    border-radius: 999px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    color: var(--accent);
    unicode-bidi: isolate;
  }}
  .icon-btn {{
    width: 40px;
    height: 40px;
    border-radius: 12px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text);
    font-size: 1.1rem;
    cursor: pointer;
    display: grid;
    place-items: center;
    flex-shrink: 0;
  }}
  .pills {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
    margin-bottom: 12px;
  }}
  .pill {{
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--muted);
    border-radius: 12px;
    padding: 9px 6px;
    font-size: 0.85rem;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.15s ease;
    white-space: nowrap;
  }}
  .pill.active {{
    background: var(--accent);
    border-color: var(--accent);
    color: #062030;
  }}
  html[data-theme="light"] .pill.active {{ color: #ffffff; }}
  .search-row {{
    display: flex;
    gap: 8px;
    margin-bottom: 10px;
  }}
  .search-row input {{
    flex: 1;
    min-width: 0;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 10px 14px;
    color: var(--text);
    font-size: 0.92rem;
    outline: none;
  }}
  .search-row input:focus {{ border-color: var(--accent); }}
  .adv-toggle {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 0 12px;
    color: var(--text);
    font-size: 0.84rem;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }}
  .adv-panel {{
    display: none;
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 8px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 12px;
    margin-bottom: 14px;
  }}
  .adv-panel.open {{ display: grid; }}
  .adv-panel select {{
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 10px;
    font-size: 0.85rem;
  }}
  .chk {{
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 0.86rem;
    color: var(--text);
    padding: 4px 2px;
    cursor: pointer;
  }}
  .meta-bar {{
    color: var(--muted);
    font-size: 0.8rem;
    margin: 4px 2px 12px;
    display: flex;
    justify-content: space-between;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .list {{ display: flex; flex-direction: column; gap: 14px; }}
  .card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 16px;
    box-shadow: var(--shadow);
  }}
  .card.is-ai {{ border-color: rgba(167, 139, 250, 0.42); }}
  .card-top {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-bottom: 8px;
  }}
  .tag {{
    font-size: 0.74rem;
    font-weight: 600;
    padding: 2px 9px;
    border-radius: 999px;
    background: var(--surface-2);
    color: var(--muted);
    unicode-bidi: isolate;
  }}
  .tag.score-high {{ background: rgba(16, 185, 129, 0.16); color: #34d399; }}
  .tag.score-mid {{ background: rgba(56, 189, 248, 0.16); color: var(--accent); }}
  .tag.score-low {{ background: rgba(251, 191, 36, 0.16); color: var(--amber); }}
  html[data-theme="light"] .tag.score-high {{ color: #047857; }}
  .tag.ai {{ background: var(--ai-bg); color: var(--ai); }}
  .tag.new {{ background: rgba(56, 189, 248, 0.18); color: var(--accent); }}
  .title {{
    margin: 0 0 8px;
    font-size: 1.04rem;
    font-weight: 700;
    line-height: 1.65;
    unicode-bidi: isolate;
  }}
  .title a {{ color: var(--text); text-decoration: none; }}
  .title a:hover {{ color: var(--accent); }}
  .info-row {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 14px;
    font-size: 0.85rem;
    color: var(--muted);
    margin-bottom: 10px;
  }}
  .budget {{
    color: var(--primary);
    font-weight: 700;
    unicode-bidi: isolate;
  }}
  .ai-strip {{
    background: var(--ai-bg);
    border-radius: 12px;
    padding: 10px 12px;
    font-size: 0.84rem;
    margin-bottom: 12px;
    line-height: 1.65;
  }}
  .ai-strip b {{ color: var(--ai); }}
  .cta-row {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
  }}
  .btn {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    padding: 11px 12px;
    border-radius: 12px;
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text);
    font-size: 0.88rem;
    font-weight: 700;
    text-decoration: none;
    cursor: pointer;
  }}
  .btn-copy {{
    background: var(--primary);
    border-color: var(--primary);
    color: var(--primary-ink);
  }}
  .drawer {{
    margin-top: 10px;
    border-top: 1px solid var(--border);
    padding-top: 8px;
  }}
  .drawer summary {{
    cursor: pointer;
    font-size: 0.84rem;
    font-weight: 600;
    color: var(--accent);
    list-style: none;
    padding: 4px 0;
  }}
  .drawer summary::-webkit-details-marker {{ display: none; }}
  .prop-edit {{
    width: 100%;
    min-height: 120px;
    margin-top: 8px;
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 10px 12px;
    font-size: 0.88rem;
    line-height: 1.75;
    resize: vertical;
    unicode-bidi: plaintext;
  }}
  .sub-h {{ font-size: 0.82rem; font-weight: 700; color: var(--muted); margin: 12px 0 4px; }}
  .desc {{
    margin: 0;
    white-space: pre-wrap;
    font-size: 0.85rem;
    line-height: 1.75;
    color: var(--text);
    opacity: 0.92;
    background: var(--bg);
    border-radius: 12px;
    padding: 10px 12px;
    border: 1px solid var(--border);
    unicode-bidi: plaintext;
    overflow-wrap: anywhere;
  }}
  .plan {{ margin: 4px 0 0; padding-right: 20px; font-size: 0.85rem; }}
  .empty {{
    text-align: center;
    padding: 42px 16px;
    color: var(--muted);
    background: var(--surface);
    border-radius: var(--radius);
    border: 1px dashed var(--border);
  }}
  .toast {{
    position: fixed;
    bottom: 20px;
    left: 50%;
    transform: translate(-50%, 16px);
    background: var(--primary);
    color: var(--primary-ink);
    font-weight: 700;
    font-size: 0.88rem;
    padding: 10px 20px;
    border-radius: 999px;
    box-shadow: var(--shadow);
    opacity: 0;
    pointer-events: none;
    transition: all 0.2s ease;
    z-index: 99;
    white-space: nowrap;
  }}
  .toast.show {{ opacity: 1; transform: translate(-50%, 0); }}
</style>
</head>
<body>
<div class="wrap">
  <header class="topbar">
    <div class="brand">
      <h1>رادار پروژه‌ها</h1>
      <span id="totalPill" class="count-pill">{len(qualified)} فرصت</span>
    </div>
    <button id="themeBtn" class="icon-btn" type="button" aria-label="تغییر تم">☀️</button>
  </header>

  <nav class="pills" aria-label="فیلتر سریع">
    <button class="pill active" data-tab="all" type="button">همه</button>
    <button class="pill" data-tab="ai" type="button">✨ ویژه AI</button>
    <button class="pill" data-tab="iran" type="button">🇮🇷 ایران</button>
    <button class="pill" data-tab="global" type="button">🌍 جهانی</button>
  </nav>

  <div class="search-row">
    <input id="q" type="search" placeholder="جستجو در عنوان یا مهارت...">
    <button id="advBtn" class="adv-toggle" type="button">⚙️ فیلتر</button>
  </div>

  <div id="advPanel" class="adv-panel">
    <select id="site">
      <option value="">همه سایت‌ها</option>
      {site_options}
    </select>
    <select id="cat">
      <option value="">همه دسته‌ها</option>
      {cat_options}
    </select>
    <select id="sort">
      <option value="score">مرتب: بیشترین امتیاز</option>
      <option value="bids">مرتب: کمترین رقابت</option>
      <option value="budget">مرتب: بیشترین بودجه</option>
    </select>
    <label class="chk"><input id="onlyNew" type="checkbox"> فقط جدیدها</label>
  </div>

  <div class="meta-bar">
    <span id="countInfo"></span>
    <span>به‌روزرسانی: <bdi dir="ltr">{html.escape(report_date)}</bdi></span>
  </div>

  <main id="list" class="list"></main>
</div>

<div id="toast" class="toast">پروپوزال کپی شد ✓</div>

<script>
const ITEMS = {json_blob};
let activeTab = 'all';

if (window.Telegram && window.Telegram.WebApp) {{
  try {{
    window.Telegram.WebApp.ready();
    window.Telegram.WebApp.expand();
  }} catch (_) {{}}
}}

const esc = (s) => String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
const faNum = (n) => String(n ?? '').replace(/[0-9]/g, d => '۰۱۲۳۴۵۶۷۸۹'[d]);

function applyTheme(t) {{
  document.documentElement.setAttribute('data-theme', t);
  document.getElementById('themeBtn').textContent = t === 'light' ? '🌙' : '☀️';
  try {{ localStorage.setItem('fs_theme', t); }} catch (_) {{}}
}}
const savedTheme = (() => {{ try {{ return localStorage.getItem('fs_theme'); }} catch (_) {{ return null; }} }})();
applyTheme(savedTheme || (window.Telegram?.WebApp?.colorScheme === 'light' ? 'light' : 'dark'));
document.getElementById('themeBtn').addEventListener('click', () => {{
  const cur = document.documentElement.getAttribute('data-theme');
  applyTheme(cur === 'light' ? 'dark' : 'light');
}});

document.getElementById('advBtn').addEventListener('click', () => {{
  document.getElementById('advPanel').classList.toggle('open');
}});

document.querySelectorAll('.pill[data-tab]').forEach(btn => {{
  btn.addEventListener('click', () => {{
    activeTab = btn.dataset.tab;
    document.querySelectorAll('.pill[data-tab]').forEach(b => b.classList.toggle('active', b === btn));
    render();
  }});
}});

function showToast(msg) {{
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 2000);
}}

async function copyText(text) {{
  try {{
    await navigator.clipboard.writeText(text);
    showToast('پروپوزال کپی شد ✓');
  }} catch (_) {{
    const ta = document.createElement('textarea');
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    document.body.removeChild(ta);
    showToast('پروپوزال کپی شد ✓');
  }}
}}

function scoreCls(s) {{
  if (s >= 80) return 'score-high';
  if (s >= 65) return 'score-mid';
  return 'score-low';
}}

function render() {{
  const q = document.getElementById('q').value.trim().toLowerCase();
  const site = document.getElementById('site').value;
  const cat = document.getElementById('cat').value;
  const sort = document.getElementById('sort').value;
  const onlyNew = document.getElementById('onlyNew').checked;

  let filtered = ITEMS.filter(p => {{
    if (activeTab === 'ai' && !p.ai_evaluated) return false;
    if (activeTab === 'iran' && p.market !== 'iran') return false;
    if (activeTab === 'global' && p.market !== 'global') return false;
    if (site && p.source !== site) return false;
    if (cat && p.category !== cat) return false;
    if (onlyNew && !p.is_new) return false;
    if (q) {{
      const hay = `${{p.title}} ${{p.description}} ${{p.category}} ${{(p.skills || []).join(' ')}}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }}
    return true;
  }});

  filtered.sort((a, b) => {{
    if (sort === 'budget') return (b.budget_max || 0) - (a.budget_max || 0);
    if (sort === 'bids') return (a.bids_count ?? 999) - (b.bids_count ?? 999);
    return b.score - a.score || (b.ai_evaluated ? 1 : 0) - (a.ai_evaluated ? 1 : 0);
  }});

  document.getElementById('countInfo').textContent = `نمایش ${{faNum(filtered.length)}} از ${{faNum(ITEMS.length)}} فرصت`;
  document.getElementById('totalPill').textContent = `${{faNum(filtered.length)}} فرصت`;

  const list = document.getElementById('list');
  if (!filtered.length) {{
    list.innerHTML = '<div class="empty">موردی با این فیلتر پیدا نشد.</div>';
    return;
  }}

  list.innerHTML = filtered.map((p, i) => {{
    const isEn = p.language === 'en';
    const dir = isEn ? 'ltr' : 'rtl';
    const align = isEn ? 'left' : 'right';
    const bids = (p.bids_count === null || p.bids_count === undefined) ? '' : `<span>• ${{faNum(p.bids_count)}} پیشنهاد</span>`;
    const aiStrip = p.ai_evaluated ? `
      <div class="ai-strip">
        ${{p.ai_suggested_price || p.ai_estimated_time ? `<div><b>برآورد AI:</b> <bdi>${{esc(p.ai_suggested_price || '—')}}</bdi> • ${{esc(p.ai_estimated_time || '—')}}</div>` : ''}}
        ${{p.ai_win_angle ? `<div><b>نکته طلایی:</b> ${{esc(p.ai_win_angle)}}</div>` : ''}}
      </div>` : '';
    const planHtml = (p.ai_execution_plan || []).length ? `
      <div class="sub-h">نقشه اجرای پیشنهادی:</div>
      <ol class="plan">${{p.ai_execution_plan.map(s => `<li>${{esc(s)}}</li>`).join('')}}</ol>` : '';
    const propHtml = p.proposal_draft ? `
      <div class="sub-h">متن پروپوزال (قابل ویرایش قبل از کپی):</div>
      <textarea class="prop-edit" id="prop_${{i}}" dir="${{dir}}" style="text-align:${{align}}">${{esc(p.proposal_draft)}}</textarea>` : '';

    return `
      <article class="card ${{p.ai_evaluated ? 'is-ai' : ''}}">
        <div class="card-top">
          <span class="tag ${{scoreCls(p.score)}}">${{faNum(p.score)}}/۱۰۰</span>
          <span class="tag">${{esc(p.source_fa)}}</span>
          ${{p.ai_evaluated ? '<span class="tag ai">✨ AI</span>' : ''}}
          ${{p.is_new ? '<span class="tag new">جدید</span>' : ''}}
        </div>
        <h2 class="title" dir="${{dir}}" style="text-align:${{align}}">
          <a href="${{esc(p.url)}}" target="_blank" rel="noopener noreferrer"><bdi>${{esc(p.title)}}</bdi></a>
        </h2>
        <div class="info-row">
          <span class="budget"><bdi dir="ltr">${{esc(p.budget_text)}}</bdi></span>
          <span>• ${{esc(p.posted_text)}}</span>
          ${{bids}}
        </div>
        ${{aiStrip}}
        <div class="cta-row">
          <button class="btn btn-copy" type="button" data-copy-idx="${{i}}">📋 کپی پروپوزال</button>
          <a class="btn" href="${{esc(p.url)}}" target="_blank" rel="noopener noreferrer">🔗 رفتن به آگهی</a>
        </div>
        <details class="drawer">
          <summary>متن پروپوزال و توضیحات ▾</summary>
          ${{propHtml}}
          ${{planHtml}}
          <div class="sub-h">شرح کامل آگهی:</div>
          <pre class="desc" dir="${{dir}}" style="text-align:${{align}}">${{esc(p.description || 'شرحی ثبت نشده است.')}}</pre>
        </details>
      </article>
    `;
  }}).join('');

  list.querySelectorAll('button[data-copy-idx]').forEach(btn => {{
    btn.addEventListener('click', () => {{
      const i = Number(btn.dataset.copyIdx);
      const ta = document.getElementById(`prop_${{i}}`);
      const text = ta ? ta.value : (filtered[i]?.proposal_draft || '');
      if (text) copyText(text);
      else showToast('پروپوزال آماده ندارد');
    }});
  }});
}}

['q','site','cat','sort','onlyNew'].forEach(id => {{
  document.getElementById(id).addEventListener('input', render);
  document.getElementById(id).addEventListener('change', render);
}});
render();
</script>
</body>
</html>
"""


def write_reports(
    reports_dir: Path,
    docs_dir: Path,
    qualified: list[Project],
    stats: dict[str, Any],
    errors: list[str],
    report_date: str | None = None,
) -> dict[str, Path]:
    reports_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)
    if not report_date:
        report_date = datetime.now().strftime("%Y-%m-%d")

    md_text = _build_markdown(qualified, stats, errors, report_date)
    html_text = _build_html(qualified, stats, errors, report_date)
    json_payload = {
        "report_date": report_date,
        "stats": stats,
        "errors": errors,
        "projects": [p.to_dict() for p in qualified],
    }

    dated_md = reports_dir / f"{report_date}.md"
    latest_md = reports_dir / "latest.md"
    dated_html = reports_dir / f"{report_date}.html"
    latest_html = reports_dir / "latest.html"
    latest_json = reports_dir / "latest.json"
    pages_index = docs_dir / "index.html"

    dated_md.write_text(md_text, encoding="utf-8")
    latest_md.write_text(md_text, encoding="utf-8")
    dated_html.write_text(html_text, encoding="utf-8")
    latest_html.write_text(html_text, encoding="utf-8")
    pages_index.write_text(html_text, encoding="utf-8")
    latest_json.write_text(
        json.dumps(json_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return {
        "dated_md": dated_md,
        "latest_md": latest_md,
        "dated_html": dated_html,
        "latest_html": latest_html,
        "latest_json": latest_json,
        "pages_index": pages_index,
    }
