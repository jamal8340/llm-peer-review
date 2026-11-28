import json
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from config import settings
from peer_review.agents.reviewer import ReviewerAgent
from peer_review.llm_client import LLMClient, LLMUsage, sum_llm_usage
from peer_review.models import DecisionStrategy, Review, ReviewCase, ReviewerProfile
from peer_review.strategies.editorial import (
    EditorialOutcome,
    ExtendedDecisionStrategy,
    StrategyDecision,
    adaptive_editorial,
    expertise_weighted,
    majority_based,
    reviewer_discussion,
)

CASES_DIR = Path(__file__).resolve().parent.parent / "data" / "cases"
RUNS_DIR = Path(__file__).resolve().parent.parent / "data" / "runs"
_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


class StrategyResult(BaseModel):
    strategy: str
    recommendation: EditorialOutcome
    correct: bool
    score: float = Field(ge=0.0, le=1.0)
    justification: str
    duration_ms: float = 0.0
    usage: LLMUsage | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


try:
    from peer_review.models import ExperimentRun  # type: ignore[attr-defined]
except ImportError:
    class ExperimentRun(BaseModel):
        run_id: str
        case_id: str
        paper_id: str
        review_source: Literal["fixture", "llm"]
        status: Literal["completed", "failed"]
        expected_decision: str
        reviewers: list[ReviewerProfile] = Field(default_factory=list)
        reviews: list[Review] = Field(default_factory=list)
        results: list[StrategyResult] = Field(default_factory=list)
        total_duration_ms: float = 0.0
        total_usage: LLMUsage = Field(default_factory=lambda: LLMUsage(model=settings.groq_model))
        created_at: str
        error: str | None = None


try:
    from peer_review.storage import save_run, load_run  # type: ignore[import-not-found]
except ImportError:
    def save_run(run: ExperimentRun) -> Path:
        if not _SAFE_ID_RE.match(run.run_id):
            raise ValueError(f"Invalid run_id: {run.run_id}")
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        path = RUNS_DIR / f"{run.run_id}.json"
        path.write_text(
            json.dumps(run.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return path

    def load_run(run_id: str) -> ExperimentRun | None:
        if not _SAFE_ID_RE.match(run_id):
            raise ValueError(f"Invalid run_id: {run_id}")
        path = RUNS_DIR / f"{run_id}.json"
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return ExperimentRun.model_validate(data)


def _validate_case_id(case_id: str) -> Path:
    if not _SAFE_ID_RE.match(case_id):
        raise ValueError(f"Invalid case_id: {case_id}")
    path = CASES_DIR / f"{case_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"Case '{case_id}' not found")
    return path


def load_case(case_id: str) -> ReviewCase:
    path = _validate_case_id(case_id)
    data = json.loads(path.read_text(encoding="utf-8"))
    return ReviewCase.model_validate(data)


def list_cases() -> list[dict[str, Any]]:
    if not CASES_DIR.is_dir():
        return []
    cases: list[dict[str, Any]] = []
    for path in sorted(CASES_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        case = ReviewCase.model_validate(data)
        cases.append({
            "case_id": path.stem,
            "paper_id": case.paper.id,
            "title": case.paper.title,
            "expected_decision": case.expected_decision.value,
            "reviewers_count": len(case.reviewers),
        })
    return cases


def _normalize_strategies(
    strategies: list[DecisionStrategy | ExtendedDecisionStrategy | str] | None,
) -> list[ExtendedDecisionStrategy]:
    if not strategies:
        return [
            ExtendedDecisionStrategy.MAJORITY,
            ExtendedDecisionStrategy.EXPERTISE_WEIGHTED,
            ExtendedDecisionStrategy.REVIEWER_DISCUSSION,
            ExtendedDecisionStrategy.ADAPTIVE_EDITORIAL,
        ]
    normalized: list[ExtendedDecisionStrategy] = []
    for item in strategies:
        raw = item.value if isinstance(item, EnumPlaceholder) else str(item)
        try:
            strat = ExtendedDecisionStrategy(raw)
        except ValueError as exc:
            raise ValueError(f"Unknown strategy: {raw}") from exc
        if strat not in normalized:
            normalized.append(strat)
    return normalized


# Helper for enum extraction without circular imports
from enum import Enum as EnumPlaceholder  # noqa: E402


def _run_strategy(
    strategy: ExtendedDecisionStrategy,
    case: ReviewCase,
    llm_client: LLMClient | None,
) -> StrategyDecision:
    if strategy == ExtendedDecisionStrategy.MAJORITY:
        return majority_based(case)
    if strategy == ExtendedDecisionStrategy.EXPERTISE_WEIGHTED:
        return expertise_weighted(case)
    if strategy == ExtendedDecisionStrategy.REVIEWER_DISCUSSION:
        return reviewer_discussion(case, llm_client=llm_client)
    if strategy == ExtendedDecisionStrategy.ADAPTIVE_EDITORIAL:
        return adaptive_editorial(case, llm_client=llm_client)
    raise ValueError(f"Unsupported strategy: {strategy}")


def run_e2_experiment(
    case_id: str,
    review_source: Literal["fixture", "llm"] = "fixture",
    strategies: list[DecisionStrategy | ExtendedDecisionStrategy | str] | None = None,
) -> ExperimentRun:
    """Load case, freeze 3 reviews (fixture or LLM), run selected R1-R4 strategies, evaluate and save."""
    if review_source not in ("fixture", "llm"):
        raise ValueError(f"Invalid review_source: {review_source}")

    selected_strategies = _normalize_strategies(strategies)
    original_case = load_case(case_id)

    run_id = f"run_{uuid.uuid4().hex[:12]}"
    created_at = datetime.now(timezone.utc).isoformat()
    start_time = time.perf_counter()

    frozen_reviews: list[Review] = []
    review_usages: list[LLMUsage] = []
    strategy_results: list[StrategyResult] = []
    strategy_usages: list[LLMUsage] = []

    try:
        needs_llm_for_strategies = any(
            s in (
                ExtendedDecisionStrategy.REVIEWER_DISCUSSION,
                ExtendedDecisionStrategy.ADAPTIVE_EDITORIAL,
            )
            for s in selected_strategies
        )
        llm_client: LLMClient | None = None
        if review_source == "llm" or needs_llm_for_strategies:
            # Lazily instantiate only if needed; note R4 unanimous may not call it,
            # so for R4-only fixture runs we instantiate inside adaptive_editorial if disagreement.
            if review_source == "llm" or ExtendedDecisionStrategy.REVIEWER_DISCUSSION in selected_strategies:
                llm_client = LLMClient()

        if review_source == "fixture":
            frozen_reviews = list(original_case.reviews)
        else:
            assert llm_client is not None
            for profile in original_case.reviewers:
                agent = ReviewerAgent(profile=profile, llm_client=llm_client)
                review, usage = agent.review_with_usage(original_case.paper)
                frozen_reviews.append(review)
                review_usages.append(usage)

        frozen_case = ReviewCase(
            paper=original_case.paper,
            reviewers=original_case.reviewers,
            reviews=frozen_reviews,
            expected_decision=original_case.expected_decision,
        )

        for strategy in selected_strategies:
            decision = _run_strategy(strategy, frozen_case, llm_client=llm_client)
            if decision.usage is not None:
                strategy_usages.append(decision.usage)
            strategy_results.append(
                StrategyResult(
                    strategy=decision.strategy,
                    recommendation=decision.recommendation,
                    correct=(
                        decision.recommendation.value
                        == frozen_case.expected_decision.value
                    ),
                    score=decision.score,
                    justification=decision.justification,
                    duration_ms=decision.duration_ms,
                    usage=decision.usage,
                    metadata=decision.metadata,
                )
            )

        total_duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        total_usage = sum_llm_usage(review_usages + strategy_usages)

        run = ExperimentRun(
            run_id=run_id,
            case_id=case_id,
            paper_id=frozen_case.paper.id,
            review_source=review_source,
            status="completed",
            expected_decision=frozen_case.expected_decision.value,
            reviewers=frozen_case.reviewers,
            reviews=frozen_reviews,
            results=strategy_results,
            total_duration_ms=total_duration_ms,
            total_usage=total_usage,
            created_at=created_at,
        )
        save_run(run)
        return run

    except Exception as exc:
        total_duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        total_usage = sum_llm_usage(review_usages + strategy_usages)
        failed_run = ExperimentRun(
            run_id=run_id,
            case_id=case_id,
            paper_id=original_case.paper.id,
            review_source=review_source,
            status="failed",
            expected_decision=original_case.expected_decision.value,
            reviewers=original_case.reviewers,
            reviews=frozen_reviews,
            results=strategy_results,
            total_duration_ms=total_duration_ms,
            total_usage=total_usage,
            created_at=created_at,
            error=str(exc),
        )
        save_run(failed_run)
        raise
