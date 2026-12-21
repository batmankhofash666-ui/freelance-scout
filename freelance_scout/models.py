from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Project:
    uid: str
    source: str
    source_fa: str
    source_id: str
    title: str
    description: str
    url: str
    market: str = "iran"          # "iran" | "global"
    job_type: str = "freelance"   # "freelance" | "remote"
    language: str = "fa"          # "fa" | "en"
    currency: str = "IRT"         # "IRT" | "USD" | "USD_YEAR" | "TEXT"
    budget_min: int | None = None
    budget_max: int | None = None
    budget_raw: str = ""
    bids_count: int | None = None
    skills: list[str] = field(default_factory=list)
    posted_text: str = ""
    is_onsite: bool = False
    is_urgent: bool = False
    employer_rate: float | None = None
    is_new: bool = True
    score: int = 0
    confidence: str = "پایین"
    category: str = ""
    matched_skills: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    red_flags: list[str] = field(default_factory=list)
    excluded_reason: str = ""
    proposal_draft: str = ""
    # Trained AI Evaluator & Proposal Writer outputs
    ai_evaluated: bool = False
    ai_provider: str = ""
    ai_can_deliver: str = ""      # "حتمی" | "با کمی تحقیق" | "رد شود"
    ai_suggested_price: str = ""
    ai_estimated_time: str = ""
    ai_win_angle: str = ""
    ai_execution_plan: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
