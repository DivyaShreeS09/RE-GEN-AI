import { lazy, Suspense, useState } from 'react'
import { listRecoveries, planRecovery, verifyRecovery } from '../../opsApi'
import WasteEvidence from './WasteEvidence'
import { AsyncView, Badge, Field, Notice, OriginBadge, Panel } from './ui'
import { fmtTime, num, useAction, useAsync } from './helpers'
import { OutcomeLedger } from './WorkOrders'

const WasteAnalyzer = lazy(() => import('../WasteAnalyzer'))

export default function WasteRecovery({ site, role, onOpenRecovery }) {
  const list = useAsync(() => listRecoveries(site.id), [site.id])
  const [f, setF] = useState({ stream: '', material: '', kg: '', value: '', basis: '', collector: '', when: '' })
  const [receipt, setReceipt] = useState({})
  const act = useAction()
  const [version, setVersion] = useState(0)                 // refreshes the guidance when a record changes
  const [manual, setManual] = useState(false)
  const changed = () => { list.reload(); setVersion(v => v + 1) }
  const streams = site.config?.resource_streams || []
  const submit = e => {
    e.preventDefault()
    act.run(async () => {
      await planRecovery({ site_id: site.id, stream: f.stream, material: f.material, estimated_kg: f.kg ? Number(f.kg) : null,
        ...(f.value ? { estimated_value_minor: Math.round(Number(f.value) * 100), estimate_basis: f.basis } : {}), collector: f.collector || null, scheduled_for: f.when ? new Date(f.when).toISOString() : null })
      setF({ stream: '', material: '', kg: '', value: '', basis: '', collector: '', when: '' }); changed()
    })
  }
  return (
    <div className="space-y-4">
      <Notice>Estimates and verified results are different things. A recovery becomes verified only when an administrator records the collector's receipt.</Notice>
      {onOpenRecovery && <button type="button" className="ops-btn" onClick={() => onOpenRecovery()}>Open material recovery missions</button>}
      <Panel title="Plan a collection">
        <form onSubmit={submit} className="grid gap-2" style={{ gridTemplateColumns: 'repeat(auto-fit,minmax(160px,1fr))' }}>
          <Field label="Waste stream" hint={streams.length ? `Configured: ${streams.map(s => s.resource).join(', ')}` : 'Free text; configure streams in the facility settings'}><input required className="ops-input" value={f.stream} onChange={e => setF({ ...f, stream: e.target.value })} /></Field>
          <Field label="Material"><input required className="ops-input" value={f.material} onChange={e => setF({ ...f, material: e.target.value })} /></Field>
          <Field label="Estimated kg"><input type="number" min="0" step="any" className="ops-input" value={f.kg} onChange={e => setF({ ...f, kg: e.target.value })} /></Field>
          <Field label="Estimated value"><input type="number" min="0" step="any" className="ops-input" value={f.value} onChange={e => setF({ ...f, value: e.target.value })} /></Field>
          <Field label="Basis of the estimate"><input required={Boolean(f.value)} className="ops-input" value={f.basis} onChange={e => setF({ ...f, basis: e.target.value })} /></Field>
          <Field label="Collector"><input className="ops-input" value={f.collector} onChange={e => setF({ ...f, collector: e.target.value })} /></Field>
          <Field label="Collection time"><input type="datetime-local" className="ops-input" value={f.when} onChange={e => setF({ ...f, when: e.target.value })} /></Field>
          <div className="self-end"><button className="ops-btn ops-btn-primary" disabled={act.pending}>Plan</button></div>
        </form>
        {act.error && <Notice kind="error">{act.error}</Notice>}
      </Panel>
      <Panel title="Recovery operations">
        <AsyncView state={list} isEmpty={d => d.recoveries.length === 0} empty="No recoveries planned.">
          {d => <div className="ops-scroll"><table className="ops-table"><thead><tr><th>Material</th><th>Status</th><th>Estimate (not verified)</th><th>Actual (receipted)</th><th /></tr></thead>
            <tbody>{d.recoveries.map(r => (
              <tr key={r.id}><td>{r.material}<div className="text-[11px] text-slate-400">{r.stream} <OriginBadge origin={r.data_origin} /></div></td><td><Badge color={r.status === 'verified' ? '#22c55e' : '#94a3b8'}>{r.status}</Badge>{r.scheduled_for && <div className="text-[11px]">{fmtTime(r.scheduled_for)} · {r.collector}</div>}</td>
                <td>{r.estimate.kg != null ? `${num(r.estimate.kg)} kg` : '—'}{r.estimate.value_minor != null && <div className="text-[11px]">{num(r.estimate.value_minor / 100, 2)} ({r.estimate.basis})</div>}</td>
                <td>{r.actual ? <>{num(r.actual.kg)} kg · {num(r.actual.revenue_minor / 100, 2)} {r.actual.currency}<div className="text-[11px]">receipt {r.actual.receipt_ref}</div></> : '—'}</td>
                <td>{role === 'admin' && !r.actual && r.status !== 'cancelled' && (
                  <form className="flex flex-wrap gap-1" onSubmit={e => { e.preventDefault(); const v = receipt[r.id] || {}; act.run(async () => { await verifyRecovery(r.id, { receipt_ref: v.ref, actual_kg: Number(v.kg), actual_revenue_minor: Math.round(Number(v.rev || 0) * 100), currency: site.config?.currency || 'INR' }); changed() }) }}>
                    <input required aria-label="Receipt reference" placeholder="Receipt ref" className="ops-input" style={{ width: 120 }} onChange={e => setReceipt({ ...receipt, [r.id]: { ...receipt[r.id], ref: e.target.value } })} />
                    <input required aria-label="Actual kg" placeholder="kg" type="number" step="any" min="0" className="ops-input" style={{ width: 80 }} onChange={e => setReceipt({ ...receipt, [r.id]: { ...receipt[r.id], kg: e.target.value } })} />
                    <input required aria-label="Revenue" placeholder="revenue" type="number" step="any" min="0" className="ops-input" style={{ width: 90 }} onChange={e => setReceipt({ ...receipt, [r.id]: { ...receipt[r.id], rev: e.target.value } })} />
                    <button className="ops-btn">Verify receipt</button></form>)}</td></tr>))}</tbody></table></div>}
        </AsyncView>
      </Panel>
      <WasteEvidence site={site} role={role} version={version} onOpenRecovery={onOpenRecovery} />
      <details onToggle={e => e.currentTarget.open && setManual(true)} className="glass-card p-4">
        <summary className="cursor-pointer text-sm font-semibold">Analyze materials manually</summary>
        <p className="text-xs text-slate-400 my-2">A free-standing analysis. Its results are not facility records until you plan a collection.</p>
        {manual && <Suspense fallback={<p role="status" className="text-sm">Loading…</p>}><WasteAnalyzer /></Suspense>}
      </details>
      <OutcomeLedger siteId={site.id} />
    </div>)
}
