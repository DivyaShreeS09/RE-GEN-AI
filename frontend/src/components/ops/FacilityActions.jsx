import { actionPlan, createWorkOrder } from '../../opsApi'
import { AsyncView, Badge, Notice, OriginBadge, Panel, SeverityBadge, StatusBadge } from './ui'
import { fmtTime, useAction, useAsync } from './helpers'
import { evidenceText, repeatText } from './model'

/** Raise (or open) the work order for a finding. Approval and verification stay in the work-order lifecycle. */
export function RaiseOrder({ site, role, item, onOpenOrder }) {
  const action = useAction()
  if (item.work_order) {
    return <button type="button" className="ops-chip" onClick={() => onOpenOrder?.(item.work_order.id)}>
      Open work order ({item.work_order.status.replaceAll('_', ' ')})</button>
  }
  if (role === 'viewer') return <span className="text-xs text-slate-400">No work order yet.</span>
  const raise = () => action.run(async () => {
    const order = await createWorkOrder({
      site_id: site.id, title: item.title.slice(0, 160), description: item.action || null, priority: item.severity === 'critical' ? 'urgent' : 'medium',
      alert_id: item.alert?.id || null, measure_device_id: item.device_id || null, measure_metric: item.verifiable ? item.metric : null,
    })
    onOpenOrder?.(order.id)
  })
  return (
    <>
      <button type="button" className="ops-chip" disabled={action.pending} onClick={raise}>Raise work order</button>
      {action.error && <span role="alert" className="text-xs text-red-300">{action.error}</span>}
    </>
  )
}

export function Finding({ item, zoneName, children }) {
  return (
    <li className="border border-slate-700/50 rounded-lg p-3 text-sm space-y-1">
      <div className="flex flex-wrap items-center gap-2"><SeverityBadge severity={item.severity} /><strong>{item.title}</strong>
        {item.device_name && <span className="text-xs text-slate-400">Meter: {item.device_name}</span>}
        {zoneName && <Badge>{zoneName}</Badge>}{item.data_origin && <OriginBadge origin={item.data_origin} />}</div>
      {item.evidence && <p className="text-xs text-slate-400">{evidenceText(item.evidence)}</p>}
      {item.occurrences > 1 && <p className="text-xs text-slate-400">{repeatText(item.occurrences)}</p>}
      {item.action && <p className="text-sm text-slate-200">{item.action}</p>}
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </li>
  )
}

export function SectionNeeds({ sections }) {
  return Object.entries(sections || {}).filter(([, s]) => s.status !== 'ok').map(([name, s]) => (
    <p key={name} className="text-xs text-slate-400">{name === 'water' ? 'Water' : 'Energy'}: insufficient data. {s.needs.join(' ')}</p>))
}

export default function FacilityActions({ site, role, onOpenOrder }) {
  const plan = useAsync(() => actionPlan(site.id), [site.id])
  return (
    <div className="space-y-4">
      <Panel title="Action plan" action={<button type="button" className="ops-chip" onClick={plan.reload}>Refresh</button>}>
        <AsyncView state={plan} isEmpty={() => false}>
          {data => (
            <div className="space-y-3">
              <p className="text-xs text-slate-400">{data.note} Evaluated {fmtTime(data.as_of)}.</p>
              <SectionNeeds sections={data.sections} />
              {data.items.length ? (
                <ul className="space-y-2">{data.items.map(item => (
                  <Finding key={item.signal_id} item={{ ...item, data_origin: data.data_origin }}>
                    <RaiseOrder site={site} role={role} item={item} onOpenOrder={onOpenOrder} />
                    {item.alert && <span className="text-xs text-slate-400">Alert {item.alert.status}</span>}
                    {!item.verifiable && <span className="text-xs text-slate-400">No consumption meter to verify a saving against.</span>}
                  </Finding>))}</ul>
              ) : <p className="text-sm text-slate-400">No current signal, so there is nothing to recommend. This is not proof that nothing is wrong.</p>}
              {data.other_open_work_orders.length > 0 && (
                <div><h4 className="text-xs text-slate-400 mb-1">Other open work orders</h4>
                  <ul className="text-sm space-y-1">{data.other_open_work_orders.map(o => (
                    <li key={o.id} className="flex flex-wrap items-center gap-2"><StatusBadge status={o.status} />
                      <button type="button" className="underline" onClick={() => onOpenOrder?.(o.id)}>{o.title}</button></li>))}</ul></div>)}
              {data.items.length === 0 && <Notice>Register meters and let readings accumulate for baselines to form.</Notice>}
            </div>)}
        </AsyncView>
      </Panel>
    </div>
  )
}
