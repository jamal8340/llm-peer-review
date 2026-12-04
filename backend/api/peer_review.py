from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from peer_review.service import run_e2_experiment
from peer_review.storage import list_cases, load_run

router = APIRouter(
    prefix="/api/peer-review",
    tags=["Peer Review"],
)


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


@router.get("/runs/{run_id}")
def get_peer_review_run(run_id: str):
    try:
        run = load_run(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if run is None:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
    return run.model_dump(mode="json")
