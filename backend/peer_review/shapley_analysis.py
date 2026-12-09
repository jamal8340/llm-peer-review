import math
import random
from itertools import combinations
from typing import Any, Callable

from peer_review.models import (
    AuthorStrategy,
    DecisionStrategy,
    E3CellResult,
    EditorialOutcome,
    Recommendation,
    ReviewCase,
)
from peer_review.strategies.editorial import expertise_weighted


def exact_shapley_values(
    players: list[str],
    value_fn: Callable[[frozenset[str]], float],
) -> dict[str, float]:
    """
    Compute exact Shapley values for all players over 2^N coalitions.
    Suitable for N <= 10 (for peer review panels N = 3..8 this is instantaneous).
    """
    n = len(players)
    if n == 0:
        return {}

    # Cache coalition values
    cache: dict[frozenset[str], float] = {}

    def v(coalition: frozenset[str]) -> float:
        if coalition not in cache:
            cache[coalition] = float(value_fn(coalition))
        return cache[coalition]

    fact_n = math.factorial(n)
    shapley: dict[str, float] = {}

    for player in players:
        others = [p for p in players if p != player]
        total = 0.0
        for size in range(n):
            weight = math.factorial(size) * math.factorial(n - size - 1) / fact_n
            for subset in combinations(others, size):
                s = frozenset(subset)
                marginal = v(s | {player}) - v(s)
                total += weight * marginal
        shapley[player] = round(total, 6)

    return shapley


def monte_carlo_shapley_values(
    players: list[str],
    value_fn: Callable[[frozenset[str]], float],
    n_samples: int = 200,
    seed: int = 42,
) -> dict[str, float]:
    """Approximate Shapley values via random permutation sampling (Monte Carlo)."""
    n = len(players)
    if n == 0:
        return {}

    rng = random.Random(seed)
    cache: dict[frozenset[str], float] = {}

    def v(coalition: frozenset[str]) -> float:
        if coalition not in cache:
            cache[coalition] = float(value_fn(coalition))
        return cache[coalition]

    totals = {p: 0.0 for p in players}
    perm = list(players)

    for _ in range(n_samples):
        rng.shuffle(perm)
        current: set[str] = set()
        prev_val = v(frozenset())
        for p in perm:
            current.add(p)
            new_val = v(frozenset(current))
            totals[p] += new_val - prev_val
            prev_val = new_val

    return {p: round(totals[p] / n_samples, 6) for p in players}


def reviewer_shapley_for_case(case: ReviewCase) -> dict[str, Any]:
    """
    Compute exact Shapley attribution for each reviewer in a ReviewCase on two value functions:
      1. decision_influence: impact on ACCEPT outcome (1.0 if ACCEPT, 0.5 if NEEDS_ADDITIONAL_REVIEW, 0.0 if REJECT).
      2. correctness_contribution: impact on matching expected_decision (1.0 if correct, 0.0 otherwise).
    """
    players = [r.id for r in case.reviewers]
    profile_by_id = {r.id: r for r in case.reviewers}
    review_by_id = {r.reviewer_id: r for r in case.reviews}

    def _subset_outcome(subset: frozenset[str]) -> EditorialOutcome | None:
        if not subset:
            return None
        sub_case = ReviewCase(
            paper=case.paper,
            reviewers=[profile_by_id[pid] for pid in players if pid in subset],
            reviews=[review_by_id[pid] for pid in players if pid in subset],
            expected_decision=case.expected_decision,
            known_issues=case.known_issues,
            source=case.source,
        )
        return expertise_weighted(sub_case).recommendation

    def decision_v(subset: frozenset[str]) -> float:
        out = _subset_outcome(subset)
        if out is None:
            return 0.5
        if out == EditorialOutcome.ACCEPT:
            return 1.0
        if out == EditorialOutcome.NEEDS_ADDITIONAL_REVIEW:
            return 0.5
        return 0.0

    def correctness_v(subset: frozenset[str]) -> float:
        out = _subset_outcome(subset)
        if out is None:
            return 0.0
        if out == EditorialOutcome.NEEDS_ADDITIONAL_REVIEW:
            return 0.0
        return 1.0 if out.value == case.expected_decision.value else 0.0

    dec_shap = exact_shapley_values(players, decision_v)
    corr_shap = exact_shapley_values(players, correctness_v)

    return {
        "paper_id": case.paper.id,
        "expected_decision": case.expected_decision.value,
        "reviewers": [
            {
                "reviewer_id": pid,
                "name": profile_by_id[pid].name,
                "expertise": profile_by_id[pid].expertise,
                "recommendation": review_by_id[pid].recommendation.value,
                "decision_influence": dec_shap[pid],
                "correctness_contribution": corr_shap[pid],
            }
            for pid in players
        ],
    }


def compute_marginal_attribution(matrix: list[E3CellResult]) -> dict[str, Any]:
    """
    Compute marginal gain of each (Author, Editorial) combination and each individual
    strategy relative to the baseline A1 (compliance) + R1 (majority), plus exact
    2-player Shapley decomposition (Author vs Editorial contribution) per cell.
    """
    valid = [c for c in matrix if c.error is None]
    if not valid:
        return {"baseline": None, "by_cell": [], "by_author": {}, "by_editorial": {}}

    cell_map = {(c.author_strategy, c.editorial_strategy): c for c in valid}
    baseline = cell_map.get((AuthorStrategy.COMPLIANCE, DecisionStrategy.MAJORITY)) or valid[0]

    by_cell: list[dict[str, Any]] = []
    author_deltas: dict[str, list[float]] = {}
    editorial_deltas: dict[str, list[float]] = {}

    for c in valid:
        d_acc = round(c.accuracy - baseline.accuracy, 4)
        d_res = round(c.resolved_issues_ratio - baseline.resolved_issues_ratio, 4)
        d_tok = c.total_tokens - baseline.total_tokens

        # 2-player exact Shapley decomposition of accuracy gain over baseline (A_base, R_base)
        base_a = baseline.author_strategy
        base_r = baseline.editorial_strategy
        v_00 = baseline.accuracy
        v_10 = cell_map.get((c.author_strategy, base_r), baseline).accuracy
        v_01 = cell_map.get((base_a, c.editorial_strategy), baseline).accuracy
        v_11 = c.accuracy
        shap_author = round(0.5 * ((v_10 - v_00) + (v_11 - v_01)), 4)
        shap_editorial = round(0.5 * ((v_01 - v_00) + (v_11 - v_10)), 4)

        by_cell.append({
            "author_strategy": c.author_strategy.value,
            "editorial_strategy": c.editorial_strategy.value,
            "delta_accuracy": d_acc,
            "delta_resolved_issues": d_res,
            "delta_tokens": d_tok,
            "shapley_author_accuracy": shap_author,
            "shapley_editorial_accuracy": shap_editorial,
        })
        author_deltas.setdefault(c.author_strategy.value, []).append(d_acc)
        editorial_deltas.setdefault(c.editorial_strategy.value, []).append(d_acc)

    return {
        "baseline": {
            "author_strategy": baseline.author_strategy.value,
            "editorial_strategy": baseline.editorial_strategy.value,
            "accuracy": baseline.accuracy,
            "resolved_issues_ratio": baseline.resolved_issues_ratio,
            "total_tokens": baseline.total_tokens,
        },
        "by_cell": by_cell,
        "by_author": {
            k: round(sum(vals) / len(vals), 4) for k, vals in author_deltas.items()
        },
        "by_editorial": {
            k: round(sum(vals) / len(vals), 4) for k, vals in editorial_deltas.items()
        },
    }
