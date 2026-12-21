from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from freelance_scout.ai_agent import draft_employer_reply, evaluate_top_projects
from freelance_scout.email_notifier import resolve_email_creds, send_email_report
from freelance_scout.fetchers import fetch_all_sites
from freelance_scout.imap_fetcher import fetch_employer_replies
from freelance_scout.reporter import format_budget, write_reports
from freelance_scout.scoring import score_projects, sort_projects
from freelance_scout.storage import sync_seen_projects, sync_seen_replies
from freelance_scout.telegram_notifier import (
    resolve_telegram_creds,
    send_employer_reply_alerts,
    send_telegram_report,
)

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
DB_PATH = BASE_DIR / "data" / "projects.db"
REPORTS_DIR = BASE_DIR / "reports"
DOCS_DIR = BASE_DIR / "docs"


def _load_dotenv(env_path: Path) -> None:
    """Load simple KEY=VALUE lines from .env without overriding existing env vars."""
    if not env_path.exists():
        return
    with env_path.open("r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1]
            if key:
                os.environ.setdefault(key, val)


def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def main() -> int:
    _load_dotenv(BASE_DIR / ".env")
    parser = argparse.ArgumentParser(
        description="24/7 Multi-Platform Freelance Scout + Trained AI Proposal Agent"
    )
    parser.add_argument("--pages", type=int, default=None, help="تعداد صفحات هر سایت")
    parser.add_argument("--min-score", type=int, default=None, help="حداقل امتیاز قبولی")
    parser.add_argument("--market", choices=["all", "iran", "global"], default="all", help="انتخاب بازار")
    parser.add_argument("--only-new", action="store_true", help="فقط پروژه‌های جدید در گزارش")
    parser.add_argument("--no-save-db", action="store_true", help="عدم ذخیره در دیتابیس SQLite")
    parser.add_argument("--no-ai", action="store_true", help="غیرفعال کردن ایجنت AI در این اجرا")
    parser.add_argument("--ai-top", type=int, default=None, help="تعداد آگهی برتر برای تحلیل AI")
    parser.add_argument("--send-telegram", action="store_true", help="ارسال گزارش به تلگرام")
    parser.add_argument("--send-email", action="store_true", help="ارسال گزارش به ایمیل")
    parser.add_argument("--check-replies", action="store_true", help="بررسی ایمیل‌های پاسخ کارفرما از IMAP")
    parser.add_argument("--cloud", action="store_true", help="حالت اجرای ابری (GitHub Actions)")
    parser.add_argument("--open", dest="open_browser", action="store_true", help="باز کردن داشبورد در مرورگر")
    args = parser.parse_args()

    cfg = load_config()
    imap_cfg = cfg.get("imap", {})
    ai_cfg = cfg.get("ai_agent", {})
    tg_cfg = cfg.get("telegram", {})

    if args.check_replies:
        if not (os.environ.get("IMAP_PASSWORD") or imap_cfg.get("password")):
            print("IMAP_PASSWORD تنظیم نشده است؛ بررسی پاسخ کارفرما رد شد.")
            return 0
        replies = fetch_employer_replies(imap_cfg)
        new_replies = sync_seen_replies(DB_PATH, replies, save=not args.no_save_db)
        print(f"بررسی پاسخ کارفرما: {len(replies)} ایمیل پیدا شد | جدید: {len(new_replies)}")
        if not new_replies:
            return 0
        for r in new_replies:
            if not args.no_ai:
                draft_employer_reply(r, BASE_DIR, ai_cfg)
        ok, msg = send_employer_reply_alerts(tg_cfg, new_replies)
        print(f"هشدار پاسخ کارفرما در تلگرام: {'موفق' if ok else 'ناموفق'} — {msg}")
        return 0

    pages = args.pages if args.pages is not None else int(cfg.get("pages_per_site", 2))
    min_score = args.min_score if args.min_score is not None else int(cfg.get("min_score", 55))
    max_items = int(cfg.get("max_report_items", 60))
    timeout = int(cfg.get("timeout_seconds", 15))
    sites_cfg = dict(cfg.get("sites", {}))
    tg_channels = list(cfg.get("telegram_channels", []))
    if imap_cfg.get("enabled") or (args.cloud and os.environ.get("IMAP_PASSWORD")):
        sites_cfg["imap_alerts"] = True

    print(f"در حال دریافت پروژه‌ها (بازار: {args.market} | صفحات: {pages})...")
    raw_projects, site_counts, errors, dup_dropped = fetch_all_sites(
        sites_cfg,
        pages=pages,
        timeout=timeout,
        market=args.market,
        imap_cfg=imap_cfg,
        tg_channels=tg_channels,
    )
    print(f"دریافت‌شده (یکتا): {len(raw_projects)} (تکراری حذف‌شده: {dup_dropped}) | {site_counts}")
    for err in errors:
        print(f"  [هشدار] {err}")

    if not raw_projects:
        print("هیچ پروژه‌ای دریافت نشد.")
        return 1

    scored = score_projects(raw_projects, min_score=min_score)
    # Mark is_new BEFORE AI runs so AI prioritizes brand-new opportunities
    new_all, seen_all = sync_seen_projects(DB_PATH, scored, save=False)

    ai_evaluated_count = 0
    ai_status = "غیرفعال (--no-ai)" if args.no_ai else "آماده (کلید API تنظیم نشده)"
    ai_cfg = cfg.get("ai_agent", {})
    if not args.no_ai and ai_cfg.get("enabled", True):
        ai_evaluated_count, provider_info, ai_errors = evaluate_top_projects(
            scored, BASE_DIR, ai_cfg, min_score=min_score, top_n_override=args.ai_top
        )
        errors.extend(ai_errors)
        if provider_info == "no_api_key":
            ai_status = "بدون کلید API (قالب هوشمند فعال)"
        elif provider_info == "disabled":
            ai_status = "غیرفعال در تنظیمات"
        else:
            ai_status = f"فعال ({provider_info}) — {ai_evaluated_count} آگهی تحلیل شد"
            print(f"ایجنت AI: {ai_status}")
            for ae in ai_errors:
                print(f"  [هشدار AI] {ae}")
        scored = sort_projects(scored)

    # Now persist final scores to SQLite (preserving is_new flags from earlier check)
    if not args.no_save_db:
        saved_flags = {p.uid: p.is_new for p in scored}
        sync_seen_projects(DB_PATH, scored, save=True)
        for p in scored:
            p.is_new = saved_flags.get(p.uid, p.is_new)

    excluded = [p for p in scored if p.excluded_reason]
    qualified_all = [p for p in scored if not p.excluded_reason and p.score >= min_score]
    qualified_filtered = [p for p in qualified_all if p.is_new] if args.only_new else qualified_all

    report_items = qualified_filtered[:max_items]
    report_date = datetime.now().strftime("%Y-%m-%d")
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    stats = {
        "generated_at": generated_at,
        "pages_per_site": pages,
        "min_score": min_score,
        "total_fetched": len(scored),
        "dup_dropped": dup_dropped,
        "site_counts": site_counts,
        "new_all": new_all,
        "seen_all": seen_all,
        "excluded_count": len(excluded),
        "qualified_total": len(qualified_all),
        "new_qualified": sum(1 for p in qualified_all if p.is_new),
        "ai_evaluated": ai_evaluated_count,
        "ai_status": ai_status,
    }

    paths = write_reports(REPORTS_DIR, DOCS_DIR, report_items, stats, errors, report_date=report_date)

    print("\n=== خلاصه اجرا ===")
    print(f"کل آگهی‌های یکتا: {stats['total_fetched']} (جدید: {new_all} | قبلاً دیده‌شده: {seen_all} | تکراری داخل اجرا: {dup_dropped})")
    print(f"حذف‌شده: {stats['excluded_count']} | واجد شرایط (≥ {min_score}): {stats['qualified_total']} (جدید: {stats['new_qualified']})")
    print(f"ایجنت AI: {ai_status}")

    print(f"\n=== {min(12, len(report_items))} فرصت برتر ===")
    for idx, p in enumerate(report_items[:12], start=1):
        mkt = "ایران" if p.market == "iran" else "جهانی"
        tag = "جدید" if p.is_new else "تکراری"
        ai_tag = f" | AI:{p.ai_can_deliver}" if p.ai_evaluated else ""
        bids = f"{p.bids_count} پیشنهاد" if p.bids_count is not None else "نامشخص"
        print(
            f"{idx:2d}. [{p.score}/100{ai_tag}] [{p.source_fa} | {mkt}] ({tag}) {p.title}\n"
            f"    دسته: {p.category} | بودجه: {format_budget(p)} | رقابت: {bids}\n"
            f"    لینک: {p.url}"
        )

    print("\nگزارش‌ها ساخته شدند:")
    print(f"  Dashboard (Pages): {paths['pages_index']}")
    print(f"  HTML: {paths['latest_html']}")
    print(f"  MD  : {paths['latest_md']}")
    print(f"  JSON: {paths['latest_json']}")

    tg_cfg = cfg.get("telegram", {})
    tg_token, tg_chat = resolve_telegram_creds(tg_cfg)
    if args.send_telegram or tg_cfg.get("enabled") or (args.cloud and tg_token and tg_chat):
        ok, msg = send_telegram_report(
            tg_cfg, qualified_all, report_date, only_new=(True if args.cloud else None)
        )
        print(f"تلگرام: {'موفق' if ok else 'ناموفق'} — {msg}")

    em_cfg = cfg.get("email", {})
    _, _, em_user, em_pass, em_to = resolve_email_creds(em_cfg)
    if args.send_email or em_cfg.get("enabled") or (args.cloud and em_user and em_pass and em_to):
        ok, msg = send_email_report(em_cfg, qualified_all, report_date, only_new=True)
        print(f"ایمیل: {'موفق' if ok else 'ناموفق'} — {msg}")

    if args.open_browser:
        webbrowser.open(paths["latest_html"].as_uri())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
