from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from peer_review.models import ReviewerSelection

from peer_review.engine import run_experiment
from peer_review.fixtures import load_case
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
    reviewer_selection: ReviewerSelection = ReviewerSelection.FIXED
    reviewer_count: int = Field(default=3, ge=1, le=8)
    selection_seed: int = 0
    dual_editor: bool = False
    max_extra_reviews: int = Field(default=1, ge=0, le=2)
    discussion_rounds: int = Field(default=1, ge=1, le=5)
    stop_on_stable: bool = False
    moderation: bool = False
    expose_dominance: bool = False
    discussion_scenario: Literal["natural", "neutral_minority", "dominant_minority"] = "natural"


@router.get("/cases")
def get_peer_review_cases():
    return {"cases": list_cases()}


@router.get("/cases/{case_id}")
def get_peer_review_case(case_id: str):
    """Preview for the human operator; never used as an agent prompt."""
    try:
        case = load_case(case_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"case_id": case_id, **case.model_dump(mode="json")}


@router.post("/runs")
def create_peer_review_run(request: CreateRunRequest):
    try:
        run = run_e2_experiment(
            case_id=request.case_id,
            review_source=request.review_source,
            strategies=request.strategies,
            **request.model_dump(exclude_unset=True, exclude={"case_id", "review_source", "strategies"}),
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
