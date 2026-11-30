import time
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from peer_review.agents.reviewer import ReviewerAgent
from peer_review.evaluation import evaluate_decision, summarize_runs
from peer_review.fixtures import CASES_DIR, load_all_cases, load_case
from peer_review.llm_client import LLMClient, sum_llm_usage
from peer_review.models import (
    DecisionStrategy,
    EditorialDecision,
    ExperimentRun,
    LLMUsage,
    Review,
    ReviewCase,
    ReviewSource,
    RunStatus,
    StrategyEvaluation,
    StrategyResult,
)
from peer_review.storage import RUNS_DIR, generate_run_id, list_runs, load_run, save_run
from peer_review.strategies.editorial import (
    adaptive_editorial,
    expertise_weighted,
    majority_based,
    reviewer_discussion,
)


def list_cases(cases_dir: Path = CASES_DIR) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for case_id, case in load_all_cases(cases_dir=cases_dir).items():
        cases.append({
            "case_id": case_id,
            "paper_id": case.paper.id,
            "title": case.paper.title,
            "expected_decision": case.expected_decision.value,
            "reviewers_count": len(case.reviewers),
            "known_issues_count": len(case.known_issues),
            "source": case.source,
        })
    return cases


def get_runs_summary(runs_dir: Path = RUNS_DIR) -> dict[str, Any]:
    runs = [load_run(run_id, runs_dir=runs_dir) for run_id in list_runs(runs_dir=runs_dir)]
    return summarize_runs(runs)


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
        raw = item.value if isinstance(item, Enum) else str(item)
        try:
            strat = DecisionStrategy(raw)
        except ValueError as exc:
            raise ValueError(f"Unknown strategy: {raw}") from exc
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
    review_source: ReviewSource | Literal["fixture", "llm"] = ReviewSource.FIXTURE,
    strategies: list[DecisionStrategy | str] | None = None,
    llm_client: LLMClient | None = None,
    cases_dir: Path = CASES_DIR,
    runs_dir: Path = RUNS_DIR,
) -> ExperimentRun:
    """Load case, freeze 3 reviews (fixture or LLM), run selected R1-R4 strategies, evaluate and save."""
    try:
        source_enum = (
            review_source
            if isinstance(review_source, ReviewSource)
            else ReviewSource(review_source)
        )
    except ValueError as exc:
        raise ValueError(f"Invalid review_source: {review_source}") from exc

    selected_strategies = _normalize_strategies(strategies)
    original_case = load_case(case_id, cases_dir=cases_dir)

    run_id = generate_run_id(case_id)
    created_at = datetime.now(timezone.utc).isoformat()
    start_time = time.perf_counter()

    frozen_reviews: list[Review] = []
    review_usages: list[LLMUsage] = []
    decisions: list[EditorialDecision] = []
    evaluations: list[StrategyEvaluation] = []
    strategy_results: list[StrategyResult] = []
    strategy_usages: list[LLMUsage] = []

    try:
        client = llm_client
        if client is None and (
            source_enum == ReviewSource.LLM
            or DecisionStrategy.REVIEWER_DISCUSSION in selected_strategies
        ):
            # For R4-only fixture runs we instantiate lazily inside adaptive_editorial only on disagreement.
            client = LLMClient()

        if source_enum == ReviewSource.FIXTURE:
            frozen_reviews = list(original_case.reviews)
        else:
            assert client is not None
            public_paper = original_case.public_paper()
            for profile in original_case.reviewers:
                agent = ReviewerAgent(profile=profile, llm_client=client)
                review, usage = agent.review_with_usage(public_paper)
                frozen_reviews.append(review)
                review_usages.append(usage)

        frozen_case = ReviewCase(
            paper=original_case.paper,
            reviewers=original_case.reviewers,
            reviews=frozen_reviews,
            expected_decision=original_case.expected_decision,
            known_issues=original_case.known_issues,
            source=original_case.source,
        )

        for strategy in selected_strategies:
            decision = _run_strategy(strategy, frozen_case, llm_client=client)
            decisions.append(decision)
            if decision.usage is not None:
                strategy_usages.append(decision.usage)

            ev = evaluate_decision(decision, frozen_case.expected_decision)
            evaluations.append(ev)
            strategy_results.append(
                StrategyResult(
                    strategy=decision.strategy,
                    recommendation=decision.recommendation,
                    correct=ev.correct,
                    false_accept=ev.false_accept,
                    false_reject=ev.false_reject,
                    unresolved=ev.unresolved,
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
            review_source=source_enum,
            status=RunStatus.FINISHED,
            model=total_usage.model or None,
            created_at=created_at,
            expected_decision=frozen_case.expected_decision,
            known_issues=frozen_case.known_issues,
            reviewers=frozen_case.reviewers,
            reviews=frozen_reviews,
            decisions=decisions,
            evaluations=evaluations,
            results=strategy_results,
            usage=total_usage,
            total_duration_ms=total_duration_ms,
        )
        save_run(run, runs_dir=runs_dir)
        return run

    except Exception as exc:
        total_duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        total_usage = sum_llm_usage(review_usages + strategy_usages)
        failed_run = ExperimentRun(
            run_id=run_id,
            case_id=case_id,
            paper_id=original_case.paper.id,
            review_source=source_enum,
            status=RunStatus.FAILED,
            model=total_usage.model or None,
            created_at=created_at,
            expected_decision=original_case.expected_decision,
            known_issues=original_case.known_issues,
            reviewers=original_case.reviewers,
            reviews=frozen_reviews,
            decisions=decisions,
            evaluations=evaluations,
            results=strategy_results,
            usage=total_usage,
            total_duration_ms=total_duration_ms,
            error=str(exc),
        )
        save_run(failed_run, runs_dir=runs_dir)
        raise
