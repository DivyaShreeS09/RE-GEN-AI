import axios from 'axios'

// In local dev, Vite proxies /api -> http://localhost:8000
// In production (Vercel/Netlify), set VITE_API_URL to your backend URL
const BASE = (import.meta.env.VITE_API_URL || '/api').replace(/^﻿/, '').trim()

const api = axios.create({ baseURL: BASE, timeout: 90000 })

export const healthCheck = () => api.get('/health')
// Hosted staging runs no background worker ('manual'); a local or dedicated deployment monitors continuously.
let workers
export const workersMode = () => (workers ||= healthCheck().then(r => (r.data?.workers === 'manual' ? 'manual' : 'continuous')).catch(() => 'continuous'))
export const analyzeWaste = (waste_type, quantity_kg, details = {}) =>
  api.post('/analyze/waste', { waste_type, quantity_kg, ...details })

export const getWasteMaterials = () => api.get('/analyze/waste/materials')
export const analyzeWater = () => api.get('/analyze/water')
/** Public: whether new organizations can be registered now ('open', 'full' or 'closed'). Never throws. */
export const registrationState = () => api.get('/v1/registration').then(r => r.data?.registration || 'closed').catch(() => 'unavailable')
export const analyzeEnergy = () => api.get('/analyze/energy')
export const getDashboardSummary = () => api.get('/dashboard/summary')
export const getWarRoom = () => api.get('/agent-war-room')
export const generateActionPlan = (payload) =>
  api.post('/generate/action-plan', payload)

export const validateUpload = (formData) =>
  api.post('/upload/validate', formData, { headers: { 'Content-Type': 'multipart/form-data' } })

export const analyzeUpload = (formData) =>
  api.post('/analyze/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 180000,
  })

export const interpretDatasets = (payload) =>
  api.post('/interpret/datasets', payload)

export const BASE_URL = BASE

// The OIDC client is public. Facility access tokens live only in memory.
let accessToken = null
let refreshToken = null   // memory only, like the access token: reloading the page asks for a new emailed link
let expiresAt = 0
/** Window event raised when the server stops accepting a token this page was using. */
export const SESSION_ENDED = 'regen-session-ended'
api.interceptors.response.use(response => response, error => {
  if (error.response?.status === 401) {
    const hadToken = Boolean(accessToken)
    accessToken = null
    delete api.defaults.headers.common.Authorization
    if (hadToken) window.dispatchEvent(new Event(SESSION_ENDED))
  }
  return Promise.reject(error)
})
const clientId = import.meta.env.VITE_OIDC_CLIENT_ID
const redirectUri = () => location.origin + location.pathname
const base64url = bytes => btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '')

function issuerEndpoint(value) {
  if (!value || new URL(value).protocol !== 'https:') throw new Error('Facility sign-in requires a configured HTTPS identity provider.')
  return value
}

/** The synthetic identity exists only in a Vite development server on the loopback origin; production builds compile it out. */
export const localDemoAvailable = () => Boolean(import.meta.env.DEV && import.meta.env.VITE_LOCAL_IDENTITY === '1' &&
  ['http://localhost:15173', 'http://127.0.0.1:15173'].includes(location.origin))
// Supabase Auth (email sign-in link + PKCE) is an alternative public client. Only the project URL and its publishable key
// are configured here; neither is a secret, and no permission is ever decided in the browser.
const supabaseUrl = import.meta.env.VITE_SUPABASE_URL
const supabaseKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
const supabaseConfigured = () => Boolean(supabaseUrl?.startsWith('https://') && supabaseKey)
/** True when signing in sends an emailed link, so the page stays put instead of redirecting. */
export const emailSignIn = supabaseConfigured
export const identityConfigured = () => supabaseConfigured() || Boolean(clientId && import.meta.env.VITE_OIDC_AUTHORIZE_URL?.startsWith('https://') &&
  import.meta.env.VITE_OIDC_TOKEN_URL?.startsWith('https://'))

/** The sign-in dialog registers itself here; the email address is asked for in the page, never in the API layer. */
let emailDialog = null
export const registerEmailDialog = dialog => { emailDialog = dialog; return () => { if (emailDialog === dialog) emailDialog = null } }
const supabaseHeaders = { apikey: supabaseKey, 'Content-Type': 'application/json' }

async function sendSignInLink(create = false) {
  if (!emailDialog) throw new Error('Facility sign-in is unavailable on this page.')
  const email = await emailDialog.ask(create ? 'create' : 'signin')
  if (!email) throw new Error('Sign-in was cancelled.')
  const verifier = base64url(crypto.getRandomValues(new Uint8Array(48)))
  const challenge = base64url(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))))
  // The link is opened from a mailbox, often in a new tab, so the one-time verifier must survive the tab (as it does for supabase-js).
  localStorage.setItem('regen-pkce', JSON.stringify({ verifier, at: Date.now(), destination: sessionStorage.getItem('regen-signin-destination') }))
  const res = await fetch(`${supabaseUrl}/auth/v1/otp?redirect_to=${encodeURIComponent(redirectUri())}`, {
    method: 'POST', credentials: 'omit', headers: supabaseHeaders,
    body: JSON.stringify({ email, create_user: create, code_challenge: challenge, code_challenge_method: 's256' }) })
  // 4xx other than a rate limit is shown as the same neutral message, so the form does not reveal which addresses have access.
  if (res.status === 429) { localStorage.removeItem('regen-pkce'); emailDialog.close(); throw new Error('Too many sign-in emails were requested. Wait a few minutes and try again.') }
  if (res.status >= 500) { localStorage.removeItem('regen-pkce'); emailDialog.close(); throw new Error('The sign-in service is unavailable. Try again shortly.') }
  emailDialog.sent(email)
}

/** `create` asks for a link that can also register a new account (organization creation); sign-in alone never creates one. */
const sha256Challenge = async verifier => base64url(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))))

let methods
/** Which sign-in methods this Supabase project offers, from its public settings. Google is used whenever it is enabled; otherwise the emailed link. */
export const authMethods = () => {
  if (!supabaseConfigured()) return Promise.resolve({ google: false })
  return (methods ||= fetch(`${supabaseUrl}/auth/v1/settings`, { credentials: 'omit', headers: { apikey: supabaseKey } })
    .then(r => (r.ok ? r.json() : null)).then(d => ({ google: d?.external?.google === true }))
    .catch(() => { methods = undefined; return { google: false } }))
}

/** Authorization-code flow with PKCE through Supabase. Only the identity scopes are requested: nothing from Gmail, Drive, Calendar or Contacts. */
async function continueWithGoogle(intent) {
  const verifier = base64url(crypto.getRandomValues(new Uint8Array(48)))
  localStorage.setItem('regen-pkce', JSON.stringify({ verifier, at: Date.now(), intent, destination: sessionStorage.getItem('regen-signin-destination') }))
  const url = new URL(`${supabaseUrl}/auth/v1/authorize`)
  url.search = new URLSearchParams({ provider: 'google', redirect_to: redirectUri(), scopes: 'email profile', prompt: 'select_account',
    code_challenge: await sha256Challenge(verifier), code_challenge_method: 's256' })
  location.assign(url)
}

/** `method: 'email'` forces the emailed link (existing members only); otherwise Google when the project offers it. */
export async function signIn({ create = false, method } = {}) {
  if (accessToken && Date.now() < expiresAt) return true
  if (import.meta.env.DEV && localDemoAvailable()) {
    const {data} = await axios.post('/api/dev/session', {}, {headers: {'X-Regen-Local': '1'}})
    accessToken = data.access_token
    expiresAt = Date.now() + (data.expires_in - 10) * 1000
    api.defaults.headers.common.Authorization = 'Bearer ' + accessToken
    return true
  }
  if (supabaseConfigured()) {
    if (method !== 'email' && (await authMethods()).google) { await continueWithGoogle(create ? 'create' : 'signin'); return false }
    await sendSignInLink(create && method !== 'email'); return false
  }   // continues when the emailed link is opened
  const endpoint = issuerEndpoint(import.meta.env.VITE_OIDC_AUTHORIZE_URL)
  if (!clientId) throw new Error('Facility sign-in has not been configured.')
  const verifier = base64url(crypto.getRandomValues(new Uint8Array(48)))
  const state = crypto.randomUUID()
  const challenge = base64url(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))))
  sessionStorage.setItem('regen-pkce', JSON.stringify({ verifier, state, at: Date.now() }))
  const url = new URL(endpoint)
  url.search = new URLSearchParams({ client_id: clientId, redirect_uri: redirectUri(), response_type: 'code',
    scope: 'openid', state, code_challenge: challenge, code_challenge_method: 'S256' })
  location.assign(url)
  return false
}

let callback
export function finishSignIn() {
  const params = new URLSearchParams(location.search)
  const fragment = new URLSearchParams(location.hash.slice(1))
  const failedLink = fragment.has('error')   // Supabase reports an expired link, or a refused sign-up, in the fragment
  const problem = params.get('error_code') || fragment.get('error_code') || params.get('error') || fragment.get('error')
  if (!params.has('code') && !params.has('error') && !failedLink) return callback || Promise.resolve(false)
  const hosted = supabaseConfigured()
  const store = hosted ? localStorage : sessionStorage
  const saved = store.getItem('regen-pkce')
  store.removeItem('regen-pkce')
  history.replaceState(null, '', location.pathname)
  callback = (async () => {
    const pending = saved && JSON.parse(saved)
    // Email links stay valid for an hour; an authorization-code redirect must be completed within ten minutes.
    const maxAge = hosted ? 3600000 : 600000
    if (hosted && problem === 'signup_disabled') throw new Error('New accounts cannot be created right now. Try again later.')
    if (hosted && problem === 'access_denied') throw new Error('Sign-in was cancelled.')
    if (!params.has('code') || !pending || (!hosted && params.get('state') !== pending.state) || Date.now() - pending.at > maxAge)
      throw new Error('Facility sign-in expired or was declined.')
    if (hosted && pending.destination) sessionStorage.setItem('regen-signin-destination', pending.destination)
    if (hosted && pending.intent) sessionStorage.setItem('regen-signin-intent', pending.intent)
    const res = hosted
      ? await fetch(`${supabaseUrl}/auth/v1/token?grant_type=pkce`, { method: 'POST', credentials: 'omit', redirect: 'error', headers: supabaseHeaders,
        body: JSON.stringify({ auth_code: params.get('code'), code_verifier: pending.verifier }) })
      : await fetch(issuerEndpoint(import.meta.env.VITE_OIDC_TOKEN_URL), {
        method: 'POST', credentials: 'omit', redirect: 'error', body: new URLSearchParams({ client_id: clientId,
          grant_type: 'authorization_code', code: params.get('code'), redirect_uri: redirectUri(), code_verifier: pending.verifier }),
      })
    if (!res.ok) throw new Error('Facility sign-in failed.')
    const session = await res.json()
    if (typeof session.access_token !== 'string' || session.token_type?.toLowerCase() !== 'bearer') throw new Error('Invalid facility session.')
    expiresAt = Date.now() + 1000 * Math.max(0, Number(session.expires_in ?? 300) - 10)
    accessToken = session.access_token
    refreshToken = typeof session.refresh_token === 'string' ? session.refresh_token : null
    api.defaults.headers.common.Authorization = 'Bearer ' + accessToken
    return true
  })()
  return callback
}

/**
 * Ask the identity provider for a fresh access token. The server derives organization membership each time a token is issued, so this
 * is how a newly created organization reaches the session without another emailed link. False when there is nothing to refresh with.
 */
export async function refreshSession() {
  if (!refreshToken || !supabaseConfigured()) return false
  const res = await fetch(`${supabaseUrl}/auth/v1/token?grant_type=refresh_token`, { method: 'POST', credentials: 'omit', redirect: 'error',
    headers: supabaseHeaders, body: JSON.stringify({ refresh_token: refreshToken }) })
  if (!res.ok) return false
  const session = await res.json()
  if (typeof session.access_token !== 'string' || session.token_type?.toLowerCase() !== 'bearer') return false
  expiresAt = Date.now() + 1000 * Math.max(0, Number(session.expires_in ?? 300) - 10)
  accessToken = session.access_token
  refreshToken = typeof session.refresh_token === 'string' ? session.refresh_token : refreshToken
  api.defaults.headers.common.Authorization = 'Bearer ' + accessToken
  return true
}

/** Shared axios client for the facility operations API (same in-memory bearer token). */
export const http = api
export const isSignedIn = () => Boolean(accessToken) && Date.now() < expiresAt
/** Forget the in-memory token and selected facility; continue to the identity provider's logout page when one is configured. */
export function signOut() {
  // End the Supabase session server-side too, so the refresh token cannot be used again; the in-memory token is dropped regardless.
  if (accessToken && supabaseConfigured()) fetch(`${supabaseUrl}/auth/v1/logout?scope=local`, { method: 'POST', credentials: 'omit', keepalive: true,
    headers: { ...supabaseHeaders, Authorization: 'Bearer ' + accessToken } }).catch(() => {})
  accessToken = null
  refreshToken = null
  expiresAt = 0
  callback = undefined
  delete api.defaults.headers.common.Authorization
  for (const key of ['regen-pkce', 'regen-site', 'regen-signin-destination', 'regen-signin-intent']) sessionStorage.removeItem(key)
  localStorage.removeItem('regen-pkce')
  const logout = import.meta.env.VITE_OIDC_LOGOUT_URL
  if (logout) location.assign(issuerEndpoint(logout))
}
/** Display-only claims of the in-memory token. The server enforces every permission. */
export function sessionClaims() {
  if (!accessToken) return null
  try {
    const payload = JSON.parse(atob(accessToken.split('.')[1].replaceAll('-', '+').replaceAll('_', '/')))
    const meta = payload.app_metadata || {}
    // Name and email are shown only when the identity provider put them in the token; nothing is derived or invented.
    const text = v => (typeof v === 'string' && v.trim() ? v.trim() : null)
    // null means organization-wide access, which needs the explicit "*" claim; a missing claim grants no facility.
    return { tenant: meta.tenant_id, role: meta.regen_role, sites: meta.regen_sites === '*' ? null : Array.isArray(meta.regen_sites) ? meta.regen_sites : [],
      name: text(payload.name) || text(payload.preferred_username), email: text(payload.email) }
  } catch { return null }
}

const consentHeaders = enabled => enabled ? {headers: {'X-AI-Consent': 'yes'}} : {}

export const createMission = (body, cloudConsent = false) => api.post('/missions', body,
  consentHeaders(cloudConsent))
export const readMission = id => api.get('/missions/' + encodeURIComponent(id))
export const updateMission = (id, body, consent = false) => api.post('/missions/' + encodeURIComponent(id) + '/transitions', body, consentHeaders(consent))
async function downloadPdf(path, filename) {
  const response = await api.get(path, { responseType: 'blob' })
  const url = URL.createObjectURL(response.data)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export const listDevices = () => api.get('/devices')
export const meterReadings = id => api.get('/devices/' + encodeURIComponent(id) + '/observations')
export const demoWaste = (waste_type, quantity_kg) => api.post('/demo/waste', { waste_type, quantity_kg })
export const startAnalysisMission = body => api.post('/analysis-missions', body)
export const advanceAnalysisMission = (id, body, consent = false) => api.post('/analysis-missions/' + encodeURIComponent(id) + '/steps', body, consentHeaders(consent))
export const saveMaterialPhoto = file => {
  const form = new FormData()
  form.append('file', file)
  return api.post('/recovery/photos', form)
}

export const downloadAudit = id => downloadPdf('/report/' + id + '/audit-record.pdf', 'regen-audit-' + id + '.pdf')
export const downloadPassport = id => downloadPdf('/missions/' + id + '/passport.pdf', 'regen-material-passport.pdf')
export const openMaterialMissions = () => api.get('/missions')
export const groupMissions = ids => api.post('/recovery/collectives', { mission_ids: ids })
export const requestFacilityReview = mission_id => api.post('/recovery/relay', { mission_id, purpose: 'request_onboarding' })

export const clarifyMaterial = (id, body, consent = false) => api.post('/missions/' + encodeURIComponent(id) + '/clarifications', body, consentHeaders(consent))

export const readBusinessChannels = pin => api.get('/recovery/directory/' + encodeURIComponent(pin))

export const listRecoveryServices = () =>
  api.get('/recovery/services')

export const submitRecoveryService = body =>
  api.post('/recovery/services', body)

export const reviewRecoveryService = (id, body) =>
  api.post(
    '/recovery/services/' + encodeURIComponent(id) + '/review',
    body
  )

export const listRecoveryOpportunities = () => api.get('/recovery/opportunities')
export const executeAnalysisMission = id => api.post('/analysis-missions/' + encodeURIComponent(id) + '/queue')
export const readExecutionJob = id => api.get('/execution-jobs/' + encodeURIComponent(id))
export const runExecutionJob = id => api.post('/execution-jobs/' + encodeURIComponent(id) + '/run')

export const refreshRecoveryMission = (id, version) =>
  api.post('/missions/' + encodeURIComponent(id) + '/refresh', {
    version,
  })


export const analyzeInventory = (body, consent = false) =>
  api.post('/analyze/waste/inventory', body, {
    ...consentHeaders(consent),
    timeout: 300000
  })

export async function streamInventory(body, onSnapshot, signal) {
  let offset = 0
  let pending = ''
  function consume(text) {
    if (typeof text !== 'string') return
    pending += text.slice(offset)
    offset = text.length
    const lines = pending.split('\n')
    pending = lines.pop()
    for (const line of lines) if (line.trim()) onSnapshot(JSON.parse(line))
  }

  const response = await api.post('/analyze/waste/inventory', body, {
    headers: {Accept: 'application/x-ndjson'},
    responseType: 'text',
    timeout: 300000,
    signal,
    onDownloadProgress: progress => {
      const xhr = progress.event?.target
      if (xhr?.status === 200) consume(xhr.responseText)
    },
  })
  consume(response.data)
}
