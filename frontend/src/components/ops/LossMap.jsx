import { useState } from 'react'
import { actionPlan, lossMap, siteHierarchy } from '../../opsApi'
import TwinExplorer from '../twin/TwinExplorer'
import { AsyncView, Badge, Notice, OriginBadge, Panel } from './ui'
import { flatZones, fmtTime, num, useAsync } from './helpers'
import { Finding, RaiseOrder } from './FacilityActions'

// Loss states drawn with the twin's tones; the legend and labels carry the meaning.
const STATES = {
  suspected_loss: { tone: 'warning', color: '#eab308', label: 'Suspected loss' },
  confirmed_loss: { tone: 'critical', color: '#ef4444', label: 'Confirmed by measurement' },
  no_supported_anomaly: { tone: 'reporting', color: '#22c55e', label: 'No supported anomaly' },
  insufficient_evidence: { tone: 'silent', color: '#a78bfa', label: 'Insufficient evidence' },
  unmonitored: { tone: 'none', color: '#64748b', label: 'Not monitored' },
}
const LEGEND = Object.fromEntries(Object.values(STATES).map(s => [s.tone, { color: s.color, label: s.label }]))

function meterText(m) {
  return m.status === 'ok'
    ? `${m.device_name}: ${num(m.quantity, 1)} ${m.unit} above baseline over ${num(m.span_days, 1)} judged days`
    : `${m.device_name}: not enough history to compare`
}

function ZoneEvidence({ site, role, entry, name, items, onOpenOrder, onOpenTwin }) {
  const state = STATES[entry.state]
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2"><h3 className="text-base font-semibold text-white">{name}</h3>
        <Badge color={state.color}>{state.label}</Badge>
        {entry.id && <button type="button" className="ops-chip" onClick={() => onOpenTwin?.(entry.id)}>Show in Digital Twin</button>}</div>
      {entry.suspected.length > 0 && <ul className="space-y-2">{entry.suspected.map(s => {
        const item = items.get(s.signal_id) || { ...s, alert: s.alert_id ? { id: s.alert_id } : null, verifiable: false }
        return <Finding key={s.signal_id} item={{ ...item, data_origin: s.data_origin }}>
          <RaiseOrder site={site} role={role} item={item} onOpenOrder={onOpenOrder} />
          <span className="text-xs text-slate-400">{s.source === 'open_alert' ? 'Open alert' : 'Current evaluation'}</span></Finding>
      })}</ul>}
      {entry.confirmed.map(c => (
        <p key={c.work_order_id} className="text-sm">
          <button type="button" className="underline" onClick={() => onOpenOrder?.(c.work_order_id)}>{c.title}</button>: use fell by {num(c.saved_per_day, 1)} {c.unit} per day.
          <span className="block text-xs text-slate-400">{c.meaning}</span></p>))}
      {entry.meters.length > 0
        ? <ul className="text-xs text-slate-300 space-y-1">{entry.meters.map(m => <li key={`${m.device_id}:${m.metric}`}>{meterText(m)} <OriginBadge origin={m.data_origin} /></li>)}</ul>
        : <p className="text-sm text-slate-400">{entry.devices ? 'No consumption meter in this zone.' : 'Unavailable: no sensor is registered here. Readings elsewhere are never divided between zones.'}</p>}
    </div>
  )
}

export default function LossMap({ site, role, focusZone, onOpenOrder, onOpenTwin }) {
  const map = useAsync(() => lossMap(site.id), [site.id])
  const tree = useAsync(() => siteHierarchy(site.id), [site.id])
  const plan = useAsync(() => actionPlan(site.id), [site.id])
  const [selection, setSelection] = useState(focusZone ? { type: 'zone', id: focusZone } : null)
  const items = new Map((plan.data?.items || []).map(i => [i.signal_id, i]))
  const evidence = props => <ZoneEvidence site={site} role={role} items={items} onOpenOrder={onOpenOrder} onOpenTwin={onOpenTwin} {...props} />
  return (
    <Panel title="Resource Loss Map" action={<button type="button" className="ops-chip" onClick={() => { map.reload(); plan.reload() }}>Refresh</button>}>
      {site.data_origin === 'simulated' && <Notice>This facility holds simulated data only. It is not evidence about a physical building.</Notice>}
      <AsyncView state={map} isEmpty={() => false}>
        {data => {
          const byId = new Map(data.zones.map(z => [z.id, z]))
          const zone = selection?.type === 'zone' && byId.get(selection.id)
          const counts = Object.entries(STATES).map(([key, s]) => [s.label, data.zones.filter(z => z.state === key).length]).filter(([, n]) => n)
          const table = (
            <div className="ops-scroll glass-card p-4">
              <table className="ops-table"><thead><tr><th>Zone</th><th>Evidence</th><th>Suspected</th><th>Confirmed</th></tr></thead>
                <tbody>{data.zones.map(z => (
                  <tr key={z.id}><td><button type="button" className="underline" onClick={() => setSelection({ type: 'zone', id: z.id })}>{z.name}</button></td>
                    <td>{STATES[z.state].label}</td><td>{z.suspected.length}</td><td>{z.confirmed.length}</td></tr>))}</tbody></table>
            </div>)
          const details = zone ? evidence({ entry: zone, name: zone.name }) : (
            <div className="space-y-2 text-sm">
              <h3 className="text-base font-semibold text-white">Whole site</h3>
              <p className="text-slate-300">{counts.map(([label, n]) => `${n} ${label.toLowerCase()}`).join(' · ') || 'No zones yet.'}</p>
              <p className="text-xs text-slate-400">{data.note}</p>
              <dl className="text-xs text-slate-400">{Object.entries(data.states).map(([key, text]) => <div key={key}><dt className="inline font-semibold">{STATES[key].label}: </dt><dd className="inline">{text}</dd></div>)}</dl>
            </div>)
          return (
            <div className="space-y-4">
              <p className="text-xs text-slate-400">Evaluated {fmtTime(data.as_of)} over the last {data.window_days} days.</p>
              {data.zones.length > 0 && tree.data ? (
                <TwinExplorer siteName={site.name} zones={tree.data.zones} legend={LEGEND} selection={selection} onSelect={setSelection}
                  statusOf={z => { const s = STATES[byId.get(z.id)?.state || 'unmonitored']
                    const below = flatZones(z.children || []).some(c => byId.get(c.id)?.state === 'suspected_loss')
                    return { tone: s.tone, label: s.label, inside: below ? 'warning' : undefined } }}
                  list={table} details={details} />
              ) : <p className="text-sm text-slate-400">No zones are configured. Add zones under Assets &amp; devices to place evidence on a map.</p>}
              {data.unassigned && <Panel title="Meters not placed in a zone">{evidence({ entry: data.unassigned, name: 'Not assigned to a zone' })}</Panel>}
            </div>)
        }}
      </AsyncView>
    </Panel>
  )
}
