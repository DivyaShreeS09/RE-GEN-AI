// Operational platform API (facility configuration, monitoring, maintenance, reporting). Server enforces all permissions.
import { http } from './api'

const get = (path, params) => http.get(path, { params }).then(r => r.data)
const post = (path, body = {}) => http.post(path, body).then(r => r.data)
const enc = encodeURIComponent

// Organization onboarding (needs a verified sign-in, not an organization)
export const getOnboarding = () => get('/v1/onboarding')
export const createOrganization = name => post('/v1/organizations', { name })

// Facilities
export const listSites = () => get('/v1/sites')
export const getSite = id => get(`/v1/sites/${enc(id)}`)
export const listTemplates = () => get('/v1/facility-templates')
export const saveTemplate = body => post('/v1/facility-templates', body)
export const createSite = body => post('/v1/sites', body)
export const updateSiteConfig = (id, body) => post(`/v1/sites/${enc(id)}/config`, body)
export const siteHierarchy = id => get(`/v1/sites/${enc(id)}/hierarchy`)
export const createZone = (id, body) => post(`/v1/sites/${enc(id)}/zones`, body)
export const setZoneLayout = (zoneId, layout) => post(`/v1/zones/${enc(zoneId)}/layout`, { layout })
export const createAsset = (id, body) => post(`/v1/sites/${enc(id)}/assets`, body)
export const listAssets = id => get(`/v1/sites/${enc(id)}/assets`)
export const recordMaintenance = (assetId, body) => post(`/v1/assets/${enc(assetId)}/maintenance`, body)

// Hardware
export const hardwareInterface = () => get('/v1/interface')
export const listHwDevices = siteId => get('/v1/devices', { site_id: siteId })
export const listHwDevicesWithHealth = siteId => get('/v1/devices', { site_id: siteId, include_health: true, limit: 500 })
export const createHwDevice = body => post('/v1/devices', body)
export const reissueEnrollment = id => post(`/v1/devices/${enc(id)}/enrollment`)
export const rotateDevice = (id, body = {}) => post(`/v1/devices/${enc(id)}/rotate`, body)
export const revokeDevice = (id, body) => post(`/v1/devices/${enc(id)}/revoke`, body)
export const addCalibration = (id, body) => post(`/v1/devices/${enc(id)}/calibrations`, body)
export const deviceHealth = id => get(`/v1/devices/${enc(id)}/health`)
export const deviceAggregates = (id, params) => get(`/v1/devices/${enc(id)}/aggregates`, params)
export const deviceObservations = (id, params) => get(`/v1/devices/${enc(id)}/observations`, params)

// Intelligence and reports
export const siteIntelligence = (id, params) => get(`/v1/sites/${enc(id)}/intelligence`, params)
export const explainIntelligence = (id, consent = false) =>
  http.get(`/v1/sites/${enc(id)}/intelligence/explain`, consent ? { headers: { 'X-AI-Consent': 'yes' } } : {}).then(r => r.data)
export const siteAnalysis = id => get(`/v1/sites/${enc(id)}/analysis`)
export const siteReport = (id, params) => get(`/v1/sites/${enc(id)}/report`, params)
export const requestReportJob = (id, body) => post(`/v1/sites/${enc(id)}/report-jobs`, body)
export const listReportJobs = id => get(`/v1/sites/${enc(id)}/report-jobs`)
export const downloadReportJob = id => get(`/v1/report-jobs/${enc(id)}/result`)

// Facility views of the shared analysis
export const lossMap = id => get(`/v1/sites/${enc(id)}/loss-map`)
export const siteScore = id => get(`/v1/sites/${enc(id)}/score`)
export const siteProjections = (id, params) => get(`/v1/sites/${enc(id)}/projections`, params)
export const siteBenchmark = (id, params) => get(`/v1/sites/${enc(id)}/benchmark`, params)
export const siteWasteView = id => get(`/v1/sites/${enc(id)}/waste-recovery-view`)
export const actionPlan = id => get(`/v1/sites/${enc(id)}/action-plan`)
export const listInvestigations = id => get(`/v1/sites/${enc(id)}/investigations`)
export const startInvestigation = (id, body) => post(`/v1/sites/${enc(id)}/investigations`, body)
export const runInvestigation = (id, version) => post(`/analysis-missions/${enc(id)}/execute`, { version })
export const stepInvestigation = (id, body) => post(`/analysis-missions/${enc(id)}/steps`, body)
export const createRecoveryMission = body => post('/missions', body)
export const readRecoveryMission = id => get(`/missions/${enc(id)}`)

// Monitoring
export const listAlerts = params => get('/v1/monitoring/alerts', params)
export const getAlert = id => get(`/v1/monitoring/alerts/${enc(id)}`)
export const alertAction = (id, action, body = {}) => post(`/v1/monitoring/alerts/${enc(id)}/${action}`, body)
export const listNotifications = params => get('/v1/monitoring/notifications', params)
export const markNotificationRead = id => post(`/v1/monitoring/notifications/${enc(id)}/read`)
export const monitoringHealth = () => get('/v1/monitoring/health')
export const getMonitorConfig = id => get(`/v1/monitoring/sites/${enc(id)}`)
export const setMonitorConfig = (id, body) => post(`/v1/monitoring/sites/${enc(id)}`, body)
export const runMonitoring = id => post(`/v1/monitoring/sites/${enc(id)}/run`)
export const listChannels = () => get('/v1/monitoring/channels')
export const createChannel = body => post('/v1/monitoring/channels', body)
export const deleteChannel = id => http.delete(`/v1/monitoring/channels/${enc(id)}`).then(r => r.data)

// Maintenance, outcomes, waste recovery
export const listWorkOrders = params => get('/v1/work-orders', params)
export const getWorkOrder = id => get(`/v1/work-orders/${enc(id)}`)
export const createWorkOrder = body => post('/v1/work-orders', body)
export const workOrderAction = (id, action, body) => post(`/v1/work-orders/${enc(id)}/${action}`, body)
export const siteOutcomes = id => get(`/v1/sites/${enc(id)}/outcomes`)
export const addProjection = body => post('/v1/outcomes', body)
export const listRecoveries = siteId => get('/v1/waste-recoveries', { site_id: siteId })
export const planRecovery = body => post('/v1/waste-recoveries', body)
export const verifyRecovery = (id, body) => post(`/v1/waste-recoveries/${enc(id)}/verify`, body)
export const controlPolicy = () => get('/v1/control-policy')

export const apiMessage = error => {
  const detail = error?.response?.data?.detail
  if (Array.isArray(detail)) return detail.map(d => `${(d.loc || []).slice(1).join('.')}: ${d.msg}`).join('; ')
  return detail || error?.message || 'Request failed.'
}
