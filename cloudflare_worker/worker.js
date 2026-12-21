/**
 * 2-Way Multi-User Single-Message Interactive Telegram Bot (Free Cloudflare Worker)
 *
 * Features:
 *  - Works for ANY Telegram user (multi-user open browsing + Gemini rewrites with 10s cooldown)
 *  - Admin-only /scan trigger (TELEGRAM_CHAT_ID) using GITHUB_TOKEN (Actions:write)
 *  - Single-message in-place navigation via editMessageText (zero chat clutter!)
 *  - 10 listings per page across ALL qualified listings + native Telegram WebApp scrollable dashboard
 *  - Strict RTL/LTR BiDi formatting (\u200F RLM, \u200E LRM, \u2066...\u2069 LRI/PDI)
 */

const DEFAULT_REPO = "batmankhofash666-ui/freelance-scout";
const WORKFLOW_FILE = "daily-scout.yml";
const PAGE_SIZE = 10;
const REWRITE_COOLDOWN_MS = 10_000;

const RLM = "\u200F";
const LRM = "\u200E";
const LRI = "\u2066";
const PDI = "\u2069";

// Best-effort in-isolate cooldown map to protect free Gemini quota across multiple users
const userCooldowns = new Map();

const esc = (s) =>
  String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

const faDigits = (v) =>
  String(v ?? "").replace(/[0-9]/g, (d) => "۰۱۲۳۴۵۶۷۸۹"[Number(d)]);

const ltrIso = (s) => {
  const txt = String(s ?? "").trim();
  return txt ? `${LRI}${txt}${PDI}` : "";
};

const rtlLine = (s) => (s ? `${RLM}${s}` : "");

function cleanBidiProposal(text, lang) {
  const isEn = lang === "en";
  const lines = String(text ?? "")
    .replace(/\r\n/g, "\n")
    .split("\n");
  const out = [];
  for (let raw of lines) {
    let line = raw.replace(/[\u200E\u200F\u202A-\u202E\u2066-\u2069]/g, "").trimEnd();
    if (!line.trim()) {
      out.push("");
      continue;
    }
    if (isEn) {
      out.push(`${LRM}${line.trim()}`);
    } else {
      line = line.replace(/^[-*]\s+/, "• ");
      line = line.replace(/,\s*(?=[\u0600-\u06FF])/g, "، ");
      out.push(`${RLM}${line.trim()}`);
    }
  }
  return out.join("\n").trim();
}

function dashboardUrl(env) {
  const repo = env.GITHUB_REPO || DEFAULT_REPO;
  const [owner, name] = repo.split("/");
  return `https://${owner}.github.io/${name}/`;
}

function isAdmin(env, chatId) {
  const adminId = String(env.TELEGRAM_CHAT_ID || "").trim();
  return Boolean(adminId && String(chatId) === adminId);
}

async function tgCall(env, method, payload) {
  const resp = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return resp.json().catch(() => ({ ok: false }));
}

async function upsertMsg(env, chatId, messageId, text, replyMarkup = null) {
  const safeText = text.length > 3950 ? text.slice(0, 3940) + "…" : text;
  if (messageId) {
    const editPayload = {
      chat_id: chatId,
      message_id: messageId,
      text: safeText,
      parse_mode: "HTML",
      disable_web_page_preview: true,
    };
    if (replyMarkup) editPayload.reply_markup = replyMarkup;
    const res = await tgCall(env, "editMessageText", editPayload);
    if (res.ok) return res;
    if (res.description && res.description.includes("message is not modified")) {
      return res;
    }
  }
  const sendPayload = {
    chat_id: chatId,
    text: safeText,
    parse_mode: "HTML",
    disable_web_page_preview: true,
  };
  if (replyMarkup) sendPayload.reply_markup = replyMarkup;
  return tgCall(env, "sendMessage", sendPayload);
}

async function answerCb(env, callbackQueryId, text = "", showAlert = false) {
  return tgCall(env, "answerCallbackQuery", {
    callback_query_id: callbackQueryId,
    text: text.slice(0, 190),
    show_alert: showAlert,
  });
}

async function fetchLatestReport(env) {
  const repo = env.GITHUB_REPO || DEFAULT_REPO;
  const url = `https://raw.githubusercontent.com/${repo}/main/reports/latest.json?t=${Date.now()}`;
  const resp = await fetch(url, { cf: { cacheTtl: 0 } });
  if (!resp.ok) throw new Error(`HTTP ${resp.status} reading latest.json`);
  return resp.json();
}

function filterProjects(projects, filterKey) {
  const list = Array.isArray(projects) ? projects : [];
  if (filterKey === "iran") return list.filter((p) => p.market === "iran");
  if (filterKey === "global") return list.filter((p) => p.market === "global");
  if (filterKey === "ai") return list.filter((p) => p.ai_evaluated);
  return list;
}

function filterLabel(filterKey) {
  if (filterKey === "iran") return "ایران";
  if (filterKey === "global") return "جهانی (دلاری)";
  if (filterKey === "ai") return "تحلیل‌شده با AI";
  return "همه آگهی‌ها";
}

function formatBudgetShort(p) {
  if (p.currency === "USD") {
    if (p.budget_min && p.budget_max && p.budget_min !== p.budget_max) return `$${p.budget_min}-$${p.budget_max}`;
    if (p.budget_max) return `up to $${p.budget_max}`;
    return "Negotiable (USD)";
  }
  if (p.currency === "USD_YEAR") {
    return p.budget_max ? `up to $${p.budget_max}/yr` : "ذکر نشده";
  }
  if (p.currency === "TEXT") return p.budget_raw || "توافقی";
  if (p.budget_min && p.budget_max && p.budget_min !== p.budget_max) {
    return `${Number(p.budget_min).toLocaleString("en-US")} تا ${Number(p.budget_max).toLocaleString("en-US")} تومان`;
  }
  if (p.budget_max) return `تا ${Number(p.budget_max).toLocaleString("en-US")} تومان`;
  return "توافقی";
}

function formatPageText(report, items, filterKey, page, totalPages) {
  const start = page * PAGE_SIZE;
  const slice = items.slice(start, start + PAGE_SIZE);
  const lines = [
    rtlLine(`<b>📡 ${filterLabel(filterKey)} — ${ltrIso(report.report_date)}</b>`),
    rtlLine(
      `صفحه <b>${faDigits(page + 1)}</b> از <b>${faDigits(totalPages)}</b> | مجموع: <b>${faDigits(items.length)}</b> آگهی`
    ),
    "",
  ];
  slice.forEach((p, i) => {
    const num = start + i + 1;
    const rawTitle = String(p.title || "");
    const shortTitle = esc(rawTitle.length > 68 ? rawTitle.slice(0, 68) + "…" : rawTitle);
    const titleHtml = p.language === "en" ? ltrIso(shortTitle) : shortTitle;
    const budgetHtml = ltrIso(esc(formatBudgetShort(p)));
    const aiMark = p.ai_evaluated ? " • AI" : "";
    lines.push(
      rtlLine(`<b>${faDigits(num)}. [${faDigits(p.score)}]</b> <a href="${esc(p.url)}">${titleHtml}</a>`) +
        "\n" +
        rtlLine(`   ${esc(p.source_fa)} | ${budgetHtml}${aiMark}`)
    );
  });
  lines.push("");
  lines.push(rtlLine("روی شماره هر آگهی بزن تا پروپوزال و جزئیات در همین پیام باز شود 👇"));
  return lines.join("\n");
}

function buildListKeyboard(env, chatId, items, filterKey, page, totalPages) {
  const start = page * PAGE_SIZE;
  const slice = items.slice(start, start + PAGE_SIZE);
  const rows = [];

  // Compact numbered buttons (5 per row) -> opens item detail in the SAME message
  const numBtns = slice.map((_, i) => ({
    text: `${faDigits(start + i + 1)}`,
    callback_data: `v:${filterKey}:${page}:${i}`,
  }));
  if (numBtns.length > 0) rows.push(numBtns.slice(0, 5));
  if (numBtns.length > 5) rows.push(numBtns.slice(5, 10));

  // Pagination row
  const prevPage = Math.max(0, page - 1);
  const nextPage = Math.min(totalPages - 1, page + 1);
  rows.push([
    { text: page > 0 ? "◀️ قبلی" : "·", callback_data: page > 0 ? `p:${filterKey}:${prevPage}` : "noop" },
    { text: `📄 ${faDigits(page + 1)}/${faDigits(totalPages)}`, callback_data: "noop" },
    { text: page < totalPages - 1 ? "بعدی ▶️" : "·", callback_data: page < totalPages - 1 ? `p:${filterKey}:${nextPage}` : "noop" },
  ]);

  // Filter tabs row
  const mark = (k, lbl) => (filterKey === k ? `✅ ${lbl}` : lbl);
  rows.push([
    { text: mark("all", "همه"), callback_data: "p:all:0" },
    { text: mark("iran", "ایران"), callback_data: "p:iran:0" },
    { text: mark("global", "جهانی"), callback_data: "p:global:0" },
    { text: mark("ai", "AI"), callback_data: "p:ai:0" },
  ]);

  // Scrollable WebApp dashboard + admin-only scan
  const bottomRow = [{ text: "📱 صفحه کامل قابل اسکرول", web_app: { url: dashboardUrl(env) } }];
  if (isAdmin(env, chatId)) {
    bottomRow.push({ text: "🔍 اسکن فوری", callback_data: "cmd:scan" });
  }
  rows.push(bottomRow);
  return { inline_keyboard: rows };
}

function buildDetailKeyboard(env, p, filterKey, page, idx) {
  return {
    inline_keyboard: [
      [{ text: "🔗 مشاهده و ارسال پیشنهاد", url: p.url }],
      [
        { text: "🔄 پروپوزال جدید", callback_data: `r:${filterKey}:${page}:${idx}` },
        { text: "✂️ کوتاه‌ترش کن", callback_data: `s:${filterKey}:${page}:${idx}` },
      ],
      [
        { text: "🗺️ نقشه اجرا", callback_data: `m:${filterKey}:${page}:${idx}` },
        { text: "🔙 بازگشت به لیست", callback_data: `p:${filterKey}:${page}` },
      ],
      [{ text: "📱 صفحه کامل قابل اسکرول", web_app: { url: dashboardUrl(env) } }],
    ],
  };
}

function formatDetailText(p, globalNum, extraProposal = null, extraLabel = null) {
  const titleHtml = p.language === "en" ? ltrIso(esc(p.title)) : esc(p.title);
  const budgetHtml = ltrIso(esc(formatBudgetShort(p)));
  const aiLine = p.ai_evaluated
    ? rtlLine(
        `💰 قیمت/زمان AI: <b>${esc(p.ai_suggested_price || "—")}</b> (${esc(p.ai_estimated_time || "—")})`
      ) +
      (p.ai_win_angle ? `\n${rtlLine(`🎯 نکته طلایی: ${esc(p.ai_win_angle)}`)}` : "")
    : "";
  const proposal = extraProposal ?? p.proposal_draft ?? "";
  const bidiProp = proposal ? cleanBidiProposal(proposal, p.language || "fa") : "";
  const propLabel = extraLabel || "پیشنهاد آماده ارسال:";
  const propBlock = bidiProp
    ? `\n\n${rtlLine(`<b>${esc(propLabel)}</b>`)}\n<pre>${esc(bidiProp.slice(0, 2200))}</pre>`
    : "";

  return [
    rtlLine(`<b>#${faDigits(globalNum)} — ${titleHtml}</b>`),
    rtlLine(`⭐ امتیاز: <b>${faDigits(p.score)}/۱۰۰</b> | ${esc(p.source_fa)} | ${esc(p.category || "")}`),
    rtlLine(`💵 بودجه: ${budgetHtml}`),
    aiLine,
    propBlock,
  ]
    .filter(Boolean)
    .join("\n");
}

async function renderPage(env, chatId, messageId, filterKey, reqPage) {
  const report = await fetchLatestReport(env);
  const items = filterProjects(report.projects, filterKey);
  if (!items.length) {
    const emptyText =
      rtlLine(`<b>${filterLabel(filterKey)}</b>`) + "\n" + rtlLine("در حال حاضر موردی در این فیلتر ثبت نشده است.");
    return upsertMsg(env, chatId, messageId, emptyText, buildListKeyboard(env, chatId, [], filterKey, 0, 1));
  }
  const totalPages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
  const page = Math.max(0, Math.min(totalPages - 1, Number(reqPage) || 0));
  const text = formatPageText(report, items, filterKey, page, totalPages);
  const kb = buildListKeyboard(env, chatId, items, filterKey, page, totalPages);
  return upsertMsg(env, chatId, messageId, text, kb);
}

async function triggerGitHubScan(env, chatId, market = "all") {
  if (!isAdmin(env, chatId)) {
    return { ok: false, msg: "اجرای اسکن دستی فقط برای مدیر ربات فعال است؛ تو می‌توانی همه آگهی‌های جدید و پروپوزال‌ساز را آزادانه استفاده کنی." };
  }
  if (!env.GITHUB_TOKEN) {
    return { ok: false, msg: "متغیر GITHUB_TOKEN در تنظیمات Cloudflare Worker تنظیم نشده است (برای فعال‌سازی اسکن فوری اضافه‌اش کن)." };
  }
  const repo = env.GITHUB_REPO || DEFAULT_REPO;
  const resp = await fetch(
    `https://api.github.com/repos/${repo}/actions/workflows/${WORKFLOW_FILE}/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "User-Agent": "freelance-scout-worker",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: "main", inputs: { pages: "2", market } }),
    }
  );
  if (resp.status === 204) {
    return { ok: true, msg: "✅ اسکن ابری روی GitHub Actions شروع شد! حدود ۱ تا ۲ دقیقه دیگر لیست جدید ارسال می‌شود." };
  }
  const errTxt = await resp.text();
  return { ok: false, msg: `خطا در شروع اسکن (HTTP ${resp.status}): ${errTxt.slice(0, 140)}` };
}

async function callGeminiRewrite(env, project, mode) {
  if (!env.GEMINI_API_KEY) {
    return "GEMINI_API_KEY در Cloudflare Worker تنظیم نشده است.";
  }
  const isEn = project.language === "en";
  const instruction = isEn
    ? mode === "short"
      ? "Write a crisp, human, high-converting 4-line freelance proposal in 100% pure English (strict LTR, zero Persian/Arabic characters, no clichés). Return only the proposal text."
      : "Write a fresh, natural, non-cliché freelance proposal (80-120 words) in 100% pure English (strict LTR, zero Persian/Arabic characters, use '- ' bullets, specific hook, 2 steps, 1 smart question). Return only the proposal text."
    : mode === "short"
      ? "یک نسخه خیلی کوتاه، صمیمی، تیز و مستقیم (حداکثر ۴ خط، بدون کلیشه) به زبان فارسی بنویس. قانون اکید راست‌به‌چپ (RTL): هر خط حتماً با یک کلمه فارسی شروع شود، از بولت «• » و علائم فارسی (، و ؟) استفاده کن و فقط متن نهایی پروپوزال را برگردان."
      : "یک پروپوزال کاملاً جدید با زاویه دید متفاوت، طبیعی و غیرکلیشه‌ای (۸۰ تا ۱۳۰ کلمه، شامل قلاب اختصاصی، ۲ گام اجرایی و ۱ سوال فنی) به زبان فارسی بنویس. قانون اکید راست‌به‌چپ (RTL): هر خط و بولت حتماً با یک کلمه فارسی شروع شود، هرگز خط را با کلمه انگلیسی یا «- » شروع نکن، از «• » و علائم فارسی (، و ؟) استفاده کن و فقط متن نهایی پروپوزال را برگردان.";

  const userInput =
    `Title: ${project.title}\n` +
    `Source: ${project.source_fa}\n` +
    `Budget: ${formatBudgetShort(project)}\n` +
    `Description: ${(project.description || "").slice(0, 1400)}`;

  const models = ["gemini-3.5-flash-lite", "gemini-4-hydrogen"];
  for (const model of models) {
    try {
      const resp = await fetch("https://generativelanguage.googleapis.com/v1beta/interactions", {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-goog-api-key": env.GEMINI_API_KEY },
        body: JSON.stringify({ model, system_instruction: instruction, input: userInput, store: false }),
      });
      if (!resp.ok) continue;
      const data = await resp.json();
      const parts = [];
      for (const step of data.steps || []) {
        if (step.type === "model_output") {
          for (const item of step.content || []) {
            if (item.type === "text" && item.text) parts.push(item.text);
          }
        }
      }
      if (parts.length) return parts.join("").trim();
    } catch (_) {
      continue;
    }
  }
  return "در لحظه خطایی در اتصال به Gemini رخ داد؛ لطفاً چند ثانیه بعد دوباره بزن.";
}

async function handleCommand(env, chatId, cmdText) {
  const cmd = cmdText.trim().split(/\s+/)[0].toLowerCase().replace(/@.*$/, "");
  if (cmd === "/top") return renderPage(env, chatId, null, "all", 0);
  if (cmd === "/iran") return renderPage(env, chatId, null, "iran", 0);
  if (cmd === "/global") return renderPage(env, chatId, null, "global", 0);
  if (cmd === "/ai") return renderPage(env, chatId, null, "ai", 0);
  if (cmd === "/scan") {
    const res = await triggerGitHubScan(env, chatId, "all");
    return sendMsgSimple(env, chatId, rtlLine(esc(res.msg)), "all");
  }
  if (cmd === "/status") {
    const report = await fetchLatestReport(env);
    const st = report.stats || {};
    const msg = [
      rtlLine("<b>📊 وضعیت آخرین اجرای ابری</b>"),
      rtlLine(`📅 تاریخ: ${ltrIso(report.report_date)} (${ltrIso(st.generated_at || "")})`),
      rtlLine(`🔎 کل آگهی یکتا: <b>${faDigits(st.total_fetched ?? 0)}</b>`),
      rtlLine(`✅ واجد شرایط: <b>${faDigits(st.qualified_total ?? 0)}</b> (جدید: ${faDigits(st.new_qualified ?? 0)})`),
      rtlLine(`🤖 ایجنت AI: ${ltrIso(esc(st.ai_status || "—"))}`),
    ].join("\n");
    return upsertMsg(env, chatId, null, msg, {
      inline_keyboard: [
        [{ text: "📱 صفحه کامل قابل اسکرول", web_app: { url: dashboardUrl(env) } }],
        [{ text: "📋 مرور همه آگهی‌ها", callback_data: "p:all:0" }],
      ],
    });
  }
  // /start, /help, or unknown -> show page 1 directly (single message!)
  return renderPage(env, chatId, null, "all", 0);
}

async function sendMsgSimple(env, chatId, text, filterKey) {
  return upsertMsg(env, chatId, null, text, {
    inline_keyboard: [
      [{ text: "📱 صفحه کامل قابل اسکرول", web_app: { url: dashboardUrl(env) } }],
      [{ text: "📋 بازگشت به لیست آگهی‌ها", callback_data: `p:${filterKey}:0` }],
    ],
  });
}

async function handleCallback(env, cb) {
  const chatId = String(cb.message?.chat?.id || "");
  const messageId = cb.message?.message_id || null;
  const data = String(cb.data || "");

  if (data === "noop") return answerCb(env, cb.id);

  if (data === "cmd:scan") {
    await answerCb(env, cb.id, "در حال بررسی مجوز و شروع اسکن...");
    const res = await triggerGitHubScan(env, chatId, "all");
    return upsertMsg(env, chatId, messageId, rtlLine(esc(res.msg)), {
      inline_keyboard: [[{ text: "🔙 بازگشت به لیست", callback_data: "p:all:0" }]],
    });
  }

  if (data === "cmd:status") {
    await answerCb(env, cb.id, "دریافت وضعیت...");
    const report = await fetchLatestReport(env);
    const st = report.stats || {};
    const msg = [
      rtlLine("<b>📊 وضعیت آخرین اجرای ابری</b>"),
      rtlLine(`📅 تاریخ: ${ltrIso(report.report_date)} (${ltrIso(st.generated_at || "")})`),
      rtlLine(`🔎 کل آگهی یکتا: <b>${faDigits(st.total_fetched ?? 0)}</b>`),
      rtlLine(`✅ واجد شرایط: <b>${faDigits(st.qualified_total ?? 0)}</b> (جدید: ${faDigits(st.new_qualified ?? 0)})`),
      rtlLine(`🤖 ایجنت AI: ${ltrIso(esc(st.ai_status || "—"))}`),
    ].join("\n");
    return upsertMsg(env, chatId, messageId, msg, {
      inline_keyboard: [
        [{ text: "📱 صفحه کامل قابل اسکرول", web_app: { url: dashboardUrl(env) } }],
        [{ text: "🔙 بازگشت به لیست", callback_data: "p:all:0" }],
      ],
    });
  }

  // Backward compatibility for old buttons
  if (data === "cmd:top") { await answerCb(env, cb.id); return renderPage(env, chatId, messageId, "all", 0); }
  if (data === "cmd:iran") { await answerCb(env, cb.id); return renderPage(env, chatId, messageId, "iran", 0); }
  if (data === "cmd:global") { await answerCb(env, cb.id); return renderPage(env, chatId, messageId, "global", 0); }

  const parts = data.split(":");
  const action = parts[0];

  if (action === "p" && parts.length >= 3) {
    await answerCb(env, cb.id);
    return renderPage(env, chatId, messageId, parts[1], Number(parts[2]) || 0);
  }

  if (["v", "r", "s", "m"].includes(action) && parts.length >= 4) {
    const filterKey = parts[1];
    const page = Number(parts[2]) || 0;
    const idx = Number(parts[3]) || 0;

    if (action === "r" || action === "s") {
      const lastTs = userCooldowns.get(chatId) || 0;
      const waitMs = REWRITE_COOLDOWN_MS - (Date.now() - lastTs);
      if (waitMs > 0) {
        return answerCb(env, cb.id, `لطفاً ${Math.ceil(waitMs / 1000)} ثانیه صبر کن.`, true);
      }
      userCooldowns.set(chatId, Date.now());
    }

    await answerCb(
      env,
      cb.id,
      action === "v" ? "در حال باز کردن..." : action === "m" ? "نمایش نقشه اجرا..." : "در حال نوشتن با Gemini..."
    );

    const report = await fetchLatestReport(env);
    const items = filterProjects(report.projects, filterKey);
    const globalIdx = page * PAGE_SIZE + idx;
    const project = items[globalIdx];
    if (!project) {
      return renderPage(env, chatId, messageId, filterKey, 0);
    }

    const kb = buildDetailKeyboard(env, project, filterKey, page, idx);
    if (action === "v") {
      return upsertMsg(env, chatId, messageId, formatDetailText(project, globalIdx + 1), kb);
    }
    if (action === "m") {
      const steps = (project.ai_execution_plan || [])
        .map((s, i) => rtlLine(`${faDigits(i + 1)}. ${esc(s)}`))
        .join("\n");
      const desc = cleanBidiProposal((project.description || "").slice(0, 900), project.language || "fa");
      const msg = [
        rtlLine(`<b>🗺️ نقشه اجرا و جزئیات — ${project.language === "en" ? ltrIso(esc(project.title)) : esc(project.title)}</b>`),
        rtlLine(`💰 قیمت پیشنهادی AI: <b>${esc(project.ai_suggested_price || "—")}</b>`),
        rtlLine(`⏱️ زمان تخمینی: <b>${esc(project.ai_estimated_time || "—")}</b>`),
        project.ai_win_angle ? rtlLine(`🎯 نکته طلایی: ${esc(project.ai_win_angle)}`) : "",
        steps ? `\n${rtlLine("<b>مراحل اجرا:</b>")}\n${steps}` : "",
        `\n${rtlLine("<b>شرح آگهی:</b>")}\n${esc(desc)}`,
      ]
        .filter(Boolean)
        .join("\n");
      return upsertMsg(env, chatId, messageId, msg, kb);
    }
    if (action === "r" || action === "s") {
      const rewritten = await callGeminiRewrite(env, project, action === "s" ? "short" : "regen");
      const label = action === "s" ? "✂️ نسخه کوتاه و تیز:" : "🔄 پروپوزال جدید (زاویه متفاوت):";
      return upsertMsg(env, chatId, messageId, formatDetailText(project, globalIdx + 1, rewritten, label), kb);
    }
  }

  return answerCb(env, cb.id);
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    if (request.method === "GET" && url.pathname === "/setup-webhook") {
      if (env.WEBHOOK_SECRET && url.searchParams.get("secret") !== env.WEBHOOK_SECRET) {
        return new Response("Forbidden", { status: 403 });
      }
      const webhookUrl = `${url.origin}/webhook`;
      const hookRes = await tgCall(env, "setWebhook", {
        url: webhookUrl,
        secret_token: env.WEBHOOK_SECRET || undefined,
        allowed_updates: ["message", "callback_query"],
      });
      const cmdRes = await tgCall(env, "setMyCommands", {
        commands: [
          { command: "start", description: "باز کردن لیست صفحه‌بندی‌شده آگهی‌ها" },
          { command: "top", description: "همه آگهی‌های برتر" },
          { command: "iran", description: "فقط پروژه‌های ایرانی" },
          { command: "global", description: "فقط پروژه‌های جهانی (دلاری)" },
          { command: "ai", description: "فقط آگهی‌های تحلیل‌شده با AI" },
          { command: "status", description: "آمار آخرین اجرای ابری" },
          { command: "scan", description: "اسکن فوری (فقط مدیر ربات)" },
        ],
      });
      return Response.json({ webhookUrl, hookRes, cmdRes });
    }

    if (request.method !== "POST") {
      return new Response("Freelance Scout Telegram Bot Worker OK (multi-user v2)", { status: 200 });
    }

    if (env.WEBHOOK_SECRET) {
      const headerSecret = request.headers.get("X-Telegram-Bot-Api-Secret-Token");
      if (headerSecret !== env.WEBHOOK_SECRET) {
        return new Response("Unauthorized", { status: 401 });
      }
    }

    const update = await request.json().catch(() => null);
    if (!update) return new Response("OK", { status: 200 });

    const senderChat = String(
      update.message?.chat?.id || update.callback_query?.message?.chat?.id || ""
    );
    if (!senderChat) return new Response("OK", { status: 200 });

    if (update.message?.text) {
      ctx.waitUntil(handleCommand(env, senderChat, update.message.text));
    } else if (update.callback_query) {
      ctx.waitUntil(handleCallback(env, update.callback_query));
    }
    return new Response("OK", { status: 200 });
  },
};
