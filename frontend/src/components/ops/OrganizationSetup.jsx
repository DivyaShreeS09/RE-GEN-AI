import { useEffect, useRef, useState } from 'react'
import { refreshSession, sessionClaims } from '../../api'
import { createOrganization, getOnboarding } from '../../opsApi'
import { Notice } from './ui'

const detailOf = e => {
  const detail = e?.response?.data?.detail
  if (detail && typeof detail === 'object' && detail.message) return detail.message
  if (Array.isArray(detail)) return 'Use 2 to 80 letters, digits, spaces and . , & \' ( ) / -'
  return typeof detail === 'string' ? detail : 'Something went wrong. Try again.'
}

/**
 * Shown to a verified person whose token has no organization yet. They name their organization; the server creates it, makes them its
 * administrator and the next token it issues carries that membership. Nothing here decides a permission: the browser only asks.
 */
export default function OrganizationSetup({ account, onReady, onSignOut }) {
  const [state, setState] = useState({ status: 'loading' })   // loading | form | closed | finishing | stuck | error
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const input = useRef(null)
  const email = sessionClaims()?.email
  const returning = sessionStorage.getItem('regen-signin-intent') === 'signin'   // chose Sign in, but this account has no organization yet

  async function finish() {
    setState({ status: 'finishing' })
    let ready = false
    try { ready = (await refreshSession()) && Boolean(sessionClaims()?.tenant) } catch { ready = false }
    if (ready) onReady()
    else setState({ status: 'stuck' })
  }

  useEffect(() => {
    let live = true
    getOnboarding().then(data => {
      if (!live) return
      if (data.organization) finish()                       // created earlier (an interrupted sign-in): only the session needs refreshing
      else if (data.registration === 'open') setState({ status: 'form' })
      else setState({ status: 'closed', registration: data.registration })
    }).catch(e => { if (live) { setError(e?.response?.status === 403 ? 'Your email address has not been verified yet. Open the link in your email first.' : detailOf(e)); setState({ status: 'error' }) } })
    return () => { live = false }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (state.status === 'form') input.current?.focus() }, [state.status])

  async function submit(e) {
    e.preventDefault()
    if (busy || name.trim().length < 2) return
    setBusy(true); setError(null)
    try { await createOrganization(name.trim()); await finish() }
    catch (err) {
      if (err?.response?.status === 409) await finish()      // the account already owns one: use it
      else if (err?.response?.status === 503) { setState({ status: 'closed', registration: err.response.data?.detail?.registration }); setError(detailOf(err)) }
      else setError(detailOf(err))
    }
    setBusy(false)
  }

  const body = {
    loading: <p role="status" className="text-sm text-slate-400">Checking your account…</p>,
    finishing: <p role="status" className="text-sm text-slate-300">Setting up your organization…</p>,
    stuck: (
      <div className="space-y-3">
        <Notice kind="error">Your organization was created, but this sign-in does not include it yet. Sign out and sign in again to continue.</Notice>
        <button type="button" className="ops-btn ops-btn-primary w-full justify-center" onClick={onSignOut}>Sign out</button>
      </div>),
    closed: <Notice>{error || (state.registration === 'full'
      ? 'Registration capacity has been reached, so new organizations cannot be created right now.'
      : 'Creating new organizations is currently closed.')}</Notice>,
    error: <Notice kind="error">{error}</Notice>,
    form: (
      <form onSubmit={submit} className="space-y-3 text-left">
        <label className="block text-xs text-slate-400">Organization name
          <input ref={input} className="ops-input block mt-1 w-full" required minLength={2} maxLength={80} autoComplete="organization" value={name}
            onChange={e => setName(e.target.value)} placeholder="For example: Greenfield Residency" />
        </label>
        {error && <Notice kind="error">{error}</Notice>}
        <button type="submit" className="ops-btn ops-btn-primary w-full justify-center" disabled={busy || name.trim().length < 2}>{busy ? 'Creating…' : 'Create organization'}</button>
        <p className="text-xs text-slate-400">You become the administrator of this organization. Next you set up your first facility. Each email address can create one organization.</p>
      </form>),
  }[state.status]

  return (
    <div className="space-y-4">
      <div className="flex justify-end">{account}</div>
      <section aria-labelledby="org-setup-title" className="glass-card mx-auto max-w-md p-6 sm:p-8 text-center space-y-4">
        <div>
          <h2 id="org-setup-title" className="text-xl font-bold text-white">Create your organization</h2>
          <p className="text-sm text-slate-400 mt-2">{email ? <>Your email <span className="break-all font-semibold text-slate-200">{email}</span> is verified.</> : 'Your email is verified.'} Name your organization to continue.</p>
          {returning && <p className="text-xs text-amber-300 mt-2">This account is not part of an organization yet, so you can create one now.</p>}
        </div>
        {body}
      </section>
    </div>
  )
}
