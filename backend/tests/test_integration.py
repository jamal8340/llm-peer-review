from fastapi.testclient import TestClient
import pytest

from api.main import app
from peer_review.agents.editor import EditorOutput
from peer_review.agents.reviewer import ReviewerOutput
from peer_review.evaluation import summarize_runs
from peer_review.llm_client import LLMClientError
from peer_review.models import (
    DecisionStrategy,
    EditorialOutcome,
    LLMUsage,
    Recommendation,
    ReviewIssue,
    RunStatus,
)
from peer_review.service import list_cases, run_e2_experiment
from peer_review.storage import load_run


class FakeLLMClient:
    def __init__(self, fail: bool = False):
        self.model = "fake/test-model"
        self.fail = fail
        self.prompts: list[tuple[str, str]] = []

    def generate_structured(self, system_prompt, user_prompt, schema, **kwargs):
        self.prompts.append((system_prompt, user_prompt))
        if self.fail:
            raise LLMClientError("Simulated Groq failure")

        usage = LLMUsage(
            model=self.model,
            calls=1,
            prompt_tokens=100,
            completion_tokens=50,
            total_tokens=150,
            duration_ms=25.0,
        )

        if schema is ReviewerOutput:
            return (
                ReviewerOutput(
                    recommendation=Recommendation.REJECT,
                    justification="Sample size is far too small.",
                    issues=[
                        ReviewIssue(
                            description="Small sample size",
                            severity=5,
                            justification="Only 15 students surveyed.",
                        )
                    ],
                ),
                usage,
            )

        if schema is EditorOutput:
            return (
                EditorOutput(
                    recommendation="reject",
                    score=0.15,
                    justification="Methodological flaw outweighs positive comments.",
                ),
                usage,
            )

        raise AssertionError(f"Unexpected schema: {schema}")


def test_list_cases_returns_all_eight_cases():
    cases = list_cases()
    assert len(cases) == 8
    assert cases[0]["case_id"] == "case_001"
    assert cases[-1]["case_id"] == "case_008"
    assert all("title" in c and "expected_decision" in c for c in cases)


def test_run_e2_fixture_r1_r2_storage_and_evaluation(tmp_path):
    run = run_e2_experiment(
        case_id="case_001",
        review_source="fixture",
        strategies=["majority", "expertise_weighted"],
        runs_dir=tmp_path,
    )

    assert run.status == RunStatus.FINISHED
    assert run.expected_decision == Recommendation.REJECT
    assert len(run.reviewers) == 3
    assert len(run.reviews) == 3
    assert len(run.decisions) == 2
    assert len(run.evaluations) == 2
    assert len(run.results) == 2
    assert run.usage.calls == 0
    assert run.total_usage == run.usage

    by_strategy = {r.strategy: r for r in run.results}
    assert by_strategy[DecisionStrategy.MAJORITY].recommendation == EditorialOutcome.ACCEPT
    assert by_strategy[DecisionStrategy.MAJORITY].correct is False
    assert by_strategy[DecisionStrategy.MAJORITY].false_accept is True
    assert by_strategy[DecisionStrategy.EXPERTISE_WEIGHTED].recommendation == EditorialOutcome.REJECT
    assert by_strategy[DecisionStrategy.EXPERTISE_WEIGHTED].correct is True

    reloaded = load_run(run.run_id, runs_dir=tmp_path)
    assert reloaded == run

    summary = summarize_runs([reloaded])
    assert summary["completed_runs"] == 1
    assert summary["failed_runs"] == 0
    assert summary["strategies"]["majority"]["false_accept"] == 1
    assert summary["strategies"]["expertise_weighted"]["accuracy"] == 1.0


def test_run_e2_all_four_strategies_with_fake_llm(tmp_path):
    fake_client = FakeLLMClient()
    run = run_e2_experiment(
        case_id="case_001",
        review_source="fixture",
        strategies=None,  # all R1-R4
        llm_client=fake_client,
        runs_dir=tmp_path,
    )

    assert run.status == RunStatus.FINISHED
    assert run.model == "fake/test-model"
    assert len(run.results) == 4
    # R3 makes 3 reviewer calls + R4 makes 1 editor escalation call (since case_001 fixture disagrees 2 vs 1)
    assert run.usage.calls == 4
    assert run.usage.total_tokens == 600
    assert run.total_usage.total_tokens == 600

    by_strategy = {r.strategy: r for r in run.results}
    assert by_strategy[DecisionStrategy.REVIEWER_DISCUSSION].recommendation == EditorialOutcome.REJECT
    assert by_strategy[DecisionStrategy.REVIEWER_DISCUSSION].correct is True
    assert by_strategy[DecisionStrategy.ADAPTIVE_EDITORIAL].recommendation == EditorialOutcome.REJECT
    assert by_strategy[DecisionStrategy.ADAPTIVE_EDITORIAL].metadata["mode"] == "editor_escalation"
    assert by_strategy[DecisionStrategy.ADAPTIVE_EDITORIAL].metadata["llm_calls"] == 1

    # Ensure ground truth fields were never leaked into prompts
    for system_prompt, user_prompt in fake_client.prompts:
        assert "expected_decision" not in system_prompt
        assert "expected_decision" not in user_prompt
        assert "known_issues" not in user_prompt


def test_run_e2_llm_mode_unanimous_r4_fast_path(tmp_path):
    fake_client = FakeLLMClient()
    run = run_e2_experiment(
        case_id="case_001",
        review_source="llm",
        strategies=["majority", "adaptive_editorial"],
        llm_client=fake_client,
        runs_dir=tmp_path,
    )

    assert run.status == RunStatus.FINISHED
    # 3 reviewer calls, 0 editor calls because all 3 fake reviewers unanimously rejected
    assert run.usage.calls == 3
    by_strategy = {r.strategy: r for r in run.results}
    assert by_strategy[DecisionStrategy.ADAPTIVE_EDITORIAL].recommendation == EditorialOutcome.REJECT
    assert by_strategy[DecisionStrategy.ADAPTIVE_EDITORIAL].metadata["mode"] == "fast_path"
    assert by_strategy[DecisionStrategy.ADAPTIVE_EDITORIAL].metadata["llm_calls"] == 0


def test_run_e2_failure_is_persisted_with_failed_status(tmp_path):
    fake_client = FakeLLMClient(fail=True)
    with pytest.raises(LLMClientError):
        run_e2_experiment(
            case_id="case_001",
            review_source="llm",
            strategies=["majority"],
            llm_client=fake_client,
            runs_dir=tmp_path,
        )

    saved_files = list(tmp_path.glob("*.json"))
    assert len(saved_files) == 1
    failed = load_run(saved_files[0].stem, runs_dir=tmp_path)
    assert failed.status == RunStatus.FAILED
    assert failed.error and "Simulated Groq failure" in failed.error

    summary = summarize_runs([failed])
    assert summary["completed_runs"] == 0
    assert summary["failed_runs"] == 1


def test_api_peer_review_endpoints(tmp_path, monkeypatch):
    import api.peer_review as api_mod
    import peer_review.service as service_mod
    import peer_review.storage as storage_mod

    monkeypatch.setattr(storage_mod, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(service_mod, "RUNS_DIR", tmp_path)

    # Ensure default parameters pick up tmp_path cleanly via thin wrappers
    monkeypatch.setattr(
        api_mod,
        "run_e2_experiment",
        lambda case_id, review_source="fixture", strategies=None: service_mod.run_e2_experiment(
            case_id=case_id,
            review_source=review_source,
            strategies=strategies,
            runs_dir=tmp_path,
        ),
    )
    monkeypatch.setattr(
        api_mod,
        "load_run",
        lambda run_id: storage_mod.load_run(run_id, runs_dir=tmp_path),
    )
    monkeypatch.setattr(
        api_mod,
        "list_runs",
        lambda: storage_mod.list_runs(runs_dir=tmp_path),
    )
    monkeypatch.setattr(
        api_mod,
        "get_runs_summary",
        lambda: service_mod.get_runs_summary(runs_dir=tmp_path),
    )

    client = TestClient(app)

    cases_resp = client.get("/api/peer-review/cases")
    assert cases_resp.status_code == 200
    assert len(cases_resp.json()["cases"]) == 8

    create_resp = client.post(
        "/api/peer-review/runs",
        json={
            "case_id": "case_001",
            "review_source": "fixture",
            "strategies": ["majority", "expertise_weighted"],
        },
    )
    assert create_resp.status_code == 200
    payload = create_resp.json()
    run_id = payload["run_id"]
    assert payload["status"] == "finished"
    assert "total_usage" in payload
    assert "total_duration_ms" in payload
    assert len(payload["reviewers"]) == 3
    assert len(payload["results"]) == 2

    get_resp = client.get(f"/api/peer-review/runs/{run_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["run_id"] == run_id

    missing_resp = client.get("/api/peer-review/runs/does_not_exist_123")
    assert missing_resp.status_code == 404

    bad_id_resp = client.get("/api/peer-review/runs/bad%20id!")
    assert bad_id_resp.status_code == 400

    list_resp = client.get("/api/peer-review/runs")
    assert list_resp.status_code == 200
    assert run_id in list_resp.json()["runs"]

    summary_resp = client.get("/api/peer-review/summary")
    assert summary_resp.status_code == 200
    assert summary_resp.json()["completed_runs"] == 1
