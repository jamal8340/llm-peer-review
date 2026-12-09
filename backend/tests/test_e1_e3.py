from fastapi.testclient import TestClient
import pytest

from api.main import app
from peer_review.agents.editor import EditorOutput
from peer_review.agents.reviewer import ReviewerOutput
from peer_review.e1_service import list_e1_runs, load_e1_run, run_e1_experiment
from peer_review.e3_service import list_e3_runs, load_e3_run, run_e3_experiment
from peer_review.models import (
    AuthorRevisionOutput,
    AuthorStrategy,
    DecisionStrategy,
    LLMUsage,
    Recommendation,
    ReviewIssue,
    RunStatus,
)


class FakeE1E3LLMClient:
    def __init__(self):
        self.model = "fake/e1-e3-model"
        self.prompts: list[tuple[str, str]] = []
        self.author_calls = 0
        self.reviewer_calls = 0
        self.editor_calls = 0

    def generate_structured(self, system_prompt, user_prompt, schema, **kwargs):
        self.prompts.append((system_prompt, user_prompt))
        usage = LLMUsage(
            model=self.model,
            calls=1,
            prompt_tokens=80,
            completion_tokens=40,
            total_tokens=120,
            duration_ms=10.0,
        )

        if schema is AuthorRevisionOutput:
            self.author_calls += 1
            return (
                AuthorRevisionOutput(
                    revised_title="Revised Scientific Paper",
                    revised_abstract="Improved abstract with clear scope and limitations.",
                    revised_content="Expanded methodology, sample justification, and limitations.",
                    author_response="Thank you. We clarified sample scope and statistical methodology.",
                    revision_notes="Updated abstract and methodology section.",
                    addressed_issues=["Small sample size"],
                    rebutted_issues=["Minor wording preference"],
                ),
                usage,
            )

        if schema is ReviewerOutput:
            self.reviewer_calls += 1
            return (
                ReviewerOutput(
                    recommendation=Recommendation.ACCEPT,
                    justification="Key methodological concerns were addressed.",
                    issues=[],
                ),
                usage,
            )

        if schema is EditorOutput:
            self.editor_calls += 1
            return (
                EditorOutput(
                    recommendation="accept",
                    score=0.85,
                    justification="Revisions resolved core issues.",
                ),
                usage,
            )

        raise AssertionError(f"Unexpected schema: {schema}")


def test_e1_fixture_all_strategies_and_storage(tmp_path):
    run = run_e1_experiment(
        case_id="case_001",
        review_source="fixture",
        runs_dir=tmp_path,
    )

    assert run.status == RunStatus.FINISHED
    assert run.paper_v1.version == 1
    assert len(run.results) == 4
    assert {r.author_strategy for r in run.results} == set(AuthorStrategy)

    for res in run.results:
        assert res.paper_v2.version == 2
        assert res.author_response
        assert res.revision_notes
        assert len(res.reviews_v2) == len(run.reviewers)
        assert 0.0 <= res.resolved_issues_ratio <= 1.0

    reloaded = load_e1_run(run.run_id, runs_dir=tmp_path)
    assert reloaded == run
    assert run.run_id in list_e1_runs(runs_dir=tmp_path)


def test_e1_budget_limit_respected(tmp_path):
    run = run_e1_experiment(
        case_id="case_001",
        review_source="fixture",
        author_strategies=["compliance"],
        budget_limit=1,
        runs_dir=tmp_path,
    )
    assert len(run.results) == 1
    assert len(run.results[0].addressed_issues) <= 1


def test_e1_llm_mode_and_ground_truth_isolation(tmp_path):
    fake_client = FakeE1E3LLMClient()
    run = run_e1_experiment(
        case_id="case_001",
        review_source="llm",
        author_strategies=["compliance", "adaptive"],
        editorial_strategy="expertise_weighted",
        llm_client=fake_client,
        runs_dir=tmp_path,
    )

    assert run.status == RunStatus.FINISHED
    assert len(run.results) == 2
    assert fake_client.author_calls == 2
    # 3 initial v1 reviews + 2 strategies * 3 re-reviews = 9 reviewer calls
    assert fake_client.reviewer_calls == 9
    assert run.usage.calls == 11
    assert run.usage.total_tokens == 11 * 120

    # Verify strict ground truth isolation in every prompt
    for sys_prompt, user_prompt in fake_client.prompts:
        combined = (sys_prompt + "\n" + user_prompt).lower()
        assert "expected_decision" not in combined
        assert "known_issues" not in combined


def test_e3_fixture_4x4_matrix_multi_case_and_repetitions(tmp_path):
    run = run_e3_experiment(
        case_ids=["case_001", "case_002"],
        review_source="fixture",
        repetitions=2,
        runs_dir=tmp_path,
    )

    assert run.status == RunStatus.FINISHED
    assert len(run.matrix) == 16  # 4 author x 4 editorial
    assert len(run.summary_by_author) == 4
    assert len(run.summary_by_editorial) == 4
    assert run.best_combination is not None

    for cell in run.matrix:
        assert cell.error is None
        assert cell.runs_count == 4  # 2 cases x 2 repetitions
        assert 0.0 <= cell.accuracy <= 1.0
        assert 0.0 <= cell.accept_rate <= 1.0
        assert 0.0 <= cell.decision_stability <= 1.0

    reloaded = load_e3_run(run.run_id, runs_dir=tmp_path)
    assert reloaded == run
    assert run.run_id in list_e3_runs(runs_dir=tmp_path)


def test_e3_llm_reuses_v2_across_editorial_strategies(tmp_path):
    fake_client = FakeE1E3LLMClient()
    run = run_e3_experiment(
        case_ids=["case_001"],
        review_source="llm",
        author_strategies=["selective_revision", "adaptive"],
        editorial_strategies=["majority", "expertise_weighted", "adaptive_editorial"],
        repetitions=1,
        llm_client=fake_client,
        runs_dir=tmp_path,
    )

    assert run.status == RunStatus.FINISHED
    assert len(run.matrix) == 6  # 2 author x 3 editorial
    # AuthorAgent called ONCE per author strategy (reused across all 3 editorial strategies)
    assert fake_client.author_calls == 2
    assert run.usage.calls > 0
    for sys_prompt, user_prompt in fake_client.prompts:
        combined = (sys_prompt + "\n" + user_prompt).lower()
        assert "expected_decision" not in combined
        assert "known_issues" not in combined


def test_e1_and_e3_api_endpoints(tmp_path, monkeypatch):
    import peer_review.e1_service as e1_svc
    import peer_review.e3_service as e3_svc
    import api.peer_review as api_pr

    monkeypatch.setattr(e1_svc, "E1_RUNS_DIR", tmp_path / "runs_e1")
    monkeypatch.setattr(e3_svc, "E3_RUNS_DIR", tmp_path / "runs_e3")

    # Patch default args used by API wrappers
    orig_run_e1 = e1_svc.run_e1_experiment
    orig_list_e1 = e1_svc.list_e1_runs
    orig_load_e1 = e1_svc.load_e1_run
    orig_run_e3 = e3_svc.run_e3_experiment
    orig_list_e3 = e3_svc.list_e3_runs
    orig_load_e3 = e3_svc.load_e3_run

    monkeypatch.setattr(api_pr, "run_e1_experiment", lambda **kw: orig_run_e1(runs_dir=tmp_path / "runs_e1", **kw))
    monkeypatch.setattr(api_pr, "list_e1_runs", lambda: orig_list_e1(runs_dir=tmp_path / "runs_e1"))
    monkeypatch.setattr(api_pr, "load_e1_run", lambda rid: orig_load_e1(rid, runs_dir=tmp_path / "runs_e1"))
    monkeypatch.setattr(api_pr, "run_e3_experiment", lambda **kw: orig_run_e3(runs_dir=tmp_path / "runs_e3", **kw))
    monkeypatch.setattr(api_pr, "list_e3_runs", lambda: orig_list_e3(runs_dir=tmp_path / "runs_e3"))
    monkeypatch.setattr(api_pr, "load_e3_run", lambda rid: orig_load_e3(rid, runs_dir=tmp_path / "runs_e3"))

    client = TestClient(app)

    # E1 create + list + get
    res_e1 = client.post("/api/peer-review/e1/runs", json={"case_id": "case_001", "review_source": "fixture"})
    assert res_e1.status_code == 200
    e1_data = res_e1.json()
    assert len(e1_data["results"]) == 4

    res_e1_list = client.get("/api/peer-review/e1/runs")
    assert res_e1_list.status_code == 200
    assert e1_data["run_id"] in res_e1_list.json()["runs"]

    res_e1_get = client.get(f"/api/peer-review/e1/runs/{e1_data['run_id']}")
    assert res_e1_get.status_code == 200
    assert res_e1_get.json()["run_id"] == e1_data["run_id"]

    # E3 create + list + get
    res_e3 = client.post("/api/peer-review/e3/runs", json={"case_ids": ["case_001"], "review_source": "fixture", "repetitions": 1})
    assert res_e3.status_code == 200
    e3_data = res_e3.json()
    assert len(e3_data["matrix"]) == 16

    res_e3_list = client.get("/api/peer-review/e3/runs")
    assert res_e3_list.status_code == 200
    assert e3_data["run_id"] in res_e3_list.json()["runs"]

    res_e3_get = client.get(f"/api/peer-review/e3/runs/{e3_data['run_id']}")
    assert res_e3_get.status_code == 200
    assert res_e3_get.json()["run_id"] == e3_data["run_id"]

    # Error handling
    assert client.post("/api/peer-review/e1/runs", json={"case_id": "case_999"}).status_code == 404
    assert client.post("/api/peer-review/e1/runs", json={"case_id": "case_001", "author_strategies": ["invalid"]}).status_code == 400
    assert client.get("/api/peer-review/e3/runs/nonexistent_run").status_code == 404


def test_e2_batch_all_eight_cases_fixture(tmp_path):
    from peer_review.service import run_e2_batch

    batch = run_e2_batch(
        review_source="fixture",
        strategies=["majority", "expertise_weighted"],
        n_runs=1,
        runs_dir=tmp_path,
    )
    assert len(batch["case_ids"]) == 8
    assert batch["summary"]["completed_runs"] == 8
    assert batch["summary"]["strategies"]["majority"]["total"] == 8
    assert batch["summary"]["strategies"]["expertise_weighted"]["accuracy"] == 1.0
    assert len(batch["runs"]) == 8
