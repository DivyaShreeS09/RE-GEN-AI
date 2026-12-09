import { SEVERITY } from './helpers'

export function AsyncView({ state, children, empty, isEmpty }) {
  if (state.status === 'loading' && !state.data) return <p role="status" className="p-4 text-sm text-slate-400">Loading…</p>
  if (state.status === 'error') {
    return (
      <div role="alert" className="glass-card-red p-4 text-sm text-red-300">
        <p>{state.error}</p>
        <button type="button" className="ops-btn mt-3" onClick={state.reload}>Retry</button>
      </div>
    )
  }
  if (isEmpty?.(state.data)) return <p className="p-4 text-sm text-slate-400">{empty || 'Nothing to show yet.'}</p>
  return <div aria-busy={state.status === 'loading'}>{children(state.data)}</div>
}

const STATUS_COLOR = { open: '#ef4444', acknowledged: '#eab308', resolved: '#22c55e', online: '#22c55e', stale: '#eab308', offline: '#ef4444', never_seen: '#94a3b8',
  pending: '#94a3b8', revoked: '#ef4444', active: '#22c55e' }

export function Badge({ children, color = '#94a3b8', title }) {
  return <span title={title} className="inline-block px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap"
    style={{ color, border: `1px solid ${color}55`, background: `${color}14` }}>{children}</span>
}
export const SeverityBadge = ({ severity }) => <Badge color={SEVERITY[severity] || '#94a3b8'}>{severity}</Badge>
export const StatusBadge = ({ status }) => <Badge color={STATUS_COLOR[status] || '#94a3b8'}>{String(status).replaceAll('_', ' ')}</Badge>

/** Simulated data is never presented as live: it always carries this explicit label. */
export function OriginBadge({ origin }) {
  return origin === 'simulated'
    ? <Badge color="#f59e0b" title="Produced by the RE:GEN AI simulator; not from physical hardware.">SIMULATED</Badge>
    : <Badge color="#22c55e" title="A real (not simulated) source. This says nothing about how recent its data is; see the freshness status.">REAL SOURCE</Badge>
}

const COVERAGE = { complete: ['#22c55e', 'complete'], estimated: ['#38bdf8', 'estimated'], partial: ['#eab308', 'partial'], unavailable: ['#94a3b8', 'no data'] }

/** How much of a period the readings actually evidence. A partial figure is never presented as a full total. */
export function CoverageBadge({ status, coverage }) {
  const [color, label] = COVERAGE[status] || COVERAGE.unavailable
  const pct = coverage != null && status !== 'unavailable' ? ` ${Math.floor(coverage * 100)}%` : ''
  return <Badge color={color} title="Share of the period evidenced by readings.">{label}{pct}</Badge>
}

export function Panel({ title, action, children, className = '' }) {
  return (
    <section className={`glass-card p-4 ${className}`}>
      {(title || action) && (
        <header className="flex flex-wrap items-center justify-between gap-2 mb-3">
          {title && <h3 className="text-sm font-semibold text-slate-200">{title}</h3>}
          {action}
        </header>
      )}
      {children}
    </section>
  )
}

export function Field({ label, children, hint }) {
  return (
    <label className="block text-xs text-slate-400">
      <span className="block mb-1">{label}</span>
      {children}
      {hint && <span className="block mt-1 text-[11px] text-slate-400">{hint}</span>}
    </label>
  )
}

export function Notice({ kind = 'info', children }) {
  const cls = kind === 'error' ? 'glass-card-red text-red-300' : kind === 'ok' ? 'glass-card-green text-emerald-300' : 'glass-card-blue text-sky-200'
  return <div role={kind === 'error' ? 'alert' : 'status'} className={`${cls} p-3 text-sm`}>{children}</div>
}

export function DateRange({ value, onChange }) {
  const presets = [['24h', 1], ['7 days', 7], ['30 days', 30]]
  return (
    <div role="group" aria-label="Date range" className="flex flex-wrap items-center gap-2">
      {presets.map(([label, days]) => (
        <button key={label} type="button" aria-pressed={value.days === days && !value.custom} className="ops-chip" onClick={() => onChange({ days })}>{label}</button>
      ))}
      <label className="text-xs text-slate-400">From
        <input type="date" className="ops-input ml-1" value={value.start || ''} max={value.end || undefined}
          onChange={e => onChange({ ...value, custom: true, start: e.target.value })} />
      </label>
      <label className="text-xs text-slate-400">To
        <input type="date" className="ops-input ml-1" value={value.end || ''} min={value.start || undefined}
          onChange={e => onChange({ ...value, custom: true, end: e.target.value })} />
      </label>
    </div>
  )
}
