import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import AlertsCenter from '../components/ops/AlertsCenter'
import AssetsDevices from '../components/ops/AssetsDevices'
import LiveDashboard from '../components/ops/LiveDashboard'
import Reports from '../components/ops/Reports'
import FacilityTwin from '../components/ops/FacilityTwin'
import WasteRecovery from '../components/ops/WasteRecovery'
import WorkOrders from '../components/ops/WorkOrders'
import { flatZones } from '../components/ops/helpers'

// Every response is empty but well formed: this file only proves that each page renders against the real components.
// Shape of GET /v1/sites/{id}/hierarchy: nested zones, each with its assets (with their devices) and its own devices.
const { hierarchy } = vi.hoisted(() => ({ hierarchy: {
  zones: [{ id: 'z1', name: 'Block A', kind: 'building', assets: [], devices: [], children: [
    { id: 'z2', name: 'Pump room', kind: 'plant', children: [], devices: [{ id: 'd2', name: 'Level sensor' }], assets: [{ id: 'a1', name: 'Transfer pump', asset_type: 'pump', devices: [{ id: 'd1', name: 'Pump meter' }] }] }] }],
  unzoned_assets: [], unzoned_devices: [{ id: 'd3', name: 'Spare gateway' }],
} }))

vi.mock('../api', () => {
  const section = { signals: [], summary: {}, status: 'no_data', limitations: [] }
  const body = url => {
    if (url.endsWith('/intelligence')) return { water: section, energy: section }
    if (url.endsWith('/hierarchy')) return hierarchy
    if (url.endsWith('/waste-recovery-view')) return { status: 'insufficient_data', needs: ['A recorded collection for this site.'] }
    if (url === '/v1/devices' || url.endsWith('/assets')) return []
    return { devices: [], alerts: [], work_orders: [], recoveries: [], assets: [], zones: [], jobs: [], outcomes: [], notifications: [], items: [], total: 0 }
  }
  return {
    http: { get: vi.fn(url => (url.endsWith('/report') ? new Promise(() => {}) : Promise.resolve({ data: body(url) }))), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() },
    signIn: vi.fn(), isSignedIn: () => true, sessionClaims: () => null, registrationState: () => Promise.resolve('open'), authMethods: () => Promise.resolve({ google: false }),
  }
})

const site = { id: 's1', name: 'Render check', data_origin: 'simulated', config: { timezone: 'Asia/Kolkata', currency: 'INR' }, config_version: 1 }

describe('operations pages render', () => {
  it.each([
    ['Live dashboard', LiveDashboard, 'No meters connected yet'],
    ['Digital Twin', FacilityTwin, 'Render check'],
    ['Alerts', AlertsCenter, 'Alerts'],
    ['Work orders', WorkOrders, 'work order'],
    ['Assets & devices', AssetsDevices, 'Devices and hardware provisioning'],
    ['Waste recovery', WasteRecovery, 'Waste stream'],
    ['Reports', Reports, 'Evidence-backed site report'],
  ])('%s', async (_, Page, expected) => {
    render(<Page site={site} role="admin" onOpenOrder={() => {}} onFocus={() => {}} />)
    expect((await screen.findAllByText(new RegExp(expected, 'i'))).length).toBeGreaterThan(0)
  })
})

describe('nested facility hierarchy', () => {
  it('lists every level of the hierarchy in the twin list view and offers subzones to pickers', async () => {
    render(<FacilityTwin site={site} role="viewer" />)
    fireEvent.click(await screen.findByRole('button', { name: 'List view' }))
    const list = within(screen.getByRole('group', { name: 'Site hierarchy' }))
    for (const name of ['Block A', 'Pump room', 'Transfer pump', 'Pump meter', 'Level sensor', 'Spare gateway']) {
      expect(list.getByText(new RegExp(name))).toBeInTheDocument()
    }
    expect(flatZones(hierarchy.zones).map(z => [z.name, z.depth])).toEqual([['Block A', 0], ['Pump room', 1]])
  })
})
