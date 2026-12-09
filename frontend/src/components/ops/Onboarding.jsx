import { useEffect, useRef, useState } from 'react'
import { Building, Building2, Factory, GraduationCap, Hospital, Hotel, Shapes, Store } from 'lucide-react'
import { createSite, createZone, listTemplates, saveTemplate } from '../../opsApi'
import ZoneEditor from './ZoneEditor'
import { blankConfig, countZones, offeredModules, parseZones, toApiConfig, zonesToText, zonesValid } from './model'
import { AsyncView, Field, Notice, Panel } from './ui'
import { useAction, useAsync } from './helpers'
import { FACILITY_LABELS, MODULE_LABELS, RESOURCE_LABELS, ZONE_KINDS, currencyOptions, facilityLabel, scheduleText, sizeLabel, timeZoneOptions } from './labels'

const STEPS = ['Facility type', 'Basics', 'Structure', 'Monitoring', 'Review']
const PIN = /^[1-9][0-9]{5}$/
const ICONS = { university: GraduationCap, apartment: Building2, hotel: Hotel, office: Building, hospital: Hospital, industrial: Factory, commercial: Store, custom: Shapes }
// Which measure of size to suggest first; the user can change it or leave the number empty.
const SIZE_DEFAULT = { university: 'students', apartment: 'flats', hotel: 'available_rooms', office: 'employees', hospital: 'licensed_beds', industrial: 'gross_floor_area_m2', commercial: 'gross_floor_area_m2' }
const OWN = '__own__'

const copyZones = nodes => (nodes || []).map(n => ({ name: n.name, kind: n.kind || 'area', children: copyZones(n.children) }))

async function createTree(siteId, nodes, parent = null) {
  for (const node of nodes) {
    const zone = await createZone(siteId, { name: node.name.trim(), kind: node.kind.trim() || 'area', parent_id: parent })
    await createTree(siteId, node.children || [], zone.id)
  }
}

function TypeCards({ templates, selected, onPick }) {
  const builtin = templates.filter(t => t.origin !== 'custom')
  const own = templates.filter(t => t.origin === 'custom')
  const card = t => {
    const [title, text] = t.origin === 'custom' ? [t.name, `Your saved template · ${facilityLabel(t.facility_type)}`] : FACILITY_LABELS[t.facility_type] || [t.name, '']
    const Icon = ICONS[t.facility_type] || Shapes
    return (
      <button key={t.key} type="button" role="radio" aria-checked={selected?.key === t.key} onClick={() => onPick(t)} className="ops-card">
        <Icon className="w-6 h-6 text-cyan-300" aria-hidden="true" />
        <strong className="block text-sm text-white mt-2">{title}</strong>
        <span className="block text-xs text-slate-400 mt-1">{text}</span>
      </button>
    )
  }
  return (
    <div role="radiogroup" aria-label="Facility type" className="space-y-3">
      <div className="ops-cards">{builtin.map(card)}</div>
      {own.length > 0 && <><h4 className="text-xs text-slate-400">Your saved templates</h4><div className="ops-cards">{own.map(card)}</div></>}
    </div>
  )
}

function Row({ label, children }) {
  return <div className="ops-summary-row"><dt>{label}</dt><dd>{children}</dd></div>
}

function Outline({ nodes }) {
  return <ul className="pl-4 list-disc">{nodes.map((n, i) => <li key={i}>{n.name} <span className="text-slate-400">({ZONE_KINDS[n.kind] || n.kind})</span>{n.children?.length > 0 && <Outline nodes={n.children} />}</li>)}</ul>
}

export default function Onboarding({ onCreated, onCancel, rehearsal: startAsRehearsal = false }) {
  const templates = useAsync(listTemplates, [])
  const [step, setStep] = useState(0)
  const [template, setTemplate] = useState(null)
  const [name, setName] = useState('')
  const [config, setConfig] = useState(() => blankConfig())
  const [size, setSize] = useState({ measure: '', own: '', value: '', source: '' })
  const [zones, setZones] = useState([])
  const [text, setText] = useState(null)        // advanced text editing; null while it is closed
  const [useHours, setUseHours] = useState(true)
  const [templateName, setTemplateName] = useState('')
  const [rehearsal, setRehearsal] = useState(startAsRehearsal)
  const [created, setCreated] = useState(null)  // set once the server has the facility, so a retry never creates it twice
  const act = useAction()
  const save = useAction()
  const heading = useRef(null)
  useEffect(() => { heading.current?.focus() }, [step])

  const patch = values => setConfig(c => ({ ...c, ...values }))
  const pick = t => {
    setTemplate(t)
    patch({ facility_type: t.facility_type })
    setZones(copyZones(t.suggested_zones))
    setText(null)
    setUseHours(true)
    setSize({ measure: SIZE_DEFAULT[t.facility_type] || OWN, own: '', value: '', source: '' })
  }

  const measure = size.measure === OWN ? size.own.trim() : size.measure
  const hasSize = size.value !== ''
  const pinBad = config.pin !== '' && !PIN.test(config.pin)
  const needsPin = config.modules.includes('waste_to_wealth') && !PIN.test(config.pin)
  const sizeOk = !hasSize || (Number(size.value) >= 0 && Boolean(measure) && size.source.trim().length > 0)
  const structureOk = zonesValid(zones)
  const ready = [Boolean(template), name.trim().length > 0 && !pinBad && sizeOk, structureOk && text === null, !needsPin, true]
  const sizes = [...new Set([...(template?.denominators || []), 'gross_floor_area_m2'].filter(d => d !== 'define your own'))]
  const hours = template?.suggested_schedules || []

  const body = () => {
    const full = {
      ...config,
      operating_context: hasSize ? { label: '', denominator: measure, value: size.value, source: size.source.trim() } : { label: '', denominator: '', value: '', source: '' },
      schedules: useHours ? hours.map(s => ({ ...s })) : [],
    }
    // The server fills a template's suggested hours into an empty schedule list. Declining them therefore means sending
    // the template's other suggestions ourselves instead of asking the server to apply the template.
    const apply = useHours || hours.length === 0
    if (!apply) {
      full.template = template.key
      full.kpis = template.kpis || []
      full.resource_streams = (template.resource_streams || []).filter(r => r in RESOURCE_LABELS).map(resource => ({ resource, sources: [] }))
    }
    return { name: name.trim(), ...(apply ? { template: template.key } : {}), config: toApiConfig(full), data_origin: rehearsal ? 'simulated' : 'real' }
  }

  const create = () => act.run(async () => {
    const site = await createSite(body())
    try { await createTree(site.id, zones) } catch (error) { setCreated(site); throw error }
    onCreated(site)
  })
  const saveAs = () => save.run(async () => {
    const key = templateName.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')
    await saveTemplate({
      key, name: templateName.trim(), facility_type: config.facility_type, suggested_zones: zones, suggested_equipment: template?.suggested_equipment || [],
      suggested_schedules: hours.map(s => ({ name: s.name, days: s.days, start: s.start, end: s.end })), operating_contexts: template?.operating_contexts || [],
      resource_streams: template?.resource_streams || [], kpis: template?.kpis || [], denominators: template?.denominators || [],
    })
    setTemplateName('')
    templates.reload()
  })

  return (
    <Panel className="ops-wizard" action={onCancel && !created && <button type="button" className="ops-btn" onClick={onCancel}>Cancel</button>} title="Create a facility">
      <ol aria-label="Progress" className="ops-steps">
        {STEPS.map((s, i) => <li key={s} aria-current={i === step ? 'step' : undefined} data-done={i < step || undefined}><span>{i + 1}</span><span className="ops-step-name">{s}</span></li>)}
      </ol>
      <h4 ref={heading} tabIndex={-1} className="text-base font-semibold text-white mb-3 outline-none">Step {step + 1} of {STEPS.length}: {STEPS[step]}</h4>

      {step === 0 && (
        <AsyncView state={templates} isEmpty={() => false}>
          {d => <><p className="text-sm text-slate-400 mb-3">Pick the closest match. It only suggests a starting structure, which you can change completely. No readings or figures are added.</p>
            <TypeCards templates={d.templates} selected={template} onPick={pick} /></>}
        </AsyncView>
      )}

      {step === 1 && (
        <div className="space-y-4">
          <Field label="Facility name"><input required maxLength={160} className="ops-input" value={name} onChange={e => setName(e.target.value)} placeholder="The name your team uses" /></Field>
          <div className="ops-form-grid">
            <Field label="PIN code (optional)" hint="6 digits. Needed for regional waste recovery."><input inputMode="numeric" maxLength={6} className="ops-input" value={config.pin} aria-invalid={pinBad} onChange={e => patch({ pin: e.target.value.trim() })} /></Field>
            <Field label="City or locality (optional)"><input maxLength={160} className="ops-input" value={config.address.locality} onChange={e => patch({ address: { ...config.address, locality: e.target.value } })} /></Field>
            <Field label="State (optional)"><input maxLength={160} className="ops-input" value={config.address.state} onChange={e => patch({ address: { ...config.address, state: e.target.value } })} /></Field>
            <Field label="Time zone" hint="Used for days, hours and reports."><select className="ops-input" value={config.timezone} onChange={e => patch({ timezone: e.target.value })}>
              {timeZoneOptions(config.timezone).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
            <Field label="Currency" hint="Used for tariffs and cost estimates."><select className="ops-input" value={config.currency} onChange={e => patch({ currency: e.target.value })}>
              {currencyOptions(config.currency).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          </div>
          {pinBad && <Notice kind="error">A PIN code has 6 digits and does not start with 0.</Notice>}
          <fieldset className="ops-form-grid"><legend className="text-sm text-slate-200 mb-1">How big is it? <span className="text-slate-400">(optional, used to compare use per person, room or area)</span></legend>
            <Field label="Measured by"><select className="ops-input" value={size.measure} onChange={e => setSize({ ...size, measure: e.target.value })}>
              {sizes.map(d => <option key={d} value={d}>{sizeLabel(d)}</option>)}<option value={OWN}>Something else…</option></select></Field>
            {size.measure === OWN && <Field label="What you are counting"><input maxLength={160} className="ops-input" value={size.own} onChange={e => setSize({ ...size, own: e.target.value })} /></Field>}
            <Field label="Number"><input type="number" min="0" step="any" className="ops-input" value={size.value} onChange={e => setSize({ ...size, value: e.target.value })} /></Field>
            {hasSize && <Field label="Where this number comes from" hint="Required with a number, so that comparisons can cite it."><input maxLength={160} className="ops-input" value={size.source} onChange={e => setSize({ ...size, source: e.target.value })} placeholder="e.g. admissions register" /></Field>}
          </fieldset>
          <label className="ops-check"><input type="checkbox" checked={rehearsal} onChange={e => setRehearsal(e.target.checked)} />
            <span><strong>Rehearsal facility</strong> — for practice with simulated data only. It is labelled SIMULATED everywhere and this cannot be changed later.</span></label>
        </div>
      )}

      {step === 2 && (
        <div className="space-y-3">
          <p className="text-sm text-slate-400">Arrange buildings, areas, floors and rooms the way your site is organised. {zones.length > 0 && 'The suggested names are only a starting point.'}</p>
          {text === null && <ZoneEditor value={zones} onChange={setZones} />}
          {!structureOk && text === null && <Notice kind="error">Every zone needs a name and a type before you can continue.</Notice>}
          <details className="ops-section">
            <summary>Advanced: edit as text, or save as a template</summary>
            <div className="space-y-3 pt-3">
              {text === null
                ? <button type="button" className="ops-btn" onClick={() => setText(zonesToText(zones))}>Edit structure as text</button>
                : <>
                  <Field label="One zone per line, two spaces of indent per level, optional “| type”"><textarea className="ops-input font-mono" rows={10} value={text} onChange={e => setText(e.target.value)} /></Field>
                  <div className="flex gap-2"><button type="button" className="ops-btn ops-btn-primary" onClick={() => { setZones(parseZones(text)); setText(null) }}>Apply text</button>
                    <button type="button" className="ops-btn" onClick={() => setText(null)}>Discard text changes</button></div></>}
              <div className="flex flex-wrap gap-2 items-end">
                <Field label="Save this structure as your own template"><input className="ops-input" maxLength={160} value={templateName} onChange={e => setTemplateName(e.target.value)} placeholder="Template name" /></Field>
                <button type="button" className="ops-btn" disabled={save.pending || templateName.trim().length < 2 || !structureOk} onClick={saveAs}>Save template</button>
              </div>
              {save.error && <Notice kind="error">{save.error}</Notice>}
            </div>
          </details>
          {text !== null && <p className="text-xs text-amber-300">Apply or discard the text changes to continue.</p>}
        </div>
      )}

      {step === 3 && (
        <div className="space-y-3">
          <p className="text-sm text-slate-400">Choose what you want to work with. You can change this later in Settings.</p>
          <div className="ops-cards" role="group" aria-label="Monitoring modules">
            {offeredModules().map(m => {
              const on = config.modules.includes(m)
              return (
                <label key={m} className="ops-card ops-card-check" data-on={on || undefined}>
                  <input type="checkbox" checked={on} onChange={e => patch({ modules: e.target.checked ? [...config.modules, m] : config.modules.filter(x => x !== m) })} />
                  <span><strong className="block text-sm text-white">{MODULE_LABELS[m][0]}</strong><span className="block text-xs text-slate-400 mt-1">{MODULE_LABELS[m][1]}</span></span>
                </label>
              )
            })}
          </div>
          {config.modules.includes('waste_to_wealth') && (
            <div className="max-w-xs"><Field label="PIN code for waste recovery"><input inputMode="numeric" maxLength={6} className="ops-input" value={config.pin} onChange={e => patch({ pin: e.target.value.trim() })} /></Field></div>)}
          {needsPin && <Notice kind="error">Waste recovery needs a 6-digit PIN code. Enter it above or turn the module off.</Notice>}
        </div>
      )}

      {step === 4 && (
        <div className="space-y-4">
          <dl className="ops-summary">
            <Row label="Name">{name.trim()} {rehearsal && <span className="text-amber-300">· rehearsal (simulated data only)</span>}</Row>
            <Row label="Type">{facilityLabel(config.facility_type)}</Row>
            <Row label="Location">{[config.address.locality, config.address.state, config.pin].filter(Boolean).join(', ') || 'Not given'}</Row>
            <Row label="Time zone">{timeZoneOptions(config.timezone).find(([v]) => v === config.timezone)?.[1] || config.timezone}</Row>
            <Row label="Currency">{currencyOptions(config.currency).find(([v]) => v === config.currency)?.[1] || config.currency}</Row>
            <Row label="Size">{hasSize ? `${size.value} · ${sizeLabel(measure)} (source: ${size.source.trim()})` : 'Not given'}</Row>
            <Row label="Monitoring">{offeredModules().filter(m => config.modules.includes(m)).map(m => MODULE_LABELS[m][0]).join(', ') || 'None selected'}</Row>
            <Row label={`Structure (${countZones(zones)} zones)`}>{zones.length ? <Outline nodes={zones} /> : 'No zones yet'}</Row>
          </dl>
          {hours.length > 0 && (
            <div className="glass-card-blue p-3 space-y-2">
              <p className="text-sm text-slate-200">Suggested operating hours for this type</p>
              <ul className="text-xs text-slate-300 list-disc pl-5">{hours.map((s, i) => <li key={i}>{scheduleText(s)}</li>)}</ul>
              <label className="ops-check"><input type="checkbox" checked={useHours} onChange={e => setUseHours(e.target.checked)} /><span>Use these hours. Out-of-hours signals depend on them; check they match your site.</span></label>
            </div>)}
          <p className="text-xs text-slate-400">Starting policy: raw readings kept 90 days, summaries 1095 days, staff approval required, cloud AI off. No tariffs or alert limits are set. Change any of this in Settings. Nothing is measured until a registered device reports.</p>
          {act.error && <Notice kind="error">{created ? `The facility was created, but not all zones could be added: ${act.error} Add the rest under Assets & devices.` : act.error}</Notice>}
        </div>
      )}

      <div className="flex flex-wrap gap-2 mt-5 justify-between">
        <button type="button" className="ops-btn" disabled={step === 0 || act.pending || Boolean(created)} onClick={() => setStep(step - 1)}>Back</button>
        {step < STEPS.length - 1
          ? <button type="button" className="ops-btn ops-btn-primary" disabled={!ready[step]} onClick={() => setStep(step + 1)}>Continue</button>
          : created
            ? <button type="button" className="ops-btn ops-btn-primary" onClick={() => onCreated(created)}>Open facility</button>
            : <button type="button" className="ops-btn ops-btn-primary" disabled={act.pending} onClick={create}>{act.pending ? 'Creating…' : 'Create facility'}</button>}
      </div>
    </Panel>
  )
}
