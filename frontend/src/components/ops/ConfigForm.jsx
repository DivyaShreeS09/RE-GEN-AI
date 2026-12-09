import { Field } from './ui'
import { DAYS, FACILITY_TYPES, RESOURCES, offeredModules } from './model'
import { DAY_LABELS, FACILITY_LABELS, MODULE_LABELS, QUANTITY_LABELS, RESOURCE_LABELS, SEVERITY_LABELS, STATISTIC_LABELS, currencyOptions, facilityLabel, timeZoneOptions } from './labels'

const STATS = ['latest', 'hourly_delta', 'hourly_on_seconds', 'min_hourly_delta']

const set = (c, onChange, patch) => onChange({ ...c, ...patch })
const upd = (list, i, patch) => list.map((x, j) => (j === i ? { ...x, ...patch } : x))
const grid = min => ({ gridTemplateColumns: `repeat(auto-fit,minmax(${min}px,1fr))` })

export function ScheduleEditor({ value, onChange }) {
  const change = (i, patch) => set(value, onChange, { schedules: upd(value.schedules, i, patch) })
  return (
    <fieldset className="space-y-2"><legend className="sr-only">Operating schedules</legend>
      {value.schedules.map((s, i) => (
        <div key={i} className="grid gap-2 items-end" style={grid(120)}>
          <Field label="Name"><input className="ops-input" value={s.name} onChange={e => change(i, { name: e.target.value })} /></Field>
          <Field label="Start"><input type="time" className="ops-input" value={s.start} onChange={e => change(i, { start: e.target.value })} /></Field>
          <Field label="End"><input type="time" className="ops-input" value={s.end} onChange={e => change(i, { end: e.target.value })} /></Field>
          <div role="group" aria-label="Days" className="flex flex-wrap gap-1">
            {DAYS.map(d => <button key={d} type="button" className="ops-chip" aria-pressed={s.days.includes(d)}
              onClick={() => change(i, { days: s.days.includes(d) ? s.days.filter(x => x !== d) : [...s.days, d] })}>{DAY_LABELS[d]}</button>)}
          </div>
          <button type="button" className="ops-btn ops-btn-danger" onClick={() => set(value, onChange, { schedules: value.schedules.filter((_, j) => j !== i) })}>Remove</button>
        </div>
      ))}
      <button type="button" className="ops-btn" onClick={() => set(value, onChange, { schedules: [...value.schedules, { name: 'Operating hours', days: DAYS.slice(0, 5), start: '08:00', end: '18:00' }] })}>Add schedule</button>
    </fieldset>
  )
}

export function TariffEditor({ value, onChange }) {
  const change = (i, patch) => set(value, onChange, { tariffs: upd(value.tariffs, i, patch) })
  return (
    <fieldset className="space-y-2"><legend className="sr-only">Tariffs</legend>
      {value.tariffs.map((t, i) => (
        <div key={i} className="grid gap-2 items-end" style={grid(120)}>
          <Field label="Resource"><select className="ops-input" value={t.resource} onChange={e => change(i, { resource: e.target.value })}>{RESOURCES.map(r => <option key={r} value={r}>{RESOURCE_LABELS[r]}</option>)}</select></Field>
          <Field label="Unit (kL, L, kWh…)"><input className="ops-input" value={t.unit} onChange={e => change(i, { unit: e.target.value })} /></Field>
          <Field label={`Price per unit (${value.currency})`}><input type="number" min="0" step="any" className="ops-input" value={t.price} onChange={e => change(i, { price: e.target.value })} /></Field>
          <Field label="Valid from"><input type="date" className="ops-input" value={t.valid_from} onChange={e => change(i, { valid_from: e.target.value })} /></Field>
          <Field label="Valid to"><input type="date" className="ops-input" value={t.valid_to || ''} onChange={e => change(i, { valid_to: e.target.value })} /></Field>
          <Field label="Source (bill, notice…)"><input className="ops-input" value={t.source} onChange={e => change(i, { source: e.target.value })} /></Field>
          <button type="button" className="ops-btn ops-btn-danger" onClick={() => set(value, onChange, { tariffs: value.tariffs.filter((_, j) => j !== i) })}>Remove</button>
        </div>
      ))}
      <button type="button" className="ops-btn" onClick={() => set(value, onChange, { tariffs: [...value.tariffs, { resource: 'water', unit: 'kL', price: '', valid_from: new Date().toISOString().slice(0, 10), valid_to: '', source: '' }] })}>Add tariff</button>
    </fieldset>
  )
}

export function EmissionFactorEditor({ value, onChange }) {
  const factors = value.emission_factors || []
  const change = (i, patch) => set(value, onChange, { emission_factors: upd(factors, i, patch) })
  return (
    <fieldset className="space-y-2"><legend className="sr-only">Emission factors</legend>
      {factors.map((f, i) => (
        <div key={i} className="grid gap-2 items-end" style={grid(120)}>
          <Field label="Resource"><select className="ops-input" value={f.resource} onChange={e => change(i, { resource: e.target.value, unit: e.target.value === 'water' ? 'kL' : 'kWh' })}>
            <option value="water">{RESOURCE_LABELS.water}</option><option value="electricity">{RESOURCE_LABELS.electricity}</option></select></Field>
          <Field label="Per unit"><select className="ops-input" value={f.unit} onChange={e => change(i, { unit: e.target.value })}>{(f.resource === 'water' ? ['kL', 'm3', 'L'] : ['kWh']).map(u => <option key={u}>{u}</option>)}</select></Field>
          <Field label="kg CO₂e per unit"><input type="number" min="0" step="any" className="ops-input" value={f.kg_co2e_per_unit} onChange={e => change(i, { kg_co2e_per_unit: e.target.value })} /></Field>
          <Field label="Valid from"><input type="date" className="ops-input" value={f.valid_from} onChange={e => change(i, { valid_from: e.target.value })} /></Field>
          <Field label="Source (publication, version)"><input className="ops-input" value={f.source} onChange={e => change(i, { source: e.target.value })} /></Field>
          <button type="button" className="ops-btn ops-btn-danger" onClick={() => set(value, onChange, { emission_factors: factors.filter((_, j) => j !== i) })}>Remove</button>
        </div>
      ))}
      <button type="button" className="ops-btn" onClick={() => set(value, onChange, { emission_factors: [...factors, { resource: 'electricity', unit: 'kWh', kg_co2e_per_unit: '', valid_from: new Date().toISOString().slice(0, 10), source: '' }] })}>Add emission factor</button>
    </fieldset>
  )
}

export function ThresholdEditor({ value, onChange }) {
  const change = (i, patch) => set(value, onChange, { thresholds: upd(value.thresholds, i, patch) })
  return (
    <fieldset className="space-y-2"><legend className="sr-only">Alert limits</legend>
      {value.thresholds.map((t, i) => (
        <div key={i} className="grid gap-2 items-end" style={grid(110)}>
          <Field label="Rule name"><input className="ops-input" value={t.id} onChange={e => change(i, { id: e.target.value })} /></Field>
          <Field label="Measurement"><select className="ops-input" value={t.quantity.startsWith('custom:') ? 'custom:' : t.quantity} onChange={e => change(i, { quantity: e.target.value })}>
            {Object.entries(QUANTITY_LABELS).map(([q, l]) => <option key={q} value={q}>{l}</option>)}<option value="custom:">Custom measurement…</option></select></Field>
          {t.quantity.startsWith('custom:') && <Field label="Custom measurement key"><input className="ops-input" value={t.quantity.slice(7)} onChange={e => change(i, { quantity: `custom:${e.target.value.trim()}` })} /></Field>}
          <Field label="Statistic"><select className="ops-input" value={t.statistic} onChange={e => change(i, { statistic: e.target.value })}>{STATS.map(s => <option key={s} value={s}>{STATISTIC_LABELS[s]}</option>)}</select></Field>
          <Field label="Comparator"><select className="ops-input" value={t.comparator} onChange={e => change(i, { comparator: e.target.value })}>{['>', '>=', '<', '<='].map(s => <option key={s}>{s}</option>)}</select></Field>
          <Field label="Value"><input type="number" step="any" className="ops-input" value={t.value} onChange={e => change(i, { value: e.target.value })} /></Field>
          <Field label="Severity"><select className="ops-input" value={t.severity} onChange={e => change(i, { severity: e.target.value })}>{['info', 'warning', 'critical'].map(s => <option key={s} value={s}>{SEVERITY_LABELS[s]}</option>)}</select></Field>
          <label className="text-xs text-slate-300 flex gap-1 items-center"><input type="checkbox" checked={Boolean(t.outside_schedule)} onChange={e => change(i, { outside_schedule: e.target.checked })} />only outside schedule</label>
          <button type="button" className="ops-btn ops-btn-danger" onClick={() => set(value, onChange, { thresholds: value.thresholds.filter((_, j) => j !== i) })}>Remove</button>
        </div>
      ))}
      <button type="button" className="ops-btn" onClick={() => set(value, onChange, { thresholds: [...value.thresholds, { id: `threshold-${Date.now().toString(36)}`, quantity: 'water_flow', statistic: 'latest', comparator: '>', value: '', severity: 'warning', window_hours: 1, outside_schedule: false }] })}>Add threshold</button>
    </fieldset>
  )
}

/** One collapsible group of settings, with a plain-language line about what it affects. */
function Section({ title, summary, help, open, children }) {
  return (
    <details className="ops-section" open={open}>
      <summary><span>{title}</span>{summary && <span className="ops-section-note">{summary}</span>}</summary>
      <div className="space-y-3 pt-3">{help && <p className="text-xs text-slate-400">{help}</p>}{children}</div>
    </details>
  )
}

const count = (n, word) => (n ? `${n} ${word}${n > 1 ? 's' : ''}` : 'none set')

export default function ConfigForm({ value, onChange }) {
  const oc = value.operating_context
  return (
    <div className="space-y-2">
      <Section title="Facility details" summary={facilityLabel(value.facility_type)} open>
        <div className="grid gap-3" style={grid(190)}>
          <Field label="Facility type"><select className="ops-input" value={value.facility_type} onChange={e => set(value, onChange, { facility_type: e.target.value })}>{FACILITY_TYPES.map(t => <option key={t} value={t}>{FACILITY_LABELS[t][0]}</option>)}</select></Field>
          <Field label="Time zone"><select className="ops-input" value={value.timezone} onChange={e => set(value, onChange, { timezone: e.target.value })}>{timeZoneOptions(value.timezone).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          <Field label="Currency"><select className="ops-input" value={value.currency} onChange={e => set(value, onChange, { currency: e.target.value })}>{currencyOptions(value.currency).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          <Field label="PIN code" hint="Used for regional waste recovery"><input inputMode="numeric" maxLength={6} className="ops-input" value={value.pin} onChange={e => set(value, onChange, { pin: e.target.value })} /></Field>
          <Field label="City or locality"><input className="ops-input" value={value.address.locality} onChange={e => set(value, onChange, { address: { ...value.address, locality: e.target.value } })} /></Field>
          <Field label="State"><input className="ops-input" value={value.address.state} onChange={e => set(value, onChange, { address: { ...value.address, state: e.target.value } })} /></Field>
        </div>
      </Section>
      <Section title="Monitoring modules" summary={count(offeredModules().filter(m => value.modules.includes(m)).length, 'module')}>
        <div className="grid gap-2" style={grid(240)}>
          {offeredModules().map(m => <label key={m} className="ops-check"><input type="checkbox" checked={value.modules.includes(m)}
            onChange={e => set(value, onChange, { modules: e.target.checked ? [...value.modules, m] : value.modules.filter(x => x !== m) })} />
            <span><strong className="block">{MODULE_LABELS[m][0]}</strong><span className="text-slate-400">{MODULE_LABELS[m][1]}</span></span></label>)}
        </div>
      </Section>
      <Section title="Operating schedules" summary={count(value.schedules.length, 'schedule')} help="When the facility is in use. Out-of-hours signals compare readings against these hours; with no schedule they are not produced.">
        <ScheduleEditor value={value} onChange={onChange} />
      </Section>
      <Section title="Tariffs" summary={count(value.tariffs.length, 'tariff')} help="Prices and the dates they apply. Without a tariff, no cost or saving is estimated.">
        <TariffEditor value={value} onChange={onChange} />
      </Section>
      <Section title="Emission factors" summary={count(value.emission_factors?.length || 0, 'factor')} help="Optional, with their source. Without a factor, no CO₂e figure is shown.">
        <EmissionFactorEditor value={value} onChange={onChange} />
      </Section>
      <Section title="Alert limits" summary={count(value.thresholds.length, 'limit')} help="Your own limits that raise an alert, in the unit shown for each measurement. Custom measurements are defined when you register a device under Assets & devices.">
        <ThresholdEditor value={value} onChange={onChange} />
      </Section>
      <Section title="Benchmarking" summary={oc.value !== '' && oc.value != null ? `${oc.value} ${oc.denominator}` : 'not set'} help="The size or activity that use is divided by, and where the number comes from. Leave empty if you do not have a documented figure.">
        <div className="grid gap-3" style={grid(190)}>
          <Field label="Period or context (optional)"><input className="ops-input" value={oc.label} onChange={e => set(value, onChange, { operating_context: { ...oc, label: e.target.value } })} /></Field>
          <Field label="What you are counting"><input className="ops-input" value={oc.denominator} onChange={e => set(value, onChange, { operating_context: { ...oc, denominator: e.target.value } })} /></Field>
          <Field label="Number"><input type="number" min="0" step="any" className="ops-input" value={oc.value} onChange={e => set(value, onChange, { operating_context: { ...oc, value: e.target.value } })} /></Field>
          <Field label="Source of the number"><input className="ops-input" value={oc.source} onChange={e => set(value, onChange, { operating_context: { ...oc, source: e.target.value } })} /></Field>
        </div>
      </Section>
      <Section title="Data retention and cloud AI" summary={value.policies.allow_cloud_ai ? 'cloud AI allowed' : 'cloud AI off'}>
        <div className="grid gap-3" style={grid(190)}>
          <Field label="Keep raw readings (days)"><input type="number" min="1" className="ops-input" value={value.policies.raw_retention_days} onChange={e => set(value, onChange, { policies: { ...value.policies, raw_retention_days: e.target.value } })} /></Field>
          <Field label="Keep summaries (days)" hint="At least as long as raw readings"><input type="number" min="1" className="ops-input" value={value.policies.rollup_retention_days} onChange={e => set(value, onChange, { policies: { ...value.policies, rollup_retention_days: e.target.value } })} /></Field>
        </div>
        <label className="ops-check"><input type="checkbox" checked={value.policies.allow_cloud_ai} onChange={e => set(value, onChange, { policies: { ...value.policies, allow_cloud_ai: e.target.checked } })} /><span>Allow cloud AI for this facility (each use still asks for consent)</span></label>
      </Section>
    </div>
  )
}
