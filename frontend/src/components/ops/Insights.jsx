import { useState } from 'react'
import { siteBenchmark, siteProjections, siteScore } from '../../opsApi'
import { AsyncView, Badge, CoverageBadge, Field, Notice, OriginBadge, Panel } from './ui'
import { num, useAsync } from './helpers'

const COMPONENTS = { water: 'Water saving potential', energy: 'Energy saving potential', waste: 'Waste recovery potential',
  co2: 'CO₂ reduction', urgency: 'Urgency', feasibility: 'Feasibility' }

const Needs = ({ needs }) => <ul className="list-disc pl-5 text-sm text-slate-300">{needs.map(n => <li key={n}>{n}</li>)}</ul>

export function Score({ site }) {
  const score = useAsync(() => siteScore(site.id), [site.id])
  return (
    <Panel title="RE:GEN Score">
      <AsyncView state={score} isEmpty={() => false}>
        {data => {
          if (data.status === 'disabled') return <Needs needs={data.needs} />
          return (
            <div className="space-y-3">
              {data.status === 'partial' ? (
                <div className="flex flex-wrap items-baseline gap-3">
                  <p className="text-4xl font-black text-white" aria-label="Facility score">{data.score}<span className="text-base text-slate-400"> / 100</span></p>
                  <Badge color="#eab308">Partial: {data.weighting_covered_pct}% of the weighting has evidence</Badge>
                  <Badge>{data.rating}</Badge><OriginBadge origin={data.data_origin} />
                </div>
              ) : <><Notice>Insufficient evidence: no score is shown.</Notice><Needs needs={data.needs} /></>}
              <p className="text-xs text-slate-400">{data.note}</p>
              <div className="ops-scroll"><table className="ops-table"><thead><tr><th>Component</th><th>Value</th><th>Basis</th></tr></thead>
                <tbody>
                  {data.components.map(c => <tr key={c.key}><td>{COMPONENTS[c.key]}</td><td>{c.value}</td><td>{c.basis} Weight {Math.round(c.weight * 100)}%.</td></tr>)}
                  {Object.entries(data.unavailable).map(([key, why]) => <tr key={key}><td>{COMPONENTS[key]}</td><td>Unavailable</td><td>{why}</td></tr>)}
                </tbody></table></div>
            </div>)
        }}
      </AsyncView>
    </Panel>
  )
}

function Figure({ title, value }) {
  if (value.status !== 'estimate') {
    return <div className="glass-card p-3"><h4 className="text-xs text-slate-400">{title}</h4><p className="text-sm text-slate-300">Unavailable. {value.needs.join(' ')}</p></div>
  }
  const { financial, emissions } = value
  return (
    <div className="glass-card p-3">
      <h4 className="text-xs text-slate-400">{title}</h4>
      <p className="text-lg font-semibold">{num(value.quantity_per_year, 0)} {value.unit} / year</p>
      <p className="text-sm">{financial.status === 'estimate' ? `${num(financial.amount, 2)} ${financial.currency} / year` : `No value: ${financial.needs.join(' ')}`}</p>
      <p className="text-sm">{emissions.status === 'estimate' ? `${num(emissions.kg_co2e, 1)} kg CO₂e / year` : `No emissions figure: ${emissions.needs.join(' ')}`}</p>
      <p className="text-[11px] text-slate-400 mt-1">{value.basis}{value.judged_days ? ` ${value.meters_used} of ${value.meters_total} meters, ${num(value.judged_days, 1)} judged days.` : ''}</p>
      {financial.status === 'estimate' && <p className="text-[11px] text-slate-400">{financial.basis}</p>}
      {emissions.status === 'estimate' && <p className="text-[11px] text-slate-400">{emissions.basis}</p>}
    </div>
  )
}

export function Projections({ site }) {
  const [typed, setTyped] = useState('')
  const [share, setShare] = useState(null)
  const projections = useAsync(() => siteProjections(site.id, share ? { reduction_pct: share } : {}), [site.id, share])
  const valid = Number(typed) > 0 && Number(typed) <= 100
  return (
    <div className="space-y-4">
      <Panel title="Impact projections">
        <form className="flex flex-wrap items-end gap-2" onSubmit={e => { e.preventDefault(); setShare(valid ? Number(typed) : null) }}>
          <Field label="Assumed share of the excess removed (%)" hint="Your assumption; nothing is assumed for you."><input type="number" min="1" max="100" className="ops-input" value={typed} onChange={e => setTyped(e.target.value)} /></Field>
          <button type="submit" className="ops-btn" disabled={typed !== '' && !valid}>Apply</button>
        </form>
      </Panel>
      <AsyncView state={projections} isEmpty={() => false}>
        {data => (
          <div className="space-y-4">
            {data.status !== 'ok' && <><Notice>Insufficient data for a projection.</Notice><Needs needs={data.needs} /></>}
            {data.resources.map(r => (
              <Panel key={r.resource} title={r.resource === 'water' ? 'Water' : 'Electricity'}>
                <div className="grid gap-3 md:grid-cols-2">
                  <Figure title="Potential (if the excess disappeared entirely)" value={r.potential} />
                  <Figure title={`Estimated${r.estimated.assumed_reduction_pct ? ` (assuming ${r.estimated.assumed_reduction_pct}% removed)` : ''}`} value={r.estimated} />
                </div>
              </Panel>))}
            <Panel title="Verified realized savings (measured)">
              {data.verified.length ? <ul className="text-sm space-y-1">{data.verified.map(v => (
                <li key={v.id}>{num(v.quantity, 1)} {v.unit}{v.amount_minor != null && ` · ${num(v.amount_minor / 100, 2)} ${v.currency}`} · {v.period_start} to {v.period_end}</li>))}</ul>
                : <p className="text-sm text-slate-400">None. A saving appears here only after a work order is verified with measurements.</p>}
              <p className="text-xs text-slate-400 mt-2">{data.note}</p>
            </Panel>
          </div>)}
      </AsyncView>
    </div>
  )
}

export function Benchmarking({ site }) {
  const [days, setDays] = useState(7)
  const result = useAsync(() => siteBenchmark(site.id, { days }), [site.id, days])
  return (
    <Panel title="Benchmarking" action={
      <select aria-label="Benchmark period" className="ops-input" style={{ width: 170 }} value={days} onChange={e => setDays(Number(e.target.value))}>
        {[1, 7, 30].map(d => <option key={d} value={d}>Last {d} complete day{d > 1 ? 's' : ''}</option>)}</select>}>
      <AsyncView state={result} isEmpty={() => false}>
        {data => {
          if (data.status === 'disabled') return <Needs needs={data.needs} />
          const { intensity, comparison } = data
          return (
            <div className="space-y-3 text-sm">
              <p className="text-xs text-slate-400">{data.period.start} to {data.period.end} <OriginBadge origin={data.data_origin} /></p>
              <ul className="space-y-1">{data.site_totals.map(t => (
                <li key={t.resource} className="flex flex-wrap items-center gap-2">{t.resource}: {t.total == null ? 'no data' : `${num(t.total, 1)} ${t.unit}`}<CoverageBadge status={t.status} coverage={t.coverage} /></li>))}
                {!data.site_totals.length && <li className="text-slate-400">No metered consumption in this period.</li>}</ul>
              <h4 className="text-xs text-slate-400">Intensity from your own figures</h4>
              {intensity.status === 'ok'
                ? <><ul>{intensity.items.map(i => <li key={i.resource}>{i.resource}: {i.value == null ? i.reason : `${num(i.value, 3)} ${i.unit}`}</li>)}</ul>
                  <p className="text-xs text-slate-400">Denominator {intensity.denominator_value} {intensity.denominator} (source: {intensity.denominator_source}).</p></>
                : <Needs needs={intensity.needs} />}
              <h4 className="text-xs text-slate-400">Comparison with a published reference</h4>
              {comparison.status === 'ok' ? (
                <>
                  <ul className="space-y-1">{['water', 'energy'].map(key => (comparison[key].available
                    ? <li key={key}>{key}: {comparison[key].value_per_occupant_per_day} {comparison[key].unit}, {comparison[key].label} (typical {comparison[key].reference_range.typical_lower}–{comparison[key].reference_range.typical_upper}). {comparison[key].source_note}</li>
                    : <li key={key} className="text-slate-400">{key}: {comparison[key].reason}</li>))}</ul>
                  <p className="text-xs text-slate-400">{comparison.reference_group} · {comparison.source}, reviewed {comparison.last_verified}. {comparison.disclaimer}</p>
                </>
              ) : <Needs needs={comparison.needs} />}
            </div>)
        }}
      </AsyncView>
    </Panel>
  )
}
