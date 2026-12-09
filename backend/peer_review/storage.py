import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from peer_review.models import E1ExperimentRun, E3ExperimentRun, ExperimentRun

RUNS_DIR = Path(__file__).resolve().parent.parent / "data" / "runs"
E1_RUNS_DIR = Path(__file__).resolve().parent.parent / "data" / "runs_e1"
E3_RUNS_DIR = Path(__file__).resolve().parent.parent / "data" / "runs_e3"
_SAFE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")


def _validate_run_id(run_id: str) -> None:
    if not run_id or not _SAFE_ID_PATTERN.match(run_id):
        raise ValueError(f"Nieprawidłowy identyfikator run_id: {run_id!r}")


def generate_run_id(case_id: str) -> str:
    if not case_id or not _SAFE_ID_PATTERN.match(case_id):
        raise ValueError(f"Nieprawidłowy identyfikator case_id: {case_id!r}")
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = uuid.uuid4().hex[:8]
    return f"{case_id}_{timestamp}_{suffix}"


def save_run(run: ExperimentRun, runs_dir: Path = RUNS_DIR) -> Path:
    _validate_run_id(run.run_id)
    runs_dir.mkdir(parents=True, exist_ok=True)
    run_path = runs_dir / f"{run.run_id}.json"

    with run_path.open("w", encoding="utf-8") as file:
        json.dump(run.model_dump(mode="json"), file, indent=2, ensure_ascii=False)

    return run_path


def load_run(run_id: str, runs_dir: Path = RUNS_DIR) -> ExperimentRun:
    _validate_run_id(run_id)
    run_path = runs_dir / f"{run_id}.json"

    if not run_path.is_file():
        raise FileNotFoundError(f"Nie znaleziono zapisanego przebiegu: {run_id}")

    with run_path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    return ExperimentRun.model_validate(data)


def list_runs(runs_dir: Path = RUNS_DIR) -> list[str]:
    if not runs_dir.is_dir():
        return []
    files = sorted(
        (p for p in runs_dir.glob("*.json") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return [p.stem for p in files]


def save_e1_run(run: E1ExperimentRun, runs_dir: Path = E1_RUNS_DIR) -> Path:
    _validate_run_id(run.run_id)
    runs_dir.mkdir(parents=True, exist_ok=True)
    run_path = runs_dir / f"{run.run_id}.json"

    with run_path.open("w", encoding="utf-8") as file:
        json.dump(run.model_dump(mode="json"), file, indent=2, ensure_ascii=False)

    return run_path


def load_e1_run(run_id: str, runs_dir: Path = E1_RUNS_DIR) -> E1ExperimentRun:
    _validate_run_id(run_id)
    run_path = runs_dir / f"{run_id}.json"

    if not run_path.is_file():
        raise FileNotFoundError(f"Nie znaleziono zapisanego przebiegu E1: {run_id}")

    with run_path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    return E1ExperimentRun.model_validate(data)


def list_e1_runs(runs_dir: Path = E1_RUNS_DIR) -> list[str]:
    return list_runs(runs_dir=runs_dir)


def save_e3_run(run: E3ExperimentRun, runs_dir: Path = E3_RUNS_DIR) -> Path:
    _validate_run_id(run.run_id)
    runs_dir.mkdir(parents=True, exist_ok=True)
    run_path = runs_dir / f"{run.run_id}.json"

    with run_path.open("w", encoding="utf-8") as file:
        json.dump(run.model_dump(mode="json"), file, indent=2, ensure_ascii=False)

    return run_path


def load_e3_run(run_id: str, runs_dir: Path = E3_RUNS_DIR) -> E3ExperimentRun:
    _validate_run_id(run_id)
    run_path = runs_dir / f"{run_id}.json"

    if not run_path.is_file():
        raise FileNotFoundError(f"Nie znaleziono zapisanego przebiegu E3: {run_id}")

    with run_path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    return E3ExperimentRun.model_validate(data)


def list_e3_runs(runs_dir: Path = E3_RUNS_DIR) -> list[str]:
    return list_runs(runs_dir=runs_dir)
