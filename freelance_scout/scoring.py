from __future__ import annotations

import re

from .fetchers import to_ascii_digits
from .models import Project


def normalize_text(text: str) -> str:
    if not text:
        return ""
    s = to_ascii_digits(text)
    s = s.replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ")
    s = s.replace("أ", "ا").replace("إ", "ا").replace("ؤ", "و").replace("ة", "ه")
    s = s.lower()
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def _kw_match(term: str, haystack: str) -> bool:
    t = normalize_text(term)
    if not t:
        return False
    if re.fullmatch(r"[a-z0-9#+.]+", t) and len(t) <= 4:
        escaped = re.escape(t)
        return re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", haystack) is not None
    return t in haystack


EXCLUSION_RULES: list[tuple[str, list[str]]] = [
    (
        "مغایر با قوانین / غیراخلاقی",
        [
            "ربات ریپورت",
            "ریپورت اینستاگرام",
            "ریپورت تلگرام",
            "فالوور فیک",
            "لایک فیک",
            "ویو فیک",
            "اسپم",
            "دور زدن کپچا",
            "حل کپچا",
            "هک",
            "نفوذ غیرمجاز",
            "کرک اکانت",
            "انجام امتحان",
            "آزمون آنلاین",
            "تقلب",
            "رفع بن",
            "ساخت اکانت فیک",
            "کلاهبرداری",
            "شرط بندی",
            "قمار",
            "fake followers",
            "captcha bypass",
            "bypass captcha",
            "do my homework",
            "take my exam",
            "hack account",
            "mass report",
            "spam bot",
        ],
    ),
    (
        "محدودیت موقعیت / شهروندی",
        [
            "us citizens only",
            "us citizen only",
            "security clearance required",
            "onsite only",
            "on-site only",
            "must be located in the us",
        ],
    ),
    (
        "سخت‌افزار / عمران / مکانیک / غیرنرم‌افزاری",
        [
            "گرمکن",
            "لحیم",
            "مخابرات",
            "pcb",
            "مدار الکترونیک",
            "معماری",
            "متره",
            "برآورد",
            "عمران",
            "اتوکد",
            "autocad",
            "revit",
            "solidworks",
            "catia",
            "ansys",
            "abaqus",
            "comsol",
            "طراحی داخلی",
            "دکوراسیون",
            "ساختمان",
            "سازه",
            "برق صنعتی",
            "الکترونیک",
            "خیاطی",
            "بسته بندی",
            "تایپ دست نویس",
            "تایپ دستنویس",
            "نگارش پایان نامه",
            "مقاله isi",
            "ترجمه تخصصی",
            "تدریس خصوصی",
            "حسابداری مالیاتی",
            "pcb design",
            "interior design",
            "civil engineering",
            "mechanical engineering",
        ],
    ),
    (
        "تولید ویدیو / سه‌بعدی / صدا / عکاسی",
        [
            "تدوین ویدیو",
            "پریمیر",
            "افترافکت",
            "after effects",
            "موشن گرافیک",
            "گویندگی",
            "دوبله",
            "3d max",
            "3ds max",
            "blender",
            "سه بعدی",
            "عکاسی",
            "فیلمبرداری",
            "انیمیشن سازی",
            "تیزر تبلیغاتی",
            "ریلز اینستاگرام",
            "ادیت ویدیو",
            "photography",
            "reel editing",
            "video editing",
            "voiceover",
            "voice over",
            "3d modeling",
            "logo design",
            "graphic designer",
            "illustration",
        ],
    ),
]

CATEGORIES: list[tuple[str, list[tuple[str, int]]]] = [
    (
        "ربات و اتوماسیون",
        [
            ("ربات تلگرام", 24),
            ("telegram bot", 24),
            ("ربات بله", 24),
            ("ربات ایتا", 24),
            ("discord bot", 22),
            ("ربات دیسکورد", 22),
            ("ربات", 16),
            ("bot", 16),
            ("اتوماسیون", 22),
            ("automation", 22),
            ("اسکریپت", 20),
            ("script", 18),
            ("n8n", 24),
            ("zapier", 18),
            ("استخراج داده", 22),
            ("وب اسکرپینگ", 24),
            ("web scraping", 24),
            ("اسکرپ", 18),
            ("خزنده", 22),
            ("scraper", 22),
            ("scraping", 22),
            ("crawler", 20),
            ("افزونه کروم", 22),
            ("chrome extension", 22),
            ("selenium", 18),
            ("playwright", 20),
        ],
    ),
    (
        "هوش مصنوعی و ایجنت",
        [
            ("ai", 18),
            ("هوش مصنوعی", 22),
            ("llm", 24),
            ("چت بات", 24),
            ("chatbot", 24),
            ("rag", 24),
            ("langchain", 22),
            ("openai", 22),
            ("gemini", 22),
            ("claude", 20),
            ("gpt", 20),
            ("agent", 20),
            ("ایجنت", 22),
            ("پرامپت", 18),
            ("prompt", 18),
            ("nlp", 20),
            ("machine learning", 18),
            ("یادگیری ماشین", 18),
            ("دستیار هوشمند", 22),
        ],
    ),
    (
        "وب و فرانت‌اند",
        [
            ("react", 22),
            ("next.js", 24),
            ("nextjs", 24),
            ("vue", 20),
            ("tailwind", 20),
            ("html", 16),
            ("css", 16),
            ("javascript", 18),
            ("typescript", 20),
            ("landing page", 22),
            ("لندینگ پیج", 22),
            ("لندینگ", 18),
            ("dashboard", 20),
            ("داشبورد", 20),
            ("web app", 22),
            ("وب اپ", 22),
            ("وب اپلیکیشن", 22),
            ("full stack", 20),
            ("fullstack", 20),
            ("فرانت اند", 22),
            ("frontend", 22),
            ("ui/ux", 16),
            ("ui", 12),
            ("طراحی سایت", 18),
            ("طراحی وب", 20),
            ("برنامه نویسی وب", 20),
            ("فروشگاه اینترنتی", 18),
            ("پنل مدیریت", 20),
            ("پنل ادمین", 20),
            ("رفع باگ سایت", 20),
            ("بهینه سازی سایت", 16),
            ("website", 14),
            ("web developer", 20),
        ],
    ),
    (
        "بک‌اند و API",
        [
            ("python", 22),
            ("پایتون", 22),
            ("fastapi", 24),
            ("django", 22),
            ("جنگو", 22),
            ("flask", 20),
            ("node.js", 22),
            ("nodejs", 22),
            ("express", 18),
            ("laravel", 20),
            ("لاراول", 20),
            ("php", 16),
            ("rest api", 22),
            ("api", 20),
            ("وب سرویس", 20),
            ("دیتابیس", 16),
            ("postgresql", 18),
            ("mysql", 16),
            ("sqlite", 18),
            ("mongodb", 16),
            ("درگاه پرداخت", 18),
            ("بک اند", 20),
            ("backend", 20),
            ("برنامه نویسی", 14),
            ("توسعه نرم افزار", 16),
            ("software engineer", 18),
            ("کدنویسی", 16),
            ("نرم افزار", 10),
        ],
    ),
    (
        "داده و اکسل",
        [
            ("اکسل", 20),
            ("excel", 20),
            ("vba", 22),
            ("ماکرو", 22),
            ("تحلیل داده", 20),
            ("data analysis", 20),
            ("pandas", 22),
            ("گزارش گیری", 16),
            ("csv", 18),
            ("تبدیل فایل", 18),
            ("گوگل شیت", 20),
            ("google sheets", 20),
            ("power bi", 16),
            ("sql", 18),
        ],
    ),
    (
        "وردپرس و CMS",
        [
            ("وردپرس", 20),
            ("wordpress", 20),
            ("ووکامرس", 20),
            ("woocommerce", 20),
            ("المنتور", 20),
            ("elementor", 20),
            ("قالب وردپرس", 20),
            ("افزونه وردپرس", 22),
            ("سایت وردپرسی", 20),
            ("shopify", 18),
        ],
    ),
    (
        "اپلیکیشن و دسکتاپ",
        [
            ("flutter", 18),
            ("فلاتر", 18),
            ("react native", 18),
            ("نرم افزار ویندوز", 20),
            ("دسکتاپ", 18),
            ("pyqt", 20),
            ("tkinter", 20),
            ("electron", 18),
            ("c#", 16),
            ("اپلیکیشن", 12),
        ],
    ),
]

HEAVY_NATIVE_TERMS = ["unity", "unreal", "بازی سازی", "swift", "kotlin", "embedded firmware"]
CROSS_WEB_TERMS = [
    "react", "next", "vue", "html", "web", "وب", "python", "پایتون",
    "flutter", "فلاتر", "react native", "api", "django", "fastapi", "wordpress", "وردپرس",
]

_FA_OPENERS = {
    "ربات و اتوماسیون": "برای پیاده‌سازی یک ربات یا اتوماسیون پایدار، معمولاً هسته منطق را ماژولار و همراه با مدیریت خطا و لاگ‌نویسی می‌نویسم تا روی سرور یا سیستم شما بدون دردسر کار کند",
    "هوش مصنوعی و ایجنت": "برای این پروژه مبتنی بر AI، ساختار کار را به‌شکل ماژولار و با کنترل دقیق خروجی‌ها (و جلوگیری از خطای مدل) پیاده‌سازی می‌کنم",
    "وب و فرانت‌اند": "رابط کاربری را کاملاً واکنش‌گرا (RTL/فارسی)، سریع و با ساختار کد تمیز پیاده‌سازی می‌کنم تا توسعه بعدی آن راحت باشد",
    "بک‌اند و API": "سرویس و API را امن، مستندسازی‌شده و همراه با تست‌های اصلی پیاده‌سازی می‌کنم",
    "داده و اکسل": "پردازش داده و خودکارسازی اکسل/گزارش‌ها را به‌صورت دقیق و قابل استفاده مجدد تحویل می‌دهم",
    "وردپرس و CMS": "توسعه یا اصلاح وردپرس/ووکامرس را مستقل و بدون تداخل با قالب و افزونه‌های فعلی انجام می‌دهم",
    "اپلیکیشن و دسکتاپ": "نسخه سبک، تمیز و قابل توسعه این نرم‌افزار را مطابق نیازمندی شما پیاده‌سازی می‌کنم",
}

_FA_QUESTIONS = {
    "ربات و اتوماسیون": "لطفاً بفرمایید قرار است روی چه بستری (سرور لینوکس یا ویندوز) اجرا شود و آیا دسترسی API مقصد آماده است؟",
    "هوش مصنوعی و ایجنت": "آیا کلید API مدل موردنظر (مثل OpenAI یا Gemini) را دارید یا پیشنهاد معماری کم‌هزینه را هم بفرستم؟",
    "وب و فرانت‌اند": "آیا طرح آماده (فیگما یا نمونه مشابه) مدنظرتان است یا بر اساس وایرفریم پیشنهادی پیش برویم؟",
    "بک‌اند و API": "سرویس فعلی روی چه تکنولوژی یا دیتابیسی قرار دارد و خروجی نهایی را در چه قالبی نیاز دارید؟",
    "داده و اکسل": "ممکن است یک نمونه کوچک (بدون اطلاعات حساس) از فایل ورودی و فرمت خروجی مطلوب ارسال کنید؟",
    "وردپرس و CMS": "نام قالب و افزونه‌های کلیدی فعلی سایت چیست تا سازگاری کامل را از ابتدا بررسی کنیم؟",
    "اپلیکیشن و دسکتاپ": "خروجی نهایی برای کدام سیستم‌عامل‌ها لازم است و آیا نیاز به اتصال به دیتابیس/سرور خارجی دارد؟",
}

_EN_OPENERS = {
    "ربات و اتوماسیون": "I keep automation scripts reliable by separating fetching/processing from output, adding retries/logging, and delivering a clean schedule-ready setup",
    "هوش مصنوعی و ایجنت": "To keep an LLM workflow dependable, I build structured prompts, strict JSON validation, and fallback handling so outputs stay predictable in production",
    "وب و فرانت‌اند": "I focus on clean component structure, fast loading states, and responsive desktop/mobile layout so the UI feels polished from day one",
    "بک‌اند و API": "I design APIs with clear typed contracts, input validation, and clean error handling so integration and future changes stay simple",
    "داده و اکسل": "I build repeatable data/Excel pipelines with schema checks and clear documentation so you can rerun everything in seconds",
    "وردپرس و CMS": "I keep WordPress/WooCommerce changes lightweight and isolated so they never break your active theme or plugins",
    "اپلیکیشن و دسکتاپ": "I build clean, maintainable apps structured around clear state management and reliable builds",
}

_EN_QUESTIONS = {
    "ربات و اتوماسیون": "Where do you plan to run this (VPS, local machine, or a free scheduled runner like GitHub Actions), and do you have sample input/target URLs?",
    "هوش مصنوعی و ایجنت": "Do you already have a preferred LLM API key/model (OpenAI, Gemini, etc.), or should I suggest the most cost-effective setup?",
    "وب و فرانت‌اند": "Do you have a Figma design or reference site ready, or would you like me to propose a clean layout?",
    "بک‌اند و API": "Which stack/database is currently in place, and are API docs (Swagger/Postman) ready to inspect?",
    "داده و اکسل": "Could you share a small anonymized sample of your input file and desired output columns?",
    "وردپرس و CMS": "Which theme and key plugins are currently active so I can confirm compatibility before quoting?",
    "اپلیکیشن و دسکتاپ": "Which target OS/platforms do you need first, and does it connect to an existing backend?",
}


def build_proposal(p: Project) -> str:
    skills_txt = ", ".join(p.matched_skills[:4]) if p.matched_skills else p.category
    if p.language == "en":
        opener = _EN_OPENERS.get(
            p.category,
            "I reviewed your requirements carefully and can deliver a clean, well-tested implementation in clear milestones",
        )
        question = _EN_QUESTIONS.get(
            p.category,
            "Could you share any sample inputs or target deadline so I can send a tight quote and plan?",
        )
        return (
            f"Hi,\n"
            f"Regarding \"{p.title}\" ({skills_txt}): {opener}.\n\n"
            f"Quick question before we finalize scope and timeline: {question}\n"
            f"Happy to send a short step-by-step plan if that helps."
        )

    skills_fa = "، ".join(p.matched_skills[:4]) if p.matched_skills else p.category
    opener = _FA_OPENERS.get(
        p.category,
        "این پروژه را با کدنویسی تمیز، تست‌شده و تحویل مرحله‌به‌مرحله می‌توانیم جمع کنیم",
    )
    question = _FA_QUESTIONS.get(
        p.category,
        "لطفاً جزئیات دقیق‌تر خروجی مدنظرتان و زمان‌بندی ایده‌آل را بفرمایید.",
    )
    return (
        f"سلام وقت بخیر،\n"
        f"توضیحات پروژه «{p.title}» را بررسی کردم. با تمرکز روی {skills_fa}، {opener}.\n\n"
        f"برای اعلام زمان و هزینه دقیق: {question}\n"
        f"اگر مایل باشید پیش از شروع یک نقشه راه کوتاه از مراحل اجرا برایتان می‌فرستم."
    )


def score_project(p: Project, min_score: int = 55) -> Project:
    norm_title = normalize_text(p.title)
    norm_desc = normalize_text(p.description)
    norm_skills = normalize_text(" ".join(p.skills))
    full_text = f"{norm_title} {norm_skills} {norm_desc}"

    p.reasons = []
    p.red_flags = []
    p.matched_skills = []
    p.excluded_reason = ""

    # 1. Onsite exclusion
    if p.is_onsite or (
        "حضوری" in full_text
        and not any(k in full_text for k in ("دورکاری", "ریموت", "remote", "آنلاین"))
    ):
        p.score = 0
        p.confidence = "حذف‌شده"
        p.excluded_reason = "حضوری / غیر دورکاری"
        return p

    # 2. Hard exclusions
    for reason_label, terms in EXCLUSION_RULES:
        for term in terms:
            strict_full = reason_label.startswith("مغایر") or reason_label.startswith("محدودیت")
            if _kw_match(term, norm_title) or (strict_full and _kw_match(term, full_text)):
                p.score = 0
                p.confidence = "حذف‌شده"
                p.excluded_reason = f"{reason_label} ({term})"
                return p
            if not strict_full and _kw_match(term, norm_skills):
                if not any(
                    _kw_match(st, norm_title)
                    for st in (
                        "ربات", "سایت", "وب", "اپلیکیشن", "پایتون", "python",
                        "api", "اتوماسیون", "هوش مصنوعی", "ai", "اکسل", "اسکریپت",
                        "react", "next", "node", "django", "wordpress", "bot", "script",
                    )
                ):
                    p.score = 0
                    p.confidence = "حذف‌شده"
                    p.excluded_reason = f"{reason_label} ({term})"
                    return p

    # 3. Category matching
    cat_scores: dict[str, int] = {}
    cat_matches: dict[str, list[str]] = {}
    all_matched: list[str] = []
    seen_matched: set[str] = set()

    for cat_name, keywords in CATEGORIES:
        c_score = 0
        c_hits: list[str] = []
        for kw, weight in keywords:
            hit_score = 0
            if _kw_match(kw, norm_title):
                hit_score = weight
            elif _kw_match(kw, norm_skills):
                hit_score = int(round(weight * 0.65))
            elif _kw_match(kw, norm_desc):
                hit_score = int(round(weight * 0.45))

            if hit_score > 0:
                c_score += hit_score
                c_hits.append(kw)
                key = kw.lower()
                if key not in seen_matched:
                    seen_matched.add(key)
                    all_matched.append(kw)

        if c_score > 0:
            cat_scores[cat_name] = c_score
            cat_matches[cat_name] = c_hits

    if not cat_scores:
        p.score = 10
        p.confidence = "پایین"
        p.category = "نامرتبط / غیرتخصصی"
        p.excluded_reason = "تطابق فنی مشخصی با مهارت‌های نرم‌افزاری و هوش مصنوعی یافت نشد"
        return p

    best_cat = max(cat_scores, key=lambda c: cat_scores[c])
    p.category = best_cat
    p.matched_skills = all_matched[:8]

    best_raw = min(cat_scores[best_cat], 45)
    other_total = sum(v for k, v in cat_scores.items() if k != best_cat)
    synergy = min(other_total // 4, 15)
    score = 22 + best_raw + synergy
    p.reasons.append(f"تطابق اصلی با «{best_cat}» ({', '.join(cat_matches[best_cat][:4])})")

    title_or_skill_hit = any(
        _kw_match(kw, norm_title) or _kw_match(kw, norm_skills)
        for kw in all_matched
    )
    if not title_or_skill_hit:
        score -= 18
        p.red_flags.append("کلیدواژه فنی فقط در توضیحات آمده و در عنوان/مهارت‌ها نیست")

    # 4. Multi-currency budget scoring
    if p.budget_max is not None and p.budget_max > 0:
        if p.currency == "IRT":
            if p.budget_max >= 10_000_000:
                score += 8
                p.reasons.append("بودجه خوب (۱۰ میلیون تومان به بالا)")
            elif p.budget_max >= 2_000_000:
                score += 5
                p.reasons.append("بودجه مناسب (۲ میلیون تومان به بالا)")
            elif p.budget_max < 500_000:
                score -= 12
                p.red_flags.append("بودجه خیلی پایین (زیر ۵۰۰ هزار تومان)")
        elif p.currency == "USD":
            if p.budget_max >= 500:
                score += 8
                p.reasons.append(f"بودجه دلاری عالی (تا ${p.budget_max:,})")
            elif p.budget_max >= 100:
                score += 5
                p.reasons.append(f"بودجه دلاری مناسب (تا ${p.budget_max:,})")
            elif p.budget_max < 20:
                score -= 10
                p.red_flags.append("بودجه دلاری خیلی پایین (زیر $20)")
        elif p.currency == "USD_YEAR":
            if p.budget_max >= 40_000:
                score += 6
                p.reasons.append(f"حقوق سالانه جذاب (تا ${p.budget_max:,})")

    if p.job_type == "freelance":
        score += 4
        p.reasons.append("پروژه فریلنسری مستقیم (تحویل کوتاه‌مدت)")

    if p.bids_count is not None:
        if p.bids_count <= 5:
            score += 8
            p.reasons.append(f"رقابت کم ({p.bids_count} پیشنهاد)")
        elif p.bids_count >= 30:
            score -= 10
            p.red_flags.append(f"رقابت سنگین ({p.bids_count} پیشنهاد)")

    if p.employer_rate is not None and p.employer_rate >= 4.5:
        score += 5
        p.reasons.append(f"کارفرمای خوش‌امتیاز ({p.employer_rate}/5)")

    if len(p.description.strip()) >= 120:
        score += 5
        p.reasons.append("توضیحات پروژه شفاف و کامل است")
    elif len(p.description.strip()) < 45:
        score -= 8
        p.red_flags.append("توضیحات پروژه خیلی کوتاه یا مبهم است")

    has_heavy_native = any(_kw_match(t, full_text) for t in HEAVY_NATIVE_TERMS)
    has_cross_web = any(_kw_match(t, full_text) for t in CROSS_WEB_TERMS)
    if has_heavy_native and not has_cross_web:
        score -= 15
        p.red_flags.append("نیاز به موتور بازی‌سازی یا نیتیو/فریم‌ور سنگین")

    if p.is_urgent:
        p.reasons.append("آگهی فوری — پاسخ سریع مزیت دارد")

    p.score = max(0, min(100, int(round(score))))
    if p.score >= 80:
        p.confidence = "حتمی (عالی)"
    elif p.score >= 65:
        p.confidence = "بالا"
    elif p.score >= min_score:
        p.confidence = "متوسط"
    else:
        p.confidence = "پایین"

    if p.score >= min_score:
        p.proposal_draft = build_proposal(p)

    return p


def score_projects(projects: list[Project], min_score: int = 55) -> list[Project]:
    for p in projects:
        score_project(p, min_score=min_score)
    return sort_projects(projects)


def sort_projects(projects: list[Project]) -> list[Project]:
    return sorted(
        projects,
        key=lambda x: (
            0 if not x.excluded_reason else 1,
            -x.score,
            0 if x.ai_evaluated else 1,
            x.bids_count if x.bids_count is not None else 999,
            -(x.budget_max or 0),
        ),
    )
