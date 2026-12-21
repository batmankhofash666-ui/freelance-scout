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
                "skills": p.skills[:8],
                "posted_text": p.posted_text or "—",
                "is_new": p.is_new,
                "is_urgent": p.is_urgent,
                "score": p.score,
                "confidence": p.confidence,
                "category": p.category,
                "reasons": p.reasons,
                "red_flags": p.red_flags,
                "proposal_draft": p.proposal_draft,
                "ai_evaluated": p.ai_evaluated,
                "ai_provider": p.ai_provider,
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

    errors_html = ""
    if errors:
        err_items = "".join(f"<li>{html.escape(e)}</li>" for e in errors)
        errors_html = f'<div class="alert"><strong>هشدار دریافت داده:</strong><ul>{err_items}</ul></div>'

    sc_summary = " | ".join(
        f"{html.escape(k)}: {v}" for k, v in sorted(stats["site_counts"].items())
    )
    json_blob = _safe_json_for_script(items_payload)

    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>رادار ۲۴/۷ پروژه‌های فریلنسری — {html.escape(report_date)}</title>
<style>
  :root {{
    --bg: #0b1120;
    --surface: #151e31;
    --surface-2: #1f2b44;
    --border: #2c3c5c;
    --text: #f1f5f9;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --accent-2: #0ea5e9;
    --green: #22c55e;
    --amber: #f59e0b;
    --red: #ef4444;
    --purple: #a78bfa;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: "Vazirmatn", "Segoe UI", Tahoma, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.65;
  }}
  .container {{ max-width: 1220px; margin: 0 auto; padding: 24px 16px 64px; }}
  header {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    margin-bottom: 18px;
    padding-bottom: 14px;
    border-bottom: 1px solid var(--border);
  }}
  h1 {{ margin: 0; font-size: 1.45rem; }}
  .subtitle {{ color: var(--muted); font-size: 0.86rem; margin-top: 4px; }}
  .sources-bar {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 14px;
    font-size: 0.8rem;
    color: var(--muted);
    margin-bottom: 16px;
    direction: ltr;
    text-align: center;
  }}
  .stats {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 12px;
    margin-bottom: 18px;
  }}
  .stat {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 12px 14px;
  }}
  .stat-val {{ font-size: 1.45rem; font-weight: 700; color: var(--accent); }}
  .stat-val.green {{ color: var(--green); }}
  .stat-val.purple {{ color: var(--purple); }}
  .stat-val.amber {{ color: var(--amber); }}
  .stat-lbl {{ font-size: 0.8rem; color: var(--muted); }}
  .alert {{
    background: rgba(239, 68, 68, 0.12);
    border: 1px solid rgba(239, 68, 68, 0.4);
    color: #fecaca;
    padding: 10px 16px;
    border-radius: 10px;
    margin-bottom: 16px;
    font-size: 0.85rem;
  }}
  .alert ul {{ margin: 6px 0 0; padding-right: 20px; }}
  .controls {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 14px;
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
    margin-bottom: 18px;
  }}
  .controls input[type="search"],
  .controls select {{
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 12px;
    font-family: inherit;
    font-size: 0.88rem;
  }}
  .controls input[type="search"] {{ flex: 1 1 220px; min-width: 180px; }}
  .check-lbl {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 0.86rem;
    cursor: pointer;
    user-select: none;
    padding: 4px 6px;
  }}
  .count-info {{ color: var(--muted); font-size: 0.85rem; margin-bottom: 10px; }}
  .grid {{ display: flex; flex-direction: column; gap: 14px; }}
  .card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 16px 18px;
    transition: border-color 0.15s ease;
  }}
  .card:hover {{ border-color: var(--accent); }}
  .card.ai-card {{ border-color: rgba(167, 139, 250, 0.5); }}
  .card-title {{ margin: 0; font-size: 1.07rem; font-weight: 700; unicode-bidi: isolate; }}
  .card-title a {{ color: var(--text); text-decoration: none; }}
  .card-title a:hover {{ color: var(--accent); }}
  .badges {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }}
  .badge {{
    font-size: 0.76rem;
    padding: 2px 9px;
    border-radius: 999px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    color: var(--text);
    unicode-bidi: isolate;
  }}
  .badge.score-high {{ background: rgba(34,197,94,0.16); border-color: rgba(34,197,94,0.45); color: #86efac; }}
  .badge.score-mid {{ background: rgba(56,189,248,0.16); border-color: rgba(56,189,248,0.45); color: #7dd3fc; }}
  .badge.score-low {{ background: rgba(245,158,11,0.16); border-color: rgba(245,158,11,0.45); color: #fde68a; }}
  .badge.new {{ background: rgba(56,189,248,0.2); border-color: rgba(56,189,248,0.5); color: #bae6fd; }}
  .badge.ai {{ background: rgba(167,139,250,0.2); border-color: rgba(167,139,250,0.55); color: #ddd6fe; font-weight: 600; }}
  .badge.mkt-global {{ background: rgba(14,165,233,0.14); border-color: rgba(14,165,233,0.4); color: #7dd3fc; }}
  .badge.urgent {{ background: rgba(239,68,68,0.18); border-color: rgba(239,68,68,0.45); color: #fca5a5; }}
  .meta-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 16px;
    margin-top: 10px;
    font-size: 0.87rem;
    color: var(--muted);
  }}
  .meta-row strong {{ color: var(--text); unicode-bidi: isolate; }}
  .skills {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }}
  .skill {{
    font-size: 0.74rem;
    padding: 2px 8px;
    background: rgba(11,17,32,0.75);
    border: 1px solid var(--border);
    border-radius: 6px;
    color: #cbd5e1;
    unicode-bidi: isolate;
  }}
  .ai-box {{
    margin-top: 10px;
    padding: 10px 14px;
    border-radius: 10px;
    background: rgba(167, 139, 250, 0.09);
    border: 1px solid rgba(167, 139, 250, 0.35);
    font-size: 0.86rem;
  }}
  .ai-box strong {{ color: #ddd6fe; }}
  .ai-meta {{ display: flex; flex-wrap: wrap; gap: 14px; margin-top: 4px; color: #e2e8f0; }}
  .reasons, .flags {{
    margin-top: 10px;
    font-size: 0.84rem;
    padding: 7px 12px;
    border-radius: 8px;
  }}
  .reasons {{ background: rgba(34,197,94,0.08); border-right: 3px solid var(--green); }}
  .flags {{ background: rgba(245,158,11,0.08); border-right: 3px solid var(--amber); color: #fde68a; }}
  details {{
    margin-top: 10px;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 12px;
  }}
  details summary {{ cursor: pointer; font-size: 0.86rem; color: var(--accent); user-select: none; }}
  details pre {{
    margin: 8px 0 0;
    white-space: pre-wrap;
    font-family: inherit;
    font-size: 0.86rem;
    color: #e2e8f0;
    unicode-bidi: plaintext;
    overflow-wrap: anywhere;
  }}
  @media (max-width: 640px) {{
    .container {{ padding: 14px 10px 48px; }}
    .controls {{ padding: 10px; gap: 8px; }}
    .controls select {{ flex: 1 1 46%; min-width: 120px; }}
    .card {{ padding: 14px 12px; }}
  }}
  details ol {{ margin: 8px 0 2px; padding-right: 22px; font-size: 0.85rem; color: #e2e8f0; }}
  .actions {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }}
  .btn {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 7px 14px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text);
    font-family: inherit;
    font-size: 0.84rem;
    text-decoration: none;
    cursor: pointer;
  }}
  .btn:hover {{ border-color: var(--accent); }}
  .btn-primary {{
    background: var(--accent-2);
    border-color: var(--accent);
    color: #0b1120;
    font-weight: 700;
  }}
  .btn-primary:hover {{ background: var(--accent); }}
  .empty {{
    text-align: center;
    padding: 40px 20px;
    color: var(--muted);
    background: var(--surface);
    border: 1px dashed var(--border);
    border-radius: 12px;
  }}
  .toast {{
    position: fixed;
    bottom: 24px;
    left: 24px;
    background: var(--green);
    color: #052e16;
    font-weight: 700;
    padding: 10px 16px;
    border-radius: 10px;
    opacity: 0;
    transform: translateY(12px);
    transition: all 0.2s ease;
    pointer-events: none;
    z-index: 999;
  }}
  .toast.show {{ opacity: 1; transform: translateY(0); }}
</style>
</head>
<body>
<div class="container">
  <header>
    <div>
      <h1>رادار ۲۴/۷ پروژه‌های فریلنسری و دورکاری (ایران + جهانی)</h1>
      <div class="subtitle">تاریخ گزارش: {html.escape(report_date)} | آخرین به‌روزرسانی: {html.escape(stats['generated_at'])}</div>
    </div>
    <div class="subtitle">وضعیت ایجنت AI: {html.escape(str(stats.get('ai_status', 'غیرفعال')))}</div>
  </header>

  <div class="sources-bar">{sc_summary}</div>
  {errors_html}

  <section class="stats">
    <div class="stat"><div class="stat-val">{stats['total_fetched']}</div><div class="stat-lbl">کل آگهی‌های یکتا</div></div>
    <div class="stat"><div class="stat-val green">{stats['qualified_total']}</div><div class="stat-lbl">واجد شرایط (≥ {stats['min_score']})</div></div>
    <div class="stat"><div class="stat-val">{stats['new_qualified']}</div><div class="stat-lbl">فرصت جدید امروز</div></div>
    <div class="stat"><div class="stat-val purple">{stats.get('ai_evaluated', 0)}</div><div class="stat-lbl">پروپوزال اختصاصی AI</div></div>
    <div class="stat"><div class="stat-val amber">{stats['excluded_count']}</div><div class="stat-lbl">حذف‌شده / نامرتبط</div></div>
  </section>

  <section class="controls">
    <input id="q" type="search" placeholder="جستجو در عنوان، توضیحات یا مهارت‌ها...">
    <select id="market">
      <option value="">همه بازارها</option>
      <option value="iran">ایران</option>
      <option value="global">جهانی (دلاری)</option>
    </select>
    <select id="jobType">
      <option value="">همه نوع‌ها</option>
      <option value="freelance">پروژه‌ای (فریلنسری)</option>
      <option value="remote">دورکاری (شرکتی)</option>
    </select>
    <select id="site">
      <option value="">همه سایت‌ها</option>
      {site_options}
    </select>
    <select id="cat">
      <option value="">همه دسته‌ها</option>
      {cat_options}
    </select>
    <select id="sort">
      <option value="score">مرتب‌سازی: بیشترین امتیاز</option>
      <option value="bids">مرتب‌سازی: کمترین رقابت</option>
      <option value="budget">مرتب‌سازی: بیشترین عدد بودجه</option>
    </select>
    <label class="check-lbl"><input id="onlyNew" type="checkbox"> فقط جدیدها</label>
    <label class="check-lbl"><input id="onlyAi" type="checkbox"> فقط تحلیل‌شده با AI</label>
  </section>

  <div id="countInfo" class="count-info"></div>
  <main id="list" class="grid"></main>
</div>

<div id="toast" class="toast">پروپوزال کپی شد!</div>

<script>
const ITEMS = {json_blob};
const esc = (s) => String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');

function scoreClass(score) {{
  if (score >= 80) return 'score-high';
  if (score >= 65) return 'score-mid';
  return 'score-low';
}}

function showToast(msg) {{
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 2200);
}}

async function copyProposal(uid) {{
  const item = ITEMS.find(x => x.uid === uid);
  if (!item || !item.proposal_draft) return;
  try {{
    await navigator.clipboard.writeText(item.proposal_draft);
    showToast('پروپوزال کپی شد!');
  }} catch (_) {{
    const ta = document.createElement('textarea');
    ta.value = item.proposal_draft;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    document.body.removeChild(ta);
    showToast('پروپوزال کپی شد!');
  }}
}}

function render() {{
  const q = document.getElementById('q').value.trim().toLowerCase();
  const market = document.getElementById('market').value;
  const jobType = document.getElementById('jobType').value;
  const site = document.getElementById('site').value;
  const cat = document.getElementById('cat').value;
  const sort = document.getElementById('sort').value;
  const onlyNew = document.getElementById('onlyNew').checked;
  const onlyAi = document.getElementById('onlyAi').checked;

  let filtered = ITEMS.filter(p => {{
    if (market && p.market !== market) return false;
    if (jobType && p.job_type !== jobType) return false;
    if (site && p.source !== site) return false;
    if (cat && p.category !== cat) return false;
    if (onlyNew && !p.is_new) return false;
    if (onlyAi && !p.ai_evaluated) return false;
    if (q) {{
      const hay = `${{p.title}} ${{p.description}} ${{p.category}} ${{(p.skills || []).join(' ')}}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }}
    return true;
  }});

  filtered.sort((a, b) => {{
    if (sort === 'budget') return (b.budget_max || 0) - (a.budget_max || 0);
    if (sort === 'bids') return (a.bids_count ?? 999) - (b.bids_count ?? 999);
    return b.score - a.score || (b.ai_evaluated ? 1 : 0) - (a.ai_evaluated ? 1 : 0) || (a.bids_count ?? 999) - (b.bids_count ?? 999);
  }});

  document.getElementById('countInfo').textContent = `نمایش ${{filtered.length}} از ${{ITEMS.length}} فرصت`;
  const list = document.getElementById('list');
  if (!filtered.length) {{
    list.innerHTML = '<div class="empty">هیچ پروژه‌ای با فیلترهای انتخاب‌شده پیدا نشد.</div>';
    return;
  }}

  list.innerHTML = filtered.map(p => {{
    const dir = p.language === 'en' ? 'ltr' : 'rtl';
    const bidsTxt = p.bids_count === null || p.bids_count === undefined ? 'نامشخص' : `${{p.bids_count}} پیشنهاد`;
    const mktBadge = p.market === 'global' ? '<span class="badge mkt-global">جهانی</span>' : '<span class="badge">ایران</span>';
    const typeBadge = p.job_type === 'freelance' ? '<span class="badge">فریلنسری</span>' : '<span class="badge">دورکاری</span>';
    const newBadge = p.is_new ? '<span class="badge new">جدید</span>' : '';
    const urgentBadge = p.is_urgent ? '<span class="badge urgent">فوری</span>' : '';
    const aiBadge = p.ai_evaluated ? `<span class="badge ai">پیشنهاد اختصاصی ایجنت AI (${{esc(p.ai_can_deliver)}})</span>` : '';

    const skillsHtml = (p.skills || []).map(s => `<span class="skill">${{esc(s)}}</span>`).join('');
    const aiBox = p.ai_evaluated ? `
      <div class="ai-box">
        ${{p.ai_win_angle ? `<div><strong>نکته طلایی بردن پروژه:</strong> ${{esc(p.ai_win_angle)}}</div>` : ''}}
        <div class="ai-meta">
          ${{p.ai_suggested_price ? `<span><strong>قیمت پیشنهادی:</strong> ${{esc(p.ai_suggested_price)}}</span>` : ''}}
          ${{p.ai_estimated_time ? `<span><strong>زمان تخمینی:</strong> ${{esc(p.ai_estimated_time)}}</span>` : ''}}
        </div>
      </div>` : '';
    const planHtml = (p.ai_execution_plan || []).length ? `
      <details>
        <summary>نقشه اجرای پیشنهادی ما</summary>
        <ol>${{p.ai_execution_plan.map(step => `<li>${{esc(step)}}</li>`).join('')}}</ol>
      </details>` : '';
    const reasonsHtml = (p.reasons || []).length ? `<div class="reasons"><strong>چرا مناسب است:</strong> ${{esc(p.reasons.join(' • '))}}</div>` : '';
    const flagsHtml = (p.red_flags || []).length ? `<div class="flags"><strong>نکات قابل توجه:</strong> ${{esc(p.red_flags.join(' • '))}}</div>` : '';
    const propLabel = p.ai_evaluated ? 'نمایش پروپوزال اختصاصی ایجنت AI' : 'نمایش پیش‌نویس پیشنهاد آماده';
    const propHtml = p.proposal_draft ? `
      <details>
        <summary>${{propLabel}}</summary>
        <pre dir="${{dir}}" style="text-align:${{dir === 'ltr' ? 'left' : 'right'}}">${{esc(p.proposal_draft)}}</pre>
      </details>` : '';
    const copyBtn = p.proposal_draft ? `<button class="btn" type="button" data-uid="${{esc(p.uid)}}">کپی پیشنهاد</button>` : '';

    return `
      <article class="card ${{p.ai_evaluated ? 'ai-card' : ''}}">
        <h2 class="card-title" dir="${{dir}}" style="text-align:${{dir === 'ltr' ? 'left' : 'right'}}">
          <a href="${{esc(p.url)}}" target="_blank" rel="noopener noreferrer">${{esc(p.title)}}</a>
        </h2>
        <div class="badges">
          <span class="badge ${{scoreClass(p.score)}}">امتیاز ${{p.score}}/100 — ${{esc(p.confidence)}}</span>
          <span class="badge">${{esc(p.source_fa)}}</span>
          ${{mktBadge}}${{typeBadge}}
          <span class="badge">${{esc(p.category)}}</span>
          ${{aiBadge}}${{newBadge}}${{urgentBadge}}
        </div>
        <div class="meta-row">
          <span>بودجه: <strong dir="ltr">${{esc(p.budget_text)}}</strong></span>
          <span>رقابت: <strong>${{esc(bidsTxt)}}</strong></span>
          <span>زمان: <strong>${{esc(p.posted_text)}}</strong></span>
        </div>
        ${{skillsHtml ? `<div class="skills">${{skillsHtml}}</div>` : ''}}
        ${{aiBox}}
        ${{reasonsHtml}}
        ${{flagsHtml}}
        ${{planHtml}}
        <details>
          <summary>مشاهده توضیحات پروژه</summary>
          <pre dir="${{dir}}" style="text-align:${{dir === 'ltr' ? 'left' : 'right'}}">${{esc(p.description || 'توضیحات ثبت نشده است.')}}</pre>
        </details>
        ${{propHtml}}
        <div class="actions">
          <a class="btn btn-primary" href="${{esc(p.url)}}" target="_blank" rel="noopener noreferrer">مشاهده و ارسال پیشنهاد</a>
          ${{copyBtn}}
        </div>
      </article>
    `;
  }}).join('');

  list.querySelectorAll('button[data-uid]').forEach(btn => {{
    btn.addEventListener('click', () => copyProposal(btn.getAttribute('data-uid')));
  }});
}}

['q','market','jobType','site','cat','sort','onlyNew','onlyAi'].forEach(id => {{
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
