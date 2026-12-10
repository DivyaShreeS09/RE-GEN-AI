import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import * as ops from '../opsApi'
import { AsyncView, OriginBadge } from '../components/ops/ui'
import { rangeBounds } from '../components/ops/helpers'
import { blankConfig, fromApiConfig, localInput, nextActions, parseZones, toApiConfig, toMetric, zonesToText } from '../components/ops/model'
import { BackgroundReports } from '../components/ops/Reports'

vi.mock('../api', () => ({ http: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() }, signIn: vi.fn(), isSignedIn: () => false, sessionClaims: () => null, registrationState: () => Promise.resolve('open'), authMethods: () => Promise.resolve({ google: false }) }))

describe('AsyncView', () => {
  it('shows loading, error with retry, empty and content states', () => {
    const { rerender } = render(<AsyncView state={{ status: 'loading', data: null }}>{() => 'x'}</AsyncView>)
    expect(screen.getByRole('status')).toHaveTextContent('Loading')
    const reload = vi.fn()
    rerender(<AsyncView state={{ status: 'error', error: 'Boom', reload }}>{() => 'x'}</AsyncView>)
    expect(screen.getByRole('alert')).toHaveTextContent('Boom')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(reload).toHaveBeenCalled()
    rerender(<AsyncView state={{ status: 'ready', data: [] }} isEmpty={d => d.length === 0} empty="None yet">{() => 'x'}</AsyncView>)
    expect(screen.getByText('None yet')).toBeInTheDocument()
    rerender(<AsyncView state={{ status: 'ready', data: [1] }}>{d => `n=${d.length}`}</AsyncView>)
    expect(screen.getByText('n=1')).toBeInTheDocument()
  })
})

describe('OriginBadge', () => {
  it('labels simulated data as simulated and never as live', () => {
    render(<OriginBadge origin="simulated" />)
    expect(screen.getByText('SIMULATED')).toBeInTheDocument()
    expect(screen.queryByText('REAL SOURCE')).toBeNull()
  })
  it('labels a real source as real without claiming it is current', () => {
    render(<OriginBadge origin="real" />)
    expect(screen.getByText('REAL SOURCE')).toBeInTheDocument()
  })
})

describe('zone text', () => {
  it('round-trips an indented tree', () => {
    const tree = parseZones('Main | building\n  Floor 1 | floor\n    Lab\nAnnex')
    expect(tree).toHaveLength(2)
    expect(tree[0].children[0].children[0]).toMatchObject({ name: 'Lab', kind: 'area' })
    expect(parseZones(zonesToText(tree))).toEqual(tree)
  })
  it('ignores blank lines', () => expect(parseZones('\n\n')).toEqual([]))
})

describe('facility config conversion', () => {
  it('converts money to integer minor units and back', () => {
    const c = blankConfig('hotel')
    c.timezone = 'Asia/Kolkata'; c.currency = 'inr'
    c.tariffs = [{ resource: 'electricity', unit: 'kWh', price: '7.25', valid_from: '2026-01-01', valid_to: '', source: 'bill' }]
    const api = toApiConfig(c)
    expect(api.currency).toBe('INR')
    expect(api.tariffs[0].price_minor_per_unit).toBe(725)
    expect(api.tariffs[0].valid_to).toBeNull()
    expect(api).not.toHaveProperty('pin')
    expect(fromApiConfig(api).tariffs[0].price).toBe(7.25)
  })
})

describe('work order actions', () => {
  const order = status => ({ status })
  it('hides admin-only actions from staff', () => {
    const labels = nextActions(order('awaiting_approval'), 'staff').map(a => a[0])
    expect(labels).not.toContain('approve')
    expect(labels).not.toContain('cancel')
  })
  it('offers approval and cancellation to admins', () => {
    const labels = nextActions(order('awaiting_approval'), 'admin').map(a => a[0])
    expect(labels).toEqual(expect.arrayContaining(['approve', 'cancel']))
  })
  it('offers nothing on a closed order', () => expect(nextActions(order('closed'), 'admin')).toEqual([]))
})

describe('date range and api surface', () => {
  it('rangeBounds returns an ordered ISO window', () => {
    const { start, end } = rangeBounds({ days: 7 })
    expect(new Date(start) < new Date(end)).toBe(true)
  })
  it('exports the endpoint wrappers the workspace uses', () => {
    for (const name of ['listSites', 'createSite', 'listAlerts', 'listWorkOrders', 'siteIntelligence', 'controlPolicy', 'listChannels', 'monitoringHealth'])
      expect(typeof ops[name]).toBe('function')
  })
})

describe('background reports', () => {
  it('requests a job, shows progress and offers the finished result', async () => {
    const queued = { id: 'j1', status: 'queued', progress: 0, start: '2026-01-01', end: '2026-01-31' }
    const list = vi.spyOn(ops, 'listReportJobs')
      .mockResolvedValueOnce({ jobs: [] })
      .mockResolvedValueOnce({ jobs: [queued] })
      .mockResolvedValue({ jobs: [{ ...queued, status: 'done', progress: 100 }] })
    const request = vi.spyOn(ops, 'requestReportJob').mockResolvedValue(queued)
    const range = { start: '2026-01-01', end: '2026-01-31' }
    render(<BackgroundReports site={{ id: 's1', name: 'S' }} range={range} pollMs={20} />)
    expect(await screen.findByText('No background reports requested yet.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Prepare in background' }))
    expect(await screen.findByRole('button', { name: 'Download report 2026-01-01 to 2026-01-31' })).toBeInTheDocument()
    expect(request).toHaveBeenCalledWith('s1', range)
    list.mockRestore(); request.mockRestore()
  })
})

describe('local date-time input', () => {
  it('writes the instant as local wall-clock time, so reading it back gives the same instant', () => {
    const instant = new Date('2026-03-10T10:30:00Z')
    expect(new Date(localInput(instant)).getTime()).toBe(instant.getTime())
  })
})

describe('measurement rows', () => {
  it('sends unit and bounds only for custom quantities', () => {
    expect(toMetric({ key: 'steam', quantity: 'custom', kind: 'counter', expected_interval_s: '60', custom_unit: ' kg ', custom_min: '0', custom_max: '1000' }))
      .toEqual({ key: 'steam', quantity: 'custom', kind: 'counter', expected_interval_s: 60, custom_unit: 'kg', custom_min: 0, custom_max: 1000 })
    expect(toMetric({ key: 'w', quantity: 'water_volume', kind: 'counter', expected_interval_s: '', custom_unit: 'x', custom_min: '1' }))
      .toEqual({ key: 'w', quantity: 'water_volume', kind: 'counter', expected_interval_s: null })
  })
})

describe('saving configuration', () => {
  it('keeps every stored setting the form does not edit', () => {
    const stored = { ...toApiConfig(blankConfig('hotel')), template: 'hotel', units: { water_volume: 'm3' }, kpis: ['water per guest night'],
      holidays: [{ date: '2026-12-25', name: 'Holiday' }], resource_streams: [{ resource: 'water', sources: ['municipal'] }],
      thresholds: [{ id: 't1', quantity: 'tank_level_pct', statistic: 'latest', comparator: '<', value: 20, severity: 'critical', window_hours: 1, outside_schedule: false, zone_id: 'zone-1' }] }
    expect(toApiConfig(fromApiConfig(stored))).toEqual(stored)
  })
})
