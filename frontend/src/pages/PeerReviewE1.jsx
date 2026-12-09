import React, { useEffect, useState } from 'react'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

const AUTHOR_STRATEGY_META = {
  compliance: { code: 'A1', label: 'A1 – Compliance (wszystkie uwagi)' },
  selective_revision: { code: 'A2', label: 'A2 – Selective Revision (sev >= 4)' },
  evidence_rebuttal: { code: 'A3', label: 'A3 – Evidence-Based Rebuttal' },
  adaptive: { code: 'A4', label: 'A4 – Adaptive Strategy' },
}

const EDITORIAL_OPTIONS = [
  { value: 'majority', label: 'R1 – Majority-Based' },
  { value: 'expertise_weighted', label: 'R2 – Expertise-Weighted' },
  { value: 'reviewer_discussion', label: 'R3 – Reviewer Discussion' },
  { value: 'adaptive_editorial', label: 'R4 – Adaptive Editorial' },
]

const ALL_AUTHOR_STRATEGIES = Object.keys(AUTHOR_STRATEGY_META)

function badgeClass(rec) {
  if (rec === 'accept') return 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
  if (rec === 'reject') return 'bg-rose-500/20 text-rose-300 border-rose-500/40'
  return 'bg-amber-500/20 text-amber-300 border-amber-500/40'
}

export default function PeerReviewE1() {
  const [cases, setCases] = useState([])
  const [caseId, setCaseId] = useState('case_001')
  const [reviewSource, setReviewSource] = useState('fixture')
  const [editorialStrategy, setEditorialStrategy] = useState('expertise_weighted')
  const [selectedStrategies, setSelectedStrategies] = useState(ALL_AUTHOR_STRATEGIES)
  const [budgetLimit, setBudgetLimit] = useState('')
  const [history, setHistory] = useState([])
  const [result, setResult] = useState(null)
  const [activeStrategy, setActiveStrategy] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    fetch(`${API_URL}/api/peer-review/cases`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.cases?.length) {
          setCases(data.cases)
          setCaseId(data.cases[0].case_id)
        }
      })
      .catch(() => {})
    refreshHistory()
  }, [])

  function refreshHistory() {
    fetch(`${API_URL}/api/peer-review/e1/runs`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.runs) setHistory(data.runs)
      })
      .catch(() => {})
  }

  function toggleStrategy(key) {
    setSelectedStrategies((prev) =>
      prev.includes(key) ? prev.filter((item) => item !== key) : [...prev, key]
    )
  }

  async function runExperiment() {
    if (selectedStrategies.length === 0) {
      setError('Wybierz co najmniej jedną strategię autora (A1–A4).')
      return
    }
    setLoading(true)
    setError(null)
    try {
      const payload = {
        case_id: caseId,
        review_source: reviewSource,
        author_strategies: selectedStrategies,
        editorial_strategy: editorialStrategy,
      }
      if (budgetLimit !== '' && Number(budgetLimit) >= 1) {
        payload.budget_limit = Number(budgetLimit)
      }
      const res = await fetch(`${API_URL}/api/peer-review/e1/runs`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      if (!res.ok) {
        throw new Error(`Błąd HTTP ${res.status}: ${await res.text()}`)
      }
      const data = await res.json()
      setResult(data)
      setActiveStrategy(data.results?.[0]?.author_strategy || null)
      refreshHistory()
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  async function loadSavedRun(runId) {
    if (!runId) return
    setLoading(true)
    setError(null)
    try {
      const res = await fetch(`${API_URL}/api/peer-review/e1/runs/${encodeURIComponent(runId)}`)
      if (!res.ok) throw new Error(`Błąd HTTP ${res.status}: ${await res.text()}`)
      const data = await res.json()
      setResult(data)
      setActiveStrategy(data.results?.[0]?.author_strategy || null)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  function downloadJson() {
    if (!result) return
    const blob = new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${result.run_id || 'e1_run'}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  const inspected = result?.results?.find((r) => r.author_strategy === activeStrategy) || result?.results?.[0]

  return (
    <div className="h-full overflow-y-auto px-8 py-6 text-text">
      <div className="max-w-6xl mx-auto space-y-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold">Peer Review E1 – Strategie Autora</h1>
            <p className="text-sm text-text-dim mt-1">
              E1 – Author Strategy Optimization (A1–A4): rewizja artykułu v1 → v2, rebuttal i ponowna ocena (re-review)
            </p>
          </div>
          {result && (
            <button
              type="button"
              onClick={downloadJson}
              className="px-3 py-2 rounded-lg border border-border bg-surface hover:bg-bg text-xs font-medium"
            >
              Eksportuj JSON
            </button>
          )}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 rounded-xl border border-border bg-surface p-6 space-y-4">
            <h2 className="text-lg font-semibold">Konfiguracja eksperymentu E1</h2>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-medium mb-1">Przypadek (case_id)</label>
                <select
                  value={caseId}
                  onChange={(e) => setCaseId(e.target.value)}
                  className="w-full rounded-lg border border-border bg-bg px-3 py-2 text-sm"
                >
                  {cases.length > 0 ? (
                    cases.map((c) => (
                      <option key={c.case_id} value={c.case_id}>
                        {c.case_id} – {c.title}
                      </option>
                    ))
                  ) : (
                    <option value="case_001">case_001</option>
                  )}
                </select>
              </div>

              <div>
                <label className="block text-sm font-medium mb-1">Tryb wykonania</label>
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
                      {mode === 'fixture' ? 'Fixture (offline)' : 'LLM (Groq)'}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block text-sm font-medium mb-1">Stała strategia redakcyjna</label>
                <select
                  value={editorialStrategy}
                  onChange={(e) => setEditorialStrategy(e.target.value)}
                  className="w-full rounded-lg border border-border bg-bg px-3 py-2 text-sm"
                >
                  {EDITORIAL_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-sm font-medium mb-1">
                  Budżet poprawek (opcjonalny limit uwag)
                </label>
                <input
                  type="number"
                  min={1}
                  max={20}
                  placeholder="bez limitu"
                  value={budgetLimit}
                  onChange={(e) => setBudgetLimit(e.target.value)}
                  className="w-full rounded-lg border border-border bg-bg px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div>
              <label className="block text-sm font-medium mb-2">Strategie autora (A1–A4)</label>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                {ALL_AUTHOR_STRATEGIES.map((key) => (
                  <label
                    key={key}
                    className="flex items-center gap-2 rounded-lg border border-border bg-bg px-3 py-2 text-sm cursor-pointer"
                  >
                    <input
                      type="checkbox"
                      checked={selectedStrategies.includes(key)}
                      onChange={() => toggleStrategy(key)}
                    />
                    <span>{AUTHOR_STRATEGY_META[key].label}</span>
                  </label>
                ))}
              </div>
            </div>

            <button
              type="button"
              disabled={loading}
              onClick={runExperiment}
              className="px-5 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-medium"
            >
              {loading ? 'Uruchamianie E1...' : 'Uruchom eksperyment E1 (v1 → v2)'}
            </button>

            {error && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
                {error}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-border bg-surface p-6 space-y-3">
            <h2 className="text-lg font-semibold">Historia uruchomień E1</h2>
            {history.length === 0 ? (
              <p className="text-xs text-text-dim">Brak zapisanych przebiegów E1.</p>
            ) : (
              <div className="space-y-1.5 max-h-64 overflow-y-auto">
                {history.map((runId) => (
                  <button
                    key={runId}
                    type="button"
                    onClick={() => loadSavedRun(runId)}
                    className={`w-full text-left px-3 py-2 rounded-lg border text-xs font-mono truncate transition-colors ${
                      result?.run_id === runId
                        ? 'border-indigo-500 bg-indigo-500/15 text-text'
                        : 'border-border bg-bg text-text-dim hover:text-text'
                    }`}
                  >
                    {runId}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {result && (
          <div className="space-y-6">
            <div className="rounded-xl border border-border bg-surface p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-lg font-semibold">Porównanie strategii autora (A1–A4)</h2>
                <span className="text-xs font-mono text-text-dim">
                  run_id: {result.run_id} | status: {result.status} | czas: {result.total_duration_ms} ms | tokeny: {result.usage?.total_tokens || 0}
                </span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-sm border-collapse">
                  <thead>
                    <tr className="border-b border-border text-left text-xs text-text-dim">
                      <th className="py-2 pr-3">Strategia</th>
                      <th className="py-2 pr-3">Decyzja v1 → v2</th>
                      <th className="py-2 pr-3">Akceptacje</th>
                      <th className="py-2 pr-3">Usterki v1 → v2</th>
                      <th className="py-2 pr-3">Rozwiązane</th>
                      <th className="py-2 pr-3">Koszt / Tokeny</th>
                      <th className="py-2">Podgląd</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.results?.map((item) => {
                      const meta = AUTHOR_STRATEGY_META[item.author_strategy]
                      const isSelected = inspected?.author_strategy === item.author_strategy
                      return (
                        <tr
                          key={item.author_strategy}
                          className={`border-b border-border/60 ${isSelected ? 'bg-indigo-500/10' : ''}`}
                        >
                          <td className="py-2.5 pr-3 font-medium">
                            {meta?.code || item.author_strategy}
                            <div className="text-xs text-text-dim font-normal">{item.author_strategy}</div>
                          </td>
                          <td className="py-2.5 pr-3">
                            <span className={`inline-block px-2 py-0.5 rounded border text-xs ${badgeClass(item.decision_v1.recommendation)}`}>
                              {item.decision_v1.recommendation}
                            </span>
                            <span className="mx-1.5 text-text-dim">→</span>
                            <span className={`inline-block px-2 py-0.5 rounded border text-xs ${badgeClass(item.decision_v2.recommendation)}`}>
                              {item.decision_v2.recommendation}
                            </span>
                          </td>
                          <td className="py-2.5 pr-3 font-mono text-xs">
                            {item.accept_count_v1} → {item.accept_count_v2}
                          </td>
                          <td className="py-2.5 pr-3 font-mono text-xs">
                            {item.issues_count_v1} → {item.issues_count_v2}
                            <span className="text-text-dim ml-1">
                              (śr. sev {item.avg_severity_v1} → {item.avg_severity_v2})
                            </span>
                          </td>
                          <td className="py-2.5 pr-3 font-mono text-xs">
                            {(item.resolved_issues_ratio * 100).toFixed(0)}%
                          </td>
                          <td className="py-2.5 pr-3 font-mono text-xs">
                            {item.usage?.total_tokens > 0
                              ? `${item.usage.total_tokens} tok`
                              : `effort ${item.revision_cost_score}`}
                          </td>
                          <td className="py-2.5">
                            <button
                              type="button"
                              onClick={() => setActiveStrategy(item.author_strategy)}
                              className="px-2.5 py-1 rounded border border-border bg-bg hover:bg-indigo-600 hover:text-white text-xs"
                            >
                              Inspekcja v1/v2
                            </button>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            {inspected && (
              <div className="rounded-xl border border-border bg-surface p-6 space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-lg font-semibold">
                    Porównanie wersji: {AUTHOR_STRATEGY_META[inspected.author_strategy]?.label || inspected.author_strategy}
                  </h3>
                  <span className="text-xs font-mono text-text-dim">
                    tryb: {inspected.metadata?.mode || result.review_source}
                  </span>
                </div>

                <div className="rounded-lg border border-border bg-bg p-4 space-y-2">
                  <div className="text-xs font-semibold uppercase tracking-wide text-indigo-400">
                    Odpowiedź autora / Rebuttal
                  </div>
                  <p className="text-sm whitespace-pre-wrap">{inspected.author_response}</p>
                  {inspected.revision_notes && (
                    <p className="text-xs text-text-dim pt-1 border-t border-border/60">
                      Notatki rewizji: {inspected.revision_notes}
                    </p>
                  )}
                  <div className="flex flex-wrap gap-2 pt-2">
                    {inspected.addressed_issues?.map((issue, idx) => (
                      <span
                        key={`addr-${idx}`}
                        className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-xs"
                      >
                        ✓ Poprawiono: {issue}
                      </span>
                    ))}
                    {inspected.rebutted_issues?.map((issue, idx) => (
                      <span
                        key={`reb-${idx}`}
                        className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/30 text-amber-300 text-xs"
                      >
                        ⚔ Rebuttal: {issue}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="rounded-lg border border-border bg-bg p-4 space-y-2">
                    <div className="text-xs font-semibold uppercase tracking-wide text-text-dim">
                      Artykuł v{inspected.paper_v1.version} (oryginał)
                    </div>
                    <div className="font-semibold text-sm">{inspected.paper_v1.title}</div>
                    <p className="text-xs text-text-dim">{inspected.paper_v1.abstract}</p>
                    <pre className="text-xs whitespace-pre-wrap font-sans bg-surface p-3 rounded border border-border/60 max-h-60 overflow-y-auto">
                      {inspected.paper_v1.content}
                    </pre>
                  </div>

                  <div className="rounded-lg border border-indigo-500/40 bg-bg p-4 space-y-2">
                    <div className="text-xs font-semibold uppercase tracking-wide text-indigo-400">
                      Artykuł v{inspected.paper_v2.version} (po rewizji)
                    </div>
                    <div className="font-semibold text-sm">{inspected.paper_v2.title}</div>
                    <p className="text-xs text-text-dim">{inspected.paper_v2.abstract}</p>
                    <pre className="text-xs whitespace-pre-wrap font-sans bg-surface p-3 rounded border border-border/60 max-h-60 overflow-y-auto">
                      {inspected.paper_v2.content}
                    </pre>
                  </div>
                </div>

                <div>
                  <h4 className="text-sm font-semibold mb-2">Zmiana ocen recenzentów (R_v1 → R_v2)</h4>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    {inspected.reviews_v1.map((rev1) => {
                      const rev2 = inspected.reviews_v2.find((r) => r.reviewer_id === rev1.reviewer_id)
                      const prof = result.reviewers?.find((p) => p.id === rev1.reviewer_id)
                      return (
                        <div key={rev1.reviewer_id} className="rounded-lg border border-border bg-bg p-3 space-y-2">
                          <div className="flex items-center justify-between text-xs">
                            <span className="font-semibold">{prof?.name || rev1.reviewer_id}</span>
                            <span className="font-mono text-text-dim">exp {prof?.expertise ?? '?'}</span>
                          </div>
                          <div className="flex items-center gap-1.5 text-xs">
                            <span className={`px-2 py-0.5 rounded border ${badgeClass(rev1.recommendation)}`}>
                              {rev1.recommendation}
                            </span>
                            <span className="text-text-dim">→</span>
                            <span className={`px-2 py-0.5 rounded border ${badgeClass(rev2?.recommendation)}`}>
                              {rev2?.recommendation || '?'}
                            </span>
                          </div>
                          <div className="text-xs text-text-dim">
                            Usterki: {rev1.issues.length} → {rev2?.issues?.length ?? 0}
                          </div>
                          {rev2?.justification && (
                            <p className="text-xs text-text-dim line-clamp-3">{rev2.justification}</p>
                          )}
                        </div>
                      )
                    })}
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
