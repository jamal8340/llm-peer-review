import json
import re
from pathlib import Path
from typing import Any

from peer_review.models import ExperimentRun, ReviewCase

CASES_DIR = Path(__file__).resolve().parent.parent / "data" / "cases"
RUNS_DIR = Path(__file__).resolve().parent.parent / "data" / "runs"
_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


def _validate_id(value: str, label: str) -> str:
    if not _SAFE_ID_RE.match(value):
        raise ValueError(f"Invalid {label}: {value}")
    return value


def list_cases(cases_dir: Path | None = None) -> list[dict[str, Any]]:
    directory = cases_dir or CASES_DIR
    if not directory.is_dir():
        return []
    cases: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        case = ReviewCase.model_validate(data)
        cases.append({
            "case_id": path.stem,
            "paper_id": case.paper.id,
            "title": case.paper.title,
            "expected_decision": case.expected_decision.value,
            "reviewers_count": len(case.reviewers),
        })
    return cases


def load_case(case_id: str, cases_dir: Path | None = None) -> ReviewCase:
    _validate_id(case_id, "case_id")
    directory = cases_dir or CASES_DIR
    path = directory / f"{case_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"Case '{case_id}' not found")
    data = json.loads(path.read_text(encoding="utf-8"))
    return ReviewCase.model_validate(data)


def save_run(run: ExperimentRun, runs_dir: Path | None = None) -> Path:
    _validate_id(run.run_id, "run_id")
    directory = runs_dir or RUNS_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{run.run_id}.json"
    path.write_text(
        json.dumps(run.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def load_run(run_id: str, runs_dir: Path | None = None) -> ExperimentRun | None:
    _validate_id(run_id, "run_id")
    directory = runs_dir or RUNS_DIR
    path = directory / f"{run_id}.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return ExperimentRun.model_validate(data)
