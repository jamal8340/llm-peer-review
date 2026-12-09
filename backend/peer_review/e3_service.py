import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from config import settings
from peer_review.agents.reviewer import ReviewerAgent
from peer_review.e1_service import (
    ALL_AUTHOR_STRATEGIES,
    execute_author_revision_cycle,
    normalize_author_strategies,
)
from peer_review.evaluation import evaluate_decision
from peer_review.fixtures import CASES_DIR, load_all_cases, load_case
from peer_review.llm_client import LLMClient, sum_llm_usage
from peer_review.models import (
    AuthorStrategy,
    DecisionStrategy,
    E3CellResult,
    E3ExperimentRun,
    EditorialDecision,
    EditorialOutcome,
    LLMUsage,
    Recommendation,
    Review,
    ReviewCase,
    ReviewSource,
    RunStatus,
)
from peer_review.service import _normalize_strategies, _run_strategy
from peer_review.shapley_analysis import compute_marginal_attribution
from peer_review.storage import (
    E3_RUNS_DIR,
    generate_run_id,
    list_e3_runs,
    load_e3_run,
    save_e3_run,
)
from peer_review.strategies.editorial import expertise_weighted, majority_based


def _run_editorial_for_e3(
    strategy: DecisionStrategy,
    case_v2: ReviewCase,
    review_source: ReviewSource,
    llm_client: LLMClient | None,
) -> EditorialDecision:
    """Run an editorial strategy on v2 reviews, with deterministic offline R3/R4 in fixture mode."""
    use_llm = review_source == ReviewSource.LLM or llm_client is not None
    if use_llm or strategy in (DecisionStrategy.MAJORITY, DecisionStrategy.EXPERTISE_WEIGHTED):
        return _run_strategy(strategy, case_v2, llm_client=llm_client)

    # Deterministic offline simulation for R3 / R4 when review_source == fixture and no LLM client
    start = time.perf_counter()
    profile_by_id = {p.id: p for p in case_v2.reviewers}
    reviews = list(case_v2.reviews)

    if strategy == DecisionStrategy.REVIEWER_DISCUSSION:
        # Simulate 1 discussion round: lower-expertise responsive reviewers align toward highest-expertise peer
        top_reviewer = max(case_v2.reviewers, key=lambda p: p.expertise)
        top_review = next(r for r in reviews if r.reviewer_id == top_reviewer.id)
        revised_reviews: list[Review] = []
        changed = 0
        for r in reviews:
            prof = profile_by_id[r.reviewer_id]
            if (
                r.reviewer_id != top_reviewer.id
                and r.recommendation != top_review.recommendation
                and prof.expertise < top_reviewer.expertise
                and (prof.responsiveness >= 0.45 or prof.agreeableness >= 0.5)
            ):
                revised_reviews.append(
                    r.model_copy(
                        update={
                            "recommendation": top_review.recommendation,
                            "justification": f"[Fixture R3] Aligned after discussion with senior reviewer ({top_reviewer.name}).",
                        }
                    )
                )
                changed += 1
            else:
                revised_reviews.append(r)

        discussed_case = case_v2.model_copy(update={"reviews": revised_reviews})
        base = expertise_weighted(discussed_case)
        return EditorialDecision(
            paper_id=case_v2.paper.id,
            strategy=DecisionStrategy.REVIEWER_DISCUSSION,
            recommendation=base.recommendation,
            justification=f"[Fixture R3] 1 discussion round ({changed} vote changes); {base.justification}",
            score=base.score,
            duration_ms=round((time.perf_counter() - start) * 1000, 2),
            usage=LLMUsage(),
            metadata={"mode": "fixture_deterministic", "changed_count": changed},
        )

    # DecisionStrategy.ADAPTIVE_EDITORIAL (R4)
    recs = {r.recommendation for r in reviews}
    if len(recs) == 1:
        sole = next(iter(recs))
        outcome = EditorialOutcome.ACCEPT if sole == Recommendation.ACCEPT else EditorialOutcome.REJECT
        score = 1.0 if outcome == EditorialOutcome.ACCEPT else 0.0
        return EditorialDecision(
            paper_id=case_v2.paper.id,
            strategy=DecisionStrategy.ADAPTIVE_EDITORIAL,
            recommendation=outcome,
            justification=f"[Fixture R4] Fast path: unanimous reviewer agreement ({outcome.value}).",
            score=score,
            duration_ms=round((time.perf_counter() - start) * 1000, 2),
            usage=LLMUsage(),
            metadata={"mode": "fixture_deterministic", "path": "fast_path"},
        )

    # Disagreement: adaptive editorial weights high-expertise reviewers and checks blocking severity >= 4
    weighted = expertise_weighted(case_v2)
    expert_blocking = any(
        issue.severity >= 4
        for r in reviews
        if profile_by_id[r.reviewer_id].expertise >= 0.75
        for issue in r.issues
    )
    if expert_blocking and weighted.recommendation == EditorialOutcome.ACCEPT:
        outcome = EditorialOutcome.REJECT
        score = round(max(0.0, weighted.score - 0.2), 4)
        note = "Expert blocking issue (severity >= 4) detected during adaptive arbitration."
    else:
        outcome = weighted.recommendation
        score = weighted.score
        note = "Resolved disagreement via expertise-weighted adaptive arbitration."

    return EditorialDecision(
        paper_id=case_v2.paper.id,
        strategy=DecisionStrategy.ADAPTIVE_EDITORIAL,
        recommendation=outcome,
        justification=f"[Fixture R4] {note} ({weighted.justification})",
        score=score,
        duration_ms=round((time.perf_counter() - start) * 1000, 2),
        usage=LLMUsage(),
        metadata={"mode": "fixture_deterministic", "path": "dual_editor_simulated"},
    )


def run_e3_experiment(
    case_ids: list[str] | None = None,
    review_source: ReviewSource | Literal["fixture", "llm"] = ReviewSource.FIXTURE,
    author_strategies: list[AuthorStrategy | str] | None = None,
    editorial_strategies: list[DecisionStrategy | str] | None = None,
    repetitions: int = 1,
    budget_limit: int | None = None,
    llm_client: LLMClient | None = None,
    cases_dir: Path = CASES_DIR,
    runs_dir: Path = E3_RUNS_DIR,
) -> E3ExperimentRun:
    """
    Run E3 Joint Strategy Optimization (A1–A4 x R1–R4 matrix).
    Reuses Paper v2 and Reviews v2 per AuthorStrategy across all EditorialStrategies
    to cut LLM revision/re-review cost by 4x.
    """
    try:
        source_enum = (
            review_source
            if isinstance(review_source, ReviewSource)
            else ReviewSource(review_source)
        )
    except ValueError as exc:
        raise ValueError(f"Invalid review_source: {review_source}") from exc

    if not 1 <= repetitions <= 5:
        raise ValueError("repetitions must be 1..5")

    selected_author = normalize_author_strategies(author_strategies)
    selected_editorial = _normalize_strategies(editorial_strategies)

    if not case_ids:
        all_loaded = load_all_cases(cases_dir=cases_dir)
        resolved_case_ids = list(all_loaded.keys())[:1] if all_loaded else ["case_001"]
    else:
        resolved_case_ids = list(dict.fromkeys(case_ids))

    # Validate all requested cases upfront
    loaded_cases = {cid: load_case(cid, cases_dir=cases_dir) for cid in resolved_case_ids}

    run_id = f"e3_{generate_run_id(resolved_case_ids[0])}"
    created_at = datetime.now(timezone.utc).isoformat()
    start_time = time.perf_counter()

    client = llm_client
    if client is None and source_enum == ReviewSource.LLM:
        client = LLMClient()

    all_usages: list[LLMUsage] = []
    # Accumulators per (author_strategy, editorial_strategy)
    cell_records: dict[tuple[AuthorStrategy, DecisionStrategy], list[dict[str, Any]]] = defaultdict(list)
    cell_errors: dict[tuple[AuthorStrategy, DecisionStrategy], str] = {}

    configuration = {
        "case_ids": resolved_case_ids,
        "review_source": source_enum.value,
        "author_strategies": [a.value for a in selected_author],
        "editorial_strategies": [e.value for e in selected_editorial],
        "repetitions": repetitions,
        "budget_limit": budget_limit,
        "configured_model": getattr(llm_client, "model", settings.groq_model),
    }

    try:
        for cid in resolved_case_ids:
            original_case = loaded_cases[cid]

            for _rep in range(repetitions):
                # 1. Freeze v1 reviews once per (case, rep)
                if source_enum == ReviewSource.FIXTURE:
                    frozen_reviews_v1 = list(original_case.reviews)
                else:
                    assert client is not None
                    frozen_reviews_v1 = []
                    public_paper = original_case.public_paper()
                    for profile in original_case.reviewers:
                        rev, rev_usage = ReviewerAgent(profile=profile, llm_client=client).review_with_usage(public_paper)
                        frozen_reviews_v1.append(rev)
                        all_usages.append(rev_usage)

                frozen_case_v1 = ReviewCase(
                    paper=original_case.paper,
                    reviewers=original_case.reviewers,
                    reviews=frozen_reviews_v1,
                    expected_decision=original_case.expected_decision,
                    known_issues=original_case.known_issues,
                    source=original_case.source,
                )

                # 2. For each AuthorStrategy, produce Paper v2 + Reviews v2 ONCE
                for a_strat in selected_author:
                    try:
                        e1_res, frozen_case_v2 = execute_author_revision_cycle(
                            frozen_case_v1=frozen_case_v1,
                            author_strategy=a_strat,
                            editorial_strategy=DecisionStrategy.EXPERTISE_WEIGHTED,
                            review_source=source_enum,
                            llm_client=client,
                            budget_limit=budget_limit,
                        )
                        all_usages.append(e1_res.usage)
                    except Exception as exc:
                        err_msg = f"{type(exc).__name__}: {exc}"
                        for e_strat in selected_editorial:
                            cell_errors[(a_strat, e_strat)] = err_msg
                        continue

                    # 3. Evaluate ALL selected EditorialStrategies on the SAME frozen_case_v2
                    for e_strat in selected_editorial:
                        try:
                            decision = _run_editorial_for_e3(
                                strategy=e_strat,
                                case_v2=frozen_case_v2,
                                review_source=source_enum,
                                llm_client=client,
                            )
                            if decision.usage is not None:
                                all_usages.append(decision.usage)
                            ev = evaluate_decision(decision, frozen_case_v2.expected_decision)
                            combined_tokens = e1_res.usage.total_tokens + (
                                decision.usage.total_tokens if decision.usage else 0
                            )
                            combined_calls = e1_res.usage.calls + (
                                decision.usage.calls if decision.usage else 0
                            )
                            cell_records[(a_strat, e_strat)].append(
                                {
                                    "case_id": cid,
                                    "decision": decision.recommendation,
                                    "score": decision.score,
                                    "correct": ev.correct,
                                    "issues_v2": e1_res.issues_count_v2,
                                    "resolved_ratio": e1_res.resolved_issues_ratio,
                                    "tokens": combined_tokens,
                                    "calls": combined_calls,
                                    "duration_ms": round(e1_res.duration_ms + decision.duration_ms, 2),
                                }
                            )
                        except Exception as exc:
                            cell_errors[(a_strat, e_strat)] = f"{type(exc).__name__}: {exc}"

        matrix: list[E3CellResult] = []
        for a_strat in selected_author:
            for e_strat in selected_editorial:
                recs = cell_records.get((a_strat, e_strat), [])
                err = cell_errors.get((a_strat, e_strat))
                if not recs:
                    matrix.append(
                        E3CellResult(
                            author_strategy=a_strat,
                            editorial_strategy=e_strat,
                            runs_count=1,
                            error=err or "No records produced",
                        )
                    )
                    continue

                n = len(recs)
                decisions_list = [r["decision"] for r in recs]
                scores_list = [r["score"] for r in recs]
                accept_count = sum(1 for d in decisions_list if d == EditorialOutcome.ACCEPT)
                correct_count = sum(1 for r in recs if r["correct"])

                # Compute decision stability per case across repetitions, then average across cases
                by_case: dict[str, list[EditorialOutcome]] = defaultdict(list)
                for r in recs:
                    by_case[r["case_id"]].append(r["decision"])
                per_case_stabilities = [
                    Counter(case_decs).most_common(1)[0][1] / len(case_decs)
                    for case_decs in by_case.values()
                ]
                avg_stability = sum(per_case_stabilities) / len(per_case_stabilities)

                matrix.append(
                    E3CellResult(
                        author_strategy=a_strat,
                        editorial_strategy=e_strat,
                        runs_count=n,
                        accept_rate=round(accept_count / n, 4),
                        accuracy=round(correct_count / n, 4),
                        decision_stability=round(avg_stability, 4),
                        avg_issues_v2=round(sum(r["issues_v2"] for r in recs) / n, 2),
                        resolved_issues_ratio=round(sum(r["resolved_ratio"] for r in recs) / n, 4),
                        total_tokens=sum(r["tokens"] for r in recs),
                        total_calls=sum(r["calls"] for r in recs),
                        avg_duration_ms=round(sum(r["duration_ms"] for r in recs) / n, 2),
                        decisions=decisions_list,
                        scores=scores_list,
                        correct_count=correct_count,
                        error=err,
                    )
                )

        # Aggregate summaries by author and by editorial strategy
        valid_cells = [c for c in matrix if c.error is None]
        summary_by_author: dict[str, dict[str, float]] = {}
        for a_strat in selected_author:
            cells = [c for c in valid_cells if c.author_strategy == a_strat]
            if cells:
                summary_by_author[a_strat.value] = {
                    "avg_accept_rate": round(sum(c.accept_rate for c in cells) / len(cells), 4),
                    "avg_accuracy": round(sum(c.accuracy for c in cells) / len(cells), 4),
                    "avg_resolved_issues_ratio": round(sum(c.resolved_issues_ratio for c in cells) / len(cells), 4),
                    "avg_stability": round(sum(c.decision_stability for c in cells) / len(cells), 4),
                    "total_tokens": float(sum(c.total_tokens for c in cells)),
                }

        summary_by_editorial: dict[str, dict[str, float]] = {}
        for e_strat in selected_editorial:
            cells = [c for c in valid_cells if c.editorial_strategy == e_strat]
            if cells:
                summary_by_editorial[e_strat.value] = {
                    "avg_accept_rate": round(sum(c.accept_rate for c in cells) / len(cells), 4),
                    "avg_accuracy": round(sum(c.accuracy for c in cells) / len(cells), 4),
                    "avg_stability": round(sum(c.decision_stability for c in cells) / len(cells), 4),
                    "total_tokens": float(sum(c.total_tokens for c in cells)),
                }

        best_combination: dict[str, Any] | None = None
        if valid_cells:
            best = max(
                valid_cells,
                key=lambda c: (
                    c.accuracy,
                    c.resolved_issues_ratio,
                    c.decision_stability,
                    -c.total_tokens,
                    -c.avg_duration_ms,
                ),
            )
            best_combination = {
                "author_strategy": best.author_strategy.value,
                "editorial_strategy": best.editorial_strategy.value,
                "accuracy": best.accuracy,
                "accept_rate": best.accept_rate,
                "resolved_issues_ratio": best.resolved_issues_ratio,
                "decision_stability": best.decision_stability,
                "total_tokens": best.total_tokens,
            }

        total_duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        total_usage = sum_llm_usage(all_usages)

        status = RunStatus.FINISHED
        if cell_errors:
            status = RunStatus.PARTIAL if valid_cells else RunStatus.FAILED

        run = E3ExperimentRun(
            run_id=run_id,
            case_ids=resolved_case_ids,
            review_source=source_enum,
            author_strategies=selected_author,
            editorial_strategies=selected_editorial,
            repetitions=repetitions,
            status=status,
            model=total_usage.model or None,
            created_at=created_at,
            matrix=matrix,
            summary_by_author=summary_by_author,
            summary_by_editorial=summary_by_editorial,
            best_combination=best_combination,
            attribution=compute_marginal_attribution(matrix),
            usage=total_usage,
            total_duration_ms=total_duration_ms,
            error="All E3 matrix cells failed" if status == RunStatus.FAILED else None,
            configuration=configuration,
        )
        save_e3_run(run, runs_dir=runs_dir)
        return run

    except Exception as exc:
        total_duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        total_usage = sum_llm_usage(all_usages)
        failed_run = E3ExperimentRun(
            run_id=run_id,
            case_ids=resolved_case_ids,
            review_source=source_enum,
            author_strategies=selected_author,
            editorial_strategies=selected_editorial,
            repetitions=repetitions,
            status=RunStatus.FAILED,
            model=total_usage.model or None,
            created_at=created_at,
            usage=total_usage,
            total_duration_ms=total_duration_ms,
            error=str(exc),
            configuration=configuration,
        )
        save_e3_run(failed_run, runs_dir=runs_dir)
        raise


__all__ = [
    "list_e3_runs",
    "load_e3_run",
    "run_e3_experiment",
]
