import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const URL_ = 'https://project-ref.supabase.co'
const jwt = claims => 'h.' + btoa(JSON.stringify(claims)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '') + '.s'

async function load() {
  vi.resetModules()
  vi.stubEnv('VITE_SUPABASE_URL', URL_)
  vi.stubEnv('VITE_SUPABASE_PUBLISHABLE_KEY', 'sb_publishable_test')
  return import('../api')
}

function dialog(answer) {
  return { ask: vi.fn(async () => answer), sent: vi.fn(), close: vi.fn() }
}

describe('Supabase email sign-in link (PKCE)', () => {
  beforeEach(() => { localStorage.clear(); sessionStorage.clear(); history.replaceState(null, '', '/') })
  afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals() })

  it('requests a one-time link for existing members only and keeps the verifier for the new tab', async () => {
    const calls = []
    vi.stubGlobal('fetch', vi.fn(async (url, init) => { calls.push([String(url), init]); return new Response('{}', { status: 200 }) }))
    const api = await load()
    const ui = dialog('member@example.org')
    api.registerEmailDialog(ui)
    expect(api.identityConfigured()).toBe(true)
    expect(await api.signIn({ method: 'email' })).toBe(false)
    const [url, init] = calls[0]
    const body = JSON.parse(init.body)
    expect(url).toContain(URL_ + '/auth/v1/otp?redirect_to=' + encodeURIComponent(location.origin + location.pathname))
    expect(init.credentials).toBe('omit')
    expect(init.headers.apikey).toBe('sb_publishable_test')
    expect(body).toMatchObject({ email: 'member@example.org', create_user: false, code_challenge_method: 's256' })
    expect(body.code_challenge).toMatch(/^[A-Za-z0-9_-]{43}$/)
    expect(JSON.parse(localStorage.getItem('regen-pkce')).verifier).toMatch(/^[A-Za-z0-9_-]{64}$/)
    expect(ui.sent).toHaveBeenCalledWith('member@example.org')
  })

  it('does nothing when the dialog is cancelled, and reports rate limits and outages plainly', async () => {
    const fetchMock = vi.fn(async () => new Response('{}', { status: 429 }))
    vi.stubGlobal('fetch', fetchMock)
    let api = await load()
    api.registerEmailDialog(dialog(null))
    await expect(api.signIn({ method: 'email' })).rejects.toThrow(/cancelled/)
    expect(fetchMock).not.toHaveBeenCalled()
    api = await load()
    const ui = dialog('member@example.org')
    api.registerEmailDialog(ui)
    await expect(api.signIn({ method: 'email' })).rejects.toThrow(/Too many/)
    expect(ui.close).toHaveBeenCalled()
    expect(localStorage.getItem('regen-pkce')).toBeNull()
  })

  it('exchanges the returned code with the stored verifier and keeps the token in memory only', async () => {
    const token = jwt({ sub: 'u', app_metadata: { tenant_id: 't1', regen_role: 'admin', regen_sites: '*' }, email: 'member@example.org' })
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ access_token: token, token_type: 'bearer', expires_in: 3600 }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const api = await load()
    localStorage.setItem('regen-pkce', JSON.stringify({ verifier: 'v'.repeat(64), at: Date.now(), destination: 'operations' }))
    history.replaceState(null, '', '/?code=abc123')
    expect(await api.finishSignIn()).toBe(true)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(URL_ + '/auth/v1/token?grant_type=pkce')
    expect(JSON.parse(init.body)).toEqual({ auth_code: 'abc123', code_verifier: 'v'.repeat(64) })
    expect(api.isSignedIn()).toBe(true)
    expect(api.sessionClaims()).toMatchObject({ tenant: 't1', role: 'admin', sites: null, email: 'member@example.org' })
    expect(localStorage.getItem('regen-pkce')).toBeNull()
    expect(sessionStorage.getItem('regen-signin-destination')).toBe('operations')
    expect(location.search).toBe('')
    expect(JSON.stringify({ ...localStorage })).not.toContain(token)
  })

  it('refuses a code without a verifier, an old verifier and an expired link', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    let api = await load()
    history.replaceState(null, '', '/?code=abc')
    await expect(api.finishSignIn()).rejects.toThrow(/expired or was declined/)
    api = await load()
    localStorage.setItem('regen-pkce', JSON.stringify({ verifier: 'v', at: Date.now() - 2 * 3600000 }))
    history.replaceState(null, '', '/?code=abc')
    await expect(api.finishSignIn()).rejects.toThrow(/expired or was declined/)
    api = await load()
    history.replaceState(null, '', '/#error=access_denied&error_code=otp_expired')
    await expect(api.finishSignIn()).rejects.toThrow(/expired or was declined/)
    expect(fetchMock).not.toHaveBeenCalled()
    expect(location.hash).toBe('')
  })

  it('revokes the session at Supabase when signing out', async () => {
    const token = jwt({ app_metadata: {} })
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ access_token: token, token_type: 'bearer', expires_in: 3600 }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const api = await load()
    localStorage.setItem('regen-pkce', JSON.stringify({ verifier: 'v'.repeat(64), at: Date.now() }))
    history.replaceState(null, '', '/?code=zzz')
    await api.finishSignIn()
    api.signOut()
    const [url, init] = fetchMock.mock.calls.at(-1)
    expect(url).toBe(URL_ + '/auth/v1/logout?scope=local')
    expect(init.headers.Authorization).toBe('Bearer ' + token)
    expect(api.isSignedIn()).toBe(false)
  })

  it('detects Google from the project settings and falls back to the emailed link when it is off or unreachable', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ external: { google: true, email: true } }), { status: 200 })))
    expect(await (await load()).authMethods()).toEqual({ google: true })
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ external: { google: false } }), { status: 200 })))
    expect(await (await load()).authMethods()).toEqual({ google: false })
    vi.stubGlobal('fetch', vi.fn(async () => { throw new Error('offline') }))
    expect(await (await load()).authMethods()).toEqual({ google: false })
  })

  it('continues with Google through PKCE, requesting only identity scopes and sending no email', async () => {
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign, origin: 'https://site.example', pathname: '/', search: '', hash: '' })
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ external: { google: true } }), { status: 200 })))
    const api = await load()
    sessionStorage.setItem('regen-signin-destination', 'operations')
    expect(await api.signIn({ create: true })).toBe(false)
    const url = new URL(assign.mock.calls[0][0])
    expect(url.origin + url.pathname).toBe(URL_ + '/auth/v1/authorize')
    const q = Object.fromEntries(url.searchParams)
    expect(q).toMatchObject({ provider: 'google', redirect_to: 'https://site.example/', scopes: 'email profile', code_challenge_method: 's256' })
    expect(q.code_challenge).toMatch(/^[A-Za-z0-9_-]{43}$/)
    expect(q.scopes).not.toMatch(/gmail|drive|calendar|contacts/i)
    const saved = JSON.parse(localStorage.getItem('regen-pkce'))
    expect(saved).toMatchObject({ intent: 'create', destination: 'operations' })
    expect(saved.verifier).toMatch(/^[A-Za-z0-9_-]{64}$/)
    vi.unstubAllGlobals()
  })

  it('returning from Google exchanges the code and remembers the chosen intent; a refused sign-up is explained', async () => {
    const token = jwt({ sub: 'u', email: 'new.owner@example.org', app_metadata: { regen_email_verified: true } })
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ access_token: token, refresh_token: 'r', token_type: 'bearer', expires_in: 3600 }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    let api = await load()
    localStorage.setItem('regen-pkce', JSON.stringify({ verifier: 'v'.repeat(64), at: Date.now(), intent: 'signin' }))
    history.replaceState(null, '', '/?code=abc')
    expect(await api.finishSignIn()).toBe(true)
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ auth_code: 'abc', code_verifier: 'v'.repeat(64) })
    expect(sessionStorage.getItem('regen-signin-intent')).toBe('signin')
    api = await load()
    history.replaceState(null, '', '/#error=server_error&error_code=signup_disabled&error_description=Signups+not+allowed')
    await expect(api.finishSignIn()).rejects.toThrow(/cannot be created right now/)
    api = await load()
    history.replaceState(null, '', '/?error=access_denied')
    await expect(api.finishSignIn()).rejects.toThrow(/cancelled/)
  })

  it('asks for a registering link only when creating an organization; plain sign-in never registers', async () => {
    const calls = []
    vi.stubGlobal('fetch', vi.fn(async (url, init) => { if (String(url).endsWith('/settings')) return new Response('{}', { status: 200 }); calls.push(JSON.parse(init.body)); return new Response('{}', { status: 200 }) }))
    const api = await load()
    api.registerEmailDialog({ ask: vi.fn(async mode => { calls.push({ mode }); return 'new.owner@example.org' }), sent: vi.fn(), close: vi.fn() })
    await api.signIn({ create: true })
    await api.signIn()
    expect(calls.filter(c => c.email).map(c => c.create_user)).toEqual([true, false])
    expect(calls.filter(c => c.mode).map(c => c.mode)).toEqual(['create', 'signin'])
  })

  it('refreshes the session in memory so a new organization reaches the token without another email', async () => {
    const before = jwt({ sub: 'u', email: 'new.owner@example.org', app_metadata: { regen_email_verified: true } })
    const after = jwt({ sub: 'u', email: 'new.owner@example.org', app_metadata: { regen_email_verified: true, tenant_id: 'org-1', regen_role: 'admin', regen_sites: '*' } })
    const answers = [{ access_token: before, refresh_token: 'r1', token_type: 'bearer', expires_in: 3600 }, { access_token: after, refresh_token: 'r2', token_type: 'bearer', expires_in: 3600 }]
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(answers.shift()), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const api = await load()
    localStorage.setItem('regen-pkce', JSON.stringify({ verifier: 'v'.repeat(64), at: Date.now() }))
    history.replaceState(null, '', '/?code=abc')
    await api.finishSignIn()
    expect(api.sessionClaims().tenant).toBeUndefined()
    expect(await api.refreshSession()).toBe(true)
    const [url, init] = fetchMock.mock.calls.at(-1)
    expect(url).toBe(URL_ + '/auth/v1/token?grant_type=refresh_token')
    expect(JSON.parse(init.body)).toEqual({ refresh_token: 'r1' })
    expect(api.sessionClaims()).toMatchObject({ tenant: 'org-1', role: 'admin', sites: null })
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain('r1')       // the refresh token is never persisted
  })

  it('has nothing to refresh without a session, and reports a rejected refresh as false', async () => {
    const fetchMock = vi.fn(async () => new Response('{}', { status: 400 }))
    vi.stubGlobal('fetch', fetchMock)
    const api = await load()
    expect(await api.refreshSession()).toBe(false)
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
