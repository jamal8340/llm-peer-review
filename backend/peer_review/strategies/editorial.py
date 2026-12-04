import time

from peer_review.agents.associate_editor import AssociateEditorAgent
from peer_review.agents.editor_in_chief import EditorInChiefAgent
from peer_review.strategies.reviewer_selection import reviewer_pool
from peer_review.models import ReviewerSelection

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
    discussion_rounds: int = 1,
    stop_on_stable: bool = False,
    moderation: bool = False,
    expose_dominance: bool = False,
    discussion_scenario: str = "natural",
) -> EditorialDecision:
    """Synchronous rounds: all reviewers see the same previous snapshot."""
    from peer_review.discussion import round_metrics, scenario_profiles
    if not 1 <= discussion_rounds <= 5:
        raise ValueError("discussion_rounds must be 1..5")
    profiles = scenario_profiles(case, discussion_scenario)
    start = time.perf_counter()
    client = llm_client or LLMClient()
    current = list(case.reviews)
    usages = []
    history = []
    stop_reason = "round_limit"
    cues = {p.id: p.dominance for p in profiles} if expose_dominance else None
    initial_decision = expertise_weighted(case)
    for number in range(1, discussion_rounds + 1):
        previous = {r.reviewer_id: r for r in current}
        intervention = AssociateEditorAgent().moderate(profiles, current, expose_dominance) if moderation else {"reasons": [], "guidance": ""}
        revised = []
        round_usage = []
        for profile in profiles:
            agent = ReviewerAgent(profile=profile, llm_client=client)
            review, usage = agent.revise_review(
                paper=case.public_paper(), own_review=previous[profile.id],
                peer_reviews=[r for r in current if r.reviewer_id != profile.id],
                moderation=intervention["guidance"], peer_dominance=cues,
            )
            revised.append(review)
            round_usage.append(usage)
        usages.extend(round_usage)
        metrics = round_metrics(current, revised, profiles)
        round_decision = expertise_weighted(case.model_copy(update={"reviews": revised}))
        metrics["weighted_decision"] = round_decision.recommendation.value
        metrics["weighted_correct"] = round_decision.recommendation.value == case.expected_decision.value
        history.append({"round": number, "reviews": [r.model_dump(mode="json") for r in revised],
                        "moderation": intervention, "metrics": metrics,
                        "usage": sum_llm_usage(round_usage).model_dump(mode="json")})
        current = revised
        if stop_on_stable and metrics["changed_count"] == 0:
            stop_reason = "stable_votes"
            break
    final_metrics = round_metrics(case.reviews, current, profiles)
    discussed_case = case.model_copy(update={"reviews": current})
    aggregated = expertise_weighted(discussed_case)
    return EditorialDecision(
        paper_id=case.paper.id, strategy=DecisionStrategy.REVIEWER_DISCUSSION,
        recommendation=aggregated.recommendation, score=aggregated.score,
        justification=f"After {len(history)} discussion round(s) (changed_votes={final_metrics['changed_count']}): {aggregated.justification}",
        duration_ms=round((time.perf_counter()-start)*1000, 2),
        usage=sum_llm_usage(usages, model=client.model),
        metadata={"changed_votes": final_metrics["changed_votes"],
                  "revised_reviews": [r.model_dump(mode="json") for r in current],
                  "round_history": history, "stop_reason": stop_reason,
                  "metrics": final_metrics,
                  "discussion_profiles": [p.model_dump(mode="json") for p in profiles],
                  "scenario": discussion_scenario,
                  "initial_weighted_decision": initial_decision.recommendation.value,
                  "initial_weighted_correct": initial_decision.recommendation.value == case.expected_decision.value,
                  "final_weighted_correct": aggregated.recommendation.value == case.expected_decision.value},
    )


def adaptive_editorial(
    case: ReviewCase,
    llm_client: LLMClient | None = None,
    dual_editor: bool = False,
    max_extra_reviews: int = 1,
) -> EditorialDecision:
    """R4: Fast path on unanimity; optional AE/EiC escalation on disagreement."""
    if not 0 <= max_extra_reviews <= 2:
        raise ValueError("max_extra_reviews must be 0..2")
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
            justification=f"Unanimous reviewer agreement ({accept_count}/{len(case.reviews)} ACCEPT); fast-path decision (0 LLM calls).",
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
            justification=f"Unanimous reviewer agreement ({reject_count}/{len(case.reviews)} REJECT); fast-path decision (0 LLM calls).",
            score=0.0,
            duration_ms=elapsed_ms,
            usage=_zero_usage(),
            metadata={"mode": "fast_path", "llm_calls": 0},
        )

    client = llm_client or LLMClient()
    if dual_editor:
        return _dual_editorial(case, client, start, max_extra_reviews)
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


def _dual_editorial(case, client, start, max_extra_reviews):
    ae = AssociateEditorAgent(client)
    eic = EditorInChiefAgent(client)
    paper = case.public_paper()
    profiles, reviews = list(case.reviewers), list(case.reviews)
    recommendation, usage = ae.recommend(paper, profiles, reviews)
    usages = [usage]
    history = [recommendation.model_dump(mode="json")]
    extra = []
    selection_trace = []
    for _ in range(max_extra_reviews):
        if recommendation.recommendation != "needs_additional_review":
            break
        candidates = [p for p in reviewer_pool() if p.id not in {r.id for r in profiles}]
        if not candidates:
            break
        selected, trace = ae.assign(paper, candidates, ReviewerSelection.EXPERTISE, 1)
        profile = selected[0]
        review, usage = ReviewerAgent(profile, client).review_with_usage(paper)
        usages.append(usage)
        profiles.append(profile)
        reviews.append(review)
        extra.append({"profile": profile.model_dump(mode="json"), "review": review.model_dump(mode="json")})
        selection_trace.extend(trace)
        recommendation, usage = ae.recommend(paper, profiles, reviews)
        usages.append(usage)
        history.append(recommendation.model_dump(mode="json"))
    final, usage = eic.decide(paper, profiles, reviews, recommendation)
    usages.append(usage)
    total = sum_llm_usage(usages)
    return EditorialDecision(paper_id=paper.id, strategy=DecisionStrategy.ADAPTIVE_EDITORIAL,
        recommendation=EditorialOutcome(final.recommendation), score=final.score,
        justification=final.justification, usage=total,
        duration_ms=round((time.perf_counter()-start)*1000, 2),
        metadata={"mode": "dual_editor", "llm_calls": total.calls,
                  "ae_history": history, "eic_decision": final.model_dump(mode="json"),
                  "extra_reviews": extra, "extra_selection": selection_trace,
                  "max_extra_reviews": max_extra_reviews})
