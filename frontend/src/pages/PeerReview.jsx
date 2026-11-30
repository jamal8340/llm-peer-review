import React, { useEffect, useState } from 'react'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

const STRATEGY_META = {
  majority: {
    code: 'R1',
    label: 'R1 – Majority-Based',
  },
  expertise_weighted: {
    code: 'R2',
    label: 'R2 – Expertise-Weighted',
  },
  reviewer_discussion: {
    code: 'R3',
    label: 'R3 – Reviewer Discussion',
  },
  adaptive_editorial: {
    code: 'R4',
    label: 'R4 – Adaptive Editorial',
  },
}

const ALL_STRATEGIES = Object.keys(STRATEGY_META)

export default function PeerReview() {
  const [cases, setCases] = useState([])
  const [caseId, setCaseId] = useState('case_001')
  const [reviewSource, setReviewSource] = useState('fixture')
  const [selectedStrategies, setSelectedStrategies] = useState(ALL_STRATEGIES)
  const [lookupRunId, setLookupRunId] = useState('')
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    let active = true
    async function fetchCases() {
      try {
        const res = await fetch(`${API_URL}/api/peer-review/cases`)
        if (!res.ok) return
        const data = await res.json()
        if (active && Array.isArray(data.cases) && data.cases.length > 0) {
          setCases(data.cases)
          setCaseId(data.cases[0].case_id)
        }
      } catch {
        // Fallback to default case_001 if backend is not yet reachable
      }
    }
    fetchCases()
    return () => {
      active = false
    }
  }, [])

  function toggleStrategy(strategy) {
    setSelectedStrategies((prev) =>
      prev.includes(strategy)
        ? prev.filter((item) => item !== strategy)
        : [...prev, strategy]
    )
  }

  async function runExperiment() {
    if (selectedStrategies.length === 0) {
      setError('Wybierz co najmniej jedną strategię.')
      return
    }

    setLoading(true)
    setError(null)
    setResult(null)

    try {
      const response = await fetch(`${API_URL}/api/peer-review/runs`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          case_id: caseId,
          review_source: reviewSource,
          strategies: selectedStrategies,
        }),
      })

      if (!response.ok) {
        const message = await response.text()
        throw new Error(`Błąd HTTP ${response.status}: ${message}`)
      }

      const data = await response.json()
      setResult(data)
      if (data.run_id) {
        setLookupRunId(data.run_id)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  async function fetchSavedRun(e) {
    e.preventDefault()
    const trimmed = lookupRunId.trim()
    if (!trimmed) return

    setLoading(true)
    setError(null)

    try {
      const response = await fetch(
        `${API_URL}/api/peer-review/runs/${encodeURIComponent(trimmed)}`
      )
      if (!response.ok) {
        const message = await response.text()
        throw new Error(`Błąd HTTP ${response.status}: ${message}`)
      }
      const data = await response.json()
      setResult(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  function downloadResults() {
    if (!result) return

    const content = JSON.stringify(result, null, 2)
    const blob = new Blob([content], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')

    link.href = url
    link.download = `peer_review_${result.run_id || result.case_id}.json`
    link.click()

    URL.revokeObjectURL(url)
  }

  function displayDecision(value) {
    if (value === 'accept') return 'ACCEPT'
    if (value === 'reject') return 'REJECT'
    if (value === 'needs_additional_review') return 'NEEDS ADDITIONAL REVIEW'
    return String(value || '').toUpperCase()
  }

  function decisionBadgeClass(value) {
    if (value === 'accept') return 'bg-green-500/20 text-green-400'
    if (value === 'reject') return 'bg-red-500/20 text-red-400'
    return 'bg-amber-500/20 text-amber-300'
  }

  const reviewersById = Object.fromEntries(
    (result?.reviewers || []).map((r) => [r.id, r])
  )

  return (
    <div className="h-full overflow-y-auto px-8 py-6 text-text">
      <div className="max-w-6xl mx-auto space-y-6">

        <div>
          <h1 className="text-2xl font-bold">Peer Review E2</h1>
          <p className="text-sm text-text-dim mt-1">
            E2 – Editorial Strategy Optimization (R1–R4)
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 rounded-xl border border-border bg-surface p-6 space-y-4">
            <h2 className="text-lg font-semibold">Konfiguracja eksperymentu</h2>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-medium mb-1">
                  Przypadek (case_id)
                </label>
                <select
                  value={caseId}
                  onChange={(e) => setCaseId(e.target.value)}
                  className="w-full rounded-lg border border-border bg-bg px-3 py-2 text-sm"
                >
                  {cases.length > 0 ? (
                    cases.map((c) => (
                      <option key={c.case_id} value={c.case_id}>
                        {c.case_id} – {c.title} ({c.expected_decision.toUpperCase()})
                      </option>
                    ))
                  ) : (
                    <option value="case_001">case_001</option>
                  )}
                </select>
              </div>

              <div>
                <label className="block text-sm font-medium mb-1">
                  Źródło recenzji
                </label>
                <div className="flex rounded-lg border border-border overflow-hidden">
                  {['fixture', 'llm'].map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => setReviewSource(mode)}
                      className={`flex-1 px-3 py-2 text-sm font-medium transition-colors ${
                        reviewSource === mode
                          ? 'bg-indigo-600 text-white'
                          : 'bg-bg text-text-dim hover:text-text'
                      }`}
                    >
                      {mode === 'fixture' ? 'Fixture (zamrożone)' : 'LLM (Groq)'}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <div>
              <label className="block text-sm font-medium mb-2">
                Strategie do uruchomienia
              </label>
              <div className="flex flex-wrap gap-2">
                {ALL_STRATEGIES.map((strategy) => {
                  const checked = selectedStrategies.includes(strategy)
                  return (
                    <button
                      key={strategy}
                      type="button"
                      onClick={() => toggleStrategy(strategy)}
                      className={`px-3 py-1.5 rounded-lg border text-xs font-medium transition-colors ${
                        checked
                          ? 'border-indigo-500 bg-indigo-500/20 text-indigo-300'
                          : 'border-border bg-bg text-text-dim'
                      }`}
                    >
                      {STRATEGY_META[strategy].label}
                    </button>
                  )
                })}
              </div>
            </div>

            <button
              onClick={runExperiment}
              disabled={loading}
              className="px-5 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white font-semibold text-sm transition-colors"
            >
              {loading ? 'Uruchamianie...' : '▶ Uruchom eksperyment'}
            </button>
          </div>

          <form
            onSubmit={fetchSavedRun}
            className="rounded-xl border border-border bg-surface p-6 space-y-4 flex flex-col justify-between"
          >
            <div className="space-y-3">
              <h2 className="text-lg font-semibold">Wczytaj zapisany run</h2>
              <p className="text-xs text-text-dim">
                Pobierz wyniki zapisanego eksperymentu po jego identyfikatorze (run_id).
              </p>
              <input
                type="text"
                value={lookupRunId}
                onChange={(e) => setLookupRunId(e.target.value)}
                placeholder="np. run_a1b2c3d4e5f6"
                className="w-full rounded-lg border border-border bg-bg px-3 py-2 text-sm"
              />
            </div>

            <button
              type="submit"
              disabled={loading || !lookupRunId.trim()}
              className="px-4 py-2 rounded-lg border border-border hover:bg-bg disabled:opacity-50 text-sm font-medium"
            >
              Pobierz run
            </button>
          </form>
        </div>

        {error && (
          <div className="rounded-xl border border-red-500 p-4 text-red-400">
            <strong>Wystąpił błąd:</strong>
            <p className="mt-1 text-sm">{error}</p>
          </div>
        )}

        {result && (
          <div className="space-y-6">

            <div className="rounded-xl border border-border bg-surface p-5">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h2 className="text-lg font-semibold">Wyniki eksperymentu</h2>
                  <p className="text-xs text-text-dim mt-1">
                    Run ID: <span className="font-mono">{result.run_id}</span> · Case:{' '}
                    {result.case_id} · Artykuł: {result.paper_id} · Tryb:{' '}
                    {result.review_source}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-4 text-sm">
                  <div>
                    <span className="text-text-dim">Decyzja referencyjna: </span>
                    <span className="font-semibold">
                      {displayDecision(result.expected_decision)}
                    </span>
                  </div>
                  <div>
                    <span className="text-text-dim">Czas całkowity: </span>
                    <span className="font-semibold">
                      {Number(result.total_duration_ms || 0).toFixed(1)} ms
                    </span>
                  </div>
                  <div>
                    <span className="text-text-dim">Tokeny łącznie: </span>
                    <span className="font-semibold">
                      {result.total_usage?.total_tokens ?? 0}
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-border bg-surface p-5 space-y-3">
              <h3 className="text-base font-semibold">
                Zamrożone recenzje ({result.reviews?.length || 0})
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm border-collapse">
                  <thead>
                    <tr className="border-b border-border text-text-dim">
                      <th className="py-2 pr-4">Recenzent</th>
                      <th className="py-2 pr-4">Ekspertyza</th>
                      <th className="py-2 pr-4">Rekomendacja</th>
                      <th className="py-2 pr-4">Uwagi</th>
                      <th className="py-2">Uzasadnienie</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(result.reviews || []).map((review) => {
                      const profile = reviewersById[review.reviewer_id]
                      const maxSeverity = review.issues?.length
                        ? Math.max(...review.issues.map((i) => i.severity))
                        : 0
                      return (
                        <tr
                          key={review.reviewer_id}
                          className="border-b border-border/50 align-top"
                        >
                          <td className="py-3 pr-4">
                            <div className="font-medium">
                              {profile?.name || review.reviewer_id}
                            </div>
                            <div className="text-xs text-text-dim font-mono">
                              {review.reviewer_id}
                            </div>
                          </td>
                          <td className="py-3 pr-4">
                            {profile ? profile.expertise.toFixed(2) : '–'}
                          </td>
                          <td className="py-3 pr-4">
                            <span
                              className={`inline-block px-2.5 py-0.5 rounded text-xs font-semibold ${decisionBadgeClass(
                                review.recommendation
                              )}`}
                            >
                              {displayDecision(review.recommendation)}
                            </span>
                          </td>
                          <td className="py-3 pr-4 text-xs text-text-dim">
                            {review.issues?.length || 0}
                            {maxSeverity > 0 ? ` (max sev ${maxSeverity})` : ''}
                          </td>
                          <td className="py-3 text-text-dim">
                            {review.justification}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {(result.results || []).map((item) => {
                const meta = STRATEGY_META[item.strategy] || {
                  label: item.strategy,
                }
                const tokens = item.usage?.total_tokens ?? 0
                return (
                  <div
                    key={item.strategy}
                    className="rounded-xl border border-border bg-surface p-5 space-y-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-medium text-text-dim">
                        {meta.label}
                      </p>
                      <span
                        className={
                          item.unresolved
                            ? 'inline-block px-2.5 py-0.5 rounded bg-amber-500/20 text-amber-300 text-xs font-medium'
                            : item.correct
                              ? 'inline-block px-2.5 py-0.5 rounded bg-green-500/20 text-green-400 text-xs font-medium'
                              : 'inline-block px-2.5 py-0.5 rounded bg-red-500/20 text-red-400 text-xs font-medium'
                        }
                      >
                        {item.unresolved
                          ? 'Wymaga dodatkowej recenzji'
                          : item.correct
                            ? 'Poprawna decyzja'
                            : 'Błędna decyzja'}
                      </span>
                    </div>

                    <h3 className="text-2xl font-bold">
                      {displayDecision(item.recommendation)}
                    </h3>

                    <div className="flex flex-wrap gap-4 text-xs text-text-dim">
                      <span>
                        <strong>Score:</strong> {(item.score * 100).toFixed(1)}%
                      </span>
                      <span>
                        <strong>Czas:</strong> {Number(item.duration_ms || 0).toFixed(1)} ms
                      </span>
                      <span>
                        <strong>Tokeny:</strong> {tokens}
                      </span>
                    </div>

                    <p className="text-sm text-text-dim">{item.justification}</p>
                  </div>
                )
              })}
            </div>

            <button
              onClick={downloadResults}
              className="px-4 py-2 rounded-lg border border-border hover:bg-surface text-sm"
            >
              ↓ Pobierz wyniki JSON
            </button>

          </div>
        )}

      </div>
    </div>
  )
}
