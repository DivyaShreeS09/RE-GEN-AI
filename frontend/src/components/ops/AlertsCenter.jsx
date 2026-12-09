import { useState } from 'react'
import { alertAction, createWorkOrder, getAlert, listAlerts } from '../../opsApi'
import { AsyncView, Notice, OriginBadge, Panel, SeverityBadge, StatusBadge } from './ui'
import { ago, fmtTime, useAction, useAsync } from './helpers'

function AlertDetail({ id, role, onChanged, onOpenOrder }) {
  const detail = useAsync(() => getAlert(id), [id])
  const act = useAction()
  const [note, setNote] = useState('')
  const [assignee, setAssignee] = useState('')
  const call = (name, body) => act.run(async () => { await alertAction(id, name, body); detail.reload(); onChanged() })
  const admin = role === 'admin'
  return (
    <AsyncView state={detail} isEmpty={() => false}>
      {a => (
        <div className="space-y-3 text-sm">
          <div className="flex flex-wrap items-center gap-2"><SeverityBadge severity={a.severity} /><StatusBadge status={a.status} /><OriginBadge origin={a.data_origin} />
            {a.escalation_level > 0 && <span className="text-xs text-red-300">escalation level {a.escalation_level}</span>}</div>
          <p className="text-xs text-slate-400">{a.note} First seen {fmtTime(a.first_seen)}, last seen {ago(a.last_seen)}, {a.occurrences} detection(s){a.reopened ? `, reopened ${a.reopened}×` : ''}.</p>
          <details open><summary className="cursor-pointer text-xs text-slate-300">Evidence</summary>
            <pre className="text-[11px] bg-black/30 p-2 rounded overflow-x-auto max-h-56">{JSON.stringify(a.evidence, null, 2)}</pre></details>
          {a.status !== 'resolved' && (
            <div className="flex flex-wrap gap-2 items-end">
              {a.status === 'open' && <button type="button" className="ops-btn" disabled={act.pending} onClick={() => call('acknowledge', {})}>Acknowledge</button>}
              {admin && <><input aria-label="Assignee" className="ops-input" style={{ width: 160 }} placeholder="Assign to…" value={assignee} onChange={e => setAssignee(e.target.value)} />
                <button type="button" className="ops-btn" disabled={act.pending || !assignee.trim()} onClick={() => call('assign', { assignee: assignee.trim() })}>Assign</button></>}
              <input aria-label="Resolution note" className="ops-input" style={{ width: 200 }} placeholder="Resolution note" value={note} onChange={e => setNote(e.target.value)} />
              <button type="button" className="ops-btn" disabled={act.pending} onClick={() => call('resolve', { note: note.trim() || null })}>Resolve</button>
            </div>)}
          {a.assigned_to && <p className="text-xs">Assigned to <strong>{a.assigned_to}</strong></p>}
          {a.work_order_id
            ? <button type="button" className="ops-btn" onClick={() => onOpenOrder(a.work_order_id)}>Open work order</button>
            : <button type="button" className="ops-btn ops-btn-primary" disabled={act.pending}
              onClick={() => act.run(async () => { const o = await createWorkOrder({ site_id: a.site_id, title: a.title.slice(0, 160), alert_id: a.id, priority: a.severity === 'critical' ? 'high' : 'medium' }); detail.reload(); onChanged(); onOpenOrder(o.id) })}>Create work order</button>}
          {act.error && <Notice kind="error">{act.error}</Notice>}
          <h4 className="text-xs text-slate-400">History (most recent first)</h4>
          <ol className="text-xs space-y-1">{a.history.map((h, i) => <li key={i}>{fmtTime(h.at)} — <strong>{h.action}</strong> by {h.actor}</li>)}</ol>
          {a.deliveries.some(d => d.channel_id !== 'inapp') && (<><h4 className="text-xs text-slate-400">Notification deliveries</h4>
            <ul className="text-xs">{a.deliveries.filter(d => d.channel_id !== 'inapp').map(d => <li key={d.id}>{d.kind}: {d.status} after {d.attempts} attempt(s){d.last_error ? ` — ${d.last_error}` : ''}</li>)}</ul></>)}
        </div>)}
    </AsyncView>
  )
}

export default function AlertsCenter({ site, role, onOpenOrder }) {
  const [status, setStatus] = useState('active')
  const [severity, setSeverity] = useState('')
  const [selected, setSelected] = useState(null)
  const list = useAsync(() => listAlerts({ site_id: site.id, status, severity: severity || undefined, limit: 100 }), [site.id, status, severity])
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <Panel title="Alerts center" action={
        <div className="flex flex-wrap gap-2">
          <select aria-label="Status filter" className="ops-input" style={{ width: 140 }} value={status} onChange={e => setStatus(e.target.value)}>
            {['active', 'open', 'acknowledged', 'resolved'].map(s => <option key={s} value={s}>{s}</option>)}</select>
          <select aria-label="Severity filter" className="ops-input" style={{ width: 130 }} value={severity} onChange={e => setSeverity(e.target.value)}>
            <option value="">any severity</option>{['critical', 'warning', 'info'].map(s => <option key={s} value={s}>{s}</option>)}</select>
          <button type="button" className="ops-btn" onClick={list.reload}>Refresh</button>
        </div>}>
        <AsyncView state={list} isEmpty={d => d.alerts.length === 0} empty="No alerts match. Monitoring evaluates this site on its configured schedule.">
          {data => (
            <ul className="space-y-2">{data.alerts.map(a => (
              <li key={a.id}><button type="button" onClick={() => setSelected(a.id)} aria-current={selected === a.id}
                className="w-full text-left p-3 rounded-lg border border-slate-700/60 hover:border-cyan-400/50 focus-visible:outline-2" style={selected === a.id ? { borderColor: '#00e5ff' } : {}}>
                <span className="flex flex-wrap items-center gap-2"><SeverityBadge severity={a.severity} /><StatusBadge status={a.status} /><OriginBadge origin={a.data_origin} />
                  <span className="text-xs text-slate-400">{ago(a.last_seen)}</span></span>
                <span className="block text-sm mt-1">{a.title}</span></button></li>))}</ul>)}
        </AsyncView>
      </Panel>
      <Panel title="Alert detail">{selected ? <AlertDetail key={selected} id={selected} role={role} onChanged={list.reload} onOpenOrder={onOpenOrder} /> : <p className="text-sm text-slate-400">Select an alert to review its evidence and history.</p>}</Panel>
    </div>
  )
}
