import { useState } from 'react'
import { createRecoveryMission, readRecoveryMission, siteWasteView } from '../../opsApi'
import { AsyncView, Badge, Field, Notice, Panel, StatusBadge } from './ui'
import { num, useAction, useAsync } from './helpers'

/** Open the persistent recovery mission of one collection record; its identifier is derived from the record, so it is created once. */
function Mission({ record, pin, siteId, role, onChanged, onOpenRecovery }) {
  const [condition, setCondition] = useState('')
  const [contaminated, setContaminated] = useState(false)
  const action = useAction()
  const show = async id => onOpenRecovery?.({ openedMission: await readRecoveryMission(id) })
  if (record.mission?.restricted) return <span className="text-xs text-slate-400">A recovery mission recorded without a site exists; it needs organization-wide access.</span>
  if (record.mission) {
    return <button type="button" className="ops-chip" onClick={() => action.run(() => show(record.mission.id))}>
      Open recovery mission ({record.mission.state.replaceAll('_', ' ')})</button>
  }
  if (role === 'viewer') return <span className="text-xs text-slate-400">No recovery mission.</span>
  if (!pin || !record.quantity_kg) return <span className="text-xs text-slate-400">A mission needs a quantity and the facility PIN.</span>
  const start = e => {
    e.preventDefault()
    action.run(async () => {
      await createRecoveryMission({ request_id: record.mission_request_id, material: record.material, quantity_g: Math.round(record.quantity_kg * 1000),
        service_pin: pin, condition: condition.trim(), contaminated, site_id: siteId })
      onChanged()
    })
  }
  return (
    <form onSubmit={start} className="flex flex-wrap items-end gap-2">
      <Field label="Condition"><input required className="ops-input" value={condition} onChange={e => setCondition(e.target.value)} aria-label={`Condition of ${record.material}`} /></Field>
      <label className="text-xs text-slate-300 flex items-center gap-1"><input type="checkbox" checked={contaminated} onChange={e => setContaminated(e.target.checked)} />Contaminated</label>
      <button type="submit" className="ops-chip" disabled={action.pending}>Start recovery mission</button>
      {action.error && <span role="alert" className="text-xs text-red-300">{action.error}</span>}
    </form>
  )
}

export default function WasteEvidence({ site, role, version, onOpenRecovery }) {
  const view = useAsync(() => siteWasteView(site.id), [site.id, version])
  return (
    <Panel title="Recovery guidance for recorded collections">
      <AsyncView state={view} isEmpty={() => false}>
        {data => {
          if (data.status !== 'ok') return <p className="text-sm text-slate-400">{data.needs.join(' ')}</p>
          const { totals, analysis } = data
          const revenue = Object.entries(totals.verified_revenue_minor).map(([cur, v]) => `${num(v / 100, 2)} ${cur}`).join(', ')
          return (
            <div className="space-y-3 text-sm">
              <p>Receipted: <strong>{num(totals.verified_kg, 1)} kg</strong>{revenue && ` · ${revenue}`}. Not yet verified: {num(totals.unverified_kg, 1)} kg
                {totals.without_quantity > 0 && `, plus ${totals.without_quantity} record(s) without a quantity`}.</p>
              {analysis?.circularity_score != null && <p>Reference recovery potential of the recorded mass: {analysis.circularity_score}/100.
                {analysis.total_recovery_min_inr != null && ` Dated reference value range ₹${num(analysis.total_recovery_min_inr, 0)}–₹${num(analysis.total_recovery_max_inr, 0)}; this is not an offer or revenue.`}</p>}
              {analysis?.compliance_warnings?.map(w => <Notice key={w} kind="error">{w}</Notice>)}
              <ul className="space-y-2">{data.records.map(r => (
                <li key={r.id} className="border border-slate-700/50 rounded-lg p-2 space-y-1">
                  <div className="flex flex-wrap items-center gap-2"><strong>{r.material}</strong><StatusBadge status={r.status} />
                    {r.guidance?.category && <Badge>{r.guidance.category}</Badge>}
                    <span className="text-xs text-slate-400">{r.quantity_kg ? `${num(r.quantity_kg, 1)} kg (${r.quantity_basis === 'receipt' ? 'receipted' : 'estimate'})` : 'no quantity'}</span></div>
                  <p className="text-xs text-slate-300">{r.guidance?.status === 'analyzed' ? `Reference pathway: ${r.guidance.recommended_pathway}` : 'No reference guidance for this material; have staff identify it.'}
                    {r.guidance?.hazard_warning && ' Hazardous: use authorised handling.'}</p>
                  <Mission record={r} pin={data.service_pin} siteId={site.id} role={role} onChanged={view.reload} onOpenRecovery={onOpenRecovery} />
                </li>))}</ul>
              <p className="text-xs text-slate-400">{data.note}</p>
            </div>)
        }}
      </AsyncView>
    </Panel>
  )
}
