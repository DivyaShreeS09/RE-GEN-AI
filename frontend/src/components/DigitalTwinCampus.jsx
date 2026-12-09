import { useMemo, useState } from 'react'
import TwinExplorer from './twin/TwinExplorer'

// The demo and uploaded-file view of the shared Digital Twin. Its only difference from the facility twin is the data:
// zones, totals and exceptions come from the analysed file, with no invented buildings, floors or readings.
const UNATTRIBUTED = 'Unattributed facility observations'
const RESOURCES = [
  { key: 'water', label: 'Water', unit: 'L', total: 'total_consumption_liters', excess: 'estimated_waste_liters' },
  { key: 'energy', label: 'Energy', unit: 'kWh', total: 'total_consumption_kwh', excess: 'wasted_kwh' },
]
const LEGEND = {
  warning: { color: '#eab308', label: 'Baseline exception' },
  reporting: { color: '#22c55e', label: 'Readings, no exception' },
  none: { color: '#64748b', label: 'No readings for this layer' },
}

function buildZones(analyses) {
  const zones = new Map()
  const zone = raw => {
    const name = !raw || raw === 'Unspecified' ? UNATTRIBUTED : raw
    if (!zones.has(name)) zones.set(name, { id: `zone-${zones.size}`, name, kind: 'zone', children: [], amount: {}, events: [] })
    return zones.get(name)
  }
  for (const resource of RESOURCES) {
    const analysis = analyses[resource.key]
    if (!analysis || (analysis.status && analysis.status !== 'analyzed')) continue
    for (const entry of analysis.resource_profile?.by_zone || [{ zone: null, amount: analysis[resource.total] }]) {
      if (entry.amount != null) zone(entry.zone).amount[resource.key] = entry.amount
    }
    for (const event of analysis.anomaly_events || []) {
      zone(event.location || event.zone).events.push({ resource, excess: event[resource.excess], date: event.date || event.timestamp?.slice(0, 10) })
    }
  }
  return [...zones.values()]
}

const amountText = (zone, resource) => (zone.amount[resource.key] == null ? null : `${zone.amount[resource.key].toLocaleString()} ${resource.unit}`)
const REVIEW = 'Review the associated meter evidence and operating records.'

/** The selected zone in the shape the action plan highlights. */
const forActionPlan = (zone, uploaded) => ({
  name: zone.name, type: 'Zone', icon: '◈', buildingId: uploaded ? 'Uploaded history' : 'Simulated sample', occupancy: 'as named in the data',
  risk: zone.events.length ? 'medium' : 'none', recommendations: zone.events.length ? [REVIEW] : [],
  ...Object.fromEntries(RESOURCES.map(r => [r.key, {
    level: zone.events.some(e => e.resource.key === r.key) ? 'medium' : 'none', value: amountText(zone, r) || 'not in this data',
  }])),
})

export default function DigitalTwinCampus({ onBuildingSelect, uploadResult, waterData, energyData }) {
  const uploaded = !!uploadResult
  const water = uploadResult ? uploadResult.water : waterData
  const energy = uploadResult ? uploadResult.energy : energyData
  const zones = useMemo(() => buildZones({ water, energy }), [water, energy])
  const [selectedId, setSelectedId] = useState(undefined)
  const [layer, setLayer] = useState('all')
  const current = selectedId === undefined ? (zones.find(z => z.events.length) || zones[0])?.id : selectedId
  const zone = zones.find(z => z.id === current)
  const layers = RESOURCES.filter(r => zones.some(z => z.amount[r.key] != null || z.events.some(e => e.resource === r)))

  const select = next => {
    const id = !next || next.id === current ? null : next.id
    setSelectedId(id)
    const chosen = zones.find(z => z.id === id)
    onBuildingSelect?.(chosen ? forActionPlan(chosen, uploaded) : null)
  }
  const statusOf = z => {
    const wanted = r => layer === 'all' || r === layer
    const tone = z.events.some(e => wanted(e.resource.key)) ? 'warning' : Object.keys(z.amount).some(wanted) ? 'reporting' : 'none'
    return { tone, label: LEGEND[tone].label }
  }
  const waste = uploadResult?.waste?.total_kg
  const level = uploadResult?.analysis_metadata?.overall_label

  const details = (
    <>
      {zone ? (
        <>
          <h3 className="text-base font-semibold text-white">{zone.name}</h3>
          <p className="text-xs text-slate-400">{uploaded ? 'Zone named in the uploaded file' : 'Zone named in the simulated sample'}</p>
          <dl className="mt-3 space-y-1 text-sm">
            {RESOURCES.map(r => (
              <div key={r.key} className="flex justify-between gap-3"><dt className="text-slate-400">{r.label} in the reporting period</dt>
                <dd className="text-slate-100">{amountText(zone, r) || 'Unavailable'}</dd></div>))}
          </dl>
          <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400 mt-4 mb-1">Baseline exceptions</h4>
          {zone.events.length ? (
            <>
              <ul className="text-sm space-y-1">
                {zone.events.slice(0, 8).map((e, i) => (
                  <li key={i}>{e.date || 'Undated'}: {e.resource.label.toLowerCase()}, {e.excess == null ? 'amount not quantified' : `${e.excess.toLocaleString()} ${e.resource.unit} above baseline`}</li>))}
                {zone.events.length > 8 && <li className="text-slate-400">{zone.events.length - 8} more in the Loss Map.</li>}
              </ul>
              <p className="text-sm text-slate-300 mt-2">{REVIEW}</p>
            </>
          ) : <p className="text-sm text-slate-400">None reported for this zone.</p>}
        </>
      ) : <p className="text-sm text-slate-400">Select a zone for its readings.</p>}
      {waste != null && <p className="text-xs text-slate-400 mt-3">Waste inventory, not tied to a zone: {waste.toLocaleString()} kg</p>}
      <button type="button" className="ops-btn mt-4" onClick={() => document.getElementById('action-plan')?.scrollIntoView({ behavior: 'smooth' })}>View Action Plan →</button>
    </>
  )
  const list = (
    <div className="ops-scroll glass-card p-4">
      <table className="ops-table"><thead><tr><th>Zone</th><th>Water</th><th>Energy</th><th>Exceptions</th></tr></thead>
        <tbody>{zones.map(z => (
          <tr key={z.id}><td><button type="button" className="underline" onClick={() => select(z)}>{z.name}</button></td>
            {RESOURCES.map(r => <td key={r.key}>{amountText(z, r) || '—'}</td>)}<td>{z.events.length}</td></tr>))}</tbody></table>
    </div>
  )

  return (
    <section id="twin" className="relative overflow-hidden px-4 sm:px-8 py-16">
      {!uploaded && <img src="/twin-bg.jpg" alt="Illustrative demonstration campus" onError={e => { e.currentTarget.src = '/hero-campus.jpg' }}
        className="absolute inset-0 w-full h-full object-cover" style={{ objectPosition: 'center 35%' }} />}
      <div className="absolute inset-0" style={{ background: 'rgba(0,3,16,0.78)' }} />
      <div className="relative max-w-7xl mx-auto">
        <p className="text-[11px] font-bold uppercase tracking-[0.18em]" style={{ color: '#00ff88' }}>
          {uploaded ? `${uploadResult.org_type || 'Organization'} Intelligence` : 'Campus Intelligence'}</p>
        <h2 className="text-4xl sm:text-5xl font-black text-white mt-2 mb-3">Digital <span style={{ color: '#00e5ff' }}>Twin</span></h2>
        <p className="text-sm text-slate-300 mb-4 max-w-2xl">
          {uploaded
            ? `Logical resource view for ${uploadResult.org_name || 'your organization'} · uploaded historical observations.`
            : 'Synthetic sample readings. Zones and totals are those in the sample files; exceptions are detected by the contextual-baseline rule, and their causes are unconfirmed.'}
          {level && ` Analysis level: ${level}.`}
        </p>
        {zones.length ? (
          <TwinExplorer siteName={uploaded ? uploadResult.org_name || 'Your organization' : 'Sample campus'} zones={zones} statusOf={statusOf}
            selection={current ? { type: 'zone', id: current } : null} onSelect={s => select(s && zones.find(z => z.id === s.id))}
            legend={LEGEND} details={details} list={list}
            toolbar={layers.length > 0 && (
              <div role="group" aria-label="Resource layer" className="flex gap-1">
                {[{ key: 'all', label: 'All' }, ...layers].map(r => <button key={r.key} type="button" className="ops-chip" aria-pressed={layer === r.key} onClick={() => setLayer(r.key)}>{r.label}</button>)}
              </div>)} />
        ) : <div className="glass-card p-4 text-sm text-slate-300">No water or energy observations to place in zones.{waste != null && ` Waste inventory: ${waste.toLocaleString()} kg.`}</div>}
      </div>
    </section>
  )
}
