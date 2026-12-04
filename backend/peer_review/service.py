import time
import uuid
from datetime import datetime, timezone
from typing import Literal

from peer_review.agents.reviewer import ReviewerAgent
from peer_review.llm_client import LLMClient, sum_llm_usage
from peer_review.models import (
    DecisionStrategy,
    EditorialDecision,
    ExperimentRun,
    LLMUsage,
    Review,
    ReviewCase,
    StrategyResult,
)
from peer_review.storage import load_case, save_run
from peer_review.strategies.editorial import (
    adaptive_editorial,
    expertise_weighted,
    majority_based,
    reviewer_discussion,
)


def _normalize_strategies(
    strategies: list[DecisionStrategy | str] | None,
) -> list[DecisionStrategy]:
    if not strategies:
        return [
            DecisionStrategy.MAJORITY,
            DecisionStrategy.EXPERTISE_WEIGHTED,
            DecisionStrategy.REVIEWER_DISCUSSION,
            DecisionStrategy.ADAPTIVE_EDITORIAL,
        ]
    normalized: list[DecisionStrategy] = []
    for item in strategies:
        strat = item if isinstance(item, DecisionStrategy) else DecisionStrategy(str(item))
        if strat not in normalized:
            normalized.append(strat)
    return normalized


def _run_strategy(
    strategy: DecisionStrategy,
    case: ReviewCase,
    llm_client: LLMClient | None,
) -> EditorialDecision:
    if strategy == DecisionStrategy.MAJORITY:
        return majority_based(case)
    if strategy == DecisionStrategy.EXPERTISE_WEIGHTED:
        return expertise_weighted(case)
    if strategy == DecisionStrategy.REVIEWER_DISCUSSION:
        return reviewer_discussion(case, llm_client=llm_client)
    if strategy == DecisionStrategy.ADAPTIVE_EDITORIAL:
        return adaptive_editorial(case, llm_client=llm_client)
    raise ValueError(f"Unsupported strategy: {strategy}")


def run_e2_experiment(
    case_id: str,
    review_source: Literal["fixture", "llm"] = "fixture",
    strategies: list[DecisionStrategy | str] | None = None,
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
        llm_client: LLMClient | None = None
        if review_source == "llm" or DecisionStrategy.REVIEWER_DISCUSSION in selected_strategies:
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
            expected_decision=frozen_case.expected_decision,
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
            expected_decision=original_case.expected_decision,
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
