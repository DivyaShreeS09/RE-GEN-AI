import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import WarRoom from '../components/ops/WarRoom'
import LossMap from '../components/ops/LossMap'
import FacilityActions from '../components/ops/FacilityActions'
import { Benchmarking, Projections, Score } from '../components/ops/Insights'
import { evidenceText, offeredModules, toApiConfig, fromApiConfig, blankConfig } from '../components/ops/model'

// Response shapes of the facility endpoints; every value is invented test data.
const ops = vi.hoisted(() => Object.fromEntries(['actionPlan', 'createWorkOrder', 'listInvestigations', 'listWorkOrders', 'runInvestigation',
  'siteHierarchy', 'startInvestigation', 'stepInvestigation', 'lossMap', 'siteScore', 'siteProjections', 'siteBenchmark'].map(name => [name, vi.fn()])))
vi.mock('../opsApi', () => ({ ...ops, apiMessage: e => e.message }))

const site = { id: 's1', name: 'Test site', data_origin: 'simulated', config: { timezone: 'UTC', currency: 'INR' } }
const item = { signal_id: 'water_abnormal_consumption:d1:w', type: 'water_abnormal_consumption', title: 'Water consumption above the contextual baseline', severity: 'warning',
  zone_id: 'z1', device_id: 'd1', metric: 'w', verifiable: true, action: 'Check for running fixtures.', evidence: { value_l: 500, baseline_l: 20, excess_l: 480 },
  alert: { id: 'a1', status: 'open' }, work_order: null }
const plan = { items: [item], other_open_work_orders: [], sections: { water: { status: 'ok', needs: [] }, energy: { status: 'insufficient_data', needs: ['An electricity meter.'] } },
  data_origin: 'simulated', note: 'Fixed inspection steps.', as_of: '2026-10-05T00:00:00Z' }
const zones = [{ id: 'z1', name: 'Block A', kind: 'building', children: [], assets: [], devices: [] }, { id: 'z2', name: 'Block B', kind: 'building', children: [], assets: [], devices: [] }]
const entry = (id, name, state, extra = {}) => ({ id, name, kind: 'building', parent_id: null, state, suspected: [], confirmed: [], meters: [], devices: 0, ...extra })
const mission = state => ({ id: 'm1', state, version: 3, inputs: { goal: 'water' }, events: [{ at: '2026-10-05T00:00:00Z', agent: 'Decision Engine Agent', action: 'planned', reason: 'Froze the evaluation.' }],
  result: { findings: [], pending: [] } })

beforeEach(() => {
  vi.clearAllMocks()
  ops.actionPlan.mockResolvedValue(plan)
  ops.siteHierarchy.mockResolvedValue({ zones, unzoned_assets: [], unzoned_devices: [] })
  ops.listWorkOrders.mockResolvedValue({ work_orders: [] })
  ops.listInvestigations.mockResolvedValue({ investigations: [mission('awaiting_approval')] })
  ops.createWorkOrder.mockResolvedValue({ id: 'o1' })
  ops.stepInvestigation.mockResolvedValue({})
})

describe('action plan', () => {
  it('raises the work order of a finding with its alert and measurement', async () => {
    const open = vi.fn()
    render(<FacilityActions site={site} role="staff" onOpenOrder={open} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Raise work order' }))
    await waitFor(() => expect(open).toHaveBeenCalledWith('o1'))
    expect(ops.createWorkOrder).toHaveBeenCalledWith(expect.objectContaining({ site_id: 's1', alert_id: 'a1', measure_device_id: 'd1', measure_metric: 'w' }))
    expect(screen.getByText(/Energy: insufficient data. An electricity meter./)).toBeInTheDocument()
  })

  it('offers a viewer no way to raise work', async () => {
    render(<FacilityActions site={site} role="viewer" />)
    await screen.findByText(item.title)
    expect(screen.queryByRole('button', { name: 'Raise work order' })).toBeNull()
  })

  it('prints measured numbers with the units their fields state', () => {
    expect(evidenceText({ value_l: 500, kwh: 3, level_pct: 97 })).toBe('value 500 L · value 3 kWh · level 97 %')
  })
})

describe('war room', () => {
  it('leaves approval to an administrator and shows the recorded log', async () => {
    const { unmount } = render(<WarRoom site={site} role="staff" />)
    expect(await screen.findByText('Waiting for an administrator to approve.')).toBeInTheDocument()
    expect(screen.getByText(/Froze the evaluation./)).toBeInTheDocument()
    unmount()
    render(<WarRoom site={site} role="admin" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Approve staff inspection' }))
    await waitFor(() => expect(ops.stepInvestigation).toHaveBeenCalledWith('m1', { version: 3, action: 'approve' }))
  })
})

describe('loss map', () => {
  it('shows each state from the evidence and never moves readings to another zone', async () => {
    ops.lossMap.mockResolvedValue({ window_days: 14, as_of: '2026-10-05T00:00:00Z', note: 'Direct meters only.', unassigned: null,
      states: { suspected_loss: 'Unconfirmed.', unmonitored: 'No device.' },
      zones: [entry('z1', 'Block A', 'suspected_loss', { devices: 1, suspected: [{ signal_id: item.signal_id, title: item.title, severity: 'warning', source: 'open_alert', alert_id: 'a1', data_origin: 'simulated' }] }),
        entry('z2', 'Block B', 'unmonitored')] })
    render(<LossMap site={site} role="admin" />)
    fireEvent.click(await screen.findByRole('button', { name: 'List view' }))
    const table = within(screen.getByRole('table'))
    expect(table.getByText('Suspected loss')).toBeInTheDocument()
    fireEvent.click(table.getByRole('button', { name: 'Block B' }))
    expect(screen.getByText(/Readings elsewhere are never divided between zones/)).toBeInTheDocument()
    fireEvent.click(table.getByRole('button', { name: 'Block A' }))
    expect(screen.getByRole('button', { name: 'Raise work order' })).toBeInTheDocument()
  })
})

describe('score, projections and benchmarking', () => {
  it('shows no score when the evidence is insufficient', async () => {
    ops.siteScore.mockResolvedValue({ status: 'insufficient_data', needs: ['Seven judged days.'], components: [], unavailable: { water: 'Seven judged days.' }, note: 'Heuristic.' })
    render(<Score site={site} />)
    expect(await screen.findByText('Insufficient evidence: no score is shown.')).toBeInTheDocument()
    expect(screen.queryByLabelText('Facility score')).toBeNull()
  })

  it('keeps potential, estimated and verified apart and asks for the assumption', async () => {
    const potential = { status: 'estimate', quantity_per_year: 1000, unit: 'L', basis: 'Scaled excess.', financial: { status: 'insufficient_data', needs: ['A tariff.'] }, emissions: { status: 'insufficient_data', needs: ['A factor.'] } }
    ops.siteProjections.mockResolvedValue({ status: 'ok', needs: [], verified: [], note: 'Conditional.', resources: [{ resource: 'water', potential, estimated: { status: 'insufficient_data', needs: ['An assumed share.'] } }] })
    render(<Projections site={site} />)
    expect(await screen.findByText('Unavailable. An assumed share.')).toBeInTheDocument()
    expect(screen.getByText('No value: A tariff.')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/Assumed share/), { target: { value: '40' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(ops.siteProjections).toHaveBeenLastCalledWith('s1', { reduction_pct: 40 }))
  })

  it('states why no peer comparison is made', async () => {
    ops.siteBenchmark.mockResolvedValue({ period: { start: 'a', end: 'b', days: 7 }, site_totals: [], intensity: { status: 'unavailable', needs: ['A sourced denominator.'] },
      comparison: { status: 'unavailable', needs: ['No published reference is included for the custom facility type.'] }, data_origin: 'real' })
    render(<Benchmarking site={site} />)
    expect(await screen.findByText(/No published reference is included/)).toBeInTheDocument()
  })
})

describe('configuration', () => {
  it('offers only modules that change the workspace and keeps emission factors across a save', () => {
    expect(offeredModules()).not.toContain('hardware')
    const stored = { ...toApiConfig(blankConfig('hotel')), emission_factors: [{ resource: 'electricity', unit: 'kWh', kg_co2e_per_unit: 0.7, valid_from: '2026-01-01', source: 'Test publication' }] }
    expect(toApiConfig(fromApiConfig(stored)).emission_factors).toEqual(stored.emission_factors)
  })
})
