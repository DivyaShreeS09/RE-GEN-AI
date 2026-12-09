// Frozen simulated scenario for the Demo Analysis Simulation Agent War Room.
// Captured from the original backend at commit 5539252 (GET /agent-war-room and POST /analyze/waste for 50 kg of coconut shell),
// so the demo keeps showing the same simulated campus whatever the live analysis endpoints return today.
// Simulated data: never used for uploaded analyses or for actual facility operations.

export const DEMO_AGENTS = [
  {
    "agent": "Waste-to-Wealth Agent",
    "icon": "♻️",
    "status": "standby",
    "finding": "Submit a waste type using the Waste Analyzer panel to activate this agent.",
    "confidence": null,
    "recommendation": "Use the Waste-to-Wealth Analyzer to identify recovery pathways.",
    "severity": "info"
  },
  {
    "agent": "Water Leakage Agent",
    "icon": "💧",
    "status": "active",
    "finding": "Detected 2 leakage event(s). 678.8L wasted. Severity: HIGH.",
    "confidence": 0.89,
    "recommendation": "Immediate physical inspection of night-flow pipes at anomalous locations.",
    "severity": "high",
    "key_metric": "678.8 L lost"
  },
  {
    "agent": "Energy Optimization Agent",
    "icon": "⚡",
    "status": "active",
    "finding": "Detected 2 after-hours waste event(s). 228.98 kWh wasted. Severity: CRITICAL.",
    "confidence": 0.91,
    "recommendation": "Immediate shutdown of non-essential AC and lighting in flagged zones.",
    "severity": "critical",
    "key_metric": "228.98 kWh wasted"
  },
  {
    "agent": "Pollution & Impact Agent",
    "icon": "🌿",
    "status": "active",
    "finding": "Total CO2 savings potential: 188.44 kg. Equivalent to 8.5 trees saved.",
    "confidence": 0.87,
    "recommendation": "Sustainability rating: Good (62/100).",
    "severity": "low",
    "key_metric": "188.44 kg CO2"
  },
  {
    "agent": "Decision Engine Agent",
    "icon": "🧠",
    "status": "active",
    "finding": "Ranked 2 priority actions. Top priority: Energy.",
    "confidence": 0.9,
    "recommendation": "Immediate shutdown of non-essential AC and lighting in flagged zones.",
    "severity": "medium",
    "key_metric": "₹1865.78 savings potential"
  },
  {
    "agent": "RE:GEN Score Agent",
    "icon": "🏆",
    "status": "active",
    "finding": "Current score: 30.5/100 (Poor). Post-action target: 48.3/100 (Moderate).",
    "confidence": 0.88,
    "recommendation": "Implementing all actions will improve score by +17.8 points.",
    "severity": "high",
    "key_metric": "30.5 → 48.3"
  },
  {
    "agent": "Report Agent",
    "icon": "📋",
    "status": "active",
    "finding": "Executive report generated. 2 immediate actions, 0 7-day actions.",
    "confidence": 0.95,
    "recommendation": "Download full sustainability action plan for campus administration.",
    "severity": "low",
    "key_metric": `Generated ${new Date().toISOString().slice(0, 10)}`
  }
]

export const DEMO_WASTE = {
  "agent": "Waste-to-Wealth Agent",
  "status": "analyzed",
  "waste_type": "coconut shell",
  "quantity_kg": 50.0,
  "recommended_pathway": "sell_or_process",
  "hidden_value_score": 72,
  "confidence": 0.92,
  "hazard_warning": false,
  "hazard_level": "none",
  "category": "Agricultural Waste"
}
