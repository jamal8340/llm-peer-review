import React, { useState } from 'react'
import { voteBreakdown } from './reviewInspectorUtils.js'

const panel = 'rounded-xl border border-border bg-surface p-5 space-y-3'
const label = (v) => ({ accept: 'ACCEPT', reject: 'REJECT', needs_additional_review: 'DODATKOWA RECENZJA' }[v] || 'Brak danych')
const names = { expertise: 'Kompetencje', criticality: 'Krytycyzm', agreeableness: 'Ugodowość', dominance: 'Dominacja', responsiveness: 'Podatność na argumenty' }
const strategyNames = { majority: 'R1 – większość', expertise_weighted: 'R2 – kompetencje', reviewer_discussion: 'R3 – dyskusja', adaptive_editorial: 'R4 – redaktor' }

function Vote({ value }) {
  return <span className={`font-semibold ${value === 'accept' ? 'text-green-400' : value === 'reject' ? 'text-red-400' : 'text-amber-300'}`}>{label(value)}</span>
}

function Paper({ paper }) {
  if (!paper) return <p>Brak zapisanej migawki artykułu. Starszy przebieg nie pozwala potwierdzić jego treści.</p>
  return <div className="space-y-3 break-words">
    <h3 className="font-semibold">{paper.title}</h3>
    <p className="text-xs text-text-dim">ID: {paper.id} · Wersja: {paper.version}</p>
    <p className="text-xs text-text-dim">Tematy: {paper.topics?.join(', ') || 'Brak'}</p><h4 className="font-medium">Abstrakt</h4><p className="whitespace-pre-wrap">{paper.abstract || 'Brak'}</p>
    <h4 className="font-medium">Treść przekazywana recenzentom</h4><p className="whitespace-pre-wrap">{paper.content || 'Brak'}</p>
  </div>
}

function Profiles({ reviewers }) {
  return <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
    {(reviewers || []).map(r => <div key={r.id} className="rounded-lg border border-border p-3 space-y-2">
      <h3 className="font-semibold">{r.name}</h3><p className="text-xs text-text-dim">{r.id}</p>
      {Object.entries(names).map(([key, name]) => <div key={key} className="flex justify-between gap-2 text-sm"><span>{name}</span><span>{typeof r[key] === 'number' ? r[key].toFixed(2) : 'Brak'}</span></div>)}
      {r.topic_expertise && <p className="text-xs">Obszary: {Object.entries(r.topic_expertise).map(([k,v])=>`${k}: ${v}`).join(', ') || 'Nie przypisano'}</p>}
      {r.goal && <p className="text-xs">Cel: {r.goal}</p>}
    </div>)}
    <p className="md:col-span-3 text-xs text-text-dim">Parametry są instrukcjami w prompcie, nie zwalidowanymi kompetencjami. R2 używa expertise jako wagi głosu. W trybie LLM recenzenci korzystają z jednego skonfigurowanego modelu.</p>
  </div>
}

function Review({ review, profile }) {
  if (!review) return <p>Brak zapisanej recenzji.</p>
  return <article className="rounded-lg border border-border p-4 space-y-2 break-words">
    <div className="flex flex-wrap justify-between gap-2"><h3 className="font-semibold">{profile?.name || review.reviewer_id}</h3><Vote value={review.recommendation}/></div>
    <p className="text-xs text-text-dim">{review.reviewer_id}</p>
    <p className="whitespace-pre-wrap">{review.justification || 'Brak zapisanego uzasadnienia.'}</p>
    <h4 className="font-medium text-sm">Zarzuty ({review.issues?.length || 0})</h4>
    {!review.issues?.length && <p className="text-sm text-text-dim">Nie zapisano zarzutów.</p>}
    {(review.issues || []).map((issue, i) => <div key={i} className="border-l-2 border-amber-500 pl-3 space-y-1">
      <p className="text-sm font-medium">{issue.description}</p>
      <p className="text-xs text-amber-300">Waga problemu: {issue.severity}/5</p>
      <p className="text-sm whitespace-pre-wrap">{issue.justification || 'Brak osobnego uzasadnienia zarzutu.'}</p>
    </div>)}
  </article>
}

function Reference({ data }) {
  return <div className="space-y-2"><p>Decyzja referencyjna: <Vote value={data.expected_decision}/></p>
    <p className="text-xs text-text-dim">Etykieta przygotowana w danych testowych; zgodność z nią nie dowodzi jakości naukowej. Nie jest przekazywana do promptów agentów.</p>
    <h3 className="font-medium">Znane błędy</h3>
    {data.known_issues?.length ? <ul className="list-disc pl-5">{data.known_issues.map((s,i) => <li key={i}>{s}</li>)}</ul> : <p>Nie zapisano znanych błędów (nie oznacza to ich braku).</p>}
  </div>
}

export function CasePreview({ data, reviewSource }) {
  return <section className={panel}>
    <h2 className="text-lg font-semibold">Podgląd przypadku: {data.case_id}</h2>
    <p className="text-xs text-text-dim">Źródło: {data.source} · {reviewSource === 'fixture' ? 'Gotowe recenzje z pliku' : 'Nowe recenzje wygeneruje LLM'}</p>
    <details open><summary className="cursor-pointer font-medium mb-2">Artykuł</summary><Paper paper={data.paper}/></details>
    <details><summary className="cursor-pointer font-medium mb-2">Profile recenzentów ({data.reviewers.length})</summary><Profiles reviewers={data.reviewers}/></details>
    {reviewSource === 'fixture' && <details><summary className="cursor-pointer font-medium mb-2">Gotowe recenzje Fixture</summary><div className="space-y-2">{data.reviews.map(r => <Review key={r.reviewer_id} review={r} profile={data.reviewers.find(p => p.id === r.reviewer_id)}/>)}</div></details>}
    <details><summary className="cursor-pointer font-medium mb-2">Wzorzec – dane tylko do walidacji</summary><Reference data={data}/></details>
  </section>
}

export default function ReviewInspector({ run }) {
  const [tab, setTab] = useState('reviews')
  const profiles = new Map((run.reviewers || []).map(r => [r.id, r]))
  const initial = new Map((run.reviews || []).map(r => [r.reviewer_id, r]))
  const r3 = run.results?.find(r => r.strategy === 'reviewer_discussion')
  const revised = r3?.metadata?.revised_reviews
  const r4 = run.results?.find(r => r.strategy === 'adaptive_editorial')
  const tabs = { reviews: 'Recenzje i zarzuty', paper: 'Artykuł', agents: 'Agenci', discussion: 'Dyskusja R3', decisions: 'Decyzje R1–R4', reference: 'Walidacja' }
  return <section className={panel}>
    <h2 className="text-lg font-semibold">Szczegóły eksperymentu</h2>
    <p className="text-sm text-text-dim">{run.review_source === 'fixture' ? 'Początkowe recenzje pochodzą z pliku Fixture.' : 'Tryb początkowych recenzji: LLM.'} R3 i eskalacja R4 mogą używać LLM również w trybie Fixture.</p>
    <p className="text-xs text-text-dim">Model użyty (według zapisu przebiegu): {run.model || 'Brak / nie użyto'}</p>
    <div className="flex flex-wrap gap-2">{Object.entries(tabs).map(([id, name]) => <button key={id} type="button" aria-pressed={tab === id} onClick={() => setTab(id)} className={`rounded-lg border px-3 py-2 text-sm ${tab === id ? 'border-indigo-500 bg-indigo-500/20' : 'border-border'}`}>{name}</button>)}</div>
    {tab === 'paper' && <Paper paper={run.paper_snapshot}/>}
    {tab === 'agents' && <><Profiles reviewers={run.reviewers}/><p className="text-sm">R1/R2 to algorytmy, R3 ponownie uruchamia recenzentów, a R4 przy rozbieżności angażuje redakcję według zapisanej konfiguracji. Autor nie jest jeszcze osobnym agentem.</p><p>Dobór: {run.configuration?.reviewer_selection || 'fixed'} · Seed: {run.configuration?.selection_seed ?? '—'}</p>{run.configuration?.selection_trace?.map(t=><p key={t.reviewer_id} className="text-sm">{profiles.get(t.reviewer_id)?.name || t.reviewer_id}: {t.reason} (dopasowanie {t.topic_score.toFixed(2)}, przyrost pokrycia {t.coverage_gain.toFixed(2)})</p>)}{run.configuration?.candidate_pool?.length > 0 && <details><summary>Pula kandydatów</summary><Profiles reviewers={run.configuration.candidate_pool}/></details>}</>}
    {tab === 'reviews' && <div className="space-y-3">{!run.reviews?.length && <p>Brak zapisanych recenzji.</p>}{(run.reviews || []).map(r => <Review key={r.reviewer_id} review={r} profile={profiles.get(r.reviewer_id)}/>)}</div>}
    {tab === 'discussion' && <div className="space-y-3">
      <p className="text-sm">W każdej rundzie recenzenci otrzymują anonimowe raporty z poprzedniej rundy. Poniżej zapisane raporty, nie symulowany czat.</p>
      {r3?.metadata?.round_history && <div className="space-y-3">
        <p>Scenariusz: {r3.metadata.scenario || 'natural'}</p>
        {r3.metadata.discussion_profiles && <details><summary>Profile użyte tylko w dyskusji R3</summary><Profiles reviewers={r3.metadata.discussion_profiles}/></details>}
        <p>Decyzja ważona przed dyskusją: <Vote value={r3.metadata.initial_weighted_decision}/> ({r3.metadata.initial_weighted_correct ? 'zgodna ze wzorcem' : 'niezgodna ze wzorcem'})</p>
        <p>Rundy: {r3.metadata.round_history.length} · Zakończenie: {r3.metadata.stop_reason === 'stable_votes' ? 'Brak zmian głosów' : 'Limit rund'}</p>
        <p className="text-xs text-text-dim">Zgodność z większością lub dominującym recenzentem jest miarą opisową, nie dowodem konformizmu ani przyczynowego wpływu.</p>
        {r3.metadata.round_history.map((round,i)=><details key={round.round} className="border border-border rounded p-3 space-y-2">
          <summary className="cursor-pointer">Runda {round.round} · zmiany głosów: {round.metrics.changed_count} · tokeny: {round.usage.total_tokens}</summary>
          <p>Stabilność głosów: {(round.metrics.stability*100).toFixed(0)}% · Zarzuty: {round.metrics.issues_before} → {round.metrics.issues_after}</p>
          <p>Przejście do poprzedniej większości: {round.metrics.majority_alignment_count}/{round.metrics.majority_alignment_eligible} (0 w mianowniku = brak możliwości pomiaru)</p>
          {round.metrics.dominant_alignment.map(d=><p key={d.reviewer_id}>Zgodność z wcześniejszym głosem {profiles.get(d.reviewer_id)?.name || d.reviewer_id}: {d.aligned}/{d.eligible}</p>)}
          <p>Decyzja ważona po rundzie: <Vote value={round.metrics.weighted_decision}/> ({round.metrics.weighted_correct ? 'zgodna ze wzorcem' : 'niezgodna ze wzorcem'})</p>
          <p>Moderacja AE: {round.moderation.guidance || 'Brak interwencji'}</p>
          {round.reviews.map(r=>{const prev=(i===0?run.reviews:r3.metadata.round_history[i-1].reviews).find(p=>p.reviewer_id===r.reviewer_id);return <div key={r.reviewer_id}><p>{profiles.get(r.reviewer_id)?.name || r.reviewer_id}: <Vote value={prev?.recommendation}/> → <Vote value={r.recommendation}/></p><Review review={r} profile={profiles.get(r.reviewer_id)}/></div>})}
        </details>)}
      </div>}
      {!revised?.length && <p>{run.strategy_errors?.reviewer_discussion || 'Brak zapisanych recenzji po dyskusji.'}</p>}
      {revised?.map(r => <div key={r.reviewer_id} className="space-y-2">
        <p className="font-medium">{profiles.get(r.reviewer_id)?.name || r.reviewer_id}: <Vote value={initial.get(r.reviewer_id)?.recommendation}/> → <Vote value={r.recommendation}/> {initial.has(r.reviewer_id) && (initial.get(r.reviewer_id).recommendation === r.recommendation ? '(bez zmiany)' : '(zmiana głosu)')}</p>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3"><div><h4 className="text-sm mb-1">Przed</h4><Review review={initial.get(r.reviewer_id)} profile={profiles.get(r.reviewer_id)}/></div><div><h4 className="text-sm mb-1">Po</h4><Review review={r} profile={profiles.get(r.reviewer_id)}/></div></div>
      </div>)}
      {r3 && <p>Decyzja po dyskusji: <Vote value={r3.recommendation}/> — {r3.justification}</p>}
    </div>}
    {tab === 'decisions' && <div className="space-y-3">
      {(run.results || []).map(r => {
        const weighted = r.strategy === 'expertise_weighted' || r.strategy === 'reviewer_discussion'
        const breakdown = r.strategy === 'adaptive_editorial' ? null : voteBreakdown(r.strategy === 'reviewer_discussion' ? revised : run.reviews, run.reviewers, weighted)
        return <article key={r.strategy} className="rounded-lg border border-border p-4 space-y-2">
          <h3 className="font-semibold">{strategyNames[r.strategy] || r.strategy}: <Vote value={r.recommendation}/></h3>
          {breakdown && <div className="text-sm space-y-1"><p>{weighted ? 'Wagi kompetencji' : 'Liczba głosów'}: ACCEPT = {breakdown.accept.toFixed(weighted ? 2 : 0)}, REJECT = {breakdown.reject.toFixed(weighted ? 2 : 0)}</p><ul className="list-disc pl-5">{breakdown.rows.map(row => <li key={row.id}>{profiles.get(row.id)?.name || row.id}: {label(row.vote)} × {row.weight}</li>)}</ul></div>}
          {r.strategy === 'adaptive_editorial' && <p className="text-sm">{r4.metadata?.mode === 'fast_path' ? 'Jednomyślność — automatyczna decyzja bez redaktora LLM.' : r4.metadata?.mode === 'editor_escalation' ? 'Rozbieżność — decyzja agenta EditorAgent.' : r4.metadata?.mode === 'dual_editor' ? 'Rozbieżność — rekomendacja AE, następnie decyzja EiC.' : 'Brak zapisanego trybu decyzji.'}</p>}
          {r.metadata?.mode === 'dual_editor' && <div className="space-y-2">{r.metadata.ae_history?.map((a,i)=><div key={i} className="border border-border rounded p-3"><h4>AE – rekomendacja {i+1}: <Vote value={a.recommendation}/></h4><p>{a.justification}</p></div>)}{r.metadata.extra_reviews?.map(e=><Review key={e.profile.id} profile={e.profile} review={e.review}/>)}<h4 className="font-semibold">EiC – decyzja końcowa</h4></div>}
          <p className="whitespace-pre-wrap break-words">{r.justification || 'Brak zapisanego uzasadnienia.'}</p>
        </article>
      })}
      {!run.results?.length && <p>Brak ukończonych strategii.</p>}
      {Object.entries(run.strategy_errors || {}).map(([id, msg]) => <p key={id} className="text-red-400">{strategyNames[id] || id}: {msg}</p>)}
    </div>}
    {tab === 'reference' && <><Reference data={run}/>{(run.results || []).map(r => <p key={r.strategy}>{strategyNames[r.strategy] || r.strategy}: {r.unresolved ? 'Nierozstrzygnięta' : r.correct ? 'Zgodna ze wzorcem' : 'Niezgodna ze wzorcem'}</p>)}</>}
  </section>
}
