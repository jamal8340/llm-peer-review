import React, { useEffect, useState } from 'react'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

const AUTHOR_LABELS = {
  compliance: 'A1 Compliance',
  selective_revision: 'A2 Selective',
  evidence_rebuttal: 'A3 Rebuttal',
  adaptive: 'A4 Adaptive',
}

const EDITORIAL_LABELS = {
  majority: 'R1 Majority',
  expertise_weighted: 'R2 Weighted',
  reviewer_discussion: 'R3 Discussion',
  adaptive_editorial: 'R4 Adaptive',
}

const ALL_AUTHORS = Object.keys(AUTHOR_LABELS)
const ALL_EDITORIALS = Object.keys(EDITORIAL_LABELS)

const METRIC_OPTIONS = [
  { key: 'accuracy', label: 'Trafność (accuracy)', format: (v) => `${(v * 100).toFixed(0)}%` },
  { key: 'accept_rate', label: 'Wskaźnik akceptacji', format: (v) => `${(v * 100).toFixed(0)}%` },
  { key: 'resolved_issues_ratio', label: 'Rozwiązane usterki', format: (v) => `${(v * 100).toFixed(0)}%` },
  { key: 'decision_stability', label: 'Stabilność decyzji', format: (v) => `${(v * 100).toFixed(0)}%` },
  { key: 'total_tokens', label: 'Koszt (tokeny)', format: (v) => `${v} tok` },
]

function heatBg(metricKey, value, maxTokens) {
  if (metricKey === 'total_tokens') {
    const ratio = maxTokens > 0 ? value / maxTokens : 0
    if (ratio <= 0.33) return 'bg-emerald-500/25 border-emerald-500/40 text-emerald-200'
    if (ratio <= 0.66) return 'bg-amber-500/25 border-amber-500/40 text-amber-200'
    return 'bg-rose-500/25 border-rose-500/40 text-rose-200'
  }
  if (value >= 0.75) return 'bg-emerald-500/25 border-emerald-500/40 text-emerald-200'
  if (value >= 0.45) return 'bg-amber-500/25 border-amber-500/40 text-amber-200'
  return 'bg-rose-500/25 border-rose-500/40 text-rose-200'
}

export default function PeerReviewE3() {
  const [cases, setCases] = useState([])
  const [selectedCases, setSelectedCases] = useState(['case_001'])
  const [reviewSource, setReviewSource] = useState('fixture')
  const [repetitions, setRepetitions] = useState(1)
  const [metricKey, setMetricKey] = useState('accuracy')
  const [history, setHistory] = useState([])
  const [result, setResult] = useState(null)
  const [selectedCell, setSelectedCell] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    fetch(`${API_URL}/api/peer-review/cases`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.cases?.length) {
          setCases(data.cases)
          setSelectedCases(data.cases.slice(0, 4).map((c) => c.case_id))
        }
      })
      .catch(() => {})
    refreshHistory()
  }, [])

  function refreshHistory() {
    fetch(`${API_URL}/api/peer-review/e3/runs`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.runs) setHistory(data.runs)
      })
      .catch(() => {})
  }

  function toggleCase(cid) {
    setSelectedCases((prev) =>
      prev.includes(cid) ? prev.filter((item) => item !== cid) : [...prev, cid]
    )
  }

  async function runExperiment() {
    if (selectedCases.length === 0) {
      setError('Wybierz co najmniej jeden przypadek testowy.')
      return
    }
    setLoading(true)
    setError(null)
    setSelectedCell(null)
    try {
      const res = await fetch(`${API_URL}/api/peer-review/e3/runs`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          case_ids: selectedCases,
          review_source: reviewSource,
          author_strategies: ALL_AUTHORS,
          editorial_strategies: ALL_EDITORIALS,
          repetitions: Number(repetitions),
        }),
      })
      if (!res.ok) {
        throw new Error(`Błąd HTTP ${res.status}: ${await res.text()}`)
      }
      const data = await res.json()
      setResult(data)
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
    setSelectedCell(null)
    try {
      const res = await fetch(`${API_URL}/api/peer-review/e3/runs/${encodeURIComponent(runId)}`)
      if (!res.ok) throw new Error(`Błąd HTTP ${res.status}: ${await res.text()}`)
      const data = await res.json()
      setResult(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  function exportCsv() {
    if (!result?.matrix?.length) return
    const headers = [
      'author_strategy',
      'editorial_strategy',
      'runs_count',
      'accuracy',
      'accept_rate',
      'decision_stability',
      'resolved_issues_ratio',
      'avg_issues_v2',
      'total_tokens',
      'total_calls',
      'avg_duration_ms',
    ]
    const rows = result.matrix.map((cell) =>
      headers.map((h) => JSON.stringify(cell[h] ?? '')).join(',')
    )
    const csv = [headers.join(','), ...rows].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${result.run_id || 'e3_matrix'}.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  const metricMeta = METRIC_OPTIONS.find((m) => m.key === metricKey) || METRIC_OPTIONS[0]
  const maxTokens = result?.matrix?.reduce((m, c) => Math.max(m, c.total_tokens || 0), 0) || 0

  function getCell(authorKey, editorialKey) {
    return result?.matrix?.find(
      (c) => c.author_strategy === authorKey && c.editorial_strategy === editorialKey
    )
  }

  return (
    <div className="h-full overflow-y-auto px-8 py-6 text-text">
      <div className="max-w-6xl mx-auto space-y-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold">Peer Review E3 – Macierz 4×4 (A1–A4 × R1–R4)</h1>
            <p className="text-sm text-text-dim mt-1">
              E3 – Joint Strategy Optimization: współzależność strategii autora i redakcji, stabilność oraz koszt
            </p>
          </div>
          {result && (
            <button
              type="button"
              onClick={exportCsv}
              className="px-3 py-2 rounded-lg border border-border bg-surface hover:bg-bg text-xs font-medium"
            >
              Eksportuj macierz CSV
            </button>
          )}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 rounded-xl border border-border bg-surface p-6 space-y-4">
            <h2 className="text-lg font-semibold">Konfiguracja macierzy E3</h2>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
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
                <label className="block text-sm font-medium mb-1">Powtórzenia (1–5)</label>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={repetitions}
                  onChange={(e) => setRepetitions(Math.max(1, Math.min(5, Number(e.target.value) || 1)))}
                  className="w-full rounded-lg border border-border bg-bg px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-2">
                <label className="text-sm font-medium">
                  Przypadki testowe ({selectedCases.length}/{cases.length || 1})
                </label>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setSelectedCases(cases.map((c) => c.case_id))}
                    className="text-xs text-indigo-400 hover:underline"
                  >
                    Wszystkie
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedCases(['case_001'])}
                    className="text-xs text-text-dim hover:underline"
                  >
                    Tylko case_001
                  </button>
                </div>
              </div>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                {(cases.length > 0 ? cases : [{ case_id: 'case_001', expected_decision: 'reject' }]).map((c) => (
                  <label
                    key={c.case_id}
                    className="flex items-center gap-2 rounded-lg border border-border bg-bg px-2.5 py-1.5 text-xs cursor-pointer"
                  >
                    <input
                      type="checkbox"
                      checked={selectedCases.includes(c.case_id)}
                      onChange={() => toggleCase(c.case_id)}
                    />
                    <span className="font-mono">{c.case_id}</span>
                    <span className="text-text-dim">({c.expected_decision})</span>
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
              {loading ? 'Generowanie macierzy 4×4...' : 'Uruchom eksperyment E3 (16 kombinacji)'}
            </button>

            {error && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
                {error}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-border bg-surface p-6 space-y-3">
            <h2 className="text-lg font-semibold">Historia uruchomień E3</h2>
            {history.length === 0 ? (
              <p className="text-xs text-text-dim">Brak zapisanych przebiegów E3.</p>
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
            {result.best_combination && (
              <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4 flex flex-wrap items-center justify-between gap-4">
                <div>
                  <div className="text-xs uppercase tracking-wide text-emerald-300 font-semibold">
                    Najlepsza kombinacja (A × R)
                  </div>
                  <div className="text-base font-bold mt-0.5">
                    {AUTHOR_LABELS[result.best_combination.author_strategy]} ×{' '}
                    {EDITORIAL_LABELS[result.best_combination.editorial_strategy]}
                  </div>
                </div>
                <div className="flex gap-6 text-xs font-mono">
                  <div>
                    <div className="text-text-dim">Trafność</div>
                    <div className="text-sm font-bold text-emerald-300">
                      {(result.best_combination.accuracy * 100).toFixed(0)}%
                    </div>
                  </div>
                  <div>
                    <div className="text-text-dim">Rozwiązane usterki</div>
                    <div className="text-sm font-bold">
                      {(result.best_combination.resolved_issues_ratio * 100).toFixed(0)}%
                    </div>
                  </div>
                  <div>
                    <div className="text-text-dim">Stabilność</div>
                    <div className="text-sm font-bold">
                      {(result.best_combination.decision_stability * 100).toFixed(0)}%
                    </div>
                  </div>
                  <div>
                    <div className="text-text-dim">Tokeny</div>
                    <div className="text-sm font-bold">{result.best_combination.total_tokens}</div>
                  </div>
                </div>
              </div>
            )}

            <div className="rounded-xl border border-border bg-surface p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-lg font-semibold">Heatmapa 4×4 (A1–A4 × R1–R4)</h2>
                <div className="flex flex-wrap gap-1.5">
                  {METRIC_OPTIONS.map((opt) => (
                    <button
                      key={opt.key}
                      type="button"
                      onClick={() => setMetricKey(opt.key)}
                      className={`px-2.5 py-1 rounded-lg border text-xs transition-colors ${
                        metricKey === opt.key
                          ? 'bg-indigo-600 border-indigo-500 text-white'
                          : 'bg-bg border-border text-text-dim hover:text-text'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-sm border-separate border-spacing-2">
                  <thead>
                    <tr className="text-xs text-text-dim">
                      <th className="text-left p-2">Autor \ Redakcja</th>
                      {result.editorial_strategies.map((eKey) => (
                        <th key={eKey} className="p-2 text-center font-semibold">
                          {EDITORIAL_LABELS[eKey] || eKey}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {result.author_strategies.map((aKey) => (
                      <tr key={aKey}>
                        <td className="p-2 font-medium text-xs whitespace-nowrap">
                          {AUTHOR_LABELS[aKey] || aKey}
                        </td>
                        {result.editorial_strategies.map((eKey) => {
                          const cell = getCell(aKey, eKey)
                          if (!cell) return <td key={eKey} className="p-2 text-center text-xs text-text-dim">—</td>
                          const val = cell[metricKey] ?? 0
                          const isSelected =
                            selectedCell?.author_strategy === aKey &&
                            selectedCell?.editorial_strategy === eKey
                          return (
                            <td key={eKey} className="p-0">
                              <button
                                type="button"
                                onClick={() => setSelectedCell(cell)}
                                className={`w-full rounded-lg border p-3 text-center transition-all ${heatBg(
                                  metricKey,
                                  val,
                                  maxTokens
                                )} ${isSelected ? 'ring-2 ring-indigo-400' : ''}`}
                              >
                                <div className="text-base font-bold font-mono">
                                  {metricMeta.format(val)}
                                </div>
                                <div className="text-[11px] opacity-80 mt-0.5">
                                  acc {(cell.accuracy * 100).toFixed(0)}% | stab {(cell.decision_stability * 100).toFixed(0)}%
                                </div>
                              </button>
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {selectedCell && (
                <div className="rounded-lg border border-indigo-500/40 bg-bg p-4 text-xs space-y-1">
                  <div className="font-semibold text-sm">
                    Szczegóły komórki: {AUTHOR_LABELS[selectedCell.author_strategy]} ×{' '}
                    {EDITORIAL_LABELS[selectedCell.editorial_strategy]}
                  </div>
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-3 pt-2 font-mono">
                    <div>Przebiegi: {selectedCell.runs_count}</div>
                    <div>Trafność: {(selectedCell.accuracy * 100).toFixed(1)}%</div>
                    <div>Akceptacje: {(selectedCell.accept_rate * 100).toFixed(1)}%</div>
                    <div>Rozwiązane usterki: {(selectedCell.resolved_issues_ratio * 100).toFixed(1)}%</div>
                    <div>Śr. usterki v2: {selectedCell.avg_issues_v2}</div>
                    <div>Stabilność: {(selectedCell.decision_stability * 100).toFixed(1)}%</div>
                    <div>Tokeny / Wywołania: {selectedCell.total_tokens} / {selectedCell.total_calls}</div>
                    <div>Śr. czas: {selectedCell.avg_duration_ms} ms</div>
                  </div>
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="rounded-xl border border-border bg-surface p-5 space-y-3">
                <h3 className="text-sm font-semibold">Agregacja wg Strategii Autora (A1–A4)</h3>
                {Object.entries(result.summary_by_author || {}).map(([key, stats]) => (
                  <div key={key} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span>{AUTHOR_LABELS[key] || key}</span>
                      <span className="font-mono text-text-dim">
                        acc {(stats.avg_accuracy * 100).toFixed(0)}% | resolved {(stats.avg_resolved_issues_ratio * 100).toFixed(0)}%
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-bg overflow-hidden">
                      <div
                        className="h-full bg-indigo-500"
                        style={{ width: `${Math.round((stats.avg_accuracy || 0) * 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>

              <div className="rounded-xl border border-border bg-surface p-5 space-y-3">
                <h3 className="text-sm font-semibold">Agregacja wg Strategii Redakcji (R1–R4)</h3>
                {Object.entries(result.summary_by_editorial || {}).map(([key, stats]) => (
                  <div key={key} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span>{EDITORIAL_LABELS[key] || key}</span>
                      <span className="font-mono text-text-dim">
                        acc {(stats.avg_accuracy * 100).toFixed(0)}% | stab {(stats.avg_stability * 100).toFixed(0)}%
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-bg overflow-hidden">
                      <div
                        className="h-full bg-cyan-500"
                        style={{ width: `${Math.round((stats.avg_accuracy || 0) * 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="rounded-xl border border-border bg-surface p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold">Wykres: Trafność vs Koszt (czas / tokeny)</h3>
                  <span className="text-[11px] font-mono text-text-dim">
                    oś X: {maxTokens > 0 ? 'tokeny' : 'czas (ms)'} · oś Y: trafność (%)
                  </span>
                </div>
                {(() => {
                  const cells = (result.matrix || []).filter((c) => !c.error)
                  const maxX = Math.max(
                    1,
                    ...cells.map((c) => (maxTokens > 0 ? c.total_tokens : c.avg_duration_ms))
                  )
                  const W = 420
                  const H = 200
                  const padL = 36
                  const padB = 26
                  const padT = 14
                  const padR = 16
                  const colors = {
                    compliance: '#f59e0b',
                    selective_revision: '#38bdf8',
                    evidence_rebuttal: '#a855f7',
                    adaptive: '#10b981',
                  }
                  return (
                    <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-52 bg-bg rounded-lg border border-border/60">
                      <line x1={padL} y1={padT} x2={padL} y2={H - padB} stroke="#475569" strokeWidth="1" />
                      <line x1={padL} y1={H - padB} x2={W - padR} y2={H - padB} stroke="#475569" strokeWidth="1" />
                      {[0, 50, 100].map((pct) => {
                        const y = H - padB - (pct / 100) * (H - padT - padB)
                        return (
                          <g key={pct}>
                            <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#1e293b" strokeDasharray="3 3" />
                            <text x={padL - 6} y={y + 3} textAnchor="end" fill="#94a3b8" fontSize="9">
                              {pct}%
                            </text>
                          </g>
                        )
                      })}
                      {cells.map((c, idx) => {
                        const rawX = maxTokens > 0 ? c.total_tokens : c.avg_duration_ms
                        const x = padL + (rawX / maxX) * (W - padL - padR)
                        const y = H - padB - (c.accuracy || 0) * (H - padT - padB)
                        return (
                          <circle
                            key={`${c.author_strategy}-${c.editorial_strategy}-${idx}`}
                            cx={x}
                            cy={y}
                            r="5.5"
                            fill={colors[c.author_strategy] || '#6366f1'}
                            fillOpacity="0.85"
                            stroke="#0f172a"
                            strokeWidth="1"
                            className="cursor-pointer"
                            onClick={() => setSelectedCell(c)}
                          >
                            <title>
                              {`${AUTHOR_LABELS[c.author_strategy]} × ${EDITORIAL_LABELS[c.editorial_strategy]} | acc=${(c.accuracy * 100).toFixed(0)}% | ${maxTokens > 0 ? `${c.total_tokens} tok` : `${c.avg_duration_ms} ms`}`}
                            </title>
                          </circle>
                        )
                      })}
                      <text x={(padL + W - padR) / 2} y={H - 6} textAnchor="middle" fill="#94a3b8" fontSize="9">
                        {maxTokens > 0 ? `Koszt (0 – ${maxX} tokenów)` : `Średni czas (0 – ${maxX.toFixed(2)} ms)`}
                      </text>
                    </svg>
                  )
                })()}
                <div className="flex flex-wrap gap-3 text-[11px] text-text-dim">
                  <span>🟡 A1 Compliance</span>
                  <span>🔵 A2 Selective</span>
                  <span>🟣 A3 Rebuttal</span>
                  <span>🟢 A4 Adaptive</span>
                </div>
              </div>

              <div className="rounded-xl border border-border bg-surface p-5 space-y-3">
                <h3 className="text-sm font-semibold">
                  Atrybucja wkładu vs Baseline (A1 + R1)
                </h3>
                {result.attribution?.baseline ? (
                  <div className="space-y-3 text-xs">
                    <div className="rounded-lg border border-border bg-bg p-3 font-mono text-text-dim">
                      Baseline: {result.attribution.baseline.author_strategy} + {result.attribution.baseline.editorial_strategy} ·
                      acc {(result.attribution.baseline.accuracy * 100).toFixed(1)}% ·
                      resolved {(result.attribution.baseline.resolved_issues_ratio * 100).toFixed(1)}%
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div className="space-y-1.5">
                        <div className="font-semibold text-text-dim">Śr. Δ trafności (Autor)</div>
                        {Object.entries(result.attribution.by_author || {}).map(([k, delta]) => (
                          <div key={k} className="flex justify-between font-mono">
                            <span>{AUTHOR_LABELS[k] || k}</span>
                            <span className={delta >= 0 ? 'text-emerald-300' : 'text-rose-300'}>
                              {delta >= 0 ? '+' : ''}{(delta * 100).toFixed(1)}%
                            </span>
                          </div>
                        ))}
                      </div>
                      <div className="space-y-1.5">
                        <div className="font-semibold text-text-dim">Śr. Δ trafności (Redakcja)</div>
                        {Object.entries(result.attribution.by_editorial || {}).map(([k, delta]) => (
                          <div key={k} className="flex justify-between font-mono">
                            <span>{EDITORIAL_LABELS[k] || k}</span>
                            <span className={delta >= 0 ? 'text-emerald-300' : 'text-rose-300'}>
                              {delta >= 0 ? '+' : ''}{(delta * 100).toFixed(1)}%
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-text-dim">Brak danych atrybucji dla tego przebiegu.</p>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
