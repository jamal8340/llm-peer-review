from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from peer_review.models import ReviewerSelection

from peer_review.e1_service import (
    list_e1_runs,
    load_e1_run,
    run_e1_experiment,
)
from peer_review.e3_service import (
    list_e3_runs,
    load_e3_run,
    run_e3_experiment,
)
from peer_review.fixtures import load_case
from peer_review.service import (
    get_runs_summary,
    list_cases,
    list_runs,
    load_run,
    run_e2_batch,
    run_e2_experiment,
)
from peer_review.shapley_analysis import reviewer_shapley_for_case

router = APIRouter(
    prefix="/api/peer-review",
    tags=["Peer Review"],
)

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


class CreateBatchRunRequest(BaseModel):
    case_ids: list[str] | None = None
    review_source: Literal["fixture", "llm"] = "fixture"
    strategies: list[str] | None = None
    n_runs: int = Field(default=1, ge=1, le=5)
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


class CreateE1RunRequest(BaseModel):
    case_id: str = "case_001"
    review_source: Literal["fixture", "llm"] = "fixture"
    author_strategies: list[str] | None = None
    editorial_strategy: str = "expertise_weighted"
    budget_limit: int | None = Field(default=None, ge=1, le=20)


class CreateE3RunRequest(BaseModel):
    case_ids: list[str] | None = None
    review_source: Literal["fixture", "llm"] = "fixture"
    author_strategies: list[str] | None = None
    editorial_strategies: list[str] | None = None
    repetitions: int = Field(default=1, ge=1, le=5)
    budget_limit: int | None = Field(default=None, ge=1, le=20)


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


@router.post("/runs/batch")
def create_peer_review_batch(request: CreateBatchRunRequest):
    try:
        return run_e2_batch(
            case_ids=request.case_ids,
            review_source=request.review_source,
            strategies=request.strategies,
            n_runs=request.n_runs,
            **request.model_dump(exclude_unset=True, exclude={"case_ids", "review_source", "strategies", "n_runs"}),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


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


@router.post("/e1/runs")
def create_e1_run(request: CreateE1RunRequest):
    try:
        run = run_e1_experiment(
            case_id=request.case_id,
            review_source=request.review_source,
            author_strategies=request.author_strategies,
            editorial_strategy=request.editorial_strategy,
            budget_limit=request.budget_limit,
        )
        return run.model_dump(mode="json")
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/e1/runs")
def get_e1_runs():
    return {"runs": list_e1_runs()}


@router.get("/e1/runs/{run_id}")
def get_e1_run(run_id: str):
    try:
        run = load_e1_run(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return run.model_dump(mode="json")


@router.post("/e3/runs")
def create_e3_run(request: CreateE3RunRequest):
    try:
        run = run_e3_experiment(
            case_ids=request.case_ids,
            review_source=request.review_source,
            author_strategies=request.author_strategies,
            editorial_strategies=request.editorial_strategies,
            repetitions=request.repetitions,
            budget_limit=request.budget_limit,
        )
        return run.model_dump(mode="json")
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/e3/runs")
def get_e3_runs():
    return {"runs": list_e3_runs()}


@router.get("/e3/runs/{run_id}")
def get_e3_run(run_id: str):
    try:
        run = load_e3_run(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return run.model_dump(mode="json")


@router.get("/shapley/{case_id}")
def get_case_shapley(case_id: str):
    try:
        case = load_case(case_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return reviewer_shapley_for_case(case)
