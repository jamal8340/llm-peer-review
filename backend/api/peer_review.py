from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from peer_review.engine import run_experiment
from peer_review.service import (
    get_runs_summary,
    list_cases,
    list_runs,
    load_run,
    run_e2_experiment,
)

router = APIRouter(
    prefix="/api/peer-review",
    tags=["Peer Review"],
)

CASES_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "cases"
)


class RunExperimentRequest(BaseModel):
    case_id: str = "case_001"


class CreateRunRequest(BaseModel):
    case_id: str = "case_001"
    review_source: Literal["fixture", "llm"] = "fixture"
    strategies: list[str] | None = None


@router.get("/cases")
def get_peer_review_cases():
    return {"cases": list_cases()}


@router.post("/runs")
def create_peer_review_run(request: CreateRunRequest):
    try:
        run = run_e2_experiment(
            case_id=request.case_id,
            review_source=request.review_source,
            strategies=request.strategies,
        )
        return run.model_dump(mode="json")
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/runs")
def get_peer_review_runs():
    return {"runs": list_runs()}


@router.get("/summary")
def get_peer_review_summary():
    return get_runs_summary()


@router.get("/runs/{run_id}")
def get_peer_review_run(run_id: str):
    try:
        run = load_run(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return run.model_dump(mode="json")


@router.post("/experiments/run")
def run_peer_review_experiment(request: RunExperimentRequest):
    # Zachowane dla wstecznej kompatybilności z POC.
    if request.case_id != "case_001":
        raise HTTPException(
            status_code=404,
            detail="Nieznany przypadek testowy",
        )

    case_path = CASES_DIR / "case_001.json"

    if not case_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Brak pliku case_001.json",
        )

    return run_experiment(case_path)
