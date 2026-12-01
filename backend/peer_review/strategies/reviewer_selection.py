"""Deterministic selection policies; no reference labels or reviews as input."""
import random
from peer_review.models import Paper, ReviewerProfile, ReviewerSelection


def reviewer_pool() -> list[ReviewerProfile]:
    # Synthetic profiles, not measured expertise. Shared across all papers.
    specs = [
        ("methodologist", "Methodologist", .9, .8, {"methodology": .98, "statistics": .85}),
        ("statistician", "Statistician", .9, .7, {"statistics": .98, "methodology": .8}),
        ("education", "Education specialist", .8, .6, {"education": .98, "methodology": .7}),
        ("ml", "ML specialist", .85, .7, {"machine_learning": .98, "statistics": .7}),
        ("clinical", "Clinical specialist", .85, .7, {"medicine": .98, "health": .85}),
        ("hci", "HCI specialist", .8, .5, {"hci": .98, "methodology": .7}),
        ("health", "Public health specialist", .8, .6, {"health": .98, "statistics": .7}),
        ("generalist", "Generalist", .55, .4, {}),
    ]
    return [ReviewerProfile(id="pool_" + key, name=name, expertise=e,
            criticality=c, topic_expertise=topics,
            responsiveness=.7 if key == "generalist" else .5)
            for key, name, e, c, topics in specs]


def topic_score(profile: ReviewerProfile, paper: Paper) -> float:
    if not paper.topics:
        return profile.expertise
    return sum(profile.topic_expertise.get(t, 0.0) for t in paper.topics) / len(paper.topics)


def select_reviewers(paper: Paper, candidates: list[ReviewerProfile],
                     method: ReviewerSelection, count: int, seed: int = 0):
    if len({p.id for p in candidates}) != len(candidates):
        raise ValueError("Duplicate candidate IDs")
    if not 1 <= count <= len(candidates):
        raise ValueError("Reviewer count exceeds available pool or is zero")
    remaining = sorted(candidates, key=lambda p: p.id)
    selected, trace = [], []
    rng = random.Random(seed)
    coverage = {t: 0.0 for t in paper.topics}
    for _ in range(count):
        def gain(p):
            return sum(max(0.0, p.topic_expertise.get(t, 0.0) - coverage[t]) for t in coverage)
        if method == ReviewerSelection.RANDOM:
            chosen = rng.choice(remaining)
            reason = "Seeded random draw without replacement"
        elif method == ReviewerSelection.EXPERTISE:
            chosen = max(remaining, key=lambda p: (topic_score(p, paper), p.expertise))
            reason = "Highest mean topic expertise, then general expertise"
        elif method == ReviewerSelection.COMPLEMENTARY:
            chosen = max(remaining, key=lambda p: (gain(p), topic_score(p, paper), p.expertise))
            reason = "Highest marginal topic coverage, then topic/general expertise"
        else:
            raise ValueError("Fixed selection uses original case reviewers")
        trace.append({"reviewer_id": chosen.id, "reason": reason,
                      "topic_score": topic_score(chosen, paper), "coverage_gain": gain(chosen)})
        selected.append(chosen)
        remaining.remove(chosen)
        for t in coverage:
            coverage[t] = max(coverage[t], chosen.topic_expertise.get(t, 0.0))
    return selected, trace
