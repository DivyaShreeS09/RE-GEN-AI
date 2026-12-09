import { useMemo, useState } from 'react'
import { listAlerts, listRecoveries, listWorkOrders, setZoneLayout, siteHierarchy, siteIntelligence } from '../../opsApi'
import TwinExplorer from '../twin/TwinExplorer'
import { worst } from '../twin/tones'
import Topology from './Topology'
import { Freshness, TrendPanel } from './LiveDashboard'
import { devicesFor } from './model'
import { AsyncView, Badge, CoverageBadge, Field, Notice, OriginBadge, Panel, SeverityBadge, StatusBadge } from './ui'
import { flatZones, fmtTime, num, useAction, useAsync, useSiteDevices } from './helpers'
import { ZONE_KINDS } from './labels'
import { RaiseOrder } from './FacilityActions'

const LAYERS = { all: 'All', water: 'Water', energy: 'Energy', waste: 'Waste' }
const LIMIT = 12

const resourcesOf = device => ['water', 'energy'].filter(r => devicesFor([device], r).length)
  .concat((device.metrics || []).some(m => m.quantity === 'waste_weight') ? ['waste'] : [])

const alertResource = (alert, device) => (/^(water|tank|pump)_/.test(alert.type) ? ['water']
  : /^(energy|equipment)_/.test(alert.type) ? ['energy'] : device ? resourcesOf(device) : [])

/**
 * Join the hierarchy, devices, alerts, intelligence and work orders on their stored identifiers.
 * Nothing is summed up the tree or shared out between zones: a number belongs to the meter that measured it.
 */
function buildModel({ tree, devices, alerts, intel, orders, modules, layer }) {
  const zones = flatZones(tree.zones)
  const assets = [...zones.flatMap(z => z.assets.map(a => ({ ...a, zoneId: z.id }))), ...tree.unzoned_assets.map(a => ({ ...a, zoneId: null }))]
  const assetById = new Map(assets.map(a => [a.id, a]))
  const sensors = (devices || []).map(d => ({ ...d, zoneId: d.zone_id || assetById.get(d.asset_id)?.zoneId || null }))
  const deviceById = new Map(sensors.map(d => [d.id, d]))
  const inLayer = resources => layer === 'all' || resources.includes(layer)
  const shownDevices = sensors.filter(d => inLayer(resourcesOf(d)))
  const shownAlerts = (alerts || [])
    .map(a => ({ ...a, zoneId: a.zone_id || assetById.get(a.asset_id)?.zoneId || deviceById.get(a.device_id)?.zoneId || null }))
    .filter(a => inLayer(alertResource(a, deviceById.get(a.device_id))))
  const sections = ['water', 'energy'].filter(r => inLayer([r]) && (!modules || modules.includes(r))).map(r => intel?.[r]).filter(Boolean)
  const meters = new Map()
  for (const m of sections.flatMap(s => s.meters || [])) meters.set(m.device_id, [...(meters.get(m.device_id) || []), m])
  return {
    zones, assets, assetById, devices: shownDevices, deviceById, alerts: shownAlerts, meters, sections, orders: orders || [],
    asOf: sections[0]?.as_of,
    zoneName: new Map(zones.map(z => [z.id, z.name])),
    subtree: zone => new Set(flatZones([zone]).map(z => z.id)),
  }
}

const severityOf = alerts => worst(alerts.map(a => (a.severity === 'critical' ? 'critical' : a.severity === 'warning' ? 'warning' : 'none')))
const sensorTone = devices => (!devices.length ? 'none' : devices.every(d => d.health?.status === 'online') ? 'reporting' : 'silent')

function zoneStatus(model, zone) {
  const ids = model.subtree(zone)
  const own = model.alerts.filter(a => a.zoneId === zone.id)
  const below = model.alerts.filter(a => a.zoneId !== zone.id && ids.has(a.zoneId))
  const devices = model.devices.filter(d => d.zoneId === zone.id)
  const inner = model.devices.filter(d => d.zoneId !== zone.id && ids.has(d.zoneId))
  const alertTone = severityOf(own)
  const tone = alertTone !== 'none' ? alertTone : sensorTone(devices)
  const inside = severityOf(below)
  return {
    tone, inside: inside === 'none' ? undefined : inside,
    label: tone === 'none' && inner.length ? `No sensor of its own, ${inner.length} in sub-zones` : undefined,
  }
}

function markersOf(model) {
  const assets = model.assets.filter(a => a.zoneId).map(a => {
    const devices = model.devices.filter(d => d.asset_id === a.id)
    const alerts = severityOf(model.alerts.filter(x => x.asset_id === a.id || devices.some(d => d.id === x.device_id)))
    return { id: a.id, type: 'asset', name: a.name, zoneId: a.zoneId, tone: alerts !== 'none' ? alerts : sensorTone(devices) }
  })
  const sensors = model.devices.filter(d => d.zoneId && !d.asset_id).map(d => {
    const alerts = severityOf(model.alerts.filter(a => a.device_id === d.id))
    return { id: d.id, type: 'device', name: d.name, zoneId: d.zoneId, tone: alerts !== 'none' ? alerts : sensorTone([d]) }
  })
  return [...assets, ...sensors]
}

const Heading = ({ children }) => <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400 mt-4 mb-1">{children}</h4>

function Readings({ model, devices, showZone, days }) {
  return (
    <ul className="space-y-2 text-sm">
      {devices.slice(0, LIMIT).map(d => (
        <li key={d.id} className="border border-slate-700/50 rounded-lg p-2">
          <div className="flex flex-wrap items-center gap-2"><strong>{d.name}</strong>{showZone && <span className="text-xs text-slate-400">in {model.zoneName.get(d.zoneId) || 'no zone'}</span>}
            <OriginBadge origin={d.simulated ? 'simulated' : 'real'} /></div>
          <div className="mt-1"><Freshness health={d.health} /></div>
          <ul className="text-xs text-slate-300 mt-1 space-y-1">
            {(model.meters.get(d.id) || []).filter(m => m.total_status).map(m => {
              const total = m.total_l ?? m.total_kwh
              return (
                <li key={m.metric} className="flex flex-wrap items-center gap-2">
                  <span>{m.metric}, last {days} days: {total == null ? 'no total' : `${m.total_status === 'partial' ? 'at least ' : ''}${num(total, 1)} ${m.unit}`}</span>
                  <CoverageBadge status={m.total_status} coverage={m.coverage} />
                </li>)
            })}
            {!(model.meters.get(d.id) || []).some(m => m.total_status) && <li className="text-slate-400">No period total for this sensor{model.asOf && ` in the analysis of ${fmtTime(model.asOf)}`}; see its trend below.</li>}
          </ul>
        </li>))}
      {devices.length > LIMIT && <li className="text-xs text-slate-400">{devices.length - LIMIT} more sensors. Open a sub-zone to see them.</li>}
      {model.asOf && <li className="text-[11px] text-slate-400">Totals as of {fmtTime(model.asOf)}. New readings can take a short while to appear in totals.</li>}
    </ul>
  )
}

function Alerts({ model, alerts, actions }) {
  if (!alerts.length) return <p className="text-sm text-slate-400">No active alerts.</p>
  return (
    <ul className="space-y-1 text-sm">
      {alerts.slice(0, LIMIT).map(a => <li key={a.id} className="flex flex-wrap items-center gap-2"><SeverityBadge severity={a.severity} />{a.title}
        {a.zoneId && <span className="text-xs text-slate-400">{model.zoneName.get(a.zoneId)}</span>}
        <RaiseOrder site={actions.site} role={actions.role} onOpenOrder={actions.onOpenOrder} item={{ title: a.title, severity: a.severity, device_id: a.device_id,
          alert: { id: a.id }, work_order: a.work_order_id ? model.orders.find(o => o.id === a.work_order_id) || { id: a.work_order_id, status: 'open' } : null }} /></li>)}
      {alerts.length > LIMIT && <li className="text-xs text-slate-400">{alerts.length - LIMIT} more in the Alerts section.</li>}
    </ul>
  )
}

function Work({ model, devices, matches, actions }) {
  const types = new Set(model.sections.flatMap(s => s.signals || []).filter(s => devices.some(d => d.id === s.device_id)).map(s => s.type))
  const advice = model.sections.flatMap(s => s.recommendations || []).filter(r => types.has(r.signal_type))
  const orders = model.orders.filter(matches)
  return (
    <>
      <Heading>Recommended checks</Heading>
      {advice.length ? <ul className="list-disc pl-5 text-sm space-y-1">{advice.map(r => <li key={r.signal_type}>{r.action}</li>)}</ul>
        : <p className="text-sm text-slate-400">No recommendation: there is no current signal from these sensors.</p>}
      <Heading>Maintenance and work orders</Heading>
      {orders.length ? <ul className="text-sm space-y-1">{orders.slice(0, LIMIT).map(o => <li key={o.id} className="flex flex-wrap gap-2 items-center"><StatusBadge status={o.status} />
          <button type="button" className="underline text-left" onClick={() => actions.onOpenOrder?.(o.id)}>{o.title}</button></li>)}</ul>
        : <p className="text-sm text-slate-400">No work order recorded here.</p>}
    </>
  )
}

function LayoutEditor({ zone, onSaved }) {
  const [value, setValue] = useState(zone.layout || { x: 0, y: 0, width: 4, depth: 4, height: 1 })
  const action = useAction()
  const save = layout => action.run(async () => { await setZoneLayout(zone.id, layout); onSaved() })
  const fields = [['x', 'Offset across'], ['y', 'Offset back'], ['width', 'Width'], ['depth', 'Depth'], ['height', 'Height']]
  return (
    <details className="mt-4">
      <summary className="text-xs text-cyan-300 cursor-pointer">Adjust placement in the schematic</summary>
      <p className="text-[11px] text-slate-400 mt-1">Drawing units, measured from the parent zone’s corner. They are not metres.</p>
      <form className="grid grid-cols-2 gap-2 mt-2" onSubmit={e => { e.preventDefault(); save(Object.fromEntries(fields.map(([k]) => [k, Number(value[k])]))) }}>
        {fields.map(([key, label]) => (
          <Field key={key} label={label}>
            <input type="number" step="0.1" required className="ops-input" value={value[key]} onChange={e => setValue({ ...value, [key]: e.target.value })} />
          </Field>))}
        <button type="submit" className="ops-btn ops-btn-primary" disabled={action.pending}>Save placement</button>
        <button type="button" className="ops-btn" disabled={action.pending || !zone.layout} onClick={() => save(null)}>Use automatic</button>
      </form>
      {action.error && <Notice kind="error">{action.error}</Notice>}
    </details>
  )
}

function Details({ model, selection, days, role, onLayoutSaved, recoveries, actions }) {
  const zone = selection?.type === 'zone' && model.zones.find(z => z.id === selection.id)
  if (zone) {
    const ids = model.subtree(zone)
    const own = model.devices.filter(d => d.zoneId === zone.id)
    const below = model.devices.filter(d => d.zoneId !== zone.id && ids.has(d.zoneId))
    const assets = new Set(model.assets.filter(a => ids.has(a.zoneId)).map(a => a.id))
    const all = [...own, ...below]
    return (
      <>
        <div className="flex flex-wrap items-center gap-2"><h3 className="text-base font-semibold text-white">{zone.name}</h3><Badge>{ZONE_KINDS[zone.kind] || zone.kind}</Badge>
          {actions.onOpenLossMap && <button type="button" className="ops-chip" onClick={() => actions.onOpenLossMap(zone.id)}>Loss Map</button>}
          {actions.onNavigate && <button type="button" className="ops-chip" onClick={() => actions.onNavigate('warroom')}>War Room</button>}</div>
        <Heading>Measured in this zone</Heading>
        {own.length ? <Readings model={model} devices={own} days={days} />
          : <p className="text-sm text-slate-400">{below.length ? 'No sensor of its own. Readings from sub-zones are listed separately and are not added into a total for this zone.'
            : 'Unavailable: no sensor is installed here. Readings elsewhere are never divided between zones.'}</p>}
        {below.length > 0 && <><Heading>Measured in sub-zones</Heading><Readings model={model} devices={below} days={days} showZone /></>}
        <Heading>Active alerts</Heading>
        <Alerts model={model} actions={actions} alerts={model.alerts.filter(a => ids.has(a.zoneId))} />
        <Work model={model} actions={actions} devices={all} matches={o => ids.has(o.zone_id) || assets.has(o.asset_id) || all.some(d => d.id === o.device_id)} />
        {role === 'admin' && <LayoutEditor key={zone.id + JSON.stringify(zone.layout)} zone={zone} onSaved={onLayoutSaved} />}
      </>
    )
  }
  const asset = selection?.type === 'asset' && model.assetById.get(selection.id)
  const device = selection?.type === 'device' && model.deviceById.get(selection.id)
  if (asset || device) {
    const devices = asset ? model.devices.filter(d => d.asset_id === asset.id) : [device]
    const owns = x => (asset ? x.asset_id === asset.id : false) || devices.some(d => d.id === x.device_id)
    return (
      <>
        <div className="flex flex-wrap items-center gap-2"><h3 className="text-base font-semibold text-white">{(asset || device).name}</h3>
          <Badge>{asset ? asset.asset_type : 'Sensor'}</Badge></div>
        <p className="text-xs text-slate-400">{model.zoneName.get((asset || device).zoneId) || 'Not placed in a zone'}</p>
        <Heading>Measurements</Heading>
        {devices.length ? <Readings model={model} devices={devices} days={days} /> : <p className="text-sm text-slate-400">Unavailable: no sensor is attached to this equipment.</p>}
        <Heading>Active alerts</Heading>
        <Alerts model={model} actions={actions} alerts={model.alerts.filter(owns)} />
        <Work model={model} actions={actions} devices={devices} matches={owns} />
      </>
    )
  }
  const unzoned = model.devices.filter(d => !d.zoneId)
  return (
    <>
      <h3 className="text-base font-semibold text-white">Whole site</h3>
      <p className="text-sm text-slate-400">{model.zones.length} zones, {model.assets.length} assets, {model.devices.length} sensors
        ({model.devices.filter(d => d.health?.status === 'online').length} online). Select a zone, asset or sensor for its details.</p>
      {unzoned.length > 0 && <><Heading>Sensors not placed in a zone</Heading><Readings model={model} devices={unzoned} days={days} /></>}
      <Heading>Active alerts</Heading>
      <Alerts model={model} actions={actions} alerts={model.alerts} />
      {recoveries && <><Heading>Waste recovery records</Heading>
        <p className="text-sm text-slate-400">{recoveries.length ? `${recoveries.length} recorded for the whole site; they are not tied to a zone.` : 'None recorded.'}</p></>}
    </>
  )
}

export default function FacilityTwin({ site, role, focusZone, onOpenOrder, onOpenLossMap, onNavigate }) {
  const modules = site.config?.modules
  const waste = modules?.includes('waste_to_wealth') || (site.config?.resource_streams || []).some(s => s.resource === 'waste')
  const tree = useAsync(() => siteHierarchy(site.id), [site.id])
  const devices = useSiteDevices(site.id)
  const alerts = useAsync(() => listAlerts({ site_id: site.id, status: 'active', limit: 200 }), [site.id])
  const intel = useAsync(() => siteIntelligence(site.id, { meters: 500, signals: 500 }), [site.id])
  const orders = useAsync(() => listWorkOrders({ site_id: site.id, limit: 200 }), [site.id])
  const recoveries = useAsync(() => (waste ? listRecoveries(site.id) : Promise.resolve(null)), [site.id, waste])
  const [layer, setLayer] = useState('all')
  const [selection, setSelection] = useState(focusZone ? { type: 'zone', id: focusZone } : null)

  const model = useMemo(() => tree.data && buildModel({
    tree: tree.data, devices: devices.data, alerts: alerts.data?.alerts, intel: intel.data, orders: orders.data?.work_orders, modules, layer,
  }), [tree.data, devices.data, alerts.data, intel.data, orders.data, modules, layer])
  const available = useMemo(() => ['all', ...['water', 'energy', 'waste'].filter(r => (devices.data || []).some(d => resourcesOf(d).includes(r)))], [devices.data])
  const health = Object.fromEntries((devices.data || []).filter(d => d.health).map(d => [d.id, d.health]))
  const failed = [['sensors', devices], ['alerts', alerts], ['analysis', intel], ['work orders', orders]].filter(([, s]) => s.status === 'error')
  const days = intel.data?.water?.window_days || intel.data?.energy?.window_days || 14

  const trendDevices = () => {
    if (!selection) return model.devices
    if (selection.type === 'device') return model.devices.filter(d => d.id === selection.id)
    if (selection.type === 'asset') return model.devices.filter(d => d.asset_id === selection.id)
    const zone = model.zones.find(z => z.id === selection.id)
    const ids = zone ? model.subtree(zone) : new Set()
    return model.devices.filter(d => ids.has(d.zoneId))
  }

  return (
    <div className="space-y-4">
      <Panel title="Digital Twin">
        {site.data_origin === 'simulated' && <Notice>This facility holds simulated data only. It is not evidence about a physical building.</Notice>}
        <AsyncView state={tree} isEmpty={d => !d.zones.length && !d.unzoned_assets.length && !d.unzoned_devices.length}
          empty="No zones yet. Add zones from a template or by hand in Assets & devices.">
          {data => (
            <>
              {failed.length > 0 && <Notice kind="error">Could not load {failed.map(([name]) => name).join(', ')}: those details are missing, not zero.
                <button type="button" className="ops-chip ml-2" onClick={() => failed.forEach(([, s]) => s.reload())}>Retry</button></Notice>}
              <TwinExplorer siteName={site.name} zones={data.zones} statusOf={z => zoneStatus(model, z)} markers={markersOf(model)}
                selection={selection} onSelect={setSelection}
                toolbar={available.length > 1 && (
                  <div role="group" aria-label="Resource layer" className="flex gap-1">
                    {available.map(key => <button key={key} type="button" className="ops-chip" aria-pressed={layer === key} onClick={() => setLayer(key)}>{LAYERS[key]}</button>)}
                  </div>)}
                list={<Topology site={site} data={data} health={health} onSelect={setSelection} />}
                details={<Details model={model} selection={selection} days={days} role={role} onLayoutSaved={tree.reload}
                  actions={{ site, role, onOpenOrder, onOpenLossMap, onNavigate }}
                  recoveries={layer === 'all' || layer === 'waste' ? recoveries.data?.recoveries : null} />} />
            </>)}
        </AsyncView>
      </Panel>
      {model && devices.data && (
        <TrendPanel key={`${layer}:${selection?.id || 'site'}`} devices={trendDevices()}
          emptyText="No trend: there is no sensor for this selection and layer." />)}
    </div>
  )
}
