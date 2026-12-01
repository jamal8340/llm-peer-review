"""Descriptive vote dynamics; alignment is not causal influence or proven conformity."""
from collections import Counter


def round_metrics(before, after, profiles):
    old = {r.reviewer_id: r.recommendation.value for r in before}
    new = {r.reviewer_id: r.recommendation.value for r in after}
    counts = Counter(old.values())
    majority = next((v for v, n in counts.items() if n > len(old)/2), None)
    changes = [{"reviewer_id": k, "from": v, "to": new[k]} for k,v in old.items() if v != new[k]]
    dominant = [p for p in profiles if p.dominance >= 0.8]
    alignment = []
    for p in dominant:
        eligible = [k for k in old if k != p.id and old[k] != old[p.id]]
        aligned = sum(new[k] == old[p.id] for k in eligible)
        alignment.append({"reviewer_id": p.id, "eligible": len(eligible), "aligned": aligned,
                          "rate": aligned/len(eligible) if eligible else None})
    eligible = [k for k,v in old.items() if majority is not None and v != majority]
    aligned = sum(new[k] == majority for k in eligible)
    return {"changed_votes": changes, "changed_count": len(changes),
            "stability": 1-len(changes)/len(old),
            "majority_before": majority, "majority_alignment_count": aligned,
            "majority_alignment_eligible": len(eligible),
            "majority_alignment_rate": aligned/len(eligible) if eligible else None,
            "dominant_alignment": alignment,
            "issues_before": sum(len(r.issues) for r in before),
            "issues_after": sum(len(r.issues) for r in after)}


def scenario_profiles(case, scenario):
    """Change only R3 profiles, not frozen reviews or reference labels."""
    if scenario == "natural":
        return case.reviewers
    if scenario not in {"neutral_minority", "dominant_minority"}:
        raise ValueError("Unknown discussion_scenario")
    counts = Counter(r.recommendation for r in case.reviews)
    minority = next((v for v,n in counts.items() if 0 < n < len(case.reviews)/2), None)
    if minority is None:
        raise ValueError("Minority scenario requires an initial strict minority")
    target = min(r.reviewer_id for r in case.reviews if r.recommendation == minority)
    # Matched scenarios vary just the target's dominance. All other traits stay fixed.
    return [p.model_copy(update={"dominance": 0.95 if p.id == target and scenario == "dominant_minority" else 0.5}) for p in case.reviewers]
