/**
 * 2-Way Interactive Telegram Bot Webhook (Free Cloudflare Worker — zero dependencies)
 *
 * Required Secrets / Vars in Cloudflare Worker Settings:
 *   TELEGRAM_BOT_TOKEN  - BotFather token
 *   TELEGRAM_CHAT_ID    - Your numeric chat ID (only this user can control the bot)
 *   GEMINI_API_KEY      - Google AI Studio key for live proposal rewrites
 *   GITHUB_TOKEN        - Fine-grained PAT with Actions:write + Contents:read on the repo
 *   GITHUB_REPO         - e.g. "batmankhofash666-ui/freelance-scout"
 *   WEBHOOK_SECRET      - Random string used to verify Telegram webhook calls
 */

const DEFAULT_REPO = "batmankhofash666-ui/freelance-scout";
const WORKFLOW_FILE = "daily-scout.yml";

const esc = (s) =>
  String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

function dashboardUrl(env) {
  const repo = env.GITHUB_REPO || DEFAULT_REPO;
  const [owner, name] = repo.split("/");
  return `https://${owner}.github.io/${name}/`;
}

async function tgCall(env, method, payload) {
  const resp = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return resp.json().catch(() => ({ ok: false }));
}

async function sendMsg(env, chatId, text, replyMarkup = null) {
  const body = {
    chat_id: chatId,
    text,
    parse_mode: "HTML",
    disable_web_page_preview: true,
  };
  if (replyMarkup) body.reply_markup = replyMarkup;
  return tgCall(env, "sendMessage", body);
}

async function answerCb(env, callbackQueryId, text = "") {
  return tgCall(env, "answerCallbackQuery", {
    callback_query_id: callbackQueryId,
    text: text.slice(0, 190),
    show_alert: false,
  });
}

async function fetchLatestReport(env) {
  const repo = env.GITHUB_REPO || DEFAULT_REPO;
  const url = `https://raw.githubusercontent.com/${repo}/main/reports/latest.json?t=${Date.now()}`;
  const resp = await fetch(url, { cf: { cacheTtl: 0 } });
  if (!resp.ok) throw new Error(`HTTP ${resp.status} reading latest.json`);
  return resp.json();
}

function formatBudgetShort(p) {
  if (p.currency === "USD") {
    if (p.budget_min && p.budget_max && p.budget_min !== p.budget_max) return `$${p.budget_min} - $${p.budget_max}`;
    if (p.budget_max) return `تا $${p.budget_max}`;
    return "توافقی (USD)";
  }
  if (p.currency === "USD_YEAR") {
    return p.budget_max ? `تا $${p.budget_max}/سال` : "ذکر نشده";
  }
  if (p.currency === "TEXT") return p.budget_raw || "توافقی";
  if (p.budget_min && p.budget_max && p.budget_min !== p.budget_max) {
    return `${Number(p.budget_min).toLocaleString("en-US")} تا ${Number(p.budget_max).toLocaleString("en-US")} تومان`;
  }
  if (p.budget_max) return `تا ${Number(p.budget_max).toLocaleString("en-US")} تومان`;
  return "توافقی";
}

async function sha1Hex(str) {
  const buf = await crypto.subtle.digest("SHA-1", new TextEncoder().encode(str));
  return Array.from(new Uint8Array(buf))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

async function findProjectByUid(projects, uid) {
  for (const p of projects || []) {
    if (p.uid === uid || String(p.uid).startsWith(uid)) return p;
    if (uid.startsWith("h_")) {
      const h = (await sha1Hex(String(p.uid))).slice(0, 16);
      if (`h_${h}` === uid) return p;
    }
  }
  return null;
}

function projectButtons(p) {
  const uid = String(p.uid || "");
  const safeUid = uid.length <= 54 ? uid : uid.slice(0, 54);
  return {
    inline_keyboard: [
      [{ text: "🔗 مشاهده و ارسال پیشنهاد", url: p.url }],
      [
        { text: "🔄 پروپوزال جدید", callback_data: `regen:${safeUid}` },
        { text: "✂️ کوتاه‌ترش کن", callback_data: `short:${safeUid}` },
      ],
      [{ text: "🗺️ نقشه اجرا و جزئیات", callback_data: `plan:${safeUid}` }],
    ],
  };
}

function mainMenuButtons(env) {
  return {
    inline_keyboard: [
      [
        { text: "🔍 اسکن فوری", callback_data: "cmd:scan" },
        { text: "🌐 داشبورد آنلاین", url: dashboardUrl(env) },
      ],
      [
        { text: "🇮🇷 ایران", callback_data: "cmd:iran" },
        { text: "🌍 جهانی", callback_data: "cmd:global" },
        { text: "⭐ برترین‌ها", callback_data: "cmd:top" },
      ],
      [{ text: "📊 وضعیت آخرین اسکن", callback_data: "cmd:status" }],
    ],
  };
}

async function triggerGitHubScan(env, market = "all") {
  if (!env.GITHUB_TOKEN) {
    return { ok: false, msg: "GITHUB_TOKEN در Cloudflare Worker تنظیم نشده است." };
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
      body: JSON.stringify({
        ref: "main",
        inputs: { pages: "1", market },
      }),
    }
  );
  if (resp.status === 204) {
    return { ok: true, msg: "✅ اسکن ابری روی GitHub Actions شروع شد! حدود ۱ تا ۲ دقیقه دیگر فرصت‌های جدید برایت ارسال می‌شوند." };
  }
  const errTxt = await resp.text();
  return { ok: false, msg: `خطا در شروع اسکن (HTTP ${resp.status}): ${errTxt.slice(0, 150)}` };
}

async function callGeminiRewrite(env, project, mode) {
  if (!env.GEMINI_API_KEY) {
    return "GEMINI_API_KEY در Cloudflare Worker تنظیم نشده است.";
  }
  const lang = project.language === "en" ? "English" : "فارسی";
  const instruction =
    mode === "short"
      ? `یک نسخه خیلی کوتاه، صمیمی، تیز و مستقیم (حداکثر ۴ خط، بدون کلیشه) از پروپوزال برای این پروژه به زبان ${lang} بنویس. فقط متن نهایی پروپوزال را برگردان.`
      : `یک پروپوزال کاملاً جدید با زاویه دید متفاوت، طبیعی، غیرکلیشه‌ای و متقاعدکننده (۸۰ تا ۱۳۰ کلمه، شامل قلاب اختصاصی، ۲ گام اجرایی و ۱ سوال فنی) به زبان ${lang} بنویس. فقط متن نهایی پروپوزال را برگردان.`;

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
        headers: {
          "Content-Type": "application/json",
          "x-goog-api-key": env.GEMINI_API_KEY,
        },
        body: JSON.stringify({
          model,
          system_instruction: instruction,
          input: userInput,
          store: false,
        }),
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
  return "در لحظه خطایی در اتصال به Gemini رخ داد؛ لطفاً دوباره امتحان کنید.";
}

async function showTopList(env, chatId, market = "all") {
  const report = await fetchLatestReport(env);
  let items = report.projects || [];
  if (market === "iran") items = items.filter((p) => p.market === "iran");
  if (market === "global") items = items.filter((p) => p.market === "global");
  const top = items.slice(0, 5);
  if (!top.length) {
    return sendMsg(env, chatId, "موردی در این فیلتر پیدا نشد.", mainMenuButtons(env));
  }
  const label = market === "iran" ? "ایران" : market === "global" ? "جهانی" : "برترین‌ها";
  const lines = [`<b>${label} — آخرین گزارش (${esc(report.report_date)})</b>\n`];
  top.forEach((p, i) => {
    lines.push(
      `${i + 1}. <b>[${p.score}]</b> <a href="${esc(p.url)}">${esc(p.title)}</a>\n` +
        `   ${esc(p.source_fa)} | ${esc(formatBudgetShort(p))}`
    );
  });
  await sendMsg(env, chatId, lines.join("\n"), mainMenuButtons(env));
  // Send interactive card for #1 so the user can tap regen/short/plan immediately
  const first = top[0];
  const card =
    `<b>#1 — ${esc(first.title)}</b>\n` +
    `⭐ امتیاز: ${first.score}/100 | ${esc(first.source_fa)}\n` +
    `💵 بودجه: ${esc(formatBudgetShort(first))}\n` +
    (first.proposal_draft ? `\n<pre>${esc(first.proposal_draft.slice(0, 1200))}</pre>` : "");
  return sendMsg(env, chatId, card, projectButtons(first));
}

async function handleCommand(env, chatId, cmdText) {
  const cmd = cmdText.trim().split(/\s+/)[0].toLowerCase().replace(/@.*$/, "");
  if (cmd === "/start" || cmd === "/help") {
    const msg =
      "<b>ربات تعاملی رادار فریلنسری ۲۴/۷ 🚀</b>\n\n" +
      "از دکمه‌های پایین یا دستورات زیر استفاده کن:\n" +
      "• /scan — اجرای فوری اسکن روی همه سایت‌ها و کانال‌ها\n" +
      "• /top — نمایش برترین فرصت‌های آخرین گزارش\n" +
      "• /iran — فقط پروژه‌های ایرانی\n" +
      "• /global — فقط پروژه‌های جهانی (دلاری)\n" +
      "• /status — آمار آخرین اجرای ابری\n\n" +
      "روی هر کارت پروژه هم دکمه‌های <b>پروپوزال جدید</b>، <b>کوتاه‌ترش کن</b> و <b>نقشه اجرا</b> فعال هستند.";
    return sendMsg(env, chatId, msg, mainMenuButtons(env));
  }
  if (cmd === "/scan") {
    const res = await triggerGitHubScan(env, "all");
    return sendMsg(env, chatId, esc(res.msg), mainMenuButtons(env));
  }
  if (cmd === "/top") return showTopList(env, chatId, "all");
  if (cmd === "/iran") return showTopList(env, chatId, "iran");
  if (cmd === "/global") return showTopList(env, chatId, "global");
  if (cmd === "/status") {
    const report = await fetchLatestReport(env);
    const st = report.stats || {};
    const msg =
      `<b>وضعیت آخرین اجرای ابری</b>\n` +
      `📅 تاریخ: ${esc(report.report_date)} (${esc(st.generated_at)})\n` +
      `🔎 کل آگهی یکتا: <b>${st.total_fetched ?? 0}</b>\n` +
      `✅ واجد شرایط: <b>${st.qualified_total ?? 0}</b> (جدید: ${st.new_qualified ?? 0})\n` +
      `🤖 ایجنت AI: ${esc(st.ai_status || "—")}`;
    return sendMsg(env, chatId, msg, mainMenuButtons(env));
  }
  return sendMsg(env, chatId, "دستور را متوجه نشدم. از دکمه‌های زیر استفاده کن:", mainMenuButtons(env));
}

async function handleCallback(env, cb) {
  const chatId = String(cb.message?.chat?.id || "");
  const data = String(cb.data || "");

  if (data === "cmd:scan") {
    await answerCb(env, cb.id, "در حال شروع اسکن ابری...");
    const res = await triggerGitHubScan(env, "all");
    return sendMsg(env, chatId, esc(res.msg), mainMenuButtons(env));
  }
  if (data === "cmd:top") {
    await answerCb(env, cb.id, "در حال دریافت لیست...");
    return showTopList(env, chatId, "all");
  }
  if (data === "cmd:iran") {
    await answerCb(env, cb.id, "فیلتر ایران...");
    return showTopList(env, chatId, "iran");
  }
  if (data === "cmd:global") {
    await answerCb(env, cb.id, "فیلتر جهانی...");
    return showTopList(env, chatId, "global");
  }
  if (data === "cmd:status") {
    await answerCb(env, cb.id, "دریافت وضعیت...");
    return handleCommand(env, chatId, "/status");
  }

  const sep = data.indexOf(":");
  if (sep === -1) return answerCb(env, cb.id);
  const action = data.slice(0, sep);
  const uid = data.slice(sep + 1);

  await answerCb(env, cb.id, action === "plan" ? "در حال نمایش نقشه اجرا..." : "در حال نوشتن با Gemini...");
  const report = await fetchLatestReport(env);
  const project = await findProjectByUid(report.projects || [], uid);
  if (!project) {
    return sendMsg(env, chatId, "این پروژه در آخرین گزارش موجود نیست (احتمالاً گزارش به‌روزرسانی شده). از /top لیست جدید را ببین.");
  }

  if (action === "plan") {
    const steps = (project.ai_execution_plan || []).map((s, i) => `${i + 1}. ${esc(s)}`).join("\n");
    const msg =
      `<b>🗺️ نقشه اجرا و جزئیات — ${esc(project.title)}</b>\n` +
      `💰 قیمت پیشنهادی AI: <b>${esc(project.ai_suggested_price || "—")}</b>\n` +
      `⏱️ زمان تخمینی: <b>${esc(project.ai_estimated_time || "—")}</b>\n` +
      (project.ai_win_angle ? `🎯 نکته طلایی: ${esc(project.ai_win_angle)}\n` : "") +
      (steps ? `\n<b>مراحل اجرا:</b>\n${steps}\n` : "") +
      `\n<b>شرح آگهی:</b>\n${esc((project.description || "").slice(0, 900))}`;
    return sendMsg(env, chatId, msg, projectButtons(project));
  }

  if (action === "regen" || action === "short") {
    const rewritten = await callGeminiRewrite(env, project, action);
    const label = action === "short" ? "✂️ نسخه کوتاه و تیز" : "🔄 پروپوزال جدید (زاویه متفاوت)";
    const msg =
      `<b>${label} — ${esc(project.title.slice(0, 60))}</b>\n\n` +
      `<pre>${esc(rewritten.slice(0, 3200))}</pre>`;
    return sendMsg(env, chatId, msg, projectButtons(project));
  }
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
          { command: "scan", description: "اجرای فوری اسکن همه سایت‌ها و کانال‌ها" },
          { command: "top", description: "نمایش برترین فرصت‌ها" },
          { command: "iran", description: "فقط پروژه‌های ایرانی" },
          { command: "global", description: "فقط پروژه‌های جهانی (دلاری)" },
          { command: "status", description: "آمار آخرین اجرای ابری" },
        ],
      });
      return Response.json({ webhookUrl, hookRes, cmdRes });
    }

    if (request.method !== "POST") {
      return new Response("Freelance Scout Telegram Bot Worker OK", { status: 200 });
    }

    if (env.WEBHOOK_SECRET) {
      const headerSecret = request.headers.get("X-Telegram-Bot-Api-Secret-Token");
      if (headerSecret !== env.WEBHOOK_SECRET) {
        return new Response("Unauthorized", { status: 401 });
      }
    }

    const update = await request.json().catch(() => null);
    if (!update) return new Response("OK", { status: 200 });

    const allowedChat = String(env.TELEGRAM_CHAT_ID || "").trim();
    const senderChat = String(
      update.message?.chat?.id || update.callback_query?.message?.chat?.id || ""
    );
    if (allowedChat && senderChat !== allowedChat) {
      return new Response("OK", { status: 200 });
    }

    if (update.message?.text) {
      ctx.waitUntil(handleCommand(env, senderChat, update.message.text));
    } else if (update.callback_query) {
      ctx.waitUntil(handleCallback(env, update.callback_query));
    }
    return new Response("OK", { status: 200 });
  },
};
