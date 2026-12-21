from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .models import Project
from .reporter import format_budget


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def resolve_ai_provider(ai_cfg: dict[str, Any]) -> tuple[str, str, str] | None:
    """Return ``(provider, api_key, model)`` from environment variables, or None."""
    forced = (os.environ.get("AI_PROVIDER") or "").strip().lower()
    candidates = [
        ("gemini", os.environ.get("GEMINI_API_KEY", "").strip(), str(ai_cfg.get("gemini_model") or "gemini-3.5-flash-lite")),
        ("groq", os.environ.get("GROQ_API_KEY", "").strip(), str(ai_cfg.get("groq_model") or "llama-3.3-70b-versatile")),
        ("openrouter", os.environ.get("OPENROUTER_API_KEY", "").strip(), str(ai_cfg.get("openrouter_model") or "openrouter/free")),
    ]
    if forced:
        for name, key, model in candidates:
            if name == forced and key:
                return name, key, model
    for name, key, model in candidates:
        if key:
            return name, key, model
    return None


def build_agent_prompts(
    p: Project,
    profile: dict[str, Any],
    examples: list[dict[str, Any]],
) -> tuple[str, str]:
    """Build system and user prompts tailored to the ad's language using trained profile + few-shot examples."""
    lang = "en" if p.language == "en" else "fa"
    tone_rules = profile.get("tone_rules_en" if lang == "en" else "tone_rules_fa", [])
    strengths = "\n".join(f"- {s}" for s in profile.get("strengths", []))
    rejects = "\n".join(f"- {r}" for r in profile.get("reject_criteria", []))
    structure = "\n".join(f"{s}" for s in profile.get("proposal_structure", []))
    rules_txt = "\n".join(f"- {r}" for r in tone_rules)
    pricing = profile.get("pricing_guidance", {}).get("global_usd" if lang == "en" else "iran_irt", "")

    matched_ex = [ex for ex in examples if ex.get("language") == lang]
    cat_ex = [ex for ex in matched_ex if ex.get("category") == p.category]
    chosen_ex = (cat_ex + [e for e in matched_ex if e not in cat_ex])[:2]

    ex_blocks = []
    for i, ex in enumerate(chosen_ex, start=1):
        ex_blocks.append(
            f"مثال {i} ({ex.get('category', '')} — {ex.get('sample_title', '')}):\n"
            f"\"\"\"\n{ex.get('ideal_proposal', '')}\n\"\"\""
        )
    examples_txt = "\n\n".join(ex_blocks)

    system_prompt = (
        f"نقش تو: {profile.get('role', '')}\n\n"
        f"توانایی‌های قطعی ما:\n{strengths}\n\n"
        f"مواردی که باید رد شوند:\n{rejects}\n\n"
        f"ساختار پروپوزال برنده:\n{structure}\n\n"
        f"قوانین لحن ({'English' if lang == 'en' else 'فارسی'}):\n{rules_txt}\n\n"
        f"راهنمای قیمت‌گذاری:\n{pricing}\n\n"
        f"نمونه‌های طلایی سبک نوشتاری ما (از این لحن و کیفیت الهام بگیر، کپی نکن):\n{examples_txt}\n\n"
        "خروجی را فقط و فقط به‌صورت یک شیء JSON معتبر با این کلیدها برگردان (بدون هیچ متن اضافی):\n"
        "{\n"
        '  "can_deliver": "حتمی" | "با کمی تحقیق" | "رد شود",\n'
        '  "ai_score": 0 تا 100,\n'
        '  "suggested_price": "مثلاً 4 تا 6 میلیون تومان یا $250 - $400",\n'
        '  "estimated_time": "مثلاً 3 تا 5 روز کاری",\n'
        '  "win_angle": "یک جمله فارسی درباره بهترین زاویه متقاعدسازی برای بردن همین آگهی",\n'
        '  "execution_plan": ["گام ۱ کوتاه فارسی", "گام ۲ کوتاه فارسی", "گام ۳ کوتاه فارسی"],\n'
        f'  "proposal": "متن نهایی پروپوزال به زبان {"انگلیسی" if lang == "en" else "فارسی"} آماده ارسال"\n'
        "}"
    )

    user_prompt = (
        f"سایت: {p.source_fa} ({p.market} / {p.job_type})\n"
        f"عنوان: {p.title}\n"
        f"دسته اولیه: {p.category}\n"
        f"مهارت‌ها: {', '.join(p.skills[:10])}\n"
        f"بودجه: {format_budget(p)}\n"
        f"تعداد پیشنهاد: {p.bids_count if p.bids_count is not None else 'نامشخص'}\n"
        f"شرح کامل آگهی:\n{p.description[:2200]}"
    )
    return system_prompt, user_prompt


def parse_ai_json(raw_text: str) -> dict[str, Any]:
    """Parse JSON from LLM output even if wrapped in markdown code fences."""
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("خروجی JSON معتبر از مدل دریافت نشد.")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("خروجی JSON باید یک object باشد.")
    return data


def clean_bidi_proposal(text: str, lang: str = "fa") -> str:
    """Enforce clean RTL (Persian) or LTR (English) line directionality without garbled punctuation."""
    raw = str(text or "").replace("\r\n", "\n")
    out: list[str] = []
    for ln in raw.split("\n"):
        cleaned = re.sub(r"[\u200E\u200F\u202A-\u202E\u2066-\u2069]", "", ln).strip()
        if not cleaned:
            out.append("")
            continue
        if lang == "en":
            out.append(cleaned)
        else:
            cleaned = re.sub(r"^[-*]\s+", "• ", cleaned)
            cleaned = re.sub(r",\s*(?=[\u0600-\u06FF])", "، ", cleaned)
            out.append(cleaned)
    return "\n".join(out).strip()


def apply_ai_evaluation(
    p: Project,
    parsed: dict[str, Any],
    provider_label: str,
    min_score: int = 55,
) -> Project:
    """Apply parsed AI evaluation onto ``Project``, blend score, and handle rejections."""
    can_deliver = str(parsed.get("can_deliver") or "").strip()
    if can_deliver not in ("حتمی", "با کمی تحقیق", "رد شود"):
        can_deliver = "با کمی تحقیق"

    try:
        ai_score = int(round(float(parsed.get("ai_score", p.score))))
    except (TypeError, ValueError):
        ai_score = p.score
    ai_score = max(0, min(100, ai_score))

    p.ai_evaluated = True
    p.ai_provider = provider_label
    p.ai_can_deliver = can_deliver
    p.ai_suggested_price = str(parsed.get("suggested_price") or "").strip()
    p.ai_estimated_time = str(parsed.get("estimated_time") or "").strip()
    p.ai_win_angle = str(parsed.get("win_angle") or "").strip()

    plan_raw = parsed.get("execution_plan")
    if isinstance(plan_raw, list):
        p.ai_execution_plan = [str(x).strip() for x in plan_raw if str(x).strip()][:5]
    else:
        p.ai_execution_plan = []

    proposal = str(parsed.get("proposal") or "").strip()
    if proposal:
        p.proposal_draft = clean_bidi_proposal(proposal, "en" if p.language == "en" else "fa")

    if can_deliver == "رد شود":
        p.score = min(p.score, ai_score, 30)
        p.confidence = "حذف‌شده"
        p.excluded_reason = f"رد شده توسط ایجنت AI ({p.ai_win_angle or 'نامناسب برای انجام قطعی'})"
        return p

    blended = int(round(0.7 * ai_score + 0.3 * p.score))
    p.score = max(0, min(100, blended))
    if p.score >= 80:
        p.confidence = "حتمی (عالی)"
    elif p.score >= 65:
        p.confidence = "بالا"
    elif p.score >= min_score:
        p.confidence = "متوسط"
    else:
        p.confidence = "پایین"
    return p


def _extract_interactions_text(data: dict[str, Any]) -> str:
    """Extract reply text from a Gemini Interactions API REST response."""
    parts: list[str] = []
    for step in data.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for item in step.get("content") or []:
            if isinstance(item, dict) and item.get("type") == "text" and item.get("text"):
                parts.append(str(item["text"]))
    if parts:
        return "".join(parts)

    fallback_parts: list[str] = []
    for item in data.get("outputs") or []:
        if isinstance(item, dict) and item.get("text"):
            fallback_parts.append(str(item["text"]))
    return "".join(fallback_parts)


def _call_gemini(api_key: str, model: str, system_prompt: str, user_prompt: str) -> tuple[str, str]:
    # Deduplicated fallback chain: primary -> gemini-3.5-flash-lite -> gemini-4-hydrogen
    # Retry primary once on transient errors before moving down the chain.
    ordered_models: list[str] = []
    for candidate in (model, "gemini-3.5-flash-lite", "gemini-4-hydrogen"):
        if candidate and candidate not in ordered_models:
            ordered_models.append(candidate)

    attempts: list[str] = [ordered_models[0]] + ordered_models
    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    last_err: Exception | None = None
    for idx, m in enumerate(attempts):
        payload = json.dumps(
            {
                "model": m,
                "system_instruction": system_prompt,
                "input": user_prompt,
                "store": False,
                "response_format": {
                    "type": "text",
                    "mime_type": "application/json",
                },
            },
            ensure_ascii=False,
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "x-goog-api-key": api_key,
                "Connection": "close",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                text = _extract_interactions_text(data)
                if not text:
                    raise ValueError(f"Gemini پاسخ خالی داد ({m}).")
                return text, m
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code in (404, 429, 500, 502, 503, 504) and idx < len(attempts) - 1:
                time.sleep(1.0)
                continue
            body = exc.read().decode("utf-8", errors="replace")[:240]
            raise RuntimeError(f"Gemini HTTP {exc.code}: {body}") from exc
        except (urllib.error.URLError, TimeoutError, ConnectionResetError, OSError) as exc:
            last_err = exc
            if idx < len(attempts) - 1:
                time.sleep(1.0)
                continue
            raise
        except Exception as exc:
            last_err = exc
            if idx < len(attempts) - 1:
                time.sleep(1.0)
                continue
            raise
    assert last_err is not None
    raise last_err


def _call_openai_compat(
    endpoint: str, api_key: str, model: str, system_prompt: str, user_prompt: str, json_mode: bool = True
) -> str:
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.45,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=35) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
        return data["choices"][0]["message"]["content"]


def evaluate_top_projects(
    projects: list[Project],
    base_dir: Path,
    ai_cfg: dict[str, Any],
    min_score: int = 55,
    top_n_override: int | None = None,
) -> tuple[int, str, list[str]]:
    """Run the trained AI Evaluator & Proposal Agent on top qualified projects.

    Returns ``(evaluated_count, provider_name_or_reason, errors)``.
    """
    if not ai_cfg.get("enabled", True):
        return 0, "disabled", []

    resolved = resolve_ai_provider(ai_cfg)
    if not resolved:
        return 0, "no_api_key", []

    provider, api_key, model = resolved
    profile = _load_json(base_dir / "agent_profile.json", {})
    examples = _load_json(base_dir / "agent_examples.json", [])
    top_n = top_n_override if top_n_override is not None else int(ai_cfg.get("top_n", 10))
    delay_s = float(ai_cfg.get("delay_seconds", 2.0))

    candidates = [p for p in projects if not p.excluded_reason and p.score >= min_score]
    # Prioritize brand-new opportunities first, then highest heuristic score
    candidates.sort(key=lambda x: (0 if x.is_new else 1, -x.score))
    targets = candidates[:top_n]

    evaluated = 0
    errors: list[str] = []
    for idx, p in enumerate(targets):
        sys_p, usr_p = build_agent_prompts(p, profile, examples)
        try:
            used_model = model
            if provider == "gemini":
                raw, used_model = _call_gemini(api_key, model, sys_p, usr_p)
            elif provider == "groq":
                raw = _call_openai_compat(
                    "https://api.groq.com/openai/v1/chat/completions",
                    api_key, model, sys_p, usr_p, json_mode=True,
                )
            else:
                raw = _call_openai_compat(
                    "https://openrouter.ai/api/v1/chat/completions",
                    api_key, model, sys_p, usr_p, json_mode=False,
                )
            parsed = parse_ai_json(raw)
            apply_ai_evaluation(p, parsed, f"{provider}:{used_model}", min_score=min_score)
            evaluated += 1
        except Exception as exc:
            errors.append(f"AI ({p.uid}): {exc}")
        if idx < len(targets) - 1 and delay_s > 0:
            time.sleep(delay_s)

    return evaluated, f"{provider}:{model}", errors


def draft_employer_reply(
    reply: Any,
    base_dir: Path,
    ai_cfg: dict[str, Any],
) -> None:
    """Summarize an employer reply in Persian and draft a concise, ready-to-send response."""
    resolved = resolve_ai_provider(ai_cfg)
    if not resolved:
        reply.summary_fa = reply.body[:220]
        reply.urgency = "فوری" if any(k in reply.subject.lower() for k in ("واگذار", "award", "offer", "تایید", "مصاحبه", "interview")) else "عادی"
        reply.suggested_reply = (
            "سلام وقت بخیر، ممنون از پیامتان. با کمال میل جزئیات بیشتر را بررسی می‌کنم و بلافاصله پاسخ دقیق می‌دهم."
            if reply.language == "fa"
            else "Hi, thanks for getting back to me! I'd be happy to review the details and confirm next steps right away."
        )
        return

    provider, api_key, model = resolved
    lang_label = "انگلیسی" if reply.language == "en" else "فارسی"
    sys_p = (
        "تو دستیار حرفه‌ای یک فریلنسر هستی. یک ایمیل/پیام جدید از کارفرما دریافت شده.\n"
        "خروجی را فقط به‌صورت JSON معتبر برگردان:\n"
        "{\n"
        '  "summary_fa": "خلاصه خیلی کوتاه و شفاف به فارسی (حداکثر ۲ جمله)",\n'
        '  "urgency": "فوری" | "عادی",\n'
        f'  "suggested_reply": "یک پاسخ مودبانه، حرفه‌ای، کوتاه و طبیعی به زبان {lang_label} آماده کپی و ارسال"\n'
        "}"
    )
    usr_p = (
        f"پلتفرم: {reply.platform}\n"
        f"فرستنده: {reply.sender}\n"
        f"موضوع: {reply.subject}\n"
        f"متن پیام:\n{reply.body[:1800]}"
    )
    try:
        if provider == "gemini":
            raw, _ = _call_gemini(api_key, model, sys_p, usr_p)
        elif provider == "groq":
            raw = _call_openai_compat(
                "https://api.groq.com/openai/v1/chat/completions",
                api_key, model, sys_p, usr_p, json_mode=True,
            )
        else:
            raw = _call_openai_compat(
                "https://openrouter.ai/api/v1/chat/completions",
                api_key, model, sys_p, usr_p, json_mode=False,
            )
        parsed = parse_ai_json(raw)
        reply.summary_fa = str(parsed.get("summary_fa") or reply.body[:220]).strip()
        urg = str(parsed.get("urgency") or "عادی").strip()
        reply.urgency = "فوری" if urg == "فوری" else "عادی"
        reply.suggested_reply = clean_bidi_proposal(
            str(parsed.get("suggested_reply") or "").strip(),
            "en" if reply.language == "en" else "fa",
        )
    except Exception:
        reply.summary_fa = reply.body[:220]
        reply.urgency = "عادی"
