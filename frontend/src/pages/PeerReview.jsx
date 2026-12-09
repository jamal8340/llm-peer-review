import React, { useEffect, useState } from 'react'
import ReviewInspector, { CasePreview } from './ReviewInspector.jsx'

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
  const [selection, setSelection] = useState('fixed')
  const [reviewerCount, setReviewerCount] = useState(3)
  const [seed, setSeed] = useState(0)
  const [dualEditor, setDualEditor] = useState(true)
  const [extraLimit, setExtraLimit] = useState(1)
  const [rounds, setRounds] = useState(1)
  const [stable, setStable] = useState(false)
  const [moderate, setModerate] = useState(false)
  const [dominance, setDominance] = useState(false)
  const [scenario, setScenario] = useState('natural')
  const [selectedStrategies, setSelectedStrategies] = useState(ALL_STRATEGIES)
  const [lookupRunId, setLookupRunId] = useState('')
  const [result, setResult] = useState(null)
  const [batchResult, setBatchResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [casePreview, setCasePreview] = useState(null)
  const [previewError, setPreviewError] = useState(null)
  const [history, setHistory] = useState([])
  const [historyError, setHistoryError] = useState(null)
  const [historyVersion, setHistoryVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setCasePreview(null)
    setPreviewError(null)
    fetch(`${API_URL}/api/peer-review/cases/${encodeURIComponent(caseId)}`, { signal: controller.signal })
      .then(res => { if (!res.ok) throw new Error(`HTTP ${res.status}`); return res.json() })
      .then(data => { if (!controller.signal.aborted) setCasePreview(data) })
      .catch(err => { if (!controller.signal.aborted) setPreviewError(err.message) })
    return () => controller.abort()
  }, [caseId])

  useEffect(() => {
    const controller = new AbortController()
    setHistoryError(null)
    fetch(`${API_URL}/api/peer-review/runs`, { signal: controller.signal })
      .then(res => { if (!res.ok) throw new Error(`HTTP ${res.status}`); return res.json() })
      .then(data => { if (!controller.signal.aborted) setHistory(data.runs || []) })
      .catch(err => { if (!controller.signal.aborted) setHistoryError(err.message) })
    return () => controller.abort()
  }, [historyVersion])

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
          reviewer_selection: reviewSource === 'fixture' ? 'fixed' : selection,
          reviewer_count: reviewerCount,
          selection_seed: seed,
          dual_editor: dualEditor,
          max_extra_reviews: extraLimit,
          discussion_rounds: rounds,
          stop_on_stable: stable,
          moderation: moderate,
          expose_dominance: dominance,
          discussion_scenario: scenario,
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
        setHistoryVersion(v => v + 1)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  async function runBatchExperiment() {
    if (selectedStrategies.length === 0) {
      setError('Wybierz co najmniej jedną strategię.')
      return
    }

    setLoading(true)
    setError(null)
    setBatchResult(null)

    try {
      const response = await fetch(`${API_URL}/api/peer-review/runs/batch`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          review_source: reviewSource,
          strategies: selectedStrategies,
          n_runs: 1,
          reviewer_selection: reviewSource === 'fixture' ? 'fixed' : selection,
          reviewer_count: reviewerCount,
          selection_seed: seed,
          dual_editor: dualEditor,
          max_extra_reviews: extraLimit,
          discussion_rounds: rounds,
          stop_on_stable: stable,
          moderation: moderate,
          expose_dominance: dominance,
          discussion_scenario: scenario,
        }),
      })
      if (!response.ok) {
        const message = await response.text()
        throw new Error(`Błąd HTTP ${response.status}: ${message}`)
      }
      const data = await response.json()
      setBatchResult(data)
      setHistoryVersion(v => v + 1)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  function downloadBatchCsv() {
    if (!batchResult?.summary?.strategies) return
    const headers = ['strategy', 'total', 'correct', 'accuracy', 'false_accept', 'false_reject', 'unresolved', 'calls', 'tokens', 'duration_ms']
    const rows = Object.entries(batchResult.summary.strategies).map(([strat, s]) =>
      [strat, s.total, s.correct, s.accuracy, s.false_accept, s.false_reject, s.unresolved, s.calls ?? 0, s.tokens ?? 0, s.duration_ms ?? 0].join(',')
    )
    const csv = [headers.join(','), ...rows].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `e2_batch_${batchResult.review_source}.csv`
    link.click()
    URL.revokeObjectURL(url)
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
                        {c.case_id} – {c.title}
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

            <div className="space-y-2 border border-border rounded-lg p-3">
              <h3 className="font-medium">Dobór recenzentów (E2.1)</h3>
              <label className="block text-sm">Metoda</label>
              <select aria-label="Metoda doboru" disabled={loading || reviewSource === 'fixture'} value={reviewSource === 'fixture' ? 'fixed' : selection} onChange={e => setSelection(e.target.value)} className="w-full bg-bg border border-border rounded p-2">
                <option value="fixed">Profile z przypadku</option><option value="random">Losowy</option><option value="expertise">Kompetencyjny</option><option value="complementary">Komplementarny</option>
              </select>
              {reviewSource === 'llm' && selection !== 'fixed' && <><label className="block text-sm">Liczba recenzentów <input type="number" min="1" max="8" value={reviewerCount} onChange={e=>setReviewerCount(Math.max(1,Math.min(8,Number(e.target.value)||1)))} className="bg-bg border border-border rounded p-1"/></label><label className="block text-sm">Seed losowania <input type="number" step="1" value={seed} onChange={e=>setSeed(Math.trunc(Number(e.target.value)||0))} className="bg-bg border border-border rounded p-1"/></label><p className="text-xs text-text-dim">Pula 8 syntetycznych ekspertów. Profile poniżej to profile oryginalnego przypadku; faktyczny wybór będzie w wynikach.</p></>}
              <label className="block text-sm"><input type="checkbox" checked={dualEditor} onChange={e=>setDualEditor(e.target.checked)}/> R4: osobni AE i EiC przy rozbieżności</label>
              {dualEditor && <label className="block text-sm">Limit dodatkowych recenzji <select value={extraLimit} onChange={e=>setExtraLimit(Number(e.target.value))} className="bg-bg border border-border rounded p-1">{[0,1,2].map(n=><option key={n} value={n}>{n}</option>)}</select></label>}
              <p className="text-xs text-text-dim">Fixture zachowuje oryginalne recenzje. Dodatkowe recenzje R4 zawsze generuje LLM. Jednomyślność zachowuje szybki tryb bez LLM.</p>
            </div>
            <div className="space-y-2 border border-border rounded-lg p-3">
              <h3 className="font-medium">Dyskusja R3 (E2.2)</h3>
              <label className="block text-sm">Maksymalna liczba rund <select value={rounds} disabled={loading} onChange={e=>setRounds(Number(e.target.value))} className="bg-bg border border-border rounded p-1">{[1,2,3,4,5].map(n=><option key={n}>{n}</option>)}</select></label>
              <label className="block text-sm"><input type="checkbox" checked={stable} onChange={e=>setStable(e.target.checked)}/> Zakończ po rundzie bez zmian głosów</label>
              <label className="block text-sm"><input type="checkbox" checked={moderate} onChange={e=>setModerate(e.target.checked)}/> Moderacja AE (regułowa, bez dodatkowego LLM)</label>
              <label className="block text-sm"><input type="checkbox" checked={dominance} onChange={e=>setDominance(e.target.checked)}/> Pokaż anonimowe wskazówki dominacji uczestników</label>
              <label className="block text-sm">Scenariusz R3 <select value={scenario} onChange={e=>setScenario(e.target.value)} className="bg-bg border border-border rounded p-1"><option value="natural">Profile naturalne</option><option value="neutral_minority">Neutralna mniejszość (kontrola)</option><option value="dominant_minority">Dominujący recenzent w mniejszości</option></select></label>
              {scenario !== 'natural' && <p className="text-xs text-text-dim">Wymaga początkowych rozbieżności z wyraźną mniejszością. Użyj Fixture case_001 lub case_006 i włącz wskazówki dominacji w obu wariantach.</p>}
              <p className="text-xs text-text-dim">Każda runda uruchamia wszystkich recenzentów przez LLM, także w Fixture. Zmiany dotyczą tylko R3.</p>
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

            <div className="flex flex-wrap gap-3">
              <button
                onClick={runExperiment}
                disabled={loading}
                className="px-5 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white font-semibold text-sm transition-colors"
              >
                {loading ? 'Uruchamianie...' : '▶ Uruchom eksperyment'}
              </button>
              <button
                type="button"
                onClick={runBatchExperiment}
                disabled={loading}
                className="px-5 py-2.5 rounded-lg border border-indigo-500/60 bg-indigo-500/15 hover:bg-indigo-500/25 disabled:opacity-50 text-indigo-200 font-semibold text-sm transition-colors"
              >
                {loading ? 'Uruchamianie batcha...' : `⚡ Batch E2 (wszystkie ${cases.length || 8} przypadków)`}
              </button>
            </div>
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
              <label className="block text-sm">Historia zapisanych przebiegów</label>
              <select aria-label="Historia zapisanych przebiegów" disabled={loading} value={history.includes(lookupRunId) ? lookupRunId : ''} onChange={e => setLookupRunId(e.target.value)} className="w-full rounded-lg border border-border bg-bg px-3 py-2 text-sm">
                <option value="">{history.length ? 'Wybierz zapisany run' : 'Brak zapisanych runów'}</option>
                {history.map(id => <option key={id} value={id}>{id}</option>)}
              </select>
              <button type="button" className="text-xs underline" onClick={() => setHistoryVersion(v => v + 1)}>Odśwież historię</button>
              {historyError && <p className="text-red-400 text-xs">Historia: {historyError}</p>}
              <input
                aria-label="Identyfikator przebiegu"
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

        {casePreview?.case_id === caseId ? <CasePreview key={caseId} data={casePreview} reviewSource={reviewSource}/> : <p className="text-sm text-text-dim">{previewError ? `Nie udało się pobrać podglądu: ${previewError}` : 'Pobieranie podglądu przypadku…'}</p>}

        {error && (
          <div className="rounded-xl border border-red-500 p-4 text-red-400">
            <strong>Wystąpił błąd:</strong>
            <p className="mt-1 text-sm">{error}</p>
          </div>
        )}

        {batchResult && (
          <div className="rounded-xl border border-indigo-500/40 bg-surface p-6 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold">
                  Zbiorcze wyniki Batch E2 ({batchResult.case_ids?.length || 0} przypadków · tryb: {batchResult.review_source})
                </h2>
                <p className="text-xs text-text-dim mt-0.5 font-mono">
                  Przebiegi: {batchResult.summary?.total_runs} (OK: {batchResult.summary?.completed_runs}, Partial: {batchResult.summary?.partial_runs}, Failed: {batchResult.summary?.failed_runs}) · Czas: {batchResult.total_duration_ms} ms · Tokeny łącznie: {batchResult.summary?.usage?.total_tokens ?? 0}
                </p>
              </div>
              <button
                type="button"
                onClick={downloadBatchCsv}
                className="px-3 py-1.5 rounded-lg border border-border bg-bg hover:bg-surface text-xs font-medium"
              >
                ↓ Eksportuj tabelę CSV
              </button>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-sm border-collapse">
                <thead>
                  <tr className="border-b border-border text-left text-xs text-text-dim">
                    <th className="py-2 pr-3">Strategia</th>
                    <th className="py-2 pr-3">Trafność</th>
                    <th className="py-2 pr-3">Poprawne</th>
                    <th className="py-2 pr-3">False Accept</th>
                    <th className="py-2 pr-3">False Reject</th>
                    <th className="py-2 pr-3">Unresolved</th>
                    <th className="py-2 pr-3">Wywołania / Tokeny</th>
                    <th className="py-2">Czas</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(batchResult.summary?.strategies || {}).map(([strat, s]) => (
                    <tr key={strat} className="border-b border-border/60">
                      <td className="py-2 pr-3 font-medium">{STRATEGY_META[strat]?.label || strat}</td>
                      <td className="py-2 pr-3 font-mono font-semibold text-emerald-300">
                        {(Number(s.accuracy || 0) * 100).toFixed(1)}%
                      </td>
                      <td className="py-2 pr-3 font-mono text-xs">{s.correct}/{s.total}</td>
                      <td className="py-2 pr-3 font-mono text-xs text-rose-300">{s.false_accept}</td>
                      <td className="py-2 pr-3 font-mono text-xs text-amber-300">{s.false_reject}</td>
                      <td className="py-2 pr-3 font-mono text-xs">{s.unresolved}</td>
                      <td className="py-2 pr-3 font-mono text-xs">{s.calls ?? 0} / {s.tokens ?? 0} tok</td>
                      <td className="py-2 font-mono text-xs">{Number(s.duration_ms || 0).toFixed(1)} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="overflow-x-auto">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-text-dim mb-2">
                Rozbicie per przypadek
              </h3>
              <table className="w-full text-xs border-collapse font-mono">
                <thead>
                  <tr className="border-b border-border text-left text-text-dim">
                    <th className="py-1.5 pr-3">Case</th>
                    <th className="py-1.5 pr-3">Wzorzec</th>
                    {Object.keys(batchResult.summary?.strategies || {}).map((strat) => (
                      <th key={strat} className="py-1.5 pr-3">{STRATEGY_META[strat]?.code || strat}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {(batchResult.runs || []).map((row) => (
                    <tr key={row.run_id} className="border-b border-border/40">
                      <td className="py-1.5 pr-3">{row.case_id}</td>
                      <td className="py-1.5 pr-3 uppercase">{row.expected_decision}</td>
                      {Object.keys(batchResult.summary?.strategies || {}).map((strat) => {
                        const cell = row.strategies?.[strat]
                        if (!cell) return <td key={strat} className="py-1.5 pr-3 text-text-dim">—</td>
                        return (
                          <td
                            key={strat}
                            className={`py-1.5 pr-3 ${
                              cell.correct ? 'text-emerald-300' : cell.unresolved ? 'text-amber-300' : 'text-rose-300'
                            }`}
                          >
                            {cell.recommendation.toUpperCase()} {cell.correct ? '✓' : '✗'}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {result && (
          <div className="space-y-6">
            {result.status !== 'finished' && (
              <div role="alert" className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm">
                <p className="font-semibold">Status: {result.status}</p>
                {result.error && <p>{result.error}</p>}
                {Object.entries(result.strategy_errors || {}).map(([strategy, message]) => (
                  <p key={strategy}>{STRATEGY_META[strategy]?.label || strategy}: {message}</p>
                ))}
              </div>
            )}

            <div className="rounded-xl border border-border bg-surface p-5">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h2 className="text-lg font-semibold">Wyniki eksperymentu</h2>
                  <p className="text-xs text-text-dim mt-1 break-all">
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

            <ReviewInspector key={result.run_id} run={result}/>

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
                        <strong>Score strategii:</strong> {(item.score * 100).toFixed(1)}%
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
