import { DEMO_WATER_RATE, DEMO_ENERGY_RATE, DEMO_GRID_FACTOR } from '../projectionRates'
import { useState, useMemo } from 'react'
import { Sliders, Droplets, Zap, Leaf, DollarSign, Sun, Flame, Database } from 'lucide-react'


export default function InterventionSimulator({ waterData, energyData, dashData, uploadResult }) {
  const WATER_COST = waterData?.tariff?.inr_per_unit ?? DEMO_WATER_RATE
  const ENERGY_COST = energyData?.tariff?.inr_per_unit ?? DEMO_ENERGY_RATE
  const CO2_KWH = (uploadResult?.impact || dashData?.impact_summary)?.factor_metadata?.energy?.factor ?? DEMO_GRID_FACTOR
  const isUploadMode     = !!uploadResult
  const analysisMeta     = uploadResult?.analysis_metadata || null
  const anomalyAvailable = !isUploadMode || (analysisMeta?.anomaly_detection_available !== false)

  // Demo and upload alike use only what the analysis returned.
  const wastedLiters     = waterData?.total_wasted_liters || 0
  const wastedKwh        = energyData?.total_wasted_kwh   || 0
  const totalConsumptionL = waterData?.total_consumption_liters || 0
  const totalConsumptionKwh = energyData?.total_consumption_kwh || 0
  const waterAnomalies   = waterData?.anomaly_events || []
  const energyAnomalies  = energyData?.anomaly_events || []
  const waterSeverity    = waterData?.severity || 'none'
  const energySeverity   = energyData?.severity || 'none'
  const baseScore        = dashData?.regen_score?.before_score ?? null

  const flaggedZones = events => [...new Set(events.map(e => e.location || e.zone).filter(Boolean))].join(' and ')
  const waterZones = flaggedZones(waterAnomalies)
  const energyZones = flaggedZones(energyAnomalies)

  // Evidence strings for each intervention
  const waterEvidence = waterAnomalies.length > 0
    ? `${wastedLiters.toFixed(0)} L anomalous flow detected across ${waterAnomalies.length} event(s). Severity: ${waterSeverity.toUpperCase()}.`
    : totalConsumptionL > 0
      ? `Water consumption ${totalConsumptionL.toLocaleString()} L (period total). Usage vs benchmark analysis available.`
      : null

  const energyEvidence = energyAnomalies.length > 0
    ? `${wastedKwh.toFixed(1)} kWh after-hours waste detected across ${energyAnomalies.length} event(s). Severity: ${energySeverity.toUpperCase()}.`
    : totalConsumptionKwh > 0
      ? `Energy consumption ${totalConsumptionKwh.toFixed(1)} kWh (period total). Benchmark comparison available.`
      : null

  // Build only evidence-supported interventions
  const INTERVENTIONS = useMemo(() => {
    const list = []

    // Fix Water Leakage — only if anomalies detected
    if (anomalyAvailable && wastedLiters > 0) {
      list.push({
        key: 'fixWater',
        icon: <Droplets className="w-4 h-4" />,
        label: 'Fix Water Leakage',
        evidence: waterEvidence || 'Water anomaly data not available',
        sub: waterZones ? `Inspect and repair the flagged flow in ${waterZones}` : 'Repair identified pipe anomaly locations',
        impact: `Assumes 85% of the flagged flow is recoverable: ~${(wastedLiters * 0.85).toFixed(0)} L per analysis window`,
        color: '#00e5ff',
        scoreGain: 6,
        energySaving: 0,
        waterSaving: wastedLiters * 0.85,
        financialGain: wastedLiters * 0.85 * WATER_COST,
      })
    }

    // Smart AC Scheduling — only if after-hours energy anomaly detected
    if (anomalyAvailable && wastedKwh > 0) {
      list.push({
        key: 'shutdownAC',
        icon: <Zap className="w-4 h-4" />,
        label: 'Smart AC Scheduling',
        evidence: energyEvidence || 'Energy anomaly data not available',
        sub: energyZones ? `Scheduled after-hours cutoff for ${energyZones}` : 'Automated after-hours cutoff for high-use zones',
        impact: `Assumes 80% of the flagged load is avoidable: ~${(wastedKwh * 0.80).toFixed(0)} kWh per analysis window`,
        color: '#eab308',
        scoreGain: 7,
        energySaving: wastedKwh * 0.80,
        waterSaving: 0,
        financialGain: wastedKwh * 0.80 * ENERGY_COST,
      })
    }

    // LED Retrofit — assumption-based, available if energy data exists
    if (totalConsumptionKwh > 0) {
      const ledSaving = totalConsumptionKwh * 0.22
      list.push({
        key: 'ledLights',
        icon: <span style={{ fontSize: 16 }}>💡</span>,
        label: 'Replace Lights with LEDs',
        evidence: `Total energy consumption: ${totalConsumptionKwh.toFixed(1)} kWh. The lighting share was not measured.`,
        sub: 'Retrofit common-area lighting',
        impact: `Ceiling if lighting were 22% of use and wholly avoided: ${ledSaving.toFixed(0)} kWh`,
        color: '#f59e0b',
        scoreGain: 5,
        energySaving: ledSaving,
        waterSaving: 0,
        financialGain: ledSaving * ENERGY_COST,
      })
    }

    // Waste Segregation — available if waste data or as best-practice
    if (!isUploadMode) list.push({
      key: 'segregation',
      icon: <Leaf className="w-4 h-4" />,
      label: 'Waste Segregation Programme',
      evidence: 'Best-practice recommendation: segregating organic, dry and recyclable streams. No waste data was analysed.',
      sub: 'Separate organic, dry, and recyclable waste streams',
      impact: 'No value estimated without waste quantities',
      color: '#00ff88',
      scoreGain: 4,
      energySaving: 0,
      waterSaving: 0,
      financialGain: 0,
    })

    // Solar — a strategic scenario, not anomaly-based
    if (totalConsumptionKwh > 0) list.push({
      key: 'solar',
      icon: <Sun className="w-4 h-4" />,
      label: 'Install Rooftop Solar',
      evidence: `Total energy consumption ${totalConsumptionKwh.toFixed(1)} kWh. Roof area and irradiance were not assessed.`,
      sub: 'Scenario: solar supplies 40% of grid energy',
      impact: `Under that assumption: ${(totalConsumptionKwh * 0.40).toFixed(0)} kWh per analysis window`,
      color: '#a78bfa',
      scoreGain: 9,
      energySaving: totalConsumptionKwh * 0.40,
      waterSaving: 0,
      financialGain: totalConsumptionKwh * 0.40 * ENERGY_COST,
    })

    // Compost — always a best-practice recommendation
    if (!isUploadMode) list.push({
      key: 'compost',
      icon: <Flame className="w-4 h-4" />,
      label: 'Compost Organic Waste',
      evidence: 'Best-practice recommendation. No waste quantity or composition data was provided.',
      sub: 'On-site composting for organic waste streams',
      impact: 'No value estimated without waste quantities',
      color: '#22c55e',
      scoreGain: 3,
      energySaving: 0,
      waterSaving: 0,
      financialGain: 0,
    })

    // If Level 1/2 upload: add "Upgrade Data Resolution" as a priority intervention
    if (isUploadMode && !anomalyAvailable) {
      list.unshift({
        key: 'upgradeData',
        icon: <Database className="w-4 h-4" />,
        label: 'Upgrade Data Resolution',
        evidence: `Current data level: ${analysisMeta?.overall_label || 'Basic Assessment'}. Hourly time-series data would unlock leak detection, after-hours energy analysis, and zone-level risk mapping.`,
        sub: 'Provide hourly CSV exports from smart meters or BMS for Level 3 analysis',
        impact: 'Unlocks: Leak Detection · Anomaly Events · Zone Heatmap · Predictive Maintenance',
        color: '#00b4ff',
        scoreGain: 0,
        energySaving: 0,
        waterSaving: 0,
        financialGain: 0,
      })
    }

    return list
  }, [isUploadMode, anomalyAvailable, wastedLiters, wastedKwh, totalConsumptionKwh, waterEvidence, energyEvidence, waterZones, energyZones, analysisMeta, WATER_COST, ENERGY_COST])

  const initialToggles = useMemo(() =>
    Object.fromEntries(INTERVENTIONS.map(i => [i.key, false])),
  [INTERVENTIONS])

  const [toggles, setToggles] = useState(initialToggles)
  const toggle = (key) => setToggles(t => ({ ...t, [key]: !t[key] }))

  const waterSaved     = INTERVENTIONS.filter(i => toggles[i.key]).reduce((s, i) => s + (i.waterSaving || 0), 0)
  const energySaved    = INTERVENTIONS.filter(i => toggles[i.key]).reduce((s, i) => s + (i.energySaving || 0), 0)
  const co2Saved       = energySaved * CO2_KWH
  const totalFinancial = INTERVENTIONS.filter(i => toggles[i.key]).reduce((s, i) => s + (i.financialGain || 0), 0)
  const scoreGain      = INTERVENTIONS.filter(i => toggles[i.key]).reduce((s, i) => s + (i.scoreGain || 0), 0)
  const projectedScore = baseScore === null ? null : Math.min(100, baseScore + scoreGain)
  const activeCount    = INTERVENTIONS.filter(i => toggles[i.key]).length

  return (
    <section className="px-6 py-16 max-w-7xl mx-auto" id="simulator">
      <div className="mb-8">
        <h2 className="text-3xl font-black text-white mb-2">
          Intervention <span className="text-gradient-purple">Simulator</span>
        </h2>
        <p className="text-slate-400 text-sm">
          {isUploadMode
            ? `Interventions are generated from evidence found in your uploaded data. ${!anomalyAvailable ? 'Some interventions are best-practice recommendations because anomaly detection was unavailable at this data resolution.' : 'Anomaly-based interventions reference actual detected events.'} All financial projections are estimates.`
            : 'Interventions are generated from the simulated 7-day demo analysis. Toggle each to model projected impact on RE:GEN Score, resource savings, CO₂ reduction, and estimated financial gain. All calculations are estimates.'}
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Intervention toggles */}
        <div className="lg:col-span-2 space-y-3">
          {INTERVENTIONS.map(({ key, icon, label, evidence, sub, impact, color, scoreGain: sg }) => (
            <button key={key} onClick={() => toggle(key)}
              className={`w-full text-left toggle-btn ${toggles[key] ? 'active' : ''}`}
              style={toggles[key] ? { borderColor: color + '60', background: color + '0f', color } : {}}>
              <div className="flex items-center gap-3 flex-1">
                <div className="p-2 rounded-lg flex-shrink-0"
                  style={{ background: toggles[key] ? color + '20' : 'rgba(30,41,59,0.6)' }}>
                  <span style={{ color: toggles[key] ? color : '#64748b' }}>
                    {icon}
                  </span>
                </div>
                <div className="flex-1 min-w-0">
                  <p className="font-bold text-sm" style={{ color: toggles[key] ? color : '#cbd5e1' }}>
                    {label}
                  </p>
                  <p className="text-xs mt-0.5" style={{ color: toggles[key] ? color + 'cc' : '#475569' }}>
                    {sub}
                  </p>
                  {/* Evidence field */}
                  <p className="text-xs mt-1 leading-relaxed" style={{ color: toggles[key] ? 'rgba(148,163,184,0.8)' : '#374151' }}>
                    <span style={{ color: toggles[key] ? color + '99' : '#4b5563', fontWeight: 600 }}>Evidence: </span>
                    {evidence}
                  </p>
                  <p className="text-xs mt-1 font-medium" style={{ color: toggles[key] ? '#94a3b8' : '#334155' }}>
                    → {impact}
                  </p>
                </div>
                <div className="flex flex-col items-end gap-1 flex-shrink-0">
                  <div className="w-10 h-5 rounded-full transition-all duration-300 relative"
                    style={{ background: toggles[key] ? color + '80' : '#334155' }}>
                    <div className={`absolute top-0.5 w-4 h-4 rounded-full transition-all duration-300 ${
                      toggles[key] ? 'translate-x-5' : 'translate-x-0.5'
                    }`} style={{ background: toggles[key] ? color : '#4b5563' }} />
                  </div>
                  {sg > 0 && (
                    <span className="text-xs font-bold" style={{ color: toggles[key] ? color : '#334155' }}>
                      +{sg} pts
                    </span>
                  )}
                </div>
              </div>
            </button>
          ))}

          {activeCount === 0 && (
            <p className="text-xs text-slate-600 text-center pt-2">
              Toggle interventions above to model their projected impact
            </p>
          )}
        </div>

        {/* Live results panel */}
        <div className="space-y-4">
          <div className="glass-card p-5">
            <div className="flex items-center gap-2 mb-4">
              <Sliders className="w-4 h-4 text-cyan-400" />
              <h3 className="text-xs font-bold text-cyan-400 uppercase tracking-widest">Projected Impact</h3>
            </div>

            {/* RE:GEN Score */}
            <div className="text-center mb-5 p-4 rounded-xl" style={{
              background: 'rgba(0,255,136,0.04)', border: '1px solid rgba(0,255,136,0.15)',
            }}>
              <p className="text-xs text-slate-500 mb-1">RE:GEN Score</p>
              <div className="flex items-baseline justify-center gap-2">
                <span className="text-2xl font-black text-red-400">{baseScore ?? 'Unavailable'}</span>
                <span className="text-slate-500">→</span>
                <span className={`text-3xl font-black transition-all duration-500 ${
                  projectedScore > baseScore ? 'text-green-400' : 'text-slate-400'
                }`}>{projectedScore ?? 'Unavailable'}</span>
              </div>
              {scoreGain > 0 && (
                <span className="text-xs text-green-400 font-bold mt-1 inline-block">
                  +{scoreGain} pts from {activeCount} intervention{activeCount > 1 ? 's' : ''}
                </span>
              )}
            </div>

            {/* Metric rows */}
            <div className="space-y-3">
              {[
                { icon: <Droplets className="w-3 h-3 text-cyan-400" />, label: 'Water saved',
                  val: waterSaved > 0 ? `${waterSaved.toFixed(0)} L` : '—', active: waterSaved > 0, color: 'text-cyan-400' },
                { icon: <Zap className="w-3 h-3 text-yellow-400" />, label: 'Energy saved',
                  val: energySaved > 0 ? `${energySaved.toFixed(1)} kWh` : '—', active: energySaved > 0, color: 'text-yellow-400' },
                { icon: <Leaf className="w-3 h-3 text-green-400" />, label: 'CO₂ reduction',
                  val: co2Saved > 0 ? `${co2Saved.toFixed(1)} kg` : '—', active: co2Saved > 0, color: 'text-green-400' },
                { icon: <DollarSign className="w-3 h-3 text-green-400" />, label: 'Financial gain (est.)',
                  val: totalFinancial > 0 ? `₹${totalFinancial.toFixed(0)}` : '—', active: totalFinancial > 0, color: 'text-green-400' },
              ].map((row, i) => (
                <div key={i} className="flex justify-between items-center py-2 border-b last:border-0"
                  style={{ borderColor: 'rgba(255,255,255,0.05)' }}>
                  <div className="flex items-center gap-2 text-xs text-slate-400">
                    {row.icon} {row.label}
                  </div>
                  <span className={`text-xs font-bold ${row.active ? row.color : 'text-slate-600'}`}>
                    {row.val}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="p-3 rounded-lg text-xs text-slate-600 leading-relaxed"
            style={{ background: 'rgba(15,23,42,0.4)', border: '1px solid rgba(255,255,255,0.04)' }}>
            All projections are estimates built on the stated assumptions. Score points are illustrative weights set by this
            simulator, not results of the RE:GEN Score formula. Actual results depend on site conditions and implementation.
          </div>
        </div>
      </div>
    </section>
  )
}
