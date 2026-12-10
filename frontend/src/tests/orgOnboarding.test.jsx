import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import OperationsWorkspace from '../components/ops/OperationsWorkspace'

const state = vi.hoisted(() => ({ signed: false, claims: null, registration: 'open', configured: true, google: false }))
const api = vi.hoisted(() => ({ signIn: vi.fn(), signOut: vi.fn(), refreshSession: vi.fn() }))
vi.mock('../api', () => ({
  SESSION_ENDED: 'regen-session-ended', isSignedIn: () => state.signed, sessionClaims: () => (state.signed ? state.claims : null), signIn: api.signIn, signOut: api.signOut,
  refreshSession: api.refreshSession, finishSignIn: () => Promise.resolve(false), registrationState: () => Promise.resolve(state.registration), authMethods: () => Promise.resolve({ google: state.google }), emailSignIn: () => true,
  workersMode: () => Promise.resolve('continuous'), localDemoAvailable: () => false, identityConfigured: () => state.configured, http: {},
}))
const ops = vi.hoisted(() => ({
  listSites: vi.fn(), getSite: vi.fn(), listTemplates: vi.fn(), createSite: vi.fn(), createZone: vi.fn(), saveTemplate: vi.fn(), listNotifications: vi.fn(),
  markNotificationRead: vi.fn(), getOnboarding: vi.fn(), createOrganization: vi.fn(), apiMessage: e => e.message,
}))
vi.mock('../opsApi', () => ops)

const verified = { role: undefined, tenant: undefined, sites: [], name: null, email: 'new.owner@example.org' }
const owner = { tenant: 'org-1', role: 'admin', sites: null, name: null, email: 'new.owner@example.org' }
const click = name => fireEvent.click(screen.getByRole('button', { name }))
const failure = (status, detail) => Object.assign(new Error('failed'), { response: { status, data: { detail } } })

beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  Object.assign(state, { signed: false, claims: null, registration: 'open', configured: true, google: false })
  sessionStorage.clear()
  ops.listSites.mockResolvedValue([])
  ops.getOnboarding.mockResolvedValue({ registration: 'open', organization: null })
  api.signIn.mockResolvedValue(false)
})

describe('Facility Operations gate', () => {
  it('offers to create an organization or sign in to an existing one, and asks for no email until one is chosen', async () => {
    render(<OperationsWorkspace />)
    const create = await screen.findByRole('button', { name: 'Create an organization' })
    await waitFor(() => expect(create).toBeEnabled())
    expect(screen.getByRole('button', { name: 'Sign in to an existing organization' })).toBeEnabled()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.queryByLabelText(/email/i)).toBeNull()
    expect(api.signIn).not.toHaveBeenCalled()
  })

  it('asks for a registering link only when creating, and a sign-in-only link for returning owners', async () => {
    render(<OperationsWorkspace />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Create an organization' })).toBeEnabled())
    click('Sign in to an existing organization')
    await waitFor(() => expect(api.signIn).toHaveBeenLastCalledWith({ create: false, method: undefined }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Create an organization' })).toBeEnabled())
    click('Create an organization')
    await waitFor(() => expect(api.signIn).toHaveBeenLastCalledWith({ create: true, method: undefined }))
  })

  it('with Google enabled: both options continue with Google, ask only for name and email, and keep an emailed link for existing members', async () => {
    state.google = true
    render(<OperationsWorkspace />)
    expect(await screen.findByText(/Both options continue with Google/)).toBeInTheDocument()
    expect(screen.getByText(/only for your name and email address/)).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Create an organization' })).toBeEnabled())
    click('Create an organization')
    await waitFor(() => expect(api.signIn).toHaveBeenLastCalledWith({ create: true, method: undefined }))
    click('Use an emailed sign-in link instead (existing members only)')
    await waitFor(() => expect(api.signIn).toHaveBeenLastCalledWith({ create: false, method: 'email' }))
  })

  it('without Google the emailed-link wording is used and no Google text appears', async () => {
    render(<OperationsWorkspace />)
    await screen.findByRole('button', { name: 'Create an organization' })
    expect(screen.queryByText(/continue with Google/)).toBeNull()
    expect(screen.getByText(/one-time link to verify your address/)).toBeInTheDocument()
  })

  it.each([['full', /capacity has been reached/], ['closed', /currently closed/]])('disables creation, and says why, when registration is %s', async (value, message) => {
    state.registration = value
    render(<OperationsWorkspace />)
    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create an organization' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Sign in to an existing organization' })).toBeEnabled()
  })
})

describe('organization onboarding after a verified sign-in', () => {
  beforeEach(() => { state.signed = true; state.claims = verified })

  it('calls no facility route, creates the organization, refreshes the session and moves on to facility setup', async () => {
    ops.createOrganization.mockImplementation(async () => ({ id: 'org-1', name: 'Greenfield', role: 'admin' }))
    api.refreshSession.mockImplementation(async () => { state.claims = owner; return true })
    render(<OperationsWorkspace />)
    expect(await screen.findByRole('heading', { name: 'Create your organization' }, { timeout: 5000 })).toBeInTheDocument()
    expect(screen.getAllByText('new.owner@example.org').length).toBeGreaterThan(0)
    expect(ops.listSites).not.toHaveBeenCalled()                         // a token without an organization must never hit private routes
    fireEvent.change(await screen.findByLabelText('Organization name', { exact: false }), { target: { value: 'Greenfield' } })
    click('Create organization')
    expect(await screen.findByRole('heading', { name: 'Set up your first facility' }, { timeout: 5000 })).toBeInTheDocument()
    expect(ops.createOrganization).toHaveBeenCalledWith('Greenfield')
    expect(api.refreshSession).toHaveBeenCalledTimes(1)
  })

  it('does not submit a name that is too short', async () => {
    render(<OperationsWorkspace />)
    await screen.findByRole('heading', { name: 'Create your organization' }, { timeout: 5000 })
    fireEvent.change(await screen.findByLabelText('Organization name', { exact: false }), { target: { value: 'A' } })
    expect(screen.getByRole('button', { name: 'Create organization' })).toBeDisabled()
    expect(ops.createOrganization).not.toHaveBeenCalled()
  })

  it('recovers an interrupted onboarding: the organization exists, so only the session is refreshed', async () => {
    ops.getOnboarding.mockResolvedValue({ registration: 'open', organization: { id: 'org-1', name: 'Greenfield', role: 'admin' } })
    api.refreshSession.mockImplementation(async () => { state.claims = owner; return true })
    render(<OperationsWorkspace />)
    expect(await screen.findByRole('heading', { name: 'Set up your first facility' }, { timeout: 5000 })).toBeInTheDocument()
    expect(ops.createOrganization).not.toHaveBeenCalled()
  })

  it('treats a duplicate (409) as success for the account that already owns one', async () => {
    ops.createOrganization.mockRejectedValue(failure(409, { message: 'This account already has an organization.', organization: { id: 'org-1' } }))
    api.refreshSession.mockImplementation(async () => { state.claims = owner; return true })
    render(<OperationsWorkspace />)
    await screen.findByRole('heading', { name: 'Create your organization' }, { timeout: 5000 })
    fireEvent.change(await screen.findByLabelText('Organization name', { exact: false }), { target: { value: 'Greenfield' } })
    click('Create organization')
    expect(await screen.findByRole('heading', { name: 'Set up your first facility' }, { timeout: 5000 })).toBeInTheDocument()
  })

  it('shows the capacity message from the server when registration filled up meanwhile', async () => {
    ops.createOrganization.mockRejectedValue(failure(503, { message: 'Registration capacity has been reached. New organizations cannot be created right now.', registration: 'full' }))
    render(<OperationsWorkspace />)
    await screen.findByRole('heading', { name: 'Create your organization' }, { timeout: 5000 })
    fireEvent.change(await screen.findByLabelText('Organization name', { exact: false }), { target: { value: 'Greenfield' } })
    click('Create organization')
    expect(await screen.findByText(/capacity has been reached/, {}, { timeout: 5000 })).toBeInTheDocument()
    expect(ops.listSites).not.toHaveBeenCalled()
  })

  it('tells the person to sign in again when the refreshed token still has no organization, and offers sign-out', async () => {
    ops.createOrganization.mockResolvedValue({ id: 'org-1', name: 'Greenfield', role: 'admin' })
    api.refreshSession.mockResolvedValue(false)
    render(<OperationsWorkspace />)
    await screen.findByRole('heading', { name: 'Create your organization' }, { timeout: 5000 })
    fireEvent.change(await screen.findByLabelText('Organization name', { exact: false }), { target: { value: 'Greenfield' } })
    click('Create organization')
    expect(await screen.findByText(/does not include it yet/, {}, { timeout: 5000 })).toBeInTheDocument()
    act(() => { click('Sign out') })
    expect(api.signOut).toHaveBeenCalled()
  })

  it('tells a returning visitor with no organization that they can create one', async () => {
    sessionStorage.setItem('regen-signin-intent', 'signin')
    render(<OperationsWorkspace />)
    expect(await screen.findByText(/not part of an organization yet/, {}, { timeout: 5000 })).toBeInTheDocument()
  })

  it('explains an unverified email', async () => {
    ops.getOnboarding.mockRejectedValue(failure(403, 'A verified email address is required.'))
    render(<OperationsWorkspace />)
    expect(await screen.findByText(/has not been verified/, {}, { timeout: 5000 })).toBeInTheDocument()
  })
})
