import { useEffect, useRef, useState } from 'react'
import { LogOut, UserRound } from 'lucide-react'
import { identityConfigured, localDemoAvailable } from '../../api'
import { Notice } from './ui'
import { ROLE_LABELS } from './labels'

/** Branded entry to the authenticated workspace. All authentication happens at the identity provider (or, in development, the local demo API). */
export function SignInScreen({ busy, error, notice, onSignIn, onCreate, onEmail, registration, google }) {
  const demo = import.meta.env.DEV && localDemoAvailable()   // compiled out of production builds
  const configured = identityConfigured()
  return (
    <section aria-labelledby="signin-title" className="glass-card mx-auto max-w-md p-6 sm:p-8 text-center space-y-4">
      <img src="/logo.jpeg" alt="" className="mx-auto" style={{ width: 56, height: 56, borderRadius: 12, objectFit: 'cover', boxShadow: '0 0 24px rgba(0,255,136,0.3)' }} />
      <div>
        <h2 id="signin-title" className="text-xl font-bold text-white">Sign in to Facility Operations</h2>
        <p className="text-sm text-slate-400 mt-2">Your facilities, meters, alerts and reports. Public analysis does not need an account.</p>
      </div>
      {notice && <Notice>{notice}</Notice>}
      {error && <Notice kind="error">{error}</Notice>}
      {demo ? (
        <div className="glass-card-yellow p-4 space-y-3">
          <p className="text-xs font-bold tracking-widest uppercase text-amber-300">Local development only</p>
          <p className="text-xs text-slate-300">A temporary synthetic account on this computer. It does not exist in production, and its data is not from a real facility.</p>
          <button type="button" className="ops-btn ops-btn-primary w-full justify-center" disabled={busy} onClick={onSignIn}>{busy ? 'Signing in…' : 'Enter local demonstration'}</button>
        </div>
      ) : (
        <>
          <div className="space-y-3">
            <button type="button" className="ops-btn ops-btn-primary w-full justify-center" disabled={busy || !configured || registration !== 'open'} onClick={onCreate}>
              Create an organization</button>
            <button type="button" className="ops-btn w-full justify-center" disabled={busy || !configured} onClick={onSignIn}>
              {busy ? 'Signing in…' : 'Sign in to an existing organization'}</button>
          </div>
          {configured && registration === 'full' && <Notice>Registration capacity has been reached, so new organizations cannot be created right now. Existing organizations can still sign in.</Notice>}
          {configured && registration === 'closed' && <Notice>Creating new organizations is currently closed. Existing organizations can still sign in.</Notice>}
          {configured && google && (
            <>
              <p className="text-xs text-slate-400">Both options continue with Google. We ask Google only for your name and email address, nothing else from your account. RE:GEN AI never sees or stores a password.</p>
              <button type="button" className="text-xs text-cyan-300 underline" disabled={busy} onClick={onEmail}>Use an emailed sign-in link instead (existing members only)</button>
            </>)}
          {configured && !google && <p className="text-xs text-slate-400">We email you a one-time link to verify your address. RE:GEN AI never sees or stores a password.</p>}
          {!configured && <Notice>Sign-in is not set up for this deployment. Your administrator needs to connect an identity provider.</Notice>}
        </>
      )}
    </section>
  )
}

/** Account menu. Shows only what the signed token states. */
export function AccountMenu({ claims, onSignOut }) {
  const [open, setOpen] = useState(false)
  const box = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const close = e => { if (e.type === 'keydown' ? e.key === 'Escape' : !box.current?.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', close)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', close) }
  }, [open])
  const demo = import.meta.env.DEV && localDemoAvailable()   // compiled out of production builds
  const role = ROLE_LABELS[claims?.role] || 'Member'
  const title = demo ? 'Local demonstration' : claims?.name || claims?.email || 'Signed in'
  return (
    <div className="relative" ref={box}>
      <button type="button" className="ops-btn" aria-expanded={open} aria-label={`Account: ${title}, ${role}`} onClick={() => setOpen(!open)}>
        <UserRound className="w-4 h-4" aria-hidden="true" />
        <span className="text-left leading-tight"><span className="block max-w-[11rem] truncate">{title}</span><span className="block text-[11px] font-normal text-slate-400">{role}</span></span>
      </button>
      {open && (
        <div role="region" aria-label="Account" className="ops-popover glass-card p-4 text-sm space-y-2">
          <p className="font-semibold text-white break-words">{title}</p>
          {claims?.email && claims.email !== title && <p className="text-xs text-slate-300 break-all">{claims.email}</p>}
          <p className="text-xs text-slate-300">{role} · {claims?.sites ? `access to ${claims.sites.length} assigned ${claims.sites.length === 1 ? 'facility' : 'facilities'}` : 'access to all facilities in your organization'}</p>
          {claims?.tenant && <p className="text-[11px] text-slate-400 break-all">Organization ID: {claims.tenant}</p>}
          <button type="button" className="ops-btn w-full justify-center" onClick={onSignOut}><LogOut className="w-4 h-4" aria-hidden="true" />Sign out</button>
        </div>
      )}
    </div>
  )
}
