import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import FacilityTwin from '../components/ops/FacilityTwin'
import DigitalTwinCampus from '../components/DigitalTwinCampus'
import { MAX_BOXES, buildScene, flatten, paintOrder, sortFloors, visibleFaces } from '../components/twin/geometry'
import { http } from '../api'

const zone = (id, name, kind, extra = {}) => ({ id, name, kind, layout: null, children: [], assets: [], devices: [], ...extra })

const { data } = vi.hoisted(() => ({ data: {} }))
vi.mock('../api', () => ({
  http: {
    get: vi.fn(url => Promise.resolve({ data: url.endsWith('/hierarchy') ? data.hierarchy : url === '/v1/devices' ? data.devices
      : url.endsWith('/intelligence') ? data.intelligence : url.endsWith('/alerts') ? { alerts: data.alerts }
      : url.endsWith('/work-orders') ? { work_orders: data.orders } : url.includes('/aggregates') ? { buckets: [] } : { recoveries: [] } })),
    post: vi.fn(() => Promise.resolve({ data: {} })), delete: vi.fn(),
  },
}))

const sensor = (id, name, zoneId, quantity, status = 'online') => ({
  id, name, zone_id: zoneId, asset_id: null, simulated: false, metrics: [{ key: 'main', quantity, kind: 'counter' }],
  health: { status, last_seen: new Date().toISOString(), metrics: [{ key: 'main', stale: false, calibration: 'valid' }] },
})

beforeEach(() => {
  data.hierarchy = {
    zones: [zone('b1', 'North Tower', 'building', { children: [
      zone('f2', 'Floor 2', 'floor', { children: [zone('r2', 'Room 201', 'room')] }),
      zone('f1', 'Floor 1', 'floor', { children: [zone('r1', 'Room 101', 'room'), zone('r3', 'Laundry', 'room')] })] }),
    zone('b2', 'Annex', 'building')],
    unzoned_assets: [], unzoned_devices: [],
  }
  data.devices = [sensor('d1', 'Tower main meter', 'b1', 'water_volume'), sensor('d2', 'Laundry meter', 'r3', 'electricity_energy', 'offline')]
  data.intelligence = {
    water: { status: 'ok', window_days: 14, signals: [{ type: 'water_abnormal_consumption', device_id: 'd1' }], recommendations: [{ signal_type: 'water_abnormal_consumption', action: 'Check running fixtures.' }],
      meters: [{ device_id: 'd1', metric: 'main', unit: 'L', total_l: 5400, total_status: 'complete', coverage: 1 }] },
    energy: { status: 'ok', window_days: 14, signals: [], recommendations: [], meters: [{ device_id: 'd2', metric: 'main', unit: 'kWh', total_kwh: 12.5, total_status: 'partial', coverage: 0.4 }] },
  }
  data.alerts = [{ id: 'a1', type: 'energy_abnormal_load', severity: 'critical', title: 'Unusual load', zone_id: 'r3', device_id: 'd2' }]
  data.orders = [{ id: 'w1', zone_id: 'r3', title: 'Inspect dryer', status: 'open' }]
  http.post.mockClear()
})

const site = { id: 's1', name: 'Harbour Hotel', facility_type: 'hotel', data_origin: 'real', config: { modules: ['water', 'energy'] } }
const view = () => screen.getByRole('group', { name: /^3D schematic of/ })
const box = name => within(view()).queryByRole('button', { name: new RegExp(`^${name},`) })
const details = () => within(screen.getByRole('complementary', { name: 'Selection details' }))

async function open(role = 'viewer') {
  render(<FacilityTwin site={site} role={role} />)
  await screen.findByRole('group', { name: /^3D schematic of/ })
  await waitFor(() => expect(box('North Tower')).toHaveAccessibleName(/critical alert inside/i))
}

describe('schematic geometry', () => {
  const tower = zone('t', 'T', 'building', { children: ['Floor 10', 'Floor 2', 'Basement', 'Ground floor'].map(n => zone(n, n, 'floor')) })

  it('stacks floors in building order inside one footprint', () => {
    expect(sortFloors(tower.children).map(f => f.name)).toEqual(['Basement', 'Ground floor', 'Floor 2', 'Floor 10'])
    const floors = buildScene([tower]).items[0].children
    expect(new Set(floors.map(f => `${f.box.x},${f.box.y},${f.box.w},${f.box.d}`)).size).toBe(1)
    expect(floors.map(f => f.box.z)).toEqual([...floors.map(f => f.box.z)].sort((a, b) => a - b))
    expect(paintOrder(floors, { yaw: 40, pitch: 30 })).toEqual(floors)
  })

  it('gives zones equal footprints unless a placement was saved', () => {
    const saved = zone('s', 'Saved', 'building', { layout: { x: 2, y: 3, width: 30, depth: 4, height: 6 } })
    const [a, b, c] = buildScene([zone('a', 'A', 'building'), zone('b', 'B', 'building', { children: [zone('x', 'x', 'room'), zone('y', 'y', 'room')] }), saved]).items
    expect([a.box.w, a.box.d]).toEqual([b.box.w, b.box.d])
    expect(c.box).toMatchObject({ x: 2, y: 3, w: 30, d: 4, h: 6 })
  })

  it('shows only the faces turned towards the camera', () => {
    const sides = visibleFaces({ x: 0, y: 0, z: 0, w: 1, d: 1, h: 1 }, { yaw: 30, pitch: 30 }).map(f => f.side)
    expect(sides).toEqual(['south', 'east', 'top'])
  })

  it('does not draw every room of a large facility at once', () => {
    const large = Array.from({ length: 20 }, (_, b) => zone(`b${b}`, `Block ${b}`, 'building', { children: Array.from({ length: 10 }, (_, f) =>
      zone(`b${b}f${f}`, `Floor ${f}`, 'floor', { children: Array.from({ length: 30 }, (_, r) => zone(`b${b}f${f}r${r}`, `Room ${r}`, 'room')) })) }))
    const overview = flatten(buildScene(large).items)
    expect(overview.length).toBe(220)
    expect(overview.some(i => i.zone.kind === 'room')).toBe(false)
    expect(flatten(buildScene(large, large[0]).items).some(i => i.zone.kind === 'room')).toBe(false)
    expect(flatten(buildScene(large, large[0].children[0]).items).filter(i => i.zone.kind === 'room')).toHaveLength(30)
    const crowded = zone('c', 'Crowded', 'area', { children: Array.from({ length: 800 }, (_, i) => zone(`c${i}`, `Stall ${i}`, 'room')) })
    const scene = buildScene([crowded], crowded)
    expect(flatten(scene.items)).toHaveLength(MAX_BOXES)
    expect(scene.omitted).toBe(800 - (MAX_BOXES - 1))
  })
})

describe('facility Digital Twin', () => {
  it('rotates, tilts, pans and zooms from buttons and the keyboard', async () => {
    await open()
    const [yaw, pitch, zoom, box0] = ['data-yaw', 'data-pitch', 'data-zoom', 'viewBox'].map(a => view().getAttribute(a))
    fireEvent.click(screen.getByRole('button', { name: /Rotate right/ }))
    expect(view().getAttribute('data-yaw')).not.toBe(yaw)
    fireEvent.keyDown(view(), { key: 'ArrowUp' })
    expect(view().getAttribute('data-pitch')).not.toBe(pitch)
    fireEvent.keyDown(view(), { key: '+' })
    expect(Number(view().getAttribute('data-zoom'))).toBeGreaterThan(Number(zoom))
    fireEvent.keyDown(view(), { key: 'ArrowLeft', shiftKey: true })
    fireEvent.keyDown(view(), { key: '0' })
    expect(view().getAttribute('viewBox')).toBe(box0)
    fireEvent.pointerDown(view(), { pointerId: 1, clientX: 10, clientY: 10 })
    fireEvent.pointerMove(view(), { pointerId: 1, clientX: 90, clientY: 10, buttons: 1 })
    fireEvent.pointerUp(view(), { pointerId: 1 })
    expect(view().getAttribute('data-yaw')).not.toBe(yaw)
  })

  it('selects zones by keyboard and assistive technology, also after a drag', async () => {
    await open()
    fireEvent.pointerDown(view(), { pointerId: 1, clientX: 10, clientY: 10 })
    fireEvent.pointerMove(view(), { pointerId: 1, clientX: 90, clientY: 10, buttons: 1 })
    fireEvent.pointerUp(view(), { pointerId: 1 })
    fireEvent.click(box('North Tower'), { detail: 1 })
    expect(details().queryByRole('heading', { name: 'North Tower' })).not.toBeInTheDocument()
    fireEvent.click(box('North Tower'))
    expect(details().getByRole('heading', { name: 'North Tower' })).toBeInTheDocument()
    expect(box('Annex')).toHaveAttribute('tabindex', '0')
    fireEvent.keyDown(box('Annex'), { key: 'Enter' })
    expect(details().getByRole('heading', { name: 'Annex' })).toBeInTheDocument()
  })

  it('selects a building, isolates a floor and selects a room', async () => {
    await open()
    expect(screen.getByText(/not to scale/)).toBeInTheDocument()
    fireEvent.click(box('North Tower'))
    expect(details().getByRole('heading', { name: 'North Tower' })).toBeInTheDocument()
    fireEvent.click(within(screen.getByRole('group', { name: 'Floors of North Tower' })).getByRole('button', { name: 'Floor 1' }))
    expect(box('Floor 1')).toBeInTheDocument()
    expect(box('Floor 2')).not.toBeInTheDocument()
    expect(box('Annex')).not.toBeInTheDocument()
    fireEvent.click(box('Laundry'))
    expect(details().getByRole('heading', { name: 'Laundry' })).toBeInTheDocument()
    expect(details().getByText(/at least 12.5 kWh/)).toBeInTheDocument()
    expect(details().getByText('Unusual load')).toBeInTheDocument()
    expect(details().getByText('Inspect dryer')).toBeInTheDocument()
  })

  it('never shares a building meter out to rooms and reports missing sensors as unavailable', async () => {
    await open()
    fireEvent.change(screen.getByLabelText('Go to zone'), { target: { value: 'r1' } })
    expect(details().getByText(/Unavailable: no sensor is installed here/)).toBeInTheDocument()
    expect(details().queryByText(/5,400/)).not.toBeInTheDocument()
    expect(box('Room 101')).toHaveAccessibleName('Room 101, No sensor')
    fireEvent.change(screen.getByLabelText('Go to zone'), { target: { value: 'b1' } })
    expect(details().getByText(/5,400 L/)).toBeInTheDocument()
    expect(details().getByText('Measured in sub-zones')).toBeInTheDocument()
    expect(details().getByText('Check running fixtures.')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Go to zone'), { target: { value: 'b2' } })
    expect(details().getByText(/Unavailable: no sensor is installed here/)).toBeInTheDocument()
  })

  it('filters by resource layer and offers no layer without a sensor', async () => {
    await open()
    const layers = within(screen.getByRole('group', { name: 'Resource layer' }))
    expect(layers.queryByRole('button', { name: 'Waste' })).not.toBeInTheDocument()
    fireEvent.click(layers.getByRole('button', { name: 'Water' }))
    expect(box('North Tower')).toHaveAccessibleName('North Tower, Sensors reporting')
    fireEvent.click(layers.getByRole('button', { name: 'Energy' }))
    expect(box('North Tower')).toHaveAccessibleName(/No sensor of its own, 1 in sub-zones, Critical alert inside/)
  })

  it('lets only an administrator save a placement', async () => {
    await open('admin')
    fireEvent.click(box('Annex'))
    fireEvent.click(details().getByText('Adjust placement in the schematic'))
    fireEvent.change(details().getByLabelText('Width'), { target: { value: '8' } })
    fireEvent.click(details().getByRole('button', { name: 'Save placement' }))
    await waitFor(() => expect(http.post).toHaveBeenCalledWith('/v1/zones/b2/layout', { layout: { x: 0, y: 0, width: 8, depth: 4, height: 1 } }))
  })

  it('hides the placement editor from other roles', async () => {
    await open('staff')
    fireEvent.click(box('Annex'))
    expect(details().queryByText('Adjust placement in the schematic')).not.toBeInTheDocument()
  })
})

describe('analysis Digital Twin', () => {
  const water = { status: 'analyzed', resource_profile: { by_zone: [{ zone: 'Pump yard', amount: 900 }, { zone: 'Stores', amount: 40 }] },
    anomaly_events: [{ location: 'Pump yard', date: '2026-01-05', estimated_waste_liters: 70 }] }

  it('draws only the zones present in the analysed data on the shared renderer', () => {
    const picked = vi.fn()
    render(<DigitalTwinCampus waterData={water} onBuildingSelect={picked} />)
    expect(box('Pump yard')).toBeInTheDocument()
    expect(box('Stores')).toBeInTheDocument()
    expect(screen.queryByText(/Computer Lab|Seminar Hall|Canteen/)).not.toBeInTheDocument()
    expect(details().getByText('900 L')).toBeInTheDocument()
    expect(details().getByText('Unavailable')).toBeInTheDocument()
    fireEvent.click(box('Stores'))
    expect(picked).toHaveBeenLastCalledWith(expect.objectContaining({ name: 'Stores', risk: 'none', water: { level: 'none', value: '40 L' } }))
  })

  it('says so when there is nothing to place', () => {
    render(<DigitalTwinCampus />)
    expect(screen.getByText(/No water or energy observations/)).toBeInTheDocument()
  })
})
