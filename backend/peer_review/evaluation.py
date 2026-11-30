import csv
from collections import defaultdict
from pathlib import Path

from peer_review.models import (
    EditorialDecision,
    EditorialOutcome,
    ExperimentRun,
    Recommendation,
    RunStatus,
    StrategyEvaluation,
)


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

    by_strategy: dict[str, dict[str, int]] = defaultdict(
        lambda: {
            "total": 0,
            "correct": 0,
            "false_accept": 0,
            "false_reject": 0,
            "unresolved": 0,
        }
    )

    for run in completed_runs:
        evals = run.evaluations or evaluate_decisions(
            run.decisions, run.expected_decision
        )
        for ev in evals:
            bucket = by_strategy[ev.strategy.value]
            bucket["total"] += 1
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
            "false_accept_rate": counts["false_accept"] / total if total else 0.0,
            "false_reject_rate": counts["false_reject"] / total if total else 0.0,
            "unresolved_rate": counts["unresolved"] / total if total else 0.0,
        }

    total_calls = sum(r.usage.calls for r in completed_runs)
    total_prompt_tokens = sum(r.usage.prompt_tokens for r in completed_runs)
    total_completion_tokens = sum(r.usage.completion_tokens for r in completed_runs)
    total_tokens = sum(r.usage.total_tokens for r in completed_runs)
    avg_duration_ms = (
        sum(r.usage.duration_ms for r in completed_runs) / len(completed_runs)
        if completed_runs
        else 0.0
    )

    return {
        "total_runs": len(runs),
        "completed_runs": len(completed_runs),
        "failed_runs": len(failed_runs),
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
        "calls",
        "prompt_tokens",
        "completion_tokens",
    ]

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()

        for run in runs:
            evals = run.evaluations or (
                evaluate_decisions(run.decisions, run.expected_decision)
                if run.status == RunStatus.FINISHED
                else []
            )
            for ev in evals:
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
                        "duration_ms": run.usage.duration_ms,
                        "calls": run.usage.calls,
                        "prompt_tokens": run.usage.prompt_tokens,
                        "completion_tokens": run.usage.completion_tokens,
                    }
                )

    return path
