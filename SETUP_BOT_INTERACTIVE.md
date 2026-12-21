# راهنمای فعال‌سازی ۳ قابلیت جدید (کانال تلگرام + ربات دوطرفه + ایمیل Upwork/جابینجا و پاسخ کارفرما)

بخش‌های اسکن کانال تلگرام و دکمه‌های شیشه‌ای **همین الان روی GitHub Actions فعال شده‌اند**. برای تکمیل بخش دوطرفه (پاسخ به کلیک دکمه‌ها و `/scan`) و رصد ایمیل، فقط این ۲ تنظیم کوتاه باقی می‌ماند:

---

## ۱. فعال‌سازی ربات دوطرفه تلگرام (رایگان روی Cloudflare Workers — ۳ دقیقه)
فایل آماده بدون هیچ پکیج اضافی: `cloudflare_worker/worker.js`

1. وارد [dash.cloudflare.com](https://dash.cloudflare.com) شوید → `Workers & Pages` → `Create` → `Create Worker`.
2. کل محتوای `cloudflare_worker/worker.js` را در ادیتور پیست و **Deploy** بزنید.
3. در `Settings → Variables and Secrets` این مقادیر را اضافه کنید:
   - `TELEGRAM_BOT_TOKEN` (همان توکن ربات)
   - `TELEGRAM_CHAT_ID` (`7629056475`)
   - `GEMINI_API_KEY` (همان کلید Gemini)
   - `GITHUB_TOKEN` (یک Fine-grained PAT از GitHub با دسترسی `Actions: Read and write` روی ریپوی `freelance-scout`)
   - `GITHUB_REPO` = `batmankhofash666-ui/freelance-scout`
   - `WEBHOOK_SECRET` = یک رمز تصادفی دلخواه (مثلاً `scout_secret_987654`)
4. یک بار این آدرس را در مرورگر باز کنید تا Webhook و منوی دستورات خودکار ثبت شوند:
   `https://<WORKER-NAME>.<SUBDOMAIN>.workers.dev/setup-webhook?secret=<WEBHOOK_SECRET>`

بعد از آن، داخل خود تلگرام می‌توانید بزنید:
- `/scan` — اجرای فوری اسکن ابری روی همه سایت‌ها و کانال‌ها
- `/top`، `/iran`، `/global`، `/status`
- کلیک روی دکمه‌های شیشه‌ای **`🔄 پروپوزال جدید`**، **`✂️ کوتاه‌ترش کن`** و **`🗺️ نقشه اجرا`** روی هر کارت!

---

## ۲. فعال‌سازی ایمیل هشدار Upwork / جابینجا و «هشدار پاسخ کارفرما» (۲ دقیقه)
1. در اکانت گوگل خود (`myaccount.google.com/apppasswords`) یک **App Password** ۱۶ حرفی بسازید (نیاز به روشن بودن 2-Step Verification دارد).
2. در **GitHub Secrets** مخزن `freelance-scout` این ۳ مقدار را ثبت کنید:
   - `IMAP_HOST` = `imap.gmail.com`
   - `IMAP_USER` = ایمیل جیمیل شما
   - `IMAP_PASSWORD` = آن رمز ۱۶ حرفی App Password
3. تمام! از این لحظه:
   - در هر اسکن (`daily-scout.yml`) آگهی‌های ایمیلی **Upwork**، **جابینجا** و **جاب‌ویژن** جداگانه استخراج و امتیازدهی می‌شوند.
   - ورک‌فلوی `.github/workflows/imap-alerts.yml` **هر ۳۰ دقیقه** چک می‌کند؛ به‌محض اینکه کارفرمایی به پیشنهادتان جواب بدهد، خلاصه فارسی + پیشنهاد پاسخ آماده + لینک مستقیم گفتگو را بلافاصله در همین ربات تلگرام می‌فرستد.

---

## ۳. اضافه/حذف کردن کانال‌های پروژه‌یابی تلگرام
لیست کانال‌های پیش‌فرض داخل `config.json` در بخش `telegram_channels` قرار دارد (یا می‌توانید متغیر `TELEGRAM_CHANNELS` را به‌صورت کاماجدا در GitHub Secrets ست کنید).
