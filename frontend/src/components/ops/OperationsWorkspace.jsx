import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { Activity, ClipboardCheck, FileText, Plus } from 'lucide-react'
import { SESSION_ENDED, authMethods, emailSignIn, finishSignIn, isSignedIn, registrationState, sessionClaims, signIn, signOut, workersMode } from '../../api'
import { getSite, listNotifications, listSites, markNotificationRead } from '../../opsApi'
import { AsyncView, Notice, OriginBadge, SeverityBadge } from './ui'
import { ago, useAsync } from './helpers'
import { AccountMenu, SignInScreen } from './Account'
import { facilityLabel } from './labels'
import { tabsFor } from './model'

const LiveDashboard = lazy(() => import('./LiveDashboard'))
const FacilityTwin = lazy(() => import('./FacilityTwin'))
const AlertsCenter = lazy(() => import('./AlertsCenter'))
const WorkOrders = lazy(() => import('./WorkOrders'))
const AssetsDevices = lazy(() => import('./AssetsDevices'))
const WasteRecovery = lazy(() => import('./WasteRecovery'))
const Reports = lazy(() => import('./Reports'))
const Settings = lazy(() => import('./Settings'))
const Onboarding = lazy(() => import('./Onboarding'))
const OrganizationSetup = lazy(() => import('./OrganizationSetup'))
const WarRoom = lazy(() => import('./WarRoom'))
const LossMap = lazy(() => import('./LossMap'))
const FacilityActions = lazy(() => import('./FacilityActions'))
const Score = lazy(() => import('./Insights').then(m => ({ default: m.Score })))
const Projections = lazy(() => import('./Insights').then(m => ({ default: m.Projections })))
const Benchmarking = lazy(() => import('./Insights').then(m => ({ default: m.Benchmarking })))

function Tabs({ tabs, value, onChange }) {
  const refs = useRef([])
  const move = (e, i) => {
    const next = e.key === 'ArrowRight' ? (i + 1) % tabs.length : e.key === 'ArrowLeft' ? (i + tabs.length - 1) % tabs.length : e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : null
    if (next == null) return
    e.preventDefault(); onChange(tabs[next][0]); refs.current[next]?.focus()
  }
  return (
    <div role="tablist" aria-label="Facility workspace" className="ops-scroll flex border-b border-slate-700/60">
      {tabs.map(([key, label], i) => (
        <button key={key} ref={el => (refs.current[i] = el)} role="tab" id={`tab-${key}`} aria-selected={value === key} aria-controls="ops-panel" tabIndex={value === key ? 0 : -1}
          className="ops-tab" onClick={() => onChange(key)} onKeyDown={e => move(e, i)}>{label}</button>
      ))}
    </div>
  )
}

function Bell({ siteId, onOpen }) {
  const inbox = useAsync(() => listNotifications({ unread: true, site_id: siteId, limit: 20 }), [siteId])
  useEffect(() => { const t = setInterval(inbox.reload, 60000); return () => clearInterval(t) }, [inbox.reload])
  const [open, setOpen] = useState(false)
  const count = inbox.data?.unread ?? 0
  return (
    <div className="relative">
      <button type="button" className="ops-btn" aria-expanded={open} aria-label={`Notifications, ${count} unread`} onClick={() => { setOpen(!open); inbox.reload() }}>🔔 {count}</button>
      {open && (
        <div role="region" aria-label="Notifications" className="ops-popover glass-card p-3">
          {inbox.data?.notifications.length ? (
            <ul className="space-y-2">{inbox.data.notifications.map(n => (
              <li key={n.id}><button type="button" className="text-left text-sm w-full" onClick={async () => { await markNotificationRead(n.id).catch(() => {}); inbox.reload(); setOpen(false); onOpen() }}>
                <SeverityBadge severity={n.severity} /> {n.title}<span className="block text-xs text-slate-400">{n.kind.replaceAll('_', ' ')} · {ago(n.created_at)}</span></button></li>))}</ul>
          ) : <p className="text-sm text-slate-400">No unread notifications.</p>}
        </div>
      )}
    </div>
  )
}

function Welcome({ onCreate }) {
  const points = [
    [Activity, 'Monitor', 'See water and energy readings from your own registered meters, with how fresh and complete they are.'],
    [ClipboardCheck, 'Act', 'Turn alerts into assigned work orders and keep the evidence of what was done.'],
    [FileText, 'Report', 'Produce reports from recorded readings and receipts. Missing data is shown as missing.'],
  ]
  return (
    <section aria-labelledby="welcome-title" className="glass-card p-6 sm:p-10 text-center">
      <h2 id="welcome-title" className="text-2xl font-bold text-white">Set up your first facility</h2>
      <p className="text-sm text-slate-400 mt-2 max-w-xl mx-auto">Describe the building or campus you manage. It takes a few short steps, and every choice can be changed later.</p>
      <div className="ops-cards mt-6 text-left">
        {points.map(([Icon, title, text]) => (
          <div key={title} className="ops-card ops-card-static"><Icon className="w-5 h-5 text-cyan-300" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-white mt-2">{title}</h3><p className="text-xs text-slate-400 mt-1">{text}</p></div>))}
      </div>
      <button type="button" className="ops-btn ops-btn-primary mt-6 justify-center" onClick={() => onCreate(false)}><Plus className="w-4 h-4" aria-hidden="true" />Create facility</button>
      <div className="mt-6 border-t border-slate-700/50 pt-4">
        <p className="text-xs text-slate-400 mb-2">Want to practise first? A rehearsal facility accepts simulated data only, is labelled SIMULATED everywhere, and starts empty.</p>
        <button type="button" className="ops-btn" onClick={() => onCreate(true)}>Create a rehearsal facility</button>
      </div>
    </section>
  )
}

export default function OperationsWorkspace({ signInDestination = 'operations', onOpenRecovery }) {
  const [signed, setSigned] = useState(isSignedIn())
  const [authError, setAuthError] = useState(null)
  const [authBusy, setAuthBusy] = useState(false)
  const [authNotice, setAuthNotice] = useState(null)
  const [siteId, setSiteId] = useState(() => sessionStorage.getItem('regen-site') || '')
  const [tab, setTab] = useState('overview')
  const [orderFocus, setOrderFocus] = useState(null)
  const [creating, setCreating] = useState(null)   // null, or { rehearsal }
  const [welcomed, setWelcomed] = useState(null)   // the facility just created
  const [workers, setWorkers] = useState('continuous')
  const [registration, setRegistration] = useState(null)   // 'open' | 'full' | 'closed' | 'unavailable', asked of the server
  const [google, setGoogle] = useState(false)               // the identity project offers Google sign-in
  const [, setTick] = useState(0)
  useEffect(() => { let live = true; workersMode().then(mode => { if (live) setWorkers(mode) }); return () => { live = false } }, [])
  const claims = signed ? sessionClaims() : null
  const role = claims?.role
  const canCreate = role === 'admin' && !claims?.sites
  // A verified sign-in that carries no organization yet: the person creates theirs instead of calling any facility route.
  const needsOrganization = Boolean(claims) && !claims.tenant

  // Returning from the identity provider: finish the code exchange (a no-op otherwise).
  useEffect(() => {
    if (signed) return undefined
    let live = true
    setAuthBusy(true)
    finishSignIn().then(ok => { if (live && ok && isSignedIn()) { setSigned(true); setAuthError(null); setAuthNotice(null) } })
      .catch(e => { if (live) setAuthError(e.message) })
      .finally(() => { if (live) setAuthBusy(false) })
    return () => { live = false }
  }, [signed])
  useEffect(() => {
    const ended = () => { setSigned(false); setAuthNotice('Your session has expired. Sign in again to continue.') }
    window.addEventListener(SESSION_ENDED, ended)
    return () => window.removeEventListener(SESSION_ENDED, ended)
  }, [])

  useEffect(() => {
    if (signed) return undefined
    let live = true
    registrationState().then(state => { if (live) setRegistration(state) })
    authMethods().then(found => { if (live) setGoogle(found.google) })
    return () => { live = false }
  }, [signed])

  const sites = useAsync(() => (signed && !needsOrganization ? listSites() : Promise.resolve(null)), [signed, needsOrganization])
  useEffect(() => {
    if (sites.data?.length && !sites.data.some(s => s.id === siteId)) setSiteId(sites.data[0].id)
  }, [sites.data]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (siteId) sessionStorage.setItem('regen-site', siteId) }, [siteId])
  const site = useAsync(() => (signed && !needsOrganization && siteId ? getSite(siteId) : Promise.resolve(null)), [signed, needsOrganization, siteId])
  useEffect(() => {
    if (signed && (sites.unauthorized || site.unauthorized)) { setSigned(false); setAuthNotice('Your session has expired. Sign in again to continue.') }
  }, [sites.unauthorized, site.unauthorized]) // eslint-disable-line react-hooks/exhaustive-deps
  const openOrder = useCallback(id => { setOrderFocus(id); setTab('orders') }, [])
  const [zoneFocus, setZoneFocus] = useState(null)            // carried between the Loss Map and the Digital Twin
  const openZone = useCallback((key, id) => { setZoneFocus(id); setTab(key) }, [])
  const navigate = useCallback(key => { setTab(key); window.scrollTo?.(0, 0) }, [])

  const doSignIn = async (create = false, method) => {
    setAuthBusy(true); setAuthError(null)
    try {
      sessionStorage.setItem('regen-signin-destination', signInDestination)
      if (await signIn({ create, method })) { setSigned(true); setAuthNotice(null) } else if (emailSignIn()) { setAuthBusy(false); return } else return   // an emailed link continues the sign-in; otherwise redirecting to the identity provider
    } catch (e) { setAuthError(e.message) }
    setAuthBusy(false)
  }
  const doSignOut = () => { signOut(); setSiteId(''); setCreating(null); setWelcomed(null); setTab('overview'); setSigned(false); setAuthError(null); setAuthNotice('You are signed out.') }

  if (!signed) return <SignInScreen busy={authBusy} error={authError} notice={authNotice} onSignIn={() => doSignIn(false)} onCreate={() => doSignIn(true)} onEmail={() => doSignIn(false, 'email')} registration={registration} google={google} />

  const list = sites.data || []
  const current = site.data && site.data.id === siteId ? site.data : null
  const tabs = tabsFor(current?.config)
  const active = tabs.some(([key]) => key === tab) ? tab : 'overview'
  const account = <AccountMenu claims={claims} onSignOut={doSignOut} />

  if (needsOrganization) {
    return (
      <Suspense fallback={<p role="status" className="p-4 text-sm">Loading…</p>}>
        <OrganizationSetup account={account} onReady={() => setTick(n => n + 1)} onSignOut={doSignOut} />
      </Suspense>
    )
  }

  if (creating) {
    return (
      <div className="space-y-4">
        <div className="flex justify-end">{account}</div>
        <Suspense fallback={<p role="status" className="p-4 text-sm">Loading…</p>}>
          <Onboarding rehearsal={creating.rehearsal} onCancel={() => setCreating(null)}
            onCreated={s => { setCreating(null); setSiteId(s.id); setWelcomed(s); sites.reload(); setTab('overview') }} />
        </Suspense>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end gap-3 justify-between">
        <div className="flex flex-wrap items-end gap-3">
          {list.length > 0 && (
            <label className="text-xs text-slate-400">Facility
              <select className="ops-input block mt-1" style={{ minWidth: 220, maxWidth: '100%' }} value={siteId} onChange={e => { setSiteId(e.target.value); setOrderFocus(null); setZoneFocus(null); setWelcomed(null) }}>
                {list.map(s => <option key={s.id} value={s.id}>{s.name}{s.data_origin === 'simulated' ? ' (simulated)' : ''}</option>)}
              </select></label>)}
          {current && <span className="pb-2 flex items-center gap-2"><OriginBadge origin={current.data_origin} /><span className="text-xs text-slate-400">{facilityLabel(current.facility_type)}</span></span>}
          {list.length > 0 && canCreate && <button type="button" className="ops-btn" onClick={() => setCreating({ rehearsal: false })}><Plus className="w-4 h-4" aria-hidden="true" />Add facility</button>}
        </div>
        <div className="flex items-center gap-2 ml-auto">{current && <Bell key={current.id} siteId={current.id} onOpen={() => setTab('alerts')} />}{account}</div>
      </header>

      {workers === 'manual' && (
        <Notice kind="info">Hosted staging: there is no background worker here. Monitoring, reports and investigations run only when you
          request them (for example “Evaluate now”); this deployment does not watch your facility continuously.</Notice>)}

      {welcomed && current && welcomed.id === current.id && (
        <Notice kind="ok"><span className="mr-2">{welcomed.name} is ready. Register a device to start receiving readings.</span>
          <button type="button" className="ops-btn" onClick={() => { setWelcomed(null); setTab('assets') }}>Register devices</button></Notice>)}

      <AsyncView state={sites} isEmpty={() => false}>
        {() => {
          if (!list.length) {
            if (sites.status !== 'ready' || !sites.data) return <p role="status" className="p-4 text-sm text-slate-400">Loading your facilities…</p>
            return canCreate ? <Welcome onCreate={rehearsal => setCreating({ rehearsal })} />
              : <div className="ops-empty-card"><h2 className="text-lg font-semibold text-white">No facility assigned to you yet</h2><p className="text-sm text-slate-400">Ask an administrator in your organization to give your account access.</p></div>
          }
          if (!current) {
            return site.status === 'error'
              ? <Notice kind="error">{site.error} <button type="button" className="ops-btn ml-2" onClick={site.reload}>Retry</button></Notice>
              : <p role="status" className="p-4 text-sm text-slate-400">Loading facility…</p>
          }
          return (
            <>
              <Tabs tabs={tabs} value={active} onChange={setTab} />
              {/* Keyed by facility: no form value or loaded record carries over when the facility is switched. */}
              <div key={current.id} id="ops-panel" role="tabpanel" aria-labelledby={`tab-${active}`} className="mt-4">
                <Suspense fallback={<p role="status" className="p-4 text-sm text-slate-400">Loading…</p>}>
                  {['overview', 'live', 'water', 'energy'].includes(active) && <LiveDashboard key={active} view={active} site={current} onNavigate={navigate} />}
                  {active === 'topology' && <FacilityTwin site={current} role={role} focusZone={zoneFocus} onOpenOrder={openOrder} onOpenLossMap={id => openZone('lossmap', id)} onNavigate={navigate} />}
                  {active === 'lossmap' && <LossMap site={current} role={role} focusZone={zoneFocus} onOpenOrder={openOrder} onOpenTwin={id => openZone('topology', id)} />}
                  {active === 'warroom' && <WarRoom site={current} role={role} onOpenOrder={openOrder} onNavigate={navigate} />}
                  {active === 'actions' && <FacilityActions site={current} role={role} onOpenOrder={openOrder} />}
                  {active === 'score' && <Score site={current} />}
                  {active === 'projections' && <Projections site={current} />}
                  {active === 'benchmark' && <Benchmarking site={current} />}
                  {active === 'alerts' && <AlertsCenter site={current} role={role} onOpenOrder={openOrder} />}
                  {active === 'orders' && <WorkOrders site={current} role={role} focus={orderFocus} onFocus={setOrderFocus} />}
                  {active === 'assets' && <AssetsDevices site={current} role={role} onRegistered={() => setWelcomed(null)} />}
                  {active === 'waste' && <WasteRecovery site={current} role={role} onOpenRecovery={onOpenRecovery} />}
                  {active === 'reports' && <Reports site={current} />}
                  {active === 'settings' && <Settings site={current} role={role} claims={claims} onSiteChanged={site.reload} />}
                </Suspense>
              </div>
            </>
          )
        }}
      </AsyncView>
    </div>
  )
}
