from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field, computed_field, model_validator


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


class RunStatus(str, Enum):
    CREATED = "created"
    REVIEWS_READY = "reviews_ready"
    EDITORIAL_DECISION = "editorial_decision"
    EVALUATED = "evaluated"
    FINISHED = "finished"
    PARTIAL = "partial"
    FAILED = "failed"


class ReviewSource(str, Enum):
    FIXTURE = "fixture"
    LLM = "llm"


class Paper(BaseModel):
    id: str
    title: str
    abstract: str
    content: str = ""
    version: int = Field(default=1, ge=1)
    topics: list[str] = Field(default_factory=list)


class ReviewerSelection(str, Enum):
    FIXED = "fixed"
    RANDOM = "random"
    EXPERTISE = "expertise"
    COMPLEMENTARY = "complementary"


class ReviewerProfile(BaseModel):
    id: str
    name: str
    expertise: float = Field(ge=0.0, le=1.0)
    criticality: float = Field(default=0.5, ge=0.0, le=1.0)
    agreeableness: float = Field(default=0.5, ge=0.0, le=1.0)
    dominance: float = Field(default=0.5, ge=0.0, le=1.0)
    responsiveness: float = Field(default=0.5, ge=0.0, le=1.0)
    topic_expertise: dict[str, float] = Field(default_factory=dict)
    goal: str = "Evaluate scientific validity fairly"

    @model_validator(mode="after")
    def validate_topics(self):
        if any(not 0 <= v <= 1 for v in self.topic_expertise.values()):
            raise ValueError("Topic expertise must be in [0, 1]")
        return self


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
    calls: int = Field(default=0, ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    duration_ms: float = Field(default=0.0, ge=0.0)

    @model_validator(mode="after")
    def sync_total_tokens(self):
        if self.total_tokens == 0 and (self.prompt_tokens > 0 or self.completion_tokens > 0):
            self.total_tokens = self.prompt_tokens + self.completion_tokens
        return self


class EditorialDecision(BaseModel):
    paper_id: str
    strategy: DecisionStrategy
    recommendation: EditorialOutcome
    justification: str
    score: float = Field(ge=0.0, le=1.0)
    duration_ms: float = Field(default=0.0, ge=0.0)
    usage: Optional[LLMUsage] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class StrategyEvaluation(BaseModel):
    strategy: DecisionStrategy
    decision: EditorialOutcome
    expected_decision: Recommendation
    correct: bool
    false_accept: bool
    false_reject: bool
    unresolved: bool


class StrategyResult(BaseModel):
    strategy: DecisionStrategy
    recommendation: EditorialOutcome
    correct: bool
    false_accept: bool = False
    false_reject: bool = False
    unresolved: bool = False
    score: float = Field(ge=0.0, le=1.0)
    justification: str
    duration_ms: float = Field(default=0.0, ge=0.0)
    usage: Optional[LLMUsage] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExperimentRun(BaseModel):
    run_id: str
    case_id: str
    paper_id: str
    review_source: ReviewSource
    status: RunStatus
    model: Optional[str] = None
    created_at: str
    expected_decision: Recommendation
    known_issues: list[str] = Field(default_factory=list)
    reviewers: list[ReviewerProfile] = Field(default_factory=list)
    reviews: list[Review] = Field(default_factory=list)
    decisions: list[EditorialDecision] = Field(default_factory=list)
    evaluations: list[StrategyEvaluation] = Field(default_factory=list)
    results: list[StrategyResult] = Field(default_factory=list)
    usage: LLMUsage = Field(default_factory=LLMUsage)
    total_duration_ms: float = Field(default=0.0, ge=0.0)
    error: Optional[str] = None
    strategy_errors: dict[str, str] = Field(default_factory=dict)
    configuration: dict[str, Any] = Field(default_factory=dict)
    paper_snapshot: Optional[Paper] = None
    review_usage: Optional[LLMUsage] = None

    @computed_field
    @property
    def total_usage(self) -> LLMUsage:
        return self.usage


class ReviewCase(BaseModel):
    paper: Paper
    reviewers: list[ReviewerProfile]
    reviews: list[Review]
    expected_decision: Recommendation
    known_issues: list[str] = Field(default_factory=list)
    source: str = "synthetic"

    def public_paper(self) -> Paper:
        """Zwraca kopię artykułu bez żadnych etykiet referencyjnych."""
        return self.paper.model_copy(deep=True)

    def public_review_input(self) -> dict:
        """Zwraca wyłącznie dane widoczne dla recenzentów (bez ground truth)."""
        return {
            "paper": self.paper.model_dump(mode="json"),
            "reviewers": [r.model_dump(mode="json") for r in self.reviewers],
        }

    @model_validator(mode="after")
    def validate_case(self):
        reviewer_ids = [reviewer.id for reviewer in self.reviewers]

        if not reviewer_ids or len(set(reviewer_ids)) != len(reviewer_ids):
            raise ValueError("Wymagany co najmniej jeden recenzent; identyfikatory muszą być unikalne")

        if len(self.reviews) != len(reviewer_ids):
            raise ValueError("Liczba recenzji musi odpowiadać liczbie recenzentów")

        review_ids = [review.reviewer_id for review in self.reviews]

        if set(review_ids) != set(reviewer_ids):
            raise ValueError("Każdy recenzent musi dostarczyć jedną recenzję")

        if len(set(review_ids)) != len(review_ids):
            raise ValueError("Recenzje nie mogą się powtarzać")

        if any(review.paper_id != self.paper.id for review in self.reviews):
            raise ValueError("Recenzje muszą dotyczyć tego samego artykułu")

        return self
