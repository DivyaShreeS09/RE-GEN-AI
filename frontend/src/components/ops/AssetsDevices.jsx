import { useState } from 'react'
import { addCalibration, createAsset, createHwDevice, createZone, hardwareInterface, listAssets, reissueEnrollment, revokeDevice, rotateDevice, siteHierarchy } from '../../opsApi'
import { AsyncView, Badge, Field, Notice, OriginBadge, Panel } from './ui'
import { flatZones, fmtTime, useAction, useAsync, useSiteDevices } from './helpers'
import { Freshness } from './LiveDashboard'
import { QUANTITY_LABELS } from './labels'
import { toMetric } from './model'

const KINDS = ['counter', 'interval', 'instant', 'state']

function AssetForm({ site, zones, onDone }) {
  const [f, setF] = useState({ name: '', asset_type: '', zone_id: '' })
  const act = useAction()
  return (
    <form className="grid gap-2" style={{ gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))' }} onSubmit={e => { e.preventDefault(); act.run(async () => { await createAsset(site.id, { name: f.name, asset_type: f.asset_type, zone_id: f.zone_id || null }); setF({ name: '', asset_type: '', zone_id: '' }); onDone() }) }}>
      <Field label="Asset name"><input required className="ops-input" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} /></Field>
      <Field label="Type (free text, e.g. pump, chiller, boiler)"><input required className="ops-input" value={f.asset_type} onChange={e => setF({ ...f, asset_type: e.target.value })} /></Field>
      <Field label="Zone"><select className="ops-input" value={f.zone_id} onChange={e => setF({ ...f, zone_id: e.target.value })}><option value="">— none —</option>{zones.map(z => <option key={z.id} value={z.id}>{z.name}</option>)}</select></Field>
      <div className="self-end"><button className="ops-btn" disabled={act.pending}>Add asset</button></div>
      {act.error && <div className="col-span-full"><Notice kind="error">{act.error}</Notice></div>}
    </form>)
}

function ZoneForm({ site, zones, onDone }) {
  const [f, setF] = useState({ name: '', kind: 'area', parent_id: '' })
  const act = useAction()
  return (
    <form className="grid gap-2" style={{ gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))' }} onSubmit={e => { e.preventDefault(); act.run(async () => { await createZone(site.id, { name: f.name, kind: f.kind, parent_id: f.parent_id || null }); setF({ ...f, name: '' }); onDone() }) }}>
      <Field label="Zone or subzone name"><input required className="ops-input" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} /></Field>
      <Field label="Kind (free text)"><input required className="ops-input" value={f.kind} onChange={e => setF({ ...f, kind: e.target.value })} /></Field>
      <Field label="Parent zone"><select className="ops-input" value={f.parent_id} onChange={e => setF({ ...f, parent_id: e.target.value })}><option value="">— top level —</option>{zones.map(z => <option key={z.id} value={z.id}>{z.name}</option>)}</select></Field>
      <div className="self-end"><button className="ops-btn" disabled={act.pending}>Add zone</button></div>
      {act.error && <div className="col-span-full"><Notice kind="error">{act.error}</Notice></div>}
    </form>)
}

export function DeviceForm({ site, zones, quantities, onCreated }) {
  const [f, setF] = useState({ name: '', zone_id: '', simulated: false })
  const [metrics, setMetrics] = useState([{ key: '', quantity: 'water_volume', kind: 'counter', expected_interval_s: 300 }])
  const act = useAction()
  const update = (i, patch) => setMetrics(m => m.map((x, j) => (j === i ? { ...x, ...patch } : x)))
  return (
    <form className="space-y-3" onSubmit={e => { e.preventDefault(); act.run(async () => onCreated(await createHwDevice({ name: f.name, site_id: site.id, zone_id: f.zone_id || null, simulated: f.simulated,
      metrics: metrics.map(toMetric) }))) }}>
      <div className="grid gap-2" style={{ gridTemplateColumns: 'repeat(auto-fit,minmax(180px,1fr))' }}>
        <Field label="Device name"><input required className="ops-input" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Zone"><select className="ops-input" value={f.zone_id} onChange={e => setF({ ...f, zone_id: e.target.value })}><option value="">— none —</option>{zones.map(z => <option key={z.id} value={z.id}>{z.name}</option>)}</select></Field>
        {site.data_origin === 'simulated' && <label className="flex items-center gap-2 text-xs text-slate-300 self-end"><input type="checkbox" checked={f.simulated} onChange={e => setF({ ...f, simulated: e.target.checked })} />Simulated device</label>}
      </div>
      <fieldset className="space-y-2"><legend className="text-xs text-slate-400">Measurements</legend>
        {metrics.map((m, i) => (
          <div key={i} className="grid gap-2 items-end" style={{ gridTemplateColumns: 'repeat(auto-fit,minmax(130px,1fr))' }}>
            <Field label="Key"><input required pattern="[a-z0-9][a-z0-9_.\-]{0,63}" className="ops-input" value={m.key} onChange={e => update(i, { key: e.target.value })} /></Field>
            <Field label="Quantity"><select className="ops-input" value={m.quantity} onChange={e => update(i, { quantity: e.target.value })}>{quantities.map(q => <option key={q} value={q}>{QUANTITY_LABELS[q] || q}</option>)}<option value="custom">custom (your own unit)</option></select></Field>
            <Field label="Kind"><select className="ops-input" value={m.kind} onChange={e => update(i, { kind: e.target.value })}>{KINDS.map(k => <option key={k}>{k}</option>)}</select></Field>
            <Field label="Expected interval (s)"><input type="number" min="1" className="ops-input" value={m.expected_interval_s} onChange={e => update(i, { expected_interval_s: e.target.value })} /></Field>
            {m.quantity === 'custom' && <>
              <Field label="Custom unit"><input required maxLength={16} className="ops-input" value={m.custom_unit || ''} onChange={e => update(i, { custom_unit: e.target.value })} /></Field>
              <Field label="Lowest valid value"><input required type="number" step="any" className="ops-input" value={m.custom_min ?? ''} onChange={e => update(i, { custom_min: e.target.value })} /></Field>
              <Field label="Highest valid value"><input required type="number" step="any" className="ops-input" value={m.custom_max ?? ''} onChange={e => update(i, { custom_max: e.target.value })} /></Field>
            </>}
            <Field label="Source / role (optional)"><input className="ops-input" value={m.source || ''} onChange={e => update(i, { source: e.target.value || undefined })} /></Field>
            {metrics.length > 1 && <button type="button" className="ops-btn ops-btn-danger" onClick={() => setMetrics(metrics.filter((_, j) => j !== i))}>Remove</button>}
          </div>))}
        <button type="button" className="ops-btn" onClick={() => setMetrics([...metrics, { key: '', quantity: 'electricity_energy', kind: 'counter', expected_interval_s: 300 }])}>Add measurement</button>
      </fieldset>
      <button className="ops-btn ops-btn-primary" disabled={act.pending}>{act.pending ? 'Registering…' : 'Register device'}</button>
      {act.error && <Notice kind="error">{act.error}</Notice>}
    </form>)
}

function Credential({ secret, onClose }) {
  return (
    <div role="alertdialog" aria-label="Device credential" className="glass-card-yellow p-4 text-sm space-y-2">
      <p className="font-semibold">Shown once. Copy it now.</p>
      {secret.enrollment_code && <p>Enrollment code: <code className="select-all break-all">{secret.enrollment_code}</code> <span className="text-xs text-slate-400">single use, expires {fmtTime(secret.enrollment_expires)}</span></p>}
      {secret.device_token && <p>Device credential: <code className="select-all break-all">{secret.device_token}</code></p>}
      <p className="text-xs text-slate-400">The installer exchanges the enrollment code at <code>POST /v1/provision</code>; the platform stores only a hash. Never email or chat a credential.</p>
      <button type="button" className="ops-btn" onClick={onClose}>I have stored it securely</button>
    </div>)
}

function DeviceRow({ d, role, onChanged, onSecret }) {
  const act = useAction()
  const admin = role === 'admin'
  // A calibration is evidence: without a certificate reference (or on Cancel) nothing is recorded.
  const recordCalibration = () => {
    const reference = window.prompt('Certificate or reference of the PASSED calibration (leave empty to cancel)')?.trim()
    if (!reference) return
    act.run(async () => { await addCalibration(d.id, { performed_at: new Date().toISOString(), valid_until: new Date(Date.now() + 365 * 86400000).toISOString(), status: 'pass', reference }); onChanged() })
  }
  return (
    <tr>
      <td><strong>{d.name}</strong><div className="text-[11px] text-slate-400">{d.id}</div></td>
      <td><Freshness health={d.health} /></td>
      <td className="text-xs">{d.metrics.map(m => m.key).join(', ')}</td>
      <td><OriginBadge origin={d.simulated ? 'simulated' : 'real'} /></td>
      <td>{admin && (
        <div className="flex flex-wrap gap-1">
          {d.status === 'pending' && <button type="button" className="ops-chip" onClick={() => act.run(async () => onSecret(await reissueEnrollment(d.id)))}>New enrollment code</button>}
          {d.status === 'active' && <button type="button" className="ops-chip" onClick={() => act.run(async () => { onSecret(await rotateDevice(d.id, { grace_seconds: 600 })); onChanged() })}>Rotate credential</button>}
          {d.status !== 'revoked' && <button type="button" className="ops-chip" onClick={() => window.confirm('Revoke this device? It stops being accepted immediately.') && act.run(async () => { await revokeDevice(d.id, { reason: 'Revoked by administrator' }); onChanged() })}>Revoke</button>}
          <button type="button" className="ops-chip" onClick={() => recordCalibration()}>Record passed calibration</button>
        </div>)}{act.error && <p className="text-xs text-red-300">{act.error}</p>}</td>
    </tr>)
}

export default function AssetsDevices({ site, role, onRegistered }) {
  const tree = useAsync(() => siteHierarchy(site.id), [site.id])
  const assets = useAsync(() => listAssets(site.id), [site.id])
  const devices = useSiteDevices(site.id)
  const contract = useAsync(() => hardwareInterface(), [])
  const [secret, setSecret] = useState(null)
  const admin = role === 'admin'
  const zones = flatZones(tree.data?.zones)
  const refresh = () => { tree.reload(); assets.reload(); devices.reload() }
  return (
    <div className="space-y-4">
      {secret && <Credential secret={secret} onClose={() => setSecret(null)} />}
      <Panel title="Devices and hardware provisioning">
        <AsyncView state={devices} isEmpty={d => d.length === 0} empty="No devices registered.">
          {list => <div className="ops-scroll"><table className="ops-table"><thead><tr><th>Device</th><th>Status</th><th>Measurements</th><th>Origin</th><th>Actions</th></tr></thead>
            <tbody>{list.map(d => <DeviceRow key={d.id} d={d} role={role} onChanged={refresh} onSecret={setSecret} />)}</tbody></table></div>}
        </AsyncView>
        {admin ? <details className="mt-4"><summary className="cursor-pointer text-sm font-semibold">Register a device</summary>
          <div className="mt-3"><DeviceForm site={site} zones={zones} quantities={Object.keys(contract.data?.quantities || { water_volume: 1, electricity_energy: 1, tank_level_pct: 1, equipment_state: 1 })}
            onCreated={created => { setSecret(created); refresh(); onRegistered?.() }} /></div></details>
          : <p className="text-xs text-slate-400 mt-3">Registering hardware needs the administrator role.</p>}
      </Panel>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Zones">
          <AsyncView state={tree} isEmpty={d => !d.zones.length} empty="No zones yet.">{d => <ul className="text-sm space-y-1">{flatZones(d.zones).map(z => <li key={z.id}>{'· '.repeat(z.depth)}{z.name} <Badge>{z.kind}</Badge></li>)}</ul>}</AsyncView>
          {admin && <div className="mt-3"><ZoneForm site={site} zones={zones} onDone={refresh} /></div>}
        </Panel>
        <Panel title="Assets">
          <AsyncView state={assets} isEmpty={d => !d.length} empty="No assets yet.">{list => <ul className="text-sm space-y-1">{list.map(a => <li key={a.id}>{a.name} <Badge>{a.asset_type}</Badge></li>)}</ul>}</AsyncView>
          {admin && <div className="mt-3"><AssetForm site={site} zones={zones} onDone={refresh} /></div>}
        </Panel>
      </div>
    </div>)
}
