/** One status vocabulary for every twin view. `fill` is the opacity of a box top. */
export const TONES = {
  critical: { color: '#ef4444', fill: 0.55, label: 'Critical alert' },
  warning: { color: '#eab308', fill: 0.5, label: 'Warning' },
  reporting: { color: '#22c55e', fill: 0.4, label: 'Sensors reporting' },
  silent: { color: '#a78bfa', fill: 0.38, label: 'A sensor is not reporting' },
  none: { color: '#64748b', fill: 0.18, label: 'No sensor' },
}

const RANK = ['none', 'reporting', 'silent', 'warning', 'critical']
export const worst = tones => tones.reduce((a, b) => (RANK.indexOf(b) > RANK.indexOf(a) ? b : a), 'none')
