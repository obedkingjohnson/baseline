export type Severity = 'critical' | 'warning' | 'passed' | 'info'

export interface Client {
  id: string
  name: string
  industry: string
  status: 'active' | 'inactive'
  businessUnits: number
  systemGroups: number
  assetCount: number
  healthScore: number
  lastCheck: string
  contact: string
  email: string
}

export interface Asset {
  id: string
  name: string
  type: 'server' | 'network' | 'database' | 'application' | 'storage'
  status: 'healthy' | 'warning' | 'critical' | 'offline'
  clientId: string
  clientName: string
  healthScore: number
  ipAddress: string
  os: string
  lastCheck: string
  location: string
}

export interface Alert {
  id: string
  title: string
  severity: Severity
  asset: string
  assetId: string
  clientId: string
  clientName: string
  status: 'open' | 'acknowledged' | 'resolved' | 'escalated'
  createdAt: string
  resolvedAt?: string
  assignedTo?: string
  description: string
}

export interface AuditLog {
  id: string
  user: string
  userId: string
  action: string
  resource: string
  resourceType: string
  timestamp: string
  ipAddress: string
  status: 'success' | 'failure'
  details?: string
}

export interface UserAccount {
  id: string
  name: string
  email: string
  role: string
  status: 'active' | 'inactive' | 'pending'
  clientId?: string
  clientName?: string
  lastLogin: string
  createdAt: string
}

export interface Script {
  id: string
  name: string
  language: 'PowerShell' | 'Python' | 'Bash'
  version: string
  status: 'active' | 'deprecated' | 'draft'
  lastModified: string
  author: string
  description: string
}

export interface Report {
  id: string
  title: string
  type: 'health' | 'security' | 'compliance' | 'custom'
  status: 'draft' | 'generated' | 'scheduled'
  createdAt: string
  generatedAt?: string
  clientId?: string
  clientName?: string
  author: string
  format: 'PDF' | 'CSV' | 'HTML'
}

export interface HealthCheck {
  id: string
  assetId: string
  assetName: string
  checkType: string
  status: Severity
  score: number
  details: string
  timestamp: string
}

// ─── Clients ───────────────────────────────────────────────────────

export const clients: Client[] = [
  { id: 'client-1', name: 'Acme Corporation', industry: 'Manufacturing', status: 'active', businessUnits: 3, systemGroups: 12, assetCount: 87, healthScore: 92, lastCheck: '2025-05-22T10:30:00Z', contact: 'John Smith', email: 'john@acme.com' },
  { id: 'client-2', name: 'TechVenture Inc', industry: 'Technology', status: 'active', businessUnits: 2, systemGroups: 8, assetCount: 64, healthScore: 88, lastCheck: '2025-05-22T09:15:00Z', contact: 'Lisa Wang', email: 'lisa@techventure.io' },
  { id: 'client-3', name: 'Global Finance Ltd', industry: 'Finance', status: 'active', businessUnits: 5, systemGroups: 20, assetCount: 156, healthScore: 95, lastCheck: '2025-05-22T11:00:00Z', contact: 'Robert Chen', email: 'robert@gfl.com' },
  { id: 'client-4', name: 'HealthFirst Systems', industry: 'Healthcare', status: 'active', businessUnits: 4, systemGroups: 15, assetCount: 112, healthScore: 78, lastCheck: '2025-05-22T08:45:00Z', contact: 'Dr. Sarah Miller', email: 'sarah@healthfirst.org' },
  { id: 'client-5', name: 'EduSmart Academy', industry: 'Education', status: 'inactive', businessUnits: 2, systemGroups: 6, assetCount: 43, healthScore: 65, lastCheck: '2025-05-21T16:20:00Z', contact: 'David Park', email: 'david@edusmart.edu' },
  { id: 'client-6', name: 'RetailMax Group', industry: 'Retail', status: 'active', businessUnits: 6, systemGroups: 25, assetCount: 203, healthScore: 84, lastCheck: '2025-05-22T10:00:00Z', contact: 'Amanda Foster', email: 'amanda@retailmax.com' },
]

// ─── Assets ────────────────────────────────────────────────────────

export const assets: Asset[] = [
  { id: 'asset-1', name: 'WEB-PROD-01', type: 'server', status: 'healthy', clientId: 'client-1', clientName: 'Acme Corporation', healthScore: 96, ipAddress: '192.168.1.10', os: 'Ubuntu 22.04 LTS', lastCheck: '2025-05-22T10:30:00Z', location: 'US-East Datacenter' },
  { id: 'asset-2', name: 'DB-PRIMARY', type: 'database', status: 'healthy', clientId: 'client-1', clientName: 'Acme Corporation', healthScore: 94, ipAddress: '192.168.1.20', os: 'RHEL 9.0', lastCheck: '2025-05-22T10:28:00Z', location: 'US-East Datacenter' },
  { id: 'asset-3', name: 'APP-SERVER-03', type: 'application', status: 'warning', clientId: 'client-1', clientName: 'Acme Corporation', healthScore: 72, ipAddress: '192.168.1.35', os: 'Windows Server 2022', lastCheck: '2025-05-22T10:25:00Z', location: 'US-West Datacenter' },
  { id: 'asset-4', name: 'SW-CORE-01', type: 'network', status: 'healthy', clientId: 'client-2', clientName: 'TechVenture Inc', healthScore: 98, ipAddress: '10.0.0.1', os: 'Cisco IOS-XE', lastCheck: '2025-05-22T09:15:00Z', location: 'HQ Network Room' },
  { id: 'asset-5', name: 'STORAGE-NAS-01', type: 'storage', status: 'critical', clientId: 'client-2', clientName: 'TechVenture Inc', healthScore: 42, ipAddress: '10.0.0.50', os: 'TrueNAS SCALE', lastCheck: '2025-05-22T09:10:00Z', location: 'HQ Server Room' },
  { id: 'asset-6', name: 'FIN-DB-CLUSTER', type: 'database', status: 'healthy', clientId: 'client-3', clientName: 'Global Finance Ltd', healthScore: 97, ipAddress: '172.16.0.10', os: 'Oracle Linux 8', lastCheck: '2025-05-22T11:00:00Z', location: 'London DC' },
  { id: 'asset-7', name: 'WEB-FRONTEND-02', type: 'server', status: 'warning', clientId: 'client-3', clientName: 'Global Finance Ltd', healthScore: 68, ipAddress: '172.16.0.25', os: 'Ubuntu 22.04 LTS', lastCheck: '2025-05-22T10:55:00Z', location: 'London DC' },
  { id: 'asset-8', name: 'HIS-MAIN', type: 'application', status: 'critical', clientId: 'client-4', clientName: 'HealthFirst Systems', healthScore: 38, ipAddress: '192.168.50.5', os: 'Windows Server 2019', lastCheck: '2025-05-22T08:45:00Z', location: 'Hospital Site A' },
  { id: 'asset-9', name: 'PACS-SERVER', type: 'storage', status: 'healthy', clientId: 'client-4', clientName: 'HealthFirst Systems', healthScore: 91, ipAddress: '192.168.50.15', os: 'Ubuntu 20.04 LTS', lastCheck: '2025-05-22T08:40:00Z', location: 'Hospital Site A' },
  { id: 'asset-10', name: 'RETAIL-EDGE-01', type: 'network', status: 'offline', clientId: 'client-6', clientName: 'RetailMax Group', healthScore: 0, ipAddress: '10.20.0.1', os: 'EdgeOS', lastCheck: '2025-05-21T22:00:00Z', location: 'Store #1023' },
  { id: 'asset-11', name: 'POS-SERVER-CENTRAL', type: 'server', status: 'healthy', clientId: 'client-6', clientName: 'RetailMax Group', healthScore: 93, ipAddress: '10.20.0.10', os: 'Windows Server 2022', lastCheck: '2025-05-22T10:00:00Z', location: 'Central Office' },
  { id: 'asset-12', name: 'BACKUP-ARRAY', type: 'storage', status: 'warning', clientId: 'client-6', clientName: 'RetailMax Group', healthScore: 74, ipAddress: '10.20.0.30', os: 'TrueNAS CORE', lastCheck: '2025-05-22T09:50:00Z', location: 'Central Office' },
]

// ─── Alerts ────────────────────────────────────────────────────────

export const alerts: Alert[] = [
  { id: 'alert-1', title: 'Storage capacity exceeding 90%', severity: 'critical', asset: 'STORAGE-NAS-01', assetId: 'asset-5', clientId: 'client-2', clientName: 'TechVenture Inc', status: 'open', createdAt: '2025-05-22T06:30:00Z', description: 'Storage volume /data has reached 94% capacity. Immediate action required to prevent service disruption.' },
  { id: 'alert-2', title: 'HIS-MAIN application service down', severity: 'critical', asset: 'HIS-MAIN', assetId: 'asset-8', clientId: 'client-4', clientName: 'HealthFirst Systems', status: 'acknowledged', createdAt: '2025-05-22T05:15:00Z', assignedTo: 'Mike Ross', description: 'Critical healthcare application is unresponsive. Failover to secondary instance has been triggered automatically.' },
  { id: 'alert-3', title: 'CPU utilization sustained above 85%', severity: 'warning', asset: 'APP-SERVER-03', assetId: 'asset-3', clientId: 'client-1', clientName: 'Acme Corporation', status: 'open', createdAt: '2025-05-22T08:00:00Z', description: 'CPU usage has been consistently above 85% for over 30 minutes. Recommend investigating process load.' },
  { id: 'alert-4', title: 'SSL certificate expiring in 7 days', severity: 'warning', asset: 'WEB-FRONTEND-02', assetId: 'asset-7', clientId: 'client-3', clientName: 'Global Finance Ltd', status: 'open', createdAt: '2025-05-22T07:00:00Z', description: 'TLS certificate for web portal expires in 7 days. Schedule renewal to avoid service interruption.' },
  { id: 'alert-5', title: 'Network device unreachable', severity: 'critical', asset: 'RETAIL-EDGE-01', assetId: 'asset-10', clientId: 'client-6', clientName: 'RetailMax Group', status: 'escalated', createdAt: '2025-05-21T22:00:00Z', assignedTo: 'Sarah Chen', description: 'Edge network device at retail location Store #1023 has been unreachable for over 12 hours.' },
  { id: 'alert-6', title: 'Backup failure - last 2 attempts', severity: 'warning', asset: 'BACKUP-ARRAY', assetId: 'asset-12', clientId: 'client-6', clientName: 'RetailMax Group', status: 'acknowledged', createdAt: '2025-05-21T18:00:00Z', assignedTo: 'Alex Morgan', description: 'Scheduled backup jobs have failed for two consecutive cycles. Storage subsystem showing degraded performance.' },
  { id: 'alert-7', title: 'Memory pressure detected', severity: 'info', asset: 'WEB-PROD-01', assetId: 'asset-1', clientId: 'client-1', clientName: 'Acme Corporation', status: 'resolved', createdAt: '2025-05-21T14:00:00Z', resolvedAt: '2025-05-21T15:30:00Z', description: 'Memory usage briefly exceeded 80% during scheduled batch processing. Self-resolved after completion.' },
  { id: 'alert-8', title: 'Firmware update available', severity: 'info', asset: 'SW-CORE-01', assetId: 'asset-4', clientId: 'client-2', clientName: 'TechVenture Inc', status: 'open', createdAt: '2025-05-22T04:00:00Z', description: 'New firmware version 17.9.4 available for core switch. Contains security patches.' },
]

// ─── Audit Logs ────────────────────────────────────────────────────

export const auditLogs: AuditLog[] = [
  { id: 'log-1', user: 'Alex Morgan', userId: '1', action: 'LOGIN', resource: 'Baseline', resourceType: 'system', timestamp: '2025-05-22T10:00:00Z', ipAddress: '203.0.113.45', status: 'success' },
  { id: 'log-2', user: 'Sarah Chen', userId: '2', action: 'UPDATE', resource: 'Client: Acme Corporation', resourceType: 'client', timestamp: '2025-05-22T09:45:00Z', ipAddress: '198.51.100.22', status: 'success', details: 'Updated threshold settings for CPU alert' },
  { id: 'log-3', user: 'Mike Ross', userId: '3', action: 'ACKNOWLEDGE', resource: 'Alert: alert-2', resourceType: 'alert', timestamp: '2025-05-22T05:20:00Z', ipAddress: '192.168.1.100', status: 'success', details: 'Acknowledged critical HIS alert' },
  { id: 'log-4', user: 'Emily Zhang', userId: '4', action: 'VIEW', resource: 'Report: Monthly Health Summary', resourceType: 'report', timestamp: '2025-05-22T08:30:00Z', ipAddress: '203.0.113.67', status: 'success' },
  { id: 'log-5', user: 'Unknown', userId: '0', action: 'LOGIN', resource: 'Baseline', resourceType: 'system', timestamp: '2025-05-22T03:15:00Z', ipAddress: '185.220.101.42', status: 'failure', details: 'Invalid credentials - 3 failed attempts' },
  { id: 'log-6', user: 'Alex Morgan', userId: '1', action: 'CREATE', resource: 'User: tom@acme.com', resourceType: 'user', timestamp: '2025-05-21T16:00:00Z', ipAddress: '203.0.113.45', status: 'success' },
  { id: 'log-7', user: 'James Wilson', userId: '5', action: 'EXPORT', resource: 'Audit Logs Q2 2025', resourceType: 'audit', timestamp: '2025-05-21T14:30:00Z', ipAddress: '198.51.100.15', status: 'success' },
  { id: 'log-8', user: 'Sarah Chen', userId: '2', action: 'DELETE', resource: 'Script: legacy-check.ps1', resourceType: 'script', timestamp: '2025-05-21T11:00:00Z', ipAddress: '198.51.100.22', status: 'success' },
]

// ─── Users ─────────────────────────────────────────────────────────

export const users: UserAccount[] = [
  { id: '1', name: 'Alex Morgan', email: 'admin@baseline.local', role: 'Platform Admin', status: 'active', lastLogin: '2025-05-22T10:00:00Z', createdAt: '2024-01-15T00:00:00Z' },
  { id: '2', name: 'Sarah Chen', email: 'client@baseline.local', role: 'Client Admin', status: 'active', clientId: 'client-1', clientName: 'Acme Corporation', lastLogin: '2025-05-22T09:30:00Z', createdAt: '2024-02-20T00:00:00Z' },
  { id: '3', name: 'Mike Ross', email: 'operator@baseline.local', role: 'Operator', status: 'active', lastLogin: '2025-05-22T05:15:00Z', createdAt: '2024-03-10T00:00:00Z' },
  { id: '4', name: 'Emily Zhang', email: 'viewer@baseline.local', role: 'Read-Only Viewer', status: 'active', lastLogin: '2025-05-22T08:30:00Z', createdAt: '2024-04-05T00:00:00Z' },
  { id: '5', name: 'James Wilson', email: 'auditor@baseline.local', role: 'Auditor', status: 'active', lastLogin: '2025-05-21T14:30:00Z', createdAt: '2024-05-01T00:00:00Z' },
  { id: '6', name: 'Tom Bradley', email: 'tom@acme.com', role: 'Operator', status: 'pending', clientId: 'client-1', clientName: 'Acme Corporation', lastLogin: '-', createdAt: '2025-05-21T16:00:00Z' },
]

// ─── Scripts ───────────────────────────────────────────────────────

export const scripts: Script[] = [
  { id: 'script-1', name: 'disk-health-check', language: 'PowerShell', version: '2.3.1', status: 'active', lastModified: '2025-05-20T14:00:00Z', author: 'Alex Morgan', description: 'Comprehensive disk health assessment including SMART data analysis' },
  { id: 'script-2', name: 'network-latency-monitor', language: 'Python', version: '1.5.0', status: 'active', lastModified: '2025-05-18T10:30:00Z', author: 'Mike Ross', description: 'Continuous network latency monitoring with alerting thresholds' },
  { id: 'script-3', name: 'ssl-cert-validator', language: 'Bash', version: '3.0.2', status: 'active', lastModified: '2025-05-15T09:00:00Z', author: 'Sarah Chen', description: 'SSL/TLS certificate validation and expiration tracking' },
  { id: 'script-4', name: 'backup-verification', language: 'PowerShell', version: '1.2.0', status: 'active', lastModified: '2025-05-10T16:00:00Z', author: 'Alex Morgan', description: 'Automated backup integrity verification and reporting' },
  { id: 'script-5', name: 'memory-leak-detector', language: 'Python', version: '0.9.5', status: 'draft', lastModified: '2025-05-19T11:00:00Z', author: 'Mike Ross', description: 'Application memory leak detection via process monitoring' },
  { id: 'script-6', name: 'legacy-system-check', language: 'PowerShell', version: '1.0.0', status: 'deprecated', lastModified: '2024-12-01T00:00:00Z', author: 'Alex Morgan', description: 'Legacy system compatibility check - superseded by v2 scripts' },
]

// ─── Reports ───────────────────────────────────────────────────────

export const reports: Report[] = [
  { id: 'report-1', title: 'Monthly Infrastructure Health Summary', type: 'health', status: 'generated', createdAt: '2025-05-01T00:00:00Z', generatedAt: '2025-05-01T06:00:00Z', clientId: 'client-1', clientName: 'Acme Corporation', author: 'Alex Morgan', format: 'PDF' },
  { id: 'report-2', title: 'Q2 Security Compliance Assessment', type: 'compliance', status: 'generated', createdAt: '2025-04-01T00:00:00Z', generatedAt: '2025-04-05T10:00:00Z', author: 'James Wilson', format: 'PDF' },
  { id: 'report-3', title: 'Client Health Comparison Dashboard', type: 'health', status: 'draft', createdAt: '2025-05-20T12:00:00Z', author: 'Emily Zhang', format: 'HTML' },
  { id: 'report-4', title: 'Vulnerability Scan Results', type: 'security', status: 'generated', createdAt: '2025-05-15T00:00:00Z', generatedAt: '2025-05-15T08:00:00Z', clientId: 'client-3', clientName: 'Global Finance Ltd', author: 'Alex Morgan', format: 'PDF' },
  { id: 'report-5', title: 'Weekly Alert Trends Analysis', type: 'custom', status: 'scheduled', createdAt: '2025-05-22T00:00:00Z', author: 'Mike Ross', format: 'CSV' },
]

// ─── Health Checks ─────────────────────────────────────────────────

export const healthChecks: HealthCheck[] = [
  { id: 'hc-1', assetId: 'asset-1', assetName: 'WEB-PROD-01', checkType: 'CPU Utilization', status: 'passed', score: 92, details: 'Average CPU: 34%', timestamp: '2025-05-22T10:30:00Z' },
  { id: 'hc-2', assetId: 'asset-1', assetName: 'WEB-PROD-01', checkType: 'Memory Usage', status: 'passed', score: 88, details: 'Memory: 62% of 32GB', timestamp: '2025-05-22T10:30:00Z' },
  { id: 'hc-3', assetId: 'asset-1', assetName: 'WEB-PROD-01', checkType: 'Disk I/O', status: 'passed', score: 95, details: 'Avg latency: 2.3ms', timestamp: '2025-05-22T10:30:00Z' },
  { id: 'hc-4', assetId: 'asset-3', assetName: 'APP-SERVER-03', checkType: 'CPU Utilization', status: 'warning', score: 68, details: 'Sustained 87% usage', timestamp: '2025-05-22T10:25:00Z' },
  { id: 'hc-5', assetId: 'asset-3', assetName: 'APP-SERVER-03', checkType: 'Memory Usage', status: 'warning', score: 72, details: 'Memory: 81% of 16GB', timestamp: '2025-05-22T10:25:00Z' },
  { id: 'hc-6', assetId: 'asset-5', assetName: 'STORAGE-NAS-01', checkType: 'Disk Capacity', status: 'critical', score: 35, details: '94% capacity used', timestamp: '2025-05-22T09:15:00Z' },
  { id: 'hc-7', assetId: 'asset-5', assetName: 'STORAGE-NAS-01', checkType: 'RAID Health', status: 'critical', score: 45, details: 'Degraded - 1 disk failed', timestamp: '2025-05-22T09:15:00Z' },
  { id: 'hc-8', assetId: 'asset-8', assetName: 'HIS-MAIN', checkType: 'Service Availability', status: 'critical', score: 25, details: 'Service unreachable', timestamp: '2025-05-22T08:45:00Z' },
  { id: 'hc-9', assetId: 'asset-8', assetName: 'HIS-MAIN', checkType: 'Response Time', status: 'critical', score: 30, details: 'No response', timestamp: '2025-05-22T08:45:00Z' },
  { id: 'hc-10', assetId: 'asset-7', assetName: 'WEB-FRONTEND-02', checkType: 'SSL Certificate', status: 'warning', score: 65, details: 'Expires in 7 days', timestamp: '2025-05-22T10:55:00Z' },
]

// ─── Dashboard Summary ─────────────────────────────────────────────

export const dashboardSummary = {
  totalClients: 6,
  activeClients: 5,
  totalAssets: 821,
  healthyAssets: 694,
  warningAssets: 89,
  criticalAssets: 38,
  openAlerts: 4,
  alertsTrend: -12, // percentage change from last week
  avgHealthScore: 88,
  healthScoreTrend: 3,
  checksRunToday: 18432,
  checksTrend: 8,
  uptimePercent: 99.7,
  uptimeTrend: 0.2,
}

export const healthTrendData = [
  { date: '2025-05-15', score: 86, checks: 18000 },
  { date: '2025-05-16', score: 87, checks: 18100 },
  { date: '2025-05-17', score: 85, checks: 17900 },
  { date: '2025-05-18', score: 87, checks: 18200 },
  { date: '2025-05-19', score: 88, checks: 18300 },
  { date: '2025-05-20', score: 87, checks: 18400 },
  { date: '2025-05-21', score: 88, checks: 18350 },
  { date: '2025-05-22', score: 88, checks: 18432 },
]

export const severityDistribution = [
  { name: 'Pass', value: 694, color: '#10B981' },
  { name: 'Moderate', value: 89, color: '#F59E0B' },
  { name: 'Critical', value: 38, color: '#EF4444' },
]

export const alertTrendData = [
  { date: 'Mon', open: 5, resolved: 3 },
  { date: 'Tue', open: 7, resolved: 2 },
  { date: 'Wed', open: 4, resolved: 5 },
  { date: 'Thu', open: 6, resolved: 4 },
  { date: 'Fri', open: 8, resolved: 3 },
  { date: 'Sat', open: 3, resolved: 6 },
  { date: 'Sun', open: 4, resolved: 2 },
]
