/**
 * Simple, Beautiful, Multi-User Telegram Bot (Free Cloudflare Worker)
 *
 * UX philosophy:
 *  - Zero cramped button grids: clean 3-line welcome menu
 *  - 1-card-at-a-time swipeable view (edits the SAME single message)
 *  - Full-screen Telegram Mini App button with crisp Vazirmatn Persian font
 *  - Strict RTL/LTR BiDi formatting (\u200F RLM, \u200E LRM, \u2066...\u2069 LRI/PDI)
 *  - Multi-user open browsing + Gemini rewrites (10s per-user cooldown)
 *  - Admin-only /scan trigger (env.TELEGRAM_CHAT_ID)
 */

const DEFAULT_REPO = "batmankhofash666-ui/freelance-scout";
const WORKFLOW_FILE = "daily-scout.yml";
const REWRITE_COOLDOWN_MS = 10_000;

const RLM = "\u200F";
const LRM = "\u200E";
const LRI = "\u2066";
const PDI = "\u2069";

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
  for (const raw of lines) {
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
    if (res.description && res.description.includes("message is not modified")) return res;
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
  if (filterKey === "iran") return "🇮🇷 پروژه‌های ایران";
  if (filterKey === "global") return "🌍 پروژه‌های جهانی";
  if (filterKey === "ai") return "✨ پیشنهاد ویژه AI";
  return "📋 همه آگهی‌ها";
}

function formatBudgetShort(p) {
  if (p.currency === "USD") {
    if (p.budget_min && p.budget_max && p.budget_min !== p.budget_max) return `$${p.budget_min} - $${p.budget_max}`;
    if (p.budget_max) return `up to $${p.budget_max}`;
    return "توافقی (USD)";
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

function homeMenuKeyboard(env, chatId) {
  const row3 = [
    { text: "✨ پیشنهاد ویژه AI", callback_data: "c:ai:0" },
    { text: "📊 وضعیت", callback_data: "cmd:status" },
  ];
  if (isAdmin(env, chatId)) {
    row3.push({ text: "🔍 اسکن", callback_data: "cmd:scan" });
  }
  return {
    inline_keyboard: [
      [{ text: "📱 باز کردن همه آگهی‌ها (صفحه شیک)", web_app: { url: dashboardUrl(env) } }],
      [
        { text: "🇮🇷 پروژه‌های ایران", callback_data: "c:iran:0" },
        { text: "🌍 پروژه‌های جهانی", callback_data: "c:global:0" },
      ],
      row3,
    ],
  };
}

function showHome(env, chatId, messageId = null) {
  const text = [
    rtlLine("<b>رادار هوشمند پروژه‌های فریلنسری 🚀</b>"),
    "",
    rtlLine("برای مرور راحت و سریع همه آگهی‌ها با فونت خوانا، دکمه اول را بزن؛ یا همین‌جا کارت‌به‌کارت ورق بزن."),
  ].join("\n");
  return upsertMsg(env, chatId, messageId, text, homeMenuKeyboard(env, chatId));
}

function cardKeyboard(p, filterKey, idx, total) {
  const hasPrev = idx > 0;
  const hasNext = idx < total - 1;
  return {
    inline_keyboard: [
      [
        { text: hasPrev ? "▶️ قبلی" : "·", callback_data: hasPrev ? `c:${filterKey}:${idx - 1}` : "noop" },
        { text: `${faDigits(idx + 1)} از ${faDigits(total)}`, callback_data: "noop" },
        { text: hasNext ? "بعدی ◀️" : "·", callback_data: hasNext ? `c:${filterKey}:${idx + 1}` : "noop" },
      ],
      [
        { text: "🔗 رفتن به آگهی", url: p.url },
        { text: "🔄 پروپوزال جدید", callback_data: `r:${filterKey}:${idx}` },
      ],
      [
        { text: "✂️ کوتاه‌تر", callback_data: `s:${filterKey}:${idx}` },
        { text: "🗺️ نقشه اجرا", callback_data: `m:${filterKey}:${idx}` },
        { text: "🏠 منو", callback_data: "cmd:home" },
      ],
    ],
  };
}

function formatCardText(p, filterKey, extraProposal = null, extraLabel = null) {
  const isEn = p.language === "en";
  const titleHtml = isEn ? ltrIso(esc(p.title)) : esc(p.title);
  const budgetHtml = ltrIso(esc(formatBudgetShort(p)));
  const aiMeta = p.ai_evaluated
    ? rtlLine(`✨ برآورد AI: <b>${esc(p.ai_suggested_price || "—")}</b> (${esc(p.ai_estimated_time || "—")})`) +
      (p.ai_win_angle ? `\n${rtlLine(`🎯 نکته طلایی: ${esc(p.ai_win_angle)}`)}` : "")
    : "";

  const rawProposal = extraProposal ?? p.proposal_draft ?? "";
  const cleanProp = rawProposal ? cleanBidiProposal(rawProposal, isEn ? "en" : "fa") : "";
  const propLabel = extraLabel || "پروپوزال آماده (لمس کن و کپی بگیر):";
  const propBlock = cleanProp
    ? `\n\n${rtlLine(`<b>${esc(propLabel)}</b>`)}\n<pre>${esc(cleanProp.slice(0, 2100))}</pre>`
    : "";

  return [
    rtlLine(`<b>${filterLabel(filterKey)}</b>  •  ${esc(p.source_fa)}`),
    "",
    rtlLine(`<b>${titleHtml}</b>`),
    rtlLine(`⭐ امتیاز: <b>${faDigits(p.score)}/۱۰۰</b>  |  💵 ${budgetHtml}`),
    aiMeta,
    propBlock,
  ]
    .filter((ln) => ln !== "")
    .join("\n");
}

async function renderCard(env, chatId, messageId, filterKey, reqIdx, mode = "view") {
  const report = await fetchLatestReport(env);
  const items = filterProjects(report.projects, filterKey);
  if (!items.length) {
    return upsertMsg(
      env,
      chatId,
      messageId,
      rtlLine("در حال حاضر آگهی‌ای در این بخش نیست."),
      homeMenuKeyboard(env, chatId)
    );
  }
  const idx = Math.max(0, Math.min(items.length - 1, Number(reqIdx) || 0));
  const project = items[idx];
  const kb = cardKeyboard(project, filterKey, idx, items.length);

  if (mode === "plan") {
    const steps = (project.ai_execution_plan || [])
      .map((s, i) => rtlLine(`${faDigits(i + 1)}. ${esc(s)}`))
      .join("\n");
    const desc = cleanBidiProposal((project.description || "").slice(0, 950), project.language || "fa");
    const msg = [
      rtlLine(`<b>🗺️ نقشه اجرا — ${project.language === "en" ? ltrIso(esc(project.title)) : esc(project.title)}</b>`),
      "",
      project.ai_suggested_price ? rtlLine(`💰 قیمت پیشنهادی: <b>${esc(project.ai_suggested_price)}</b>`) : "",
      project.ai_estimated_time ? rtlLine(`⏱️ زمان تخمینی: <b>${esc(project.ai_estimated_time)}</b>`) : "",
      project.ai_win_angle ? rtlLine(`🎯 نکته طلایی: ${esc(project.ai_win_angle)}`) : "",
      steps ? `\n${rtlLine("<b>مراحل اجرا:</b>")}\n${steps}` : "",
      `\n${rtlLine("<b>شرح آگهی:</b>")}\n${esc(desc || "شرح ثبت نشده است.")}`,
    ]
      .filter(Boolean)
      .join("\n");
    return upsertMsg(env, chatId, messageId, msg, kb);
  }

  if (mode === "regen" || mode === "short") {
    const rewritten = await callGeminiRewrite(env, project, mode);
    const label = mode === "short" ? "✂️ نسخه کوتاه و آماده ارسال:" : "🔄 پروپوزال جدید:";
    return upsertMsg(env, chatId, messageId, formatCardText(project, filterKey, rewritten, label), kb);
  }

  return upsertMsg(env, chatId, messageId, formatCardText(project, filterKey), kb);
}

async function triggerGitHubScan(env, chatId, market = "all") {
  if (!isAdmin(env, chatId)) {
    return { ok: false, msg: "اجرای اسکن دستی فقط برای مدیر ربات فعال است؛ همه آگهی‌ها و پروپوزال‌ساز برای تو آزاد است." };
  }
  if (!env.GITHUB_TOKEN) {
    return { ok: false, msg: "برای فعال شدن اسکن فوری از تلگرام، کلید GITHUB_TOKEN را در تنظیمات Cloudflare Worker اضافه کن." };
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
    return { ok: true, msg: "✅ اسکن ابری شروع شد! حدود ۱ تا ۲ دقیقه دیگر لیست جدید می‌رسد." };
  }
  const errTxt = await resp.text();
  return { ok: false, msg: `خطا در شروع اسکن (HTTP ${resp.status}): ${errTxt.slice(0, 120)}` };
}

async function callGeminiRewrite(env, project, mode) {
  if (!env.GEMINI_API_KEY) return "کلید GEMINI_API_KEY در Worker تنظیم نشده است.";
  const isEn = project.language === "en";
  const instruction = isEn
    ? mode === "short"
      ? "Write a crisp, human 4-line freelance proposal in 100% pure English (strict LTR, zero Persian/Arabic characters, no clichés). Return only the proposal text."
      : "Write a fresh, natural, non-cliché freelance proposal (80-120 words) in 100% pure English (strict LTR, zero Persian/Arabic characters, '- ' bullets, specific hook, 2 steps, 1 smart question). Return only the proposal text."
    : mode === "short"
      ? "یک نسخه خیلی کوتاه، صمیمی، تیز و مستقیم (حداکثر ۴ خط، بدون کلیشه) به زبان فارسی بنویس. قانون اکید راست‌به‌چپ (RTL): هر خط حتماً با کلمه فارسی شروع شود، از «• » و علائم فارسی (، و ؟) استفاده کن و فقط متن نهایی را برگردان."
      : "یک پروپوزال کاملاً جدید، طبیعی و غیرکلیشه‌ای (۸۰ تا ۱۳۰ کلمه، شامل قلاب اختصاصی، ۲ گام اجرایی و ۱ سوال فنی) به زبان فارسی بنویس. قانون اکید راست‌به‌چپ (RTL): هر خط و بولت حتماً با کلمه فارسی شروع شود، هرگز خط را با انگلیسی یا «- » شروع نکن، از «• » و علائم فارسی (، و ؟) استفاده کن و فقط متن نهایی را برگردان.";

  const userInput =
    `Title: ${project.title}\n` +
    `Source: ${project.source_fa}\n` +
    `Budget: ${formatBudgetShort(project)}\n` +
    `Description: ${(project.description || "").slice(0, 1400)}`;

  for (const model of ["gemini-3.5-flash-lite", "gemini-4-hydrogen"]) {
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
  return "در لحظه خطایی در اتصال به Gemini رخ داد؛ چند ثانیه بعد دوباره بزن.";
}

async function handleStatus(env, chatId, messageId = null) {
  const report = await fetchLatestReport(env);
  const st = report.stats || {};
  const msg = [
    rtlLine("<b>📊 وضعیت آخرین اسکن ابری</b>"),
    "",
    rtlLine(`📅 تاریخ: ${ltrIso(report.report_date)} (${ltrIso(st.generated_at || "")})`),
    rtlLine(`🔎 کل آگهی یکتا: <b>${faDigits(st.total_fetched ?? 0)}</b>`),
    rtlLine(`✅ مناسب و آماده: <b>${faDigits(st.qualified_total ?? 0)}</b> (جدید: ${faDigits(st.new_qualified ?? 0)})`),
    rtlLine(`✨ تحلیل‌شده با AI: <b>${faDigits(st.ai_evaluated ?? 0)}</b>`),
  ].join("\n");
  return upsertMsg(env, chatId, messageId, msg, homeMenuKeyboard(env, chatId));
}

async function handleCommand(env, chatId, cmdText) {
  const cmd = cmdText.trim().split(/\s+/)[0].toLowerCase().replace(/@.*$/, "");
  if (cmd === "/top") return renderCard(env, chatId, null, "all", 0);
  if (cmd === "/iran") return renderCard(env, chatId, null, "iran", 0);
  if (cmd === "/global") return renderCard(env, chatId, null, "global", 0);
  if (cmd === "/ai") return renderCard(env, chatId, null, "ai", 0);
  if (cmd === "/status") return handleStatus(env, chatId, null);
  if (cmd === "/scan") {
    const res = await triggerGitHubScan(env, chatId, "all");
    return upsertMsg(env, chatId, null, rtlLine(esc(res.msg)), homeMenuKeyboard(env, chatId));
  }
  return showHome(env, chatId, null);
}

async function handleCallback(env, cb) {
  const chatId = String(cb.message?.chat?.id || "");
  const messageId = cb.message?.message_id || null;
  const data = String(cb.data || "");

  if (data === "noop") return answerCb(env, cb.id);
  if (data === "cmd:home") { await answerCb(env, cb.id); return showHome(env, chatId, messageId); }
  if (data === "cmd:status") { await answerCb(env, cb.id); return handleStatus(env, chatId, messageId); }
  if (data === "cmd:scan") {
    await answerCb(env, cb.id, "در حال بررسی...");
    const res = await triggerGitHubScan(env, chatId, "all");
    return upsertMsg(env, chatId, messageId, rtlLine(esc(res.msg)), homeMenuKeyboard(env, chatId));
  }

  // Backward compatibility for older buttons
  if (data === "cmd:top") { await answerCb(env, cb.id); return renderCard(env, chatId, messageId, "all", 0); }
  if (data === "cmd:iran") { await answerCb(env, cb.id); return renderCard(env, chatId, messageId, "iran", 0); }
  if (data === "cmd:global") { await answerCb(env, cb.id); return renderCard(env, chatId, messageId, "global", 0); }

  const parts = data.split(":");
  const action = parts[0];

  if (action === "p" && parts.length >= 2) {
    await answerCb(env, cb.id);
    return renderCard(env, chatId, messageId, parts[1], 0);
  }
  if (action === "c" && parts.length >= 3) {
    await answerCb(env, cb.id);
    return renderCard(env, chatId, messageId, parts[1], Number(parts[2]) || 0, "view");
  }
  if (action === "m" && parts.length >= 3) {
    await answerCb(env, cb.id, "نقشه اجرا...");
    return renderCard(env, chatId, messageId, parts[1], Number(parts[2]) || 0, "plan");
  }
  if ((action === "r" || action === "s") && parts.length >= 3) {
    const lastTs = userCooldowns.get(chatId) || 0;
    const waitMs = REWRITE_COOLDOWN_MS - (Date.now() - lastTs);
    if (waitMs > 0) {
      return answerCb(env, cb.id, `لطفاً ${Math.ceil(waitMs / 1000)} ثانیه صبر کن.`, true);
    }
    userCooldowns.set(chatId, Date.now());
    await answerCb(env, cb.id, "در حال نوشتن با Gemini...");
    return renderCard(env, chatId, messageId, parts[1], Number(parts[2]) || 0, action === "s" ? "short" : "regen");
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
          { command: "start", description: "منوی اصلی و داشبورد شیک" },
          { command: "iran", description: "مرور پروژه‌های ایران" },
          { command: "global", description: "مرور پروژه‌های جهانی (دلاری)" },
          { command: "ai", description: "پیشنهادهای ویژه AI" },
          { command: "top", description: "مرور همه آگهی‌ها" },
          { command: "status", description: "وضعیت آخرین اسکن" },
          { command: "scan", description: "اسکن فوری (مدیر)" },
        ],
      });
      return Response.json({ webhookUrl, hookRes, cmdRes });
    }
    if (request.method !== "POST") {
      return new Response("Freelance Scout Telegram Bot Worker OK (clean v3)", { status: 200 });
    }
    if (env.WEBHOOK_SECRET) {
      const headerSecret = request.headers.get("X-Telegram-Bot-Api-Secret-Token");
      if (headerSecret !== env.WEBHOOK_SECRET) return new Response("Unauthorized", { status: 401 });
    }
    const update = await request.json().catch(() => null);
    if (!update) return new Response("OK", { status: 200 });
    const senderChat = String(
      update.message?.chat?.id || update.callback_query?.message?.chat?.id || ""
    );
    if (!senderChat) return new Response("OK", { status: 200 });
    if (update.message?.text) ctx.waitUntil(handleCommand(env, senderChat, update.message.text));
    else if (update.callback_query) ctx.waitUntil(handleCallback(env, update.callback_query));
    return new Response("OK", { status: 200 });
  },
};
