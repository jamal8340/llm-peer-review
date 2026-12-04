import pytest

from peer_review.models import (
    ExperimentRun,
    Recommendation,
    ReviewSource,
    RunStatus,
)
from peer_review.storage import generate_run_id, list_runs, load_run, save_run


def test_save_load_and_list_runs(tmp_path):
    run_id = generate_run_id("case_001")
    run = ExperimentRun(
        run_id=run_id,
        case_id="case_001",
        paper_id="paper_001",
        review_source=ReviewSource.FIXTURE,
        status=RunStatus.FINISHED,
        created_at="2026-11-23T20:00:00Z",
        expected_decision=Recommendation.REJECT,
        known_issues=["Mała próba badawcza."],
    )

    saved_path = save_run(run, runs_dir=tmp_path)
    assert saved_path.is_file()

    loaded = load_run(run_id, runs_dir=tmp_path)
    assert loaded == run
    assert list_runs(runs_dir=tmp_path) == [run_id]


def test_storage_rejects_unsafe_run_id(tmp_path):
    with pytest.raises(ValueError):
        load_run("../escape", runs_dir=tmp_path)

    with pytest.raises(ValueError):
        generate_run_id("bad/case")


def test_load_missing_run_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_run("nonexistent_run_123", runs_dir=tmp_path)
