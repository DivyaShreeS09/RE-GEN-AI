import { useEffect, useState } from 'react'
import { getWorkOrder, listWorkOrders, siteOutcomes, workOrderAction } from '../../opsApi'
import { AsyncView, Badge, Field, Notice, OriginBadge, Panel, StatusBadge } from './ui'
import { fmtTime, num, useAction, useAsync } from './helpers'
import { localInput, nextActions } from './model'

const FLOW = ['finding', 'investigating', 'assigned', 'awaiting_approval', 'approved', 'in_progress', 'awaiting_verification', 'verified', 'closed']

function Detail({ id, role, currency, onChanged }) {
  const detail = useAsync(() => getWorkOrder(id), [id])
  const act = useAction()
  const [assignee, setAssignee] = useState('')
  const [form, setForm] = useState({ notes: '', cost: '', currency: currency || 'INR', when: localInput() })
  const [message, setMessage] = useState(null)
  useEffect(() => setMessage(null), [id])
  const perform = (order, action) => act.run(async () => {
    const body = { expected_version: order.version }
    if (action === 'assign') body.assignee = assignee.trim()
    if (action === 'complete') Object.assign(body, { notes: form.notes, completed_at: new Date(form.when).toISOString(), ...(form.cost ? { actual_cost_minor: Math.round(Number(form.cost) * 100), currency: form.currency } : {}) })
    if (action === 'verify') body.days = 7
    const result = await workOrderAction(id, action, body)
    setMessage(result.status === 'insufficient_data' ? result.reason : null)
    detail.reload(); onChanged()
  })
  return (
    <AsyncView state={detail} isEmpty={() => false}>
      {o => (
        <div className="space-y-3 text-sm">
          <div className="flex flex-wrap items-center gap-2"><strong>{o.title}</strong><StatusBadge status={o.status} /><Badge>{o.priority}</Badge><OriginBadge origin={o.data_origin} /></div>
          <ol aria-label="Lifecycle" className="flex flex-wrap gap-1 text-[11px]">{FLOW.map(s => <li key={s} className="px-2 py-0.5 rounded" style={{ background: s === o.status ? '#00e5ff' : 'rgba(148,163,184,.12)', color: s === o.status ? '#021018' : '#94a3b8' }}>{s.replaceAll('_', ' ')}</li>)}</ol>
          <p className="text-xs text-slate-400">Assigned to {o.assigned_to || 'nobody yet'}{o.approved_by ? ` · approved by ${o.approved_by} ${fmtTime(o.approved_at)}` : ' · not yet approved'}</p>
          <details><summary className="cursor-pointer text-xs">Original evidence (frozen when created)</summary><pre className="text-[11px] bg-black/30 p-2 rounded overflow-x-auto max-h-48">{JSON.stringify(o.evidence, null, 2)}</pre></details>
          {o.status === 'in_progress' && (
            <div className="grid gap-2 ops-grid-2" style={{ gridTemplateColumns: '1fr 1fr' }}>
              <Field label="What was done"><textarea className="ops-input" rows={2} value={form.notes} onChange={e => setForm({ ...form, notes: e.target.value })} /></Field>
              <Field label="Completed at"><input type="datetime-local" className="ops-input" value={form.when} onChange={e => setForm({ ...form, when: e.target.value })} /></Field>
              <Field label="Actual expense (optional)"><input inputMode="decimal" className="ops-input" value={form.cost} onChange={e => setForm({ ...form, cost: e.target.value })} /></Field>
              <Field label="Currency"><input className="ops-input" maxLength={3} value={form.currency} onChange={e => setForm({ ...form, currency: e.target.value.toUpperCase() })} /></Field>
            </div>)}
          {['finding', 'investigating'].includes(o.status) && role === 'admin' && <input aria-label="Assignee" className="ops-input" placeholder="Assignee name" value={assignee} onChange={e => setAssignee(e.target.value)} />}
          <div className="flex flex-wrap gap-2">{nextActions(o, role).map(([action, label]) => (
            <button key={action} type="button" className={`ops-btn ${action === 'cancel' ? 'ops-btn-danger' : ''}`}
              disabled={act.pending || (action === 'assign' && !assignee.trim()) || (action === 'complete' && form.notes.trim().length < 3)} onClick={() => perform(o, action)}>{label}</button>))}</div>
          {message && <Notice>{message}</Notice>}{act.error && <Notice kind="error">{act.error}</Notice>}
          {o.verification && (
            <Panel title="Measured outcome">
              <p>Before: {num(o.verification.before.mean_per_day, 1)} {o.verification.unit}/day ({o.verification.before.start} → {o.verification.before.end})</p>
              <p>After: {num(o.verification.after.mean_per_day, 1)} {o.verification.unit}/day ({o.verification.after.start} → {o.verification.after.end})</p>
              <p className="font-semibold">Change: {num(-o.verification.saved_per_day, 1)} {o.verification.unit}/day · total {num(o.verification.saved_total, 1)} {o.verification.unit} saved</p>
              <p className="text-xs text-slate-400">{o.verification.method}</p>
              <p className="text-xs">{o.verification.financial.status === 'evidenced' ? `Evidenced value ${num(o.verification.financial.amount_minor / 100, 2)} ${o.verification.financial.currency} (tariff source: ${o.verification.financial.tariff_source}).` : `No monetary value: ${o.verification.financial.reason}`}</p>
            </Panel>)}
          {o.outcomes.length > 0 && <ul className="text-xs space-y-1">{o.outcomes.map(x => <li key={x.id}><Badge color={x.verified ? '#22c55e' : '#94a3b8'}>{x.category.replaceAll('_', ' ')}</Badge> {x.amount_minor != null ? `${num(x.amount_minor / 100, 2)} ${x.currency}` : `${num(x.quantity, 1)} ${x.unit}`} — {x.basis}</li>)}</ul>}
          <h4 className="text-xs text-slate-400">Audit history (most recent first)</h4>
          <ol className="text-xs space-y-1">{[...o.history].reverse().map((h, i) => <li key={i}>{fmtTime(h.at)} — {h.from_status ? `${h.from_status} → ` : ''}<strong>{h.to_status}</strong> by {h.actor}{h.note ? `: ${h.note}` : ''}</li>)}</ol>
        </div>)}
    </AsyncView>
  )
}

export function OutcomeLedger({ siteId }) {
  const ledger = useAsync(() => siteOutcomes(siteId), [siteId])
  return (
    <Panel title="Outcomes (categories are never combined)">
      <AsyncView state={ledger} isEmpty={d => d.outcomes.length === 0} empty="No outcomes recorded. Verified savings appear only after a measured before/after comparison.">
        {d => (<><div className="flex flex-wrap gap-3 text-xs mb-2">{Object.entries(d.totals_minor_by_category).map(([c, byCur]) => <span key={c}><Badge color="#22c55e">{c.replaceAll('_', ' ')}</Badge> {Object.entries(byCur).map(([cur, v]) => `${num(v / 100, 2)} ${cur}`).join(', ')}</span>)}</div>
          <div className="ops-scroll"><table className="ops-table"><thead><tr><th>Category</th><th>Amount / quantity</th><th>Period</th><th>Basis</th></tr></thead>
            <tbody>{d.outcomes.map(o => <tr key={o.id}><td>{o.category.replaceAll('_', ' ')}{o.verified ? ' ✓' : ''}</td><td>{o.amount_minor != null ? `${num(o.amount_minor / 100, 2)} ${o.currency}` : `${num(o.quantity, 1)} ${o.unit}`}</td><td>{o.period_start} – {o.period_end}</td><td>{o.basis}</td></tr>)}</tbody></table></div></>)}
      </AsyncView>
    </Panel>
  )
}

export default function WorkOrders({ site, role, focus, onFocus }) {
  const [status, setStatus] = useState('')
  const list = useAsync(() => listWorkOrders({ site_id: site.id, status: status || undefined, limit: 100 }), [site.id, status])
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <Panel title="Maintenance work orders" action={<select aria-label="Status filter" className="ops-input" style={{ width: 190 }} value={status} onChange={e => setStatus(e.target.value)}><option value="">all statuses</option>{FLOW.concat('cancelled').map(s => <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>)}</select>}>
          <AsyncView state={list} isEmpty={d => d.work_orders.length === 0} empty="No work orders. Create one from an alert.">
            {d => <ul className="space-y-2">{d.work_orders.map(o => <li key={o.id}><button type="button" onClick={() => onFocus(o.id)} className="w-full text-left p-3 rounded-lg border border-slate-700/60 hover:border-cyan-400/50" style={focus === o.id ? { borderColor: '#00e5ff' } : {}}>
              <span className="flex flex-wrap gap-2 items-center"><StatusBadge status={o.status} /><Badge>{o.priority}</Badge><OriginBadge origin={o.data_origin} /></span><span className="block text-sm mt-1">{o.title}</span>
              <span className="text-xs text-slate-400">updated {fmtTime(o.updated_at)}</span></button></li>)}</ul>}
          </AsyncView>
        </Panel>
        <Panel title="Work order">{focus ? <Detail key={focus} id={focus} role={role} currency={site.config?.currency} onChanged={list.reload} /> : <p className="text-sm text-slate-400">Select a work order.</p>}</Panel>
      </div>
      <OutcomeLedger siteId={site.id} />
    </div>
  )
}
