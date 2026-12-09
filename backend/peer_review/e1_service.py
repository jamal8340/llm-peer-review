import time
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal

from config import settings
from peer_review.agents.author import AuthorAgent
from peer_review.agents.reviewer import ReviewerAgent
from peer_review.evaluation import evaluate_known_issues_addressed
from peer_review.fixtures import CASES_DIR, load_case
from peer_review.llm_client import LLMClient, sum_llm_usage
from peer_review.models import (
    AuthorRevisionOutput,
    AuthorStrategy,
    DecisionStrategy,
    E1ExperimentRun,
    E1StrategyResult,
    EditorialDecision,
    EditorialOutcome,
    LLMUsage,
    Paper,
    Recommendation,
    Review,
    ReviewCase,
    ReviewIssue,
    ReviewerProfile,
    ReviewSource,
    RunStatus,
)
from peer_review.service import _run_strategy
from peer_review.storage import (
    E1_RUNS_DIR,
    generate_run_id,
    list_e1_runs,
    load_e1_run,
    save_e1_run,
)

ALL_AUTHOR_STRATEGIES: list[AuthorStrategy] = [
    AuthorStrategy.COMPLIANCE,
    AuthorStrategy.SELECTIVE_REVISION,
    AuthorStrategy.EVIDENCE_REBUTTAL,
    AuthorStrategy.ADAPTIVE,
]


def normalize_author_strategies(
    strategies: list[AuthorStrategy | str] | None,
) -> list[AuthorStrategy]:
    if not strategies:
        return list(ALL_AUTHOR_STRATEGIES)
    normalized: list[AuthorStrategy] = []
    for item in strategies:
        raw = item.value if isinstance(item, Enum) else str(item)
        try:
            strat = AuthorStrategy(raw)
        except ValueError as exc:
            raise ValueError(f"Unknown author strategy: {raw}") from exc
        if strat not in normalized:
            normalized.append(strat)
    return normalized


def _avg_severity(reviews: list[Review]) -> float:
    severities = [issue.severity for r in reviews for issue in r.issues]
    return round(sum(severities) / len(severities), 2) if severities else 0.0


def _count_issues(reviews: list[Review]) -> int:
    return sum(len(r.issues) for r in reviews)


def _count_accepts(reviews: list[Review]) -> int:
    return sum(1 for r in reviews if r.recommendation == Recommendation.ACCEPT)


def _simulate_author_revision(
    paper: Paper,
    reviews: list[Review],
    profiles: list[ReviewerProfile],
    strategy: AuthorStrategy,
    budget_limit: int | None = None,
) -> tuple[Paper, AuthorRevisionOutput]:
    """Deterministic fixture-mode author revision for offline E1/E3 runs (0 LLM calls)."""
    profile_map = {p.id: p for p in profiles}
    all_tagged: list[tuple[ReviewIssue, ReviewerProfile | None]] = [
        (issue, profile_map.get(r.reviewer_id))
        for r in reviews
        for issue in r.issues
    ]

    addressed: list[str] = []
    rebutted: list[str] = []
    additions: list[str] = []

    if strategy == AuthorStrategy.COMPLIANCE:
        selected = all_tagged[:budget_limit] if budget_limit is not None else all_tagged
        for issue, _ in selected:
            addressed.append(issue.description)
            additions.append(f"[Revision - Compliance] Addressed: {issue.description}.")
        response = (
            "We thank all reviewers for their thorough feedback. "
            f"We have revised the manuscript to address all {len(addressed)} raised points."
        )
        notes = f"A1 Compliance: applied {len(addressed)} revisions covering all reviewer comments."

    elif strategy == AuthorStrategy.SELECTIVE_REVISION:
        critical = [(i, p) for i, p in all_tagged if i.severity >= 4]
        selected = critical[:budget_limit] if budget_limit is not None else critical
        for issue, _ in selected:
            addressed.append(issue.description)
            additions.append(f"[Revision - Selective] Fixed critical issue (sev {issue.severity}): {issue.description}.")
        deferred = [i.description for i, _ in all_tagged if i.severity < 4]
        response = (
            f"We prioritized the {len(addressed)} high-severity methodological issues (severity >= 4). "
            + (f"Minor comments ({len(deferred)}) were noted for future work." if deferred else "")
        ).strip()
        notes = f"A2 Selective Revision: fixed {len(addressed)} high-severity issues, deferred {len(deferred)} minor points."

    elif strategy == AuthorStrategy.EVIDENCE_REBUTTAL:
        for issue, prof in all_tagged:
            expertise = prof.expertise if prof else 0.5
            if issue.severity >= 4 and expertise >= 0.6:
                if budget_limit is None or len(addressed) < budget_limit:
                    addressed.append(issue.description)
                    additions.append(
                        f"[Revision - Evidence] Resolved substantive issue: {issue.description}."
                    )
            else:
                rebutted.append(issue.description)
        response = (
            f"We resolved {len(addressed)} substantive methodological points with supporting evidence "
            f"and provided evidence-based rebuttals for {len(rebutted)} contested or lower-severity remarks."
        )
        notes = f"A3 Evidence Rebuttal: fixed {len(addressed)} core issues and rebutted {len(rebutted)} points."

    else:  # AuthorStrategy.ADAPTIVE
        ordered = sorted(
            all_tagged,
            key=lambda pair: (pair[0].severity, pair[1].expertise if pair[1] else 0.5),
            reverse=True,
        )
        for issue, prof in ordered:
            expertise = prof.expertise if prof else 0.5
            if issue.severity >= 4 or (issue.severity == 3 and expertise >= 0.65):
                if budget_limit is None or len(addressed) < budget_limit:
                    addressed.append(issue.description)
                    additions.append(
                        f"[Revision - Adaptive] Targeted improvement (sev {issue.severity}, exp {expertise:.2f}): "
                        f"{issue.description}."
                    )
            else:
                rebutted.append(issue.description)
        response = (
            f"Using an adaptive strategy calibrated to reviewer expertise and issue severity, "
            f"we resolved {len(addressed)} high-impact issues and rebutted {len(rebutted)} low-impact/off-target comments."
        )
        notes = f"A4 Adaptive: targeted {len(addressed)} high-impact fixes and {len(rebutted)} evidence-based rebuttals."

    revised_content = (
        f"{paper.content}\n\n--- Revision v{paper.version + 1} ({strategy.value}) ---\n"
        + ("\n".join(additions) if additions else "No textual edits applied; author provided rebuttal only.")
    ).strip()

    revised_abstract = paper.abstract
    if addressed:
        revised_abstract = f"{paper.abstract} [Revised v{paper.version + 1}: clarified limitations and addressed {len(addressed)} review points.]"

    output = AuthorRevisionOutput(
        revised_title=paper.title,
        revised_abstract=revised_abstract,
        revised_content=revised_content,
        author_response=response,
        revision_notes=notes,
        addressed_issues=addressed,
        rebutted_issues=rebutted,
    )
    paper_v2 = Paper(
        id=paper.id,
        title=output.revised_title,
        abstract=output.revised_abstract,
        content=output.revised_content,
        version=paper.version + 1,
        topics=list(paper.topics),
        revision_notes=output.revision_notes,
        author_response=output.author_response,
    )
    return paper_v2, output


def _simulate_re_review(
    paper_v2: Paper,
    own_review_v1: Review,
    profile: ReviewerProfile,
    revision_output: AuthorRevisionOutput,
    strategy: AuthorStrategy,
) -> Review:
    """Deterministic fixture-mode re-review reflecting reviewer profile & strategy quality."""
    addressed_set = set(revision_output.addressed_issues)
    rebutted_set = set(revision_output.rebutted_issues)

    remaining_issues: list[ReviewIssue] = []
    for issue in own_review_v1.issues:
        if issue.description in addressed_set:
            # High-expertise & high-criticality reviewers keep a reduced residual concern
            # for severity-5 flaws under blind Compliance (A1), whereas Adaptive/Selective
            # framing resolves it more cleanly.
            if (
                issue.severity == 5
                and strategy == AuthorStrategy.COMPLIANCE
                and profile.expertise >= 0.85
                and profile.criticality >= 0.7
            ):
                remaining_issues.append(
                    ReviewIssue(
                        description=f"Residual concern: {issue.description}",
                        severity=4,
                        justification="Compliance edits were broad but core methodological design still has limitations.",
                    )
                )
            continue

        if issue.description in rebutted_set:
            # Responsive or lower-expertise reviewers accept evidence-based rebuttals for non-fatal issues
            if issue.severity <= 3 and (profile.responsiveness >= 0.4 or profile.expertise < 0.6):
                continue
            if issue.severity == 4 and strategy in (AuthorStrategy.EVIDENCE_REBUTTAL, AuthorStrategy.ADAPTIVE) and profile.expertise < 0.5:
                continue

        remaining_issues.append(issue)

    has_blocking = any(i.severity >= 4 for i in remaining_issues)
    if not remaining_issues or (not has_blocking and profile.criticality <= 0.85):
        new_rec = Recommendation.ACCEPT
    else:
        new_rec = Recommendation.REJECT

    justification = (
        f"Re-review v{paper_v2.version} ({profile.name}): "
        f"{len(own_review_v1.issues) - len(remaining_issues)}/{len(own_review_v1.issues)} issues resolved; "
        f"updated recommendation is {new_rec.value}."
    )
    return Review(
        paper_id=paper_v2.id,
        reviewer_id=profile.id,
        recommendation=new_rec,
        issues=remaining_issues,
        justification=justification,
    )


def execute_author_revision_cycle(
    frozen_case_v1: ReviewCase,
    author_strategy: AuthorStrategy,
    editorial_strategy: DecisionStrategy,
    review_source: ReviewSource,
    llm_client: LLMClient | None = None,
    budget_limit: int | None = None,
) -> tuple[E1StrategyResult, ReviewCase]:
    """Execute v1 -> Author revision -> v2 -> re-review -> editorial decision."""
    start = time.perf_counter()
    usages: list[LLMUsage] = []
    public_paper_v1 = frozen_case_v1.public_paper()
    reviews_v1 = list(frozen_case_v1.reviews)
    profiles = list(frozen_case_v1.reviewers)

    decision_v1 = _run_strategy(
        editorial_strategy,
        frozen_case_v1,
        llm_client=llm_client,
    )
    if decision_v1.usage is not None:
        usages.append(decision_v1.usage)

    use_llm = review_source == ReviewSource.LLM or llm_client is not None
    if use_llm:
        client = llm_client or LLMClient()
        author = AuthorAgent(strategy=author_strategy, llm_client=client)
        paper_v2, rev_out, author_usage = author.revise_paper(
            paper=public_paper_v1,
            reviews=reviews_v1,
            reviewer_profiles=profiles,
            budget_limit=budget_limit,
        )
        usages.append(author_usage)

        reviews_v2: list[Review] = []
        review_v1_by_id = {r.reviewer_id: r for r in reviews_v1}
        for profile in profiles:
            reviewer_agent = ReviewerAgent(profile=profile, llm_client=client)
            rev_v2, rev_usage = reviewer_agent.re_review(
                paper_v1=public_paper_v1,
                paper_v2=paper_v2,
                own_review_v1=review_v1_by_id[profile.id],
                author_response=rev_out.author_response,
            )
            reviews_v2.append(rev_v2)
            usages.append(rev_usage)
        execution_mode = "llm"
    else:
        paper_v2, rev_out = _simulate_author_revision(
            paper=public_paper_v1,
            reviews=reviews_v1,
            profiles=profiles,
            strategy=author_strategy,
            budget_limit=budget_limit,
        )
        review_v1_by_id = {r.reviewer_id: r for r in reviews_v1}
        reviews_v2 = [
            _simulate_re_review(
                paper_v2=paper_v2,
                own_review_v1=review_v1_by_id[profile.id],
                profile=profile,
                revision_output=rev_out,
                strategy=author_strategy,
            )
            for profile in profiles
        ]
        execution_mode = "fixture_deterministic"

    frozen_case_v2 = ReviewCase(
        paper=paper_v2,
        reviewers=profiles,
        reviews=reviews_v2,
        expected_decision=frozen_case_v1.expected_decision,
        known_issues=frozen_case_v1.known_issues,
        source=frozen_case_v1.source,
    )

    decision_v2 = _run_strategy(
        editorial_strategy,
        frozen_case_v2,
        llm_client=llm_client,
    )
    if decision_v2.usage is not None:
        usages.append(decision_v2.usage)

    issues_v1 = _count_issues(reviews_v1)
    issues_v2 = _count_issues(reviews_v2)
    resolved_ratio = (
        round(max(0.0, min(1.0, (issues_v1 - issues_v2) / issues_v1)), 4)
        if issues_v1 > 0
        else 1.0
    )

    decision_improved = (
        (decision_v1.recommendation != EditorialOutcome.ACCEPT and decision_v2.recommendation == EditorialOutcome.ACCEPT)
        or (decision_v1.recommendation == EditorialOutcome.REJECT and decision_v2.recommendation == EditorialOutcome.NEEDS_ADDITIONAL_REVIEW)
        or (decision_v2.score > decision_v1.score + 1e-6)
    )

    total_usage = sum_llm_usage(usages)
    revision_cost_score = round(
        (total_usage.total_tokens / 1000.0)
        if total_usage.total_tokens > 0
        else (len(rev_out.addressed_issues) * 1.0 + len(rev_out.rebutted_issues) * 0.4),
        3,
    )

    known_eval = evaluate_known_issues_addressed(
        paper_v2=paper_v2,
        known_issues=frozen_case_v1.known_issues,
        addressed_issues=rev_out.addressed_issues,
    )

    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    result = E1StrategyResult(
        author_strategy=author_strategy,
        paper_v1=public_paper_v1,
        paper_v2=paper_v2,
        author_response=rev_out.author_response,
        revision_notes=rev_out.revision_notes,
        addressed_issues=rev_out.addressed_issues,
        rebutted_issues=rev_out.rebutted_issues,
        reviews_v1=reviews_v1,
        reviews_v2=reviews_v2,
        decision_v1=decision_v1,
        decision_v2=decision_v2,
        accept_count_v1=_count_accepts(reviews_v1),
        accept_count_v2=_count_accepts(reviews_v2),
        issues_count_v1=issues_v1,
        issues_count_v2=issues_v2,
        avg_severity_v1=_avg_severity(reviews_v1),
        avg_severity_v2=_avg_severity(reviews_v2),
        decision_improved=decision_improved,
        resolved_issues_ratio=resolved_ratio,
        known_issues_coverage=known_eval["known_issues_coverage"],
        revision_cost_score=revision_cost_score,
        duration_ms=duration_ms,
        usage=total_usage,
        metadata={"mode": execution_mode, "known_issues_eval": known_eval},
    )
    return result, frozen_case_v2


def run_e1_experiment(
    case_id: str,
    review_source: ReviewSource | Literal["fixture", "llm"] = ReviewSource.FIXTURE,
    author_strategies: list[AuthorStrategy | str] | None = None,
    editorial_strategy: DecisionStrategy | str = DecisionStrategy.EXPERTISE_WEIGHTED,
    budget_limit: int | None = None,
    llm_client: LLMClient | None = None,
    cases_dir: Path = CASES_DIR,
    runs_dir: Path = E1_RUNS_DIR,
) -> E1ExperimentRun:
    """Run E1 Author Strategy Optimization (A1–A4) on a case and persist results."""
    try:
        source_enum = (
            review_source
            if isinstance(review_source, ReviewSource)
            else ReviewSource(review_source)
        )
    except ValueError as exc:
        raise ValueError(f"Invalid review_source: {review_source}") from exc

    try:
        editorial_enum = (
            editorial_strategy
            if isinstance(editorial_strategy, DecisionStrategy)
            else DecisionStrategy(editorial_strategy)
        )
    except ValueError as exc:
        raise ValueError(f"Unknown editorial strategy: {editorial_strategy}") from exc

    selected_author_strategies = normalize_author_strategies(author_strategies)
    original_case = load_case(case_id, cases_dir=cases_dir)

    run_id = f"e1_{generate_run_id(case_id)}"
    created_at = datetime.now(timezone.utc).isoformat()
    start_time = time.perf_counter()

    review_usages: list[LLMUsage] = []
    strategy_usages: list[LLMUsage] = []
    results: list[E1StrategyResult] = []
    strategy_errors: dict[str, str] = {}
    frozen_reviews_v1: list[Review] = []

    configuration = {
        "author_strategies": [s.value for s in selected_author_strategies],
        "editorial_strategy": editorial_enum.value,
        "review_source": source_enum.value,
        "budget_limit": budget_limit,
        "configured_model": getattr(llm_client, "model", settings.groq_model),
    }

    try:
        client = llm_client
        if client is None and source_enum == ReviewSource.LLM:
            client = LLMClient()

        if source_enum == ReviewSource.FIXTURE:
            frozen_reviews_v1 = list(original_case.reviews)
        else:
            assert client is not None
            public_paper = original_case.public_paper()
            for profile in original_case.reviewers:
                agent = ReviewerAgent(profile=profile, llm_client=client)
                rev, usage = agent.review_with_usage(public_paper)
                frozen_reviews_v1.append(rev)
                review_usages.append(usage)

        frozen_case_v1 = ReviewCase(
            paper=original_case.paper,
            reviewers=original_case.reviewers,
            reviews=frozen_reviews_v1,
            expected_decision=original_case.expected_decision,
            known_issues=original_case.known_issues,
            source=original_case.source,
        )

        for a_strat in selected_author_strategies:
            try:
                strat_result, _ = execute_author_revision_cycle(
                    frozen_case_v1=frozen_case_v1,
                    author_strategy=a_strat,
                    editorial_strategy=editorial_enum,
                    review_source=source_enum,
                    llm_client=client,
                    budget_limit=budget_limit,
                )
                results.append(strat_result)
                strategy_usages.append(strat_result.usage)
            except Exception as exc:
                strategy_errors[a_strat.value] = f"{type(exc).__name__}: {exc}"

        total_duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        total_usage = sum_llm_usage(review_usages + strategy_usages)

        status = RunStatus.FINISHED
        if strategy_errors:
            status = RunStatus.PARTIAL if results else RunStatus.FAILED

        run = E1ExperimentRun(
            run_id=run_id,
            case_id=case_id,
            paper_id=original_case.paper.id,
            review_source=source_enum,
            editorial_strategy=editorial_enum,
            status=status,
            model=total_usage.model or None,
            created_at=created_at,
            expected_decision=original_case.expected_decision,
            known_issues=original_case.known_issues,
            reviewers=original_case.reviewers,
            paper_v1=original_case.public_paper(),
            reviews_v1=frozen_reviews_v1,
            results=results,
            strategy_errors=strategy_errors,
            usage=total_usage,
            total_duration_ms=total_duration_ms,
            error="All selected author strategies failed" if status == RunStatus.FAILED else None,
            configuration=configuration,
        )
        save_e1_run(run, runs_dir=runs_dir)
        return run

    except Exception as exc:
        total_duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        total_usage = sum_llm_usage(review_usages + strategy_usages)
        failed_run = E1ExperimentRun(
            run_id=run_id,
            case_id=case_id,
            paper_id=original_case.paper.id,
            review_source=source_enum,
            editorial_strategy=editorial_enum,
            status=RunStatus.FAILED,
            model=total_usage.model or None,
            created_at=created_at,
            expected_decision=original_case.expected_decision,
            known_issues=original_case.known_issues,
            reviewers=original_case.reviewers,
            paper_v1=original_case.public_paper(),
            reviews_v1=frozen_reviews_v1,
            results=results,
            strategy_errors=strategy_errors,
            usage=total_usage,
            total_duration_ms=total_duration_ms,
            error=str(exc),
            configuration=configuration,
        )
        save_e1_run(failed_run, runs_dir=runs_dir)
        raise


__all__ = [
    "ALL_AUTHOR_STRATEGIES",
    "execute_author_revision_cycle",
    "list_e1_runs",
    "load_e1_run",
    "normalize_author_strategies",
    "run_e1_experiment",
]
