// Plain-language names for the API's identifiers. The stored values are unchanged.

export const FACILITY_LABELS = {
  university: ['University or campus', 'Academic buildings, hostels, labs and dining'],
  apartment: ['Apartment community', 'Towers, common areas, pumps and treatment plants'],
  hotel: ['Hotel', 'Guest wings, kitchens, laundry and pool'],
  office: ['Office', 'Floors, server rooms, cafeteria and plant'],
  hospital: ['Hospital', 'Wards, theatres, sterilisation and biomedical waste'],
  industrial: ['Industrial site', 'Production lines, boilers, compressors and warehouse'],
  commercial: ['Commercial centre', 'Retail floors, food court, parking and plant'],
  custom: ['Custom facility', 'Start from an empty structure and build your own'],
}
export const facilityLabel = type => FACILITY_LABELS[type]?.[0] || type

// What each choice changes. `hardware` is stored for compatibility and changes nothing, so it is not offered.
export const MODULE_LABELS = {
  water: ['Water monitoring', 'Leak, unusual use and tank signals from your water meters, and a Water section.'],
  energy: ['Energy monitoring', 'Unusual load and out-of-hours signals from your energy meters, and an Energy section.'],
  waste_to_wealth: ['Waste-to-Wealth', 'A section to plan collections, record receipts, get reference recovery guidance and open recovery missions. Needs your PIN code.'],
  reporting: ['Reports', 'Evidence-backed facility reports, and a Reports section.'],
  benchmarking: ['Benchmarking', 'Use per student, room or bed from your sourced figure, compared with a published reference only where one applies.'],
  regen_score: ['RE:GEN Score', 'A heuristic indicator from measured excess and recorded collections; withheld when evidence is missing.'],
}

export const RESOURCE_LABELS = { water: 'Water', electricity: 'Electricity', waste: 'Waste', fuel: 'Fuel', gas: 'Gas', compressed_air: 'Compressed air', solar: 'Solar', other: 'Other' }
export const STATISTIC_LABELS = { latest: 'Latest reading', hourly_delta: 'Use in an hour', hourly_on_seconds: 'Seconds running in an hour', min_hourly_delta: 'Lowest use in any hour' }
export const SEVERITY_LABELS = { info: 'Information', warning: 'Warning', critical: 'Critical' }
export const DAY_LABELS = { mon: 'Mon', tue: 'Tue', wed: 'Wed', thu: 'Thu', fri: 'Fri', sat: 'Sat', sun: 'Sun' }
export const ROLE_LABELS = { admin: 'Administrator', staff: 'Staff', viewer: 'Viewer' }
export const QUANTITY_LABELS = {
  water_volume: 'Water used (L)', water_flow: 'Water flow (L/min)', tank_level_pct: 'Tank level (%)', tank_level: 'Tank depth (m)',
  electricity_energy: 'Electricity used (kWh)', electricity_power: 'Electrical load (kW)', voltage: 'Voltage (V)', current: 'Current (A)',
  power_factor: 'Power factor', equipment_state: 'Equipment on or off', runtime: 'Running time (s)', temperature: 'Temperature (°C)',
  humidity: 'Humidity (%)', waste_weight: 'Waste weight (kg)', occupancy: 'Occupancy (count)', solar_energy: 'Solar generation (kWh)', solar_power: 'Solar power (kW)',
}
export const ZONE_KINDS = { building: 'Building', area: 'Area', floor: 'Floor', room: 'Room', line: 'Production line', plant: 'Plant room', zone: 'Zone' }

const SIZE_LABELS = {
  students: 'Students', staff: 'Staff members', gross_floor_area_m2: 'Floor area (m²)', flats: 'Flats', residents: 'Residents',
  occupied_room_nights: 'Occupied room nights', available_rooms: 'Rooms available', covers_served: 'Meals served', employees: 'Employees',
  desks: 'Desks', occupied_beds: 'Occupied beds', licensed_beds: 'Licensed beds', patient_visits: 'Patient visits',
  production_units: 'Units produced', operating_hours: 'Operating hours', visitors: 'Visitors', tenants: 'Tenants',
}
export const sizeLabel = key => SIZE_LABELS[key] || key.replaceAll('_', ' ')

export const scheduleText = s => {
  const days = s.days.length === 7 ? 'Every day' : s.days.map(d => DAY_LABELS[d] || d).join(', ')
  return `${s.name}: ${days}, ${s.start}–${s.end}`
}

// Browsers still report some pre-rename zone names; show and store the current ones.
const RENAMED = { 'Asia/Calcutta': 'Asia/Kolkata', 'Asia/Saigon': 'Asia/Ho_Chi_Minh', 'Asia/Katmandu': 'Asia/Kathmandu', 'Asia/Rangoon': 'Asia/Yangon', 'Europe/Kiev': 'Europe/Kyiv' }
export const currentZone = zone => RENAMED[zone] || zone

const offset = zone => {
  try {
    return new Intl.DateTimeFormat('en-GB', { timeZone: zone, timeZoneName: 'shortOffset' }).formatToParts(new Date()).find(p => p.type === 'timeZoneName')?.value || ''
  } catch { return '' }
}
let zoneCache
export function timeZoneOptions(selected) {
  if (!zoneCache) {
    const all = typeof Intl.supportedValuesOf === 'function' ? Intl.supportedValuesOf('timeZone').map(currentZone) : []
    const unique = [...new Set(['Asia/Kolkata', 'UTC', ...all])]
    zoneCache = unique.map(zone => [zone, `${zone.replaceAll('_', ' ').replaceAll('/', ' – ')} (${offset(zone) || 'GMT'})`])
  }
  return !selected || zoneCache.some(([z]) => z === selected) ? zoneCache : [[selected, selected], ...zoneCache]
}

const COMMON_CURRENCIES = ['INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD', 'AUD', 'CAD', 'JPY', 'CHF', 'CNY', 'LKR', 'BDT', 'NPR', 'MYR', 'SAR', 'QAR', 'ZAR', 'KES']
export function currencyOptions(selected) {
  const names = typeof Intl.DisplayNames === 'function' ? new Intl.DisplayNames(['en'], { type: 'currency' }) : null
  const codes = selected && !COMMON_CURRENCIES.includes(selected) ? [selected, ...COMMON_CURRENCIES] : COMMON_CURRENCIES
  return codes.map(code => [code, `${(/^[A-Z]{3}$/.test(code) && names?.of(code)) || code} (${code})`])
}
