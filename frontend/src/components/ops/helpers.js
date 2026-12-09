import { useCallback, useEffect, useRef, useState } from 'react'
import { apiMessage, listHwDevicesWithHealth } from '../../opsApi'

/** Load data with explicit loading, error and retry states. `deps` re-run the loader. */
export function useAsync(loader, deps = []) {
  const [state, setState] = useState({ status: 'loading', data: null, error: null })
  const run = useRef(0)
  const load = useCallback(() => {
    const id = ++run.current
    setState(s => ({ status: 'loading', data: s.data, error: null }))
    Promise.resolve().then(loader).then(
      data => id === run.current && setState({ status: 'ready', data, error: null }),
      error => id === run.current && setState(s => ({ status: 'error', data: s.data, error: apiMessage(error), unauthorized: error?.response?.status === 401 })),
    )
  }, deps) // eslint-disable-line react-hooks/exhaustive-deps
  const cancel = useCallback(() => { run.current++ }, [])      // a request counter: later replies are ignored
  useEffect(() => { load(); return cancel }, [load, cancel])
  return { ...state, reload: load }
}

export const SEVERITY = { critical: '#ef4444', warning: '#eab308', info: '#38bdf8' }
export const fmtTime = value => (value ? new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '—')
export function ago(value, now = Date.now()) {
  if (!value) return 'never'
  const s = Math.max(0, Math.round((now - new Date(value).getTime()) / 1000))
  if (s < 90) return `${s}s ago`
  if (s < 5400) return `${Math.round(s / 60)} min ago`
  if (s < 129600) return `${Math.round(s / 3600)} h ago`
  return `${Math.round(s / 86400)} d ago`
}
export const num = (v, digits = 1) => (v == null ? '—' : Number(v).toLocaleString(undefined, { maximumFractionDigits: digits }))

/** Run a mutation with pending/error feedback. */
export function useAction() {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(null)
  const run = useCallback(async fn => {
    setPending(true); setError(null)
    try { return await fn() } catch (e) { setError(apiMessage(e)); return undefined } finally { setPending(false) }
  }, [])
  return { pending, error, run, clear: () => setError(null) }
}

export function rangeBounds(range, now = new Date()) {
  if (range.custom && range.start && range.end) {
    return { start: new Date(range.start + 'T00:00:00').toISOString(), end: new Date(new Date(range.end + 'T00:00:00').getTime() + 86400000).toISOString() }
  }
  const end = new Date(now)
  return { start: new Date(end.getTime() - (range.days || 1) * 86400000).toISOString(), end: end.toISOString() }
}

/** The hierarchy API nests zones under their parents; lists and pickers need every level. */
export function flatZones(zones, depth = 0) {
  return (zones || []).flatMap(z => [{ ...z, depth }, ...flatZones(z.children, depth + 1)])
}

export function useSiteDevices(siteId) {
  return useAsync(() => listHwDevicesWithHealth(siteId), [siteId])
}

/** Calendar date (YYYY-MM-DD) in the facility's time zone, `daysBack` days before now. */
export function siteDay(timeZone, daysBack = 0, now = Date.now()) {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone: timeZone || 'UTC', year: 'numeric', month: '2-digit', day: '2-digit' }).format(now)
  const day = new Date(parts + 'T00:00:00Z')
  day.setUTCDate(day.getUTCDate() - daysBack)
  return day.toISOString().slice(0, 10)
}
