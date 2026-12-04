import pytest

from peer_review.fixtures import list_cases, load_all_cases, load_case
from peer_review.models import Recommendation


def test_list_and_load_all_eight_cases():
    case_ids = list_cases()
    assert len(case_ids) == 8
    assert case_ids[0] == "case_001"
    assert case_ids[-1] == "case_008"

    cases = load_all_cases()
    accept_count = sum(
        c.expected_decision == Recommendation.ACCEPT for c in cases.values()
    )
    reject_count = sum(
        c.expected_decision == Recommendation.REJECT for c in cases.values()
    )
    assert accept_count == 4
    assert reject_count == 4


def test_reject_cases_have_known_issues():
    for case_id, case in load_all_cases().items():
        if case.expected_decision == Recommendation.REJECT:
            assert len(case.known_issues) >= 1, (
                f"{case_id} powinno mieć zdefiniowane known_issues"
            )
        assert case.source == "synthetic"


def test_public_input_hides_ground_truth():
    case = load_case("case_001")
    public_input = case.public_review_input()

    assert "expected_decision" not in public_input
    assert "known_issues" not in public_input
    assert "reviews" not in public_input
    assert public_input["paper"]["id"] == "paper_001"
    assert len(public_input["reviewers"]) == 3

    paper_copy = case.public_paper()
    paper_copy.title = "Zmodyfikowany tytuł"
    assert case.paper.title != "Zmodyfikowany tytuł"


def test_load_case_rejects_path_traversal():
    with pytest.raises(ValueError):
        load_case("../case_001")

    with pytest.raises(ValueError):
        load_case("case_001.json")


def test_load_case_missing_raises_file_not_found():
    with pytest.raises(FileNotFoundError):
        load_case("case_999")
