from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator


class Recommendation(str, Enum):
    ACCEPT = "accept"
    REJECT = "reject"


class EditorialOutcome(str, Enum):
    ACCEPT = "accept"
    REJECT = "reject"
    NEEDS_ADDITIONAL_REVIEW = "needs_additional_review"


class DecisionStrategy(str, Enum):
    MAJORITY = "majority"
    EXPERTISE_WEIGHTED = "expertise_weighted"
    REVIEWER_DISCUSSION = "reviewer_discussion"
    ADAPTIVE_EDITORIAL = "adaptive_editorial"


class Paper(BaseModel):
    id: str
    title: str
    abstract: str
    content: str = ""
    version: int = Field(default=1, ge=1)


class ReviewerProfile(BaseModel):
    id: str
    name: str
    expertise: float = Field(ge=0.0, le=1.0)
    criticality: float = Field(default=0.5, ge=0.0, le=1.0)
    agreeableness: float = Field(default=0.5, ge=0.0, le=1.0)
    dominance: float = Field(default=0.5, ge=0.0, le=1.0)


class ReviewIssue(BaseModel):
    description: str
    severity: int = Field(ge=1, le=5)
    justification: str = ""


class Review(BaseModel):
    paper_id: str
    reviewer_id: str
    recommendation: Recommendation
    issues: list[ReviewIssue] = Field(default_factory=list)
    justification: str = ""


class LLMUsage(BaseModel):
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    duration_ms: float = 0.0


class EditorialDecision(BaseModel):
    paper_id: str
    strategy: DecisionStrategy
    recommendation: EditorialOutcome
    justification: str
    score: float = Field(ge=0.0, le=1.0)
    duration_ms: float = 0.0
    usage: LLMUsage | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class StrategyResult(BaseModel):
    strategy: DecisionStrategy
    recommendation: EditorialOutcome
    correct: bool
    score: float = Field(ge=0.0, le=1.0)
    justification: str
    duration_ms: float = 0.0
    usage: LLMUsage | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExperimentRun(BaseModel):
    run_id: str
    case_id: str
    paper_id: str
    review_source: Literal["fixture", "llm"]
    status: Literal["completed", "failed"]
    expected_decision: Recommendation
    reviewers: list[ReviewerProfile] = Field(default_factory=list)
    reviews: list[Review] = Field(default_factory=list)
    results: list[StrategyResult] = Field(default_factory=list)
    total_duration_ms: float = 0.0
    total_usage: LLMUsage = Field(default_factory=LLMUsage)
    created_at: str
    error: str | None = None


class ReviewCase(BaseModel):
    paper: Paper
    reviewers: list[ReviewerProfile]
    reviews: list[Review]
    expected_decision: Recommendation

    @model_validator(mode="after")
    def validate_case(self):
        reviewer_ids = [reviewer.id for reviewer in self.reviewers]

        if len(reviewer_ids) != 3 or len(set(reviewer_ids)) != 3:
            raise ValueError("Wymagani są dokładnie 3 różni recenzenci")

        if len(self.reviews) != 3:
            raise ValueError("Wymagane są dokładnie 3 recenzje")

        review_ids = [review.reviewer_id for review in self.reviews]

        if set(review_ids) != set(reviewer_ids):
            raise ValueError("Każdy recenzent musi dostarczyć jedną recenzję")

        if len(set(review_ids)) != 3:
            raise ValueError("Recenzje nie mogą się powtarzać")

        if any(review.paper_id != self.paper.id for review in self.reviews):
            raise ValueError("Recenzje muszą dotyczyć tego samego artykułu")

        return self
