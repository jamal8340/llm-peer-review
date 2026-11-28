import json
from typing import Literal

from pydantic import BaseModel, Field

from peer_review.llm_client import LLMClient, LLMUsage
from peer_review.models import ReviewCase


class EditorOutput(BaseModel):
    recommendation: Literal["accept", "reject", "needs_additional_review"]
    score: float = Field(ge=0.0, le=1.0)
    justification: str


class EditorAgent:
    """Associate Editor / Editor-in-Chief agent for resolving reviewer disagreements (R4)."""

    def __init__(self, llm_client: LLMClient | None = None):
        self.llm_client = llm_client or LLMClient()

    def _system_prompt(self) -> str:
        return """
You are an experienced Associate Editor / Editor-in-Chief making a final editorial decision
when peer reviewers disagree or tie.

Guidelines:
- Read the paper's title, abstract, and content carefully.
- Inspect each reviewer's recommendation, justification, and listed issues (including severity 1-5).
- Weigh each reviewer's profile:
  * High expertise means their methodological/statistical critique carries greater weight.
  * High criticality or high dominance does not automatically mean correctness — check the actual evidence in the paper.
  * High agreeableness may lead to overly lenient recommendations despite real flaws.
- Choose "accept" or "reject" whenever the scientific evidence in the paper and reviews supports a clear decision.
- Choose "needs_additional_review" ONLY if the evidence is genuinely insufficient or irreconcilably inconclusive.
- Provide a numeric score in [0.0, 1.0] representing overall acceptance confidence (0.0 = strong reject, 1.0 = strong accept).

Return ONLY a valid JSON object:
{
  "recommendation": "accept | reject | needs_additional_review",
  "score": 0.0,
  "justification": "Clear editorial synthesis referencing paper evidence and reviewer expertise"
}

Do not add Markdown code fences or other text.
"""

    def decide(self, case: ReviewCase) -> tuple[EditorOutput, LLMUsage]:
        profiles_by_id = {r.id: r for r in case.reviewers}
        reviews_with_profiles = []
        for review in case.reviews:
            profile = profiles_by_id[review.reviewer_id]
            reviews_with_profiles.append({
                "reviewer": {
                    "id": profile.id,
                    "name": profile.name,
                    "expertise": profile.expertise,
                    "criticality": profile.criticality,
                    "agreeableness": profile.agreeableness,
                    "dominance": profile.dominance,
                },
                "recommendation": review.recommendation.value,
                "justification": review.justification,
                "issues": [issue.model_dump(mode="json") for issue in review.issues],
            })

        user_prompt = f"""
Make a final editorial decision for the following submission.

PAPER:
ID: {case.paper.id}
TITLE: {case.paper.title}
ABSTRACT: {case.paper.abstract}
CONTENT: {case.paper.content}

REVIEWS WITH REVIEWER PROFILES:
{json.dumps(reviews_with_profiles, ensure_ascii=False, indent=2)}

Return ONLY your editorial decision as JSON.
"""
        return self.llm_client.generate_structured(
            system_prompt=self._system_prompt(),
            user_prompt=user_prompt,
            schema=EditorOutput,
            temperature=0.2,
            max_tokens=1000,
        )
