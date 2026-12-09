import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { deviceAggregates, explainIntelligence, listAlerts, siteIntelligence } from '../../opsApi'
import { AsyncView, Badge, CoverageBadge, DateRange, Notice, OriginBadge, Panel, SeverityBadge, StatusBadge } from './ui'
import { ago, fmtTime, num, rangeBounds, useAction, useAsync, useSiteDevices } from './helpers'
import { devicesFor } from './model'

export function Freshness({ health }) {
  if (!health) return <Badge>unknown</Badge>
  const stale = health.metrics.filter(m => m.stale).length
  const cal = health.metrics.filter(m => m.calibration !== 'valid').length
  return (
    <span className="inline-flex flex-wrap gap-1 items-center">
      <StatusBadge status={health.status} />
      <span className="text-xs text-slate-400">seen {ago(health.last_seen)}</span>
      {stale > 0 && <Badge color="#eab308">{stale} stale metric{stale > 1 ? 's' : ''}</Badge>}
      {cal > 0 && <Badge color="#f59e0b" title="Calibration is missing, expired or failed.">calibration</Badge>}
    </span>
  )
}

function Kpi({ label, value, tone }) {
  return (
    <div className="glass-card p-3">
      <p className="text-xs text-slate-400">{label}</p>
      <p className="text-2xl font-semibold mt-1" style={{ color: tone || '#e2e8f0' }}>{value}</p>
    </div>
  )
}

function SignalList({ section, label, limit = 8, onMore }) {
  if (!section) return null
  return (
    <Panel title={`${label} intelligence`}>
      {section.status !== 'ok' ? (
        <Notice>Insufficient data: {(section.needs || []).join(' ')}</Notice>
      ) : (
        <div className="space-y-2">
          {section.signals.length === 0 && <p className="text-sm text-emerald-300">No investigation signals in the last {section.window_days} days.</p>}
          {section.signals.slice(0, limit).map(s => (
            <article key={s.id + s.observed_at} className="border border-slate-700/50 rounded-lg p-3">
              <div className="flex flex-wrap items-center gap-2"><SeverityBadge severity={s.severity} /><OriginBadge origin={s.data_origin} />
                <strong className="text-sm">{s.title}</strong></div>
              <p className="text-xs text-slate-400 mt-1">{s.interpretation} {s.observed_at && `Observed ${fmtTime(s.observed_at)}.`}</p>
              {s.evidence?.financial?.status === 'estimate' && (
                <p className="text-xs text-amber-300 mt-1">Estimated value {num(s.evidence.financial.amount, 0)} {s.evidence.financial.currency} — projected, not verified.</p>)}
              {s.evidence?.financial?.status === 'insufficient_data' && <p className="text-xs text-slate-400 mt-1">No financial estimate: {s.evidence.financial.needs?.[0]}</p>}
            </article>
          ))}
          {section.recommendations?.length > 0 && (
            <div><h4 className="text-xs text-slate-400 mt-3 mb-1">Investigation recommendations</h4>
              <ul className="text-sm list-disc pl-5 space-y-1">{section.recommendations.map(r => <li key={r.signal_type}>{r.action} <span className="text-xs text-slate-400">({r.requires})</span></li>)}</ul></div>)}
          {section.water_balance?.length > 0 && section.water_balance[0].parent && (
            <p className="text-xs text-slate-400">Water balance: {section.water_balance.map(b => b.unaccounted_pct != null ? `${b.parent.split(':')[1]} unaccounted ${b.unaccounted_pct}%` : 'insufficient data').join('; ')}</p>)}
          {section.meters?.some(m => m.total_status) && (
            <ul aria-label={`${label} meter totals, last ${section.window_days} days`} className="text-xs text-slate-300 space-y-1">
              {section.meters.filter(m => m.total_status).slice(0, 12).map(m => {
                const total = m.total_l ?? m.total_kwh
                return <li key={m.device_id + m.metric} className="flex flex-wrap gap-2 items-center"><span>{m.metric}: {total == null ? 'no total' : `${m.total_status === 'partial' ? 'at least ' : ''}${num(total, 1)} ${m.unit}`}</span><CoverageBadge status={m.total_status} coverage={m.coverage} /></li>
              })}
            </ul>)}
          {section.meters_total > section.meters?.length && <p className="text-xs text-slate-400">Showing {section.meters.length} of {section.meters_total} metrics.</p>}
          {(section.signals_total ?? section.signals.length) > limit && <p className="text-xs text-slate-400">Showing {limit} of {section.signals_total ?? section.signals.length} signals; critical first. See Alerts for the full list.
            {onMore && <button type="button" className="ops-chip ml-2" onClick={onMore}>More on {label.toLowerCase()}</button>}</p>}
          {section.solar?.generated_kwh != null && <p className="text-xs text-slate-400">Measured solar: {num(section.solar.generated_kwh)} kWh ({num(section.solar.share_of_consumption_pct)}% of metered consumption).</p>}
        </div>
      )}
    </Panel>
  )
}

export function TrendPanel({ devices, emptyText }) {
  const options = useMemo(() => devices.flatMap(d => d.metrics.filter(m => m.kind !== 'state').map(m => ({ key: `${d.id}|${m.key}`, label: `${d.name} · ${m.key}`, device: d, metric: m }))), [devices])
  const [selected, setSelected] = useState(options[0]?.key)
  const [range, setRange] = useState({ days: 7 })
  const option = options.find(o => o.key === selected) || options[0]
  const bounds = rangeBounds(range)
  const resolution = (new Date(bounds.end) - new Date(bounds.start)) / 86400000 > 8 ? 'day' : 'hour'
  const state = useAsync(() => option ? deviceAggregates(option.device.id, { metric: option.metric.key, resolution, ...bounds }) : Promise.resolve(null),
    [option?.key, resolution, bounds.start.slice(0, 13), bounds.end.slice(0, 13)])
  if (!options.length) return <Panel title="Resource trends"><Notice>{emptyText || 'No measuring devices are registered for this site yet. Add one under Assets & devices.'}</Notice></Panel>
  const field = data => (data.kind === 'instant' ? 'average' : data.kind === 'state' ? 'on_seconds' : 'total')
  return (
    <Panel title="Resource trends" action={<DateRange value={range} onChange={setRange} />}>
      <label className="text-xs text-slate-400 block mb-3">Metric
        <select className="ops-input mt-1" value={option.key} onChange={e => setSelected(e.target.value)}>
          {options.map(o => <option key={o.key} value={o.key}>{o.label}</option>)}
        </select></label>
      <AsyncView state={state} isEmpty={d => !d || d.buckets.length === 0} empty="No observations in this period.">
        {data => {
          const rows = [...data.buckets].reverse().map(b => ({ ...b, label: resolution === 'hour' ? new Date(b.start).toLocaleString([], { weekday: 'short', hour: '2-digit' }) : new Date(b.start).toLocaleDateString([], { month: 'short', day: 'numeric' }), value: b[field(data)] }))
          const Chart = data.kind === 'instant' ? LineChart : BarChart
          return (
            <>
              <div className="flex flex-wrap gap-2 items-center mb-2 text-xs text-slate-400"><OriginBadge origin={data.data_origin} /><span>Unit: {data.unit}</span>
                <span>Timezone: {data.timezone}</span><span>{rows.filter(r => r.status !== 'complete').length} period(s) not completely measured</span></div>
              <div role="img" aria-label={`${option.label} ${resolution} values`} style={{ width: '100%', height: 240 }}>
                <ResponsiveContainer>
                  <Chart data={[...rows].reverse()} margin={{ left: 0, right: 8, top: 8 }}>
                    <CartesianGrid stroke="rgba(148,163,184,.15)" /><XAxis dataKey="label" tick={{ fill: '#94a3b8', fontSize: 11 }} minTickGap={24} />
                    <YAxis tick={{ fill: '#94a3b8', fontSize: 11 }} width={48} /><Tooltip contentStyle={{ background: '#0d1829', border: '1px solid #1e3a5f' }} />
                    {data.kind === 'instant' ? <Line type="monotone" dataKey="value" stroke="#00e5ff" dot={false} /> : <Bar dataKey="value" fill="#00e5ff" />}
                  </Chart>
                </ResponsiveContainer>
              </div>
              <details className="mt-2"><summary className="text-xs text-slate-400 cursor-pointer">Table, most recent first</summary>
                <div className="ops-scroll max-h-64 overflow-y-auto" tabIndex={0} role="region" aria-label="Trend values"><table className="ops-table"><thead><tr><th>Period start</th><th>Value ({data.unit})</th><th>Coverage</th><th>Obs.</th><th>Flags</th></tr></thead>
                  <tbody>{rows.map(r => <tr key={r.start}><td>{fmtTime(r.start)}</td><td>{num(r.value, 2)}</td><td><CoverageBadge status={r.status} coverage={r.coverage} /></td><td>{r.observations}</td><td>{r.flags.join(', ') || '—'}</td></tr>)}</tbody></table></div>
              </details>
            </>
          )
        }}
      </AsyncView>
    </Panel>
  )
}

export function UsageHeatmap({ devices }) {
  const options = devices.flatMap(d => d.metrics.filter(m => m.kind === 'counter' || m.kind === 'interval').map(m => ({ key: `${d.id}|${m.key}`, label: `${d.name} · ${m.key}`, device: d, metric: m })))
  const [selected, setSelected] = useState(options[0]?.key)
  const option = options.find(o => o.key === selected) || options[0]
  const end = new Date(); end.setMinutes(0, 0, 0)
  const state = useAsync(() => option ? deviceAggregates(option.device.id, { metric: option.metric.key, resolution: 'hour', start: new Date(end - 7 * 86400000).toISOString(), end: end.toISOString() }) : Promise.resolve(null), [option?.key])
  if (!options.length) return null
  return (
    <Panel title="Usage heatmap (last 7 days, hour of day)">
      <select aria-label="Heatmap metric" className="ops-input mb-3" value={option.key} onChange={e => setSelected(e.target.value)}>{options.map(o => <option key={o.key} value={o.key}>{o.label}</option>)}</select>
      <AsyncView state={state} isEmpty={d => !d || d.buckets.length === 0} empty="No hourly data yet.">
        {data => {
          const cells = {}; let max = 0
          data.buckets.forEach(b => { const t = new Date(b.start); const day = t.toLocaleDateString([], { weekday: 'short', day: 'numeric' }); (cells[day] ||= {})[t.getHours()] = b.total; max = Math.max(max, b.total ?? 0) })
          return (
            <div className="ops-scroll" role="table" aria-label="Hourly usage heatmap">
              {Object.entries(cells).reverse().map(([day, hours]) => (
                <div key={day} role="row" className="flex items-center gap-px mb-px"><span className="w-16 shrink-0 text-[11px] text-slate-400">{day}</span>
                  {Array.from({ length: 24 }, (_, h) => { const v = hours[h]; const a = v == null ? 0 : max ? 0.12 + 0.88 * v / max : 0.12
                    return <span key={h} role="cell" title={`${day} ${h}:00 — ${v == null ? 'no data' : num(v, 2) + ' ' + data.unit}`} className="h-5 flex-1 min-w-[10px] rounded-sm" style={{ background: v == null ? 'rgba(148,163,184,.08)' : `rgba(0,229,255,${a})` }} /> })}
                </div>))}
              <p className="text-[11px] text-slate-400 mt-2">Brighter = higher use ({data.unit}). Grey = no data. Each row is a local day in {data.timezone}.</p>
            </div>
          )
        }}
      </AsyncView>
    </Panel>
  )
}

function Attention({ alerts, onNavigate }) {
  const list = alerts.data?.alerts || []
  return (
    <Panel title="Needs attention" action={list.length > 0 && onNavigate && <button type="button" className="ops-btn" onClick={() => onNavigate('alerts')}>All alerts</button>}>
      <AsyncView state={alerts} isEmpty={d => !d.alerts.length} empty="No active alerts.">
        {() => <ul className="text-sm space-y-2">{list.slice(0, 5).map(a => <li key={a.id} className="flex flex-wrap items-center gap-2"><SeverityBadge severity={a.severity} />{a.title}</li>)}</ul>}
      </AsyncView>
    </Panel>
  )
}

/** One data source, four views: overview, live monitoring, water and energy. */
export default function LiveDashboard({ site, view = 'overview', onNavigate }) {
  const devices = useSiteDevices(site.id)
  const intel = useAsync(() => (view === 'live' ? Promise.resolve(null) : siteIntelligence(site.id)), [site.id, view])
  const alerts = useAsync(() => listAlerts({ site_id: site.id, status: 'active', limit: 200 }), [site.id])
  const [explanation, setExplanation] = useState(null)
  const explain = useAction()
  const cloud = site.config?.policies?.allow_cloud_ai
  const resource = view === 'water' || view === 'energy' ? view : null
  const name = resource === 'water' ? 'Water' : 'Energy'
  const signals = (data, key, label) => (site.config?.modules && !site.config.modules.includes(key) ? null
    : <SignalList section={data[key]} label={label} limit={view === 'overview' ? 2 : 8} onMore={view === 'overview' && onNavigate ? () => onNavigate(key) : undefined} />)
  return (
    <div className="space-y-4">
      {site.data_origin === 'simulated' && <Notice>This facility holds simulated data only. It is not evidence about a physical building.</Notice>}
      <AsyncView state={devices} isEmpty={() => false}>
        {list => {
          if (list.length === 0) {
            return (
              <div className="ops-empty-card">
                <h3 className="text-base font-semibold text-white">No meters connected yet</h3>
                <p className="text-sm text-slate-400">Readings, trends and alerts appear after a registered device reports. Nothing is estimated in the meantime.</p>
                {onNavigate && <button type="button" className="ops-btn ops-btn-primary" onClick={() => onNavigate('assets')}>Register a device</button>}
              </div>
            )
          }
          const online = list.filter(d => d.health?.status === 'online').length
          const critical = alerts.data?.alerts.filter(a => a.severity === 'critical').length ?? '—'
          const oldest = list.filter(d => d.health?.last_seen).map(d => d.health.last_seen).sort()[0]
          const shown = resource ? devicesFor(list, resource) : list
          return (
            <div className="space-y-4">
              {view === 'overview' && (
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                  <Kpi label="Active alerts" value={alerts.data?.alerts.length ?? '—'} tone={critical > 0 ? '#ef4444' : undefined} />
                  <Kpi label="Critical" value={critical} tone={critical > 0 ? '#ef4444' : undefined} />
                  <Kpi label="Devices online" value={`${online} / ${list.length}`} tone={online < list.length ? '#eab308' : '#22c55e'} />
                  <Kpi label="Oldest device contact" value={oldest ? ago(oldest) : 'no data'} />
                </div>)}
              {view === 'live' && (
                <Panel title="Data freshness and calibration">
                  <div className="ops-scroll"><table className="ops-table"><thead><tr><th>Device</th><th>Status</th><th>Origin</th></tr></thead>
                    <tbody>{list.map(d => <tr key={d.id}><td>{d.name}</td><td><Freshness health={d.health} /></td><td><OriginBadge origin={d.simulated ? 'simulated' : 'real'} /></td></tr>)}</tbody></table></div>
                </Panel>)}
              {view !== 'overview' && (
                <>
                  <TrendPanel key={view} devices={shown} emptyText={resource && `No ${resource} measurements are registered for this facility. Add a ${resource} meter under Assets & devices.`} />
                  <UsageHeatmap key={`${view}-heat`} devices={shown} />
                </>)}
            </div>
          )
        }}
      </AsyncView>
      {view === 'overview' && <Attention alerts={alerts} onNavigate={onNavigate} />}
      {view !== 'live' && (
        <AsyncView state={intel} isEmpty={d => !d}>
          {data => (
            <div className="grid gap-4 ops-grid-2" style={{ gridTemplateColumns: resource ? '1fr' : 'repeat(auto-fit,minmax(320px,1fr))' }}>
              {(!resource || resource === 'water') && signals(data, 'water', 'Water')}
              {(!resource || resource === 'energy') && signals(data, 'energy', 'Energy')}
              {resource && !data[resource] && <p className="ops-empty">{name} analysis is not available for this facility.</p>}
            </div>)}
        </AsyncView>)}
      {view === 'overview' && (
        <Panel title="Plain-language interpretation (optional)">
          <p className="text-xs text-slate-400 mb-2">Numbers always come from deterministic calculations. {cloud ? 'This site allows cloud AI; each request needs your confirmation.' : 'Cloud AI is off for this site; only a local model or the deterministic summary is used.'}</p>
          <button type="button" className="ops-btn" disabled={explain.pending} onClick={() => explain.run(async () => setExplanation(await explainIntelligence(site.id, false)))}>
            {explain.pending ? 'Interpreting…' : 'Explain current signals'}</button>
          {cloud && <button type="button" className="ops-btn ml-2" disabled={explain.pending} onClick={() => window.confirm('Send this site\'s signal summary to the configured cloud AI provider?') && explain.run(async () => setExplanation(await explainIntelligence(site.id, true)))}>Explain with cloud AI…</button>}
          {explain.error && <Notice kind="error">{explain.error}</Notice>}
          {explanation && (
            <div className="mt-3 text-sm"><Badge color={explanation.interpretation.used_ai ? '#a78bfa' : '#94a3b8'}>{explanation.interpretation.used_ai ? `AI-assisted · ${explanation.interpretation.provider}` : 'Deterministic summary'}</Badge>
              <p className="mt-2 whitespace-pre-line">{explanation.interpretation.text}</p>
              {explanation.interpretation.structured?.items.map(i => (
                <p key={i.signal_id} className="text-xs text-slate-400 mt-1">{i.title}: {i.evidence.map(e => `${e.field.replaceAll('_', ' ')} ${e.value} ${e.unit}`).join(', ')}. {i.checks.map(c => c.text).join(' ')}</p>))}</div>)}
        </Panel>)}
    </div>
  )
}
