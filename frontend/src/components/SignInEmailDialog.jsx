import { useEffect, useRef, useState } from 'react'
import { registerEmailDialog } from '../api'

/**
 * Asks for the account email when the deployment signs people in with an emailed link, and tells them to open that link.
 * It collects nothing else: the password-free link, its expiry and what the account may do are all decided server-side.
 */
export default function SignInEmailDialog() {
  const [phase, setPhase] = useState('closed')   // closed | ask | sent
  const [mode, setMode] = useState('signin')      // signin: existing accounts only | create: verify an email to register an organization
  const [email, setEmail] = useState('')
  const pending = useRef(null)
  const input = useRef(null)

  useEffect(() => registerEmailDialog({
    ask: asked => new Promise(resolve => { pending.current = resolve; setMode(asked === 'create' ? 'create' : 'signin'); setEmail(''); setPhase('ask') }),
    sent: address => { setEmail(address); setPhase('sent') },
    close: () => setPhase('closed'),
  }), [])
  useEffect(() => { if (phase === 'ask') input.current?.focus() }, [phase])
  useEffect(() => {
    if (phase === 'closed') return undefined
    const onKey = e => { if (e.key === 'Escape') cancel() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  })

  function cancel() {
    pending.current?.(null)
    pending.current = null
    setPhase('closed')
  }
  function submit(e) {
    e.preventDefault()
    const address = email.trim()
    if (!address) return
    pending.current?.(address)
    pending.current = null
  }
  if (phase === 'closed') return null
  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-4" style={{ background: 'rgba(2,6,23,0.8)' }}>
      <section role="dialog" aria-modal="true" aria-labelledby="email-signin-title" className="glass-card w-full max-w-md p-6 space-y-4">
        {phase === 'ask' ? (
          <form onSubmit={submit} className="space-y-4">
            <div>
              <h2 id="email-signin-title" className="text-lg font-bold text-white">{mode === 'create' ? 'Verify your email to create an organization' : 'Sign in with your email'}</h2>
              <p className="text-sm text-slate-400 mt-1">{mode === 'create'
                ? 'We email you a one-time link to verify this address. There is no password. After you open it, you name your organization and set up your first facility.'
                : 'We email you a one-time sign-in link. There is no password. Access is limited to people already registered in an organization.'}</p>
            </div>
            <label className="block text-xs text-slate-400">Email address
              <input ref={input} type="email" required autoComplete="email" className="ops-input block mt-1 w-full" value={email} onChange={e => setEmail(e.target.value)} />
            </label>
            <div className="flex gap-2 justify-end">
              <button type="button" className="ops-btn" onClick={cancel}>Cancel</button>
              <button type="submit" className="ops-btn ops-btn-primary">{mode === 'create' ? 'Email me a verification link' : 'Email me a link'}</button>
            </div>
          </form>
        ) : (
          <div className="space-y-4" role="status">
            <div>
              <h2 id="email-signin-title" className="text-lg font-bold text-white">Check your email</h2>
              <p className="text-sm text-slate-300 mt-1">{mode === 'create'
                ? <>A verification link is on its way to <span className="break-all font-semibold">{email}</span>. Open it in this browser to continue. It expires after an hour.</>
                : <>If <span className="break-all font-semibold">{email}</span> belongs to a registered organization, a sign-in link is on its way. Open it in this browser to continue. It expires after an hour.</>}</p>
            </div>
            <div className="flex justify-end"><button type="button" className="ops-btn" onClick={() => setPhase('closed')}>Close</button></div>
          </div>
        )}
      </section>
    </div>
  )
}
