import { useState, useMemo, useEffect, useCallback } from 'react'
import type { FC } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { useAuth } from '@/contexts/AuthContext'
import { apiFetch, apiFetchAll } from '@/utils/api'
import { normalizeCategoryKey } from '@/config/healthCatalog'
import {
  Bell,
  Settings,
  AlertOctagon,
  AlertTriangle,
  CheckCheck,
  CheckCircle2,
  Search,
  ArrowUpRight,
  RefreshCcw,
  ChevronDown,
  Plus,
  Pencil,
  Trash2,
  Loader2,
  AlertCircle,
  ExternalLink,
  Check,
  X,
} from 'lucide-react'
import PageHeader from '@/components/PageHeader'
import ExportMenu, { type ExportFormat } from '@/components/ExportMenu'
import { downloadTablePdf } from '@/lib/download'
import AppSelect from '@/components/AppSelect'
import { formatCaptureStamp } from '@/utils/captureTime'
import DataTable from '@/components/DataTable'
import StatusBadge from '@/components/StatusBadge'
import type { Column } from '@/components/DataTable'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog'
import { Switch } from '@/components/ui/switch'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'



// ─── Types (mirror alert-service's real schemas exactly) ───────────

type Severity = 'critical' | 'warning' | 'informational'
type AlertStatus = 'open' | 'acknowledged' | 'escalated' | 'resolved' | 'superseded'
type NotificationChannel = 'email' | 'sms' | 'whatsapp' | 'webhook' | 'in_app'
type TimelineAction = 'created' | 'acknowledged' | 'escalated' | 'resolved' | 'superseded' | 'notified'
type AlertTab = 'active' | 'history' | 'escalation' | 'notifications'
type SeverityFilter = 'all' | Severity
type ActiveStatusFilter = 'all' | 'open' | 'acknowledged' | 'escalated' | 'superseded'
type HistoryStatusFilter = 'all' | 'resolved' | 'superseded'

interface TimelineEntry {
  id: string
  alert_id: string
  action: TimelineAction
  user_id: string | null
  details: string | null
  created_at: string
}

interface AlertRecord {
  id: string
  asset_id: string | null
  client_id: string | null
  severity: Severity
  title: string
  description: string | null
  status: AlertStatus
  acknowledged_by: string | null
  resolved_at: string | null
  escalation_count: number
  source_upload_id: string | null
  source_analysis_id: string | null
  source_filename: string | null
  category_key: string | null
  metric_key: string | null
  metric_value: number | null
  metric_unit: string | null
  metric_score: number | null
  threshold_warning: number | null
  threshold_critical: number | null
  threshold_direction: string | null
  created_at: string
  updated_at: string | null
  timeline: TimelineEntry[]
}

interface AlertPolicy {
  id: string
  client_id: string
  name: string
  severity_filter: Severity
  escalation_delay_minutes: number
  notify_channels: NotificationChannel[]
  webhook_url: string | null
  is_active: boolean
  created_at: string
}

interface Client { id: string; name: string }
interface Asset { id: string; hostname: string; machine_id?: string; client_id?: string; tenant_id?: string }

const CHANNEL_LABELS: Record<NotificationChannel, string> = {
  email: 'Email',
  sms: 'SMS',
  whatsapp: 'WhatsApp',
  webhook: 'Webhook',
  in_app: 'In-App',
}

const ACTION_LABELS: Record<TimelineAction, string> = {
  created: 'Created',
  acknowledged: 'Acknowledged',
  escalated: 'Escalated',
  resolved: 'Resolved',
  superseded: 'Superseded',
  notified: 'Notified',
}

const ACTION_COLORS: Record<TimelineAction, string> = {
  created: '#EF4444',
  acknowledged: '#3B82F6',
  escalated: '#8B5CF6',
  resolved: '#10B981',
  superseded: '#64748B',
  notified: '#0D9488',
}

const SEVERITY_FILTER_OPTIONS = ['all', 'critical', 'warning', 'informational'] as const
function severityFilterLabel(s: SeverityFilter): string {
  if (s === 'all') return 'All'
  if (s === 'warning') return 'Moderate'
  if (s === 'informational') return 'Informational'
  if (s === 'critical') return 'Critical'
  return s
}
function SeverityToggle({ value, onChange }: { value: SeverityFilter; onChange: (value: SeverityFilter) => void }) {
  return (
    <ToggleGroup type="single" value={value} onValueChange={(next) => { if (next) onChange(next as SeverityFilter) }} variant="outline" size="sm" className="h-8">
      {SEVERITY_FILTER_OPTIONS.map(s => (
        <ToggleGroupItem key={s} value={s} className="h-8 px-2.5 text-[13px] text-[#64748B] hover:!bg-[#F8FAFC] hover:!text-[#1E293B] data-[state=on]:!bg-[#F1F5F9] data-[state=on]:!text-[#1E293B]">
          {severityFilterLabel(s)}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  )
}

// ─── Animation config ─────────────────────────────────────────────

const easeOutExpo = [0.16, 1, 0.3, 1] as [number, number, number, number]

const staggerContainer = {
  hidden: { opacity: 0 },
  show: { opacity: 1, transition: { staggerChildren: 0.08 } },
}

const fadeUp = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0, transition: { duration: 0.25, ease: easeOutExpo } },
}

// ─── Helpers ──────────────────────────────────────────────────────

function relativeTime(dateStr: string): string {
  const now = new Date()
  const d = new Date(dateStr)
  const diffMs = now.getTime() - d.getTime()
  const diffMins = Math.floor(diffMs / 60000)
  if (diffMins < 1) return 'just now'
  if (diffMins < 60) return `${diffMins} min ago`
  const diffHrs = Math.floor(diffMins / 60)
  if (diffHrs < 24) return `${diffHrs} hour${diffHrs > 1 ? 's' : ''} ago`
  const diffDays = Math.floor(diffHrs / 24)
  return `${diffDays} day${diffDays > 1 ? 's' : ''} ago`
}

function resolutionTime(created: string, resolved?: string | null): string {
  if (!resolved) return '-'
  const diffMs = new Date(resolved).getTime() - new Date(created).getTime()
  const mins = Math.floor(diffMs / 60000)
  if (mins < 60) return `${mins}m`
  const hrs = Math.floor(mins / 60)
  const remMins = mins % 60
  if (hrs < 24) return `${hrs}h ${remMins}m`
  const days = Math.floor(hrs / 24)
  return `${days}d ${hrs % 24}h`
}

function csvCell(value: unknown): string {
  const text = value == null ? '' : String(value)
  // Always quote cells so commas/newlines/quotes cannot corrupt the export.
  return `"${text.replace(/"/g, '""')}"`
}

function toCSV(
  rows: AlertRecord[],
  clientName: (id?: string | null) => string,
  assetName: (id?: string | null) => string,
  machineId: (id?: string | null) => string,
): string {
  const header = ['Severity', 'Title', 'Asset', 'Machine ID', 'Client', 'Status', 'Category', 'Metric', 'Observed value', 'Unit', 'Warning threshold', 'Critical threshold', 'Direction', 'Description', 'Source file', 'Created At', 'Resolved At', 'Escalations']
  const lines = rows.map((a) => [
    a.severity,
    a.title || '',
    assetName(a.asset_id),
    machineId(a.asset_id),
    clientName(a.client_id),
    a.status,
    a.category_key || '',
    a.metric_key || '',
    a.metric_value ?? '',
    a.metric_unit || '',
    a.threshold_warning ?? '',
    a.threshold_critical ?? '',
    a.threshold_direction || '',
    a.description || '',
    a.source_filename || '',
    a.created_at,
    a.resolved_at || '',
    a.escalation_count ?? 0,
  ].map(csvCell).join(','))
  return [header.map(csvCell).join(','), ...lines].join('\r\n')
}

// ─── Alert Stat Card ──────────────────────────────────────────────

const AlertStatCard: FC<{
  label: string
  value: string
  icon: typeof AlertOctagon
  iconBg: string
  iconColor: string
}> = ({ label, value, iconColor }) => (
    <motion.div variants={fadeUp} className="sh-card flex h-full min-w-0 flex-col p-4">
      <p className="text-[13px] text-[#64748B]">{label}</p>
      <p className="mt-1 text-[22px] font-semibold leading-none tabular-nums" style={{ color: iconColor }}>{value}</p>
    </motion.div>
)

const AlertStatusBadge: FC<{ status: AlertStatus }> = ({ status }) => {
  const config: Record<AlertStatus, { bg: string; text: string; border: string }> = {
    open: { bg: 'bg-[#FEF2F2]', text: 'text-[#B91C1C]', border: 'border-[#FECACA]' },
    acknowledged: { bg: 'bg-[#EFF6FF]', text: 'text-[#1D4ED8]', border: 'border-[#BFDBFE]' },
    escalated: { bg: 'bg-[#F3E8FF]', text: 'text-[#7C3AED]', border: 'border-[#D8B4FE]' },
    resolved: { bg: 'bg-[#ECFDF5]', text: 'text-[#047857]', border: 'border-[#A7F3D0]' },
    superseded: { bg: 'bg-[#F1F5F9]', text: 'text-[#475569]', border: 'border-[#CBD5E1]' },
  }
  const c = config[status] || config.open
  return (
      <span className={`inline-flex items-center gap-1 px-2 py-0.5 text-xs font-medium border rounded-md ${c.bg} ${c.text} ${c.border}`}>
      {status === 'escalated' && <ArrowUpRight size={12} />}
        {status.charAt(0).toUpperCase() + status.slice(1)}
    </span>
  )
}

// Same Toast pattern already used in Users.tsx, kept consistent with
// that established convention rather than introducing a new one, and
// used here in place of the browser's alert() for all success/error
// feedback on this page.
const Toast: FC<{ message: string; type?: 'success' | 'error'; onClose: () => void }> = ({ message, type = 'success', onClose }) => (
    <motion.div initial={{ x: 100, opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 100, opacity: 0 }}
                className={`fixed top-4 right-4 z-[8000] px-4 py-3 rounded-lg border shadow-lg flex items-center gap-2 ${type === 'success' ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#047857]' : 'bg-[#FEF2F2] border-[#FECACA] text-[#B91C1C]'}`}>
      {type === 'success' ? <Check size={16} /> : <AlertCircle size={16} />}
      <span className="text-sm font-medium">{message}</span>
      <button onClick={onClose} className="ml-2 hover:opacity-70"><X size={14} /></button>
    </motion.div>
)

// ─── Main Page ────────────────────────────────────────────────────

const AlertsPage: FC = () => {
  const { user } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const isViewer = user?.role === 'READ_ONLY'
  const canWrite = user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN' || user?.role === 'OPERATOR'
  const canDelete = user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN'

  const [activeTab, setActiveTab] = useState<AlertTab>(() => new URLSearchParams(window.location.search).get('status') === 'resolved' ? 'history' : 'active')
  const [selectedAlert, setSelectedAlert] = useState<AlertRecord | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [actionLoading, setActionLoading] = useState<'acknowledge' | 'escalate' | 'resolve' | 'reopen' | 'restore-to-acknowledged' | null>(null)
  const [toast, setToast] = useState<{ message: string; type: 'success' | 'error' } | null>(null)
  const showToast = (message: string, type: 'success' | 'error' = 'success') => {
    setToast({ message, type })
    setTimeout(() => setToast(null), 4000)
  }

  // Data
  const [alerts, setAlerts] = useState<AlertRecord[]>([])
  const [policies, setPolicies] = useState<AlertPolicy[]>([])
  const [clients, setClients] = useState<Client[]>([])
  const [assets, setAssets] = useState<Asset[]>([])
  const [loading, setLoading] = useState(true)
  const [pageError, setPageError] = useState('')

  // Filters
  const [severityFilter, setSeverityFilter] = useState<SeverityFilter>(() => {
    const value = new URLSearchParams(window.location.search).get('severity')
    return value === 'critical' || value === 'warning' || value === 'informational' ? value : 'all'
  })
  const [statusFilter, setStatusFilter] = useState<ActiveStatusFilter>(() => {
    const value = new URLSearchParams(window.location.search).get('status')
    return value === 'open' || value === 'acknowledged' || value === 'escalated' || value === 'superseded' ? value : 'all'
  })
  const [historyStatusFilter, setHistoryStatusFilter] = useState<HistoryStatusFilter>(() => {
    const value = new URLSearchParams(window.location.search).get('status')
    return value === 'resolved' || value === 'superseded' ? value : 'all'
  })
  const [clientFilter, setClientFilter] = useState<string>(() => new URLSearchParams(window.location.search).get('client') || 'all')
  const [assetFilter, setAssetFilter] = useState<string>(() => new URLSearchParams(window.location.search).get('asset') || 'all')
  const [categoryFilter, setCategoryFilter] = useState<string>(() => new URLSearchParams(window.location.search).get('category') || 'all')
  const [searchQuery, setSearchQuery] = useState('')

  // Dashboard/client deep-links can change while Alerts is already mounted.
  // Keep filter state in sync with the URL instead of reading it only once
  // during useState initialisation.
  useEffect(() => {
    const params = new URLSearchParams(location.search)
    const severity = params.get('severity')
    const status = params.get('status')
    setSeverityFilter(severity === 'critical' || severity === 'warning' || severity === 'informational' ? severity : 'all')
    setStatusFilter(status === 'open' || status === 'acknowledged' || status === 'escalated' || status === 'superseded' ? status : 'all')
    setHistoryStatusFilter(status === 'resolved' || status === 'superseded' ? status : 'all')
    setClientFilter(params.get('client') || 'all')
    setAssetFilter(params.get('asset') || 'all')
    setCategoryFilter(params.get('category') || 'all')
    setActiveTab(status === 'resolved' || status === 'superseded' ? 'history' : 'active')
  }, [location.search])

  // Policy modal
  const [policyDialogOpen, setPolicyDialogOpen] = useState(false)
  const [editingPolicy, setEditingPolicy] = useState<AlertPolicy | null>(null)
  const [policyForm, setPolicyForm] = useState({
    client_id: '', name: '', severity_filter: 'critical' as Severity,
    escalation_delay_minutes: 15, notify_channels: ['email'] as NotificationChannel[],
    webhook_url: '', is_active: true,
  })
  const [policySaving, setPolicySaving] = useState(false)
  const [policyError, setPolicyError] = useState('')
  const [deletePolicyTarget, setDeletePolicyTarget] = useState<AlertPolicy | null>(null)

  // ── Data loading ──

  const loadData = useCallback(async () => {
    setLoading(true)
    setPageError('')
    try {
      const [alertItems, policiesRes, clientsRes, assetItems] = await Promise.all([
        apiFetchAll('/api/v1/alerts/'),
        apiFetch('/api/v1/alerts/policies/').catch(() => ({ items: [] })),
        apiFetch('/api/v1/clients/').catch(() => ({ items: [] })),
        apiFetchAll('/api/v1/assets/').catch(() => []),
      ])
      setAlerts(alertItems)
      setPolicies(policiesRes.items || policiesRes || [])
      setClients(clientsRes.items || clientsRes || [])
      setAssets(assetItems)
    } catch (e: any) {
      setPageError(e.message || 'Failed to load alerts')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadData() }, [loadData])

  const clientName = useCallback((id?: string | null) => {
    if (!id) return 'Unknown Client'
    return clients.find(c => c.id === id)?.name || 'Unknown Client'
  }, [clients])

  const machineId = useCallback((id?: string | null) => {
    if (!id) return ''
    return assets.find(a => a.id === id)?.machine_id || ''
  }, [assets])
  const assetName = useCallback((id?: string | null) => {
    if (!id) return 'Unknown Asset'
    return assets.find(a => a.id === id)?.hostname || id.slice(0, 8)
  }, [assets])

  // ── Filtering ──

  const activeAlerts = useMemo(() => alerts.filter(a => a.status !== 'resolved' && a.status !== 'superseded'), [alerts])
  const historyAlerts = useMemo(() => alerts.filter(a => a.status === 'resolved' || a.status === 'superseded'), [alerts])
  const resolvedAlerts = useMemo(() => alerts.filter(a => a.status === 'resolved'), [alerts])
  const supersededAlerts = useMemo(() => alerts.filter(a => a.status === 'superseded'), [alerts])

  const filteredActive = useMemo(() => {
    const source = statusFilter === 'superseded' ? supersededAlerts : activeAlerts
    return source.filter(a => {
      if (severityFilter !== 'all' && a.severity !== severityFilter) return false
      if (statusFilter !== 'all' && a.status !== statusFilter) return false
      if (clientFilter !== 'all' && a.client_id !== clientFilter) return false
      if (assetFilter !== 'all' && a.asset_id !== assetFilter) return false
      if (categoryFilter !== 'all' && normalizeCategoryKey(a.category_key || '') !== normalizeCategoryKey(categoryFilter)) return false
      if (searchQuery && !a.title.toLowerCase().includes(searchQuery.toLowerCase())) return false
      return true
    })
  }, [activeAlerts, supersededAlerts, severityFilter, statusFilter, clientFilter, assetFilter, categoryFilter, searchQuery])

  const filteredHistory = useMemo(() => historyAlerts.filter(a => {
    if (historyStatusFilter !== 'all' && a.status !== historyStatusFilter) return false
    if (severityFilter !== 'all' && a.severity !== severityFilter) return false
    if (clientFilter !== 'all' && a.client_id !== clientFilter) return false
    if (assetFilter !== 'all' && a.asset_id !== assetFilter) return false
    if (categoryFilter !== 'all' && normalizeCategoryKey(a.category_key || '') !== normalizeCategoryKey(categoryFilter)) return false
    if (searchQuery && !a.title.toLowerCase().includes(searchQuery.toLowerCase())) return false
    return true
  }), [historyAlerts, historyStatusFilter, severityFilter, clientFilter, assetFilter, categoryFilter, searchQuery])

  const [latestUploadId, setLatestUploadId] = useState<string | null>(null)
  const [loadingAnalysisLink, setLoadingAnalysisLink] = useState(false)

  const openAlertDetail = async (alert: AlertRecord) => {
    setSelectedAlert(alert)
    setDrawerOpen(true)
    setLatestUploadId(null)

    // New alerts carry exact provenance. Legacy alerts fall back to the
    // asset's latest analysis because those older rows pre-date provenance.
    if (alert.source_upload_id) {
      setLatestUploadId(alert.source_upload_id)
      return
    }
    setLoadingAnalysisLink(true)
    try {
      const analyses = await apiFetch(`/api/v1/analysis/by-asset/${alert.asset_id}`)
      const items = analyses?.items || analyses || []
      if (items.length) {
        const sorted = [...items].sort((a: any, b: any) => new Date(b.generated_at || 0).getTime() - new Date(a.generated_at || 0).getTime())
        setLatestUploadId(sorted[0].upload_id || null)
      }
    } catch { /* legacy fallback only */ }
    finally { setLoadingAnalysisLink(false) }
  }

  useEffect(() => {
    if (loading || alerts.length === 0) return
    const eventId = new URLSearchParams(window.location.search).get('event')
    if (!eventId) return
    const match = alerts.find(a => a.id === eventId)
    if (match && selectedAlert?.id !== eventId) void openAlertDetail(match)
  }, [loading, alerts])

  // Same-asset severity breakdown, for context in the drawer, how many
  // other alerts (of each severity) exist for this same system.
  const assetSeverityBreakdown = useMemo(() => {
    if (!selectedAlert) return { critical: 0, warning: 0, informational: 0 }
    const sameAsset = alerts.filter(a => a.asset_id === selectedAlert.asset_id && a.status !== 'resolved' && a.status !== 'superseded')
    return {
      critical: sameAsset.filter(a => a.severity === 'critical').length,
      warning: sameAsset.filter(a => a.severity === 'warning').length,
      informational: sameAsset.filter(a => a.severity === 'informational').length,
    }
  }, [alerts, selectedAlert])

  // ── Alert actions ──

  const runAlertAction = async (action: 'acknowledge' | 'escalate' | 'resolve' | 'reopen' | 'restore-to-acknowledged') => {
    if (!selectedAlert) return
    setActionLoading(action)
    try {
      await apiFetch(`/api/v1/alerts/${selectedAlert.id}/${action}`, {
        method: 'PUT',
        body: JSON.stringify({ user_id: user?.id || null }),
      })
      await loadData()
      setDrawerOpen(false)
      const actionLabels: Record<typeof action, string> = {
        acknowledge: 'acknowledged',
        escalate: 'escalated',
        resolve: 'resolved',
        reopen: 'reopened',
        'restore-to-acknowledged': 'restored to acknowledged',
      }
      showToast(`Alert ${actionLabels[action]} successfully`)
    } catch (e: any) {
      showToast(e.message || `Failed to ${action} alert`, 'error')
    } finally {
      setActionLoading(null)
    }
  }

  // ── Policy actions ──

  const openCreatePolicy = () => {
    setEditingPolicy(null)
    setPolicyForm({ client_id: '', name: '', severity_filter: 'critical', escalation_delay_minutes: 15, notify_channels: ['email'], webhook_url: '', is_active: true })
    setPolicyError('')
    setPolicyDialogOpen(true)
  }

  const openEditPolicy = (p: AlertPolicy) => {
    setEditingPolicy(p)
    setPolicyForm({
      client_id: p.client_id, name: p.name, severity_filter: p.severity_filter,
      escalation_delay_minutes: p.escalation_delay_minutes, notify_channels: p.notify_channels,
      webhook_url: p.webhook_url || '', is_active: p.is_active,
    })
    setPolicyError('')
    setPolicyDialogOpen(true)
  }

  const savePolicy = async () => {
    if (!policyForm.name.trim() || !policyForm.client_id || policyForm.notify_channels.length === 0) {
      setPolicyError('Name, client, and at least one channel are required')
      return
    }
    setPolicySaving(true)
    setPolicyError('')
    try {
      const payload = {
        client_id: policyForm.client_id,
        name: policyForm.name.trim(),
        severity_filter: policyForm.severity_filter,
        escalation_delay_minutes: policyForm.escalation_delay_minutes,
        notify_channels: policyForm.notify_channels,
        webhook_url: policyForm.webhook_url.trim() || null,
        is_active: policyForm.is_active,
      }
      if (editingPolicy) {
        await apiFetch(`/api/v1/alerts/policies/${editingPolicy.id}`, { method: 'PUT', body: JSON.stringify(payload) })
      } else {
        await apiFetch('/api/v1/alerts/policies/', { method: 'POST', body: JSON.stringify(payload) })
      }
      setPolicyDialogOpen(false)
      await loadData()
      showToast(editingPolicy ? 'Escalation policy updated' : 'Escalation policy created')
    } catch (e: any) {
      setPolicyError(e.message || 'Failed to save policy')
    } finally {
      setPolicySaving(false)
    }
  }

  const togglePolicy = async (p: AlertPolicy) => {
    try {
      await apiFetch(`/api/v1/alerts/policies/${p.id}`, { method: 'PUT', body: JSON.stringify({ is_active: !p.is_active }) })
      await loadData()
    } catch (e: any) {
      showToast(e.message || 'Failed to update policy', 'error')
    }
  }

  const deletePolicy = async () => {
    if (!deletePolicyTarget) return
    try {
      await apiFetch(`/api/v1/alerts/policies/${deletePolicyTarget.id}`, { method: 'DELETE' })
      setDeletePolicyTarget(null)
      await loadData()
      showToast('Escalation policy deleted')
    } catch (e: any) {
      showToast(e.message || 'Failed to delete policy', 'error')
    }
  }

  const toggleChannel = (ch: NotificationChannel) => {
    setPolicyForm(f => ({
      ...f,
      notify_channels: f.notify_channels.includes(ch)
          ? f.notify_channels.filter(c => c !== ch)
          : [...f.notify_channels, ch],
    }))
  }

  // ── Download (client-side CSV export of what's currently loaded) ──

  const handleDownload = () => {
    try {
      const rows = activeTab === 'history' ? filteredHistory : filteredActive
      if (!rows.length) {
        showToast('There are no alerts to export for the current filters', 'error')
        return
      }

      const csv = toCSV(rows, clientName, assetName, machineId)
      const blob = new Blob(['\uFEFF', csv], { type: 'text/csv;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `alerts-${activeTab}-${new Date().toISOString().slice(0, 10)}.csv`
      anchor.style.display = 'none'
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()

      // Do not revoke synchronously. Some browsers still need the object URL
      // for a short period after the synthetic click has fired.
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      showToast(`${rows.length} alert${rows.length === 1 ? '' : 's'} exported`)
    } catch (e: any) {
      console.error('Alert CSV export failed', e)
      showToast(e?.message || 'Failed to export alerts', 'error')
    }
  }

  // PDF of the same rows as the CSV, rendered by report-service.
  const handleDownloadPdf = async () => {
    const rows = activeTab === 'history' ? filteredHistory : filteredActive
    if (!rows.length) {
      showToast('There are no alerts to export for the current filters', 'error')
      return
    }
    const when = (v?: string | null) => v ? new Date(v).toLocaleString('en-GB') : ''
    const label = (v: string) => v.charAt(0).toUpperCase() + v.slice(1)
    const status = activeTab === 'history' ? historyStatusFilter : statusFilter
    const filters = [
      activeTab === 'history' ? 'Alert history' : 'Active alerts',
      severityFilter !== 'all' ? `Severity: ${severityFilterLabel(severityFilter)}` : '',
      status !== 'all' ? `Status: ${label(status)}` : '',
      clientFilter !== 'all' ? `Client: ${clientName(clientFilter)}` : '',
      assetFilter !== 'all' ? `System: ${assetName(assetFilter)}` : '',
      searchQuery ? `Search: "${searchQuery}"` : '',
    ].filter(Boolean).join(', ')
    try {
      await downloadTablePdf({
        kind: 'alerts',
        columns: ['Severity', 'Title', 'Asset', 'Machine ID', 'Client', 'Status', 'Category', 'Metric', 'Value', 'Warning', 'Critical', 'Description', 'Source file', 'Created At', 'Resolved At', 'Escalations'],
        rows: rows.map((a) => [a.severity, a.title || '', assetName(a.asset_id), machineId(a.asset_id), clientName(a.client_id), a.status, a.category_key || '', a.metric_key || '', a.metric_value ?? '', a.threshold_warning ?? '', a.threshold_critical ?? '', a.description || '', a.source_filename || '', when(a.created_at), when(a.resolved_at), a.escalation_count ?? 0]),
        summary: [
          { label: 'Alerts', value: rows.length },
          { label: 'Critical', value: rows.filter((a) => a.severity === 'critical').length },
          { label: 'Moderate', value: rows.filter((a) => a.severity === 'warning').length },
          { label: 'Informational', value: rows.filter((a) => a.severity === 'informational').length },
        ],
        scope: clientFilter !== 'all' ? clientName(clientFilter) : 'All clients',
        filters,
      }, `alerts-${activeTab}-${new Date().toISOString().slice(0, 10)}.pdf`)
      showToast(`${rows.length} alert${rows.length === 1 ? '' : 's'} exported`)
    } catch (e: any) {
      console.error('Alert PDF export failed', e)
      showToast(e?.message || 'Failed to export alerts', 'error')
    }
  }

  const handleExport = (format: ExportFormat) => format === 'pdf' ? handleDownloadPdf() : handleDownload()

  // ── Table Columns ──

  const fileLabel = (name: string | null) => {
    const full = name || 'Legacy alert'
    return { shown: full, full }
  }
  const clientCell = (r: AlertRecord) => (
    <div className="min-w-0">
      <div className="break-words text-sm text-[#1E293B]">{clientName(r.client_id)}</div>
      <div className="truncate text-xs text-[#64748B]">{assetName(r.asset_id)}</div>
    </div>
  )
  const idCell = (r: AlertRecord) => {
    const file = fileLabel(r.source_filename)
    return (
      <div className="min-w-0">
        <div className="truncate text-sm tabular-nums text-[#1E293B]" title={r.id}>{r.id.slice(0, 8).toUpperCase()}</div>
        <div className="whitespace-normal text-xs text-[#64748B] [overflow-wrap:anywhere]" title={file.full}>{file.shown}</div>
      </div>
    )
  }
  const withClientName = (rows: AlertRecord[]) => rows.map((row) => ({ ...row, clientName: clientName(row.client_id) }))

  const activeColumns: Column<AlertRecord & { clientName: string }>[] = [
    { key: 'severity', header: 'Severity', sortable: true, width: '10%', render: (r) => <StatusBadge severity={r.severity} /> },
    { key: 'title', header: 'Alert', sortable: true, width: '20%', render: (r) => <span className="block whitespace-normal break-words font-medium text-[#1E293B]" title={r.title}>{r.title}</span> },
    { key: 'clientName', header: 'Client', sortable: true, width: '16%', render: clientCell },
    { key: 'id', header: 'Alert ID', sortable: true, width: '22%', render: idCell },
    { key: 'created_at', header: 'Created At', sortable: true, width: '14%', render: (r) => <span className="whitespace-nowrap" title={formatCaptureStamp(r.created_at) || ''}>{relativeTime(r.created_at)}</span> },
    { key: 'status', header: 'Status', sortable: true, width: '18%', render: (r) => <AlertStatusBadge status={r.status} /> },
  ]

  const historyColumns: Column<AlertRecord & { clientName: string }>[] = [
    { key: 'severity', header: 'Severity', sortable: true, width: '10%', render: (r) => <StatusBadge severity={r.severity} /> },
    { key: 'title', header: 'Alert', sortable: true, width: '16%', render: (r) => <span className="block whitespace-normal break-words font-medium text-[#1E293B]" title={r.title}>{r.title}</span> },
    { key: 'clientName', header: 'Client', sortable: true, width: '16%', render: clientCell },
    { key: 'id', header: 'Alert ID', sortable: true, width: '20%', render: idCell },
    { key: 'created_at', header: 'Created At', sortable: true, width: '12%', render: (r) => <span className="whitespace-nowrap">{relativeTime(r.created_at)}</span> },
    { key: 'status', header: 'Status', sortable: true, width: '16%', render: (r) => <AlertStatusBadge status={r.status} /> },
    { key: 'resolvedTime', header: 'Resolution Time', sortable: false, width: '10%', render: (r) => resolutionTime(r.created_at, r.resolved_at) },
  ]

  // ── Stats ──

  const unacknowledgedActive = activeAlerts.filter(a => a.status !== 'acknowledged')
  const criticalCount = unacknowledgedActive.filter(a => a.severity === 'critical').length
  const warningCount = unacknowledgedActive.filter(a => a.severity === 'warning').length
  const informationalCount = unacknowledgedActive.filter(a => a.severity === 'informational').length
  const ackCount = activeAlerts.filter(a => a.status === 'acknowledged').length

  return (
      <div>
        {/* ─── Page Header ──────────────────────────────────────────── */}
        <PageHeader
            title="Alerts & Notifications"
            subtitle="Monitor and manage system alerts"
            actions={
              // Export is read-only, so Read-Only Viewers get it too (BRD:
              // "Export data in standard formats"); settings stay hidden.
              (
                  <>
                    {!isViewer && (
                      <Button onClick={() => navigate('/settings')} className="flex items-center gap-2" variant="outline">
                        <Settings size={16} />
                        Alert settings
                      </Button>
                    )}
                    <ExportMenu label="Export alerts" onExport={handleExport} />
                  </>
              )
            }
        />

        {pageError && (
            <div className="flex items-center gap-2 bg-[#FEF2F2] border border-[#FECACA] text-[#B91C1C] rounded-lg p-3 text-sm mb-4">
              <AlertCircle size={16} />{pageError}
              <button onClick={loadData} className="ml-auto underline">Retry</button>
            </div>
        )}

        {/* Alert severity and lifecycle are intentionally separate. */}
        <motion.div variants={staggerContainer} initial="hidden" animate="show" className="mb-6 grid grid-cols-5 gap-3">
          <AlertStatCard label="Critical" value={String(criticalCount)} icon={AlertOctagon} iconBg="bg-[#FEF2F2]" iconColor="#EF4444" />
          <AlertStatCard label="Moderate" value={String(warningCount)} icon={AlertTriangle} iconBg="bg-[#FEF3C7]" iconColor="#F59E0B" />
          <AlertStatCard label="Informational" value={String(informationalCount)} icon={AlertCircle} iconBg="bg-[#EFF6FF]" iconColor="#3B82F6" />
          <AlertStatCard label="Acknowledged" value={String(ackCount)} icon={CheckCheck} iconBg="bg-[#F5F3FF]" iconColor="#7C3AED" />
          <AlertStatCard label="Resolved" value={String(resolvedAlerts.length)} icon={CheckCircle2} iconBg="bg-[#ECFDF5]" iconColor="#0D9488" />
        </motion.div>

        {/* ─── Tabs ─────────────────────────────────────────────────── */}
        <Tabs value={activeTab} onValueChange={(v) => setActiveTab(v as AlertTab)}>
          <TabsList className="mb-4 h-auto w-fit justify-start gap-1 rounded-none border-b border-[#E2E8F0] bg-transparent p-0">
            {[
              { key: 'active', label: 'Active alerts', count: filteredActive.length },
              { key: 'history', label: 'Alert history', count: historyAlerts.length },
              { key: 'escalation', label: 'Escalation policies' },
              ...(isViewer ? [] : [{ key: 'notifications', label: 'Notification settings' }]),
            ].map(tab => (
                <TabsTrigger key={tab.key} value={tab.key} className="h-9 !w-auto !flex-none rounded-none border-b-2 border-transparent px-3 py-2 text-[13px] font-medium text-[#64748B] shadow-none data-[state=active]:!border-b-[#1E293B] data-[state=active]:!bg-transparent data-[state=active]:!text-[#1E293B] data-[state=active]:shadow-none">
                  {tab.label}
                  {typeof tab.count === 'number' && (
                      <span className="ml-1.5 px-1.5 py-0 text-[10px] bg-[#F1F5F9] rounded-full text-[#64748B] data-[state=active]:bg-accent-light data-[state=active]:text-accent">{tab.count}</span>
                  )}
                </TabsTrigger>
            ))}
          </TabsList>

          {/* ─── Tab 1: Active Alerts ─────────────────────────────── */}
          <TabsContent value="active" className="mt-0">
            <DataTable columns={activeColumns} data={withClientName(filteredActive)} fit keyExtractor={r => r.id} onRowClick={openAlertDetail}
                       isLoading={loading} emptyIcon="/empty-state-alerts.svg" emptyTitle={statusFilter === 'superseded' ? 'No superseded alerts' : 'No active alerts'} emptyMessage={statusFilter === 'superseded' ? 'Alerts replaced by a newer generated file will appear here.' : undefined} pageSize={10} pageSizeOptions={[10, 25, 50, 100]}
                       toolbar={
              <div className="flex min-w-0 w-full flex-nowrap items-center gap-2">
                <SeverityToggle value={severityFilter} onChange={setSeverityFilter} />
                <div className="h-5 w-px shrink-0 bg-[#E2E8F0]" />
                <div className="w-[118px] shrink min-w-[96px]"><AppSelect size="sm" className="w-full" triggerClassName="!w-full" aria-label="Filter by status" value={statusFilter}
                  onValueChange={(v) => setStatusFilter(v as ActiveStatusFilter)}
                  options={[
                    { value: 'all', label: 'All Status' }, { value: 'open', label: 'Open' },
                    { value: 'acknowledged', label: 'Acknowledged' }, { value: 'escalated', label: 'Escalated' },
                    { value: 'superseded', label: 'Superseded' },
                  ]} /></div>
                <div className="w-[118px] shrink min-w-[96px]"><AppSelect size="sm" className="w-full" triggerClassName="!w-full" aria-label="Filter by client" value={clientFilter} onValueChange={setClientFilter}
                  options={[{ value: 'all', label: 'All Clients' }, ...clients.map(c => ({ value: c.id, label: c.name }))]} /></div>
                <div className="w-[118px] shrink min-w-[96px]"><AppSelect size="sm" className="w-full" triggerClassName="!w-full" aria-label="Filter by system" value={assetFilter} onValueChange={setAssetFilter}
                  options={[{ value: 'all', label: 'All Systems' },
                    ...assets.filter(a => clientFilter === 'all' || a.tenant_id === clientFilter || a.client_id === clientFilter)
                      .map(a => ({ value: a.id, label: a.hostname }))]} /></div>
                <div className="relative ml-auto shrink-0">
                  <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#94A3B8]" />
                  <Input type="text" placeholder="Search alert message..." value={searchQuery} onChange={e => setSearchQuery(e.target.value)} className="h-8 text-xs pl-8 w-[168px]" />
                </div>
                {(severityFilter !== 'all' || statusFilter !== 'all' || clientFilter !== 'all' || assetFilter !== 'all' || searchQuery) && (
                    <button onClick={() => { setSeverityFilter('all'); setStatusFilter('all'); setClientFilter('all'); setAssetFilter('all'); setSearchQuery('') }} className="text-xs text-[#64748B] hover:text-[#1E293B] transition-colors">
                      Clear filters
                    </button>
                )}
              </div>
                       }
            />
          </TabsContent>

          {/* ─── Tab 2: Alert History ───────────────────────────────── */}
          <TabsContent value="history" className="mt-0">
            <DataTable columns={historyColumns} data={withClientName(filteredHistory)} fit keyExtractor={r => r.id} onRowClick={openAlertDetail}
                       isLoading={loading} emptyIcon="/empty-state-alerts.svg" emptyTitle={historyStatusFilter === 'superseded' ? 'No superseded alerts' : 'No alert history'} emptyMessage={historyStatusFilter === 'superseded' ? 'Alerts replaced by a newer generated file will appear here.' : 'Resolved and superseded alerts will appear here.'} pageSize={10} pageSizeOptions={[10, 25, 50, 100]}
                       toolbar={
              <div className="flex min-w-0 w-full flex-nowrap items-center gap-2">
                <SeverityToggle value={severityFilter} onChange={setSeverityFilter} />
                <div className="h-5 w-px shrink-0 bg-[#E2E8F0]" />
                <div className="w-[118px] shrink min-w-[96px]"><AppSelect size="sm" className="w-full" triggerClassName="!w-full" aria-label="Filter by status" value={historyStatusFilter}
                  onValueChange={(v) => setHistoryStatusFilter(v as HistoryStatusFilter)}
                  options={[
                    { value: 'all', label: 'All Status' }, { value: 'resolved', label: 'Resolved' },
                    { value: 'superseded', label: 'Superseded' },
                  ]} /></div>
                <div className="w-[118px] shrink min-w-[96px]"><AppSelect size="sm" className="w-full" triggerClassName="!w-full" aria-label="Filter by client" value={clientFilter} onValueChange={setClientFilter}
                  options={[{ value: 'all', label: 'All Clients' }, ...clients.map(c => ({ value: c.id, label: c.name }))]} /></div>
                <div className="w-[118px] shrink min-w-[96px]"><AppSelect size="sm" className="w-full" triggerClassName="!w-full" aria-label="Filter by system" value={assetFilter} onValueChange={setAssetFilter}
                  options={[{ value: 'all', label: 'All Systems' },
                    ...assets.filter(a => clientFilter === 'all' || a.tenant_id === clientFilter || a.client_id === clientFilter)
                      .map(a => ({ value: a.id, label: a.hostname }))]} /></div>
                <div className="relative ml-auto shrink-0">
                  <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#94A3B8]" />
                  <Input type="text" placeholder="Search alert message..." value={searchQuery} onChange={e => setSearchQuery(e.target.value)} className="h-8 text-xs pl-8 w-[168px]" />
                </div>
                {(severityFilter !== 'all' || historyStatusFilter !== 'all' || clientFilter !== 'all' || assetFilter !== 'all' || searchQuery) && (
                    <button onClick={() => { setSeverityFilter('all'); setHistoryStatusFilter('all'); setClientFilter('all'); setAssetFilter('all'); setSearchQuery('') }} className="text-xs text-[#64748B] hover:text-[#1E293B] transition-colors">
                      Clear filters
                    </button>
                )}
              </div>
                       }
            />
          </TabsContent>

          {/* ─── Tab 3: Escalation Policies ─────────────────────────── */}
          <TabsContent value="escalation" className="mt-0">
            {!isViewer && canWrite && (
                <div className="flex justify-end mb-4">
                  <Button onClick={openCreatePolicy} className="flex items-center gap-2" variant="default">
                    <Plus size={16} />
                    Create Policy
                  </Button>
                </div>
            )}
            {policies.length === 0 && !loading ? (
                <div className="sh-card p-8 text-center text-body-sm text-[#64748B]">No escalation policies configured yet.</div>
            ) : (
                <motion.div variants={staggerContainer} initial="hidden" animate="show" className="space-y-4">
                  {policies.map(policy => (
                      <motion.div key={policy.id} variants={fadeUp} className="sh-card p-6">
                        <div className="flex items-start justify-between">
                          <div className="flex-1">
                            <div className="flex items-center gap-3">
                              <h3 className="text-h3 text-[#1E293B]">{policy.name}</h3>
                              <span className={`px-2 py-0.5 text-xs font-medium rounded-md border ${policy.is_active ? 'bg-[#ECFDF5] text-[#047857] border-[#A7F3D0]' : 'bg-[#F1F5F9] text-[#64748B] border-[#E2E8F0]'}`}>
                          {policy.is_active ? 'Enabled' : 'Disabled'}
                        </span>
                            </div>
                            <p className="text-body-sm text-[#64748B] mt-1">{clientName(policy.client_id)}</p>
                            <div className="mt-3 flex items-start gap-2 text-body-sm text-[#1E293B]">
                              <ChevronDown size={14} className="text-[#94A3B8] mt-0.5 flex-shrink-0" />
                              If {policy.severity_filter} alert unacknowledged for {policy.escalation_delay_minutes} min &rarr; notify via {policy.notify_channels.map(c => CHANNEL_LABELS[c]).join(', ')}
                            </div>
                            {policy.webhook_url && (
                                <p className="text-caption text-[#94A3B8] mt-1 ml-6">Webhook: {policy.webhook_url}</p>
                            )}
                          </div>
                          {!isViewer && canWrite && (
                              <div className="flex items-center gap-2 ml-4">
                                <Switch checked={policy.is_active} onCheckedChange={() => togglePolicy(policy)} />
                                <button onClick={() => openEditPolicy(policy)} className="p-1.5 text-[#64748B] hover:bg-[#F1F5F9] rounded-md transition-colors" title="Edit">
                                  <Pencil size={14} />
                                </button>
                                {canDelete && (
                                    <button onClick={() => setDeletePolicyTarget(policy)} className="p-1.5 text-[#EF4444] hover:bg-[#FEF2F2] rounded-md transition-colors" title="Delete">
                                      <Trash2 size={14} />
                                    </button>
                                )}
                              </div>
                          )}
                        </div>
                      </motion.div>
                  ))}
                </motion.div>
            )}
          </TabsContent>

          {/* ─── Tab 4: Notification Settings ───────────────────────── */}
          <TabsContent value="notifications" className="mt-0">
            <div className="sh-card p-8 text-center max-w-lg mx-auto">
              <Bell size={32} className="mx-auto text-[#CBD5E1] mb-3" />
              <h3 className="text-h3 text-[#1E293B] mb-2">Manage your notification preferences</h3>
              <p className="text-body-sm text-[#64748B] mb-6">
                Whether you receive alerts by email, in-app, or webhook, and how often, is
                configured per-person in Settings. Each user controls their own preferences,
                so there's nothing global to configure here.
              </p>
              <Button onClick={() => navigate('/settings')} className="inline-flex items-center gap-2" variant="default">
                <ExternalLink size={14} />
                Go to Notification Settings
              </Button>
            </div>
          </TabsContent>
        </Tabs>

        {/* ─── Alert Detail Drawer ──────────────────────────────────── */}
        <Sheet open={drawerOpen} onOpenChange={setDrawerOpen}>
          <SheetContent className="w-full sm:max-w-lg overflow-y-auto">
            {selectedAlert && (
                <div className="flex flex-col h-full">
                  <SheetHeader className="px-6 py-4 border-b border-[#F1F5F9]">
                    <div className="flex items-center gap-2">
                      <StatusBadge severity={selectedAlert.severity} />
                      <AlertStatusBadge status={selectedAlert.status} />
                    </div>
                    <SheetTitle className="text-h3 text-[#1E293B] mt-2 text-left">{selectedAlert.title}</SheetTitle>
                  </SheetHeader>

                  <div className="flex-1 px-6 py-4 space-y-6">
                    <div>
                      <h4 className="text-body-sm font-medium text-[#1E293B] mb-2">Details</h4>
                      <p className="text-body-sm text-[#64748B]">{selectedAlert.description || 'No description provided.'}</p>
                      <div className="grid grid-cols-2 gap-3 mt-4 text-body-sm">
                        <div><span className="text-[#94A3B8]">Asset</span><p className="text-[#1E293B]">{assetName(selectedAlert.asset_id)}</p></div>
                        <div><span className="text-[#94A3B8]">Client</span><p className="text-[#1E293B]">{clientName(selectedAlert.client_id)}</p></div>
                        <div><span className="text-[#94A3B8]">Created</span><p className="text-[#1E293B]">{new Date(selectedAlert.created_at).toLocaleString()}</p></div>
                        <div><span className="text-[#94A3B8]">Escalations</span><p className="text-[#1E293B]">{selectedAlert.escalation_count}</p></div>
                      </div>

                      <div className="mt-4 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-4">
                        <div className="flex items-center justify-between gap-3 mb-3"><h5 className="text-xs font-semibold  text-[#64748B]">Analysis evidence</h5>{selectedAlert.category_key && <span className="text-[10px] px-2 py-0.5 rounded-full bg-white border border-[#E2E8F0] text-[#64748B]">{selectedAlert.category_key.replaceAll('_',' ')}</span>}</div>
                        <div className="grid grid-cols-2 gap-3 text-xs">
                          <div className="col-span-2"><span className="text-[#94A3B8]">Source file</span><p className="text-[#1E293B] mt-0.5 break-all">{selectedAlert.source_filename || 'Legacy alert, exact source was not recorded'}</p></div>
                          <div><span className="text-[#94A3B8]">Analysis ID</span><p className="text-[11px] text-[#1E293B] mt-0.5 break-all">{selectedAlert.source_analysis_id || '-'}</p></div>
                          <div><span className="text-[#94A3B8]">Upload ID</span><p className="text-[11px] text-[#1E293B] mt-0.5 break-all">{selectedAlert.source_upload_id || '-'}</p></div>
                          <div><span className="text-[#94A3B8]">Metric</span><p className="text-[#1E293B] mt-0.5">{selectedAlert.metric_key?.replaceAll('_',' ') || ' - '}</p></div>
                          <div><span className="text-[#94A3B8]">Metric score</span><p className="text-[#1E293B] mt-0.5 font-semibold">{selectedAlert.metric_score ?? '-'}</p></div>
                          <div><span className="text-[#94A3B8]">Observed value</span><p className="text-[#1E293B] mt-0.5 font-semibold">{selectedAlert.metric_value ?? '-'}{selectedAlert.metric_value !== null && selectedAlert.metric_unit ? ` ${selectedAlert.metric_unit}` : ''}</p></div>
                          <div><span className="text-[#94A3B8]">Thresholds</span><p className="text-[#1E293B] mt-0.5">W {selectedAlert.threshold_warning ?? '-'} · C {selectedAlert.threshold_critical ?? '-'} {selectedAlert.threshold_direction ? `(${selectedAlert.threshold_direction})` : ''}</p></div>
                        </div>
                      </div>

                      {/* Same-asset severity breakdown, context on what
                          else is happening on this system right now */}
                      <div className="flex items-center gap-2 mt-4">
                        <span className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-[#FEF2F2] text-[#B91C1C] text-xs font-medium border border-[#FECACA]">
                          {assetSeverityBreakdown.critical} Critical
                        </span>
                        <span className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-[#FEF3C7] text-[#B45309] text-xs font-medium border border-[#FDE68A]">
                          {assetSeverityBreakdown.warning} Moderate
                        </span>
                        <span className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-[#ECFDF5] text-[#047857] text-xs font-medium border border-[#A7F3D0]">
                          {assetSeverityBreakdown.informational} Informational
                        </span>
                      </div>

                      {loadingAnalysisLink && <div className="mt-3 flex items-center justify-center text-xs text-[#94A3B8]"><Loader2 size={12} className="animate-spin mr-1"/>Locating legacy source analysis…</div>}
                      {latestUploadId && (
                          <Button onClick={() => navigate(`/upload/${latestUploadId}/results`)} className="w-full mt-3 flex items-center justify-center gap-1.5 text-sm" variant="outline">
                            <ExternalLink size={14} />
                            View Source Analysis
                          </Button>
                      )}
                    </div>

                    <div>
                      <h4 className="text-body-sm font-medium text-[#1E293B] mb-3">Timeline</h4>
                      <div className="space-y-3">
                        {selectedAlert.timeline.length === 0 && <p className="text-body-sm text-[#94A3B8]">No timeline entries yet.</p>}
                        {selectedAlert.timeline.map(entry => (
                            <div key={entry.id} className="flex items-start gap-2.5">
                              <div className="w-2 h-2 rounded-full mt-1.5 flex-shrink-0" style={{ backgroundColor: ACTION_COLORS[entry.action] }} />
                              <div>
                                <div className="flex items-center gap-2">
                                  <span className="text-body-sm font-medium text-[#1E293B]">{ACTION_LABELS[entry.action]}</span>
                                  <span className="text-caption text-[#94A3B8]">{relativeTime(entry.created_at)}</span>
                                </div>
                                {entry.details && <p className="text-body-sm text-[#64748B]">{entry.details}</p>}
                              </div>
                            </div>
                        ))}
                      </div>
                    </div>
                  </div>

                  {!isViewer && canWrite && (
                      <div className="px-6 py-4 border-t border-[#F1F5F9] bg-[#F8FAFC]">
                        {selectedAlert.status === 'open' && (
                            <div className="flex flex-col gap-2">
                              <div className="flex items-center gap-2">
                                <Button onClick={() => runAlertAction('acknowledge')} disabled={!!actionLoading} className="flex-1 flex items-center justify-center gap-1.5 disabled:opacity-50" variant="default">
                                  {actionLoading === 'acknowledge' ? <Loader2 size={14} className="animate-spin" /> : <CheckCheck size={14} />}
                                  Acknowledge
                                </Button>
                                <Button onClick={() => runAlertAction('escalate')} disabled={!!actionLoading} className="flex items-center justify-center gap-1.5 disabled:opacity-50" variant="outline">
                                  {actionLoading === 'escalate' ? <Loader2 size={14} className="animate-spin" /> : <ArrowUpRight size={14} />}
                                  Escalate
                                </Button>
                              </div>
                              <Button onClick={() => runAlertAction('resolve')} disabled={!!actionLoading} className="w-full flex items-center justify-center gap-1.5 disabled:opacity-50 text-sm" variant="ghost">
                                {actionLoading === 'resolve' ? <Loader2 size={14} className="animate-spin" /> : <CheckCheck size={14} />}
                                Mark as Resolved
                              </Button>
                            </div>
                        )}
                        {selectedAlert.status === 'acknowledged' && (
                            <div className="flex items-center gap-2">
                              <Button onClick={() => runAlertAction('resolve')} disabled={!!actionLoading} className="flex-1 flex items-center justify-center gap-1.5 disabled:opacity-50" variant="default">
                                {actionLoading === 'resolve' ? <Loader2 size={14} className="animate-spin" /> : <CheckCheck size={14} />}
                                Resolve
                              </Button>
                              <Button onClick={() => runAlertAction('escalate')} disabled={!!actionLoading} className="flex items-center justify-center gap-1.5 disabled:opacity-50" variant="outline">
                                {actionLoading === 'escalate' ? <Loader2 size={14} className="animate-spin" /> : <ArrowUpRight size={14} />}
                                Escalate
                              </Button>
                            </div>
                        )}
                        {selectedAlert.status === 'escalated' && (
                            <Button onClick={() => runAlertAction('resolve')} disabled={!!actionLoading} className="w-full flex items-center justify-center gap-1.5 disabled:opacity-50" variant="default">
                              {actionLoading === 'resolve' ? <Loader2 size={14} className="animate-spin" /> : <CheckCheck size={14} />}
                              Resolve
                            </Button>
                        )}
                        {selectedAlert.status === 'resolved' && (
                            <div className="flex flex-col gap-2">
                              <Button onClick={() => runAlertAction('reopen')} disabled={!!actionLoading} className="w-full flex items-center justify-center gap-1.5 disabled:opacity-50" variant="outline">
                                {actionLoading === 'reopen' ? <Loader2 size={14} className="animate-spin" /> : <RefreshCcw size={14} />}
                                Reopen Alert
                              </Button>
                              <Button onClick={() => runAlertAction('restore-to-acknowledged')} disabled={!!actionLoading} className="w-full flex items-center justify-center gap-1.5 disabled:opacity-50 text-sm" variant="ghost">
                                {actionLoading === 'restore-to-acknowledged' ? <Loader2 size={14} className="animate-spin" /> : <CheckCheck size={14} />}
                                Restore to Acknowledged
                              </Button>
                            </div>
                        )}
                      </div>
                  )}
                </div>
            )}
          </SheetContent>
        </Sheet>

        {/* ─── Policy Dialog ──────────────────────────────────────── */}
        <Dialog open={policyDialogOpen} onOpenChange={setPolicyDialogOpen}>
          <DialogContent className="max-w-lg">
            <DialogHeader>
              <DialogTitle className="text-h2 text-[#1E293B]">{editingPolicy ? 'Edit Escalation Policy' : 'Create Escalation Policy'}</DialogTitle>
            </DialogHeader>
            <div className="space-y-4 mt-2">
              {policyError && (
                  <div className="flex items-center gap-2 text-body-sm text-[#B91C1C] bg-[#FEF2F2] border border-[#FECACA] rounded-lg px-3 py-2">
                    <AlertCircle size={14} />{policyError}
                  </div>
              )}
              <div>
                <label className="sh-label">Policy Name</label>
                <Input type="text" value={policyForm.name} onChange={e => setPolicyForm(f => ({ ...f, name: e.target.value }))} placeholder="e.g., Critical Alert Escalation" className="w-full" />
              </div>
              <div>
                <label className="sh-label">Client</label>
                <AppSelect className="w-full" aria-label="Client" value={policyForm.client_id}
                  onValueChange={(v) => setPolicyForm(f => ({ ...f, client_id: v }))}
                  placeholder="Select client..."
                  options={clients.map(c => ({ value: c.id, label: c.name }))} />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="sh-label">Trigger Severity</label>
                  <AppSelect className="w-full" aria-label="Trigger severity" value={policyForm.severity_filter}
                    onValueChange={(v) => setPolicyForm(f => ({ ...f, severity_filter: v as Severity }))}
                    options={[
                      { value: 'critical', label: 'Critical' }, { value: 'warning', label: 'Moderate' },
                      { value: 'informational', label: 'Informational' },
                    ]} />
                </div>
                <div>
                  <label className="sh-label">Delay (minutes)</label>
                  <Input type="number" min={1} max={1440} value={policyForm.escalation_delay_minutes} onChange={e => setPolicyForm(f => ({ ...f, escalation_delay_minutes: Number(e.target.value) }))} className="w-full" />
                </div>
              </div>
              <div>
                <label className="sh-label">Notify Via</label>
                <div className="flex flex-wrap gap-2">
                  {(['email', 'sms', 'whatsapp', 'webhook', 'in_app'] as NotificationChannel[]).map(ch => (
                      <button key={ch} type="button" onClick={() => toggleChannel(ch)}
                              className={`px-3 py-1.5 text-xs font-medium rounded-md border transition-all ${
                                  policyForm.notify_channels.includes(ch) ? 'bg-[rgba(13,148,136,0.08)] border-accent text-accent' : 'bg-white border-[#E2E8F0] text-[#64748B] hover:bg-[#F8FAFC]'
                              }`}>
                        {CHANNEL_LABELS[ch]}
                      </button>
                  ))}
                </div>
              </div>
              {policyForm.notify_channels.includes('webhook') && (
                  <div>
                    <label className="sh-label">Webhook URL</label>
                    <Input type="text" value={policyForm.webhook_url} onChange={e => setPolicyForm(f => ({ ...f, webhook_url: e.target.value }))} placeholder="https://hooks.example.com/alerts" className="w-full" />
                  </div>
              )}
              <div className="flex items-center justify-between py-1">
                <label className="text-body-sm font-medium text-[#1E293B]">Active</label>
                <Switch checked={policyForm.is_active} onCheckedChange={(v) => setPolicyForm(f => ({ ...f, is_active: v }))} />
              </div>
            </div>
            <DialogFooter className="mt-6">
              <Button onClick={() => setPolicyDialogOpen(false)} variant="ghost">Cancel</Button>
              <Button onClick={savePolicy} disabled={policySaving} className="flex items-center gap-2 disabled:opacity-50" variant="default">
                {policySaving && <Loader2 size={14} className="animate-spin" />}
                {editingPolicy ? 'Save Changes' : 'Create Policy'}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* ─── Delete Policy Confirmation ───────────────────────────── */}
        <Dialog open={!!deletePolicyTarget} onOpenChange={(o) => !o && setDeletePolicyTarget(null)}>
          <DialogContent className="max-w-[440px]">
            <DialogHeader>
              <DialogTitle className="text-h2 text-[#1E293B]">Delete Escalation Policy</DialogTitle>
            </DialogHeader>
            {deletePolicyTarget && (
                <p className="text-body-sm text-[#64748B] mt-2">
                  Delete <span className="font-medium text-[#1E293B]">{deletePolicyTarget.name}</span>? Alerts matching this policy will no longer escalate through it. This cannot be undone.
                </p>
            )}
            <DialogFooter className="mt-6">
              <Button onClick={() => setDeletePolicyTarget(null)} variant="ghost">Cancel</Button>
              <Button onClick={deletePolicy} className="bg-[#EF4444] hover:bg-[#DC2626] flex items-center gap-2" variant="default">
                <Trash2 size={14} />Delete
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {toast && (
            <AnimatePresence>
              <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />
            </AnimatePresence>
        )}
      </div>
  )
}

export default AlertsPage