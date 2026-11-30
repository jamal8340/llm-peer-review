import time

from peer_review.agents.editor import EditorAgent
from peer_review.agents.reviewer import ReviewerAgent
from peer_review.llm_client import LLMClient, sum_llm_usage
from peer_review.models import (
    DecisionStrategy,
    EditorialDecision,
    EditorialOutcome,
    LLMUsage,
    Recommendation,
    ReviewCase,
)

# Backwards-compatible aliases
ExtendedDecisionStrategy = DecisionStrategy
StrategyDecision = EditorialDecision


def _zero_usage() -> LLMUsage:
    return LLMUsage(
        model="",
        calls=0,
        prompt_tokens=0,
        completion_tokens=0,
        total_tokens=0,
        duration_ms=0.0,
    )


def majority_based(case: ReviewCase) -> EditorialDecision:
    start = time.perf_counter()
    accept_count = sum(
        review.recommendation == Recommendation.ACCEPT
        for review in case.reviews
    )
    reject_count = len(case.reviews) - accept_count

    if accept_count == reject_count:
        outcome = EditorialOutcome.NEEDS_ADDITIONAL_REVIEW
    elif accept_count > reject_count:
        outcome = EditorialOutcome.ACCEPT
    else:
        outcome = EditorialOutcome.REJECT

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    return EditorialDecision(
        paper_id=case.paper.id,
        strategy=DecisionStrategy.MAJORITY,
        recommendation=outcome,
        justification=(
            f"Majority vote: ACCEPT={accept_count}, "
            f"REJECT={reject_count}"
        ),
        score=accept_count / len(case.reviews),
        duration_ms=elapsed_ms,
        usage=_zero_usage(),
    )


def expertise_weighted(case: ReviewCase) -> EditorialDecision:
    start = time.perf_counter()
    expertise_by_id = {
        reviewer.id: reviewer.expertise
        for reviewer in case.reviewers
    }

    total_weight = sum(expertise_by_id.values())
    if total_weight <= 0:
        raise ValueError("At least one reviewer must have expertise > 0")

    accept_weight = sum(
        expertise_by_id[review.reviewer_id]
        for review in case.reviews
        if review.recommendation == Recommendation.ACCEPT
    )
    reject_weight = total_weight - accept_weight

    if abs(accept_weight - reject_weight) < 1e-9:
        outcome = EditorialOutcome.NEEDS_ADDITIONAL_REVIEW
    elif accept_weight > reject_weight:
        outcome = EditorialOutcome.ACCEPT
    else:
        outcome = EditorialOutcome.REJECT

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    return EditorialDecision(
        paper_id=case.paper.id,
        strategy=DecisionStrategy.EXPERTISE_WEIGHTED,
        recommendation=outcome,
        justification=(
            f"Weighted vote: ACCEPT={accept_weight:.2f}, "
            f"REJECT={reject_weight:.2f}"
        ),
        score=accept_weight / total_weight,
        duration_ms=elapsed_ms,
        usage=_zero_usage(),
    )


def reviewer_discussion(
    case: ReviewCase,
    llm_client: LLMClient | None = None,
) -> EditorialDecision:
    """R3: 1 discussion round where each reviewer sees anonymized peer reviews, then aggregates."""
    start = time.perf_counter()
    client = llm_client or LLMClient()
    reviews_by_id = {review.reviewer_id: review for review in case.reviews}

    revised_reviews = []
    usages: list[LLMUsage] = []
    changed_votes: list[dict[str, str]] = []

    for profile in case.reviewers:
        own_review = reviews_by_id[profile.id]
        peer_reviews = [
            review for review in case.reviews if review.reviewer_id != profile.id
        ]
        agent = ReviewerAgent(profile=profile, llm_client=client)
        revised, usage = agent.revise_review(
            paper=case.public_paper(),
            own_review=own_review,
            peer_reviews=peer_reviews,
        )
        revised_reviews.append(revised)
        usages.append(usage)

        if revised.recommendation != own_review.recommendation:
            changed_votes.append({
                "reviewer_id": profile.id,
                "from": own_review.recommendation.value,
                "to": revised.recommendation.value,
            })

    discussed_case = ReviewCase(
        paper=case.paper,
        reviewers=case.reviewers,
        reviews=revised_reviews,
        expected_decision=case.expected_decision,
        known_issues=case.known_issues,
        source=case.source,
    )
    aggregated = expertise_weighted(discussed_case)
    total_usage = sum_llm_usage(usages, model=client.model)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

    accept_count = sum(r.recommendation == Recommendation.ACCEPT for r in revised_reviews)
    reject_count = len(revised_reviews) - accept_count

    return EditorialDecision(
        paper_id=case.paper.id,
        strategy=DecisionStrategy.REVIEWER_DISCUSSION,
        recommendation=aggregated.recommendation,
        justification=(
            f"After 1 discussion round (changed_votes={len(changed_votes)}, "
            f"ACCEPT={accept_count}, REJECT={reject_count}): {aggregated.justification}"
        ),
        score=aggregated.score,
        duration_ms=elapsed_ms,
        usage=total_usage,
        metadata={
            "changed_votes": changed_votes,
            "revised_reviews": [r.model_dump(mode="json") for r in revised_reviews],
        },
    )


def adaptive_editorial(
    case: ReviewCase,
    llm_client: LLMClient | None = None,
) -> EditorialDecision:
    """R4: Fast decision on unanimous agreement (0 LLM calls); EditorAgent on disagreement/tie."""
    start = time.perf_counter()
    accept_count = sum(
        review.recommendation == Recommendation.ACCEPT
        for review in case.reviews
    )
    reject_count = len(case.reviews) - accept_count

    if accept_count == len(case.reviews):
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return EditorialDecision(
            paper_id=case.paper.id,
            strategy=DecisionStrategy.ADAPTIVE_EDITORIAL,
            recommendation=EditorialOutcome.ACCEPT,
            justification="Unanimous reviewer agreement (3/3 ACCEPT); fast-path decision (0 LLM calls).",
            score=1.0,
            duration_ms=elapsed_ms,
            usage=_zero_usage(),
            metadata={"mode": "fast_path", "llm_calls": 0},
        )

    if reject_count == len(case.reviews):
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return EditorialDecision(
            paper_id=case.paper.id,
            strategy=DecisionStrategy.ADAPTIVE_EDITORIAL,
            recommendation=EditorialOutcome.REJECT,
            justification="Unanimous reviewer agreement (3/3 REJECT); fast-path decision (0 LLM calls).",
            score=0.0,
            duration_ms=elapsed_ms,
            usage=_zero_usage(),
            metadata={"mode": "fast_path", "llm_calls": 0},
        )

    client = llm_client or LLMClient()
    editor = EditorAgent(llm_client=client)
    editor_out, usage = editor.decide(case)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

    return EditorialDecision(
        paper_id=case.paper.id,
        strategy=DecisionStrategy.ADAPTIVE_EDITORIAL,
        recommendation=EditorialOutcome(editor_out.recommendation),
        justification=editor_out.justification,
        score=editor_out.score,
        duration_ms=elapsed_ms,
        usage=usage,
        metadata={"mode": "editor_escalation", "llm_calls": usage.calls},
    )
