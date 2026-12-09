import hashlib
import time
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from config import settings
from peer_review.agents.reviewer import ReviewerAgent
from peer_review.agents.associate_editor import AssociateEditorAgent
from peer_review.strategies.reviewer_selection import reviewer_pool
from peer_review.models import ReviewerSelection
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
    dual_editor: bool = False,
    max_extra_reviews: int = 1,
    discussion_rounds: int = 1,
    stop_on_stable: bool = False,
    moderation: bool = False,
    expose_dominance: bool = False,
    discussion_scenario: str = "natural",
) -> EditorialDecision:
    if strategy == DecisionStrategy.MAJORITY:
        return majority_based(case)
    if strategy == DecisionStrategy.EXPERTISE_WEIGHTED:
        return expertise_weighted(case)
    if strategy == DecisionStrategy.REVIEWER_DISCUSSION:
        return reviewer_discussion(case, llm_client=llm_client, discussion_rounds=discussion_rounds, stop_on_stable=stop_on_stable, moderation=moderation, expose_dominance=expose_dominance, discussion_scenario=discussion_scenario)
    if strategy == DecisionStrategy.ADAPTIVE_EDITORIAL:
        return adaptive_editorial(case, llm_client=llm_client, dual_editor=dual_editor, max_extra_reviews=max_extra_reviews)
    raise ValueError(f"Unsupported strategy: {strategy}")


def run_e2_experiment(
    case_id: str,
    review_source: ReviewSource | Literal["fixture", "llm"] = ReviewSource.FIXTURE,
    strategies: list[DecisionStrategy | str] | None = None,
    llm_client: LLMClient | None = None,
    cases_dir: Path = CASES_DIR,
    runs_dir: Path = RUNS_DIR,
    reviewer_selection: ReviewerSelection | str = ReviewerSelection.FIXED,
    reviewer_count: int = 3,
    selection_seed: int = 0,
    dual_editor: bool = False,
    max_extra_reviews: int = 1,
    discussion_rounds: int = 1,
    stop_on_stable: bool = False,
    moderation: bool = False,
    expose_dominance: bool = False,
    discussion_scenario: str = "natural",
) -> ExperimentRun:
    """Freeze reviews, run selected strategies independently, evaluate and save."""
    try:
        source_enum = (
            review_source
            if isinstance(review_source, ReviewSource)
            else ReviewSource(review_source)
        )
    except ValueError as exc:
        raise ValueError(f"Invalid review_source: {review_source}") from exc

    if not 1 <= discussion_rounds <= 5:
        raise ValueError("discussion_rounds must be 1..5")
    if discussion_scenario not in {"natural", "neutral_minority", "dominant_minority"}:
        raise ValueError("Unknown discussion_scenario")
    selected_strategies = _normalize_strategies(strategies)
    original_case = load_case(case_id, cases_dir=cases_dir)

    method = ReviewerSelection(reviewer_selection)
    if not 0 <= max_extra_reviews <= 2:
        raise ValueError("max_extra_reviews must be 0..2")
    profiles = original_case.reviewers
    selection_trace = []
    candidates = []
    if method != ReviewerSelection.FIXED:
        if source_enum != ReviewSource.LLM:
            raise ValueError("Pool selection requires LLM mode; fixture reviews are fixed")
        candidates = reviewer_pool()
        profiles, selection_trace = AssociateEditorAgent().assign(
            original_case.public_paper(), candidates, method, reviewer_count, selection_seed)

    run_id = generate_run_id(case_id)
    created_at = datetime.now(timezone.utc).isoformat()
    start_time = time.perf_counter()

    frozen_reviews: list[Review] = []
    review_usages: list[LLMUsage] = []
    decisions: list[EditorialDecision] = []
    evaluations: list[StrategyEvaluation] = []
    strategy_results: list[StrategyResult] = []
    strategy_usages: list[LLMUsage] = []
    strategy_errors: dict[str, str] = {}
    # Source fingerprints identify the prompt/strategy implementation, not a random seed.
    root = Path(__file__).resolve().parent
    configuration = {
        "strategies": [s.value for s in selected_strategies],
        "review_source": source_enum.value,
        "reviewer_count": len(profiles),
        "reviewer_selection": method.value,
        "selection_seed": selection_seed,
        "selection_trace": selection_trace,
        "candidate_pool": [p.model_dump(mode="json") for p in candidates],
        "discussion_rounds": discussion_rounds,
        "stop_on_stable": stop_on_stable,
        "moderation": moderation,
        "expose_dominance": expose_dominance,
        "discussion_scenario": discussion_scenario,
        "dual_editor": dual_editor,
        "max_extra_reviews": max_extra_reviews,
        "configured_model": getattr(llm_client, "model", settings.groq_model),
        "llm_parameters": {
            "review": {"temperature": 0.4, "max_tokens": 1200},
            "discussion": {"temperature": 0.3, "max_tokens": 1200},
            "editor": {"temperature": 0.2, "max_tokens": 1000},
            "max_retries": 2,
            "timeout_seconds": getattr(llm_client, "timeout", 60.0) if llm_client is None or isinstance(llm_client, LLMClient) else None,
        },
        "source_sha256": {
            name: hashlib.sha256((root / name).read_bytes()).hexdigest()
            for name in (
                "agents/reviewer.py", "agents/editor.py", "strategies/editorial.py",
                "llm_client.py", "models.py", "evaluation.py", "service.py",
                "agents/associate_editor.py", "agents/editor_in_chief.py", "strategies/reviewer_selection.py", "discussion.py",
            )
        },
    }

    try:
        client = llm_client
        # Fixture strategies initialize their client independently when needed.
        if client is None and source_enum == ReviewSource.LLM:
            client = LLMClient()

        if source_enum == ReviewSource.FIXTURE:
            frozen_reviews = list(original_case.reviews)
        else:
            assert client is not None
            public_paper = original_case.public_paper()
            for profile in profiles:
                agent = ReviewerAgent(profile=profile, llm_client=client)
                review, usage = agent.review_with_usage(public_paper)
                frozen_reviews.append(review)
                review_usages.append(usage)

        frozen_case = ReviewCase(
            paper=original_case.paper,
            reviewers=profiles,
            reviews=frozen_reviews,
            expected_decision=original_case.expected_decision,
            known_issues=original_case.known_issues,
            source=original_case.source,
        )

        for strategy in selected_strategies:
            try:
                decision = _run_strategy(strategy, frozen_case, llm_client=client, dual_editor=dual_editor, max_extra_reviews=max_extra_reviews, discussion_rounds=discussion_rounds, stop_on_stable=stop_on_stable, moderation=moderation, expose_dominance=expose_dominance, discussion_scenario=discussion_scenario)
                ev = evaluate_decision(decision, frozen_case.expected_decision)
            except Exception as exc:
                strategy_errors[strategy.value] = f"{type(exc).__name__}: {exc}"
                continue
            decisions.append(decision)
            if decision.usage is not None:
                strategy_usages.append(decision.usage)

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

        status = RunStatus.FINISHED
        if strategy_errors:
            status = RunStatus.PARTIAL if decisions else RunStatus.FAILED

        run = ExperimentRun(
            run_id=run_id,
            case_id=case_id,
            paper_id=frozen_case.paper.id,
            review_source=source_enum,
            status=status,
            error="All selected strategies failed" if status == RunStatus.FAILED else None,
            strategy_errors=strategy_errors,
            configuration=configuration,
            paper_snapshot=original_case.paper,
            review_usage=sum_llm_usage(review_usages),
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
            strategy_errors=strategy_errors,
            configuration=configuration,
            paper_snapshot=original_case.paper,
            review_usage=sum_llm_usage(review_usages),
            model=total_usage.model or None,
            created_at=created_at,
            expected_decision=original_case.expected_decision,
            known_issues=original_case.known_issues,
            reviewers=profiles,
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


def run_e2_batch(
    case_ids: list[str] | None = None,
    review_source: ReviewSource | Literal["fixture", "llm"] = ReviewSource.FIXTURE,
    strategies: list[DecisionStrategy | str] | None = None,
    n_runs: int = 1,
    llm_client: LLMClient | None = None,
    cases_dir: Path = CASES_DIR,
    runs_dir: Path = RUNS_DIR,
    **kwargs: Any,
) -> dict[str, Any]:
    """Run E2 across multiple cases (default: all cases) and return aggregated summary."""
    if not 1 <= n_runs <= 5:
        raise ValueError("n_runs must be 1..5")

    if not case_ids:
        resolved_ids = list(load_all_cases(cases_dir=cases_dir).keys())
    else:
        resolved_ids = list(dict.fromkeys(case_ids))

    # Validate upfront
    for cid in resolved_ids:
        load_case(cid, cases_dir=cases_dir)

    start_time = time.perf_counter()
    runs: list[ExperimentRun] = []
    per_run_rows: list[dict[str, Any]] = []

    for cid in resolved_ids:
        for rep in range(1, n_runs + 1):
            run = run_e2_experiment(
                case_id=cid,
                review_source=review_source,
                strategies=strategies,
                llm_client=llm_client,
                cases_dir=cases_dir,
                runs_dir=runs_dir,
                **kwargs,
            )
            runs.append(run)
            per_run_rows.append({
                "run_id": run.run_id,
                "case_id": run.case_id,
                "repetition": rep,
                "expected_decision": run.expected_decision.value,
                "status": run.status.value,
                "total_tokens": run.usage.total_tokens,
                "calls": run.usage.calls,
                "total_duration_ms": run.total_duration_ms,
                "strategies": {
                    r.strategy.value: {
                        "recommendation": r.recommendation.value,
                        "correct": r.correct,
                        "false_accept": r.false_accept,
                        "false_reject": r.false_reject,
                        "unresolved": r.unresolved,
                        "score": r.score,
                        "tokens": r.usage.total_tokens if r.usage else 0,
                        "calls": r.usage.calls if r.usage else 0,
                        "duration_ms": r.duration_ms,
                    }
                    for r in run.results
                },
            })

    summary = summarize_runs(runs)
    # Also compute per-strategy token/call totals
    strategy_costs: dict[str, dict[str, float]] = {}
    for run in runs:
        for res in run.results:
            key = res.strategy.value
            bucket = strategy_costs.setdefault(key, {"calls": 0, "tokens": 0, "duration_ms": 0.0})
            if res.usage:
                bucket["calls"] += res.usage.calls
                bucket["tokens"] += res.usage.total_tokens
            bucket["duration_ms"] = round(bucket["duration_ms"] + res.duration_ms, 2)

    for key, stats in summary["strategies"].items():
        cost = strategy_costs.get(key, {"calls": 0, "tokens": 0, "duration_ms": 0.0})
        stats["calls"] = cost["calls"]
        stats["tokens"] = cost["tokens"]
        stats["duration_ms"] = cost["duration_ms"]

    return {
        "case_ids": resolved_ids,
        "n_runs": n_runs,
        "review_source": review_source.value if isinstance(review_source, ReviewSource) else review_source,
        "total_duration_ms": round((time.perf_counter() - start_time) * 1000, 2),
        "summary": summary,
        "runs": per_run_rows,
    }
