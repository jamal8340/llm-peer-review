import json
import re
from pathlib import Path

from peer_review.models import ReviewCase

CASES_DIR = Path(__file__).resolve().parent.parent / "data" / "cases"
_SAFE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")


def _validate_case_id(case_id: str) -> None:
    if not case_id or not _SAFE_ID_PATTERN.match(case_id):
        raise ValueError(f"Nieprawidłowy identyfikator przypadku: {case_id!r}")


def list_cases(cases_dir: Path = CASES_DIR) -> list[str]:
    if not cases_dir.is_dir():
        return []
    return sorted(p.stem for p in cases_dir.glob("*.json") if p.is_file())


def load_case(case_id: str, cases_dir: Path = CASES_DIR) -> ReviewCase:
    _validate_case_id(case_id)
    case_path = cases_dir / f"{case_id}.json"

    if not case_path.is_file():
        raise FileNotFoundError(f"Nie znaleziono przypadku testowego: {case_id}")

    with case_path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    return ReviewCase.model_validate(data)


def load_all_cases(cases_dir: Path = CASES_DIR) -> dict[str, ReviewCase]:
    return {
        case_id: load_case(case_id, cases_dir=cases_dir)
        for case_id in list_cases(cases_dir=cases_dir)
    }
