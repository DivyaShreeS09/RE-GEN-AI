import { Badge, StatusBadge } from './ui'
import { ZONE_KINDS, facilityLabel } from './labels'

/** The facility hierarchy as a list: the accessible equivalent of the 3D Digital Twin, drawn from the same data. */
function Name({ onSelect, type, id, children }) {
  return <button type="button" className="text-left underline-offset-2 hover:underline focus-visible:underline" onClick={() => onSelect?.({ type, id })}>{children}</button>
}

function Sensor({ device, health, note, onSelect }) {
  const state = health[device.id]
  return <li>◉ <Name onSelect={onSelect} type="device" id={device.id}>{device.name}</Name> {note && <span className="text-slate-400">({note})</span>} {state && <StatusBadge status={state.status} />}</li>
}

function Contents({ assets, devices, health, note, onSelect }) {
  return (
    <>
      {assets.map(a => (
        <li key={a.id}>▪ <Name onSelect={onSelect} type="asset" id={a.id}>{a.name}</Name> <span className="text-slate-400">({a.asset_type}{note && `, ${note}`})</span>
          {a.devices.length > 0 && <ul className="pl-4">{a.devices.map(d => <Sensor key={d.id} device={d} health={health} onSelect={onSelect} />)}</ul>}
        </li>))}
      {devices.map(d => <Sensor key={d.id} device={d} health={health} note={note} onSelect={onSelect} />)}
    </>
  )
}

function Node({ zone, depth, health, onSelect }) {
  return (
    <li>
      <div className="flex flex-wrap items-center gap-2 py-1" style={{ paddingLeft: depth * 12 }}>
        <span aria-hidden="true">▸</span><Name onSelect={onSelect} type="zone" id={zone.id}><strong className="text-sm">{zone.name}</strong></Name><Badge>{ZONE_KINDS[zone.kind] || zone.kind}</Badge>
        {zone.assets.length > 0 && <Badge color="#38bdf8">{zone.assets.length} asset{zone.assets.length > 1 ? 's' : ''}</Badge>}
      </div>
      {(zone.assets.length > 0 || zone.devices.length > 0) && (
        <ul className="text-xs text-slate-400 mb-1" style={{ paddingLeft: depth * 12 + 20 }}>
          <Contents assets={zone.assets} devices={zone.devices} health={health} onSelect={onSelect} />
        </ul>)}
      {zone.children.length > 0 && <ul>{zone.children.map(z => <Node key={z.id} zone={z} depth={depth + 1} health={health} onSelect={onSelect} />)}</ul>}
    </li>
  )
}

export default function Topology({ site, data, health, onSelect }) {
  return (
    <div role="group" aria-label="Site hierarchy" className="ops-scroll glass-card p-4" style={{ maxHeight: 560, overflowY: 'auto' }}>
      <p className="text-sm font-semibold mb-1">{site.name} <span className="text-xs text-slate-400">({facilityLabel(site.facility_type)})</span></p>
      <ul>{data.zones.map(z => <Node key={z.id} zone={z} depth={0} health={health} onSelect={onSelect} />)}</ul>
      {(data.unzoned_assets.length > 0 || data.unzoned_devices.length > 0) && (
        <ul aria-label="Not placed in a zone" className="text-xs text-slate-400 mt-2">
          <Contents assets={data.unzoned_assets} devices={data.unzoned_devices} health={health} note="no zone" onSelect={onSelect} />
        </ul>)}
    </div>
  )
}
