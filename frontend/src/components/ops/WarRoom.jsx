import { useState } from 'react'
import { actionPlan, listInvestigations, listWorkOrders, runInvestigation, siteHierarchy, startInvestigation, stepInvestigation } from '../../opsApi'
import { AsyncView, Field, Notice, Panel, SeverityBadge, StatusBadge } from './ui'
import { flatZones, fmtTime, useAction, useAsync } from './helpers'
import { Finding, RaiseOrder, SectionNeeds } from './FacilityActions'
import { evidenceText, repeatText } from './model'

const GOALS = { resource_review: 'Water and energy', water: 'Water only', energy: 'Energy only' }

function Investigation({ mission, role, orders, onChanged }) {
  const action = useAction()
  const [reference, setReference] = useState('')
  const [order, setOrder] = useState('')
  const admin = role === 'admin'
  const step = body => action.run(async () => { await stepInvestigation(mission.id, { version: mission.version, ...body }); onChanged() })
  const run = () => action.run(async () => { await runInvestigation(mission.id, mission.version); onChanged() })
  const { state, result, events } = mission
  const open = state === 'planned' || state === 'in_progress'
  return (
    <li className="border border-slate-700/60 rounded-lg p-3 space-y-2">
      <div className="flex flex-wrap items-center gap-2"><strong className="text-sm">{GOALS[mission.inputs.goal]}</strong><StatusBadge status={state} />
        <span className="text-xs text-slate-400">opened {fmtTime(events[0].at)}</span></div>
      <ol aria-label="Investigation log" className="text-xs space-y-1">
        {events.map((e, i) => <li key={i}><span className="text-cyan-300">{e.agent}</span>: {e.reason || e.action.replaceAll('_', ' ')}
          <span className="text-slate-400"> · {fmtTime(e.at)}</span></li>)}
      </ol>
      {result.findings.length > 0 && (
        <details><summary className="cursor-pointer text-xs">{result.findings.length} finding(s) with the evidence frozen when opened</summary>
          <ul className="mt-2 space-y-1 text-xs">{result.findings.map(f => (
            <li key={f.signal_id}><SeverityBadge severity={f.severity} /> {f.title}<span className="block text-slate-400">{evidenceText(f.evidence)} {repeatText(f.occurrences)}</span></li>))}</ul>
        </details>)}
      {result.inspection_evidence && <p className="text-xs">Inspection evidence: {result.inspection_evidence}</p>}
      {result.measured_outcome && <p className="text-xs">Measured change: {result.measured_outcome.difference} {result.measured_outcome.unit}</p>}
      {role !== 'viewer' && (
        <div className="flex flex-wrap items-end gap-2">
          {open && <button type="button" className="ops-btn ops-btn-primary" disabled={action.pending} onClick={run}>Run investigation</button>}
          {state === 'awaiting_approval' && (admin
            ? <button type="button" className="ops-btn ops-btn-primary" disabled={action.pending} onClick={() => step({ action: 'approve' })}>Approve staff inspection</button>
            : <span className="text-xs text-slate-400">Waiting for an administrator to approve.</span>)}
          {state === 'awaiting_verification' && admin && (
            <>
              <Field label="Inspection evidence reference"><input className="ops-input" value={reference} onChange={e => setReference(e.target.value)} /></Field>
              <Field label="Measured work order (optional)">
                <select className="ops-input" value={order} onChange={e => setOrder(e.target.value)}>
                  <option value="">None</option>{orders.filter(o => o.verification).map(o => <option key={o.id} value={o.id}>{o.title}</option>)}
                </select></Field>
              <button type="button" className="ops-btn" disabled={action.pending || !reference.trim()}
                onClick={() => step({ action: 'verify', evidence_ref: reference.trim(), work_order_id: order || null })}>Record verification</button>
            </>)}
          {!['cancelled', 'verified', 'no_feasible_action'].includes(state) && (
            <button type="button" className="ops-btn ops-btn-danger" disabled={action.pending} onClick={() => step({ action: 'cancel' })}>Cancel</button>)}
        </div>)}
      {action.error && <Notice kind="error">{action.error}</Notice>}
    </li>
  )
}

export default function WarRoom({ site, role, onOpenOrder, onNavigate }) {
  const plan = useAsync(() => actionPlan(site.id), [site.id])
  const missions = useAsync(() => listInvestigations(site.id), [site.id])
  const orders = useAsync(() => listWorkOrders({ site_id: site.id, limit: 200 }), [site.id])
  const tree = useAsync(() => siteHierarchy(site.id), [site.id])
  const [goal, setGoal] = useState('resource_review')
  const start = useAction()
  const zoneName = new Map(flatZones(tree.data?.zones).map(z => [z.id, z.name]))
  const all = orders.data?.work_orders || []
  const waiting = all.filter(o => o.status === 'awaiting_approval')
  const open = () => start.run(async () => { await startInvestigation(site.id, { request_id: crypto.randomUUID(), goal }); missions.reload() })
  return (
    <div className="space-y-4">
      <Notice>Investigations apply fixed rules to recorded readings and keep a log of each step. No language model takes part, and no equipment is controlled.</Notice>
      <Panel title="Current findings" action={<button type="button" className="ops-chip" onClick={() => onNavigate?.('lossmap')}>Open Loss Map</button>}>
        <AsyncView state={plan} isEmpty={() => false}>
          {data => (
            <div className="space-y-2">
              <SectionNeeds sections={data.sections} />
              {data.items.length ? <ul className="space-y-2">{data.items.slice(0, 10).map(item => (
                <Finding key={item.signal_id} item={{ ...item, data_origin: data.data_origin }} zoneName={zoneName.get(item.zone_id)}>
                  <RaiseOrder site={site} role={role} item={item} onOpenOrder={onOpenOrder} /></Finding>))}</ul>
                : <p className="text-sm text-slate-400">No current signal.</p>}
              {data.items.length > 10 && <button type="button" className="ops-chip" onClick={() => onNavigate?.('actions')}>All {data.items.length} in the action plan</button>}
            </div>)}
        </AsyncView>
      </Panel>
      <Panel title="Waiting for human approval">
        <AsyncView state={orders} isEmpty={() => !waiting.length} empty="No work order is waiting for approval.">
          {() => <ul className="text-sm space-y-1">{waiting.map(o => <li key={o.id}><button type="button" className="underline" onClick={() => onOpenOrder?.(o.id)}>{o.title}</button></li>)}</ul>}
        </AsyncView>
      </Panel>
      <Panel title="Investigations">
        {role !== 'viewer' && (
          <div className="flex flex-wrap items-end gap-2 mb-3">
            <Field label="Scope"><select className="ops-input" value={goal} onChange={e => setGoal(e.target.value)}>
              {Object.entries(GOALS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
            <button type="button" className="ops-btn ops-btn-primary" disabled={start.pending} onClick={open}>Open investigation</button>
          </div>)}
        {start.error && <Notice kind="error">{start.error}</Notice>}
        <AsyncView state={missions} isEmpty={d => !d.investigations.length} empty="No investigation has been opened for this facility.">
          {d => <ul className="space-y-3">{d.investigations.map(m => (
            <Investigation key={m.id} mission={m} role={role} orders={all} onChanged={() => { missions.reload(); orders.reload() }} />))}</ul>}
        </AsyncView>
      </Panel>
    </div>
  )
}
