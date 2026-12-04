// Reconstruct the vote arithmetic from saved inputs, never from current fixtures.
export function voteBreakdown(reviews, profiles, weighted = false) {
  if (!Array.isArray(reviews) || !reviews.length) return null
  const weights = new Map((profiles || []).map(p => [p.id, p.expertise]))
  const rows = reviews.map(r => ({ id: r.reviewer_id, vote: r.recommendation, weight: weighted ? weights.get(r.reviewer_id) : 1 }))
  if (rows.some(r => !['accept', 'reject'].includes(r.vote) || !Number.isFinite(r.weight) || r.weight < 0)) return null
  return { rows, accept: rows.filter(r => r.vote === 'accept').reduce((s,r) => s+r.weight, 0), reject: rows.filter(r => r.vote === 'reject').reduce((s,r) => s+r.weight, 0) }
}
