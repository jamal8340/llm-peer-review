import csv

from peer_review.evaluation import (
    evaluate_decision,
    evaluate_decisions,
    export_summary_csv,
    summarize_runs,
)
from peer_review.models import (
    DecisionStrategy,
    EditorialDecision,
    EditorialOutcome,
    ExperimentRun,
    LLMUsage,
    Recommendation,
    ReviewSource,
    RunStatus,
)


def _make_decision(
    strategy: DecisionStrategy,
    outcome: EditorialOutcome,
    score: float = 0.5,
) -> EditorialDecision:
    return EditorialDecision(
        paper_id="paper_001",
        strategy=strategy,
        recommendation=outcome,
        justification="test",
        score=score,
    )


def test_evaluate_decision_all_outcomes():
    ev_ok = evaluate_decision(
        _make_decision(DecisionStrategy.EXPERTISE_WEIGHTED, EditorialOutcome.REJECT),
        Recommendation.REJECT,
    )
    assert ev_ok.correct is True
    assert ev_ok.false_accept is False
    assert ev_ok.false_reject is False
    assert ev_ok.unresolved is False

    ev_fa = evaluate_decision(
        _make_decision(DecisionStrategy.MAJORITY, EditorialOutcome.ACCEPT),
        Recommendation.REJECT,
    )
    assert ev_fa.correct is False
    assert ev_fa.false_accept is True
    assert ev_fa.false_reject is False
    assert ev_fa.unresolved is False

    ev_fr = evaluate_decision(
        _make_decision(DecisionStrategy.MAJORITY, EditorialOutcome.REJECT),
        Recommendation.ACCEPT,
    )
    assert ev_fr.correct is False
    assert ev_fr.false_accept is False
    assert ev_fr.false_reject is True
    assert ev_fr.unresolved is False

    ev_tie = evaluate_decision(
        _make_decision(
            DecisionStrategy.EXPERTISE_WEIGHTED,
            EditorialOutcome.NEEDS_ADDITIONAL_REVIEW,
        ),
        Recommendation.ACCEPT,
    )
    assert ev_tie.correct is False
    assert ev_tie.false_accept is False
    assert ev_tie.false_reject is False
    assert ev_tie.unresolved is True


def test_summarize_runs_excludes_failed_runs_and_exports_csv(tmp_path):
    d1 = [
        _make_decision(DecisionStrategy.MAJORITY, EditorialOutcome.ACCEPT, 0.67),
        _make_decision(DecisionStrategy.EXPERTISE_WEIGHTED, EditorialOutcome.REJECT, 0.47),
    ]
    run_ok = ExperimentRun(
        run_id="case_001_test_1",
        case_id="case_001",
        paper_id="paper_001",
        review_source=ReviewSource.FIXTURE,
        status=RunStatus.FINISHED,
        created_at="2026-11-23T20:00:00Z",
        expected_decision=Recommendation.REJECT,
        decisions=d1,
        evaluations=evaluate_decisions(d1, Recommendation.REJECT),
        usage=LLMUsage(calls=3, prompt_tokens=300, completion_tokens=150, duration_ms=1200.0),
    )

    run_failed = ExperimentRun(
        run_id="case_002_test_failed",
        case_id="case_002",
        paper_id="paper_002",
        review_source=ReviewSource.LLM,
        status=RunStatus.FAILED,
        created_at="2026-11-23T20:01:00Z",
        expected_decision=Recommendation.ACCEPT,
        error="Groq timeout",
    )

    summary = summarize_runs([run_ok, run_failed])
    assert summary["total_runs"] == 2
    assert summary["completed_runs"] == 1
    assert summary["failed_runs"] == 1
    assert summary["strategies"]["majority"]["accuracy"] == 0.0
    assert summary["strategies"]["majority"]["false_accept"] == 1
    assert summary["strategies"]["expertise_weighted"]["accuracy"] == 1.0
    assert summary["usage"]["total_calls"] == 3
    assert summary["usage"]["avg_duration_ms"] == 1200.0

    csv_path = export_summary_csv([run_ok, run_failed], tmp_path / "summary.csv")
    assert csv_path.is_file()
    with csv_path.open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    assert {r["strategy"] for r in rows} == {"majority", "expertise_weighted"}
