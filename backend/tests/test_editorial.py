import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from peer_review.agents.reviewer import ReviewerOutput
from peer_review.models import (
    DecisionStrategy,
    EditorialOutcome,
    LLMUsage,
    Recommendation,
    Review,
    ReviewCase,
    ReviewerProfile,
)
from peer_review.service import run_e2_experiment
from peer_review.storage import list_cases, load_case, load_run, save_run
from peer_review.strategies.editorial import (
    adaptive_editorial,
    expertise_weighted,
    majority_based,
    reviewer_discussion,
)


class _StubLLMClient:
    model = "stub-model"

    def __init__(self, flip_to: Recommendation = Recommendation.REJECT):
        self.flip_to = flip_to
        self.calls = 0

    def generate_structured(self, system_prompt, user_prompt, schema, **kwargs):
        self.calls += 1
        out = ReviewerOutput(
            recommendation=self.flip_to,
            justification="Revised after reading peer reviews.",
            issues=[],
        )
        usage = LLMUsage(
            model=self.model,
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
            duration_ms=12.5,
        )
        return out, usage


class TestEditorialStrategies(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.case = load_case("case_001")

    def test_majority_accepts(self):
        result = majority_based(self.case)
        self.assertEqual(result.recommendation, EditorialOutcome.ACCEPT)

    def test_weighted_rejects(self):
        result = expertise_weighted(self.case)
        self.assertEqual(result.recommendation, EditorialOutcome.REJECT)

    def test_scores(self):
        majority = majority_based(self.case)
        weighted = expertise_weighted(self.case)
        self.assertAlmostEqual(majority.score, 2 / 3)
        self.assertAlmostEqual(weighted.score, 0.8 / 1.7)

    def test_weighted_tie_needs_additional_review(self):
        tied_reviewers = [
            ReviewerProfile(id="r1", name="R1", expertise=0.8),
            ReviewerProfile(id="r2", name="R2", expertise=0.5),
            ReviewerProfile(id="r3", name="R3", expertise=0.3),
        ]
        tied_reviews = [
            Review(paper_id=self.case.paper.id, reviewer_id="r1", recommendation=Recommendation.REJECT),
            Review(paper_id=self.case.paper.id, reviewer_id="r2", recommendation=Recommendation.ACCEPT),
            Review(paper_id=self.case.paper.id, reviewer_id="r3", recommendation=Recommendation.ACCEPT),
        ]
        tied_case = ReviewCase(
            paper=self.case.paper,
            reviewers=tied_reviewers,
            reviews=tied_reviews,
            expected_decision=Recommendation.REJECT,
        )
        result = expertise_weighted(tied_case)
        self.assertEqual(result.recommendation, EditorialOutcome.NEEDS_ADDITIONAL_REVIEW)
        self.assertAlmostEqual(result.score, 0.5)

    def test_three_reviewers_required(self):
        invalid = self.case.model_dump()
        invalid["reviewers"] = invalid["reviewers"][:2]
        with self.assertRaises(ValueError):
            ReviewCase.model_validate(invalid)

    def test_expertise_out_of_range(self):
        with self.assertRaises(ValueError):
            ReviewerProfile(
                id="invalid",
                name="Invalid reviewer",
                expertise=1.5,
            )

    def test_r3_reviewer_discussion_with_stub_llm(self):
        stub = _StubLLMClient(flip_to=Recommendation.REJECT)
        result = reviewer_discussion(self.case, llm_client=stub)
        self.assertEqual(stub.calls, 3)
        self.assertEqual(result.strategy, DecisionStrategy.REVIEWER_DISCUSSION)
        self.assertEqual(result.recommendation, EditorialOutcome.REJECT)
        self.assertEqual(result.usage.total_tokens, 45)
        self.assertEqual(len(result.metadata["changed_votes"]), 2)

    def test_r4_adaptive_consensus_fast_path(self):
        unanimous_reviews = [
            Review(
                paper_id=self.case.paper.id,
                reviewer_id=r.id,
                recommendation=Recommendation.REJECT,
            )
            for r in self.case.reviewers
        ]
        unanimous_case = ReviewCase(
            paper=self.case.paper,
            reviewers=self.case.reviewers,
            reviews=unanimous_reviews,
            expected_decision=Recommendation.REJECT,
        )
        result = adaptive_editorial(unanimous_case, llm_client=None)
        self.assertEqual(result.strategy, DecisionStrategy.ADAPTIVE_EDITORIAL)
        self.assertEqual(result.recommendation, EditorialOutcome.REJECT)
        self.assertEqual(result.usage.total_tokens, 0)
        self.assertEqual(result.metadata["llm_calls"], 0)

    def test_storage_and_service_fixture_run(self):
        cases = list_cases()
        self.assertTrue(any(c["case_id"] == "case_001" for c in cases))

        with tempfile.TemporaryDirectory() as tmpdir:
            runs_dir = Path(tmpdir)
            with patch("peer_review.service.save_run", side_effect=lambda run: save_run(run, runs_dir=runs_dir)):
                run = run_e2_experiment(
                    case_id="case_001",
                    review_source="fixture",
                    strategies=[
                        DecisionStrategy.MAJORITY,
                        DecisionStrategy.EXPERTISE_WEIGHTED,
                    ],
                )
            loaded = load_run(run.run_id, runs_dir=runs_dir)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.run_id, run.run_id)
            self.assertEqual(loaded.status, "completed")
            by_strat = {r.strategy: r for r in loaded.results}
            self.assertFalse(by_strat[DecisionStrategy.MAJORITY].correct)
            self.assertTrue(by_strat[DecisionStrategy.EXPERTISE_WEIGHTED].correct)


if __name__ == "__main__":
    unittest.main()
