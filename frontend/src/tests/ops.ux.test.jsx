import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import OperationsWorkspace from '../components/ops/OperationsWorkspace'
import Onboarding from '../components/ops/Onboarding'
import { devicesFor, tabsFor } from '../components/ops/model'
import templates from '../../../backend/data/facility_templates.json'

const state = vi.hoisted(() => ({ workers: 'continuous', signed: true, claims: { tenant: 't-1', role: 'admin', sites: null, name: null, email: null } }))
vi.mock('../api', () => ({
  SESSION_ENDED: 'regen-session-ended', isSignedIn: () => state.signed, sessionClaims: () => state.claims, signIn: vi.fn(), signOut: vi.fn(),
  finishSignIn: () => Promise.resolve(false), registrationState: () => Promise.resolve('open'), authMethods: () => Promise.resolve({ google: false }), refreshSession: () => Promise.resolve(false), emailSignIn: () => false, workersMode: () => Promise.resolve(state.workers), localDemoAvailable: () => false, identityConfigured: () => false, http: {},
}))
const ops = vi.hoisted(() => ({
  listSites: vi.fn(), getSite: vi.fn(), listTemplates: vi.fn(), createSite: vi.fn(), createZone: vi.fn(), saveTemplate: vi.fn(), listNotifications: vi.fn(),
  markNotificationRead: vi.fn(), apiMessage: e => e.message,
}))
vi.mock('../opsApi', () => ops)

let zoneId
beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  state.signed = true
  state.workers = 'continuous'
  state.claims = { tenant: 't-1', role: 'admin', sites: null, name: null, email: null }
  zoneId = 0
  ops.listSites.mockResolvedValue([])
  ops.listTemplates.mockResolvedValue({ templates: templates.templates.map(t => ({ ...t, origin: 'builtin' })) })
  ops.createSite.mockResolvedValue({ id: 's1', name: 'Test hotel' })
  ops.createZone.mockImplementation(async () => ({ id: `z${++zoneId}` }))
})

const click = name => fireEvent.click(screen.getByRole('button', { name }))
const type = (label, value) => fireEvent.change(screen.getByLabelText(label, { exact: false }), { target: { value } })

describe('workspace entry', () => {
  it('welcomes an administrator with no facility instead of showing an empty list', async () => {
    render(<OperationsWorkspace />)
    expect(await screen.findByRole('heading', { name: 'Set up your first facility' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create facility' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create a rehearsal facility' })).toBeInTheDocument()
    expect(screen.queryByRole('combobox')).toBeNull()
  })

  it('offers no creation to a viewer, and shows no invented identity', async () => {
    state.claims = { tenant: 't-1', role: 'viewer', sites: null, name: null, email: null }
    render(<OperationsWorkspace />)
    expect(await screen.findByRole('heading', { name: 'No facility assigned to you yet' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Create/ })).toBeNull()
    expect(screen.getByRole('button', { name: 'Account: Signed in, Viewer' })).toBeInTheDocument()
    expect(screen.queryByText(/t-1/)).toBeNull()
    click('Account: Signed in, Viewer')
    expect(screen.getByText('Organization ID: t-1')).toBeInTheDocument()
  })

  it('returns to the sign-in screen when the session ends', async () => {
    render(<OperationsWorkspace />)
    await screen.findByRole('heading', { name: 'Set up your first facility' })
    state.signed = false
    act(() => { window.dispatchEvent(new Event('regen-session-ended')) })
    expect(screen.getByText('Your session has expired. Sign in again to continue.')).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Sign in to an existing organization' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Create an organization' })).toBeDisabled()
    expect(screen.getByText(/Sign-in is not set up/)).toBeInTheDocument()
    expect(screen.queryByText(/Local development only/)).toBeNull()
  })

  it('says plainly that a hosted staging deployment has no background worker, and only then', async () => {
    state.workers = 'manual'
    const { unmount } = render(<OperationsWorkspace />)
    expect(await screen.findByText(/there is no background worker here/)).toBeInTheDocument()
    expect(screen.getByText(/does not watch your facility continuously/)).toBeInTheDocument()
    unmount()
    state.workers = 'continuous'
    render(<OperationsWorkspace />)
    await screen.findByRole('heading', { name: 'Set up your first facility' })
    expect(screen.queryByText(/no background worker/)).toBeNull()
  })

  it('shows the sections that apply to a facility', () => {
    const keys = config => tabsFor(config).map(t => t[0])
    expect(keys({ modules: ['water'], resource_streams: [] })).toEqual(['overview', 'assets', 'live', 'water', 'warroom', 'lossmap', 'topology', 'alerts', 'actions', 'orders', 'projections', 'settings'])
    expect(keys({ modules: ['regen_score', 'benchmarking'] })).toEqual(['overview', 'assets', 'live', 'topology', 'alerts', 'orders', 'score', 'benchmark', 'settings'])
    expect(keys({ modules: ['energy', 'reporting', 'waste_to_wealth'] })).toContain('waste')
    expect(keys({ modules: [], resource_streams: [{ resource: 'waste' }] })).toContain('waste')
  })

  it('splits meters by resource', () => {
    const devices = [{ id: 'd1', metrics: [{ key: 'w', quantity: 'water_volume' }, { key: 'k', quantity: 'electricity_energy' }] }, { id: 'd2', metrics: [{ key: 't', quantity: 'temperature' }] }]
    expect(devicesFor(devices, 'water')).toEqual([{ id: 'd1', metrics: [{ key: 'w', quantity: 'water_volume' }] }])
    expect(devicesFor(devices, 'energy')[0].metrics.map(m => m.key)).toEqual(['k'])
  })
})

async function reachStructure(card = /^Hotel/) {
  fireEvent.click(await screen.findByRole('radio', { name: card }))
  click('Continue')
  type('Facility name', 'Test hotel')
  click('Continue')
}

describe('guided onboarding', () => {
  it('creates the edited hierarchy with the right parents', async () => {
    const created = vi.fn()
    render(<Onboarding onCreated={created} />)
    await reachStructure(/^Custom facility/)
    click('Add building')
    expect(screen.getByRole('button', { name: 'Continue' })).toBeDisabled()
    type('Name of building 1', 'Block A')
    click('Add inside Block A')
    type('Name of floor 1.1', 'Ground')
    click('Add inside Ground')
    type('Name of room 1.1.1', 'Pump room')
    click('Add area')
    type('Name of area 2', 'Temporary')
    click('Remove Temporary')
    click('Add area')
    type('Name of area 2', 'Yard')
    fireEvent.change(screen.getByLabelText('Type of Yard'), { target: { value: '__other__' } })
    type('Custom type of Yard', 'loading bay')
    click('Continue')
    click('Continue')
    click('Create facility')
    await waitFor(() => expect(created).toHaveBeenCalled())
    expect(ops.createZone.mock.calls.map(c => c[1])).toEqual([
      { name: 'Block A', kind: 'building', parent_id: null }, { name: 'Ground', kind: 'floor', parent_id: 'z1' },
      { name: 'Pump room', kind: 'room', parent_id: 'z2' }, { name: 'Yard', kind: 'loading bay', parent_id: null }])
    const body = ops.createSite.mock.calls[0][0]
    expect(body).toMatchObject({ name: 'Test hotel', template: 'custom', data_origin: 'real' })
    expect(body.config).toMatchObject({ facility_type: 'custom', tariffs: [], thresholds: [], schedules: [], policies: { allow_cloud_ai: false } })
    expect(body.config).not.toHaveProperty('operating_context')
  })

  it('discloses suggested hours and does not apply them when declined', async () => {
    render(<Onboarding onCreated={vi.fn()} rehearsal />)
    await reachStructure()
    click('Continue')
    click('Continue')
    expect(screen.getByText('Standard operating hours: Every day, 00:00–23:59')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('checkbox', { name: /Use these hours/ }))
    click('Create facility')
    await waitFor(() => expect(ops.createSite).toHaveBeenCalled())
    const body = ops.createSite.mock.calls[0][0]
    expect(body).not.toHaveProperty('template')       // otherwise the server would fill the hours back in
    expect(body.data_origin).toBe('simulated')
    expect(body.config).toMatchObject({ template: 'hotel', schedules: [] })
    expect(body.config.resource_streams.map(s => s.resource)).toContain('water')
  })

  it('requires a source for a size figure and a PIN for waste recovery', async () => {
    render(<Onboarding onCreated={vi.fn()} />)
    fireEvent.click(await screen.findByRole('radio', { name: /^Apartment/ }))
    click('Continue')
    type('Facility name', 'Test flats')
    type('Number', '120')
    expect(screen.getByRole('button', { name: 'Continue' })).toBeDisabled()
    type('Where this number comes from', 'society register')
    click('Continue')
    click('Continue')
    const modules = screen.getByRole('group', { name: 'Monitoring modules' })
    fireEvent.click(within(modules).getByRole('checkbox', { name: /Waste-to-Wealth/ }))
    expect(screen.getByRole('button', { name: 'Continue' })).toBeDisabled()
    type('PIN code for waste recovery', '600001')
    click('Continue')
    click('Create facility')
    await waitFor(() => expect(ops.createSite).toHaveBeenCalled())
    expect(ops.createSite.mock.calls[0][0].config).toMatchObject({ pin: '600001', operating_context: { denominator: 'flats', value: 120, source: 'society register' } })
  })

  it('does not create the facility twice when a zone fails', async () => {
    ops.createZone.mockRejectedValue(new Error('Request failed.'))
    const created = vi.fn()
    render(<Onboarding onCreated={created} />)
    await reachStructure()
    click('Continue')
    click('Continue')
    click('Create facility')
    expect(await screen.findByText(/The facility was created, but not all zones could be added/)).toBeInTheDocument()
    click('Open facility')
    expect(created).toHaveBeenCalledWith({ id: 's1', name: 'Test hotel' })
    expect(ops.createSite).toHaveBeenCalledTimes(1)
  })
})
