import csv
import re
from collections import defaultdict
from pathlib import Path

from peer_review.models import (
    EditorialDecision,
    EditorialOutcome,
    ExperimentRun,
    Paper,
    Recommendation,
    RunStatus,
    StrategyEvaluation,
)


def evaluate_known_issues_addressed(
    paper_v2: Paper,
    known_issues: list[str],
    addressed_issues: list[str] | None = None,
) -> dict:
    """
    Post-hoc evaluation checking how many reference known_issues are reflected in
    Paper v2 (abstract/content/revision_notes) or the author's addressed_issues list.
    Never exposed to any agent prompt.
    """
    if not known_issues:
        return {
            "known_issues_total": 0,
            "known_issues_addressed": 0,
            "known_issues_coverage": 1.0,
            "details": [],
        }

    corpus = " ".join([
        paper_v2.title or "",
        paper_v2.abstract or "",
        paper_v2.content or "",
        paper_v2.revision_notes or "",
        paper_v2.author_response or "",
        " ".join(addressed_issues or []),
    ]).lower()
    corpus_tokens = set(re.findall(r"[a-zA-ZąćęłńóśźżĄĆĘŁŃÓŚŹŻ0-9]{4,}", corpus))

    addressed_count = 0
    details = []
    for issue in known_issues:
        issue_tokens = set(re.findall(r"[a-zA-ZąćęłńóśźżĄĆĘŁŃÓŚŹŻ0-9]{4,}", issue.lower()))
        if not issue_tokens:
            matched = True
            overlap = 1.0
        else:
            common = issue_tokens & corpus_tokens
            overlap = len(common) / len(issue_tokens)
            matched = overlap >= 0.25 or (len(common) >= 2)
        if matched:
            addressed_count += 1
        details.append({
            "issue": issue,
            "addressed": matched,
            "token_overlap": round(overlap, 3),
        })

    return {
        "known_issues_total": len(known_issues),
        "known_issues_addressed": addressed_count,
        "known_issues_coverage": round(addressed_count / len(known_issues), 4),
        "details": details,
    }


def evaluate_decision(
    decision: EditorialDecision,
    expected_decision: Recommendation,
) -> StrategyEvaluation:
    unresolved = decision.recommendation == EditorialOutcome.NEEDS_ADDITIONAL_REVIEW
    correct = (not unresolved) and (
        decision.recommendation.value == expected_decision.value
    )
    false_accept = (
        decision.recommendation == EditorialOutcome.ACCEPT
        and expected_decision == Recommendation.REJECT
    )
    false_reject = (
        decision.recommendation == EditorialOutcome.REJECT
        and expected_decision == Recommendation.ACCEPT
    )

    return StrategyEvaluation(
        strategy=decision.strategy,
        decision=decision.recommendation,
        expected_decision=expected_decision,
        correct=correct,
        false_accept=false_accept,
        false_reject=false_reject,
        unresolved=unresolved,
    )


def evaluate_decisions(
    decisions: list[EditorialDecision],
    expected_decision: Recommendation,
) -> list[StrategyEvaluation]:
    return [
        evaluate_decision(decision, expected_decision)
        for decision in decisions
    ]


def summarize_runs(runs: list[ExperimentRun]) -> dict:
    completed_runs = [r for r in runs if r.status == RunStatus.FINISHED]
    failed_runs = [r for r in runs if r.status == RunStatus.FAILED]
    partial_runs = [r for r in runs if r.status == RunStatus.PARTIAL]
    evaluated_runs = completed_runs + partial_runs

    by_strategy: dict[str, dict[str, int]] = defaultdict(
        lambda: {
            "total": 0,
            "correct": 0,
            "false_accept": 0,
            "false_reject": 0,
            "unresolved": 0,
            "expected_accept": 0,
            "expected_reject": 0,
        }
    )

    for run in evaluated_runs:
        evals = run.evaluations or evaluate_decisions(
            run.decisions, run.expected_decision
        )
        for ev in evals:
            bucket = by_strategy[ev.strategy.value]
            bucket["total"] += 1
            bucket["expected_accept"] += int(ev.expected_decision == Recommendation.ACCEPT)
            bucket["expected_reject"] += int(ev.expected_decision == Recommendation.REJECT)
            bucket["correct"] += int(ev.correct)
            bucket["false_accept"] += int(ev.false_accept)
            bucket["false_reject"] += int(ev.false_reject)
            bucket["unresolved"] += int(ev.unresolved)

    strategies_summary = {}
    for strategy_name, counts in by_strategy.items():
        total = counts["total"]
        strategies_summary[strategy_name] = {
            **counts,
            "accuracy": counts["correct"] / total if total else 0.0,
            "false_accept_rate": (
                counts["false_accept"] / counts["expected_reject"]
                if counts["expected_reject"] else None
            ),
            "false_reject_rate": (
                counts["false_reject"] / counts["expected_accept"]
                if counts["expected_accept"] else None
            ),
            "unresolved_rate": counts["unresolved"] / total if total else 0.0,
        }

    total_calls = sum(r.usage.calls for r in evaluated_runs)
    total_prompt_tokens = sum(r.usage.prompt_tokens for r in evaluated_runs)
    total_completion_tokens = sum(r.usage.completion_tokens for r in evaluated_runs)
    total_tokens = sum(r.usage.total_tokens for r in evaluated_runs)
    avg_duration_ms = (
        sum(r.usage.duration_ms for r in evaluated_runs) / len(evaluated_runs)
        if evaluated_runs
        else 0.0
    )

    return {
        "total_runs": len(runs),
        "completed_runs": len(completed_runs),
        "failed_runs": len(failed_runs),
        "partial_runs": len(partial_runs),
        "strategy_failures": {
            name: sum(name in r.strategy_errors for r in runs)
            for name in sorted({name for r in runs for name in r.strategy_errors})
        },
        "strategies": strategies_summary,
        "usage": {
            "total_calls": total_calls,
            "total_prompt_tokens": total_prompt_tokens,
            "total_completion_tokens": total_completion_tokens,
            "total_tokens": total_tokens,
            "avg_duration_ms": avg_duration_ms,
        },
    }


def export_summary_csv(
    runs: list[ExperimentRun],
    output_path: str | Path,
) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "run_id",
        "case_id",
        "paper_id",
        "review_source",
        "status",
        "strategy",
        "decision",
        "expected_decision",
        "correct",
        "false_accept",
        "false_reject",
        "unresolved",
        "duration_ms",
        "llm_duration_ms",
        "calls",
        "prompt_tokens",
        "completion_tokens",
        "shared_review_calls",
        "shared_review_prompt_tokens",
        "shared_review_completion_tokens",
        "shared_review_duration_ms",
    ]

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()

        for run in runs:
            evals = run.evaluations or (
                evaluate_decisions(run.decisions, run.expected_decision)
                if run.status in (RunStatus.FINISHED, RunStatus.PARTIAL)
                else []
            )
            decisions_by_strategy = {d.strategy: d for d in run.decisions}
            for ev in evals:
                decision = decisions_by_strategy.get(ev.strategy)
                usage = decision.usage if decision else None
                shared = run.review_usage
                writer.writerow(
                    {
                        "run_id": run.run_id,
                        "case_id": run.case_id,
                        "paper_id": run.paper_id,
                        "review_source": run.review_source.value,
                        "status": run.status.value,
                        "strategy": ev.strategy.value,
                        "decision": ev.decision.value,
                        "expected_decision": ev.expected_decision.value,
                        "correct": ev.correct,
                        "false_accept": ev.false_accept,
                        "false_reject": ev.false_reject,
                        "unresolved": ev.unresolved,
                        "duration_ms": decision.duration_ms if decision else None,
                        "llm_duration_ms": usage.duration_ms if usage else None,
                        "calls": usage.calls if usage else None,
                        "prompt_tokens": usage.prompt_tokens if usage else None,
                        "completion_tokens": usage.completion_tokens if usage else None,
                        "shared_review_calls": shared.calls if shared else None,
                        "shared_review_prompt_tokens": shared.prompt_tokens if shared else None,
                        "shared_review_completion_tokens": shared.completion_tokens if shared else None,
                        "shared_review_duration_ms": shared.duration_ms if shared else None,
                    }
                )

    return path
