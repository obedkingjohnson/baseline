import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { FC } from 'react'
import { motion } from 'framer-motion'
import {
    FileBarChart,
    ShieldCheck,
    TrendingUp,
    AlertTriangle,
    FileQuestion,
    FilePlus,
    Calendar,
    Search,
    FileText,
    RefreshCw,
    CheckCircle2,
    X,
    Clock,
    Loader2,
    Download,
    ExternalLink,
    Play,
    Power,
    PowerOff,
    Trash2,
    AlertCircle,
    Eye,
    LayoutTemplate,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import PageHeader from '@/components/PageHeader'
import AppSelect from '@/components/AppSelect'
import DataTable from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { apiFetch, apiFetchBlob } from '@/utils/api'
import ReportExportMenu from '@/components/ReportExportMenu'
import { useAuth } from '@/contexts/AuthContext'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { DateTimePicker } from '@/components/DateTimePicker'
import {
    Dialog,
    DialogClose,
    DialogContent,
    DialogHeader,
    DialogTitle,
    DialogFooter,
} from '@/components/ui/dialog'
import { OverlayCloseButton } from '@/components/OverlayCloseButton'

// ─── Animation config ─────────────────────────────────────────────

const easeOutExpo = [0.16, 1, 0.3, 1] as [number, number, number, number]

const staggerContainer = {
    hidden: {},
    show: { transition: { duration: 0.15 } },
}

const cardUp = {
    hidden: { y: 4 },
    show: { y: 0, transition: { duration: 0.15, ease: easeOutExpo } },
}

// ─── Types (mirrors app/schemas/report.py) ─────────────────────────

type ReportTemplateType = 'executive' | 'compliance' | 'capacity' | 'incident' | 'custom'
type ReportStatus = 'pending' | 'generating' | 'completed' | 'failed'
type ScheduleFrequency = 'once' | 'daily' | 'weekly' | 'monthly'

interface ReportTemplate {
    id: string
    name: ReportTemplateType
    description: string | null
    parameters_schema: Record<string, unknown>
}

interface ReportRecord {
    id: string
    client_id: string
    template_id: string
    template_name: ReportTemplateType | null
    parameters: Record<string, unknown>
    status: ReportStatus
    minio_path: string | null
    file_size: number | null
    generated_by: string | null
    generated_at: string | null
    completed_at: string | null
    error_message: string | null
    schedule_id?: string | null
    delivery_status?: string | null
    delivery_error?: string | null
    created_at: string | null
    updated_at: string | null
}

interface ReportSchedule {
    id: string
    client_id: string
    template_id: string
    template_name: ReportTemplateType | null
    name: string
    parameters: Record<string, unknown>
    frequency: ScheduleFrequency
    recipients: string[]
    next_run_at: string | null
    is_active: boolean
    last_run_at: string | null
    created_at: string
}

interface Client {
    id: string
    name: string
}

// Sentinel value for the "All Clients" option in the Generate Report modal.
// Not a real client id, handled specially in handleGenerate.
const ALL_CLIENTS_VALUE = '__all__'

// ─── Template display metadata (presentation only, not business data) ──

const TEMPLATE_META: Record<
    ReportTemplateType,
    { label: string; description: string; icon: typeof FileBarChart; iconBg: string; iconColor: string }
> = {
    executive: {
        label: 'Executive Summary',
        description: 'High-level health overview with key metrics and trends for leadership',
        icon: FileBarChart,
        iconBg: 'bg-[#E3F0E6]',
        iconColor: '#4E8A66',
    },
    compliance: {
        label: 'Compliance Audit',
        description: 'Detailed compliance status with control checks and audit findings',
        icon: ShieldCheck,
        iconBg: 'bg-[#E4EAF1]',
        iconColor: '#5C7394',
    },
    capacity: {
        label: 'Capacity Planning',
        description: 'Resource utilisation with growth projections and exhaustion forecasts',
        icon: TrendingUp,
        iconBg: 'bg-[#F4EBD7]',
        iconColor: '#A6854A',
    },
    incident: {
        label: 'Incident Analysis',
        description: 'Incident timeline, severity breakdown, and mean time to resolution',
        icon: AlertTriangle,
        iconBg: 'bg-[#F3E4E1]',
        iconColor: '#A35D58',
    },
    custom: {
        label: 'Custom Report',
        description: 'Ad-hoc report built from arbitrary parameters',
        icon: FileQuestion,
        iconBg: 'bg-[#F6F1EC]',
        iconColor: '#171717',
    },
}

const STATUS_META: Record<ReportStatus, { label: string; bg: string; text: string; border: string; icon: typeof CheckCircle2 }> = {
    completed: { label: 'Completed', bg: 'bg-[#E3F0E6]', text: 'text-[#1F6B45]', border: 'border-[#D3E4D8]', icon: CheckCircle2 },
    generating: { label: 'Generating', bg: 'bg-[#E4EAF1]', text: 'text-[#3D5278]', border: 'border-[#D3DCE6]', icon: RefreshCw },
    pending: { label: 'Pending', bg: 'bg-[#F6F4EF]', text: 'text-[#44403C]', border: 'border-[#E6E1D6]', icon: Clock },
    failed: { label: 'Failed', bg: 'bg-[#F3E4E1]', text: 'text-[#7A534E]', border: 'border-[#E7D4D0]', icon: X },
}

const FREQUENCY_LABELS: Record<ScheduleFrequency, string> = {
    once: 'One-time',
    daily: 'Daily',
    weekly: 'Weekly',
    monthly: 'Monthly',
}

// ─── Helpers ────────────────────────────────────────────────────────

function formatDateTime(iso: string | null): string {
    if (!iso) return '-'
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return '-'
    return d.toLocaleString(undefined, {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
    })
}

function formatBytes(bytes: number | null): string {
    if (bytes === null || bytes === undefined) return '-'
    if (bytes < 1024) return `${bytes} B`
    const units = ['KB', 'MB', 'GB']
    let val = bytes / 1024
    let i = 0
    while (val >= 1024 && i < units.length - 1) {
        val /= 1024
        i++
    }
    return `${val.toFixed(1)} ${units[i]}`
}

function calculateNextRun(freq: ScheduleFrequency, from: Date): Date {
    const next = new Date(from)
    if (freq === 'daily') next.setDate(next.getDate() + 1)
    else if (freq === 'weekly') next.setDate(next.getDate() + 7)
    else if (freq === 'monthly') next.setMonth(next.getMonth() + 1)
    return next
}

function toISODateTimeLocalValue(d: Date): string {
    const pad = (n: number) => String(n).padStart(2, '0')
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// ─── Status Badges ────────────────────────────────────────────────

const ReportStatusBadge: FC<{ status: ReportStatus }> = ({ status }) => {
    const c = STATUS_META[status]
    const Icon = c.icon
    return (
        <span className={`inline-flex items-center gap-1 px-2 py-0.5 text-xs font-medium border rounded-md ${c.bg} ${c.text} ${c.border}`}>
      <Icon size={12} className={status === 'generating' ? 'animate-spin' : ''} />
            {c.label}
    </span>
    )
}

const ScheduleActiveBadge: FC<{ active: boolean }> = ({ active }) => (
    <span
        className={`inline-flex items-center gap-1 px-2 py-0.5 text-xs font-medium border rounded-md ${
            active ? 'bg-[#ECFDF5] text-[#047857] border-[#A7F3D0]' : 'bg-[#EFEBE4] text-[#57534E] border-[#E7E3DC]'
        }`}
    >
    {active ? <Power size={12} /> : <PowerOff size={12} />}
        {active ? 'Active' : 'Paused'}
  </span>
)

// ─── Main Page ────────────────────────────────────────────────────

const ReportsPage: FC = () => {
    const { user } = useAuth()

    // ── Reference data ──
    const [templates, setTemplates] = useState<ReportTemplate[]>([])
    const [templatesError, setTemplatesError] = useState<string | null>(null)
    const [clients, setClients] = useState<Client[]>([])
    const [assets, setAssets] = useState<{ id: string; hostname: string; tenant_id?: string }[]>([])
    const [generateAssetIds, setGenerateAssetIds] = useState<string[]>([])
    const [clientsError, setClientsError] = useState<string | null>(null)

    // ── Recent reports ──
    const [reports, setReports] = useState<ReportRecord[]>([])
    const [reportsLoading, setReportsLoading] = useState(true)
    const [reportsError, setReportsError] = useState<string | null>(null)
    const [searchQuery, setSearchQuery] = useState('')
    const [statusFilter, setStatusFilter] = useState<string>('all')
    const [templateFilter, setTemplateFilter] = useState<string>('all')

    // ── Schedules ──
    const [schedules, setSchedules] = useState<ReportSchedule[]>([])
    const [schedulesLoading, setSchedulesLoading] = useState(true)
    const [schedulesError, setSchedulesError] = useState<string | null>(null)

    // ── Generate Report Modal ──
    const [generateOpen, setGenerateOpen] = useState(false)
    const [generateTemplateId, setGenerateTemplateId] = useState('')
    const [generateClientId, setGenerateClientId] = useState('')
    const [dateStart, setDateStart] = useState(() => {
        const d = new Date()
        d.setDate(d.getDate() - 30)
        return d.toISOString().slice(0, 10)
    })
    const [dateEnd, setDateEnd] = useState(() => new Date().toISOString().slice(0, 10))
    const [isGenerating, setIsGenerating] = useState(false)
    const [generateError, setGenerateError] = useState<string | null>(null)
    const [generateProgress, setGenerateProgress] = useState<string | null>(null)

    // ── Schedule Modal ──
    const [scheduleOpen, setScheduleOpen] = useState(false)
    const [scheduleTemplateId, setScheduleTemplateId] = useState('')
    const [scheduleClientId, setScheduleClientId] = useState('')
    const [scheduleName, setScheduleName] = useState('')
    const [scheduleFrequency, setScheduleFrequency] = useState<ScheduleFrequency>('weekly')
    const [scheduleNextRun, setScheduleNextRun] = useState(() => toISODateTimeLocalValue(new Date()))
    const [scheduleRecipients, setScheduleRecipients] = useState('')
    const [scheduleActive, setScheduleActive] = useState(true)
    const [isSavingSchedule, setIsSavingSchedule] = useState(false)
    const [scheduleFormError, setScheduleFormError] = useState<string | null>(null)

    // ── Preview Modal ──
    const [previewOpen, setPreviewOpen] = useState(false)
    const [previewReport, setPreviewReport] = useState<ReportRecord | null>(null)
    const [previewUrl, setPreviewUrl] = useState<string | null>(null)
    const [previewLoading, setPreviewLoading] = useState(false)
    const [previewError, setPreviewError] = useState<string | null>(null)
    // Blob object URLs must be revoked manually or they leak, track the
    // current one so we can clean it up before creating the next.
    const previewObjectUrlRef = useRef<string | null>(null)

    // ── Delete Report Confirmation ──
    const [deleteTarget, setDeleteTarget] = useState<ReportRecord | null>(null)
    const [isDeletingReport, setIsDeletingReport] = useState(false)
    const [deleteReportError, setDeleteReportError] = useState<string | null>(null)

    // ── Delete Schedule Confirmation ──
    const [deleteScheduleTarget, setDeleteScheduleTarget] = useState<ReportSchedule | null>(null)
    const [isDeletingSchedule, setIsDeletingSchedule] = useState(false)
    const [deleteScheduleError, setDeleteScheduleError] = useState<string | null>(null)

    // ─── Lookups ────────────────────────────────────────────────────

    const clientById = useMemo(() => {
        const map = new Map<string, string>()
        clients.forEach(c => map.set(c.id, c.name))
        return map
    }, [clients])

    const clientName = useCallback(
        (id: string) => clientById.get(id) || `Client ${id.slice(0, 8)}`,
        [clientById]
    )

    const templateLabel = useCallback(
        (name: ReportTemplateType | null) => (name ? TEMPLATE_META[name]?.label ?? name : 'Unknown Template'),
        []
    )

    // ─── Data fetching ──────────────────────────────────────────────

    const fetchTemplates = useCallback(async () => {
        try {
            const data = await apiFetch('/api/v1/reports/templates')
            setTemplates(data)
            setTemplatesError(null)
        } catch (err) {
            setTemplatesError(err instanceof Error ? err.message : 'Failed to load report templates')
        }
    }, [])

    const fetchClients = useCallback(async () => {
        try {
            // Trailing slash matters here, core-service's clients route is
            // registered as "/api/v1/clients/" (confirmed from other pages in
            // this app), and hitting it without the slash triggers a redirect
            // that the browser's fetch() surfaces as a generic "Failed to fetch".
            const data = await apiFetch('/api/v1/clients/')
            // Some list endpoints in this app return a bare array, others return
            // a paginated envelope like { items: [...], total, page, ... }, be
            // resilient to either shape rather than assuming one.
            const list: Client[] = Array.isArray(data) ? data : (data?.items ?? [])
            setClients(list)
            setClientsError(null)
            const assetData = await apiFetch('/api/v1/assets/').catch(() => [])
            const assetList = Array.isArray(assetData) ? assetData : (assetData?.items ?? [])
            setAssets(assetList.map((a: any) => ({ id: a.id, hostname: a.hostname, tenant_id: a.tenant_id || a.client_id })))
        } catch (err) {
            setClientsError(err instanceof Error ? err.message : 'Failed to load clients')
        }
    }, [])

    const fetchReports = useCallback(async (opts?: { silent?: boolean }) => {
        if (!opts?.silent) setReportsLoading(true)
        try {
            const params = new URLSearchParams()
            if (templateFilter !== 'all') params.set('template_id', templateFilter)
            if (statusFilter !== 'all') params.set('status', statusFilter)
            params.set('page', '1')
            params.set('page_size', '100')

            const data = await apiFetch(`/api/v1/reports/?${params.toString()}`)
            setReports(data.items)
            setReportsError(null)
        } catch (err) {
            setReportsError(err instanceof Error ? err.message : 'Failed to load reports')
        } finally {
            if (!opts?.silent) setReportsLoading(false)
        }
    }, [templateFilter, statusFilter])

    const fetchSchedules = useCallback(async () => {
        setSchedulesLoading(true)
        try {
            const data = await apiFetch('/api/v1/reports/schedules')
            setSchedules(data)
            setSchedulesError(null)
        } catch (err) {
            setSchedulesError(err instanceof Error ? err.message : 'Failed to load report schedules')
        } finally {
            setSchedulesLoading(false)
        }
    }, [])

    useEffect(() => {
        fetchTemplates()
        fetchClients()
        fetchSchedules()
    }, [fetchTemplates, fetchClients, fetchSchedules])

    useEffect(() => {
        fetchReports()
    }, [fetchReports])

    // Poll while any report is still pending/generating
    const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)
    useEffect(() => {
        const hasActive = reports.some(r => r.status === 'pending' || r.status === 'generating')
        if (hasActive && !pollRef.current) {
            pollRef.current = setInterval(() => fetchReports({ silent: true }), 5000)
        } else if (!hasActive && pollRef.current) {
            clearInterval(pollRef.current)
            pollRef.current = null
        }
        return () => {
            if (pollRef.current) {
                clearInterval(pollRef.current)
                pollRef.current = null
            }
        }
    }, [reports, fetchReports])

    // ─── Derived: templates with computed "last generated" from real reports ──

    const templateCards = useMemo(() => {
        return templates.map(tpl => {
            const related = reports
                .filter(r => r.template_id === tpl.id && r.status === 'completed')
                .sort((a, b) => new Date(b.generated_at || 0).getTime() - new Date(a.generated_at || 0).getTime())
            const meta = TEMPLATE_META[tpl.name] ?? TEMPLATE_META.custom
            return {
                ...tpl,
                meta,
                lastGenerated: related[0]?.generated_at ?? null,
            }
        })
    }, [templates, reports])

    // ─── Filtering (search is client-side over constructed display name) ──

    const filteredReports = useMemo(() => {
        return reports.filter(r => {
            if (!searchQuery) return true
            const display = `${templateLabel(r.template_name)} ${clientName(r.client_id)}`.toLowerCase()
            return display.includes(searchQuery.toLowerCase())
        })
    }, [reports, searchQuery, templateLabel, clientName])

    // ─── Generate Report ────────────────────────────────────────────

    const openGenerateModal = (templateId?: string) => {
        setGenerateTemplateId(templateId || '')
        setGenerateClientId('')
        setGenerateError(null)
        setGenerateProgress(null)
        setGenerateOpen(true)
    }

    const generateOneReport = async (clientId: string) => {
        await apiFetch('/api/v1/reports/generate', {
            method: 'POST',
            body: JSON.stringify({
                client_id: clientId,
                template_id: generateTemplateId,
                parameters: {
                    date_range: { start: dateStart, end: dateEnd },
                    ...(generateAssetIds.length ? { asset_ids: generateAssetIds.filter(id => assets.find(a => a.id === id)?.tenant_id === clientId) } : {}),
                },
                generated_by: user?.id ?? null,
            }),
        })
    }

    const handleGenerate = async () => {
        if (!generateTemplateId || !generateClientId) return
        setIsGenerating(true)
        setGenerateError(null)
        setGenerateProgress(null)
        try {
            if (generateClientId === ALL_CLIENTS_VALUE) {
                // Backend generates one report per client at a time (client_id is
                // required, non-nullable), so "All Clients" fans out a request
                // per client rather than a single bulk call.
                if (clients.length === 0) {
                    throw new Error('No clients available to generate reports for')
                }
                let completed = 0
                let failed = 0
                for (const client of clients) {
                    try {
                        await generateOneReport(client.id)
                        completed += 1
                    } catch {
                        failed += 1
                    }
                    setGenerateProgress(`Started ${completed + failed} of ${clients.length}...`)
                }
                if (failed > 0) {
                    setGenerateError(`${failed} of ${clients.length} client report(s) failed to start. ${completed} started successfully.`)
                } else {
                    setGenerateOpen(false)
                }
            } else {
                await generateOneReport(generateClientId)
                setGenerateOpen(false)
            }
            await fetchReports()
        } catch (err) {
            setGenerateError(err instanceof Error ? err.message : 'Failed to start report generation')
        } finally {
            setIsGenerating(false)
            setGenerateProgress(null)
        }
    }

    // ─── Schedules ──────────────────────────────────────────────────

    const openScheduleModal = () => {
        setScheduleTemplateId('')
        setScheduleClientId('')
        setScheduleName('')
        setScheduleFrequency('weekly')
        setScheduleNextRun(toISODateTimeLocalValue(new Date()))
        setScheduleRecipients('')
        setScheduleActive(true)
        setScheduleFormError(null)
        setScheduleOpen(true)
    }

    const nextRunPreview = useMemo(() => {
        const start = new Date(scheduleNextRun)
        if (Number.isNaN(start.getTime())) return []
        if (scheduleFrequency === 'once') return [start]
        const runs = [start]
        let cur = start
        for (let i = 0; i < 4; i++) {
            cur = calculateNextRun(scheduleFrequency, cur)
            runs.push(cur)
        }
        return runs
    }, [scheduleNextRun, scheduleFrequency])

    const handleSaveSchedule = async () => {
        if (!scheduleTemplateId || !scheduleClientId || !scheduleName.trim()) return
        setIsSavingSchedule(true)
        setScheduleFormError(null)
        try {
            const recipients = scheduleRecipients
                .split(',')
                .map(s => s.trim())
                .filter(Boolean)

            await apiFetch('/api/v1/reports/schedules', {
                method: 'POST',
                body: JSON.stringify({
                    client_id: scheduleClientId,
                    template_id: scheduleTemplateId,
                    name: scheduleName.trim(),
                    parameters: {},
                    frequency: scheduleFrequency,
                    recipients,
                    next_run_at: new Date(scheduleNextRun).toISOString(),
                    is_active: scheduleActive,
                }),
            })
            setScheduleOpen(false)
            await fetchSchedules()
        } catch (err) {
            setScheduleFormError(err instanceof Error ? err.message : 'Failed to save schedule')
        } finally {
            setIsSavingSchedule(false)
        }
    }

    const handleToggleSchedule = async (schedule: ReportSchedule) => {
        try {
            await apiFetch(`/api/v1/reports/schedules/${schedule.id}`, {
                method: 'PUT',
                body: JSON.stringify({ is_active: !schedule.is_active }),
            })
            await fetchSchedules()
        } catch {
            // surfaced via list error state on next refresh
        }
    }

    const handleTriggerSchedule = async (schedule: ReportSchedule) => {
        try {
            await apiFetch(`/api/v1/reports/schedules/${schedule.id}/trigger`, { method: 'POST' })
            await fetchReports()
        } catch {
            // no-op, trigger failures aren't fatal to the page
        }
    }

    const handleDeleteSchedule = async () => {
        if (!deleteScheduleTarget) return
        setIsDeletingSchedule(true)
        setDeleteScheduleError(null)
        try {
            await apiFetch(`/api/v1/reports/schedules/${deleteScheduleTarget.id}`, { method: 'DELETE' })
            setDeleteScheduleTarget(null)
            await fetchSchedules()
        } catch (err) {
            setDeleteScheduleError(err instanceof Error ? err.message : 'Failed to delete schedule')
        } finally {
            setIsDeletingSchedule(false)
        }
    }

    // ─── Preview / Download ─────────────────────────────────────────

    // Revoke the last blob URL on unmount so it doesn't leak.
    useEffect(() => {
        return () => {
            if (previewObjectUrlRef.current) {
                URL.revokeObjectURL(previewObjectUrlRef.current)
            }
        }
    }, [])

    const openPreview = async (report: ReportRecord) => {
        // Revoke whatever blob URL was showing before, if any.
        if (previewObjectUrlRef.current) {
            URL.revokeObjectURL(previewObjectUrlRef.current)
            previewObjectUrlRef.current = null
        }

        setPreviewReport(report)
        setPreviewOpen(true)
        setPreviewUrl(null)
        setPreviewError(null)

        if (report.status !== 'completed') return

        setPreviewLoading(true)
        try {
            // apiFetch can't be used here, it always parses JSON, and this
            // endpoint streams raw PDF bytes. A plain <iframe src> or <a href>
            // pointing directly at the API also won't work, since Kong requires
            // an Authorization header that only a real fetch() call can attach.
            const blob = await apiFetchBlob(`/api/v1/reports/${report.id}/download`)
            const objectUrl = URL.createObjectURL(blob)
            previewObjectUrlRef.current = objectUrl
            setPreviewUrl(objectUrl)
        } catch (err) {
            setPreviewError(err instanceof Error ? err.message : 'Failed to load report file')
        } finally {
            setPreviewLoading(false)
        }
    }

    // ─── Delete Report ──────────────────────────────────────────────

    const handleDeleteReport = async () => {
        if (!deleteTarget) return
        setIsDeletingReport(true)
        setDeleteReportError(null)
        try {
            await apiFetch(`/api/v1/reports/${deleteTarget.id}`, { method: 'DELETE' })
            setDeleteTarget(null)
            await fetchReports()
        } catch (err) {
            setDeleteReportError(err instanceof Error ? err.message : 'Failed to delete report')
        } finally {
            setIsDeletingReport(false)
        }
    }

    // ─── Table Columns ──────────────────────────────────────────────

    const recentColumns: Column<ReportRecord>[] = [
        { key: 'name', header: 'Report', width: '13%', sortable: false, render: r => <span className="font-medium text-[#1C1917]">{templateLabel(r.template_name)}</span> },
        { key: 'client', header: 'Client', width: '12%', render: r => <span className="text-body-sm text-[#57534E]">{clientName(r.client_id)}</span> },
        { key: 'created_at', header: 'Requested At', width: '14%', nowrap: true, render: r => <span className="text-body-sm text-[#57534E]">{formatDateTime(r.created_at)}</span> },
        { key: 'completed_at', header: 'Completed At', width: '14%', nowrap: true, render: r => <span className="text-body-sm text-[#57534E]">{formatDateTime(r.completed_at)}</span> },
        { key: 'file_size', header: 'Size', width: '7%', nowrap: true, render: r => <span className="text-body-sm text-[#57534E]">{formatBytes(r.file_size)}</span> },
        { key: 'delivery', header: 'Email delivery', width: '14%', render: r => {
            if (!r.schedule_id && !r.delivery_status) return <span className="text-xs text-[#6B6560]">Not scheduled</span>
            const label = r.delivery_status === 'sent' ? 'Sent' : r.delivery_status === 'failed' ? 'Failed' : r.delivery_status === 'not_configured' ? 'Mail not configured' : r.delivery_status === 'no_recipients' ? 'No recipients' : (r.delivery_status || 'Waiting')
            return <div className="min-w-0 text-xs break-words"><div className={r.delivery_status === 'failed' || r.delivery_status === 'not_configured' ? 'text-[#B91C1C]' : 'text-[#1C1917]'}>{label}</div>{r.delivery_error && <div className="mt-0.5 break-words text-[#B91C1C]">{r.delivery_error}</div>}{r.schedule_id && r.status === 'completed' && <button className="mt-1 text-[#171717] hover:underline" onClick={async () => { try { await apiFetch(`/api/v1/reports/${r.id}/resend`, { method: 'POST' }); await fetchReports() } catch (e: any) { setReportsError(e?.message || 'Could not resend') } }}>Resend</button>}</div>
        } },
        { key: 'status', header: 'Status', width: '10%', nowrap: true, render: r => <ReportStatusBadge status={r.status} /> },
        {
            key: 'actions',
            header: 'Actions',
            width: '16%',
            nowrap: true,
            render: r => (
                <div className="flex items-center justify-start gap-2">
                    {r.status !== 'failed' && (
                        <Button
                            onClick={() => openPreview(r)}
                            className="border border-[#E7E3DC] flex items-center gap-1.5 text-xs px-2.5 py-1.5"
                         variant="ghost">
                            <Eye size={13} />
                            View Report
                        </Button>
                    )}
                    {(user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN') && (
                        <Button title="Delete" onClick={() => setDeleteTarget(r)} className="p-1.5 text-[#EF4444]" variant="ghost">
                            <Trash2 size={14} />
                        </Button>
                    )}
                </div>
            ),
        },
    ]

    const scheduleColumns: Column<ReportSchedule>[] = [
        { key: 'name', header: 'Name', width: '18%', render: s => <span className="font-medium text-[#1C1917]">{s.name}</span> },
        { key: 'template', header: 'Template', width: '14%', render: s => <span className="text-body-sm text-[#57534E]">{templateLabel(s.template_name)}</span> },
        { key: 'client', header: 'Client', width: '16%', render: s => <span className="text-body-sm text-[#57534E]">{clientName(s.client_id)}</span> },
        { key: 'frequency', header: 'Frequency', width: '12%', nowrap: true, render: s => <span className="text-body-sm text-[#57534E]">{FREQUENCY_LABELS[s.frequency]}</span> },
        { key: 'next_run_at', header: 'Next Run', width: '16%', nowrap: true, render: s => <span className="text-body-sm text-[#57534E]">{formatDateTime(s.next_run_at)}</span> },
        { key: 'status', header: 'Status', width: '12%', nowrap: true, render: s => <ScheduleActiveBadge active={s.is_active} /> },
        {
            key: 'actions',
            header: 'Actions',
            width: '12%',
            nowrap: true,
            render: s => (
                <div className="flex items-center gap-1">
                    {user?.role !== 'READ_ONLY' && (
                        <>
                            <Button title="Run now" onClick={() => handleTriggerSchedule(s)} className="p-1.5" variant="ghost">
                                <Play size={14} />
                            </Button>
                            <Button title={s.is_active ? 'Pause' : 'Resume'} onClick={() => handleToggleSchedule(s)} className="p-1.5" variant="ghost">
                                {s.is_active ? <PowerOff size={14} /> : <Power size={14} />}
                            </Button>
                        </>
                    )}
                    {(user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN') && (
                        <Button title="Delete" onClick={() => setDeleteScheduleTarget(s)} className="p-1.5 text-[#EF4444]" variant="ghost">
                            <Trash2 size={14} />
                        </Button>
                    )}
                </div>
            ),
        },
    ]

    const generateDisabled = isGenerating || !generateTemplateId || !generateClientId
    const scheduleSaveDisabled = isSavingSchedule || !scheduleTemplateId || !scheduleClientId || !scheduleName.trim()

    return (
        <div>
            {/* ─── Page Header ──────────────────────────────────────────── */}
            <PageHeader
                title="Reporting"
                subtitle="Generate and schedule system health reports"
                actions={
                    user?.role === 'READ_ONLY' ? undefined : (
                        <>
                            <Button onClick={openScheduleModal} className="flex items-center gap-2" variant="outline">
                                <Calendar size={16} />
                                Schedule
                            </Button>
                            <Button variant="outline" asChild>
                                <Link to="/reports/builder" className="flex items-center gap-2">
                                    <LayoutTemplate size={16} />
                                    Report builder
                                </Link>
                            </Button>
                            <Button onClick={() => openGenerateModal()} className="flex items-center gap-2" variant="default">
                                <FilePlus size={16} />
                                Create Report
                            </Button>
                        </>
                    )
                }
            />

            {/* ─── Report Templates Section ─────────────────────────────── */}
            {user?.role !== 'READ_ONLY' && (
            <div className="mb-8">
                <h2 className="text-h2 text-[#1C1917] mb-4">Report Templates</h2>
                {templatesError && (
                    <div className="flex items-center gap-2 text-body-sm text-[#B91C1C] bg-[#FEF2F2] border border-[#FECACA] rounded-lg px-4 py-3 mb-4">
                        <AlertCircle size={16} />
                        {templatesError}
                        <button onClick={fetchTemplates} className="ml-auto underline">Retry</button>
                    </div>
                )}
                {!templatesError && templates.length === 0 ? (
                    <div className="sh-card p-8 text-center text-body-sm text-[#57534E]">
                        No report templates configured yet.
                    </div>
                ) : (
                    <motion.div
                        variants={staggerContainer}
                        initial="hidden"
                        animate="show"
                        className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-5"
                    >
                        {templateCards.map(tpl => {
                            const Icon = tpl.meta.icon
                            return (
                                <motion.div key={tpl.id} variants={cardUp} className="sh-card sh-card-hover p-6 flex h-full flex-col">
                                    <Icon size={16} className="text-[#57534E]" />

                                    <h3 className="text-h3 text-[#1C1917] mt-3">{tpl.meta.label}</h3>
                                    <p className="text-body-sm text-[#57534E] mt-1 line-clamp-2">
                                        {tpl.description || tpl.meta.description}
                                    </p>

                                    <div className="mt-3 text-caption text-[#57534E]">
                                        {tpl.lastGenerated ? `Last generated: ${formatDateTime(tpl.lastGenerated)}` : 'Never generated'}
                                    </div>

                                    <div className="mt-auto pt-4">
                                        <Button
                                            onClick={() => openGenerateModal(tpl.id)}
                                            className="border border-[#171717] text-[#171717] hover:bg-[rgba(23,23,23,0.06)] flex items-center justify-center gap-2 text-sm font-medium rounded-button py-2 transition-all duration-150"
                                            variant="ghost">
                                            <Play size={14} />
                                            Generate Now
                                        </Button>
                                    </div>
                                </motion.div>
                            )
                        })}
                    </motion.div>
                )}
            </div>
            )}

            {/* ─── Recent Reports Section ───────────────────────────────── */}
            {reportsError && (
                <div className="mb-4 flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-body-sm text-[#B91C1C]">
                    <AlertCircle size={16} />
                    {reportsError}
                    <button onClick={() => fetchReports()} className="ml-auto underline">Retry</button>
                </div>
            )}
            <DataTable
                fit
                toolbar={
                    <>
                        <h2 className="text-h2 text-[#1C1917]">Recently Generated Reports</h2>
                        <div className="flex w-full min-w-0 flex-col gap-2 sm:w-auto sm:flex-row sm:flex-nowrap sm:items-center">
                            <div className="relative">
                                <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#6B6560]" />
                                <Input
                                    type="text"
                                    placeholder="Search reports..."
                                    value={searchQuery}
                                    onChange={e => setSearchQuery(e.target.value)}
                                    className="h-8 w-[200px] pl-8 text-xs"
                                />
                            </div>
                            <AppSelect
                                size="sm"
                                aria-label="Filter by type"
                                value={templateFilter}
                                onValueChange={setTemplateFilter}
                                options={[
                                    { value: 'all', label: 'All Types' },
                                    ...templates.map(t => ({ value: t.id, label: TEMPLATE_META[t.name]?.label ?? t.name })),
                                ]}
                            />
                            <AppSelect
                                size="sm"
                                aria-label="Filter by status"
                                value={statusFilter}
                                onValueChange={setStatusFilter}
                                options={[
                                    { value: 'all', label: 'All Status' },
                                    { value: 'pending', label: 'Pending' },
                                    { value: 'generating', label: 'Generating' },
                                    { value: 'completed', label: 'Completed' },
                                    { value: 'failed', label: 'Failed' },
                                ]}
                            />
                            <Button onClick={() => fetchReports()} className="p-1.5" title="Refresh" variant="ghost">
                                <RefreshCw size={14} className={reportsLoading ? 'animate-spin' : ''} />
                            </Button>
                        </div>
                    </>
                }
                columns={recentColumns}
                data={filteredReports}
                keyExtractor={r => r.id}
                pageSize={7}
                isLoading={reportsLoading}
                emptyIcon="/empty-state-assets.svg"
                emptyTitle="No reports generated yet"
                emptyMessage="Generate your first report from the templates above."
            />

            {/* ─── Scheduled Reports Section ────────────────────────────── */}
            <div className="mt-8">
                {schedulesError && (
                    <div className="mb-4 flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-body-sm text-[#B91C1C]">
                        <AlertCircle size={16} />
                        {schedulesError}
                        <button onClick={fetchSchedules} className="ml-auto underline">Retry</button>
                    </div>
                )}
                <DataTable
                    fit
                    toolbar={
                        <>
                            <h2 className="text-h2 text-[#1C1917]">Scheduled Reports</h2>
                            <Button onClick={() => fetchSchedules()} className="p-1.5" title="Refresh" variant="ghost">
                                <RefreshCw size={14} className={schedulesLoading ? 'animate-spin' : ''} />
                            </Button>
                        </>
                    }
                    columns={scheduleColumns}
                    data={schedules}
                    keyExtractor={s => s.id}
                    pageSize={5}
                    isLoading={schedulesLoading}
                    emptyIcon="/empty-state-assets.svg"
                    emptyTitle="No scheduled reports"
                    emptyMessage="Set up a recurring report using the Schedule button above."
                />
            </div>

            {/* ─── Generate Report Modal ────────────────────────────────── */}
            <Dialog open={generateOpen} onOpenChange={setGenerateOpen}>
                <DialogContent className="flex max-h-[85vh] max-w-[560px] flex-col overflow-hidden">
                    <DialogHeader>
                        <DialogTitle className="text-h2 text-[#1C1917]">Generate Report</DialogTitle>
                    </DialogHeader>

                    <div className="mt-2 min-h-0 flex-1 space-y-4 overflow-y-auto">
                        {generateError && (
                            <div className="flex items-center gap-2 text-body-sm text-[#B91C1C] bg-[#FEF2F2] border border-[#FECACA] rounded-lg px-3 py-2">
                                <AlertCircle size={14} />
                                {generateError}
                            </div>
                        )}

                        <div>
                            <label className="sh-label">Template</label>
                            <AppSelect
                                className="w-full"
                                aria-label="Template"
                                value={generateTemplateId}
                                onValueChange={setGenerateTemplateId}
                                placeholder="Select a template..."
                                options={templates.map(t => ({ value: t.id, label: TEMPLATE_META[t.name]?.label ?? t.name }))}
                            />
                        </div>

                        <div>
                            <label className="sh-label">Client</label>
                            <AppSelect
                                className="w-full"
                                aria-label="Client"
                                value={generateClientId}
                                onValueChange={setGenerateClientId}
                                placeholder="Select a client..."
                                options={[
                                    { value: ALL_CLIENTS_VALUE, label: 'All Clients' },
                                    ...clients.map(c => ({ value: c.id, label: c.name })),
                                ]}
                            />
                            {clientsError && <p className="text-caption text-[#B91C1C] mt-1">{clientsError}</p>}
                            {generateClientId && generateClientId !== ALL_CLIENTS_VALUE && (
                                <div className="mt-3">
                                    <div className="text-xs text-[#57534E] mb-1">Assets (leave unticked for every asset of this client)</div>
                                    <div className="max-h-36 overflow-auto space-y-1">
                                        {assets.filter(a => a.tenant_id === generateClientId).map(a => (
                                            <label key={a.id} className="flex items-center gap-2 text-sm text-[#1C1917]">
                                                <input type="checkbox" checked={generateAssetIds.includes(a.id)} onChange={(e) => setGenerateAssetIds(prev => e.target.checked ? [...prev, a.id] : prev.filter(id => id !== a.id))} />
                                                {a.hostname}
                                            </label>
                                        ))}
                                        {assets.filter(a => a.tenant_id === generateClientId).length === 0 && <p className="text-xs text-[#6B6560]">No assets for this client.</p>}
                                    </div>
                                </div>
                            )}
                            {generateClientId === ALL_CLIENTS_VALUE && !clientsError && (
                                <p className="text-caption text-[#57534E] mt-1">
                                    Will start a separate report for each of the {clients.length} client{clients.length === 1 ? '' : 's'}.
                                </p>
                            )}
                        </div>

                        <div>
                            <label className="sh-label">Date Range</label>
                            <div className="grid grid-cols-2 gap-4 min-w-0">
                                <DateTimePicker mode="date" aria-label="Date range start" value={dateStart} onChange={setDateStart} className="w-full min-w-0" />
                                <DateTimePicker mode="date" aria-label="Date range end" value={dateEnd} onChange={setDateEnd} className="w-full min-w-0" />
                            </div>
                        </div>
                    </div>

                    <DialogFooter className="mt-6">
                        <Button onClick={() => setGenerateOpen(false)} variant="ghost">Cancel</Button>
                        <Button
                            onClick={handleGenerate}
                            disabled={generateDisabled}
                            className="flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
                         variant="default">
                            {isGenerating ? (
                                <>
                                    <Loader2 size={14} className="animate-spin" />
                                    {generateProgress || 'Starting...'}
                                </>
                            ) : (
                                <>
                                    <FileText size={14} />
                                    Generate Report
                                </>
                            )}
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>

            {/* ─── Schedule Report Modal ────────────────────────────────── */}
            <Dialog open={scheduleOpen} onOpenChange={setScheduleOpen}>
                <DialogContent className="flex max-h-[85vh] max-w-[560px] flex-col overflow-hidden">
                    <DialogHeader>
                        <DialogTitle className="text-h2 text-[#1C1917]">Schedule Report</DialogTitle>
                    </DialogHeader>

                    <div className="mt-2 min-h-0 flex-1 space-y-4 overflow-y-auto">
                        {scheduleFormError && (
                            <div className="flex items-center gap-2 text-body-sm text-[#B91C1C] bg-[#FEF2F2] border border-[#FECACA] rounded-lg px-3 py-2">
                                <AlertCircle size={14} />
                                {scheduleFormError}
                            </div>
                        )}

                        <div>
                            <label className="sh-label">Schedule Name</label>
                            <Input
                                type="text"
                                value={scheduleName}
                                onChange={e => setScheduleName(e.target.value)}
                                placeholder="e.g. Weekly Executive Summary"
                                className="w-full"
                            />
                        </div>

                        <div>
                            <label className="sh-label">Report Template</label>
                            <AppSelect
                                className="w-full"
                                aria-label="Report template"
                                value={scheduleTemplateId}
                                onValueChange={setScheduleTemplateId}
                                placeholder="Select a template..."
                                options={templates.map(t => ({ value: t.id, label: TEMPLATE_META[t.name]?.label ?? t.name }))}
                            />
                        </div>

                        <div>
                            <label className="sh-label">Client</label>
                            <AppSelect
                                className="w-full"
                                aria-label="Client"
                                value={scheduleClientId}
                                onValueChange={setScheduleClientId}
                                placeholder="Select a client..."
                                options={clients.map(c => ({ value: c.id, label: c.name }))}
                            />
                        </div>

                        <div>
                            <label className="sh-label">Frequency</label>
                            <div className="grid grid-cols-4 gap-2">
                                {(['once', 'daily', 'weekly', 'monthly'] as const).map(f => (
                                    <button
                                        key={f}
                                        onClick={() => setScheduleFrequency(f)}
                                        className={`px-3 py-2 rounded-button border text-sm font-medium transition-all text-center ${
                                            scheduleFrequency === f
                                                ? 'border-accent bg-[rgba(23,23,23,0.06)] text-accent'
                                                : 'border-[#E7E3DC] text-[#57534E] hover:bg-[#F7F5F2]'
                                        }`}
                                    >
                                        {FREQUENCY_LABELS[f]}
                                    </button>
                                ))}
                            </div>
                        </div>

                        <div>
                            <label className="sh-label">First Run</label>
                            <DateTimePicker
                                mode="datetime"
                                aria-label="First run"
                                value={scheduleNextRun}
                                onChange={setScheduleNextRun}
                                className="w-full"
                            />
                        </div>

                        <div>
                            <label className="sh-label">Recipients (comma-separated emails)</label>
                            <Input
                                type="text"
                                value={scheduleRecipients}
                                onChange={e => setScheduleRecipients(e.target.value)}
                                placeholder="alex@example.com, ops@example.com"
                                className="w-full"
                            />
                        </div>

                        <div className="flex items-center justify-between py-2">
                            <label className="text-body-sm font-medium text-[#1C1917]">Enabled</label>
                            <input
                                type="checkbox"
                                checked={scheduleActive}
                                onChange={e => setScheduleActive(e.target.checked)}
                                className="rounded border-[#E7E3DC] w-4 h-4 accent-[#171717]"
                            />
                        </div>

                        {nextRunPreview.length > 0 && (
                            <div className="bg-[#F7F5F2] rounded-lg p-4">
                                <p className="text-caption text-[#57534E] font-medium mb-2">
                                    {scheduleFrequency === 'once' ? 'SCHEDULED RUN' : 'NEXT SCHEDULED RUNS'}
                                </p>
                                <div className="space-y-1.5">
                                    {nextRunPreview.map((d, i) => (
                                        <div key={i} className="flex items-center gap-2 text-body-sm text-[#1C1917]">
                                            <Clock size={12} className="text-[#6B6560]" />
                                            {formatDateTime(d.toISOString())}
                                        </div>
                                    ))}
                                </div>
                            </div>
                        )}
                    </div>

                    <DialogFooter className="mt-6">
                        <Button onClick={() => setScheduleOpen(false)} variant="ghost">Cancel</Button>
                        <Button
                            onClick={handleSaveSchedule}
                            disabled={scheduleSaveDisabled}
                            className="flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
                         variant="default">
                            {isSavingSchedule ? <Loader2 size={14} className="animate-spin" /> : <Calendar size={14} />}
                            Save Schedule
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>

            {/* ─── Report Preview Modal ─────────────────────────────────── */}
            <Dialog open={previewOpen} onOpenChange={setPreviewOpen}>
                <DialogContent showCloseButton={false} className="max-w-[900px] max-h-[90vh] overflow-y-auto p-0">
                    {previewReport && (
                        <div className="flex flex-col">
                            <div className="sticky top-0 z-10 bg-white border-b border-[#E7E3DC] px-6 py-4 flex items-center justify-between">
                                <div>
                                    <DialogTitle className="text-h2 text-[#1C1917]">
                                        {templateLabel(previewReport.template_name)}
                                    </DialogTitle>
                                    <p className="text-body-sm text-[#57534E] mt-0.5">
                                        {clientName(previewReport.client_id)} &middot; Requested {formatDateTime(previewReport.created_at)}
                                    </p>
                                </div>
                                <div className="flex flex-wrap items-center justify-end gap-2">
                                    {previewReport.status === 'completed' && previewUrl && (
                                        <>
                                        <ReportExportMenu reportId={previewReport.id}
                                                          baseName={`Baseline-Pro_${templateLabel(previewReport.template_name).replace(/\s+/g, '-')}_${previewReport.id.slice(0, 8)}`} />
                                        <Button asChild>
                                            <a href={previewUrl} download={`Baseline-Pro_${clientName(previewReport.client_id).replace(/\s+/g, '-')}_${templateLabel(previewReport.template_name).replace(/\s+/g, '-')}_${(previewReport.completed_at || previewReport.created_at || 'report').slice(0,10)}.pdf`} className="flex items-center gap-1.5 text-xs">
                                                <Download size={14} />
                                                Download PDF
                                            </a>
                                        </Button>
                                        <Button variant="ghost" size="icon" asChild>
                                            <a href={previewUrl} target="_blank" rel="noreferrer" title="Open in new tab">
                                                <ExternalLink size={16} />
                                            </a>
                                        </Button>
                                        </>
                                    )}
                                    <DialogClose asChild>
                                        <OverlayCloseButton />
                                    </DialogClose>
                                </div>
                            </div>

                            <div className="p-8 bg-[#F7F5F2] min-h-[400px]">
                                {previewReport.status === 'pending' && (
                                    <div className="flex flex-col items-center justify-center gap-3 py-16 text-[#57534E]">
                                        <Clock size={32} />
                                        <p className="text-body-sm">This report is queued and hasn't started generating yet.</p>
                                    </div>
                                )}
                                {previewReport.status === 'generating' && (
                                    <div className="flex flex-col items-center justify-center gap-3 py-16 text-[#1D4ED8]">
                                        <Loader2 size={32} className="animate-spin" />
                                        <p className="text-body-sm">Generating report...</p>
                                    </div>
                                )}
                                {previewReport.status === 'failed' && (
                                    <div className="flex flex-col items-center justify-center gap-3 py-16 text-[#B91C1C] text-center px-8">
                                        <AlertCircle size={32} />
                                        <p className="text-body-sm font-medium">Report generation failed</p>
                                        {previewReport.error_message && (
                                            <p className="text-caption text-[#6B6560]">{previewReport.error_message}</p>
                                        )}
                                    </div>
                                )}
                                {previewReport.status === 'completed' && (
                                    <>
                                        {previewLoading && (
                                            <div className="flex flex-col items-center justify-center gap-3 py-16 text-[#57534E]">
                                                <Loader2 size={32} className="animate-spin" />
                                                <p className="text-body-sm">Loading report...</p>
                                            </div>
                                        )}
                                        {previewError && (
                                            <div className="flex flex-col items-center justify-center gap-3 py-16 text-[#B91C1C]">
                                                <AlertCircle size={32} />
                                                <p className="text-body-sm">{previewError}</p>
                                            </div>
                                        )}
                                        {!previewLoading && !previewError && previewUrl && (
                                            <iframe
                                                src={previewUrl}
                                                title="Report preview"
                                                className="w-full h-[70vh] rounded-card shadow-[0_4px_24px_rgba(0,0,0,0.08)] bg-white"
                                            />
                                        )}
                                    </>
                                )}
                            </div>
                        </div>
                    )}
                </DialogContent>
            </Dialog>

            {/* ─── Delete Report Confirmation ───────────────────────────── */}
            <Dialog open={!!deleteTarget} onOpenChange={open => !open && setDeleteTarget(null)}>
                <DialogContent className="max-w-[440px]">
                    <DialogHeader>
                        <DialogTitle className="text-h2 text-[#1C1917]">Delete Report</DialogTitle>
                    </DialogHeader>

                    <div className="mt-2">
                        {deleteReportError && (
                            <div className="flex items-center gap-2 text-body-sm text-[#B91C1C] bg-[#FEF2F2] border border-[#FECACA] rounded-lg px-3 py-2 mb-4">
                                <AlertCircle size={14} />
                                {deleteReportError}
                            </div>
                        )}
                        {deleteTarget && (
                            <p className="text-body-sm text-[#57534E]">
                                Are you sure you want to delete the{' '}
                                <span className="font-medium text-[#1C1917]">{templateLabel(deleteTarget.template_name)}</span>{' '}
                                report for <span className="font-medium text-[#1C1917]">{clientName(deleteTarget.client_id)}</span>?
                                This will permanently remove the report and its file. This cannot be undone.
                            </p>
                        )}
                    </div>

                    <DialogFooter className="mt-6">
                        <Button onClick={() => setDeleteTarget(null)} variant="ghost">Cancel</Button>
                        <Button
                            onClick={handleDeleteReport}
                            disabled={isDeletingReport}
                            className="bg-[#EF4444] hover:bg-[#DC2626] flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
                         variant="default">
                            {isDeletingReport ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
                            Delete Report
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>

            {/* ─── Delete Schedule Confirmation ─────────────────────────── */}
            <Dialog open={!!deleteScheduleTarget} onOpenChange={open => !open && setDeleteScheduleTarget(null)}>
                <DialogContent className="max-w-[440px]">
                    <DialogHeader>
                        <DialogTitle className="text-h2 text-[#1C1917]">Delete Schedule</DialogTitle>
                    </DialogHeader>

                    <div className="mt-2">
                        {deleteScheduleError && (
                            <div className="flex items-center gap-2 text-body-sm text-[#B91C1C] bg-[#FEF2F2] border border-[#FECACA] rounded-lg px-3 py-2 mb-4">
                                <AlertCircle size={14} />
                                {deleteScheduleError}
                            </div>
                        )}
                        {deleteScheduleTarget && (
                            <p className="text-body-sm text-[#57534E]">
                                Are you sure you want to delete{' '}
                                <span className="font-medium text-[#1C1917]">"{deleteScheduleTarget.name}"</span>?
                                This will stop all future scheduled runs. This cannot be undone.
                            </p>
                        )}
                    </div>

                    <DialogFooter className="mt-6">
                        <Button onClick={() => setDeleteScheduleTarget(null)} variant="ghost">Cancel</Button>
                        <Button
                            onClick={handleDeleteSchedule}
                            disabled={isDeletingSchedule}
                            className="bg-[#EF4444] hover:bg-[#DC2626] flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
                         variant="default">
                            {isDeletingSchedule ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
                            Delete Schedule
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </div>
    )
}

export default ReportsPage