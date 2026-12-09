"""Regression tests for the shared E1/E2/E3 technical foundation."""
import csv

import pytest
from pydantic import ValidationError

from peer_review.evaluation import evaluate_decisions, export_summary_csv, summarize_runs
from peer_review.fixtures import load_case
from peer_review.models import (
    DecisionStrategy,
    EditorialDecision,
    EditorialOutcome,
    ExperimentRun,
    LLMUsage,
    Recommendation,
    ReviewCase,
    ReviewSource,
    RunStatus,
)
from peer_review.service import run_e2_experiment
from peer_review.storage import load_run
from peer_review.strategies.editorial import adaptive_editorial, expertise_weighted, majority_based
from tests.test_integration import FakeLLMClient


@pytest.mark.parametrize("count", [1, 2, 4, 5])
def test_variable_reviewer_count(count):
    case = load_case("case_001")
    data = case.model_dump()
    while len(data["reviewers"]) < count:
        idx = len(data["reviewers"])
        reviewer = dict(data["reviewers"][0], id=f"extra_{idx}")
        review = dict(data["reviews"][0], reviewer_id=reviewer["id"])
        data["reviewers"].append(reviewer)
        data["reviews"].append(review)
    data["reviewers"] = data["reviewers"][:count]
    data["reviews"] = data["reviews"][:count]
    validated = ReviewCase.model_validate(data)
    assert len(validated.reviews) == count
    assert 0 <= majority_based(validated).score <= 1
    assert 0 <= expertise_weighted(validated).score <= 1

    for review in data["reviews"]:
        review["recommendation"] = "reject"
    unanimous = ReviewCase.model_validate(data)
    decision = adaptive_editorial(unanimous)
    assert decision.recommendation == EditorialOutcome.REJECT
    assert f"{count}/{count} REJECT" in decision.justification
    assert decision.usage.calls == 0


@pytest.mark.parametrize("invalid", ["empty", "duplicate_profiles", "duplicate_reviews", "unknown_id", "wrong_paper", "missing_review"])
def test_invalid_panel_is_rejected(invalid):
    data = load_case("case_001").model_dump()
    if invalid == "empty":
        data["reviewers"] = data["reviews"] = []
    elif invalid == "duplicate_profiles":
        data["reviewers"][1]["id"] = data["reviewers"][0]["id"]
    elif invalid == "duplicate_reviews":
        data["reviews"][1] = data["reviews"][0]
    elif invalid == "unknown_id":
        data["reviews"][0]["reviewer_id"] = "unknown"
    elif invalid == "wrong_paper":
        data["reviews"][0]["paper_id"] = "wrong"
    else:
        data["reviews"].pop()
    with pytest.raises(ValidationError):
        ReviewCase.model_validate(data)


def test_majority_tie_on_even_panel():
    data = load_case("case_001").model_dump()
    data["reviewers"] = data["reviewers"][:2]
    data["reviews"] = data["reviews"][:2]
    data["reviews"][0]["recommendation"] = "accept"
    data["reviews"][1]["recommendation"] = "reject"
    result = majority_based(ReviewCase.model_validate(data))
    assert result.recommendation == EditorialOutcome.NEEDS_ADDITIONAL_REVIEW
    assert result.score == 0.5


def test_strategy_failure_does_not_stop_later_strategies(tmp_path):
    run = run_e2_experiment(
        "case_001", strategies=["majority", "reviewer_discussion", "expertise_weighted"],
        llm_client=FakeLLMClient(fail=True), runs_dir=tmp_path,
    )
    assert run.status == RunStatus.PARTIAL
    assert [r.strategy for r in run.results] == [DecisionStrategy.MAJORITY, DecisionStrategy.EXPERTISE_WEIGHTED]
    assert "Simulated Groq failure" in run.strategy_errors["reviewer_discussion"]
    assert load_run(run.run_id, runs_dir=tmp_path) == run
    summary = summarize_runs([run])
    assert summary["partial_runs"] == 1
    assert summary["failed_runs"] == 0
    assert summary["strategy_failures"] == {"reviewer_discussion": 1}
    assert summary["strategies"]["expertise_weighted"]["accuracy"] == 1.0


def test_all_selected_strategies_fail(tmp_path):
    run = run_e2_experiment(
        "case_001", strategies=["reviewer_discussion", "adaptive_editorial"],
        llm_client=FakeLLMClient(fail=True), runs_dir=tmp_path,
    )
    assert run.status == RunStatus.FAILED
    assert not run.results
    assert set(run.strategy_errors) == {"reviewer_discussion", "adaptive_editorial"}
    assert load_run(run.run_id, runs_dir=tmp_path) == run
    assert summarize_runs([run])["failed_runs"] == 1


def test_missing_groq_configuration_does_not_block_fixture_baselines(tmp_path, monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "groq_api_key", "")
    run = run_e2_experiment("case_001", runs_dir=tmp_path)
    assert run.status == RunStatus.PARTIAL
    assert set(run.strategy_errors) == {"reviewer_discussion", "adaptive_editorial"}
    assert len(run.results) == 2


def test_config_snapshot_and_separated_costs(tmp_path):
    run = run_e2_experiment(
        "case_001", review_source="llm", strategies=["majority", "reviewer_discussion"],
        llm_client=FakeLLMClient(), runs_dir=tmp_path,
    )
    assert run.status == RunStatus.FINISHED
    assert run.configuration["configured_model"] == "fake/test-model"
    assert run.configuration["reviewer_count"] == 3
    assert run.configuration["strategies"] == ["majority", "reviewer_discussion"]
    assert len(run.configuration["source_sha256"]["agents/reviewer.py"]) == 64
    assert "api_key" not in str(run.configuration).lower()
    assert run.paper_snapshot == load_case("case_001").paper
    assert run.review_usage.calls == 3
    assert run.usage.calls == 6
    assert run.results[0].usage.calls == 0
    assert run.results[1].usage.calls == 3
    assert load_run(run.run_id, runs_dir=tmp_path) == run
    path = export_summary_csv([run], tmp_path / "costs.csv")
    with path.open(encoding="utf-8", newline="") as handle:
        rows = {r["strategy"]: r for r in csv.DictReader(handle)}
    assert rows["majority"]["calls"] == "0"
    assert rows["reviewer_discussion"]["calls"] == "3"
    assert all(r["shared_review_calls"] == "3" for r in rows.values())


def test_error_rate_denominators_and_undefined_class():
    def make_run(idx, expected, actual):
        d = EditorialDecision(
            paper_id=f"paper_{idx}", strategy=DecisionStrategy.MAJORITY,
            recommendation=actual, score=0.5, justification="test", usage=LLMUsage(),
        )
        return ExperimentRun(
            run_id=f"test_{idx}", case_id=f"case_{idx}", paper_id=d.paper_id,
            review_source=ReviewSource.FIXTURE, status=RunStatus.FINISHED,
            created_at="2026-11-30T00:00:00Z", expected_decision=expected,
            decisions=[d], evaluations=evaluate_decisions([d], expected),
        )
    runs = [
        make_run(1, Recommendation.REJECT, EditorialOutcome.ACCEPT),
        make_run(2, Recommendation.REJECT, EditorialOutcome.REJECT),
        make_run(3, Recommendation.ACCEPT, EditorialOutcome.REJECT),
        make_run(4, Recommendation.ACCEPT, EditorialOutcome.NEEDS_ADDITIONAL_REVIEW),
    ]
    row = summarize_runs(runs)["strategies"]["majority"]
    assert row["false_accept_rate"] == 0.5
    assert row["false_reject_rate"] == 0.5
    assert row["unresolved_rate"] == 0.25
    assert row["accuracy"] == 0.25
    assert summarize_runs(runs[:2])["strategies"]["majority"]["false_reject_rate"] is None


def test_old_run_without_new_fields_still_loads():
    run = ExperimentRun.model_validate({
        "run_id": "old", "case_id": "case_001", "paper_id": "paper_001",
        "review_source": "fixture", "status": "finished",
        "created_at": "2026-11-30T00:00:00Z", "expected_decision": "reject",
    })
    assert run.configuration == {}
    assert run.review_usage is None
    assert run.paper_snapshot is None
    assert run.strategy_errors == {}


def test_four_reviewer_panel_through_service(tmp_path):
    data = load_case("case_001").model_dump(mode="json")
    data["reviewers"].append(dict(data["reviewers"][0], id="extra_reviewer"))
    data["reviews"].append(dict(data["reviews"][0], reviewer_id="extra_reviewer"))
    case = ReviewCase.model_validate(data)
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir()
    (cases_dir / "case_four.json").write_text(case.model_dump_json(), encoding="utf-8")
    fake = FakeLLMClient()
    run = run_e2_experiment(
        "case_four", strategies=["majority", "expertise_weighted", "reviewer_discussion"],
        cases_dir=cases_dir, runs_dir=tmp_path / "runs", llm_client=fake,
    )
    assert run.status == RunStatus.FINISHED
    assert run.configuration["reviewer_count"] == 4
    assert len(run.reviews) == 4
    discussion = run.results[2]
    assert discussion.usage.calls == 4
    assert len(discussion.metadata["revised_reviews"]) == 4
    assert all("Peer Reviewer 3" in user for _, user in fake.prompts)
