import { apiFetch } from '@/utils/api'
import HealthRing from '@/components/HealthRing'
import { AIX_HEALTH_CATEGORIES, normalizeCategoryKey } from '@/config/healthCatalog'
import { healthGrade, healthSeverityLabel, matchingHealthScore, metricSeverities, rulebookGradeTone } from '@/utils/healthSeverity'
import { useState, useEffect, useCallback } from 'react'
import type { FC, ReactElement } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Button } from '@/components/ui/button'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import UnreadLines, { type UnreadSummary } from '@/components/analysis/UnreadLines'
import { groupChecks, readCheckGrouping, saveCheckGrouping, type CheckGrouping } from '@/utils/checkGrouping'
import {
    ArrowLeft, Loader2, AlertCircle, CheckCircle, XCircle,
    AlertTriangle, Download, FileBarChart, ChevronDown, ChevronUp, ChevronRight,
} from 'lucide-react'

// ─── Types ───────────────────────────────────────────────────────

interface HealthCheck {
    check_name: string
    status: string
    score: number
    message: string
    details?: Record<string, unknown>
}

interface MetricGroup {
    group_name: string
    icon?: string
    severity?: string
    summary?: string
    metrics?: { name: string; value: unknown; unit?: string; severity?: string }[]
    raw_data?: Record<string, unknown>
}

interface AnalysisData {
    status: string
    overall_health_score: number
    overall_status: string
    os_type: string
    parser_used: string
    parse_duration_ms: number
    completed_at: string
    error_message?: string
    parsed_metrics?: {
        hostname?: string
        machine_id?: string
        ip_address?: string | null
        os_type?: string
        os_version?: string
        os_level?: string
        date?: string
        parse_duration_ms?: number
        health_checks?: HealthCheck[]
        groups?: MetricGroup[]
        assessment?: { score_model?: string; host_grade?: string; input_kind?: string; unread?: UnreadSummary }
    }
    health_checks?: HealthCheck[]
    raw_sections?: Record<string, string>
}

// ─── Helpers ─────────────────────────────────────────────────────

function severityTextColor(status?: string | null): string {
    const grade = healthGrade(status)
    if (grade === 'critical') return 'text-red-600'
    if (grade === 'moderate') return 'text-amber-600'
    if (grade === 'low') return 'text-blue-600'
    if (grade === 'pass') return 'text-emerald-600'
    return 'text-slate-500'
}

function statusBadge(status: string) {
    const tone = rulebookGradeTone(status)
    if (tone) return tone.badge
    const raw = String(status || '').toLowerCase()
    if (raw === 'not_assessed' || raw === 'unknown') return 'bg-[#EFEBE4] text-[#57534E]'
    const grade = healthGrade(status)
    if (grade === 'critical') return 'bg-[#F3E4E1] text-[#7A534E]'
    if (grade === 'moderate') return 'bg-[#F4EBD7] text-[#7A6848]'
    if (grade === 'low') return 'bg-[#E4EAF1] text-[#3D5278]'
    if (grade === 'pass') return 'bg-[#E3F0E6] text-[#1F6B45]'
    return 'bg-[#EFEBE4] text-[#57534E]'
}

function statusIcon(status: string) {
    const tone = rulebookGradeTone(status)
    if (tone?.label === 'Critical') return <XCircle size={16} className="text-red-500 flex-shrink-0" />
    if (tone?.label === 'Moderate') return <AlertTriangle size={16} className="text-amber-500 flex-shrink-0" />
    if (tone?.label === 'Low') return <AlertTriangle size={16} className="text-blue-600 flex-shrink-0" />
    if (tone?.label === 'Info') return <AlertCircle size={16} className="text-[#6B6560] flex-shrink-0" />
    if (tone?.label === 'Pass') return <CheckCircle size={16} className="text-emerald-500 flex-shrink-0" />
    const raw = String(status || '').toLowerCase()
    if (raw === 'not_assessed' || raw === 'unknown') return <CheckCircle size={16} className="text-[#6B6560] flex-shrink-0" />
    const grade = healthGrade(status)
    if (grade === 'critical') return <XCircle size={16} className="text-red-500 flex-shrink-0" />
    if (grade === 'moderate') return <AlertTriangle size={16} className="text-amber-500 flex-shrink-0" />
    if (grade === 'low') return <AlertTriangle size={16} className="text-blue-600 flex-shrink-0" />
    if (grade === 'pass') return <CheckCircle size={16} className="text-emerald-500 flex-shrink-0" />
    return <CheckCircle size={16} className="text-[#6B6560] flex-shrink-0" />
}

function displayHealthStatus(status: string): string {
    const tone = rulebookGradeTone(status)
    if (tone) return tone.label
    const raw = String(status || '').toLowerCase()
    if (raw === 'not_assessed' || raw === 'unknown') return raw.replace('_', ' ')
    return healthSeverityLabel(status)
}

function checkGrade(check: HealthCheck): string {
    const grade = check.details?.grade
    return rulebookGradeTone(grade)?.label || check.status
}

function timeAgo(ts: string): string {
    if (!ts) return '-'
    try {
        const diff = Date.now() - new Date(ts).getTime()
        const mins = Math.floor(diff / 60000)
        if (mins < 1) return 'just now'
        if (mins < 60) return `${mins}m ago`
        const hrs = Math.floor(mins / 60)
        if (hrs < 24) return `${hrs}h ago`
        return `${Math.floor(hrs / 24)}d ago`
    } catch { return '-' }
}

// ─── Stat Box ─────────────────────────────────────────────────────

const StatBox: FC<{ label: string; value: string; mono?: boolean }> = ({ label, value, mono }) => (
    <div className="bg-[#F7F5F2] rounded-lg p-4">
        <div className="text-caption text-[#57534E] mb-1">{label}</div>
        <div className={`text-sm font-semibold text-[#1C1917] ${mono ? 'font-mono' : ''}`}>{value || '-'}</div>
    </div>
)

// ─── Metric Group Card ────────────────────────────────────────────

function categoryTitle(name: string): string {
    const key = normalizeCategoryKey(name)
    return AIX_HEALTH_CATEGORIES.find((category) => category.key === key)?.label
        || name.replace(/[_-]+/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function formatMeasured(value: unknown, unit?: string): string {
    if (typeof value === 'boolean' || value === 'true' || value === 'false') return value === true || value === 'true' ? 'Yes' : 'No'
    const unitKey = String(unit || '').trim().toLowerCase()
    const num = typeof value === 'number' ? value : Number(value)
    if (!Number.isFinite(num)) return String(value ?? '-')
    if (unitKey === '%' || unitKey.includes('percent')) return Math.abs(num) <= 100 ? `${num}%` : num.toLocaleString('en-GB')
    if (unitKey === 'mb') return num >= 1024 ? `${(num / 1024).toLocaleString('en-GB', { maximumFractionDigits: 1 })} GB` : `${num.toLocaleString('en-GB')} MB`
    if (unitKey === 'count' || unitKey === 'counts') return num.toLocaleString('en-GB')
    if (!unitKey || unitKey === 'processing_units') return num.toLocaleString('en-GB')
    return `${num.toLocaleString('en-GB')} ${String(unit).replaceAll('_', ' ')}`
}

function collectedMetric(name: string, value: unknown): boolean {
    const text = `${name} ${value ?? ''}`.toLowerCase()
    return !text.includes('not in this collection') && !text.includes('not collected')
}

function groupIsAssessed(group: MetricGroup): boolean {
    const raw = group.raw_data as { status?: string; coverage?: string; metrics?: object } | undefined
    const status = String(group.severity || raw?.status || '').toLowerCase()
    const metricCount = group.metrics?.length || (raw?.metrics ? Object.keys(raw.metrics).length : 0)
    if (status === 'not_assessed' || status === 'unknown') return false
    if ((raw?.coverage === 'none' || !status) && metricCount === 0) return false
    return true
}

const MetricGroupCard: FC<{ group: MetricGroup }> = ({ group }) => {
    const [expanded, setExpanded] = useState(true)
    const visibleMetrics = (group.metrics || []).filter((metric) => collectedMetric(metric.name, metric.value))
    const hasMetrics = visibleMetrics.length > 0
    const hasRawData = group.raw_data && Object.keys(group.raw_data).length > 0

    return (
        <div className="sh-card overflow-hidden">
            <button onClick={() => setExpanded(!expanded)}
                    className="flex items-center justify-between w-full px-5 py-4 border-b border-[#EFEBE4] hover:bg-[#F7F5F2] transition-colors">
                <h3 className="text-sm font-semibold text-[#1C1917]">
                    {categoryTitle(group.group_name)}
                </h3>
                {expanded ? <ChevronUp size={16} className="text-[#6B6560]" /> : <ChevronDown size={16} className="text-[#6B6560]" />}
            </button>
            {expanded && (
                <div className="p-5">
                    {hasMetrics && (
                        <div className="grid grid-cols-3 gap-3">
                            {visibleMetrics.map((m, i) => (
                                <div key={i} className="bg-[#F7F5F2] rounded-lg p-3">
                                    <div className="text-caption text-[#57534E] mb-1">{categoryTitle(m.name)}</div>
                                    <div className="text-sm font-semibold text-[#1C1917] tabular-nums">
                                        {formatMeasured(m.value, m.unit)}
                                    </div>
                                </div>
                            ))}
                        </div>
                    )}
                    {!hasMetrics && hasRawData && (
                        <RawDataRenderer data={group.raw_data!} />
                    )}
                    {!hasMetrics && !hasRawData && (
                        <p className="text-body text-[#6B6560] text-sm">No data available for this group.</p>
                    )}
                </div>
            )}
        </div>
    )
}

// ─── Raw Data Renderer ────────────────────────────────────────────
//
// Renders a flat/nested object into a consistent UI. Three distinct
// value shapes are handled differently, per design:
//   - Arrays (e.g. filesystems): left as a scrollable list, excluded
//     from the 3-column grid treatment intentionally.
//   - Nested objects (e.g. fibre_channel.fcs0): each becomes its own
//     titled 3-column grid of that sub-object's key/values.
//   - Flat scalars (e.g. LPAR's mode/type/partition_name): previously
//     rendered as individual inline-block elements, which sized
//     themselves to content width, this is what caused the uneven
//     card widths reported. Now collected together into ONE combined
//     3-column grid, matching the nested-object grid's sizing exactly.
const RawDataRenderer: FC<{ data: Record<string, unknown> }> = ({ data }) => {
    const prettyLabel = (key: string) => key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
    const isEmptyObject = (value: unknown) =>
        typeof value === 'object' && value !== null && !Array.isArray(value) && Object.keys(value as Record<string, unknown>).length === 0
    const hasValue = (value: unknown) => {
        if (value === null || value === undefined || value === '') return false
        if (Array.isArray(value)) return value.length > 0
        if (typeof value === 'object') return Object.keys(value as Record<string, unknown>).length > 0
        return true
    }

    // Schema-v2 category payloads have a predictable shape. Render them as a
    // user-facing health category rather than exposing the transport/schema
    // keys (metrics, inventory, sources, findings, missing_metrics) verbatim.
    const isCategoryPayload = 'status' in data && 'coverage' in data && (
        'metrics' in data || 'inventory' in data || 'sources' in data ||
        'findings' in data || 'missing_metrics' in data
    )

    if (isCategoryPayload) {
        const status = String(data.status ?? 'not_assessed')
        const coverage = String(data.coverage ?? 'none')
        const metrics = (data.metrics && typeof data.metrics === 'object' && !Array.isArray(data.metrics))
            ? data.metrics as Record<string, unknown> : {}
        const inventory = (data.inventory && typeof data.inventory === 'object' && !Array.isArray(data.inventory))
            ? data.inventory as Record<string, unknown> : {}
        const sources = Array.isArray(data.sources) ? data.sources : []
        const findings = Array.isArray(data.findings) ? data.findings : []
        const missingMetrics = Array.isArray(data.missing_metrics) ? data.missing_metrics : []

        const noCollectedData = coverage === 'none' &&
            Object.keys(metrics).length === 0 &&
            Object.keys(inventory).length === 0 &&
            sources.length === 0 &&
            findings.length === 0 &&
            missingMetrics.length === 0

        if (noCollectedData || status === 'not_assessed' || status === 'unknown') return null

        return (
            <div className="space-y-5">
                <div className="flex flex-wrap items-center gap-2">
                    <span className={`px-2 py-1 rounded-md text-xs font-medium ${statusBadge(status)}`}>
                        {prettyLabel(status)}
                    </span>
                    <span className="px-2 py-1 rounded-md bg-[#EFEBE4] text-xs font-medium text-[#57534E]">
                        {prettyLabel(coverage)} coverage
                    </span>
                </div>

                {Object.keys(metrics).length > 0 && (
                    <div>
                        <div className="text-xs font-semibold text-[#44403C] mb-2">Observed metrics</div>
                        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3">
                            {Object.entries(metrics).map(([key, raw]) => {
                                const metric = raw && typeof raw === 'object' && !Array.isArray(raw)
                                    ? raw as Record<string, unknown>
                                    : { value: raw }
                                const value = metric.value ?? '-'
                                const unit = metric.unit ? String(metric.unit) : ''
                                const severity = metric.severity ? String(metric.severity) : ''
                                return (
                                    <div key={key} className="bg-[#F7F5F2] rounded-lg p-3 border border-[#EFEBE4]">
                                        <div className="flex items-start justify-between gap-2">
                                            <div className="min-w-0">
                                                <div className="text-caption text-[#57534E] mb-1">{prettyLabel(key)}</div>
                                                <div className="text-sm font-semibold text-[#1C1917] break-words">
                                                    {String(value)}{unit && <span className="text-caption text-[#6B6560] ml-1">{unit}</span>}
                                                </div>
                                            </div>
                                            {severity && (
                                                <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${statusBadge(severity)}`}>
                                                    {displayHealthStatus(String(severity))}
                                                </span>
                                            )}
                                        </div>
                                    </div>
                                )
                            })}
                        </div>
                    </div>
                )}

                {Object.keys(inventory).length > 0 && (
                    <div>
                        <div className="text-xs font-semibold text-[#44403C] mb-2">Detected inventory</div>
                        <RawDataRenderer data={inventory} />
                    </div>
                )}

                {findings.length > 0 && (
                    <div>
                        <div className="text-xs font-semibold text-[#44403C] mb-2">Findings</div>
                        <div className="space-y-2">
                            {findings.map((finding, i) => {
                                const f = finding && typeof finding === 'object' ? finding as Record<string, unknown> : null
                                const message = f ? (f.message ?? f.description ?? f.check_name ?? JSON.stringify(f)) : finding
                                const details = f?.details && typeof f.details === 'object' ? f.details as Record<string, unknown> : null
                                const severity = details?.grade ? String(details.grade) : f?.severity ? String(f.severity) : f?.status ? String(f.status) : ''
                                return (
                                    <div key={i} className="flex items-start gap-2 rounded-lg bg-[#F7F5F2] border border-[#EFEBE4] px-3 py-2.5">
                                        {severity ? statusIcon(severity) : <ChevronRight size={15} className="text-[#6B6560] mt-0.5 flex-shrink-0" />}
                                        <span className="text-xs text-[#44403C]">{String(message)}</span>
                                    </div>
                                )
                            })}
                        </div>
                    </div>
                )}

                {sources.length > 0 && (
                    <div>
                        <div className="text-xs font-semibold text-[#44403C] mb-2">Collected from</div>
                        <div className="flex flex-wrap gap-2">
                            {sources.map((source, i) => (
                                <span key={i} className="px-2 py-1 rounded-md bg-[#EFEBE4] text-xs text-[#57534E]">
                                    {String(source)}
                                </span>
                            ))}
                        </div>
                    </div>
                )}

                {missingMetrics.length > 0 && (
                    <div className="rounded-lg border border-[#E7E3DC] bg-[#F7F5F2] px-4 py-3">
                        <div className="text-xs font-semibold text-[#44403C]">Additional data not collected</div>
                        <p className="text-caption text-[#6B6560] mt-1">
                            {missingMetrics.map(item => prettyLabel(String(item))).join(', ')}
                        </p>
                    </div>
                )}
            </div>
        )
    }

    const arrayEntries: [string, unknown[]][] = []
    const objectEntries: [string, Record<string, unknown>][] = []
    const scalarEntries: [string, unknown][] = []

    for (const [key, val] of Object.entries(data)) {
        if (!hasValue(val)) continue
        if (Array.isArray(val)) {
            arrayEntries.push([key, val])
        } else if (typeof val === 'object' && val !== null && !isEmptyObject(val)) {
            objectEntries.push([key, val as Record<string, unknown>])
        } else if (typeof val !== 'object' || val === null) {
            scalarEntries.push([key, val])
        }
    }

    if (arrayEntries.length === 0 && objectEntries.length === 0 && scalarEntries.length === 0) {
        return <p className="text-body text-[#6B6560] text-sm">No additional data available.</p>
    }

    return (
        <div className="space-y-4">
            {scalarEntries.length > 0 && (
                <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3">
                    {scalarEntries.map(([key, val]) => (
                        <div key={key} className="bg-[#F7F5F2] rounded-lg p-3">
                            <div className="text-caption text-[#57534E] mb-1">{prettyLabel(key)}</div>
                            <div className="text-sm font-semibold text-[#1C1917] break-words">{String(val ?? '-')}</div>
                        </div>
                    ))}
                </div>
            )}

            {objectEntries.map(([key, val]) => (
                <div key={key}>
                    <div className="text-xs font-semibold text-[#44403C] mb-2">{prettyLabel(key)}</div>
                    <RawDataRenderer data={val} />
                </div>
            ))}

            {arrayEntries.map(([key, val]) => (
                <div key={key}>
                    <div className="text-xs font-semibold text-[#44403C] mb-2">{prettyLabel(key)}</div>
                    <div className="space-y-1 max-h-64 overflow-y-auto">
                        {val.map((item, i) => (
                            <div key={i} className="text-xs text-[#1C1917] bg-[#F7F5F2] rounded px-3 py-2 border border-[#EFEBE4]">
                                {typeof item === 'object' && item !== null
                                    ? Object.entries(item as Record<string, unknown>).map(([k, v]) => `${prettyLabel(k)}: ${v}`).join(' | ')
                                    : String(item)}
                            </div>
                        ))}
                    </div>
                </div>
            ))}
        </div>
    )
}

// ─── Main Page ────────────────────────────────────────────────────

const AnalysisResult: FC = () => {
    const { uploadId } = useParams<{ uploadId: string }>()
    const navigate = useNavigate()
    const [data, setData] = useState<AnalysisData | null>(null)
    const [uploadRecord, setUploadRecord] = useState<{ original_name?: string } | null>(null)
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState('')
    const [grouping, setGrouping] = useState<CheckGrouping>(() => readCheckGrouping())
    const changeGrouping = (next: string) => {
        if (next !== 'severity' && next !== 'category') return
        setGrouping(next)
        saveCheckGrouping(next)
    }

    const load = useCallback(async () => {
        if (!uploadId) return
        setLoading(true)
        setError('')
        try {
            const [analysis, upload] = await Promise.all([
                apiFetch(`/api/v1/analysis/upload/${uploadId}/analysis`),
                apiFetch(`/api/v1/upload/status/${uploadId}`).catch(() => null),
            ])
            setData(analysis)
            setUploadRecord(upload)
        } catch (e: any) {
            setError(e.message || 'Failed to load analysis')
        } finally {
            setLoading(false)
        }
    }, [uploadId])

    useEffect(() => { load() }, [load])

    const handleExport = () => {
        if (!data) return
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = `analysis-${uploadId}.json`
        a.click()
        URL.revokeObjectURL(url)
    }

    if (loading) return (
        <div className="flex items-center justify-center h-64">
            <Loader2 size={32} className="animate-spin text-accent" />
        </div>
    )

    if (error) return (
        <div className="sh-card p-8 text-center">
            <AlertCircle size={48} className="mx-auto text-[#EF4444] mb-4" />
            <h2 className="text-h2 text-[#1C1917] mb-2">Failed to load analysis</h2>
            <p className="text-body text-[#57534E] mb-4">{error}</p>
            <Button onClick={() => navigate(-1)} variant="ghost">← Go Back</Button>
        </div>
    )

    if (!data) return null

    const metrics = data.parsed_metrics || {}
    const healthChecks: HealthCheck[] = metrics.health_checks || data.health_checks || []
    const ruleChecks = ((metrics.assessment as { checks?: Array<{ check_id: string; title?: string; category?: string; grade: string; collected?: boolean; enabled?: boolean; issues?: Array<{ grade?: string; object?: string; attribute?: string; value?: unknown; interpretation?: string }> }> } | undefined)?.checks || [])
        .filter((check) => check.enabled !== false && check.collected && check.grade && check.grade !== 'Not collected')
    const ruleGroups = groupChecks(ruleChecks, grouping)
    const unread = metrics.assessment?.unread
    const rulebook = Boolean(metrics.assessment?.score_model)
    const legacyScoring = !rulebook
    const checkCount = rulebook ? ruleChecks.length : healthChecks.length
    const storedGroups: MetricGroup[] = metrics.groups || []
    const categoryGroups: MetricGroup[] = storedGroups.length ? storedGroups : Object.entries((metrics as { categories?: Record<string, { status?: string; metrics?: Record<string, { label?: string; value?: unknown; unit?: string; severity?: string }> }> }).categories || {}).map(([key, category]) => ({
        group_name: key,
        severity: category?.status,
        metrics: Object.entries(category?.metrics || {}).flatMap(([name, metric]) => {
            const label = metric?.label || name.split(':').pop() || name
            if (!collectedMetric(label, metric?.value)) return []
            return [{ name: label, value: metric?.value, unit: metric?.unit, severity: metric?.severity }]
        }),
    }))
    const groups = categoryGroups
        .map((group) => ({ ...group, metrics: (group.metrics || []).filter((metric) => collectedMetric(metric.name, metric.value)) }))
        .filter((group) => (group.metrics?.length || 0) > 0 && groupIsAssessed(group))
    const headline = matchingHealthScore(data.overall_health_score, data.overall_status, { ...metrics, health_checks: metrics.health_checks || data.health_checks || [] }, metricSeverities(metrics))
    const rulebookGrade = metrics.assessment?.host_grade as string | undefined
    const rawCapture = metrics.assessment?.input_kind === 'raw_command_output'
    const score = headline.score ?? 0
    const statusLabel = headline.severity
    const fileName = uploadRecord?.original_name || `Upload ${uploadId?.slice(0, 8)}`
    const parseDurationMs = metrics.parse_duration_ms ?? data.parse_duration_ms

    return (
        <div className="space-y-6 pb-8">
            {/* Header */}
            <div className="flex items-start justify-between gap-4">
                <div>
                    <button onClick={() => navigate(-1)}
                            className="flex items-center gap-1 text-sm text-[#57534E] hover:text-[#1C1917] mb-3 transition-colors">
                        <ArrowLeft size={16} /> Back
                    </button>
                    <div className="flex items-center gap-3">
                        <div className="w-10 h-10 rounded-lg bg-[#EFF6FF] flex items-center justify-center">
                            <FileBarChart size={20} className="text-[#3B82F6]" />
                        </div>
                        <div>
                            <h1 className="text-h1 text-[#1C1917]">Analysis Results</h1>
                            <p className="text-caption text-[#57534E] mt-0.5">{fileName}</p>
                            <p className="text-caption text-[#6B6560] flex items-center gap-1.5 flex-wrap">
                                <span>Generated: {metrics.date ? new Date(metrics.date).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : 'unknown'}</span>
                                <span>·</span>
                                <span>Analysed: {data.completed_at ? new Date(data.completed_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '-'}</span>
                                <span>·</span>
                                <span className={data.status === 'completed' ? 'text-emerald-600 font-medium' : data.status === 'failed' ? 'text-red-500 font-medium' : ''}>
                  {data.status}
                </span>
                            </p>
                        </div>
                    </div>
                </div>
                <div className="flex items-center gap-2">
                    <Button onClick={handleExport} className="flex items-center gap-2" variant="outline">
                        <Download size={15} /> Export
                    </Button>
                </div>
            </div>

            {/* Summary Card */}
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="sh-card p-6">
                <div className="flex items-center gap-6">
                    <HealthRing score={score} severity={statusLabel} size={110} strokeWidth={10} />
                    <div className="flex-1">
                        <div className="flex items-center gap-2 mb-4">
                            <span className={`text-2xl font-bold ${severityTextColor(statusLabel)}`}>{score}</span>
                            <span className={`px-2 py-0.5 text-xs font-semibold rounded-md ${statusBadge(statusLabel)}`}>
                {rulebookGrade || healthSeverityLabel(statusLabel)}
                            </span>
                            {rawCapture && (
                                <span className="px-2 py-0.5 text-xs font-medium rounded-md bg-[#EFF6FF] text-[#1D4ED8]">Raw command output</span>
                            )}
                        </div>
                        <div className="flex flex-wrap gap-3">
                            {([
                                <StatBox key="os" label="OS" value={metrics.os_type || data.os_type || '-'} />,
                                <StatBox key="hostname" label="Hostname" value={metrics.hostname && metrics.hostname !== metrics.os_type ? metrics.hostname : '-'} />,
                                <StatBox key="os-level" label="OS Level" value={metrics.os_level || '-'} />,
                                <StatBox key="parser" label="Parser" value={data.parser_used || '-'} />,
                                <StatBox key="machine" label="Machine ID" value={metrics.machine_id || '-'} />,
                                <StatBox key="ip" label="IP address" value={metrics.ip_address || '-'} />,
                                Number(parseDurationMs) > 0 ? <StatBox key="parse" label="Parse Time" value={`${parseDurationMs}ms`} /> : null,
                                <StatBox key="analysed" label="Analysed" value={timeAgo(data.completed_at)} />,
                                <StatBox key="checks" label="Checks" value={String(checkCount)} />,
                            ].filter(Boolean) as ReactElement[]).map((card) => (
                                <div key={card.key} className="min-w-[calc(50%-0.75rem)] flex-1 sm:min-w-[calc(25%-0.75rem)]">{card}</div>
                            ))}
                        </div>
                    </div>
                </div>
            </motion.div>

            {/* Health Checks */}
            {(rulebook ? ruleChecks.length > 0 : healthChecks.length > 0) && (
                <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}>
                    <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                    <h2 className="text-h2 text-[#1C1917] mb-1">Health Checks</h2>
                    <p className="text-sm text-[#57534E] mb-3">{legacyScoring ? 'Legacy threshold scoring. These cards come from metric thresholds, not the rulebook.' : 'Graded rules. Metrics below are the raw figures behind these checks.'}{legacyScoring && <span className="ml-2 inline-flex px-2 py-0.5 text-xs font-medium rounded-md bg-[#EFEBE4] text-[#44403C]">Legacy threshold scoring</span>}</p>
                    </div>
                    {rulebook && (
                        <ToggleGroup type="single" value={grouping} onValueChange={changeGrouping} variant="outline" size="sm" className="h-8" aria-label="Group health checks">
                            {([['severity', 'By severity'], ['category', 'By category']] as const).map(([value, label]) => (
                                <ToggleGroupItem key={value} value={value} className="h-8 px-2.5 text-[13px] text-[#57534E] hover:!bg-[#F7F5F2] hover:!text-[#1C1917] data-[state=on]:!bg-[#EFEBE4] data-[state=on]:!text-[#1C1917]">
                                    {label}
                                </ToggleGroupItem>
                            ))}
                        </ToggleGroup>
                    )}
                    </div>
                    {rulebook ? (
                    <div className="space-y-5">
                        {ruleGroups.map((group) => (
                        <div key={group.key}>
                            {group.label && (
                                <h3 className="text-sm font-semibold text-[#1C1917] mb-2">
                                    {group.label} <span className="font-normal text-[#6B6560]">· {group.checks.length} {group.checks.length === 1 ? 'check' : 'checks'}</span>
                                </h3>
                            )}
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                        {group.checks.map((check) => {
                            const tone = rulebookGradeTone(check.grade)
                            const rank: Record<string, number> = { Critical: 0, Moderate: 1, Low: 2, Info: 3, Pass: 4 }
                            const issues = [...(check.issues || [])].filter((issue) => issue.interpretation)
                                .sort((a, b) => (rank[a.grade || ''] ?? 9) - (rank[b.grade || ''] ?? 9))
                            const lead = issues.find((issue) => issue.grade === check.grade && issue.grade !== 'Pass') || issues.find((issue) => issue.grade && issue.grade !== 'Pass')
                            const measured = lead ? [lead.object, lead.attribute, lead.value].filter((part) => part !== undefined && part !== null && part !== '').join(' ') : ''
                            const reason = lead
                                ? (measured ? `${measured}. ${lead.interpretation}` : lead.interpretation)
                                : (check.grade === 'Pass' ? 'Within the healthy range.' : check.grade === 'Info' ? (issues[0]?.interpretation || 'Recorded for information. It does not change the score.') : '')
                            return (
                            <div key={check.check_id} className="sh-card p-4">
                                <div className="flex items-center gap-2 mb-2">
                                    {statusIcon(check.grade)}
                                    <span className="text-sm font-semibold text-[#1C1917]">{check.check_id} {check.title || categoryTitle(check.check_id)}</span>
                                    <span className={`ml-auto text-xs font-medium px-1.5 py-0.5 rounded ${tone?.badge || statusBadge(check.grade)}`}>
                                        {tone?.label || check.grade}
                                    </span>
                                </div>
                                {reason && <p className="text-caption text-[#57534E]">{reason}</p>}
                            </div>
                            )
                        })}
                    </div>
                        </div>
                        ))}
                    </div>
                    ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                        {healthChecks.map((check, i) => {
                            const grade = checkGrade(check)
                            const tone = rulebookGradeTone(grade)
                            return (
                            <div key={i} className="sh-card p-4">
                                <div className="flex items-center gap-2 mb-2">
                                    {statusIcon(grade)}
                                    <span className="text-sm font-semibold text-[#1C1917]">{check.check_name.replace(/_/g, ' ')}</span>
                                    <span className={`ml-auto text-xs font-medium px-1.5 py-0.5 rounded ${tone?.badge || statusBadge(check.status)}`}>
                    {tone?.label || displayHealthStatus(check.status)}
                  </span>
                                </div>
                                {typeof check.score === 'number' && (
                                <div className="w-full h-1.5 rounded-full bg-[#EFEBE4] mb-2">
                                    <div className={`h-full rounded-full ${tone?.bar || (
                                        healthGrade(check.status) === 'critical' ? 'bg-red-500' :
                                            healthGrade(check.status) === 'moderate' ? 'bg-amber-500' :
                                                healthGrade(check.status) === 'low' ? 'bg-blue-500' :
                                                healthGrade(check.status) === 'pass' ? 'bg-emerald-500' : 'bg-slate-300'
                                    )}`} style={{ width: `${Math.max(0, Math.min(100, check.score))}%` }} />
                                </div>
                                )}
                                <p className="text-caption text-[#57534E]">{check.message}</p>
                            </div>
                            )
                        })}
                    </div>
                    )}
                </motion.div>
            )}

            {/* Metric Groups */}
            {groups.length > 0 && (
                <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}>
                    <h2 className="text-h2 text-[#1C1917] mb-1">Metrics</h2>
                    <p className="text-sm text-[#57534E] mb-3">Raw collected figures. They do not replace the graded rules above.</p>
                    <div className="space-y-4">
                        {groups.map((group, i) => (
                            <MetricGroupCard key={i} group={group} />
                        ))}
                    </div>
                </motion.div>
            )}

            {/* Raw Command Output */}
            {data.raw_sections && Object.keys(data.raw_sections).length > 0 && (
                <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.3 }}>
                    <h2 className="text-h2 text-[#1C1917] mb-3">Raw Command Output</h2>
                    <div className="sh-card p-5 space-y-2">
                        {Object.entries(data.raw_sections).map(([name, content_]) =>
                            content_ ? (
                                <details key={name} className="group">
                                    <summary className="cursor-pointer text-sm text-[#171717] hover:underline font-medium list-none flex items-center gap-1">
                                        <ChevronRight size={14} className="group-open:rotate-90 transition-transform" />
                                        {name}
                                    </summary>
                                    <pre className="mt-2 text-xs text-[#1C1917] bg-[#EFEBE4] rounded-md p-3 max-h-64 overflow-auto whitespace-pre-wrap">{content_}</pre>
                                </details>
                            ) : null
                        )}
                    </div>
                </motion.div>
            )}

            {/* Unread Lines */}
            {unread && typeof unread.total_lines === 'number' && (
                <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.35 }}>
                    <UnreadLines summary={unread} />
                </motion.div>
            )}

            {/* Error message if failed */}
            {data.status === 'failed' && data.error_message && (
                <div className="sh-card p-5">
                    <div className="flex items-center gap-2 mb-2">
                        <XCircle size={18} className="text-red-500" />
                        <h3 className="text-sm font-semibold text-[#1C1917]">Analysis Error</h3>
                    </div>
                    <p className="text-sm text-[#EF4444]">{data.error_message}</p>
                </div>
            )}
        </div>
    )
}

export default AnalysisResult