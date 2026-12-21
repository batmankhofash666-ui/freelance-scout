# رادار ۲۴/۷ پروژه‌های فریلنسری + ایجنت پروپوزال‌نویس AI (`freelance-scout`)

سیستم رایگان، ابری و بدون نیاز به روشن بودن کامپیوتر (فقط با کتابخانه استاندارد Python 3 — صفر وابستگی خارجی) که **۱۰ پلتفرم ایرانی و جهانی** + **ایمیل‌های هشدار (Upwork / Jobinja / ...)** را اسکن کرده، پروژه‌های مناسب تیم «انسان + هوش مصنوعی» را امتیازدهی می‌کند و با کمک یک **ایجنت AI آموزش‌دیده** برای بهترین فرصت‌ها پروپوزال اختصاصی آماده ارسال می‌نویسد.

## منابع پشتیبانی‌شده (۱۰ سایت زنده + IMAP)
- **ایران:** پونیشا، کارلنسر، پارس‌کدرز، کوئرا مگنت (دورکاری/پروژه‌ای)
- **جهانی (API و RSS رسمی):** Freelancer.com، RemoteOK، Remotive، WeWorkRemotely، Jobicy، Himalayas
- **پل ایمیل (اختیاری):** خواندن ایمیل‌های Job Alert از Upwork، جابینجا، جاب‌ویژن و... از طریق `IMAP`

## اجرای سریع روی سیستم خودتان

```powershell
python scout.py --pages 2
```

سایر گزینه‌ها:
- `python scout.py --market global` — فقط منابع جهانی (دلاری)
- `python scout.py --market iran` — فقط منابع ایرانی
- `python scout.py --only-new` — فقط فرصت‌های جدید
- `python scout.py --no-ai` — بدون فراخوانی ایجنت AI
- `python scout.py --ai-top 15` — تحلیل ۱۵ آگهی برتر توسط ایجنت AI
- `python scout.py --cloud` — حالت اجرای خودکار ابری (GitHub Actions)
- `python scout.py --open` — باز کردن داشبورد HTML در مرورگر

## آموزش ایجنت پروپوزال‌نویس
- [agent_profile.json](agent_profile.json) — پروفایل مهارت‌ها، خط قرمزها، قوانین لحن و راهنمای قیمت‌گذاری
- [agent_examples.json](agent_examples.json) — نمونه‌های طلایی (Few-Shot) فارسی و انگلیسی برای سبک نوشتاری

## اجرای ۲۴/۷ کاملاً رایگان (بدون روشن بودن PC)
راهنمای کامل گام‌به‌گام برای راه‌اندازی روی **GitHub Actions + GitHub Pages + Gemini Free API + Telegram Bot** در فایل [DEPLOY_CLOUD.md](DEPLOY_CLOUD.md) قرار دارد.
