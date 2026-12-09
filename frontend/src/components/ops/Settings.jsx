import { useEffect, useState } from 'react'
import { controlPolicy, createChannel, deleteChannel, getMonitorConfig, listChannels, monitoringHealth, runMonitoring, setMonitorConfig, updateSiteConfig } from '../../opsApi'
import ConfigForm from './ConfigForm'
import { fromApiConfig, toApiConfig } from './model'
import { AsyncView, Badge, Field, Notice, Panel, StatusBadge } from './ui'
import { ago, fmtTime, useAction, useAsync } from './helpers'
import { ROLE_LABELS, SEVERITY_LABELS } from './labels'

const MONITOR_FIELDS = [['interval_s', 'Evaluate every (s)'], ['clear_after', 'Clear after N clean evaluations'], ['cooldown_s', 'Cooldown after resolve (s)'],
  ['escalate_critical_s', 'Escalate critical after (s)'], ['escalate_warning_s', 'Escalate warning after (s)']]

function MonitorSettings({ site, admin }) {
  const cfg = useAsync(() => getMonitorConfig(site.id), [site.id])
  const [f, setF] = useState(null)
  const act = useAction()
  useEffect(() => { if (cfg.data) setF(cfg.data) }, [cfg.data])
  const save = e => {
    e.preventDefault()
    act.run(async () => {
      setF(await setMonitorConfig(site.id, { enabled: f.enabled, interval_s: +f.interval_s, clear_after: +f.clear_after, cooldown_s: +f.cooldown_s,
        escalate_critical_s: +f.escalate_critical_s, escalate_warning_s: +f.escalate_warning_s }))
      cfg.reload()
    })
  }
  return (
    <Panel title="Continuous monitoring">
      <AsyncView state={cfg} isEmpty={() => false}>
        {() => f && (
          <form className="grid gap-3" style={{ gridTemplateColumns: 'repeat(auto-fit,minmax(170px,1fr))' }} onSubmit={save}>
            <label className="text-xs text-slate-300 flex items-center gap-1"><input type="checkbox" disabled={!admin} checked={f.enabled} onChange={e => setF({ ...f, enabled: e.target.checked })} />Enabled</label>
            {MONITOR_FIELDS.map(([k, l]) => <Field key={k} label={l}><input type="number" className="ops-input" disabled={!admin} value={f[k]} onChange={e => setF({ ...f, [k]: e.target.value })} /></Field>)}
            <p className="text-xs text-slate-400 col-span-full">Last run: {f.last_run_at ? `${ago(f.last_run_at)} (${f.last_status})` : 'not yet'}{f.last_error ? ` — ${f.last_error}` : ''}. Next: {!f.next_run_at ? 'not scheduled' : new Date(f.next_run_at) > new Date() ? fmtTime(f.next_run_at) : 'due now'}.</p>
            {admin && (
              <div className="flex gap-2">
                <button className="ops-btn ops-btn-primary" disabled={act.pending}>Save</button>
                <button type="button" className="ops-btn" disabled={act.pending} onClick={() => act.run(async () => { await runMonitoring(site.id); cfg.reload() })}>Evaluate now</button>
              </div>
            )}
            {act.error && <Notice kind="error">{act.error}</Notice>}
          </form>
        )}
      </AsyncView>
    </Panel>
  )
}

function Channels() {
  const list = useAsync(listChannels, [])
  const [f, setF] = useState({ kind: 'webhook', target: '', label: '', min_severity: 'warning' })
  const act = useAction()
  return (
    <Panel title="Notification channels">
      <p className="text-xs text-slate-400 mb-2">In-app notifications are always written first. Webhooks must be public HTTPS URLs; email recipients must be on an approved domain.</p>
      <AsyncView state={list} isEmpty={d => d.channels.length === 0} empty="No external channels configured.">
        {d => (
          <ul className="text-sm space-y-1 mb-3">
            {d.channels.map(c => (
              <li key={c.id} className="flex flex-wrap items-center gap-2"><Badge>{c.kind}</Badge>{c.label} <span className="text-xs text-slate-400">{c.target}</span><Badge>{c.min_severity}+</Badge>
                <button type="button" className="ops-chip" onClick={() => act.run(async () => { await deleteChannel(c.id); list.reload() })}>Remove</button></li>
            ))}
          </ul>
        )}
      </AsyncView>
      <form className="grid gap-2" style={{ gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))' }}
        onSubmit={e => { e.preventDefault(); act.run(async () => { await createChannel(f); setF({ ...f, target: '', label: '' }); list.reload() }) }}>
        <Field label="Kind"><select className="ops-input" value={f.kind} onChange={e => setF({ ...f, kind: e.target.value })}><option value="webhook">Webhook</option><option value="email">Email</option></select></Field>
        <Field label={f.kind === 'webhook' ? 'HTTPS URL' : 'Email address'}><input required className="ops-input" value={f.target} onChange={e => setF({ ...f, target: e.target.value })} /></Field>
        <Field label="Label"><input required className="ops-input" value={f.label} onChange={e => setF({ ...f, label: e.target.value })} /></Field>
        <Field label="Minimum severity"><select className="ops-input" value={f.min_severity} onChange={e => setF({ ...f, min_severity: e.target.value })}>{['info', 'warning', 'critical'].map(s => <option key={s} value={s}>{SEVERITY_LABELS[s]}</option>)}</select></Field>
        <div className="self-end"><button className="ops-btn" disabled={act.pending}>Add channel</button></div>
      </form>
      {act.error && <Notice kind="error">{act.error}</Notice>}
    </Panel>
  )
}

function ConfigEditor({ site, saved, setSaved, onSaved }) {
  const [value, setValue] = useState(() => fromApiConfig(site.config))
  const [note, setNote] = useState('')
  const act = useAction()
  return (
    <Panel title="Facility configuration" action={<span className="text-xs text-slate-400">Version {site.config_version}</span>}>
      <ConfigForm value={value} onChange={v => { setValue(v); setSaved(false) }} />
      <div className="mt-3 max-w-md"><Field label="What changed (recorded with the new version)"><input className="ops-input" maxLength={120} value={note} onChange={e => setNote(e.target.value)} placeholder="Updated in facility settings" /></Field></div>
      <div className="mt-3 flex gap-2 items-center">
        <button type="button" className="ops-btn ops-btn-primary" disabled={act.pending}
          onClick={() => act.run(async () => { await updateSiteConfig(site.id, { expected_version: site.config_version, comment: note.trim() || 'Updated in facility settings', config: toApiConfig(value) }); setNote(''); setSaved(true); onSaved() })}>{act.pending ? 'Saving…' : 'Save changes'}</button>
        {saved && <span role="status" className="text-xs text-emerald-300">Saved as version {site.config_version}. Earlier versions stay available.</span>}
      </div>
      {act.error && <Notice kind="error">{act.error}</Notice>}
    </Panel>
  )
}

export default function Settings({ site, role, claims, onSiteChanged }) {
  const admin = role === 'admin'
  const tenantWide = admin && !claims?.sites
  const [saved, setSaved] = useState(false)   // kept here: saving reloads the facility and remounts the editor
  const health = useAsync(monitoringHealth, [])
  const policy = useAsync(controlPolicy, [])
  return (
    <div className="space-y-4">
      {admin ? <ConfigEditor key={site.config_version} site={site} saved={saved} setSaved={setSaved} onSaved={onSiteChanged} /> : <Notice>Changing configuration needs the administrator role.</Notice>}
      <Panel title="Your access">
        <p className="text-sm">Role <Badge>{ROLE_LABELS[role] || 'Unknown'}</Badge>{claims?.sites ? ` · restricted to ${claims.sites.length} facilities` : ' · all facilities in your organization'}. Permissions are enforced by the server; this page only reflects them.</p>
      </Panel>
      <Panel title="Monitoring worker health" action={<button type="button" className="ops-btn" onClick={health.reload}>Refresh</button>}>
        <AsyncView state={health} isEmpty={() => false}>
          {h => (
            <p className="text-sm"><StatusBadge status={h.worker_alive ? 'online' : 'offline'} /> last heartbeat {ago(h.last_heartbeat)} · overdue sites {h.overdue_sites} · failing sites {h.failing_sites}
              {Object.keys(h.external_deliveries).length > 0 && ` · external deliveries ${Object.entries(h.external_deliveries).map(([k, v]) => `${k}: ${v}`).join(', ')}`}</p>
          )}
        </AsyncView>
      </Panel>
      <MonitorSettings site={site} admin={admin} />
      {tenantWide && <Channels />}
      <Panel title="Equipment control">
        <AsyncView state={policy} isEmpty={() => false}>
          {p => <p className="text-sm"><Badge color="#22c55e">physical control {p.physical_control}</Badge> {p.note}</p>}
        </AsyncView>
      </Panel>
    </div>
  )
}
