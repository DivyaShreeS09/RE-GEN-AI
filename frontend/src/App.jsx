import { lazy, Suspense, useState, useEffect, useCallback, useRef } from 'react'
import { finishSignIn, isSignedIn } from './api'
import AnalysisErrorBoundary from './components/AnalysisErrorBoundary'
import MeterZones from './components/MeterZones'
import HeroSection from './components/HeroSection'
const WaterPanel = lazy(() => import('./components/WaterPanel'))
const EnergyPanel = lazy(() => import('./components/EnergyPanel'))
import ActionPlan from './components/ActionPlan'
import WhyThisMatters from './components/WhyThisMatters'
import SustainabilityAchievements from './components/SustainabilityAchievements'
import IndiaGlobalSection from './components/IndiaGlobalSection'
import AnalysisModeSelector from './components/AnalysisModeSelector'
import SignInEmailDialog from './components/SignInEmailDialog'
const MissionSummary = lazy(() => import('./components/MissionSummary'))
import { getWarRoom, generateActionPlan, analyzeUpload, readMission } from './api'
import { CheckCircle } from 'lucide-react'

const CommandCenterDashboard = lazy(() => import('./components/CommandCenterDashboard'))
const RecoveryMission = lazy(() => import('./components/RecoveryMission'))
const SymbiosisBoard = lazy(() => import('./components/SymbiosisBoard'))
const CollectiveRecoveryBoard = lazy(() => import('./components/CollectiveRecoveryBoard'))
const PartnerDirectory = lazy(() => import('./components/PartnerDirectory'))
const DigitalTwinCampus = lazy(() => import('./components/DigitalTwinCampus'))
const DemoDigitalTwin = lazy(() => import('./components/DemoDigitalTwin'))
const ImpactProjection = lazy(() => import('./components/ImpactProjection'))
const InterventionSimulator = lazy(() => import('./components/InterventionSimulator'))
const ResourceLossHeatmap = lazy(() => import('./components/ResourceLossHeatmap'))
const UploadCenter = lazy(() => import('./components/UploadCenter'))
const DemoAgentWarRoom = lazy(() => import('./components/DemoAgentWarRoom'))
const WasteAnalyzer = lazy(() => import('./components/WasteAnalyzer'))
const OperationsWorkspace = lazy(() => import('./components/ops/OperationsWorkspace'))

/* ── Mission sequence ─────────────────────────────── */
const MISSION_STEPS = [
  { phase: 'INIT',    text: 'Validating input...' },
  { phase: 'AGENTS',  text: 'Connecting 7 specialized agents...' },
  { phase: 'WATER',   text: 'Processing water analysis...' },
  { phase: 'ENERGY',  text: 'Processing energy analysis...' },
  { phase: 'WASTE',   text: 'Processing waste analysis...' },
  { phase: 'SCORE',   text: 'Computing sustainability score...' },
  { phase: 'AI',      text: 'Generating recommendations...' },
  { phase: 'DASH',    text: 'Preparing dashboard...' },
  { phase: 'REPORT',  text: 'Finalizing report...' },
  { phase: 'DONE',    text: 'Mission complete' },
]

const RING_R    = 108
const RING_CIRC = 2 * Math.PI * RING_R

function MissionControlOverlay({ step, progress, isComplete, label }) {
  const total   = MISSION_STEPS.length - 1
  const pct     = isComplete ? 100 : Math.round(Math.min(progress, 99))
  const dashOff = RING_CIRC * (1 - pct / 100)
  const current = MISSION_STEPS[Math.min(step, total)]

  return (
    <div className="mission-overlay">
      <div className="aurora-1" style={{ opacity: 0.25 }} />
      <div className="aurora-2" style={{ opacity: 0.15 }} />
      <div className="absolute inset-0 grid-bg pointer-events-none" style={{ opacity: 0.06 }} />
      <div
        className="scan-sweep absolute inset-x-0 h-px pointer-events-none"
        style={{ background: 'linear-gradient(90deg, transparent, rgba(0,229,255,0.4), transparent)' }}
      />

      <div className="relative z-10 flex flex-col items-center px-6 max-w-md w-full">

        {/* Circular progress ring + logo */}
        <div className="relative mb-5" style={{ width: 256, height: 256 }}>
          <svg className="absolute inset-0" width="256" height="256" style={{ transform: 'rotate(-90deg)' }}>
            <circle cx={128} cy={128} r={RING_R} fill="none" stroke="rgba(255,255,255,0.05)" strokeWidth={1.5} />
            <circle
              cx={128} cy={128} r={RING_R}
              fill="none" stroke="url(#missionGrad)" strokeWidth={2.5} strokeLinecap="round"
              strokeDasharray={RING_CIRC} strokeDashoffset={dashOff}
              style={{
                transition: 'stroke-dashoffset 0.75s cubic-bezier(0.4,0,0.2,1)',
                filter: 'drop-shadow(0 0 8px rgba(0,255,136,0.5))',
              }}
            />
            <defs>
              <linearGradient id="missionGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%"   stopColor="#00ff88" />
                <stop offset="100%" stopColor="#00e5ff" />
              </linearGradient>
            </defs>
          </svg>

          <div className="absolute inset-0 flex items-center justify-center">
            <div className="relative">
              <div className="absolute hero-logo-ring" style={{ inset: -5, borderRadius: 18 }} />
              <img
                src="/logo.jpeg" alt="RE:GEN AI"
                style={{
                  width: 92, height: 92, borderRadius: 14, objectFit: 'cover',
                  position: 'relative', zIndex: 10, boxShadow: '0 0 28px rgba(0,255,136,0.4)',
                }}
              />
            </div>
          </div>
        </div>

        {/* Percentage */}
        <div className="text-center mb-4">
          <p className="font-black text-gradient-green" style={{ fontSize: 52, lineHeight: 1 }}>
            {pct}%
          </p>
          <p className="text-xs uppercase mt-1" style={{ color: '#475569', letterSpacing: '0.22em' }}>
            {label || 'Analysis'}
          </p>
        </div>

        {/* Phase chip + current step */}
        <div className="text-center mb-5">
          <div
            className="inline-flex items-center gap-2 px-4 py-1.5 rounded-full mb-2"
            style={
              isComplete
                ? { background: 'rgba(0,255,136,0.08)', border: '1px solid rgba(0,255,136,0.22)' }
                : { background: 'rgba(0,229,255,0.05)', border: '1px solid rgba(0,229,255,0.18)' }
            }
          >
            <div className={`w-1.5 h-1.5 rounded-full ${isComplete ? 'bg-green-400' : 'bg-cyan-400 animate-pulse'}`} />
            <span
              className={`text-xs font-bold uppercase ${isComplete ? 'text-green-400' : 'text-cyan-400'}`}
              style={{ letterSpacing: '0.2em' }}
            >
              {current.phase}
            </span>
          </div>
          <p className="text-sm font-medium" style={{ color: '#cbd5e1' }}>
            {current.text}
            {!isComplete && <span className="terminal-cursor" />}
          </p>
        </div>

        {/* Step list */}
        <div className="w-full space-y-1">
          {MISSION_STEPS.slice(0, -1).map((s, i) => {
            const done   = i < step || isComplete
            const active = i === step && !isComplete
            return (
              <div
                key={i}
                className="flex items-center gap-2.5 px-3 py-1 rounded-lg transition-all duration-500"
                style={{
                  opacity: i > step && !isComplete ? 0.2 : 1,
                  background: active ? 'rgba(0,229,255,0.05)' : 'transparent',
                }}
              >
                <div
                  className="w-3.5 h-3.5 rounded-full flex-shrink-0 flex items-center justify-center"
                  style={{
                    background: done ? 'rgba(0,255,136,0.14)' : active ? 'rgba(0,229,255,0.14)' : 'rgba(30,41,59,1)',
                    boxShadow: active ? '0 0 0 1px rgba(0,229,255,0.35)' : 'none',
                    fontSize: 9,
                    color: done ? '#00ff88' : active ? '#00e5ff' : '#475569',
                  }}
                >
                  {done ? '✓' : active ? '→' : '·'}
                </div>
                <span
                  className="text-xs"
                  style={{
                    color: done ? '#00ff88' : active ? '#7dd3fc' : '#475569',
                    fontWeight: active ? 600 : 400,
                  }}
                >
                  {s.text}
                </span>
              </div>
            )
          })}
        </div>

        {isComplete && (
          <p className="fade-in text-xs font-medium mt-4" style={{ color: '#4ade80' }}>
            Loading dashboard...
          </p>
        )}
      </div>
    </div>
  )
}

/* ── Toast ─────────────────────────────────────────── */
function Toast({ message, onDone }) {
  useEffect(() => {
    const t = setTimeout(onDone, 4000)
    return () => clearTimeout(t)
  }, [onDone])
  return (
    <div className="toast">
      <CheckCircle className="w-4 h-4" />
      {message}
    </div>
  )
}

const NAV_MODULES = [
  { href: '#dashboard',   label: 'Dashboard' },
  { href: '#twin',        label: 'Twin'      },
  { href: '#heatmap',     label: 'Loss Map'  },
  { href: '#warroom',     label: 'War Room'  },
  { href: '#action-plan', label: 'Report'    },
  { href: '#india',       label: 'Global'    },
]

export default function App() {
  const [recoverySelection, setRecoverySelection] = useState({})
  function openRecovery(selection) {
    setRecoverySelection(selection)
    window.scrollTo(0, 0)
  }
  const [showRecoveryWorkspace, setShowRecoveryWorkspace] = useState(false)
  // Coming back from the identity provider for Facility Operations opens the workspace, which finishes the sign-in and reports its outcome.
  const [showOperations, setShowOperations] = useState(() => /[?&](code|error)=/.test(window.location.search) &&
    sessionStorage.getItem('regen-signin-destination') === 'operations')
  const [atHome, setAtHome] = useState(false)        // public landing page while analysis results are kept
  const [scrollTarget, setScrollTarget] = useState(null)
  const [scrolled, setScrolled] = useState(false)

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 40)
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  useEffect(() => {
    if (!scrollTarget) return
    if (scrollTarget === 'top') window.scrollTo(0, 0)
    else document.getElementById(scrollTarget)?.scrollIntoView({ behavior: 'smooth' })
    setScrollTarget(null)
  }, [scrollTarget])
  /* Open the public landing page from anywhere, then scroll to one of its sections. */
  const goHome = useCallback((target = 'top') => {
    setShowOperations(false)
    setShowRecoveryWorkspace(false)
    setAtHome(true)
    setScrollTarget(target)
  }, [])

  /* ── Data state ─────────────────────────────────── */
  const [scanDone, setScanDone]               = useState(false)
  const [loading, setLoading]                 = useState(false)
  const [dashData, setDashData]               = useState(null)
  const [waterData, setWaterData]             = useState(null)
  const [energyData, setEnergyData]           = useState(null)
  const [, setWarRoomData]                   = useState(null)
  const [actionPlanData, setActionPlanData]   = useState(null)
  const [error, setError]                     = useState(null)
  const [toast, setToast]                     = useState(null)
  const [wasteResult, setWasteResult]         = useState(null)
  const [selectedBuilding, setSelectedBuilding] = useState(null)

  /* ── Mission overlay ────────────────────────────── */
  const [showMission, setShowMission]         = useState(false)
  const [missionStep, setMissionStep]         = useState(0)
  const [missionComplete, setMissionComplete] = useState(false)
  const [missionLabel, setMissionLabel]       = useState('Campus Scan')
  const [processingTimeSec, setProcessingTimeSec] = useState(null)
  const [missionProgress, setMissionProgress] = useState(0)
  const analysisStartRef = useRef(null)

  /* ── Mode flow ──────────────────────────────────── */
  const [showModeSelector, setShowModeSelector] = useState(false)
  const [showUploadCenter, setShowUploadCenter] = useState(false)
  const [showMissionSummary, setShowMissionSummary] = useState(false)
  const [uploadState, setUploadState]           = useState(null)
  const [uploadEvents, setUploadEvents] = useState([])
  const [launching, setLaunching]               = useState(false)

  /* ── Upload result (for Dashboard in upload mode) ─ */
  const [uploadResult, setUploadResult]         = useState(null)

  /* ── Keyboard: close mode selector on Escape ────── */
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') setShowModeSelector(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  /* ── Demo scan ──────────────────────────────────── */
  const runScan = useCallback(async () => {
    setShowModeSelector(false)
    setAtHome(false)
    setLoading(true)
    setError(null)
    setShowMission(true)
    setMissionStep(0)
    setMissionProgress(0)
    setMissionComplete(false)
    setMissionLabel('Demo Analysis')
    analysisStartRef.current = Date.now()

    // Advance steps quickly for first ~3s to show immediate responsiveness
    const stepSeq = [[300,1,11],[700,2,22],[1200,3,33],[1800,4,44],[2600,5,55]]
    const stepTimers = stepSeq.map(([t, s, p]) =>
      setTimeout(() => { setMissionStep(s); setMissionProgress(p) }, t)
    )

    // Continuous crawl after initial steps — ring never freezes
    const crawlRef = { id: null, startTimer: null, pct: 55 }
    crawlRef.startTimer = setTimeout(() => {
      crawlRef.id = setInterval(() => {
        crawlRef.pct = Math.min(crawlRef.pct + 1, 92)
        setMissionProgress(crawlRef.pct)
      }, 2000)
    }, 3000)

    // Cold-start label if API takes > 8s (Render free tier spin-up)
    const coldTimer = setTimeout(() => setMissionLabel('Server warming up...'), 8000)

    const cleanup = () => {
      stepTimers.forEach(clearTimeout)
      clearTimeout(crawlRef.startTimer)
      clearInterval(crawlRef.id)
      clearTimeout(coldTimer)
    }

    try {
      // 2 parallel calls instead of 5 — plan response includes all agent outputs
      const [plan, warRoom] = await Promise.all([
        generateActionPlan({ include_waste: false }),
        getWarRoom(),
      ])

      cleanup()
      setMissionStep(MISSION_STEPS.length - 1)
      setMissionProgress(100)
      setMissionComplete(true)
      setMissionLabel('Demo Analysis')

      // Derive waterData and energyData from plan — same objects the dedicated endpoints return
      setWaterData(plan.data.water)
      setEnergyData(plan.data.energy)
      setActionPlanData(plan.data)
      setWarRoomData(warRoom.data.war_room)
      setDashData({
        regen_score:   plan.data.regen_score,
        silent_losses: plan.data.report?.silent_losses || {},
        water_summary: {
          total_wasted_liters: plan.data.water?.total_wasted_liters || 0,
          severity:            plan.data.water?.severity || 'none',
          estimated_cost_inr:  plan.data.water?.estimated_cost_inr || 0,
          anomaly_events:      plan.data.water?.anomaly_events?.length || 0,
        },
        energy_summary: {
          total_wasted_kwh:   plan.data.energy?.total_wasted_kwh || 0,
          severity:           plan.data.energy?.severity || 'none',
          estimated_cost_inr: plan.data.energy?.estimated_cost_inr || 0,
          anomaly_events:     plan.data.energy?.anomaly_events?.length || 0,
        },
        impact_summary: {
          total_co2_saved_kg:   plan.data.impact?.total_co2_saved_kg || 0,
          trees_equivalent:     plan.data.impact?.trees_equivalent || 0,
          sustainability_score: plan.data.impact?.sustainability_score || 0,
          sustainability_rating: plan.data.impact?.sustainability_rating || '',
        },
        top_actions: plan.data.decision?.ranked_actions?.slice(0, 3) || [],
        disclaimer:  plan.data.report?.disclaimer || '',
        data_notice: plan.data.report?.data_notice || '',
      })
      setSelectedBuilding(null)
      setUploadResult(null)
      setProcessingTimeSec(((Date.now() - (analysisStartRef.current || Date.now())) / 1000).toFixed(1))

      setTimeout(() => {
        setShowMission(false)
        setScanDone(true)
        setToast('Demo analysis complete — 7 agents, multi-domain analysis.')
        setTimeout(() => {
          document.getElementById('dashboard')?.scrollIntoView({ behavior: 'smooth' })
        }, 300)
      }, 2000)
    } catch {
      cleanup()
      setShowMission(false)
      setError(
        'Unable to reach the RE:GEN AI backend. The server may be warming up — please wait 30–60 seconds and try again.'
      )
    } finally {
      setLoading(false)
    }
  }, [])

  /* ── Upload scan ────────────────────────────────── */
  const runUploadScan = useCallback(async () => {
    if (!uploadState) return
    setLaunching(true)
    setError(null)
    analysisStartRef.current = Date.now()

    const uploadId = crypto.randomUUID()
    let active = true
    setUploadEvents([])
    const tracked = isSignedIn()      // progress tracking is a signed-in feature; anonymous analysis keeps no record
    const poll = tracked ? setInterval(async () => {
      try {
        const {data} = await readMission(uploadId)
        if (active && Array.isArray(data?.events)) {
          setUploadEvents(previous => data.events.length >= previous.length ? data.events : previous)
        }
      } catch { /* The upload identifier becomes readable after request validation. */ }
    }, 1000) : null
    try {
      const fd = new FormData()
      if (tracked) fd.append('upload_mission_id', uploadId)
      if (uploadState.orgName) fd.append('org_name', uploadState.orgName)
      if (uploadState.orgType) fd.append('org_type', uploadState.orgType)
      if (uploadState.timezone) fd.append('timezone', uploadState.timezone)

      if (uploadState.occupancy) fd.append('occupancy_count', uploadState.occupancy)
      if (uploadState.floorArea) fd.append('floor_area_m2', uploadState.floorArea)
      const tariff = uploadState.tariff
      if (tariff?.water !== '' && tariff?.water != null) fd.append('water_inr_per_litre', tariff.water)
      if (tariff?.energy !== '' && tariff?.energy != null) fd.append('energy_inr_per_kwh', tariff.energy)
      if (tariff?.reference?.trim()) fd.append('tariff_reference', tariff.reference.trim())

      const w = uploadState.water
      if (w?.fileRaw)  fd.append('water_file', w.fileRaw)
      else if (parseFloat(w?.manual) > 0) {
        fd.append('manual_water_liters', w.manual)
        fd.append('manual_water_period', w.period || 'weekly')
      }

      const en = uploadState.energy
      if (en?.fileRaw) fd.append('energy_file', en.fileRaw)
      else if (parseFloat(en?.manual) > 0) {
        fd.append('manual_energy_kwh', en.manual)
        fd.append('manual_energy_period', en.period || 'weekly')
      }

      const f = uploadState.fuel
      if (f?.fileRaw)  fd.append('fuel_file', f.fileRaw)
      else if (f?.fuelType && parseFloat(f?.manual) > 0) {
        fd.append('manual_fuel_type',   f.fuelType)
        fd.append('manual_fuel_liters', f.manual)
      }

      const ws = uploadState.waste
      if (ws?.items?.length > 0) {
        const wasteItems = ws.items
          .filter(r => r.type && parseFloat(r.qty) > 0)
          .map(r => ({ type: r.type, quantity_kg: parseFloat(r.qty), unit: r.unit || 'kg' }))
        if (wasteItems.length > 0) {
          fd.append('waste_items', JSON.stringify(wasteItems))
        }
      }

      const res = await analyzeUpload(fd)
      const result = res.data
      const completed = tracked ? await readMission(uploadId).catch(() => null) : null
      if (Array.isArray(completed?.data?.events)) setUploadEvents(completed.data.events)

      setMissionStep(MISSION_STEPS.length - 1)
      setMissionProgress(100)
      setMissionComplete(true)
      setMissionLabel('Organization Analysis')
      setSelectedBuilding(null)
      setUploadResult(result)
      setProcessingTimeSec(((Date.now() - (analysisStartRef.current || Date.now())) / 1000).toFixed(1))

      // Map upload result fields to existing component props
      setWaterData(result.water)
      setEnergyData(result.energy)
      setWarRoomData(result.war_room)
      setActionPlanData(result.report)
      setDashData({
        regen_score:    result.regen_score,
        silent_losses:  result.report?.silent_losses || {},
        water_summary: {
          total_wasted_liters:     result.water?.total_wasted_liters ?? null,
          total_consumption_liters: result.water?.total_consumption_liters ?? null,
          severity:                result.water?.severity || 'none',
          estimated_cost_inr:      result.water?.estimated_cost_inr ?? null,
          anomaly_events:          result.water?.anomaly_events?.length || 0,
          anomaly_detection_available: result.water?.anomaly_detection_available,
          analysis_level:          result.water?.analysis_level,
        },
        energy_summary: {
          total_wasted_kwh:        result.energy?.total_wasted_kwh ?? null,
          total_consumption_kwh:   result.energy?.total_consumption_kwh ?? null,
          severity:                result.energy?.severity || 'none',
          estimated_cost_inr:      result.energy?.estimated_cost_inr ?? null,
          anomaly_events:          result.energy?.anomaly_events?.length || 0,
          anomaly_detection_available: result.energy?.anomaly_detection_available,
          analysis_level:          result.energy?.analysis_level,
        },
        impact_summary: {
          total_co2_saved_kg:    result.impact?.total_co2_saved_kg ?? null,
          trees_equivalent:      result.impact?.trees_equivalent ?? null,
          sustainability_score:  result.impact?.sustainability_score || 0,
          sustainability_rating: result.impact?.sustainability_rating || '',
        },
        top_actions:  result.decision?.ranked_actions?.slice(0, 3) || [],
        fuel_co2_kg:  result.fuel_co2_kg || 0,
        fuel_summary: result.fuel_summary || null,
        waste_result: result.waste || null,
        disclaimer:   result.disclaimer || '',
        data_notice:  result.report?.data_notice || '',
        benchmark:    result.benchmark || null,
      })

      setShowMissionSummary(false)
      setShowUploadCenter(false)
      setAtHome(false)
      setScanDone(true)
      setToast(`Analysis complete — ${uploadState.orgName || 'Organization'} data processed.`)
      requestAnimationFrame(() => document.getElementById('dashboard')?.scrollIntoView({ behavior: 'smooth' }))
    } catch (err) {
      setShowMission(false)
      const isTimeout = err?.code === 'ECONNABORTED' || err?.message?.includes('timeout')
      setError(
        isTimeout
          ? 'The analysis is taking longer than expected. The backend server may be starting up (this can take 60–90 seconds on first use). Please wait and try again.'
          : 'Analysis failed. Please check your files and try again. If the server is warming up, wait 30–60 seconds and retry.'
      )
    } finally {
      active = false
      clearInterval(poll)
      setLaunching(false)
    }
  }, [uploadState])

  /* ── Open mode selector when hero button clicked ── */
  const handleStartAnalysis = useCallback(() => {
    setShowModeSelector(true)
  }, [])

  /* ── Nav button — opens mode selector in any state ── */
  const handleNavLaunch = useCallback(() => {
    setShowModeSelector(true)
  }, [])

  /* ── Mode selector handlers ─────────────────────── */
  const handlePickDemo   = useCallback(() => runScan(), [runScan])
  const handlePickUpload = useCallback(async () => {
    setShowModeSelector(false)
    setShowUploadCenter(true)       // public analysis: no account needed
  }, [])

  useEffect(() => {
    finishSignIn().then(signed => {
      if (!signed) return
      const destination = sessionStorage.getItem('regen-signin-destination')
      sessionStorage.removeItem('regen-signin-destination')
      if (destination === 'recovery') setShowRecoveryWorkspace(true)
      else if (destination === 'operations') setShowOperations(true)
      else setShowUploadCenter(true)
    }).catch(err => {
      if (sessionStorage.getItem('regen-signin-destination') !== 'operations') setError(err.message)
    })
  }, [])

  /* ── UploadCenter → MissionSummary ──────────────── */
  const handleUploadProceed = useCallback((state) => {
    setUploadState(state)
    setShowUploadCenter(false)
    setShowMissionSummary(true)
  }, [])

  const handleSummaryBack = useCallback(() => {
    setShowMissionSummary(false)
    setShowUploadCenter(true)
  }, [])

  /* ── Render ─────────────────────────────────────── */
  const inUploadFlow = showUploadCenter || showMissionSummary || showRecoveryWorkspace || showOperations
  const showResults = scanDone && !atHome && !inUploadFlow
  const showLanding = !inUploadFlow && !showResults
  const solidNav = inUploadFlow || showResults || scrolled

  return (
    <div className="min-h-screen" style={{ background: '#030712' }}>

      {/* Mission overlay */}
      {showMission && (
        <MissionControlOverlay step={missionStep} progress={missionProgress} isComplete={missionComplete} label={missionLabel} />
      )}

      <SignInEmailDialog />

      {/* Mode selector modal */}
      <AnalysisModeSelector
        open={showModeSelector}
        onDemo={handlePickDemo}
        onUpload={handlePickUpload}
        onClose={() => setShowModeSelector(false)}
      />

      {/* Upload Center (full-page, replaces hero area) */}
      {showRecoveryWorkspace && (
        <main className="recovery-workspace max-w-6xl mx-auto px-5 pt-24 pb-12">
          <div className="flex flex-wrap items-center gap-3 mb-6">
            <button type="button" className="ops-btn" onClick={() => { setShowRecoveryWorkspace(false); setShowOperations(true) }}>
              Return to Facility Operations
            </button>
            <button
              className="text-sm text-cyan-300"
              onClick={() => setShowRecoveryWorkspace(false)}
            >
              Back to RE:GEN AI
            </button>
          </div>
          <h1 className="text-3xl font-bold text-gradient-green mb-2">
            Waste-to-Wealth
          </h1>
          <p className="text-sm text-slate-400 mb-6">
            Evidence-based material recovery and circular economy missions.
          </p>
          <RecoveryMission key={recoverySelection.opportunity?.id || recoverySelection.openedMission?.id || "inventory"} {...recoverySelection} />
          <SymbiosisBoard onSelectOpportunity={opportunity => openRecovery({ opportunity })} />
          <CollectiveRecoveryBoard onOpenMission={openedMission => openRecovery({ openedMission })} />
          <PartnerDirectory />
        </main>
      )}

      {showOperations && (
        <main className="max-w-7xl mx-auto px-4 sm:px-5 pt-24 pb-12">
          <button className="text-sm text-cyan-300 mb-4" onClick={() => setShowOperations(false)}>Back to RE:GEN AI</button>
          <h1 className="text-2xl sm:text-3xl font-bold text-gradient-green mb-1">Facility Operations</h1>
          <p className="text-sm text-slate-400 mb-5">Monitoring, alerts, maintenance and reports for the facilities you manage.</p>
          <Suspense fallback={<p role="status" className="p-6">Loading facility operations…</p>}>
            <OperationsWorkspace onOpenRecovery={selection => { setShowOperations(false); setShowRecoveryWorkspace(true); openRecovery(selection?.openedMission ? selection : {}) }} />
          </Suspense>
        </main>
      )}

      {showUploadCenter && (
        <div style={{ paddingTop: 64 }}>

          <UploadCenter
            onProceed={handleUploadProceed}
            onBack={() => { setShowUploadCenter(false) }}
          />
        </div>
      )}

      {/* Mission Summary (full-page) */}
      {showMissionSummary && (
        <MissionSummary
          uploadState={uploadState}
          onLaunch={runUploadScan}
          onBack={handleSummaryBack}
          launching={launching}
          uploadEvents={uploadEvents}
        />
      )}

      {/* ── Transparent hero nav (always visible) ── */}
      <nav
        className="fixed top-0 left-0 right-0 z-50 no-print"
        style={{
          background: solidNav ? 'rgba(3,7,18,0.88)' : 'transparent',
          backdropFilter: solidNav ? 'blur(20px)' : 'none',
          WebkitBackdropFilter: solidNav ? 'blur(20px)' : 'none',
          borderBottom: solidNav ? '1px solid rgba(255,255,255,0.05)' : 'none',
          transition: 'background 0.5s ease, backdrop-filter 0.5s ease',
        }}
      >
        <div className="site-nav-bar" style={{
          maxWidth: 1440, margin: '0 auto',
          display: 'grid', gridTemplateColumns: '1fr auto 1fr',
          alignItems: 'center',
          padding: '0 28px', height: 64,
          gap: 16,
        }}>

          {/* Logo */}
          <a href="#" aria-label="RE:GEN AI home" onClick={e => { e.preventDefault(); if (!showUploadCenter && !showMissionSummary) goHome() }}
            style={{ display: 'flex', alignItems: 'center', gap: 9, textDecoration: 'none', whiteSpace: 'nowrap' }}>
            <img
              src="/logo.jpeg" alt="RE:GEN AI"
              style={{ width: 26, height: 26, borderRadius: 5, objectFit: 'cover', boxShadow: '0 0 8px rgba(0,255,136,0.30)' }}
            />
            <span className="text-sm font-black text-gradient-green">RE:GEN AI</span>
          </a>

          {/* Centre nav */}
          <div
            className="hidden md:flex items-center justify-center"
            style={{ gap: showResults ? 5 : 22, overflow: 'hidden', minWidth: 0 }}
          >
            {(showOperations || showRecoveryWorkspace) && (
              <button type="button" className="nav-module nav-page-link" style={{ whiteSpace: 'nowrap' }} onClick={() => goHome('why')}>Explore the Vision</button>
            )}
            {showLanding && scanDone && (
              <button type="button" className="nav-module nav-page-link" style={{ whiteSpace: 'nowrap' }} onClick={() => { setAtHome(false); setScrollTarget('top') }}>Back to results</button>
            )}
            {showLanding && [
              { label: 'Mission',      href: '#' },
              { label: 'Digital Twin', href: '#twin' },
              { label: 'War Room',     href: '#warroom' },
              { label: 'Impact',       href: '#india' },
              { label: 'Reports',      href: '#action-plan' },
              { label: 'Global',       href: '#india' },
            ].map(l => (
              <a
                key={l.label} href={l.href}
                style={{
                  fontSize: 12.5, fontWeight: 500,
                  color: 'rgba(255,255,255,0.62)',
                  textDecoration: 'none', letterSpacing: '0.01em',
                  position: 'relative', paddingBottom: 2,
                  transition: 'color 0.2s', whiteSpace: 'nowrap',
                }}
                onMouseEnter={e => e.currentTarget.style.color = 'rgba(255,255,255,0.95)'}
                onMouseLeave={e => e.currentTarget.style.color = 'rgba(255,255,255,0.62)'}
              >
                {l.label}
              </a>
            ))}
            {showResults && NAV_MODULES.map(l => (
              <a key={l.href} href={l.href} className="nav-module" style={{ whiteSpace: 'nowrap' }}
                onClick={l.href === '#india' ? e => { e.preventDefault(); goHome('india') } : undefined}>{l.label}</a>
            ))}
          </div>

          {/* Right controls */}
          <div className="site-nav-actions" style={{ display: 'flex', alignItems: 'center', gap: 10, justifyContent: 'flex-end' }}>
            <button
              onClick={() => setShowOperations(true)}
              disabled={loading || inUploadFlow}
              aria-label="Open Facility Operations"
              style={{
                padding: '8px 16px', borderRadius: 50, fontSize: 13, fontWeight: 600, fontFamily: 'inherit',
                color: '#021018', background: 'linear-gradient(135deg,#00e5ff,#00ff88)', border: 'none',
                cursor: (loading || inUploadFlow) ? 'not-allowed' : 'pointer', opacity: (loading || inUploadFlow) ? 0.4 : 1, whiteSpace: 'nowrap',
              }}
            >
              Facility Operations
            </button>
            <button
              onClick={handleNavLaunch}
              disabled={loading || inUploadFlow}
              style={{
                display: 'inline-flex', alignItems: 'center', gap: 7,
                padding: '8px 18px',
                background: 'rgba(255,255,255,0.10)',
                border: '1px solid rgba(255,255,255,0.20)',
                borderRadius: 50,
                color: 'rgba(255,255,255,0.88)',
                fontSize: 13, fontWeight: 600,
                cursor: (loading || inUploadFlow) ? 'not-allowed' : 'pointer', fontFamily: 'inherit',
                transition: 'background 0.2s, border-color 0.2s, transform 0.15s',
                opacity: (loading || inUploadFlow) ? 0.4 : 1,
              }}
              onMouseEnter={e => {
                if (!loading && !inUploadFlow) {
                  e.currentTarget.style.background = 'rgba(255,255,255,0.16)'
                  e.currentTarget.style.borderColor = 'rgba(255,255,255,0.34)'
                  e.currentTarget.style.transform = 'translateY(-1px)'
                }
              }}
              onMouseLeave={e => {
                e.currentTarget.style.background = 'rgba(255,255,255,0.10)'
                e.currentTarget.style.borderColor = 'rgba(255,255,255,0.20)'
                e.currentTarget.style.transform = ''
              }}
            >
              {scanDone ? 'New Analysis' : 'Start Analysis'}
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
                <path d="M2 6h8M7 3l3 3-3 3" stroke="currentColor" strokeWidth="1.6"
                  strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </button>



          </div>
        </div>
      </nav>

      {/* ── Hero (hidden when in upload flow) ── */}
      {!inUploadFlow && (
        <HeroSection
          onScan={handleStartAnalysis}
          loading={loading}
          scanDone={showResults}
          uploadResult={uploadResult}
          dashData={dashData}
          processingTimeSec={processingTimeSec}
        />
      )}

      {error && (
        <div
          className="mx-6 my-4 p-4 rounded-lg text-sm text-center"
          style={{
            background: 'rgba(239,68,68,0.08)',
            border: '1px solid rgba(239,68,68,0.25)',
            color: '#ef4444',
          }}
        >
          {error}
        </div>
      )}

      {/* Public vision sections, shown on the landing page below the hero. */}
      {showLanding && (
        <div className="fade-in">
          <div className="section-divider" />
          <WhyThisMatters />

          <div className="section-divider" />
          <IndiaGlobalSection />
        </div>
      )}

      {showResults && (
        <AnalysisErrorBoundary analysis key={uploadResult?.analysis_id ?? 'demo'}>
          <Suspense fallback={<p role="status" className="p-6">Loading analysis results…</p>}>
        <div className="fade-in">
          {!uploadResult && (
            <div role="note" className="mx-auto max-w-6xl mt-24 px-5">
              <div className="glass-card-yellow p-3 text-sm text-amber-200">
                <strong>DEMONSTRATION · SIMULATED CAMPUS DATA.</strong> These dashboards use the built-in demonstration campus. For your own facility use Facility Operations (live devices) or upload your files.
              </div>
            </div>
          )}
          <div className="section-divider" />
          <CommandCenterDashboard data={dashData} planData={actionPlanData} uploadResult={uploadResult} />

          <div className="section-divider" />
          {uploadResult ? <><DigitalTwinCampus key={`twin-${uploadResult.analysis_id}`} uploadResult={uploadResult} onBuildingSelect={setSelectedBuilding} /><MeterZones key={`meters-${uploadResult.analysis_id}`} /></>
            : <DemoDigitalTwin onBuildingSelect={setSelectedBuilding} />}

          <div className="section-divider" />
          <WasteAnalyzer onResult={setWasteResult} uploadResult={uploadResult} />





          <div className="section-divider" />
          <WaterPanel data={waterData} uploadResult={uploadResult} />

          <div className="section-divider" />
          <EnergyPanel data={energyData} uploadResult={uploadResult} />

          <div className="section-divider" />
          <ResourceLossHeatmap waterData={waterData} energyData={energyData} uploadResult={uploadResult} />

          <div className="section-divider" />
          <ImpactProjection key={uploadResult?.analysis_id ?? 'demo'} waterData={waterData} energyData={energyData} dashData={dashData} uploadResult={uploadResult} />

          <div className="section-divider" />
          {!uploadResult && <InterventionSimulator waterData={waterData} energyData={energyData} dashData={dashData} />}

          <div className="section-divider" />
          <SustainabilityAchievements dashData={dashData} waterData={waterData} energyData={energyData} uploadResult={uploadResult} />

          <div className="section-divider" />
          {wasteResult?.items?.length > 0 && !uploadResult && <details className="glass-card p-4">
            <summary className="cursor-pointer">Material analysis execution record</summary>
            <ul>{wasteResult.items.flatMap((item, index) => item.intelligence.events.map((event, step) =>
              <li key={index + ':' + step}>{item.material} · {event.action.replaceAll('_', ' ')}
                {event.completed ? ' completed' : ' unavailable'}
                {event.provider ? ' · ' + [event.provider, event.model].filter(Boolean).join(' / ') : ''}
              </li>))}
            </ul>
          </details>}
          {uploadResult ? <section className="max-w-7xl mx-auto px-6 py-12 space-y-4" id="warroom">
            <h2 className="text-3xl font-black text-white">Agent War Room · analysis results</h2>
            <p>Objective: review submitted resource observations and prioritize documented investigations.</p>
            <ol>{uploadEvents.map((e,i) => <li key={i}>{e.agent} · {e.action}
              {e.provider ? ` · ${e.provider} / ${e.model}` : e.action === 'ranked_actions' ? ' · deterministic rationale' : ''}
            </li>)}</ol>
            {Array.isArray(uploadResult.war_room) && uploadResult.war_room.length
              ? uploadResult.war_room.map(agent => <p key={agent.agent}>{agent.agent} · {agent.status} · {agent.finding}</p>)
              : <p>Agent findings are unavailable for this analysis.</p>}
            {uploadResult.decision?.cross_resource_relationships?.map(link => <p key={`${link.zone}-${link.date}`}>
              {link.zone} · {link.date} · {link.basis} {link.limitation}
            </p>)}
            <a href="#action-plan" className="text-cyan-400">Review investigation and approval status</a>
            </section> : <><p>Simulated campus · demonstration replay</p><DemoAgentWarRoom wasteResult={wasteResult} /></>}

          <div className="section-divider" />
          <ActionPlan inventory={wasteResult} uploadedRecovery={uploadResult?.decision?.recovery_priorities} data={actionPlanData} selectedBuilding={selectedBuilding} analysisId={uploadResult?.analysis_id} />
        </div>
          </Suspense>
        </AnalysisErrorBoundary>
      )}

      <footer
        className="mt-20 py-14 text-center no-print"
        style={{ borderTop: '1px solid rgba(255,255,255,0.04)' }}
      >
        <div className="max-w-lg mx-auto px-6">
          <img
            src="/logo.jpeg" alt="RE:GEN AI"
            style={{
              width: 40, height: 40, borderRadius: 8, objectFit: 'cover',
              margin: '0 auto 14px', boxShadow: '0 0 16px rgba(0,255,136,0.22)',
            }}
          />
          <p className="font-black text-gradient-green mb-1" style={{ fontSize: 14 }}>
            RE:GEN AI
          </p>
          <p className="text-xs mb-6" style={{ color: '#94a3b8' }}>
            Sustainability Intelligence OS · Multi-Agent Resource Analysis Platform
          </p>
          <div className="h-px mb-6" style={{ background: 'rgba(255,255,255,0.04)' }} />
          <p className="text-xs leading-relaxed max-w-md mx-auto" style={{ color: '#94a3b8' }}>
            {showOperations
              ? 'Each facility and device shows its own data origin. '
              : showRecoveryWorkspace
              ? 'Recovery missions use the records your facility enters. '
              : uploadResult
              ? `Analysis derived from uploaded organizational data.`
              : 'Data is simulated for demonstration purposes. '}
            RE:GEN AI is a decision-support prototype — not professional regulatory, financial, or engineering advice.
            Designed for future integration with live IoT and building management systems.
          </p>
        </div>
      </footer>

      {toast && <Toast message={toast} onDone={() => setToast(null)} />}
    </div>
  )
}
