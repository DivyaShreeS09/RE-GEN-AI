import { useEffect, useState } from 'react'
import { downloadReportJob, listReportJobs, requestReportJob, siteReport } from '../../opsApi'
import { AsyncView, Badge, CoverageBadge, Notice, OriginBadge, Panel, SeverityBadge, StatusBadge } from './ui'
import { fmtTime, num, siteDay, useAction, useAsync } from './helpers'

function saveJson(data, name) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
  const a = document.createElement('a'); a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** Reports built by the monitoring worker, so a long period never holds a browser request open. */
export function BackgroundReports({ site, range, pollMs = 5000 }) {
  const jobs = useAsync(() => listReportJobs(site.id), [site.id])
  const action = useAction()
  const reload = jobs.reload
  const waiting = jobs.data?.jobs.some(j => j.status === 'queued' || j.status === 'running')
  useEffect(() => {
    if (!waiting) return undefined
    const timer = setInterval(reload, pollMs)
    return () => clearInterval(timer)
  }, [waiting, reload, pollMs])
  const request = () => action.run(async () => { await requestReportJob(site.id, range); reload() })
  const fetchResult = job => action.run(async () => saveJson(await downloadReportJob(job.id), `regen-report-${site.name}-${job.start}_${job.end}.json`))
  return (
    <Panel title="Background reports" action={<button type="button" className="ops-btn" disabled={action.pending} onClick={request}>Prepare in background</button>}>
      <p className="text-xs text-slate-400">For long periods. The monitoring worker builds the report; results are kept for 30 days.</p>
      {action.error && <p role="alert" className="text-sm text-red-300 mt-2">{action.error}</p>}
      <AsyncView state={jobs} isEmpty={d => !d.jobs.length} empty="No background reports requested yet.">
        {d => <ul className="text-sm space-y-2 mt-2" aria-live="polite">{d.jobs.map(j => <li key={j.id} className="flex flex-wrap items-center gap-2">
          <span>{j.start} → {j.end}</span><StatusBadge status={j.status} />
          {(j.status === 'queued' || j.status === 'running') && <progress max="100" value={j.progress} aria-label={`Report ${j.start} to ${j.end} progress`} />}
          {(j.status === 'failed' || j.status === 'refused') && <span className="text-red-300">{j.error}</span>}
          {j.status === 'done' && <button type="button" className="ops-btn" onClick={() => fetchResult(j)} aria-label={`Download report ${j.start} to ${j.end}`}>Download</button>}
        </li>)}</ul>}
      </AsyncView>
    </Panel>)
}

export default function Reports({ site }) {
  const yesterday = siteDay(site.config?.timezone, 1)
  const [range, setRange] = useState({ start: siteDay(site.config?.timezone, 7), end: yesterday })
  const report = useAsync(() => siteReport(site.id, range), [site.id, range.start, range.end])
  const download = r => saveJson(r, `regen-report-${site.name}-${r.period.start}_${r.period.end}.json`)
  return (
    <div className="space-y-4">
      <Panel title="Evidence-backed site report" action={<div className="flex flex-wrap gap-2 items-end">
        <label className="text-xs text-slate-400">From<input type="date" className="ops-input" value={range.start} max={range.end} onChange={e => setRange({ ...range, start: e.target.value })} /></label>
        <label className="text-xs text-slate-400">To<input type="date" className="ops-input" value={range.end} min={range.start} max={yesterday} onChange={e => setRange({ ...range, end: e.target.value })} /></label>
        <button type="button" className="ops-btn" onClick={() => window.print()}>Print</button>
        {report.data && <button type="button" className="ops-btn" onClick={() => download(report.data)}>Download JSON</button>}</div>}>
        <p className="text-xs text-slate-400">Whole completed local days only. Every figure is computed from stored observations, alerts, work orders and recorded outcomes.</p>
      </Panel>
      <BackgroundReports key={site.id} site={site} range={range} />
      <AsyncView state={report} isEmpty={() => false}>
        {r => (
          <div className="space-y-4" id="regen-report">
            {r.banner && <Notice>{r.banner}</Notice>}
            <Panel title={`${r.site.name} · ${r.period.start} → ${r.period.end}`}>
              <p className="text-xs text-slate-400">Generated {fmtTime(r.generated_at)} by {r.generated_by} · configuration v{r.site.config_version} · {r.site.timezone} · <OriginBadge origin={r.site.data_origin} /></p>
              <h4 className="text-xs text-slate-400 mt-3">Site totals (child meters excluded)</h4>
              <div className="flex flex-wrap gap-4 mt-1">{r.consumption.site_totals.length ? r.consumption.site_totals.map(t => <div key={t.resource + t.unit} className="glass-card px-3 py-2"><p className="text-xs text-slate-400">{t.resource}</p><p className="text-lg font-semibold">{t.total == null ? 'No data' : `${t.status === 'partial' ? 'at least ' : ''}${num(t.total, 1)} ${t.unit}`}</p><CoverageBadge status={t.status} coverage={t.coverage} />{t.status !== 'complete' && <p className="text-[11px] text-slate-400 mt-1 max-w-56">{t.meaning}</p>}</div>) : <p className="text-sm text-slate-400">No metered consumption in this period.</p>}</div>
              <div className="ops-scroll mt-3"><table className="ops-table"><thead><tr><th>Meter</th><th>Total</th><th>Coverage</th><th>Complete days</th><th>Flags</th></tr></thead><tbody>
                {r.consumption.meters.map(m => <tr key={m.device_id + m.metric}><td>{m.device_name} · {m.metric}{!m.counted_in_site_total && <span className="text-[11px] text-slate-400"> (child meter)</span>}</td><td>{m.total == null ? 'no data' : `${num(m.total, 1)} ${m.unit}`}</td><td><CoverageBadge status={m.status} coverage={m.coverage} /></td><td>{m.days_complete} / {m.days_in_period}</td><td>{m.flags.join(', ') || '—'}</td></tr>)}</tbody></table></div>
              {r.intensity?.status === 'ok' && (
                <p className="text-xs text-slate-400 mt-2">Intensity ({r.intensity.denominator_value} {r.intensity.denominator}, source: {r.intensity.denominator_source}): {r.intensity.items.map(i => `${i.resource} ${i.value == null ? 'not derived (period incomplete)' : `${num(i.value, 3)} ${i.unit}`}`).join('; ') || 'no metered resources'}</p>)}
            </Panel>
            <div className="grid gap-4 lg:grid-cols-2">
              <Panel title={`Alerts (${r.alerts.total})`}>
                <ul className="text-sm space-y-1">{r.alerts.items.map(a => <li key={a.id}><SeverityBadge severity={a.severity} /> <StatusBadge status={a.status} /> {a.title}</li>)}{r.alerts.total === 0 && <li className="text-slate-400">No alerts in this period.</li>}</ul></Panel>
              <Panel title={`Work orders (${r.work_orders.total})`}>
                <ul className="text-sm space-y-1">{r.work_orders.items.map(o => <li key={o.id}><StatusBadge status={o.status} /> {o.title} {o.verified && <Badge color="#22c55e">measured</Badge>}</li>)}{r.work_orders.total === 0 && <li className="text-slate-400">None.</li>}</ul></Panel>
            </div>
            <Panel title="Outcomes (never combined across categories)">
              {Object.keys(r.outcomes.totals_minor_by_category).length === 0 ? <p className="text-sm text-slate-400">No financial outcomes are claimed for this period.</p> :
                <ul className="text-sm">{Object.entries(r.outcomes.totals_minor_by_category).map(([c, v]) => <li key={c}>{c.replaceAll('_', ' ')}: {Object.entries(v).map(([cur, x]) => `${num(x / 100, 2)} ${cur}`).join(', ')}</li>)}</ul>}
            </Panel>
            <Panel title="Limitations"><ul className="list-disc pl-5 text-sm space-y-1">{r.limitations.map(l => <li key={l}>{l}</li>)}</ul></Panel>
          </div>)}
      </AsyncView>
    </div>)
}
