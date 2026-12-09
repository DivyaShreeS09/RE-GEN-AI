// Pure rules and conversions used by the facility screens: no React here.
import { currentZone } from './labels'
import { fmtTime, num } from './helpers'

export const FACILITY_TYPES = ['university', 'apartment', 'hotel', 'office', 'hospital', 'industrial', 'commercial', 'custom']
export const DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
/** Choices to show. Each changes what the workspace does; the stored `hardware` flag changes nothing, so it is kept but not offered. */
export const offeredModules = () => ['water', 'energy', 'waste_to_wealth', 'benchmarking', 'regen_score', 'reporting']
export const RESOURCES = ['water', 'electricity', 'waste', 'fuel', 'gas', 'compressed_air', 'solar', 'other']

export const blankConfig = (type = 'custom') => ({
  facility_type: type, pin: '', timezone: currentZone(Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'), currency: 'INR', address: { locality: '', state: '' },
  operating_context: { label: '', denominator: '', value: '', source: '' }, schedules: [], tariffs: [], emission_factors: [], thresholds: [], modules: ['water', 'energy', 'benchmarking', 'regen_score', 'hardware', 'reporting'],
  policies: { raw_retention_days: 90, rollup_retention_days: 1095, require_staff_approval: true, allow_cloud_ai: false },
})

/** Convert the editable form state to the API's FacilityConfig (money in major units becomes integer minor units). */
export function toApiConfig(c) {
  const out = {
    facility_type: c.facility_type, timezone: c.timezone.trim(), currency: c.currency.trim().toUpperCase(), modules: c.modules,
    schedules: c.schedules.map(s => ({ name: s.name, days: s.days, start: s.start, end: s.end })),
    tariffs: c.tariffs.map(t => ({ resource: t.resource, unit: t.unit, price_minor_per_unit: Math.round(Number(t.price) * 100), valid_from: t.valid_from, valid_to: t.valid_to || null, source: t.source })),
    thresholds: c.thresholds.map(t => ({ id: t.id, quantity: t.quantity, statistic: t.statistic, comparator: t.comparator, value: Number(t.value), severity: t.severity, window_hours: Number(t.window_hours) || 1, outside_schedule: Boolean(t.outside_schedule), ...(t.zone_id ? { zone_id: t.zone_id } : {}) })),
    policies: { raw_retention_days: Number(c.policies.raw_retention_days), rollup_retention_days: Number(c.policies.rollup_retention_days), require_staff_approval: c.policies.require_staff_approval, allow_cloud_ai: c.policies.allow_cloud_ai },
  }
  // Settings this form does not edit must survive a save unchanged.
  for (const key of ['template', 'units', 'holidays', 'resource_streams', 'kpis']) if (c[key] != null) out[key] = c[key]
  if (c.emission_factors?.length) {
    out.emission_factors = c.emission_factors.map(f => ({ resource: f.resource, unit: f.unit, kg_co2e_per_unit: Number(f.kg_co2e_per_unit), valid_from: f.valid_from, source: f.source }))
  }
  if (c.pin) out.pin = c.pin.trim()
  const addr = Object.fromEntries(Object.entries(c.address || {}).filter(([, v]) => v))
  if (Object.keys(addr).length) out.address = addr
  const oc = c.operating_context || {}
  if (oc.label || oc.denominator) {
    out.operating_context = { ...(oc.label ? { label: oc.label } : {}), ...(oc.denominator ? { denominator: oc.denominator } : {}),
      ...(oc.value !== '' && oc.value != null ? { value: Number(oc.value), source: oc.source } : {}) }
  }
  return out
}

/** Load a stored configuration back into form state. */
export function fromApiConfig(c) {
  const base = blankConfig(c.facility_type)
  // The API returns null for unset text; form inputs need a missing key so that the blank default applies.
  const set = values => Object.fromEntries(Object.entries(values || {}).filter(([, v]) => v != null))
  return { ...base, ...c, pin: c.pin || '', address: { ...base.address, ...set(c.address) }, operating_context: { ...base.operating_context, ...set(c.operating_context) },
    tariffs: (c.tariffs || []).map(t => ({ ...t, price: t.price_minor_per_unit / 100, valid_to: t.valid_to || '' })), policies: { ...base.policies, ...(c.policies || {}) } }
}

export const MAX_DEPTH = 12   // the server refuses deeper structures

export const countZones = nodes => nodes.reduce((n, z) => n + 1 + countZones(z.children || []), 0)
export const zonesValid = (nodes, depth = 0) => depth < MAX_DEPTH
  ? nodes.every(z => z.name.trim() && String(z.kind || '').trim() && zonesValid(z.children || [], depth + 1))
  : nodes.length === 0

/** API shape of one measurement row; unit and bounds are sent only for custom quantities. */
export function toMetric({ custom_unit, custom_min, custom_max, ...m }) {
  const out = { ...m, expected_interval_s: Number(m.expected_interval_s) || null }
  if (m.quantity === 'custom') Object.assign(out, { custom_unit: (custom_unit || '').trim(), custom_min: Number(custom_min), custom_max: Number(custom_max) })
  return out
}

export function nextActions(order, role) {
  const admin = role === 'admin'
  const by = { finding: [['investigate', 'Start investigation'], ['assign', 'Assign…', true]], investigating: [['assign', 'Assign…', true]],
    assigned: [['request-approval', 'Request approval']], awaiting_approval: [['approve', 'Approve', true]], approved: [['start', 'Start work']],
    in_progress: [['complete', 'Record completion…']], awaiting_verification: [['verify', 'Verify with measurements', true]], verified: [['close', 'Close', true]] }
  const actions = (by[order.status] || []).filter(([, , adminOnly]) => !adminOnly || admin)
  if (admin && !['closed', 'cancelled', 'verified'].includes(order.status)) actions.push(['cancel', 'Cancel', true])
  return actions
}

/** Value for <input type="datetime-local">: the browser reads it back as local time, so it must be written as local time. */
export const localInput = (date = new Date()) => new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)

/** Indented text to a zone tree: two spaces per level, optional "| kind". */
export const parseZones = text => {
  const root = []
  const stack = [{ depth: -1, children: root }]
  text.split('\n').filter(line => line.trim()).forEach(line => {
    const depth = Math.floor((line.length - line.trimStart().length) / 2)
    const [name, kind] = line.trim().split('|').map(s => s.trim())
    const node = { name, kind: kind || 'area', children: [] }
    while (stack.length > 1 && stack[stack.length - 1].depth >= depth) stack.pop()
    stack[stack.length - 1].children.push(node)
    stack.push({ depth, children: node.children })
  })
  return root
}
export const zonesToText = (nodes, depth = 0) => nodes.map(n => `${'  '.repeat(depth)}${n.name} | ${n.kind || 'area'}\n${zonesToText(n.children || [], depth + 1)}`).join('')

const QUANTITY_GROUPS = {
  water: ['water_volume', 'water_flow', 'tank_level_pct', 'tank_level'],
  energy: ['electricity_energy', 'electricity_power', 'voltage', 'current', 'power_factor', 'solar_energy', 'solar_power'],
}
/** Devices reduced to the measurements of one resource; devices with none are left out. */
export const devicesFor = (devices, resource) => devices
  .map(d => ({ ...d, metrics: (d.metrics || []).filter(m => QUANTITY_GROUPS[resource].includes(m.quantity)) }))
  .filter(d => d.metrics.length)

const TABS = [['overview', 'Overview'], ['assets', 'Assets & devices'], ['live', 'Live monitoring'], ['water', 'Water'], ['energy', 'Energy'], ['waste', 'Waste-to-Wealth'],
  ['warroom', 'Agent War Room'], ['lossmap', 'Resource Loss Map'], ['topology', 'Digital Twin'], ['alerts', 'Alerts'], ['actions', 'Action plan'],
  ['orders', 'Maintenance & work orders'], ['score', 'RE:GEN Score'], ['projections', 'Impact projections'], ['benchmark', 'Benchmarking'], ['reports', 'Reports'], ['settings', 'Settings']]

/** Sections that apply to a facility. A resource section appears when the facility's configuration selects it; the server still authorizes every request. */
export function tabsFor(config) {
  const modules = config?.modules
  if (!modules) return TABS
  const metered = modules.includes('water') || modules.includes('energy')
  const applies = {
    water: modules.includes('water'), energy: modules.includes('energy'), reports: modules.includes('reporting'),
    warroom: metered, lossmap: metered, actions: metered, projections: metered, score: modules.includes('regen_score'), benchmark: modules.includes('benchmarking'),
    waste: modules.includes('waste_to_wealth') || (config.resource_streams || []).some(s => s.resource === 'waste'),
  }
  return TABS.filter(([key]) => applies[key] !== false)
}

const UNITS = { _l: 'L', _kwh: 'kWh', kwh: 'kWh', _pct: '%', _on_seconds: 's', on_seconds: 's', _kw: 'kW', _l_per_min: 'L/min' }

/** Several hours can raise the same finding; the figures shown belong to the latest. */
export const repeatText = n => (n > 1 ? `Raised ${n} times in the evaluation window; the figures are from the latest.` : '')

/** The measured numbers of a signal, in the units their field names state. Nothing is derived here. */
export function evidenceText(evidence = {}) {
  const parts = Object.entries(evidence).filter(([, v]) => typeof v === 'number').map(([key, value]) => {
    const suffix = Object.keys(UNITS).sort((a, b) => b.length - a.length).find(s => key.endsWith(s))
    const label = key === 'kwh' ? 'value' : (suffix && key !== suffix ? key.slice(0, -suffix.length) : key).replaceAll('_', ' ')
    return `${label} ${num(value, 2)}${suffix ? ` ${UNITS[suffix]}` : ''}`
  })
  const money = evidence.financial
  if (money?.status === 'estimate') parts.push(`estimated value ${num(money.amount, 2)} ${money.currency} (not verified)`)
  return [evidence.hour_start && `hour starting ${fmtTime(evidence.hour_start)}`, ...parts].filter(Boolean).join(' · ')
}
